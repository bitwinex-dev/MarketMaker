# 做市专户资金划转

将 **USDT** 在同一专户的现货账户和 U 本位永续账户之间划转。仅限平台已授权资金划转的做市专用 Key，并须从登记的公网出口调用。普通 Key、网页登录会话和专用做市网关的签名都不能用于此接口。该接口不支持跨用户转账、提现或划转 XRP 等基础币。

**接入状态**　2026-12-17 已对照服务端实现并完成离线签名测试，实际开放范围以平台通知为准。先完成[团队只读自检](team-check.md)，再单独确认划转授权。更换 Key 后须重新授权。

## 1. 提交与查单

统一入口 `https://api.coinx.one/sapi/v1/asset/transfer`，两种请求都需 `X-MBX-APIKEY` 请求头。不要附带 Cookie、登录令牌或自定义来源地址。单次参数串含签名不超过 1024 字节，不使用压缩。

| 操作 | 参数位置 | 参数 |
| --- | --- | --- |
| `POST` 提交 | `Content-Type: application/x-www-form-urlencoded` 请求体，URL 不带查询串 | `type`、`asset`、`amount` 及下表 `requestId` 起的四项参数 |
| `GET` 查原单 | URL 查询串，空请求体 | 仅下表 `requestId` 起的四项参数 |

| 参数（前三项仅用于提交） | 约束 |
| --- | --- |
| `type` | `MAIN_UMFUTURE` 现货转永续，`UMFUTURE_MAIN` 永续转现货 |
| `asset` | 固定为 `USDT` |
| `amount` | 单位为 USDT。普通十进制正数字符串，整数最多 12 位，小数最多 16 位，严格大于 `0.000000000000001`。禁止指数、符号和千位分隔符 |
| `requestId` | 必填。16–64 个 ASCII 字母、数字或短横线。每笔业务生成一次，例如 UUID。提交前持久化编号、方向、币种和金额 |
| `timestamp` | 必填。当前 UTC Unix 毫秒整数，每次请求重新生成。须满足 `服务器时间 − recvWindow ≤ timestamp < 服务器时间 + 1000` |
| `recvWindow` | 可选。1–60000 毫秒，默认 5000 |
| `signature` | 必填。最后追加的 64 位十六进制 HMAC-SHA256 签名 |

专户的 `requestId` 一旦与业务绑定就永久保留。用原编号、原方向和原金额重新签名提交时，系统只返回原单状态。改方向或改金额后复用编号会冲突。**一次请求超时，后续只按原编号查单，不能更换编号重发。** 提交和查询都检查签名重放，同一毫秒内相同参数会产生相同的签名。

每个专户每秒最多提交 2 次、查询 10 次。遇到限流按 `Retry-After` 退避，每次查询都需使用新的时间戳和签名。

## 2. 签名

本接口签名包含 HTTP 方法和路径，不能直接复用现货下单的签名。把下面三行用两个 LF 字节（`\n`）连接，末尾无换行。第三行是最终发送的参数原文，去掉 `&signature=...` 且不带 `?`。不传重复字段、多余字段、百分号编码、空格或 JSON。

```text
POST
/sapi/v1/asset/transfer
type=MAIN_UMFUTURE&asset=USDT&amount=10.25&requestId=demo-transfer-0001&timestamp=1700000000000&recvWindow=5000
```

用 Secret 对以上字节计算 HMAC-SHA256，转为小写十六进制后，在原始参数串末尾追加 `&signature=<签名>`。不要再排序、编码或转换金额。查单时重新取当前时间并签名，例如下列合成样本。

```text
GET
/sapi/v1/asset/transfer
requestId=demo-transfer-0001&timestamp=1700000001000&recvWindow=5000
```

[Python 离线示例](../examples/transfer_signing.py)仅生成请求参数，不读取环境凭据、不联网、不发起划转。示范时间戳已过期。在仓库根目录运行 `python3 -B examples/transfer_signing.py` 可核对提交和查询的签名原文。实际接入时，将密钥管理器注入的 Secret 原文字节传给 `signed_params`。POST 将返回的字节原样用作请求体，GET 将字节解码为 ASCII 后拼到 URL 的 `?` 后。日志中屏蔽请求头、签名、完整 URL、请求体和资金信息。

## 3. 查单与对账

HTTP 200 返回单个 JSON 对象，依据 `state` 判断划转结果。下例为合成成功响应。

```json
{
  "requestId": "demo-transfer-0001",
  "found": true,
  "state": "succeeded",
  "transferId": "123",
  "resultCode": "COMPLETED",
  "createdAtMs": 1700000000000,
  "authoritativeNotExecuted": false,
  "type": "MAIN_UMFUTURE",
  "asset": "USDT",
  "amount": "10.25"
}
```

`transferId` 是平台流水号字符串，`createdAtMs` 为 UTC Unix 毫秒，`resultCode` 记录业务结果。未确定的字段可能为 `null`。用精确十进制数核对 `amount`。仅当 `authoritativeNotExecuted=true` 时，平台明确确认原业务没有执行。

| 状态 | 处理 |
| --- | --- |
| `succeeded` | 核对编号、方向、金额和两边余额，再更新策略库存 |
| `pending` | 资金仍在处理中，暂停使用这部分资金，按原编号退避查询 |
| `rejected` | 查 `resultCode`，区分受理前拒绝、失败或已退回，核账后再决定是否发起新业务 |
| `unknown` | 保留原编号。即使 `found=false`，也只能说明当前未查到，不能推断未扣款。持续未知时交平台核查 |

常见 `resultCode` 中，`COMPLETED` 表示双方记账完成，`REFUNDED` 表示现货侧已退回，`FAILED` 表示原操作失败。遇到 `MISMATCH` 立即暂停并联系平台核查。业务拒绝还可能返回数字字符串，如 `10034` 现货余额不足、`105003` 平台转出限额、`105004` 账户累计转出限额、`105005` 超出可转出金额、`105006` 划转被冻结。

划转前后分别读取 `GET /api/v3/account` 的 `balances[]` 中 USDT 的 `free`、`locked`，以及 `GET /fapi/v3/account` 的 `assets[]` 中 USDT 的 `walletBalance`、`availableBalance`。使用各自账户接口的签名。未实现盈亏、挂单占用和保证金会影响可用额度，永续可转出金额以服务端风控结果为准。验收时暂停同一账户的并发资金操作，避免用单次余额变化代替流水核对。

## 4. 错误处理

HTTP 错误返回 `code` 和 `msg`。处理写请求异常时优先查原单。

| HTTP / code | 建议 |
| --- | --- |
| 400 / `-1102` | 核对字段、方向、金额格式和参数位置 |
| 400 / `-1021` | 校准系统时钟与时间窗 |
| 400 / `-1022` | 核对方法、路径、换行和原文字节，排查签名重放 |
| 401 / `-2015` | 核对 Key、固定出口、专项授权及交易权限。提交还需合约账户已开通、可交易、可划转 |
| 409 / `-2010` | 原编号已绑定其他参数，停止提交并核对已存记录 |
| 429 / `-1003` | 降低请求频率，按 `Retry-After: 1` 至少等待 1 秒 |
| 503 / `-1001`、网络超时、响应不可解析 | 暂停重发，按原 `requestId` 查询 |

## 5. 联调验收

1. 从登记的出口发 GET，查询从未使用的合成编号。验证签名通过，返回 `found=false` 和 `state=unknown`。这一步不调用 POST。
2. 在获准的测试环境中，先记录两边余额，再用新编号提交一笔小额现货转永续。用原编号查到 `succeeded` 并核对双方变动，确认只有一个流水号。
3. 另建新编号做等额反向划转并查单。没有其他资金变化时，核对两边余额恢复到测试前。任一笔状态不明就暂停，不能靠反向划转尝试冲正。
