# SRE-28｜索引｜可靠性算术速查：七组公式、适用条件与复算脚本

> 本卷将散落在 30 篇正文里的可靠性算式归拢为七组速查公式，逐条写明变量、适用前提、失效边界、书中原算例与直接复算命令。
>
> 所有算例均可通过 `tools/arith.py` 复现；全书 30 篇正文（SRE-01 至 SRE-26、SRE-29 至 SRE-32）还配套了独立脚本 `calc/NN.py`，可直接运行无参报告、`--selftest` 断言与 `--json` 输出，或经 `tools/arith.py run <NN|all>` 统一调度。标「本文推算」的为同公式换参，标「示意」的为假设数字。

## 核心结论

- **几个 9 先换成分钟再讨论**。30 天的窗口是 43,200 分钟，99.9% 的预算是 43.2 分钟，每加一个 9 再除以 10[[1]](https://sre.google/sre-book/availability-table/)；燃烧率 14.4 的含义是 1 小时花掉 2% 的月预算，50 小时花完[[2]](https://sre.google/workbook/alerting-on-slos/)。
- **串联相乘，并联相减，前提都是独立**。10 个 99.9% 的硬依赖串起来只剩约 99.0%[[3]](https://research.google/pubs/the-calculus-of-service-availability/)；两个 99% 的副本独立时并联是 99.99%，只要有 0.5% 的时间一起坏，就掉到 99.50%，再加副本也压不下去（SRE-03 算例）。
- **扇出把小概率放大**。每台 1% 慢，扇出 100 台时 63.4% 的请求至少碰上一台慢的[[4]](https://www.barroso.org/publications/TheTailAtScale.pdf)；分位数不能取平均，两个 p99 的均值 510 毫秒，合并后的真实 p99 是 1,000 毫秒（SRE-05 算例）。
- **利用率接近 1 时等待发散**。M/M/1 模型下响应时间是 $`S/(1-\rho)`$[[5]](https://www.win.tue.nl/~iadan/queueing.pdf)，10 毫秒的服务在 90% 利用率时平均 100 毫秒，99% 时 1,000 毫秒；三层各重试 3 次，下游最多收到 64 倍的尝试[[6]](https://sre.google/sre-book/addressing-cascading-failures/)。
- **判定靠统计，样本量先算**。1% 金丝雀、基线错误率 0.1%，要检出升到 0.2%，按 90% 功效算要 23,127 个请求（SRE-09 算例）；零失败的 n 次试验只能说明失败率的 95% 上限约为 3/n[[7]](https://pubmed.ncbi.nlm.nih.gov/6827763/)。
- **估计值带误差**。1% 采样下只剩 10 条的链路，计数的相对误差约 ±32%（SRE-05 算例）；两组共 1,000 起事故（每组 500 起），MTTR 缩短 10% 仍然落在 90% 置信区间里[[8]](https://static.googleusercontent.com/media/sre.google/en//static/pdf/IncidentMeticsInSre.pdf)（按正态近似复算，每组 1,000 起时同样分辨不出，见 6.3 节）。
- **容灾目标是加法和二项分布**。RTO 是检测、通知、决策、恢复四段之和；单成员 1% 不可用时，4 个成员丢多数派的概率是 3 个成员的约 2 倍，5 个成员低约 30 倍（SRE-14 算例）。

![可靠性算术分七组，每组一个最常见的误用](assets/28-reliability-arithmetic/fig-01.svg)

| 章 | 公式组 | 回答的问题 | 主要出处 |
|---|---|---|---|
| 1 | 错误预算与燃烧率 | 能坏多久，按现在的速度多久花完 | [SRE-02](./02-slo-math.md)、[SRE-06](./06-alerting-oncall.md) |
| 2 | 串联、并联、多数派、共因 | 依赖和副本组合起来还剩几个 9 | [SRE-03](./03-failure-domains.md)、[SRE-23](./23-ai-infra-reliability.md) |
| 3 | 扇出与分位数 | 一个请求碰上慢节点的概率，p99 能不能合并 | [SRE-04](./04-troubleshooting.md)、[SRE-05](./05-observability.md) |
| 4 | 排队、水位与过载 | 利用率多高开始排队，重试放大多少倍 | [SRE-10](./10-capacity-overload.md)、[SRE-15](./15-dependency-governance.md) |
| 5 | 检验与判定 | 金丝雀看多久，零失败说明什么，误报有多少 | [SRE-09](./09-change-management.md)、[SRE-24](./24-aiops-to-agents.md) |
| 6 | 采样与度量误差 | 估计值离真值有多远，MTTR 的变化是不是噪声 | [SRE-05](./05-observability.md)、[SRE-17](./17-reliability-metrics.md) |
| 7 | 容灾目标与复制 | RTO 怎么拆，丢多少写入，几个成员够用 | [SRE-11](./11-dr-objectives.md)、[SRE-14](./14-data-plane-ha.md) |

## 第 1 章 · 几个 9 换成分钟，燃烧率换成小时

### 1.1 错误预算

$$\text{错误预算} = (1 - \text{SLO}) \times \text{窗口内的总事件数}$$

事件可以是请求，也可以是分钟[[9]](https://sre.google/workbook/implementing-slos/)。按时间算时，30 天是 30 × 24 × 60 = 43,200 分钟，一年按 365 天是 525,600 分钟[[1]](https://sre.google/sre-book/availability-table/)。几个常用档位如下（本文推算，按 30 天）：

| SLO | 每月可坏时间 | 每天可坏时间 |
|---|---|---|
| 99% | 432 分钟（7.2 小时） | 14.4 分钟 |
| 99.5% | 216 分钟（3.6 小时） | 7.2 分钟 |
| 99.9% | 43.2 分钟 | 1.44 分钟 |
| 99.95% | 21.6 分钟 | 43.2 秒 |
| 99.99% | 4.32 分钟 | 8.64 秒 |
| 99.999% | 0.432 分钟（约 26 秒） | 约 0.86 秒 |

![每加一个 9，每月可坏时间除以 10](assets/28-reliability-arithmetic/fig-02.svg)

前提是窗口固定、事件均匀。两个口径会给出不同的数：SRE-02 的示意算例里，一次 10 分钟的全挂落在 3 倍平均流量的高峰上，时间口径损失 10 ÷ 43,200 = 0.0231%，请求口径损失 (10 × 3) ÷ 43,200 = 0.0694%，差 3 倍。失效的情况有两种。一是低流量服务：SRE-06 的例子里每小时只有 10 个请求，一次失败就是该小时 10% 的错误率，30 天只允许 7.2 个失败，按比例算的告警会被单个请求触发。二是窗口外的停机：内部 SLO 99.9% 不含每月 60 分钟维护时，用户最多可能遇到 103.2 分钟不可用，对外承诺要低到 1 − 103.2 ÷ 43,200 ≈ 99.76%（SRE-02 算例）。

复算：`python3 tools/arith.py budget 99.9`。

### 1.2 燃烧率

$$\text{BR} = \frac{\text{实际错误率}}{1 - \text{SLO}}$$

燃烧率 1 表示窗口结束时恰好花完预算[[2]](https://sre.google/workbook/alerting-on-slos/)。30 天窗口有 720 小时，所以燃烧率 BR 下 1 小时花掉 BR ÷ 720 的预算，花完要 720 ÷ BR 小时。SRE-02 的算例：SLO 99.9%、错误率 1.44% 时，燃烧率 1.44% ÷ 0.1% = 14.4，1 小时消耗 14.4 ÷ 720 = 2%，50 小时花完。

多窗口告警的三档起点都从这个式子来[[2]](https://sre.google/workbook/alerting-on-slos/)：1 小时消耗 2% 对应燃烧率 14.4，6 小时消耗 5% 对应 6，3 天消耗 10% 对应 1；前两档分页，第三档开工单，短窗口取长窗口的 1/12。

检测时间要单独算。SRE-06 给出的近似是：

$$\text{触发时间} \approx \text{窗口长度} \times \frac{\text{阈值错误率}}{\text{实际错误率}}$$

对 1 小时 / 14.4 的规则，阈值错误率是 1.44%：全量故障（100% 错误）约 52 秒触发，10% 错误约 8.6 分钟，2% 错误约 43.2 分钟（SRE-06 示意）。前提是错误率在窗口里恒定；故障刚开始时错误率爬升，触发会更晚。燃烧率高不等于影响大：同样 14.4 的燃烧率，在 99.99% 的服务上对应 0.144% 的错误率，在 99% 的服务上对应 14.4%。

复算：`python3 tools/arith.py burn 99.9 1.44`。

## 第 2 章 · 串联相乘，并联相减，共因故障让副本失效

### 2.1 串联

$$A_{\text{系统}} = \prod_{i=1}^{n} A_i$$

一个请求要经过的每个硬依赖都可用，请求才成功，所以可用率相乘[[3]](https://research.google/pubs/the-calculus-of-service-availability/)。SRE-02 和 SRE-03 的算例：$`0.999^{10} \approx 0.99004`$，10 个 99.9% 的硬依赖串起来剩约 99.0%，每月不可用时间从 43.2 分钟变成约 7.2 小时；10 个 99.99% 的依赖乘下来是 $`0.9999^{10} \approx 0.99900`$，正好用完一个 99.9% 服务自己的目标。

反推每个依赖的下限：

$$A_{\text{依赖}} \ge A_{\text{目标}}^{1/n}$$

目标 99.9%、10 个依赖时每个至少 $`0.999^{1/10} \approx 99.99\%`$；目标 99.95%、5 个依赖时每个至少 $`0.9995^{1/5} \approx 99.990\%`$（SRE-02 算例）。前提是故障相互独立、请求真的要经过每一个依赖。有降级路径的软依赖不进乘积，所以把硬依赖改成软依赖，是提高串联可用率最直接的办法。

复算：`python3 tools/arith.py series 99.9 99.9 99.9`（参数写几个就是几个依赖）。

### 2.2 并联与 k-of-n

$$U_{\text{系统}} = \prod_{i=1}^{n} U_i, \qquad A_{\text{系统}} = 1 - \prod_{i=1}^{n} (1 - A_i)$$

任一副本可用就能服务时，全部不可用的概率相乘。两个 99% 的副本独立时是 $`1 - 0.01^2 = 99.99\%`$，不可用率从单副本的 1% 降到 0.01%。

需要 n 个里至少 k 个可用时，用二项分布：

$$A = \sum_{i=k}^{n} \binom{n}{i} p^{i} (1-p)^{n-i}$$

这里 p 是单个副本的可用率。SRE-03 按每个副本 99% 算：2-of-3 是 99.9702%，3-of-4 是 99.9408%，3-of-5 是 99.9990%。4 个节点的多数派是 3 个，和 3 节点一样只能容忍坏 1 个，多了一台可能坏的机器，可用率反而更低。

并联的前提有两条：副本独立，切换本身可靠。切换逻辑、负载均衡、健康检查都是串在并联前面的单点，它们的可用率要乘到结果上。

复算：`python3 tools/arith.py parallel 99 99`，`python3 tools/arith.py kofn 3 2 99`。

### 2.3 共因故障

把不可用率 u 拆成所有副本一起坏的部分 c 和各自独立的部分，独立部分是 $`q = (u - c)/(1 - c)`$：

$$U = c + (1 - c) \times q^{n}$$

SRE-03 的算例：两个副本各 1% 不可用，其中 0.5% 是一起坏（同机架、同配置、同版本缺陷），$`U = 0.005 + (1 - 0.005) \times 0.00503^2 \approx 0.005025`$，可用率 99.4975%（不可用率 0.5025%），不可用率是独立假设下 0.01% 的约 50 倍。加到 3 个副本是 99.5000%（不可用率 0.5%，本文推算），独立部分已经可以忽略，剩下的全是共因。

![加副本压不下共因故障：不可用率停在 0.5%](assets/28-reliability-arithmetic/fig-03.svg)

实测数据支持这个结论。Google 对分布式存储的研究里，三副本条带考虑相关故障时的 MTTF 是 6.82 × 10⁶ 天（约 1.9 万年），不计相关故障时是 1.35 × 10⁹ 天（约 370 万年），差约 198 倍[[10]](https://www.usenix.org/legacy/event/osdi10/tech/full_papers/Ford.pdf)。所以副本要放在不同的故障域里：不同机架、不同可用区、不同的发布批次。

复算：`python3 tools/arith.py common 2 1 0.5`。

### 2.4 全部都要在线：切片可用率

同步训练作业是串联的极端：作业占用的每台主机都要在线。TPU v4 的一台 4096 芯片超算约有 1000 台主机，论文说没有光交换时主机可用率要到 99.9% 才能让大切片有像样的 goodput[[11]](https://arxiv.org/pdf/2304.01433)。SRE-23 按独立假设算了切片能跑起来的概率 $`A^{\text{主机数}}`$：

| 切片芯片数 | 主机数 | 主机可用率 99.0% | 99.5% | 99.9% |
|---|---|---|---|---|
| 64 | 16 | 85.15% | 92.29% | 98.41% |
| 1024 | 256 | 7.63% | 27.71% | 77.40% |
| 4096 | 1024 | 约 0 | 0.59% | 35.90% |

主机数到 1000 量级时，单机可用率的第三个 9 决定作业能不能起来。有了光交换，99.0% 和 99.5% 对大多数切片规模也能接受[[11]](https://arxiv.org/pdf/2304.01433)：调度器可以绕开坏主机重新拼出切片，作业不再要求同一批主机全部在线，这个乘积就不再成立（推论）。

复算：`python3 tools/arith.py slice 99.9 1024`。

## 第 3 章 · 扇出把小概率放大，分位数不能取平均

### 3.1 扇出

$$P(\text{至少碰上一个慢节点}) = 1 - (1 - p)^{N}$$

一个请求并行查 N 个后端，每个后端有 p 的概率慢。Tail at Scale 的例子：每台 1% 的请求超过 1 秒，扇出 100 台时，$`0.99^{100} \approx 0.366`$，63.4% 的用户请求至少碰上一台慢的；2,000 台、每台万分之一慢时是 $`1 - (1 - 10^{-4})^{2000} \approx 18.1\%`$[[4]](https://www.barroso.org/publications/TheTailAtScale.pdf)。SRE-04 的示意：扇出 50、每个后端 1% 超过 100 毫秒，用户请求里 39.5% 碰上慢的。

![扇出 100 时，1% 的慢节点拖慢 63% 的请求](assets/28-reliability-arithmetic/fig-04.svg)

前提是各后端的慢相互独立。共享的交换机、垃圾回收同时触发、同一个热分片，都会让慢节点扎堆，这时实际比例可能低于公式（慢集中在少数请求上），也可能高于公式（一慢全慢）。公式给出的是独立时的基准，偏离它本身就是一条线索。这个式子决定了大扇出服务的叶子节点 SLO 要定在比根节点高得多的分位上：根要 p99，叶子就要看 p99.9 甚至 p99.99。

复算：`python3 tools/arith.py fanout 1 100`。

### 3.2 分位数不能取平均

SRE-05 的示意：实例 A 有 1,000 个请求，其中 15 个用时 1,000 毫秒，p99 是 1,000 毫秒；实例 B 有 100 个请求，全部 20 毫秒，p99 是 20 毫秒。两个 p99 的平均是 (1,000 + 20) ÷ 2 = 510 毫秒；合并 1,100 个请求，最慢的 1% 是 11 个，都在 1,000 毫秒，真实 p99 是 1,000 毫秒。分位数不满足加法，跨实例、跨时间窗口都不能平均。可合并的是直方图的桶计数：先把各实例的桶加起来，再从合并后的分布里算分位数[[12]](https://prometheus.io/docs/practices/histograms/)。Summary 在客户端算好的分位数无法再聚合[[12]](https://prometheus.io/docs/practices/histograms/)，跨实例看尾延迟时要用直方图。同样的道理适用于「各区域可用率取平均」：流量不同的区域要按请求数加权，或者分区域分别看。

### 3.3 测量方式改变分位数

完整链路压测工具在服务卡顿时会停下来等响应，卡顿期间本该发出的请求没有被记录，这个问题叫协调遗漏（coordinated omission），wrk2 的做法是按理想发送时刻计算每个请求的延迟[[13]](https://raw.githubusercontent.com/giltene/wrk2/master/README.md)。SRE-04 的示意：压测 100 秒，每 10 毫秒发一个请求，服务在第 50 秒卡住 1 秒。完整链路工具只记下 9,901 个样本，p99.9 是 10 毫秒，超过 100 毫秒的只占 0.01%；按理想发送时刻校正后是 10,000 个样本，p99.9 是 910 毫秒，超过 100 毫秒的占 0.90%。公式没错，样本先错了。压测和合成监控要按固定速率发请求，再谈分位数。

## 第 4 章 · 利用率接近 1 时等待发散，重试把负载乘上去

### 4.1 Little 定律

$$L = \lambda \times W$$

系统里平均的在途请求数 L，等于到达率 λ 乘以每个请求的平均停留时间 W[[14]](https://people.cs.umass.edu/~emery/classes/cmpsci691st/readings/OS/Littles-Law-50-Years-Later.pdf)。它只要求系统稳定（长期看进出相等），对到达分布和服务分布没有要求，所以是这一组里适用面最广的一条。SRE-15 的示意：每秒 1,000 个请求要调一个依赖，依赖延迟是 10 毫秒、100 毫秒、1,000 毫秒时，在途请求分别是 10、100、1,000 个。依赖变慢 100 倍，占着的线程、连接和内存也多 100 倍，这是慢依赖拖垮调用方的算术。

复算：`python3 tools/arith.py little 1000 0.1`。

### 4.2 M/M/1 的响应时间

$$R = \frac{S}{1 - \rho}$$

S 是服务时间，ρ 是利用率[[5]](https://www.win.tue.nl/~iadan/queueing.pdf)。SRE-10 按 S = 10 毫秒算：

| 利用率 ρ | 平均响应时间 |
|---|---|
| 50% | 20 毫秒 |
| 70% | 33.3 毫秒 |
| 80% | 50 毫秒 |
| 90% | 100 毫秒 |
| 95% | 200 毫秒 |
| 99% | 1,000 毫秒 |

![利用率从 90% 到 99%，响应时间从 100 毫秒涨到 1,000 毫秒](assets/28-reliability-arithmetic/fig-05.svg)

前提是泊松到达、指数服务时间、单个服务台、队列不限长。真实服务多半不满足：多核是多个服务台，曲线拐得更晚；到达有突发，曲线拐得更早；队列有上限时，超出的请求被拒绝而不是等待。数值不能照搬，形状可以：利用率接近 1 时等待时间发散，最后 10 个百分点的利用率换来的是成倍的延迟。容量的水位线定在哪里，要用压测找到真实拐点。

复算：`python3 tools/arith.py mm1 10 90`。

### 4.3 水位线

$$\text{平时利用率上限} = \frac{r - 1}{r}$$

r 是对等的故障域个数。丢一个故障域时，剩下 r − 1 个要接住全部流量，平时每个只能用到 (r − 1)/r。两个可用区是 50%，三个是 66.7%，四个是 75%（SRE-12 算例）。AWS 的静态稳定性做法是三个可用区时超配 50%，每个可用区只跑到压测能力的约 66%，丢一个可用区不用临时扩容[[15]](https://aws.amazon.com/builders-library/static-stability-using-availability-zones/)。SRE-10 的验算：三个区各 66.7%，丢一个后 66.7% × 3 ÷ 2 = 100%，剩下两个区刚好满载，4.2 节的排队曲线在这里已经陡到不可用，所以 66.7% 是上限，不是目标。希望丢一个区后剩余区域不超过 90%，平时只能跑到 90% × 2 ÷ 3 = 60%（SRE-10 示意）。

前提是故障域对等、流量能均匀转移。故障域大小不一时，按最大的那个算；切换期间的重试、缓存冷启动要再加一层余量。

复算：`python3 tools/arith.py headroom 3`。

### 4.4 重试放大

$$\text{最底层的尝试次数} = (1 + r)^{d}$$

r 是每层的重试次数，d 是层数。数据库过载时，后端、前端和浏览器脚本三层各重试 3 次（每层 4 次尝试），两层叠起来是 $`4^2 = 16`$ 次，三层时一次用户操作在数据库上最多产生 $`4^3 = 64`$ 次尝试[[6]](https://sre.google/sre-book/addressing-cascading-failures/)。只在一层重试也有放大：Marc Brooker 的模拟里，下游 100% 失败时，每次调用最多重试 N 次的系统做的功是平时的 1 + N 倍[[16]](https://brooker.co.za/blog/2022/02/28/retries.html)。

![每层重试 3 次，三层叠起来是 64 倍](assets/28-reliability-arithmetic/fig-06.svg)

令牌桶式的重试预算把放大限制在一个比例上。gRPC 的重试节流是每个失败减 1 个令牌、每个成功加 tokenRatio 个[[17]](https://raw.githubusercontent.com/grpc/proposal/master/A6-client-retries.md)；SRE-15 按示例配置 tokenRatio 0.1 推出，失败率为 p 时令牌平均变化 (1 − p) × 0.1 − p，令其为零得 p = 0.1 / 1.1 ≈ 9.09%：失败率高于这个值，重试会被暂停。

复算：`python3 tools/arith.py retry 3 3`。

### 4.5 客户端自适应节流

$$P_{\text{拒绝}} = \max\left(0, \frac{\text{requests} - K \times \text{accepts}}{\text{requests} + 1}\right)$$

客户端记录自己发出的请求数和后端接受的请求数，K 是倍数，书里的例子取 2[[18]](https://sre.google/sre-book/handling-overload/)。后端正常时 accepts 接近 requests，拒绝概率为 0；后端开始拒绝时，客户端在本地先丢掉一部分，不再把注定被拒的请求发出去。SRE-10 的验算：requests = 1,000、accepts = 400 时，拒绝概率 (1,000 − 800) ÷ 1,001 ≈ 20%。K 调大，节流更宽松，更多注定被拒的请求会到达后端；K 调小，节流更激进[[18]](https://sre.google/sre-book/handling-overload/)。

复算：`python3 tools/arith.py throttle 1000 400 2`。

### 4.6 检查悖论：轮询的平均等待

轮询间隔不固定时，一个随机时刻到达的事件平均要等 $`E[T^2]/(2E[T])`$，比平均间隔的一半长，因为长间隔更容易「接住」到达的事件。Argo CD 默认每 120 秒加最多 60 秒的随机抖动轮询一次 Git[[19]](https://argo-cd.readthedocs.io/en/stable/faq/)，SRE-20 按 120 到 180 秒均匀分布算出平均等待 76 秒，比 75 秒略长，最坏 180 秒。这一条在 GitOps 同步、指标抓取、健康检查等所有「隔一段时间看一次」的机制上都适用：检测时间的上限是间隔，平均值要按这个式子算。

复算：`python3 tools/arith.py wait 120 180`。

## 第 5 章 · 判定靠统计：先算样本量，再定观察时长

### 5.1 泊松近似的 z 值

$$z = \frac{\text{观测错误数} - \text{期望错误数}}{\sqrt{\text{期望错误数}}}$$

错误数近似服从泊松分布，方差等于均值，所以用期望的平方根作标准差。SRE-09 的场景：总流量 10,000 QPS，金丝雀承载 1%（100 QPS），基线错误率 0.1%。新版本错误率 0.2% 时，1 分钟 6,000 个请求，期望 6 个错误、实际 12 个，z ≈ 2.45；10 分钟 z ≈ 7.75；30 分钟 z ≈ 13.4（本文推算，按同一公式）。z 随观察时长的平方根增长，时长翻 4 倍，z 翻 2 倍。

两点前提。第一，把基线 0.1% 当成已知常数；实际要和同一时段的对照组比，见 5.2。第二，z 是期望值，单次观察会围着它波动。判定阈值取 z > 3（单侧 p ≈ 0.00135，即 1 分钟内至少 14 个错误）时，错误率翻倍到 0.2%（期望 12 个错误、期望 z 2.45）的回归被检出的概率按泊松分布只有约 32%（本文推算；若按零假设单位方差正态近似则为 29%）：期望 z 低于或接近阈值时，单次观察很难稳定检出。

复算：`python3 tools/arith.py canary 6000 0.1 0.2`。

### 5.2 两样本比较

$$z = \frac{\hat{p}_1 - \hat{p}_2}{\sqrt{\hat{p}(1-\hat{p})\left(\frac{1}{n_1} + \frac{1}{n_2}\right)}}$$

$`\hat{p}`$ 是两组合并后的错误率[[20]](https://www.itl.nist.gov/div898/handbook/prc/section3/prc33.htm)。SRE-09 §3.6 的算例：金丝雀 1 分钟 6,000 个请求、12 个错误，对照组是其余 99% 的流量（594,000 个请求、594 个错误），z ≈ 2.43，和泊松近似的 2.45 几乎相同，因为对照组大到可以当常数。对照组和金丝雀一样大时（各 1%），1、10、30 分钟的 z 只有 1.42、4.48、7.75，要多花约 3 倍时间才能达到同样的 z，$`(2.45/1.42)^2 \approx 3.0`$。要和同一时段的对照组比，是因为时间本身是指标变化的最大来源之一，降级也可能同时发生在对照组上[[21]](https://sre.google/workbook/canarying-releases/)。

复算：`python3 tools/arith.py twosample 12 6000 594 594000`。

### 5.3 样本量

$$N \ge \left(\frac{z_{1-\alpha}\sqrt{p_0(1-p_0)} + z_{1-\beta}\sqrt{p_1(1-p_1)}}{\delta}\right)^2$$

$`p_0`$ 是基线错误率，$`p_1`$ 是要检出的错误率，$`\delta = p_1 - p_0`$[[22]](https://www.itl.nist.gov/div898/handbook/prc/section2/prc242.htm)。SRE-09 取单侧 $`z_{1-\alpha} = 3`$、功效 90%（$`z_{1-\beta} \approx 1.28`$），基线 0.1%：

| 要检出的错误率 | 所需请求数 | 100 QPS 的金丝雀 | 500 QPS 的金丝雀 |
|---|---|---|---|
| 0.5%（5 倍） | 2,144 | 0.4 分钟 | 0.1 分钟 |
| 0.2%（2 倍） | 23,127 | 3.9 分钟 | 0.8 分钟 |
| 0.15%（1.5 倍） | 83,425 | 13.9 分钟 | 2.8 分钟 |

![从 0.1% 升到 0.2%，要 23,127 个请求才能检出](assets/28-reliability-arithmetic/fig-07.svg)

δ 在分母上平方：要检出的回归缩小一半，所需样本约涨到 4 倍。从 0.2% 到 0.15%，δ 从 0.1 个百分点减到 0.05 个，样本从 23,127 涨到 83,425，约 3.6 倍。金丝雀的时长由这张表决定：先定要检出的最小回归，再按金丝雀的流量换算成分钟。这个式子比的是已知基线，换成两样本比较时样本量更大。

复算：`python3 tools/arith.py samplesize 0.1 0.2`。

### 5.4 零失败说明什么

n 次独立试验没有一次失败，失败率的单侧 95% 置信上限是：

$$p_{\text{上限}} = 1 - 0.05^{1/n} \approx \frac{3}{n}$$

近似式就是「三法则」，n 较大时误差很小[[7]](https://pubmed.ncbi.nlm.nih.gov/6827763/)。示意：一套切换流程连续 20 次演练都成功，只能说失败率的 95% 上限约 13.9%（三法则给 15%）；300 次都成功，上限约 1.0%。10 次成功的上限是 25.9%（本文推算）。演练报告写「零失败」时，要同时写演练次数，读者才知道这句话有多少分量。前提是每次试验独立、条件相同；同一套环境、同一个脚本跑 20 遍，相当于远少于 20 次独立试验。

复算：`python3 tools/arith.py zero 20`。

### 5.5 多重比较

$$P(\text{至少一次误报}) = 1 - (1 - \alpha)^{m}$$

一次评估看 m 个指标，每个的误报率是 α。示意：金丝雀同时看 20 个指标，每个按 5% 的显著性判定，至少一个误报的概率是 64.15%；阈值收紧到 z > 3（α ≈ 0.135%）时是 2.67%（本文推算）。指标越多，判定阈值越要收紧，或者只让少数几个主指标参与自动回滚。

复算：`python3 tools/arith.py falsepos 5 20`。

### 5.6 基率：告警里真的有多少

$$\text{告警中真告警的占比} = \frac{\text{真检出数}}{\text{真检出数} + \text{检查次数} \times \alpha}$$

SRE-24 的算例：1,000 条时间序列每分钟检查一次，每天 1,440,000 次检查；每天实际发生的异常 5 次，检出率 90%，即 4.5 次。每次检查误报率 0.1% 时，每天 1,440 条误报，告警里真的只占 0.31%；误报率降到 0.01%，每天还有 144 条误报，真告警占 3.03%；再降到 0.001%，是 14.4 条误报、真告警占 23.8%（本文推算）。

![误报率 0.1% 时，告警里只有 0.31% 是真的](assets/28-reliability-arithmetic/fig-08.svg)

异常很少时，检查次数乘以一个很小的误报率仍然远大于真异常数。评估一个异常检测算法，只看「误报率 0.1%」不够，要乘上检查次数换成每天多少条，再和值班能处理的数量比。

复算：`python3 tools/arith.py precision 1440000 0.1 4.5`。

## 第 6 章 · 估计值带误差：采样、均值和置信区间

### 6.1 采样计数

$$\hat{N} = \sum_{i \in \text{样本}} \frac{1}{p_i}$$

每条被保留的数据代表 $`1/p_i`$ 条原始数据，$`p_i`$ 是它被采中的概率。这是 Horvitz-Thompson 估计，OpenTelemetry 的概率采样规范把 $`1/p`$ 叫作调整计数（adjusted count），要求采样决定和数据内容无关，估计才无偏[[23]](https://github.com/open-telemetry/opentelemetry-specification/blob/main/oteps/trace/0170-sampling-probability.md)。

无偏不等于准。独立按概率 p 采样时，估计的相对标准误是：

$$\frac{\text{SE}(\hat{N})}{N} = \sqrt{\frac{1-p}{Np}} \approx \frac{1}{\sqrt{k}}$$

k 是保留下来的条数（本文推算）。SRE-05 的算例：1% 采样下，一类真实 1,000 条的链路只剩约 10 条，计数的相对误差约 ±32%；要把误差压到 ±10%，要保留约 100 条。持续剖析是同一回事：按 99 Hz 采 60 秒约 5,940 个样本，占 0.1% CPU 的函数只有约 6 个样本（SRE-05 示意），相对误差约 ±41%（本文推算）。按小时合并、按服务汇总可以增加 k；按用户、按接口切得越细，每个格子里的 k 越小，误差越大。尾部采样按内容决定保留时，每条链路的保留概率不再是固定的 p，再用 $`1/p`$ 推总数会有偏（推论）。

复算：`python3 tools/arith.py sampling 1 1000`。

### 6.2 均值对极端值敏感

SRE-07 的算例：10 起事故的恢复时间是 5、8、12、15、20、30、45、60、240、600 分钟，均值 103.5 分钟，中位数 25 分钟。把最长的 600 分钟换成 60 分钟，均值降到 49.5 分钟，降了 52%，中位数还是 25 分钟。事故时长的分布右偏，一起长事故就能决定均值。看趋势用中位数或分位数，均值的变化先查是不是一两起事故造成的。

### 6.3 MTTR 的置信区间

两组各 N 起事故，组均值之差的标准差是 $`\sigma\sqrt{2/N}`$，90% 置信区间的半宽：

$$h = 1.645 \times \sigma \sqrt{\frac{2}{N}}$$

Davidovič 的报告从同一批事故里反复随机抽两组、算 MTTR 之差，结论是即使两组共有一千起事故（每组 500 起），10% 的缩短仍落在 90% 置信区间里[[8]](https://static.googleusercontent.com/media/sre.google/en//static/pdf/IncidentMeticsInSre.pdf)。SRE-17 用报告里的一组数据做正态近似复算：均值 146 分钟、标准差 316 分钟，要分辨的 10% 是 14.6 分钟：

| 每组事故数 N | 差的标准差 | 90% 区间半宽 |
|---|---|---|
| 100 | 44.7 分钟 | 73.5 分钟 |
| 173 | 34.0 分钟 | 55.9 分钟 |
| 1,000 | 14.1 分钟 | 23.2 分钟 |

![一千起事故也分辨不出 MTTR 缩短 10%](assets/28-reliability-arithmetic/fig-09.svg)

前提是两组来自同一分布、事故相互独立。标准差是均值的 2.16 倍，这是事故时长重尾的直接结果。要评估一项改进，换成方差小的指标（比如某一类事故从告警到确认的时间），或者用演练控制变量。

复算：`python3 tools/arith.py mttr 316 100`。

### 6.4 时间口径的可用率

$$A = \frac{\text{MTBF}}{\text{MTBF} + \text{MTTR}}$$

这是按时间口径算的稳态可用率[[24]](https://docs.aws.amazon.com/whitepapers/latest/disaster-recovery-workloads-on-aws/disaster-recovery-workloads-on-aws.pdf)。SRE-11 的算例：MTTR 30 分钟、目标 99.9% 时，MTBF 至少 0.5 × 0.999 ÷ 0.001 ≈ 500 小时，约 21 天坏一次；一年只坏一次、一次 8.76 小时，也是 99.9%。两个系统可用率相同，用户感受完全不同，所以可用率要和 RTO 一起定：可用率是一段时间的平均，RTO 和 RPO 约束的是单次事件[[24]](https://docs.aws.amazon.com/whitepapers/latest/disaster-recovery-workloads-on-aws/disaster-recovery-workloads-on-aws.pdf)。

复算：`python3 tools/arith.py avail 500 0.5`。

## 第 7 章 · 容灾目标是加法，多数派是二项分布

### 7.1 RTO 预算

$$T_{\text{检测}} + T_{\text{通知}} + T_{\text{决策}} + T_{\text{恢复}} \le \text{RTO}$$

四段各自独立估算，任何一段都可能单独吃掉整个预算（SRE-11）。恢复段里最容易先算出来的是搬数据：10 TB 的数据库按 500 MB/s 恢复要 20,000 秒，约 5.6 小时，已经超过 4 小时的 RTO；4 小时内恢复要 694 MB/s，1 小时内要 2,778 MB/s（SRE-11 示意）。搬完数据还有校验、启动、缓存预热和切流，同样进这个预算。检测段的下限是第 1 章的触发时间和第 4.6 节的轮询间隔。

### 7.2 RPO：最多丢多少写入

$$\text{最多丢失的写入} = \text{已确认写入速率} \times \text{切换时刻的复制延迟}$$

异步复制下，主库确认了、还没复制到备库的写入，在切换时丢失（SRE-11、SRE-14）。示意：每秒 2,000 次写入、复制延迟 5 秒，最多丢 10,000 次写入（本文推算）。复制延迟在故障时最长：链路拥塞、主库过载都会让延迟上涨，平时监控里的延迟中位数不能当 RPO 用，要看切换时刻的延迟，至少看高分位。改成同步复制可以让这个乘积为零，代价是每次提交多一个往返：跨区域 RTT 70 毫秒、一个请求三次串行提交，多出 210 毫秒（SRE-11 示意）。

复算：`python3 tools/arith.py rpo 2000 5`。

### 7.3 多数派可用率

n 个成员的 Raft 集群可以容忍 ⌊(n − 1)/2⌋ 个故障[[25]](https://raft.github.io/raft.pdf)[[26]](https://etcd.io/docs/v3.5/faq/)。每个成员独立以概率 p 不可用时，多数派可用的概率是：

$$P(\text{多数派可用}) = \sum_{j=\lfloor n/2 \rfloor + 1}^{n} \binom{n}{j} (1-p)^{j} p^{\,n-j}$$

SRE-14 按 p = 1% 算的丢多数派概率（百万分之一即 ppm）：

| 成员数 | 容忍故障数 | 丢多数派的概率 | 折合 |
|---|---|---|---|
| 3 | 1 | 约 3.0 × 10⁻⁴ | 298 ppm |
| 4 | 1 | 约 5.9 × 10⁻⁴ | 592 ppm |
| 5 | 2 | 约 9.9 × 10⁻⁶ | 9.85 ppm |
| 7 | 3 | 约 3.4 × 10⁻⁷ | 0.342 ppm |

![4 个成员比 3 个更容易丢多数派](assets/28-reliability-arithmetic/fig-10.svg)

偶数成员不增加容忍数，只增加可能坏的机器。独立假设在这里最容易失效：Brooker 的看法是，单机故障只在 p 很小时近似独立，p 一高往往有共同原因（电源、网络、人为操作），一旦故障相关，上面的算式大多失效，起决定作用的是相关的原因[[27]](https://brooker.co.za/blog/2021/01/06/quorum-availability.html)。所以成员数之外，先看成员分布：把整个可用区当作故障单元，3 个可用区可以选 9 个成员，丢掉一整个可用区（3 个成员）再坏一个，仍保有多数派[[27]](https://brooker.co.za/blog/2021/01/06/quorum-availability.html)。

复算：`python3 tools/arith.py quorum 5 1`。

### 7.4 读写仲裁相交

$$V_r + V_w > V, \qquad V_w > \frac{V}{2}$$

V 份数据里，写要 $`V_w`$ 份确认，读要读 $`V_r`$ 份。第一个条件保证任何一次读至少和最近一次写共享一份，第二个保证两次写不会各自凑齐互不相交的多数。Aurora 把每份数据在 3 个可用区各存 2 份，共 6 份，写仲裁 4、读仲裁 3，3 + 4 = 7 > 6；丢一个可用区再加一个节点（共 3 份）仍可读，丢任意两份（包括一整个可用区）仍可写[[28]](https://web.stanford.edu/class/cs245/readings/aurora.pdf)。SRE-14 用同样的式子算 Cassandra：N = 3 时 QUORUM 写加 QUORUM 读是 2 + 2 = 4 > 3，读得到最新写入；ONE 写加 ONE 读是 1 + 1 = 2，不满足。

### 7.5 多活写冲突

$$P(\text{冲突}) = 1 - e^{-\lambda L}$$

两个区域都能写同一个键时，λ 是另一区域对这个键的写入率，L 是复制延迟。SRE-12 的示意：复制延迟 1 秒，每区域每秒写 0.001、0.01、0.1 次时，单次写的冲突概率是 0.10%、1.00%、9.52%。冷键几乎不冲突，热键每分钟都冲突；λL 较小时冲突概率近似和延迟成正比，复制延迟从 1 秒涨到 10 秒，冲突概率也近似涨 10 倍，而复制延迟恰恰在故障和拥塞时最长。

复算：`python3 tools/arith.py conflict 0.1 1`。

## 第 8 章 · 复算脚本：一条命令对一个算例

仓库里的 `tools/arith.py` 只用 Python 标准库，每个子命令对应本卷的一条公式，百分数按百分数输入（99.9 表示 0.999）。`tools/test_arith.py` 把书里的算例写成断言，CI 每次提交都跑：如果有人改了公式实现，书里的数字对不上就会报错。

下面是在仓库根目录的真实输出：

```text
$ python3 tools/arith.py budget 99.9
30-day budget 43.20 min (0.72 h), per day 1.44 min
$ python3 tools/arith.py burn 99.9 1.44
burn rate 14.40; 30-day budget gone in 50.0 h; 1 h uses 2.00%
$ python3 tools/arith.py series 99.9 99.9 99.9 99.9 99.9 99.9 99.9 99.9 99.9 99.9
series availability 99.00449%
$ python3 tools/arith.py common 2 1 0.5
unavailability 0.005025, availability 99.4975%
$ python3 tools/arith.py fanout 1 100
requests meeting a slow leaf 63.4%
$ python3 tools/arith.py mm1 10 90
mean response 100.0 (unit of S)
$ python3 tools/arith.py retry 3 3
attempts per user request at the bottom 64
$ python3 tools/arith.py canary 6000 0.1 0.2
Poisson z = 2.45
$ python3 tools/arith.py twosample 12 6000 594 594000
pooled z = 2.43
$ python3 tools/arith.py samplesize 0.1 0.2
minimum requests 23,127
$ python3 tools/arith.py zero 20
95% upper bound 13.9% (rule of three 15.0%)
$ python3 tools/arith.py precision 1440000 0.1 4.5
false alarms 1,440, real share of alerts 0.31%
$ python3 tools/arith.py sampling 1 1000
relative standard error 31.5%
$ python3 tools/arith.py mttr 316 100
90% half-width of the difference 73.5
$ python3 tools/arith.py quorum 4 1
P(majority lost) = 0.000592
```

子命令的完整列表用 `python3 tools/arith.py --help` 查看。脚本只做算术，前提是否成立要按前 7 章逐条核对：独立性、稳态、泊松到达、固定窗口，哪一条不满足，输出就只是量级参考。

| 子命令 | 公式 | 章节 |
|---|---|---|
| `budget`、`burn` | 错误预算、燃烧率 | 1.1、1.2 |
| `series`、`parallel`、`kofn`、`common`、`slice` | 串联、并联、k-of-n、共因、切片 | 2.1–2.4 |
| `fanout` | 扇出 | 3.1 |
| `little`、`mm1`、`headroom`、`retry`、`throttle`、`wait` | 排队、水位、重试、节流、轮询等待 | 4.1–4.6 |
| `canary`、`twosample`、`samplesize`、`zero`、`falsepos`、`precision` | 检验与判定 | 5.1–5.6 |
| `sampling`、`mttr`、`avail` | 采样误差、MTTR 区间、时间口径可用率 | 6.1–6.4 |
| `rpo`、`quorum`、`conflict` | 丢失写入、多数派、冲突概率 | 7.2–7.5 |
| `run <NN>`、`run all` | 30 篇正文独立算例脚本（`calc/01.py`–`26.py`、`29.py`–`32.py`），纯标准库，支持无参报告、`--selftest` 与 `--json` | [SRE-01](./01-history.md)–[SRE-26](./26-next-decade.md)、[SRE-29](./29-agent-closed-loop-ops.md)–[SRE-32](./32-multi-agent-arbitration-autonomy.md) |

扩展专题的进阶算术（含 [SRE-31](./31-peak-event-lrr-warroom.md) 的 USL 峰值拐点与开关腐化模型，以及 [SRE-32](./32-multi-agent-arbitration-autonomy.md) `calc/32.py` 的 Fleming/IEC 61508 $`\beta`$ 因子多 Agent 共模投票、香农只读探针互信息 $`I(H;E)`$、一致贝叶斯条件化不对称代价门槛 $`\Lambda^*(q)`$、自动化悖论与 Simplex 对数正态混合尾部风险）统一收在各自独立脚本中，可直接运行 `python3 tools/arith.py run 32` 或 `python3 calc/32.py --selftest` 复算核验。

### 8.1 增补篇算术入口：`SRE-30` 大规模组织演进模型

[SRE-30](./30-large-scale-sre-org.md) 补充了组织规模扩展（50 至 5,000 研发规模下嵌入式、集中式与混合式 SRE 编制与人工琐事占比）和 Follow-the-Sun 跨时区值班盈亏平衡算术，可通过 `python3 calc/30.py` 或 `python3 tools/arith.py run 30` 一键复算：例如在 5,000 研发 / 2,000 服务规模下，混合模型总编制 226 人（4.5% 配比，平台 44 / 嵌入式 132 / 专项 50），人工琐事压至 27.3%，低于集中式的 60.0%。

## 第 9 章 · 反模式与边界

| 反模式 | 错在哪里 | 改成 |
|---|---|---|
| 把副本数当可用率的全部来源 | 共因故障占 0.5% 时，两副本和三副本都停在约 99.5%（2.3 节） | 先拆故障域，再加副本；评审时写出副本之间共享什么 |
| 把各实例的 p99 取平均 | 分位数不满足加法，510 毫秒对 1,000 毫秒（3.2 节） | 合并直方图桶再算分位数；区域之间按请求数加权或分开看 |
| 用 M/M/1 的数值定水位线 | 真实服务不满足泊松到达和单服务台（4.2 节） | 只借形状，拐点用压测找；水位线按 (r − 1)/r 再留切换余量 |
| 把期望 z 当判定结果 | 期望 z 2.45、阈值 3 时按泊松分布只有约 32% 的把握（5.1 节） | 先按样本量公式定时长，再看 z |
| 金丝雀看几十个指标、每个按 5% 判定 | 20 个指标至少一个误报的概率 64%（5.5 节） | 少数主指标参与自动回滚，其余只做提示；阈值收紧 |
| 用误报率评价异常检测 | 检查次数乘误报率远大于真异常数（5.6 节） | 换算成每天的告警条数和真告警占比 |
| 用 MTTR 的季度变化证明改进 | 每组 1,000 起事故仍分辨不出 10%（6.3 节） | 用中位数和分位数，换方差小的分段指标，或用演练控制变量 |
| 把平时的复制延迟当 RPO | 延迟在故障时最长（7.2 节） | 按切换时刻的延迟算，监控看高分位，演练里实测 |
| 跨区域把多活率、可用率汇总成一个数 | 流量和故障域不同的区域平均以后，最差的区域被掩盖 | 按区域分别算，汇总时同时给出最差区域 |

这些公式的边界可以归成三类。第一类是独立性：串联、并联、扇出、多数派都假设各部分独立，共享的机架、配置、版本、发布批次会让结果偏乐观。第二类是稳态：Little 定律、M/M/1、燃烧率都描述长期平均，故障刚开始和恢复过程中的瞬态不在其中。第三类是样本：z 值、置信区间、采样误差都依赖样本量，样本少时结论要附上区间。算出一个数之后，先问它依赖哪一条假设，再决定能不能写进评审结论。

## 第 10 章 · Runbook：评审里的数字逐条复算

**SLO 与告警**

- [ ] SLO 换成分钟写进文档：用 `arith.py budget` 算出每月和每天的可坏时间，和维护窗口一起写。判定：对外承诺扣掉维护窗口后仍成立（1.1 节）。
- [ ] 每条燃烧率告警写出触发时间：按「窗口 × 阈值错误率 ÷ 实际错误率」算 100% 和 10% 错误时多久触发。判定：全量故障的触发时间在 RTO 的检测段预算以内（1.2 节、7.1 节）。
- [ ] 低流量服务单列：按每小时的请求数算一次失败对应的错误率（SRE-06 的例子是每小时 10 个请求，一次失败就是 10%）。判定：单个失败不会触发分页，或者告警加了请求数门槛（1.1 节）。

**依赖与容量**

- [ ] 列出硬依赖，用 `arith.py series` 算乘积。判定：乘积高于本服务 SLO，差额留给自己的代码和发布（2.1 节）。
- [ ] 副本和多数派成员写出共享的故障域：机架、可用区、配置、版本。判定：没有一个共享项能让多数派同时失效（2.3 节、7.3 节）。
- [ ] 水位线按 (r − 1)/r 核对。判定：丢最大的一个故障域后，剩余利用率仍低于压测拐点（4.3 节）。
- [ ] 逐层列出重试次数，用 `arith.py retry` 算最底层的放大倍数。判定：只有一层重试，或者各层都有重试预算（4.4 节）。

**变更与判定**

- [ ] 金丝雀时长由样本量定：用 `arith.py samplesize` 算要检出的最小回归所需请求数，再按金丝雀流量换算成分钟。判定：时长不短于计算值，写进变更记录（5.3 节）。
- [ ] 自动回滚只用少数主指标，用 `arith.py falsepos` 算一次评估的误报概率。判定：误报概率低于团队可接受的误回滚率（5.5 节）。
- [ ] 演练结论附次数：零失败时写出 `arith.py zero` 给出的上限。判定：报告里没有只写「零失败」不写次数的结论（5.4 节）。

**度量与容灾**

- [ ] 采样数据上的计数和比例附误差：用 `arith.py sampling` 算保留条数对应的相对误差。判定：误差超过 ±10% 的格子不单独下结论（6.1 节）。
- [ ] MTTR 的变化先算置信区间：用 `arith.py mttr` 和本组事故的标准差。判定：变化小于区间半宽时，不写成改进（6.3 节）。
- [ ] RTO 拆成四段分别估算，恢复段按实测吞吐算搬数据时间。判定：四段之和不超过 RTO，并有一次演练实测（7.1 节）。
- [ ] RPO 按切换时刻的复制延迟算：用 `arith.py rpo` 和延迟的高分位。判定：丢失写入数在业务能接受的范围内，接受方签字（7.2 节）。

## 延伸阅读

- [SRE-02｜地基｜可靠性从写下目标开始：SLI、SLO 与错误预算的算术](./02-slo-math.md)：错误预算、口径和燃烧率的完整推导
- [SRE-03｜地基｜可用性的乘法、冗余的加法：故障域、相关故障与爆炸半径](./03-failure-domains.md)：串并联、k-of-n 和共因故障
- [SRE-09｜地基｜变更是头号故障源：发布、灰度、回滚与冻结](./09-change-management.md)：金丝雀的 z 值、对照组和样本量
- [SRE-10｜地基｜容量与过载：排队论、利用率与压测](./10-capacity-overload.md)：Little 定律、M/M/1、水位线和客户端节流
- [SRE-14｜韧性｜数据面高可用：数据库、缓存、KV 的副本、一致性与故障域](./14-data-plane-ha.md)：多数派、读写仲裁和复制延迟
- [SRE-17｜韧性｜可靠性度量：目标、现状、差距，口径与粒度](./17-reliability-metrics.md)：MTTR 的统计问题和口径
- [SRE-27｜索引｜Runbook 清单总表与公开事故案例库](./27-runbook-index.md)：全书清单和事故案例
- [SRE-32｜AI 时代｜多 Agent 故障仲裁、拜占庭防欺骗与人机主权交接](./32-multi-agent-arbitration-autonomy.md)：$`\beta`$ 因子共模地板、只读探针互信息、不对称代价门槛 $`\Lambda^*`$ 与 Simplex 尾部风险算例（`calc/32.py`）

## 参考文献

[1] Google. Site Reliability Engineering, Availability Table (2016) [https://sre.google/sre-book/availability-table/](https://sre.google/sre-book/availability-table/)

[2] Google. The Site Reliability Workbook, Ch.5 Alerting on SLOs (2018) [https://sre.google/workbook/alerting-on-slos/](https://sre.google/workbook/alerting-on-slos/)

[3] Treynor, Ben; Dahlin, Mike; Rau, Vivek; Beyer, Betsy. The Calculus of Service Availability. ACM Queue 15(2) (2017) [https://research.google/pubs/the-calculus-of-service-availability/](https://research.google/pubs/the-calculus-of-service-availability/)

[4] Dean & Barroso. The Tail at Scale. CACM 56(2) (2013) [https://www.barroso.org/publications/TheTailAtScale.pdf](https://www.barroso.org/publications/TheTailAtScale.pdf)

[5] Ivo Adan, Jacques Resing. Queueing Systems (lecture notes). Eindhoven University of Technology (2015) [https://www.win.tue.nl/~iadan/queueing.pdf](https://www.win.tue.nl/~iadan/queueing.pdf)

[6] Google. Addressing Cascading Failures. SRE Book (2016) [https://sre.google/sre-book/addressing-cascading-failures/](https://sre.google/sre-book/addressing-cascading-failures/)

[7] James A. Hanley, Abby Lippman-Hand. If Nothing Goes Wrong, Is Everything All Right? Interpreting Zero Numerators. JAMA 249(13) (1983) [https://pubmed.ncbi.nlm.nih.gov/6827763/](https://pubmed.ncbi.nlm.nih.gov/6827763/)

[8] Štěpán Davidovič. Incident Metrics in SRE: Critically Evaluating MTTR and Friends (2021) [https://static.googleusercontent.com/media/sre.google/en//static/pdf/IncidentMeticsInSre.pdf](https://static.googleusercontent.com/media/sre.google/en//static/pdf/IncidentMeticsInSre.pdf)

[9] Google. The Site Reliability Workbook, Ch.2 Implementing SLOs (2018) [https://sre.google/workbook/implementing-slos/](https://sre.google/workbook/implementing-slos/)

[10] Ford, Daniel et al. Availability in Globally Distributed Storage Systems. OSDI 2010 (2010) [https://www.usenix.org/legacy/event/osdi10/tech/full_papers/Ford.pdf](https://www.usenix.org/legacy/event/osdi10/tech/full_papers/Ford.pdf)

[11] Jouppi et al. TPU v4: An Optically Reconfigurable Supercomputer for Machine Learning with Hardware Support for Embeddings. ISCA (2023) [https://arxiv.org/pdf/2304.01433](https://arxiv.org/pdf/2304.01433)

[12] Prometheus. Histograms and Summaries [https://prometheus.io/docs/practices/histograms/](https://prometheus.io/docs/practices/histograms/)

[13] Gil Tene. wrk2: a HTTP benchmarking tool. GitHub [https://raw.githubusercontent.com/giltene/wrk2/master/README.md](https://raw.githubusercontent.com/giltene/wrk2/master/README.md)

[14] John D. C. Little. Little's Law as Viewed on Its 50th Anniversary. Operations Research 59(3) (2011) [https://people.cs.umass.edu/~emery/classes/cmpsci691st/readings/OS/Littles-Law-50-Years-Later.pdf](https://people.cs.umass.edu/~emery/classes/cmpsci691st/readings/OS/Littles-Law-50-Years-Later.pdf)

[15] Mike Furr. Static stability using Availability Zones. AWS Builders' Library (2019) [https://aws.amazon.com/builders-library/static-stability-using-availability-zones/](https://aws.amazon.com/builders-library/static-stability-using-availability-zones/)

[16] Marc Brooker. Fixing retries with token buckets and circuit breakers (2022) [https://brooker.co.za/blog/2022/02/28/retries.html](https://brooker.co.za/blog/2022/02/28/retries.html)

[17] gRPC project. gRFC A6: Client Retries (gRPC Retry Design). GitHub (2017) [https://raw.githubusercontent.com/grpc/proposal/master/A6-client-retries.md](https://raw.githubusercontent.com/grpc/proposal/master/A6-client-retries.md)

[18] Google. Site Reliability Engineering, Ch.21 Handling Overload (2016) [https://sre.google/sre-book/handling-overload/](https://sre.google/sre-book/handling-overload/)

[19] Argo CD 文档 FAQ [https://argo-cd.readthedocs.io/en/stable/faq/](https://argo-cd.readthedocs.io/en/stable/faq/)

[20] NIST/SEMATECH. e-Handbook of Statistical Methods, 7.3.3: How can we determine whether two processes produce the same proportion of defectives? [https://www.itl.nist.gov/div898/handbook/prc/section3/prc33.htm](https://www.itl.nist.gov/div898/handbook/prc/section3/prc33.htm)

[21] Alec Warner, Štěpán Davidovič, et al. Canarying Releases. The Site Reliability Workbook, Ch.16, Google (2018) [https://sre.google/workbook/canarying-releases/](https://sre.google/workbook/canarying-releases/)

[22] NIST/SEMATECH. e-Handbook of Statistical Methods, 7.2.4.2: Sample sizes required [https://www.itl.nist.gov/div898/handbook/prc/section2/prc242.htm](https://www.itl.nist.gov/div898/handbook/prc/section2/prc242.htm)

[23] OpenTelemetry. OTEP 0170: Probability sampling of telemetry events [https://github.com/open-telemetry/opentelemetry-specification/blob/main/oteps/trace/0170-sampling-probability.md](https://github.com/open-telemetry/opentelemetry-specification/blob/main/oteps/trace/0170-sampling-probability.md)

[24] AWS. Disaster Recovery of Workloads on AWS: Recovery in the Cloud. AWS Whitepapers (2022) [https://docs.aws.amazon.com/whitepapers/latest/disaster-recovery-workloads-on-aws/disaster-recovery-workloads-on-aws.pdf](https://docs.aws.amazon.com/whitepapers/latest/disaster-recovery-workloads-on-aws/disaster-recovery-workloads-on-aws.pdf)

[25] Diego Ongaro, John Ousterhout. In Search of an Understandable Consensus Algorithm (2014) [https://raft.github.io/raft.pdf](https://raft.github.io/raft.pdf)

[26] etcd. FAQ (v3.5) [https://etcd.io/docs/v3.5/faq/](https://etcd.io/docs/v3.5/faq/)

[27] Marc Brooker. Quorum Availability. Marc's Blog (2021) [https://brooker.co.za/blog/2021/01/06/quorum-availability.html](https://brooker.co.za/blog/2021/01/06/quorum-availability.html)

[28] Alexandre Verbitski et al. Amazon Aurora: Design Considerations for High Throughput Cloud-Native Relational Databases. SIGMOD 2017 [https://web.stanford.edu/class/cs245/readings/aurora.pdf](https://web.stanford.edu/class/cs245/readings/aurora.pdf)

---

上一篇：[SRE-27｜索引｜Runbook 清单总表与公开事故案例库](./27-runbook-index.md) · [目录](./README.md)
