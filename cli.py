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

from cx import bjtime, clockin, config, content, logsafe, notify, reports, state
from cx.session import Jar, alive, ensure_session


def _today():
    return bjtime.today()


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
    return bjtime.stamp()


def write_report(rep):
    """落一份运行报告：工作流收尾的 tools/notify_run.py 读它来发邮件。"""
    path = notify.report_path()
    try:
        Path(path).write_text(json.dumps(rep, ensure_ascii=False, indent=1))
        print(f'运行报告：{path}')
    except Exception as e:                     # 写不了也别把主流程搞挂
        print(f'运行报告写入失败：{e}')


def _log_line(r):
    """报告结果的日志版：只说"成没成"，正文和页面原文留给邮件。"""
    if r.get('skipped'):
        state = '跳过（服务端已有记录）'
    elif r.get('server') == 'confirmed':
        state = '已提交，服务端回读确认'
    elif r.get('server') == 'dry':
        state = '干跑通过（未提交）'
    elif r.get('server') == 'unconfirmed':
        state = '提交后回读未确认，需人工看一眼'
    else:
        state = '失败，详情见邮件'
    line = f'{"✅" if r["ok"] else "❌"} {r.get("name") or r.get("kind")}：{state}'
    return line + _diag_suffix(r)


def _attempt_lines(r):
    out = []
    for a in r.get('attempts') or []:
        if a.get('ok'):
            continue
        line = f'↻ 第 {a.get("attempt")} 次失败' + _diag_suffix({'diag': a.get('diag')})
        if a.get('wait'):
            line += f'，等待 {a["wait"]}s 后重试'
        out.append(line)
    return out


def _diag_suffix(r):
    d = r.get('diag') or {}
    if not d:
        return ''
    flags = [k for k in ('login', 'verify', 'error', 'approval') if d.get(k)]
    docs = ','.join(str(x.get('status')) for x in (d.get('docs') or []) if isinstance(x, dict))
    path = logsafe.text(d.get('path') or '')
    return (f'（阶段 {d.get("stage")}，编辑器 {d.get("eds")}，页面字符 {d.get("text_len")}，'
            f'特征 {"/".join(flags) or "无"}，路径 {path or "无"}，文档HTTP {docs or "无"}）')


def _clockin_today(jar, day):
    try:
        st = clockin.clockin_state(jar, day)
        return {'status': st.get('sclockinStatus'), 'time': st.get('sclockinTime')}
    except Exception:
        return {}


def _run(jar, args, day, rep):
    if args.cmd == 'selfcheck':
        lib = content.library()
        print(logsafe.dumps({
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
        print(logsafe.dumps(st))          # 日志可能公开：链接、时间、id 都脱敏
        rep.update(ok=True, clockin_today=st['clockin'])
        state.save()
        return 0

    if args.cmd == 'clockin':
        jitter(args.jitter_max)
        res = clockin.run(jar, day, commit=args.commit)
        state.save()
        print(logsafe.dumps(res, indent=None))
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
        for line in _attempt_lines(r):
            print(line)
        print(_log_line(r))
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
    except SystemExit as e:
        code = e.code if isinstance(e.code, int) else (0 if e.code is None else 1)
        if code == 0:                 # --help 之类，正常退出
            raise
        _bail(rep, traceback.format_exc()[-4000:], e)
        return code
    except BaseException as e:
        _bail(rep, traceback.format_exc()[-4000:], e)
        return 1
    rep['finished_at'] = _now()
    write_report(rep)
    return code


def _bail(rep, err, exc):
    """失败收尾：traceback 进报告（随邮件走），日志里只说一句，不贴原文。"""
    rep['error'] = err
    rep['finished_at'] = _now()
    write_report(rep)
    first = (str(exc).strip().splitlines() or [''])[0]
    print('运行失败：' + logsafe.text(first)[:200])
    print('（完整 traceback 在邮件里，日志不贴，免得公开仓库的日志泄漏个人信息）')


if __name__ == '__main__':
    sys.exit(main())
