"""Compile an evidence-bound drawing specification. Never execute model code."""
from math import isfinite
from copy import deepcopy
from diagram import units, route
from redraw import shape, frame, ref, title
from figure_types import position, source_box


def check(cond):
    if not cond:raise ValueError('排版方案的模块、连线或尺寸未通过核对。')


def number(n,a,b):
    check(type(n) in (int,float) and isfinite(n) and a<=n<=b)
    return n


def at(seq,i):
    check(type(i)==int and 0<=i<len(seq))
    return seq[i]


def rectangle(spec,height):
    x,y,w,h=spec
    number(x,0,960);number(y,0,height)
    number(w,6,961-x);number(h,6,height+1-y)
    return x,y,w,h


def draw(nodes,graph,parts,spec,edit):
    """The model chooses slots, not target names, images or dependencies."""
    height=number(spec.get('height',540),380,640)
    bg=[];annotations=[];used=set();boxes=[]
    profiles={p['key']:dict(p['profile'],key=p['key']) for p in parts if p.get('profile')}
    profiles=list(profiles.values())
    check(1<=len(nodes)<=24 and len(spec['slots'])<=72)
    lookup={str(i):p for i,p in enumerate(nodes)}
    for i,p in enumerate(nodes):
        p['marks']=[]
        for j,c in enumerate(p.get('layers',[])):lookup[f'{i}.{j}']=c
    for slot in spec['slots']:
        k=str(slot['id']);check(k in lookup and k not in used);used.add(k)
        p=lookup[k]
        if 'region' in slot:
            orig=at(parts,slot['region'])
            for field in ('native','art','profile','dash','geometry'):p.pop(field,None)
            p.update(orig,weak=False)
    check(used==set(lookup))
    edit(nodes)
    for item in spec.get('frames',[])[:16]:
        profile=at(profiles,item.get('figure',0))
        idx=item['panel'];at(profile['panels'],idx)
        bg.append(frame(profile,idx,*rectangle(item['rect'],height)))
    order={k:i for i,k in enumerate(lookup)}
    for slot in sorted(spec['slots'],key=lambda row:order[str(row['id'])]):
        k=str(slot['id']);p=lookup[k];parent=lookup[k.split('.')[0]]
        x,y,w,h=rectangle(slot['rect'],height)
        center=x+w/2;middle=y+h/2
        w*=p['scale'];x=center-w/2
        rectangle((x,y,w,h),height)
        for other,l,t,r,b in boxes:
            if other==k.split('.')[0] and '.' in k:
                check(l<=x and t+23<=y and r>=x+w and b>=y+h)
                continue
            check(min(r,x+w)-max(l,x)<2 or min(b,y+h)-max(t,y)<2)
        boxes.append((k,x,y,x+w,y+h))
        position(p,center,middle,w,h)
        marks=parent['marks']
        if p.get('native'):marks.append(shape(p,x,y,w,h))
        else:source_box(marks,p,x,y,w,h)
        vertical=bool(slot.get('rotate',h>w*1.7))
        value=p['display']
        size=number(slot.get('size',14),8,22)
        cx,cy=center,middle
        if parent is p and p.get('layers'):
            cy=y+12;vertical=False
        span=(h if vertical else w)-5
        check(units(value)*7.2<=span)
        check(type(slot.get('bold',False))==bool)
        title(marks,value,cx,cy,span,size,p['ink'],bool(slot.get('bold',p.get('focus'))),vertical)
    # Put a parent before its children, even if the specification was unordered.
    for p in nodes:
        ordered=[p,*p.get('layers',[])]
        check(len(p['marks'])==len(ordered)*2)
        check(all(p['marks'][2*i]['source']==ref(q) for i,q in enumerate(ordered)))
    edges=graph['edges']
    paths=route(nodes,edges)
    check(len(paths)==len(edges))
    byname={p['name']:p for p in nodes}
    def touching(pt,p):
        dx=abs(pt[0]-p['cx'])-p['w']/2;dy=abs(pt[1]-p['cy'])-p['h']/2
        return abs(max(dx,dy))<=5
    for (a,b),pts in zip(edges,paths):
        check(2<=len(pts)<=12)
        for x,y in pts:number(x,0,960);number(y,0,height)
        check(touching(pts[0],byname[a]) and touching(pts[-1],byname[b]))
        for (x,y),(u,v) in zip(pts,pts[1:]):
            check(abs(x-u)<1 or abs(y-v)<1)
            for k,l,t,r,bot in boxes:
                if '.' in k:continue
                check(max(x,u)<=l+2 or min(x,u)>=r-2 or max(y,v)<=t+2 or min(y,v)>=bot-2)
    for entry in spec.get('labels',[])[:40]:
        p=at(nodes,entry['node']);name=p['name'];fact=graph.get('facts',{}).get(name,{})
        label=entry['field'];check(label in ('phase','input','output','op','role'))
        value=(graph['functions'].get(name,'') if label=='role' else
               graph.get('code',{}).get('modules',{}).get(name,{}).get('op','') if label=='op' else fact.get(label,''))
        x,y,w,h=rectangle(entry['rect'],height)
        if any(x<r and x+w>l and y<b and y+h>t for _,l,t,r,b in boxes):continue
        if any(abs(x+w/2-m['x'])<(w+m['w'])/2 and abs(y+h/2-m['y'])<(h+m['font'])/2 for m in annotations):continue
        if value and units(value)*8<=w:title(annotations,value,x+w/2,y+h/2,w,min(14,h*.8),bold=label=='phase')
    for i,p in enumerate(nodes):
        for c,d in zip(p.get('layers',[]),p.get('layers',[])[1:]):
            if abs(c['cx']-d['cx'])<2 and d['y']>c['y']+c['h']+5:
                p['marks'].append(dict(kind='line',a=[c['cx'],c['y']+c['h']],b=[d['cx'],d['y']],color='242424',weight=1,arrow=True))
            elif abs(c['cy']-d['cy'])<2 and d['x']>c['x']+c['w']+5:
                p['marks'].append(dict(kind='line',a=[c['x']+c['w'],c['cy']],b=[d['x'],d['cy']],color='242424',weight=1,arrow=True))
    return dict(nodes=nodes,edges=edges,lines=paths,layout='composed-'+graph['pattern'],pattern=graph['pattern'],height=height,
                background=bg,annotations=annotations,skips=[],lineInk='141414',weight=1.3)


def attempt(nodes,graph,parts,spec,edit):
    if not isinstance(spec,dict) or not spec.get('slots'):return None
    try:
        return draw(deepcopy(nodes),graph,parts,spec,edit)
    except (KeyError,TypeError,ValueError,IndexError,AttributeError,OverflowError):
        return None
