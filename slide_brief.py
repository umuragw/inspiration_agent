"""Keep the two-step design private. Only checked visual choices reach rendering."""
from collections import Counter
import hmac
from time import monotonic
import language
import vision
from progress import report

TONES=('auto','keep','warm','cool','light')


def description(graph,parts,picked,refs):
    meta=vision.load()[2]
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
            geometry=p.get('geometry','rect'),bounds=p['bounds'],aspect=round(p['aspect'],2),fill=p['fill'],ink=p['ink'],
            stroke=p['stroke'],rounded=p['rounded']))
    nodes=[dict(node=i,name=n,role=graph['functions'].get(n,''),
                **{k:v for k,v in graph.get('facts',{}).get(n,{}).items() if k!='evidence'})
           for i,n in enumerate(graph['nodes'])]
    for node,p in zip(nodes,picked):
        node['layers']=[q['name'] for q in p.get('layers',[])]
    return dict(pattern=graph['pattern'],target=graph.get('figure',''),draft=graph['brief'],task=graph.get('task',''),
                method=graph.get('method',''),innovation=graph.get('innovation',''),
                nodes=nodes,edges=graph['edges'],labels=graph.get('transfers',[]),
                figures=images,regions=regions)


def recovered_steps(graph,answer):
    result={}
    details=answer.get('details')
    for item in details[:24] if isinstance(details,list) else []:
        if not isinstance(item,dict):continue
        idx=item.get('node');steps=item.get('steps')
        if type(idx)!=int or not 0<=idx<len(graph['nodes']) or not isinstance(steps,list) or not 2<=len(steps)<=5:continue
        name=graph['nodes'][idx];fact=graph.get('facts',{}).get(name,{})
        excerpt=fact.get('excerpt','')
        if not excerpt or fact.get('steps'):continue
        cursor=0
        for step in steps:
            if (not isinstance(step,str) or not step.strip() or not step.isprintable() or len(step)>48
                    or step in graph['nodes']):break
            pos=excerpt.find(step,cursor)
            if pos<0:break
            cursor=pos+len(step)
        else:result[name]=steps
    return result


def refine(state,keys,parts,credentials,picked,preview):
    if len(keys)!=1 or any(p['key']!=keys[0] for p in parts):
        raise ValueError('每次只能使用一张参考图。')
    graph=state['graph']
    if not state.get('auth'):
        return {}
    selection=tuple(keys)
    with state['mutex']:
        if selection in state['designs']:
            return state['designs'][selection]
        report(57,'结合所选图的形状、配色与布局微调单页方案')
        expected,model=state['auth']
        handle,key=credentials()
        if not hmac.compare_digest(expected,handle):
            raise ValueError('密钥已更换，请重新分析资料。')
        payload=description(graph,parts,picked,selection)
        try:
            images=[preview(k) for k in selection]
        except (KeyError,OSError):
            raise ValueError('无法读取所选参考图，请重新选择图片。') from None
        started=monotonic()
        report(59,'视觉模型正在比对参考图与资料中的模块')
        try:
            answer=language.refine(payload,key,model,images)
            # Rendering uses the structured data. Missing prose is harmless.
            scene=answer.get('scene')
            if not isinstance(scene,dict) or not isinstance(scene.get('slots'),list) or not scene['slots']:
                scene=None
            design=dict(mapping={},scene=scene,details=recovered_steps(graph,answer))
            if answer.get('direction') in ('horizontal','vertical'):
                design['direction']=answer['direction']
            names=graph['nodes']
            if isinstance(answer.get('focus'),list):
                design['focus']=[names[i] for i in answer['focus'] if type(i)==int and 0<=i<len(names)][:3]
            rows=answer.get('assignments')
            for row in rows if isinstance(rows,list) else []:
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
                raise language.ModelError('模型未返回可用的模块映射或布局坐标，请重新生成。')
        except language.ModelError as exc:
            raise ValueError(f'视觉排版失败（{monotonic()-started:.1f} 秒，{len(images)} 张参考图）。{exc}') from None
        except (ValueError,TypeError,AttributeError):
            raise ValueError('视觉排版失败。无法解析模型返回的排版字段，请重新生成。') from None
        state['designs'][selection]=design
        return design


def apply_design(graph,picked,parts,design):
    options={(p['key'],p['box']):p for p in parts}
    for i,row in design.get('mapping',{}).items():
        p=options.get((row['key'],row['box']))
        if p:
            for field in ('profile','native','art','dash','geometry'):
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
