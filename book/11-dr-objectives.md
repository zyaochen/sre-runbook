# SRE-11｜韧性｜容灾的目标：RTO/RPO、容灾等级与成本

> **一句话**：RTO/RPO 是容灾目标的两个基本指标，先由业务影响分析定出能容忍多久不可用、丢多少数据，再按目标选策略，目标越紧成本越陡。RTO 里包含检测、通知和决策的时间；复制不能替代备份；目标只有被恢复演练验证过才算数。
>
> 🎯 **这篇文档解决什么问题**：要给一个业务填 RTO 和 RPO 时，常见的情形是：数字照着别人抄，或者直接写“零”；以为有了跨区域复制就不用备份；备份每天都在做，却从来没完整恢复过一次。这篇从业务影响分析讲起，讲 RTO 里有多少时间先被检测和决策用掉，四种容灾策略的量级和成本，复制和备份各防什么，备份怎么分层，恢复演练怎么判定通过，最后读四起公开事故。
>
> 使用方式：第 1–3 章讲目标怎么定；第 4–6 章讲策略、复制和备份的分工，最常用；第 7–9 章讲备份分层、恢复演练和公开事故；第 10 章讲怎么把目标和实测并排列成一张表。要给一个业务定目标，直接翻第 12 章的清单。读前最好知道 SRE-02 的 SLO 和 SRE-03 的故障域。文中公开数据核对于 2026 年 11 月。

## 导读 · 先给结论

- **RTO、RPO 是关于灾难的目标，要先从业务影响分析来推导，再按故障类型（可用区 vs 区域）分别写[[1]](https://docs.aws.amazon.com/whitepapers/latest/disaster-recovery-workloads-on-aws/disaster-recovery-workloads-on-aws.pdf)**。为每个工作负载定 RTO 和 RPO[[1]](https://docs.aws.amazon.com/whitepapers/latest/disaster-recovery-workloads-on-aws/disaster-recovery-workloads-on-aws.pdf)，可按可用区故障和区域故障分别定不同的值[[2]](https://docs.aws.amazon.com/wellarchitected/latest/reliability-pillar/rel_planning_for_recovery_objective_defined_recovery.html)。

- **目标定出来，就要花钱去达到——越紧越贵，越松越便宜**。AWS 的四种策略按成本和复杂度递增[[1]](https://docs.aws.amazon.com/whitepapers/latest/disaster-recovery-workloads-on-aws/disaster-recovery-workloads-on-aws.pdf)：备份恢复（RPO 小时级、RTO 24 小时以内）、指示灯（RPO 分钟级、RTO 几十分钟）、温备（RPO 秒级、RTO 分钟级）、多区域多活（RPO 接近零、RTO 可能为零）[[3]](https://docs.aws.amazon.com/wellarchitected/latest/reliability-pillar/rel_planning_for_recovery_disaster_recovery.html)。按第 4 章的示意算例，平时要备的总容量从 100% 涨到 200%。恢复成本超过业务故障损失就不该上，除非有监管要求[[1]](https://docs.aws.amazon.com/whitepapers/latest/disaster-recovery-workloads-on-aws/disaster-recovery-workloads-on-aws.pdf)。

- **RTO 里先要花掉检测、通知、决策的时间**。一小时的 RTO 里，发现故障、通知人员、启动流程、做决定都要先花掉一部分，剩下的才轮到恢复技术[[1]](https://docs.aws.amazon.com/whitepapers/latest/disaster-recovery-workloads-on-aws/disaster-recovery-workloads-on-aws.pdf)。2023 年 Google Cloud europe-west9 漏水，16:46 开始漏水，17:31 才收到告警（45 分钟），18:37 才决定断电（再 66 分钟）[[4]](https://status.cloud.google.com/incidents/dS9ps52MUnxQfyDGPfkY)。换算到一个 60 分钟的 RTO 上，告警前的 45 分钟就用掉 75%，做出决定时已经过了 111 分钟。

- **复制防不了应用错误和用户错误，所以还要备份**[[5]](https://sre.google/sre-book/data-integrity/)。Google 分析 19 次数据恢复发现，最常见的用户可见数据丢失是软件 bug 造成的删除或引用完整性丢失[[5]](https://sre.google/sre-book/data-integrity/)。备份要分层（近处快速恢复、远处防大灾）[[5]](https://sre.google/sre-book/data-integrity/)，保留期要够长，从"多久才能发现错误"倒推[[5]](https://sre.google/sre-book/data-integrity/)——有的损坏几周到几个月后才被发现[[5]](https://sre.google/sre-book/data-integrity/)，只留 7 天的备份，到发现时早已全部过期。

- **恢复一次才算有备份**。没试过就当它是坏的[[6]](https://sre.google/sre-book/testing-reliability/)。定期恢复到新位置并校验数据完整性[[7]](https://docs.aws.amazon.com/wellarchitected/latest/reliability-pillar/rel_backing_up_data_periodic_recovery_testing_data.html)，做演练测 RTO 和 RPO[[1]](https://docs.aws.amazon.com/whitepapers/latest/disaster-recovery-workloads-on-aws/disaster-recovery-workloads-on-aws.pdf)；实际恢复 10 TB 按 500 MB/s 要 5.56 小时（示意），超过 4 小时的 RTO。

本篇写目标、现状、差距、闭环四项里的"目标"在灾难场景下怎么定；后续几篇讲怎么做到这些目标、怎么验证。

![容灾目标是一条链：影响分析、目标、策略、验证](assets/11-dr-objectives/fig-01.svg)

## 第 1 章 · RTO 和 RPO 是目标，实际恢复用时是实测

### 1.1 定义：RTO 是服务从中断到恢复的可接受最大延迟

RTO（恢复时间目标）的定义很直接：是服务中断到恢复可用之间可接受的最大延迟[[1]](https://docs.aws.amazon.com/whitepapers/latest/disaster-recovery-workloads-on-aws/disaster-recovery-workloads-on-aws.pdf)。从 NIST 的角度讲得更精确：RTO 定义系统资源在造成不可接受影响前可保持不可用的最大时间[[8]](https://nvlpubs.nist.gov/nistpubs/Legacy/SP/nistspecialpublication800-34r1.pdf)。比如一个服务的 RTO 是 1 小时，就是说故障发生后，业务方能容忍最多 60 分钟不可用；超过这个时间，业务损失会变得不可接受。

RTO 对应的是什么时间点呢？是从故障触发的那一刻，到用户能重新使用服务的那一刻。比如数据中心停电，故障触发是断电的时刻；恢复是故障转移完成、流量正常响应的时刻。这个时间差，就是 RTO 的衡量对象。有时候会混淆：从工程师发现故障开始计时，这样就漏掉了故障后到发现前的这一段。正确的做法是从故障客观发生的时刻开始计时，不管工程师什么时候发现。

RPO（恢复点目标）讲的是数据：是距最后一个数据恢复点可接受的最长时间间隔[[1]](https://docs.aws.amazon.com/whitepapers/latest/disaster-recovery-workloads-on-aws/disaster-recovery-workloads-on-aws.pdf)。比如 RPO 是 30 分钟，意思是故障时最多可以丢最近 30 分钟内的数据修改。

RPO 和实际丢失的数据量不是一回事。RPO 是个目标、一条线，说的是"在这条线之前的数据我们要保证恢复"。比如 RPO 是 1 小时，就是说我们会定期（比如每小时）做一次数据备份或建立恢复点。故障时，最坏情况下会丢最后一个恢复点之后的数据，所以最多丢 1 小时。但实际丢失的量可能更少，取决于故障发生在哪个位置——如果在上一个恢复点后 10 分钟发生，就只丢 10 分钟的数据。RPO 给的是上界：我们能容忍的最坏情况。

### 1.2 业务流程的最大容忍停机时间（MTD）和系统的 RTO 分开写

NIST 的框架里有个容易混淆的点：最大容忍停机时间（MTD）讲的是一个业务流程能忍多久停机，RTO 讲的是某个系统资源的恢复时间[[8]](https://nvlpubs.nist.gov/nistpubs/Legacy/SP/nistspecialpublication800-34r1.pdf)。为什么要分开？因为一个业务流程常常依赖多个系统资源。比如下单流程需要支付系统、库存系统、订单数据库，如果其中任何一个坏了，下单就做不了。在这种情况下，各系统的 RTO 都要短于 MTD；如果恢复有先后顺序（先恢复数据库，再恢复依赖它的服务），还要把这些 RTO 按顺序加起来和 MTD 比。

所以 RTO 不能各系统独立定，要看整个依赖链条的序列。如果流程 A 依赖 B 依赖 C，而流程要求 MTD 是 60 分钟，那 B 的 RTO 加 C 的 RTO 加必要的缓冲，总和要在 60 分钟内。示意：支付流程的 MTD 是 60 分钟，要先恢复数据库（RTO ≤ 30 分钟），再恢复风控系统（RTO ≤ 15 分钟），最后留 15 分钟做验证和切流，合起来刚好 60 分钟。任何一段超了，整个流程就超了 MTD。设计时要看端到端的依赖链条，只看单个组件的 RTO 不够。

### 1.3 目标（RTO/RPO）和实测分开写：RTO/RPO 是目标，要作 SLO 看待

这本书把可靠性工作分成四项：目标、现状、差距、闭环。RTO/RPO 属于"目标"这一项。一旦定了，就要把它当 SLO 一样对待[[9]](https://cloud.google.com/architecture/dr-scenarios-planning-guide)。就像 SLO 是"99.9% 可用性"，RTO/RPO 也是可度量的承诺。

现状这一项写的是实测：实际恢复用了多长时间、实际丢了多久的数据。两者要分开写，因为没恢复过的目标说明不了能力，只有演练过、真实恢复过的数字才可信。Google SRE 书里那句「没试过就当它是坏的」，说的就是这件事。

分开写还有一个好处是能看差距。示意：「RTO 目标 1 小时，上次演练实测 2.5 小时」，这个 1.5 小时的差距说明现有方案还不行，需要改进。把"目标"和"现状"并排记录，每个工作负载的容灾状态就一目了然：达标、接近、还有较大差距，该投入多少资源就清楚了。

### 1.4 可用性和 RTO/RPO 的量级不同，不要混用

“99.9% 可用性”和“RTO 1 小时”容易被混在一起，它们讲的是两件事。可用性通常用 MTBF（平均故障间隔时间）和 MTTR（平均修复时间）计算，反映常态下故障有多频繁、恢复有多快[[1]](https://docs.aws.amazon.com/whitepapers/latest/disaster-recovery-workloads-on-aws/disaster-recovery-workloads-on-aws.pdf)。而 RTO/RPO 是在灾难场景下，一次大故障最多能坏多久、最多丢多少数据。

具体怎么不同呢？按时间口径，可用性是

$$A = \frac{\text{MTBF}}{\text{MTBF} + \text{MTTR}}$$

按请求计数更方便时，也可以用成功请求数 / 总请求数来算[[1]](https://docs.aws.amazon.com/whitepapers/latest/disaster-recovery-workloads-on-aws/disaster-recovery-workloads-on-aws.pdf)，两种口径的差别 SRE-02 讲过。无论哪种口径，可用性衡量的都是一段时间里的平均值，RTO/RPO 针对的是单次事件[[1]](https://docs.aws.amazon.com/whitepapers/latest/disaster-recovery-workloads-on-aws/disaster-recovery-workloads-on-aws.pdf)。按时间口径代入（示意）：MTTR 30 分钟时，99.9% 要求 MTBF ≥ 0.5 × 0.999 ÷ 0.001 ≈ 500 小时，约 21 天一次故障；一年一次、一次 8.76 小时的故障，年度可用性同样是 99.9%。公式只约束 MTTR 和 MTBF 的比值，不约束单次故障多长，单次大故障的上限要靠 RTO 另外约束。日常的可用性损失通常来自于频繁的、小的、分散的故障：某个实例宕机了、某个依赖超时了、某次更新有 bug。这些故障靠自动重试、负载均衡、快速故障转移就能缓解，用户几乎察觉不到。

而 RTO/RPO 讲的是整个区域坏掉、或者数据本身有严重损坏的情况。这是极端灾害，不是常态。区别很大：

- **频率**：影响可用性的小故障可能每周都有，触发容灾的灾难可能几年才碰到一次。
- **范围**：小故障影响部分用户和部分请求，触发容灾的故障往往影响一个区域里的全部用户。
- **恢复方式**：可用性用自动转移、重试、降级；RTO 级别的故障要动员人和复杂的恢复流程。

举例来说：一个系统 99.9% 可用（意味着一年允许 8.76 小时停机，分散在多次小故障里），这和"区域故障的 RTO 是 1 小时"是两回事。后者说的是，如果整个区域坏了，业务要能在 1 小时内转到另一个区域。可用性讲的是正常的、小的、高频的故障；RTO/RPO 讲的是罕见的、大的、低频的灾难。把两个混在一起容易定错目标。

并排记录时，两者各占一行：SLO 管常态，目标是可用率，现状是实测的可用率，SRE-02 讲过；RTO/RPO 管低概率、高影响的灾难，现状是实测的恢复用时和数据丢失窗口。一个业务可以 SLO 达标、容灾目标却从没验证过，反过来也一样，所以两行都要有。

RTO 和 RPO、系统的 RTO 和业务流程的 MTD、目标和实测，这三组要分开记录。分开以后才能问下一个问题：一个系统的 RTO 和 RPO 该定多少。

## 第 2 章 · 目标从业务影响分析来，按业务分级

### 2.1 容灾规划从业务影响分析开始

有效的应急规划始于制定应急规划策略，然后对每个信息系统做业务影响分析（BIA）[[8]](https://nvlpubs.nist.gov/nistpubs/Legacy/SP/nistspecialpublication800-34r1.pdf)。容灾规划更具体一点：从业务影响分析开始，这个分析会定义两个关键指标——RTO 和 RPO[[9]](https://cloud.google.com/architecture/dr-scenarios-planning-guide)。

业务影响分析要回答几个问题：这个系统/业务停一小时会怎样？停一天会怎样？丢一小时的数据会怎样？答案决定了给多少恢复预算。比如促销期间的下单系统停 1 小时，直接就是丢掉的订单；后台分析系统停 1 小时，报表晚一点出，多数时候可以接受。这个差异决定了它们部署什么级别的容灾方案。

业务影响分析的另一个作用是识别关键路径。在众多依赖中，哪些是在故障时必须首先恢复的？比如在电商系统中，支付系统必须比推荐系统更快恢复，因为没有支付，业务就没法进行。这个优先级决定了恢复的顺序，也决定了每个系统的 RTO。

### 2.2 分级表：按关键度分级，每级对应不同的 RTO/RPO

AWS 的框架建议把工作负载按业务影响分成几个等级，常见的分法是关键、高、中、低[[2]](https://docs.aws.amazon.com/wellarchitected/latest/reliability-pillar/rel_planning_for_recovery_objective_defined_recovery.html)。每一级对应的 RTO 和 RPO 也不同。示意：关键级的系统，区域故障下 RTO 1 小时、RPO 15 分钟；低级系统可以 RTO 24 小时、RPO 几小时。

怎么判断一个系统是哪个等级呢？关键的问题是："停止运行多久会对业务造成不可接受的影响？"支付系统停 15 分钟，用户就付不了钱；后台报表系统停 24 小时，影响的是第二天的例会。这就是等级的分化所在。同时，要考虑数据丢失的影响：对于金融账户系统，丢失一条记录都是灾难；但对于推荐系统，丢失几分钟的用户行为数据，系统可能立即重新学习。

还有一个很重要的点：影响不是线性的。有些业务停一小时内影响还不大，但过了这个点就会迅速加剧[[2]](https://docs.aws.amazon.com/wellarchitected/latest/reliability-pillar/rel_planning_for_recovery_objective_defined_recovery.html)。示意：支付停 30 分钟，用户多半还在重试或等待；停到一小时，退款、投诉和对外解释就都来了。RTO 定在曲线陡起来之前的那个点上。再往前压也有代价：从拐点再压短一段，避免的损失很少，多花的容灾成本却可能翻倍，所以 RTO 只需要比拐点早，不需要越短越好。

另一个容易忽视的约束是：工作负载的恢复目标必须在下游依赖的恢复能力范围内[[2]](https://docs.aws.amazon.com/wellarchitected/latest/reliability-pillar/rel_planning_for_recovery_objective_defined_recovery.html)。比如你的应用要 15 分钟 RTO，但它依赖的数据库只能在 30 分钟内恢复，那就没有意义。这就回到了业务流程链条的问题，下游的能力决定了上游能定什么目标。示意：你想定 15 分钟，依赖的托管数据库故障转移就要 10 分钟，留给应用自己的只剩 5 分钟，检测和决策都放不进去。这时候要么改低目标，要么替换依赖（比如选用多活数据库），要么就得承认这个目标达不到。

### 2.3 两类错误的目标要避免

第一类是零 RTO、零 RPO 这样的不现实目标。AWS 把「零恢复时间、零数据丢失」这类目标列为反模式，因为对具体的工作负载配置可能根本做不到[[2]](https://docs.aws.amazon.com/wellarchitected/latest/reliability-pillar/rel_planning_for_recovery_objective_defined_recovery.html)。零 RPO 在技术上要靠同步复制，变更同时写到多个位置才算成功，代价是更高的写延迟[[10]](https://learn.microsoft.com/en-us/azure/well-architected/reliability/disaster-recovery)。光在光纤里每毫秒约走 200 公里，相距 2,000 公里的两个区域，一次往返至少 20 毫秒，每次写都要多等这么久。写下「零 RPO」时，真实的意思常常是「很重要、不能丢」，这种情况下要回到业务影响分析，问清楚哪些数据丢几秒可以接受、哪些一条都不能丢，只给后者付同步复制的钱。

第二类是定得比业务实际需要更严。这样做会让恢复实现变得更贵更复杂[[2]](https://docs.aws.amazon.com/wellarchitected/latest/reliability-pillar/rel_planning_for_recovery_objective_defined_recovery.html)，而这些额外成本带不来相应的业务价值。示意：一个后台分析系统能容忍 12 小时停机，却因为「数据很重要」被定了 1 小时 RTO，结果要投入多区域多活的成本，这就不划算了。恢复成本高于故障损失，就不该实施[[1]](https://docs.aws.amazon.com/whitepapers/latest/disaster-recovery-workloads-on-aws/disaster-recovery-workloads-on-aws.pdf)，除非有监管要求（比如金融合规）。

怎么判断「成本高于损失」？以保留期为例（示意）。给一个系统多保留 7 天的备份，每月多花 1,000 元存储；如果这些数据是丢了也能从源头重新生成的日志，丢 7 天的损失几乎为零，多留就不划算。反过来，如果丢 7 天数据意味着要逐个联系客户补录，那每月 1,000 元就很便宜。这笔钱要在设计时算清，事故之后再算就晚了。

高关键业务工作负载可以考虑跨多区域部署，配合数据复制和持续备份[[1]](https://docs.aws.amazon.com/whitepapers/latest/disaster-recovery-workloads-on-aws/disaster-recovery-workloads-on-aws.pdf)，但这也要在业务影响分析后决定。合规类历史数据不需要快速恢复，大 RTO 加冷备就合适[[9]](https://cloud.google.com/architecture/dr-scenarios-planning-guide)。

### 2.4 示意分级表：等级 × 故障类型 → RTO/RPO 量级

表里的数字都是示意，实际要根据业务影响分析来定。

| 等级 | 典型业务 | 可用区故障 RTO | 可用区故障 RPO | 区域故障 RTO | 区域故障 RPO | 策略 |
|---|---|---|---|---|---|---|
| 关键 | 支付、认证 | 15 分钟 | 1 分钟 | 1 小时 | 15 分钟 | 多活或温备 |
| 高 | 订单、库存 | 1 小时 | 15 分钟 | 4 小时 | 1 小时 | 温备 + 复制 |
| 中 | 分析、推荐 | 4 小时 | 1 小时 | 12 小时 | 4 小时 | 指示灯 + 备份 |
| 低 | 归档、历史 | 24 小时 | 几小时 | 72 小时 | 1 天 | 备份恢复 |

这个表想说的是量级的差别。关键业务可能需要多区域部署才能达到 1 小时 RTO；而低级业务用备份恢复可能就够了。可用区故障（比如一个机房停电）的 RTO 通常远小于区域故障（比如整个云区域网络断了），因为可用区故障时同一区域里还有副本和容量，可以靠第 3 章之后讲的自动摘除在区域内接住，区域故障则要跨区域切流、甚至从备份恢复。

表里还隐含了一个重要的关系：同一个等级下，可用区故障的 RTO/RPO 比区域故障的要紧得多。原因是可用区故障相对常见，区域故障是极端灾害场景，恢复时间允许更宽松。比如关键业务，可用区故障的 RTO 是 15 分钟（需要多活），区域故障的 RTO 允许到 1 小时（允许温备加切流）。SRE-03 讲故障域分层，就是因为不同量级的故障要用不同的防守策略。

![目标按业务分级，也按事件类型分开写](assets/11-dr-objectives/fig-02.svg)

目标从业务影响分析推出来，按等级和故障类型分别定。定下的 RTO 不都留给恢复，其中一段先被检测和决策占掉。

## 第 3 章 · RTO 里先要花掉检测和决策的时间

### 3.1 RTO 时间预算的组成：检测 + 通知 + 决策 + 恢复

一个常见的误解是，RTO 就是恢复需要的时间。但实际上 RTO 包含了从故障发生到服务恢复这整段时间里的所有活动。如果 RTO 是 1 小时，这 1 小时要包括：发现有故障了、通知相关人员、启动升级流程、评估预期恢复时间、做决定（是自动切换还是手工切换）、才开始真正的恢复操作[[1]](https://docs.aws.amazon.com/whitepapers/latest/disaster-recovery-workloads-on-aws/disaster-recovery-workloads-on-aws.pdf)。用公式写就是：

$$T_{\text{检测}} + T_{\text{通知}} + T_{\text{决策}} + T_{\text{恢复}} \le \text{RTO}$$

这里的前三项（检测、通知、决策）常常被遗忘。规划容灾时，讨论容易集中在“恢复需要多快”这个技术问题上，前面三项也要花时间，却常被漏掉。结果是定出来的 RTO 看起来没问题，但一到真的故障，这些"软"的环节（发现、通知、决策）一拖累，恢复根本赶不上。

### 3.2 【公开事故】2023 年 Google Cloud europe-west9 漏水事件

2023 年 4 月 25 日，Google Cloud europe-west9 区域（巴黎）的一个数据中心冷却系统水管漏水[[4]](https://status.cloud.google.com/incidents/dS9ps52MUnxQfyDGPfkY)。前面三项加起来能有多长，这次事故给了一组实测。

时间线是这样的（美西时间）：
- 16:46 漏水发生
- 17:31 工程师收到告警（45 分钟后）[[4]](https://status.cloud.google.com/incidents/dS9ps52MUnxQfyDGPfkY)
- 18:37 工程师决定预防性断电这个集群（再加 66 分钟）[[4]](https://status.cloud.google.com/incidents/dS9ps52MUnxQfyDGPfkY)

从故障开始到决定采取行动，一共用了 45 + 66 = 111 分钟，快两个小时了。套到一个 60 分钟的 RTO 上，告警前这 45 分钟已经用掉 75% 的预算，到做出决定时已经超了 51 分钟，恢复还没开始。

更进一步看，从 19:14 检测到烟雾[[4]](https://status.cloud.google.com/incidents/dS9ps52MUnxQfyDGPfkY)，到 22:45 灭火系统水源耗尽[[4]](https://status.cloud.google.com/incidents/dS9ps52MUnxQfyDGPfkY)，事态从漏水升级成了火灾。区域 Spanner 最终是在 4 月 26 日 12:47（美西时间）才恢复的[[4]](https://status.cloud.google.com/incidents/dS9ps52MUnxQfyDGPfkY)，IAM 是 14:42 恢复的[[4]](https://status.cloud.google.com/incidents/dS9ps52MUnxQfyDGPfkY)。这离 16:46 的故障开始已经超过 20 小时。

这个事件还透露了一个深层的问题：europe-west9 由三栋冷却、供电、网络各自独立的楼组成[[4]](https://status.cloud.google.com/incidents/dS9ps52MUnxQfyDGPfkY)，区域 Spanner 的副本本应在三栋楼间分布以确保故障时仍能维持仲裁，但实际没有这么做[[4]](https://status.cloud.google.com/incidents/dS9ps52MUnxQfyDGPfkY)。即使有多栋独立的楼，副本摆放不对，独立性也用不上，这个话题在 SRE-14 展开。放在本章的问题里看，这起事故有两段都远超常见的 RTO：从漏水到第一个处置决定接近 2 小时，从决定到区域服务恢复又过了约 18 小时，后者有一部分来自火灾本身，是物理灾难在进行中的时间。

![一次区域事故里，告警和决策先用掉近两个小时](assets/11-dr-objectives/fig-03.svg)

### 3.3 宣布灾难要有事先定义的启动条件

缩短决策时间的办法，是提前定义「宣布灾难」的条件。Azure 把它叫 DR 启动条件：事先确定的阈值和条件，决定什么时候宣布灾难、触发恢复流程[[10]](https://learn.microsoft.com/en-us/azure/well-architected/reliability/disaster-recovery)。条件要清晰、可检验——比如"主区域网络流量掉到零超过 5 分钟"，或"数据库复制延迟超过 1 小时"。这样做有两个好处：一是减少犹豫时间，条件满足就启动，不用再开会讨论；二是能提前测试这些条件是否好用。

条件的设置要兼顾两个风险：一是"太早启动"（误判成灾难，实际还能自愈），这会浪费恢复成本、甚至破坏现场导致问题更严重；二是"太晚启动"（该启动了还在等），这会让停机时间不断延长。好的条件设计要在这两者间找平衡。比如，不能在一个请求延迟高就立即启动区域故障转移，因为可能只是某个依赖有短暂问题，重试就好了。但也不能要求 100% 的流量都掉才启动，这样等的时间太久了。可以把阈值写成组合条件（示意）：「5 分钟内流量掉超过 80%，且没有恢复的迹象」就启动。这样既给自愈留了时间，又不会无限等待。

NIST 把应急计划的要素列得很详细：包括角色与职责、清单（需要谁做什么）、评估流程（怎么判断现在的情况）、详细恢复流程（具体怎么恢复）、系统测试[[8]](https://nvlpubs.nist.gov/nistpubs/Legacy/SP/nistspecialpublication800-34r1.pdf)。这里的"清单"和"详细恢复流程"就是要提前写好，不是到了故障时现场想。这份应急计划落到操作上就是 Runbook，本篇第 12 章给了一份清单。计划不能只是存档，要定期演练、定期更新。因为团队变化、系统变化，计划如果不跟着更新，到真的故障时会发现里面的流程过时了、人员信息错了，又得浪费时间去调整。

### 3.4 缩短 RTO 最便宜的地方在前三段

从 RTO 的时间预算来看，缩短 RTO 最有效的杠杆不一定在技术上（让恢复更快），而在于前三段：

第一，告警要够快。靠用户报障才发现，检测时间就由用户的耐心决定；有覆盖到这类故障的自动告警，检测时间就由告警规则的窗口决定，SRE-06 讲了燃烧率告警怎么选窗口。装监控、写告警规则，通常比搭多区域多活便宜得多。

第二，通知要送达。告警出现了，值班的人在开会、没看消息，半小时后才看到，这半小时就没了。告警要走能确认送达的渠道（电话、需要回执的分页），超时没人确认就自动升级到下一个人，SRE-06 和 SRE-07 讲了值班和升级的做法。

第三，决策要有规则。有清晰的"如果…就…"的规则，甚至是自动的故障转移，而不是每次都要人工评估"现在算不算要启动恢复"。对已经演练过、特征明确的故障，决策可以直接交给自动化；SRE-13 讲健康检查时会展开自动切换的误判风险。没演练过的故障类型，至少要有一条事先写好的「满足条件就切」的规则和一个有权拍板的角色，避免现场开会。

相比之下，压缩恢复本身往往要换策略：从备份恢复换成温备，或者从温备换成多活，按第 4 章的算例，平时要备的容量从 100% 涨到 125% 甚至 200%。而 europe-west9 那样「决策前」接近 2 小时的情况，改进告警、通知和启动条件就能压缩很大一块，要的主要是规则和演练，不是新机房。所以排 RTO 的改进项时，先看前三段。

前三段压下来，剩给恢复的时间是选容灾策略的依据。

## 第 4 章 · 四种策略：目标越紧，成本越陡

容灾策略按成本和复杂度递增，分为四类：备份恢复、指示灯、温备、多站点多活 [[1]](https://docs.aws.amazon.com/whitepapers/latest/disaster-recovery-workloads-on-aws/disaster-recovery-workloads-on-aws.pdf)。每种策略对应一个量级范围，能达成不同的 RTO 和 RPO。

### 4.1 四种策略的量级与权衡

**备份恢复**是最经济的方案。存生产备份、故障时拉取备份恢复：RPO 小时级（取决于备份频率），RTO 在 24 小时以内 [[3]](https://docs.aws.amazon.com/wellarchitected/latest/reliability-pillar/rel_planning_for_recovery_disaster_recovery.html)。这个量级下，平时只需保留备份存储和必要的恢复工具，灾备侧基本不开容量。故障发生时才启动恢复流程，所以启动到可用需要时间。这种方案适合对 RTO、RPO 容忍度较宽松的业务，比如日志、历史数据这类允许几小时窗口的场景。平时成本最低，最主要的开销是备份存储和网络传输；灾难时成本高，因为要拉一份完整备份、恢复、做数据校验。这个方案的边界是：如果业务不能容忍多小时停机，或数据丢失窗口需要在分钟以内，就得升级到下一个方案。

**指示灯**（pilot light）在灾备区域运行一套最小化的系统：只部署数据和核心组件，计算资源缩到最少。按本文的示意参数，平时开的容量约为生产峰值的 110%（数据和核心组件约占 10%），故障时扩容到全量。RPO 分钟级，RTO 几十分钟 [[3]](https://docs.aws.amazon.com/wellarchitected/latest/reliability-pillar/rel_planning_for_recovery_disaster_recovery.html)。指示灯存的是持续复制的数据加必要的配置，所以故障转移速度快，但需要可靠的自动扩容（SRE-13 会讲）。这个方案的假设是：灾备区的核心配置（数据库 schema、应用配置、DNS 记录等）能被快速激活并扩容到生产规模。如果激活过程不清楚、自动扩容系统不可信，故障时就会卡壳。指示灯适合数据量大但计算资源易弹缩的业务，比如流量驱动的 API 服务。对于有状态的中间件（消息队列、缓存），即使只开最小化配置，故障时也要验证它们能否扩到全量并保持一致性。

**温备**（warm standby）在灾备区域常开一套缩小规模但功能完整的系统。按示意参数取生产规模的 25%，平时总共开约 125% 的容量，故障时扩到 100%。RPO 秒级，RTO 分钟级 [[3]](https://docs.aws.amazon.com/wellarchitected/latest/reliability-pillar/rel_planning_for_recovery_disaster_recovery.html)。温备属于主备（active/passive）模式，灾备区域常态不承接生产流量，但应用与数据都已部署并运行，故障时能立即承接降级流量并迅速扩容到全量[[1]](https://docs.aws.amazon.com/whitepapers/latest/disaster-recovery-workloads-on-aws/disaster-recovery-workloads-on-aws.pdf)[[3]](https://docs.aws.amazon.com/wellarchitected/latest/reliability-pillar/rel_planning_for_recovery_disaster_recovery.html)。温备在故障时要兼顾两个动作：扩容和切流。需要扩容的幅度越大，对控制面（如 auto-scaling）的依赖就越重；相比之下，多活各区域常态就在处理流量，故障时只需切流，不需要临时扩容[[3]](https://docs.aws.amazon.com/wellarchitected/latest/reliability-pillar/rel_planning_for_recovery_disaster_recovery.html)。

**多站点多活**两个或多个地域都开满容量，常态就按某种比例分流。RPO 接近零，RTO 可能也接近零 [[3]](https://docs.aws.amazon.com/wellarchitected/latest/reliability-pillar/rel_planning_for_recovery_disaster_recovery.html)——因为故障区域流量快速自动转向其他区域。代价是平时要开约 200% 的容量（两个区域各自能扛全部流量，示意），还要解决数据一致性、跨域事务这类问题（SRE-14 讲）。这个方案最复杂，只有对可用性有极端要求或流量本身就要多地域分散的业务才用。

下表汇总四种策略的典型量级。RPO、RTO 两列是 AWS 文档给的量级，最后一列是本文的示意参数；具体工作负载的数字要靠演练实测。

![四种策略：RPO 从小时到接近零，平时开的容量从 100% 到 200%](assets/11-dr-objectives/fig-04.svg)

| 策略 | RPO 量级 | RTO 量级 | 平时开的容量（示意） |
|---|---|---|---|
| 备份恢复 | 小时级 | 24 小时以内 | 生产的 100%（仅备份存储） |
| 指示灯 | 分钟级 | 几十分钟 | 生产的约 110%（数据 + 核心） |
| 温备 | 秒级 | 分钟级 | 生产的约 125%（25% 实例数） |
| 多活 | 接近零 | 接近零 | 生产的 200%（两个区域都满） |

### 4.2 在 RTO/RPO 和成本间权衡

选择策略的本质是权衡 [[3]](https://docs.aws.amazon.com/wellarchitected/latest/reliability-pillar/rel_planning_for_recovery_disaster_recovery.html)。RTO、RPO 越小，恢复越快越可靠，但成本和复杂度也越高。核心是问三个问题：一，业务真的需要这么快吗？二，快到这个程度要多少钱？三，那笔钱值不值？

AWS 的容灾白皮书给了一条朴素的判断：如果恢复策略的成本高于故障造成的损失，就不该上，除非有监管这类其他驱动 [[1]](https://docs.aws.amazon.com/whitepapers/latest/disaster-recovery-workloads-on-aws/disaster-recovery-workloads-on-aws.pdf)。同一份白皮书建议，高关键的工作负载可以跨多个区域部署，配数据复制和持续备份 [[1]](https://docs.aws.amazon.com/whitepapers/latest/disaster-recovery-workloads-on-aws/disaster-recovery-workloads-on-aws.pdf)；Google Cloud 的容灾指南举的反例是合规类历史数据：不需要快速访问，较大的 RTO 加冷备就合适 [[9]](https://cloud.google.com/architecture/dr-scenarios-planning-guide)。

### 4.3 灾备侧平时开多少容量

架构决定了平时开多少容量。备份恢复是最省的，故障才启动，所以成本主要是备份存储的钱。指示灯要在灾备区常开最小配置，所以成本是生产的一个百分比加上存储复制的网络费——按示意参数约为生产峰值的 110%。温备按 25% 的规模常开，总量约 125%。多活两个区域都开满，各自独立扛全流量，约 200%。这些百分比只是为了比较量级，实际比例取决于哪些组件必须常开。

这个容量数字不只是资源成本问题，还关乎故障时的操作空间。温备平时开得越小，故障时需要扩容的幅度越大，对控制面的依赖就越重；相比之下多活只需切流，扩容这环在灾难时不用动 [[3]](https://docs.aws.amazon.com/wellarchitected/latest/reliability-pillar/rel_planning_for_recovery_disaster_recovery.html)。AWS 的说法是：温备平时预置的规模越大，RTO 越低，对控制面的依赖也越少 [[3]](https://docs.aws.amazon.com/wellarchitected/latest/reliability-pillar/rel_planning_for_recovery_disaster_recovery.html)。推到极端，灾备侧开到和生产一样大，就成了多活。

### 4.4 冷存储降低备份恢复的成本

备份恢复这种方案里，恢复时间要求如果不是很紧（允许分钟到小时级），可以用 Glacier 或 Glacier Deep Archive 这类冷存储，显著降低成本 [[1]](https://docs.aws.amazon.com/whitepapers/latest/disaster-recovery-workloads-on-aws/disaster-recovery-workloads-on-aws.pdf)。冷存储的代价是恢复速度慢，但对于合规数据这类"万一要查"的场景，通常可以接受这个代价。冷存储取回要分钟到小时级，所以它适合的是 RTO 本来就按小时算的数据；要按分钟恢复的数据放进冷存储，取回时间本身就超出了目标。

### 4.5 推论：从控制面依赖看策略的复杂度

温备和多活的关键差别在故障时需要多少控制面的配合。温备要求自动扩容系统能在灾难时可靠工作（SRE-13 讲健康检查怎么做的），还要验证扩容是否充分。多活则不需要这环——流量分流靠 load balancer，不涉及自动扩容，所以不依赖复杂的控制面逻辑。温备是介于备份和多活之间的折中，用较低的平时成本换 RTO 的改善，但这个折中要求控制面足够可靠。这个话题 SRE-12、13 还会展开。

四种策略决定的主要是 RTO 和平时的成本。RPO 跟着复制方式走：同一种策略可以配不同的复制方式，RPO 也就不同。

---

## 第 5 章 · RPO 由复制方式决定

RPO 是数据丢失窗口的上限，它由复制方式决定。同一个策略（比如都是温备），同步复制让已确认的写不丢，代价是每次写多等一个往返；异步复制写得快，丢失窗口等于切换那一刻的复制延迟。

### 5.1 同步复制保证零丢失但延迟更高

同步复制把变更同时写到多个位置，每一个写入都要等所有副本都确认后才返回成功，所以零丢失但延迟更高 [[10]](https://learn.microsoft.com/en-us/azure/well-architected/reliability/disaster-recovery)。

用一个示意的例子看成本：假设跨区域 RTT（round-trip time）是 70 毫秒，一个用户请求里有三次串行的提交，每次都要等远端副本确认，那么这个请求多出 70 × 3 = 210 毫秒。对延迟敏感的请求，多 210 ms 就可能超出它的延迟 SLO，所以同步复制不是每个场景都用得起。SRE-14 会按存储逐个算这笔延迟。

### 5.2 异步复制：RPO 由复制延迟决定

异步复制的思路反过来：先返回成功，后台慢慢复制。这样延迟低，但副本永远有一点延迟。AWS 提供持续的跨区域异步复制，使数据版本几乎实时在灾备区域可用 [[1]](https://docs.aws.amazon.com/whitepapers/latest/disaster-recovery-workloads-on-aws/disaster-recovery-workloads-on-aws.pdf)；多活下异步复制能做到接近零 RPO [[1]](https://docs.aws.amazon.com/whitepapers/latest/disaster-recovery-workloads-on-aws/disaster-recovery-workloads-on-aws.pdf)。

丢失量由切换那一刻的复制延迟决定。按示意参数，每秒 2,000 次已确认的写入，复制延迟 5 秒，那故障转移时最多丢掉这 5 秒里的写入，也就是 10,000 次。如果延迟飙升到 60 秒，就是 120,000 次。RPO 量的是"这一刻副本和主库之间有多少未复制的写入"。所以要盯的是复制延迟的高分位和最大值：平均延迟 1 秒、偶尔卡到 60 秒的链路，切换恰好发生在卡住的那一刻时，丢的就是 60 秒的写。

异步复制的前提是复制链路本身可靠。如果复制消费 lag 堆积或者复制线程崩溃，延迟会无限增长。所以要有告警：一旦复制延迟超过 RPO 目标，就得立刻响应，查清为什么卡住。常见原因包括网络拥塞（跨区域链路占满了）、目标库压力大（复制线程竞争资源）、源库写入突增（数据量变了但复制速度没跟上）。这些都需要事先有应对办法，不然 RPO 就是个数字。多活下异步复制能做到"接近零"而不是"零"，就是因为这些边界情况总会发生。

写成公式：

$$\text{最多丢失的写入} = \text{已确认写入速率} \times \text{切换时刻的复制延迟}$$

按每秒 2,000 次写入（示意），丢失量随复制延迟线性增长：

![异步复制切换时，丢失量等于那一刻的复制延迟](assets/11-dr-objectives/fig-05.svg)

| 复制延迟 | 最多丢失的写入次数 |
|---|---|
| 0.5 秒 | 1,000 |
| 5 秒 | 10,000 |
| 60 秒 | 120,000 |

### 5.3 日志型复制与时间点恢复

在数据库领域，PostgreSQL 展示了另一种复制方式：通过日志。PostgreSQL 维护写前日志（WAL），记录每个数据库修改 [[11]](https://www.postgresql.org/docs/current/continuous-archiving.html)。可以把文件系统级备份加 WAL 备份组合，重放 WAL 恢复到任意时刻 [[11]](https://www.postgresql.org/docs/current/continuous-archiving.html)——这就是时间点恢复（PITR）。重点是 PITR 时不需要完全一致的文件系统备份，任何不一致性会被 WAL 重放纠正 [[11]](https://www.postgresql.org/docs/current/continuous-archiving.html)。这让恢复变得很灵活：即使备份是在某个随机时刻拍的（不用等到事务完成），后续的 WAL 重放也能保证数据最终一致。

WAL 按 16 MB 的段文件组织，可以方便、廉价地传送到任意距离之外 [[12]](https://www.postgresql.org/docs/current/warm-standby.html)。PostgreSQL 支持通过连续归档实现高可用：主库运行持续归档模式，待机库运行持续恢复模式读主库的 WAL [[12]](https://www.postgresql.org/docs/current/warm-standby.html)，这就是温备或日志传送 [[12]](https://www.postgresql.org/docs/current/warm-standby.html)。日志传送把 WAL 记录从一个服务器移到另一个 [[12]](https://www.postgresql.org/docs/current/warm-standby.html)。待机库可以同时提供只读查询（hot standby），故障时提升为主库。

这个方案的优势是恢复精度高、成本低、故障转移快。劣势是需要外部存储 WAL（如果只在本地，故障时 WAL 也丢了），还要对 WAL 传送的可靠性有信心。待机库的状态必须持续跟上主库，否则故障时会丢这个 lag 窗口的数据。GitLab 2017 的事故就栽在这里：没有使用 WAL 归档，从库只能手工重新同步，恢复流程缺乏自动化 [[13]](https://about.gitlab.com/blog/2017/02/10/postmortem-of-database-outage-of-january-31/)。手工重新同步要有人现场理解并执行每一步，恢复用时和出错概率都取决于当时执行的人，这一点第 9 章读 GitLab 事故时还会看到。

### 5.4 异步复制的一致性问题

GitHub 2018 事件里，东岸集群有几秒钟的写入还没复制到西岸 [[14]](https://github.blog/2018-10-30-oct21-post-incident-analysis/)。最后没有用户数据丢失，但截至 10 月 30 日复盘发布时，几秒钟的数据库写入仍在人工核对 [[14]](https://github.blog/2018-10-30-oct21-post-incident-analysis/)。这说明异步复制切换的真实问题不只是"丢了多少数据"，而是"哪边的数据算数"。如果主库有东岸独有的 5 秒写入，灾备副本上没有，故障后选择西岸作为新主，那 5 秒数据就得人工对账或选择舍弃。这个问题属于数据一致性范畴，SRE-14 会展开讲。

现在只需知道：RPO 在切换那一刻变成了"哪个副本上的数据才被认为是真相"。如果有多个副本，每个上面的数据还不一样，恢复流程就得有办法选择权威数据源，这比单纯的"数据没丢"复杂多了。这种一致性问题在分布式系统中常见，所以要求强一致的系统用同步复制或仲裁（quorum）来保证一致性，代价是延迟或复杂度提升。这又回到了前面讲的权衡——要快要便宜，就得接受某种程度的一致性风险；反之就要付成本。RPO 只是这个权衡中"时间维度"的一个侧面，真实的恢复流程还要考虑数据的正确性。

同步复制不丢已确认的写，代价是每次写多等一个往返；异步复制快，丢失量等于切换那一刻的复制延迟；日志归档能恢复到某个时间点，前提是日志存在主库之外。无论哪种复制，都会把用户误删和应用写错的数据原样复制过去。

---

## 第 6 章 · 复制不能替代备份：逻辑错误会被一起复制过去

复制提供数据局部性和地点灾害防护，但防不了用户错误和应用层错误导致的数据丢失，不能作为备份的替代品 [[5]](https://sre.google/sre-book/data-integrity/)。复制和备份防的是不同的故障。

### 6.1 复制的防护范围与限制

"我们有比备份更好的东西：复制"这个想法很常见，但不对。复制确实有用：数据在地理上分散了，一个数据中心宕机不影响另一个，网络分割时有多个副本能用。但有几类故障复制防不住：用户不小心删除了重要数据、应用 bug 导致批量更新错误、黑客加密了主库，复制会把这些错误原样同步到副本。这时除了求助于备份（一份过去某个时刻的快照，里面没有这些错误），没有其他办法。

从控制面角度，复制系统通常假设主库上的数据是对的，只负责把它复制过去。复制线程几乎不做数据验证，这样才能保证性能。如果主库上已经写入了错误数据（无论是应用代码故意还是无意），复制就会毫不质疑地复制这个错误。反过来，备份是一个独立的"快照"，往往在离线或只读的位置，复制不了主库上发生的错误，除非手工覆盖备份（比如运维人员错误地覆盖了备份文件）。

### 6.2 数据丢失主要来自软件

Google 对 19 次数据恢复案例的分析发现，最常见的用户可见数据丢失原因是软件 Bug 造成的数据删除或引用完整性丧失 [[5]](https://sre.google/sre-book/data-integrity/)。高速开发时应用 bug 占绝大多数 [[5]](https://sre.google/sre-book/data-integrity/)。最具挑战的是低级损坏或删除，可能在数周至数月后才被发现 [[5]](https://sre.google/sre-book/data-integrity/)——等发现时，主库和所有副本上早已原样复制了这份坏数据。滚动备份还会悄悄把原文件里的损坏或恶意软件带进备份 [[15]](https://www.us-cert.gov/sites/default/files/publications/data_backup_options.pdf)。

这几条放在一起看，数据丢失的主要风险在逻辑层：机器坏了、网络断了，副本能顶上；数据本身写错了，副本里也是错的。为什么 bug 能藏几周到几个月？原因通常是：数据没有及时校验（检查一致性的流程不存在或太被动），或者影响是渐进的（先删一小部分，慢慢越来越多）。等到用户反馈、监控告警、人工发现时，早就晚了。低级损坏难就难在这里：它不像一次整表删除那样马上被发现。

### 6.3 存储层也会坏，勒索软件会猎备份

存储也不是完美的。41 个月观察中发现超过 40 万次校验和不匹配，其中 8% 在 RAID 重建时才发现，可能造成真实数据丢失——按 8% × 400,000 复算，是 32,000 次以上 [[16]](https://www.usenix.org/legacy/event/fast08/tech/full_papers/bairavasundaram/bairavasundaram.pdf)；论文还发现这些损坏彼此并不独立 [[16]](https://www.usenix.org/legacy/event/fast08/tech/full_papers/bairavasundaram/bairavasundaram.pdf)。同一块盘的位反转、RAID 重建时的校验和错误、跨盘的相关性，这些都会导致数据在存储层损坏。有些损坏只在特定操作（比如 RAID 重建）时才被发现，平时躲在那儿，等到真的需要恢复时才暴露。不做恢复演练，就不知道数据是不是真的还在。

勒索软件更直接。攻击者会寻找能访问到的备份并删除或加密 [[17]](https://www.cisa.gov/stopransomware/ransomware-guide)，所以要有离线、加密的备份 [[17]](https://www.cisa.gov/stopransomware/ransomware-guide)。在线备份这种"可访问"的备份，对勒索软件来说就是易拿。云存储的可靠性再高，只要能联网，恶意软件就可能找到它。3-2-1 规则里"离线"的那一份就是为此准备的：物理断开连接，勒索软件即使有网络权限也碰不到。

### 6.4 混用事务型和非事务型备份的陷阱

还有一个容易踩的坑：混用事务性和非事务性的备份恢复方案。如果主库一边在事务中更新数据，一边在做非事务型备份（比如简单地复制文件），恢复出的数据不一定正确 [[5]](https://sre.google/sre-book/data-integrity/)。数据库有 ACID 保证，但备份可能打破了这个保证。比如一个转账事务包括"从账户 A 扣款、给账户 B 加款"两步。如果备份在这两步之间进行，备份里就会看到"A 被扣了、B 还没加"的中间状态——线上不会出现这种状态。恢复时就得手工修复这种不一致性，要么回滚一步，要么手工补齐另一步，都容易出错。这是为什么数据库建议用 PITR（结合 WAL）而不是简单的文件复制做备份。

![复制和备份防的是不同的故障](assets/11-dr-objectives/fig-06.svg)

| 故障类型 | 复制能防？ | 备份能防？ |
|---|---|---|
| 区域灾难（机房断电、网络分区） | 是 | 是 |
| 存储损坏（单机校验和错误、RAID 失败 / 共享存储栈缺陷） | 部分（防单点损坏，防不了共享存储栈缺陷） | 是（需独立介质与校验） |
| 应用 bug 删除（逻辑错误） | 否 | 是 |
| 低级损坏（几周后才发现） | 否 | 是（如果保留期足够长） |
| 勒索软件（删除在线备份） | 否 | 是（如果有离线备份） |

这个表格总结了复制和备份的防护范围。复制防物理故障快，备份防逻辑故障和延迟故障。两者都不能少。SRE 书在数据完整性一章里明确说，复制不能替代备份 [[5]](https://sre.google/sre-book/data-integrity/)。

复制防的是一个地点坏掉，防不了数据本身被写错、存储悄悄损坏和勒索软件。这些情况要靠一份与主库隔开的、过去某个时刻的副本。有了备份，接下来的问题是备份放几层、每层留多久。留得太短，几周后才发现的损坏就没有干净的副本可用。

## 第 7 章 · 备份要分层，保留期从恢复场景倒推

上一章说复制挡不住逻辑错误，能挡住的是备份。备份要分几层：第一层备份频繁、恢复快，放在离数据最近的地方；越往后保留期越长、放得越远，防的是范围更大、发现得更晚的问题。每一层留多久，要从「错误多久才会被发现」倒推。

Google SRE 书里描述的分层是这样的。第一层是大量频繁、恢复快的备份，离在线数据最近，可能用相同或类似的存储技术[[5]](https://sre.google/sre-book/data-integrity/)，保留几小时到个位数天，恢复以分钟计。第二层在本地站点的随机访问分布式文件系统上保留较少的备份，保留期为个位数到低十位数天[[5]](https://sre.google/sre-book/data-integrity/)。后续备份层使用近线存储如专用磁带库和异地存储介质（磁带或磁盘驱动器），用于防护数据中心级故障[[5]](https://sre.google/sre-book/data-integrity/)。恢复快的快照成本高，只在存储实例内短期保留，更早的备份放进分布式存储保留更久[[5]](https://sre.google/sre-book/data-integrity/)。书里的总结是：最好的数据完整性策略是多层的，几种策略互为后备，合起来以合理的成本覆盖大范围的场景[[5]](https://sre.google/sre-book/data-integrity/)。

恢复场景决定了备份方法、频率、存放位置、保留期和可容忍的丢失量[[5]](https://sre.google/sre-book/data-integrity/)。其中保留期最容易定错，它至少要长于错误被发现所需的时间。在高速开发和隐私保护的背景下，应用中的 bug 是绝大多数数据丢失事件的来源[[5]](https://sre.google/sre-book/data-integrity/)。最具挑战的数据丢失变体涉及低级损坏或删除，可能在数周至数月后才被发现，增加恢复难度[[5]](https://sre.google/sre-book/data-integrity/)。如果只留 7 天的备份，当发现一个上个月引入的 bug 造成的数据删除时，所有备份都已经过期。

放在哪里，有一条流传很广的 3-2-1 规则：重要文件留 3 份（1 份主数据、2 份备份），放在 2 种不同的介质上，其中 1 份在异地[[15]](https://www.us-cert.gov/sites/default/files/publications/data_backup_options.pdf)。CISA 的勒索软件指南再加了一条：要有离线的备份[[17]](https://www.cisa.gov/stopransomware/ransomware-guide)。每一条都在防一类相关故障：如果所有备份都在线且能被访问，勒索软件可能一次性删除或加密所有备份。如果所有副本都用同一种存储技术，存储层的 bug（如校验和损坏）可能同时破坏所有副本。如果所有副本都在同一地点，一次数据中心级灾难可能摧毁所有备份。

SRE 书还讨论过数据不可用多久算「太长」：2011 年的一次 Gmail 事件说明，四天是很长的时间，也许「太长」了，此后他们认为 24 小时是划定数据不可用上限的一个好起点[[5]](https://sre.google/sre-book/data-integrity/)。这个 24 小时约束的是恢复速度，不是备份保留期；第一层备份本身通常保留几小时到个位数天[[5]](https://sre.google/sre-book/data-integrity/)，更深的层要按第 2 章的分级和数据损坏通常多久被发现来定，合规类的历史数据可以放进恢复慢、成本低的冷层。

层数和保留期定下来，存储成本可以先算一遍。示意：10 TB 的数据库，每天变化 2%，保留 30 天。如果每天拍摄一次全量备份，每个月需要 10 TB × 30 = 300 TB 的存储。如果改为每周拍摄一次全量备份加每天拍摄增量备份，需要 5 次全量 × 10 TB 加 25 次增量 × (10 TB × 2%) = 50 TB + 5 TB = 55 TB，省下约 82% 的存储。代价是恢复变长：要恢复到某一天，得先恢复最近的全量，再逐个回放之后的增量。PostgreSQL 的 WAL 归档把这个思路推到头[[12]](https://www.postgresql.org/docs/current/warm-standby.html)，基础备份加连续的日志，能恢复到任意时间点，第 9 章 GitLab 的事故里缺的正是这一层。

「从恢复场景倒推」落到纸面上，就是给每个场景写下它通常多久被发现、要退回多远、该由哪一层接住。下面是一张示意的表，发现时间一列要换成自己系统的实际数据，比如过去一年数据类事故从发生到被发现的最长间隔：

| 恢复场景 | 通常多久被发现（示意） | 由哪一层接住 | 这一层至少要留多久 |
|---|---|---|---|
| 误删一张表、一次坏的批量更新 | 几分钟到几小时 | 第一层：快照、时间点恢复 | 长于发现时间，几小时到个位数天 |
| 应用 bug 悄悄写坏一部分数据 | 几天到几周 | 第二层：分布式存储里的备份 | 覆盖最长的发现间隔，个位数到低十位数天 |
| 低级损坏、迟发现的删除 | 数周到数月 | 更深的层：近线、异地 | 按月计，并留有余量 |
| 整个站点或区域不可用 | 立即 | 异地的那一份 | 与上面各层并存，不单独定保留期 |
| 勒索软件加密在线副本 | 立即到数天 | 离线的那一份 | 长于攻击潜伏期 |

表里每一行都对应一条规则：保留期短于发现时间，这一层对这个场景就等于不存在。最后两行提醒的是另一个维度，备份防的不只是时间，也是空间和权限，异地和离线的那一份不能和在线数据共用同一组凭据。

![备份分三层：越近恢复越快，越远越能扛大灾](assets/11-dr-objectives/fig-07.svg)

分层回答的是备份放在哪、留多久：近处的层恢复快，管刚发生的错误；远处、冷存储的层便宜、留得久，管几周后才被发现的损坏和整个站点的灾难。可这些层是否真的能恢复，表上看不出来，只能恢复一次来证明。

## 第 8 章 · 能恢复才算有备份：恢复演练与带外校验

没人真正想要备份，大家想要的是恢复[[5]](https://sre.google/sre-book/data-integrity/)。没试过就当它是坏的[[6]](https://sre.google/sre-book/testing-reliability/)。一份从未被恢复过、或者恢复了却没检查数据对不对的备份，在灾难发生时能不能用，谁也说不准。可能出问题的地方包括：备份文件损坏，恢复脚本有 bug，恢复环境缺依赖，文档过时，会做恢复的人已经换了岗位。备份策略必须包含对备份的测试[[1]](https://docs.aws.amazon.com/whitepapers/latest/disaster-recovery-workloads-on-aws/disaster-recovery-workloads-on-aws.pdf)，以验证恢复可用性。这个测试要真的做一次恢复，不能只在纸上推演。

常见的反模式之一是恢复了备份却不查询数据来确认可用性[[7]](https://docs.aws.amazon.com/wellarchitected/latest/reliability-pillar/rel_backing_up_data_periodic_recovery_testing_data.html)。想象这个场景：恢复程序成功完成，报告没有错误，但实际恢复出的数据全是垃圾或不一致的。如果事前没有做过数据检查，这个问题只会在切换到灾备区域后才暴露出来，那时候已经太晚了。另一个反模式是假设从备份恢复所需的时间落在 RTO 内[[7]](https://docs.aws.amazon.com/wellarchitected/latest/reliability-pillar/rel_backing_up_data_periodic_recovery_testing_data.html)。恢复花多长时间不是假设出来的，是恢复过一次才知道的。示意：计划里写的 RTO 是 2 小时，演练一次才发现要 4 小时。AWS 的建议是定期把备份恢复到新位置并测试数据完整性[[7]](https://docs.aws.amazon.com/wellarchitected/latest/reliability-pillar/rel_backing_up_data_periodic_recovery_testing_data.html)。这个"新位置"的意思是与生产系统隔离的地方，比如一个测试环境或临时的云实例。恢复过去以后，要运行数据一致性检查、业务逻辑验证、乃至冒烟测试。

同时应定期演练到灾备区域的故障转移，以验证是否能满足 RTO 和 RPO 目标[[1]](https://docs.aws.amazon.com/whitepapers/latest/disaster-recovery-workloads-on-aws/disaster-recovery-workloads-on-aws.pdf)。这个演练可以是不中断的（切换后再切回来），也可以是破坏性的（真的用灾备区域接流一段时间）。应逐个测试每个系统组件以验证各项恢复流程的准确性[[8]](https://nvlpubs.nist.gov/nistpubs/Legacy/SP/nistspecialpublication800-34r1.pdf)。如果应用依赖多个数据库、缓存、文件存储，每一个都要单独演练，然后联合演练。演练时要测试从故障检测到应用恢复的整个链路：数据库切换要多久，应用重启要多久，缓存重建要多久。

恢复用时里最容易先算出来的是搬数据的时间。示意：10 TB 的数据库按 500 MB/s 恢复，要 20,000 秒，约 5.6 小时，已经超过 4 小时的 RTO。要在 4 小时内恢复同样的 10 TB，需要 694 MB/s；要在 1 小时内恢复，需要 2,778 MB/s。真实的吞吐取决于网络、磁盘和恢复工具的并行度，只有测过才知道。搬完数据还没完：校验、应用启动、缓存预热、流量切换都要算进同一个 RTO 预算里。GitHub 2018 年的事故里，光是恢复数 TB 的备份数据就花了几个小时[[14]](https://github.blog/2018-10-30-oct21-post-incident-analysis/)，而那些备份存放在远端的公有云对象存储里。在演练中，不仅要测试恢复本身能否成功，还要测试恢复后应用的真实性能、缓存的预热时间、依赖服务的就绪状态，以及从灾备区域切流到主区域的回切流程。

带外数据校验系统在数据质量恶化或丢失不可恢复前检测低级数据损坏[[5]](https://sre.google/sre-book/data-integrity/)。这是一套在用户看到问题之前发现问题的防线。它可能是定期校验备份中的文件完整性、计算和比较原始数据与恢复数据的校验和或哈希值、或者在恢复流程之外运行独立的业务数据验证查询。比如对于数据库备份，可以定期恢复到测试环境并运行 SQL 查询来检查是否存在逻辑一致性问题（如外键约束违反、业务规则破坏）。这样，损坏在还有完好的旧备份可用时就被发现，不会拖到要用备份的那天。厂商的恢复服务也建议定期做不中断的恢复和回切演练[[18]](https://docs.aws.amazon.com/drs/latest/userguide/what-is-drs.html)，以保持系统的恢复准备状态。演练时不必真的把生产流量切到灾备区域，可以在隔离的环境中做回切验证，然后再切回去。

演练除了验证流程，还给出实测的恢复用时和卡点。这些数要写进第 10 章的度量表，和 RTO、RPO 目标对比。示意：演练恢复花了 5 小时，RTO 目标是 4 小时，这 1 小时的差距要写进表里，并排上改进计划。演练的结果也是持续改进的基线。每次演练记录关键指标（恢复用时、数据丢失量、故障检测延迟、决策用时）、发现的问题、修复情况，与之前的演练结果对比，看改进有没有生效。演练后要写复盘文档，记录遇到的卡点、修复的缺陷、改进的建议。如果一年都没做过演练，或者演练失败过但没有修复根因，这个容灾方案在灾难真的来临时失效的风险就很高。把演练结果记进记录里，就能看到趋势是在改进还是在恶化。

把恢复从"计划"变成"能做"的分界线就在第一次真实演练。演练中的每一步都可能暴露问题：备份文件可能损坏无法读取；恢复脚本可能因为环境差异而失败；磁盘空间可能不足；网络可能成为瓶颈；应用启动时的初始化可能需要更长时间；依赖的其他服务可能还没恢复。这些问题在演练里发现，就不用等到灾难时才发现。演练包括：从备份中提取数据、在隔离环境中启动恢复过的系统、运行冒烟测试和数据一致性检查、最后清理临时资源。演练频率可以跟着第 2 章的分级走（建议）：等级越高、RTO 越紧，演练越频繁；系统或团队有大的变化后也要补一次。人员变动也要算进去，新加入值班的人至少完整参与一次恢复演练。

![10 TB 按 500 MB/s 恢复要 5.6 小时，超过 4 小时的 RTO](assets/11-dr-objectives/fig-08.svg)

自己的演练给出自己的实测；别人的事故报告则给出，在真实压力下这些时间会被拉长到多少。

## 第 9 章 · 读公开事故：数据丢失窗口和恢复用时

下面四起公开事故，触发都很小，恢复用时都很长。读它们时只抽四个数：多久检测到，多久做出决策，多久恢复，丢了多少数据。把这四个数和自己业务的 RTO、RPO 放在一起，就能看出哪些目标有实测撑着，哪些还只是愿望。

2017 年 1 月 31 日 GitLab.com 因生产数据库意外删除导致服务不可用[[13]](https://about.gitlab.com/blog/2017/02/10/postmortem-of-database-outage-of-january-31/)。具体来说，丢失了 17:20 UTC 至 00:00 UTC 之间对数据库的修改，包括项目、评论、用户账户、issue 和 snippet[[13]](https://about.gitlab.com/blog/2017/02/10/postmortem-of-database-outage-of-january-31/)。这个窗口是 6 小时 40 分钟。起因是一次修复复制的操作：本该删除从库的数据目录，结果删掉了主库的[[13]](https://about.gitlab.com/blog/2017/02/10/postmortem-of-database-outage-of-january-31/)。为什么丢的正好是 17:20 之后的数据？因为那天 17:20 前后，一名工程师为了做压测，给生产库拍了一份 LVM 快照并加载到预发布环境[[13]](https://about.gitlab.com/blog/2017/02/10/postmortem-of-database-outage-of-january-31/)；最后 GitLab.com 只能用这份预发布库的副本恢复，它跑在另一个区域、更慢的虚拟机上[[13]](https://about.gitlab.com/blog/2017/02/10/postmortem-of-database-outage-of-january-31/)。救场的是一份为别的目的临时做的拷贝，不是备份体系本身。GitLab.com 当时也没有用 WAL 归档，从库只能手动重新同步[[13]](https://about.gitlab.com/blog/2017/02/10/postmortem-of-database-outage-of-january-31/)，时间点恢复无从谈起。事后他们把 LVM 快照从每 24 小时一次改成每小时一次[[13]](https://about.gitlab.com/blog/2017/02/10/postmortem-of-database-outage-of-january-31/)。用第 5 章的话说，这次事故的 RPO 是由「碰巧有一份快照」决定的。

2017 年 2 月 28 日 AWS S3 经历了一次索引子系统故障[[19]](https://aws.amazon.com/message/41926/)。9 点 37 分，一名有权限的 S3 团队成员按既定 playbook 执行命令，本意是移除少量服务器，结果误删除了更多的服务器[[19]](https://aws.amazon.com/message/41926/)。S3 索引子系统管理所有对象的元数据和位置信息[[19]](https://aws.amazon.com/message/41926/)，对所有 GET、LIST、PUT、DELETE 请求都是必需的。从 9:37 AM PST 到 1:18 PM PST，index 子系统完全恢复、GET、LIST、DELETE 恢复正常，用了 3 小时 41 分钟；依赖 placement 子系统的 PUT API 到 1:54 PM PST 才恢复，整个 S3 恢复共耗时 4 小时 17 分钟[[19]](https://aws.amazon.com/message/41926/)。这次没有丢数据，时间花在两个子系统的全量重启上。AWS 介绍的快速恢复手段中最重要的方法之一，是把服务切成称为 cell 的小分区，事后他们将原定年内推进的索引子系统进一步分区提前到立即执行[[19]](https://aws.amazon.com/message/41926/)：一次要重启的范围变小，恢复用时也跟着变短。RTO 不只由流程决定，也由要恢复的单元有多大决定，SRE-12 会接着讲 cell。

2018 年 10 月 21 日，GitHub 美东网络枢纽和美东主数据中心之间断了网[[14]](https://github.blog/2018-10-30-oct21-post-incident-analysis/)。连接在 43 秒内恢复[[14]](https://github.blog/2018-10-30-oct21-post-incident-analysis/)，这 43 秒却引出一连串事件，造成 24 小时 11 分钟的服务降级[[14]](https://github.blog/2018-10-30-oct21-post-incident-analysis/)，持续时间约是触发的 2,025 倍。备份每 4 小时一次、存在公有云[[14]](https://github.blog/2018-10-30-oct21-post-incident-analysis/)。恢复数 TB 的备份数据花了几个小时[[14]](https://github.blog/2018-10-30-oct21-post-incident-analysis/)。事故中，东岸有几秒的写入没有复制到西岸，最终没有用户数据丢失，但截至 10 月 30 日复盘发布时，几秒钟的数据库写入仍在人工核对[[14]](https://github.blog/2018-10-30-oct21-post-incident-analysis/)。这几秒就是异步复制在一次切换里的 RPO，它没有变成丢数据，代价是事后的人工对账。在将主库切回美东的恢复过程中，仍有几十个数据库只读副本落后主库数小时，导致部分用户在事故期间看到不一致的数据[[14]](https://github.blog/2018-10-30-oct21-post-incident-analysis/)。推论：如果只能靠备份恢复，每 4 小时一次的备份意味着最多丢 4 小时的写入，备份间隔就是这种恢复方式下 RPO 的上限。

2023 年 4 月 25 日，Google Cloud europe-west9 区域先漏水、后起火。16:46（美西时间），一个数据中心的冷却系统水管漏水[[4]](https://status.cloud.google.com/incidents/dS9ps52MUnxQfyDGPfkY)。17:31，工程师收到告警，发现一个集群可能受漏水严重影响[[4]](https://status.cloud.google.com/incidents/dS9ps52MUnxQfyDGPfkY)。漏水到告警用了 45 分钟。工程师在 18:37 决定预防性地给受漏水影响的这个集群全部设备断电（19:42 完成断电）[[4]](https://status.cloud.google.com/incidents/dS9ps52MUnxQfyDGPfkY)。从告警到这个决定又过了 66 分钟。之后 19:14 检测到烟雾[[4]](https://status.cloud.google.com/incidents/dS9ps52MUnxQfyDGPfkY)，22:45 大楼灭火系统水源耗尽[[4]](https://status.cloud.google.com/incidents/dS9ps52MUnxQfyDGPfkY)。物理设施的恢复花费了更长的时间。区域 Spanner 在 2023-04-26 12:47（次日下午）恢复[[4]](https://status.cloud.google.com/incidents/dS9ps52MUnxQfyDGPfkY)，IAM 在 14:42 恢复[[4]](https://status.cloud.google.com/incidents/dS9ps52MUnxQfyDGPfkY)。从漏水到区域 Spanner 恢复约 20 小时。区域服务恢复得这么慢，报告给的原因是 europe-west9 由三栋冷却、供电、网络各自独立的楼组成[[4]](https://status.cloud.google.com/incidents/dS9ps52MUnxQfyDGPfkY)，但区域 Spanner 的副本没有在三栋楼之间正确分布，受影响的楼断电后无法保持仲裁[[4]](https://status.cloud.google.com/incidents/dS9ps52MUnxQfyDGPfkY)。副本数是够的，摆放不对，三栋楼的独立性就没用上。这类问题在设计文档里看不出来，要在演练或定期核对副本摆放时才会暴露。

![四起公开事故：触发很小，恢复用时很长](assets/11-dr-objectives/fig-09.svg)

四起事故放在一起看：GitLab 的数据丢失窗口 6 小时 40 分钟，由一份碰巧存在的快照决定；S3 的 index 子系统恢复用了 3 小时 41 分钟（含 placement 子系统与 PUT API 共 4 小时 17 分钟），由要重启的子系统有多大决定；GitHub 43 秒的断网换来 24 小时 11 分钟的降级，其中几个小时花在从远端恢复备份；europe-west9 约 20 小时，卡在副本摆放上。如果你的业务把某类事件的 RTO 写成 1 小时，而恢复路径要从远端拉几 TB 的备份，这个目标就还没有实测撑着。

每起事故的改进方向各自落在后面的篇目里：WAL 归档和副本摆放是 SRE-14 数据面的内容，cell 是 SRE-12，切流和回切是 SRE-13。它们共同的前提是把目标和实测并排写下来。

## 第 10 章 · 按业务、按事件类型列出容灾目标、实测与差距

前九章把目标、策略、复制、备份和演练分开讲了。落到日常，它们要汇成一张表：每个业务在每类事件下，目标是多少，上次演练实测是多少，差多少，谁负责把差距补上。这张表里记的是目标与现状的对照。

### 10.1 表里有哪些列

一个业务的容灾目标至少要按事件类型拆开。AWS 的建议是按事件影响一个可用区还是整个区域，分别定 RTO 和 RPO [[2]](https://docs.aws.amazon.com/wellarchitected/latest/reliability-pillar/rel_planning_for_recovery_objective_defined_recovery.html)；第 6 章说了数据本身被写坏是第三类事件，它的恢复靠备份，不靠切换。三类事件走的恢复路径完全不同：可用区故障靠同一区域里的冗余容量顶上，区域故障要切到另一个区域，数据损坏要从某个时间点的备份恢复，还要先查清坏数据从哪一刻开始。用一个数字概括三条路径，等于把最慢的那条隐藏了。

表的列建议这样定（作者整理）：

| 栏目 | 填什么 | 从哪来 |
|---|---|---|
| 业务 / 等级 | 业务名，关键、高、中、低 | 第 2 章的业务影响分析 |
| 事件类型 | 可用区、区域、数据损坏 | 本章 |
| RTO 目标 / RPO 目标 | 每类事件各一对 | 第 2、3 章 |
| 上次演练日期 | 没演练过就写“未演练” | 第 8 章 |
| 实测恢复用时 / 实测丢失窗口 | 演练计时、复制延迟或备份时间点推出 | 第 5、8 章 |
| 差距 | 实测 − 目标 | 本章 |
| 下游依赖 | 依赖的数据库、队列和云服务各自的恢复能力 | 本章 10.3 |
| 负责人 / 改进项 | 谁补差距、到哪天 | 第 8 章 |

### 10.2 一张示意表

下面三行全部是示意数字：

| 业务（等级） | 事件类型 | RTO 目标 | RPO 目标 | 实测恢复 | 实测丢失 | 差距 |
|---|---|---|---|---|---|---|
| 订单（关键） | 可用区故障 | 15 分钟 | 1 分钟 | 12 分钟 | 0.5 分钟 | 达标 |
| 订单（关键） | 区域故障 | 1 小时 | 5 分钟 | 2.5 小时 | 3 分钟 | RTO 差 1.5 小时 |
| 报表（低） | 数据损坏 | 24 小时 | 24 小时 | 未演练 | 未演练 | 未知 |

![容灾度量表按业务和事件类型列，目标和实测并排](assets/11-dr-objectives/fig-10.svg)

*来源：本文整理（示意）*

第二行的差距是 2.5 − 1 = 1.5 小时。读这张表要注意三件事。第一，同一个业务的两行结论相反：可用区故障达标，区域故障差了 1.5 小时；如果合并成一句“订单系统的 RTO 达标率 50%”，读的人既不知道差在哪条路径，也不知道差多少。第二，第三行写“未知”比写一个估计值诚实：没有演练过的恢复路径，按 SRE 书的说法应当假定它是坏的 [[6]](https://sre.google/sre-book/testing-reliability/)。第三，RPO 一栏的实测值要写明怎么来的：区域故障那一行的 3 分钟，可以来自演练时测到的复制延迟，也可以来自备份的时间点，两种来源的可信度不同。

### 10.3 实测要分段，下游依赖要列进来

实测恢复用时只记一个总数，找不到该改哪一段。建议把演练计时拆成检测与通知、决策、灾备侧启动、数据校验、切流五段。示意：一次演练检测与通知 10 分钟、决策 0 分钟（演练时提前授权）、启动 25 分钟、校验 10 分钟、切流 5 分钟，合计 50 分钟，比 45 分钟的 RTO 多 5 分钟；超出的部分落在启动这一段，改进项就该针对启动，而不是去压告警。第 3 章算过 europe-west9 的时间线：从漏水到告警 45 分钟，从告警到断电决策又 66 分钟；演练时提前授权会把决策这一段压成 0，真实事故里却不会，所以演练实测要加上真实事故里决策可能占的时间，才能和 RTO 比。

演练用的数据量要和线上一致。第 8 章的算例里，10 TB 按 500 MB/s 恢复要 5.56 小时；如果演练只拿 1 TB，测出来是 0.56 小时，约 33 分钟，会让人以为 1 小时的 RTO 够用。GitHub 2018 年的事故里，恢复数 TB 的备份花了几个小时 [[14]](https://github.blog/2018-10-30-oct21-post-incident-analysis/)，这是线上真实规模下的用时。

表里还要有一列下游依赖。工作负载的恢复目标必须在下游依赖的恢复能力范围内才能达到 [[2]](https://docs.aws.amazon.com/wellarchitected/latest/reliability-pillar/rel_planning_for_recovery_objective_defined_recovery.html)。示意：应用层定了 RPO 5 分钟，底层数据库只有每 15 分钟一次的备份、没有持续复制，那么数据损坏这一行的 RPO 最多只能做到 15 分钟，表里的 5 分钟就是一个达不到的数。用云服务时，责任还要再分一层：云厂商负责云本身的韧性，用户负责自己放在云上的应用和数据的韧性 [[1]](https://docs.aws.amazon.com/whitepapers/latest/disaster-recovery-workloads-on-aws/disaster-recovery-workloads-on-aws.pdf)。所以每个用到的托管服务，它在可用区和区域故障下能给出什么恢复能力，要查清楚写进依赖一栏。有的云厂商提供了专门的服务，让用户定义韧性目标并对照现状评估 [[20]](https://docs.aws.amazon.com/resilience-hub/latest/userguide/what-is.html)；工具能帮着出报告，填进去的目标还是要来自业务影响分析。

### 10.4 粒度：不合并成一个“全站 RTO”

这本书反复用的粒度规则在这里同样适用：不同业务、不同事件类型的达成情况分行记，不合并成一个“全站 RTO 30 分钟”。合并以后，关键业务在区域故障下差 1.5 小时这种缺口会被别的达标行平均掉。汇总可以做，但只能做成“有多少行未演练、有多少行有差距”这样的计数，每一个计数都能点回到具体的行。

差距一栏不为空的行，要变成带负责人和截止日期的改进项，并写进下一次演练的验收条件：示意表第二行的改进项可以是“灾备侧预先启动数据库副本，下次演练区域切换实测不超过 1 小时”。改完以后用同一个演练再测一次，实测值覆盖旧值。

差距一旦出现，接下来要问的是用什么架构去补，下一篇 SRE-12 从冗余的几种形态讲起。

## 第 11 章 · 反模式与边界

| 现象 | 为什么错 | 改法 |
|---|---|---|
| 给某个工作负载定了 RTO，但从没跟其他依赖业务商量过 | RTO 和 RPO 是对整个链路的承诺。上游可能依赖下游快速恢复才能保证自己的 SLA。定目标前必须了解你的上下游、确认下游能撑得住你的需求 | 每个业务梳理自己的依赖链，确保下游依赖的恢复时间短于自己的 RTO；这个依赖关系要写进度量表 |
| 把 RTO 或 RPO 定成零 | AWS 把零恢复时间、零数据丢失列为反模式：对具体工作负载配置可能不可实现。检测、决策、切换通常都要时间，不顾业务需求硬定成零往往难以达成或代价极高 [[2]](https://docs.aws.amazon.com/wellarchitected/latest/reliability-pillar/rel_planning_for_recovery_objective_defined_recovery.html) | RTO 里先留出检测和决策的时间。europe-west9 的事故里从漏水到告警 45 分钟、从告警到断电决策又 66 分钟（第 3 章）；目标定出来以后，用演练实测检验 |
| 目标比实际业务需求更严 | 更严的目标要更贵的基础设施、更复杂的恢复流程。按第 4 章的示意参数，多活平时开约 200% 的容量，温备约 125%。如果业务能容忍 4 小时停机，定 2 小时的 RTO 会逼出更贵、更复杂的恢复实现 [[2]](https://docs.aws.amazon.com/wellarchitected/latest/reliability-pillar/rel_planning_for_recovery_objective_defined_recovery.html) | 通过业务影响分析定目标，而不是靠感觉或"看起来很保险"。估算停机和丢数据的损失，再算恢复方案的成本；成本高于损失就不该实施，除非有监管这类其他驱动 [[1]](https://docs.aws.amazon.com/whitepapers/latest/disaster-recovery-workloads-on-aws/disaster-recovery-workloads-on-aws.pdf) |
| "我们有异步复制，所以不用备份" | 复制防不了应用层的 bug——当应用 bug 在主库把数据删了，复制会把这个删除同时送到灾备库。最常见的用户数据丢失正是软件 bug 造成的删除或引用完整性丧失 [[5]](https://sre.google/sre-book/data-integrity/) | 复制和备份防的是不同的故障。复制防地区故障，备份防软件错误、低级损坏、勒索软件。两个都要有 [[5]](https://sre.google/sre-book/data-integrity/) |
| 备份保留期短于问题被发现的时间 | 最难处理的是低级损坏或删除，可能在上线数周到数月后才被发现 [[5]](https://sre.google/sre-book/data-integrity/)。示意：备份只留 7 天，第 20 天才发现第 1 天起的损坏，所有备份里都已经是坏数据 | 保留期从恢复场景倒推（第 7 章）：至少覆盖从问题引入到被发现的时间；对低级损坏，要有一层保留到月级的备份 |
| 恢复了备份，但没有任何人检查数据的正确性就直接切回去了 | 备份里可能存在低级损坏、静默的数据不一致。用户看到坏数据才发现问题时已经太晚了。AWS 把“恢复了备份却不查数据”列为反模式 [[7]](https://docs.aws.amazon.com/wellarchitected/latest/reliability-pillar/rel_backing_up_data_periodic_recovery_testing_data.html) | 恢复到新位置后要做数据校验——建议对关键表核对行数、对账务数据做余额对账、对时间序列检查是否有断档，并把校验写进演练步骤 [[7]](https://docs.aws.amazon.com/wellarchitected/latest/reliability-pillar/rel_backing_up_data_periodic_recovery_testing_data.html) |
| 假设从备份恢复的用时落在 RTO 内 | 恢复数据只是恢复中的一步。从备份启动一个 10 TB 的数据库副本，按 500 MB/s 的速度要 5.56 小时，已经超过了 1 小时的 RTO。而且还没算告警、决策、网络切换、应用验证的时间。这是在假设恢复速度"一定会"在目标内 [[7]](https://docs.aws.amazon.com/wellarchitected/latest/reliability-pillar/rel_backing_up_data_periodic_recovery_testing_data.html) | 把恢复时间测出来。用实际的备份做演练，真的恢复一次，计时。如果计时结果超过 RTO，说明 RTO 需要调整，或者恢复架构需要改进（比如分片恢复、预热副本等）。AWS 建议定期演练到灾备区域的故障转移，验证 RTO 和 RPO 能否达到 [[1]](https://docs.aws.amazon.com/whitepapers/latest/disaster-recovery-workloads-on-aws/disaster-recovery-workloads-on-aws.pdf) |
| 备份存储放在线上可访问的地方，或者备份可以被应用层权限访问 | 勒索软件会找到可访问的备份并删除或加密，使恢复变得不可能 [[17]](https://www.cisa.gov/stopransomware/ransomware-guide) | CISA 的建议是关键数据保留离线、加密的备份，并定期测试可用性和完整性；作者建议再加一层权限隔离：能删备份的权限不交给生产应用的身份 [[17]](https://www.cisa.gov/stopransomware/ransomware-guide) |
| 以为副本数够了就能扛住一个故障域 | europe-west9 有三栋冷却、供电、网络各自独立的楼 [[4]](https://status.cloud.google.com/incidents/dS9ps52MUnxQfyDGPfkY)，但区域 Spanner 的副本没有在三栋楼之间正确分布，受影响的楼断电后无法保持仲裁 [[4]](https://status.cloud.google.com/incidents/dS9ps52MUnxQfyDGPfkY) | 把副本摆放写成可检查的规则（例如每个故障域最多一份），部署后核对实际摆放；再用演练验证丢一个故障域时仲裁还在（SRE-14、SRE-16） |

这些反模式有一个共同点：目标停在纸面上，没有变成实测。度量表能暴露其中一部分，剩下的要靠恢复演练的计时和数据校验说出来。

边界有三条。第一，第 4 章四种策略的 RPO、RTO 量级是 AWS 文档给的典型范围 [[3]](https://docs.aws.amazon.com/wellarchitected/latest/reliability-pillar/rel_planning_for_recovery_disaster_recovery.html)，具体到一个工作负载，要看它的架构、数据量和切换自动化的程度，量级只能用来选方向，不能代替实测。第二，本篇的示意数字只用来演示怎么算：异步复制延迟 5 秒时最多丢 10,000 次写入，前提是每秒 2,000 次已确认的写入；写入量是每秒 20 万次时，同样 5 秒就是 100 万次。照做时换成自己系统的写入速率、数据量和带宽再算一遍。第三，备份分层（本地快照、本地分布式文件系统里保留个位数到十几天的备份、磁带和异地介质）是 Google 公开的做法 [[5]](https://sre.google/sre-book/data-integrity/)，层数和每层的保留期要从自己的恢复场景倒推，不能照抄。

## 第 12 章 · Runbook：给一个业务定 RTO/RPO 并验证的清单

### 第一组：定义目标和事件类型

- [ ] 梳理这个业务依赖的上下游系统，列出系统名称、各自提供的 RTO/RPO、所在云账户、所在地域；判定：产出依赖容灾表，标出木桶最短板依赖
- [ ] 按"关键""高""中""低"分级这个业务，根据业务影响分析确定可用区故障下的 RTO 和 RPO（单位精确到分钟）；判定：分级与分钟级 RTO/RPO 经业务与 SRE 双方签字确认
- [ ] 为同一业务分别定义区域故障下的 RTO 和 RPO（通常比可用区故障宽松，范围在小时级）；判定：文档单列区域级故障目标且不与可用区级混用
- [ ] 为同一业务定义数据损坏（bug、勒索软件）场景的 RPO（恢复点）和恢复验证的交付标准（如"无数据丢失""丢失不超过 1 小时的写入"）；判定：写明逻辑损坏场景的最大可接受回退时间窗与校验口径

### 第二组：选择和验证恢复策略

- [ ] 对照四种策略（备份恢复、指示灯、温备、多活）各自的 RPO/RTO 量级和平时开的容量成本，列出"如果选 A 策略花费 X 年成本，能达到 RTO Y/RPO Z"的对照表；判定：评审文档包含至少两种候选策略的成本与恢复指标对照表
- [ ] 计算恢复损失（单位时间停机的业务收入损失或成本）和恢复策略的年成本，确认选定策略的成本不高于期望损失；如果高于，要么调整 RTO/RPO，要么换更便宜的策略；判定：给出年化容灾投入与停机期望损失的书面测算结论
- [ ] 文档化灾备侧需要平时开的容量——如果选温备策略且要达到 15 分钟的 RTO，计算灾备侧要维持多少百分比的线上容量；判定：灾备侧常驻容量比例写入容量表并已在资源池预留

### 第三组：数据保护设计

- [ ] 配置复制延迟告警，阈值低于 RPO 目标、留出处理时间（建议：RPO 5 分钟时，延迟超过 1 分钟就告警，理由是留 4 分钟给人处理）；判定：告警规则存在，且演练时触发过
- [ ] 配置时间点恢复（PITR）能力，确认 WAL 或日志保留期至少长于预期的 bug 发现时间（查询过往 bug 修复周期）；判定：实测可恢复到保留期内任意指定分钟的时间点
- [ ] 配置分层备份：第一层频繁且快速恢复（本地快照、每隔数小时）；第二层保留 10+ 天用于中期恢复；第三层离线或冷存储用于防范勒索和极端灾难；判定：三层备份任务均有成功运行记录与周期恢复抽检报告
- [ ] 确保备份离线，或者至少在权限和网络隔离的环境；备份本身加密；备份可被删除的权限只有安全和 SRE 团队持有；判定：生产账号权限策略验证无法直接删除或篡改隔离备份

### 第四组：恢复演练与记录

- [ ] 给每一行定演练频率（建议：关键业务可用区故障每季度一次、区域故障每半年一次），每次都计时并校验数据；判定：表里每行都有上次演练日期，没有超期的行
- [ ] 恢复演练步骤包括：(1) 启动灾备区的应用和数据库；(2) 在灾备区做数据一致性检查（COUNT、余额对账、关键字段采样校验等）；(3) 分段计时对比 RTO，明确指出哪一段是瓶颈；(4) 执行回切，并再次验证主区数据一致；(5) 记录演练的所有关键指标、偏差和改进项；判定：演练报告完整包含分段耗时、数据对账结果与回切验证记录
- [ ] 建立容灾度量表，行的粒度是"业务+事件类型"的组合（如"订单系统-可用区故障"是一行），列包括：RTO 目标、RPO 目标、最近演练日期、实际恢复用时、实际数据丢失窗口、差距（实测-目标）、负责人；使用这个表格推动改进的优先级排序；判定：度量表全字段非空并纳入季度复查
- [ ] 如果某个场景的实测超过目标，启动改进项并追踪关闭。改进可能包括：优化告警延迟、加速数据库恢复（如预启动灾备侧副本）、增加灾备容量减少启动时间、或调整 RTO/RPO 使其更符合实际能力。改进后下一个演练周期要再测一遍以验证效果；判定：所有实测超标项均有绑定截止日的工单并在下轮演练复测闭环

演练还会发现架构上的问题。europe-west9 的副本摆放问题在真实断电之前没有被发现；如果演练里模拟过“一栋楼整体断电”，仲裁丢失就会提前暴露。这类故障注入演练从非关键业务、小范围开始，修好暴露的问题后再扩大到关键业务，具体做法见 SRE-16。

## 已知局限与修订记录

1. **量级是厂商给的典型值**：第 4 章四种策略的 RPO / RTO 量级来自 AWS 的白皮书和 Well-Architected 文档，是厂商给的典型范围，具体工作负载要用演练实测。
2. **算例是示意**：异步复制的丢写量、恢复吞吐、备用容量和备份存储量都用示意参数算出，照做时换成自己系统的写入速率、数据量和带宽。
3. **一家的做法**：备份分层和保留期的做法来自 Google 公开的指南，是一家云厂商的建议，其他平台的术语和能力不同。
4. **公开事故只看报告写了什么**：第 9 章的时间线和丢失窗口取自各家公开报告，报告没写的细节（例如内部决策过程）本文不推测。
5. **没有覆盖的部分**：本篇没有展开合规要求（行业监管对 RTO / RPO 的硬性规定）、备份加密与密钥管理，以及跨云的容灾，后者见 SRE-22。

修订记录：2026-11-28 初版。

## 参考文献

按正文首次引用顺序编号，资料核对于 2026 年 11 月。

[1] AWS. Disaster Recovery of Workloads on AWS: Recovery in the Cloud. AWS Whitepapers (2021, updated 2022) [https://docs.aws.amazon.com/whitepapers/latest/disaster-recovery-workloads-on-aws/disaster-recovery-workloads-on-aws.pdf](https://docs.aws.amazon.com/whitepapers/latest/disaster-recovery-workloads-on-aws/disaster-recovery-workloads-on-aws.pdf)

[2] AWS. Well-Architected Reliability Pillar, REL13-BP01 Define recovery objectives for downtime and data loss (2024) [https://docs.aws.amazon.com/wellarchitected/latest/reliability-pillar/rel_planning_for_recovery_objective_defined_recovery.html](https://docs.aws.amazon.com/wellarchitected/latest/reliability-pillar/rel_planning_for_recovery_objective_defined_recovery.html)

[3] AWS. Well-Architected Reliability Pillar, REL13-BP02 Use defined recovery strategies to meet the recovery objectives (2024) [https://docs.aws.amazon.com/wellarchitected/latest/reliability-pillar/rel_planning_for_recovery_disaster_recovery.html](https://docs.aws.amazon.com/wellarchitected/latest/reliability-pillar/rel_planning_for_recovery_disaster_recovery.html)

[4] Google Cloud. Multiple Google Cloud services in the europe-west9-a zone are impacted (2023) [https://status.cloud.google.com/incidents/dS9ps52MUnxQfyDGPfkY](https://status.cloud.google.com/incidents/dS9ps52MUnxQfyDGPfkY)

[5] Google. Data Integrity. Google SRE Book [https://sre.google/sre-book/data-integrity/](https://sre.google/sre-book/data-integrity/)

[6] Google. Testing for Reliability. Google SRE Book [https://sre.google/sre-book/testing-reliability/](https://sre.google/sre-book/testing-reliability/)

[7] AWS. Well-Architected Reliability Pillar, REL09-BP04 Perform periodic recovery of the data to verify backup integrity and processes (2024) [https://docs.aws.amazon.com/wellarchitected/latest/reliability-pillar/rel_backing_up_data_periodic_recovery_testing_data.html](https://docs.aws.amazon.com/wellarchitected/latest/reliability-pillar/rel_backing_up_data_periodic_recovery_testing_data.html)

[8] NIST. Contingency Planning Guide for Federal Information Systems. NIST SP 800-34 Rev.1 (2010) [https://nvlpubs.nist.gov/nistpubs/Legacy/SP/nistspecialpublication800-34r1.pdf](https://nvlpubs.nist.gov/nistpubs/Legacy/SP/nistspecialpublication800-34r1.pdf)

[9] Google Cloud. Disaster recovery planning guide, Architecture Center (2024) [https://cloud.google.com/architecture/dr-scenarios-planning-guide](https://cloud.google.com/architecture/dr-scenarios-planning-guide)

[10] Microsoft. Azure Well-Architected Framework, Architecture strategies for disaster recovery (2025) [https://learn.microsoft.com/en-us/azure/well-architected/reliability/disaster-recovery](https://learn.microsoft.com/en-us/azure/well-architected/reliability/disaster-recovery)

[11] PostgreSQL. Continuous Archiving and Point-in-Time Recovery. PostgreSQL 19 Documentation (2026) [https://www.postgresql.org/docs/current/continuous-archiving.html](https://www.postgresql.org/docs/current/continuous-archiving.html)

[12] PostgreSQL. Log-Shipping Standby Servers. PostgreSQL 19 Documentation (2026) [https://www.postgresql.org/docs/current/warm-standby.html](https://www.postgresql.org/docs/current/warm-standby.html)

[13] GitLab. Postmortem of database outage of January 31. GitLab Blog (2017) [https://about.gitlab.com/blog/2017/02/10/postmortem-of-database-outage-of-january-31/](https://about.gitlab.com/blog/2017/02/10/postmortem-of-database-outage-of-january-31/)

[14] GitHub. October 21 post-incident analysis. GitHub Blog (2018) [https://github.blog/2018-10-30-oct21-post-incident-analysis/](https://github.blog/2018-10-30-oct21-post-incident-analysis/)

[15] US-CERT. Data Backup Options. Carnegie Mellon University (2012) [https://www.us-cert.gov/sites/default/files/publications/data_backup_options.pdf](https://www.us-cert.gov/sites/default/files/publications/data_backup_options.pdf)

[16] Bairavasundaram et al. An Analysis of Data Corruption in the Storage Stack. USENIX FAST (2008) [https://www.usenix.org/legacy/event/fast08/tech/full_papers/bairavasundaram/bairavasundaram.pdf](https://www.usenix.org/legacy/event/fast08/tech/full_papers/bairavasundaram/bairavasundaram.pdf)

[17] CISA, MS-ISAC. #StopRansomware Guide (2023) [https://www.cisa.gov/stopransomware/ransomware-guide](https://www.cisa.gov/stopransomware/ransomware-guide)

[18] AWS. What is Elastic Disaster Recovery. AWS Elastic Disaster Recovery User Guide (2024) [https://docs.aws.amazon.com/drs/latest/userguide/what-is-drs.html](https://docs.aws.amazon.com/drs/latest/userguide/what-is-drs.html)

[19] AWS. Summary of the Amazon S3 Service Disruption in the Northern Virginia (US-EAST-1) Region (2017) [https://aws.amazon.com/message/41926/](https://aws.amazon.com/message/41926/)

[20] AWS. What is AWS Resilience Hub. AWS Resilience Hub User Guide (2024) [https://docs.aws.amazon.com/resilience-hub/latest/userguide/what-is.html](https://docs.aws.amazon.com/resilience-hub/latest/userguide/what-is.html)

---

上一篇：[SRE-10｜地基｜容量与过载：排队论、利用率与压测](./10-capacity-overload.md) · [目录](./README.md) · 下一篇：[SRE-12｜韧性｜多活与单元化：从主备到 cell 架构](./12-multi-active-cells.md)
