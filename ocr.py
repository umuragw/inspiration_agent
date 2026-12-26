from pathlib import Path
from functools import lru_cache
import json
import threading
import cv2
from rapidocr_onnxruntime import RapidOCR

cv2.setNumThreads(1)
lock = threading.Lock()

@lru_cache(maxsize=1)
def engine():
    return RapidOCR(intra_op_num_threads=1, inter_op_num_threads=1,
                    det_limit_type="max", det_limit_side_len=1280)

def recognize(file):
    with lock:
        rows, _ = engine()(str(file), use_cls=False)
    labels = []
    for corners, text, score in rows or []:
        if score < .64 or not text.strip():
            continue
        x, y = zip(*corners)
        labels.append([round(min(x)), round(min(y)), round(max(x)), round(max(y)), text.strip()])
    return labels

def cache_labels(file, folder):
    target = folder / (file.stem + '.json')
    if not target.exists():
        folder.mkdir(exist_ok=True, parents=True)
        labels = recognize(file)
        temp = target.with_suffix(".tmp")
        temp.write_text(json.dumps(labels, ensure_ascii=False), encoding='utf8')
        temp.replace(target)
    return json.loads(target.read_bytes())


if __name__ == "__main__":
    from library_tools import IMAGES, ROOT
    files = sorted(IMAGES.glob("*"))
    for number, file in enumerate(files, 1):
        if file.suffix.lower() in {".png", ".jpg"}:
            cache_labels(file, ROOT / "labels")
        if number % 25 == 0:
            print(f"{number}/{len(files)}", flush=True)
