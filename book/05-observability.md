# SRE-05｜地基｜可观测性：指标、日志、链路、事件各回答什么问题

> 可观测性是量现状的系统：指标回答“多少、多快”，日志和事件回答“发生了什么”，链路回答“时间花在哪一跳”，剖析回答“CPU 花在哪行代码”。
>
> 每种信号的成本结构不同，核心约束在标签基数、采样率与数据新鲜度；选错信号或口径，算出来的现状与差距就会失真。文中公开数据核对于 2026 年 11 月。

## 核心结论

- **监控要回答两个问题：坏了什么，为什么坏[[1]](https://sre.google/sre-book/monitoring-distributed-systems/)。** 能用的数据包括指标、文本日志、结构化事件日志、分布式链路和事件自省[[2]](https://sre.google/workbook/monitoring/)。本篇按四类信号来讲：指标、日志和事件、链路、剖析，各自回答一个问题，各自有一种主要成本。
- **每一组标签值就是一条新的时间序列[[3]](https://prometheus.io/docs/practices/naming/)，每条都有内存、CPU、磁盘和网络成本[[4]](https://prometheus.io/docs/practices/instrumentation/)。** 示意：50 条路由 × 5 个方法 × 10 个状态码 × 200 个 Pod 是 50 万条序列；再加一个有 10 万个取值的 user_id 标签，就是 500 亿条。
- **分位数不能再聚合，直方图可以[[5]](https://prometheus.io/docs/practices/histograms/)。** 示意：两个实例的 p99 分别是 1000 ms 和 20 ms，平均是 510 ms，合并两边的请求后真实的 p99 是 1000 ms。
- **采样是降低可观测成本又不丢可见性的最有效办法之一[[6]](https://opentelemetry.io/docs/concepts/sampling/)。** Dapper 用低到 1/1024 的采样率，高流量服务的链路数据仍然够用[[7]](https://static.googleusercontent.com/media/research.google.com/en//pubs/archive/36356.pdf)。代价是采样率要随数据一起记下，否则还原不出总量。
- **规模化的监控系统靠压缩和预聚合撑住。** Gorilla 把时间序列压到平均每点 1.37 字节[[8]](https://www.vldb.org/pvldb/vol8/p1816-teller.pdf)，Prometheus 平均每样本 1–2 字节[[9]](https://prometheus.io/docs/prometheus/latest/storage/)。

[SRE-02](./02-slo-math.md) 定义了该量什么（SLI），[SRE-04](./04-troubleshooting.md) 用这些数据排障。本篇讲这些数据怎么产生、怎么存、怎么聚合才不失真，以及要花多少钱。计量选错了信号或口径，后面算出来的差距就是错的。

![四类信号各答一个问题](assets/05-observability/fig-01.svg)

| 章 | 判断 | 读完能做的决定 |
|---|---|---|
| 第 1 章 | 先问清问题，再选信号 | 一个问题该用哪种信号 |
| 第 2 章 | 指标的类型和单位先定对 | Counter 还是 Gauge，单位用什么 |
| 第 3 章 | 基数决定指标的成本 | 加不加某个标签 |
| 第 4 章 | 延迟要用分布 | 直方图还是 Summary，怎么跨实例聚合 |
| 第 5–6 章 | 日志记发生，链路记路径 | 高基数维度放哪里，链路怎么串起来 |
| 第 7 章 | 采样在头还是在尾决定 | 采多少，在哪里决定 |
| 第 8 章 | 剖析回答 CPU 花在哪 | 什么时候开持续剖析 |
| 第 9–10 章 | 压缩和新鲜度 | 数据留多久、从发生到告警要多久 |
| 第 11–12 章 | 反模式与清单 | 给一个服务配监控的步骤 |

## 第 1 章 · 先问清问题，再选信号

给服务补监控时，常见的起点是"把能采的都采上"。这样做的结果往往是两头落空：该回答的问题没有对应的数据，不需要的数据却拉高了成本。顺序要反过来：先写下要回答的问题，再为每个问题选一种信号。

### 1.1 两个问题：坏了什么、为什么坏

Google SRE 书把监控要回答的问题归成两个：坏了什么，为什么坏。"坏了什么"是症状，"为什么"是原因，而且往往只是中间原因[[1]](https://sre.google/sre-book/monitoring-distributed-systems/)。两类问题对应两种监控：

- **黑盒监控面向症状**，反映的是正在发生的问题，而不是预测的问题，例如"系统现在工作不正常"[[1]](https://sre.google/sre-book/monitoring-distributed-systems/)。
- **白盒监控依赖检查系统内部**，例如日志或通过埋点暴露的 HTTP 端点[[1]](https://sre.google/sre-book/monitoring-distributed-systems/)。

书里指出，对于叫醒人的告警，黑盒监控的好处是强制一种纪律：只在问题已经在发生、而且已经造成真实症状时才打扰人[[1]](https://sre.google/sre-book/monitoring-distributed-systems/)。白盒数据的用处在定位：症状出现后，用它找是哪个环节。

由此看，症状和原因的分工也决定了告警和看板的分工。告警挂在症状上，因为用户受影响才需要叫人；看板和排障工具挂在原因上，因为它们要帮人缩小范围。一个推论是：一条告警如果只能用白盒指标写出来（例如"缓存命中率低于某值"），先问它对应什么用户症状；如果说不出来，它更适合放进看板而不是叫人。告警怎么设计见 SRE-06。

### 1.2 数据类型与 OpenTelemetry 的信号

SRE Workbook 列出的监控数据类型包括指标、文本日志、结构化事件日志、分布式链路和事件自省[[2]](https://sre.google/workbook/monitoring/)。其中事件自省指在运行时查看系统内部事件和状态的接口，它和剖析是两回事。

OpenTelemetry 的目的是采集、处理和导出信号[[10]](https://opentelemetry.io/docs/concepts/signals/)。它目前支持的信号是 Traces、Metrics、Logs 和 Baggage；Events（一种特定的日志）和 Profiles 还在开发或提案阶段[[10]](https://opentelemetry.io/docs/concepts/signals/)。OpenTelemetry 的 Profiles 文档把剖析称为正在形成的第四种可观测信号，与日志、指标、链路并列[[11]](https://opentelemetry.io/docs/concepts/signals/profiles/)。Baggage 是随请求传递的上下文键值，本身不记录测量，本篇不单独讲。

本篇因此按四类信号组织：指标、日志和事件、链路、剖析。它们的分界不在采集方式，而在各自回答的问题和成本的来源，见上图。

### 1.3 问题到信号的对照

下表是作者整理的对照，左列是排障和容量规划中最常问的问题：

| 问题 | 用什么信号 | 为什么 | 不适合用什么 |
|---|---|---|---|
| 错误率涨了多少 | 指标 | 已经聚合，查询便宜，适合看趋势和告警 | 链路：要扫全量明细才得出一个比例 |
| 哪个用户、哪个请求出错 | 日志或事件 | 能带高基数字段 | 指标：每个用户一条序列，基数失控 |
| 请求慢在哪一跳 | 链路 | 每一跳有自己的开始和结束时间 | 指标：只有每个服务各自的分布，拼不出一次请求 |
| CPU 花在哪行代码 | 剖析 | 栈采样直接对应函数 | 指标：只知道 CPU 高，不知道是谁 |
| 某地区流量下降 | 指标定位，事件看明细 | 指标按地区聚合，事件看具体客户端 | 链路：采样后的单条记录说明不了趋势 |

每一行问题都可以写得更具体，具体到能直接变成一条查询。示意："错误率涨了多少"写成"checkout 服务过去 5 分钟 5xx 占全部请求的比例，与前一天同一时段相比"，答案就是一条 PromQL；"哪个用户出错"写成"过去 1 小时 checkout 返回 5xx 的请求里，出现最多的 10 个 user_id"，答案是一条日志查询。写不成这样的问题，往往还没想清楚要什么数据。

一个问题通常需要两类信号接力：指标发现"多了多少"，日志、链路或剖析回答"是谁、在哪、为什么"。表的最后一列在实际系统里最常被违反：把用户 ID 塞进指标，或者用链路统计错误率。前者的代价见第 3 章，后者的问题见第 7 章的采样。

### 1.4 监控系统本身也要被监控

SRE Workbook 写道，监控系统和你运行的任何其他服务一样重要[[2]](https://sre.google/workbook/monitoring/)。由此看，它也需要自己的 SLO、自己的告警和自己的故障域分析：监控和被监控的服务放在同一个故障域里，那个故障域坏掉时两者一起失明。第 10 章会讲怎么用 `up` 和 `absent()` 发现采集中断。

Workbook 还建议把监控配置当作代码管理[[2]](https://sre.google/workbook/monitoring/)。告警规则、录制规则和看板定义放进版本控制，改动经过评审，出错可以回滚。示意：一条阈值从 `0.1`（秒）被改成 `100`，单位没跟着改，评审时一眼能看出，线上却要等到下一次故障才暴露。

| 监控自身的风险 | 检查方式 |
|---|---|
| 采集中断，数据断流 | 对采集目标告警：`up == 0`、`absent()` |
| 与被监控服务同一故障域 | 画出监控链路的部署位置，与 SRE-03 的故障域表对照 |
| 配置改错 | 规则进版本控制，改动评审，规则带单元测试 |
| 告警通道失效 | 定期发一条测试告警，确认能送达值班人 |

量现状的出发点是问题：先写下要回答的问题，再为每个问题选信号；选错了，量到的就是另一个量。

## 第 2 章 · 指标：先把类型和单位定对

指标最便宜，也最容易在一开始就埋下错误：类型选错了，`rate()` 算出的数没有意义；单位混用了，阈值差出 1000 倍。

### 2.1 时间序列数据模型

Prometheus 把所有数据都存成时间序列[[12]](https://prometheus.io/docs/concepts/data_model/)：一个指标名加一组标签，标识一条序列；序列上是一串带时间戳的值。例如：

```text
http_request_duration_seconds_bucket{method="GET", route="/api/users", status="200", le="0.1"}
```

这里 `method`、`route`、`status`、`le` 四个标签的每一种取值组合都是一条独立的序列。OpenTelemetry 对指标的定义是运行时捕获的一次服务测量[[13]](https://opentelemetry.io/docs/concepts/signals/metrics/)，测量带着时间戳和属性，进入 Prometheus 这类后端时，属性就变成标签。

### 2.2 Counter 与 Gauge

Prometheus 的 Counter 是一个累积指标，表示单调递增的计数，只能增加，或在重启时归零[[14]](https://prometheus.io/docs/concepts/metric_types/)。OpenTelemetry 用汽车里程表做比喻：它只往上走[[13]](https://opentelemetry.io/docs/concepts/signals/metrics/)。Gauge 表示一个可以任意升降的数值，通常用于温度、当前内存这类测量值[[14]](https://prometheus.io/docs/concepts/metric_types/)。Prometheus 的埋点指南给了一条判别规则：值会下降的就是 Gauge[[4]](https://prometheus.io/docs/practices/instrumentation/)。

两者的读法不同。Counter 的原始值是一条一直上升的线，本身没有信息，要用 `rate()` 或 `increase()` 取变化量：

```promql
rate(http_requests_total[5m])
increase(http_requests_total[1h])
```

第一条是过去 5 分钟的平均每秒请求数，第二条是过去 1 小时的请求增量。`rate()` 会识别计数器重置：新值比旧值小时，按进程重启处理，不会算出负的速率。所以进程重启只在原始值上留下一个跌落，速率曲线是连续的。

Gauge 直接读当前值，对它取 `rate()` 没有意义。反过来，如果用 Gauge 记一个累计量，例如"已处理的请求总数"，进程重启后它从 0 开始，查询端分不清这是重启还是负载真的下降了，`rate()` 的重置识别也帮不上忙。

![Counter 看增长率，Gauge 看当前值](assets/05-observability/fig-02.svg)

OpenTelemetry 的指标仪器分得更细[[13]](https://opentelemetry.io/docs/concepts/signals/metrics/)：Counter 只增不减；UpDownCounter 也是累积的，但可以减少，文档举的例子是队列长度；Gauge 测量读取那一刻的当前值，例子是油量表；Histogram 是客户端侧的聚合，适合回答"多少请求快于 1 秒"这类统计问题。Counter、UpDownCounter 和 Gauge 各有一个异步版本，每次导出时采集一次，适合拿不到每次增量、只能读到汇总值的场合。

| OpenTelemetry 仪器 | 会下降吗 | 典型用途 | 在 Prometheus 里读法 |
|---|---|---|---|
| Counter | 否 | 请求数、错误数、发送字节数 | `rate()`、`increase()` |
| UpDownCounter | 是 | 队列长度、在途请求数 | 直接读当前值 |
| Gauge | 是 | 温度、内存占用 | 直接读当前值 |
| Histogram | 否（各桶计数只增） | 请求延迟、响应大小 | `histogram_quantile()` 配 `rate()` |

UpDownCounter 和 Gauge 的区别在采集方式：前者由代码在每次增减时记一笔，后者在读取时测一次。队列长度用 UpDownCounter，每次入队出队各记一笔；CPU 温度只能读，用 Gauge。两者在 Prometheus 里都按 Gauge 读。

### 2.3 单位与命名

Prometheus 的命名规范要求使用基本单位：秒、字节、米，不用毫秒、兆字节、千米[[3]](https://prometheus.io/docs/practices/naming/)。规范还要求不要把标签名写进指标名，否则在聚合掉这个标签之后会造成混淆[[3]](https://prometheus.io/docs/practices/naming/)。

| 不推荐 | 推荐 | 原因 |
|---|---|---|
| `http_latency_ms` | `http_request_duration_seconds` | 用基本单位，单位写在名字末尾 |
| `http_requests_by_method{method="GET"}` | `http_requests_total{method="GET"}` | 标签名不进指标名，Counter 以 `_total` 结尾 |
| `api_error_rate_percent` | `api_errors_total` 与 `api_requests_total` | 比例在查询时算，两个 Counter 才能跨实例相加 |

第三行要多说一句：每个实例自己算好的错误率，跨实例只能做平均，而平均会把流量小的实例和流量大的实例算成一样重。上报两个 Counter，在查询端先分别求和再相除，才能得出按请求数加权的错误率：

```promql
sum(rate(api_errors_total[5m])) / sum(rate(api_requests_total[5m]))
```

### 2.4 至少要有的指标：黄金信号

Prometheus 的埋点指南建议，每个库、子系统和服务都应该至少有几个指标，让人大致知道它表现如何[[4]](https://prometheus.io/docs/practices/instrumentation/)。指南把在线服务系统定义为有人或另一个系统在等待即时响应的系统[[4]](https://prometheus.io/docs/practices/instrumentation/)。对这类系统，Google SRE 书给出了四个黄金信号：延迟、流量、错误和饱和度[[1]](https://sre.google/sre-book/monitoring-distributed-systems/)。

| 黄金信号 | 指标类型 | 示例 |
|---|---|---|
| 延迟 | 直方图 | `http_request_duration_seconds_bucket` |
| 流量 | Counter | `http_requests_total` |
| 错误 | Counter | `http_requests_total{status=~"5.."}` |
| 饱和度 | Gauge | 队列长度、连接池使用量 |

延迟用直方图的原因见第 4 章。这四个信号和 SRE-04 的 RED 有重合：RED 是速率、错误、耗时，少了饱和度。

### 2.5 三个常见错误

- **用 Gauge 记累计数。** 进程重启后值归零，查询端会把重启读成负载下降。累计量一律用 Counter，读的时候取 `rate()`。
- **毫秒和秒混用。** 示意：一个服务的指标用毫秒，另一个用秒，从后者复制过来的告警 `> 0.1` 贴到前者上，阈值就从 100 毫秒变成了 0.1 毫秒，告警一直在响；方向反过来，`> 100` 贴到用秒的服务上，阈值变成 100 秒，告警永远不响。统一用秒可以消掉这一类错误。
- **对 Counter 画原始值。** 负载翻倍时，原始值只是斜率变陡，肉眼很难看出来；画 `rate()`，同样的变化是曲线高度翻倍。

这些错误的代价会随时间变大。指标名和单位一旦被告警、看板、扩缩容规则引用，改名就要同时改所有引用它的地方。由此看，类型和单位最便宜的修正时机就是第一次埋点。

类型对了、单位统一了，现状的数才能相加、相除、和目标比较。

## 第 3 章 · 基数决定指标的成本

指标的成本主要不在样本，而在序列的数量，也就是基数。基数由标签的取值数相乘得出，加一个标签可以让成本乘上几万倍。

### 3.1 每组标签值是一条新序列

Prometheus 的命名规范提醒：每一种不同的标签键值组合都代表一条新的时间序列，会增加存储的数据量[[3]](https://prometheus.io/docs/practices/naming/)。埋点指南说得更直接：每个标签组合都是一条额外的时间序列，有 RAM、CPU、磁盘和网络成本[[4]](https://prometheus.io/docs/practices/instrumentation/)。所以规范要求不要用标签存高基数的维度，例如用户 ID、邮箱地址或其他无界的取值集合[[3]](https://prometheus.io/docs/practices/naming/)。

基数的算法是各标签取值数的乘积：

$$\text{序列数} = \prod_i n_i$$

示意：一个延迟指标带四个标签。

| 标签 | 取值数 | 说明 |
|---|---|---|
| `route` | 50 | API 路由数 |
| `method` | 5 | GET、POST、PUT、DELETE、PATCH |
| `status` | 10 | 常见状态码 |
| `pod` | 200 | 部署的 Pod 数 |

序列数是 50 × 5 × 10 × 200 = 500,000。如果它是直方图，每个桶还要再乘一次，第 4 章会讲桶的数量。再加一个 `user_id` 标签，假设有 10 万个活跃用户，序列数变成 500,000 × 100,000 = 5.0×10¹⁰，即 500 亿条。

![加一个 user_id 标签，序列数从 50 万变成 500 亿](assets/05-observability/fig-03.svg)

乘法关系中，增长和标签之间不是独立的：给一个已有 4 个标签的指标加第 5 个，增幅取决于新标签的取值数，而不是"多了一个标签"。一个有 3 个取值的 `region` 让序列数乘 3；一个有 10 万个取值的 `user_id` 让它乘 10 万。

### 3.2 Prometheus 的经验线

Prometheus 埋点指南给的经验线是：尽量让一个指标的基数在 10 以下；超过的，整个系统里控制在少数几个[[4]](https://prometheus.io/docs/practices/instrumentation/)。如果一个指标的基数超过 100，或者有可能增长到这个量级，就要考虑别的方案，比如减少维度，或者把分析从监控系统挪到通用的处理系统[[4]](https://prometheus.io/docs/practices/instrumentation/)。

这条线和 3.1 的 50 万条并不矛盾。指南说的是一个进程暴露出来的单个指标，`pod` 这类标签是抓取时由目标附加的，不在这个数里。示意：3.1 的指标在单个 Pod 内是 50 × 5 × 10 = 2,500 种组合，已经超过 100，按指南就该问一句"route 和 status 都要吗"；乘上 200 个 Pod 才到 50 万。

| 取值数量级 | 例子 | 做标签吗 |
|---|---|---|
| 个位数 | method、region | 可以 |
| 几十 | route、status | 可以，留意乘积 |
| 随部署增长 | pod、instance | 由抓取附加，按副本数估算 |
| 随用户或请求增长 | user_id、request_id、email | 不做，放日志、事件或链路 |

### 3.3 存储怎么估算

Prometheus 的存储文档给了一个容量规划的粗略公式[[9]](https://prometheus.io/docs/prometheus/latest/storage/)：

$$\text{所需磁盘} = \text{保留秒数} \times \text{每秒摄入样本数} \times \text{每样本字节数}$$

默认保留期是 15 天[[9]](https://prometheus.io/docs/prometheus/latest/storage/)，平均每样本 1–2 字节[[9]](https://prometheus.io/docs/prometheus/latest/storage/)。这里的 1–2 字节已经是压缩后的数，压缩的原理见第 9 章。

示意，用 3.1 的 50 万条序列、15 秒抓取一次：

- 每秒样本数 = 500,000 ÷ 15 ≈ 33,333；
- 15 天 = 15 × 86,400 = 1,296,000 秒；
- 所需磁盘 = 1,296,000 × 33,333 × (1–2) 字节 ≈ 43.2–86.4 GB。

加上 user_id 之后同样代入：1 万个用户时序列数 50 亿，约 432–864 TB；10 万个用户时 500 亿，约 4.32–8.64 PB。存储只是一部分，每条活跃序列还要占内存里的索引和最近的数据块，查询和规则评估要扫描的序列也按同样的倍数增加。

### 3.4 高基数维度的去处

用户级的问题仍然要回答，只是不在指标里回答：

| 问题 | 放在哪里 | 怎么查 |
|---|---|---|
| 某个用户的请求为什么失败 | 结构化日志或事件，带 user_id 字段 | 按字段过滤 |
| 某个请求慢在哪一跳 | 链路，带 trace_id | 按 trace_id 查 |
| 错误率是否超过 SLO | 指标，只留 route、status 等低基数标签 | PromQL 聚合 |

指标里的标签应该是"会按它聚合"的维度，日志和事件里的字段是"会按它过滤"的维度。按 user_id 聚合出 10 万条曲线没有人看；按 user_id 过滤出一个用户的 20 条记录是实际的需求。

### 3.5 找出已经失控的指标

基数问题常在用户数涨上来之后才暴露。三个查询可以定期跑一遍：

```promql
topk(10, count by (__name__) ({__name__=~".+"}))
count(count by (user_id) (http_requests_total))
sum(scrape_series_added)
```

第一条列出序列数最多的 10 个指标名；第二条数某个标签有多少个取值，把 `user_id` 换成怀疑的标签名；第三条是各抓取目标在本次抓取里新增的序列数之和，持续偏高说明有标签在不断产生新值。Prometheus 的 Web 界面里，TSDB Status 页也列出序列数最多的指标和标签。

发现之后的处理按代价从低到高排。代价最低的是在抓取配置里用 `metric_relabel_configs`（`action: drop`）临时丢弃整条失控指标来止血，但会让依赖该指标的告警和看板失效（注意不能直接用 `labeldrop` 删掉 `user_id`，否则同一次抓取里多条序列标签会撞车，Prometheus 不会自动聚合而是丢弃重复样本）。下一步是在代码里改埋点，把高基数维度挪进日志字段；最后才是给存储扩容，因为扩容只把问题推迟到下一次增长，标签的取值数还在跟着用户数涨。

基数是量现状的主要成本：每个标签都要能说清它的取值数和它回答的问题，说不清的，留给日志和事件。

## 第 4 章 · 延迟要用分布，分位数不能再平均

延迟的分布通常是偏的：大多数请求挤在左边，少数慢请求拖出一条长尾。平均值会被这条尾巴拉动，又看不出尾巴有多长。在线服务的延迟 SLO 一般写成"X% 的请求在 Y 毫秒以内"，例如"99% 的请求在 100 毫秒以内"，说的就是 p99 ≤ 100 毫秒。所以延迟要记的是分位数。

### 4.1 为什么要能算分位数

SRE Workbook 写道，能在记录延迟时计算分位数（50、95、99 分位）的监控系统，能让你看出是 50%、5% 还是 1% 的请求太慢，而算术平均只能笼统地告诉你请求变慢了[[2]](https://sre.google/workbook/monitoring/)。

示意：一个服务 1,000 个请求，989 个用时 10 毫秒，11 个用时 2,000 毫秒。平均是 (989 × 10 + 11 × 2,000) ÷ 1,000 = 31.89 毫秒，看起来很好；因为只有 98.9% 的请求在 10 毫秒以内，p99 落在那 11 个慢请求上，是 2,000 毫秒。平均值说"比 SLO 的 100 毫秒快三倍"，分位数说"超过 1% 的用户等了 2 秒"。记哪一个取决于 SLO 怎么写，而延迟 SLO 几乎总是按分位数写的。

### 4.2 Summary 和直方图

Prometheus 有两种记录分布的类型。两者的根本区别是：Summary 在被埋点的程序里流式计算 φ 分位数并直接暴露出来；直方图暴露按桶计数的观测值，分位数在服务端用 `histogram_quantile()` 计算[[5]](https://prometheus.io/docs/practices/histograms/)。

由此带来的第一个差别是能不能聚合。文档写得很直接：分位数不能聚合，例如不能用各个副本的分位数算出整个服务的 90 分位延迟[[5]](https://prometheus.io/docs/practices/histograms/)；直方图最重要的一点是它的分布表示方式可以互相聚合[[5]](https://prometheus.io/docs/practices/histograms/)。把每个实例同一个桶的计数相加，得到的仍然是一个合法的直方图。

第二个差别是误差落在哪个维度。用 Summary，误差控制在 φ 维度[[5]](https://prometheus.io/docs/practices/histograms/)：配置的是"0.99 分位，允许误差 0.001"，算出来的是第 98.9 到 99.1 百分位之间的某个观测值。用直方图，误差控制在观测值维度，经典直方图靠选桶的边界（这一步不容易），原生直方图靠选桶的分辨率[[5]](https://prometheus.io/docs/practices/histograms/)；分位数的误差以它所在那个桶的宽度为上限[[5]](https://prometheus.io/docs/practices/histograms/)。

| | Summary | 直方图 |
|---|---|---|
| 分位数在哪里算 | 客户端，埋点时 | 服务端，查询时 |
| 能否跨实例聚合 | 不能 | 能，桶计数相加 |
| 误差在哪个维度 | φ（百分位） | 观测值（桶宽） |
| 事后换一个分位数 | 不能，只有配置过的 | 能，任意分位数 |
| 客户端开销 | 较高，要维护流式估计 | 较低，每次只加一个计数 |

对多实例的在线服务，能聚合这一条通常就决定了选择：SLO 是对整个服务说的，不是对某个实例说的。

### 4.3 原生直方图与 HdrHistogram

经典直方图的难点是选桶：桶太少，误差大；桶太多，每个桶都是一条序列，第 3 章的基数乘法再乘一次。Prometheus 的原生直方图用指数增长的桶，分辨率由相邻桶之间的增长因子决定[[15]](https://prometheus.io/docs/specs/native_histograms/)，并用稀疏表示让空桶的成本几乎为零[[15]](https://prometheus.io/docs/specs/native_histograms/)。

示意：增长因子取 1.09 时，每个桶的上界是下界的 1.09 倍，每个十倍区间大约需要 ln 10 ÷ ln 1.09 ≈ 26.7 个桶。从 1 毫秒到 10 秒是四个十倍区间，约 107 个桶（若按 Prometheus 原生直方图 schema 3 的精确因子 2^(1/8) ≈ 1.0905 计算，则约每十倍 26.6 个、共 106 个），落在任何一个桶里的分位数，相对误差都在 9% 以内；稀疏表示下，没有观测值的桶不占空间。

HdrHistogram 走的是另一条路：它以高分辨率保留记录，计算任意分位数、遍历汇总、求均值和标准差，都可以在记录之后再做，精度损失低且可配置[[16]](https://raw.githubusercontent.com/HdrHistogram/HdrHistogram/master/README.md)。由此看，它适合压测工具和离线分析，那里需要事后从多个角度看同一批数据。

### 4.4 【示意】算例：两个 p99 的平均与合并后的 p99

示意场景：

- 实例 A 有 1,000 个请求，985 个用时 10 毫秒，15 个用时 1,000 毫秒。最慢的 1% 是 10 个，都在 1,000 毫秒，所以 p99 = 1,000 毫秒。
- 实例 B 有 100 个请求，全部 20 毫秒，p99 = 20 毫秒。
- 两个 p99 的平均是 (1,000 + 20) ÷ 2 = 510 毫秒。
- 合并 1,100 个请求，最慢的 1% 是 11 个，都在 1,000 毫秒（A 的 15 个慢请求占全体的 15 ÷ 1,100 ≈ 1.36%），所以真实 p99 = 1,000 毫秒。

![两个 p99 平均成 510 ms，真实 p99 是 1000 ms](assets/05-observability/fig-04.svg)

用 python 复算：

```bash
python3 -c "
a = [10] * 985 + [1000] * 15
b = [20] * 100
p99 = lambda xs: sorted(xs)[(len(xs) * 99 + 99) // 100 - 1]
print(p99(a), p99(b), (p99(a) + p99(b)) / 2, p99(a + b))
"
```

输出是 `1000 20 510.0 1000`。510 毫秒既不是 A 的用户看到的，也不是 B 的用户看到的。

在 PromQL 里，两种写法的差别如下。前一条对 Summary 已经算好的 p99 取平均，得到的就是上面 510 毫秒那一类数；后一条先把各实例的桶计数按 `le` 相加，再从合并后的直方图里算 p99：

```promql
avg(http_request_duration_seconds{quantile="0.99"})
histogram_quantile(0.99, sum by (le) (rate(http_request_duration_seconds_bucket[5m])))
```

`histogram_quantile()` 先找到 p99 落在哪个桶，再在桶内按线性插值估算位置，所以误差上限就是那个桶的宽度。示意：边界是 0.01、0.1、1 秒，p99 落在 0.1 到 1 秒之间，估算值可能偏离真实值接近 0.9 秒。

经典直方图的桶边界要包含 SLO 阈值。示意：SLO 是"99% 的请求在 300 毫秒以内"，就设一个 `le="0.3"` 的桶。Prometheus 的桶是累积的，`le="0.3"` 的计数就是不超过 300 毫秒的请求数，达标比例可以直接算出来，不经过插值：

```promql
sum(rate(http_request_duration_seconds_bucket{le="0.3"}[5m])) / sum(rate(http_request_duration_seconds_count[5m]))
```

这条比例正是 SRE-02 里延迟 SLI 的写法：好请求数除以总请求数。

### 4.5 测量本身也有偏差

分布记对了，样本也要采对。负载测试工具常见的模型是收到响应再发下一个请求，wrk2 的作者指出这种模型有很强的协调遗漏效应，被测服务的大部分高延迟都被忽略了[[17]](https://raw.githubusercontent.com/giltene/wrk2/master/README.md)。线上的服务端计时也会漏掉请求进门之前的排队。两种偏差的算例和对策见 [SRE-04](./04-troubleshooting.md) 第 8 章。

延迟要记的是分布：写 p99，背后存的必须是能合并的直方图，桶边界对齐 SLO 阈值。

---

## 第 5 章 · 日志和事件：给每次发生留一条可查的记录

指标回答"多少"，日志和事件回答"哪一个"和"发生了什么"。两者的成本结构不同：指标按序列数算钱，日志按条数和字节数算钱。

### 5.1 生产环境优先结构化日志

OpenTelemetry 的日志文档写道，生产环境更适合用结构化日志，因为稳定的 schema 让它容易校验、解析，容易和链路、指标关联，也便于大规模分析[[18]](https://opentelemetry.io/docs/concepts/signals/logs/)。

同一件事的两种写法，示意：

```text
2026-11-28 10:30:45 ERROR auth-service failed to fetch profile user=usr_12345 took 2500ms
```

```json
{"timestamp": "2026-11-28T10:30:45.123Z", "severity": "ERROR", "service": "auth-service", "trace_id": "4bf92f3577b34da6a3ce929d0e0e4736", "message": "failed to fetch user profile", "user_id": "usr_12345", "duration_ms": 2500, "db_queries": 3}
```

第一种要靠正则解析，格式一变，解析规则就要跟着改；第二种每个字段有名字和类型，可以直接按字段过滤和统计，例如"过去一小时 severity 为 ERROR 且 service 为 auth-service 的条数"。`trace_id` 字段让这条日志能跳到对应的链路，结构化日志和链路就在这里接上。

### 5.2 属性和日志体

OpenTelemetry 的日志数据模型区分了 Resource、Attributes 和 Body。Resource 对一个来源是固定的；Attributes 与之不同，同一个来源发出的每一次事件，属性都可以不同[[19]](https://opentelemetry.io/docs/specs/otel/logs/data-model/)。Body 可以是人读的自由文本（包括多行），也可以是由数组和映射组成的结构化数据[[19]](https://opentelemetry.io/docs/specs/otel/logs/data-model/)。

| 部分 | 对一个来源 | 放什么 | 示例 |
|---|---|---|---|
| Resource | 固定 | 产生日志的实体 | service.name、主机、Pod |
| Attributes | 每次事件不同 | 要按它过滤、统计的字段 | user_id、route、status、trace_id |
| Body | 每次事件不同 | 给人读的描述或任意结构 | 错误消息、堆栈 |

一个推论是：告警和看板依赖的字段放在 Attributes 里，并且固定名字和类型；Body 留给人读，允许随版本变化。示意：一条规则"5 分钟内 `status=500` 的日志超过 100 条就告警"，依赖的是 `status` 这个属性。如果状态码只写在 Body 的文本里，开发者改一下错误消息的措辞，规则就静默失效了。

### 5.3 宽事件与采样：Scuba 的做法

把一次请求的所有上下文写进一条记录，这种记录常被叫作宽事件。Facebook 的 Scuba 是一个公开描述过的宽事件系统：它每秒摄入数百万行事件，并以同样的速率过期删除数据[[20]](https://www.vldb.org/pvldb/vol6/p1057-wiener.pdf)；扫描数百 GB 数据的查询也在 1 秒内完成，结果通常覆盖到一分钟前发生的事件[[20]](https://www.vldb.org/pvldb/vol6/p1057-wiener.pdf)；每天处理近一百万次查询[[20]](https://www.vldb.org/pvldb/vol6/p1057-wiener.pdf)；运行在数百台服务器上，每台 144 GB 内存，彼此不共享[[20]](https://www.vldb.org/pvldb/vol6/p1057-wiener.pdf)。

| Scuba 的公开数字 | 值 |
|---|---|
| 摄入速率 | 每秒数百万行 |
| 查询延迟 | 扫描数百 GB 不到 1 秒 |
| 数据新鲜度 | 通常到一分钟前 |
| 查询量 | 每天近一百万次 |
| 集群 | 数百台服务器，每台 144 GB 内存 |

控制数据量的办法是采样。Scuba 允许每一行带一个可选的采样率，表示库里只存了原始事件的一部分，常见是 1/100 到 1/1,000,000[[20]](https://www.vldb.org/pvldb/vol6/p1057-wiener.pdf)。采样率必须跟着每一行存下来：查询时按每行的采样率加权，才能还原出总数。示意：按 1/100 采样，查到 37 条错误，还原的估计是约 3,700 条；如果采样率只写在某份配置里、没有跟着数据走，换了采样率之后，新旧数据混在一起就分不清该乘多少。

### 5.4 日志的成本怎么估

日志的存储量 = 每秒条数 × 每条字节数 × 保留秒数。示意：每秒 5,000 个请求、每个请求一条 500 字节的日志：

- 每天 5,000 × 500 × 86,400 = 216 GB；
- 保留 7 天约 1.5 TB，保留 30 天约 6.5 TB。

这是未压缩、未建索引的原始量，实际磁盘占用还取决于压缩比和索引。把每秒请求数换成自己的，就能和第 3 章的指标存储放在同一张表里比较。两者的增长方式不同：指标的存储随序列数增长，和请求数无关；日志的存储随请求数线性增长。流量翻倍，指标成本基本不变，日志成本翻倍。

降成本的手段按顺序是：先删掉没人查的日志，例如已经有指标覆盖的成功请求逐条访问日志；再缩短保留期；再对剩下的按比例采样，并在每条记录里写上采样率；错误和慢请求可以不采样，全部留下。

### 5.5 事件和指标怎么分工

| 维度 | 基数 | 放在哪里 | 理由 |
|---|---|---|---|
| 路由、HTTP 状态码 | 低 | 指标标签 | 要按它聚合、告警 |
| 主机、Pod、地域 | 中到低 | 指标标签 | 按基础设施分组看 |
| 用户 ID、请求 ID、客户端 IP | 高 | 事件或链路的字段 | 要按它过滤、查明细 |
| 延迟数值 | 连续值 | 指标里是直方图的观测值，事件里是字段 | 不做标签 |

![高基数放事件，低基数放指标](assets/05-observability/fig-05.svg)

最后一行容易被忽略：延迟是连续值，在指标里它进入直方图的桶，不能做标签；在事件里它是一个普通字段，可以和 user_id 一起查"这个用户最慢的 10 个请求"。

日志和事件给现状补上明细：指标说错误率是 2%，事件说是哪些请求、哪些用户；采样之后要能还原回总数，明细和总数才对得上。

---

## 第 6 章 · 链路：时间花在哪一跳

一个用户请求从入口到返回，会经过网关、多个服务、缓存和数据库。指标告诉你整体变慢了，日志告诉你某个服务报了错，链路告诉你这一次请求的时间具体花在哪一跳。

### 6.1 Span 和链路结构

OpenTelemetry 的文档说，链路给出了请求进入应用后发生了什么的全貌[[21]](https://opentelemetry.io/docs/concepts/signals/traces/)。链路由 Span 组成，Span 可以嵌套：带父 Span ID 的是子 Span，表示一个子操作[[21]](https://opentelemetry.io/docs/concepts/signals/traces/)。Dapper 的论文提到，在 Google 较大的系统里，带数千个 Span 的链路并不少见[[7]](https://static.googleusercontent.com/media/research.google.com/en//pubs/archive/36356.pdf)。

示意：一次下单请求的链路。

```text
POST /checkout                 根 Span，网关，0–420 ms
├── auth.verify                子 Span，  5–25 ms
├── cart.get                   子 Span， 25–60 ms
│   └── redis GET              孙 Span， 30–34 ms
└── order.create               子 Span， 60–410 ms
    └── db INSERT orders       孙 Span， 70–400 ms
```

![一个请求的链路：父 Span 套子 Span](assets/05-observability/fig-06.svg)

从这棵树能直接读出：420 毫秒里有 330 毫秒花在 `db INSERT orders` 上，Redis 只用了 4 毫秒。指标只能告诉你 checkout 的 p99 是多少、数据库的 p99 是多少，拼不出这一次请求的时间分布。

一个 Span 通常记录这些内容：

| 字段 | 内容 |
|---|---|
| 名称、开始和结束时间 | 操作名，起止时间戳 |
| trace_id、span_id、父 span_id | 把 Span 串成树 |
| 状态 | 成功或出错 |
| 属性 | 键值对，例如数据库类型、HTTP 路由 |
| 事件 | Span 内某一时刻发生的事，例如抛出异常 |
| 链接 | 指向其他 Span，例如一个批处理 Span 链接到触发它的多个请求 |

### 6.2 上下文传播：W3C Trace Context

链路能串起来的前提是，同一个 trace_id 随请求传到每一个下游。W3C Trace Context 规范定义了传播上下文的标准 HTTP 头和取值格式[[22]](https://www.w3.org/TR/trace-context/)。其中 `traceparent` 头以所有厂商都能理解的通用格式，表示进入追踪系统的这一个请求[[22]](https://www.w3.org/TR/trace-context/)。

```text
traceparent: 00-4bf92f3577b34da6a3ce929d0e0e4736-00f067aa0ba902b7-01
```

四段用连字符隔开：版本 `00`；trace-id，32 个十六进制字符；parent-id，16 个十六进制字符，是调用方那个 Span 的 ID；trace-flags，`01` 表示设置了 sampled 标志，即调用方可能记录了这条链路的数据。服务收到请求后，读出 trace-id 和 parent-id，为自己的操作建一个新 Span，向下游调用时把 parent-id 换成自己 Span 的 ID 再传下去。规范里的另一个头 `tracestate` 用来携带各厂商自己的追踪状态。

### 6.3 链路的开销

Dapper 论文给出了几组开销数字。创建和销毁一个根 Span 平均 204 纳秒，非根 Span 176 纳秒[[7]](https://static.googleusercontent.com/media/research.google.com/en//pubs/archive/36356.pdf)；存储里每个 Span 平均只占 426 字节[[7]](https://static.googleusercontent.com/media/research.google.com/en//pubs/archive/36356.pdf)。负载测试中 Dapper 守护进程的 CPU 占用如下[[7]](https://static.googleusercontent.com/media/research.google.com/en//pubs/archive/36356.pdf)：

| 每台主机的进程数 | 每进程数据速率 | 守护进程 CPU（单核） |
|---|---|---|
| 25 | 10K/秒 | 0.125% |
| 10 | 200K/秒 | 0.267% |
| 50 | 2K/秒 | 0.130% |

单个 Span 成本低，量大了就不低。示意：每条链路 100 个 Span，按 426 字节算约 42.6 KB；每秒 1 万个请求全量记录，每秒写入约 426 MB，一天约 36.8 TB。第 7 章的采样就是为了控制这种成本。

### 6.4 链路落地的三个前提

- **入口生成 trace_id，下游只沿用**：网关或最外层服务生成 trace_id，后续每跳从 `traceparent` 读取；中间任一节点丢头都会断链。切忌各层自生 ID 或用 user_id 代替 trace_id。
- **全链路统一传播格式**：新系统直接采用 W3C Trace Context，存量私有格式在网关或服务网格层转换。
- **埋点下沉到框架与中间件**：由 HTTP/RPC 框架统一处理上下文传播，业务代码仅按需补属性，避免漏埋。

推进顺序为：先在入口生成并记录 trace_id，再按调用量与故障频率逐服务接入，最后用采样控成本。

链路给现状补上时间的去向：一次请求的延迟拆成每一跳各花了多少，差距才能落到具体组件。

## 第 7 章 · 采样：在头还是在尾决定

第 6 章算过，链路全量写入随请求数线性增长。OpenTelemetry 指出，采样是在不丢可见性的前提下降低可观测成本的有效办法之一[[6]](https://opentelemetry.io/docs/concepts/sampling/)，高流量系统用 1% 甚至更低的采样率常足以代表其余 99%[[6]](https://opentelemetry.io/docs/concepts/sampling/)。Dapper 首版生产系统对全网采用 1/1024 统一概率采样，高流量服务仍有充足的链路数据[[7]](https://static.googleusercontent.com/media/research.google.com/en//pubs/archive/36356.pdf)。

问题在于均匀采样代表的是常规请求，稀少的错误和慢请求可能一条不剩。采样设计需决定两件事：在哪决策、保留哪些。

### 7.1 头部采样与尾部采样

- **头部采样**：尽早在入口生成 trace_id 时决策[[6]](https://opentelemetry.io/docs/concepts/sampling/)，写入 `traceparent` 的 sampled 标志，下游照做。开销近乎为零，但决策时未知请求最终是否出错或变慢。
- **尾部采样**：看到链路全部或大部分 Span 后再按状态或耗时决定[[6]](https://opentelemetry.io/docs/concepts/sampling/)。OpenTelemetry 指出其主要难点是策略难维护、有状态组件难运维[[6]](https://opentelemetry.io/docs/concepts/sampling/)：同一条链路的 Span 必须路由至同一 Collector 实例并在内存等齐。

| | 头部采样 | 尾部采样 |
|---|---|---|
| 在哪里决定 | 入口，链路开始时 | Collector，链路结束后 |
| 依据 | 概率、或入口能看到的属性 | 整条链路的状态、耗时、属性 |
| 能否保证留下错误和慢请求 | 不能 | 能 |
| 成本 | 几乎为零 | Collector 的内存、同一链路的路由 |
| 运维 | 简单 | 要按 trace_id 把 Span 路由到同一实例 |

![头部采样省，尾部采样准，代价是内存和运维](assets/05-observability/fig-07.svg)

示意：每秒 100,000 个请求，错误率 0.1%，每秒 100 个错误。头部按 1% 采样，平均每秒只留下 100 × 1% = 1 个错误请求的链路；尾部采样加一条"错误全留"的规则，100 个都在。对排障来说，正常请求留 1% 足够看清典型路径，错误请求需要的是全部。

### 7.2 尾部采样的内存成本

OpenTelemetry Collector 的尾部采样处理器有两个关键参数：`decision_wait`，对一条链路等多久再做决定，默认 30 秒[[23]](https://raw.githubusercontent.com/open-telemetry/opentelemetry-collector-contrib/main/processor/tailsamplingprocessor/README.md)；`num_traces`，内存里最多保留多少条链路，默认 50,000[[23]](https://raw.githubusercontent.com/open-telemetry/opentelemetry-collector-contrib/main/processor/tailsamplingprocessor/README.md)。

两者合起来给出一个吞吐上限（示意）：每条链路要在内存里待 30 秒，内存里最多 50,000 条，所以一个 Collector 实例每秒能接收的新链路约为 50,000 ÷ 30 ≈ 1,667 条。超过这个速率，链路在等到决定之前就会被挤出内存。

| 每秒新链路 | 单实例默认参数下 | 怎么办 |
|---|---|---|
| 约 100 | 余量大 | 默认参数即可 |
| 约 1,667 | 到上限 | 提高 `num_traces`，按内存核算 |
| 远高于 1,667 | 链路被挤出 | 多个 Collector 实例，按 trace_id 做负载均衡；或先做头部采样再做尾部 |

示意：每秒 100,000 个请求，先在入口按 1/1024 做头部采样，进入 Collector 的约 100000 ÷ 1024 ≈ 97.7 条/秒，单个实例就够。不做头部采样直接全量进尾部采样，每秒 100,000 条，大约要 100000 ÷ 1667 ≈ 60 个默认参数的实例。

`decision_wait` 也是一个取舍。链路的大部分 Span 要在这段时间内到齐，决定才准确；长于 30 秒的请求（批处理、长轮询），晚到的 Span 会错过决定。调长它，内存占用按比例增加；调短它，长请求更容易被切断。由此看，先看一眼本服务链路耗时的 p99，再定 `decision_wait`。

### 7.3 一份示意配置

下面的配置把三条策略组合起来：错误全留，超过 1 秒的全留，其余按 1% 留。

```yaml
processors:
  tail_sampling:
    decision_wait: 30s
    num_traces: 50000
    policies:
      - name: keep-errors
        type: status_code
        status_code: {status_codes: [ERROR]}
      - name: keep-slow
        type: latency
        latency: {threshold_ms: 1000}
      - name: baseline
        type: probabilistic
        probabilistic: {sampling_percentage: 1}
```

Span 的状态有 Unset、Ok、Error 三种，大多数 Span 不设置状态，就是 Unset。所以 `status_codes` 里只写 ERROR；把 UNSET 也写进去，几乎所有链路都会命中，采样等于没做。策略之间是"任一命中就保留"的关系，没被留下的链路是三条都没命中的那部分。

### 7.4 采样率要跟着数据走

采样之后的数据只是原始数据的一部分。示意：看板上显示本分钟 10 条错误链路，如果这些链路是按 1% 采的，真实错误约 1,000 条；如果来自"错误全留"的策略，真实就是 10 条。同样一个数，含义差 100 倍，区别只在采样率。

第 5 章讲过 Scuba 的做法：每一行带一个可选的采样率，表示库里只存了原始事件的 1/100 到 1/1,000,000[[20]](https://www.vldb.org/pvldb/vol6/p1057-wiener.pdf)。链路也一样，采样率要写在每条链路或 Span 的属性里，不同策略留下的链路各带各的采样率。查询端还原总数时按每条记录的采样率加权，也就是乘以采样率的倒数。

写成公式：按概率 $`p_i`$ 留下的第 i 条记录代表 $`1/p_i`$ 条原始记录，OpenTelemetry 把这个倒数叫调整计数（adjusted count），总数的估计是

$$\hat{N} = \sum_{i \in \text{样本}} \frac{1}{p_i}$$

这就是 Horvitz-Thompson 估计量，成立的前提是采样决策本身无偏[[29]](https://github.com/open-telemetry/opentelemetry-specification/blob/main/oteps/trace/0170-sampling-probability.md)。还原出的总数带有方差，样本越多方差越小，一分钟的样本不够时可以按小时合并[[29]](https://github.com/open-telemetry/opentelemetry-specification/blob/main/oteps/trace/0170-sampling-probability.md)。按固定概率 p 独立采样、留下 k 条（k ≈ Np）时，估计值的相对标准误差是 $`\sqrt{(1-p)/(Np)} \approx 1/\sqrt{k}`$（本文推算）。上面的例子里 1% 采样留下 10 条错误链路，还原出的约 1,000 条误差约 ±32%；要把误差压到 ±10%，要留约 100 条。

用链路统计错误率是危险的：错误全留、正常 1% 的组合下，直接数链路，错误率会被放大约 100 倍。错误率这类比例要从未采样的指标算（第 2 章的两个 Counter 相除），链路只用来看具体的请求。

| 数据 | 采样吗 | 用来回答 |
|---|---|---|
| 指标 | 不采样，已经聚合 | 错误率、延迟分位数、流量 |
| 链路 | 采样，按策略 | 具体请求的路径和耗时 |
| 日志、事件 | 可采样，每条带采样率 | 具体发生了什么，按采样率还原总数 |

采样率跟着数据走，明细和总数才能对得上。

---

## 第 8 章 · 剖析：CPU 花在哪行代码

指标告诉你 CPU 用了 70%，链路告诉你某一跳花了 300 毫秒，剖析回答这些时间具体花在哪些函数上。OpenTelemetry 把剖析称为正在形成的第四种信号，与日志、指标、链路并列[[11]](https://opentelemetry.io/docs/concepts/signals/profiles/)。

### 8.1 火焰图怎么读

火焰图由 Brendan Gregg 创建，用来可视化被剖析软件的栈追踪，让出现最频繁的代码路径能被快速、准确地识别出来[[24]](https://www.brendangregg.com/flamegraphs.html)。读法有三条：

- **纵向是调用栈**，下面是调用者，上面是被调用者；
- **横向宽度是样本占比**，一个方块越宽，采样时它在栈上出现得越多；横轴的左右顺序没有时间含义；
- **颜色通常没有含义**，只用来区分相邻的方块。

先找顶部最宽的方块，那是正在 CPU 上执行的函数；再往下看它是被谁调用的。示意：顶部最宽的是 JSON 序列化函数，往下看是从日志模块调进来的，说明 CPU 花在把日志写成 JSON 上，业务逻辑本身的开销不大。on-CPU 火焰图只采样正在 CPU 上执行的线程，线程在 `futex`、`read` 等系统调用上阻塞睡眠的时间不会直接显示为宽方块；如果 CPU 不高却延迟偏高，或火焰图里 `futex`、`read` 的系统调用开销本身异常偏宽，说明瓶颈可能在锁竞争或 I/O 等待，需要改用 off-CPU 分析（见 SRE-04 第 9 章）。

### 8.2 持续剖析：低开销所以能常开

过去的剖析是现场操作：出了问题，登上机器，跑 30 秒 `perf record`，生成一张火焰图。问题已经过去的话，就什么也抓不到。

Parca 这类持续剖析工具把剖析变成常驻的数据。它的文档说，Parca 专注于采样剖析，因为采样的开销很低，所以可以在生产环境一直开着[[25]](https://www.parca.dev/docs/overview)；项目主页也把低开销地持续采集、不需要事先知道什么时候会用到，列为它的出发点[[26]](https://www.parca.dev/)。

采样剖析的原理是统计：每隔固定的间隔记一次当前的调用栈。示意：按 99 Hz 采 60 秒，单核上约 99 × 60 = 5,940 个样本；一个函数实际占 30% 的 CPU，大约出现在 1,782 个样本里。占比越高，估计越稳；占比 0.1% 的函数只有约 6 个样本，它在图上几乎看不见，但它对整体 CPU 的影响也只有 0.1%。

### 8.3 剖析要和其他信号对上

一张孤立的火焰图只告诉你"CPU 花在这里"，说不出这是新问题还是老样子。剖析数据要能按下面几个维度切开：

| 维度 | 回答的问题 |
|---|---|
| 服务和版本 | 新版本比旧版本多花了 CPU 吗，多在哪个函数 |
| 实例或 Pod | 是全体都这样，还是某几台 |
| 时间窗 | 指标告警的那 10 分钟，火焰图长什么样 |
| 链路 | 某个慢请求在这个服务里的时间花在哪 |

示意：发布后 p99 从 120 毫秒升到 180 毫秒。指标先确认升高从新版本上线开始，并且所有实例一致；再取新旧两个版本同一时段、同样时长的剖析数据做差分，多出来的宽方块就是候选。没有旧版本的数据，就只能对着一张新图猜。

### 8.4 现场剖析和常驻剖析的分工

| | 现场剖析 | 常驻剖析 |
|---|---|---|
| 什么时候采 | 出问题时登上机器采 | 一直在采 |
| 工具 | `perf record` 加火焰图脚本 | Parca 这类持续剖析系统 |
| 能回答 | 现在 CPU 在干什么 | 任意过去时段 CPU 在干什么，和别的版本比 |
| 成本 | 只在采的那几十秒 | 常驻的采样开销和存储 |

SRE-04 第 9 章讲的是现场剖析的命令和决策树。本章把剖析当成基础设施来看：它的数据要和指标、链路共用服务名、版本、实例这些标签，才能像 8.3 那样被切开。

剖析给现状补上最细的一层：指标和链路指出哪里慢，剖析把慢落到函数上，差距才有了可以动手改的位置。

---

## 第 9 章 · 规模化的监控靠压缩和预聚合

第 3 章的存储公式里有一项是每样本字节数。这一项能小到 1–2 字节，靠的是压缩；序列数能撑到千亿量级，靠的是在写入路径上先聚合。下面看三个公开描述过的系统。

### 9.1 Gorilla：利用相邻点相似的压缩

Facebook 的 Gorilla 是一个内存时间序列数据库。论文写道，它把一种基于 XOR 的浮点压缩方法改成流式的，把时间序列压到平均每点 1.37 字节，体积缩小 12 倍[[8]](https://www.vldb.org/pvldb/vol8/p1816-teller.pdf)。按一个点 16 字节（8 字节时间戳加 8 字节值）算，16 ÷ 1.37 ≈ 11.7，与论文的 12 倍一致。论文里的系统存储的监控数据超过每分钟 7 亿个点[[8]](https://www.vldb.org/pvldb/vol8/p1816-teller.pdf)，85% 的监控数据查询由 Gorilla 提供，只有很少的查询要落到后端的 HBase[[8]](https://www.vldb.org/pvldb/vol8/p1816-teller.pdf)。

压缩能这么高，是因为监控数据的规律很强：抓取间隔基本固定，时间戳的差值几乎不变；同一条序列相邻两个值往往相同或相近，两者做 XOR 后大部分位是 0，只需记录中间少数变化的位。由此看，这种压缩对缓变的指标（CPU 使用率、队列长度）效果最好，对每次都跳变的值效果差一些。

### 9.2 Prometheus：单机存储

Prometheus 的存储文档给出的平均值是每样本 1–2 字节[[9]](https://prometheus.io/docs/prometheus/latest/storage/)。新数据先写预写日志（WAL），流量大的服务器可能保留三个以上的 WAL 文件，以保证至少有两小时的原始数据[[9]](https://prometheus.io/docs/prometheus/latest/storage/)；开启 WAL 压缩，WAL 体积大约减半，额外的 CPU 开销很小[[9]](https://prometheus.io/docs/prometheus/latest/storage/)。

| 存储部分 | 作用 | 估算时要算进去的 |
|---|---|---|
| 内存中的头块 | 最近约两小时的数据 | 活跃序列数 × 每条序列的内存 |
| WAL | 崩溃后重放 | 至少两小时的原始样本 |
| 持久化块 | 压缩后的历史数据 | 第 3 章的公式：保留秒数 × 每秒样本数 × 1–2 字节 |

由此看，单机 Prometheus 的容量上限主要由活跃序列数决定，而不是样本总数。这又回到第 3 章：控制基数，就是控制 Prometheus 能不能撑住。

### 9.3 Monarch：在写入路径上预聚合

Google 的 Monarch 是一个全球规模的内存时间序列数据库。截至 2019 年 7 月，它存储了将近 9500 亿条时间序列，用高度优化的数据结构占用约 750 TB 内存[[27]](https://www.vldb.org/pvldb/vol13/p3181-adams.pdf)；查询量保持指数增长，到 2019 年 7 月超过每秒 600 万次[[27]](https://www.vldb.org/pvldb/vol13/p3181-adams.pdf)。论文的图 11 给出了每秒写入的数据量随时间的变化[[27]](https://www.vldb.org/pvldb/vol13/p3181-adams.pdf)。

其中一个关键做法是收集时聚合（collection aggregation）：数据在写入的路上就按指定的维度合并。论文说，收集时聚合效率很高，单个 CPU 核就能聚合一百万条典型的时间序列[[27]](https://www.vldb.org/pvldb/vol13/p3181-adams.pdf)；除了少存序列省下的内存，它的 CPU 用量大约是另一种做法的 25%，另一种做法是先把原始序列写进 Monarch、通过常驻查询聚合、再把结果写回去[[27]](https://www.vldb.org/pvldb/vol13/p3181-adams.pdf)。

![压缩和预聚合，让监控规模化](assets/05-observability/fig-08.svg)

示意：一个指标按 `pod` 有 1 万个取值，其余维度共 100 种组合，原始是 100 万条序列；在写入路径上把 `pod` 聚合掉，只剩 100 条。存储、内存和查询扫描的量都按 1 万倍下降。

### 9.4 预聚合的代价

预聚合丢掉的维度找不回来。上面的例子里，聚合掉 `pod` 之后，就回答不了"是不是某一个 Pod 的问题"。所以预聚合之前要先决定：哪些维度只会被聚合掉，哪些将来可能要按它下钻。

| 维度 | 聚合掉之后 | 建议 |
|---|---|---|
| pod、instance | 回答不了"是哪一台" | 原始序列短期保留，长期只留聚合后的 |
| route、status | 回答不了"哪个接口、哪种错误" | 保留，通常是 SLO 的维度 |
| user_id 这类高基数维度 | 本来就不该进指标 | 放日志和事件（第 3、5 章） |

压缩改变的是每个点的成本，预聚合改变的是点的数量。两者都在给第 3 章那条公式里的某一项打折，打折的代价是灵活性：压缩让写入和读取多花一些 CPU，预聚合让一些问题再也问不出来。

压缩和预聚合决定了现状能记多细、能记多久：每丢掉一个维度，就少一种可以追问的现状。

## 第 10 章 · 数据新鲜度决定告警多快

### 10.1 新鲜度是告警延迟的下限

前九章讲的是信号记什么、怎么存、花多少钱，还有一个维度决定它们能不能用来告警：数据多久之后才能被查到。Google SRE Workbook 把这一条写进了对监控系统的要求里，数据要在需要时可用，新鲜度决定了出问题之后监控系统要多久才能叫到人[[2]](https://sre.google/workbook/monitoring/)。

新鲜度给告警延迟定了下限。规则写得再好，看到的也是若干秒之前的世界；数据晚到 1 分钟，最快的告警也晚 1 分钟。同一本书的另一处还提到，规则要尽量简单，检测用户请求量突变这类规则因为简单，才能很快发现一个明确、严重的异常[[1]](https://sre.google/sre-book/monitoring-distributed-systems/)。简单规则依赖的前提也是数据够新。

### 10.2 把告警路径拆成几段，逐段相加

一条指标从产生到叫醒人，大致经过这几段：应用埋点更新计数器；采集端按抓取间隔拉一次（推送模型则是按上报间隔推一次）；数据写进存储、能被查询；规则引擎按评估间隔算一次；条件成立后还要持续满 `for` 指定的时间；最后才发通知。这几段是串联的，延迟相加。

![从出事到叫人，每一段都在加延迟](assets/05-observability/fig-09.svg)

拿一组常见的配置算最坏情况（示意）：抓取间隔 15 秒、规则评估间隔 15 秒、`for: 2m`，并假设抓取到的数据马上可查。故障刚好发生在一次抓取之后，要等最多 15 秒才被下一次抓取看到；抓到之后要等最多 15 秒才赶上下一次评估；条件成立后再等 120 秒。合计：

```math
15\,\text{s} + 15\,\text{s} + 120\,\text{s} = 150\,\text{s} = 2.5\,\text{min}
```

如果数据经过远程写入、批量落盘之类的环节才能查询，这一段的延迟也要加进去。换几组参数，差别一目了然（示意，同样假设写入后立即可查）：

| 配置 | 抓取间隔 | 评估间隔 | for | 最坏告警延迟 |
|---|---|---|---|---|
| 常见示例 | 15 s | 15 s | 2 min | 15 + 15 + 120 = 150 s，即 2.5 min |
| 省成本 | 60 s | 60 s | 2 min | 60 + 60 + 120 = 240 s，即 4 min |
| 追求快 | 15 s | 15 s | 0 | 15 + 15 = 30 s |

三行里最大的一项都是 `for`。抓取间隔从 15 秒缩到 5 秒，最坏延迟只少 10 秒，采集和存储的样本数却变成 3 倍；把 `for` 从 2 分钟降到 1 分钟，延迟少 60 秒，样本数不变。由此看，压告警延迟先看 `for`，再看间隔。

### 10.3 for 是在抖动和延迟之间取舍

`for` 存在的理由是抖动。Google SRE 书里写过，经验表明告警会抖动（状态来回切换），所以规则允许设一个最短持续时间，条件持续成立这么久才发出告警[[28]](https://sre.google/sre-book/practical-alerting/)。指标在阈值附近上下波动时，没有 `for` 的规则会反复触发、恢复、再触发，值班的人每次都被叫起来，看到的却是已经恢复的状态。

`for` 的代价可以折成错误预算来算。99.9% 的 SLO、30 天窗口，整月预算是 43.2 分钟（SRE-02）。一次全量故障，从发生到告警至少 2.5 分钟，这段时间里错误照常在花预算：2.5 ÷ 43.2 ≈ 5.8%。也就是说，按上面那组 15 s 抓取 / 15 s 评估 / 2 min 持续的常见配置（注：Prometheus 内置默认值为抓取与评估间隔各 1 min、for 为 0 s），每次全量故障在有人知道之前就已经花掉近 6% 的月预算，再加上人赶到、定位、止损的时间。所以 `for` 不是越长越稳，它直接决定了“现状”这一栏的数据在差距出现后多久才变成一个动作。

另一条约束是每次叫人都要可执行[[1]](https://sre.google/sre-book/monitoring-distributed-systems/)。新鲜度和 `for` 决定的是什么时候叫人，可执行决定的是叫来之后能做什么。告警里写清楚症状、影响范围、对应的面板和 Runbook 链接，收到的人才能直接开始处理。

### 10.4 日志和链路也有新鲜度

指标之外的信号同样有路径延迟，而且通常更长。日志要经过本地缓冲、采集代理、消息队列、索引，才能被搜到；链路如果用尾部采样，Collector 要等满决策时间才决定留不留一条链路，第 7 章的默认值是 30 秒，这 30 秒加在链路可查的时间上。由此看，排障时“刚才那个请求的链路怎么查不到”，有时只是还没到。

这带来一个分工上的推论：叫人用的告警尽量建在指标上，因为指标的路径最短、最稳定；日志和链路用来在叫到人之后回答“哪个请求、哪一跳”。反过来，如果一条告警依赖日志里的关键字计数，它的延迟就是日志管道的延迟，管道一堵，告警跟着哑掉。

### 10.5 给新鲜度本身设一条监控

新鲜度会悄悄变差：采集目标变多、抓取超时、远程写入积压，都会让数据晚到，而规则引擎看到的只是“没有新数据”。Prometheus 为每个抓取目标自动生成 `up`（这次抓取是否成功）和 `scrape_duration_seconds`（抓取耗时）两条序列，可以直接拿来告警：

```promql
up == 0                                     # 目标抓不到
scrape_duration_seconds > 10                # 抓取耗时逼近 15 s 的间隔（示意阈值）
absent(up{job="checkout"})                  # 整个 job 的序列消失
```

第三条最容易漏。一个服务被下线、改名或者标签变了，它的序列直接消失，所有基于它的告警都不会触发，因为没有数据就没有“条件成立”。`absent()` 把“没有数据”本身变成一个可以告警的条件。这三条规则加上第 11 章说的“监控系统自己也要被监控”，才能确定新鲜度没有在没人注意的时候变差。

燃烧率告警把这两件事合在一起处理：用不同长度的窗口对应不同的燃烧速度，快速燃烧时短窗口快叫，慢速燃烧时长窗口防抖。具体怎么设，留给 SRE-06。

监控数据的新鲜度加上告警规则的持续时间，就是差距出现到闭环开始之间的固定延迟，这段延迟要和错误预算放在一起算。

## 第 11 章 · 反模式与边界

下面这些错误在服务小的时候看不出来，流量涨上去、实例变多之后，要么成本失控，要么数据失真。

### 11.1 常见的可观测性配置错误

| 现象 | 为什么错 | 改法 |
|---|---|---|
| 把 user_id、request_id 加成指标标签 [[3]](https://prometheus.io/docs/practices/naming/) | 每个取值都生成一组新序列，用户数一涨序列数跟着涨（第 3 章示意：50 万变 500 亿），内存和磁盘随之上涨 | 用户和请求级的明细放在日志、事件或链路里，指标只保留低基数聚合维度如服务名、方法名 |
| 对 Summary 类型指标的 p99 分位数做跨实例平均 [[5]](https://prometheus.io/docs/practices/histograms/) | Summary 是客户端计算的百分位，无法跨时间序列聚合，平均后得到错误的结果（第 4 章示意：1000 ms 和 20 ms 平均成 510 ms，真实 p99 是 1000 ms） | 用直方图（Histogram）代替 Summary，直方图的桶可以聚合；或者只看每个实例的 p99，不做跨实例合并 |
| 监控仪表板只展示平均延迟 | 平均值反映不了尾部的慢请求；少数慢实例会被多数快实例平均掉 | 展示 p50、p95、p99 三个分位数，或者用直方图展示完整分布 |
| 指标中混用毫秒和秒 [[3]](https://prometheus.io/docs/practices/naming/)，日志时间戳用不同格式 | 单位不一致导致聚合、对账时出错，单位转换的失误会导致错误的告警阈值 | 指标采用基础单位（秒、字节、米），日志时间戳统一用 ISO 8601 格式 |
| 全量链路不采样，每个请求都产生链路数据 | 链路数据量 = 请求数 × 每请求 Span 数；示意：100,000 请求/秒、每个请求 10 个 Span，就是每秒 100 万个 Span | 对链路采样；高流量系统 1% 甚至更低的采样率常常够用（第 7 章），采样率随数据一起记下 |
| 实施尾部采样但没有容量规划 | 尾部采样处理器需要在内存中保留所有链路直到决策完成，常见配置保留 50,000 条、等待 30 秒做决策，能承接的新链路速率约 50,000 ÷ 30 ≈ 1,667 条/秒，超出时链路会在决策前被挤出 | 计算系统能承载的新链路速率（内存条数 / 决策等待时间），根据实际流量选择采样率；监控尾部采样处理器的内存使用和链路丢弃率 |
| 监控系统自己没有被监控 [[2]](https://sre.google/workbook/monitoring/) | 监控系统和其他服务一样重要；它坏了，所有告警一起失效，而且没人知道 | 监控系统本身需要冗余、备份和独立的告警，包括数据摄入延迟、存储查询延迟、规则评估失败等指标 |

### 11.2 什么时候不必做全

四类信号按问题选，不按清单配。示意：一个只有三个实例、只给内部同事用的工具，黑盒探测加 RED 三个指标就能回答"坏没坏、坏了多少"；它没有跨服务的请求路径，链路回答的问题不存在，先不上。判断标准是第 1 章那张对照表：表里的问题这个服务会不会被问到，会被问到才配对应的信号。

采样也有不适用的地方。低频但影响大的事件，例如数据一致性校验失败、权限越界，按 1% 均匀采样，一天只发生一次的事件有 99% 的概率留不下来。这类事件要用规则全留（第 7 章），或者干脆不走链路，写成单独的事件。

标签要随规模调整。示意：服务刚上线时只有 20 条路由，`route` 做标签没有问题；路由涨到 1,000 条，乘上状态码和 Pod 就是另一个量级，这时把 `route` 换成按业务分组的 `route_group`，明细留在链路和日志里。Prometheus 埋点指南给的触发线可以直接用：单个指标基数超过 100，或者有可能涨到 100，就该降维或把分析挪出监控系统[[4]](https://prometheus.io/docs/practices/instrumentation/)。

Gorilla、Scuba、Monarch 的数字是各自论文报告的自家系统数据，对应各自的负载和工程投入。拿来估算自己的系统时，只能当量级参考。

### 11.3 数据失真比数据晚到更难补救

告警晚了几分钟，损失的是这几分钟的预算；数据记错了，损失的是过去所有用这份数据做的判断。采样率没跟着数据存下来，历史上按采样数据算的总数都不可信；单位混用，历史阈值比较要全部重算。可观测性配置要定期审计，至少查这三项：

| 审计项 | 查法 | 不通过时 |
|---|---|---|
| 高基数指标 | 第 3 章 3.5 的查询，序列数排前 10 的指标 | 列入降维计划，写明负责人 |
| 采样率是否随数据存下 | 随机抽 10 条链路和 10 条采样日志，看有没有采样率字段 | 补字段，旧数据标注为不可还原 |
| 告警路径延迟 | 第 10 章的逐段相加，再做一次注入实测 | 调抓取间隔、评估间隔或 `for` |

这些反模式各自让现状错在不同的地方：基数让它记不下，平均让它记偏，单位让它记错，采样率丢失让它还原不回来。

## 第 12 章 · Runbook：给一个服务配可观测性的检查清单

给新服务或老服务补齐可观测性时，按以下五组逐项核验。

### 12.1 确认观测的问题与选定的信号

- [ ] 列出服务需回答的五个关键问题：运行状态（黑盒）、错误率达标情况、延迟分布、单用户请求失败位置、CPU 热点。判定：能用一句话说明每个问题的价值及对应 SLI。
- [ ] 把每个问题映射到对应信号：状态与错误率走指标、延迟分布走直方图、单请求定位走链路与日志、CPU 热点走剖析。判定：看板或告警配置中能找到全部对应信号。
- [ ] 明确黑盒告警（面向用户症状）与白盒告警（面向内部资源或错误日志）的分工。判定：列出至少三条黑盒与三条白盒规则，每条附明确响应动作。

### 12.2 指标的类型、单位与基数规划

- [ ] 区分 Counter（请求总数、错误数、字节数）与 Gauge（连接数、内存、队列长度）。判定：代码中类型一致，Counter 用 `rate()` 查询，Gauge 直接读原值。
- [ ] 检查指标名与基础单位规范，统一使用秒（`request_duration_seconds`）和字节（`memory_usage_bytes`）。判定：PromQL 查询无需乘以 1000 做单位换算。
- [ ] 预估每个指标的标签基数上限（如 50 路由 × 5 方法 × 10 状态码 × 200 Pod = 500,000 序列；加 10 万 `user_id` 增至 500 亿）。判定：有基数上限算式，单进程单指标基数超 100 时已评估降维、预聚合或移入日志。
- [ ] 按公式估算存储（保留秒数 × 每秒样本数 × 1–2 字节；15 天、50 万序列、15 秒抓取约 43.2–86.4 GB）。判定：实际磁盘占用与估算同量级或有明确压缩率解释。

### 12.3 延迟的分布表示与聚合

- [ ] 延迟指标采用直方图而非 Summary，并配置指数或对齐 SLO 阈值的分桶策略。判定：能用 PromQL 跨实例聚合计算全局 p99。
- [ ] 确认聚合方式不丢尾部信息，先按 `le` 合并各实例桶计数再算分位数。判定：查询为 `histogram_quantile(0.99, sum by (le) (rate(request_duration_seconds_bucket[5m])))` 而非平均各实例 p99。
- [ ] 跨实例或跨地域验证分位数聚合结果（如两地域 p99 为 10 ms 和 500 ms 时合并重算而非取平均 255 ms）。判定：用第 4 章测试数据（A 1000 请求、B 100 请求）验证结果为 1000 ms 而非 510 ms。

### 12.4 链路与日志的采样策略

- [ ] 确认跨服务上下文传播采用 W3C Trace Context（`traceparent`、`tracestate`），并接入统一 SDK。判定：curl 或抓包可见标准 `traceparent` 头，日志中能检索到对应 `trace_id`。
- [ ] 制定采样策略并随数据记录采样率（高流量系统 1% 或更低常已足够）。判定：链路查询工具及关联日志中均存在采样率字段。
- [ ] 若启用尾部采样，按默认 50,000 条 / 30 秒 ≈ 1,667 条/秒的上限核算 Collector 内存与实例数。判定：Collector 丢弃率接近 0 且内存配置了告警。
- [ ] 生产日志统一采用 JSON 等结构化格式，将用户 ID、请求 ID 等高基数字段放进日志而非指标标签。判定：抽样日志均可通过 JSON 校验。

### 12.5 监控系统本身的监控与新鲜度

- [ ] 为监控系统本身配置摄入延迟、查询延迟、规则评估失败率与磁盘水位监控。判定：管理看板可见上述指标并配好独立告警。
- [ ] 逐段累加告警路径延迟（抓取间隔 + 存储写入 + 评估间隔 + `for`，如 15 s + 15 s + 2 min = 2.5 min）并折算错误预算占比。判定：书面列出各段延迟，并用故障注入实测端到端通知时间与估算同量级。
- [ ] 通过 `for` 字段为不同级别告警配置防抖持续时间。判定：告警历史无高频状态翻转，降噪规则有日志可验。
- [ ] 确保每条告警消息包含症状说明、关键指标与故障域、首步行动指引。判定：随机抽三条告警，未写过规则的值班人仅看消息即可说出第一步操作。

## 延伸阅读

- [SRE-02｜地基｜可靠性从写下目标开始：SLI、SLO 与错误预算的算术](./02-slo-math.md)：理解 SLI 和 SLO 的定义，才能设计对的可观测性指标。
- [SRE-04｜地基｜排障靠方法：USE/RED、性能分析与根因定位](./04-troubleshooting.md)：本篇讲信号的产生和存储；SRE-04 讲怎么用这些信号来快速排障。
- [SRE-06｜地基｜告警与值班：燃烧率告警、降噪与可持续 on-call](./06-alerting-oncall.md)：用本篇的信号和新鲜度设计燃烧率告警，处理降噪和值班负担。
- [SRE-21｜云原生｜云原生可观测：OpenTelemetry、eBPF 与可观测的成本](./21-cloud-native-observability.md)：OTel Collector 的部署、eBPF 采集和可观测成本的治理。

## 已知局限与修订记录

1. **算例是示意**：第 3 章的序列数和存储量、第 4 章的两个 p99、第 5 章的日志量、第 6 章的链路写入量、第 7 章的尾部采样吞吐都是按公式构造的数，用来说明量级和机制，不是任何真实系统的测量值。存储估算用的是 Prometheus 文档给的平均每样本 1–2 字节，实际值取决于数据的变化规律。
2. **经验线不是硬限制**：第 3 章 Prometheus 的"单个指标基数在 10 以下、超过 100 要换方案"是埋点指南的经验建议，针对的是一个进程暴露的单个指标，不能直接拿来判断整个监控系统的容量。
3. **工具和标准还在变**：OpenTelemetry 的 Events 和 Profiles 信号在本文核对时仍处于开发或提案阶段；Collector 尾部采样处理器的参数名和默认值以对应版本的 README 为准。照做前先查所用版本的文档。
4. **公开系统的数字有年代和语境**：Gorilla（2015）、Scuba（2013）、Dapper（2010）、Monarch（截至 2019 年 7 月）的数字来自各自论文，对应各家当时的负载和工程投入，只能当量级参考。
5. **没有覆盖的部分**：本篇没有讲具体可观测后端的选型和计费、eBPF 采集、日志全文检索的索引设计，这些放在 SRE-21。

修订记录：2026-11-28 初版。

## 参考文献

按正文首次引用顺序编号，资料核对于 2026 年 11 月。

[1] Google. Site Reliability Engineering, Ch.6 Monitoring Distributed Systems (2016) [https://sre.google/sre-book/monitoring-distributed-systems/](https://sre.google/sre-book/monitoring-distributed-systems/)

[2] Google. The Site Reliability Workbook, Ch.4 Monitoring (2018) [https://sre.google/workbook/monitoring/](https://sre.google/workbook/monitoring/)

[3] Prometheus. Metric and Label Naming [https://prometheus.io/docs/practices/naming/](https://prometheus.io/docs/practices/naming/)

[4] Prometheus. Instrumentation [https://prometheus.io/docs/practices/instrumentation/](https://prometheus.io/docs/practices/instrumentation/)

[5] Prometheus. Histograms and Summaries [https://prometheus.io/docs/practices/histograms/](https://prometheus.io/docs/practices/histograms/)

[6] OpenTelemetry. Sampling [https://opentelemetry.io/docs/concepts/sampling/](https://opentelemetry.io/docs/concepts/sampling/)

[7] Sigelman et al. Dapper, a Large-Scale Distributed Systems Tracing Infrastructure. Google (2010) [https://static.googleusercontent.com/media/research.google.com/en//pubs/archive/36356.pdf](https://static.googleusercontent.com/media/research.google.com/en//pubs/archive/36356.pdf)

[8] Pelkonen et al. Gorilla: A Fast, Scalable, In-Memory Time Series Database. VLDB 8 (2015) [https://www.vldb.org/pvldb/vol8/p1816-teller.pdf](https://www.vldb.org/pvldb/vol8/p1816-teller.pdf)

[9] Prometheus. Storage [https://prometheus.io/docs/prometheus/latest/storage/](https://prometheus.io/docs/prometheus/latest/storage/)

[10] OpenTelemetry. Signals [https://opentelemetry.io/docs/concepts/signals/](https://opentelemetry.io/docs/concepts/signals/)

[11] OpenTelemetry. Profiles [https://opentelemetry.io/docs/concepts/signals/profiles/](https://opentelemetry.io/docs/concepts/signals/profiles/)

[12] Prometheus. Data Model [https://prometheus.io/docs/concepts/data_model/](https://prometheus.io/docs/concepts/data_model/)

[13] OpenTelemetry. Metrics [https://opentelemetry.io/docs/concepts/signals/metrics/](https://opentelemetry.io/docs/concepts/signals/metrics/)

[14] Prometheus. Metric Types [https://prometheus.io/docs/concepts/metric_types/](https://prometheus.io/docs/concepts/metric_types/)

[15] Prometheus. Native Histograms [https://prometheus.io/docs/specs/native_histograms/](https://prometheus.io/docs/specs/native_histograms/)

[16] Tene, Gil. HdrHistogram. GitHub [https://raw.githubusercontent.com/HdrHistogram/HdrHistogram/master/README.md](https://raw.githubusercontent.com/HdrHistogram/HdrHistogram/master/README.md)

[17] Tene, Gil. wrk2 - A HTTP benchmarking tool. GitHub (2014) [https://raw.githubusercontent.com/giltene/wrk2/master/README.md](https://raw.githubusercontent.com/giltene/wrk2/master/README.md)

[18] OpenTelemetry. Logs [https://opentelemetry.io/docs/concepts/signals/logs/](https://opentelemetry.io/docs/concepts/signals/logs/)

[19] OpenTelemetry. Logs Data Model [https://opentelemetry.io/docs/specs/otel/logs/data-model/](https://opentelemetry.io/docs/specs/otel/logs/data-model/)

[20] Abraham et al. Scuba: Diving Into Data At Facebook. VLDB 6 (2013) [https://www.vldb.org/pvldb/vol6/p1057-wiener.pdf](https://www.vldb.org/pvldb/vol6/p1057-wiener.pdf)

[21] OpenTelemetry. Traces [https://opentelemetry.io/docs/concepts/signals/traces/](https://opentelemetry.io/docs/concepts/signals/traces/)

[22] W3C. Trace Context (2021) [https://www.w3.org/TR/trace-context/](https://www.w3.org/TR/trace-context/)

[23] OpenTelemetry. Tail Sampling Processor. GitHub [https://raw.githubusercontent.com/open-telemetry/opentelemetry-collector-contrib/main/processor/tailsamplingprocessor/README.md](https://raw.githubusercontent.com/open-telemetry/opentelemetry-collector-contrib/main/processor/tailsamplingprocessor/README.md)

[24] Gregg, Brendan. Flame Graphs [https://www.brendangregg.com/flamegraphs.html](https://www.brendangregg.com/flamegraphs.html)

[25] Parca. Overview [https://www.parca.dev/docs/overview](https://www.parca.dev/docs/overview)

[26] Parca. Open Source Infrastructure-wide Continuous Profiling [https://www.parca.dev/](https://www.parca.dev/)

[27] Adams et al. Monarch: Google's Planet-Scale In-Memory Time Series Database. VLDB 13 (2020) [https://www.vldb.org/pvldb/vol13/p3181-adams.pdf](https://www.vldb.org/pvldb/vol13/p3181-adams.pdf)

[28] Google. Site Reliability Engineering, Ch.10 Practical Alerting from Time-Series Data (2016) [https://sre.google/sre-book/practical-alerting/](https://sre.google/sre-book/practical-alerting/)

[29] OpenTelemetry. OTEP 0170: Probability sampling of telemetry events [https://github.com/open-telemetry/opentelemetry-specification/blob/main/oteps/trace/0170-sampling-probability.md](https://github.com/open-telemetry/opentelemetry-specification/blob/main/oteps/trace/0170-sampling-probability.md)

---

上一篇：[SRE-04｜地基｜排障靠方法：USE/RED、性能分析与根因定位](./04-troubleshooting.md) · [目录](./README.md) · 下一篇：[SRE-06｜地基｜告警与值班：燃烧率告警、降噪与可持续 on-call](./06-alerting-oncall.md)
