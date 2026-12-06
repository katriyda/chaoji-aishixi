#!/usr/bin/env python3
"""schedule 触发时的时间闸门。

GitHub 的 cron 很不靠谱：12-04 那天 17:47 的报告任务被拖到 15:12 才跑，日报就提前交上去了。
所以轮到 schedule 触发时，先看北京时间在不在这个工作流的窗口里；不在就当这趟没发生——
不签到、不交报告，也不发邮件，通知只代表"真在这个点跑了"。

心跳派发的是 workflow_dispatch，不经过这道闸门（它本来就在守时）。
休息日（周日和法定节假日）：整趟不跑，cron 里虽然已经排掉了周日，但迟到的 schedule 撞上休息日也要拦住。
"""
import os
import sys
from datetime import datetime, time, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from cx.workdays import is_rest, rest_reason  # noqa: E402

CST = timezone(timedelta(hours=8))

# 窗口要盖住主触发 + 备份触发，再留一点排队余量
WINDOWS = {
    'clockin.yml': (time(7, 55), time(10, 30)),     # 08:02 主、08:47 备份
    'reports.yml': (time(17, 40), time(20, 0)),     # 17:47 主、18:33 备份
}


def workflow_file():
    ref = os.environ.get('GITHUB_WORKFLOW_REF', '')     # owner/repo/.github/workflows/x.yml@refs/heads/master
    return ref.split('@', 1)[0].rsplit('/', 1)[-1]


def in_window(name, at):
    lo, hi = WINDOWS.get(name, (None, None))
    return True if lo is None else lo <= at.time() <= hi


def is_rest_day(at):
    return is_rest(at.date())


def main():
    at = datetime.now(CST)
    name = workflow_file()
    if is_rest_day(at):
        ok, reason = False, f'{rest_reason(at.date())}，这趟跳过'
    elif in_window(name, at):
        ok, reason = True, '在窗口内，照常跑'
    else:
        ok, reason = False, '不在窗口内，这趟跳过'
    print(f'[guard] {name or "?"} @ {at:%F %T}（北京时间）：{reason}')
    env = os.environ.get('GITHUB_ENV')
    if env:
        with open(env, 'a', encoding='utf-8') as f:
            f.write(f'CX_SLOT_OK={1 if ok else 0}\n')
    return 0


if __name__ == '__main__':
    sys.exit(main())
