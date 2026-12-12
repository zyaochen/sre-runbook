# SRE-13｜韧性｜流量调度与故障切换：DNS、Anycast、全局负载均衡与切流

> **一句话**：切流是闭环里见效最快的止损手段，但每一层的生效时间和失效方式不同：DNS 受 TTL 和不守 TTL 的解析器限制；Anycast 靠 BGP 收敛，会打断长连接，配置错时会把服务一起撤掉；L4 用一致性哈希和连接追踪少打断连接；L7 按负载分配并用 lame duck 优雅摘除。健康检查要聚合判断、防全体误判；切走之前先确认目的地有容量；控制面坏了时数据面要能保持静态。
>
> 🎯 **这篇文档解决什么问题**：事故里决定切流以后，常见的情形是：改了 DNS，十几分钟后还有流量打到坏的区域；实例下线时一批请求报错；健康检查把所有站点同时判成不健康；流量切过去以后，接收的区域也被压垮；切流工具本身依赖的控制面正好坏了。这篇从 DNS、Anycast、L4、L7 四层讲切流的机制和生效时间，讲优雅摘除、健康检查的聚合、疏散前的容量核对，再读三起入口层的公开事故。
>
> 使用方式：第 1–3 章讲 DNS 和 Anycast；第 4–6 章讲 L4、L7 和优雅摘除；第 7–8 章讲健康检查和区域疏散，最常用；第 9–10 章讲公开事故和度量表。要做一次区域切流，直接翻第 12 章的清单。读前最好知道 SRE-10 的容量水位和 SRE-12 的可用区隔离。文中公开数据核对于 2026 年 11 月。

## 导读 · 先给结论

- **切流是事故时最快见效的止损手段，但每一层的生效时间和失效方式都不同**。DNS 要等 TTL 过期，且并非所有解析器都遵守权威服务器设定的 TTL [[1]](https://sre.google/sre-book/load-balancing-frontend/)；Anycast 让流量自动流向最近的数据中心 [[2]](https://blog.cloudflare.com/a-brief-anycast-primer/)，但长连接会遭遇难以预料的中断 [[3]](https://datatracker.ietf.org/doc/html/rfc4786)；L7 通过 lame duck 状态在 1–2 个 RTT 内通知客户端 [[4]](https://sre.google/sre-book/load-balancing-datacenter/)。
- **请求的成本差异决定了负载均衡的方式**。Google 的生产服务里最贵的请求 CPU 成本可达最便宜的 1000 倍以上 [[4]](https://sre.google/sre-book/load-balancing-datacenter/)；简单轮询会让最忙和最闲的后端 CPU 相差 2 倍 [[4]](https://sre.google/sre-book/load-balancing-datacenter/)，加权轮询明显缩小了差距 [[4]](https://sre.google/sre-book/load-balancing-datacenter/)。
- **健康检查要聚合判断，要防全体误判**。Route 53 汇总全球检查器的结果，超过 18% 报告健康时才认为端点健康 [[5]](https://docs.aws.amazon.com/Route53/latest/DeveloperGuide/dns-failover-determining-health-of-endpoints.html)；不健康的后端回错误比正常处理还快，会被客户端不断轰炸 [[4]](https://sre.google/sre-book/load-balancing-datacenter/)。
- **切走之前先确认目的地有容量，切流工具本身不要依赖控制面**。示意：三个可用区平时各跑 60%，疏散一个，剩下两个就到 90%，AWS 的做法是三个可用区时总容量超配 50% [[6]](https://builder.aws.com/content/3K9SiqiJ369TGkkGzqPM95BuYWI/static-stability-using-availability-zones)；AWS 2021 年 12 月 Route 53 API 受损 7 小时，但已有的 DNS 记录和应答不受影响 [[7]](https://aws.amazon.com/message/12721/)。
- **入口层的配置错误会一起把服务撤掉**。Meta 2021 年 10 月一条评估骨干容量的命令断开了全球骨干网的所有连接 [[8]](https://engineering.fb.com/2021/10/05/networking-traffic/outage-details/)，各接入站点都判定自己不健康并撤销 DNS 的 BGP 通告 [[8]](https://engineering.fb.com/2021/10/05/networking-traffic/outage-details/)，全球解析器的查询涨到平时的 30 倍 [[9]](https://blog.cloudflare.com/october-2021-facebook-outage/)。

本篇讲"闭环"里最常用的执行动作：把流量从坏的副本挪到好的副本。SRE-07 讲过先止损的决策，这里给出每一层的机制、时间和局限。SRE-14 会讲为什么数据最难跟着切。

![四层切流：越往外覆盖越大，生效越慢](assets/13-traffic-failover/fig-01.svg)

## 第 1 章 · 切流是最快的止损，但每一层生效时间不同

每个网络分层都有一套独立的切流机制，覆盖面越大、速度越慢、越难撤回；越靠内越快越精细，但要求每个参与的组件配合得更紧密。对照四层的切换靠什么、生效时间由什么决定、典型的失效方式。

### 1.1 四层切流的速度与代价

DNS 层是最外层的控制，权威服务器无法直接清除互联网上解析器的缓存，所以 DNS 记录需要用相对较低的 TTL 来限制变更的传播时间 [[1]](https://sre.google/sre-book/load-balancing-frontend/)。但问题是，并非所有解析器都遵守权威服务器设定的 TTL 值 [[1]](https://sre.google/sre-book/load-balancing-frontend/)；即使把 TTL 设得很短，部分缓存仍然会保留"已过期"的记录，使得不守规则的解析器上的客户端无法及时收到变更。DNS 应答还要放得进 RFC 1035 定义的 512 字节上限 [[1]](https://sre.google/sre-book/load-balancing-frontend/)，这限制了单个应答能返回的地址数量。

Anycast 让切流的决定权交给了网络路由。把同一个服务地址在两个或更多分散的位置通告给路由系统 [[3]](https://datatracker.ietf.org/doc/html/rfc4786)，多台机器共享一个 IP [[2]](https://blog.cloudflare.com/a-brief-anycast-primer/)，网络会自动把请求流向最近的位置。一个数据中心下线，流量就自动流向下一个最近的 [[2]](https://blog.cloudflare.com/a-brief-anycast-primer/)——看起来自动无缝，但对长时间运行的连接来说，故障模式比单播的"目的不可达"更复杂 [[3]](https://datatracker.ietf.org/doc/html/rfc4786)。路由变了以后，同一条连接的不同包可能落到不同的 Anycast 节点，而状态不在那里。

L4 负载均衡只关心连接，不管请求的轻重。Google 的 Maglev 通过一致性哈希和连接追踪来减少故障对面向连接协议的冲击 [[10]](https://www.usenix.org/system/files/conference/nsdi16/nsdi16-paper-eisenbud.pdf)。连接追踪用一个固定大小的哈希表，把五元组映射到后端 [[10]](https://www.usenix.org/system/files/conference/nsdi16/nsdi16-paper-eisenbud.pdf)；后端列表变化时，同一条连接的所有包仍然去往同一个地方。Maglev 单机能用小包打满 10Gbps [[10]](https://www.usenix.org/system/files/conference/nsdi16/nsdi16-paper-eisenbud.pdf)，用原生 Linux 网络栈时的吞吐不到内核旁路的 30% [[10]](https://www.usenix.org/system/files/conference/nsdi16/nsdi16-paper-eisenbud.pdf)。

L7 负载均衡看的是请求。后端进入 lame duck 状态后会向活跃客户端广播通知停发新请求，非活跃客户端则通过周期性 UDP 健康检查获知，该信息通常在 1 到 2 个 RTT 内传播到所有客户端 [[4]](https://sre.google/sre-book/load-balancing-datacenter/)——最快的一层。

从 DNS 到 L7，一次切换能挪动的范围越来越小，粒度越来越细，生效也越来越快。四层放在一张表里：

| 层 | 切流靠什么 | 生效时间由什么决定 | 一次挪动的粒度 | 典型失效 |
|---|---|---|---|---|
| DNS | 改记录、健康检查自动摘除 | 检测时间 + TTL + 不守 TTL 的解析器 | 一个解析器背后的所有用户 | 长尾解析器迟迟不切 |
| Anycast | 撤销或恢复 BGP 通告 | 路由收敛 | 一段网络路径上的所有用户 | 长连接中断；所有站点一起撤 |
| L4 | 后端列表变化、一致性哈希 | 负载均衡器的健康检查 | 一条连接 | 后端变化打断连接 |
| L7 | lame duck、按负载分配 | 1 到 2 个 RTT | 一个请求 | 健康检查误判、错误回得太快 |

表里最右一列是后面几章的主题。越靠外，一次切换挪走的用户越多，事故时越能一把止损，切错了的代价也越大。

### 1.2 越往外层越难精确控制

越靠外层，切流就越依赖别人实现的东西：运营商和公共服务的解析器、其他网络的 BGP 路由、各种版本的客户端。权威服务器也可以用 anycast 地址，让 DNS 查询自动流向最近的服务器 [[1]](https://sre.google/sre-book/load-balancing-frontend/)；但这又多了一层变数。内层的切流靠自己的代码，L7 的 lame duck 状态、readiness 探针、preStop 钩子都在自己手里。外层的每一步都隔着别人：DNS 改了记录，要等解析器的缓存过期，解析器守不守 TTL、客户端会不会自己再缓存一层，都不归你管；Anycast 撤了通告，流量去哪由别人的路由决定。所以外层切流的生效时间只能实测，不能从配置推出来。

### 1.3 切流的前提是另一个副本健康且有容量

SRE-07 讲过事故里先止损的决策。切流是止损的一种，但切流只有在目的地健康、有容量接得住时才有效。把流量从一个坏站点切到一个已经快过载的站点，等于把一处故障变成两处。SRE-12 讲的静态稳定在这里直接用得上：三个可用区时总容量要超配 50%，一个可用区故障，剩下两个才接得住 [[6]](https://builder.aws.com/content/3K9SiqiJ369TGkkGzqPM95BuYWI/static-stability-using-availability-zones)。第 8 章要讲这个核对。

四层各有各的时钟。最外层的 DNS 覆盖最广、最常被当成切流手段，它的时钟最不受自己控制。

## 第 2 章 · DNS：TTL 是缓存上限，解析器不一定遵守

DNS 记录的 TTL（生存时间）决定了递归解析器要等多久才会重新查询权威服务器。核心问题是：权威服务器无法主动推送变更给全互联网的缓存。一旦某个解析器缓存了一条记录，权威服务器就彻底失去了控制力。这就是为什么 DNS 记录需要相对较低的 TTL [[1]](https://sre.google/sre-book/load-balancing-frontend/)——把能控制的时间窗口压小一点。「较低」没有标准值：太低，权威服务器要接更多查询，权威服务器自己出问题时缓存也撑不了多久；太高，故障转移就慢。

但还有一个致命问题：并非所有解析器都遵守 TTL [[1]](https://sre.google/sre-book/load-balancing-frontend/)。不守规则的解析器会把记录缓存得比 TTL 更久，客户端和操作系统也可能自己再缓存一层。即使把 TTL 设得很短，仍然会有一部分用户继续用旧记录。DNS 切流的时间由三部分组成：检测延迟（从后端故障到判定为不健康的时间）+ TTL（守规则的缓存过期时间）+ 不守规则的解析器的"任意行为"。最后这一项没有上限。

用示意数字算一下最慢的时间上限。假设健康检查每 30 秒探测一次后端，连续 3 次失败才判定为不健康，检测最慢要 90 秒。如果 TTL 设成 300 秒，遵守规则的客户端最慢要 390 秒（6 分钟半）才会收到变更并切过来。如果把 TTL 改成 60 秒，上限缩短到 150 秒（2.5 分钟）。如果把健康检查改成每 10 秒一次、TTL 60 秒，上限是 90 秒（1.5 分钟）。这三个数都只算了守规则的那部分。不守 TTL 的解析器没有上限，它们背后的用户多久切过来，只能在真实切换时看旧地址上的流量多久降到零。

![DNS 切流的时间 = 检测时间 + TTL，不守 TTL 的客户端没有上限](assets/13-traffic-failover/fig-02.svg)

DNS 的缓存机制也能降低流量压力并提升容灾能力。如果所有解析器都实现了负缓存（缓存"不存在"的域名或资源记录的信息），就可以省掉互联网上相当大比例的 DNS 流量 [[11]](https://www.rfc-editor.org/rfc/rfc2308)。Serve-stale 机制让递归解析器无法联系权威服务器时，仍然能用已过期但相关的缓存数据来生成答案 [[12]](https://www.rfc-editor.org/rfc/rfc8767)——这能提高 DNS 对权威服务器故障的容灾能力。这也说明 TTL 有另一面：权威服务器自己不可用时，TTL 越短，缓存越早过期，用户越早解析不出地址；serve-stale 正是为这种情况准备的。TTL 定多短，要同时考虑「切流要多快」和「权威服务器坏了能撑多久」。

DNS 应答还要放得进 RFC 1035 定义的 512 字节 UDP 包限制 [[1]](https://sre.google/sre-book/load-balancing-frontend/)。这限制了单个应答能返回的 IP 地址数量。所以 DNS 适合把用户分到几个区域入口，不适合在一个区域里挑具体的机器，后者交给 L4 和 L7。

TTL 本身也是一条要等缓存过期才生效的记录。把 TTL 从 3600 秒降到 60 秒，已经缓存了旧记录的解析器，要等原来那 3600 秒过完才会拿到新的 TTL。所以计划内的切换要提前至少一个旧 TTL 降下来；事故时才想起降 TTL，第一个小时里它不起作用。反过来，TTL 长期压得很低也有成本。示意：假设有 10 万个解析器在缓存某条记录，每个解析器每个 TTL 周期回源一次，TTL 3600 秒时权威服务器每秒约 28 次查询，300 秒时约 333 次，60 秒时约 1,667 次，30 秒时约 3,333 次。TTL 每缩短一半，回源查询就翻一倍，权威服务器的容量要按最短的 TTL 来备。

DNS 切流的度量表包括：现在设定的 TTL、当前的健康检查间隔和失败阈值、上次实测的"守 TTL"的客户端占比、历史上最慢的一次切流用时。最后两项只能靠演练测：切换后盯着旧地址上的流量，记下降到 50%、95%、99% 各用了多久。只按 TTL 报「切流 30 秒」，漏掉的就是长尾。示意：99% 的用户 2 分钟内切过来，剩下 1% 要 2 小时，对总量来说不起眼，落到某个地区、某个运营商身上，就是那里的用户整整两小时连不上。

还要注意 DNS 切流挪动的是新连接。已经建立的长连接不会因为记录变了就断开，它们要等连接自己结束，或者由 L7 层主动通知客户端重连，第 6 章会讲怎么做。

DNS 的生效时间由别人的缓存决定，自己能控制的只有检测时间和 TTL，长尾只能实测。时间要求紧的切换，要往里走一层：Anycast 不用等缓存过期，撤一条通告就能把一个站点的流量挪走，它的问题出在另一边。

## 第 3 章 · Anycast：BGP 帮你切流，也会把服务一起撤掉

Anycast 是在两个或更多分散的地理位置把同一个服务地址提供给路由系统 [[3]](https://datatracker.ietf.org/doc/html/rfc4786) 的做法。多台地理位置分散的机器共享一个 IP 地址 [[2]](https://blog.cloudflare.com/a-brief-anycast-primer/)。这样做的好处是：每台机器通过 BGP 通告同一个 IP，网络路由基于最短路径自动把流量转向最近的位置。一个数据中心故障，它停止 BGP 通告，流量就自动流向下一个最近的 Anycast 节点 [[2]](https://blog.cloudflare.com/a-brief-anycast-primer/)。看起来自动无缝，不需要任何人工干预或等待 TTL 过期。这就是 Anycast 的吸引力。

问题是：Anycast 对长连接的失效方式比单播的"目的不可达"更复杂 [[3]](https://datatracker.ietf.org/doc/html/rfc4786)。TCP 连接是有状态的；连接的三次握手发生在某个 Anycast 节点，连接状态——窗口大小、序列号、缓冲区——存储在那个节点。如果 BGP 路由拓扑突然变化，同一条连接的后续包可能被网络路由到另一个 Anycast 节点。那个节点收到的是一个"陌生"的 TCP 包（来自它不认识的序列号），它要么丢掉要么回复 RST，连接就断了。这很难调试，因为应用层看到的就是无缘无故的连接重置。持续时间长的 TCP 连接和 gRPC 长连接受影响最大。

更糟糕的是：Anycast 和自动健康判断绑在一起时。Meta 的 DNS 服务设计有一个逻辑：当 DNS 服务器自己连不上任何数据中心时，就撤销 BGP 通告 [[8]](https://engineering.fb.com/2021/10/05/networking-traffic/outage-details/)。单看一个站点，这个逻辑没错：连不上后端，就不该再吸收流量。可网络发生全局故障时，所有站点会在同一时刻得出同一个结论。

2021 年 10 月 4 日就发生过这样的事。Meta 的骨干网团队在做例行维护，执行了一条旨在评估全局骨干容量的命令。这条命令意外地断开了全球骨干网的所有连接 [[8]](https://engineering.fb.com/2021/10/05/networking-traffic/outage-details/)。所有 Meta 的数据中心突然都无法互相通信。位于各个小型接入站点的权威 DNS 服务器发现自己连不上数据中心，于是每一个都按照设计逻辑撤销了自己的 BGP 通告。结果是：全球都无法解析 Meta 的域名 [[8]](https://engineering.fb.com/2021/10/05/networking-traffic/outage-details/)。

解析不出地址的客户端和应用开始反复重试。Cloudflare 观察到，它的公共解析器收到的 Facebook 相关查询涨到了平时的 30 倍 [[9]](https://blog.cloudflare.com/october-2021-facebook-outage/)。这就是本篇说的「全体误判」：每个站点单独看都合理的判断，在全局故障时同时触发，合起来把整个服务撤掉了。

![一条命令断开骨干网，各站点按设计撤销通告，全球解析失败](assets/13-traffic-failover/fig-03.svg)

Cloudflare 2020 年 7 月 17 日的事故是同一类问题的另一面：路由把流量送错了地方。先是纽瓦克（EWR）与芝加哥（ORD）之间的骨干链路出了问题 [[13]](https://blog.cloudflare.com/cloudflare-outage-on-july-17-2020/)，引起亚特兰大（ATL）与华盛顿特区（IAD）之间的骨干拥塞 [[13]](https://blog.cloudflare.com/cloudflare-outage-on-july-17-2020/)。为了缓解拥塞，工程师想把亚特兰大的部分路由从骨干网撤掉，一行改动却开始把所有 BGP 路由泄漏进骨干网 [[13]](https://blog.cloudflare.com/cloudflare-outage-on-july-17-2020/)，骨干网上的全部流量都被送往亚特兰大 [[13]](https://blog.cloudflare.com/cloudflare-outage-on-july-17-2020/)。21:12 到 21:39 UTC 这 27 分钟里，亚特兰大吸引了来自骨干各处的流量 [[13]](https://blog.cloudflare.com/cloudflare-outage-on-july-17-2020/)，路由器很快被压垮，连在骨干上的站点随之失败 [[13]](https://blog.cloudflare.com/cloudflare-outage-on-july-17-2020/)。停用亚特兰大路由器后，流量在 21:39 UTC 开始恢复正常，21:47 UTC 前边缘服务恢复（核心数据中心随后因拥塞丢失部分日志，至 22:10 UTC 含日志与指标在内完全恢复）[[13]](https://blog.cloudflare.com/cloudflare-outage-on-july-17-2020/)。复盘里写的正确改法，是停用整条 term，而不是停用其中的 prefix-list 条件 [[13]](https://blog.cloudflare.com/cloudflare-outage-on-july-17-2020/)，一行之差，含义从「不发这些路由」变成了「什么都发」。

两起事故的入口都是 BGP，教训各有一条。Meta 的那条是：自动撤销通告要有全局下限，比如任何时刻至少保留若干个站点的通告，或者一次最多撤掉一定比例的容量，超过就停下来等人确认（建议）。Cloudflare 的那条是：改路由策略和改代码一样要有评审和分步生效，一条会影响整个骨干的改动，先在一台路由器上看效果。两条加起来，是 SRE-09 讲的变更护栏在网络入口上的样子。

Anycast 把切流交给路由，快，但长连接会断，所有站点也可能一起撤。流量进了一个数据中心之后，L4 负载均衡要在更细的粒度上决定每个包去哪台后端，而且后端变化时尽量不打断已有的连接。

## 第 4 章 · L4 负载均衡：一致性哈希让后端变化少打断连接

L4 负载均衡工作在传输层（按网络层与传输层包头转发），每到达一个包就做一次转发决策；不知道这个包属于哪个请求、请求的成本是多少，只看五元组（源 IP、源端口、目的 IP、目的端口、协议）来决定送给哪个后端。这就是问题所在：后端列表变化时，哈希映射也变化，同一连接的包可能被送到不同的后端，状态丢失导致连接重置。

Google 的 Maglev 负载均衡器通过两个技术来减少这种打断。第一个是一致性哈希，早在 1997 年就提出了 [[1]](https://sre.google/sre-book/load-balancing-frontend/)：后端的加减时，映射保持相对稳定，避免大量键重组。用示意数字看效果：10 台后端，用 hash mod N 选后端，去掉 1 台，N 从 10 变成 9，算下来约 90% 的键要换后端，可其中只有 10% 本来就在被去掉的那台上，其余 80% 是被白白挪走的。一致性哈希在理想情况下只挪被去掉那台上的 10%，剩下 90% 的连接继续去原来的后端。

第二个是连接追踪。每台 Maglev 用一个固定大小的哈希表记下五元组到后端的映射 [[10]](https://www.usenix.org/system/files/conference/nsdi16/nsdi16-paper-eisenbud.pdf)：一条连接的第一个包选定后端之后，后续的包查表就能找到同一台，后端列表变了也不受影响。两者分工不同：连接追踪管的是同一台 Maglev 上的连接；包被 ECMP 送到另一台 Maglev 时，那台的表里没有这条连接，靠的是一致性哈希让它大概率算出同一台后端。

Maglev 本身是怎么部署的呢？网络路由器用 ECMP（等成本多路径）把包均匀分发到多台 Maglev 机器，每台 Maglev 通过 BGP 通告同一个 VIP（虚拟 IP）[[10]](https://www.usenix.org/system/files/conference/nsdi16/nsdi16-paper-eisenbud.pdf)。单台 Maglev 故障或新机器上线时，ECMP 会重新分配包，一部分连接的包换到了另一台 Maglev 上，这正是上一段一致性哈希要兜住的情况。

性能方面，单台 Maglev 能用小包打满 10Gbps 链路 [[10]](https://www.usenix.org/system/files/conference/nsdi16/nsdi16-paper-eisenbud.pdf)，靠的是内核旁路；用原生 Linux 网络栈时，Maglev 一直是瓶颈，最大吞吐不到内核旁路的 30% [[10]](https://www.usenix.org/system/files/conference/nsdi16/nsdi16-paper-eisenbud.pdf)。对切流来说，这个数字的意义在于容量：L4 负载均衡器本身也要按 SRE-12 的静态稳定备余量，一台坏了，剩下的要接得住它的包。

![去掉 1 台后端：取模映射动了 90% 的连接，一致性哈希只动 10%](assets/13-traffic-failover/fig-04.svg)

后端越多，差距越大。去掉 1 台时：

| 后端数 N | hash mod N 挪动的键 | 一致性哈希（理想）挪动的键 |
|---|---|---|
| 10 | 约 90% | 10% |
| 20 | 约 95% | 5% |
| 50 | 约 98% | 2% |

取模映射几乎把所有键都挪一遍，而且后端越多挪得越彻底；一致性哈希挪动的只有被去掉那台的份额，后端越多越少。这个差别在切流时最明显：疏散一批后端、扩容一批后端，都是后端列表在变。取模映射下每变一次，大部分长连接都要重连一遍，重连本身又是一波流量冲击。

L4 负载均衡有两种回包方式。最常见的是负载均衡器看到客户端和后端的所有包；还有一种叫 Direct Server Response (DSR)，后端可以直接回复给客户端 [[1]](https://sre.google/sre-book/load-balancing-frontend/)。当请求很小、回复很大时（比如下载文件），DSR 能减少流经负载均衡器的流量。但跨二层规模化部署 DSR 时常用隧道封装，这有个代价：网络负载均衡器转发入站包给后端时，用 IPv4+GRE 等外层包头封装原包，每个包多 24 字节开销 [[1]](https://sre.google/sre-book/load-balancing-frontend/)（后端拆掉外层封装后以 VIP 直接回包给客户端），MTU 是 1500 时留给内层 IP 包的空间就只剩 1476 字节，可能触发分片。能不能用 DSR，要看回复和请求的大小比，以及网络路径上能不能放大 MTU 来避开分片。

L4 按连接分配，不看请求。连接上跑的请求成本相近时这没问题；成本差得远时，连接数均匀不等于负载均匀，L7 负载均衡解决的就是这个问题（第 5 章）。

## 第 5 章 · L7 负载均衡：按负载分，不按轮次分

L7 负载均衡能看懂请求，所以能按请求分配，还能把后端报上来的负载算进去。按请求分有多大差别？Google 的生产服务里，最贵请求的 CPU 成本可达最便宜的 1000 倍以上 [[4]](https://sre.google/sre-book/load-balancing-datacenter/)。

设想一个后端同时处理便宜的缓存查询和昂贵的扫描。简单轮询按顺序把请求一个个发给后端，请求数是均匀的，成本却不均匀：Google 的经验是，简单轮询下最忙和最闲的后端 CPU 能差到 2 倍 [[4]](https://sre.google/sre-book/load-balancing-datacenter/)。

最少负载轮询（Least-Loaded Round Robin）改成把新请求发给在途请求最少的后端。实践中大型服务用它，最忙的后端仍然会用到最闲的 2 倍 CPU [[4]](https://sre.google/sre-book/load-balancing-datacenter/)。原因是在途请求数只数个数，不看每个请求有多贵；后端所在机器上的其他负载，它也看不到。

加权轮询（Weighted Round Robin）让后端在应答里报告自己的负载，客户端据此给每个后端算一个权重，按权重分配请求，比如后端 A 拿 50 个请求时后端 B 只拿 30 个。Google 的结论是，它在实践中效果很好，明显缩小了最忙和最闲后端之间的差距 [[4]](https://sre.google/sre-book/load-balancing-datacenter/)。

三种策略的均衡效果对比如下：

![请求成本差 1000 倍时，轮询会让后端 CPU 相差 2 倍](assets/13-traffic-failover/fig-05.svg)

放到切流上，这个差别决定了疏散时目的地能不能接住。按请求数均分，接收方里先满的那台会先拖慢；按后端报告的负载分，流量会自动绕开已经热起来的后端。

权重还要处理机器不同的问题。同一个数据中心里 CPU 性能不一，同一个请求在不同机器上的工作量也不同，Google 用 GCU 这类标准化的计算单位做换算 [[4]](https://sre.google/sre-book/load-balancing-datacenter/)，不然「CPU 用了 50%」在两台机器上不是一回事。

规模大的时候，每个客户端连接到所有后端不现实——连接数会爆炸。所以 L7 负载均衡通常用子集：每个客户端连接到 20 到 100 个后端的一个子集 [[4]](https://sre.google/sre-book/load-balancing-datacenter/)，不是全部。这样既保证了冗余，也控制了开销。用确定性子集选择算法能做到很好的分布：300 个客户端、300 个后端、每个客户端连 10 个，结果是每个后端接收完全相同数量的连接 [[4]](https://sre.google/sre-book/load-balancing-datacenter/)（300 × 10 / 300 = 每个后端 10 条连接）。

子集在切流时有一个容易漏算的后果。示意：300 个客户端各连 300 个后端中的 10 个，后端平均分在 3 个可用区。疏散一个可用区，100 个后端一起离开，每个客户端的子集平均只剩 2/3，约 6.7 个后端，剩下的每个后端负载变成原来的 1.5 倍；同时全系统 3,000 条连接里约 1,000 条要在同一时刻重建。连接重建要握手、要鉴权，这一波本身就是一次负载尖峰。所以疏散不宜一刀切，用权重分几步挪，给连接重建留出时间，Slack 把「排流和恢复都必须渐进」写进了设计目标[[14]](https://slack.engineering/slacks-migration-to-a-cellular-architecture/)，用的也是权重。子集大小也影响这件事：Google 通常用 20 到 100 个后端的子集，但合适的大小取决于服务的行为 [[4]](https://sre.google/sre-book/load-balancing-datacenter/)，子集越小，一次疏散后每个客户端剩下的后端越少，越容易出现个别客户端只剩一两个后端的情况。

有个常见的坑叫流量黑洞（sinkhole）。坏掉的后端回错误往往比正常处理请求还快，示意：正常请求 100 毫秒，坏后端 1 毫秒就回一个错误。按在途请求数分配时，这台后端的在途请求总是最少，于是分到的请求最多，坏后端反而吸走了大部分流量。SRE 书的办法是把错误也算作活跃请求，让快速失败的后端看起来是满载的[[4]](https://sre.google/sre-book/load-balancing-datacenter/)。

后端不只会坏，也会被主动下线。下线的顺序错了，同样会把请求送进一台正在退出的进程。

## 第 6 章 · 优雅摘除：先停止接新请求，再退出

实例下线时有个顺序问题。如果直接杀掉进程，那些在途的请求会丢失。所以需要优雅摘除（graceful drain）：先通知客户端不要再发新请求，给在途请求时间完成，然后再退出。

### 6.1 Lame duck 和两个 RTT

L4 和 L7 都需要实现这个流程。后端进程收到 SIGTERM 信号后进入 lame duck 状态，这是一个标志告诉客户端"我要关了，不要给我新请求"。Google SRE 书描述的关闭步骤从调度器向后端发送 SIGTERM 开始 [[4]](https://sre.google/sre-book/load-balancing-datacenter/)，后端进入 lame duck，客户端把请求逐步挪走，在途请求完成后进程再退出。

信息怎么传到客户端？在 Google 的 RPC 实现里，后端进入 lame duck 后会直接向所有活跃客户端广播这一状态，没有活跃 TCP 连接的非活跃客户端则通过定期 UDP 健康检查获知。这个信息通常在 1 到 2 个 RTT 内传到所有客户端 [[4]](https://sre.google/sre-book/load-balancing-datacenter/)。RTT 在同一个数据中心内很短（示意：1 毫秒量级），所以 lame duck 是四层切流里最快的一层。客户端收到不健康信号后就停止向这个后端发新请求，只等在途的请求完成。

### 6.2 Kubernetes 的三阶段流程

Kubernetes 里没有 lame duck 这个词，同样的事分给了几个机制。

第一阶段是摘流量。readiness 探针决定一个容器是否准备好接流量 [[15]](https://kubernetes.io/docs/concepts/workloads/pods/pod-lifecycle/)。正常运行时 readiness 返回成功，Pod 在 Service 的 endpoint 列表里。readiness 探针一旦失败，EndpointSlice 控制器就把这个 Pod 的 IP 从所有匹配 Service 的 EndpointSlice 里摘掉 [[15]](https://kubernetes.io/docs/concepts/workloads/pods/pod-lifecycle/)。要注意「摘掉」是控制面的动作，它要传到每个节点上的转发规则和每个负载均衡器，中间有一段时间，这段时间里新请求还可能进来。

第二阶段是等在途请求。preStop 钩子在容器进入 Terminated 状态前运行 [[15]](https://kubernetes.io/docs/concepts/workloads/pods/pod-lifecycle/)。常见的用法是在这里睡一段时间，覆盖上面说的摘除传播时间，再加上在途请求的完成时间。示意：摘除传播要几秒，请求通常 100 毫秒内完成，睡 5 秒够用；有请求要跑 10 秒，就得睡得更久。

第三阶段是退出。preStop 结束后容器进程收到 SIGTERM；整段优雅终止有一个期限 terminationGracePeriodSeconds，默认 30 秒 [[15]](https://kubernetes.io/docs/concepts/workloads/pods/pod-lifecycle/)，超过就被强制杀掉 [[15]](https://kubernetes.io/docs/concepts/workloads/pods/pod-lifecycle/)。这个宽限期是最后的兜底。正常情况下在 preStop 的睡眠时间内完成；但如果应用响应不了 SIGTERM，或者某个请求卡住了，这个强制杀掉的机制保证了 Pod 最终会被回收，不会进程僵尸化。

实例下线的三个阶段和对应的信号流如下所示：

![实例下线三步：先摘流量，再等在途请求，最后退出](assets/13-traffic-failover/fig-06.svg)

有一个特殊情况：如果容器配置了 startup 探针，那么 liveness 和 readiness 探针在 startup 成功前不会执行 [[15]](https://kubernetes.io/docs/concepts/workloads/pods/pod-lifecycle/)。这保证了启动慢的应用有完整的初始化时间，不会在初始化完成前就被 liveness 探针误判为不健康而重启。

### 6.3 网关和代理的健康检查

在网关或反向代理层面，Envoy 支持多种健康检查类型：HTTP、gRPC、L3/L4，每种都可配置检查间隔、判定失败所需的次数等 [[16]](https://www.envoyproxy.io/docs/envoy/latest/intro/arch_overview/upstream/health_checking)。这样网关就能定期检测后端的状态，把故障的或正在下线的后端摘掉。

后端也可以主动让 Envoy 摘掉自己：健康检查返回非预期或不可重试的状态码时，Envoy 会立即把这个后端标记为不可用 [[16]](https://www.envoyproxy.io/docs/envoy/latest/intro/arch_overview/upstream/health_checking)，不用等连续几次失败。应用知道自己快要关了，就让健康检查接口先失败，这就是 Envoy 版的 lame duck。

### 6.4 顺序为什么重要

顺序是：摘流量 → 等在途请求 → 退出。每一步的作用是：

- 摘流量靠 readiness 失败或 health check 失败，让负载均衡器不再发新请求给这个实例。
- 等请求靠 preStop 钩子的睡眠和应用处理请求的时间，给在途请求完成的机会。
- 退出是应用响应 SIGTERM 自然退出，或者超过 terminationGracePeriodSeconds 被强制杀掉。

顺序反了会出问题。如果先退出再摘流量，客户端还在发请求时后端已经没了，请求立即失败。如果先摘流量但等待时间设太短，readiness 返回失败后马上转身就杀进程，请求还在处理就被中断了，同样是丢失。如果 preStop 睡眠时间过长，terminationGracePeriodSeconds 太短，应用可能还没处理完请求就被强制杀掉。

数值上的约束只有一条：preStop 睡眠 + 应用收到 SIGTERM 后处理完在途请求的时间，要小于 terminationGracePeriodSeconds。示意：preStop 睡 10 秒，应用收尾最多 15 秒，宽限期就不能用默认的 30 秒以下的值，留出余量可以设 40 秒。

### 6.5 实现中的常见错误

有几个容易犯的错误需要重视。第一个是 readiness 探针返回失败，但应用进程没有把这个信号用起来。这样流量虽然摘掉了，但应用还在处理新请求，只是没人发；除非应用自己感知到 readiness 返回失败了，不然它继续正常工作。这样 preStop 睡眠时间可能不够，因为应用不知道自己要关了。正确的做法是应用程序监听 readiness 失败或收到 SIGTERM 信号，主动停止接收新请求，把已有请求处理完再退出。

第二个错误是宽限期设置得太短。如果 terminationGracePeriodSeconds 只有 5 秒，但你的 preStop 睡眠是 10 秒，那睡眠还没结束就被强制杀掉了。preStop 里的等待要有上限，固定睡几秒就退出，不要写成无限等某个条件，否则宽限期一到，进程照样被强杀，收尾一步都没做。

第三个常见情况是有状态的连接处理。某些协议（比如数据库连接、长轮询）会在一个连接上维持状态。readiness 失败摘掉流量后，新连接不会进来，但老连接还会继续交互。这类连接不会因为 endpoint 摘了就自己结束，要由应用在收到 SIGTERM 后主动通知对端（比如 HTTP/2 的 GOAWAY）或在操作边界上关闭，否则只能等宽限期到了被强杀。

第四个是没有考虑传播延迟。主动广播式的 lame duck 能在 1 到 2 个 RTT 内通知活跃客户端，但常规周期性健康检查要等探测间隔与失败阈值，Kubernetes 的端点摘除还要经控制面同步到各节点转发规则和代理，往往需要数秒。客户端或代理收到摘除信号后还需要时间停止向旧后端发新请求，所以 preStop 的睡眠时间要覆盖这段传播延迟。

### 6.6 验证优雅摘除的有效性

怎么验证优雅摘除是否工作正常？一个检查清单是：

1. 在 readiness 返回失败后，观察新请求是否还在发向这个 Pod。如果用 Envoy 或其他代理，可以看日志或指标。
2. 在 Pod 退出前，检查应用日志里是否有未完成的请求记录。如果有，说明请求被中断了。
3. 做压测时故意关闭一个 Pod，看错误率是否跳升。如果错误率突然跳升说明有请求丢失，说明摘除流程有问题。
4. 检查 terminationGracePeriodSeconds 的设置是否与应用的典型请求延迟匹配。如果应用处理一个请求需要 15 秒，宽限期只有 10 秒，那一定会丢请求。

第 4 到 6 章讲的是一个数据中心里面的切流：L4 用一致性哈希和连接追踪让后端变化少打断连接，L7 按后端报告的负载分请求，实例下线按摘流量、等请求、再退出的顺序走。这三件事都依赖同一个判断：哪个后端是健康的。这个判断错了，前面的机制会把流量准确地送到错的地方。

## 第 7 章 · 健康检查：判断要聚合，要防全体误判

健康检查是外部对一个后端、一个站点、一个区域"还能不能用"的判断。前面几层切流都由这个判断触发，判错的代价跟着切流的范围走：L7 判错一个后端，影响的是一台机器上的请求；DNS 或 Anycast 判错一个站点，影响的是一整片用户。

### 7.1 单个检查器的参数和聚合规则

Route 53 是云上常见的全局负载均衡工具。它的健康检查支持多种方式，其中针对公开端点的检查可以按 IP 地址或域名指定要监控的资源 [[17]](https://docs.aws.amazon.com/Route53/latest/DeveloperGuide/health-checks-types.html)；还有专门针对 VPC 内部私有端点的检查方式，不需要向互联网暴露任何资源 [[17]](https://docs.aws.amazon.com/Route53/latest/DeveloperGuide/health-checks-types.html)。

Route 53 的检查间隔有两个选项：每 10 秒一次（快速检查）或每 30 秒一次（标准检查）[[5]](https://docs.aws.amazon.com/Route53/latest/DeveloperGuide/dns-failover-determining-health-of-endpoints.html)。HTTP 和 HTTPS 健康检查要求在 4 秒内建立 TCP 连接 [[5]](https://docs.aws.amazon.com/Route53/latest/DeveloperGuide/dns-failover-determining-health-of-endpoints.html)；TCP 检查要求在 10 秒内与端点建立连接 [[5]](https://docs.aws.amazon.com/Route53/latest/DeveloperGuide/dns-failover-determining-health-of-endpoints.html)。

要看的是 Route 53 怎样把全球多个检查器的结果汇总成一个判断。Route 53 在世界各地有多个健康检查器，每个检查器都会周期性地探测你的端点。Route 53 汇总这些分布式检查器的结果，当超过 18% 的检查器报告端点健康时，才将其视为健康 [[5]](https://docs.aws.amazon.com/Route53/latest/DeveloperGuide/dns-failover-determining-health-of-endpoints.html)。至少 82% 的检查器报告失败才会导致端点被判定为不健康。这个阈值确保多个地区的检查器都认定端点不健康，防止端点因为部分网络隔离而被误判为不健康。

此外，Route 53 允许配置连续失败阈值——用户指定连续多少次失败才判定端点故障，这个值是由使用者自己配置的。一个父级健康检查还可以监控最多 255 个子级健康检查的状态 [[5]](https://docs.aws.amazon.com/Route53/latest/DeveloperGuide/dns-failover-determining-health-of-endpoints.html)，支持更复杂的聚合逻辑。

### 7.2 云负载均衡器的健康检查

云平台上的负载均衡器也都有健康检查功能。GCP 的外部应用负载均衡器定期向后端发送健康检查探针来监控就绪状态 [[18]](https://docs.cloud.google.com/load-balancing/docs/https)；Azure Front Door 提供智能健康探针监控，支持对托管在 Azure 或其他地方的应用进行健康检查 [[19]](https://learn.microsoft.com/en-us/azure/frontdoor/front-door-overview)。

Envoy 代理支持三种主要的健康检查类型：HTTP、gRPC 和 L3/L4，每一种都配有可配置的检查间隔、故障阈值和恢复阈值 [[16]](https://www.envoyproxy.io/docs/envoy/latest/intro/arch_overview/upstream/health_checking)。Envoy 还支持一个巧妙的机制：后端可以通过返回非预期的或不可重试的状态码，主动通知下游主机停止向它转发流量 [[16]](https://www.envoyproxy.io/docs/envoy/latest/intro/arch_overview/upstream/health_checking)。这让后端可以在自己知道有问题时立即发出信号，而不用等检查器来发现。

### 7.3 灰色故障：不同组件的"健康"看法不一样

SRE-12 讲过灰色故障的概念：不同的组件对系统可用性有不同的看法 [[14]](https://slack.engineering/slacks-migration-to-a-cellular-architecture/)。健康检查面临的正是这个问题。一个后端从应用的角度可能正常运行，但从网络的角度已经与其他地方隔离了；或者应用报告"我健康"，但实际上它处理请求的速度奇慢。健康检查只看得到它探测的那一面，看不到的就是盲点。

示意：某个后端的网卡出了故障，往某个方向的包有 50% 丢失；但这个后端本地的健康检查（比如"磁盘还有空间吗"）仍然返回绿灯。来自该方向的健康检查探针有一半会被丢掉，检查器会判定这个后端故障；来自其他方向的健康检查却看不到这个问题，会判定它正常。结果是不同的检查器对同一个后端有相反的看法——这就是灰色故障。

Kubernetes 的 readiness 探针也有同样的盲点。它由 Pod 所在节点的 kubelet 发起，走的是节点本地的路径，测的是应用自己定义的「准备好」。别的节点到这个 Pod 的网络断了、应用对一部分请求开始随机超时，readiness 都可能照样返回成功，EndpointSlice 里它仍是可用的端点。所以 readiness 适合判断「进程能不能接活」，判断「用户的请求有没有成功」要看调用方一侧的错误率和延迟。

### 7.4 全体误判及其防法

全体误判是最难处理的问题。当所有检查器、所有站点都依据同一个信号时，一次共同的问题会让它们同时判定"全部不健康"。第 3 章讲过 Meta 2021 年 10 月的事故就是这样：整个骨干网断掉了，所有站点都同时判定自己不健康，结果一起撤销了 BGP 通告，全球解析失败。每个站点各自的逻辑都是"合理的"——连不上其他地方，就告诉路由"我这里出问题了"——但它们全部做同一个动作时，就导致了集体崩溃。

防全体误判有几个办法。第一是汇总多处检查器的结果，就像 Route 53 的 18% 阈值一样，确保故障要在多个地理位置同时出现才能触发切流。这样即使某个地区的网络出了问题，也不会因为那个地区的检查器全部失败就判定后端故障。第二是设置"至少保留 N 个"或"最多摘除 X%"的保护——即使全体检查器都说故障，也要保留一条路径或一个站点，以免全球一起下线。这条下限要写成数字，示意：任何时刻至少保留两个站点的通告，或者一次最多摘掉三分之一的容量，超过就停下来等人确认。第三是摘除和恢复都分步走，一次动一个故障域，看清后果再动下一个；一步之后错误率反而升高，就停下来等人介入。恢复也一样，Slack 恢复一个可用区时，可以先只放 1% 的流量进去，看它是不是真的好了 [[14]](https://slack.engineering/slacks-migration-to-a-cellular-architecture/)。

三个办法防的是同一件事：每个部分各自合理的判断，在同一时刻叠加成一个全局动作。给全局动作加上聚合、下限和步长，最坏的结果就从「服务整个消失」变成「一部分容量被错摘、服务降级」。

### 7.5 Kubernetes 中的健康检查机制

Kubernetes 里的健康检查分为几类。Liveness 探针（存活探针）决定容器是否还活着；readiness 探针（就绪探针）决定容器是否准备好接收流量；startup 探针（启动探针）决定容器是否完成了初始化。当配置了 startup 探针时，Kubernetes 在它成功之前不会执行 liveness 和 readiness 探针 [[15]](https://kubernetes.io/docs/concepts/workloads/pods/pod-lifecycle/)，给应用程序时间完成初始化。这个分离很重要，因为如果在启动阶段就执行 liveness 探针，可能导致容器在还没初始化好时就被判定为不存活而反复重启（readiness 探针失败只会把它移出 Service 端点，不会触发重启）。

Readiness 探针返回失败时，EndpointSlice 控制器会立即从所有匹配的 Service 的 EndpointSlices 中删除该 Pod 的 IP 地址 [[15]](https://kubernetes.io/docs/concepts/workloads/pods/pod-lifecycle/)，停止向该 Pod 发送流量。所以探针的失败阈值决定了摘除有多敏感：阈值太低，一次瞬时抖动就摘；阈值太高，真坏了要等好几个周期。示意：每 10 秒探一次、连续 3 次失败才判不就绪，检测就要约 30 秒。

这也带来全体误判的风险：readiness 探针如果顺带检查了一个共享依赖（比如数据库连不连得上），这个依赖一抖，所有 Pod 会同时变成不就绪，Service 一个端点都不剩，本来只是变慢的依赖变成了整个服务不可用。readiness 只检查本进程能不能接活，共享依赖的问题交给降级和熔断处理，SRE-15 会讲。

单个健康检查只是一个数据点，切不切要靠聚合、下限和分步。判定一个站点或可用区不健康以后，它的流量就转向剩下的部分，剩下的部分要接得住。

![Route 53 要至少 82% 的检查器报告失败才判不健康](assets/13-traffic-failover/fig-07.svg)

## 第 8 章 · 区域疏散：切走之前先确认目的地有容量

现在来讲最实际的问题：一个可用区故障了，要把它的流量疏散到其他可用区。这听起来简单——流量转向就行。但问题是：剩下的可用区有没有容量接住这些流量？

### 8.1 静态稳定与过配策略

AWS 的设计理念叫"静态稳定"：依赖受损时系统仍按既有状态继续工作，不需要在故障当下启动新资源或做控制面变更 [[6]](https://builder.aws.com/content/3K9SiqiJ369TGkkGzqPM95BuYWI/static-stability-using-availability-zones)。做到这一点的办法是超配：事先放好多余的容量，单个故障域坏了，剩下的资源仍然能处理全部流量。要点在「不依赖反应」：故障发生时扩容依赖的控制面可能也受了影响，所以不能指望那一刻再扩。

超配多少？AWS 的例子是：三个可用区时超配 50% [[6]](https://builder.aws.com/content/3K9SiqiJ369TGkkGzqPM95BuYWI/static-stability-using-availability-zones)。每个可用区按峰值的 50% 备容量，三个合起来 150%；平时峰值时每个可用区的利用率是 66.7%，丢掉一个，剩下两个各接 50%，利用率正好 100%。也就是说，按这个比例超配，疏散后已经没有余量，再来一个突发就要靠降级。

更进一步，AWS 还设计了 NAT Gateway 作为可用区本地服务而非区域级服务 [[6]](https://builder.aws.com/content/3K9SiqiJ369TGkkGzqPM95BuYWI/static-stability-using-availability-zones)。这样网络流量和故障域保持在单个可用区内，降低故障影响范围和级联的风险。如果 NAT Gateway 是区域级的，一个可用区的故障可能导致区域级 NAT 的过载，进而影响其他可用区。

用示意数字算一下。假设三个可用区的初始利用率都是 60%，一个可用区故障后，它的流量分给另外两个：60% × 3 ÷ 2 = 90%，剩下两个可用区到达 90% 的利用率。如果初始利用率是 70%，疏散后就是 70% × 3 ÷ 2 = 105%，超过 100%，切流会把一处故障变成两处过载。按这个式子倒推，三个可用区时平时峰值利用率的上限是 66.7%，四个可用区时是 75%。

### 8.2 切流前的核对清单

切走之前，要核对三件事。

第一是目的地的容量。用上面的式子算一下，按当前的利用率疏散一个之后，剩下的会到多少。到多少就该先扩容或先降级，要事先写进 Runbook（建议按 SRE-10 测出的拐点留余量），不要在事故现场临时定。

第二是目的地的依赖是否也在受影响的区域。如果故障区域的问题是某个依赖服务故障或网络分区，而切流目标在同一个区域，那把流量切过去也是白搭——依赖仍然故障，流量到了也没用。比如数据库故障，不能因为数据库故障就把流量都切到本地副本，除非本地副本有完整的数据且已经提升为主。

第三是切流工具本身的依赖是否健康。改 DNS 记录要调控制面 API，Anycast 切流要改路由，L7 权重切流要靠配置系统下发。控制面本身因为同一场故障变慢或不可用时，切流指令可能下不去。AWS 的建议是故障转移只用数据面操作，比如由 Route 53 健康检查驱动的自动故障转移，而不是在故障时去改记录 [[20]](https://docs.aws.amazon.com/whitepapers/latest/disaster-recovery-workloads-on-aws/disaster-recovery-workloads-on-aws.pdf)。第 9 章的 AWS 事故就是这一条的反面。

### 8.3 Slack 的可用区疏散目标

Slack 在设计可用区隔离架构时，定下了明确的目标：在 5 分钟内把尽可能多的流量移出一个故障的可用区 [[14]](https://slack.engineering/slacks-migration-to-a-cellular-architecture/)。Slack 通过 Envoy 负载均衡器实现这个目标：控制面的传播时间是秒级，Envoy 负载均衡器会立即应用新的权重 [[14]](https://slack.engineering/slacks-migration-to-a-cellular-architecture/)。

这个 5 分钟的目标告诉我们，完整的疏散流程（发现故障、判定、通知、应用新权重、观察效果）加起来要在分钟级别内完成。如果有的切流机制要等 10 分钟才生效（比如 DNS TTL 长的情况），那即使其他机制都是秒级，整体的疏散时间也会被拖长。每一个环节都重要：发现故障靠健康检查（秒到分钟级），通知靠控制面的传播（秒级），应用靠负载均衡器的快速反应（秒级到毫秒级）。任何一个环节变慢，就会影响整体的疏散时间。

实际的疏散过程还要考虑长连接的情况。新的 TCP 连接会按新的权重分配到其他可用区，但已有的长连接不会立即移动——它们会一直运行到超时或被应用主动关闭。所以疏散的"速度"实际上分两个阶段：秒级的新连接分配，加上分钟级到小时级的长连接自然衰退。对于 HTTP/2 多路复用，情况更复杂，因为一条 TCP 连接上有多个逻辑流，需要应用层配合做流的平衡。

### 8.4 推论：三维度的容量核对

切流前的核对是三个维度的问题。一是容量本身（目的地有没有余量），二是依赖（目的地的依赖有没有在同一个故障域），三是工具（切流工具有没有依赖故障域）。三个都过关，切流才能有效止损。如果其中任何一个有问题，非要切流的话，只是把问题从一个地方转移到另一个地方，或者暴露更深层的问题。

容量的核对最直接：疏散后的利用率是 u × N ÷ (N − 1)，u 是当前平均利用率，N 是可用区数。这个式子假设流量均匀分摊，实际上疏散过来的流量会按第 5 章的负载均衡方式落到具体的后端上，热点后端会比平均值先满，第 5 章算过一次疏散还会带来一波连接重建。所以算出来的数要再留余量，示意：算出 85%，按 95% 去核对。

依赖的核对要看业务的架构。如果数据库是区域级的（一个数据库为多个可用区服务），那数据库的故障会同时影响多个可用区，切流也救不了。如果是可用区级的数据库，那疏散可能是有效的。同样地，DNS、负载均衡器、监控系统等依赖也要核对。有些依赖可能看起来是"全局"的（比如一个全局的日志系统），但如果它有多个副本分布在不同的可用区，那故障可能只影响其中一部分。核对依赖时要问：如果这个依赖在故障的可用区不可用，我的服务还能工作吗？答案是"不能"，就表示疏散无效。

工具的核对最容易被忽略，因为切流工具平时总是好用的。可第 9 章的 AWS 事故里，修改 DNS 记录的 API 恰恰在故障期间不可用。切流工具和故障共用一个控制面，切流这个动作本身就可能失败，这时能兜底的只有数据面：已经存在的记录和事先配好的健康检查照常工作。

容量、依赖、工具三项核对里，工具这一项在公开事故里出现得最多。

![三个可用区各 70% 时，疏散一个会让剩下两个过载到 105%](assets/13-traffic-failover/fig-08.svg)

## 第 9 章 · 读公开事故：Meta 2021、AWS 2021-12 与 Cloudflare 2020

下面读三起发生在入口层的公开事故，每起只看两个问题：判断是怎么错的，切流的手段在故障时还能不能用。

### 9.1 【公开事故】Meta 2021-10-04：一条命令，全球解析失败

2021 年 10 月 4 日，Facebook（现在的 Meta）全球中断，第 3 章从 Anycast 的角度讲过一遍，这里看判断这一层。触发是一次例行维护里的一条命令，本意是评估全球骨干网的可用容量，结果断开了所有数据中心之间的连接 [[8]](https://engineering.fb.com/2021/10/05/networking-traffic/outage-details/)。

把一次骨干网故障放大成全球不可达的，是一条自动判断。Meta 的权威 DNS 服务器运行在各个小型接入站点，有一个设计：当自己连不上数据中心时，会撤销自己（DNS 服务器前缀）的 BGP 通告 [[8]](https://engineering.fb.com/2021/10/05/networking-traffic/outage-details/)。单个站点这样做是对的。可整个骨干网都断掉时，每个接入站点都同时判断自己连不上数据中心，于是每一个都按这个逻辑做出同一个动作：撤销 DNS 的 BGP 通告 [[8]](https://engineering.fb.com/2021/10/05/networking-traffic/outage-details/)。结果是全球都解析不到 Meta 的域名 [[8]](https://engineering.fb.com/2021/10/05/networking-traffic/outage-details/)。

解析不到地址的客户端开始反复重试，Cloudflare 的公共解析器收到的相关查询涨到平时的 30 倍 [[9]](https://blog.cloudflare.com/october-2021-facebook-outage/)。故障从一家的服务外溢到了公共解析器上。

用第 7 章的话说，这是一次没有下限的全体误判：每个站点的判断依据是同一个信号（能不能连上数据中心），这个信号一坏，所有站点一起得出「我不健康」的结论。

### 9.2 【公开事故】AWS US-East-1 2021-12-07：控制面被压垮

2021 年 12 月 7 日，AWS us-east-1 区域出了一次持续大半天的事故。它的特点是：已有的 DNS 记录照常工作，修改记录的 API 却用不了。

太平洋时间上午 7:30，主网络里一个服务的自动扩容活动，触发了内部网络中大量客户端的意外行为 [[7]](https://aws.amazon.com/message/12721/)，连接数激增，压垮了内部网络和主网络之间的网络设备 [[7]](https://aws.amazon.com/message/12721/)，两边的通信出现延迟。

拥塞立即影响了运维团队的实时监控数据 [[7]](https://aws.amazon.com/message/12721/)。运维团队看不到准实时的指标，不知道问题出在哪里，也很难判定如何应对。这把问题从一个网络问题升级成了可观测性问题。

多个 AWS 服务的控制面依赖内部网络上的服务 [[7]](https://aws.amazon.com/message/12721/)。当网络拥塞时，这些控制面的响应变得奇慢或超时。Route 53 的 API 从 7:30 到 14:30 受损 [[7]](https://aws.amazon.com/message/12721/)，整整 7 小时，客户无法修改 DNS 记录；已经存在的记录和查询应答不受影响 [[7]](https://aws.amazon.com/message/12721/)。依赖「事故时去改 DNS」来切流的方案，这 7 小时里都用不了；事先配好、由健康检查驱动的故障转移属于数据面，不受这次影响。

等到 13:34（1:34 PM PST）拥塞显著缓解，14:22（2:22 PM PST）网络设备完全恢复 [[7]](https://aws.amazon.com/message/12721/)，从 7:30 算起约 6.87 小时。

这起事故还有一个细节：拥塞同时影响了运维团队的实时监控数据，削弱了他们找到拥塞源头的能力 [[7]](https://aws.amazon.com/message/12721/)。切流工具和观测工具都和故障共用了同一段网络。设计切流方案时，要把每一步标成数据面操作还是控制面操作，控制面操作要有一条在控制面不可用时也能走的路。

### 9.3 【公开事故】Cloudflare 2020-07-17：骨干网配置错误

第 3 章讲过这起事故的经过：为了缓解一段骨干拥塞 [[13]](https://blog.cloudflare.com/cloudflare-outage-on-july-17-2020/)，一次改动把所有骨干流量引到了亚特兰大，21:12 到 21:39 UTC 亚特兰大吸入了骨干各处的流量 [[13]](https://blog.cloudflare.com/cloudflare-outage-on-july-17-2020/)，停用亚特兰大路由器后边缘服务在 21:47 UTC 前恢复（核心日志与指标至 22:10 UTC 完全恢复）[[13]](https://blog.cloudflare.com/cloudflare-outage-on-july-17-2020/)。故障持续 27 分钟，全网流量下降约 50%，只影响部分地区，没有波及整个网络 [[13]](https://blog.cloudflare.com/cloudflare-outage-on-july-17-2020/)。用这两个问题看，切流的手段本身成了故障源：那次改动正是一次手工切流，想把流量从拥塞的链路上挪开。止损也是切流，停用一台路由器，让其余站点接住流量，这一步之所以快，是因为其余站点有容量、停用路由器不依赖已经坏掉的骨干。

三起事故放在一起：Meta 是判断错了，所有站点一起撤；AWS 是判断没错，改切流配置的工具用不了；Cloudflare 是切流的动作本身出了错。三起事故的持续时间从 27 分钟到大半天，都远长于各层切流机制的生效时间（秒到分钟）。慢的不是机制，是判断、工具和改动这些围着机制的环节。

![三起入口事故：判断失误、配置出错或控制面受损都会拖慢止损](assets/13-traffic-failover/fig-09.svg)

所以切流要记的度量表不止「每层多快生效」，还要记每条切流路径依赖什么、上次演练是什么时候、实测用了多久，第 10 章就把这些收成一张表。

## 第 10 章 · 每条切流路径一行：生效时间和演练记录

事故时拍板「切不切、往哪切」的人，需要一眼看到三件事：有几条路可以切，每条要多久生效，今天这场故障有没有把其中某条路一起打掉。这些信息散在各层里，要收成一张表，每条切流路径一行。

### 10.1 每条路径记七列

| 列 | 回答的问题 | 出自 |
|---|---|---|
| 路径 | DNS 改记录、DNS 健康检查自动转移、Anycast 撤站、L7 权重排流、实例摘除 | 第 1 章 |
| 触发方式 | 自动还是人工，人工的话谁有权拍板 | 第 7 章 |
| 依赖 | 这条路要哪些系统活着：控制面 API、配置下发、路由、监控 | 第 8、9 章 |
| 目标生效时间 | 多久之内挪走多少比例的流量 | 第 2、6 章 |
| 上次实测 | 演练或真实切换里测到的数，带日期 | 本章 |
| 目的地余量 | 切过去之后接收方的利用率 | 第 8 章 |
| 负责角色 | 哪个值班角色负责执行、出问题找谁 | SRE-07 |

依赖这一列最容易写成「无」。AWS 2021-12 那次，Route 53 的 API 受损 7 小时，客户无法修改 DNS 记录，已有的记录和应答不受影响 [[7]](https://aws.amazon.com/message/12721/)。同样是 DNS，「事故时去改记录」这条路依赖控制面，那 7 小时里走不通；「事先配好、由健康检查驱动的自动转移」属于数据面，照常工作，AWS 也建议故障转移只用数据面操作 [[20]](https://docs.aws.amazon.com/whitepapers/latest/disaster-recovery-workloads-on-aws/disaster-recovery-workloads-on-aws.pdf)。这两条在表里要分成两行。

### 10.2 一张示意的切流度量表

下面的数字都是示意，用来说明每一格该怎么填：

| 路径 | 触发 | 依赖 | 目标生效时间 | 上次实测 | 目的地余量 | 负责角色 |
|---|---|---|---|---|---|---|
| DNS 健康检查自动转移 | 自动 | 健康检查（数据面） | 守 TTL 的客户端 150 秒 | 50% 流量 120 秒、95% 流量 9 分钟，上季度 | 疏散后 90% | 入口值班 |
| DNS 改记录 | 人工 | DNS 管理 API（控制面） | 同上，另加改记录的时间 | 未演练 | 疏散后 90% | 入口值班 |
| L7 权重排流 | 人工 | 网关配置下发（控制面） | 5 分钟内移走尽可能多的流量 | 新请求 20 秒，长连接 4 分钟，上月 | 疏散后 90% | 网关值班 |
| 实例摘除 | 自动 | readiness、EndpointSlice | 单个实例 30 秒内 | 每次发布都在跑 | 同可用区内 | 服务值班 |

DNS 那一行的目标按第 2 章的算式写：健康检查 30 秒一次、连续 3 次失败才判定，检测 90 秒，TTL 60 秒，守 TTL 的客户端 150 秒切走。实测那一格写的是旧地址上的流量降到 50% 和 95% 各用了多久，长尾就在 50% 和 95% 之间的那段差里。L7 那一行的目标借了 Slack 的写法，5 分钟内从故障可用区移走尽可能多的流量 [[14]](https://slack.engineering/slacks-migration-to-a-cellular-architecture/)；实测分两段记，新请求随权重秒级挪走，长连接要等它们自己结束或被通知重连，第 6 章讲过怎么缩短后一段。

目的地余量那一列三条路都写 90%：三个可用区平时各 60%，疏散一个，剩下两个到 90%。这一格和切哪条路无关，只和接收方有关，所以要单独更新。利用率涨到 70%，这一格就变成 105%，表上三条路同时失效，哪条都不该切。

### 10.3 每条路径一行，不合并

「切流平均 2 分钟」这种合并数，藏掉的正是事故时最要紧的信息：最慢的那条要多久，哪条今天走不通。拍板的人拿着「2 分钟」去做决定，碰上的可能是 DNS 改记录那条，要等控制面恢复。

演练也要按路径分别做。只演练过 L7 排流的团队，在 L7 配置下发卡住的那天，不知道 DNS 自动转移的长尾有多长，也不知道它会不会和 L7 的权重打架。每条路径至少每个季度测一次（建议），实测超过一个季度没更新的，标成过期。

### 10.4 实测和目标对不上时

每次演练后，挑出实测和目标差得最多的一格，按 SRE-08 的做法追到原因，变成行动项。示意表里 L7 排流的长连接用了 4 分钟，要追问的是这 4 分钟花在哪：是客户端没有收到重连通知，是权重下发本身慢，还是客户端缓存了旧的后端列表？三个原因的改法完全不同。

负责角色那一列写角色，不写人名。事故时第一步是叫起这些角色的值班，第二步是每个角色报告自己那条路的依赖还活着没有，活着的才进入候选。第 11 章和第 12 章分别是这张表反面的样子和照着它执行的清单。

![切流度量表按路径列：目标、实测、依赖的控制面](assets/13-traffic-failover/fig-10.svg)

## 第 11 章 · 反模式与边界

| 反模式 | 现象 | 原因 | 改法 |
|---|---|---|---|
| **TTL 设得很长，仍靠 DNS 切流** | 一个数据中心故障后，部分用户在缓存到期前仍解析到故障地址，错误率下降得比预期慢 | DNS 权威服务器无法清除解析器缓存[[1]](https://sre.google/sre-book/load-balancing-frontend/)，TTL 决定了缓存的上限；且部分解析器不遵守权威服务器的 TTL[[1]](https://sre.google/sre-book/load-balancing-frontend/) | DNS 是主要切流手段时，TTL 按第 2 章的算式和切流目标倒推（示意：60 秒）；同时准备 L7 或 Anycast 的备用路径 |
| **TTL 设得极短，权威服务器一坏就传到用户** | 权威 DNS 服务器不可达后，解析器的缓存很快过期，解析开始失败 | TTL 越短，缓存能替权威服务器挡住的时间越短；RFC 8767 的 serve-stale 允许递归解析器在联系不上权威服务器时，用已经过期的缓存数据作答[[12]](https://www.rfc-editor.org/rfc/rfc8767) | 权威 DNS 应该用 anycast 分散部署[[1]](https://sre.google/sre-book/load-balancing-frontend/)；配置 serve-stale 让递归解析器在权威服务器故障时继续服务 |
| **Anycast 上跑有状态长连接，不做处理** | 路由变化时，连接的不同包送到不同的 Anycast 节点，状态丢失，连接重置或超时 | Anycast 对长连接的失效方式比单播更复杂[[3]](https://datatracker.ietf.org/doc/html/rfc4786)；BGP 路由收敛时，同一连接的包可能落到不同位置 | 有状态的协议用单播或配置连接追踪；无状态的用 Anycast；用 Anycast 时，让后端能快速同步状态 |
| **轮询分发成本差 1000 倍的请求** | 有些后端 CPU 饱和，另一些只用 20%，错误率开始上升 | 最贵请求的 CPU 成本可达最便宜的 1000 倍以上[[4]](https://sre.google/sre-book/load-balancing-datacenter/)；简单轮询导致最忙和最闲的后端 CPU 相差 2 倍[[4]](https://sre.google/sre-book/load-balancing-datacenter/)；最少负载轮询在大型服务上效果也差不多[[4]](https://sre.google/sre-book/load-balancing-datacenter/) | 改用加权轮转，按后端的实际 CPU 能力加权，显著缩小了最忙和最闲任务之间的差距[[4]](https://sre.google/sre-book/load-balancing-datacenter/) |
| **按在途请求数分流，不把错误算进去** | 一个故障后端返回错误比处理正常请求还快，客户端误以为它可用，向它送去大量流量 | 不健康的后端返回错误可能比处理请求更快，客户端会误以为它可用而送去大量流量（sinkholing）[[4]](https://sre.google/sre-book/load-balancing-datacenter/) | 把错误也算作活跃请求，让快速失败的后端看起来是满载的[[4]](https://sre.google/sre-book/load-balancing-datacenter/)；健康检查同时检查返回的状态码 |
| **所有站点按同一信号自动撤销 Anycast 通告** | 整个骨干网配置错误或一条主干链路断掉，每个站点都判断自己不健康，同时撤销 BGP 通告，公共解析器收到的相关查询涨到平时的 30 倍[[9]](https://blog.cloudflare.com/october-2021-facebook-outage/) | Meta 2021 年的设计是"DNS 服务器自己连不上数据中心时撤销通告"[[8]](https://engineering.fb.com/2021/10/05/networking-traffic/outage-details/)，这是有意的保护机制；但在全局故障时，所有站点都依据同一个失败的网络信号，做出了同样的"合理"决策，结果是全体失败[[8]](https://engineering.fb.com/2021/10/05/networking-traffic/outage-details/) | 自动撤销要有全局下限（示意：至少保留两个站点的通告、一次最多撤三分之一），超过下限就停下来等人确认 |
| **先下线再摘流量** | 实例关闭后仍有请求打进来，导致"连接被重置"或超时，客户端重试，错误率尖峰 | 优雅关闭的三步顺序是（1）停止接新请求（进入 lame duck [[4]](https://sre.google/sre-book/load-balancing-datacenter/) 或 readiness 失败 [[15]](https://kubernetes.io/docs/concepts/workloads/pods/pod-lifecycle/)）（2）等在途请求完成（3）才退出；顺序反了会丢请求 | 优雅摘除的编排要先通知客户端停止发送，再关闭；preStop hook 和 readiness probe 要在应用真正停止监听之前运行 |
| **切流前不核对目的地余量** | 切走一个可用区后，剩下两个很快过载，一处故障变成两处 | 第 8 章的算式：三个可用区各 70% 时疏散一个，剩下两个到 105%；切流工具只管把流量挪走，不检查接收方接不接得住 | 切流前用第 8 章的算式核对目的地余量；不够时先降级或先扩容，或者只切一部分 |
| **切流工具依赖控制面，故障时也做不了** | AWS 2021-12 事故，Route 53 API 坏了 7 小时；即使"已有的 DNS 记录和应答不受影响"[[7]](https://aws.amazon.com/message/12721/)，新的切流操作完全没法做 | 切流工具本身通常也需要控制面来推送新配置；控制面和用户服务故障时，这条路也堵了 | 故障转移只用数据面操作，数据面的可用性设计目标通常高于控制面[[20]](https://docs.aws.amazon.com/whitepapers/latest/disaster-recovery-workloads-on-aws/disaster-recovery-workloads-on-aws.pdf)；例如事先配好、由健康检查自动触发的 DNS 故障转移[[20]](https://docs.aws.amazon.com/whitepapers/latest/disaster-recovery-workloads-on-aws/disaster-recovery-workloads-on-aws.pdf)。度量表里标出每条路径依赖控制面还是数据面 |

**边界**：

- Maglev、Route 53、Kubernetes 的数字来自论文和官方文档，是这些系统自己的口径；换一个实现，数字要重新查。
- 第 2、5、8 章的算式都是示意，假设流量均匀、客户端守规则，真实系统要用演练的实测替换。
- 本篇讲的是无状态流量怎么挪。有状态的服务切流时，数据跟不跟得上是另一个问题，SRE-14 讲。
- 自动切流和人工确认之间的分界，本篇只给了原则（有全局下限、超过下限交给人）；具体放在哪，取决于每条路径演练过多少次。

## 第 12 章 · Runbook：一次区域切流的检查清单

下面是一个 runbook，记录一次假想的可用区故障中该按什么顺序做检查和操作。Runbook 的目的是在事故时不靠记忆，只要对着清单逐步执行。

### 12.1 切之前：确认问题、容量、依赖

- [ ] **确认源侧故障的特征**：故障是整个可用区还是单个后端？是网络连接还是应用逻辑？看监控、日志、告警触发的时间序列，明确"坏的是什么"；判定：事故记录写明受损故障域范围且排除全局代码缺陷
- [ ] **从健康检查数据确认故障**：Route 53 的规则是超过 18% 的检查器报告健康，端点就算健康[[5]](https://docs.aws.amazon.com/Route53/latest/DeveloperGuide/dns-failover-determining-health-of-endpoints.html)；所以要看报告不健康的检查器分布在几个地区，只有少数地区看到故障时，先查是不是检查路径本身的网络问题；判定：核对多地域探测节点报错比例并与真实客户端错误率互证
- [ ] **查一遍所有切流路径的控制面状态**：DNS 权威服务器能访问吗？L7 配置系统能访问吗？Anycast 通告系统能工作吗？这一步判断哪条路能用、哪条路已经被故障打掉了；判定：动手前实测候选切流控制面接口可正常读写下发
- [ ] **用第 8 章的算式核对目的地余量**：剩下的可用区总共能承载多少比例的流量？目前各区的利用率是多少？切过去以后能否保持在第 8 章定下的安全水位以下？；判定：写出目的地当前利用率与承接后预计水位，确认不超安全线
- [ ] **检查目的地的关键依赖**：比如数据库、缓存、外部 API，这些资源在故障的可用区吗？如果是，切流过来的流量也会打到这些资源，提前通知它们的值班；判定：确认目的地主库、缓存及下游配额均就绪且值班已知情

### 12.2 怎么切：选路径、分波、保留下限

- [ ] **按优先级选择切流路径**：首选是故障不会打掉的数据面操作（比如 Anycast 自然转向）；次选是 L7 负载均衡权重调整；第三选是 DNS 权重调整；最后是人工干预；判定：按优先级表选定本次执行的具体切流通道并记录在案
- [ ] **分波执行**：不要一下子把所有流量都切过去；例如先切 10%，观察一段时间没有新故障，再切 50%、100%（比例和观察时长是示意，按这条路径的演练记录定）。这样万一目的地有隐藏问题，不会把所有请求都送进去；判定：操作记录按预设梯度分步调整权重并留足每波观察间隔
- [ ] **确认自动摘除的下限还在**：自动摘除和撤销通告是否有「一次最多摘掉多少」的下限（第 7 章）；这次切流会不会撞上它；判定：核实负载均衡最小健康比例阈值不会因切流触发全摘保护
- [ ] **通知依赖方**：告诉缓存、队列、外部 API 的负责人要切流了，他们的监控会看到流量变化；判定：在事故频道发出切流开始时刻与目标区域通知

### 12.3 切的过程中：看错误率、看连接、看 DNS

- [ ] **实时看目的地的错误率和 p99 延迟**：流量到达后的头几分钟，有没有新错误冒出来？延迟有没有抖动？如果有，说明有隐藏问题，考虑暂停切流；判定：每波放量后目的地错误率与 p99 延迟稳定在阈值内再进下一波
- [ ] **看长连接的数量和重置率**：如果是 L7 或 Anycast 切流，客户端的长连接会开始转向，看"连接重置"这个指标有没有尖峰。尖峰越高说明转移越剧烈，但只要不是无限增长，就说明转移在进行中；判定：新建连接与重置速率在峰值后回落且未打满握手队列
- [ ] **用 DNS 查询看尾部流量**：即使调整了 DNS 权重，也不是所有客户端立即生效；查一下"指向故障可用区"的 DNS 查询还在不在，能大致估计有多少比例的流量还没切过来；判定：源侧入站流量占比降至长尾预期比例（如 5% 以下）
- [ ] **看数据库连接池和队列深度**：如果故障可用区里有缓存或队列，切流会导致它们的流量下降；目的地的相应资源流量上升。对比这两组数字，能验证切流有没有真的发生；判定：源侧与目的地的存储连接数及队列深度随权重同步消长

### 12.4 切之后：回切条件、记录时间、更新度量表

- [ ] **确认源侧已经恢复**：等 DNS 权威记录或健康检查明确显示源侧好了，不是暂时的网络抖动。要观察多久，事先写进 runbook，按这条路径过去的演练记录定；判定：源侧健康检查连续绿灯满预设观察期且探针拨测全通
- [ ] **分波回切**：和切流一样分波（示意：10%、50%、100%）。回切的风险和切流一样大，可能故障还没完全好；判定：按梯度逐步回切且每波缓存命中率与延迟无异常
- [ ] **记录实际生效时间**：从发起切流命令到 95% 的流量切过来用了多久？这个数据进第 10 章的"上次演练实测"栏目；判定：精确到分钟记下命令下发到 95% 流量转移完成的耗时
- [ ] **更新目的地的资源状态**：现在目的地的利用率回到多少了？是不是需要立即加容量以应对下一次故障？；判定：回切后两端水位恢复均衡，暴露出的容量缺口已提单
- [ ] **更新切流度量表**：如果这次切流中某条路径故障了、或者生效时间超过了度量表上的目标，回到第 10 章的"负责人"，提出行动项，改进那条路径的设计或操作；判定：切流度量表实测日期已刷新，超标路径已建改进工单

这个 runbook 要点是"逐步"和"观察"。不要因为有一份清单就加速；每一步都要确认前一步的结果，才继续下一步。切完不看结果，等于没切完。

这份清单要按自己的架构改。比如"看数据库连接池"这一步，前提是你的数据库池是按可用区分开的；如果是全局的共享池，这一步就没意义。类似地，"DNS 查询看尾部流量"这一步假设 DNS 是一个切流手段；不用 DNS 切流，这一步可以删掉。最好按第 10 章的表，每条路径各有一段检查项和观察指标。

演练时就用这份清单，把每一步实际花的时间填回第 10 章的表。真的故障来时，值班的人已经照着它走过几遍，知道每一步要多久、看什么指标、什么情况下换一条路。

清单跑完，切流度量表上每条路径都有一次带日期的实测。流量能挪走了，已经写下的数据却不会跟着挪，主库在哪、复制落后多少，决定了切过去之后读到的是什么，这是 SRE-14 的内容。

## 延伸阅读

- 📎 [SRE-07｜地基｜事故管理：指挥体系、沟通与先止损](./07-incident-management.md)：先止损的决策
- 📎 [SRE-10｜地基｜容量与过载：排队论、利用率与压测](./10-capacity-overload.md)：疏散后的利用率
- 📎 [SRE-12｜韧性｜多活与单元化：从主备到 cell 架构](./12-multi-active-cells.md)：cell 路由层和可用区隔离
- 📎 [SRE-14｜韧性｜数据面高可用：数据库、缓存、KV 的副本、一致性与故障域](./14-data-plane-ha.md)：流量切走之后数据怎么办
- 📎 [SRE-19｜云原生｜流量治理下沉：服务网格、网关与 Gateway API](./19-traffic-mesh-gateway.md)：服务网格与 Gateway API
- 📎 系列外：[nginx-devops 云原生篇](https://zyaochen.github.io/nginx-devops/)：网关与 Ingress 的落地
- 📎 [CTL-20｜全局切流作为控制器](https://zyaochen.github.io/sre-control/20-global-traffic-shift-control/)（SRE-Control）：把全局切流当作控制器：切流速率、缓存冷启动与切回迟滞

## 已知局限与修订记录

1. **厂商论文和文档的数字**：Maglev 的吞吐、Route 53 的健康检查阈值和间隔来自各自的论文或文档，以本文核对时的版本为准。
2. **算例是示意**：DNS 切流的生效时间、哈希重映射比例和疏散后的利用率都按示意参数算出；不守 TTL 的解析器占多大比例，本文没有找到可靠的公开测量，所以没有给数。
3. **公开事故只看报告写了什么**：Meta、Cloudflare、AWS 事故的时间线取自官方报告，报告没写的内部细节本文不推测。
4. **Kubernetes 参数以版本为准**：Pod 终止流程、preStop 和宽限期的行为取自本文核对时的 Kubernetes 文档，照做前查所用版本。
5. **没有覆盖的部分**：本篇没有展开服务网格里的流量切分和 Gateway API，见 SRE-19；也没有讲 CDN 回源策略。

修订记录：2026-11-28 初版。

## 参考文献

按正文首次引用顺序编号，资料核对于 2026 年 11 月。

[1] Piotr Lewandowski. Load Balancing at the Frontend. Google SRE Book (2017) [https://sre.google/sre-book/load-balancing-frontend/](https://sre.google/sre-book/load-balancing-frontend/)

[2] Matthew Prince. A Brief Primer on Anycast. Cloudflare Blog (2011) [https://blog.cloudflare.com/a-brief-anycast-primer/](https://blog.cloudflare.com/a-brief-anycast-primer/)

[3] Abley & Lindqvist. Operation of Anycast Services. RFC 4786 (2006) [https://datatracker.ietf.org/doc/html/rfc4786](https://datatracker.ietf.org/doc/html/rfc4786)

[4] Alejandro Forero Cuervo. Load Balancing in the Datacenter. Google SRE Book (2017) [https://sre.google/sre-book/load-balancing-datacenter/](https://sre.google/sre-book/load-balancing-datacenter/)

[5] AWS. How Amazon Route 53 determines whether a health check is healthy. Route 53 Developer Guide (2024) [https://docs.aws.amazon.com/Route53/latest/DeveloperGuide/dns-failover-determining-health-of-endpoints.html](https://docs.aws.amazon.com/Route53/latest/DeveloperGuide/dns-failover-determining-health-of-endpoints.html)

[6] Mike Furr. Static stability using Availability Zones. AWS Builders' Library (2019) [https://builder.aws.com/content/3K9SiqiJ369TGkkGzqPM95BuYWI/static-stability-using-availability-zones](https://builder.aws.com/content/3K9SiqiJ369TGkkGzqPM95BuYWI/static-stability-using-availability-zones)

[7] AWS. Summary of the AWS Service Event in the Northern Virginia (US-EAST-1) Region (2021) [https://aws.amazon.com/message/12721/](https://aws.amazon.com/message/12721/)

[8] Santosh Janardhan. More details about the October 4 outage. Engineering at Meta (2021) [https://engineering.fb.com/2021/10/05/networking-traffic/outage-details/](https://engineering.fb.com/2021/10/05/networking-traffic/outage-details/)

[9] Celso Martinho & Tom Strickx. Understanding how Facebook disappeared from the Internet. Cloudflare Blog (2021) [https://blog.cloudflare.com/october-2021-facebook-outage/](https://blog.cloudflare.com/october-2021-facebook-outage/)

[10] Eisenbud et al. Maglev: A Fast and Reliable Software Network Load Balancer. NSDI 16 (2016) [https://www.usenix.org/system/files/conference/nsdi16/nsdi16-paper-eisenbud.pdf](https://www.usenix.org/system/files/conference/nsdi16/nsdi16-paper-eisenbud.pdf)

[11] M. Andrews. Negative Caching of DNS Queries. RFC 2308 (1998) [https://www.rfc-editor.org/rfc/rfc2308](https://www.rfc-editor.org/rfc/rfc2308)

[12] D. Lawrence, W. Kumari & P. Sood. Serving Stale Data to Improve DNS Resiliency. RFC 8767 (2020) [https://www.rfc-editor.org/rfc/rfc8767](https://www.rfc-editor.org/rfc/rfc8767)

[13] Cloudflare. Cloudflare outage on July 17, 2020. Cloudflare Blog (2020) [https://blog.cloudflare.com/cloudflare-outage-on-july-17-2020/](https://blog.cloudflare.com/cloudflare-outage-on-july-17-2020/)

[14] Cooper Bethea. Slack's Migration to a Cellular Architecture. Engineering at Slack (2023) [https://slack.engineering/slacks-migration-to-a-cellular-architecture/](https://slack.engineering/slacks-migration-to-a-cellular-architecture/)

[15] Kubernetes. Pod Lifecycle. Kubernetes Documentation (2024) [https://kubernetes.io/docs/concepts/workloads/pods/pod-lifecycle/](https://kubernetes.io/docs/concepts/workloads/pods/pod-lifecycle/)

[16] Envoy. Health checking. Envoy Proxy Documentation (2024) [https://www.envoyproxy.io/docs/envoy/latest/intro/arch_overview/upstream/health_checking](https://www.envoyproxy.io/docs/envoy/latest/intro/arch_overview/upstream/health_checking)

[17] AWS. Types of Amazon Route 53 health checks. Route 53 Developer Guide (2024) [https://docs.aws.amazon.com/Route53/latest/DeveloperGuide/health-checks-types.html](https://docs.aws.amazon.com/Route53/latest/DeveloperGuide/health-checks-types.html)

[18] Google Cloud. External Application Load Balancer overview. Google Cloud Documentation [https://docs.cloud.google.com/load-balancing/docs/https](https://docs.cloud.google.com/load-balancing/docs/https)

[19] Microsoft. Azure Front Door Overview. Microsoft Learn (2024) [https://learn.microsoft.com/en-us/azure/frontdoor/front-door-overview](https://learn.microsoft.com/en-us/azure/frontdoor/front-door-overview)

[20] AWS. Disaster Recovery of Workloads on AWS: Recovery in the Cloud. AWS Well-Architected Framework [https://docs.aws.amazon.com/whitepapers/latest/disaster-recovery-workloads-on-aws/disaster-recovery-workloads-on-aws.pdf](https://docs.aws.amazon.com/whitepapers/latest/disaster-recovery-workloads-on-aws/disaster-recovery-workloads-on-aws.pdf)

---

上一篇：[SRE-12｜韧性｜多活与单元化：从主备到 cell 架构](./12-multi-active-cells.md) · [目录](./README.md) · 下一篇：[SRE-14｜韧性｜数据面高可用：数据库、缓存、KV 的副本、一致性与故障域](./14-data-plane-ha.md)
