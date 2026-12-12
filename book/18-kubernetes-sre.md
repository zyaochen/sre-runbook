# SRE-18｜云原生｜Kubernetes 时代的 SRE：控制循环、声明式与工作负载生命周期

> **一句话**：Kubernetes 把运维动作写成了控制循环：期望状态写进 API，控制器不断比较观测到的状态，动手让两者收敛。发布、重启、摘流量、驱逐、扩缩容，执行闭环的从人换成了控制器。好处是一致、自愈、不知疲倦；代价是控制器按参数执行，参数错了它会忠实地放大错误，控制面本身也成了要记录的依赖。记录里要多记三样：每个控制器的参数和默认值，它被允许造成多大的中断，控制面离规模上限还有多远。
>
> 🎯 **这篇文档解决什么问题**：服务搬上 Kubernetes 以后常见的情形是：存活探针查了下游数据库，数据库一慢，所有 Pod 被一起重启；Pod 删除时连接被硬切断，每次发布都有一小撮 5xx；节点排空时一次走掉一半副本，因为没有 PDB；HPA 来回抖，副本数一会儿 10 一会儿 15；控制面的 etcd 逼近存储上限，没人知道；一个操作系统的自动更新绕过了所有的逐级发布，几个区域同时出事。这篇讲控制循环的来路，Deployment、探针、终止、驱逐、PDB、HPA 这些控制器的参数和默认值，控制面的规模上限，再用 Datadog 2023 年 3 月的事故看一次控制器之外的变更怎样同时击穿多个区域，最后把控制器列成表。
>
> 使用方式：第 1–2 章讲控制循环为什么可靠、从哪来；第 3–8 章逐个讲工作负载生命周期上的控制器，写 YAML 时对照着看；第 9–10 章讲控制面和一次真实事故。要评审一个工作负载的配置，直接翻第 13 章的清单。读前最好知道 SRE-09 的灰度、SRE-10 的容量和 SRE-15 的依赖护栏。文中公开数据核对于 2026 年 11 月。

## 导读 · 先给结论

- **执行者换成了控制循环**。Kubernetes 里的每个控制器都在把集群的当前状态推向期望状态[[1]](https://kubernetes.io/docs/concepts/architecture/controller/)。这个思路从 Borg 经 Omega 传到 Kubernetes：比较期望状态和观测状态，采取行动让两者收敛[[2]](https://static.googleusercontent.com/media/research.google.com/en//pubs/archive/44843.pdf)；因为所有动作都基于观测而不是状态图，控制器失败或重启后，从中断的地方接着做就行[[2]](https://static.googleusercontent.com/media/research.google.com/en//pubs/archive/44843.pdf)。
- **发布、摘流量、重启都有默认值**。滚动更新默认保证至少 75%、至多 125% 的期望 Pod 在运行[[3]](https://kubernetes.io/docs/concepts/workloads/controllers/deployment/)；就绪探针失败时，EndpointSlice 控制器把 Pod 的 IP 从所有匹配的 Service 里摘掉[[4]](https://kubernetes.io/docs/concepts/workloads/pods/pod-lifecycle/)。默认值是给一般情况的，记录里要写明哪些用了默认、哪些改了、为什么。
- **自动扩缩是一个算式**。HPA 按期望指标和当前指标的比例算副本数[[5]](https://kubernetes.io/docs/tasks/run-application/horizontal-pod-autoscale/)，比例在默认 0.1 的容差内就不动[[5]](https://kubernetes.io/docs/tasks/run-application/horizontal-pod-autoscale/)，缩容有 300 秒的稳定窗口[[5]](https://kubernetes.io/docs/tasks/run-application/horizontal-pod-autoscale/)。算式写在文档里，它在什么时候会抖、会追不上，可以事先算出来。
- **控制面有规模上限**。Kubernetes 的可扩展性阈值是 5,000 个节点[[6]](https://raw.githubusercontent.com/kubernetes/community/master/sig-scalability/configs-and-limits/thresholds.md)、150,000 个 Pod[[6]](https://raw.githubusercontent.com/kubernetes/community/master/sig-scalability/configs-and-limits/thresholds.md)。这是测试过的上限，离它多远要记在记录里。
- **控制器之外的变更照样能击穿多个区域**。2023 年 3 月 8 日，一个 systemd 安全更新自动装到了 Datadog 的一批虚拟机上[[7]](https://www.datadoghq.com/blog/2023-03-08-multiregion-infrastructure-connectivity-issue/)；基础镜像开着一个遗留的自动安全更新通道[[7]](https://www.datadoghq.com/blog/2023-03-08-multiregion-infrastructure-connectivity-issue/)，绕过了逐级发布，US1、EU1、US3、US4、US5 五个区域的所有服务同时受影响[[7]](https://www.datadoghq.com/blog/2023-03-08-multiregion-infrastructure-connectivity-issue/)。

SRE-17 把「现状」和「差距」量准了。本篇开始，执行闭环的换成了控制器：人写下期望状态，控制器不停地比较、动手。目标、现状、差距、闭环本身没有变，多了一个新问题：控制器按参数办事，参数就成了要记下、要评审的东西。

![控制循环：人写期望状态，控制器比较观测状态并动手，直到两者一致](assets/18-kubernetes-sre/fig-01.svg)

## 第 1 章 · 执行者换成了控制循环

### 1.1 控制器做什么

Kubernetes 文档对控制器的定义很短：控制器至少跟踪一种资源类型[[1]](https://kubernetes.io/docs/concepts/architecture/controller/)，每个控制器都尝试把当前集群状态推得更接近期望状态[[1]](https://kubernetes.io/docs/concepts/architecture/controller/)。

把它和前面几篇的人工动作对照起来看（推论）：

| 以前由人做的事 | 现在由谁做 | 本篇章节 |
|---|---|---|
| 按批次发布新版本，观察，再发下一批 | Deployment 控制器按 maxSurge / maxUnavailable 滚动 | 第 3 章 |
| 发现进程卡死，登录机器重启 | kubelet 按存活探针重启容器 | 第 4 章 |
| 把坏实例从负载均衡摘掉 | EndpointSlice 控制器按就绪探针摘掉 | 第 4 章 |
| 机器维护前先迁走服务 | 排空节点，受 PDB 约束 | 第 7 章 |
| 看监控手动扩容 | HPA 按算式扩缩 | 第 8 章 |

SRE-01 讲过，SRE 的出发点是把重复的运维工作交给软件。控制循环是这个思路走得最远的一步：动作不再由某个脚本在某个时刻触发，而是由一个永远在跑的循环持续执行。

### 1.2 为什么控制循环可靠

Google 2016 年在 ACM Queue 上发表的《Borg, Omega, and Kubernetes》把这个思路追溯到 Borg。调谐（reconciliation）控制循环的想法在 Borg、Omega 和 Kubernetes 中一脉相承，用来提高系统的韧性：比较期望状态（例如应该有多少个 Pod 匹配某个标签选择器）和观测状态（实际能找到多少个），然后采取行动让两者收敛[[2]](https://static.googleusercontent.com/media/research.google.com/en//pubs/archive/44843.pdf)。

可靠性来自两点。第一，所有动作基于观测而不是状态图，所以调谐循环对故障和扰动是鲁棒的：控制器失败或重启时，它从中断的地方接着做就行[[2]](https://static.googleusercontent.com/media/research.google.com/en//pubs/archive/44843.pdf)。一个按步骤执行的脚本，在第 3 步崩溃后要么从头再来，要么需要人去判断执行到了哪里；控制循环不需要，下一轮观测会告诉它还差什么（推论）。第二，Kubernetes 的状态只通过一个领域专用的 REST API 访问，这个 API 负责版本、校验、语义和策略，Omega 则让可信的控制面组件直接访问存储[[2]](https://static.googleusercontent.com/media/research.google.com/en//pubs/archive/44843.pdf)。所有控制器经过同一个 API，策略和校验只需写一处。

### 1.3 声明式：写期望状态，不写步骤

控制循环的输入是期望状态，所以配置的写法也跟着变成声明式。Borg 当年就给用户提供了声明式的作业规范语言[[8]](https://static.googleusercontent.com/media/research.google.com/en//pubs/archive/43438.pdf)。在 Kubernetes 里，kubectl apply 更新对象时向 API server 发送一个 patch 请求[[9]](https://kubernetes.io/docs/tasks/manage-kubernetes-objects/declarative-config/)；文档明确警告，不支持把 kubectl apply 和命令式的 create、replace 混用[[9]](https://kubernetes.io/docs/tasks/manage-kubernetes-objects/declarative-config/)。基于 ApplySet 的清理会给集合里的每个对象加上 applyset.kubernetes.io/part-of 标签[[9]](https://kubernetes.io/docs/tasks/manage-kubernetes-objects/declarative-config/)，用来判断哪些对象已经不在期望状态里、应当删除。

声明式对 SRE-09 的变更管理有一个直接影响：变更的单位从「执行了哪些命令」变成了「期望状态改了哪几行」，可以评审、可以回滚到上一份（推论）。SRE-20 会讲怎样把这份期望状态放进版本库，用 GitOps 的方式推送。

### 1.4 Operator：把一个领域的运维知识写成控制器

内置控制器管的是通用的工作负载。数据库、消息队列这类有状态系统，运维动作更专门。Operator 模式就是为此而来的：它的目标是捕捉一个管理服务的人类运维者的核心意图[[10]](https://kubernetes.io/docs/concepts/extend-kubernetes/operator/)；照看特定应用的人，深知系统应当怎样运行、怎样部署、出了问题怎样应对[[10]](https://kubernetes.io/docs/concepts/extend-kubernetes/operator/)。部署 Operator 最常见的办法，是往集群里加一个自定义资源定义和对应的控制器[[10]](https://kubernetes.io/docs/concepts/extend-kubernetes/operator/)。

Operator 是 runbook 的一种形态：原来写在文档里、由人执行的步骤，写成了循环里的代码（推论）。SRE-25 会再回到这个话题：AI 时代，runbook 还可以变成 Agent 可执行的知识。不论哪种形态，要记下的是同一件事：这段自动化会做哪些动作、被允许做到什么程度。

![从人到控制器：同一件运维动作，触发方式和失败方式都变了](assets/18-kubernetes-sre/fig-02.svg)

控制循环本身是可靠的；可靠的循环按错误的参数运行，也会可靠地把错误执行到底。参数从哪来，要先看控制循环的来路。

## 第 2 章 · 控制循环的来路：Borg、Omega 和 Kubernetes

### 2.1 Borg 的规模和做法

Kubernetes 的不少默认值和设计，来自 Google 在 Borg 上的经验。EuroSys 2015 的论文介绍，Borg 是一个集群管理器，运行着来自数千个应用的数十万个作业，分布在多个集群上，每个集群最多有数万台机器[[8]](https://static.googleusercontent.com/media/research.google.com/en//pubs/archive/43438.pdf)。

论文概括了 Borg 的几种做法。它通过准入控制、高效的任务装箱、超售和机器共享，加上进程级的性能隔离，达到高利用率[[8]](https://static.googleusercontent.com/media/research.google.com/en//pubs/archive/43438.pdf)；它通过运行时的特性，把高可用应用的故障恢复时间降到最低[[8]](https://static.googleusercontent.com/media/research.google.com/en//pubs/archive/43438.pdf)。具体到可靠性，Borg 把任务分散到不同故障域来减少相关故障[[8]](https://static.googleusercontent.com/media/research.google.com/en//pubs/archive/43438.pdf)，自动把被驱逐的任务重新调度到新机器上[[8]](https://static.googleusercontent.com/media/research.google.com/en//pubs/archive/43438.pdf)，并限制允许的任务中断频率[[8]](https://static.googleusercontent.com/media/research.google.com/en//pubs/archive/43438.pdf)。

这三条在 Kubernetes 里都能找到对应（推论）：分散到故障域，对应拓扑分布约束和反亲和；被驱逐后重新调度，对应 ReplicaSet 维持副本数；限制中断频率，对应第 7 章的 PodDisruptionBudget。

Borg 的控制面 Borgmaster 本身实际做到了 99.99% 的可用性，办法是：用副本应对机器故障，用准入控制避免过载，用简单的底层工具部署实例，减少外部依赖[[8]](https://static.googleusercontent.com/media/research.google.com/en//pubs/archive/43438.pdf)。这是论文的自报数字，但这三条做法本身，第 9 章讲 Kubernetes 控制面时都会再遇到。

### 2.2 优先级和配额

Borg 里每个作业都有一个优先级，是一个小的正整数[[8]](https://static.googleusercontent.com/media/research.google.com/en//pubs/archive/43438.pdf)。Borg 为不同用途定义了互不重叠的优先级段，从高到低依次是监控、生产、批处理和尽力而为（也叫测试或免费）[[8]](https://static.googleusercontent.com/media/research.google.com/en//pubs/archive/43438.pdf)。高优先级的任务可以牺牲低优先级的任务来获取资源，即使这意味着抢占（杀掉）后者[[8]](https://static.googleusercontent.com/media/research.google.com/en//pubs/archive/43438.pdf)；为了避免抢占连锁反应，Borg 不允许生产优先级段内的任务相互抢占[[8]](https://static.googleusercontent.com/media/research.google.com/en//pubs/archive/43438.pdf)。配额表示为某个优先级上、一段时间内（通常是几个月）的资源向量，包括 CPU、内存、磁盘等[[8]](https://static.googleusercontent.com/media/research.google.com/en//pubs/archive/43438.pdf)。

论文还写了一个和超售有关的细节：调度器对生产任务用 limit 计算可行性，所以生产任务从不依赖回收来的资源，也不暴露在资源超售之下；对非生产任务，则用现有任务的预留量计算，让新任务可以调度到回收来的资源上[[8]](https://static.googleusercontent.com/media/research.google.com/en//pubs/archive/43438.pdf)。第 6 章讲 requests 和 limits 时，这个区分会对应到 Kubernetes 的做法上。

### 2.3 Kubernetes 从 Borg 学到的

《Borg, Omega, and Kubernetes》还列了几条教训。Borg 上所有容器共享宿主机的 IP，所以 Borg 只能在调度时给容器分配唯一的端口号[[2]](https://static.googleusercontent.com/media/research.google.com/en//pubs/archive/44843.pdf)，文章的结论是不要让容器系统去管理端口号[[2]](https://static.googleusercontent.com/media/research.google.com/en//pubs/archive/44843.pdf)。Kubernetes 因此给每个 Pod 分配一个 IP，让网络身份和应用身份对齐[[2]](https://static.googleusercontent.com/media/research.google.com/en//pubs/archive/44843.pdf)。标签可以重叠，一个对象可以属于多个集合，所以标签比显式的对象列表更灵活[[2]](https://static.googleusercontent.com/media/research.google.com/en//pubs/archive/44843.pdf)。Omega 把集群状态存在一个基于 Paxos 的、面向事务的中心存储里，控制面的各部分直接访问它，用乐观并发控制处理偶发的冲突[[2]](https://static.googleusercontent.com/media/research.google.com/en//pubs/archive/44843.pdf)；Kubernetes 则把状态的访问收进第 1 章讲的 REST API。

由此看，Kubernetes 的控制器、标签、每 Pod 一个 IP、统一的 API，都是在大规模集群上反复出错之后定下来的。默认值也是来自一般情况，接下来逐个看工作负载生命周期上的控制器和它们的默认值。

## 第 3 章 · 发布交给 Deployment：滚动更新的默认值

### 3.1 Deployment 怎样滚动

Deployment 通过创建新的 ReplicaSet 来更新 Pod[[3]](https://kubernetes.io/docs/concepts/workloads/controllers/deployment/)；ReplicaSet 的目的是维持一组稳定运行的副本 Pod[[11]](https://kubernetes.io/docs/concepts/workloads/controllers/replicaset/)。滚动更新的过程，用 maxUnavailable 和 maxSurge 控制[[3]](https://kubernetes.io/docs/concepts/workloads/controllers/deployment/)。

两个参数的默认值都是 25%[[12]](https://raw.githubusercontent.com/kubernetes/kubernetes/master/pkg/apis/apps/v1/defaults.go)。文档的说法是：默认情况下，滚动更新保证至少 75% 的期望 Pod 在运行（最多 25% 不可用）[[3]](https://kubernetes.io/docs/concepts/workloads/controllers/deployment/)，至多 125% 的期望 Pod 在运行（最多超出 25%）[[3]](https://kubernetes.io/docs/concepts/workloads/controllers/deployment/)。

一个算例（示意）：8 个副本，默认参数下最多 2 个不可用，所以任何时刻至少有 6 个可用；最多多出 2 个，所以任何时刻最多 10 个。这两个数要和 SRE-10 的容量水位线对照：如果 8 个副本的水位线已经在 80%，滚动时只剩 6 个可用，剩下的每个副本要多扛三分之一的流量，水位变成 80% × 8 ÷ 6 ≈ 106.7%，已经超过容量（本文推算）。滚动前要么先扩容，要么把 maxUnavailable 设成 0、只靠 maxSurge 换（建议）。

![滚动更新的默认值：8 个副本时，任何时刻 6 到 10 个 Pod 在运行](assets/18-kubernetes-sre/fig-03.svg)

### 3.2 停滞只报告，不回滚

Deployment 还有一个进度期限。默认的 progressDeadlineSeconds 是 600 秒[[12]](https://raw.githubusercontent.com/kubernetes/kubernetes/master/pkg/apis/apps/v1/defaults.go)，含义是 Deployment 控制器等待这么多秒后，在 Deployment 的状态里标记发布已经停滞[[3]](https://kubernetes.io/docs/concepts/workloads/controllers/deployment/)。发布可能因为配额不足、就绪探针失败、拉镜像失败、权限不足、Limit range 或者应用运行时配置错误而卡住[[3]](https://kubernetes.io/docs/concepts/workloads/controllers/deployment/)。

要注意的是停滞以后发生什么。文档写的是：更上层的编排器可以利用这个状态采取行动，例如把 Deployment 回滚到上一个版本[[3]](https://kubernetes.io/docs/concepts/workloads/controllers/deployment/)。也就是说，Deployment 本身只报告，不回滚；默认的修订历史保留 10 个[[12]](https://raw.githubusercontent.com/kubernetes/kubernetes/master/pkg/apis/apps/v1/defaults.go)，回滚要有人或别的工具去做（推论）。

这正好是 SRE-09 讲的灰度和自动回滚之间的空当。Deployment 能保证「一次最多坏掉多少」，不能保证「坏了就退回」。自动回滚需要一个读 SLI 的控制器（例如渐进式交付工具），或者需要值班的人；要写明是哪一个（建议）。

### 3.3 滚动的速度和爆炸半径

maxSurge 和 maxUnavailable 同时决定了速度和爆炸半径（推论）。设得大，发布快，一次换掉的副本多，新版本有问题时同时受影响的 Pod 也多；设得小，发布慢，但每一步的影响小。和 SRE-09 讲的分批发布是同一个取舍，只是批次大小写成了百分比。

对 SRE 来说，比参数本身更重要的是：新 Pod 什么时候算「可用」。Deployment 按就绪状态计数，一个 Pod 就绪了才算替换成功；就绪由探针决定。所以滚动更新的安全性，最终落在探针的配置上。

## 第 4 章 · 探针决定谁接流量、谁被重启

### 4.1 三种探针，三种动作

Kubernetes 有三种探针，各自触发不同的动作：

| 探针 | 回答的问题 | 失败时的动作 |
|---|---|---|
| 就绪探针（readiness） | 容器准备好接流量了吗[[4]](https://kubernetes.io/docs/concepts/workloads/pods/pod-lifecycle/) | EndpointSlice 控制器把 Pod 的 IP 从所有匹配的 Service 的 EndpointSlice 里移除[[4]](https://kubernetes.io/docs/concepts/workloads/pods/pod-lifecycle/) |
| 存活探针（liveness） | 什么时候该重启容器[[4]](https://kubernetes.io/docs/concepts/workloads/pods/pod-lifecycle/) | kubelet 杀掉容器并重启[[13]](https://kubernetes.io/docs/tasks/configure-pod-container/configure-liveness-readiness-startup-probes/) |
| 启动探针（startup） | 容器里的应用启动了吗[[4]](https://kubernetes.io/docs/concepts/workloads/pods/pod-lifecycle/) | 启动探针成功之前，不执行另外两种探针[[4]](https://kubernetes.io/docs/concepts/workloads/pods/pod-lifecycle/) |

存活探针存在的理由是：长时间运行的应用有时会进入坏状态，除了重启没有办法恢复[[13]](https://kubernetes.io/docs/tasks/configure-pod-container/configure-liveness-readiness-startup-probes/)。就绪探针和存活探针互不依赖对方成功[[13]](https://kubernetes.io/docs/tasks/configure-pod-container/configure-liveness-readiness-startup-probes/)，两者并行执行。

三种动作的代价不同（推论）：摘流量是可逆的，Pod 恢复就绪就会被加回去；重启是有损的，进程内的状态、正在处理的请求都会丢。一个检查触发哪种动作，取决于「这个问题重启能不能解决」。

### 4.2 默认值算出来的时间

探针的默认参数写在 API 的默认值代码里：超时 1 秒[[14]](https://raw.githubusercontent.com/kubernetes/kubernetes/master/pkg/apis/core/v1/defaults.go)，检查间隔 10 秒[[14]](https://raw.githubusercontent.com/kubernetes/kubernetes/master/pkg/apis/core/v1/defaults.go)，成功阈值 1 次[[14]](https://raw.githubusercontent.com/kubernetes/kubernetes/master/pkg/apis/core/v1/defaults.go)，失败阈值 3 次[[14]](https://raw.githubusercontent.com/kubernetes/kubernetes/master/pkg/apis/core/v1/defaults.go)。

由此算（本文推算）：一个容器卡死后，存活探针要连续失败 3 次才会触发重启，按 10 秒一次，大约 30 秒。这 30 秒里，如果就绪探针也在失败，Pod 已经被摘掉流量；如果就绪探针还在成功（例如它只检查一个不经过卡死路径的端点），这 30 秒的请求都会落到一个卡死的容器上。

启动慢的应用要用启动探针。文档的做法是用同样的检查配一个启动探针，让 failureThreshold × periodSeconds 足以覆盖最坏的启动时间[[13]](https://kubernetes.io/docs/tasks/configure-pod-container/configure-liveness-readiness-startup-probes/)；它的例子里 failureThreshold 是 30、periodSeconds 是 10[[13]](https://kubernetes.io/docs/tasks/configure-pod-container/configure-liveness-readiness-startup-probes/)，也就是给应用最多 30 × 10 = 300 秒启动。不用启动探针、只把存活探针的初始延迟设大，应用每次重启都要等满这个延迟才开始被检查（推论）。

![探针的默认值：连续 3 次失败、每次间隔 10 秒，约 30 秒后才重启](assets/18-kubernetes-sre/fig-04.svg)

### 4.3 重启的退避

容器反复崩溃时，Kubernetes 对后续重启施加指数退避[[4]](https://kubernetes.io/docs/concepts/workloads/pods/pod-lifecycle/)。kubelet 的退避延迟是 10 秒、20 秒、40 秒，依次翻倍，上限 300 秒（5 分钟）[[4]](https://kubernetes.io/docs/concepts/workloads/pods/pod-lifecycle/)；容器无问题运行 10 分钟后，kubelet 重置它的退避计时[[4]](https://kubernetes.io/docs/concepts/workloads/pods/pod-lifecycle/)。处于退避中的容器，状态显示为 CrashLoopBackOff[[4]](https://kubernetes.io/docs/concepts/workloads/pods/pod-lifecycle/)。300 秒这个上限可以改小：KubeletCrashLoopBackOffMax 自 v1.35 起是 Beta 并默认开启，允许在 kubelet 配置里调整最大重启延迟[[4]](https://kubernetes.io/docs/concepts/workloads/pods/pod-lifecycle/)。

在 kubelet 实现中，容器首次退出会立即重启（不等待），随后再连续退出时才进入指数退避；按这个规则算前几次重启的等待（本文推算）：

| 第几次重启 | 等待 | 累计等待 |
|---|---|---|
| 1 | 0 秒（立即重启） | 0 秒 |
| 2 | 10 秒 | 10 秒 |
| 3 | 20 秒 | 30 秒 |
| 4 | 40 秒 | 70 秒 |
| 5 | 80 秒 | 150 秒 |
| 6 | 160 秒 | 310 秒 |
| 7 及以后 | 300 秒 | 每次加 300 秒 |

退避保护的是节点和依赖：一个起不来的容器，不会每秒重启一次去打下游（推论）。代价是恢复慢：如果崩溃是下游的短暂故障引起的，下游恢复以后，容器可能还要等最多 5 分钟才会再试一次。这段时间在 SLI 上是实打实的不可用。

### 4.4 存活探针查下游：一个常见的放大

一个存活探针如果检查了下游依赖（数据库能不能连上、缓存能不能读），下游一慢，所有副本的存活探针会同时失败，kubelet 会同时重启所有副本（推论）。重启以后，所有副本又同时去连下游，正是 SRE-15 讲的重试风暴和亚稳态故障的起点；重启再叠上 4.3 节的退避，下游恢复后服务还要再等几分钟。

所以存活探针只检查进程自身能不能继续工作，下游的状态交给就绪探针或者应用自己的降级逻辑（建议）。即使是就绪探针，所有副本共用的下游坏了，所有副本一起被摘流量，结果是服务完全不可用；这时更好的做法往往是继续接流量、返回降级结果（建议，见 SRE-15 的降级）。

探针把「能不能接流量」和「要不要重启」交给了两个不同的动作；检查选错了，控制器会在下游最脆弱的时刻让所有副本一起重启。Pod 的另一端，退出，也有一套时间顺序。

## 第 5 章 · 退出要优雅：宽限期和摘流量的先后

### 5.1 退出的顺序

Pod 代表节点上运行的进程，所以不再需要时，要让进程优雅地终止，而不是被 KILL 信号直接停掉、没有机会清理[[4]](https://kubernetes.io/docs/concepts/workloads/pods/pod-lifecycle/)。删除 Pod 时，容器运行时向每个容器的主进程发送 TERM 信号，并带一个宽限期超时[[4]](https://kubernetes.io/docs/concepts/workloads/pods/pod-lifecycle/)；宽限期默认是 30 秒[[4]](https://kubernetes.io/docs/concepts/workloads/pods/pod-lifecycle/)。宽限期到了还没退出的进程，收到 KILL 信号。如果容器配置了 preStop 钩子，它在容器进入 Terminated 状态之前运行[[4]](https://kubernetes.io/docs/concepts/workloads/pods/pod-lifecycle/)。

被抢占的 Pod 也一样：受害者会得到它配置的优雅终止期[[15]](https://kubernetes.io/docs/concepts/scheduling-eviction/pod-priority-preemption/)。例外是节点压力下的硬驱逐：硬驱逐阈值没有宽限期，阈值一到，kubelet 立即杀掉 Pod，不做优雅终止，以回收紧缺的资源[[16]](https://kubernetes.io/docs/concepts/scheduling-eviction/node-pressure-eviction/)。

### 5.2 摘流量和停进程是两件并行的事

问题出在两个动作的先后（推论）。删除 Pod 时，一边是 kubelet 向容器发 TERM；另一边是 EndpointSlice 控制器把 Pod 从 Service 的端点里移除，再由各个节点上的代理、网格里的代理、外部负载均衡器各自更新。两边是并行的，后者要经过多跳传播。

如果应用收到 TERM 就立即停止接受新连接，而某个代理还没收到端点更新，它会继续把新请求发过来，这些请求就会失败。每次发布都在每个被替换的 Pod 上重复一次，所以表现为「每次发布都有一小撮 5xx」。

常见的做法（建议）：

1. 应用收到 TERM 后，先继续处理请求一段时间，再停止接受新连接，最后处理完在途请求退出。
2. 或者用 preStop 钩子先等几秒，给端点更新留出传播时间，再让 TERM 送达。
3. 等待时间、在途请求的处理时间加起来，要小于宽限期；默认 30 秒不够就调大，并写明。

![Pod 退出时，摘流量和停进程是并行的两条线](assets/18-kubernetes-sre/fig-05.svg)

### 5.3 宽限期在哪些路径上被跳过

终止要优雅，前提是走到了正常的删除路径。以下几种情况不会有宽限期，或者宽限期不起作用（推论，硬驱逐一条有文档依据[[16]](https://kubernetes.io/docs/concepts/scheduling-eviction/node-pressure-eviction/)）：

- 节点压力下的硬驱逐；
- 节点本身宕机或断网，Pod 没有机会收到信号；
- 进程内存超过 limit 被内核杀掉。

这些是第 7 章所说的非自愿中断，靠的不是优雅终止，而是副本数和故障域分布。

宽限期和退出顺序管的是「主动下线时不丢请求」。节点资源紧张时，谁先被下线，由资源和优先级决定。

## 第 6 章 · 资源、优先级和驱逐

### 6.1 requests 和 limits

kubelet 启动容器时，把容器的 CPU 和内存 requests、limits 传给容器运行时[[17]](https://kubernetes.io/docs/concepts/configuration/manage-resources-containers/)。节点上资源充足时，容器可以用到超过 request 的资源，这是允许的[[17]](https://kubernetes.io/docs/concepts/configuration/manage-resources-containers/)；limit 则是上限。

这和 Borg 的做法对得上（第 2.2 节）：Borg 对生产任务按 limit 计算可调度性，不让它们依赖回收来的资源[[8]](https://static.googleusercontent.com/media/research.google.com/en//pubs/archive/43438.pdf)。在 Kubernetes 里，request 决定调度和驱逐的顺序，limit 决定上限；request 设得低于实际用量，Pod 平时能跑，节点一紧张就先被驱逐（推论，见下文的驱逐顺序）。

### 6.2 节点压力驱逐

节点上的内存、磁盘或进程 ID 紧张时，kubelet 会驱逐 Pod。kubelet 把驱逐信号映射到节点状况[[16]](https://kubernetes.io/docs/concepts/scheduling-eviction/node-pressure-eviction/)：内存对应 MemoryPressure，磁盘对应 DiskPressure，进程 ID 对应 PIDPressure。默认的硬驱逐阈值是：Linux 节点 memory.available 小于 100Mi，Windows 节点小于 500Mi；nodefs.available 小于 10%；imagefs.available 小于 15%；Linux 节点上 nodefs.inodesFree 和 imagefs.inodesFree 小于 5%[[16]](https://kubernetes.io/docs/concepts/scheduling-eviction/node-pressure-eviction/)。

驱逐有软硬两种。软驱逐阈值和一个管理员指定的宽限期配对[[16]](https://kubernetes.io/docs/concepts/scheduling-eviction/node-pressure-eviction/)，阈值超过宽限期才驱逐；硬驱逐没有宽限期，阈值一到立即杀掉 Pod，不做优雅终止[[16]](https://kubernetes.io/docs/concepts/scheduling-eviction/node-pressure-eviction/)。

驱逐的顺序由三个因素决定：Pod 的资源用量是否超过 request、Pod 的优先级、用量超出 request 的差额（以内存为例按 usage − request 比较，而非比例）；排在最前面的，是用量超过 request 的 BestEffort 或 Burstable Pod[[16]](https://kubernetes.io/docs/concepts/scheduling-eviction/node-pressure-eviction/)。

| 情形 | 被驱逐的先后（推论） |
|---|---|
| 没设 request（BestEffort）或用量超过 request（Burstable） | 同属最前一批，再按优先级和超出 request 的差额排 |
| 用量在 request 以内（Guaranteed 或未超额的 Burstable） | 靠后，再按优先级排 |

所以 request 是一种承诺：写多少，节点紧张时就按这个数保护你（推论）。每个工作负载的 request 应当接近它的实际用量，而不是随手填一个小数。

![节点压力驱逐：先看用量是否超过 request，再看优先级](assets/18-kubernetes-sre/fig-06.svg)

### 6.3 优先级和抢占

Pod 优先级表示一个 Pod 相对于其他 Pod 的重要程度[[15]](https://kubernetes.io/docs/concepts/scheduling-eviction/pod-priority-preemption/)。PriorityClass 的 preemptionPolicy 默认是 PreemptLowerPriority，也就是允许这个优先级的 Pod 抢占低优先级的 Pod[[15]](https://kubernetes.io/docs/concepts/scheduling-eviction/pod-priority-preemption/)；被抢占的 Pod 得到它配置的优雅终止期[[15]](https://kubernetes.io/docs/concepts/scheduling-eviction/pod-priority-preemption/)。

这是 Borg 优先级段的翻版：高优先级的任务可以通过抢占低优先级任务获取资源[[8]](https://static.googleusercontent.com/media/research.google.com/en//pubs/archive/43438.pdf)。Borg 还禁止生产段内的任务相互抢占[[8]](https://static.googleusercontent.com/media/research.google.com/en//pubs/archive/43438.pdf)，以免连锁抢占。在 Kubernetes 里没有这条默认规则，优先级怎么分段要自己定，记录里要写明哪些工作负载在哪一段（建议）。

资源和优先级决定节点紧张时谁先走。节点维护、缩容这类主动的下线，由另一个机制约束。

## 第 7 章 · 自愿中断要有预算

### 7.1 两种中断

Pod 不会自己消失，除非有人或某个控制器销毁了它，或者发生了不可避免的硬件或系统错误[[18]](https://kubernetes.io/docs/concepts/workloads/pods/disruptions/)。Kubernetes 把后一类叫非自愿中断[[18]](https://kubernetes.io/docs/concepts/workloads/pods/disruptions/)：机器坏了、内核崩溃、节点断网、节点压力下被驱逐。前一类是自愿中断，典型的是集群管理员的操作：为了维修或升级排空节点，为了缩容排空节点[[18]](https://kubernetes.io/docs/concepts/workloads/pods/disruptions/)。

对 SRE 来说，两类中断的区别是能不能排队（推论）。非自愿中断来了就来了，只能靠副本数和故障域分布扛住；自愿中断是可以安排的，可以一次只做一点，可以等前一批恢复了再做下一批。PodDisruptionBudget（PDB）就是让自愿中断排队的机制。

### 7.2 PDB 是什么、不是什么

应用的负责人可以给每个应用创建一个 PDB[[18]](https://kubernetes.io/docs/concepts/workloads/pods/disruptions/)。PDB 限制一个多副本应用因自愿中断同时停掉的 Pod 数[[18]](https://kubernetes.io/docs/concepts/workloads/pods/disruptions/)。它起作用的前提是，中断经过 Eviction API：文档要求集群管理者和托管方使用调用 Eviction API 的工具，而不是直接删除 Pod 或 Deployment[[18]](https://kubernetes.io/docs/concepts/workloads/pods/disruptions/)。kubectl drain 就是这样一个工具，它会尝试驱逐要下线节点上的所有 Pod[[18]](https://kubernetes.io/docs/concepts/workloads/pods/disruptions/)；经 Eviction API 驱逐的 Pod 会被优雅终止，遵守 terminationGracePeriodSeconds[[18]](https://kubernetes.io/docs/concepts/workloads/pods/disruptions/)。

PDB 管不到三件事：

1. **非自愿中断**。PDB 无法阻止非自愿中断，但非自愿中断会计入预算[[18]](https://kubernetes.io/docs/concepts/workloads/pods/disruptions/)。
2. **直接删除**。绕过 Eviction API 的删除，不受 PDB 约束（由上一条要求推论）。
3. **同时中断多少个节点**。PDB 限制的是一个应用同时被驱逐的 Pod 数，不是同时被中断的节点数[[19]](https://karpenter.sh/docs/concepts/disruption/)。

第 1 条的含义可以用一个算例说明（示意）：10 个副本，PDB 要求至少 8 个可用，允许的自愿中断是 2 个。如果已经有 1 个 Pod 因为节点故障不可用，这 1 个计入预算，drain 此时只能再驱逐 1 个；如果已经坏了 2 个，drain 就要等。PDB 的预算和错误预算是同一个思路：总量是固定的，非自愿的消耗先扣，剩下的才留给计划内的动作。

![PDB 的预算：非自愿中断先扣，剩下的才留给 drain](assets/18-kubernetes-sre/fig-07.svg)

### 7.3 PDB 设错的两种方向

PDB 设得太松，等于没有：一次 drain 把一个应用的大部分副本一起驱逐。PDB 设得太紧，维护就做不下去。Karpenter 的文档警告，配置不当的 PDB 可能无限期地阻塞节点排空[[19]](https://karpenter.sh/docs/concepts/disruption/)；在启用先终止再替换（terminate-first，无法预启新节点）的场景下，被驱逐的 Pod 常常要等节点消失以后才有地方运行，PDB 的允许驱逐数可能在排空中途就耗尽[[19]](https://karpenter.sh/docs/concepts/disruption/)。

最常见的太紧是这样的（推论）：单副本的服务配了「至少 1 个可用」，或者多副本的服务配了「最多 0 个不可用」。允许的中断永远是 0，任何经过 Eviction API 的维护都会卡住，节点升级只能等人来处理。还有一种是应用本身一直不健康：文档建议把 PDB 的不健康 Pod 驱逐策略设成 AlwaysAllow，以便在节点排空时能驱逐行为异常的应用[[18]](https://kubernetes.io/docs/concepts/workloads/pods/disruptions/)。

### 7.4 节点也有中断预算

PDB 管应用，节点的中断要另外限速。Karpenter 一次只执行一种自动中断：先是节点修复（启用时），然后是漂移，最后是合并[[19]](https://karpenter.sh/docs/concepts/disruption/)。合并是为了降成本，Karpenter 识别空节点或者可以把负载挪走的节点[[19]](https://karpenter.sh/docs/concepts/disruption/)，删除它们或者换成更便宜的节点[[19]](https://karpenter.sh/docs/concepts/disruption/)；默认的合并策略是 WhenEmptyOrUnderutilized，consolidateAfter 默认为 0 秒[[19]](https://karpenter.sh/docs/concepts/disruption/)。有多个候选节点时，Karpenter 选对工作负载中断最小的那个[[19]](https://karpenter.sh/docs/concepts/disruption/)。

节点层的限速是 NodePool 的中断预算。没有定义时，Karpenter 默认只有一个预算：节点数的 10%[[19]](https://karpenter.sh/docs/concepts/disruption/)。200 个节点的 NodePool，同时最多中断 20 个节点（本文推算）。

这里有一个要注意的叠加（推论）：PDB 让每个应用一次只少几个 Pod，节点预算让集群一次只动 10% 的节点，两者各管一层。一个应用如果把副本集中在少数几个节点上，10% 的节点里可能恰好包含它的大部分副本；PDB 会让 drain 排队，但被驱逐的 Pod 能不能在别处起来，取决于剩下的容量。合并的目标是把节点用满，这和 SRE-10 讲的容量余量方向相反，consolidateAfter 和预算要按容量余量来定（建议）。

Cluster Autoscaler 是另一种做法。它在 1.0 GA 时声明支持 1,000 个节点、每节点 30 个 Pod 的规模测试[[20]](https://raw.githubusercontent.com/kubernetes/autoscaler/master/cluster-autoscaler/README.md)，支持最长 10 分钟的优雅终止[[20]](https://raw.githubusercontent.com/kubernetes/autoscaler/master/cluster-autoscaler/README.md)。

不管用哪种节点自动化，PDB 和节点预算都把自愿中断变成了有上限的动作。剩下的是另一类自动动作：副本数本身的增减。

## 第 8 章 · 自动扩缩：一个算式和两个防抖设置

### 8.1 算式

HPA 控制器在每个循环里，根据当前副本数和指标重新算一次要改变的 Pod 数[[5]](https://kubernetes.io/docs/tasks/run-application/horizontal-pod-autoscale/)；循环的默认间隔是 15 秒[[5]](https://kubernetes.io/docs/tasks/run-application/horizontal-pod-autoscale/)。核心算式按当前指标和期望指标的比例计算[[5]](https://kubernetes.io/docs/tasks/run-application/horizontal-pod-autoscale/)：

$$
\text{desiredReplicas} = \left\lceil \text{currentReplicas} \times \frac{\text{currentMetricValue}}{\text{desiredMetricValue}} \right\rceil
$$

比例足够接近 1.0 时，控制面跳过扩缩；这个容差可配置，默认 0.1[[5]](https://kubernetes.io/docs/tasks/run-application/horizontal-pod-autoscale/)。

用 10 个副本、目标 CPU 利用率 60% 算几种情况（本文推算）：

| 当前指标 | 比例 | 是否在容差内 | 期望副本数 |
|---|---|---|---|
| 90% | 1.5 | 否 | 15 |
| 70% | 1.167 | 否 | 12 |
| 63% | 1.05 | 是 | 10（不动） |
| 30% | 0.5 | 否 | 5（受稳定窗口约束，见下） |

### 8.2 两个防抖设置

指标会抖，副本数不能跟着抖。文档给了两个设置：一个稳定窗口用来平滑副本数，一个容差用来忽略小的指标波动[[5]](https://kubernetes.io/docs/tasks/run-application/horizontal-pod-autoscale/)。稳定窗口用于在扩缩所用的指标持续波动时，限制副本数的来回变化[[5]](https://kubernetes.io/docs/tasks/run-application/horizontal-pod-autoscale/)。

缩容的稳定窗口默认是 300 秒[[5]](https://kubernetes.io/docs/tasks/run-application/horizontal-pod-autoscale/)。指标表明要缩容时，算法回看窗口内此前算出的期望副本数，取其中的最大值[[5]](https://kubernetes.io/docs/tasks/run-application/horizontal-pod-autoscale/)。所以上表最后一行：指标掉到 30%，副本数不会马上变成 5；要等过去 300 秒里每一轮算出的期望值都不超过 5，才会缩到 5（由取最大值的规则推论）。

扩容默认没有稳定窗口，速度由两条策略限定：每 15 秒最多增加 4 个 Pod，或者当前副本数的 100%，取较大者[[5]](https://kubernetes.io/docs/tasks/run-application/horizontal-pod-autoscale/)。从 2 个副本开始，连续三轮都要扩时：2 → 6 → 12 → 24（本文推算：第一轮 2 + 4 = 6 大于 2 × 2 = 4，之后翻倍更大），也就是第 15、30、45 秒各扩一次，45 秒内从 2 个到 24 个，不计新 Pod 的启动时间。

![HPA 的默认节奏：扩容每 15 秒加 4 个或翻倍，缩容要等 300 秒](assets/18-kubernetes-sre/fig-08.svg)

### 8.3 HPA 追不上什么

这个节奏对 SRE-10 的容量问题有三个直接影响（推论）：

1. **扩容有下限延迟**。从指标变化到新副本接流量，要经过指标采集、一轮 15 秒的循环、调度、拉镜像、启动、就绪探针通过。突发流量在这段时间里由现有副本扛，所以 HPA 的目标利用率要给这段时间留余量，不能设在饱和点附近。
2. **新副本也要容量**。HPA 只改 Deployment 的副本数，节点不够时，新 Pod 处于 Pending，要等节点自动化加机器。两层自动化的延迟是叠加的。
3. **指标选错，扩缩就错**。CPU 利用率对 CPU 密集的服务是好信号；对等待下游的服务，下游一慢，CPU 反而下降，HPA 会缩容。这时应当用请求排队或在途请求数这类更接近饱和的指标。

缩容的 300 秒窗口是故意的：它让一次流量下降不会立刻引起缩容，避免流量回来时再扩。代价是缩容慢，会多出几分钟的空闲容量，这是用成本换稳定，要写明。

HPA、PDB、Deployment、kubelet，这些控制器都通过同一个 API server 读写状态。它们的可靠性，最终依赖控制面。

## 第 9 章 · 控制面也是依赖：API server、etcd 和规模上限

### 9.1 规模上限是测试过的上限

SIG Scalability 维护一张可扩展性阈值表。几个常被引用的数是：集群最多 5,000 个节点[[6]](https://raw.githubusercontent.com/kubernetes/community/master/sig-scalability/configs-and-limits/thresholds.md)，150,000 个 Pod[[6]](https://raw.githubusercontent.com/kubernetes/community/master/sig-scalability/configs-and-limits/thresholds.md)；每个节点的 Pod 数上限是 min(110, 10 × 核数)[[6]](https://raw.githubusercontent.com/kubernetes/community/master/sig-scalability/configs-and-limits/thresholds.md)；命名空间最多 10,000 个[[6]](https://raw.githubusercontent.com/kubernetes/community/master/sig-scalability/configs-and-limits/thresholds.md)；Service 最多 10,000 个[[6]](https://raw.githubusercontent.com/kubernetes/community/master/sig-scalability/configs-and-limits/thresholds.md)；每个 Service 的 Endpoint 最多 250 个[[6]](https://raw.githubusercontent.com/kubernetes/community/master/sig-scalability/configs-and-limits/thresholds.md)；单个对象（包括 Event）最大 1.5MB[[6]](https://raw.githubusercontent.com/kubernetes/community/master/sig-scalability/configs-and-limits/thresholds.md)。对内置资源类型，单类非 Event 对象的数量上限是 150,000 个、单类总大小约 3GB（集群级汇总上限在表中标为 TBD）[[6]](https://raw.githubusercontent.com/kubernetes/community/master/sig-scalability/configs-and-limits/thresholds.md)。

这些数要成对读（本文推算）。按每节点 min(110, 10 × 核数)，8 核节点是 80 个 Pod，16 核节点是 110 个。5,000 个节点每个都放满 110 个是 550,000 个 Pod，是 150,000 这个集群上限的 3.7 倍；两个上限同时满足时，5,000 个节点平均每个只能放 30 个 Pod。所以一个集群离上限多远，不能只看节点数。

![可扩展性阈值要成对读：5,000 个节点、150,000 个 Pod，平均每节点 30 个](assets/18-kubernetes-sre/fig-09.svg)

SIG Scalability 在配套的 SLI/SLO 文档中定义了控制面的 SLI（官方 SLO 包含单对象写/只读 API 延迟和无状态 Pod 启动延迟），另在 Other SLIs 中列出三项处于 WIP 状态的指标：每种资源的 watch 延迟（从对象写进存储到准备好发给所有观察者的时间，按过去 5 分钟的 99 分位衡量）[[21]](https://raw.githubusercontent.com/kubernetes/community/master/sig-scalability/slos/slos.md)、每类准入插件的准入延迟[[21]](https://raw.githubusercontent.com/kubernetes/community/master/sig-scalability/slos/slos.md)和每类 webhook 的调用延迟[[21]](https://raw.githubusercontent.com/kubernetes/community/master/sig-scalability/slos/slos.md)，同样按过去 5 分钟的 99 分位。这些 SLI 是第 11 章给控制面记录的现成口径。

### 9.2 etcd 的几个数

API server 背后是 etcd。etcd 的默认存储上限是 2GiB，可以用 --quota-backend-bytes 调整[[22]](https://etcd.io/docs/v3.5/dev-guide/limit/)；8GiB 是一般环境的建议上限，配置值超过它时 etcd 会在启动时告警[[22]](https://etcd.io/docs/v3.5/dev-guide/limit/)。单个请求默认最大 1.5MiB[[22]](https://etcd.io/docs/v3.5/dev-guide/limit/)。

etcd 用多数派复制。建议的成员数是奇数：奇数成员的集群和大一个的偶数集群容错能力相同，节点更少[[23]](https://etcd.io/docs/v3.5/faq/)；在网络一分为二的分区场景下，奇数成员总能保证存在一个多数派分区，作为恢复时的真实来源[[23]](https://etcd.io/docs/v3.5/faq/)（但若发生多路分区，例如 3 节点分成 1+1+1 或 5 节点分成 2+2+1，仍可能没有任何分区拥有多数派）。3 个成员的集群坏掉 1 个仍能工作，因为多数派是 2，还有 2 个在线[[23]](https://etcd.io/docs/v3.5/faq/)。

| 成员数 | 多数派 | 能容忍的故障成员数（本文推算） |
|---|---|---|
| 3 | 2 | 1 |
| 4 | 3 | 1 |
| 5 | 3 | 2 |

4 个成员和 3 个成员容忍的故障数一样，多出的一个成员只增加了写入要等的确认数（推论）。这和 SRE-03 讲的故障域是同一个问题：3 个成员要分在 3 个故障域里，容忍 1 个故障域失效才成立。

时间参数也有默认值：心跳间隔 100 毫秒[[24]](https://etcd.io/docs/v3.5/tuning/)，选举超时 1,000 毫秒[[24]](https://etcd.io/docs/v3.5/tuning/)；同一个集群所有成员的这两个值应当相同[[24]](https://etcd.io/docs/v3.5/tuning/)。心跳太低，会发送不必要的消息，增加 CPU 和网络开销[[24]](https://etcd.io/docs/v3.5/tuning/)；心跳太高，选举超时也要跟着变大，发现 leader 故障就更慢[[24]](https://etcd.io/docs/v3.5/tuning/)。

etcd 的硬件需求随集群规模增长。官方给的示例里，50 个节点的 Kubernetes 集群，etcd 用 2 vCPU、8GB 内存、3,600 IOPS、56.25MB/s 的磁盘[[25]](https://etcd.io/docs/v3.5/op-guide/hardware/)；1,000 个节点时是 8 vCPU、32GB 内存、8,000 IOPS、125MB/s[[25]](https://etcd.io/docs/v3.5/op-guide/hardware/)；3,000 个节点时是 16 vCPU、64GB 内存、16,000 IOPS、250MB/s[[25]](https://etcd.io/docs/v3.5/op-guide/hardware/)。

还有一项日常维护：压缩以后，etcd 的后端数据库会留下内部碎片，碎片整理可以把空间还给文件系统[[26]](https://etcd.io/docs/v3.5/op-guide/maintenance/)。碎片整理按单个成员执行，以免整个集群的延迟同时升高[[26]](https://etcd.io/docs/v3.5/op-guide/maintenance/)；整理一个活跃成员时，它的读写会被阻塞，直到状态重建完成[[26]](https://etcd.io/docs/v3.5/op-guide/maintenance/)；整理的请求不会在集群里复制，要对每个成员分别执行[[26]](https://etcd.io/docs/v3.5/op-guide/maintenance/)。这是一个标准的「一次一个、分批做」的维护动作，和第 7 章的节点预算是同一个思路（推论）。

### 9.3 API server 的公平排队

控制器多了，API server 本身会被打满。API Priority and Fairness（APF）是对旧的 max-inflight 限制的改进[[27]](https://kubernetes.io/docs/concepts/cluster-administration/flow-control/)。请求从队列里按公平排队的方式分发，一个行为异常的控制器不会饿死其他请求[[27]](https://kubernetes.io/docs/concepts/cluster-administration/flow-control/)；不同优先级有各自的并发上限，彼此隔离，一个优先级的请求不会饿死另一个优先级的请求[[27]](https://kubernetes.io/docs/concepts/cluster-administration/flow-control/)。建议配置把请求分成六个优先级：node-high、system、leader-election、workload-high、workload-low、global-default[[27]](https://kubernetes.io/docs/concepts/cluster-administration/flow-control/)。

这是 SRE-15 讲的隔离和限流，用在控制面自己身上：控制面是所有控制器共用的依赖，一个控制器的重试风暴，不该让 kubelet 的心跳和 leader 选举排不上队（推论）。

控制面的这些数，平时离上限都很远；出事的时候，往往是有什么东西让大量节点同时变化。Datadog 2023-03-08 是一个公开的例子。

## 第 10 章 · 【公开事故】Datadog 2023-03-08：一个绕过逐级发布的更新

### 10.1 经过

Datadog 在事后报告里写了这次故障。2023 年 3 月 8 日 06:00 UTC，一个 systemd 的安全更新自动装到了一批虚拟机上，systemd-networkd 重启时，触发了网络栈里一个潜伏的不良交互[[7]](https://www.datadoghq.com/blog/2023-03-08-multiregion-infrastructure-connectivity-issue/)：systemd-networkd 强制删除了由容器网络插件 Cilium 管理的、用于容器间通信的路由[[7]](https://www.datadoghq.com/blog/2023-03-08-multiregion-infrastructure-connectivity-issue/)。

故障从 06:03 UTC 开始，影响了 US1、EU1、US3、US4、US5 五个区域的所有服务[[7]](https://www.datadoghq.com/blog/2023-03-08-multiregion-infrastructure-connectivity-issue/)。06:00 到 07:00 之间，数万个节点受影响；到 06:31 UTC，离线的节点已经多到客户能看到故障[[7]](https://www.datadoghq.com/blog/2023-03-08-multiregion-infrastructure-connectivity-issue/)。Datadog 在 3 月 9 日 08:58 UTC 宣布所有区域的所有服务恢复[[7]](https://www.datadoghq.com/blog/2023-03-08-multiregion-infrastructure-connectivity-issue/)。从 06:03 到次日 08:58，一共 26 小时 55 分钟（本文复算）；从更新开始到客户可见，31 分钟（本文复算）。

![Datadog 2023-03-08：06:00 更新，06:31 客户可见，次日 08:58 全部恢复](assets/18-kubernetes-sre/fig-10.svg)

### 10.2 为什么五个区域同时坏

这次故障有三个和本篇相关的地方。

**第一，变更走了控制器之外的路。** Datadog 的更新本来按区域、按集群、按节点逐级发布，但运行 Kubernetes 的基础操作系统镜像开着一个遗留的安全更新通道，让这个更新自动生效，绕过了逐级发布[[7]](https://www.datadoghq.com/blog/2023-03-08-multiregion-infrastructure-connectivity-issue/)。所以多个区域在同一时刻受影响，尽管这些区域之间没有直接的网络连接或耦合[[7]](https://www.datadoghq.com/blog/2023-03-08-multiregion-infrastructure-connectivity-issue/)。第 3 章的滚动更新、第 7 章的中断预算，都只管经过它们的变更；一条不经过它们的路径，所有区域的保护都失效（推论）。这是 SRE-03 讲的相关故障：区域在网络上独立，在「同一个镜像、同一个更新通道」上是同一个故障域。

**第二，测试发现不了。** 新节点和重启过的节点都不会出现这个问题，因为正常启动时 systemd-networkd 总在 CNI 插件装路由之前启动；除了在运行中的节点上更新 networkd 这个场景，没有明显的测试能复现[[7]](https://www.datadoghq.com/blog/2023-03-08-multiregion-infrastructure-connectivity-issue/)。也就是说，只有「在运行中的节点上原地更新」这一条路径会触发，而这正是那条遗留通道走的路（推论）。

**第三，恢复本身撞上了上限。** 数万个节点同时替换形成惊群，以事先看不出的方式触到了云厂商的区域级速率限制[[7]](https://www.datadoghq.com/blog/2023-03-08-multiregion-infrastructure-connectivity-issue/)。恢复还要讲顺序：每个区域里负责维持所有 Kubernetes 集群健康的内部控制面，必须先于承载平台的数百个 Kubernetes 集群恢复[[7]](https://www.datadoghq.com/blog/2023-03-08-multiregion-infrastructure-connectivity-issue/)。第 9 章说控制面是依赖，这里是它的反面：控制面自己倒下时，所有依赖它的自愈都停了，恢复要从控制面开始。

### 10.3 改了什么

报告列出的改进里，有两条直接对应根因：修改了 systemd-networkd 的配置，让它重启时不改动路由表；在所有受影响的区域关闭了遗留的安全更新通道[[7]](https://www.datadoghq.com/blog/2023-03-08-multiregion-infrastructure-connectivity-issue/)。

这次故障说明（推论），要记下的不只是控制器的参数，还有「哪些变更路径不经过控制器」：操作系统的自动更新、节点镜像的后台任务、云厂商侧的维护。每一条都要么纳入逐级发布，要么写明它的影响范围，并在演练里验证（SRE-16）。

控制器接手了发布、重启、驱逐和扩缩，这些动作就要像人做的动作一样记录：谁做的、按什么参数、被允许做到什么程度、做了多少次。

## 第 11 章 · 控制器的参数也要列进度量表

### 11.1 度量表多出的三列

前十章的每一个控制器，都在替人执行「闭环」。执行者换了，度量表要多记三样东西（建议）：

1. **参数**：每个控制器用了哪些参数，哪些是默认值，改过的为什么改。
2. **允许的中断**：它被允许一次造成多大的中断，这个上限和容量余量是否对得上。
3. **控制面余量**：控制面离规模上限还有多远，它自己的 SLI 怎样。

按「工作负载 × 控制器」一行记：

| 列 | 写什么 | 出自 |
|---|---|---|
| 发布参数 | maxSurge、maxUnavailable、progressDeadlineSeconds；滚动时最少可用副本数对应的水位 | 第 3 章 |
| 停滞后谁回滚 | 人、渐进式交付工具，还是没人 | 第 3 章 |
| 探针 | 三种探针各检查什么；是否检查下游；卡死到重启的时间 | 第 4 章 |
| 退出 | 宽限期、preStop、摘流量的等待时间 | 第 5 章 |
| 资源 | request 与实际用量的比；limit；优先级段 | 第 6 章 |
| 中断预算 | PDB 允许的中断数；节点预算；是否可能为 0 | 第 7 章 |
| 扩缩 | HPA 的指标、目标、上下限；从触发到新副本就绪的实测时间 | 第 8 章 |
| 控制面 | 节点数、Pod 数、对象数与上限之比；etcd 数据量与配额之比；API 延迟 SLI | 第 9 章 |
| 旁路 | 不经过控制器的变更路径，例如操作系统自动更新 | 第 10 章 |

### 11.2 【示意】一张度量表

下面是一个虚构服务的几行（全部为示意数字，算法用的是前文的默认值）：

| 项 | 示意值 | 读法 |
|---|---|---|
| 副本与发布 | 8 个副本，25% / 25%，水位 80% | 滚动时只剩 6 个可用，水位 106.7%，要先改参数（第 3 章） |
| 存活探针 | 只查进程，默认参数 | 卡死约 30 秒后重启 |
| 就绪探针 | 查本地依赖，不查共享下游 | 下游坏时不会一起被摘 |
| 宽限期 | 30 秒，preStop 等待 5 秒 | 在途请求最长 20 秒，5 + 20 = 25 秒，在宽限期内结束 |
| PDB | 至少 7 个可用 | 允许 1 个自愿中断；已有 1 个非自愿不可用时，drain 会等 |
| HPA | CPU 60%，2 到 24 个 | 2 扩到 24 要三轮循环，加上启动时间 |
| 控制面 | 1,200 个节点，36,000 个 Pod | Pod 数是上限的 24%，etcd 按 1,000 节点那档配 |
| 旁路 | 节点镜像的自动安全更新已关闭，改由节点轮换发布 | 对应第 10 章 |

这张表里的读法一列，每一条都是用前文的默认值和算式推出来的。控制器的行为大部分可以事先算出来，所以这张表可以在上线前评审，而不是等事故以后再查（推论）。

![控制器也要列进度量表：参数、允许的中断、控制面余量各占一列](assets/18-kubernetes-sre/fig-11.svg)

### 11.3 控制器自己做了什么，也要记下来

控制器做的每一次动作，都应当能从事件和指标里查到：Deployment 的每次滚动、kubelet 的每次重启、每次驱逐、HPA 的每次扩缩、Karpenter 的每次合并（建议）。SRE-17 讲的预算消耗，在这里多了一个来源：控制器的动作本身会消耗预算。一次 drain 让某个服务的错误率短暂升高，这个消耗应当记在「节点维护」名下，而不是混在服务自己的预算里。

SRE-09 说变更是头号故障源。控制器的动作也是变更，只是触发者从人变成了循环；把它们和人的变更放在同一张变更记录里，事故复盘时才能回答「那个时间点，谁动了什么」。

## 第 12 章 · 反模式与边界

### 12.1 反模式

| 反模式 | 现象 | 原因 | 改法 |
|---|---|---|---|
| 存活探针查下游 | 下游一慢，所有副本同时重启 | 存活探针的动作是重启，重启治不了下游 | 存活探针只查进程自身（第 4 章） |
| 没有启动探针，只加大初始延迟 | 每次重启都要等满初始延迟才开始检查 | 把启动时间和运行时检查混在一起 | 用启动探针覆盖最坏启动时间（第 4 章） |
| 收到 TERM 立即停止接受连接 | 每次发布都有一小撮 5xx | 摘流量和停进程并行，端点更新还没传到 | preStop 等待或延迟关闭监听（第 5 章） |
| request 随手填一个小数 | 平时正常，节点一紧张最先被驱逐 | 驱逐先看用量是否超过 request | request 接近实际用量（第 6 章） |
| 默认滚动参数配高水位 | 发布期间延迟升高或过载 | 少了 25% 的副本，水位按比例上升 | 先扩容，或 maxUnavailable 设 0（第 3 章） |
| 以为 Deployment 会自动回滚 | 发布卡住 600 秒后只是标记停滞 | 进度期限只报告，不回滚 | 配读 SLI 的回滚控制器或值班流程（第 3 章） |
| PDB 允许的中断恒为 0 | 节点升级卡住，需要人工处理 | 单副本配至少 1 个可用，或最多 0 个不可用 | 至少 2 个副本，预算大于 0（第 7 章） |
| 没有 PDB | 一次 drain 驱逐一个应用的大部分副本 | 自愿中断没有排队 | 每个多副本应用配 PDB（第 7 章） |
| 用 CPU 给等待型服务扩缩 | 下游一慢，服务反而缩容 | CPU 下降不代表负载下降 | 用排队或在途请求数（第 8 章） |
| 只看节点数判断规模 | 节点数离上限很远，Pod 数或对象数先到 | 上限要成对读 | 节点、Pod、对象、etcd 数据量各记一列（第 9 章） |
| 偶数个 etcd 成员 | 多一个成员，容错不变，写入更慢 | 多数派按成员数算 | 3 或 5 个，分在不同故障域（第 9 章） |
| 有不经过控制器的变更通道 | 多个区域同时坏 | 逐级发布只管经过它的变更 | 关闭或纳入逐级发布（第 10 章） |

![控制器放大错误的几种方式：参数错了，循环会忠实地执行到底](assets/18-kubernetes-sre/fig-12.svg)

### 12.2 边界

- **默认值会变**。本文的默认值来自 Kubernetes v1.37 的文档和代码、etcd v3.5 的文档、Karpenter 的当前文档，核对于 2026 年 11 月。重启退避的上限已经可以配置，HPA、Karpenter 的行为也在演进；用到具体数字时查自己集群版本的文档。
- **可扩展性阈值不是硬限制**。阈值表是 SIG Scalability 在特定配置下测试过的上限；超过它不一定立刻出问题，低于它也不保证没问题，取决于对象大小、控制器数量和访问模式。
- **Borg 的数字是论文自报**。Borgmaster 的 99.99%、数万台机器的规模，来自 Google 自己的论文，无法独立核对。
- **Datadog 的经过以官方报告为准**。本文只引用了报告里和控制器、发布路径相关的部分；26 小时 55 分和 31 分钟是按报告的时间点复算的。
- **算例是示意**。8 个副本、80% 水位、10 个副本、200 个节点、1,200 个节点等数字都是构造的，用来说明默认值的含义。
- **本篇没有讲有状态工作负载的细节**。StatefulSet、存储卷、Operator 的具体实现，分别留给 SRE-14 的数据面和各个 Operator 自己的文档。

这些边界之内，前面各章的做法可以排成一张清单，给一个要上 Kubernetes 的服务逐项检查。

## 第 13 章 · Runbook：一个服务上 Kubernetes 前的检查

按下面的顺序过一遍，每一项写下结果和日期。

### 13.1 发布

- [ ] **滚动时的水位算过**：判定：记录里写着滚动时最少可用副本数，以及这时的容量水位；水位超过上限的，已经改参数或先扩容。
- [ ] **停滞以后有人接**：判定：写明 progressDeadlineSeconds，以及停滞以后由谁（工具或值班的人）决定回滚。
- [ ] **修订历史够用**：判定：revisionHistoryLimit 至少能回到上一个已知正常的版本。

### 13.2 探针和退出

- [ ] **三种探针各有分工**：判定：存活探针只查进程自身；就绪探针不查所有副本共享的下游；启动慢的应用有启动探针，failureThreshold × periodSeconds 覆盖最坏启动时间。
- [ ] **重启的时间算过**：判定：记录里写着卡死到重启的秒数，以及重启退避的上限。
- [ ] **退出不丢请求**：判定：发布期间的错误率和平时相同；做不到的，有 preStop 等待或延迟关闭监听，等待时间加在途请求时间小于宽限期。

### 13.3 资源和中断

- [ ] **request 接近实际用量**：判定：记录里有 request 和过去四周实际用量的比，偏低的已调整。
- [ ] **优先级段写明**：判定：每个工作负载属于哪个 PriorityClass，哪些可以被抢占。
- [ ] **有 PDB，且预算大于 0**：判定：多副本应用都有 PDB；在全部副本健康时，允许的中断至少为 1。
- [ ] **节点自动化有预算**：判定：节点层的中断预算写明（例如 Karpenter 的 NodePool 预算），合并的等待时间和容量余量对得上。

### 13.4 扩缩

- [ ] **HPA 的指标选对**：判定：指标随负载上升而上升；等待型服务不用 CPU。
- [ ] **扩容的延迟实测过**：判定：从负载上升到新副本就绪的时间，在演练里量过，写在记录里。
- [ ] **上下限和节点容量匹配**：判定：HPA 的上限乘以每个 Pod 的 request，节点自动化能在可接受的时间内提供。

### 13.5 控制面和旁路

- [ ] **规模余量成对记**：判定：节点数、Pod 数、对象数、etcd 数据量各有一列，和上限的比都在记录里。
- [ ] **控制面有 SLI**：判定：API 延迟、watch 延迟有告警；etcd 成员数是奇数，分在不同故障域。
- [ ] **旁路都列出来**：判定：操作系统自动更新、镜像后台任务、云厂商维护这类不经过控制器的变更，要么关闭，要么纳入逐级发布，要么写明影响范围。
- [ ] **控制器的动作进变更记录**：判定：滚动、重启、驱逐、扩缩、节点合并都能按时间查到，事故复盘时能和人的变更放在一起看。

清单跑完，每个控制器替人做的动作都有了参数、上限和记录。下一篇讲另一个下沉到平台的闭环：流量治理交给网关和网格以后，超时、重试、熔断这些护栏也变成了配置。

## 延伸阅读

- 📎 [SRE-03｜地基｜可用性的乘法、冗余的加法：故障域、相关故障与爆炸半径](./03-failure-domains.md)：相关故障和故障域，第 9、10 章的背景
- 📎 [SRE-09｜地基｜变更是头号故障源：发布、灰度、回滚与冻结](./09-change-management.md)：分批发布和自动回滚
- 📎 [SRE-10｜地基｜容量与过载：排队论、利用率与压测](./10-capacity-overload.md)：水位线和容量余量
- 📎 [SRE-15｜韧性｜依赖治理：超时、重试预算、熔断、降级与亚稳态故障](./15-dependency-governance.md)：重试风暴和降级，第 4 章的存活探针反模式
- 📎 [SRE-16｜韧性｜演练与混沌工程：从 game day 到持续验证](./16-chaos-drills.md)：怎样验证控制器真的按预期动作
- 📎 [SRE-17｜韧性｜可靠性度量：目标、现状、差距，口径与粒度](./17-reliability-metrics.md)：控制器读的那些度量
- 📎 [SRE-19｜云原生｜流量治理下沉：服务网格、网关与 Gateway API](./19-traffic-mesh-gateway.md)：流量护栏下沉到平台
- 📎 [SRE-20｜云原生｜一切即代码：IaC、GitOps、策略即代码与平台工程](./20-everything-as-code.md)：期望状态怎样放进版本库

## 已知局限与修订记录

1. **默认值有版本**：Kubernetes 的默认值核对于 v1.37 文档和主干代码，etcd 核对于 v3.5 文档，均为 2026 年 11 月。
2. **没有实测**：本文的时间（30 秒重启、三轮扩容、300 秒缩容）都是按默认参数推算的，没有在集群上实测；实际时间还取决于调度、拉镜像和应用启动。
3. **Borg 与 Datadog 的数字来自自报**：论文和事后报告的数字无法独立核对。
4. **没有覆盖的部分**：没有讨论多集群管理、集群升级策略、网络策略和安全相关的控制器。

修订记录：2026-11-29 初版。

## 参考文献

按正文首次引用顺序编号，资料核对于 2026 年 11 月。

[1] Kubernetes. Controllers. kubernetes.io [https://kubernetes.io/docs/concepts/architecture/controller/](https://kubernetes.io/docs/concepts/architecture/controller/)

[2] Burns et al. Borg, Omega, and Kubernetes. ACM Queue (2016) [https://static.googleusercontent.com/media/research.google.com/en//pubs/archive/44843.pdf](https://static.googleusercontent.com/media/research.google.com/en//pubs/archive/44843.pdf)

[3] Kubernetes Documentation. Deployments. kubernetes.io [https://kubernetes.io/docs/concepts/workloads/controllers/deployment/](https://kubernetes.io/docs/concepts/workloads/controllers/deployment/)

[4] Kubernetes Documentation. Pod Lifecycle. kubernetes.io [https://kubernetes.io/docs/concepts/workloads/pods/pod-lifecycle/](https://kubernetes.io/docs/concepts/workloads/pods/pod-lifecycle/)

[5] Kubernetes Documentation. Horizontal Pod Autoscaling. kubernetes.io [https://kubernetes.io/docs/tasks/run-application/horizontal-pod-autoscale/](https://kubernetes.io/docs/tasks/run-application/horizontal-pod-autoscale/)

[6] Kubernetes Community. Kubernetes Scalability thresholds. GitHub [https://raw.githubusercontent.com/kubernetes/community/master/sig-scalability/configs-and-limits/thresholds.md](https://raw.githubusercontent.com/kubernetes/community/master/sig-scalability/configs-and-limits/thresholds.md)

[7] Alexis Lê-Quôc (Datadog). 2023-03-08 Incident: Infrastructure connectivity issue affecting multiple regions. Datadog blog (2023) [https://www.datadoghq.com/blog/2023-03-08-multiregion-infrastructure-connectivity-issue/](https://www.datadoghq.com/blog/2023-03-08-multiregion-infrastructure-connectivity-issue/)

[8] Verma et al. Large-scale cluster management at Google with Borg. EuroSys (2015) [https://static.googleusercontent.com/media/research.google.com/en//pubs/archive/43438.pdf](https://static.googleusercontent.com/media/research.google.com/en//pubs/archive/43438.pdf)

[9] Kubernetes. Declarative Management of Kubernetes Objects Using Configuration Files. kubernetes.io [https://kubernetes.io/docs/tasks/manage-kubernetes-objects/declarative-config/](https://kubernetes.io/docs/tasks/manage-kubernetes-objects/declarative-config/)

[10] Kubernetes. Operator pattern. kubernetes.io [https://kubernetes.io/docs/concepts/extend-kubernetes/operator/](https://kubernetes.io/docs/concepts/extend-kubernetes/operator/)

[11] Kubernetes. ReplicaSet. kubernetes.io [https://kubernetes.io/docs/concepts/workloads/controllers/replicaset/](https://kubernetes.io/docs/concepts/workloads/controllers/replicaset/)

[12] Kubernetes. apps/v1 defaults.go. GitHub (2024) [https://raw.githubusercontent.com/kubernetes/kubernetes/master/pkg/apis/apps/v1/defaults.go](https://raw.githubusercontent.com/kubernetes/kubernetes/master/pkg/apis/apps/v1/defaults.go)

[13] Kubernetes. Configure Liveness, Readiness and Startup Probes. kubernetes.io [https://kubernetes.io/docs/tasks/configure-pod-container/configure-liveness-readiness-startup-probes/](https://kubernetes.io/docs/tasks/configure-pod-container/configure-liveness-readiness-startup-probes/)

[14] Kubernetes. core/v1 defaults.go. GitHub (2024) [https://raw.githubusercontent.com/kubernetes/kubernetes/master/pkg/apis/core/v1/defaults.go](https://raw.githubusercontent.com/kubernetes/kubernetes/master/pkg/apis/core/v1/defaults.go)

[15] Kubernetes. Pod Priority and Preemption. kubernetes.io (2024) [https://kubernetes.io/docs/concepts/scheduling-eviction/pod-priority-preemption/](https://kubernetes.io/docs/concepts/scheduling-eviction/pod-priority-preemption/)

[16] Kubernetes. Node-pressure Eviction. kubernetes.io (2024) [https://kubernetes.io/docs/concepts/scheduling-eviction/node-pressure-eviction/](https://kubernetes.io/docs/concepts/scheduling-eviction/node-pressure-eviction/)

[17] Kubernetes. Resource Management for Pods and Containers. kubernetes.io [https://kubernetes.io/docs/concepts/configuration/manage-resources-containers/](https://kubernetes.io/docs/concepts/configuration/manage-resources-containers/)

[18] Kubernetes. Disruptions. kubernetes.io [https://kubernetes.io/docs/concepts/workloads/pods/disruptions/](https://kubernetes.io/docs/concepts/workloads/pods/disruptions/)

[19] Karpenter. Disruption. karpenter.sh [https://karpenter.sh/docs/concepts/disruption/](https://karpenter.sh/docs/concepts/disruption/)

[20] Kubernetes. Cluster Autoscaler README. GitHub [https://raw.githubusercontent.com/kubernetes/autoscaler/master/cluster-autoscaler/README.md](https://raw.githubusercontent.com/kubernetes/autoscaler/master/cluster-autoscaler/README.md)

[21] Kubernetes Community. Kubernetes scalability and performance SLIs/SLOs. GitHub (2024) [https://raw.githubusercontent.com/kubernetes/community/master/sig-scalability/slos/slos.md](https://raw.githubusercontent.com/kubernetes/community/master/sig-scalability/slos/slos.md)

[22] etcd Authors. System limits. etcd.io (2024) [https://etcd.io/docs/v3.5/dev-guide/limit/](https://etcd.io/docs/v3.5/dev-guide/limit/)

[23] etcd Authors. FAQ. etcd.io (2024) [https://etcd.io/docs/v3.5/faq/](https://etcd.io/docs/v3.5/faq/)

[24] etcd Authors. Tuning. etcd.io (2024) [https://etcd.io/docs/v3.5/tuning/](https://etcd.io/docs/v3.5/tuning/)

[25] etcd Authors. Hardware recommendations. etcd.io (2024) [https://etcd.io/docs/v3.5/op-guide/hardware/](https://etcd.io/docs/v3.5/op-guide/hardware/)

[26] etcd Authors. Maintenance. etcd.io (2024) [https://etcd.io/docs/v3.5/op-guide/maintenance/](https://etcd.io/docs/v3.5/op-guide/maintenance/)

[27] Kubernetes. API Priority and Fairness. kubernetes.io (2024) [https://kubernetes.io/docs/concepts/cluster-administration/flow-control/](https://kubernetes.io/docs/concepts/cluster-administration/flow-control/)

---

上一篇：[SRE-17｜韧性｜可靠性度量：目标、现状、差距，口径与粒度](./17-reliability-metrics.md) · [目录](./README.md) · 下一篇：[SRE-19｜云原生｜流量治理下沉：服务网格、网关与 Gateway API](./19-traffic-mesh-gateway.md)
