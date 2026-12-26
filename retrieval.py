"""Fuse grounded language evidence, code dependencies and figure measurements."""
import ast
from contextlib import closing
from collections import Counter
from io import BytesIO
import re
from zipfile import ZipFile
import logging
import numpy as np
from PIL import Image

from progress import report
from diagram import code_details
import language
import semantic
import vision
from analysis_model import GROUPS, analyze, terms, trace_forward

LOG=logging.getLogger(__name__)
METHOD=r"architecture|framework|method|pipeline|overview|module|design|提出|架构|流程|模块|模型结构|方法"
NOVEL=r"we (?:propose|introduce|present|design)|novel|contribution|our approach|创新|本文|我们提出|贡献|首次"
ROLE={"encoder":"编码输入特征","decoder":"解码特征并恢复输出","attention":"按相关性调整特征权重",
      "fusion":"合并多个特征分支","convolution":"提取局部特征","pooling":"聚合邻域特征",
      "upsample":"提高特征分辨率","downsample":"降低特征分辨率","head":"将特征映射到预测结果",
      "linear":"特征线性投影","pyramid":"聚合多尺度特征","backbone":"提取主干特征"}


def pictures(upload):
    """Select method illustrations, including vector regions above PDF captions."""
    if not upload or not upload.filename:return []
    stream=upload.stream
    stream.seek(0)
    ext=upload.filename.lower().split('.')[-1]
    refs=[]
    try:
        if ext=='docx':
            with ZipFile(stream) as z:
                for part in z.infolist():
                    if not part.filename.startswith("word/media/") or part.file_size>12_000_000:continue
                    if not part.filename.lower().endswith(('.jpg','.png','.jpeg')):continue
                    with Image.open(BytesIO(z.read(part))) as im:
                        if 50000<im.width*im.height<18000000:
                            refs.append(vision.features(im))
                    if len(refs)>=16:break
        elif ext=='pdf':
            import pypdfium2 as pdfium
            with pdfium.PdfDocument(stream) as pdf:
                for i in range(len(pdf)):
                    report(18 + 9*i/len(pdf), f"扫描插图 · {i+1}/{len(pdf)} 页")
                    with closing(pdf[i]) as page:
                        with closing(page.get_textpage()) as tp:
                            raw=tp.get_text_range()
                            match=re.search(r'(?:Figure|Fig\.?|图)\s*\d+[.:： ]{0,3}[^\r\n]{0,180}',raw,re.I)
                            if not match or not re.search(METHOD,raw[match.start():match.end()+120],re.I):continue
                            pos=tp.get_charbox(match.start())
                        for obj in page.get_objects(filter=[pdfium.raw.FPDF_PAGEOBJ_IMAGE]):
                            if len(refs)>=10:break
                            left,bottom,right,top=obj.get_bounds()
                            if right-left<125 or top-bottom<60 or abs(bottom-pos[3])>100:continue
                            bm=obj.get_bitmap(render=True)
                            refs.append(vision.features(bm.to_pil().copy()))
                            del bm  # Let PDFium release the foreign buffer after its last view.
                        w,h=page.get_size()
                        if pos[3]>h*.84 or w*h>2500000:continue
                        left,right=(w*.04,w*.96)
                        if pos[0]>w*.48:left=w*.49
                        elif pos[0]<w*.12 and len(match.group())<88:right=w*.51
                        area=(left,pos[3]+4,w-right,max(h*.055,h-pos[3]-h*.42))
                        bitmap=page.render(scale=1.7,crop=area)
                        refs.append(vision.features(bitmap.to_pil()))
                        bitmap.close()
                    if len(refs)>=10:break
    except Exception:
        LOG.warning('Some illustrations could not be parsed')
    return sorted((v for v in refs if len(v['boxes'])>=2),key=lambda v:len(v['links'])+len(v['boxes'])/4,reverse=True)[:3]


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


def extract(source,deep,pattern='architecture',api_key='',model=''):
    report(28, "筛选全文证据")
    evidence=pick_evidence(source,28 if deep else 11)
    report(39, "识别模块与数据依赖")
    graph=analyze(source)
    if graph['nodes'] and 'forward' in source:
        graph['code']=code_details(source,graph['nodes'])
    mapped=code_roles(source) if 'self.' in source else {}
    obj={}
    if deep:
        report(43, "整理深度分析材料")
        material=evidence+'\n已识别的模块名：'+'、'.join(graph['nodes'])
        obj=language.read(material,pattern,api_key,model)
    graph.update(pattern=pattern or 'architecture', facts={}, transfers=[])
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
    if (deep and len(source)>1500 and 'code' not in graph and len(functions)>len(graph['nodes'])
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


def retrieve(searcher,source,pattern,venue,refs,deep,api_key='',model='',review=None):
    graph,evidence=extract(source,deep,pattern,api_key,model)
    if review is not None:
        from paper_demo import apply_review
        report(80,'比对 PDF 原文与本机示例标注')
        apply_review(graph,source,review)
    functions=' '.join(graph['functions'].values())
    focus=' '.join([graph['task'],graph['innovation'],graph['method'],functions])
    phrases=[s for s in [evidence[:500],focus[:530],functions[:400],graph['method']] if s.strip()]
    report(82, "匹配论文语义与视觉布局")
    sem=semantic.compare(phrases)
    visual=vision.similarity(refs)
    _,_,info=vision.load()
    graph.update(illustrations=len(refs),semantic=bool(sem))
    q=' '.join([evidence[:850],focus,evidence])
    report(89, "比较网络拓扑与图中文字")
    pool=searcher.search(q,graph,venue,pattern,limit=200,floor=0)
    lexical={r['id']:r for r in pool}
    names=terms(q[:2600]) & set(GROUPS)
    # A shared encoder is weak evidence when the downstream tasks differ.
    denoise=bool(re.search(r'图像去噪|图像降噪|image (?:guided )?denoising',graph['task']+' '+source[:550],re.I))
    scored=[]
    for row,title,ocr in searcher.docs:
        if (pattern and row['pattern']!=pattern) or (venue and row['venue']!=venue):continue
        key=row['id']
        meta=info.get(key,{})
        topo=vision.graph_match(graph,meta)
        sim=sem.get(key,0)
        v=visual.get(key,0)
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
        if not relevance and not lex and sim<.49 and v<.84:continue
        coverage=len(names & (title|ocr))/max(1,len(names))
        score=.38*lex.get('relative',0)+.36*max(0,sim)+.13*coverage
        if topo is not None:score+=.13*topo
        if refs:score+=.27*v
        reasons=[r for r in lex.get('reasons',[]) if not deep or not r.startswith('对应输入模块')][:2]
        if relevance:
            score+=relevance
            reasons.insert(0,{.85:'同任务 · 图像去噪',.64:'相关任务 · 图像恢复',
                              .40:'相关任务 · 图像增强与重建',.25:'同模态 · 红外'}[relevance])
        if sim>.31:reasons.append('语义相似度 %.2f'%sim)
        if meta:
            reasons.append('%s布局，检测到 %s 个区域、%s 条疑似连接'%(meta['layout'],len(meta['boxes']),len(meta['links'])))
        if topo is not None:reasons.append('拓扑相似度 %.2f'%topo)
        if refs:reasons.append('插图版式相似度 %.2f'%v)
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
