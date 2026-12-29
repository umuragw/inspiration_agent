"""Fuse grounded language evidence, code dependencies and figure measurements."""
import ast
import re

from progress import report
from diagram import code_details
import language
import semantic
import vision
from analysis_model import GROUPS, analyze, terms, trace_forward

METHOD=r"architecture|framework|method|pipeline|overview|module|design|提出|架构|流程|模块|模型结构|方法"
NOVEL=r"we (?:propose|introduce|present|design)|novel|contribution|our approach|创新|本文|我们提出|贡献|首次"
ROLE={"encoder":"编码输入特征","decoder":"解码特征并恢复输出","attention":"按相关性调整特征权重",
      "fusion":"合并多个特征分支","convolution":"提取局部特征","pooling":"聚合邻域特征",
      "upsample":"提高特征分辨率","downsample":"降低特征分辨率","head":"将特征映射到预测结果",
      "linear":"特征线性投影","pyramid":"聚合多尺度特征","backbone":"提取主干特征"}


FIG = r'(?:图|fig(?:ure)?\.?)\s*'
NUMBER = r'([0-9]{1,4}(?:[.\-][0-9]{1,3})?)(?:\s*\(?([a-z])\)?)?'
CAPTION = re.compile(r'^\s*'+FIG+r'\d+(?:[.-]\d+)?(?:\s*\([a-z]\))?(?!\d)(?!\s*(?:所示|显示|给出|展示|描述|说明|中|为|shows?\b|depicts?\b|illustrates?\b))',re.I)


def target_number(value):
    import unicodedata
    value=unicodedata.normalize('NFKC',value).strip()
    if not value:return ''
    match=re.fullmatch('(?:'+FIG+')?'+NUMBER,value,re.I)
    if not match:raise ValueError('请填写图号，如 2 或 3(b)，也可留空。')
    n,letter=match.groups()
    return n+('('+letter.lower()+')' if letter else '')


def body_text(text,pdf=False):
    """Keep prose, excluding caption paragraphs and nearby short PDF diagram labels."""
    out=[]
    for line in text.splitlines():
        if CAPTION.match(line):
            if pdf:
                # Vector figures often serialize as many short tokens preceding a caption.
                while out and len(out[-1].strip())<36 and not re.search(r'[。.!?！？]|'+FIG+r'\d',out[-1],re.I):
                    out.pop()
            continue
        out.append(line)
    return '\n'.join(out)


def scope(source,figure):
    if not figure:return source
    needle=re.escape(figure).replace(r'\(',r'\s*\(?').replace(r'\)',r'\)?')
    hits=list(re.finditer(FIG+needle+r'(?!\d|[.-]\d)',source,re.I))
    if not hits:
        raise ValueError('正文中找不到所填图号。请粘贴相关方法段或清空图号后重新检索。')
    # Keep the closest discussion and stop at neighbouring figure references.
    references=list(re.finditer(FIG+r'\d+',source,re.I))
    excerpts=[]
    for m in hits[:8]:
        start=max([0,m.start()-480]+[p.end() for p in references if p.start()<m.start()])
        end=min([len(source),m.end()+640]+[p.start() for p in references if p.start()>m.start()])
        before=source.rfind('\n',start,m.start())
        if start and before>=start:start=before+1
        excerpts.append(source[start:end])
    return '\n'.join(excerpts)


def prose_flow(source):
    # Only explicit adjacent transfers qualify. Never connect a list of nouns.
    token=r'(?:[A-Za-z][\w.-]{0,38}|[\u4e00-\u9fff]{1,10}(?:器|层|模块|网络))'
    transfer=r'(?:\s{0,8}(?:的输出(?:特征)?(?:被)?(?:送入|输入到|传入)|连接到)|\s+(?:feeds into|connects to|passes to)\s+)\s*'
    edges=[]
    for pair in re.findall(r'(?<![A-Za-z0-9_\u4e00-\u9fff])(' + token + ')' + transfer + '(' + token + ')',source,re.I):
        pair=tuple(n.rstrip('.') for n in pair)
        if pair[0]!=pair[1] and list(pair) not in edges:edges.append(list(pair))
        if len(edges)>40:return [],[]
    return list(dict.fromkeys(name for pair in edges for name in pair)),edges


def pick_evidence(source,limit=11):
    # Score paragraphs from every section, including late method and appendix details.
    clean=re.sub(r'[ \t]+',' ',source)
    chunks=[clean[i:i+810] for i in range(0,len(clean),760)]
    if len(chunks)<=limit:return clean
    def priority(c):
        return min(6,len(re.findall(NOVEL,c,re.I)))*2+min(10,len(re.findall(METHOD,c,re.I)))+len(terms(c)&set(GROUPS))
    scores=[priority(c) for c in chunks]
    if (semantic.DIR/'model_quantized.onnx').exists():
        prompts=semantic.embed(['作者的主要创新、贡献和方法与以往技术有哪些区别',
                                'architecture and functions of proposed modules and their connections',
                                'the components of the framework and the data flow between stages'])
        # Every paragraph contributes to the choice of evidence, even beyond page 24.
        for start in range(0,len(chunks),64):
            report(28 + 10*start/len(chunks), f"筛选方法与创新证据 · {start}/{len(chunks)} 段")
            batch=chunks[start:start+64]
            vec=semantic.embed([piece for c in batch for piece in (c[:405],c[405:])])
            for i,value in enumerate((vec@prompts.T).reshape(len(batch),-1).max(axis=1)):
                scores[start+i]+=float(value)*16
    chosen=sorted(range(1,len(chunks)),key=lambda i:-scores[i])[:limit-2]
    return '\n'.join(chunks[i] for i in sorted({0,*chosen,len(chunks)-1}))


def clean_value(obj,maxlen=200):
    return re.sub(r'\s+',' ',obj).strip()[:maxlen] if isinstance(obj,str) else ''


def code_roles(source):
    mapped={}
    try:
        tree=ast.parse(source)
    except (ValueError,SyntaxError,RecursionError):return mapped
    classes={n.name:ast.get_source_segment(source,n) or '' for n in tree.body if isinstance(n,ast.ClassDef)}
    for a in ast.walk(tree):
        if not isinstance(a,ast.Assign) or not isinstance(a.value,ast.Call):continue
        for target in a.targets:
            if isinstance(target,ast.Attribute) and isinstance(target.value,ast.Name) and target.value.id=='self':
                op=ast.unparse(a.value.func)
                keys=terms(op+' '+target.attr+' '+classes.get(op,'')[:1800])
                roles=[v for k,v in ROLE.items() if k in keys]
                mapped[target.attr]=' · '.join([op,*roles[:2]])
    return mapped


def source_checker(source):
    """Tolerate PDF ligatures and line wrapping, but keep token boundaries."""
    import unicodedata
    def normal(s):
        return unicodedata.normalize('NFKC',s).replace(chr(173),'').replace('‑','-').replace('‐','-')
    raw=normal(source)
    versions=[clean_value(re.sub(r'(?<=\w)-[ \t]*[\r\n]+[ \t]*(?=\w)',dash,raw),len(raw)) for dash in ('-','')]
    def present(value):
        token=normal(value)
        if not token:return False
        a=r'(?<![a-zA-Z0-9_])' if token[0].isascii() and token[0].isalnum() else ''
        b=r'(?![a-zA-Z0-9_])' if token[-1].isascii() and token[-1].isalnum() else ''
        return any(re.search(a+re.escape(token)+b,v) for v in versions)
    return present


def extract(source,deep,pattern='architecture',api_key='',model='',figure=''):
    report(28, "筛选全文证据")
    target=scope(source,figure)
    evidence=pick_evidence(source,20 if figure else 28 if deep else 11)
    if figure:evidence='目标图号 '+figure+'，仅绘制以下正文对应的部分。\n'+target+'\n补充上下文\n'+evidence
    report(39, "识别模块与数据依赖")
    graph=analyze(target)
    if not deep and not graph['nodes'] and 'forward' not in source and len(target)<400000:
        nodes,edges=prose_flow(target)
        if edges:graph.update(nodes=nodes,edges=edges,note='依据正文明确的输入输出关系提取，请核对。')
    if graph['nodes'] and 'forward' in source:
        graph['code']=code_details(source,graph['nodes'])
    mapped=code_roles(source) if 'self.' in source else {}
    obj={}
    if deep:
        report(43, "整理深度分析材料")
        material=evidence+'\n已识别的模块名：'+'、'.join(graph['nodes'])
        obj=language.read(material,pattern,api_key,model)
    graph.update(figure=figure,pattern=pattern or 'architecture', facts={}, transfers=[])
    report(79, "核对模块名称与功能")
    functions={}
    present=source_checker(source) if deep else None
    modules=obj.get('modules',[])
    for m in modules if isinstance(modules,list) else []:
        if not isinstance(m,dict):continue
        n=clean_value(m.get('name'),64)
        if n and present(n) and re.search(r'[\w\u4e00-\u9fff]',n):
            functions[n]=clean_value(m.get('function'),120)
            facts={'phase':clean_value(m.get('phase'),20)}
            for field in ('input','output'):
                value=clean_value(m.get(field),48)
                if value and present(value):
                    facts[field]=value
            steps=m.get('steps')
            if isinstance(steps,list) and 2<=len(steps)<=5:
                # Never join verified operators across an unsupported step.
                chain=[];best=[]
                for item in steps:
                    t=clean_value(item,65)
                    if t and len(t)<=48 and t.isprintable() and present(t):chain.append(t)
                    else:chain=[]
                    if len(chain)>len(best):best=chain[:]
                if len(best)>=2:facts['steps']=best
            proof=clean_value(m.get('evidence'),140)
            if proof and present(proof):
                facts['evidence']=proof
            graph['facts'][n]=facts
    # A short arrow in a long paper may be a figure legend, not its architecture.
    if (deep and (figure or len(source)>1500) and 'code' not in graph and (figure or len(functions)>len(graph['nodes']))
            and any(e.get('source') in functions and e.get('target') in functions
                    and e.get('source')!=e.get('target') for e in obj.get('edges',[]) if isinstance(e,dict)
                    and isinstance(e.get('source'),str) and isinstance(e.get('target'),str))):
        graph.update(nodes=[],edges=[])
    inferred=not graph['nodes']
    if inferred:
        graph['nodes']=list(functions)[:24] or list(mapped)[:24]
    node_set=set(graph['nodes'])
    graph['facts']={n:f for n,f in graph['facts'].items() if n in node_set}
    for edge in obj.get('edges',[]):
        pair=[edge.get('source'),edge.get('target')] if isinstance(edge,dict) else edge
        if (not isinstance(pair,list) or len(pair)!=2 or pair[0]==pair[1]
                or not all(isinstance(n,str) and n in node_set for n in pair)):
            continue
        if inferred and pair not in graph['edges']:
            graph['edges'].append(pair)
        if pair in graph['edges'] and isinstance(edge,dict):
            caption=clean_value(edge.get('label'),32)
            if caption and present(caption):
                graph['transfers'].append(dict(pair=pair,label=caption))
    if inferred:
        graph['note']='模型从资料归纳的依赖，需核对。' if graph['edges'] else '没有可靠的直接连接证据，预览不补画连线。'
    graph['functions']={}
    for name in graph['nodes']:
        keys=terms(name)
        fallback=next((v for k,v in ROLE.items() if k in keys),'')
        graph['functions'][name]=' · '.join(dict.fromkeys(filter(None,[mapped.get(name),functions.get(name)]))) or fallback
    lines=re.split(r'(?<=[。！？])|(?<=\. )|\n',evidence)
    def evidence_for(pattern):
        return next((clean_value(s) for s in lines if len(s)>18 and re.search(pattern,s,re.I)),'')
    if deep and 'code' not in graph:
        # Allow the visual pass to recover omitted operators from a short verbatim
        # method excerpt. Use only text already selected for the first request.
        for name,fact in graph['facts'].items():
            if fact.get('steps'):continue
            candidates=[line for line in lines if name in line and len(line)>len(name)+14]
            proof=fact.get('evidence','')
            if candidates:
                line=max(candidates,key=lambda line:(bool(proof and proof[:28] in line),bool(re.search(METHOD,line,re.I)),min(len(line),320)))
                start=max(0,line.index(name)-64)
                fact['excerpt']=clean_value(line[start:],350)
            elif proof and name in proof:fact['excerpt']=proof
    graph.update(task=clean_value(obj.get('task'),100),innovation=(clean_value(obj.get('innovation')) or evidence_for(NOVEL)) if re.search(NOVEL,source,re.I) else '',
                 method=clean_value(obj.get('method')) or evidence_for(METHOD),
                 evidence=evidence_for(NOVEL) or evidence_for(METHOD),
                 reader='深度分析 · '+model if obj else '静态分析与原文摘录')
    if deep:
        report(80,'拟定单页构图、主干与创新模块')
        focal=obj.get('focus',[])
        direction=obj.get('direction')
        graph['brief']=dict(
            prompt=clean_value(obj.get('slide_prompt'),1800) or
                '以输入资料为准绘制16:9单页图。突出'+graph['task']+'。'+language.FOCUS[graph['pattern']]+
                '按真实数据流排列主干，并行分支对齐，跳连外绕，突出'+graph['innovation']+'。复用参考形状，保留变量，检查缩印可读性。',
            direction=direction if direction in ('horizontal','vertical') else 'auto',
            focus=[n for n in graph['nodes'] if isinstance(focal,list) and n in focal][:3])
    return graph,evidence


def retrieve(searcher,source,pattern,venue,deep,api_key='',model='',review=None,figure=''):
    graph,evidence=extract(source,deep,pattern,api_key,model,figure)
    if review is not None:
        from paper_demo import apply_review
        report(80,'比对 PDF 原文与本机示例标注')
        apply_review(graph,source,review)
    functions=' '.join(graph['functions'].values())
    focus=' '.join([graph['task'],graph['innovation'],graph['method'],functions])
    phrases=[s for s in [evidence[:500],focus[:530],functions[:400],graph['method']] if s.strip()]
    report(82, "匹配论文语义与视觉布局")
    sem=semantic.compare(phrases)
    _,_,info=vision.load()
    graph.update(semantic=bool(sem))
    q=' '.join([evidence[:850],focus,evidence])
    report(89, "比较网络拓扑与图中文字")
    pool=searcher.search(q,graph,venue,pattern,limit=200,floor=0)
    lexical={r['id']:r for r in pool}
    names=terms(q[:2600]) & set(GROUPS)
    # A shared encoder is weak evidence when the downstream tasks differ.
    denoise=bool(re.search(r'图像去噪|图像降噪|image (?:guided )?denoising',graph['task']+' '+source[:550],re.I))
    # Exclude an identifiable source paper even if it also exists in the gallery.
    identifiers=set(re.findall(r'arxiv\s*[:/]\s*(\d{4}\.\d{4,5})',source[:4000],re.I))
    scored=[]
    for row,title,ocr in searcher.docs:
        if (pattern and row['pattern']!=pattern) or (venue and row['venue']!=venue):continue
        if any(code in row.get('paper','') for code in identifiers):continue
        key=row['id']
        meta=info.get(key,{})
        topo=vision.graph_match(graph,meta)
        sim=sem.get(key,0)
        lex=lexical.get(key,{})
        relevance=0
        if denoise:
            name=row['title']
            if re.search(r'image (?:guided )?denoising|图像去噪',name,re.I):
                relevance=.85
            elif re.search(r'image restoration|图像恢复|图像复原',name,re.I):
                relevance=.64
            elif re.search(r'image (?:super.resolution|deblurring)|low.light image|image enhancement',name,re.I):
                relevance=.40
            elif 'infrared' in names and 'infrared' in title and re.search(r'image|imaging|fusion',name,re.I):
                relevance=.25
        if not relevance and not lex and sim<.49:continue
        coverage=len(names & (title|ocr))/max(1,len(names))
        score=.38*lex.get('relative',0)+.36*max(0,sim)+.13*coverage
        if topo is not None:score+=.13*topo
        reasons=[r for r in lex.get('reasons',[]) if not deep or not r.startswith('对应输入模块')][:2]
        if relevance:
            score+=relevance
            reasons.insert(0,{.85:'同任务 · 图像去噪',.64:'相关任务 · 图像恢复',
                              .40:'相关任务 · 图像增强与重建',.25:'同模态 · 红外'}[relevance])
        if sim>.31:reasons.append('语义相似度 %.2f'%sim)
        if meta:
            reasons.append('%s布局，检测到 %s 个区域、%s 条疑似连接'%(meta['layout'],len(meta['boxes']),len(meta['links'])))
        if topo is not None:reasons.append('拓扑相似度 %.2f'%topo)
        scored.append((score,dict(row,reasons=reasons)))
    scored.sort(key=lambda pair:-pair[0])
    ranked=[r for s,r in scored if s>=.4*scored[0][0]]
    if not graph['nodes']:
        return graph,ranked[:6]
    # Every selectable figure must have at least one verified reusable region.
    from slides import regions, IMAGES
    ready=[]
    for i,row in enumerate(ranked[:30]):
        report(90+6*i/min(30,len(ranked)),f'核对候选图可复用区域 · 已确认 {len(ready)} 张')
        try:
            parts=regions(IMAGES/row['file'])
        except (OSError,ValueError):
            continue
        if parts:
            ready.append(dict(row,reasons=row['reasons']+[f'{len(parts)} 个可复用区域']))
        if len(ready)==6:
            break
    return graph,ready
