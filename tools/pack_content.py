#!/usr/bin/env python3
"""把本地正文库加密成 content/library.enc.json（仓库里只放密文）。

  export CX_CONTENT_KEY=$(python tools/pack_content.py --days ../tools/cx_reports.json \
      --extra ../tools/cx_reports_extra.json)     # 不设就随机生成并打印

输出：
  content/library.enc.json   AES-256-GCM 密文（可安全提交）
  stdout                     密钥（base64），存进 GitHub Secret CX_CONTENT_KEY

想把正文完全不放仓库，用 --b64 打印 gzip+base64 明文，存进 CX_CONTENT_B64。
"""
import argparse
import base64
import gzip
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--days', required=True, help='日报库 JSON（{"dates": {...}}）')
    ap.add_argument('--extra', help='周报/月报/总结库 JSON（{"week":..,"month":..,"summary":..}）')
    ap.add_argument('--out', default=str(ROOT / 'content' / 'library.enc.json'))
    ap.add_argument('--b64', action='store_true', help='改为输出 gzip+base64 明文（给 CX_CONTENT_B64）')
    args = ap.parse_args()

    days = json.loads(Path(args.days).read_text())
    lib = {'days': days.get('dates') or days.get('days') or {}}
    if args.extra:
        lib['extra'] = json.loads(Path(args.extra).read_text())

    plain = json.dumps(lib, ensure_ascii=False, separators=(',', ':')).encode()
    packed = gzip.compress(plain, 9)

    if args.b64:
        print(base64.b64encode(packed).decode())
        print(f'# {len(lib["days"])} 天日报，{len(packed)} 字节（gzip）', file=sys.stderr)
        return 0

    key_b64 = os.environ.get('CX_CONTENT_KEY')
    if key_b64:
        key = base64.b64decode(key_b64)
        if len(key) != 32:
            raise SystemExit('CX_CONTENT_KEY 必须是 32 字节的 base64')
    else:
        key = os.urandom(32)
        key_b64 = base64.b64encode(key).decode()

    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    nonce = os.urandom(12)
    ct = AESGCM(key).encrypt(nonce, packed, None)

    blob = {'v': 1, 'alg': 'aes-256-gcm+gzip', 'nonce': base64.b64encode(nonce).decode(),
            'ct': base64.b64encode(ct).decode()}
    Path(args.out).write_text(json.dumps(blob))
    print(key_b64)
    print(f'# 已写入 {args.out}：{len(lib["days"])} 天日报，密文 {len(ct)} 字节', file=sys.stderr)
    print('# 把上面这行密钥存进 GitHub Secret: CX_CONTENT_KEY', file=sys.stderr)


if __name__ == '__main__':
    sys.exit(main())
