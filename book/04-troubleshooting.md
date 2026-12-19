# SRE-04｜地基｜排障靠方法：USE/RED、性能分析与根因定位

> 排障不是翻监控碰运气，而是带着假设做检验。先止损，再按 USE 查资源、按 RED 查服务，把已经洗清的部分记下来缩小范围。
>
> 量延迟要看分布并防测量工具自身的偏差，容器里的慢先查节流和 OOM，最后落到一组可修复的点而非单一“根因”。文中公开数据核对于 2026 年 11 月。

## 核心结论

- **止损和诊断是两件事**：第一步是在当前条件下让系统尽量工作[[1]](https://sre.google/sre-book/effective-troubleshooting/)；排障卡壳常出在分诊、检查、诊断三步，根源是对系统理解不够深[[1]](https://sre.google/sre-book/effective-troubleshooting/)。
- **排障靠方法缩小未知**：先用 USE 查每个资源的利用率、饱和度与错误[[2]](https://www.brendangregg.com/usemethod.html)，再用 RED 从请求视角验证服务层症状[[3]](https://grafana.com/blog/2018/08/02/the-red-method-how-to-instrument-your-services/)；没有方法的分析会变成数据钓鱼，可能在一个问题上耗费数月[[4]](https://www.brendangregg.com/methodology.html)。
- **平均值与完整链路压测都会掩盖尾部**：单机 1 万次里只有 1 次慢，2000 台扇出后近五分之一的用户请求变慢[[5]](https://www.barroso.org/publications/TheTailAtScale.pdf)；完整链路压测的协调遗漏会漏掉卡顿期的高延迟样本[[6]](https://raw.githubusercontent.com/giltene/wrk2/master/README.md)。
- **终点是一组可修的点**：复杂系统的事故需要多个缺陷同时存在，把原因归到单一根因是错的[[7]](https://how.complexsystems.fail/)。

![排障五步：止损、假设、检验、定位、修复点](assets/04-troubleshooting/fig-01.svg)

## 第 1 章 · 排障先止损，原因可以晚一点找

排障的第一步是在当前条件下让系统工作得尽量好，找根因排在后面。Google SRE 书用 Triage（分诊）强调这一点：看到告警第一件事可能是启用降级、熔断或关闭某个子系统来阻止级联故障[[1]](https://sre.google/sre-book/effective-troubleshooting/)，而不是立刻打开调试器查代码。止损和诊断的分离很重要：一个人专注于缓解（限流、切流、回滚），另一个人同时开始诊断，两者并行可以缩短用户受影响的时长。

低效排障的共同病因是对系统理解不够。排障卡壳通常发生在三个阶段：分诊（Triage）、检查（Examine）、诊断（Diagnose）[[1]](https://sre.google/sre-book/effective-troubleshooting/)，往往源于缺乏深入的系统理解。需要弄清哪些部件会导致用户可见故障、它们之间的依赖关系是什么，以及可能以哪些方式出错。

排障诊断中有三个关键问题[[1]](https://sre.google/sre-book/effective-troubleshooting/)：
- **What**：系统在做什么？监控数据和日志显示的是什么活动？
- **Where**：资源或流量流向了哪里？是不是去了错误的地方？
- **Why**：为什么这样做？这个行为是正常的还是异常的？

按这个顺序逐层回答，可以把“系统坏了”缩窄到“第 X 层的 Y 组件出问题了”。

### 1.1 止损是第一优先级，改代码不是

在止损阶段直接改代码是常见误区。止损动作需要快速验证和可回滚，而改代码涉及编译、测试、部署全过程，既拖慢止损，又可能引入新 bug，把已知故障变成不可控状态。先用降级、切流、回滚这类快速动作止损，确认用户不再受影响后，再花时间诊断根因。

紧急情况下，止损的可回滚性比一步到位更重要。比如发现数据库查询变慢，暂时返回缓存旧数据或默认值只是权宜之计，却能立刻缓解不可用；等系统稳住后再细致修复根因。

另一个常见错误是没止损就开始翻日志。故障期间日志量大、噪声多，止损后系统回到稳态，再对照故障时段的日志，异常更容易看出来。而且用户受影响的时长由止损时间决定，不由诊断时间决定。

每个止损动作都要记下时间点。事后复盘或对比监控时，如果没有准确的止损时间，很难对上日志里发生了什么。降级的起止、故障的开始和恢复都应按时间线结构化记下，例如：14:23 检测到慢、14:25 启用降级、14:28 恢复正常、14:30 停止降级，方便团队快速同步现状。

### 1.2 止损动作怎么选

可用的止损动作不多，选哪个取决于故障关联面（示意，作者整理）：

| 止损动作 | 适合的情形 | 风险 | 怎么撤回 |
|---|---|---|---|
| 回滚最近的发布或配置 | 故障开始时间和一次变更对得上 | 回滚本身也是一次变更；数据格式变了时可能回不去 | 重新发布 |
| 切流（摘除实例、可用区或区域） | 故障集中在某个故障域 | 剩下的容量接不住全部流量时会引发过载（SRE-03 第 8 章） | 把流量切回 |
| 降级（关闭非核心功能、返回缓存） | 某个依赖变慢或出错 | 降级路径平时少用，可能自己有问题 | 打开开关 |
| 限流 | 流量突增、下游过载 | 拒掉的是真实用户的请求 | 放宽阈值 |
| 扩容 | 容量不足且扩容链路本身健康 | 扩容慢，扩出来的实例可能有同样的问题 | 缩回 |

选择顺序大致是：能回滚先回滚，回滚不了再切流或降级，限流和扩容放在后面。回滚把系统拉回已知可用的状态，其他动作都是在未知状态上加约束。多人参与时可分别承担缓解、诊断、对外沟通与时间线记录，具体分工组织见 SRE-07。

### 1.3 虚假相关是系统越大越难避免的陷阱

系统越大、指标越多，巧合的相关性越难避免[[1]](https://sre.google/sre-book/effective-troubleshooting/)。比如存储延迟升高的同时 GC 暂停变长，工程师容易以为是 GC 拖慢了存储；实际上两者都可能是内存容量紧张引发的共同结果。验证因果要靠假设检验：如果认为 X 导致了 Y，保持其他条件不变只改变 X，Y 应该随之改变；若 Y 不变，这个假设就可以排除。

### 1.4 可复现的测试用例加快调试速度

拥有可靠的可复现测试用例可以加快调试[[1]](https://sre.google/sre-book/effective-troubleshooting/)：既省去等待随机问题重现的时间，也能在非生产环境使用内核 Profiler、动态插桩等线上不宜直接运行的高风险调试手段。

问题难复现时，先花时间构造测试用例。收到“某个时段请求变慢”的报告，先尝试用相同流量模式在测试环境重现；即便只能部分复现，也足以验证假设。问题查清后，这个测试用例还能防止同类 bug 在后续发布中回归。

止损缩短故障持续时间，诊断决定问题能否真正修掉；两件事可以并行，但顺序不能反。

## 第 2 章 · 排障是假设检验，第一个假设是"最近改了什么"

排障形式上是假设-演绎方法的应用[[1]](https://sre.google/sre-book/effective-troubleshooting/)：依据观测值与系统模型，迭代提出可能原因并检验。循环是：观察 → 提出假设 → 设计检验 → 执行检验 → 排除或保留 → 回到观察，每轮把怀疑范围缩小，直到找出足够多的修复点。

![每个假设都要有检验，检验结果写下来](assets/04-troubleshooting/fig-02.svg)

排障从“最近改了什么”开始。正常运行的系统往往保持稳定，直到外部变化触发故障，例如部署新版本、修改配置参数或负载模式变化[[1]](https://sre.google/sre-book/effective-troubleshooting/)。设计良好的系统会保留完整的部署和配置变更日志[[1]](https://sre.google/sre-book/effective-troubleshooting/)，排障第一步就查过去 24 小时的变更。

### 2.1 假设要有清单记录

每条假设都应记录下来，包括提出时间、具体内容、检验方式、结果以及排除还是继续深入。这样做有三个用处：一是防止重复验证已经排除的方向；二是事后复盘能看清排障逻辑，方便下次参考；三是轮班交接时，接班人能迅速掌握已排除项和当前焦点。

下面是一个假设记录表的样子（示意）：

| 时间 | 假设 | 检验方法 | 结果 | 状态 |
|---|---|---|---|---|
| 14:23 | 数据库连接池耗尽 | `show status where variable_name like '%conn%'` | 连接数只有 50 / 100 | 排除 |
| 14:28 | 磁盘空间不足 | `df -h` | 85% 利用率，有空间 | 排除 |
| 14:35 | 网络丢包增加 | `sar -n EDEV 1 10` | 丢包数正常 | 排除 |
| 14:42 | 应用 CPU 节流 | `cat /sys/fs/cgroup/cpu.stat` | nr_throttled > 1000 | 保留，需要深入 |

以下是一个示意的排障场景填入表格的例子（标「示意」，只用于说明形式，不代表真实事故）：

| 时间 | 假设 | 检验方法 | 结果 | 状态 |
|---|---|---|---|---|
| 09:00 | 【示意】最近改了什么 | 查过去 24h 变更日志 | 昨天上线了新的缓存层，同时关闭了两个低流量实例 | 保留，可能相关 |
| 09:05 | 【示意】缓存未命中率升高 | `redis INFO stats` 看 misses 数 | 未命中率从 0.5% 升到 3% | 保留，直接相关 |
| 09:12 | 【示意】缓存容量不足 | `redis INFO memory` 看 used_memory | 已用 8GB / 10GB，但无驱逐日志 | 排除 |
| 09:18 | 【示意】缓存键的 TTL 设置太短 | 看配置：`TTL_SECONDS=3600` | 3600s = 1 小时，对这个访问模式太短 | 确认 |

### 2.2 排除法缩小范围

检查并排除一个资源后要记下来，通过排除法逐个剔除无关部分，就能迅速收窄目标[[8]](https://www.brendangregg.com/Articles/Netflix_Linux_Perf_Analysis_60s.pdf)。比如确认网络、磁盘都正常后，焦点就能完全集中在 CPU 或内存上。

排除标准要清晰。“磁盘看起来没问题”过于模糊，写成“iostat 的 await 低于平时基线、%util 远低于 60%，磁盘排除”（具体数按基线定），后续回看或交接时都能一眼确认，不用从头再查。

### 2.3 多层系统：从栈底或栈顶系统地逐层检查

线上系统大多是多层的，故障可能同时涉及多层，也可能只在某一层显现。选定一个起点（从应用层往下，或从基础设施层往上）逐层核查关键组件，可以保证覆盖完整，不被某个显眼症状带偏。

在分布式系统里，逐层检查可以结合二分法提速。若用户请求从客户端到服务端经过 10 多个中间层，逐个排查太慢；先验证中间某一层（如 API 网关）是否异常，有异常就往下查，正常就往上查，能快速定界故障层级。

设计良好的系统会在关键节点记录活动，便于追踪请求流转[[1]](https://sre.google/sre-book/effective-troubleshooting/)。完整的部署日志、配置变更日志和关键路径事件，是定位“何时变坏”的基础。

### 2.4 两个排障思维的陷阱

第一个陷阱是认定“刚改过的参数就是元凶”。追踪近期变更是正确起点，但仍须验证：时间上巧合的无关改动并不少见。按假设检验的办法，把参数改回原值或调整为其他值看现象是否变化；若问题依旧，这个参数就可以排除。

第二个陷阱是把“变化的指标”当作根因。指标变化常常只是表现，原因还在更上一层。比如数据库查询延迟升高，可能是原因，也可能是数据量暴涨导致的结果，必须继续追问数据量为何增长，确认它是因还是果再决定深入方向。

假设记录表记的是每一步的现状测量，排除掉的行越多，差距所在的位置越清晰。

## 第 3 章 · 没有方法的排障会变成钓鱼

无方法论的性能分析容易演变成漫无目的的数据钓鱼，可能在一个问题上耗费数月[[4]](https://www.brendangregg.com/methodology.html)。常见的反方法有三种：路灯反方法、随机变更和甩锅。

### 3.1 三个反方法及其代价

- **路灯反方法**[[4]](https://www.brendangregg.com/methodology.html)：挑选自己熟悉或顺手的可观测工具去找显眼问题。直觉上这很省事，因为过去曾用它查出过问题，但真实瓶颈可能需要完全不同的工具。比如 CPU 利用率不高但服务很慢时，只盯 CPU 工具就会漏掉 I/O 或锁竞争。它难被察觉，因为工具和数据都是真的，只是看错了地方，导致排障方向从一开始就偏了。
- **随机变更**[[4]](https://www.brendangregg.com/methodology.html)：测出性能基线后，不经分析就随机挑一个参数朝两个方向试调，比基线好就留、否则回退。它诱人之处在于很快能试出一个“好像有效”的改法，但同时引入了大量新变量，破坏排障现场，导致测试逻辑混乱、下次无法复现。
- **甩锅**[[4]](https://www.brendangregg.com/methodology.html)：找一个不由自己负责的组件，假设问题出在那里并转给对应团队。紧急跨团队协作时尤其常见；一旦假设错了，两个团队的时间一起浪费，故障拖得更久。

![三个反方法，各自漏掉了什么](assets/04-troubleshooting/fig-03.svg)

### 3.2 USE 和 RED：有方法的排障

避开反方法要靠覆盖全系统的清单，最常用的是 USE 和 RED 两套方法。

USE 方法[[2]](https://www.brendangregg.com/usemethod.html)从资源视角检查三个维度：Utilization（利用率）、Saturation（饱和度）、Errors（错误）。CPU、磁盘、网络、内存每个资源都要过一遍这三个维度，分别回答忙不忙、有没有排队、有没有出错。

RED 方法[[3]](https://grafana.com/blog/2018/08/02/the-red-method-how-to-instrument-your-services/)补充应用层的请求视角，对每个服务查 Rate（请求速率）、Errors（错误率）、Duration（延迟）。两套骨架合起来，让工程师按顺序回答“各资源怎样、各服务请求怎样”，强制全面核查而不是跟着感觉翻面板。

### 3.3 【示意】同一个故障，有方法和没方法

一个服务的 p99 延迟从 80 ms 升到 400 ms，CPU 利用率只有 30%。

按路灯反方法走：负责人熟悉 CPU 剖析，先跑火焰图，发现 JSON 序列化占了 20% 采样就去优化序列化。一天后改完上线，延迟没变。CPU 只有 30%，CPU 上的热点不是这次变慢的原因。

按随机变更走：有人把线程池从 200 调到 400，延迟略有下降于是保留。没人分得清是线程池起了作用，还是那段时间流量刚好回落；参数一改，原来的现场也没了。

按 USE 走：CPU 利用率 30%、运行队列正常、无错误，排除；内存无换页，排除；磁盘 %util 超过 60%、avgqu-sz 大于 1、await 升高，磁盘出现饱和迹象，进入下一步。再查写盘进程，发现新上线的调试日志把同一块盘打满。

三种走法的差别不在工具，而在顺序：USE 先把每个资源都量一遍再决定深挖哪一个，前两种都是先猜深挖目标再找证据。

### 3.4 方法的作用：指引不是答案

USE 和 RED 给出排查方向，不是最终答案；它们是骨架，真正定位仍需在框架内用更细的工具和指标深入。排障卡住时，先检查有没有漏掉的资源：CPU、磁盘、网络、内存、GC 是否都完整过了一遍 USE 三个维度，漏掉的立刻补查。清单还能教给新人，让值班排查不再只靠少数熟悉系统的老手。

方法定下的是采样顺序：先按清单把每个资源、每个服务量一遍，再决定深挖哪里，差距才不会因为漏量而被放过。

## 第 4 章 · USE：每个资源查利用率、饱和度、错误

USE（Utilization, Saturation, Errors）方法对任何资源检查三个维度[[2]](https://www.brendangregg.com/usemethod.html)。它把“系统很慢”拆成每个资源上三个可测量的问题，检查顺序由资源清单决定，不由工具熟悉度决定。

### 4.1 USE 的三个维度

- **利用率（Utilization）**：资源在处理工作时忙碌的平均时间占比[[2]](https://www.brendangregg.com/usemethod.html)。例如 CPU 执行指令时间或磁盘处理读写时间占总时间的比例，数学上写作 `忙碌时间 / (忙碌时间 + 闲置时间)`，范围 0% 到 100%。100% 利用率通常明确指向瓶颈[[2]](https://www.brendangregg.com/usemethod.html)，但平均 50% 也可能掩盖突发毛刺，必须同时看饱和度。
- **饱和度（Saturation）**：资源有多少额外待处理的工作[[2]](https://www.brendangregg.com/usemethod.html)，通常表现为排队等待。在 Linux 上，CPU 饱和度看运行队列长度，磁盘饱和度看 I/O 请求队列。一个资源可以 100% 忙碌却没有排队，此时性能仍不错；反过来平均只忙 30% 但队列长期堆积，说明处理不过来。
- **错误（Errors）**：错误事件的计数[[2]](https://www.brendangregg.com/usemethod.html)。错误通常更快、更容易解释，可以作为优化项优先检查[[2]](https://www.brendangregg.com/usemethod.html)，如网络丢包重传或磁盘 I/O 失败，往往是问题最直接的证据。

### 4.2 把 USE 落到 Linux

排障登上 Linux 机器，需要明确每个资源用哪条命令、看哪个字段：

- **CPU**：`vmstat` 输出的 r 列是运行队列中的进程数，超过 CPU 核心数通常表示 CPU 饱和[[8]](https://www.brendangregg.com/Articles/Netflix_Linux_Perf_Analysis_60s.pdf)。比如 8 核机器 r 长期在 20，说明除了正在跑的 8 个，约有 12 个在排队。用 `mpstat -P ALL 1` 看单核利用率：若个别核特别热而其余核空闲，说明存在单线程瓶颈[[8]](https://www.brendangregg.com/Articles/Netflix_Linux_Perf_Analysis_60s.pdf)，此时 `vmstat` 的 us 可能只有 20–30%，优化方向是并行化而非提频。常见误读是看平均 CPU 不高就排除 CPU 瓶颈；正确做法是用 mpstat 逐核对比找热核。
- **磁盘**：`iostat -xz 1` 的 await 列是毫秒级平均 I/O 时间（含排队与服务时间），变长是设备变慢或堆积的饱和信号；avgqu-sz 大于 1 表示可能的设备饱和；%util 超过 60% 通常导致性能下降[[8]](https://www.brendangregg.com/Articles/Netflix_Linux_Perf_Analysis_60s.pdf)。常见误读是只看 %util 为 50% 就排除磁盘问题；正确做法是三项合看，同时注意能并行处理的设备（如 SSD、RAID 逻辑设备）即便 %util 到 100% 也未必饱和。
- **系统时间**：`vmstat` 的 sy 列是系统时间占比，超过 20% 需要深究，可能源于内核 I/O 处理或高频上下文切换；wa 列是 I/O 等待占比，偏高通常指向磁盘瓶颈[[8]](https://www.brendangregg.com/Articles/Netflix_Linux_Perf_Analysis_60s.pdf)。两列合看能区分类型：sy 高 + wa 低偏向计算或系统调用频繁，sy 低 + wa 高偏向 I/O 瓶颈。
- **网络**：`sar -n TCP,ETCP 1` 看 TCP 重传计数（retrans/s），持续不为零属于网络错误指标（E），既可能来自不可靠链路，也可能来自服务器过载丢包[[8]](https://www.brendangregg.com/Articles/Netflix_Linux_Perf_Analysis_60s.pdf)。常见误读是以为重传只由网络故障引起。

示意算例：一台 8 核机器，`vmstat 1` 连续 10 次采样 r 在 16–20 之间，即约 8–12 个进程排队，CPU 饱和。用 mpstat 确认各核均匀跑满，说明计算需求真实存在，应优化算法或加机器；若 r 不高但单核接近 100% 而其余核空闲，则是单线程瓶颈，应查跑在热核上的代码（若有两个核同时接近 100% 而其余空闲，则对应两线程/少数线程瓶颈或绑核）。

![USE 落到 Linux：每个资源看哪个数](assets/04-troubleshooting/fig-04.svg)

### 4.3 Load average 的局限

Linux 的 load average 既包含等待 CPU 的进程，也包含阻塞在不可中断 I/O 的进程[[8]](https://www.brendangregg.com/Articles/Netflix_Linux_Perf_Analysis_60s.pdf)。uptime 显示的 load average 是合并值，例如 load 为 20 时，可能全在等 CPU，也可能一半等 CPU 一半等磁盘，或全在等磁盘。必须配合 `vmstat` 的 r 列（CPU 排队）和 wa 列（I/O 等待）拆开判断。

### 4.4 USE 在排障中的位置

USE 回答“哪个资源有问题”，但不知道用户看到了什么。排障应先用第 5 章的 RED 确认服务层症状，再用 USE 向资源层下钻；每个资源填满三格，才算量过。

## 第 5 章 · RED 和黄金信号：从请求的角度看服务

USE 看资源有没有被用满，用户关心的是请求有没有被及时、正确地处理，这要换到服务的角度看。

### 5.1 RED 方法与黄金信号

RED 方法补充了 USE 在应用层的视角[[3]](https://grafana.com/blog/2018/08/02/the-red-method-how-to-instrument-your-services/)，对每个服务查三个指标：Rate（每秒请求速率）、Errors（失败请求比例）、Duration（请求完成时间分布）。示意：某服务常态为 1000 req/s、错误率 0.1%、p99 50 ms；错误率升到 1% 或 p99 涨到 200 ms，都能第一时间发出信号。

Google SRE 书定义的黄金信号有四个[[9]](https://sre.google/sre-book/monitoring-distributed-systems/)：Latency（延迟）、Traffic（流量）、Errors（错误）、Saturation（饱和度）。对照来看，Rate 对应 Traffic，Duration 对应 Latency，Errors 两边都有，RED 少的 Saturation 正好由 USE 的资源排队补齐。

由此可见，只看资源层的平均饱和度会漏掉单服务异常：整个集群 CPU 平均不到 50%，某个关键服务的 p99 可能已经是平时的 10 倍（示意），必须按服务看 RED。

### 5.2 RED 的三项怎么埋点

- **Rate（请求速率）**：记录每秒入站的请求数。Prometheus 中常用计数器 `http_requests_total`，用 PromQL `rate(http_requests_total[5m])` 计算 5 分钟平均速率。速率变化本身未必是故障，但突然下降往往预示上游熔断或某个依赖异常，是第一时间的告警信号。埋点要按端点或服务分别计数，例如电商系统分别记 `/order/create`、`/item/list`、`/cart/add` 的速率，才能定位到具体功能模块。
- **Errors（错误率）**：记录每秒失败的请求数，按状态码分别统计 `http_requests_total{status="5xx"}`、`http_requests_total{status="4xx"}`。计算 5xx 占比时用 `sum(rate(http_requests_total{status=~"5.."}[5m])) / sum(rate(http_requests_total[5m]))`，先用 `sum` 聚合掉 `status` 标签，再求比例。配合阈值告警（如 5 分钟超 0.1%），突增往往指向真实问题。除 HTTP 状态码外，还要记录返回 200 但业务失败的应用层错误（例如“库存不足”），才能反映真实失败面。
- **Duration（延迟分布）**：记录每个请求的完成时间，跨实例聚合分位数要用直方图而非摘要。Prometheus 用 `histogram_quantile(0.99, sum by (le) (rate(http_request_duration_seconds_bucket[5m])))` 算 p99，其中 `le` 是直方图的桶边界（bucket edge），`sum by (le)` 保留桶维度以支持百分位计算。桶边界按 1 ms、10 ms、100 ms、1 s 等覆盖预期延迟范围。分布式系统中 p95 或 p99 比平均值更能说明问题，因为平均值掩盖尾部慢请求（见第 7 章）。
- **RED 与 USE 的配合**：先看 RED 判断服务层是否真有问题（Rate 降、Errors 升或 Duration 长），再看 USE 定位资源瓶颈。若 Duration 变长而 CPU 利用率不高，往往指向 I/O 瓶颈或网络延迟；若 CPU 和磁盘利用率都低而延迟仍高，多半是网络或慢速外部依赖（如慢查询数据库）。这样从症状层（RED）到资源层（USE）逐步收窄范围。

### 5.3 成功和失败请求的延迟分开看

监控系统要回答两个核心问题：什么出了问题（症状）和为什么（原因）[[9]](https://sre.google/sre-book/monitoring-distributed-systems/)。黑盒监控对告警有严格约束：只在问题既已发生且对真实用户造成影响时才向人类告警[[9]](https://sre.google/sre-book/monitoring-distributed-systems/)，避免过度打扰。

延迟统计必须区分成功请求与失败请求[[9]](https://sre.google/sre-book/monitoring-distributed-systems/)。失败请求通常返回更快，成功请求的延迟才代表真实响应能力。比如服务在过载时快速返回 HTTP 503，混算平均延迟反而下降，用户主观感受却变差。分别计算 `histogram_quantile(0.99, sum by (le) (rate(http_request_duration_seconds_bucket{status="200"}[5m])))` 得到成功请求 p99，用 `status=~"5.."` 得到失败请求 p99，才能看清成功请求有没有被拖慢。把 100 ms 的成功请求和 1 ms 的快速失败混在一起求平均，会掩盖用户实际遭遇的卡顿。

RED 的三个数和 SRE-02 的 SLI 是同一类东西：错误率就是可用性 SLI 的反面，Duration 的分位数就是延迟 SLI。排障时看 RED，等于直接看现状与目标差了多少。

![USE 看资源，RED 看服务，黄金信号两头都管](assets/04-troubleshooting/fig-05.svg)

## 第 6 章 · 登上机器的前 60 秒：先看错误和饱和

登上 Linux 机器排障，Netflix 性能工程团队总结了前 60 秒要跑的十条命令[[8]](https://www.brendangregg.com/Articles/Netflix_Linux_Perf_Analysis_60s.pdf)，逐一跑完可在一分钟左右拿到资源与进程概览。

### 6.1 十条命令与检查顺序

十条标准命令是[[8]](https://www.brendangregg.com/Articles/Netflix_Linux_Perf_Analysis_60s.pdf)：`uptime`、`dmesg | tail`、`vmstat 1`、`mpstat -P ALL 1`、`pidstat 1`、`iostat -xz 1`、`free -m`、`sar -n DEV 1`、`sar -n TCP,ETCP 1`、`top`。

关键在检查顺序：先看错误和饱和，再看利用率[[8]](https://www.brendangregg.com/Articles/Netflix_Linux_Perf_Analysis_60s.pdf)，因为前者更易解释、常指向问题核心，而利用率往往是结果。所以查内核错误的 `dmesg` 排第二，`vmstat` 的饱和信号也在前。检查过的资源逐项记下，靠排除法收窄研究目标[[8]](https://www.brendangregg.com/Articles/Netflix_Linux_Perf_Analysis_60s.pdf)。

### 6.2 各条命令看什么

按检查顺序说明每条命令看什么字段、看到什么现象说明什么：

- **`uptime`**：显示 1 分钟、5 分钟、15 分钟的 load average。Linux 的 load average 既包含想上 CPU 的进程，也包含阻塞在不可中断 I/O 的进程[[8]](https://www.brendangregg.com/Articles/Netflix_Linux_Perf_Analysis_60s.pdf)，是一个混合值。例如 load 是 20，可能全在等 CPU，也可能一半等 CPU 一半等 I/O，单看 load 不能定性，需要后续命令拆解。
- **`dmesg | tail`**：查看最近 10 条内核环缓冲区（kernel ring buffer）日志，排查可能引发性能问题的直接错误[[8]](https://www.brendangregg.com/Articles/Netflix_Linux_Perf_Analysis_60s.pdf)，例如内存不足触发的 OOM kill 记录、硬盘 I/O error、CPU 过热（Thermal）等。这一步属于错误维度（E），往往直指根源。
- **`vmstat 1`**：每秒持续采样，重点看 r（运行队列）、sy（系统态时间）、wa（I/O 等待）。r 超过 CPU 核心数表示 CPU 饱和[[8]](https://www.brendangregg.com/Articles/Netflix_Linux_Perf_Analysis_60s.pdf)；sy 高于 20% 需要深究内核 I/O 处理或频繁上下文切换[[8]](https://www.brendangregg.com/Articles/Netflix_Linux_Perf_Analysis_60s.pdf)；wa 持续偏高说明 CPU 在等磁盘完成 I/O，通常指向磁盘瓶颈[[8]](https://www.brendangregg.com/Articles/Netflix_Linux_Perf_Analysis_60s.pdf)。三列合看就能把 load average 拆成 CPU 饱和还是 I/O 饱和。
- **`mpstat -P ALL 1`**：查看每个 CPU 核心的利用率（CPU0、CPU1 等）。所有核均匀跑满说明计算需求真实存在；单个核特别热而其余核空闲，表示存在单线程瓶颈[[8]](https://www.brendangregg.com/Articles/Netflix_Linux_Perf_Analysis_60s.pdf)，需要优化该段逻辑或改用并行处理。
- **`pidstat 1`**：每秒滚动输出各进程 CPU 占比（`%CPU`），快速定位耗 CPU 的进程；加 `-d` 参数运行 `pidstat -d 1` 可看各进程磁盘读写（kB_rd/s、kB_wr/s）。若 `vmstat` 的 wa 很高但 `pidstat -d 1` 中没有哪个进程读写特别大，I/O 往往来自内存回写等内核后台进程。
- **`iostat -xz 1`**：查看每块磁盘的 I/O 状况。await 是平均 I/O 耗时（毫秒），偏高说明设备响应慢或排队久[[8]](https://www.brendangregg.com/Articles/Netflix_Linux_Perf_Analysis_60s.pdf)；avgqu-sz 是平均队列长度，大于 1 提示可能饱和[[8]](https://www.brendangregg.com/Articles/Netflix_Linux_Perf_Analysis_60s.pdf)；%util 为设备利用率，超过 60% 通常伴随性能下降[[8]](https://www.brendangregg.com/Articles/Netflix_Linux_Perf_Analysis_60s.pdf)。三项合看判断磁盘是否成为瓶颈。
- **`free -m`**：以 MiB（按 1024² 字节换算）显示内存使用情况，重点看 `available` 列（实际可用内存）。可用内存过低会触发内存压力，引发 swap 或 OOM kill，对应利用率（U）检查。
- **`sar -n DEV 1`**：查看各网卡吞吐（RX kB/s、TX kB/s），检查网络利用率（U）是否接近网卡上限，如千兆网卡约 125 MB/s。
- **`sar -n TCP,ETCP 1`**：查看 TCP 重传计数（retrans/s）与建连失败（atmptf/s）。重传上升指向网络链路异常或服务器过载丢包[[8]](https://www.brendangregg.com/Articles/Netflix_Linux_Perf_Analysis_60s.pdf)，对应网络错误（E）。
- **`top`**：汇总复核各进程 CPU 与内存占比，交叉确认前面采样的判断。

### 6.3 【示意】输出与解读

以下是一台 8 核 Linux 机器遭遇 CPU 饱和和磁盘 I/O 压力时的示意输出（作者构造，不代表真实数据）：

```
$ vmstat 1
procs -----------memory---------- ---swap-- -----io---- -system-- ------cpu-----
 r  b   swpd   free   buff  cache   si   so    bi    bo   in   cs us sy id wa st
 2  0      0 1024000 128000 2048000   0    0   100   200  5000 8000 60  8 27  5  0
20  1      0 512000  64000 1536000   0    0  2000  3000 12000 18000 58 15  7 20  0
18  2      0 256000  32000 1024000   0    0  3200  4500 15000 22000 55 18  2 25  0
```

按 USE 维度逐列解读：

**CPU 利用率与饱和度**
- **r = 20**：8 核机器运行队列为 20，约 12 个进程在排队，CPU 饱和度高[[8]](https://www.brendangregg.com/Articles/Netflix_Linux_Perf_Analysis_60s.pdf)。
- **us = 55–58%**：后两次采样用户态 CPU 占 55–58%，应用计算负载高。
- **id = 2–7%**：CPU 闲置时间极少，利用率已近上限。

**系统与 I/O**
- **sy = 15–18%**：系统态偏高，内核在密集处理 I/O、内存管理或上下文切换。
- **wa = 20–25%**：I/O 等待占比高，CPU 大量时间在等磁盘完成 I/O，是 I/O 瓶颈的直接信号[[8]](https://www.brendangregg.com/Articles/Netflix_Linux_Perf_Analysis_60s.pdf)。
- **bi = 2000–3200、bo = 3000–4500**：每秒读写块数均处于高位。

**进程状态**
- **b = 1–2**：1–2 个进程阻塞在不可中断 I/O，只能等磁盘完成。

综合判断：这台机器同时存在 CPU 饱和（r > 核数[[8]](https://www.brendangregg.com/Articles/Netflix_Linux_Perf_Analysis_60s.pdf)）和 I/O 瓶颈（wa、bi/bo 偏高），可能是某项磁盘扫描导致 I/O 堆积并连带拖高等待。下一步用 `iostat -xz 1` 核查 await 与 avgqu-sz 确认磁盘饱和程度，同时用 `pidstat -d 1` 找出 kB_rd/s 或 kB_wr/s 最高的进程。

### 6.4 60 秒之后做什么

十条命令只给高层次概览，回答“系统在哪一层出问题”，靠排除法决定下一步：

- uptime 和 vmstat 的 r、wa、sy 都正常：可暂排底层资源，转向应用层或外部依赖。
- vmstat r 超核数但磁盘正常：CPU 饱和而磁盘无压，下一步用第 9 章的 on-CPU 剖析查热点代码。
- iostat 显示 await 高、avgqu-sz > 1：磁盘 I/O 是确定瓶颈，用 pidstat 或 eBPF 追查写盘进程。

记下已洗清的资源很关键：确认 CPU 正常就不必跑 on-CPU 火焰图，确认磁盘空闲就不必查 I/O 调用栈。

### 6.5 60 秒命令的局限

若问题是偶发毫秒级抖动（如每秒内卡顿 100 毫秒），60 秒采样可能采不到；若是长周期潮汐（如每小时一次高峰），60 秒窗口又太短，需按特征调整频率与时长。在容器里运行这十条命令看到的是宿主机指标，须结合容器 cgroup 的 `cpu.stat` 和 `memory.stat` 区分容器限额与宿主机紧张（见第 10 章）。

60 秒的产物是一张排除表：哪些资源已洗清、哪些要深挖。它把第 4 章的 USE 清单落成上机动作，也决定第 7–9 章的工具先用在哪里。

![60 秒十条命令，各管 USE 的一格](assets/04-troubleshooting/fig-06.svg)

## 第 7 章 · 平均数藏住了要找的那个慢请求

平均延迟数字会隐藏尾部的真实问题：超大规模系统中，少数机器上的罕见延迟会变成绝大多数用户的常态。

### 7.1 一台机器上的罕见慢，扇出后变成大多数用户遇到的问题

想象一个在线服务，单台机器上每 100 个请求中有 1 个会延迟 1 秒，其余都在 100 毫秒以内完成，单机平均延迟看起来不错。但若一个用户请求需要从 100 台机器并行收集结果，情况就变了：

假设各台机器独立，慢的概率是 0.01，所有 100 台都快的概率是 $`0.99^{100} = 0.366`$，至少有一台慢的概率升至 $`1 - 0.99^{100} = 63.4\%`$ [[5]](https://www.barroso.org/publications/TheTailAtScale.pdf)。超过六成用户请求会遭遇 1 秒延迟；扇出架构的用户体验由最慢的分片决定，而非平均情况。

扇出更大的系统会更凸显这一点。假设单台机器每 10,000 个请求中只有 1 个超过 1 秒（0.01% 的概率），包含 2,000 台服务器的服务在单个用户请求中，约有 $`1 - (1 - 10^{-4})^{2000} = 18.1\%`$ 的请求超过 1 秒 [[5]](https://www.barroso.org/publications/TheTailAtScale.pdf)。五分之一的用户请求变慢，从边界情况升级为常规事件。

这种现象叫“尾延迟放大”（tail latency amplification）。规模越大，单机上看不见的毛刺越会主导整体表现（示意计算）：

```
1 − 0.99^100 = 63.4%
1 − (1 − 10⁻⁴)^2000 = 18.1%
```

![单机罕见的慢，扇出之后变成常态](assets/04-troubleshooting/fig-07.svg)

常见误区是以为它只出现在“已经很慢”的系统。上面的算式里，单机 p50、p99 都可以很漂亮，变的只是扇出宽度。再按示意数字算：一个请求并行查 50 个后端，每个后端有 1% 的请求超 100 毫秒，用户请求至少碰上一次慢的比例是 $`1 - 0.99^{50} \approx 39.5\%`$。单后端 p99 是 100 毫秒，用户看到的 p60 左右就已超过 100 毫秒。看扇出服务，必须按扇出宽度把单机分位数换算到用户请求的分位数。

### 7.2 分布的另一端：99 分位里的 99 分位

Google 一项大扇出真实服务（根服务器经中间层扇出到大量叶子服务器）的实测体现了这种隐藏性：所有叶子请求完成的 99 分位延迟为 140 毫秒，95% 的叶子请求完成的 99 分位延迟仅 70 毫秒，等待最慢那 5% 的叶子占了整个 99 分位延迟的一半时间 [[5]](https://www.barroso.org/publications/TheTailAtScale.pdf)。

这说明两件事：第一，不能用单机 p99 推断分布式服务的用户体验；第二，尾部有多层结构，p99、p99.9、p99.99 每一层都可能藏着新的高延迟。

排障时不能看到 p50 和 p99 正常就下结论，p99.9 或 p99.99 可能已经超出用户容忍线。论文引用的交互研究给出参照：100 毫秒内响应的系统，用户感觉更流畅自然 [[5]](https://www.barroso.org/publications/TheTailAtScale.pdf)，可作为交互服务的起点，具体阈值由本服务 SLO 定。如果中位数不错但 p99 为 100 毫秒而 p99.9 跳到 1 秒，这种长尾卡顿就是优化重点。

### 7.3 尾延迟的机制：竞争、后台任务和硬件固有的抖动

尾延迟来自具体机制，并非纯随机现象：

- **共享资源竞争**：多个请求竞争 CPU 核心、CPU 缓存、内存带宽和网络带宽，竞争程度不同让同一操作的完成时间相差悬殊 [[5]](https://www.barroso.org/publications/TheTailAtScale.pdf)。在成千上万台机器的集群里，同一秒钟总有某台机器上的请求在等待让出核心或缓存，竞争是常态。
- **后台守护进程**：定期的垃圾清理、日志轮转、监控采集平均只消耗极少资源，但一旦被调度执行，就会在数毫秒内占用 CPU、阻塞交互请求 [[5]](https://www.barroso.org/publications/TheTailAtScale.pdf)。按示意数字算：每 10 秒一次 100 毫秒暂停只占 1% 的时间，CPU 使用率曲线上几乎看不出来，却让落在这 100 毫秒内的每个交互请求最多多等 100 毫秒，排障时常表现为固定周期的卡顿。
- **硬件固有的毫秒级故障**：SSD 定期对大量数据块做垃圾回收，即使写入量不大，也可能让读延迟升高 100 倍 [[5]](https://www.barroso.org/publications/TheTailAtScale.pdf)。这类底层抖动会从存储层一路传到应用层，应用程序无法直接干预。

三类原因往往同时存在，机器越多，任一时刻某处正在经历其中一种的概率越高。规模足够大以后，应把尾延迟当作系统固有属性来设计，排障时先问清属于哪一类来源，再决定消除还是容忍。

### 7.4 治理尾延迟的三个方向

对应上述来源，治理有三个具体方向：

- **区分服务等级，优先调度交互请求**：用户在交互中等待的请求比离线后台任务更敏感，可让交互请求在队列中插队，或在资源竞争时分到更多 CPU 时间 [[5]](https://www.barroso.org/publications/TheTailAtScale.pdf)。落地位置可以是应用内队列、调度器 CPU 份额或网络优先级。
- **把长计算任务拆成短片段**：Google 搜索以此防止少数计算密集型查询挤占大量并发轻查询的时间 [[5]](https://www.barroso.org/publications/TheTailAtScale.pdf)。把 100 毫秒操作拆成 10 个 10 毫秒片段，让快请求有机会插空执行；代价是略增代码复杂度与上下文切换开销，收益是整体 p99 明显改善。
- **同步后台活动**：与其让各机随机执行垃圾回收导致大扇出下几乎所有请求都被拖慢，不如在集群层面同步触发，把影响收束在同一个短窗口内 [[5]](https://www.barroso.org/publications/TheTailAtScale.pdf)。排障时若看到一组机器卡顿在时间上对齐，先查是否是有意同步的后台任务，再查共享依赖。

不要试图完全消除共享环境里的尾延迟。论文指出的方向是在承认尾延迟存在的前提下做容错（例如对冲请求），既提高利用率又不拉长尾巴，省掉为压尾巴而过度配置的机器 [[5]](https://www.barroso.org/publications/TheTailAtScale.pdf)。对冲请求的代价与预算见 [SRE-02](./02-slo-math.md) 第 5 章。

### 7.5 聚合百分位数要用直方图，不能平均

跨多实例看服务 p99 时，把各实例 p99 相加再除以实例数是错的，因为百分位数不满足线性叠加。

只有当所有实例的延迟分布与流量完全一致时，算术平均才碰巧成立。一旦存在差异就会算错。示意：实例 A 每秒 900 个请求，p99 为 20 毫秒；实例 B 每秒 100 个请求，其中 20 个落在 1,000 毫秒。两个 p99 的算术平均是 510 毫秒；合并 1,000 个请求后，最慢的 1% 是 10 个，全部来自 B 的那 20 个，真实合并 p99 是 1,000 毫秒。合并后的 p99 落在各实例最小值与最大值之间，具体位置取决于各实例流量和分布形状，算术平均无法反映。

正确做法是用直方图：各实例上报按桶计数的延迟直方图，汇聚层把所有实例的桶计数相加，再从合并后的直方图算 p99 [[10]](https://prometheus.io/docs/practices/histograms/)。直方图的加法性质是保留的 [[10]](https://prometheus.io/docs/practices/histograms/)。Prometheus 暴露 `_bucket` 序列支持跨实例求和；Summary 在客户端先算出分位数再上报，到汇聚层便无法再合并 [[10]](https://prometheus.io/docs/practices/histograms/)。排障看 p99 前先确认数据源是直方图，只有 Summary 时仅用于单实例观察。

读现状因此守两条规矩：分位数按用户请求扇出换算，跨实例合并只用直方图。

## 第 8 章 · 量延迟的工具自己也会骗人

排障时常用压测工具复现和测量延迟，但很多压测工具存在名为“协调遗漏”的测量偏差，会让延迟数字偏低，常造成“压测正常、生产卡顿”的假象。

### 8.1 协调遗漏：完整链路压测工具会忽略高延迟样本

wrk、ab 等完整链路压测工具按固定并发度（如 10 个连接）发请求，收到响应后再发下一个，系统中始终保持 10 个在途请求。

一旦服务暂时变慢（如发生 GC 或后台任务启动），完整链路工具在等待响应期间停止发送新请求，本应到达的请求的高延迟样本根本未被记录 [[6]](https://raw.githubusercontent.com/giltene/wrk2/master/README.md)，这称为“协调遗漏”（Coordinated Omission）。

以 10 连接、正常响应 10 毫秒为例：服务突然卡住 1 秒，10 个在途请求各记一条约 1 秒的样本，之后工具才继续发。按正常节奏，这 1 秒内每个连接本应发出约 100 个请求（共约 1,000 个），真实等待从近 1 秒递减至近 0，完整链路工具全没记。正常请求越多，那 10 条样本占比越小，p99 照样报 10 毫秒。

### 8.2 wrk2 的改进：从应该发出的时刻计算延迟

Gil Tene 的 wrk2 改用恒定吞吐率模式：当响应变慢导致后续请求推迟发送时，仍从每个请求按恒定速率本应发出的时刻（而非实际发送时刻）起算延迟 [[6]](https://raw.githubusercontent.com/giltene/wrk2/master/README.md)。

例如设定每秒 100 请求，第 1、2、3 个请求预定在 0、10、20 毫秒发出。若服务从第 0 毫秒起卡住，第 2 个请求到 1,000 毫秒才拿到响应，wrk2 从 10 毫秒起计时，记为 1,000 − 10 = 990 毫秒。压测结果因此保留了被完整链路工具漏掉的高延迟样本，在系统存在波动时更贴近真实体验。

### 8.3 【示意】一个具体对比

设压测 100 秒，每 10 毫秒发 1 个请求（应发 10,000 个），服务在第 50 秒卡住 1 秒。

- **完整链路工具**：第 50 秒起等待响应，1 秒卡顿内未发新请求，共采 9,901 个样本，漏掉其余 99 个应发请求。其中 9,900 个是 10 毫秒，仅 1 个是 1,000 毫秒。后 0.1%（10 个样本）绝大多数为 10 毫秒，p99.9 仍报 10 毫秒，超过 100 毫秒的样本仅占 0.01%（1 / 9,901），完全掩盖了卡顿。
- **wrk2 校正**：坚持按预定发送时刻计算积压的 100 个请求。以卡顿开始为 0 毫秒、1,000 毫秒结束且积压请求随即返回计：0 毫秒应发的记 1,000 毫秒，第 500 毫秒应发的记 500 毫秒，第 990 毫秒应发的记 10 毫秒。10,000 个样本中，9,900 个为 10 ms，100 个从 1,000 ms 每隔 10 ms 递减至 10 ms，其中 90 个超过 100 ms。p99 为 10 毫秒，p99.5 = 510 毫秒，p99.9 = 910 毫秒，超 100 毫秒占比 0.90%，问题一目了然。

按上述示意模型算出的数字对比：

```
闭环工具：9901 样本，p99 10 ms，>100ms 占 0.01%
wrk2 校正：10000 样本，p99 10 ms，p99.5 510 ms，p99.9 910 ms，>100ms 占 0.90%
```

同一次卡顿，完整链路工具的 p99.9 报 10 毫秒，wrk2 报 910 毫秒，结论相反。按固定速率到达的用户中，有 0.90% 遭遇了 100 毫秒以上等待。

![同一次 1 秒卡顿，完整链路压测看不见](assets/04-troubleshooting/fig-08.svg)

### 8.4 推论：压测数据要先确认工具的模型，线上数据也要防重试偏差

拿压测数据对照线上得出“压测只有 20 毫秒，所以不是容量问题”，在压测工具为完整链路模式时结论是错的。

线上服务端监控从收到请求起计时，同样漏掉了请求在客户端、负载均衡或连接池里排队的时间。服务卡住、上游连接占满后，新请求在门外排队，服务端直方图只算进门后的耗时，结果偏乐观；客户端或网关一侧的计时更接近用户。重试是另一重偏差：用户请求超时后重试成功，服务端记为两次独立处理时间，用户感受的却是超时加上第二次耗时。

压测 20 毫秒而线上 100 毫秒，差距可能来自环境配置不同、完整链路工具漏掉卡顿期样本、线上排队与重试三处。后两处最易被忽略，需用 wrk2 重测或在链路追踪里核查重试次数。排障先确认三件事：

| 要确认的 | 怎么查 | 不满足时 |
|---|---|---|
| 压测工具按什么模型发请求 | 看文档或源码，是固定并发还是固定速率 | 换成固定速率并按应发时刻计时的工具，如 wrk2 |
| 线上延迟在哪一侧计时 | 对照服务端直方图与网关或客户端的直方图 | 两侧差距大时，以靠近用户的一侧为准 |
| 线上有没有重试 | 查客户端重试配置和链路里的重试次数 | 把用户请求的端到端时间单独记一个指标 |

两种测量只是各自少算了一段。读延迟数字前，先写清它从哪一刻开始计时。

## 第 9 章 · 指标指出哪里慢，剖析才说明为什么慢

确认服务确实变慢、跑完 60 秒十条命令、USE 与 RED 也标出了异常方向，但仍不知具体哪段代码、哪个查询或哪层内核在耗时时，就该上剖析工具了。

### 9.1 火焰图：栈采样的可视化

火焰图由 Brendan Gregg 提出，把分层调用栈以嵌套矩形展现 [[11]](https://www.brendangregg.com/flamegraphs.html)。消耗 CPU 最多的函数链显示为最宽的矩形；横向代表不同调用路径，纵向是调用深度，自下而上阅读完整调用链，最宽处就是优化目标。

本质上它是栈采样的可视化：每隔数毫秒采集各线程调用栈，统计高频出现的栈帧。采样开销随频率和栈深变化，优点是无需改代码；缺点是低频事件可能漏采，对 CPU 热点优化影响小，但查偶发卡顿须改用持续剖析或链路追踪。

### 9.2 离 CPU 分析：看线程在哪里被阻塞

on-CPU 火焰图只展示线程在 CPU 上执行的时间。若系统变慢是因为线程在等 I/O、等锁、等网络或等内存分配，线程不在 CPU 上，on-CPU 图看不出问题。

Off-CPU 分析统计线程离开 CPU 的时长与当时的调用栈 [[12]](https://www.brendangregg.com/offcpuanalysis.html)，补齐 on-CPU 的盲区。例如服务 CPU 利用率仅 30% 却响应很慢，off-CPU 分析能直接标出等网络或等数据库各自占用了多少时间。

### 9.3 工具选择：perf、BCC、bpftrace

排障时有几种常用剖析工具，各有侧重与代价：

- **perf_events**：Linux 内置工具，支持硬件事件（CPU 周期、缓存未命中、分支预测失败）与软件事件（上下文切换、缺页中断、CPU 迁移）采样，也可通过内核跟踪点和动态探针追踪系统调用与函数调用 [[13]](https://www.brendangregg.com/perf.html)。它是 on-CPU 火焰图的基础，轻量、系统自带、无需额外安装，缺点是界面较原始，需要串联多条命令生成可读输出。
- **BCC（BPF 编译集合）**：基于 eBPF 的内核追踪工具包 [[14]](https://raw.githubusercontent.com/iovisor/bcc/master/README.md)，允许在内核中安全运行追踪程序，细粒度记录函数调用、磁盘 I/O 与网络连接建立。优点是同时覆盖内核和应用层事件、功能强；缺点是需要额外安装，编写追踪脚本需要一定编程基础。
- **bpftrace**：基于 eBPF 的通用追踪语言与工具 [[15]](https://raw.githubusercontent.com/bpftrace/bpftrace/master/README.md)。相比 BCC，bpftrace 更适合写单行临时诊断脚本，上手快，但同样需要安装与熟悉语法。

三种工具呈递进关系：perf 是通用基础，BCC 和 bpftrace 是细粒度增强。

### 9.4 选择剖析工具的决策树

面对一台响应变慢的机器，可以按 CPU 状态与故障频次选工具：

- **CPU 利用率接近 100%（问题在 on-CPU）**：用 perf 录 30 秒栈采样生成 on-CPU 火焰图，最宽的栈帧即为最热代码路径。定位到消耗 CPU 的函数链后，再决定做代码优化还是水平扩缩。
- **CPU 利用率不高但系统仍然慢（问题在 off-CPU）**：用 BCC 或 bpftrace 追踪线程离开 CPU 的时机与原因，如等网络、等磁盘、等锁或等内存分配。这类瓶颈通常要改调用结构或依赖性能：等网络考虑加缓存或批处理，等磁盘考虑改查询逻辑或换 SSD。
- **问题只在特定时段出现（非持续性）**：用低频持续剖析保留历史性能数据，问题发生时直接回查历史栈，避免事发后错过采样窗口。
- **问题深入内核层（内存分配、文件系统、网络协议栈）**：用 perf 或 bpftrace 追踪对应内核函数，对照内核文档定位路径。

一个示意的命令片段（参数按环境调整）：

```bash
perf record -F 99 -a -g -- sleep 30
perf script | stackcollapse-perf.pl | flamegraph.pl > flame.svg
```

这条命令以 99 Hz 采样所有进程的调用栈 30 秒，再经折叠脚本生成火焰图。在生产环境要注意采样开销，可把频率降到 10 Hz 或只采样单个目标进程。

![先问 CPU 忙不忙，再选剖析工具](assets/04-troubleshooting/fig-09.svg)

### 9.5 fail-slow 硬件是另一类问题

一类特殊的排障场景是硬件表面正常但性能严重退化（fail-slow 故障）。硬件没有完全宕机，只是吞吐或延迟大幅恶化，极难诊断 [[16]](https://www.usenix.org/system/files/conference/fast18/fast18-gunawi.pdf)。

USENIX FAST 2018 论文分析了 12 个机构大规模集群中的 101 起 fail-slow 事件，例子包括网卡性能退化、CPU 意外降频至一半速度。共同特点是系统仍在运行、心跳照常，某项操作却异常缓慢；诊断这类故障可能耗时数小时到数个月 [[16]](https://www.usenix.org/system/files/conference/fast18/fast18-gunawi.pdf)。

难查的原因主要有四点：第一，问题不显眼，系统没有崩溃、日志没有报错，粗粒度健康检查看不出异常；第二，表现往往是间歇性的，某次操作快、某次慢，复现困难；第三，应用代码没有改动，缺陷藏在底层驱动或硬件中，需要全栈对比才能浮出水面；第四，容易引发级联效应，一块慢盘可把上层缓存拖满，进而诱发其他资源告警。

当软件侧各种工具都查过，CPU 不忙、内存充足、常规 I/O 也看不出明显异常但服务就是慢时，应按三步核查硬件 fail-slow：

1. 将这台机器离线摘流，把流量切给其他机器，观察业务是否立刻恢复；这是最直接的判定手段。
2. 若摘流后恢复，再逐个隔离硬件部件：先查网络（更换上游交换机端口），再查磁盘，最后排查主板部件。
3. 核查硬件厂商的已知缺陷和固件更新，把固件版本与驱动版本记进事故记录，方便与同批次机器横向对照。

这类故障提醒我们，排障视野不能局限于软件层。到这里，现状的读数具备了三层校验：分布看尾部、工具核模型、慢的原因落到剖析与硬件。

## 第 10 章 · 容器里的"慢"，先查节流和 OOM

在容器里排障，难点在于 `vmstat`、`uptime` 看到的是宿主机全景，容器的问题却藏在自身的资源限制和驱逐机制里。USE 方法在裸机上指向物理瓶颈；到了容器，中间多了一层调度约束，同样症状可能源于不同原因。request、limit 和节流要先分清。

### 10.1 Request 用于调度，Limit 是硬上限

Kubernetes 中 request 与 limit 用途不同[[17]](https://kubernetes.io/docs/concepts/configuration/manage-resources-containers/)：request 告诉调度器容器需要多少资源以挑选节点，limit 是可用资源的硬上限。节点有余量时，容器用量可超 request，但不能越过 limit[[17]](https://kubernetes.io/docs/concepts/configuration/manage-resources-containers/)。

只写 limit 不写 request 且无准入默认值时，Kubernetes 会把 limit 复制成 request[[17]](https://kubernetes.io/docs/concepts/configuration/manage-resources-containers/)，调度时按 limit 占位；只写 request 不写 limit 时，容器无自身上限，节点吃紧时靠节点级驱逐处理（见 10.3）。

调度器保证节点上已调度容器的 request 总和不超过节点容量，但 limit 总和允许超卖[[17]](https://kubernetes.io/docs/concepts/configuration/manage-resources-containers/)。多容器争 CPU 时，按 request 比例分配时间片[[17]](https://kubernetes.io/docs/concepts/configuration/manage-resources-containers/)。request 管争抢份额，limit 管不争抢也越不过的线，各自对应一类“慢”：

| 配置 | 调度时 | 争抢时 | 用到头时 |
|---|---|---|---|
| request | 按它挑节点 | 按比例分 CPU | 无约束 |
| CPU limit | 不参与 | 不参与 | 被节流，等下一个 period |
| 内存 limit | 不参与 | 不参与 | 被 OOM kill |

### 10.2 CPU limit 靠节流执行：配额用完就停到下一个 period

CPU limit 是硬上限[[17]](https://kubernetes.io/docs/concepts/configuration/manage-resources-containers/)，由内核 CFS 带宽控制执行。每个 period（默认 100 毫秒）内，一个组最多获得 quota 微秒 CPU 时间，用完即被节流，直到下个 period 补发配额才能继续运行[[18]](https://docs.kernel.org/scheduler/sched-bwc.html)。

节流把 CPU 用量压在上限内，代价是单请求墙钟时间拉长。两个示意算例，limit 0.5 核（每 100 毫秒 50 毫秒配额）：

- **4 个线程同时忙**：并行跑满配额只需 50 ÷ 4 = 12.5 毫秒墙钟时间，随后整组停 100 − 12.5 = 87.5 毫秒等下个 period。
- **单线程请求要 60 毫秒 CPU**：0–50 毫秒用完配额，50–100 毫秒被节流，100–110 毫秒用新配额跑完剩下 10 毫秒，墙钟时间 110 毫秒，其中 50 毫秒在等配额。

![limit 0.5 核：4 个线程 12.5 ms 用完配额，再等 87.5 ms](assets/04-troubleshooting/fig-10.svg)

此时看宿主机 CPU 使用率最容易误判：容器每 100 毫秒用满 50 毫秒（limit 的 100%），在 32 核宿主机上仅占 0.5 ÷ 32 ≈ 1.6%。主机曲线平平，容器里的请求却在排队等配额。

### 10.3 内存 limit 由 OOM kill 执行，页缓存可能触发驱逐

内存超限与 CPU 不同：超过 limit，内核用 OOM kill 直接终止容器，没有优雅退出机会[[17]](https://kubernetes.io/docs/concepts/configuration/manage-resources-containers/)。`kubectl describe pod` 见 `Reason: OOMKilled`，说明容器内存用量越过了自身 limit[[17]](https://kubernetes.io/docs/concepts/configuration/manage-resources-containers/)。

另一条路是节点级驱逐。kubelet 将可用内存低映射为 MemoryPressure、磁盘不足映射为 DiskPressure[[19]](https://kubernetes.io/docs/concepts/scheduling-eviction/node-pressure-eviction/)。一个易忽略的情况是：若大量内核块缓存停在活跃 LRU 链表上，kubelet 可能将其判为高内存占用，给节点打上 MemoryPressure 污点并驱逐 Pod[[19]](https://kubernetes.io/docs/concepts/scheduling-eviction/node-pressure-eviction/)，哪怕没有单个容器超 limit。排障要分清：OOMKilled 是容器超限，Evicted 加 MemoryPressure 是节点整体紧张。

### 10.4 CrashLoopBackOff 的退避会把问题拖长

容器首次崩溃时 kubelet 立即重启；反复崩溃后进入指数退避，延迟从 10 秒开始逐次翻倍，默认上限 5 分钟（300 秒）[[20]](https://kubernetes.io/docs/concepts/workloads/pods/pod-lifecycle/)，防止每秒拉起几十次全部立即失败。

退避会改变表象。按容器拉起即崩溃算累计等待（示意）：

| 第几次重启 | 本次等待 | 累计等待 |
|---|---|---|
| 1 | 0 s（立即） | 0 s |
| 2 | 10 s | 10 s |
| 3 | 20 s | 30 s |
| 4 | 40 s | 70 s |
| 5 | 80 s | 150 s |
| 6 | 160 s | 310 s |
| 7 | 300 s（上限） | 610 s |

5 分钟内最多见 5 次重启，10 分钟内最多 6 次。`restartCount` 涨得慢，看似“启动慢”或“偶尔重启”，实则每次都在失败。

### 10.5 三条检查命令

查 CPU 节流：

```bash
cat /sys/fs/cgroup/cpu.stat
```

关注 `nr_periods`（经过的 period 数）、`nr_throttled`（被节流的 period 数）和被节流总时长[[18]](https://docs.kernel.org/scheduler/sched-bwc.html)。cgroup v2 中时长字段叫 `throttled_usec`（微秒），内核文档描述的 v1 接口叫 `throttled_time`（纳秒）。`nr_throttled` 每个 period 最多加 1（100 ms 周期下每秒最多加 10），因此看比例：隔 10 秒读两次，用 `nr_throttled` 增量除以 `nr_periods` 增量。示意：100 个 period 中 60 个被节流，即 60% 时间片撞上限。改法是调高 CPU limit，或减少同时忙的线程数，避免 period 开头过快花光配额。

查内存与驱逐：

```bash
kubectl describe pod <pod-name>
```

`Last State` 中的 `Reason: OOMKilled` 说明容器超自身 limit，应先排内存泄漏、确认正常增长再调 limit；Events 中的 Evicted 与节点 MemoryPressure 说明节点整体紧张，查同节点其他 Pod 用量与页缓存。

查重启：

```bash
kubectl get pod <pod-name> -o jsonpath='{.status.containerStatuses[0].restartCount}'
kubectl get pod <pod-name> -o jsonpath='{.status.containerStatuses[0].lastState.terminated.reason}'
```

第二条给出上次退出原因：OOMKilled 回内存线，Error 用 `kubectl logs --previous` 查崩溃前日志。

### 10.6 容器内跑 60 秒命令要换一种读法

在容器内或用 `kubectl exec` 跑 `vmstat`、`uptime`，看到的通常是宿主机数据：`vmstat` 的 r 和 load average 都包含宿主机全部进程。“主机 CPU 只有 30%，容器不可能被 CPU 卡住”是常见误判，容器 limit 与主机空闲无关。顺序上先查容器自身限制（`cpu.stat`、OOM、重启），再看宿主机资源，最后查应用代码；若容器无节流无驱逐而主机吃紧，先核对是不是同机其他容器造成。

读容器现状还要加一层口径：同一个 CPU 数字，说清分母是 limit 还是整台宿主机。

---

## 第 11 章 · 灰色故障：探测要走用户走的路

灰色故障（gray failure）中，组件看似仍在工作，心跳正常、进程在跑、资源平稳，业务请求处理却已严重受损[[21]](https://www.microsoft.com/en-us/research/wp-content/uploads/2017/06/paper-1.pdf)。[SRE-03](./03-failure-domains.md) 讲了它的故障模型，本章讲怎么查。

### 11.1 定义：应用看到了故障，观察者没看到

论文将灰色故障的核心特征称为观察差异（differential observability）：不同实体看到的状态不同[[21]](https://www.microsoft.com/en-us/research/wp-content/uploads/2017/06/paper-1.pdf)。应用已经观察到故障，系统的故障检测器（观察者）却没看到，导致负责修复的告警和自愈不会触发[[21]](https://www.microsoft.com/en-us/research/wp-content/uploads/2017/06/paper-1.pdf)。

| 应用看到 | 观察者看到 | 状态 |
|---|---|---|
| 正常 | 正常 | 健康 |
| 故障 | 故障 | 普通故障，检测与自愈会启动 |
| 故障 | 正常 | 灰色故障：用户受影响，自愈不启动 |
| 正常 | 故障 | 观察者误判：可能触发不必要的切换 |

### 11.2 论文里的三个例子

- **请求处理卡住，心跳正常**：请求处理模块卡住而心跳模块未受影响，依赖心跳的检测模块判为健康，客户端却已失效[[21]](https://www.microsoft.com/en-us/research/wp-content/uploads/2017/06/paper-1.pdf)。示意：连接池耗尽，业务线程全在等连接，独立线程的心跳仍返回 OK。
- **容量受限，上报有 bug**：数据服务器遭遇严重容量约束，资源上报 bug 让存储管理器毫无察觉[[21]](https://www.microsoft.com/en-us/research/wp-content/uploads/2017/06/paper-1.pdf)，继续往该机器调度，问题越积越重。
- **核心交换机随机丢包**：邻近观察者未判其宕机，不会改走其他路由[[21]](https://www.microsoft.com/en-us/research/wp-content/uploads/2017/06/paper-1.pdf)，应用侧则承受持续 TCP 重传与延迟拉长。

三个例子的共性在于：观察者检查的东西与用户依赖的东西走的是两条路径。

### 11.3 为什么难查：四个来源

| 来源 | 论文的说法 | 排障时的表现 |
|---|---|---|
| 检测粒度太粗 | 故障检测没有覆盖某些重要路径[[21]](https://www.microsoft.com/en-us/research/wp-content/uploads/2017/06/paper-1.pdf) | 健康检查全绿，某个接口全红 |
| 容错机制掩盖 | 靠近应用的容错机制试图掩盖故障，让观察差异暴露得太晚[[21]](https://www.microsoft.com/en-us/research/wp-content/uploads/2017/06/paper-1.pdf) | 重试让硬故障看起来像间歇性的慢 |
| 只能分布式检测 | 每个组件只有部分视图，许多案例只能以分布式方式检测[[21]](https://www.microsoft.com/en-us/research/wp-content/uploads/2017/06/paper-1.pdf) | 某些客户端超时，单点看不出规律 |
| 随时间演化 | 先是被压制的小故障，逐步演变为严重问题[[21]](https://www.microsoft.com/en-us/research/wp-content/uploads/2017/06/paper-1.pdf) | 事后翻数据，发现几天前就有苗头 |

论文指出，只掩盖不检测的隐患在于坏件得不到替换，累积数量最终超过系统容忍上限[[21]](https://www.microsoft.com/en-us/research/wp-content/uploads/2017/06/paper-1.pdf)。重试和熔断在单次请求上是保护，放在一个月的尺度上可能让坏件长期留在集群里。

### 11.4 查法：探针走用户的路，以客户端视角为准

针对网络丢包，论文的办法是由系统发探针测服务器间延迟与可达性，模拟普通应用对网络的观察[[21]](https://www.microsoft.com/en-us/research/wp-content/uploads/2017/06/paper-1.pdf)。推广到服务层，探针要从客户端位置发完整业务请求、走真实路径；本地 ping 或仅建连都不够。

排障时以客户端观察到的 RED 为准，组件自报状态只用于定位。客户端看到某依赖错误率升高、延迟变长，即使该依赖 CPU、内存、磁盘全正常，也先按它有问题处理。监控分两层：黑盒探测沿用户路径决定告警，白盒指标记录内部计数与资源用于定位。

示意告警表达式（指标名与阈值按自身 SLO 调整）：

```promql
histogram_quantile(0.99, sum by (le) (rate(probe_duration_seconds_bucket{target="checkout"}[5m]))) > 0.5
```

探针频率是成本与发现耗时的取舍：间隔越短发现越快、开销越大，但比间隔更要紧的是走对路径。

### 11.5 设计上减少灰色故障的危害

对应 11.3 的来源，设计上有三个方向：

- **检测粒度细一些**：健康检查覆盖关键代码路径，如真实读库、走通核心接口。
- **给掩盖设上限**：重试超次仍失败就上报故障并降级，避免无限重试掩盖坏件。
- **多个视角交叉**：客户端视角、调用链和底层资源三类信号交叉印证，任一异常都有人看到。

现状数据应从用户一侧采，组件自报数据仅作旁证。

---

## 第 12 章 · 反模式与边界

### 12.1 排障中的常见反模式

| 现象 | 为什么错 | 改法 |
|---|---|---|
| 没止损就开始翻日志找根因 | 找原因的时候，影响还在扩大 | 先回滚、切流或降级，再分析；一人止损、一人诊断 |
| 只看平均延迟 | 平均数藏住尾巴；第 7 章的算例里，单机万分之一的请求慢，2,000 台扇出后约 18.1% 的用户请求变慢 | 看 p50、p99、p99.9，扇出服务按扇出宽度换算 |
| 跨实例平均 p99 | 实例之间流量和分布不同时，平均值和合并后的 p99 可以差出一倍；第 7 章的示意是 510 毫秒对 1,000 毫秒 | 合并直方图再算分位数，确认数据源是直方图不是 Summary |
| 压测结果直接对比线上 | 完整链路工具有协调遗漏，压测也没有线上的排队和重试 | 用固定速率、按应发时刻计时的工具，对比完整分布 |
| 只看主机 CPU，不看容器节流 | 主机利用率低，容器却在等配额 | 查 cpu.stat 里 nr_throttled 与 nr_periods 的比例 |
| 以心跳判断健康 | 心跳不走业务路径，灰色故障就藏在这里 | 以客户端 RED 和黑盒探测为准，心跳只判断进程是否存活 |
| 事后写一个根因 | 复杂系统的事故需要多个缺陷同时存在[[7]](https://how.complexsystems.fail/) | 列出每个缺陷各自的修复点和验证方法 |
| 用"不可预见"结案 | 这样就不再追问检测和容错哪里失灵 | 复盘时问"用什么办法能更早发现""哪个容错机制掩盖了它" |

### 12.2 方法给方向，不给答案

USE 和 RED 告诉你先看哪里，不自动给出原因。同样是 CPU 利用率 90%，可能是计算瓶颈，也可能是锁竞争或缓存未命中；磁盘 await 高可能是硬件退化，也可能是访问模式变化。方法的价值在于系统排除无关项，把未知缩到少数候选，再用 on-CPU 火焰图、off-CPU 分析或 `strace` 深挖。

方法也有不适用的时候：第一，信号本身缺失（缺直方图或客户端数据）时先补信号（见 [SRE-05](./05-observability.md)）；第二，故障在组件之间（灰色故障或级联故障），单机 USE 会全显正常，须切回第 11 章的客户端视角与调用链；第三，紧急止损时不需等方法走完，先执行第 1 章的止损动作。

### 12.3 多个缺陷同时存在才触发事故

Richard Cook 在《How Complex Systems Fail》指出，事后把事故归于单一“根因”是根本性错误[[7]](https://how.complexsystems.fail/)：事故需要多个缺陷同时存在，寻找单一根因更多反映把责任落到某人或某事件上的社会需要。示意：一次“DNS 解析超时”中，DNS 服务器正常，中间网络设备在丢包，客户端超时又设得比默认短，三者碰到一起才导致用户解析失败，去掉任一环都不会发生。

复盘（见 SRE-08）应把事故拆成多个修复点：哪个监控不够灵敏，哪个容错掩盖了问题，哪个变更引入了风险，每项写明改法与验证方式。排障的最终产出是一张修复清单，每项对应一处偏离、改动位置与验证标准；下一篇讲这些信号本身该如何设计。

---

## 第 13 章 · Runbook：一次线上排障的检查清单

按四个阶段走，每一项都要留下可以复核的记录：时间点、命令输出、表格或截图。某个阶段走完仍没有方向，就转向剖析工具或找熟悉该系统的人，不要继续在监控里漫无目的地翻。

**· 止损**

- [ ] 确认影响范围：受影响请求的比例、地域、客户端类型，记下发现时间。错误预算消耗达到事故标准时，按 SRE-07 启动事故响应。判定：事故记录写明发现时间、受影响比例与是否升级。
- [ ] 需要止损时，先回滚、切流或降级（第 1 章的止损动作表），记下动作开始和结束的时间，精确到分钟。判定：时间线里有止损命令及起止分钟数。
- [ ] 止损后确认效果：错误率和延迟回到 SLO 范围内，并观察副作用。判定：SLI 曲线回到阈值内且持续观察至少 10 分钟无次生告警。
- [ ] 多人参与时分工：一人止损和观察，一人诊断；两人共用一份假设记录表。判定：事故频道明确写出两人角色与共享文档链接。

**· 假设**

- [ ] 列出故障开始前的变更：代码发布、配置、基础设施、依赖方的变更，以及负载变化。时间窗口先取故障前 2 小时，没有线索再放宽到 24 小时。判定：文档按时间顺序列出窗口内全部变更记录与流量曲线。
- [ ] 建假设记录表（时间 / 假设 / 检验方法 / 结果 / 排除或保留），每条假设写成可检验的句子，例如"DNS 解析超时导致建连失败"，不写"DNS 坏了"。判定：表里每条假设都带具体检验指标或命令。
- [ ] 已排除的方向也记进表里，交接的人知道哪些路走过了。判定：排除项均附证据截图或输出摘要，换班无需重查。

**· 检验**

- [ ] 用 RED 确认服务层现象：故障时刻的错误率、延迟变化（例如 p99 从 50 毫秒到 500 毫秒），并和用户报告对得上。判定：记下故障前后请求率、错误率、延迟三项对比数。
- [ ] 用 USE 查资源：先看错误和饱和度，再看利用率；CPU（r 与核数、mpstat 的单核热点）、磁盘（await、avgqu-sz、%util）、网络（TCP 重传）。判定：CPU、内存、磁盘、网络四类资源的错误与饱和度均已核查记录。
- [ ] 登上机器跑 60 秒十条命令，依次执行 `uptime`、`dmesg | tail`、`vmstat 1`、`mpstat -P ALL 1`、`pidstat 1`、`iostat -xz 1`、`free -m`、`sar -n DEV 1`、`sar -n TCP,ETCP 1`、`top`，保存带时间戳的输出。判定：十条命令原始输出已带时间戳归档到排障记录。
- [ ] 在容器里时，加查 cpu.stat 的节流比例、`kubectl describe pod` 里的 OOMKilled 与驱逐事件、restartCount 和上次退出原因。判定：记录节流比例数值、退出码与 Pod 事件摘要。
- [ ] 怀疑灰色故障时，从客户端位置发一次完整的业务请求，与组件自报的健康状态对照。判定：拿到端到端探测结果并与服务端健康检查状态比对。

**· 定位与交接**

- [ ] 单机指标解释不了时上剖析：CPU 忙用 on-CPU 火焰图（如 `perf record -F 99 -a -g -- sleep 30`），CPU 不忙但慢用 off-CPU 分析。判定：产出火焰图或阻塞栈文件并标出占比最高的函数栈。
- [ ] 看延迟分布：写出 p99、p99.9 和数据来源；跨实例时确认是合并直方图算的。判定：查询语句使用直方图桶聚合而非实例分位数求平均。
- [ ] 用压测复现时，确认工具按固定速率发送、按应发时刻计时。判定：压测报告标明固定吞吐参数且排除协调遗漏。
- [ ] 列出修复点，每项写"改哪里、预期什么变化、怎么验证"；只有一项时，回头检查有没有漏掉同时存在的其他缺陷。判定：每个修复点都有对应工单与验证指标。
- [ ] 仍没有方向时，写清"已试过 X 和 Y，还排除不了 Z"，交给事故指挥流程（SRE-07）或该系统的负责人。判定：交接记录列出已排除假设、证据链接与待查方向。

---

## 延伸阅读

- 📎 [SRE-02｜地基｜可靠性从写下目标开始：SLI、SLO 与错误预算的算术](./02-slo-math.md)：止损的决策门槛（SLO 和错误预算）。
- 📎 [SRE-03｜地基｜可用性的乘法、冗余的加法：故障域、相关故障与爆炸半径](./03-failure-domains.md)：灰色故障和相关故障的原理。
- 📎 [SRE-05｜地基｜可观测性：指标、日志、链路、事件各回答什么问题](./05-observability.md)：排障用的信号怎么设计、采样和聚合。
- 📎 [SRE-07｜地基｜事故管理：指挥体系、沟通与先止损](./07-incident-management.md)。
- 📎 [SRE-08｜地基｜复盘与组织学习：无责复盘、行动项完整链路、怎么读公开事故](./08-postmortem.md)。

## 已知局限与修订记录

1. **阈值是经验值，不是标准**：第 4、6 章的判断阈值来自 Brendan Gregg 的经验起点，包括磁盘 %util 超过 60%、avgqu-sz 大于 1、vmstat 的 r 与核数比较。NVMe SSD 能并行处理多个请求，%util 接近 100% 时也未必饱和，用这些阈值前要按自己的硬件校准。
2. **容器细节随 cgroup 版本变化**：第 10 章的 CFS 带宽控制和 cpu.stat 字段按内核文档写；cgroup v1 和 v2 的文件路径和部分字段名不同，节点用哪个版本取决于发行版和配置，照做前先确认。
3. **算例是示意**：第 7 章的扇出概率、第 8 章的协调遗漏和第 10 章的节流时间线都是按公式构造的数，用来说明机制，不代表任何真实系统的测量值。
4. **只覆盖 HTTP 压测**：第 8 章用 wrk2 说明协调遗漏；gRPC 等其他协议的压测工具本篇没有覆盖，原理相同，要先确认工具是否按预定发送时刻计时。
5. **论文数据有年代**：fail-slow 的 101 起事件、灰色故障的定义都来自 2017–2018 年的论文，后来的硬件和平台可能改变各类故障的比例。

修订记录：2026-11-28 初版。

## 参考文献

按正文首次引用顺序编号，资料核对于 2026 年 11 月。

[1] Google. Site Reliability Engineering, Chapter 12 "Effective Troubleshooting". sre.google/books, 2016 [https://sre.google/sre-book/effective-troubleshooting/](https://sre.google/sre-book/effective-troubleshooting/)

[2] Brendan Gregg. "The USE Method". ongoing [https://www.brendangregg.com/usemethod.html](https://www.brendangregg.com/usemethod.html)

[3] Julie Dam (reporting Tom Wilkie's talk). "The RED Method: How to Instrument Your Services". Grafana Blog, 2018 [https://grafana.com/blog/2018/08/02/the-red-method-how-to-instrument-your-services/](https://grafana.com/blog/2018/08/02/the-red-method-how-to-instrument-your-services/)

[4] Brendan Gregg. "Performance Analysis Methodology". ongoing [https://www.brendangregg.com/methodology.html](https://www.brendangregg.com/methodology.html)

[5] Jeffrey Dean & Luiz André Barroso. The Tail at Scale. Communications of the ACM (2013) [https://www.barroso.org/publications/TheTailAtScale.pdf](https://www.barroso.org/publications/TheTailAtScale.pdf)

[6] Gil Tene. wrk2: a HTTP benchmarking tool. GitHub [https://raw.githubusercontent.com/giltene/wrk2/master/README.md](https://raw.githubusercontent.com/giltene/wrk2/master/README.md)

[7] Richard Cook. "How Complex Systems Fail". 2000 [https://how.complexsystems.fail/](https://how.complexsystems.fail/)

[8] Brendan Gregg / Netflix Performance Engineering. Linux Performance Analysis in 60,000 Milliseconds (2015) [https://www.brendangregg.com/Articles/Netflix_Linux_Perf_Analysis_60s.pdf](https://www.brendangregg.com/Articles/Netflix_Linux_Perf_Analysis_60s.pdf)

[9] Google. Site Reliability Engineering, Chapter 6 "Monitoring Distributed Systems". sre.google/books, 2016 [https://sre.google/sre-book/monitoring-distributed-systems/](https://sre.google/sre-book/monitoring-distributed-systems/)

[10] Prometheus. Histograms and Summaries [https://prometheus.io/docs/practices/histograms/](https://prometheus.io/docs/practices/histograms/)

[11] Brendan Gregg. "Flame Graphs". 2011 [https://www.brendangregg.com/flamegraphs.html](https://www.brendangregg.com/flamegraphs.html)

[12] Brendan Gregg. "Off-CPU Analysis". ongoing [https://www.brendangregg.com/offcpuanalysis.html](https://www.brendangregg.com/offcpuanalysis.html)

[13] Brendan Gregg. Linux perf Examples [https://www.brendangregg.com/perf.html](https://www.brendangregg.com/perf.html)

[14] iovisor. BPF Compiler Collection (BCC). GitHub [https://raw.githubusercontent.com/iovisor/bcc/master/README.md](https://raw.githubusercontent.com/iovisor/bcc/master/README.md)

[15] bpftrace. bpftrace: eBPF tracing language. GitHub [https://raw.githubusercontent.com/bpftrace/bpftrace/master/README.md](https://raw.githubusercontent.com/bpftrace/bpftrace/master/README.md)

[16] Haryadi S. Gunawi et al. "Fail-Slow at Scale: Evidence of Hardware Performance Faults in Large Production Systems". USENIX FAST, 2018 [https://www.usenix.org/system/files/conference/fast18/fast18-gunawi.pdf](https://www.usenix.org/system/files/conference/fast18/fast18-gunawi.pdf)

[17] Kubernetes. "Resource Management for Pods and Containers". kubernetes.io, v1.37 [https://kubernetes.io/docs/concepts/configuration/manage-resources-containers/](https://kubernetes.io/docs/concepts/configuration/manage-resources-containers/)

[18] Linux Kernel Documentation. CFS Bandwidth Control [https://docs.kernel.org/scheduler/sched-bwc.html](https://docs.kernel.org/scheduler/sched-bwc.html)

[19] Kubernetes Documentation. Node-pressure Eviction [https://kubernetes.io/docs/concepts/scheduling-eviction/node-pressure-eviction/](https://kubernetes.io/docs/concepts/scheduling-eviction/node-pressure-eviction/)

[20] Kubernetes Documentation. Pod Lifecycle [https://kubernetes.io/docs/concepts/workloads/pods/pod-lifecycle/](https://kubernetes.io/docs/concepts/workloads/pods/pod-lifecycle/)

[21] Huang et al. Gray Failure: The Achilles' Heel of Cloud-Scale Systems. HotOS 2017 [https://www.microsoft.com/en-us/research/wp-content/uploads/2017/06/paper-1.pdf](https://www.microsoft.com/en-us/research/wp-content/uploads/2017/06/paper-1.pdf)

---

上一篇：[SRE-03｜地基｜可用性的乘法、冗余的加法：故障域、相关故障与爆炸半径](./03-failure-domains.md) · [目录](./README.md) · 下一篇：[SRE-05｜地基｜可观测性：指标、日志、链路、事件各回答什么问题](./05-observability.md)
