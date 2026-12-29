"""Restore the checked, deduplicated local library, or verify an installation."""
from zipfile import ZipFile, BadZipFile
import argparse
import hashlib
import json
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import cv2
import numpy as np
import requests
from PIL import Image

ROOT = Path(__file__).resolve().parent / "library"
IMAGES = ROOT / "images"
INDEX = ROOT / "catalog.json"
SOURCES = {
    "gallery": "qwdwqfwq/topconf-paper-figure-gallery/1b8e1525b7ae54dcff4231241d862c34c7834b44",
    "research": "RuntimeWarning/research-figure-library/a928cdedee8abe1a5ae2ab5a38e988b8cca85366",
}
local = threading.local()


def fingerprint(file):
    """Normalize white margins, then hash low-frequency content and gradients."""
    with Image.open(file) as im:
        im.thumbnail((768, 768))
        rgba = im.convert("RGBA")
        white = Image.new("RGB", rgba.size, "white")
        white.paste(rgba, mask=rgba.getchannel("A"))
        arr = np.asarray(white.convert("L"))
    x, y, w, h = cv2.boundingRect((arr < 225).astype(np.uint8))
    if not w or not h:
        raise ValueError(f"Empty image {file}")
    gray = cv2.resize(arr[y:y+h, x:x+w], (32, 32), interpolation=cv2.INTER_AREA)
    dct = cv2.dct(gray.astype("float32"))[:8, :8]
    small = cv2.resize(gray, (9, 8), interpolation=cv2.INTER_AREA)
    def bits(mask):
        return int.from_bytes(np.packbits(mask).tobytes(), "big")
    return bits(dct > np.median(dct)), bits(small[:, 1:] > small[:, :-1])


def similar(a, b):
    return (a[0] ^ b[0]).bit_count() <= 6 and (a[1] ^ b[1]).bit_count() <= 9


def fetch(item, verify=False):
    target = IMAGES / item["file"]
    expected = item["sha256"]
    if target.exists() and hashlib.sha256(target.read_bytes()).hexdigest() == expected:
        return True
    if verify:
        return False
    if item['source']=='template':
        try:
            with ZipFile(ROOT/'templates'/'previews.zip') as bundle:
                data=bundle.read(item['file'])
            if hashlib.sha256(data).hexdigest()!=expected:return False
            target.write_bytes(data)
            return True
        except (OSError,KeyError,BadZipFile):
            return False
    if not hasattr(local, 'session'):
        local.session = requests.Session()
    url = "https://raw.githubusercontent.com/" + SOURCES[item["source"]] + "/" + item["path"]
    for _ in range(3):
        try:
            r = local.session.get(url, timeout=35)
            r.raise_for_status()
            if hashlib.sha256(r.content).hexdigest() != expected:
                continue
            tmp = target.with_suffix(".part")
            tmp.write_bytes(r.content)
            tmp.replace(target)
            return True
        except requests.RequestException:
            continue
    return False


def restore(verify=False, limit=0, workers=6, templates=False):
    IMAGES.mkdir(parents=True, exist_ok=True)
    rows = json.loads(INDEX.read_bytes())[:limit or None]
    if templates:rows=[r for r in rows if r["source"]=="template"]
    assert len({r["sha256"] for r in rows}) == len(rows)
    with ThreadPoolExecutor(workers) as pool:
        ok = list(pool.map(lambda r: fetch(r, verify), rows))
    failures = [r["id"] for r, success in zip(rows, ok) if not success]
    print(f"{sum(ok)}/{len(rows)} verified", *failures[:12])
    return not failures


def sync(workers=6):
    """Restore new catalog entries and refresh stale indexes on startup."""
    rows = json.loads(INDEX.read_bytes())
    ok = True
    if any(not (IMAGES / r['file']).is_file() for r in rows):
        ok = restore(workers=workers)
    def indexed(name):
        try:
            with np.load(ROOT / name) as index:
                return index['ids'].tolist()
        except (OSError, ValueError, KeyError, BadZipFile):
            return []
    available = [r['id'] for r in rows if (IMAGES / r['file']).is_file()]
    if available and indexed('vision.npz') != available:
        import vision
        vision.build()
    if indexed('semantic.npz') != [r['id'] for r in rows]:
        import semantic
        if (semantic.DIR / 'model_quantized.onnx').is_file():
            semantic.build()
    return ok


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--verify", action="store_true")
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument("--workers", type=int, default=6)
    parser.add_argument("--templates", action="store_true")
    parser.add_argument("--sync", action="store_true", help="Restore missing entries and update search indexes")
    args = parser.parse_args()
    if vars(args).pop('sync'):
        if args.verify or args.templates or args.limit:
            parser.error('--sync cannot be combined with --verify, --templates or --limit')
        raise SystemExit(0 if sync(args.workers) else 1)
    raise SystemExit(0 if restore(**vars(args)) else 1)
