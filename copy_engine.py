"""Single-reference implementation of the copy skill, shared by all figure types."""
from math import ceil
from statistics import median
from zipfile import ZipFile
from defusedxml import ElementTree

from diagram import depth_map, units
import overview
import redraw
import scene


def measured(nodes, graph, parts, profile, edit, mapped):
    """Transfer actual anchors in reading order. Never inherit reference edges."""
    if not profile or len(nodes)<2 or any(p.get('layers') for p in nodes):return
    width,height=profile['size']
    page=min(640,max(380,round(960*height/width)))
    def transform(box):
        x,y,r,b=box
        return [18+924*x/width,16+(page-32)*y/height,924*(r-x)/width,(page-32)*(b-y)/height]
    vertical=profile['layout']=='纵向'
    def center(rect):
        x,y,w,h=rect
        return (y+h/2,x+w/2) if vertical else (x+w/2,y+h/2)
    depth=depth_map(nodes,graph['edges'])
    order=sorted(range(len(nodes)),key=lambda i:depth[nodes[i]['name']])
    anchors=[]
    for i,p in enumerate(parts):
        rect=transform(p['bounds'])
        if min(rect[2:])>=14 and max(rect[2:])>=42:anchors.append((center(rect),i,rect))
    if len(anchors)<len(nodes):return
    anchors.sort()
    chosen=[anchors[round(j*(len(anchors)-1)/(len(nodes)-1))] for j in range(len(nodes))]
    # An anchor holds both the layout position and the measured silhouette.
    slots=[dict(id=str(idx),region=i,rect=rect) for idx,(_,i,rect) in zip(order,chosen)]
    for slot in slots:
        if int(slot['id']) in mapped:slot.pop('region')
    frames=[]
    for i,panel in enumerate(profile['panels']):
        l,t,r,b=panel['bounds']
        members=[parts[k]['bounds'] for _,k,_ in chosen]
        if any(l<=x and t<=y and r>=u and b>=v for x,y,u,v in members):
            frames.append(dict(panel=i,rect=transform(panel['bounds'])))
    frames.sort(key=lambda f:-f['rect'][2]*f['rect'][3])
    spec=dict(height=page,slots=slots,frames=frames)
    return scene.attempt(nodes,graph,parts,spec,edit)


def reflow(nodes,graph,profile,parts,edit):
    """Resample the reference rhythm for a different node count or branch topology."""
    depth=depth_map(nodes,graph['edges'])
    levels=max(depth.values())+1
    ranks=[[i for i,p in enumerate(nodes) if depth[p['name']]==d] for d in range(levels)]
    kind=graph['pattern']
    vertical=graph.get('direction')=='vertical' or (graph.get('direction','auto')=='auto' and
             (kind=='pipeline' or profile and profile['layout']=='纵向'))
    if max(map(len,ranks))>5 or levels>(6 if vertical else 8) or not graph['edges']:
        order=[i for rank in ranks for i in rank]
        count=min(6,max(2,ceil(len(order)**.5)))
        ranks=[order[j:j+count] for j in range(0,len(order),count)]
        if graph['edges']:
            for rank in ranks[1::2]:rank.reverse()
        vertical=True
    # Weight each band by the actual shape proportions, keeping branches aligned.
    weights=[]
    for rank in ranks:
        ratios=[nodes[i]['aspect'] for i in rank]
        weights.append(min(1.6,max(.65,median(ratios)**(-.35 if vertical else .35))))
    page=round(min(640,max(380,960*profile['size'][1]/profile['size'][0]))) if profile else 540
    if (len(ranks)>4 and vertical) or max(map(len,ranks))>3:page=max(page,530)
    slots=[];frames=[];offset=24
    extent=page if vertical else 960
    for rank,weight in zip(ranks,weights):
        step=(extent-48)*weight/sum(weights)
        across=((960 if vertical else page)-48)/len(rank)
        x,y,w,h=(24,offset,912,step) if vertical else (offset,24,step,page-48)
        if profile and profile['panels'] and (kind=='framework' or len(rank)>1):
            panel=overview.panel_for(profile,nodes[rank[0]])
            frames.append(dict(panel=panel,rect=[x+5,y+5,w-10,h-10]))
        for j,i in enumerate(rank):
            p=nodes[i]
            cw,ch=(across,step) if vertical else (step,across)
            cx=x+cw*(j+.5 if vertical else .5)
            cy=y+ch*(.5 if vertical else j+.5)
            ratio=p['aspect'];tall=ratio<.7 and ch>=110
            span=units(p['name'])*13+22
            bh=min(ch-32,max(40, min(200 if tall else 105, 108/ratio),span if tall else 0))
            bw=min(cw-36,max(32 if tall else max(68,span),min(255,bh*ratio)))
            slots.append(dict(id=str(i),rect=[cx-bw/2,cy-bh/2,bw,bh],rotate=tall,size=16))
        offset+=step
    if profile and profile['panels'] and not frames:
        frames.append(dict(panel=overview.panel_for(profile,nodes[0]),rect=[16,16,928,page-32]))
    return scene.attempt(nodes,graph,parts,dict(height=page,slots=slots,frames=frames),edit)


def compose(nodes,graph,parts,design,edit):
    if not parts or len({p['key'] for p in parts})!=1:raise ValueError('请选择一张参考图。')
    profile=redraw.primary(parts)
    proposal=design.get('scene')
    plan=scene.attempt(nodes,graph,parts,proposal,edit)
    if plan and not overview.sparse(plan,graph,profile):return plan,''
    notice='视觉布局未通过核对，已按所选参考图重新排版。' if proposal else ''
    rich=any(p.get('layers') for p in nodes)
    if rich and graph['pattern']=='pipeline' and profile:
        plan=redraw.execution(nodes,graph,profile,{},edit)
        if plan:return plan,notice
    if not rich and not graph.get('transfers'):
        plan=measured(nodes,graph,parts,profile,edit,design.get('mapping',{}))
        if plan and not overview.sparse(plan,graph,profile):
            plan['layout']='anchors-'+graph['pattern']
            return plan,notice
    if not rich and not graph.get('transfers') and (not graph.get('facts') or profile and profile['panels']):
        plan=reflow(nodes,graph,profile,parts,edit)
        if plan:
            plan['layout']='reference-'+graph['pattern']
            return plan,notice
    # Nested operators need a larger reading area than the original anchors.
    plan=overview.compose(nodes,graph,profile,edit)
    if not plan:raise ValueError('无法清晰排入单页，请缩小要绘制的资料范围。')
    return plan,notice


def check_slide(stream,plan):
    """Check the actual package, including editable text and group provenance."""
    with ZipFile(stream) as deck:
        slides=[n for n in deck.namelist() if n.startswith('ppt/slides/slide') and n.endswith('.xml')]
        if len(slides)!=1:raise ValueError('导出文件必须只有一页。')
        root=ElementTree.fromstring(deck.read(slides[0]))
        groups=root.findall('.//{*}grpSp')
        texts=root.findall('.//{*}t')
        if len(groups)<len(plan['nodes']) or not texts:
            raise ValueError('导出文件缺少可编辑模块或文字。')
        for pic in root.findall('.//{*}pic'):
            size=pic.find('./{*}spPr/{*}xfrm/{*}ext')
            if size is None or (int(size.get('cx'))*int(size.get('cy'))>
                                .85*960*plan.get('height',540)*12700**2):
                raise ValueError('不允许用整图代替可编辑对象。')
    stream.seek(0)
    return stream
