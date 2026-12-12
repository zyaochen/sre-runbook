# SRE-22｜云原生｜云也会坏：公有云事故、多区域与多云的取舍、FinOps

> **一句话**：云把机房、网络和大部分托管服务的可靠性接了过去，但可靠性是共担的：云负责云本身，你负责云中的部分。公开事故显示，云的故障以区域为单位，沿区域内的服务依赖链传开，经全局的控制面和数据跨区域扩散，一次持续几个小时；SLA 赔的是账单的一部分，不是损失。多区域、多云能把这些故障挡在外面，代价是成本翻倍、复杂度上升，做不好可用性反而更低。要多记三样：依赖了云的哪些区域和全局服务，云坏几个小时时自己的 RTO 怎么兑现，冗余和容量花了多少钱。
>
> 🎯 **这篇文档解决什么问题**：服务上了云以后常见的情形是：以为托管服务不会坏，一个区域出事，几个小时里什么也做不了；跑着的实例没事，新实例起不来，扩容和替换都卡住；切到另一个区域的工具，依赖的正是出事区域里的控制面；SLA 赔了当月账单的 10%，业务的损失不在这张表里；上了多区域，成本翻倍，切换从来没演练过；Spot 实例两分钟后被收回，服务来不及排空；云账单涨了，没人说得清是哪个团队、哪项冗余花的。这篇从云的客户的角度读八起公开的云事故，讲共担责任、SLA 的算术、多区域和多云的取舍、便宜容量的用法和 FinOps，最后写下云的依赖、目标和成本。
>
> 使用方式：第 1–5 章讲云会怎样坏、坏多久、赔多少；第 6–8 章讲多区域和多云；第 9–10 章讲成本。RTO/RPO、多活和 cell、切流、数据面复制已在 SRE-11 到 SRE-14 讲过，本篇只讲上了云以后多出来的部分。要评审一个服务对云的依赖，直接翻第 13 章的清单。文中公开数据核对于 2026 年 11 月。

## 导读 · 先给结论

- **可靠性是共担的**。AWS 的说法是：韧性是 AWS 和客户共同的责任，AWS 负责云本身的韧性，客户负责云中的韧性[[1]](https://docs.aws.amazon.com/whitepapers/latest/disaster-recovery-workloads-on-aws/shared-responsibility-model-for-resiliency.html)；客户负责多少，取决于选了哪些云服务[[1]](https://docs.aws.amazon.com/whitepapers/latest/disaster-recovery-workloads-on-aws/shared-responsibility-model-for-resiliency.html)。
- **云的故障以区域为单位，持续几个小时**。本文读的八起公开的云事故，从 3 小时到 17 小时不等（本文复算）。2019 年 Google Cloud 的一次网络拥塞，同时影响了美国的多个区域，按区域持续 3 小时 19 分钟到 4 小时 25 分钟[[2]](https://status.cloud.google.com/incident/cloud-networking/19009)。
- **跑着的实例没事，新实例起不来**。2025 年 10 月 AWS us-east-1 的事故里，EC2 API 错误率升高、新实例启动失败，从 10 月 19 日 23:48 持续到 10 月 20 日 13:50（太平洋时间）[[3]](https://aws.amazon.com/message/101925/)，约 14 小时（本文复算）。扩容、替换坏节点、故障转移，都要先起新实例。
- **SLA 赔的是账单**。EC2 区域级 SLA 的月度可用率低于 99.99% 但不低于 99.0% 时，赔付是服务抵扣 10%[[4]](https://aws.amazon.com/compute/sla/)。一个区域坏 7 小时，按 30 天的月份算，月度可用率约 99.03%（6 小时 52 分钟时约 99.05%），落在 10% 那一档（本文推算）。
- **多区域成本翻倍，做不好可用性更低**。AWS 的多区域指南说，最有把握达到恢复目标的热备模式会让成本翻倍[[5]](https://docs.aws.amazon.com/pdfs/prescriptive-guidance/latest/aws-multi-region-fundamentals/aws-multi-region-fundamentals.pdf)；多区域架构很有挑战，构建不当，工作负载的整体可用性可能反而下降[[5]](https://docs.aws.amazon.com/pdfs/prescriptive-guidance/latest/aws-multi-region-fundamentals/aws-multi-region-fundamentals.pdf)。
- **多云换来的是复杂度**。Google Cloud 的架构文档把管理复杂度上升列为多云的常见挑战[[6]](https://docs.cloud.google.com/architecture/hybrid-multicloud-patterns/drivers)。
- **成本要工程、财务和业务一起记**。FinOps 基金会把 FinOps 定义为一套运营框架和文化实践，通过工程、财务和业务团队的协作，最大化技术的业务价值[[7]](https://www.finops.org/framework/)。

SRE-18 到 SRE-21 讲的控制器、网格、GitOps 代理和可观测管道，都跑在某个云上。它们能把一个服务的故障挡在一个 Pod、一个节点、一个可用区之内，挡不住云本身的区域级故障。这一篇从云的客户的角度看：云会怎样坏、坏多久、赔多少，多区域和多云各自挡住什么、要花多少钱。

![上了云以后，可靠性的责任分两半：云负责云本身，客户负责云中的部分](assets/22-cloud-also-fails/fig-01.svg)

## 第 1 章 · 可靠性是共担的

### 1.1 云负责什么，你负责什么

AWS 在容灾白皮书里画了一条线：AWS 负责运行所有云服务的基础设施的韧性[[1]](https://docs.aws.amazon.com/whitepapers/latest/disaster-recovery-workloads-on-aws/shared-responsibility-model-for-resiliency.html)，客户的责任由选用的服务决定[[1]](https://docs.aws.amazon.com/whitepapers/latest/disaster-recovery-workloads-on-aws/shared-responsibility-model-for-resiliency.html)。用虚拟机，操作系统、应用、数据备份和跨可用区的部署都是客户的事；用托管的数据库或对象存储，副本和故障转移交给了云，但用哪个区域、要不要跨区域复制、备份留多久，仍然是客户选的（推论）。

这条线的意思是（推论）：「目标」一项里的 RTO 和 RPO 是你的，不是云的。云的 SLA 是云对自己那一半的承诺，它不替你兑现你的那一半。

### 1.2 区域和可用区：故障域的单位

每个 AWS 区域由同一地理范围内的多个相互独立、物理隔离的可用区组成[[5]](https://docs.aws.amazon.com/pdfs/prescriptive-guidance/latest/aws-multi-region-fundamentals/aws-multi-region-fundamentals.pdf)。AWS 的多区域指南也说，大多数用户在单个区域内用多个可用区或区域级服务，就能达到工作负载的韧性目标[[5]](https://docs.aws.amazon.com/pdfs/prescriptive-guidance/latest/aws-multi-region-fundamentals/aws-multi-region-fundamentals.pdf)。

单区域多可用区是第一道防线，SRE-03 讲过它的前提：故障要互相独立。AWS 关于静态稳定的文章给了这道防线的设计方式：在三个可用区里部署，任意两个的容量就足以承载全部负载，这样一个可用区出事，其他可用区完全不受影响[[8]](https://builder.aws.com/content/3K9SiqiJ369TGkkGzqPM95BuYWI/static-stability-using-availability-zones)。为了让可用区真正独立，AWS 把 EC2 的 NAT 网关做成了可用区级的服务[[8]](https://builder.aws.com/content/3K9SiqiJ369TGkkGzqPM95BuYWI/static-stability-using-availability-zones)，客户要在每个可用区各建一个。静态稳定的意思是，依赖受损时，系统整体仍能继续工作[[8]](https://builder.aws.com/content/3K9SiqiJ369TGkkGzqPM95BuYWI/static-stability-using-availability-zones)。SRE-12 和 SRE-13 讲过这种做法的容量成本：三个可用区时总容量超配 50%。

### 1.3 SLA 的单位也是区域

云的 SLA 写的就是这一层。EC2 的区域级 SLA 要求所有运行中的实例同时部署在同一区域的两个或以上可用区，承诺每个区域的月度可用率至少 99.99%[[4]](https://aws.amazon.com/compute/sla/)；单个实例的实例级 SLA 是 99.5%[[4]](https://aws.amazon.com/compute/sla/)。

两个数差了一个数量级以上的不可用时间（推论）：99.5% 在 30 天里允许约 3.6 小时不可用，99.99% 只允许约 4.3 分钟。差的这一截，就是「部署在多个可用区」这个客户的动作换来的。SRE-17 讲过 SLA 按区域计算，一个区域不达标，不能被其他区域平均掉；这里补的是另一面：一个区域整体坏了，多可用区也帮不上忙。

![单区域多可用区是第一道防线：任意两个可用区要能扛住全部负载](assets/22-cloud-also-fails/fig-02.svg)

云负责云本身，你负责云中的部分；多可用区是你那一半的第一道防线，挡得住一个可用区的故障。

## 第 2 章 · 公开事故：故障以区域为单位，持续几个小时

### 2.1 【公开事故】八起事故的时长

下表按时间顺序排列八起公开的云事故。时长按各家报告给出的起止时间复算，口径是报告写的影响期，不是每个客户感受到的时长。

| 事故 | 范围 | 起止（报告口径） | 时长（本文复算） |
|---|---|---|---|
| AWS S3，2017-02-28 | us-east-1 | 9:37 开始执行命令，13:54 分配子系统恢复，S3 恢复正常（太平洋时间）[[9]](https://aws.amazon.com/message/41926/) | 4 小时 17 分钟（257 分钟） |
| Google Cloud 网络，2019-06-02 | 美国多个区域 | 11:45 至 16:10 全面恢复（太平洋时间），按区域 3 小时 19 分钟至 4 小时 25 分钟[[2]](https://status.cloud.google.com/incident/cloud-networking/19009) | 4 小时 25 分钟（265 分钟，最长区域） |
| AWS Kinesis，2020-11-25 | us-east-1 | 5:15 第一批告警，22:23 恢复正常（太平洋时间）[[10]](https://aws.amazon.com/message/11201/) | 17 小时 8 分钟（1,028 分钟） |
| AWS 内部网络，2021-12-07 | us-east-1 | 7:30 至 14:22 网络设备全部恢复（太平洋时间）[[11]](https://aws.amazon.com/message/12721/) | 6 小时 52 分钟（412 分钟） |
| Azure WAN，2023-01-25 | 多个区域 | 07:08 至 12:43 UTC[[12]](https://azure.status.microsoft/status/history/?trackingId=VSG1-B90) | 5 小时 35 分钟（335 分钟） |
| Google Cloud Service Control，2025-06-12 | 全球 | 10:49 至 13:49（太平洋时间），报告写时长 3 小时[[13]](https://status.cloud.google.com/incidents/ow5i3PPK96RduMcb1SsW) | 3 小时（180 分钟） |
| AWS DynamoDB DNS，2025-10-19/20 | us-east-1 | 23:48 至次日 14:20（太平洋时间），分三段影响期[[3]](https://aws.amazon.com/message/101925/) | 14 小时 32 分钟（872 分钟） |
| Cloudflare，2025-11-18 | 全球 | 11:20 开始，17:06 全部系统恢复正常（UTC）[[14]](https://blog.cloudflare.com/18-november-2025-outage/) | 5 小时 46 分钟（346 分钟） |

### 2.2 读这张表

几样东西要留意。

**持续时间以小时计**。最短的 3 小时，最长的超过 17 小时。SRE-11 讲过，RTO 越紧，越要靠事先准备好的手段；AWS 的多区域指南给最关键的工作负载列的最大 RTO 是 15 分钟[[5]](https://docs.aws.amazon.com/pdfs/prescriptive-guidance/latest/aws-multi-region-fundamentals/aws-multi-region-fundamentals.pdf)。两者之间差了一到两个数量级（本文推算）。如果一个服务的恢复方案是「等云恢复」，它的实际 RTO 就是这张表里的数字。

**范围常常超过一个可用区**。2019 年 Google Cloud 的网络拥塞，影响了 us-central1、us-east1、us-east4、us-west2、northamerica-northeast1 和 southamerica-east1 的实例[[2]](https://status.cloud.google.com/incident/cloud-networking/19009)；拥塞的链路集中在美国中部和东部之间，美国东部的客户受影响更重[[2]](https://status.cloud.google.com/incident/cloud-networking/19009)。Azure 2023 年的事故里，客户连接多个 Azure 区域里的资源时遇到长延迟或超时，Microsoft 365 等服务也受影响[[12]](https://azure.status.microsoft/status/history/?trackingId=VSG1-B90)。这类故障，多可用区挡不住。

**发现很快，恢复很慢**。Azure 2023 年那次，监控在命令执行后 5 分钟内就发现了 WAN 的问题并告警[[12]](https://azure.status.microsoft/status/history/?trackingId=VSG1-B90)，恢复仍然用了 5 个多小时。Google Cloud 2025 年那次，SRE 团队 2 分钟内开始分诊[[13]](https://status.cloud.google.com/incidents/ow5i3PPK96RduMcb1SsW)，us-central1 仍然花了约 2 小时 40 分钟才完全恢复[[13]](https://status.cloud.google.com/incidents/ow5i3PPK96RduMcb1SsW)。SRE-07 讲过先止损、再找根因；对云的客户来说，云内部的止损手段不在自己手上，能做的只有自己这一侧的切换和降级（推论）。

**影响期不等于完全恢复**。Cloudflare 2025 年那次，核心流量 14:30 已基本恢复正常[[14]](https://blog.cloudflare.com/18-november-2025-outage/)，全部系统到 17:06 才恢复[[14]](https://blog.cloudflare.com/18-november-2025-outage/)。AWS 2025 年那次，报告明确说事件有三段不同的客户影响期[[3]](https://aws.amazon.com/message/101925/)。自己的影响期要按自己的服务记，不能直接搬报告的起止时间。

![公开的云事故以小时计：最短 3 小时，最长 17 小时，而最严格的 RTO 是 15 分钟](assets/22-cloud-also-fails/fig-03.svg)


云的故障以小时计、常常跨可用区，「等云恢复」的实际 RTO 就是这些小时数。

## 第 3 章 · 区域内的服务互相依赖

### 3.1 【公开事故】Kinesis 2020：一个服务拖住一串

2020 年 11 月 25 日，AWS 给 Kinesis 的前端集群加容量。新加的容量让集群里所有服务器的线程数超过了操作系统配置允许的上限[[10]](https://aws.amazon.com/message/11201/)；超限以后，缓存构建无法完成，前端服务器拿到的分片映射无用，没法把请求路由到后端[[10]](https://aws.amazon.com/message/11201/)。

故障没有停在 Kinesis。报告列出了一串受影响的服务[[10]](https://aws.amazon.com/message/11201/)：

- **Cognito**：长时间的 Kinesis 故障触发了 Cognito 缓冲代码里一个潜伏的缺陷，Cognito 的 Web 服务器开始阻塞在积压的 Kinesis 缓冲上[[10]](https://aws.amazon.com/message/11201/)。
- **CloudWatch**：错误率和延迟升高，绝大多数指标没能成功处理[[10]](https://aws.amazon.com/message/11201/)。
- **Lambda**：从 6:15 开始，指标数据在本地的缓冲大到引起了函数调用所在主机的内存争用，错误率上升[[10]](https://aws.amazon.com/message/11201/)。

恢复也慢。前端集群由数千台服务器组成，报告说只能以每小时几百台的速度把服务器加回集群[[10]](https://aws.amazon.com/message/11201/)。从第一批告警到恢复正常，用了 17 个多小时（本文复算）。AWS 的改进项，短期是换更大的服务器、减少服务器总数，从而减少每台服务器需要的线程数[[10]](https://aws.amazon.com/message/11201/)；中期是加速前端集群的单元化[[10]](https://aws.amazon.com/message/11201/)，也就是 SRE-12 讲的 cell。

### 3.2 【公开事故】2021 和 2025：新资源起不来

另外两起 us-east-1 的事故里，有一个共同的现象：已经在跑的东西基本没事，要新建的东西建不出来。

2021 年 12 月，运行中的 EC2 实例不受影响，但客户用来启动新实例、查询现有实例的 EC2 API，从 7:33 开始错误率和延迟升高[[11]](https://aws.amazon.com/message/12721/)；RDS、EMR、Workspaces 的客户因此无法创建新资源[[11]](https://aws.amazon.com/message/12721/)。受影响区域的控制台登录也失败[[11]](https://aws.amazon.com/message/12721/)；支持中心同样依赖内部网络，从 7:33 到 14:25 创建工单受影响[[11]](https://aws.amazon.com/message/12721/)。

2025 年 10 月，触发点是 DynamoDB 的 DNS 自动化管理系统里一个潜伏的竞态条件，它给区域端点留下了一条错误的空 DNS 记录，自动化没能修复[[3]](https://aws.amazon.com/message/101925/)。工程师在 10 月 20 日 00:38 确认 DNS 状态是故障源[[3]](https://aws.amazon.com/message/101925/)，2:25 恢复了全部 DNS 信息，全局表的副本在 2:32 追平[[3]](https://aws.amazon.com/message/101925/)。DynamoDB 本身恢复以后，EC2 的一个内部管理组件（DWFM）进入了拥塞崩溃，4:14 工程师开始限流并有选择地重启它的主机，才清空了队列并于 5:28 重建全部主机租约[[3]](https://aws.amazon.com/message/101925/)；随后 Network Manager 积压的网络配置下发拖慢了新实例联网，新实例启动失败持续到 10:36，10:37 起陆续可以启动但部分新实例仍有连通性问题，加上逐步放开限流，EC2 API 与新实例启动直到 13:50 才全部恢复正常[[3]](https://aws.amazon.com/message/101925/)。SRE-14 讲过这起事故的数据面细节，这里只看客户这一侧：DynamoDB 两个多小时恢复，客户的扩容与新建能力受影响了约 14 个小时。

### 3.3 客户这一侧的教训

由这两节可以得出几条（推论）：

1. **依赖是传递的**。一个服务直接用的是 Lambda，间接依赖的是 Kinesis 和 CloudWatch。客户画依赖图，要画到云服务之间的依赖，云的公开报告是最好的材料。
2. **新建比运行更脆弱**。2021 和 2025 两起事故里，跑着的东西大多没事，扩容、替换、新建坏得最久。SRE-13 讲过，切流工具不要依赖控制面；扩容和故障替换也一样，SRE-12 讲的静态稳定是答案：平时就把容量准备好，出事时不需要新建任何东西。
3. **观测和支持渠道也在依赖链上**。2021 年那次，控制台登录和支持工单都受影响；SRE-21 讲过监控和被监控系统共享故障域的后果。客户的应急手册里，要有一条不依赖云控制台的路径。

![区域内的依赖链：一个服务坏了，依赖它的服务一串跟着坏，新资源先起不来](assets/22-cloud-also-fails/fig-04.svg)


依赖链在一个区域之内传。还有一类通道能越过区域的边界：全局的控制面和全局复制的数据。

## 第 4 章 · 全局的控制面和数据绕过了区域隔离

### 4.1 【公开事故】Google Cloud 2025：一条策略数据，几秒钟到全球

SRE-09 从变更的角度讲过 2025 年 6 月 12 日 Google Cloud 的事故，这里只看它对客户的意义：为什么各区域同时坏。

触发点是一条写入 Service Control 所用 Spanner 表的策略变更，这条策略数据里有意外的空白字段[[13]](https://status.cloud.google.com/incidents/ow5i3PPK96RduMcb1SsW)。配额管理是全局性的，所以这份元数据在几秒钟内就复制到了全球[[13]](https://status.cloud.google.com/incidents/ow5i3PPK96RduMcb1SsW)。处理它的新代码早已随二进制按区域逐个发布过，但发布期间那条代码路径从没被执行过，因为要一次策略变更才能触发它[[13]](https://status.cloud.google.com/incidents/ow5i3PPK96RduMcb1SsW)；没有合适的错误处理，空指针让二进制崩溃[[13]](https://status.cloud.google.com/incidents/ow5i3PPK96RduMcb1SsW)。

二进制是按区域发布的，数据是全局复制的（推论）。区域隔离挡住的是逐个区域发布的东西；全局复制的数据一写进去，就同时到了每个区域。恢复阶段，us-central1 这样的大区域里，Service Control 任务重启时对底层依赖产生了惊群效应[[13]](https://status.cloud.google.com/incidents/ow5i3PPK96RduMcb1SsW)，因为没有实现随机的指数退避[[13]](https://status.cloud.google.com/incidents/ow5i3PPK96RduMcb1SsW)，最长花了约 2 小时 40 分钟才完全恢复[[13]](https://status.cloud.google.com/incidents/ow5i3PPK96RduMcb1SsW)。

Google Cloud 的改进项里有两条直接相关：把 Service Control 的架构模块化，让功能相互隔离并且失败开放[[13]](https://status.cloud.google.com/incidents/ow5i3PPK96RduMcb1SsW)；所有对关键二进制的改动都要有功能开关保护，并默认关闭[[13]](https://status.cloud.google.com/incidents/ow5i3PPK96RduMcb1SsW)。

### 4.2 【公开事故】另外三种跨区域的通道

| 事故 | 跨区域的通道 | 报告原文 |
|---|---|---|
| Google Cloud 2019 网络 | 网络控制面 | 受影响区域里的网络控制面作业及其支撑设施，被配置为遇到维护事件就停止[[2]](https://status.cloud.google.com/incident/cloud-networking/19009)；两个通常无害的配置错误加一个软件缺陷共同引发了故障[[2]](https://status.cloud.google.com/incident/cloud-networking/19009) |
| Azure 2023 WAN | 广域网路由 | 一条在不同型号路由器上行为不同的标准命令，在标准流程之外执行，导致 IGP 域里所有 WAN 路由器重新计算可达性[[12]](https://azure.status.microsoft/status/history/?trackingId=VSG1-B90) |
| AWS S3 2017 | 状态页 | 事故开始到 11:37，AWS 无法在服务健康面板上更新各服务的状态，因为面板的管理控制台依赖 S3[[9]](https://aws.amazon.com/message/41926/)；事后改为跨多个区域运行[[9]](https://aws.amazon.com/message/41926/) |

S3 那一行 SRE-07 和 SRE-08 讲过。三行合起来看（推论）：控制面、路由、状态页这类「管着多个区域」的东西，本身常常是一个全局的单点，它们出问题时，各区域的隔离不起作用。

### 4.3 客户自己的全局依赖

客户这一侧也有全局依赖，常常不在架构图上。AWS 的多区域指南举了一个例子：如果工作负载用 Route 53，要知道它的控制面在 us-east-1，也就是依赖了那个特定区域的控制面[[5]](https://docs.aws.amazon.com/pdfs/prescriptive-guidance/latest/aws-multi-region-fundamentals/aws-multi-region-fundamentals.pdf)。SRE-13 讲过 2021 年 12 月 Route 53 的 API 受损了 7 小时，已有的记录和解析不受影响；切流方案如果要在故障时修改 DNS 记录，用的正是这个控制面。

由此可以列一张客户侧的全局依赖清单（建议）：

| 类别 | 例子 | 要问的问题 |
|---|---|---|
| DNS 和流量入口 | 托管 DNS、全局负载均衡、CDN | 切流要改的东西，控制面在哪个区域 |
| 身份 | 云账号的登录和令牌服务、第三方身份提供商 | 出事时能不能登录控制台和调 API |
| 全局配置 | 功能开关、配额、策略 | 一次写入会不会同时到所有区域 |
| 镜像和制品 | 镜像仓库、制品库 | 新实例启动时从哪里拉 |
| 观测和告警 | 托管监控、状态页、值班工具 | 和业务共享哪个区域 |

![全局的控制面和数据绕过区域隔离：二进制逐区发布，数据几秒到全球](assets/22-cloud-also-fails/fig-05.svg)


全局依赖说明了故障为什么跨区域。故障发生以后，还要比较两个数：云赔多少，自己损失多少。

## 第 5 章 · SLA 赔的是账单，不是损失

### 5.1 SLA 的算术

EC2 的区域级 SLA 按月度可用率分档赔付服务抵扣：低于 99.99% 但不低于 99.0%，赔 10%；低于 99.0% 但不低于 95.0%，赔 30%；低于 95.0%，赔 100%（主编按原文核对）[[4]](https://aws.amazon.com/compute/sla/)。

用第 2 章的几个时长，按 30 天的月份、全月只有这一次故障，套这几个档（本文推算，示意；每个服务的 SLA 定义和计算口径不同，这里只借用 EC2 的档位说明结构）：

| 故障时长 | 月度可用率 | 赔付档 | 相当于 99.9% SLO 月度预算的倍数 |
|---|---|---|---|
| 4 小时 17 分钟 | 99.41% | 10% | 5.9 |
| 6 小时 52 分钟 | 99.05% | 10% | 9.5 |
| 17 小时 8 分钟 | 97.62% | 30% | 23.8 |

99.9% 的 SLO 在 30 天里的错误预算是 43.2 分钟（SRE-02 的算法）。一次 7 个小时的区域故障，把一个 99.9% 的服务近十个月的预算一次用掉（本文推算）。

### 5.2 赔付和损失不在一张表上

SLA 的赔付是受影响服务当月账单的一个比例（推论）。示意：一个服务每月在这项云服务上花 10 万，区域坏 7 小时，按 10% 的档赔 1 万的服务抵扣。这 1 万和业务这 7 小时的损失——收入、用户、合同罚则——没有关系。

所以 SLA 不能当成容灾方案（推论）。它的用处是两样：一是告诉你云承诺的那一半有多高，用来算自己的串联可用性（SRE-03 第 1 章的乘法）；二是事后的赔付申请。「目标」一项里的数字，要由自己的架构兑现。

### 5.3 RTO 分档：等云恢复，够不够

AWS 的多区域指南把 RTO 定义为服务中断到恢复之间可接受的最大延迟[[5]](https://docs.aws.amazon.com/pdfs/prescriptive-guidance/latest/aws-multi-region-fundamentals/aws-multi-region-fundamentals.pdf)，RPO 定义为距离上一个数据恢复点可接受的最长时间[[5]](https://docs.aws.amazon.com/pdfs/prescriptive-guidance/latest/aws-multi-region-fundamentals/aws-multi-region-fundamentals.pdf)，并给了一个分档的例子（主编按原文核对）[[5]](https://docs.aws.amazon.com/pdfs/prescriptive-guidance/latest/aws-multi-region-fundamentals/aws-multi-region-fundamentals.pdf)：

| 档位 | 最大 RTO | 最大 RPO | 适用 |
|---|---|---|---|
| Platinum | 15 分钟 | 5 分钟 | 关键业务 |
| Gold | 15 分钟到 6 小时 | 2 小时 | 重要但非关键 |
| Silver | 6 小时到几天 | 24 小时 | 非关键 |

同一份指南还说，发现一次故障至少要 5 分钟，运维人员介入、决定恢复步骤并执行，还要再花 10 分钟[[5]](https://docs.aws.amazon.com/pdfs/prescriptive-guidance/latest/aws-multi-region-fundamentals/aws-multi-region-fundamentals.pdf)。5 加 10 是 15 分钟，正好是 Platinum 的全部 RTO（本文推算）：Platinum 档的服务，切换不能等人从头判断，要事先准备好、一键执行。

拿第 2 章的八起事故对照这张表（本文统计）：时长不超过 6 小时的有五起（3 小时到 5 小时 46 分钟），超过 6 小时的有三起（6 小时 52 分钟、14 小时 32 分钟、17 小时 8 分钟）。对 Silver 档的服务，「等云恢复」大多数时候是一个可以接受的方案；对 Gold 档，它在八起里有三起不够；对 Platinum 档，它一起也不够。

这张对照表就是决定要不要多区域的起点（建议）：先按业务定档，再看「等云恢复」在哪一档不够。不够的那部分，才值得花多区域的钱。

![SLA 赔的是账单：7 小时的区域故障赔 10%，却用掉 99.9% 服务近十个月的预算](assets/22-cloud-also-fails/fig-06.svg)


SLA 只赔账单的一部分；「等云恢复」在 Platinum 一档一起也不够，在 Gold 一档有三起不够。不够的部分要靠多区域补。

## 第 6 章 · 多区域：成本翻倍，做不好可用性更低

### 6.1 先问需不需要

AWS 的多区域指南开头就说，大多数用户在单个区域里用多个可用区或区域级服务，就能达到韧性目标[[5]](https://docs.aws.amazon.com/pdfs/prescriptive-guidance/latest/aws-multi-region-fundamentals/aws-multi-region-fundamentals.pdf)；要确认多区域架构对工作负载是正确的选择，因为这类架构很有挑战，构建不当，整体可用性可能反而下降[[5]](https://docs.aws.amazon.com/pdfs/prescriptive-guidance/latest/aws-multi-region-fundamentals/aws-multi-region-fundamentals.pdf)。

可用性下降的路径（推论）：多一个区域，就多一套部署、多一条复制链路、多一个切换流程；切换本身是 SRE-12 讲的「最少练的变更」，一次错误的切换，可能比原来的区域故障影响更大。

### 6.2 成本

指南对成本说得很直接：几种多区域模式里，最有把握达到恢复目标的是热备，它会让工作负载的成本翻倍[[5]](https://docs.aws.amazon.com/pdfs/prescriptive-guidance/latest/aws-multi-region-fundamentals/aws-multi-region-fundamentals.pdf)；预先部署时，备用区域的基础设施成本和主区域差不多，总成本因此翻倍[[5]](https://docs.aws.amazon.com/pdfs/prescriptive-guidance/latest/aws-multi-region-fundamentals/aws-multi-region-fundamentals.pdf)。多区域的成本来自更多的基础设施、更多的运维开销和更多的人力时间[[5]](https://docs.aws.amazon.com/pdfs/prescriptive-guidance/latest/aws-multi-region-fundamentals/aws-multi-region-fundamentals.pdf)。

把第 1 章的可用区冗余也算进去（本文推算，示意）：单区域三个可用区、任意两个扛得住全部负载，容量是峰值负载的 1.5 倍；再加一个同样配置的热备区域，就是 3.0 倍。这还没有算跨区域复制的流量和多出来的人。

### 6.3 数据决定架构

多区域里最难的是数据。指南说，多区域架构天然包含区域之间的网络分区，所以必须在可用性和一致性之间选[[5]](https://docs.aws.amazon.com/pdfs/prescriptive-guidance/latest/aws-multi-region-fundamentals/aws-multi-region-fundamentals.pdf)：

- **同步复制**：为了强一致而跨区域同步写，写延迟会增加一个数量级[[5]](https://docs.aws.amazon.com/pdfs/prescriptive-guidance/latest/aws-multi-region-fundamentals/aws-multi-region-fundamentals.pdf)。
- **异步复制**：主区域出故障时，很可能有写操作还在等待复制[[5]](https://docs.aws.amazon.com/pdfs/prescriptive-guidance/latest/aws-multi-region-fundamentals/aws-multi-region-fundamentals.pdf)；故障转移时需要一个数据协调流程，保证异步复制的数据存储处于事务一致的状态[[5]](https://docs.aws.amazon.com/pdfs/prescriptive-guidance/latest/aws-multi-region-fundamentals/aws-multi-region-fundamentals.pdf)。

于是有几种常见的模式：

| 模式 | 做法 | 代价 | 出处 |
|---|---|---|---|
| 主备 | 选一个主区域，在工作负载里做好切到备用区域的能力；写密集型推荐这种 | 切换时可能丢未复制的写 | [[5]](https://docs.aws.amazon.com/pdfs/prescriptive-guidance/latest/aws-multi-region-fundamentals/aws-multi-region-fundamentals.pdf) |
| 读本地、写全局 | 所有写去一个区域，异步复制到其他区域，任何区域都能读 | 本地读可能读到旧数据，要接受最终一致 | [[5]](https://docs.aws.amazon.com/pdfs/prescriptive-guidance/latest/aws-multi-region-fundamentals/aws-multi-region-fundamentals.pdf) |
| 主主 | 各区域都能写 | 要改写应用：智能路由、会话亲和、幂等事务、冲突处理 | [[5]](https://docs.aws.amazon.com/pdfs/prescriptive-guidance/latest/aws-multi-region-fundamentals/aws-multi-region-fundamentals.pdf) |
| 区域即 cell | 把客户分到不同区域，每个区域是一个 cell | 缩小影响范围；单个客户仍落在一个区域里（推论） | [[5]](https://docs.aws.amazon.com/pdfs/prescriptive-guidance/latest/aws-multi-region-fundamentals/aws-multi-region-fundamentals.pdf) |

托管数据库给了现成的积木：Aurora 全局数据库是一个写入的主区域加多个只读的辅助区域（该指南写最多 5 个，现行 Aurora 官方文档已支持最多 10 个辅助区域）[[5]](https://docs.aws.amazon.com/pdfs/prescriptive-guidance/latest/aws-multi-region-fundamentals/aws-multi-region-fundamentals.pdf)；DynamoDB 全局表由任意多个区域的多活副本表组成，每个副本都可读写[[5]](https://docs.aws.amazon.com/pdfs/prescriptive-guidance/latest/aws-multi-region-fundamentals/aws-multi-region-fundamentals.pdf)。SRE-12 和 SRE-14 讲过这两类复制的冲突处理和丢写窗口，选库之前先定数据走哪种模式。

![多区域的价钱：单区域三可用区 1.5 倍容量，加一个热备区域到 3.0 倍](assets/22-cloud-also-fails/fig-07.svg)

多区域把容量从 1.5 倍推到 3.0 倍，数据走哪种模式决定了架构。花了钱，还要守纪律，否则多出来的区域只是多出来的故障源。

## 第 7 章 · 多区域的纪律：区域之间不互相依赖

### 7.1 独立是第一条

AWS 的多区域指南把独立放在最前面：要保证工作负载在故障时能运行，主区域和备用区域之间不能有依赖，每个区域都要能独立运行[[5]](https://docs.aws.amazon.com/pdfs/prescriptive-guidance/latest/aws-multi-region-fundamentals/aws-multi-region-fundamentals.pdf)。工作负载内部的微服务之间不建议跨区域调用，要保持区域隔离[[5]](https://docs.aws.amazon.com/pdfs/prescriptive-guidance/latest/aws-multi-region-fundamentals/aws-multi-region-fundamentals.pdf)。

这一条最容易在演进中被打破（推论）。一个新功能为了省事，直接调了另一个区域的服务；一个共享的配置中心、身份服务或镜像仓库只部署在主区域；备用区域平时不接流量，没人发现它依赖了主区域的东西。第 4 章的全局依赖清单，要逐区域再过一遍。

### 7.2 指南里的几条纪律

| 纪律 | 指南原文的意思 | 挡住什么（推论） |
|---|---|---|
| 一次部署一个区域 | 部署流水线和流程要设计成一次只部署到一个区域，而不是同时部署多个区域[[5]](https://docs.aws.amazon.com/pdfs/prescriptive-guidance/latest/aws-multi-region-fundamentals/aws-multi-region-fundamentals.pdf) | 一次坏的发布同时打坏所有区域；SRE-09 的分阶段发布在区域这一层的形式 |
| 按区域隔离权限 | 为了多区域的区域隔离，按区域隔离角色[[5]](https://docs.aws.amazon.com/pdfs/prescriptive-guidance/latest/aws-multi-region-fundamentals/aws-multi-region-fundamentals.pdf) | 一个区域的凭据或权限问题扩散到其他区域 |
| 配额一致 | 跨区域部署时，要确保账号里所有服务配额在各区域之间一致[[5]](https://docs.aws.amazon.com/pdfs/prescriptive-guidance/latest/aws-multi-region-fundamentals/aws-multi-region-fundamentals.pdf) | 切过去以后才发现备用区域扩不上去 |
| 从备用区域看主区域 | 从备用区域运行健康检查和合成测试，给主区域一个外部视角[[5]](https://docs.aws.amazon.com/pdfs/prescriptive-guidance/latest/aws-multi-region-fundamentals/aws-multi-region-fundamentals.pdf) | 主区域的监控和主区域一起坏（SRE-21 第 9 章） |
| 盯复制延迟 | Aurora 全局数据库和 DynamoDB 全局表都有默认的复制延迟指标[[5]](https://docs.aws.amazon.com/pdfs/prescriptive-guidance/latest/aws-multi-region-fundamentals/aws-multi-region-fundamentals.pdf) | 切换时才发现备用区域落后了很久 |

### 7.3 切换：动作自动，决定由人

指南对故障转移的分工写得很清楚：切换动作本身应该 100% 自动化，但是否启动切换，要由人来决定，通常是组织里事先指定的少数几个人[[5]](https://docs.aws.amazon.com/pdfs/prescriptive-guidance/latest/aws-multi-region-fundamentals/aws-multi-region-fundamentals.pdf)。AWS 也提供了托管的多区域恢复服务 ARC Region switch，可以用作切换机制[[5]](https://docs.aws.amazon.com/pdfs/prescriptive-guidance/latest/aws-multi-region-fundamentals/aws-multi-region-fundamentals.pdf)。

这和本书的主线一致：执行交给自动化，签字留给人。人要决定的是一件自动化不知道的事（推论）：这次故障会持续多久，值不值得付切换的代价，包括第 6 章的丢写和数据协调。第 5 章算过，发现加人工介入就要 15 分钟；要在 Platinum 的 RTO 里完成，切换的判断标准要事先写好，到时候人只核对、签字，不从头分析（建议）。

### 7.4 没演练过的切换等于没有

指南的原话是：未经测试的恢复方案，等于没有恢复方案[[5]](https://docs.aws.amazon.com/pdfs/prescriptive-guidance/latest/aws-multi-region-fundamentals/aws-multi-region-fundamentals.pdf)。定期测试还能积累运维经验，让团队在真正出事时快速、可靠地恢复[[5]](https://docs.aws.amazon.com/pdfs/prescriptive-guidance/latest/aws-multi-region-fundamentals/aws-multi-region-fundamentals.pdf)。因为切换涉及多个团队，指南建议制定组织层面的多区域故障转移策略，提供必要的协调和一致性[[5]](https://docs.aws.amazon.com/pdfs/prescriptive-guidance/latest/aws-multi-region-fundamentals/aws-multi-region-fundamentals.pdf)。

SRE-16 讲过演练的做法。多区域的演练要额外验证三件事（建议）：备用区域在没有主区域的情况下能独立起来（7.1）；切换动作在主区域控制面不可用时也能执行（第 4 章）；切回来的流程也练过，切回往往比切走更少练。

![多区域的纪律：区域之间不互相依赖，一次只部署一个区域，切换动作自动、决定由人](assets/22-cloud-also-fails/fig-08.svg)

多区域挡住的是一个区域的故障，挡不住一家厂商所有区域一起出的问题。那是多云要回答的问题。

## 第 8 章 · 多云：挡住单一厂商的故障，换来复杂度

### 8.1 为什么上多云

Google Cloud 的架构文档列了多云的几种常见动因。避免被单一云厂商锁定是其中之一[[6]](https://docs.cloud.google.com/architecture/hybrid-multicloud-patterns/drivers)；遵守数据主权的法律法规是另一个，最常见的情形是业务扩展到新的地区或国家，要符合当地的数据托管规定[[6]](https://docs.cloud.google.com/architecture/hybrid-multicloud-patterns/drivers)。

多云的架构模式分两大类：一类是分布式的，把工作负载或应用组件分散部署到不同的环境[[15]](https://web.archive.org/web/20261116145443/https://docs.cloud.google.com/architecture/hybrid-multicloud-patterns-and-practices)；一类是冗余的，在多个计算环境里部署同样的应用和组件[[15]](https://web.archive.org/web/20261116145443/https://docs.cloud.google.com/architecture/hybrid-multicloud-patterns-and-practices)。只有后一类直接针对可靠性（推论）：同一个应用在两家云上各有一份，一家出事，切到另一家。

### 8.2 代价

同一份文档也写了单云的好处：降低复杂度、服务之间内建集成，以及承诺使用折扣这类成本优化手段[[6]](https://docs.cloud.google.com/architecture/hybrid-multicloud-patterns/drivers)。多云的常见挑战包括管理复杂度上升、保持一致的安全[[6]](https://docs.cloud.google.com/architecture/hybrid-multicloud-patterns/drivers)；建一支具备多云技能的团队可能很贵，可能需要扩充团队[[6]](https://docs.cloud.google.com/architecture/hybrid-multicloud-patterns/drivers)。

对冗余多云，代价还要具体一层（推论）：

| 代价 | 原因 |
|---|---|
| 只能用两边都有的能力 | 托管数据库、消息队列、身份服务各家不同，要么自己运维，要么写两套 |
| 数据要跨厂商复制 | 第 6 章的同步和异步取舍还在，而且链路更长、出网流量要付费 |
| 切换路径更长 | DNS、证书、密钥、配置都要在两边各有一份，并保持一致 |
| 演练更难 | 两家云的故障模式不同，演练要覆盖两套 |

第 6 章说多区域做不好可用性会下降；多云把同样的风险再放大一层（推论）。

### 8.3 【公开事故】多云挡不住的：所有环境共用的第三方

2024 年 7 月 19 日，CrowdStrike 作为日常操作，给 Windows 传感器发布了一次内容配置更新，导致系统崩溃[[16]](https://www.crowdstrike.com/wp-content/uploads/2024/08/Executive-Summary_Root-Cause-Analysis_Channel-File-291.pdf)。Microsoft 估计这次更新影响了 850 万台 Windows 设备，不到全部 Windows 设备的 1%[[17]](https://blogs.microsoft.com/blog/2024/07/20/helping-our-customers-through-the-crowdstrike-outage/)；比例虽小，但因为使用 CrowdStrike 的企业运行着不少关键服务，造成了广泛的经济和社会影响[[17]](https://blogs.microsoft.com/blog/2024/07/20/helping-our-customers-through-the-crowdstrike-outage/)。

SRE-09 从变更的角度讲过这起事故。对多云的意义是（推论）：一个安全代理、一个基础镜像、一个配置系统，如果在两家云上都装着，它就是两家云共同的故障域。多云挡的是云厂商这一层的相关故障，挡不住自己在所有环境里装的同一个组件。SRE-03 讲的相关故障，在这里换了一个来源。

### 8.4 监管开始管云的集中度

金融业的监管已经把云厂商当成需要单独看待的风险。欧盟的《数字运营韧性法案》（DORA）从 2025 年 1 月 17 日开始适用，要求银行、保险机构、投资机构等金融实体能承受、应对 ICT 中断并从中恢复[[18]](https://www.eiopa.europa.eu/digital-operational-resilience-act-dora_en)；它适用于 20 类金融机构和 ICT 第三方服务提供商[[18]](https://www.eiopa.europa.eu/digital-operational-resilience-act-dora_en)。英国的金融监管机构从 2026 年 7 月 13 日起开始监管首批关键第三方[[19]](https://www.bankofengland.co.uk/news/2026/july/uk-financial-regulators-to-begin-overseeing-critical-third-parties-announced-by-hmt)，英国财政部首批指定的四家都是全球云和技术服务商：AWS、Google Cloud、Microsoft 和 Oracle 的相关实体[[19]](https://www.bankofengland.co.uk/news/2026/july/uk-financial-regulators-to-begin-overseeing-critical-third-parties-announced-by-hmt)。

对受监管的行业，「要不要多区域、多云」不完全是工程决定（推论）。监管要求的是能承受、应对和恢复，并不直接规定用哪种架构；第 5 章那张对照表，就是向监管说明「等云恢复够不够」的材料。

![多云挡住的和挡不住的：云厂商的故障挡得住，所有环境共用的组件挡不住](assets/22-cloud-also-fails/fig-09.svg)

多区域和多云花的都是冗余的钱。云上还有一类容量，用可靠性换价格。

## 第 9 章 · 便宜的容量：Spot 和跨可用区流量

### 9.1 Spot：收回前的通知有多长

三家云都有可以被随时收回的低价容量，收回前的通知时间不同：

| 云 | 通知 | 出处 |
|---|---|---|
| AWS | 停止或终止 Spot 实例前两分钟发出中断通知 | [[20]](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/spot-instance-termination-notices.html) |
| Azure | 需要收回容量时，提前 30 秒驱逐 Spot 虚拟机 | [[21]](https://learn.microsoft.com/en-us/azure/virtual-machines/spot-vms) |
| Google Cloud | 把虚拟机默认元数据里的 preempted 值改成 TRUE 作为抢占通知；通知间隔默认 0 秒（随后尽力而为的关机期最长 30 秒），创建时可设为 120 秒 | [[22]](https://docs.cloud.google.com/compute/docs/instances/spot) |

Azure 的文档说，Spot 虚拟机适合能承受中断的工作负载，例如批处理作业、开发测试环境和大规模计算[[21]](https://learn.microsoft.com/en-us/azure/virtual-machines/spot-vms)。

通知时间要和 SRE-18 第 5 章讲的优雅终止对上（推论）。Kubernetes 默认的宽限期是 30 秒；在 Azure 上，30 秒的通知全部用完，也只够一次默认宽限期，节点上的 Pod 还要排空、重新调度、新 Pod 还要就绪。示意：一个服务摘流量加处理在途请求要 45 秒，在 AWS 的两分钟里来得及，在 Azure 的 30 秒里来不及。跑在 Spot 上的服务，要写明它的排空时间和所在云的通知时间。

另一条是相关性（推论）：Spot 的收回常常是成批的，同一个实例类型、同一个可用区的容量紧张时，一批实例一起被收回。SRE-03 讲的相关故障在这里是常态，Spot 上的副本不能当成彼此独立的冗余。

### 9.2 跨可用区的流量也要付钱

多可用区不只是多付机器的钱。EC2、RDS 等服务在同一区域内跨可用区传输数据，每个方向按每 GB 0.01 美元计费[[23]](https://aws.amazon.com/ec2/pricing/on-demand/)。

示意：一个跨可用区复制的数据库，每月复制 50 TB，按发出和接收两个方向计费，每月约 1,000 美元（本文推算）。这笔钱在账单上常常记在「数据传输」下面，不在「可靠性」下面（推论）。FinOps 要把它们归到正确的地方，否则削减成本时，第一个被砍的可能就是跨可用区的副本。

![便宜的容量用可靠性换价格：Spot 的通知从 30 秒到两分钟，排空要在通知里完成](assets/22-cloud-also-fails/fig-10.svg)

冗余和便宜容量都是成本决定，也都是可靠性决定。两者要放在同一张表上看，这是 FinOps 要做的事。

## 第 10 章 · FinOps：工程、财务、业务一起管成本

### 10.1 定义和框架

FinOps 基金会的定义是：FinOps 是一套运营框架和文化实践，通过工程、财务和业务团队的协作，最大化技术的业务价值，支持及时的、基于数据的决策，并建立财务问责[[7]](https://www.finops.org/framework/)。

框架的骨架有三层（主编按原文核对）[[7]](https://www.finops.org/framework/)：

- **原则**六条：团队要协作；业务价值驱动技术决策；每个人对自己的技术用量负责；FinOps 数据要可访问、及时、准确；FinOps 要有中心团队支撑；利用云的可变成本模型。
- **阶段**三个：告知（Inform）、优化（Optimize）、运营（Operate）[[7]](https://www.finops.org/framework/)。
- **域**四个：理解用量和成本、量化业务价值、优化用量和成本、管理 FinOps 实践。每个域下面有分摊、异常管理、预测、预算、单位经济、架构与工作负载放置等能力。

范围（Scope）是跨技术类别划出、并与业务实体（如产品、成本中心或环境）对齐的一段支出[[7]](https://www.finops.org/framework/)；公有云、SaaS、数据中心、AI 在现行框架中属于技术类别（Technology Categories）。

### 10.2 从业者在关心什么

FinOps 基金会 2025 年的调查有 861 位受访者，代表约 690 亿美元的公有云支出[[24]](https://data.finops.org/2025-report/)。几个数：

- 工作负载优化和减少浪费是从业者明确的首要任务，其次是云支出的完整分摊和准确预测[[24]](https://data.finops.org/2025-report/)。
- 被问到未来 12 个月打算怎样使用 FOCUS 时，57% 有使用计划，24% 还在考虑，只有 18% 不打算采用[[24]](https://data.finops.org/2025-report/)。
- 欧洲有 53% 的 FinOps 实践已经在报告碳排放，比上一年增加 18%，增速低于 2024 年的预期[[24]](https://data.finops.org/2025-report/)。

FOCUS 是一个开放规范，把 AI、云、SaaS、数据中心等各类技术厂商的账单数据标准化，降低 FinOps 从业者的复杂度[[25]](https://focus.finops.org/)；2026 年 11 月核对时规范版本为 1.4（2026 年 12 月已发布 1.5）[[25]](https://focus.finops.org/)。它对多云的意义很直接（推论）：两家云的账单格式不同，要比较「同一个服务在两边各花多少」，先要统一格式。

### 10.3 FinOps 和可靠性的度量表怎样接上

「减少浪费」排第一，可靠性的冗余在账单上恰好长得像浪费（推论）：平时空着的备用容量、利用率只有 60% 的可用区、热备区域里不接流量的实例、跨可用区的复制流量。如果这些开销没有标明「为了哪个可靠性目标」，优化时就会被当成浪费砍掉。

所以成本报表和可靠性度量表要互相引用（建议）：

1. **冗余开销打标签**。每一项冗余（多可用区的超配、热备区域、跨区域复制、备份）在分摊时标明对应的服务和可靠性目标（SRE-11 的 RTO/RPO 档位）。
2. **用单位成本比较**。按「每千次请求」或「每个用户」算成本，冗余带来的单位成本上升，和它挡住的故障时长放在一起看。
3. **优化走评审**。降配、合并可用区、关掉热备，属于可靠性变更，走 SRE-09 的变更流程，评审时看第 5 章的对照表还成不成立。
4. **便宜容量写明代价**。Spot 的占比、通知时间、排空时间写进度量表（第 9 章）。

FinOps 的第一条原则是团队要协作[[7]](https://www.finops.org/framework/)。放在可靠性上，就是 SRE 要坐进成本的讨论，不让冗余在没人解释的情况下被删掉。

![FinOps 和可靠性度量表：冗余开销要标明为了哪个目标，否则会被当成浪费砍掉](assets/22-cloud-also-fails/fig-11.svg)

冗余在账单上像浪费，标明它为了哪个目标，成本和可靠性才对得上。云会怎样坏、坏多久、赔多少，多区域和多云的代价，冗余的钱，都要落到同一张度量表上。

## 第 11 章 · 云的度量表：依赖、兑现和成本

### 11.1 度量表上多出的三组列

云把一部分可靠性接了过去，要记清楚哪部分是云的、哪部分是自己的（建议）：

1. **依赖**：用了云的哪些区域、哪些全局服务，它们的控制面在哪里。
2. **兑现**：云坏几个小时时，自己的 RTO 和 RPO 靠什么兑现，演练过没有。
3. **成本**：冗余和便宜容量各花了多少钱，为了哪个目标。

按「服务 × 区域」一行记：

| 列 | 写什么 | 出自 |
|---|---|---|
| 共担边界 | 用的是哪类服务；哪些韧性由云负责，哪些由自己负责 | 第 1 章 |
| 部署 | 区域、可用区数；任意少一个可用区时容量够不够 | 第 1 章 |
| 依赖链 | 直接和间接依赖的云服务；参考云的公开报告补全 | 第 3 章 |
| 全局依赖 | DNS、身份、全局配置、镜像、观测；各自控制面所在的区域 | 第 4 章 |
| 新建依赖 | 扩容、替换、故障转移要不要起新实例；有没有静态稳定的余量 | 第 3 章 |
| 容灾档位 | RTO、RPO 的档位；「等云恢复」在这一档够不够 | 第 5 章 |
| 多区域 | 模式（主备、读本地写全局、主主、区域即 cell）；复制延迟 | 第 6 章 |
| 区域独立 | 跨区域调用、共享组件、配额、权限是否按区域隔离 | 第 7 章 |
| 切换 | 谁签字；判断标准；上次演练的日期和实测用时；切回练过没有 | 第 7 章 |
| 第三方共用组件 | 在所有环境里都装着的代理、镜像、配置系统 | 第 8 章 |
| 便宜容量 | Spot 占比、通知时间、排空时间 | 第 9 章 |
| 冗余成本 | 每项冗余的月成本、对应的目标；跨可用区和跨区域流量 | 第 9–10 章 |

### 11.2 【示意】一张度量表

下面是一个虚构服务的几行（全部为示意数字，读法来自前文的默认值和算例）：

| 项 | 表上的值 | 读法 |
|---|---|---|
| 容灾档位 | Gold，RTO 4 小时，单区域三个可用区 | 八起事故里有七起超过 4 小时（其中 Google Cloud 2019 按区域 3 小时 19 分钟至 4 小时 25 分钟）；「等云恢复」在这一档不够，要么改目标，要么补多区域 |
| 新建依赖 | 扩容靠 HPA 加节点自动扩容 | 2021 和 2025 两起事故里，新实例起不来的时间以小时计；按任意两个可用区扛得住全部负载留余量 |
| 全局依赖 | 切流要改托管 DNS 的记录 | 控制面在另一个区域；改成事先配好的健康检查切换，故障时不调控制面的 API |
| SLA | 这项云服务每月 10 万 | 一次 7 小时的区域故障按 10% 的档赔 1 万；业务损失另算 |
| 多区域 | 评估热备 | 容量从 1.5 倍到 3.0 倍；先查数据是主备还是读本地写全局 |
| Spot | 批处理 40% 跑在 Spot 上 | 通知两分钟；任务要能在通知内写完检查点，收回时最多重算一个检查点间隔（建议）；在线服务不上 Spot |
| 冗余成本 | 跨可用区复制每月 50 TB | 约 1,000 美元每月，标明对应的 RPO，不进「浪费」名单 |

![云的度量表：依赖、兑现、成本各占一组列，每一行回答云坏几个小时时靠什么](assets/22-cloud-also-fails/fig-12.svg)

### 11.3 度量表要按云的公开报告更新

这张表有一个别处没有的材料来源：云厂商的公开事故报告（推论）。每出一份报告，按第 2–4 章的读法过一遍：影响了哪些区域和服务，持续多久，有没有全局的通道，新建资源受影响多久。然后对照自己的度量表，看依赖链、全局依赖和「等云恢复够不够」三列要不要改。

SRE-08 讲过怎样读公开事故。对云的客户来说，读的目的不是评判云厂商，而是更新自己对云的假设：上一份报告说控制台登录也会失败，应急手册里就要有不靠控制台的路径；上一份报告说新实例启动与连通性受影响持续了约 14 个小时，容量余量就要按这个时长算。

## 第 12 章 · 反模式与边界

### 12.1 反模式

| 反模式 | 现象 | 原因 | 改法 |
|---|---|---|---|
| 把托管服务当成不会坏 | 一个区域出事，几个小时里什么也做不了 | 共担边界没画清 | 写明哪些韧性由自己负责（第 1 章） |
| 只部署一个可用区 | 一个可用区的故障就让服务停掉 | 区域级 SLA 的前提是多可用区 | 至少两个可用区，任意少一个时容量够（第 1 章） |
| 依赖图只画到直接依赖 | 一个没直接用的云服务坏了，自己跟着坏 | 云服务之间也互相依赖 | 用公开报告补全依赖链（第 3 章） |
| 故障时靠扩容和新建 | 区域出事时新实例起不来 | 新建比运行更脆弱 | 静态稳定，平时留够余量（第 3 章） |
| 切流要调控制面 | 切换工具在故障时用不了 | 控制面在出事的区域 | 事先配好、数据面执行的切换（第 4 章） |
| 拿 SLA 当容灾方案 | 赔了 10%，业务损失另算 | 赔付是账单的比例 | 按档位算「等云恢复」够不够（第 5 章） |
| 不定档就上多区域 | 成本翻倍，可用性没变好 | 没先确认需要 | 先按业务定档，只给不够的部分花钱（第 5–6 章） |
| 备用区域依赖主区域 | 切过去才发现起不来 | 跨区域调用和共享组件 | 区域独立，逐区域过全局依赖清单（第 7 章） |
| 同时部署所有区域 | 一次坏的发布打坏所有区域 | 区域隔离被发布流程绕过 | 一次只部署一个区域（第 7 章） |
| 切换从不演练 | 第一次切换就在事故里 | 没测试的恢复方案等于没有 | 定期演练，包括切回（第 7 章） |
| 以为多云挡住一切 | 所有环境共用的代理一起坏 | 相关故障换了来源 | 第三方共用组件单独列进度量表、分阶段发布（第 8 章） |
| Spot 上跑排空很慢的服务 | 收回时请求被硬切断 | 通知时间短于排空时间 | 按通知时间选工作负载（第 9 章） |
| 冗余开销不打标签 | 降本时冗余被当成浪费砍掉 | 成本和可靠性分两张表 | 冗余标明对应目标，降配走变更评审（第 10 章） |

### 12.2 边界

- **事故时长是报告的口径**。各家报告的起止时间定义不同，有的是第一个告警到全部恢复，有的分几段影响期；本文复算的时长只用于比较量级，不代表每个客户的感受。
- **八起事故不是抽样**。它们是有详细公开报告的事故，偏向影响大的；不能用它们推算云的故障频率或可用率。
- **SLA 和价格会变**。EC2 的 SLA 档位、跨可用区流量的价格、Spot 的通知时间，核对于 2026 年 11 月；其他服务、其他云的 SLA 口径不同。
- **成本倍数是容量的倍数**。1.5 倍和 3.0 倍只算了按峰值预留的容量，没有算存储、流量、许可和人力，也没有算按需扩缩带来的折扣。
- **监管的部分只到事实层**。本文只引了 DORA 的适用日期和范围、英国 CTP 的首批指定；具体义务以法规原文和监管机构的说明为准。
- **本篇没有讲私有云和混合云**。自建机房的可靠性见 SRE-03 和 SRE-12。

这些边界之内，前面各章的做法可以排成一张清单，给一个跑在云上的服务逐项检查。

## 第 13 章 · Runbook：评审一个服务对云的依赖

按下面的顺序过一遍，每一项写下结果和日期。

### 13.1 共担和部署

- [ ] **共担边界写明**：判定：列出所用的每类云服务，哪些韧性由云负责，哪些由自己负责。
- [ ] **多可用区**：判定：至少两个可用区；任意少一个可用区时，剩下的容量扛得住峰值。
- [ ] **可用区级的组件按可用区部署**：判定：NAT 网关这类可用区级的服务，每个可用区各有一个。

### 13.2 依赖

- [ ] **依赖链画到云服务之间**：判定：每个直接依赖的云服务，参考公开报告列出它的上游。
- [ ] **全局依赖有清单**：判定：DNS、身份、全局配置、镜像、观测各自的控制面所在区域已知。
- [ ] **故障时不需要新建**：判定：扩容、替换和切换不依赖在故障中起新实例；或者余量够撑过云事故的典型时长。
- [ ] **应急路径不靠控制台**：判定：控制台登录失败时，仍有命令行、事先配好的自动化或另一个区域的入口可用。

### 13.3 目标和兑现

- [ ] **容灾档位已定**：判定：每个服务有 RTO、RPO 的档位。
- [ ] **「等云恢复」对照过**：判定：拿公开事故的时长对照档位，写明够不够。
- [ ] **SLA 只用于算乘法**：判定：不把 SLA 赔付当成恢复手段。

### 13.4 多区域和多云（如适用）

- [ ] **模式写明**：判定：主备、读本地写全局、主主或区域即 cell，选择理由写在度量表上。
- [ ] **区域独立**：判定：没有跨区域的同步调用；共享组件、配额、权限按区域隔离。
- [ ] **一次部署一个区域**：判定：流水线不能同时部署多个区域。
- [ ] **从备用区域监控主区域**：判定：健康检查和合成测试从另一个区域发起。
- [ ] **切换动作自动，决定由人**：判定：判断标准事先写好，签字人名单已定。
- [ ] **切换和切回都演练过**：判定：有最近一次演练的日期和实测用时。
- [ ] **共用组件单独列出**：判定：在所有环境里都装着的代理、镜像、配置系统有清单，发布分阶段。

### 13.5 成本

- [ ] **冗余有标签**：判定：每项冗余开销标明服务和对应的目标。
- [ ] **跨可用区和跨区域流量单独列出**：判定：复制流量的月成本已知。
- [ ] **Spot 有边界**：判定：只跑能承受中断的工作负载；排空时间短于通知时间。
- [ ] **降本走评审**：判定：降配、合并可用区、关掉热备按可靠性变更评审。

清单跑完，度量表上写清了云会怎样坏、自己靠什么扛住、为此花了多少钱。云原生这一层到这里结束：执行者从人换成了控制器和平台，目标、现状、差距、闭环这四项没有变。下一篇进入 AI 时代，先看 AI 基础设施本身的可靠性。

## 延伸阅读

- 📎 [SRE-03｜地基｜可用性的乘法、冗余的加法：故障域、相关故障与爆炸半径](./03-failure-domains.md)：可用区和区域是故障域，相关故障
- 📎 [SRE-08｜地基｜复盘与组织学习：无责复盘、行动项闭环、怎么读公开事故](./08-postmortem.md)：怎样读云的公开报告
- 📎 [SRE-09｜地基｜变更是头号故障源：发布、灰度、回滚与冻结](./09-change-management.md)：Google Cloud 2025、CrowdStrike 2024 的变更机制
- 📎 [SRE-11｜韧性｜容灾的目标：RTO/RPO、容灾等级与成本](./11-dr-objectives.md)：容灾档位和四种策略
- 📎 [SRE-12｜韧性｜多活与单元化：从主备到 cell 架构](./12-multi-active-cells.md)：多可用区、多活和 cell
- 📎 [SRE-13｜韧性｜流量调度与故障切换：DNS、Anycast、全局负载均衡与切流](./13-traffic-failover.md)：切流和静态稳定
- 📎 [SRE-14｜韧性｜数据面高可用：数据库、缓存、KV 的副本、一致性与故障域](./14-data-plane-ha.md)：跨区域复制和 DynamoDB 2025 的数据面
- 📎 [SRE-18｜云原生｜Kubernetes 时代的 SRE：控制循环、声明式与工作负载生命周期](./18-kubernetes-sre.md)：优雅终止和宽限期
- 📎 [SRE-21｜云原生｜云原生可观测：OpenTelemetry、eBPF 与可观测的成本](./21-cloud-native-observability.md)：观测系统和被观测系统的故障域

## 已知局限与修订记录

1. **事故时长按报告复算**：各家口径不同，只用于比较量级。
2. **事故不是抽样**：不能用来推算云的故障频率。
3. **SLA、价格和通知时间会变**：核对于 2026 年 11 月。
4. **没有覆盖的部分**：私有云和混合云、云厂商之间的迁移、合同谈判和保险。

修订记录：2026-11-29 初版。

## 参考文献

按正文首次引用顺序编号，资料核对于 2026 年 11 月。

[1] AWS. Shared Responsibility Model for Resiliency. Disaster Recovery of Workloads on AWS whitepaper [https://docs.aws.amazon.com/whitepapers/latest/disaster-recovery-workloads-on-aws/shared-responsibility-model-for-resiliency.html](https://docs.aws.amazon.com/whitepapers/latest/disaster-recovery-workloads-on-aws/shared-responsibility-model-for-resiliency.html)

[2] Google Cloud. Google Cloud Networking Incident #19009. status.cloud.google.com (2019) [https://status.cloud.google.com/incident/cloud-networking/19009](https://status.cloud.google.com/incident/cloud-networking/19009)

[3] Amazon Web Services. Summary of the Amazon DynamoDB Service Disruption in the Northern Virginia (US-EAST-1) Region. aws.amazon.com (2025) [https://aws.amazon.com/message/101925/](https://aws.amazon.com/message/101925/)

[4] AWS. Amazon Compute Service Level Agreement. aws.amazon.com [https://aws.amazon.com/compute/sla/](https://aws.amazon.com/compute/sla/)

[5] John Formento, AWS Prescriptive Guidance. AWS multi-Region fundamentals (2022, updated 2025) [https://docs.aws.amazon.com/pdfs/prescriptive-guidance/latest/aws-multi-region-fundamentals/aws-multi-region-fundamentals.pdf](https://docs.aws.amazon.com/pdfs/prescriptive-guidance/latest/aws-multi-region-fundamentals/aws-multi-region-fundamentals.pdf)

[6] Google Cloud. Hybrid and multicloud: drivers, considerations, strategy, and approaches. Cloud Architecture Center [https://docs.cloud.google.com/architecture/hybrid-multicloud-patterns/drivers](https://docs.cloud.google.com/architecture/hybrid-multicloud-patterns/drivers)

[7] FinOps Foundation. FinOps Framework (2026) [https://www.finops.org/framework/](https://www.finops.org/framework/)

[8] Mike Furr, AWS Builders' Library. Static stability using Availability Zones. builder.aws.com (2019) [https://builder.aws.com/content/3K9SiqiJ369TGkkGzqPM95BuYWI/static-stability-using-availability-zones](https://builder.aws.com/content/3K9SiqiJ369TGkkGzqPM95BuYWI/static-stability-using-availability-zones)

[9] Amazon Web Services. Summary of the Amazon S3 Service Disruption in the Northern Virginia (US-EAST-1) Region. aws.amazon.com (2017) [https://aws.amazon.com/message/41926/](https://aws.amazon.com/message/41926/)

[10] Amazon Web Services. Summary of the Amazon Kinesis Event in the Northern Virginia (US-EAST-1) Region. aws.amazon.com (2020) [https://aws.amazon.com/message/11201/](https://aws.amazon.com/message/11201/)

[11] Amazon Web Services. Summary of the AWS Service Event in the Northern Virginia (US-EAST-1) Region. aws.amazon.com (2021) [https://aws.amazon.com/message/12721/](https://aws.amazon.com/message/12721/)

[12] Microsoft Azure. Azure Incident History - Tracking ID: VSG1-B90. azure.status.microsoft (2023) [https://azure.status.microsoft/status/history/?trackingId=VSG1-B90](https://azure.status.microsoft/status/history/?trackingId=VSG1-B90)

[13] Google Cloud. Incident Report: Multiple GCP products experiencing Service issues. status.cloud.google.com (2025) [https://status.cloud.google.com/incidents/ow5i3PPK96RduMcb1SsW](https://status.cloud.google.com/incidents/ow5i3PPK96RduMcb1SsW)

[14] Cloudflare. Cloudflare outage on November 18, 2025. blog.cloudflare.com (2025) [https://blog.cloudflare.com/18-november-2025-outage/](https://blog.cloudflare.com/18-november-2025-outage/)

[15] Google Cloud. Hybrid and multicloud architecture patterns. Cloud Architecture Center (archived 2026-11-16) [https://web.archive.org/web/20261116145443/https://docs.cloud.google.com/architecture/hybrid-multicloud-patterns-and-practices](https://web.archive.org/web/20261116145443/https://docs.cloud.google.com/architecture/hybrid-multicloud-patterns-and-practices)

[16] CrowdStrike. Executive Summary: Root Cause Analysis — Channel File 291. (2024) [https://www.crowdstrike.com/wp-content/uploads/2024/08/Executive-Summary_Root-Cause-Analysis_Channel-File-291.pdf](https://www.crowdstrike.com/wp-content/uploads/2024/08/Executive-Summary_Root-Cause-Analysis_Channel-File-291.pdf)

[17] Microsoft. Helping our customers through the CrowdStrike outage. blogs.microsoft.com (2024) [https://blogs.microsoft.com/blog/2024/07/20/helping-our-customers-through-the-crowdstrike-outage/](https://blogs.microsoft.com/blog/2024/07/20/helping-our-customers-through-the-crowdstrike-outage/)

[18] EIOPA. Digital Operational Resilience Act (DORA). eiopa.europa.eu [https://www.eiopa.europa.eu/digital-operational-resilience-act-dora_en](https://www.eiopa.europa.eu/digital-operational-resilience-act-dora_en)

[19] Bank of England. UK financial regulators to begin overseeing Critical Third Parties announced by HM Treasury. bankofengland.co.uk (2026) [https://www.bankofengland.co.uk/news/2026/july/uk-financial-regulators-to-begin-overseeing-critical-third-parties-announced-by-hmt](https://www.bankofengland.co.uk/news/2026/july/uk-financial-regulators-to-begin-overseeing-critical-third-parties-announced-by-hmt)

[20] AWS. Spot Instance interruption notices. docs.aws.amazon.com/AWSEC2 (2024) [https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/spot-instance-termination-notices.html](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/spot-instance-termination-notices.html)

[21] Microsoft. About Azure Spot Virtual Machines. learn.microsoft.com (2026) [https://learn.microsoft.com/en-us/azure/virtual-machines/spot-vms](https://learn.microsoft.com/en-us/azure/virtual-machines/spot-vms)

[22] Google Cloud. Spot VMs. docs.cloud.google.com/compute/docs/instances/spot (2026) [https://docs.cloud.google.com/compute/docs/instances/spot](https://docs.cloud.google.com/compute/docs/instances/spot)

[23] AWS. EC2 On-Demand Pricing. aws.amazon.com (2026) [https://aws.amazon.com/ec2/pricing/on-demand/](https://aws.amazon.com/ec2/pricing/on-demand/)

[24] FinOps Foundation. The State of FinOps Report 2025. data.finops.org (2025) [https://data.finops.org/2025-report/](https://data.finops.org/2025-report/)

[25] FinOps Foundation. FOCUS - FinOps Open Cost & Usage Specification. focus.finops.org (2026) [https://focus.finops.org/](https://focus.finops.org/)

---

上一篇：[SRE-21｜云原生｜云原生可观测：OpenTelemetry、eBPF 与可观测的成本](./21-cloud-native-observability.md) · [目录](./README.md) · 下一篇：[SRE-23｜AI 时代｜AI 基础设施的可靠性：GPU 集群、训练作业、推理服务](./23-ai-infra-reliability.md)
