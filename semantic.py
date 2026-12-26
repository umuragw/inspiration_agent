"""Local multilingual text embeddings. Only figure metadata is persisted."""
from functools import lru_cache
import os
import json
import numpy as np
from model_setup import DIR
from library_tools import INDEX, ROOT

os.environ.setdefault("TOKENIZERS_PARALLELISM","false")

@lru_cache(1)
def model():
    import onnxruntime as ort
    from tokenizers import Tokenizer
    tok = Tokenizer.from_file(str(DIR/'tokenizer.json'))
    tok.enable_truncation(max_length=128)
    tok.enable_padding(pad_id=1,pad_token="<pad>")
    opts=ort.SessionOptions()
    opts.intra_op_num_threads=3
    opts.inter_op_num_threads=1
    return tok,ort.InferenceSession(str(DIR/'model_quantized.onnx'),opts,providers=['CPUExecutionProvider'])

def unit(x):
    return x/np.maximum(1e-8,np.linalg.norm(x,axis=-1,keepdims=True))

def embed(strings):
    tok,net=model()
    chunks=[]
    for off in range(0,len(strings),12):
        enc=tok.encode_batch(strings[off:off+12])
        ids=np.array([e.ids for e in enc],dtype=np.int64)
        mask=np.array([e.attention_mask for e in enc],dtype=np.int64)
        y=net.run(None,dict(input_ids=ids,attention_mask=mask,token_type_ids=np.zeros_like(ids)))[0]
        chunks.append(unit((y*mask[:,:,None].astype('float32')).sum(axis=1)))
    return np.vstack(chunks)

def build():
    rows=json.loads(INDEX.read_bytes())
    texts=[r["title"]+" "+" ".join(r["tags"]) for r in rows]
    np.savez(ROOT/'semantic.npz',ids=[r["id"] for r in rows],vectors=embed(texts))
    print('Indexed',len(rows),flush=True)

@lru_cache(1)
def index():
    with np.load(ROOT/'semantic.npz') as z:
        return z['ids'].tolist(),z['vectors']

def compare(parts):
    if not (ROOT/'semantic.npz').exists() or not (DIR/'model_quantized.onnx').exists():
        return {}
    ids,vectors=index()
    scores=vectors@embed(parts).T
    return dict(zip(ids,(scores.max(axis=1)*.62+scores.mean(axis=1)*.38).tolist()))

if __name__=='__main__':
    build()
