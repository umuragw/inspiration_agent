"""Fetch the pinned multilingual sentence encoder, never send user data."""
import hashlib
from pathlib import Path
import requests

DIR = Path(__file__).resolve().parent/'models'
REV = 'Xenova/paraphrase-multilingual-MiniLM-L12-v2/resolve/2c4055b12046f11709e9df2c122e59ffbdc2f900/'
FILES = {'tokenizer.json':'b60b6b43406a48bf3638526314f3d232d97058bc93472ff2de930d43686fa441',
         'onnx/model_quantized.onnx':'66fc00f5f29afcaff34092e1bdd20008ca3918265a82fb9695a551e510cc4ebc'}

def download():
    DIR.mkdir(exist_ok=True)
    for name, digest in FILES.items():
        dst = DIR/Path(name).name
        if dst.exists() and hashlib.sha256(dst.read_bytes()).hexdigest() == digest:
            continue
        tmp = dst.with_suffix('.part')
        for host in ['hf-mirror.com','huggingface.co']:
            try:
                with requests.get('https://'+host+'/'+REV+name,timeout=(9,45),stream=True) as r:
                    r.raise_for_status()
                    with tmp.open('wb') as out:
                        for chunk in r.iter_content(1024*256):
                            out.write(chunk)
                if hashlib.sha256(tmp.read_bytes()).hexdigest() == digest:
                    tmp.replace(dst)
                    print('Verified',dst.name,flush=True)
                    break
            except requests.RequestException as exc:
                print(host,type(exc).__name__,flush=True)
        else:
            raise RuntimeError('Could not restore '+name)

if __name__ == '__main__':
    download()
