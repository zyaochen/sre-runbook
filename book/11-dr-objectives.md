# SRE-11｜韧性｜容灾的目标：RTO/RPO、容灾等级与成本

> RTO 与 RPO 是容灾设计的两个核心目标，必须先由业务影响分析定出可容忍的中断时长与数据丢失窗口，再按目标选择策略，目标越紧成本越陡。RTO 预算包含检测、通知与决策耗时；复制不能替代备份；任何目标只有经恢复演练实测才算数。
>
> 给业务填写 RTO 和 RPO 时，常见误区包括照抄他人数或硬写"零"、以为跨区域复制就能省去备份、以及从未完整恢复过每日备份。本文从业务影响分析与 RTO 时间预算切入，拆解四种容灾策略、复制与备份分工、备份分层、恢复演练及四起公开事故，需具备 SRE-02 的 SLO 与 SRE-03 的故障域基础，文中公开数据核对于 2026 年 11 月。

## 核心结论

- **RTO、RPO 从业务影响分析推导，并按故障类型（可用区 vs 区域）分开设定 [[1]](https://docs.aws.amazon.com/whitepapers/latest/disaster-recovery-workloads-on-aws/disaster-recovery-workloads-on-aws.pdf)**。需为每个工作负载单独定义 RTO 和 RPO [[1]](https://docs.aws.amazon.com/whitepapers/latest/disaster-recovery-workloads-on-aws/disaster-recovery-workloads-on-aws.pdf)，并针对可用区故障与区域故障分别取值 [[2]](https://docs.aws.amazon.com/wellarchitected/latest/reliability-pillar/rel_planning_for_recovery_objective_defined_recovery.html)。
- **目标越紧成本越陡**。AWS 将四种容灾策略按成本与复杂度递增排列 [[1]](https://docs.aws.amazon.com/whitepapers/latest/disaster-recovery-workloads-on-aws/disaster-recovery-workloads-on-aws.pdf)：备份恢复（RPO 小时级、RTO 24 小时以内）、指示灯（RPO 分钟级、RTO 几十分钟）、温备（RPO 秒级、RTO 分钟级）、多区域多活（RPO 接近零、RTO 可能为零） [[3]](https://docs.aws.amazon.com/wellarchitected/latest/reliability-pillar/rel_planning_for_recovery_disaster_recovery.html)。按第 4 章示意参数，常备总容量从 100% 升至 200%；若恢复成本高于业务停机损失且无监管要求，就不应实施 [[1]](https://docs.aws.amazon.com/whitepapers/latest/disaster-recovery-workloads-on-aws/disaster-recovery-workloads-on-aws.pdf)。
- **RTO 先被检测、通知与决策消耗**。1 小时 RTO 里，发现故障、通知值班、升级研判与拍板都要先占去时间，剩余部分才留给恢复执行 [[1]](https://docs.aws.amazon.com/whitepapers/latest/disaster-recovery-workloads-on-aws/disaster-recovery-workloads-on-aws.pdf)。2023 年 Google Cloud europe-west9 漏水事故中，16:46 开始漏水，17:31 才触发告警（45 分钟），18:37 才决定断电（再 66 分钟） [[4]](https://status.cloud.google.com/incidents/dS9ps52MUnxQfyDGPfkY)：套进 60 分钟 RTO，仅告警前就用掉 75%，做出决策时已过 111 分钟。
- **复制防不了逻辑错误，仍需分层备份 [[5]](https://sre.google/sre-book/data-integrity/)**。Google 分析 19 次数据恢复案例发现，最常见的用户可见数据丢失源于软件缺陷引发的删除或引用完整性丧失 [[5]](https://sre.google/sre-book/data-integrity/)。备份需按近快远冷分层 [[5]](https://sre.google/sre-book/data-integrity/)，保留期必须从"错误多久才被发现"倒推 [[5]](https://sre.google/sre-book/data-integrity/)；部分低级损坏数周至数月后才暴露，7 天保留期届时已全部失效 [[5]](https://sre.google/sre-book/data-integrity/)。
- **恢复过一次才算有备份**。未验证过的备份应当作已损坏处理 [[6]](https://sre.google/sre-book/testing-reliability/)。应定期恢复至隔离环境校验数据完整性 [[7]](https://docs.aws.amazon.com/wellarchitected/latest/reliability-pillar/rel_backing_up_data_periodic_recovery_testing_data.html) 并演练实测 RTO/RPO [[1]](https://docs.aws.amazon.com/whitepapers/latest/disaster-recovery-workloads-on-aws/disaster-recovery-workloads-on-aws.pdf)；例如 10 TB 按 500 MB/s 恢复需 5.56 小时（示意），直接超出 4 小时 RTO。

本篇聚焦可靠性工作的"目标"项在灾难场景下的制定方法，后续章节展开架构实现、流量切换与数据一致性验证。

![容灾目标是一条链：影响分析、目标、策略、验证](assets/11-dr-objectives/fig-01.svg)

## 第 1 章 · RTO 和 RPO 是目标，实际恢复用时是实测

### 1.1 定义：RTO 是服务从中断到恢复的可接受最大延迟

RTO（恢复时间目标）的定义很直接：是服务中断到恢复可用之间可接受的最大延迟 [[1]](https://docs.aws.amazon.com/whitepapers/latest/disaster-recovery-workloads-on-aws/disaster-recovery-workloads-on-aws.pdf)。从 NIST 的角度讲得更精确：RTO 定义系统资源在造成不可接受影响前可保持不可用的最大时间 [[8]](https://nvlpubs.nist.gov/nistpubs/Legacy/SP/nistspecialpublication800-34r1.pdf)。比如一个服务的 RTO 是 1 小时，就是说故障发生后，业务方能容忍最多 60 分钟不可用；超过这个时间，业务损失会变得不可接受。

RTO 对应的是从故障触发的那一刻，到用户能重新使用服务的那一刻。比如数据中心停电，故障触发是断电时刻，恢复是故障转移完成、流量正常响应的时刻。不要从工程师发现故障才开始计时，那样会漏掉故障后到发现前的延迟；正确的做法是从故障客观发生的时刻起算。

RPO（恢复点目标）讲的是数据：是距最后一个数据恢复点可接受的最长时间间隔 [[1]](https://docs.aws.amazon.com/whitepapers/latest/disaster-recovery-workloads-on-aws/disaster-recovery-workloads-on-aws.pdf)。比如 RPO 是 30 分钟，意思是故障时最多可以丢最近 30 分钟内的数据修改。

RPO 和实际丢失的数据量不是一回事。RPO 是上界，说的是"在这条线之前的数据要保证恢复"。比如每小时拍一次恢复点，最坏情况丢 1 小时数据；若故障恰好发生在恢复点后 10 分钟，实际只丢 10 分钟。RPO 给的是最坏情况的容忍上限。

### 1.2 业务流程的最大容忍停机时间（MTD）和系统的 RTO 分开写

NIST 框架里有一个容易混淆的区分：最大容忍停机时间（MTD）讲的是一个业务流程能忍多久停机，RTO 讲的是某个系统资源的恢复时间 [[8]](https://nvlpubs.nist.gov/nistpubs/Legacy/SP/nistspecialpublication800-34r1.pdf)。一个业务流程常常依赖多个系统资源，比如下单流程需要支付系统、库存系统、订单数据库，其中任何一个坏了，下单就做不了。因此各系统的 RTO 都必须短于 MTD；如果恢复有先后顺序（先恢复数据库，再恢复依赖它的服务），还要把这些 RTO 按顺序加起来与 MTD 对比。

所以 RTO 不能各系统独立拍板，要看整条依赖链条。如果流程 A 依赖 B 依赖 C，而流程要求 MTD 是 60 分钟，那 B 的 RTO 加 C 的 RTO 加必要缓冲，总和必须在 60 分钟内。示意：支付流程 MTD 是 60 分钟，要先恢复数据库（RTO ≤ 30 分钟），再恢复风控系统（RTO ≤ 15 分钟），最后留 15 分钟做验证和切流，合起来刚好 60 分钟。任何一段超了，整个流程就超了 MTD；设计时必须看端到端依赖链条，只看单个组件不够。

### 1.3 目标（RTO/RPO）和实测分开写：RTO/RPO 是目标，要作 SLO 看待

本书把可靠性工作分成目标、现状、差距和改进四项，RTO/RPO 属于"目标"这一项。一旦定了，就要把它当 SLO 一样对待 [[9]](https://cloud.google.com/architecture/dr-scenarios-planning-guide)：就像 SLO 是"99.9% 可用性"，RTO/RPO 也是可度量的承诺。

"现状"这一项写的是实测：实际恢复用了多长时间、实际丢了多久的数据。两者要分开写，因为没恢复过的目标说明不了能力，只有演练过、真实恢复过的数字才可信。Google SRE 书里那句"没试过就当它是坏的"，说的就是这件事。分开写还有一个好处是能看清差距。示意："RTO 目标 1 小时，上次演练实测 2.5 小时"，这 1.5 小时的差距说明现有方案还不够，需要改进。把目标和现状并排记录，每个工作负载是达标、接近还是仍有较大差距，一目了然。

### 1.4 可用性和 RTO/RPO 的量级不同，不要混用

"99.9% 可用性"和"RTO 1 小时"容易混为一谈，其实它们讲的是两件事。可用性通常用 MTBF（平均故障间隔时间）和 MTTR（平均修复时间）计算，反映常态下故障有多频繁、恢复有多快 [[1]](https://docs.aws.amazon.com/whitepapers/latest/disaster-recovery-workloads-on-aws/disaster-recovery-workloads-on-aws.pdf)：

$$A = \frac{\text{MTBF}}{\text{MTBF} + \text{MTTR}}$$

按请求计数更方便时，也可以用成功请求数 / 总请求数来算 [[1]](https://docs.aws.amazon.com/whitepapers/latest/disaster-recovery-workloads-on-aws/disaster-recovery-workloads-on-aws.pdf)，两种口径的差别 SRE-02 讲过。无论哪种口径，可用性衡量的都是一段时间的平均值，RTO/RPO 针对的则是单次事件 [[1]](https://docs.aws.amazon.com/whitepapers/latest/disaster-recovery-workloads-on-aws/disaster-recovery-workloads-on-aws.pdf)。按时间口径代入（示意）：MTTR 30 分钟时，99.9% 要求 MTBF ≥ 0.5 × 0.999 ÷ 0.001 ≈ 500 小时（约 21 天一次故障）；一年一次、一次 8.76 小时的故障，年度可用性同样是 99.9%。公式只约束 MTTR 和 MTBF 的比值，不约束单次故障多长，单次大故障的上限要靠 RTO 另外约束。日常可用性损失通常来自频繁、小而分散的故障（实例宕机、依赖超时、单次更新缺陷），靠自动重试、负载均衡和快速切换就能缓解，用户几乎察觉不到。

而 RTO/RPO 针对的是整个区域失效或数据本身严重损坏的极端灾害，两者区别落在三处：

- **频率**：影响可用性的小故障可能每周都有，触发容灾的灾难可能几年才碰到一次。
- **范围**：小故障影响部分用户和部分请求，触发容灾的故障往往影响一个区域里的全部用户。
- **恢复方式**：常态可用性靠自动转移、重试和降级，RTO 级别灾难要动员人员和复杂的恢复流程。

举例来说，一个系统 99.9% 可用（一年允许 8.76 小时停机分散在多次小故障里）与"区域故障 RTO 为 1 小时"是两回事。并排记录时两者各占一行：SLO 管常态可用率，RTO/RPO 管低概率、高影响的灾难。一个业务可以 SLO 达标但容灾从未验证过，反过来也一样，所以两行都要有。

RTO 和 RPO、系统的 RTO 和业务流程的 MTD、目标和实测，这三组要分开记录。分开以后才能回答下一个问题：一个系统的 RTO 和 RPO 该定多少。

## 第 2 章 · 目标从业务影响分析来，按业务分级

### 2.1 容灾规划从业务影响分析开始

有效的应急规划始于制定应急规划策略，然后对每个信息系统做业务影响分析（BIA） [[8]](https://nvlpubs.nist.gov/nistpubs/Legacy/SP/nistspecialpublication800-34r1.pdf)；容灾规划从 BIA 起步，并由此定义两个核心指标：RTO 与 RPO [[9]](https://cloud.google.com/architecture/dr-scenarios-planning-guide)。

业务影响分析要回答几个直接问题：这个系统停一小时会怎样、停一天会怎样、丢一小时数据会怎样，答案直接决定恢复预算。比如促销期间的下单系统停 1 小时意味着直接丢单，后台分析系统停 1 小时报表晚一点出，多数时候可以接受。BIA 的另一个作用是识别关键路径，标定众多依赖中谁必须先恢复（如电商支付系统必须先于推荐系统恢复），这个优先级决定了恢复顺序和各系统的 RTO。

### 2.2 分级表：按关键度分级，每级对应不同的 RTO/RPO

AWS 建议把工作负载按业务影响分为关键、高、中、低四级，每级对应不同的 RTO 和 RPO [[2]](https://docs.aws.amazon.com/wellarchitected/latest/reliability-pillar/rel_planning_for_recovery_objective_defined_recovery.html)。示意：关键级系统区域故障下 RTO 1 小时、RPO 15 分钟；低级系统可以 RTO 24 小时、RPO 几小时。判断等级要同时看停机影响与数据丢失代价：支付停 15 分钟用户就付不了钱，后台报表停 24 小时影响的只是次日例会；金融账户丢一条记录就是严重事故，推荐系统丢几分钟行为日志则能很快重新学习。

停机影响并不是线性的：有些业务停一小时内影响不大，越过拐点后会迅速加剧 [[2]](https://docs.aws.amazon.com/wellarchitected/latest/reliability-pillar/rel_planning_for_recovery_objective_defined_recovery.html)。示意：支付停 30 分钟，用户多半还在重试或等待；停到一小时，退款、投诉和对外解释就都来了。RTO 应定在曲线陡起来之前的那个点上。再往前压也有代价：从拐点再压短一段，避免的损失很少，多花的容灾成本却可能翻倍，所以 RTO 只需早于拐点，不需要越短越好。

另一个容易忽视的约束是，工作负载的恢复目标必须在下游依赖的恢复能力范围内 [[2]](https://docs.aws.amazon.com/wellarchitected/latest/reliability-pillar/rel_planning_for_recovery_objective_defined_recovery.html)。示意：应用想定 15 分钟 RTO，依赖的托管数据库故障转移就要 10 分钟，留给应用自己的只剩 5 分钟，检测和决策都放不进去。这时候要么调低目标，要么替换依赖（如选用多活数据库），要么如实承认目标达不到。

### 2.3 两类错误的目标要避免

第一类是零 RTO、零 RPO 这样的不现实目标。AWS 把"零恢复时间、零数据丢失"列为反模式，因为对具体工作负载配置可能根本做不到 [[2]](https://docs.aws.amazon.com/wellarchitected/latest/reliability-pillar/rel_planning_for_recovery_objective_defined_recovery.html)。零 RPO 在技术上要靠同步复制，变更同时写到多个位置才算成功，代价是更高的写延迟 [[10]](https://learn.microsoft.com/en-us/azure/well-architected/reliability/disaster-recovery)。光在光纤里每毫秒约走 200 公里，相距 2,000 公里的两个区域一次往返至少 20 毫秒，每次写都要多等这么久。写下"零 RPO"时真实意思往往是"很重要、不能丢"，这时应回到 BIA 问清哪些数据丢几秒可以接受、哪些一条都不能丢，只给后者付同步复制的钱。

第二类是定得比业务实际需要更严，会让恢复实现变得更贵更复杂 [[2]](https://docs.aws.amazon.com/wellarchitected/latest/reliability-pillar/rel_planning_for_recovery_objective_defined_recovery.html)，额外成本却带不来相应价值。示意：后台分析系统能容忍 12 小时停机，却被定了 1 小时 RTO 逼出多区域多活就不划算。恢复成本高于故障损失就不该实施 [[1]](https://docs.aws.amazon.com/whitepapers/latest/disaster-recovery-workloads-on-aws/disaster-recovery-workloads-on-aws.pdf)，除非有监管要求（如金融合规）。怎么判断成本是否高于损失？以保留期为例（示意）：多保留 7 天备份每月多花 1,000 元存储，若数据是可从源头重算的日志就不划算；若丢 7 天数据意味着逐户联系客户补录，每月 1,000 元就很便宜。高关键业务经 BIA 后可考虑跨多区域部署配持续复制与备份 [[1]](https://docs.aws.amazon.com/whitepapers/latest/disaster-recovery-workloads-on-aws/disaster-recovery-workloads-on-aws.pdf)，合规类历史数据则适合大 RTO 加冷备 [[9]](https://cloud.google.com/architecture/dr-scenarios-planning-guide)。

### 2.4 示意分级表：等级 × 故障类型 → RTO/RPO 量级

表里的数字都是示意，实际须按业务影响分析确定。

| 等级 | 典型业务 | 可用区故障 RTO | 可用区故障 RPO | 区域故障 RTO | 区域故障 RPO | 策略 |
|---|---|---|---|---|---|---|
| 关键 | 支付、认证 | 15 分钟 | 1 分钟 | 1 小时 | 15 分钟 | 多活或温备 |
| 高 | 订单、库存 | 1 小时 | 15 分钟 | 4 小时 | 1 小时 | 温备 + 复制 |
| 中 | 分析、推荐 | 4 小时 | 1 小时 | 12 小时 | 4 小时 | 指示灯 + 备份 |
| 低 | 归档、历史 | 24 小时 | 几小时 | 72 小时 | 1 天 | 备份恢复 |

同一个等级下，可用区故障的 RTO/RPO 通常远紧于区域故障：可用区故障相对常见且同区域内还有副本和容量，可快速摘除接住；区域故障属极端灾害，往往要跨区切流或拉取备份，恢复窗口相应放宽（呼应 SRE-03 的故障域分层）。

![目标按业务分级，也按事件类型分开写](assets/11-dr-objectives/fig-02.svg)

定下的 RTO 并非全留给技术恢复，其中一大段先被检测和决策占掉。

## 第 3 章 · RTO 里先要花掉检测和决策的时间

### 3.1 RTO 时间预算的组成：检测 + 通知 + 决策 + 恢复

RTO 覆盖从故障发生到服务恢复的全部环节：发现故障、通知值班、启动升级、评估恢复耗时、拍板切换，然后才开始真正的恢复操作 [[1]](https://docs.aws.amazon.com/whitepapers/latest/disaster-recovery-workloads-on-aws/disaster-recovery-workloads-on-aws.pdf)。写成公式就是：

$$T_{\text{检测}} + T_{\text{通知}} + T_{\text{决策}} + T_{\text{恢复}} \le \text{RTO}$$

规划时讨论常聚焦在恢复技术本身，却容易忽略前三段耗时；真出事时，发现、通知和决策一拖延，恢复动作根本赶不上 RTO。

### 3.2 【公开事故】2023 年 Google Cloud europe-west9 漏水事件

2023 年 4 月 25 日，Google Cloud europe-west9 区域（巴黎）的一栋数据中心冷却系统水管漏水 [[4]](https://status.cloud.google.com/incidents/dS9ps52MUnxQfyDGPfkY)。前面三项加起来能有多长，这次事故给了一组实测。时间线如下（美西时间）：
- 16:46 漏水发生
- 17:31 工程师收到告警（45 分钟后） [[4]](https://status.cloud.google.com/incidents/dS9ps52MUnxQfyDGPfkY)
- 18:37 工程师决定预防性断电这个集群（再加 66 分钟） [[4]](https://status.cloud.google.com/incidents/dS9ps52MUnxQfyDGPfkY)

从故障开始到决定采取行动一共用了 45 + 66 = 111 分钟，将近两个小时。套进一个 60 分钟的 RTO，告警前这 45 分钟已用掉 75% 预算，到做出决定时已超 51 分钟，而恢复还没开始。更进一步看，19:14 检测到烟雾、22:45 灭火系统水源耗尽，事态从漏水升级成火灾 [[4]](https://status.cloud.google.com/incidents/dS9ps52MUnxQfyDGPfkY)；区域 Spanner 直到 4 月 26 日 12:47 才恢复，IAM 于 14:42 恢复，距起初故障超过 20 小时 [[4]](https://status.cloud.google.com/incidents/dS9ps52MUnxQfyDGPfkY)。

事故还暴露了更深层的摆放缺陷：europe-west9 由三栋冷却、供电、网络各自独立的楼组成，区域 Spanner 副本本应在三栋楼间分布以确保单楼失效时维持仲裁，实际却没有这么摆放 [[4]](https://status.cloud.google.com/incidents/dS9ps52MUnxQfyDGPfkY)（SRE-14 展开）。从时间结构看，这起事故有两段远超常见 RTO：决策前近 2 小时，决策到区域恢复又过约 18 小时（含火灾进行中的物理恢复时间）。

![一次区域事故里，告警和决策先用掉近两个小时](assets/11-dr-objectives/fig-03.svg)

### 3.3 宣布灾难要有事先定义的启动条件

缩短决策时间的办法是提前定义"宣布灾难"的条件。Azure 把它叫 DR 启动条件：事先确定的、可检验的阈值和条件，决定什么时候宣布灾难、触发恢复流程，例如"主区域网络流量掉到零超过 5 分钟"或"数据库复制延迟超过 1 小时" [[10]](https://learn.microsoft.com/en-us/azure/well-architected/reliability/disaster-recovery)。这样做有两个好处：一是条件满足就启动，减少现场开会犹豫；二是能提前测试条件是否可靠。

条件设置要兼顾两个风险：太早启动会误把可自愈抖动当成灾难、浪费恢复成本甚至破坏现场；太晚启动则会不断拉长停机时间。因此不能一出现单次延迟升高就切区域，也不能等 100% 流量全掉才动手，可以把门槛写成组合条件（示意："5 分钟内流量掉超过 80% 且无恢复迹象"）。NIST 把应急计划拆为角色职责、检查清单、评估流程、详细恢复步骤与系统测试 [[8]](https://nvlpubs.nist.gov/nistpubs/Legacy/SP/nistspecialpublication800-34r1.pdf)，落到操作上就是随系统与团队变化定期更新演练的 Runbook（见第 12 章），避免真出事时因文档过时、联系人变更而耽误时间。

### 3.4 缩短 RTO 最便宜的地方在前三段

从 RTO 时间预算看，缩短 RTO 性价比最高的杠杆往往不在恢复技术本身，而在前三段：

- **告警够快**：靠用户报障发现，检测时间取决于用户耐心；用覆盖故障模式的自动告警，检测时间就由告警窗口决定（燃烧率窗口选法见 SRE-06），装监控远比搭多区域多活便宜。
- **通知必达**：告警发出后若值班人员在开会没看到，半小时就白白流逝；告警应走能确认送达的渠道（电话或需回执分页），超时未确认自动升级（见 SRE-06、SRE-07）。
- **决策有章**：对演练充分、特征明确的故障，可写成"如果…就…"的规则乃至自动切换（误判边界见 SRE-13）；对未演练过的故障类型，至少事先指定有权拍板的角色和触发条件，避免现场开会扯皮。

相比之下，压缩恢复耗时往往要换策略：从备份恢复换温备，或从温备换多活，平时常备容量从 100% 涨到 125% 甚至 200%。而像 europe-west9 那样决策前接近 2 小时的开销，靠改告警、通知与启动条件就能压掉很大一块，要的主要是规则和演练而非新机房。因此排 RTO 改进项时应先看前三段。

前三段压下来，剩给恢复的时间才是选容灾策略的依据。

## 第 4 章 · 四种策略：目标越紧，成本越陡

容灾策略按成本和复杂度递增分为四类：备份恢复、指示灯、温备、多站点多活 [[1]](https://docs.aws.amazon.com/whitepapers/latest/disaster-recovery-workloads-on-aws/disaster-recovery-workloads-on-aws.pdf)。每种策略对应一个量级范围，能达成不同的 RTO 和 RPO。

### 4.1 四种策略的量级与权衡

- **备份恢复**是最经济的方案：存生产备份、故障时拉取恢复，RPO 小时级（取决于备份频率），RTO 在 24 小时以内 [[3]](https://docs.aws.amazon.com/wellarchitected/latest/reliability-pillar/rel_planning_for_recovery_disaster_recovery.html)。平时只需保留备份存储和恢复工具，灾备侧基本不开算力；故障发生时才拉取完整备份、恢复并做数据校验，因此启动到可用耗时较长。平时成本最低，主要开销是备份存储和传输；适合日志、历史数据这类允许数小时窗口的业务。如果业务不能容忍多小时停机或要求分钟级 RPO，就须升级方案。
- **指示灯（pilot light）**在灾备区域常驻一套最小化系统：只部署数据和核心组件，计算资源缩到最低（本文示意常备总容量约生产峰值的 110%，其中数据和核心约占 10%），故障时扩容到全量；RPO 分钟级、RTO 几十分钟 [[3]](https://docs.aws.amazon.com/wellarchitected/latest/reliability-pillar/rel_planning_for_recovery_disaster_recovery.html)。它保存持续复制的数据与必要配置，转移速度快，但假设灾备区数据库 schema、应用配置、DNS 能快速激活并可靠自动扩容（SRE-13 展开）。适合数据量大但计算易弹缩的 API 服务；对于消息队列、缓存等有状态中间件，即使平时只开最小配置，也须提前验证能否扩至全量并保持一致。
- **温备（warm standby）**在灾备区域常开一套缩小规模但功能完整的系统（示意取生产规模的 25%，平时共开约 125% 容量），属于主备（active/passive）模式，常态不承接生产流量，但应用与数据均已运行，故障时能立即承接降级流量并迅速扩至全量；RPO 秒级、RTO 分钟级 [[1]](https://docs.aws.amazon.com/whitepapers/latest/disaster-recovery-workloads-on-aws/disaster-recovery-workloads-on-aws.pdf)[[3]](https://docs.aws.amazon.com/wellarchitected/latest/reliability-pillar/rel_planning_for_recovery_disaster_recovery.html)。温备故障时兼顾扩容和切流，需要扩容的幅度越大，对控制面（如 auto-scaling）的依赖就越重 [[3]](https://docs.aws.amazon.com/wellarchitected/latest/reliability-pillar/rel_planning_for_recovery_disaster_recovery.html)。
- **多站点多活**在两个或多个地域都开满容量、常态分流，故障区域流量自动快速转向他区，RPO 与 RTO 均可接近零 [[3]](https://docs.aws.amazon.com/wellarchitected/latest/reliability-pillar/rel_planning_for_recovery_disaster_recovery.html)。代价是平时需开约 200% 容量（两区各自独立扛全流量，示意），且须处理数据一致性与跨域事务（SRE-14 展开），仅适合对可用性有极高要求或流量天然跨地域分散的业务。

下表汇总四种策略的典型量级。RPO、RTO 两列来自 AWS 文档，最后一列是本文示意参数；具体工作负载的数字须靠演练实测。

![四种策略：RPO 从小时到接近零，平时开的容量从 100% 到 200%](assets/11-dr-objectives/fig-04.svg)

| 策略 | RPO 量级 | RTO 量级 | 平时开的容量（示意） |
|---|---|---|---|
| 备份恢复 | 小时级 | 24 小时以内 | 生产的 100%（仅备份存储） |
| 指示灯 | 分钟级 | 几十分钟 | 生产的约 110%（数据 + 核心） |
| 温备 | 秒级 | 分钟级 | 生产的约 125%（25% 实例数） |
| 多活 | 接近零 | 接近零 | 生产的 200%（两个区域都满） |

### 4.2 在 RTO/RPO 和成本间权衡

选择策略的本质是权衡 [[3]](https://docs.aws.amazon.com/wellarchitected/latest/reliability-pillar/rel_planning_for_recovery_disaster_recovery.html)。RTO 和 RPO 越小，恢复越快，成本和复杂度也越高；核心是回答三个问题：业务是否真需要这么快、做到这一步要多少钱、这笔钱值不值。AWS 容灾白皮书给出一条朴素准则：恢复策略的成本高于故障造成的损失就不该上，除非有监管这类其他驱动 [[1]](https://docs.aws.amazon.com/whitepapers/latest/disaster-recovery-workloads-on-aws/disaster-recovery-workloads-on-aws.pdf)。高关键工作负载适合跨多区域配持续复制与备份 [[1]](https://docs.aws.amazon.com/whitepapers/latest/disaster-recovery-workloads-on-aws/disaster-recovery-workloads-on-aws.pdf)，Google Cloud 容灾指南举的反例则是合规类历史数据：不需要快速访问，较大 RTO 加冷备就合适 [[9]](https://cloud.google.com/architecture/dr-scenarios-planning-guide)。

### 4.3 灾备侧平时开多少容量

架构直接决定平时常备容量：备份恢复最省（主要开销在备份存储，约 100%），指示灯常开最小配置加复制网络费（示意约 110%），温备常开 25% 规模（总量约 125%），多活两区开满（约 200%）。这些数字不只是资源账单，也决定了故障时的操作空间：温备平时预置规模越大，RTO 越低且对控制面扩容的依赖越少 [[3]](https://docs.aws.amazon.com/wellarchitected/latest/reliability-pillar/rel_planning_for_recovery_disaster_recovery.html)；推到极端，灾备侧开到与生产一样大就是多活，灾难时无需扩容只需切流 [[3]](https://docs.aws.amazon.com/wellarchitected/latest/reliability-pillar/rel_planning_for_recovery_disaster_recovery.html)。

### 4.4 冷存储降低备份恢复的成本

在备份恢复方案里，若恢复时间允许分钟到小时级，可用 Glacier 或 Glacier Deep Archive 等冷存储显著降低成本 [[1]](https://docs.aws.amazon.com/whitepapers/latest/disaster-recovery-workloads-on-aws/disaster-recovery-workloads-on-aws.pdf)。冷存储适合 RTO 按小时计算的合规或归档数据；如果业务要求分钟级恢复，冷存储取回本身就会超出 RTO。

### 4.5 推论：从控制面依赖看策略的复杂度

温备与多活的关键差别在于故障时需要多少控制面配合。温备要求自动扩容系统在灾难时可靠工作（SRE-13 展开健康检查），还要验证扩容是否充分；多活由负载均衡器直接分流，不涉及临时扩容，因此不依赖复杂控制面编排。温备是介于备份与多活之间的折中，用较低日常成本换取 RTO 改善，但前提是控制面在极端事件下依然可靠（SRE-12、SRE-13 展开）。

四种策略主要决定 RTO 和日常成本，而 RPO 跟着复制方式走。

---

## 第 5 章 · RPO 由复制方式决定

RPO 是数据丢失窗口的上限，取决于复制方式。同一种策略（比如都是温备），同步复制让已确认写入不丢，代价是每次写入多等一个往返；异步复制写得快，丢失窗口等于切换那一刻的复制延迟。

### 5.1 同步复制保证零丢失但延迟更高

同步复制把变更同时写到多个位置，每次写入都要等所有副本确认后才返回成功，保证零丢失但延迟更高 [[10]](https://learn.microsoft.com/en-us/azure/well-architected/reliability/disaster-recovery)。示意：假设跨区域 RTT 为 70 毫秒，一个用户请求含三次串行提交，每次都要等远端副本确认，总延迟将多出 70 × 3 = 210 毫秒；对延迟敏感的请求，这可能直接超出延迟 SLO（SRE-14 按存储类型逐个测算）。

### 5.2 异步复制：RPO 由复制延迟决定

异步复制先返回成功再在后台慢慢复制，写延迟低，但副本总有一段滞后。AWS 提供持续跨区域异步复制让灾备侧几乎实时可用，多活下异步复制能做到接近零 RPO [[1]](https://docs.aws.amazon.com/whitepapers/latest/disaster-recovery-workloads-on-aws/disaster-recovery-workloads-on-aws.pdf)。

故障转移时的最大丢失量由切换那一刻的复制延迟决定：

$$\text{最多丢失的写入} = \text{已确认写入速率} \times \text{切换时刻的复制延迟}$$

按每秒 2,000 次已确认写入计算（示意）：复制延迟 5 秒最多丢 10,000 次写，延迟飙升至 60 秒则最多丢 120,000 次。因此要盯紧复制延迟的高分位和最大值：平均 1 秒、偶尔卡到 60 秒的链路，切换恰好发生在卡住那一刻时，丢的就是 60 秒写入。异步复制前提是链路可靠：网络拥塞、目标库资源竞争或源库写入突增都会导致 lag 堆积，必须配置低于 RPO 目标的延迟告警并备好预案。多活下异步复制只能做到"接近零"而非"零"，正是因为这类边界波动总会发生。

![异步复制切换时，丢失量等于那一刻的复制延迟](assets/11-dr-objectives/fig-05.svg)

| 复制延迟 | 最多丢失的写入次数 |
|---|---|
| 0.5 秒 | 1,000 |
| 5 秒 | 10,000 |
| 60 秒 | 120,000 |

### 5.3 日志型复制与时间点恢复

在数据库领域，PostgreSQL 通过写前日志（WAL）记录每次数据库修改，可将文件系统级备份加 WAL 归档组合重放，恢复到任意时刻，即时间点恢复（PITR） [[11]](https://www.postgresql.org/docs/current/continuous-archiving.html)。PITR 不要求基础备份本身严格一致，任何不一致都会被 WAL 重放纠正 [[11]](https://www.postgresql.org/docs/current/continuous-archiving.html)。WAL 按 16 MB 段文件组织，可低成本传送到远端；主库运行持续归档、待机库持续恢复读入 WAL 即构成温备或日志传送，待机库还可提供只读查询（hot standby） [[12]](https://www.postgresql.org/docs/current/warm-standby.html)。

该方案恢复精度高、成本低、切换快，前提是把 WAL 存在主库之外且传送可靠。GitLab 2017 年事故正栽在这里：未启用 WAL 归档，从库只能手工重新同步，恢复耗时和出错概率都压在临场操作的人身上 [[13]](https://about.gitlab.com/blog/2017/02/10/postmortem-of-database-outage-of-january-31/)（见第 9 章）。

### 5.4 异步复制的一致性问题

GitHub 2018 年事故中，东岸集群有几秒钟写入尚未复制到西岸；虽未造成用户数据丢失，但截至 10 月 30 日复盘发布时，这几秒写入仍在人工核对 [[14]](https://github.blog/2018-10-30-oct21-post-incident-analysis/)。这说明异步复制切换的真实难题不只是"丢了多少数据"，而是"哪边的数据算数"：若主库独有 5 秒写入、灾备副本上没有，故障后切到灾备为主，这 5 秒只能人工对账或舍弃。强一致系统因此采用同步复制或仲裁（quorum）保证权威真相，代价是延迟或复杂度上升（SRE-14 展开）。无论哪种复制，都会把用户误删和应用写错的数据原样复制过去。

---

## 第 6 章 · 复制不能替代备份：逻辑错误会被一起复制过去

复制解决数据局部性和机房灾害，但防不住用户错误和应用缺陷，不能替代备份 [[5]](https://sre.google/sre-book/data-integrity/)。两者防守的是不同故障。

### 6.1 复制的防护范围与限制

"我们有比备份更好的东西：复制"这个想法很常见，但不对。复制确实有用：数据在地理上分散了，一个数据中心宕机不影响另一个，网络分区时有多个副本可用。但有几类故障复制防不住：用户不小心删掉重要数据、应用 bug 导致批量更新错误、勒索软件加密主库，复制会把这些错误原样同步到副本。从控制面看，复制线程为保证性能几乎不做业务语义校验，只默认主库数据是对的并照原样复制；反过来，备份是一份处于独立、只读或离线位置的过去快照，不会被主库上的逻辑错误污染（除非人为覆盖备份文件）。

### 6.2 数据丢失主要来自软件

Google 对 19 次数据恢复案例的分析发现，最常见的用户可见数据丢失原因是软件 bug 造成的数据删除或引用完整性丧失，高速开发时应用 bug 占绝大多数 [[5]](https://sre.google/sre-book/data-integrity/)。最具挑战的是低级损坏或删除，可能在数周至数月后才被发现 [[5]](https://sre.google/sre-book/data-integrity/)；等发现时，主库和所有副本上早已原样复制了这份坏数据，滚动备份还会悄悄把原文件里的损坏或恶意软件带进备份 [[15]](https://www.us-cert.gov/sites/default/files/publications/data_backup_options.pdf)。机器坏了或网络断了，副本能顶上；数据本身写错了，副本里也是错的。低级损坏之所以难防，是因为它不像整表删除那样立刻报错，而是渐进发生、直到很久之后才由用户或核对流程发现。

### 6.3 存储层也会坏，勒索软件会猎备份

存储介质本身同样存在风险。41 个月观察中发现超过 40 万次校验和不匹配，其中 8%（按 8% × 400,000 复算超过 32,000 次）在 RAID 重建时才暴露且损坏彼此不独立 [[16]](https://www.usenix.org/legacy/event/fast08/tech/full_papers/bairavasundaram/bairavasundaram.pdf)。单盘位反转、RAID 重建校验和错误、跨盘相关性都可能让损坏平时潜伏、直到真正恢复时才爆发，不做恢复演练就无从知晓数据是否完好。

勒索软件更直接：攻击者会搜寻一切可访问的备份并删除或加密，因此 CISA 要求保留离线、加密的备份 [[17]](https://www.cisa.gov/stopransomware/ransomware-guide)。在线备份只要联网并可被线上凭据访问，就仍在攻击面内；3-2-1 规则加上离线副本，正是为了在物理与权限层面与生产环境隔开。

### 6.4 混用事务型和非事务型备份的陷阱

还有一个容易踩的坑：混用事务型和非事务型备份。主库一边在事务中更新数据，一边做非事务拷贝（如直接复制文件），恢复出的数据不一定满足 ACID [[5]](https://sre.google/sre-book/data-integrity/)。比如一次转账包含"账户 A 扣款、账户 B 到款"两步，非事务拷贝若截在两步之间，备份里就会留下"A 已扣款、B 未到款"的中间态，恢复时只能手工对账修补。因此数据库应使用结合 WAL 的事务一致备份或 PITR。

![复制和备份防的是不同的故障](assets/11-dr-objectives/fig-06.svg)

| 故障类型 | 复制能防？ | 备份能防？ |
|---|---|---|
| 区域灾难（机房断电、网络分区） | 是 | 是 |
| 存储损坏（单机校验和错误、RAID 失败 / 共享存储栈缺陷） | 部分（防单点损坏，防不了共享存储栈缺陷） | 是（需独立介质与校验） |
| 应用 bug 删除（逻辑错误） | 否 | 是 |
| 低级损坏（几周后才发现） | 否 | 是（如果保留期足够长） |
| 勒索软件（删除在线备份） | 否 | 是（如果有离线备份） |

复制防物理灾害快，备份防逻辑错误、延迟损坏和勒索软件，两者都不可少 [[5]](https://sre.google/sre-book/data-integrity/)。有了备份，接下来的问题是备份分几层、每层留多久。

## 第 7 章 · 备份要分层，保留期从恢复场景倒推

备份要分几层：第一层备份频繁、恢复快，放在离数据最近的地方；越往后保留期越长、放得越远，防的是范围更大、发现更晚的问题。每一层留多久，要从"错误多久才会被发现"倒推。

Google SRE 书描述了一种典型的三层备份结构 [[5]](https://sre.google/sre-book/data-integrity/)。第一层是数量多、更新频繁、恢复速度最快的快照，存放在离在线数据最近的位置，通常采用与在线存储相同或相近的存储技术；这一层保留数小时到个位数天，支持分钟级恢复，主要应对误删表、坏的批量更新或短时间内被发现的逻辑故障。第二层在本地站点的随机访问分布式文件系统上保留数量较少的备份，保留周期从个位数天到低十位数天，用于覆盖第一层快照已滚出、但仍需较快读回的中期恢复场景。更深一层则落在近线存储（例如专用磁带库）与异地介质（磁带或异地磁盘）上，防护整座数据中心级的灾难与潜伏期更长的逻辑损坏。恢复速度快的快照存储成本高，因此只在存储实例内短期保留；更早的备份转入分布式存储与冷介质以便长期留存，多层备份互为后备才能在合理成本下覆盖最广的故障类型 [[5]](https://sre.google/sre-book/data-integrity/)。

恢复场景直接决定备份方法、频率、存放位置、保留期以及可容忍的数据丢失量 [[5]](https://sre.google/sre-book/data-integrity/)，其中最容易定短的是保留期。应用缺陷引发的低级损坏或静默删除往往不会立即报错，而是在数周甚至数月后用户查询到历史记录或财务对账时才暴露 [[5]](https://sre.google/sre-book/data-integrity/)。如果备份只保留 7 天，等到第 20 天才发现从第 1 天开始就一直在写坏数据，手头所有可用备份里都已是坏副本，再快的恢复工具也救不回干净状态。存放位置方面，行业长期采用 3-2-1 规则：重要数据保留 3 份（1 份主数据加 2 份备份），存在 2 种不同介质上，其中至少 1 份放在异地 [[15]](https://www.us-cert.gov/sites/default/files/publications/data_backup_options.pdf)。在此基础上，CISA 的反勒索指南进一步要求至少保留一份离线、加密且不可被生产环境凭据改写的备份 [[17]](https://www.cisa.gov/stopransomware/ransomware-guide)。这三条分别对应不同威胁：不同介质防范同构存储栈固件或软件缺陷，异地存放防范单数据中心断电、火灾或洪水，离线隔离防范勒索软件在加密主库的同时顺手删光在线备份。此外，Google 在 2011 年 Gmail 事件后提出将 24 小时作为数据不可用时间上限的参考起点；这一数字约束的是端到端恢复速度（即恢复耗时不能跨过多天），而非备份保留期 [[5]](https://sre.google/sre-book/data-integrity/)。

层数、频率与保留期定下来之后，可按数据规模提前算清存储开销（示意）。假设一个 10 TB 数据库每天有 2%（约 200 GB）的数据发生变更、要求保留 30 天：如果每天都做一次全量备份，30 天要占用 300 TB 存储；若改为每周一次全量备份、其余 6 天只做每日增量备份，30 天内大约需要 5 次全量加 25 次增量，即 5 × 10 TB + 25 × 0.2 TB = 55 TB，可省下约 82% 的备份存储空间。节省下来的空间换来的是恢复链路变长：恢复时必须先读回最近一次全量备份，再按时间顺序逐日重放后续增量，任一中间增量文件损坏都会阻断整条恢复链。PostgreSQL 的连续归档加时间点恢复（PITR）将这种"基础备份 + 连续日志"的思路推进到了秒级精度 [[12]](https://www.postgresql.org/docs/current/warm-standby.html)，允许将数据库精确回退到误删操作发生前的最后一秒。

把常见的恢复场景排开，就能从"问题多久才会被发现"倒推出每一层备份的保留下限（下表中的发现时长为示意，落地时应换成自己系统的历史故障记录）：

| 恢复场景 | 通常多久被发现（示意） | 由哪一层接住 | 这一层至少要留多久 |
|---|---|---|---|
| 误删一张表、一次坏的批量更新 | 几分钟到几小时 | 第一层：快照、时间点恢复 | 长于发现时间，几小时到个位数天 |
| 应用 bug 悄悄写坏一部分数据 | 几天到几周 | 第二层：分布式存储里的备份 | 覆盖最长的发现间隔，个位数到低十位数天 |
| 低级损坏、迟发现的删除 | 数周到数月 | 更深的层：近线、异地 | 按月计，并留有余量 |
| 整个站点或区域不可用 | 立即 | 异地的那一份 | 与上面各层并存，不单独定保留期 |
| 勒索软件加密在线副本 | 立即到数天 | 离线的那一份 | 长于攻击潜伏期 |

保留期短于发现时间，这一层备份就形同虚设；异地和离线副本绝不能与在线生产环境共用同一组管理凭据，否则一次账号泄露就能同时抹掉主数据和备份。

![备份分三层：越近恢复越快，越远越能扛大灾](assets/11-dr-objectives/fig-07.svg)

## 第 8 章 · 能恢复才算有备份：恢复演练与带外校验

没人真正想要备份，大家真正想要的是恢复 [[5]](https://sre.google/sre-book/data-integrity/)；在可靠性工程里，没试过的备份和恢复路径就应当成它是坏的 [[6]](https://sre.google/sre-book/testing-reliability/)。一份长期定时生成、从未真正恢复过、或者恢复后从未校验数据完整性的备份，到了灾难现场能不能用谁也说不准：备份文件可能在写入或归档时静默损坏，恢复脚本可能因为数据库小版本升级已经跑不通，恢复环境可能缺某个系统库或密钥权限，Runbook 里的手工步骤可能早已过时，甚至最熟悉这套脚本的工程师已经离岗。只要其中一个环节卡住，备份就变不成可用服务。因此，备份策略必须把周期性真实恢复测试当作硬组成部分，不能只停留在文档评审或桌面推演 [[1]](https://docs.aws.amazon.com/whitepapers/latest/disaster-recovery-workloads-on-aws/disaster-recovery-workloads-on-aws.pdf)。

AWS 可靠性支柱文档点出了恢复测试里的两个高频反模式：第一个是把备份还原到实例后看进程启动就宣称成功，从不运行查询核对数据内容是否完整；第二个是不做实测就直接假设从备份恢复的耗时肯定落在 RTO 以内 [[7]](https://docs.aws.amazon.com/wellarchitected/latest/reliability-pillar/rel_backing_up_data_periodic_recovery_testing_data.html)。示意：容灾方案书上写着某核心库 RTO 为 2 小时，团队从未实测过全量还原，直到第一次真演练才发现拉取备份加重建索引要花 4 小时，目标当场落空。AWS 建议按固定节奏把生产备份还原到与线上完全隔离的新环境（独立测试账号或临时实例），并在还原完成后执行数据一致性核对、核心业务 SQL 验证与接口冒烟测试 [[7]](https://docs.aws.amazon.com/wellarchitected/latest/reliability-pillar/rel_backing_up_data_periodic_recovery_testing_data.html)。同时，面向灾备区域的故障转移演练也要定期开展，可采用不影响线上流量的隔离切回演练或受控窗口内的真实接流演练；建议先分组件单测数据库、缓存、消息队列和对象存储的恢复能力，再做端到端联合演练，把从告警触发、人工决策、应用拉起到业务验证和回切的全流程耗时完整量出来 [[1]](https://docs.aws.amazon.com/whitepapers/latest/disaster-recovery-workloads-on-aws/disaster-recovery-workloads-on-aws.pdf)[[8]](https://nvlpubs.nist.gov/nistpubs/Legacy/SP/nistspecialpublication800-34r1.pdf)。

在所有恢复步骤里，最容易先用算术摸底的是搬运数据的时间（示意）。假设一个 10 TB 的数据库按 500 MB/s 的端到端吞吐做恢复，单是把数据灌进磁盘就需要 10,000,000 ÷ 500 = 20,000 秒，折合约 5.56 小时，单这一步就已经超过 4 小时的 RTO 目标。反推回去：如果业务要求 4 小时内恢复，单数据搬运至少需要 694 MB/s 的持续吞吐；若要求 1 小时内恢复，则需要高达 2,778 MB/s 的持续吞吐。实际能跑到多少吞吐，取决于跨区网络带宽、目标盘 IOPS、解压 CPU 开销和恢复工具的并发度，纸上算不准，只能靠全量演练测出来。更关键的是，搬完数据远不是恢复终点，后面还要串行或半并行地叠加上日志重放、索引重建、数据一致性校验、应用集群启动、缓存预热、上游配置切换与流量接入。GitHub 2018 年 10 月的事故就印证了这一点：光是从远端公有云对象存储把数 TB 备份拉回主站就花掉了数小时 [[14]](https://github.blog/2018-10-30-oct21-post-incident-analysis/)。

除了定期恢复测试，还需要一套独立于在线写路径的带外数据校验系统，专门用于在数据质量恶化到不可恢复之前尽早检出低级损坏 [[5]](https://sre.google/sre-book/data-integrity/)。常见手段包括定期比对备份归档文件的校验和，以及在测试环境自动还原备份后执行独立校验作业，例如核对外键引用完整性、检查账务流水与余额汇总是否对账一致、核验时间序列主键是否存在异常断档。带外校验的核心价值在于把"发现时间"压缩到备份保留期以内，让低级损坏在干净旧备份尚未过期时就被抓住。云厂商提供的托管灾备服务（如 AWS Elastic Disaster Recovery）同样强调在隔离环境里周期性执行不中断的恢复与回切演练，避免真灾来临时才首次触发自动化链路 [[18]](https://docs.aws.amazon.com/drs/latest/userguide/what-is-drs.html)。

每次演练除了检验流程本身能不能走通，还应固定产出四项客观记录：端到端实测恢复耗时、实测数据丢失窗口、检测与决策各段延迟，以及本次暴露出的瓶颈与阻塞点。这些实测值都要填入第 10 章的度量表，与目标值和上一轮演练基线并排对比。把容灾从"纸面计划"变成"真实能力"的分界线，就在第一次动真格的恢复演练里：目标磁盘预分配不足、跨区对象存储限速、数据库冷启动慢、依赖服务未按顺序就绪、权限策略缺失这类问题，几乎都会在首次演练里成批暴露。演练频率应与第 2 章的业务等级挂钩（关键业务频率更高），且每当架构发生重大变更、存储引擎升级或新值班工程师加入轮值时，都应额外补测一次。

![10 TB 按 500 MB/s 恢复要 5.6 小时，超过 4 小时的 RTO](assets/11-dr-objectives/fig-08.svg)

## 第 9 章 · 读公开事故：数据丢失窗口和恢复用时

下面四起公开事故都有同一个特征：触发故障的那一下很小、持续很短，但随后的恢复用时拖得很长。读这四起案例时，重点盯住四个客观数字：过了多久发现故障、花了多久做出决策、恢复本身用了多久、最终丢了多少数据。

【公开事故】2017 年 1 月 31 日，GitLab.com 在处理主从复制延迟与同步故障时，一名工程师误把正在运行的主数据库数据目录删掉，直接导致全站服务不可用 [[13]](https://about.gitlab.com/blog/2017/02/10/postmortem-of-database-outage-of-january-31/)。事后清点发现，从当日 17:20 UTC 到 00:00 UTC 之间共计 6 小时 40 分钟的数据库修改全部丢失，波及期间新建或修改的项目、评论、用户账户、issue 与代码片段 [[13]](https://about.gitlab.com/blog/2017/02/10/postmortem-of-database-outage-of-january-31/)。更值得警惕的是，原本预期的常规备份方案在现场接连失效，最终救场的竟然是一位工程师在当天 17:20 前后为了做性能压测、随手给生产库拍下并加载到预发布环境的一份 LVM 快照；而这份快照跑在另一区域性能较慢的虚拟机上，拖慢了数据回传速度 [[13]](https://about.gitlab.com/blog/2017/02/10/postmortem-of-database-outage-of-january-31/)。此外，当时生产库并未启用 WAL 连续归档，从库同步异常时只能手工重建，根本无法执行时间点恢复（PITR） [[13]](https://about.gitlab.com/blog/2017/02/10/postmortem-of-database-outage-of-january-31/)。事故之后，GitLab 将 LVM 快照频率从每 24 小时一次加密到每小时一次，并补齐了备份校验机制 [[13]](https://about.gitlab.com/blog/2017/02/10/postmortem-of-database-outage-of-january-31/)。

【公开事故】2017 年 2 月 28 日，AWS S3 在美东区域（us-east-1）按常规运维手册排查计费子系统变慢问题并移除少量服务器时，操作命令参数输入偏差，误移除了远超预期的索引子系统（index subsystem）服务器 [[19]](https://aws.amazon.com/message/41926/)。索引子系统维护着对象元数据与实际存放位置的映射，GET、LIST、PUT、DELETE 四类核心请求全部依赖它，受此波及整个索引子系统与依赖它的 placement 子系统都不得不执行全量重启 [[19]](https://aws.amazon.com/message/41926/)。事故于 9:37 AM PST 发生，直到 1:18 PM PST 索引子系统完成全量重启后，GET、LIST 与 DELETE 才完全恢复（耗时 3 小时 41 分钟）；需要等 placement 子系统同步完成恢复的 PUT API 直到 1:54 PM PST 才恢复正常（总耗时 4 小时 17 分钟），整个过程未丢失对象数据 [[19]](https://aws.amazon.com/message/41926/)。事后 AWS 将原定当年晚些时候推进的索引子系统拆分计划提前立即实施，把单一庞大索引拆成更小的 cell 分区，以此缩短单次重启范围和恢复耗时（单元化设计在 SRE-12 展开） [[19]](https://aws.amazon.com/message/41926/)。

【公开事故】2018 年 10 月 21 日，GitHub 连接美东网络枢纽与主数据中心的光纤维护发生意外，导致网络中断 43 秒 [[14]](https://github.blog/2018-10-30-oct21-post-incident-analysis/)。虽然物理链路在 43 秒后即恢复连通，却因断网期间美西与美东数据库集群各自发生自动选主与写入分叉，引发长达 24 小时 11 分钟的服务降级，持续时间约为最初断网时长的 2,025 倍 [[14]](https://github.blog/2018-10-30-oct21-post-incident-analysis/)。为避免覆盖美东在脑裂窗口内产生的写入，团队决定从备份重建并人工核对差异：由于公有云上的备份每 4 小时才生成一次，且单从远端拉取数 TB 备份数据回传就耗时数小时，整体恢复节奏被迫大幅拉长 [[14]](https://github.blog/2018-10-30-oct21-post-incident-analysis/)。东岸那几秒未能同步到西岸的写入虽未直接丢弃，但截至 10 月 30 日官方复盘发布时仍在逐条核对修复；而在主库切回美东期间，数十个只读副本落后主库数小时，导致不少用户在长时间内读到陈旧不一致的数据 [[14]](https://github.blog/2018-10-30-oct21-post-incident-analysis/)。这起事故直接印证了前文推论：如果恢复只能靠周期性全量备份，那么备份间隔（这里是 4 小时）就是事实上的 RPO 上限，而跨网拉取 TB 级备份的物理耗时直接顶高了 RTO。

【公开事故】2023 年 4 月 25 日，Google Cloud 巴黎区域 europe-west9-a 发生冷却水泄漏并随后起火 [[4]](https://status.cloud.google.com/incidents/dS9ps52MUnxQfyDGPfkY)。时间线清晰地拆出了检测、决策与恢复三段耗时：16:46（美西时间）数据中心冷却管道出现渗漏，直到 17:31 运维侧才收到相关告警（检测耗时 45 分钟）。18:37 现场决定对受影响楼宇执行预防性紧急断电（决策耗时 66 分钟，19:42 断电完成）；期间 19:14 检出烟雾，22:45 现场灭火水源耗尽。直至次日 12:47 区域级 Spanner 才恢复服务（距故障发生约 20 小时），14:42 恢复 IAM [[4]](https://status.cloud.google.com/incidents/dS9ps52MUnxQfyDGPfkY)。按架构设计，该区域拥有三栋电力、冷却与网络各自独立的大楼，单栋大楼断电本应不影响跨楼冗余服务；但事后排查发现，区域 Spanner 的部分副本并未正确分散在三栋楼之间，导致单栋楼断电后集群直接失去法定仲裁人数 [[4]](https://status.cloud.google.com/incidents/dS9ps52MUnxQfyDGPfkY)。这类"纸面有三份副本、实际落在同一故障域"的隐患，平时风平浪静时根本看不出来，唯有靠定期核对拓扑摆放或真实故障域演练才能提前暴露 [[4]](https://status.cloud.google.com/incidents/dS9ps52MUnxQfyDGPfkY)。

![四起公开事故：触发很小，恢复用时很长](assets/11-dr-objectives/fig-09.svg)

把四起事故并排对照，每一条都指向前几章讲过的具体瓶颈。GitLab 的 6 小时 40 分钟数据丢失窗口，取决于一份凑巧为压测留下的快照而非受验的备份链路；S3 的 3 小时 41 分钟（含 placement 与 PUT 共 4 小时 17 分钟）取决于待重启索引子系统的体量。GitHub 的 43 秒断网拖出 24 小时 11 分钟降级，关键卡点在脑裂裁决与远端 TB 级备份拉取；europe-west9 的 20 小时恢复则卡在检测决策耗时与跨楼副本摆放失准。拿这四起真实记录对照自家系统：如果业务承诺 1 小时 RTO，实际恢复却要从远端拉数 TB 备份、或者从没校验过副本是否真正跨故障域摆放，这个目标就还没有实测依据。

## 第 10 章 · 按业务、按事件类型列出容灾目标、实测与差距

前九章把目标、策略、复制、备份和演练拆开讲清；落到日常，必须汇成一张度量表，逐行对照目标、上次演练实测、差距与责任人。

### 10.1 表里有哪些列

一个业务的容灾目标至少要按三类恢复路径完全不同的事件拆开：可用区故障靠同区域冗余顶上，区域故障要跨区域切流或重建 [[2]](https://docs.aws.amazon.com/wellarchitected/latest/reliability-pillar/rel_planning_for_recovery_objective_defined_recovery.html)，数据逻辑损坏则要查清损坏起点并从备份回退。用一个数字概括三条路径，等于掩盖最慢的那条。表的列建议如下（作者整理）：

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

下面三行全部为示意数字：

| 业务（等级） | 事件类型 | RTO 目标 | RPO 目标 | 实测恢复 | 实测丢失 | 差距 |
|---|---|---|---|---|---|---|
| 订单（关键） | 可用区故障 | 15 分钟 | 1 分钟 | 12 分钟 | 0.5 分钟 | 达标 |
| 订单（关键） | 区域故障 | 1 小时 | 5 分钟 | 2.5 小时 | 3 分钟 | RTO 差 1.5 小时 |
| 报表（低） | 数据损坏 | 24 小时 | 24 小时 | 未演练 | 未演练 | 未知 |

![容灾度量表按业务和事件类型列，目标和实测并排](assets/11-dr-objectives/fig-10.svg)

*来源：本文整理（示意）*

第二行差距为 2.5 − 1 = 1.5 小时。读表要注意三件事：第一，同一业务的两行结论相反（可用区达标、区域差 1.5 小时），合并成"订单系统达标率 50%"既掩盖了哪条路径不行、也掩盖了差多少；第二，未演练行写"未知"比估数诚实，因为未演练的恢复路径应视同不可用 [[6]](https://sre.google/sre-book/testing-reliability/)；第三，实测 RPO 须注明源自演练测得的复制延迟还是备份时间点，两种来源可信度不同。

### 10.3 实测要分段，下游依赖要列进来

实测恢复用时只记一个总数找不到该改哪一段。建议把演练计时拆成检测与通知、决策、灾备侧启动、数据校验、切流五段。示意：检测通知 10 分钟、决策 0 分钟（演练提前授权）、启动 25 分钟、校验 10 分钟、切流 5 分钟，合计 50 分钟，比 45 分钟 RTO 多 5 分钟，卡点在启动而非告警。由于演练提前授权会把决策压成 0，而真实事故（如 europe-west9 决策前耗时 111 分钟）并非如此，对比 RTO 时要加回合理决策耗时。同时演练数据量须贴近线上规模：10 TB 按 500 MB/s 需 5.56 小时，只测 1 TB 仅 33 分钟会制造虚假安全感（对照 GitHub 2018 恢复数 TB 备份耗时数小时 [[14]](https://github.blog/2018-10-30-oct21-post-incident-analysis/)）。

表里还要列明下游依赖，因为工作负载恢复目标必须在下游依赖恢复能力范围内 [[2]](https://docs.aws.amazon.com/wellarchitected/latest/reliability-pillar/rel_planning_for_recovery_objective_defined_recovery.html)（例如数据库仅每 15 分钟备份一次、无持续复制，应用层写 5 分钟 RPO 就无法落地）。使用云服务时遵循责任共担：云厂商负责云本身韧性，用户负责云上应用和数据韧性 [[1]](https://docs.aws.amazon.com/whitepapers/latest/disaster-recovery-workloads-on-aws/disaster-recovery-workloads-on-aws.pdf)，每个托管服务在可用区和区域故障下的实际能力都应查清写入依赖列。AWS Resilience Hub 等服务可协助定义目标并对照评估 [[20]](https://docs.aws.amazon.com/resilience-hub/latest/userguide/what-is.html)，但目标本身仍须源自业务影响分析。

### 10.4 粒度：不合并成一个“全站 RTO”

不同业务、不同事件类型的达成情况必须分行记录，不合并成一个"全站 RTO 30 分钟"，否则关键业务区域故障差 1.5 小时的缺口会被达标行平均掉。汇总只做"多少行未演练、多少行有差距"这类可点回具体行的计数。差距非空的行须转化为带负责人、截止日期和下轮演练验收条件的改进项（例如"灾备侧预先启动数据库副本，下次区域切换演练实测不超过 1 小时"），复测通过后以新实测覆盖旧值。差距明晰后，下一篇 SRE-12 从冗余的几种形态讲起。

## 第 11 章 · 反模式与边界

| 现象 | 为什么错 | 改法 |
|---|---|---|
| 给某个工作负载定了 RTO，但从没跟其他依赖业务商量过 | RTO 和 RPO 是对整个链路的承诺。上游可能依赖下游快速恢复才能保证自己的 SLA。定目标前必须了解你的上下游、确认下游能撑得住你的需求 | 每个业务梳理自己的依赖链，确保下游依赖的恢复时间短于自己的 RTO；这个依赖关系要写进度量表 |
| 把 RTO 或 RPO 定成零 | AWS 把零恢复时间、零数据丢失列为反模式：对具体工作负载配置可能不可实现。检测、决策、切换通常都要时间，不顾业务需求硬定成零往往难以达成或代价极高 [[2]](https://docs.aws.amazon.com/wellarchitected/latest/reliability-pillar/rel_planning_for_recovery_objective_defined_recovery.html) | RTO 里先留出检测和决策的时间。europe-west9 的事故里从漏水到告警 45 分钟、从告警到断电决策又 66 分钟（第 3 章）；目标定出来以后，用演练实测检验 |
| 目标比实际业务需求更严 | 更严的目标要更贵的基础设施、更复杂的恢复流程。按第 4 章的示意参数，多活平时开约 200% 的容量，温备约 125%。如果业务能容忍 4 小时停机，定 2 小时的 RTO 会逼出更贵、更复杂的恢复实现 [[2]](https://docs.aws.amazon.com/wellarchitected/latest/reliability-pillar/rel_planning_for_recovery_objective_defined_recovery.html) | 通过业务影响分析定目标，而不是靠感觉或"看起来很保险"。估算停机和丢数据的损失，再算恢复方案的成本；成本高于损失就不该实施，除非有监管这类其他驱动 [[1]](https://docs.aws.amazon.com/whitepapers/latest/disaster-recovery-workloads-on-aws/disaster-recovery-workloads-on-aws.pdf) |
| "我们有异步复制，所以不用备份" | 复制防不了应用层的 bug，一旦应用缺陷在主库删除数据，复制会同步把删除送到灾备库。最常见的用户数据丢失正是软件 bug 造成的删除或引用完整性丧失 [[5]](https://sre.google/sre-book/data-integrity/) | 复制和备份防的是不同的故障。复制防地区故障，备份防软件错误、低级损坏、勒索软件。两个都要有 [[5]](https://sre.google/sre-book/data-integrity/) |
| 备份保留期短于问题被发现的时间 | 最难处理的是低级损坏或删除，可能在上线数周到数月后才被发现 [[5]](https://sre.google/sre-book/data-integrity/)。示意：备份只留 7 天，第 20 天才发现第 1 天起的损坏，所有备份里都已经是坏数据 | 保留期从恢复场景倒推（第 7 章）：至少覆盖从问题引入到被发现的时间；对低级损坏，要有一层保留到月级的备份 |
| 恢复了备份，但没有任何人检查数据的正确性就直接切回去了 | 备份里可能存在低级损坏、静默的数据不一致。用户看到坏数据才发现问题时已经太晚了。AWS 把“恢复了备份却不查数据”列为反模式 [[7]](https://docs.aws.amazon.com/wellarchitected/latest/reliability-pillar/rel_backing_up_data_periodic_recovery_testing_data.html) | 恢复到新位置后要做数据校验，建议对关键表核对行数、对账务数据做余额对账、对时间序列检查是否有断档，并把校验写进演练步骤 [[7]](https://docs.aws.amazon.com/wellarchitected/latest/reliability-pillar/rel_backing_up_data_periodic_recovery_testing_data.html) |
| 假设从备份恢复的用时落在 RTO 内 | 恢复数据只是恢复中的一步。从备份启动一个 10 TB 的数据库副本，按 500 MB/s 的速度要 5.56 小时，已经超过了 1 小时的 RTO。而且还没算告警、决策、网络切换、应用验证的时间。这是在假设恢复速度"一定会"在目标内 [[7]](https://docs.aws.amazon.com/wellarchitected/latest/reliability-pillar/rel_backing_up_data_periodic_recovery_testing_data.html) | 把恢复时间测出来。用实际的备份做演练，真的恢复一次，计时。如果计时结果超过 RTO，说明 RTO 需要调整，或者恢复架构需要改进（比如分片恢复、预热副本等）。AWS 建议定期演练到灾备区域的故障转移，验证 RTO 和 RPO 能否达到 [[1]](https://docs.aws.amazon.com/whitepapers/latest/disaster-recovery-workloads-on-aws/disaster-recovery-workloads-on-aws.pdf) |
| 备份存储放在线上可访问的地方，或者备份可以被应用层权限访问 | 勒索软件会找到可访问的备份并删除或加密，使恢复变得不可能 [[17]](https://www.cisa.gov/stopransomware/ransomware-guide) | CISA 的建议是关键数据保留离线、加密的备份，并定期测试可用性和完整性；作者建议再加一层权限隔离：能删备份的权限不交给生产应用的身份 [[17]](https://www.cisa.gov/stopransomware/ransomware-guide) |
| 以为副本数够了就能扛住一个故障域 | europe-west9 有三栋冷却、供电、网络各自独立的楼 [[4]](https://status.cloud.google.com/incidents/dS9ps52MUnxQfyDGPfkY)，但区域 Spanner 的副本没有在三栋楼之间正确分布，受影响的楼断电后无法保持仲裁 [[4]](https://status.cloud.google.com/incidents/dS9ps52MUnxQfyDGPfkY) | 把副本摆放写成可检查的规则（例如每个故障域最多一份），部署后核对实际摆放；再用演练验证丢一个故障域时仲裁还在（SRE-14、SRE-16） |

这些反模式有一个共同点：目标停在纸面上，没有变成实测。度量表能暴露其中一部分，剩下的要靠恢复演练的计时和数据校验说出来。

边界有三条。第一，第 4 章四种策略的 RPO、RTO 量级是 AWS 文档给的典型范围 [[3]](https://docs.aws.amazon.com/wellarchitected/latest/reliability-pillar/rel_planning_for_recovery_disaster_recovery.html)，具体到工作负载要看架构、数据量和自动化程度，量级只能选方向，不能代替实测。第二，本篇的示意数字只用来演示算式：异步复制延迟 5 秒丢 10,000 次写入的前提是每秒 2,000 次已确认写入，若写入达每秒 20 万次，同样 5 秒就是 100 万次，照做时须代入自身速率与带宽重算。第三，Google 的备份分层 [[5]](https://sre.google/sre-book/data-integrity/) 是一家云厂商的公开做法，具体层数和每层保留期须从己方恢复场景倒推。

## 第 12 章 · Runbook：给一个业务定 RTO/RPO 并验证的清单

### 第一组：定义目标和事件类型

- [ ] 梳理这个业务依赖的上下游系统，列出系统名称、各自提供的 RTO/RPO、所在云账户、所在地域；判定：产出依赖容灾表，标出木桶最短板依赖
- [ ] 按"关键""高""中""低"分级这个业务，根据业务影响分析确定可用区故障下的 RTO 和 RPO（单位精确到分钟）；判定：分级与分钟级 RTO/RPO 经业务与 SRE 双方签字确认
- [ ] 为同一业务分别定义区域故障下的 RTO 和 RPO（通常比可用区故障宽松，范围在小时级）；判定：文档单列区域级故障目标且不与可用区级混用
- [ ] 为同一业务定义数据损坏（bug、勒索软件）场景的 RPO（恢复点）和恢复验证的交付标准（如"无数据丢失""丢失不超过 1 小时的写入"）；判定：写明逻辑损坏场景的最大可接受回退时间窗与校验口径

### 第二组：选择和验证恢复策略

- [ ] 对照四种策略（备份恢复、指示灯、温备、多活）各自的 RPO/RTO 量级和平时开的容量成本，列出"如果选 A 策略花费 X 年成本，能达到 RTO Y/RPO Z"的对照表；判定：评审文档包含至少两种候选策略的成本与恢复指标对照表
- [ ] 计算恢复损失（单位时间停机的业务收入损失或成本）和恢复策略的年成本，确认选定策略的成本不高于期望损失；如果高于，要么调整 RTO/RPO，要么换更便宜的策略；判定：给出年化容灾投入与停机期望损失的书面测算结论
- [ ] 文档化灾备侧需要平时开的容量（如选温备策略且要达到 15 分钟的 RTO，计算灾备侧要维持多少百分比的线上容量）；判定：灾备侧常驻容量比例写入容量表并已在资源池预留

### 第三组：数据保护设计

- [ ] 配置复制延迟告警，阈值低于 RPO 目标、留出处理时间（建议：RPO 5 分钟时，延迟超过 1 分钟就告警，理由是留 4 分钟给人处理）；判定：告警规则存在，且演练时触发过
- [ ] 配置时间点恢复（PITR）能力，确认 WAL 或日志保留期至少长于预期的 bug 发现时间（查询过往 bug 修复周期）；判定：实测可恢复到保留期内任意指定分钟的时间点
- [ ] 配置分层备份：第一层频繁且快速恢复（本地快照、每隔数小时）；第二层保留 10+ 天用于中期恢复；第三层离线或冷存储用于防范勒索和极端灾难；判定：三层备份任务均有成功运行记录与周期恢复抽检报告
- [ ] 确保备份离线，或者至少在权限和网络隔离的环境；备份本身加密；备份可被删除的权限只有安全和 SRE 团队持有；判定：生产账号权限策略验证无法直接删除或篡改隔离备份

### 第四组：恢复演练与记录

- [ ] 给每一行定演练频率（建议：关键业务可用区故障每季度一次、区域故障每半年一次），每次都计时并校验数据；判定：表里每行都有上次演练日期，没有超期的行
- [ ] 恢复演练步骤包括：(1) 启动灾备区的应用和数据库；(2) 在灾备区做数据一致性检查（COUNT、余额对账、关键字段采样校验等）；(3) 分段计时对比 RTO，明确指出哪一段是瓶颈；(4) 执行回切，并再次验证主区数据一致；(5) 记录演练的所有关键指标、偏差和改进项；判定：演练报告完整包含分段耗时、数据对账结果与回切验证记录
- [ ] 建立容灾度量表，行的粒度是"业务+事件类型"的组合（如"订单系统-可用区故障"是一行），列包括：RTO 目标、RPO 目标、最近演练日期、实际恢复用时、实际数据丢失窗口、差距（实测-目标）、负责人；使用这个表格推动改进的优先级排序；判定：度量表全字段非空并纳入季度复查
- [ ] 如果某个场景的实测超过目标，启动改进项并追踪关闭。改进可能包括：优化告警延迟、加速数据库恢复（如预启动灾备侧副本）、增加灾备容量减少启动时间、或调整 RTO/RPO 使其更符合实际能力。改进后下一个演练周期要再测一遍以验证效果；判定：所有实测超标项均有绑定截止日的工单并在下轮演练复测验收

演练还会暴露架构隐患（如 europe-west9 的跨楼副本摆放）。故障注入演练应从非关键业务、小范围起步，修复问题后再扩展至关键业务，具体做法见 SRE-16。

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
