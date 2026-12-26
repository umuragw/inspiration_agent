"""Isolate a real label-bearing module. No synthetic fallback for unverified art."""
from base64 import b64encode
from io import BytesIO

import cv2
import numpy as np
from PIL import Image


def hex_color(pixel):
    return bytes(np.asarray(pixel,dtype=np.uint8)).hex().upper()


def extract(img, bounds, words):
    l,t,r,b=bounds
    w,h=r-l,b-t
    if min(w,h)<14 or w/h<.55 or w/h>8 or w*h>1600000:
        return
    # The index stores downsampled bounding boxes, often just INSIDE the stroke.
    pad=max(6,min(18,round(min(w,h)*.13)))
    x,y=max(0,l-pad),max(0,t-pad)
    tile=np.asarray(img.crop((x,y,min(img.width,r+pad),min(img.height,b+pad))))
    interior=tile[t-y+2:b-y-2,l-x+2:r-x-2]
    # Estimate background from the most common colour cluster, excluding glyphs.
    pixels=interior.reshape(-1,3).astype(np.int32)
    codes=(pixels//16)@np.array([256,16,1])
    base=np.median(pixels[codes==np.bincount(codes).argmax()],axis=0)
    near=np.max(abs(pixels-base),axis=1)<18
    if near.mean()<.48:
        return
    base=np.median(pixels[near],axis=0).astype(np.uint8)
    diff=np.max(cv2.absdiff(tile,tuple(map(int,base))),axis=2)
    # Pick the enclosed fill, rejecting leaks into the canvas and unrelated panels.
    contour=None
    for delta in (21,13,32,9):
        mask=(diff<delta).astype('uint8')
        candidates=cv2.findContours(mask,cv2.RETR_LIST,cv2.CHAIN_APPROX_SIMPLE)[0]
        for c in candidates:
            a,d,cw,ch=cv2.boundingRect(c)
            if a*d==0 or a+cw>=tile.shape[1] or d+ch>=tile.shape[0]:
                continue
            if max(abs(a+x-l),abs(d+y-t),abs(a+cw+x-r),abs(d+ch+y-b))>pad+2:
                continue
            if not .72*w<=cw<=1.18*w or not .72*h<=ch<=1.18*h:
                continue
            if mask[c[0,0,1],c[0,0,0]]==0 or cv2.contourArea(c,oriented=True)>0:
                continue
            hull=cv2.convexHull(c)
            if cv2.contourArea(c)<cw*ch*.70 or cv2.contourArea(hull)<cw*ch*.76:
                continue
            contour=hull
            break
        if contour is not None:
            break
    if contour is None:
        return
    inner=np.zeros(diff.shape,'uint8')
    cv2.drawContours(inner,[contour],0,1,-1)
    # Only remove the original lettering. Reject diagrams, photos and ambiguous
    # interiors rather than retaining old connections or erasing embedded modules.
    letters=np.zeros_like(inner)
    for left,top,right,bottom,_ in words:
        if left<l-w*.06 or right>r+w*.06 or top<t-h*.08 or bottom>b+h*.08:
            return
        cv2.rectangle(letters,(left-x-1,top-y-1),(right-x+1,bottom-y+1),1,-1)
    core=cv2.erode(inner,np.ones((5,5),'uint8'))>0
    other=core & (letters==0) & (diff>46)
    if other.sum()>max(9,core.sum()*.006):
        return
    lettering=core & (letters>0) & (diff>45)
    if lettering.sum()<6 or lettering.sum()>core.sum()*.36:
        return
    ink=tile[lettering & (diff>=np.percentile(diff[lettering],85))]
    # Measure the band around the fill. Keep the source pixels (including
    # antialiasing), trimming protruding arrows beyond the edge of the module.
    dist=cv2.distanceTransform(1-inner,cv2.DIST_L2,5)
    rings=[tile[(dist>i)&(dist<=i+1)] for i in range(min(7,pad-1))]
    colors=[np.median(row,axis=0) for row in rings if len(row)]
    if len(colors)<3:
        return
    contrast=np.max(abs(np.array(colors)-base),axis=1)
    width=1
    if contrast[0]<12:
        return
    for i in range(1,len(colors)-1):
        if contrast[i]<contrast[:i].max()*.43 or contrast[i]<15:
            break
        if np.max(abs(colors[i]-colors[-1]))<10:
            break
        width=i+1
    edge=colors[np.argmax(contrast[:width])]
    if np.max(abs(colors[0]-colors[-1]))<10:
        width=0  # Borderless source, do not add a stroke.
    keep=(dist<=width+.35)
    cleaned=tile.copy()
    cleaned[(letters>0)&(inner>0)]=base

    alpha=np.where(keep,255,0).astype('uint8')
    a,d,cw,ch=cv2.boundingRect(alpha)
    # Asymmetric cut-outs at the corners often indicate overlaid badges.
    silhouette=alpha[d:d+ch,a:a+cw]
    if np.count_nonzero(silhouette!=silhouette[::-1,::-1])>cw*ch*.038:
        return
    corner=max(4,min(cw,ch)//4)
    corners=[np.count_nonzero(piece[:corner,:corner]) for piece in
             (silhouette,silhouette[::-1],silhouette[:,::-1],silhouette[::-1,::-1])]
    if max(corners)-min(corners)>corner*corner*.16:
        return
    rgba=np.dstack((cleaned,alpha))[d:d+ch,a:a+cw]
    stream=BytesIO()
    Image.fromarray(rgba).save(stream,format='PNG')
    text_ratio=np.median([bottom-top for _,top,_,bottom,_ in words])/ch
    return dict(bounds=[x+a,y+d,x+a+cw,y+d+ch],aspect=cw/ch,
                fill=hex_color(base),stroke=hex_color(edge) if width else '',
                ink=hex_color(np.median(ink,axis=0)),rounded=not bool(alpha[d,a]),
                text_ratio=float(text_ratio),art=b64encode(stream.getvalue()).decode('ascii'))

def tint_art(original,part):
    from base64 import b64decode
    tone=part.get('variant','keep')
    if tone=='keep':
        return original
    image=np.array(Image.open(BytesIO(b64decode(original))).convert('RGBA'))
    rgb=image[:,:,:3].astype(float)
    base=np.array(list(bytes.fromhex(part['fill'])))
    # Shift only the source fill. Protect outlines, transparent corners and text contrast.
    anchor={'cool':[109,176,231],'warm':[244,177,111],'light':[255,255,255],
            'mint':[105,198,165],'violet':[177,146,228]}[tone]
    weight=np.clip(1-np.max(abs(rgb-base),axis=2)/48,0,1)[:,:,None]
    shift=(np.array(anchor)-base)*(.25 if base.mean()>135 else .13)
    image[:,:,:3]=np.clip(rgb+weight*shift,0,255).astype('uint8')
    buf=BytesIO()
    Image.fromarray(image).save(buf,format='PNG')
    return b64encode(buf.getvalue()).decode('ascii')


def artwork(part):
    """Keep the exact cutout by default. Manual corner edits warp its own rim."""
    original=tint_art(part['art'],part)
    mode=part.get('shape','original')
    if mode=='original':
        return original
    from base64 import b64decode
    image=np.array(Image.open(BytesIO(b64decode(original))).convert('RGBA'))
    h,w=image.shape[:2]
    radius=min(w,h)*.24 if mode=='round' else 0
    yy,xx=np.indices((h,w),dtype=np.float32)
    # Stretch the four edge strips around the requested corners, keeping
    # the source border colours, texture and thickness.
    dx=np.minimum(xx,w-1-xx)
    dy=np.minimum(yy,h-1-yy)
    distance=radius-np.hypot(np.maximum(radius-dx,0),np.maximum(radius-dy,0))
    corner=(dx<radius)&(dy<radius)
    inset=np.where(corner,distance,np.minimum(dx,dy))
    side=dx<dy
    xmap=np.where(side,np.where(xx<w/2,inset,w-1-inset),w//2)
    ymap=np.where(side,h//2,np.where(yy<h/2,inset,h-1-inset))
    output=cv2.remap(image,xmap.astype('float32'),ymap.astype('float32'),cv2.INTER_LINEAR)
    buf=BytesIO()
    Image.fromarray(output).save(buf,format='PNG')
    return b64encode(buf.getvalue()).decode('ascii')
