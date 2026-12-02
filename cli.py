"""命令行入口。

  python cli.py status
  python cli.py clockin  [--commit] [--jitter-max 1500]
  python cli.py reports  [--commit] [--kind auto|day|week|month|summary] [--jitter-max 1800]
  python cli.py selfcheck

未加 --commit 时只读/干跑：签到只读状态，报告只做到"填表并拦截提交"，不打扰服务端。
"""
import argparse
import json
import random
import sys
import time

from cx import clockin, config, content, reports, state
from cx.session import Jar, alive, ensure_session


def _today():
    return time.strftime('%Y-%m-%d')


def jitter(max_seconds):
    """在 0~max_seconds 内随机等一会儿，把整点触发的规律打散。"""
    if max_seconds and max_seconds > 0:
        wait = random.randint(0, int(max_seconds))
        print(f'jitter: 等待 {wait}s 后开始')
        time.sleep(wait)


def cmd_status(jar):
    day = _today()
    clock = clockin.clockin_state(jar, day)
    return {
        'date': day,
        'session': 'alive' if alive(jar) else 'dead',
        'clockin': {'status': clock.get('sclockinStatus'), 'time': clock.get('sclockinTime')},
        'reports': {k: reports.report_state(jar, k, day) for k in ('day', 'week', 'month', 'summary')},
        'due_today': reports.due_kinds(jar, day),
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('cmd', choices=['status', 'clockin', 'reports', 'selfcheck'])
    ap.add_argument('--commit', action='store_true')
    ap.add_argument('--kind', default='auto', choices=['auto', 'day', 'week', 'month', 'summary'])
    ap.add_argument('--date', default=None)
    ap.add_argument('--jitter-max', type=int, default=0)
    args = ap.parse_args()

    day = args.date or _today()
    state.load()                      # 有加密的登录态缓存就先恢复，省一次密码登录
    jar = Jar.load()
    how = ensure_session(jar)

    if args.cmd == 'selfcheck':
        lib = content.library()
        print(json.dumps({
            'session': how,
            'plan': config.PLAN, 'puid': config.PUID, 'planUser': config.PLAN_USER,
            'content_days': len(lib.get('days') or {}),
            'content_extra': {k: len(v or {}) for k, v in (lib.get('extra') or {}).items()},
            'alive': alive(jar),
        }, ensure_ascii=False, indent=1))
        return 0

    if args.cmd == 'status':
        print(json.dumps(cmd_status(jar), ensure_ascii=False, indent=1))
        state.save()
        return 0

    if args.cmd == 'clockin':
        jitter(args.jitter_max)
        res = clockin.run(jar, day, commit=args.commit)
        state.save()
        print(json.dumps(res, ensure_ascii=False))
        return 0 if res['status'] in ('done', 'already', 'dry') else 1

    jitter(args.jitter_max)
    kinds = reports.due_kinds(jar, day) if args.kind == 'auto' else [args.kind]
    if not kinds:
        print('今天没有要交的报告')
        return 0
    print('今天要交：' + ', '.join(reports.NAMES[k] for k in kinds))
    results = reports.run(jar, day, kinds, commit=args.commit)
    state.save()
    for r in results:
        print(('✅ ' if r['ok'] else '❌ ') + r['msg'])
    return 0 if all(r['ok'] for r in results) else 1


if __name__ == '__main__':
    sys.exit(main())
