"""工作流收尾通知：读 cli.py 落下的运行报告，发一封邮件说明这次跑成什么样。

在 workflow 里以 `if: always()` 调用，所以脚本半路崩了也照发——报告缺失就只发已知信息
（工作流名、结论、运行链接），让你知道"这次没跑成，去点链接看日志"。

本地试发（用你自己的 QQ 邮箱和授权码）：
  CX_MAIL_TO=你的邮箱@qq.com CX_SMTP_USER=你的邮箱@qq.com CX_SMTP_PASS=授权码 \
    RUN_STATUS=success python tools/notify_run.py
"""
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from cx import notify  # noqa: E402


def load(path):
    try:
        return json.loads(Path(path).read_text())
    except Exception:
        return None


def main():
    rep = load(notify.report_path())
    status = os.environ.get('RUN_STATUS') or ('success' if (rep or {}).get('ok') else 'failure')
    subject, body = notify.compose(rep, status)
    # 注意：仓库可能是公开的，日志谁都能看。这里绝不打印正文，只报"发没发"
    if not notify.config():
        print('[notify] 没配 CX_MAIL_TO / CX_SMTP_PASS，跳过通知')
        return 0
    return 0 if notify.send(subject, body) else 1


if __name__ == '__main__':
    sys.exit(main())
