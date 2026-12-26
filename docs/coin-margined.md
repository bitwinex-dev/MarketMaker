# 币本位永续（`/dapi/v1`）

2026-12-26 上架第一张币本位（反向）永续 `BTCUSD_PERP`。它用 BTC 做保证金和结算，接口在 `/dapi/v1`，和 U 本位的 `/fapi/v1` 分开。

## 1. 产品和单位

| 项目 | 值 |
| --- | --- |
| 合约 | `BTCUSD_PERP`（请求里写 `BTCUSD` 也可以，应答一律是 `BTCUSD_PERP`，并带 `pair = BTCUSD`） |
| 面值 | 每张 100 USD |
| 报价 / 保证金 / 结算 | USD / BTC / BTC |
| 数量 | 整数张，不接受小数。所有接口里的数量都是张 |
| 价格步长 | 0.1 USD（以 `exchangeInfo` 为准） |
| 保证金模式 | 逐仓（默认）和全仓，按合约切换，见「保证金模式」 |
| 委托类型 | 只有限价：`GTC`、`IOC`、`FOK`、`GTX`（只挂单） |
| 持仓模式 | 双向，`positionSide` 必填 `LONG` 或 `SHORT` |
| 杠杆 | 1 到 20 的整数；该合约有持仓或未成交委托时不能调 |
| 资金费 | 测试期每小时结算一次 |

金额都是字符串，单位 BTC，最多 16 位小数。一笔成交的 BTC 价值 = 张数 × 100 ÷ 成交价；保证金和手续费向上取整，盈亏向下取整。

未实现盈亏 = 方向 ×（开仓成本 − 张数 × 100 ÷ 标记价），做多方向为 +1、做空为 −1，开仓成本 = 各笔开仓的 张数 × 100 ÷ 成交价 之和。

买入开仓的委托按「委托价 × 0.8」冻结保证金（成交价越低每张占用的 BTC 越多），成交时按成交价转入持仓保证金，多冻的退回。

## 2. 接入

地址、API Key、签名、时间窗、IP 名单、限流都和 `/fapi/v1` 相同（见[永续](perpetual.md)），只是路径换成 `/dapi/v1`。

`/fapi` 不提供这张合约：在 `/fapi` 里写 `BTCUSD`、`BTCUSD_PERP` 一律返回 `-1121`（`data.reason = INVERSE_USE_DAPI`）。风控接口 `/fapi/v1/risk/*`、直接成交 `/fapi/v1/print/*`、冰山单对它同样拒绝。

保证金是合约账户里的 BTC，和 USDT 保证金账户分开，不合计。[资金划转](transfer.md)里的 API 划转目前只支持 USDT；BTC 要在网页的划转里从现货账户划到合约账户，或者请平台代为划入。

## 3. 接口

| 方法和路径 | 说明 |
| --- | --- |
| `GET /dapi/v1/ping`、`/time` | 连通和服务器时间（UTC 毫秒） |
| `GET /dapi/v1/exchangeInfo` | 合约规格：`contractSize`、`quantityUnit`、`marginAsset`、`orderTypes`、`maxLeverage`、价格和数量规则 |
| `GET /dapi/v1/depth` | 盘口，数量是张 |
| `GET /dapi/v1/trades` | 最近成交：`qty` 张，`baseQty` 折合 BTC |
| `GET /dapi/v1/klines` | K 线：第 6 列成交量是张，第 8 列成交额是 BTC |
| `GET /dapi/v1/ticker/24hr` | `volume` 张，`baseVolume` BTC；没有 `quoteVolume` |
| `GET /dapi/v1/premiumIndex`、`/fundingRate`、`/ticker/price` | 标记价、指数价、资金费率、最新价 |
| `POST /dapi/v1/order` | 下限价单。必填 `symbol`、`side`、`positionSide`、`type=LIMIT`、`timeInForce`、`quantity`（张）、`price`；可带 `newClientOrderId` |
| `DELETE /dapi/v1/order` | 撤单，`orderId` 或 `origClientOrderId` |
| `GET /dapi/v1/order`、`/openOrders`、`/allOrders` | 委托查询。`origQty`、`executedQty` 是张，`cumBase` 是已成交部分的 BTC 价值，没有 `cumQuote` |
| `GET /dapi/v1/userTrades` | 本人成交：`qty` 张、`baseQty` BTC，`commission` 是 BTC。`realizedPnl` 为空（和 `/fapi/v1/userTrades` 一样），已实现盈亏看 `income` 的 `REALIZED_PNL` |
| `GET /dapi/v1/positionRisk` | 持仓：`positionAmt` 是带符号的张数（空仓为负），金额都是 BTC |
| `GET /dapi/v1/account`、`/balance` | BTC 保证金账户 |
| `POST /dapi/v1/leverage` | 调整杠杆 |
| `GET /dapi/v1/income` | BTC 账户的资金流水（`REALIZED_PNL`、`FUNDING_FEE`、`COMMISSION`、`TRANSFER` 等） |

平仓：`positionSide=LONG` 的 `SELL` 是平多，`positionSide=SHORT` 的 `BUY` 是平空；不接受 `reduceOnly`。

## 4. 没有的功能

跟踪委托、冰山单、按金额下单、改单（`PUT`）、批量下单、全部撤单、调整逐仓保证金。撤单只能逐张按订单号撤。市价单、条件委托、止盈止损、全仓见后面三节。

## 5. 拒绝码

拒绝时 HTTP 400，`data.reason` 说明是哪一条。

| 情况 | `code` | `data.reason` |
| --- | --- | --- |
| 不认识的委托类型 | -1116 | `INVERSE_ORDER_TYPE` |
| 跟踪委托参数（`activationPrice`、`callbackRate`） | -1106 | `INVERSE_NO_TRAILING_STOP` |
| 普通委托带 `stopPrice`、`closePosition`、`workingType` | -1106 | `NOT_A_CONDITIONAL_ORDER` |
| 带 `icebergQty` | -1106 | `INVERSE_NO_ICEBERG` |
| 按金额下单 | -1106 | `INVERSE_NO_AMOUNT_ORDERS` |
| 带 `reduceOnly`，或 `positionSide` 不是 `LONG` / `SHORT` | -1106 / -4061 | `INVERSE_HEDGE_MODE` |
| 数量不是整数张 | -1111 | `INVERSE_WHOLE_CONTRACTS` |
| 价格不合步长、超出范围或偏离标记价 | -1013 | `PRICE_FILTER`、`PERCENT_PRICE` |
| 张数超出规则 | -1013 | `LOT_SIZE` |
| 杠杆不在 1 到 20 | -4028 | `INVERSE_LEVERAGE_RANGE` |
| 有持仓或未成交委托时调杠杆 | -4047 | `INVERSE_LEVERAGE_LOCKED` |
| 买入开仓时没有新鲜的标记价，或委托价 × 0.8 高于价格带下沿 | -4024 | `INVERSE_NO_PRICE_FLOOR` |
| 有委托 / 有持仓时切保证金模式；已是该模式 | -4047 / -4048；-4046 | |
| 改单 | -4000 | `INVERSE_NO_AMEND` |
| 批量、全部撤单、调整保证金等 | -4000 | `INVERSE_ENDPOINT_NOT_AVAILABLE` |
| 在 `/fapi` 里使用该合约 | -1121 | `INVERSE_USE_DAPI` |

## 6. 个人推送

沿用 `/fapi/v1/listenKey` 的同一条连接。账户更新按保证金币各发一条 `ACCOUNT_UPDATE`：USDT 的一条和以前一样；BTC 的一条 `B` 里只有 `a = "BTC"`、`P` 里只有该合约的持仓。该合约的事件里 `s` 是 `BTCUSD_PERP`，并带 `ma`（保证金币）；`q`、`l`、`z`、`pa` 是张，`n`、`rp` 等金额是 BTC。

## 7. 平台自己的做市

平台在这张合约上跑着一个内部机器人（一个账户双边挂单，另一个账户随机吃单），用的就是上面这组接口。

## 市价单（12 月 26 日起）

`POST /dapi/v1/order` 接受 `type=MARKET`，不带 `price` 和 `timeInForce`。它按「立即成交否则撤销」处理，价格上限（买）或下限（卖）是标记价乘以合约价格带的边界，带内吃不完的部分撤销。应答里 `type` 是 `MARKET`，`price` 是那条保护价。

## 条件委托和止盈止损（12 月 26 日起）

`POST /dapi/v1/order` 的 `type` 还接受四种条件类型，写法和 `/fapi` 相同，数量是整数张：

| `type` | 触发后下的单 | 需要的参数 |
| --- | --- | --- |
| `STOP`、`TAKE_PROFIT` | 限价单 | `stopPrice`、`price`、`quantity`；`timeInForce` 可选，默认 `GTC` |
| `STOP_MARKET`、`TAKE_PROFIT_MARKET` | 市价单 | `stopPrice`，加 `quantity` 或 `closePosition=true` |

- 触发方向：`STOP` 买入在价格涨到 `stopPrice` 及以上时触发，卖出在跌到及以下时触发；`TAKE_PROFIT` 相反。下单时已经满足触发条件的回 `-2021`。
- `workingType`：`CONTRACT_PRICE`（最新成交价，默认）或 `MARK_PRICE`（标记价）。标记价不新鲜时按标记价触发的单不触发，等恢复后再判断。
- `closePosition=true` 只用于平仓方向的 `*_MARKET`，不带 `quantity`，触发时平掉该方向的全部可平张数。没有持仓回 `-2022`。
- 开仓和平仓都可以挂条件委托，方向仍由 `side` + `positionSide` 决定。平仓方向的条件委托要求当时有持仓，数量不能超过可平张数；持仓没了，它跟着撤销。
- 条件委托在等待期间不冻结保证金。触发后下的单和普通委托一样过全部检查（保证金、价格带、整数张）；被拒时该条件委托结束，不重试。
- 触发后的市价单是「立即成交否则撤销」的限价委托，价格取当时的标记价乘以价格带边界，和直接下市价单相同。
- 应答和列表里的 `orderId` 从 8000000000000000000 起，和普通委托号不重叠；`origQty` 是张，`closePosition=true` 的为 `0`。
- 每个账户每张合约最多 200 条等待中的条件委托，等待 14 天后过期。

开仓的 `LIMIT`、`MARKET` 委托可以附带止盈止损：`tpStopPrice`、`slStopPrice`（给一个或两个），`tpOrderType`（`TAKE_PROFIT_MARKET` 默认，或 `TAKE_PROFIT` 加 `tpPrice`），`slOrderType`（`STOP_MARKET` 默认，或 `STOP` 加 `slPrice`），`tpslWorkingType`。止盈价必须在委托价（市价单按标记价）的盈利一侧，止损价在亏损一侧，否则回 `-2021`，委托不下。附带的两条在入场委托有成交之前只是登记（列表里在入场委托的 `attachedOrders` 里，`otoPending` 为 `true`），有成交后才成为等待中的条件委托；入场委托没成交就撤销，它们一起撤销。应答的 `attachedOrders` 每条或者是一张条件委托，或者是 `{leg, status: "REJECTED", code, msg}`（入场委托已经下了）。

查询和撤销：

- `GET /dapi/v1/openOrders` 在普通委托之后列出等待中的条件委托。
- `GET /dapi/v1/order` 带条件委托的 `orderId`：只在等待期间查得到；触发、撤销或过期后回 `-2013`，触发后下的那张单有自己的委托号。
- `DELETE /dapi/v1/order` 带条件委托的 `orderId` 或它的 `origClientOrderId`。

没有的：跟踪委托（`TRAILING_STOP_MARKET`、`activationPrice`、`callbackRate`，原因 `INVERSE_NO_TRAILING_STOP`），U 本位也没有。普通委托带 `stopPrice`、`closePosition`、`workingType` 回 `-1106`（`NOT_A_CONDITIONAL_ORDER`）；条件委托带止盈止损参数回 `-1106`（`TP_SL_ON_A_CONDITIONAL_ORDER`）。

## 保证金模式（12 月 26 日起）

每个用户在每张币本位合约上有一个保证金模式：逐仓（默认）或全仓。同一合约上多仓和空仓用同一个模式。

| 接口 | 说明 |
| --- | --- |
| `POST /dapi/v1/marginType` | 参数 `symbol`、`marginType`（`ISOLATED` 或 `CROSSED`）。成功返回 `{"code":200,"msg":"success"}` |

- 只有在该合约上没有持仓、没有未完成委托时才能切换：有委托 -4047，有持仓 -4048；已经是这个模式 -4046。
- 当前模式看 `GET /dapi/v1/positionRisk` 每行的 `marginType`（`isolated` / `cross`）。

全仓的规则（和 U 本位全仓同一套，金额都是 BTC）：

- 委托保证金照常冻结（买入开仓按「限价 × 0.8」）。成交后冻结全部退回余额，持仓本身不单独占用保证金，手续费从余额扣。
- 开仓时余额除了本单的冻结，还要盖得住该币种下所有全仓持仓的起始保证金（按开仓均价，向上取整）加已实现亏损和按标记价的浮亏，不够返回 `ORDER_ACCOUNT_ENOUGH`。
- 强平看整个 BTC 合约账户：余额加全部全仓持仓的浮动盈亏，对全部全仓持仓的维持保证金。`liquidationPrice` 是这张合约的标记价到哪里会触发（同一合约的多空两条腿一起动，别的合约按当前标记价不动）；余额盖得住全部亏损时给 0。
- 强平时撤掉该用户在同一保证金币种的全部合约上的未完成委托（逐仓只撤该合约的平仓单）。
- 逐仓持仓的保证金在持仓里，不参与全仓的计算。
