# SRE-27｜索引｜Runbook 清单总表与公开事故案例库

> **一句话**：这一卷把全书收成两张可以直接翻的表。一张是 28 份正文 Runbook 清单、532 项检查（SRE-01–26 加扩展专题 SRE-29、SRE-30），按目标、现状、差距、闭环四项和使用时机重排，每份标出先做的一条；另一张是全书读过的公开事故案例库，按触发方式分成五类：代码和操作命令、配置和数据推送、网络与物理故障域、依赖和容量、数据与自动化。事故的共同点比分类更值得记：触发都很小，放大靠的是没有限速的工具、绕过灰度的快通道、所有单元同时做的同一个保护动作、和故障共享故障域的监控，以及没有控速的恢复。别人的事故是别人已经发生的差距，拿来对照自己的系统，就是现成的演练题。
>
> 🎯 **这篇文档解决什么问题**：读完一本书以后常见的情形是：清单散在 28 篇正文的最后一章，要用时不知道先翻哪一份；同一份清单里十几到三十几项，不知道从哪一项开始；读过的事故记得名字，记不住它是怎么放大的，更想不起来自己的系统里有没有同样的路径；演练题每次都从头想。这一卷先把清单按目标、现状、差距、闭环和时机排好，再把事故按触发方式分类，写清每起事故的触发、放大和时长，标出对应的清单，最后讲怎样把案例改成自己的演练题。
>
> 使用方式：第 1–3 章是清单总表，按四项、按使用时机、按「先做哪一条」三种查法；第 4–8 章是事故案例库，每章一类；第 9 章列出事故的共同点和对应的清单；第 10 章讲怎样把案例库用起来。每起事故只摘时间、触发、放大和恢复，经过的细节在原篇里，原篇的位置写在每节末尾。文中公开数据核对于 2026 年 11 月。

## 导读 · 先给结论

- **28 份正文清单、532 项检查**。全书每篇正文以一份 Runbook 清单结尾，按阶段分是地基 188 项（含 SRE-30）、韧性 122 项、云原生 99 项、AI 时代 123 项（含 SRE-29，本文统计）。全部 532 项都附有明确的判定标准（「判定」「判断标准」或「做到了」），落地前要把里面的示例阈值和命令换成自己系统的实测值。
- **26 起公开事故，按触发方式分五类**。有日期的事故从 2012 年 Knight Capital 开盘 45 分钟发出 400 多万笔订单、亏损超过 4.6 亿美元[[1]](https://www.sec.gov/newsroom/press-releases/2013-222)，到 2025 年 11 月 Cloudflare 的特征文件翻倍以后全网故障 5 小时 46 分钟[[2]](https://blog.cloudflare.com/18-november-2025-outage/)。
- **触发都很小**。一个输错的参数让 S3 中断约 4 小时 17 分钟[[3]](https://aws.amazon.com/message/41926/)；43 秒的断网引出 GitHub 24 小时 11 分钟的降级[[4]](https://github.blog/news-insights/company-news/oct21-post-incident-analysis/)；一个留空的参数让一个私有云在一年后被删除[[5]](https://cloud.google.com/blog/products/infrastructure/details-of-google-cloud-gcve-incident)。
- **快通道绕过了灰度**。CrowdStrike 的内容更新 78 分钟影响了约 850 万台 Windows 设备[[6]](https://www.crowdstrike.com/en-us/blog/falcon-content-update-preliminary-post-incident-report/)[[7]](https://blogs.microsoft.com/blog/2024/07/20/helping-our-customers-through-the-crowdstrike-outage/)；Google Cloud 的代码按区域发布了，触发缺陷的策略数据却在几秒内复制到全球[[8]](https://status.cloud.google.com/incidents/ow5i3PPK96RduMcb1SsW)。
- **保护动作同时触发**。Meta 的每个 DNS 站点连不上数据中心时撤销自身前缀的 BGP 通告，骨干网全断时所有站点同时撤，全球解析失败[[9]](https://engineering.fb.com/2021/10/05/networking-traffic/outage-details/)；DynamoDB 的存储服务器取不到成员信息就重试并暂停服务，错误率最终稳定在约 55%[[10]](https://aws.amazon.com/message/5467D2/)。
- **观测系统和故障在一起**。AWS 2021 年 12 月的事故里，监控走的内部网络正是拥塞的网络[[11]](https://aws.amazon.com/message/12721/)；Slack 2021 年 1 月的事故里，看板和告警服务跨 VPC 依赖过载的 Transit Gateway 而失效，随后又因 provision-service 过载开不出新实例，工程师没有看板可用[[12]](https://slack.engineering/slacks-outage-on-january-4th-2021/)。
- **自动化把错误集中**。一次机架退役自动化把空集当成「全部」，几分钟内擦掉了 CDN 全部机器的磁盘[[13]](https://sre.google/sre-book/automation-at-google/)。

SRE-01 到 SRE-26 讲的是同一件事：目标、现状、差距、闭环，执行闭环的从人变成平台和控制器，再变成 Agent 加人签字。这一卷不再引入新的内容，只把前 26 篇里能照着做的部分和能拿来对照的部分收拢：清单是写下来的闭环规则，事故是别人已经发生的差距。

## 第 1 章 · 28 份清单、532 项检查按目标、现状、差距、闭环分类

### 1.1 每篇都以一份清单结尾

全书 28 篇正文（SRE-01–26 加扩展专题 SRE-29、SRE-30），每篇最后一章都是一份 Runbook 清单，合计 532 项（本文统计，按每篇最后一个 Runbook 章节里的勾选项计数）。按阶段分：

| 阶段 | 篇目 | 清单数 | 条目数 | 每份平均 |
|---|---|---|---|---|
| 地基 | SRE-01 至 SRE-10、SRE-30 | 11 | 188 | 17.1 |
| 韧性 | SRE-11 至 SRE-17 | 7 | 122 | 17.4 |
| 云原生 | SRE-18 至 SRE-22 | 5 | 99 | 19.8 |
| AI 时代 | SRE-23 至 SRE-26、SRE-29 | 5 | 123 | 24.6 |

AI 时代的五份清单平均每份 24.6 项，依然是四个阶段里每份最长的（比云原生阶段高 4.8 项，本文统计）。最长的一份是 SRE-23 的 GPU 集群和推理服务评审，35 项。这和那几篇讲的内容一致：Agent、闭环自愈护栏和 AI 基础设施都是新的组件，所需的检查项更多，能直接沿用的经验更少。

![28 份清单按阶段分布，AI 时代每份最长](assets/27-runbook-index/fig-01.svg)

### 1.2 清单的写法与判定标准

全书 28 份正文清单、全部 532 项检查都写明了验证判据（按各篇行文习惯标为「判定」「判断标准」或「做到了」，本文统计）：要么指向一份可复核的文档或算式，要么指向一条命令输出、监控指标或带日期的演练记录。

书里给的判定只是通用基线，落地到具体服务时，要把里面的示例阈值、窗口和命令换成自己系统的参数（建议）。一项检查如果拿不出可复核的证据，勾上和没勾上就没有区别。第 12 章把这件事列成了第一项。

### 1.3 每份清单对应目标、现状、差距、闭环的哪一项

全书的主线是目标、现状、差距、闭环四项。每份清单都可以按它主要补哪一项来归类（本文整理，有的清单跨多项，按主要的一项算）：

| 对应哪一项 | 清单 | 这一项要回答的问题 |
|---|---|---|
| 目标 | SRE-02 第一份 SLO、SRE-11 RTO/RPO、SRE-10 容量水位 | 应该达到什么，写成可检验的数 |
| 现状 | SRE-05 可观测性、SRE-17 可靠性报表、SRE-21 可观测管道 | 实际是多少，口径、窗口、粒度对不对 |
| 差距 | SRE-03 故障域、SRE-16 演练、SRE-22 云依赖、SRE-24 AIOps 能力 | 目标减现状，差在哪个组件、哪个故障域 |
| 闭环（事故中） | SRE-04 排障、SRE-07 前 30 分钟、SRE-13 区域切流 | 出事时谁按什么规则把差距收回来 |
| 闭环（机制） | SRE-06 告警、SRE-09 变更、SRE-15 依赖护栏、SRE-18 上 K8s、SRE-19 网关、SRE-20 IaC、SRE-25 Runbook 交给 Agent、SRE-29 Agent 闭环自愈护栏 | 平时由什么机制挡住、收回差距 |
| 闭环（学习） | SRE-08 复盘 | 事故以后目标、度量和规则怎样改 |
| 设计 | SRE-12 单元化、SRE-14 存储上线、SRE-23 GPU 与推理 | 结构上把差距变小 |
| 组织 | SRE-01 分工体检、SRE-26 十年体检、SRE-30 大规模组织演进 | 人和时间够不够做这些事 |

![每份清单对应四项中的哪一项](assets/27-runbook-index/fig-02.svg)

## 第 2 章 · 按时机翻清单，比按篇目翻快

### 2.1 六个时机

清单是在具体的时机里用的。把 26 份清单按「什么时候拿出来」重排，大致是六个时机（本文整理）：

| 时机 | 先翻 | 再翻 |
|---|---|---|
| 新服务上线前 | SRE-02 第一份 SLO、SRE-05 可观测性、SRE-06 告警和值班 | SRE-03 故障域、SRE-10 容量、SRE-18 上 K8s、SRE-21 可观测管道 |
| 每一次变更前后 | SRE-09 变更上线 | SRE-20 IaC 和 GitOps、SRE-19 网关和网格 |
| 被叫起来以后 | SRE-07 前 30 分钟、SRE-04 线上排障 | SRE-13 区域切流 |
| 事故关闭以后 | SRE-08 复盘与行动项 | SRE-16 把这次事故改成演练题 |
| 每月、每季度 | SRE-17 可靠性报表、SRE-01 分工体检 | SRE-26 十年体检、SRE-30 组织与预算治理、SRE-22 云依赖 |
| 引入新架构或新机制前 | SRE-11 RTO/RPO、SRE-12 单元化、SRE-14 存储 | SRE-15 依赖护栏、SRE-23 GPU 与推理、SRE-24 AIOps、SRE-25 Runbook 交给 Agent、SRE-29 Agent 闭环自愈护栏 |

![六个时机，各先翻哪几份清单](assets/27-runbook-index/fig-03.svg)

### 2.2 事故中只翻两份

被叫起来的时候，没有时间读一份 20 项的清单。SRE-07 的清单本来就按「前 30 分钟」写，SRE-04 的清单从确认影响范围、先止损开始，两份合起来覆盖了从收到告警到止损（建议）。其余的清单在事故之前用：SRE-13 的切流清单要在演练里走过，事故时才只是照做。

### 2.3 每季度翻三份

季度复查的三份清单各管一层（建议）：SRE-17 查服务的可靠性报表，口径、窗口和粒度对不对；SRE-01 查团队的分工，toil、交付指标和变更护栏；SRE-26 查 AI 时代新加的四项度量，运维占比、评审负荷、能力练习和 Agent 掉下来的事。三份合计 52 项（本文统计），一个下午可以走完。

## 第 3 章 · 每份清单先做哪一条

清单的条目有先后。下面四张表给每份清单挑出最先做的一条（本文整理，措辞有压缩，完整的条目和判定见原文的最后一章）。挑的原则是：这一条没做，后面的条目大多无从谈起。

### 3.1 地基

| 篇目 | 清单 | 条数 | 先做的一条 |
|---|---|---|---|
| [SRE-01](./01-history.md) | 给团队做一次分工体检 | 13 | 主要服务都有写明的 SLO：口径、目标值、窗口 |
| [SRE-02](./02-slo-math.md) | 给一个服务写下第一份 SLO | 16 | 列出两三条最重要的用户旅程，标出经过的组件 |
| [SRE-03](./03-failure-domains.md) | 画出故障域与爆炸半径 | 17 | 列出全部硬依赖，按调用路径分层 |
| [SRE-04](./04-troubleshooting.md) | 一次线上排障 | 17 | 确认影响范围，记下发现时间 |
| [SRE-05](./05-observability.md) | 给一个服务配可观测性 | 18 | 列出服务需要回答的关键问题，再映射到信号 |
| [SRE-06](./06-alerting-oncall.md) | 配告警和值班 | 18 | 生成 SLI 录制规则，配多窗口燃烧率告警 |
| [SRE-07](./07-incident-management.md) | 被叫起来以后的前 30 分钟 | 18 | 收到告警 2 分钟内按三个判据判断是不是事故 |
| [SRE-08](./08-postmortem.md) | 复盘与行动项追踪 | 19 | 确认影响的用户数或请求数、持续时间、恢复方式 |
| [SRE-09](./09-change-management.md) | 一次变更上线前后 | 17 | 确认变更的批量，改不止一件事就拆开 |
| [SRE-10](./10-capacity-overload.md) | 定容量水位 | 23 | 列出关键资源，找出最先接近上限的一个 |
| [SRE-30](./30-large-scale-sre-org.md) | 大规模 SRE 组织演进与跨区指挥 | 12 | 按研发规模核算 SRE 杠杆、琐事占比与 FTS 夜间告警拐点 |

### 3.2 韧性

| 篇目 | 清单 | 条数 | 先做的一条 |
|---|---|---|---|
| [SRE-11](./11-dr-objectives.md) | 定 RTO/RPO 并验证 | 15 | 梳理上下游系统，列出各自的 RTO/RPO |
| [SRE-12](./12-multi-active-cells.md) | 评估和推进单元化 | 23 | 画出当前的冗余形态 |
| [SRE-13](./13-traffic-failover.md) | 一次区域切流 | 18 | 确认源侧故障的特征：整个可用区还是单个后端 |
| [SRE-14](./14-data-plane-ha.md) | 存储上线前的高可用 | 15 | 写出复制方式和关键参数，推导最坏丢写量 |
| [SRE-15](./15-dependency-governance.md) | 依赖护栏 | 14 | 超时按下游的延迟分布定 |
| [SRE-16](./16-chaos-drills.md) | 设计并执行一次演练 | 18 | 写明这次演练要验证哪一个目标 |
| [SRE-17](./17-reliability-metrics.md) | 第一份可靠性报表 | 19 | 每个 SLI 写出规范和实现 |

### 3.3 云原生

| 篇目 | 清单 | 条数 | 先做的一条 |
|---|---|---|---|
| [SRE-18](./18-kubernetes-sre.md) | 服务上 Kubernetes 前 | 17 | 滚动发布时的最少可用副本和容量算过 |
| [SRE-19](./19-traffic-mesh-gateway.md) | 评审网关和网格配置 | 23 | 列出在用的入口控制器，停止维护的有迁移计划 |
| [SRE-20](./20-everything-as-code.md) | 评审 IaC 和 GitOps | 18 | state 在带锁和访问控制的远程存储里 |
| [SRE-21](./21-cloud-native-observability.md) | 评审云原生可观测管道 | 20 | 上下文在网关、网格和消息队列之间贯通 |
| [SRE-22](./22-cloud-also-fails.md) | 评审服务对云的依赖 | 21 | 写明共担边界：哪些韧性由云负责，哪些自己负责 |

### 3.4 AI 时代

| 篇目 | 清单 | 条数 | 先做的一条 |
|---|---|---|---|
| [SRE-23](./23-ai-infra-reliability.md) | 评审 GPU 集群或推理服务 | 35 | 训练用 ETTR 作目标，按作业规模和集群分开 |
| [SRE-24](./24-aiops-to-agents.md) | 引入 AIOps 或 Agent 能力之前 | 29 | 在自己的数据上回放过，并和简单基线比过 |
| [SRE-25](./25-executable-runbooks.md) | 把 Runbook 交给 Agent 之前 | 27 | 恢复的判定写成指标，固定步骤写成代码 |
| [SRE-26](./26-next-decade.md) | 给团队做一次十年体检 | 20 | 运维占比有数，评审 Agent 和签字计入 |
| [SRE-29](./29-agent-closed-loop-ops.md) | Agent 运维闭环自愈护栏上线前 | 12 | 按可逆性定级自主权并部署独立策略层硬拦截 |

四张表里，最先做的一条大多落在「目标」一项：先写下要达到什么、按什么口径算，后面的检查才有对照（本文整理）。

## 第 4 章 · 代码和操作命令：一次小变更放大到全局

案例库按触发方式分成五类，每类一章。分类按触发点，不按后果：同一起事故往往有好几层原因，这里只按「第一个动作是什么」归类（本文整理）。每一节按同样的顺序写：时间、触发、怎样放大、多久恢复、对应哪份清单。事实和时间来自原始报告，标了「复算」的时长沿用原篇的算法；「放大点」一行是本文的归纳，属于推论。

![26 起公开事故，按触发方式分成五类](assets/27-runbook-index/fig-04.svg)

### 4.1 【公开事故】Knight Capital，2012 年 8 月 1 日

2005 年，Knight 把自动股票路由器里的一段代码移到了更靠前的位置，使路由器的一个功能失效，但这个功能一直留在路由器里[[1]](https://www.sec.gov/newsroom/press-releases/2013-222)。2012 年 7 月下旬，Knight 在同一个路由器上部署新代码时出了错，符合新计划的订单触发了那个失效的功能[[1]](https://www.sec.gov/newsroom/press-releases/2013-222)。8 月 1 日开盘后的 45 分钟里，路由器为了成交 212 笔客户订单，向市场发出了 400 多万笔订单，Knight 最终亏损超过 4.6 亿美元[[1]](https://www.sec.gov/newsroom/press-releases/2013-222)。开盘前，一个内部系统发出了 97 封指出错误的自动邮件，这些邮件不是按告警设计的，当天没有人据此行动[[1]](https://www.sec.gov/newsroom/press-releases/2013-222)。

放大点：失效的代码从 2005 年一直留到 2012 年，部署出错没有被发现，指出错误的邮件不是告警。对应清单：SRE-09 的变更上线清单、SRE-01 分工体检里的「新代码路径有一键关闭的开关」。原篇：SRE-01 第 10.1 节。

### 4.2 【公开事故】AWS S3，2017 年 2 月 28 日

上午 9:37（太平洋时间），一名有授权的工程师按既定 playbook 执行命令，本意是移除 S3 计费子系统的少量服务器，一个参数输错了，移除的服务器比预期多[[3]](https://aws.amazon.com/message/41926/)。AWS 的诊断是，所用工具允许过多容量被过快移除[[3]](https://aws.amazon.com/message/41926/)。从 9:37 到 13:54 placement 子系统恢复，约 4 小时 17 分钟（SRE-08 复算）。AWS 的服务健康面板本身依赖 S3，直到 11:37 都无法更新[[3]](https://aws.amazon.com/message/41926/)。

放大点：工具没有限速，也没有「低于最低容量就拒绝」的检查；通报渠道依赖正在坏的系统。行动项正是这两条：让工具更慢地移除容量，在会让子系统低于最低容量时拒绝执行[[3]](https://aws.amazon.com/message/41926/)。对应清单：SRE-24 自动修复部分的限速、SRE-07 的「事故工作间不依赖正在故障的系统」。原篇：SRE-07 第 4.4 节、SRE-08 第 10.1 节。

### 4.3 【公开事故】Atlassian，2022 年 4 月 5 日

07:38 到 08:01（UTC），Atlassian 执行了一个删除操作，883 个站点（代表 775 个客户）被立即删除，部分客户停机最长达 14 天，到 4 月 18 日才全部恢复[[14]](https://www.atlassian.com/engineering/post-incident-review-april-2022-outage)。触发原因是请求删除的团队和执行删除的团队之间的沟通断层[[14]](https://www.atlassian.com/engineering/post-incident-review-april-2022-outage)；脚本在预发环境测过，但那些 ID 在预发不存在，测试发现不了输入有错[[14]](https://www.atlassian.com/engineering/post-incident-review-april-2022-outage)。

放大点：两个团队对要删的对象理解不一致，测试环境里没有生产的那些对象，删除立即生效。对应清单：SRE-09 的「确认变更的批量」、SRE-08 的行动项追踪。原篇：SRE-08 第 10.4 节。

### 4.4 【公开事故】Datadog，2023 年 3 月 8 日

06:00（UTC），一个 systemd 的安全更新自动装到了一批虚拟机上，systemd-networkd 重启时删除了容器网络插件 Cilium 管理的路由[[15]](https://www.datadoghq.com/blog/2023-03-08-multiregion-infrastructure-connectivity-issue/)。故障从 06:03（UTC）开始，影响了 US1、EU1、US3、US4、US5 五个区域的所有服务，到 06:31 离线的节点已经多到客户能看到[[15]](https://www.datadoghq.com/blog/2023-03-08-multiregion-infrastructure-connectivity-issue/)，3 月 9 日 08:58 全部恢复，共 26 小时 55 分钟（SRE-18 复算）。更新本来按区域、按集群逐级发布，但基础操作系统镜像开着一个遗留的安全更新通道，让这个更新绕过了逐级发布[[15]](https://www.datadoghq.com/blog/2023-03-08-multiregion-infrastructure-connectivity-issue/)。

放大点：变更走了控制器之外的路，五个区域在「同一个镜像、同一个更新通道」上是同一个故障域。对应清单：SRE-18 的「控制面和旁路」、SRE-03 的共因故障评估。原篇：SRE-18 第 10 章。

### 4.5 【公开事故】OpenAI，2024 年 12 月 11 日

太平洋时间 15:16 到 19:38，OpenAI 的全部服务严重降级或不可用，起因是一次在全机群推送新遥测服务的内部变更[[16]](https://status.openai.com/incidents/ctrsv3lwd797)。变更在 14:51 到 15:20 推到所有集群，告警在 15:13 触发，比客户受影响早 3 分钟；从 15:16 到 19:38 所有集群恢复，共 262 分钟（SRE-23 复算）[[16]](https://status.openai.com/incidents/ctrsv3lwd797)。

放大点：遥测服务的负载压到了集群的控制面，推送几乎同时到达所有集群。对应清单：SRE-23 的「控制面和变更」、SRE-09 的分阶段发布。原篇：SRE-23 第 8 章。

| 事故 | 触发 | 放大点 | 时长 | 对应清单 |
|---|---|---|---|---|
| Knight Capital 2012 | 部署唤醒失效代码 | 错误信号不是告警 | 45 分钟，亏损超过 4.6 亿美元 | SRE-09、SRE-01 |
| AWS S3 2017 | 命令参数输错 | 工具不限速；面板依赖 S3 | 约 4 小时 17 分钟 | SRE-24、SRE-07 |
| Atlassian 2022 | 删除脚本的 ID 有误 | 立即删除；预发缺对象 | 最长 14 天 | SRE-09、SRE-08 |
| Datadog 2023 | 操作系统自动更新 | 绕过逐级发布 | 26 小时 55 分钟 | SRE-18、SRE-03 |
| OpenAI 2024 | 全机群推送遥测服务 | 压到控制面 | 262 分钟 | SRE-23、SRE-09 |

![代码和操作命令：五起事故都从一次小变更开始](assets/27-runbook-index/fig-05.svg)

这五起事故，触发都是一次合法的操作：一次部署、一条命令、一个脚本、一次更新、一次推送。放大它们的是操作的范围没有被限制。

## 第 5 章 · 配置和数据推送：走的通道比代码快

### 5.1 【公开事故】Cloudflare，2019 年 7 月 2 日

13:42，一次自动部署把新的 WAF 规则推到全球，规则里一个复杂的正则表达式引发灾难性回溯，CPU 全网接近 100%[[17]](https://blog.cloudflare.com/details-of-the-cloudflare-outage-on-july-2-2019/)。团队没有等修复正则，用事先建好的「global terminate」全球关停 WAF：14:07 执行，14:09 恢复，中断共 27 分钟[[17]](https://blog.cloudflare.com/details-of-the-cloudflare-outage-on-july-2-2019/)。

放大点：规则几秒内推到全球。缩短中断的是一个事先建好、全球有效的关停开关。对应清单：SRE-09 的分阶段发布、SRE-07 的先止损。原篇：SRE-07 第 4.3 节、SRE-09 第 8 章。

### 5.2 【公开事故】Cloudflare，2020 年 7 月 17 日

为了缓解一段骨干网拥塞，一次改动把所有骨干流量引到了亚特兰大，21:12 到 21:39 亚特兰大吸入了骨干各处的流量，路由器被压垮[[18]](https://blog.cloudflare.com/cloudflare-outage-on-july-17-2020/)；停用亚特兰大的路由器后，服务在 21:47 前恢复[[18]](https://blog.cloudflare.com/cloudflare-outage-on-july-17-2020/)。故障持续 27 分钟，全网流量下降约 50%；由于骨干网的架构，影响只落在部分地区，没有波及整个网络[[18]](https://blog.cloudflare.com/cloudflare-outage-on-july-17-2020/)。

放大点：切流的改动本身成了故障源。对应清单：SRE-13 的区域切流清单、SRE-19 的配置评审。原篇：SRE-13 第 9.3 节。

### 5.3 【公开事故】Fastly，2021 年 6 月 8 日

故障 09:47（UTC）开始，09:48 被监控识别，09:58 首次对外通报，10:27 工程团队定位到触发问题的客户配置，12:35 事故缓解[[19]](https://www.fastly.com/blog/summary-of-june-8-outage)。从开始到缓解共 168 分钟，其中检测 1 分钟、定位 40 分钟（SRE-07 复算）。

放大点：报告的时间线没有展开放大的过程，SRE-07 也没有替它补原因。这起事故在全书里的用处是时间线：分段看，检测快，长的是定位和收尾。对应清单：SRE-07 的前 30 分钟、SRE-04 的线上排障。原篇：SRE-07 第 8.1 节。

### 5.4 【公开事故】Cloudflare，2022 年 6 月 21 日

一次网络配置变更在 06:27（UTC）引发故障[[20]](https://blog.cloudflare.com/cloudflare-outage-on-june-21-2022/)。受影响的 19 个数据中心只占 Cloudflare 网络的 4%，却影响了 50% 的请求[[20]](https://blog.cloudflare.com/cloudflare-outage-on-june-21-2022/)。变更做了分步部署，但分步策略直到最后一步才包含这类数据中心，前面几步验证的都不是这类站点[[20]](https://blog.cloudflare.com/cloudflare-outage-on-june-21-2022/)。配置里一个 term 的重排让一条拒绝规则提前执行，BGP 前缀被撤销，依赖这些前缀的内部负载均衡随之失效[[20]](https://blog.cloudflare.com/cloudflare-outage-on-june-21-2022/)。07:42 全部恢复正常[[20]](https://blog.cloudflare.com/cloudflare-outage-on-june-21-2022/)。

放大点：灰度的顺序没有覆盖最关键的站点。对应清单：SRE-09 的灰度、SRE-03 的爆炸半径。原篇：SRE-03 第 9.4 节。

### 5.5 【公开事故】Google Cloud VMware Engine，2023 年初开通，2024 年删除

2023 年初，Google 的运维人员走例外流程，用一个内部工具为一个客户开通了一个 GCVE 私有云；开通时一个输入参数留空，系统给它赋了一个当时无人知晓的默认值：固定一年的期限[[5]](https://cloud.google.com/blog/products/infrastructure/details-of-google-cloud-gcve-incident)。一年期满，这个私有云被删除，因为不是客户发起的删除，没有发出客户通知[[5]](https://cloud.google.com/blog/products/infrastructure/details-of-google-cloud-gcve-incident)。存放在 Google Cloud Storage 里的备份没有受影响，和第三方备份软件一起对快速恢复起了关键作用[[5]](https://cloud.google.com/blog/products/infrastructure/details-of-google-cloud-gcve-incident)。

放大点：开通走的是例外流程，留空的参数有一个没人知道的默认值，一年后才生效。对应清单：SRE-20 的「平台和例外路径」、SRE-11 的数据保护。原篇：SRE-20 第 10 章。

### 5.6 【公开事故】CrowdStrike，2024 年 7 月 19 日

04:09（UTC），CrowdStrike 给 Windows 传感器推送了一次内容配置更新；05:27，这次更新的缺陷被回滚，前后 78 分钟[[6]](https://www.crowdstrike.com/en-us/blog/falcon-content-update-preliminary-post-incident-report/)。微软估计这次更新影响了约 850 万台 Windows 设备，不到全部 Windows 机器的百分之一[[7]](https://blogs.microsoft.com/blog/2024/07/20/helping-our-customers-through-the-crowdstrike-outage/)。CrowdStrike 列出的改进项之一是对快速响应内容采用分阶段部署，从金丝雀开始[[6]](https://www.crowdstrike.com/en-us/blog/falcon-content-update-preliminary-post-incident-report/)，说明事故时这类内容没有走分阶段发布。

放大点：内容更新走的是比代码更快的通道。对应清单：SRE-01 体检里的「代码、配置、内容和策略数据都算变更」、SRE-09。原篇：SRE-01 第 10.2 节。

### 5.7 【公开事故】Google Cloud Service Control，2025 年 6 月 12 日

5 月 29 日，Service Control 增加了一项配额策略检查，代码按区域逐个上线，但出问题的代码路径需要一次策略变更才会触发，上线过程中从没被执行过[[8]](https://status.cloud.google.com/incidents/ow5i3PPK96RduMcb1SsW)。6 月 12 日，一条带空白字段的策略数据写入，几秒内复制到全球，各区域读到它，空指针让二进制崩溃并循环重启[[8]](https://status.cloud.google.com/incidents/ow5i3PPK96RduMcb1SsW)。10 分钟内定位根因，40 分钟内红按钮部署完成；事故从 10:49 持续到 13:49（太平洋时间），共 3 小时[[8]](https://status.cloud.google.com/incidents/ow5i3PPK96RduMcb1SsW)。大区域恢复更慢，因为任务重启时没有随机指数退避，对底层依赖造成了惊群[[8]](https://status.cloud.google.com/incidents/ow5i3PPK96RduMcb1SsW)。

放大点：代码分阶段了，数据没有；新增代码路径没有错误处理和功能开关保护；恢复没有退避。对应清单：SRE-01 的变更护栏、SRE-15 的重试和退避。原篇：SRE-01 第 10.3 节、SRE-22 第 4.1 节。

### 5.8 【公开事故】Cloudflare，2025 年 11 月 18 日

一次数据库权限变更让特征文件出现重复条目，文件翻倍后超过读取方的大小上限，被传播到所有机器，导致全网故障[[2]](https://blog.cloudflare.com/18-november-2025-outage/)。故障起初被误判为大规模 DDoS 攻击，从 11:20 持续到 17:06（UTC），共 5 小时 46 分钟（SRE-09 复算）。故障期间延迟升高的一个原因，是调试和可观测系统消耗了大量 CPU[[2]](https://blog.cloudflare.com/18-november-2025-outage/)。

放大点：内部生成的配置文件没有按用户输入那样校验；观测本身成了负载。对应清单：SRE-09 的配置推送、SRE-21 的「观测系统自己的可靠性」。原篇：SRE-09 第 8 章、SRE-21 第 9.2 节。

| 事故 | 推的是什么 | 放大点 | 时长 | 对应清单 |
|---|---|---|---|---|
| Cloudflare 2019 | WAF 规则 | 几秒到全球 | 27 分钟 | SRE-09、SRE-07 |
| Cloudflare 2020 | 骨干路由改动 | 切流本身出错 | 27 分钟 | SRE-13、SRE-19 |
| Fastly 2021 | 一份客户配置 | 报告未展开 | 168 分钟 | SRE-07、SRE-04 |
| Cloudflare 2022 | 网络配置 | 灰度顺序没覆盖关键站点 | 06:27 至 07:42 | SRE-09、SRE-03 |
| GCVE 2024 | 留空的参数 | 例外流程，默认一年期限 | 私有云被删除 | SRE-20、SRE-11 |
| CrowdStrike 2024 | 内容配置 | 不分阶段 | 78 分钟 | SRE-01、SRE-09 |
| Google Cloud 2025 | 策略数据 | 数据全局复制 | 3 小时 | SRE-01、SRE-15 |
| Cloudflare 2025 | 特征文件 | 不校验内部文件 | 5 小时 46 分钟 | SRE-09、SRE-21 |

![配置和数据推送：八起事故推的都不是代码](assets/27-runbook-index/fig-06.svg)

这八起事故，推的都不是代码：规则、路由、配置、参数、内容、策略、特征文件。它们走的通道比代码快，灰度和校验常常只覆盖了代码。

## 第 6 章 · 网络与物理故障域：判断和切换把一个域的故障放大

### 6.1 【公开事故】GitHub，2018 年 10 月 21 日

美东网络枢纽和美东主数据中心之间断了网，连接 43 秒就恢复了，这 43 秒却引出一连串事件，造成 24 小时 11 分钟的服务降级[[4]](https://github.blog/news-insights/company-news/oct21-post-incident-analysis/)。断网期间数据库主库被切到美西，东岸有几秒钟的写入还没复制到西岸；最终没有用户数据丢失，但这几秒的写入需要人工数据对账[[4]](https://github.blog/news-insights/company-news/oct21-post-incident-analysis/)。备份每 4 小时一次、存在公有云，恢复数 TB 的备份数据花了几个小时[[4]](https://github.blog/news-insights/company-news/oct21-post-incident-analysis/)。GitHub 的选择是把数据完整性放在站点可用性和恢复时间之前[[4]](https://github.blog/news-insights/company-news/oct21-post-incident-analysis/)。

放大点：自动切换在 43 秒的抖动里做了一个难以撤回的决定；恢复的时长由备份的位置和大小决定。对应清单：SRE-14 的「判定与切换」、SRE-11 的恢复演练。原篇：SRE-07 第 7.1 节、SRE-11 第 9 章、SRE-14 第 1.2 节。

### 6.2 【公开事故】Google Cloud 网络，2019 年 6 月 2 日

一次网络拥塞同时影响了 us-central1、us-east1、us-east4、us-west2、northamerica-northeast1 和 southamerica-east1 的实例，拥塞的链路集中在美国中部和东部之间[[21]](https://status.cloud.google.com/incident/cloud-networking/19009)。SRE-22 按报告记的时段是 11:45 到 16:10 全面恢复（太平洋时间），按区域持续 3 小时 19 分钟至 4 小时 25 分钟（265 分钟）。

放大点：故障的范围是多个区域，多可用区部署挡不住。对应清单：SRE-22 的「多区域和多云」、SRE-11 的区域级 RTO。原篇：SRE-22 第 2 章。

### 6.3 【公开事故】Meta，2021 年 10 月 4 日

例行维护里的一条命令，本意是评估全球骨干网的可用容量，结果断开了所有数据中心之间的连接[[9]](https://engineering.fb.com/2021/10/05/networking-traffic/outage-details/)。Meta 的权威 DNS 服务器运行在小型接入站点，连不上数据中心时会撤销自身前缀的 BGP 通告；整个骨干网都断掉时，每个站点都同时做了这个动作，全球都解析不到 Meta 的域名[[9]](https://engineering.fb.com/2021/10/05/networking-traffic/outage-details/)。解析失败的客户端反复重试，Cloudflare 公共解析器收到的相关查询涨到平时的 30 倍[[22]](https://blog.cloudflare.com/october-2021-facebook-outage/)。工程师进机房要走安全门禁流程，恢复时按长期演练过的「storm」做法分批重启，防止流量一次涌回[[9]](https://engineering.fb.com/2021/10/05/networking-traffic/outage-details/)。

放大点：单个站点正确的保护动作，在所有站点同时触发时成了全局故障；远程管理通道和生产网络一起断了。对应清单：SRE-13 的「切之前：确认问题」、SRE-07 的分批恢复、SRE-16 的演练。原篇：SRE-07 第 7.3 节、SRE-13 第 9.1 节。

### 6.4 【公开事故】AWS us-east-1，2021 年 12 月 7 日

上午 7:30（太平洋时间），主网络里一个服务的自动扩容活动，触发了内部网络中大量客户端的意外行为，连接数激增，压垮了内部网络和主网络之间的网络设备[[11]](https://aws.amazon.com/message/12721/)。拥塞立即影响了运维团队的实时监控数据[[11]](https://aws.amazon.com/message/12721/)。EC2 API 从 7:33 开始错误率升高，RDS、EMR、Workspaces 的客户无法创建新资源，支持中心创建工单从 7:33 到 14:25 受影响[[11]](https://aws.amazon.com/message/12721/)。SRE-13 记的 Route 53 API 从 7:30 到 14:30 受损 7 小时，已有的记录和解析不受影响；SRE-22 按报告记的时段是 7:30 到 14:22 网络设备全部恢复，6 小时 52 分钟。

放大点：监控、控制面和支持渠道都依赖出问题的内部网络；跑着的东西没事，新建的东西建不出来。对应清单：SRE-21 的「观测系统自己的可靠性」、SRE-13 的「切流路径的控制面状态」、SRE-22 的依赖评审。原篇：SRE-13 第 9.2 节、SRE-21 第 9.1 节、SRE-22 第 3.2 节。

### 6.5 【公开事故】Azure WAN，2023 年 1 月 25 日

客户连接多个 Azure 区域里的资源时遇到长延迟或超时，Microsoft 365 等服务也受影响[[23]](https://azure.status.microsoft/status/history/?trackingId=VSG1-B90)。SRE-22 按报告记的时段是 07:08 到 12:43（UTC），5 小时 35 分钟。

放大点：广域网是多个区域共用的层。对应清单：SRE-22 的多区域评审、SRE-03 的共因故障。原篇：SRE-22 第 2 章。

### 6.6 【公开事故】Google Cloud europe-west9，2023 年 4 月 25 日

巴黎区域一个数据中心的冷却系统水管漏水，随后电池室起火，火灾用了近 16 小时才扑灭[[24]](https://status.cloud.google.com/incidents/dS9ps52MUnxQfyDGPfkY)。时间线上，16:46 漏水，17:31 工程师收到告警，18:37 决定预防性断电这个集群[[24]](https://status.cloud.google.com/incidents/dS9ps52MUnxQfyDGPfkY)；从故障开始到决定行动用了 111 分钟（SRE-11 复算）。

放大点：一个可用区可以整体失效十几个小时以上；告警和决策本身就用掉了快两个小时。对应清单：SRE-03 的「静态稳定的容量」、SRE-11 的 RTO 分段。原篇：SRE-03 第 6.3 节、SRE-11 第 3.2 节。

| 事故 | 坏的是哪一层 | 放大点 | 时长 | 对应清单 |
|---|---|---|---|---|
| GitHub 2018 | 两个站点间的网络 | 43 秒内的自动切换 | 24 小时 11 分钟 | SRE-14、SRE-11 |
| Google Cloud 2019 | 区域间网络 | 多个区域同时受影响 | 按区域 3 小时 19 分钟至 4 小时 25 分钟 | SRE-22、SRE-11 |
| Meta 2021 | 骨干网 | 所有站点同时撤销通告 | 全球解析失败 | SRE-13、SRE-07 |
| AWS 2021 | 内部网络 | 监控和控制面共用这张网 | 6 小时 52 分钟 | SRE-21、SRE-13 |
| Azure 2023 | 广域网 | 多个区域共用的层 | 5 小时 35 分钟 | SRE-22、SRE-03 |
| europe-west9 2023 | 一个可用区的机房 | 漏水后起火 | 灭火近 16 小时 | SRE-03、SRE-11 |

![网络与物理故障域：六起事故里，坏的都是多个系统共用的一层](assets/27-runbook-index/fig-07.svg)

这六起事故，坏的都是多个系统共用的一层：站点间的链路、骨干网、内部网络、广域网、机房。放大它们的是建在这一层上的判断和切换，以及同样建在这一层上的监控和管理通道。

## 第 7 章 · 依赖、容量与亚稳态：每台机器的保护动作同时触发

### 7.1 【公开事故】DynamoDB，2015 年 9 月 20 日

DynamoDB 的存储服务器要从元数据服务取自己负责哪些分区的成员信息，规定时间内取不到就重试，并暂时停止接受请求[[10]](https://aws.amazon.com/message/5467D2/)。事故前几个月，客户快速采用了全局二级索引，成员信息因此变大；一次短暂的网络抖动后，大量存储服务器同时请求这些变大的成员信息，处理变慢，超过时限[[10]](https://aws.amazon.com/message/5467D2/)。到凌晨 2:37，客户请求的错误率超过过去 3 年的任何水平，最终稳定在约 55%；到 7:10 降到大多数客户能恢复正常的水平[[10]](https://aws.amazon.com/message/5467D2/)，共 273 分钟（SRE-14 复算）。

放大点：单台服务器的自停是保护，所有服务器同时自停、同时重试，就成了亚稳态故障。对应清单：SRE-15 的重试和隔离、SRE-14 的「缓存与元数据」。原篇：SRE-14 第 10.1 节。

### 7.2 【公开事故】AWS Kinesis，2020 年 11 月 25 日

AWS 给 Kinesis 的前端集群加容量，新加的容量让集群里所有服务器的线程数超过了操作系统配置的上限，缓存构建无法完成，前端没法把请求路由到后端[[25]](https://aws.amazon.com/message/11201/)。故障没有停在 Kinesis：Cognito、CloudWatch、Lambda 都受了影响[[25]](https://aws.amazon.com/message/11201/)。SRE-22 按报告记的时段是 5:15 第一批告警到 22:23 恢复正常，17 小时 8 分钟。

放大点：扩容这个本来用来解决容量问题的动作撞上了一个没人记下的上限；下游服务把 Kinesis 当成了硬依赖。对应清单：SRE-10 的「列出关键资源，找出最先接近上限的一个」、SRE-22 的依赖评审。原篇：SRE-22 第 3.1 节。

### 7.3 【公开事故】Slack，2021 年 1 月 4 日

Slack 的一个 AWS Transit Gateway 过载：6:57（美西时间）时 Slack 仍在线，消息发送成功率降至 99%，平时在 99.999% 以上；随后 7:00 整点小高峰叠加丢包，web 层调用后端的延迟升高、资源被占满[[12]](https://slack.engineering/slacks-outage-on-january-4th-2021/)。线程等待让 CPU 利用率下降，触发了自动缩容；随后 Slack 在 7:01 到 7:15 之间试图给 web 层加 1,200 台服务器，开机器的 provision-service 撞上了 Linux 打开文件数的上限和一项 AWS 配额[[12]](https://slack.engineering/slacks-outage-on-january-4th-2021/)。整个过程中工程师没有监控看板可用：看板与告警服务与后端数据库不在同一 VPC、依赖过载的 Transit Gateway 而先失效（指标后端仍可直接查询），随后又因 provision-service 过载开不出新的看板服务实例[[12]](https://slack.engineering/slacks-outage-on-january-4th-2021/)。复盘未给出事故确切开始时刻，从 6:57 这一观测点到 10:40 网络恢复正常共 223 分钟（SRE-15 复算）。

放大点：依赖变慢让 CPU 下降，扩缩容系统读反了信号；扩容本身也是一个依赖；看板和扩容共用同一个开机器的服务。对应清单：SRE-15 的依赖护栏、SRE-18 的扩缩、SRE-05 的「监控系统本身的监控」。原篇：SRE-15 第 9.1 节、SRE-07 第 4.4 节。

### 7.4 【公开事故】Roblox，2021 年 10 月 28 日

故障从 10 月 28 日开始，10 月 31 日完全恢复，持续 73 小时[[26]](https://postmortem.io/incidents/roblox--2022-01-20--return-to-service-oct-2021-outage/)。Roblox 用同一个 Consul 集群做服务发现、健康检查、会话锁和 KV 存储；在异常高的读写负载下启用了 Consul 一个较新的 streaming 特性，导致过度争用，负载还触发了 BoltDB 的一个病态性能问题[[26]](https://postmortem.io/incidents/roblox--2022-01-20--return-to-service-oct-2021-outage/)。遥测系统和 Consul 之间有循环依赖，Consul 不健康时，本可以帮他们找到问题的遥测数据也没有了[[26]](https://postmortem.io/incidents/roblox--2022-01-20--return-to-service-oct-2021-outage/)。

放大点：一个依赖承担的用途越多，它坏掉时能用来排障和恢复的东西就越少。对应清单：SRE-15 的隔离、SRE-21 的「观测系统自己的可靠性」。原篇：SRE-15 第 9.2 节。

| 事故 | 保护动作或依赖 | 放大点 | 时长 | 对应清单 |
|---|---|---|---|---|
| DynamoDB 2015 | 取不到成员信息就自停、重试 | 所有服务器同时做 | 错误率约 55%，273 分钟 | SRE-15、SRE-14 |
| Kinesis 2020 | 加容量 | 线程数超过系统上限 | 17 小时 8 分钟 | SRE-10、SRE-22 |
| Slack 2021 | 按 CPU 自动缩容、扩容 | 信号读反；扩容撞上上限 | 6:57 观测点至 10:40（223 分钟） | SRE-15、SRE-18 |
| Roblox 2021 | 一个 Consul 多种用途 | 遥测循环依赖 | 73 小时 | SRE-15、SRE-21 |

![依赖、容量与亚稳态：保护动作同时触发，扩容撞上没记下的上限](assets/27-runbook-index/fig-08.svg)

这四起事故，都有一个本来是保护或补救的动作：自停、重试、扩容、缩容。单独看每个动作都对，同时发生、或撞上一个没人记下的上限时，它们把故障拖长了。

## 第 8 章 · 数据与自动化：执行以后很难撤回

### 8.1 【公开事故】GitLab.com，2017 年 1 月 31 日

起因是一次修复复制的操作：本该删除从库的数据目录，结果删掉了主库的[[27]](https://about.gitlab.com/blog/2017/02/10/postmortem-of-database-outage-of-january-31/)。备份链条多处失效：数据库服务器没有启用磁盘快照，定期的 pg_dump 备份也没在工作，因为备份脚本用的是 9.2 版本的工具，而数据库已经升级到 9.6[[27]](https://about.gitlab.com/blog/2017/02/10/postmortem-of-database-outage-of-january-31/)。最后靠一份为压测临时拍的 LVM 快照恢复，丢失了 17:20 到 00:00（UTC）之间的数据库修改，估计约 5,000 个项目、5,000 条评论和 700 个新用户账号，停机约 18 小时[[27]](https://about.gitlab.com/blog/2017/02/10/postmortem-of-database-outage-of-january-31/)。

放大点：备份失败是无声的，没有人验证过恢复；救场的是一份为别的目的做的拷贝。对应清单：SRE-11 的「恢复演练」、SRE-14 的「复制与 RPO」。原篇：SRE-07 第 7.2 节、SRE-08 第 10.3 节、SRE-11 第 9 章。

### 8.2 【公开事故】Diskerase，Google SRE 书记录的自动化事故

Google 的机架退役流程里有一步叫 Diskerase，擦除机器的磁盘。一次退役自动化在 Diskerase 成功之后失败，重跑时算出还需要擦盘的机器集合是空集，而这段代码把空集解释为「全部」[[13]](https://sre.google/sre-book/automation-at-google/)。几分钟之内，Diskerase 擦掉了 CDN 全部机器的磁盘；团队用了将近两天重装机器，又用了几周审计自动化，加入限速在内的合理性检查，并把退役流程改成幂等[[13]](https://sre.google/sre-book/automation-at-google/)。SRE 书没有给出这起事故的日期。

放大点：一个合法的边界值触发了错误，执行得太快，人没有时间介入。对应清单：SRE-24 的「自动修复」、SRE-25 的「工具与权限」。原篇：SRE-24 第 5.3 节。

### 8.3 【公开事故】DynamoDB，2025 年 10 月 19 日

10 月 19 日 23:48 起（太平洋时间），us-east-1 的 DynamoDB API 错误率升高；起因是自动化 DNS 管理系统里一个潜在的竞态条件，让区域端点的 DNS 记录变成了空记录，自动化无法自行修复[[28]](https://aws.amazon.com/message/101925/)。一个延迟的 DNS Enactor 检查过「这份计划比已经应用的新」，可是处理拖得太久，写入时检查已经过时，旧计划覆盖了新计划，另一个 Enactor 的清理流程随后删掉了这份旧计划[[28]](https://aws.amazon.com/message/101925/)。02:25 恢复全部 DNS 信息[[28]](https://aws.amazon.com/message/101925/)，从 23:48 算起 157 分钟（SRE-14 复算）。DynamoDB 恢复以后，EC2 的内部管理组件 DWFM 进入拥塞崩溃，随后 Network Manager 网络状态积压使新实例启动失败持续到 10:36；10:37 起陆续可启动但部分新实例仍有连通性问题，直到 13:50 全部 EC2 API 与新实例启动才恢复正常[[28]](https://aws.amazon.com/message/101925/)。

放大点：检查和执行之间状态变了；自动化留下的错误状态它自己修不了；一个服务恢复后，依赖它的管理组件又在恢复中崩溃。对应清单：SRE-14 的「判定与切换」、SRE-22 的依赖评审、SRE-25 的「步骤之间有检查」。原篇：SRE-14 第 10.2 节、SRE-22 第 3.2 节。

| 事故 | 执行了什么 | 放大点 | 后果 | 对应清单 |
|---|---|---|---|---|
| GitLab 2017 | 删掉了主库的数据目录 | 备份无声失败，没验证过恢复 | 停机约 18 小时，丢失约 6 小时 40 分钟的修改 | SRE-11、SRE-14 |
| Diskerase | 把空集当成「全部」去擦盘 | 执行太快，人来不及介入 | CDN 全部机器的磁盘被擦 | SRE-24、SRE-25 |
| DynamoDB 2025 | 旧的 DNS 计划覆盖新计划 | 检查过时；自动化修不了 | 新实例启动失败至 10:36，13:50 全部恢复 | SRE-14、SRE-22 |

![数据与自动化：三起事故里，错误一执行就很难撤回](assets/27-runbook-index/fig-09.svg)

这三起事故，错误都落在了数据和状态上：删掉的目录、擦掉的磁盘、写空的记录。执行以后很难撤回，所以挡错要在执行之前，并且要能验证恢复。

## 第 9 章 · 26 起事故的共同点，各对应一份清单

### 9.1 分类之外的六个共同点

按触发方式分类，方便查找；按共同点看，才知道自己的系统该查什么。把第 4–8 章的 26 起事故放在一起，反复出现的放大方式有六种（本文归纳）：

1. **触发很小**。一个输错的参数[[3]](https://aws.amazon.com/message/41926/)、43 秒的断网[[4]](https://github.blog/news-insights/company-news/oct21-post-incident-analysis/)、一份有误的 ID 列表[[14]](https://www.atlassian.com/engineering/post-incident-review-april-2022-outage)、一个留空的参数[[5]](https://cloud.google.com/blog/products/infrastructure/details-of-google-cloud-gcve-incident)、一个空集[[13]](https://sre.google/sre-book/automation-at-google/)。触发本身几乎无法完全杜绝，能控制的是一次操作最多能影响多少。
2. **快通道绕过了灰度**。代码有分阶段发布，内容、配置、策略数据和操作系统更新走了更快的路[[6]](https://www.crowdstrike.com/en-us/blog/falcon-content-update-preliminary-post-incident-report/)[[8]](https://status.cloud.google.com/incidents/ow5i3PPK96RduMcb1SsW)[[15]](https://www.datadoghq.com/blog/2023-03-08-multiregion-infrastructure-connectivity-issue/)。灰度只覆盖了它覆盖的那条路。
3. **保护动作同时触发**。撤销 BGP 通告[[9]](https://engineering.fb.com/2021/10/05/networking-traffic/outage-details/)、自停并重试[[10]](https://aws.amazon.com/message/5467D2/)、按 CPU 缩容[[12]](https://slack.engineering/slacks-outage-on-january-4th-2021/)。每个单元单独看都对，同时做就成了全局故障。
4. **观测和处置工具和故障在同一个故障域**。服务健康面板依赖 S3[[3]](https://aws.amazon.com/message/41926/)，监控走拥塞的内部网络[[11]](https://aws.amazon.com/message/12721/)，看板跨 VPC 依赖过载的 Transit Gateway 而失效且开不出新实例[[12]](https://slack.engineering/slacks-outage-on-january-4th-2021/)，遥测和 Consul 循环依赖[[26]](https://postmortem.io/incidents/roblox--2022-01-20--return-to-service-oct-2021-outage/)，调试系统在故障时吃掉 CPU[[2]](https://blog.cloudflare.com/18-november-2025-outage/)。最需要看清的时候，看不清。
5. **恢复本身是一次冲击**。没有随机退避的重启造成惊群[[8]](https://status.cloud.google.com/incidents/ow5i3PPK96RduMcb1SsW)，Meta 靠分批重启避免流量一次涌回[[9]](https://engineering.fb.com/2021/10/05/networking-traffic/outage-details/)，DynamoDB 恢复后 EC2 的管理组件又在拥塞中崩溃[[28]](https://aws.amazon.com/message/101925/)。
6. **恢复没有被验证过**。备份无声失败了很久[[27]](https://about.gitlab.com/blog/2017/02/10/postmortem-of-database-outage-of-january-31/)，恢复数 TB 的备份要几个小时[[4]](https://github.blog/news-insights/company-news/oct21-post-incident-analysis/)，一个可用区的火灾近 16 小时才扑灭[[24]](https://status.cloud.google.com/incidents/dS9ps52MUnxQfyDGPfkY)。恢复要多久，只有演练过才知道。

| 共同点 | 案例 | 先查哪份清单 |
|---|---|---|
| 触发很小 | S3 2017、GitHub 2018、Atlassian 2022、GCVE 2024、Diskerase | SRE-09 批量、SRE-24 限速 |
| 快通道绕过灰度 | CrowdStrike 2024、Google Cloud 2025、Datadog 2023、Cloudflare 2019、Cloudflare 2025 | SRE-01 变更护栏、SRE-09、SRE-18 旁路 |
| 保护动作同时触发 | Meta 2021、DynamoDB 2015、Slack 2021 | SRE-15 依赖护栏、SRE-13 切流 |
| 观测和故障同域 | S3 2017、AWS 2021、Slack 2021、Roblox 2021、Cloudflare 2025 | SRE-05、SRE-21 观测自己的可靠性、SRE-07 |
| 恢复是一次冲击 | Google Cloud 2025、Meta 2021、DynamoDB 2025 | SRE-07 分批恢复、SRE-15 退避 |
| 恢复没验证过 | GitLab 2017、GitHub 2018、europe-west9 2023 | SRE-11 恢复演练、SRE-16 |

![六个共同点比五个分类更值得记，每个对应一份先查的清单](assets/27-runbook-index/fig-10.svg)

### 9.2 共同点对应四项中的哪一项

六个共同点里，第 1、2 条是闭环机制的问题：变更的范围和通道没有被限制；第 3、5 条是设计问题：保护和恢复的动作没有考虑「所有单元同时做」；第 4 条是度量现状的问题：量现状的工具和被量的系统坏在一起；第 6 条是目标的问题：RTO 写了，但从没被实测过（本文归纳）。

这也解释了为什么全书的清单要按目标、现状、差距、闭环来排。事故是差距已经发生以后的记录，清单是差距发生以前的规则；每一个共同点，都能找到本该挡住它的那一步。

## 第 10 章 · 把案例库变成自己的演练题

### 10.1 从一起事故到一道题

SRE-16 讲过演练题要从没验证过的目标里挑，写成可证伪的假设。案例库可以省掉想题的时间，做法分五步（建议）：

1. **挑一起事故**：优先挑和自己架构相近、放大方式在第 9 章六个共同点里的。
2. **找出放大点**：照第 4–8 章每节的「放大点」一行，写下这起事故是怎样从一个小触发放大的。
3. **换成自己的路径**：在自己的系统里找对应的路径。例如 S3 2017 换成「我们的下线工具一次最多能摘掉多少容量」，Slack 2021 换成「依赖变慢时，我们的扩缩容会往哪个方向动」。
4. **写成可证伪的假设**：按 SRE-16 的格式，写明稳定状态的指标和数值，以及预期的结果。
5. **演练并记录**：实测结果和对应的目标并排记下来，没过的变成行动项，按 SRE-08 的方式追踪。

![从一起公开事故到一道自己的演练题，五步](assets/27-runbook-index/fig-11.svg)

### 10.2 新读到的事故按同样的五栏入库

公开事故还会继续发生。读到一份新的事故报告，可以按本卷的格式摘五栏（建议）：时间、触发、放大点、时长和口径、对应清单。SRE-08 第 10 章讲过怎样读公开事故，尤其要看止损用了什么工具、恢复时做了什么取舍。

时长要写明口径。SRE-22 提醒过，影响期不等于完全恢复：Cloudflare 2025 年那次，核心流量 14:30 已基本恢复，全部系统到 17:06 才恢复。把别人的时长拿来对照自己的 RTO 时，要先对齐口径。

### 10.3 全书的四步在这里收拢

全书从 SRE-01 讲到 SRE-26，讲的是同一件事：先写下目标，再按正确的口径和粒度量出现状，计算差距，用闭环把差距收回来；执行闭环的从值班的人变成平台和控制器，再变成 Agent 加人签字。这一卷把两端收拢：清单是写下来的闭环规则，508 项检查各对应四步中的一步；事故反映的是别人已经发生的差距，26 起事故的六个共同点，各指向一份本该挡住它的清单。

用这本书的方式（建议）：每季度走一遍该走的清单，把通用判定校准成自己系统的阈值；每季度从案例库挑一道题演练，结果记下来；读到新的事故，入库，再对照一遍自己的系统。


## 第 11 章 · 反模式与边界

### 11.1 反模式

- **清单当打勾表**：条目勾上了，拿不出对应的指标、文档或演练记录。全书 508 项都附有通用判定，照搬到团队内部清单时如果把判定删掉、只留动作，勾上和没勾上就没有区别。
- **事故只记名字**：记得 CrowdStrike、Meta、GitLab，记不住它们是怎样放大的。案例库的价值在「放大点」那一行。
- **按后果分类**：把事故分成「大」和「小」，或按受影响的用户数排。按触发方式和放大方式分，才能找到自己系统里对应的路径。
- **拿别人的时长当自己的 RTO**：公开报告的时长口径不一，也不是你的系统。只能用来提醒量级，不能替代自己的实测。
- **只抄行动项，不抄约束**：抄了「加限速」，没抄「低于最低容量就拒绝」；抄了「分阶段发布」，没把配置和数据算进去。
- **案例库不更新**：一年没有新增，也没有一道题出自它。

### 11.2 边界

- **26 起事故不是样本**：它们是全书各篇为说明某个机制挑出来读的，不代表事故的总体分布。公开报告本身就有选择偏差：写出来的往往是影响大、原因清楚的那些。
- **分类和共同点是本文的归纳**：同一起事故常有几层原因，归到哪一类取决于看哪一层，「放大点」都是推论。
- **时长口径不一**：有的按影响期，有的按全部恢复，有的是原篇按报告时间点复算的；本卷沿用原篇的数字。
- **清单的统计会随修订变化**：条目数按 2026 年 11 月各篇最后一个 Runbook 章节里的勾选项计数，原篇修订后会变。
- **本卷不重复原篇的论证**：每起事故只摘时间、触发、放大和恢复，经过和推理在原篇里。

## 第 12 章 · Runbook：用这本书做一次季度复查

每季度做一次。前两组是清单本身，第三组按第 9 章的六个共同点逐项自查，第四组是案例库。

### 12.1 清单能用

- [ ] **每一项都有判定**：判定：团队在用的清单保留了每项的验证标准，并把书里的示例阈值换成了本服务的具体指标与命令。
- [ ] **清单挂到流程里**：判定：上线评审引用 SRE-02、SRE-05、SRE-06 的清单，变更模板引用 SRE-09，事故模板引用 SRE-07 和 SRE-04。
- [ ] **季度三份走过**：判定：本季度走过 SRE-17、SRE-01、SRE-26 三份清单，结果记录。
- [ ] **清单按自己的系统改过**：判定：命令、阈值和参数换成了自己系统的值，并在演练里用过一次。

### 12.2 事故中只翻两份

- [ ] **前 30 分钟有人照做**：判定：最近一次事故的记录能对上 SRE-07 清单的前几项：判断是不是事故、宣布、定级。
- [ ] **先止损**：判定：最近一次事故里，止损动作的开始和结束时间有记录，对上 SRE-04 清单的止损项。

### 12.3 六个共同点自查

- [ ] **一次操作的范围有上限**：判定：下线、删除、擦除类工具都有数量或比例上限，超过要拆分或签字。
- [ ] **所有通道都分阶段**：判定：代码、配置、内容、策略数据和操作系统更新都列在发布通道清单里，每条都有灰度和一键回退。
- [ ] **保护动作考虑了同时触发**：判定：自停、重试、撤销通告、按指标扩缩这类动作，都回答过「所有实例同时做会怎样」。
- [ ] **观测和管理通道不和被观测的系统同域**：判定：能说出监控、看板、通报渠道和远程管理各依赖什么，没有一样依赖它要观测的系统。
- [ ] **恢复有控速**：判定：重启和回切有随机退避或分批，演练里测过恢复时的流量曲线。
- [ ] **恢复测过**：判定：最近一个季度按线上数据量做过一次恢复演练，实测用时记录下来，和 RTO 对过。

### 12.4 案例库在用

- [ ] **每季度一道题**：判定：本季度至少一次演练的题目出自案例库，假设和结果有记录。
- [ ] **新事故入库**：判定：本季度读到的公开事故按时间、触发、放大点、时长和口径、对应清单五栏摘录，至少一起对照过自己的系统。

## 延伸阅读

- 📎 [SRE-00｜索引｜SRE-RunBook：地图、篇目与阅读路径](./README.md)：全书地图和阅读路径
- 📎 [SRE-08｜地基｜复盘与组织学习：无责复盘、行动项闭环、怎么读公开事故](./08-postmortem.md)：怎么读一份公开事故报告
- 📎 [SRE-09｜地基｜变更是头号故障源：发布、灰度、回滚与冻结](./09-change-management.md)：配置和数据推送也是变更
- 📎 [SRE-15｜韧性｜依赖治理：超时、重试预算、熔断、降级与亚稳态故障](./15-dependency-governance.md)：保护动作同时触发的机制
- 📎 [SRE-16｜韧性｜演练与混沌工程：从 game day 到持续验证](./16-chaos-drills.md)：把案例写成可证伪的假设
- 📎 [SRE-17｜韧性｜可靠性度量：目标、现状、差距，口径与粒度](./17-reliability-metrics.md)：口径和粒度的定义
- 📎 [SRE-22｜云原生｜云也会坏：公有云事故、多区域与多云的取舍、FinOps](./22-cloud-also-fails.md)：公有云事故的时长和口径
- 📎 [SRE-26｜AI 时代｜SRE 的下一个十年：角色、技能与组织](./26-next-decade.md)：新加的四项度量

## 已知局限与修订记录

1. **统计是按文本计数**：清单条目数和带判定的条目数，按各篇最后一个 Runbook 章节里的勾选项和「判定 / 判断标准 / 做到了」字样计数。
2. **事故的细节以原篇和原始报告为准**：本卷只做摘录，复算的时长沿用原篇。
3. **分类和共同点是归纳**：换一个视角可以分得不同。
4. **Diskerase 没有日期**：SRE 书没有给出，本卷不补。
5. **没有覆盖的部分**：全书没有读过的公开事故，本卷不收录。

修订记录：2026-11-29 初版。

## 参考文献

按正文首次引用顺序编号，资料核对于 2026 年 11 月。

[1] U.S. SEC. SEC Charges Knight Capital With Violations of Market Access Rule (2013) [https://www.sec.gov/newsroom/press-releases/2013-222](https://www.sec.gov/newsroom/press-releases/2013-222)

[2] Matthew Prince. Cloudflare outage on November 18, 2025. Cloudflare Blog (2025) [https://blog.cloudflare.com/18-november-2025-outage/](https://blog.cloudflare.com/18-november-2025-outage/)

[3] Amazon Web Services. Summary of the Amazon S3 Service Disruption in the Northern Virginia (US-EAST-1) Region (2017) [https://aws.amazon.com/message/41926/](https://aws.amazon.com/message/41926/)

[4] Jason Warner. October 21 post-incident analysis. The GitHub Blog (2018) [https://github.blog/news-insights/company-news/oct21-post-incident-analysis/](https://github.blog/news-insights/company-news/oct21-post-incident-analysis/)

[5] Google Cloud Blog, Details of Google Cloud GCVE incident (2024) [https://cloud.google.com/blog/products/infrastructure/details-of-google-cloud-gcve-incident](https://cloud.google.com/blog/products/infrastructure/details-of-google-cloud-gcve-incident)

[6] CrowdStrike. Preliminary Post Incident Review (PIR): Content Configuration Update Impacting the Falcon Sensor and the Windows Operating System (BSOD) (2024) [https://www.crowdstrike.com/en-us/blog/falcon-content-update-preliminary-post-incident-report/](https://www.crowdstrike.com/en-us/blog/falcon-content-update-preliminary-post-incident-report/)

[7] David Weston (Microsoft). Helping our customers through the CrowdStrike outage. Official Microsoft Blog (2024) [https://blogs.microsoft.com/blog/2024/07/20/helping-our-customers-through-the-crowdstrike-outage/](https://blogs.microsoft.com/blog/2024/07/20/helping-our-customers-through-the-crowdstrike-outage/)

[8] Google Cloud. Multiple GCP products are experiencing Service issues, incident report (2025) [https://status.cloud.google.com/incidents/ow5i3PPK96RduMcb1SsW](https://status.cloud.google.com/incidents/ow5i3PPK96RduMcb1SsW)

[9] Meta. More details about the October 4 outage. Engineering at Meta (2021) [https://engineering.fb.com/2021/10/05/networking-traffic/outage-details/](https://engineering.fb.com/2021/10/05/networking-traffic/outage-details/)

[10] AWS. Summary of the Amazon DynamoDB Service Disruption and Related Impacts in the US-East Region (2015) [https://aws.amazon.com/message/5467D2/](https://aws.amazon.com/message/5467D2/)

[11] AWS. Summary of the AWS Service Event in the Northern Virginia (US-EAST-1) Region (2021) [https://aws.amazon.com/message/12721/](https://aws.amazon.com/message/12721/)

[12] Laura Nolan. Slack's Outage on January 4th 2021. Slack Engineering (2021) [https://slack.engineering/slacks-outage-on-january-4th-2021/](https://slack.engineering/slacks-outage-on-january-4th-2021/)

[13] Niall Murphy, John Looney, Michael Kacirek. The Evolution of Automation at Google. Site Reliability Engineering, Ch.7, 2016 [https://sre.google/sre-book/automation-at-google/](https://sre.google/sre-book/automation-at-google/)

[14] Atlassian. Post-Incident Review on the Atlassian April 2022 outage (2022) [https://www.atlassian.com/engineering/post-incident-review-april-2022-outage](https://www.atlassian.com/engineering/post-incident-review-april-2022-outage)

[15] Datadog. 2023-03-08 Incident: Infrastructure connectivity issue affecting multiple regions. Datadog blog (2023) [https://www.datadoghq.com/blog/2023-03-08-multiregion-infrastructure-connectivity-issue/](https://www.datadoghq.com/blog/2023-03-08-multiregion-infrastructure-connectivity-issue/)

[16] OpenAI. API, ChatGPT & Sora Facing Issues: Postmortem of the December 11, 2024 incident. status.openai.com (2024) [https://status.openai.com/incidents/ctrsv3lwd797](https://status.openai.com/incidents/ctrsv3lwd797)

[17] John Graham-Cumming. Details of the Cloudflare outage on July 2, 2019. Cloudflare Blog (2019) [https://blog.cloudflare.com/details-of-the-cloudflare-outage-on-july-2-2019/](https://blog.cloudflare.com/details-of-the-cloudflare-outage-on-july-2-2019/)

[18] Cloudflare. Cloudflare outage on July 17, 2020. Cloudflare Blog (2020) [https://blog.cloudflare.com/cloudflare-outage-on-july-17-2020/](https://blog.cloudflare.com/cloudflare-outage-on-july-17-2020/)

[19] Nick Rockwell. Summary of June 8 outage. Fastly (2021) [https://www.fastly.com/blog/summary-of-june-8-outage](https://www.fastly.com/blog/summary-of-june-8-outage)

[20] Cloudflare. Cloudflare outage on June 21, 2022 [https://blog.cloudflare.com/cloudflare-outage-on-june-21-2022/](https://blog.cloudflare.com/cloudflare-outage-on-june-21-2022/)

[21] Google Cloud. Google Cloud Networking Incident #19009. status.cloud.google.com (2019) [https://status.cloud.google.com/incident/cloud-networking/19009](https://status.cloud.google.com/incident/cloud-networking/19009)

[22] Cloudflare. Understanding how Facebook disappeared from the Internet. Cloudflare Blog (2021) [https://blog.cloudflare.com/october-2021-facebook-outage/](https://blog.cloudflare.com/october-2021-facebook-outage/)

[23] Microsoft Azure. Azure Incident History - Tracking ID: VSG1-B90. azure.status.microsoft (2023) [https://azure.status.microsoft/status/history/?trackingId=VSG1-B90](https://azure.status.microsoft/status/history/?trackingId=VSG1-B90)

[24] Google Cloud. Multiple Google Cloud services in the europe-west9-a zone are impacted. Google Cloud Service Health (2023) [https://status.cloud.google.com/incidents/dS9ps52MUnxQfyDGPfkY](https://status.cloud.google.com/incidents/dS9ps52MUnxQfyDGPfkY)

[25] Amazon Web Services. Summary of the Amazon Kinesis Event in the Northern Virginia (US-EAST-1) Region. aws.amazon.com (2020) [https://aws.amazon.com/message/11201/](https://aws.amazon.com/message/11201/)

[26] Daniel Sturman et al. Roblox Return to Service. Roblox / postmortem.io (2022) [https://postmortem.io/incidents/roblox--2022-01-20--return-to-service-oct-2021-outage/](https://postmortem.io/incidents/roblox--2022-01-20--return-to-service-oct-2021-outage/)

[27] GitLab. Postmortem of database outage of January 31. GitLab Blog (2017) [https://about.gitlab.com/blog/2017/02/10/postmortem-of-database-outage-of-january-31/](https://about.gitlab.com/blog/2017/02/10/postmortem-of-database-outage-of-january-31/)

[28] AWS. Summary of the Amazon DynamoDB Service Disruption in the Northern Virginia (US-EAST-1) Region (2025) [https://aws.amazon.com/message/101925/](https://aws.amazon.com/message/101925/)

---

上一篇：[SRE-30｜地基｜大规模 SRE 组织演进：On-call 经济学、错误预算治理与跨区域事故指挥](./30-large-scale-sre-org.md) · [目录](./README.md) · 下一篇：[SRE-28｜索引｜可靠性算术速查：七组公式、适用条件与复算脚本](./28-reliability-arithmetic.md)
