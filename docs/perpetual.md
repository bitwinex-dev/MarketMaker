# USDT 永续做市接口

接入先做三件事。用 `exchangeInfo` 读取合约乘数和价格步长，用序号化深度重建盘口，再用获授权的账户核对持仓和当前委托。**合约下单数量用基础币，原生深度用张数。** 把两者混用会直接改变敞口。

12 月 15 日核对了做市客户端 0.1.6 和合约网关 0.8.52。12 月 17 日合约网关更新至 0.8.56。例子为合成数据，省略无关字段，不代表当前报价或实盘委托。文中可直接运行的命令仅查询公开行情。

## 1. 先选对接口

| 用途 | 接口和约定 |
| --- | --- |
| 内部做市机器人 | 选择 `FX_API=fapi`。服务端适配器把下表的 `/fapi/…` 路径加上内部路由前缀 `/fe-co-api`，使用 API Key 签名。配置由平台维护。 |
| 团队开发和公共行情 | 域名为 `https://api.coinx.one`，直接追加下表中的路径。公网请求不加内部前缀。公开行情匿名可读，交易需独立授权。 |
| 另行开通的专业做市网关 | `/mmapi/v1` 有独立的鉴权、批量报文与断线撤单协议。不要把它的 `contractName`、`volume`、`X-MM-*` 签名头混入 FAPI。普通 FAPI 断线不会自动撤单。 |

现有内部机器人在每轮读取标记价、指数参考价、持仓及存量委托，计算保留、撤单和补单后再查当前委托。指数用于报价参考，标记价用于偏差与时效检查。外部团队可以用 `premiumIndex` 对照两种价格。成交价、指数价、标记价应分开记录。

内部读取 `GET {INDEX}/v1/catalog` 的 `futures[]`。其中 `id`、`name`、`symbol` 分别是合约编号、合约名和指数代码，`multiplier` 为每张基础币量，`pricePrecision` 为价格精度，`minOrderVolume` 与 `maxLimitVolume` 以张计。已明确报告引擎状态且状态非 `running` 的市场会被跳过。用目录中的 `symbol` 请求 `GET {INDEX}/v1/reference?symbol=BTC-USDT`，取精确文本 `text` 与发布时间 `atMs`。两个路径仅限内部服务，参考价返回结构见[现货文档](spot.md)。接入时若目录乘数与 FAPI 的 `contractSize` 不一致，先暂停新报价并核对市场配置。

## 2. 只读起步与盘口同步

```sh
curl -fsS 'https://api.coinx.one/fapi/v1/time'
curl -fsS 'https://api.coinx.one/fapi/v1/exchangeInfo'
curl -fsS 'https://api.coinx.one/fapi/v1/depth?symbol=BTCUSDT&limit=5'
curl -fsS 'https://api.coinx.one/fapi/v1/premiumIndex?symbol=BTCUSDT'
```

以下均为公开 `GET`。时间戳按 UTC 毫秒解析，金额用精确十进制处理。

| 路径 | 参数与返回 |
| --- | --- |
| `/fapi/v1/time` | `serverTime`，签名前用于校时。 |
| `/fapi/v1/exchangeInfo` | 在 `symbols[]` 中按 `symbol` 取 `status`、`contractSize`、`filters[]`、`timeInForce`。只对当前 `TRADING` 合约计划新报价。 |
| `/fapi/v1/depth` | `symbol` 必填，`limit` 默认 100，范围 1–1000。返回 `lastUpdateId`、`bids`、`asks`，档位为价格与基础币数量的字符串二元组。 |
| `/fapi/v1/ticker/bookTicker` | 传 `symbol` 取 `bidPrice`、`bidQty`、`askPrice`、`askQty`、`time`。 |
| `/fapi/v1/premiumIndex` | 传 `symbol` 取 `indexPrice`、`markPrice`、`lastFundingRate`、`nextFundingTime`。用 `/fapi/v1/fundingInfo` 核对周期。 |
| `/fapi/v1/trades`、`/fapi/v1/historicalTrades` | 传 `symbol`，`limit` 默认 500，最大 1000。历史接口可按含起点的 `fromId` 分页。按市场与成交 ID 去重，只反映全市场成交。 |

**维护本地委托簿**请配套使用原生快照和增量，不能把 FAPI 的币量快照与原生张数增量拼在一起。

1. 连接 `wss://ws.coinx.one/fmd/v1/ws`，发文本 JSON `{"method":"SUBSCRIBE","params":["e_btcusdt@depth"],"id":1}`，先缓存增量。
2. 读取 `https://coinx.one/fmd/v1/depth?symbol=e_btcusdt&limit=100`。以快照 `lastUpdateId` 为本地序号，丢掉 `u` 不大于该序号的旧事件。
3. 对后续 `depthUpdate`，要求 `U` 等于本地序号加一，再用 `b`、`a` 覆盖对应价位的**绝对张数**，零量删档。更新本地序号为 `u`，一条事件可覆盖多个序号。
4. 收到 `resync`、序号断裂、数据超时或连接中断时，暂停用该簿报价并重新同步。首次快照不可用时不能按空盘口开单。

公开逐笔成交还可连接 `wss://ws.coinx.one/futures-ws`，发送 `{"event":"sub","params":{"channel":"market_e_btcusdt_trade_ticker","cb_id":"e_btcusdt"}}`。该通道返回 gzip 二进制 JSON，收到应用层 `ping` 时以文本 JSON 回同值 `pong`。深度和个人委托流使用另一套协议。示例中 `E-BTC-USDT` 为内部合约名，`BTCUSDT` 为 FAPI 代码，`e_btcusdt` 为行情通道名。其他品种应按目录核对。

## 3. 签名与权限

需先开通合约账户和相应 API 权限，绑定获准的出口 IP。凭据仅注入受控服务端。不要在 Issue、示例、诊断截图或访问日志中记录 Key、签名、完整查询串和个人流密钥。

- 使用请求头 `X-MBX-APIKEY`。内部适配器对 GET、POST、DELETE 均使用查询参数、空请求体。
- 对业务字段做一次 URL 编码，追加 `recvWindow` 与 `timestamp`。后者是当前 UTC 毫秒，前者默认 5000 毫秒，范围 1–60000。时间戳最多领先服务器 1000 毫秒。
- 令 `qs` 为即将发送的原始查询串，空格编码为 `%20`。计算 `hex(HMAC-SHA256(secret, UTF8(qs)))` 并追加 `&signature=<hex>`。签名不包含 HTTP 方法、路径、问号或 `signature` 本身。签完不再排序、二次编码或改小数格式。
- 签名写请求有防重放。请求超时先查单，禁止自动重新签名再发同一笔下单。客户端默认请求超时 8000 毫秒，和签名有效窗口相互独立。

只读签名示意，时间和签名均为占位值。

```http
GET /fapi/v1/openOrders?symbol=BTCUSDT&recvWindow=5000&timestamp=<utc_ms>&signature=<hex>
X-MBX-APIKEY: <key>
```

离线验签向量使用虚构密钥 `demo-only` 与固定原串 `symbol=BTCUSDT&recvWindow=5000&timestamp=1700000000000`。预期十六进制结果为 `105413db3178fa660a93e1ec4f7589bba9d431178b237fcfb71c51b46b9b3b27`。固定时间只供离线复算。

## 4. 交易、持仓与回查

下列调用均需签名。表内参数不再重复列出签名字段。当前做市适配器提供账户、持仓、当前委托、单笔挂撤、批量挂撤、全撤和设置杠杆。表中的单笔查单、历史订单、校验单和杠杆档位查询供团队额外核对，不代表每轮报价会调用这些接口。

| 方法和路径 | 参数 | 成功结果或用途 |
| --- | --- | --- |
| `GET /fapi/v1/userTrades` | `symbol` 必填；可选 `orderId`、`startTime`、`endTime`、`fromId`、`limit`（默认 500，最大 1000） | 本账户的逐笔成交，按成交 ID 升序。2026-12-17 起提供，见第 5 节。 |
| `GET /fapi/v3/account` | 无 | 核对 `availableBalance`、`totalWalletBalance`、`totalUnrealizedProfit`、`assets[]` 和 `positions[]`。账户权益 `totalMarginBalance` 已含浮盈，不要重复累加。 |
| `GET /fapi/v3/positionRisk` | 推荐传 `symbol` | 按 `positionSide` 分别读取 `positionAmt`、`entryPrice`、`markPrice`、`unRealizedProfit`。仓量换算到整张时取绝对值，方向单独保留。 |
| `GET /fapi/v1/openOrders` | 推荐传 `symbol` | 返回当前委托数组。内部报价只处理普通单，筛掉条件单并核对订单归属。 |
| `POST /fapi/v1/order/test` | 与单笔下单相同 | 普通单通过网关校验返回 `{}`，不进入撮合。不能据此认定保证金充足、真实订单已成交。 |
| `POST /fapi/v1/order` | 下表中的订单字段 | 返回订单对象。普通委托的 `NEW` 回执只代表受理。 |
| `GET /fapi/v1/order` | `symbol` 加 `orderId` 或 `origClientOrderId` | 按原标识查询当前或历史订单，检查 `status`、`executedQty`、`avgPrice`。 |
| `PUT /fapi/v1/order` | `symbol` 加 `orderId` 或 `origClientOrderId`（二选一），`price` 和 `quantity` 至少一个，可选 `newClientOrderId` | 改单，2026-12-17 起提供。一次请求里「校验新单 → 撤旧单 → 挂新单」：新单是一张新委托（新 `orderId`，重新排队），方向、持仓方向和 `timeInForce`（含 `GTX`）沿用旧单；`quantity` 是新总量，实际挂出的是总量减已成交。客户端订单号不会自动带到新单，要用就传 `newClientOrderId`。成功返回新订单并带 `replacedOrderId`。只能改未结束的限价单，否则 `-2013`；校验不过时原单不变；旧单已撤而新单被拒时返回 HTTP 400、`-2022`，带 `cancelledOrderId` 和 `replaceError`。出现超时、断连或未知错误时保持暂停，用新客户端订单号核对委托与成交后再决定下一步。**做市白名单账户（2026-12-18 起）走原位改单**：`orderId` 不变，撮合一步完成改价改量，方向和持仓方向不变，改后重新排队；`quantity` 是新总量，要是整张数并大于已成交量；改完会吃单时普通限价单照常成交、只挂单（`GTX`）被拒；开仓单按新价新量重算冻结保证金，平仓单按新量占用可平量。成功返回这张订单的当前状态并带 `"inPlace": true`；没生效返回 HTTP 400、`-2023`，带 `reason`（如 `would_take`、`not_found`、`changed`），原单一切不变；3 秒内没等到撮合答复返回 HTTP 503、`-2024`，先查订单再决定。原位改单不使用 `newClientOrderId`。名单外的账户仍是撤旧挂新。2026-12-18 线上实测过：开仓单改价改量、只挂单改到卖一价被拒、限价单改到卖一价成交、平仓单改量、改后撤单。 |
| `DELETE /fapi/v1/order` | 同单笔查询 | 仅撤指定订单，撤单响应还需与最终状态核对。 |
| `POST /fapi/v1/batchOrders` | `batchOrders` 为 1–10 个完整订单对象组成的 JSON 数组，序列化后作为一个查询参数编码 | 同序返回订单或错误对象，逐项独立执行。 |
| `DELETE /fapi/v1/batchOrders` | `symbol` 加 `orderIdList` 或 `origClientOrderIdList`，数组长度 1–10 | 逐项处理，保留未返回项和未知项供回查。 |
| `DELETE /fapi/v1/allOpenOrders` | `symbol` 必填 | 适配器全撤入口，影响该账户该品种。不得拿它代替单笔余单清理，调用后按 ID 核对。 |
| `GET /fapi/v1/allOrders` | `symbol` 必填，可传 `startTime`、`endTime`、`orderId`、`limit` | 默认最近 7 天，单次最多 7 天。默认 500，范围 1–1000。按订单号升序、包含起始 ID，下一页从末 ID 加一开始。未触发条件单另查当前委托。 |
| `GET /fapi/v1/leverageBracket`、`POST /fapi/v1/leverage` | 查询档位，调整时传 `symbol` 和整数 `leverage` | 改杠杆会影响账户，须单独获准。有挂单时可能返回 `-4047`，不要为调杠杆自动撤单。 |

### 限价单字段

| 字段 | 类型与校验 |
| --- | --- |
| `symbol` | 字符串，如 `BTCUSDT`。 |
| `side`、`positionSide` | 双向持仓模式必填。开多 `BUY/LONG`，平多 `SELL/LONG`，开空 `SELL/SHORT`，平空 `BUY/SHORT`。不要传 `reduceOnly`，包括字符串 `false`。 |
| `type`、`timeInForce` | 内部常规报价发 `LIMIT` 加 `GTC`，可能立即成交。只挂单须明确选用支持的 `GTX`。另有 `IOC` 和 `FOK`。 |
| `price` | 正十进制字符串，按 `PRICE_FILTER.tickSize` 对齐，检查价格范围和动态标记价保护。 |
| `quantity` | 正十进制字符串，基础币量等于整张数乘 `contractSize`。开仓限价单还要过 `LOT_SIZE`，且 `price × quantity` 达到 `MIN_NOTIONAL.notional`。平仓须有足够的可平持仓。 |
| `newClientOrderId` | 可选，最多 32 个 ASCII 字母、数字或 `._:/-`。建议每个意图生成唯一值并在发送前持久化。内部适配器的常规报价没有自动填该字段，不能假设每一笔都能用客户号回查。 |

例如，假设乘数为 `0.0001`，12 张应传 `quantity=0.0012`。以下为**校验**请求，使用前必须根据当前合约规则重新取值和签名。

```http
POST /fapi/v1/order/test?symbol=BTCUSDT&side=BUY&positionSide=LONG&type=LIMIT&timeInForce=GTC&price=60000&quantity=0.0012&newClientOrderId=demo-01&recvWindow=5000&timestamp=<utc_ms>&signature=<hex>
X-MBX-APIKEY: <key>
```

校验通过仅返回 `{}`。若经批准走实际下单路径，单笔受理回执的主要字段如下。

```json
{"symbol":"BTCUSDT","orderId":3456789012345678901,"clientOrderId":"demo-01","side":"BUY","positionSide":"LONG","type":"LIMIT","timeInForce":"GTC","price":"60000","origQty":"0.0012","executedQty":"0","status":"NEW"}
```

**订单号可能超过 JavaScript 安全整数范围。** 从原始响应无损解码后保存为十进制字符串。先用普通 `JSON.parse` 解析成浮点、再转成字符串会丢失末位。

批量返回即使是 HTTP 200 也可能混有拒单，示意如下。

```json
[{"orderId":3456789012345678901,"status":"NEW"},{"code":-4116,"msg":"ClientOrderId is duplicated."}]
```

第一项已受理，第二项应按原客户号查单。当前机器人遇到部分失败会报告整次调用异常，所以不能根据批量异常断定全部失败，也不能重发整批。

## 5. 撤余单与成交验收

**现行内部吃单余量清理逻辑**仅作用在本次订单。收到可无损保存的正整数订单号后等待约 5 秒，再查该合约的 `openOrders`。同一订单号仍在时才发单笔 `DELETE`。遇到静默窗口顺延，查单或撤单报错时隔约 5 秒重查，含首次最多 3 次。缺少有效 ID 时记录异常并停止自动清理，不能用整市场撤单兜底。上述时间是客户端调度值，不是撤单完成时限。

```http
DELETE /fapi/v1/order?symbol=BTCUSDT&orderId=3456789012345678901&recvWindow=5000&timestamp=<utc_ms>&signature=<hex>
X-MBX-APIKEY: <key>
```

**验收要再看终态。** 即使撤单接口返回 `CANCELED`，仍可能处于撤单受理阶段。用个人流和单笔查询交叉核对。若原量 `0.0012`、累计成交 `0.0004`，则撤单时尚有 `0.0008` 待确认。最终变成 `FILLED` 要按实际成交处理，只有确认 `CANCELED` 或 `EXPIRED` 才能把未成交部分从在途敞口中移除。只看当前委托中查不到此单，无法区分已成交、已撤销和已过期。

- **个人流**用 `X-MBX-APIKEY` 和获准出口 IP 请求 `POST /fapi/v1/listenKey`，无需签名，取返回的 `listenKey` 连接 `wss://ws.coinx.one/futures-user/ws/<listenKey>`。有效期 60 分钟，提前用同一路径 `PUT` 续期，结束用 `DELETE` 关闭。账户冻结、会话撤销或收到 `listenKeyExpired` 时停止依赖旧流。重连后重查挂单、持仓和账户。
- **成交量**以 `ORDER_TRADE_UPDATE` 的 `o.i` 定位订单，`o.X` 为状态，`o.z` 为累计成交基础币量，`o.l` 为本次增量。按合约和订单维护已确认累计量，只累加正差，重复或乱序事件不能重复计量。当前普通委托事件的 `o.t` 可能为 0，`o.m` 也不能可靠归因做市身份。
- **成交笔数**应按逐笔成交记录去重。公开成交代表整个市场，不能归因给单个机器人。报单受理数、委托更新次数和实际成交笔数分别统计。账户逐笔归因用 `GET /fapi/v1/userTrades`（2026-12-17 起，合约网关 `0.8.53`）。

`userTrades` 的用法：

- 不带 `fromId` 时按时间窗取最近的 `limit` 笔，时间窗规则同 `allOrders`：默认最近 7 天，`startTime` 与 `endTime` 相隔超过 7 天返回 `-1127`。带 `fromId` 时从该成交 ID（含）起升序返回，不受时间窗限制，用上一页最后一笔的 `id + 1` 翻页。
- `orderId` 只返回该委托的成交。
- 每行字段：`symbol`、`id`（成交 ID）、`orderId`、`clientOrderId`（下单时没传为空字符串）、`side`、`positionSide`、`price`、`qty`（基础币数量，已乘合约乘数）、`quoteQty`（`price × qty`）、`commission`（本方这一笔付的手续费）、`commissionAsset`、`time`（毫秒，精度到秒）、`buyer`、`maker`。`realizedPnl` 固定为 null，已实现盈亏仍以账户和持仓接口为准。
- 同一账户的两张委托互相成交时返回两行，`id` 相同，`side` 一买一卖。按 `id + side` 去重。
- `orderId` 是 19 位整数，按 JSON 数字返回。用双精度解析的客户端要改用能保留 64 位整数的解析方式。

线上实测样本（2026-12-17，内部做市账户，BTCUSDT）：

```json
{"symbol":"BTCUSDT","id":363473,"orderId":3597166484859600896,"clientOrderId":"","side":"SELL","positionSide":"SHORT","price":"47383","qty":"0.001","quoteQty":"47.383","commission":"0.01184575","commissionAsset":"USDT","realizedPnl":null,"time":1797040246000,"buyer":false,"maker":true}
```

## 6. 限流和故障处置

合约按账户独立计量。下表为 2026-12-15 从运行环境读回的限流档位，实际档位由平台分配，无权从仓库访问权限推断。分钟权重和 10 秒下单额度按令牌桶连续补充，日计数按 UTC 自然日重置。

| 配置档位 | 权重 / 分钟 | 新单 / 10 秒 | 新单 / UTC 日 |
| --- | ---: | ---: | ---: |
| 普通 | 1,200 | 20 | 200,000 |
| 已配置的做市档 | 20,000 | 400 | 2,000,000 |

在单笔订单入口，开仓、平仓、校验和撤单每项请求权重为 1，平仓、校验和撤单不增加新开仓计数。批量逐项计量。观察可用的 `X-LB-USED-WEIGHT-1M`、`X-LB-ORDER-COUNT-10S`、`X-LB-ORDER-COUNT-1D`，批量外层可能没有逐项响应头。额度是请求约束，不能据此推算每秒成交量。

| 返回 | 处理 |
| --- | --- |
| `429 / -1003`、`-1015` 或 `418` | 暂停新增请求，按 `Retry-After` 秒退避。批内错误无等待提示时，按本地限额降速并逐项核对，禁止立即整批重试。 |
| `-2014`、`-2015`、`-1021`、`-1022` | 检查密钥、出口授权、合约账户、时钟与原始签名串，排除写请求重放。 |
| `-4061`、`-1106`、`-1111`、`-1013`、`-4164` | 依次检查持仓方向、多余参数、整张换算、价格和数量过滤器、最小名义额。 |
| `-2019` | 保证金不足。核对可用余额、现有委托占用和仓位要求。暂停增加敞口，禁止自动追加资金或提高杠杆。 |
| `-4105` 或标记价不可用 | 暂停新增风险，检查标记价与时效，不以最新成交价代替标记价。账户读失败也不能记为零仓位。 |
| `-2011`、`-2013`、`-1007` 或连接超时 | 分别表示撤单目标未知、查无此单、执行状态未知等情形。先查原单、当前委托、个人流与持仓。仍无法判断时保留在途敞口并转人工核查。 |
