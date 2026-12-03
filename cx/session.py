"""会话层：CookieJar / 存活检测 / 静默续期 / 账密登录。

所有配置来自 cx.config（环境变量），不读写仓库内文件；本地调试可落 session.json。
"""
import base64
import gzip
from http import client as http_client
import json
import os
import time
import urllib.parse

from . import config, logsafe

# com.chaoxing.mobile.secrets.Keys.KEY_26 —— 账密加密用的 AES 密钥
KEY_26 = 'z4ok6lu^oWp4_AES'

_POOL = {}


def session_dict():
    return config.fingerprint()


def ua_for(profile):
    d = session_dict()
    if profile == 'webview':
        return d.get('ua_webview') or d.get('ua_dalvik') or config.FALLBACK_UA
    return d.get('ua_dalvik') or d.get('ua_webview') or config.FALLBACK_UA


class Jar:
    def __init__(self, shared=None, hosts=None):
        self.shared = dict(shared or {})
        self.hosts = {k: dict(v) for k, v in (hosts or {}).items()}

    @classmethod
    def load(cls):
        p = config.SESSION
        if not p.exists() and config.SESSION_B64:
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(base64.b64decode(config.SESSION_B64))
            os.chmod(p, 0o600)
        if not p.exists():
            return cls()
        try:
            d = json.loads(p.read_text())
        except Exception:
            return cls()
        return cls(d.get('shared'), d.get('hosts'))

    def save(self, **extra):
        p = config.SESSION
        d = {}
        if p.exists():
            try:
                d = json.loads(p.read_text())
            except Exception:
                d = {}
        d.update({'shared': self.shared, 'hosts': self.hosts, 'updated': int(time.time())})
        d.update(extra)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(d, ensure_ascii=False))
        os.chmod(p, 0o600)

    def absorb(self, host, set_cookies):
        for raw in set_cookies or []:
            first, *attrs = raw.split(';')
            if '=' not in first:
                continue
            name, _, value = first.partition('=')
            name, value = name.strip(), value.strip()
            domain = ''
            for a in attrs:
                k, _, v = a.strip().partition('=')
                if k.lower() == 'domain':
                    domain = v.strip().lstrip('.')
            if any(a.strip().lower().startswith(('max-age=0', 'expires=thu, 01-jan-1970')) for a in attrs):
                self.shared.pop(name, None)
                self.hosts.get(host, {}).pop(name, None)
                continue
            if domain == 'chaoxing.com' or domain.endswith('.chaoxing.com'):
                self.shared[name] = value
            else:
                self.hosts.setdefault(host, {})[name] = value


def cookie_header(jar, host):
    merged = dict(jar.shared)
    merged.update(jar.hosts.get(host, {}))
    order = session_dict().get('cookie_order') or []
    items = [f'{k}={merged[k]}' for k in order if k in merged]
    items += [f'{k}={v}' for k, v in merged.items() if k not in order]
    return '; '.join(items)


def _headers(profile, kind, method, host, jar, body, referer):
    h = []
    if profile == 'webview':
        if kind == 'nav':
            h += [('Host', host), ('Upgrade-Insecure-Requests', '1'),
                  ('User-Agent', ua_for('webview')),
                  ('Accept', 'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8'),
                  ('accept-language', 'zh_CN'),
                  ('X-Requested-With', 'com.chaoxing.mobile'),
                  ('Accept-Encoding', 'gzip, deflate')]
        else:
            h += [('Host', host), ('Connection', 'keep-alive'),
                  ('User-Agent', ua_for('webview')),
                  ('Accept', 'application/json, text/plain, */*'),
                  ('X-Requested-With', 'XMLHttpRequest')]
            if referer:
                h.append(('Referer', referer))
            h += [('Accept-Encoding', 'gzip, deflate'),
                  ('Accept-Language', 'zh-CN,zh;q=0.9,en-US;q=0.8,en;q=0.7')]
    else:
        h = [('User-Agent', ua_for('dalvik')), ('Accept-Language', 'zh_CN'),
             ('Host', host), ('Connection', 'Keep-Alive'), ('Accept-Encoding', 'gzip')]
        if referer:
            h.append(('Referer', referer))
    if body is not None:
        h += [('Content-Type', 'application/x-www-form-urlencoded'),
              ('Content-Length', str(len(body)))]
    ck = cookie_header(jar, host)
    if ck:
        h.append(('Cookie', ck))
    return h


def http(url, jar, method='GET', data=None, no_redirect=False, maxlen=4000,
         profile='webview', kind='xhr', referer=None, _depth=0):
    if _depth > 5:
        raise RuntimeError('too many redirects')
    u = urllib.parse.urlsplit(url)
    body = None
    if data is not None:
        body = data if isinstance(data, bytes) else urllib.parse.urlencode(data).encode()
    port = u.port or (443 if u.scheme == 'https' else 80)
    key = (u.scheme, u.hostname, port)
    path = (u.path or '/') + (('?' + u.query) if u.query else '')

    def exchange():
        conn = _POOL.get(key)
        if conn is None:
            conn = (http_client.HTTPSConnection(u.hostname, port, timeout=25) if u.scheme == 'https'
                    else http_client.HTTPConnection(u.hostname, port, timeout=25))
            _POOL[key] = conn
        conn.putrequest(method, path, skip_host=True, skip_accept_encoding=True)
        for k, v in _headers(profile, kind, method, u.netloc, jar, body, referer):
            conn.putheader(k, v)
        conn.endheaders(body)
        r = conn.getresponse()
        return r, r.read()

    # 连接被对端掐断（RemoteDisconnected 等）在 CI 上偶发，重连重试几次
    for attempt in range(3):
        try:
            r, raw = exchange()
            break
        except OSError as e:
            _POOL.pop(key, None)
            if attempt == 2:
                raise
            time.sleep(1.5 * (attempt + 1))
    if r.getheader('Content-Encoding', '').lower() == 'gzip':
        try:
            raw = gzip.decompress(raw)
        except Exception:
            pass
    jar.absorb(u.netloc, (r.headers.get_all('Set-Cookie') or []))
    status, info = r.status, dict(r.getheaders())
    if status >= 400:
        conn.close()
        _POOL.pop(key, None)
    if not no_redirect and status in (301, 302, 303, 307, 308) and info.get('Location'):
        loc = urllib.parse.urljoin(url, info['Location'])
        m2 = method if status in (307, 308) else 'GET'
        return http(loc, jar, m2, None if m2 == 'GET' else data, no_redirect, maxlen,
                    profile, kind, referer, _depth + 1)
    return status, info, (raw if maxlen is None else raw[:maxlen])


def alive(jar):
    s, _, _ = http(f'http://sx.chaoxing.com/internship/clockin-user/get/stu/{config.PLAN}/date?date='
                   + time.strftime('%Y-%m-%d'), jar, no_redirect=True, profile='webview',
                   referer=f'http://sx.chaoxing.com/internship/clockin-user/app/stu-clockin/{config.PLAN}')
    return s == 200


def silent_refresh(jar):
    fp = session_dict()
    hdd, puid = fp.get('hddInfo'), fp.get('puid')
    if not (hdd and puid):
        raise SystemExit('缺少 hddInfo/puid：设置 CX_HDDINFO / CX_PUID')
    q = urllib.parse.urlencode({'puid': puid, 'hddInfo': hdd, 'len': str(len(hdd))})
    s, _, b = http('https://sso.chaoxing.com/apis/login/userLogin.do?' + q, jar, 'POST',
                   {'data': hdd}, profile='dalvik')
    try:
        r = json.loads(b)
    except Exception:
        r = {'raw': b[:200].decode('utf-8', 'replace')}
    return s, r.get('cookieStatus'), 'msg' in r


def aes_logininfo(uname, code):
    from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
    plain = json.dumps({'uname': uname, 'code': code}, separators=(',', ':')).encode()
    pad = 16 - len(plain) % 16
    plain += bytes([pad]) * pad
    enc = Cipher(algorithms.AES(KEY_26.encode()), modes.ECB()).encryptor()
    return base64.b64encode(enc.update(plain) + enc.finalize()).decode()


def password_login(jar, uname, password, fid, countrycode=''):
    s, _, b = http('https://passport2-api.chaoxing.com/v11/loginregister', jar, 'POST', {
        'logininfo': aes_logininfo(uname, password),
        'cfid': fid, 'countrycode': countrycode,
        'loginType': '1', 'roleSelect': 'true', 'entype': '1',
    })
    try:
        r = json.loads(b)
    except Exception:
        return {'stage': 'loginregister', 'http': s, 'raw': b[:300].decode('utf-8', 'replace')}
    url = r.get('url') or r.get('webUrl')
    if not url:
        return {'stage': 'loginregister', 'http': s, 'resp': r}
    hdd = session_dict().get('hddInfo') or ''
    s2, _, b2 = http(url, jar, 'POST', {'data': hdd})
    try:
        r2 = json.loads(b2)
    except Exception:
        r2 = {'raw': b2[:300].decode('utf-8', 'replace')}
    return {'stage': 'login', 'http': s2, 'resp': r2}


def ensure_session(jar, allow_password=True):
    """返回 alive / refresh / password；失败抛 SystemExit（CI 里就是红）。"""
    if alive(jar):
        return 'alive'
    try:
        silent_refresh(jar)
    except Exception:
        pass
    if alive(jar):
        return 'refresh'
    if not allow_password:
        raise SystemExit('会话失效且禁用账密登录')
    config.require('UNAME', 'PASSWORD', 'FID')
    out = password_login(jar, config.UNAME, config.PASSWORD, config.FID, config.COUNTRYCODE)
    if not alive(jar):
        raise SystemExit(f'账密登录失败：{logsafe.text(str(out))[:300]}')
    jar.save()
    return 'password'
