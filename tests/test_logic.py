"""纯逻辑单测：不联网、不发请求。"""
import base64
import gzip
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

os.environ.setdefault('CX_PLAN', '1')
os.environ.setdefault('CX_PUID', '2')
os.environ.setdefault('CX_PLAN_USER', '3')

from cx import config, content, reports, workdays  # noqa: E402


def test_precast_has_teacher_and_batch():
    apply = {'BatchStartTime': '2026-12-02', 'BatchEndTime': '2026-12-02', 'newspaperid': 6,
             'newspaperSubId': 1, 'roleId': [],
             'planUserTeachers': [{'uid': 42, 'realName': 'T', 'roleId': 12748}]}
    vo = {'group1Name': 'A', 'group2Name': 'B', 'group3Name': 'C', 'username': 'u',
          'recruitName': 'r', 'companyName': 'c'}
    data = reports.build_precast('day', apply, {'name': 'plan'}, vo)['data']
    by = {d['alias']: d for d in data}
    assert by['teacher']['val'] == [{'puid': 42, 'uname': 'T'}]
    assert by['teacher_1']['val'] == [{'puid': 42, 'uname': 'T'}]
    assert by['newspaperid']['val'] == [6]
    assert by['planName']['val'] == ['plan']
    # 总结表单没有批次/篇次字段
    s = {d['alias'] for d in reports.build_precast('summary', apply, {'name': 'p'}, vo)['data']}
    assert 'newspaperid' not in s and 'BatchStartTime' not in s


def test_content_env_roundtrip():
    lib = {'days': {'2026-12-02': {'experience': 'e', 'report': 'r'}},
           'extra': {'week': {'2': {'experience': 'we', 'report': 'wr'}}}}
    packed = base64.b64encode(gzip.compress(json.dumps(lib).encode())).decode()
    os.environ['CX_CONTENT_B64'] = packed
    config.CONTENT_B64 = packed
    content._cache.clear()
    assert content.texts('day', '2026-12-02') == ['e', 'r']
    assert content.texts('week', '2') == ['we', 'wr']


def test_weekly_deadline():
    # 周期末是周日 → 周六交；其他日子就是周期末当天
    assert workdays.last_workday('2026-12-06') == '2026-12-05'
    assert workdays.last_workday('2026-12-31') == '2026-12-31'
    assert workdays.last_workday('2026-12-05') == '2026-12-05'
    # 春节连休 2/5~2/13：周期末 2/7 是假期，往前推到 2/4（周四）
    assert workdays.last_workday('2027-02-07') == '2027-02-04'
    # 劳动节 5/1~5/5：周期末 5/2 是假期，推到 4/30（周五）
    assert workdays.last_workday('2027-05-02') == '2027-04-30'
    assert workdays.last_workday('2027-02-14') == '2027-02-14'   # 补班周日


def test_rest_days():
    assert workdays.is_rest('2026-12-06')          # 周日
    assert not workdays.is_rest('2026-12-05')      # 周六上班
    assert workdays.is_rest('2027-01-01')          # 元旦
    assert workdays.is_rest('2027-02-09')          # 春节
    assert workdays.is_rest('2027-04-05')          # 清明
    assert workdays.is_rest('2027-05-04')          # 劳动节
    assert workdays.is_rest('2027-01-31')          # 节前补班的周日仍按单休休息
    assert not workdays.is_rest('2027-02-14')      # 节后补班的周日算工作日
    assert not workdays.is_rest('2027-05-08')      # 调休上班的周六本来就是工作日


def test_notify_compose_success():
    from cx import notify
    os.environ['GITHUB_REPOSITORY'] = 'me/repo'
    os.environ['GITHUB_RUN_ID'] = '123'
    rep = {'cmd': 'clockin', 'date': '2026-12-04', 'mode': 'commit', 'ok': True,
           'started_at': '2026-12-04T00:02:00+0000', 'finished_at': '2026-12-04T00:03:31+0000',
           'clockin': {'status': 'done', 'sclockinStatus': 1, 'sclockinTime': '2026-12-04 08:03:27',
                       'offset': 61, 'allow': 2000, 'submit': {'result': 0}, 'checked_at': '2026-12-04 08:03:31'}}
    subject, body = notify.compose(rep, 'success')
    assert subject == '[签到] ✅ 2026-12-04 08:02 已签到', subject
    assert '2026-12-04 08:03:27' in body
    assert '61 米' in body and 'runs/123' in body
    # CI 是 UTC：邮件里要显示北京时间，否则 08:02 会写成 00:02，跟收信时间差 8 小时
    assert '2026-12-04 08:02:00 → 2026-12-04 08:03:31（北京时间 UTC+8）' in body


def test_notify_compose_reports_and_failure():
    from cx import notify
    rep = {'cmd': 'reports', 'date': '2026-12-04', 'mode': 'commit', 'ok': False,
           'started_at': '2026-12-04T11:00:13+0000',
           'clockin_today': {'status': 1, 'time': '2026-12-04 08:03:27'},
           'reports': [{'kind': 'day', 'name': '日报', 'ok': True, 'msg': '日报：✅ 服务端已确认',
                        'texts': ['今天学了巡检', '整理了工单'], 'http': 200, 'toast': '提交成功',
                        'server': 'confirmed'}],
           'error': 'Traceback ... boom'}
    subject, body = notify.compose(rep, 'failure')
    assert subject == '[报告] ❌ 2026-12-04 19:00 失败', subject
    assert '今天学了巡检' in body and '页面提示「提交成功」' in body
    assert '今日打卡' in body and 'Traceback' in body


def test_notify_compose_without_report():
    from cx import notify
    os.environ.pop('GITHUB_RUN_ID', None)
    subject, body = notify.compose(None, 'failure')
    assert '❌' in subject and 'run_report.json' in body


def test_submit_one_returns_evidence():
    """submit_one 要交回结构化的证据：正文、HTTP、页面提示、服务端回读。"""
    from cx import content as C, forms as F, reports as R
    saved = (R.report_state, R.apply_url, R.plan_context, R.build_precast, C.texts, F.fill, R.time.sleep)
    seen = {'n': 0}

    def state(jar, kind, day):
        seen['n'] += 1
        return {'submitted': seen['n'] > 1}          # 提交后回读：有记录

    R.report_state = state
    R.apply_url = lambda *a, **k: {'url': 'http://x/form', 'data': {}, 'pre': None}
    R.plan_context = lambda jar: ({}, {})
    R.build_precast = lambda *a: {'data': []}
    C.texts = lambda kind, seed: ['收获', '工作']
    F.fill = lambda *a, **k: {'ok': True, 'httpStatus': 200, 'toast': '提交成功'}
    R.time.sleep = lambda s: None
    try:
        info = R.submit_one(None, 'day', '2026-12-04', commit=True)
    finally:
        (R.report_state, R.apply_url, R.plan_context, R.build_precast, C.texts, F.fill, R.time.sleep) = saved
    assert info['ok'] and info['server'] == 'confirmed'
    assert info['name'] == '日报' and info['texts'] == ['收获', '工作']
    assert info['http'] == 200 and info['toast'] == '提交成功'


def test_fill_failure_retries_with_increasing_delays():
    from cx import content as C, forms as F, reports as R
    saved = (R.report_state, R.apply_url, R.plan_context, R.build_precast, C.texts, F.fill, R.time.sleep, R.RETRY_DELAYS)
    seen = {'fill': 0, 'state': 0}
    waits = []

    def fill(*a, **k):
        seen['fill'] += 1
        if seen['fill'] < 3:
            return {'ok': False, 'diag': {'stage': 'form-load', 'eds': 0}}
        return {'ok': True, 'httpStatus': 200, 'toast': '提交成功'}

    F.fill = fill
    R.time.sleep = lambda s: waits.append(s)
    R.RETRY_DELAYS = (60, 180, 300)
    R.apply_url = lambda *a, **k: {'url': 'http://x/form', 'data': {}, 'pre': None}
    R.plan_context = lambda jar: ({}, {})
    R.build_precast = lambda *a: {'data': []}
    C.texts = lambda kind, seed: ['收获', '工作']
    R.report_state = lambda jar, kind, day: (seen.__setitem__('state', seen['state'] + 1),
                                               {'submitted': seen['state'] > 1})[1]
    try:
        info = R.submit_one(None, 'day', '2026-12-25', commit=True)
    finally:
        (R.report_state, R.apply_url, R.plan_context, R.build_precast, C.texts, F.fill, R.time.sleep, R.RETRY_DELAYS) = saved
    assert seen['fill'] == 3 and waits[:2] == [60, 180]
    assert info['ok'] and len(info['attempts']) == 3 and not info['attempts'][0]['ok']


def test_fill_failure_gives_up_after_three_retries():
    import cli
    from cx import reports as R
    assert R.RETRY_DELAYS == (60, 180, 300)
    line = cli._attempt_lines({'attempts': [
        {'attempt': 1, 'ok': False, 'wait': 60, 'diag': {'stage': 'form-load', 'eds': 0}},
        {'attempt': 2, 'ok': False, 'wait': 180, 'diag': {'stage': 'form-load', 'eds': 0}},
        {'attempt': 3, 'ok': False, 'wait': 300, 'diag': {'stage': 'form-load', 'eds': 0}},
        {'attempt': 4, 'ok': False, 'diag': {'stage': 'form-load', 'eds': 0}},
    ]})
    assert len(line) == 4 and '等待 60s' in line[0] and '等待 300s' in line[2] and '等待' not in line[3]
    assert 'form-load' in line[3] and 'eds' not in line[3]


def test_notify_send_builds_message():
    """不发真信：把 SMTP_SSL 换掉，检查收件人、主题编码和正文。"""
    import smtplib
    from cx import notify
    box = {}

    class Fake:
        def __init__(self, *a, **k): pass
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def login(self, user, pw): box['login'] = (user, pw)
        def send_message(self, msg): box['msg'] = msg

    orig_ssl, orig_env = smtplib.SMTP_SSL, dict(os.environ)
    os.environ.update(CX_MAIL_TO='a@example.com,b@example.com', CX_SMTP_USER='a@example.com', CX_SMTP_PASS='code')
    smtplib.SMTP_SSL = Fake
    try:
        assert notify.send('[签到] ✅ 12-04', '正文内容')
    finally:
        smtplib.SMTP_SSL = orig_ssl
        os.environ.clear()
        os.environ.update(orig_env)
    assert box['login'] == ('a@example.com', 'code')
    assert box['msg']['To'] == 'a@example.com, b@example.com'
    assert box['msg']['Subject'] == '[签到] ✅ 12-04'
    assert box['msg'].get_content().strip() == '正文内容'


def test_logsafe_scrubs_public_log():
    from cx import logsafe
    st = {'date': '2026-12-02', 'session': 'alive',
          'clockin': {'status': 1, 'time': '2026-12-02 13:40:29'},
          'reports': {'summary': {
              'submitted': False,
              'url': 'https://office.chaoxing.com/front/approve/apps/forms/fore/apply?id=143294&pageEnc=9800fca51e63673db87f1910279002a7&fidEnc=46b8c9cca97cd5c4'}}}
    out = logsafe.dumps(st)
    assert '13:40:29' not in out and '2026-12-02' in out
    assert 'pageEnc' not in out and '9800fca5' not in out
    assert 'office.chaoxing.com/front/approve/apps/forms/fore/apply' in out


def test_logsafe_masks_ids_and_tokens():
    from cx import logsafe
    out = logsafe.dumps({'puid': 1234567, 'plan': 32223, 'name': '第2周周报',
                         'msg': 'cookie JSESSIONID=abcdef0123456789abcdef0123456789 失效',
                         'status': 'done'})
    assert '1234567' not in out and '32223' not in out and '第2周周报' not in out
    assert 'abcdef0123456789abcdef0123456789' not in out
    assert 'done' in out


def test_log_line_keeps_detail_out_of_log():
    import cli
    line = cli._log_line({'kind': 'day', 'name': '日报', 'ok': True, 'server': 'confirmed',
                          'msg': '日报：✅ 服务端已确认（正文：今天做了很多事……）'})
    assert line.startswith('✅ 日报：')
    assert '正文' not in line and '很多事' not in line


def test_failure_diag_stays_public_safe():
    import cli
    line = cli._log_line({'kind': 'day', 'name': '日报', 'ok': False,
                          'diag': {'stage': 'form-load', 'eds': 0, 'text_len': 500,
                                   'login': True, 'verify': False, 'error': False, 'approval': False,
                                   'path': 'http://sx.chaoxing.com/passport/login?name=张三',
                                   'docs': [{'status': 302, 'path': '/x'}, {'status': 200, 'path': '/y'}]}})
    assert '阶段 form-load' in line and '特征 login' in line and '302,200' in line
    assert '张三' not in line and 'name=' not in line


def test_logsafe_keeps_session_status():
    from cx import logsafe
    out = logsafe.dumps({'session': 'alive', 'password': 'hunter2'})
    assert '"alive"' in out and 'hunter2' not in out


def test_subject_never_says_failed_when_ok():
    from cx import notify
    cases = [
        ({'cmd': 'clockin', 'date': '2026-12-04', 'ok': True,
          'started_at': '2026-12-04T00:02:11+0000',
          'clockin': {'status': 'already', 'time': '2026-12-03 17:30:35'}},
         '[签到] ✅ 2026-12-04 08:02 今天已经签过'),
        ({'cmd': 'reports', 'date': '2026-12-04', 'ok': True,
          'started_at': '2026-12-04T10:09:08+0000',
          'clockin_today': {'status': 1, 'time': '2026-12-04 08:03:27'}},
         '[报告] ✅ 2026-12-04 18:09 无报告可交'),
        ({'cmd': 'reports', 'date': '2026-12-04', 'ok': True, 'notes': ['今天没有要交的报告']},
         None),
        ({'cmd': 'reports', 'date': '2026-12-04', 'ok': True, 'started_at': '2026-12-04T11:00:13+0000',
          'reports': [{'kind': 'day', 'name': '日报', 'ok': True, 'server': 'confirmed'}]},
         '[报告] ✅ 2026-12-04 19:00 日报已交'),
        ({'cmd': 'reports', 'date': '2026-12-04', 'ok': True, 'started_at': '2026-12-04T11:00:13+0000',
          'reports': [{'kind': 'day', 'name': '日报', 'ok': True, 'skipped': True}]},
         '[报告] ✅ 2026-12-04 19:00 已交过'),
    ]
    for rep, want in cases:
        subject, _ = notify.compose(rep, 'success')
        if want:
            assert subject == want, subject
        assert '失败' not in subject
    # 同一天跑了三趟，主题不能一模一样
    times = {notify.compose({'cmd': 'reports', 'ok': True, 'started_at': at}, 'success')[0]
             for at in ('2026-12-04T07:13:00+0000', '2026-12-04T10:09:08+0000', '2026-12-04T10:59:45+0000')}
    assert len(times) == 3, times


def test_bjtime_from_utc():
    from cx import bjtime
    assert bjtime.fmt('2026-12-04T11:00:13+0000', '%H:%M') == '19:00'
    assert bjtime.fmt('2026-12-04 08:03:27', '%H:%M') == '08:03'      # 服务端裸时间就是北京时间
    assert bjtime.fmt('2026-12-04T08:02:00+0800', '%H:%M') == '08:02'
    assert bjtime.fmt('乱写的') == '乱写的'
    assert bjtime.today() == bjtime.now().strftime('%Y-%m-%d')


def test_slot_guard_windows():
    import importlib.util
    from datetime import datetime, timezone, timedelta
    spec = importlib.util.spec_from_file_location('slot_guard', ROOT / 'tools' / 'slot_guard.py')
    g = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(g)
    tz = timezone(timedelta(hours=8))
    at = lambda h, m: datetime(2026, 12, 4, h, m, tzinfo=tz)
    assert g.in_window('clockin.yml', at(8, 2))
    assert g.in_window('clockin.yml', at(8, 47))
    assert not g.in_window('clockin.yml', at(15, 12))
    assert not g.in_window('clockin.yml', at(6, 0))
    assert g.in_window('reports.yml', at(17, 47))
    assert g.in_window('reports.yml', at(18, 33))
    assert g.in_window('reports.yml', at(19, 45))     # 备份触发排队晚了也认
    assert not g.in_window('reports.yml', at(15, 12))
    assert not g.in_window('reports.yml', at(23, 0))
    assert g.in_window('别的.yml', at(3, 0))        # 没配窗口的工作流不拦


def test_rest_day_sunday():
    """单休：周日不签到、不交报告。"""
    import importlib.util
    from datetime import datetime, timezone, timedelta
    tz = timezone(timedelta(hours=8))
    sun = datetime(2026, 12, 6, 8, 2, tzinfo=tz)
    sat = datetime(2026, 12, 5, 8, 2, tzinfo=tz)
    mon = datetime(2026, 12, 7, 8, 2, tzinfo=tz)

    spec = importlib.util.spec_from_file_location('slot_guard', ROOT / 'tools' / 'slot_guard.py')
    g = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(g)
    assert g.is_rest_day(sun)
    assert not g.is_rest_day(sat)
    assert not g.is_rest_day(mon)
    assert g.in_window('clockin.yml', sun)          # 时间窗内，但周日仍被拦

    os.environ['GITHUB_REPOSITORY'] = 'x/y'
    spec = importlib.util.spec_from_file_location('pulse', ROOT / 'tools' / 'pulse.py')
    pulse = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(pulse)
    assert pulse.plan(sun.date()) == []
    assert [w for _, w in pulse.plan(sat.date())] == ['clockin.yml', 'reports.yml']


if __name__ == '__main__':
    failed = 0
    for name, fn in sorted(globals().items()):
        if name.startswith('test_') and callable(fn):
            try:
                fn()
                print(f'ok   {name}')
            except AssertionError as e:
                failed += 1
                print(f'FAIL {name}: {e}')
    print('全部通过' if not failed else f'{failed} 个失败')
    sys.exit(1 if failed else 0)
