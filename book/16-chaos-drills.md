# SRE-16｜韧性｜演练与混沌工程：从 game day 到持续验证

> **一句话**：RTO、切换路径和依赖护栏没有演练过就只是假设。混沌工程是一种实验方法：先定义稳定状态指标，假设扰动下它不变，在生产里控制爆炸半径去证伪，开始前写好中止条件；game day 和 DiRT 练的是人和流程，Wheel of Misfortune 练值班；故障注入测试找的是正确性 bug。演练的发现要变成行动项和下一次演练。
>
> 🎯 **这篇文档解决什么问题**：组织演练时常见的情形是：演练本身的回滚没测过，演练变成了事故；在生产上随机关机器，却说不清要验证什么；没有中止条件，靠人盯着屏幕；工具选好了，稳定状态指标还没定；只练系统不练人，值班的人第一次看到这种故障是在真实事故里；演练做完写了报告，发现没有进行动项，也没有复测。这篇讲混沌实验的方法、爆炸半径和中止条件、从 Chaos Monkey 到持续验证、四个常用工具，讲 DiRT、game day 和 Wheel of Misfortune 怎么练人，再讲故障注入怎么找正确性 bug，最后把演练的结果列成一张度量表。
>
> 使用方式：第 1–4 章讲方法、爆炸半径和中止条件，第一次在生产做实验之前必读；第 5–6 章讲持续验证和工具；第 7–8 章讲练人和流程；第 9–10 章讲正确性测试和演练度量表。要设计一次演练，直接翻第 12 章的清单。读前最好知道 SRE-02 的错误预算和 SRE-11～15 的目标与护栏。文中公开数据核对于 2026 年 11 月。

## 导读 · 先给结论

- **没演练过的目标只是假设**。SRE 书记录过一次演练：计划在一百个数据库里只阻断一个测试库，好找出对它的隐藏依赖；几分钟内，大量依赖服务报告内外部用户访问不了关键系统[[1]](https://sre.google/sre-book/emergency-response/)。回滚流程没在测试环境测过，有缺陷，延长了故障；之后的规定是大规模演练前必须彻底测试回滚[[1]](https://sre.google/sre-book/emergency-response/)。
- **混沌工程是实验，不是随机破坏**。先定义稳定状态，假设它在对照组和实验组都保持，引入反映真实事件的变量（服务器崩溃、硬盘故障、网络断开），再找两组之间的差异[[2]](https://principlesofchaos.org/)。稳定状态越难被扰动，对系统行为的信心越强[[2]](https://principlesofchaos.org/)。
- **在生产里做，但先控制爆炸半径**。测试环境永远复现不了生产的全部，例如合成客户端和真实客户端的差别[[3]](https://arxiv.org/pdf/1702.05843)。Netflix 的 ChAP 示例只让 1% 的活跃用户进实验组，另取 1% 做对照[[4]](https://arxiv.org/pdf/1905.04648)；AWS FIS 用 CloudWatch 告警做中止条件，指标越过阈值就停[[5]](https://docs.aws.amazon.com/fis/latest/userguide/stop-conditions.html)。
- **人和流程要单独练**。Google 的 DiRT 在规定时段里计划并执行真实和虚构的故障，检验相关团队的响应，规则之一是所有测试都要有回退计划[[6]](https://cloud.google.com/blog/products/management-tools/shrinking-the-time-to-mitigate-production-incidents)；SRE 书说，事先想清楚并写成手册，MTTR 大约是临场应对的三分之一[[7]](https://sre.google/sre-book/introduction/)。
- **故障注入也能找正确性 bug**。一项研究分析了 5 个系统的 198 个用户报告故障：92% 的灾难性故障源于对非致命错误的处理不当，其中 58% 本可被对错误处理代码的简单测试发现；几乎所有故障在 3 个节点内就能复现[[8]](https://www.usenix.org/system/files/conference/osdi14/osdi14-paper-yuan.pdf)。

SRE-11～15 写下了目标（RTO/RPO、容灾等级）和手段（多活、切流、副本、依赖护栏）。这些行在演练之前都只是设计值。本篇讲怎么把它们一条条验证成实测的现状：用什么方法、在哪做、影响多少用户、什么时候停、谁来评审、结果记在哪。演练记录是 SRE-17 做可靠性度量时最直接的输入。

![演练把目标变成实测：练什么、用什么方法](assets/16-chaos-drills/fig-01.svg)

## 第 1 章 · 没演练过的目标只是假设

### 1.1 【公开事故】一次没测回滚的演练

SRE 书第 13 章讲应急响应，第一个案例就是演练引发的事故。Google 对灾难和应急测试采取主动的做法：SRE 破坏自己的系统，观察它们怎么失败，再做改动来提高可靠性、防止故障重现[[1]](https://sre.google/sre-book/emergency-response/)。多数时候，这些受控故障按计划进行，目标系统和依赖系统的表现大致符合预期[[1]](https://sre.google/sre-book/emergency-response/)。那一次不是。

目标是找出对一个测试库的隐藏依赖，这个测试库位于一个较大的分布式 MySQL 数据库里。计划是在一百个数据库中只阻断一个的全部访问[[1]](https://sre.google/sre-book/emergency-response/)。演练开始几分钟内，大量依赖服务报告内外部用户都访问不了关键系统，有的系统间歇性或部分可用[[1]](https://sre.google/sre-book/emergency-response/)。SRE 判断是演练造成的，立即中止；接着尝试回滚权限变更，没有成功[[1]](https://sre.google/sre-book/emergency-response/)。团队改用一个已经测过的办法，恢复了副本和故障切换节点的权限，同时联系关键开发者修复数据库应用层库里的缺陷；从做出最初决定起一小时内，所有访问完全恢复[[1]](https://sre.google/sre-book/emergency-response/)。

复盘里的几条结论各自指向本篇的一章：

| 复盘结论（SRE 书原意） | 对应本篇 |
|---|---|
| 演练经过了彻底评审，也被认为范围划得很好，现实表明对依赖系统之间的交互理解不足[[1]](https://sre.google/sre-book/emergency-response/) | 第 2 章：演练是证伪一个假设，假设可能错 |
| 回滚流程没在测试环境测过，有缺陷，延长了故障；此后大规模演练前必须彻底测试回滚[[1]](https://sre.google/sre-book/emergency-response/) | 第 4 章：回退计划和中止条件 |
| 没有遵循几周前才建立、还没充分传达的事故响应流程[[1]](https://sre.google/sre-book/emergency-response/) | 第 7 章：演练也练流程 |
| 这次影响促成了对库的快速彻底修复，以及定期复测的计划[[1]](https://sre.google/sre-book/emergency-response/) | 第 10 章：发现进行动项，再复测 |

也有做对的地方。受影响的依赖服务立即在内部升级了问题，团队正确地判断出受控实验已经失控、马上中止[[1]](https://sre.google/sre-book/emergency-response/)。推论：这次演练找到了它要找的东西（隐藏依赖），代价是比计划大得多的影响；放大影响的是没测过的回滚。演练要先验证自己的退路。

![一次没测回滚的演练：几分钟内大量服务受影响](assets/16-chaos-drills/fig-02.svg)

### 1.2 为什么要主动去打

很少有人在紧急情况下天然反应得好；恰当的响应需要准备，也需要定期的、贴近实际的动手训练[[1]](https://sre.google/sre-book/emergency-response/)。AWS Well-Architected 的说法相同：在贴近真实的条件下练响应流程，能在真实事件发生前找出并补上缺口和弱点[[9]](https://docs.aws.amazon.com/wellarchitected/latest/reliability-pillar/rel_testing_resiliency_game_days_resiliency.html)。

主动演练和等事故来，差别在于谁选时间。演练时，人已经到齐，回退已经准备，影响范围是事先定的；事故来的时候三样都没有。1.1 的案例说明，即便选了时间，范围也可能失控；不演练，同样的隐藏依赖会在某次真实的数据库故障里第一次暴露，那时没有人在旁边等着中止。

### 1.3 哪些目标需要演练

韧性层前五篇写下的目标和手段，按要验证什么分成六类：

| 要验证的 | 出自 | 演练要给出的实测值 | 常用方法 |
|---|---|---|---|
| RTO / RPO | SRE-11 | 从备份或副本恢复的实际用时、切主时丢的写 | 恢复演练、切主演练 |
| 切流路径 | SRE-13 | 每条路径从决定到流量到位的实际用时 | 区域撤离（Chaos Kong 式） |
| 副本与故障域 | SRE-14 | 丢一个故障域后能不能继续读写 | 故障域级注入 |
| 依赖护栏 | SRE-15 | 超时、熔断、降级是否按设计起作用 | 服务间调用的失败与延迟注入 |
| 值班与流程 | SRE-06、07 | 按手册处理的用时、流程有没有被遵循 | game day、DiRT、Wheel of Misfortune |
| 正确性 | SRE-14 | 故障下有没有丢数据、读到旧值 | Jepsen 式故障注入测试、错误处理测试 |

这张表是本文整理，后面各章分别讲每种方法。前四类验证系统，第五类验证人，第六类验证的是可用性演练看不出来的东西：系统看起来一切正常，数据却已经错了。

主动去打是为了验证一个具体的假设，例如“切流路径 B 在 5 分钟内生效”。没有假设、只关掉机器看看会怎样，得到的是一次事故，不是一个结论。

## 第 2 章 · 混沌工程是实验：稳定状态、假设、变量、找差异

### 2.1 定义

Principles of Chaos Engineering 给的定义是：在系统上做实验的学科，目的是建立对系统在生产中承受动荡条件的能力的信心[[2]](https://principlesofchaos.org/)。Netflix 在 2016 年的论文里用同样的表述，限定在分布式系统上[[3]](https://arxiv.org/pdf/1702.05843)。论文还讲了这门学科怎么来的：Netflix 多年在生产里做故障注入，逐渐意识到这些活动背后有共同的主题，比单纯的“在生产里搞破坏”更微妙[[3]](https://arxiv.org/pdf/1702.05843)。

定义里的关键词是“信心”和“实验”。信心是可以被证据增减的东西；实验是获得证据的方法。随机关机器不产生证据，因为事先没有说清楚什么结果算通过。

### 2.2 四步

Principles 把实验写成四步[[2]](https://principlesofchaos.org/)：

1. 定义稳定状态：用一个可测的输出表示系统正常时的行为。
2. 假设稳定状态在对照组和实验组都会持续。
3. 引入反映真实世界事件的变量，例如服务器崩溃、硬盘故障、网络连接断开。
4. 比较对照组和实验组，试图找出差异，以此证伪假设。

第 4 步是这套方法和“看看会怎样”的分界。假设写的是“两组没有差异”，实验的目的是证伪它；证伪失败一次，信心增加一点。Principles 的说法是：稳定状态越难被扰动，对系统行为的信心越强[[2]](https://principlesofchaos.org/)。找到了差异，就找到了一个弱点，它要进行动项。

对照组的作用在于排除背景波动。生产流量有日内周期和随机起伏，只看实验组在注入前后的变化，分不清是注入造成的还是本来就在变；同时段的对照组承受同样的背景，两组之差才归因于注入。ChAP 的设计就是这样：实验组和对照组的用户同时随机抽取，对照组的流量路由到基线集群，实验组的流量路由到实验集群（第 3 章）[[4]](https://arxiv.org/pdf/1905.04648)。

![混沌实验四步：没找到差异，信心才增加](assets/16-chaos-drills/fig-03.svg)

### 2.3 稳定状态用输出指标

Principles 要求假设围绕稳定状态行为来建，关注系统可测量的输出，不看系统的内部属性[[2]](https://principlesofchaos.org/)。Netflix 论文给了自己的例子：用 SPS（每秒开始播放的流数）作为系统总体健康的主要指标；SPS 在一天之内变化缓慢、可以预测[[3]](https://arxiv.org/pdf/1702.05843)，适合拿来比较两组。ChAP 论文展示的 KPI 是客户端设备上报的累计起播错误百分比[[4]](https://arxiv.org/pdf/1905.04648)。

两个指标都从用户那一端量，和 SRE-02 选 SLI 的原则一致：量用户感受到的，不量最好量的。推论：稳定状态指标就是这个服务的 SLI，演练的通过与否和 SLO 用同一把尺子。这样做有一个直接的好处：演练消耗多少错误预算可以算出来（3.3 节），演练的结论也能直接和 SLO 对照。

内部属性为什么不行？被注入的组件 CPU 升高、队列变长，是注入的预期结果，不说明用户受了影响；反过来，用户受影响时内部指标也可能看不出异常。SRE-15 第 9 章的 Slack 事故里，依赖变慢让线程都在等网络，CPU 利用率反而下降。用内部属性作稳定状态，实验结论会和用户的实际体验脱节。

### 2.4 变量要像真实事件

Principles 说混沌变量反映真实世界的事件，按潜在影响或估计的发生频率排优先级[[2]](https://principlesofchaos.org/)。Netflix 论文列出了几种变量：Chaos Kong 演练模拟整个 Amazon EC2 区域故障，FIT（Failure Injection Testing）让 Netflix 服务之间的请求失败，验证系统能否优雅降级[[3]](https://arxiv.org/pdf/1702.05843)；除硬件和软件故障外，还可以改变服务收到的请求速率、修改运行时参数，或改变在系统里传播的元数据[[3]](https://arxiv.org/pdf/1702.05843)。

两条补充：

- **组合事件**。论文引用的研究表明，许多故障由多个事件的组合触发，而不是单个事件[[3]](https://arxiv.org/pdf/1702.05843)。只注入单个故障，覆盖不到这类问题；第 9 章的 LDFI 专门处理组合。
- **要找的是系统性弱点**。Principles 列举了几种：服务不可用时回退设置不当，超时调得不对造成的重试风暴，下游依赖收到过多流量而宕掉，单点故障引发的级联故障[[2]](https://principlesofchaos.org/)。这几条和 SRE-15 的护栏一一对应：回退对应降级，重试风暴对应重试预算，下游过载对应限流和舱壁。

推论：选变量时先翻 SRE-15 的依赖度量表，每一行护栏都对应一个变量，“这个依赖延迟升到 P99 的 3 倍”“这个依赖返回 50% 错误”，再按依赖的关键程度排序。

实验要在系统真实运行的地方做才有意义，但生产上的实验会伤到真实用户，所以要把影响限住。

## 第 3 章 · 在生产里做，但先控制爆炸半径

### 3.1 为什么要在生产里做

Principles 的理由是：系统的行为取决于环境和流量模式，利用率的表现随时会变，采样真实流量是可靠捕捉请求路径的唯一方式；为了保证实验真实、与当前部署的系统相关，混沌工程强烈倾向于直接对生产流量做实验[[2]](https://principlesofchaos.org/)。Netflix 论文说得更具体：即使能在测试环境里复现整个系统，也仍然需要在生产里做实验，因为测试环境永远复现不了系统的全部方面，例如合成客户端和真实客户端行为之间的差别[[3]](https://arxiv.org/pdf/1702.05843)。

在生产里做，也是演练能给出现状实测值的前提。SRE-13 的切流用时、SRE-14 的切主丢写量，在预发环境量出来的数字，只能记成“预发实测”，不能当生产的现状。

### 3.2 爆炸半径怎么限

Principles 的最后一条原则是最小化爆炸半径：在生产里做实验有可能给客户带来不必要的痛苦；可以容许一些短期的负面影响，但实验者有责任保证实验的影响最小、可控[[2]](https://principlesofchaos.org/)。Netflix 论文给了一种办法：有的实验只对一部分用户施加事件，让这部分用户体验故障，其他用户正常[[3]](https://arxiv.org/pdf/1702.05843)。

ChAP 论文里的示例把比例写得很清楚[[4]](https://arxiv.org/pdf/1905.04648)：

- 随机选 1% 的活跃用户进实验组，另随机选 1% 进对照组。
- 基线集群和实验集群各为原集群的 1%，示例中各 2 台服务器。推论：原集群约 200 台。
- 实验组用户的流量路由到被注入故障的实验集群，对照组用户的流量路由到基线集群[[4]](https://arxiv.org/pdf/1905.04648)；两组的差异就是注入的影响。

工具层面也有限范围的手段。Chaos Mesh 提供多种过滤规则，按标签、注解等选择注入目标，还支持命名空间白名单，用来更好地控制爆炸半径[[10]](https://chaos-mesh.org/)。AWS FIS 的 PERCENT(n) 从识别出的目标里随机选 n% 执行动作，例如 PERCENT(25) 选 25%[[11]](https://docs.aws.amazon.com/fis/latest/userguide/targets.html)，选出的比例不能少于一个资源[[11]](https://docs.aws.amazon.com/fis/latest/userguide/targets.html)。算一下（示意）：8 个目标时 PERCENT(25) 是 2 个，PERCENT(50) 是 4 个；40 个目标时 PERCENT(25) 是 10 个；8 个目标时 PERCENT(10) 是 0.8 个，不到一个资源，不允许。

范围限的是用户和资源，时间要另外限：同样 1% 的用户，暴露 30 分钟和暴露 2 小时，消耗的预算差 4 倍。

### 3.3 演练也花错误预算

按 SRE-02 的口径算一个示意：SLO 99.9%，30 天窗口，预算折成全量不可用的时间是

$$30 \times 24 \times 60 \times 0.1\% = 43.2 \text{ 分钟}$$

演练按最坏情况算：实验组的用户全部失败。消耗折成全量分钟是“用户比例 × 时长”：

| 实验（示意） | 折算 | 占月度预算 |
|---|---|---|
| 1% 用户 × 30 分钟 | 0.3 分钟 | 0.7% |
| 1% 用户 × 120 分钟 | 1.2 分钟 | 2.8% |
| 5% 用户 × 30 分钟 | 1.5 分钟 | 3.5% |
| 100% 用户 × 5 分钟 | 5.0 分钟 | 11.6% |

算式：$`0.01 \times 30 = 0.3`$，$`0.3 / 43.2 \approx 0.7\%`$；其余三行同理。

这张表给出两条推论。第一，演练的预算消耗要事先算好，记在演练的设计里，和变更、事故一起从同一个预算里扣。第二，预算快用完时停止演练，这和 SRE-02 第 8 章的预算策略一致：预算花完，有风险的变更先停，演练也是一种有风险的变更。最坏情况的估算偏保守，实际有中止条件（第 4 章）时消耗会小得多，但设计时按最坏情况审批。

![演练也花错误预算：1% 用户 30 分钟只占 0.7%](assets/16-chaos-drills/fig-04.svg)

### 3.4 从预发开始，再上生产

LitmusChaos 的文档描述了一条路径：先在预发环境跑混沌实验，最终到生产，找出 bug 和弱点，修复它们，系统的韧性随之提高[[12]](https://docs.litmuschaos.io/docs/introduction/what-is-litmus)。

建议的顺序：同一个实验先在预发跑一遍，主要验证三件事：注入能不能按预期生效，中止条件能不能触发，回退命令能不能把系统恢复。三件事都过了，再上生产的小比例，比例和时长按 3.3 节的表批。这样，预发环境承担的是“验证演练本身”，生产承担的是“验证系统”；1.1 节案例里缺的正是前一步。

比例限住了最坏情况的范围，时间还要靠中止条件来限：实验一旦伤到稳定状态，要能自动停，不能等人发现。

## 第 4 章 · 中止条件写在开始之前

### 4.1 FIS 的做法：先定稳定状态，再把它写成告警

AWS FIS 的中止条件是这样定义的：如果实验到达你用 Amazon CloudWatch 告警定义的阈值，就停止实验[[5]](https://docs.aws.amazon.com/fis/latest/userguide/stop-conditions.html)。文档要求的顺序是先定义应用或服务的稳定状态，再用稳定状态建一个 CloudWatch 告警，一旦应用到达性能不可接受的状态，这个告警就能用来停止实验[[5]](https://docs.aws.amazon.com/fis/latest/userguide/stop-conditions.html)。实验模板是实验的蓝图，包含动作、目标和中止条件[[13]](https://docs.aws.amazon.com/fis/latest/userguide/what-is.html)。

这套顺序和第 2 章的四步是同一件事。稳定状态既是实验的假设（两组没有差异），也是中止的依据（差异大到不可接受）。两者用同一个指标，只是阈值不同：假设检验关心“有没有统计上的差异”，中止关心“差异是否已经大到伤害用户”。

中止条件在 FIS 里不是必填项。模板可以显式写成不指定中止条件，source 为 none[[5]](https://docs.aws.amazon.com/fis/latest/userguide/stop-conditions.html)。工具允许这样写，不等于这样写合适。建议把“模板有没有中止条件”作为演练评审的第一条检查（第 12 章）。

### 4.2 中止看用户侧的指标

ChAP 用两类指标判断注入是否伤害了系统：实验组与对照组用户的 KPI，以及实验集群与基线集群的健康指标[[4]](https://arxiv.org/pdf/1905.04648)。前者是用户那一端，后者是服务那一端。中止用的是前者：ChAP 在实验中发现对客户的影响过大时，会提前停止实验[[4]](https://arxiv.org/pdf/1905.04648)。

ChAP 在中止的快慢上下过功夫。为了更快拿到能说明客户是否受影响的关键业务指标，它依赖一个内部流处理系统 Mantis[[4]](https://arxiv.org/pdf/1905.04648)：实验开始时 ChAP 启动一个 Mantis 作业，统计实验组和基线组用户成功与失败的起播和下载事件，每秒回传一次给 ChAP[[4]](https://arxiv.org/pdf/1905.04648)，数据的延迟是秒级而不是分钟级[[4]](https://arxiv.org/pdf/1905.04648)。实验结束后的完整分析交给 Netflix 的自动金丝雀分析系统 Kayenta[[4]](https://arxiv.org/pdf/1905.04648)。论文承认，用于中止的这项客户影响检验比 Kayenta 用的非参数统计检验粗糙，但它能在实验对受影响用户冲击很大时限制伤害[[4]](https://arxiv.org/pdf/1905.04648)。

这里有两条推论：

- **中止和结论用两套检验**。中止要快、可以粗；结论要准，可以等实验跑完再算。把两件事混在一个阈值里，要么停得太慢，要么误停太多。
- **中止指标的数据管道本身是依赖**。如果中止指标走的是分钟级聚合的监控，中止就快不过监控的延迟；如果监控和被注入的系统共用基础设施，注入可能连中止信号一起打掉。这和 SRE-15 第 9 章 Slack 事故里“看板和告警与后端数据库不在同一 VPC、依赖同一批 Transit Gateway”是同一类问题。

### 4.3 中止要多快：一个示意

设中止告警按 60 秒一个周期评估，连续 3 个数据点越线才触发（示意参数，不是任何工具的默认值）。最坏情况下，从伤害开始到中止约 180 秒。按 3.3 节的折算：

| 情形（示意） | 暴露时长 | 1% 用户时的全量等效 |
|---|---|---|
| 有自动中止：告警约 3 分钟触发 | 3 分钟 | $`0.01 \times 3 = 0.03`$ 分钟 |
| 没有中止条件：30 分钟后才有人注意 | 30 分钟 | $`0.01 \times 30 = 0.30`$ 分钟 |

两者差 10 倍。对 43.2 分钟的月度预算而言，前者约 0.07%，后者约 0.7%。比例本身都不大，差别在可控性：自动中止的上限在设计时就算得出来，靠人注意的上限取决于那天谁在看屏幕。

推论：中止的延迟应当写进演练设计，和比例、时长一起批。告警周期越长、需要的连续数据点越多，误停越少，但暴露越久；这个权衡和 SRE-06 讲的告警窗口是同一个问题。

![中止条件：告警 3 分钟触发，比人工发现少暴露 10 倍](assets/16-chaos-drills/fig-05.svg)

### 4.4 回退计划要可执行、演练前跑过

中止条件只负责“停止注入”。停了以后系统能不能回到原样，取决于回退计划。DiRT 的测试设计要求里有一条：所有测试必须包含一个回退或回滚计划，以防出问题[[6]](https://cloud.google.com/blog/products/management-tools/shrinking-the-time-to-mitigate-production-incidents)。SRE 书在 1.1 节的案例之后加了一条规定：大规模演练前必须彻底测试回滚流程[[1]](https://sre.google/sre-book/emergency-response/)。

那次案例里，回滚失败后团队用的是“一个已经测过的办法”[[1]](https://sre.google/sre-book/emergency-response/)。区别就在这里：测过的办法能用，没测过的不能用。工具可以让回退更快，例如 Chaos Mesh 的面板能实时观察实验状态，并快速回滚注入的故障[[10]](https://chaos-mesh.org/)；但工具只能撤销它自己注入的东西。注入引发的二次变化，例如缓存被清空、连接池被重建、自动扩缩容做了动作，要靠回退计划里另写步骤。

建议的写法：

1. 回退步骤写成可以复制执行的命令或 API 调用，不写“恢复配置”这类描述。
2. 每一步写预期的观察结果，例如“基线集群错误率回到注入前 ±0.1 个百分点”（示意）。
3. 演练前在预发环境把注入和回退完整执行一遍，记录回退用时。
4. 写明回退失败时的下一步：找谁、用哪个已经测过的备用办法。

DiRT 的博客也提醒，演练在生产服务上操作，一个未知的 bug 可能让整个服务进入无法自动恢复、不容易恢复、甚至没有文档可依的状态[[6]](https://cloud.google.com/blog/products/management-tools/shrinking-the-time-to-mitigate-production-incidents)。回退计划要覆盖的正是这种情况。

一个实验能安全地跑一次以后，下一个问题是怎么让它持续地跑。系统每天都在变，一次实验的结论会过期。

## 第 5 章 · 从 Chaos Monkey 到持续验证

### 5.1 Chaos Monkey：从单实例开始，只在工作时间

Netflix 多年来运行一个内部服务 Chaos Monkey：它随机挑选托管生产服务的虚机实例，然后终止它们，目的是鼓励工程师把服务设计成能承受单个实例故障[[3]](https://arxiv.org/pdf/1702.05843)。Chaos Monkey 只在正常工作时间活动，这样如果某个服务因为实例被终止而出问题，工程师能很快响应[[3]](https://arxiv.org/pdf/1702.05843)。

按每天 8 小时、每周 5 天示意，工作时间是一周 168 小时中的 40 小时，不到四分之一。这个限制本身就是一种爆炸半径控制，限的是“出事时有没有人”。推论：持续运行的实验，第一条约束是有人值守的时间窗，不是技术参数。

### 5.2 频率和爆炸半径成反比

Netflix 论文给了一个对比：Chaos Monkey 在工作日持续运行，Chaos Kong 每月一次[[3]](https://arxiv.org/pdf/1702.05843)；Chaos Kong 模拟的是整个 Amazon EC2 区域故障[[3]](https://arxiv.org/pdf/1702.05843)。按月一次算，一年 12 次区域撤离演练。

单实例故障天天打，区域故障一月打一次。推论：爆炸半径越大的演练频率越低，因为每次的预算消耗和组织成本都更高；但不能因此不做，区域级的切流路径（SRE-13）只有在区域级演练里才验证得到。

### 5.3 为什么必须自动化

Principles 说，手工运行实验费力，最终不可持续[[2]](https://principlesofchaos.org/)。Netflix 论文把自动化列为第四条原则，理由是系统在不断演变，过去实验给出的信心会随时间降低，要靠自动化让实验持续运行[[3]](https://arxiv.org/pdf/1702.05843)。演变有多快：Netflix 的工程师每天往生产推送新代码、修改运行时配置参数几百次[[3]](https://arxiv.org/pdf/1702.05843)。

推论：一次演练的结论只对演练那天的系统有效。“切流路径 B 实测 4 分钟”这样的实测值要带日期；日期之后的每次变更都可能让它失效，所以复测的频率要跟着变更频率走。

### 5.4 平台化：ChAP 和 Monocle

ChAP（Chaos Automation Platform）是 Netflix 在微服务架构内运行混沌实验的平台[[4]](https://arxiv.org/pdf/1905.04648)。多数 ChAP 实验评估的是：某个服务降级时，整个系统是否仍然健康；关注两种失效模式，服务变慢（响应延迟上升）和服务直接失败（返回错误）[[4]](https://arxiv.org/pdf/1905.04648)。这两种模式和 SRE-15 第 1 章“依赖坏了先表现为变慢”一致。

要自动生成实验，先要知道有哪些依赖。ChAP 配了一个服务 Monocle，负责自省 Netflix 的服务、收集依赖信息，并据此生成实验[[4]](https://arxiv.org/pdf/1905.04648)。它整合三个来源：遥测系统、链路追踪系统，以及直接查询运行中的服务器拿到的配置，例如超时值[[4]](https://arxiv.org/pdf/1905.04648)。

Monocle 不是随机挑依赖，它给每个依赖打一个关键程度分，用来排实验优先级[[4]](https://arxiv.org/pdf/1905.04648)，因为更关键的依赖出错时伤害最大，所以要更早、更频繁地实验[[4]](https://arxiv.org/pdf/1905.04648)。关键程度分是四项之积[[4]](https://arxiv.org/pdf/1905.04648)：

| 因子 | 取值 |
|---|---|
| 依赖类型 | RPC 客户端 1，Hystrix 命令 100 |
| 过去 7 天触发该依赖的入站请求最大占比 | <0.1% 记 0，<1% 记 10，<10% 记 100，≤100% 记 1000 |
| 重试系数 | 1 + 配置的重试次数 |
| 关联的交互数 | RPC 客户端算包住它的 Hystrix 命令数，反之亦然 |

每个实验的优先级再乘两项：安全分（安全 +1，不安全 −1）和实验权重（失败 3，延迟 2，延迟导致失败 1），然后按优先级顺序只运行得分为正的实验[[4]](https://arxiv.org/pdf/1905.04648)。

算一个示意。依赖 A 是 Hystrix 命令，30% 的入站请求会触发它，配了 2 次重试，关联 2 个 RPC 客户端：$`100 \times 1000 \times 3 \times 2 = 600{,}000`$；失败实验乘 3 得 1,800,000，延迟实验乘 2 得 1,200,000。依赖 B 是 RPC 客户端，5% 的请求触发，不重试，关联 1 个：$`1 \times 100 \times 1 \times 1 = 100`$，失败实验得 300。依赖 C 只被 0.05% 的请求触发，占比档为 0，乘积为 0；按 Monocle 只运行正分实验的规则，该实验不会被运行。

这个公式的价值不在具体系数，而在它把三件事放进了排序：流量占比（影响面）、重试次数（SRE-15 讲的放大），以及实验是否安全。重试系数进了关键程度，说明配了重试的依赖被认为更危险，这和 SRE-15 第 3 章的结论一致。

自动化也有代价。论文写道：一个自动生成的实验揭示了疑似弱点后，韧性工程团队的成员要花时间分析结果，确认它真的是弱点[[4]](https://arxiv.org/pdf/1905.04648)；误报率必须低，否则服务团队会对实验结果失去信心[[4]](https://arxiv.org/pdf/1905.04648)。推论：自动演练的产出要按告警的标准管，误报多了，没人再看。

### 5.5 进流水线

Azure Chaos Studio 的文档列出了两个和发布相关的用法：大型活动之前，在预发环境运行场景，验证系统能处理预期的失效模式；在 CI/CD 流水线里把场景或实验作为部署门禁，在韧性退化进入生产之前抓住它[[14]](https://learn.microsoft.com/en-us/azure/chaos-studio/chaos-studio-overview)。

推论：部署门禁只能放在预发，比例和时长要短到不拖慢发布；它抓的是“这次改动让某条降级路径失效”这类回归，不替代生产里的实验。二者的分工和 SRE-09 的测试与灰度一样：前者在进生产前筛，后者在生产里确认。

![演练的频率和爆炸半径成反比](assets/16-chaos-drills/fig-06.svg)

持续验证需要工具。不同工具注入故障的层次不同，中止条件从哪来也不同。

## 第 6 章 · 工具：FIS、Chaos Mesh、LitmusChaos、Chaos Studio 各管什么

### 6.1 AWS FIS

AWS Fault Injection Service 是全托管的服务，用来运行故障注入实验，改进应用的性能、可观测性和韧性[[15]](https://aws.amazon.com/fis/)。它的三个概念在前面几章都出现过：实验模板包含动作、目标和中止条件[[13]](https://docs.aws.amazon.com/fis/latest/userguide/what-is.html)；目标可以按比例随机选，PERCENT(n) 不能少于一个资源[[11]](https://docs.aws.amazon.com/fis/latest/userguide/targets.html)；中止条件是 CloudWatch 告警[[5]](https://docs.aws.amazon.com/fis/latest/userguide/stop-conditions.html)。注入发生在云资源和 API 这一层，稳定状态从 CloudWatch 来。

### 6.2 Chaos Mesh

Chaos Mesh 是为 Kubernetes 设计的混沌工程平台[[10]](https://chaos-mesh.org/)。它利用 CRD 与 Kubernetes 生态集成[[10]](https://chaos-mesh.org/)：按故障类型定义多种 CRD，每种类型实现一个独立的控制器[[16]](https://chaos-mesh.org/docs/)。组件有三个：可视化的 Chaos Dashboard、核心逻辑 Chaos Controller Manager、负责执行的 Chaos Daemon；Daemon 以 DaemonSet 运行，默认拥有特权（可以关闭）[[16]](https://chaos-mesh.org/docs/)。它没有特殊依赖，可以直接部署在 Kubernetes 集群上，包括 minikube 和 kind[[10]](https://chaos-mesh.org/)。

范围控制前面讲过：按标签、注解选择目标，加命名空间白名单[[10]](https://chaos-mesh.org/)；观测和回退靠面板实时观察、快速回滚[[10]](https://chaos-mesh.org/)。推论：Daemon 默认带特权，意味着混沌工具本身是集群里权限最高的组件之一，它的部署和访问控制要按生产组件管。

### 6.3 LitmusChaos

LitmusChaos 帮助 SRE 和开发者以云原生的方式实践混沌工程，实验发布在 ChaosHub 上[[17]](https://github.com/litmuschaos/litmus)。项目的使命是帮助 Kubernetes SRE 和开发者找出 Kubernetes 和非 Kubernetes 平台上应用和平台的弱点[[12]](https://docs.litmuschaos.io/docs/introduction/what-is-litmus)。

Litmus 有一个和稳定状态直接相关的机制：探针。它支持四类探针：httpProbe 查询健康或下游 URI，cmdProbe 执行用户写的 shell 健康检查，k8sProbe 对原生和自定义 Kubernetes 资源做增删改查，promProbe 执行 PromQL 查询并按条件匹配 Prometheus 指标[[18]](https://docs.litmuschaos.io/docs/concepts/probes)。探针有五种运行模式：SOT（实验开始时）、EOT（实验结束时）、Edge、Continuous（注入期间持续轮询）和 OnChaos[[18]](https://docs.litmuschaos.io/docs/concepts/probes)。

推论：SOT 探针对应“开始前稳定状态成立”，Continuous 或 OnChaos 对应中止条件，EOT 对应“回退后恢复到稳定状态”。一个实验三种都配，第 2 章的假设、第 4 章的中止和回退就都有了机器可检查的形式。

### 6.4 Azure Chaos Studio

Azure Chaos Studio 是用于混沌工程和 Azure 韧性测试的托管服务[[14]](https://learn.microsoft.com/en-us/azure/chaos-studio/chaos-studio-overview)。除了 5.5 节的 game day 和部署门禁，文档还列了事故复现：故障之后复现同样的失效模式，验证修复确实提高了韧性；运行结束后得到一份场景报告，是对过程的结构化记录[[14]](https://learn.microsoft.com/en-us/azure/chaos-studio/chaos-studio-overview)。事故复现正是第 10 章说的“行动项完成后复测”。

### 6.5 选型：先问两个问题

| 工具 | 注入在哪一层 | 范围怎么限 | 中止与观测 | 依据 |
|---|---|---|---|---|
| AWS FIS | 云资源与 API | 目标选择、PERCENT(n) | CloudWatch 告警 | AWS 文档 |
| Chaos Mesh | Kubernetes 对象（Pod、网络等） | 标签、注解、命名空间白名单 | 面板观察、快速回滚 | 项目文档 |
| LitmusChaos | Kubernetes 及非 Kubernetes 平台 | 实验定义 | 四类探针、五种模式 | 项目文档 |
| Azure Chaos Studio | Azure 资源 | 场景定义 | 场景报告、与监控配合 | 微软文档 |

这张表是本文按各家文档整理的。选型时先问两个问题：故障要注入在哪一层（云资源 API、Kubernetes 对象、应用内的调用），稳定状态和中止条件从哪个系统来。注入层次决定了能验证哪些目标和手段：区域撤离和副本故障域要在云资源层打，依赖护栏常常要在应用调用层打，例如 ChAP 那样在调用路径上注入延迟和错误。

工具只负责注入和停止。假设、稳定状态指标、比例和时长、回退计划，都要实验设计者自己写，这些在第 12 章的清单里。

![四个工具：注入的层次和中止条件的来源不同](assets/16-chaos-drills/fig-07.svg)

工具验证的是系统。故障里还有人和流程，它们要用另一种演练来练。

## 第 7 章 · game day 和 DiRT：练的是人和流程

### 7.1 DiRT：跨团队协调、有规则的故障

Google 用两类演练帮助学习：DiRT（Disaster Recovery Testing）和 Wheel of Misfortune[[6]](https://cloud.google.com/blog/products/management-tools/shrinking-the-time-to-mitigate-production-incidents)。DiRT 是在 Google 内部跨团队协调的一组活动：一组工程师在规定的时段里计划并执行真实和虚构的故障，检验相关团队的响应是否有效[[6]](https://cloud.google.com/blog/products/management-tools/shrinking-the-time-to-mitigate-production-incidents)。SRE Workbook 里也有一个例子：伦敦的一位 SRE 准备了一整套灾难场景，在 Google 的灾难恢复演练周里运行[[19]](https://sre.google/workbook/on-call/)。

DiRT 有一套明文规则，博客列出了五条[[6]](https://cloud.google.com/blog/products/management-tools/shrinking-the-time-to-mitigate-production-incidents)：

| 规则 | 内容 | 防的是什么（本文分析） |
|---|---|---|
| 优先级 | 真实的紧急情况优先于 DiRT 演练 | 演练占用了处理真实事故的人和注意力 |
| 沟通协议 | 各类通告和全局协调怎么发 | 别人把演练当成真实事故，或把真实事故当成演练 |
| 影响预期 | 生产服务是否预期会受影响 | 影响范围事后才讨论 |
| 测试设计要求 | 所有测试都要有回退或回滚计划，以防出问题 | 1.1 节那种回滚失败 |
| 评审与批准 | 所有测试都由一个跨职能的技术团队评审和批准，这个团队不是协调团队 | 设计者给自己的演练放行 |

最后一条和 SRE-07 的指挥体系是一个道理。SRE-07 讲事故指挥官不动手，把决策和操作分给不同的人；DiRT 把设计演练和判断演练是否安全分给不同的团队。推论：小团队没有独立的评审团队时，至少让不参与设计的值班负责人签字，评审要点见第 12 章。

### 7.2 DiRT 是从小做起的

博客也写了 DiRT 早期的样子，认为那种做法对没有专职灾难测试团队的组织更实际[[6]](https://cloud.google.com/blog/products/management-tools/shrinking-the-time-to-mitigate-production-incidents)：起初，DiRT 只是面向用户服务的工程师做的少量理论测试，彼此孤立、范围很窄，例如“某台 DNS 服务器访问不了会怎样”“这个工程师是不是拉起这个服务时的单点”[[6]](https://cloud.google.com/blog/products/management-tools/shrinking-the-time-to-mitigate-production-incidents)。随着年头增加，测试会自然扩大规模和范围，目标是找出服务之间、团队之间接口上的弱点[[6]](https://cloud.google.com/blog/products/management-tools/shrinking-the-time-to-mitigate-production-incidents)。

第二个例子要多看一眼：“这个工程师是不是单点”。DiRT 测的不只是系统，博客明确说，DiRT 还要检验人如何组织起来、如何相互配合、如何使用事先建立的应急流程[[6]](https://cloud.google.com/blog/products/management-tools/shrinking-the-time-to-mitigate-production-incidents)。1.1 节的案例里“没有遵循几周前才建立的事故响应流程”，就是这一类问题。

博客对成本的态度也写得清楚：长期看 DiRT 的学习价值抵得上它的成本，但要考虑这些演练是否扰动过大[[6]](https://cloud.google.com/blog/products/management-tools/shrinking-the-time-to-mitigate-production-incidents)。这和第 3 章的预算对账是同一个权衡。

![DiRT 的五条规则：真实故障优先，每个测试都要能撤回](assets/16-chaos-drills/fig-08.svg)

### 7.3 game day：同一批人、事先通知、记下教训

AWS Well-Architected 可靠性支柱有一条最佳实践叫“定期做 game day”（REL12-BP05）。这一页已标注为仅供历史参考、将来会被弃用，更新的指导并入了 Well-Architected Framework 白皮书[[9]](https://docs.aws.amazon.com/wellarchitected/latest/reliability-pillar/rel_testing_resiliency_game_days_resiliency.html)，但内容对设计 game day 仍然具体：

- **目的**：game day 在类似生产的环境里模拟事件，检验系统、流程和团队的响应；目的是执行团队在事件真实发生时会执行的同样动作[[9]](https://docs.aws.amazon.com/wellarchitected/latest/reliability-pillar/rel_testing_resiliency_game_days_resiliency.html)。
- **谁参加**：让在生产中负责处理这类情况的同一批团队参加[[9]](https://docs.aws.amazon.com/wellarchitected/latest/reliability-pillar/rel_testing_resiliency_game_days_resiliency.html)；game day，尤其第一次，应让全体成员参加，所有相关方事先知道日期、时间和要模拟的场景[[9]](https://docs.aws.amazon.com/wellarchitected/latest/reliability-pillar/rel_testing_resiliency_game_days_resiliency.html)。
- **过程中**：观察到任何负面影响，就回滚测试，再通过自动手段或 runbook 里写明的人工干预修复问题[[9]](https://docs.aws.amazon.com/wellarchitected/latest/reliability-pillar/rel_testing_resiliency_game_days_resiliency.html)。
- **频率**：定期做，让团队形成应对的习惯[[9]](https://docs.aws.amazon.com/wellarchitected/latest/reliability-pillar/rel_testing_resiliency_game_days_resiliency.html)；建立一个 game day 计划，规定频率、范围和目标[[9]](https://docs.aws.amazon.com/wellarchitected/latest/reliability-pillar/rel_testing_resiliency_game_days_resiliency.html)。
- **之后**：记录并吸收经验教训，这是一个反馈闭环，系统地收集 game day 的发现，用来改进系统、流程和团队能力[[9]](https://docs.aws.amazon.com/wellarchitected/latest/reliability-pillar/rel_testing_resiliency_game_days_resiliency.html)。

同一页列出的常见反模式，比上面的正面清单更有用[[9]](https://docs.aws.amazon.com/wellarchitected/latest/reliability-pillar/rel_testing_resiliency_game_days_resiliency.html)：

1. 流程写成了文档，但从不演练。
2. 演练不让业务决策者参加；只关注技术故障，不让业务相关方参与。
3. 做了 game day，但没有通知所有相关方。
4. 没有把 game day 的经验教训并入恢复流程。
5. 因为故障或 bug 责怪团队。

第 5 条和 SRE-08 的无责复盘一致：演练发现的问题如果变成对某个团队的考核，下一次就没人愿意把真问题暴露出来。第 2 条对应 SRE-11：RTO 和降级的取舍最后要业务方拍板，切流时“先保哪个业务”这种决定，演练里不出现业务决策者，真实事故里就会临时找人。

### 7.4 game day 的场景从未实测的目标里挑

game day 能确认关键系统和服务被 runbook 覆盖，并且能及时扩容或恢复[[9]](https://docs.aws.amazon.com/wellarchitected/latest/reliability-pillar/rel_testing_resiliency_game_days_resiliency.html)。建议的选题顺序：

1. SRE-11 中 RTO 最紧、且从没实测过恢复用时的业务。
2. SRE-13 中没实测过生效时间的切流路径。
3. SRE-15 中“降级是否演练过”一栏为否的依赖。
4. 最近一年复盘（SRE-08）里重复出现的触发类型。

每个场景都写成一个假设和一个目标值，例如“区域 A 撤离，30 分钟内流量全部切到区域 B，订单成功率不低于 99%”（示意）。game day 的结论是这个目标值有没有达到、实测是多少，不是“演练顺利完成”。

DiRT 和 game day 规模大、频率低，一年做几次。值班的个人能力需要更频繁、更便宜的练习。

## 第 8 章 · Wheel of Misfortune：值班的桌面演练

### 8.1 形式

Wheel of Misfortune 是检验应急响应技巧的角色扮演场景，目的是通过一次纯模拟的紧急情况来学习：工程师按照传统角色扮演游戏的方式，逐步走一遍排查和处置的步骤[[6]](https://cloud.google.com/blog/products/management-tools/shrinking-the-time-to-mitigate-production-incidents)。SRE 书第 28 章把它叫 Disaster Role Playing，也常被叫作 Wheel of Misfortune 或 Walk the Plank[[20]](https://sre.google/sre-book/accelerating-sre-on-call/)。

SRE 书描述的流程[[20]](https://sre.google/sre-book/accelerating-sre-on-call/)：

| 环节 | 做法 |
|---|---|
| 频率 | 每周一次 |
| 选人 | 主持人（GM）挑两名组员分别当主值班和副值班，和 GM 一起站到前面 |
| 场景 | GM 事先准备；可以基于新成员没经历过、老成员已经忘了的历史故障，也可以是新功能或即将上线功能的假想故障 |
| 开始 | 宣布一个告警，值班的两人说出要做什么来止损和调查 |
| 过程 | 接下来 30–60 分钟，主副值班尝试找出根因；GM 按需要补充上下文，例如故障期间监控面板上的曲线是什么样 |
| 升级 | 需要向本组以外升级时，GM 扮演那个团队的成员 |
| 纠偏 | GM 有时要把值班者从错误线索上引回来，或者加别的刺激、追问来制造紧迫感 |

Google Cloud 的博客对主持人（DM）的要求更具体[[6]](https://cloud.google.com/blog/products/management-tools/shrinking-the-time-to-mitigate-production-incidents)：

- DM 通常是熟悉服务如何工作、如何交互的资深工程师，要知道底层问题是什么、主要的缓解路径是什么。
- 演练通常从 DM 描述玩家如何得知故障开始：告警、客服来电、经理发来的消息。
- 信息要完整，DM 不应隐瞒真实场景中本来能知道的信息。
- 其余组员旁观，除非 DM 或玩家点名。

博客把 TTM（time to mitigate）定义为从第一响应人确认收到告警，到用户不再受影响的时间[[6]](https://cloud.google.com/blog/products/management-tools/shrinking-the-time-to-mitigate-production-incidents)。Wheel of Misfortune 练的就是这一段：从看到告警到找到止损路径。

### 8.2 为什么有效：手册加练习

SRE 书引言里有一个常被引用的比例：需要人介入时，事先想清楚最佳做法并记录在手册里，比起临场应对，MTTR 大约改善 3 倍；万能的英雄式值班工程师也能把事情做成，但有手册、练过的值班工程师做得好得多[[7]](https://sre.google/sre-book/introduction/)。

按 3 倍示意：临场应对 60 分钟的故障，有手册约 20 分钟；90 分钟的约 30 分钟。这是 SRE 书给的整体比例，不是某次测量，示意值只用来说明量级。

Wheel of Misfortune 把“写手册”和“练手册”合在一次演练里：值班者每说出一步，旁观者都能对照手册看这一步有没有写、写得对不对。SRE Workbook 里的团队在值班前就用它角色扮演最近的事故，练习排查生产问题[[19]](https://sre.google/workbook/on-call/)。

![有手册、练过的值班：MTTR 约为临场应对的三分之一](assets/16-chaos-drills/fig-09.svg)

### 8.3 值班前的练习清单

SRE Workbook 的一个例子：四名新人完成入职培训时，两位 SRE 整理了一份包含两打（约 24 个）重点领域的清单，让大家在进入值班前练习[[19]](https://sre.google/workbook/on-call/)。清单里的例子有：管理生产作业，理解调试信息，把流量从一个集群引走，回滚有问题的软件发布，拦截或限流不需要的流量，拉起额外容量，使用监控系统[[19]](https://sre.google/workbook/on-call/)。

这些条目和前面几篇一一对应：引走流量是 SRE-13 的切流，回滚是 SRE-09 的变更，限流和扩容是 SRE-10 的过载。推论：清单的每一项都应当有一个 Wheel of Misfortune 场景，每个人在进入值班前至少在场景里操作过一次。

频率可以算一下（示意）。8 个人的组每周一次，每次两人上场（主副值班），一年 $`52 \times 2 / 8 = 13`$ 次，每人每年约 13 次，按每次 30–60 分钟算是 6.5–13 小时。只选一人上场时是每人每年 6.5 次。24 个重点领域，每人一年能轮到的场景数和清单长度在同一个量级。

### 8.4 桌面演练之外：动手

SRE 书在同一章接着说：新人可以通过读文档、读复盘、上培训学到不少东西，角色扮演能帮新人进入状态，但亲手破坏或修复真实生产系统得到的经验更好[[20]](https://sre.google/sre-book/accelerating-sre-on-call/)。Wheel of Misfortune 练的是判断和查找，第 7 章的 game day 练的是在真实系统上执行。两者的顺序建议是：先在桌面上把手册走通，再到 game day 里执行一遍。

建议：场景优先从本团队的复盘里取（SRE-08），每次演练后检查手册有没有要改的地方，改动当天提交；演练结果也记进第 10 章的度量表，记“哪个场景、谁上场、手册改了哪几条”。

以上演练验证的是可用性和响应。还有一类问题，这些演练看不出来：系统看起来正常，数据却已经错了。

## 第 9 章 · 故障注入也能找正确性 bug：Jepsen 与错误处理测试

### 9.1 灾难性故障多半出在错误处理代码

Yuan 等人在 OSDI 2014 发表的研究，随机抽取了 Cassandra、HBase、HDFS、Hadoop MapReduce 和 Redis 五个系统中 198 个用户报告的故障[[8]](https://www.usenix.org/system/files/conference/osdi14/osdi14-paper-yuan.pdf)，其中 48 个后果是灾难性的[[8]](https://www.usenix.org/system/files/conference/osdi14/osdi14-paper-yuan.pdf)。主要发现：

| 发现 | 比例 |
|---|---|
| 灾难性故障源于对软件已显式报告的非致命错误处理不当 | 92% |
| 灾难性故障的底层缺陷本可通过对错误处理代码的简单测试发现 | 58% |
| 灾难性故障由错误处理里的低级错误造成，不需要系统专门知识就能检测 | 35% |
| 故障是确定性的：给定合适的输入序列就一定出现 | 74% |
| 故障可以用单元测试复现（153/198） | 77% |
| 只需单个输入事件就能触发 | 23% |
| 需要多个事件的故障中，事件顺序很重要 | 88% |

出处同上[[8]](https://www.usenix.org/system/files/conference/osdi14/osdi14-paper-yuan.pdf)。另外，几乎所有故障在不超过 3 个节点上就能复现，而这些服务平时运行在大量节点上[[8]](https://www.usenix.org/system/files/conference/osdi14/osdi14-paper-yuan.pdf)。

35% 那一类的三种低级模式是：错误处理器为空或只打一行日志；在过于宽泛的异常上中止整个集群；处理器的注释里留着 FIXME 之类“待修复、待办”的标记[[8]](https://www.usenix.org/system/files/conference/osdi14/osdi14-paper-yuan.pdf)。作者据此写了一个简单的静态检查器 Aspirator，在 9 个分布式系统的代码里找出 143 个已被开发者修复或确认的 bug 和坏做法；如果用了它并修掉这些 bug，超过 30% 的灾难性故障本可避免[[8]](https://www.usenix.org/system/files/conference/osdi14/osdi14-paper-yuan.pdf)。

推论有两条。第一，这类问题大部分不需要大规模的生产实验，在测试里对错误处理路径注入错误，就能找到；生产里的混沌实验和这类测试分工不同，前者验证整体的稳定状态，后者验证每一个错误分支。第二，77% 的故障需要多个事件，88% 对顺序敏感，这和第 2 章“许多故障由事件组合触发”是同一个结论，随机注入单个故障很难碰到。

![198 个故障：多数在 3 个节点、一个单元测试里就能复现](assets/16-chaos-drills/fig-10.svg)

### 9.2 Jepsen：在故障下检验一致性承诺

Jepsen 分析过几十个数据库、协调服务和队列，发现过副本发散、数据丢失、读到旧值、读偏斜、锁冲突等问题[[21]](https://jepsen.io/analyses)。它维护一个开源的安全性测试库，并免费发布对具体系统的深度分析[[22]](https://jepsen.io/)；它也接受委托，可以被雇来测试某个数据库、队列或其他系统[[21]](https://jepsen.io/analyses)。读一份分析时，可以留意它是否受被测方委托。

以 etcd 3.4.3 的分析为例，看一次 Jepsen 测试注入了什么、找到了什么[[23]](https://jepsen.io/analyses/etcd-3.4.3)：

- **注入的故障**：隔离单个节点的网络分区，把集群切成多数派和少数派的分区，多数派互相重叠的非传递分区；最多几百秒的时钟偏差；进程暂停和崩溃；因为 etcd 支持动态成员变更，测试中还随机增删节点。没有研究磁盘损坏或其他拜占庭单节点故障。
- **键值操作**：符合其声明，测试中只观察到严格可串行化的一致性。
- **锁**：etcd 的锁在根本上不安全，一个等锁之后不检查租约是否仍有效的 bug 加重了风险；在租约 TTL 2 秒、5 个并发进程、每 5 秒暂停一次进程的条件下，能稳定地造成约 18% 的已确认更新丢失。
- **文档**：2019 年 10 月时 etcd 的 API 保证文档写着“所有 API 调用表现为顺序一致性，这是分布式系统能提供的最强一致性保证”，而顺序一致性严格弱于线性一致性。

推论：Jepsen 式测试找到的是“系统在故障下有没有兑现它写下的承诺”。目标里写的 RPO、一致性级别大多来自厂商文档；SRE-14 第 10 章讲过，Jepsen 这类独立测试和切主演练给出的才是实测。Jepsen 的结论也只对被测版本成立。

### 9.3 LDFI：不随机，从正确的结果倒推

随机注入的局限，Alvaro 等人在 SIGMOD 2015 的论文里说得很直接：Chaos Monkey 这类方法随机探索故障，不太可能找到复杂故障组合造成的罕见错误[[24]](https://people.ucsc.edu/~palvaro/molly.pdf)。他们提出的 LDFI（lineage-driven fault injection）是一种为容错数据管理系统找 bug 的方法：从一个正确的系统结果倒推，判断执行中的哪些故障可能阻止这个结果[[24]](https://people.ucsc.edu/~palvaro/molly.pdf)。

论文用 Kafka 复制协议里一个新近发现的 bug 作例子[[24]](https://people.ucsc.edu/~palvaro/molly.pdf)，要检验的不变式是：写入一旦被确认，就存在于某个正常（未崩溃）的副本上[[24]](https://people.ucsc.edu/~palvaro/molly.pdf)。LDFI 先看这个写入是怎么到达各个副本的（它的“血缘”），只注入能切断这些路径的故障。论文报告，在许多情况下，它的实现 MOLLY 比随机故障注入少用一个数量级的执行次数就能找到 bug[[24]](https://people.ucsc.edu/~palvaro/molly.pdf)。

这和 SRE-14 第 4 章、第 7 章讲过的 Kafka ISR 可以缩到只剩一台是同一类问题：要让一次已确认的写丢失，需要“副本掉出 ISR”和“leader 崩溃”按特定顺序发生。推论：给数据面设计故障注入时，先写下要保护的不变式（已确认的写不丢、读不到回退的值），再按不变式挑注入点，比随机挑效率高。

每种演练都会产出发现。发现如果不记下来、不变成行动项和下一次演练，演练就只是一次活动。

## 第 10 章 · 演练度量表：覆盖率、发现、行动项和频率

前几章的每一种演练都会产生数字：切流用了几分钟，切主丢了几条写，降级路径接住了多少流量，值班者多久找到止损路径。这些数字散在演练报告、聊天记录和复盘里，过一个季度就找不到了。这些数字要收进一张表，表的每一行是一条被验证的目标，不是一次演练活动。

### 10.1 每一行记十栏

| 栏目 | 回答的问题 | 出自 |
|---|---|---|
| 被验证的目标 | 验证的是哪一篇写下的哪一项：某业务的 RTO、某条切流路径、某个依赖的降级 | SRE-11～15 |
| 目标值 | 设计值，例如 RTO 30 分钟 | SRE-11 |
| 方法 | 混沌实验、区域撤离、game day、Wheel of Misfortune、故障注入测试 | 第 2、5、7、8、9 章 |
| 环境与爆炸半径 | 预发还是生产；用户比例、资源比例、时长 | 第 3 章 |
| 稳定状态与中止条件 | 用哪个用户侧指标；越过什么阈值、多快停 | 第 2、4 章 |
| 预算消耗 | 事前估算的最坏值和事后实际值 | 第 3 章 |
| 实测值与日期 | 这次量到的数字，带日期 | 第 5 章 |
| 发现与行动项 | 找到的弱点，对应的行动项编号 | SRE-08 |
| 复测 | 行动项完成后用同一个实验复测的日期和结果 | 第 6 章 |
| 下次演练与负责角色 | 下一次什么时候、哪个角色负责 | SRE-07 |

最容易漏的是“复测”一栏。1.1 节的案例最后促成了库的修复和定期复测的计划[[1]](https://sre.google/sre-book/emergency-response/)；Azure Chaos Studio 把“事故后复现同样的失效模式，验证修复确实提高了韧性”列为一种用法[[14]](https://learn.microsoft.com/en-us/azure/chaos-studio/chaos-studio-overview)。行动项关闭的判定是复测通过，不是代码合入。

### 10.2 一张示意的演练度量表

下面的业务、数字和日期都是示意：

| 被验证的目标 | 目标值 | 方法与范围 | 稳定状态 / 中止 | 实测值与日期 | 发现与行动项 | 复测 |
|---|---|---|---|---|---|---|
| 订单库切主（SRE-14） | 丢写 0，切换 ≤ 60 秒 | 生产，单分片，非高峰 | 下单成功率；低于 99% 停 | 切换 95 秒，丢写 0（2026-10） | 选主超时偏长，A-12 | A-12 关闭后复测：58 秒（2026-11） |
| 区域 A 撤离（SRE-13） | 30 分钟内流量全部到区域 B | 生产，Chaos Kong 式，每月一次 | 全站成功率；低于 99.5% 停 | 22 分钟（2026-11） | 一条 DNS 路径 TTL 偏长，A-15 | 待 A-15 关闭 |
| 推荐服务降级（SRE-15） | 推荐超时时返回静态列表，商品页成功率不变 | 生产，1% 用户，30 分钟 | 商品页成功率；两组差值超过 0.5 个百分点停 | 两组无差异（2026-09） | 无 | 不需要 |
| 值班：缓存集群雪崩（SRE-14 第 8 章） | 15 分钟内找到止损路径 | Wheel of Misfortune | 不适用 | 25 分钟（2026-10） | 手册缺“限流入口”一节，A-18 | 下次轮到同场景时复测 |

读这张表的方式：每一行最后两栏为空的，目标值仍然只是假设。第二行实测 22 分钟，好于目标，但行动项没关，下次演练前要先确认 A-15 是否会改变路径。第四行的实测是人的用时，和系统的实测一样记下来；SRE-17 做度量时，值班的响应用时和切流用时是同一张表里的两列。

![演练度量表按被验证的目标列：实测值、发现、复测日期](assets/16-chaos-drills/fig-11.svg)

### 10.3 覆盖率要有分母

这张表能回答“验证了多少”，前提是知道总共有多少要验证。算一个示意：一个服务有 40 个依赖，每季度能做 4 次演练，一年 16 次，把 40 个依赖都练一遍要 2.5 年。只先练关键程度最高的 10 个，2.5 个季度可以覆盖一遍。

两条推论。第一，分母要来自自动发现的依赖清单，不能来自人记得的依赖，这正是 Monocle 整合遥测、链路追踪和运行中服务器配置去发现依赖的原因[[4]](https://arxiv.org/pdf/1905.04648)。第二，选题按关键程度排序，ChAP 让更关键的依赖更早、更频繁地实验[[4]](https://arxiv.org/pdf/1905.04648)；没有 Monocle 这样的系统，也可以用 5.4 节的公式手算，至少把流量占比和重试次数放进排序。

![40 个依赖每季度练 4 个：全覆盖要 2.5 年，先练最关键的](assets/16-chaos-drills/fig-12.svg)

### 10.4 按被验证的目标记，不按演练次数记

“本季度做了 12 次演练”说明不了可靠性；“40 个关键目标里，30 个有半年内的实测值，其中 4 个没达标、3 个行动项已复测”说明得了。粒度也要和前几篇一致：SRE-14 按存储记、SRE-15 按“调用方 × 依赖”记，演练度量表就按同样的粒度挂在对应的行上，不要再汇总成一个“演练通过率”。

建议：演练度量表和 SRE-11～15 的度量表放在一起评审，每个季度看一次，重点看三类行：从没实测过的、实测值超过半年的、行动项关闭了但没复测的。

表列出来以后，最常见的做法错误也就能逐条对照了。

## 第 11 章 · 反模式与边界

| 反模式 | 现象 | 原因 | 改法 |
|---|---|---|---|
| **没测回滚就做大规模演练** | 演练失控后回滚失败，演练变成事故 | 回滚流程没在测试环境测过，有缺陷，延长了故障[[1]](https://sre.google/sre-book/emergency-response/) | 大规模演练前彻底测试回滚[[1]](https://sre.google/sre-book/emergency-response/)；回退写成命令，先在预发执行一遍 |
| **随机破坏，没有假设** | 关了机器，说不清结果算通过还是失败 | 没有定义稳定状态，也没有对照组[[2]](https://principlesofchaos.org/) | 先写稳定状态和“两组无差异”的假设，再设计变量 |
| **稳定状态用被注入组件的内部指标** | 指标“异常”是注入的预期结果，用户并没受影响；或者反过来 | 混沌实验应关注可测量的输出，不看内部属性[[2]](https://principlesofchaos.org/) | 用用户侧的 KPI 和两组对比，ChAP 同时看两组 KPI 和两个集群的健康[[4]](https://arxiv.org/pdf/1905.04648) |
| **没有中止条件，或靠人盯** | 伤害持续到有人注意，暴露时长取决于那天谁在看 | FIS 的模板允许不指定中止条件[[5]](https://docs.aws.amazon.com/fis/latest/userguide/stop-conditions.html) | 中止条件写成告警并自动停；中止指标走秒级数据，ChAP 用每秒回传的流处理作业[[4]](https://arxiv.org/pdf/1905.04648) |
| **爆炸半径不设上限** | 一次实验用掉月度预算的一大块 | 生产实验可能给客户带来不必要的痛苦[[2]](https://principlesofchaos.org/) | 限用户比例（ChAP 示例 1%[[4]](https://arxiv.org/pdf/1905.04648)）、资源比例和时长，事前算预算消耗 |
| **只在测试环境演练就宣布达标** | 表上写着达标，生产出事时路径不同 | 测试环境永远复现不了生产的全部[[3]](https://arxiv.org/pdf/1702.05843) | 预发验证演练本身，生产小比例验证系统；表上注明实测在哪个环境 |
| **演练只做一次** | 结论过期，新的变更让路径失效 | 系统在变，过去实验的信心随时间降低[[3]](https://arxiv.org/pdf/1702.05843) | 自动化持续运行；表上的实测值带日期，过期就重测 |
| **设计者自己评审安全性** | 范围和影响被低估 | DiRT 要求测试由协调团队之外的跨职能团队评审批准[[6]](https://cloud.google.com/blog/products/management-tools/shrinking-the-time-to-mitigate-production-incidents) | 评审人和设计人分开；小团队至少由不参与设计的人签字 |
| **只练系统不练人** | 系统演练都通过，真实事故里值班者第一次见这种故障 | 有手册、练过的值班工程师比临场应对好得多[[7]](https://sre.google/sre-book/introduction/) | 每周 Wheel of Misfortune[[20]](https://sre.google/sre-book/accelerating-sre-on-call/)，game day 让负责生产的同一批人参加[[9]](https://docs.aws.amazon.com/wellarchitected/latest/reliability-pillar/rel_testing_resiliency_game_days_resiliency.html) |
| **只做可用性演练，不测错误处理和正确性** | 可用性指标正常，数据已经丢了或错了 | 92% 的灾难性故障源于非致命错误处理不当，58% 简单测试就能发现[[8]](https://www.usenix.org/system/files/conference/osdi14/osdi14-paper-yuan.pdf) | 在测试里对错误分支注入错误；数据面按不变式做 Jepsen 式测试 |
| **发现不进行动项，不复测** | 同一个弱点在下一次演练或真实事故里再出现 | 没有把经验教训并入恢复流程是 game day 的常见反模式[[9]](https://docs.aws.amazon.com/wellarchitected/latest/reliability-pillar/rel_testing_resiliency_game_days_resiliency.html) | 发现进 SRE-08 的行动项，关闭的判定是复测通过 |
| **把演练的问题算到团队头上** | 下一次没人愿意暴露真问题 | 因故障或 bug 责怪团队是 game day 的常见反模式[[9]](https://docs.aws.amazon.com/wellarchitected/latest/reliability-pillar/rel_testing_resiliency_game_days_resiliency.html) | 演练发现按无责复盘处理（SRE-08） |

**边界**：

- Chaos Monkey、Chaos Kong、ChAP 来自 Netflix 的论文，DiRT 和 Wheel of Misfortune 来自 Google 的书和博客，都是它们公开描述的做法和规模，不一定适用于规模和组织不同的团队。
- FIS、Chaos Mesh、LitmusChaos、Azure Chaos Studio 的能力以本文核对时的官方文档为准；AWS game day 那一页已标注仅供历史参考。
- OSDI 2014 的比例基于 5 个数据密集型系统的 198 个用户报告故障，其中灾难性的 48 个。
- 预算消耗、中止延迟、PERCENT 选择、Monocle 打分、覆盖率和 Wheel of Misfortune 频率的算例都是示意；“手册让 MTTR 改善约 3 倍”是 SRE 书给的整体比例。

## 第 12 章 · Runbook：设计并执行一次演练的检查清单

清单分四组，对应第 10 章度量表的栏目。每条都写了判定标准；达不到的，不进入下一组。

### 12.1 选题

- [ ] **从未实测的目标里挑**：写明要验证的是哪一篇写下的哪一项。判定：演练设计的第一行是目标和设计值，例如“区域 A 撤离，目标 30 分钟”。
- [ ] **按关键程度和事故记录排序**：先练关键程度高、从没实测过、或最近复盘里出现过的。判定：选题理由能对应到 10.3 节的排序或一份复盘。
- [ ] **写成一个可证伪的假设**：判定：假设里有稳定状态指标和数值，例如“实验组与对照组下单成功率差值不超过 0.5 个百分点”（示意）。

### 12.2 设计

- [ ] **稳定状态用用户侧指标**：判定：指标来自这个服务的 SLI，而不是被注入组件的 CPU 或队列。
- [ ] **变量像真实事件**：判定：变量对应一行护栏或一种公开事故里出现过的故障。
- [ ] **环境与爆炸半径**：先预发，再生产小比例。判定：写明用户比例、资源比例和时长；生产实验的范围不超过评审批准的上限。
- [ ] **预算消耗事先算**：判定：按“比例 × 时长”算出最坏值，并确认当前剩余预算足够；预算策略已触发冻结时不做。
- [ ] **中止条件自动执行**：判定：模板里有中止条件，指标数据的延迟和告警周期写明，算出最坏暴露时长。
- [ ] **回退写成命令并在预发跑过**：判定：每一步有命令和预期观察，预发执行记录和回退用时附在设计里；写明回退失败时的备用办法。
- [ ] **评审人独立于设计人**：判定：评审签字的人没有参与这次设计。

### 12.3 执行

- [ ] **事先通知**：判定：相关方（含业务决策者、可能受影响的依赖方）事先知道日期、时间和场景；真实事故优先，发生时演练立即让路。
- [ ] **两组同时观察**：判定：演练期间有人只盯实验组和对照组的差值，不做其他操作。
- [ ] **到中止条件立即停**：判定：中止由自动化执行，人工判断只能更早停，不能推迟。
- [ ] **记录时间点**：判定：注入开始、首次异常、中止、回退完成、恢复到稳定状态，五个时间点都有。

### 12.4 收尾

- [ ] **实测值写进度量表**：判定：第 10 章度量表上这一行有带日期的实测值和环境。
- [ ] **发现变行动项**：判定：每个发现有 SRE-08 的行动项编号和负责角色。
- [ ] **复测日期写进度量表**：判定：行动项关闭的条件写的是“复测通过”，复测日期已排上。
- [ ] **手册更新**：判定：演练中暴露的手册缺口在一周内提交了修改（建议），并在下一次 Wheel of Misfortune 里用上。

韧性层到这里有了目标、手段和验证：SRE-11 定了 RTO/RPO，SRE-12～15 给出多活、切流、副本和依赖护栏，本篇把它们放进演练里量出实测值。每一篇都留下了一张按自己粒度记的度量表。下一篇 SRE-17 把这些表合起来讲：目标、现状、差距各是什么，口径和粒度怎么定，差距怎样进入下一轮闭环。

## 延伸阅读

- 📎 [SRE-02｜地基｜可靠性从写下目标开始：SLI、SLO 与错误预算的算术](./02-slo-math.md)：演练消耗的错误预算和预算策略
- 📎 [SRE-07｜地基｜事故管理：指挥体系、沟通与先止损](./07-incident-management.md)：演练里的角色分工
- 📎 [SRE-08｜地基｜复盘与组织学习：无责复盘、行动项闭环、怎么读公开事故](./08-postmortem.md)：Wheel of Misfortune 的场景来源，行动项闭环
- 📎 [SRE-11｜韧性｜容灾的目标：RTO/RPO、容灾等级与成本](./11-dr-objectives.md)：要验证的 RTO/RPO
- 📎 [SRE-13｜韧性｜流量调度与故障切换：DNS、Anycast、全局负载均衡与切流](./13-traffic-failover.md)：要实测的切流路径
- 📎 [SRE-14｜韧性｜数据面高可用：数据库、缓存、KV 的副本、一致性与故障域](./14-data-plane-ha.md)：Jepsen 与切主
- 📎 [SRE-15｜韧性｜依赖治理：超时、重试预算、熔断、降级与亚稳态故障](./15-dependency-governance.md)：要验证的依赖护栏
- 📎 [SRE-17｜韧性｜可靠性度量：目标、现状、差距，口径与粒度](./17-reliability-metrics.md)：可靠性度量

## 已知局限与修订记录

1. **一两家的做法**：Chaos Monkey、Chaos Kong、ChAP 来自 Netflix 的论文，DiRT 和 Wheel of Misfortune 来自 Google 的书和博客，是它们公开描述的做法，规模和组织方式不一定适用于其他团队。
2. **工具能力以文档为准**：FIS、Chaos Mesh、LitmusChaos、Azure Chaos Studio 的能力取自本文核对时的官方文档，版本更新后可能变化；第 7 章引用的 AWS game day 最佳实践页面已标注仅供历史参考。
3. **研究样本有范围**：OSDI 2014 的比例基于 5 个数据密集型系统的 198 个用户报告故障。
4. **算例是示意**：演练消耗的错误预算、中止条件的触发时间、PERCENT 选出的资源数、Monocle 打分、Wheel of Misfortune 的轮次、覆盖全部依赖所需的时间都按示意参数算出；第 10 章的业务、数字和日期也是示意。
5. **没有覆盖的部分**：本篇没有展开安全演练（红蓝对抗）和合规要求的灾备演练，也没有讲演练对外部客户的通知流程。

修订记录：2026-11-28 初版。

## 参考文献

按正文首次引用顺序编号，资料核对于 2026 年 11 月。

[1] Google SRE Book. Chapter 13: Emergency Response [https://sre.google/sre-book/emergency-response/](https://sre.google/sre-book/emergency-response/)

[2] principlesofchaos.org. Principles of Chaos Engineering (2019) [https://principlesofchaos.org/](https://principlesofchaos.org/)

[3] Basiri et al. Chaos Engineering. IEEE Software 2016. arXiv:1702.05843 [https://arxiv.org/pdf/1702.05843](https://arxiv.org/pdf/1702.05843)

[4] Basiri et al. Automating chaos experiments in production. ICSE-SEIP 2019. arXiv:1905.04648 [https://arxiv.org/pdf/1905.04648](https://arxiv.org/pdf/1905.04648)

[5] AWS. Stop conditions for AWS Fault Injection Service. User Guide (2024) [https://docs.aws.amazon.com/fis/latest/userguide/stop-conditions.html](https://docs.aws.amazon.com/fis/latest/userguide/stop-conditions.html)

[6] Google Cloud Blog. Shrinking the time to mitigate production incidents—CRE life lessons [https://cloud.google.com/blog/products/management-tools/shrinking-the-time-to-mitigate-production-incidents](https://cloud.google.com/blog/products/management-tools/shrinking-the-time-to-mitigate-production-incidents)

[7] Google. Site Reliability Engineering, Ch.1 Introduction (2016) [https://sre.google/sre-book/introduction/](https://sre.google/sre-book/introduction/)

[8] Yuan et al. Simple Testing Can Prevent Most Critical Failures. OSDI 2014 [https://www.usenix.org/system/files/conference/osdi14/osdi14-paper-yuan.pdf](https://www.usenix.org/system/files/conference/osdi14/osdi14-paper-yuan.pdf)

[9] AWS. REL12-BP05 Conduct game days regularly. Well-Architected Framework (2024) [https://docs.aws.amazon.com/wellarchitected/latest/reliability-pillar/rel_testing_resiliency_game_days_resiliency.html](https://docs.aws.amazon.com/wellarchitected/latest/reliability-pillar/rel_testing_resiliency_game_days_resiliency.html)

[10] Chaos Mesh. Chaos Mesh Official Documentation. chaos-mesh.org [https://chaos-mesh.org/](https://chaos-mesh.org/)

[11] AWS FIS User Guide. Targets for AWS FIS [https://docs.aws.amazon.com/fis/latest/userguide/targets.html](https://docs.aws.amazon.com/fis/latest/userguide/targets.html)

[12] LitmusChaos. What is Litmus?. docs.litmuschaos.io (2026) [https://docs.litmuschaos.io/docs/introduction/what-is-litmus](https://docs.litmuschaos.io/docs/introduction/what-is-litmus)

[13] AWS FIS User Guide. What is AWS Fault Injection Service? [https://docs.aws.amazon.com/fis/latest/userguide/what-is.html](https://docs.aws.amazon.com/fis/latest/userguide/what-is.html)

[14] Microsoft. What is Azure Chaos Studio?. Azure Documentation (2024) [https://learn.microsoft.com/en-us/azure/chaos-studio/chaos-studio-overview](https://learn.microsoft.com/en-us/azure/chaos-studio/chaos-studio-overview)

[15] Amazon Web Services. AWS Fault Injection Service. aws.amazon.com [https://aws.amazon.com/fis/](https://aws.amazon.com/fis/)

[16] Chaos Mesh. Chaos Mesh Overview. chaos-mesh.org (2026) [https://chaos-mesh.org/docs/](https://chaos-mesh.org/docs/)

[17] LitmusChaos. Litmus GitHub Repository. github.com/litmuschaos/litmus [https://github.com/litmuschaos/litmus](https://github.com/litmuschaos/litmus)

[18] LitmusChaos Docs. Resilience Probes [https://docs.litmuschaos.io/docs/concepts/probes](https://docs.litmuschaos.io/docs/concepts/probes)

[19] Google. Chapter 8 On-Call. Site Reliability Workbook (2018) [https://sre.google/workbook/on-call/](https://sre.google/workbook/on-call/)

[20] Google. Chapter 28: Accelerating SREs to On-Call and Beyond. Site Reliability Engineering (2016) [https://sre.google/sre-book/accelerating-sre-on-call/](https://sre.google/sre-book/accelerating-sre-on-call/)

[21] Kyle Kingsbury. Jepsen Analyses. jepsen.io [https://jepsen.io/analyses](https://jepsen.io/analyses)

[22] Kyle Kingsbury. Jepsen. jepsen.io (2026) [https://jepsen.io/](https://jepsen.io/)

[23] Kyle Kingsbury. Jepsen: etcd 3.4.3. jepsen.io (2020) [https://jepsen.io/analyses/etcd-3.4.3](https://jepsen.io/analyses/etcd-3.4.3)

[24] Alvaro, Rosen, Hellerstein. Lineage-driven Fault Injection. SIGMOD 2015 [https://people.ucsc.edu/~palvaro/molly.pdf](https://people.ucsc.edu/~palvaro/molly.pdf)

---

上一篇：[SRE-15｜韧性｜依赖治理：超时、重试预算、熔断、降级与亚稳态故障](./15-dependency-governance.md) · [目录](./README.md) · 下一篇：[SRE-17｜韧性｜可靠性度量：目标、现状、差距，口径与粒度](./17-reliability-metrics.md)
