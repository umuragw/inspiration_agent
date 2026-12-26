"""Adapt measured visual regions to the target graph. All coordinates are in pt."""
from collections import Counter
from diagram import depth_map, label, units, route
from figure_types import info, position, separate_ports, sections, TYPES, line, source_box
from progress import report


def primary(parts):
    profiles={p['key']:p['profile'] for p in parts if p.get('profile')}
    if not profiles:return None
    key=max(profiles,key=lambda k:min(8,profiles[k]['count'])+min(4,len(profiles[k]['panels'])))
    return dict(profiles[key],key=key)


def align(picked,parts,profile,graph):
    # Sample the repeated silhouettes in reading order, including shorter bottlenecks.
    if profile['bars']<3 or graph['pattern']!='architecture':return
    bars=sorted([p for p in parts if p['key']==profile['key'] and p['aspect']<.68],key=lambda p:p['bounds'][0])
    if len(bars)<3:return
    mid=sorted((p['bounds'][1]+p['bounds'][3])/2 for p in bars)[len(bars)//2]
    bars=[p for p in bars if p['bounds'][1]<mid<p['bounds'][3] and p['flat']>.63]
    if len(bars)<3:return
    depth=depth_map(picked,graph['edges'])
    for i,p in enumerate(sorted(picked,key=lambda p:depth[p['name']])):
        if p['key']!=profile['key']:continue
        j=round(i*(len(bars)-1)/max(1,len(picked)-1))
        picked[graph['nodes'].index(p['name'])]=dict(bars[j],name=p['name'],weak=False)


def ref(p):return p['key']+'#'+str(p['box'])


def shape(p,x,y,w,h):
    fill=p['fill']
    if p.get('tone','auto') not in ('auto','keep'):
        shade={'warm':'F4B16F','cool':'6DB0E7','light':'FFFFFF'}[p['tone']]
        fill=''.join('%02X'%round(a*.73+b*.27) for a,b in zip(bytes.fromhex(fill),bytes.fromhex(shade)))
    geometry=p.get('geometry','rect') if p.get('shape','original')=='original' else 'rect'
    return dict(kind='native',geometry=geometry,source=ref(p),fill=fill,stroke=p['stroke'],dash=p.get('dash',False),
                weight=1.15,r=min(8,.17*min(w,h)) if p['rounded'] and geometry in ('rect','roundRect') else 0,x=x,y=y,w=w,h=h)


def frame(profile,i,x,y,w,h):
    panel=profile['panels'][i]
    return dict(kind='frame',source=profile['key']+'@'+str(i),stroke=panel['stroke'],fill='',
                weight=1.65,dash=panel['dash'],r=13 if panel['rounded'] else 0,x=x,y=y,w=w,h=h)


def verified(mark,options):
    if mark['kind']!='frame':return False
    key,idx=mark['source'].rsplit('@',1)
    profile=next((p.get('profile') for p in options.values() if p['key']==key),None)
    return (profile and idx.isdigit() and int(idx)<len(profile['panels']) and
            mark==frame(dict(profile,key=key),int(idx),*(mark[k] for k in ('x','y','w','h'))))


def title(scene,value,x,y,w,size=14,color='141414',bold=False,rotate=False):
    if not value:return
    if any('一'<=c<='龥' for c in value):
        color=''.join('%02X'%round(v*.77) for v in bytes.fromhex(color))
    mark=label(value,x,y,w,size,bold,color)
    scene.append(dict(mark,kind='text',family='Microsoft YaHei' if any('一'<=c<='龥' for c in value) else 'Times New Roman',rotation=270 if rotate else 0))


def block(scene,p,x,y,w,h,vertical=False):
    if p.get('native'):scene.append(shape(p,x-w/2,y-h/2,w,h))
    else:source_box(scene,p,x-w/2,y-h/2,w,h)
    span=(h if vertical else w)-7
    if p.get('shape','original')=='original':
        span*=dict(diamond=.58,ellipse=.78,parallelogram=.78,hexagon=.78,trapezoid=.75,cube=.73).get(p.get('geometry'),1)
    side=(w if vertical else h)-2
    name=p['display']
    rows=1
    while rows<3 and units(name)*8.5>span*rows and side>=(rows+1)*12:rows+=1
    for i in range(rows):
        value=name[len(name)*i//rows:len(name)*(i+1)//rows].strip()
        if rows==2 and ' ' in name:
            cut=min((j for j,c in enumerate(name) if c==' '),key=lambda j:abs(j-len(name)/2))
            if len(name)*.3<=cut<=len(name)*.7:value=(name[:cut] if not i else name[cut:]).strip()
        delta=(i-(rows-1)/2)*min(17,side/rows)
        title(scene,value,x+delta*vertical,y+delta*(not vertical),span,min(16,.82*side/rows),
              p['ink'],p.get('focus',False),vertical)


def panel_row(profile):
    W,H=profile['size']
    panels=profile['panels']
    best=[]
    for p in panels:
        x,y,r,b=p['bounds']
        if b-y<.2*H:continue
        row=[]
        for i,q in sorted(enumerate(panels),key=lambda e:e[1]['bounds'][0]):
            a,t,c,d=q['bounds']
            if (abs(t-y)+abs(d-b)<.14*H and c-a>.105*W and q['children'] and
                    (not row or a>=panels[row[-1]]['bounds'][2]-.01*W)):
                row.append(i)
        if len(row)>len(best):best=row
    return best[:4]


def details(nodes,depth,profile,panels,bg,top,parts):
    """A second reading level. Use only recorded phase, operator and tensor facts."""
    groups=[]
    for p in sorted(nodes,key=lambda p:depth[p['name']]):
        if not groups or p['phase']!=groups[-1][-1]['phase'] or not p['phase']:groups.append([])
        groups[-1].append(p)
    while len(groups)>len(panels):
        i=min(range(len(groups)-1),key=lambda i:(len(groups[i])+len(groups[i+1]),-i))
        groups[i:i+2]=[groups[i]+groups[i+1]]
    widths=[profile['panels'][i]['bounds'][2]-profile['panels'][i]['bounds'][0] for i in panels[:len(groups)]]
    x=14
    for i,group,width in zip(panels,groups,widths):
        available=932-18*(len(groups)-1)
        w=available*(.72*width/sum(widths)+.28/len(groups))
        h=524-top
        border=frame(profile,i,x,top,w,h)
        bg.append(border)
        color=border['stroke']
        center=x+w/2
        phase=' / '.join(dict.fromkeys(p['phase'] or p['display'] for p in group))
        title(bg,phase,center,top+20,w-20,17,color,True)
        # Match children to regions actually contained in this panel. Reuse is allowed.
        left,t,right,b=profile['panels'][i]['bounds']
        samples=[q for q in parts if q['key']==profile['key'] and q['aspect']>1.1 and
                 left<=q['bounds'][0] and q['bounds'][2]<=right and t<=q['bounds'][1] and q['bounds'][3]<=b]
        samples.sort(key=lambda q:(q['bounds'][1],q['bounds'][0]))
        if len(group)==3 and w>260:
            cells=[(x+8,top+40,w*.5-12,(h-45)*.56),(x+8,top+40+(h-45)*.56,w*.5-12,(h-45)*.44),
                   (x+w*.5+4,top+40,w*.5-12,h-45)]
        else:
            cols=min(len(group),max(1,int(w//133)))
            rows=(len(group)+cols-1)//cols
            cw,ch=(w-14)/cols,(h-44)/rows
            cells=[(x+7+j%cols*cw,top+37+j//cols*ch,cw,ch) for j in range(len(group))]
        for p,(l,y,cw,ch) in zip(group,cells):
            cx=l+cw/2
            head=p['display'] if p['display']!=phase else ''
            if head:
                title(bg,head,cx,y+9,cw-10,14,color,True)
                y+=22;ch-=22
            if p['src']:
                title(bg,p['src'],cx,y+9,cw-8,13)
                y+=21;ch-=21
            if p['dst']:
                title(bg,p['dst'],cx,y+ch-12,cw-8,13,color,True)
                ch-=24
            layers=p.get('layers',[])
            if layers and ch<len(layers)*23:
                # Use the header row for the actual transfer in small subpanels.
                if p['dst']:
                    bg.pop();ch+=24
                if p['src']:
                    bg.pop();y-=21;ch+=21
                if head:
                    bg.pop()
                    heading=head+'   '+p['src'] if p['src'] and units(head+p['src'])<14 else head
                    title(bg,heading,cx,y-13,cw-4,12,color,True)
            if layers and ch>=len(layers)*20:
                step=ch/len(layers)
                p['panelMarks']=[]
                for k,c in enumerate(layers):
                    cy=y+(k+.5)*step
                    if samples and not c.get('edited'):
                        sample=samples[k%len(samples)]
                        c.update(sample)
                    height=min(32,step*.75)
                    block(p['panelMarks'],c,cx,cy,(cw-16)*c['scale'],height)
                    if k:line(p['panelMarks'],cx,cy-step+height/2,cx,cy-height/2,color,.95,True)
            else:
                title(bg,p['op'] or p['role'],cx,y+ch/2,cw-10,13)
        x+=w+18


def execution(original,graph,profile,assets,edit):
    """One row per dependency level, with horizontal operator chains per branch."""
    from copy import deepcopy
    links=graph['edges']
    if not links or not any(p.get('layers') for p in original):return
    nodes=deepcopy(original)
    depth=depth_map(nodes,links)
    levels=max(depth.values())+1
    ranks=[[p for p in nodes if depth[p['name']]==i] for i in range(levels)]
    if not 2<=levels<=6 or max(map(len,ranks))>3:return
    if any(len(row)*len(p.get('layers',[]))>10 for row in ranks for p in row):return
    edit(nodes)
    bg=[];annotations=[]
    height=min(640,max(390,52+levels*126))
    pitch=(height-48)/levels
    title(bg,graph.get('task') or TYPES['pipeline'],480,23,894,19,bold=True)
    for i,row in enumerate(ranks):
        cy=46+(i+.5)*pitch
        asset='input' if i==0 else 'output' if i==levels-1 else None
        photo=asset in assets and len(row)==1
        cell=(756 if photo else 932)/len(row)
        for j,p in enumerate(row):
            info(p,graph)
            marks=p['marks'];children=p.get('layers',[])
            cx=480+(j-(len(row)-1)/2)*cell
            w=(cell-42)*p['scale'];h=pitch-36
            if not children:h=min(h,58);w=min(w,285)
            position(p,cx,cy,w,h)
            if photo:
                side=min(86,h);left=asset=='input'
                x=50 if left else 910
                bg.append(dict(kind='image',source=asset,asset=asset,art=assets[asset],
                               x=x-side/2,y=cy-side/2,w=side,h=side))
                a,b=(x+side/2,p['x']) if left else (p['x']+w,x-side/2)
                line(bg,a,cy,b,cy,'252525',1.3,True)
            if not children:
                block(marks,p,cx,cy,w,h)
                continue
            if p.get('native'):marks.append(shape(p,p['x'],p['y'],w,h))
            else:source_box(marks,p,p['x'],p['y'],w,h)
            top=p['y']+13
            title(marks,p['display'],cx,top,w*.45,14,p['ink'],True)
            for value,sign in ((p['src'],-1),(p['dst'],1)):
                if value and units(value)*8<w*.25:
                    title(marks,value,cx+sign*w*.36,top,w*.25,12,p['ink'])
            span=(w-12)/len(children);mid=cy+11
            right=None
            for k,c in enumerate(children):
                x=p['x']+6+(k+.5)*span
                width=min(span-10,(span-17)*c['scale'])
                block(marks,c,x,mid,width,h-34)
                if right is not None:line(marks,right,mid,x-width/2,mid,p['ink'],1.05,True)
                right=x+width/2
    paths=route(nodes,links)
    separate_ports(nodes,links,depth,paths,True)
    transfers={tuple(t['pair']):t['label'] for t in graph.get('transfers',[])}
    for edge,pts in zip(links,paths):
        value=transfers.get(tuple(edge),'')
        if not value:continue
        width=max(22,units(value)*11+5)
        for (x,y),(u,v) in zip(pts,pts[1:]):
            if abs(x-u)>width+6 and y==v:
                title(annotations,value,(x+u)/2,y-8,width,11)
                break
    return dict(nodes=nodes,edges=links,lines=paths,pattern='pipeline',layout='execution-stages',
                background=bg,annotations=annotations,height=height,skips=[],lineInk='252525',weight=1.3,
                template=profile['key'])


def compose(nodes,graph,profile,parts):
    links=graph['edges']
    kind=graph['pattern']
    depth=depth_map(nodes,links)
    levels=max(depth.values())+1
    ranks=[[p for p in nodes if depth[p['name']]==d] for d in range(levels)]
    for p in nodes:
        info(p,graph)
        p['steps']=graph.get('facts',{}).get(p['name'],{}).get('steps',[])
    bg=[]
    report(81,'按参考图分区布局，保留资料中的分支和汇合')
    panels=panel_row(profile)
    detail=(len(panels)>=2 and len(nodes)<=9 and 2<=levels<=7 and max(map(len,ranks))<=2 and
            all(p['role'] or p['op'] or p['src'] or p.get('layers') for p in nodes))
    vertical=(kind=='pipeline' or (profile['layout']=='纵向' and kind=='architecture'))
    if graph.get('brief') and graph.get('direction') in ('vertical','horizontal') and kind!='framework':
        vertical=graph['direction']=='vertical'
    if vertical and (levels>6 or max(map(len,ranks))>4 or any(p.get('layers') for p in nodes)):vertical=False
    detail=detail and not vertical and kind=='architecture'
    if kind=='framework':ranks=sections(nodes,depth)
    compact=len(ranks)>8 or max(map(len,ranks))>5 or not links
    if compact:
        vertical=False
        order=sorted(nodes,key=lambda p:depth[p['name']])
        count=min(6,max(3,round(len(nodes)**.5*1.3)))
        ranks=[order[i:i+count] for i in range(0,len(nodes),count)]
        vertical=True
        if links:
            for rank in ranks[1::2]:rank.reverse()
    task=graph.get('code',{}).get('title') or graph.get('task','')
    title(bg,task if task and units(task)<48 else TYPES[kind],480,34,860,21,'151515',True)
    bottom=515
    if detail:
        split=profile['panels'][panels[0]]['bounds'][1]/profile['size'][1]
        bottom=min(315,max(260,round(540*split)))
        details(nodes,depth,profile,panels,bg,bottom+14,parts)
    main=next((i for i,p in enumerate(profile['panels']) if p['children']>=2 and
               p['bounds'][2]-p['bounds'][0]>.36*profile['size'][0] and i not in panels),None)
    if main is not None and kind!='framework':bg.insert(0,frame(profile,main,14,11,932,bottom-11))
    area=bottom-75
    for i,rank in enumerate(ranks):
        for j,p in enumerate(rank):
            col,row=(j,i) if vertical else (i,j)
            cols,rows=(len(rank),len(ranks)) if vertical else (len(ranks),len(rank))
            cw,ch=912/cols,area/rows
            x,y=24+(col+.5)*cw,60+(row+.5)*ch
            if kind=='framework' and panels:
                if not j and not vertical:
                    border=frame(profile,panels[i%len(panels)],31+col*cw,62,cw-14,area)
                    bg.append(border)
                    phases=list(dict.fromkeys(q['phase'] for q in rank if q['phase']))
                    if phases:title(bg,' / '.join(phases),x,83,cw-30,15,border['stroke'],True)
                    for q in rank:q['section']=True
                if p.get('section'):
                    ch=(area-40)/rows
                    y=100+(row+.5)*ch
            upright=(kind=='architecture' and p['aspect']<.72 and ch>88)
            cap=min(cw-40,260)
            room=ch-27
            if upright:
                h=min(room,max(68,min(184,room*.61+15/p['aspect'])))
                w=min(cap,max(34,h*p['aspect']))*p['scale']
            else:
                w=min(cap,max(98,units(p['display'])*16+22,min(cap*.89,110+34*p['aspect'])))*p['scale']
                h=min(room,max(32,min(124, w/max(1.3,p['aspect']))))
            if p.get('panelMarks'):
                position(p,x,y,w,h)
                block(p['marks'],p,x,y,w,h,upright)
                p['panelStart']=len(p['marks'])
                p['marks'].extend(p.pop('panelMarks'))
                continue
            layers=p.get('layers',[])
            if layers and (room<32+len(layers)*27 or cap<90):
                raise ValueError('当前单页无法完整展现已确认的子层，请聚焦主要方法。')
            if layers:
                w,h=cap*p['scale'],min(room,40+len(layers)*42)
                position(p,x,y,w,h)
                if p.get('native'):p['marks'].append(shape(p,p['x'],p['y'],w,h))
                else:source_box(p['marks'],p,p['x'],p['y'],w,h)
                title(p['marks'],p['display'],x,p['y']+14,w-8,14,p['ink'],True)
                step=(h-28)/len(layers)
                for k,c in enumerate(layers):
                    cy=p['y']+26+(k+.5)*step
                    block(p['marks'],c,x,cy,(w-18)*c['scale'],step-10)
                    if k:line(p['marks'],x,cy-step/2-5,x,cy-step/2+5,p['ink'],1,True)
            else:
                position(p,x,y,w,h)
                block(p['marks'],p,x,y,w,h,upright)
                if not detail and not upright and ch-h>64:
                    if p['src'] and (not p['parents'] or kind=='pipeline'):
                        title(p['marks'],p['src'],x,y-h/2-13,w,12)
                    caption=p['op'] or p['role'] if kind!='pipeline' else p['dst']
                    if caption and units(caption)*9<cw-30:title(p['marks'],caption,x,y+h/2+14,cw-30,12)
    paths=route(nodes,links)
    if not compact and kind!='framework':separate_ports(nodes,links,depth,paths,vertical)
    report(88,'检查连线方向与传递变量')
    skip=[i for i,(a,b) in enumerate(links) if depth[b]>depth[a]+1]
    annotations=[]
    transfers={tuple(t['pair']):t['label'] for t in graph.get('transfers',[])}
    for (a,b),pts in zip(links,paths):
        value=transfers.get((a,b))
        if not value:continue
        width=max(18,units(value)*12+5)
        for (x,y),(u,v) in sorted(zip(pts,pts[1:]),key=lambda pair:-abs(pair[0][0]-pair[1][0])):
            if abs(x-u)<width+3:continue
            cx,cy=(x+u)/2,y-11
            if any(abs(py-cy)<8 and min(px,qx)<cx<max(px,qx) for path in paths for (px,py),(qx,qy) in zip(path,path[1:]) if py==qy):
                cy=y+11
            if any(abs(t['y']-cy)<16 and abs(t['x']-cx)<(width+t['w'])/2 for t in annotations):continue
            title(annotations,value,cx,cy,width,12)
            break
    return dict(nodes=nodes,edges=links,lines=paths,layout='reference-'+kind,pattern=kind,
                background=bg,annotations=annotations,skips=skip,lineInk='151515',weight=1.3,
                template=profile['key'])
