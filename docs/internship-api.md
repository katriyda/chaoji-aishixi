# 实习平台接口速查

全部为 `http://sx.chaoxing.com` 下的路径（`CP = /internship`）。需要登录态 Cookie，
H5 侧请求用 WebView UA + `X-Requested-With`，Referer 用对应页面地址。

## 状态与基础信息

| 用途 | 方法与路径 |
| --- | --- |
| 今日签到状态 | `GET /internship/clockin-user/get/stu/{planId}/date?date=YYYY-MM-DD` |
| 签到统计 | `GET /internship/clockin-user/stu-detail-top/{planId}?cxid={puid}` |
| 签到记录 | `GET /internship/clockin-user/list/range/stu/{planId}?st=&et=` |
| 距离校验 | `GET /internship/clockin-user/get/distance?lat1&lng1&lat2&lng2` |
| 我的档案 | `GET /internship/planUser/getDataById?planId=&planUserId=` |
| 计划信息 | `GET /internship/dgsxpc/{planId}?realSxDay=1` |
| 报告配置 | `GET /internship/pcmajor/{planId}` |
| 成绩 | `GET /internship/score/getStudentScore?pcid=&uid=` |
| 申请入口 | `GET /internship/planUser/getApplyFormsInfo?planId=&planUserId=` |

## 签到提交

`POST /internship/clockin-user/stu/addclockinOnceInDay/{puid}?salt&inir=0&geolocation=lng,lat&changeLocation=lng,lat&addrId=`

body（表单编码）：`id`、`type=0`、`recruitId`、`pcid`、`pcmajorid`、`address`、`allowOffset`、
`statusName=签到` 等。`salt/addrId/location/workAddress` 从签到页 HTML 里取。

## 报告状态

| 类型 | 接口 |
| --- | --- |
| 日报 | `GET /internship/stu/stunews/get/{planId}/date?date=` → `data: true/false` |
| 周/月报 | `GET /internship/stu/stunews/list-date-rander/{planId}/{puid}/{0|1}?a=1` |
| 总结 | `GET /internship/summary/getFormApplyOrViewUrl?pcid=&userId=&isTeacher=false` |

`list-date-rander` 返回 `dates`（批次起止与第几周/月）、`stunews`（已交记录）、`rate`（每期篇数）。

## 报告提交

| 类型 | 取表单地址 |
| --- | --- |
| 日报 | `GET /internship/stu/stunews/get-form-apply-url?type=2&sCxid=&pcid=&date=` |
| 周报 | `GET /internship/stu/stunews/get-form-apply-url?type=0&...&newspaperid=&newspaperSubId=` |
| 月报 | `GET /internship/stu/stunews/get-form-apply-url?type=1&...&newspaperid=&newspaperSubId=` |
| 总结 | `GET /internship/summary/getFormApplyOrViewUrl?...`（`data.url`） |

拿到的是 `office.chaoxing.com` 的表单页，打开时必须追加：

- `pc_slide=false`；
- `precast=<URL 编码的 JSON>`：`{"data":[{"alias":"teacher","val":[{"puid":..,"uname":".."}],"compt":"contact"}, …]}`
  用来预填指导教师、批次、计划名、院系班级、学号。**不传会导致审批人为空、无法提交。**

表单页内的两个关键请求：

- 表单结构：`GET https://office.chaoxing.com/data/approve/apps/forms/fore/user/verify/info?...`
- 提交：`POST https://office.chaoxing.com/data/approve/apps/forms/fore/user/save`
  （`formData` 为空，字段值在页面端加密的 `formIdValueData` 里，唯一键在 `uniqueCondition`）

因此提交动作交给真实浏览器执行，不手搓加密体。

## 审核状态回读

日报/周报/月报交完后，`list-date-rander` 的 `stunews[].aduitstatus` 会变成 1（通过）/ 2（待批）/ -1（不通过）；
日报也可以用 `stu/stunews/get/{planId}/date` 判断当天是否已交。
