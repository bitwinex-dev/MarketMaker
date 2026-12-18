# 直接成交（测试期工具）

**只在测试期提供。** 平台在后台有一个总开关，正式上线前关闭；关闭后本页全部接口回 403。请不要让正式策略依赖它。

用途：做市研究需要在指定价格打出一笔成交（刷量、画线），观察它在公开成交、K 线、成交量和最新价上的表现。

## 1. 它实际做了什么

一次调用 = 平台按你给的 `price` 直接记一笔成交：

- **不进撮合，不碰订单簿。** 盘口上的任何挂单都不会被吃掉，价格可以在买一卖一之外。
- **零手续费。**
- **不动余额和持仓。** 成交记在平台登记的两个白名单账户名下（一买一卖），两个账户的余额、持仓都不变。
- 计入公开成交、K 线、24 小时成交量和最新价，推送和查询里与普通成交一样出现。

限制：

- 价格偏离参考价过大时拒绝（`PRICE_TOO_FAR`）。参考价：现货是当前盘口中间价，永续是标记价；上限是平台配置的比例，当前 10%。
- 单独限流：当前每秒 20 笔（按网关进程计），超出回 `RATE_LIMITED`，稍后重试并换新的 `clientTradeId`。
- 成交记在名下的两个账户都必须在白名单里（见第 5 节），否则回 403。
- 永续的最新价会跟着变；最新价是标记价的输入之一，画线时请留意对标记价的影响。
- 这些成交会出现在那两个白名单账户自己的成交记录里（手续费为 0，没有订单号）。

## 2. 接口

地址和签名与[永续接口](perpetual.md)相同（HMAC 查询串签名，`X-MBX-APIKEY`）。现货的直接成交也走这一组地址。

| 接口 | 说明 |
| --- | --- |
| `POST /fapi/v1/print/spot/printTrade` | 现货一笔 |
| `POST /fapi/v1/print/spot/printTrades` | 现货批量 |
| `POST /fapi/v1/print/futures/printTrade` | 永续一笔 |
| `POST /fapi/v1/print/futures/printTrades` | 永续批量 |

需求文档里写的 `/mmapi/v1/spot/printTrade` 等四个路径，对应上表的 `/fapi/v1/print/...`，参数相同。（`.../trade`、`.../trades` 是同一组接口的旧名字，仍然可用。）

单笔参数：

| 参数 | 说明 |
| --- | --- |
| `symbol` | 现货如 `btcusdt`；永续如 `BTCUSDT` |
| `contractName` | 永续可用它代替 `symbol`，如 `E-BTC-USDT` |
| `price` | 十进制字符串，不带符号和指数 |
| `quantity` | 币的数量。永续必须折合整数张 |
| `volume` | 仅永续：整张数，可代替 `quantity` |
| `side` | `BUY` 或 `SELL`，公开成交里显示的主动方向 |
| `clientTradeId` | 1–36 位，`A-Za-z0-9._:/-`。幂等键 |

批量参数：`symbol`（或 `contractName`）和 `trades`。`trades` 是 JSON 数组的字符串，1–50 条，每条含 `price`、`quantity`（或 `volume`）、`side`、`clientTradeId`，同一批内 `clientTradeId` 不能重复。逐条执行，同序返回，一条被拒不影响其他条。

## 3. 应答

单笔成功（HTTP 200）：

```json
{"ok": true, "data": {"tradeId": "38639410", "clientTradeId": "s-1797564352", "symbol": "btcusdt", "price": "44663.98", "quantity": "0.00123", "side": "BUY", "time": 1797564352851}}
```

单笔被拒（HTTP 400；限流为 429）：

```json
{"ok": false, "code": -2010, "msg": "PRICE_TOO_FAR reference 44499.5394687499985168 max 0.1", "data": {"tradeId": null, "clientTradeId": "ff-1797564352", "symbol": "BTCUSDT", "price": "66750.3", "quantity": "0.001", "side": "BUY", "time": 1797564352793}}
```

批量（始终 HTTP 200，逐条看 `ok` 和 `result`）：

```json
{"ok": true, "symbol": "BTCUSDT", "results": [
  {"ok": true, "result": "DONE", "tradeId": "367718", "clientTradeId": "fb1-1797564352", "symbol": "BTCUSDT", "price": "44633.7", "volume": "3", "side": "SELL", "time": 1797564352813},
  {"ok": true, "result": "DONE", "tradeId": "367719", "clientTradeId": "fb2-1797564352", "symbol": "BTCUSDT", "price": "44406.7", "quantity": "0.002", "side": "BUY", "time": 1797564352827}]}
```

按 `volume` 提交的，应答里数量字段也叫 `volume`。

被拒原因（单笔在 `msg`，批量在 `result`）：

| 值 | 含义 |
| --- | --- |
| `PRICE_TOO_FAR reference <参考价> max <比例>` | 价格偏离参考价超过上限 |
| `NO_REFERENCE_PRICE` / `BOOK_UNREADABLE` | 当前读不到参考价，可重试 |
| `RATE_LIMITED` | 超过每秒笔数上限 |
| `QUANTITY_NOT_WHOLE_CONTRACTS` | 永续数量不是整数张 |
| `CORE_REFUSED <原因>` | 交易核心拒绝（如交易对不存在） |

## 4. 幂等

同一把密钥的账户用同一个 `clientTradeId` 再次提交，不会再记成交，返回第一次的结果并带 `"duplicate": true`。被拒的请求也占用这个 `clientTradeId`，重试请换新的。

## 5. 白名单

两层：

1. **谁能调用**：平台在后台维护的内部做市专用 API 名单。不在名单里回 403、`-2015`。
2. **成交记在谁名下**：白名单账户。平台固定一对账户，调用时不用传；这两个账户必须都在白名单里并对该产品、交易对启用。

白名单接口（风控权限的密钥；需求文档里的 `/risk/v1/printTrade/whitelist` 对应这里的路径）：

| 接口 | 说明 |
| --- | --- |
| `GET /fapi/v1/risk/printTrade/whitelist` | 分页列出。可选 `userId`、`product`、`symbol`、`page`、`pageSize` |
| `POST /fapi/v1/risk/printTrade/whitelist` | 新增或更新。`userId`、`product`（`SPOT` / `FUTURES` / `BOTH`），可选 `symbol`（不传 = 该产品全部交易对）、`enabled`（`true` / `false`，默认 `true`） |
| `DELETE /fapi/v1/risk/printTrade/whitelist` | 移除。`userId`、`product`，可选 `symbol` |

```json
{"total": 2, "page": 1, "pageSize": 100, "rows": [
  {"userId": 9000001, "product": "BOTH", "symbol": null, "enabled": true, "updateTime": 1797562557282},
  {"userId": 9000002, "product": "BOTH", "symbol": null, "enabled": true, "updateTime": 1797562557282}]}
```

## 6. 权限与错误

| 情况 | 应答 |
| --- | --- |
| 总开关关闭 | 403，`-2015`，`Direct trades are switched off.` |
| 账户不在调用名单 | 403，`-2015`，`This API key has no direct-trade permission.` |
| 成交账户不在白名单 | 403，`-2015`，`Account <uid> is not on the print whitelist for <产品> <交易对>.` |
| 参数不合法 | 400，`-1130`，`msg` 写明哪个参数 |
| 交易对不存在 | 400，`-1121` |

每次调用平台都留有记录（调用账户、参数、结果、成交号）。

## 7. 线上核对（2026-12-18）

在 BTCUSDT 上用内部做市账户实测：

- 永续和现货在卖一之上、买一之下的价格都记成了成交，出现在公开成交里；永续 1 分钟 K 线的最高、最低和最新价随之变化。
- 两个账户的钱包余额前后不变。
- 重复 `clientTradeId` 返回原结果；偏离 50% 的价格被拒；批量按序返回；`contractName` + `volume` 可用。
- 把一个账户在白名单里停用后调用被拒（403），恢复后可用；白名单新增、删除可用。

2026-12-17 的版本是「两个内部账户经撮合在买一卖一之间真实成交」，已被本页的做法取代。
