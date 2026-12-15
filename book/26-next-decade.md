# SRE-26｜AI 时代｜SRE 的下一个十年：角色、技能与组织

> **一句话**：可靠性工作还是那四项，目标、现状、差距、闭环都在，变的是谁来执行闭环；执行者从人变成平台和控制器，再变成 Agent 加人签字以后，人的工作收成三件事：定目标和口径、设计并验证执行闭环的机制、在自动化不可用时接住掉下来的部分。十年前定下的几条约定今天仍然成立：运维工作不超过一半，系统要能自己运行和修复，人数随系统规模亚线性增长。AI 已经进了日常工作流，信任没有跟上；个人觉得快了，交付的系统不一定更快、更稳；省下的时间有一部分转成了评审的负担；产出上去了，排障需要的那部分能力不一定跟着上去。AI 的收益取决于组织本来的地基。所以下一个十年要加四项度量：把评审和签字算进去的运维占比、评审负荷、能力练习、Agent 掉下来的事，跟 SLO 一样按期度量；七项地基能力逐项自查。
>
> 🎯 **这篇文档解决什么问题**：团队引入 AI 以后常见的情形是：用量报表一路上涨，问卷里八成的人说自己更快了，交付的稳定性却没有跟着变好；PR 数上去了，评审的人手没变，评审越来越像走过场；新人遇到问题先问 AI，半年后值班碰到 AI 答不上来的故障，没人能从头排一遍；管理层问「SRE 以后还要不要这么多人」，回答只有感觉没有数。这篇按「哪些没变、哪些在变、要加什么度量」的顺序，先讲十年前的约定，再看 AI 进入工作流以后信任、交付、评审和技能四处的公开证据，然后讲人的角色、组织的地基和复杂系统的新故障，最后给出一份十年体检清单。
>
> 使用方式：第 1 章讲没有变的约定；第 2–5 章讲 AI 进入工作流以后的四处证据：信任、交付、评审、技能；第 6 章讲新人怎么练；第 7 章讲角色；第 8 章讲组织的地基；第 9 章讲复杂系统的新故障；第 10 章列成度量表。AIOps 能力的真实水平见 SRE-24，Runbook 交给 Agent 执行的做法见 SRE-25。要给团队做一次体检，直接翻第 12 章的清单。文中公开数据核对于 2026 年 11 月。

## 导读 · 先给结论

- **十年前的约定还成立**。Google SRE 书给所有 SRE 的运维工作设了 50% 的上限，并说这个上限只是上界，团队最终应该几乎只做开发，因为服务基本上能自己运行和修复；书里的原话是要「automatic」的系统，不只是「automated」的系统[[1]](https://sre.google/sre-book/introduction/)。
- **AI 已经进了日常工作流**。DORA 2025 的调查里，90% 的技术从业者在工作中使用 AI[[2]](https://services.google.com/fh/files/misc/2025_state_of_ai_assisted_software_development.pdf)；Stack Overflow 2025 的调查里，51% 的专业开发者每天使用 AI 工具[[3]](https://survey.stackoverflow.co/2025)。
- **信任没有跟上**。同一份 Stack Overflow 调查里，不信任 AI 工具准确性的人比信任的人多，按问卷选项合计是 45.7% 对 32.7%，表示高度信任的只有 3.1%[[3]](https://survey.stackoverflow.co/2025)。
- **个人觉得快了，交付的系统不一定更好**。DORA 2024 的估计是，AI 采用每增加 25%，软件交付吞吐量下降 1.5%，交付不稳定性上升 7.2%；到 DORA 2025，AI 采用与交付吞吐量的关系已转为正向，但交付不稳定性仍然上升[[2]](https://services.google.com/fh/files/misc/2025_state_of_ai_assisted_software_development.pdf)。
- **成本转到了评审上**。一家中型软件企业要求工程师借助 AI 把 PR 数翻倍，第十个月才达到目标；代价落在代码评审上，每个评审人的负荷翻了一倍，几个月内自动评审的覆盖面超过了人工评审[[4]](https://arxiv.org/pdf/2607.01904)。
- **产出上去了，能力不一定跟着上去**。一项 52 人的随机实验里，用 AI 学一个新库的组，测验分数低 15.4%，完成时间没有统计意义上的加速[[5]](https://arxiv.org/html/2601.20245)。
- **AI 的收益取决于组织的地基**。DORA 2025 把 AI 定位为放大器，放大高绩效组织的长处，也放大挣扎中的组织的问题[[2]](https://services.google.com/fh/files/misc/2025_state_of_ai_assisted_software_development.pdf)；它列出七项能力，包括清晰传达的 AI 立场、小批量工作、AI 可访问的内部数据和高质量的内部平台[[2]](https://services.google.com/fh/files/misc/2025_state_of_ai_assisted_software_development.pdf)。

SRE-24 讲了 AIOps 和 Agent 在发现、定位、修复三件事上的真实水平，SRE-25 讲了 Runbook 交给 Agent 执行时结构、权限、签字和证据怎样设计。两篇都在回答「Agent 能做什么、怎样让它做得安全」。这一篇换一个问题：执行者变了以后，人做什么，要练什么，组织要准备什么。

## 第 1 章 · 十年前定下的几条约定，今天仍然成立

### 1.1 运维工作的上限是 50%

Google SRE 书的导言给 SRE 定了一条硬约定：所有 SRE 的运维工作合计，包括工单、值班和手工任务，上限是 50%[[1]](https://sre.google/sre-book/introduction/)。剩下的时间用来做工程，让系统少需要人。导言紧接着说，这个上限是上界；任其发展，SRE 团队最终应该几乎没有运维负荷，几乎只做开发，因为服务基本上能自己运行和修复[[1]](https://sre.google/sre-book/introduction/)。

把这条约定换成小时数，它的分量更直观。一个 6 人的团队，每人每周 40 小时，运维工作最多 120 小时，工程项目至少 120 小时；10 人的团队是 200 小时对 200 小时（本文推算）。这里的「运维」按 SRE 书的 toil 来理解：和运行生产服务绑在一起，手工、重复、可以自动化、战术性、没有持久价值，并且随服务增长线性增长[[6]](https://sre.google/sre-book/eliminating-toil/)。

AI 进入工作流以后，这条约定的读法变了一点，内容没变（推论）。Agent 能接走一部分 toil，运维工作的占比会下降；但它也会带来新的运维工作：评审 Agent 的输出、签字、处理 Agent 交还给人的事、维护 Agent 用的知识库和工具。这些都要记进那 50% 里，不能因为是「AI 相关」就单列出去。

### 1.2 「自动的」系统和「自动化了的」系统

SRE 书导言的原话是：我们要的系统是 automatic，不只是 automated[[1]](https://sre.google/sre-book/introduction/)。两个词的差别在于，automated 是把人的步骤用脚本跑一遍，人还要决定什么时候跑、跑完看结果；automatic 是系统自己发现偏差、自己修复，人只在它修不了的时候介入（推论）。

这条约定解释了全书主线里执行者的变化。运维时代是人执行闭环；SRE 和云原生时代，平台和控制器接走了闭环里能写成规则的部分，SRE-18 讲的控制循环就是 automatic 的一种实现；AI 时代，Agent 接走一部分需要判断的步骤，人签字。三个阶段的方向一致，都在往 automatic 走。

![四项没有变，执行闭环的人变了](assets/26-next-decade/fig-01.svg)

### 1.3 人数随系统规模亚线性增长

导言还有一条约定：运行、维护和改进一个系统所需的 SRE 人数，随系统规模亚线性增长；传统运维团队则随系统负荷线性增长[[1]](https://sre.google/sre-book/introduction/)。这条约定是 50% 上限的结果：如果一半时间用来减少未来的运维工作，系统翻倍时，运维工作就不必翻倍。

管理层问「有了 AI，SRE 是不是可以少一些人」，可以用这条约定来回答（推论）。亚线性增长靠的是工程投入，AI 能让这条曲线更平，前提是省下来的时间继续投进工程；如果省下来的时间被评审、签字和返工吃掉，曲线不会变平。第 4 章会看到，后一种情况在公开数据里已经出现了。

### 1.4 团队是混编的，招人一直难

SRE 团队的人员构成也是一条约定。SRE 书导言给了 Google 的比例：50–60% 是按软件工程师标准流程招进来的人[[1]](https://sre.google/sre-book/introduction/)；另外 40–50% 接近软件工程师的标准（具备所需技能的 85–99%），同时有对 SRE 有用、但大多数软件工程师少有的技术技能[[1]](https://sre.google/sre-book/introduction/)。讲软件工程的那一章也说，Google 一直力求让 SRE 团队混合传统软件开发背景和系统工程背景的工程师[[7]](https://sre.google/sre-book/software-engineering-in-sre/)。

这种混编带来的结果是招人难。导言说，SRE 和产品开发争同一批候选人，招聘标准对编程和系统工程两方面的要求都高，所以人才池必然很小[[1]](https://sre.google/sre-book/introduction/)。全书最后一章写的时候，Google SRE 已经从 2006 年的几百人增长到 1,000 多人，分布在十几个地点[[8]](https://sre.google/sre-book/conclusion/)。

同一章还说，SRE 团队的构成让工程师在两种同等重要的工作之间分配时间[[8]](https://sre.google/sre-book/conclusion/)；讲软件工程的那一章说，长期的项目工作为中断和值班提供了必要的平衡，也给想在软件工程和系统工程之间保持平衡的工程师带来职业满足感[[7]](https://sre.google/sre-book/software-engineering-in-sre/)。

### 1.5 值班的上限也还成立

50% 的上限在讲值班的一章里拆得更细：SRE 至少一半的时间投入工程，剩下的部分里，值班不超过 25%，其他运维工作至多 25%[[9]](https://sre.google/sre-book/being-on-call/)。同一章给了值班质量的上限：处理一次值班事故，包括根因分析、修复、写复盘和修 bug，平均要 6 小时，所以每个 12 小时的班最多处理 2 次事故[[9]](https://sre.google/sre-book/being-on-call/)；要守住这个上限，告警事件在时间上的分布要足够平，中位数很可能是 0[[9]](https://sre.google/sre-book/being-on-call/)。

这几个数在 AI 时代仍然是度量表上的上限（推论）。Agent 能把一部分事故的处理时间压短，6 小时里的根因分析和修复会变快；写复盘、改 Runbook、评审 Agent 的处置记录这些后续工作不会消失。每班 2 次的上限可以随实测的处理时间调整，但要按实测调，不能按「有了 Agent 应该更快」的预期调。

| 约定 | 十年前的出处 | AI 时代怎样读（推论） |
|---|---|---|
| 运维工作不超过 50% | SRE 书导言 | 评审 Agent、签字、接手 Agent 交还的事都计入 |
| 值班不超过 25%，每班最多 2 次事故 | SRE 书第 11 章 | 按实测的处理时间调，不按预期调 |
| automatic，不只是 automated | SRE 书导言 | Agent 是往 automatic 走的又一步 |
| 人数亚线性增长 | SRE 书导言 | 前提是省下的时间投进工程 |
| 团队混编、两类工作并重 | SRE 书导言、第 18 章、第 34 章 | 两类工作里都多了和 AI 协作的部分 |

![十年前的五条约定，今天仍然成立](assets/26-next-decade/fig-02.svg)

这几条约定都来自 2016 年出版的书，今天读来没有一条过时。它们共同说的是，SRE 的工作是用工程减少运维，让人数和系统规模脱钩。

## 第 2 章 · AI 已经进了日常工作流，信任没有跟上

### 2.1 用的人已经是多数

两份 2025 年的大型调查给出的使用率很接近。DORA 2025 的报告说，2022 年开发者用 AI 还可能让人意外，今天 90% 的技术从业者在工作中使用 AI[[2]](https://services.google.com/fh/files/misc/2025_state_of_ai_assisted_software_development.pdf)。DORA 这份报告的数据包括 100 多小时的定性资料和近 5,000 名技术从业者的问卷[[2]](https://services.google.com/fh/files/misc/2025_state_of_ai_assisted_software_development.pdf)。

Stack Overflow 2025 的调查收到 49,000 多份回答，来自 177 个国家[[3]](https://survey.stackoverflow.co/2025)。调查里，84% 的开发者正在使用或计划使用 AI 工具，比 2024 年的 76% 有所上升[[10]](https://stackoverflow.co/internal/resources/2025-stack-overflow-developer-survey-for-leaders/ai-adoption/)；51% 的专业开发者每天使用 AI 工具[[3]](https://survey.stackoverflow.co/2025)。

两份调查的口径不同：DORA 问的是「在工作中使用」，Stack Overflow 的 84% 包括「计划使用」，51% 是「每天使用」的专业开发者。三个数放在一起，能读出的结论是：AI 已经是多数人日常工作的一部分，不再是少数人试用的工具。

### 2.2 觉得有用的人也是多数

DORA 2025 的问卷里，八成以上的受访者认为 AI 提高了自己的生产率[[2]](https://services.google.com/fh/files/misc/2025_state_of_ai_assisted_software_development.pdf)；59% 的受访者观察到 AI 对代码质量有积极影响[[2]](https://services.google.com/fh/files/misc/2025_state_of_ai_assisted_software_development.pdf)。

这两个数都是受访者的感受，不是测量出来的生产率和质量。第 3 章会看到，感受和测量之间可以差得很远。

### 2.3 信任落在后面

同样的两份调查，信任的数字低得多。Stack Overflow 2025 问开发者对 AI 工具准确性的信任程度：高度信任 3.1%，有些信任 29.6%，有些不信任 26.1%，高度不信任 19.6%[[3]](https://survey.stackoverflow.co/2025)。信任合计 32.7%，不信任合计 45.7%（本文推算），调查自己的概括是：主动不信任的人比信任的人多[[3]](https://survey.stackoverflow.co/2025)。

DORA 2025 问的是对 AI 生成代码的信任：完全不信任 7%，有一点 23%，有些信任 46%，比较信任 20%，高度信任 4%[[2]](https://services.google.com/fh/files/misc/2025_state_of_ai_assisted_software_development.pdf)。低信任合计 30%，高信任合计 24%（本文推算）。

Stack Overflow 的调查还给出了不信任的一个来源：66% 的开发者对「几乎对、但不完全对」的 AI 方案感到沮丧[[3]](https://survey.stackoverflow.co/2025)。

![用的人是多数，信任的人不是](assets/26-next-decade/fig-03.svg)

### 2.4 SRE 怎样读这组数字

用得多、信得少，本身不是坏事。对 SRE 来说，「不完全信任，所以要核对」正是处理生产变更时应有的态度（推论）。问题在于核对的成本落在了谁身上、有没有被算进运维占比里。

「几乎对」的输出最难处理。完全错的答案容易发现，几乎对的答案要逐行读才知道错在哪里，而逐行读正是 AI 本来要省掉的工作（推论）。这类成本不出现在使用率报表里，会出现在评审时长、返工和事故里。第 4 章讲评审负荷时会回到这一点。

AI 在工作流里的位置已经定了，信任和核对还没有跟上。

## 第 3 章 · 个人觉得快了，交付的系统不一定更好

### 3.1 DORA 2024：采用越多，交付越不稳

DORA 2025 的报告回顾了 2024 年的结论：AI 带来了许多有希望的结果，但也让软件交付的不稳定性上升、吞吐量下降[[2]](https://services.google.com/fh/files/misc/2025_state_of_ai_assisted_software_development.pdf)。估计的幅度是，AI 采用每增加 25%，软件交付吞吐量下降 1.5%，交付不稳定性上升 7.2%[[2]](https://services.google.com/fh/files/misc/2025_state_of_ai_assisted_software_development.pdf)。

把这个比例线性外推，可以看出它的量级：采用增加 50% 时，吞吐量下降 3.0%，不稳定性上升 14.4%；增加 75% 时，分别是 4.5% 和 21.6%（本文推算，示意）。原报告给的是每 25% 的估计，没有说可以线性外推，这里只用来说明不稳定性一侧的变化比吞吐量一侧快得多。

| AI 采用增加 | 交付吞吐量 | 交付不稳定性 |
|---|---|---|
| +25% | −1.5% | +7.2% |
| +50% | −3.0% | +14.4% |
| +75% | −4.5% | +21.6% |

![采用越多，交付不稳定性上升得比吞吐量下降快](assets/26-next-decade/fig-04.svg)

在 DORA 2025 当年的新数据里，AI 采用与软件交付吞吐量的关系已转为正向，但交付不稳定性仍然随采用上升；报告的解释是，AI 的效果受限于底层的组织系统、流程与文化[[2]](https://services.google.com/fh/files/misc/2025_state_of_ai_assisted_software_development.pdf)。这一点第 8 章再展开。

### 3.2 METR：觉得快了 20%，实际慢了 19%

METR 2025 年的随机对照试验里，16 名有经验的开源开发者在自己平均贡献了 5 年的成熟项目上完成 246 个任务，每个任务随机分为允许或不允许使用 2025 年初的 AI 工具[[11]](https://arxiv.org/pdf/2507.09089)。开始前，开发者预计 AI 能把完成时间缩短 24%[[11]](https://arxiv.org/pdf/2507.09089)；做完以后，他们估计 AI 把完成时间缩短了 20%[[11]](https://arxiv.org/pdf/2507.09089)；实际测量是，允许用 AI 的任务完成时间长了 19%[[11]](https://arxiv.org/pdf/2507.09089)。

自我估计和实际测量之间差了 39 个百分点（本文推算）。这个实验的范围很窄：资深开发者、熟悉的大型仓库、2025 年初的工具。METR 自己也列出了不能推出的结论，SRE-24 第 8.3 节引过这份清单。它能说明的只有一件事：在这个场景里，人对自己快了多少的感觉是靠不住的。

![开发者觉得快了，测量出来是慢了](assets/26-next-decade/fig-05.svg)

### 3.3 生产率是多维的，快了一处会挪到别处

2026 年的一项研究用 SPACE 框架（满意度、绩效、活动量、沟通协作、效率与心流）问卷了 415 名软件从业者[[12]](https://arxiv.org/html/2510.24265v2)。高频使用 AI 的人自述任务完成得更快、产出更多，但这些收益被更重的代码评审负担、核对输出带来的持续认知负荷和没有改变的协作方式抵消了[[12]](https://arxiv.org/html/2510.24265v2)。作者的问题是，AI 是提升了整体生产率，还是只制造了一种虚假的速度感[[12]](https://arxiv.org/html/2510.24265v2)。

另一项 2026 年的实验测量了认知负荷。20 名计算机专业的新手学生在有 AI 和没有 AI 两种条件下读 Java 代码片段[[13]](https://arxiv.org/pdf/2611.12019)。用触觉检测反应任务测出的客观认知负荷，有 AI 时反应时间长了 11.2%，参与者自己感受到的负荷却没有变化[[13]](https://arxiv.org/pdf/2611.12019)。作者的结论是，开发者没有准确感知到自己在管理 AI 工具上花掉的认知资源[[13]](https://arxiv.org/pdf/2611.12019)。

两项研究都有局限：一项是问卷自述，一项是 20 名学生的实验室实验。放在一起读，它们和 METR 指向同一个方向（推论）：个人对效率和负荷的感受，系统性地偏向乐观。

### 3.4 对 SRE 的含义：看交付的指标，不看感受

SRE 本来就不靠感受做判断，靠 SLI 和 SLO。AI 带来的效率也按同样的办法度量（建议）：

- 看交付侧的指标：变更频率、变更失败率、恢复时间，按 SRE-09 和 SRE-17 的口径；
- 看可靠性侧的指标：错误预算消耗、事故数和事故时长；
- 问卷里的「觉得更快」只能当作采用意愿的信号，不当作效率的证据。

个人觉得快了和交付的系统变好是两件事，中间隔着评审、核对和返工。

## 第 4 章 · 成本转到了评审上

### 4.1 一次「2×」指令的十个月

2026 年的一项纵向研究记录了一次有文档可查的「2×」指令[[4]](https://arxiv.org/pdf/2607.01904)。2025 年 6 月，一家中型、积极采用 AI 的软件企业的 CTO 定下目标：借助 AI，让每位工程师合入的 PR 数翻倍[[4]](https://arxiv.org/pdf/2607.01904)。研究用了 802 名开发者、196,212 个 PR 的面板数据，时间从 2024 年 1 月到 2026 年 4 月，方法是交错双重差分：比较每个开发者开始用 AI 前后的 PR 吞吐[[4]](https://arxiv.org/pdf/2607.01904)。

结果是，目标最终达到了，但用了十个月，方式也和指令设想的不同[[4]](https://arxiv.org/pdf/2607.01904)：

- 指令发布当天，PR 吞吐几乎没变[[4]](https://arxiv.org/pdf/2607.01904)；
- 每个开发者开始用 AI 时，吞吐增加约 12%，之后随着使用的累积继续增加[[4]](https://arxiv.org/pdf/2607.01904)；
- 多出来的工作日最多解释增量的五分之一；新增的 PR 更大，偏向功能和缺陷修复，不是日常的小改动[[4]](https://arxiv.org/pdf/2607.01904)；
- 增益在各职级之间相近，在 2022 年以后创建的仓库里更大[[4]](https://arxiv.org/pdf/2607.01904)。

![一次 2× 指令：十个月达标，代价落在评审上](assets/26-next-decade/fig-06.svg)

### 4.2 评审负荷翻倍，自动评审的覆盖超过了人

同一项研究的结论里，最值得 SRE 注意的一句是：AI 采用的成本落在了代码评审上，每个评审人的负荷翻了一倍，指令发布后几个月内，自动评审的覆盖面就超过了人工评审[[4]](https://arxiv.org/pdf/2607.01904)。

作者对自己的结论给了两条保留：吞吐只是生产率的代理；研究里没有真正的随机分组，效应的确切大小不确定[[4]](https://arxiv.org/pdf/2607.01904)。按作者的保留来读，这项研究能说明的是方向：写的速度上去以后，瓶颈移到了读的一侧。

第 3 章那项 415 人的问卷得到的是同一个方向：高频用户的速度收益，被更重的代码评审负担抵消了[[12]](https://arxiv.org/html/2510.24265v2)。

### 4.3 评审是可靠性的一道闸

对 SRE 来说，评审负荷不只是效率问题。SRE 书导言说，大约 70% 的故障由线上系统的变更引起[[1]](https://sre.google/sre-book/introduction/)。代码评审、变更评审和 SRE-25 讲的签字，都是变更进入生产之前的闸（推论）。评审人的负荷翻倍、覆盖面被自动评审接过去，这道闸的性质就变了：原来是人逐个看，现在是机器先筛、人抽查。

这种变化本身可以是合理的，前提是把它当作一次设计决定，写进度量表（建议）：

| 评审的问题 | 要写进度量表的数 |
|---|---|
| 每个评审人每周要看多少变更 | 人均评审量，按周看趋势 |
| 一个变更从提交到被人看过用了多久 | 等待评审的时长，看分位数 |
| 哪些变更只经过了自动评审 | 只经自动评审的占比，按风险等级分 |
| 评审漏掉的问题有多少 | 合入后被回滚或引发事故的变更数 |

只看「PR 数翻倍」而不看这几栏，等于只记了目标栏，没有记现状栏。

评审负荷翻倍对一个人的一周有多大影响，可以算一下（示意，本文推算）。假设每个变更平均要认真看 20 分钟，一个评审人每周看 14 个变更，是 4.7 小时，占 40 小时工作周的 11.7%；翻倍到 28 个，是 9.3 小时，占 23.3%。第 1 章说运维工作的上限是 50%，单是评审一项就吃掉了将近一半的额度；如果评审被当作「开发工作」不计入运维，报表上的运维占比不会变，人却比翻倍前多出半天多（4.7 小时）、单评审一项就占掉一天多（9.3 小时）的工作。

### 4.4 心理成本也是成本

2026 年的一项质性研究跟踪了组织层面的 AI 采用，发现软件从业者经历了反复出现的心理成本，而组织的采用策略既没有预料到，也没有处理[[14]](https://arxiv.org/pdf/2609.03456)。

心理成本不容易量化，但它和评审负荷、值班负荷是连在一起的（推论）。评审越来越多、越来越像例行公事，签字越来越多、越来越不看，SRE-25 第 7 章说签字的次数要有上限，否则签到后来谁也不看；同样的问题会从签字扩展到评审。值班的可持续性在 SRE-06 里是按事件数和睡眠来衡量的，AI 时代要加上评审量和签字量。

写得快以后，读的成本没有消失，转到了评审人身上，也转成了心理负担。

## 第 5 章 · 产出上去了，能力不一定跟着上去

### 5.1 一项 52 人的随机实验

2026 年的一项随机实验专门研究 AI 对技能形成的影响[[5]](https://arxiv.org/html/2601.20245)。参与者要用一个较新的 Python 异步库 Trio 完成编程任务，之后参加一次测验，考察对这个库的掌握[[5]](https://arxiv.org/html/2601.20245)。主研究有 52 人完成任务，对照组和实验组各 26 人[[5]](https://arxiv.org/html/2601.20245)。

结果是，用 AI 完成涉及这个新库的任务，测验分数低了 15.4%，相当于两个等级分；效应量 Cohen's d 为 0.738，p = 0.010[[5]](https://arxiv.org/html/2601.20245)。完成时间上，没有发现统计意义上的加速[[5]](https://arxiv.org/html/2601.20245)。作者的概括是：AI 的使用损害了概念理解、读代码和调试的能力，平均来看也没有带来可观的效率提升[[5]](https://arxiv.org/html/2601.20245)。

这里受损的三项能力，概念理解、读代码、调试，正好是值班排障最需要的三项（推论）。

### 5.2 怎样用 AI 决定了学到多少

同一项研究把实验组的使用方式归成六种模式，其中三种保留了认知投入，即使用了 AI 也保住了学习效果[[5]](https://arxiv.org/html/2601.20245)。

| 模式 | 人数 | 做法 | 结果 |
|---|---|---|---|
| 完全委托 | 4 | 整个任务交给 AI 写 | 最快，几乎不遇到错误 |
| 逐步依赖 | 4 | 先问一两个问题，后来全部交给 AI | 测验分低 |
| 反复让 AI 调试 | 4 | 让 AI 调试或核对自己的代码 | 测验分低，也不快 |
| 先生成再理解 | 2 | 生成代码后追问，弄懂再用 | 不算快，理解程度高 |
| 代码加解释 | 3 | 要代码的同时要解释 | 读解释花了更多时间 |
| 只问概念 | 7 | 只问概念问题，自己写代码 | 高分模式里最快 |

六种模式合计 24 人，比实验组的 26 人少 2 人：实验组有 25 人上传了屏幕录像，其中 1 人归不进任何一种模式，第一题让 AI 全部实现，第二题改问概念问题[[5]](https://arxiv.org/html/2601.20245)。

重度依赖 AI 生成代码或调试的几组，测验平均分低于 40%[[5]](https://arxiv.org/html/2601.20245)。完全委托的一组完成得最快，几乎不遇到错误[[5]](https://arxiv.org/html/2601.20245)。只问概念问题的一组遇到了不少错误，都自己解决了，在高分模式里最快，总体上仅次于完全委托[[5]](https://arxiv.org/html/2601.20245)。

作者对对照组的解释是：没有 AI 的人技能收获更多，来自自己遇到错误、再自己解决的过程[[5]](https://arxiv.org/html/2601.20245)。

![同样用 AI，只问概念的人保住了学习效果](assets/26-next-decade/fig-07.svg)

### 5.3 生产率不是获得能力的捷径

作者的结论是，AI 增强的生产率不是获得能力的捷径，AI 辅助要谨慎地纳入工作流，以保住技能的形成，在安全攸关的领域尤其如此[[5]](https://arxiv.org/html/2601.20245)。

另一类证据来自自然实验。一篇 2025 年的综述转述了 Kreitmeir 和 Raschky 的研究：他们利用 2023 年 4 月意大利临时禁用 ChatGPT 的机会，用 36,000 名 GitHub 用户的数据估计取消 AI 的短期影响[[15]](https://arxiv.org/html/2509.15265v1)。综述的表格里写着，经验较少的用户在没有 ChatGPT 以后代码质量提高了，AI 让有经验的用户获益更多，略微拉大了能力差距[[15]](https://arxiv.org/html/2509.15265v1)。这是二手转述，原始研究的细节本文没有核对。

两类证据的场景都不是运维，样本也不大。能推出的只是一个方向（推论）：AI 帮人更快完成任务，和人通过任务学会东西，是两条不同的曲线。

### 5.4 对 SRE 的含义：值班的能力要单独练

SRE 的特殊之处在于，最需要能力的时刻正是 AI 最可能帮不上忙的时刻（推论）：新出现的故障模式、Agent 本身不可用、监控数据缺失或错误。SRE-24 第 6 章讲过 Bainbridge 的「自动化的讽刺」：自动化接走了日常操作，人只在异常时介入，而异常恰恰最需要平时练出来的能力。

所以 AI 时代的技能要分两项来记（建议）：

- 产出：变更、工单、Runbook 执行，用 AI 越多越好，按第 3 章的交付指标看；
- 能力：概念理解、读代码、调试、手工排障，要有专门的练习，不能指望在产出里顺带练成。

产出和能力可以分开走，分开以后，能力的缺口只有在 AI 帮不上忙的故障里才会暴露。

## 第 6 章 · 排障能教，新人要有地方练

### 6.1 排障能学，也能教

SRE 书讲排障的一章开头说，排障常被看作一种天生的本领，有的人有，有的人没有；他们的看法是，排障既能学，也能教[[16]](https://sre.google/sre-book/effective-troubleshooting/)。SRE-04 讲的假设—验证循环、USE 和 RED 方法，就是可以教的部分。

能教的前提是有练习的机会。SRE 书导言的另一条约定，限制了真实事故带来的练习机会：值班专注于运维时，平均每个 8–12 小时的班最多收到两个事件，这样每个事件都能被充分调查[[1]](https://sre.google/sre-book/introduction/)。这个上限是为了可持续，代价是每个人从真实事故里得到的练习次数有限。按一个 8 人团队、每人轮值一周来算，一个季度 13 周，每人约 1.6 周在值班，其余 11.4 周接触不到真实事故（示意，本文推算）。Agent 接走一部分日常处置以后，留给人亲手处理的事件还会更少（推论）。

Richard Cook 的《复杂系统是怎样失效的》里有一条说得更直接：无失效的运行需要和失效打交道的经验；要识别危险、把系统维持在可以容忍的边界之内，需要和失效有亲密的接触[[17]](https://how.complexsystems.fail/)。如果日常的失效都由 Agent 处理掉，人和失效接触的机会就少了，这正是要专门安排练习的理由（推论）。

### 6.2 逆向工程一个生产服务

SRE 书讲新人上手的一章给了一个练习的例子。一位新加入的 SRE 要学 Google Maps 的一部分技术栈，她提出不要别人被动地讲给她听，而是自己用逆向工程的办法把一切学出来，其他人负责纠正她理解错的地方、补上她漏掉的部分[[18]](https://sre.google/sre-book/accelerating-sre-on-call/)。

这种练法在 AI 时代更有价值（推论）。逆向工程要求自己读代码、读配置、读监控、画出依赖，正是第 5 章那项实验里受损的三项能力。AI 可以在这里当「其他人」的角色：回答概念问题、检查新人画出的依赖图，而不是替新人画。这对应第 5 章里「只问概念」的模式。

### 6.3 演练是给人练的

SRE 书讲值班的一章提到，Google 每年有一次覆盖全组织的灾难恢复活动 DiRT，把理论演习和实际演练结合起来，用好几天测试基础设施系统和单个服务[[9]](https://sre.google/sre-book/being-on-call/)。SRE-16 讲了 DiRT、game day 和 Wheel of Misfortune 的做法，SRE-25 第 9 章讲了 Runbook 和签字流程怎样演练。

AI 时代的演练要多加一类：关掉 Agent 以后，人能不能把关键的 Runbook 手工走一遍（建议）。这既是对系统的演练，验证 Agent 不可用时的降级路径；也是对人的练习，让第 5 章说的能力有地方练、有数可记。

| 练法 | 练什么 | 和 AI 的关系（建议） |
|---|---|---|
| 逆向工程一个服务 | 读代码、读配置、画依赖 | AI 只回答概念问题，图由人画 |
| Wheel of Misfortune | 按真实事故角色扮演排障 | 出题时允许用 AI，答题时不用 |
| DiRT、game day | 系统和流程在真实故障下的表现 | 把「Agent 不可用」列成一个场景 |
| 关掉 Agent 手工走一遍 | 关键 Runbook 的每一步 | 每人每季度至少一次 |
| 复盘时先自己写时间线 | 从数据还原事件 | 写完再让 AI 补漏 |

![新人的五种练法，每种都给 AI 划了位置](assets/26-next-decade/fig-08.svg)

### 6.4 练习也要写进度量表

练习的问题在于它总被挤掉。值班忙的时候，最先砍掉的是演练和培训（推论）。所以练习要和 SLO 一样有目标和度量（建议）：每人每季度手工排障的次数、参加演练的次数、上一次关掉 Agent 走 Runbook 的日期。这几个数不好看的时候，和错误预算耗尽一样，要触发调整，而不是等到一次 AI 帮不上忙的事故来暴露。

能力要靠专门的安排来补：排障可以教，练习的机会要专门安排，演练要把 Agent 不可用列成场景。

## 第 7 章 · 角色：从执行闭环到定目标、设计机制

### 7.1 执行者变了，四项没变

全书的主线是四项：目标、现状、差距、闭环。运维时代，四项都由人来做；SRE 时代，人定目标、做工程，让平台执行一部分闭环；云原生时代，控制器按声明的目标持续收敛现状，SRE-18 讲的控制循环就是把「闭环」一项交给了机器；AI 时代，Agent 接走一部分需要判断的处置，人签字。

执行者每换一次，人的工作就往上移一层（推论）。人不再逐个处理告警，而是决定哪些告警值得存在；不再逐个执行 Runbook，而是决定 Runbook 怎样写、哪一步交给谁、签字签什么。SRE 书导言的约定说得很直接：团队最终应该几乎只做开发，因为服务能自己运行和修复[[1]](https://sre.google/sre-book/introduction/)。

### 7.2 人的工作收成三件事

把执行交出去以后，人的工作可以收成三件事（推论）：

1. **定目标和口径**：哪些用户旅程要有 SLO，SLI 按什么口径和粒度算，错误预算怎样分。这一层 SRE-02 和 SRE-17 讲过，执行者是谁都不改变它。
2. **设计并验证执行闭环的机制**：控制器、自动化、Agent、Runbook、签字流程、权限、记录。设计之外还要验证：机制在正常时能收敛，在异常时能停下来、能交还给人。
3. **接住掉下来的部分**：自动化不可用、Agent 判断不了、监控本身坏了的时候，人能接手。这一件最不显眼，也最依赖第 5–6 章讲的能力。

| 工作 | 回答的问题 | 本书对应的篇目 |
|---|---|---|
| 定目标和口径 | 目标是什么，按什么口径算 | SRE-02、SRE-11、SRE-17 |
| 设计并验证机制 | 谁执行闭环，出错时怎样停下 | SRE-09、SRE-18、SRE-20、SRE-25 |
| 接住掉下来的部分 | 机制不可用时，人能不能接手 | SRE-04、SRE-07、SRE-16 |

![执行交出去以后，人的工作收成三件事](assets/26-next-decade/fig-09.svg)

### 7.3 越早参与，越少返工

第二件事的一个老例子是 SRE 参与的时机。SRE 书讲参与模式的一章说，SRE 在服务设计的最初阶段参与时，接手服务的时间更短，服务从一开始就更可靠，通常是因为不用花时间去拆解次优的设计和实现[[19]](https://sre.google/sre-book/evolving-sre-engagement-model/)。同一章把生产就绪评审（PRR）作为 SRE 团队接手服务生产职责的前提条件[[19]](https://sre.google/sre-book/evolving-sre-engagement-model/)。

把这两条搬到 AI 时代，读法是一样的（推论）：Agent、自动化和 Runbook 也是一种「服务」，SRE 在它们设计时就参与，比上线后再补护栏便宜；给 Agent 交付处置权限之前，也要过一次相当于 PRR 的评审，SRE-25 第 12 章的清单就是这种评审的一个版本。

### 7.4 基础设施的工作一直占一部分人

另一个老例子是监控。SRE 书讲监控的一章说，即使已有成熟的埋点、采集、展示和告警基础设施，一个 10–12 人的 Google SRE 团队通常仍有一到两名成员主要负责为本服务构建和维护监控系统[[20]](https://sre.google/sre-book/monitoring-distributed-systems/)。按人数算，这是团队的 8.3% 到 20%（本文推算）。

监控是「定目标和口径」和「设计机制」交叉的地方：它决定现状怎样量。AI 时代这部分工作不会消失，反而会多出一块（推论）：Agent 用的知识库、工具、评测集和执行记录，也要有人负责构建和维护。这一块要和监控一样，有明确的人和时间，不能当作业余的工作。

### 7.5 技能栈的变化

把三件事展开，SRE 下一个十年要练的东西大致如下（建议）。左边一列是十年前就要的，右边一列是 AI 时代新加的，新加的不替代左边。

| 方面 | 一直要的 | AI 时代新加的 |
|---|---|---|
| 目标和口径 | SLI、SLO、错误预算、容灾目标 | Agent 的效果怎样进 SLO，评审负荷怎样记 |
| 系统 | 分布式系统、故障域、过载、数据面 | 模型服务和 GPU 集群的故障模式（SRE-23） |
| 机制 | 自动化、控制器、变更与发布 | 工具和权限设计、签字、执行记录（SRE-25） |
| 排障 | 假设—验证、读代码和监控 | 判断 Agent 的结论对不对，Agent 自己出错时怎样排 |
| 组织 | 复盘、值班、跨团队沟通 | 给团队定 AI 的使用规则，安排练习 |

人的角色收成三件事：定目标和口径、设计并验证机制、接住掉下来的部分。三件事做得好不好，不只取决于个人，还取决于组织给不给条件。

## 第 8 章 · AI 的收益取决于组织的地基

### 8.1 AI 是放大器

DORA 2025 报告的核心判断是：AI 在软件开发里的主要角色是放大器，它放大高绩效组织的长处，也放大挣扎中的组织的功能失调[[2]](https://services.google.com/fh/files/misc/2025_state_of_ai_assisted_software_development.pdf)。报告接着说，AI 投资的最大回报不来自工具本身，来自对底层组织系统的关注[[2]](https://services.google.com/fh/files/misc/2025_state_of_ai_assisted_software_development.pdf)。

这和第 3 章 DORA 2024 的结论是一致的：采用会被组织的系统限制和约束[[2]](https://services.google.com/fh/files/misc/2025_state_of_ai_assisted_software_development.pdf)。报告的另一种说法是，AI 既是镜子也是乘数：在流程顺畅的组织里它放大顺畅，在流程割裂的组织里它暴露痛点[[2]](https://services.google.com/fh/files/misc/2025_state_of_ai_assisted_software_development.pdf)。工具一样，结果不一样，差别在地基。

DORA 2025 还按受访者的回答分出了七种团队原型，一端是在健康、可持续的环境里表现出色的团队，另一端是被技术债困住的团队[[2]](https://services.google.com/fh/files/misc/2025_state_of_ai_assisted_software_development.pdf)。读法和 SLO 一样（推论）：先知道自己的团队在哪一类，再决定 AI 先投到哪里；被技术债困住的团队，先还债往往比先上 Agent 更划算。

### 8.2 七项能力

DORA 2025 用 78 次深度访谈等材料，经过讨论和排序，先选出 15 个候选能力放进当年的问卷[[2]](https://services.google.com/fh/files/misc/2025_state_of_ai_assisted_software_development.pdf)；最后进入模型的是七项，它们放大 AI 对吞吐量、代码质量、团队和组织绩效等结果的影响[[2]](https://services.google.com/fh/files/misc/2025_state_of_ai_assisted_software_development.pdf)。七项能力是[[2]](https://services.google.com/fh/files/misc/2025_state_of_ai_assisted_software_development.pdf)：

1. 清晰并传达到位的 AI 立场；
2. 小批量工作；
3. AI 可访问的内部数据；
4. 高质量的内部平台；
5. 健康的数据生态；
6. 以用户为中心；
7. 扎实的版本控制实践。

把七项能力和本书的篇目对照，可以看出它们几乎都是 SRE 原本就在做的事（推论）：

| DORA 的能力 | SRE 里对应的做法 | 本书篇目 |
|---|---|---|
| 清晰的 AI 立场 | 写明哪些动作可以交给 Agent、哪些要签字 | SRE-25 |
| 小批量工作 | 小步变更、灰度、可回滚 | SRE-09 |
| AI 可访问的内部数据 | 可检索的 Runbook、复盘和拓扑 | SRE-08、SRE-25 |
| 高质量的内部平台 | 平台工程、黄金路径 | SRE-20 |
| 健康的数据生态 | 可观测数据的口径、保留和成本 | SRE-05、SRE-21 |
| 以用户为中心 | SLO 从用户旅程出发 | SRE-02 |
| 扎实的版本控制 | 一切即代码、GitOps | SRE-20 |

![DORA 的七项能力，几乎都是 SRE 原本在做的事](assets/26-next-decade/fig-10.svg)

### 8.3 平台已经是多数组织的地基

DORA 2025 的数据里，90% 的组织已经采用了平台工程，报告把高质量的内部平台称为 AI 成功的必要地基[[2]](https://services.google.com/fh/files/misc/2025_state_of_ai_assisted_software_development.pdf)。SRE-20 讲过平台工程的做法：把安全、合规和可靠性的约束做进黄金路径，让正确的做法成为最省事的做法。

Agent 在平台上运行时，平台的约束就是 Agent 的约束（推论）。平台有策略即代码，Agent 的变更就会被同样的策略拦住；平台没有，Agent 就会把原来靠人自觉守住的规矩一起绕过去。

### 8.4 有价值的工作和组织结构

DORA 2025 还给了一个正面的机制：AI 采用水平越高，人花在有价值的工作上的时间越多；有价值工作占比越高的人，工作自豪感越强[[2]](https://services.google.com/fh/files/misc/2025_state_of_ai_assisted_software_development.pdf)。这和 SRE 的 50% 上限说的是同一件事：把 toil 交出去，人去做有持久价值的工程。

组织结构也会影响 AI 的收益。康威定律认为系统设计会镜像组织的沟通结构，2026 年的一项研究在多个微服务项目里检验了团队和服务之间的这种对应[[21]](https://arxiv.org/pdf/2606.16725)（研究的结论细节本文没有展开）。对 SRE 来说，读法是（推论）：Agent 的权限边界最好和团队的服务边界一致，一个 Agent 跨越几个团队的服务操作，出了问题时找不到一个能拍板的人。

最后是两条文化上的地基。错误预算让产品团队和 SRE 团队基于 SLO 共同定义每个季度能容忍多少不可靠[[22]](https://sre.google/sre-book/embracing-risk/)，AI 带来的变更速度同样受这本预算约束。无责复盘关注事件的促成因素，不指责个人或团队[[23]](https://sre.google/sre-book/postmortem-culture/)；Cook 也提醒过，后见之明会让事后对人的表现的评估产生偏差[[17]](https://how.complexsystems.fail/)。Agent 参与的事故也按同样的方式复盘，问的是机制为什么让这一步发生，不是「AI 犯了错」或「签字的人没看」。

AI 的收益不来自工具本身，来自组织原本的地基，而这些地基大多是 SRE 原本就在做的事。地基打好了，还有一件事是 AI 改变不了的：复杂系统会坏，而且会以新的方式坏。

## 第 9 章 · 复杂系统还会以新的方式坏

### 9.1 复杂系统总是带着缺陷运行

Richard Cook 1998 年的短文《复杂系统是怎样失效的》第一条就说，复杂系统本质上是危险的系统[[17]](https://how.complexsystems.fail/)。文中的另一条说，灾难需要多个小故障同时出现：每一个都是必要条件，只有它们的组合才足以导致失效[[17]](https://how.complexsystems.fail/)。

同一篇文章还有几条和本篇直接相关[[17]](https://how.complexsystems.fail/)：复杂系统总是以降级模式运行，能运转是因为冗余多、人能让它运转；一线的操作者有双重角色，既是生产者，也是失效的防御者；安全是系统的涌现属性，不在某个人、某台设备或某个部门身上。

SRE-04 和 SRE-08 都用过这几条。在 AI 时代重读，它们说明了一件事（推论）：加入 Agent 以后，系统里多了一类组件，也多了一类潜在的缺陷。Agent 的一次误判不会单独造成事故，但它可能是那个组合里的一个小故障，和过期的 Runbook、过宽的权限、没人看的签字凑在一起。

### 9.2 变更仍是头号故障源

SRE 书导言说，大约 70% 的故障由线上系统的变更引起[[1]](https://sre.google/sre-book/introduction/)。Agent 执行的处置、自动生成的配置、AI 写的代码，都是变更。第 4 章说写的速度上去了，第 3 章说交付的不稳定性在 DORA 2024 的估计里随采用上升；两者放在一起，变更管理的分量只会更重（推论）。SRE-09 讲的灰度、回滚和冻结，对 Agent 发起的变更同样适用。

Cook 还有一条几乎是为 AI 时代写的：变更会引入新的失效形式[[17]](https://how.complexsystems.fail/)。可靠的系统里显性事故少，这会鼓励人们引入新技术，去减少那些后果轻但频繁的故障；而这些变更可能制造新的、低频但后果严重的失效机会[[17]](https://how.complexsystems.fail/)。用 Agent 消掉日常的小故障，正是这种变更（推论）：日常的告警少了，新的失效方式可能更罕见、更严重，也更难被一线的人认出来。

### 9.3 模型本身会漂移

AI 时代新加的一类故障源，是模型本身的行为会变。2023 年的一项研究比较了同一个大模型服务在几个月间的两个版本，发现它在多个任务上的行为有明显变化，作者的结论是，应用里要持续评估和监测大模型的行为漂移，尤其是在模型怎样更新并不透明的情况下[[24]](https://arxiv.org/pdf/2307.09009)。

这对 SRE 有一个直接的含义（推论）：Agent 背后的模型是一个依赖，它会在你没有改任何东西的情况下改变行为。SRE-15 讲的依赖治理要扩展到模型上：固定版本、升级前跑评测集、升级后对比关键 Runbook 的执行记录。

### 9.4 简单仍是可靠性的代价

SRE 书讲简洁性的一章开头引用 C.A.R. Hoare 的话说，可靠性的代价是追求极致的简洁[[25]](https://sre.google/sre-book/simplicity/)；结尾又重复了一遍：软件的简洁是可靠性的前提[[25]](https://sre.google/sre-book/simplicity/)。

Agent 让系统更容易变复杂（推论）：写代码和配置的成本下降了，删代码和简化设计的动力不一定跟着上升。每一个新加的 Agent、工具、知识库都是一个要维护的组件。判断要不要加一个 Agent，可以先问 SRE-25 第 2 章的问题：这一步能不能写成固定流程。

### 9.5 先有基线，才谈改进

讲跟踪故障的一章开头说，只有从已知的基线出发、并能跟踪进展，可靠性才可能随时间改进[[26]](https://sre.google/sre-book/tracking-outages/)。这一条对 AI 时代的所有变化都适用：引入 Agent 之前的事故数、恢复时间、评审量、手工排障次数，都要先记下来，否则无法回答 AI 到底带来了什么（建议）。

![复杂系统的老规律，加上 AI 带来的新故障源](assets/26-next-decade/fig-11.svg)

复杂系统失效的老规律在 AI 时代都还成立，AI 又加了新的故障源：模型漂移、变更速度、更容易变复杂。

## 第 10 章 · 下一个十年的度量表：原来的四项，再加四项

### 10.1 原来的度量表加四行

全书一直是四项：目标、现状、差距、闭环。前九章的结论落到度量表上，是在原来的 SLO、错误预算、容灾目标之外，加四行（建议）：

| 行 | 目标（示例） | 现状怎样量 | 差距怎样读 | 闭环 |
|---|---|---|---|---|
| 运维占比 | 运维工作 ≤ 50%，含评审 Agent、签字和接手 | 按周记工时，AI 相关的运维不单列出去 | 连续两个月超过就算差距 | 调整 Agent 范围或补人 |
| 评审负荷 | 人均评审量、等待时长有上限 | 人均评审量、等待时长分位数、只经自动评审的占比 | 评审量上升而合入后的回滚也上升 | 限制变更批量，补评审人，调整自动评审范围 |
| 能力练习 | 每人每季度手工排障、演练、关掉 Agent 走 Runbook | 每人的练习次数和日期 | 有人一个季度没有手工排过障 | 排进下个季度的值班和演练 |
| Agent 掉下来的事 | 交还给人的事都有人接、有记录 | 交还次数、接手时长、接手后的结果 | 交还以后没人接，或接手的人不会处理 | 补 Runbook、补练习、收窄 Agent 范围 |

这四行和 SLO 一样，要有负责的人、度量的口径和复查的周期。

### 10.2 【示意】一张示意的复查表

下面是一个虚构的 8 人 SRE 团队，引入 Agent 一年后的季度复查（全部为示意数字）：

| 行 | 表上的值 |
|---|---|
| 运维占比 | 42%，其中评审 Agent 和签字占 11 个百分点 |
| 评审负荷 | 人均每周 26 个变更，一年前是 14 个；等待评审的中位数从 3 小时升到 9 小时 |
| 只经自动评审 | 低风险变更的 61%，高风险变更为 0 |
| 能力练习 | 8 人里 5 人本季度手工排过障；上一次关掉 Agent 的演练在 4 个月前 |
| Agent 掉下来的事 | 本季度交还 17 次，2 次接手超过 30 分钟 |
| 差距 | 评审等待时长涨到原来的三倍；3 人一个季度没有手工排障 |
| 闭环 | 高风险变更限制批量；下月安排一次关掉 Agent 的演练，3 人各值一次手工班 |

读这张表的方法和读 SLO 一样：运维占比 42% 在 50% 以内，单看这一行是健康的；但评审等待时长从 3 小时到 9 小时，人均评审量从 14 到 26，说明省下来的时间有一部分转成了评审（示意）。3 个人一个季度没有手工排障，是能力上的差距，要在下一次 AI 帮不上忙的事故之前补上。

![十年体检的度量表：原来的四项，加四行](assets/26-next-decade/fig-12.svg)

### 10.3 全书的主线在这里收口

全书从 SRE-01 开始讲的都是这四项。地基篇讲目标怎样定、现状怎样量；韧性篇讲容灾和依赖的目标与差距；云原生篇讲控制器怎样接走闭环；AI 时代的四篇讲 Agent 怎样接走一部分判断，人签字。到这一篇，度量表上多了四行：运维占比、评审负荷、能力练习、Agent 掉下来的事。

执行者从人变成平台和控制器，再变成 Agent 加人签字，每一步都让人的工作往上移一层。四项本身没有变：目标、现状、差距、闭环都还在。下一个十年，SRE 的工作是把目标和口径定好、把执行闭环的机制验证好，并且在机制失效的时候还能自己接住。

## 第 11 章 · 反模式与边界

### 11.1 反模式

- **用使用率当效果**：报表上只有 AI 的使用率和问卷里「觉得更快」的比例。第 3 章的三组证据说明，感受和交付结果可以相反；效果要看交付和可靠性的指标。
- **只记产出，不记评审**：PR 数翻倍记成了成绩，评审人的负荷没有人记。第 4 章那家中型软件企业的评审负荷翻了一倍，这一行要写进度量表。
- **把 AI 相关的运维单列出去**：评审 Agent、签字、维护知识库不算进 50% 的运维上限，运维占比看起来很低，人却越来越忙。
- **新人从第一天起就让 AI 替他排障**：产出看起来不错，能力没有形成。第 5 章的实验里，完全委托的一组最快，测验分也最低一档。
- **演练只演系统，不演人**：演练都开着 Agent，没人知道关掉 Agent 以后关键 Runbook 还有没有人会走。
- **拿 AI 当减人的理由**：省下的时间没有投进工程，被评审和返工吃掉，人数却先减了。亚线性增长靠的是工程投入。
- **不固定模型版本**：Agent 背后的模型升级了，没有评测、没有对比，Runbook 的执行结果悄悄变了。
- **复盘时归咎于「AI 犯错」**：事故里有 Agent 参与时，复盘停在「模型判断错了」，没有问机制为什么让这一步发生。

### 11.2 边界

- **证据大多不是运维场景**：本篇引用的效率和技能研究，场景是写代码、读代码和学一个新库，不是值班排障。把结论搬到 SRE，是推论。
- **样本有限**：技能实验 52 人，认知负荷实验 20 名学生，METR 16 名开发者；2× 指令是一家企业的案例研究，作者自己说明了没有随机分组。
- **问卷是自述**：DORA 和 Stack Overflow 的数字是受访者的回答，口径各不相同，不能直接相加或比较。
- **DORA 2024 的比例不能外推**：第 3 章的线性外推只是示意，原报告给的是每 25% 采用的估计。
- **工具变化快**：2025 年初的工具和 2026 年的工具不同，METR 自己也说明了不能推出近期 AI 不会让人变快。
- **组织差异大**：DORA 的结论本身就是 AI 的效果取决于组织。本篇新加的四行是建议，具体目标值要按团队自己的基线定。

## 第 12 章 · Runbook：给团队做一次十年体检

每季度做一次，按四项逐项打勾。每一项都写了判定标准。

### 12.1 没变的约定

- [ ] **运维占比有数**：判定：按周记工时，运维工作不超过 50%；评审 Agent、签字、接手 Agent 交还的事计入运维。
- [ ] **toil 在下降**：判定：每季度列出最大的三项 toil，和上季度比，至少一项在减少。
- [ ] **工程时间有产出**：判定：省下的时间有对应的工程项目，项目有交付记录。
- [ ] **人数增长低于系统增长**：判定：同期服务规模和团队人数的增长率都有记录，前者高于后者。

### 12.2 信任与交付

- [ ] **效果按交付指标看**：判定：AI 的效果用变更频率、变更失败率、恢复时间和错误预算消耗衡量，不用使用率和问卷。
- [ ] **有引入前的基线**：判定：引入 AI 或 Agent 之前至少一个季度的事故数、恢复时间、评审量有记录。
- [ ] **几乎对的输出有人核**：判定：AI 生成的变更在进入生产前有人读过，或有明确的自动校验，二者都没有的不合入。

### 12.3 评审负荷

- [ ] **评审量有上限**：判定：人均每周评审量和等待时长的分位数有记录，有上限，超过时触发调整。
- [ ] **自动评审的范围写清楚**：判定：哪些风险等级的变更可以只经自动评审，写成规则；高风险变更必须有人看。
- [ ] **评审漏掉的有记录**：判定：合入后被回滚或引发事故的变更，能追溯到当时的评审方式。
- [ ] **签字次数有上限**：判定：每班的签字次数有记录，超过上限时收窄 Agent 范围，不是让人多签。

### 12.4 能力练习

- [ ] **每人每季度手工排障**：判定：每人至少一次不借助 AI 完成一次排障或复盘时间线。
- [ ] **关掉 Agent 走一遍**：判定：每季度至少一次演练在关掉 Agent 的情况下执行关键 Runbook，记录用时和卡住的地方。
- [ ] **新人有练习的地方**：判定：新人上手计划里有逆向工程一个服务和 Wheel of Misfortune，AI 只回答概念问题。
- [ ] **AI 的使用规则写下来**：判定：团队有成文的 AI 立场：哪些工作可以交给 AI，哪些要人做，新人练习时怎样用。

### 12.5 地基与故障源

- [ ] **七项能力逐项自查**：判定：按 DORA 的七项能力逐项写出团队现状和最大的一处差距。
- [ ] **平台约束覆盖 Agent**：判定：Agent 发起的变更经过和人一样的策略检查、灰度和回滚。
- [ ] **Agent 边界和团队边界一致**：判定：每个 Agent 能操作的服务属于同一个负责团队，出事时有一个能拍板的人。
- [ ] **模型版本固定**：判定：Agent 用的模型版本固定，升级前跑评测集，升级后对比关键 Runbook 的执行记录。
- [ ] **复盘覆盖 Agent**：判定：Agent 参与的事故按无责复盘处理，行动项落在机制上。

## 延伸阅读

- 📎 [SRE-01｜地基｜SRE 是怎么来的：运维、DevOps 到 SRE 的分工演进](./01-history.md)：50% 上限和团队构成的来历
- 📎 [SRE-02｜地基｜可靠性从写下目标开始：SLI、SLO 与错误预算的算术](./02-slo-math.md)：目标怎样写下来
- 📎 [SRE-04｜地基｜排障靠方法：USE/RED、性能分析与根因定位](./04-troubleshooting.md)：排障可以教的部分
- 📎 [SRE-06｜地基｜告警与值班：燃烧率告警、降噪与可持续 on-call](./06-alerting-oncall.md)：值班负荷的上限
- 📎 [SRE-09｜地基｜变更是头号故障源：发布、灰度、回滚与冻结](./09-change-management.md)：评审和变更的闸
- 📎 [SRE-16｜韧性｜演练与混沌工程：从 game day 到持续验证](./16-chaos-drills.md)：DiRT、game day 和 Wheel of Misfortune
- 📎 [SRE-17｜韧性｜可靠性度量：目标、现状、差距，口径与粒度](./17-reliability-metrics.md)：度量的口径和粒度
- 📎 [SRE-20｜云原生｜一切即代码：IaC、GitOps、策略即代码与平台工程](./20-everything-as-code.md)：平台工程和黄金路径
- 📎 [SRE-24｜AI 时代｜从 AIOps 到 Agent：异常检测、根因定位、自动修复的真实水平](./24-aiops-to-agents.md)：能力的真实水平和人与自动化
- 📎 [SRE-25｜AI 时代｜Runbook 变成可执行知识：知识库、上下文工程、人签字与证据闭环](./25-executable-runbooks.md)：Agent 执行层的设计
- 📎 系列外：[LLM-06｜场景｜LLM 在运维与容灾中的落地：SRE 实战地图](https://zyaochen.github.io/llm-atlas/06-llm-for-sre/)：运维 Agent 的场景地图和自主等级
- 📎 系列外：[GPU-20｜集群｜可靠性与可观测：故障、静默错误与 checkpoint](https://zyaochen.github.io/zero-to-gpu/20-reliability/)：AI 基础设施本身的故障模式

## 已知局限与修订记录

1. **效率和技能研究大多是 2025–2026 年的预印本**：未经同行评审的居多，场景是编程和学习，不是运维。
2. **意大利禁用 ChatGPT 的研究是综述转述**：原始论文本文没有核对。
3. **2× 指令是单一企业的案例**：作者说明了吞吐只是生产率的代理，且没有随机分组。
4. **新加的四行和示意复查表是建议**：数字全部虚构，只说明读法。
5. **没有覆盖的部分**：SRE 的职级和薪酬、招聘面试怎样调整、AI 对就业的宏观影响。

修订记录：2026-11-29 初版。

## 参考文献

按正文首次引用顺序编号，资料核对于 2026 年 11 月。

[1] Ben Treynor Sloss. Introduction. Site Reliability Engineering, 2016 [https://sre.google/sre-book/introduction/](https://sre.google/sre-book/introduction/)

[2] DORA. State of AI-assisted Software Development 2025 [https://services.google.com/fh/files/misc/2025_state_of_ai_assisted_software_development.pdf](https://services.google.com/fh/files/misc/2025_state_of_ai_assisted_software_development.pdf)

[3] Stack Overflow. 2025 Developer Survey [https://survey.stackoverflow.co/2025](https://survey.stackoverflow.co/2025)

[4] Hao He, Shyam Agarwal, Yegor Denisov-Blanch, Pavel Azaletskiy, Sanmi Koyejo, Bogdan Vasilescu. AI Writes Faster Than Humans Can Review: A Longitudinal Study of an Enterprise "2×" Mandate. arXiv:2607.01904, 2026 [https://arxiv.org/pdf/2607.01904](https://arxiv.org/pdf/2607.01904)

[5] Judy Hanwen Shen, Alex Tamkin. How AI Impacts Skill Formation. arXiv:2601.20245, 2026 [https://arxiv.org/html/2601.20245](https://arxiv.org/html/2601.20245)

[6] Vivek Rau. Eliminating Toil. Site Reliability Engineering, Ch.5, 2016 [https://sre.google/sre-book/eliminating-toil/](https://sre.google/sre-book/eliminating-toil/)

[7] Dave Helstroom, Trisha Weir, Evan Leonard, Kurt Delimon. Software Engineering in SRE. Site Reliability Engineering, Ch.18, 2016 [https://sre.google/sre-book/software-engineering-in-sre/](https://sre.google/sre-book/software-engineering-in-sre/)

[8] Benjamin Lutch. Conclusion. Site Reliability Engineering, Ch.34, 2016 [https://sre.google/sre-book/conclusion/](https://sre.google/sre-book/conclusion/)

[9] Andrea Spadaccini. Being On-Call. Site Reliability Engineering, Ch.11, 2016 [https://sre.google/sre-book/being-on-call/](https://sre.google/sre-book/being-on-call/)

[10] Stack Overflow. 2025 Developer Survey for leaders: AI adoption [https://stackoverflow.co/internal/resources/2025-stack-overflow-developer-survey-for-leaders/ai-adoption/](https://stackoverflow.co/internal/resources/2025-stack-overflow-developer-survey-for-leaders/ai-adoption/)

[11] Joel Becker et al. (METR). Measuring the Impact of Early-2025 AI on Experienced Open-Source Developer Productivity. arXiv:2507.09089, 2025 [https://arxiv.org/pdf/2507.09089](https://arxiv.org/pdf/2507.09089)

[12] Sadia Afroz, Zixuan Feng, Tyler Menezes et al. The Fast and Spurious: Developer Productivity with GenAI. FSE 2026 Companion, arXiv:2510.24265 [https://arxiv.org/html/2510.24265v2](https://arxiv.org/html/2510.24265v2)

[13] Maryangela White et al. Feeling Easier, Working Harder: Cognitive Load in AI-Assisted Code Comprehension. arXiv:2611.12019, 2026 [https://arxiv.org/pdf/2611.12019](https://arxiv.org/pdf/2611.12019)

[14] Adam Alami, Elda Paja, Abhishek Tiwari. The Psychological Costs of Artificial Intelligence Adoption in Software Engineering. arXiv:2609.03456, 2026 [https://arxiv.org/pdf/2609.03456](https://arxiv.org/pdf/2609.03456)

[15] R. Maria del Rio-Chanona, Ekkehard Ernst, Rossana Merola, Daniel Samaan, Ole Teutloff. AI and jobs. A review of theory, estimates, and evidence. arXiv:2509.15265, 2025 [https://arxiv.org/html/2509.15265v1](https://arxiv.org/html/2509.15265v1)

[16] Chris Jones. Effective Troubleshooting. Site Reliability Engineering, Ch.12, 2016 [https://sre.google/sre-book/effective-troubleshooting/](https://sre.google/sre-book/effective-troubleshooting/)

[17] Richard I. Cook. How Complex Systems Fail. Cognitive Technologies Laboratory, University of Chicago, 1998 [https://how.complexsystems.fail/](https://how.complexsystems.fail/)

[18] Andrew Widdowson. Accelerating SREs to On-Call and Beyond. Site Reliability Engineering, Ch.28, 2016 [https://sre.google/sre-book/accelerating-sre-on-call/](https://sre.google/sre-book/accelerating-sre-on-call/)

[19] Acacio Cruz, Ashish Bhambhani. The Evolving SRE Engagement Model. Site Reliability Engineering, Ch.32, 2016 [https://sre.google/sre-book/evolving-sre-engagement-model/](https://sre.google/sre-book/evolving-sre-engagement-model/)

[20] Rob Ewaschuk. Monitoring Distributed Systems. Site Reliability Engineering, Ch.6, 2016 [https://sre.google/sre-book/monitoring-distributed-systems/](https://sre.google/sre-book/monitoring-distributed-systems/)

[21] Xiaozhou Li, Andrea Janes. Organizational Cohesion in Microservice Architectures: A Multi-Project Empirical Study. arXiv:2606.16725, 2026 [https://arxiv.org/pdf/2606.16725](https://arxiv.org/pdf/2606.16725)

[22] Marc Alvidrez. Embracing Risk. Site Reliability Engineering, Ch.3, 2016 [https://sre.google/sre-book/embracing-risk/](https://sre.google/sre-book/embracing-risk/)

[23] John Lunney, Sue Lueder. Postmortem Culture: Learning from Failure. Site Reliability Engineering, Ch.15, 2016 [https://sre.google/sre-book/postmortem-culture/](https://sre.google/sre-book/postmortem-culture/)

[24] Lingjiao Chen, Matei Zaharia, James Zou. How is ChatGPT's behavior changing over time? arXiv:2307.09009, 2023 [https://arxiv.org/pdf/2307.09009](https://arxiv.org/pdf/2307.09009)

[25] Max Luebbe. Simplicity. Site Reliability Engineering, Ch.9, 2016 [https://sre.google/sre-book/simplicity/](https://sre.google/sre-book/simplicity/)

[26] Gabe Krabbe. Tracking Outages. Site Reliability Engineering, Ch.16, 2016 [https://sre.google/sre-book/tracking-outages/](https://sre.google/sre-book/tracking-outages/)

---

上一篇：[SRE-25｜AI 时代｜Runbook 变成可执行知识：知识库、上下文工程、人签字与证据闭环](./25-executable-runbooks.md) · [目录](./README.md) · 下一篇：[SRE-29｜AI 时代｜Agent 运维闭环工程：分级权限护栏、可逆回滚、离线评测与防共振熔断](./29-agent-closed-loop-ops.md)
