# 专用做市网关

团队若要从自己的服务接入批量委托与断线撤单，先向平台确认产品和测试权限。内部机器人用[经典现货](spot.md)与[永续 FAPI](perpetual.md)，该网关是独立的接入选择。**批次返回结构、数量单位、签名都不能跨接口套用。**

2026-12-15 已实测 `GET https://api.coinx.one/mmapi/v1/ping` 返回 `{}`，`GET https://api.coinx.one/mmapi/v1/time` 返回 `serverTime`。以下请求相对 `https://api.coinx.one/mmapi/v1`，私有操作按路由实现和运行配置核对，未做真实委托。

## 鉴权与并发

开通时确认独立账户、交易产品、获准出口、读写权限和额度。生产凭据留在受控的服务端。HTTP 使用 `X-MM-APIKEY`、`X-MM-TS`（UTC 毫秒）、`X-MM-SIGN`，可选 `X-MM-RECV-WINDOW`。默认时间窗 5000 ms，最大 60000 ms。每把 Key 最多 4 个在途 REST 请求和 5 个撤单 WS 会话。批次当前为 1–10 项，[产品限流](runtime.md)另计。

1. 拼接时间戳文本、大写方法、含 `/mmapi/v1` 的原始路径。非空查询串带前导问号，随后紧接原始请求体字节。GET 请求体为空。
2. 仅当显式传入时间窗头时，末尾再接 `&recvWindow=` 与头的原始值。使用 Secret 对以上内容做 HMAC-SHA256，结果用小写十六进制。
3. POST 发送 UTF-8 JSON，字节必须和参与签名时一致。写请求与 WS 握手签名不可重用。重签前先查证上次请求结果，防重放不保证业务幂等。

例如，只读查询在显式带时间窗时，签名前原文如下。时间仅作演示。

```text
1700000000000GET/mmapi/v1/spot/openOrders?symbol=btcusdt&recvWindow=5000
```

## 委托与回查

| 方法与相对路径 | 字段和约束 |
| --- | --- |
| `GET /spot/openOrders` | `symbol=btcusdt`，只转发第 1 页 200 笔。达到页长时不能当作完整集合。 |
| `POST /spot/batchOrders` | `symbol`、`orders[]`。每项含 `side`、`type`、`price`、`volume`。限价类型 1，数量为基础币。 |
| `POST /spot/batchCancel` | `symbol`、`orderIds[]`，每项为原始订单号字符串。 |
| `POST /spot/cancelAll` | `symbol`，影响同账户同交易对的委托。 |
| `GET /futures/openOrders` | `contractName=E-BTC-USDT`。 |
| `POST /futures/batchOrders` | `contractName`、`orders[]`。每项按合约名协议传 `side`、`open`、`positionType`、`type`、`price`、`volume`。数量为**整张数**。 |
| `POST /futures/batchCancel` | `contractName` 和 `orderIds[]`。 |
| `POST /futures/cancelAll` | `contractName`，网关多轮查询并分批撤单，最多 5 轮。返回失败或超时需再查。 |

以下是两种批量**请求体示例**，使用合成价格与数量。实际值须重新核对交易规则，示例未签名。

```json
{"symbol":"btcusdt","orders":[{"side":"BUY","type":1,"price":"40000.00","volume":"0.00100"}]}
```

```json
{"contractName":"E-BTC-USDT","orders":[{"side":"BUY","open":"OPEN","positionType":1,"type":"LIMIT","price":"40000.0","volume":"15"}]}
```

- 当前委托和全撤查看 `result`，批量查看 `results[]`。其中成功对象含 `ok: true` 和 `data`，失败对象含 `ok: false`、`code`、`msg`。超过 15 位的整数可能转为字符串，保留原始精度。
- **现货按子单顺序返回，永续按下游批次返回。** 当前永续每批上限 10 笔，下游也是每组 10 笔，提交多笔可能只得到一个外层结果。继续检查内层数据及委托变化。不能按外层数组长度计成交、按位置盲配子单或用整批重试覆盖失败。
- 请求级错误检查 HTTP 状态及 `code`、`msg`。缺鉴权头 `-2014`，权限或来源 `-2015`，签名或重放 `-1022`，时间窗 `-1021`，参数 `-1102`，批量长度 `-1130`。遇到 `-1003`、`-1015` 或 HTTP 429 时按返回等待并核对额度。

## 两种自动撤单

**REST 倒计时**使用 `POST /countdownCancelAll`。以 Key、产品和品种登记，到期前重新发送以续期。最短 5000 ms，最长 120000 ms，传 0 解登记。合约也用字段 `symbol`，值传合约名。

```json
{"product":"spot","symbol":"btcusdt","countdownTime":10000}
```

**断线撤单**使用 `wss://api.coinx.one/mmapi/v1/ws`，握手查询字段为 `apiKey`、`ts`、`sign`，以及可选 `recvWindow`。签名前原文为时间戳紧接 `GET/mmapi/v1/ws`，显式传窗时追加与 REST 相同的窗口后缀。握手的其他查询字段不拼入签名。URL 携带鉴权数据，须禁止日志和监控记录完整 URL。

```json
{"op":"cod","timeout_s":10,"spot":["btcusdt"],"futures":["E-BTC-USDT"]}
```

`timeout_s` 需显式提供，3–60 秒；登记 1–50 个产品与品种组合。每次成功登记替换之前的集合。收到 `op=cod`、`ok=true` 后检查返回集合，定期发 `{"op":"ping"}` 并观察 `pong`。断开、客户端主动关闭、心跳超时或服务停机都会尝试对登记范围全撤。普通行情 WS 没有这项功能。断线时可能收不到结果，重连后先回查，再恢复报价。不要在共享账户上试验。
