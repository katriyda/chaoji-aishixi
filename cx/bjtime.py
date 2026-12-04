"""北京时间。

CI 的机器跑在 UTC，`time.strftime` 拿到的是 UTC：邮件里写 11:00，实际是 19:00，
跟收信时间对不上。日期同理，00:00~08:00 这段会差一天。

服务端返回的时间（签到时间、打卡时间）本来就是北京时间，没有时区标记，按北京时间读。
"""
from datetime import datetime, timedelta, timezone

TZ = timezone(timedelta(hours=8))


def now():
    return datetime.now(TZ)


def today():
    return now().strftime('%Y-%m-%d')


def stamp():
    return now().strftime('%Y-%m-%dT%H:%M:%S%z')


def parse(ts):
    """带时区的换算成北京时间，裸时间当作已经是北京时间，认不出来返回 None。"""
    s = str(ts or '').strip().replace('T', ' ')
    for fmt in ('%Y-%m-%d %H:%M:%S%z', '%Y-%m-%d %H:%M:%S'):
        try:
            dt = datetime.strptime(s, fmt)
        except ValueError:
            continue
        return dt.astimezone(TZ) if dt.tzinfo else dt.replace(tzinfo=TZ)
    return None


def fmt(ts, pattern='%Y-%m-%d %H:%M:%S'):
    dt = parse(ts)
    return dt.strftime(pattern) if dt else str(ts or '')
