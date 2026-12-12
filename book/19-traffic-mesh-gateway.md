# SRE-19｜云原生｜流量治理下沉：服务网格、网关与 Gateway API

> **一句话**：SRE-15 讲的超时、重试、熔断和 SRE-09 讲的灰度，到了云原生时代从每个服务的客户端库搬进了代理和控制面：入口用 Gateway API 按角色分权，服务之间由网格统一做重试、熔断、mTLS 和流量拆分。好处是一处配置、全网一致；代价是请求路径上多了代理，控制面成了所有服务共用的依赖，一次配置错误会推到所有代理。度量表上要多记三样：各层重试叠起来是多少倍，代理花了多少 CPU，控制面不可用时数据面靠什么撑着。
>
> 🎯 **这篇文档解决什么问题**：流量治理下沉以后，常见的情形是：应用里重试 3 次，网格里又重试 3 次，下游一出问题就收到 16 倍的请求；熔断参数照抄了文档里的示例，正常流量也被拒掉一半；入口控制器只有一两个维护者，安全漏洞出来才发现它能读全集群的 Secret；网格的开销没人算过，每个 Pod 旁边都多了一个要占 CPU 和内存的代理；控制面推了一个错误配置，所有代理同时生效。这篇讲护栏为什么搬进代理，入口怎么从 Ingress 迁到 Gateway API，网格里的灰度、重试、熔断和 mTLS 怎么配，sidecar 和 ambient 怎么选，控制面为什么是新的共享依赖，最后把流量层列进度量表。
>
> 使用方式：第 1–4 章讲入口：护栏下沉的原因、Gateway API、角色分权、ingress-nginx 退役；第 5–8 章讲网格里的灰度、重试、熔断和身份，配网格时最常用；第 9–10 章讲数据面模式和控制面。要评审一套网格或网关配置，直接翻第 13 章的清单。读前最好知道 SRE-15 的重试放大和熔断，SRE-09 的灰度。文中公开数据核对于 2026 年 11 月。

## 导读 · 先给结论

- **护栏从库搬进了代理**。Envoy 最初在 Lyft 构建，是给单个服务和服务网格用的 C++ 代理[[1]](https://www.envoyproxy.io/)；它和应用分开跑，相比把通信逻辑写进库，好处是能和任何语言的应用一起工作[[2]](https://www.envoyproxy.io/docs/envoy/latest/intro/what_is_envoy)。自动重试、熔断、对接外部服务的全局限流、请求影子和离群检测都由代理提供支持[[2]](https://www.envoyproxy.io/docs/envoy/latest/intro/what_is_envoy)，SRE-15 列的那套护栏，现在可以不改应用代码就配上。
- **入口从 Ingress 换成 Gateway API**。Ingress API 已冻结，不再开发，Kubernetes 项目推荐用 Gateway 代替 Ingress[[3]](https://kubernetes.io/docs/concepts/services-networking/ingress/)；Gateway API 在 2023 年 10 月发布 v1.0，标准通道的 API 有向后兼容保证[[4]](https://kubernetes.io/blog/2023/10/31/gateway-api-ga/)。流行的 Ingress 实现 ingress-nginx[[5]](https://www.kubernetes.io/blog/2025/11/11/ingress-nginx-retirement/) 在 2025 年 3 月修了一个 CVSS 9.8 的漏洞，Pod 网络上的任何东西都能利用它[[6]](https://kubernetes.io/blog/2025/03/24/ingress-nginx-cve-2025-1974/)，同年 11 月宣布 2026 年 3 月以后停止维护[[5]](https://www.kubernetes.io/blog/2025/11/11/ingress-nginx-retirement/)。
- **重试在每一层都有，要算总数**。应用重试 3 次、网格再重试 3 次，一次请求最多落到下游 16 次（本文推算）。Linkerd 默认的重试预算是在原始请求之外最多再加 20%，另加每秒 10 次免费重试[[7]](https://linkerd.io/2.15/tasks/configuring-retries/)，这类按比例的预算才能把总数压住。
- **熔断和离群检测有默认值，也有恐慌阈值**。被判为离群的主机，驱逐时长按 base_ejection_time 乘以连续被驱逐的次数增长[[8]](https://www.envoyproxy.io/docs/envoy/latest/intro/arch_overview/upstream/outlier)；健康主机比例低于恐慌阈值（默认 50%）时，Envoy 不再只发给健康主机[[9]](https://www.envoyproxy.io/docs/envoy/latest/intro/arch_overview/upstream/load_balancing/panic_threshold)。照抄示例参数，正常流量也会被拒掉。
- **代理有开销，控制面是共享依赖**。在 Istio 1.24 的基准里，每秒 1000 个请求时一个 sidecar 约用 0.20 vCPU 和 60 MB 内存[[10]](https://istio.io/latest/docs/ops/deployment/performance-and-scalability/)，一个 ztunnel 约用 0.06 vCPU 和 12 MB[[10]](https://istio.io/latest/docs/ops/deployment/performance-and-scalability/)。代理的动态配置来自控制面，只要格式合法，它推什么，收到推送的代理就执行什么。

SRE-18 讲控制器怎样接手工作负载的生命周期。本篇讲流量这一侧：超时、重试、熔断、灰度和身份认证，从每个服务各写各的，变成平台上的代理和控制面统一执行。执行闭环的从人和各自的代码，变成了平台。目标、现状、差距、闭环这四项没有变，只是多了几行：各层重试叠起来的倍数、代理占的资源、控制面坏了时数据面能撑多久。

![护栏从库搬进代理：入口网关、服务间代理、控制面](assets/19-traffic-mesh-gateway/fig-01.svg)

## 第 1 章 · 护栏从库搬进代理

### 1.1 写在库里的护栏，每种语言要写一遍

SRE-15 的护栏，最初都写在客户端库里：超时、重试、退避、熔断、舱壁。一个服务用 Java，另一个用 Go，第三个用 Python，同一条重试规则就要在三套库里各实现一次，版本还要各自升级。服务越多，「这条护栏在所有服务上是不是一样」就越难回答。

Envoy 换了一种做法：把这些逻辑放进一个独立进程。它的文档把这称作进程外架构：Envoy 是一个自包含的进程，和每个应用服务器并排运行[[2]](https://www.envoyproxy.io/docs/envoy/latest/intro/what_is_envoy)；比起传统的库方式，好处是 Envoy 能和任何语言的应用一起工作[[2]](https://www.envoyproxy.io/docs/envoy/latest/intro/what_is_envoy)。Envoy 最初在 Lyft 构建，定位是给单个服务和应用用的高性能 C++ 分布式代理，也是给大型微服务网格用的通信总线[[1]](https://www.envoyproxy.io/)。

### 1.2 代理里有什么

Envoy 的核心是一个 L3/L4 网络代理，靠可插拔的过滤器链处理各种任务[[2]](https://www.envoyproxy.io/docs/envoy/latest/intro/what_is_envoy)；HTTP 在现代应用架构里太重要，Envoy 又单独做了一层 HTTP L7 过滤器，用来做缓冲、限流、路由这类事[[2]](https://www.envoyproxy.io/docs/envoy/latest/intro/what_is_envoy)。和 SRE-15 直接对应的是负载均衡这一块：Envoy 支持自动重试、熔断、经外部限流服务的全局限流、请求影子和离群检测[[2]](https://www.envoyproxy.io/docs/envoy/latest/intro/what_is_envoy)。

安全这一侧，它做 TLS 终结和发起、双向 TLS、SNI，还带一套安全过滤器，包括 JWT 认证、RBAC 和外部授权[[1]](https://www.envoyproxy.io/)。需要加自定义逻辑时，可以用 Wasm、Lua、Go、Rust 写的动态模块，或者进程外的外部处理[[1]](https://www.envoyproxy.io/)。

把这些能力和 SRE-15 的护栏表对一下，几乎每一行都能在代理里找到：

| SRE-15 的护栏 | 代理里的对应 | 在哪配 |
|---|---|---|
| 超时、单次尝试超时 | 路由的 timeout、per-try timeout | 路由层（第 6 章） |
| 重试与重试预算 | 自动重试、重试预算 | 路由层、集群（第 6 章） |
| 熔断、舱壁 | circuit breaking（连接数、待处理请求数上限） | 集群（第 7 章） |
| 把坏实例摘掉 | 离群检测、主动健康检查 | 集群（第 7 章） |
| 灰度、影子流量 | 按权重拆流量、请求影子 | 路由层（第 5 章） |
| 身份与加密 | mTLS、授权策略 | 网格策略（第 8 章） |

### 1.3 配置从哪来：控制面和 xDS

代理本身不决定该怎么路由，它的配置由别人推给它。Envoy 可以选用一组分层的动态配置 API 做集中管理[[2]](https://www.envoyproxy.io/docs/envoy/latest/intro/what_is_envoy)，内容包括后端集群里的主机、后端集群本身、HTTP 路由、监听套接字和加密材料[[2]](https://www.envoyproxy.io/docs/envoy/latest/intro/what_is_envoy)。它通过文件系统，或者向一个或多个管理服务器查询，来发现这些动态资源[[11]](https://www.envoyproxy.io/docs/envoy/latest/api-docs/xds_protocol)，这套协议统称 xDS；每类资源有自己的版本方案[[11]](https://www.envoyproxy.io/docs/envoy/latest/api-docs/xds_protocol)。

于是流量层分成了三块：

- **入口网关**：集群外的流量从这里进来，Kubernetes 上原来用 Ingress，现在用 Gateway API（第 2–4 章）。
- **服务间的代理**：每个服务调另一个服务时经过的代理，就是服务网格的数据面。它可以是每个 Pod 旁的 sidecar，也可以是每个节点上一个的共享代理（第 9 章）。
- **控制面**：把用户写的路由、策略和集群里服务的实际状态，翻译成代理能执行的配置，再用 xDS 推下去（第 10 章）。

### 1.4 下沉带来的三个新代价

下沉的好处在上面：一处写、全网一致、不改应用代码。代价也有三个，本篇后面每一章都绕着它们转。

第一个是**叠加**。护栏搬进代理以后，应用里原来的重试和超时常常还在；网关重试一次，网格再重试一次，加起来的倍数没人算过（第 6 章）。

第二个是**开销**。每个请求在路径上多经过一到两个代理，每个代理都要占 CPU 和内存（第 9 章）。

第三个是**共享依赖**。控制面推下去的配置，所有代理同时执行；控制面配错了，影响的是整个网格，控制面挂了，新的变化就推不下去（第 10 章）。

流量治理下沉并没有让 SRE-15 的问题消失，只是把它们从每个服务的代码里，集中到了平台的配置里。集中以后看得见，也就能记进度量表，第 11 章把它们列成一张表。

## 第 2 章 · 入口：Ingress 冻结，Gateway API 接班

### 2.1 Ingress 能做的事和它的边界

Ingress 把 HTTP 和 HTTPS 路由从集群外暴露给集群内的 Service[[3]](https://kubernetes.io/docs/concepts/services-networking/ingress/)。它可以给 Service 提供外部可达的 URL、做负载均衡、终结 SSL/TLS、按名字做虚拟主机[[3]](https://kubernetes.io/docs/concepts/services-networking/ingress/)。只建一个 Ingress 资源不起作用，集群里必须有一个 Ingress 控制器来实现它[[3]](https://kubernetes.io/docs/concepts/services-networking/ingress/)。

它的边界也写在文档里：Ingress 不暴露任意端口或协议[[3]](https://kubernetes.io/docs/concepts/services-networking/ingress/)。更麻烦的是表达力：header 匹配、按权重拆流量这类常见需求，Ingress 本身没有字段，只能靠各个实现自定义的注解来做[[12]](https://kubernetes.io/docs/concepts/services-networking/gateway/)。注解不在 API 规范里，换一个实现，同样的注解可能不认，或者含义不同。连「这个 Ingress 归哪个控制器管」也是先用注解 kubernetes.io/ingress.class，后来才加了 ingressClassName 字段替代它[[3]](https://kubernetes.io/docs/concepts/services-networking/ingress/)。

### 2.2 冻结，不是删除

Kubernetes 文档对 Ingress 的现状写得很直接：Ingress API 已经冻结[[3]](https://kubernetes.io/docs/concepts/services-networking/ingress/)，不再开发，不会再有任何改动或更新[[3]](https://kubernetes.io/docs/concepts/services-networking/ingress/)。它仍然是 GA 的 API，受 GA API 的稳定性保证约束[[3]](https://kubernetes.io/docs/concepts/services-networking/ingress/)，Kubernetes 项目也没有计划把它从 Kubernetes 里删掉[[3]](https://kubernetes.io/docs/concepts/services-networking/ingress/)。同一页上，Kubernetes 项目推荐用 Gateway 代替 Ingress[[3]](https://kubernetes.io/docs/concepts/services-networking/ingress/)。

对一个 SRE 来说，「冻结」有两层含义。已经在跑的 Ingress 不会因为 API 被删而突然坏掉；但新需求不会再进 Ingress，表达力的缺口只能继续靠注解补，迁移迟早要做。迁移的时间表通常不由 API 决定，而由实现决定，第 4 章的 ingress-nginx 就是例子。

### 2.3 Gateway API 怎么来的

Gateway API 被定位为 Ingress API 的后继者[[12]](https://kubernetes.io/docs/concepts/services-networking/gateway/)。它的想法最早在 KubeCon San Diego 上提出，作为下一代 Ingress API[[4]](https://kubernetes.io/blog/2023/10/31/gateway-api-ga/)；2023 年 10 月 31 日的 v1.0 发布博客说那是「4 年前」[[4]](https://kubernetes.io/blog/2023/10/31/gateway-api-ga/)，往回推是 2019 年。到 v1.0 时已有超过 170 人贡献过这个 API[[4]](https://kubernetes.io/blog/2023/10/31/gateway-api-ga/)。

v1.0 的意义在于稳定性承诺：这个版本表示对 API 形态有很高的信心，并提供向后兼容的保证[[4]](https://kubernetes.io/blog/2023/10/31/gateway-api-ga/)。标准通道里的 API 稳定了，但不代表完整，新功能会先进实验通道，满足毕业条件后再进来[[4]](https://kubernetes.io/blog/2023/10/31/gateway-api-ga/)。

它和 Kubernetes 版本的关系也和别的 API 不同：Gateway API 以 CRD 形式安装，只要运行的是最近 5 个次要版本之一（发布时是 1.24 及以上），就能用最新版的 Gateway API，不需要为此升级集群[[4]](https://kubernetes.io/blog/2023/10/31/gateway-api-ga/)。安装标准通道就是用 server-side apply 装一组 CRD，例如文档里的 v1.7.0[[13]](https://gateway-api.sigs.k8s.io/guides/)。标准通道的发布节奏目标是每 4 个月一次[[14]](https://gateway-api.sigs.k8s.io/docs/concepts/versioning/)。

### 2.4 Gateway API 多了什么

Gateway API 原生支持基于 header 的匹配、流量权重这类常见路由能力，这些在 Ingress 里只能靠自定义注解[[12]](https://kubernetes.io/docs/concepts/services-networking/gateway/)。协议也不再只有 HTTP：HTTPRoute 用于 HTTP 和已终结的 HTTPS 连接[[15]](https://gateway-api.sigs.k8s.io/docs/concepts/api-overview/)，GRPCRoute 用于 gRPC 流量[[15]](https://gateway-api.sigs.k8s.io/docs/concepts/api-overview/)，TLSRoute 按 SNI 区分 TLS 连接[[15]](https://gateway-api.sigs.k8s.io/docs/concepts/api-overview/)，TCPRoute 和 UDPRoute 把一个或多个端口映射到单个后端[[15]](https://gateway-api.sigs.k8s.io/docs/concepts/api-overview/)。

另一个变化是一致性测试。Gateway API 定义了两级一致性：Conformant 和 Partially Conformant[[16]](https://gateway-api.sigs.k8s.io/implementations/)。实现列表里，Envoy Gateway 是 Envoy 的子项目，用来管理基于 Envoy 的应用网关[[16]](https://gateway-api.sigs.k8s.io/implementations/)；Istio 是开源的服务网格和网关实现[[16]](https://gateway-api.sigs.k8s.io/implementations/)；Cilium 支持 Gateway API，到 1.19 版已通过 v1.4.0 的一致性测试[[16]](https://gateway-api.sigs.k8s.io/implementations/)；NGINX Gateway Fabric 用 NGINX 作数据面实现 Gateway API[[16]](https://gateway-api.sigs.k8s.io/implementations/)。

一致性测试对 SRE 的用处很实际：同一份 HTTPRoute，换一个通过一致性测试的实现，行为应当一样。在 Ingress 时代，换实现等于重写一遍注解；在 Gateway API 里，换实现前先查它对你用到的特性是 Conformant 还是只是 Partially Conformant。

![入口的七年：Gateway API 提出、GA，ingress-nginx 的漏洞与退役](assets/19-traffic-mesh-gateway/fig-02.svg)

### 2.5 迁移的顺序

迁移从 Ingress 到 Gateway API，有一个比较稳的顺序（建议）：

1. **盘点注解**。列出所有 Ingress 用到的注解，每个注解在 Gateway API 里对应哪个字段，或者对应哪个实现的扩展。对不上的，就是迁移风险最高的地方。
2. **并行运行**。新的 Gateway 拿一个新的入口地址，和旧 Ingress 同时存在；用 SRE-13 的切流方法，按比例把流量从旧入口挪到新入口。
3. **按路由迁**。一条 HTTPRoute 对应原来 Ingress 的一组规则，一次迁一组，每组迁完对比错误率和延迟。
4. **最后摘旧入口**。旧 Ingress 和控制器先留着不删，确认没有流量后再删。

这个顺序和任何一次变更一样（SRE-09）：可灰度、可回滚、有对比指标。Gateway API 本身在这件事上帮了一个忙：它把「谁能改什么」拆开了。

## 第 3 章 · 按角色分权：谁能改网关，谁能改路由

### 3.1 三个角色

Gateway API 的设计从角色出发。文档定义了三个角色[[17]](https://gateway-api.sigs.k8s.io/docs/concepts/roles-and-personas/)：

- **基础设施提供方**（文档里叫 Ian）：照看一套基础设施，让多个隔离的集群服务多个租户[[17]](https://gateway-api.sigs.k8s.io/docs/concepts/roles-and-personas/)。
- **集群运维**（Chihiro）：管理集群，确保它们满足多个用户的需要[[17]](https://gateway-api.sigs.k8s.io/docs/concepts/roles-and-personas/)。
- **应用开发者**（Ana）：在集群里创建和管理一个应用[[17]](https://gateway-api.sigs.k8s.io/docs/concepts/roles-and-personas/)。

资源也按这三个角色切开。GatewayClass 定义一组共享相同配置和行为的 Gateway[[15]](https://gateway-api.sigs.k8s.io/docs/concepts/api-overview/)，描述负责管理这类 Gateway 的控制器，每个 Gateway 恰好关联一个 GatewayClass[[12]](https://kubernetes.io/docs/concepts/services-networking/gateway/)。Gateway 描述一个流量处理基础设施的实例，例如一个云负载均衡器，或者集群内的一个代理服务器[[12]](https://kubernetes.io/docs/concepts/services-networking/gateway/)，描述流量怎样被转到集群里的 Service[[15]](https://gateway-api.sigs.k8s.io/docs/concepts/api-overview/)。Route 定义按协议的规则，把从 Gateway 进来的请求映射到 Kubernetes Service[[15]](https://gateway-api.sigs.k8s.io/docs/concepts/api-overview/)。

![Gateway API 按角色分资源：谁写 GatewayClass、Gateway 和 Route](assets/19-traffic-mesh-gateway/fig-03.svg)

### 3.2 分权为什么是可靠性问题

在 Ingress 的模型里，监听哪个端口、用哪张证书、哪个路径转到哪个服务，都写在同一个对象里。应用开发者要改一条路由，就得有权改整个 Ingress；改错一个 TLS 字段，影响的是整个入口。

Gateway API 把它们拆开以后，爆炸半径跟着角色走（推论）：

- 改 GatewayClass，影响用这个类的所有 Gateway，只有基础设施提供方能改，频率最低，评审最严。
- 改 Gateway（监听器、端口、证书），影响挂在它上面的所有 Route，归集群运维。
- 改 HTTPRoute，影响一个应用的路由，归应用开发者，频率最高。

这正好对上 SRE-09 讲的变更分级：改动越靠近共享的部分，影响越大，越要慢、越要有人复核。用 Kubernetes 的 RBAC 把三类资源分给三个角色，这条规则就从评审文档搬进了权限里。

### 3.3 一条 Route 挂到多个 Gateway

Gateway API 支持多对一：一条 Route 可以绑到多个 Gateway 上，同时控制一个应用在不同 IP、不同负载均衡器或不同网络上的暴露方式[[15]](https://gateway-api.sigs.k8s.io/docs/concepts/api-overview/)。这对 SRE-13 讲的切流有直接用处：同一条路由规则挂在两个入口上，切流时改的是入口前面的 DNS 或全局负载均衡，路由规则本身不用复制一份。复制的配置迟早会漂移，第 11 章的度量表里要记每条路由挂在哪些 Gateway 上。

### 3.4 分权的代价

角色分开以后，一次完整的上线可能要三个人各改一个对象：基础设施提供方开一个新的 GatewayClass，集群运维加一个监听器，应用开发者写路由。三者顺序错了，路由就挂不上去；Gateway 和 Route 的 status 里会写明它有没有被接受，无效的 Gateway 不会进入 Accepted 状态[[15]](https://gateway-api.sigs.k8s.io/docs/concepts/api-overview/)，但前提是有人看。

一个实用的做法（建议）：把 Gateway 和 Route 的 status 接进告警，路由没被接受时和服务报错一样有人收到通知。路由没挂上和服务挂了，对用户是一样的结果，区别只是没有 5xx，只有 404。分权让每个人改动的范围变小了，但「这条流量现在走哪条路」要靠状态和监控把三层串起来，第 11 章的度量表就是这张串起来的表。

## 第 4 章 · 【厂商公告】ingress-nginx 退役：入口控制器也是要列进度量表的依赖

### 4.1 一个流行项目的维护状况

ingress-nginx 是 Kubernetes 项目里的一个 Ingress 控制器。2025 年 11 月 11 日，Kubernetes SIG Network 和安全响应委员会宣布它即将退役[[5]](https://www.kubernetes.io/blog/2025/11/11/ingress-nginx-retirement/)。公告里写了退役的原因：尽管在用户中很受欢迎，这个项目一直缺维护者，最多是勉强够用[[5]](https://www.kubernetes.io/blog/2025/11/11/ingress-nginx-retirement/)；多年来只有一两个人在做开发，用的是下班后和周末的个人时间[[5]](https://www.kubernetes.io/blog/2025/11/11/ingress-nginx-retirement/)。

第二个原因是技术债。曾经被认为有用的选项，有些后来被视为严重的安全缺陷，例如通过 snippets 注解添加任意 NGINX 配置指令的能力[[5]](https://www.kubernetes.io/blog/2025/11/11/ingress-nginx-retirement/)。公告的原话是：昨天的灵活性，成了今天无法克服的技术债[[5]](https://www.kubernetes.io/blog/2025/11/11/ingress-nginx-retirement/)。这和第 2 章说的「Ingress 的表达力只能靠注解补」是同一件事的两面：注解越能做，就越接近让用户直接写代理配置，安全边界也就越难守。

### 4.2 退役的具体含义

公告给了明确的时间表和边界：

- 尽力而为的维护持续到 2026 年 3 月[[5]](https://www.kubernetes.io/blog/2025/11/11/ingress-nginx-retirement/)。
- 之后不再发布新版本，不修 bug，也不为之后发现的安全漏洞发布更新[[5]](https://www.kubernetes.io/blog/2025/11/11/ingress-nginx-retirement/)。
- GitHub 仓库会改成只读，留作参考[[5]](https://www.kubernetes.io/blog/2025/11/11/ingress-nginx-retirement/)。
- 已有的部署不会因此坏掉[[5]](https://www.kubernetes.io/blog/2025/11/11/ingress-nginx-retirement/)，Helm chart 和容器镜像这些已有制品仍可获取[[5]](https://www.kubernetes.io/blog/2025/11/11/ingress-nginx-retirement/)。
- 建议用户迁移到 Gateway API，作为 Ingress 的现代替代[[5]](https://www.kubernetes.io/blog/2025/11/11/ingress-nginx-retirement/)。

「已有的部署不会坏」这句话容易让人放松。它说的是明天照常运行，没说一年后照样安全。不再修安全漏洞的组件，是一个风险随时间增长的组件：每一个之后发现的漏洞，都会一直开着。

### 4.3 【厂商公告】退役公告前七个半月的那个漏洞

退役公告之前约七个半月，2025 年 3 月 24 日，ingress-nginx 的维护者为一批严重漏洞发布了补丁版本 v1.12.1 和 v1.11.5，这些漏洞可能让攻击者轻易接管 Kubernetes 集群[[6]](https://kubernetes.io/blog/2025/03/24/ingress-nginx-cve-2025-1974/)。当天公布了五个漏洞，都可以通过安装当天的补丁修复[[6]](https://kubernetes.io/blog/2025/03/24/ingress-nginx-cve-2025-1974/)。

最严重的一个是 CVE-2025-1974，CVSS 评分 9.8。Pod 网络上的任何东西，都能通过 ingress-nginx 的 Validating Admission Controller 功能，利用配置注入漏洞[[6]](https://kubernetes.io/blog/2025/03/24/ingress-nginx-cve-2025-1974/)。它之所以严重到能接管集群，是因为权限：默认情况下 ingress-nginx 能访问全集群的 Secret，一般配置注入漏洞就足以让有权限创建 Ingress 的用户或实体接管集群；叠加 CVE-2025-1974 后，Pod 网络上的任何实体无需凭据或管理权限就有可能接管整个集群[[6]](https://kubernetes.io/blog/2025/03/24/ingress-nginx-cve-2025-1974/)。如果不能马上升级，关掉 Validating Admission Controller 功能可以明显降低风险[[6]](https://kubernetes.io/blog/2025/03/24/ingress-nginx-cve-2025-1974/)。

从 2025-03-24 的补丁到 2025-11-11 的退役公告，间隔 232 天（复算）。

![入口控制器在度量表上的一行：维护状态、默认权限和停止支持的日期](assets/19-traffic-mesh-gateway/fig-04.svg)

### 4.4 把入口控制器当作依赖来管

这两件事放在一起，有三个推论，都能直接写进度量表。

第一，**入口控制器是所有流量共用的依赖**。它坏了，集群外的所有请求都进不来；它有漏洞，攻击面是整个集群。SRE-15 给每个依赖记一行，入口控制器应当是度量表上最靠前的那一行。

第二，**依赖的维护状态是一个要监控的指标**。一两个人业余维护的项目，安全补丁的速度取决于这一两个人的时间。度量表里可以加一列：上游最近一次发版的日期、是否有安全响应流程、有没有宣布停止维护的日期（建议）。

第三，**默认权限决定了漏洞的爆炸半径**。同一个配置注入漏洞，如果控制器只能读自己命名空间的 Secret，后果就小得多。检查入口控制器的 RBAC，是迁移之外现在就能做的事（建议）。

迁移本身按第 2.5 节的顺序做。迁过去以后，第 3 章讲的角色分权会顺带收紧权限：应用开发者只能改 HTTPRoute，不能再往入口里塞任意配置。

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

如果整体超时只有 5 秒，算式就变了：5 ÷ 2 = 2.5，只能完整跑完 2 次尝试，第 3 次跑到一半就被整体超时截断，配置里写的「重试 3 次」实际上最多只有 1 次完整重试。重试次数、单次超时和整体超时三个数要一起算：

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

这条限制对演练（SRE-16）有直接影响：想在网格里注入延迟，验证「超时 + 重试」能不能扛住，不能在同一个 VirtualService 上同时写故障和重试。一个做法（建议）是在调用方的路由上配重试和超时，在被调用方的路由上注入故障，让两者分别生效；演练前先确认注入真的生效了，否则演练的结论是「护栏有效」，实际上故障根本没发生。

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

被动检查只能看到真实请求的结果，主动检查是代理自己定时去探。Envoy 支持 HTTP 健康检查，向上游发 HTTP 请求，默认期待 200 响应[[31]](https://www.envoyproxy.io/docs/envoy/latest/intro/arch_overview/upstream/health_checking)；也支持 gRPC 健康检查[[31]](https://www.envoyproxy.io/docs/envoy/latest/intro/arch_overview/upstream/health_checking)。两者一起用时，常见做法是把主动检查的间隔设长，避免大量探测流量[[31]](https://www.envoyproxy.io/docs/envoy/latest/intro/arch_overview/upstream/health_checking)，主要靠被动的离群检测发现问题。

在连接清理上，启用主动或被动健康检查后，Envoy 的 HTTP/1.1、HTTP/2 等连接池在主机转为不可用时默认就会关闭到该主机的全部连接池连接；而对 L4 的 tcp_proxy 长连接，则需要开启 close_connections_on_host_health_failure，才能在主机被健康检查或离群检测判为不健康时立即关闭已有连接[[32]](https://www.envoyproxy.io/docs/envoy/latest/api-v3/config/cluster/v3/cluster.proto)。

熔断和离群检测处理的是「对方坏了」。网格还接手了另一件原来写在应用里的事：确认对方是谁。

## 第 8 章 · mTLS 和工作负载身份

### 8.1 网格把双向 TLS 变成默认

服务之间要加密，还要确认对方是谁，原来靠每个服务自己配证书。网格把这件事接了过来。Linkerd 自动给所有被网格管理的应用之间的通信启用双向 TLS[[26]](https://linkerd.io/2/features/)。Istio 可以按命名空间配 PeerAuthentication 策略，例如要求命名空间 foo 里的所有工作负载都用双向 TLS，模式为 STRICT[[33]](https://istio.io/latest/docs/concepts/security/)。

证书也由网格管。Linkerd 控制面里有一个叫 identity 的证书颁发机构[[34]](https://linkerd.io/2/features/automatic-mtls/)；每张证书绑定到所在 Pod 的 Kubernetes ServiceAccount 身份[[34]](https://linkerd.io/2/features/automatic-mtls/)；这些证书 24 小时后过期，并自动轮换[[34]](https://linkerd.io/2/features/automatic-mtls/)。Istio 这边，和每个 Envoy 一起运行的 agent 与 istiod 协作，大规模地自动轮换密钥和证书[[33]](https://istio.io/latest/docs/concepts/security/)。

### 8.2 身份是什么：SPIFFE

「这个请求来自哪个服务」需要一个和 IP 无关的身份，因为 Pod 的 IP 随时在变。SPIFFE 是给这件事定的标准：它给组织里的工作负载提供一个一等的身份框架[[35]](https://spiffe.io/docs/latest/spiffe-about/overview/)，给工作负载颁发身份文档，工作负载用它向别的工作负载证明自己，例如建立 TLS 连接，或者签发和验证 JWT[[35]](https://spiffe.io/docs/latest/spiffe-about/overview/)。

几个概念[[36]](https://spiffe.io/docs/latest/spiffe-about/spiffe-concepts/)：

- **SPIFFE ID**：唯一标识一个工作负载的字符串，格式是 spiffe://信任域/工作负载标识[[36]](https://spiffe.io/docs/latest/spiffe-about/spiffe-concepts/)。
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

SRE-02 的度量表记的是目标和现状，SRE-15 的度量表记的是每个依赖的护栏。这一张记的是护栏在平台上实际怎么配：同一条护栏，写在代码里和写在网格里，表上的值可能不一样，以实际生效的那一层为准。SRE-20 讲这些配置本身怎样用代码管理、怎样评审和推送，这张表的每一列，都可以从配置仓库里自动生成（建议）。

## 第 12 章 · 反模式与边界

### 12.1 反模式

| 反模式 | 现象 | 原因 | 改法 |
|---|---|---|---|
| 应用和网格都按次数重试 | 下游一抖，负载翻 16 倍 | 两层重试相乘 | 只留一层；两层都开时至少一层用预算（第 6.4 节） |
| 入口网关也重试 | 所有下层的重试再乘一次 | 网关在最外层 | 网关不重试，或只重试幂等的 GET |
| 整体超时短于重试所需时间 | 「重试 3 次」实际只有 1 次 | 三个超时数分开写 | 按第 6.2 节的公式一起算 |
| 熔断参数照抄示例 | 并发稍高就大量 503，下游正常 | 示例的上限是 1 | 按下游可承受并发定上限 |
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
- **ingress-nginx 的时间表以公告为准**：尽力而为的维护到 2026 年 3 月[[5]](https://www.kubernetes.io/blog/2025/11/11/ingress-nginx-retirement/)。之后的状态以项目方的最新说明为准。
- **控制面不可用时的行为是推论**：本文根据 xDS 的 NACK 和最终一致的描述推出「已有配置继续生效」，不同网格实现的细节不同，要用演练确认。
- **本篇不比较各家网格的优劣**，只讲每类机制该记什么。选型时用 Gateway API 的一致性结果和自己的压测数据，nginx-devops 系列的 [cloud/08 生态篇](https://zyaochen.github.io/nginx-devops/cloud/08-landscape/) 有网关实现的横向梳理。

这些边界之内，前面各章的做法可以排成一张逐项打勾的清单。

## 第 13 章 · Runbook：评审一套网关和网格配置

按下面的顺序过一遍，每一项写下结果和日期。

### 13.1 入口

- [ ] **列出入口控制器**：用标签选择器查集群里是否在用 ingress-nginx，例如 kubectl get pods --all-namespaces --selector app.kubernetes.io/name=ingress-nginx（需要集群管理员权限）[[5]](https://www.kubernetes.io/blog/2025/11/11/ingress-nginx-retirement/)。判定：度量表里每个入口控制器有一行，写明上游维护状态。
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

清单跑完，流量层的每一项护栏都有了实际生效的值、最坏情况的倍数和负责改它的人。这些配置本身还要像代码一样被管理：写在哪个仓库、谁评审、怎么推送、推错了怎么回滚，这是 SRE-20 的内容。

## 延伸阅读

- 📎 [SRE-09｜地基｜变更是头号故障源：发布、灰度、回滚与冻结](./09-change-management.md)：灰度和分批推送
- 📎 [SRE-13｜韧性｜流量调度与故障切换：DNS、Anycast、全局负载均衡与切流](./13-traffic-failover.md)：入口之前的切流
- 📎 [SRE-15｜韧性｜依赖治理：超时、重试预算、熔断、降级与亚稳态故障](./15-dependency-governance.md)：护栏本身的原理
- 📎 [SRE-16｜韧性｜演练与混沌工程：从 game day 到持续验证](./16-chaos-drills.md)：控制面和节点代理的演练
- 📎 [SRE-18｜云原生｜Kubernetes 时代的 SRE：控制循环、声明式与工作负载生命周期](./18-kubernetes-sre.md)：控制循环和工作负载生命周期
- 📎 [SRE-20｜云原生｜一切即代码：IaC、GitOps、策略即代码与平台工程](./20-everything-as-code.md)：网格和网关配置怎样用代码管理
- 📎 [nginx-devops cloud/03：Gateway API](https://zyaochen.github.io/nginx-devops/cloud/03-gateway-api/)：Gateway API 在 NGINX 上的实现细节
- 📎 [nginx-devops cloud/05：证书](https://zyaochen.github.io/nginx-devops/cloud/05-certificates/)：网关层的证书配置和轮换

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

[5] Kubernetes. Ingress NGINX Retirement: What You Need to Know (2025) [https://www.kubernetes.io/blog/2025/11/11/ingress-nginx-retirement/](https://www.kubernetes.io/blog/2025/11/11/ingress-nginx-retirement/)

[6] Tabitha Sable (Kubernetes Security Response Committee). Ingress-nginx CVE-2025-1974: What You Need to Know. Kubernetes Blog (2025) [https://kubernetes.io/blog/2025/03/24/ingress-nginx-cve-2025-1974/](https://kubernetes.io/blog/2025/03/24/ingress-nginx-cve-2025-1974/)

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
