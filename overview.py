"""A dependency overview with operator insets derived from the selected figure."""
from copy import deepcopy
from math import ceil
from diagram import depth_map, route, units
from figure_types import TYPES, info, position, line, separate_ports
from redraw import block, title, frame


def sparse(plan,graph,profile):
    if not plan or not profile or not graph.get('brief'):return False
    if any(p.get('layers') for p in plan['nodes']):return False
    if any(m['kind']=='frame' for m in plan['background']) or plan['annotations']:return False
    return bool(profile['panels'] or graph.get('facts') or graph.get('transfers'))


def panel_for(profile,p):
    def score(item):
        i,q=item
        l,t,r,b=q['bounds']
        count=0
        for child in p.get('layers',[]) or [p]:
            x,y,u,v=child['bounds']
            if child['key']==profile['key'] and l<=x and t<=y and u<=r and v<=b:count+=1
        return count,-abs(q['children']-len(p.get('layers',[]))),-i
    return max(enumerate(profile['panels']),key=score)[0]


def inset(p,profile,bg,x,y,w,h,horizontal):
    marks=p['marks'];p['panelStart']=len(marks)
    color='242424'
    if profile['panels']:
        border=frame(profile,panel_for(profile,p),x,y,w,h)
        bg.append(border)
        if sum(bytes.fromhex(border['stroke']))<510:color=border['stroke']
    name=p['display']
    if p['phase'] and p['phase']!=name and units(p['phase']+name)*11<w-40:
        name=p['phase']+'  ·  '+name
    cx=x+w/2
    title(marks,name,cx,y+16,w-18,15,color,True)
    y+=30;h-=36
    for field in ('src','dst'):
        value=p[field]
        if not value or h<98 or units(value)*8>w-16:continue
        title(marks,value,cx,y+10 if field=='src' else y+h-9,w-16,12,color)
        if field=='src':y+=21
        h-=21
    children=p.get('layers',[])
    if not children:
        value=p['op'] or p['role']
        if value and units(value)*8<=w-16:title(marks,value,cx,y+h/2,w-16,13,color)
        return
    horizontal=horizontal and w>=len(children)*87
    span=(w-16 if horizontal else h)/len(children)
    last=None
    for i,c in enumerate(children):
        if horizontal:
            a=x+8+span*(i+.5);b=y+h/2
            cw=min(span-14,(span-19)*c['scale']);ch=min(h-6,max(34,cw/max(1.4,c['aspect'])))
        else:
            a=cx;b=y+span*(i+.5)
            ch=min(44,span*.72);cw=min(w-16,min(w-20,max(100,units(c['display'])*13+21,ch*c['aspect']))*c['scale'])
        if last is not None:
            if horizontal:line(marks,last,b,a-cw/2,b,color,1.05,True)
            else:line(marks,a,last,a,b-ch/2,color,1.05,True)
        block(marks,c,a,b,cw,ch)
        last=a+cw/2 if horizontal else b+ch/2


def stacks(nodes,graph,profile,depth):
    """Fit target chains to adjacent upright panels. Keep all cross-lane edges."""
    if graph['pattern']=='pipeline':return
    cores=sorted((p for p in nodes if p.get('layers')),key=lambda p:depth[p['name']])
    if not 2<=len(cores)<=4:return
    panels=[]
    for i,panel in sorted(enumerate(profile['panels']),key=lambda q:q[1]['bounds'][0]):
        l,t,r,b=panel['bounds']
        if panel['children']<2 or b-t<(r-l)*.84:continue
        if panels and l<profile['panels'][panels[-1]]['bounds'][2]-5:continue
        panels.append(i)
    if len(panels)<len(cores):return
    owners={p['name']:i for i,p in enumerate(cores)}
    for _ in nodes:
        for p in nodes:
            if p['name'] in owners:continue
            near=[n for n in p['parents']+p['children'] if n in owners]
            if not near:continue
            distance=min(abs(depth[p['name']]-depth[n]) for n in near)
            neighbors={owners[n] for n in near if abs(depth[p['name']]-depth[n])==distance}
            if len(neighbors)==1:owners[p['name']]=neighbors.pop()
    if len(owners)!=len(nodes):return
    bg=[];notes=[];pitch=912/len(cores);height=590
    lanes=[]
    for i,core in enumerate(cores):
        col=sorted((p for p in nodes if owners[p['name']]==i),key=lambda p:depth[p['name']])
        if any(a['name'] not in b['parents'] for a,b in zip(col,col[1:])):return
        if len(col)>5:return
        lanes.append(col)
    # Place endpoints on the same side of the panel as their measured sources.
    votes=[]
    for p in nodes:
        if p.get('layers') or p['key']!=profile['key']:continue
        y=(p['bounds'][1]+p['bounds'][3])/2
        _,t,_,b=profile['panels'][panels[owners[p['name']]]]['bounds']
        if not p['parents']:votes.append(y>(t+b)/2)
        if not p['children']:votes.append(y<(t+b)/2)
    up=sum(votes)>len(votes)/2
    title(bg,graph.get('task') or TYPES[graph['pattern']],480,22,890,19,bold=True)
    for i,(col,core) in enumerate(zip(lanes,cores)):
        cx=24+pitch*(i+.5);width=min(342,pitch-62)
        y=height-48 if up else 48;sign=-1 if up else 1
        before=col.index(core);after=len(col)-1-before
        extent=min(482-(before+after)*68,72+len(core['layers'])*66)
        if extent<42+len(core['layers'])*31:return
        for p in col:
            if p is not core:
                w=min(width,max(width*.64,units(p['display'])*14+32)*p['scale'])
                position(p,cx,y+sign*19,w,38)
                block(p['marks'],p,cx,p['cy'],w,38);y+=sign*68
                continue
            position(p,cx,y+sign*extent/2,width,extent)
            border=frame(profile,panels[i],p['x'],p['y'],width,extent)
            bg.append(border)
            head=min(width-24,(width-40)*p['scale'])
            block(p['marks'],p,cx,y+sign*25,head,32)
            children=p['layers'];step=(extent-48)/len(children)
            last=None
            for j,c in enumerate(children):
                cy=y+sign*(45+step*(j+.5));h=min(step-12,max(24,min(44,width*.68/c['aspect'])))
                w=min(width-30,max(width*.63,units(c['display'])*14+24)*c['scale'])
                block(p['marks'],c,cx,cy,w,h)
                if last is not None:line(p['marks'],cx,last,cx,cy-sign*h/2,'202020',1.15,True)
                last=cy+sign*h/2
            y+=sign*(extent+30)
        for p,field,side in [(col[0],'src',-sign),(col[-1],'dst',sign)]:
            if p[field] and not (field=='dst' and p['children'] or field=='src' and p['parents']):title(notes,p[field],cx,p['cy']+side*(p['h']/2+15),width,13)
    edges=graph['edges'];paths=route(nodes,edges)
    labels={tuple(r['pair']):r['label'] for r in graph.get('transfers',[])}
    for edge,pts in zip(edges,paths):
        label=labels.get(tuple(edge))
        if not label:continue
        for (x,y),(a,b) in zip(pts,pts[1:]):
            if y==b and abs(a-x)>units(label)*9+8:
                title(notes,label,(a+x)/2,y-12,abs(a-x)-8,12);break
            if x==a and abs(y-b)>=26 and units(label)*9<pitch*.35:
                title(notes,label,x+pitch*.2,(y+b)/2,pitch*.35,12);break
    return dict(nodes=nodes,edges=edges,lines=paths,layout='stacks-'+graph['pattern'],pattern=graph['pattern'],
                height=height,background=bg,annotations=notes,template=profile['key'],skips=[],lineInk='202020',weight=1.4)


def compose(original,graph,profile,edit):
    nodes=deepcopy(original);links=graph['edges'];kind=graph['pattern']
    rich=[p for p in nodes if p.get('layers')]
    if not rich and not (graph.get('brief') and graph.get('facts')):return
    if not profile:
        profile=dict(key=nodes[0]['key'],panels=[],layout='横向',bars=0)
    edit(nodes)
    for p in nodes:info(p,graph)
    depth=depth_map(nodes,links)
    if links and profile['panels']:
        plan=stacks(deepcopy(nodes),graph,profile,depth)
        if plan:return plan
    ranks=[[p for p in nodes if depth[p['name']]==i] for i in range(max(depth.values())+1)]
    compact=len(ranks)>8 or max(map(len,ranks))>4 or not links
    if compact:
        ordered=[p for rank in ranks for p in rank]
        ncols=min(7,max(3,ceil(len(nodes)/4)))
        ranks=[ordered[i:i+ncols] for i in range(0,len(nodes),ncols)]
        if links:
            for row in ranks[1::2]:row.reverse()
    ordered=[p for rank in ranks for p in rank]
    rich=[p for p in ordered if p.get('layers')]
    if not rich and profile['panels']:
        rich=[p for p in ordered if sum(bool(p[k]) for k in ('src','dst','role','op'))>=2][:4]
    if len(rich)>12 or (len(rich)>6 and max(map(len,ranks))>4):
        raise ValueError('这组模块的子层过多，无法在单页清晰展示。请缩小资料范围，保留要展示的方法段。')
    bg=[];notes=[];panels=profile['panels']
    rows=ceil(len(rich)/6)
    height=640 if rows==2 or len(ranks)>6 or max(map(len,ranks))>3 else 540
    bottom=height-24
    if rich:bottom=height-(min(302,132+max(len(p.get('layers',[])) for p in rich)*37) if rows==1 else 393)
    task=graph.get('task') or graph.get('code',{}).get('title') or TYPES[kind]
    title(bg,task,480,22,899,19,bold=True)
    top=47
    vertical=compact or (not rich and kind=='pipeline' and len(ranks)<=6)
    if panels and kind!='framework':
        i=max(range(len(panels)),key=lambda i:panels[i]['children'])
        bg.append(frame(profile,i,12,top,936,bottom-top))
    for i,rank in enumerate(ranks):
        cw=916/(len(rank) if vertical else len(ranks))
        ch=(bottom-top-16)/(len(ranks) if vertical else len(rank))
        if kind=='framework' and not vertical:
            if panels:bg.append(frame(profile,panel_for(profile,rank[0]),27+cw*i,top,cw-10,bottom-top))
            phase=' / '.join(dict.fromkeys(p['phase'] for p in rank if p['phase']))
            if phase:title(bg,phase,22+cw*(i+.5),top+15,cw-18,14,bold=True)
            ch-=24/len(rank)
        for j,p in enumerate(rank):
            cx=22+cw*((j if vertical else i)+.5)
            cy=bottom-8-ch*(len(ranks if vertical else rank)-(i if vertical else j)-.5)
            tall=kind=='architecture' and p['aspect']<.72 and ch>110
            h=min(ch-26,153 if tall else max(38,min(86,130/max(1.6,p['aspect']))))
            w=min(cw-34,(max(35,h*p['aspect']) if tall else max(95,min(210,units(p['display'])*16+24,h*p['aspect']+100)))*p['scale'])
            if h<15:raise ValueError('分支太多，无法在同一页清楚排下主干和子层。请聚焦主要方法。')
            position(p,cx,cy,w,h)
            block(p['marks'],p,cx,cy,w,h,tall)
    paths=route(nodes,links)
    if not compact:separate_ports(nodes,links,depth,paths,vertical)
    def caption(text,x,y,w):
        if not text or units(text)*8>w or y<40 or y>bottom-5:return
        if any(abs(y-m['y'])<15 and abs(x-m['x'])<(m['w']+w)/2 for m in notes):return
        for path in paths:
            for (a,b),(u,v) in zip(path,path[1:]):
                if min(a,u)-w/2-2<x<max(a,u)+w/2+2 and min(b,v)-7<y<max(b,v)+7:return
        if any(abs(p['cx']-x)<(p['w']+w)/2 and abs(p['cy']-y)<p['h']/2+8 for p in nodes):return
        title(notes,text,x,y,w,12)
    transfers={tuple(t['pair']):t['label'] for t in graph.get('transfers',[])}
    for pair,path in zip(links,paths):
        text=transfers.get(tuple(pair),'')
        if text:
            a,b=max(zip(path,path[1:]),key=lambda z:abs(z[0][0]-z[1][0]))
            if a[1]==b[1]:caption(text,(a[0]+b[0])/2,a[1]-11,abs(a[0]-b[0])-3)
    for p in nodes:
        if not p['parents'] or kind=='pipeline':caption(p['src'],p['cx'],p['y']-12,p['w'])
        caption(p['dst'] or p['op'] or p['role'],p['cx'],p['y']+p['h']+12,p['w']+8)
    if rich:
        cols=ceil(len(rich)/rows);pitch=(height-bottom-22)/rows
        for i,p in enumerate(rich):
            row=i//cols;count=min(cols,len(rich)-row*cols);step=948/count
            inset(p,profile,bg,13+i%cols*step,bottom+14+row*pitch,step-14,pitch-7,
                  kind=='pipeline' or (count<=2 and profile['layout']=='横向'))
    return dict(nodes=nodes,edges=links,lines=paths,layout='overview-'+kind,pattern=kind,
                height=height,background=bg,annotations=notes,template=profile['key'],
                skips=[i for i,(a,b) in enumerate(links) if depth[b]>depth[a]+1],lineInk='232323',weight=1.35)
