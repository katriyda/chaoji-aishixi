#!/usr/bin/env python3
"""把本机 session.json 打成 base64，存进 GitHub Secret `CX_SESSION_B64`。

这样 CI 第一次跑就能带着现成的登录态，不必用密码登录。
（会话过期后仍会走密码登录兜底。）
"""
import base64
import os
import sys
from pathlib import Path

p = Path(sys.argv[1] if len(sys.argv) > 1 else Path.home() / '.config' / 'chaoxin' / 'session.json')
if not p.exists():
    raise SystemExit(f'找不到 {p}')
print(base64.b64encode(p.read_bytes()).decode())
print(f'# {p} -> {p.stat().st_size} 字节，存进 Secret: CX_SESSION_B64', file=sys.stderr)
