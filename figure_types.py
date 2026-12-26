"""Type-specific compositions. Backgrounds and annotations never create graph nodes."""
import math
import re

from diagram import arrange, depth_map, label, route, tint, units
from progress import report

TYPES = {'architecture':'模型结构图','framework':'方法框架图','pipeline':'流程图'}
INK, SUB, TEAL = '162F48', '455F75', '0B776D'
PALETTE = ['225E93','08776A','7250A1','AB582B','226F88','4F6580']


def rect(scene,x,y,w,h,fill,stroke=None,r=0,weight=1,oval=False):
    scene.append(dict(kind='oval' if oval else 'rect',x=x,y=y,w=w,h=h,fill=fill,
                      stroke=stroke,r=min(r,w/2,h/2),weight=weight))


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
    ops=' → '.join(s['name'] for s in detail.get('layers',[]))
    desc=ops or (op+(' ('+args+')' if args else ''))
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


def blend(a,b,amount=.5):
    return ''.join(f'{round(x*(1-amount)+y*amount):02X}' for x,y in zip(bytes.fromhex(a),bytes.fromhex(b)))


def glyph(scene,x,y,size,color,kind):
    """A schematic texture inside the source module, with no graph connections."""
    if kind=='注意力建模':
        for i in range(5):
            for j in range(5):
                rect(scene,x+i*size/5,y+j*size/5,size/5-1,size/5-1,
                     tint(color,.12 if i==j else .52 if abs(i-j)==1 else .79))
    else:
        for i in (2,1,0):
            rect(scene,x+i*size*.12,y+(2-i)*size*.12,size*.76,size*.76,
                 tint(color,.83-i*.28),color,1,.85)
        for i in (1,2,3):
            d=i*size*.19
            line(scene,x+d,y+.24*size,x+d,y+size,tint(color,.35),.55)
            line(scene,x,y+.24*size+d,x+.76*size,y+.24*size+d,tint(color,.35),.55)


def network_block(p,color):
    m=p['marks']
    x,y,w,h,cx,cy=[p[k] for k in ('x','y','w','h','cx','cy')]
    layers=p.get('layers',[])
    accent=blend(color,p['stroke'],.22)
    radius=9 if p['rounded'] else 2
    rect(m,x,y,w,h,tint(blend(color,p['fill']),.89),accent,radius,1.25)
    head=min(32,h*.34,h-6-26*len(layers)) if layers else min(36,h*.40)
    if not p['detail'] and not layers:
        head=h
    rect(m,x,y,w,head,accent,r=radius)
    text(m,p['name'],cx,y+head/2,w-14,min(18,head*.55),True,'FFFFFF',True)
    if head==h:
        return
    free=h-head
    symbol=w>=176 and free>=49 and bool(phase(p))
    offset=56 if symbol else 0
    if symbol:
        glyph(m,x+11,y+head+free/2-18,36,accent,phase(p))
    tx=cx+offset/2
    width=w-offset-16
    if layers:
        step=(free-5)/len(layers)
        for i,part in enumerate(layers):
            yy=y+head+3+step*(i+.5)
            if i:
                line(m,tx,yy-step/2-5,tx,yy-step/2+5,accent,1.2,True)
            rect(m,tx-width/2,yy-step/2+5,width,step-10,tint(part['fill'],.34),
                 blend(part['stroke'],accent),4,.85)
            caption=part['name']+(' ('+part['params']+')' if part['params'] else '')
            if units(caption)*8>width-7:
                caption=part['name']
            text(m,caption,tx,yy,width-7,min(13,(step-10)*.68),True,INK,True)
        return
    flow='  →  '.join(s for s in (p['src'],p['dst']) if s)
    labels=[s for s in (p['op'],p['role'],flow) if s and units(s)*8<=width]
    if not labels and p['detail']:
        labels=[min(p['detail'],key=len)]
    labels=labels[:max(1,int(free/17))]
    for i,s in enumerate(labels):
        text(m,s,tx,y+head+free*(i+.5)/len(labels),width,min(14,free/len(labels)*.65),
             i==0,accent if s==flow else INK)


def network(nodes,links,depth,bg):
    layout=arrange(nodes,links,depth,66)
    for p in nodes:
        i=depth[p['name']]
        color=PALETTE[i%len(PALETTE)]
        if layout=='folded':
            color=PALETTE[0 if p['cx']<480 else 1 if p['cx']>480 else 2]
        network_block(p,color)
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


def sections(nodes,depth):
    """Partition adjacent dependency levels and keep parallel members together."""
    levels=max(depth.values())+1
    ordered=sorted(nodes,key=lambda p:depth[p['name']])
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
        color=PALETTE[i]
        width=min(pitch-16,520)
        rect(bg,center-width/2,76,width,395,tint(color,.935),tint(color,.67),11)
        tags=list(dict.fromkeys(phase(p) for p in group if phase(p)))
        title='与'.join(tags[:2]) if tags else ' / '.join(p['name'] for p in group[:2])
        text(bg,chr(65+i)+'    '+title,center,101,width-16,17,True,color)
        line(bg,center-width/2+16,124,center+width/2-16,124,tint(color,.68))
        step=337/len(group)
        for j,p in enumerate(group):
            cy=130+step*(j+.5)
            w=width-44
            h=min(step-25,179 if p['detail'] else 90)
            position(p,center,cy,w,h)
            x,y=p['x'],p['y']
            m=p['marks']
            rect(m,x,y,w,h,tint(p['fill'],.88),blend(p['stroke'],color,.6),7,1.2)
            rect(m,x+3,y+6,4,h-12,color,r=2)
            rows=[p['name']]
            options=[p['role'],p['op']]
            if p['src'] or p['dst']:
                options.append('  →  '.join(s for s in [p['src'],p['dst']] if s))
            if not p['detail'] and p['parents']:
                options.append('来自  '+'、'.join(p['parents']))
            for s in options:
                if s and s not in rows and units(s)*8<w-20 and len(rows)<max(1,int(h/21)):
                    rows.append(s)
            interval=min(29,(h-4)/len(rows))
            for k,s in enumerate(rows):
                yy=cy+(k-(len(rows)-1)/2)*interval
                text(m,s,center+2,yy,w-22,17 if not k else 13,k==0,color if not k else SUB,k==0)
                if k==0 and len(rows)>1 and interval>=25:
                    line(m,x+17,yy+14,x+w-17,yy+14,tint(color,.74))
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
            d=depth[p['name']]
            cx=480+(j-(len(rank)-1)/2)*cell
            w=min(cell-46,578)
            h=min(90,pitch-25)
            position(p,cx,cy,w,h)
            x,y=p['x'],p['y']
            m=p['marks']
            color=PALETTE[d%len(PALETTE)]
            rect(m,x,y,w,h,tint(blend(p['fill'],color),.88),color, min(17,h/3),1.3)
            badge=min(32,h-10)
            left=x+badge/2+12
            rect(m,left-badge/2,cy-badge/2,badge,badge,color,oval=True)
            text(m,f'{d+1:02d}' if links else chr(65+nodes.index(p)),left,cy,badge-3,12,True,'FFFFFF')
            start=left+badge/2+8
            span=x+w-start-8
            src=p['src'] or '、'.join(p['parents'])
            dst=p['dst']
            if not src and not dst and p['children']:
                dst='传给 '+'、'.join(p['children'])
            detail=p['op'] or p['role']
            if w>=400:
                title_w=min(145,span*.34)
                line(m,start+title_w,cy-h*.33,start+title_w,cy+h*.33,tint(color,.58))
                text(m,p['name'],start+title_w/2-3,cy,title_w-10,16,True,color,True)
                tx=start+title_w+(span-title_w)/2
                io='  →  '.join(s for s in (src,dst) if s)
                extra=io if io!=detail else ''
                if not detail:
                    detail,extra=extra,''
                text(m,detail,tx,cy-(10 if extra else 0),span-title_w-14,13,True)
                text(m,extra,tx,cy+10,span-title_w-14,12,False,SUB)
            else:
                extra=detail or src
                if units(extra)*8>span:
                    extra=p['role'] or dst
                text(m,p['name'],start+span/2,cy-(9 if extra else 0),span,15,True,color,True)
                text(m,extra,start+span/2,cy+10,span,11,False,SUB)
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
            track=edge+(1 if right else -1)*(100+16*((lane//2)%4))
            paths[i]=[[edge,A['cy']],[track,A['cy']],[track,B['cy']],[edge,B['cy']]]
            lane+=1
    return 'execution-flow',paths


def compose(nodes,links,graph):
    pattern=graph['pattern']
    depth=depth_map(nodes,links)
    bg=[]
    title=graph.get('code',{}).get('title') or graph.get('task','')
    if units(title)>50:
        title=''
    text(bg,(title+'   ·   ' if title else '')+TYPES[pattern],480,31,870,23,True)
    for p in nodes:
        info(p,graph)
    report(81,'按'+TYPES[pattern]+'组织模块与功能说明')
    layout,paths={'architecture':network,'framework':framework,'pipeline':pipeline}[pattern](nodes,links,depth,bg)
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
        if not caption and skip:
            caption='跨层连接' if pattern=='architecture' else a+' → '+b
        if not caption or (pattern=='framework' and not skip and (a,b) not in transfers):
            continue
        width=max(24,units(caption)*11+10)
        for (x,y),(u,v) in sorted(zip(pts,pts[1:]),key=lambda s:-abs(s[0][0]-s[1][0])):
            if abs(x-u)<width+10:
                continue
            cx,cy=(x+u)/2,y-12
            if cy<60 or any(p['x']-width/2-3<cx<p['x']+p['w']+width/2+3 and
                            p['y']-10<cy<p['y']+p['h']+10 for p in nodes):
                continue
            if any(abs(t['y']-cy)<18 and abs(t['x']-cx)<(t['w']+width)/2+4 for t in annotations):
                continue
            text(annotations,caption,cx,cy,width,11,True,TEAL if skip else SUB)
            break
    if pattern=='framework':
        note=graph.get('innovation') or graph.get('method','')
        if not note or note.startswith(('class ','def ')) or units(note)>85:
            merges=[p for p in nodes if p['merge'] and p['parents']]
            note=('、'.join(merges[0]['parents'])+' 的输出经 '+merges[0]['merge']+' 合并后送入 '+merges[0]['name']) if merges else ''
        if note:
            text(bg,note,480,500,865,14,False,SUB)
    return dict(nodes=nodes,edges=links,lines=paths,layout=layout,pattern=pattern,
                background=bg,annotations=annotations,skips=skips)
