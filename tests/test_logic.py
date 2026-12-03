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

from cx import config, content, reports  # noqa: E402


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


def test_catchup_window():
    assert reports.day_to_ord('2026-12-06') - reports.day_to_ord('2026-12-03') == 3


if __name__ == '__main__':
    test_precast_has_teacher_and_batch()
    test_content_env_roundtrip()
    test_catchup_window()
    print('ok')


def test_notify_compose_success():
    from cx import notify
    os.environ['GITHUB_REPOSITORY'] = 'me/repo'
    os.environ['GITHUB_RUN_ID'] = '123'
    rep = {'cmd': 'clockin', 'date': '2026-12-04', 'mode': 'commit', 'ok': True,
           'started_at': '2026-12-04T08:02:00+0800', 'finished_at': '2026-12-04T08:03:31+0800',
           'clockin': {'status': 'done', 'sclockinStatus': 1, 'sclockinTime': '2026-12-04 08:03:27',
                       'offset': 61, 'allow': 2000, 'submit': {'result': 0}, 'checked_at': '2026-12-04 08:03:31'}}
    subject, body = notify.compose(rep, 'success')
    assert subject == '[签到] ✅ 2026-12-04 08:03', subject
    assert '2026-12-04 08:03:27' in body
    assert '61 米' in body and 'runs/123' in body


def test_notify_compose_reports_and_failure():
    from cx import notify
    rep = {'cmd': 'reports', 'date': '2026-12-04', 'mode': 'commit', 'ok': False,
           'clockin_today': {'status': 1, 'time': '2026-12-04 08:03:27'},
           'reports': [{'kind': 'day', 'name': '日报', 'ok': True, 'msg': '日报：✅ 服务端已确认',
                        'texts': ['今天学了巡检', '整理了工单'], 'http': 200, 'toast': '提交成功',
                        'server': 'confirmed'}],
           'error': 'Traceback ... boom'}
    subject, body = notify.compose(rep, 'failure')
    assert subject == '[报告] ❌ 2026-12-04 失败', subject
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


def test_logsafe_keeps_session_status():
    from cx import logsafe
    out = logsafe.dumps({'session': 'alive', 'password': 'hunter2'})
    assert '"alive"' in out and 'hunter2' not in out


def test_subject_never_says_failed_when_ok():
    from cx import notify
    cases = [
        ({'cmd': 'clockin', 'date': '2026-12-04', 'ok': True,
          'clockin': {'status': 'already', 'time': '2026-12-03 17:30:35'}},
         '[签到] ✅ 2026-12-03 17:30'),
        ({'cmd': 'reports', 'date': '2026-12-04', 'ok': True,
          'clockin_today': {'status': 1, 'time': '2026-12-04 08:03:27'}},
         '[报告] ✅ 2026-12-04 08:03'),
        ({'cmd': 'reports', 'date': '2026-12-04', 'ok': True, 'notes': ['今天没有要交的报告']},
         '[报告] ✅ 2026-12-04 成功'),
    ]
    for rep, want in cases:
        subject, _ = notify.compose(rep, 'success')
        assert subject == want, subject
        assert '失败' not in subject
