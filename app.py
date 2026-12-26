import json
import re
from pathlib import Path
from threading import Lock

from flask import Flask, abort, jsonify, render_template, request, send_file
from pypdf import PdfReader
from PIL import Image
from analysis_model import analyze, Search, terms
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


@app.after_request
def headers(response):
    response.headers["Content-Security-Policy"] = "default-src 'self'; img-src 'self' blob: data:; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; object-src 'none'"
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response


@app.errorhandler(413)
def too_large(error):
    return jsonify(error="文件和文本合计不能超过 24 MB。"), 413


@app.get("/")
def home():
    return render_template("index.html", total=len(items), venues=sorted({r["venue"] for r in items.values()}))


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


@app.get("/labels/<key>")
def read_labels(key):
    global searcher
    file = original(key)
    from ocr import cache_labels
    with cache_lock:
        rows = cache_labels(file, labels)
        if key not in ocr_text:
            ocr_text[key] = " ".join(row[4] for row in rows)
            searcher = Search(items.values(), ocr_text)
    return jsonify(rows)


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
            text = "\n".join(p.extract_text() or "" for p in pdf.pages[:24])
        except Exception as exc:
            raise ValueError("PDF 无法解析，请检查是否加密或损坏。") from exc
        if not text.strip():
            raise ValueError("没有可提取的 PDF 文本，请粘贴方法部分或模块路径。")
        return re.split(r"\n\s*(?:references|参考文献)\s*\n", text, flags=re.I)[0][:140000]
    try:
        return upload.read(400000).decode("utf-8-sig")
    except UnicodeError as exc:
        raise ValueError("文本文件请保存为 UTF-8。") from exc


@app.post("/search")
def search():
    try:
        text = request.form.get("text", "").strip()
        flow = request.form.get("flow", "").strip()
        upload = request.files.get("file")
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
        graph = analyze(source, flow)
        rows = searcher.search(source + "\n" + flow, graph, request.form.get("venue"), pattern)
        return jsonify(graph=graph, rows=rows)
    except (ValueError, RecursionError) as exc:
        return jsonify(error=str(exc)), 400


@app.post("/suggest/<key>")
def suggest(key):
    original(key)
    nodes = (request.get_json() or {}).get("nodes", [])[:60]
    file = labels/(key+".json")
    rows = json.loads(file.read_bytes()) if file.exists() else []
    options = []
    for node in nodes:
        for i, row in enumerate(rows):
            common = terms(node) & terms(row[4])
            if common:
                options.append((10*(node.lower()==row[4].lower())+len(common), i, node))
    matches = {}
    for _, i, node in sorted(options, reverse=True):
        if i not in matches and node not in matches.values():
            matches[i] = node
    return jsonify(matches)


if __name__ == "__main__":
    from waitress import serve
    print(f"Loaded {len(items)} figures. http://127.0.0.1:8765", flush=True)
    serve(app, host="127.0.0.1", port=8765, max_request_body_size=25*1024*1024)
