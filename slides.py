"""Compose a one-page editable presentation from identified reference regions only."""
from collections import OrderedDict
from io import BytesIO
import math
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
from library_tools import IMAGES,ROOT
import vision
import semantic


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
        mapped[targets[i]]=dict(parts[j],name=targets[i],weak=bool(matrix[i,j]<.42))
    return [mapped[n] for n in targets]


def place(nodes,links):
    """Keep all names, arrow directions and sources fixed across preview and export."""
    byname={p['name']:p for p in nodes}
    depth={}
    for _ in nodes:
        for n in byname:
            incoming=[a for a,b in links if b==n]
            if all(a in depth for a in incoming):
                depth[n]=max([0]+[1+depth[a] for a in incoming])
    if len(depth)!=len(nodes):
        raise ValueError("资料中有循环依赖，无法可靠地排成单页，请使用展开循环后的代码。")
    n=len(nodes)
    levels=max(depth.values())+1
    if not links or levels>6 or max(list(depth.values()).count(i) for i in range(levels))>6:
        ordered=sorted(nodes,key=lambda p:depth[p['name']])
        cols=min(6,max(1,math.ceil(math.sqrt(n*1.6))))
        rows=math.ceil(n/cols)
        groups=[ordered[i*cols:(i+1)*cols] for i in range(rows)]
        for r,row in enumerate(groups):
            for j,p in enumerate(row):
                p.update(cx=480+(j-(len(row)-1)/2)*864/cols,cy=270+(r-(rows-1)/2)*390/rows,
                         cw=864/cols,ch=390/rows)
    else:
        for level in range(levels):
            group=[p for p in nodes if depth[p['name']]==level]
            for j,p in enumerate(group):
                p.update(cx=480+(level-(levels-1)/2)*874/levels,cy=270+(j-(len(group)-1)/2)*360/len(group),
                         cw=874/levels,ch=360/len(group))
    for p in nodes:
        w=min(196,p['cw']*.78)
        h=min(max(48,w/max(1.5,p['aspect'])),98,p['ch']*.72)
        units=sum(1 if ord(c)>255 else .59 for c in p['name'])
        font=round(min(19,(w-12)/max(1,units),h*.48),1)
        if font<7:raise ValueError("有模块名称过长，无法在一页内清晰展示。请用较短的模块名。")
        p.update(x=p['cx']-w/2,y=p['cy']-h/2,w=w,h=h,font=font)
    segments=[]
    for a,b in links:
        A,B=byname[a],byname[b]
        if B['cx']>A['cx'] and abs(B['cx']-A['cx'])<A['cw']*1.45:
            x,y=A['x']+A['w'],A['cy']
            u,v=B['x'],B['cy']
            pts=[[x,y],[u,v]]
        elif abs(A['cx']-B['cx'])<1 and B['cy']>A['cy']:
            pts=[[A['cx'],A['y']+A['h']],[B['cx'],B['y']]]
        elif B['cx']>A['cx'] and abs(A['cy']-B['cy'])<1:
            lane=max(24,min(p['y'] for p in nodes)-64-10*(len(segments)%4))
            pts=[[A['cx'],A['y']],[A['cx'],lane],[B['cx'],lane],[B['cx'],B['y']]]
        else:
            lane=52+7*(len(segments)%6)
            right=A['x']+A['w']+12
            left=B['x']-12
            pts=[[right-12,A['cy']],[right,A['cy']],[right,lane],[left,lane],[left,B['cy']],[left+12,B['cy']]]
        segments.append(pts)
    return dict(nodes=nodes,lines=segments,edges=links)


def powerpoint(plan,items):
    deck=Presentation()
    deck.slide_width=Pt(960)
    deck.slide_height=Pt(540)
    slide=deck.slides.add_slide(deck.slide_layouts[6])
    for pts in plan['lines']:
        for i,(a,b) in enumerate(zip(pts,pts[1:])):
            shape=slide.shapes.add_connector(MSO_CONNECTOR.STRAIGHT,*[Pt(c) for c in a+b])
            shape.line.color.rgb=RGBColor.from_string('405668')
            shape.line.width=Pt(1.8)
            if i==len(pts)-2:
                end=OxmlElement('a:tailEnd')
                end.set('type','triangle')
                shape.line._get_or_add_ln().append(end)
    notes=[]
    for p in plan['nodes']:
        kind=MSO_SHAPE.ROUNDED_RECTANGLE if p['rounded'] else MSO_SHAPE.RECTANGLE
        shape=slide.shapes.add_shape(kind,*[Pt(p[k]) for k in ['x','y','w','h']])
        shape.name=p['name']+' | '+p['key']+' #'+str(p['box'])
        shape.fill.solid()
        shape.fill.fore_color.rgb=RGBColor.from_string(p['fill'])
        shape.line.color.rgb=RGBColor.from_string(p['stroke'])
        shape.line.width=Pt(1.35)
        frame=shape.text_frame
        frame.margin_top=frame.margin_bottom=frame.margin_left=frame.margin_right=Pt(0)
        frame.word_wrap=False
        frame.auto_size=MSO_AUTO_SIZE.NONE
        frame.vertical_anchor=MSO_ANCHOR.MIDDLE
        para=frame.paragraphs[0]
        para.alignment=PP_ALIGN.CENTER
        run=para.add_run()
        run.text=p['name']
        run.font.name='Microsoft YaHei'
        run.font.size=Pt(p['font'])
        run.font.bold=True
        run.font.color.rgb=RGBColor.from_string(p['ink'])
        row=items[p['key']]
        notes.append(f"{p['name']} ← {p['label']} | {row['title']} | {row['paper']} | {p['bounds']}")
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
    def generate():
        data=request.get_json() or {}
        state=cache.get(data.get('ticket',''))
        keys=data.get('ids',[])
        if not state or time.monotonic()-state['time']>3600:
            return jsonify(error="检索记录已过期，请重新检索。"),400
        if not isinstance(keys,list) or not keys or not all(isinstance(k,str) and k in state['ids'] for k in keys):
            return jsonify(error="请从本次候选图中选择素材。"),400
        try:
            parts=[p for k in dict.fromkeys(keys) for p in regions(IMAGES/items[k]['file'])]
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
            plan=place(picked,state['graph']['edges'])
            plan['unused']=[items[k]['title'] for k in keys if k not in {p['key'] for p in picked}]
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
        return send_file(powerpoint(state['plan'],items),download_name='inspiration_agent.pptx',
                         as_attachment=True,mimetype='application/vnd.openxmlformats-officedocument.presentationml.presentation')
    return remember
