"""Browser-scoped API credential. Windows DPAPI protects the cookie across restarts."""
import ctypes as ct
import base64
import json
import os
import secrets
import time
from collections import OrderedDict
from threading import Lock
from flask import request

TTL=24*60*60
COOKIE='ia_access'
_memory=OrderedDict()
_lock=Lock()


class Blob(ct.Structure):
    _fields_=[('length',ct.c_uint32),('data',ct.c_void_p)]


def protect(data,decode=False):
    raw=ct.create_string_buffer(data)
    source=Blob(len(data),ct.addressof(raw))
    output=Blob()
    crypto=ct.windll.crypt32
    fn=crypto.CryptUnprotectData if decode else crypto.CryptProtectData
    if not fn(ct.byref(source),None,None,None,None,1,ct.byref(output)):
        raise ValueError('本机密钥保护不可用。')
    try:
        return ct.string_at(output.data,output.length)
    finally:
        ct.windll.kernel32.LocalFree(ct.c_void_p(output.data))


def clear(response):
    with _lock:
        _memory.pop(request.cookies.get(COOKIE),None)
    response.delete_cookie(COOKIE,httponly=True,samesite='Strict')
    return response


def save(response,key,endpoint):
    expires=int(time.time())+TTL
    data=dict(app='inspiration_agent',host=request.host,endpoint=endpoint,key=key,expires=expires)
    if os.name=='nt':
        token=base64.urlsafe_b64encode(protect(json.dumps(data).encode())).decode()
    else:
        token=secrets.token_urlsafe(32)
        with _lock:
            _memory.pop(request.cookies.get(COOKIE),None)
            _memory[token]=data
            while len(_memory)>32:
                _memory.popitem(last=False)
    response.set_cookie(COOKIE,token,httponly=True,secure=request.is_secure,samesite='Strict',max_age=TTL)
    return expires


def read(endpoint):
    token=request.cookies.get(COOKIE,'')
    if not token:
        return None
    try:
        if os.name=='nt':
            data=json.loads(protect(base64.b64decode(token,altchars=b'-_',validate=True),True))
        else:
            with _lock:
                data=_memory.get(token)
                if data and data['expires']<=time.time():
                    _memory.pop(token,None)
        if (isinstance(data,dict) and data.get('app')=='inspiration_agent' and data['host']==request.host
                and data['endpoint']==endpoint and time.time()<data['expires']):
            return data
    except (ValueError,KeyError,TypeError):
        return None
