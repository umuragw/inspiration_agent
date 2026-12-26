"""Keep the two-step design private. Only checked visual choices reach rendering."""
from collections import Counter
import hmac
import language
import vision
from progress import report

TONES=('auto','keep','warm','cool','light')


def description(graph,parts,picked=()):
    meta=vision.load()[2]
    refs=list(dict.fromkeys(p['key'] for p in parts))
    images=[]
    for key in refs:
        profile=next((p['profile'] for p in parts if p['key']==key and p.get('profile')),None)
        if profile:
            images.append(profile)
            continue
        row=meta.get(key,{})
        images.append(dict(layout=row.get('layout',''),size=row.get('size',[]),
                           boxes=len(row.get('boxes',[])),connections=len(row.get('links',[]))))
    regions=[]
    for i,p in enumerate(parts):
        regions.append(dict(region=i,figure=refs.index(p['key']),label=p['label'],
            bounds=p['bounds'],aspect=round(p['aspect'],2),fill=p['fill'],ink=p['ink'],
            stroke=p['stroke'],rounded=p['rounded']))
    nodes=[dict(node=i,name=n,role=graph['functions'].get(n,''),
                **{k:v for k,v in graph.get('facts',{}).get(n,{}).items() if k!='evidence'})
           for i,n in enumerate(graph['nodes'])]
    for node,p in zip(nodes,picked):
        node['layers']=[q['name'] for q in p.get('layers',[])]
    return dict(pattern=graph['pattern'],draft=graph['brief'],task=graph.get('task',''),
                method=graph.get('method',''),innovation=graph.get('innovation',''),
                nodes=nodes,edges=graph['edges'],labels=graph.get('transfers',[]),
                figures=images,regions=regions)


def refine(state,keys,parts,credentials,picked=(),preview=None):
    graph=state['graph']
    if not state.get('auth'):
        return {}
    selection=(bool(preview),tuple(keys))
    with state['mutex']:
        if selection in state['designs']:
            return state['designs'][selection]
        report(57,'结合所选图的形状、配色与布局微调单页方案')
        expected,model=state['auth']
        try:
            handle,key=credentials()
            if not hmac.compare_digest(expected,handle):
                raise ValueError('密钥已更换。')
            payload=description(graph,parts,picked)
            if preview:
                report(59,'视觉模型正在比对参考图与资料中的模块')
                images=[preview(k) for k in dict.fromkeys(p['key'] for p in parts)]
                answer=language.refine(payload,key,model,images)
            else:
                answer=language.refine(payload,key,model)
            if not isinstance(answer.get('prompt'),str) or not answer['prompt'].strip():
                raise ValueError('微调结果不完整。')
            design=dict(prompt=answer['prompt'][:2200],mapping={},scene=answer.get('scene'))
            if answer.get('direction') in ('horizontal','vertical'):
                design['direction']=answer['direction']
            names=graph['nodes']
            if isinstance(answer.get('focus'),list):
                design['focus']=[names[i] for i in answer['focus'] if type(i)==int and 0<=i<len(names)][:3]
            for row in (answer.get('assignments') or []):
                if not isinstance(row,dict):
                    continue
                i,j=row.get('node'),row.get('region')
                if type(i)!=int or type(j)!=int or not 0<=i<len(names) or not 0<=j<len(parts):
                    continue
                p=parts[j]
                design['mapping'][i]=dict(key=p['key'],box=p['box'],
                    width=row.get('width') if row.get('width') in (85,100,105) else 100,
                    tone=row.get('tone') if row.get('tone') in TONES else 'auto')
            if not design['mapping'] and not design.get('scene'):
                raise ValueError('没有有效的样式映射。')
        except (ValueError,TypeError,AttributeError):
            if preview:return dict(notice='视觉排版失败，已使用本地排版。请检查模型是否支持图像输入。')
            design=dict(notice='模型未完成样式微调，已根据初版方案和所选图在本地排版。')
        state['designs'][selection]=design
        return design


def apply_design(graph,picked,parts,design):
    options={(p['key'],p['box']):p for p in parts}
    for i,row in design.get('mapping',{}).items():
        p=options.get((row['key'],row['box']))
        if p:
            for field in ('profile','native','art','dash'):
                picked[i].pop(field,None)
            picked[i].update(p,preferred_width=row['width'],preferred_tone=row['tone'])
    draft=graph.get('brief',{})
    direction=design.get('direction',draft.get('direction','auto'))
    if direction=='auto' and draft:
        meta=vision.load()[2]
        layouts=Counter(meta.get(p['key'],{}).get('layout') for p in picked)
        main=layouts.most_common(1)[0][0]
        direction={'横向':'horizontal','纵向':'vertical'}.get(main,'auto')
    focus=design.get('focus',draft.get('focus',[]))
    for p in picked:
        p['focus']=p['name'] in focus
    return dict(graph,direction=direction)
