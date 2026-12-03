"""命令行入口。

  python cli.py status
  python cli.py clockin  [--commit] [--jitter-max 1500]
  python cli.py reports  [--commit] [--kind auto|day|week|month|summary] [--jitter-max 1800]
  python cli.py selfcheck

未加 --commit 时只读/干跑：签到只读状态，报告只做到"填表并拦截提交"，不打扰服务端。
"""
import argparse
import json
import os
import random
import sys
import time
import traceback
from pathlib import Path

from cx import clockin, config, content, notify, reports, state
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


def _now():
    return time.strftime('%Y-%m-%dT%H:%M:%S%z')


def write_report(rep):
    """落一份运行报告：工作流收尾的 tools/notify_run.py 读它来发邮件。"""
    path = notify.report_path()
    try:
        Path(path).write_text(json.dumps(rep, ensure_ascii=False, indent=1))
        print(f'运行报告：{path}')
    except Exception as e:                     # 写不了也别把主流程搞挂
        print(f'运行报告写入失败：{e}')


def _clockin_today(jar, day):
    try:
        st = clockin.clockin_state(jar, day)
        return {'status': st.get('sclockinStatus'), 'time': st.get('sclockinTime')}
    except Exception:
        return {}


def _run(jar, args, day, rep):
    if args.cmd == 'selfcheck':
        lib = content.library()
        print(json.dumps({
            'session': rep['session'],
            'plan': config.PLAN, 'puid': config.PUID, 'planUser': config.PLAN_USER,
            'content_days': len(lib.get('days') or {}),
            'content_extra': {k: len(v or {}) for k, v in (lib.get('extra') or {}).items()},
            'alive': alive(jar),
        }, ensure_ascii=False, indent=1))
        rep['ok'] = True
        return 0

    if args.cmd == 'status':
        st = cmd_status(jar)
        print(json.dumps(st, ensure_ascii=False, indent=1))
        rep.update(ok=True, clockin_today=st['clockin'])
        state.save()
        return 0

    if args.cmd == 'clockin':
        jitter(args.jitter_max)
        res = clockin.run(jar, day, commit=args.commit)
        state.save()
        print(json.dumps(res, ensure_ascii=False))
        rep.update(clockin=res, ok=res['status'] in ('done', 'already', 'dry'))
        return 0 if rep['ok'] else 1

    jitter(args.jitter_max)
    kinds = reports.due_kinds(jar, day) if args.kind == 'auto' else [args.kind]
    if not kinds:
        print('今天没有要交的报告')
        rep.update(ok=True, notes=['今天没有要交的报告'], clockin_today=_clockin_today(jar, day))
        state.save()
        return 0
    print('今天要交：' + ', '.join(reports.NAMES[k] for k in kinds))
    results = reports.run(jar, day, kinds, commit=args.commit)
    state.save()
    for r in results:
        print(('✅ ' if r['ok'] else '❌ ') + r['msg'])
    rep.update(reports=results, ok=all(r['ok'] for r in results),
               clockin_today=_clockin_today(jar, day))
    return 0 if rep['ok'] else 1


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('cmd', choices=['status', 'clockin', 'reports', 'selfcheck'])
    ap.add_argument('--commit', action='store_true')
    ap.add_argument('--kind', default='auto', choices=['auto', 'day', 'week', 'month', 'summary'])
    ap.add_argument('--date', default=None)
    ap.add_argument('--jitter-max', type=int, default=0)
    args = ap.parse_args()

    day = args.date or _today()
    rep = {'cmd': args.cmd, 'date': day, 'mode': 'commit' if args.commit else 'dry',
           'started_at': _now(), 'finished_at': None, 'ok': False, 'error': None}

    try:
        state.load()                  # 有加密的登录态缓存就先恢复，省一次密码登录
        jar = Jar.load()
        rep['session'] = ensure_session(jar)
        code = _run(jar, args, day, rep)
    except BaseException:
        rep['error'] = traceback.format_exc()[-4000:]
        rep['finished_at'] = _now()
        write_report(rep)
        raise
    rep['finished_at'] = _now()
    write_report(rep)
    return code


if __name__ == '__main__':
    sys.exit(main())
