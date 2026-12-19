# SRE-00｜索引｜SRE-RunBook：地图、篇目与阅读路径

> 🎯 **这本书解决什么问题**：可靠性工作容易散成一堆互不相干的工具和流程：监控、告警、值班、复盘、容灾、混沌、平台、Agent。这本书按「目标、现状、差距、完整链路」四项把它们串起来，讲清每样东西落在哪一项。
>
> 使用方式：第一次读从 SRE-01、SRE-02 开始；带着具体问题来的，按下面的阅读路径跳读。每篇末尾都有一节 Runbook 清单，SRE-27 把它们汇总成一张总表；SRE-28 把散在各篇的公式收成速查表，配一个复算脚本。文中公开数据核对于 2026 年 11 月。

## 一句话主张

可靠性工作分四步：写下目标（SLO、RTO/RPO），按正确的口径和粒度量出现状，算出差距，再用反馈闭环把差距收回来。运维、SRE、云原生、AI 四个阶段变的是谁来执行这个完整链路：先是值班的人，然后是平台与控制器，现在是 Agent 起草、人签字。四步本身没有变。

![执行者换了四代，可靠性始终走完目标到完整链路四步](assets/00-overview/fig-01.svg)

| 项 | 含义 | 典型载体 | 首次展开 |
|---|---|---|---|
| 目标 | 要达到什么，写成可检验的数 | SLO、错误预算、RTO/RPO、容量水位线 | SRE-02、SRE-11 |
| 现状 | 实际是多少，带口径、窗口、粒度 | SLI、可观测数据、演练结果 | SRE-05、SRE-17 |
| 差距 | 目标减现状，定位到组件、故障域和时间窗 | 燃烧率、未达标清单、复盘行动项 | SRE-06、SRE-17 |
| 完整链路 | 谁按什么规则把差距收回来，收回后怎么验证 | 告警、处置、复盘、变更；控制循环；Agent 提案加人签字 | SRE-07、SRE-08、SRE-18、SRE-25 |

## 篇目

全书 30 篇正文（SRE-01–26 加扩展专题 SRE-29 Agent 完整链路工程、SRE-30 大规模 SRE 组织演进、SRE-31 大促与重大活动峰值保障、SRE-32 多 Agent 故障仲裁与主权交接），分地基、韧性、云原生、AI 时代四层，另有两篇索引卷 SRE-27、SRE-28；合计约 127 万字符、339 张图（本文统计，含总览 2 张；字符数含参考文献）。每篇末尾的 Runbook 清单共 560 项，SRE-27 把它们按所属的一项和使用时机重排，并把全书读过的公开事故按触发方式分类。SRE-28 把全书用到的公式分成七组，每条写清前提和失效条件，`tools/arith.py`（及 `calc/01.py`–`32.py`）可以逐条复算书里的算例。

| # | 层 | 篇目 | 图 | 字符 |
|---|---|---|---|---|
| 01 | 地基 | [SRE 是怎么来的：运维、DevOps 到 SRE 的分工演进](./01-history.md) | 10 | 3.7 万 |
| 02 | 地基 | [可靠性从写下目标开始：SLI、SLO 与错误预算的算术](./02-slo-math.md) | 9 | 4.4 万 |
| 03 | 地基 | [可用性的乘法、冗余的加法：故障域、相关故障与爆炸半径](./03-failure-domains.md) | 10 | 4.3 万 |
| 04 | 地基 | [排障靠方法：USE/RED、性能分析与根因定位](./04-troubleshooting.md) | 10 | 4.8 万 |
| 05 | 地基 | [可观测性：指标、日志、链路、事件各回答什么问题](./05-observability.md) | 9 | 4.4 万 |
| 06 | 地基 | [告警与值班：燃烧率告警、降噪与可持续 on-call](./06-alerting-oncall.md) | 10 | 4.7 万 |
| 07 | 地基 | [事故管理：指挥体系、沟通与先止损](./07-incident-management.md) | 10 | 4.4 万 |
| 08 | 地基 | [复盘与组织学习：无责复盘、行动项完整链路、怎么读公开事故](./08-postmortem.md) | 10 | 4.5 万 |
| 09 | 地基 | [变更是头号故障源：发布、灰度、回滚与冻结](./09-change-management.md) | 9 | 4.8 万 |
| 10 | 地基 | [容量与过载：排队论、利用率与压测](./10-capacity-overload.md) | 10 | 4.2 万 |
| 11 | 韧性 | [容灾的目标：RTO/RPO、容灾等级与成本](./11-dr-objectives.md) | 10 | 4.7 万 |
| 12 | 韧性 | [多活与单元化：从主备到 cell 架构](./12-multi-active-cells.md) | 10 | 4.9 万 |
| 13 | 韧性 | [流量调度与故障切换：DNS、Anycast、全局负载均衡与切流](./13-traffic-failover.md) | 10 | 4.2 万 |
| 14 | 韧性 | [数据面高可用：数据库、缓存、KV 的副本、一致性与故障域](./14-data-plane-ha.md) | 12 | 4.1 万 |
| 15 | 韧性 | [依赖治理：超时、重试预算、熔断、降级与亚稳态故障](./15-dependency-governance.md) | 14 | 3.5 万 |
| 16 | 韧性 | [演练与混沌工程：从 game day 到持续验证](./16-chaos-drills.md) | 12 | 4.1 万 |
| 17 | 韧性 | [可靠性度量：目标、现状、差距，口径与粒度](./17-reliability-metrics.md) | 12 | 3.3 万 |
| 18 | 云原生 | [Kubernetes 时代的 SRE：控制循环、声明式与工作负载生命周期](./18-kubernetes-sre.md) | 12 | 4.3 万 |
| 19 | 云原生 | [流量治理下沉：服务网格、网关与 Gateway API](./19-traffic-mesh-gateway.md) | 12 | 4.8 万 |
| 20 | 云原生 | [一切即代码：IaC、GitOps、策略即代码与平台工程](./20-everything-as-code.md) | 12 | 3.7 万 |
| 21 | 云原生 | [云原生可观测：OpenTelemetry、eBPF 与可观测的成本](./21-cloud-native-observability.md) | 11 | 3.4 万 |
| 22 | 云原生 | [云也会坏：公有云事故、多区域与多云的取舍、FinOps](./22-cloud-also-fails.md) | 12 | 3.8 万 |
| 23 | AI 时代 | [AI 基础设施的可靠性：GPU 集群、训练作业、推理服务](./23-ai-infra-reliability.md) | 12 | 4.2 万 |
| 24 | AI 时代 | [从 AIOps 到 Agent：异常检测、根因定位、自动修复的真实水平](./24-aiops-to-agents.md) | 12 | 4.0 万 |
| 25 | AI 时代 | [Runbook 变成可执行知识：知识库、上下文工程、人签字与证据完整链路](./25-executable-runbooks.md) | 10 | 3.8 万 |
| 26 | AI 时代 | [SRE 的下一个十年：角色、技能与组织](./26-next-decade.md) | 12 | 3.4 万 |
| 29 | AI 时代 | [Agent 运维流程工程：分级权限保护机制、可逆回滚、离线评测与防共振熔断](./29-agent-closed-loop-ops.md) | 9 | 3.9 万 |
| 30 | 地基 | [大规模 SRE 组织演进：On-call 经济学、错误预算治理与跨区域事故指挥](./30-large-scale-sre-org.md) | 9 | 4.0 万 |
| 31 | 韧性 | [大促与重大活动峰值保障：就绪评审（LRR）、全链路压测与战时指挥](./31-peak-event-lrr-warroom.md) | 8 | 4.0 万 |
| 32 | AI 时代 | [多 Agent 故障仲裁、拜占庭防欺骗与人机主权交接](./32-multi-agent-arbitration-autonomy.md) | 8 | 3.6 万 |
| 27 | 索引 | [Runbook 清单总表与公开事故案例库](./27-runbook-index.md) | 11 | 3.9 万 |
| 28 | 索引 | [可靠性算术速查：七组公式、适用条件与复算脚本](./28-reliability-arithmetic.md) | 10 | 3.0 万 |

## 阅读路径

![按手上的问题直接跳到先读篇目与索引卷](assets/00-overview/fig-02.svg)

| 你手上的问题 | 先读 | 再读 |
|---|---|---|
| 刚接手一个服务，不知道它够不够稳 | SRE-02、SRE-05 | SRE-06、SRE-17 |
| 值班太累，告警太多 | SRE-06、SRE-07 | SRE-08、SRE-25 |
| 要做容灾或多活方案 | SRE-03、SRE-11 | SRE-12 至 SRE-16 |
| 上了 Kubernetes 和云，想知道 SRE 还做什么 | SRE-18、SRE-20 | SRE-21、SRE-22 |
| 想让 Agent 参与运维并上线生产级自愈完整链路 | SRE-24、SRE-25、SRE-29 | SRE-32、SRE-23、SRE-26 |
| 要上线多 Agent 协同故障仲裁，防共模误判、提示注入欺骗与推理面失联 | SRE-32、SRE-29 | SRE-03、SRE-16、SRE-25 |
| 研发扩到百人/千人，要算日不落轮值成本、跨团队错误预算与跨区 Sev0 指挥 | SRE-30、SRE-01 | SRE-06、SRE-07、SRE-26 |
| 要保障大促、重大活动或大型发布峰值，筹备 LRR、全链路压测与分级降级开关 | SRE-31、SRE-10 | SRE-07、SRE-15、SRE-16 |
| 要出一道演练题，或想知道别人的事故怎么放大 | SRE-27 第 4–9 章 | SRE-16、SRE-08 |
| 只想要清单 | SRE-27 第 1–3 章 | 各篇最后一章 |
| 评审里要核对一个数（几个 9、水位线、金丝雀时长、成员数） | SRE-28 对应章节 | 出处篇目，`tools/arith.py` 复算 |

## 与我其他系列的分工

| 主题 | 在这里 | 在别处 |
|---|---|---|
| 协议栈、Clos 机房、骨干多活、云原生 eBPF 与万卡 RDMA 网络 | SRE-12、SRE-13、SRE-19 讲单元化、切流顺序与网格治理策略 | [SRE-Network](https://zyaochen.github.io/sre-network/) |
| Linux 内核、NUMA/KVM 虚拟化、容器运行时、K8s 混部与 AI 节点系统 | SRE-04、SRE-18、SRE-23 讲单机定界方法、工作负载生命周期与集群可靠性 | [SRE-System](https://zyaochen.github.io/sre-system/) |
| B+Tree/LSM 引擎、Raft/etcd 共识、数据库多活、缓存/流存储与 AI 数据基础设施 | SRE-11、SRE-14 讲 RTO/RPO 目标与数据面副本、仲裁、一致性取舍 | [SRE-Data](https://zyaochen.github.io/sre-data/) |
| PKI/mTLS 证书防雪崩、零信任与 KMS/Vault、内核 eBPF 安全、供应链与 GPU 机密计算 | SRE-09、SRE-19、SRE-20、SRE-25 讲变更保护机制、网格 mTLS、策略即代码与 Agent 权限边界 | [SRE-Security](https://zyaochen.github.io/sre-security/) |
| 直方图与 OTel 采集背压、TSDB 高基数治理、列式日志/尾部采样、持续剖析与 FinOps | SRE-05、SRE-06、SRE-17、SRE-21 讲四类信号选型、燃烧率告警、度量口径与管道成本 | [SRE-Observability](https://zyaochen.github.io/sre-observability/) |
| 限流、弃载、重试、熔断、自动扩缩、配置推送、渐进发布、功率封顶与全局切流的运行时控制 | SRE-09、SRE-10、SRE-13 讲变更、过载与切流的方法和指挥 | [SRE-Control](https://zyaochen.github.io/sre-control/) |
| 供电链、UPS 与柴发、制冷与热余量、物理故障域、硬件故障率与维修完整链路 | SRE-03、SRE-11、SRE-22 讲冗余算术、容灾目标与云厂商自身故障 | [SRE-Facility](https://zyaochen.github.io/sre-facility/) |
| GPU 算力池化、万卡训练容错与检查点、在线推理显存与 PD 分离、模型网关与 Agent 防失控 | SRE-23 只写 AI 系统相对通用 SRE 的差异，全栈 AI 平台运维外链 | [SRE-AI Infra](https://zyaochen.github.io/sre-ai-infra/) |
| JVM/Go/Python/Node.js 内存与 GC、进程内并发、客户端 SDK、消息幂等与单进程取证 | SRE-04、SRE-10 讲排障方法与通用过载，语言运行时内部机制外链 | [SRE-Runtime](https://zyaochen.github.io/sre-runtime/) |
| IaC 状态切分与漂移、CI/CD 自依赖、GitOps 多集群、压测 FinOps 与区域级冷启动 | SRE-09、SRE-16、SRE-18、SRE-20 讲变更、演练与平台方法论，平台基础设施工程外链 | [SRE-Platform](https://zyaochen.github.io/sre-platform/) |
| 全球边缘接入、Anycast/DNS/多 CDN、多级缓存护源、边缘计算与移动端弱网/离线韧性 | SRE-03、SRE-11、SRE-16 讲可用性目标、容灾与切流方法论，全球边缘与端侧工程外链 | [SRE-Edge](https://zyaochen.github.io/sre-edge/) |
| 1978–2026 分布式共识、复制、事务与形式化验证算法的理论推演、企业源码魔改与 Python 仿真 | SRE-14、SRE-16 聚焦线上数据面高可用方法论、演练与值班 Runbook，算法理论边界与协议仿真外链姊妹卷 | [分布式算法演进录](https://zyaochen.github.io/distributed-algorithms/) |
| 22 起跨层大停机逐分钟解剖、50 道开放架构推演题与 TLA+/DES 形式化验证仿真 | 本书聚焦线上排障、定量算术与值班 Runbook，跨层全栈事故、评审推演与可执行形式化仿真外链其余四卷编外体系 | [世界级生产事故解剖录](https://zyaochen.github.io/outage-anatomy/)、[SRE 架构评审与故障推演](https://zyaochen.github.io/sre-review-drills/)、[可靠性形式化验证与故障仿真](https://zyaochen.github.io/reliability-verification/)、[生产故障现场取证与排障实录](https://zyaochen.github.io/sre-debugging-labs/) |
| LLM 在运维场景的落地、AIOps Agent 基准 | SRE-24、SRE-25 写工作流、保护机制和组织面 | [LLM 系列](https://zyaochen.github.io/llm-atlas/) LLM-06、LLM-17 |
| LLM 推理服务的稳定性 | SRE-23 只写和通用 SRE 不同的部分 | LLM 系列 LLM-07、[vLLM 系列](https://zyaochen.github.io/zero-to-vllm/) 第 18 篇 |
| GPU 集群的可靠性 | SRE-23 | [GPU 系列](https://zyaochen.github.io/zero-to-gpu/) 第 19、20 篇 |
| nginx 的日志、排障与云原生网关 | SRE-04、SRE-19 讲方法和取舍 | [nginx 系列](https://zyaochen.github.io/nginx-devops/) |

## 限制

- 事实只来自公开资料：Google SRE 的三本书、论文、官方文档和各家公开的事故报告；每个数字在正文里都带引用，可以点开原文核对。
- 没有公开出处的数字都是算例，正文写明了「示意」和算法。
- Runbook 清单给的是检查顺序和判断依据，命令和阈值要按自己的系统改过、演练过再用。
- 全书 30 份正文清单、全部 560 项检查都附有显式的验证标准（「判定」「判断标准」或「做到了」，见 SRE-27 第 1.2 节），但里面的数值阈值、窗口和命令只是通用基线，落地前仍要换成自己服务的数据。
