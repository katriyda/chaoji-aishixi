"""日报 / 周报 / 月报 / 总结：状态判断 + 表单地址 + 提交。

链路（详见 docs/internship-api.md）：
  1. 状态：日报 `stu/stunews/get/{plan}/date`；周/月报 `list-date-rander?...?a=1`；
     总结 `summary/getFormApplyOrViewUrl`。
  2. 表单地址：日报/周报/月报 `stu/stunews/get-form-apply-url?type=2/0/1`；总结走 summary 入口。
  3. 打开地址时必须带 `precast` 预填（指导教师/批次/院系班级/学号），否则审批人解析不出来。
  4. 提交由 assets/browser_fill.mjs 在真实 Chromium 里完成（formIdValueData 是页面端加密）。
"""
import json
import time
import urllib.parse

from . import bjtime, config, content, forms, workdays
from .session import http

CP = '/internship'
TYPES = {'day': 2, 'week': 0, 'month': 1}
NAMES = {'day': '日报', 'week': '周报', 'month': '月报', 'summary': '总结'}
RETRY_DELAYS = (60, 180, 300)   # 最多三次重试，间隔逐次增加


def ref():
    return f'http://sx.chaoxing.com{CP}/planUser/mobile/myPlanListPage?planId={config.PLAN}&planUserId={config.PLAN_USER}'


def sx(path, jar, method='GET', data=None):
    s, _, b = http(f'http://sx.chaoxing.com{path}', jar, method=method, data=data,
                   profile='webview', kind='xhr', referer=ref(), maxlen=None)
    try:
        return json.loads(b.decode('utf-8', 'replace'))
    except Exception:
        return {'http': s, 'raw': b[:300].decode('utf-8', 'replace')}


def data_of(jar, path):
    return (sx(path, jar) or {}).get('data') or {}


# ---------------------------------------------------------------- 状态

def current_period(jar, news_type, today):
    d = data_of(jar, f'{CP}/stu/stunews/list-date-rander/{config.PLAN}/{config.PUID}/{news_type}?a=1')
    rate = int(d.get('rate') or 1)
    for row in d.get('dates') or []:
        start, end = row.get('starttime', '')[:10], row.get('endtime', '')[:10]
        if not (start <= today <= end):
            continue
        done = set()
        for n in d.get('stunews') or []:
            if n.get('aduitstatus') == -2:
                continue
            if n.get('starttime', '')[:10] >= start and n.get('endtime', '')[:10] <= end:
                done.add(int(n.get('newspaperSubId') or 1))
        return {'period': row.get('id'), 'name': row.get('name'), 'start': start, 'end': end,
                'rate': rate, 'done': sorted(done), 'missing': [i for i in range(1, rate + 1) if i not in done]}
    return None


def report_state(jar, kind, day):
    if kind == 'day':
        return {'submitted': bool(sx(f'{CP}/stu/stunews/get/{config.PLAN}/date?date={day}', jar).get('data'))}
    if kind in ('week', 'month'):
        cur = current_period(jar, TYPES[kind], day)
        if not cur:
            return {'submitted': True, 'period': None, 'note': '今天不在任何周期内'}
        return {'submitted': not cur['missing'], **cur}
    d = data_of(jar, f'{CP}/summary/getFormApplyOrViewUrl?pcid={config.PLAN}&userId={config.PLAN_USER}&isTeacher=false')
    s = d.get('summary') or {}
    return {'submitted': bool(s.get('id')), 'isSummaryTime': d.get('isSummaryTime'),
            'auditStatus': s.get('auditStatus'), 'url': d.get('url')}


def due_kinds(jar, day):
    """今天该交哪些。周日和法定节假日不交；周报/月报在周期最后一个工作日交。"""
    if workdays.is_rest(day):
        return []
    kinds = []
    if not report_state(jar, 'day', day).get('submitted'):
        kinds.append('day')
    for kind in ('week', 'month'):
        st = report_state(jar, kind, day)
        if st.get('submitted') or not st.get('period'):
            continue
        end = st.get('end') or ''
        if end and day == workdays.last_workday(end):
            kinds.append(kind)
    try:
        plan = data_of(jar, f'{CP}/dgsxpc/{config.PLAN}?realSxDay=1')
        if (plan.get('endtime') or '')[:10] <= day:
            s = report_state(jar, 'summary', day)
            if not s.get('submitted'):
                kinds.append('summary')
    except Exception:
        pass
    return kinds


# ---------------------------------------------------------------- 表单

def plan_context(jar):
    return (data_of(jar, f'{CP}/dgsxpc/{config.PLAN}?realSxDay=1'),
            data_of(jar, f'{CP}/stu/stunews/stu-form-vo/{config.PLAN}/{config.PUID}'))


def apply_url(jar, kind, day, period=None, sub=1):
    if kind == 'summary':
        d = data_of(jar, f'{CP}/summary/getFormApplyOrViewUrl?pcid={config.PLAN}&userId={config.PLAN_USER}&isTeacher=false')
        if (d.get('summary') or {}).get('id'):
            return {'done': True, 'url': d.get('url')}
        return {'url': d.get('url'), 'data': d}
    q = {'sCxid': config.PUID, 'pcid': config.PLAN, 'type': TYPES[kind]}
    if kind == 'day':
        q['date'] = day
    else:
        q['newspaperid'] = period
        q['newspaperSubId'] = sub
    d = sx(f'{CP}/stu/stunews/get-form-apply-url?' + urllib.parse.urlencode(q), jar)
    if d.get('result') != 0 or not (d.get('data') or {}).get('url'):
        return {'error': d.get('errorMsg') or str(d)[:200]}
    return {'data': d['data'], 'url': d['data']['url'], 'pre': d['data'].get('pre')}


def build_precast(kind, apply, plan, vo):
    teachers = apply.get('planUserTeachers') or []
    roles = [str(r) for r in (apply.get('roleId') or [])]

    def pick(role_id=None):
        out = []
        for t in teachers:
            if role_id is not None and t.get('roleId') != role_id:
                continue
            if role_id is None and roles and str(t.get('roleId')) not in roles:
                continue
            if not any(x['puid'] == t.get('uid') for x in out):
                out.append({'puid': t.get('uid'), 'uname': t.get('realName')})
        return out

    def f(alias, val, compt='editinput'):
        return {'alias': alias, 'val': val, 'compt': compt}

    out = []
    if kind != 'summary':
        out += [f('BatchStartTime', [apply.get('BatchStartTime') or ''], 'dateinput'),
                f('BatchEndTime', [apply.get('BatchEndTime') or ''], 'dateinput')]
    out += [f('planName', [plan.get('name') or '']), f('pcid', [config.PLAN])]
    if kind != 'summary':
        out += [f('newspaperid', [apply.get('newspaperid')]),
                f('newspaperSubId', [apply.get('newspaperSubId')])]
    out += [f('recruitName', [vo.get('recruitName') or ' ']),
            f('companyName', [vo.get('companyName') or ' ']),
            f('group1', [vo.get('group1Name') or ' ']),
            f('group2', [vo.get('group2Name') or ' ']),
            f('group3', [vo.get('group3Name') or ' ']),
            f('userName', [vo.get('username') or ' ']),
            f('teacher', pick(), 'contact'),
            f('teacher_1', pick(12748), 'contact'),
            f('teacher_2', pick(17024), 'contact'),
            f('teacher_3', pick(537), 'contact'),
            f('parents', [], 'contact'),
            f('company_teacher', [], 'contact'),
            f('company_kahuna', [], 'contact')]
    return {'data': out}


# ---------------------------------------------------------------- 提交

def submit_one(jar, kind, day, commit=False, sub=None):
    """交一篇，返回结构化结果：ok / msg / 正文 / 页面回执 / 服务端回读，够写一封通知邮件。"""
    info = {'kind': kind, 'name': NAMES[kind], 'ok': True, 'msg': '', 'skipped': False,
            'texts': [], 'period': None, 'sub': None, 'http': None, 'toast': None,
            'server': None, 'checked_at': None}

    st = report_state(jar, kind, day)
    if st.get('submitted'):
        info.update(skipped=True, msg=f'{NAMES[kind]}：无需提交（服务端已有记录）')
        return info
    period = None
    if kind in ('week', 'month'):
        if st.get('note'):
            info.update(skipped=True, msg=f'{NAMES[kind]}：{st["note"]}')
            return info
        period = st.get('period')
        sub = sub or (st.get('missing') or [1])[0]
        info.update(period=st.get('name'), sub=sub)

    ap = apply_url(jar, kind, day, period=period, sub=sub)
    if ap.get('error'):
        info.update(ok=False, msg=f'{NAMES[kind]}：{ap["error"]}')
        return info
    if ap.get('done') or ap.get('pre'):
        info.update(skipped=True, msg=f'{NAMES[kind]}：已有表单记录')
        return info

    plan, vo = plan_context(jar)
    precast = json.dumps(build_precast(kind, ap['data'], plan, vo), ensure_ascii=False, separators=(',', ':'))
    url = ap['url'] + ('&' if '?' in ap['url'] else '?') + 'pc_slide=false&precast=' + urllib.parse.quote(precast, safe='')

    seed = day if kind == 'day' else str(period)
    texts = content.texts(kind, seed)
    info['texts'] = texts
    mode = 'commit' if commit else 'dry'
    attempts = []
    delays = RETRY_DELAYS
    for n in range(len(delays) + 1):
        try:
            res = forms.fill(url, texts, jar, mode=mode)
        except Exception as e:
            res = {'ok': False, 'error': f'{type(e).__name__}: {e}',
                   'diag': {'stage': 'browser-error', 'eds': 0, 'text_len': 0, 'path': '', 'docs': []}}
        info.update(http=res.get('httpStatus'), toast=res.get('toast'))
        item = {'attempt': n + 1, 'ok': bool(res.get('ok')), 'diag': res.get('diag')}
        attempts.append(item)
        if res.get('ok'):
            break
        if n < len(delays):
            item['wait'] = delays[n]
            time.sleep(delays[n])
            continue
        info.update(ok=False, diag=res.get('diag'), attempts=attempts,
                    msg=f'{NAMES[kind]}：失败 {json.dumps(res, ensure_ascii=False)[:300]}')
        return info
    info['attempts'] = attempts
    if mode == 'dry':
        keys = []
        if res.get('payload'):
            keys = [kv.split('=')[0] for kv in res['payload']['body'].split('&')]
        info.update(server='dry', msg=f'{NAMES[kind]}：干跑通过（拦截到 {len(keys)} 个提交参数）')
        return info

    for _ in range(12):
        time.sleep(5)
        if report_state(jar, kind, day).get('submitted'):
            info.update(server='confirmed', checked_at=bjtime.now().strftime('%H:%M:%S'),
                        msg=f'{NAMES[kind]}：✅ 服务端已确认')
            return info
    info.update(ok=False, server='unconfirmed', msg=f'{NAMES[kind]}：⚠️ 提交后 60 秒未查到，需人工确认')
    return info


def run(jar, day, kinds, commit=False, sub=None):
    return [submit_one(jar, kind, day, commit=commit, sub=sub) for kind in kinds]
