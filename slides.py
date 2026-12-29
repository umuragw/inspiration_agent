"""Compose a one-page editable presentation from identified reference regions only."""
from collections import Counter, OrderedDict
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
from pptx.enum.shapes import MSO_CONNECTOR, MSO_SHAPE
from pptx.enum.dml import MSO_LINE_DASH_STYLE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN, MSO_AUTO_SIZE
from pptx.dml.color import RGBColor
from pptx.oxml.xmlchemy import OxmlElement

from analysis_model import terms
from figure_types import TYPES, compose
from progress import report, tracked
from library_tools import IMAGES,ROOT
import vision
import semantic
import slide_brief
import reference
import redraw
import copy_engine
from source_art import extract, artwork
from base64 import b64decode


def place(nodes,links,graph=None):
    return compose(nodes,links,{'pattern':'architecture',**(graph or {}),'edges':links})


@lru_cache(96)
def regions(file):
    """Use an OCR label only if its center is inside a real detected region."""
    from ocr import cache_labels
    key=file.stem
    if key.startswith('tpl-'):
        with Image.open(file) as img:return reference.template(img.convert('RGB'),key)
    rows=cache_labels(file,ROOT/'labels')
    with Image.open(file) as source:
        img=source.convert('RGB')
        meta=vision.load()[2].get(key) or vision.features(source)
    measured=reference.measure(img,key,rows)
    if measured:return measured
    sx,sy=img.width/meta['size'][0],img.height/meta['size'][1]
    pieces=[]
    for idx,(x,y,w,h) in enumerate(meta['boxes']):
        left,top,right,bottom=[round(a) for a in (x*sx,y*sy,(x+w)*sx,(y+h)*sy)]
        bounds=[left,top,min(right,img.width),min(bottom,img.height)]
        words=[(a,b,c,d,s) for a,b,c,d,s in rows if left<=(a+c)/2<=right and top<=(b+d)/2<=bottom
               and c-a<(right-left)*1.5 and re.search('[a-zA-Z]{2}|[\u4e00-\u9fff]',s)]
        if not words:continue
        name=' '.join(word[-1] for word in words)[:96]
        if name.lower().startswith(('figure ','table ','fig.','(a)','(b)')):continue
        original=extract(img,bounds,words)
        if original:
            pieces.append(dict(key=key,box=idx,label=name,**original))
    return pieces


def choose(graph,parts):
    targets=graph['nodes']
    if not targets:
        raise ValueError("资料里没有可确认的模块名。请补充含模块名的论文方法段或模型代码。")
    if not parts:raise ValueError('候选图文件已变更，请重新检索。')
    if len(targets)>24:raise ValueError("模型超过单页可读容量，请仅提供要展示的主干代码或方法段。")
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
    if len({p['key'] for p in parts})!=1:raise ValueError('请只使用一张参考图。')
    def fit(i,j):
        p=parts[j]
        left,top,right,bottom=p['bounds']
        resolution=min(1,(right-left)/165,(bottom-top)/56)
        proportion=min(1,p['aspect']/1.8,4/p['aspect'])
        return matrix[i,j]+.10*resolution+.07*proportion
    used=Counter()
    mapped={}
    for i in sorted(range(len(names)),key=lambda k:-matrix[k].max()):
        j=max(range(len(parts)),key=lambda j:fit(i,j)-.45*used[j])
        used[j]+=1
        mapped[i]=dict(parts[j],name=targets[i],weak=bool(matrix[i,j]<.42))
    return [mapped[i] for i in range(len(targets))]


def expand(graph, picked, parts):
    """Expand complete code blocks, sharing reference artwork when necessary."""
    details=graph.get('code',{}).get('modules',{})
    for p in picked:
        layers=details.get(p['name'],{}).get('layers',[])
        if not layers:
            layers=[dict(name=s) for s in graph.get('facts',{}).get(p['name'],{}).get('steps',[])]
        if not 2<=len(layers)<=5:
            continue
        options=[r for r in parts if r['aspect']>1.15] or parts
        mapped=choose(dict(nodes=[s['name'] for s in layers],functions={}),options)
        for region,layer in zip(mapped,layers):
            region.update(layer)
        p['layers']=mapped


def source_id(p):
    return p['key']+'#'+str(p['box'])


def customize(picked,options,edits):
    """Apply user choices only to existing slots. Keep dataflow names immutable."""
    if len({ref.rsplit('#',1)[0] for ref in options})!=1:raise ValueError('每次只能使用一张参考图。')
    slots={}
    for i,p in enumerate(picked):
        slots[str(i)]=p
        for j,child in enumerate(p.get('layers',[])):
            slots[f'{i}.{j}']=child
    if not isinstance(edits,dict) or edits.keys()-slots.keys():
        raise ValueError('不能新增模块，请重新选择参考区域。')
    occurrences=Counter()
    for slot,p in slots.items():
        change=edits.get(slot,{})
        p["edited"]=slot in edits
        if not isinstance(change,dict) or change.keys()-{'source','display','shape','width','tone'}:
            raise ValueError('无法识别模块设置。')
        ref=change.get('source',source_id(p))
        if not isinstance(ref,str) or ref not in options:
            raise ValueError('该区域不属于本次选定的参考图。')
        if ref!=source_id(p):
            for field in ("profile","native","art","dash","geometry"):
                p.pop(field,None)
            p.update(options[ref])
            p['weak']=False
        name=change.get('display',p.get('alias',p['name']))
        shape=change.get('shape','original')
        repeat=occurrences[ref]
        occurrences[ref]+=1
        tone=change.get('tone',p.get('preferred_tone','auto'))
        width=change.get('width',p.get('preferred_width',100 if p.get('native') else (100,85,105)[repeat%3]))
        if (not isinstance(name,str) or not name.strip() or len(name)>64 or not name.isprintable()
                or tone not in slide_brief.TONES or shape not in ('original','round','square') or width not in (85,100,105)):
            raise ValueError('请检查展示名称、形状和宽度。')
        variant=('keep','cool','warm','mint','violet','light')[repeat%6] if tone=='auto' else tone
        p.update(slot=slot,display=name.strip(),shape=shape,scale=width/100,
                 tone=tone,variant=variant,repeat=repeat)
        if shape!='original':
            p['rounded']=shape=='round'


def validate_sources(plan,options,assets=None):
    """Validate each rendered instance against its source, allowing reuse."""
    if len({ref.rsplit('#',1)[0] for ref in options})!=1:raise ValueError('来源必须为同一张参考图。')
    for m in plan['background']+plan['annotations']+plan.get('foreground',[]):
        if m['kind'] in ('text','line'):continue
        if m['kind']=='image' and m.get('art') and m['art']==(assets or {}).get(m['asset']):continue
        if not redraw.verified(m,options):raise ValueError('存在没有来源的图形。')
    for p in plan['nodes']:
        refs=[p,*p.get('layers',[])]
        boxes=[m for m in p['marks'] if m['kind'] not in ('text','line')]
        if len(boxes)!=len(refs):
            raise ValueError('模块数量与原图区域不一致。')
        for part,box in zip(refs,boxes):
            ref=source_id(part)
            original=options.get(ref)
            if original and original.get('native'):
                if (part.get('geometry')!=original.get('geometry') or any(part.get(k)!=original[k] for k in ('bounds','fill','label','ink','stroke','native'))
                        or box!=redraw.shape(part,*(box[k] for k in ('x','y','w','h')))):
                    raise ValueError('参考图形与所选区域不一致。')
                continue
            if (not original or box.get('source')!=ref or box['kind']!='module'
                    or not original.get('art')
                    or any(part[k]!=original[k] for k in ('bounds','label','art','ink'))
                    or box['art']!=artwork(part)):
                raise ValueError('模块来源无效，请重新选择候选图。')



def powerpoint(plan,items):
    deck=Presentation()
    deck.slide_width=Pt(960)
    deck.slide_height=Pt(plan.get('height',540))
    slide=deck.slides.add_slide(deck.slide_layouts[6])
    notes=[TYPES[plan['pattern']]]
    deck.core_properties.title=notes[0]

    def connector(shapes,a,b,color,arrow=True,width=1.8,dash=False):
        shape=shapes.add_connector(MSO_CONNECTOR.STRAIGHT,*[Pt(c) for c in a+b])
        shape.shadow.inherit=False
        shape.line.color.rgb=RGBColor.from_string(color)
        shape.line.width=Pt(width)
        if dash:shape.line.dash_style=MSO_LINE_DASH_STYLE.DASH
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
        if t.get('rotation'):shape.rotation=t['rotation']
        run.font.name=t.get('family','Microsoft YaHei')
        run.font.size=Pt(t['font'])
        run.font.bold=t['bold']
        run.font.italic=t.get('italic',False)
        run.font.color.rgb=RGBColor.from_string(t['ink'])

    def paint(shapes,m):
        if m['kind']=='text':
            return write(shapes,m)
        if m['kind']=='line':
            return connector(shapes,m['a'],m['b'],m['color'],m['arrow'],m['weight'],m.get('dash'))
        if m['kind'] in ('frame','native'):
            geometry=MSO_SHAPE.ROUNDED_RECTANGLE if m['r'] else MSO_SHAPE.RECTANGLE
            geometry={'ellipse':MSO_SHAPE.OVAL,'diamond':MSO_SHAPE.DIAMOND,
                      'hexagon':MSO_SHAPE.HEXAGON,'parallelogram':MSO_SHAPE.PARALLELOGRAM,
                      'can':MSO_SHAPE.CAN,'cube':MSO_SHAPE.CUBE,'trapezoid':MSO_SHAPE.TRAPEZOID}.get(m.get('geometry'),geometry)
            shape=shapes.add_shape(geometry,*[Pt(m[k]) for k in ('x','y','w','h')])
            shape.name='Reference '+m['source']
            shape.shadow.inherit=False
            if m['r']:shape.adjustments[0]=m['r']/min(m['w'],m['h'])
            if m['fill']:
                shape.fill.solid()
                shape.fill.fore_color.rgb=RGBColor.from_string(m['fill'])
            else:shape.fill.background()
            if m['stroke']:
                shape.line.color.rgb=RGBColor.from_string(m['stroke'])
                shape.line.width=Pt(m['weight'])
                if m['dash']:shape.line.dash_style=MSO_LINE_DASH_STYLE.DASH
            else:shape.line.fill.background()
            return
        if m['kind'] not in ('module','image') or not m.get('art'):
            raise ValueError('缺少候选模块的原图，无法导出。')
        image=BytesIO(b64decode(m['art'],validate=True))
        shape=shapes.add_picture(image,*[Pt(m[k]) for k in ('x','y','w','h')])
        shape.name='Reference '+m['source']

    def cite(p):
        row=items[p['key']]
        notes.append(f"{p['display']} ({p['name']}) ← {p['label']} | {source_id(p)} | {row['title']} | {row['paper']} | {p['bounds']}")

    notes.extend(plan.get("credits",[]))
    notes.extend(f"{a} → {b}" for a,b in plan['edges'])
    for mark in plan['background']:
        paint(slide.shapes,mark)
    for idx,pts in enumerate(plan['lines']):
        style=plan['styles'][idx] if plan.get('styles') else {}
        for i,(a,b) in enumerate(zip(pts,pts[1:])):
            connector(slide.shapes,a,b,style.get('color') or plan.get('lineInk') or ('216D68' if idx in plan['skips'] else '405668'),
                      i==len(pts)-2,style.get('weight',plan.get('weight',1.8)),style.get('dash',bool(plan.get('lineInk') and idx in plan['skips'])))
    for t in plan['annotations']:
        write(slide.shapes,t)
    for p in plan['nodes']:
        cite(p)
        group=slide.shapes.add_group_shape()
        group.name=f"{p['display']} | {p['key']} #{p['box']}"
        if p.get('detail') and not plan.get('private'):
            notes.append(' · '.join(p['detail']))
        for j,m in enumerate(p['marks']):
            if plan['layout']=='two-pass' and m['kind']=='native':
                if j:group=slide.shapes.add_group_shape()
                group.name=p['marks'][j+1]['text']+' | '+m['source']
            elif j==p.get('panelStart'):
                group=slide.shapes.add_group_shape()
                group.name=p['display']+' · 细节'
            paint(group.shapes,m)
        for child in p.get('layers',[]):
            cite(child)
    for mark in plan.get('foreground',[]):paint(slide.shapes,mark)
    slide.notes_slide.notes_text_frame.text='\n'.join(notes)
    buf=BytesIO()
    deck.save(buf)
    buf.seek(0)
    return buf


def register(app,items,credentials=None):
    cache=OrderedDict()
    lock=threading.Lock()
    def remember(graph,rows,auth=None,uploaded=None,previews=None):
        key=secrets.token_urlsafe(20)
        with lock:
            now=time.monotonic()
            for k in list(cache):
                if now-cache[k]['time']>3600:cache.pop(k)
            cache[key]=dict(time=now,previews=previews or {},uploaded=uploaded,graph=graph,auth=auth,designs={},mutex=threading.Lock(),ids={r['id'] for r in rows},plan=None)
            while len(cache)>32:cache.popitem(last=False)
        return key

    @app.post('/reference')
    @tracked
    def replace_reference():
        state=cache.get(request.form.get('ticket',''))
        if not state or time.monotonic()-state['time']>3600:
            return jsonify(error='分析记录已过期，请重新提交资料。'),400
        picture=request.files.get('reference')
        if len(request.files.getlist('reference'))!=1 or not picture:return jsonify(error='请选择一张参考图。'),400
        try:
            key='upload-'+secrets.token_hex(10)
            report(12,'读取参考图，测量布局、模块和配色')
            previews={}
            parts=reference.uploaded(picture.stream,key,previews if state['auth'] else None)
            row=dict(id=key,title='上传的参考图',paper='',pattern=state['graph']['pattern'])
            ticket=remember(state['graph'],[row],state['auth'],parts,previews)
            return jsonify(ticket=ticket,rows=[row])
        except ValueError as exc:
            return jsonify(error=str(exc)),400

    def sources(state,key):
        return state['uploaded'] or regions(IMAGES/items[key]['file'])

    @app.post('/generate')
    @tracked
    def generate():
        report(4,'核对所选候选图')
        data=request.get_json(silent=True)
        if not isinstance(data,dict) or not isinstance(data.get('ticket'),str):
            return jsonify(error='请先检索参考图。'),400
        state=cache.get(data.get('ticket',''))
        keys=data.get('ids',[])
        if not state or time.monotonic()-state['time']>3600:
            return jsonify(error="检索记录已过期，请重新检索。"),400
        if (not isinstance(keys,list) or len(keys)!=1 or not isinstance(keys[0],str)
                or keys[0] not in state['ids']):
            return jsonify(error='请从本次候选图中选择且仅选择一张参考图。'),400
        try:
            key=keys[0]
            report(12,'识别所选参考图的文字、轮廓、分区与颜色')
            parts=sources(state,key)
            if any(p['key']!=key for p in parts):raise ValueError('参考图来源不一致。')
            report(53,f'匹配模块功能 · 已识别 {len(parts)} 个区域')
            picked=choose(state['graph'],parts)
            profile=redraw.primary(parts)
            if profile:
                redraw.align(picked,parts,profile,state['graph'])
            expand(state['graph'],picked,parts)
            def preview(k):
                if state['uploaded']:return state['previews'][k]
                with Image.open(IMAGES/items[k]['file']) as img:return reference.thumbnail(img)
            design=slide_brief.refine(state,keys,parts,credentials,picked,preview)
            graph=slide_brief.apply_design(state['graph'],picked,parts,design)
            for p in picked:
                extra=design.get('details',{}).get(p['name'])
                if extra and not p.get('layers'):
                    expand(dict(facts={p['name']:dict(steps=extra)}),[p],parts)
            overrides=data.get('overrides',{})
            if not isinstance(overrides,dict) or any(not isinstance(v,str) for v in overrides.values()):
                raise ValueError("无效的参考模块。")
            if overrides.keys()-set(state['graph']['nodes']):
                raise ValueError('只能替换已有模块。')
            options={source_id(p):p for p in parts}
            if any(value not in options for value in overrides.values()):raise ValueError('选择的模块不属于本次参考图。')
            report(65,'匹配内部算子与可用参考区域')
            pattern=state['graph']['pattern']
            report(76,'编排'+TYPES[pattern])
            def edit(nodes):
                edits=data.get('edits',{})
                if overrides and isinstance(edits,dict):
                    edits={**{str(i):dict(source=overrides[n]) for i,n in enumerate(graph['nodes']) if n in overrides},**edits}
                customize(nodes,options,edits)
            plan,notice=copy_engine.compose(picked,graph,parts,design,edit)
            picked=plan['nodes']
            if state['auth'] and not any(p.get('layers') for p in picked) and not graph.get('transfers'):
                notice+=' 未找到可核对的连续子层或传递变量，仅展示已确认的模块和依赖。'
            plan.update(private=bool(state['auth']),notice=notice)
            if (plan['pattern']!=pattern or plan['edges']!=state['graph']['edges'] or len(plan['lines'])!=len(plan['edges'])
                    or [p['name'] for p in plan['nodes']]!=state['graph']['nodes']):
                raise ValueError('模块或依赖与输入资料不一致。')
            report(94,'核对来源并整理单页预览')
            validate_sources(plan,options)
            plan['reference']=key
            plan['options']=[dict(id=k,label=p['label'],key=p['key'],box=p['box']) for k,p in options.items()]
            plan['version']=secrets.token_hex(8)
            catalog={key:dict(title='上传的参考图',paper='')} if state['uploaded'] else items
            report(97,'检查单页 PPTX 的可编辑对象和文字')
            deck=copy_engine.check_slide(powerpoint(plan,catalog),plan)
            state['plan']=(plan['version'],plan['pattern'],deck.getvalue())
            # Send only the rendered artwork, once per reference.
            def public(obj):
                keep={'key','box','label','name','bounds','slot','display','shape','scale','tone','repeat','weak','marks'}
                return {k:v for k,v in obj.items() if k in keep}
            nodes=[dict(public(p),layers=[public(c) for c in p.get('layers',[])]) for p in picked]
            return jsonify(dict(plan,nodes=nodes))
        except ValueError as exc:
            return jsonify(error=str(exc)),400

    @app.get('/pptx/<ticket>/<version>')
    def download(ticket,version):
        state=cache.get(ticket)
        saved=state and state['plan']
        if not saved or time.monotonic()-state['time']>3600 or saved[0]!=version:
            return jsonify(error='预览已过期，请重新生成。'),404
        return send_file(BytesIO(saved[2]),download_name='inspiration_agent_'+saved[1]+'.pptx',
                         as_attachment=True,mimetype='application/vnd.openxmlformats-officedocument.presentationml.presentation')
    return remember
