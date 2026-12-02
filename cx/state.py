"""登录态持久化：把 session.json 加密后存成 .state/session.enc，跨运行复用。

为什么需要：空 Cookie 直接打 `userLogin.do`（只带 puid + 设备指纹）服务端返回
`cookieStatus: lost`，设备指纹本身不是凭据。所以 CI 想"不重新登录"，就必须把
上一次的 Cookie 带过来；这里用 AES-256-GCM 加密后放 Actions cache，
密钥仍然只在 Secret 里（CX_STATE_KEY，未设置则复用 CX_CONTENT_KEY）。
"""
import base64
import json
import os
from pathlib import Path

from . import config

KEY_CTX = b'cx-state-v1'


def _key():
    raw = config.STATE_KEY or config.CONTENT_KEY
    if not raw:
        return None
    return base64.b64decode(raw)


def path():
    return Path(os.environ.get('CX_STATE_FILE') or Path(__file__).resolve().parent.parent / '.state' / 'session.enc')


def load():
    """把加密状态写回 session.json；返回 True/False。"""
    p, sp = path(), config.SESSION
    if sp.exists() or not p.exists():
        return False
    key = _key()
    if key is None:
        return False
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    blob = json.loads(p.read_text())
    pt = AESGCM(key).decrypt(base64.b64decode(blob['nonce']), base64.b64decode(blob['ct']), KEY_CTX)
    sp.parent.mkdir(parents=True, exist_ok=True)
    sp.write_bytes(pt)
    os.chmod(sp, 0o600)
    return True


def save():
    """把 session.json 加密存盘，供下次运行恢复。"""
    key = _key()
    if key is None or not config.SESSION.exists():
        return False
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    nonce = os.urandom(12)
    ct = AESGCM(key).encrypt(nonce, config.SESSION.read_bytes(), KEY_CTX)
    p = path()
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps({'v': 1, 'nonce': base64.b64encode(nonce).decode(),
                             'ct': base64.b64encode(ct).decode()}))
    return True
