"""Compose a one-page editable presentation from identified reference regions only."""
from collections import OrderedDict
from io import BytesIO
import re
import secrets
import threading
import time
from functools import lru_cache
from pathlib import Path

from flask import jsonify, request, send_file
import numpy as np
from PIL import Image
from pptx import Presentation
from pptx.util import Pt
from pptx.enum.shapes import MSO_SHAPE, MSO_CONNECTOR
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN, MSO_AUTO_SIZE
from pptx.dml.color import RGBColor
from pptx.oxml.xmlchemy import OxmlElement

from analysis_model import terms
from figure_types import TYPES, compose
from progress import report, tracked
from library_tools import IMAGES,ROOT
import vision
import semantic


def place(nodes,links,graph=None):
    return compose(nodes,links,{'pattern':'architecture',**(graph or {}),'edges':links})


def rgb(color):
    return ''.join('%02X'%int(c) for c in color)


@lru_cache(96)
def regions(file):
    """Use an OCR label only if its center is inside a real detected region."""
    from ocr import cache_labels
    key=file.stem
    rows=cache_labels(file,ROOT/'labels')
    with Image.open(file) as source:
        img=source.convert('RGB')
        meta=vision.load()[2].get(key) or vision.features(source)
    sx,sy=img.width/meta['size'][0],img.height/meta['size'][1]
    pieces=[]
    for idx,(x,y,w,h) in enumerate(meta['boxes']):
        left,top,right,bottom=[round(a) for a in (x*sx,y*sy,(x+w)*sx,(y+h)*sy)]
        bounds=[left,top,min(right,img.width),min(bottom,img.height)]
        words=[s for a,b,c,d,s in rows if left<=(a+c)/2<=right and top<=(b+d)/2<=bottom
               and c-a<(right-left)*1.5 and re.search('[a-zA-Z]{2}|[\u4e00-\u9fff]',s)]
        if not words:continue
        name=' '.join(words)[:96]
        if name.lower().startswith(('figure ','table ','fig.','(a)','(b)')):continue
        sample=np.asarray(img.crop(bounds).resize((48,32)))
        middle=sample[3:-3,3:-3].reshape(-1,3)
        base=np.median(middle,axis=0)
        border=np.vstack([sample[0],sample[-1],sample[:,0],sample[:,-1]])
        stroke=np.percentile(border,10,axis=0)
        if np.linalg.norm(stroke-base)<55:stroke=base*.55
        corners=sample[[0,0,-1,-1],[0,-1,0,-1]]
        rounded=bool(np.mean(np.linalg.norm(corners.astype(float)-base,axis=1))>32)
        pieces.append(dict(key=key,box=idx,bounds=bounds,label=name,fill=rgb(base),stroke=rgb(stroke),
                           rounded=rounded,aspect=w/h,ink='FFFFFF' if base.mean()<125 else '162735'))
    return pieces


def choose(graph,parts):
    targets=graph['nodes']
    if not targets:
        raise ValueError("资料里没有可确认的模块名。请补充含模块名的论文方法段或模型代码。")
    if not parts:raise ValueError("所选图没有识别到带文字的模块边框，请选择其他候选图。")
    if len(targets)>24:raise ValueError("模型超过单页可读容量，请仅提供要展示的主干代码或方法段。")
    if len(parts)<len(targets):
        raise ValueError(f"资料含 {len(targets)} 个模块，所选图只识别到 {len(parts)} 个可用模块。请增加候选图。")
    names=[n+' '+graph['functions'].get(n,'') for n in targets]
    labels=[p['label'] for p in parts]
    matrix=np.zeros((len(names),len(labels)))
    if (semantic.DIR/'model_quantized.onnx').exists():
        vectors=semantic.embed(names+labels)
        matrix=vectors[:len(names)]@vectors[len(names):].T
    for i,name in enumerate(names):
        keys=terms(name)
        for j,label in enumerate(labels):
            matrix[i,j]+=.45*len(keys&terms(label))+.8*(targets[i].lower() in label.lower())
            for role,aliases in {'encoder':'patch merging|patch partition|downsampl|backbone|embed',
                                 'decoder':'patch expanding|upsampl|reconstruct|prediction',
                                 'attention':'transformer|attn|self.attention|multi.head',
                                 'fusion':'concat|merge|combination'}.items():
                if role in keys and re.search(aliases,label,re.I):
                    matrix[i,j]+=.75
    used=set()
    mapped={}
    for i in sorted(range(len(names)),key=lambda k:-matrix[k].max()):
        j=max((j for j in range(len(parts)) if j not in used),key=lambda j:matrix[i,j])
        used.add(j)
        mapped[i]=dict(parts[j],name=targets[i],weak=bool(matrix[i,j]<.42))
    return [mapped[i] for i in range(len(targets))]


def expand(graph, picked, parts):
    """Allocate unused source regions to complete Sequential blocks, never partial ones."""
    occupied = {(p['key'],p['box']) for p in picked}
    free = [p for p in parts if (p['key'],p['box']) not in occupied]
    details = graph.get('code',{}).get('modules',{})
    for p in picked:
        layers = details.get(p['name'],{}).get('layers',[])
        if not 2 <= len(layers) <= min(5,len(free),24-len(occupied)):
            continue
        mapped = choose(dict(nodes=[s['name'] for s in layers],functions={}),free)
        for region, layer in zip(mapped,layers):
            region.update(layer)
            occupied.add((region['key'],region['box']))
        p['layers'] = mapped
        free = [p for p in free if (p['key'],p['box']) not in occupied]


def powerpoint(plan,items):
    deck=Presentation()
    deck.slide_width=Pt(960)
    deck.slide_height=Pt(540)
    slide=deck.slides.add_slide(deck.slide_layouts[6])
    notes=[TYPES[plan['pattern']]]
    deck.core_properties.title=notes[0]

    def connector(shapes,a,b,color,arrow=True,width=1.8):
        shape=shapes.add_connector(MSO_CONNECTOR.STRAIGHT,*[Pt(c) for c in a+b])
        shape.shadow.inherit=False
        shape.line.color.rgb=RGBColor.from_string(color)
        shape.line.width=Pt(width)
        if arrow:
            end=OxmlElement('a:tailEnd')
            end.set('type','triangle')
            shape.line._get_or_add_ln().append(end)

    def write(shapes,t,shape=None):
        if shape is None:
            shape=shapes.add_textbox(Pt(t['x']-t['w']/2),Pt(t['y']-.75*t['font']),Pt(t['w']),Pt(t['font']*1.5))
        frame=shape.text_frame
        frame.margin_top=frame.margin_bottom=frame.margin_left=frame.margin_right=Pt(0)
        frame.word_wrap=False
        frame.auto_size=MSO_AUTO_SIZE.NONE
        frame.vertical_anchor=MSO_ANCHOR.MIDDLE
        para=frame.paragraphs[0]
        para.alignment=PP_ALIGN.CENTER
        run=para.add_run()
        run.text=t['text']
        run.font.name='Microsoft YaHei'
        run.font.size=Pt(t['font'])
        run.font.bold=t['bold']
        run.font.color.rgb=RGBColor.from_string(t['ink'])

    def paint(shapes,m):
        if m['kind']=='text':
            return write(shapes,m)
        if m['kind']=='line':
            return connector(shapes,m['a'],m['b'],m['color'],m['arrow'],m['weight'])
        oval=m['kind']=='oval'
        kind=MSO_SHAPE.OVAL if oval else MSO_SHAPE.ROUNDED_RECTANGLE if m['r'] else MSO_SHAPE.RECTANGLE
        shape=shapes.add_shape(kind,*[Pt(m[k]) for k in ('x','y','w','h')])
        if m['r'] and not oval:
            shape.adjustments[0]=m['r']/min(m['w'],m['h'])
        shape.shadow.inherit=False
        shape.fill.solid()
        shape.fill.fore_color.rgb=RGBColor.from_string(m['fill'])
        if m['stroke']:
            shape.line.color.rgb=RGBColor.from_string(m['stroke'])
            shape.line.width=Pt(m['weight'])
        else:
            shape.line.fill.background()

    def cite(p):
        row=items[p['key']]
        notes.append(f"{p['name']} ← {p['label']} | {row['title']} | {row['paper']} | {p['bounds']}")

    for mark in plan['background']:
        paint(slide.shapes,mark)
    for idx,pts in enumerate(plan['lines']):
        for i,(a,b) in enumerate(zip(pts,pts[1:])):
            connector(slide.shapes,a,b,'216D68' if idx in plan['skips'] else '405668',i==len(pts)-2)
    for t in plan['annotations']:
        write(slide.shapes,t)
    for p in plan['nodes']:
        cite(p)
        group=slide.shapes.add_group_shape()
        group.name=f"{p['name']} | {p['key']} #{p['box']}"
        for m in p['marks']:
            paint(group.shapes,m)
        for child in p.get('layers',[]):
            cite(child)
    slide.notes_slide.notes_text_frame.text='\n'.join(notes)
    buf=BytesIO()
    deck.save(buf)
    buf.seek(0)
    return buf


def register(app,items):
    cache=OrderedDict()
    lock=threading.Lock()
    def remember(graph,rows):
        key=secrets.token_urlsafe(20)
        with lock:
            now=time.monotonic()
            for k in list(cache):
                if now-cache[k]['time']>3600:cache.pop(k)
            cache[key]=dict(time=now,graph=graph,ids={r['id'] for r in rows},plan=None)
            while len(cache)>32:cache.popitem(last=False)
        return key

    @app.post('/generate')
    @tracked
    def generate():
        report(4,'核对所选候选图')
        data=request.get_json() or {}
        state=cache.get(data.get('ticket',''))
        keys=data.get('ids',[])
        if not state or time.monotonic()-state['time']>3600:
            return jsonify(error="检索记录已过期，请重新检索。"),400
        if not isinstance(keys,list) or not keys or not all(isinstance(k,str) and k in state['ids'] for k in keys):
            return jsonify(error="请从本次候选图中选择素材。"),400
        try:
            parts=[]
            keys=list(dict.fromkeys(keys))
            for index,k in enumerate(keys):
                report(8+44*index/len(keys),f'识别原图文字与模块边界 · 第 {index+1}/{len(keys)} 张')
                parts.extend(regions(IMAGES/items[k]['file']))
            report(53,f'匹配模块功能 · 已识别 {len(parts)} 个区域')
            picked=choose(state['graph'],parts)
            overrides=data.get('overrides',{})
            if not isinstance(overrides,dict) or any(not isinstance(v,str) for v in overrides.values()):
                raise ValueError("无效的参考模块。")
            options={p['key']+'#'+str(p['box']):p for p in parts}
            for i,p in enumerate(picked):
                if p['name'] in overrides:
                    candidate=options.get(overrides[p['name']])
                    if not candidate:raise ValueError("选择的模块不属于本次参考图。")
                    picked[i]=dict(candidate,name=p['name'],weak=False)
            if len({(p['key'],p['box']) for p in picked})!=len(picked):
                raise ValueError("同一个原图区域已被其他模块使用，请换一个区域。")
            report(65,'匹配内部算子与可用参考区域')
            pattern=state['graph']['pattern']
            if pattern == 'architecture':
                expand(state['graph'],picked,parts)
            report(76,'编排'+TYPES[pattern])
            plan=place(picked,state['graph']['edges'],state['graph'])
            report(94,'核对来源并整理单页预览')
            used={r['key'] for p in picked for r in [p,*p.get('layers',[])]}
            plan['unused']=[items[k]['title'] for k in keys if k not in used]
            plan['options']=[dict(id=k,label=p['label'],key=p['key'],box=p['box']) for k,p in options.items()]
            plan['version']=secrets.token_hex(8)
            state['plan']=plan
            return jsonify(plan)
        except ValueError as exc:
            return jsonify(error=str(exc)),400

    @app.get('/pptx/<ticket>/<version>')
    def download(ticket,version):
        state=cache.get(ticket)
        if not state or time.monotonic()-state['time']>3600 or not state['plan'] or state['plan']['version']!=version:
            return jsonify(error='预览已过期，请重新生成。'),404
        plan=state['plan']
        return send_file(powerpoint(plan,items),download_name='inspiration_agent_'+plan['pattern']+'.pptx',
                         as_attachment=True,mimetype='application/vnd.openxmlformats-officedocument.presentationml.presentation')
    return remember
