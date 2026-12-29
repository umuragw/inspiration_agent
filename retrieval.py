"""Fuse grounded language evidence, code dependencies and figure measurements."""
import ast
import re

from progress import report
import textwrap
import language
import semantic
from ranking import FOCUS, rank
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


def body_text(text,pdf=False,figure=''):
    """Keep prose, excluding caption paragraphs and nearby short PDF diagram labels."""
    out=[]
    # If the figure is specified, stop at the preceding prose boundary even
    # for long vector labels, and skip wrapped caption lines conservatively.
    number=figure.split('(')[0]
    target=re.compile(r'^\s*'+FIG+re.escape(number)+r'(?!\d|[.-]\d)',re.I) if number else None
    wrapped=False
    for line in text.splitlines():
        if CAPTION.match(line):
            if target and target.match(line):
                if pdf:
                    while out and not re.search(r'[。！？!?]\s*$|[a-z]\.\s*$|'+FIG+r'\d',out[-1],re.I):
                        out.pop()
                wrapped=bool(pdf and len(line.strip())>=40 and not re.search(r'[。.!?！？]\s*$',line))
                continue
            if pdf:
                # Vector figures often serialize as many short tokens preceding a caption.
                while out and len(out[-1].strip())<36 and not re.search(r'[。.!?！？]|'+FIG+r'\d',out[-1],re.I):
                    out.pop()
            continue
        if wrapped:
            if not line.strip() or re.search(FIG+r'\d',line,re.I):wrapped=False
            else:
                wrapped=not re.search(r'[。.!?！？]\s*$',line) and len(line.strip())>=40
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


def pick_evidence(source,limit=11,pattern='architecture'):
    # Score paragraphs from every section, including late method and appendix details.
    clean=re.sub(r'[ \t]+',' ',source)
    chunks=[clean[i:i+810] for i in range(0,len(clean),760)]
    if len(chunks)<=limit:return clean
    prompt = FOCUS[pattern][1]
    important = terms(prompt)
    def priority(c):
        return min(6,len(re.findall(NOVEL,c,re.I)))*2+min(10,len(re.findall(METHOD,c,re.I)))+len(terms(c)&set(GROUPS))+2*len(terms(c)&important)
    scores=[priority(c) for c in chunks]
    if (semantic.DIR/'model_quantized.onnx').exists():
        prompts=semantic.embed(['作者的主要创新、贡献和方法与以往技术有哪些区别',
                                'architecture and functions of proposed modules and their connections',
                                prompt])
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


def code_details(source, names):
    """Only use declarations belonging to the owner of the traced forward."""
    try:
        tree = ast.parse(textwrap.dedent(source))
    except (ValueError, SyntaxError, RecursionError):
        return {}
    methods = [n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == 'forward']
    if not methods:
        return {}
    method = methods[-1]
    owner = next((c for c in ast.walk(tree) if isinstance(c, ast.ClassDef) and method in c.body), None)
    info = {n: {} for n in names}

    def attr(node):
        if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and node.value.id == 'self':
            return node.attr

    def operator(call):
        return ast.unparse(call.func).split('.')[-1]

    def parameters(call):
        values = [ast.unparse(x) for x in [*call.args, *call.keywords]]
        return ', '.join(v for v in values if re.fullmatch(r'[\w=., ()+-]{1,32}', v))[:160]

    if owner:
        for init in owner.body:
            if not isinstance(init, ast.FunctionDef) or init.name != '__init__':
                continue
            for s in init.body:
                if not isinstance(s, (ast.Assign, ast.AnnAssign)) or not isinstance(s.value, ast.Call):
                    continue
                target = attr(s.targets[0] if isinstance(s, ast.Assign) else s.target)
                if target not in info:
                    continue
                op = operator(s.value)
                info[target].update(op=op, params=parameters(s.value))
                if op == 'Sequential' and all(isinstance(x, ast.Call) for x in s.value.args):
                    info[target]['layers'] = [dict(name=operator(x), params=parameters(x)) for x in s.value.args]
                    info[target]['params'] = ''
    for s in method.body:
        if isinstance(s, ast.Assign) and isinstance(s.value, ast.Call) and isinstance(s.targets[0], ast.Name):
            name = attr(s.value.func)
            if name in info:
                info[name]['out'] = s.targets[0].id
    for call in ast.walk(method):
        if isinstance(call, ast.Call) and attr(call.func) in info:
            details = info[attr(call.func)]
            details['inputs'] = [n.id for arg in call.args for n in ast.walk(arg) if isinstance(n,ast.Name)]
            if len(call.args)==1 and isinstance(call.args[0],ast.Call):
                expr = ast.unparse(call.args[0])
                if re.fullmatch(r'(?:torch\.)?(?:cat|concat|stack)\(\[[\w, ]+\](?:, (?:dim=)?-?\d+)?\)',expr):
                    details['merge'] = expr
            args = [ast.unparse(x) for x in [*call.args, *call.keywords]]
            if args and all(re.fullmatch(r'[\w=.+* ]{1,24}', a) for a in args):
                info[attr(call.func)]['args'] = args
    return dict(title=owner.name if owner else '', modules=info)


def extract(source,deep,pattern='architecture',api_key='',model='',figure=''):
    pattern = pattern or 'architecture'
    report(28, '筛选'+FOCUS[pattern][0]+'证据')
    target=scope(source,figure)
    evidence=pick_evidence(source,20 if figure else 28 if deep else 11,pattern)
    if figure:evidence='目标图号 '+figure+'，重点检索以下正文对应的方法。\n'+target+'\n补充上下文\n'+evidence
    report(39, '识别'+FOCUS[pattern][0])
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
        graph['note']='模型从资料归纳的依赖，需核对。' if graph['edges'] else '没有可靠的直接连接证据。'
    graph['functions']={}
    for name in graph['nodes']:
        keys=terms(name)
        fallback=next((v for k,v in ROLE.items() if k in keys),'')
        graph['functions'][name]=' · '.join(dict.fromkeys(filter(None,[mapped.get(name),functions.get(name)]))) or fallback
    lines=re.split(r'(?<=[。！？])|(?<=\. )|\n',evidence)
    def evidence_for(pattern):
        return next((clean_value(s) for s in lines if len(s)>18 and re.search(pattern,s,re.I)),'')
    graph.update(task=clean_value(obj.get('task'),100),innovation=(clean_value(obj.get('innovation')) or evidence_for(NOVEL)) if re.search(NOVEL,source,re.I) else '',
                 method=clean_value(obj.get('method')) or evidence_for(METHOD),
                 evidence=evidence_for(NOVEL) or evidence_for(METHOD),
                 reader='深度分析 · '+model if obj else '静态分析与原文摘录')
    return graph,evidence


def retrieve(searcher,source,pattern,venue,deep,api_key='',model='',review=None,figure='',period=None):
    graph,evidence=extract(source,deep,pattern,api_key,model,figure)
    if review is not None:
        from paper_demo import apply_review
        report(80,'比对 PDF 原文与本机示例标注')
        apply_review(graph,source,review)
    return graph, rank(searcher,source,graph,evidence,pattern,venue,period)
