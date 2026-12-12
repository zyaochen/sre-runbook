# SRE-17｜韧性｜可靠性度量：目标、现状、差距，口径与粒度

> **一句话**：可靠性度量的难处在口径和粒度。按请求算，偏向最活跃的用户；按月汇总，藏得住一个四小时的停机；合并成全局数字，藏得住一个不达标的区域；在服务端量，看不见请求到达服务端之前的失败。差距也要选对指标：事故时长是长尾分布，MTTR 在一千起事故的样本上都分辨不出 10% 的改进；错误预算和按窗口取的最差值才分辨得出。写下每个数的口径、测量位置、窗口和粒度，差距按预算排序、定期评审，闭环才从事后应急转到事前。
>
> 🎯 **这篇文档解决什么问题**：出可靠性报表时常见的情形是：月报上每个服务都是 99.9% 以上，用户却在抱怨；一个区域整周不达标，全局数字照样是绿的；合成探测一直 100%，真实用户的某条路径在报错；各实例的 p99 求了平均，报表上的延迟掩盖了慢实例上用户感受到的尾部延迟；买了一个工具，半年后拿 MTTR 证明它有效，数字下降了，没人知道是工具的作用还是运气。这篇讲 SLI 的规范和实现怎么分开、按请求和按用户的差别、按窗口扫最差值、测量位置和合成探测的盲区、延迟怎样加总、按区域分开记、SLA 和 SLO 的口径、为什么不用 MTTR 量改进，最后把度量本身列成表。
>
> 使用方式：第 1–5 章讲「现状」怎么量：口径、窗口、测量位置；第 6–7 章讲怎么加总、按什么粒度出报表；第 8–10 章讲目标和差距。要给一组服务出第一份可靠性报表，直接翻第 13 章的清单。读前最好知道 SRE-02 的 SLI、SLO 和错误预算算术，SRE-05 的分位数和直方图。文中公开数据核对于 2026 年 11 月。

## 导读 · 先给结论

- **按请求算的可用性，偏向最活跃的用户**。Google 在 NSDI 2020 的论文里指出，按成功请求比例算的可用性偏向最活跃的用户：G Suite 最活跃的用户比最不活跃（但仍活跃）的用户活跃 1000 倍[[1]](https://www.usenix.org/system/files/nsdi20spring_hauer_prepub.pdf)；它还假设故障期间用户行为不变，可用户常常会放弃、不再发请求，测得的影响就比实际小[[1]](https://www.usenix.org/system/files/nsdi20spring_hauer_prepub.pdf)。
- **月度数字藏得住一个四小时的停机**。按月或按季度汇总的可用性，看不到短时间的低可用[[1]](https://www.usenix.org/system/files/nsdi20spring_hauer_prepub.pdf)。同一篇论文用按窗口取最差值的办法，找出了拉低 Hangouts 可用性的一个四小时时段，这类问题在常用的月度汇总里会被掩盖[[1]](https://www.usenix.org/system/files/nsdi20spring_hauer_prepub.pdf)。
- **全局数字藏得住一个区域**。云厂商的 SLA 是按区域算的：Compute Engine 的月度可用率和赔偿按日历月、按项目、按区域分别计算[[2]](https://cloud.google.com/compute/sla)。自己的报表也该这样分，一个区域不达标，不能被其他区域平均掉。
- **差距不能用 MTTR 量**。一份 Google 发布的报告用三家机构的事故数据做了 100,000 次模拟：即使有一千起事故，事故时长缩短 10% 这样的改进仍落在 90% 置信区间里，分辨不出来[[3]](https://sre.google/pdf/IncidentMeticsInSre.pdf)；事故数翻倍而分布不变时，可靠性明显变差，MTTR 却几乎不变[[3]](https://sre.google/pdf/IncidentMeticsInSre.pdf)。
- **差距用错误预算记**。Workbook 的错误预算策略示例：单次事故消耗四周错误预算的 20% 以上，就必须写复盘[[4]](https://sre.google/workbook/error-budget-policy/)。预算让差距有了统一的单位，可以跨服务排序。

SRE-02 讲了目标怎么定，SRE-05 讲了信号怎么采，SRE-11 到 SRE-16 讲了韧性的各项手段。可靠性度量的四项（目标、现状、差距、闭环）里，目标和闭环都有了着落，本篇处理中间两项：现状和差距本身怎么量才不失真。

![可靠性度量：目标、现状、差距、闭环，每一项都要写明口径和粒度](assets/17-reliability-metrics/fig-01.svg)

## 第 1 章 · 目标、现状、差距要用同一个口径

### 1.1 先写规范，再选实现

一个 SLI 有两层。SRE Workbook 把它分成规范和实现：规范是用户关心的服务结果，和怎么量无关；实现是具体的量法。一个规范可以有多个实现，各有不同的准确度、覆盖面和成本[[5]](https://sre.google/workbook/implementing-slos/)。

举一个例子（示意）：规范是「首页成功加载的比例」。实现可以是负载均衡器上 HTTP 状态码不是 5xx 的请求比例，可以是浏览器里埋点上报的页面加载成功比例，也可以是一个每分钟访问一次首页的探针的成功率。三个实现量的是同一个规范，数字不会一样，差的部分就是各自看不见的失败。

Workbook 一般建议把 SLI 写成两个数的比：好事件数除以全部事件数[[5]](https://sre.google/workbook/implementing-slos/)。这个形式的好处是，好事件和全部事件都是计数，可以跨实例、跨时间相加，第 6 章讲延迟时会用到这一点。

### 1.2 从用户关心的出发，接受近似

SRE 书的建议是先想清楚，或者去问清楚，用户关心什么，而不是先看能量什么[[6]](https://sre.google/sre-book/service-level-objectives/)。用户关心的东西往往很难或者无法直接量，所以最后只能用某种方式去近似[[6]](https://sre.google/sre-book/service-level-objectives/)。监控系统里能看到的指标不应该都当成 SLI，要根据对用户需求的理解，挑出少数几个[[6]](https://sre.google/sre-book/service-level-objectives/)。

「近似」这两个字，是本篇的出发点。每一个 SLI 实现都是对规范的近似，近似的方向和偏差要写下来：在负载均衡器上量，偏差是看不见负载均衡器之前的失败；按请求算，偏差是活跃用户权重大；按月汇总，偏差是短时间的停机被摊薄。只写一个 99.95%，没有这些说明，下一个读报表的人就不知道它近似了什么。

### 1.3 目标、现状、差距要对得上

SLO 是用 SLI 量出来的目标值或目标范围[[6]](https://sre.google/sre-book/service-level-objectives/)；SLA 是和用户的合同，SLO 是内部目标，SLI 是具体的度量，三者要分清[[6]](https://sre.google/sre-book/service-level-objectives/)。记录里「目标」一栏写的是 SLO（或 SLA），「现状」一栏写的是 SLI 的实测，「差距」是两者之差。

这三栏能相减，前提是口径一致。常见的错位有三种（推论）：

1. **目标按请求定，现状按时间报**。SLO 写的是「99.9% 的请求成功」，月报给的是「本月停机 30 分钟」，两者之间没有换算关系（SRE-02 第 3 章）。
2. **目标按客户端定，现状在服务端量**。SLO 说的是用户看到的成功率，现状用的是服务端日志，服务端之前的失败没有算进去。
3. **目标按区域定，现状报全局**。SLA 按区域赔付，报表只给一个全局数字。

![目标和现状的三种错位：单位、位置、粒度对不上，就不能相减](assets/17-reliability-metrics/fig-02.svg)

现状与目标对上了口径，接下来要问的是：按什么单位数「好事件」。最常见的单位是请求，但这个单位会偏向活跃用户。

## 第 2 章 · 按请求算，最活跃的用户说了算

### 2.1 success-ratio 的两个偏差

最常用的可用性指标是 success-ratio：一段时间内（通常是一个月或一个季度）成功请求数占总请求数的比例[[1]](https://www.usenix.org/system/files/nsdi20spring_hauer_prepub.pdf)。Google 的 Hauer 等人在 NSDI 2020 的论文《Meaningful Availability》里指出它有两个偏差。

第一，它偏向最活跃的用户。G Suite 最活跃的用户比最不活跃（但仍活跃）的用户活跃 1000 倍[[1]](https://www.usenix.org/system/files/nsdi20spring_hauer_prepub.pdf)。按请求数加权，一个重度用户的失败，权重抵得上一千个轻度用户。

第二，它假设故障期间用户行为不变，而实际上常常会变：用户可能放弃，不再发请求，这会让测得的影响比实际小[[1]](https://www.usenix.org/system/files/nsdi20spring_hauer_prepub.pdf)。由此推论：故障越严重，用户越早放弃，分母越小，算出来的成功率反而不那么难看。

时间口径也有它的问题。论文列出常用的时间型指标的两个缺陷：不随不可用的严重程度成比例，100% 失败率的停机和 10% 失败率的停机权重一样[[1]](https://www.usenix.org/system/files/nsdi20spring_hauer_prepub.pdf)；也不随受影响用户数成比例，夜间停机和高峰期停机权重一样[[1]](https://www.usenix.org/system/files/nsdi20spring_hauer_prepub.pdf)。按已知事故时长算「正常分钟」比例的 incident-ratio，对大规模分布式系统不合适，因为这类系统几乎从不完全坏掉，也几乎从不完全正常[[1]](https://www.usenix.org/system/files/nsdi20spring_hauer_prepub.pdf)。

### 2.2 【示意】一个算例：两次故障，两个指标往相反方向偏

设想一个服务（示意）：10 个重度用户，每人一天 1,000 个请求；1,000 个轻度用户，每人一天 10 个请求。全天共 10 × 1,000 + 1,000 × 10 = 20,000 个请求，1,010 个用户。

| 故障 | 失败请求 | 请求成功率 | 未受影响的用户比例（本文复算） |
|---|---|---|---|
| A：200 个轻度用户的请求全部失败 | 2,000 | 90.0% | 80.2% |
| B：1 个重度用户的请求全部失败 | 1,000 | 95.0% | 99.9% |

故障 A 影响了五分之一的用户，请求成功率是 90%；故障 B 只影响一个人，请求成功率却掉到 95%。如果按请求成功率给两次故障排优先级，B 的严重程度是 A 的一半；按受影响的用户算，A 是 B 的 200 倍。哪个更接近事实，取决于服务的性质：对按用户收费的服务，A 更严重；如果那个重度用户是一个接入了整个组织的 API 客户，B 可能更严重。度量表里要写明用的是哪一个（建议）。

![两次故障，按请求和按用户算，严重程度的排序相反](assets/17-reliability-metrics/fig-03.svg)

### 2.3 user-uptime：按用户算时间

论文提出的 user-uptime 结合了按用户聚合和按时间计量两者的优点[[1]](https://www.usenix.org/system/files/nsdi20spring_hauer_prepub.pdf)。做法是对每个用户，看他相邻两次操作之间的时段：间隔超过一个 cutoff，记为不活跃，不计入；否则，前一次操作成功就记为 uptime，失败就记为 downtime[[1]](https://www.usenix.org/system/files/nsdi20spring_hauer_prepub.pdf)。

cutoff 取用户请求到达间隔的 99 分位[[1]](https://www.usenix.org/system/files/nsdi20spring_hauer_prepub.pdf)，Gmail 的这个值是 30 分钟[[1]](https://www.usenix.org/system/files/nsdi20spring_hauer_prepub.pdf)。用 cutoff 的倍数做实验，可用性指标变化不大[[1]](https://www.usenix.org/system/files/nsdi20spring_hauer_prepub.pdf)。这样，一个重度用户每秒发十个请求，一个轻度用户每五分钟发一个，两人的时间都按分钟算，权重一样；用户放弃以后不再发请求，这段时间超过 cutoff 就记为不活跃，不会被算成「正常」。

论文里的一组模拟实验显示，对一次硬中断，两个指标算出的可用性都在 0.75 左右，但 user-uptime 的标准差小得多，更准确、更一致地刻画了这次故障[[1]](https://www.usenix.org/system/files/nsdi20spring_hauer_prepub.pdf)。另一个例子里，两个指标出现分叉，正是这个分叉让工程师去修一个新问题，而不是继续追查旧问题为什么还在[[1]](https://www.usenix.org/system/files/nsdi20spring_hauer_prepub.pdf)。

user-uptime 的代价在数据：它要求有每个用户每次操作的细粒度日志[[1]](https://www.usenix.org/system/files/nsdi20spring_hauer_prepub.pdf)。论文作者认为，从他们的经验看，任何云服务商都应该能实现它[[1]](https://www.usenix.org/system/files/nsdi20spring_hauer_prepub.pdf)；但对日志里没有稳定用户标识的服务，这个指标做不出来（推论）。做不出来时，至少在度量表里同时列出请求成功率和「受影响用户数」两列，让两种偏差都摆在桌面上（建议）。

按请求算偏向活跃用户，按时间算对严重程度不敏感，user-uptime 两头兼顾但要细粒度日志；单位选定以后，接下来是时间：同一个口径，按月汇总和按小时看，结论可以完全不同。

## 第 3 章 · 月度数字藏得住一个四小时的停机

### 3.1 【示意】一个算例

一个 30 天的月份有 43,200 分钟。设想服务在月中完全不可用 4 小时，也就是 240 分钟（示意），其余时间全部正常。按不同长度的窗口去扫，取每个窗口长度下最差的那一段（本文复算）：

| 窗口长度 | 最差窗口的可用性 |
|---|---|
| 1 小时 | 0% |
| 4 小时 | 0% |
| 1 天 | 83.33% |
| 7 天 | 97.62% |
| 30 天 | 99.44% |

月报上写的是 99.44%，离 99.5% 只差 0.06 个百分点，看起来是「接近达标的一个月」；但这个月里有一整天的可用性是 83.33%，有 4 个小时完全不可用。月度数字没有错，它回答的是「这个月平均怎么样」，回答不了「最坏的时候有多坏」。

![同一次四小时停机：窗口越长，最差值越好看](assets/17-reliability-metrics/fig-04.svg)

### 3.2 windowed user-uptime：每个窗口长度取最差

论文的第二个贡献正是这个思路。按月或按季度汇总的可用性，看不到短时间的低可用[[1]](https://www.usenix.org/system/files/nsdi20spring_hauer_prepub.pdf)。windowed user-uptime 对一个时期（例如 2019 年 1 月），从 1 分钟到一个月，找出每种窗口长度下最差的那一段[[1]](https://www.usenix.org/system/files/nsdi20spring_hauer_prepub.pdf)。形式化地，对窗口长度 w，取这个时期内所有长度为 w 的窗口里可用性的最小值，称为最小累积比率（MCR）；取最差值的理由是，这个窗口对整体可用性的影响最大[[1]](https://www.usenix.org/system/files/nsdi20spring_hauer_prepub.pdf)。

把 MCR 按窗口长度画成一条曲线，曲线的拐点就是问题所在。论文给的例子是 Hangouts：曲线显示，拉低它可用性的是一个四小时的时段[[1]](https://www.usenix.org/system/files/nsdi20spring_hauer_prepub.pdf)；这类短时段在常用的月度汇总里会被掩盖[[1]](https://www.usenix.org/system/files/nsdi20spring_hauer_prepub.pdf)。

直觉上，窗口越长，最差值会改善，曲线单调不减。论文指出这个性质在一般情况下没有成立[[1]](https://www.usenix.org/system/files/nsdi20spring_hauer_prepub.pdf)，所以曲线要实际算出来，从一两个点无法推断。

### 3.3 部署它要多少工作

Google 从发表前一年起，在 G Suite 的所有应用（Calendar、Docs、Drive、Gmail 等）上使用 windowed user-uptime[[1]](https://www.usenix.org/system/files/nsdi20spring_hauer_prepub.pdf)。把它部署到所有 G Suite 应用，用了大约 1 年[[1]](https://www.usenix.org/system/files/nsdi20spring_hauer_prepub.pdf)。

这个时长说明，好的口径有成本：要有细粒度日志、统一的格式和计算管道。对多数团队，不必一开始就做到 user-uptime，先做两件便宜的事（建议）：

1. 报表上除了窗口内的总可用性，再加一列「最差 1 小时」和「最差 1 天」。
2. 窗口用滚动的，不只用日历月。Workbook 认为四周滚动窗口是一个好的通用选择[[5]](https://sre.google/workbook/implementing-slos/)。

细粒度的窗口在别的地方也常见。Kubernetes 的可扩展性 SLI 就按「最近 5 分钟的 99 分位」来量[[7]](https://raw.githubusercontent.com/kubernetes/community/master/sig-scalability/slos/slos.md)，窗口短，就看得见短时间的抖动。

月度数字回答平均，最差窗口回答最坏，度量表里两个都要有。窗口定了时间上的粒度，下一个问题是空间上的：在哪里量。

## 第 4 章 · 在哪里量，决定看得见什么

### 4.1 四个测量位置

Workbook 列了 SLI 的四类来源：应用服务器日志、负载均衡器监控、黑盒监控、客户端插桩，一个 SLI 可以用其中一个或多个[[5]](https://sre.google/workbook/implementing-slos/)。它的示例先选了负载均衡器的指标，理由是数据已经有了，而且比应用服务器的指标更接近用户体验[[5]](https://sre.google/workbook/implementing-slos/)；在另一组选项里，示例选了客户端实现，因为它和用户体验的相关性高得多[[5]](https://sre.google/workbook/implementing-slos/)。

四个位置各有看不见的东西（推论，按请求路径从后往前）：

| 测量位置 | 看得见 | 看不见 |
|---|---|---|
| 应用服务器日志 | 每个请求的业务结果、内部错误码 | 没到达这台服务器的请求：负载均衡器拒绝的、超时在路上的、进程崩溃时丢的 |
| 负载均衡器 | 到达入口的所有请求、后端整体不可用 | 入口之前的失败：DNS、CDN、用户的网络 |
| 黑盒探测 | 从外部按固定路径访问的结果 | 探针没走的路径、真实用户的设备和网络差异 |
| 客户端插桩 | 用户实际看到的结果，含网络和前端 | 客户端崩溃或根本没发出的请求；上报本身会丢 |

越靠近用户，看得越全，噪声也越大：客户端的失败里有一部分是用户自己的网络。SRE-02 第 3 章引过 SRE 书的数字，ISP 背景错误率在 0.01% 到 1% 之间，这部分在客户端 SLI 里会一直存在（推论）。所以客户端口径的目标，通常要比服务端口径的目标定得松一些，两个目标不能互相比较（建议）。

### 4.2 黑盒和白盒：症状和原因

SRE 书用黑盒和白盒来区分这两类量法。黑盒监控是像用户那样测试外部可见的行为[[8]](https://sre.google/sre-book/monitoring-distributed-systems/)；白盒监控基于系统内部暴露的指标，包括日志、JVM Profiling Interface 这类接口，或者输出内部统计的 HTTP 处理器[[8]](https://sre.google/sre-book/monitoring-distributed-systems/)。

两者回答的问题不同。黑盒监控面向症状，代表正在发生的问题：「系统现在工作不正常」[[8]](https://sre.google/sre-book/monitoring-distributed-systems/)。用来叫人时，黑盒监控的好处是强制一种纪律：只在问题已经发生、已经造成真实症状时才打扰人；但对还没发生、即将发生的问题，它几乎没用[[8]](https://sre.google/sre-book/monitoring-distributed-systems/)。白盒监控依赖检查系统内部的能力[[8]](https://sre.google/sre-book/monitoring-distributed-systems/)，能看到即将发生的问题。

落到度量表上（建议）：「现状」一列用症状型的量法，回答用户是不是受了影响；白盒指标放在诊断和容量那一列，回答为什么、还能撑多久。SLI 要从症状出发选，这和 SRE-06 讲的「只为症状叫人」是同一条原则。

### 4.3 不只是成功和失败

可用性不是唯一的 SLI。如果服务在过载或后端不可用时会优雅降级，就要量以未降级状态返回的响应比例[[5]](https://sre.google/workbook/implementing-slos/)。Workbook 举的例子是游戏：用户数据存储不可用时，游戏仍然能玩，但用的是通用图片[[5]](https://sre.google/workbook/implementing-slos/)。降级返回在负载均衡器看来是 200，在可用性 SLI 里算成功；如果不单独量质量，降级可以无限期地持续，报表里看不出来（推论）。

非请求型的服务另有口径。数据处理流水线一般关心吞吐量和端到端延迟[[6]](https://sre.google/sre-book/service-level-objectives/)；Workbook 给流水线列的 SLI 包括新鲜度，也就是在某个时间阈值内更新过的数据比例，理想情况下按用户访问数据的次数计，这样最贴近用户体验[[5]](https://sre.google/workbook/implementing-slos/)。面向用户的服务一般关心可用性、延迟和吞吐量[[6]](https://sre.google/sre-book/service-level-objectives/)。

![测量位置决定看得见什么：越靠近用户，看得越全，噪声也越大](assets/17-reliability-metrics/fig-05.svg)

测量位置里最容易被误读的是黑盒探测：它看起来像用户，量的却是探针走过的那一条路。

## 第 5 章 · 合成探测量的是探针走的那条路

### 5.1 探测能做什么

合成探测是按固定脚本、从外部定时访问服务。Prometheus 的 blackbox exporter 可以对 HTTP、HTTPS、DNS、TCP、ICMP 和 gRPC 端点做黑盒探测[[9]](https://raw.githubusercontent.com/prometheus/blackbox_exporter/master/README.md)。AWS CloudWatch Synthetics 的 canary 是可配置的脚本，走和用户相同的路径、执行相同的操作，所以即使应用上没有用户流量，也能持续验证用户体验[[10]](https://docs.aws.amazon.com/AmazonCloudWatch/latest/monitoring/CloudWatch_Synthetics_Canaries.html)；canary 最快可以每分钟运行一次[[10]](https://docs.aws.amazon.com/AmazonCloudWatch/latest/monitoring/CloudWatch_Synthetics_Canaries.html)，Node.js 和 Python 运行时还能通过 Playwright、Puppeteer 或 Selenium 驱动无头浏览器[[10]](https://docs.aws.amazon.com/AmazonCloudWatch/latest/monitoring/CloudWatch_Synthetics_Canaries.html)。

「没有用户流量也能验证」是探测的主要价值。夜里流量低，请求成功率的分母小，几个失败就能把比例拉到 SLO 以下；新上线的区域还没有用户；一个很少用的功能，一周才被调用几次。这些场景里真实流量给不出可靠的数，探测可以（推论）。

### 5.2 探测的判定规则

Google Cloud 的 uptime check 规定一个检查至少要有三个检查点[[11]](https://docs.cloud.google.com/monitoring/uptime-checks)；选择全局时，从所有 uptime check 区域发出检查[[11]](https://docs.cloud.google.com/monitoring/uptime-checks)。判定失败的规则是：在超时时间内，有不止一个位置没收到响应[[11]](https://docs.cloud.google.com/monitoring/uptime-checks)。

这条规则的用意是排除检查点自己的网络问题：只有一个位置失败，可能是那个位置的问题。代价是灵敏度。用一个算例看（示意）：探测每 60 秒一次，服务出现一次 30 秒的完全中断，探测时刻在周期里随机。

| 判定方式 | 中断被发现的概率（本文复算） |
|---|---|
| 1 个检查点，探到失败就算 | 30 ÷ 60 = 50% |
| 3 个检查点，至少 2 个失败才算 | 3 × 0.5² × 0.5 + 0.5³ = 50% |
| 1 个检查点，中断 90 秒 | 100% |

在这个 30 秒的算例里，三个独立检查点要求至少两个失败，发现概率仍是 50%（中断更短时发现概率还会低于单个检查点）：多出来的检查点主要用于防误报。一般地，时长 d 短于探测周期 T 的中断，单个检查点漏掉它的概率是 1 − d/T（仅当 d = T/2 时是一半）；长于探测周期的中断一定能看见，但测得的时长有最多接近一个周期的误差。

![每 60 秒探一次：30 秒的中断有一半概率看不见](assets/17-reliability-metrics/fig-06.svg)

### 5.3 探测的盲区

探测的结果，严格地说是「探针走的那条路的可用性」（推论）：

- **路径覆盖**：探针访问首页和登录，用户在结算时出错，探针看不见。
- **数据覆盖**：探针用的是一个测试账号，问题只影响某一类账号或某个分片上的数据。
- **缓存**：探针反复请求同一个地址，结果可能一直由缓存返回。
- **位置**：检查点在云厂商的数据中心里，用户在移动网络上。

所以探测的数可以放进度量表，但要单独成列，不能和真实流量的 SLI 合成一个数（建议）。两者出现分叉时，分叉本身是信号：探测正常、真实流量报错，说明问题在探针没走的路径上；探测失败、真实流量正常，先查探测本身。

探测补的是真实流量的空白，它的数单独成列。测量位置定好以后，延迟还有一个专门的问题：多台机器、多个时间段的延迟怎么合起来。

## 第 6 章 · 延迟的口径：比例能相加，分位数不能

### 6.1 为什么用分位数

SRE 书倾向于用分位数，而不是平均值[[6]](https://sre.google/sre-book/service-level-objectives/)。分位数能看到分布的形状：99 或 99.9 分位给出一个合理的最坏值，50 分位（中位数）强调典型情况[[6]](https://sre.google/sre-book/service-level-objectives/)。用户研究表明，人们通常宁愿要一个稍慢一点但稳定的系统，也不要一个响应时间波动大的系统，所以有些 SRE 团队只关注高分位[[6]](https://sre.google/sre-book/service-level-objectives/)。延迟 SLI 常用一组分位数表示，例如 50、85、95、99 分位[[6]](https://sre.google/sre-book/service-level-objectives/)。

平均值会掩盖分布。Brendan Gregg 的延迟热图页面里，iostat 报出的平均延迟只是「暗示」存在每秒的方差[[12]](https://brendangregg.com/HeatMaps/latency.html)，看不到方差具体长什么样。

### 6.2 分位数不能平均，也不能相加

问题出在加总。Prometheus 文档说得直接：分位数无法事后重算另一个窗口或另一个分位，更重要的是不能聚合[[13]](https://prometheus.io/docs/practices/histograms/)。服务有多个实例时，每个实例都在收集请求时长，而你要的是整体的 95 分位[[13]](https://prometheus.io/docs/practices/histograms/)，这时各实例的分位数求平均，得到的数没有意义。summary 类型在客户端按滑动时间窗口算分位数[[14]](https://prometheus.io/docs/concepts/metric_types/)，所以同样不能跨实例聚合。

能聚合的是直方图。经典直方图的桶边界不同时一般不能聚合；原生直方图的分桶方案保证它们总能互相聚合，即使分辨率变了[[14]](https://prometheus.io/docs/concepts/metric_types/)。经典直方图算分位数的误差，受分位数所在那个桶的宽度限制[[13]](https://prometheus.io/docs/practices/histograms/)。OpenTelemetry 的指数直方图用指数公式压缩桶边界，适合传输动态范围大的数据，相对误差小[[15]](https://opentelemetry.io/docs/specs/otel/metrics/data-model/)。HdrHistogram 是给延迟敏感应用记录直方图用的[[16]](https://raw.githubusercontent.com/HdrHistogram/HdrHistogram/master/README.md)，内存占用固定，和记录了多少样本无关，只取决于选定的动态范围和精度[[16]](https://raw.githubusercontent.com/HdrHistogram/HdrHistogram/master/README.md)。

### 6.3 用比例写延迟 SLI

最稳妥的做法是把延迟 SLI 也写成第 1 章的比例：快于某个阈值的请求占比。Workbook 给请求型服务列的延迟 SLI，正是「快于某个阈值的请求比例」[[5]](https://sre.google/workbook/implementing-slos/)。比例的分子分母都是计数，可以相加。

一个算例（示意，阈值 300 ms）：实例 A 处理 1,000 个请求，995 个快于阈值；实例 B 处理 100 个请求，80 个快于阈值。

| 算法 | 结果（本文复算） |
|---|---|
| 先加计数再除：(995 + 80) ÷ (1,000 + 100) = 1,075 ÷ 1,100 | 97.73% |
| 两个比例直接平均：(99.5% + 80%) ÷ 2 | 89.75% |

正确的是第一行。第二行把只处理了 100 个请求的实例和处理了 1,000 个的实例看成一样重。同样的错误换到分位数上更隐蔽：分位数连「先加再除」的办法都没有，只能回到直方图。

![延迟先加计数再除：两个实例的比例不能直接平均](assets/17-reliability-metrics/fig-07.svg)

### 6.4 扇出以后，尾部决定整体

单台机器的尾部，经过扇出会变成整体的常态。SRE-02 第 5 章已经算过《The Tail at Scale》里 100 台扇出、63% 的例子。同一篇文章还有一组 Google 实测：一次请求在根节点上，等单个随机叶子返回的 99 分位是 10ms；等全部请求返回的 99 分位是 140ms，等 95% 的请求返回的 99 分位是 70ms，也就是说，等最慢的 5% 占了总 99 分位延迟的一半[[17]](https://www.barroso.org/publications/TheTailAtScale.pdf)。

这对度量的含义是：叶子服务的延迟 SLI 要按扇出后的效果来定，不能只看自己的 99 分位（推论）。对策在测量之外：在一个 Google 基准里，从分布在 100 台服务器上的 BigTable 表里读 1,000 个键，10ms 后发一个对冲请求，读完全部 1,000 个值的 99.9 分位延迟从 1,800ms 降到 74ms，只多发了 2% 的请求[[17]](https://www.barroso.org/publications/TheTailAtScale.pdf)；另一个实验里，1ms 后向另一个文件系统副本发一个带跨服务器取消的 tied request，中位延迟降 16%，99.9 分位降近 40%[[17]](https://www.barroso.org/publications/TheTailAtScale.pdf)。这些手段的效果，也只有在按分布记录时才看得出来。

延迟先写成阈值比例，或者用直方图聚合，分位数不直接平均。加总的问题解决了，还剩一个：按什么维度切开来报。

## 第 7 章 · 粒度：全局数字藏得住一个区域

### 7.1 云厂商怎么切

公有云的 SLA 本身就是按区域切的。Compute Engine 的月度可用率和赔偿，按日历月、按项目、按区域分别计算，单实例按实例计算[[2]](https://cloud.google.com/compute/sla)。在 Premium Tier（不含斯德哥尔摩）下，多可用区部署的实例承诺不低于 99.99%（斯德哥尔摩为 99.95%，Standard Tier 为 99.9%），Memory Optimized 机型单实例不低于 99.95%，其余机型单实例不低于 99.9%[[2]](https://cloud.google.com/compute/sla)。EC2 的区域级 SLA 要求实例同时部署在同一区域的两个或以上可用区，承诺每个区域的月度可用率不低于 99.99%[[18]](https://aws.amazon.com/ec2/sla/)；单个实例的实例级 SLA 是 99.5%[[18]](https://aws.amazon.com/ec2/sla/)。

区域之下还有一层。Google Cloud 的区域是由多个可用区组成的独立地理区域[[19]](https://cloud.google.com/docs/geography-and-regions)；斯德哥尔摩、大阪和蒙特利尔这三个区域，三个可用区放在一到两个物理数据中心里[[19]](https://cloud.google.com/docs/geography-and-regions)。可用区是逻辑上的切分，物理上的故障域可能更粗；SRE-03 讲过，冗余要放在比故障大一层的位置，记录也一样。

### 7.2 【示意】一个算例

一个服务部署在两个区域（示意）：区域 A 一个月处理 9,000,000 个请求，可用性 99.99%，失败 900 个；区域 B 处理 1,000,000 个请求，可用性 99.5%，失败 5,000 个。

合并成一个全局数字：1 − (900 + 5,000) ÷ 10,000,000 = 1 − 5,900 ÷ 10,000,000 = 99.941%（本文复算）。拿 99.9% 的 SLO 去对，全局达标；区域 B 的 99.5% 离 SLO 差了 0.4 个百分点，在全局数字里看不见。区域 B 的用户这个月的体验，和全局报表说的不是一回事。

![两个区域合成一个数：全局 99.941% 达标，区域 B 只有 99.5%](assets/17-reliability-metrics/fig-08.svg)

合并以后看不见的原因是加权：区域 B 的流量只占 10%，它的失败被区域 A 的大流量摊薄了。流量越不均衡，小区域越容易被藏住。

### 7.3 按什么切

切分的维度跟着故障域和用户群走（建议）：

1. **故障域**：区域、可用区、集群、单元。故障是按故障域发生的，度量也按故障域分开；层级从粗到细，每一层单独达标，不跨层合并成一个数。
2. **用户群**：工作负载不同的用户分开定目标。SRE 书的例子是：批处理流水线关心吞吐量，交互式客户端关心延迟，可以为两类负载分别定目标[[6]](https://sre.google/sre-book/service-level-objectives/)。
3. **请求类型**：读和写、核心路径和边缘功能。一个慢的报表导出接口，不该和登录放在一个比例里。

切得越细，每一格的样本越少，比例越不稳定。SRE-06 第 5 章讲过低流量时燃烧率会失真；切分的下限是每一格在窗口内仍有足够的事件数，样本太少的格子合并到上一层，但要在表里注明合并了什么（建议）。

全局数字只作汇总，决策按故障域分行做。切分以后，每一格都有现状；下一步是每一格的目标，目标本身也分层，口径也不一样。

## 第 8 章 · 目标分三层：SLA、SLO 和内部目标

### 8.1 三层目标，三种口径

度量表的「目标」一列常常同时有三样东西。SLA 是和用户签的合同；SLO 是内部目标；SLI 是度量本身[[6]](https://sre.google/sre-book/service-level-objectives/)。在 SLO 之上，团队还常有一个更严的内部预警线（建议），留出发现和处理的余量。

重要的服务不一定有对外 SLA。SRE 书的例子是 Google 搜索：它对公众没有 SLA，因为没有和全世界签合同，但这不妨碍它是重要的服务[[6]](https://sre.google/sre-book/service-level-objectives/)。反过来，有 SLA 的服务，SLA 和 SLO 的口径往往不一样，不能拿来直接比。

以公有云为例，对照它们的 SLA 和一个典型的内部 SLO：

| 项 | 云厂商的 SLA | 典型的内部 SLO |
|---|---|---|
| 窗口 | 日历月或月度账单周期[[2]](https://cloud.google.com/compute/sla)[[20]](https://aws.amazon.com/rds/sla/) | 四周滚动窗口[[5]](https://sre.google/workbook/implementing-slos/) |
| 粒度 | 按项目、按区域，单实例按实例[[2]](https://cloud.google.com/compute/sla) | 按服务、按区域或单元（第 7 章） |
| 口径 | 合同里定义的「不可用」 | 自己定义的 SLI |
| 未达标的后果 | 按费用比例抵扣[[18]](https://aws.amazon.com/ec2/sla/)[[20]](https://aws.amazon.com/rds/sla/) | 按错误预算策略停发布、写复盘[[4]](https://sre.google/workbook/error-budget-policy/) |
| 谁来量 | 提供方按合同量，用户申请抵扣 | 自己量 |

### 8.2 SLA 的阶梯

SLA 的赔偿是阶梯式的。EC2 区域级 SLA 下，月度可用率低于 99.99% 但不低于 99.0%，抵扣 10% 的费用[[18]](https://aws.amazon.com/ec2/sla/)；实例级 SLA 下，低于 99.5% 但不低于 99.0% 抵扣 10%，低于 99.0% 但不低于 95.0% 抵扣 30%，低于 95.0% 抵扣 100%[[18]](https://aws.amazon.com/ec2/sla/)。此外，单个 EC2 实例在一个钟点内不可用超过 6 分钟，那一小时不收费[[18]](https://aws.amazon.com/ec2/sla/)。RDS 的多可用区实例和集群，月度可用率低于 99.95% 但不低于 99.0% 抵扣 10%，低于 99.0% 但不低于 95.0% 抵扣 25%，低于 95.0% 抵扣 100%[[20]](https://aws.amazon.com/rds/sla/)；单实例从低于 99.5% 开始抵扣[[20]](https://aws.amazon.com/rds/sla/)；抵扣按未达标的实例在受影响区域、该月度账单周期内的费用计算[[20]](https://aws.amazon.com/rds/sla/)。

![SLA 和 SLO 的口径：窗口、粒度、后果都不同](assets/17-reliability-metrics/fig-09.svg)

从度量的角度，这张阶梯说明三件事（推论）：

1. **SLA 的数是依赖的下限**。依赖的 SLA 是 99.99%，不代表它会做到 99.99%，只代表做不到时有抵扣。度量表里依赖那一列要写实测，SLA 只是参考线。
2. **抵扣补不回用户的损失**。抵扣按依赖自身的费用比例算，和依赖坏掉时自己的业务损失没有关系。
3. **SLA 的窗口和自己的窗口要对齐才能比**。依赖按日历月报，自己按四周滚动报，要比较就要把一方换算过来，或者自己同时出一份日历月的数。

### 8.3 依赖的目标怎么写进度量表

SRE-02 第 5 章讲过依赖的目标要层层加码：一个服务的可用性受它所有关键依赖的可用性约束。度量这一侧，对应的做法是给每个关键依赖单独记一行：依赖的 SLA、依赖的实测（自己从调用方量的，不是依赖方报的）、两者的差。依赖方报的数是在它那边量的，口径和测量位置都不一样（第 4 章）；调用方量的是自己实际承受的（推论）。

依赖的 SLA 只是抵扣的门槛，表里写调用方量到的实测。目标的口径对齐以后，差距才算得出来。用什么指标表示差距、衡量改进是下一个问题：MTTR 看似合理，但在事故数据的长尾分布下，样本再多也分辨不出小幅改进。

## 第 9 章 · 差距不要用 MTTR 量

### 9.1 一份报告

可靠性工程里常用平均恢复时间（MTTR）或平均缓解时间（MTTM）来衡量改进[[3]](https://sre.google/pdf/IncidentMeticsInSre.pdf)。Google 的 Štěpán Davidovič 在 2021 年发布的报告《Incident Metrics in SRE》，用一个简单的蒙特卡洛模拟加上统计分析，说明这类统计量不适合在生产事故的场景里用来做决策或看趋势[[3]](https://sre.google/pdf/IncidentMeticsInSre.pdf)。

报告用了三家机构的事故数据。A 有 779 起事故，B 有 348 起，C 有 2,157 起；平均事故时长分别是 2 小时 26 分、2 小时 31 分、4 小时 31 分，标准差分别是 5 小时 16 分、5 小时 1 分、6 小时 53 分[[3]](https://sre.google/pdf/IncidentMeticsInSre.pdf)。三个数据集的事故时长都是正偏分布，多数事故很快解决[[3]](https://sre.google/pdf/IncidentMeticsInSre.pdf)，少数拖得很长。

### 9.2 模拟的问法

报告的问法很直接：假设你买了一个产品，它声称能把事故时长缩短 10%，你怎么验证[[3]](https://sre.google/pdf/IncidentMeticsInSre.pdf)？办法是从同一批事故里随机抽两组（两组大小相等），算两组 MTTR 的差，重复 100,000 次，看这个差的 90% 置信区间有多宽[[3]](https://sre.google/pdf/IncidentMeticsInSre.pdf)。两组来自同一个总体，真实差为零；如果置信区间比 10% 还宽，那么即使产品真的有效，你也分辨不出它和运气。

结论是：即使有一千起事故，10% 的缩短仍然落在 90% 置信区间里[[3]](https://sre.google/pdf/IncidentMeticsInSre.pdf)。样本越大，MTTR 的方差越小[[3]](https://sre.google/pdf/IncidentMeticsInSre.pdf)，但对事故数据来说，要大到多数团队一年都攒不到的程度。

### 9.3 用正态近似复算

不做模拟，也能用正态近似估一个量级（本文推算，用 A 的数据）。A 的均值是 146 分钟，标准差是 316 分钟，标准差是均值的 2.16 倍。两组各 N 起事故，两组均值之差的标准差是 $`\sqrt{2/N} \times 316`$ 分钟，90% 置信区间的半宽是它的 1.645 倍：

| 每组事故数 N | 差的标准差 | 90% 区间半宽 | 要分辨的 10%（14.6 分钟） |
|---|---|---|---|
| 100 | 44.7 分钟 | 73.5 分钟 | 分辨不出 |
| 173（A 在 2019 年一年的事故数） | 34.0 分钟 | 55.9 分钟 | 分辨不出 |
| 1,000 | 14.1 分钟 | 23.2 分钟 | 分辨不出 |

A 在 2019 年有 173 起事故[[3]](https://sre.google/pdf/IncidentMeticsInSre.pdf)，按一年的量去比较前后两年，置信区间的半宽是 55.9 分钟，是要分辨的 14.6 分钟的 3.8 倍（本文推算）。每组一千起时，半宽 23.2 分钟，仍大于 14.6 分钟，和报告的模拟结论一致。

![MTTR 降 10% 要分辨 14.6 分钟，一千起事故的区间半宽还有 23.2 分钟](assets/17-reliability-metrics/fig-10.svg)

### 9.4 换成中位数也不行

问题不只在「平均」。报告也试了中位数，中位 TTR 同样帮不上忙[[3]](https://sre.google/pdf/IncidentMeticsInSre.pdf)。根源在分布：事故时长是正偏的长尾分布，任何从这个分布里抽样算出的单个统计量，方差都很大。

还有一个更根本的问题：MTTR 对事故数量不敏感。报告引用了《Implementing Service Level Objectives》里的一个论点：如果事故数量翻倍，分布大致不变，系统的可靠性明显变差了，指标却没怎么变[[3]](https://sre.google/pdf/IncidentMeticsInSre.pdf)。用 A 的均值算（示意）：100 起事故，总时长约 243.3 小时；200 起，总时长约 486.7 小时；两种情况的 MTTR 都是 146 分钟。

报告把 MTTx 的问题概括为看错了指标[[3]](https://sre.google/pdf/IncidentMeticsInSre.pdf)。它的建议方向是回到 SLI 和 SLO：用贴近业务目标的度量来看改进。但它也提醒，SLI 和 SLO 再贴近业务目标，也并不自动意味着能用「每年烧掉的错误预算总和」这类聚合统计来分析（报告注明未就此做分析）[[3]](https://sre.google/pdf/IncidentMeticsInSre.pdf)。

### 9.5 那用什么

由此看，衡量差距和改进，比较稳的办法有三个（建议）：

1. **用预算消耗，不用事故时长**。一次事故的影响写成它消耗了多少错误预算：既包含时长，也包含严重程度和影响面，和 SLO 同一个口径。
2. **按窗口看最差值和达标次数**。例如「过去 12 个四周窗口里，有几个窗口超出预算」「最差 1 天的可用性」，而不是一个均值。
3. **改进要配对比较**。要验证某个工具或流程的效果，比较的是同一类事故在改变前后的具体环节，例如从告警到有人响应的时间，按单起事故逐一看，而不是比较两年的全体均值。

MTTR 仍然可以作为描述，在复盘里写一次事故用了多久；它不该出现在「这个季度的改进是否有效」的结论里。

## 第 10 章 · 差距用预算记，按预算排序

### 10.1 预算是统一的单位

错误预算是 1 减去服务的 SLO[[4]](https://sre.google/workbook/error-budget-policy/)：SLO 是 99.9% 的服务，错误预算是 0.1%[[4]](https://sre.google/workbook/error-budget-policy/)。Workbook 给的例子：99.9% 的成功率 SLO 下，一个服务四周内收到 300 万个请求，这段时间的预算是 3,000 个错误[[5]](https://sre.google/workbook/implementing-slos/)。

预算让不同服务的差距可以放在一起比较。一个服务四周用掉了预算的 80%，另一个用掉了 150%，后者已经超出，前者还有余量，这个比较不受两个服务的 SLO 高低和流量大小影响（推论）。Workbook 的另一个例子是一个 API 四周的实测：总请求 3,663,253 个，成功 3,557,865 个，成功率 97.123%[[5]](https://sre.google/workbook/implementing-slos/)，也就是失败 105,388 个（本文复算）。成功率的数字本身看不出好坏，放到预算里才有了参照。

### 10.2 预算策略把差距变成动作

错误预算的作用是平衡可靠性和创新速度[[4]](https://sre.google/workbook/error-budget-policy/)，它构成一种控制机制，在需要时把注意力转向稳定性[[4]](https://sre.google/workbook/error-budget-policy/)。Workbook 的错误预算策略示例写了几条具体的触发规则：

| 条件 | 动作 |
|---|---|
| 服务在前一个四周窗口里超出了错误预算 | 除 P0 问题和安全修复外，停止所有变更和发布，直到服务回到 SLO 以内[[4]](https://sre.google/workbook/error-budget-policy/) |
| 单次事故消耗了四周错误预算的 20% 以上 | 必须写复盘[[4]](https://sre.google/workbook/error-budget-policy/) |
| 同一类故障在一个季度里消耗了 20% 以上的错误预算 | 季度计划里必须有一个 P0 项目来处理它[[4]](https://sre.google/workbook/error-budget-policy/) |

按上面 300 万请求、3,000 个错误的例子，20% 的门槛是 600 个错误（本文复算）：一次事故让 600 个以上的请求失败，就必须写复盘。这个门槛和 SRE 书里常见的复盘触发条件（用户可见的停机或降级超过某个阈值、任何数据丢失、值班人员手动干预、解决时间超过阈值、监控失灵）[[21]](https://sre.google/sre-book/postmortem-culture/) 可以并用，但它是唯一一个直接用 SLO 口径写的。

![错误预算策略：三条触发规则把差距变成动作](assets/17-reliability-metrics/fig-11.svg)

### 10.3 从事后应急到事前闭环

现在的度量方法涵盖了目标、现状、差距三项。转折点在于闭环的时机。

在没有统一口径的时候，差距主要靠事故发现：出了事故，写复盘，列行动项。这是事后的闭环，触发点是一次失败。有了按窗口、按粒度、用预算记的差距，闭环可以在事前发生：预算消耗的速度（SRE-06 的燃烧率）在用完之前就给出信号；按区域分开的度量，在全局数字还是绿色时就指出了不达标的区域；按窗口取的最差值，在月度数字看起来接近达标时就指出了那四个小时。

Workbook 对节奏的建议是：以四周滚动窗口为主，再补上每周汇总用于排任务优先级，每季度汇总报告用于项目规划[[5]](https://sre.google/workbook/implementing-slos/)。对应的节奏是（建议）：

- **每周**：按预算消耗排序，消耗最快的前几项（服务 × 区域）进入本周的工作。
- **每四周**：对照预算策略，超出的执行冻结，单次超过 20% 的确认复盘已写。
- **每季度**：按故障类别汇总预算消耗，超过 20% 的类别进入季度计划。

做这些事的仍然是人。下一篇开始，平台和控制器接手一部分闭环，例如自动回滚、自动扩容；它们读的也是这些数，所以口径要先定对。

## 第 11 章 · 度量本身也要列成一张表

### 11.1 表的列

前十章讲的每一项，都能落到一列上。按「服务 × 故障域」一行记：

| 列 | 写什么 | 出自 |
|---|---|---|
| SLI 规范 | 用户关心的结果，一句话 | 第 1 章 |
| SLI 实现 | 好事件、全部事件各是什么，在哪里量 | 第 1、4 章 |
| 计数单位 | 按请求、按用户、按时间；另一种口径的对照数 | 第 2 章 |
| 窗口 | 滚动还是日历；最差 1 小时、最差 1 天 | 第 3 章 |
| 探测 | 探测的路径和周期，与真实流量分开记 | 第 5 章 |
| 延迟口径 | 阈值比例还是分位数；分位数由直方图聚合 | 第 6 章 |
| 粒度 | 区域、可用区、单元；样本太少时合并到哪一层 | 第 7 章 |
| 目标层级 | SLA、SLO、内部预警线，各自的窗口 | 第 8 章 |
| 差距 | 本窗口预算消耗比例；过去 12 个窗口超出次数 | 第 9、10 章 |
| 动作 | 触发了哪条预算策略，负责人，截止日期 | 第 10 章 |

### 11.2 【示意】一张度量表

下面是一个虚构服务的四行（全部为示意数字）：

| 服务 × 区域 | SLI 实现与位置 | 窗口内可用性（按请求） | 最差 1 天 | 预算消耗 | 动作 |
|---|---|---|---|---|---|
| 下单 × 区域 A | 负载均衡器，非 5xx 且快于 300 ms | 99.99% | 99.9% | 10% | 无 |
| 下单 × 区域 B | 负载均衡器，同上 | 99.5% | 97.0% | 500% | 冻结发布，P0 |
| 下单 × 全局 | 两区域按计数合并 | 99.941% | — | 59% | 不单独决策 |
| 首页探测 × 全局 | 3 个检查点，60 秒一次 | 100% | 100% | 0% | 与真实流量对照 |

![度量本身也列成表：每个数写明实现、位置、窗口和粒度](assets/17-reliability-metrics/fig-12.svg)

这四行用的是第 7 章算例的数。SLO 是 99.9% 时，预算是 0.1%；区域 A 失败 0.01%，消耗预算的 10%；区域 B 失败 0.5%，消耗 500%；全局失败 0.059%，消耗 59%（本文复算）。

几处读法：

- **全局那一行标了「不单独决策」**。它是两个区域的合并，用来给管理层看总量；决策按区域那两行做。只看全局，59% 的消耗看起来还有余量。
- **区域 B 的最差 1 天是 97.0%**，这个数来自按窗口扫描，月度数字里看不到；它决定了复盘要查哪一天。
- **探测那一行是 100%**，和区域 B 的 99.5% 并列，说明探针走的路径没有覆盖区域 B 出问题的那部分请求；这本身是一个要修的度量问题。

### 11.3 这张表和前面各篇的表

SRE-02 的表是目标的算术，SRE-15 的表是依赖的护栏，SRE-19 的表是护栏在平台上实际怎么配。这一张记的是度量本身：前面所有表里「现状」一列的数，都能在这里查到它的口径、位置、窗口和粒度（建议）。表的每一列都可以自动生成，但口径的选择要由人写下来、评审过。

## 第 12 章 · 反模式与边界

### 12.1 反模式

| 反模式 | 现象 | 原因 | 改法 |
|---|---|---|---|
| 只有一个全局数字 | 一个区域整月不达标，报表是绿的 | 小流量区域被大流量摊薄 | 按故障域分行，全局只作汇总（第 7 章） |
| 只看月度数字 | 用户抱怨的那四个小时在报表上找不到 | 长窗口把短停机摊薄 | 加最差 1 小时、最差 1 天（第 3 章） |
| 只按请求算 | 一个重度用户出错，排在影响了五分之一用户的故障前面 | 请求数加权偏向活跃用户 | 同时记受影响用户数（第 2 章） |
| 分位数求平均 | 报表上的延迟失真，常低于整体真实的尾部延迟 | 分位数不能聚合 | 用直方图或阈值比例（第 6 章） |
| 比例直接平均 | 小实例和大实例一样重 | 没有先加计数 | 先加分子分母再除（第 6 章） |
| 探测和真实流量合成一个数 | 探测 100% 拉高了整体 | 两种口径混在一起 | 分开成列，分叉时报警（第 5 章） |
| 在服务端量，按客户端定目标 | 用户报障，SLI 正常 | 测量位置看不见入口之前的失败 | 写明测量位置，目标和现状同一位置（第 4 章） |
| 用 MTTR 衡量改进 | 工具上线后 MTTR 降了，结论靠运气 | 事故时长长尾，样本不够 | 用预算消耗和窗口最差值（第 9 章） |
| 依赖的 SLA 当成依赖的实测 | 表里依赖写的是 99.99%，实际调用常失败 | SLA 只是抵扣的门槛 | 从调用方量依赖的实测（第 8 章） |
| 降级算作成功 | 服务一直在降级，可用性 100% | 没有质量 SLI | 加未降级响应比例（第 4 章） |
| 切得太细 | 每格几十个请求，比例乱跳 | 样本不足 | 设最小事件数，不足的合并并注明（第 7 章） |

### 12.2 边界

- **user-uptime 的数字来自 Google 的论文**：1000 倍、四小时、约 1 年的部署时间，都是 G Suite 的情况[[1]](https://www.usenix.org/system/files/nsdi20spring_hauer_prepub.pdf)。别的服务用户行为不同，偏差的大小要自己量。
- **MTTR 的结论来自三家机构的数据**[[3]](https://sre.google/pdf/IncidentMeticsInSre.pdf)，本文的正态近似只用了 A 的均值和标准差，是量级估计，不是对报告模拟的复现。事故时长分布不同的组织，区间宽度会不同，但正偏长尾这一点，在三个数据集里都成立[[3]](https://sre.google/pdf/IncidentMeticsInSre.pdf)。
- **SLA 条款会变**。本文引用的 EC2、RDS、Compute Engine 的 SLA 数字核对于 2026 年 11 月，签合同或做赔付评估前查最新文本。
- **算例是示意**：两个区域、两类用户、30 秒中断、两个实例的数字都是构造的，用来说明方向，不代表任何真实服务。
- **本篇没有讲怎样定目标**。目标的算术在 SRE-02，告警在 SRE-06；本篇只处理量现状和差距时的口径和粒度。

这些边界之内，前面的做法可以排成一张清单，按它给一组服务出第一份报表。

## 第 13 章 · Runbook：给一组服务出第一份可靠性报表

按下面的顺序过一遍，每一项写下结果和日期。

### 13.1 口径

- [ ] **每个 SLI 写出规范和实现**：判定：规范是一句用户能看懂的话；实现写明好事件、全部事件和测量位置。
- [ ] **SLI 写成比例**：判定：分子分母都是计数，能跨实例和时间相加。
- [ ] **计数单位写明**：判定：记录里写着按请求、按用户还是按时间；按请求算的，旁边有受影响用户数一列。
- [ ] **降级单独量**：判定：有优雅降级的服务，有一个未降级响应比例的 SLI。

### 13.2 窗口

- [ ] **主窗口是滚动的**：判定：四周滚动窗口，或者写明为什么用日历月。
- [ ] **有最差值**：判定：报表里有最差 1 小时、最差 1 天两列。
- [ ] **和 SLA 对齐**：判定：有对外 SLA 的服务，同时出一份 SLA 口径（日历月或账单周期）的数。

### 13.3 位置和探测

- [ ] **测量位置和目标一致**：判定：目标按客户端定的，现状也在客户端或尽量靠近客户端量。
- [ ] **探测单独成列**：判定：探测的路径、周期、检查点数写在记录里；不和真实流量合成一个数。
- [ ] **探测周期够短**：判定：探测周期短于要发现的最短中断；更短的中断由真实流量 SLI 覆盖。
- [ ] **分叉有告警**：判定：探测和真实流量的 SLI 分叉超过阈值时有人收到通知。

### 13.4 加总和粒度

- [ ] **延迟用直方图或阈值比例**：判定：没有一处是对分位数求平均。
- [ ] **按故障域分行**：判定：每个区域（以及可用区或单元）单独一行，单独对照 SLO。
- [ ] **全局行不单独决策**：判定：全局数字标明是汇总；冻结和复盘按分行的数触发。
- [ ] **最小样本**：判定：每格在窗口内的事件数有下限，不足的合并并注明。

### 13.5 差距和动作

- [ ] **差距用预算消耗表示**：判定：每行有本窗口预算消耗比例和过去 12 个窗口超出次数。
- [ ] **改进不用 MTTR 证明**：判定：评估工具或流程的效果时，用预算消耗、窗口最差值或按单起事故的配对比较。
- [ ] **预算策略写下来**：判定：超出预算、单次事故超 20%、同类故障季度超 20% 各对应什么动作、谁批准。
- [ ] **评审节奏**：判定：每周按消耗排序，每四周对照策略，每季度按故障类别汇总；每次评审有记录。

清单跑完，度量表里的每一个现状数字都能回答「怎么算的、在哪量的、多长窗口、多大粒度」，差距有了统一的单位和排序。下一篇进入云原生：Kubernetes 的控制器接手一部分闭环，它们读的也是这些数。

## 延伸阅读

- 📎 [SRE-02｜地基｜可靠性从写下目标开始：SLI、SLO 与错误预算的算术](./02-slo-math.md)：时间口径与请求口径、扇出、SLA
- 📎 [SRE-03｜地基｜可用性的乘法、冗余的加法：故障域、相关故障与爆炸半径](./03-failure-domains.md)：按故障域分行的依据
- 📎 [SRE-05｜地基｜可观测性：指标、日志、链路、事件各回答什么问题](./05-observability.md)：直方图、分位数和基数
- 📎 [SRE-06｜地基｜告警与值班：燃烧率告警、降噪与可持续 on-call](./06-alerting-oncall.md)：燃烧率和低流量
- 📎 [SRE-08｜地基｜复盘与组织学习：无责复盘、行动项闭环、怎么读公开事故](./08-postmortem.md)：复盘触发条件和行动项
- 📎 [SRE-16｜韧性｜演练与混沌工程：从 game day 到持续验证](./16-chaos-drills.md)：演练的结果怎样记下来
- 📎 [SRE-18｜云原生｜Kubernetes 时代的 SRE：控制循环、声明式与工作负载生命周期](./18-kubernetes-sre.md)：控制器读的就是这些度量

## 已知局限与修订记录

1. **user-uptime 只描述了思路**：本文没有给出完整的计算实现，论文的定义和 MCR 计算细节以原文为准。
2. **正态近似是量级估计**：MTTR 置信区间用正态近似和 A 的汇总统计推算，报告本身用的是 100,000 次模拟；两者结论一致，数值不同。
3. **SLA 数字有时效**：EC2、RDS、Compute Engine 的 SLA 核对于 2026 年 11 月。
4. **算例是示意**：两类用户、四小时停机、30 秒中断、两个实例、两个区域的数字都是构造的。
5. **没有覆盖的部分**：没有讨论客户端插桩的采样和隐私，也没有讨论 SLO 工具的选型。

修订记录：2026-11-29 初版。

## 参考文献

按正文首次引用顺序编号，资料核对于 2026 年 11 月。

[1] Hauer, T., Hoffmann, P., Lunney, J., Ardelean, D., & Diwan, A. Meaningful Availability. NSDI 20 (2020) [https://www.usenix.org/system/files/nsdi20spring_hauer_prepub.pdf](https://www.usenix.org/system/files/nsdi20spring_hauer_prepub.pdf)

[2] Google Cloud. Compute Engine Service Level Agreement (SLA). cloud.google.com (Last modified 2026-10-14) [https://cloud.google.com/compute/sla](https://cloud.google.com/compute/sla)

[3] Štěpán Davidovič. Incident Metrics in SRE: Critically Evaluating MTTR and Friends. O'Reilly / Google (2021) [https://sre.google/pdf/IncidentMeticsInSre.pdf](https://sre.google/pdf/IncidentMeticsInSre.pdf)

[4] Google. SRE Workbook, Error Budget Policy (2018) [https://sre.google/workbook/error-budget-policy/](https://sre.google/workbook/error-budget-policy/)

[5] Google. Implementing SLOs. SRE Workbook, 2018 [https://sre.google/workbook/implementing-slos/](https://sre.google/workbook/implementing-slos/)

[6] Google. Site Reliability Engineering, Ch. 4 Service Level Objectives (2016) [https://sre.google/sre-book/service-level-objectives/](https://sre.google/sre-book/service-level-objectives/)

[7] Kubernetes Community. SLOs for Kubernetes. GitHub, 2024 [https://raw.githubusercontent.com/kubernetes/community/master/sig-scalability/slos/slos.md](https://raw.githubusercontent.com/kubernetes/community/master/sig-scalability/slos/slos.md)

[8] Google. Monitoring Distributed Systems. SRE Book, 2016 [https://sre.google/sre-book/monitoring-distributed-systems/](https://sre.google/sre-book/monitoring-distributed-systems/)

[9] Prometheus Project. Blackbox Exporter README. GitHub [https://raw.githubusercontent.com/prometheus/blackbox_exporter/master/README.md](https://raw.githubusercontent.com/prometheus/blackbox_exporter/master/README.md)

[10] AWS. CloudWatch Synthetics Canaries [https://docs.aws.amazon.com/AmazonCloudWatch/latest/monitoring/CloudWatch_Synthetics_Canaries.html](https://docs.aws.amazon.com/AmazonCloudWatch/latest/monitoring/CloudWatch_Synthetics_Canaries.html)

[11] Google Cloud. Uptime Checks Documentation [https://docs.cloud.google.com/monitoring/uptime-checks](https://docs.cloud.google.com/monitoring/uptime-checks)

[12] Gregg, B. Latency Heat Maps [https://brendangregg.com/HeatMaps/latency.html](https://brendangregg.com/HeatMaps/latency.html)

[13] Prometheus Documentation. Histograms and Summaries. prometheus.io, 2024 [https://prometheus.io/docs/practices/histograms/](https://prometheus.io/docs/practices/histograms/)

[14] Prometheus Documentation. Metric Types. prometheus.io (2024) [https://prometheus.io/docs/concepts/metric_types/](https://prometheus.io/docs/concepts/metric_types/)

[15] OpenTelemetry. Metrics Data Model. opentelemetry.io, 2024 [https://opentelemetry.io/docs/specs/otel/metrics/data-model/](https://opentelemetry.io/docs/specs/otel/metrics/data-model/)

[16] HdrHistogram. HdrHistogram GitHub. 2024 [https://raw.githubusercontent.com/HdrHistogram/HdrHistogram/master/README.md](https://raw.githubusercontent.com/HdrHistogram/HdrHistogram/master/README.md)

[17] Dean, J., & Barroso, L. A. The Tail at Scale. Communications of the ACM, 56(2) (2013) [https://www.barroso.org/publications/TheTailAtScale.pdf](https://www.barroso.org/publications/TheTailAtScale.pdf)

[18] Amazon Web Services. Amazon Compute Service Level Agreement. aws.amazon.com (Last Updated 2022-05-25) [https://aws.amazon.com/ec2/sla/](https://aws.amazon.com/ec2/sla/)

[19] Google Cloud. Geography and regions (2024) [https://cloud.google.com/docs/geography-and-regions](https://cloud.google.com/docs/geography-and-regions)

[20] Amazon Web Services. RDS Service Level Agreement. aws.amazon.com (2024) [https://aws.amazon.com/rds/sla/](https://aws.amazon.com/rds/sla/)

[21] Google. Site Reliability Engineering, Ch. 15 Postmortem Culture (2016) [https://sre.google/sre-book/postmortem-culture/](https://sre.google/sre-book/postmortem-culture/)

---

上一篇：[SRE-16｜韧性｜演练与混沌工程：从 game day 到持续验证](./16-chaos-drills.md) · [目录](./README.md) · 下一篇：[SRE-18｜云原生｜Kubernetes 时代的 SRE：控制循环、声明式与工作负载生命周期](./18-kubernetes-sre.md)
