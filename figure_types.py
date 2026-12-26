"""Type-specific compositions. Backgrounds and annotations never create graph nodes."""
import math
from collections import Counter
import re

from diagram import arrange, depth_map, label, route, units
from source_art import artwork
from progress import report

TYPES = {'architecture':'模型结构图','framework':'方法框架图','pipeline':'流程图'}
INK, SUB, TEAL = '162F48', '455F75', '0B776D'
def source_box(scene,p,x,y,w,h):
    """The only module object allowed is the cleaned cutout of this region."""
    scene.append(dict(kind='module',source=p['key']+'#'+str(p['box']),
                      x=x,y=y,w=w,h=h,art=artwork(p),r=0))


def line(scene,x,y,u,v,color,weight=1,arrow=False):
    scene.append(dict(kind='line',a=[x,y],b=[u,v],color=color,weight=weight,arrow=arrow))


def text(scene,s,x,y,w,size=13,bold=False,ink=INK,required=False):
    if not s:
        return
    t=label(s,x,y,w,size,bold,ink)
    if t['font']<7.5:
        if required:
            raise ValueError(f'名称「{s}」在当前单页中太长，请缩短名称。')
        return
    scene.append(dict(kind='text',**t))


def position(p,cx,cy,w,h):
    p.update(x=cx-w/2,y=cy-h/2,cx=cx,cy=cy,w=w,h=h)


def info(p,graph):
    n=p['name']
    detail=graph.get('code',{}).get('modules',{}).get(n,{})
    facts=graph.get('facts',{}).get(n,{})
    role=[s for s in graph.get('functions',{}).get(n,'').split(' · ')
          if s and s.split('.')[-1] not in [detail.get('op'),n] and not s.startswith('nn.')]
    op=detail.get('op','')
    args=detail.get('params','')
    desc='' if detail.get('layers') else op+(' ('+args+')' if args else '')
    parents=[a for a,b in graph['edges'] if b==n]
    children=[b for a,b in graph['edges'] if a==n]
    src=detail.get('merge') or ', '.join(detail.get('args',[])) or facts.get('input','')
    dst=detail.get('out') or facts.get('output','')
    p.update(role=role[-1].rstrip('。') if role else '',op=desc,src=src,dst=dst,
             phase=facts.get('phase',''),parents=parents,children=children,
             merge=detail.get('merge',''),marks=[])
    p['detail']=[s for s in [desc,p['role'],src,dst] if s]


def phase(p):
    if p['phase']:
        return p['phase']
    s=p['name']+' '+p['op']
    for pattern,title in [(r'encoder|patchpartition|编码|backbone|embed','特征编码'),
                          (r'decoder|expanding|upsampl|解码|上采样','特征恢复'),
                          (r'merging|downsampl|下采样','降采样'),
                          (r'attention|attn|注意力','注意力建模'),
                          (r'fusion|concat|融合','特征融合'),
                          (r'classifier|head|预测头|分类','预测'),
                          (r'conv|卷积','卷积特征提取')]:
        if re.search(pattern,s,re.I):
            return title
    return ''


def caption(scene,p,cx,cy,w,h):
    # Keep real source lettering colour and adapt the type size to new text.
    size=min(21,h*.58,max(14,h*p.get('text_ratio',.42)*.85))
    value=p['display']
    if units(value)*9>w*.88 and h>=30:
        rows=min(3,max(2,math.ceil(units(value)*10/(w*.88))))
        step=h*.85/rows
        for i in range(rows):
            piece=value[len(value)*i//rows:len(value)*(i+1)//rows].strip()
            text(scene,piece,cx,cy+step*(i-(rows-1)/2),w*.88,min(size,step*.77),p.get('focus',False),p['ink'],True)
        return
    text(scene,value,cx,cy,w*.88,size,p.get('focus',False),p['ink'],True)


def module(p,cx,cy,max_w,max_h):
    marks=p['marks']
    layers=p.get('layers',[])
    w=min(max_w,max(max_h*p['aspect'],min(max_w,units(p['display'])*18+20)))
    h=min(max_h,max(30,w/p['aspect']))
    if layers:
        w,h=max_w,max_h
    w*=p['scale']
    position(p,cx,cy,w,h)
    source_box(marks,p,p['x'],p['y'],w,h)
    if not layers:
        caption(marks,p,cx,cy,w,h)
        return
    head=min(32,h-27*len(layers)-4)
    caption(marks,p,cx,p['y']+head/2,w,head)
    step=(h-head-6)/len(layers)
    last=None
    for i,part in enumerate(layers):
        yy=p['y']+head+(i+.5)*step
        ch=step-10
        cw=min(w*.84,max(ch*part['aspect'],units(part['display'])*13+12))*part['scale']
        if last is not None:
            line(marks,cx,last,cx,yy-ch/2,p['ink'],1.2,True)
        source_box(marks,part,cx-cw/2,yy-ch/2,cw,ch)
        caption(marks,part,cx,yy,cw,ch)
        last=yy+ch/2


def network(nodes,links,depth,bg):
    layout=arrange(nodes,links,depth,66)
    for p in nodes:
        module(p,p['cx'],p['cy'],p['w'],p['h'] if p.get('layers') else min(146,p['ch']*.75))
    paths=route(nodes,links)
    if layout=='folded':
        lookup={p['name']:p for p in nodes}
        for i,(a,b) in enumerate(links):
            A,B=lookup[a],lookup[b]
            if depth[b]!=depth[a]+1 or A['cx']==B['cx'] or A['cy']==B['cy']:
                continue
            if A['cx']<480:
                paths[i]=[[A['cx'],A['y']+A['h']],[A['cx'],B['cy']],[B['x'],B['cy']]]
            else:
                paths[i]=[[A['x']+A['w'],A['cy']],[B['cx'],A['cy']],[B['cx'],B['y']+B['h']]]
    return layout,paths


def links_by_phase(nodes,depth,levels):
    ranks=[{p.get('phase') for p in nodes if depth[p['name']]==d} for d in range(levels)]
    return (all(len(g)==1 and all(g) for g in ranks)
            and len(set.union(*ranks))==levels and max(list(depth.values()).count(d) for d in range(levels))<=5)


def sections(nodes,depth):
    """Partition adjacent dependency levels and keep parallel members together."""
    levels=max(depth.values())+1
    ordered=sorted(nodes,key=lambda p:depth[p['name']])
    if 2<=levels<=4 and links_by_phase(ordered,depth,levels):
        return [[p for p in ordered if depth[p['name']]==d] for d in range(levels)]
    target=max(math.ceil(len(nodes)/5),min(3,levels if levels>1 else len(nodes)))
    if levels==1 or levels<target:
        return [ordered[i::target] for i in range(target)]
    ranks=[[p for p in ordered if depth[p['name']]==d] for d in range(levels)]
    if levels==target:
        groups=ranks
    else:
        # Prefer boundaries at real changes of function while balancing column height.
        cuts=[0]
        for k in range(1,target):
            def penalty(j):
                prev,after=phase(ranks[j-1][-1]),phase(ranks[j][0])
                return abs(j-levels*k/target)+(.9 if prev and prev==after else 0)
            cuts.append(min(range(cuts[-1]+1,levels-target+k+1),key=penalty))
        cuts.append(levels)
        groups=[sum(ranks[a:b],[]) for a,b in zip(cuts,cuts[1:])]
    if max(map(len,groups))>5:
        return [ordered[i:i+5] for i in range(0,len(ordered),5)]
    return groups


def framework(nodes,links,depth,bg):
    groups=sections(nodes,depth)
    pitch=922/len(groups)
    for i,group in enumerate(groups):
        center=480+(i-(len(groups)-1)/2)*pitch
        width=min(pitch-52,465)
        # Only show actual input phases. Never invent a section title or badge.
        tags={p['phase'] for p in group if p['phase']}
        if len(tags)==1 and next(iter(tags)) not in {p['display'] for p in group}:
            text(bg,next(iter(tags)),center,90,width,15,True,SUB)
        step=357/len(group)
        for j,p in enumerate(group):
            module(p,center,109+step*(j+.5),width,min(step-29,148))
    return 'functional-groups',route(nodes,links)


def pipeline(nodes,links,depth,bg):
    levels=max(depth.values())+1
    ranks=[[p for p in nodes if depth[p['name']]==i] for i in range(levels)]
    compact=levels>6 or max(map(len,ranks))>4
    if compact:
        ordered=sum(ranks,[])
        cols=4 if len(nodes)>15 else 3
        ranks=[ordered[i:i+cols] for i in range(0,len(nodes),cols)]
    pitch=450/len(ranks)
    for i,rank in enumerate(ranks):
        if compact and i%2:
            rank.reverse()
        cy=69+pitch*(i+.5)
        cell=902/len(rank)
        for j,p in enumerate(rank):
            cx=480+(j-(len(rank)-1)/2)*cell
            module(p,cx,cy,min(cell-50,245),min(95,pitch-40))
    paths=route(nodes,links)
    if not compact and all(len(rank)==1 for rank in ranks):
        lookup={p['name']:p for p in nodes}
        lane=0
        for i,(a,b) in enumerate(links):
            if depth[b]<=depth[a]+1:
                continue
            A,B=lookup[a],lookup[b]
            right=lane%2==0
            edge=A['x']+A['w'] if right else A['x']
            dest=B['x']+B['w'] if right else B['x']
            track=480+(1 if right else -1)*(382+16*((lane//2)%4))
            paths[i]=[[edge,A['cy']],[track,A['cy']],[track,B['cy']],[dest,B['cy']]]
            lane+=1
    return 'execution-flow',paths


def separate_ports(nodes,links,depth,paths,vertical):
    """Distribute adjacent-rank branches over distinct ports in a clear gutter."""
    lookup={p['name']:p for p in nodes}
    major,minor=('cy','cx') if vertical else ('cx','cy')
    span,side=('h','w') if vertical else ('w','h')
    def tip(p,other,peers):
        order=sorted(peers,key=lambda n:lookup[n][minor])
        idx=order.index(other)
        return p[minor]+(idx-(len(order)-1)/2)*min(48,p[side]/(len(order)+1))
    for i,(a,b) in enumerate(links):
        A,B=lookup[a],lookup[b]
        if depth[b]!=depth[a]+1 or (len(A['children'])==len(B['parents'])==1):
            continue
        first=A[major]+A[span]/2
        last=B[major]-B[span]/2
        if last-first<20:
            continue
        lo=max(p[major]+p[span]/2 for p in nodes if depth[p['name']]==depth[a])
        hi=min(p[major]-p[span]/2 for p in nodes if depth[p['name']]==depth[b])
        if hi-lo<20:
            continue
        u=tip(A,b,A['children'])
        v=tip(B,a,B['parents'])
        mid=(lo+hi)/2
        pts=[[first,u],[mid,u],[mid,v],[last,v]] if abs(u-v)>.1 else [[first,u],[last,v]]
        paths[i]=[xy[::-1] for xy in pts] if vertical else pts


def compose(nodes,links,graph):
    pattern=graph['pattern']
    depth=depth_map(nodes,links)
    bg=[]
    title=graph.get('code',{}).get('title') or graph.get('task','')
    if units(title)>50:
        title=''
    text(bg,(title+'   ·   ' if title else '')+TYPES[pattern],480,31,870,23,True)
    for p in nodes:
        for region in [p,*p.get('layers',[])]:
            region.setdefault('display',region['name'])
            region.setdefault('scale',1)
        info(p,graph)
    report(81,'保留原模块样式，按资料依赖编排'+TYPES[pattern])
    direction=graph.get('direction')
    engine={'architecture':network,'framework':framework,'pipeline':pipeline}[pattern]
    if links and max(depth.values())<6 and not any(p.get('layers') for p in nodes):
        if direction=='vertical' and max(Counter(depth.values()).values())<=4:
            engine=pipeline
        elif direction=='horizontal' and pattern=='pipeline':
            engine=network
    layout,paths=engine(nodes,links,depth,bg)
    if (layout=='layered' or (engine==pipeline and max(depth.values())<6 and
            max(list(depth.values()).count(i) for i in depth.values())<=4) or
            (engine==framework and len(sections(nodes,depth))==max(depth.values())+1 and
             all(len({depth[p['name']] for p in group})==1 for group in sections(nodes,depth)))):
        separate_ports(nodes,links,depth,paths,engine==pipeline)
    report(89,'核对直接依赖与分支连线')
    lookup={p['name']:p for p in nodes}
    transfers={tuple(t['pair']):t['label'] for t in graph.get('transfers',[])}
    annotations=[]
    skips=[]
    for i,((a,b),pts) in enumerate(zip(links,paths)):
        skip=depth[b]>depth[a]+1
        if skip:
            skips.append(i)
        A,B=lookup[a],lookup[b]
        caption=transfers.get((a,b)) or A['dst']
        if skip and pattern=='architecture':
            caption=B['merge'] or caption
        if not caption:
            continue
        width=max(18,units(caption)*11+6)
        for (x,y),(u,v) in sorted(zip(pts,pts[1:]),key=lambda s:-abs(s[0][0]-s[1][0])):
            if x==u and abs(y-v)>=19:
                cx,cy=x+width/2+5,(y+v)/2
            elif abs(x-u)>=width+5:
                cx,cy=(x+u)/2,y-10
            else:
                continue
            if cx+width/2>952 or cy>525:
                continue
            if cy<60 or any(p['x']-width/2-3<cx<p['x']+p['w']+width/2+3 and
                            p['y']-10<cy<p['y']+p['h']+10 for p in nodes):
                continue
            if any(abs(t['y']-cy)<18 and abs(t['x']-cx)<(t['w']+width)/2+4 for t in annotations):
                continue
            text(annotations,caption,cx,cy,width,11,True,TEAL if skip else SUB)
            break
    if pattern=='framework' and not graph.get('brief'):
        note=graph.get('innovation') or graph.get('method','')
        if not note or note.startswith(('class ','def ')) or units(note)>85:
            merges=[p for p in nodes if p['merge'] and p['parents']]
            note=('、'.join(merges[0]['parents'])+' 的输出经 '+merges[0]['merge']+' 合并后送入 '+merges[0]['name']) if merges else ''
        if note:
            text(bg,note,480,500,865,14,False,SUB)
    return dict(nodes=nodes,edges=links,lines=paths,layout=layout,pattern=pattern,
                background=bg,annotations=annotations,skips=skips)
