import json
import hmac
import hashlib
import secrets
import time
from collections import OrderedDict
import re
from pathlib import Path
from threading import Lock

from flask import Flask, abort, jsonify, render_template, request, send_file
from pypdf import PdfReader
from PIL import Image
from analysis_model import Search, matches
from retrieval import retrieve, body_text, target_number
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
ocr_positions = {}
for f in labels.glob("*.json"):
    if f.stem in items:
        lines = json.loads(f.read_bytes())
        ocr_text[f.stem] = " ".join(row[4] for row in lines)
        ocr_positions[f.stem] = lines
searcher = Search(items.values(), ocr_text, ocr_positions)
cache_lock = Lock()
# Reuse results across restarts, but not across library or retrieval code changes.
revision = hashlib.sha256(json.dumps(items, sort_keys=True).encode())
revision.update(json.dumps(ocr_positions, sort_keys=True).encode())
for module in ('ranking.py', 'app.py', 'retrieval.py', 'analysis_model.py', 'language.py', 'paper_demo.py', 'semantic.py', 'vision.py', 'word_reader.py'):
    revision.update(Path(__file__).with_name(module).read_bytes())
search_revision = revision.hexdigest()[:24]
years = sorted({r["year"] for r in items.values() if isinstance(r["year"], int)}, reverse=True)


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
    try:
        service = hashlib.sha256(language.base_url().encode()).hexdigest()[:24]
    except (OSError, ValueError):
        service = ''
    demo = paper_demo.title()
    demo_revision = hashlib.sha256(paper_demo.CONFIG.read_bytes()).hexdigest()[:24] if demo else ''
    return render_template('index.html', total=len(items), years=years, demo=demo,
                           plaintext=language.unencrypted(), venues=sorted({r['venue'] for r in items.values()}),
                           revision=search_revision, service=service, demo_revision=demo_revision)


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


def year_range(params):
    single, start, end = (params.get(k, '').strip() for k in ('year', 'year_from', 'year_to'))
    if not any((single, start, end)):
        return None
    if single:
        if start or end:
            raise ValueError('请选择单个年份或年份范围。')
        start = end = single
    if not all(re.fullmatch('[1-9][0-9]{3}', v) for v in (start, end)):
        raise ValueError('请填写完整的四位年份或起止年份。')
    if int(start) > int(end):
        raise ValueError('起始年份不能晚于结束年份。')
    return int(start), int(end)


@app.get("/browse")
def browse():
    try:
        period = year_range(request.args)
    except ValueError as exc:
        return jsonify(error=str(exc)), 400
    venue, pattern = request.args.get("venue"), request.args.get("pattern")
    page = max(0, request.args.get("page", 0, type=int))
    chosen = [r for r in items.values() if matches(r, venue, pattern, period)]
    chosen.sort(key=lambda r: r['year'] if isinstance(r['year'],int) else 0, reverse=True)
    return jsonify(rows=chosen[page*12:page*12+12], count=len(chosen))


def read_file(upload, mode, figure=''):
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
                pages.append(body_text(page.extract_text() or "", pdf=True,figure=figure))
                report(5 + 12*i/total, f"提取 PDF 正文 · {i}/{total} 页")
            text = "\n".join(pages)
        except Exception as exc:
            raise ValueError("PDF 无法解析，请检查是否加密或损坏。") from exc
        if not text.strip():
            raise ValueError("没有可提取的 PDF 文本，请粘贴方法部分。")
        return re.split(r"\n\s*(?:references|参考文献)\s*\n", text, flags=re.I)[0]
    try:
        return upload.read().decode("utf-8-sig")
    except UnicodeError as exc:
        raise ValueError("文本文件请保存为 UTF-8。") from exc


@app.post("/search")
@tracked
def search():
    started = time.perf_counter()
    report(5, "读取资料")
    try:
        text = request.form.get("text", "").strip()
        if any(key != 'file' for key in request.files) or len(request.files.getlist('file'))>1:
            raise ValueError('仅支持一份代码或文档。')
        period = year_range(request.form)
        figure=target_number(request.form.get('figure',''))
        deep = request.form.get('deep', '1') == '1'
        api_key = request.form.get('api_key','') if deep else ''
        model = request.form.get('model','') if deep else ''
        if deep:
            check_origin()
            if not api_key:
                saved=key_session.read(language.base_url())
                if not saved:
                    raise ValueError('请填写 API Key 并获取模型，或关闭深度分析使用本地检索。')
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
            source = read_file(upload, mode, figure).strip()
        else:
            raise ValueError("请选择有效的检索方式。")
        if not source:
            raise ValueError("请粘贴文本或提供有可读内容的文件。")
        if mode!='code' and 'def forward(' not in source:
            source=body_text(source)
            if not source.strip():raise ValueError('缺少正文依据，请提供方法描述或代码。')
        if len(source)>600000:raise ValueError('正文过长，请选取相关方法章节或模型实现。')
        report(18, "整理正文和代码依据")
        graph, rows = retrieve(searcher,source,pattern,request.form.get("venue"),deep,api_key,model,review,figure,period)
        report(97, "整理候选图与推荐理由")
        public={'pattern':graph['pattern'],'reader':graph['reader']} if deep else graph
        return jsonify(graph=public, rows=rows, elapsed_ms=round((time.perf_counter()-started)*1000, 2))
    except (ValueError, RecursionError) as exc:
        return jsonify(error=str(exc)), 400


if __name__ == "__main__":
    from waitress import serve
    print(f"Loaded {len(items)} figures. http://127.0.0.1:8765", flush=True)
    serve(app, host="127.0.0.1", port=8765, max_request_body_size=25*1024*1024)
