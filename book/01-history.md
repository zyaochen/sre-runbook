# SRE-01｜地基｜SRE 是怎么来的：运维、DevOps 到 SRE 的分工演进

> **一句话**：二十年里岗位改了好几次名字，每一次分工演进都在回答同一个问题：可靠性由谁负责、用什么规则在“快”和“稳”之间做取舍。SRE 的贡献是把这条规则写成了数（SLO、错误预算、50% 上限），后面的平台工程把执行这条规则的闭环做成了产品。
>
> 🎯 **这篇文档解决什么问题**：SRE、DevOps、平台工程这几个名字常被混着用，招聘和组织调整时也常常只是换个团队名。这篇按时间把几次分工演进摆开，说明每一次到底改了什么：可靠性由谁负责，用什么规则在“快”和“稳”之间取舍。
>
> 使用方式：第 1–4 章讲从运维到 SRE 的变化，第 5–6 章讲 SRE 写下的几条硬规则，第 7–9 章讲 SRE 与 DevOps、DORA、平台工程的关系，第 10 章用三起公开事故收尾；想直接对照自己团队的，先看第 11 章的反模式和第 12 章的清单。不需要预备知识。文中公开数据核对于 2026 年 11 月。

## 导读 · 先给结论

- **传统运维的冲突出在分工上**：开发团队要快，运维团队要稳，两边最常冲突的地方就是软件能多快上线 [[1]](https://sre.google/sre-book/introduction/)；系统变复杂、流量变大，事件和变更跟着增加，运维团队只能加人去吸收 [[1]](https://sre.google/sre-book/introduction/)。

- **SRE 的定义是"让软件工程师来设计一个运维团队"** [[1]](https://sre.google/sre-book/introduction/)。Google 的 SRE 里 50–60% 按标准软件工程师流程招聘，其余 40–50% 接近软件工程师水平、另有系统或网络专长 [[1]](https://sre.google/sre-book/introduction/)；SRE 的人数随系统规模亚线性增长 [[1]](https://sre.google/sre-book/introduction/)。

- **SRE 把取舍规则写成了数**：运维工作合计不超过 50% [[1]](https://sre.google/sre-book/introduction/)；错误预算等于 1 减可用性目标，99.99% 的服务允许 0.01% 不可用 [[1]](https://sre.google/sre-book/introduction/)。目标从"零故障"变成"把预算花在最大的发布速度上" [[1]](https://sre.google/sre-book/introduction/)。

- **DORA 用五个指标同时量吞吐和不稳定**：变更前置时间、部署频率、失败部署恢复时间量吞吐，变更失败率和部署返工率量不稳定 [[2]](https://dora.dev/guides/dora-metrics/)。速度和稳定写进同一组指标，就能一起看、一起比。

- **改名改不了结果**：把团队改叫 DevOps 或 SRE，运维结果不会因此变好 [[3]](https://charity.wtf/p/bring-back-ops-pride)。要变的是规则：谁对可靠性负责，按什么数决定停还是发。

全书把可靠性当一本账来记：目标、现状、差距、闭环。这一篇讲的是这本账为什么要记。从传统运维到 DevOps、SRE、平台工程，岗位改了好几次名字，每一次都在回答同一个问题：可靠性由谁负责，用什么规则在"快"和"稳"之间取舍。SRE 第一次把这条规则写成了数，平台工程把执行规则的闭环做成了内部产品。SRE-02 起，四栏逐一展开。

![二十年换了几次名字，账的问题一直在](assets/01-history/fig-01.svg)

| 章节 | 回答的问题 |
|---|---|
| 第 1 章 · 传统运维的冲突来自分工本身 | 开发和运维为什么总在发布上冲突，人力为什么线性增长 |
| 第 2 章 · DevOps 先拆掉了开发和运维之间的墙 | 2009 年前后改变了什么，留下了什么空位 |
| 第 3 章 · SRE 是让软件工程师来设计运维团队 | SRE 怎么招人、怎么干活，为什么人数能亚线性增长 |
| 第 4 章 · 50% 上限 | toil 是什么，上限怎么算、超了怎么办 |
| 第 5 章 · 错误预算 | 预算怎么把"快与稳"的争论变成查账 |
| 第 6 章 · 值班和应急 | 值班强度、playbook 和复盘各有什么数 |
| 第 7 章 · SRE 与 DevOps | 两者是什么关系，SRE 怎么介入一个服务 |
| 第 8 章 · DORA | 五个指标量什么，和 SLO 怎么配合 |
| 第 9 章 · 平台工程 | 平台团队接手了闭环的哪一段 |
| 第 10 章 · 三次公开事故 | 公开复盘里能看到哪些规则还缺着 |
| 第 11 章 · 反模式与边界 | 常见的错用和这套方法管不到的地方 |
| 第 12 章 · Runbook | 给团队做一次分工体检的清单 |

## 第 1 章 · 传统运维的冲突来自分工本身，和人的好坏无关

### 1.1 开发与运维的目标天然相反

SRE 书开篇描述的传统分工是：开发团队负责做功能、上线，运维团队（系统管理员）负责让系统跑起来。两个团队的背景、技能、激励都不同，于是常常冲突，最显眼的冲突点是软件能多快发布到生产 [[1]](https://sre.google/sre-book/introduction/)。

冲突的来源是激励。开发团队按交付了多少功能被评价，每一次延迟发布都意味着功能晚到用户手里；运维团队按出了多少故障被评价，而每一次发布都是一次变更，每一次变更都可能带来故障。从运维的位置看，变更越少越安全；从开发的位置看，发布越快越好。两个团队各自理性，合在一起就是对立。

对立会演化出两种常见的形态。一种是运维加关卡：上线评审、发布窗口、变更审批一层层加上去，发布变慢。另一种是开发绕过关卡：把一次功能拆成"配置调整""实验开关"之类不需要审批的名目，审批形同虚设。SRE 书描述过这两种形态，把这种局面称为开发与运维的割裂（dev/ops split）[[1]](https://sre.google/sre-book/introduction/)。

由此看，问题不在于哪个团队的人更负责：只要激励一边是速度、一边是稳定，又没有一条双方都认的取舍规则，换一批人还会吵起来。

### 1.2 人力随规模线性增长

传统运维的第二个问题是人力。SRE 书的描述是：系统的复杂度和流量增长，事件和变更随之增加，运维团队也就跟着扩大，去吸收多出来的工作 [[1]](https://sre.google/sre-book/introduction/)。工作模式是"发现问题、人工处理、恢复"，每一个新事件都要一个人去处理，工作量和人数之间没有杠杆。

一个示意算例：服务规模涨 10 倍，每天的部署从 10 次涨到 100 次，告警和工单也大致按比例增加。如果所有处理都靠人，原来 5 个人的运维团队就要接近 50 个人。招聘、培训和管理的成本跟着上来，而这 50 个人依然只能在故障发生后响应，不能让故障变少。

SRE 书对此的判断是：没有持续的工程投入，运维负载会不断增加，团队需要更多的人才能跟上工作量 [[1]](https://sre.google/sre-book/introduction/)。线性增长不是管理不善的结果，是"靠人吸收工作"这种做法的必然结果。

### 1.3 变更是最大的风险来源

SRE 书给了一个数：大约 70% 的故障来自对线上系统的变更 [[1]](https://sre.google/sre-book/introduction/)。从这个数出发，最直接的推论是"少发布"。

少发布有两个隐藏的代价。第一是变更堆积：按月或按季度发布，每次发布就包含几周到几个月的改动，出了问题很难定位是哪一处，回滚也要连带撤掉大量无关的改动。第二是反馈变慢：改动要等很久才到用户手里，用户遇到的问题也要很久才回到开发者手里，那时写代码时的上下文已经淡了。

SRE 书给的方向是相反的：用渐进式发布、快速而准确地发现问题、出问题时安全地回滚，来管理变更的风险 [[1]](https://sre.google/sre-book/introduction/)。变更的数量不必减，每次变更的影响面要可控。这一点 SRE-09 专门展开。

| 做法 | 短期效果 | 长期代价 |
|---|---|---|
| 少发布、大批量 | 变更次数少，看起来稳 | 单次风险大，定位难，回滚连带多 |
| 多发布、小批量、可回滚 | 变更次数多 | 需要自动化发布、灰度和回滚 |
| 绕过审批 | 发布快 | 风险不可见，出了事说不清 |

传统分工缺的是规则：谁对可靠性负责、按什么数在快和稳之间取舍，都没写下来。后面几次演进，都在补这条规则。

## 第 2 章 · DevOps 先拆掉了开发和运维之间的墙

### 2.1 2009 年的两件事

2009 年 6 月，John Allspaw 和 Paul Hammond 在 O'Reilly Velocity 大会上做了一场演讲，题目是《10+ Deploys Per Day: Dev and Ops Cooperation at Flickr》[[4]](https://www.kitchensoap.com/2009/06/23/slides-for-velocity-talk-2009/)。在多数团队还把"发布"当作需要层层审批的风险事件时，Flickr 讲的是每天部署十次以上，开发和运维一起为结果负责。同年，第一届 devopsdays 在比利时根特举办 [[5]](https://devopsdays.org/about/)，DevOps 这个词从这里开始流传。

这场演讲挑战的是一个默认假设：发布越频繁，系统越不稳定。Flickr 的经验说明，问题不在发布的次数，在于发布的方式。

### 2.2 Flickr 的两个要素：工具和文化

dev2ops 对这场演讲的总结是，开发和运维的紧密协作靠两个要素：工具和文化 [[6]](http://dev2ops.org/2009/06/10-deploys-per-day-dev-and-ops-cooperation-at-flickr/)。

工具一侧，是自动化的构建、一键部署、共享的指标和版本控制，以及用功能开关把"部署"和"发布"分开。部署一次如果要一小时手工操作，每天十次就不现实；如果是一条命令、几分钟，频繁部署才成为可能。

文化一侧，是互相尊重、互相信任、对失败的健康态度，以及不互相指责。开发要懂运维关心什么，运维也要懂开发在改什么，出了问题双方一起修，而不是先找是谁的责任。

### 2.3 DevOps 的方法沉淀

2010 年，Jez Humble 和 David Farley 出版了《Continuous Delivery》，把构建、测试、部署自动化的做法系统化 [[7]](https://continuousdelivery.com/about/)。它的核心主张是：发布的风险主要来自大批量、不可控的变更，把变更拆小、每一步都可以快速回滚，频繁发布反而降低总体风险。

SRE 书把 DevOps 的核心原则概括为三条：IT 职能参与系统设计和开发的每个阶段，重度依赖自动化而不是人力，把工程实践和工具用到运维任务上；并指出这三条和 SRE 的许多原则一致 [[1]](https://sre.google/sre-book/introduction/)。

后来的《The DevOps Handbook》把 DevOps 的基础原则归纳为"三步工作法"：流动、反馈、持续学习与实验 [[8]](https://itrevolution.com/articles/three-ways-revisited-devops-handbook/)。流动关心从需求到上线的整条路径是否顺畅；反馈关心问题能不能尽早被看见；持续学习关心团队能不能从失败和实验里改进。三步首尾相接：流动带来变更，变更产生反馈，反馈推动学习，学习又改善流动。

![DevOps 三步工作法各管一段反馈](assets/01-history/fig-03.svg)

### 2.4 DevOps 留下的空位

DevOps 拆掉了开发和运维之间的墙，团队可以频繁发布 [[6]](http://dev2ops.org/2009/06/10-deploys-per-day-dev-and-ops-cooperation-at-flickr/)。CI/CD 流水线、基础设施即代码、自动化测试也逐渐成为标准配置。但 DevOps 是一组原则和文化，它没有规定两件事。

第一，取舍按什么标准。开发和运维坐到一起以后，仍然要面对"这次发布值不值得冒这个风险"。没有标准时，判断就落回个人偏好：激进的人觉得出了事回滚就行，保守的人觉得宁慢勿乱，同一个团队在不同时期也可能做出相反的决定。

第二，可靠性要到多少。"共同负责"是一个态度，不是一个目标。双方对"系统应该有多可靠"可能理解不同，没有一个数，讨论就停在"冷"和"热"的争论上，没有温度计。

DevOps 补上了反馈的速度，留下的空位是一个可量化的可靠性目标和一条按数取舍的规则。SRE 接着补的就是这一格。

## 第 3 章 · SRE 是让软件工程师来设计运维团队

### 3.1 一个七人的生产团队

SRE 书的引言里，Ben Treynor 回忆：2003 年他加入 Google，被安排管理一个七名工程师的"生产团队"，而他之前的职业经历全是软件工程 [[1]](https://sre.google/sre-book/introduction/)。他于是按软件工程师的方式来设计这个团队，后来把它概括成一句话："SRE 就是让一个软件工程师来设计一个运维团队时会发生的事。" [[1]](https://sre.google/sre-book/introduction/)

这句话的含义是：运维问题首先当作工程问题来解，加人和加流程排在后面。

### 3.2 招什么人，干什么活

招聘上，Google 的 SRE 里 50–60% 是按标准软件工程师流程招进来的，另外 40–50% 是接近软件工程师水平、并且具备一些额外技术能力（最常见的是 UNIX 系统内部和网络）的人 [[1]](https://sre.google/sre-book/introduction/)。两类人的共同点是会写代码，而且不愿意重复做同一件手工的事。

职责上，一个 SRE 团队负责所支持服务的可用性、延迟、性能、效率、变更管理、监控、应急响应和容量规划 [[1]](https://sre.google/sre-book/introduction/)。这份清单和传统运维差别不大，差别在执行方式：遇到重复的手工操作，SRE 的第一反应是写软件把它消掉；遇到服务本身的问题，SRE 会直接去改服务的代码或配置。

SRE 书的说法是：SRE 直接修改代码，追求让 Google 的系统自己运转，所以 SRE 团队既创新快，又能接受大量变更 [[1]](https://sre.google/sre-book/introduction/)。这一点和传统运维正好相反：变更的风险不再靠"少变"来控制，而是靠"变了以后能快速发现、快速恢复"来控制。

| 维度 | 传统运维 | SRE |
|---|---|---|
| 人员背景 | 系统管理员 | 软件工程师为主 |
| 重复工作 | 人工处理，或写脚本 | 写软件消掉，计入 toil 并设上限 |
| 对变更的态度 | 尽量少变 | 接受变更，靠预算和自动回滚控风险 |
| 人力和规模 | 线性增长 | 亚线性增长 |

### 3.3 人数为什么能亚线性增长

SRE 书说，运行、维护和改进一个系统所需的 SRE 人数，随系统规模亚线性增长 [[1]](https://sre.google/sre-book/introduction/)；用运维导向的团队支持同一个服务，需要的人要多得多 [[1]](https://sre.google/sre-book/introduction/)。

机制在于工作的形态。传统运维的处理是"一个事件、一个人、一次处理"，事件翻倍，人手就要翻倍。SRE 的做法是把能自动处理的那部分写成软件：自动扩容消化容量不足，自动回滚消化坏发布，告警降噪消化无效告警，人只在自动化处理不了的时候介入。软件一旦写好，处理一万次和处理一次的边际成本相差不大，新增的人力主要用来维护和改进这些软件。

![运维人力线性涨，SRE 追求亚线性](assets/01-history/fig-02.svg)

亚线性有前提：工程时间必须真的被留出来。如果 SRE 每天都在处理工单和告警，就没有时间写软件，人数照样线性增长。第 4 章的 50% 上限就是为了保住这部分时间。

### 3.4 人员在开发和 SRE 之间流动

SRE 书还提到一个组织上的设计：产品开发团队和 SRE 团队之间可以方便地互相转岗，这让整个组织得到交叉培训，开发工程师也能从中学到在大规模下构建分布式系统的经验 [[1]](https://sre.google/sre-book/introduction/)。由此看，可靠性的知识不只沉淀在 SRE 团队里：做过 SRE 的人回到开发团队，写代码时会先想这个模块在线上怎么坏、坏了怎么恢复。

### 3.5 三本书和一次改版

SRE 的做法在 2016 年出版的《Site Reliability Engineering》里第一次系统成书 [[9]](https://sre.google/sre-book/preface/)。2018 年的《The Site Reliability Workbook》更偏实践，讲怎样在不同组织里落地这些原则 [[10]](https://sre.google/workbook/table-of-contents/)。《Building Secure & Reliable Systems》把讨论扩展到安全与可靠性的关系 [[11]](https://sre.google/books/)。

Google 的 SRE 书目页面还列出了完全重写的第二版：讨论初版之后十年里 SRE 实践的演变，包括 AI 怎样改变现代生产环境 [[11]](https://sre.google/books/)。核心原则没有变，执行这些原则的环境从自建机房变成了云和容器，执行者里也开始出现软件 Agent，这是本书第三、四部分的内容。

### 3.6 SRE 和 DevOps 的区别在约束

DevOps 告诉团队开发和运维应该合作、自动化重要、反馈要快，这些都对，但遇到具体的发布决定，它没有给出判断标准。SRE 给出的是带数字的约束：

- 运维工作合计不超过 50%，超了就把工作退回给开发团队 [[1]](https://sre.google/sre-book/introduction/)；
- 可靠性目标写成 SLO，目标的反面是错误预算，预算有余就可以发，花完就停 [[1]](https://sre.google/sre-book/introduction/)。

规则写成数，才能在几十上百个团队之间复制：每个团队按同一套标准判断，不必每次重新协商。作者的判断是，SRE 和 DevOps 的分界不在工具和文化，而在这几条可以核对的约束。

SRE 让软件工程师来做运维，并把取舍规则写成了数：50% 上限、SLO 和错误预算。接下来两章看这两条规则各自怎么算。

## 第 4 章 · 50% 上限把"工程时间"写成了硬约束

SRE 写下的第一条硬规则是一个比例：所有 SRE 的运维类工作（工单、值班、手工任务等）合计不超过 50% [[1]](https://sre.google/sre-book/introduction/)。超出的部分，按 SRE 书的做法，要转回给产品开发团队 [[1]](https://sre.google/sre-book/introduction/)。这条线保护的是写软件的时间，第 3 章说的亚线性增长靠的就是这部分时间。

### 4.1 什么是 toil

不是所有运维工作都算 toil。SRE 书的定义是：与运行生产服务相关、往往是手工的、重复的、可以自动化的、战术性的、没有长期价值的、并且随服务增长而线性增长的工作 [[12]](https://sre.google/sre-book/eliminating-toil/)。

| 特征 | 判断方法 |
|---|---|
| 手工 | 需要人去执行，哪怕只是运行一个脚本 |
| 重复 | 第二次、第三次还是同样的操作 |
| 可自动化 | 机器能做得一样好，不需要人的判断 |
| 战术性 | 被事件驱动、打断式的，不是事先规划的 |
| 没有长期价值 | 做完以后服务没有任何持久的改进 |
| 随服务线性增长 | 流量或实例数翻倍，这项工作也翻倍 |

不符合这些特征的工作就不是 toil。开会、定目标、写文档这类工作，SRE 书把它们叫作杂项开销（overhead），它们不直接和运行生产服务绑定；重构告警、改发布流程、写自动化框架这类工程工作，做完以后服务持久变好，也不算 toil [[12]](https://sre.google/sre-book/eliminating-toil/)。

这个定义的用处在于判断一项工作该不该继续由人来做。同一类数据库主从切换，每次都要人登录、确认、执行，它就是 toil；把确认和执行写成自动化，以后只在异常情况下需要人介入，剩下的人工部分就不再随规模增长。

### 4.2 平均 33%，个体从 0% 到 80%

Google 对 SRE 的季度调查显示，花在 toil 上的平均时间约为 33%，低于 50% 的目标 [[12]](https://sre.google/sre-book/eliminating-toil/)。平均值掩盖了个体差异：有的 SRE 报告 0% toil，做的是没有值班的纯开发项目；有的报告 80% [[12]](https://sre.google/sre-book/eliminating-toil/)。

toil 的来源，SRE 们报告的第一位是中断，即非紧急的服务相关消息和邮件；其次是值班时的紧急响应；再次是发布和推送 [[12]](https://sre.google/sre-book/eliminating-toil/)。

![上限 50%，平均 33%，但个体从 0% 到 80%](assets/01-history/fig-04.svg)

平均值在上限以内，不说明每个人都在上限以内，toil 要按人统计。一个推论是：团队报告"平均 33%"时，还应该同时报告最高的那个人是多少，以及他为什么那么高。

### 4.3 轮班先占掉一块下限

值班本身就给 toil 设了一个下限。SRE 书的算法是：6 个人的轮换里，每人每 6 周至少有 2 周在值班和处理中断，所以 toil 的下限是 2/6 = 33% [[12]](https://sre.google/sre-book/eliminating-toil/)。按同样的轮换方式示意推算：8 个人时下限是 2/8 = 25%，4 个人时是 2/4 = 50%。

| 轮换人数 | 每轮值班周数 | toil 下限 |
|---|---|---|
| 4 | 2 / 4 | 50%（示意） |
| 6 | 2 / 6 | 33% |
| 8 | 2 / 8 | 25%（示意） |

这张表解释了一个常见的困境：4 个人支撑一个关键服务，单是轮班就占掉一半时间，再加上工单和发布，50% 的上限在结构上就守不住。可选的路有三条：扩大轮换、减少值班要处理的中断、或者承认这个团队暂时做不了工程项目。每一条都有成本，需要写下来让负责人选。

### 4.4 超过 50% 时怎么办

SRE 书给的办法是监控 SRE 实际做了多少运维工作，把超出的部分转回给产品开发团队：把 bug 和工单分派给开发经理，让开发工程师加入值班轮换，直到运维负载回落到 50% 以下 [[1]](https://sre.google/sre-book/introduction/)。规则的逻辑是：SRE 的价值在于用工程消掉运维工作，如果一半以上的时间在处理工单和告警，这个价值就没有发挥出来，团队会退回传统运维。

一个示意算例。6 人 SRE 团队，每人每周 40 小时，团队每周共 240 小时，50% 上限是 120 小时。统计一周的实际工时：

- 工单：90 小时
- 值班：每周两人值班，各 40 小时，共 80 小时
- 合计：90 + 80 = 170 小时

占比 170 ÷ 240 = 70.8%，超出上限 20.8 个百分点，折合每周 50 小时。

```python
total_hours = 6 * 40
toil_hours = 90 + 80
share = toil_hours / total_hours * 100
over = share - 50
print(f"toil {share:.1f}%, over by {over:.1f} points = {over / 100 * total_hours:.0f} h/week")
```

```text
toil 70.8%, over by 20.8 points = 50 h/week
```

几种处理方式的效果如下（示意）：

| 方式 | 调整后 toil | 占比 | 代价 |
|---|---|---|---|
| 把 50 小时工单转回开发 | 40 + 80 = 120 小时 | 120 ÷ 240 = 50.0% | 开发团队要接手自己服务的日常操作 |
| 扩到 9 人，工时 360 小时 | 170 小时 | 170 ÷ 360 = 47.2% | toil 的绝对量没变，只是被人头稀释 |
| 每周只排一人值班 | 90 + 40 = 130 小时 | 130 ÷ 240 = 54.2% | 仍超上限，单人值班承受的事件更多 |
| 转回 45 小时工单，并扩到 7 人 | 45 + 80 = 125 小时 | 125 ÷ 280 = 44.6% | 两种代价都要付一部分 |

![轮班人数决定 toil 下限：6 人 33%，8 人 25%](assets/01-history/fig-05.svg)

哪种方式合适取决于业务。这个算例想说明的是：toil 超标靠事先写好的规则和组织动作解决；靠个人加班消化，70.8% 会变成常态。

### 4.5 toil 太多，人会停滞

SRE 书列出 toil 过多的几种危害，第一条是职业停滞：花在项目上的时间太少，职业发展就会放慢甚至停下；必要且影响大的脏活会得到认可，但一个人不能靠脏活建立职业 [[12]](https://sre.google/sre-book/eliminating-toil/)。由此看，50% 上限同时保护两样东西：服务的工程投入，以及做这份工作的人的成长空间。

### 4.6 一个外部数据点

Catchpoint 的《The SRE Report 2025》称，受访者报告的 toil 占比中位数在连续五年下降后回升，从 2024 年的 25% 升到 30%，报告由此提出了 AI 对日常工作量影响的疑问 [[13]](https://www.catchpoint.com/press-releases/the-sre-report-2025-highlighting-critical-trends-in-site-reliability-engineering)。

这个数和 Google 的 33% 不能直接比。Google 的数是内部 SRE 的季度调查，Catchpoint 的数是行业问卷的中位数，样本、定义和计数方式都不同。能说的是：在这份问卷的口径里，toil 没有因为工具变多而自动下降。

50% 上限是 SRE 写下的第一条硬规则：toil 超了，按事先写好的办法把工作转回或调整人力，不靠个人加班消化。

## 第 5 章 · 错误预算把"快与稳"的争吵变成查账

错误预算是 SRE 对"稳定还是速度"这个冲突的直接回答。SLO 定下允许多少不可用，没有用掉的那部分就可以拿来发布、做实验、承担有风险的变更。争论的对象从"这个变更危不危险"变成了"账上还剩多少"。

### 5.1 定义与基本算术

SRE 书的定义是：可用性目标定下来以后，错误预算就是 1 减去这个目标；99.99% 可用的服务，就是 0.01% 不可用 [[1]](https://sre.google/sre-book/introduction/)。比例乘以窗口长度，就是允许的不可用时间。以 30 天窗口为例，99.9% 的目标对应 0.1% 的预算，每月允许 43.2 分钟不可用 [[14]](https://sre.google/sre-book/availability-table/)。

换算成分钟以后，预算可以直接和一次操作的风险放在一起比。示意：一次发布按历史平均会带来 3 分钟的错误率升高，发布后排查和回滚平均再花 5 分钟，这次发布的风险成本就是 8 分钟，可以直接和剩余预算比较。

预算怎么花由团队的策略决定：可以攒着只发紧急修复，也可以用来支撑快速迭代。预算花完，就停下风险操作，等窗口滚动、预算恢复。"要不要发布"这个问题，变成了"预算还够不够"。

### 5.2 为什么 100% 不是目标

SRE 书的观察是，100% 对几乎所有系统都是错误的可靠性目标，心脏起搏器和防抱死刹车系统是少数例外 [[1]](https://sre.google/sre-book/introduction/)。理由在用户那一侧：用户通常察觉不到"高可靠"和"极高可靠"之间的区别，因为他们的体验被更不可靠的部分主导，比如蜂窝网络或者他们手里的设备 [[15]](https://sre.google/sre-book/embracing-risk/)。

目标定得过高有两个后果。一是工程投入花在了用户感受不到的那部分可靠性上。二是目标长期达不到，团队要么不断加班补差，要么干脆不再跟踪目标，错误预算这套激励随之失效。SLO 应当从用户能察觉的可靠性出发来定，SRE-02 展开这部分算法。

### 5.3 激励统一，决定可以下放

有了错误预算，SRE 的目标就不再是"零故障"：SRE 和产品开发一起，把错误预算花在获得最大的功能发布速度上 [[1]](https://sre.google/sre-book/introduction/)。故障从一件绝对的坏事，变成了创新过程中被允许、被记账的一部分。预算有余，发布继续；预算用完，先稳定系统。

作者的推论是，这个转变也让决定可以下放。没有预算时，大的发布要由负责人权衡拍板；有了预算，只要预算算得准、跟踪得及时，团队自己就能回答"还能不能发"。下放的前提是预算策略已经事先签了字，SRE-02 第 8 章给出策略的写法。

### 5.4 算例：剩下 13.2 分钟还能发几次

示意：某服务 SLO 99.9%，30 天窗口。

$$(1 - 0.999) \times 30 \times 24 \times 60 = 0.001 \times 43200 = 43.2 \text{ 分钟}$$

本月到目前为止：

- 已发生的故障用掉 30 分钟，剩余 43.2 − 30 = 13.2 分钟；
- 月底前计划发布新功能；
- 按历史数据，这类发布平均带来 5 分钟的中断或错误率升高。

13.2 ÷ 5 = 2.64，向下取整是 2：还能再发两次这样的功能，第三次就会超支，要推到下个窗口。

```python
remaining_budget = 43.2 - 30
cost_per_deploy = 5
max_deploys = int(remaining_budget / cost_per_deploy)
left = remaining_budget - max_deploys * cost_per_deploy
print(f"remaining {remaining_budget:.1f} min, {max_deploys} deploys, {left:.1f} min left")
```

```text
remaining 13.2 min, 2 deploys, 3.2 min left
```

![错误预算让发布决定变成查账](assets/01-history/fig-06.svg)

这个算例把"稳定性目标"变成了一个可以枚举的决定。没有预算时，"发不发"要去问负责人，经过一轮讨论和猜测；有了预算，团队知道确切的余量，自己就能做决定。

### 5.5 前提和边界

错误预算有两个前提：一是有一个明确、被团队认同的 SLO；二是对实际可用性有准确的测量。SLO 没写清，或者测量口径飘忽，查账就没有意义。口径、窗口和燃烧率的算法在 SRE-02。

错误预算也不是对所有系统都同样好用。SRE 书提醒，Google 的大多数产品运行在出了问题不会直接危及生命的环境里，所以有这种灵活性 [[16]](https://sre.google/sre-book/lessons-learned/)。一个推论是：故障代价越高的系统，预算越小，预算策略越要事先和业务方签字，不要等预算花完再去解释为什么停发布。

错误预算把 SLO 这个目标换算成一段可以花的时间，发不发布就变成了查账。SRE-02 会把这笔账的算法完整展开。

## 第 6 章 · 值班和应急在 SRE 里也有数

错误预算把发布决定变成查账，值班和应急也被 SRE 写成了几个数：一个班次处理多少事件、事先准备 playbook 能把恢复时间缩短多少、监控只产生哪几类输出。

### 6.1 一个班次最多两个事件

SRE 书的标准是：SRE 处于运维值班时，平均每 8–12 小时的班次最多收到两个事件 [[1]](https://sre.google/sre-book/introduction/)。书里给的理由是，这个量让值班工程师有时间把事件处理得准确、快速，做清理、恢复服务，并写复盘；事件再多，问题就来不及彻底调查。

这个数是平均上限，不是保证。某一班来了 4 个事件，说明那天系统状况差；连续几周平均每班 4 个，就说明服务的可靠性或者告警设计出了问题，要按第 4 章的规则把工作转回开发，或者先修告警。

### 6.2 事先写好 playbook，恢复时间约缩短为三分之一

SRE 书说，事先想好并把最佳做法写进 playbook，和临场发挥相比，平均恢复时间（MTTR）大约改善 3 倍；什么都懂的英雄式值班工程师也能把事做完，但带着 playbook、练过的值班工程师做得好得多 [[1]](https://sre.google/sre-book/introduction/)。

playbook 的价值在可执行。一份针对"队列堆积超过阈值"的 playbook，至少要写清：

- 怎么确认是这个故障：看哪几个指标，阈值是多少；
- 最常见的几个原因和各自的排查命令；
- 恢复步骤，先止损（如切流、限流、回滚），再根治；
- 恢复后要验证什么，要补哪些行动项。

写清楚了，第一次值班的人和半夜被叫醒的人都能照着做，这是 3 倍改善的来源。SRE-25 讨论 playbook 怎样进一步变成可执行的知识。

### 6.3 监控只产生三类输出

SRE 书的监控原则是：监控不应该要求人去解读告警域里的任何部分，解读交给软件，人只在需要行动时被通知 [[1]](https://sre.google/sre-book/introduction/)。有效的监控输出只有三类：

| 输出 | 含义 | 谁来处理 |
|---|---|---|
| 告警（alert） | 需要人立即行动 | 值班工程师，立即 |
| 工单（ticket） | 需要人行动，但不必立即 | 工单系统，几天内 |
| 日志（logging） | 不需要任何人看，供事后排查 | 需要时再查 |

这个三分法直接降低告警疲劳。把所有异常都发成告警，值班工程师很快会麻木，响了就关；只让真正需要立即行动的事件发告警，其他分流到工单和日志，告警才会重新被信任。SRE-06 讲燃烧率告警，就是在这个原则下决定"什么值得叫醒人"。

### 6.4 值班强度和复盘文化

SRE 书把值班列为许多运维和工程团队必须承担的一项关键职责 [[17]](https://sre.google/sre-book/being-on-call/)。值班安排有一个两难：轮换的人越少，每个人值班越频繁、越疲惫；轮换的人越多，每个人对系统越生疏，招人和培训的成本也越高。

两难没有现成的解法，能缓解它的是复盘。在 Google 的规模和变更速度下，事件和故障是不可避免的 [[18]](https://sre.google/sre-book/postmortem-culture/)；从每次故障里学到东西，故障才会变少，值班压力才会下降。复盘要无责：指责的氛围会让事件和问题被藏起来，组织的风险反而变大 [[18]](https://sre.google/sre-book/postmortem-culture/)。SRE 书这一章的题记是"失败的代价是教育" [[18]](https://sre.google/sre-book/postmortem-culture/)。复盘的写法和行动项怎样闭环，见 SRE-08。

### 6.5 值班制度成立的三个条件

值班的规则要能执行，至少需要三个条件同时成立：

1. **服务本身足够可靠**。每班都是五六个事件时，再好的流程也撑不住，应该先按 SRE-04 的方法定位和修复可靠性问题，而不是要求工程师多扛。
2. **playbook 和工具到位**。没有 playbook，每次都从头排查，恢复时间长，事件就会堆积；监控和告警不好，值班工程师就得自己去盯。
3. **组织给时间和资源**。复盘要有人参加，行动项要有人做、有时间做，值班工程师反映的问题要有人回应。表面认同、实际年年搁置，规则就只停在文档里。

到这里，SRE 写下的几条规则都是可以核对的数：toil 不超过 50%，错误预算等于 1 减 SLO，一个班次平均不超过两个事件。它们是账上"闭环"一栏最早的条目。

## 第 7 章 · class SRE implements interface DevOps：两者是实现与接口

DevOps 和 SRE 常被混用。SRE Workbook 用一句编程的说法交代两者的关系：如果把 DevOps 看作一种理念和工作方式，可以说 SRE 实现了 DevOps 所描述的一部分理念，而且比"DevOps 工程师"这类说法更接近一个具体的岗位定义，所以"class SRE implements interface DevOps" [[19]](https://sre.google/workbook/how-sre-relates/)。

SRE 书从另一头说了同样的事：DevOps 的核心原则与 SRE 的许多原则和实践一致；可以把 DevOps 看作若干 SRE 核心原则在更多组织、管理结构和人员中的推广，也可以把 SRE 看作 DevOps 的一种具体实现，带着一些自己的扩展 [[1]](https://sre.google/sre-book/introduction/)。两种说法指向同一个结论：DevOps 规定方向，SRE 给出一套带岗位、带数字的做法。

### 7.1 SRE 团队怎么介入一个新服务

SRE 介入一个服务，最典型的第一步是生产就绪评审（Production Readiness Review，PRR）：根据服务的具体情况，识别它的可靠性需求 [[20]](https://sre.google/sre-book/evolving-sre-engagement-model/)。SRE 书列出了 SRE 关心的几个"生产"方面，评审也围绕它们展开 [[20]](https://sre.google/sre-book/evolving-sre-engagement-model/)：

| 方面 | 评审时要回答的问题（示例） |
|---|---|
| 系统架构和服务间依赖 | 关键路径上有哪些依赖，坏了会怎样 |
| 埋点、指标和监控 | 能不能看出服务是否正常，SLI 在哪里测 |
| 应急响应 | 出事时谁接、怎么升级、有没有 playbook |
| 容量规划 | 流量怎么增长，什么时候扩容 |
| 变更管理 | 怎么发布、怎么灰度、怎么回滚 |
| 性能：可用性、延迟和效率 | 目标是多少，现在做到多少 |

右列是作者按这些方面整理的示例问题。PRR 的意义在于时间点：可靠性的要求在上线之前就写进服务的设计和流程，而不是等出了事再补。"让软件工程师设计运维团队"落到具体动作上，就是用需求分析、设计评审和风险评估的方式参与一个服务的上线。

### 7.2 这条路能推广，但数字要换

SRE Workbook 认为，书中描述的这条应用 SRE 原则、落地 SRE 实践的路径，可以推广到许多组织，尽管每个组织的规模、性质和地域分布不同 [[21]](https://sre.google/workbook/team-lifecycles/)。

推广有一个前提。SRE 书在讲其他行业的经验时说，Google 的大多数软件产品和服务运行在出了问题不会直接危及生命的环境里，所以 Google 才有余地采用相对灵活的做法 [[16]](https://sre.google/sre-book/lessons-learned/)。由此看，可以照搬的是方法：把目标写成数、按数取舍、用工程消掉重复劳动；不能照搬的是具体的数字。医疗、航空、工业控制这类领域，目标、变更控制和对故障的容忍度都要按各自的风险重新定。

### 7.3 其他团队的同类分工

不叫 SRE 的团队也在做同类分工，名字和侧重点不同。

- Meta 设有 Production Engineering 团队，和各个工程团队一起工作 [[22]](https://engineering.fb.com/category/production-engineering/)。
- LinkedIn 早年的工程与运维负责人 David Henke 推行"对事不对人"（attacking the problem, not the person）的心态；LinkedIn 的 SRE 团队写道，记住大家在同一个团队里对抗故障，促成了包容和平等的文化，故障从"我的问题"变成"我们的问题" [[23]](https://engineering.linkedin.com/blog/2017/05/building-the-sre-culture-at-linkedin)。
- Dropbox 把事故管理看作可靠性工作的核心，把缓解之前的阶段拆成检测、诊断、恢复三段分别优化 [[24]](https://dropbox.tech/infrastructure/lessons-learned-in-incident-management)。它对部分客户的合同 SLA 是 99.9%，每月大约 43 分钟，内部目标定得更严，是 99.95%，每月约 21 分钟 [[24]](https://dropbox.tech/infrastructure/lessons-learned-in-incident-management)。

三家的共同点是用工程方法和事先写下的规则处理可靠性，Dropbox 的内外两档目标就是第 5 章错误预算的一个公开实例。

![同一套接口，四种实现](assets/01-history/fig-07.svg)

四种分工的差别在于规则写成了什么、由谁执行，"快与稳要同时管"这个接口没有变。

SRE 是 DevOps 这套接口的一种实现，它的特点是把规则写成了数；下一章的 DORA 给这套接口补上了一组公开的交付度量。

## 第 8 章 · DORA 把交付速度和稳定性放进同一组指标

DORA（DevOps Research and Assessment）研究项目给交付表现定了一组公开的度量，把速度和稳定放进同一个框架。SLO 量的是服务在生产里的表现，DORA 量的是把变更送进生产这个过程本身。

DORA 现在用五个指标衡量软件交付表现，它们从最初的"四个关键指标"演变而来 [[2]](https://dora.dev/guides/dora-metrics/)。五个指标分成两组：三个量吞吐，两个量不稳定。

### 8.1 五个指标的定义

| 指标 | 类别 | 定义 | 读的时候注意 |
|---|---|---|---|
| 变更前置时间 | 吞吐 | 一次变更从提交到版本控制到部署上生产所需的时间 [[2]](https://dora.dev/guides/dora-metrics/) | 反映的是评审、构建、测试、发布整条流程，不宜拿来考核个人 |
| 部署频率 | 吞吐 | 一段时间内的部署次数，或部署之间的间隔 [[2]](https://dora.dev/guides/dora-metrics/) | 要和不稳定性一起看，单看会鼓励把一次变更拆成无意义的多次部署 |
| 失败部署恢复时间 | 吞吐 | 一次失败、需要立即干预的部署，从失败到恢复所需的时间 [[2]](https://dora.dev/guides/dora-metrics/) | DORA 把它归在吞吐一组：恢复越快，交付流程越早回到正常 |
| 变更失败率 | 不稳定性 | 部署后需要立即干预的部署所占的比例 [[2]](https://dora.dev/guides/dora-metrics/) | 量的是交付流程，不是服务运行时的错误率 |
| 部署返工率 | 不稳定性 | 因生产事故而发生的计划外部署所占的比例 [[2]](https://dora.dev/guides/dora-metrics/) | 返工率高，说明不少部署是在给事故打补丁 |

![DORA 五个指标：三个量吞吐，两个量不稳定](assets/01-history/fig-08.svg)

两组指标要一起看：只看吞吐会鼓励冒进，只看不稳定性会鼓励不发布。

### 8.2 2024 年报告的几个发现

DORA 2024 年报告的几条主要发现，和这本书的主线直接相关。

AI 的收益和代价同时出现。报告称，AI 的采用明显提高了个人的生产力、心流和工作满意度；但它也对软件交付的稳定性和吞吐有负面影响，提醒团队小批量和完善测试这些基本功依然关键 [[25]](https://dora.dev/research/2024/dora-report/)。报告没有给出单一的原因；作者的推测是，代码产出变快以后，评审和测试的容量没有同步增加，批量变大了，这正是 SRE-09 讲变更风险时的核心变量。

平台工程同样有两面。使用内部开发者平台能提高个人生产力、团队表现和组织整体表现；但它也可能带来变更稳定性和吞吐的下降，需要在实施时关注开发者的独立性 [[25]](https://dora.dev/research/2024/dora-report/)。第 9 章接着讲这一点。

组织因素的影响也被量了出来：以用户为中心是表现的最终驱动力，重视最终用户体验的组织做出的产品质量更高 [[25]](https://dora.dev/research/2024/dora-report/)；组织优先级不稳定会明显降低生产力、明显增加倦怠 [[25]](https://dora.dev/research/2024/dora-report/)；能激励、启发并支持团队的领导者，能提高生产力、组织表现和工作满意度，同时降低倦怠 [[25]](https://dora.dev/research/2024/dora-report/)。由此看，交付表现除了取决于工具和流程，也取决于优先级是否稳定。

### 8.3 DORA 和 SLO 量的是两件事

DORA 量交付过程：改代码能多快、多稳地送进生产。SLO 量服务结果：用户在一个窗口里遇到多少失败。两者相关但不等价。

| 情况 | 可能的原因 | 该看哪里 |
|---|---|---|
| DORA 指标好，SLO 不达标 | 故障主要来自运行时的容量、依赖或数据问题，而不是部署 | 容量、依赖治理、数据面 |
| DORA 指标差，SLO 达标 | 服务简单、依赖少，或者 SLO 定得松 | 先确认 SLO 是否反映用户体验 |
| 两者都差 | 发布流程本身在制造故障 | 发布、灰度、回滚 |

SRE 书说大约 70% 的故障来自变更 [[1]](https://sre.google/sre-book/introduction/)，所以多数团队的两组数会一起动；但剩下那部分故障不会出现在 DORA 指标里。要改进 DORA 指标，抓的是 CI/CD、自动化测试和发布流程；要改进 SLO 达成率，还要看故障的来源分布、告警和应急响应。

### 8.4 两组数放在一起读

DORA 和错误预算的思路相通：先把速度和稳定都量出来，再按规则取舍。部署频率高、变更失败率也高的团队，恢复时间必须短；部署频率低、变更失败率也高的团队，问题多半出在批量太大。DORA 量交付，SLO 量服务，两组数放在一起，才能判断"快"有没有以"稳"为代价。

## 第 9 章 · 平台工程把闭环做成了内部产品

CNCF 的平台白皮书给平台下的定义是：平台整理并呈现基础能力、框架和使用体验，用来帮助和加速内部客户的工作，例如应用开发者、数据科学家和信息工作者 [[26]](https://tag-app-delivery.cncf.io/whitepapers/platforms/)。这个定义说了平台是什么，没有说平台对可靠性承诺什么。平台再好用，如果自己不稳定，或者让用它的应用更容易出故障，价值就要打折扣。

### 9.1 平台团队在组织里的位置

Team Topologies 定义了四种基本团队和三种交互方式 [[27]](https://teamtopologies.com/key-concepts)。四种团队是：面向业务流的流程对齐团队（stream-aligned），帮其他团队扫清障碍、补齐能力的支援团队（enabling），负责需要深度专业知识的子系统的复杂子系统团队（complicated subsystem），以及平台团队（platform）。三种交互方式是协作（collaboration）、X 即服务（X-as-a-Service）和促进（facilitating）[[27]](https://teamtopologies.com/key-concepts)。

![四种团队各管一段，平台团队面向内部开发者](assets/01-history/fig-09.svg)

在这个框架里，平台团队以内部产品的方式服务流程对齐团队。平台刚建、应用团队还在摸索时，两边更多是协作；平台成熟以后，主要关系应当是 X 即服务：应用团队像调用一个 API 那样使用平台，只需要知道接口、平台的 SLO 和出问题时找谁。应用团队需要咨询怎样用平台实现某个能力时，平台团队提供指导，这是促进。作者的判断是，如果应用团队长期离不开协作模式，说明平台还不够好用。

SRE 的规则可以写进平台，由平台执行：发布流水线里内置灰度和自动回滚，SLO 和燃烧率告警由平台按服务自动生成，容量按策略自动伸缩。这样，第 4–6 章写下的数不再靠每个团队自觉遵守，而是平台的默认行为。作者的判断是，平台团队要对平台本身的 SLO 负责，也要对"用了平台以后应用是否更稳"这个结果负责。

DORA 2024 年报告的提醒在这里成立：平台提高了生产力，也可能降低变更稳定性和吞吐 [[25]](https://dora.dev/research/2024/dora-report/)。所以平台团队在追踪采用率和生产力的同时，要盯住使用平台的服务的变更失败率和恢复时间；稳定性的数字往下走，就要回头调整平台的默认值或交互方式。

### 9.2 改名改不了结构

Charity Majors 写过一句话：把团队改名叫"DevOps"或"SRE"或别的什么，运维结果不会因此神奇地变好 [[3]](https://charity.wtf/p/bring-back-ops-pride)。改成"平台工程"也一样。结果要变好，需要变的是三件事：谁定规则，谁执行规则，怎么验证规则被执行了。团队仍然无限接工单、toil 仍然占满时间、没有按错误预算谈判的流程，换了名字也只是把问题藏到新名字下面。

### 9.3 执行者的三个阶段

这本账的"闭环"一栏，记的是谁来执行、怎么执行、怎么验证。执行者经历了三个阶段。

| 阶段 | 执行者 | 人的角色 | 典型形态 |
|---|---|---|---|
| 一 | 人按手册 | 执行每一步 | 文字 Runbook：磁盘低于 10% 就运行清理脚本，不够再申请扩容 |
| 二 | 平台和控制器 | 定义规则和期望状态 | Kubernetes 控制器、HPA 自动伸缩、GitOps 工具自动同步部署 |
| 三 | Agent 起草，人签字 | 审批关键变更，承担责任 | Agent 读指标、日志和事故记录，提出扩容或调整告警的建议，人批准后执行 |

第一阶段的弱点是人本身：不同的人对同一份手册理解不同，会漏步骤，半夜会困。第二阶段把规则化的工作交给控制循环，人从执行者变成规则的定义者，toil 主要在这一阶段被消掉，SRE-18 和 SRE-20 展开。第三阶段正在发生：Agent 可以持续分析，考虑的维度也更多，但它起草的变更需要人签字，SRE-24 和 SRE-25 展开。

三个阶段里不变的是：SLO 定多少、什么时候冻结发布、多大的故障可以接受，这些决定涉及业务判断和风险承受能力，责任在人。执行者可以换，签字的人不能缺。

平台工程换掉的是执行者：规则还是那几条，执行规则的从人变成了平台和控制器。

## 第 10 章 · 三次公开事故说明这笔账还没记完

前面几章写下的规则，放到公开的大事故里检验最直接。下面三次事故跨度 13 年，分别在金融交易、终端安全和公有云三个领域，触发方式都是一次变更：代码、内容配置、策略数据各一次。三份公开材料都写明了变更是怎样绕过或没有触发本该拦住它的机制。

### 10.1 Knight Capital 2012：一次部署唤醒了旧代码

SEC 的处罚公告描述了经过 [[28]](https://www.sec.gov/newsroom/press-releases/2013-222)：

- 2005 年，Knight 把自动股票路由器里的一段代码移到了更靠前的位置，使路由器的一个功能失效；这个功能本不该再被使用，但一直留在路由器里。
- 2012 年 7 月下旬，为参加纽交所新的零售流动性计划，Knight 在同一个路由器上部署新代码时出了错。结果，符合该计划的订单触发了那个失效的功能，路由器无法识别订单已经成交。
- 8 月 1 日开盘后的 45 分钟里，路由器为了成交 212 笔客户订单，向市场发出了 400 多万笔订单；Knight 成交了 3.97 亿多股，最终亏损超过 4.6 亿美元。
- 开盘前，一个内部系统向一组人员发出了 97 封自动邮件，提到了这个路由器并指出了错误。这些邮件不是按告警设计的，当天也没有人据此行动。

SEC 认定 Knight 违反了市场准入规则，指控之一是它的股票订单路由器缺乏足够的代码部署和测试控制；Knight 同意支付 1200 万美元和解 [[28]](https://www.sec.gov/newsroom/press-releases/2013-222)。

从这本账的角度看，缺的不止一条规则：失效的代码留在生产里七年没有清理；部署没有可靠的验证手段；错误信号发出来了，但没有被设计成告警，也没有人负责看。

### 10.2 CrowdStrike 2024：内容更新没有分阶段

2024 年 7 月 19 日 04:09 UTC，CrowdStrike 作为日常操作的一部分，给 Windows 传感器推送了一次内容配置更新，用于采集可能的新型攻击技术的遥测 [[29]](https://www.crowdstrike.com/en-us/blog/falcon-content-update-preliminary-post-incident-report/)；05:27 UTC，这次更新的缺陷被回滚 [[29]](https://www.crowdstrike.com/en-us/blog/falcon-content-update-preliminary-post-incident-report/)，前后 78 分钟。微软估计，这次更新影响了约 850 万台 Windows 设备，不到全部 Windows 机器的百分之一 [[30]](https://blogs.microsoft.com/blog/2024/07/20/helping-our-customers-through-the-crowdstrike-outage/)。

CrowdStrike 在初步复盘里列出的改进项之一是：对快速响应内容采用分阶段的部署策略，从金丝雀部署开始，逐步推到更大比例的传感器上 [[29]](https://www.crowdstrike.com/en-us/blog/falcon-content-update-preliminary-post-incident-report/)。这条改进项本身说明，事故发生时，这类内容更新没有走分阶段发布。

由此看，"变更"的范围要比"代码发布"宽。内容、配置、规则这类更新往往走一条比代码更快的通道，如果分阶段和回滚只覆盖了代码，这条快通道就绕开了它们。

### 10.3 Google Cloud 2025：代码分阶段了，数据没有

Google Cloud 的事故报告写得更细 [[31]](https://status.cloud.google.com/incidents/ow5i3PPK96RduMcb1SsW)：

- 2025 年 5 月 29 日，Service Control 增加了一项额外的配额策略检查。这次代码和二进制发布按区域逐个上线，但出问题的那条代码路径需要一次策略变更才会触发，所以在上线过程中从没被执行过。
- 这次代码变更带了一个关闭该策略服务路径的红按钮，但既没有恰当的错误处理，也没有用功能开关保护。报告写道：如果有功能开关保护，问题会在预发环境被发现。
- 6 月 12 日约 10:45 PDT，一条策略变更被写入 Service Control 使用的区域 Spanner 表。由于配额管理是全局的，这份元数据在几秒内复制到了全球。策略数据里有意外的空白字段，各区域的 Service Control 读到它，走进那条代码路径，空指针让二进制崩溃并陷入循环重启。
- 10 分钟内定位到根因并开始部署红按钮，40 分钟内红按钮部署完成，各区域开始恢复。
- 一些大区域恢复得更慢：Service Control 任务重启时对底层 Spanner 造成了惊群效应，因为它没有实现随机指数退避。
- 报告给出的时间线是：事故开始于 10:49 PDT，除 us-central1 外的区域在 12:48 完成缓解，事故在 13:49 结束，持续 3 小时。

![三次事故，都是变更在全量前没被拦住](assets/01-history/fig-10.svg)

这次事故的特点是分阶段发布确实做了，但只覆盖了代码；触发缺陷的是数据，而数据几秒内就到了全球。

### 10.4 三次事故共同缺的规则

三次事故放在一起，可以看到三条共同的缺口：

| 缺口 | Knight Capital | CrowdStrike | Google Cloud |
|---|---|---|---|
| 触发它的变更 | 代码部署 | 内容配置更新 | 策略数据写入 |
| 分阶段发布 | 公告指出部署和测试控制不足 | 改进项才加入金丝雀和分阶段 | 代码分阶段了，数据全球秒级复制 |
| 拦截手段 | 错误邮件没有被当作告警 | 回滚在 78 分钟后完成 | 有红按钮，但没有功能开关和错误处理 |

第一，变更的定义要覆盖代码、配置和数据。SRE 书说大约 70% 的故障来自对线上系统的变更 [[1]](https://sre.google/sre-book/introduction/)，三次事故的触发点分别是三种不同形式的变更。

第二，分阶段发布要覆盖每一条能改变生产行为的通道。CrowdStrike 的改进项和 Google Cloud 报告里"如果有功能开关保护"的那句话，指向的是同一件事：最快的那条通道最需要灰度。

第三，信号要有人负责。Knight 的 97 封邮件在开盘前就发出了；Google Cloud 的红按钮在 40 分钟内生效。差别不在有没有信号，在于信号是不是被设计成告警、有没有人按 playbook 处理。

由此看，这本账还没记完的地方，主要在规则的覆盖范围和执行上：规则写了，但没有覆盖所有通道，或者信号到了，没有人按规则行动。SRE-09 讲变更的护栏，SRE-15 讲退避和重试，SRE-08 讲怎样从公开事故里读出这些缺口。

三起事故里，变更都在全量前没有被拦住。账记完的标志是规则真的被执行，只写在文档里不算。

## 第 11 章 · 反模式与边界

推行 SRE 时常见的错用，有的是读错了数字，有的是组织上的阻力。

| 反模式 | 现象 | 为什么错 | 改法 |
|---|---|---|---|
| 只改团队名 | 团队改叫 SRE、DevOps 或平台工程，工作方式、约束和工程时间比例都没变 | 改名不会让运维结果变好 [[3]](https://charity.wtf/p/bring-back-ops-pride)；工单仍然无限、发布仍然没有护栏，冲突还在 | 先确认改名背后有没有 50% 上限、SLO、错误预算策略和分阶段发布 |
| 照搬 Google 的数字 | 直接套用 99.99% 的目标、50% 上限、高频部署，不评估自己的风险 | Google 的大多数产品出了问题不会直接危及生命，才有这种灵活性 [[16]](https://sre.google/sre-book/lessons-learned/) | 先评估故障影响和风险承受能力，再定目标、变更控制强度和预算策略 |
| 只看 toil 的平均值 | "平均 33%，低于 50%"，不看个体分布 | Google 的调查里个体从 0% 到 80% [[12]](https://sre.google/sre-book/eliminating-toil/)，平均值掩盖了被工单压住的人 | 按人统计 toil；超过 50% 的人要追问原因 |
| 用 DORA 指标考核个人 | 用变更前置时间、部署频率给开发者个人打分 | DORA 指标量的是整个交付流程 [[2]](https://dora.dev/guides/dora-metrics/)，考核个人会激励跳过评审、拆碎部署 | DORA 指标只用于评估团队和流程 |
| 以为上了 AI 工具 toil 会自己降 | 采用 AI 助手和自动化工具，期待 toil 自动下降 | DORA 2024 发现 AI 提高了个人生产力，同时对交付稳定性和吞吐有负面影响 [[25]](https://dora.dev/research/2024/dora-report/)；Catchpoint 2025 的问卷里 toil 中位数从 25% 回升到 30% [[13]](https://www.catchpoint.com/press-releases/the-sre-report-2025-highlighting-critical-trends-in-site-reliability-engineering) | 工具要配套流程：小批量、完善测试、告警降噪，并持续统计 toil |
| 没有 SLO 就谈错误预算 | "我们按错误预算发布"，但没有定 SLO | 错误预算等于 1 减 SLO [[1]](https://sre.google/sre-book/introduction/)，没有 SLO 就没有预算，只剩事后的说辞 | 先定 SLO：写明口径、窗口和粒度，见 SRE-02 |
| 平台只交付工具，不对结果负责 | 平台团队交付了 CI/CD、集群和可观测系统，不承诺平台自身的稳定，也不看用平台的服务是否达标 | DORA 2024 提醒平台工程可能降低变更稳定性和吞吐 [[25]](https://dora.dev/research/2024/dora-report/)；平台的故障会直接花掉使用方的预算 | 平台定自己的 SLO，并跟踪使用平台的服务的变更失败率和恢复时间 |

### 11.1 方法通用，数字要按风险定

这些反模式背后，是同一套方法在不同组织里的适用边界。

第一是风险的边界。Google 的做法建立在"出了问题不会直接危及生命"的前提上 [[16]](https://sre.google/sre-book/lessons-learned/)。医疗、工业控制、金融交易这类系统，SLO 要更严，变更控制要更紧，预算要更小。把可靠性写成数、按数取舍的方法是通用的，具体的数要按风险重新定。

第二是组织规模的边界。几个人的团队不一定建得起完整的监控、告警和自动恢复，重点可以先放在最小的可靠性基础上：一个写清口径的 SLO、一份能照做的 playbook、一个能回滚的发布流程。规模变了，"定目标、量现状、写规则、按规则执行"这个顺序不变。

第三是实践路径的边界。SRE 书初版出版以来的十年里，实践已经分化：有的团队让开发自己承担 SRE 职责，有的建立平台团队，有的保留专职 SRE 团队。几条路各有代价，但都要回答同一个问题：可靠性由谁负责，按什么规则取舍，谁来执行。

这一篇讲的是这本账为什么要记。从 SRE-02 开始逐栏展开：SRE-02 写"目标"，SRE-03 到 SRE-05 写怎样看清"现状"，SRE-06 到 SRE-10 写怎样发现"差距"并"闭环"。

## 第 12 章 · Runbook：给团队做一次分工体检

下面的清单用来判断一个团队现在处在哪个分工阶段，以及推进 SRE 或平台工程时最缺的是哪一条。判断标准里的数字是建议值，可以按自己的风险调整。

### 规则有没有写下来

- [ ] 主要服务都有写明的 SLO：口径（按请求还是按时间）、目标值、窗口（如 28 天滚动）。判断标准：团队成员能说出至少三个核心服务的 SLO 数字、口径和窗口。
- [ ] 有书面的错误预算策略：预算用来决定什么，花完以后谁停什么、什么时候恢复。判断标准：新成员能在团队文档里找到它；最近两个月至少有一次发布决定引用了预算余额。
- [ ] 运维类工作（工单、值班、手工任务）按周或按月统计，上限写明。判断标准：能拿出最近三个月的统计；上限是多少、为什么是这个数，有书面说明。

### toil 有没有量过

- [ ] 过去一个月按人、按类别（中断、值班、发布、其他手工操作）统计过 toil 工时。判断标准：有一张过去 30 天的表，每行一个人，每列一个类别。
- [ ] 算过轮班带来的下限（6 人轮换约 33%），并和实际 toil 比较过。判断标准：负责人能说出下限、实际值和差距；下限已经接近上限时，有书面的改进计划。
- [ ] toil 超过上限时有处理规则：把工单转回开发、让开发加入值班、或者投入自动化。判断标准：连续两个月超限时，负责人能指出已经执行了哪一条，预计多久回到上限以内。

### 交付有没有在量

- [ ] DORA 的五个指标都有数据来源和定期采集。判断标准：有一个看板显示最近 30 天五个指标的值，没有空白项。
- [ ] 指标按服务分开统计，不只有一个全局平均数。判断标准：看板上能看到各服务分别的数，能找出最需要改进的那个。
- [ ] 变更失败率、失败部署恢复时间和 SLO 达成情况放在一起看。判断标准：有一份按服务的月度分析，写明故障里变更相关的占多少。

### 变更有没有护栏

- [ ] 生产变更有分阶段发布：代码、配置、内容和策略数据都算。判断标准：最近一周的生产变更都经过至少一个灰度阶段；绕过的那些能说出理由。
- [ ] 新代码路径有功能开关或一键关闭的红按钮，不重新部署就能关掉。判断标准：能演示一次关闭操作，从决定关闭到生效的时间有记录（建议不超过 5 分钟）。
- [ ] 重试和重启都有随机指数退避，避免恢复时压垮下游。判断标准：在代码或配置里能找到退避的实现，最近的复盘里没有因缺少退避而加重故障的记录。
- [ ] 部署失败能自动回滚，从部署到判定失败再到回滚完成的时间小于一次故障允许花掉的预算。判断标准：有部署后的自动健康检查，失败时自动触发回滚，演练记录里有实际耗时。

## 延伸阅读

- 📎 [SRE-02｜地基｜可靠性先是一笔账：SLI、SLO 与错误预算的算术](./02-slo-math.md)：这一篇写下的"目标"栏怎么算。
- 📎 [SRE-03｜地基｜可用性的乘法、冗余的加法：故障域、相关故障与爆炸半径](./03-failure-domains.md)：依赖和故障域怎样约束目标。
- 📎 [SRE-04｜地基｜排障靠方法：USE/RED、性能分析与根因定位](./04-troubleshooting.md)：服务不够可靠时怎样定位问题。
- 📎 [SRE-05｜地基｜可观测性：指标、日志、链路、事件各回答什么问题](./05-observability.md)：现状一栏靠哪些信号。
- 📎 SRE-06｜地基｜告警与值班：燃烧率告警、降噪与可持续 on-call（未发布）。
- 📎 SRE-08｜地基｜复盘与组织学习：无责复盘、行动项闭环、怎么读公开事故（未发布）。
- 📎 SRE-09｜地基｜变更是头号故障源：发布、灰度、回滚与冻结（未发布）。
- 📎 SRE-25｜AI 时代｜Runbook 变成可执行知识：知识库、上下文工程、人签字与证据闭环（未发布）。
- 📎 系列外：[LLM-06｜场景｜LLM 在运维与容灾中的落地：SRE 实战地图](https://zyaochen.github.io/llm-atlas/06-llm-for-sre/)

## 已知局限与修订记录

1. **Google 的数字有前提**：50% 上限、平均 33% 的 toil、每班两个事件、playbook 约 3 倍的 MTTR 改善，都来自 Google 在 SRE 书里公开的经验。SRE 书自己说明，这些做法建立在"出了问题不会直接危及生命"的前提上；风险更高的领域要按自己的风险重新定数。
2. **调查数据有口径**：DORA 2024 报告和 Catchpoint 2025 报告都是问卷研究，样本、定义和自选倾向会影响结果；第 4.6 节已说明 Catchpoint 的中位数和 Google 的平均数不能直接比较。文中对 DORA 发现的原因推测，标明了是作者的推测。
3. **事故案例有选择**：第 10 章的三次事故都有详细的公开复盘，才被选进来。没有公开的事故远多于公开的，这三例不能代表故障的整体分布，只用来说明规则的缺口。
4. **示意算例**：第 1.2 节的扩编算例、第 4.3 节 4 人和 8 人的轮班下限、第 4.4 节的 6 人团队工时、第 5.4 节的发布次数，都是为了说明算法构造的数。
5. **没有覆盖的部分**：可观测系统的建设见 SRE-05，告警和值班的细节见 SRE-06，事故指挥和复盘见 SRE-07、SRE-08，灰度和回滚的实现见 SRE-09。

修订记录：2026-11-28 初版。

## 参考文献

按正文首次引用顺序编号，资料核对于 2026 年 11 月。

[1] Ben Treynor Sloss et al. Site Reliability Engineering: How Google Runs Production Systems, O'Reilly, 2016, Ch. 1 [https://sre.google/sre-book/introduction/](https://sre.google/sre-book/introduction/)

[2] DORA. DORA's software delivery performance metrics (guide, 2025) [https://dora.dev/guides/dora-metrics/](https://dora.dev/guides/dora-metrics/)

[3] Charity Majors. Bring Back Ops Pride. charity.wtf [https://charity.wtf/p/bring-back-ops-pride](https://charity.wtf/p/bring-back-ops-pride)

[4] John Allspaw. Slides for Velocity Talk 2009. Kitchen Soap blog (2009) [https://www.kitchensoap.com/2009/06/23/slides-for-velocity-talk-2009/](https://www.kitchensoap.com/2009/06/23/slides-for-velocity-talk-2009/)

[5] DevOps Days. About devopsdays. devopsdays.org [https://devopsdays.org/about/](https://devopsdays.org/about/)

[6] Alex Honor. 10+ Deploys Per Day: Dev and Ops Cooperation at Flickr. dev2ops (2009) [http://dev2ops.org/2009/06/10-deploys-per-day-dev-and-ops-cooperation-at-flickr/](http://dev2ops.org/2009/06/10-deploys-per-day-dev-and-ops-cooperation-at-flickr/)

[7] Jez Humble & David Farley. Continuous Delivery. continuousdelivery.com [https://continuousdelivery.com/about/](https://continuousdelivery.com/about/)

[8] Gene Kim et al. The Three Ways Revisited: The DevOps Handbook, Second Edition. IT Revolution (2021) [https://itrevolution.com/articles/three-ways-revisited-devops-handbook/](https://itrevolution.com/articles/three-ways-revisited-devops-handbook/)

[9] Google. Site Reliability Engineering, Preface (2016) [https://sre.google/sre-book/preface/](https://sre.google/sre-book/preface/)

[10] Google. Site Reliability Workbook, O'Reilly Media, 2018. https://sre.google/workbook/table-of-contents/ [https://sre.google/workbook/table-of-contents/](https://sre.google/workbook/table-of-contents/)

[11] Google. Building Secure & Reliable Systems. https://sre.google/books/ [https://sre.google/books/](https://sre.google/books/)

[12] Ben Treynor Sloss et al. Site Reliability Engineering: How Google Runs Production Systems, O'Reilly, 2016, Ch. 5 [https://sre.google/sre-book/eliminating-toil/](https://sre.google/sre-book/eliminating-toil/)

[13] Catchpoint. The SRE Report 2025. catchpoint.com (2025) [https://www.catchpoint.com/press-releases/the-sre-report-2025-highlighting-critical-trends-in-site-reliability-engineering](https://www.catchpoint.com/press-releases/the-sre-report-2025-highlighting-critical-trends-in-site-reliability-engineering)

[14] Google. Site Reliability Engineering, Availability Table (2016) [https://sre.google/sre-book/availability-table/](https://sre.google/sre-book/availability-table/)

[15] Ben Treynor Sloss et al. Site Reliability Engineering: How Google Runs Production Systems, O'Reilly, 2016, Ch. 3. https://sre.google/sre-book/embracing-risk/ [https://sre.google/sre-book/embracing-risk/](https://sre.google/sre-book/embracing-risk/)

[16] Jennifer Petoff (Google). Lessons Learned from Other Industries. SRE Book, Ch. 33 (2016) [https://sre.google/sre-book/lessons-learned/](https://sre.google/sre-book/lessons-learned/)

[17] Ben Treynor Sloss et al. Site Reliability Engineering: How Google Runs Production Systems, O'Reilly, 2016, Ch. 11. https://sre.google/sre-book/being-on-call/ [https://sre.google/sre-book/being-on-call/](https://sre.google/sre-book/being-on-call/)

[18] Ben Treynor Sloss et al. Site Reliability Engineering: How Google Runs Production Systems, O'Reilly, 2016, Ch. 15. https://sre.google/sre-book/postmortem-culture/ [https://sre.google/sre-book/postmortem-culture/](https://sre.google/sre-book/postmortem-culture/)

[19] Niall Richard Murphy et al. Site Reliability Workbook, O'Reilly Media, 2018, Ch. 1. https://sre.google/workbook/how-sre-relates/ [https://sre.google/workbook/how-sre-relates/](https://sre.google/workbook/how-sre-relates/)

[20] Ben Treynor Sloss et al. Site Reliability Engineering: How Google Runs Production Systems, O'Reilly, 2016, Ch. 32. https://sre.google/sre-book/evolving-sre-engagement-model/ [https://sre.google/sre-book/evolving-sre-engagement-model/](https://sre.google/sre-book/evolving-sre-engagement-model/)

[21] David Ferguson et al. Site Reliability Workbook, O'Reilly Media, 2018, Ch. 20. https://sre.google/workbook/team-lifecycles/ [https://sre.google/workbook/team-lifecycles/](https://sre.google/workbook/team-lifecycles/)

[22] Meta. Production Engineering. Engineering at Meta Blog (engineering.fb.com) [https://engineering.fb.com/category/production-engineering/](https://engineering.fb.com/category/production-engineering/)

[23] David Henke et al. Building the SRE Culture at LinkedIn. Engineering at LinkedIn Blog (2017) [https://engineering.linkedin.com/blog/2017/05/building-the-sre-culture-at-linkedin](https://engineering.linkedin.com/blog/2017/05/building-the-sre-culture-at-linkedin)

[24] Joey Beyda & Ross Delinger. Lessons learned in incident management. Dropbox Tech (2021) [https://dropbox.tech/infrastructure/lessons-learned-in-incident-management](https://dropbox.tech/infrastructure/lessons-learned-in-incident-management)

[25] DORA. Accelerate State of DevOps Report 2024, Google Cloud, 2024. https://dora.dev/research/2024/dora-report/ [https://dora.dev/research/2024/dora-report/](https://dora.dev/research/2024/dora-report/)

[26] CNCF TAG App Delivery. Platforms White Paper, Cloud Native Computing Foundation. https://tag-app-delivery.cncf.io/whitepapers/platforms/ [https://tag-app-delivery.cncf.io/whitepapers/platforms/](https://tag-app-delivery.cncf.io/whitepapers/platforms/)

[27] Team Topologies. Key Concepts. https://teamtopologies.com/key-concepts [https://teamtopologies.com/key-concepts](https://teamtopologies.com/key-concepts)

[28] U.S. SEC. SEC Charges Knight Capital With Violations of Market Access Rule (2013) [https://www.sec.gov/newsroom/press-releases/2013-222](https://www.sec.gov/newsroom/press-releases/2013-222)

[29] CrowdStrike. Preliminary Post Incident Review: Falcon Content Update for Windows Hosts (2024) [https://www.crowdstrike.com/en-us/blog/falcon-content-update-preliminary-post-incident-report/](https://www.crowdstrike.com/en-us/blog/falcon-content-update-preliminary-post-incident-report/)

[30] David Weston (Microsoft). Helping our customers through the CrowdStrike outage. Official Microsoft Blog (2024) [https://blogs.microsoft.com/blog/2024/07/20/helping-our-customers-through-the-crowdstrike-outage/](https://blogs.microsoft.com/blog/2024/07/20/helping-our-customers-through-the-crowdstrike-outage/)

[31] Google Cloud. Multiple GCP products are experiencing Service issues, incident report (2025) [https://status.cloud.google.com/incidents/ow5i3PPK96RduMcb1SsW](https://status.cloud.google.com/incidents/ow5i3PPK96RduMcb1SsW)

---

上一篇：[SRE-00｜索引｜SRE-RunBook：地图、篇目与阅读路径](./README.md) · [目录](./README.md) · 下一篇：[SRE-02｜地基｜可靠性先是一笔账：SLI、SLO 与错误预算的算术](./02-slo-math.md)
