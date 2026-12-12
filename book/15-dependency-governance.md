# SRE-15｜韧性｜依赖治理：超时、重试预算、熔断、降级与亚稳态故障

> **一句话**：依赖出故障时，调用方先看到的是变慢。超时、重试、熔断、降级要一起设计：超时按依赖的延迟分布定，并沿调用链传播截止时间；重试要有预算和抖动，只重试幂等的操作；熔断和舱壁把慢依赖隔开；降级路径平时不跑，故障时就容易出错。做不好会进入亚稳态：触发因素消失后故障仍自我维持，只能靠削减负载恢复。
>
> 🎯 **这篇文档解决什么问题**：一个依赖变慢以后，常见的情形是：调用方的线程被占满，连不需要这个依赖的请求也失败；每一层都在重试，依赖刚恢复又被打倒；熔断器把一个分片的问题扩大成全部失败；降级路径第一次运行就出错；网络已经恢复，系统却停不下来。这篇按超时、重试、退避、幂等、熔断与舱壁、降级的顺序讲每道护栏怎么配、什么时候反而有害，再讲亚稳态故障和两起公开事故，最后把依赖整理成度量表。
>
> 使用方式：第 1–3 章讲变慢、超时和重试预算，最常用；第 4–6 章讲退避、幂等、熔断与舱壁；第 7–8 章讲降级和亚稳态；第 9–10 章讲公开事故和依赖度量。要给一个服务配护栏，直接翻第 12 章的清单。读前最好知道 SRE-10 的过载与重试放大。文中公开数据核对于 2026 年 11 月。

## 导读 · 先给结论

- **依赖坏了，调用方先看到的是变慢**。过载是级联故障最常见的原因[[1]](https://sre.google/sre-book/addressing-cascading-failures/)；典型延迟 10 ms 的远程调用，超时设成 100 ms 或 1 秒，依赖一变慢，在途的并发就可能涨 10 倍或 100 倍[[2]](https://aws.amazon.com/builders-library/dependency-isolation/)。
- **超时按依赖的延迟分布定，截止时间沿调用链传**。区域内调用的超时从下游的延迟指标出发[[3]](https://d1.awsstatic.com/builderslibrary/pdfs/timeouts-retries-and-backoff-with-jitter.pdf)；服务器调后端时不要自己编一个截止时间，要传播上游的[[1]](https://sre.google/sre-book/addressing-cascading-failures/)，否则上游早已放弃，下游还在干活。
- **重试要有预算和抖动**。前端、后端、JavaScript 三层各重试 3 次，一次用户操作在数据库上就是 64 次尝试[[1]](https://sre.google/sre-book/addressing-cascading-failures/)；每请求最多 3 次尝试、每客户端 10% 的重试比例，能把一般情况下的增长压到约 1.1 倍[[4]](https://sre.google/sre-book/handling-overload/)；不加抖动的指数退避做的功最多、用时也最长[[5]](https://aws.amazon.com/blogs/architecture/exponential-backoff-and-jitter/)。
- **熔断、舱壁和降级各有代价**。没有舱壁时，一个过载的分区会耗光整个服务的并发[[2]](https://aws.amazon.com/builders-library/dependency-isolation/)；客户端熔断器会把部分故障变成全部故障[[6]](https://brooker.co.za/blog/2022/02/16/circuit-breakers.html)；降级策略本身也可能把问题放大，比没有降级还糟[[7]](https://aws.amazon.com/builders-library/avoiding-fallback-in-distributed-systems/)。
- **亚稳态：触发消失了，故障还在**。触发因素让系统进入坏状态，反馈循环让它停在那里[[8]](https://sigops.org/s/conferences/hotos/2021/papers/hotos21-s11-bronson.pdf)；OSDI 2022 研究的 22 起亚稳态故障里，重试是最常见的维持机制（超过 50%），削减负载是最常用的缓解手段（超过 50%）[[9]](https://www.usenix.org/system/files/osdi22-huang-lexiang.pdf)。

SRE-10 讲了过载本身，SRE-14 讲了存储怎么扛住自己的故障。本篇讲调用方这一侧：一个依赖变慢或报错时，调用它的服务靠哪些护栏不被拖垮，这些护栏又怎样在配错时反过来把依赖打垮。它们和 SLO、RPO 一样要写下来，是事前写进代码和配置的闭环：每个依赖一行，写超时、重试放大倍数和降级有没有演练过。

![依赖护栏按顺序起作用：超时、重试、熔断与舱壁、降级](assets/15-dependency-governance/fig-01.svg)

## 第 1 章 · 依赖坏了，调用方先看到的是变慢

### 1.1 级联故障从过载开始

SRE 书说，级联故障最常见的原因是过载，大多数级联故障要么直接由服务器过载引起，要么是它的某种延伸[[1]](https://sre.google/sre-book/addressing-cascading-failures/)。一个容易级联的组件过载时会开始崩溃或大量报错；设计得好的组件会拒绝一小部分请求，自己活下来[[1]](https://sre.google/sre-book/addressing-cascading-failures/)。

依赖出问题的样子，多数时候是变慢而不是报错。远程依赖变慢的原因五花八门：网络里某处丢包，依赖的服务器过载，依赖自己的依赖变慢[[2]](https://aws.amazon.com/builders-library/dependency-isolation/)。从调用方看，这些原因的表现都一样：响应时间变长。

### 1.2 变慢为什么比报错更危险

用 Little 定律算一下：在途请求数 = 到达率 × 每个请求的停留时间。示意：每秒 1,000 个请求要调一个依赖，依赖的延迟是 10 ms、100 ms、1,000 ms 时，在途请求分别是 1,000 × 0.01 = 10、1,000 × 0.1 = 100、1,000 × 1 = 1,000 个。

| 依赖延迟 | 在途请求（每秒 1,000 个） | 相对 10 ms 时 |
|---|---|---|
| 10 ms | 10 | 1 倍 |
| 100 ms | 100 | 10 倍 |
| 1,000 ms | 1,000 | 100 倍 |

典型延迟 10 ms 的调用，超时设成 100 ms 或 1 秒，依赖变慢时并发会涨 10 倍或 100 倍，可能把调用方压垮[[2]](https://aws.amazon.com/builders-library/dependency-isolation/)。超时之内，没有任何请求失败，监控上的错误率可能还是零，但调用方的线程、连接和内存已经被占住了。

![依赖变慢时在途请求按延迟线性涨](assets/15-dependency-governance/fig-02.svg)

报错和变慢的差别就在这里（推论）。依赖立刻报错，调用方的线程马上释放，可以去处理下一个请求，影响只限于调这个依赖的那部分功能。依赖变慢，线程被一直占到超时，连不需要这个依赖的请求也拿不到线程。超时设得越长，在途请求能堆得越高，一个依赖的问题就越容易变成调用方整体的问题。

还有一个反直觉的信号。线程都在等网络，CPU 没什么事做，利用率反而下降；按 CPU 扩缩容的系统看到的是「闲」，第 9 章的 Slack 事故里，自动扩缩容正是在这个时候缩掉了 web 层。

### 1.3 只算有用的吞吐：goodput

吞吐量里有一部分对客户端已经没用了。AWS 用 goodput 这个词：吞吐里既没出错、延迟又低到客户端还用得上的那部分[[10]](https://aws.amazon.com/builders-library/using-load-shedding-to-avoid-overload/)。一个极端的例子：服务的中位延迟等于客户端超时时，一半请求超时，可用性只有 50%[[10]](https://aws.amazon.com/builders-library/using-load-shedding-to-avoid-overload/)。服务端可能把这些请求全都处理完了，日志里一片成功，客户端那边一半已经放弃。

所以衡量依赖健不健康，看错误率不够，要看在调用方的超时之内返回的比例。SRE-02 定义 SLI 时把延迟阈值算进「好事件」，就是这个意思。

### 1.4 本篇的护栏顺序

依赖出问题时，调用方的护栏按起作用的先后排成五道：

1. **超时**：多久放弃（第 2 章）。
2. **重试**：放弃以后要不要再来，来几次、什么时候来、哪些能来（第 3–5 章）。
3. **熔断和舱壁**：一直不行时别再来，不行的别拖累别的（第 6 章）。
4. **降级**：不行时返回什么（第 7 章）。
5. **亚稳态**：前面的护栏没起作用、系统停在坏状态时，怎么出来（第 8 章）。

这五道护栏是串在一起的：超时决定了多少请求进入重试，重试的预算决定了熔断器看到的失败率，熔断的粒度决定了会不会误伤健康的分片，降级路径能不能用决定了熔断打开以后用户看到什么。所以它们要一起配，一起记在第 10 章的度量表上。

要限住在途请求，第一道护栏是超时：在多久以后放弃。

## 第 2 章 · 超时：按延迟分布定，沿调用链传播截止时间

### 2.1 从下游的延迟分布出发

AWS 给区域内调用定超时的做法，是从下游服务的延迟指标出发[[3]](https://d1.awsstatic.com/builderslibrary/pdfs/timeouts-retries-and-backoff-with-jitter.pdf)，先选一个可以接受的误判率，比如 0.1%，再看下游延迟分布上对应的分位数，在这个基础上留一些余量。示意：下游 p99 是 120 ms，p99.9 是 300 ms，超时设在 p99.9 再加 20% 的余量，即 300 × 1.2 = 360 ms。如果超时就设在 p99.9，健康的调用里约有 0.1% 会被当成超时。

两头都有代价（推论）。超时设得太短，正常的长尾请求被判成失败，进入重试，平白多出负载；设得太长，依赖变慢时在途请求堆得更高（第 1 章的表）。超时是「愿意等多久」和「愿意为长尾付多少重试」之间的取舍，这个取舍要用下游的实测分布来做，而且下游的延迟分布变了，超时要跟着复核。

### 2.2 截止时间沿调用链传播

一次用户请求往往要经过好几跳。每一跳各自设超时，彼此不知道对方还剩多少时间，就会出现上游已经放弃、下游还在干活的情况。SRE 书的建议是：服务器给后端发 RPC 时不要自己编一个截止时间，而要传播上游的截止时间[[1]](https://sre.google/sre-book/addressing-cascading-failures/)。

书里的例子[[1]](https://sre.google/sre-book/addressing-cascading-failures/)：A 以 10 秒的截止时间调 B；B 花了 8 秒才开始处理这个请求，然后调 C。B 如果传播截止时间，应该给 C 设 2 秒；如果硬编码了 20 秒，C 会一直干下去。复算：C 可能干到第 8 + 20 = 28 秒，比 A 放弃的第 10 秒晚 18 秒。这 18 秒里 C 消耗的资源全部白费，如果 C 正是那个过载的依赖，这些白费的工作还在加重它的过载。

![硬编码截止时间：A 放弃 18 秒后，C 还在工作](assets/15-dependency-governance/fig-03.svg)

部分 gRPC 实现把这件事做进了框架：服务器处理请求时要调另一个服务器，Java、Go 等语言默认自动把入站 RPC 的截止时间传给出站 RPC，C++ 等语言则需要显式开启[[11]](https://grpc.io/docs/guides/deadlines/)。没有用这类框架的服务，要在请求头里显式带上剩余时间，每一跳先减去自己已经花掉的时间，再传下去；剩余时间已经不够完成一次调用的，直接失败，不要再往下发。

### 2.3 传剩余时间，不传时间点

截止时间是一个时间点。把这个时间点原样传给另一台服务器会有问题，因为两台服务器的时钟可能不同步；gRPC 的处理是把它换算成超时，也就是剩余的时长，再传下去[[11]](https://grpc.io/docs/guides/deadlines/)。自己实现截止时间传播时，也按这个做法传剩余时长，下游收到后用自己的时钟换算回时间点。

### 2.4 给刚启动的实例留余地

进程刚启动时，响应请求往往比稳态慢[[1]](https://sre.google/sre-book/addressing-cascading-failures/)：缓存是冷的，连接池还没建好，运行时还在预热。推论：超时和健康检查如果只按稳态的延迟定，扩容时新加的实例一上线就可能被判成不健康，或者让它处理的请求大量超时、进入重试。本想用扩容缓解过载，结果新实例自己先倒下。第 9 章 Slack 的事故里，大量坏实例让 web 层触到了扩缩容组的上限，扩容这条路本身也成了一个会出问题的依赖。

做法是给新实例一个预热期：就绪检查通过之前不接流量，接流量以后逐步加权重（SRE-13 讲过权重怎么挪）。

重试是最容易把依赖打垮的护栏。

## 第 3 章 · 重试会放大负载，要有预算

### 3.1 每层都重试，次数相乘

SRE 书的例子：数据库过载了，后端、前端和 JavaScript 三层都重试 3 次（每层 4 次尝试），一次用户操作就可能在数据库上产生 4³ = 64 次尝试[[1]](https://sre.google/sre-book/addressing-cascading-failures/)。重试在依赖健康时几乎没有成本，依赖过载时却成倍地加大它的负载，而且正好加在它最扛不住的时候。

只看一层也一样。Marc Brooker 的模拟里，每次调用最多重试 N 次，下游 100% 失败时，系统做的功是平时的 1 + N 倍[[12]](https://brooker.co.za/blog/2022/02/28/retries.html)：重试 1 次是 2 倍，重试 3 次是 4 倍。

### 3.2 两层预算：每请求和每客户端

SRE 书的过载一章给了两层预算。第一层是每请求的重试预算，最多 3 次尝试[[4]](https://sre.google/sre-book/handling-overload/)；只有这一层时，下游大面积失败，请求数仍会增长到接近 3 倍[[4]](https://sre.google/sre-book/handling-overload/)。第二层是每客户端的重试预算，重试占全部请求的比例不超过 10%；叠上这一层，一般情况下增长只有 1.1 倍[[4]](https://sre.google/sre-book/handling-overload/)。

| 配置 | 下游失败时请求的增长 | 出处 |
|---|---|---|
| 三层各 4 次尝试，不限 | 最多 64 倍 | SRE 书第 22 章 |
| 每请求最多 3 次尝试 | 接近 3 倍 | SRE 书第 21 章 |
| 再加每客户端 10% 的重试比例 | 约 1.1 倍 | SRE 书第 21 章 |

![重试放大：不限是 64 倍，加客户端预算约 1.1 倍](assets/15-dependency-governance/fig-04.svg)

两层预算管的东西不同。每请求预算防的是单个请求无限重试；每客户端预算防的是所有请求一起重试，它让重试的总量和下游的失败率脱钩，下游失败得越多，能重试的比例也不会超过 10%。

SRE 书还建议考虑服务器范围的重试预算，例如一个进程每分钟只允许 60 次重试，预算用完就不重试，直接让请求失败[[1]](https://sre.google/sre-book/addressing-cascading-failures/)。示意：这个进程每秒处理 200 个请求，每分钟是 12,000 个，60 次重试相当于 0.5% 的请求可以重试。按次数定的预算，流量涨了就相对变紧，流量降了就相对变松，定的时候要按峰值流量换算成比例看一眼。

### 3.3 令牌桶：失败多了，重试自己停下

gRPC 的重试节流是按比例限流的一种实现。客户端为每个服务器维护一个 token_count，初始值是 maxTokens[[13]](https://grpc.io/docs/guides/retry/)；每个失败的 RPC 让它减 1，每个成功的 RPC 让它加 tokenRatio[[14]](https://raw.githubusercontent.com/grpc/proposal/master/A6-client-retries.md)；token_count 低于 maxTokens 的一半时暂停重试，直到计数恢复[[13]](https://grpc.io/docs/guides/retry/)。文档的示例配置是 maxTokens 10、tokenRatio 0.1[[13]](https://grpc.io/docs/guides/retry/)。

按这些规则可以推出它在不同失败率下的行为（推论，示意）。失败率为 p 时，每个 RPC 让令牌平均变化 (1 − p) × 0.1 − p。令变化为零，得到 p = 0.1 / 1.1 ≈ 9.09%：失败率低于这个值，令牌留在上限附近，重试照常；高于这个值，令牌持续下降，从 10 降到 5 以后重试暂停。

| 失败率 | 每个 RPC 令牌平均变化 | 结果 |
|---|---|---|
| 1% | +0.089 | 重试照常 |
| 5% | +0.045 | 重试照常 |
| 9% | +0.001 | 重试照常 |
| 20% | −0.120 | 约 42 个 RPC 后暂停 |
| 50% | −0.450 | 约 11 个 RPC 后暂停 |

![令牌桶：失败率越过约 9% 后，重试会自己停下](assets/15-dependency-governance/fig-05.svg)

Brooker 的模拟给出了同样的形状：每次成功放 0.1 个令牌时，失败率远低于 10% 的时候，自适应重试的表现像 N 次重试；远高于 10% 的时候，像 0.1 次重试[[12]](https://brooker.co.za/blog/2022/02/28/retries.html)。偶发的失败照样能靠重试救回来，大面积失败时重试自动收住，不再给下游加压。

### 3.4 代理层的预算

服务网格或代理也会重试。Envoy 的重试预算用 budget_percent 表示：并发重试的上限是活跃请求和待处理请求之和的一个百分比，例如 100 个活跃请求、budget_percent 为 25 时，最多 25 个活跃重试[[15]](https://www.envoyproxy.io/docs/envoy/latest/api-v3/config/cluster/v3/circuit_breaker.proto)；这个参数可选，默认 20%，同时 min_retry_concurrency 默认保证至少允许 3 个并发重试[[15]](https://www.envoyproxy.io/docs/envoy/latest/api-v3/config/cluster/v3/circuit_breaker.proto)。按默认值算，10、100、1,000 个活跃加待处理请求时，并发重试上限分别是 3、20、200 个。Envoy 的 FAQ 在讲避免级联故障时也建议给上游集群配上重试预算[[16]](https://www.envoyproxy.io/docs/envoy/latest/faq/load_balancing/transient_failures)。

还要看代理在什么条件下重试。Envoy 的 5xx 重试策略，在上游返回任何 5xx 或完全不响应（断开、重置、读超时）时重试[[17]](https://www.envoyproxy.io/docs/envoy/latest/configuration/http/http_filters/router_filter)。读超时之后，上游可能已经执行了这个请求，第 5 章会回到这一点。

### 3.5 看不见的重试

重试不只发生在应用代码里。gRPC 有透明重试：RPC 还没离开客户端时，gRPC 可能无限次透明重试；RPC 到了服务端的 gRPC 库、还没被应用逻辑处理时，做一次透明重试[[13]](https://grpc.io/docs/guides/retry/)。应用层自己写了重试，客户端库配了重试策略，网格层又开了 5xx 重试，三层叠起来就是 3.1 的乘法，而每一层的开发者可能都只知道自己那一层（推论）。

所以「重试」不能只写一个数，要把应用、客户端库、网格每一层的最大尝试次数都列出来再相乘。示意：应用 2 次尝试、网格 2 次尝试，乘起来是 4 次，比任何一层自己看到的都多。更稳妥的做法是约定只在一层重试，其他层关掉，并把这条约定写进评审清单。

重试的时间点还要错开，否则同时醒来的客户端会再造一次峰值。

## 第 4 章 · 退避要加抖动，否则所有客户端一起醒来

### 4.1 受限指数退避

重试之间要等一段时间，等的时长通常按受限指数退避来定：每次尝试之后把退避乘以一个常数，直到某个上限为止[[5]](https://aws.amazon.com/blogs/architecture/exponential-backoff-and-jitter/)。示意：基数 100 ms、每次乘 2、上限 10 秒，九次重试前的等待依次是 100、200、400、800、1,600、3,200、6,400、10,000、10,000 ms。前几次等得短，依赖只是瞬时抖动时很快就能补上；后面等得越来越长，依赖真的坏了时，重试不会一直以高频去敲它；上限保证一个请求不会等到没有意义。

![受限指数退避：不加抖动时每一轮都是一个尖峰](assets/15-dependency-governance/fig-06.svg)

### 4.2 不加抖动，退避只是把峰值推后

指数退避本身不解决同步的问题。设想依赖瞬间坏了一下，一大批客户端在同一时刻失败。它们按同一个序列退避，就会在同一时刻发起第一次重试、同一时刻发起第二次重试，每一轮都是一个尖峰，只是一轮比一轮晚（推论）。AWS 架构博客的模拟比较了几种退避方式，结论是不加抖动的指数退避是明显的输家：做的功更多，用的时间也长得多[[5]](https://aws.amazon.com/blogs/architecture/exponential-backoff-and-jitter/)。

抖动的作用是在退避里加入随机性，把重试在时间上摊开[[3]](https://d1.awsstatic.com/builderslibrary/pdfs/timeouts-retries-and-backoff-with-jitter.pdf)。那篇博客把最简单的一种叫作「完全抖动」（Full Jitter）[[5]](https://aws.amazon.com/blogs/architecture/exponential-backoff-and-jitter/)：每次的等待在 0 到当轮上限之间均匀地随机取。按 4.1 的示意序列，完全抖动下九次等待的期望值是上限的一半：50、100、200、400、800、1,600、3,200、5,000、5,000 ms。同一批失败的客户端，第一次重试不再挤在 100 ms 那一刻，而是散布在 0 到 100 ms 之间。SRE 书的建议更简单：调度重试时，总是用随机化的指数退避[[1]](https://sre.google/sre-book/addressing-cascading-failures/)。

### 4.3 gRPC 的退避配置

gRPC 的重试策略通过服务配置按方法设置，可以配最大尝试次数、初始退避、最大退避、退避乘数和可重试的状态码[[13]](https://grpc.io/docs/guides/retry/)。它对退避加 ±20% 的抖动，避免大量客户端同时去敲服务器[[13]](https://grpc.io/docs/guides/retry/)：算出来是 1 秒的退避，实际等待落在 0.8 到 1.2 秒之间。

±20% 的抖动比完全抖动窄得多。推论：如果一大批客户端在同一时刻失败，±20% 能把第一次重试从一个点摊成一个窗口，窗口宽度是退避本身的 40%；退避越短，这个窗口越窄。依赖同时服务成千上万个客户端时，要看清楚用的是哪种抖动，以及初始退避有多长。

### 4.4 依赖刚恢复时最脆弱

Azure 架构中心把这种现象列为「重试风暴」反模式：恢复期间过多的连接尝试会压垮服务，加剧原来的问题[[18]](https://learn.microsoft.com/en-us/azure/architecture/antipatterns/retry-storm/)；对策是逐步加大重试之间的间隔，例如用指数退避[[18]](https://learn.microsoft.com/en-us/azure/architecture/antipatterns/retry-storm/)。

推论：依赖最脆弱的时刻是它刚刚恢复的时候。此刻它的缓存可能是冷的，连接正在重建，所有在等它的客户端又同时涌回来。没有抖动的重试正好在这时制造一个尖峰，把刚站起来的依赖再次打倒，故障于是一轮接一轮地重复。第 8 章会看到，这正是亚稳态故障最常见的维持方式。

退避和预算决定什么时候重试、重试多少。还有一个前提：这个操作能不能重试。

## 第 5 章 · 只重试幂等的操作

### 5.1 幂等：重发不产生额外的副作用

幂等的操作，是请求可以重发或重试而不产生额外副作用的操作，AWS 称它是分布式系统里很有益的性质[[19]](https://aws.amazon.com/builders-library/making-retries-safe-with-idempotent-APIs/)。读一条记录是幂等的；把一个字段设成某个值也是幂等的；「给账户加 100 元」「创建一个订单」不是，执行两次就多出一次副作用。

重试的前提是幂等，而调用方在超时以后最需要重试的时候，恰恰最不知道对方做没做。请求可能根本没到对方，可能到了还没执行，也可能已经执行完、只是响应丢在了回来的路上。三种情况在调用方看起来一模一样：超时。

### 5.2 用请求 ID 把重试变成重复

AWS 偏好的做法，是在 API 契约里加入一个由调用方提供的唯一客户端请求 ID，同一个调用方带同一个 ID 的请求被视为重复[[19]](https://aws.amazon.com/builders-library/making-retries-safe-with-idempotent-APIs/)。调用方在第一次发送前生成 ID，之后每次重试都带同一个 ID；服务端收到请求时先查这个 ID 处理过没有，处理过就返回原来的结果，不再执行一次。

![超时后不知道对方做没做：请求 ID 让重试只执行一次](assets/15-dependency-governance/fig-07.svg)

实现时有一个要点（推论）：服务端要在同一个事务里记录请求 ID 和执行的结果。如果先执行操作、再单独记录「这个 ID 处理过了」，两步之间进程崩溃，操作已经生效而记录没有写下，重试来了照样会执行第二次。请求 ID 那一列加唯一约束，还能挡住同一个 ID 的两次重试并发到达的情况。

### 5.3 重试非幂等操作的三个入口

非幂等的写被重试，常从下面三处进来（分析）：

| 入口 | 怎么发生 | 对策 |
|---|---|---|
| 应用代码 | 超时后直接重试写操作，不知道第一次是否已执行 | 写操作带请求 ID；没有请求 ID 的写不重试 |
| 客户端库 | 库的重试策略或透明重试对应用不可见（第 3.5 节） | 盘点库的默认重试配置，写操作的方法关掉或限定可重试的状态码 |
| 网格或代理 | Envoy 的 5xx 策略在上游返回 5xx 或读超时时重试[[17]](https://www.envoyproxy.io/docs/envoy/latest/configuration/http/http_filters/router_filter)，读超时时上游可能已经执行完 | 网格层的重试只对声明幂等的方法开放（作者建议） |

第三个入口最容易被忽视：网格层的配置往往由平台团队统一下发，写业务代码的人不知道自己的 POST 会被重试；平台团队不知道哪个方法不能重试。这类约定要写进第 10 章的度量表，「是否幂等」一栏由服务的负责人填。

### 5.4 存储切主时的未提交写

SRE-14 第 3 章说过，多数派复制保证已提交的写不丢，没有提交的写在切主时可能丢掉，客户端要能重试，并处理幂等。两件事在这里接上了：切主那一刻，客户端看到的是超时或连接断开，不知道这次写有没有提交；它带着同一个请求 ID 重试，新主上如果已经有这条写（提交了），服务端查到 ID 返回原结果；如果没有（没提交），就正常执行一次（推论）。请求 ID 和业务数据写在同一个事务里、复制到同一组副本上，这个判断才成立。

超时、重试、退避和幂等处理的是偶尔的失败。依赖持续不行时，调用方要别再去调它，也别让它拖累别的调用。

## 第 6 章 · 熔断和舱壁：把慢依赖隔开，但熔断可能把部分故障变成全部故障

### 6.1 熔断器的三个状态

熔断器把受保护的调用包起来，监测其中的失败[[20]](https://martinfowler.com/bliki/CircuitBreaker.html)。失败到达阈值以后，熔断器跳闸，之后所有经过它的调用直接返回错误，不再真的去调依赖[[20]](https://martinfowler.com/bliki/CircuitBreaker.html)。过了一段重置时间，它进入半开状态，这时的调用是试探性的：成功就把熔断器重置为关闭，失败就重新打开[[20]](https://martinfowler.com/bliki/CircuitBreaker.html)。Azure 的模式文档说明了半开的用意：只放少量请求，防止正在恢复的服务突然被请求淹没[[21]](https://learn.microsoft.com/en-us/azure/architecture/patterns/circuit-breaker)。

![熔断三态：半开只放少量试探请求](assets/15-dependency-governance/fig-08.svg)

熔断器和重试是互补的：重试处理偶尔的失败，熔断器处理持续的失败。它让调用方在依赖坏掉的时候立刻得到一个错误，线程不被占住，依赖也不再承受这部分负载。

### 6.2 默认参数决定反应速度

resilience4j 是 Java 生态里常用的熔断库，它的默认值是：失败率阈值 50%[[22]](https://resilience4j.readme.io/docs/circuitbreaker)；关闭状态下记录调用结果的滑动窗口大小 100[[22]](https://resilience4j.readme.io/docs/circuitbreaker)；每个窗口周期至少记录 100 次调用才计算失败率[[22]](https://resilience4j.readme.io/docs/circuitbreaker)；打开以后等 60,000 ms，即 60 秒，再转为半开[[22]](https://resilience4j.readme.io/docs/circuitbreaker)。

同一组默认值，在不同流量的依赖上表现完全不同。示意：

| 每秒调用数 | 填满 100 次调用的窗口 | 打开 60 秒期间不去调依赖的调用 |
|---|---|---|
| 5 | 20 秒 | 300 次 |
| 50 | 2 秒 | 3,000 次 |
| 500 | 0.2 秒 | 30,000 次 |

推论：低流量的依赖，熔断器要攒 20 秒的调用才能判断，在这 20 秒里每个调用都要等到超时；高流量的依赖，0.2 秒就能判断，可一次打开挡掉的是 3 万次调用，如果是误判，代价同样大。阈值和窗口要按依赖的实际流量配，不能整个服务统一用默认值。

### 6.3 舱壁：给每个依赖一个上限

熔断器管「还要不要调」，舱壁管「最多占多少」。AWS 讲依赖隔离时说，没有舱壁的话，一个过载的分区会让整个服务耗尽并发资源，连和这个依赖无关的请求也会失败[[2]](https://aws.amazon.com/builders-library/dependency-isolation/)。Hystrix 提供两种隔离：THREAD 用独立的线程池执行调用，SEMAPHORE 在调用线程上执行、用信号量限制并发[[23]](https://github.com/netflix/hystrix/wiki/how-it-works)。

用一个示意算清楚。一个服务有 100 个共享工作线程，每秒 1,000 个请求，其中 10% 要调依赖 X，其余请求平均占用一个线程 20 ms：

| 情形 | X 占用的线程 | 其他请求需要的线程 | 结果 |
|---|---|---|---|
| X 延迟 10 ms，无舱壁 | 100 × 0.01 = 1 | 900 × 0.02 = 18 | 共 19 个，富余 |
| X 延迟 1 秒，无舱壁 | 100 × 1 = 100 | 18 | 共需 118 个，池子耗尽，全部请求排队 |
| X 延迟 1 秒，X 限 20 个线程 | 20 | 18（可用 80） | 其他请求正常；X 的调用需要 100 个线程，只有 20 个，80% 被快速拒绝 |

![舱壁：慢依赖只占满自己的 20 个线程](assets/15-dependency-governance/fig-09.svg)

有了舱壁，X 变慢只影响调 X 的那 10% 的请求，而且它们得到的是快速的拒绝而不是漫长的等待；其余 90% 的请求不受影响。舱壁的大小按第 1 章的 Little 定律定：正常时 X 只需要 1 个线程，给 20 个留了 20 倍的余量，又不至于让它吃掉整个池子。

### 6.4 熔断的反面：部分故障变成全部故障

熔断器不是越多越好。Marc Brooker 用一个玩具式的分片存储说明了它的反面：路由层后面有三个存储分片，按键的首字母分到 A–H、I–R、S–Z；现实中更常见的是其中一个分片过载[[6]](https://brooker.co.za/blog/2022/02/16/circuit-breakers.html)。客户端只有一个熔断器时，A–H 分片的失败率把它推过阈值，熔断器打开，发往另外两个健康分片的请求也一起被挡住。他的结论是，熔断器的设计就是把部分故障变成全部故障[[6]](https://brooker.co.za/blog/2022/02/16/circuit-breakers.html)，和分片这类本来要把故障限制在局部的机制正好互相抵消。

Envoy 的熔断是完全分布式、不协调的，提供集群级的最大连接数、最大待处理请求数、最大活跃请求数和最大重试数等几种限制[[24]](https://www.envoyproxy.io/docs/envoy/latest/intro/arch_overview/upstream/circuit_breaking)。每个代理各算各的：它们更像按集群设的舱壁上限，而不是一个全局开关。

熔断的粒度要和故障域对齐（作者建议）。故障按分片发生，熔断就按分片；按主机发生，就按主机（负载均衡里的异常主机摘除更接近这个粒度）。粒度对不齐时，用舱壁和重试预算代替熔断：舱壁限住一个依赖最多占多少，预算限住重试最多加多少，两者都不会因为一部分失败而切断全部调用。

熔断和舱壁让调用方不再等。不再等以后返回什么，就是降级，而降级路径有它自己的风险。

## 第 7 章 · 降级路径平时不跑，故障时最容易出错

### 7.1 降级只提高成功的概率

降级的想法很直接：依赖调不通，就返回一个缺省值、一份旧数据，或者换一条备用路径。AWS 的 Builders' Library 专门写了一篇文章劝人谨慎使用它。文章说，在分布式系统里，降级策略是最难处理的问题之一，对时间敏感的服务尤其如此[[7]](https://aws.amazon.com/builders-library/avoiding-fallback-in-distributed-systems/)；文中的一个案例里，降级策略本身放大了问题，比没有降级还糟[[7]](https://aws.amazon.com/builders-library/avoiding-fallback-in-distributed-systems/)；按他们的经验，降级看上去像是保证成功，通常只是提高了成功的概率[[7]](https://aws.amazon.com/builders-library/avoiding-fallback-in-distributed-systems/)。SRE 书在讲削减负载和优雅降级时也提醒：这些机制过于复杂，本身就会出问题，服务器可能在不需要时进入降级模式，或者在不该的时候进入反馈循环[[1]](https://sre.google/sre-book/addressing-cascading-failures/)。

### 7.2 为什么降级路径容易失败

两个原因都来自「平时不跑」（分析）。

第一，代码没有被真实流量验证过。主路径每秒被执行成千上万次，有问题早就暴露了；降级代码只在依赖出故障时才执行，它面对的往往是最奇怪的输入：依赖一半实例活着、返回半截数据、响应慢到刚好卡在超时边上。单元测试很难覆盖这些情形。

第二，降级路径有自己的依赖，而这个依赖平时几乎没有负载。示意：主路径从推荐服务取个性化列表，降级路径从一个静态列表服务取默认列表。平时只有少量请求走降级，静态列表服务按这个量配了容量；推荐服务一坏，全部请求同时转过去，静态列表服务接到的是平时几十倍的流量，于是降级路径也倒了，用户看到的是两次失败。这和 SRE-12 说的「主备切换是练得最少的变更」是同一类问题：平时不承载流量的路径，在需要它的那一刻才第一次承受全部流量。

![降级路径平时不跑：故障时它要接住全部流量](assets/15-dependency-governance/fig-10.svg)

### 7.3 让降级路径经常被执行

作者建议，降级要满足下面三条之一，否则不如不做：

| 做法 | 怎么做 | 验证什么 |
|---|---|---|
| 平时就跑 | 一直让一小部分流量走降级路径，或者主路径和降级路径并行跑、比较结果 | 代码在真实输入下能工作；降级依赖一直在承载负载 |
| 定期演练 | 按计划让主依赖不可用（接 SRE-16），看降级是否进入、能否接住全部流量、返回的结果用户能不能用 | 进入条件、容量、结果 |
| 不做降级，加固主路径 | 把精力花在让主依赖更可靠上，失败时直接返回错误，让上游的重试和熔断处理 | 主路径的冗余和切换 |

第三条是 AWS 那篇文章的立场：与其写一条平时不跑的备用路径，不如让主路径本身更可靠，或者让失败尽快、明确地暴露给调用方[[7]](https://aws.amazon.com/builders-library/avoiding-fallback-in-distributed-systems/)。选哪一条都要落到度量表上：降级方式、降级依赖的容量、上次演练的日期。

降级的进入条件也要简单。按失败率或超时比例进入，比按一串组合条件进入更容易推断和演练；条件越复杂，越容易出现 SRE 书说的「不该进入时进入」。

前面每道护栏都可能失效。失效的结果有时不是一次事故，而是一个停不下来的状态。

## 第 8 章 · 亚稳态故障：触发消失了，故障还在

### 8.1 定义：触发让系统进入坏状态，维持机制让它留在那里

Bronson 等人在 HotOS 2021 上给亚稳态故障下了定义：它发生在负载来源不受控制的开放系统里，某个触发因素让系统进入一个坏状态，触发因素去掉以后，这个坏状态仍然持续[[8]](https://sigops.org/s/conferences/hotos/2021/papers/hotos21-s11-bronson.pdf)。让它持续的是一个反馈循环，系统会一直停在故障状态，直到采取一个足够大的纠正动作[[8]](https://sigops.org/s/conferences/hotos/2021/papers/hotos21-s11-bronson.pdf)。

这个定义改变了复盘时找根因的方式。论文指出，涉及亚稳态故障的事故，起初常常被归咎于触发因素，根因却是维持效应[[8]](https://sigops.org/s/conferences/hotos/2021/papers/hotos21-s11-bronson.pdf)。在最严重的事故里，反馈循环会传染，让没有接触过触发因素的那部分系统也进入故障状态[[8]](https://sigops.org/s/conferences/hotos/2021/papers/hotos21-s11-bronson.pdf)。OSDI 2022 的研究补了一句：亚稳态故障的根因不是某个具体的硬件故障或软件 bug[[9]](https://www.usenix.org/system/files/osdi22-huang-lexiang.pdf)，所以按 bug 找根因的复盘方法会停在触发因素上。

用第 3、4 章的机制举一个示意。依赖因为一次部署错误变慢了几分钟（触发），调用方开始超时重试，依赖的负载上升到平时的两三倍；部署回滚以后，依赖本身没问题了，但它面对的是平时两三倍的负载，处理不过来，继续超时，客户端继续重试（维持）。只要重试的量足够大，这个状态可以一直持续下去。

![亚稳态：触发因素让系统越过界线，维持机制让它回不来](assets/15-dependency-governance/fig-11.svg)

### 8.2 有多常见

Huang 等人在 OSDI 2022 研究了来自 11 个组织的 22 起亚稳态故障[[9]](https://www.usenix.org/system/files/osdi22-huang-lexiang.pdf)，并指出 AWS 过去十年的 15 起重大故障里，至少有 4 起是亚稳态故障[[9]](https://www.usenix.org/system/files/osdi22-huang-lexiang.pdf)，复算约 27%。研究的几组比例：

| 维度 | 结论 | 出处 |
|---|---|---|
| 触发因素 | 约 45% 是工程师错误，如有 bug 的配置或代码部署；约 35% 是负载激增 | OSDI 2022 |
| 维持机制 | 最常见的是重试策略，超过 50% 的事件受它影响 | OSDI 2022 |
| 持续时间 | 1.5 到 73.53 小时，4 到 10 小时最常见（35%） | OSDI 2022 |
| 缓解手段 | 削减负载最常用，超过 50% 的事件用了它 | OSDI 2022 |

![22 起亚稳态故障：触发多是人为错误，维持多是重试](assets/15-dependency-governance/fig-12.svg)

这组数字来自公开的事故报告，有选择偏差，但方向很清楚：触发因素五花八门，维持机制却集中在少数几种，重试排第一。

### 8.3 为什么削减负载有用

推论：维持机制要靠多出来的负载喂着，重试、冷缓存之后的回源都是这类负载。削减负载，把系统的输入降到它在坏状态下也处理得过来的水平，在途请求开始下降，超时变少，重试变少，系统回到好状态；之后再一点点放回流量，每一步都看在途请求和错误率是否稳定，放得太快会再次越过界线。SRE-10 讲了怎么削减负载，SRE-13 讲了怎么按权重一步步放回流量。

反过来，触发因素修好了、故障却还在的时候，继续找触发因素没有用。这时值班负责人的第一个动作是削减负载，而不是回滚第三次。

### 8.4 护栏切断的正是维持机制

把第 2 到 7 章放回这个框架里看：超时限住在途请求，重试预算和令牌桶限住重试的总量，抖动拆掉同步的重试尖峰，舱壁不让一个慢依赖吃掉整个服务的资源。它们共同切断的，就是 OSDI 2022 统计里最常见的那种维持机制。

复盘时也要沿着这个框架问（接 SRE-08）：触发因素是什么；触发因素消失以后，是什么让系统停在坏状态；那个维持机制在哪条护栏上漏了过去。只回答第一个问题的复盘，行动项会落在「下次别犯这个错」，而下一次的触发因素会是另一个。

两起公开事故把这些机制放在一起：一起是依赖变慢加上自动扩缩容，一起是所有东西共用的一个依赖。

## 第 9 章 · 读公开事故：Slack 2021-01-04 与 Roblox 2021-10

### 9.1 【公开事故】Slack 2021-01-04：依赖变慢，扩缩容反而缩容

2021 年 1 月 4 日，Slack 的一个 AWS Transit Gateway 过载了[[25]](https://slack.engineering/slacks-outage-on-january-4th-2021/)。6:57（美西时间）时 Slack 仍在线，消息发送成功率已降至 99%，平时在 99.999% 以上[[25]](https://slack.engineering/slacks-outage-on-january-4th-2021/)（复算：失败率从不足 0.001% 涨到 1%，超过平时的 1,000 倍）。随后 7:00 整点小高峰叠加网络问题，丢包增加让 web 层调用后端的延迟高了许多，web 层系统资源被占满，Slack 不可用[[25]](https://slack.engineering/slacks-outage-on-january-4th-2021/)。

接下来发生的正是第 1 章说的那种反直觉的信号。7:00 之前的网络问题让线程把更多时间花在等待上，CPU 利用率因此下降，触发了一些自动缩容[[25]](https://slack.engineering/slacks-outage-on-january-4th-2021/)，自动扩缩容系统缩掉了一部分 web 层[[25]](https://slack.engineering/slacks-outage-on-january-4th-2021/)。随后 Slack 在 7:01 到 7:15 之间试图给 web 层加 1,200 台服务器[[25]](https://slack.engineering/slacks-outage-on-january-4th-2021/)。扩容本身也是一个依赖：负责开机器的 provision-service 在网络状况不佳时同时开这么多实例，撞上了两个资源瓶颈，最主要的是 Linux 打开文件数的上限，另外还超过了一项 AWS 配额[[25]](https://slack.engineering/slacks-outage-on-january-4th-2021/)。大量开坏的实例让 web 层触到了预设的扩缩容组大小上限[[25]](https://slack.engineering/slacks-outage-on-january-4th-2021/)。整个过程中工程师也没有监控看板可用：看板与告警服务与后端数据库不在同一 VPC，因依赖过载的 Transit Gateway 而先失效（指标后端仍可直接查询）；随后又因为 provision-service 过载，开不出新的看板服务实例[[25]](https://slack.engineering/slacks-outage-on-january-4th-2021/)。

恢复分几步。8:15 左右 provision-service 恢复，健康的实例开始投入服务[[25]](https://slack.engineering/slacks-outage-on-january-4th-2021/)；9:15 左右，Slack 仍比平时慢、错误率仍高，但已经是降级而不是中断[[25]](https://slack.engineering/slacks-outage-on-january-4th-2021/)；10:40，修复网络的变更在所有可用区生效，网络、错误率和延迟恢复正常[[25]](https://slack.engineering/slacks-outage-on-january-4th-2021/)。复盘未给出事故确切开始时刻，若从 6:57 这一观测点算至 10:40 恢复共 223 分钟（约 3.72 小时）；8:15 和 9:15 分别是该时刻后的第 78 和第 138 分钟。

![Slack 2021-01-04：依赖变慢让 CPU 下降，扩缩容反而缩掉 web 层](assets/15-dependency-governance/fig-13.svg)

改进项里有两条直接对着依赖治理：重新评估健康检查和自动扩缩容的配置，避免再次在极端情况下无意中压垮 provision-service[[25]](https://slack.engineering/slacks-outage-on-january-4th-2021/)；定期压测 provision-service，这次的扩容规模超过了以往压测过的规模[[25]](https://slack.engineering/slacks-outage-on-january-4th-2021/)。推论有两条。一是 CPU 在依赖变慢时是反向的信号，按 CPU 扩缩容的服务，扩缩容策略要加上在途请求或延迟的约束，否则依赖越慢、缩得越多。二是扩容路径和监控看板都是依赖，它们在故障时要承受平时没有的负载，要列出来，并按故障时的规模压测。

### 9.2 【公开事故】Roblox 2021-10：一个依赖承担了太多用途

Roblox 的故障从 2021 年 10 月 28 日开始，10 月 31 日完全恢复，持续 73 小时[[26]](https://postmortem.io/incidents/roblox--2022-01-20--return-to-service-oct-2021-outage/)，周日 16:45（复盘注为太平洋时间 PST）所有玩家恢复访问[[26]](https://postmortem.io/incidents/roblox--2022-01-20--return-to-service-oct-2021-outage/)。Roblox 用 Consul 做服务发现、健康检查、会话锁（给高可用系统用）和 KV 存储[[26]](https://postmortem.io/incidents/roblox--2022-01-20--return-to-service-oct-2021-outage/)。在异常高的读写负载下启用了 Consul 一个比较新的 streaming 特性，导致过度争用和性能下降；他们的负载条件还触发了 BoltDB 的一个病态性能问题[[26]](https://postmortem.io/incidents/roblox--2022-01-20--return-to-service-oct-2021-outage/)。复盘总结，一个 Consul 集群承载多种负载，加重了这些问题的影响[[26]](https://postmortem.io/incidents/roblox--2022-01-20--return-to-service-oct-2021-outage/)。

这起故障和重试关系不大，它说明的是另一件事：一个依赖承担的用途越多，它坏掉时能用来排障和恢复的东西就越少。遥测系统和 Consul 之间有循环依赖，Consul 不健康时，本可以帮他们找到问题的遥测数据也没有了[[26]](https://postmortem.io/incidents/roblox--2022-01-20--return-to-service-oct-2021-outage/)。恢复阶段，缓存系统存在 Consul KV 里的内部调度数据不正确（很可能和之前对 Consul 集群做的快照重置有关），小缓存的部署比预期慢，大缓存的部署一直完不成[[26]](https://postmortem.io/incidents/roblox--2022-01-20--return-to-service-oct-2021-outage/)。排障依赖它，恢复也依赖它。

推论：每个依赖除了写「谁调用它」，还要写「谁的排障和恢复路径依赖它」。服务发现、配置中心、密钥服务这类被几乎所有系统依赖的组件，要单独核对一遍：它坏了的时候，观察它的监控、修复它的工具、重建它的流程，有没有哪一样也要靠它。

### 9.3 两起事故的共同点

两起事故都不是某一条护栏配错了这么简单。Slack 那次，没人把「扩缩容按 CPU 做」「扩容依赖 provision-service」「看板跨 VPC 依赖 TGW、重建又依赖 provision-service」放在同一张表上看过；Roblox 那次，没人把「遥测依赖 Consul」「缓存调度数据存在 Consul」和「Consul 承载多种负载」放在一起看过。依赖关系分散在各个团队的配置里，故障时才第一次被串起来。

## 第 10 章 · 每个依赖一行：超时、重试放大倍数和降级演练

依赖的配置散在应用代码、客户端库、服务网格和基础设施里，由不同的团队维护。第 9 章的两起事故里，出问题的都是没人放在一起看过的依赖关系。这些依赖要收进一张度量表：每一行是一个「调用方 × 依赖」，回答事故时值班负责人最先要问的三件事：这个依赖变慢了，调用方最多会堆多少请求、放大多少重试；它坏了，用户看到什么；修它的时候，要靠谁。

### 10.1 每一行记十栏

| 栏目 | 回答的问题 | 出自 |
|---|---|---|
| 调用方、依赖、是否在关键路径 | 谁调谁；依赖坏了是不是直接影响用户 | 第 1 章 |
| 下游 p99、p99.9 | 超时的依据，从调用方一侧测 | 第 2 章 |
| 超时与截止时间传播 | 超时多少；是否传播上游的截止时间 | 第 2 章 |
| 每层的最大尝试次数和乘积 | 应用、客户端库、网格各几次，乘起来几次 | 第 3 章 |
| 重试预算与退避 | 每客户端比例、令牌桶或代理的预算；是否加抖动 | 第 3、4 章 |
| 是否幂等 | 写操作有没有请求 ID；网格层对这个方法开不开重试 | 第 5 章 |
| 舱壁与熔断 | 舱壁的容量；熔断按什么粒度、阈值多少 | 第 6 章 |
| 降级方式与上次演练 | 坏了返回什么；带日期的演练记录，或写「不可降级」 | 第 7 章 |
| 恢复路径依赖 | 排障和恢复要不要靠这个依赖 | 第 9 章 |
| 负责角色 | 哪个值班角色负责这一行 | SRE-07 |

最容易写错的是第四栏。只写「重试 1 次」不够，写清是哪一层的 1 次；没有配重试的层也要写出来，写成 1 次尝试，否则下次升级客户端库、默认值变了，没有人会注意到。

### 10.2 一张示意的依赖度量表

下面的服务和数字都是示意：

| 调用方 → 依赖 | 关键路径 | p99 / p99.9 | 超时、传播 | 每层尝试与乘积 | 预算与退避 | 幂等 | 舱壁 / 熔断 | 降级与演练 | 恢复路径依赖 |
|---|---|---|---|---|---|---|---|---|---|
| 下单 → 订单库 | 是 | 120 / 300 ms | 360 ms，传播 | 应用 2 × 库 1 × 网格 2 = 4 | 每客户端 10%，完全抖动 | 请求 ID | 连接池 20 / 不熔断 | 不可降级 | 否 |
| 商品页 → 推荐服务 | 否 | 80 / 200 ms | 240 ms，传播 | 应用 1 × 库 1 × 网格 2 = 2 | 网格预算 20% | 只读 | 线程 20 / 按实例摘除 | 静态列表，上次演练 2026-10（示意） | 否 |
| 全部服务 → 服务发现 | 是 | 5 / 20 ms | 50 ms，不传播 | 应用 1 × 库 3 × 网格 1 = 3 | 库内置退避 | 只读 | 无 / 无 | 用本地缓存的上次结果 | 是：监控、部署、配置下发都要它 |

每一格怎么来：订单库的超时按第 2 章，p99.9 的 300 ms 加 20% 是 360 ms；尝试次数按第 3.5 节，三层相乘是 4 次，已经超过第 3.2 节每请求 3 次的上限，这一格要改，最简单的是关掉网格层对这个方法的重试，乘积降到 2。推荐服务可以降级，但降级路径（静态列表）的容量要单独核对，演练那一格有日期才算数。服务发现这一行最要紧的是最后一格：它坏了的时候，监控、部署、配置下发都受影响，这正是 Roblox 那次的结构，要单独列出它坏了时的排障和恢复步骤。

![依赖度量表：每层重试相乘，恢复路径依赖要单独标出](assets/15-dependency-governance/fig-14.svg)

### 10.3 按「调用方 × 依赖」记，不按依赖合并

同一个依赖，被关键路径和非关键路径调用时，超时、重试和降级都可能不同；合并成一行，就只能写一个数，写哪个都有一半是错的。重试的乘积也只有在一条具体的调用链上才算得出来。

度量表要和配置放在一起评审。改客户端库版本、改网格的重试策略、加一个新依赖时，同一个变更里更新对应的行（作者建议）；每季度和实际部署对一次，看有没有配置漂移，有没有新冒出来的排障依赖。值班手册里，依赖的延迟告警直接链到这张表，告警响起时先看这一行的最后两栏。

度量表列出来以后，最常见的错误配置也就能逐条对照了。

## 第 11 章 · 反模式与边界

| 反模式 | 现象 | 原因 | 改法 |
|---|---|---|---|
| **超时比上游的截止时间还长** | 上游早已放弃，下游还在为它干活，过载的依赖越发过载 | 每一跳自己编截止时间；SRE 书的例子里 C 比 A 放弃晚 18 秒[[1]](https://sre.google/sre-book/addressing-cascading-failures/) | 传播上游的截止时间，传剩余时长[[11]](https://grpc.io/docs/guides/deadlines/)；剩余时间不够就直接失败 |
| **每层各自重试，不限总量** | 一次用户操作在数据库上变成几十次尝试 | 三层各 4 次尝试就是 64 次[[1]](https://sre.google/sre-book/addressing-cascading-failures/)；客户端库的透明重试应用看不见[[13]](https://grpc.io/docs/guides/retry/) | 度量表里列出每层次数并相乘；约定只在一层重试；加每客户端 10% 的比例预算[[4]](https://sre.google/sre-book/handling-overload/) |
| **退避不加抖动** | 依赖刚恢复就被一波整齐的重试再次打倒 | 不加抖动的指数退避做的功最多、用时最长[[5]](https://aws.amazon.com/blogs/architecture/exponential-backoff-and-jitter/) | 总是用随机化的指数退避[[1]](https://sre.google/sre-book/addressing-cascading-failures/)；注意 ±20% 的窄抖动在初始退避很短时摊得不开 |
| **重试非幂等的写** | 超时重试后订单、扣款出现两次 | 超时后不知道第一次有没有执行；幂等才能安全重试[[19]](https://aws.amazon.com/builders-library/making-retries-safe-with-idempotent-APIs/) | 写操作带调用方生成的请求 ID，服务端同一事务里记录 ID 和结果 |
| **网格层对所有方法开 5xx 重试** | 业务代码没写重试，POST 却被执行了两次 | Envoy 的 5xx 策略在读超时时也会重试[[17]](https://www.envoyproxy.io/docs/envoy/latest/configuration/http/http_filters/router_filter) | 网格层重试只对声明幂等的方法开放，由服务负责人在度量表里标明 |
| **一个全局熔断器挡一个分片的故障** | 一个分片过载，所有分片的请求一起被拒 | 熔断器会把部分故障变成全部故障[[6]](https://brooker.co.za/blog/2022/02/16/circuit-breakers.html) | 熔断粒度和故障域对齐；对不齐时用舱壁和重试预算代替 |
| **共享线程池不设舱壁** | 一个依赖变慢，和它无关的请求也超时 | 一个过载的分区会耗光整个服务的并发[[2]](https://aws.amazon.com/builders-library/dependency-isolation/) | 每个关键依赖一个线程池或信号量上限[[23]](https://github.com/netflix/hystrix/wiki/how-it-works)，容量按 Little 定律算 |
| **降级路径从不演练** | 主依赖一坏，降级路径也跟着倒 | 降级策略可能放大问题，通常只是提高成功的概率[[7]](https://aws.amazon.com/builders-library/avoiding-fallback-in-distributed-systems/) | 降级平时就跑一小部分流量，或定期演练；降级依赖按全部流量核对容量 |
| **按 CPU 扩缩容** | 依赖变慢时反而缩容 | 线程在等待，CPU 利用率下降，触发了自动缩容[[25]](https://slack.engineering/slacks-outage-on-january-4th-2021/) | 扩缩容加上在途请求或延迟的约束；扩容路径本身按故障时的规模压测 |
| **排障工具依赖被排障的系统** | 出事时监控也没了，只能盲修 | Roblox 的遥测系统和 Consul 循环依赖[[26]](https://postmortem.io/incidents/roblox--2022-01-20--return-to-service-oct-2021-outage/) | 度量表里标出恢复路径依赖；监控和恢复工具对这类依赖要有独立的路径 |
| **复盘停在触发因素** | 同类故障换一个触发因素又来一次 | 亚稳态故障的根因是维持效应，常被误归到触发因素上[[8]](https://sigops.org/s/conferences/hotos/2021/papers/hotos21-s11-bronson.pdf) | 复盘问「触发消失后什么让系统留在坏状态」，行动项落在护栏上 |

**边界**：

- Envoy、gRPC、resilience4j 的默认值取自本文核对时的官方文档，照做前查所用的版本。
- OSDI 2022 的比例基于 11 个组织公开报告里的 22 起亚稳态故障，公开报告有选择偏差；比例说明方向，不是发生率。
- 在途请求、舱壁、令牌桶、熔断窗口的算例都是示意；令牌桶的临界失败率是按文档的规则推出来的，不是文档给的数。
- 本篇讲同步调用链上的护栏。异步消息链路的背压、服务网格里重试和熔断的具体配置，不在本篇范围内。

## 第 12 章 · Runbook：给一个服务配依赖护栏的检查清单

清单分四组，对应第 10 章度量表的栏目。每条都写了判定标准；达不到的，要么上线前改掉，要么作为差距登记到度量表里。

### 12.1 超时

- [ ] **超时按下游的延迟分布定**：先定可以接受的误超时率，再取下游对应的分位数加余量（第 2.1 节）。判定：度量表里写着 p99.9 和超时，配置注释里说明了来源。
- [ ] **截止时间沿调用链传播**：传剩余时长而不是时间点。判定：从入口追一条调用链，每一跳的超时都来自上游剩余的时间，没有硬编码。
- [ ] **给新实例留预热期**：就绪检查通过前不接流量，接流量后逐步加权重。判定：扩容演练里新实例的首分钟错误率不高于稳态。

### 12.2 重试

- [ ] **每层的尝试次数和乘积**：应用、客户端库、网格三层都写出来。判定：乘积不超过 3（与每请求 3 次尝试的预算一致，建议）。
- [ ] **有按比例的重试预算**：每客户端 10% 的比例、gRPC 的重试节流或代理的 budget_percent，至少一种。判定：让下游 100% 失败，调用方发出的请求不超过平时的 1.1 倍左右。
- [ ] **退避加抖动**：随机化的指数退避，写清基数、乘数和上限。判定：大批客户端同时失败后，重试的时间分布是摊开的，没有整齐的尖峰。
- [ ] **只重试幂等的操作**：写操作带请求 ID，服务端在同一事务里记录。判定：网格和客户端库对未声明幂等的方法不重试；用同一个请求 ID 重放一次写，只生效一次。

### 12.3 隔离与熔断

- [ ] **关键依赖有舱壁**：线程池或信号量上限，按「依赖的请求速率 × 依赖变慢时的延迟」核对容量。判定：把一个依赖的延迟注入到 1 秒，不调它的请求延迟不变。
- [ ] **熔断粒度和故障域对齐**：分片存储按分片，多实例服务按实例。判定：一个分片故障时，其他分片的请求成功率不变。
- [ ] **熔断参数按流量配**：窗口填满时间和打开时长按依赖的实际流量算过（第 6.2 节）。判定：度量表里写着窗口填满要多少秒、打开一次挡掉多少调用。

### 12.4 降级与恢复

- [ ] **降级方式写明**：不能降级就写「不可降级」。判定：度量表里每一行都有值。
- [ ] **降级路径被执行过**：平时就跑一小部分流量，或者有演练记录。判定：最近一个季度内有带日期的记录（建议），演练时降级依赖接住了全部流量。
- [ ] **恢复路径不依赖故障对象**：服务发现、配置中心这类公共依赖，列出它坏了时的排障和恢复步骤。判定：步骤里没有一步需要它本身是好的。
- [ ] **有削减负载的预案**：触发因素修好了故障还在时，先削减负载，再按权重逐步放回。判定：预案写明先削哪些流量、每一步放回多少、看哪几个指标。

清单跑完，每个依赖都有了超时的依据、重试的总倍数和带日期的降级演练。这些都还是「应该能行」，能不能真的行，要在故障真的发生之前，按计划让它发生一次。这是 SRE-16 的内容。

## 延伸阅读

- 📎 [SRE-08｜地基｜复盘与组织学习：无责复盘、行动项闭环、怎么读公开事故](./08-postmortem.md)：复盘为什么不能停在触发因素
- 📎 [SRE-10｜地基｜容量与过载：排队论、利用率与压测](./10-capacity-overload.md)：过载、削减负载和自适应节流
- 📎 [SRE-12｜韧性｜多活与单元化：从主备到 cell 架构](./12-multi-active-cells.md)：按故障域隔离
- 📎 [SRE-14｜韧性｜数据面高可用：数据库、缓存、KV 的副本、一致性与故障域](./14-data-plane-ha.md)：存储切主时的未提交写
- 📎 [SRE-16｜韧性｜演练与混沌工程：从 game day 到持续验证](./16-chaos-drills.md)：护栏怎么在演练里验证
- 📎 [SRE-19｜云原生｜流量治理下沉：服务网格、网关与 Gateway API](./19-traffic-mesh-gateway.md)：服务网格里的重试与熔断配置
- 📎 [CTL-07｜重试预算与截止时间传播](https://zyaochen.github.io/sre-control/07-retry-budget-deadline/)（SRE-Control）：重试放大算术与 deadline 透传
- 📎 [CTL-08｜熔断与异常摘除的动态行为](https://zyaochen.github.io/sre-control/08-circuit-breaker-outlier/)（SRE-Control）：熔断与异常摘除的恢复振荡

## 已知局限与修订记录

1. **默认值以版本为准**：Envoy 的 budget_percent、gRPC 的重试节流、resilience4j 的熔断参数取自本文核对时的官方文档，照做前查所用版本。
2. **研究样本有范围**：OSDI 2022 的比例基于 11 个组织公开报告里的 22 起亚稳态故障，公开报告本身有选择偏差。
3. **算例是示意**：在途请求、舱壁容量、令牌桶在不同失败率下的行为、熔断窗口的填满时间都按示意参数算出；令牌桶的临界失败率是按文档规则推出来的，不是文档给的数。
4. **事故来源**：Roblox 官方页面对脚本访问返回 403，本文引用的是 postmortem.io 收录的原文；Slack 的时间线是官方博客给的太平洋时间。
5. **没有覆盖的部分**：本篇没有展开服务网格里重试和熔断的具体配置（见 SRE-19），也没有讲异步消息链路的背压。

修订记录：2026-11-28 初版。

## 参考文献

按正文首次引用顺序编号，资料核对于 2026 年 11 月。

[1] Mike Ulrich. Addressing Cascading Failures. Site Reliability Engineering, Ch.22 (2016) [https://sre.google/sre-book/addressing-cascading-failures/](https://sre.google/sre-book/addressing-cascading-failures/)

[2] AWS Builders' Library. Using dependency isolation to contain concurrency overload. AWS (2022) [https://aws.amazon.com/builders-library/dependency-isolation/](https://aws.amazon.com/builders-library/dependency-isolation/)

[3] Marc Brooker. Timeouts, Retries, and Backoff with Jitter. AWS Builders' Library (2019) [https://d1.awsstatic.com/builderslibrary/pdfs/timeouts-retries-and-backoff-with-jitter.pdf](https://d1.awsstatic.com/builderslibrary/pdfs/timeouts-retries-and-backoff-with-jitter.pdf)

[4] Google. Site Reliability Engineering, Ch.21 Handling Overload (2016) [https://sre.google/sre-book/handling-overload/](https://sre.google/sre-book/handling-overload/)

[5] Marc Brooker. Exponential Backoff and Jitter. AWS Architecture Blog (2015) [https://aws.amazon.com/blogs/architecture/exponential-backoff-and-jitter/](https://aws.amazon.com/blogs/architecture/exponential-backoff-and-jitter/)

[6] Marc Brooker. Will circuit breakers solve my problems? (2022) [https://brooker.co.za/blog/2022/02/16/circuit-breakers.html](https://brooker.co.za/blog/2022/02/16/circuit-breakers.html)

[7] AWS. Avoiding Fallback in Distributed Systems. AWS Builders' Library [https://aws.amazon.com/builders-library/avoiding-fallback-in-distributed-systems/](https://aws.amazon.com/builders-library/avoiding-fallback-in-distributed-systems/)

[8] Nathan Bronson et al. Metastable Failures in Distributed Systems. HotOS (2021) [https://sigops.org/s/conferences/hotos/2021/papers/hotos21-s11-bronson.pdf](https://sigops.org/s/conferences/hotos/2021/papers/hotos21-s11-bronson.pdf)

[9] Lexiang Huang et al. Metastable Failures in the Wild. USENIX OSDI (2022) [https://www.usenix.org/system/files/osdi22-huang-lexiang.pdf](https://www.usenix.org/system/files/osdi22-huang-lexiang.pdf)

[10] AWS Builders' Library. Using load shedding to avoid overload [https://aws.amazon.com/builders-library/using-load-shedding-to-avoid-overload/](https://aws.amazon.com/builders-library/using-load-shedding-to-avoid-overload/)

[11] gRPC project. Deadlines. gRPC documentation (n.d.) [https://grpc.io/docs/guides/deadlines/](https://grpc.io/docs/guides/deadlines/)

[12] Marc Brooker. Fixing retries with token buckets and circuit breakers (2022) [https://brooker.co.za/blog/2022/02/28/retries.html](https://brooker.co.za/blog/2022/02/28/retries.html)

[13] gRPC project. Retry. gRPC documentation [https://grpc.io/docs/guides/retry/](https://grpc.io/docs/guides/retry/)

[14] Noah Eisen, Eric Gribkoff. gRFC A6: gRPC Retry Design (Client Retries). GitHub (2017, updated 2024) [https://raw.githubusercontent.com/grpc/proposal/master/A6-client-retries.md](https://raw.githubusercontent.com/grpc/proposal/master/A6-client-retries.md)

[15] Envoy Documentation. config.cluster.v3.CircuitBreakers (proto) [https://www.envoyproxy.io/docs/envoy/latest/api-v3/config/cluster/v3/circuit_breaker.proto](https://www.envoyproxy.io/docs/envoy/latest/api-v3/config/cluster/v3/circuit_breaker.proto)

[16] Envoy project. Transient Failures. Envoy documentation (n.d.) [https://www.envoyproxy.io/docs/envoy/latest/faq/load_balancing/transient_failures](https://www.envoyproxy.io/docs/envoy/latest/faq/load_balancing/transient_failures)

[17] Envoy project. Router. Envoy documentation (n.d.) [https://www.envoyproxy.io/docs/envoy/latest/configuration/http/http_filters/router_filter](https://www.envoyproxy.io/docs/envoy/latest/configuration/http/http_filters/router_filter)

[18] Microsoft Learn. Retry Storm Antipattern. Azure Architecture Center [https://learn.microsoft.com/en-us/azure/architecture/antipatterns/retry-storm/](https://learn.microsoft.com/en-us/azure/architecture/antipatterns/retry-storm/)

[19] AWS. Making Retries Safe with Idempotent APIs. AWS Builders' Library [https://aws.amazon.com/builders-library/making-retries-safe-with-idempotent-APIs/](https://aws.amazon.com/builders-library/making-retries-safe-with-idempotent-APIs/)

[20] Martin Fowler. Circuit Breaker. martinfowler.com (2014) [https://martinfowler.com/bliki/CircuitBreaker.html](https://martinfowler.com/bliki/CircuitBreaker.html)

[21] Microsoft Azure Architecture Center. Circuit Breaker pattern [https://learn.microsoft.com/en-us/azure/architecture/patterns/circuit-breaker](https://learn.microsoft.com/en-us/azure/architecture/patterns/circuit-breaker)

[22] resilience4j. Circuit Breaker. resilience4j documentation [https://resilience4j.readme.io/docs/circuitbreaker](https://resilience4j.readme.io/docs/circuitbreaker)

[23] Netflix. Hystrix How it Works. GitHub Wiki [https://github.com/netflix/hystrix/wiki/how-it-works](https://github.com/netflix/hystrix/wiki/how-it-works)

[24] Envoy project. Circuit Breaking. Envoy documentation [https://www.envoyproxy.io/docs/envoy/latest/intro/arch_overview/upstream/circuit_breaking](https://www.envoyproxy.io/docs/envoy/latest/intro/arch_overview/upstream/circuit_breaking)

[25] Laura Nolan. Slack's Outage on January 4th 2021. Slack Engineering (2021) [https://slack.engineering/slacks-outage-on-january-4th-2021/](https://slack.engineering/slacks-outage-on-january-4th-2021/)

[26] Daniel Sturman et al. Roblox Return to Service. Roblox / postmortem.io (2022) [https://postmortem.io/incidents/roblox--2022-01-20--return-to-service-oct-2021-outage/](https://postmortem.io/incidents/roblox--2022-01-20--return-to-service-oct-2021-outage/)

---

上一篇：[SRE-14｜韧性｜数据面高可用：数据库、缓存、KV 的副本、一致性与故障域](./14-data-plane-ha.md) · [目录](./README.md) · 下一篇：[SRE-16｜韧性｜演练与混沌工程：从 game day 到持续验证](./16-chaos-drills.md)
