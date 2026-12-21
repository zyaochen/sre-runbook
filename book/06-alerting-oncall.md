# SRE-06｜地基｜告警与值班：燃烧率告警、降噪与可持续 on-call

> 告警只在错误预算有危险、且需要一个人马上动手时才叫人。一条告警好不好，看精确率、召回率、检测时间和重置时间四个数；值班可不可持续，看每班事件数、值班占比和告警与事故之比。
>
> 本篇对照 Google SRE Workbook 评估的六种方案，推导多窗口多燃烧率规则并给出可直接使用的 PromQL 与 Alertmanager 配置，同时厘清低流量、超高 SLO、值班人数上限与疲劳风险。文中公开数据核对于 2026 年 11 月。

## 核心结论

- **每一次叫醒值班人都必须可执行**[[1]](https://sre.google/sre-book/monitoring-distributed-systems/)；告警重症状轻原因，只在明确且紧迫的原因才叫人[[1]](https://sre.google/sre-book/monitoring-distributed-systems/)。症状优先决定了告警与看板的分工：告警挂在用户可见的症状上，看板和排障工具挂在内部原因上用来缩小范围。叫人是稀缺资源，一条不可执行的告警会直接耗损它。
- **评判告警好坏看四个数：精确率、召回率、检测时间、重置时间**[[2]](https://sre.google/workbook/alerting-on-slos/)。精确率低让人麻木，召回率低会漏报故障，检测时间长导致预算提前烧完，重置时间长会让残留响声淹没下一次真事故。窗口与阈值让四者互相拉扯，方案选型本质是在这四个维度上做权衡。
- **前三种传统方案都不可行，第六种多窗口多燃烧率最推荐**[[2]](https://sre.google/workbook/alerting-on-slos/)。推荐起点是 1 小时消耗 2% 预算、6 小时消耗 5% 预算作分页告警，3 天消耗 10% 作工单告警；短窗口取长窗口的 1/12，故障恢复后约 5 分钟停响[[2]](https://sre.google/workbook/alerting-on-slos/)。
- **低流量与超高 SLO 不能照搬标准规则**：低流量服务一次失败就可能花掉 13.9% 的月度预算，须加合成流量、合并服务或调 SLO[[2]](https://sre.google/workbook/alerting-on-slos/)；99.999% 等超高 SLO 的月预算 26 秒即耗尽，可靠性必须做在架构里而非告警里[[2]](https://sre.google/workbook/alerting-on-slos/)。
- **值班有硬上限**：单站点至少 8 人、双站点每站至少 6 人，每 12 小时班次最多 2 次事件[[3]](https://sre.google/sre-book/being-on-call/)；运维工作不超 50%，其中值班不超 25%。17 至 19 小时不睡眠后，部分测试表现相当于或差于血液酒精浓度 0.05%[[4]](https://www.ncbi.nlm.nih.gov/pmc/articles/PMC1739867/)，超限须靠补人力或降噪解决，不能靠加班硬扛。

本篇承接 SRE-02 的燃烧率算术与 SRE-05 的信号产生，覆盖从规则检测到通知送达、再到可持续轮值的完整路径。

![从 SLO 到叫醒一个人，中间有五道工序](assets/06-alerting-oncall/fig-01.svg)

## 第 1 章 · 只为两件事叫人：预算有危险，而且要人马上做事

告警系统存在的唯一理由是把关键信息送到能立刻采取行动的人手上。任何到达值班人手上的信息都要通过两个闸门：一是这个问题对预算真的有威胁吗，二是需不需要人在几分钟内动手。两个都通不过的，不该成为告警，或者要发给另一个人。

### 1.1 只在错误预算有危险时叫人

告警系统做的决定是“现在该叫人吗”。这个决定的根据是错误预算有没有在以危险的速度烧掉，而不是某一项内部指标有没有越过某个阈值。白盒监控（监控系统内部状态）和黑盒监控（监控用户体验）的分工在这里很重要。

从用户角度看，单台机器故障往往都看不见。在大规模系统里，单机故障造成的告警大到无法行动[[5]](https://sre.google/sre-book/practical-alerting/)。一个故障域内的一台机器故障，在数千台机器组成的集群中影响极小；但如果对每一个失败的副本都告警，值班人会收到成百上千的重复告警，完全无法从中找到问题的真相。纯白盒监控无法提供系统的完整视图；仅依赖白盒监控意味着看不到用户体验[[5]](https://sre.google/sre-book/practical-alerting/)。

告警的第一个问题是“用户受到影响了吗”，而不是“某个组件坏了吗”。一条告警如果对用户体验的影响察觉不出来，要放进看板而不是叫人。告警只在两种情况下叫人：一是问题的爆炸半径足够大，足以显著影响用户；二是即使影响暂时不显著，继续放任也会很快累积到显著的程度。

换成错误预算的语言，第一种情况是单次事件就会立刻消耗显著的预算（如 1% 以上）；第二种情况是单次事件虽然消耗不多，但如果频繁发生，很快会累积成危险。两种情况都要叫人，因为都需要立刻采取行动。如果事件发生 100 次才能累积到危险程度，就不叫人，当作背景噪声让工程师在规划工作中定期关注。

### 1.2 三种出口：叫人、工单、记录

告警、工单和日志是三种不同的出口，对应三种不同的问题类型。叫人（page）是给立刻需要人来止损的问题[[6]](https://response.pagerduty.com/oncall/alerting_principles/)；工单（ticket）是问题不紧迫，可以等到上班时间或下一个规划周期处理；记录（log）是用来排障或审计，不需要立刻处理。

判据很简单：这个问题需不需要人在几分钟内动手？需要就是 page，能等就是工单。一条 page 告警写成“缓存命中率低于某值”，答不上“如果 30 分钟没人理，用户会怎样”，就要降级成工单或看板。缓存命中率低通常不会在 30 分钟内对用户造成严重影响，可以等到工作时间由对应团队排查，放进工单系统按周期规划修复。

### 1.3 Prometheus 的责任边界

Prometheus 的告警规则擅长判断“现在什么坏了”，但不是完整的通知解决方案[[7]](https://prometheus.io/docs/prometheus/latest/configuration/alerting_rules/)。规则层做的是检测问题，通知层要做的是去重、分组、速率限制、静默和告警依赖，这些工作交给 Alertmanager。规则层和通知层分开的好处是每一层都能独立优化：规则层优化检测精度和速度，通知层优化频率和可靠性。

在实际部署中，一条告警规则在 Prometheus 里被评估，条件满足时产生原始告警事件并送到 Alertmanager，后者负责分组、去重、路由和通知。同一个问题在不同时间戳或不同标签下可能产生多条原始事件，Alertmanager 按分组规则把它们合并成一条值班人能看懂的通知。

本篇按这两层展开：第 2 至 5 章讲规则层如何设计规则让“越严重叫得越快”；第 6 章讲通知层如何配置来进一步降噪。

### 1.4 写一条告警前的三问

告警是需要人去做动作的信号[[6]](https://response.pagerduty.com/oncall/alerting_principles/)。写下规则前先回答三个问题：第一个是“这条告警对应哪个 SLO 的哪种症状”，没有对应 SLO 就没有对应 SLI，告警数据从何而来；第二个是“叫来的人第一步做什么”，答不上来说明告警信号还不够清晰；第三个是“如果 30 分钟没人理，用户会怎样”，能描述具体后果的问题值得叫人，描述不出来的问题应该降级。这三个问题的答案就是告警的注解，也是后面配 Playbook 的基础。

例如，一条“流量下降 50%”的告警，对应的 SLO 往往没有明确定义。流量下降可能是发生了大规模故障，也可能只是这个时段的流量本来就低。叫来的人第一步要查错误率、延迟还是上游状态，方向发散；如果只是低谷，对用户也没有实际影响。这样的规则不要分页，应放进工单系统或直接留在看板。

相反，“6 小时内消耗月度错误预算的 5%”就清晰得多：对应的 SLO 和错误率 SLI 明确，第一步直查错误占比最高的组件与错误类型，后果也清楚（按此速度 120 小时即 5 天后月度预算就会用完）。由此推论，一条好告警须同时满足四项：症状清晰（黑盒指标）、信号有效（SLI 而非随便一个白盒指标）、后果明确（30 分钟内对用户的影响能说清）以及可执行（值班人知道第一步做什么）。

以“请求延迟 p99 > 500ms”为例，注解可写为：
- 对应 SLO：用户端接口响应时间的 p99 ≤ 300ms
- 第一步做什么：检查依赖服务的可用性、CPU 和内存及近期变更；若排除单机问题就升级给 DBA
- 30 分钟后果：用户会感知明显卡顿，新用户转化率预期下降 5%

相比之下，“内存使用率 > 80%”这类趋势指标若写不出 30 分钟内的用户后果，就应改为工单，由工程师在规划工作中主动查看，而不是等到越线才半夜叫人。任何在半夜把人叫醒的告警都必须是人能立即处理的[[6]](https://response.pagerduty.com/oncall/alerting_principles/)；反面例子如“证书一周后过期”，这类需要人处理但不必马上动手的问题，应归入低优先级的工单告警[[6]](https://response.pagerduty.com/oncall/alerting_principles/)。

叫人的两道门槛（预算有危险、需要人马上动手）确定后，就可以用四个数来评判告警本身的好坏。

## 第 2 章 · 评判一条告警的四个数

设计告警最常陷入的陷阱是在“不误报”和“不漏报”之间摇摆，或者加快了检测却让恢复后的停响窗口过长。这四个数把互相拉扯的因素分别独立出来，让每一个都能精细控制。理解这四个数的制约关系，是设计可靠告警系统的前提。

### 2.1 四个独立的维度

- **精确率**[[2]](https://sre.google/workbook/alerting-on-slos/)：检测到的事件中属于重大事件的比例。精确率 100% 意味着每条告警都对应重大事件。精确率低会引发值班人对告警麻木，即告警疲劳：若每小时收到 10 条告警只有 1 条真需处理，到第 11 条时人可能已不再细看，形成告警越多越不理、越不理越容易漏掉真故障的恶性循环。
- **召回率**[[2]](https://sre.google/workbook/alerting-on-slos/)：真实重大事件中被告警捕捉到的比例。召回率低意味着漏报，问题已在伤害用户却无人知晓，只能等用户投诉才被动动员，损失难以挽回。
- **检测时间**[[2]](https://sre.google/workbook/alerting-on-slos/)：从问题发生到叫人经过的时间。检测越快，止损窗口越大、故障持续越短，但代价是容易因短期抖动误告：依赖 10 秒内自愈时太灵敏会白叫人，设得过保守又会等上 10 分钟才行动。
- **重置时间**[[2]](https://sre.google/workbook/alerting-on-slos/)：故障解决后告警仍然持续发送的时长。重置时间长会造成困惑，更严重的是淹没下一次真实故障：若 15:10 修好的故障一直响到 16:10，15:30 突发的新故障极易被当作残余告警直接关掉。

### 2.2 四个数互相拉扯的机制

窗口和阈值是调控这四个数的两个主要杠杆。窗口越长，偶然波动越容易被平滑，精确率越高，但故障发生到触发的时间越久，检测时间和重置时间也同步拉长；阈值越低，越容易捕捉到小问题，召回率越高，但同时引入更多噪声，精确率随之下降。

以 SLO 99.9% 为例，月度错误预算是 43.2 分钟，对应日均 1.44 分钟或每小时 3.6 秒。如果用 10 分钟窗口、错误率超过 0.1% 时告警，那么全量故障（100% 错误率）只需 0.6 秒就会触发[[2]](https://sre.google/workbook/alerting-on-slos/)。算法是：10 分钟（600 秒）内许可 0.1% 错误率，等价于 0.6 秒全量不可用；错误率从 0 跳到 100% 时，600 秒 × 0.1% ÷ 100% = 0.6 秒。检测极快，精确率却很差：10 分钟 0.1% 只花掉月预算的约 0.02%[[2]](https://sre.google/workbook/alerting-on-slos/)，因为 10 分钟按 0.1% 消耗 10 × 0.1% 个全量分钟，月预算为 43,200 × 0.1% 个，两者相除得 10 ÷ 43,200 ≈ 0.000231（万分之二）。

极端情况下每天会收到 24 × 60 ÷ 10 = 144 次告警[[2]](https://sre.google/workbook/alerting-on-slos/)。哪怕每天 144 次全都不理，系统仍然能达成 99.9% SLO：每天 144 次 10 分钟 0.1% 合计消耗月预算的 1/30（约 3.33%），连续 30 天才刚好用满月预算。这样的告警没有实际价值，值班人会学会忽视它，甚至在邮箱或通知端建黑名单直接过滤，宁愿冒漏报风险也要换取安宁。这就是监控文献里反复讨论的告警疲劳（alert fatigue），也是许多可靠性事故的诱因。

### 2.3 超高 SLO 下预算迅速耗尽

SLO 越高，留给告警反应的时间越短。对于 99.999% 的服务，100% 全量故障会在 26 秒内耗尽月度预算[[2]](https://sre.google/workbook/alerting-on-slos/)，小于多数监控系统的指标采集周期（Prometheus 通常每 15 秒采集一次）。即使不发生全量故障，高 SLO 下微小故障累积起来也会很快吃光预算[[2]](https://sre.google/workbook/alerting-on-slos/)。

核算一下：30 天 × 24 小时 × 3,600 秒 = 2,592,000 秒，错误预算为 (1 − 0.99999) × 2,592,000 = 25.92 秒。若监控系统花 15 秒采集、15 秒计算告警、15 秒送达通知，到值班人手上已是第 45 秒，预算早就用完了。SLO 越高，越不能依赖人工响应：99.9% 的 43.2 分钟预算尚允许部分故障走人工值班；99.999% 的 26 秒预算只能把可靠性做在架构里（多冗余、自动故障转移、自动扩容与自动修复），告警的作用退居确认自动化是否成功执行。

实践中四个数很难同时拉满：短窗口容易捕捉短期波动，长窗口才能平滑噪声。且四个数并非同等重要，分页告警通常检测时间优先于精确率（漏报真实故障代价更大），工单告警则更看重精确率。明确系统与组织在这四个数上的优先级，是告警设计的前提。

![告警好不好，看四个数](assets/06-alerting-oncall/fig-02.svg)

接下来比较六种告警方案，看它们在这四个数上各自让出了什么。

## 第 3 章 · 前三种方案为什么不行

Workbook 比较了六种告警方案，前三种不可行，后三种逐步改进[[2]](https://sre.google/workbook/alerting-on-slos/)。

### 3.1 方案 1：固定阈值告警

方案 1 的规则是“错误率超过 SLO 阈值就告警”。对 99.9% SLO，阈值为 0.1%，按 10 分钟窗口计算[[2]](https://sre.google/workbook/alerting-on-slos/)。规则看似直观，全量故障 0.6 秒就能触发[[2]](https://sre.google/workbook/alerting-on-slos/)，但精确率极差：单次仅消耗 0.02% 月预算，每天可能触发 144 条告警[[2]](https://sre.google/workbook/alerting-on-slos/)，迅速造成告警麻木。

### 3.2 方案 2：极端窗口与长重置时间

改用 36 小时窗口、消耗 5% 预算作为阈值，精确率大幅提高，全量故障检测时间为 2 分 10 秒[[2]](https://sre.google/workbook/alerting-on-slos/)。主要问题在于重置时间长达 36 小时，故障恢复后警报仍持续一天半，新故障容易被淹没。

### 3.3 方案 3：用持续时间拖长检测

方案 3 给短窗口加上 `for: 1h`，要求条件连续满足 1 小时才触发，用来过滤短期波动。但 `for: 1h` 固定不变，100% 全量故障也要硬等 1 小时[[2]](https://sre.google/workbook/alerting-on-slos/)，违背严重度越高响应越快的原则。

Prometheus 中 `for` 与 `pending` 的语义如下：规则首次满足触发条件时进入 `pending` 状态，需连续满足到 `for` 时长才转为 `firing` 并发送通知[[7]](https://prometheus.io/docs/prometheus/latest/configuration/alerting_rules/)。`pending` 期间不会向外发任何通知，值班人无从得知故障已发生；防抖的代价是检测时间无法按严重度动态缩放。

### 3.4 本章的推论

前三种方案的共同问题是每一种要么忽视严重程度，要么在某个维度上走极端。方案 1 在短窗口里直接比较错误率，完全不考虑这个错误率会花掉多少预算，结果每个时间段都可能产生大量低质量告警。方案 2 把窗口拉得极长以换取高精确率，代价是检测时间偏长、重置时间更长，真实故障容易被残留告警掩盖。方案 3 用固定的持续时间试图过滤短期波动，却放弃了按严重程度调整检测速度的能力，导致严重故障也要等很久才叫人。

解决这些问题的根本办法是用燃烧率表达阈值。燃烧率本身带着预算概念，不仅表达“现在错误率是多少”，还表达“按这个错误率多久会用完月度预算”。用燃烧率而非绝对错误率作为阈值，能让检测速度随故障严重程度自动调整，从而同时均衡精确率、召回率、检测时间与重置时间。任何单一维度的极端追求都会恶化其余维度；第 4 章的多窗口多燃烧率要同时照顾全部四个数。

![六种告警方案：前三种不可行，第六种最推荐](assets/06-alerting-oncall/fig-03.svg)

## 第 4 章 · 多窗口多燃烧率：越严重叫得越快，恢复后很快停

### 4.1 按燃烧率告警：每个小时可以花掉多少预算

前三种方案的局限在于阈值和时间窗口被写死。燃烧率（burn rate）把阈值表达为相对错误预算的消耗速度，而非绝对错误率。SRE-02 第 9 章已定义燃烧率 = 实际错误率 / (1 − SLO)；给定消耗速度（如“1 小时内消耗预算的 5%”），就能推出对应的燃烧率和错误率阈值。

以 99.9% SLO、30 天窗口为例，月预算共 43.2 分钟不可用[[2]](https://sre.google/workbook/alerting-on-slos/)：
```
30 天 = 30 × 24 × 60 = 43,200 分钟
错误率上限 = 1 - 99.9% = 0.1%
月预算 = 43,200 × 0.1% = 43.2 分钟
```

1 小时内消耗 5% 预算需要燃烧率 36[[2]](https://sre.google/workbook/alerting-on-slos/)：
```
5% 预算 = 43.2 分钟 × 5% = 2.16 分钟
1 小时 = 60 分钟
燃烧率 = (2.16 分钟 / 60 分钟) / 0.1% = 36
```

对应错误率阈值为 36 × 0.1% = 3.6%，规则写成“PromQL 表达式 > 3.6%”即可在消耗速度达到每小时 5% 预算时触发。

### 4.2 推荐的起点：三条规则，按后果分层

实践中不应只配单一燃烧率，Google SRE Workbook 建议分三档[[2]](https://sre.google/workbook/alerting-on-slos/)：

| 窗口 | 预算消耗 | 燃烧率 | 错误率 | 动作 |
|---|---|---|---|---|
| 1 小时 | 2% | 14.4 | 1.44% | 立即分页 |
| 6 小时 | 5% | 6 | 0.6% | 立即分页 |
| 3 天 | 10% | 1 | 0.1% | 创建工单 |

这三条规则构成梯度报警。全量故障（100% 错误率）时，1 小时规则约 52 秒先触发分页，若未配告警抑制，6 小时规则约 2 分 10 秒、3 天规则约 4 分 19 秒也会相继触发；在 0.1% 低错误率缓慢消耗时，前两条保持静默，3 天规则在消耗 10% 预算后自动建工单跟进。三档的分界由错误预算与工作节奏共同决定：1 小时 2%（燃烧率 720 × 2% / 1 = 14.4）意味着继续烧下去 50 小时耗尽预算；6 小时 5%（燃烧率 6，120 小时耗尽）留出一个工作日内的处置空间；3 天 10%（燃烧率 1，30 天耗尽）走常规工单流。分页与工单分别满足紧急止损与计划消化两类需求；若多档同时触发，说明问题严重度已超出单次分页处理能力，需及时升级。

### 4.3 检测时间随错误率变化

在 1 小时窗口、14.4 燃烧率（阈值 1.44% 错误率）下，触发时间随实际错误率动态变化：

$`触发时间 = \frac{窗口长度 \times 阈值错误率}{实际错误率}`$

按 3,600 秒 × 1.44% ÷ 实际错误率计算，示意结果如下[[2]](https://sre.google/workbook/alerting-on-slos/)：

| 实际错误率 | 触发时间 |
|---|---|
| 100%（全量故障） | 52 秒 |
| 10% | 8.6 分钟 |
| 2% | 43.2 分钟 |
| 1.44%（阈值） | 60 分钟 |

故障越严重，告警来得越快：全量故障约 52 秒就叫人，10% 错误率约 518 秒（8.6 分钟），2% 错误率约 2,592 秒（43.2 分钟），错误率刚好 1.44% 时需满 3,600 秒。相比固定 `for: 1h` 无论大小故障一律等 60 分钟，动态检测时间既保证大事故第一时间止损，又避免小波动在半夜吵醒值班人。

![错误率越高，燃烧率告警叫得越快](assets/06-alerting-oncall/fig-04.svg)

### 4.4 加短窗口：让恢复后的响声更快停止

方案 5（三条长窗口规则）残留的问题是重置时间过长[[2]](https://sre.google/workbook/alerting-on-slos/)。以一次 10 分钟的全量故障为例（示意算例），单用 1 小时窗口、1.44% 阈值时，故障结束后还要再响约 59.1 分钟才能等坏样本完全移出窗口，期间若再发生真实故障很容易被淹没。

解决办法是给每条长窗口条件用 `and` 叠加一条短窗口条件，短窗口时长取长窗口的 1/12 且使用相同的燃烧率阈值[[2]](https://sre.google/workbook/alerting-on-slos/)：1 小时配 5 分钟，6 小时配 30 分钟，3 天配 6 小时。这样：

- 长窗口（1 小时）确认已消耗足够比例的预算，过滤短暂抖动；
- 短窗口（5 分钟）确认预算当下仍在消耗，并在故障结束后迅速停响。

同一 10 分钟全量故障示意场景叠加 5 分钟短窗口后，恢复约 4.9 分钟即停响（5 − 5 × 1.44% ≈ 4.93 分钟）。短窗口在故障结束后 5 分钟内清空，值班工程师可以清晰分辨“旧问题已修”和“新问题又来了”。

![加一个 5 分钟短窗口，恢复后约 5 分钟就停](assets/06-alerting-oncall/fig-05.svg)

Workbook 和一线实践都认可多窗口多燃烧率是保护应用 SLO 最稳妥的方法[[2]](https://sre.google/workbook/alerting-on-slos/)，同时提供“预算已显著消耗”（长窗口）和“当下仍在恶化”（短窗口）两条线索，有助于区分系统性退化与突发毛刺。

### 4.5 PromQL 录制规则与告警规则

Prometheus 用录制规则预先算好各窗口错误率，告警规则直接读录制结果并判阈值，既避免重复写复杂 PromQL，又减轻评估负载（录制规则每 10 秒更新，告警规则每 30 秒检查）。前提是先按 `job` 聚合掉 `status` 等明细标签，再求错误请求速率与总请求速率之比：
```
错误率 = sum by (job) (rate(requests_total{status=~"5.."}[时间窗口])) / sum by (job) (rate(requests_total[时间窗口]))
```

这里 `requests_total` 是递增计数器，`rate()` 计算每秒速率。典型配置如下：

```yaml
groups:
  - name: slo_recording_rules
    interval: 10s
    rules:
      - record: job:slo_errors_per_request:ratio_rate5m
        expr: sum by (job) (rate(requests_total{status=~"5.."}[5m])) / sum by (job) (rate(requests_total[5m]))
      - record: job:slo_errors_per_request:ratio_rate1h
        expr: sum by (job) (rate(requests_total{status=~"5.."}[1h])) / sum by (job) (rate(requests_total[1h]))
      - record: job:slo_errors_per_request:ratio_rate30m
        expr: sum by (job) (rate(requests_total{status=~"5.."}[30m])) / sum by (job) (rate(requests_total[30m]))
      - record: job:slo_errors_per_request:ratio_rate6h
        expr: sum by (job) (rate(requests_total{status=~"5.."}[6h])) / sum by (job) (rate(requests_total[6h]))
      - record: job:slo_errors_per_request:ratio_rate3d
        expr: sum by (job) (rate(requests_total{status=~"5.."}[3d])) / sum by (job) (rate(requests_total[3d]))

  - name: slo_alerting_rules
    interval: 30s
    rules:
      - alert: SLOBurnRate1h
        expr: job:slo_errors_per_request:ratio_rate1h > 0.0144 and job:slo_errors_per_request:ratio_rate5m > 0.0144
        labels:
          severity: page
        annotations:
          summary: "{{ $labels.job }} SLO 1h burn rate alert"

      - alert: SLOBurnRate6h
        expr: job:slo_errors_per_request:ratio_rate6h > 0.006 and job:slo_errors_per_request:ratio_rate30m > 0.006
        labels:
          severity: page
        annotations:
          summary: "{{ $labels.job }} SLO 6h burn rate alert"

      - alert: SLOBurnRate3d
        expr: job:slo_errors_per_request:ratio_rate3d > 0.001 and job:slo_errors_per_request:ratio_rate6h > 0.001
        labels:
          severity: ticket
        annotations:
          summary: "{{ $labels.job }} SLO 3d burn rate ticket"
```

要点：录制规则必须用 `sum by (job)` 聚合掉 `status` 等标签再相除，否则同标签序列相除恒为 1；同一档告警的长短窗口用 `and` 连接（不同档位之间才用 `or`），且不加 `for` 子句以免拖长检测时间；阈值为绝对错误率（0.0144 = 1.44%）。Sloth[[8]](https://raw.githubusercontent.com/slok/sloth/main/README.md) 和 Pyrra[[9]](https://raw.githubusercontent.com/pyrra-dev/pyrra/main/README.md) 可从 SLO 自动生成这些规则，但阈值背后的算术仍须自己掌握。

---

## 第 5 章 · 低流量和超高 SLO：样本太少时燃烧率会失真

### 5.1 一次失败花掉 13.9% 的月预算

低流量服务是告警规则的陷阱。每小时仅 10 个请求、SLO 99.9% 的服务，单个请求失败就造成该小时 10% 的错误率[[2]](https://sre.google/workbook/alerting-on-slos/)。

30 天内该服务预期收到 10 × 24 × 30 = 7,200 个请求，允许 7,200 × 0.1% = 7.2 次失败，单次失败即占 1 / 7.2 ≈ 13.9% 的月预算[[2]](https://sre.google/workbook/alerting-on-slos/)。

Workbook 原文在同一段里先说每小时错误率 10%，紧接着又写成“1,000 倍燃烧率、消耗 13.9% 预算”[[2]](https://sre.google/workbook/alerting-on-slos/)。按 1 小时窗口复算，10% 错误率对 99.9% SLO 对应的燃烧率应为 10% ÷ 0.1% = 100 倍而非 1,000 倍（原文此处有数量级笔误）；只有在更短窗口（如 5 分钟）内该次失败恰好是唯一请求、窗口错误率达到 100% 时，瞬时燃烧率才是 1,000 倍。

示意表（每小时 10 / 100 / 1000 个请求时，一次失败的影响）：

| 流量 | 小时错误率 | 对 99.9% 的燃烧率（1h窗口） | 月预算占比 |
|---|---|---|---|
| 10 req/h | 10% | 100 | 13.9% |
| 100 req/h | 1% | 10 | 1.4% |
| 1000 req/h | 0.1% | 1 | 0.14% |

### 5.2 四个办法

Workbook 给出的处理方案[[2]](https://sre.google/workbook/alerting-on-slos/)：

- **合成流量**：在生产环境或测试环境定期发送合成请求，补充样本量，让单次失败的相对影响下降。例如一个定期批处理任务或每小时仅收 10 个真实请求的支付网关，补充 90 个合成请求后每小时总流量变为 100，单次失败的影响从 10% 降到 1%，燃烧率从 100 倍降到 10 倍，更易管理。缺点是合成流量成功而真实用户请求失败时可能掩盖故障[[2]](https://sre.google/workbook/alerting-on-slos/)，设计时必须确保合成请求走过相同的代码路径与依赖链。
- **合并服务**：多个低流量服务共同构成同一业务功能时，把请求合并到高层组统计错误率，波动更小、误报更少[[2]](https://sre.google/workbook/alerting-on-slos/)。例如支付系统由“卡券服务”“用户中心”“账户服务”三个低流量组件组成，可合并为“支付系统总错误率”统一告警，而不必逐个组件单独分页。
- **改动产品与客户端机制**：降低单次请求失败对用户的影响，或让更多请求失败才构成一次故障[[2]](https://sre.google/workbook/alerting-on-slos/)，例如客户端采用带随机抖动的指数退避重试，或在客户端/服务端加回退缓存稍后执行[[2]](https://sre.google/workbook/alerting-on-slos/)。这样既降低短暂错误对用户的伤害，也让错误预算容纳更多事件，给告警留出充裕反应时间。
- **调整 SLO 或窗口**：降低 SLO 目标或拉长时间窗口，压低单次错误的相对占比。如果用户能接受 99.5% 而非 99.9%，工程师就不必为每次失败马上分页[[2]](https://sre.google/workbook/alerting-on-slos/)。例如每天只跑几次的内部定时维护任务，99% 的 SLO 比 99.9% 更符合成本效益。

这四个办法并不互斥，实践中常组合使用（如低流量支付组件既补合成流量又适当放宽规则），关键是明确记下采用的方案、负责人和复审时间。

### 5.3 超高 SLO 的困境

SLO 越高，可用的预算窗口越窄。99.999% 的服务在全量故障时 26 秒内就耗尽月预算[[2]](https://sre.google/workbook/alerting-on-slos/)，而多数监控系统的采集周期至少 10 秒，叠加检测、网络与通知延迟往往超过 26 秒。这意味着传统的“等故障发生后告警再人工处置”已经不可行[[2]](https://sre.google/workbook/alerting-on-slos/)，必须靠多重冗余和自动切换把可靠性做在架构里；告警的作用只在于确认自动化按预期执行，不要试图用告警去补救架构缺口。

![每小时 10 个请求时，一次失败就花掉 13.9% 的月预算](assets/06-alerting-oncall/fig-06.svg)

### 5.4 低流量示意表

| 场景 | 现状 | 办法 | 示例 |
|---|---|---|---|
| 10 req/h，一次失败 | 花 13.9% 月预算 | 合成流量或合并到更大的组；或降 SLO | 内部定时任务，改用 99% SLO；或每小时补 90 个合成请求 |
| 100 req/h，一次失败 | 花 1.4% 月预算 | 保守监控；合并服务 | 把三个相关的低流量 API 合并到一个高层组来告警 |
| 1000 req/h 以上 | 失败的相对影响 < 0.2% | 可以用标准的燃烧率规则 | 生产的核心服务，用标准的三层燃烧率告警 |

燃烧率的算术建立在样本够多的前提上。流量太低时一次失败就烧掉一大块预算，SLO 太高时预算小到人来不及响应；这两种情况都要先补合成流量、合并服务、加固架构或调整 SLO，再谈告警规则。

---

## 第 6 章 · 通知层：先合并，再发送

### 6.1 Alertmanager 负责去重、分组和路由

Prometheus 的告警规则回答“现在什么坏了”，但不是完整的通知解决方案。从规则触发到人类收到通知之间，去重、分组、路由、抑制与静默全部由 Alertmanager 承担[[10]](https://prometheus.io/docs/alerting/latest/alertmanager/)：

- **去重**：同一条告警从多个 Prometheus 副本重复发来时只通知一次。在三副本 Prometheus 集群里，Alertmanager 会将其识别为同一告警合并输出，不会给值班工程师带来三倍轰炸。
- **分组**：把同一时间、同一服务的多条告警合并为单条通知。比如数据库故障同时触发“连接超时”“慢查询”“内存高”三条规则，分组会合成一条 `database: 3 alerts`，让值班人一眼看到全貌。分组粒度由 `group_by` 决定，常见是按 `alertname` 与 `service` 分组。
- **路由**：按告警标签分发到不同接收端，如 `severity: page` 立即送 PagerDuty 叫醒值班工程师，`severity: ticket` 进工单系统走标准排期，其余发 Slack 或邮件。
- **抑制**：当某条严重告警已触发时，暂时压住从属告警的通知。比如“整个数据中心下线”已触发，就不再通知“单台服务器离线”。配置上用 `source_matchers`（旧版 `source_match` 已弃用）定义根源告警，用 `target_matchers`（旧版 `target_match`）定义被压制的从属告警。
- **静默**：维护窗口期间手工对指定时间范围设置临时静默，到期自动解除，不会像改规则代码那样留下持久副作用。

### 6.2 三个时间参数的默认值和影响

Alertmanager 配置里有三个关键的时间参数[[11]](https://prometheus.io/docs/alerting/latest/configuration/)：

- **`group_wait`**（默认 30 秒[[11]](https://prometheus.io/docs/alerting/latest/configuration/)）：发出首个通知前的聚合等待时间，用于在短时间内收集同组多条告警合并发送。若设得太短，首条通知可能不完整，且抑制规则可能来不及生效导致从属告警意外发出[[11]](https://prometheus.io/docs/alerting/latest/configuration/)；若告警在 `group_wait` 内自行恢复，则完全不发通知[[11]](https://prometheus.io/docs/alerting/latest/configuration/)。
- **`group_interval`**（默认 5 分钟[[11]](https://prometheus.io/docs/alerting/latest/configuration/)）：首个通知发出后，检查同一分组内是否有新增触发或已恢复告警并发送后续通知的间隔[[11]](https://prometheus.io/docs/alerting/latest/configuration/)。若分组内没有任何变化、只是持续触发，Alertmanager 不会每 5 分钟重发，而是等到 `repeat_interval` 到期再重复提醒[[11]](https://prometheus.io/docs/alerting/latest/configuration/)。
- **`repeat_interval`**（默认 4 小时[[11]](https://prometheus.io/docs/alerting/latest/configuration/)）：对持续存在的告警多久重复提醒一次，应设为 `group_interval` 的整数倍，否则会被向上取整[[11]](https://prometheus.io/docs/alerting/latest/configuration/)。

### 6.3 规则层的防抖：for、pending、keep_firing_for

Prometheus 告警规则的 `for` 子句在首次满足条件与正式触发之间留出等待期，例如 `for: 10m` 会等满 10 分钟才触发[[7]](https://prometheus.io/docs/prometheus/latest/configuration/alerting_rules/)。等待期间告警处于 `pending` 状态，不向外发通知，借此过滤短毛刺[[7]](https://prometheus.io/docs/prometheus/latest/configuration/alerting_rules/)。

`keep_firing_for` 则让告警在条件不再满足后继续保持触发指定时长，防止指标在阈值上下反复抖动时频繁切换状态；未配 `keep_firing_for` 时，条件首次不满足的评估周期即解除告警[[7]](https://prometheus.io/docs/prometheus/latest/configuration/alerting_rules/)。

### 6.4 Alertmanager 配置示例

```yaml
route:
  receiver: default
  group_by: [alertname, service]
  group_wait: 30s
  group_interval: 5m
  repeat_interval: 4h
  routes:
    - matchers:
        - severity = "page"
      receiver: on_call_pagerduty
      continue: false
    - matchers:
        - severity = "ticket"
      receiver: ticket_system
      continue: false

inhibit_rules:
  - source_matchers:
      - severity = "critical"
    target_matchers:
      - severity = "warning"
    equal: [region]
  - source_matchers:
      - alertname = "RegionDown"
    target_matchers:
      - severity = "warning"
    equal: [region]

receivers:
  - name: default
    slack_configs:
      - channel: "#alerts"
  - name: on_call_pagerduty
    pagerduty_configs:
      - service_key: "YOUR_PAGERDUTY_KEY"
        description: "{{ .GroupLabels.alertname }}"
  - name: ticket_system
    webhook_configs:
      - url: https://tickets.example.com/api/webhook
```

这个示例里，`route` 按 `alertname` 和 `service` 分组，`group_wait` 30 秒让同组告警合并。两条 `inhibit_rules` 分别表示：同区域出现 `critical` 告警时压住同区域 `warning`；整个区域下线（`RegionDown`）时压住同区域其余 `warning`。`receivers` 定义三个接收端：默认发 Slack，分页告警发 PagerDuty，工单告警发工单系统。这样在大故障发生时，根源告警立即分页、从属告警自动收敛，值班工程师拿到的信噪比高得多，不会面对十几条并排刷屏的通知不知先动哪一个。

实际配置还需关注三点调优细节：
- `group_wait` 与 `group_interval` 平衡：过短导致通知残缺与抑制失效，过长拖慢通知。30 秒配 5 分钟是稳妥起点，极紧急服务可将 `group_wait` 压到 10 秒。
- `repeat_interval` 设为 `group_interval` 的整数倍（如 5 分钟对应 20 分钟、1 小时或 4 小时），避免持久告警刷屏。
- 定期复核 `inhibit_rules`：新增服务、区域或修改告警名后及时补齐匹配条件，避免新区域的从属告警漏压。

![Alertmanager 先合并再发送](assets/06-alerting-oncall/fig-07.svg)

### 6.5 降噪目标：一次事故一条告警

告警系统的降噪目标应是“一次事故产生约一条告警”[[3]](https://sre.google/sre-book/being-on-call/)。如果一个事故触发了 5 条不同的告警，说明分组或抑制配置不到位；告警数与事故数之比是衡量通知层健康度的核心指标，每月应复核一次，比例高于 3 就应排查重复规则、缺失的抑制条件或过细的分组粒度。

叫人事件在时间分布上应尽量平稳，中位数最好是 0[[3]](https://sre.google/sre-book/being-on-call/)，有些时段安静、有些时段有事件，平均每人每班不超过 2 次。如果某一周突然跳到 5 次事件，就应作为信号带入下周回顾，排查是客户端异常、规则误触还是底层脆弱；反过来，若长期维持 0 次也要核查是系统确实稳定，还是告警阈值设得过松。

通知层严格按配置执行去重、分组、抑制、静默和路由；写漏哪一条，一次机房故障就会变成一串同时响起的通知。告警发出之后，接住它的是值班的人，而人力本身同样有硬上限。

## 第 7 章 · 值班是有上限的：人数、占比和每班事件数

值班意味着在轮值期间随时可以被联系到，去调查和修复自己负责系统出现的问题[[12]](https://response.pagerduty.com/oncall/being_oncall/)。

### 7.1 运维工作不超过 50%，其中值班只占 25%

值班工程师的时间是有限的。Google SRE 的实践标准是：至少 50% 的 SRE 时间应该用于工程项目，使团队能通过自动化和架构改进扩大影响力[[3]](https://sre.google/sre-book/being-on-call/)。在剩下的 50% 时间里，值班工作不能超过 25%，另外 25% 才是其他类型的运维工作，例如审查代码变更、处理依赖升级、改进工具[[3]](https://sre.google/sre-book/being-on-call/)。

这个比例不是凭直觉定出来的。如果工程师在值班上花太多时间，就没有精力做改进工作；没有改进，系统就越来越脆弱，值班事件越来越多，形成恶性循环。反过来，限制值班占比就是为了强制团队去做根本的设计与自动化改进。

Google SRE 团队的标准政策是把时间在项目工作和响应式运维之间均分；连续几个月偏向运维，服务的可靠性和扩展性都会受影响[[13]](https://sre.google/sre-book/operational-overload/)。在实践中，50% 和 25% 这两个数字也是跨团队的分界线。如果技术负责人发现团队运维工作超过 50%，第一时间应问“这反映了什么系统问题”，而不是“要不要多招人”。常见根源包括架构不清晰导致小问题需多团队介入、监控告警太多导致疲于奔命、新人培养不足导致少数人扛起核心系统，这些都很难靠单纯招人根治。

### 7.2 每班最多 2 次事件，这样一次事故平均需要 6 小时才能处理完

12 小时班次最多 2 次事件的上限来自 Google 的实证数据：完整处理一次事故要经历根因分析、止损补救、事后复盘与修复三阶段，平均总耗时约 6 小时[[3]](https://sre.google/sre-book/being-on-call/)。反算下来，12 小时最多承受 12 ÷ 6 = 2 次事件；一旦超限，工程师无暇深入分析和完成复盘，疲惫还会拉低判断力、抬高次生故障风险。

### 7.3 单点团队至少 8 人，双点团队每点至少 6 人

若任意时刻都有主备两人同时在班（主值班负责处置，备值班作为二线支援[[12]](https://response.pagerduty.com/oncall/being_oncall/)），以每人值班时间不超过 25% 为目标，直接按公式算最少就需要 2 ÷ 0.25 = 8 人（如果只有单人值班，理论下限才是 1 ÷ 0.25 = 4 人）。实践中还要留出余量应对三类现实波动：
- 假期与病假带来的排班缺口；
- 知识分布不均，某些关键模块仍需要特定人员备用保障；
- 新人培养与知识转移所需的时间开销。

Google 的经验是单点团队至少 8 人[[3]](https://sre.google/sre-book/being-on-call/)。按主备两人同时在班、按周轮值计算（示意，每人占比 = 2 ÷ 人数）：

| 人数 | 轮值周期 | 每人占比 |
|---|---|---|
| 6 人 | 周 | 33% |
| 8 人 | 周 | 25% |
| 12 人 | 周 | 17% |

一个主值班 7 天轮转、每天 2 个 12 小时班次、每班最多 2 次事件，一周的事件上限是 2 × 14 = 28 次；超过这个数字，说明人员编制或每班事件限制需要调整。

![轮值人数决定每人值班占比：8 人才压到 25%](assets/06-alerting-oncall/fig-08.svg)

跨时区双站点 follow-the-sun 模式下，每站点至少需要 6 人[[3]](https://sre.google/sre-book/being-on-call/)。6 人足以满足覆盖率和培养新人的需要，同时也避免单人成为瓶颈。单站点 6 人时每人占比约 33% 会超限，8 人才压到 25%；双站点每站 6 人就够，一个合理推断是两地分担了昼夜，每站主要覆盖本地白班。

### 7.4 响应时间不是越快越好，要分场景

面向用户或极端时间敏感的服务，响应目标应定为 5 分钟；不敏感的系统可以是 30 分钟[[3]](https://sre.google/sre-book/being-on-call/)，口径是从告警触发到工程师坐到电脑前开始排障的时间。

一旦用户面向服务触发 1 小时消耗 2% 预算的告警，用户已经在体验故障，等待响应的每一分钟都在消耗预算：

| 响应时间 | 触发到响应期间消耗的预算 | 响应等待期消耗（含触发前 2% 共计） |
|---|---|---|
| 5 分钟 | 2% × (5 / 60) | 0.17%（2.17%） |
| 15 分钟 | 2% × (15 / 60) | 0.50%（2.50%） |
| 30 分钟 | 2% × (30 / 60) | 1.00%（3.00%） |

30 分钟响应时间适用于内部基础设施、可以自动降级的场景以及经 Alertmanager 分组汇总的告警。无论哪一类，响应时间都不是判断值班好坏的唯一指标，事件到达频率是否可持续、工程师能否照着明确 Playbook 快速止损同样重要。5 分钟承诺在假期与出差时常难以保障，因此响应时间、人数、每班事件数要一起写进章程，任何约束突破都须在别处补偿。

### 7.5 推论：人数、事件数和响应时间要一起写进章程

有些团队试图用更激进的目标凸显执行力，长期只会透支精力。人数不足、每班超过 2 次事件、响应时间屡次超标，这三者是值班自身的容量上限：任一指标被突破，都要当作明确差距进入下周期复盘或排期，用减少事件、补自动化或放宽响应时间去补，而不是靠长期加班和熬夜吸收。

---

## 第 8 章 · 疲劳和打断是可靠性风险

### 8.1 夜班对健康有害，跨站点轮值可以完全避开夜班

值班轮值制度最常见有两种：单站点全天候值班（包含夜班），或者双站点跨时区 follow-the-sun 轮值（两个站点各自覆盖当地白天时段）。Google SRE 的实践观察明确指出，夜班对身体健康有不利影响，多站点 follow-the-sun 模式的重要收益之一就是避开夜班[[3]](https://sre.google/sre-book/being-on-call/)，尽量把班次分散到各团队本地白天时段[[14]](https://sre.google/workbook/on-call/)。

这不只是舒适度问题。夜班不仅损害健康，更会直接拉低夜间事故处置时的判断力与响应质量。因此只要团队规模和地理分布允许，建立跨时区的 follow-the-sun 轮值是值班可持续性的关键投入，既保护工程师健康，也间接提升系统可靠性。

### 8.2 睡眠剥夺导致判断力和反应速度下降

Williamson & Feyer（2000）的研究测量了睡眠不足对认知与运动能力的影响：连续 17–19 小时不睡眠后，受试者在部分测试中的表现相当于或低于血液酒精浓度（BAC）0.05%，响应速度在部分测试中最多下降 50%，准确性亦显著下滑[[4]](https://www.ncbi.nlm.nih.gov/pmc/articles/PMC1739867/)。连夜处置事故时，决策质量会明显下滑，这也解释了为什么跨时区白班轮值比硬扛夜班更可靠。

### 8.3 打断会严重损伤工作效率

一次 20 分钟的中断涉及两次上下文切换，实际造成数小时的生产力损失[[15]](https://sre.google/sre-book/dealing-with-interrupts/)。主值班期间工程师应专注于值班与运维事务，不应同时背负项目开发进度[[15]](https://sre.google/sre-book/dealing-with-interrupts/)。要求“值班之余做工程”往往适得其反：白天不断被打断、工程完不成，工程师只能夜里加班补进度。正确做法是班次内专心值班，交班后再回到项目开发。

### 8.4 中断是 toil 的第一大来源

Google SRE 的调查发现，工程师们报告的 toil（重复性、低价值的运维工作）来源排序依次是：中断（非紧急的服务相关消息与邮件）最多，其次是值班响应，第三才是发布与部署[[16]](https://sre.google/sre-book/eliminating-toil/)。

非紧急的中断通常包括：
- 其他团队要求快速回答的咨询（“这个配置改后会不会出问题？”）
- 临时的监控告警查询（“这个指标是什么意思？”）
- 重复性的流程操作（“又要重新发布一遍”）
- 低优先级的审查请求
- 即时通讯提醒（Slack、钉钉、邮件）和日常同步会议

这些中断单独看似乎用不了多少时间，但积累起来会严重破坏工程师的专注力和项目进度。过量的 toil 会导致职业发展停滞、士气低落、团队混乱、工作效率下降与人员流失[[16]](https://sre.google/sre-book/eliminating-toil/)，并陷入常见恶性循环：值班工程师被打断 → 项目工作无法完成 → 自动化脚本没时间写 → 下一周人工操作更多 → 下一周打断更多。

因此当值班队伍在告警之外还收到大量非紧急消息时，要从源头治理：建设自助文档、编写自动化脚本、约定固定咨询窗口。这类投入常在数周内收回成本：比如“数据库巡检失败”首次排查要花 30 分钟，花 2 小时做成自动恢复脚本后，第二个月同类中断就能减少 70%。用成本收益视角定期审视 toil，往往能找到回报最高的自动化切入点。

### 8.5 补偿结构要在激励与工作分配间找到平衡

过度值班会引发倦怠并挤占项目时间。补偿结构须在激励参与与工作分配均衡之间取得平衡，防止少数工程师长期承担过多轮值负担[[3]](https://sre.google/sre-book/being-on-call/)。

### 8.6 推论：疲劳同时拉低检测和处置质量

疲劳会同时拉低检测质量（错过真实的问题信号）和处置质量（应急方案更容易出错），典型表现有三类：

1. **告警审视不足**：疲惫的工程师扫一眼日志就判断“不是大问题”，放过正在积累的故障。
2. **应急方案质量下降**：为了快速止血而缺少充分推演，给下一次故障埋下隐患。
3. **沟通成本上升**：判断力下滑导致对事态严重度误判，延误或错配升级决策。

因此“每班 2 次事件”的上限既保护了人，也直接保护 MTTD（检测时间）和 MTTR（恢复时间），确保每次事件都有时间深入分析并完成复盘，而非疲惫中仓促救火。从组织视角看，如果值班工程师连续 3–4 个月每班都超过 2 次事件，通常说明系统本身存在结构性问题（架构不清晰、监控告警质量差、核心依赖不稳定），而非个人能力问题。此时单纯加人不仅解不了根源，还会带来知识碎片化；正确做法是把超标当作改进触发点，停下来做一次无责复盘（只找促成原因、不指责任何个人或团队[[17]](https://sre.google/sre-book/postmortem-culture/)），系统排查告警质量、架构瓶颈与依赖风险，制定整改计划让指标回到安全范围。

![疲劳的值班工程师，判断力像喝过酒](assets/06-alerting-oncall/fig-09.svg)

疲劳和打断直接拉长检测与恢复时间；要让被叫起来的人更快做出对的动作，靠的是演练、Playbook 与书面交接。

---

## 第 9 章 · 值班要练，交接要写

### 9.1 有文档的 playbook 能把 MTTR 改进 3 倍

Google SRE 发现，提前编制并反复练习的 Playbook 相比即兴应对能将平均恢复时间（MTTR）改进约 3 倍[[18]](https://sre.google/sre-book/introduction/)。靠个人经验与直觉临时救火固然能工作，但配备 Playbook 的工程师表现更稳。以 3 倍计：原本平均 1 小时的事故，有 Playbook 可压到 20 分钟左右，直接减少用户中断时长与错误预算损耗。除此之外，Playbook 还带来三项长期收益：
- **新人入职加速**：不必完全依赖多年经验积累，按 Playbook 即可快速响应。
- **处置一致性**：不同工程师面对同类故障的处理步骤一致，避免碰运气。
- **知识持续沉淀**：每次事故后把新发现回填到同一份文档，逐步补齐边界情况。

Playbook 不需要面面俱到，核心是把常见故障的处理路径写清楚：看到这个现象、先查什么、止损动作是什么、什么时候升级给更高层。下面是一个数据库连接池耗尽的 Playbook 示意（实际使用时按具体系统定制）：

| 步骤 | 时间限制 | 操作 | 检查方式 |
|---|---|---|---|
| 1. 确认现状 | < 2 分钟 | 检查 Prometheus 中 db_connections_active vs db_connections_max 的比值 | 告警中 DB_CONNECTION_POOL_USAGE > 90% |
| 1. 确认现状 | < 2 分钟 | 查看慢查询日志找出耗时操作 | `SELECT COUNT(*) FROM mysql.slow_log WHERE query_time > '00:00:01'` |
| 1. 确认现状 | < 2 分钟 | 列出当前建立的连接 | `mysql> SHOW PROCESSLIST` |
| 2. 止损 | < 10 分钟 | 临时增加连接池大小（从 100 改到 150） | 应用配置中修改并重启节点 |
| 2. 止损 | < 10 分钟 | 确认错误率回到基线 | 查看 Prometheus 错误率指标 |
| 3. 根因分析 | < 30 分钟 | 对比事故前后的慢查询日志，找出新增的高频查询 | 有没有最近代码变更引入 N+1 查询 |
| 3. 根因分析 | < 30 分钟 | 检查是否有上游超时导致重试堆积 | 是否看到重试告警或错误率突增 |
| 升级 | — | 如果重启后仍无法恢复：升级给数据库团队 | 是否需要调整数据库侧的参数 |
| 升级 | — | 如果根因是应用代码问题但无法快速修复：升级给应用主管 | 是否需要紧急代码变更 |

表格结构便于在半夜刚被叫醒时快速扫一眼、不遗漏地逐步执行；写完后要让新人跟着演练至少一遍。Playbook 的另一重价值是知识系统化：团队里常有几位经验丰富的“故障专家”，但如果这些判断只留在个人脑中，一旦休假或离职团队就会陷入被动。写成 Playbook 后，新人能上手，老手也能持续迭代。实践中 Playbook 写得最好的时机往往是刚经历大事故后的第一天，此时记忆清晰、细节完整，拖上一两个月就会模糊。

### 9.2 能力在不用的情况下会快速衰退

事故管理能力缺乏持续练习会快速衰退[[19]](https://sre.google/sre-book/managing-incidents/)，长期不参与真实事故再碰到突发告警时反应明显变慢，具体表现在四方面：
1. **心理准备的消退**：长期没有值班压力，突然接到重大告警时心理应激反应会很强。
2. **系统知识的遗忘**：不常用的排障命令、系统架构细节与依赖关系容易模糊。
3. **决策能力的下降**：即便看到熟悉症状，也需要更长时间才能判断并动手。
4. **团队协作的陌生**：与其他值班同事、运维组的应急协同需要重新建立默契。

SRE 团队应保证每人每季度至少值班 1–2 次[[3]](https://sre.google/sre-book/being-on-call/)，保持对生产系统的熟悉度。如果真实事故不够多，就要定期组织模拟演练。Google SRE 采用“Wheel of Misfortune”或“Walk the Plank”这类带幽默感的演练名称，可以降低新入职 SRE 的心理压力[[20]](https://sre.google/sre-book/accelerating-sre-on-call/)，同时在安全环境中演练通知延迟、信息残缺、多告警并发与跨团队协调等真实混乱场景。

### 9.3 交接要写下来：进行中的事件、被静默的告警、近期变更

值班班次之间的交接是高风险节点。当班工程师掌握的现状与待办如果没有写下来，接班人就会手足无措。交接清单应包含四类条目：

| 项目 | 说明 |
|---|---|
| 进行中的事件 | 事件编号、症状、已采取的止损措施、下一步计划 |
| 被静默的告警 | 告警名字、静默时长、原因（例如"预期的维护"） |
| 近期变更 | 过去 24 小时有没有代码/配置发布，有问题迹象吗 |
| 待跟进工单 | 未解决的工单与对应的处置状态 |

把进行中的事件升级为正式事故的判据有三条：(1) 修复需要多个团队参与；(2) 出现用户可见的中断；(3) 集中分析 1 小时仍未解决。早期宣布事故优于延迟启动事故管理框架[[19]](https://sre.google/sre-book/managing-incidents/)；在合理时间内查不出原因，或遇到没处理过的服务与告警时不要犹豫，果断升级，PagerDuty 建议把升级超时设为 5 分钟[[12]](https://response.pagerduty.com/oncall/being_oncall/)（细节见 SRE-07）。

交接的关键是及时性与完整性。漏记静默告警或进行中工单会让下一班措手不及，班次更替两小时后才补记录则会错失突发响应窗口。建议在换班准点由双方同时在场口头回顾一遍（外地出差或远程办公至少通话 5 分钟），随即由下班工程师把记录写进共享系统（告警系统交接栏、值班专用频道或交接工单）。一份示意交接记录如下：

| 类别 | 条目 | 状态 | 下一步 |
|---|---|---|---|
| 进行中事件 | INC-20261128-001：API P50 延迟突升（50ms → 200ms） | 已止损 | 等待流量回落后缩容；监控新告警 |
| 进行中事件 | INC-20261128-002：缓存换页，Redis 内存 92% | 进行中 | 应用团队正清理过期键；1h 后复查 |
| 被静默告警 | DB_REPLICATION_LAG | 静默到 10:00 | 预期维护中，DBA 在操作 |
| 被静默告警 | SERVICE_HIGH_ERROR_RATE | 静默到 09:30 | 新发布验证中 |
| 近期变更 | API v1.2.3 发布（2026-11-27 18:30） | 正常 | 新增 user-profile 端点，无异常 |
| 近期变更 | CDN 配置调整，TTL 1h → 30min（19:00） | 正常 | 目前无问题迹象 |
| 待跟进工单 | TKT-20261125-089：监控仪表板性能缓慢 | 等待反馈 | 前端团队反馈中 |
| 待跟进工单 | TKT-20261126-104：告警规则重复 | 进行中 | 已识别 10 条重复规则，待下周合并 |

### 9.4 推论：每条告警的注解里放 playbook 链接

Playbook 最有效的写法是“症状 → 先查什么 → 止损动作 → 升级给谁”。在 Alertmanager 或告警规则的注解里直接放上 Playbook 链接与升级对象，值班工程师打开告警终端就能一键跳转，不必临时翻找文档目录：

```yaml
alert: APIServiceHighLatency
expr: histogram_quantile(0.95, sum by (le, service) (rate(api_request_duration_seconds_bucket[5m]))) > 1
for: 5m
annotations:
  summary: "API 服务 P95 延迟高于 1 秒"
  description: "{{ $labels.service }} 在过去 5 分钟的 P95 响应延迟为 {{ $value | humanizeDuration }}"
  playbook: "https://runbook.example.com/api-service/high-latency"
  escalate_to: "api-platform-team"
```

在告警终端直接点开 Playbook 并一眼看到升级目标团队，能明显拉低 MTTR，对新入职工程师的帮助尤为显著。演练、Playbook 和书面交接把一个人的经验变成整个轮值都能复用的资产。

---

## 第 10 章 · 告警每月看四个数

告警是一条边界线：一旦越过，就叫一个人来处理。叫错了人、叫得太频繁或漏了该叫的，都是浪费。一个人一个月能处理的告警数量有限，和错误预算一样，告警的质量也要按月记下来看。实践中每月整理一份告警报告，用四个具体的数来评估质量：前两项来自 Google SRE 的值班上限与降噪目标，第四项来自第 2 章的检测时间，第三项为常见运营指标。

![告警的质量每月看四个数](assets/06-alerting-oncall/fig-10.svg)

这四个数都不复杂，合在一起才能说清告警系统是否在有效运转：

- **第一个数：每次事故产生多少条告警。** 理想值接近 1，意思是一个真实问题引发一条告警。如果小故障会触发 3 条告警，或者一条告警混入了多个互不相关的原因，就要合并或拆分。Google SRE 的标准是高于 1 的重复或无效告警应当优化或聚合[[3]](https://sre.google/sre-book/being-on-call/)。这个比例也能预测团队疲劳度：若平均每次事故产生 5 条告警，值班工程师就要在嘈杂信号里找真问题。每月复查时按原因分类：有多少是重复通知（同问题多维度）、有多少是噪声（未影响用户）、有多少可以合并。
- **第二个数：每班叫人多少次。** 推荐上限是每 12 小时班次最多 2 次事件[[3]](https://sre.google/sre-book/being-on-call/)。按主值班连续 7 天、每天两个 12 小时班次算，一周叫人上限是 28 次。超过这个数字的周要列出来源告警，作为下周改进方向。之所以定为 2 次，是因为处理一次事件平均需要 6 小时（含根因、止损、复盘与修复），12 小时内最多完成 2 个[[3]](https://sre.google/sre-book/being-on-call/)；超限后工程师被迫在事件间频繁切换，每次切换又损失数小时有效工作[[15]](https://sre.google/sre-book/dealing-with-interrupts/)，叠加疲劳（见第 8 章）会让处置质量明显下滑。
- **第三个数：被处理的比例。** 有多少告警被工程师真正处理了（执行对应 Runbook 或调查根因），而不是直接关掉或忽视。比例偏低说明告警要么不可执行，要么缺少对应 Runbook。统计时可拆成四类：自动修复成功（自愈类告警）、工程师按 Playbook 处理、确认误报后关闭、无法理解而忽视；最后一类最需要马上改进。
- **第四个数：从问题开始到叫人的时间。** 即第 2 章讲的检测时间。全量故障 1 秒触发的告警表现不错，而 5 分钟才叫人的规则在 99.99% SLO 下就太慢了。可从告警规则评估日志查每条规则的平均触发耗时，并按 100%、10%、1% 故障严重度分层对比；燃烧率规则配对时，严重度越高叫得越快。

每月报告的对比示意表如下：

| 告警名 | 触发次数 | 一次事故产生告警数 | 被处理的比例 | 平均检测时间 |
|---|---|---|---|---|
| `api_error_rate` | 4 次 | 1.2 | 100% | 42 秒 |
| `db_connection_pool_exhausted` | 15 次 | 2.8 | 45% | 2 分 30 秒 |
| `cache_miss_spike` | 2 次 | 1 | 100% | 8 秒 |

这个表格清楚地暴露出 `db_connection_pool_exhausted` 的短板：触发最多、每次事故带出告警最多、被处理比例最低、检测时间最长，治理优先级一目了然。进一步按原因拆解这 15 次触发：多少来自业务流量尖峰（优化查询）、多少来自连接泄漏（改代码）、多少来自下游超时级联（加超时与熔断），下月行动项就落了地。

按同样思路看单周配额：一个主值班 7 天、每天两班、每班至多 2 次，一周上限 28 次。这个数应固定出现在交接周报里，持续超标就作为差距进复盘和排期，不靠加班吸收。再如某条告警连续三个月每月触发超 10 次但处理率仅 30%，查明缺少 Playbook 后补写文档并挂上注解链接；若改完两个月仍无人处理，说明告警本身不可执行，应直接关掉。

月报数据可从告警管理系统日志提取：Alertmanager 的 webhook 记录每次触发、恢复、分组和路由，监控系统保留规则评估历史，从中即可算出触发次数、分组数与恢复时长；“被处理的比例”则可在工单系统或值班频道手工打标，或辅以启发式规则（如告警后 15 分钟内有无提交或处置操作）统计。

每月看清这四个数，治理顺序就很明确：先删掉无人处理的告警，把原因类告警降级为工单，再合并重复告警，最后才调整阈值或改写成第 4 章的燃烧率规则。

## 第 11 章 · 反模式与边界

告警系统常见的失误集中在规则写法、时间参数、通知配置与人员分工四个环节，往往源于各层假设没有对齐（例如以为短窗口会自动停响却漏配短窗口，或注解挂了 Playbook 链接却从未演练）。下表总结常见反模式与改法：

| 现象 | 为什么错 | 改法 |
|---|---|---|
| 告警是"CPU 高"或"磁盘 83%"，工程师收到后要去查日志才能找到原因 | 原因监控会膨胀：一个高 CPU 可能有十种原因，每种都加一条规则就是十倍告警。症状优先于原因，原因只在明确且紧迫时才告警 [[1]](https://sre.google/sre-book/monitoring-distributed-systems/)。在大规模系统里单机故障告警太吵 [[5]](https://sre.google/sre-book/practical-alerting/)。 | 改成症状监控：错误率、延迟、可用性。如果一定要告警原因，检查"这个原因发生时用户一定会受影响吗"。 |
| 用固定阈值配长 for，如"错误率 ≥ 0.1% for: 1h" | 100% 故障和 0.2% 故障的检测时间都是 1 小时，无法按故障严重程度调整 [[2]](https://sre.google/workbook/alerting-on-slos/)。结果是大事故来不及响应，小故障等太久才警。 | 改成多窗口多燃烧率，让严重程度和检测时间挂钩。 |
| 只用一个长窗口告警，如 36 小时窗口消耗 5% 预算 | 恢复后还会再响约 36 小时，把下一次真事故淹掉 [[2]](https://sre.google/workbook/alerting-on-slos/)。这时值班工程师已经在处理下一个问题，或者已经睡着，第二个告警会再次吵醒。 | 改用多窗口多燃烧率：短窗口取长窗口的 1/12（例如 1 小时窗口配 5 分钟短窗口、重置时间降到约 5 分钟；若是 36 小时窗口，1/12 短窗口为 3 小时）[[2]](https://sre.google/workbook/alerting-on-slos/)。 |
| 低流量服务直接用燃烧率告警，比如 10 个请求/小时的服务 | 一次失败就可能造成 100 倍燃烧率、花掉 13.9% 月预算 [[2]](https://sre.google/workbook/alerting-on-slos/)，每个工程师都要来处理，但这个损失并不反映真实用户体验的影响。这样做的结果是低流量服务频繁叫人，但大多数时候没有什么实际的问题。 | 用合成流量补充样本，或把多个相关的低流量服务合并到一个高层组里 [[2]](https://sre.google/workbook/alerting-on-slos/)；若合成流量会掩盖真实问题 [[2]](https://sre.google/workbook/alerting-on-slos/)，要两者并行。 |
| repeat_interval 太短，比如 15 分钟 | 一条持久的告警会一直重复，刷屏，工程师麻木。第 8 章讲过，打断本身就要损失有效工作时间；频繁重复的通知就是持续的打断。 | repeat_interval 应至少是 group_interval 的倍数，建议 4 小时 [[11]](https://prometheus.io/docs/alerting/latest/configuration/)；每班 2 个事件的前提包括工程师能听完告警通知而不是被重复刷屏打断 |
| group_wait 太短，比如 5 秒 | 第一条通知可能不完整，抑制告警来不及生效，出现一个大问题产生几十条独立通知的局面 [[11]](https://prometheus.io/docs/alerting/latest/configuration/) | group_wait 默认 30 秒，对多数情况足够；太短的 group_wait 还会导致告警在恢复前发出，然后立刻发恢复通知 [[11]](https://prometheus.io/docs/alerting/latest/configuration/)。 |
| 值班人数少于 8 人还采用 24 小时主备轮值 | 每人值班占比超过 25%，不仅不可持续，而且按"每班 2 个事件"的上限，人数不足时更容易过载。6 人维持 24 小时主备两人同时在班时，每人占比高达 33.3%（折合每周约 2.33 天，即每 3 周轮值 1 周），根本压不到 25%（7 天的 25% 是 1.75 天）。 | 对于单点团队，最少 8 人 [[3]](https://sre.google/sre-book/being-on-call/)；对双站点 follow-the-sun 每站至少 6 人 [[3]](https://sre.google/sre-book/being-on-call/)；主值班期间主要工作是响应告警，副值班处理非紧急的改进和审查 |
| 告警没有链接到 playbook | 工程师每次都要找到 playbook、读懂里面的诊断步骤，第一次响应可能花一倍的时间。在紧张的时刻，一个诊断失误可能导致用户体验进一步恶化。 | 在告警的注解里放 playbook 链接；一份做过的 playbook 相比即兴应对能改进 MTTR 约 3 倍 [[18]](https://sre.google/sre-book/introduction/)。 |
| 值班轮值只有一个时区，团队成员长期轮值夜班 | 夜班对身体健康有害 [[3]](https://sre.google/sre-book/being-on-call/)；且每人每季度必须值班 1–2 次来保持能力，夜班强度过高无法做到。长期夜班工程师的判断力会下降（见第 8 章），处置事故的质量会受影响。 | 双站点 follow-the-sun 避免夜班，每个时区的团队都有完整的编制和能力 |

反模式往往互相强化，不少表面上的告警问题其实源自架构或组织缺口。Workbook 的推荐参数是按 30 天窗口推导的，且前提是 SLI 口径准确、相关故障有抑制规则备用保障；照搬前务必核对自身流量、SLO 与响应能力是否落在同一适用范围内。

## 第 12 章 · Runbook：给一个服务配告警和值班的检查清单

清单分规则、通知、值班、Playbook 与质量改进五部分，每一项都可验证。

**规则与录制**

- [ ] 已生成 SLI 录制规则 `job:slo_errors_per_request:ratio_rate5m/1h/30m/6h`，或用 Sloth / Pyrra 自动生成 [[8]](https://raw.githubusercontent.com/slok/sloth/main/README.md) [[9]](https://raw.githubusercontent.com/pyrra-dev/pyrra/main/README.md)（Prometheus 或 eBPF 采集的 SLI 均须做窗口聚合）；判定：`promtool check rules` 通过且能查出四组窗口序列
- [ ] 配置了两条分页告警规则：1 小时窗口 + 5 分钟短窗口（燃烧率 14.4，2% 预算）；6 小时窗口 + 30 分钟短窗口（燃烧率 6，5% 预算）；判定：两条规则在线生效并绑定分页通道
- [ ] 配置了一条工单告警规则：3 天窗口 + 6 小时短窗口、燃烧率 1，对应 10% 预算消耗 [[2]](https://sre.google/workbook/alerting-on-slos/)，留待工作时段处理；判定：触发后自动建单且不发夜间寻呼
- [ ] 对于低流量服务（< 100 请求/小时），已落实合成流量、服务合并或调整 SLO 措施 [[2]](https://sre.google/workbook/alerting-on-slos/)，避免单次失败触发误报；判定：单次请求失败不会直接触发分页告警

**通知与聚合**

- [ ] 告警已按 `alertname, service` 等业务维度分组，`group_wait` 设为 30 秒或以上 [[11]](https://prometheus.io/docs/alerting/latest/configuration/)；判定：同批次多实例故障合并为单条通知送达
- [ ] 已配置抑制规则，如“区域不可用”抑制同区域的服务级告警 [[10]](https://prometheus.io/docs/alerting/latest/alertmanager/)，防止单次上游故障引发下游风暴；判定：`amtool` 或演练验证上游告警触发时下游被抑制
- [ ] 维护窗口配置带自动到期时间的静默规则，不靠手工记得删除 [[10]](https://prometheus.io/docs/alerting/latest/alertmanager/)；判定：当前活跃静默项均有到期时间与创建原因
- [ ] `repeat_interval` 设为 `group_interval` 的整数倍且不短于 1 小时，默认 4 小时 [[11]](https://prometheus.io/docs/alerting/latest/configuration/)；例如 `group_interval` 为 5 分钟时可取 1、2 或 4 小时；判定：配置文件核验两参数满足整数倍且不短于 1 小时

**值班与响应**

- [ ] 确定了值班人数：单点团队至少 8 人、双站点每站至少 6 人 [[3]](https://sre.google/sre-book/being-on-call/)，主备轮值分工明确（主值班响应、副值班支持与维护知识库）；判定：排班表人数达标且主备名单公开可查
- [ ] 响应时间目标写入章程：用户面向或强时间敏感服务 5 分钟，不敏感系统 30 分钟 [[3]](https://sre.google/sre-book/being-on-call/)；判定：值班章程写明响应时限且升级策略自动备用保障
- [ ] 确认每 12 小时班次最多 2 次事件上限并核算一周预算（7 天两班上限 28 次），超限须作为差距上报跟进；判定：周报统计每班事件数，超标班次有跟进单
- [ ] 编制书面值班交接模板，覆盖进行中事件、静默告警及到期时间、近期变更、待跟进工单；判定：最近四周每次换班都有按模板填写的书面记录

**Playbook 与能力**

- [ ] 每条分页告警均配有 Playbook 并在注解中挂出链接 [[18]](https://sre.google/sre-book/introduction/)；判定：所有分页规则的 `runbook_url` 均可打开对应文档
- [ ] Playbook 按“症状 → 先查什么 → 止损动作 → 升级给谁”编写，1–3 分钟内可走完首轮检查，过长则拆分；判定：非原作者按文档在 3 分钟内能跑完首轮检查
- [ ] 团队每人每季度至少值班 1–2 次 [[3]](https://sre.google/sre-book/being-on-call/)，新人上线前用 Wheel of Misfortune 完成演练 [[20]](https://sre.google/sre-book/accelerating-sre-on-call/)；判定：季度排班覆盖全员且新人上线前有演练记录

**告警质量与改进**

- [ ] 建立月度告警报告：事故总数、每次事故平均告警数（目标接近 1）、每班被叫次数、被处理告警比例与平均检测时间 [[3]](https://sre.google/sre-book/being-on-call/)；判定：最近一期月报完整列出这五项实测值
- [ ] 至少每月清理一次无人处理的告警，将原因监控降级为工单并合并重复规则；判定：每月有告警治理提交记录，无响应分页占比下降
- [ ] 对连续触发却无人响应的规则落实修改（改阈值、转燃烧率或补 Playbook），连改两月仍无人处理直接删除；判定：连续两月零操作告警清零或已降为工单

优先级：(1) 告警质量 → (2) Playbook → (3) 值班与响应 → (4) 通知聚合 → (5) 规则。规则和通知参数可按业务情况调整，但人数、响应时间与每班事件上限这三个数要写进章程当作承诺，不靠多加班吸收。

这一篇管的是差距被发现的那一刻：只在预算有危险且要人动手时叫人，用四个数评判规则，用三个上限保护被叫起来的人。下一篇 [SRE-07](./07-incident-management.md) 讲人到了以后，事故怎么指挥、怎么先止损。

## 延伸阅读

- 📎 [SRE-02｜地基｜可靠性从写下目标开始：SLI、SLO 与错误预算的算术](./02-slo-math.md)：燃烧率的定义与规范写法
- 📎 [SRE-05｜地基｜可观测性：指标、日志、链路、事件各回答什么问题](./05-observability.md)：SLI 信号的来源和成本
- 📎 [SRE-07｜地基｜事故管理：指挥体系、沟通与先止损](./07-incident-management.md)：告警触发后，事故怎么处理
- 📎 系列外：[LLM-06｜场景｜LLM 在运维与容灾中的落地：SRE 实战地图](https://zyaochen.github.io/llm-atlas/06-llm-for-sre/)：Agent 在告警和值班自动化中的应用

## 已知局限与修订记录

1. **燃烧率参数是起点**：第 4 章的 14.4 / 6 / 1 三档燃烧率和对应窗口取自 SRE Workbook 的推荐起点，针对 99.9%、30 天窗口；其他 SLO 和窗口要按同样的算式重算，第 5 章的低流量服务尤其不能照搬。
2. **示意算例**：检测时间、重置时间、低流量下一次失败的预算占比、轮值人数与值班占比，都是按公式算出的示意数字，不是任何系统的实测值。
3. **疲劳研究的口径**：第 8 章引用的睡眠剥夺与血液酒精浓度的对比来自公开研究，只说明判断力下降的量级，不能推到具体个人或具体班次。
4. **工具默认值以版本为准**：Alertmanager 的 group_wait、group_interval、repeat_interval 和 Prometheus 规则的 for、keep_firing_for 取自本文核对时的官方文档，照做前查所用版本。
5. **没有覆盖的部分**：本篇没有讲具体值班排班工具的选型、值班补贴和劳动法规，以及跨组织共享值班的合同约束。

修订记录：2026-11-28 初版。

## 参考文献

按正文首次引用顺序编号，资料核对于 2026 年 11 月。

[1] Google. Monitoring Distributed Systems. Site Reliability Engineering, Ch.6 (2016) [https://sre.google/sre-book/monitoring-distributed-systems/](https://sre.google/sre-book/monitoring-distributed-systems/)

[2] Google. Alerting on SLOs. SRE Workbook (2018) [https://sre.google/workbook/alerting-on-slos/](https://sre.google/workbook/alerting-on-slos/)

[3] Google. Being On-Call. Site Reliability Engineering, Ch.11 (2016) [https://sre.google/sre-book/being-on-call/](https://sre.google/sre-book/being-on-call/)

[4] Williamson AM, Feyer AM. Moderate sleep deprivation produces impairments in cognitive and motor performance equivalent to legally prescribed levels of alcohol intoxication. Occupational and Environmental Medicine, 2000 Oct;57(10):649-655 [https://www.ncbi.nlm.nih.gov/pmc/articles/PMC1739867/](https://www.ncbi.nlm.nih.gov/pmc/articles/PMC1739867/)

[5] Google. Practical Alerting. Site Reliability Engineering, Ch.10 (2016) [https://sre.google/sre-book/practical-alerting/](https://sre.google/sre-book/practical-alerting/)

[6] PagerDuty Incident Response Docs: Alerting Principles [https://response.pagerduty.com/oncall/alerting_principles/](https://response.pagerduty.com/oncall/alerting_principles/)

[7] Prometheus. Alerting rules. prometheus.io/docs (2016-2026) [https://prometheus.io/docs/prometheus/latest/configuration/alerting_rules/](https://prometheus.io/docs/prometheus/latest/configuration/alerting_rules/)

[8] slok/sloth. sloth.dev - Prometheus SLO generator. GitHub (2024-2026) [https://raw.githubusercontent.com/slok/sloth/main/README.md](https://raw.githubusercontent.com/slok/sloth/main/README.md)

[9] pyrra-dev/pyrra. Making SLOs with Prometheus manageable. GitHub (2024-2026) [https://raw.githubusercontent.com/pyrra-dev/pyrra/main/README.md](https://raw.githubusercontent.com/pyrra-dev/pyrra/main/README.md)

[10] Prometheus. Alertmanager (prometheus.io) [https://prometheus.io/docs/alerting/latest/alertmanager/](https://prometheus.io/docs/alerting/latest/alertmanager/)

[11] Prometheus. Alerting Configuration. prometheus.io/docs (2016-2026) [https://prometheus.io/docs/alerting/latest/configuration/](https://prometheus.io/docs/alerting/latest/configuration/)

[12] PagerDuty Incident Response Docs: Being On-Call [https://response.pagerduty.com/oncall/being_oncall/](https://response.pagerduty.com/oncall/being_oncall/)

[13] Google. Site Reliability Engineering, Ch. 30 Embedding an SRE to Recover from Operational Overload (2016) [https://sre.google/sre-book/operational-overload/](https://sre.google/sre-book/operational-overload/)

[14] Google. SRE Workbook, Ch. 8 On-Call (2018) [https://sre.google/workbook/on-call/](https://sre.google/workbook/on-call/)

[15] Google. Site Reliability Engineering, Ch. 29 Dealing with Interrupts (2016) [https://sre.google/sre-book/dealing-with-interrupts/](https://sre.google/sre-book/dealing-with-interrupts/)

[16] Google. Site Reliability Engineering, Ch. 5 Eliminating Toil (2016) [https://sre.google/sre-book/eliminating-toil/](https://sre.google/sre-book/eliminating-toil/)

[17] Google. Site Reliability Engineering, Ch. 15 Postmortem Culture: Learning from Failure (2016) [https://sre.google/sre-book/postmortem-culture/](https://sre.google/sre-book/postmortem-culture/)

[18] Google. Site Reliability Engineering, Ch. 1 Introduction (2016) [https://sre.google/sre-book/introduction/](https://sre.google/sre-book/introduction/)

[19] Google. Site Reliability Engineering, Ch. 14 Managing Incidents (2016) [https://sre.google/sre-book/managing-incidents/](https://sre.google/sre-book/managing-incidents/)

[20] Google. Site Reliability Engineering, Ch. 28 Accelerating SREs to On-Call and Beyond (2016) [https://sre.google/sre-book/accelerating-sre-on-call/](https://sre.google/sre-book/accelerating-sre-on-call/)

---

上一篇：[SRE-05｜地基｜可观测性：指标、日志、链路、事件各回答什么问题](./05-observability.md) · [目录](./README.md) · 下一篇：[SRE-07｜地基｜事故管理：指挥体系、沟通与先止损](./07-incident-management.md)
