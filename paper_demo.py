"""Optional private PDF fixture and human-reviewed annotations for local tests."""
import hashlib
from io import BytesIO
import json
from pathlib import Path

from werkzeug.datastructures import FileStorage

CONFIG = Path(__file__).with_name('.env.demo.json')


def settings():
    if not CONFIG.is_file():
        return None
    data=json.loads(CONFIG.read_text(encoding='utf-8-sig'))
    path=Path(data['file'])
    if path.suffix.lower()!='.pdf' or not path.is_file() or path.stat().st_size>24*1024*1024:
        raise ValueError('本机测试 PDF 不可用，请检查文件是否移动或过大。')
    return path,data


def title():
    try:
        demo=settings()
        return demo[0].stem if demo else ''
    except (ValueError,KeyError,OSError,TypeError):
        return ''


def open_demo():
    demo=settings()
    if not demo:
        raise ValueError('未配置本机测试 PDF。')
    path,review=demo
    raw=path.read_bytes()
    if hashlib.sha256(raw).hexdigest()!=review['sha256']:
        raise ValueError('测试 PDF 版本已更改，请重新核对示例标注。')
    return FileStorage(stream=BytesIO(raw),filename=path.name),review


def apply_review(graph,source,review):
    compact=''.join(source.split())
    nodes=[row[0] for row in review['modules']]
    if (not 1<=len(nodes)<=24 or len(set(nodes))!=len(nodes)
            or any(''.join(n.split()) not in compact for n in nodes)
            or ''.join(review['evidence'].split()) not in compact):
        raise ValueError('示例标注与 PDF 正文不匹配。')
    pairs=[]
    transfers=[]
    for a,b,label in review['edges']:
        if not (0<=a<len(nodes) and 0<=b<len(nodes) and a!=b):
            raise ValueError('示例依赖包含未确认的模块。')
        pair=[nodes[a],nodes[b]]
        pairs.append(pair)
        transfers.append(dict(pair=pair,label=label))
    graph.pop('code',None)
    graph.update(nodes=nodes,edges=pairs,transfers=transfers,functions={},facts={},
                 reader='本机 PDF · 使用已核对的示例标注',
                 **{k:review[k] for k in ('task','innovation','method','evidence','note')})
    for name,role,phase,src,dst in review['modules']:
        graph['functions'][name]=role
        steps=review.get('steps',{}).get(name,[])
        graph['facts'][name]=dict(phase=phase,input=src,output=dst,steps=steps[:5])


def match_upload(upload):
    """Use local annotations only when every byte of the submitted PDF matches."""
    if not CONFIG.is_file():return None
    try:
        data=json.loads(CONFIG.read_text(encoding='utf-8-sig'))
        upload.stream.seek(0)
        return data if hashlib.sha256(upload.stream.read()).hexdigest()==data['sha256'] else None
    except (ValueError,OSError,KeyError,TypeError):return None
    finally:upload.stream.seek(0)


def sample_crops(upload,review):
    if not review or not review.get('crops'):return {}
    import pypdfium2 as pdfium
    from contextlib import closing
    from base64 import b64encode
    result={}
    upload.stream.seek(0)
    try:
        with pdfium.PdfDocument(upload.stream) as pdf:
            for name,coords in review['crops'].items():
                page,x,y,u,v=coords
                if not (0<=x<u<=1 and 0<=y<v<=1 and name in ('input','output')):continue
                with closing(pdf[page-1]) as pg:
                    w,h=pg.get_size()
                    scale=min(6,360/max(w*(u-x),h*(v-y)))
                    with closing(pg.render(scale=scale,crop=(w*x,h*(1-v),w*(1-u),h*y))) as bitmap:
                        buf=BytesIO();bitmap.to_pil().convert('RGB').save(buf,'PNG')
                        result[name]=b64encode(buf.getvalue()).decode('ascii')
    finally:upload.stream.seek(0)
    return result
