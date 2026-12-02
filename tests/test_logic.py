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
