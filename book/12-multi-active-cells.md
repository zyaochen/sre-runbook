# SRE-12｜韧性｜多活与单元化：从主备到 cell 架构

> 冗余的形态决定一次故障的爆炸半径与恢复耗时。主备依赖切换，而切换是最少演练的路径；多可用区的静态稳定事先备足容量，避免故障时临时扩容；cell 把系统切成互不共享的独立副本，将故障收口在单个单元内；跨区域多活须付出数据一致性代价，写冲突要么事先避免，要么显式解决。
>
> 许多系统名义上具备冗余，却仍因单可用区故障波及全站、一次坏发布同时打垮全部可用区，或跨区域双写冲突无法裁决而停摆。本文对照主备、多可用区、cell 与多区域多活四种形态，拆解静态稳定容量算术、cell 切分与最薄路由层、多活写冲突治理及渐进迁移步骤；需具备 SRE-03 爆炸半径与 SRE-11 的 RTO/RPO 基础，文中公开数据核对于 2026 年 11 月。

## 核心结论

- **冗余的形态决定一次故障的爆炸半径**：从主备到多可用区到 cell，单位故障从影响 100% 用户，降到 33.3%、10% 或按区域[[1]](https://docs.aws.amazon.com/wellarchitected/latest/reducing-scope-of-impact-with-cell-based-architecture/what-is-a-cell-based-architecture.html)。
- **容量要在故障前放好**：三个可用区超配 50%[[2]](https://aws.amazon.com/builders-library/static-stability-using-availability-zones/)，故障时不需要动作，即"静态稳定"；依赖故障时扩容的做法在关键时刻往往会失效[[2]](https://aws.amazon.com/builders-library/static-stability-using-availability-zones/)。
- **cell 把爆炸半径限定在一个单元**：把服务切成一组相同、独立的分区[[3]](https://aws.amazon.com/builders-library/minimizing-correlated-failures-in-distributed-systems/)；运维工具也要感知 cell，不能同时动多个 cell[[3]](https://aws.amazon.com/builders-library/minimizing-correlated-failures-in-distributed-systems/)；Slack 用 1.5 年把关键服务迁到 cell 架构，目标是 5 分钟内把流量移出故障可用区[[4]](https://slack.engineering/slacks-migration-to-a-cellular-architecture/)。
- **多活的代价是数据一致性**：所有地理节点都能处理读写[[5]](https://learn.microsoft.com/en-us/azure/architecture/patterns/geodes)；应用必须处理复制延迟和并发写[[5]](https://learn.microsoft.com/en-us/azure/architecture/patterns/geodes)；写冲突要么事先避免（写只发到某个固定区域），要么显式解决（最后写者胜、应用层合并）[[6]](https://www.allthingsdistributed.com/files/amazon-dynamo-sosp2007.pdf)。
- **路由层是所有单元共享的东西，越简单越好**：cell 之间的流量都通过路由层[[7]](https://docs.aws.amazon.com/wellarchitected/latest/reducing-scope-of-impact-with-cell-based-architecture/cell-routing.html)，所以路由不能有业务逻辑、一个 cell 故障不能拖累其他 cell[[7]](https://docs.aws.amazon.com/wellarchitected/latest/reducing-scope-of-impact-with-cell-based-architecture/cell-routing.html)。

本篇讲的是事前的结构性手段：用架构形态把一次故障的影响限定在预算承受得起的范围。故障时还需要流量调度（下一篇 SRE-13 讲）。

![四种冗余形态：故障时的动作和爆炸半径不同](assets/12-multi-active-cells/fig-01.svg)

## 第 1 章 · 冗余的形态决定故障时会发生什么

四种冗余形态决定了系统在故障时的行为和影响范围。最常见的是主备（主节点坏了，选个新的），但也最容易失效；多可用区通过事先放好容量避免故障时扩容；cell 把系统切成不共享的副本，把爆炸半径压小；多活在全球部署，但要付出数据一致性的代价。这四种形态并非孤立，实际系统往往混合使用，比如每个 cell 内部又用多可用区。

### 1.1 四种形态的对照

部分有状态服务（如主从关系数据库）需要单一的主节点或 leader 来协调工作[[2]](https://aws.amazon.com/builders-library/static-stability-using-availability-zones/)。故障时有两条路：一是从事先准备好的备选里选出新 leader，这叫主备；另一条是让多个副本同时处理流量，坏一个由其他的顶上。后一条路又按粒度分成三种：实例分布在一个区域的多个可用区，叫多可用区；按客户或分区键把整套系统切成互不共享的副本，叫 cell 或 stamp；跨地理区域、每个区域都能处理所有请求，叫多活（Azure 把这种形态叫 geode）。

这四种形态在故障时采取的动作完全不同。主备需要切换：检测主节点坏了、选新 leader、客户端重连，每一段都要时间。多可用区无需人工动作：流量已经均匀分散，负载均衡器看到坏实例就自动摘除。cell 靠隔离：一个 cell 坏了，其余 cell 继续工作。多活靠切流：监控发现一个区域异常，把新流量转向其他区域，但在途请求仍会短暂抖动。

四种形态的爆炸半径差别可以算出来。单一栈故障就是 100% 用户受影响。三个可用区，一个坏了，其余两个承载全部流量，是 33.3% 的爆炸半径（丢掉整个可用区的容量）。10 个 cell，一个坏了，其余 9 个继续，每个 cell 承载 10% 的用户，所以爆炸半径是 10%。50 个 cell 时就只有 2%。多活在地理维度，一个区域完全故障时，其他区域接管，爆炸半径按区域分布（比如三个区域均匀分布就是 33.3%）。

每种形态的 RTO（恢复用时）来自不同的东西。主备的 RTO 由检测、判定、选主、客户端重连这几段串起来（第 2 章），SRE-11 第 3 章讲过 RTO 里先要花掉检测和决策的时间。多可用区的 RTO 由健康检查发现坏实例、负载均衡器把它摘掉的时间决定，不需要选主。cell 坏了一个，其他 cell 本来就在工作，受影响的只是那个 cell 的客户，它们的恢复要么等这个 cell 修好，要么把它们迁到别的 cell。多活的 RTO 由全局监控和流量调度决定，SRE-13 展开。

### 1.2 爆炸半径的算术

这里做一个简单的对比计算。假设系统高峰需要 100 单位的容量。

- **单一栈**：1 个副本 100 单位，故障影响 100% 用户。
- **多可用区**：2 个可用区时每个平时 50% 利用率（总 200 单位），超配 100%，一个坏了另一个从 50 单位吃满到 100 单位，爆炸半径 50%（仅见于对成本极敏感的边缘场景）。3 个可用区时每个容量 50 单位（总 150 单位），超配 50%，平时峰值利用率 66.7%（100 ÷ 150）；坏一个后剩下两个各扛 50 单位刚好满载、无突发余量，爆炸半径 33.3%，这是 AWS 最推荐的常见部署[[2]](https://aws.amazon.com/builders-library/static-stability-using-availability-zones/)。4 个可用区超配约 33.3%（平时利用率 75%，爆炸半径 25%），5 个超配 25%，6 个超配 20%。推广到 r 个可用区，平时峰值利用率是 (r−1)/r，超配比例是 1/(r−1)。可用区越多超配越低，但也受限于区域可用区数及跨区流量与运维成本。
- **cell**：10 个 cell 中坏一个，其余 9 个继续工作，爆炸半径 1/10 = 10%；50 个 cell 时爆炸半径降至 2%。更细的隔离来自 shuffle sharding（第 6 章）；cell 数越多爆炸半径越小，但副本部署与管理成本也同步上升。
- **多活多区域**：三个地理区域各担 1/3 流量，单区全挂时其余两区接管，爆炸半径 33.3%，代价是数据复制和一致性复杂度（第 7–8 章）。

这个对比表明，爆炸半径与冗余形态紧密相关。要压小爆炸半径，可以增加副本数（多 AZ 或 cell），代价是容量成本和管理复杂度。

### 1.3 为什么一个可用区会整个坏

可用区的设计初衷就是隔离故障。物理上，可用区通过有意义的物理距离隔开，防止闪电、龙卷风、地震这类相关的灾害[[2]](https://aws.amazon.com/builders-library/static-stability-using-availability-zones/)。但一个数据中心整体失效仍然会发生，Dynamo 论文列出的原因是断电、冷却故障、网络故障和自然灾害[[6]](https://www.allthingsdistributed.com/files/amazon-dynamo-sosp2007.pdf)。

Dynamo 的应对是让每个对象都跨多个数据中心复制，这样整个数据中心失效时也不会出现数据不可用 [[6]](https://www.allthingsdistributed.com/files/amazon-dynamo-sosp2007.pdf)。推论：数据只放在一个可用区，这个可用区整体失效时数据就不可用，计算再冗余也没用。

整个可用区失效之外，更常见的是部分故障：一台交换机坏了，只影响挂在它下面的实例；一个软件 bug 只让某类请求失败。前一种负载均衡器的健康检查能看到，后一种往往看不到（第 2 章的灰色故障）。

可用区要做到隔离，每个可用区内的路径就不能依赖其他可用区。AWS 的说法是：最终要做到，按可用区冗余部署的客户，不会因为一个可用区内的任何问题而受到另一个可用区的影响 [[2]](https://aws.amazon.com/builders-library/static-stability-using-availability-zones/)。落到架构上，SRE-03 讲的故障域在这里有了具体样子：如果数据库连接、身份认证这类关键路径要跨可用区走某个单点，这个单点就让几个可用区共享了同一个故障域，看起来是三个可用区，实际只有一个。第 3 章会讲 AWS 把 NAT 网关做成可用区级服务，就是为了拆掉这种共享。

冗余的形态决定了故障时系统要做什么动作、影响多少用户。四种形态里，要做动作的那一种最容易出问题：主备要在故障时完成一次平时几乎不做的切换。

## 第 2 章 · 主备：切换是最少练的变更

主备是最常用的冗余形态，也是出问题最多的。原因很简单：它把可用性压在一次切换上，而切换是系统里最少被执行的代码和流程。

### 2.1 有状态服务的主节点选举

部分有状态服务（如主从关系数据库）需要单一的主节点或 leader 来协调工作，所有写入都发往主节点[[2]](https://aws.amazon.com/builders-library/static-stability-using-availability-zones/)。故障时，系统从备用候选中选出新 leader[[2]](https://aws.amazon.com/builders-library/static-stability-using-availability-zones/)，而不是临时启动一个替代节点。因为临时节点可能缺主节点最后一条写入或未做数据回收，拉起后极易出问题；备用候选是提前同步好的副本，切过去就能用。

理想情况下主节点和备选分布在不同的可用区，避免单可用区故障同时失去主和备。有些系统为压低复制延迟把主备放在同一可用区或机柜，遇到可用区级故障就会非常被动。AWS 关系数据库的做法是把主和备选放在不同可用区、新主从预置备选中选出[[2]](https://aws.amazon.com/builders-library/static-stability-using-availability-zones/)：容量在故障前放好，但故障时仍须完成一次切换，风险就集中在这里。

### 2.2 自动故障转移的黑白分明和灰色故障

负载均衡器能自动转移"黑白故障"[[2]](https://aws.amazon.com/builders-library/static-stability-using-availability-zones/)，即节点完全故障、无法响应：健康检查发现实例超时或返回错误码，流量立刻移走[[2]](https://aws.amazon.com/builders-library/static-stability-using-availability-zones/)。

但还有一类"灰色故障"，健康检查看不到：软件 bug 导致响应变慢、返回部分错误或只对特定请求失效，健康检查照样通过，用户体验却已恶化[[2]](https://aws.amazon.com/builders-library/static-stability-using-availability-zones/)。Slack 的分析也指出，不同组件对系统可用性的看法并不一致，这正是灰故障的复杂所在[[4]](https://slack.engineering/slacks-migration-to-a-cellular-architecture/)。灰故障对自动切流威胁极大，因为系统可能根本不触发转移，甚至把流量切错方向。

### 2.3 切换路径的问题

"故障时自动切换"有一个前提：切换路径能用。可切换路径恰恰是平时不走的路：主库每天处理请求，切换的代码、配置变更和人的决策流程，只在故障或演练时才执行一次。一条一年只执行几次的路径，上面的问题不会被日常流量发现，只会在最需要它的时候暴露。

AWS 讲后备策略（fallback）时有一句话同样适用于切换：看起来能保证成功，实际上通常只是提高了成功的概率 [[8]](https://aws.amazon.com/builders-library/avoiding-fallback-in-distributed-systems/)。推论：切换路径平时不执行、未经真实流量检验，选主、改配置、通知客户端新地址的任一步都可能失败。SRE-16 讲怎么把切换练成日常。

### 2.4 主备的 RTO 分解和现实中的陷阱

主备架构的恢复用时（RTO）由四段串联的时间组成，每一段都是关键路径上的瓶颈：

1. **检测故障**：监控发现主节点无响应。检查间隔决定了延迟下限：示意按每 30 秒检查一次，故障发生后最坏要等 30 秒才第一次看到。
2. **判定主已死**：为了不把一次网络抖动当成故障，判定通常要连续失败几次。示意按连续 3 次、每次间隔 5 秒，又是 15 秒。判定越保守，误切越少，切得也越晚。
3. **选主**：从备选里选出新主，确认它的数据足够新，再把新主的身份写到客户端能找到的地方（配置、DNS 或锁服务）。示意按 60 秒。SRE-14 第 9 章讲为什么"谁来判定主已经死了"本身就是最难的一步。
4. **客户端重连**：客户端发现旧连接断了，重新查到新主的地址并连上。示意按 10 秒；如果新地址通过 DNS 发布，客户端缓存的旧记录还会让这一段变长（SRE-13 第 2 章）。

示意合计 30 + 15 + 60 + 10 = 115 秒。这四个数用来说明结构，实际值须靠演练分段计时测出并填进 SRE-11 第 10 章的度量表。

### 2.5 灰色故障让切换不触发

灰色故障对主备同样是威胁。示意：主节点没有完全宕掉，但变得很慢、只能处理一小部分正常流量；健康检查用简单查询照样快速返回，自动切换不触发，业务请求却在堆积报错。此时只能靠用户侧错误率和延迟发现问题，再由人工决定手工切换，额外耗费时间。因此主备检测不能只看"节点活着没有"，还必须看业务指标。

![主备切换的四段时间，每段都要实测](assets/12-multi-active-cells/fig-02.svg)

*来源：本文算例（示意）*

主备把可用性压在四段串联、平时少练的切换上，还可能被灰色故障挡住。多可用区换了一个思路：故障时不切换，所需容量事先放好。

## 第 3 章 · 多可用区：容量事先放好，不靠故障时扩容

多可用区的核心思想叫"静态稳定"，即容量和部署事先准备好，故障时不需要任何编排动作。对比主备的"切换需要时间"，多可用区的"不切换"显著降低了故障时出错的概率。

### 3.1 可用区是逻辑隔离和物理隔离的结合

一个区域（Region）包含多个可用区（Availability Zone, AZ）。每个可用区是逻辑隔离、独立运行的部分[[2]](https://aws.amazon.com/builders-library/static-stability-using-availability-zones/)，物理上隔开有意义的距离以避免闪电、龙卷风、地震等相关灾害[[2]](https://aws.amazon.com/builders-library/static-stability-using-availability-zones/)，同时因处在同一区域内，延迟足够低，可做同步复制和跨可用区负载均衡。设计目标是：故障 AZ 内的任何问题都不影响其他 AZ[[2]](https://aws.amazon.com/builders-library/static-stability-using-availability-zones/)。

### 3.2 静态稳定：三个可用区超配 50%

假设高峰需要 100 单位容量，用三个可用区时计算很直接：

- 假设每个可用区的容量为 C。
- 一个可用区坏了，剩余两个（总容量 2C）要承载高峰 100，即 2C ≥ 100，C ≥ 50。
- 三个可用区总容量 3 × 50 = 150，平时峰值利用率 100 ÷ 150 = 66.7%。
- 超配比例 = (150 − 100) ÷ 100 = 50%。

这就是 AWS 的建议[[2]](https://aws.amazon.com/builders-library/static-stability-using-availability-zones/)：三个可用区超配 50%。推广到 r 个可用区，每区至少放峰值的 1/(r−1)，总超配 1/(r−1)，平时利用率 (r−1)/r（两区超配 100%、三区 50%、四区约 33%）。

![可用区越多，为扛住丢一个要超配的越少](assets/12-multi-active-cells/fig-03.svg)

为什么不依赖故障时扩容？因为扩容需要时间，且在关键时刻往往会失效[[2]](https://aws.amazon.com/builders-library/static-stability-using-availability-zones/)：故障时扩容依赖控制面（申请实例、调度、拉镜像、预热），而单区出事时控制面自身可能受影响，同区其他租户也在抢占容量。在新实例就绪前，剩余可用区如果没有提前超配就会立刻过载。提前放好容量、故障时靠负载均衡直接接管，正是静态稳定的价值。

### 3.3 流量要留在可用区内

多可用区的隔离还需要网络层配合，核心原则是流量停留在本可用区内：数据包尽量在本 AZ 内流转[[2]](https://aws.amazon.com/builders-library/static-stability-using-availability-zones/)，AZ-A 的实例调用本 AZ 服务，出站流量走 AZ-A 自己的 NAT 网关[[2]](https://aws.amazon.com/builders-library/static-stability-using-availability-zones/)。这样单区 NAT 故障只影响本区出站，不连累他区。有状态核心数据（硬状态）则须跨可用区复制（如数据库主从分落不同 AZ）[[2]](https://aws.amazon.com/builders-library/static-stability-using-availability-zones/)，保证单区失效时仍有可用备选。

### 3.4 无状态服务的多可用区例子

无状态服务没有本地状态、实例可水平扩展，多可用区部署最直接：实例跨可用区均衡分布[[2]](https://aws.amazon.com/builders-library/static-stability-using-availability-zones/)。示意：高峰需要 100 个实例，按超配 50% 部署 150 个（每区 50 个）。单区故障时，50 个实例停止响应，健康检查失败后负载均衡器把流量移给另两区的 100 个实例[[2]](https://aws.amazon.com/builders-library/static-stability-using-availability-zones/)，单机负载从 66.7% 升至 100% 刚好扛住，全程无需拉新实例或人工介入。恢复用时只取决于健康检查间隔与失败阈值（SRE-13 第 7 章），省去了主备的选主和重连两段。

### 3.5 多可用区的常见误区

- **误区 1：为省钱把超配降到 25%**。示意：三可用区超配 25%（总容量 125），丢一区剩 83.3，扛 100 峰值会超载 20%（100 ÷ 83.3 = 1.2）。SRE-10 第 4 章讲过，(r−1)/r 是扛住丢一区的水位上限；超配不够时，要么接受峰值丢区过载，要么仅在低峰变更。
- **误区 2：所有依赖都跨可用区**。若业务调用、配置中心全跨 AZ 通信，单区网络抖动会把其他区拖死在网络 IO 上。应让业务流量尽量留在本地 AZ，共享配置中心配本地缓存与快速重试。
- **误区 3：健康检查过简，看不到灰故障**。仅做 ping 无法发现响应变慢或部分报错，应叠加超时检查与业务响应体校验；即便如此仍会漏掉部分灰故障[[2]](https://aws.amazon.com/builders-library/static-stability-using-availability-zones/)，还须配合按可用区拆分的业务指标告警。
- **误区 4：升级不分波**。多可用区升级代码不能全区同时替换，须按可用区逐波推进（如先替 AZ-A 一半、观察无误再扩至另一半和其他 AZ），以限制缺陷波及面（见 SRE-09）。

### 3.6 多可用区与有状态服务的平衡

有状态服务（如数据库）的多可用区部署需要在复制延迟与一致性间取舍：异步复制快但主故障可能丢未复制写入，同步复制强一致但推高写延迟，取决于业务 RPO 要求（接 SRE-11）。

多可用区把故障动作压到只剩"摘除坏实例"，代价是平时多备 1/(r−1) 容量。但它的爆炸半径仍是一个完整可用区，且各区运行同一份代码与配置，一次坏变更可同时波及全部可用区。要把爆炸半径压到可用区之下并隔离同质化故障，需要靠 cell。

## 第 4 章 · cell：把系统切成互不共享的副本

多可用区通过静态稳定解决了容量问题，但留下一个更深层的隐患：所有可用区跑着同一份软件、同一份配置。一个坏版本发布，或一个相关的 bug，可以一次波及所有可用区。cell 架构要解决的正是这个问题。

### 4.1 cell 的定义与隔离目标

cell 的核心理念是不再每个可用区或区域只跑一套栈，而是把服务划分为一组相同、独立的分区，每个分区叫 cell[[3]](https://aws.amazon.com/builders-library/minimizing-correlated-failures-in-distributed-systems/)。"相同"意味着每个 cell 跑完全一样的代码和配置；"独立"意味着 cell 之间除全局路由层外尽可能不共享资源。

这样做的直接好处是限制未预见问题或故障的影响范围[[3]](https://aws.amazon.com/builders-library/minimizing-correlated-failures-in-distributed-systems/)。假设某个服务有内存泄漏导致进程变慢乃至 OOM，在单一栈下影响全部用户，在 cell 架构下只表现为单个 cell 容量下降，其他 cell 照常服务。

2017-02-28 us-east-1 的 S3 事故很早展现了这套思路：一条输错参数的命令移除了过多服务器，index 和 placement 两个子系统都要整体重启，9:37 AM PST 出事，12:26 PM PST 恢复部分 GET、LIST、DELETE，至 1:18 PM PST 完全恢复（PUT 在 1:54 PM PST 恢复）[[9]](https://aws.amazon.com/message/41926/)。AWS 在总结中指出，快速恢复最重要的既有做法之一就是把服务切成称为 cell 的小分区，并将原定当年晚些时候推进的 index 子系统进一步分区提前立即启动[[9]](https://aws.amazon.com/message/41926/)：分区越小，故障范围与重启耗时都跟着缩短。同一份报告也提到工具被改成更慢地移除容量、并在低于最低容量时拒绝执行（见 SRE-09）。

### 4.2 Deployment Stamp：cell 的具体形态

Azure 把 cell 架构的落地形态称为"Deployment Stamp"：每个独立实例（stamp）服务客户和用户的一个子集，且至少部署两个 stamp[[10]](https://learn.microsoft.com/en-us/azure/architecture/patterns/deployment-stamp)，否则仍与单一栈无异。

Stamp 隐式地对数据做了分片[[10]](https://learn.microsoft.com/en-us/azure/architecture/patterns/deployment-stamp)。示意：一个 stamp 服务 1,000 万用户并负责其全部数据，平时不跨 stamp 复制；代价是用户与 stamp 绑定，单 stamp 故障后要么等其恢复，要么做数据迁移（见第 9 章）。多套基础设施副本也会显著推高运维成本[[10]](https://learn.microsoft.com/en-us/azure/architecture/patterns/deployment-stamp)，因此应优先切分故障代价最高的面向用户核心服务（如 Slack 的做法[[4]](https://slack.engineering/slacks-migration-to-a-cellular-architecture/)）。

### 4.3 相关故障来自同质化

分布式系统最常见的相关故障来源是所有服务器跑同一份软件[[3]](https://aws.amazon.com/builders-library/minimizing-correlated-failures-in-distributed-systems/)：一个内存缺陷或死锁可令所有实例同时失效。单一栈无法规避该风险；多可用区可通过引入抖动（jitter，错开检查与建连时机）削弱同步故障[[3]](https://aws.amazon.com/builders-library/minimizing-correlated-failures-in-distributed-systems/)。

cell 架构的根本回应是变更按 cell 分波：先发一个 cell、观察一段时间（下文算例示意按 1 小时）无误后再推下一个，把缺陷锁在首波 cell 内（即 SRE-09 的分波发布，只是边界换成 cell）。同时，运维工具和实践必须感知 cell，避免同时操作多个 cell[[3]](https://aws.amazon.com/builders-library/minimizing-correlated-failures-in-distributed-systems/)，否则集中配置工具一次全量推送就会令隔离失效。

### 4.4 Slack 的 cell 迁移实践

Slack 用 1.5 年把最关键的面向用户服务从单体迁到 cell 架构[[4]](https://slack.engineering/slacks-migration-to-a-cellular-architecture/)。其做法是把每个可用区当作一个 cell：所有服务在所有可用区都有部署，但只与本可用区内服务通信，架构上相当于每个服务变成 N 个按可用区隔离的虚拟服务[[4]](https://slack.engineering/slacks-migration-to-a-cellular-architecture/)。

他们的设计目标是在 5 分钟内从故障可用区移出尽可能多的流量[[4]](https://slack.engineering/slacks-migration-to-a-cellular-architecture/)。因为整条调用链严格限于本区，把入口流量移走就能排空整个可用区；只要还有一个跨区依赖，5 分钟排空就落不了地。代价是单个 cell 爆炸半径约三分之一（比数十上百 cell 粗），换来的是无需重新数据分片的低迁移成本；它主要防可用区故障与灰故障，坏版本同发仍需靠分波发布兜住。

![cell 是一套完整的栈，一次故障只伤一个 cell](assets/12-multi-active-cells/fig-04.svg)

cell 把爆炸半径压到单个单元，前提是单元间不共享状态。但客户端请求必须先经过入口路由才能落进对应 cell，这一共享层必须最薄。

## 第 5 章 · 路由层要最薄

cell 架构的隔离效果取决于单元独立性，但所有流量仍需经路由层分配到正确 cell。

### 5.1 路由层的角色与制约

路由层是所有 cell 共享的组件，不能套用与 cell 相同的隔离策略[[7]](https://docs.aws.amazon.com/wellarchitected/latest/reducing-scope-of-impact-with-cell-based-architecture/cell-routing.html)，一旦出事全站受影响，设计和测试必须格外严格。

路由层的职责就是按租户 ID、用户 ID 或账户 ID 经哈希[[7]](https://docs.aws.amazon.com/wellarchitected/latest/reducing-scope-of-impact-with-cell-based-architecture/cell-routing.html)或一致性哈希[[11]](https://docs.aws.amazon.com/wellarchitected/latest/reducing-scope-of-impact-with-cell-based-architecture/cell-partition.html)定位目标 cell，例如由 API 管理层查租户到 stamp 的映射并动态指向后端 URL[[10]](https://learn.microsoft.com/en-us/azure/architecture/patterns/deployment-stamp)；多区域入口还需配合源组（origin groups）与健康探测分发流量[[10]](https://learn.microsoft.com/en-us/azure/architecture/patterns/deployment-stamp)。

路由层有两条硬要求：尽量简单、可水平扩展且避免复杂业务逻辑；以及一个 cell 不可达时其他 cell 照常工作[[7]](https://docs.aws.amazon.com/wellarchitected/latest/reducing-scope-of-impact-with-cell-based-architecture/cell-routing.html)。某个 cell 选主卡死时，路由层必须快速失败而不能耗尽自身连接或线程，SRE-15 的超时与舱壁在这里是硬约束。

### 5.2 分区键的选择与跨 cell 通信

路由的核心是选分区键，它必须贴合业务天然粒度以减少跨单元交互[[11]](https://docs.aws.amazon.com/wellarchitected/latest/reducing-scope-of-impact-with-cell-based-architecture/cell-partition.html)。示意：SaaS 应用按客户 ID 将 1,000 个客户分到 10 个 cell，每 cell 100 户，单 cell 故障仅影响 10% 客户。

遇到大客户（如单 cell 设计容量 50 万 QPS，某大客户峰值 100 万 QPS）时，AWS 建议加第二个分区维度（如客户 ID + 分片编号）将其分摊到两个 cell，避免压垮同 cell 邻居，代价是该客户全局查询跨两 cell 且需独占对应容量[[11]](https://docs.aws.amazon.com/wellarchitected/latest/reducing-scope-of-impact-with-cell-based-architecture/cell-partition.html)。

跨 cell 操作（如管理员查多户汇总）应回到路由层中转，绝不让 cell 直接互调[[11]](https://docs.aws.amazon.com/wellarchitected/latest/reducing-scope-of-impact-with-cell-based-architecture/cell-partition.html)，否则 cell-2 故障会直接拖死 cell-1；经路由层中转可在 cell-2 不可达时退化为返回部分结果。同时，租户到 cell 的映射数据要少且变化慢：控制面更新映射、数据面查表转发，即便映射控制面暂时不可用，数据面也能靠本地缓存旧映射照常工作（静态稳定在路由层的体现，SRE-13 再述）。

### 5.3 部署编排

多 cell 部署须保证最终配置一致，通常通过发布工具按 stamp 编排分波[[10]](https://learn.microsoft.com/en-us/azure/architecture/patterns/deployment-stamp)（示意先推 cell-1 观察 1 小时再推 cell-2），顺序宜固定为先放流量小、客户不敏感的 cell，最后放大客户 cell。在地理分散的 geode 架构（第 7 章）中更要防止发布结束后残留版本漂移，否则接流时会出现未经验证的组合[[5]](https://learn.microsoft.com/en-us/azure/architecture/patterns/geodes)。

![路由层是所有 cell 共享的入口层](assets/12-multi-active-cells/fig-05.svg)

路由层定下后，接下来的问题是 cell 切多大、切多少个。

## 第 6 章 · cell 的大小、数量与 shuffle sharding

cell 的隔离效果取决于单 cell 大小与 cell 总数两个相互制约的参数。

### 6.1 cell 大小的三股力量

cell 大小须受限定且各处保持一致[[12]](https://docs.aws.amazon.com/wellarchitected/latest/reducing-scope-of-impact-with-cell-based-architecture/cell-sizing.html)，这样爆炸半径和告警阈值才能统一预测。选型受三股力量拉扯：

- **大到能放下最大单个工作负载**[[12]](https://docs.aws.amazon.com/wellarchitected/latest/reducing-scope-of-impact-with-cell-based-architecture/cell-sizing.html)：否则必须拆分第二分区维度、推高路由与数据复杂度。
- **小到能按满规模压测**：拿单个 cell 按真实满载压测即可测出所有 cell 上限，cell 过大则难以常态化压测演练（见 SRE-10）。
- **大到具备规模效益**：每个 cell 都有路由项、监控面板、告警与发布观察等固定开销，过小会抬高开销占比、压低资源利用率。

客户体量悬殊时，常见做法是给大客户独立 cell、其余客户共用标准尺寸 cell。爆炸半径与副本数成反比：10 个 cell 单故障影响 10%，100 个影响 1%，但副本管理量也涨 10 倍[[12]](https://docs.aws.amazon.com/wellarchitected/latest/reducing-scope-of-impact-with-cell-based-architecture/cell-sizing.html)。发布时长也随之增长：示意每波观察 1 小时，逐个发布 50 个 cell 要 50 小时；改为 1、2、4、8……指数扩波，50 个 cell 只需 6 波（6 小时），代价是后波一次动的 cell 多，前几波监控必须足够灵敏。

### 6.2 shuffle sharding：比普通分片更细的隔离

cell 防的是基础设施与版本故障，但单个客户自身的"毒请求"或 DDoS 仍可能打垮同片邻居。普通分片把 8 个 worker 分成 4 片（每片 2 个），一个坏客户拖垮同片 25% 用户。

shuffle sharding 不再固定分片，而是为每个客户挑两个 worker 组成虚拟分片[[13]](https://aws.amazon.com/builders-library/workload-isolation-using-shuffle-sharding/)：8 个 worker 有 C(8,2) = 28 种组合[[13]](https://aws.amazon.com/builders-library/workload-isolation-using-shuffle-sharding/)，均匀分配下与坏客户完全撞在同一对 worker 上的仅占 1/28（约 3.6%）；只共享 1 个 worker 的客户在客户端重试另一 worker 时可完全无感。worker 一台没加，影响面就缩为普通分片的约七分之一（前提是分配均匀且客户端会换节点重试）。

Route 53 将该思路放大到 DNS：把容量组织为 2,048 个虚拟名字服务器，每个客户域分 4 个，C(2048,4) 约 7,300 亿种组合，并约束任意两域共享不超过 2 个，使单域遭 DDoS 时其余客户域不受波及[[13]](https://aws.amazon.com/builders-library/workload-isolation-using-shuffle-sharding/)。

### 6.3 cell 大小选择的结论

综上，cell 大小的下限由最大单个客户决定，上限由可接受的爆炸半径与满规模演练可行性决定；叠加 shuffle sharding 后，即便单 cell 承载 5% 客户，也能把单个坏客户的影响压到极低。

![shuffle sharding 让一个坏客户只拖累 3.6% 的客户](assets/12-multi-active-cells/fig-06.svg)

可用区隔离、cell 与 shuffle sharding 解决了单区域内"一次坏多少"；一旦跨区域部署、多地都能写数据，数据写在哪里就成了多活的核心难题。

## 第 7 章 · 多活先问数据写在哪里

前几章的多可用区和 cell 有个共同点：同一条数据只在一个地方被写。多可用区里写都落在同一个主库，cell 里写都落在这个用户所属的 cell，故障时把流量挪走，数据的归属不变。多活改的正是这一点：多个区域都能接收对同一份数据的修改，于是复制延迟、并发写和冲突都成了要正面回答的问题。

### 7.1 Geode 与 Stamp 的区别

部署 Geode 的做法是把后端服务部署到一组地理节点，每个节点都能服务任意客户的任意请求[[5]](https://learn.microsoft.com/en-us/azure/architecture/patterns/geodes)。与第 4 章的 Deployment Stamp 不同，Stamp 只服务分配给它的那部分用户[[5]](https://learn.microsoft.com/en-us/azure/architecture/patterns/geodes)，而 Geode 对数据有不同的要求：每个 Geode 都能处理相同的操作，数据层要配置在最终一致性范围内[[5]](https://learn.microsoft.com/en-us/azure/architecture/patterns/geodes)。

具体来说，Stamp 是按租户分片的。示意：系统有 10 万个客户，分成 20 个 Stamp，每个 Stamp 只服务某个客户 ID 范围（比如 ID 1–5000），这样客户的所有数据都在一个 Stamp 内，该 Stamp 故障就只影响它对应的客户。而 Geode 不做分片，所有 Geode 都存有所有客户的所有数据，用户的请求可以路由到任何地理位置。这个设计的好处是故障时可以把任何地区的流量切到另一个地区，不受租户分配的限制；坏处是每个 Geode 都要维护全量数据。

应用要为此付出代价。Geode 架构中应用必须处理复制延迟和并发写，尤其是请求在地理节点间迁移时[[5]](https://learn.microsoft.com/en-us/azure/architecture/patterns/geodes)。示意：一个用户的请求先到达美国东部的 geode，改了用户名，复制到欧洲要 1 秒。如果这个用户的下一个请求因为某种原因路由到欧洲 Geode，可能会读到改名前的数据，导致用户界面上看到旧用户名。或者同一时刻两个请求分别在东西海岸修改用户的个人资料，冲突了该怎么办。

### 7.2 多活的位置与副本选择

多活要处理的第一个选择：在哪里写。按要扛住的区域故障数选择 Geode 的数量和位置[[5]](https://learn.microsoft.com/en-us/azure/architecture/patterns/geodes)。Dynamo 论文列的数据中心故障原因是断电、冷却故障、网络故障和自然灾害[[6]](https://www.allthingsdistributed.com/files/amazon-dynamo-sosp2007.pdf)，跨多个数据中心复制副本，才能在整个数据中心故障时不丢数据[[6]](https://www.allthingsdistributed.com/files/amazon-dynamo-sosp2007.pdf)。可用区之间已经隔开了一段物理距离，区域之间隔得更远，能防的还多一类：区域级的控制面、配置和软件问题。

数量可以用第 3 章的静态稳定算一遍：要扛住一个区域掉线，剩下的区域要能接住全部流量。两个区域时每个都要按 100% 峰值备容量，总容量 200%；三个区域时每个按 50%，总容量 150%。区域再多，冗余比例继续下降，但每多一个区域，复制的链路、可能并发写同一条数据的地方都多一个，第 8 章算的冲突概率也跟着涨。

选哪几个区域，Azure 列了四个因素：延迟、数据驻留、服务可用性和恢复需求[[5]](https://learn.microsoft.com/en-us/azure/architecture/patterns/geodes)。延迟由用户分布定，主要用户群离哪个区域近，就该在哪里有写入能力；数据驻留是法律约束，有些数据只能留在特定的法域，这类数据天然只有一个归属区域，走不了多处写。

服务可用性指的是要用的云服务在这个区域有没有、配额够不够，新区域常常缺某些托管服务；恢复需求要回到 SRE-11 定的 RTO/RPO，目标越紧，备用区域离主区域越不能远到复制延迟吃掉 RPO。第 10 章会把这些按区域列进度量表。

摆放上有一条硬规矩：计算要和它处理的区域数据副本放在一起[[5]](https://learn.microsoft.com/en-us/azure/architecture/patterns/geodes)。计算在亚洲、它读的副本在欧洲，每次读都是一次跨洲往返，geode 的延迟优势就没了。

成本上，Azure 建议考虑按用量计费的计算，减少负载在 geode 之间转移时的闲置容量[[5]](https://learn.microsoft.com/en-us/azure/architecture/patterns/geodes)。这和第 3 章「容量事先放好」有张力：按用量计费的计算能扩上去的前提是扩容那一刻控制面可用，区域故障时这一点恰恰不一定成立，所以关键路径上的那部分容量还是要事先放好。

全局路由按策略和健康检查分发请求到各 Geode[[5]](https://learn.microsoft.com/en-us/azure/architecture/patterns/geodes)。常见的策略有地理位置路由（送到最近的区域）、权重路由（按比例分）、故障转移路由（优先某个区域，故障时转到备选），SRE-13 会逐层讲它们各自多久生效。

### 7.3 托管的多活数据库

托管的多区域数据库可以按写入方式分成两类。第一类是异步复制、多处可写。DynamoDB 全局表是一个完全托管的多区域多活数据库[[14]](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/GlobalTables.html)，任何副本都可读写[[14]](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/GlobalTables.html)。它支持两种一致性模式：多区域最终一致性和多区域强一致性[[14]](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/GlobalTables.html)。默认的多区域最终一致模式下异步复制，并发写用最后写者胜（LWW）解决[[14]](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/GlobalTables.html)。

Azure Cosmos DB 每个区域都可读写[[15]](https://learn.microsoft.com/en-us/azure/cosmos-db/distribute-data-globally)，数据透明地复制到关联的所有区域[[15]](https://learn.microsoft.com/en-us/azure/cosmos-db/distribute-data-globally)。多区域写时也是异步复制[[5]](https://learn.microsoft.com/en-us/azure/architecture/patterns/geodes)。厂商宣称的读写可用性是 99.999%[[15]](https://learn.microsoft.com/en-us/azure/cosmos-db/distribute-data-globally)（相当于每年 5.26 分钟不可用），p99 读写延迟低于 10 毫秒[[15]](https://learn.microsoft.com/en-us/azure/cosmos-db/distribute-data-globally)，这两个数字是厂商口径，算的是数据库自己，不包括应用怎么处理冲突。

Apache Cassandra 也属于这一类，它是完整的多主复制[[16]](https://cassandra.apache.org/doc/latest/cassandra/architecture/overview.html)，用 keyspace 指定跨数据中心的复制策略[[16]](https://cassandra.apache.org/doc/latest/cassandra/architecture/overview.html)。

第二类用共识协议跨区域同步写，没有冲突可解决，代价是每次写都要等多数派确认，跨区域时就是跨区域的往返延迟。Google Cloud Spanner 的多区域配置把数据库复制到多个区域的多个 zone[[17]](https://docs.cloud.google.com/spanner/docs/instance-configurations)；CockroachDB 用「生存目标」定义能同时扛住几处故障[[18]](https://www.cockroachlabs.com/docs/stable/multiregion-overview.html)，用表的 locality 决定数据优化在哪里读写[[18]](https://www.cockroachlabs.com/docs/stable/multiregion-overview.html)；DynamoDB 全局表的多区域强一致模式也属于这一类。

两类的权衡不同：第一类付的是一致性，并发写会被 LWW 覆盖掉一个；第二类付的是写延迟，以及多数派不可达时写不进去。选型时先问业务能接受哪一种代价，再看厂商的功能表。复制协议本身的细节放到 SRE-14。

![多活数据库的两条路：避免冲突，或显式解决冲突](assets/12-multi-active-cells/fig-07.svg)

### 7.4 两条路：避免冲突或显式解决

多活的策略可以归为两类。第一条路是避免冲突：每条数据有一个归属的地区或 cell，写只发到归属地，该地区处理写后异步复制到其他地区（单元内自包含）。这样写在地理上是序列化的，不会有冲突。比如用户 A 的个人资料归属欧洲，所有对 A 的修改都发到欧洲；欧洲处理后再复制到东北亚。这要求系统路由层知道每条数据的归属地，增加了应用的复杂度，但保证了一致性。

第二条路是接受冲突并显式解决：所有地区都能写同一条数据，当两处并发修改时用规则（如最后写者胜）解决。好处是用户可以在任何地区修改，不受地理位置限制；坏处是系统要能处理版本冲突。比如一个用户在两个区域几乎同时改了用户名，系统要么用时间戳决出哪个改动生效，要么让应用层决定怎么合并。

两条路各有成本。第一条路增加了应用的复杂度和延迟（所有写都要回源地），适合数据的访问模式已知、能明确分配归属地的场景（如用户数据按地理位置分配）。第二条路则需要应用处理不一致和冲突，适合数据的修改频率不高、能容忍短暂不一致的场景（如配置、偏好）。

库的能力不决定走哪条路。用 DynamoDB 全局表或 Cosmos DB 多区域写，也可以走第一条路：应用保证同一条数据只在归属区域写，其他区域只读，库里的 LWW 就永远不会被触发。反过来，选了强一致的库也可以在应用层允许离线编辑再合并。所以要先按数据类别定走哪条路，再选库。

度量表因此要多一列：每类数据写在哪里、冲突怎么处理。区域故障时能不能切走、切走会不会丢写，都取决于这一列。


## 第 8 章 · 写冲突：要么避免，要么显式解决

选了允许多处写，系统就要有办法处理冲突。要回答两个问题：冲突有多常见，有哪些解决方法。

### 8.1 Dynamo 的做法：写永不拒绝，冲突推到读

Amazon 的 Dynamo 是第二条路的典型：为了让写永不被拒绝，把冲突解决的复杂度推到读[[6]](https://www.allthingsdistributed.com/files/amazon-dynamo-sosp2007.pdf)。分布式系统里，Dynamo 在网络分区期间继续允许读写，之后通过冲突解决机制修复不一致[[6]](https://www.allthingsdistributed.com/files/amazon-dynamo-sosp2007.pdf)。向量时钟记录版本间的因果关系[[6]](https://www.allthingsdistributed.com/files/amazon-dynamo-sosp2007.pdf)，这样系统能区分出"两个版本有先后关系"还是"两个版本是并发的"。

Dynamo 用两个技术处理故障时的可用性。一是松散法定人数（sloppy quorum）：不坚持严格的法定人数，而是对偏好列表中的前 N 个健康节点读写，它们可能不是顺着一致性哈希环遇到的前 N 个节点[[6]](https://www.allthingsdistributed.com/files/amazon-dynamo-sosp2007.pdf)。二是提示切换（hinted handoff）：临时故障不导致读写失败[[6]](https://www.allthingsdistributed.com/files/amazon-dynamo-sosp2007.pdf)。反熵用 Merkle 树进行，快速检测副本间的不一致[[6]](https://www.allthingsdistributed.com/files/amazon-dynamo-sosp2007.pdf)。读请求等待 R 个响应，可从偏好列表前 N 个可达节点选取[[6]](https://www.allthingsdistributed.com/files/amazon-dynamo-sosp2007.pdf)。

### 8.2 冲突的解决规则

冲突解决分两个层次。存储层只能用简单规则，比如最后写者胜[[6]](https://www.allthingsdistributed.com/files/amazon-dynamo-sosp2007.pdf)。LWW 比较两个写的时间戳，取较晚的那个。示意：10:00:01 东京改了一个商品的价格，10:00:02 伦敦改了同一个字段，系统留伦敦的写。规则简单，但它依赖两个区域的时钟可比，时钟偏差比两次写的间隔还大时，「较晚」的判断就是错的。

应用层可设计更复杂的规则，比如购物车系统可以合并版本而非简单覆盖[[6]](https://www.allthingsdistributed.com/files/amazon-dynamo-sosp2007.pdf)。如果用户在东京加了一件商品，在伦敦又加了另一件，冲突时系统合并两个版本，保留两件。这要求应用对数据结构的语义有理解，而不是通用的存储层能做到的。

LWW 会悄悄丢掉一个写。对用户偏好这样的数据影响不大，用户发现了重设一次就行；对计数和余额就会算错。示意：余额 100，东京扣 50 写入 50，复制还没到伦敦，伦敦同时扣 30 写入 70。LWW 留下时间戳较晚的 70，正确的余额应该是 20，东京那笔 50 的扣款就这么没了，没有任何报错。数据库按设计工作，错在把余额这类数据放上了 LWW。

### 8.3 冲突有多常见

冲突的概率取决于三个因素：复制延迟、写入频率和键的热度。用示意数字算一下：两个区域、复制延迟 1 秒，单个键在每个区域每秒写入 0.001、0.01 或 0.1 次。用泊松过程模型，另一区域在延迟窗口内也写同一键的概率是 P = 1 − e^(−λL)，其中 λ 是写入率，L 是延迟窗口。

这个概率是「东京的一次写撞上伦敦在延迟窗口内同一个键的写」的概率，乘上东京每小时的写次数，就是按单向（东京侧写入撞上伦敦尚未同步的写入）计每小时撞几次；若把两区对称的双向冲突都合计，每小时冲突次数翻倍、平均间隔减半。

| 每区域写入率 | 每小时写次数 | 单次写的冲突概率 | 每小时冲突次数 | 平均多久撞一次 |
|---|---|---|---|---|
| 0.001/s | 3.6 | 0.10% | 0.0036 | 约 278 小时 |
| 0.01/s | 36 | 1.00% | 0.36 | 约 2.8 小时 |
| 0.1/s | 360 | 9.52% | 34 | 约 1.8 分钟 |

冷键大约 11 天才撞一次，在测试里几乎看不到；写入率高 100 倍的热键，不到两分钟就撞一次。冲突概率随写入率近似线性增长，冲突次数则随写入率的平方增长，因为撞的概率和被撞的次数都在涨。

所以 LWW 在上线初期常常看起来没问题：大部分键都是冷的，冲突稀少到发现不了。一旦某个键变热，比如一个大客户的配置、一个促销商品的库存，冲突就从「几乎没有」跳到「每分钟都有」。复制延迟是另一个乘数：延迟从 1 秒涨到 10 秒，同样写入率下的冲突概率也近似涨 10 倍，而复制延迟恰恰在区域故障、链路拥塞时最长。

![复制延迟 1 秒时，热点键的冲突概率接近 10%](assets/12-multi-active-cells/fig-08.svg)

### 8.4 会话一致性的权衡

冲突之外，还有一类更常见的问题：用户读不到自己刚写的东西。比如用户在东京改了昵称，下一个请求被路由到伦敦，页面上显示的还是旧昵称。保证一个会话里读得到自己的写，叫会话一致性。Azure Cosmos DB 的会话一致性做法是把会话令牌交给客户端，请求在地理节点间转移时仍能读到自己的写[[5]](https://learn.microsoft.com/en-us/azure/architecture/patterns/geodes)。

令牌记录的是这个会话已经写到哪个位置，后续读带着它，服务端据此保证不返回比它更旧的数据。代价落在应用上：客户端要保存并回传令牌，跨区域路由时令牌要跟着走；本地副本还没追上令牌时，这次读要么等，要么转去别处，延迟就上去了。会话一致性只管同一个会话，两个用户之间、同一用户的两台设备之间看到的顺序，它不保证。

### 8.5 什么时候相信保证

选多活数据库时，CAP 和 BASE 是常见的讨论框架：CAP 说分布式系统不能同时拥有一致性、可用性和分区容错[[19]](https://sre.google/sre-book/managing-critical-state/)，BASE 讲基本可用、软状态和最终一致[[19]](https://sre.google/sre-book/managing-critical-state/)。框架说明了取舍的方向，一个具体实现在分区时到底保住了什么，要靠测出来。

Jepsen 2013 年测 Kafka 0.8 预发布版是个例子。Kafka 的 leader 维护一个同步副本集，里面是追上了 leader 日志并在确认新写入的节点[[20]](https://aphyr.com/posts/293-jepsen-kafka)；当时的文档说 f 个节点能容忍 f−1 个故障[[20]](https://aphyr.com/posts/293-jepsen-kafka)。测试里同步副本集缩到只剩 leader，leader 再被隔离，整轮测试确认过的写入丢了一半多（987 条丢 520 条，即分区期间确认过的写入全部丢失）[[20]](https://aphyr.com/posts/293-jepsen-kafka)。每一步都符合文档描述的机制，合起来就违反了「已确认的写不丢」这个大家默认的保证。

SRE-14 会讲更多这类测试，包括 etcd 和 Redis。对多活系统，度量表里写的「能扛区域故障」要有一次演练记录撑着，SRE-16 讲怎么做。

走第二条路，就要为每类数据写下冲突规则，并估出热点键的冲突频率；做不到，这类数据就该退回第一条路，只在归属区域写。剩下的问题是已有系统怎么从主备一步步走到这里。


## 第 9 章 · 从主备迁到 cell：一步一步来

已有系统怎么从主备一步步迁过去，Slack 公开的迁移经验是很好的参照。

### 9.1 Slack 的迁移时间轴

Slack 用 1.5 年把最关键的面向用户的服务迁到 cell 架构[[4]](https://slack.engineering/slacks-migration-to-a-cellular-architecture/)，目标是 5 分钟内从故障可用区移除尽可能多的流量[[4]](https://slack.engineering/slacks-migration-to-a-cellular-architecture/)。他们定的另一条设计目标是排流和恢复都要渐进[[4]](https://slack.engineering/slacks-migration-to-a-cellular-architecture/)：恢复一个可用区时，可以只先放 1% 的流量进去，看它是不是真的好了[[4]](https://slack.engineering/slacks-migration-to-a-cellular-architecture/)。

第一步是让服务只在本可用区内通信。所有服务在所有可用区都有，但每个服务仅与其可用区内的服务通信[[4]](https://slack.engineering/slacks-migration-to-a-cellular-architecture/)；在可用区层面看，每个服务表现为 N 个虚拟服务，每个可用区一个[[4]](https://slack.engineering/slacks-migration-to-a-cellular-architecture/)。第二步是实现可用区排流。Slack 的实现里，排流指令通过控制面传播只要秒级，Envoy 负载均衡器收到后立即应用新权重[[4]](https://slack.engineering/slacks-migration-to-a-cellular-architecture/)。什么时候排流，他们没有交给自动判定：灰故障下各组件对系统是否可用的看法不一致，他们选择让人来判断[[4]](https://slack.engineering/slacks-migration-to-a-cellular-architecture/)，机器负责让判断之后的动作足够快。

### 9.2 迁移顺序的建议

从主备走向 cell 有四个递进的步骤，每一步都能独立验收，每一步都能回退。下面的顺序是按 AWS 和 Slack 公开的做法整理的建议，后一步依赖前一步，跳过一步，前一步该暴露的问题会在后一步以更难排查的形式出现。

第一步：无状态服务按可用区隔离。把无状态的前端、API 服务按可用区分布，每个可用区内的副本只服务本可用区的流量。这一步成本低、风险小，已有的健康检查和负载均衡器就能支持。容易漏的是网络出口：AWS 把 NAT 网关做成可用区级的资源，每个可用区单独配一份[[2]](https://aws.amazon.com/builders-library/static-stability-using-availability-zones/)，就是为了不让一个可用区的出口故障拖累别的可用区。服务发现和负载均衡也要能感知可用区，默认优先本区。

第二步：改造运维工具，让工具感知 cell。发布工具、扩缩容工具、集中式配置推送都要改成按 cell 操作，不同时动多个 cell[[3]](https://aws.amazon.com/builders-library/minimizing-correlated-failures-in-distributed-systems/)。这一步容易踩坑：中央式的配置系统推一次就到了所有实例，这时要加一层"分波"的逻辑，让配置按 cell 逐波推送。这一步检验发布流程能不能让每个 cell 分开发布，不出现所有 cell 同时更新。

第三步：数据按分区键切分。把有状态数据（缓存、队列、小规模数据库）按分区键分散到各个 cell，每个 cell 管理数据的一个分片。这一步需要应用改动：路由层要知道某个用户 / 订单 / 商品的数据在哪个 cell，查询时才能转向正确的 cell。如果数据库做了分片，这一步会相对容易；如果是单库多副本架构，要先拆成分片。

第四步：跨区域多活。在前三步的基础上，让不同区域的 cell 能互相复制数据，业务逻辑处理多区域的读写。这一步要求数据库支持多区域复制（比如 DynamoDB Global Tables），应用要能处理复制延迟和冲突。这是第 7、8 章讲的内容，这里只是落地。

### 9.3 每一步的验收

每一步做完，都要有验收标准。这些验收标准最后会写进第 10 章的度量表。

第一步验收：测试一个可用区的故障转移，计时从流量开始转移到大部分流量都转向其他可用区需要多长。比如对一个可用区发起排流，从下指令到 95% 的流量离开这个可用区，记下实测用时（示意：2 分钟 30 秒），之后每次演练都和它比。用时变长，说明有新的跨可用区调用或者没接入排流的服务，要去查。

第二步验收：发布一个变更，检查是否按 cell 分波。最常见的问题是发布工具虽然理论上支持分波，但某个环节（比如配置推送、缓存清理）仍然是一次全量操作。监控每个 cell 的错误率变化，确保一个 cell 有问题不影响其他 cell。如果发现所有 cell 的错误率同时上升，说明有共享依赖没有按 cell 操作。

第三步验收：模拟一个 cell 故障（比如数据库连接池耗尽），检查其他 cell 的错误率是否保持。如果其他 cell 的错误率也跟着上升，说明数据访问有跨 cell 的依赖。比如所有 cell 都去查全局的用户表，该表故障就所有 cell 都受影响。这时要改数据分布，让用户表也按 cell 分片，或者给每个 cell 一份只读副本。

第四步验收：演练一次区域疏散，检查流量切走后，接收区域的延迟、错误率和 p99 能否回到 SLO 内，并核对第 8 章的冲突规则在切流期间是否生效。接收区域的 p99 一直下不来，多半是事先放的容量不够，或者热点数据集中到了少数区域。

每一步都要能单独验收。这样做的好处是：迁移时一步一步来，每一步都验证成功后再进下一步；如果某一步出问题，只需要回退这一步，不影响前面的工作。比如第三步的数据分片出问题了，可以先把第三步回退，仍然保持第一、二步的收益（可用区隔离和工具感知）。

![从主备到 cell：四步，每步都能单独验收](assets/12-multi-active-cells/fig-09.svg)

迁移走完一步，度量表里就多一行实测：排流用了多久，一个 cell 坏时别的 cell 是否受影响，区域疏散后接收方是否扛住。规划里写的是目标形态，这些实测才说明现在走到了哪一步。

## 第 10 章 · 每个 cell 和区域一行：容量、爆炸半径和切换实测

前九章每一章都留下了一个要回答的数：丢一个单元后剩下的利用率是多少，一个单元坏了伤到多少用户，排流要多久，发布按什么边界分波，哪些东西是所有单元共享的。这些数散在设计文档里时，没人能一眼看出系统现在扛得住什么；把它们收进一张表，每个单元一行，才能和 SRE-11 定的目标对上。

### 10.1 一张表，每个单元一行

表的列直接来自前面各章：

| 列 | 回答的问题 | 出自 |
|---|---|---|
| 单元 | 可用区、cell 或区域的名字 | 第 1 章 |
| 承载比例 | 这个单元坏了，多少用户受影响 | 第 4、6 章 |
| 平时峰值利用率 | 事先放了多少余量 | 第 3 章 |
| 丢一个后的利用率 | 余量够不够接住 | 第 3 章 |
| 上次排流实测 | 切走要多久，什么时候测的 | 第 2、9 章 |
| 发布分波边界 | 坏版本最多伤几个单元 | 第 4、6 章 |
| 共享依赖 | 哪些东西坏了会同时伤到所有单元 | 第 5 章 |

下面是一张示意的表，系统在一个区域里有三个可用区，按可用区做了隔离，用户又分到 10 个 cell：

| 单元 | 承载比例 | 平时峰值利用率 | 丢一个后 | 上次排流实测 | 分波边界 | 备注 |
|---|---|---|---|---|---|---|
| az-a / az-b / az-c | 各 33.3% | 66.7% | 100% | 2 分 30 秒，上季度 | 按可用区 | 按 50% 超配 |
| cell-01 … cell-10 | 各 10% | 70% | 不迁移：10% 用户受影响 | 未演练 | 按 cell，1-2-4-8 | 用户和数据绑定在 cell |
| 共享：路由层 | 100% | 40% | — | — | 单独发布 | 只查表转发 |
| 共享：认证服务 | 100% | 55% | — | 未演练 | 和 cell 一起发 | 爆炸半径 100% |

可用区那一行是第 3 章的算式：三个可用区按 AWS 的做法超配 50%[[2]](https://aws.amazon.com/builders-library/static-stability-using-availability-zones/)，每个可用区按峰值的 50% 备容量，平时峰值利用率 66.7%，丢一个后剩下两个正好 100%。这一行说明了代价，平时三分之一的容量空着，换来的是故障后不用扩容；也说明了边界，丢一个后已经是满载，没有余量再接一个突发。

cell 那一行的「丢一个后」写的是「不迁移」，因为 cell 里的用户和数据是绑在一起的，cell 坏了，它的用户等它恢复，其他 cell 不受影响，表里写的是爆炸半径 10%。如果某类 cell 是无状态的、用户可以重新分配，这一列就改写成利用率：平时 70%，丢一个后剩下 9 个接全部流量，变成 70% × 10/9 ≈ 77.8%。两种写法不能混在一行里。

### 10.2 共享依赖单独成行

表里最容易漏的是最后两行。系统分了 10 个 cell，口头上会说「爆炸半径 10%」，可认证服务只有一套，它坏了，10 个 cell 的用户都登录不了，这一次的爆炸半径是 100%。AWS 要求运维工具和实践感知 cell、不同时动多个 cell[[3]](https://aws.amazon.com/builders-library/minimizing-correlated-failures-in-distributed-systems/)，表里的共享依赖就是这条要求的反面清单：每一行都是一个能同时动到所有 cell 的东西。

共享依赖不一定都能消掉。路由层按定义就是共享的[[7]](https://docs.aws.amazon.com/wellarchitected/latest/reducing-scope-of-impact-with-cell-based-architecture/cell-routing.html)，能做的是让它最薄；认证这类服务可以改成每个 cell 一份，或者让 cell 缓存验证结果、认证服务短时不可用时照常放行已登录用户。改不了的，就在表里写清楚它的爆炸半径和上次演练日期，至少让它的风险是看得见的。示意表里认证服务「和 cell 一起发」也是一个要改的信号：它的发布同时影响所有 cell，应该单独分波。

### 10.3 实测列写日期，演练后替换

「上次排流实测」这一列只填演练或真实故障测到的数，并写上日期。Slack 的设计目标是 5 分钟内从故障可用区移走尽可能多的流量[[4]](https://slack.engineering/slacks-migration-to-a-cellular-architecture/)，这类目标写在设计里，表里要放的是最近一次测到的数。两者之间的差距就是要排期处理的工作；只有目标、没有实测，这一格写「未演练」，不要写目标值。

实测用时可以直接接到 SRE-02 的错误预算上。示意：SLO 为每年 99.99%，预算 52.56 分钟。一次可用区排流用 2 分 30 秒，期间三分之一的用户失败，折合约 0.83 分钟的全量不可用，一年的预算够这样来 63 次；如果是只有一套的认证服务坏 2 分 30 秒，折合 2.5 分钟，一年只够 21 次。同样的时长，爆炸半径差三倍，预算就差三倍，这就是把爆炸半径和实测用时放在同一行的原因。

### 10.4 什么时候改这张表

三种情况要立刻改：加了或拆了单元，改了某个共享依赖的隔离方式，做完一次演练或经历了一次真实切换。此外每个季度对一遍：平时峰值利用率用监控数据核对，丢一个后的利用率按新的峰值重算，排流实测超过一个季度没更新的标成过期。

粒度上守一条规矩：每个单元一行，不合并。10 个 cell 合成一行「平均利用率 70%」，看不出哪个 cell 已经到了 85%，也看不出哪个 cell 偷偷多了一个共享依赖。第 6 章说过 cell 的尺寸要保持一致[[12]](https://docs.aws.amazon.com/wellarchitected/latest/reducing-scope-of-impact-with-cell-based-architecture/cell-sizing.html)，表里各 cell 的利用率差得远，本身就说明分配出了问题。

![架构度量表按单元列，共享依赖单独一行](assets/12-multi-active-cells/fig-10.svg)

这张表不替你选架构，它让每个架构选择的代价和边界看得见：多可用区那行写着平时空三分之一、故障后满载；cell 那行写着爆炸半径 10%、还没演练过；共享依赖那几行写着哪里还是 100%。填不上的格子就是下一步的工作。

## 第 11 章 · 反模式与边界

| 反模式 | 现象 | 原因 | 改法 |
|---|---|---|---|
| 主备从不演练切换 | 故障时切换失败或超时 | 切换是系统里最少走的代码路径[[8]](https://aws.amazon.com/builders-library/avoiding-fallback-in-distributed-systems/) | 定期演练；记录每次实测用时；按实测值而不是设计值去对 RTO |
| 故障时才扩容 | 故障后系统过载，恢复慢甚至二次故障 | 依赖故障发生时的反应式扩容，而不是事先放好[[2]](https://aws.amazon.com/builders-library/static-stability-using-availability-zones/) | 提前规划容量，每个可用区按峰值的 1/(r−1) 预留资源（平时峰值利用率不超过 (r−1)/r，三个可用区即超配 50%[[2]](https://aws.amazon.com/builders-library/static-stability-using-availability-zones/)） |
| 健康检查当成灰故障的防线 | 部分请求失败，负载均衡器照常转发 | 软件 bug 这类灰故障，负载均衡器的健康检查看不到[[2]](https://aws.amazon.com/builders-library/static-stability-using-availability-zones/) | 用 cell 把未预见的故障限制在一个 cell 内[[3]](https://aws.amazon.com/builders-library/minimizing-correlated-failures-in-distributed-systems/)；用户侧的错误率和延迟做排流判断，像 Slack 那样由人判断、由工具快速执行[[4]](https://slack.engineering/slacks-migration-to-a-cellular-architecture/) |
| cell 之间共享数据库或配置 | 一个 cell 的故障连累所有 cell | 共享的东西坏了，所有 cell 一起坏 | 把配置做成 cell 本地的或无状态的；数据库要按 cell 分片或异步复制到本地副本[[3]](https://aws.amazon.com/builders-library/minimizing-correlated-failures-in-distributed-systems/) |
| 运维工具一次动多个 cell | 一个小的部署变更或配置调试把多个 cell 打坏 | 工具没有感知 cell，或者人员操作没有纪律[[3]](https://aws.amazon.com/builders-library/minimizing-correlated-failures-in-distributed-systems/) | 运维工具改造成按 cell 操作；部署和配置变更走自动化流程，每次限定范围[[3]](https://aws.amazon.com/builders-library/minimizing-correlated-failures-in-distributed-systems/) |
| 路由层承载业务逻辑 | 路由层变复杂，难以水平扩展；业务变更时路由也要改 | 路由层是所有 cell 的共享部分，越复杂就越容易成为全系统故障源[[7]](https://docs.aws.amazon.com/wellarchitected/latest/reducing-scope-of-impact-with-cell-based-architecture/cell-routing.html) | 路由层只做映射（租户 → cell）和负载均衡，业务逻辑放在 cell 内[[7]](https://docs.aws.amazon.com/wellarchitected/latest/reducing-scope-of-impact-with-cell-based-architecture/cell-routing.html) |
| 多活用 LWW 存余额 | 余额和库存对不上，没有报错 | LWW（最后写者胜）会默默丢掉一个写操作，对可覆盖的数据还行，对计数和钱不行[[6]](https://www.allthingsdistributed.com/files/amazon-dynamo-sosp2007.pdf) | 避免冲突：余额按账户归属到唯一的区域或 cell，所有写都发到那里；或用应用级冲突解决[[6]](https://www.allthingsdistributed.com/files/amazon-dynamo-sosp2007.pdf) |
| 只看厂商的保证，不看独立测试 | 分区时丢了已确认的写 | 厂商的可用性数字是厂商口径；Jepsen 测 Kafka 0.8 预发布版时，整轮确认过的写丢了一半多（分区期间确认过的写全部丢失）[[20]](https://aphyr.com/posts/293-jepsen-kafka) | 找独立团队（如 Jepsen）的测试报告；对关键存储自己做分区演练 |

适用边界：

- cell 显著增加运维成本[[10]](https://learn.microsoft.com/en-us/azure/architecture/patterns/deployment-stamp)。只有一两个服务的小系统，先把多可用区的静态稳定做扎实[[2]](https://aws.amazon.com/builders-library/static-stability-using-availability-zones/)，收益往往更大。
- cell 防的是一次坏多少，防不住所有 cell 共有的东西：同一个坏版本一次发到所有 cell、只有一套的共享依赖、所有 cell 都依赖的外部服务。
- 多活防的是区域故障，代价是冲突和写延迟；数据驻留或强一致要求高的数据，往往只能有一个归属区域。
- 本篇的算例都是示意。冲突概率用了泊松假设，真实的写入常常成簇到达，热点时的冲突会比算出来的更多。
- Cosmos DB 的 99.999%[[15]](https://learn.microsoft.com/en-us/azure/cosmos-db/distribute-data-globally) 这类数字是厂商对数据库本身的口径，应用的可用性还要乘上应用自己的部分。

这些反模式多半是同一个错误的不同样子：以为有了冗余就有了隔离。冗余说的是有几份，隔离说的是一份坏了别的会不会跟着坏，度量表要记的是后者。

## 第 12 章 · Runbook：评估和推进一次单元化的清单

**盘点现状**

- [ ] 画出当前的冗余形态：单栈、主备、多可用区、还是已经有 cell；判定：架构图明确标出计算、存储、路由各层的当前冗余形态
- [ ] 列出所有共享依赖：路由层、全局配置、全局数据库、身份认证、监控；每个标上爆炸半径（多数是 100%）；判定：共享依赖清单完整列出且每项标明故障影响比例
- [ ] 看最近一次故障的切换用时和恢复用时；如果没有最近数据，立即演练一次并记录；判定：拿到最近 90 天内真实故障或演练的切换耗时实测值
- [ ] 对比 SRE-11 定的 RTO、RPO 和实测值，算出差距；判定：算出实测值减目标值的分钟级差距并作为改造输入

**多可用区阶段（如果当前是单栈或主备）**

- [ ] 计算所需的超配比例：2 个可用区 100%、3 个 50%、4 个约 33%[[2]](https://aws.amazon.com/builders-library/static-stability-using-availability-zones/)；判定：容量规划文档写明可用区数对应的静态稳定超配比例
- [ ] 预申请计算资源，放在各可用区，不等故障时再扩容[[2]](https://aws.amazon.com/builders-library/static-stability-using-availability-zones/)；判定：各可用区常驻实例数在不调用扩容 API 时即可承接单区跌落流量
- [ ] 确保无状态服务的副本分散在各可用区；NAT 这类网络出口按可用区各配一份[[2]](https://aws.amazon.com/builders-library/static-stability-using-availability-zones/)；判定：拓扑检查确认实例均衡分布且无跨可用区共享 NAT 单点
- [ ] 有状态数据跨可用区复制，备选主节点事先选好[[2]](https://aws.amazon.com/builders-library/static-stability-using-availability-zones/)；判定：主备分布在不同可用区且自动选主策略已启用
- [ ] 演练一次可用区故障，记录流量转移用时；确保负载均衡器的健康检查生效[[2]](https://aws.amazon.com/builders-library/static-stability-using-availability-zones/)；判定：摘除单可用区演练中健康检查自动剔除异常后端且耗时达标

**从多可用区到 cell（隔离阶段）**

- [ ] 选择分区键：通常是用户 ID、租户 ID 或账户 ID，要能让跨粒度的调用最少[[11]](https://docs.aws.amazon.com/wellarchitected/latest/reducing-scope-of-impact-with-cell-based-architecture/cell-partition.html)；判定：线上流量统计验证核心链路按该分区键可在单元内完成
- [ ] 确定 cell 的大小：放得下最大的单个客户，小到能按满规模压测，大到有规模效益；各 cell 尺寸一致[[12]](https://docs.aws.amazon.com/wellarchitected/latest/reducing-scope-of-impact-with-cell-based-architecture/cell-sizing.html)；判定：单单元容量上限写明且完成过 100% 满载压测
- [ ] 路由层只做映射和转发，不承载业务逻辑；映射服务不可用时能用缓存的旧映射继续工作[[7]](https://docs.aws.amazon.com/wellarchitected/latest/reducing-scope-of-impact-with-cell-based-architecture/cell-routing.html)；判定：断开映射控制面测试时转发面凭本地缓存零报错运行
- [ ] cell 之间不直接调用，跨 cell 的请求回到路由层；判定：网络策略或服务网格规则阻断单元间直接东西向互访
- [ ] 改造运维工具，限制部署、配置变更、扩缩容的操作范围到单个 cell[[3]](https://aws.amazon.com/builders-library/minimizing-correlated-failures-in-distributed-systems/)；判定：发布与配置平台拒绝未指定单 cell 目标的全量下发命令
- [ ] 发布按 cell 分波（如 1 → 2 → 4 → 8），定好每波观察时长，算出总发布时间；先发流量小的 cell[[3]](https://aws.amazon.com/builders-library/minimizing-correlated-failures-in-distributed-systems/)；判定：流水线强制执行按单元分波与观察等待时间

**多活与数据一致性（跨区域）**

- [ ] 决定数据写的归属：按分区键单元内归属写、或全局表允许多处写[[5]](https://learn.microsoft.com/en-us/azure/architecture/patterns/geodes)[[14]](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/GlobalTables.html)；判定：每张核心表在架构表里明确标注单点写归属或多写模式
- [ ] 如果用多处写，为每类数据定义冲突规则：LWW（最后写者胜）只适合可覆盖数据，不适合计数[[6]](https://www.allthingsdistributed.com/files/amazon-dynamo-sosp2007.pdf)；应用级合并适合购物车、集合这类数据[[6]](https://www.allthingsdistributed.com/files/amazon-dynamo-sosp2007.pdf)；判定：多写表逐字段写明冲突消解策略并有并发写入单测验证
- [ ] 测出复制延迟，用它和热点键的写入率估算冲突频率（第 8 章的表）[[5]](https://learn.microsoft.com/en-us/azure/architecture/patterns/geodes)；判定：监控采集跨区复制延迟并算出峰值并发冲突概率
- [ ] 如果用会话一致性，确保会话令牌能跨 geode 转移[[5]](https://learn.microsoft.com/en-us/azure/architecture/patterns/geodes)；判定：跨地域切流测试中客户端携带令牌不读到回退旧数据

**验收与度量表**

- [ ] 演练一个 cell 故障，确认其他 cell 的错误率不变，把结果和日期写进度量表[[3]](https://aws.amazon.com/builders-library/minimizing-correlated-failures-in-distributed-systems/)；判定：单单元故障注入期间其余单元 SLI 零抖动并留有记录
- [ ] 排流实测用时对比设计目标（Slack 的目标是 5 分钟内）[[4]](https://slack.engineering/slacks-migration-to-a-cellular-architecture/)；恢复时先放 1% 流量试探；判定：排流耗时在目标以内且回切脚本默认从 1% 灰度起步
- [ ] 发布是否真的按 cell 分波；没有的话要改运维流程[[3]](https://aws.amazon.com/builders-library/minimizing-correlated-failures-in-distributed-systems/)；判定：抽查近一个月全部代码与配置变更均按单元分波执行
- [ ] 建立架构度量表：单元、承载比例、平时峰值利用率、丢一个后的利用率、上次排流实测（带日期）、分波边界、共享依赖；共享依赖单独成行；判定：架构度量表七列数据齐全且共享依赖单独成行跟踪

清单跑完，架构度量表里每一行都有实测和日期。故障真来时流量怎么切走、每一层切流要多久生效，这是 SRE-13 的内容。

## 已知局限与修订记录

1. **cell 有成本**：cell 架构要多套基础设施、路由层和迁移工具；规模小的系统先做多可用区和静态稳定，不必一开始就上 cell。
2. **算例是示意**：静态稳定的超配比例、爆炸半径、shuffle sharding 的组合数和写冲突比例都按示意参数算出，真实值取决于 cell 数量、客户分布和写入模式。
3. **厂商的说法**：cell 的大小、路由层和分区方式主要来自 AWS 的白皮书，多区域数据库的一致性选项来自各厂商文档，可用性数字是厂商宣称。
4. **独立测试有年份**：引用的 Jepsen 结果只对被测版本成立，后续版本可能已经修复。
5. **没有覆盖的部分**：本篇没有展开 cell 迁移中的数据搬迁工具、计费与配额的按 cell 拆分，以及多云多活，后者见 SRE-22。

修订记录：2026-11-28 初版。

## 参考文献

按正文首次引用顺序编号，资料核对于 2026 年 11 月。

[1] AWS. "What is a cell-based architecture?". Reducing the Scope of Impact with Cell-Based Architecture, 2023 [https://docs.aws.amazon.com/wellarchitected/latest/reducing-scope-of-impact-with-cell-based-architecture/what-is-a-cell-based-architecture.html](https://docs.aws.amazon.com/wellarchitected/latest/reducing-scope-of-impact-with-cell-based-architecture/what-is-a-cell-based-architecture.html)

[2] Mike Furr. Static stability using Availability Zones. AWS Builders' Library (2019) [https://aws.amazon.com/builders-library/static-stability-using-availability-zones/](https://aws.amazon.com/builders-library/static-stability-using-availability-zones/)

[3] Joe Magerramov. Minimizing correlated failures in distributed systems. AWS Builders' Library [https://aws.amazon.com/builders-library/minimizing-correlated-failures-in-distributed-systems/](https://aws.amazon.com/builders-library/minimizing-correlated-failures-in-distributed-systems/)

[4] Cooper Bethea. Slack's Migration to a Cellular Architecture. Engineering at Slack (2023) [https://slack.engineering/slacks-migration-to-a-cellular-architecture/](https://slack.engineering/slacks-migration-to-a-cellular-architecture/)

[5] Microsoft. Geode Pattern. Azure Architecture Center [https://learn.microsoft.com/en-us/azure/architecture/patterns/geodes](https://learn.microsoft.com/en-us/azure/architecture/patterns/geodes)

[6] DeCandia et al. Dynamo: Amazon's Highly Available Key-value Store. SOSP 2007 [https://www.allthingsdistributed.com/files/amazon-dynamo-sosp2007.pdf](https://www.allthingsdistributed.com/files/amazon-dynamo-sosp2007.pdf)

[7] AWS. Reducing the Scope of Impact with Cell-Based Architecture, Cell routing. AWS Well-Architected (2023) [https://docs.aws.amazon.com/wellarchitected/latest/reducing-scope-of-impact-with-cell-based-architecture/cell-routing.html](https://docs.aws.amazon.com/wellarchitected/latest/reducing-scope-of-impact-with-cell-based-architecture/cell-routing.html)

[8] Jacob Gabrielson. Avoiding fallback in distributed systems. AWS Builder Center (2019) [https://aws.amazon.com/builders-library/avoiding-fallback-in-distributed-systems/](https://aws.amazon.com/builders-library/avoiding-fallback-in-distributed-systems/)

[9] AWS. Summary of the Amazon S3 Service Disruption. AWS Service Health (2017) [https://aws.amazon.com/message/41926/](https://aws.amazon.com/message/41926/)

[10] Microsoft. Deployment Stamps Pattern. Azure Architecture Center [https://learn.microsoft.com/en-us/azure/architecture/patterns/deployment-stamp](https://learn.microsoft.com/en-us/azure/architecture/patterns/deployment-stamp)

[11] AWS. Reducing the Scope of Impact with Cell-Based Architecture, Cell partition. AWS Well-Architected (2023) [https://docs.aws.amazon.com/wellarchitected/latest/reducing-scope-of-impact-with-cell-based-architecture/cell-partition.html](https://docs.aws.amazon.com/wellarchitected/latest/reducing-scope-of-impact-with-cell-based-architecture/cell-partition.html)

[12] AWS. Reducing the Scope of Impact with Cell-Based Architecture, Cell sizing. AWS Well-Architected (2023) [https://docs.aws.amazon.com/wellarchitected/latest/reducing-scope-of-impact-with-cell-based-architecture/cell-sizing.html](https://docs.aws.amazon.com/wellarchitected/latest/reducing-scope-of-impact-with-cell-based-architecture/cell-sizing.html)

[13] Colm. Workload isolation using shuffle-sharding. AWS Builder Center (2019) [https://aws.amazon.com/builders-library/workload-isolation-using-shuffle-sharding/](https://aws.amazon.com/builders-library/workload-isolation-using-shuffle-sharding/)

[14] AWS. Global tables - multi-active, multi-Region replication. Amazon DynamoDB Developer Guide [https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/GlobalTables.html](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/GlobalTables.html)

[15] Microsoft. Distribute Data Globally. Azure Cosmos DB Documentation [https://learn.microsoft.com/en-us/azure/cosmos-db/distribute-data-globally](https://learn.microsoft.com/en-us/azure/cosmos-db/distribute-data-globally)

[16] Apache Cassandra. Architecture Overview. Apache Cassandra Documentation [https://cassandra.apache.org/doc/latest/cassandra/architecture/overview.html](https://cassandra.apache.org/doc/latest/cassandra/architecture/overview.html)

[17] Google Cloud. Regional, dual-region, and multi-region configurations. Spanner Documentation [https://docs.cloud.google.com/spanner/docs/instance-configurations](https://docs.cloud.google.com/spanner/docs/instance-configurations)

[18] CockroachDB. Multi-Region Capabilities Overview. CockroachDB Documentation [https://www.cockroachlabs.com/docs/stable/multiregion-overview.html](https://www.cockroachlabs.com/docs/stable/multiregion-overview.html)

[19] Laura Nolan. Managing Critical State: Distributed Consensus for Reliability. Google SRE Book [https://sre.google/sre-book/managing-critical-state/](https://sre.google/sre-book/managing-critical-state/)

[20] Kyle Kingsbury. Jepsen: Kafka. Aphyr Blog (2013) [https://aphyr.com/posts/293-jepsen-kafka](https://aphyr.com/posts/293-jepsen-kafka)

---

上一篇：[SRE-11｜韧性｜容灾的目标：RTO/RPO、容灾等级与成本](./11-dr-objectives.md) · [目录](./README.md) · 下一篇：[SRE-13｜韧性｜流量调度与故障切换：DNS、Anycast、全局负载均衡与切流](./13-traffic-failover.md)
