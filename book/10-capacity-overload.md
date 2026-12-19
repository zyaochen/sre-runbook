# SRE-10｜地基｜容量与过载：排队论、利用率与压测

> 容量是「目标」里的一条水位线：平时利用率既要低到扛住丢失一个故障域与一次突发，又不能低到造成资源闲置；排队论表明利用率逼近 1 时等待时间急剧发散，而级联故障会让过载自我放大。
>
> 水位线之外须配齐过载防护（主动拒绝、按重要性卸载、客户端自适应节流），并用恒定吞吐或真实流量压测验证拐点。文中公开数据核对于 2026 年 11 月。

## 核心结论

容量规划常见的错是把它和可用性混在一起。可用性问的是系统坏掉时还能不能服务，容量问的是需求来了有没有足够的资源去接。两者都属于「目标」，但机制不同：可用性是 SRE-03 的话题（冗余、故障域），容量是这一篇的主角。

两者又缠在一起。不少看起来像「业务洪峰」或「突然变慢」的故障，追下去是容量模型漏算了东西。比如「负载不均会浪费 30% 的容量」听起来抽象，落到实处是：在一个数据中心预留了 1,000 个 CPU，实际只能用到约 700 个 [[1]](https://sre.google/sre-book/load-balancing-datacenter/)。钱照花，能力没有跟上。这是容量模型的问题，光看监控大盘发现不了。

一些「无法解释」的故障，也是容量被一点点吃满的结果。缓存命中率下降，数据库查询变慢，在途请求堆积，最后内存或线程耗尽，整个服务倒下。链条上每一步都有数据，但不懂排队论的人会把问题定位在缓存或数据库上，看不到问题出在水位线定得太高、没有留出变慢的余地。

容量分两层。单机层问一个进程在一台机器上最多能处理多少请求，涉及 CPU、内存、文件描述符。分布式层问一个服务在所有机房加起来最多能处理多少请求，涉及跨地域负载均衡、故障域和配额。这一篇两层都讲。

这一篇的五个结论是：

- **容量用资源量而不是 QPS**。按「每秒请求数」建模容量会出错，因为请求成本不同、还会变 [[2]](https://sre.google/sre-book/handling-overload/)；直接按 CPU、内存量更好 [[2]](https://sre.google/sre-book/handling-overload/)。
- **利用率越接近 1，等待越陡**。M/M/1 的平均响应时间是 $`S/(1-ρ)`$，服务时间 10 ms 时，利用率 50% 是 20 ms，90% 是 100 ms，99% 是 1,000 ms（示意）；教材例子到达率 0.8、服务率 0.9 时平均逗留时间 10 [[3]](https://www.win.tue.nl/~iadan/queueing.pdf)。
- **水位线要把冗余算进去**。三区域要扛住一个区域丢失，平时每个区域不能超过 66.7%（示意）；Google 的例子里集群 B 故障后集群 A 从 1,000 QPS 涨到 1,200 QPS 而倒下 [[4]](https://sre.google/sre-book/addressing-cascading-failures/)。
- **过载会自我放大，要先拒绝**。过载是级联故障最常见的原因 [[4]](https://sre.google/sre-book/addressing-cascading-failures/)；在 10,000 QPS 健康、11,000 QPS 开始级联的服务，降到 9,000 QPS 也停不下来；负载卸除保住 goodput [[5]](https://aws.amazon.com/builders-library/using-load-shedding-to-avoid-overload/)。
- **水位线要用压测验证**。Facebook 的 Kraken 用真实流量压测，压测上限从理论容量约 70% 提到 90% 以上 [[6]](https://www.usenix.org/system/files/conference/osdi16/osdi16-veeraraghavan.pdf)，硬件利用率提升 20% 以上 [[6]](https://www.usenix.org/system/files/conference/osdi16/osdi16-veeraraghavan.pdf)。

这一篇的读者是要给服务定容量水位、配自动扩缩、做压测的工程师，以及被一次流量高峰拖垮过、想知道为什么会「越救越倒」的技术负责人。读完能回答这些问题：容量怎么定义，利用率和延迟是什么关系，冗余怎么算进水位线，过载保护怎么分层，压测怎么证明水位线是真的。它依赖故障域和冗余（[SRE-03](./03-failure-domains.md)）、SLO 和错误预算（[SRE-02](./02-slo-math.md)）、性能指标（[SRE-04](./04-troubleshooting.md)、[SRE-05](./05-observability.md)）。

这一篇给「目标」补上容量水位线：让容量和冗余可量化、可验证、能用过载保护来备用保障。

![容量是一条水位线：预测、冗余、验证、保护](assets/10-capacity-overload/fig-01.svg)

## 第 1 章 · 容量是一条水位线

容量规划要保证服务在预期需求下既不过载也不浪费。Google SRE 把它定义为：确保有足够的容量和冗余，在要求的可用性下服务预计的未来需求 [[7]](https://sre.google/sre-book/introduction/)。这句话里已经把冗余和可用性写进去了，容量从一开始就不是单纯的「买多少机器」。

容量是「目标」里的一条水位线。上限是「丢一个故障域再来一次突发仍不过载」，下限是成本。服务要运行在两条线之间。

### 1.1 容量规划要量什么

Google SRE 书第 1 章把与容量相关的工作分为需求预测与容量规划、扩容交付（Provisioning）以及效率与性能三块 [[7]](https://sre.google/sre-book/introduction/)。

首先是需求预测与容量规划，原书列出三项必做步骤：一是时间跨度超过采购周期的有机增长预测（来自产品自然采用、长期平缓上升），二是纳入非有机增长（功能发布、营销活动等短期尖峰），三是定期压测以把原始资源换算成业务容量 [[7]](https://sre.google/sre-book/introduction/)。预测窗口短于采购周期，等发现缺口时机器已经来不及到货。

其次是理解资源消耗与效率。资源使用是需求、容量和软件效率的函数 [[7]](https://sre.google/sre-book/introduction/)。要少用资源，可以降需求（灰度、降级），可以提效率（改算法、改缓存），也可以加单位吞吐（换更快的硬件）。改进服务性能本身就是在加容量 [[7]](https://sre.google/sre-book/introduction/)，所以性能优化和容量规划是同一个抽屉里的工具。

再者是加容量（扩容交付）。加容量通常要启动新实例或新站点，改配置文件、负载均衡和网络，再验证新容量的表现确实达标 [[7]](https://sre.google/sre-book/introduction/)。这一串都是变更，带着 [SRE-09](./09-change-management.md) 讲的全部风险，要在低峰期做，做完要确认新资源真的接到了流量。

### 1.2 容量表的栏目

一个服务的容量要落成一张表，栏目包括：

- 有机需求预测、非有机需求预测（来自产品和市场的发布计划）；
- 单位资源的吞吐，比如一个 CPU 核每秒能处理多少请求，这个数会随功能、代码和缓存热度变化；
- 冗余要求：要扛几个故障域同时丢失，通常是 1 个，关键服务是 2 个；
- 当前实际利用率、离水位线还有多少余量；
- 按客户的配额上限。

这张表和 SRE-02 写目标的思路一致：每一行都要能说出口径（按什么时间窗、什么粒度量的）和来源（压测、监控还是预测）。

### 1.3 水位线的两条边界和 SLO

水位线的上边界在第 4 章展开，下边界是成本：设施、电力、人工都要钱，不能无限堆资源。太高是浪费，太低一点抖动就要降级。

所以容量和 SLO 不能分开管。容量表放在基础设施团队、SLO 承诺放在业务团队，各算各的，结果是 SLO 写了 99.9%（每月约 43 分钟预算），容量却没有给丢一个故障域留余量，第一次机房故障就把一个月的预算烧光。正确的推导是一条链：从 SLO 推出要扛几个故障域，从冗余要求推出总容量，再结合成本定峰值利用率的上限。

### 1.4 一张容量表的示意

假设一个 Web 服务部署在三个区域，每个区域内两个可用区互为备份（示意）：

| 项目 | 区域 A | 区域 B | 区域 C | 总计 |
|---|---|---|---|---|
| 有机预测（QPS） | 50,000 | 30,000 | 100,000 | 180,000 |
| 非有机预测（QPS） | 10,000 | 5,000 | 20,000 | 35,000 |
| 峰值 QPS | 60,000 | 35,000 | 120,000 | 215,000 |
| 单位吞吐（QPS / 核） | 1,000 | 1,000 | 1,000 | 1,000 |
| 需要的核数 | 60 | 35 | 120 | 215 |
| 实际部署核数（两个可用区各一份） | 120 | 70 | 240 | 430 |
| 峰值利用率 | 50% | 50% | 50% | 50% |

每个区域峰值时只用一半，另一半留给可用区丢失：一个可用区掉线，另一个可用区刚好能接住全部峰值。这张表没有给区域级故障留余量，丢一个区域时它的流量无处可去，要扛区域故障就得按第 4 章再算一遍。表里的数字都是示意，校验方式是「需要的核数 = 峰值 QPS ÷ 单位吞吐」「利用率 = 需要的核数 ÷ 部署核数」。

### 1.5 容量规划的四个常见错误

- **只看平均值。** 假设区域 A 平均 50,000 QPS，按平均配 50 核。实际分布可能是一半时间 24,000、三成时间 60,000、两成时间 100,000（示意），超过 50,000 的时间占一半，这一半时间都在过载。要按峰值或高分位数规划。
- **只说吞吐不说延迟。** 「这个服务容量是 100 万 QPS」这句话不完整，没有说是在什么延迟目标下测的。第 3 章会看到，同一组机器，允许的延迟越低，能安全承载的利用率就越低。
- **漏掉非有机增长。** 只按有机曲线外推，新功能上线和大促时就总是容量紧张。发布计划要在采购周期之前进入预测。
- **容量和 SLO 脱节。** 见 1.3：没有给故障域留余量的容量，会让一次局部故障变成整体的容量不足。

容量表的第一行是单位：用什么来量容量。为什么不用 QPS，见第 2 章。

## 第 2 章 · 用资源而不是 QPS 来量容量

Google SRE 书里说，他们是吃过亏才知道的：按「每秒请求数」或请求的静态特征（比如请求读多少个 key）建模容量，效果很差 [[2]](https://sre.google/sre-book/handling-overload/)。不同请求的资源消耗差异很大，同一个请求的成本也会随调用方代码、软件版本和时段变化 [[2]](https://sre.google/sre-book/handling-overload/)。

更好的办法是直接按可用资源量来量容量，比如「这个服务分配了 500 个 CPU 核和 1 TB 内存」[[2]](https://sre.google/sre-book/handling-overload/)。请求的成本用归一化的 CPU 时间来表示，并考虑不同 CPU 架构的性能差异；大多数情况下，单用 CPU 消耗做规划信号效果就不错 [[2]](https://sre.google/sre-book/handling-overload/)。

QPS 本身说明不了资源消耗。同样 1,000 QPS 的两个服务，一个每请求耗 1 ms CPU，一个耗 10 ms，前者每秒用 1 个核，后者用 10 个核（示意）。用 QPS 建模会以为两者需要的资源一样。同一个服务的请求成本也在变：缓存热时查询走内存，缓存冷了或数据膨胀了，同一条查询变成磁盘 I/O 密集。

### 2.1 按资源计价的配额

Google 的例子：一个后端服务全球分配了 10,000 个 CPU，按客户设上限，Gmail 最多可以消耗 4,000 CPU 秒/秒，Calendar 4,000，Android 3,000，Google+ 2,000，其余每个客户最多 500 [[2]](https://sre.google/sre-book/handling-overload/)。仅前四个客户的上限加起来就已达到 13,000、超过 10,000，因为所有客户不太可能同时打满上限 [[2]](https://sre.google/sre-book/handling-overload/)。

按资源计价有两个好处。客户不再说「我要 10 万 QPS」这种无法换算成成本的话，要的就是 CPU 秒。基础设施方可以超卖：配额总和超过实际总量，靠的是超限即拒绝，一个客户打满配额时被拒的是它自己的请求，压不垮其他客户。

超卖的代价是要盯着实际总消耗。总消耗接近 10,000 时要有告警，提前扩容或决定先降级谁；没有这条告警，超卖就是在赌各客户的峰值永远错开。第 6 章会接着讲超过配额之后怎么拒绝。

### 2.2 负载不均会浪费容量

Google SRE 书举过一个例子：数据中心内负载均衡做得不好，会人为地限制可用资源，你可能在一个数据中心为服务预留了 1,000 个 CPU，却没法用上超过约 700 个 [[1]](https://sre.google/sre-book/load-balancing-datacenter/)。

这 30% 的损失来自分布不均：总量还有空，个别任务已经满了，满的那个先触发延迟或拒绝，服务整体就只能按最满的任务来定上限。负载均衡策略、子集划分、请求成本差异都会造成这种不均，第 13 篇讲流量调度时再展开具体机制。落到容量表上，全局平均利用率会骗人。平均 70% 看起来还有 30% 空间，实际某些任务或某个故障域可能已经到了 100%。容量要按故障域、按任务分布看，看最满的那一份，不看平均。

下图把预留和实际可用放在一起。

![负载不均，预留 1000 个 CPU 只能用到约 700 个](assets/10-capacity-overload/fig-02.svg)

差出来的约 300 个 CPU 不会出现在任何利用率报表的「空闲」里，只有按任务看分布才看得到。

### 2.3 请求成本怎么测、容量模型怎么算

把请求成本搬进容量模型，先要测量。在压测或生产监控里，为每种请求类型记录每个请求消耗的 CPU 时间（不是墙钟时间）。有了这组数据，容量模型就是一个加权求和：

```
需要的 CPU = Σ (第 i 类请求的 QPS × 第 i 类请求的 CPU 成本)
```

1.4 表里「单位吞吐 1,000 QPS / 核」这一行，背后隐含了「所有请求成本一样」的假设。更准确的做法是统计请求组合，比如 40% 简单查询、30% 中等、30% 复杂（示意），算出加权平均成本再乘 QPS。请求组合一变、新功能改变了成本，重算一遍就能更新预测。

### 2.4 从 QPS 模型迁移到资源模型

已有系统用的是「容量 = X QPS」，迁移可以分四步：

1. **收集生产数据。** 从应用或网格监控里取每类请求的 QPS 和平均 CPU 消耗；没有分类数据，先用总 QPS 和总 CPU 算平均成本。
2. **验证模型。** 用上面的公式回算当前的 CPU 消耗。算得准，模型可用；算不准，说明漏了某个消耗来源，比如垃圾回收、内存压力或磁盘 I/O。
3. **压测拉曲线。** 在受控环境里从低负载逐步加到高负载，看 CPU 消耗是否随 QPS 线性增长。在某个点突然拐上去，说明另一种资源（比如连接池）快满了，那才是瓶颈所在。第 9 章讲压测。
4. **改告警和扩缩指标。** 把「CPU > 80%」这类百分比告警补上资源总量（总消耗接近配额），把扩缩目标和业务吞吐对齐，第 8 章讲 HPA 的具体算法。

换成资源模型以后，还要回答一个问题：资源用到多满才算安全。这个问题要用排队论来回答。

## 第 3 章 · 排队论：利用率越高，等待越陡

两条公式可以说明，为什么系统在高利用率下那么脆弱。

### 3.1 Little 定律：在途请求 = 到达率 × 停留时间

在一个稳定的排队系统里，平均有多少请求在系统中？Little 定律给出答案：平均项目数 $`L`$ 等于平均到达率 $`λ`$ 乘以每个项目在系统中的平均停留时间 $`W`$ [[8]](https://people.cs.umass.edu/~emery/classes/cmpsci691st/readings/OS/Littles-Law-50-Years-Later.pdf)。排队论教材也用它连接平均顾客数、平均逗留时间和到达率 [[3]](https://www.win.tue.nl/~iadan/queueing.pdf)：

```math
L = \lambda \times W
```

示意：1,000 QPS、平均延迟 0.2 秒，系统里平均有 $`1000 \times 0.2 = 200`$ 个在途请求。线程池只配 100 个，就会被占满，新请求要么排队要么被拒。

它在工程里最有用的推论是：到达率不变，只要下游变慢，在途请求就按比例涨。下游从 0.2 秒变成 2 秒，在途请求从 200 涨到 2,000，线程、连接、内存都按这个比例被占住。上游一个请求都没多发，资源却满了。这就是过载的起点，第 5 章接着讲它怎么自我放大。

![依赖慢 10 倍，在途请求也多 10 倍](assets/10-capacity-overload/fig-04.svg)

Netflix 的 concurrency-limits 库用的就是这个式子：并发上限 = 平均 RPS × 平均延迟 [[9]](https://raw.githubusercontent.com/Netflix/concurrency-limits/master/README.md)。它主张按并发请求数而不是 RPS 来思考，用排队论算出队列开始堆积之前服务能承受多少并发 [[9]](https://raw.githubusercontent.com/Netflix/concurrency-limits/master/README.md)。传统做法是先压出 RPS 的拐点，把限流设在拐点以下（例如 75%），用令牌桶执行 [[9]](https://raw.githubusercontent.com/Netflix/concurrency-limits/master/README.md)。问题在于拐点会随下游延迟移动：下游变慢时，同样的 RPS 已经对应更多并发，固定的 RPS 阈值不再保护任何东西。按并发限流时，延迟一涨并发就涨，限制立刻起作用。第 7 章的客户端节流用的是同一个思路。

### 3.2 M/M/1：利用率和响应时间

最简单的排队模型是 M/M/1：到达间隔服从指数分布，服务时间服从指数分布，一个服务台。系统里有 n 个顾客的概率是 $`(1-ρ)ρ^n`$ [[3]](https://www.win.tue.nl/~iadan/queueing.pdf)，$`ρ = λ/μ`$ 是利用率（到达率 / 服务率）。

设平均服务时间为 $`S`$，则 $`μ = 1/S`$。平均逗留时间（从进队到离开）是：

```math
E[T] = \frac{1}{\mu - \lambda} = \frac{1}{\mu(1 - \rho)} = \frac{S}{1 - \rho}
```

用教材的例子验证：到达率 0.8、服务率 0.9 的 M/M/1，平均逗留时间是 10 [[3]](https://www.win.tue.nl/~iadan/queueing.pdf)，代入公式 $`1/(0.9 - 0.8) = 10`$，吻合。

取 $`S = 10`$ ms（示意），按 $`R = S/(1 - ρ)`$ 算出不同利用率下的平均响应时间：

| 利用率 ρ | 响应时间 R（ms） | 读法 |
|---|---|---|
| 50% | 20 | 余量充足，抖动被吸收 |
| 70% | 33 | 多数在线服务的常规上限 |
| 80% | 50 | 抖动已经明显 |
| 90% | 100 | 一点波动就是延迟尖峰，没有过载保护就扛不住 |
| 95% | 200 | 只能是短暂峰值 |
| 99% | 1,000 | 无法持续运行 |

利用率从 50% 到 90%，只多了 40 个百分点，响应时间涨到 5 倍；从 90% 到 99%，又涨到 10 倍。曲线是 $`1/(1-ρ)`$ 的形状：剩余空闲 $`1-ρ`$ 每减半，响应时间翻一倍。

![利用率从 50% 到 90%，响应时间涨到 5 倍](assets/10-capacity-overload/fig-03.svg)

所以水位线不能贴着 100% 定。越往右，同样的流量波动换来的延迟波动越大。同样的道理也适用于自动扩缩：HPA 的目标利用率如果设到 90%，扩容触发时延迟已经很高了。

### 3.3 模型的边界

上面的数字建立在指数分布的假设上。真实系统的到达和服务时间并不总是服从指数分布（尤其在任务服务需求高度波动或存在相关性时）[[10]](https://www.cs.cmu.edu/~harchol/PerformanceModeling/chpt1.pdf)，对工作负载做过于简化的假设可能得出很不准确的性能估计，进而做出糟糕的设计 [[10]](https://www.cs.cmu.edu/~harchol/PerformanceModeling/chpt1.pdf)。所以表里的毫秒数不能直接拿去定阈值，真实数字要靠压测和生产监控拟合（第 9 章）。

能带走的是形状：利用率越接近 1，延迟越陡，这个定性结论对几乎所有排队系统都成立。另一个有用的结论是，CPU 速度和到达率同时翻倍，平均响应时间一般会减半 [[10]](https://www.cs.cmu.edu/~harchol/PerformanceModeling/chpt1.pdf)：扩容改变的不只是能扛多少请求，也改变了延迟。

真实系统里能看到这条曲线的痕迹：CPU 还有 20% 空闲时就开始出现超时；在途请求数和延迟的相关性，比 CPU 利用率和延迟的相关性更强；过载保护触发的时机总比预期早。系统表现和排队论对不上时，通常是漏了某个排队点，比如数据库连接池已经满了，而它不在 CPU 监控里。

### 3.4 推论：只靠留余量太贵

结论是：没有任何保护时，平时利用率很难安全地高过 70%–80%，否则一次突发或一次故障就会把延迟推上陡坡。但这样两到三成资源长期闲着，成本上说不过去。

排队论给出的结论是：利用率要离 1 留出一段距离，但留多少不能拍脑袋。后面三章分两路回答：第 4 章把冗余算准，让余量只留给要扛的故障域；第 5、6 章讲过载保护，让系统越线时先拒绝一部分请求，不至于整体崩溃。

## 第 4 章 · 水位线要把冗余算进去

容量不仅要支撑正常流量，还要在故障时活下来。当系统跨越多个故障域（机器、机架、可用区、区域）分布时，冗余的要求是丢掉其中一个也不过载。这个约束反过来规定了平时的利用率上限。

### 4.1 N+2 冗余与平时峰值

以一个典型的服务为例：每秒需要处理 10,000 单位的流量，每个实例吞吐 1,000 单位。最少需要 10 个实例。但这样的配置没有任何容错余量，一个实例宕机或需要维护，剩余 9 个实例就要处理全部 10,000 单位，立刻过载。

更安全的做法是加冗余。N+2 配置的含义是：即使失去 2 个实例，仍有 N 个实例在线。按这个逻辑，配置 12 个实例（峰值 10,000 ÷ 1,000 = 10，加 2 冗余）。这样平时峰值利用率 = 10,000 ÷ (10+2) ÷ 1,000 = 83.3%（示意）。容量规划要确保服务有充分的容量和冗余来满足预期需求并保持可用性 [[7]](https://sre.google/sre-book/introduction/)。

这种简单的冗余策略适合单一故障域（比如"一个机房内的所有机器"）。

需要注意的是，这种计算假设流量分布相对均匀。如果某个时刻的峰值流量并非均摊在各实例上，而是聚集在某几个实例，那么 N+2 的计算会过于乐观。真实场景中还需要根据压测数据（见第 9 章）验证水位线是否真的能扛住故障。

跨越更大故障域时，冗余策略要更复杂。

### 4.2 多区域冗余：区域级故障

当服务分布在多个地理区域时，故障域从单个实例升级到整个区域。假设一个区域包含多个数据中心和冗余设施，要能承受其中一个完全故障。

这时的约束是：平时每个区域的利用率不能超过 (r−1)/r，其中 r 是区域数。公式背后的逻辑是区域均衡分摊流量，丢掉一个区域后，剩余 r−1 个区域共同承担全部流量、各自满载。

具体数字（示意，按各区域容量相等、流量均分计算）：
- 2 个区域：每个最多 50%。丢一个后，剩余 1 个满载 → $`\frac{2-1}{2} = 50\%`$
- 3 个区域：每个最多 66.7%。丢一个后，剩余 2 个各自满载 → $`\frac{3-1}{3} = 66.7\%`$
- 4 个区域：每个最多 75%。丢一个后，剩余 3 个各自满载 → $`\frac{4-1}{4} = 75\%`$

这个公式 $`\text{水位线} = \frac{r-1}{r}`$ 是容量水位最基础的一条约束。

![要扛住丢一个区域，三区域的平时水位不能超过 66.7%](assets/10-capacity-overload/fig-05.svg)

验算：三个区域各跑在 66.7%，总负载是 3 × 66.7% = 2 个区域的容量；丢掉一个，剩下两个区域刚好各自满载，即 66.7% × 3 ÷ 2 = 100%。所以 66.7% 是硬上限，不是目标：剩余区域满载时，第 3 章的排队曲线已经陡到不可用。如果希望丢一个区域后剩余区域不超过 90%，平时就只能跑到 90% × 2 ÷ 3 = 60%（示意）。

这个约束仅当各区域的容量相等、故障不相关、流量能够快速平衡时才精确成立。如果某个区域的容量比其他区域大（比如某区域的机器性能更好或数量更多），或者流量无法立刻重新路由（因为连接或状态的原因），实际的可容纳利用率会更低。

### 4.3 【示意】两集群故障转移引发的级联过载

Google SRE 书用一个两集群的例子讲区域级故障 [[4]](https://sre.google/sre-book/addressing-cascading-failures/)。集群 A 的前端平时处理 1,000 QPS；集群 B 故障后，发往 A 的请求涨到 1,200 QPS [[4]](https://sre.google/sre-book/addressing-cascading-failures/)，只多了 20%。A 的前端扛不住 1,200 QPS，资源耗尽，开始崩溃、错过截止时间 [[4]](https://sre.google/sre-book/addressing-cascading-failures/)，成功处理的速率跌落，故障可能波及全局 [[4]](https://sre.google/sre-book/addressing-cascading-failures/)。

把它放回水位线的算术里：两集群要互备，每个平时只能跑到 50%。A 在 1,000 QPS 时如果真是 50%，它的容量就是 2,000 QPS，接住 1,200 QPS 只到 60%。A 被 1,200 QPS 压垮，说明它平时的利用率远高于 50%，也就是这份容量规划没有给 B 的故障留位置（这是按例子数字的推算，原书没有给 A 的容量）。冗余的路由逻辑是对的，B 倒了流量确实去了 A，错在水位线。

### 4.4 Kraken 的高水位验证

Facebook 的 Kraken 系统用真实流量进行持续压测，制定了一个激进的目标：前端集群在理论容量的 93% 运行 [[6]](https://www.usenix.org/system/files/conference/osdi16/osdi16-veeraraghavan.pdf)，同时延迟仍低于预设阈值。这样的高水位能实现，取决于三个因素：有经过验证的容量模型、有过载保护、有压测数据支撑。这些条件并非所有服务都具备，93% 是持续压测验证出来的结果，不是可以直接抄的阈值。

平时利用率的制定要在目标（冗余、故障转移、成本）和实现手段（验证、保护、监控）之间找平衡。在追求成本效益的同时，不能让余量被蚕食到接近零。常见的做法是：先按 (r−1)/r 算出硬上限，再往下留缓冲应对突发、负载不均和切流延迟（4.2 的 60% 就是这样来的），最后用压测确认实际容量和计算相符（第 9 章）。

日常要盯的不只是「每个区域现在多少」，还有「丢掉其中一个，剩下的会到多少」。后者接近 100%，就要降平时的目标或加容量。第 10 章把这一栏放进容量月报。

(r−1)/r 还假设各区域容量相等。容量不等时，按最坏情况算：丢掉承载最多流量的那个区域，剩下的能不能接住。

冗余算准了，余量就只留给要扛的故障域。可一旦负载越过这条线，系统不会平缓地变慢，而会自我放大。

## 第 5 章 · 过载会自我放大

设定好水位线后，接下来的问题是：一旦超过这条线，系统会发生什么？系统不会平缓地减速，而是陷入自我加强的恶性循环。

### 5.1 级联故障的定义与触发

级联故障是随时间增长的故障，源于正反馈 [[4]](https://sre.google/sre-book/addressing-cascading-failures/)。某部分故障提高其他部分故障的概率，形成多米诺效应。过载是级联故障最常见的原因 [[4]](https://sre.google/sre-book/addressing-cascading-failures/)。大多数级联故障直接源于服务器过载或其变种 [[4]](https://sre.google/sre-book/addressing-cascading-failures/)。

### 5.2 过载的连锁反应

过载时的连锁反应是一系列相互强化的失效 [[4]](https://sre.google/sre-book/addressing-cascading-failures/)：

1. CPU 不足导致请求处理变慢。
2. 请求变慢，每个连接占用时间就更长，同一时刻的在途请求数增加。
3. 在途请求增多会耗尽内存、活跃线程数、文件描述符等资源。
4. 资源耗尽进一步降低吞吐，更多请求堆积。

在 Java 服务中，这个循环特别凶险。高负载下 CPU 不足导致请求完成变慢，RAM 占用增加，垃圾回收（GC）增加。而 GC 本身消耗 CPU，导致可用 CPU 进一步降低 [[4]](https://sre.google/sre-book/addressing-cascading-failures/)。这被称为"GC 死螺旋"，一旦启动就很难跳出。如果 GC 参数调优不当，在预期内的高负载下前端就可能因 GC 耗尽 CPU，进而拖慢请求完成、推高内存占用并进一步加剧 GC [[4]](https://sre.google/sre-book/addressing-cascading-failures/)。

缓存系统也会加剧这个循环 [[4]](https://sre.google/sre-book/addressing-cascading-failures/)。缓存大小减小（因为内存压力）会导致缓存条目减少和命中率下降。更多请求落到后端，进一步加重过载。这形成了另一个正反馈：后端过载 → 内存紧张 → 缓存被挤压 → 缓存命中率下降 → 对后端的请求增加 → 过载加重。

### 5.3 过载的自强化特性

最困难的部分是：一旦过载开始，很难通过简单地降低流量来停止。

考虑一个服务，其在 10,000 QPS 时保持健康，但在 11,000 QPS 时开始级联故障。此时把流量降到 9,000 QPS 也几乎肯定停不下崩溃 [[4]](https://sre.google/sre-book/addressing-cascading-failures/)。为什么？因为：

- 崩溃导致某些实例离线。
- 剩余实例要处理全部流量，负载上升。
- 新启动的实例立刻被极高流量压垮。
- 系统陷入"实例启动 → 立刻崩溃"的死循环。

过载时吞吐通常还会下降 [[5]](https://aws.amazon.com/builders-library/using-load-shedding-to-avoid-overload/)，而不是保持在过载值。系统能处理的有效请求数反而少于不过载时的数字。

### 5.4 重试放大

重试本身也会放大过载 [[4]](https://sre.google/sre-book/addressing-cascading-failures/)。在一个典型架构中，客户端、前端、后端三层都会重试失败的请求。如果每层都配置了 3 次重试（即每层共 4 次尝试），一次用户操作最多可能对数据库产生 $`4^3 = 64`$ 次尝试 [[4]](https://sre.google/sre-book/addressing-cascading-failures/)。

数据库已经过载时，这 64 次尝试里多出来的 63 次全是额外负载，用户最多只需要其中一次成功。重试预算和「只在一层重试」放在 SRE-15 讲。

过载还会沿调用链往上传：下游一慢，上游的在途请求按 Little 定律涨上去（第 3 章），上游自己的线程池也被占满。没有超时、熔断和拒绝，这条链很难自己停下来。

### 5.5 如何识别过载

过载的症状包括：
- CPU 利用率持续接近 100%，新启动的线程无法获得调度机会
- 内存占用快速上升，GC 频率加快
- 响应延迟分位数（p99、p95）快速上升，远高于平时
- 吞吐不再增长甚至开始下降，说明系统已经饱和
- 错误率增加，包括超时、连接重置、队列满等

这些症状同时出现，就按过载处理，不要等 goodput 明显下降再动。可以设两档阈值（示意）：预警档开始核对流量和容量计划，告急档直接限流、切流或临时扩容。阈值本身要从压测里的拐点倒推，不要抄通用数字。

![过载会自我放大：一个集群倒下，压力落到下一个](assets/10-capacity-overload/fig-06.svg)

过载一旦开始就会自我放大，所以防线不能只靠事后发现，要在越线时主动拒绝一部分请求。

## 第 6 章 · 过载时先拒绝一部分

既然过载会自我放大，系统的防御策略不能是被动地承受流量直到崩溃。正确的做法是在过载时主动拒绝部分请求。

### 6.1 拒绝而不是崩溃

服务器应该在过载时主动拒绝请求而不是崩溃 [[4]](https://sre.google/sre-book/addressing-cascading-failures/)。表面上拒绝请求似乎是对用户不友好的，但崩溃导致全部请求失败，且下一波请求到达时新启动的实例立刻又被压垮。有选择地拒绝反而能保护下游。快速返回的拒绝也给了上游信号，负载均衡和客户端可以据此退避或换一个实例。

拒绝的两种形式是负载卸除（load shedding）[[4]](https://sre.google/sre-book/addressing-cascading-failures/) 和优雅降级（graceful degradation）[[4]](https://sre.google/sre-book/addressing-cascading-failures/)。负载卸除直接丢弃请求。优雅降级进一步减少需要完成的工作量，比如简化搜索结果、跳过推荐算法。

### 6.2 保住 Goodput

衡量卸载效果的关键指标是有效吞吐（goodput），而非原始吞吐（throughput）。Goodput 指吞吐中没出错且延迟足够低、客户端能利用的那部分 [[5]](https://aws.amazon.com/builders-library/using-load-shedding-to-avoid-overload/)。

在没卸载的情况下，过载导致延迟陡升。如果所有请求都等待超过客户端的超时时间，吞吐数字看似很高（所有请求都被接收了），但真实 goodput 接近 0（全都超时失败了）。用数字来看（示意）：假设一个服务正常延迟是 100 ms，客户端超时设为 200 ms。在正常负载下，吞吐 1000 req/s，goodput 也是 1000 req/s。但过载时，延迟陡升到 500 ms，吞吐仍然报为 1000 req/s（因为都被接收了），但所有请求都会超时，goodput 降到 0。

卸载让服务器保住 goodput，尽量完成更多请求 [[5]](https://aws.amazon.com/builders-library/using-load-shedding-to-avoid-overload/)。被拒绝的请求立刻返回 429，客户端有机会降级、重试或重定向。完成的那些请求延迟较低，实际可用。继续上面的示意：卸载后只接 700 req/s、拒绝 300 req/s，接下来的请求延迟回到超时以内，goodput 就是 700 req/s，好过「吞吐 1,000、goodput 0」。

卸载本身也有成本，最终 goodput 仍会下降 [[5]](https://aws.amazon.com/builders-library/using-load-shedding-to-avoid-overload/)，但这个下降是平缓的。如果不卸载，goodput 会陡然坍塌。

有个极端情况：如果服务的中位延迟等于客户端超时，一半请求超时，可用性就是 50% [[5]](https://aws.amazon.com/builders-library/using-load-shedding-to-avoid-overload/)。这说明延迟在容量规划中和吞吐同样关键。过载保护要做到的是：成功的请求延迟可用、失败的请求尽快失败（而非无限等待），而不是盲目追求所有请求都通过。

![过载时先拒绝一部分，保住 goodput](assets/10-capacity-overload/fig-07.svg)

### 6.3 队列长度的上限

请求到达时不能立刻被处理，会先进入队列等待。但队列不能无限长。通常队列长度应不超过线程池的 50%，以便在扛不住时尽早拒绝 [[4]](https://sre.google/sre-book/addressing-cascading-failures/)。

如果线程池有 100 个线程，队列最多 50 条待处理请求。超过这个限度的新请求直接拒绝。这样上游会收到明确的信号：服务器已经过载，客户端可以立刻退避，不再继续投递。

在实践中，队列长度的具体上限还要结合线程池大小和请求的平均处理时间来调整：线程池有 c 个线程、单请求平均处理时间 S 时，满队列的排队等待时间约为（队列长度 ÷ c）× S（仅单线程 c = 1 时才等于队列长度 × S）。接上例，100 个线程、每请求平均处理 10 ms，队列 50 条时平均排队仅约 5 ms；若队列放宽到线程数的 10 倍（1,000 条），满队列排队就会拉长到约 100 ms。如果客户端超时很紧，或者并发线程数很少，就需要把队列上限压得更低；反之可以适当放宽。原则是：（队列长度 ÷ 线程池大小）乘以平均处理时间，要远小于客户端的超时时间。

实时系统有时需要接近 LIFO（后进先出）的行为 [[11]](https://aws.amazon.com/builders-library/avoiding-insurmountable-queue-backlogs/)。新请求往往比旧请求更重要（比如用户的最新操作），或旧请求已经接近超时（再处理也没用）。传统 FIFO 队列可能会处理那些已经快超时的旧请求，浪费资源。要实现 LIFO 或优先级队列，需要在请求调度时加额外逻辑，这会增加实现的复杂性。

### 6.4 按重要性分类卸载

不同请求的重要性不同。Google 的做法是给每个请求附加一个重要性标签，分为四档 [[2]](https://sre.google/sre-book/handling-overload/)。最高档 CRITICAL_PLUS 留给失败会造成严重用户可见影响的请求。

过载时，系统优先拒绝低重要性请求，保护高重要性请求。服务应为所有预期的 CRITICAL 和 CRITICAL_PLUS 流量准备足够容量 [[2]](https://sre.google/sre-book/handling-overload/)；只有在更低重要性的流量已全部丢弃且负载仍超过可用容量时，才会拒绝这两档请求 [[2]](https://sre.google/sre-book/handling-overload/)。

### 6.5 拒绝的成本

需要注意一个隐藏的问题：对某些服务，拒绝请求的成本几乎等同于处理请求的成本 [[2]](https://sre.google/sre-book/handling-overload/)。比如一个需要查数据库的请求和一个被拒绝的请求都要进行身份验证、日志记录，拒绝只是省了最后的业务逻辑处理。示意：一个请求完整处理 10 ms，其中 8 ms 花在身份验证和日志上，拒绝只省下 2 ms。

如果被拒绝的请求占用后端资源大约一半，这是不可接受的 [[2]](https://sre.google/sre-book/handling-overload/)。此时更激进的卸载策略（比如在网关层直接拒绝，省掉身份验证；或者根本不解析请求体，只看 HTTP 头做判决）变成必要。拒绝越靠前，每次拒绝的成本越低。

### 6.6 防线要分层

过载保护不能只放在一处。从客户端到服务端可以有多道防线：客户端节流、按客户的配额、网关限流、服务入口的快速拒绝、服务内部按重要性排队，以及向上游返回退避信号。越靠前成本越低，越靠后判断越精细。第 7 章讲完客户端节流和配额之后，用一张表把这几道防线放在一起对照。

## 第 7 章 · 客户端节流和配额：在请求发出前就减量

拒绝是服务端的被动防御。更好的做法是在请求到达服务器之前就把量控制住：让客户端在本地判断要不要发送请求。这个逻辑从"下游过载"变成"上游看到错误"，把问题从等待变成了明确的信号。

### 7.1 自适应客户端节流

Google 的一个关键实践是客户端自适应节流（adaptive throttling）。做法很简单：每个客户端任务记录最近两分钟内的两个数值 [[2]](https://sre.google/sre-book/handling-overload/)：

1. `requests`：应用层尝试发送的请求数。
2. `accepts`：后端接受的请求数。

正常情况下两者相等。一旦后端开始拒绝请求，`accepts` 会落后于 `requests`，差距反映了系统的压力。

客户端基于这个差距计算本地拒绝概率，把一些请求在本地直接拒绝，不再发往后端。公式是 [[2]](https://sre.google/sre-book/handling-overload/)：

```math
P_{\text{reject}} = \max\left(0, \frac{\text{requests} - K \times \text{accepts}}{\text{requests} + 1}\right)
```

其中 $`K`$ 是倍数，Google 通常取 $`K = 2`$ [[2]](https://sre.google/sre-book/handling-overload/)。

示意数据：假设最近两分钟内应用层尝试 1,000 个请求，后端只接受了 400 个，$`K = 2`$，则拒绝概率为：

$$P = \max\left(0, \frac{1000 - 2 \times 400}{1000 + 1}\right) = \frac{200}{1001} \approx 0.20$$

验证：`python3 -c "print(max(0, (1000 - 2 * 400) / (1000 + 1)))"`。

在这个概率下，客户端会拒绝约 20% 的本地请求。这个拒绝是立刻的、明确的，不会让请求在网络上或服务器队列里消耗资源。

### 7.2 倍数 K 的调节

倍数 $`K`$ 控制了节流的激进程度 [[2]](https://sre.google/sre-book/handling-overload/)。$`K`$ 越小，节流越激进；$`K`$ 越大，节流越保守。例如把「requests = 2 × accepts 时开始自我调节」改成「requests = 1.1 × accepts 时开始」，客户端会更早开始拒绝 [[2]](https://sre.google/sre-book/handling-overload/)。

Google 的实践是倾向用 2 倍的乘数 [[2]](https://sre.google/sre-book/handling-overload/)，在灵敏度和稳定性之间取了平衡。太激进会导致客户端自己拒绝太多有效请求；太保守会让节流变成摆设。

示意：当 requests = 1,000，K = 2 时，accepts 从高到低变化对拒绝概率的影响：

| accepts | 接受率 | 拒绝概率 | 客户端行为 |
|---|---|---|---|
| 600 | 60% | 0% | 后端已拒 40%，仍在 K = 2 的容忍内，节流未启动 |
| 500 | 50% | 0% | 临界点：requests 正好等于 2 × accepts |
| 400 | 40% | ≈20% | 客户端开始在本地拒绝约 1/5 的请求 |
| 300 | 30% | ≈40% | 客户端在本地拒绝约 2/5 的请求 |

验证（python3）：`python3 -c "print([(a, f'{max(0, (1000 - 2*a) / (1000+1)):.2%}') for a in [600, 500, 400, 300]])"`。

### 7.3 多租户中的公平与限流

在多租户系统中，API 限流（rate limiting）的作用是区分计划内与突发负载 [[12]](https://aws.amazon.com/builders-library/fairness-in-multi-tenant-systems/)。服务可以为每个客户分配一个配额，比如"每秒 100 个请求"，超过配额的请求被拒绝或延迟。

这样做有两个目的：首先，防止单个贪婪的客户耗尽全部资源，保护其他客户；其次，给客户明确的预期，让他们清楚配额边界并据此优化应用。

多租户系统的公平性是指每个客户都应该得到类似单租户系统的体验 [[12]](https://aws.amazon.com/builders-library/fairness-in-multi-tenant-systems/)。一个租户的工作负载不影响另一个租户的性能。这要靠配额和隔离来实现。

7.1 的自适应节流和这里的配额是两个不同的控制点。自适应节流在客户端任务里运行，看的是后端最近接受了多少；配额在服务端按租户分配，A 用超了自己的份额被拒，不影响 B。前者让客户端在后端过载时自觉少发，后者保证一个租户的突发不会挤占其他租户。配额的单位最好和第 2 章一样用资源量：核心资源是数据库连接，就按连接数分；核心资源是 CPU，就按 CPU 时间分。

### 7.4 过载防线总览

从客户端到服务端，过载防护有多道防线协同。客户端自适应节流是第一道，让问题在源头就被遏制；服务端的按客户配额、队列限制和按重要性卸载依次兜住漏网之鱼；再配合全链路的重试预算，限制失败请求的放大。

![过载防线从服务端到客户端共六道](assets/10-capacity-overload/fig-08.svg)

节流和配额把下游的过载变成上游看得见的错误。没有它们时，下游过载在上游表现为超时：请求一直等，连接和线程一直占着。有了它们，客户端马上拿到 429 或本地拒绝，可以选择降级、稍后重试或放弃，资源也立刻释放。

在现有系统里加自适应节流，可以先只统计、不拒绝：在客户端库里记录 requests 和 accepts，确认两者的差距确实随后端压力变化；再打开本地拒绝，从 K = 2 开始。调 K 的依据是整体可用性有没有改善，而不是单个客户端被拒了多少次。

它也有失效的时候（作者的分析）。所有客户端都经过同一个网关，而网关自己过载、没有拒绝能力时，客户端看到的只是变慢，accepts 不下降，节流不会触发，这时要靠网关自己的队列上限和拒绝。下游请求卡住却不报错时也一样，要有显式的超时把慢变成错误，节流才看得见。所以客户端节流要和第 6 章的服务端拒绝、SRE-15 的超时与重试预算配合使用。

节流和配额把减量推到了请求发出之前，管的是几秒内的突发。一天里的潮汐、一周里的增长这类慢变化，交给自动扩缩。

## 第 8 章 · 自动扩缩：跟得上慢变化，跟不上突发

在 Kubernetes 环境中，HPA（Horizontal Pod Autoscaler）自动根据指标调整副本数。但自动扩缩有其固有的延迟，只能跟上分钟级及以上的变化，对几秒内的突发无能为力。

### 8.1 HPA 的核心公式与参数

HPA 的原理是按当前指标与目标指标的比值调整副本数。期望副本数计算如下 [[13]](https://kubernetes.io/docs/concepts/workloads/autoscaling/horizontal-pod-autoscale/)：

$$\text{desiredReplicas} = \left\lceil \text{currentReplicas} \times \frac{\text{currentValue}}{\text{targetValue}} \right\rceil$$

示意例子：当前 4 副本运行在 90% CPU，目标是 60% CPU，则期望副本数为：

$$\left\lceil 4 \times \frac{90}{60} \right\rceil = \lceil 6 \rceil = 6$$

需要扩到 6 副本。验证：`python3 -c "import math; print(math.ceil(4 * 90 / 60))"`。

但 HPA 还有容忍度机制来防止抖动。如果当前值与目标值的比值足够接近 1（默认容忍度 0.1 以内），HPA 就跳过扩缩动作 [[13]](https://kubernetes.io/docs/concepts/workloads/autoscaling/horizontal-pod-autoscale/)。比如当前 64% 目标 60%，比值 64/60 ≈ 1.067，偏离不到 0.1，不扩容（示意）。容忍度从 Kubernetes v1.33 起作为 Alpha 特性引入（需开启 HPAConfigurableTolerance 特性门控，至 v1.37 稳定），支持按扩、缩分别配置，默认仍是 10% [[13]](https://kubernetes.io/docs/concepts/workloads/autoscaling/horizontal-pod-autoscale/)[[14]](https://kubernetes.io/blog/2025/04/28/kubernetes-v1-33-hpa-configurable-tolerance/)。

缩容还有稳定窗口保护。缩容的稳定窗口默认 300 秒 [[13]](https://kubernetes.io/docs/concepts/workloads/autoscaling/horizontal-pod-autoscale/)，意思是 HPA 会回顾过去 300 秒内计算出的全部期望副本数并取最大值（滚动最大），直到旧的高推荐值滑出窗口才会缩容，以防止频繁抖动。扩容通常没有这么长的窗口。

再看缩容（示意）：4 副本、目标 60%，当前 59% 时比值 59/60 ≈ 0.983，仍在容忍度内，不动；当前降到 50% 时比值约 0.833，低于 0.9，算出 ⌈4 × 50/60⌉ = 4，副本数还是 4；要降到 45% 及以下，⌈4 × 45/60⌉ = 3 才会少一个副本，而且这个结果要在 300 秒窗口里持续成立才执行。容忍度挡住小抖动，稳定窗口挡住来回摆动。

这些参数在 YAML 中配置如下：

```yaml
apiVersion: autoscaling/v2
kind: HorizontalPodAutoscaler
metadata:
  name: app-hpa
spec:
  scaleTargetRef:
    apiVersion: apps/v1
    kind: Deployment
    name: app
  minReplicas: 2
  maxReplicas: 20
  metrics:
  - type: Resource
    resource:
      name: cpu
      target:
        type: Utilization
        averageUtilization: 60
  behavior:
    scaleUp:
      stabilizationWindowSeconds: 0
      policies:
      - type: Percent
        value: 100
        periodSeconds: 15
    scaleDown:
      stabilizationWindowSeconds: 300
      policies:
      - type: Percent
        value: 100
        periodSeconds: 15
```

关键参数解释：`minReplicas` 和 `maxReplicas` 定了副本数范围；`metrics` 指定了 CPU 目标 60%；`scaleUp.stabilizationWindowSeconds: 0` 表示扩容不等待；`scaleDown.stabilizationWindowSeconds: 300` 表示缩容要等 300 秒。

HPA 控制器默认每 15 秒运行一次 [[13]](https://kubernetes.io/docs/concepts/workloads/autoscaling/horizontal-pod-autoscale/)，Metrics Server 也每 15 秒采集一次资源指标 [[15]](https://github.com/kubernetes-sigs/metrics-server)。从指标变化到扩缩完成，至少需要采集延迟 + 控制器延迟 + 新 Pod 启动时间，总计可能 30 秒到几分钟。

![HPA 按比例扩，靠容忍度和稳定窗口防抖](assets/10-capacity-overload/fig-09.svg)

### 8.2 Google 的自动配置系统 Autopilot

Google 运行在 Borg 上的 Autopilot 更进一步，不仅调整作业的并发任务数，还自动配置每个任务的 CPU 和内存上限（limit）。自动配置后，作业的资源余量（limit 与实际用量之差）降至 23%，而手工配置作业为 46% [[16]](https://research.google/pubs/autopilot-workload-autoscaling-at-google-scale/)。

这个差异来自于自动系统能更精准地跟踪实际使用，不必像人工那样为了安全而留出过多余量。Autopilot 还减少了严重受 OOM 影响的工作数量，降低因子为 10 倍 [[16]](https://research.google/pubs/autopilot-workload-autoscaling-at-google-scale/)。在 Google 整体的机队资源中，Autopilot 配置的工作占比超过 48% [[16]](https://research.google/pubs/autopilot-workload-autoscaling-at-google-scale/)。

余量从 46% 降到 23%，同样的工作负载少占了一大块预留资源。代价是它依赖足够长的历史数据来预测用量；新上线的服务、流量模式突变的服务，还是要保守一些，靠手工设定加 HPA。

### 8.3 Borg 的超售与机器共享

Google 内部的 Borg 集群管理系统通过超售（overcommitment）和机器共享实现高利用率 [[17]](https://research.google.com/pubs/archive/43438.pdf)。超售指分配给任务的资源总和可能超过机器实际拥有的资源，依赖于任务的实际使用往往远低于峰值这一事实。

提高利用率几个百分点就能节省数百万美元，因为机器是重大的财务投资 [[17]](https://research.google.com/pubs/archive/43438.pdf)。但超售的代价是竞争：同一机器上的不同任务会争夺 CPU。研究表明，向机器添加一个任务会使其他任务的 CPI（平均每指令周期数）增加，增长与机器整体 CPU 使用率和机器上的任务数都正相关 [[17]](https://research.google.com/pubs/archive/43438.pdf)。

这是资源利用率与性能隔离之间的经典权衡。Borg 通过准入控制、紧凑装箱和进程级性能隔离来缓解，但不能完全消除。

### 8.4 自动扩缩的局限

从扩缩的角度看，HPA 有三段不可忽视的延迟（示意）：

1. **采集延迟**：指标从应用生成到 Metrics Server 采集，约 15 秒 [[15]](https://github.com/kubernetes-sigs/metrics-server)。
2. **控制器延迟**：HPA 读取指标、计算、发出 Scale 命令，约 15 秒 [[13]](https://kubernetes.io/docs/concepts/workloads/autoscaling/horizontal-pod-autoscale/)。
3. **启动延迟**：新 Pod 从请求到进入 Ready，取决于容器镜像大小和初始化逻辑，示意 10 秒到几分钟。

总延迟通常是几十秒到几分钟。这对分钟级的缓慢爬升（比如流量每分钟增加 10%）是足够的，但对几秒内的突发（比如内容突然走红导致流量一秒内翻倍）完全无能为力。

所以几秒内的突发只能靠事前的准备：第 4 章水位线留出的余量，第 6 章的队列上限和按重要性卸载，第 7 章的客户端节流和配额。HPA 和 Autopilot 的价值在于把分钟级以上的慢变化自动化，让人不用频繁手调容量。HPA 本身也依赖指标链路，Metrics Server 过载或采集变慢时，扩容会更晚。

## 第 9 章 · 压测：验证水位线是真的

容量规划的所有假设最终要用压测来验证。理论水位线是否真的能在生产跑通？真实负载是否符合建模假设？答案只有压测能给出。

### 9.1 六种压测类型

压测有多种目标，k6 文档分为六类 [[18]](https://grafana.com/docs/k6/latest/testing-guides/test-types/)：

| 类型 | 回答的问题 | 负载形状 |
|---|---|---|
| 烟雾测试（Smoke）| 脚本能跑起来吗？系统基本能用吗？| 最小负载 |
| 平均负载测试（Average-load）| 系统在正常条件下的表现如何？| 预期正常流量 |
| 压力测试（Stress）| 系统能撑到哪里才开始故障？| 逐步加压直到问题出现 |
| 浸泡测试（Soak）| 长时间运行会不会泄漏内存、连接、文件描述符？| 中等负载，运行数小时 |
| 尖峰测试（Spike）| 流量突然翻倍，系统能活下来吗？| 基础流量 → 瞬间高流量 → 回落 |
| 断点测试（Breakpoint）| 系统的真实容量上限是多少？| 逐步加压，找到失效点 |

各类型针对不同的风险。烟雾测试最快，只需几秒，用来检验压测脚本本身是否正常。平均负载测试用来获得正常运行的基准数据。压力测试找出故障点。浸泡测试检查资源泄漏（内存、连接、文件描述符）。尖峰测试验证系统对突发的恢复能力。断点测试找出系统的真实容量上限。

一个完整的压测计划示意（作者整理）：

| 阶段 | 类型 | 时长 | 负载 | 检查 |
|---|---|---|---|---|
| 1 | 烟雾 | 1 分钟 | 10 RPS | 脚本是否正常运行 |
| 2 | 平均负载 | 10 分钟 | 预期正常 QPS | 中位延迟、吞吐、错误率基准 |
| 3 | 压力 | 15 分钟 | 逐步从 100% → 200% | 找到延迟突增点、错误率突增点 |
| 4 | 浸泡 | 2 小时 | 80% 目标 QPS | 内存泄漏、连接泄漏、GC 是否稳定 |
| 5 | 尖峰 | 20 分钟 | 基础 50% 突升到 150% 再回落 | 是否能在 1 分钟内恢复到基础 QPS |
| 6 | 断点 | 30 分钟 | 逐步加压直到 p99 > 阈值 | 记下真实容量上限 |

![六种压测各回答一个问题](assets/10-capacity-overload/fig-10.svg)

### 9.2 测量的精确性

压测先要把延迟量准。一个常见的陷阱叫做"协调遗漏"（Coordinated Omission）。传统的压测工具（比如最初的 wrk）同步发送请求：发出请求 → 等待响应 → 记录延迟 → 再发下一个请求。如果某个响应特别慢（比如花了 5 秒），工具就停止发送新请求，等这个响应回来。结果是测试不再维持预期吞吐，实际吞吐下降，测出的延迟反而看起来更"好"。

wrk2 的说明里有一组对比：同一次测试里，按预期发送时间计算的 p99，是传统测法报告值的 200 倍以上 [[19]](https://github.com/giltene/wrk2)。原因在于传统工具等慢响应的这段时间里没有发请求，本该在这段时间里排队、经历高延迟的那些请求根本没被测到。

wrk2 通过恒定吞吐量负载生成和延迟测量补正来避免这个问题 [[19]](https://github.com/giltene/wrk2)。它用 `--rate` 参数指定总吞吐（每秒请求数），默认 1000 [[19]](https://github.com/giltene/wrk2)，并从预期发送时间而非实际发送时间计算延迟 [[19]](https://github.com/giltene/wrk2)。这样即使某个请求响应慢了，工具也继续按计划发送下一个请求，模拟实际的网络和应用行为。

### 9.3 Kraken：用真实流量压测

Facebook 的 Kraken 系统用另一种方式做压测：直接把真实用户流量切到一个或多个数据中心，观察延迟和错误率 [[6]](https://www.usenix.org/system/files/conference/osdi16/osdi16-veeraraghavan.pdf)。

这种做法的好处是不需要模拟，真实的用户流量包含了所有现实的复杂性：真实的请求大小分布、真实的依赖延迟与真实的不均匀性。每次切流之间，Kraken 监控用户体验和系统健康 [[6]](https://www.usenix.org/system/files/conference/osdi16/osdi16-veeraraghavan.pdf)，形成反馈环。如果延迟和错误率都在阈值内，就切更多流量；否则回滚。

通过这种迭代，Kraken 把测试上限从理论容量约 70% 提到 90% 以上，请求服务能力提升 20% [[6]](https://www.usenix.org/system/files/conference/osdi16/osdi16-veeraraghavan.pdf)。硬件利用率提升 20% 以上 [[6]](https://www.usenix.org/system/files/conference/osdi16/osdi16-veeraraghavan.pdf)。这说明理论容量和实际容量之间有不小的差距，只有真实压测才能发现。Kraken 管理 17 亿用户产生的流量，已在 Facebook 生产运行三年 [[6]](https://www.usenix.org/system/files/conference/osdi16/osdi16-veeraraghavan.pdf)。

理论容量和实测上限之间的差距，只有压到真实流量才看得出来。Kraken 的做法同时是一个完整链路：找到瓶颈，修掉，再多切一点流量，找下一个瓶颈。第 10 章的容量月报就是把这个完整链路的结果记下来。

压测前至少确认（示意）：压测不会拖累生产，生产的变动也不会让压测失效；监控和告警齐全，不靠人盯屏幕；有随时停止和回滚的办法；工具先用小流量验证过；有历次结果可以对比；压出来的数字知道要回写到哪里（水位线、HPA 参数、容量表）。

### 9.4 云配额是容量的一部分

除了应用层的容量，云平台还有硬配额，例如"这个账户最多创建 100 个虚拟机"。这些配额往往被忽视，直到应用需要扩容时撞上限制才发现。

AWS Service Quotas 管理超过 250 个服务的配额，每个区域约 3000 个服务配额名称 [[20]](https://docs.aws.amazon.com/wellarchitected/latest/reliability-pillar/rel_manage_service_limits_aware_quotas_and_constraints.html)。要建立自动监控方法，当服务配额接近或达到限制时发出警报 [[20]](https://docs.aws.amazon.com/wellarchitected/latest/reliability-pillar/rel_manage_service_limits_aware_quotas_and_constraints.html)。

这很容易被遗忘，但配额直接构成容量的硬上限。从报表上看容量充足，实际因为配额满了无法扩。所以容量规划要把云配额纳入清单。

常见的卡点有子网 IP 数（Pod 分配不到 IP）、负载均衡器数、公网 IP 数、账户总 vCPU、存储 IOPS。调高配额通常要申请和等待，所以要在容量月报里加一列「离配额上限还有多少」，并配自动告警。

压测和配额核对的结果，最后都要写回容量表。

## 第 10 章 · 容量月报按故障域和资源列

容量的差距要按故障域和资源类型列出来，才能找到具体该扩的对象。和 SLI 一样，容量也要有月报，把「离目标还有多远」从一句感觉变成一张可以排优先级的表。

### 10.1 容量月报的栏目

一份有用的容量月报至少有这些栏（举例均为示意）：

| 栏目 | 含义 | 举例 |
|---|---|---|
| 故障域 | 在哪个层级看容量（集群、可用区、区域） | 东区前端集群 |
| 资源类型 | CPU、内存、连接数、磁盘、队列、配额 | CPU 核 |
| 峰值利用率 | 上个月高峰时的最高值 | 60% |
| 目标水位 | 考虑冗余和缓冲后的平时上限 | 60% |
| 硬上限 | 丢一个故障域后剩余刚好满载的点 | 66.7% |
| 丢一个故障域后 | 剩余故障域的利用率推算 | 90% |
| 配额使用率 | 连接数上限、云 API 配额 | 2,800 / 3,000 |
| 上次压测 | 日期和结果 | 断点在理论容量的 85% |
| 预测偏差 | 本月实际相对预测的偏差率（(实际 − 预测) ÷ 预测） | −4% |

月报的用途是按紧张程度排出故障域和资源，最先触线的那一项决定整体容量。不同故障域分开列，才能看到这种不均。

### 10.2 一份月报怎么读

接着第 4 章的三区域例子：三个区域容量相等，都是 C，平时各跑在 ρ。丢一个区域后，总负载 3ρC 落在剩下的 2C 上，利用率变成 1.5ρ。要求丢一个区域后不超过 90%，就得 ρ ≤ 60%；66.7% 是让剩余区域刚好满载的硬上限。所以表里同时有两条线：目标水位 60%，硬上限 66.7%。

这个月的数据（示意）：

| 故障域 | 资源 | 峰值利用率 | 目标水位 | 离硬上限 | 丢一个区域后 | 配额 |
|---|---|---|---|---|---|---|
| 东区前端 | CPU | 60% | 60% | 6.7 个百分点 | 90% | — |
| 西区前端 | CPU | 61% | 60% | 5.7 个百分点 | 91.5% | — |
| 北区前端 | CPU | 59% | 60% | 7.7 个百分点 | 88.5% | — |
| 数据库 | 连接数 | 2,800 | 2,500 | — | — | 3,000 |

丢一个区域后的利用率按 1.5 × 峰值利用率算：60% × 1.5 = 90%，61% × 1.5 = 91.5%，59% × 1.5 = 88.5%。前端三个区域都贴着目标水位，西区已经略超，丢一个区域后会到 91.5%，下个采购周期要加。

数据库连接数是这张表里最紧的一项：2,800 / 3,000 = 93.3%，离硬上限只差 200 个连接，再涨约 7% 就会撞上，新连接要么排队要么失败。这一行的动作是：提高上限，或者缩小每个应用实例的连接池，或者两样都做。

### 10.3 竖着看，也要横着看

月报竖着看是同一种资源在各故障域的分布，横着看是同一个故障域里各种资源谁先到顶。例如（示意）：前端能扛 100 万 QPS，但数据库连接池只有 1,000 个、每个连接每秒处理 100 个请求，整条链路实际只能扛 10 万 QPS，前端多出来的 90 万 QPS 能力用不上。又如数据库磁盘写满后，写请求只能失败，前端再多也没用。整条链路的容量由最紧的那一项决定。

月报出来后，值班工程师或容量负责人问三个问题：当前最紧的资源是什么，离水位还有多远？按当前趋势，多久会触线？哪一项一旦出问题最容易拖垮整体？前两个问题决定采购的先后和时间，第三个问题决定冗余该加在哪里。

哪些资源进月报，因服务而异：Web 前端通常是 CPU 和内存，数据库是连接数、磁盘和 IOPS，缓存是内存和网络带宽。方法是查过去几个月的趋势，看哪一项最先接近上限。始终碰不到上限的资源可以暂时不列，重大变更后再加回来，月报只放决定容量的那几行。

### 10.4 按故障域列，不合并

这是这本书反复用的粒度规则在容量上的用法：按故障域列，不合并。把三个区域平均成「全球 60%、还有 40% 余量」，会藏掉「丢一个区域后剩下两个到 90%」这件事。一个区域倒下，剩下两个被拉到 90%，再来一点突发或一个依赖变慢，就可能触发级联，剩余区域相继过载 [[4]](https://sre.google/sre-book/addressing-cascading-failures/)。按故障域列，决策者一眼就能看到：前端三区域丢一个后都在 90% 上下，数据库连接已经 93%，下一笔钱该先花在数据库上。

容量表按故障域、按资源列，每行写峰值利用率、目标水位、丢一个故障域后的利用率、配额和上次压测。哪一行先越线，下一笔钱就先花在哪里。

## 第 11 章 · 反模式与边界

### 11.1 反模式

| 现象 | 为什么错 | 改法 |
|---|---|---|
| 按「每秒请求数」定容量 | 请求成本随请求组合、代码和缓存热度变化 [[2]](https://sre.google/sre-book/handling-overload/)，模型反复失效 | 按资源定容量，按请求类型测 CPU 成本，需求变了重算 [[2]](https://sre.google/sre-book/handling-overload/) |
| 只看平均利用率 | 平均值藏掉了最满的故障域；一个故障域倒下，剩余的被拉到高负载，容易级联 [[4]](https://sre.google/sre-book/addressing-cascading-failures/) | 每个故障域算「丢了之后剩余域的利用率」，写进月报 |
| 队列无上限 | 队列越长，过载被发现得越晚，排在后面的请求等到超时，goodput 掉下去 | 队列长度通常不超过线程池的 50%，扛不住时尽早拒绝 [[4]](https://sre.google/sre-book/addressing-cascading-failures/) |
| 过载时只能崩溃 | 崩溃让剩余实例负载更高，新启动的实例也被压垮 [[4]](https://sre.google/sre-book/addressing-cascading-failures/) | 过载前主动拒绝，按重要性先丢不关键的请求 [[2]](https://sre.google/sre-book/handling-overload/) |
| 每一层都重试 | 三层各重试 3 次，数据库收到 4³ = 64 次尝试 [[4]](https://sre.google/sre-book/addressing-cascading-failures/) | 只在一层重试，用重试预算限制放大倍数（SRE-15） |
| 靠自动扩缩扛短时尖峰 | HPA 按指标周期计算期望副本数 [[13]](https://kubernetes.io/docs/concepts/workloads/autoscaling/horizontal-pod-autoscale/)，指标每 15 秒才采一次 [[15]](https://github.com/kubernetes-sigs/metrics-server)，再加上新实例启动和预热，跟不上几秒内的突发 | 短时突发靠平时留的余量和第 6、7 章的过载保护；HPA 管分钟级以上的慢变化 |
| 压测工具有协调遗漏 | 工具被慢请求卡住就少发请求，报告的 p99 可能比实际小 200 倍以上 [[19]](https://github.com/giltene/wrk2)，水位线算得过于乐观 | 用 wrk2 这类恒定吞吐工具，按预期发送时间计算延迟 [[19]](https://github.com/giltene/wrk2) |
| 忘了云配额 | 每个 AWS 区域约有 3,000 个配额名称 [[20]](https://docs.aws.amazon.com/wellarchitected/latest/reliability-pillar/rel_manage_service_limits_aware_quotas_and_constraints.html)，撞上一个冷门配额就扩不了容 | 关键配额进月报，接近上限时自动告警 [[20]](https://docs.aws.amazon.com/wellarchitected/latest/reliability-pillar/rel_manage_service_limits_aware_quotas_and_constraints.html) |

这些反模式在小规模时不显形。几百 QPS 的服务，按 QPS 建模、队列无上限也能跑，因为负载低、触不到拐点。业务涨了十倍，或某个依赖变慢，问题才一起冒出来。所以容量表要在还有余量的时候建，等利用率逼近拐点再建就晚了。

### 11.2 边界与限制

- **M/M/1 的数字是示意。** 真实系统的到达和服务时间并不总是服从指数分布 [[10]](https://www.cs.cmu.edu/~harchol/PerformanceModeling/chpt1.pdf)。第 3 章「利用率 90% 时响应时间 100 ms」是在 S = 10 ms、M/M/1 假设下算出来的；请求成本均匀的系统可能好一些，长尾请求多的系统会差得多。水位线最后要靠压测定。Little 定律只要求系统稳定，但用它估算在途请求时，到达率要用实际进入系统的速率；客户端数量固定、串行发请求的完整链路压测里，延迟一涨到达率就跟着降，不能把压测工具配置的速率直接代进去。
- **Kraken、Autopilot、Borg 的数字是各自系统的自报。** Facebook 给 Kraken 定的目标是让前端集群跑在理论容量的 93% 且低于预设的延迟阈值 [[6]](https://www.usenix.org/system/files/conference/osdi16/osdi16-veeraraghavan.pdf)，压测上限从约 70% 提到 90% 以上 [[6]](https://www.usenix.org/system/files/conference/osdi16/osdi16-veeraraghavan.pdf)；这建立在持续的真实流量压测和多年的流量管理积累上，没有这些就照搬 93%，等于去掉了所有余量。Autopilot 让严重受 OOM 影响的作业减少到十分之一 [[16]](https://research.google/pubs/autopilot-workload-autoscaling-at-google-scale/)，前提是它的资源预测足够准。
- **队列上限因业务而异。** 「队列不超过线程池的 50%」[[4]](https://sre.google/sre-book/addressing-cascading-failures/)针对的是流量较稳定的系统。实时系统可能希望队列更短，甚至优先处理最新的请求 [[11]](https://aws.amazon.com/builders-library/avoiding-insurmountable-queue-backlogs/)；离线任务可以容忍长队列。按业务的超时和 SLO 来定。
- **客户端节流的倍数 K 要调。** Google 一般用 2 倍 [[2]](https://sre.google/sre-book/handling-overload/)；减小 K 让节流更激进，例如改成 1.1 倍 [[2]](https://sre.google/sre-book/handling-overload/)，增大 K 则更保守，更多请求会打到后端再被拒绝。后端拒绝一个请求越贵，K 越应该小。
- **压测本身也会出错。** 协调遗漏之外，合成流量覆盖不到真实请求组合的边角。Kraken 的做法是把一部分生产流量导到被测集群，同时盯延迟和错误率 [[6]](https://www.usenix.org/system/files/conference/osdi16/osdi16-veeraraghavan.pdf)，这样压出来的上限才包含真实的请求组合。

这些规则的边界是：排队论和压测给出的上限都对应某一种请求组合，组合、代码或依赖一变，水位线就要重算，所以容量表要按月更新，不能算一次用一年。

## 第 12 章 · Runbook：给一个服务定容量水位的检查清单

清单分四段，从建模到验证，每一条都能检查。数字都是示意，换成自己服务的数据。

**建模与预测**

- [ ] 列出关键资源：CPU、内存、网络、磁盘、连接数、配额，哪个最先接近上限。用近几个月的监控趋势确认，不凭感觉。判定：标出最先触顶的第一瓶颈资源及近三个月水位曲线。
- [ ] 分解请求组合：按请求类型统计 QPS 和每请求 CPU 时间，例如「80% 查询、每个 10 ms CPU；20% 写入、每个 50 ms CPU」。判定：容量表列出主要请求类型的流量占比与单次资源消耗。
- [ ] 算单位吞吐：上例加权平均每请求 0.8 × 10 + 0.2 × 50 = 18 ms CPU，一个核每秒约 1000 ÷ 18 ≈ 56 个请求，100 个核约 5,556 QPS。这是理论值，用压测校正。判定：同时记下理论单核吞吐与压测校正后的实测值。
- [ ] 做需求预测：有机增长按历史趋势外推，例如月增 2%，一年后约为现在的 1.02¹² ≈ 1.27 倍；非有机增长（发布、营销）从业务方拿到书面计划，预测跨度超过采购周期 [[7]](https://sre.google/sre-book/introduction/)。判定：预测窗口覆盖扩容交付周期且附业务活动书面输入。
- [ ] 把以上写进容量表（10.1 的栏目）。判定：容量表栏目齐全且归入团队共享文档库。

**定水位线**

- [ ] 写下冗余要求：要扛住丢几个、哪一级故障域，由 SLO 推出来，并让服务负责人确认。判定：文档写明可容忍丢失的故障域级别与服务负责人签字。
- [ ] 算硬上限和目标水位：r 个等容量区域，硬上限是 (r−1)/r；要求丢一个后不超过 90%，目标是 90% × (r−1)/r。三区域分别是 66.7% 和 60%。判定：算出硬上限与日常目标水位两个具体百分比。
- [ ] 验算：东区容量 3,000 核，目标 60% 即平时最多 1,800 核；丢一个区域后，东区要多接对方的一半，(1,800 + 900) ÷ 3,000 = 90%。判定：写出任一故障域失效后剩余域的峰值承接验算式。
- [ ] 在目标水位上设告警，分预警和告急两档；阈值从压测拐点倒推。判定：两档水位告警规则在线生效并与压测拐点留有余量。
- [ ] 每月把实际值写进月报，按故障域列，不合并。判定：最近一期月报按各故障域分别列出峰值利用率。

**过载防护**

- [ ] 服务端快速拒绝：线程池满或队列到上限时立即返回 429/503，不无限等待。判定：过载测试中队列满立即返回明确错误码且延迟不发散。
- [ ] 设队列上限：通常不超过线程池的 50% [[4]](https://sre.google/sre-book/addressing-cascading-failures/)；再用 Little 定律核对，例如 1,000 QPS × 0.1 s = 100 个在途请求。判定：配置里显式设置有界队列长度并附 Little 定律核对式。
- [ ] 按重要性分档：四档重要性，过载时先丢低档 [[2]](https://sre.google/sre-book/handling-overload/)；CRITICAL 和 CRITICAL_PLUS 的预期流量要有足够容量 [[2]](https://sre.google/sre-book/handling-overload/)。判定：请求携带优先级标签且压测过载时高优请求成功率达标。
- [ ] 客户端节流：记录最近 2 分钟的 requests 和 accepts [[2]](https://sre.google/sre-book/handling-overload/)，按 max(0, (requests − K × accepts) / (requests + 1)) 本地拒绝，K 先取 2 [[2]](https://sre.google/sre-book/handling-overload/)。验算：requests = 1,000、accepts = 400 时拒绝概率 = 200 ÷ 1,001 ≈ 20%。判定：客户端监控可看到本地节流拒绝计数与接受比曲线。
- [ ] 重试：只在一层重试，写下全链路允许的最大放大倍数（SRE-15 详述）。判定：调用链配置确认仅单层开启重试且配有重试预算上限。
- [ ] 演练：用高于水位线的流量压一次，确认拒绝、节流、降级真的生效，被拒的请求返回明确的错误码。判定：有超水位压测记录，流量回落后服务自动恢复正常。

**验证与监控**

- [ ] 压测：用 k6 [[18]](https://grafana.com/docs/k6/latest/testing-guides/test-types/) 或 wrk2 [[19]](https://github.com/giltene/wrk2)，至少做冒烟、平均负载、压力、浸泡、尖峰、断点几类 [[18]](https://grafana.com/docs/k6/latest/testing-guides/test-types/)；断点测试找出真实拐点 [[18]](https://grafana.com/docs/k6/latest/testing-guides/test-types/)。判定：压测报告给出延迟突增或错误冒头的真实拐点吞吐值。
- [ ] 用恒定吞吐的工具，按预期发送时间算延迟，记录 p50、p95、p99 [[19]](https://github.com/giltene/wrk2)；p99 要明显低于客户端超时。判定：压测命令开启恒定速率模式且实测 p99 低于客户端超时值。
- [ ] 模拟丢一个故障域：把一个区域的流量切走，确认剩余区域在目标水位推算的利用率下延迟仍达标。判定：单故障域排空演练时剩余区域 SLI 保持达标。
- [ ] 有条件时用真实流量压测：把一部分生产流量导到被测集群 [[6]](https://www.usenix.org/system/files/conference/osdi16/osdi16-veeraraghavan.pdf)，对比延迟和错误率。判定：导流至单实例或被测集群验证出真实单机上限且无故障。
- [ ] 配 HPA：目标利用率低于目标水位，给扩容留反应时间；容忍度默认 0.1 [[13]](https://kubernetes.io/docs/concepts/workloads/autoscaling/horizontal-pod-autoscale/)，缩容稳定窗口默认 300 秒 [[13]](https://kubernetes.io/docs/concepts/workloads/autoscaling/horizontal-pod-autoscale/)。判定：HPA 配置提交入库且扩容完成耗时短于流量爬坡时间。
- [ ] 监控云配额：关键配额进月报，接近上限自动告警 [[20]](https://docs.aws.amazon.com/wellarchitected/latest/reliability-pillar/rel_manage_service_limits_aware_quotas_and_constraints.html)。判定：实例数、网卡、负载均衡等配额使用率均接入告警。
- [ ] 每月复盘预测偏差：实际比预测偏离超过一成，查原因（代码优化、业务变化、计量口径变了）。判定：月报记录预测与实测偏差率，超 10% 的项附归因说明。

这一篇给「目标」补上了容量水位：用资源而不是 QPS 来量，用排队论解释为什么要留余量，用冗余算出余量留多少，用过载防护兜住算错的情况，再用压测证明水位线是真的。地基层到此结束。下一层从 SRE-11 开始，把故障域放大到机房和区域，讲可靠性目标怎么写成 RTO 和 RPO。

## 延伸阅读

- [SRE-03｜地基｜可用性的乘法、冗余的加法：故障域、相关故障与爆炸半径](./03-failure-domains.md)：冗余与故障域
- [SRE-04｜地基｜排障靠方法：USE/RED、性能分析与根因定位](./04-troubleshooting.md)：饱和度与协调遗漏
- [SRE-09｜地基｜变更是头号故障源：发布、灰度、回滚与冻结](./09-change-management.md)：加容量本身也是一次变更
- [CTL-05｜自适应并发限制](https://zyaochen.github.io/sre-control/05-adaptive-concurrency/)（SRE-Control）：自适应并发限制把容量上限变成控制环
- [CTL-06｜弃载](https://zyaochen.github.io/sre-control/06-load-shedding/)（SRE-Control）：过载时按优先级和成本弃载

## 已知局限与修订记录

1. **M/M/1 的数字是示意**：第 3 章的利用率与响应时间表用 M/M/1 公式算出，假设泊松到达、指数服务时间、单服务台；真实系统的到达和服务时间分布不同，曲线形状相似但数值要用压测数据拟合。
2. **冗余公式忽略了相关故障**：第 4 章的 (r−1)/r 假设各区域容量相等、故障互不相关；区域容量不等或存在共同依赖时，水位线要更低。
3. **厂商自报的数字**：Kraken、Autopilot、Borg 的利用率和收益来自各自的论文或文章，是厂商自报，对应各自的负载和工程投入。
4. **参数以版本为准**：HPA 的容忍度、同步周期、稳定窗口等默认值取自本文核对时的 Kubernetes 文档，照做前查所用版本。
5. **没有覆盖的部分**：本篇没有讲成本优化（预留实例、竞价实例）、存储容量规划和 GPU 容量，后者见 SRE-23。

修订记录：2026-11-28 初版。

## 参考文献

按正文首次引用顺序编号，资料核对于 2026 年 11 月。

[1] Google. Site Reliability Engineering, Ch.20 Load Balancing in the Datacenter (2016) [https://sre.google/sre-book/load-balancing-datacenter/](https://sre.google/sre-book/load-balancing-datacenter/)

[2] Google. Site Reliability Engineering, Ch.21 Handling Overload (2016) [https://sre.google/sre-book/handling-overload/](https://sre.google/sre-book/handling-overload/)

[3] Ivo Adan, Jacques Resing. Queueing Systems (lecture notes). Eindhoven University of Technology (2015) [https://www.win.tue.nl/~iadan/queueing.pdf](https://www.win.tue.nl/~iadan/queueing.pdf)

[4] Google. Site Reliability Engineering, Ch.22 Addressing Cascading Failures (2016) [https://sre.google/sre-book/addressing-cascading-failures/](https://sre.google/sre-book/addressing-cascading-failures/)

[5] David Yanacek. Using load shedding to avoid overload. Amazon Builders' Library [https://aws.amazon.com/builders-library/using-load-shedding-to-avoid-overload/](https://aws.amazon.com/builders-library/using-load-shedding-to-avoid-overload/)

[6] Kaushik Veeraraghavan et al. Kraken: Leveraging Live Traffic Tests to Identify and Resolve Resource Utilization Bottlenecks in Large Scale Web Services. OSDI (2016) [https://www.usenix.org/system/files/conference/osdi16/osdi16-veeraraghavan.pdf](https://www.usenix.org/system/files/conference/osdi16/osdi16-veeraraghavan.pdf)

[7] Google. Site Reliability Engineering. SRE Book (2016) [https://sre.google/sre-book/introduction/](https://sre.google/sre-book/introduction/)

[8] John D. C. Little. Little's Law as Viewed on Its 50th Anniversary. Operations Research 59(3) (2011) [https://people.cs.umass.edu/~emery/classes/cmpsci691st/readings/OS/Littles-Law-50-Years-Later.pdf](https://people.cs.umass.edu/~emery/classes/cmpsci691st/readings/OS/Littles-Law-50-Years-Later.pdf)

[9] Netflix. concurrency-limits README. GitHub [https://raw.githubusercontent.com/Netflix/concurrency-limits/master/README.md](https://raw.githubusercontent.com/Netflix/concurrency-limits/master/README.md)

[10] Mor Harchol-Balter. Performance Modeling and Design of Computer Systems, Ch.1 (2013) [https://www.cs.cmu.edu/~harchol/PerformanceModeling/chpt1.pdf](https://www.cs.cmu.edu/~harchol/PerformanceModeling/chpt1.pdf)

[11] David Yanacek. Avoiding insurmountable queue backlogs. Amazon Builders' Library [https://aws.amazon.com/builders-library/avoiding-insurmountable-queue-backlogs/](https://aws.amazon.com/builders-library/avoiding-insurmountable-queue-backlogs/)

[12] AWS Builders' Library. Fairness in multi-tenant systems (2020) [https://aws.amazon.com/builders-library/fairness-in-multi-tenant-systems/](https://aws.amazon.com/builders-library/fairness-in-multi-tenant-systems/)

[13] Kubernetes. Horizontal Pod Autoscaling (kubernetes.io) [https://kubernetes.io/docs/concepts/workloads/autoscaling/horizontal-pod-autoscale/](https://kubernetes.io/docs/concepts/workloads/autoscaling/horizontal-pod-autoscale/)

[14] Kubernetes. Kubernetes v1.33: HorizontalPodAutoscaler Configurable Tolerance. Blog (2025) [https://kubernetes.io/blog/2025/04/28/kubernetes-v1-33-hpa-configurable-tolerance/](https://kubernetes.io/blog/2025/04/28/kubernetes-v1-33-hpa-configurable-tolerance/)

[15] Kubernetes SIGs. kubernetes-sigs/metrics-server. GitHub [https://github.com/kubernetes-sigs/metrics-server](https://github.com/kubernetes-sigs/metrics-server)

[16] Google Research. Autopilot: Workload Autoscaling at Google Scale. EuroSys (2020) [https://research.google/pubs/autopilot-workload-autoscaling-at-google-scale/](https://research.google/pubs/autopilot-workload-autoscaling-at-google-scale/)

[17] Verma et al. Large-scale cluster management at Google with Borg. EuroSys (2015) [https://research.google.com/pubs/archive/43438.pdf](https://research.google.com/pubs/archive/43438.pdf)

[18] Grafana. Load test types. k6 Documentation [https://grafana.com/docs/k6/latest/testing-guides/test-types/](https://grafana.com/docs/k6/latest/testing-guides/test-types/)

[19] Tene, Gil. wrk2: A constant throughput, correct latency recording variant of wrk. GitHub [https://github.com/giltene/wrk2](https://github.com/giltene/wrk2)

[20] AWS. REL01-BP01 Aware of service quotas and constraints. Well-Architected Reliability Pillar [https://docs.aws.amazon.com/wellarchitected/latest/reliability-pillar/rel_manage_service_limits_aware_quotas_and_constraints.html](https://docs.aws.amazon.com/wellarchitected/latest/reliability-pillar/rel_manage_service_limits_aware_quotas_and_constraints.html)

---

上一篇：[SRE-09｜地基｜变更是头号故障源：发布、灰度、回滚与冻结](./09-change-management.md) · [目录](./README.md) · 下一篇：[SRE-11｜韧性｜容灾的目标：RTO/RPO、容灾等级与成本](./11-dr-objectives.md)
