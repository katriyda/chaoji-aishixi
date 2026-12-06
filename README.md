# 超级爱实习

实习平台（移动端 H5「我的实习」）的自动化工具：**签到 + 日报 / 周报 / 月报 / 总结**，
全部在 GitHub Actions 上跑，不需要自备服务器。

> 只用于自己的账号。它替你点按钮，但**写什么内容、是否提交，责任在你**——
> 实习记录属于学业材料，学校通常要求如实填写。作者不对使用后果负责。

## 能做什么

| 功能 | 触发 | 说明 |
| --- | --- | --- |
| 签到 | 工作日（周一~周六，法定节假日除外）上午（默认 08:00，抖动 ±20 分钟） | 按真机 H5 节奏：先轮询距离再提交，已签则跳过 |
| 日报 | 工作日傍晚（默认 17:45，抖动 ±30 分钟） | 正文按日期从正文库取 |
| 周报 | 周期最后一个工作日（周日结束的周期在周六交） | 按周批次自动定位篇次 |
| 月报 | 周期最后一个工作日（周日结束的周期在周六交） | 同上 |
| 总结 | 实习结束日 | 一次 |

报告提交走的是平台真实的表单页：脚本在 Actions 里启动一个 headless Chromium，
由页面自己算字段加密、带上预填参数提交，因此和人工点提交没有差别。

## 快速开始

1. **Fork / clone 本仓库**（建议先 fork 成自己的，再按需改）。
2. 在 `Settings → Secrets and variables → Actions` 里添加下表的 **Secrets**。
3. 添加仓库 **Variable** `CX_ARMED = 1`（这是总开关：没有它，定时任务不会真跑）。
4. 到 `Actions` 页手动跑一次 **自检**，确认 `session: alive`、`content_days` 正常。
5. 手动跑 **报告（下班后）**，`mode` 选 `dry`：它只填表并拦截提交，不会打扰服务端。
6. 确认无误后保持 `CX_ARMED=1`，定时任务按 cron 自动执行。

## 需要的 Secrets

| Secret | 必填 | 说明 |
| --- | --- | --- |
| `CX_UNAME` | ✅ | 账号（学号/手机号） |
| `CX_PASSWORD` | ✅ | 密码 |
| `CX_FID` | ✅ | 机构 id（登录页可见，形如 32223） |
| `CX_PLAN` | ✅ | 实习计划 id（从实习页地址取） |
| `CX_PUID` | ✅ | 用户 puid |
| `CX_PLAN_USER` | ✅ | 计划内档案 id（planUserId） |
| `CX_CONTENT_KEY` | ✅ | 解密 `content/library.enc.json` 的 AES-256 密钥（见下） |
| `CX_UA_WEBVIEW` | 建议 | WebView 的 User-Agent（不带就用通用 Android UA） |
| `CX_UA_DALVIK` | 可选 | App 原生请求 UA |
| `CX_HDDINFO` | 建议 | 设备指纹，用于免密续期 |
| `CX_COOKIE_ORDER` | 可选 | 真机 Cookie 发送顺序（逗号分隔） |
| `CX_INF_ENC_TOKEN` / `CX_INF_ENC_KEY` | 可选 | App 原生接口签名密钥 |
| `CX_CONTENT_B64` | 可选 | 若不想在仓库里放任何密文：gzip+base64 的正文库明文 |
| `CX_SESSION_B64` | 建议 | 本机 `session.json` 的 base64（`python tools/pack_session.py`），让 CI 直接带登录态启动 |
| `CX_MAIL_TO` | 建议 | 接收运行结果的邮箱，多个用逗号分隔（见下「运行通知」） |
| `CX_SMTP_USER` | 建议 | 发信邮箱，一般同 `CX_MAIL_TO` |
| `CX_SMTP_PASS` | 建议 | 发信邮箱的 SMTP 密码；QQ 邮箱填「授权码」，不是登录密码 |

## 运行通知：每次跑完给你发邮件

签到和报告每跑一次（成功、失败、干跑都算）都会发一封邮件，里面有：

- 结果和工作流链接（点进去能看完整日志）；
- 签到：服务端记下的签到时间、模拟定位离考勤点多远、提交返回了什么；
- 报告：交了哪一篇（周报/月报带周期和篇次）、**实际提交的正文全文**、页面回执
  （HTTP 状态 + 页面提示）、提交后重新拉状态确认"服务端已有记录"。

主题统一是 `[签到] ✅ 2026-12-04 19:00 无报告可交` 这种形状：**时间是这趟的运行时间
（北京时间），后面的一句话是这趟干了什么**——`已签到` / `今天已经签过` / `干跑，没真提交` /
`日报已交` / `无报告可交` / `失败`。同一天跑几趟，靠运行时间就能分清是哪一趟，也能跟收信时间对上。
正文里的时间戳同样按北京时间（UTC+8）显示，CI 机器跑在 UTC 也不会差 8 小时。

这些是提交后从服务端重新读回来的状态，不是脚本自己的推断，可以当凭证留档。

### 为什么时间点靠谱

GitHub 自带的 `schedule` 经常迟到几个小时——12-04 那次 17:47 的报告任务被拖到 15:12 才跑，
日报就提前交了上去。所以：

- 真正守时的是「心跳」工作流（`tools/pulse.py`）：每趟活 5h40m，先排下一趟，再在 08:02 / 17:47
  前后按北京时间派发签到和报告，同一时点派发过就不再派（查运行记录，不靠跨趟记忆）；
- 单休：周日整天不跑。心跳的 cron 仍天天触发（链条不能断），但周日不派发签到/报告，
  两个业务工作流的 cron 也只排周一~周六，`slot_guard.py` 再把迟到的周日触发拦一次；
- 两个业务工作流保留 `schedule` 当兜底，但窗口外的 schedule 触发会被 `tools/slot_guard.py`
  整趟跳过：不签到、不交报告、也不发邮件，免得"迟到的任务"变成"提前交的报告"。

### 配置（QQ 邮箱为例）

1. 进 QQ 邮箱 → 设置 → 账号 → 开启「POP3/SMTP 服务」，按提示拿到 **授权码**（16 位，只显示一次）。
2. 仓库 → Settings → Secrets and variables → Actions，加三个 Secret：
   - `CX_MAIL_TO`：你的 QQ 邮箱
   - `CX_SMTP_USER`：同一个邮箱
   - `CX_SMTP_PASS`：上一步的授权码
3. 想直接在**微信**里收：QQ 邮箱 → 设置 → 提醒服务 → 开启「微信提醒」，之后微信的
   「QQ邮箱提醒」会同步推送新邮件，不用装邮箱 App。

不发信也能跑：没配这三个 Secret，通知步骤会打印"跳过"然后正常退出。
换别的邮箱就加 `CX_SMTP_HOST` / `CX_SMTP_PORT`（默认 `smtp.qq.com:465`，非 465 走 STARTTLS）。

本地试发：

```bash
CX_MAIL_TO=你的邮箱@qq.com CX_SMTP_USER=你的邮箱@qq.com CX_SMTP_PASS=授权码 \
  RUN_STATUS=success python tools/notify_run.py
```

`cli.py` 每次运行都会写一份运行报告，通知步骤读它；本地落在当前目录，
Actions 里落在 `RUNNER_TEMP`（不进工作区，不会被误提交或打包成 artifact）。

### 隐私

- 邮件里有个人信息：签到时间、定位、日报正文、单位名称。只发到你自己的邮箱，别往群里或公开仓库转。
- **公开仓库的 Actions 日志和运行链接是任何人都能看的**。所以日志里只留状态骨架：
  通知步骤只报"发没发、几个收件人"，不打印正文和收件人；`status` 输出走
  `cx/logsafe.py` 脱敏——时间只到日期，表单链接去掉查询参数（里面有签名），
  账号/计划/用户 id 一律打码；报告只打印"成没成"，正文和页面原文只进邮件；
  失败也只说一句话，完整 traceback 随邮件走。
- 介意的话把仓库设为 Private，日志和运行记录就一起变私有。
- 邮箱账号和授权码只放在 Secrets 里，代码和日志都不出现；GitHub 会自动把 Secret 值替换成 `***`。

## 正文库：仓库里只有密文

`content/library.enc.json` 是 AES-256-GCM 的密文，密钥在 `CX_CONTENT_KEY`，
所以正文（含单位、工作内容）不会以明文出现在公开仓库里。

自己准备正文库：

```bash
# 明文结构：{"days": {"2026-11-27": {"experience": "...", "report": "..."}},
#            "extra": {"week": {"1": {...}}, "month": {"1": {...}}, "summary": {"content": "..."}}}
export CX_CONTENT_KEY=$(python tools/pack_content.py --days my_days.json --extra my_extra.json)
# 第一条输出是密钥 -> 存进 Secret CX_CONTENT_KEY；content/library.enc.json 可以直接提交

# 完全不想在仓库放密文的话：
python tools/pack_content.py --days my_days.json --extra my_extra.json --b64   # 输出给 CX_CONTENT_B64
```

没有正文库也能跑：会回落到 `content/templates.json` 里的通用模板（明显是占位文案，建议替换）。

## 定时与随机化

GitHub 的 cron 只支持 UTC 且不保证准时，所以：

- `clockin.yml`：`2 0 * * *`（08:02 CST）主触发，`47 0 * * *` 备份；脚本内再随机等 0–20 分钟。
- `reports.yml`：`47 9 * * *`（17:47 CST）主触发，`33 10 * * *` 备份；脚本内随机等 0–30 分钟。
- cron 每天都排，是不是工作日交给 `cx/workdays.py` 判断：周一~周六上班，周日和法定节假日跳过，
  调休补班的 2 月 14 日照常跑。签到、日报、心跳派发、守时闸门都走这一份日历。
- 实习期 2026-11-27 ~ 2027-05-31 共 186 天，其中工作日 144 天、休息 42 天（周日 22 天 + 春节 9 天 + 劳动节 5 天 + 元旦 3 天 + 清明 3 天）。
- 周报/月报不看单日休息：各自在"周期内最后一个工作日"交，春节那两期的到期日因此落在 2/4（周四）和 2/14（补班周日）。

两个脚本都是幂等的：已签/已交会直接跳过，所以备份触发不会重复提交。
想改时间就改 cron（记得换算成 UTC），抖动范围用 `--jitter-max` 调。

## 登录态怎么保持

空 Cookie 直接打 `userLogin.do`（只带 puid + 设备指纹）服务端会返回 `cookieStatus: lost`
——设备指纹本身不是凭据。所以仓库的做法是：

1. 每次运行前从 Actions cache 恢复 `.state/session.enc`（AES-256-GCM 加密，密钥在 `CX_STATE_KEY`）；
2. 解出来的 Cookie 还在就直接用，**不需要密码登录**；
3. Cookie 过期了才先用 puid+hddInfo 做静默续期，再不行才用 `CX_UNAME`/`CX_PASSWORD` 登录；
4. 运行结束重新加密写回缓存，供下一次用。

第一次运行没有缓存时，可以从 Secret `CX_SESSION_B64` 导入一份现成登录态
（`python tools/pack_session.py` 生成），这样连第一次都不用输密码。

## 目录

```
cx/            核心库（会话、签名、签到、报告、正文、浏览器桥）
assets/        在 Chromium 里填表并提交的脚本
content/       正文库（密文）+ 通用模板
cli.py         命令行入口
tools/         打包正文库的工具
.github/       三个工作流：签到 / 报告 / 安全
```

## 风险提示

- Actions 的出口 IP 在海外，登录和签到会显示异地；平台的考勤点比对、风控策略都可能因此有反应。
- 每次运行都会重新登录，频繁的新 IP 登录有可能触发验证码或临时限制。
- 请务必让正文内容与你实际做的事情相符；虚构实习记录在多数学校属于学术不端。
- 出问题请先看 Actions 日志和自动开的 issue；把 `CX_ARMED` 删掉就能随时停。

## License

MIT
