"""Two passes with a split, a fusion branch and a bypass. Use measured source families."""
from copy import deepcopy
from diagram import depth_map
from redraw import panel_row, title, shape, frame, ref
from figure_types import position


def roles(nodes,graph):
    if len(nodes)!=6 or len(graph['edges'])!=7:return
    edges=graph['edges']
    depth=depth_map(nodes,edges)
    ranks=[[i for i,p in enumerate(nodes) if depth[p['name']]==j] for j in range(4)]
    if list(map(len,ranks))!=[1,2,2,1]:return
    def degree(i,k):return sum(pair[k]==nodes[i]['name'] for pair in edges)
    a,b=sorted(ranks[1],key=lambda i:degree(i,0))
    f,d=sorted(ranks[2],key=lambda i:-degree(i,1))
    u,v=ranks[0][0],ranks[-1][0]
    pairs=[(u,a),(u,b),(a,f),(b,f),(b,d),(f,v),(d,v)]
    if all([nodes[i]['name'],nodes[j]['name']] in edges for i,j in pairs):return [u,a,b,f,d,v],pairs


def compose(original,graph,parts,profile,data,assets,edit):
    if not data or not profile or graph['pattern'] not in ('architecture','framework'):return
    framework=graph['pattern']=='framework'
    motif=roles(original,graph)
    if not motif:return
    ids,pairs=motif
    nodes=deepcopy(original)
    u,a,b,f,d,v=[nodes[i] for i in ids]
    family=[p for p in parts if p['key']==profile['key'] and p.get('native')]
    if not family:return
    panels=profile['panels'];row=panel_row(profile)
    W,H=profile['size']
    def within(i,p):
        l,t,r,z=panels[i]['bounds'];x,y,m,n=p['bounds']
        return l<=(x+m)/2<=r and t<=(y+n)/2<=z
    def region(index):
        return [p for p in family if within(index,p)]
    bars=sorted([p for p in family if p['aspect']<.72],key=lambda p:p['bounds'][0])
    horizontal=[p for p in family if p['aspect']>=1] or family
    nested=len(row)>=3 and len(bars)>=4
    if not nested:return
    lower=[region(i) for i in row[:3]]
    group1,group2,group3=[s or horizontal for s in lower]
    first=min(group1,key=lambda p:-p['bounds'][1]);second=max(group1,key=lambda p:p['aspect'])
    capsule=max(group2,key=lambda p:(p['rounded'],bool(p['stroke']),-abs(p['aspect']-1.6)))
    tag=min(group3,key=lambda p:sum(bytes.fromhex(p['fill'])))
    tab=max(group3,key=lambda p:(not p['stroke'],p['rounded'],sum(bytes.fromhex(p['fill']))))
    outlet=min(horizontal,key=lambda p:sum(bytes.fromhex(p['stroke'] or 'FFFFFF'))+abs(p['aspect']-1.4))
    def assign(p,src,alias,rounding=None):
        for k in ('art','profile','native','dash','geometry'):p.pop(k,None)
        p.update(src,alias=alias,weak=False,marks=[],preferred_width=100,preferred_tone='keep')
        if rounding is not None:p['rounded']=rounding
    def add(p,src,name,corner=None):
        c=dict(name=name);assign(c,src,name,corner);p['layers'].append(c);return c
    for p in nodes:p['layers']=[]
    for i,p in enumerate([u,v]):
        assign(p,outlet,data['results'][i][0],True)
        names=data['backbones'][i]
        for j,name in enumerate(names):
            index=round(j*(len(bars)-1)/(len(names)-1))
            if j==len(names)-2:
                index=max(range(len(bars)),key=lambda t:bytes.fromhex(bars[t]['fill'])[0]-bytes.fromhex(bars[t]['fill'])[2])
            add(p,bars[index],name,False)
    assign(a,capsule,data['branches'][0],True);assign(b,capsule,data['branches'][1],True)
    desc=data['descriptor']
    add(b,first,desc[0]);add(b,second,desc[1],False)
    assign(f,tag,data['pyramid'],True)
    add(f,capsule,data['fusion'][0],True)
    for s in data['steps']:add(f,tab,s,True)
    assign(d,capsule,data['projection'],True);add(d,tag,data['bypass'],True)
    add(v,tag,data['injection'],True)
    for s in data['sites']:add(v,tab,s,True)
    edit(nodes)
    if any(not q.get('native') for p in nodes for q in [p,*p['layers']]):
        raise ValueError('精细分区仅支持可编辑的参考形状，请选择有清晰边框的区域。')
    bg=[];notes=[];lines=[];styles=[]
    def txt(s,x,y,w,size=13,col='141414',bold=False,italic=False,marks=None):
        dest=bg if marks is None else marks
        if s:
            title(dest,s,x,y,w,size,col,bold);dest[-1]['italic']=italic
    def path(pts,col='171717',weight=1.3,dash=False,arrow=True):
        for j,(start,end) in enumerate(zip(pts,pts[1:])):
            bg.append(dict(kind='line',a=start,b=end,color=col,weight=weight,dash=dash,arrow=arrow and j==len(pts)-2))
    def pic(asset,x,y,w,h):
        if asset in assets:(notes if asset=='icon' else bg).append(dict(kind='image',asset=asset,source=asset,x=x,y=y,w=w,h=h,art=assets[asset]))
    def box(parent,p,x,y,w,h,size=13,color=None,vertical=False,offset=0,bold=False):
        w*=p['scale'];position(p,x,y,w,h)
        dest=parent['marks'];dest.append(shape(p,p['x'],p['y'],w,h))
        title(dest,p['display'],x,y+offset,(h if vertical else w)-6,size,color or p['ink'],bold,vertical)
    def border(i,x,y,w,h):
        if i is not None:bg.append(frame(profile,i,x,y,w,h))
    def inner(i,dash):
        candidates=[j for j,q in enumerate(panels) if j!=i and within(i,q) and q['dash']==dash]
        return next(iter(candidates),None)
    def accent(p):return p['stroke'] or p['ink']
    green,orange,blue=accent(second),accent(capsule),tag['ink']
    green,orange=[panels[k]['stroke'] for k in row[:2]]
    main=next((j for j,p in enumerate(panels) if p['bounds'][1]<H*.18 and p['children']>=4 and p['dash']),None)
    left=next((j for j,p in enumerate(panels) if p['bounds'][2]<W*.3 and p['bounds'][3]<H*.46 and not p['dash']),None)
    border(main,160,10,640,176);border(left,12,24,130,145)
    txt(data['title'],480,24,600,18)
    for idx,(x,asset) in enumerate([(77,'input'),(882,'output')]):
        txt(data[asset],x,39,134,16)
        pic(asset,x-51,53,102,102)
    black='151515'
    path([[143,99],[173,99]])
    blocks=[]
    for i,(p,start,end,out) in enumerate([(u,174,367,409),(v,466,690,741)]):
        count=len(data['backbones'][i]);stage=p['layers'][:count]
        stage_label=data['stages'][i] if framework else 'Stage '+str(i+1)+'   '+data['stages'][i]
        txt(stage_label,(start+end)/2,43,end-start+24,13.5,black,True)
        pitch=(end-start-28)/(count-1)
        for j,c in enumerate(stage):
            x=start+14+pitch*j
            h=86-32*(1-abs(2*j/(count-1)-1))**1.7
            box(p,c,x,99,min(28,pitch-8),h,13,black,True)
            if j:path([[stage[j-1]['x']+stage[j-1]['w'],99],[c['x'],99]])
        blocks.append(stage)
        result=data['results'][i]
        box(p,p,out,99,51,86,11,black,False,-32)
        # The two result boxes are the parent nodes. Reorder their marks before children.
        p['marks']=p['marks'][-2:]+p['marks'][:-2]
        path([[stage[-1]['x']+stage[-1]['w'],99],[p['x'],99]])
        pic('icon',out-14,80,28,24)
        txt(result[1],out,115,44,15,black,False,True,notes);txt(result[2],out,132,47,11,black,False,False,notes)
        if data.get('skips'):
            l,r=[stage[j] for j in data['skips'][i]]
            path([[l['cx'],l['y']],[l['cx'],53],[r['cx'],53],[r['cx'],r['y']]],black,1)
            txt('Skips',(l['cx']+r['cx'])/2,61,63,10,black,False,True)
    txt(data['symbol'],444,99,15,15,black,False,True);path([[451,99],[blocks[1][0]['x'],99]])
    path([[v['x']+v['w'],99],[821,99]])
    txt(data.get('shared'),275,153,224,10.5,black,False,True)
    # The lower panels follow the measured relative column widths, subject to legibility.
    x1=min(189,max(172,round(960*panels[row[0]]['bounds'][2]/W)))
    x2=min(564,max(546,round(960*panels[row[1]]['bounds'][2]/W)))
    for j,(x,w,col) in enumerate([(12,x1-12,green),(x1+22,x2-x1-22,orange),(x2+22,926-x2,blue)]):
        border(row[j],x,201,w,237)
        txt(data['panels'][j],x+w/2,216,w-8,16.5,col,True)
    mid=(12+x1)/2
    path([[77,155],[77,201]],green,1.7,True);txt(data['symbol'],92,178,18,13,green,False,True)
    box(b,b['layers'][0],mid,402,110,44,15,green)
    box(b,b['layers'][1],mid,334,134,41,14,green,False,-9)
    txt(desc[2],mid,343,108,13,green,False,True,notes)
    path([[mid,380],[mid,355]],green);path([[mid,313],[mid,293]],green)
    for j,value in enumerate(desc[3:]):txt(value,mid,232+17*j,x1-21,13 if j<3 else 10.7,green,j==0,j in (0,3))
    border(inner(row[1],False),x1+42,237,209,132)
    border(inner(row[1],True),x1+161,264,81,93)
    txt(data['operator'],x1+147,249,203,14,black,True)
    labels={tuple(t['pair']):t['label'] for t in graph.get('transfers',[])}
    def transfer(i):return labels.get(tuple(graph['nodes'][j] for j in pairs[i]),'')
    for j,p in enumerate((a,b)):
        y=283+56*j
        box(p,p,x1+94,y,86,33,13,orange)
        if j:p['marks']=p['marks'][-2:]+p['marks'][:-2]
        path([[p['x']+p['w'],y],[x1+(161 if 'feature' in assets else 215),y]],orange)
        pic('feature',x1+168,y-13,49,26)
        txt(transfer(2+j),x1+229,y,20,15,orange,True,True)
    txt(data['feature'],x1+202,311,79,11,orange)
    txt(transfer(0),x1+36,271,26,12,orange,False,True)
    txt(desc[3],x1+36,328,31,11,green,False,True)
    path([[x1-7,260],[x1+10,260],[x1+10,339],[b['x'],339]],green)
    fork=x1+266
    box(f,f['layers'][0],x2-48,296,76,59,12,orange,False,-9)
    txt(data['fusion'][1],x2-48,305,67,12,orange,False,False,notes)
    box(d,d,x1+261,403,137,37,13,orange)
    txt(data['bypass'],x1+107,403,154,14,orange,True)
    txt(transfer(4),fork+10,369,18,12,orange,False,True)
    l=x2+40;r=779
    inner_id=inner(row[2],True)
    for x,y,w,h in [(l,246,759-l,109),(l,378,759-l,48),(r,246,155,180)]:border(inner_id,x,y,w,h)
    box(f,f,(l+759)/2,246,133,21,12.6,blue,False,0,True)
    f['marks']=f['marks'][-2:]+f['marks'][:-2]
    for j,c in enumerate(f['layers'][1:]):box(f,c,(l+759)/2,276+j*28,743-l,22,11.5,blue)
    box(d,d['layers'][0],(l+759)/2,378,128,21,12,blue,False,0,True)
    txt(data['bypassText'],(l+759)/2,405,754-l,12,blue)
    pos=len(data['backbones'][1]);box(v,v['layers'][pos],856,246,118,21,12.5,blue,False,0,True)
    for j,c in enumerate(v['layers'][pos+1:]):box(v,c,856,275+j*32,140,25,11.5,blue)
    path([[x2-10,296],[l,296]],orange);txt('f' if not data.get('state') else data['state'],x2+10,285,16,13,orange,True,True)
    path([[d['x']+d['w'],403],[l,403]],orange);txt(transfer(6),x2+10,390,19,14,orange,True,True)
    path([[x2+130,201],[x2+130,168],[blocks[1][0]['cx'],168]],blue,1.4,True,False)
    for c,value in zip(blocks[1],data['conditions']):
        x=c['cx'];path([[x,168],[x,c['y']+c['h']]],blue,1.2,True)
        txt(value,x+22,154,41,11,blue,False,True)
    destinations=[[[x1+23,283],[a['x'],283]],[[409,142],[409,201]],
                  [[x1+242,283],[f['layers'][0]['x'],283]],
                  [[x1+242,339],[fork,339],[fork,310],[f['layers'][0]['x'],310]],
                  [[fork,339],[fork,384]],[[759,296],[r,296]],[[759,403],[r,403]]]
    txt(transfer(1),425,176,24,13,orange,False,True)
    for a_name,b_name in graph['edges']:
        j=pairs.index((graph['nodes'].index(a_name),graph['nodes'].index(b_name)))
        lines.append(destinations[j]);styles.append(dict(color=orange if j<5 else blue,weight=1.5,dash=j==1))
    return dict(nodes=nodes,edges=graph['edges'],lines=lines,styles=styles,skips=[],layout='two-pass',pattern=graph['pattern'],
                height=448,background=bg,annotations=[],foreground=notes,credits=data.get('credits',[]),template=profile['key'])
