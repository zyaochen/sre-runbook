# SRE-19｜云原生｜流量治理下沉：服务网格、网关与 Gateway API

> 超时、重试、熔断与灰度在云原生阶段从各语言客户端库下沉进代理与控制面：入口以 Gateway API 按角色分权，服务间由服务网格统一执行重试、熔断、mTLS 与流量拆分。
>
> 下沉换来一处配置、全网一致，但也引入三项新代价：各层重试叠加放大、代理占用 CPU 与内存、以及控制面成为全局共享依赖。文中公开数据核对于 2026 年 11 月。

## 核心结论

- **保护机制从库搬进进程外代理**：Envoy 是独立运行的 C++ 代理，跨语言通用[[1]](https://www.envoyproxy.io/)[[2]](https://www.envoyproxy.io/docs/envoy/latest/intro/what_is_envoy)，内置自动重试、熔断、全局限流、请求影子与离群检测[[2]](https://www.envoyproxy.io/docs/envoy/latest/intro/what_is_envoy)，免改应用代码即可落地 SRE-15 保护机制。
- **入口由 Ingress 转向 Gateway API**：Ingress API 已冻结，Kubernetes 推荐迁移至 Gateway API（2023 年 10 月 v1.0 GA，标准通道保证向后兼容）[[3]](https://kubernetes.io/docs/concepts/services-networking/ingress/)[[4]](https://kubernetes.io/blog/2023/10/31/gateway-api-ga/)；ingress-nginx 于 2025 年 3 月修复 CVSS 9.8 漏洞（CVE-2025-1974）[[5]](https://kubernetes.io/blog/2025/03/24/ingress-nginx-cve-2025-1974/)，并于同年 11 月宣布 2026 年 3 月后停止维护[[6]](https://www.kubernetes.io/blog/2025/11/11/ingress-nginx-retirement/)。
- **各层重试相乘，必须按预算封顶**：应用与网格各重试 3 次，单请求最坏落到下游 16 次（本文推算）；Linkerd 默认按原始请求额外 20% 加每秒 10 次免费重试设预算，才能压住放大倍数[[7]](https://linkerd.io/2.15/tasks/configuring-retries/)。
- **熔断、离群检测与恐慌阈值须协同配置**：离群主机驱逐时长按 `base_ejection_time × 连续驱逐次数` 递增[[8]](https://www.envoyproxy.io/docs/envoy/latest/intro/arch_overview/upstream/outlier)；健康主机低于恐慌阈值（默认 50%）时 Envoy 会忽略健康状态避免级联过载[[9]](https://www.envoyproxy.io/docs/envoy/latest/intro/arch_overview/upstream/load_balancing/panic_threshold)。
- **代理有资源开销，控制面是全局共享依赖**：Istio 1.24 基准下，每千 RPS 单个 sidecar 约耗 0.20 vCPU / 60 MB 内存，ztunnel 约耗 0.06 vCPU / 12 MB[[10]](https://istio.io/latest/docs/ops/deployment/performance-and-scalability/)；合法的语义错误配置会被控制面同步推至所有代理。

本篇承接 SRE-18（工作负载控制循环），聚焦平台层流量治理与新引入的度量项。

![保护机制从库搬进代理：入口网关、服务间代理、控制面](assets/19-traffic-mesh-gateway/fig-01.svg)

## 第 1 章 · 保护机制从库搬进代理

### 1.1 写在库里的保护机制，每种语言要写一遍

将超时、重试、退避、熔断与舱壁写在客户端库时，Java、Go、Python 等多语言栈须各维护一套实现，升级节奏不一，难以确认全网规则一致。Envoy 采用进程外架构，作为自包含的 C++ 分布式代理与应用并排运行，与任意语言应用协作并充当微服务网格的通信总线[[1]](https://www.envoyproxy.io/)[[2]](https://www.envoyproxy.io/docs/envoy/latest/intro/what_is_envoy)。

### 1.2 代理里有什么

Envoy 核心是带可插拔过滤器链的 L3/L4 网络代理，并内置 HTTP L7 过滤器处理缓冲、限流与路由[[2]](https://www.envoyproxy.io/docs/envoy/latest/intro/what_is_envoy)。负载均衡模块直接覆盖自动重试、熔断、外部全局限流、请求影子与离群检测[[2]](https://www.envoyproxy.io/docs/envoy/latest/intro/what_is_envoy)。安全侧支持 TLS 终结与发起、mTLS、SNI、JWT、RBAC 与外部授权，亦可通过 Wasm、Lua、Go、Rust 动态模块或进程外处理器扩展[[1]](https://www.envoyproxy.io/)。

| SRE-15 的保护机制 | 代理里的对应 | 在哪配 |
|---|---|---|
| 超时、单次尝试超时 | 路由的 timeout、per-try timeout | 路由层（第 6 章） |
| 重试与重试预算 | 自动重试、重试预算 | 路由层、集群（第 6 章） |
| 熔断、舱壁 | circuit breaking（连接数、待处理请求数上限） | 集群（第 7 章） |
| 把坏实例摘掉 | 离群检测、主动健康检查 | 集群（第 7 章） |
| 灰度、影子流量 | 按权重拆流量、请求影子 | 路由层（第 5 章） |
| 身份与加密 | mTLS、授权策略 | 网格策略（第 8 章） |

### 1.3 配置从哪来：控制面和 xDS

代理不自行决策路由，而是通过文件系统或向管理服务器查询获取后端主机、集群、HTTP 路由、监听器与加密材料等分层动态配置[[2]](https://www.envoyproxy.io/docs/envoy/latest/intro/what_is_envoy)[[11]](https://www.envoyproxy.io/docs/envoy/latest/api-docs/xds_protocol)。这套发现协议统称 xDS，每类资源独立维护版本[[11]](https://www.envoyproxy.io/docs/envoy/latest/api-docs/xds_protocol)。流量层由此分为三部分：

- **入口网关**：承接集群外流量，由 Ingress 演进至 Gateway API（第 2–4 章）。
- **服务间代理（数据面）**：可按 Pod 部署 sidecar，或按节点部署共享代理（第 9 章）。
- **控制面**：将路由、策略与服务发现状态编译为代理配置，经 xDS 下发（第 10 章）。

### 1.4 下沉带来的三个新代价

一处配置、全网一致的背面是三类新风险：

- **叠加**：应用既有重试超时未关，与网关、网格层相乘放大（第 6 章）。
- **开销**：每次请求多经一到两个代理，产生持续的 CPU 与内存成本（第 9 章）。
- **共享依赖**：控制面成为全局单点，语义错误配置会瞬时同步至所有代理，控制面中断则新变更与证书轮换停滞（第 10 章）。

## 第 2 章 · 入口：Ingress 冻结，Gateway API 接班

### 2.1 Ingress 能做的事和它的边界

Ingress 负责将集群外 HTTP/HTTPS 流量暴露至集群内 Service，提供外部 URL、负载均衡、TLS 终结与基于域名的虚拟主机，但必须由集群内 Ingress 控制器实现才生效[[3]](https://kubernetes.io/docs/concepts/services-networking/ingress/)。它不支持任意端口或非 HTTP 协议[[3]](https://kubernetes.io/docs/concepts/services-networking/ingress/)，对 header 匹配与按权重拆流等需求只能靠各实现私有注解补齐，跨实现迁移成本高；连控制器归属也是先用注解 `kubernetes.io/ingress.class`，后期才补出 `ingressClassName` 字段[[3]](https://kubernetes.io/docs/concepts/services-networking/ingress/)[[12]](https://kubernetes.io/docs/concepts/services-networking/gateway/)。

### 2.2 冻结，不是删除

Ingress API 虽仍具 GA 稳定性保证、暂无删除计划，但已冻结且不再新增特性，Kubernetes 官方推荐使用 Gateway 替代[[3]](https://kubernetes.io/docs/concepts/services-networking/ingress/)。既有 Ingress 不会骤然失效，但真正推动迁移时间表的往往是底层控制器的维护周期（如第 4 章的 ingress-nginx）。

### 2.3 Gateway API 怎么来的

Gateway API 定位为 Ingress 后继者[[12]](https://kubernetes.io/docs/concepts/services-networking/gateway/)，构想源自 2019 年 KubeCon San Diego（2023 年 10 月 31 日 v1.0 博客称“4 年前”），至 v1.0 已汇集超 170 名贡献者[[4]](https://kubernetes.io/blog/2023/10/31/gateway-api-ga/)。v1.0 标准通道提供向后兼容承诺，新特性先在实验通道演进再毕业[[4]](https://kubernetes.io/blog/2023/10/31/gateway-api-ga/)。它以 CRD 形式独立安装，支持最近 5 个 Kubernetes 次要版本（发布时为 1.24+），无须升级集群即可通过 server-side apply 部署（如 v1.7.0）[[4]](https://kubernetes.io/blog/2023/10/31/gateway-api-ga/)[[13]](https://gateway-api.sigs.k8s.io/guides/)，标准通道目标每 4 个月发版一次[[14]](https://gateway-api.sigs.k8s.io/docs/concepts/versioning/)。

### 2.4 Gateway API 多了什么

Gateway API 原生支持 header 匹配与权重拆流[[12]](https://kubernetes.io/docs/concepts/services-networking/gateway/)，并扩展出多种协议路由：HTTPRoute（HTTP 与已终结 HTTPS）、GRPCRoute（gRPC）、TLSRoute（按 SNI 区分 TLS）以及 TCPRoute/UDPRoute（端口直映后端）[[15]](https://gateway-api.sigs.k8s.io/docs/concepts/api-overview/)。

同时，项目建立两级一致性测试（Conformant 与 Partially Conformant）[[16]](https://gateway-api.sigs.k8s.io/implementations/)。主流实现包括 Envoy Gateway（Envoy 子项目）、Istio（网格与网关）、Cilium（1.19 版已通过 v1.4.0 一致性测试）与 NGINX Gateway Fabric（以 NGINX 为数据面）[[16]](https://gateway-api.sigs.k8s.io/implementations/)。换实现前先核对所用特性是否达到 Conformant，即可避免重演 Ingress 时代的注解重写。

![入口的七年：Gateway API 提出、GA，ingress-nginx 的漏洞与退役](assets/19-traffic-mesh-gateway/fig-02.svg)

### 2.5 迁移的顺序

建议按四步渐进迁移（遵循 SRE-09 可灰度、可回滚原则）：

1. **盘点注解**：逐条映射现有 Ingress 注解至 Gateway API 字段或实现扩展，标出无法对齐项。
2. **并行运行**：新 Gateway 挂独立入口地址，与旧 Ingress 共存，用 SRE-13 切流机制按比例迁流。
3. **按路由迁**：逐组迁入 HTTPRoute，每组对照错误率与延迟。
4. **最后摘旧入口**：确认旧入口归零流量后再清理旧 Ingress 与控制器。

## 第 3 章 · 按角色分权：谁能改网关，谁能改路由

### 3.1 三个角色

Gateway API 按三类角色切分资源[[17]](https://gateway-api.sigs.k8s.io/docs/concepts/roles-and-personas/)：

- **基础设施提供方（Ian）**：维护多租户共享集群基础设施[[17]](https://gateway-api.sigs.k8s.io/docs/concepts/roles-and-personas/)，管理描述控制器类别的 GatewayClass（每个 Gateway 关联一个 GatewayClass）[[12]](https://kubernetes.io/docs/concepts/services-networking/gateway/)[[15]](https://gateway-api.sigs.k8s.io/docs/concepts/api-overview/)。
- **集群运维（Chihiro）**：管理集群入口满足多业务需求[[17]](https://gateway-api.sigs.k8s.io/docs/concepts/roles-and-personas/)，维护对应云负载均衡或集群代理实例的 Gateway（端口、监听器与证书）[[12]](https://kubernetes.io/docs/concepts/services-networking/gateway/)[[15]](https://gateway-api.sigs.k8s.io/docs/concepts/api-overview/)。
- **应用开发者（Ana）**：创建与管理自身应用[[17]](https://gateway-api.sigs.k8s.io/docs/concepts/roles-and-personas/)，编写将流量映射到 Service 的协议 Route[[15]](https://gateway-api.sigs.k8s.io/docs/concepts/api-overview/)。

![Gateway API 按角色分资源：谁写 GatewayClass、Gateway 和 Route](assets/19-traffic-mesh-gateway/fig-03.svg)

### 3.2 分权为什么是可靠性问题

Ingress 把端口、证书与业务路径混写在同一对象，开发者改路由时可能误伤整站 TLS。拆开后，爆炸半径严格随 RBAC 权限分级（推论）：GatewayClass 影响全局且改动极少；Gateway 影响挂载其上的所有路由，归集群运维；HTTPRoute 只影响单个应用，交由开发者高频迭代。这把 SRE-09 的变更分级直接落实进权限边界。

### 3.3 一条 Route 挂到多个 Gateway 与分权代价

一条 Route 可同时绑定多个 Gateway，在多个入口 IP 或负载均衡器间复用同一份路由规则，切流时只调外层 DNS/GSLB 而不必复制配置防漂移[[15]](https://gateway-api.sigs.k8s.io/docs/concepts/api-overview/)。代价是上线需三层对象顺序配合：无效对象不会进入 `Accepted` 状态[[15]](https://gateway-api.sigs.k8s.io/docs/concepts/api-overview/)，建议直接对 Gateway/Route 的 `status` 设告警，防止路由未挂上导致静默 404。

## 第 4 章 · 【厂商公告】ingress-nginx 退役：入口控制器也是要列进度量表的依赖

### 4.1 维护人力枯竭与技术债

2025 年 11 月 11 日，Kubernetes SIG Network 与安全响应委员会宣布 ingress-nginx 退役[[6]](https://www.kubernetes.io/blog/2025/11/11/ingress-nginx-retirement/)。公告披露两大原因：其一是长期极度缺乏维护者，多年来仅靠一两人在业余时间维系；其二是历史灵活性累积为难以逾越的安全技术债，例如允许通过 snippets 注解注入任意 NGINX 指令[[6]](https://www.kubernetes.io/blog/2025/11/11/ingress-nginx-retirement/)。

### 4.2 退役的具体含义

公告给出清晰时间表[[6]](https://www.kubernetes.io/blog/2025/11/11/ingress-nginx-retirement/)：尽力而为的维护持续至 2026 年 3 月，之后停止发版、不再修复 bug 与新安全漏洞，GitHub 仓库转为只读；既有部署与 Helm chart/镜像制品仍可继续运行与获取，官方建议迁移至 Gateway API[[6]](https://www.kubernetes.io/blog/2025/11/11/ingress-nginx-retirement/)。既有部署虽不会立即中断，但零补丁意味着安全风险随时间单调递增。

### 4.3 【厂商公告】退役公告前七个半月的那个漏洞

退役前 232 天（2025 年 3 月 24 日），维护者针对五个高危漏洞发布补丁 v1.12.1 与 v1.11.5[[5]](https://kubernetes.io/blog/2025/03/24/ingress-nginx-cve-2025-1974/)。其中 CVE-2025-1974（CVSS 9.8）允许 Pod 网络上的任意实体利用 Validating Admission Controller 的配置注入漏洞发起攻击；加之默认配置下 ingress-nginx 可读取全集群 Secret，攻击者无需凭据即可接管整个集群，无法立即升级时关闭 Validating Admission Controller 可明显压低风险[[5]](https://kubernetes.io/blog/2025/03/24/ingress-nginx-cve-2025-1974/)。

![入口控制器在度量表上的一行：维护状态、默认权限和停止支持的日期](assets/19-traffic-mesh-gateway/fig-04.svg)

### 4.4 把入口控制器当作依赖来管

结合上述两份公告，入口控制器应纳入 SRE-15 依赖度量表前排并紧盯三项：

- **全局共用依赖**：入口故障影响全部外部请求，漏洞波及整座集群。
- **监控上游维护状态**：记录最近发版日、安全响应机制与停止维护日期（建议），避免依赖单人业余项目。
- **收紧默认 RBAC 权限**：限制控制器仅读取必要命名空间的 Secret（建议），迁移至 Gateway API 后再借角色分权杜绝任意配置注入。

## 第 5 章 · 灰度和镜像在路由层做

### 5.1 按权重拆流量

SRE-09 的灰度，在网格和网关里变成路由规则上的一个权重。Gateway API 的 backendRefs 可以给每个后端写一个 weight；weight 是可选的，不写时默认为 1，只有一个后端的规则隐式得到 100% 的流量[[18]](https://gateway-api.sigs.k8s.io/guides/traffic-splitting/)。流量按权重占总和的比例分：

| 权重 | 流量占比（本文复算） |
|---|---|
| 9 : 1 | 90% : 10% |
| 95 : 5 | 95% : 5% |
| 1 : 1（都不写） | 50% : 50% |
| 只有一个后端 | 100% |

表里第三行要注意：两个后端都不写权重，结果是各一半，而不是新版本拿 0。写灰度规则时，新版本的权重从一个显式的小数开始，比依赖默认值稳（建议）。

![按权重拆流量：权重是比例，不写时默认为 1](assets/19-traffic-mesh-gateway/fig-05.svg)

Istio 的做法一样：它的流量迁移任务用加权路由，把流量从旧版本的 reviews 服务挪到新版本[[19]](https://istio.io/latest/docs/tasks/traffic-management/traffic-shifting/)。Linkerd 也支持在多个后端之间动态拆分和转移流量[[20]](https://linkerd.io/2/tasks/)。

### 5.2 按请求内容路由

按比例之外，还可以按请求内容路由。Istio 的请求路由示例里，名叫 Jason 的用户的所有请求都被路由到 reviews:v2[[21]](https://istio.io/latest/docs/tasks/traffic-management/request-routing/)。这种规则适合在灰度之前先让内部用户或测试账号走新版本：新版本先接内部流量，再按比例放外部流量。

两种规则的风险不同（推论）。按比例拆流量，问题会均匀地落在一部分用户上，错误率指标能马上看出来；按请求内容路由，问题只落在一类用户上，要按这类用户单独看指标，否则整体错误率几乎不动。

### 5.3 镜像：生产流量，不影响响应

镜像（也叫影子流量）是另一种低风险的验证方式。Istio 的文档说，它让功能团队可以尽可能低风险地把变更带进生产[[22]](https://istio.io/latest/docs/tasks/traffic-management/mirroring/)。镜像流量在主服务的关键请求路径之外处理[[22]](https://istio.io/latest/docs/tasks/traffic-management/mirroring/)：用户拿到的是主版本的响应，镜像版本的响应被丢掉。被镜像的请求，Host/Authority 头会加上 -shadow 后缀[[22]](https://istio.io/latest/docs/tasks/traffic-management/mirroring/)，下游据此能分辨这是镜像流量。

镜像也有边界（推论）：

- **写操作不能随便镜像**。镜像一个「扣款」请求，新版本也会扣一次款。只镜像只读请求，或者让镜像版本连一个隔离的存储。
- **下游依赖会收到双份负载**。镜像版本自己调下游，下游的流量就多了一份；镜像比例要算进下游的容量（SRE-10）。
- **镜像验证的是「不崩、不报错」**，验证不了用户体验。比较两个版本的响应是否一致，要另外做。

### 5.4 网格里也用 Gateway API

Gateway API 原本是给入口设计的，GAMMA 项目把它扩展到网格：支持服务网格用例的工作从 v1.1.0 起就进了标准通道[[23]](https://gateway-api.sigs.k8s.io/concepts/gamma/)。在 GAMMA 里，Route 直接挂到 Service 上，表示对发往这个 Service 的所有流量生效[[23]](https://gateway-api.sigs.k8s.io/concepts/gamma/)。

这对平台的好处是一套 API 管两层：入口的灰度和服务间的灰度，写的都是 HTTPRoute 的权重。对 SRE 的好处是度量表上的「这个服务有哪些路由规则」可以用同一个查询列出来，不用分别查网关的注解和网格的私有资源（推论）。

灰度在路由层做，回滚就是把权重改回去，比重新部署快。但路由层不只拆流量，它还在重试和超时，而且常常和应用自己的重试叠在一起，叠起来的倍数要逐层算。

## 第 6 章 · 网格里的重试和超时：层层叠加

### 6.1 网格里的重试和超时怎么配

Istio 的超时定义为 Envoy 代理等待某个服务回复的时间，确保调用在可预测的时间内成功或失败，不会无限期等下去[[24]](https://istio.io/latest/docs/concepts/traffic-management/)。文档里有两个例子：一个 VirtualService 给 ratings:v1 设了最多重试 3 次、每次重试 2 秒超时[[25]](https://istio.io/latest/docs/reference/config/networking/virtual-service/)；另一个给 ratings 的 v1 子集设了 10 秒超时[[24]](https://istio.io/latest/docs/concepts/traffic-management/)。单次重试的超时（per-try timeout）用来细化重试：每次尝试连接服务时最多等多久[[24]](https://istio.io/latest/docs/concepts/traffic-management/)。

Linkerd 也能对 HTTP 和 gRPC 请求做重试和超时[[26]](https://linkerd.io/2/features/)，它的重试用预算来配：重试预算按原始请求的百分比，限制对一个服务能做的重试次数[[7]](https://linkerd.io/2.15/tasks/configuring-retries/)，目的是避免重试风暴和不受限的重试次数[[27]](https://linkerd.io/2.15/features/retries-and-timeouts/)。预算让你明确说出系统愿意为重试多承担多少负载，例如重试最多增加 20% 的请求[[27]](https://linkerd.io/2.15/features/retries-and-timeouts/)。默认值是在原始请求之外最多再加 20%，另加每秒 10 次「免费」重试[[7]](https://linkerd.io/2.15/tasks/configuring-retries/)。

### 6.2 一次请求的时间计算

把 Istio 的两个示例合起来看（示意）：最多重试 3 次，也就是最多 4 次尝试，每次 2 秒，加起来是 8 秒；整体超时 10 秒，8 秒在 10 秒以内，所以最坏情况下 4 次尝试都能用完。

如果整体超时只有 5 秒，算式就变了：5 ÷ 2 = 2.5，只能完整跑完 2 次尝试，第 3 次跑到一半就被整体超时截断，配置里写的「重试 3 次」最终最多只执行 1 次完整重试。重试次数、单次超时和整体超时三个数要一起算：

$$
\text{实际可完成的尝试次数} = \min\left(1 + \text{重试次数},\ \left\lfloor \frac{\text{整体超时}}{\text{单次超时}} \right\rfloor\right)
$$

![一次请求的时间计算：4 次尝试 × 2 秒，放在 10 秒的整体超时里](assets/19-traffic-mesh-gateway/fig-06.svg)

SRE-15 讲过截止时间要沿调用链传播。到了网格里还多一层：应用的超时、网格的整体超时、网格的单次超时，三个数分别写在代码、VirtualService 和 per-try 字段里，最短的那个说了算。度量表上要把三个数写在同一行（第 11 章）。

### 6.3 重试的乘法

SRE-15 算过：前端、后端、JavaScript 三层各重试 3 次，一次用户操作在数据库上就是 4 × 4 × 4 = 64 次尝试。网格把这件事变得更隐蔽，因为重试多了一层，而这一层在应用代码里看不见。

一个常见的组合（示意）：应用的客户端库重试 3 次，网格的代理也重试 3 次。下游完全不可用时，一次用户请求在下游上的尝试次数是 (1 + 3) × (1 + 3) = 16 次。如果入口网关也配了重试 3 次，就回到 64 次。

| 配置 | 下游完全不可用时，每个请求的最坏尝试次数（本文推算） |
|---|---|
| 不重试 | 1 |
| 只有应用重试 3 次 | 4 |
| 应用 3 次 + 网格 3 次 | 16 |
| 网关、网格、应用各 3 次 | 64 |

![重试的乘法：每一层的重试次数相乘](assets/19-traffic-mesh-gateway/fig-07.svg)

### 6.4 预算怎么把乘法变成加法

按次数配的重试，倍数是乘出来的；按比例配的预算，倍数有上限。用 Linkerd 的默认值算（本文推算）：重试最多是原始请求的 20% 加每秒 10 次，总负载上限是 (原始请求 + 0.2 × 原始请求 + 10) ÷ 原始请求。

| 原始请求（每秒） | 重试上限（每秒） | 总负载上限 |
|---|---|---|
| 10 | 0.2 × 10 + 10 = 12 | 2.2 倍 |
| 100 | 0.2 × 100 + 10 = 30 | 1.3 倍 |
| 1,000 | 0.2 × 1,000 + 10 = 210 | 1.21 倍 |

![重试预算：流量越小，每秒 10 次免费重试占比越高](assets/19-traffic-mesh-gateway/fig-08.svg)

这张表有一个容易忽略的地方：流量越小，每秒 10 次免费重试占的比例越高。每秒 10 个请求的服务，最坏情况下下游负载是 2.2 倍，比「20% 预算」听上去的 1.2 倍高出不少。对小流量的服务，下游扛 2 倍负载通常不是问题；但如果一个小服务调的是一个已经过载的共享依赖，几十个这样的小服务加起来，就是一个不小的数（推论）。

预算解决的是网格这一层。应用自己的重试如果还按次数配，乘法仍然在：网格的 1.2 倍乘以应用的 4 倍，还是接近 5 倍。所以下沉以后要做的决定（建议）：

- **重试只留一层**。要么在网格里按预算重试，应用里不重试；要么应用里有带预算的重试，网格里关掉。两层都开时，至少一层要是预算式的。
- **网关不重试，或者只对幂等的 GET 重试**。入口网关在最外层，它的重试会乘到下面所有层上。
- **只重试幂等的操作**（SRE-15）。网格不知道一个 POST 是否幂等，按路由配重试时要排除非幂等的方法。

### 6.5 故障注入和重试不能写在一起

网格还能做故障注入：Istio 可以注入 HTTP 延迟和中止，用来测试应用的故障恢复能力[[28]](https://istio.io/latest/docs/tasks/traffic-management/fault-injection/)。但有一个限制：故障注入的配置目前不能和重试或超时配置放在同一个 VirtualService 上[[24]](https://istio.io/latest/docs/concepts/traffic-management/)。

这条限制对演练（SRE-16）有直接影响：想在网格里注入延迟，验证「超时 + 重试」能不能扛住，不能在同一个 VirtualService 上同时写故障和重试。一个做法（建议）是在调用方的路由上配重试和超时，在被调用方的路由上注入故障，让两者分别生效；演练前先确认注入真的生效了，避免故障根本未触发却误判保护机制有效。

重试和超时管的是一次请求怎么失败；熔断和离群检测则管一个后端一直在失败时怎么办。

## 第 7 章 · 熔断、离群检测和恐慌阈值

### 7.1 熔断：限的是并发，不是错误率

在 Envoy 里，「熔断」指的是对一个上游集群的连接数、待处理请求数这类资源设上限，超过上限的请求直接失败，不再排队。Envoy 的熔断默认开启，默认值比较保守，例如每个集群 1024 个连接[[29]](https://www.envoyproxy.io/docs/envoy/latest/intro/arch_overview/upstream/circuit_breaking)。这和 SRE-15 讲的「失败率超过阈值就断开」的熔断器不是一回事，更接近 SRE-15 的舱壁：限住一个依赖能占用的并发，让它慢下来时拖不垮调用方。

上限设得太低，正常流量也会被拒。Istio 的熔断示例把 maxConnections 和 http1MaxPendingRequests 都设成 1[[30]](https://istio.io/latest/docs/tasks/traffic-management/circuit-breaking/)，然后用压测工具打：2 个并发连接发 20 个请求，17 个（85.0%）成功，3 个（15.0%）返回 503；并发加到 3 个、发 30 个请求，只有 36.7% 成功，其余 63.3% 被熔断[[30]](https://istio.io/latest/docs/tasks/traffic-management/circuit-breaking/)。

![熔断上限设成 1 时，并发从 2 加到 3，成功率从 85% 掉到 36.7%](assets/19-traffic-mesh-gateway/fig-09.svg)

这个示例是为了演示熔断「能触发」，参数故意设得极小。照抄到生产，效果就是这张图：并发稍一上来，一大半请求被自己的代理拒掉，下游毫无问题（推论）。熔断上限的出发点应该是下游能承受的并发（SRE-10 的利特尔定律：并发 = 吞吐 × 延迟），再留余量（建议）。

### 7.2 离群检测：把坏实例临时摘掉

熔断限的是整个集群的并发；离群检测管的是集群里的单个实例。Envoy 用离群检测做被动健康检查[[31]](https://www.envoyproxy.io/docs/envoy/latest/intro/arch_overview/upstream/health_checking)：它不额外发探测请求，而是看真实请求的结果，某个主机连续出错，就把它判为离群。连续多少个 5xx 算离群，由 consecutive_5xx 控制[[8]](https://www.envoyproxy.io/docs/envoy/latest/intro/arch_overview/upstream/outlier)。

判定之后，驱逐的过程是这样的[[8]](https://www.envoyproxy.io/docs/envoy/latest/intro/arch_overview/upstream/outlier)：

1. 先检查当前已被驱逐的主机数是否低于 max_ejection_percent 设定的上限，超过上限就不再驱逐[[8]](https://www.envoyproxy.io/docs/envoy/latest/intro/arch_overview/upstream/outlier)。
2. 驱逐意味着把主机标为不健康，负载均衡时不再使用，除非负载均衡器处于恐慌状态[[8]](https://www.envoyproxy.io/docs/envoy/latest/intro/arch_overview/upstream/outlier)。
3. 驱逐时长等于 base_ejection_time 乘以这个主机连续被驱逐的次数，到 max_ejection_time 后不再增长[[8]](https://www.envoyproxy.io/docs/envoy/latest/intro/arch_overview/upstream/outlier)。
4. 驱逐时间到了，主机自动回到服务中[[8]](https://www.envoyproxy.io/docs/envoy/latest/intro/arch_overview/upstream/outlier)。

第 3 步让离群检测对「反复出错」的主机越来越严：如果调高了 max_ejection_time 上限，以 Istio 示例里 baseEjectionTime 为 3 分钟[[30]](https://istio.io/latest/docs/tasks/traffic-management/circuit-breaking/) 按倍数算，连续驱逐依次为 3、6、9、12 分钟；但按 Envoy 默认的 max_ejection_time（300 秒，即 5 分钟），连续第二次就会在 5 分钟封顶（本文复算）。

### 7.3 max_ejection_percent：别把所有实例都摘掉

离群检测有一个危险的极端：如果出错的原因不在某个实例，而在所有实例共用的下游，那么每个实例都会连续出错，每个实例都会被判为离群。全摘掉，就没有实例可用了。

max_ejection_percent 就是防这种情况的上限。Istio 熔断示例里把它设成 100[[30]](https://istio.io/latest/docs/tasks/traffic-management/circuit-breaking/)，意思是允许摘掉全部实例；这在演示里没问题，在生产里等于关掉了这道保护（推论）。设一个上限（例如一半以下，建议），超过上限时宁可让一部分请求打到可能有问题的实例上，也比全部失败好。

### 7.4 恐慌阈值：健康的太少时，干脆不看健康

Envoy 还有一层更外的保护：恐慌阈值，默认 50%[[9]](https://www.envoyproxy.io/docs/envoy/latest/intro/arch_overview/upstream/load_balancing/panic_threshold)。当一个集群里健康主机的比例低于这个阈值，负载均衡器就进入恐慌状态。它的目的，是避免负载上升时主机故障在整个集群里级联[[9]](https://www.envoyproxy.io/docs/envoy/latest/intro/arch_overview/upstream/load_balancing/panic_threshold)：如果只剩 40% 的主机被认为健康，把 100% 的流量压到这 40% 上，它们很快也会过载，被判为不健康，剩下的更少，直到全部倒下。

恐慌状态下 Envoy 有两种模式：把流量发给所有主机，不管健康与否；或者不发给任何主机，请求全部失败[[9]](https://www.envoyproxy.io/docs/envoy/latest/intro/arch_overview/upstream/load_balancing/panic_threshold)。后一种看上去更糟，但它能在所有主机都被判为不健康之前，先把上游的负载减下来[[9]](https://www.envoyproxy.io/docs/envoy/latest/intro/arch_overview/upstream/load_balancing/panic_threshold)。

用 10 个主机算一下（本文推算）：摘掉 3 个，健康比例 70%，正常；摘掉 5 个，健康比例 50%，还没低于阈值，正常；摘掉 6 个，健康比例 40%，低于 50%，进入恐慌。

这三层（熔断上限、离群驱逐上限、恐慌阈值）要一起看，它们回答的都是「坏的太多时怎么办」：

| 机制 | 管什么 | 默认或示例值 | 配错的后果（推论） |
|---|---|---|---|
| 熔断（连接数等） | 对一个集群的总并发 | 默认每集群 1024 连接[[29]](https://www.envoyproxy.io/docs/envoy/latest/intro/arch_overview/upstream/circuit_breaking) | 设太低：正常流量被拒 |
| max_ejection_percent | 最多摘掉多少实例 | Istio 示例为 100[[30]](https://istio.io/latest/docs/tasks/traffic-management/circuit-breaking/) | 设 100：可能全部摘掉 |
| 恐慌阈值 | 健康比例太低时怎么分流量 | 默认 50%，设 0% 即关闭[[9]](https://www.envoyproxy.io/docs/envoy/latest/intro/arch_overview/upstream/load_balancing/panic_threshold) | 设 0%：剩下的健康主机接住全部流量，可能被压垮 |

### 7.5 主动健康检查和被动检查一起用

被动检查只能看到真实请求的结果，主动检查是代理自己定时去探。Envoy 支持 HTTP 健康检查，向上游发 HTTP 请求，默认期待 200 响应[[31]](https://www.envoyproxy.io/docs/envoy/latest/intro/arch_overview/upstream/health_checking)；也支持 gRPC 健康检查[[31]](https://www.envoyproxy.io/docs/envoy/latest/intro/arch_overview/upstream/health_checking)。两者一起用时，常见做法是把主动检查的间隔设长，避免过多的探测流量[[31]](https://www.envoyproxy.io/docs/envoy/latest/intro/arch_overview/upstream/health_checking)，主要靠被动的离群检测发现问题。

在连接清理上，启用主动或被动健康检查后，Envoy 的 HTTP/1.1、HTTP/2 等连接池在主机转为不可用时默认就会关闭到该主机的全部连接池连接；而对 L4 的 tcp_proxy 长连接，则需要开启 close_connections_on_host_health_failure，才能在主机被健康检查或离群检测判为不健康时立即关闭已有连接[[32]](https://www.envoyproxy.io/docs/envoy/latest/api-v3/config/cluster/v3/cluster.proto)。

熔断和离群检测处理的是「对方坏了」。网格还接手了另一件原来写在应用里的事：确认对方是谁。

## 第 8 章 · mTLS 和工作负载身份

### 8.1 网格把双向 TLS 变成默认

服务之间要加密，还要确认对方是谁，原来靠每个服务自己配证书。网格把这件事接了过来。Linkerd 自动给所有被网格管理的应用之间的通信启用双向 TLS[[26]](https://linkerd.io/2/features/)。Istio 可以按命名空间配 PeerAuthentication 策略，例如要求命名空间 foo 里的所有工作负载都用双向 TLS，模式为 STRICT[[33]](https://istio.io/latest/docs/concepts/security/)。

证书也由网格管。Linkerd 控制面里有一个叫 identity 的证书颁发机构[[34]](https://linkerd.io/2/features/automatic-mtls/)；每张证书绑定到所在 Pod 的 Kubernetes ServiceAccount 身份[[34]](https://linkerd.io/2/features/automatic-mtls/)；这些证书 24 小时后过期，并自动轮换[[34]](https://linkerd.io/2/features/automatic-mtls/)。Istio 这边，和每个 Envoy 一起运行的 agent 与 istiod 协作，大规模地自动轮换密钥和证书[[33]](https://istio.io/latest/docs/concepts/security/)。

### 8.2 身份是什么：SPIFFE

「这个请求来自哪个服务」需要一个和 IP 无关的身份，因为 Pod 的 IP 随时在变。SPIFFE 是给这件事定的标准：它给组织里的工作负载提供一个一等的身份框架[[35]](https://spiffe.io/docs/latest/spiffe-about/overview/)，给工作负载颁发身份文档，工作负载用它向别的工作负载证明自己，例如建立 TLS 连接，或者签发和验证 JWT[[35]](https://spiffe.io/docs/latest/spiffe-about/overview/)。

几个概念[[36]](https://spiffe.io/docs/latest/spiffe-about/spiffe-concepts/)：

- **SPIFFE ID**：标识单个工作负载的专属字符串，格式是 spiffe://信任域/工作负载标识[[36]](https://spiffe.io/docs/latest/spiffe-about/spiffe-concepts/)。
- **SVID**：工作负载用来证明身份的文档，可以是 X.509 证书或 JWT，由信任域内的权威机构签发[[36]](https://spiffe.io/docs/latest/spiffe-about/spiffe-concepts/)。
- **Workload API**：把身份文档和信任包（用来验证其他工作负载 X.509-SVID 的一组证书）发给工作负载[[36]](https://spiffe.io/docs/latest/spiffe-about/spiffe-concepts/)。

有了身份，授权就能按「谁」来写。Istio 的 AuthorizationPolicy 由选择器、动作和规则组成：选择器指定策略作用的目标，动作是允许或拒绝，规则说明什么时候触发[[33]](https://istio.io/latest/docs/concepts/security/)。

### 8.3 mTLS 本身也是一个可用性风险

加密和身份让系统更安全，但它们是一种新的、会让请求失败的方式（推论）：

- **切换模式时的中断**。把命名空间从接受明文改成 STRICT，任何还没接入网格、还在发明文的客户端会立刻失败。Istio 为此提供了宽松模式（PERMISSIVE）：服务端同时接受明文和双向 TLS[[33]](https://istio.io/latest/docs/concepts/security/)，用来在策略强制执行之前，先看清策略变更会怎样影响安全状况[[33]](https://istio.io/latest/docs/concepts/security/)。迁移顺序是先 PERMISSIVE，观察到所有流量都已是 mTLS，再切 STRICT（建议）。
- **授权策略写错**。一条 deny 规则写宽了，等于删掉一条路由。Istio 支持授权策略的试运行（dry-run），不实际执行就能验证效果[[37]](https://istio.io/latest/docs/tasks/security/authorization/)。新策略先 dry-run，看它会拒掉哪些请求，再生效（建议）。
- **证书轮换依赖控制面**。证书 24 小时过期[[34]](https://linkerd.io/2/features/automatic-mtls/)，轮换要靠控制面的 CA。控制面长时间不可用，证书会在过期时间点上一起失效（推论）。这条把第 10 章的「控制面是共享依赖」变得很具体：控制面坏了以后，数据面能撑多久，上限之一就是证书的有效期。

证书在网关层的配置和轮换，nginx-devops 系列的 [cloud/05 证书篇](https://zyaochen.github.io/nginx-devops/cloud/05-certificates/) 讲得更细。网格接手了这么多事，代价是每个请求都要多经过代理。

## 第 9 章 · sidecar 还是 ambient：开销和故障域

### 9.1 两种数据面

网格的数据面有两种放法。sidecar 模式在每个 Pod 里放一个代理，一次请求要先经过客户端的 sidecar，再经过服务端的 sidecar，才到达服务端，响应原路返回[[10]](https://istio.io/latest/docs/ops/deployment/performance-and-scalability/)。

ambient 模式把代理从 Pod 里拿出来。它的设计目标是对应用透明：不在用户工作负载旁边放代理，接入时不改配置，也不需要重启应用[[38]](https://istio.io/latest/blog/2024/ambient-reaches-ga/)。ambient 模式下，Istio 的数据面由以 DaemonSet 部署的节点级 ztunnel 代理处理网格服务收发的全部流量[[39]](https://istio.io/latest/docs/ambient/overview/)。ztunnel 用 Rust 编写，有意只处理 L3、L4 的功能：mTLS、认证、L4 授权和遥测；它不终结工作负载的 HTTP 流量，也不解析 HTTP 头[[39]](https://istio.io/latest/docs/ambient/overview/)。只需要 L4 安全覆盖层的场景不必部署 waypoint；需要高级流量管理和 L7 功能时，才部署 waypoint 代理，它运行在应用 Pod 之外[[39]](https://istio.io/latest/docs/ambient/overview/)。

ambient mesh 及其在 Istio 里的参考实现在 2022 年 9 月公布[[38]](https://istio.io/latest/blog/2024/ambient-reaches-ga/)；2024 年 11 月 7 日，Istio 宣布 ambient 数据面在 1.24 版 GA，ztunnel、waypoint 和相关 API 标为 Stable[[38]](https://istio.io/latest/blog/2024/ambient-reaches-ga/)。从公布到 GA 是 26 个月（复算）。

### 9.2 开销：按请求路径算

Istio 1.24 的官方基准：每秒 1000 个 HTTP 请求、每个负载 1 KB 时，一个 2 工作线程的 sidecar 约消耗 0.20 vCPU 和 60 MB 内存[[10]](https://istio.io/latest/docs/ops/deployment/performance-and-scalability/)；同样条件下，一个 2 工作线程的 waypoint 约消耗 0.25 vCPU 和 60 MB 内存，一个 ztunnel 约消耗 0.06 vCPU 和 12 MB 内存[[10]](https://istio.io/latest/docs/ops/deployment/performance-and-scalability/)。

单个代理的数字要放到请求路径上才有意义。一次服务间请求，sidecar 模式经过两个 sidecar；ambient 只要 L4 时经过两个 ztunnel（客户端节点一个，服务端节点一个）；需要 L7 时再加一个 waypoint。按每 1000 rps 加总（本文推算，假设开销随请求率线性增长）：

| 数据面路径 | 每 1000 rps 的代理 CPU |
|---|---|
| sidecar：2 × 0.20 | 0.40 vCPU |
| ambient L4：2 × 0.06 | 0.12 vCPU |
| ambient L7：2 × 0.06 + 0.25 | 0.37 vCPU |

![每千 rps 的代理 CPU：sidecar 0.40，ambient L4 0.12，L7 0.37](assets/19-traffic-mesh-gateway/fig-10.svg)

sidecar 路径是 ambient L4 路径的 3.33 倍；加上 waypoint 以后，两者只差 0.03 vCPU。放大到整个集群（示意）：服务间流量每秒 30,000 个请求，sidecar 路径约 12 vCPU，ambient L4 约 3.6 vCPU，ambient L7 约 11.1 vCPU。

内存的差别更大，因为 sidecar 的个数跟着 Pod 走，ztunnel 的个数跟着节点走。200 个 Pod 的 sidecar，按基准的 60 MB 算是 12,000 MB；20 个节点的 ztunnel，按 12 MB 算是 240 MB（示意，基准是每千 rps 下的数，实际内存还和配置量有关）。

由此看，ambient 省下的主要是「不需要 L7 的那部分流量」的开销。如果大多数服务都要 L7 的重试、按 header 路由，waypoint 一加，CPU 上的差距就小了；省下的是内存和 sidecar 带来的运维负担（推论）。

### 9.3 故障域：一个 Pod 还是一个节点

开销之外，两种模式的故障域不同（推论）：

| | sidecar | ambient |
|---|---|---|
| 代理挂了影响谁 | 一个 Pod | 一个节点上所有接入网格的 Pod（ztunnel）；用这个 waypoint 的服务（waypoint） |
| 升级代理 | 要重启每个 Pod | 滚动升级 ztunnel 和 waypoint，不必重启应用 Pod |
| 接入网格 | 改 Pod 规格、重启应用 | 不改应用、不重启[[38]](https://istio.io/latest/blog/2024/ambient-reaches-ga/) |
| L7 功能 | 每个 sidecar 都有 | 只在部署了 waypoint 的地方有[[39]](https://istio.io/latest/docs/ambient/overview/) |

![sidecar 和 ambient 的取舍：开销、故障域和升级方式](assets/19-traffic-mesh-gateway/fig-11.svg)

这张表里最需要写进度量表的是第一行。sidecar 模式下，一个代理的 bug 只影响一个 Pod；ambient 模式下，一个 ztunnel 的问题会同时影响这个节点上的所有网格流量。节点级的代理需要节点级的保护：ztunnel 的资源请求和限制要单独留，升级时按节点逐个滚动，并在 SRE-16 的演练里加一项「杀掉一个节点的 ztunnel 会发生什么」（建议）。

### 9.4 控制面的开销也要算

数据面之外还有控制面。istiod 的 CPU 和内存需求，随配置的数量和系统可能状态的数量增长，连到它的代理数也是因素之一[[10]](https://istio.io/latest/docs/ops/deployment/performance-and-scalability/)。sidecar 模式下代理数等于 Pod 数，ambient 模式下主要是节点数加 waypoint 数（推论）。代理越多、配置越多，控制面每次推送的工作量越大。

## 第 10 章 · 控制面是新的共享依赖

### 10.1 代理怎么拿到配置

第 1 章说过，代理的配置来自控制面。xDS 协议把这件事标准化了：Envoy 通过文件系统，或者向一个或多个管理服务器查询，发现它的各类动态资源[[11]](https://www.envoyproxy.io/docs/envoy/latest/api-docs/xds_protocol)。每次收到新配置，Envoy 会回一个请求，说明这次的资源是否有效[[11]](https://www.envoyproxy.io/docs/envoy/latest/api-docs/xds_protocol)。如果发现某次更新里有无效的资源，它会回一个带 error_detail 的 NACK，并报告它仍在使用的上一个版本[[11]](https://www.envoyproxy.io/docs/envoy/latest/api-docs/xds_protocol)。

这条 NACK 机制是数据面的第一道保护：一个格式不合法的配置，不会被 Envoy 采用。但它只能挡住「Envoy 认为无效」的配置。一个格式完全合法、语义错误的配置（权重写反了、超时少写一个 0、deny 规则写宽了），会被所有代理接受并执行（推论）。

### 10.2 推送本身会丢流量

xDS 的另一个性质是最终一致：Envoy 的 xDS API 是最终一致的，配置更新期间流量可能短暂丢失[[11]](https://www.envoyproxy.io/docs/envoy/latest/api-docs/xds_protocol)。原因是不同类型的资源（集群、端点、路由、监听器）分别推送，到达的先后不确定。文档给的办法是先建后拆：为避免丢流量，更新顺序要遵循 make before break，有集群（CDS）更新时必须最先推送[[11]](https://www.envoyproxy.io/docs/envoy/latest/api-docs/xds_protocol)。

举一个顺序错的例子（推论）：新路由指向一个新集群，如果路由先到、集群后到，这中间的请求就被路由到一个代理还不认识的集群，直接失败。控制面的实现负责排好顺序；SRE 要知道的是，每一次推送都是一次变更，有窗口期，大规模推送时窗口期也会变长。

推送的量和集群规模有关。Kubernetes 的 EndpointSlice 默认每片最多 100 个端点，可以通过 --max-endpoints-per-slice 调到最多 1000 个[[40]](https://kubernetes.io/docs/concepts/services-networking/endpoint-slices/)。一个有 1,000 个 Pod 的服务，默认会分成 1,000 ÷ 100 = 10 片（本文复算）；一个 Pod 变化时只需要更新其中一片，而不是整个端点列表（推论）。前面第 9.4 节说过，istiod 的资源需求随配置量和连接的代理数增长[[10]](https://istio.io/latest/docs/ops/deployment/performance-and-scalability/)，控制面的容量要按最大规模的推送算。

### 10.3 热重启：不断连接地换配置

代理自身的升级也是一种变更。Envoy 支持热重启：收到 SIGHUP 时，热重启包装脚本会重新执行传给它的启动命令[[41]](https://www.envoyproxy.io/docs/envoy/latest/operations/hot_restarter)。新旧进程怎样交接监听和连接，细节见 Envoy 的文档；对 SRE 来说，要记住的是换代码或换配置时不必断开已有连接。

Slack 迁移 WebSocket 入口的经历说明了这件事的价值。它原来在多个 AWS 区域用专门的 HAProxy 实例终结 WebSocket 连接，再转发给后端服务[[42]](https://slack.engineering/migrating-millions-of-concurrent-websockets-to-envoy/)。后端列表变化时要把列表渲染进 HAProxy 配置再 reload，每次 reload 都会创建一组新进程处理新连接，旧进程要定期回收，还得限制 reload 的频率[[42]](https://slack.engineering/migrating-millions-of-concurrent-websockets-to-envoy/)。换成 Envoy 以后，集群和端点可以动态配置，端点列表变化时不需要 reload[[42]](https://slack.engineering/migrating-millions-of-concurrent-websockets-to-envoy/)；代码或配置真的变了，Envoy 也能热重启自己而不丢连接[[42]](https://slack.engineering/migrating-millions-of-concurrent-websockets-to-envoy/)。整个迁移用了 6 个月，HAProxy 的 WebSocket 栈在全球被 Envoy 替换，Slack 报告没有对客户造成影响[[42]](https://slack.engineering/migrating-millions-of-concurrent-websockets-to-envoy/)。

从这个案例能读出的一点（推论）：动态配置把「后端变化」从一次需要人工控制频率的 reload，变成了控制面的日常推送。变更没有消失，它从运维手里搬到了控制面里，所以还要问：控制面自己坏了会怎样。

### 10.4 控制面坏了会怎样

控制面是网格里所有代理共用的依赖。它坏了，会发生什么，分两种情况看（推论）：

- **控制面不可用**。代理手里还有最后一份有效的配置，已有的路由照常工作；但新的变化推不下去：新 Pod 不会被加进端点，删掉的 Pod 也不会被摘掉，扩容等于没扩。时间再长，第 8 章的证书会到期，mTLS 开始失败。控制面不可用期间数据面能撑多久，取决于集群变化得多快，以及证书的有效期。
- **控制面推了错误配置**。NACK 挡不住语义错误，错误配置会被所有代理同时执行，影响面是整个网格。这和 SRE-20、SRE-22 会读到的几起全局配置推送事故是同一类问题：配置一次推到所有地方，就没有灰度了。

对应的做法（建议）：

1. 控制面多副本，并且跨故障域部署，它的 SLO 要比数据面上的任何服务都高。
2. 网格配置走和代码一样的变更流程（SRE-09）：评审、分批、可回滚。能按命名空间或按集群分批推送的，就不要一次推到全网。
3. 演练「控制面不可用 30 分钟」（SRE-16），确认已有流量不受影响，并记下扩容、证书轮换在这期间的表现。
4. 监控代理的 NACK 和配置版本：所有代理的配置版本应当收敛到同一个，长时间不收敛说明有代理拒收了配置。

控制面的开销、推送窗口和不可用时的表现，都是平台这一层特有的项。

## 第 11 章 · 流量层的度量表：每条路由一行

### 11.1 度量表的列

前十章讲的每一项，都能落到一列上。按「一条路由（或一个服务）一行」记：

| 列 | 写什么 | 出自 |
|---|---|---|
| 入口实现 | 用哪个控制器、上游维护状态、停止支持日期 | 第 2、4 章 |
| 一致性 | 用到的特性在这个实现上是否 Conformant | 第 2 章 |
| 归属 | GatewayClass、Gateway、Route 各归谁改 | 第 3 章 |
| 挂在哪 | 这条 Route 挂在哪些 Gateway 上 | 第 3 章 |
| 灰度方式 | 权重、按 header、镜像；镜像是否只读 | 第 5 章 |
| 重试 | 每一层的重试次数或预算，最坏总倍数 | 第 6 章 |
| 超时链 | 应用超时、网格整体超时、单次超时 | 第 6 章 |
| 熔断与摘除 | 连接数上限、max_ejection_percent、恐慌阈值 | 第 7 章 |
| 身份 | mTLS 模式（PERMISSIVE / STRICT）、证书有效期 | 第 8 章 |
| 数据面 | sidecar / ambient L4 / ambient L7，每千 rps 的代理 CPU | 第 9 章 |
| 控制面 | 控制面不可用时数据面能撑多久，最近一次演练日期 | 第 10 章 |

### 11.2 【示意】一张度量表

下面是一个虚构集群的四行（全部为示意数字，用本篇的公式算出）：

| 路由 | 入口实现 | 重试（最坏倍数） | 超时链 | 熔断 / 摘除上限 / 恐慌 | mTLS | 数据面（每千 rps CPU） | 控制面演练 |
|---|---|---|---|---|---|---|---|
| /checkout | Gateway API 实现，Conformant | 网格预算 20% + 10/s，应用不重试（约 1.2 倍） | 应用 3 s / 整体 2.5 s / 单次 0.5 s | 1024 / 50% / 50% | STRICT | ambient L7（0.37 vCPU） | 有，带日期 |
| /search | Gateway API 实现，Conformant | 应用 3 次 × 网格 3 次（16 倍） | 应用 10 s / 整体 10 s / 单次 2 s | 1024 / 100% / 50% | PERMISSIVE | sidecar（0.40 vCPU） | 无 |
| /static | ingress-nginx（2026-03 停止维护） | 网关重试 3 次（4 倍） | 无 / 30 s / 无 | 默认 / 未配 / 默认 | 不在网格 | 无 | 无 |
| /internal/report | 不经入口 | 网格预算 20% + 10/s，每秒 10 个请求（2.2 倍） | 应用 30 s / 整体 30 s / 单次 10 s | 1024 / 50% / 50% | STRICT | ambient L7（0.37 vCPU） | 有，带日期 |

![流量层的度量表：每条路由一行，重试倍数、超时链、熔断参数和数据面开销放在一起](assets/19-traffic-mesh-gateway/fig-12.svg)

这四行各有一处要先处理的地方：

- /checkout 的超时链：整体超时 2.5 秒比应用超时 3 秒短，用户看到的是网格返回的超时；单次 0.5 秒、整体 2.5 秒，最多 5 次尝试，和预算一起看是合理的。
- /search 是第 6 章的反例：两层按次数重试，最坏 16 倍；max_ejection_percent 设成 100，下游共用依赖一坏，所有实例可能都被摘掉；mTLS 还停在 PERMISSIVE。
- /static 还在一个已宣布停止维护的入口控制器上，有日期的迁移计划应当是这一行的下一步。
- /internal/report 是小流量服务，网格的预算在每秒 10 个请求时最坏是 2.2 倍，比 1.2 倍高；如果它调的是一个共享的、已经接近容量的依赖，要单独限流。

### 11.3 这张度量表和前几篇的度量表

SRE-02 的度量表记的是目标和现状，SRE-15 的度量表记的是每个依赖的保护机制。这一张记的是保护机制在平台上实际怎么配：同一条保护机制，写在代码里和写在网格里，表上的值可能不一样，以实际生效的那一层为准。SRE-20 讲这些配置本身怎样用代码管理、怎样评审和推送，这张表的每一列，都可以从配置仓库里自动生成（建议）。

## 第 12 章 · 反模式与边界

### 12.1 反模式

| 反模式 | 现象 | 原因 | 改法 |
|---|---|---|---|
| 应用和网格都按次数重试 | 下游一抖，负载翻 16 倍 | 两层重试相乘 | 只留一层；两层都开时至少一层用预算（第 6.4 节） |
| 入口网关也重试 | 所有下层的重试再乘一次 | 网关在最外层 | 网关不重试，或只重试幂等的 GET |
| 整体超时短于重试所需时间 | 「重试 3 次」实际只有 1 次 | 三个超时数分开写 | 按第 6.2 节的公式一起算 |
| 熔断参数照抄示例 | 并发稍高就成批返回 503，下游正常 | 示例的上限是 1 | 按下游可承受并发定上限 |
| max_ejection_percent 设 100 | 共用依赖一坏，全部实例被摘 | 关掉了摘除上限 | 设一个上限，配合恐慌阈值 |
| 恐慌阈值设 0% | 剩下的少数健康主机被压垮 | 关闭了恐慌模式 | 保留默认 50%，或按集群大小评估 |
| 镜像写请求 | 镜像版本也执行了扣款、发信 | 镜像不区分读写 | 只镜像只读请求，或隔离存储 |
| 直接切 STRICT mTLS | 未接入网格的客户端全部失败 | 跳过了 PERMISSIVE | 先 PERMISSIVE，确认流量全是 mTLS 再切 |
| 授权策略直接生效 | 一条 deny 写宽，等于删路由 | 没有试运行 | 先 dry-run |
| 入口控制器只看功能不看维护状态 | 漏洞公布后发现上游已不修 | 没把上游维护状态记进度量表 | 度量表里加维护状态和停止支持日期 |
| 控制面当成普通服务 | 一次错误配置推到全网 | 没有分批、没有演练 | 控制面高 SLO，配置分批推送，演练不可用 |
| ambient 节点代理不设资源保护 | 一个 ztunnel 出问题，一整个节点的网格流量受影响 | 故障域变成节点 | 单独留资源，按节点滚动升级，纳入演练 |

### 12.2 边界

本篇的数字有几个边界要说清：

- **开销数字来自 Istio 1.24 的官方基准**[[10]](https://istio.io/latest/docs/ops/deployment/performance-and-scalability/)：每千 rps、1 KB 负载、2 个工作线程。真实开销取决于协议、负载大小、启用的过滤器和配置量；按请求路径加总、按请求率线性放大，是本文的推算，不是测量。上线前用自己的流量压测。
- **重试倍数是最坏情况**：下游完全不可用、每一层都把重试用满。下游部分可用时，实际倍数更低。
- **Linkerd、Istio、Envoy 的默认值会随版本变**。本文引用的默认值核对于 2026 年 11 月，配置前查对应版本的文档。
- **ingress-nginx 的时间表以公告为准**：尽力而为的维护到 2026 年 3 月[[6]](https://www.kubernetes.io/blog/2025/11/11/ingress-nginx-retirement/)。之后的状态以项目方的最新说明为准。
- **控制面不可用时的行为是推论**：本文根据 xDS 的 NACK 和最终一致的描述推出「已有配置继续生效」，不同网格实现的细节不同，要用演练确认。
- **本篇不比较各家网格的优劣**，只讲每类机制该记什么。选型时用 Gateway API 的一致性结果和自己的压测数据，nginx-devops 系列的 [cloud/08 生态篇](https://zyaochen.github.io/nginx-devops/cloud/08-landscape/) 有网关实现的横向梳理。

这些边界之内，前面各章的做法可以排成一张逐项打勾的清单。

## 第 13 章 · Runbook：评审一套网关和网格配置

按下面的顺序过一遍，每一项写下结果和日期。

### 13.1 入口

- [ ] **列出入口控制器**：用标签选择器查集群里是否在用 ingress-nginx，例如 kubectl get pods --all-namespaces --selector app.kubernetes.io/name=ingress-nginx（需要集群管理员权限）[[6]](https://www.kubernetes.io/blog/2025/11/11/ingress-nginx-retirement/)。判定：度量表里每个入口控制器有一行，写明上游维护状态。
- [ ] **停止维护的有迁移计划**：判定：有目标日期，早于上游停止支持的日期。
- [ ] **入口控制器的权限**：判定：能说出它能读哪些命名空间的 Secret；不需要全集群读权限的，已经收紧。
- [ ] **注解盘点**：判定：每个注解都有 Gateway API 的对应字段或实现扩展，对不上的已标出。
- [ ] **角色分权**：判定：GatewayClass、Gateway、Route 的写权限分属不同角色；应用开发者不能改 Gateway。
- [ ] **路由状态有告警**：判定：Route 或 Gateway 未被接受时有人收到通知。

### 13.2 重试和超时

- [ ] **数清每一层的重试**：网关、网格、客户端库、应用代码。判定：度量表里写着最坏总倍数。
- [ ] **重试只留一层，或至少一层是预算式的**：判定：最坏倍数不超过团队定的上限（建议 2 倍以内，按小流量服务单独复核）。
- [ ] **超时链一致**：判定：应用超时、整体超时、单次超时写在同一行，按第 6.2 节的公式算过实际能完成的尝试次数。
- [ ] **非幂等方法不重试**：判定：POST 等非幂等路由上没有网格重试。

### 13.3 熔断、摘除和健康检查

- [ ] **熔断上限有依据**：判定：上限由下游的可承受并发算出，不是示例值。
- [ ] **max_ejection_percent 不是 100**：判定：写明上限，并说明和恐慌阈值的关系。
- [ ] **恐慌阈值没有被关掉**：判定：不是 0%，或者有书面理由。
- [ ] **主动检查与被动检查分工**：判定：主动检查间隔与离群检测参数写在一起；L4 TCP 长连接（tcp_proxy）确认是否开启了「主机不健康时关闭连接」。

### 13.4 身份和策略

- [ ] **mTLS 模式**：判定：度量表里写每个命名空间的模式；STRICT 之前经过 PERMISSIVE 观察期。
- [ ] **授权策略先试运行**：判定：新策略都有 dry-run 记录。
- [ ] **证书有效期**：判定：度量表里写证书有效期，以及控制面不可用多久会让证书失效。

### 13.5 数据面和控制面

- [ ] **数据面开销**：判定：按请求路径算过每千 rps 的代理 CPU，并用自己的流量压测确认。
- [ ] **ambient 节点代理有资源保护**：判定：ztunnel 有独立的资源请求和限制，升级按节点滚动。
- [ ] **控制面多副本、跨故障域**：判定：控制面有自己的 SLO，高于它服务的任何应用。
- [ ] **配置分批推送**：判定：网格配置变更有评审、有分批、能回滚。
- [ ] **配置版本收敛有监控**：判定：代理拒收配置（NACK）或版本长时间不收敛时有告警。
- [ ] **控制面不可用演练**：判定：最近一次演练有日期，记录了已有流量、扩容和证书在这期间的表现。

清单跑完，流量层的每一项保护机制都有了实际生效的值、最坏情况的倍数和负责改它的人。这些配置本身还要像代码一样被管理：写在哪个仓库、谁评审、怎么推送、推错了怎么回滚，这是 SRE-20 的内容。

## 延伸阅读

- [SRE-09｜地基｜变更是头号故障源：发布、灰度、回滚与冻结](./09-change-management.md)：灰度和分批推送
- [SRE-13｜韧性｜流量调度与故障切换：DNS、Anycast、全局负载均衡与切流](./13-traffic-failover.md)：入口之前的切流
- [SRE-15｜韧性｜依赖治理：超时、重试预算、熔断、降级与亚稳态故障](./15-dependency-governance.md)：保护机制本身的原理
- [SRE-16｜韧性｜演练与混沌工程：从 game day 到持续验证](./16-chaos-drills.md)：控制面和节点代理的演练
- [SRE-18｜云原生｜Kubernetes 时代的 SRE：控制循环、声明式与工作负载生命周期](./18-kubernetes-sre.md)：控制循环和工作负载生命周期
- [SRE-20｜云原生｜一切即代码：IaC、GitOps、策略即代码与平台工程](./20-everything-as-code.md)：网格和网关配置怎样用代码管理
- [nginx-devops cloud/03：Gateway API](https://zyaochen.github.io/nginx-devops/cloud/03-gateway-api/)：Gateway API 在 NGINX 上的实现细节
- [nginx-devops cloud/05：证书](https://zyaochen.github.io/nginx-devops/cloud/05-certificates/)：网关层的证书配置和轮换

## 已知局限与修订记录

1. **默认值以版本为准**：Envoy 的熔断上限、恐慌阈值，Linkerd 的重试预算，Istio 的示例参数，取自 2026 年 11 月核对时的官方文档，照做前查所用版本。
2. **开销是推算**：每千 rps 的代理 CPU 按 Istio 1.24 基准的单代理数字加总，假设开销随请求率线性增长；内存对比用的是同一基准下的数字，实际还和配置量有关。
3. **控制面不可用时的行为是推论**：根据 xDS 的 NACK 和最终一致的描述推出，没有引用实测；不同网格实现要用演练确认。
4. **Gateway API 提出的年份是往回推的**：v1.0 博客写的是「4 年前」，本文据此写 2019 年。
5. **没有覆盖的部分**：没有展开 Gateway API 的跨命名空间授权、proxyless gRPC 和多集群网格；入口之前的切流见 SRE-13。

修订记录：2026-11-29 初版。

## 参考文献

按正文首次引用顺序编号，资料核对于 2026 年 11 月。

[1] Envoy Project. Homepage (2026) [https://www.envoyproxy.io/](https://www.envoyproxy.io/)

[2] Envoy. What is Envoy. envoyproxy.io (2026) [https://www.envoyproxy.io/docs/envoy/latest/intro/what_is_envoy](https://www.envoyproxy.io/docs/envoy/latest/intro/what_is_envoy)

[3] Kubernetes. Ingress (2024) [https://kubernetes.io/docs/concepts/services-networking/ingress/](https://kubernetes.io/docs/concepts/services-networking/ingress/)

[4] Kubernetes. Gateway API v1.0: GA Release (2023) [https://kubernetes.io/blog/2023/10/31/gateway-api-ga/](https://kubernetes.io/blog/2023/10/31/gateway-api-ga/)

[5] Tabitha Sable (Kubernetes Security Response Committee). Ingress-nginx CVE-2025-1974: What You Need to Know. Kubernetes Blog (2025) [https://kubernetes.io/blog/2025/03/24/ingress-nginx-cve-2025-1974/](https://kubernetes.io/blog/2025/03/24/ingress-nginx-cve-2025-1974/)

[6] Kubernetes. Ingress NGINX Retirement: What You Need to Know (2025) [https://www.kubernetes.io/blog/2025/11/11/ingress-nginx-retirement/](https://www.kubernetes.io/blog/2025/11/11/ingress-nginx-retirement/)

[7] Linkerd. Configuring Retries. linkerd.io (2024) [https://linkerd.io/2.15/tasks/configuring-retries/](https://linkerd.io/2.15/tasks/configuring-retries/)

[8] Envoy Project. Outlier detection. Envoy documentation [https://www.envoyproxy.io/docs/envoy/latest/intro/arch_overview/upstream/outlier](https://www.envoyproxy.io/docs/envoy/latest/intro/arch_overview/upstream/outlier)

[9] Envoy Project. Panic threshold. Envoy documentation [https://www.envoyproxy.io/docs/envoy/latest/intro/arch_overview/upstream/load_balancing/panic_threshold](https://www.envoyproxy.io/docs/envoy/latest/intro/arch_overview/upstream/load_balancing/panic_threshold)

[10] Istio. Performance and Scalability. Istio documentation [https://istio.io/latest/docs/ops/deployment/performance-and-scalability/](https://istio.io/latest/docs/ops/deployment/performance-and-scalability/)

[11] Envoy. xDS REST and gRPC protocol. envoyproxy.io (2024) [https://www.envoyproxy.io/docs/envoy/latest/api-docs/xds_protocol](https://www.envoyproxy.io/docs/envoy/latest/api-docs/xds_protocol)

[12] Kubernetes. Gateway API (2026) [https://kubernetes.io/docs/concepts/services-networking/gateway/](https://kubernetes.io/docs/concepts/services-networking/gateway/)

[13] Gateway API. Getting Started. gateway-api.sigs.k8s.io (2026) [https://gateway-api.sigs.k8s.io/guides/](https://gateway-api.sigs.k8s.io/guides/)

[14] Gateway API. Versioning. gateway-api.sigs.k8s.io (2026) [https://gateway-api.sigs.k8s.io/docs/concepts/versioning/](https://gateway-api.sigs.k8s.io/docs/concepts/versioning/)

[15] Gateway API. API Overview. gateway-api.sigs.k8s.io (2026) [https://gateway-api.sigs.k8s.io/docs/concepts/api-overview/](https://gateway-api.sigs.k8s.io/docs/concepts/api-overview/)

[16] Gateway API. Implementations. gateway-api.sigs.k8s.io (2026) [https://gateway-api.sigs.k8s.io/implementations/](https://gateway-api.sigs.k8s.io/implementations/)

[17] Gateway API. Roles and Personas. gateway-api.sigs.k8s.io (2026) [https://gateway-api.sigs.k8s.io/docs/concepts/roles-and-personas/](https://gateway-api.sigs.k8s.io/docs/concepts/roles-and-personas/)

[18] Gateway API. HTTP Traffic Splitting. gateway-api.sigs.k8s.io (2026) [https://gateway-api.sigs.k8s.io/guides/traffic-splitting/](https://gateway-api.sigs.k8s.io/guides/traffic-splitting/)

[19] Istio. Traffic Shifting Tasks. istio.io (2024) [https://istio.io/latest/docs/tasks/traffic-management/traffic-shifting/](https://istio.io/latest/docs/tasks/traffic-management/traffic-shifting/)

[20] Linkerd. Tasks. linkerd.io (2024) [https://linkerd.io/2/tasks/](https://linkerd.io/2/tasks/)

[21] Istio. Request Routing Tasks. istio.io (2024) [https://istio.io/latest/docs/tasks/traffic-management/request-routing/](https://istio.io/latest/docs/tasks/traffic-management/request-routing/)

[22] Istio. Traffic Mirroring Tasks. istio.io (2024) [https://istio.io/latest/docs/tasks/traffic-management/mirroring/](https://istio.io/latest/docs/tasks/traffic-management/mirroring/)

[23] Gateway API. Gateway API for Service Mesh. gateway-api.sigs.k8s.io (2026) [https://gateway-api.sigs.k8s.io/concepts/gamma/](https://gateway-api.sigs.k8s.io/concepts/gamma/)

[24] Istio. Traffic Management Concepts. istio.io (2024) [https://istio.io/latest/docs/concepts/traffic-management/](https://istio.io/latest/docs/concepts/traffic-management/)

[25] Istio. VirtualService API Reference. istio.io (2024) [https://istio.io/latest/docs/reference/config/networking/virtual-service/](https://istio.io/latest/docs/reference/config/networking/virtual-service/)

[26] Linkerd. Features. linkerd.io (2024) [https://linkerd.io/2/features/](https://linkerd.io/2/features/)

[27] Linkerd. Retries and Timeouts. Linkerd 2.15 documentation [https://linkerd.io/2.15/features/retries-and-timeouts/](https://linkerd.io/2.15/features/retries-and-timeouts/)

[28] Istio. Fault Injection Tasks. istio.io (2024) [https://istio.io/latest/docs/tasks/traffic-management/fault-injection/](https://istio.io/latest/docs/tasks/traffic-management/fault-injection/)

[29] Envoy Project. Circuit breaking. Envoy documentation [https://www.envoyproxy.io/docs/envoy/latest/intro/arch_overview/upstream/circuit_breaking](https://www.envoyproxy.io/docs/envoy/latest/intro/arch_overview/upstream/circuit_breaking)

[30] Istio. Circuit Breaking. Istio documentation [https://istio.io/latest/docs/tasks/traffic-management/circuit-breaking/](https://istio.io/latest/docs/tasks/traffic-management/circuit-breaking/)

[31] Envoy. Health Checking. envoyproxy.io (2026) [https://www.envoyproxy.io/docs/envoy/latest/intro/arch_overview/upstream/health_checking](https://www.envoyproxy.io/docs/envoy/latest/intro/arch_overview/upstream/health_checking)

[32] Envoy. Cluster configuration. envoyproxy.io (2024) [https://www.envoyproxy.io/docs/envoy/latest/api-v3/config/cluster/v3/cluster.proto](https://www.envoyproxy.io/docs/envoy/latest/api-v3/config/cluster/v3/cluster.proto)

[33] Istio. Security Concepts. istio.io (2024) [https://istio.io/latest/docs/concepts/security/](https://istio.io/latest/docs/concepts/security/)

[34] Linkerd. Automatic mTLS. Linkerd documentation [https://linkerd.io/2/features/automatic-mtls/](https://linkerd.io/2/features/automatic-mtls/)

[35] SPIFFE. Overview. spiffe.io (2024) [https://spiffe.io/docs/latest/spiffe-about/overview/](https://spiffe.io/docs/latest/spiffe-about/overview/)

[36] SPIFFE. SPIFFE Concepts. spiffe.io (2024) [https://spiffe.io/docs/latest/spiffe-about/spiffe-concepts/](https://spiffe.io/docs/latest/spiffe-about/spiffe-concepts/)

[37] Istio. Authorization Tasks. istio.io (2024) [https://istio.io/latest/docs/tasks/security/authorization/](https://istio.io/latest/docs/tasks/security/authorization/)

[38] Lin Sun. Fast, Secure, and Simple: Istio's Ambient Mode Reaches General Availability in v1.24. Istio Blog (2024) [https://istio.io/latest/blog/2024/ambient-reaches-ga/](https://istio.io/latest/blog/2024/ambient-reaches-ga/)

[39] Istio. Ambient mode overview. Istio documentation [https://istio.io/latest/docs/ambient/overview/](https://istio.io/latest/docs/ambient/overview/)

[40] Kubernetes. EndpointSlices. kubernetes.io (2026) [https://kubernetes.io/docs/concepts/services-networking/endpoint-slices/](https://kubernetes.io/docs/concepts/services-networking/endpoint-slices/)

[41] Envoy. Hot restart Python wrapper. envoyproxy.io (2024) [https://www.envoyproxy.io/docs/envoy/latest/operations/hot_restarter](https://www.envoyproxy.io/docs/envoy/latest/operations/hot_restarter)

[42] Slack Engineering. Migrating Millions of Concurrent Websockets to Envoy. slack.engineering (2021) [https://slack.engineering/migrating-millions-of-concurrent-websockets-to-envoy/](https://slack.engineering/migrating-millions-of-concurrent-websockets-to-envoy/)

---

上一篇：[SRE-18｜云原生｜Kubernetes 时代的 SRE：控制循环、声明式与工作负载生命周期](./18-kubernetes-sre.md) · [目录](./README.md) · 下一篇：[SRE-20｜云原生｜一切即代码：IaC、GitOps、策略即代码与平台工程](./20-everything-as-code.md)
