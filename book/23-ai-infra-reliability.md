# SRE-23｜AI 时代｜AI 基础设施的可靠性：GPU 集群、训练作业、推理服务

> AI 基础设施的可靠性仍按目标、现状、差距、完整链路治理，但度量单位从请求切换为 GPU 小时：训练看有效训练时间（ETTR），推理看守住延迟目标的请求率（goodput），回答质量单独设栏。
>
> 同步训练把整批数千张卡绑成一个故障域，完整链路必须交给机群自动化；推理平台既会因控制面推送全站停摆，也会出现不报错却悄悄答错的静默退化，且 GPU 预留时长须按有效训练时间倒推。文中公开数据核对于 2026 年 11 月。

## 核心结论

- **度量的单位换成了 GPU 小时**。Meta 在研究集群上把有效训练时间比（ETTR）当作衡量作业产出的主要指标[[1]](https://arxiv.org/pdf/2410.21680)；Llama 3 预训练期间，有效训练时间超过 90%[[2]](https://arxiv.org/pdf/2407.21783)。推理这一侧，DistServe 把 goodput 定义为守住 SLO 达成率时每张 GPU 能服务的最大请求率[[3]](https://arxiv.org/pdf/2401.09670)。
- **同步训练让整个作业成为一个故障域**。训练是同步的，一张 GPU 出故障就可能要重启整个作业[[2]](https://arxiv.org/pdf/2407.21783)。按 Meta 研究集群的节点故障率外推，16384 卡作业平均 1.8 小时坏一次[[1]](https://arxiv.org/pdf/2410.21680)。
- **故障率逐月在变**。同一个集群，故障率低的时候约每千节点日 2.5 次，峰值约 17.5 次[[1]](https://arxiv.org/pdf/2410.21680)，相差 7 倍。按同一套恢复参数算，4096 卡作业损失的时间从 4.0% 变成 28.0%（本文推算）。
- **按 GPU 时间给故障排序**。Acme 集群里，因基础设施问题失败的作业只占失败作业数的 11%，却占了失败作业 GPU 时间的 82% 以上[[4]](https://arxiv.org/pdf/2403.07648)。
- **完整链路交给自动化**。Llama 3 的 54 天里中断了 466 次，只有 3 次需要重度人工干预，其余都由自动化处理[[2]](https://arxiv.org/pdf/2407.21783)。
- **推理的目标是守住延迟的请求率**。同一个 13B 模型在一张 A100 上，按 90% 达标算的 goodput 约 1.6 请求/秒[[3]](https://arxiv.org/pdf/2401.09670)。过载时，Mooncake 把拒绝提前到 prefill 之前，同一次过载实验里被拒的请求从 4,183 条降到 3,589 条[[5]](https://arxiv.org/pdf/2407.00079)。
- **全站停摆可以来自一次遥测推送**。2024 年 12 月 11 日，OpenAI 推送新的遥测服务，压垮了大集群的 Kubernetes 控制面，全部服务从 15:16 到 19:38（太平洋时间）严重降级或不可用[[6]](https://status.openai.com/incidents/ctrsv3lwd797)。
- **最难发现的故障不报错**。2025 年 8 月 31 日最严重的一小时里，Anthropic 的一个路由缺陷影响了 16% 的 Sonnet 4 请求，常规评测没有发现[[7]](https://www.anthropic.com/engineering/a-postmortem-of-three-recent-issues)。
- **GPU 要提前订**。AWS 的 Capacity Blocks 可以预留 1 到 182 天[[8]](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/capacity-blocks-purchase.html)；预留多长，要按有效训练时间倒推。

SRE-22 讲的是服务跑在云上以后多出来的那部分。AI 基础设施跑在同样的云和机房里，SRE-18 到 SRE-22 讲过的控制器、可观测管道、多区域和成本都还适用。多出来的有三样：最贵的资源是 GPU 小时，同步训练让一个作业里的几千张卡共进退，模型没报错也可能答错。这一篇按训练集群、推理服务、公开事故、容量四块，讲这三样怎样度量。

## 第 1 章 · 度量的单位换成了 GPU 小时

### 1.1 请求可用率记不下训练作业

SRE-02 的错误预算按请求算：成功的请求占全部请求的比例，减去目标就是还能花的预算。训练作业没有请求。一个几千卡的预训练作业跑几十天，中途卡住一夜，监控上所有服务都是绿的，实际却丢了几千卡乘以几个小时的算力（推论）。

Meta 的研究集群用的是另一种口径。论文在少数场合用 goodput 描述损失，但把有效训练时间比（ETTR）当作衡量作业产出的主要指标[[1]](https://arxiv.org/pdf/2410.21680)。Llama 3 的论文给了这个量的白话定义：有效训练时间是花在有用训练上的时间占总耗时的比例，Llama 3 预训练期间它超过 90%[[2]](https://arxiv.org/pdf/2407.21783)。

ETTR 的推导、它和 checkpoint 间隔的关系，GPU 系列第 20 篇（GPU-20｜集群｜可靠性与可观测：故障、静默错误与 checkpoint）已经讲清楚。本篇只用它的结论：训练这一栏的「目标」写 ETTR，「现状」按作业记每次中断丢掉的时间，「差距」用 GPU 小时表示。

### 1.2 推理的目标是达标的请求率

推理服务有请求，但「成功返回」不够。DistServe 把 goodput 定义为：在守住 SLO 达成率目标的前提下，每张 GPU 能服务的最大请求率，它直接对应每个请求的成本[[3]](https://arxiv.org/pdf/2401.09670)。论文举的例子里，一个 13B 模型在一张 80GB A100 上，按 90% 达标算，goodput 约 1.6 请求/秒，由 TTFT 和 TPOT 两个约束里更严的那个决定[[3]](https://arxiv.org/pdf/2401.09670)。

这个口径把可用性和容量放进了同一个数。请求返回得再多，超过延迟目标的部分不计入；同一张卡能多扛多少流量，也按达标的请求算。第 6 章讲它怎样用于容量规划。TTFT、TPOT 的口径和直方图怎样配，vLLM 系列第 18 篇（VLLM-18｜生产｜可观测与 profiling：指标口径、torch profiler 与 nsys）讲过，这里不重复。

### 1.3 GPU 是满载的，空转就是损失

GPU 小时之所以适合当单位，是因为它贵，而且很少闲着。Acme 是上海人工智能实验室专门做大模型开发的数据中心，论文分析了它两个集群半年的作业[[4]](https://arxiv.org/pdf/2403.07648)。其中 Kalos 集群的 GPU 利用率中位数是 99%，显存利用率中位数是 75%，而 2020 年的通用深度学习集群 PAI 只有 4% 和 10%[[4]](https://arxiv.org/pdf/2403.07648)；同一个数据中心里，CPU 内存的利用率一直低于 50%[[4]](https://arxiv.org/pdf/2403.07648)。

两组数放在一起看（推论）：CPU 和内存可以按传统方式度量，留余量；GPU 要按小时度量，每一小时的中断、排队、重算都是实打实的损失。

### 1.4 回答质量要单独一栏

第三栏是质量。Chen、Zaharia 和 Zou 用同一组题目比较 GPT-4 的两个版本：判断一个数是质数还是合数，2023 年 3 月的版本准确率 84%，6 月的版本只有 51%[[9]](https://arxiv.org/pdf/2307.09009)。服务一直在线，延迟也正常，回答却变了。

这类变化不会出现在请求可用率和 goodput 里，只能单独测、单独记。第 9 章讲平台这一侧怎样记这一栏。

![分三栏：训练记有效训练时间，推理记达标请求率，质量单独一栏](assets/23-ai-infra-reliability/fig-01.svg)

三栏的单位都和 GPU 小时连着：训练丢的是卡时，推理按每张卡的达标请求率算，质量出问题时，花掉的卡时换来的是错的答案（推论）。

## 第 2 章 · 同步训练把整个作业变成一个故障域

### 2.1 一张卡坏，整个作业停

SRE-03 讲过，故障域是一起坏掉的那一组资源。普通的在线服务里，一个副本坏了，负载均衡把它摘掉，其余副本继续服务。同步训练不一样：训练是同步的，容错差，一张 GPU 出故障就可能要重启整个作业[[2]](https://arxiv.org/pdf/2407.21783)。一个用了 16384 张卡的作业，故障域就是这 16384 张卡加上它们之间的网络（推论）。

Llama 3 的数据说明这件事有多频繁。在一段 54 天的预训练快照里，作业一共中断 466 次[[2]](https://arxiv.org/pdf/2407.21783)，其中 47 次是计划内的：自动化维护（例如固件升级），或者运维发起的配置、数据集更新[[2]](https://arxiv.org/pdf/2407.21783)。平均下来，约 2.78 小时中断一次；只算意外中断的 419 次，约 3.09 小时一次（本文复算）。

### 2.2 作业越大，坏得越勤

Meta 的另一篇论文分析了两个研究集群 11 个月的数据，覆盖 400 万个作业、超过 1.5 亿 A100 GPU 小时[[1]](https://arxiv.org/pdf/2410.21680)。论文用一个简单的模型描述作业多久坏一次：作业的平均故障间隔 MTTF 等于作业用的节点数乘以每节点每天的故障率 $`r_f`$，再取倒数[[1]](https://arxiv.org/pdf/2410.21680)。两个集群的 $`r_f`$ 分别是每千节点日 6.50 次和 2.34 次[[1]](https://arxiv.org/pdf/2410.21680)，RSC-1 换 GPU 的频率也约是 RSC-2 的 3 倍[[1]](https://arxiv.org/pdf/2410.21680)。

按 RSC-1 的故障率外推，16384 卡作业的 MTTF 约 1.8 小时，131072 卡约 0.23 小时[[1]](https://arxiv.org/pdf/2410.21680)。按每节点 8 卡换算，这个外推可以复算出来：16384 卡是 2048 个节点，MTTF 为 $`1/(2048 \times 0.0065)`$ 天，约 1.80 小时（本文复算）。

| 作业规模 | 节点数 | RSC-1（6.50/千节点日） | RSC-2（2.34/千节点日） |
|---|---|---|---|
| 4096 卡 | 512 | 7.21 小时 | 20.03 小时 |
| 16384 卡 | 2048 | 1.80 小时 | 5.01 小时 |
| 131072 卡 | 16384 | 0.23 小时 | 0.63 小时 |

表里的数按论文的公式复算，假设每节点 8 卡。同样规模的作业，放在两个集群上，MTTF 差了 2.78 倍（本文复算）。规模和集群都会改写这个数，所以训练这一栏的「目标」不能只写一个 ETTR，要写清楚是多大的作业、在哪个集群上（推论）。

![作业越大坏得越勤：MTTF 和节点数成反比，两个集群差 2.78 倍](assets/23-ai-infra-reliability/fig-02.svg)

### 2.3 同步作业的可用率是连乘

SRE-03 讲过串联系统的可用率是各部分的乘积。同步作业是一个极端的串联：作业要求它占用的每一台主机同时在线。Google 的 TPU v4 论文把这件事讲得很直接。每台 CPU 主机带 4 颗 TPU 芯片，一台 4096 芯片的超算约有 1000 台主机；没有光交换（OCS）时，主机可用率要到 99.9% 才能让大的切片有像样的 goodput，有了 OCS，99.0% 和 99.5% 对大多数切片规模也能接受[[10]](https://arxiv.org/pdf/2304.01433)。

为什么要 99.9%？假设主机故障相互独立，一个切片能跑起来的概率是主机可用率的主机数次方（本文推算）：

| 切片芯片数 | 主机数 | 主机可用率 99.0% | 99.5% | 99.9% |
|---|---|---|---|---|
| 64 | 16 | 85.15% | 92.29% | 98.41% |
| 256 | 64 | 52.56% | 72.56% | 93.80% |
| 1024 | 256 | 7.63% | 27.71% | 77.40% |
| 4096 | 1024 | 约 0 | 0.59% | 35.90% |

4096 芯片的切片在 99.9% 下，所有主机同时在线的概率也只有 35.90%（本文推算）。连线固定的拓扑里，切片是一块物理上相连的区域，坏一台主机，整块就用不了；OCS 能动态重配互连拓扑[[10]](https://arxiv.org/pdf/2304.01433)，把坏的单元绕过去，用别处的备用主机补上，论文说它让 4096 颗芯片（论文称 node）的超算在约 1000 台主机各有 0.1% 到 1.0% 时间不可用的情况下仍然可用[[10]](https://arxiv.org/pdf/2304.01433)。

![同步作业的可用率是连乘：主机越多，全部在线的概率越低](assets/23-ai-infra-reliability/fig-03.svg)

### 2.4 备件要单独算一行

绕过故障要有地方可绕。TPU v4 论文举的例子是：在 4K 颗芯片（论文简称 4k nodes）上用 3K 颗，留 25% 当备件，goodput 是 75%；只用 2K 颗，留 50%，goodput 是 50%，所以 4K 芯片上实际排不下两个 2K 芯片的切片[[10]](https://arxiv.org/pdf/2304.01433)。

这是 SRE-03 讲的冗余的加法：要扛住单点故障，就要多买一份。区别在于，在线服务的冗余是同时在干活的副本，训练集群的备件在作业运行时多半闲着，等着替换坏掉的主机（推论）。备件占多少，和前面算出的 MTTF、换一台主机要多久一起定，写进容量那一栏。

同步训练的故障域是整个作业，作业的 MTTF 和规模成反比，可用率是所有主机的连乘；备件和绕过故障的能力决定了大作业能不能跑起来。

## 第 3 章 · 故障率逐月在变，现状要按月重算

### 3.1 同一个集群，故障率相差 7 倍

上一章的 $`r_f`$ 是一个平均数。Meta 的论文把 RSC-1 一年里的故障率按 30 天滚动平均画出来：有的时段约每千节点日 2.5 次，峰值约 17.5 次，相差一个数量级[[1]](https://arxiv.org/pdf/2410.21680)。按两端的数，峰值是低谷的 7 倍（本文复算）。

把这个变化代入一个 4096 卡的作业（512 个节点），看损失的时间怎样变。恢复参数取论文的假设：作业每小时写一次 checkpoint，一次故障平均丢掉半小时的工作[[1]](https://arxiv.org/pdf/2410.21680)；重启后加载 checkpoint 等初始化的时间，论文给的是 5 到 20 分钟[[1]](https://arxiv.org/pdf/2410.21680)，这里取 15 分钟。论文的近似式里，每次故障的损失就是初始化时间加上半个 checkpoint 间隔[[1]](https://arxiv.org/pdf/2410.21680)，这里按 0.75 小时算，不计写 checkpoint 本身占用的时间（本文推算）：

| 故障率（每千节点日） | MTTF | 每天故障次数 | 损失的时间 | ETTR 约 | 每天损失的 GPU 小时 |
|---|---|---|---|---|---|
| 2.5 | 18.75 小时 | 1.28 | 4.0% | 0.960 | 3,932 |
| 6.5 | 7.21 小时 | 3.33 | 10.4% | 0.896 | 10,224 |
| 17.5 | 2.68 小时 | 8.96 | 28.0% | 0.720 | 27,525 |

这是一个粗略的近似，没有计入写 checkpoint 的开销和排队时间，也没有考虑故障落在重启过程中的情况，精确的模型见 GPU-20。但量级已经说明问题：同一个作业、同一套恢复流程，ETTR 可以在 0.96 和 0.72 之间来回走（本文推算）。上个月达标，这个月不达标，作业和代码都没变，变的是集群。

![故障率涨 7 倍，同一个作业损失的时间从 4.0% 涨到 28.0%](assets/23-ai-infra-reliability/fig-04.svg)

### 3.2 故障率为什么会变

论文和 Llama 3 的报告给了几类原因。

- **软件缺陷让一类故障集中爆发**。2023 年末，一个驱动缺陷引发的 XID 错误是 RSC-1 作业失败的主要来源，这个问题后来修复了[[1]](https://arxiv.org/pdf/2410.21680)。
- **少数坏节点拉高整个集群**。2024 年初夏，少数几台有问题的节点上 InfiniBand 链路故障激增，一度推高了两个集群的故障率[[1]](https://arxiv.org/pdf/2410.21680)。
- **负载本身改变硬件的压力**。在 Acme 的 Kalos 集群上训练 7B 模型容易让 GPU 过热，进而引发 NVLink 或 ECC 错误[[4]](https://arxiv.org/pdf/2403.07648)。RSC-1 换 GPU 的频率高，论文推测和它的负载更重有关[[1]](https://arxiv.org/pdf/2410.21680)。
- **环境和电力**。Llama 3 405B 的训练吞吐随一天中的时间波动 1% 到 2%，原因是午间气温升高，影响了 GPU 的动态调压调频[[2]](https://arxiv.org/pdf/2407.21783)；几万张 GPU 同时升降功耗（例如都在等 checkpoint 或集合通信完成，或者整个作业启停）时，数据中心的功耗会瞬间波动几十兆瓦，逼近电网的极限[[2]](https://arxiv.org/pdf/2407.21783)。

这几类原因有一个共同点：它们是 SRE-03 讲的相关故障。一个驱动版本装在整个集群上，一批节点用同一批网卡和线缆，一个作业让所有卡同时升温、同时升降功耗。故障不再是独立地、均匀地落在节点上，前一章的连乘公式在这些时段会低估风险（推论）。

### 3.3 按月、按原因重算

对度量的影响有三条（建议）：

1. **按月重算 $`r_f`$ 和 ETTR**，和作业规模一起记。只看全年平均数，会把 17.5 的峰值藏在 6.5 的平均里。
2. **故障率按原因拆开**。驱动缺陷、坏节点、过热是三种不同的差距，完整链路的人也不同：驱动要回滚或升级，坏节点要隔离，过热要找机房。
3. **把集群之间的差异当作信号**。两个集群的 $`r_f`$ 差 2.78 倍时，先问负载和硬件批次有什么不同，再决定大作业放在哪里（推论）。

SRE-17 讲过，口径和粒度决定了度量结果能不能用。训练集群的度量要按月、按集群、按原因三个维度记，否则差距看不出是谁的（推论）。

故障率随驱动、坏节点、负载和环境变化，同一个作业的 ETTR 可以在一年里从 0.96 掉到 0.72；训练这一栏要按月、按集群、按原因重算。

## 第 4 章 · 按 GPU 时间而不是次数给故障排序

### 4.1 按次数看，GPU 硬件占大头

Llama 3 的论文把 54 天里的 419 次意外中断按根因分了类[[2]](https://arxiv.org/pdf/2407.21783)。次数最多的几类是：

| 根因 | 次数 | 按 419 次复算的占比 |
|---|---|---|
| GPU 故障 | 148 | 35.3% |
| GPU HBM3 显存 | 72 | 17.2% |
| 软件缺陷 | 54 | 12.9% |
| 网络交换机和线缆 | 35 | 8.4% |
| 非计划的主机维护 | 32 | 7.6% |
| GPU SRAM | 19 | 4.5% |
| GPU 系统处理器 | 17 | 4.1% |
| NCCL watchdog 超时 | 7 | 1.7% |
| 静默数据错误 | 6 | 1.4% |

次数来自论文 Table 5[[2]](https://arxiv.org/pdf/2407.21783)，全表合计 419 次（本文复算）。论文表里 GPU 故障一行写的是 30.1%[[2]](https://arxiv.org/pdf/2407.21783)，按 148/419 复算是 35.3%；其余各行的百分比和复算一致。论文正文说 GPU 类问题占全部意外中断的 58.7%[[2]](https://arxiv.org/pdf/2407.21783)，这个数和表里六个 GPU 子类的百分比加起来一致，但如果按次数算，六类合计 268 次，占 64.0%（本文复算）。差别不改变结论：约 78% 的意外中断归因于确认或疑似的硬件问题[[2]](https://arxiv.org/pdf/2407.21783)，GPU 是其中最大的一类。

![Llama 3 的 419 次意外中断：GPU 和显存最多，静默数据错误 6 次](assets/23-ai-infra-reliability/fig-05.svg)

读这张表要注意两点（推论）。第一，次数少不等于不重要：静默数据错误只有 6 次，但它不报错，发现得越晚，要重算的就越多，检测机制见 GPU-20 第 7 章。第二，表里没有每次中断的代价。一次 GPU 故障让作业停几分钟还是几小时，要看检测和恢复有多快，这张表回答不了。

### 4.2 按 GPU 时间看，基础设施故障占八成

Acme 的论文给了另一种口径。它把失败作业按原因分成三类：基础设施（底层计算平台或远端存储的问题）、框架（张量形状、数据类型这类运行时错误）、脚本（编程错误或使用疏忽）[[4]](https://arxiv.org/pdf/2403.07648)。每类同时统计次数和「GPU 时间」，后者是失败前运行的时长乘以作业用的卡数[[4]](https://arxiv.org/pdf/2403.07648)。

结果是：因基础设施问题失败的作业只占失败作业数的 11%，却占了失败作业 GPU 时间的 82% 以上[[4]](https://arxiv.org/pdf/2403.07648)。按这两个比例粗算，一次基础设施失败平均耗掉的 GPU 时间，约是其他失败的 36.9 倍（本文推算）。

原因写在分类的说明里：基础设施类失败主要出现在作业执行的中途，尤其是长时间的预训练任务，恢复过程费力费时；框架类错误多在作业初期出现，改配置就能解决；脚本类错误次数最多，多靠改代码解决[[4]](https://arxiv.org/pdf/2403.07648)。

### 4.3 每次失败耗掉多少卡时

Table 3 把每类失败的平均 GPU 时间也列了出来[[4]](https://arxiv.org/pdf/2403.07648)。换算成 GPU 小时（本文复算）：

| 失败原因 | 次数 | 平均每次耗掉的 GPU 时间 | 占失败 GPU 时间 |
|---|---|---|---|
| ECC 错误 | 12 | 约 15,973 GPU 小时 | 11.00% |
| CUDA 错误 | 21 | 约 13,085 GPU 小时 | 15.77% |
| NVLink 错误 | 54 | 约 9,761 GPU 小时 | 30.25% |
| 网络错误 | 12 | 约 6,580 GPU 小时 | 4.53% |
| 找不到文件 | 568 | 约 87 GPU 小时 | 2.83% |
| 类型错误 | 620 | 约 2 GPU 小时 | 0.06% |

一次 NVLink 错误平均耗掉约 9,761 GPU 小时，一次「找不到文件」约 87 GPU 小时，相差约 112 倍（本文复算）。按次数排，类型错误和找不到文件排在最前面；按 GPU 时间排，它们几乎可以忽略。

恢复的时间也不同。网络错误平均要 592.1 分钟才重启，约 9.9 小时[[4]](https://arxiv.org/pdf/2403.07648)（本文换算），NVLink 错误平均 95.6 分钟、中位数 0.2 分钟[[4]](https://arxiv.org/pdf/2403.07648)：多数 NVLink 失败很快重启了，少数拖了很久。中位数和平均数差这么多，说明恢复时间是长尾分布，SRE-05 讲过，看长尾要看分位数，不能只看平均（推论）。

![一次 NVLink 错误耗掉的卡时，是一次找不到文件的约 112 倍](assets/23-ai-infra-reliability/fig-06.svg)

### 4.4 排序口径决定先修什么

SRE-17 讲过，口径决定了看到的差距是哪一个。训练集群的故障清单如果按次数排，排第一的是用户脚本里的低级错误，修它们能让失败次数大降，GPU 时间几乎不动；按 GPU 时间排，排第一的是 GPU、显存、NVLink 这些基础设施故障，修它们要动硬件、驱动和调度（推论）。

建议的排序口径是：每类故障按「次数 × 每次丢掉的 GPU 小时」排序，每次丢掉的 GPU 小时等于卡数乘以（丢掉的工作 + 检测和恢复的时间）（建议）。丢掉的工作取决于 checkpoint 间隔，检测和恢复的时间取决于机群自动化。用户脚本错误单独一栏，交给平台的提交前检查去挡，不和基础设施故障混在一起排（建议）。

按次数排，排在前面的是便宜的脚本错误；按 GPU 时间排，基础设施故障占失败卡时的八成以上，一次就是几千到上万 GPU 小时。

## 第 5 章 · 训练集群按机群运营，人只处理例外

### 5.1 466 次中断，3 次要人

故障这么勤，靠人一次次处理是跟不上的。Llama 3 的 54 天里，作业中断 466 次，只有 3 次需要重度人工干预，其余都由自动化处理[[2]](https://arxiv.org/pdf/2407.21783)。按次数算，自动化处理了 99.36%（本文复算）。

自动化也包括计划内的中断。Llama 3 在训练期间照常做自动化的集群维护，例如固件和 Linux 内核升级，这每天至少造成一次训练中断[[2]](https://arxiv.org/pdf/2407.21783)。维护和训练争的是同一批卡，维护不能停，训练也不能停，只能让每次中断都便宜（推论）。

两年前的 OPT-175B 还不是这样。论文公开了训练日志：2 个月里，硬件故障造成至少 35 次手动重启，轮换了 100 多台主机；手动重启时暂停训练，跑一系列诊断找出有问题的节点，隔离后从最近的 checkpoint 恢复[[11]](https://arxiv.org/pdf/2205.01068)。按轮换的主机数和手动重启次数的差，论文估计另有 70 多次因硬件故障触发的自动重启[[11]](https://arxiv.org/pdf/2205.01068)。公开日志的目的之一，就是披露底层基础设施不稳定时需要多少人力[[11]](https://arxiv.org/pdf/2205.01068)。

### 5.2 机群的完整链路

Meta 研究集群的论文把设计原则写得很清楚。ML 作业是成组调度的，一个系统组件故障就能让几千张 GPU 闲着；集群的做法是检查作业跑在健康的硬件上，出了故障就换节点重启作业，应用自己负责正确实现 checkpoint 和恢复，论文称之为协作式恢复[[1]](https://arxiv.org/pdf/2410.21680)。集群要在线适应故障，最好对基础设施相关的失败自动重新排队[[1]](https://arxiv.org/pdf/2410.21680)。

完整链路里有四个环节。

- **检测**。除了作业开始前和结束后由 Slurm 跑的检查，每个节点还有每 5 分钟跑一次的周期健康检查，返回成功、失败或警告，检查范围从 GPU 错误（例如 XID）到文件系统挂载和服务状态[[1]](https://arxiv.org/pdf/2410.21680)。XID 是 NVIDIA 驱动报告 GPU 错误的编码[[12]](https://docs.nvidia.com/deploy/xid-errors/)，DCGM 是 NVIDIA 给数据中心 GPU 做健康监控和诊断的工具[[13]](https://docs.nvidia.com/datacenter/dcgm/latest/)，两者怎样用见 GPU 系列的 GPU-16｜单机｜单机验收与调优。
- **隔离**。检查分严重级别：GPU 不可访问、NVLink 错误、不可纠正的 ECC、行重映射失败、PCI 或 IB 链路错误、块设备错误、挂载点缺失属于高严重级，立即摘掉节点并重新调度其上的全部作业；低严重级等当前作业结束后再摘下修复；节点在所有检查通过之前不可调度[[1]](https://arxiv.org/pdf/2410.21680)。
- **不让坏节点害第二次**。论文的核心原则是：坏节点不该再导致第二次作业失败，失败过的节点是差的调度候选[[1]](https://arxiv.org/pdf/2410.21680)。健康检查对发现随机的节点故障尤其有效[[1]](https://arxiv.org/pdf/2410.21680)。
- **重排队**。作业从最近的 checkpoint 在别的节点上恢复，重排队是自动的[[1]](https://arxiv.org/pdf/2410.21680)。

![机群的完整链路：检测、隔离、重排队、修复、复检、回池，人只处理例外](assets/23-ai-infra-reliability/fig-07.svg)

这正是 SRE-18 讲的控制循环：期望状态是「作业跑在健康的节点上」，控制器不断比较实际状态，发现偏差就动手。动作的代价不同：Kubernetes 重启一个 Pod 只需几秒，训练作业重启一次要丢掉半个 checkpoint 间隔加上初始化的时间，乘以几千张卡（推论）。

### 5.3 检查要重叠，也要少误报

健康检查是告警的一种，SRE-06 讲的两个要求在这里都适用：

- **覆盖**。检查的信号会互相重叠：PCIe 故障说明 GPU 不可访问，即使 GPU 自己没有报对应的 XID；在记录到的 PCIe 错误里，没有伴随对应 XID 79 事件的比例在 RSC-1 是 57%，在 RSC-2 是 37%；最极端的备用保障是 NODE_FAIL，节点对自己身上的检查都没有响应时，由 Slurm 心跳发现[[1]](https://arxiv.org/pdf/2410.21680)。一个检查漏了，另一个重叠的检查有机会接住[[1]](https://arxiv.org/pdf/2410.21680)。
- **误报**。检查调成低误报：校准到成功完成的作业里，不到 1% 遇到过健康检查失败[[1]](https://arxiv.org/pdf/2410.21680)。误报在这里的代价很具体：一次误报摘掉一个节点，上面的作业要重启，丢掉的是几千卡乘以几十分钟（推论）。
- **慢节点不报错**。有些硬件问题让节点还能工作，只是变慢。Llama 3 的报告说，一个慢节点就能拖慢几千张 GPU，表现为通信能跑但很慢[[2]](https://arxiv.org/pdf/2407.21783)。这类问题健康检查发现不了，要比较各个 rank 的耗时，做法见 GPU-20 第 6 章。
- **诊断要能在线打开**。Llama 3 训练时，更重的追踪和元数据采集通过在线配置变更按需开启，不需要发版或重启作业[[2]](https://arxiv.org/pdf/2407.21783)。可观测的成本在 SRE-21 讲过；训练集群里多了一条：打开诊断不能以重启作业为代价（推论）。

### 5.4 人做什么

完整链路交给机群以后，人的工作变成三件（推论）：

1. **处理完整链路兜不住的例外**。Llama 3 的 3 次重度人工干预就是这一类，每次都要写复盘（SRE-08）。
2. **看趋势**。第 3 章的故障率波动、第 4 章的 GPU 时间排序，都要人按月看，决定换驱动、换批次、找机房。
3. **维护检查本身**。新的故障模式出现时，加检查、调严重级别、校准误报。检查清单是一份要持续维护的 Runbook。

Llama 3 的 466 次中断里只有 3 次要人；机群用重叠的健康检查、按严重级别摘节点、坏节点不再调度、自动重排队，把训练这一栏的完整链路自动化了。

## 第 6 章 · 推理的 SLO 是守住延迟的请求率

### 6.1 同一张卡，三个 goodput

DistServe 的论文用一个例子说明推理服务的容量为什么不能只报吞吐。同一个 13B 模型（输入 512、输出 64、一张 80GB A100），prefill 和 decoding 两个阶段混在一起跑时，按 90% 达标算的 goodput 约 1.6 请求/秒；两个阶段分开、各占一张卡时，prefill 每卡 5.6 请求/秒，decoding 每卡 10 请求/秒[[3]](https://arxiv.org/pdf/2401.09670)。论文的结论是：现有系统为了守住延迟目标，只能多配算力[[3]](https://arxiv.org/pdf/2401.09670)。

![同一张 A100：混跑时 goodput 1.6 请求/秒，两阶段分开后 5.6 和 10](assets/23-ai-infra-reliability/fig-08.svg)

两阶段互相干扰的机制，其他论文也有描述。vLLM 的连续批处理允许不同请求的 prefill 和 decoding 在同一轮迭代里一起调度[[14]](https://arxiv.org/pdf/2608.15171)；每批的最大 token 数调大，prefill 的效率高了，对 decoding 的干扰也大了，调小则相反[[14]](https://arxiv.org/pdf/2608.15171)。一批请求的延迟不只取决于批大小，还取决于批里最长的输入和输出[[15]](https://arxiv.org/pdf/2407.05347)。

### 6.2 请求的成本差得很远

SRE-10 引过 Google SRE 书的教训：按「每秒请求数」给容量建模是靠不住的，因为不同请求消耗的资源差得很远[[16]](https://sre.google/sre-book/handling-overload/)。LLM 推理把这个问题放大了。一篇评测论文分析 Azure 2024 年的推理负载，代码和对话两类应用之间，提示长度的中位数相差 2 倍，输出长度的中位数相差 5 倍[[17]](https://arxiv.org/pdf/2507.09019)。

所以 goodput 要带着负载的形状一起报（建议）：哪类应用、输入和输出长度的分布、TTFT 和 TPOT 各自的目标。换一种负载，同一套集群的 goodput 可以截然不同。压测的负载要按生产的长度分布回放，而不是用固定长度的合成请求（建议）。

### 6.3 【示意】从 goodput 算卡数

goodput 可以直接用来算容量。下面是一个示意：假设某服务高峰 200 请求/秒，负载和 DistServe 的例子相同，每卡 goodput 1.6 请求/秒，需要 125 张卡；如果要在三个可用区里丢掉一个时仍守住目标，按 SRE-13 的静态稳定再乘 1.5，是 188 张（本文推算，示意）。

| 项 | 值 | 口径 |
|---|---|---|
| 高峰请求率 | 200 请求/秒 | 示意 |
| 每卡 goodput | 1.6 请求/秒 | DistServe 例子，90% 达标 |
| 需要的卡数 | 125 | 本文推算 |
| 丢一个可用区仍达标 | 188 | 本文推算，×1.5 |

这张表的每一行都会变：模型、负载、批处理参数、推理引擎换一个，每卡 goodput 就要重测（推论）。调度也会改变它。一篇 SLO 感知调度的论文报告，在两个公开数据集上，它的 SLO 达成率比 vLLM 和 LMDeploy 最多高 5 倍，平均延迟最多降低 31.6%[[18]](https://arxiv.org/pdf/2504.14966)；这是论文作者自己的对比，换到别的负载上要重测（推论）。

### 6.4 和使用方的分工

以上是平台一侧：自己运行推理服务的人怎样定目标、算卡数。调用外部模型服务的使用方关心的是另一组问题：网关、按 token 限流、超时和重试、多供应商容灾，LLM 系列的 LLM-07｜系统｜LLM 服务稳定性工程：SRE 上线手册 讲的就是这些。两边的 SLO 要对得上：平台承诺的 goodput 和延迟目标，就是使用方超时和重试设置的依据（推论）。

推理的目标是守住 TTFT 和 TPOT 的请求率，同一张卡的 goodput 随两阶段是否混跑、负载形状和调度而变，容量要按 goodput 和负载形状一起算。

## 第 7 章 · 过载时要早拒绝，早拒绝又会带来振荡

### 7.1 拒绝得越晚，浪费得越多

SRE-10 和 SRE-15 讲过过载的处理：过载是级联故障最常见的原因[[19]](https://sre.google/sre-book/addressing-cascading-failures/)，扛不住的请求要尽早卸掉，别让它们占着资源再失败。LLM 推理把「尽早」分成了两个时间点。一个请求先做 prefill，再做 decoding；如果 prefill 做完了，decoding 那边没有空位，请求被拒，prefill 花掉的算力就白费了。

Mooncake 的论文把原则写成一句话：过载时，一个请求如果不能在 SLO 内完成全部执行，就应该尽早拒绝[[5]](https://arxiv.org/pdf/2407.00079)。它的做法叫早拒绝：请求到达时，调度器按 prefill 池和 decoding 池两者中更高的负载决定是否接受，把对 decoding 负载的判断提前到 prefill 开始之前[[5]](https://arxiv.org/pdf/2407.00079)。

### 7.2 一次过载实验

论文用 8 个 prefill 实例和 8 个 decoding 实例搭了一个集群，拿 23,000 条真实请求轨迹以 2 倍速回放来模拟过载[[5]](https://arxiv.org/pdf/2407.00079)。三种策略下被拒绝的请求数如下（占比为本文复算）：

| 策略 | 被拒请求 | 占全部请求 | 相对基线 |
|---|---|---|---|
| 基线：两个阶段开始前各自按负载判断 | 4,183 | 18.2% | — |
| 早拒绝 | 3,771 | 16.4% | −9.8% |
| 基于预测的早拒绝 | 3,589 | 15.6% | −14.2% |

同样的负载、同样的机器，被拒的请求少了 594 条（本文复算），原因是少做了注定要被拒的 prefill，省下的算力用来服务了别的请求[[5]](https://arxiv.org/pdf/2407.00079)。

![拒绝提前到 prefill 之前，被拒请求从 4,183 降到 3,589](assets/23-ai-infra-reliability/fig-09.svg)

### 7.3 早拒绝带来的振荡

早拒绝上线以后出现了新问题。论文观察了一个 20 台机器的集群 20 分钟内的负载，prefill 和 decoding 机器的负载出现了明显的反相振荡[[5]](https://arxiv.org/pdf/2407.00079)：decoding 空闲时，调度器成批接收请求，直到 prefill 满载；这批请求进入 decoding 后，decoding 负载升高，调度器开始拒绝新请求，prefill 又空了下来；如此往复[[5]](https://arxiv.org/pdf/2407.00079)。

根因是时间滞后：调度器按「当前」的 decoding 负载做决定，而它接收的请求要等 prefill 做完才到达 decoding[[5]](https://arxiv.org/pdf/2407.00079)。这是 SRE-18 讲控制循环时提到的问题：控制器看到的状态落后于实际状态，动作就会过冲（推论）。论文的解法是按预测的未来 decoding 负载来决定是否接收请求，缓解了振荡[[5]](https://arxiv.org/pdf/2407.00079)，这也是上表第三行比第二行再少拒 182 条的原因（本文复算）。

论文报告，在真实负载的实验里，Mooncake 的请求几乎全部满足 TBT（token 间隔）目标，而对照的 vLLM 配置只有 57% 满足；在守住 SLO 的前提下，Mooncake 多处理了约 75% 的请求[[5]](https://arxiv.org/pdf/2407.00079)。这是论文自己的对比，换一套负载和配置要重测（推论）。

### 7.4 卸载策略写进 Runbook

落到平台的度量表上有三条（建议）：

1. **卸载的判断点放在最贵的工作之前**。对 LLM 推理，是 prefill 之前。按两个阶段中更紧张的那个判断。
2. **卸载本身是一个控制回路，要看它会不会振荡**。上线卸载或自动扩缩策略后，按分钟看各阶段负载的曲线，出现反相的锯齿就说明判断用的信号滞后了。
3. **被拒请求要单独计数**。被拒的请求不算在 goodput 里，也不该算成错误预算里的随机失败：它是容量不足的信号，要进容量那一栏（推论）。亚稳态故障里，过载会在触发因素消失后自我维持[[20]](https://sigops.org/s/conferences/hotos/2021/papers/hotos21-s11-bronson.pdf)，拒绝率要和触发它的负载一起看，负载回落后拒绝率没有回落，就要查是不是陷进了这种状态（推论）。

过载时卸载要在 prefill 之前做，同一次过载实验里被拒请求少了 14.2%；卸载判断用的信号有滞后，会让负载来回振荡，要按预测的负载判断，并把拒绝数记进容量栏。

## 第 8 章 · 【公开事故】全站停了 4 小时 22 分钟，起因是一次遥测推送

### 8.1 时间线

2024 年 12 月 11 日，OpenAI 的全部服务从太平洋时间 15:16 到 19:38 严重降级或不可用，起因是一次在全机群推送新遥测的内部变更，不是安全事件，也不是新产品发布[[6]](https://status.openai.com/incidents/ctrsv3lwd797)。OpenAI 在全球运行数百个 Kubernetes 集群，控制面负责集群管理，数据面运行模型推理等负载[[6]](https://status.openai.com/incidents/ctrsv3lwd797)。

复盘给出的时间线换算成 24 小时制，以 15:16 开始受影响为零点（本文复算）：

| 时间（PST） | 事件 | 相对零点 |
|---|---|---|
| 12 月 10 日 | 新遥测服务部署到一个 staging 集群，验证正常 | — |
| 14:23 | 变更合入，触发部署流水线 | −53 分钟 |
| 14:51–15:20 | 变更推到所有集群 | −25 到 +4 分钟 |
| 15:13 | 告警触发，通知到工程师 | −3 分钟 |
| 15:16 | 客户开始受影响；根因定位 | 0 |
| 15:27 | 开始把流量从受影响的集群迁走 | +11 分钟 |
| 15:40 | 影响达到最大 | +24 分钟 |
| 16:36 | 第一个集群恢复 | +80 分钟 |
| 17:36 / 17:45 | API / ChatGPT 大部分恢复 | +140 / +149 分钟 |
| 19:01 | ChatGPT 完全恢复 | +225 分钟 |
| 19:38 | 所有集群恢复 | +262 分钟 |

时间点来自复盘的时间线和影响段落[[6]](https://status.openai.com/incidents/ctrsv3lwd797)。从受影响到全部恢复是 262 分钟，即 4 小时 22 分钟（本文复算）。

![OpenAI 2024-12-11：告警比影响早 3 分钟，全部恢复用了 262 分钟](assets/23-ai-infra-reliability/fig-10.svg)

这张表里最反常的是两个数：告警比客户受影响还早 3 分钟，根因在受影响的同一分钟就定位了；第一个集群却在 80 分钟后才恢复，全部恢复用了 262 分钟（本文复算）。检测和定位都很快，慢在修复。

### 8.2 测试和推送：小集群看不出，缓存掩盖了

新遥测服务的配置让每个集群的每个节点都去执行一种 Kubernetes API 操作，开销随集群规模增长；几千个节点同时执行，压垮了 API server，大多数大集群的控制面宕掉[[6]](https://status.openai.com/incidents/ctrsv3lwd797)。

变更在 staging 集群测过，没有发现问题；影响只出现在超过一定规模的集群上[[6]](https://status.openai.com/incidents/ctrsv3lwd797)。部署前按集群调了资源请求，评估了 CPU 和内存，但没有评估 API server 的负载；推送流程监控了服务的健康，缺少足够的集群健康监控[[6]](https://status.openai.com/incidents/ctrsv3lwd797)。

推送没有及时停下，还因为 DNS 缓存。缓存提供过期但可用的记录，在随后约 20 分钟里逐渐过期，服务才开始失败，故障的显现因此被推迟，推送继续到了全量[[6]](https://status.openai.com/incidents/ctrsv3lwd797)。按时间线，告警之后推送又持续了 7 分钟（本文复算）。

这几条对应 SRE-09 的灰度纪律（推论）：

- **灰度的观察期要长于被掩盖的时间**。观察期短于 DNS 缓存的过期时间，坏变更会在缓存还热时通过所有检查。
- **灰度要覆盖规模**。开销随集群规模增长的变更，在小集群上测不出来，灰度顺序要包含最大的集群，并且看控制面的负载，不只看服务的健康。
- **可观测性的变更也是变更**。SRE-21 讲过可观测管道有自己的容量；一个采集控制面指标的服务，本身就能压垮控制面。

### 8.3 修复：要修的东西被锁在了外面

检测工具在客户受影响前几分钟就发现了问题，但修复需要删掉这个服务，而删除要访问 Kubernetes 控制面，控制面正被这个服务压垮[[6]](https://status.openai.com/incidents/ctrsv3lwd797)。复盘把这叫作被锁在外面[[6]](https://status.openai.com/incidents/ctrsv3lwd797)。

DNS 缓存清空后，DNS 服务器的负载成倍增加，又给控制面加了负载，让止损更难[[6]](https://status.openai.com/incidents/ctrsv3lwd797)。工程师同时开了三条工作线：缩小集群规模，降低总的 API 负载；封锁到 Kubernetes 管理 API 的网络访问，挡住新的高开销请求，让 API server 有时间恢复；扩容 API server，处理积压的请求，好把修复推下去[[6]](https://status.openai.com/incidents/ctrsv3lwd797)。控制面恢复后，能迁的流量先迁到健康的集群；有些集群仍然降级，因为众多服务同时下载资源，打满了资源上限，又需要额外的人工干预[[6]](https://status.openai.com/incidents/ctrsv3lwd797)。

### 8.4 控制面是数据面的隐藏依赖

复盘指出：数据面本来可以基本独立于控制面运行，但 DNS 依赖控制面，没有控制面，服务之间就找不到对方[[6]](https://status.openai.com/incidents/ctrsv3lwd797)。模型推理跑在数据面上，可它的服务发现绑在控制面上。SRE-18 讲过控制面坏了时数据面应该继续工作；这一次，一个看起来属于基础设施细节的依赖让这条假设失效了（推论）。

Kubernetes 本身有保护 API server 的机制。API Priority and Fairness 用公平排队分发请求，让一个行为不当的控制器不至于饿死其他请求[[21]](https://kubernetes.io/docs/concepts/cluster-administration/flow-control/)；不同优先级有各自的并发上限，互相之间不会饿死[[21]](https://kubernetes.io/docs/concepts/cluster-administration/flow-control/)。复盘没有提到这个机制，本文不推断它在这次事故里能挡住多少。能确定的是，管理员访问 API server 的通路要和普通负载隔开（推论），这正是复盘改进项里的应急访问。

复盘列了五项改进[[6]](https://status.openai.com/incidents/ctrsv3lwd797)：

| 改进项 | 对应本书 |
|---|---|
| 所有基础设施配置变更分阶段推送，持续监控服务负载和集群（含控制面）的健康 | SRE-09 灰度 |
| 故障注入测试：数据面在没有控制面时要撑得更久；故意推送坏变更，验证能检测并回滚 | SRE-16 演练 |
| 控制面应急访问：任何情况下工程师都能进入 API server | SRE-07 止损通道 |
| 解耦数据面和控制面，让控制面不承担关键业务流量 | SRE-03 故障域、SRE-18 |
| 更快恢复：集群启动所需资源的缓存和动态限流，定期演练快速重建整个集群 | SRE-11 RTO、SRE-15 限流 |

LLM 系列的 LLM-07 从模型服务的使用方读过这次事故，结论是关键业务必须有第二家供应商；这一篇从平台方读，结论落在变更、控制面依赖和应急通道上（推论）。

这次全站停摆和 GPU、模型都无关：一次可观测性变更在小集群上测不出、被 DNS 缓存掩盖、把要修的人锁在控制面外面，262 分钟才全部恢复。

## 第 9 章 · 不报错的故障：回答质量单独记一栏

### 9.1 【公开事故】三个缺陷，一个月

Anthropic 在 2025 年 9 月 17 日发布了一份复盘，讲 8 月到 9 月间三个让回答质量下降的基础设施缺陷[[7]](https://www.anthropic.com/engineering/a-postmortem-of-three-recent-issues)。按平台方关心的变更和检测重排一遍：

1. **上下文窗口路由错误**。8 月 5 日引入，影响约 0.8% 的 Sonnet 4 请求[[7]](https://www.anthropic.com/engineering/a-postmortem-of-three-recent-issues)。8 月 29 日一次例行的负载均衡调整，意外增加了被路由到 100 万上下文服务器的短上下文请求[[7]](https://www.anthropic.com/engineering/a-postmortem-of-three-recent-issues)；8 月 31 日最严重的一小时，16% 的 Sonnet 4 请求受影响[[7]](https://www.anthropic.com/engineering/a-postmortem-of-three-recent-issues)。这段时间里发过请求的 Claude Code 用户，约 30% 至少有一条消息被错误路由[[7]](https://www.anthropic.com/engineering/a-postmortem-of-three-recent-issues)。路由是粘性的，部分用户受影响更严重[[7]](https://www.anthropic.com/engineering/a-postmortem-of-three-recent-issues)。9 月 4 日开始部署修复，9 月 16 日完成第一方平台和 Vertex AI 的全量推送，9 月 18 日完成 AWS Bedrock 的推送[[7]](https://www.anthropic.com/engineering/a-postmortem-of-three-recent-issues)。
2. **输出损坏**。8 月 25 日，一项错误配置部署到 Claude API 的 TPU 服务器，导致 token 生成出错[[7]](https://www.anthropic.com/engineering/a-postmortem-of-three-recent-issues)：英文提示下出现泰文或中文字符，或者代码里出现明显的语法错误[[7]](https://www.anthropic.com/engineering/a-postmortem-of-three-recent-issues)。影响 8 月 25 日到 28 日的 Opus 4.1 和 Opus 4 请求，以及 8 月 25 日到 9 月 2 日的 Sonnet 4 请求[[7]](https://www.anthropic.com/engineering/a-postmortem-of-three-recent-issues)，9 月 2 日回滚[[7]](https://www.anthropic.com/engineering/a-postmortem-of-three-recent-issues)。
3. **近似 top-k 的编译器缺陷**。8 月 25 日部署的一段改进 token 选择的代码，触发了近似 top-k 操作里更深的缺陷，这个操作是快速找出最高概率 token 的性能优化[[7]](https://www.anthropic.com/engineering/a-postmortem-of-three-recent-issues)；它是 XLA:TPU 编译器的一个潜在缺陷，确认影响 Haiku 3.5，也可能影响部分 Sonnet 4 和 Opus 3 的请求[[7]](https://www.anthropic.com/engineering/a-postmortem-of-three-recent-issues)。Haiku 3.5 在 9 月 4 日回滚[[7]](https://www.anthropic.com/engineering/a-postmortem-of-three-recent-issues)，Opus 3 在 9 月 12 日回滚[[7]](https://www.anthropic.com/engineering/a-postmortem-of-three-recent-issues)。

第一个缺陷从引入到开始部署修复隔了 30 天（全量推送完成于 9 月 16 日至 18 日，即第 42 至 44 天），影响比例在一次常规调整后放大了 20 倍（本文复算）。

![三个缺陷交替出现：路由错误 8 月 5 日引入、9 月 4 日开始部署修复](assets/23-ai-infra-reliability/fig-11.svg)

LLM-07 第 6 章从使用方的角度讲过这次事故和使用方的四层质量防线。

### 9.2 为什么拖了这么久

复盘自己给的原因有四条：

- **评测没抓到**。跑的评测没有反映出用户报告的退化，部分原因是模型常常能从个别错误中恢复过来[[7]](https://www.anthropic.com/engineering/a-postmortem-of-three-recent-issues)；更根本的是，过于依赖有噪声的评测[[7]](https://www.anthropic.com/engineering/a-postmortem-of-three-recent-issues)。
- **缺陷相互重叠**。三个缺陷交替出现，让诊断格外困难[[7]](https://www.anthropic.com/engineering/a-postmortem-of-three-recent-issues)。
- **变更和症状没有对上**。8 月 29 日负面反馈激增时，没有立即把它和当天一次常规的负载均衡调整联系起来[[7]](https://www.anthropic.com/engineering/a-postmortem-of-three-recent-issues)。
- **隐私限制了排查**。内部的隐私和安全控制限制了工程师何时、怎样接触用户和模型的交互[[7]](https://www.anthropic.com/engineering/a-postmortem-of-three-recent-issues)。

第三条是 SRE-09 的老问题：出了异常先查最近的变更。路由权重、编译器版本、采样代码都是变更，都要进变更日志，和质量信号放在同一条时间线上（建议）。

### 9.3 质量这一栏怎样记

复盘的改进项里，和度量直接相关的两条是：评测要在真实的生产系统上持续运行，用来发现上下文窗口负载均衡错误这类问题[[7]](https://www.anthropic.com/engineering/a-postmortem-of-three-recent-issues)；建设在不牺牲用户隐私的前提下排查社区反馈的工具[[7]](https://www.anthropic.com/engineering/a-postmortem-of-three-recent-issues)。Anthropic 也声明，不会因需求、时段或服务器负载降低模型质量[[7]](https://www.anthropic.com/engineering/a-postmortem-of-three-recent-issues)。

落到平台的度量表上（建议）：

| 栏 | 记什么 |
|---|---|
| 目标 | 每个模型版本在一组固定评测上的分数下限；输出的结构性约束（语言一致、无异常字符、代码可解析） |
| 现状 | 在生产链路上持续跑的评测分数，按模型、平台、硬件、路由分组 |
| 差距 | 分数相对基线的下降，带统计显著性 |
| 完整链路 | 和变更日志对齐；超过阈值时回滚最近的变更 |

「带统计显著性」这一条有现成的方法。一篇 2026 年的论文用假设检验判断模型是否退化，报告说用它的检验，经验准确率下降 0.3% 就能有把握地归因于真实的退化，而不是噪声[[22]](https://arxiv.org/pdf/2602.10144)。评测有噪声，就用统计检验把噪声和退化分开，而不是靠人看分数（推论）。

### 9.4 模型更新也是质量变更

质量变化不一定来自缺陷。Chen 等人比较 GPT-4 的两个版本：判断质数和合数的准确率从 84% 掉到 51%[[9]](https://arxiv.org/pdf/2307.09009)，6 月的版本也比 3 月的更不愿意回答敏感问题和观点调查类的问题[[9]](https://arxiv.org/pdf/2307.09009)。对平台方，换模型版本、换量化精度、换推理引擎都是改变回答的变更，要走和代码发布一样的灰度，灰度的指标里要有质量分数（建议）。

回答质量不会出现在可用率和延迟里，要单独一栏，在生产链路上持续评测，用统计检验分开噪声和退化，和变更日志放在一条时间线上。

## 第 10 章 · GPU 要提前订：容量规划变成预留管理

### 10.1 按天预留的容量

SRE-10 讲的容量规划，前提是资源可以按需买到。GPU 不总是这样。云厂商为 ML 提供了按时间段预留的容量。AWS 的 Capacity Blocks for ML：预留时长 14 天以内按 1 天递增，最长到 182 天，超过 14 天按 7 天递增[[8]](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/capacity-blocks-purchase.html)；最早可以提前 8 周预订开始时间[[23]](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/ec2-capacity-blocks.html)；每个 Capacity Block 最多 64 个实例，所有 Capacity Block 合计最多 256 个实例[[23]](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/ec2-capacity-blocks.html)；到期当天 UTC 11:00 开始终止其中运行的实例[[23]](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/ec2-capacity-blocks.html)。Google Cloud 的 Dynamic Workload Scheduler 有一种日历模式，提供最长 90 天的短期预留，不需要长期承诺[[24]](https://cloud.google.com/blog/products/compute/dynamic-workload-scheduler-calendar-mode-reserves-gpus-and-tpus/)。

这类容量和 SRE-22 讲的 Spot 正好相反：Spot 便宜但随时可能收回，预留的容量在预留期内稳定，到期一定收回（推论）。

### 10.2 【示意】预留多长，按 ETTR 倒推

一个训练作业要预留的日历天数，等于它需要的有效训练天数除以 ETTR。下面算一个示意：作业需要 50 天的有效训练，按 Capacity Blocks 的递增规则取整（本文推算）：

| ETTR | 需要的日历天数 | 取整后的预留 | 只订 56 天能完成的有效训练 |
|---|---|---|---|
| 0.9 | 55.6 天 | 56 天 | 50.4 天 |
| 0.8 | 62.5 天 | 63 天 | 44.8 天，差 5.2 天 |
| 0.72 | 69.4 天 | 70 天 | 40.3 天，差 9.7 天 |

0.72 是第 3 章算出的故障率峰值时的 ETTR。按 0.9 订了 56 天，遇上一个故障率高的月份，到期时还差将近 10 天的训练，而预留到期实例就会被收回[[23]](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/ec2-capacity-blocks.html)（本文推算）。所以预留的长度要按 ETTR 的悲观值算，或者在合同里留出续订的余地；checkpoint 的保存位置要在预留之外，到期被收回时不丢进度（建议）。

![50 天的训练要订多长：ETTR 0.9 订 56 天，0.72 要订 70 天](assets/23-ai-infra-reliability/fig-12.svg)

### 10.3 提效也是容量

买不到更多卡时，提高每张卡的产出就是扩容。一篇推理经济学的论文估算，在 80% 的 token 接受率下，投机解码让 Llama 3 70B 的吞吐提高 66%，让 Llama 3.1 405B 的吞吐翻倍，每 token 成本不变[[25]](https://arxiv.org/pdf/2506.04645)。第 6 章的 SLO 感知调度、第 7 章的早拒绝，也都是在同样的卡上多服务达标的请求。

这些手段都改了推理路径。第 9 章的近似 top-k 缺陷，就出在一个用于提速的采样优化里[[7]](https://www.anthropic.com/engineering/a-postmortem-of-three-recent-issues)。提效的变更要和换模型一样，过质量这一栏的校验机制（建议）。

### 10.4 队列、电力也是容量

容量不只是卡数。Acme 的论文观察到，评估作业需要的 GPU 最少、运行时间最短，排队时间却最长[[4]](https://arxiv.org/pdf/2403.07648)。评估作业是质量这一栏的数据来源（第 9 章），排得最久，质量信号就来得最晚（推论）。内部队列的等待时间应该按作业类型记进容量栏，给评估作业留出固定配额（建议）。

电力是另一条上限。几万张 GPU 同时升降功耗时，数据中心功耗会瞬间波动几十兆瓦，逼近电网的极限，Llama 3 的团队把这列为扩大训练规模时持续面对的挑战[[2]](https://arxiv.org/pdf/2407.21783)。机房的电力和散热决定了能放多少卡、能同时跑多大的作业，这一行要和机房一起记（推论）。

GPU 的容量是按天预留、到期收回的，预留长度按 ETTR 的悲观值倒推；买不到卡时，提效、队列配额和电力都在容量这一栏里。

## 第 11 章 · 把 AI 基础设施的度量合成一张表

### 11.1 三栏加两列

前面十章的结论可以合成一张表：训练、推理、质量三栏，每栏按目标、现状、差距、完整链路记；再加上两列所有栏共用的：控制面依赖和容量（建议）。

| 栏 | 目标 | 现状 | 差距 | 完整链路 | 出自 |
|---|---|---|---|---|---|
| 训练 | 按作业规模和集群写 ETTR | 每次中断的时间、原因、丢掉的 GPU 小时；按月的 $`r_f`$ | 丢掉的 GPU 小时，按原因排序 | 机群自动检测、隔离、重排队；人处理例外和趋势 | 第 1–5 章 |
| 推理 | 带负载形状的 goodput；TTFT、TPOT 目标 | 达标率；被拒请求数；各阶段负载曲线 | 达标率缺口；容量缺口 | 早拒绝、扩容、调度；卸载回路不振荡 | 第 6–7 章 |
| 质量 | 每个模型版本的评测分数下限；输出的结构约束 | 生产链路上持续跑的评测分数 | 带统计显著性的分数下降 | 和变更日志对齐，回滚最近的变更 | 第 9 章 |
| 控制面依赖（各栏共用） | 数据面在控制面不可用时能撑多久 | DNS、服务发现、调度对控制面的依赖清单 | 演练实测的撑住时间 | 应急访问通道；分阶段推送看控制面负载 | 第 8 章 |
| 容量（各栏共用） | 预留长度、备件比例、队列配额 | 预留到期日、备件占用、各类作业的排队时间 | 按 ETTR 悲观值倒推的缺口 | 续订、提效、调配额；机房电力 | 第 2、10 章 |

### 11.2 【示意】一张表

下面是一个虚构的平台：一个 4096 卡的训练集群，加一组推理服务（全部为示意数字，读法来自前文的算例）。

| 项 | 示意值 | 读法 |
|---|---|---|
| 训练目标 | 4096 卡作业 ETTR ≥ 0.9 | 按 RSC-1 的平均故障率和第 3 章的恢复参数，约 0.896，刚好够不上；故障率到峰值时约 0.72（第 3 章） |
| 训练现状 | 本月 $`r_f`$ 为每千节点日 6.5 | 每天约 3.33 次故障，约 10,224 GPU 小时丢在恢复上；下月要重算 |
| 故障排序 | 按 GPU 时间排，前三是 NVLink、CUDA、ECC | 脚本错误交给提交前检查，不进这张榜（第 4 章） |
| 人工干预 | 本月 3 次 | 每次写复盘，补一条健康检查或调一个严重级别（第 5 章） |
| 推理目标 | 高峰 200 请求/秒，90% 请求达标 | 每卡 goodput 1.6 时要 125 张，丢一个可用区仍达标要 188 张（第 6 章） |
| 过载 | 被拒请求占 16.4% | 进容量栏；看负载曲线有没有反相振荡（第 7 章） |
| 控制面 | DNS 依赖 Kubernetes 控制面 | 演练控制面不可用时数据面撑多久，至少长于 DNS 缓存的过期时间（第 8 章） |
| 质量 | 评测在生产链路上每小时跑一次 | 分数下降超过显著性阈值时，先查同一时段的路由、编译器、采样变更（第 9 章） |
| 容量 | 50 天的训练订了 56 天 | 按 ETTR 0.72 的悲观值要 70 天；不改就要先谈好续订（第 10 章） |

表里的每一行都是一个可以问「谁负责、多久看一次」的问题（推论）。训练栏的现状要按月重算，推理栏的 goodput 要在每次换模型或引擎后重测，质量栏的评测要持续跑，容量栏的预留到期日要进日历。

### 11.3 和前面各篇相接

这张表没有新的栏目。SRE-02 的错误预算在训练栏换成了 GPU 小时；SRE-03 的连乘和相关故障就是第 2、3 章的同步作业和故障率波动；SRE-09 的灰度在第 8、9 章里加上了规模、缓存和质量分数；SRE-10 的容量在第 10 章变成了按天预留；SRE-18 的控制循环在第 5 章换成了机群的自动化。执行完整链路的，在训练栏是机群的控制器，人只处理例外，这正是全书主线里执行者变化的一步（推论）。

三栏加两列，就是 AI 基础设施的可靠性度量表；它用的口径还是前面各篇的口径，只是单位换成了 GPU 小时。

## 第 12 章 · 反模式与边界

### 12.1 反模式

| 反模式 | 现象 | 原因 | 改法 |
|---|---|---|---|
| 用请求可用率当训练的 SLO | 作业卡了一夜，可用率仍是 100% | 训练没有请求 | 训练栏写 ETTR，按作业规模和集群（第 1 章） |
| 拿小规模的稳定性推断大规模 | 8 卡跑几周没事，几千卡一天坏几次 | 作业 MTTF 和节点数成反比 | 上规模前按目标规模估 MTTF（第 2 章） |
| 不留备件 | 坏一台主机，大切片排不上 | 同步作业要所有主机同时在线 | 备件比例写进容量栏（第 2 章） |
| 只看全年平均故障率 | 某个月 ETTR 突然掉到七成，找不到原因 | 故障率随驱动、坏节点、负载变化 | 按月、按集群、按原因重算（第 3 章） |
| 按次数给故障排序 | 修了一堆脚本错误，GPU 时间没少 | 基础设施故障次数少、每次贵 | 按次数乘每次丢掉的 GPU 小时排序（第 4 章） |
| 靠人处理每次中断 | 值班的人跟不上故障的频率 | 故障是常态 | 健康检查、隔离、自动重排队；人处理例外（第 5 章） |
| 健康检查只求灵敏 | 误报摘掉节点，作业白白重启 | 误报的代价是几千卡的重启 | 校准误报，按严重级别决定立即摘还是等作业结束（第 5 章） |
| 压测只报最大吞吐 | 上线后成批请求超过延迟目标 | 吞吐不等于达标的请求率 | 报带负载形状的 goodput（第 6 章） |
| prefill 做完才拒绝 | 过载时算力浪费在注定被拒的请求上 | 拒绝的判断点太晚 | 早拒绝，按两阶段中更紧的那个判断（第 7 章） |
| 卸载按当前负载判断 | 负载来回振荡 | 控制回路有滞后 | 按预测的负载判断，看负载曲线（第 7 章） |
| 灰度只看服务健康 | 控制面被压垮时推送还在继续 | 没看控制面负载，缓存掩盖了故障 | 灰度覆盖最大集群，观察期长于缓存过期（第 8 章） |
| 修复依赖出事的控制面 | 要删的服务删不掉 | 被锁在外面 | 控制面应急访问，和普通负载隔开（第 8 章） |
| 只用可用率和延迟看推理 | 回答变差了，监控全绿 | 质量不在这两个指标里 | 质量单独一栏，生产链路上持续评测（第 9 章） |
| 提速变更不过质量校验 | 采样优化引入了错误的回答 | 提效改了推理路径 | 提效变更和换模型一样过质量灰度（第 9–10 章） |
| 按训练天数预留 GPU | 预留到期，训练没跑完 | 没除以 ETTR | 按 ETTR 悲观值倒推预留长度（第 10 章） |
| 评估作业和训练抢队列 | 质量信号来得最晚 | 评估作业排队最久 | 给评估作业留固定配额（第 10 章） |

### 12.2 边界

- **训练数据来自少数几家**。故障率、中断构成和机群做法来自 Meta 的 Llama 3 和研究集群、上海人工智能实验室的 Acme、Meta 的 OPT 日志和 Google 的 TPU v4 论文；硬件代际、集群规模和负载不同，数字会差很远，只能用来比较量级和推口径。
- **ETTR 用的是粗略近似**。第 3 章的表没有计入写 checkpoint 的开销、排队和故障落在恢复过程中的情况；要精确的数用 GPU-20 的模型，或者按自己的日志实测。
- **主机故障独立是假设**。第 2 章的连乘表假设主机故障相互独立；第 3 章说明实际故障常常相关，相关时风险更高。
- **推理的数字来自论文的实验**。DistServe 的 goodput、Mooncake 的拒绝数和 75%、SLO 感知调度的 5 倍，都是论文作者在特定模型、硬件和负载上自己做的对比，换一套就要重测。
- **两起事故是公开复盘的口径**。时间线按复盘复算，影响范围和原因以复盘的说法为准；本文对 API Priority and Fairness 能挡住多少不做推断。
- **云的预留规则会变**。Capacity Blocks 和 Dynamic Workload Scheduler 的时长、上限和到期规则核对于 2026 年 11 月。
- **本篇不讲模型本身的可靠性**。训练发散、数据质量、评测方法学、模型安全不在这里；运维 Agent 怎样用这些基础设施，见 SRE-24 和 SRE-25。

在这些边界之内，前面各章的做法可以排成一张清单，给一个 GPU 集群或推理服务逐项检查。

## 第 13 章 · Runbook：评审一个 GPU 集群或推理服务

每条写成「做什么，判定标准是什么」，判定不过的项写进差距栏。

### 13.1 训练的目标和现状

- [ ] **训练栏用 ETTR**：判定：每类作业规模有 ETTR 目标，写明集群；不用请求可用率代替。
- [ ] **按规模估过 MTTF**：判定：上新规模之前，按节点数和本集群的 $`r_f`$ 算过作业 MTTF，并据此定 checkpoint 间隔。
- [ ] **故障率按月重算**：判定：每月有 $`r_f`$、ETTR 和中断构成，按集群和原因拆开；峰值月份单独标出。
- [ ] **中断逐次记录**：判定：每次中断有时间、原因、卡数、丢掉的工作和恢复时长，能算出丢掉的 GPU 小时。
- [ ] **故障按 GPU 时间排序**：判定：故障榜按「次数 × 每次丢掉的 GPU 小时」排；用户脚本错误单独一栏。

### 13.2 机群自动化

- [ ] **周期健康检查**：判定：每个节点有周期健康检查，覆盖 GPU 错误、链路、存储、挂载和关键服务；有心跳备用保障。
- [ ] **严重级别分清**：判定：哪些检查失败立即摘节点并重调度作业、哪些等作业结束，有书面清单。
- [ ] **误报校准过**：判定：成功完成的作业里，遇到健康检查失败的比例有统计，并有目标值。
- [ ] **坏节点不再调度**：判定：失败过的节点在通过全部检查之前不可调度；同一节点连续导致作业失败的次数有统计。
- [ ] **自动重排队**：判定：基础设施类失败自动从最近的 checkpoint 在别的节点上恢复，不需要人。
- [ ] **人工干预逐次复盘**：判定：需要人工干预的中断都有复盘，复盘产出新的检查或调整。
- [ ] **慢节点有发现手段**：判定：能比较各 rank 的耗时，找出拖慢作业的节点。
- [ ] **诊断能在线打开**：判定：更重的追踪可以按需开启，不需要发版或重启作业。

### 13.3 推理

- [ ] **goodput 带负载形状**：判定：每个服务的容量写成「在这种输入输出长度分布、这组 TTFT/TPOT 目标下的每卡 goodput」。
- [ ] **压测按生产负载回放**：判定：压测用生产的长度分布，不只用固定长度的合成请求。
- [ ] **卡数从 goodput 算**：判定：卡数等于高峰请求率除以每卡 goodput，再按故障域的冗余放大；换模型或引擎后重测。
- [ ] **早拒绝**：判定：过载时的拒绝发生在 prefill 之前，按两阶段中更紧张的一个判断。
- [ ] **卸载回路不振荡**：判定：上线卸载或扩缩策略后，看过各阶段的分钟级负载曲线，没有反相的锯齿。
- [ ] **被拒请求单独计数**：判定：拒绝数进容量栏，和负载一起看；负载回落后拒绝率也回落。

### 13.4 控制面和变更

- [ ] **控制面依赖有清单**：判定：DNS、服务发现、调度、配置下发对控制面的依赖列清楚。
- [ ] **数据面能独立撑住**：判定：演练过控制面不可用，数据面撑住的时间有实测值，且长于 DNS 缓存的过期时间。
- [ ] **应急访问**：判定：控制面过载时，管理员仍有独立的通路进入 API server。
- [ ] **基础设施变更分阶段推送**：判定：包括可观测性组件在内的基础设施变更分阶段推送，灰度包含最大的集群，同时看控制面负载。
- [ ] **观察期长于掩盖时间**：判定：每一阶段的观察期长于缓存等会推迟故障显现的机制。

### 13.5 质量

- [ ] **质量单独一栏**：判定：每个模型版本有评测分数下限和输出结构约束。
- [ ] **生产链路上持续评测**：判定：评测在真实的生产链路上持续跑，结果按模型、平台、硬件、路由分组。
- [ ] **用统计检验判断退化**：判定：分数下降按显著性判断，不靠人看。
- [ ] **推理路径的变更进变更日志**：判定：路由权重、编译器版本、采样代码、量化精度的变更，和质量信号在同一条时间线上。
- [ ] **提效变更过质量灰度**：判定：投机解码、量化、采样优化这类变更，灰度的指标里有质量分数。
- [ ] **排查工具不靠翻用户数据**：判定：有在隐私约束下复现和排查质量反馈的办法。

### 13.6 容量

- [ ] **预留按 ETTR 悲观值倒推**：判定：预留天数 ≥ 需要的有效训练天数 ÷ ETTR 的悲观值，或者续订已经谈好。
- [ ] **预留到期进日历**：判定：每个预留的到期日和收回时间有人负责；checkpoint 存在预留之外。
- [ ] **备件比例写明**：判定：大切片的备件比例和换一台主机的时间一起定。
- [ ] **评估作业有配额**：判定：评估作业的排队时间有统计和目标，不和训练抢同一个队列。
- [ ] **电力和散热进容量栏**：判定：机房的电力和散热上限、作业整体启停时的功耗波动和机房一起评估过。

## 延伸阅读

- [SRE-02｜地基｜可靠性从写下目标开始：SLI、SLO 与错误预算的算术](./02-slo-math.md)：错误预算的算术
- [SRE-03｜地基｜可用性的乘法、冗余的加法：故障域、相关故障与爆炸半径](./03-failure-domains.md)：串联的连乘、冗余和相关故障
- [SRE-09｜地基｜变更是头号故障源：发布、灰度、回滚与冻结](./09-change-management.md)：灰度和观察期
- [SRE-10｜地基｜容量与过载：排队论、利用率与压测](./10-capacity-overload.md)：容量建模和过载
- [SRE-15｜韧性｜依赖治理：超时、重试预算、熔断、降级与亚稳态故障](./15-dependency-governance.md)：卸载和亚稳态故障
- [SRE-17｜韧性｜可靠性度量：目标、现状、差距，口径与粒度](./17-reliability-metrics.md)：口径和粒度
- [SRE-18｜云原生｜Kubernetes 时代的 SRE：控制循环、声明式与工作负载生命周期](./18-kubernetes-sre.md)：控制循环和控制面
- [SRE-21｜云原生｜云原生可观测：OpenTelemetry、eBPF 与可观测的成本](./21-cloud-native-observability.md)：可观测管道的容量
- [SRE-22｜云原生｜云也会坏：公有云事故、多区域与多云的取舍、FinOps](./22-cloud-also-fails.md)：Spot 和云的成本
- [SRE-24｜AI 时代｜从 AIOps 到 Agent：异常检测、根因定位、自动修复的真实水平](./24-aiops-to-agents.md)：算法和 Agent 在运维里能做到哪一步

## 已知局限与修订记录

1. **训练集群的数据来自少数几家的公开论文**：只用于比较量级和推口径。
2. **ETTR 和连乘表是近似**：没有计入 checkpoint 开销、排队和相关故障。
3. **推理的数字是论文自己的对比**：换模型、硬件和负载要重测。
4. **云的预留规则会变**：核对于 2026 年 11 月。
5. **没有覆盖的部分**：模型训练本身的稳定性（发散、数据质量）、评测方法学、模型安全。

修订记录：2026-11-29 初版。

## 参考文献

按正文首次引用顺序编号，资料核对于 2026 年 11 月。

[1] Kokolis et al. Revisiting Reliability in Large-Scale Machine Learning Research Clusters. arXiv:2410.21680 (2024) [https://arxiv.org/pdf/2410.21680](https://arxiv.org/pdf/2410.21680)

[2] Llama Team, AI @ Meta. The Llama 3 Herd of Models. arXiv:2407.21783 (2024) [https://arxiv.org/pdf/2407.21783](https://arxiv.org/pdf/2407.21783)

[3] Zhong et al. DistServe: Disaggregating Prefill and Decoding for Goodput-optimized Large Language Model Serving. OSDI (2024) [https://arxiv.org/pdf/2401.09670](https://arxiv.org/pdf/2401.09670)

[4] Hu et al. Characterization of Large Language Model Development in the Datacenter. NSDI (2024) [https://arxiv.org/pdf/2403.07648](https://arxiv.org/pdf/2403.07648)

[5] Qin et al. Mooncake: A KVCache-centric Disaggregated Architecture for LLM Serving. arXiv:2407.00079 (2024) [https://arxiv.org/pdf/2407.00079](https://arxiv.org/pdf/2407.00079)

[6] OpenAI. API, ChatGPT & Sora Facing Issues. status.openai.com (2024) [https://status.openai.com/incidents/ctrsv3lwd797](https://status.openai.com/incidents/ctrsv3lwd797)

[7] Anthropic. A postmortem of three recent issues. anthropic.com (2025) [https://www.anthropic.com/engineering/a-postmortem-of-three-recent-issues](https://www.anthropic.com/engineering/a-postmortem-of-three-recent-issues)

[8] AWS. Find and purchase Capacity Blocks. Amazon EC2 User Guide [https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/capacity-blocks-purchase.html](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/capacity-blocks-purchase.html)

[9] Chen, Zaharia, Zou. How is ChatGPT's behavior changing over time? arXiv:2307.09009 (2023) [https://arxiv.org/pdf/2307.09009](https://arxiv.org/pdf/2307.09009)

[10] Jouppi et al. TPU v4: An Optically Reconfigurable Supercomputer for Machine Learning with Hardware Support for Embeddings. ISCA (2023) [https://arxiv.org/pdf/2304.01433](https://arxiv.org/pdf/2304.01433)

[11] Zhang et al. OPT: Open Pre-trained Transformer Language Models. arXiv:2205.01068 (2022) [https://arxiv.org/pdf/2205.01068](https://arxiv.org/pdf/2205.01068)

[12] NVIDIA. Xid Errors. NVIDIA Documentation [https://docs.nvidia.com/deploy/xid-errors/](https://docs.nvidia.com/deploy/xid-errors/)

[13] NVIDIA. Data Center GPU Manager (DCGM) Documentation [https://docs.nvidia.com/datacenter/dcgm/latest/](https://docs.nvidia.com/datacenter/dcgm/latest/)

[14] Sämann. P-PAS: Prefill-Pressure Adaptive Scheduling for Long-Context LLM Serving. arXiv:2608.15171 (2026) [https://arxiv.org/pdf/2608.15171](https://arxiv.org/pdf/2608.15171)

[15] Yang et al. A Queueing Theoretic Perspective on Low-Latency LLM Inference with Variable Token Length. arXiv:2407.05347 (2024) [https://arxiv.org/pdf/2407.05347](https://arxiv.org/pdf/2407.05347)

[16] Google. Site Reliability Engineering, Ch.21 Handling Overload (2016) [https://sre.google/sre-book/handling-overload/](https://sre.google/sre-book/handling-overload/)

[17] Agrawal et al. On Evaluating Performance of LLM Inference Serving Systems. arXiv:2507.09019 (2025) [https://arxiv.org/pdf/2507.09019](https://arxiv.org/pdf/2507.09019)

[18] Huang et al. SLO-Aware Scheduling for Large Language Model Inferences. arXiv:2504.14966 (2025) [https://arxiv.org/pdf/2504.14966](https://arxiv.org/pdf/2504.14966)

[19] Google. Site Reliability Engineering, Ch.22 Addressing Cascading Failures (2016) [https://sre.google/sre-book/addressing-cascading-failures/](https://sre.google/sre-book/addressing-cascading-failures/)

[20] Bronson et al. Metastable Failures in Distributed Systems. HotOS (2021) [https://sigops.org/s/conferences/hotos/2021/papers/hotos21-s11-bronson.pdf](https://sigops.org/s/conferences/hotos/2021/papers/hotos21-s11-bronson.pdf)

[21] Kubernetes. API Priority and Fairness. kubernetes.io [https://kubernetes.io/docs/concepts/cluster-administration/flow-control/](https://kubernetes.io/docs/concepts/cluster-administration/flow-control/)

[22] Kübler et al. When LLMs get significantly worse: A statistical approach to detect model degradations. arXiv:2602.10144 (2026) [https://arxiv.org/pdf/2602.10144](https://arxiv.org/pdf/2602.10144)

[23] AWS. Capacity Blocks for ML. Amazon EC2 User Guide [https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/ec2-capacity-blocks.html](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/ec2-capacity-blocks.html)

[24] Google Cloud. Dynamic Workload Scheduler Calendar Mode reserves GPUs and TPUs. cloud.google.com (2025) [https://cloud.google.com/blog/products/compute/dynamic-workload-scheduler-calendar-mode-reserves-gpus-and-tpus/](https://cloud.google.com/blog/products/compute/dynamic-workload-scheduler-calendar-mode-reserves-gpus-and-tpus/)

[25] Erdil. Inference economics of language models. arXiv:2506.04645 (2025) [https://arxiv.org/pdf/2506.04645](https://arxiv.org/pdf/2506.04645)

---

上一篇：[SRE-22｜云原生｜云也会坏：公有云事故、多区域与多云的取舍、FinOps](./22-cloud-also-fails.md) · [目录](./README.md) · 下一篇：[SRE-24｜AI 时代｜从 AIOps 到 Agent：异常检测、根因定位、自动修复的真实水平](./24-aiops-to-agents.md)
