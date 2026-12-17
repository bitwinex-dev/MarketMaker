# 现货做市接口

内部机器人通过指数服务取交易对和参考价，通过经典现货 API 管理本账户委托。下文依据 2026-12-15 运行版本和调用双方的实现核对，涉及做市程序 `0.1.6`、User API `0.1.80` 和指数服务 `0.5.15`。2026-12-17 的 User API 已更新至 `0.1.84`，见第 3 节。示例为离线合成数据，未用真实账户下单。

**访问范围**　公开阅读不授予交易权限。下文的 `{INDEX}` 和 `{SPOT}` 由平台在受控环境单独提供，后者已含 `/exchange-open-api` 前缀。不要拼到公网域名。外部做市网关、公开交易 API v3 各有独立接入规范，签名不可复用，API Key 可用范围以实际授权为准。

## 1. 先核对市场和单位

无需凭证即可从公网读取交易对规则和盘口，以下两条命令只读。

```sh
curl -fsS 'https://api.coinx.one/api/v3/exchangeInfo?symbol=BTCUSDT'
curl -fsS 'https://api.coinx.one/api/v3/depth?symbol=BTCUSDT&limit=5'
```

读取 `symbols[].status` 和 `filters[]`。按 `PRICE_FILTER.tickSize`、`LOT_SIZE.stepSize` 对齐价格和数量，舍入后重新校验数量上下限、名义金额及价格带。精度位数不能替代步长。盘口 `bids`、`asks` 的每一档为 `["价格","基础币数量"]`。公共盘口含全市场委托，不能据此判断自己的订单是否成交。

| 用途 | 仅限内部的读接口 | 客户端关心的字段 |
| --- | --- | --- |
| 首次加载市场目录 | `GET {INDEX}/v1/catalog` | `gen` 为配置代次，`atMs` 为快照时间，`spot[]` 为开放的现货市场，`mm` 提供分市场参数。当前机器人仅选 USDT 计价且启用的市场。 |
| 等待配置变化 | `GET {INDEX}/v1/catalog?since=42&wait_ms=25000` | 把 42 换成上次的 `gen`。默认等待 25 秒，最多 30 秒。超时也返回当前目录，代次相同不代表故障。503 时保留上次有效目录，首次无有效目录不得启动报价。 |
| 取参考价 | `GET {INDEX}/v1/reference?symbol=BTC-USDT` | 也可按 `asset=btc` 查询。直接返回 JSON 对象。未发布时 HTTP 404，不得用零值代替。 |

目录行的 `symbol` 为 `btcusdt`，`base`、`quote` 标识币种，`pricePrecision`、`volumePrecision` 为整数位数，`openPrice`、`limitVolumeMin`、`limitPriceMin` 为十进制文本，允许缺值。倍数币种按挂牌单位计价，不能把单个原始代币的价格直接用作整份挂牌单位的报价。

参考价响应示例

```json
{"asset":"btc","symbol":"BTC-USDT","market":"crypto","price":60000.5,"text":"60000.5","atMs":1700000000000,"ageMs":230,"session":"24x7","used":["source-a","source-b"],"clamped":false}
```

`price` 为 JSON 数字，精确计算用 `text`。`atMs` 为发布时间，`ageMs` 为服务端计算的数据年龄，单位均为毫秒。`session`、`used`、`clamped` 分别表示交易时段、参与计算的来源和是否触发限幅，允许为 null。以本地校准时钟和 `atMs` 再判断时效。当前实现可沿用仍有效的上次参考价，超过市场的 `STALE_MS` 后停止新报价并尝试撤回原有报价。

## 2. 经典现货签名

以下接口均需要已授权的 API Key 和获准的调用来源，GET 使用查询串，POST 使用 `application/x-www-form-urlencoded`。请求附加 `api_key`、`time` 和 `sign`。时间取 Unix 毫秒整数字符串，服务端接受范围为当前时间前 60 秒至后 5 秒。各字段只传一次。

1. 只传该接口声明的参数。剔除 `sign` 和空值，将剩余字段按键名升序排列，区分大小写。
2. 逐项拼接原始键名和值，不加分隔符，末尾追加 Secret。取 UTF-8 内容的 MD5 小写十六进制摘要作为 `sign`。这是现有兼容协议，仅用于受控接入。
3. 签名后再按表单规则编码。十进制文本保留原有末尾零，整数字段不加前导零。禁止在日志、截图或 Issue 中附签名串、请求全 URL 或真实凭证。

离线校验向量使用虚构的 `api_key=demo` 和 Secret `demo-only`。以下时间只供复算，不能用于真实请求。

```text
api_keydemopage1pageSize200symbolbtcusdttime1700000000000demo-only
MD5 = c43845929bd0a671492037f595928464
```

## 3. 交易接口一览

下表均相对于 `{SPOT}`，省略上述公共签名字段。权重按现货服务规则列出。成功要求 HTTP 成功且 `String(code) === "0"`，响应中的 `msg`、`message`、`data` 都可能为 null。

| 方法与路径 | 业务参数 | 成功结果 | 权重 |
| --- | --- | --- | ---: |
| `GET /api/user/account` | 无 | `data.coin_list[]`，按币种读可用及冻结 | 1 |
| `GET /api/v2/new_order` | `symbol` 必填，`page`、`pageSize` 为可选正整数，每页最多 1000 条 | `data.resultList`，按订单 ID 倒序，每行带 `client_order_id`；`data.count` 为该交易对当前委托总数 | 3 |
| `POST /api/create_order` | `symbol`、`side`、`type`、`volume`，限价必填 `price`；可选 `clientOrderId`、`timeInForce`、`postOnly` | `data.order_id` 为整数，仅表示受理；`data.client_order_id` 为所传客户端订单号，未传为 null | 1 |
| `POST /api/cancel_order` | `symbol` 必填；`order_id` 与 `client_order_id` 二选一，同时传被拒 | `data: null`，需回查 | 1 |
| `POST /api/cancel_order_all` | `symbol` 必填 | `data: null`，需逐笔核对 | 1 |

### 余额与当前委托

`coin_list[]` 中 `coin` 为小写币种代码，`normal` 为可用，`locked` 为冻结，`btcValuatin` 为 BTC 折算值，均为字符串。报价预算用对应币种的 `normal`，不要用总资产折算字段 `total_asset`。查询失败时不能把余额当零，更不能按满额继续下单。

当前委托的查询参数示例为 `symbol=btcusdt&page=1&pageSize=1000`。服务端默认第 1 页、每页 10 条，每页最多读 1000 条，`pageSize` 传得更大也只返回 1000 条。超过一页时翻页并按交易对和订单 ID 去重，直到空页或短页。翻页期间有订单变动时需重读首屏。**`count` 是该账户在该交易对的当前委托总数**（2026-12-17 前固定为 1000），它和列表是两次读取，订单变动时可能差一两笔，结束条件仍用空页或短页。空列表的成功响应如下。

```json
{"code":"0","msg":"suc","data":{"count":0,"resultList":null},"message":null}
```

有委托时，`resultList` 是数组。下列为单行节选，价格和数量字段按十进制字符串读取。

```json
{"id":70001,"client_order_id":"mm-btc-001","side":"BUY","type":1,"status":3,"price":"60000.0000000000","volume":"0.0100000000","deal_volume":"0.0040000000","remain_volume":"0.0060000000","avg_price":"60000.0000000000","created_at":1700000000000}
```

状态 `0` 为初始化，`1` 为新单，`3` 为部分成交，`5` 为待撤。该查询只含普通现货当前委托。限价单的 `remain_volume = volume - deal_volume`，例中仍有 0.006 BTC 未成交。未出现在列表里不能直接判为全成或已撤。订单号为 64 位整数，JSON 解析时须保留完整整数精度，内部可转字符串保存。

### 下单、撤单与终态确认

以下为业务表单字段示例，均省略鉴权字段，不能直接发送。

```text
POST /api/create_order
symbol=btcusdt&side=BUY&type=1&price=60000.00&volume=0.01000&clientOrderId=mm-btc-001&timeInForce=GTC

POST /api/cancel_order
symbol=btcusdt&order_id=70001

POST /api/cancel_order
symbol=btcusdt&client_order_id=mm-btc-001
```

1. 当前做市报价用 `type=1` 限价，方向仅传大写 `BUY` 或 `SELL`，`price` 为每单位基础币的计价金额，`volume` 为基础币数量。该接口也有 `type=2` 市价语义，市价买入按计价金额，卖出按基础币数量，受市场规则限制。限价单不保证只挂不吃；要只挂不吃就带 `postOnly=true`（见下文「只挂单」）。
2. 新单受理示例为 `{"code":"0","msg":"suc","data":{"order_id":70001,"client_order_id":"mm-btc-001"},"message":null}`，未传客户端订单号时 `client_order_id` 为 null。提交前在本地登记报价意图，返回后关联 `symbol + order_id`。不要将受理数、内部计数 `trades` 或盘口变化当作实成交笔数。
3. 单撤必须传原交易对，加服务端订单号或客户端订单号其中一个。收到成功后继续观察待撤与部分成交，核对最终成交量和释放余额。禁止在旧委托状态未知时提交会与其交叉的新报价。
4. 全撤针对该账户该交易对，不能限定某个策略。一次按 ID 倒序选择最多 2,000 笔状态 0、1、3 的订单，成功回执不保证每笔都撤掉。共享账户不要用全撤替代按 ID 撤单。
5. 上述接口中没有历史订单或成交明细。若另获同一账户的公开交易 API 读权限，可用 v3 独立鉴权查询 `GET /api/v3/order?symbol=BTCUSDT&orderId=70001`、`GET /api/v3/myTrades?symbol=BTCUSDT&orderId=70001`（签名参数略），并核对用户数据流 `executionReport`。只有经典接口权限时，未知结果交平台查成交与账本，保持暂停，不能盲目重发。

### 客户端订单号与有效方式（2026-12-17 起）

- **`clientOrderId`**　可选，1 到 32 个字符，字符集 `A-Za-z0-9._:/-`，与永续的 `newClientOrderId` 相同。格式不对返回业务码 `2`。同一账户在同一交易对已有一张未结束的委托用了这个号时，新单被拒，业务码 `-2010`、消息 `Duplicate order sent.`；原委托结束后这个号可以再用。
- **按客户端订单号撤单**　只在该账户该交易对的未结束委托里找。找不到返回 `22`。客户端订单号由交易核心保存在内存里，核心重启之前下的委托只能按 `order_id` 撤，查询结果里它们的 `client_order_id` 也是 null。
- **`timeInForce`**　可选，`GTC`（默认）、`IOC`、`FOK`，后两个只用于限价单。`IOC` 未成交的部分立即撤销，`FOK` 不能全部成交就整单撤销。下单应答仍只表示受理，结果要回查。
- **签名**　这三个参数（含 `postOnly`）在传了的时候参与签名，和其他业务参数一样按键名排序拼接。不传就不参与。
- **只挂单 `postOnly`**　限价单带 `postOnly=true` 时只做挂单方：到撮合时如果会和对手盘成交，整张单被撤销、一笔都不成交，冻结金额退回。下单应答仍然是受理成功（返回 `order_id`），被撤销要靠回查发现：它不在当前委托里。不能和 `IOC`、`FOK` 同时用，不能用于市价单，这两种情况返回业务码 `2`。HMAC 签名的 `/api/v3/order` 用 `timeInForce=GTX` 表达同一件事，查单时这类委托的 `timeInForce` 显示 `GTX`。

### 改单（2026-12-17 起）

`POST /api/amend_order`，签名和限额同下单。

| 参数 | 说明 |
| --- | --- |
| `symbol` | 必填 |
| `order_id` 或 `client_order_id` | 二选一，同时传被拒 |
| `price`、`volume` | 至少传一个。`volume` 是这张委托的新总量 |
| `newClientOrderId` | 可选，新委托的客户端订单号 |

撮合没有原位改单，这个接口在一次请求里做三步：先按下单规则校验新单，再撤旧单，再挂新单。要点：

- **新单是一张新委托**　有新的 `order_id`，在新价位重新排队。成功返回 `{"order_id": 新号, "client_order_id": 新委托的号或 null, "replaced_order_id": 旧号}`。
- **客户端订单号不会自动带到新单**　要继续按客户端订单号管理，就传 `newClientOrderId`。旧单撤掉后它原来的号可以再用，但建议用新号，避免和还没处理完的撤单撞上。
- **数量**　实际挂出的是新总量减去旧单已成交的部分；新总量不大于已成交量时被拒。
- **只能改未结束的限价单**　已成交、已撤销或不存在的单返回业务码 `2`（`only a resting limit order can be amended`）或 `22`。
- **只挂单改完仍是只挂单。**
- **失败时的状态**　校验不过或旧单撤不掉：原单不变。旧单已撤、新单被拒（少见，例如这一瞬间余额被别的单占用）：返回业务码 `-2022`，消息里写明旧单已撤，应先按旧单 ID、新客户端订单号和成交回报核对。若发生超时、断连或返回内部错误，新单可能已受理，即使外层返回 `-2022`，也不要直接重发。

线上实测（2026-12-17，BTC/USDT，内部做市账户）：改单（按订单号、按客户端订单号，改价、改量）、只挂单挂得住、会吃单的只挂单被整单撤销、带客户端订单号下单、重复号被拒、按客户端订单号撤单、`IOC` 远离市价的限价单自动离场、`pageSize=5000` 只返回一页、`count` 等于实际委托数，结果均符合上文。

## 4. 限额和异常处理

[当前产品与做市档位](runtime.md)按账户累计分钟权重、10 秒新单量及 UTC 日新单量。当前程序在同一进程内按 Key 共享退避。多个 Key 或多个进程操作同一账户时仍需共享预算。市场默认规则可读 `GET https://coinx.one/fe-ex-api/common/exchange_filters` 的 `data.filters` 和 `data.rateLimits`，实际账户档位以平台授权及响应为准。

用量头为 `X-LB-USED-WEIGHT-1M`，新单还可能返回 `X-LB-ORDER-COUNT-10S`、`X-LB-ORDER-COUNT-1D`。正常的一轮报价先查一次余额和当前委托，调单后再次查询当前委托，基础权重为 `1 + 3 × 2 = 7`，每次新单和撤单各加 1。新单另消耗订单额度。账户达到限额后仍允许撤单，撤单仍须通过鉴权和订单状态检查。

| 信号 | 含义与处理 |
| --- | --- |
| HTTP 429、418，`-1003`、`-1015` | 请求权重超限、临时封禁或新单额度用尽。遵守 `Retry-After` 秒数，结合 `data.reason`、`interval`、`used`、`limit` 和 `retryAfter` 判断。保留必要撤单，避免反复试探。 |
| `100004`、`100005`、`100007`、`100008` | 分别检查必填字段、签名、调用来源和时钟。缺失或空白参数也可能触发其他业务码。 |
| `100009`、超时、断连、5xx | 重复签名写请求被拒，或本次结果未知。先核对原请求。防重放不等于业务幂等，换时间重签可能重复下单。 |
| `-1013`、`-2010`、`10034` | 核对过滤器、自成交保护、重复的客户端订单号和余额。读取最新规则及挂单后再评估，禁止绕过保护。 |
| `101999`、`110032`、`9`、`210006` | 交易对未开放、账户权限或交易限制、交易对准入问题。停发并交平台核准。 |
| `5`、`8`、`22`、`10999` | 下单失败、撤单失败、订单不存在或当前不可撤等。结合具体接口和回查结果判断，不能简单视为已撤。 |

## 5. 联调验收

- **离线**　复算签名向量，覆盖空委托、分页、部分成交、待撤、超时后已成交和参考价过期。对金额使用十进制定点运算。
- **经授权的测试环境**　先读目录、参考价、余额与委托。再验证小额限价受理、按 ID 撤余单、订单终态及冻结余额释放。单独验证限流退避，禁止在生产压测。
- **交付记录**　写明环境、UTC 窗口、交易对、样本量、请求耗时分位数、拒单分类和未决数。区分客户端等待、交易受理、撮合成交与撤单终态。当前现货客户端的单请求超时为 8 秒，参考价请求超时为 2.5 秒，均非服务端延迟承诺。
