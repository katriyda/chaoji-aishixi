"""集中读取运行配置：全部来自环境变量，仓库里不落任何个人数据。

本地调试时把变量写进 `.env`（已被 .gitignore 忽略），CI 里来自 GitHub Secrets。
"""
import json
import os
from pathlib import Path

HOME = Path(os.environ.get('CX_HOME') or Path.home() / '.config' / 'chaoxin')
SESSION = Path(os.environ.get('CX_SESSION') or HOME / 'session.json')
# 可选：把本地 session.json 做成 Secret（base64），CI 里没有密码也能直接续期
SESSION_B64 = os.environ.get('CX_SESSION_B64', '')

# ---- 账号 ----
UNAME = os.environ.get('CX_UNAME', '')
PASSWORD = os.environ.get('CX_PASSWORD', '')
FID = os.environ.get('CX_FID', '')
COUNTRYCODE = os.environ.get('CX_COUNTRYCODE', '')

# ---- 计划 / 用户 ----
PLAN = int(os.environ.get('CX_PLAN', '0') or 0)
PLAN_USER = int(os.environ.get('CX_PLAN_USER', '0') or 0)
PUID = int(os.environ.get('CX_PUID', '0') or 0)
FIDENC = os.environ.get('CX_FIDENC', '')

# ---- 设备指纹（决定请求"像不像同一台手机"）----
UA_WEBVIEW = os.environ.get('CX_UA_WEBVIEW', '')
UA_DALVIK = os.environ.get('CX_UA_DALVIK', '')
HDDINFO = os.environ.get('CX_HDDINFO', '')
COOKIE_ORDER = [x for x in os.environ.get('CX_COOKIE_ORDER', '').split(',') if x]

# ---- App 原生接口签名 ----
INF_ENC_TOKEN = os.environ.get('CX_INF_ENC_TOKEN', '')
INF_ENC_KEY = os.environ.get('CX_INF_ENC_KEY', '')

# ---- 正文库 ----
CONTENT_B64 = os.environ.get('CX_CONTENT_B64', '')      # gzip+base64 明文库（可选，优先）
CONTENT_KEY = os.environ.get('CX_CONTENT_KEY', '')      # 解 content/library.enc.json 的 AES-256 密钥
STATE_KEY = os.environ.get('CX_STATE_KEY', '')          # 登录态缓存密钥（可省略，默认复用 CONTENT_KEY）

# ---- 定位抖动：在考勤点附近随机偏移这么多米（0 = 不偏移）----
LOC_JITTER_M = int(os.environ.get('CX_LOC_JITTER_M', '60') or 0)

# ---- 浏览器 ----
CHROME = os.environ.get('CX_CHROME', '')
NODE = os.environ.get('CX_NODE', 'node')

# 通用兜底 UA：不含具体机型序列号，够用且不指纹到你本人
FALLBACK_UA = ('Mozilla/5.0 (Linux; Android 11; wv) AppleWebKit/537.36 (KHTML, like Gecko) '
               'Version/4.0 Chrome/120.0.0.0 Mobile Safari/537.36')


def require(*names):
    missing = [n for n in names if not globals().get(n)]
    if missing:
        raise SystemExit('缺少必需的环境变量: ' + ', '.join('CX_' + n for n in missing))


def fingerprint():
    """设备指纹：优先 env，其次 session.json（本地调试用）。"""
    d = {}
    try:
        if SESSION.exists():
            d = json.loads(SESSION.read_text())
    except Exception:
        d = {}
    out = {
        'ua_webview': UA_WEBVIEW or d.get('ua_webview') or FALLBACK_UA,
        'ua_dalvik': UA_DALVIK or d.get('ua_dalvik') or '',
        'cookie_order': COOKIE_ORDER or d.get('cookie_order') or [],
        'hddInfo': HDDINFO or d.get('hddInfo') or '',
        'puid': PUID or d.get('puid') or 0,
        'fid': FID or d.get('fid') or '',
    }
    return out
