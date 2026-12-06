#!/usr/bin/env python3
"""GitHub 侧的定时心跳。

平台的 schedule 事件经常延迟数小时甚至不触发，卡不住「每天 08:02 签到」这种时点。
这里改用一个自己续命的长任务：每次运行先把下一次心跳挂到队列里，
再在本窗口内按中国时间派发签到 / 报告，跑满预算后退出，排队的那次接上，链条不断。
休息日：周日和法定节假日不派发（cx/workdays.py），心跳一路睡到下一个工作日。

环境变量：
  GITHUB_REPOSITORY  owner/repo（Actions 自动注入）
  GH_TOKEN           带 actions:write 的 token
  PULSE_REF          派发用的分支，默认 master
  PULSE_BUDGET       单次运行预算（秒），默认 20400（5h40m）
  PULSE_DRY          1 = 只打印计划，不派发
"""
import json
import os
import random
import sys
import time
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from cx.workdays import is_rest  # noqa: E402

CST = timezone(timedelta(hours=8))
REPO = os.environ['GITHUB_REPOSITORY']
TOKEN = os.environ.get('GH_TOKEN') or os.environ.get('GITHUB_TOKEN') or ''
REF = os.environ.get('PULSE_REF', 'master')
BUDGET = int(os.environ.get('PULSE_BUDGET', 20400))
DRY = os.environ.get('PULSE_DRY') == '1'

# (工作流文件, 中国时间 时, 分, 抖动上限秒)
TARGETS = (
    ('clockin.yml', 8, 2, 25 * 60),
    ('reports.yml', 17, 47, 30 * 60),
)
GRACE = timedelta(minutes=90)


def now():
    return datetime.now(CST)


def api(method, path, payload=None):
    req = urllib.request.Request(
        f'https://api.github.com{path}', method=method,
        data=None if payload is None else json.dumps(payload).encode(),
        headers={'Authorization': f'Bearer {TOKEN}',
                 'Accept': 'application/vnd.github+json',
                 'X-GitHub-Api-Version': '2022-11-28',
                 'User-Agent': 'cx-pulse'})
    with urllib.request.urlopen(req, timeout=30) as resp:
        return resp.read()


def already_ran(workflow, when):
    """这个时点之后已经派发过就不再派。

    心跳每 5h40m 换一趟，新的一趟没有上一趟的记忆：时点还在 GRACE 里就会再派一次，
    同一天多跑一趟、多发一封「今天没有要交的报告」。查运行记录比记状态省事。
    """
    since = when.astimezone(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
    q = urllib.parse.urlencode({'created': f'>={since}', 'per_page': 10})
    try:
        data = json.loads(api('GET', f'/repos/{REPO}/actions/workflows/{workflow}/runs?{q}'))
    except Exception as e:
        print(f'[pulse] 查运行记录失败（{type(e).__name__}），按没跑过处理', flush=True)
        return False
    return any(r.get('event') == 'workflow_dispatch' and r.get('conclusion') != 'failure'
               for r in data.get('workflow_runs') or [])


def dispatch(workflow, inputs=None):
    if DRY:
        print(f'[dry] 派发 {workflow} {inputs or {}} @ {now():%F %T}', flush=True)
        return
    body = {'ref': REF}
    if inputs:
        body['inputs'] = inputs
    api('POST', f'/repos/{REPO}/actions/workflows/{workflow}/dispatches', body)
    print(f'[pulse] 派发 {workflow} {inputs or {}} @ {now():%F %T}', flush=True)


def slot_inputs(workflow):
    if workflow == 'clockin.yml':
        return {'mode': 'commit', 'jitter_max': '0'}
    return {'mode': 'commit', 'kind': 'auto', 'jitter_max': '0'}


def plan(day):
    if is_rest(day):
        return []
    out = []
    for workflow, hh, mm, span in TARGETS:
        base = datetime(day.year, day.month, day.day, hh, mm, tzinfo=CST)
        rnd = random.Random(f'{base:%Y%m%d}-{workflow}')
        out.append((base + timedelta(seconds=rnd.randrange(span)), workflow))
    return out


def main():
    print(f'[pulse] 启动 @ {now():%F %T}，预算 {BUDGET / 3600:.2f} 小时', flush=True)
    # 先把下一次心跳挂上，链条优先于干活
    dispatch('pulse.yml')

    start = time.time()
    done = set()
    while True:
        remaining = BUDGET - (time.time() - start)
        if remaining < 120:
            break
        upcoming = []
        for offset in (0, 1, 2):
            day = now() + timedelta(days=offset)
            for when, workflow in plan(day):
                if (when.date(), workflow) in done:
                    continue
                if now() - when > GRACE:
                    done.add((when.date(), workflow))
                    continue
                upcoming.append((when, workflow))
        upcoming.sort()
        if not upcoming:
            break
        when, workflow = upcoming[0]
        wait = (when - now()).total_seconds()
        if wait > remaining - 90:
            print(f'[pulse] 下次时点 {when:%F %T} {workflow} 超出本次预算，睡到退出', flush=True)
            time.sleep(max(0, remaining - 90))
            break
        if wait > 0:
            print(f'[pulse] 等 {when:%F %T} 的 {workflow}（{wait / 3600:.2f} 小时）', flush=True)
            time.sleep(wait)
        if already_ran(workflow, when):
            print(f'[pulse] {when:%F %T} 的 {workflow} 已经派发过，跳过', flush=True)
            done.add((when.date(), workflow))
            continue
        dispatch(workflow, slot_inputs(workflow))
        done.add((when.date(), workflow))
    print(f'[pulse] 本次窗口结束 @ {now():%F %T}', flush=True)


if __name__ == '__main__':
    main()
