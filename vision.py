"""Measure the figure ink, regions and likely connections, without inventing edges."""
import json
import math
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache

import cv2
import numpy as np
from PIL import Image, ImageOps
from library_tools import ROOT, INDEX, IMAGES
cv2.setNumThreads(1)


def gray_image(im):
    im.thumbnail((900,700))
    if "A" in im.getbands():
        bg=Image.new("RGB",im.size,"white")
        bg.paste(im,mask=im.getchannel("A"))
        im=bg
    return np.array(im.convert('L'))


def boxes_in(g):
    h,w=g.shape
    edges=cv2.Canny(g,43,114)
    mask=cv2.morphologyEx(edges,cv2.MORPH_CLOSE,np.ones((3,3),np.uint8))
    contours,_=cv2.findContours(mask,cv2.RETR_LIST,cv2.CHAIN_APPROX_SIMPLE)
    raw=[]
    for c in contours:
        x,y,a,b=cv2.boundingRect(c)
        if min(a,b)<12 or a*b<max(350,w*h*.0013) or a*b>w*h*.48 or not .16<a/b<10:
            continue
        if cv2.contourArea(c)<a*b*.72:continue
        poly=cv2.approxPolyDP(c,.026*cv2.arcLength(c,True),True)
        if len(poly)>10 or not cv2.isContourConvex(poly):continue
        raw.append((x,y,a,b))
    boxes=[]
    for x,y,a,b in sorted(raw,key=lambda r:r[2]*r[3]):
        if any(x-4<X+A/2<x+a+4 and y-4<Y+B/2<y+b+4 for X,Y,A,B in boxes):continue
        boxes.append((x,y,a,b))
        if len(boxes)>=50:break
    return boxes,edges


def connections(g,boxes):
    # Probe the gap between adjacent aligned rectangles for line support.
    dark=(g<170).astype('uint8')
    ink=cv2.dilate(dark,np.ones((3,3),'uint8'))
    links=[]
    for axis in (0,1):
        points=boxes if not axis else [(y,x,b,a) for x,y,a,b in boxes]
        pix=ink if not axis else ink.T
        for i,(x,y,w,h) in enumerate(points):
            nearest=[]
            for j,(u,v,a,b) in enumerate(points):
                dist=u-x-w
                if i==j or not 4<=dist<=pix.shape[1]*.36:continue
                lo,hi=max(y+2,v+2),min(y+h-2,v+b-2)
                if hi<=lo:continue
                block=pix[lo:hi,x+w+1:u-1]
                if block.size and block.mean(1).max()>=.62:
                    nearest.append((dist,j))
            for dist,j in sorted(nearest):
                if dist<=min(nearest)[0]+6:links.append((i,j))
    return links


def topology(n,links):
    deg=np.zeros(n)
    for i,j in links:deg[i]+=1;deg[j]+=1
    return [min(1,n/15),len(links)/max(1,n),float(np.mean(deg>=3)) if n else 0,
            float(np.mean(deg==1)) if n else 0,float(np.mean(deg==0)) if n else 0]


def features(im):
    g=gray_image(im)
    h,w=g.shape
    boxes,edges=boxes_in(g)
    links=connections(g,boxes)
    horiz=cv2.morphologyEx(edges,cv2.MORPH_OPEN,np.ones((1,max(8,w//32)),np.uint8))
    vert=cv2.morphologyEx(edges,cv2.MORPH_OPEN,np.ones((max(8,h//32),1),np.uint8))
    density=np.zeros_like(g)
    for x,y,a,b in boxes:cv2.rectangle(density,(x,y),(x+a,y+b),255,-1)
    vec=[]
    for image,weight in [(edges,1),(density,1.1),(horiz,.75),(vert,.75)]:
        grid=cv2.resize(image,(10,7),interpolation=cv2.INTER_AREA).astype(float).ravel()
        vec.extend(grid*weight/max(1,np.linalg.norm(grid)))
    vec.extend([min(w/h,4)/5,min(h/w,4)/5])
    return dict(vector=np.array(vec,dtype='float32'),topo=topology(len(boxes),links),
                layout='横向' if w/h>1.4 else '纵向' if h/w>1.4 else '方形',
                boxes=boxes,links=links,size=(w,h))


def measure(item):
    with Image.open(IMAGES/item['file']) as im:
        info=features(im)
    return item['id'],info


def build():
    rows=[r for r in json.loads(INDEX.read_bytes()) if (IMAGES/r['file']).exists()]
    if not rows:return
    with ThreadPoolExecutor(3) as pool:
        result=dict(pool.map(measure,rows))
    matrix=np.stack([r.pop('vector') for r in result.values()])
    np.savez_compressed(ROOT/'vision.npz',ids=list(result),vectors=matrix,
                        info=json.dumps(result,ensure_ascii=False))
    print("Visual index",len(rows),"figures,",sum(bool(r['links']) for r in result.values()),"with line evidence")


@lru_cache(1)
def load():
    if not (ROOT/'vision.npz').exists():return [],None,{}
    with np.load(ROOT/'vision.npz') as f:
        return f['ids'].tolist(),f['vectors'],json.loads(str(f['info']))


def similarity(refs):
    ids,vecs,_=load()
    if not ids or not refs:return {}
    def norm(m):return m/np.maximum(np.linalg.norm(m,axis=1,keepdims=True),1e-8)
    sim=norm(vecs)@norm(np.stack([v['vector'] for v in refs])).T
    return dict(zip(ids,sim.max(axis=1).tolist()))


def graph_match(graph,info):
    nodes=graph['nodes']
    if not graph['edges'] or not info.get('links'):return None
    target=topology(len(nodes),[(nodes.index(a),nodes.index(b)) for a,b in graph['edges']])
    diff=np.abs(np.subtract(target,info['topo']))
    return float(np.exp(-np.dot(diff,[.45,.72,1.6,.85,1.15])))


if __name__=='__main__':
    build()
