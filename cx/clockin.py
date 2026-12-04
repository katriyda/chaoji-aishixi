"""实习签到：状态读取 + 按真机 H5 节奏提交。

提交前会像真机一样先轮询几次 get/distance 再停顿，避免"打开页面立刻提交"这种机器特征。
"""
import json
import math
import random
import re
import time
import urllib.parse

from . import bjtime, config
from .session import http

CP = '/internship'


def ref():
    return f'http://sx.chaoxing.com{CP}/clockin-user/app/stu-clockin/{config.PLAN}'


def sx(path, jar, method='GET', data=None, referer=None, maxlen=None, kind='xhr'):
    s, _, b = http(f'http://sx.chaoxing.com{path}', jar, method=method, data=data,
                   profile='webview', kind=kind, referer=referer or ref(), maxlen=maxlen)
    try:
        return json.loads(b.decode('utf-8', 'replace'))
    except Exception:
        return {'http': s, 'raw': b[:300].decode('utf-8', 'replace')}


def clockin_state(jar, day):
    return (sx(f'{CP}/clockin-user/get/stu/{config.PLAN}/date?date={day}', jar) or {}).get('data') or {}


def fetch_plan(jar):
    """从签到页 HTML 里抠出 addrId / 考勤点坐标 / salt / 允许偏移。"""
    _, _, b = http(f'http://sx.chaoxing.com{CP}/clockin-user/app/stu-clockin/{config.PLAN}',
                   jar, profile='webview', kind='nav', referer=ref(), maxlen=None)
    page = b.decode('utf-8', 'replace')

    def q(name, cast=str):
        m = re.search(rf'{name}:\s*("(?:[^"\\]|\\.)*"|\S+)', page)
        if not m:
            return None
        v = m.group(1).rstrip(',')
        if v.startswith('"'):
            v = json.loads(v)
        try:
            return cast(v)
        except Exception:
            return v

    return {'addrId': q('addrId', int), 'location': q('location'), 'workAddress': q('workAddress'),
            'salt': q('salt'), 'allowOffset': q('allowOffset', int) or 2000}


def offset_lnglat(lnglat, max_meters):
    """在考勤点附近随机偏移一点点（默认 60 米内），避免每天都钉在同一个坐标。"""
    try:
        lng, lat = (float(x) for x in lnglat.split(','))
    except Exception:
        return lnglat
    if max_meters <= 0:
        return lnglat
    r = max_meters * math.sqrt(random.random())          # 圆内均匀分布
    theta = random.uniform(0, 2 * math.pi)
    dlat = (r * math.sin(theta)) / 111320.0
    dlng = (r * math.cos(theta)) / (111320.0 * max(math.cos(math.radians(lat)), 0.2))
    return f'{lng + dlng:.8f},{lat + dlat:.8f}'


def _distance_m(a, b):
    """两点距离（米），a/b 形如 "lng,lat"。"""
    (x1, y1), (x2, y2) = [tuple(float(v) for v in p.split(',')) for p in (a, b)]
    dy = (y1 - y2) * 111320.0
    dx = (x1 - x2) * 111320.0 * max(math.cos(math.radians((y1 + y2) / 2)), 0.2)
    return int(math.hypot(dx, dy))


def submit_clockin(jar, plan, cur):
    plan_point = (plan.get('location') or '').strip()
    if not plan_point or ',' not in plan_point:
        raise SystemExit('签到页里没有考勤点坐标，无法提交（可能不是本人档案或计划已结束）')
    # 模拟"当前定位"：在考勤点附近随机偏移几十米，跟真机 GPS 抖动一样
    here = offset_lnglat(plan_point, config.LOC_JITTER_M)
    offset_m = _distance_m(plan_point, here)
    allow = int(plan.get('allowOffset') or 2000)
    params = {'salt': plan.get('salt') or '', 'inir': '0' if offset_m <= allow else '1',
              'geolocation': here, 'changeLocation': plan_point, 'addrId': str(plan.get('addrId') or '')}
    body = {
        'isOnTimeSign': 0, 'cfaid': '', 'mockData': '{"strategy":0,"probability":-1}',
        'id': str(cur.get('id') or 0), 'type': 0,
        'recruitId': str(cur.get('recruitId') or ''),
        'pcid': str(cur.get('pcid') or config.PLAN),
        'pcmajorid': str(cur.get('pcmajorid') or ''),
        'address': plan.get('workAddress') or '', 'remark': '', 'workStart': '', 'workEnd': '',
        'images': '', 'allowOffset': str(allow), 'offset': str(offset_m), 'offduty': '0',
        'statusName': '签到', 'shouldSignAddress': plan.get('workAddress') or '',
    }
    url = f'{CP}/clockin-user/stu/addclockinOnceInDay/{cur.get("cxid") or config.PUID}?' + urllib.parse.urlencode(params)
    lat, lng = here.split(',')[1], here.split(',')[0]
    for _ in range(random.randint(2, 4)):                      # 真机会先看距离
        sx(f'{CP}/clockin-user/get/distance?lat1={lat}&lng1={lng}&lat2={lat}&lng2={lng}', jar)
        time.sleep(random.uniform(0.6, 1.4))
    time.sleep(random.uniform(0.3, 1.2))
    return {'res': sx(url, jar, method='POST', data=body), 'offset': offset_m, 'allow': allow}


def run(jar, day, commit=False, wait=True):
    st = clockin_state(jar, day)
    if st.get('sclockinStatus') == 1:
        return {'status': 'already', 'sclockinStatus': 1, 'time': st.get('sclockinTime')}
    if not commit:
        return {'status': 'dry', 'sclockinStatus': st.get('sclockinStatus')}
    if wait:                                                   # 提交前随机停顿，避开整点
        time.sleep(random.uniform(1, 20))
    plan = fetch_plan(jar)
    sub = submit_clockin(jar, plan, st)
    time.sleep(2)
    after = clockin_state(jar, day)
    return {'status': 'done' if after.get('sclockinStatus') == 1 else 'failed',
            'submit': sub['res'], 'offset': sub['offset'], 'allow': sub['allow'],
            'sclockinStatus': after.get('sclockinStatus'),
            'sclockinTime': after.get('sclockinTime'),
            'checked_at': bjtime.now().strftime('%Y-%m-%d %H:%M:%S')}
