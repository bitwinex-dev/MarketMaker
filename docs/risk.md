# 风控接口：资金费、闭市、强制减仓、持仓查询

这一组接口在 `/fapi/v1/risk/` 下，给做市团队的风控使用。地址和签名与[永续接口](perpetual.md)相同（HMAC 查询串签名，`X-MBX-APIKEY`）。

**谁能调用**

- 只接受 API 密钥调用，网页登录会话不行。
- 查询接口和写接口各有一份名单，由平台在后台按主站 UID 维护。不在名单里回 403。需要开通请把 UID 发给平台。
- 每一次被接受的写操作平台都留痕（谁、什么时候、改前改后）。

**通用约定**

- `symbol` 用永续的写法，例如 `BTCUSDT`。
- `userId` 是**合约账户号**，不是主站 UID。可以从本页的持仓查询里取。
- 数量是币的数量（张数 × 合约乘数），与 `positionRisk` 一致。
- 金额、价格、费率都是字符串。

## 1. 资金费

### 1.1 查结算周期

`GET /fapi/v1/risk/futures/fundingInfo`，参数 `symbol`。

```json
{"symbol": "BTCUSDT", "fundingIntervalHours": 8, "nextFundingTime": 1797580800000}
```

当前这一期的费率、标记价、指数价仍用公开接口 `GET /fapi/v1/premiumIndex`（见[永续接口](perpetual.md)）。

### 1.2 改结算周期

`POST /fapi/v1/risk/futures/fundingInfo`

| 参数 | 说明 |
| --- | --- |
| `symbol` | 合约 |
| `fundingIntervalHours` | 1 到 24 的整数 |

```json
{"symbol": "BTCUSDT", "fundingIntervalHours": 4, "previousFundingIntervalHours": 8, "nextFundingTime": 1797566400000}
```

合约不在交易中时回 `-4000`。

### 1.3 指定下一期的资金费率

`POST /fapi/v1/risk/futures/fundingRate`

| 参数 | 说明 |
| --- | --- |
| `symbol` | 合约 |
| `fundingRate` | 普通小数字符串，最多 16 位小数，例如 `"0.0001"`。正负的含义与公开的 `lastFundingRate` 相同 |

```json
{"symbol": "BTCUSDT", "fundingRate": "0.0001", "fundingTime": 1797580800000,
 "minFundingRate": "-0.0075", "maxFundingRate": "0.0075"}
```

上面应答里的数值只是示例。

- 只管**下一次结算**：到 `fundingTime` 结算完就失效，之后恢复按公式计算。要连续几期都指定，每期调用一次。
- 大约一分钟内生效，生效后 `premiumIndex` 的 `lastFundingRate` 显示的就是这个值。
- 必须在该合约自己的上下限之内，超出回 `-4001`，提示里带可用范围。应答里的 `minFundingRate`、`maxFundingRate` 就是这个范围（随结算周期按比例变化）。
- 同一期内再调用一次，以后一次为准。

## 2. 闭市和开市

### 2.1 永续

查：`GET /fapi/v1/risk/futures/tradingStatus`，参数 `symbol`。

改：`POST /fapi/v1/risk/futures/tradingStatus`

| 参数 | 说明 |
| --- | --- |
| `symbol` | 合约 |
| `openStatus` | `1` 开市，`2` 闭市 |

```json
{"symbol": "BTCUSDT", "openStatus": 2, "previousOpenStatus": 1}
```

闭市 = **只收平仓单**。开仓单被拒；平仓单、撤单、资金费结算、强平照常。

### 2.2 现货

查：`GET /fapi/v1/risk/spot/tradingStatus`，参数 `symbol`（现货交易对，例如 `BTCUSDT`）。

改：`POST /fapi/v1/risk/spot/tradingStatus`，参数同上。

现货闭市 = **只能撤单**，新单被拒。网页上显示的状态要等平台在后台发布该交易对后才跟着变，接口这边立即生效。

## 3. 强制减仓（ADL）

### 3.1 查减仓排序

`GET /fapi/v1/risk/futures/adlQuantile`，参数 `symbol`，可选 `userId`。不传 `userId` 时返回持有该合约的前 200 个账户。

```json
[{"symbol": "BTCUSDT", "userId": 100005, "positionSide": "LONG", "positionAmt": "0.012", "adlQuantile": 3}]
```

`adlQuantile` 是 0 到 4，越大越靠前。

### 3.2 主动减仓

`POST /fapi/v1/risk/futures/adl`

| 参数 | 说明 |
| --- | --- |
| `symbol` | 合约 |
| `userId` | 被减仓的合约账户号 |
| `positionSide` | `LONG` 或 `SHORT`，被减的是哪一边的仓位 |
| `quantity` | 币的数量，必须是整数张，不能超过持仓 |
| `reason` | 必填，最多 120 个字符，会记进留痕 |

平台替该账户下一张平仓单。对手是谁有两种情况：

1. **接收账户接走**（应答 `counterparty` 为 `RECEIVER`）。平台在后台登记了一个接收账户，买一和卖一之间有空间时，接收账户在中间价挂一张只挂单的委托，平仓单恰好与它成交。

   ```json
   {"symbol": "BTCUSDT", "userId": 100005, "positionSide": "LONG", "quantity": "0.001",
    "orderId": "3606…", "counterparty": "RECEIVER", "receiverUserId": 100004,
    "receiverOrderId": "3606…", "price": "42510.5", "executedQty": "0.001"}
   ```

2. **打到盘口**（`counterparty` 为 `BOOK`）。没有登记接收账户、买卖一之间没有空间、或接收账户没接住时，平仓单按市价带打到盘口，与现有挂单成交。`note` 写明原因。

   ```json
   {"symbol": "BTCUSDT", "userId": 100005, "positionSide": "LONG", "quantity": "0.001",
    "orderId": "3606…", "counterparty": "BOOK", "note": "no room inside the spread for the receiving account, or it has no futures account"}
   ```

错误：

| 应答 | 含义 |
| --- | --- |
| `-2022` | 该账户没有这个方向的持仓，或 `quantity` 大于持仓 |
| `-1130` | 参数不对（`positionSide`、`quantity` 不是整数张、缺 `reason`） |
| `-4131` | 这一刻取不到标记价 |
| `-2010` | 平仓单被拒，`msg` 里带原因 |
| HTTP 503，`-1007` | 3 秒内没有等到答复，**结果未知**，先查该账户的持仓再决定是否重试 |

注意：

- 这是真实成交，会收手续费，会改变两个账户的持仓和余额，计入公开成交。
- 打到盘口时成交价取决于当时的挂单，盘口薄的时候可能只成交一部分，剩余部分撤销。成交结果以该账户的持仓为准。

## 4. 持仓查询和标签

### 4.1 全市场持仓

`GET /fapi/v1/risk/futures/positions`

| 参数 | 说明 |
| --- | --- |
| `symbol` | 可选 |
| `userId` | 可选，合约账户号 |
| `tag` | 可选，只看带这个标签的账户 |
| `page` | 从 1 起，默认 1 |
| `pageSize` | 1 到 500，默认 100 |

```json
{"total": 37, "page": 1, "pageSize": 100, "rows": [
  {"userId": 100005, "symbol": "BTCUSDT", "positionSide": "LONG", "positionAmt": "0.012",
   "entryPrice": "42480.1", "markPrice": "42511.3", "leverage": 20, "marginType": "cross",
   "unRealizedProfit": "0.3744", "updateTime": 1797575203000, "tag": "mm-a"}
]}
```

已下架合约上的持仓也会列出：`symbol` 为空，带 `contractId`、`contracts`（张数）和 `note`，没有标记价。

### 4.2 给账户打标签

`POST /fapi/v1/risk/futures/positionTag`

| 参数 | 说明 |
| --- | --- |
| `userId` | 合约账户号 |
| `tag` | 1 到 32 个字符，只能用字母、数字和 `._:/-`。传空 = 删除标签 |

```json
{"userId": 100005, "tag": "mm-a", "previousTag": null}
```

标签按账户打，不分合约；一个账户只有一个标签。

## 5. 没有在线上验过的

如实列出，联调时遇到与本页不符的请告诉平台：

- 带指定费率的那一期实际结算出来的金额。
- 改结算周期后跨过原结算时点的行为。
- 强制减仓在盘口很薄时的部分成交。
