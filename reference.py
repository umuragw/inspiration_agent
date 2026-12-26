"""Recover editable primitives from a reference, without copying its dataflow."""
import cv2
import numpy as np
from PIL import Image, ImageOps
from source_art import hex_color


def thumbnail(img):
    from base64 import b64encode
    from io import BytesIO
    small=img.convert('RGB')
    small.thumbnail((1280,960),Image.Resampling.LANCZOS)
    small.info.clear()
    buf=BytesIO()
    small.save(buf,'JPEG',quality=90,subsampling=0)
    return 'data:image/jpeg;base64,'+b64encode(buf.getvalue()).decode('ascii')


def uploaded(stream, key, previews=None):
    try:
        with Image.open(stream, formats=['PNG','JPEG','WEBP']) as src:
            if (src.width*src.height>18000000 or min(src.size)<48 or
                    max(src.size)>10000 or getattr(src,'is_animated',False)):
                raise ValueError('请使用静态参考图，短边至少 48 像素，总像素不超过 1800 万。')
            rgba=ImageOps.exif_transpose(src).convert('RGBA')
            img=Image.new('RGB',rgba.size,'white')
            img.paste(rgba,mask=rgba.getchannel('A'))
    except (Image.DecompressionBombError, OSError, SyntaxError) as exc:
        raise ValueError('无法读取参考图，请选择有效的 PNG、JPEG 或 WebP 文件。') from exc
    parts=measure(img,key)
    if not parts:
        raise ValueError('未找到可复用的模块。请裁去页面边缘，使用含清晰模块边框和文字的参考图。')
    if previews is not None:previews[key]=thumbnail(img)
    return parts


def contours(rgb):
    H,W=rgb.shape[:2]
    dark=(rgb.min(2)<166).astype('uint8')
    # Reconnect only long collinear dashes. Keep geometry separate from glyphs.
    lines=np.zeros_like(dark)
    for axis in (0,1):
        def kernel(n):return np.ones((1,n) if not axis else (n,1),'uint8')
        strip=cv2.morphologyEx(dark,cv2.MORPH_OPEN,kernel(max(4,W//270)))
        strip=cv2.morphologyEx(strip,cv2.MORPH_CLOSE,kernel(max(13,W//52)|1))
        lines|=cv2.morphologyEx(strip,cv2.MORPH_OPEN,kernel(max(25,W//16)))
    lines=cv2.dilate(lines,np.ones((5,5),'uint8'))
    # Pair continuous or dashed horizontal borders, then check both uprights.
    found=[]
    strips=[]
    plain=cv2.morphologyEx(dark,cv2.MORPH_OPEN,np.ones((1,max(5,W//240)),'uint8'))
    plain=cv2.morphologyEx(plain,cv2.MORPH_CLOSE,np.ones((1,max(15,W//52)|1),'uint8'))
    for c in cv2.findContours(plain,cv2.RETR_LIST,cv2.CHAIN_APPROX_SIMPLE)[0]:
        x,y,w,h=cv2.boundingRect(c)
        if w>W*.12 and h<max(14,H*.025):strips.append((x,y+h//2,x+w))
    for x,y,u in strips[:100]:
        for a,b,c in strips[:100]:
            if b-y<H*.13 or max(abs(a-x),abs(c-u))>min(W*.04,(u-x)*.2):continue
            radius=max(6,W//30)
            ends=[]
            for e in (x,u):
                left=max(0,e-radius)
                values=dark[y:b,left:e+radius].mean(0)
                if values.max()<.41:break
                idx=np.flatnonzero(values>=.41)
                ends.append(int(left+min(idx,key=lambda k:abs(left+k-e)-values[k]*4)))
            if len(ends)==2 and min(dark[y,max(x,0):u].mean(),dark[b,x:u].mean())>.37:
                l,r=ends
                found.append((l,y,r,b,2,.99 if x-l>6 else 1))
    borders=found
    found=[]
    for mode,mask in enumerate((dark,(rgb.min(2)<244).astype('uint8'),lines)):
        for c in cv2.findContours(mask,cv2.RETR_LIST,cv2.CHAIN_APPROX_SIMPLE)[0]:
            x,y,w,h=cv2.boundingRect(c)
            area=w*h
            if (min(w,h)<max(11,max(H,W)*.009) or not .10<w/h<11 or
                    not .0008*W*H<area<.92*W*H or (mode==2 and area<.023*W*H)):
                continue
            ratio=cv2.contourArea(c)/area
            if ratio<.83:continue
            if any(max(abs(x-a),abs(y-b),abs(x+w-u),abs(y+h-v))<=max(7,.044*min(w,h)) for a,b,u,v,*_ in found):continue
            found.append((x,y,x+w,y+h,mode,ratio))
            if len(found)>=280:return borders[:40]+found
    return borders[:40]+found


def style(rgb,box):
    x,y,u,v,mode,ratio=box
    h,w=v-y,u-x
    gap=min(7,max(2,min(w,h)//7))
    # Sample parallel scanlines beside the inside edge, discarding short spurs.
    pad=6
    tile=rgb[max(0,y-pad):v+pad,max(0,x-pad):u+pad]
    dx,dy=min(x,pad),min(y,pad)
    rows=[]
    for a,l,r,t,b in [(tile,dx,dx+w,dy,dy+h),(tile.transpose(1,0,2),dy,dy+h,dx,dx+w)]:
        for start in (t,b):
            band=a[max(0,start-pad):start+pad,l+gap:r-gap]
            score=(255-band.min(2)).mean(1)
            rows.append(band[score.argmax()])
    edge=np.concatenate(rows)
    ink=edge[edge.min(1)<183]
    strength=len(ink)/len(edge)
    stroke=hex_color(np.percentile(ink,20,axis=0)) if strength>.34 else ''
    dash=.34<strength<.83
    pix=rgb[y+gap:v-gap,x+gap:u-gap].reshape(-1,3)[::max(1,w*h//6000)]
    base=np.median(pix,axis=0)
    diff=np.max(abs(pix-base),axis=1)
    text=pix[diff>=max(45,np.percentile(diff,98))]
    color=hex_color(np.median(text,axis=0)) if len(text) else '151515'
    if abs(float(np.mean(bytes_to_rgb(color)))-base.mean())<80:
        color='151515' if base.mean()>130 else 'FFFFFF'
    return dict(fill=hex_color(base),ink=color,stroke=stroke,dash=dash,
                rounded=bool(ratio<.95 and mode!=2 or dash and ratio<.994),
                flat=float((diff<22).mean()),aspect=w/h)


def bytes_to_rgb(color):return list(bytes.fromhex(color))


def measure(image,key,words=None):
    img=image.copy()
    img.thumbnail((1800,1600))
    rgb=np.asarray(img)
    W,H=img.size
    sx,sy=image.width/W,image.height/H
    boxes=contours(rgb)
    if not boxes:return []
    if words is None:
        import ocr
        with ocr.lock:
            rows,_=ocr.engine()(cv2.cvtColor(rgb,cv2.COLOR_RGB2BGR),use_cls=False)
        words=[]
        for corners,name,score in rows or []:
            if score<.54:continue
            xs,ys=zip(*corners)
            words.append((min(xs)*sx,min(ys)*sy,max(xs)*sx,max(ys)*sy,name))
    panels=[]
    parts=[]
    for box in boxes:
        x,y,u,v,mode,ratio=box
        w,h=u-x,v-y
        bounds=[round(x*sx),round(y*sy),round(u*sx),round(v*sy)]
        names=[s for a,b,c,d,s in words if x*sx<=(a+c)/2<=u*sx and y*sy<=(b+d)/2<=v*sy and c-a<1.55*w*sx and d-b<1.55*h*sy]
        children=sum(x<=a and y<=b and c<=u and d<=v and (c-a)*(d-b)<w*h*.8 for a,b,c,d,*_ in boxes)
        st=style(rgb,box)
        if (w*h>.025*W*H and (children or len(names)>=4) and st['stroke']):
            panels.append(dict(bounds=bounds,stroke=st['stroke'],dash=st['dash'],rounded=st['rounded'],children=children))
            continue
        if (mode==2 or children or st['flat']<.6 or w*h>.78*W*H or
                (not st['stroke'] and min(bytes_to_rgb(st['fill']))>=247)):
            continue
        if not names and not (st['stroke'] and st['flat']>.68 and (w*h>W*H*.002 or h>H*.09)):continue
        if len(names)>4:continue
        if st['aspect']<.65 and h>.3*H and st['fill'] in ('FFFFFF','FEFEFE') and len(names)>1:continue
        parts.append(dict(key=key,box=len(parts),label=' '.join(names)[:80] or ('竖向' if w<h else '横向')+'区域 '+str(len(parts)+1),
                          bounds=bounds,native=True,**st))
    if not parts:return []
    unique=[]
    for panel in panels:
        x,y,u,v=panel['bounds']
        if any(max(abs(x-a),abs(u-c))<(u-x)*.16 and max(abs(y-b),abs(v-d))<(v-y)*.16 for a,b,c,d in [p['bounds'] for p in unique]):continue
        unique.append(panel)
    panels=unique
    panels.sort(key=lambda p:(p['bounds'][1],p['bounds'][0]))
    bars=[p for p in parts if p['aspect']<.68]
    midpoints=np.array([[(a+c)/2,(b+d)/2] for a,b,c,d in [p['bounds'] for p in parts]])
    dx,dy=np.ptp(midpoints,axis=0) if len(parts)>1 else image.size
    profile=dict(size=list(image.size),panels=panels[:16],bars=len(bars),
                 layout='纵向' if dy>dx*1.22 else '横向',count=len(parts))
    if len(bars)>=3 and len(panels)>=3:
        parts[0]['icons']=pictograms(img,words,sx,sy)
    for p in parts:p['profile']=profile
    return parts[:64]


def pictograms(img,words,sx,sy):
    """Isolated, repeated picture glyphs and stacks of parallel feature planes."""
    from io import BytesIO
    from base64 import b64encode
    rgb=np.array(img);W,H=img.size
    gray=cv2.cvtColor(rgb,cv2.COLOR_RGB2GRAY)
    icons={};symbols=[]
    def keep(name,rect):
        x,y,w,h=rect
        crop=img.crop((max(0,x-1),max(0,y-1),min(W,x+w+1),min(H,y+h+1)))
        buf=BytesIO();crop.save(buf,'PNG');icons[name]=b64encode(buf.getvalue()).decode('ascii')
    for mono,mask in [(True,gray<100),(False,(rgb.max(2)-rgb.min(2)>50)&(rgb.max(2)>140))]:
        ink=cv2.dilate(mask.astype('uint8'),np.ones((3,3),'uint8'))
        for c in cv2.findContours(ink,cv2.RETR_LIST,cv2.CHAIN_APPROX_SIMPLE)[0]:
            x,y,w,h=cv2.boundingRect(c)
            if not (.014*W<w<.14*W and .026*H<h<.16*H and 1<w/h<2.6):continue
            if any(x<(a+r)/(2*sx)<x+w and y<(b+d)/(2*sy)<y+h for a,b,r,d,_ in words):continue
            tile=mask[y:y+h,x:x+w]
            if mono and 1.05<w/h<1.45 and .18<tile.mean()<.6 and cv2.contourArea(c)>.57*w*h:
                for l,t,a,b in symbols:
                    if abs(l-x)<w*.15 and abs(t-y)>h and abs(w-a)+abs(h-b)<w*.15:
                        other=cv2.resize(gray[t:t+b,l:l+a],(w,h))
                        if cv2.matchTemplate(gray[y:y+h,x:x+w],other,cv2.TM_CCOEFF_NORMED)[0,0]>.68:
                            keep('icon',(x,y,w,h))
                symbols.append((x,y,w,h))
            if not mono and 1.35<w/h<2.5 and h<H*.115 and w<W*.115:
                if h<H*.046 or w<W*.045:continue
                long=cv2.morphologyEx(tile.astype('uint8'),cv2.MORPH_OPEN,np.ones((max(7,int(h*.48)),1),'uint8'))
                columns=long.any(0)
                if np.count_nonzero(np.diff(columns.astype(int))==1)>=5 and tile.mean()>.09 and not np.any(tile.mean(1)>.85):
                    keep('feature',(x,y,w,h))
    return icons
