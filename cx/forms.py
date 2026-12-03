"""把「填表 + 提交」交给真实 Chromium 跑：字段加密、UA、指纹都由页面自己完成。

Python 侧只负责把会话 cookie 和正文递进去，然后读回结果。
"""
import json
import os
import subprocess
from pathlib import Path

from . import config, logsafe

ASSET = Path(__file__).resolve().parent.parent / 'assets' / 'browser_fill.mjs'


def cookies_from(jar):
    out = []
    for name, value in jar.shared.items():
        out.append({'name': name, 'value': value, 'domain': '.chaoxing.com'})
    for host, kv in jar.hosts.items():
        for name, value in kv.items():
            out.append({'name': name, 'value': value, 'domain': host})
    return out


def fill(url, texts, jar, mode='dry', timeout=300):
    job = json.dumps({
        'url': url,
        'texts': texts,
        'mode': mode,
        'cookies': cookies_from(jar),
        'ua': config.fingerprint().get('ua_webview', ''),
    }, ensure_ascii=False)
    proc = subprocess.run(
        [config.NODE, str(ASSET)],
        input=job, capture_output=True, text=True, timeout=timeout,
        env={**os.environ, 'CX_CHROME': config.CHROME or os.environ.get('CX_CHROME', '')},
    )
    for line in reversed((proc.stdout or '').strip().splitlines()):
        try:
            return json.loads(line)
        except Exception:
            continue
    raise RuntimeError(logsafe.text(f'浏览器助手没有返回 JSON：{proc.stdout[-400:]}\n{proc.stderr[-600:]}'))
