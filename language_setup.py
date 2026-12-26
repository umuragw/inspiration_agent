"""Optional local Qwen and Vulkan build of llama.cpp for Windows x64."""
import hashlib
from pathlib import Path
from zipfile import ZipFile
import requests
from concurrent.futures import ThreadPoolExecutor

ROOT = Path(__file__).resolve().parent/'models'
MODEL = 'Qwen3-1.7B-Q4_K_M.gguf'
FILES = {
    MODEL: ('https://modelscope.cn/models/unsloth/Qwen3-1.7B-GGUF/resolve/master/'+MODEL,
            'b139949c5bd74937ad8ed8c8cf3d9ffb1e99c866c823204dc42c0d91fa181897'),
    'llama.zip': ('https://api.github.com/repos/ggml-org/llama.cpp/releases/assets/943917208',
                  '5d23e70dfc05201518b05ec7d5b3f475c8a068febf9faf86e79d6d717597f5af')
}

def fetch(name):
    url, digest = FILES[name]
    dst = ROOT/name
    tmp = dst.with_suffix('.partial')
    if not dst.exists():
        with requests.get(url, timeout=(12,90), headers={'Accept':'application/octet-stream'}, stream=True) as resp:
            resp.raise_for_status()
            print(name,resp.headers.get('Content-Length'),flush=True)
            with tmp.open('wb') as f:
                for chunk in resp.iter_content(512*1024):
                    f.write(chunk)
    with (dst if dst.exists() else tmp).open('rb') as f:
        if hashlib.file_digest(f,'sha256').hexdigest() != digest:
            raise ValueError('Unexpected digest for '+name)
    if not dst.exists():
        tmp.replace(dst)
    if name.endswith('zip'):
        with ZipFile(dst) as archive:
            for key in archive.namelist():
                if key.endswith('.dll') or key.endswith('llama-server.exe'):
                    (ROOT/Path(key).name).write_bytes(archive.read(key))
    print('verified',name,flush=True)

if __name__ == '__main__':
    ROOT.mkdir(exist_ok=True)
    with ThreadPoolExecutor(2) as pool:
        list(pool.map(fetch,FILES))
