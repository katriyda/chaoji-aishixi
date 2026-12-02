"""正文库：从加密包加载，仓库里只有密文。

三种来源，优先级从高到低：
1. `CX_CONTENT_B64`  —— gzip+base64 的明文 JSON（不想在仓库里放任何密文时用）；
2. `content/library.enc.json` —— AES-256-GCM 密文，密钥在 `CX_CONTENT_KEY`（base64 32 字节）；
3. `content/templates.json` —— 仓库自带的通用模板（无任何个人经历），保证开箱能跑。

明文结构：
    {"days": {"YYYY-MM-DD": {"experience": "...", "report": "..."}},
     "extra": {"week": {"2": {"experience": "...", "report": "..."}},
               "month": {"2": {...}},
               "summary": {"content": "..."}}}
"""
import base64
import gzip
import json
from pathlib import Path

from . import config

ROOT = Path(__file__).resolve().parent.parent
ENC_PATH = ROOT / 'content' / 'library.enc.json'
TPL_PATH = ROOT / 'content' / 'templates.json'

_cache = {}


def _from_env():
    raw = config.CONTENT_B64.strip()
    if not raw:
        return None
    return json.loads(gzip.decompress(base64.b64decode(raw)).decode('utf-8'))


def _from_enc():
    if not ENC_PATH.exists():
        return None
    if not config.CONTENT_KEY:
        raise SystemExit('仓库里有加密正文库，但没有设置 CX_CONTENT_KEY')
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    blob = json.loads(ENC_PATH.read_text())
    key = base64.b64decode(config.CONTENT_KEY)
    pt = AESGCM(key).decrypt(base64.b64decode(blob['nonce']), base64.b64decode(blob['ct']), None)
    return json.loads(gzip.decompress(pt).decode('utf-8'))


def _from_templates():
    if not TPL_PATH.exists():
        return {}
    return json.loads(TPL_PATH.read_text())


def library():
    if 'lib' not in _cache:
        _cache['lib'] = _from_env() or _from_enc() or _from_templates()
    return _cache['lib']


def day(day_str):
    """某天的 (收获与感受, 主要工作)。"""
    hit = (library().get('days') or {}).get(day_str) or {}
    if hit.get('experience') and hit.get('report'):
        return [hit['experience'], hit['report']]
    tpl = library().get('days') or {}
    fallback = tpl.get('default') or {}
    return [fallback.get('experience', ''), fallback.get('report', '')]


def period(kind, number):
    """周报/月报正文：按第几周/第几月取。"""
    extra = library().get('extra') or {}
    hit = (extra.get(kind) or {}).get(str(number)) or {}
    if hit.get('experience') and hit.get('report'):
        return [hit['experience'], hit['report']]
    d = (extra.get(kind) or {}).get('default') or {}
    return [d.get('experience', ''), d.get('report', '')]


def summary():
    extra = library().get('extra') or {}
    content = (extra.get('summary') or {}).get('content')
    if content:
        return [content]
    return [(library().get('summary') or {}).get('default', '')]


def texts(kind, seed):
    if kind == 'day':
        return day(seed)
    if kind == 'summary':
        return summary()
    return period(kind, seed)
