# SRE-21｜云原生｜云原生可观测：OpenTelemetry、eBPF 与可观测的成本

> **一句话**：云原生把可观测从各家私有的探针和格式，换成了一套标准（OpenTelemetry 的 API、OTLP 协议、W3C Trace Context）、一层管道（Collector）和一种不改代码的采集方式（eBPF）。现状的采集因此更全，也更贵：管道本身成了数据面上的依赖，尾部采样是有状态的，存储按序列数、采样频率和保留期三个数相乘。度量表要多记三样：每种信号的采样和保留，管道的容量和失败模式，观测系统和被观测系统是否共享故障域。
>
> 🎯 **这篇文档解决什么问题**：可观测上了云原生以后常见的情形是：换一家后端要重新插一遍桩；Collector 的尾部采样内存打满，一半链路在做出决策之前就被挤掉；同一条链路的 span 落到了不同的 Collector 上，错误链路一条也没留下；装了一个 eBPF 探针，内核版本不够，或者权限不给；指标多加了一个标签，存储账单翻了几倍；主网络一出事，监控数据也看不见了。这篇讲 OpenTelemetry 的标准和稳定性，Collector 的管道和尾部采样的容量，Kubernetes 自己的信号，eBPF 的安全模型和边界，可观测成本的算法和省钱的旋钮，再用 AWS 2021 年和 Cloudflare 2025 年的公开报告看观测系统怎样和被观测的系统一起坏，最后把可观测本身列成一张度量表。
>
> 使用方式：第 1–3 章讲标准和管道；第 4–6 章讲 Kubernetes 信号和 eBPF；第 7–8 章讲成本；第 9 章讲观测系统自己的可靠性。信号怎么选、基数和分位数、头尾采样的概念，已经在 SRE-05 讲过，本篇不重复。要评审一套可观测管道，直接翻第 12 章的清单。文中公开数据核对于 2026 年 11 月。

## 导读 · 先给结论

- **标准取代了私有探针，但成熟度不一样**。OpenTelemetry 的链路追踪规范已经完全稳定，有长期支持[[1]](https://opentelemetry.io/docs/specs/status/)；指标的 API 和协议稳定，SDK 是混合状态，仍在活跃开发[[1]](https://opentelemetry.io/docs/specs/status/)；Profiles 在规范状态页上，协议还处在 development 阶段[[1]](https://opentelemetry.io/docs/specs/status/)，概念页标的是 Alpha[[2]](https://opentelemetry.io/docs/concepts/signals/profiles/)。上了标准，不等于每种信号都能放心依赖。
- **上下文靠一个头传下去**。OpenTelemetry 默认的传播器用 W3C TraceContext 规范定义的头[[3]](https://opentelemetry.io/docs/concepts/context-propagation/)。链路能不能串起来，取决于每一跳是否按规范传播这个头（透传节点原样转发，参与追踪的节点保留 trace-id 并更新 parent-id）。
- **Collector 是数据面上的新依赖**。它提供一个厂商中立的实现来接收、处理和导出遥测数据，省去运行多套代理[[4]](https://opentelemetry.io/docs/collector/)；代价是所有信号都经过它，它的容量和失败模式要写进度量表。
- **尾部采样是有状态的**。实现尾部采样的组件必须是能接收并存储大量数据的有状态系统[[5]](https://opentelemetry.io/docs/concepts/sampling/)；同一条链路的所有 span 必须被同一个 Collector 实例收到，采样决策才有效[[6]](https://raw.githubusercontent.com/open-telemetry/opentelemetry-collector-contrib/main/processor/tailsamplingprocessor/README.md)。
- **存储是三个数相乘**。Prometheus 给的容量估算式是：保留时长 × 每秒摄入的样本数 × 每个样本的字节数[[7]](https://prometheus.io/docs/prometheus/latest/storage/)。省钱就是动这三个数。
- **观测系统会和被观测的系统一起坏**。AWS 2021 年 12 月的事故里，内部网络拥塞立即影响了运维团队的实时监控数据，削弱了他们找到拥塞来源的能力[[8]](https://aws.amazon.com/message/12721/)。

SRE-17 把现状的采集讲到了口径和粒度：在哪里量、按什么单位、多长窗口。SRE-18 到 SRE-20 讲的控制器、网格和 GitOps 代理，读的也是这些数。这一篇讲云原生环境里这些数怎样被采集、传输和存储：标准让采集更全，管道让采集更集中，两者都让现状本身成了一个要单独度量、有成本、会出故障的系统。

![云原生可观测：标准、管道、后端三层，每一层都有自己的容量和失败模式](assets/21-cloud-native-observability/fig-01.svg)

## 第 1 章 · 标准取代了私有探针

### 1.1 从单一框架到多语言

Dapper 的论文里有一个前提：Google 几乎所有的进程间通信，都建立在一个有 C++ 和 Java 绑定的 RPC 框架上[[9]](https://research.google.com/archive/papers/dapper-2010-1.pdf)。在这个框架里插一次桩，几乎所有的调用都能被追踪到。

云原生的环境没有这个前提（推论）。一个请求可能经过 Go 写的网关、Java 写的业务服务、Python 写的模型服务和一个托管的消息队列，每一段用不同的库、由不同的团队维护。没有一个共同的框架可以插桩，只能约定一个共同的标准：数据长什么样、上下文怎样传、属性叫什么名字。OpenTelemetry 就是这个标准。它支持零代码、基于代码和基于库的几种插桩方式[[10]](https://opentelemetry.io/docs/concepts/instrumentation/)。

### 1.2 稳定性按信号分

OpenTelemetry 的规范状态页按信号列出稳定性[[1]](https://opentelemetry.io/docs/specs/status/)：

| 信号 | API | SDK | 协议 | 备注 |
|---|---|---|---|---|
| 链路 | 稳定 | 稳定 | 稳定 | 规范完全稳定，有长期支持 |
| 指标 | 稳定 | 混合 | 稳定 | 仍在活跃开发 |
| 日志 | Bridge API 稳定 | 稳定 | 稳定 | 日志数据模型随 OTLP 发布 |
| Profiles | — | — | development | 概念页标为 Alpha[[2]](https://opentelemetry.io/docs/concepts/signals/profiles/) |

OTLP 规范描述的是遥测数据在数据源、Collector 这类中间节点和后端之间怎样编码、传输和交付[[11]](https://opentelemetry.io/docs/specs/otlp/)。各语言的客户端遵循同一份规范，但各自独立开发[[1]](https://opentelemetry.io/docs/specs/status/)。

这张表对 SRE 的含义（推论）：依赖某种信号做告警或做决策之前，先查它在自己用的语言里是否稳定。链路和日志可以作为长期的基础；指标的 SDK 行为可能随版本变化，升级前要回归；Profiles 适合试用，不适合放进告警路径。

### 1.3 一个头决定链路能不能串起来

上下文传播在服务之间传递 Trace ID 和 Span ID，让链路、指标、日志可以互相关联[[3]](https://opentelemetry.io/docs/concepts/context-propagation/)。OpenTelemetry 默认的传播器使用 W3C TraceContext 规范定义的头[[3]](https://opentelemetry.io/docs/concepts/context-propagation/)。

W3C Trace Context 的 traceparent 头有四个字段：version、trace-id、parent-id、trace-flags[[12]](https://www.w3.org/TR/trace-context/)。trace-flags 里的 sampled 标志让不同厂商之间可以传达「这条链路是否被记录」的决定[[12]](https://www.w3.org/TR/trace-context/)。全零的 trace-id 被视为无效值[[12]](https://www.w3.org/TR/trace-context/)。规范要求只做透传的服务不要分析版本号，而且要预期头的大小上限将来可能变大，只拒绝大得离谱的头[[12]](https://www.w3.org/TR/trace-context/)。

最后一条对网关、代理和网格很重要（推论）：一个中间件如果丢掉了它不认识的头，或者不按规范擅自重置了 trace-id，它之后的链路就断了。SRE-19 讲的网关和 sidecar 都在这条路上；评审时要确认每一跳都按规范传播 traceparent 和 tracestate：不参与追踪的透传节点原样转发，参与追踪的节点保留 trace-id 并更新 parent-id。

### 1.4 名字要一样

语义约定定义了一组通用的属性，让采集、生产和使用数据的各方对同一个属性有同样的理解[[13]](https://opentelemetry.io/docs/specs/semconv/)。对账来说，这是口径的一部分（推论）：两个服务一个叫 http.status_code、一个叫 status，SRE-17 讲的按服务、按区域切开的 SLI 就拼不到一起。用了标准的名字，跨服务的查询和跨后端的迁移才成立。

![OpenTelemetry 的稳定性按信号分：链路稳定，Profiles 仍在开发](assets/21-cloud-native-observability/fig-02.svg)

标准统一了数据的形状和传法，链路能不能串起来，取决于每一跳是否按规范传播那个头。数据从应用流到后端，还要经过一条管道：Collector。

## 第 2 章 · Collector 是数据面上的新依赖

### 2.1 管道的结构

OpenTelemetry Collector 提供一个厂商中立的实现，用来接收、处理和导出遥测数据，免去运行、运维多套代理或采集器[[4]](https://opentelemetry.io/docs/collector/)。它由几类组件组成：接收器从一个或多个来源收集数据，处理器修改或转换数据（包括过滤、丢弃、重命名等），导出器把数据发到一个或多个后端[[15]](https://opentelemetry.io/docs/collector/configuration/)。一条管道里的接收器、处理器和导出器必须支持同一种数据类型，否则加载配置时报错[[14]](https://opentelemetry.io/docs/collector/architecture/)；多个接收器可以共享同一组处理器和导出器[[14]](https://opentelemetry.io/docs/collector/architecture/)。

接入很容易：各语言默认的 OTLP 导出器假定本地有一个 Collector 端点，启动一个 Collector 就会自动开始接收数据[[4]](https://opentelemetry.io/docs/collector/)。OTLP 协议的默认端口是 gRPC 4317、HTTP 4318[[11]](https://opentelemetry.io/docs/specs/otlp/)。批处理器支持按大小和按时间两种批处理，但官方已于 2026 年 11 月 24 日将其对链路、指标、日志标记为废弃，多数管道推荐改用导出器级批处理（sending_queue.batch）或 queue_batch 处理器[[16]](https://raw.githubusercontent.com/open-telemetry/opentelemetry-collector/main/processor/batchprocessor/README.md)。

### 2.2 Collector 坏了会怎样

Collector 把原来分散在每个应用里的导出逻辑集中到了一处。集中带来的问题和 SRE-19 讲的网关一样（推论）：

| 问题 | 现象 | 度量表上要记 |
|---|---|---|
| 容量 | 批处理和导出排队，内存上涨，最后丢数据 | 每个 Collector 的吞吐上限和当前水位 |
| 故障域 | 一个 Collector 实例坏了，经过它的所有服务的数据都断 | 部署方式：每节点一个、集中一组，还是两层 |
| 回压 | 后端变慢，Collector 的队列满，应用侧的导出器阻塞或丢弃 | 应用侧导出失败时是丢弃还是阻塞 |
| 配置 | 一条处理规则写错，所有经过的数据都被改错或丢掉 | Collector 的配置像 SRE-20 的代码一样评审 |

回压一行最要紧：可观测的数据丢了是可以接受的，应用因为导出阻塞而变慢是不可以接受的（建议）。应用侧的导出器要配成异步、有界队列、满了丢弃；丢了多少要有计数。

常见的部署是两层（推论）：每个节点一个 Collector 做接收和简单处理，离应用近、故障域小；一组集中的 Collector 做尾部采样和导出。

![Collector 的两层部署：节点层离应用近，集中层做尾部采样和导出](assets/21-cloud-native-observability/fig-03.svg)

Collector 让管道集中，也让它成了数据面上的依赖，容量、故障域和回压都要写进度量表。其中最需要算容量的组件，是尾部采样处理器。

## 第 3 章 · 尾部采样是有状态的

### 3.1 为什么难运维

SRE-05 第 7 章讲过头部采样和尾部采样的取舍：头部采样在链路开始时就决定，便宜但不知道这条链路会不会出错；尾部采样在看到全部或大部分 span 之后才决定[[5]](https://opentelemetry.io/docs/concepts/sampling/)，可以按链路不同部分的具体条件来采样，这是头部采样做不到的[[5]](https://opentelemetry.io/docs/concepts/sampling/)。这里讲它在云原生管道里怎样落地。

OpenTelemetry 的文档直说尾部采样难运维：实现尾部采样的组件必须是能接收并存储大量数据的有状态系统[[5]](https://opentelemetry.io/docs/concepts/sampling/)，视流量模式，可能需要几十甚至上百个计算节点[[5]](https://opentelemetry.io/docs/concepts/sampling/)。尾部采样器今天往往是厂商特定的技术[[5]](https://opentelemetry.io/docs/concepts/sampling/)。Collector 自带概率采样处理器和尾部采样处理器两种[[5]](https://opentelemetry.io/docs/concepts/sampling/)。

### 3.2 三个参数决定容量

尾部采样处理器在等待采样决策期间，把 span 保存在内存里[[6]](https://raw.githubusercontent.com/open-telemetry/opentelemetry-collector-contrib/main/processor/tailsamplingprocessor/README.md)。决定容量的是下面几个参数：

| 参数 | 默认值 | 含义 |
|---|---|---|
| decision_wait | 30 秒 | 一条链路从第一个 span 到做决策要等多久[[6]](https://raw.githubusercontent.com/open-telemetry/opentelemetry-collector-contrib/main/processor/tailsamplingprocessor/README.md) |
| num_traces | 50,000 | 内存里保留的链路数[[6]](https://raw.githubusercontent.com/open-telemetry/opentelemetry-collector-contrib/main/processor/tailsamplingprocessor/README.md) |
| block_on_overflow | false | 缓冲区满时：false 挤掉最旧的链路，true 等待空位再接收新链路[[6]](https://raw.githubusercontent.com/open-telemetry/opentelemetry-collector-contrib/main/processor/tailsamplingprocessor/README.md) |
| maximum_trace_size_bytes | 可选 | 单条链路超过这个大小立即被丢弃，以保护系统[[6]](https://raw.githubusercontent.com/open-telemetry/opentelemetry-collector-contrib/main/processor/tailsamplingprocessor/README.md) |

链路存放在一个长度为 num_traces 的缓冲区里。文档提醒，缓冲区满了，旧的链路会在做出决策之前被挤掉；要降低这种可能，要么加大 num_traces，要么减小 decision_wait[[6]](https://raw.githubusercontent.com/open-telemetry/opentelemetry-collector-contrib/main/processor/tailsamplingprocessor/README.md)。

由此算一个 Collector 实例的上限（本文推算）：每条链路要在缓冲区里待满 30 秒，缓冲区只能放 50,000 条，所以稳定状态下，一个实例最多承受 50,000 ÷ 30 ≈ 1,667 条链路每秒。超过这个速率，还没等到决策的链路就会被挤掉，其中也包括本该因为出错或太慢而被留下的那些。

| 链路速率 | 默认参数下需要的实例数（不含余量） |
|---|---|
| 1,000 条每秒 | 1 |
| 10,000 条每秒 | 6 |
| 10,000 条每秒，先头部采样 10% | 1（进入尾部采样的是 1,000 条每秒） |

最后一行用的是文档建议的组合：头部采样和尾部采样一起用[[5]](https://opentelemetry.io/docs/concepts/sampling/)，先用头部采样砍掉大部分健康流量，再对剩下的做尾部采样。内存也要算（示意）：如果一条链路平均 20 个 span、每个 500 字节，一条链路约 10KB，50,000 条就是约 500MB，这是每个实例只用于缓冲的内存。

晚到的 span 也有规则：链路的决策还在缓冲区里时，晚到的 span 继承这个决策[[6]](https://raw.githubusercontent.com/open-telemetry/opentelemetry-collector-contrib/main/processor/tailsamplingprocessor/README.md)；决策已经被挤出缓冲区，晚到的 span 能不能沿用原来的决策，要看是否配置了决策缓存[[6]](https://raw.githubusercontent.com/open-telemetry/opentelemetry-collector-contrib/main/processor/tailsamplingprocessor/README.md)。所以 decision_wait 要覆盖绝大多数链路的完成时间，长事务和异步调用多的系统要单独看。

### 3.3 同一条链路要到同一个实例

尾部采样处理器要求同一条链路的所有 span 被同一个 Collector 实例收到，采样决策才有效[[6]](https://raw.githubusercontent.com/open-telemetry/opentelemetry-collector-contrib/main/processor/tailsamplingprocessor/README.md)。多个实例时，前面要有一层按 traceID 路由。负载均衡导出器就是做这个的：默认以 traceID 为路由键，同一条链路的 span 发到同一个后端[[17]](https://raw.githubusercontent.com/open-telemetry/opentelemetry-collector-contrib/main/exporter/loadbalancingexporter/README.md)。

这一层的路由是一致性哈希式的（推论），实例数一变，部分 traceID 的归属会变，正在等待决策的链路会被拆到两个实例上，两边各自只看到一半的 span。所以尾部采样那一层扩缩容时，会有一小段时间的决策质量下降；扩缩容要避开事故分析最需要数据的时候，或者提前扩好。

![尾部采样的容量：50,000 条缓冲、等 30 秒，一个实例约 1,667 条每秒](assets/21-cloud-native-observability/fig-04.svg)

### 3.4 什么时候采样

文档给了判断的条件：每秒产生 1,000 条以上的链路、大部分流量是健康的、想按错误或高延迟来挑、能把采样规则写出来，这些情况下考虑采样[[5]](https://opentelemetry.io/docs/concepts/sampling/)；数据量很小（每秒几十条或更少的小链路）、只做聚合分析、或者监管禁止丢弃数据，这些情况下不采样[[5]](https://opentelemetry.io/docs/concepts/sampling/)。

上面算出的 1,667 条每秒，和文档的 1,000 条每秒在同一个量级（推论）：链路速率在这个量级以下，一个实例的尾部采样就够；在这之上，要么先头部采样，要么准备一组按 traceID 路由的实例。

尾部采样的容量是缓冲区除以等待时间，超过了，被挤掉的也包括本该留下的错误链路。采样决定了链路数据的量和质量；云原生环境里还有一类数据来自平台本身：Kubernetes 的信号。

## 第 4 章 · Kubernetes 自己的信号

### 4.1 四个来源，四个问题

应用发出的链路、指标和日志，回答的是「服务在做什么」。Kubernetes 上还有几类信号回答别的问题：

| 来源 | 回答的问题 | 出处 |
|---|---|---|
| metrics-server | 每个 Pod、每个节点现在用了多少 CPU 和内存 | 集群插件，从各个 kubelet 拉取并汇聚资源指标[[18]](https://kubernetes.io/docs/tasks/debug-application-cluster/resource-metrics-pipeline/)，通过 Metrics API 暴露在 API server 上，给 HPA 和 VPA 用[[18]](https://kubernetes.io/docs/tasks/debug-application-cluster/resource-metrics-pipeline/) |
| kube-state-metrics | 集群里的对象处在什么状态 | 监听 API server，生成关于对象状态的指标[[19]](https://raw.githubusercontent.com/kubernetes/kube-state-metrics/main/README.md) |
| 控制面 SLI | API server、调度和 Pod 启动快不快 | SIG Scalability 定义的 SLI 和 SLO[[20]](https://raw.githubusercontent.com/kubernetes/community/master/sig-scalability/slos/slos.md) |
| 黑盒探测 | 从外面看，服务通不通 | 例如 Blackbox Exporter，可以用 HTTP、HTTPS、DNS、TCP、ICMP 和 gRPC 探测[[21]](https://raw.githubusercontent.com/prometheus/blackbox_exporter/master/README.md) |

前两个和 SRE-18 的控制器关系最直接（推论）。metrics-server 是 HPA 的输入：HPA 的扩缩容决策，读的就是它汇聚的资源指标；它延迟或缺失，HPA 就按旧数或者不动。kube-state-metrics 给出的是期望和实际的对照：期望多少副本、可用多少、有几个 Pod 在重启，正好是 SRE-18 第 11 章那张表里要的现状。

HPA 读指标时还有一个细节：Pod 启动后有一个 CPU 初始化期，默认 5 分钟[[22]](https://kubernetes.io/docs/tasks/run-application/horizontal-pod-autoscale/)；在这段时间里，除非 Pod 已经就绪、而且样本完全取自就绪之后，它的 CPU 用量会被忽略[[22]](https://kubernetes.io/docs/tasks/run-application/horizontal-pod-autoscale/)。SRE-18 第 8 章算的扩容节奏，没有算这一层；启动慢、就绪晚的服务，新 Pod 的 CPU 在头几分钟里不进算式，下一轮扩容的判断会偏（推论）。

### 4.2 控制面的 SLO

SIG Scalability 给控制面定了几条正式的 SLO（主编按原文核对）[[20]](https://raw.githubusercontent.com/kubernetes/community/master/sig-scalability/slos/slos.md)：

| SLI | 口径 | SLO |
|---|---|---|
| 单对象变更型 API 调用的延迟 | 每个（资源，动词）组合，按过去 5 分钟的 99 分位 | 每集群每天的 99 分位 ≤ 1 秒 |
| 非流式只读 API 调用的延迟 | 每个（资源，范围）组合，按过去 5 分钟的 99 分位 | 每集群每天的 99 分位：单个资源 ≤ 1 秒；命名空间或集群范围 ≤ 30 秒 |
| 无状态 Pod 的启动延迟 | 从 Pod 创建到所有容器启动并被 watch 观察到，不含拉镜像和 init 容器，按过去 5 分钟的 99 分位 | 每集群每天的 99 分位 ≤ 5 秒 |

这几条可以直接搬进自己的度量表（建议）。它们的口径需要注意：Pod 启动延迟不含拉镜像，所以一个镜像很大的服务，即使控制面完全达标，扩容也可能慢得多。SRE-18 讲 HPA 时列的「从触发到新副本就绪」，要在这个 SLO 之外，加上拉镜像、应用启动和就绪探针的时间。

### 4.3 从外面看

黑盒探测回答的是用户能不能用，不依赖集群内部的任何信号。它在两种情况下最有价值（推论）：集群内部的可观测管道坏了，第 9 章会讲到这种情况；或者集群内部一切正常，问题出在集群之外，例如 DNS、证书、负载均衡器。SRE-17 第 5 章讲过探测和真实流量要分别看；在 Kubernetes 上，探测最好从集群外、从另一个故障域发起。

![Kubernetes 上的四类信号：资源用量、对象状态、控制面 SLI、外部探测](assets/21-cloud-native-observability/fig-05.svg)

这四类信号都需要插桩或部署采集器。eBPF 提供了另一条路：不改应用代码，在内核里看。

## 第 5 章 · eBPF：不改代码，在内核里看

### 5.1 是什么

eBPF 是一种源自 Linux 内核的技术，可以在操作系统内核这样的特权上下文里运行沙箱化的程序[[23]](https://ebpf.io/what-is-ebpf/)。扩展的 BPF 从 Linux 3.18 开始分批加入内核，用《BPF Performance Tools》书里的工具至少需要 Linux 4.9[[24]](https://www.brendangregg.com/bpf-performance-tools-book.html)。

eBPF 程序是事件驱动的，在内核或应用经过某个挂载点时运行[[23]](https://ebpf.io/what-is-ebpf/)。预定义的挂载点包括系统调用、函数入口和出口、内核跟踪点、网络事件等[[23]](https://ebpf.io/what-is-ebpf/)；没有合适的预定义挂载点时，可以用内核探针（kprobe）或用户探针（uprobe），几乎在内核或用户程序的任何位置挂上 eBPF 程序[[23]](https://ebpf.io/what-is-ebpf/)。程序之间、程序和用户空间之间，用 map 共享收集到的信息、保存状态[[23]](https://ebpf.io/what-is-ebpf/)。

对可观测来说（推论），网络连接和系统调用这类内核边界数据可以不改应用代码、不重启应用就拿到，且对各语言一视同仁；但用户态函数延迟和调用栈解析仍受语言运行时差异影响。

### 5.2 安全模型

在内核里运行别人写的程序，安全是第一个问题。eBPF 的回答是几层限制：

| 层 | 做什么 | 出处 |
|---|---|---|
| 权限 | 除非启用了非特权 eBPF，加载程序的进程必须是 root 或者有 CAP_BPF 能力 | [[23]](https://ebpf.io/what-is-ebpf/) |
| 验证器 | 即使进程有权加载，所有程序仍要通过验证器 | [[23]](https://ebpf.io/what-is-ebpf/) |
| 受限的调用 | 不能调用任意内核函数，只能调用内核提供的、稳定的辅助函数 | [[23]](https://ebpf.io/what-is-ebpf/) |
| 内存保护 | 程序加载后所在的内核内存被设为只读 | [[23]](https://ebpf.io/what-is-ebpf/) |
| JIT | 字节码被即时编译成机器指令，以接近原生的速度执行 | [[23]](https://ebpf.io/what-is-ebpf/) |

验证器是核心：它检查程序会运行结束、不越界访问内存、复杂度有限，验证失败的程序不会被加载（ebpf.io 的说明[[23]](https://ebpf.io/what-is-ebpf/)）。这让 eBPF 和传统的内核模块不同：一个写错的内核模块可以让整台机器崩溃，一个写错的 eBPF 程序通常在加载时就被拒绝（推论）。

### 5.3 安全模型没有覆盖的部分

验证器保证的是程序不会弄坏内核，不保证程序的开销可以接受（推论）。一个挂在高频事件上的程序，每次事件都执行，单次开销再小，乘上事件的频率，也可能是明显的 CPU 消耗。

权限也要写进度量表（推论）。拿到加载追踪和网络 eBPF 探针所需权限的进程，能看到节点上所有进程的系统调用和网络流量。给可观测代理 root，或给它 CAP_BPF 搭配 CAP_PERFMON、CAP_NET_ADMIN 等能力，就给了它整个节点的可见性；它本身的供应链、升级和访问控制，要和节点上最敏感的组件同等对待。

![eBPF 的安全模型：权限、验证器、受限调用、只读内存层层把关](assets/21-cloud-native-observability/fig-06.svg)

安全模型让 eBPF 可以进生产，下一个问题是它在生产里能看到什么、看不到什么。

## 第 6 章 · eBPF 换来的覆盖和它的边界

### 6.1 网络、应用和剖析

eBPF 在可观测上的用法，大致有三类：

- **网络**。Cilium 的基础就是 eBPF，它在 Linux 内核里动态插入安全可见性和控制逻辑[[25]](https://docs.cilium.io/en/stable/overview/intro/)，可见性和策略基于服务、Pod、容器的身份，而不是传统系统里的 IP 地址[[25]](https://docs.cilium.io/en/stable/overview/intro/)。
- **应用自动插桩**。Grafana Beyla 用 eBPF 自动给应用插桩[[26]](https://grafana.com/docs/beyla/latest/)；2025 年，Grafana Labs 把 Beyla 捐给了 OpenTelemetry 项目，成为 OpenTelemetry eBPF Instrumentation（OBI）[[26]](https://grafana.com/docs/beyla/latest/)。
- **持续剖析**。OpenTelemetry 提供了一个基于 eBPF 的 Linux 剖析代理，大多数语言不改代码就能剖析[[2]](https://opentelemetry.io/docs/concepts/signals/profiles/)。Parca 聚焦采样式剖析，因为它开销很低，可以在生产里一直开着[[27]](https://www.parca.dev/docs/overview/)。

Profiles 和其他信号关联起来才最有用。OpenTelemetry 的文档举了两个例子：从链路里一个慢的 span，跳到对应的剖析，找到造成延迟的代码[[2]](https://opentelemetry.io/docs/concepts/signals/profiles/)；从一条内存溢出的日志，找到造成内存压力的代码路径[[2]](https://opentelemetry.io/docs/concepts/signals/profiles/)。采样式剖析的做法是周期性地中断程序，例如用定时器中断，记录当前的调用栈[[2]](https://opentelemetry.io/docs/concepts/signals/profiles/)。

### 6.2 开销分三级

Brendan Gregg 把性能工具的开销大致分成三级：计数（事件发生时给一个整数加一）、采样（从一部分事件中收集细节，例如指令指针或调用栈）、追踪（记录每一个事件），开销依次上升[[28]](https://www.brendangregg.com/perf.html)。他讲火焰图的来历时说过，函数级的追踪开销太高，会干扰被测的系统[[29]](https://www.brendangregg.com/flamegraphs.html)；要真正降低开销、生成更高级的汇总，就写 BPF 程序交给 perf 执行[[28]](https://www.brendangregg.com/perf.html)，在内核里做汇总，只把结果交给用户空间。

这三级对应三种用法（推论）：

| 级别 | 适合一直开着吗 | 例子 |
|---|---|---|
| 计数 | 适合 | 每个连接的字节数、每种系统调用的次数 |
| 采样 | 适合，按频率控制开销 | 持续剖析 |
| 追踪 | 不适合，只在排查时短时间打开 | 记录每次 I/O 的延迟 |

每个 eBPF 程序要标明它属于哪一级、挂在什么事件上、事件的频率大约多少（建议）。

### 6.3 eBPF 看不到什么

eBPF 看到的是内核和进程边界上发生的事。有几样东西它看不到，或者要付出额外的代价才能看到（推论）：

1. **业务语义**。eBPF 看到一个 HTTP 请求花了多长时间，但不知道这是哪个用户的哪笔订单。SRE-17 讲的按用户算的可用性，仍然要应用自己打标签。
2. **加密的内容**。流量在网络层是加密的，要看请求内容，只能挂到加密库的用户态函数上，这依赖具体的库和版本。
3. **跨进程的因果**。一个请求在进程里经过线程池、消息队列再出去，eBPF 不一定能把进来的请求和出去的调用对上，链路的上下文传播仍然要靠第 1 章的 traceparent。
4. **运行环境的限制**。Beyla 要求 amd64 或 arm64 的 Linux 主机、满足要求的内核，以及 root 权限或一组特定的 Linux 能力[[30]](https://grafana.com/docs/beyla/latest/setup/standalone/)。托管的节点或无服务器的容器，往往不给这些权限。

所以 eBPF 和 OpenTelemetry 的插桩是互补的：eBPF 给出不改代码就能拿到的覆盖，用来发现「哪里慢」；应用插桩给出业务语义和跨进程的因果，用来回答「慢的是谁、为什么」。

![eBPF 的覆盖与边界：看得到内核和网络，看不到业务语义](assets/21-cloud-native-observability/fig-07.svg)

信号多了、覆盖全了，账单也跟着来了。

## 第 7 章 · 可观测的成本是三个数相乘

### 7.1 指标：保留期 × 样本速率 × 每样本字节

Prometheus 的存储文档给了一个粗略的容量估算式[[7]](https://prometheus.io/docs/prometheus/latest/storage/)：

$$
\text{needed\_disk\_space} = \text{retention\_time\_seconds} \times \text{ingested\_samples\_per\_second} \times \text{bytes\_per\_sample}
$$

其中每个样本平均只占 1 到 2 个字节[[7]](https://prometheus.io/docs/prometheus/latest/storage/)。没有设置保留时长或保留大小时，默认保留 15 天[[7]](https://prometheus.io/docs/prometheus/latest/storage/)；全局默认的抓取间隔是 1 分钟[[31]](https://prometheus.io/docs/prometheus/latest/configuration/configuration/)。

每秒摄入的样本数等于活跃序列数除以抓取间隔。用 100 万条活跃序列、保留 15 天算两种抓取间隔（本文推算）：

| 抓取间隔 | 每秒样本数 | 15 天所需磁盘 |
|---|---|---|
| 1 分钟（默认） | 16,667 | 21.6 到 43.2 GB |
| 15 秒 | 66,667 | 86.4 到 172.8 GB |

抓取间隔从 1 分钟缩到 15 秒，磁盘翻 4 倍。这只是单副本的本地磁盘；高可用通常要两套 Prometheus 抓同样的目标，远端存储还有自己的副本和索引（推论）。

### 7.2 序列数是标签值的乘积

三个数里最容易失控的是序列数。SRE-05 第 3 章讲过，序列数是各个标签取值数的乘积。Prometheus 的命名实践明确说，不要用标签存高基数的维度，例如用户 ID、邮箱地址或其他没有上界的值[[32]](https://prometheus.io/docs/practices/naming/)。

一个示意的算例（本文推算）：一个请求计数指标带 pod（200 个）、状态码（10 种）、路径（50 条）三个标签，是 200 × 10 × 50 = 100,000 条序列；再加一个用户 ID（10,000 个），就是 10 亿条。前面那张表的 100 万条序列，只要一个指标多加一个错误的标签就能超过。

### 7.3 同一个标签，在不同后端的成本不同

日志后端的规则不一样。Loki 里每个唯一的标签值都会创建一个新的流，造成「基数爆炸」，降低摄入和查询的性能[[33]](https://grafana.com/docs/loki/latest/)；标签的设计直接影响查询性能和存储成本[[33]](https://grafana.com/docs/loki/latest/)。Loki 的文档列出不该做成标签的高基数值：pod、实例 ID、请求 ID、用户 ID、trace ID、HTTP 状态码、IP 地址[[33]](https://grafana.com/docs/loki/latest/)。Loki 3.0 引入的结构化元数据，可以给日志条目附加键值对而不创建新的流[[33]](https://grafana.com/docs/loki/latest/)。

对照两边（推论）：pod 和状态码在 Prometheus 里是常规的标签，在 Loki 的文档里是不该用的标签。同一个维度，在一个后端是正常的切法，在另一个后端是成本问题。所以「哪些维度做成标签」不能全组织一条规则，要按后端分开写，度量表按后端记序列数或流数。

### 7.4 管道也有吞吐上限

数据还要从采集端送到远端存储。Prometheus 的 remote_write 有几个默认值：最大分片数（并发度）50，每次发送最多 2,000 个样本（主编按原文核对）[[31]](https://prometheus.io/docs/prometheus/latest/configuration/configuration/)。一个分片一次只发一批，所以吞吐上限大约是 50 × 2,000 ÷ 单次请求的耗时（本文推算）：

| 单次请求耗时 | 吞吐上限 |
|---|---|
| 0.1 秒 | 每秒 100 万个样本 |
| 1 秒 | 每秒 10 万个样本 |

7.1 节 15 秒抓取间隔的 66,667 个样本每秒，在远端存储变慢到每次请求 1 秒时，就用掉了上限的 66.7%。远端存储一慢，管道的余量很快就没了，排队的样本先堆在本地，再被丢弃（推论）。管道的余量要和远端存储的延迟一起看，表上记水位而不是只记配置。

![指标的存储是三个数相乘：抓取间隔从 1 分钟缩到 15 秒，磁盘翻 4 倍](assets/21-cloud-native-observability/fig-08.svg)

存储成本按序列数、抓取间隔和保留期相乘，管道的吞吐按分片数和远端延迟封顶。成本算清楚了，下一步是决定在哪里省。

## 第 8 章 · 省钱的旋钮：采样、聚合、保留

### 8.1 采样是最有效的旋钮

OpenTelemetry 的文档说，采样是降低可观测成本最有效的办法之一，而且不会失去可见性[[5]](https://opentelemetry.io/docs/concepts/sampling/)。依据是代表性原理：一个较小的样本可以准确地代表一个较大的总体[[5]](https://opentelemetry.io/docs/concepts/sampling/)。对高流量系统，1% 甚至更低的采样率，常常就能很准确地代表另外 99% 的数据[[5]](https://opentelemetry.io/docs/concepts/sampling/)。SRE-05 第 7 章引过 Dapper 的经验：采样率低到 1/1024，高流量服务的链路数据仍然够用[[9]](https://research.google.com/archive/papers/dapper-2010-1.pdf)。

采样还降低了被观测系统的开销。Dapper 的论文测了不同采样率对一个 Web 搜索集群的影响：全采样时延迟增加 16.3%，1/2 时 9.40%，1/16 时 2.12%，到 1/1024 时延迟的变化是 -0.20%，已经在测量噪声以内[[9]](https://research.google.com/archive/papers/dapper-2010-1.pdf)。这组数是 2010 年的 Dapper 实现，现在的 SDK 不一样，但方向可以参考（推论）：全量采集的代价不只在存储，也在应用本身。

采样有一个代价要写进度量表（推论）：采样以后，低频的事件可能一条都没留下。SRE-17 讲的按用户算的可用性、少数用户的错误，在 1% 的采样里可能看不见。这正是尾部采样存在的理由：按错误和延迟挑出来的链路，不受采样率的影响。

### 8.2 四个旋钮各自省什么、丢什么

| 旋钮 | 省什么 | 丢什么 | 适用的信号 |
|---|---|---|---|
| 采样 | 链路的存储和传输，应用侧开销 | 低频事件的个例 | 链路、剖析 |
| 聚合 | 序列数和查询成本 | 被聚合掉的维度 | 指标 |
| 保留分层 | 长期存储 | 旧数据的精度或可查性 | 全部 |
| 降低精度 | 样本数（抓取间隔加长） | 短于间隔的尖峰 | 指标 |

几条建议（建议）：

1. **先砍不用的**。没有任何仪表盘、告警、SLO 引用的指标和标签，最先删。
2. **告警和 SLO 用的数据不采样、不降精度**。SRE-06 的燃烧率告警和 SRE-17 的 SLI，要的是准确的计数，用聚合后的指标，不用采样后的链路去算。
3. **个例靠尾部采样留下**。错误和慢请求的链路全留，健康请求按比例采。
4. **保留期按用途分层**。排障要的是最近几天的明细，容量规划和季度复盘要的是长期的聚合，两者分开存。

![省钱的四个旋钮：采样、聚合、保留分层、降低精度，各自丢掉的东西不同](assets/21-cloud-native-observability/fig-09.svg)

每个旋钮丢掉的东西不同，告警和 SLO 用的数据不进可砍的名单。成本可控了，还有一个问题没有回答：观测管道本身坏了怎么办。

## 第 9 章 · 观测系统也会坏

### 9.1 【公开事故】AWS 2021：监控和故障在同一个网络上

AWS 2021 年 12 月 us-east-1 的事故报告里有一段关于监控的描述。AWS 用一个内部网络承载一些基础服务，包括监控、内部 DNS、鉴权服务和部分 EC2 控制面[[8]](https://aws.amazon.com/message/12721/)。事故中，这个内部网络发生了拥塞；拥塞立即影响了内部运维团队的实时监控数据，削弱了他们找到拥塞来源并解决问题的能力[[8]](https://aws.amazon.com/message/12721/)。报告还说，监控数据对运维团队仍然不可见，他们只能在可见性降低的情况下继续处理[[8]](https://aws.amazon.com/message/12721/)。

SRE-03 讲过相关故障：两样东西共享一个故障域，就会一起坏。这里的两样东西，是被观测的系统和观测系统（推论）。监控走的网络，正是出问题的网络，所以最需要监控的时候，监控不在。

### 9.2 【公开事故】Cloudflare 2025：观测系统加重了故障

Cloudflare 2025 年 11 月 18 日的事故报告里，有一个细节和 SRE-09 关心的变更无关，和本篇有关：故障期间延迟升高的一个原因，是调试和可观测系统消耗了大量 CPU，它们会自动给未捕获的错误补充额外的调试信息[[34]](https://blog.cloudflare.com/18-november-2025-outage/)。

平时给错误补充调试信息是好事；错误一多，每个错误都要多做一份工作，观测本身就成了额外的负载（推论）。这和 SRE-15 讲的重试放大是同一类问题：一个和错误数成正比的开销，在错误最多的时候最大。

### 9.3 观测系统怎样避开被观测系统的故障域

Monarch 的论文描述了另一种做法：它在区域内摄入和存储监控数据，以获得更高的可靠性和可扩展性，再用一个全局的查询联邦层呈现地理上分布的数据的全局视图[[35]](https://www.vldb.org/pvldb/vol13/p3181-adams.pdf)。区域化的意思是，一个区域出事，其他区域的监控照常；全局视图坏了，各区域内的查询仍然可用（推论）。

由这三个例子可以列出几条（建议）：

| 问题 | 做法 |
|---|---|
| 监控和被监控系统共享网络、集群或区域 | 至少有一路监控（例如黑盒探测）走另一个故障域 |
| 观测的开销随错误数增长 | 错误的调试信息、日志和链路有速率上限，超出的只计数 |
| 全局的观测系统是单点 | 按区域存储，全局只做查询联邦 |
| 托管的观测服务也会坏 | SRE-18 第 10 章的 Datadog 事故里，坏的正是一家观测服务商；关键告警要有一条不依赖同一家服务商的备用路径 |
| 观测管道坏了没人知道 | 管道自己有 SLO：数据新鲜度、丢弃率、Collector 的水位，告警走另一条路 |

最后一行是 SRE-05 第 10 章「数据新鲜度」的延伸：新鲜度不只是告警延迟的一部分，也是观测系统自己的 SLI。

![观测系统的故障域：监控走的路正是出事的路，最需要时就看不见](assets/21-cloud-native-observability/fig-10.svg)

观测系统和被观测系统共享故障域，最需要看的时候就一起看不见。标准、管道、eBPF、成本和观测系统自己的可靠性，都要落到度量表上。

## 第 10 章 · 把可观测列成一张度量表

### 10.1 度量表上多出的三组列

SRE-17 第 11 章把度量本身列成过一张表：口径、粒度、在哪里量。云原生的可观测把度量变成了一个系统，表上要多三组列（建议）：

1. **每种信号的采样和保留**：采了多少、留多久、按什么规则丢。
2. **管道的容量和失败模式**：每一层的水位、满了以后是丢弃还是阻塞。
3. **故障域**：观测系统和被观测系统是否共享网络、集群、区域或服务商。

按「信号 × 管道层」一行记下：

| 列 | 写什么 | 出自 |
|---|---|---|
| 标准 | 信号在所用语言里的稳定性；是否用语义约定的名字 | 第 1 章 |
| 上下文传播 | 每一跳是否按规范传播 traceparent 和 tracestate（透传节点原样转发，参与节点保留 trace-id 并更新 parent-id） | 第 1 章 |
| 管道部署 | 节点层、集中层各几个实例，分布在哪些故障域 | 第 2 章 |
| 回压 | 应用侧导出器满了丢弃还是阻塞；丢弃计数 | 第 2 章 |
| 尾部采样容量 | decision_wait、num_traces、实例数；按 traceID 路由；当前水位 | 第 3 章 |
| Kubernetes 信号 | metrics-server、kube-state-metrics、控制面 SLI、外部探测各有没有 | 第 4 章 |
| eBPF 程序 | 每个程序的开销级别、挂载的事件、所需权限 | 第 5–6 章 |
| 存储 | 序列数（或流数）、抓取间隔、保留期，三者相乘的结果 | 第 7 章 |
| 远端写入 | 分片数、单次样本数、远端延迟、水位 | 第 7 章 |
| 采样和保留规则 | 每种信号的采样率、保留期分层；告警和 SLO 用的数据是否全量 | 第 8 章 |
| 故障域独立 | 是否有一路监控走另一个故障域；托管服务商坏了的备用路径 | 第 9 章 |
| 管道自己的 SLO | 数据新鲜度、丢弃率、Collector 水位 | 第 9 章 |

### 10.2 【示意】一张度量表

下面是一个虚构环境的几行（全部为示意数字，读法来自前文的默认值和算例）：

| 项 | 表上的值 | 读法 |
|---|---|---|
| 尾部采样层 | 3 个实例，默认参数，4,000 条链路每秒 | 容量 3 × 1,667 ≈ 5,000 条每秒，水位 80%；扩缩容会打乱 traceID 归属，提前扩好 |
| 指标存储 | 100 万条序列，15 秒抓取，保留 15 天 | 单副本 86.4 到 172.8 GB；改成 1 分钟抓取降到四分之一 |
| 远端写入 | 默认 50 分片、每次 2,000 个样本，远端延迟 1 秒 | 上限 10 万个样本每秒，需要 66,667 个，水位 66.7% |
| 新增标签 | 有人提议给请求计数加用户 ID | 序列数从 10 万到 10 亿，拒绝；放进链路属性或日志的结构化元数据 |
| 日志标签 | pod 做了 Loki 的标签 | 按 Loki 的建议移出标签 |
| eBPF | 一个网络计数程序常开，一个 I/O 追踪程序也常开 | 追踪级的程序改成排查时短时间打开 |
| 故障域 | 监控和业务在同一个集群、同一个区域 | 加一路从另一个区域发起的黑盒探测，告警走另一条路 |

这张表的风险，大部分在出事之前就能从配置和水位里读出来（推论）。和 SRE-18 的控制器度量表、SRE-20 的代码化度量表一样，可观测的度量表也是先查默认值，再算一遍乘法。

![可观测的度量表：采样和保留、管道容量、故障域独立各占一组列](assets/21-cloud-native-observability/fig-11.svg)

### 10.3 观测的成本也是差距的一种

可观测的账单通常不进 SRE 的度量表，它进的是财务的成本报表（推论）。这样分开记有一个后果：成本涨了，处理方式往往是统一砍采样率或保留期，砍的可能正是告警和 SLO 依赖的那部分数据。

所以要把每份数据的用途写清楚（建议）：哪些数据喂告警和 SLO，哪些用于排障，哪些只用于容量规划。砍成本时，从没有用途的开始，再到只用于容量规划的，最后才动排障的明细；喂告警和 SLO 的数据不进可砍的名单。下一篇 SRE-22 讲 FinOps，可观测是云账单里的一项，用同样的办法记。

用途写清楚了，砍成本和保可靠性就能放在同一张表上取舍。

## 第 11 章 · 反模式与边界

### 11.1 反模式

| 反模式 | 现象 | 原因 | 改法 |
|---|---|---|---|
| 只看「用了 OpenTelemetry」 | 某种信号在某个语言里行为随版本变化 | 稳定性按信号、按语言分 | 查状态页，指标 SDK 升级前回归（第 1 章） |
| 中间件丢掉 traceparent 或违规重置 trace-id | 链路在网关之后断开 | 规范传播不是所有中间件的默认行为 | 透传节点原样转发，参与节点按规范更新 parent-id（第 1 章） |
| 应用侧导出器同步阻塞 | 后端一慢，应用跟着变慢 | 观测的回压传到了业务 | 异步、有界队列、满了丢弃并计数（第 2 章） |
| 只部署一个集中的 Collector | 它一坏，所有服务的数据都断 | 管道成了单点 | 两层部署，集中层多实例跨故障域（第 2 章） |
| 尾部采样不算容量 | 错误链路在做出决策之前被挤掉 | 缓冲区按 num_traces ÷ decision_wait 算上限 | 算实例数，先头部采样再尾部采样（第 3 章） |
| 多个尾部采样实例前没有按 traceID 路由 | 每个实例只看到半条链路 | 决策需要完整的链路 | 负载均衡导出器按 traceID 路由（第 3 章） |
| 扩容只看 Pod 启动 | 新 Pod 很久才接上流量 | 控制面 SLO 不含拉镜像和应用启动 | 度量表分段记扩容时间（第 4 章） |
| 追踪级的 eBPF 程序常开 | 节点 CPU 莫名上涨 | 每次事件都执行 | 常开的只用计数和采样（第 6 章） |
| 指望 eBPF 给出业务语义 | 知道慢，不知道慢的是谁 | 内核看不到业务 | 和应用插桩一起用（第 6 章） |
| 随手加标签 | 存储账单成倍上涨 | 序列数是标签值的乘积 | 新标签要评审基数（第 7 章） |
| 不同后端用同一套标签规则 | 日志后端的流数失控 | Loki 和 Prometheus 对标签的成本不同 | 按后端写标签规则（第 7 章） |
| 统一砍采样率省钱 | 告警和 SLO 的数据变少 | 不知道哪份数据喂告警 | 表上写用途，按用途砍（第 8、10 章） |
| 监控和业务共享故障域 | 出事时监控一起看不见 | 相关故障 | 至少一路监控在另一个故障域（第 9 章） |
| 错误越多，观测开销越大 | 故障中观测系统加重负载 | 开销和错误数成正比 | 调试信息和日志有速率上限（第 9 章） |

### 11.2 边界

- **默认值会变**。OpenTelemetry、Collector 处理器、Prometheus 和 Loki 的默认值，核对于 2026 年 11 月的文档；尾部采样处理器属于 contrib 仓库，参数变化较快，用到时查自己的版本。
- **容量推算是稳态的**。1,667 条每秒的上限假定链路均匀到达、每条都等满 decision_wait；流量突发时实际的上限更低。
- **存储推算只算本地单副本**。高可用、远端存储的副本和索引、查询的开销都没有算。
- **Dapper 的开销数据是 2010 年的**。现在的 SDK 和硬件不同，本文只用它说明方向。
- **事故只用了公开报告里写明的内容**。AWS 2021 和 Cloudflare 2025 的报告本身是讲别的问题的，本文只取和观测相关的段落。
- **本篇没有讲后端选型和商业服务的计费方式**。各家的计费单位不同，本篇只讲三个数相乘这个共同的结构。

这些边界之内，前面各章的做法可以排成一张清单，给一套可观测管道逐项检查。

## 第 12 章 · Runbook：评审一套云原生可观测管道

按下面的顺序过一遍，每一项写下结果和日期。

### 12.1 标准和插桩

- [ ] **信号的稳定性已查**：判定：表上每种信号写明在所用语言里的稳定性；Profiles 不进告警路径。
- [ ] **上下文贯通**：判定：抽一条跨网关、跨网格、跨消息队列的请求，链路在每一跳都连着；透传中间件原样转发 traceparent 和 tracestate，参与追踪的节点保留 trace-id 并按规范更新 parent-id。
- [ ] **名字统一**：判定：跨服务的 SLI 查询用的是语义约定的属性名，不需要逐个服务改写。

### 12.2 管道

- [ ] **部署有两层**：判定：节点层就近接收；集中层多实例、跨故障域。
- [ ] **回压不进业务**：判定：应用侧导出器异步、有界队列、满了丢弃；丢弃数有指标。
- [ ] **尾部采样算过容量**：判定：实例数 ≥ 链路速率 ÷（num_traces ÷ decision_wait），并留余量；水位写进度量表。
- [ ] **按 traceID 路由**：判定：多个尾部采样实例前有按 traceID 路由的一层；扩缩容有计划。
- [ ] **配置受评审**：判定：Collector 的配置和 SRE-20 的代码一样走评审和逐级发布。

### 12.3 Kubernetes 和 eBPF

- [ ] **四类信号齐全**：判定：资源用量、对象状态、控制面 SLI、外部探测都有；外部探测从集群外发起。
- [ ] **控制面 SLO 写进度量表**：判定：API 调用延迟和 Pod 启动延迟按 SIG Scalability 的口径记；扩容时间另外加上拉镜像和应用启动。
- [ ] **eBPF 程序有清单**：判定：每个程序写明开销级别、挂载的事件和所需权限；追踪级的不常开。
- [ ] **eBPF 代理按敏感组件管**：判定：它的权限、升级和供应链有专人负责。

### 12.4 成本

- [ ] **三个数算过**：判定：每个后端的序列数（或流数）、抓取间隔（或采样率）、保留期写在表上，乘积和实际用量对得上。
- [ ] **新标签要评审**：判定：新增标签前估算基数；用户 ID、请求 ID 这类无上界的值不做标签。
- [ ] **远端写入有余量**：判定：按远端延迟算过吞吐上限，水位写进度量表。
- [ ] **数据按用途分**：判定：喂告警和 SLO 的数据全量、不降精度；砍成本有顺序。

### 12.5 观测系统自己的可靠性

- [ ] **故障域独立**：判定：至少一路监控和告警不经过被监控系统的网络、集群和区域。
- [ ] **托管服务有备用路径**：判定：关键告警在观测服务商不可用时仍能送达。
- [ ] **观测开销有上限**：判定：错误的调试信息、日志和链路有速率上限。
- [ ] **管道有 SLO**：判定：数据新鲜度、丢弃率、Collector 水位有 SLO 和告警，告警走另一条路。

清单跑完，现状从哪里来、花多少钱、什么时候会看不见，都写清楚了。下一篇讲被观测的那片基础设施本身也会坏：公有云的事故，多区域和多云的取舍，以及云账单。

## 延伸阅读

- 📎 [SRE-03｜地基｜可用性的乘法、冗余的加法：故障域、相关故障与爆炸半径](./03-failure-domains.md)：观测系统和被观测系统的相关故障
- 📎 [SRE-05｜地基｜可观测性：指标、日志、链路、事件各回答什么问题](./05-observability.md)：信号选择、基数、头尾采样的概念、数据新鲜度
- 📎 [SRE-06｜地基｜告警与值班：燃烧率告警、降噪与可持续 on-call](./06-alerting-oncall.md)：告警用的数据为什么不能采样
- 📎 [SRE-17｜韧性｜可靠性度量：目标、现状、差距，口径与粒度](./17-reliability-metrics.md)：给度量本身记账
- 📎 [SRE-18｜云原生｜Kubernetes 时代的 SRE：控制循环、声明式与工作负载生命周期](./18-kubernetes-sre.md)：HPA 和控制面，Datadog 2023 事故
- 📎 [SRE-19｜云原生｜流量治理下沉：服务网格、网关与 Gateway API](./19-traffic-mesh-gateway.md)：网关和 sidecar 在上下文传播的路上
- 📎 [SRE-20｜云原生｜一切即代码：IaC、GitOps、策略即代码与平台工程](./20-everything-as-code.md)：Collector 配置也是期望状态
- 📎 [SRE-22｜云原生｜云也会坏：公有云事故、多区域与多云的取舍、FinOps](./22-cloud-also-fails.md)：可观测是云账单里的一项

## 已知局限与修订记录

1. **默认值有版本**：工具的默认值核对于 2026 年 11 月的文档。
2. **推算是稳态的**：尾部采样和远端写入的上限没有考虑突发流量。
3. **事故只用了公开报告**：AWS 2021 和 Cloudflare 2025 只取报告中和观测相关的段落。
4. **没有覆盖的部分**：没有讨论后端选型、商业计费、多集群的可观测拓扑和安全审计日志。

修订记录：2026-11-29 初版。

## 参考文献

按正文首次引用顺序编号，资料核对于 2026 年 11 月。

[1] OpenTelemetry. Specification Status Summary. opentelemetry.io, 2025 [https://opentelemetry.io/docs/specs/status/](https://opentelemetry.io/docs/specs/status/)

[2] OpenTelemetry 文档 Profiles [https://opentelemetry.io/docs/concepts/signals/profiles/](https://opentelemetry.io/docs/concepts/signals/profiles/)

[3] OpenTelemetry. Context propagation. opentelemetry.io, 2026 [https://opentelemetry.io/docs/concepts/context-propagation/](https://opentelemetry.io/docs/concepts/context-propagation/)

[4] OpenTelemetry. Collector. opentelemetry.io, 2025 [https://opentelemetry.io/docs/collector/](https://opentelemetry.io/docs/collector/)

[5] OpenTelemetry. Sampling. opentelemetry.io, 2025 [https://opentelemetry.io/docs/concepts/sampling/](https://opentelemetry.io/docs/concepts/sampling/)

[6] OpenTelemetry. Tail Sampling Processor. github.com/open-telemetry/opentelemetry-collector-contrib (2026) [https://raw.githubusercontent.com/open-telemetry/opentelemetry-collector-contrib/main/processor/tailsamplingprocessor/README.md](https://raw.githubusercontent.com/open-telemetry/opentelemetry-collector-contrib/main/processor/tailsamplingprocessor/README.md)

[7] Prometheus Project. Storage. prometheus.io (2026) [https://prometheus.io/docs/prometheus/latest/storage/](https://prometheus.io/docs/prometheus/latest/storage/)

[8] AWS, Summary of the AWS Service Event in the Northern Virginia (US-EAST-1) Region (2021) [https://aws.amazon.com/message/12721/](https://aws.amazon.com/message/12721/)

[9] Sigelman, Barroso et al. Dapper, a Large-Scale Distributed Systems Tracing Infrastructure. Google Technical Report (2010) [https://research.google.com/archive/papers/dapper-2010-1.pdf](https://research.google.com/archive/papers/dapper-2010-1.pdf)

[10] OpenTelemetry. Instrumentation. opentelemetry.io, 2026 [https://opentelemetry.io/docs/concepts/instrumentation/](https://opentelemetry.io/docs/concepts/instrumentation/)

[11] OpenTelemetry. OTLP Specification. opentelemetry.io (2026) [https://opentelemetry.io/docs/specs/otlp/](https://opentelemetry.io/docs/specs/otlp/)

[12] W3C. Trace Context Recommendation. w3.org, 2021 [https://www.w3.org/TR/trace-context/](https://www.w3.org/TR/trace-context/)

[13] OpenTelemetry. Semantic conventions. opentelemetry.io, 2026 [https://opentelemetry.io/docs/specs/semconv/](https://opentelemetry.io/docs/specs/semconv/)

[14] OpenTelemetry. Collector Architecture. opentelemetry.io (2026) [https://opentelemetry.io/docs/collector/architecture/](https://opentelemetry.io/docs/collector/architecture/)

[15] OpenTelemetry. Collector Configuration. opentelemetry.io (2026) [https://opentelemetry.io/docs/collector/configuration/](https://opentelemetry.io/docs/collector/configuration/)

[16] OpenTelemetry. Batch Processor README. github.com/open-telemetry/opentelemetry-collector (2026) [https://raw.githubusercontent.com/open-telemetry/opentelemetry-collector/main/processor/batchprocessor/README.md](https://raw.githubusercontent.com/open-telemetry/opentelemetry-collector/main/processor/batchprocessor/README.md)

[17] OpenTelemetry. Load Balancing Exporter. GitHub raw, 2026 [https://raw.githubusercontent.com/open-telemetry/opentelemetry-collector-contrib/main/exporter/loadbalancingexporter/README.md](https://raw.githubusercontent.com/open-telemetry/opentelemetry-collector-contrib/main/exporter/loadbalancingexporter/README.md)

[18] Kubernetes. Resource Metrics Pipeline. kubernetes.io (2026) [https://kubernetes.io/docs/tasks/debug-application-cluster/resource-metrics-pipeline/](https://kubernetes.io/docs/tasks/debug-application-cluster/resource-metrics-pipeline/)

[19] Kubernetes. kube-state-metrics. github.com/kubernetes/kube-state-metrics (2026) [https://raw.githubusercontent.com/kubernetes/kube-state-metrics/main/README.md](https://raw.githubusercontent.com/kubernetes/kube-state-metrics/main/README.md)

[20] Kubernetes. SIG Scalability SLOs. github.com/kubernetes/community (2026) [https://raw.githubusercontent.com/kubernetes/community/master/sig-scalability/slos/slos.md](https://raw.githubusercontent.com/kubernetes/community/master/sig-scalability/slos/slos.md)

[21] Prometheus. Blackbox Exporter README. github.com/prometheus/blackbox_exporter (2026) [https://raw.githubusercontent.com/prometheus/blackbox_exporter/master/README.md](https://raw.githubusercontent.com/prometheus/blackbox_exporter/master/README.md)

[22] Kubernetes. Horizontal Pod Autoscaler. kubernetes.io (2026) [https://kubernetes.io/docs/tasks/run-application/horizontal-pod-autoscale/](https://kubernetes.io/docs/tasks/run-application/horizontal-pod-autoscale/)

[23] eBPF. What is eBPF. ebpf.io, 2026 [https://ebpf.io/what-is-ebpf/](https://ebpf.io/what-is-ebpf/)

[24] Brendan Gregg. BPF Performance Tools (Book). brendangregg.com, 2019 [https://www.brendangregg.com/bpf-performance-tools-book.html](https://www.brendangregg.com/bpf-performance-tools-book.html)

[25] Cilium. Introduction to Cilium & Hubble. docs.cilium.io, 2026 [https://docs.cilium.io/en/stable/overview/intro/](https://docs.cilium.io/en/stable/overview/intro/)

[26] Grafana. Beyla Documentation. grafana.com (2026) [https://grafana.com/docs/beyla/latest/](https://grafana.com/docs/beyla/latest/)

[27] Parca. Overview. www.parca.dev, 2025 [https://www.parca.dev/docs/overview/](https://www.parca.dev/docs/overview/)

[28] Brendan Gregg. Linux perf Examples. brendangregg.com (2026) [https://www.brendangregg.com/perf.html](https://www.brendangregg.com/perf.html)

[29] Brendan Gregg. Flame Graphs. www.brendangregg.com, 2024 [https://www.brendangregg.com/flamegraphs.html](https://www.brendangregg.com/flamegraphs.html)

[30] Grafana. Run Beyla on a Linux host. grafana.com/docs/beyla, 2026 [https://grafana.com/docs/beyla/latest/setup/standalone/](https://grafana.com/docs/beyla/latest/setup/standalone/)

[31] Prometheus Project. Configuration Reference. prometheus.io (2026) [https://prometheus.io/docs/prometheus/latest/configuration/configuration/](https://prometheus.io/docs/prometheus/latest/configuration/configuration/)

[32] Prometheus Project. Metric and Label Naming Best Practices. prometheus.io (2026) [https://prometheus.io/docs/practices/naming/](https://prometheus.io/docs/practices/naming/)

[33] Grafana. Loki Documentation. grafana.com (2026) [https://grafana.com/docs/loki/latest/](https://grafana.com/docs/loki/latest/)

[34] Cloudflare, Cloudflare outage on November 18, 2025 [https://blog.cloudflare.com/18-november-2025-outage/](https://blog.cloudflare.com/18-november-2025-outage/)

[35] Adams et al. Monarch: Google's Planet-Scale In-Memory Time Series Database. VLDB (2020) [https://www.vldb.org/pvldb/vol13/p3181-adams.pdf](https://www.vldb.org/pvldb/vol13/p3181-adams.pdf)

---

上一篇：[SRE-20｜云原生｜一切即代码：IaC、GitOps、策略即代码与平台工程](./20-everything-as-code.md) · [目录](./README.md) · 下一篇：[SRE-22｜云原生｜云也会坏：公有云事故、多区域与多云的取舍、FinOps](./22-cloud-also-fails.md)
