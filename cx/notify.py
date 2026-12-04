"""把运行结果发到邮箱：QQ 邮箱的 SMTP 就行，不需要服务器。

配置全来自环境变量，缺任意一项就跳过（本地调试没配也不会报错）：

  CX_MAIL_TO     收件人，多个用英文逗号分隔                 必填
  CX_SMTP_PASS   发信账号的 SMTP 密码（QQ 邮箱填「授权码」）   必填
  CX_SMTP_USER   发信账号，默认取 CX_MAIL_TO 的第一个
  CX_SMTP_HOST   默认 smtp.qq.com
  CX_SMTP_PORT   默认 465（SSL；其他端口走 STARTTLS）
"""
import json
import os
import smtplib
import ssl
import time
from email.headerregistry import Address
from email.message import EmailMessage
from email.utils import formatdate

from . import bjtime

TITLES = {'clockin': '签到', 'reports': '报告', 'selfcheck': '自检', 'status': '状态'}
STATE_WORDS = {'done': '已签到', 'already': '今天已经签过', 'dry': '干跑，没真提交',
               'failed': '提交了但服务端没记上'}


def config():
    to = [x.strip() for x in os.environ.get('CX_MAIL_TO', '').split(',') if x.strip()]
    user = os.environ.get('CX_SMTP_USER', '').strip() or (to[0] if to else '')
    password = os.environ.get('CX_SMTP_PASS', '')
    if not to or not user or not password:
        return None
    return {'to': to, 'user': user, 'password': password,
            'host': os.environ.get('CX_SMTP_HOST', 'smtp.qq.com') or 'smtp.qq.com',
            'port': int(os.environ.get('CX_SMTP_PORT', '465') or 465)}


def report_path():
    """运行报告落盘位置：优先 CX_RUN_REPORT，其次 Actions 的 RUNNER_TEMP（不落进工作区，
    避免被误提交或误打包成 artifact），本地跑就落在当前目录。"""
    return os.environ.get('CX_RUN_REPORT') or os.path.join(
        os.environ.get('RUNNER_TEMP') or '.', 'run_report.json')


def run_url():
    server = os.environ.get('GITHUB_SERVER_URL', 'https://github.com')
    repo = os.environ.get('GITHUB_REPOSITORY', '')
    run_id = os.environ.get('GITHUB_RUN_ID', '')
    return f'{server}/{repo}/actions/runs/{run_id}' if repo and run_id else ''


def send(subject, body, tries=2):
    """发一封纯文本邮件。失败不抛异常：通知出问题不该把主流程炸掉，只在日志里留痕。"""
    c = config()
    if not c:
        print('[notify] 没有 CX_MAIL_TO / CX_SMTP_PASS，跳过通知')
        return False
    msg = EmailMessage()
    msg['Subject'] = subject
    msg['From'] = Address('超级爱实习', addr_spec=c['user'])
    msg['To'] = ', '.join(c['to'])
    msg['Date'] = formatdate(localtime=True)
    msg.set_content(body)

    for i in range(tries):
        try:
            ctx = ssl.create_default_context()
            if c['port'] == 465:
                with smtplib.SMTP_SSL(c['host'], c['port'], timeout=45, context=ctx) as s:
                    s.login(c['user'], c['password'])
                    s.send_message(msg)
            else:
                with smtplib.SMTP(c['host'], c['port'], timeout=45) as s:
                    s.starttls(context=ctx)
                    s.login(c['user'], c['password'])
                    s.send_message(msg)
            # 不打印收件人：日志可能公开（公开仓库的 Actions 日志谁都能看）
            print(f'[notify] 已发送（{len(c["to"])} 个收件人）')
            return True
        except Exception as e:
            print(f'[notify] 第 {i + 1} 次发送失败：{type(e).__name__}: {e}')
            if i + 1 < tries:
                time.sleep(3)
    return False


def _clip(text, n=1500):
    text = str(text or '').strip()
    return text if len(text) <= n else '…' + text[-n:]


def _clockin_lines(ci):
    status = ci.get('status')
    out = [f'状态：{status}（{STATE_WORDS.get(status, status)}）',
           f'服务端签到时间：{ci.get("sclockinTime") or "无"}']
    if ci.get('offset') is not None:
        out.append(f'模拟定位：距考勤点 {ci["offset"]} 米（允许 {ci.get("allow")} 米）')
    if ci.get('submit') is not None:
        out.append(f'提交响应：{_clip(json.dumps(ci["submit"], ensure_ascii=False), 400)}')
    if ci.get('checked_at'):
        out.append(f'回读时间：{ci["checked_at"]}')
    return out


def _report_lines(it):
    mark = '✅' if it.get('ok') else '❌'
    head = f'{mark} {it.get("name") or it.get("kind")}'
    if it.get('period'):
        head += f'（{it["period"]} 第 {it.get("sub")} 篇）'
    if it.get('skipped'):
        head += '（跳过）'
    out = [head, f'  说明：{it.get("msg")}']
    labels = ('收获与感受', '主要工作', '正文')
    for i, t in enumerate(it.get('texts') or []):
        out.append(f'  {labels[min(i, len(labels) - 1)]}：{t}')
    ev = []
    if it.get('http'):
        ev.append(f'页面提交 HTTP {it["http"]}')
    if it.get('toast'):
        ev.append(f'页面提示「{it["toast"]}」')
    if it.get('server') == 'confirmed':
        ev.append('提交后重新拉状态：服务端已有记录')
    elif it.get('server') == 'dry':
        ev.append('干跑：只拦到报文，服务端没收到')
    elif it.get('server') == 'unconfirmed':
        ev.append('提交后重新拉状态：60 秒内没查到，需人工看一眼')
    if ev:
        out.append('  证据：' + '；'.join(ev))
    return out


def _run_time(rep):
    """这趟实际开跑的时刻（北京时间）。主题用它：同一天会跑好几趟，得一眼分开。"""
    at = bjtime.parse(rep.get('started_at'))
    return (at or bjtime.now()).strftime('%Y-%m-%d %H:%M')


def _outcome(rep, ok):
    """主题里的一句话结论，替代原来复用的打卡时间。"""
    if not ok:
        return '失败'
    if rep.get('cmd') == 'clockin':
        return STATE_WORDS.get((rep.get('clockin') or {}).get('status')) or '成功'
    if rep.get('cmd') != 'reports':
        return '成功'
    items = rep.get('reports') or []
    fresh = [it.get('name') or it.get('kind') for it in items if not it.get('skipped')]
    if fresh:
        return '、'.join(fresh) + '已交'
    return '已交过' if items else '无报告可交'


def compose(rep, status='success'):
    """把 cli.py 写下的运行报告揉成一封邮件（主题 + 纯文本正文）。

    主题里的时间是这趟的运行时间，不是打卡时间：之前拿打卡时间当主题，一天几趟
    全叫「08:02」，既分不出是哪一趟，也跟收信时间对不上。
    """
    rep = rep or {}
    cmd = rep.get('cmd') or 'run'
    title = TITLES.get(cmd, cmd)
    ok = bool(rep.get('ok')) and status == 'success'
    day = rep.get('date') or bjtime.today()
    ci = rep.get('clockin') or {}
    # 打卡时间可能叫 sclockinTime（刚签的）也可能叫 time（已签过），报告那趟只在 clockin_today 里
    today = rep.get('clockin_today') or {}
    subject = f'[{title}] {"✅" if ok else "❌"} {_run_time(rep)} {_outcome(rep, ok)}'

    L = [f'结果：{"成功" if ok else "失败"}（工作流结论：{status}）']
    if os.environ.get('GITHUB_WORKFLOW'):
        L.append(f'工作流：{os.environ["GITHUB_WORKFLOW"]}')
    L += [f'模式：{rep.get("mode") or "?"}    日期：{day}',
          f'运行：{run_url() or "（本地运行，没有 Actions 链接）"}']
    if rep.get('session'):
        L.append(f'登录方式：{rep["session"]}')
    if rep.get('started_at') or rep.get('finished_at'):
        L.append('时间：{} → {}（北京时间 UTC+8）'.format(
            bjtime.fmt(rep.get('started_at')) or '?',
            bjtime.fmt(rep.get('finished_at')) or '?'))

    if ci:
        L += ['', '— 签到 —'] + _clockin_lines(ci)
        if ci.get('status') in ('done', 'already'):
            L.append('证据：上面的签到时间是提交后重新 GET /clockin-user/get/stu/{plan}/date 读到的服务端状态，'
                     '不是本地推断。')
    today = rep.get('clockin_today') or {}
    if today and not ci:
        L += ['', '— 今日打卡 —',
              f'状态：{"已签" if today.get("status") == 1 else "未签"}   时间：{today.get("time") or "—"}']

    if rep.get('notes'):
        L += ['', '— 说明 —'] + [f'- {n}' for n in rep['notes']]

    items = rep.get('reports') or []
    if items:
        L += ['', '— 报告 —']
        for it in items:
            L += _report_lines(it)

    if rep.get('error'):
        L += ['', '— 失败详情 —', _clip(rep['error'], 2000)]
    if not rep:
        L += ['', '— 说明 —', '没读到运行报告 run_report.json：脚本可能没跑起来'
                              '（装依赖、启动浏览器时就挂了）。去上面那个运行链接看日志。']
    return subject, '\n'.join(L)
