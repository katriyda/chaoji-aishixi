"""日志脱敏：公开仓库的 Actions 日志谁都能看，打印到 stdout 前先过一遍。

邮件里给完整细节（只发到你自己的邮箱），日志里只留能看懂状态的骨架：

- 链接只留协议+域名+路径，查询串（表单签名、fidEnc 这类）整段去掉
- 时间只留日期，"2026-12-03 17:30:35" → "2026-12-03"（打卡到几点不算给别人看）
- 账号 / 计划 / 用户 / 姓名这类字段一律打码
- 自由文本里的长 hex、长 token（cookie、签名、密文）也打码
"""
import json
import re

MASK = '***'

_URL = re.compile(r'https?://[^\s"\'<>]+')
_HEX = re.compile(r'\b[0-9a-fA-F]{16,}\b')
_TOKEN = re.compile(r'[A-Za-z0-9+/_=-]{32,}')

# 'session' 的值在这里只是 alive/cached 这种状态词，保留才有诊断价值，单独判断
SAFE_VALUES = {'alive', 'dead', 'cached', 'refresh', 'password'}

SECRET_KEYS = {
    'password', 'pwd', 'pass', 'token', 'cookie', 'cookies', 'secret', 'key',
    'uname', 'username', 'user', 'name', 'realname', 'puid', 'plan', 'planuser', 'pcid',
    'fid', 'fidenc', 'pageenc', 'cxid', 'recruitid', 'pcmajorid', 'address', 'workaddress',
    'location', 'geolocation', 'newspaperid', 'id',
}
TIME_KEYS = {'time', 'sclockintime', 'started_at', 'finished_at', 'checked_at'}


def _url(m):
    u = m.group(0).rstrip('.,;)]')
    return (u.split('?')[0] + '?…') if '?' in u else u


def _token(m):
    s = m.group(0)
    # 只有数字或只有字母的长串（英文单词、路径片段）别误伤，混着来的才当令牌
    return MASK if any(c.isdigit() for c in s) and any(c.isalpha() for c in s) else s


def text(s):
    """自由文本脱敏：用在异常信息、日志行上。"""
    s = _URL.sub(_url, str(s))
    s = _HEX.sub(MASK, s)
    return _TOKEN.sub(_token, s)


def _date(v):
    v = str(v)
    return v[:10] if len(v) >= 10 and v[:4].isdigit() and v[4] == '-' else MASK


def value(v):
    """按 key 递归脱敏字典/列表；用于要打印的 JSON。"""
    if isinstance(v, dict):
        out = {}
        for k, x in v.items():
            lk = str(k).lower()
            if lk == 'session' and str(x).lower() in SAFE_VALUES:
                out[k] = x
            elif lk in SECRET_KEYS:
                out[k] = MASK
            elif lk in TIME_KEYS:
                out[k] = _date(x)
            else:
                out[k] = value(x)
        return out
    if isinstance(v, list):
        return [value(x) for x in v]
    if isinstance(v, str):
        return text(v)
    return v


def dumps(obj, **kw):
    kw.setdefault('ensure_ascii', False)
    kw.setdefault('indent', 1)
    return json.dumps(value(obj), **kw)
