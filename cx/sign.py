"""学习通 App 原生接口签名：inf_enc = md5(原参数 & _c_0_ & token & _time & DESKey)。

token / key 来自脱壳得到的 App 常量，通过环境变量注入（CX_INF_ENC_TOKEN / CX_INF_ENC_KEY），
仓库里不保存。
"""
import hashlib
import time
import urllib.parse
import uuid

from . import config


class NoSecrets(RuntimeError):
    pass


def _secrets():
    if not (config.INF_ENC_TOKEN and config.INF_ENC_KEY):
        raise NoSecrets('缺少 CX_INF_ENC_TOKEN / CX_INF_ENC_KEY')
    return config.INF_ENC_TOKEN, config.INF_ENC_KEY


def _q(v):
    return urllib.parse.quote(str(v), safe='').replace('+', '%20')


def compute(params, token=None, key=None, c0=None, now_ms=None):
    tok, k = _secrets() if token is None or key is None else (token, key)
    c0 = c0 or str(uuid.uuid4()).replace('-', '')
    now = now_ms if now_ms is not None else int(time.time() * 1000)
    m = dict(params)
    m.setdefault('_c_0_', c0)
    m['token'] = tok
    m['_time'] = str(now)
    s = '&'.join(f'{a}={_q(b)}' for a, b in m.items()) + f'&DESKey={k}'
    return [('_c_0_', c0), ('token', tok), ('_time', str(now)),
            ('inf_enc', hashlib.md5(s.encode()).hexdigest())]


def append_signature(params):
    return compute(params)
