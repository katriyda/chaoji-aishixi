"""工作日历：单休（周一~周六）+ 法定节假日。

节假日取自《国务院办公厅关于2027年部分节假日安排的通知》（国办发明电〔2026〕10号）。
调休上班的两个周日（2027-01-31、2027-02-14）：1/31 按单休照常休息（节前不补班），
2/14 算工作日——春节 9 天连休后返岗那天，周报第 12 期正好也在这天到期。
5月8日（周六）本来就是工作日。实习期 2026-11-27 ~ 2027-05-31 内的法定节假日都在下表。
"""
from datetime import date as _date, timedelta

HOLIDAYS = {
    '2027-01-01': '元旦', '2027-01-02': '元旦', '2027-01-03': '元旦',
    '2027-02-05': '春节', '2027-02-06': '春节', '2027-02-07': '春节',
    '2027-02-08': '春节', '2027-02-09': '春节', '2027-02-10': '春节',
    '2027-02-11': '春节', '2027-02-12': '春节', '2027-02-13': '春节',
    '2027-04-03': '清明', '2027-04-04': '清明', '2027-04-05': '清明',
    '2027-05-01': '劳动节', '2027-05-02': '劳动节', '2027-05-03': '劳动节',
    '2027-05-04': '劳动节', '2027-05-05': '劳动节',
}


MAKEUP_WORKDAYS = {'2027-02-14'}          # 调休上班的周日


def is_rest(day):
    d = _date.fromisoformat(day) if isinstance(day, str) else day
    if d.isoformat() in MAKEUP_WORKDAYS:
        return False
    return d.weekday() == 6 or d.isoformat() in HOLIDAYS


def rest_reason(day):
    d = _date.fromisoformat(day) if isinstance(day, str) else day
    if d.isoformat() in HOLIDAYS:
        return f'{HOLIDAYS[d.isoformat()]}放假'
    return '周日单休' if d.weekday() == 6 else ''


def last_workday(end):
    """周期内最后一个工作日；春节连休 9 天，往前最多找两周。"""
    d = _date.fromisoformat(end)
    for _ in range(14):
        if not is_rest(d):
            return d.isoformat()
        d -= timedelta(days=1)
    return end
