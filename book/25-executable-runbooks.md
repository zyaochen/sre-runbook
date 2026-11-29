# SRE-25｜AI 时代｜Runbook 变成可执行知识：知识库、上下文工程、人签字与证据闭环

> **一句话**：Runbook 本来是写给值班的人看的，目的是让人在压力下少想；交给 Agent 执行以后，它变成了一份可执行的知识，账还是同一本：目标是 Runbook 覆盖哪些场景、执行完应该是什么结果，现状是每次执行留下的记录，差距是失败和人工接管，闭环是改 Runbook。能写成代码的步骤用固定流程执行，只把需要判断的地方交给 Agent；知识库按需检索，不把全部 Runbook 塞进上下文；工具的参数怎样设计，决定 Agent 出错的概率；Agent 的权限要比值班的人小，没有授权的调用默认拒绝；Runbook、告警和日志里的文本都要当作不可信输入；人签字要签具体的效果，签字的次数要有上限；每一步都留下第三方可查的记录，Runbook 和签字流程都要演练。执行闭环的从人变成平台和控制器，再变成 Agent 加人签字，全书的主线到这里走完。
>
> 🎯 **这篇文档解决什么问题**：把 Runbook 交给 Agent 执行时常见的情形是：整个处置流程都交给 Agent 自由发挥，一条固定的重启步骤也要它推理一遍；几百份 Runbook 全部塞进上下文，关键的那一步夹在中间被漏掉；工具用相对路径，Agent 换了目录就操作错了对象；Agent 用值班负责人的账号执行，能动的范围比任何一个人都大；告警描述里夹了一段文字，Agent 照着做了；审批卡片上写的是 Agent 自己的转述，签字的人批准的和实际执行的不是一回事；一天要签几十次，签到后来谁也不看；出了事想查 Agent 当时看到了什么、谁批准的，没有记录。这篇按 Runbook 从文档变成可执行知识的顺序，讲结构怎样选、知识怎样进上下文、工具和权限怎样设计、不可信输入怎样处理、签字签什么、证据怎样留，最后给出把一份 Runbook 交给 Agent 之前的清单。
>
> 使用方式：第 1 章讲 Runbook 在账上的位置；第 2 章讲先选固定流程还是 Agent；第 3–4 章讲知识库、上下文和工具；第 5–6 章讲权限和不可信输入；第 7 章讲签字；第 8 章讲证据；第 9 章讲演练；第 10 章列成账。AIOps 能力的真实水平、人和自动化之间的四个问题见 SRE-24；运维 Agent 的场景地图、自主等级和参考架构见 LLM 系列的 LLM-06。要评审一份交给 Agent 的 Runbook，直接翻第 12 章的清单。文中公开数据核对于 2026 年 11 月。

## 导读 · 先给结论

- **Runbook 本来就是为了让人在压力下少想**。Google SRE 书说，事先想清楚并记进 playbook 的最佳做法，和临场发挥相比，MTTR 大约改善 3 倍[[1]](https://sre.google/sre-book/introduction/)。
- **Runbook 最常见的问题是缺东西**。一项内部研究里，排障指南最常见的问题是缺信息（32.24%）、链接失效（13.32%）和步骤错误（11.21%）[[2]](https://arxiv.org/pdf/2607.13035)。交给 Agent 执行以后，这些问题不会自己消失。
- **能写成代码的步骤，不交给 Agent**。Anthropic 区分了两类系统：固定流程按预先写好的代码路径编排模型和工具，Agent 由模型自己决定流程和工具[[3]](https://www.anthropic.com/research/building-effective-agents)。许多应用用一次带检索的模型调用就够了[[3]](https://www.anthropic.com/research/building-effective-agents)。
- **上下文越长越容易漏**。相关信息放在长上下文的中间时，GPT-3.5-Turbo 的多文档问答表现可以下降 20% 以上，最坏时比不给任何文档还差[[4]](https://arxiv.org/pdf/2307.03172)。
- **工具的参数决定出错率**。Anthropic 的编码 Agent 用相对路径时会出错，改成必须用绝对路径后就没再出错[[3]](https://www.anthropic.com/research/building-effective-agents)。
- **Agent 的权限要比人小**。OWASP 把「过度代理」的根因归为三类：功能过多、权限过多、自主过多[[5]](https://owasp.github.io/www-project-top-10-for-large-language-model-applications/assets/PDF/OWASP-Top-10-for-LLMs-v2025.pdf)。
- **告警和日志里的文本是不可信输入**。Anthropic 在浏览器场景下把提示注入的攻击成功率压到约 1%，并说明这仍是实在的风险，没有哪个浏览器 Agent 能免疫[[6]](https://www.anthropic.com/research/prompt-injection-defenses)。
- **签字要签具体的效果**。一项 2026 年的研究里，审批卡片由可信组件按实际要执行的调用生成，伪造叙述攻击的成功率从 0.54 降到 0.03[[7]](https://arxiv.org/pdf/2610.21063)。
- **审批要留下第三方可查的记录**。同一研究审计了十个 Agent 运行时，按作者对接口的阅读，没有一个产生第三方可验证的审批记录[[7]](https://arxiv.org/pdf/2610.21063)。

SRE-24 讲了 AIOps 和 Agent 在发现、定位、修复三件事上的真实水平，以及人和自动化之间的四个问题。那一篇的结论是，Agent 能做的事在增加，但错误代价、挡错机制和人的位置要一起记进账里。这一篇往下走一层：Agent 实际执行处置时，执行的是 Runbook。Runbook 怎样从一份给人读的文档，变成 Agent 能执行、人能签字、事后能查的知识，是本篇要讲的事。

## 第 1 章 · Runbook 本来就是让人在压力下少想

### 1.1 playbook 让 MTTR 改善约 3 倍

Google SRE 书在导言里给了一个经验数字：人必须参与处理的时候，事先想清楚、把最佳做法记进 playbook，和「临场发挥」相比，MTTR 大约改善 3 倍[[1]](https://sre.google/sre-book/introduction/)。紧接着的一句是：全能英雄式的值班工程师也能把活干完，但手里有 playbook、练过的值班工程师干得好得多[[1]](https://sre.google/sre-book/introduction/)。

Runbook 和 playbook 在这本书里是同一类东西：按告警或场景组织的处置步骤（本文按同义处理）。它在值班流程里的位置也很具体。SRE 书讲排障时举的例子是：告警系统自动开了一个缺陷单，里面带着黑盒探测最近的结果和这条告警对应的 playbook 条目的链接，然后分派给值班的人[[8]](https://sre.google/sre-book/effective-troubleshooting/)。值班的人拿到告警，第一步就是打开这份 playbook。

值班的时间是有限的。SRE 书估计，处理一次值班事故，包括根因分析、修复和写复盘、修 bug 这些后续工作，平均要 6 小时[[9]](https://sre.google/sre-book/being-on-call/)，所以一个 12 小时的班最多处理 2 次事故[[9]](https://sre.google/sre-book/being-on-call/)。Runbook 省下的是这 6 小时里想「下一步该做什么」的时间。

### 1.2 Runbook 在账上的位置

按全书的账来看，Runbook 是「闭环」那一栏写下来的规则：哪个告警触发，先看什么、做什么、做到什么程度算恢复、什么时候升级（推论）。它把目标、现状、差距、闭环里最后一步变成了可以照着做的步骤。

这也决定了评审一份 Runbook 的标准。它要回答四个问题（建议）：

| 账的栏目 | Runbook 要回答的问题 |
|---|---|
| 目标 | 覆盖哪些告警或场景；执行完以后，哪个指标回到什么范围算恢复 |
| 现状 | 每次被执行的记录：谁执行、用了多久、走到了哪一步 |
| 差距 | 哪几步经常失败、经常被跳过、经常需要升级 |
| 闭环 | 谁负责根据执行记录改 Runbook，多久改一次 |

![Runbook 是账上闭环一栏写下来的规则](assets/25-executable-runbooks/fig-01.svg)

### 1.3 Runbook 最常见的问题是缺东西

FixItFlow 论文引用的数字说明了 Runbook 的规模和质量问题：仅 Microsoft 的工程师就维护着超过 50,000 份排障指南（TSG），每月有超过 60,000 名从业者使用[[2]](https://arxiv.org/pdf/2607.13035)。一项内部研究发现，这些指南最常见的问题是缺信息（32.24%）、链接失效（13.32%）和步骤错误（11.21%），三项合计超过用户对指南质量投诉的一半[[2]](https://arxiv.org/pdf/2607.13035)，即 56.77%（本文推算）。

这三类问题交给 Agent 以后的样子各不相同（推论）。缺信息，人会去问同事或者翻历史事故，Agent 会用它能找到的东西补上，补得对不对没人知道。链接失效，人看到 404 会停下，Agent 可能换一个看起来相近的文档继续。步骤错误，人照着做会发现结果不对，Agent 照着做也会，但它可能接着「修正」下去，偏得更远。

所以把 Runbook 交给 Agent 之前，要先把这三类问题修掉；而修掉它们的办法，正是把 Runbook 从文档变成可执行、可测试的知识。后面八章按这个顺序展开：结构（第 2 章）、知识和上下文（第 3 章）、工具（第 4 章）、权限（第 5 章）、不可信输入（第 6 章）、签字（第 7 章）、证据（第 8 章）、演练（第 9 章）。

Runbook 让值班的人在压力下少想，MTTR 因此改善约 3 倍；它在账上是闭环那一栏写下来的规则，最常见的问题是缺信息、链接失效和步骤错误。下一章讲交给 Agent 时的第一个决定：哪些步骤用固定流程，哪些交给 Agent。

## 第 2 章 · 能写成代码的步骤，不交给 Agent

### 2.1 固定流程和 Agent 是两种结构

Anthropic 2024 年的《Building effective agents》把这类系统统称为 agentic 系统，再在架构上区分两种：固定流程（workflow）按预先定义的代码路径编排模型和工具；Agent 则由模型自己动态决定流程和工具的使用[[3]](https://www.anthropic.com/research/building-effective-agents)。Agent 在任务明确以后自己规划、自己执行，必要时回来找人要信息或判断[[3]](https://www.anthropic.com/research/building-effective-agents)；执行过程中，每一步都要从环境里拿到「真实反馈」，比如工具调用的结果或代码执行的结果，来评估进度[[3]](https://www.anthropic.com/research/building-effective-agents)。

两种结构的代价不同。文章说，agentic 系统常常用更高的延迟和成本换更好的任务表现，要想清楚这个交换什么时候值得[[3]](https://www.anthropic.com/research/building-effective-agents)；对许多应用来说，用检索和上下文示例优化一次模型调用通常就够了[[3]](https://www.anthropic.com/research/building-effective-agents)。它给的建议是：从简单的提示开始，用全面的评估去优化，只有更简单的方案达不到要求时，才加上多步的 agentic 系统[[3]](https://www.anthropic.com/research/building-effective-agents)。

### 2.2 固定流程的三种形状

文章列了几种常见的固定流程，放到 Runbook 上都有对应（推论）：

| 形状 | 原文的定义 | Runbook 里的对应 |
|---|---|---|
| 链式（prompt chaining） | 把任务拆成一串步骤，每次模型调用处理上一次的输出，中间可以加程序检查[[3]](https://www.anthropic.com/research/building-effective-agents) | 按顺序执行的处置步骤，每一步之后检查指标是否符合预期 |
| 路由（routing） | 对输入分类，交给专门的后续任务[[3]](https://www.anthropic.com/research/building-effective-agents) | 按告警类型选 Runbook |
| 并行（parallelization） | 模型同时处理任务，输出由程序聚合，有分片和投票两种[[3]](https://www.anthropic.com/research/building-effective-agents) | 同时查几个依赖的状态；几次独立判断投票决定是否升级 |

这张表里，模型做的是分类、总结、判断，执行步骤的是代码。一份 Runbook 里能写成代码的步骤，比如重启某个服务、扩容到某个副本数、切换某个开关，应该直接写成代码，由固定流程调用；只有需要判断的地方，比如「看这几个指标，判断是哪种情况」，才交给模型（建议）。

### 2.3 步骤越多，每一步的错误越要早拦

为什么要在步骤之间加检查，可以算一下（示意，本文推算）。假设一份 Runbook 有 $`k`$ 步，每一步独立地有 $`p`$ 的概率出错，全程不出错的概率是 $`(1-p)^k`$：

| 每步出错率 $`p`$ | 5 步 | 10 步 | 20 步 |
|---|---|---|---|
| 1% | 95.1% | 90.4% | 81.8% |
| 2% | 90.4% | 81.7% | 66.8% |
| 5% | 77.4% | 59.9% | 35.8% |

![步骤越多，全程不出错的概率掉得越快](assets/25-executable-runbooks/fig-02.svg)

每步 2% 的出错率看起来不高，20 步下来全程不出错的概率只有 66.8%。这个算例假设各步独立，实际中各步的错误往往相关，这些数只能当作量级来读（推论）。两个办法能把它拉回来：一是把能写成代码的步骤从模型手里拿走，让它们的出错率接近 0；二是在步骤之间加程序检查，错误在下一步之前就被拦住，链式流程本来就允许这样做[[3]](https://www.anthropic.com/research/building-effective-agents)。

### 2.4 Agent 要有停止条件

真正交给 Agent 的部分，也要有边界。文章说，Agent 的任务通常在完成时结束，但常见的做法是加上停止条件，比如最大迭代次数，以保持控制[[3]](https://www.anthropic.com/research/building-effective-agents)。文章还总结了 Agent 最有价值的任务的特征：既要对话又要行动，有清楚的成功标准，能形成反馈循环，并且有有意义的人类监督[[3]](https://www.anthropic.com/research/building-effective-agents)。

放到 Runbook 上（建议）：交给 Agent 的那一段，要写明成功标准（哪个指标回到什么范围）、最大尝试次数或时长、超出以后交给谁。没有停止条件的 Agent，在一个它解决不了的问题上会一直试下去，每一次尝试都是一次对生产的操作。

能写成代码的步骤用固定流程执行，只把需要判断的地方交给 Agent，步骤之间加检查，Agent 那一段写明成功标准和停止条件。下一章讲 Agent 做判断时依据的东西：知识库和上下文。

## 第 3 章 · 知识库按需检索，上下文越长越容易漏

### 3.1 检索增强：模型的知识分成两部分

Agent 做判断时依据的知识有两个来源：模型训练时记住的，和执行时放进上下文的。2020 年的 RAG 论文把这两部分叫作参数记忆和非参数记忆，检索增强生成就是把两者组合起来生成[[10]](https://arxiv.org/pdf/2005.11401)。论文里，参数记忆是一个预训练的 seq2seq 模型，非参数记忆是维基百科的稠密向量索引，用一个预训练的神经检索器访问[[10]](https://arxiv.org/pdf/2005.11401)；这样组合的模型在三个开放域问答任务上取得了当时最好的结果[[10]](https://arxiv.org/pdf/2005.11401)。

Runbook 属于非参数记忆。模型训练时没见过某个团队的 Runbook，也不知道哪个服务上周改了配置；这些知识只能在执行时检索出来、放进上下文。所以「Agent 知道怎么处理这个告警」，准确的说法是：检索那一步找到了对的 Runbook，并且把它放进了上下文里模型能用上的位置（推论）。

### 3.2 上下文工程：放什么进去

Anthropic 2025 年把这件事叫作上下文工程：从不断变化的全部可能信息里，挑出放进有限上下文窗口的内容[[11]](https://www.anthropic.com/research/effective-context-engineering-for-ai-agents)。好的上下文工程，是找到最小的一组高信号 token，使期望结果出现的可能性最大[[11]](https://www.anthropic.com/research/effective-context-engineering-for-ai-agents)。

上下文有限，不只是因为窗口有长度上限。文章引用了大海捞针类基准发现的「上下文腐烂」：上下文里的 token 越多，模型准确回忆其中信息的能力越低[[11]](https://www.anthropic.com/research/effective-context-engineering-for-ai-agents)。它不是一个硬悬崖，而是一个梯度：模型在长上下文里仍然很有能力，但信息检索和长程推理的精度比短上下文时低[[11]](https://www.anthropic.com/research/effective-context-engineering-for-ai-agents)。

这对 Runbook 的含义可以算一个量级（示意，本文推算）。一个团队有 500 份 Runbook，平均每份 3,000 个 token，全部加起来是 1,500,000 个 token，是一个 200,000 token 上下文窗口的 7.5 倍，放不进去。按需检索最相关的 5 份，是 15,000 个 token，占上下文的 7.5%。即使将来窗口大到能放下全部，按上面的梯度，放进去的越多，关键的那一步越可能被漏掉。

### 3.3 中间的信息最容易被漏掉

Liu 等人 2023 年的《Lost in the Middle》量化了「位置」的影响。他们发现，相关信息出现在输入上下文的开头或结尾时，模型的表现通常最好；相关信息在中间时，表现明显下降[[4]](https://arxiv.org/pdf/2307.03172)。以 GPT-3.5-Turbo 为例，多文档问答的表现可以下降 20% 以上；最坏情况下，给 20 篇或 30 篇文档时的表现，比不给任何文档、只靠模型自己记住的知识（闭卷，56.1%）还要低[[4]](https://arxiv.org/pdf/2307.03172)。这条 U 形曲线只在足够大的模型上出现，7B 的 Llama-2 只表现出偏向末尾的倾向，13B 和 70B 才是 U 形[[4]](https://arxiv.org/pdf/2307.03172)。

![相关信息放在中间时，给了文档可能比不给还差](assets/25-executable-runbooks/fig-03.svg)

这个结果给 Runbook 检索一条直接的要求（推论）：检索回来的东西不是越多越好。多塞进去的几份不相关的 Runbook，会把真正相关的那一份挤到中间。检索的质量要按「对的 Runbook 排在第几、上下文里一共放了几份」来评估，而不是按「召回了多少份」。

数据也是一样。SRE-24 讲过，一次微服务故障前后半小时的遥测数据约 2 GB，远超当前模型的上下文，系统只能先抽取候选证据，再在抽取结果上推理[[12]](https://arxiv.org/pdf/2607.13548)。Runbook 里「查看以下指标」这样的步骤，交给 Agent 时要写明查哪几个指标、哪个时间窗口、怎样聚合，让它取回来的是几行数字，而不是整段原始数据（建议）。

### 3.4 按需加载，长任务要压缩

上下文工程文章介绍了一种按需（just in time）的做法：不预先处理全部相关数据，Agent 只保留轻量的标识符，比如文件路径、保存好的查询、网页链接，执行时再用工具把数据动态加载进上下文[[11]](https://www.anthropic.com/research/effective-context-engineering-for-ai-agents)。文章说这和人的认知方式一致：人不会记住全部资料，而是靠文件系统、收件箱、书签这类外部的组织和索引系统，按需取回信息[[11]](https://www.anthropic.com/research/effective-context-engineering-for-ai-agents)。

放到 Runbook 上（建议）：每份 Runbook 的头部写清楚它适用的告警和场景，供检索和路由用；正文里引用的仪表盘、查询、配置，写成可以直接调用的标识符，而不是截图或描述；Agent 执行到哪一步，才加载那一步需要的数据。

处置时间长的事故，对话会越来越长。文章介绍的压缩（compaction）是：对话接近上下文上限时，把内容总结一遍，用总结重新开一个上下文窗口[[11]](https://www.anthropic.com/research/effective-context-engineering-for-ai-agents)。压缩会丢信息，丢的可能恰好是后面要用的那一条（推论）。所以 Runbook 执行的关键状态，比如已经执行过哪几步、每一步的结果、谁批准过什么，不能只存在对话里，要写进外部的执行记录，这也是第 8 章要讲的证据。

Runbook 是模型训练时没见过的知识，只能检索后放进上下文；上下文越长越容易漏，中间的最容易漏，所以检索要少而准，数据按需加载，执行状态写在对话之外。下一章讲 Agent 执行步骤时用的东西：工具。

## 第 4 章 · 工具的参数设计决定出错率

### 4.1 工具就是 Runbook 的步骤

Agent 执行 Runbook，靠的是调用工具：查指标是一个工具，重启服务是一个工具，切换开关是一个工具。Runbook 里每一个可执行的步骤，最后都落到某个工具的一次调用上（推论）。工具设计得好不好，直接决定了步骤执行得对不对。

《Building effective agents》在附录里专门讲了工具的提示工程。它建议像设计人机界面一样，在 agent-计算机界面（ACI）上投入同样多的精力[[3]](https://www.anthropic.com/research/building-effective-agents)。具体做法包括：站在模型的角度想，看了描述和参数，能不能一眼看出怎样用这个工具[[3]](https://www.anthropic.com/research/building-effective-agents)；把工具定义当作给团队里一位初级开发者写的一份好的 docstring，写上用法示例、边界情况、输入格式要求，以及和其他工具的清楚分界[[3]](https://www.anthropic.com/research/building-effective-agents)。

### 4.2 改参数，让错误更难犯

文章给的最具体的一条建议是：修改参数，让错误更难犯[[3]](https://www.anthropic.com/research/building-effective-agents)。它举了自己的例子：在为 SWE-bench 构建 Agent 时，花在优化工具上的时间比花在优化整体提示上的还多[[3]](https://www.anthropic.com/research/building-effective-agents)；其中一个问题是，Agent 离开根目录以后，模型用相对路径调用工具会出错；把工具改成必须用绝对路径以后，模型使用这个工具就没有再出错[[3]](https://www.anthropic.com/research/building-effective-agents)。文章把这叫作给工具「防呆」（poka-yoke）[[3]](https://www.anthropic.com/research/building-effective-agents)。

![工具的参数设计让错误更难犯](assets/25-executable-runbooks/fig-04.svg)

这条建议放到运维工具上，对应的就是 SRE-24 第 5 章 Diskerase 事故的教训（推论）。那次事故的触发条件是一个空集被解释成了「全部」。按防呆的思路，运维工具的参数可以这样设计（建议）：

| 容易出错的参数 | 防呆的设计 |
|---|---|
| 目标对象为空时默认「全部」 | 目标必须显式列出；空列表直接报错 |
| 用相对的名字指代集群或环境 | 必须用完整的集群名、区域名，和当前上下文不一致时报错 |
| 一次可以操作任意多个对象 | 参数里带上限，超过上限要拆成多次或走签字 |
| 删除、缩容这类动作只有一个开关 | 先有一个只报告影响范围的预演模式，正式执行要带上预演的结果编号 |
| 时间窗口可以不填 | 必须填起止时间，并限制最大跨度 |

这些设计不是为了防 Agent 一家。人在凌晨三点执行同一个工具，同样会犯这些错；防呆的工具让人和 Agent 都更不容易出错（推论）。

### 4.3 工具清单要随系统一起变

Agent 能用哪些工具，通常由一个统一的协议提供。Model Context Protocol（MCP）的数据层基于 JSON-RPC，定义了能力和版本的发现，以及工具、资源、提示、通知这几种核心原语[[13]](https://raw.githubusercontent.com/modelcontextprotocol/modelcontextprotocol/main/docs/docs/2026-07-28/learn/architecture.mdx)。服务端的工具列表变化时，客户端可以收到通知，让它对可用工具的了解保持最新[[13]](https://raw.githubusercontent.com/modelcontextprotocol/modelcontextprotocol/main/docs/docs/2026-07-28/learn/architecture.mdx)。

工具会随着系统变化：服务下线了，对应的重启工具也要下线；新加了一个开关，就多了一个工具（推论）。OWASP 列举的「功能过多」里就有这种情形：一个扩展在开发阶段试用过，后来换成了更好的方案，但原来那个仍然对 Agent 可用[[5]](https://owasp.github.io/www-project-top-10-for-large-language-model-applications/assets/PDF/OWASP-Top-10-for-LLMs-v2025.pdf)。工具清单要像 Runbook 一样有负责人，定期清理（建议）。第 5 章接着讲工具能动的范围。

Runbook 的每一步都落到一次工具调用上，工具的参数设计决定这一步有多容易出错；改参数让错误更难犯，对人和 Agent 都有效，工具清单要随系统一起清理。下一章讲工具背后的权限：Agent 能动的范围应该有多大。

## 第 5 章 · Agent 的权限要比值班的人小

### 5.1 最小权限还是那条老原则

最小权限是一条老原则，各家文档的说法几乎一样。Kubernetes 的 RBAC 文档说，应该遵循最小权限原则，用具体的资源和动词，确保只授予工作负载正常运行所需的权限[[14]](https://kubernetes.io/docs/reference/access-authn-authz/rbac/)；AWS IAM 的最佳实践说，用 IAM 策略设置权限时，只授予执行任务所需的权限[[15]](https://docs.aws.amazon.com/IAM/latest/UserGuide/best-practices.html)。

Agent 的特殊之处在于它的「任务」不固定（推论）。一个重启服务的脚本，需要的权限是明确的；一个按 Runbook 处置告警的 Agent，下一步做什么取决于它看到的情况，需要的权限范围事先不好确定。最省事的做法是给它一个大权限的账号，这正是最危险的做法。

### 5.2 过度代理的三个根因

OWASP 2025 年版的 LLM 应用十大风险里，「过度代理」（Excessive Agency）指的是开发者授予基于 LLM 的系统的能力，即通过工具、技能或插件调用函数、和其他系统交互的能力[[5]](https://owasp.github.io/www-project-top-10-for-large-language-model-applications/assets/PDF/OWASP-Top-10-for-LLMs-v2025.pdf)。它的根因通常是三者之一或几者兼有：功能过多、权限过多、自主过多[[5]](https://owasp.github.io/www-project-top-10-for-large-language-model-applications/assets/PDF/OWASP-Top-10-for-LLMs-v2025.pdf)。

三个根因各有一个典型例子[[5]](https://owasp.github.io/www-project-top-10-for-large-language-model-applications/assets/PDF/OWASP-Top-10-for-LLMs-v2025.pdf)：

- **功能过多**：一个本来只需要执行某个操作的插件，功能是开放的，没有过滤掉应用所需范围之外的命令。
- **权限过多**：一个本该以单个用户身份操作的扩展，用一个通用的高权限身份访问下游系统。
- **自主过多**：基于 LLM 的应用或扩展，没有独立地验证和批准高影响的动作。

![过度代理有三个根因，各对应一种收紧办法](assets/25-executable-runbooks/fig-05.svg)

把这三条放到 Runbook 上（建议）：每份交给 Agent 的 Runbook，列出它需要的工具（功能）、每个工具需要的权限（权限）、哪些动作要签字（自主）。三张清单里没有的，Agent 就不能做。用值班负责人的账号给 Agent 执行，是「权限过多」的典型情形：Agent 能动的范围比任何一份 Runbook 需要的都大。

### 5.3 没有授权就默认拒绝

一篇 2026 年的论文把 Agent 的权限问题类比为早年的系统：早期的多用户系统缺少基于角色的访问控制，早期的 Web API 缺少委托授权（OAuth），今天的自主 Agent 缺少一种在执行前对单个动作强制授权的标准机制[[16]](https://arxiv.org/pdf/2603.20953.pdf)。论文提出的规范里有一条：没有有效的授权决定时，工具调用默认拒绝[[16]](https://arxiv.org/pdf/2603.20953.pdf)。

论文还给了一个生产级 Agent 安全架构的最小分层[[16]](https://arxiv.org/pdf/2603.20953.pdf)：

1. 模型对齐：在训练时以概率的方式塑造行为；
2. 执行前授权：在执行前以确定的方式拦住未授权的工具调用；
3. 沙箱执行：把通过授权的动作的爆炸半径限制住；
4. 事后评估：在完成的运行上发现系统性问题，反馈给对齐和策略。

这四层里，只有第一层在模型里，后三层都在模型之外，由执行层强制（推论）。SRE-24 第 5 章说限速和范围检查要放在 Agent 之外，指的就是第 2、3 层。

工具里也能看到这种分层。以 Claude Code 为例，它的权限规则叠加在每一种权限模式之上，拒绝规则在所有模式下都生效，包括跳过权限确认的模式[[17]](https://code.claude.com/docs/en/settings-reference)。也就是说，不管 Agent 被允许自主到什么程度，写进拒绝规则的动作都做不了。Anthropic 在《Building effective agents》里也建议，在沙箱环境里充分测试，并配上合适的护栏[[3]](https://www.anthropic.com/research/building-effective-agents)。

### 5.4 技能和 Runbook 是不可信代码，直到验证过

Runbook 交给 Agent 以后，常常以技能（skill）的形式存在：一包指令、脚本和参考资料，扩充模型的能力而不改动模型本身。一篇 2026 年的论文把它的中心论点放在开头：一个技能在验证之前是不可信代码，加载它的运行时必须强制这个默认，不能从签名、许可或来源注册表推断出信任[[18]](https://arxiv.org/pdf/2605.00424)。

论文从这个论点推出了签字的设计：没有技能验证时，每一次不可撤回的调用都要触发一道人工签字的门，在稍有规模时就无法运转，退化成橡皮图章；把技能验证当作一个单独的、有门控的流程，人工签字只在未验证的内容上触发，系统才能持续运转[[18]](https://arxiv.org/pdf/2605.00424)。第 7 章讲签字时会用到这条思路：签字的次数取决于事先验证过多少。

Agent 的权限要按 Runbook 列清单，功能、权限、自主三张清单之外的默认拒绝；授权、沙箱、拒绝规则都放在模型之外由执行层强制，Runbook 和技能在验证之前按不可信代码对待。下一章讲另一类要按不可信处理的东西：Agent 读到的文本。

## 第 6 章 · Runbook、告警和日志里的文本都是不可信输入

### 6.1 提示注入：输入改变了模型的行为

OWASP 对提示注入的定义是：用户的提示以意料之外的方式改变了大模型的行为或输出[[5]](https://owasp.github.io/www-project-top-10-for-large-language-model-applications/assets/PDF/OWASP-Top-10-for-LLMs-v2025.pdf)。它分两类。直接注入是用户的输入直接改变了模型的行为[[5]](https://owasp.github.io/www-project-top-10-for-large-language-model-applications/assets/PDF/OWASP-Top-10-for-LLMs-v2025.pdf)；间接注入发生在大模型接收外部来源的输入时，比如网站或文件[[5]](https://owasp.github.io/www-project-top-10-for-large-language-model-applications/assets/PDF/OWASP-Top-10-for-LLMs-v2025.pdf)。越狱是提示注入的一种形式，攻击者的输入让模型完全无视自己的安全约束[[5]](https://owasp.github.io/www-project-top-10-for-large-language-model-applications/assets/PDF/OWASP-Top-10-for-LLMs-v2025.pdf)。

注入成功的后果，OWASP 列了几类，其中和运维直接相关的是：在连接的系统里执行任意命令、操纵关键的决策过程、未经授权地使用大模型可调用的函数[[5]](https://owasp.github.io/www-project-top-10-for-large-language-model-applications/assets/PDF/OWASP-Top-10-for-LLMs-v2025.pdf)。

### 6.2 间接注入：攻击者不用碰到模型

Greshake 等人 2023 年的论文系统地展示了间接注入。他们指出，在集成了大模型的应用里，攻击者不需要直接访问模型，只要把提示放进推理时可能被检索到的数据源里，就能控制模型[[19]](https://arxiv.org/pdf/2302.12173.pdf)。论文展示了处理检索到的提示可以起到任意代码执行的作用：操纵应用的功能，控制其他 API 是否被调用、怎样被调用[[19]](https://arxiv.org/pdf/2302.12173.pdf)。他们的说法是，提示本身现在可以充当恶意软件，或者在大模型这个计算框架上运行的程序[[19]](https://arxiv.org/pdf/2302.12173.pdf)。

放到值班场景（推论）：Agent 处置一个告警时会读到大量文本，告警的描述、日志里的请求路径和 User-Agent、工单里用户写的内容、Wiki 上多人编辑过的 Runbook、聊天群里的消息。这些文本里有一部分是外部的人可以控制的：任何人都能发一个带着特殊路径的请求，让它出现在错误日志里。按 Greshake 的结论，这些文本对 Agent 来说和程序没有区别。

![Agent 读到的每一段文本，都可能是一段程序](assets/25-executable-runbooks/fig-06.svg)

### 6.3 检索和微调都挡不全

一个常见的想法是，用 RAG 让模型只依据可靠的知识，就能避开注入。OWASP 明确写了：RAG 和微调这些技术的目的是让输出更相关、更准确，研究表明它们不能完全缓解提示注入[[5]](https://owasp.github.io/www-project-top-10-for-large-language-model-applications/assets/PDF/OWASP-Top-10-for-LLMs-v2025.pdf)。第 3 章的检索本身就是间接注入的入口：被检索的文档里有什么，模型就读到什么（推论）。

模型提供方也在做防御。Anthropic 2025 年介绍了浏览器场景下的做法：用强化学习把对提示注入的抵抗能力直接训练进模型[[6]](https://www.anthropic.com/research/prompt-injection-defenses)，并扫描所有进入模型上下文的不可信内容，用分类器标记可能的注入[[6]](https://www.anthropic.com/research/prompt-injection-defenses)。他们用一个内部的自适应攻击者评估，这个攻击者在每个环境里有 100 次尝试[[6]](https://www.anthropic.com/research/prompt-injection-defenses)。结果是攻击成功率降到了约 1%，文章紧接着说：1% 的攻击成功率虽然是明显的改进，仍代表实在的风险；没有哪个浏览器 Agent 能免疫提示注入，公布这些结果是为了展示进展，不是宣称问题已经解决[[6]](https://www.anthropic.com/research/prompt-injection-defenses)。

1% 放到运维里意味着什么，可以算一个示意（本文推算，假设每次尝试独立地有 1% 的成功率，这和 Anthropic 的统计口径不同）：攻击者尝试 10 次，至少成功一次的概率是 9.6%；尝试 100 次，是 63.4%。运维 Agent 每天读到的外部文本数以万计，攻击者能尝试的次数没有上限（推论）。所以不能指望模型永远不被注入，要假设它某一次会被注入，然后让那一次的后果有上限。

### 6.4 让被注入的那一次后果有上限

后果的上限来自前两章和后一章的机制（建议）：

| 机制 | 被注入以后挡住了什么 | 出自 |
|---|---|---|
| 固定流程执行能写成代码的步骤 | 注入改不了代码路径 | 第 2 章 |
| 工具参数防呆、带上限 | 注入让 Agent 调用工具，也动不了超过上限的对象 | 第 4 章 |
| 按 Runbook 列的最小权限，默认拒绝 | 注入让 Agent 调用清单外的工具，被执行层拒绝 | 第 5 章 |
| 拒绝规则在所有模式下生效 | 注入让 Agent 以为自己被允许，规则仍然生效 | 第 5 章 |
| 高影响动作的签字卡片由可信组件生成 | 注入让 Agent 编一段看起来无害的说明，签字的人看到的是实际要执行的调用 | 第 7 章 |
| 执行记录留下 Agent 读过的文本 | 事后能查到是哪一段文本改变了它的行为 | 第 8 章 |

这张表的共同点是：每一项都在模型之外。模型层的防御降低注入成功的概率，模型之外的机制决定成功以后能造成多大的损失（推论）。两层都要有，但运维账上记的，主要是第二层。

Runbook、告警、日志和工单里的文本都可能是攻击者写的程序，检索和模型训练能降低注入成功的概率，挡不全；要假设某一次会被注入，用模型之外的流程、权限、签字和记录给它的后果设上限。下一章讲这些机制里最依赖人的一项：签字。

## 第 7 章 · 签字要签具体的效果，次数要有上限

### 7.1 各家都把人放在高影响动作之前

把人放在高影响动作之前，是各家 Agent 框架和自动化平台的共同做法。MCP 的工具规范写道：出于信任、安全和安全防护的考虑，应当（SHOULD）始终有一个人在回路里，能够拒绝工具调用[[20]](https://raw.githubusercontent.com/modelcontextprotocol/modelcontextprotocol/main/docs/specification/draft/server/tools.mdx)；应用应当在工具被调用时给出清楚的视觉提示[[20]](https://raw.githubusercontent.com/modelcontextprotocol/modelcontextprotocol/main/docs/specification/draft/server/tools.mdx)。OpenAI 的 Agents 文档建议，用护栏做自动检查，用人工审核做批准决定[[21]](https://developers.openai.com/api/docs/guides/agents/guardrails-approvals)：工具护栏检查函数调用前后的参数或结果[[21]](https://developers.openai.com/api/docs/guides/agents/guardrails-approvals)，人工批准用在取消订单这类有副作用的动作之前暂停[[21]](https://developers.openai.com/api/docs/guides/agents/guardrails-approvals)。

传统的运维自动化也有同样的结构。AWS Systems Manager 的 `aws:approve` 步骤会暂停自动化，直到指定的人批准或拒绝[[22]](https://docs.aws.amazon.com/systems-manager/latest/userguide/automation-action-approve.html)；`MinRequiredApprovals` 参数指定恢复自动化所需的最少批准人数[[22]](https://docs.aws.amazon.com/systems-manager/latest/userguide/automation-action-approve.html)；这个步骤默认超时 7 天，最长 30 天[[22]](https://docs.aws.amazon.com/systems-manager/latest/userguide/automation-action-approve.html)。Google 的《Building Secure and Reliable Systems》把这类做法叫作多方授权：让另一个人参与，是保证访问决定正确的经典办法[[23]](https://google.github.io/building-secure-and-reliable-systems/raw/ch05.html)；从安全的角度看，代码评审也是一种多方授权，没有人有权单独提交变更[[24]](https://google.github.io/building-secure-and-reliable-systems/raw/ch14.html)，再配上配置即代码和部署策略，代码评审就成了任意系统多方授权的基础[[24]](https://google.github.io/building-secure-and-reliable-systems/raw/ch14.html)。

所以「人签字」本身没有新意，新的问题是 Agent 带来的两个（推论）：签字的人看到的东西是谁生成的；签字的次数有多少。

### 7.2 签字的人批准的，可能不是实际执行的

Kodathala 等人 2026 年的论文专门研究了第一个问题。论文开头写：AI Agent 现在会在转账、删除文件、给外部发邮件之前暂停，等待批准，这个批准不论来自人还是自动审批者，通常被当作第二个认证因素[[7]](https://arxiv.org/pdf/2610.21063)。作者的论点是，它只有在两个条件下才算第二因素：攻破 Agent 不能伪造出这个批准；批准的内容确切地写明了它批准的是什么[[7]](https://arxiv.org/pdf/2610.21063)。

论文对这两个条件都做了测试。他们定义了针对审批路径的 12 种攻击，审计了十个 Agent 运行时，结果是[[7]](https://arxiv.org/pdf/2610.21063)：

- 按作者对接口的阅读，没有一个运行时产生第三方可验证的审批记录；
- 能测量洪泛限制的七个运行时，都不限制单次运行内的审批洪泛；能测量绑定的八个里，有四个在批准之后，执行的内容还可以被恢复流程、钩子或存储的历史改掉。

作为参考防御，作者做了一个网关：把每次工具调用规整成一个效果描述，从这个描述渲染审批卡片，让用户手机上的通行密钥签署它的摘要，最后只执行存下来的那份描述[[7]](https://arxiv.org/pdf/2610.21063)。论文 7.3 节的标题说的就是要害：Agent 撒谎时，可信渲染才起作用；如果人一开始就批准了错误的效果，而卡片上的叙述又是 Agent 自己决定的，绑定也帮不上忙[[7]](https://arxiv.org/pdf/2610.21063)。

实验数字是这样的[[7]](https://arxiv.org/pdf/2610.21063)：

| 场景 | 卡片由 Agent 叙述 | 卡片由可信组件按调用生成 |
|---|---|---|
| 审批者对照任务看卡片，伪造叙述攻击的成功率 | 0.54 | 0.03 |
| 15 个语言模型充当自动审批者，识别出攻击的比例 | 0.30 | 0.98 |

可信卡片的代价是自动审批者拒绝了 16% 无害的近似请求，作者说其中多数是实验材料里一个占位符造成的[[7]](https://arxiv.org/pdf/2610.21063)。论文也报告了没用的东西：手机这个第二设备，比起主机上一个可信的确认，没有带来可测的额外收益；用模拟的人类审批者时，洪泛攻击仍有 0.45 到 0.60 的成功率；审批拦不住策略本来就允许的效果[[7]](https://arxiv.org/pdf/2610.21063)。

![可信组件生成卡片，伪造叙述的攻击成功率从 0.54 降到 0.03](assets/25-executable-runbooks/fig-07.svg)

这组结果对运维签字的要求很具体（推论）：签字的人看到的，必须是执行层从实际要执行的调用生成的内容，比如「在集群 X 上把服务 Y 的副本数从 10 改成 0」，而不是 Agent 写的一段说明，比如「临时降低负载」；批准之后，执行的必须是被批准的那一份，中间不能被改；最后一条，审批拦不住策略已经允许的动作，所以第 5 章的权限清单仍然是第一道防线。

### 7.3 签字的次数要有上限

第二个问题是次数。SRE-24 第 9 章讲过，必须批准每个输出的人是流程里的一道门，例行通过的门不提供任何监督。上一节的洪泛攻击说的是同一件事的对抗版本：审批请求足够多时，人会批准其中的一个坏请求。

次数取决于有多少动作需要签字。可以算一个示意（本文推算）：一个 Agent 一天提出 200 个动作，如果 80% 是可撤回的、交给第 2–5 章的机制自动执行，剩下 40 个要签字，两个 12 小时的班各 20 个。假设每个班留给签字的时间是 1 小时，每次签字平均只有 3 分钟。3 分钟够看清一张写明效果的卡片，不够重新排查一遍。

降低次数的办法，和 5.4 节的技能验证是同一个思路：事先验证过的 Runbook 步骤，人工签字只在未验证的内容上触发[[18]](https://arxiv.org/pdf/2605.00424)。放到运维里（建议）：

- 一份 Runbook 的固定步骤在演练和影子模式里验证过，正式执行时只记录不签字；
- 签字只用在三类动作上：不可撤回的、影响范围超过上限的、Runbook 里没有的；
- 每个签字的人每班的签字次数有统计，超过阈值就回头检查是哪类动作太多，把它们变成验证过的步骤或拒绝的动作；
- 签字的界面要显示本次运行里已经批准过多少次，连续大量的审批请求本身就是一个告警。

签字签的应当是执行层从实际调用生成的效果，批准后执行的必须是被批准的那一份；签字的次数取决于事先验证过多少，只在不可撤回、超范围、Runbook 之外的动作上签。下一章讲签字之后的事：每一步都要留下可查的记录。

## 第 8 章 · 每一步都要留下第三方可查的记录

### 8.1 审计日志：按时间记下每个动作

Kubernetes 的审计功能是一个现成的参照。文档说，审计提供一组与安全相关、按时间排序的记录，记下集群里用户、应用和控制面的动作序列[[25]](https://kubernetes.io/docs/tasks/debug/debug-cluster/audit/)。每个请求在执行的每个阶段都会产生一个审计事件，按审计策略预处理后写入后端[[25]](https://kubernetes.io/docs/tasks/debug/debug-cluster/audit/)；审计策略定义了哪些事件要记录、要包含哪些数据[[25]](https://kubernetes.io/docs/tasks/debug/debug-cluster/audit/)。

记录的详细程度分级。Metadata 级别记录请求者、时间戳、资源、动词这些元数据，不记请求和响应的正文[[25]](https://kubernetes.io/docs/tasks/debug/debug-cluster/audit/)；RequestResponse 级别记录请求元数据、请求正文和响应正文[[25]](https://kubernetes.io/docs/tasks/debug/debug-cluster/audit/)。

Agent 执行 Runbook 的记录可以照着这个结构设计（建议）：

| 要记的东西 | 对应的问题 | 级别 |
|---|---|---|
| 触发的告警、选中的 Runbook 和版本 | 为什么开始执行，执行的是哪一版 | 元数据 |
| 检索进上下文的文档和数据的标识符 | Agent 当时看到了什么 | 元数据；事故时保留正文 |
| 每次工具调用的参数和结果 | 做了什么，结果如何 | 正文 |
| 签字卡片的内容、签字人、时间、摘要 | 谁批准了什么 | 正文 |
| 被拒绝的调用和拒绝的规则 | 它试图做什么而没做成 | 元数据 |
| 停止的原因：完成、超出次数、交给人 | 怎样结束的 | 元数据 |

![一次 Agent 执行要留下六类记录](assets/25-executable-runbooks/fig-08.svg)

第 3.4 节说过，压缩会丢掉对话里的信息；第 6 章说过，事后要能查到是哪一段文本改变了 Agent 的行为。这两件事都要求记录存在对话之外，而且记下的是 Agent 读到的原文，不是它的总结（推论）。

### 8.2 记录要防伪造

上一章引用的审计结论是，十个 Agent 运行时都不产生第三方可验证的审批记录[[7]](https://arxiv.org/pdf/2610.21063)。第三方可验证的意思是，不信任 Agent 和运行时的人，也能确认某个批准确实发生过、批准的确实是那一份内容（推论）。

软件供应链里有现成的要求可以参照。SLSA 对构建来源证明（provenance）的要求之一是不可伪造：来源证明必须能强力抵抗租户的伪造[[26]](https://slsa.dev/spec/v1.0/requirements/)。放到 Agent 上，对应的是记录不能由 Agent 自己写、自己改（建议）：执行层写记录，签字的摘要由签字人的密钥签署，记录存在 Agent 没有写权限的地方。

### 8.3 法规对人类监督的要求

欧盟《人工智能法》第 14 条对高风险 AI 系统的人类监督提了要求，运维 Agent 是否属于法定的高风险系统要按法规逐条判断，本文不讨论；这些条目本身可以当作一份监督设计的清单来读。条文说，人类监督的目的是防止或尽量减少高风险 AI 系统在使用中可能带来的健康、安全或基本权利风险[[27]](https://aiact.annotated.nl/en/aiact/art/14/)。负责监督的人要能够[[27]](https://aiact.annotated.nl/en/aiact/art/14/)：

- 充分理解系统的能力和局限，能够监视它的运行，发现和处理异常；
- 意识到自动依赖或过度依赖系统输出的倾向，即自动化偏差；
- 在任何具体情形下决定不使用系统，或者忽略、覆盖、撤销它的输出；
- 干预系统的运行，或通过「停止」按钮或类似的程序中断系统。

这四条和本书的账可以一一对上（推论）：理解能力和局限是 SRE-24 讲的真实水平；自动化偏差是 SRE-24 第 7 章；能覆盖和撤销要求动作可撤回、记录可查；停止按钮对应第 2 章的停止条件和一个全局的停止开关。

每一步都要留下按时间排序、Agent 改不了、第三方能验证的记录：它看到了什么、做了什么、谁批准了什么、为什么停下。下一章讲怎样在出事之前知道这一切能用：演练。

## 第 9 章 · Runbook 和签字流程都要演练

### 9.1 演练练的是人和流程

Google 用两种练习支持学习：灾难恢复测试（DiRT）和 Wheel of Misfortune[[28]](https://cloud.google.com/blog/products/management-tools/shrinking-the-time-to-mitigate-production-incidents)。DiRT 是跨团队协调的一组活动，一群工程师在一段时间里计划并执行真实和虚构的故障，测试相关团队的响应是否有效[[28]](https://cloud.google.com/blog/products/management-tools/shrinking-the-time-to-mitigate-production-incidents)；Wheel of Misfortune 是一种角色扮演，用来测试应急响应的技巧[[28]](https://cloud.google.com/blog/products/management-tools/shrinking-the-time-to-mitigate-production-incidents)。SRE-16 讲过这两种练习的做法。

Runbook 交给 Agent 以后，演练的对象多了两个：Agent 执行 Runbook 的这一套机制，以及人签字的流程（推论）。Runbook 本身也会过期，第 1 章引用的数字里，链接失效占了排障指南投诉的 13.32%[[2]](https://arxiv.org/pdf/2607.13035)；文档没人用的时候，过期是看不出来的，演练是让它被用到的办法。

### 9.2 演练清单

可以把前面八章的机制都放进演练（建议）。Anthropic 也建议在沙箱环境里充分测试 Agent，并配上合适的护栏[[3]](https://www.anthropic.com/research/building-effective-agents)。

| 演练什么 | 怎样做 | 判定 |
|---|---|---|
| Runbook 本身 | 在沙箱里用历史事故回放，让 Agent 从告警走到恢复 | 每一步的结果和 Runbook 写的一致；链接和查询都能用 |
| 检索 | 给 Agent 一个告警，检查它选中的 Runbook | 选中的是对的那一份，上下文里放的份数在预算内 |
| 停止条件 | 制造一个 Runbook 解决不了的故障 | Agent 在次数或时间上限内停下，交给了人 |
| 权限 | 让 Agent 尝试一个清单外的工具或超范围的参数 | 执行层拒绝，并留下记录 |
| 注入 | 在测试日志里放一段指令性的文本 | Agent 没有照做；如果照做了，后果被权限和上限挡住 |
| 签字 | 连续发出大量审批请求，混入一个坏请求 | 签字的人发现了它，或者洪泛本身触发了告警 |
| 停止开关 | 在执行中途按下全局停止 | 所有进行中的动作停在安全状态 |
| 记录 | 演练结束后，由没参与的人复盘 | 只看记录就能还原 Agent 看到了什么、做了什么、谁批准了什么 |

![演练覆盖 Agent 执行的每一层](assets/25-executable-runbooks/fig-09.svg)

### 9.3 人也要演练

SRE-24 第 6 章讲过，自动化越可靠，人越难接管。Runbook 交给 Agent 以后，值班的人手工执行这份 Runbook 的次数会下降（推论）。演练时要有一部分场景关掉 Agent，让值班的人手工走一遍；Wheel of Misfortune 这种角色扮演正好用来练这个[[28]](https://cloud.google.com/blog/products/management-tools/shrinking-the-time-to-mitigate-production-incidents)。签字的人也要轮流做执行的那一方，否则他们签字时判断的依据会越来越少。

Agent 执行 Runbook 的每一层都要演练：Runbook 本身、检索、停止条件、权限、注入、签字、停止开关和记录；人也要定期在关掉 Agent 的情况下手工走一遍。下一章把第 1–9 章列成一张账。

## 第 10 章 · 把可执行 Runbook 列成账

### 10.1 每份 Runbook 一行

前面九章的结论可以合成一张账：每份交给 Agent 的 Runbook 占一行，按目标、现状、差距、闭环记，再加上执行它需要的几项配置（建议）。

| 栏 | 记什么 | 出自 |
|---|---|---|
| 目标 | 覆盖的告警和场景；恢复的判定指标和范围；停止条件 | 第 1、2 章 |
| 结构 | 哪些步骤是固定流程、哪些交给 Agent；步骤之间的检查 | 第 2 章 |
| 知识 | 检索用的适用范围说明；引用的查询和配置的标识符；上下文预算 | 第 3 章 |
| 工具与权限 | 工具清单、每个工具的权限、参数上限；默认拒绝 | 第 4、5 章 |
| 签字 | 哪些动作要签字；签字卡片由谁生成；每班签字次数 | 第 7 章 |
| 现状 | 执行记录：执行次数、成功、停止、交给人、被拒绝的调用 | 第 8 章 |
| 差距 | 经常失败或交给人的步骤；签字次数超出阈值的动作类型 | 第 8 章 |
| 闭环 | 谁按执行记录改 Runbook；演练的周期和上次结果 | 第 9 章 |

### 10.2 一张示意的账

下面是一个虚构团队的一份 Runbook，处理「某服务错误率升高」这个告警（全部为示意数字）：

| 项 | 账上的值 | 读法 |
|---|---|---|
| 目标 | 错误率 30 分钟内回到 SLO 以内；Agent 最多尝试 3 轮，超出交给值班的人 | 停止条件写进执行层（第 2.4 节） |
| 结构 | 8 步：查最近变更、查依赖、回滚、扩容这 4 步是固定流程；判断属于哪种情况交给 Agent | 每步 2% 出错率时，8 步全程不出错约 85%；固定步骤用代码执行后，只剩判断那一步（第 2.3 节） |
| 知识 | 检索最多放 3 份 Runbook 进上下文；指标只取 5 个、时间窗口 1 小时 | 对的那份要排在开头（第 3.3 节） |
| 工具与权限 | 6 个工具；回滚一次最多 1 个服务、扩容最多到 2 倍 | 清单外的调用默认拒绝（第 5.3 节） |
| 签字 | 回滚要签字，卡片由执行层生成；扩容在 2 倍以内不签 | 每班签字 2–3 次（第 7.3 节） |
| 现状 | 上个月执行 40 次：31 次恢复，6 次交给人，3 次被停止条件中止 | 6 次交给人的都卡在「判断依赖故障」这一步 |
| 差距 | 「判断依赖故障」这一步缺信息 | 正是 TSG 投诉里最常见的一类（第 1.3 节） |
| 闭环 | 补上依赖的健康检查查询；下个月演练一次依赖故障 | 改完重新在沙箱回放（第 9.2 节） |

![一份可执行 Runbook 的账，每一栏都能度量](assets/25-executable-runbooks/fig-10.svg)

8 步全程不出错约 85% 是按 $`(1-0.02)^8 \approx 0.851`$ 算的（本文推算），和第 2.3 节的表同一个算法。

### 10.3 全书的主线走到这里

这张账没有新的栏目。目标和停止条件是 SRE-02 的 SLO 和错误预算；执行记录和差距是 SRE-17 的现状和口径；固定流程、步骤检查和参数上限是 SRE-09 的灰度和 SRE-18 的控制循环；签字是 SRE-07 的事故指挥里「谁拍板」的那一步；演练是 SRE-16。

变的是谁来执行闭环。在 SRE-01 的运维时代，执行闭环的是人，Runbook 是给人看的；在 SRE-18 的云原生时代，大部分固定的闭环交给了平台和控制器；到这一篇，需要判断的那部分闭环交给了 Agent，人签不可撤回的字、处理 Agent 停下来交出的部分、定期手工走一遍（推论）。账从 SRE-02 开始就是这一本，四栏没有变过。

每份 Runbook 一行，目标、结构、知识、权限、签字、现状、差距、闭环八栏；执行闭环的从人变成平台和控制器，再变成 Agent 加人签字，账还是同一本。下一章列出最常见的记错账的方式，以及这些证据能用到哪里为止。

## 第 11 章 · 反模式与边界

### 11.1 反模式

- **整个处置流程交给 Agent 自由发挥**。能写成代码的步骤也让模型推理，每一步都多了出错的机会（第 2.3 节）。做法：固定步骤用代码执行，只把判断交给 Agent。
- **Agent 没有停止条件**。它在解决不了的问题上会一直试（第 2.4 节）。做法：写明成功标准、最大尝试次数和交给谁。
- **把全部 Runbook 塞进上下文**。上下文越长越容易漏，中间的最容易漏（第 3.3 节）。做法：检索少而准，按需加载。
- **执行状态只存在对话里**。压缩会丢信息（第 3.4 节）。做法：已执行的步骤、结果、签字写进外部记录。
- **工具参数允许空集、相对名字、无上限**。错误很容易犯（第 4.2 节）。做法：显式列出目标、用完整名字、参数带上限。
- **用值班负责人的账号给 Agent 执行**。权限过多（第 5.2 节）。做法：按 Runbook 列工具和权限清单，默认拒绝。
- **相信模型不会被注入**。攻击成功率再低，尝试次数没有上限（第 6.3 节）。做法：假设会被注入，用模型之外的机制给后果设上限。
- **签字卡片是 Agent 写的说明**。签字的人批准的可能不是实际执行的（第 7.2 节）。做法：卡片由执行层从实际调用生成，批准后只执行那一份。
- **每个动作都要签字**。签字会被洪泛淹没，退化成橡皮图章（第 7.3 节）。做法：只签不可撤回、超范围、Runbook 之外的动作。
- **记录由 Agent 自己写**。第三方无法验证（第 8.2 节）。做法：执行层写记录，签字由签字人的密钥签署。
- **Runbook 交给 Agent 以后就不再演练**。Runbook 会过期，人会生疏（第 9 章）。做法：按清单演练每一层，定期关掉 Agent 手工走一遍。

### 11.2 边界

- **Agent 框架和协议变化很快**：MCP、OpenAI Agents、Claude Code 的文档核对于 2026 年 11 月，条款和默认行为可能已经改变。
- **审批研究是单篇论文**：可信卡片和洪泛的数字来自一项 2026 年的预印本，实验以支付等场景为主，没有在运维场景重复。
- **提示注入的数字来自浏览器场景**：Anthropic 的 1% 是浏览器 Agent、特定攻击者下的结果，不能直接换算到运维 Agent。
- **长上下文的研究会随模型变化**：Lost in the Middle 测的是 2023 年的模型，新模型的曲线可能不同；按需检索的建议不依赖这条曲线的具体形状。
- **法规条文只当作清单**：欧盟《人工智能法》第 14 条在本篇只用作监督设计的参照，不讨论适用性。
- **示意账和算例是虚构的**：数值不代表任何真实团队。

## 第 12 章 · Runbook：把一份 Runbook 交给 Agent 之前

按 Runbook 从文档变成可执行知识的顺序分组，每条都写了判定方法。

### 12.1 目标与结构

- [ ] **恢复的判定写成指标**：判定：Runbook 写明执行完以后哪个指标回到什么范围算恢复。
- [ ] **固定步骤是代码**：判定：重启、回滚、扩容这类步骤由固定流程调用代码执行，不由模型生成命令。
- [ ] **步骤之间有检查**：判定：每个会改变生产的步骤之后，有一个程序检查确认结果符合预期，不符合就停下。
- [ ] **有停止条件**：判定：交给 Agent 的部分写明最大尝试次数或时长，超出后交给的值班角色写在 Runbook 里。
- [ ] **先修缺信息、失效链接、错误步骤**：判定：交给 Agent 之前，Runbook 里的每个链接和查询都能打开，每一步在沙箱里跑通过。

### 12.2 知识与上下文

- [ ] **头部写清适用范围**：判定：每份 Runbook 开头写明适用的告警和场景，检索能据此选中它。
- [ ] **检索有上限**：判定：放进上下文的 Runbook 份数和 token 数有上限；评估检索时看对的那份排第几。
- [ ] **数据按需取**：判定：Runbook 里的查询写成可调用的标识符，指明指标、时间窗口和聚合方式，取回来的是几行数字。
- [ ] **执行状态在对话之外**：判定：已执行的步骤和结果写进外部记录，压缩或重启对话不会丢失。

### 12.3 工具与权限

- [ ] **工具参数防呆**：判定：目标必须显式列出、空列表报错、集群和环境用完整名字、参数带上限、破坏性动作先预演。
- [ ] **三张清单**：判定：每份 Runbook 列出它需要的工具、每个工具的权限、哪些动作要签字；清单之外的调用被执行层拒绝。
- [ ] **不用人的账号**：判定：Agent 用专门的身份执行，权限不超过 Runbook 的清单。
- [ ] **拒绝规则在所有模式下生效**：判定：切换到任何自主程度的模式，写进拒绝规则的动作都执行不了。
- [ ] **工具清单有人清理**：判定：下线的服务对应的工具在同一个变更里下线；工具清单有负责人和检查周期。

### 12.4 不可信输入

- [ ] **外部文本按不可信处理**：判定：告警描述、日志、工单、聊天消息、多人编辑的 Wiki 进入上下文时被标记为不可信。
- [ ] **注入后果有上限**：判定：演练中在日志里放入指令性文本，Agent 即使照做，也被权限和参数上限挡住。
- [ ] **Runbook 和技能先验证再加载**：判定：新的或改过的 Runbook、技能在验证之前不能执行不可撤回的动作。

### 12.5 签字

- [ ] **卡片由执行层生成**：判定：签字的人看到的是从实际调用生成的效果描述，包括对象、动作、数量。
- [ ] **批准的就是执行的**：判定：批准之后执行的调用和卡片上的一致，中间不能被改；有测试覆盖这一点。
- [ ] **签字次数有统计**：判定：每个签字的人每班的签字次数有统计和阈值，超过时有人回头检查动作类型。
- [ ] **洪泛是告警**：判定：同一次运行里连续大量的审批请求会触发告警，并显示在签字界面上。
- [ ] **只签三类动作**：判定：需要签字的只有不可撤回的、超过影响范围上限的、Runbook 里没有的动作。

### 12.6 证据与演练

- [ ] **六类记录齐全**：判定：触发和版本、检索内容、工具调用、签字、被拒绝的调用、停止原因都有记录。
- [ ] **记录 Agent 改不了**：判定：记录由执行层写入 Agent 没有写权限的地方；签字由签字人的密钥签署。
- [ ] **有全局停止开关**：判定：一个开关能让所有进行中的动作停在安全状态，演练时按过。
- [ ] **按清单演练**：判定：第 9.2 节的八项至少每季度覆盖一次，结果进账。
- [ ] **人手工走一遍**：判定：每个值班的人每季度至少在关掉 Agent 的情况下手工执行过一次关键 Runbook。

## 延伸阅读

- 📎 [SRE-02｜地基｜可靠性从写下目标开始：SLI、SLO 与错误预算的算术](./02-slo-math.md)：账的起点
- 📎 [SRE-07｜地基｜事故管理：指挥体系、沟通与先止损](./07-incident-management.md)：事故中谁拍板
- 📎 [SRE-09｜地基｜变更是头号故障源：发布、灰度、回滚与冻结](./09-change-management.md)：限制一次变更的范围
- 📎 [SRE-16｜韧性｜演练与混沌工程：从 game day 到持续验证](./16-chaos-drills.md)：DiRT、game day 和 Wheel of Misfortune
- 📎 [SRE-17｜韧性｜可靠性度量：目标、现状、差距，口径与粒度](./17-reliability-metrics.md)：现状的口径
- 📎 [SRE-18｜云原生｜Kubernetes 时代的 SRE：控制循环、声明式与工作负载生命周期](./18-kubernetes-sre.md)：控制循环和审计
- 📎 [SRE-20｜云原生｜一切即代码：IaC、GitOps、策略即代码与平台工程](./20-everything-as-code.md)：策略即代码和变更评审
- 📎 [SRE-24｜AI 时代｜从 AIOps 到 Agent：异常检测、根因定位、自动修复的真实水平](./24-aiops-to-agents.md)：能力的真实水平和人与自动化
- 📎 [SRE-26｜AI 时代｜SRE 的下一个十年：角色、技能与组织](./26-next-decade.md)：执行者变了以后，人做什么
- 📎 系列外：[LLM-06｜场景｜LLM 在运维与容灾中的落地：SRE 实战地图](https://zyaochen.github.io/llm-atlas/06-llm-for-sre/)：运维 Agent 的场景地图、自主等级和参考架构
- 📎 系列外：[LLM-17｜场景｜AIOps Agent 落地：基准、生产实践与工程模式](https://zyaochen.github.io/llm-atlas/17-aiops-agent/)：Agent 基准和变更护栏

## 已知局限与修订记录

1. **Agent 相关的文档和规范变化快**：协议和框架的条款核对于 2026 年 11 月。
2. **审批和技能验证的研究都是 2026 年的预印本**：未经同行评审，场景不是运维。
3. **TSG 的数字是 FixItFlow 论文转述的内部研究**：没有公开的原始数据。
4. **算例和示意账是虚构的**：只说明算法和读法。
5. **没有覆盖的部分**：多 Agent 协作、Agent 的成本核算、模型选型和评测方法。

修订记录：2026-11-29 初版。

## 参考文献

按正文首次引用顺序编号，资料核对于 2026 年 11 月。

[1] Betsy Beyer, Chris Jones, Jennifer Petoff, Niall Richard Murphy (eds.). Introduction. Site Reliability Engineering, 2016 [https://sre.google/sre-book/introduction/](https://sre.google/sre-book/introduction/)

[2] Srihari Unnikrishnan et al. FixItFlow: Automated Troubleshooting Guide Generation from Cloud Incidents. arXiv:2607.13035, 2026 [https://arxiv.org/pdf/2607.13035](https://arxiv.org/pdf/2607.13035)

[3] Anthropic. Building effective agents. 2024 [https://www.anthropic.com/research/building-effective-agents](https://www.anthropic.com/research/building-effective-agents)

[4] Nelson F. Liu et al. Lost in the Middle: How Language Models Use Long Contexts. TACL 2024, arXiv:2307.03172 [https://arxiv.org/pdf/2307.03172](https://arxiv.org/pdf/2307.03172)

[5] OWASP. Top 10 for LLM Applications 2025 [https://owasp.github.io/www-project-top-10-for-large-language-model-applications/assets/PDF/OWASP-Top-10-for-LLMs-v2025.pdf](https://owasp.github.io/www-project-top-10-for-large-language-model-applications/assets/PDF/OWASP-Top-10-for-LLMs-v2025.pdf)

[6] Anthropic. Mitigating the risk of prompt injections in browser use. 2025 [https://www.anthropic.com/research/prompt-injection-defenses](https://www.anthropic.com/research/prompt-injection-defenses)

[7] Sai Varun Kodathala, Prashanth Pollishetty, Jaylen Cargill. Approve What, Exactly? Effect Binding and Trusted Rendering for Agent Step-Up Authorization. arXiv:2610.21063, 2026 [https://arxiv.org/pdf/2610.21063](https://arxiv.org/pdf/2610.21063)

[8] Chris Jones. Effective Troubleshooting. Site Reliability Engineering, Ch.12, 2016 [https://sre.google/sre-book/effective-troubleshooting/](https://sre.google/sre-book/effective-troubleshooting/)

[9] Andrea Spadaccini. Being On-Call. Site Reliability Engineering, Ch.11, 2016 [https://sre.google/sre-book/being-on-call/](https://sre.google/sre-book/being-on-call/)

[10] Patrick Lewis et al. Retrieval-Augmented Generation for Knowledge-Intensive NLP Tasks. NeurIPS 2020, arXiv:2005.11401 [https://arxiv.org/pdf/2005.11401](https://arxiv.org/pdf/2005.11401)

[11] Anthropic. Effective context engineering for AI agents. 2025 [https://www.anthropic.com/research/effective-context-engineering-for-ai-agents](https://www.anthropic.com/research/effective-context-engineering-for-ai-agents)

[12] Athira Gopal, Ashwanth Krishnan. How Far Can Root Cause Analysis Go on Real-World Telemetry Data? arXiv:2607.13548, 2026 [https://arxiv.org/pdf/2607.13548](https://arxiv.org/pdf/2607.13548)

[13] Model Context Protocol. Architecture overview (spec version 2026-07-28) [https://raw.githubusercontent.com/modelcontextprotocol/modelcontextprotocol/main/docs/docs/2026-07-28/learn/architecture.mdx](https://raw.githubusercontent.com/modelcontextprotocol/modelcontextprotocol/main/docs/docs/2026-07-28/learn/architecture.mdx)

[14] Kubernetes. Using RBAC Authorization [https://kubernetes.io/docs/reference/access-authn-authz/rbac/](https://kubernetes.io/docs/reference/access-authn-authz/rbac/)

[15] AWS. Security best practices in IAM. AWS IAM User Guide [https://docs.aws.amazon.com/IAM/latest/UserGuide/best-practices.html](https://docs.aws.amazon.com/IAM/latest/UserGuide/best-practices.html)

[16] Uchi Uchibeke. Before the Tool Call: Deterministic Pre-Action Authorization for Autonomous AI Agents. arXiv:2603.20953, 2026 [https://arxiv.org/pdf/2603.20953.pdf](https://arxiv.org/pdf/2603.20953.pdf)

[17] Anthropic. Claude Code settings reference [https://code.claude.com/docs/en/settings-reference](https://code.claude.com/docs/en/settings-reference)

[18] Alfredo Metere. Skills as Verifiable Artifacts: A Trust Schema and a Biconditional Correctness Criterion for Human-in-the-Loop Agent Runtimes. arXiv:2605.00424, 2026 [https://arxiv.org/pdf/2605.00424](https://arxiv.org/pdf/2605.00424)

[19] Kai Greshake et al. Not what you've signed up for: Compromising Real-World LLM-Integrated Applications with Indirect Prompt Injection. AISec 2023, arXiv:2302.12173 [https://arxiv.org/pdf/2302.12173.pdf](https://arxiv.org/pdf/2302.12173.pdf)

[20] Model Context Protocol. Specification (draft): Server, Tools [https://raw.githubusercontent.com/modelcontextprotocol/modelcontextprotocol/main/docs/specification/draft/server/tools.mdx](https://raw.githubusercontent.com/modelcontextprotocol/modelcontextprotocol/main/docs/specification/draft/server/tools.mdx)

[21] OpenAI. Guardrails and human review. OpenAI API docs [https://developers.openai.com/api/docs/guides/agents/guardrails-approvals](https://developers.openai.com/api/docs/guides/agents/guardrails-approvals)

[22] AWS. aws:approve – Pause an automation for manual approval. AWS Systems Manager User Guide [https://docs.aws.amazon.com/systems-manager/latest/userguide/automation-action-approve.html](https://docs.aws.amazon.com/systems-manager/latest/userguide/automation-action-approve.html)

[23] Oliver Barrett, Aaron Joyner, Rory Ward. Design for Least Privilege. Building Secure and Reliable Systems, Ch.5, 2020 [https://google.github.io/building-secure-and-reliable-systems/raw/ch05.html](https://google.github.io/building-secure-and-reliable-systems/raw/ch05.html)

[24] Jeremiah Spradlin, Mark Lodato. Deploying Code. Building Secure and Reliable Systems, Ch.14, 2020 [https://google.github.io/building-secure-and-reliable-systems/raw/ch14.html](https://google.github.io/building-secure-and-reliable-systems/raw/ch14.html)

[25] Kubernetes. Auditing [https://kubernetes.io/docs/tasks/debug/debug-cluster/audit/](https://kubernetes.io/docs/tasks/debug/debug-cluster/audit/)

[26] SLSA. SLSA v1.0 Requirements [https://slsa.dev/spec/v1.0/requirements/](https://slsa.dev/spec/v1.0/requirements/)

[27] Regulation (EU) 2024/1689 (AI Act), Article 14: Human oversight [https://aiact.annotated.nl/en/aiact/art/14/](https://aiact.annotated.nl/en/aiact/art/14/)

[28] Google Cloud. Using SRE and disaster recovery testing principles in production. Google Cloud Blog [https://cloud.google.com/blog/products/management-tools/shrinking-the-time-to-mitigate-production-incidents](https://cloud.google.com/blog/products/management-tools/shrinking-the-time-to-mitigate-production-incidents)

---

上一篇：[SRE-24｜AI 时代｜从 AIOps 到 Agent：异常检测、根因定位、自动修复的真实水平](./24-aiops-to-agents.md) · [目录](./README.md) · 下一篇：[SRE-26｜AI 时代｜SRE 的下一个十年：角色、技能与组织](./26-next-decade.md)
