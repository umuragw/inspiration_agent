import json
import hmac
import secrets
import time
from collections import OrderedDict
import re
from pathlib import Path
from threading import Lock

from flask import Flask, abort, jsonify, render_template, request, send_file
from pypdf import PdfReader
from PIL import Image
from analysis_model import Search
from retrieval import retrieve, pictures, extract
import reference
from slides import register
from progress import report, tracked
import language
import paper_demo
import key_session
from library_tools import ROOT, INDEX, IMAGES
from word_reader import read_word

CODE = {".py", ".txt", ".md", ".tex", ".yaml", ".yml", ".json", ".cpp", ".h", ".cu", ".js", ".ts"}
DOCUMENT = {".doc", ".docx", ".pdf"}
PATTERNS = {"architecture", "framework", "pipeline"}

app = Flask(__name__)
app.config.update(MAX_CONTENT_LENGTH=24*1024*1024, TRUSTED_HOSTS=["127.0.0.1", "localhost"])
items = {i["id"]: i for i in json.loads(INDEX.read_bytes()) if (IMAGES/i["file"]).is_file()}
labels = ROOT / "labels"
thumbnails = ROOT / "thumbs"
thumbnails.mkdir(exist_ok=True)
ocr_text = {}
for f in labels.glob("*.json"):
    if f.stem in items:
        ocr_text[f.stem] = " ".join(row[4] for row in json.loads(f.read_bytes()))
searcher = Search(items.values(), ocr_text)
cache_lock = Lock()
remember = register(app,items,lambda: current_handle())


@app.after_request
def headers(response):
    response.headers["Content-Security-Policy"] = "default-src 'self'; img-src 'self' blob: data:; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; object-src 'none'"
    if request.method=='POST':
        response.headers['Cache-Control']='no-store'
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response


@app.errorhandler(413)
def too_large(error):
    return jsonify(error="文件和文本合计不能超过 24 MB。"), 413


@app.get("/")
def home():
    return render_template("index.html", total=len(items),demo=paper_demo.title(),plaintext=language.unencrypted(), venues=sorted({r["venue"] for r in items.values()}))


# Model lists are scoped to the service and key.
model_lists = OrderedDict()
model_secret = secrets.token_bytes(32)


def check_origin():
    if request.headers.get('Origin') not in (None,request.host_url.rstrip('/')) or request.headers.get('Sec-Fetch-Site')=='cross-site':
        raise ValueError('请从本机页面提交。')


def check_client(key):
    check_origin()
    if not language.available(key):
        raise ValueError('请填写此服务的专用 API Key。')
    return hmac.digest(model_secret,(language.base_url()+'\n'+key.strip()).encode(),'sha256')


def current_handle():
    check_origin()
    saved=key_session.read(language.base_url())
    if not saved:
        raise ValueError('密钥已过期。')
    return check_client(saved['key']),saved['key']


def allowed_models(key,refresh=False):
    handle=check_client(key)
    with cache_lock:
        expires,names=model_lists.get(handle,(0,[]))
    if refresh or time.monotonic()>=expires:
        names=language.list_models(key)
        with cache_lock:
            model_lists[handle]=(time.monotonic()+key_session.TTL,names)
            model_lists.move_to_end(handle)
            while len(model_lists)>32:
                model_lists.popitem(last=False)
    return names


@app.post('/models')
def models():
    try:
        check_origin()
        action=request.form.get('action','fetch')
        if action=='clear':
            return key_session.clear(jsonify(models=[]))
        key=request.form.get('api_key','').strip()
        endpoint=language.base_url()
        saved=key_session.read(endpoint) if not key else None
        if not key and not saved:
            if action=='restore':
                return jsonify(models=[])
            raise ValueError('请填写此服务的专用 API Key。')
        names=allowed_models(key or saved['key'],action!='restore')
        response=jsonify(models=names)
        expires=saved['expires'] if saved else key_session.save(response,key,endpoint)
        response.headers['X-Key-Expires']=str(expires)
        return response
    except ValueError as exc:
        return jsonify(error=str(exc)),400


def original(key):
    if key not in items:
        abort(404)
    return IMAGES / items[key]["file"]


@app.get("/image/<key>")
def image(key):
    return send_file(original(key), max_age=86400)


@app.get("/thumb/<key>")
def thumb(key):
    file = original(key)
    path = thumbnails / (key + ".webp")
    with cache_lock:
        if not path.exists():
            with Image.open(file) as im:
                im.thumbnail((700, 420))
                im.save(path, quality=87)
    return send_file(path, max_age=86400)


@app.get("/browse")
def browse():
    venue, pattern = request.args.get("venue"), request.args.get("pattern")
    page = max(0, request.args.get("page", 0, type=int))
    chosen = [r for r in items.values() if (not venue or r['venue']==venue) and (not pattern or r['pattern']==pattern)]
    if not pattern and not venue:
        featured = ["p-segformer-f2","p-detr-f2","p-ldm-f3","p-swinunet-f1","p-clip-f1","p-informer-f2"]
        chosen = [items[i] for i in featured if i in items] + [r for r in chosen if r['id'] not in featured]
    return jsonify(rows=chosen[page*12:page*12+12], count=len(chosen))


def read_file(upload, mode):
    ext = Path(upload.filename).suffix.lower()
    if mode == "code" and ext not in CODE:
        raise ValueError("请选择代码或配置文件。Word 和 PDF 请切换至「上传文档」。")
    if mode == "document" and ext not in DOCUMENT:
        raise ValueError("请选择 Word（DOC、DOCX）或 PDF 文档。")
    if ext in {".doc", ".docx"}:
        text = read_word(upload.stream, ext)
        return re.split(r"\n\s*(?:references|参考文献)\s*\n", text, flags=re.I)[0]
    if ext == ".pdf":
        try:
            pdf = PdfReader(upload.stream)
            pages = []
            total = len(pdf.pages)
            for i, page in enumerate(pdf.pages, 1):
                pages.append(page.extract_text() or "")
                report(5 + 12*i/total, f"提取 PDF 正文 · {i}/{total} 页")
            text = "\n".join(pages)
        except Exception as exc:
            raise ValueError("PDF 无法解析，请检查是否加密或损坏。") from exc
        if not text.strip():
            raise ValueError("没有可提取的 PDF 文本，请粘贴方法部分。")
        return re.split(r"\n\s*(?:references|参考文献)\s*\n", text, flags=re.I)[0]
    try:
        return upload.read(400000).decode("utf-8-sig")
    except UnicodeError as exc:
        raise ValueError("文本文件请保存为 UTF-8。") from exc


@app.post("/search")
@tracked
def search():
    report(5, "读取资料")
    try:
        text = request.form.get("text", "").strip()
        deep = request.form.get("deep") == "1"
        api_key = request.form.get('api_key','') if deep else ''
        model = request.form.get('model','') if deep else ''
        if deep:
            check_origin()
            if not api_key:
                saved=key_session.read(language.base_url())
                if not saved:
                    raise ValueError('密钥已过期，请重新填写并获取模型。')
                api_key=saved['key']
                allowed=allowed_models(api_key)
            else:
                handle=check_client(api_key)
                with cache_lock:
                    expires,allowed=model_lists.get(handle,(0,[]))
                if time.monotonic()>=expires:
                    allowed=[]
            if model not in allowed:
                raise ValueError('请重新获取模型列表并选择可用的解析模型。')
        upload = request.files.get("file")
        review=None
        if request.form.get('example')=='1':
            if deep or upload or request.form.get('mode')!='document':
                raise ValueError('本机论文示例仅使用本地分析。深度分析请单独上传文档。')
            upload,review=paper_demo.open_demo()
        has_file = bool(upload and upload.filename)
        mode = request.form.get("mode")
        pattern = request.form.get("pattern", "")
        if pattern not in PATTERNS and (pattern or mode is not None):
            raise ValueError("请先选择模型结构图、方法框架图或流程图。")
        # Older API clients did not send a mode. Infer it only for those requests.
        if mode is None:
            mode = ("document" if Path(upload.filename).suffix.lower() in DOCUMENT else "code") if has_file else "text"
        if mode == "text":
            source = text
        elif mode in {"code", "document"}:
            if not has_file:
                raise ValueError("请选择要检索的代码文件。" if mode == "code" else "请上传 Word 或 PDF 文档。")
            source = read_file(upload, mode).strip()
        else:
            raise ValueError("请选择有效的检索方式。")
        if not source:
            raise ValueError("请粘贴文本或提供有可读内容的文件。")
        if mode=='document' and not review and upload.filename.lower().endswith('.pdf'):
            review=paper_demo.match_upload(upload)
        samples=paper_demo.sample_crops(upload,review) if review else {}
        drawing=review.get('drawing') if review else None
        picture=request.files.get('reference')
        if picture:
            check_origin()
            key='upload-'+secrets.token_hex(10)
            report(20,'读取参考图，测量轮廓、色彩和分区')
            previews={}
            parts=reference.uploaded(picture.stream,key,previews if deep else None)
            graph,_=extract(source,deep,pattern,api_key,model)
            if review is not None:
                paper_demo.apply_review(graph,source,review)
            if not graph['nodes']:
                raise ValueError('未识别到模块，请启用深度分析，或粘贴如 Encoder → Attention → Decoder 的依赖。')
            row=dict(id=key,title='上传的参考图',paper='',pattern=graph['pattern'])
            ticket=remember(graph,[row],(check_client(api_key),model) if deep else None,parts,drawing,samples,previews)
            return jsonify(graph={'pattern':graph['pattern']},rows=[row],ticket=ticket,direct=True)
        report(18, "定位文档插图" if mode=="document" else "整理输入文本")
        refs = pictures(upload) if mode=="document" else []
        graph, rows = retrieve(searcher,source,pattern,request.form.get("venue"),refs,deep,api_key,model,review)
        report(97, "整理候选图与推荐理由")
        ticket = remember(graph,rows,(check_client(api_key),model) if deep else None,drawing=drawing,samples=samples)
        public={'pattern':graph['pattern'],'reader':graph['reader']} if deep else graph
        return jsonify(graph=public, rows=rows, ticket=ticket)
    except (ValueError, RecursionError) as exc:
        return jsonify(error=str(exc)), 400


if __name__ == "__main__":
    from waitress import serve
    print(f"Loaded {len(items)} figures. http://127.0.0.1:8765", flush=True)
    serve(app, host="127.0.0.1", port=8765, max_request_body_size=25*1024*1024)
