# SRE-09｜地基｜变更是头号故障源：发布、灰度、回滚与冻结

> 变更是线上故障最大的单一来源，容错机制首先要管住变更：把每次变更的爆炸半径压到错误预算承受得起的范围（小批量、分阶段、跟对照组比），并保证随时撤得回来（向后兼容、功能开关、自动回滚）。配置和数据推送同样是变更，传播往往比二进制更快，需要同等防护；审批和冻结只能减速，替代不了这些机制。
>
> 多数团队已有发布流程，但事故往往出在流程盲区：大批量打包、只看前后对比的金丝雀、跨可用区波次、改了序列化格式却回不去的版本、无灰度全网下发的配置。本文结合 Google、Amazon、Facebook、Microsoft 公开数据与 Cloudflare、CrowdStrike、Google Cloud 公开事故，拆解发布、灰度、自动判定、回滚与开关；需要 SRE-02 的错误预算与 SRE-03 的故障域基础，文中公开数据核对于 2026 年 11 月。

## 核心结论

- **变更是头号故障源**。Google 统计约 70% 的线上故障由生产变更引起 [[1]](https://sre.google/sre-book/introduction/)。2010–2017 年停机的八大触发因素中，二进制推送占 37%、配置推送占 31%、用户行为变化占 9%、处理流水线占 6%、服务商变更占 5%、性能衰退占 5%、容量管理占 5%、硬件故障占 2% [[2]](https://sre.google/workbook/postmortem-analysis/)，两类推送合计 68%。
- **小批量让风险可控**。频繁发布减少版本间差异，测试、排障和回滚都更容易 [[3]](https://sre.google/sre-book/release-engineering/)。DORA 对全球数千个团队的调查显示，小批量工作能预测交付绩效和组织绩效 [[4]](https://dora.dev/capabilities/working-in-small-batches/)；相反，加重集中审批会拉长前置时间、迫使变更打包成大批量、放大单次失败代价，形成恶性循环 [[5]](https://dora.dev/capabilities/streamlining-change-approval/)。
- **金丝雀要跟对照组比，且要有足够样本**。5% 人群看到 20% 错误时，整体错误率仅 1%，能保护错误预算 [[6]](https://sre.google/workbook/canarying-releases/)。但检出小幅回归（如错误率从 0.1% 升至 0.2%）需要更长观察窗口：按泊松近似，1% 流量观察 1 分钟的 z 值仅 2.4，不足以区分信号与噪声，10 分钟才升至 7.7。金丝雀时长应由要检出的最小回归决定。
- **回滚要事先保证能回**。最常见的回滚失败原因是协议变更，如数据序列化格式或通信协议改变 [[7]](https://aws.amazon.com/builders-library/ensuring-rollback-safety-during-deployments/)。两阶段部署先让所有节点能同时读新旧格式、仍写旧格式（Prepare），留足 bake 时间后再激活写新格式（Activate） [[7]](https://aws.amazon.com/builders-library/ensuring-rollback-safety-during-deployments/)，每阶段独立可回滚。
- **配置和数据推送传播更快、常无灰度**。Cloudflare 2019 年 WAF 规则通过 Quicksilver 几秒内推到全球 [[8]](https://blog.cloudflare.com/details-of-the-cloudflare-outage-on-july-2-2019/)；2025 年特征文件因数据库权限变更出现重复条目、翻倍后超过读取方上限，全网下发引发故障 [[9]](https://blog.cloudflare.com/18-november-2025-outage/)；Google Cloud 配额元数据在数秒内复制到全球 [[10]](https://status.cloud.google.com/incidents/ow5i3PPK96RduMcb1SsW)。这类推送同样需要分阶段下发、读取方校验和一键回退。

这五条结论对应四个控制口径：批量大小、前置时间、故障域隔离和自动判定。SRE-07 讲事故发生后如何先止损（回滚、关开关），本篇讲这些止损能力如何在变更前建好；SRE-20 会继续讨论 GitOps 与策略即代码。

![一次变更的保护机制：小批量、分阶段、能撤回](assets/09-change-management/fig-01.svg)

## 第 1 章 · 变更是头号故障源

变更是系统故障的最大单一来源。这是经过数十年实践验证的统计事实，而不是理论假设；理解这一点是设计变更管理策略的前提。

### 1.1 推送占停机的 68%

Google 在 2010–2017 年间分析了生产故障的触发因素。八大触发因素里，二进制推送占 37%、配置推送占 31%、用户行为变化占 9%、处理流水线占 6%、服务商变更占 5%、性能衰退占 5%、容量管理占 5%、硬件故障占 2% [[2]](https://sre.google/workbook/postmortem-analysis/)。推送的两项合计 68%（37% + 31%），远超其他因素。换句话说，这份统计里每 100 次停机，约 68 次的触发是一次推送。

![Google 2010–2017 年停机触发因素：推送占 68%](assets/09-change-management/fig-02.svg)

前两根柱子都来自团队自己改动系统，因此变更控制是降低停机次数最直接的杠杆。

同一份分析也给出了全部停机的前五大根因类别（合计占 87.97%）：软件（41.35%）、开发流程缺陷（20.23%）、复杂系统行为（16.90%）、部署规划（6.74%）、网络故障（2.75%） [[2]](https://sre.google/workbook/postmortem-analysis/)。其中部署规划直接对应变更发布方式本身，说明即使代码没有缺陷，错误的发布策略也能引发事故。

变更不只来自代码发布。Facebook 2015 年发表的系统统计显示，2014 年有数千名工程师在线修改配置，人数超过修改前端产品代码的工程师，在线配置变更每天多达数千次 [[11]](https://sigops.org/s/conferences/sosp/2015/current/2015-Monterey/printable/008-tang.pdf)。在三个月的高影响事故统计中，16% 的事故与配置管理相关，其余主要为软件缺陷 [[11]](https://sigops.org/s/conferences/sosp/2015/current/2015-Monterey/printable/008-tang.pdf)。

这个现象说明，系统故障的最大单一来源是团队主动去改系统的决定，而非硬件、容量或用户行为。这个来源掌握在自己手里：什么时候改、一次改多少、出了问题怎么撤回，都可以事先设计，硬件故障和用户行为做不到这一点。如果一个服务的故障中 68% 来自推送，改进推送流程就能直接瞄准最大故障源，压缩其中相当一部分故障（尽管无法完全清零）。这不需要升级硬件、重新架构或扩容，只需要改变推送代码和配置的方式；对于逼近或超出 SLO 预算的服务，这往往是见效最快的路径。

### 1.2 变更既是风险也是交付价值的唯一方式

为了修复 bug、跟上用户需求、应对安全威胁，工程师频繁改变生产系统。停止变更无法解决问题，反而会让系统和组织僵化，累积的技术债务会让下次变更的风险更大。正确的策略是控制每次变更的爆炸半径，使其保持在错误预算能承受的范围内，而非一味减少变更。

错误预算标定了容错空间有多大，变更管理决定了如何在这个空间内安全演进。一次大批量变更出事可能立即消耗掉整月预算，而小批量金丝雀即便失败，代价也只是预算的一小部分。控制变更的速度与范围，反馈循环才保持可控。

Google SRE 用一组组合机制来实现这一点：
- **小批量**：每次变更涉及的代码量尽可能少，让排查和回滚都更容易。
- **分阶段**：先放到一小部分用户或机器上观察，再逐步扩大范围。
- **与对照组比较**：金丝雀和旧版本同时运行，按同期指标对比而非前后对比，决定继续还是回滚。
- **自动判定**：让监控系统而非人工决定是否推进，降低判定的主观性和延迟。
- **向后兼容**：确保任何版本都能回滚到上一版本而不破坏功能或数据。
- **功能开关**：把"部署"和"发布"分离，代码先部署到生产而功能开关关闭，之后按需打开。

单项机制都可以独立失效，多道机制配合才能形成纵深防御。

### 1.3 推论：变更的防护多重、分层、随风险等级调整

一次变更的失败代价越大，防护措施就应越完备。影响全球用户的关键服务配备全部上述机制，内部工具或低风险服务则用简化版本，例如关键路径服务与内部配置工具、金融支付服务与推荐算法的发布节奏各不相同。另一个维度是变更类型：新增功能比数据库格式变更可以更激进，局部配置变更比全局策略变更部署得更快。

这种分层体现了 SRE 按风险匹配投入的意识，而非给每个服务套用同一套流程。关键服务可采用 3 层金丝雀逐步放量，低流量内部服务经测试环境验证即可全量推送；但每个风险等级都须写清最低要求，例如任何用户可见变更都要有快速回滚方案，任何改动数据的变更都要有备份和恢复计划。

管好变更归结为两条主线：把每次变更的爆炸半径压小，保证随时撤得回来。批量越小，出事越好查、越好退。

## 第 2 章 · 批量越小，出事越好查、越好退

变更规模决定了故障的爆炸半径，小批量发布让排查和回滚成本显著降低。

### 2.1 频繁发布让版本差异最小化

假设团队每周发布一次，每周 100 个变更打包成一次发布。如果其中 20 个变更有 bug，出问题时运维或 SRE 要从 100 个变更的组合中排查原因，面对 2^100 种可能子集。反之，如果每天发布 20 个变更，单日出问题只需从 20 个里定位，排查空间大幅缩小。

更重要的是，小批量让回滚更容易。大批量发布里往往混着多个无关变更：假设其中 90 个已验证正确、10 个有问题，回滚整批就会连带撤回 90 个正常改动；每天只发 2 个变更，坏的 2 个回滚不会误伤其他交付。

Google SRE 的经验是：频繁发布能让每个版本间的变化更少，测试和排障都更容易 [[3]](https://sre.google/sre-book/release-engineering/)。

### 2.2 小批量预测交付绩效

DORA（DevOps Research and Assessment）针对全球数千个团队的调查发现，小批量工作是预测软件交付绩效和组织绩效的关键指标之一 [[4]](https://dora.dev/capabilities/working-in-small-batches/)。DORA 度量指南指出，改进五个关键指标（部署频率、变更前置时间、失败部署恢复时间、变更失败率、部署返工率）的一个常见做法就是减小变更批量 [[12]](https://dora.dev/guides/dora-metrics/)。

这个结论与直觉相反。传统想法认为一次大批量部署能摊薄固定部署开销，但实证数据显示事实相反：小批量虽然部署次数多，每次风险低、定位快、恢复也快，包括人力、故障时间与机会成本在内的总成本反而更低。

Amazon 的具体案例很有说服力。Amazon 曾经平均需要 16 天从代码提交到生产部署 [[13]](https://aws.amazon.com/builders-library/going-faster-with-continuous-delivery/)：原文拆解团队通常花一天半写代码、不到 1 小时完成构建和部署，其余近 14 天都在等待人工启动构建、执行部署和运行测试 [[13]](https://aws.amazon.com/builders-library/going-faster-with-continuous-delivery/)。实现持续交付后，自动化流水线每天部署多次，大多数部署无需人工观察 [[14]](https://d1.awsstatic.com/builderslibrary/pdfs/automating-safe-hands-off-deployments-clareliguori.pdf)。他们实测了每种部署模式的失败率和恢复时间，发现高频小批量实际上更安全；从 16 天缩短到分钟级，关键功能不再需要等两周上线，安全补丁也不再排队等审批。

### 2.3 审批形成恶性循环

传统审批机制由团队外的变更咨询委员会（CAB）或高级经理人工评审每次变更 [[5]](https://dora.dev/capabilities/streamlining-change-approval/)。好意是把关防错，坏处是拉长前置时间，迫使多个变更攒在一起形成大批量 [[5]](https://dora.dev/capabilities/streamlining-change-approval/)。大批量风险更高、更易出事，团队看到事故后又继续加重审批，反而进一步拉长前置时间、增大批量，形成恶性循环。

DORA 建议用同行评审（peer review）加自动化检测代替集中审批 [[5]](https://dora.dev/capabilities/streamlining-change-approval/)。同行评审在开发过程中实时进行，对代码质量的把关比事后 CAB 更深入；自动化检测（单测、类型检查、安全扫描）能拦截大类错误，两者结合远胜于高管花 15 分钟浏览审批单。

CAB 的常见误区是被当成"拦错的最后一道关"来补救开发过程中的漏洞 [[5]](https://dora.dev/capabilities/streamlining-change-approval/)。在持续交付体系下，CAB 仍有价值，但角色应转为跨团队通知与依赖协调，而非把"不放行风险变更"当主要职责 [[5]](https://dora.dev/capabilities/streamlining-change-approval/)。

### 2.4 恶性循环的另一面：为什么有些团队还在用 CAB

不少团队采取重审批并非出于盲目，而是因为曾因快速发布引发多次大故障，出于自保提高了审批门槛。短期看，严审批降低了发布频率，事故频率似乎随之减少；但中期看，拉长的前置时间推高单次批量与风险，最终反而导致更多故障。

改变审批流程必须配套改造发布流程本身：简化审批的同时加强自动化与小批量，才能打破恶性循环。单纯撤掉 CAB 却继续发大包，频繁故障会立刻把审批逼回来；单纯拆成小批量却保留冗长审批，前置时间依然拉长，小批量的收益也发挥不出来。

### 2.5 推论：批量大小决定排查成本和回滚成本

一次发布里每多一项无关变更，出事时排查的决策树就翻倍，回滚也必须连带撤回已验证的改动。减小批量的两个直接收益是降低排查成本与降低回滚成本，两者省下的时间往往远超审批流程所能避免的损失。

具体来说，假设周发布打包了 10 个无关变更，第 5 个变更有 bug 时，排查需要测试、比对代码并运行回归用例来区分归因，耗时数小时；一旦决定回滚，其余 9 个已验证改动也被连带撤回。反之，每天发布 1 个变更，出问题时立刻知道是哪一个，回滚也干净利落。

![审批越重，批量越大，风险越高](assets/09-change-management/fig-03.svg)

环上任一点都能切断：减轻审批是一处，缩小每批变更也是一处。在 DORA 数据里，批量小、前置时间短、部署频繁总是与低失败率、快恢复相伴出现。

## 第 3 章 · 金丝雀：小范围、限时、跟对照组比

### 3.1 金丝雀的定义和原理

Google 将金丝雀发布（canary deployment）定义为对变更进行部分、有时间限制的部署，随后评估其表现 [[6]](https://sre.google/workbook/canarying-releases/)。接收变更的部分称金丝雀，其余部分称对照组 [[6]](https://sre.google/workbook/canarying-releases/)。

具体做法是先将新版本部署到 1% 或 5% 的用户，其余 95% 或 99% 继续运行旧版本。若新版本有缺陷，受影响面被限制在极小比例；同时因为对照组在线并行，随时可以横向对比两组指标。一旦金丝雀显著偏离对照组，就暂停并回滚，或通知工程师排查 [[6]](https://sre.google/workbook/canarying-releases/)。

### 3.2 爆炸半径的数学：小幅度大范围

假设服务 SLO 为 99.9%，30 天允许停机 43.2 分钟。5% 金丝雀人群遇到 20% 错误时，整体错误率为 5% × 20% + 95% × 0% = 1% [[6]](https://sre.google/workbook/canarying-releases/)。Google Workbook 的算例中金丝雀跑 30 分钟，坏金丝雀造成 1% × 30 分钟 = 0.3 个"全量分钟"，仅占 43.2 分钟预算的 0.7%；若直接全量推送坏版本 10 分钟，则消耗 10 个全量分钟（占预算 23%），风险高出 30 倍。

金丝雀规模越小，失败的预算代价越可控。

### 3.3 代表性：规模、时长和负载

金丝雀也不能过小或过短，其代表性要在规模、时长、流量量级、时段与评估指标间权衡 [[6]](https://sre.google/workbook/canarying-releases/)。性能缺陷往往只在高峰负载下暴露，低峰时段部署可能测不出来 [[6]](https://sre.google/workbook/canarying-releases/)。同时，时间本身是指标波动的最大来源之一，拿今天和昨天做前后对比通常不可靠 [[6]](https://sre.google/workbook/canarying-releases/)。

此外，同一时间只应运行一个金丝雀 [[6]](https://sre.google/workbook/canarying-releases/)，多个金丝雀并行会污染信号、增加系统状态追踪难度。

### 3.4 选择指标

金丝雀评估应选择直接反映用户体验的指标，而非噪声大的底层系统指标。HTTP 返回码（4xx、5xx）和响应延迟最能直接指示用户侧问题 [[6]](https://sre.google/workbook/canarying-releases/)；早期小范围阶段可辅以更细粒度的业务与错误日志指标。

### 3.5 样本量：用泊松近似计算

金丝雀需要运行多久才能检出小幅错误率上升？这取决于回归幅度与可承受风险，没有固定时长。

假设总流量 10,000 QPS，金丝雀承接 1%（100 QPS），基线错误率 0.1%（每秒期望 0.1 次错误，每分钟期望 6 次：100 × 60 × 0.1%）。错误数近似服从泊松分布，可用 z 值衡量统计显著性。

**场景 A：新版本错误率升至 0.5%，升高 5 倍**

- 1 分钟内，金丝雀收到 100 × 60 = 6,000 个请求
- 预期错误数（按基线 0.1%）：6,000 × 0.1% = 6 个
- 实际错误数（按新版本 0.5%）：6,000 × 0.5% = 30 个
- z 值计算（泊松近似，z = (观测 − 期望) / √期望）：
  - z = (30 − 6) / √6 = 24 / 2.45 ≈ 9.8

z = 9.8 对应的单侧 p 值约 6 × 10⁻²³，几乎不可能是随机波动，说明 1 分钟内即可高把握检出。这类严重缺陷（如新路由大面积返回 500）应立即回滚。

**场景 B：新版本错误率升至 0.2%，升高 2 倍**

这是更常见的情形：新代码导致部分请求变慢或偶发失败，而非全部报错。

- 1 分钟：预期 6，实际 12，z = (12 − 6) / √6 ≈ 2.4
- 10 分钟：预期 60，实际 120，z = (120 − 60) / √60 ≈ 7.7
- 30 分钟：预期 180，实际 360，z = (360 − 180) / √180 ≈ 13.4

1 分钟的 z = 2.4 在统计学上不够显著（通常要求 z > 3 或 z > 2.576），无法可靠区分真实回归与噪声；跑满 10 分钟后 z 升至 7.7 已相当显著，30 分钟达 13.4 则几乎无可置疑。

由此可得权衡：
- 跑 1 分钟只能检出严重回归（错误率升高 5 倍以上）。
- 跑 10 分钟能检出中等回归（升高 2 倍）。
- 跑 30 分钟能检出更细微的回归（升高 1.5 倍）。

示意数据汇总（1% 流量 100 QPS、基线 0.1%）：

| 新版本错误率 | 升高倍数 | 1 分钟 z 值 | 10 分钟 z 值 | 30 分钟 z 值 |
|---|---|---|---|---|
| 0.5% | 5 倍 | 9.8 | 31.0 | 53.7 |
| 0.2% | 2 倍 | 2.4 | 7.7 | 13.4 |

可见，小幅回归需要更长时间或更大流量才能检出，金丝雀时长应由目标最小可检回归决定。要保证检出"错误率翻倍"，1% 流量下至少需要 10 分钟；若金丝雀流量升至 5%，时长可相应缩短。

Workbook 的例子是 5% 人群跑 30 分钟 [[6]](https://sre.google/workbook/canarying-releases/)。5% 流量是 1% 的 5 倍样本，达到相同 z 值所需时间约为五分之一；因此 5% 配 30 分钟对"错误率翻倍"留有充足余量，可覆盖更细微回归与低峰期样本不足。

### 3.6 换成对照组比较，再按检验功效定时长

3.5 把基线 0.1% 当作已知常数，实际评估比较的是同期对照组，因为降级也可能同时发生在对照组上 [[6]](https://sre.google/workbook/canarying-releases/)。两组错误率比较使用合并比例的 z 检验 [[15]](https://www.itl.nist.gov/div898/handbook/prc/section3/prc33.htm)：

$$z = \frac{\hat{p}_1 - \hat{p}_2}{\sqrt{\hat{p}(1-\hat{p})\left(\frac{1}{n_1}+\frac{1}{n_2}\right)}}, \quad \hat{p} = \frac{x_1 + x_2}{n_1 + n_2}$$

$`\hat{p}_1`$、$`\hat{p}_2`$ 是金丝雀和对照组的错误率，$`n_1`$、$`n_2`$ 是两组请求数，$`x_1`$、$`x_2`$ 是两组错误数。代入场景 B（本文推算）：对照组承接其余 99%（每分钟 594,000 请求），1 分钟 z 为 2.43，与泊松近似 2.45 几乎一致，因为对照组极大、自身波动可忽略。若对照组只与金丝雀等大（每分钟 6,000 请求），两组波动叠加，1、10、30 分钟的 z 降至 1.42、4.48、7.75，达到相同 z 需要约 3 倍时长（z 随时长平方根增长，$`(2.45/1.42)^2 \approx 3.0`$）。

其次，表中的 z 是期望值，单次观测会在其附近波动约 1。按 z > 3 判定（单侧 p ≈ 0.00135），期望 z 为 2.45 时，单次 1 分钟观察越过阈值的概率仅约 29%（本文推算）。设定时长要问的是：回归真实发生时有多大把握检出，即检验功效（power）。检验比例偏离基线的最小样本量公式来自 NIST [[16]](https://www.itl.nist.gov/div898/handbook/prc/section2/prc242.htm)：

$$N \ge \left(\frac{z_{1-\alpha}\sqrt{p_0(1-p_0)} + z_{1-\beta}\sqrt{p_1(1-p_1)}}{\delta}\right)^2$$

$`p_0`$ 是基线错误率，$`p_1`$ 是目标检出错误率，$`\delta = p_1 - p_0`$；单侧 $`z_{1-\alpha}`$ 取 3，90% 功效对应 $`z_{1-\beta}`$ ≈ 1.28。代入本节参数（本文推算）：

| 要检出的错误率 | 最少请求数 | 1% 流量（100 QPS）需时 | 5% 流量（500 QPS）需时 |
|---|---|---|---|
| 0.5%（5 倍） | 2,144 | 0.4 分钟 | 0.1 分钟 |
| 0.2%（2 倍） | 23,127 | 3.9 分钟 | 0.8 分钟 |
| 0.15%（1.5 倍） | 83,425 | 13.9 分钟 | 2.8 分钟 |

这与 3.5 方向一致，下限更紧：按 90% 功效检出"错误率翻倍"，1% 流量跑 4 分钟即可，3.5 的 10 分钟多出的是余量。公式假设基线已知（大对照组情形）；对照组与金丝雀等大时需约 3 倍时长。若同时监控 m 个指标、各自按 α 判定，至少一个误报的概率为 $`1-(1-\alpha)^m`$，换算细节见 SRE-28。

### 3.7 金丝雀观察的常见陷阱

执行金丝雀要避开三个常见陷阱。

- **不能同时跑多个金丝雀**：同时推两个各占 5% 的变更，出问题时无法归因；并行推进看似提速，反而因定位困难拖慢整体节奏。
- **时段和流量模式必须有代表性**：不能在半夜低峰跑完金丝雀就全量推送，因为 O(n²) 算法或资源泄漏等性能缺陷往往在高负载下才触发超时。
- **不能用时间前后对比**：拿"前 10 分钟旧版本"和"后 10 分钟新版本"比较，会被时段间的用户行为、负载与网络波动混淆。金丝雀的价值正来自两个版本在同一时间并行运行。

### 3.8 推论：金丝雀的信号来自 SLI，判定规则来自燃烧率

金丝雀分析的输入是 SRE-02 定义的 SLI，判定规则来自 SRE-06 的燃烧率告警。小流量下的燃烧率要折算到全量影响来决策（见 3.2 的爆炸半径计算）：系统结合当前燃烧率、错误预算余额与金丝雀规模，估算全量发布将消耗多少预算，再决定自动回滚还是继续。

金丝雀的核心输入有三项：
1. 当前的 SLI 指标（来自 SRE-02）
2. 当前的错误预算余额
3. 金丝雀规模（百分比）与计划持续时间

![金丝雀越小越安全，但要更久才看得出小回归](assets/09-change-management/fig-04.svg)

表中"0.2%、1 分钟"一格 z 仅 2.4，正对应"1% 流量、1 分钟、错误率翻倍"难以检出的情形。金丝雀输出的是继续、暂停观察或回滚的决策，本质是在爆炸半径与检出速度之间取舍。

## 第 4 章 · 分阶段放量：一次只让一个故障域冒险

分阶段部署的目标是限制每一步变更的爆炸半径，使得故障发生时影响范围尽可能小、发现时间尽可能快。这个原则来自简单的数学事实：如果某个新版本有 bug 使错误率升至基线的 100 倍，部署到 1% 的流量上，整体错误率约为基线的 2 倍（0.01 × 100 + 0.99 × 1 = 1.99 倍，即增加约 1 倍）；部署到 100% 的流量上，整体错误率升至基线的 100 倍。预算和用户体验都能承受前者，不能承受后者。Amazon 的部署策略充分体现了这一原则。

Amazon 的单盒部署阶段里，单盒最多承载区域或可用区整体流量的 10% [[17]](https://aws.amazon.com/builders-library/automating-safe-hands-off-deployments/)。单盒指最小部署单元（如单台虚拟机、单个容器或小比例无服务器函数调用）；按不超过 10% 的上限，若一个可用区有 100 台机器，单盒只部署在其中 1 台（1% 流量），其余 99 台继续运行旧代码，两者并行运行 30 分钟或 1 小时 [[17]](https://aws.amazon.com/builders-library/automating-safe-hands-off-deployments/)。这个阶段称为 bake 时间，系统继续处理真实流量进行主动验证，因此新版本若存在严重性能问题或崩溃，会立即暴露出来。进入滚动部署阶段，每批次最多替换 33% 的机器，保持至少 66% 容量健康 [[17]](https://aws.amazon.com/builders-library/automating-safe-hands-off-deployments/)。即使新版本导致这 33% 的机器性能下降 50%，整体容量只下降 16.5%（0.33 × 0.5），系统仍能以 83.5% 的容量继续服务。

这些限制背后的核心原则是防止多个区域、多个可用区同时受负面影响 [[17]](https://aws.amazon.com/builders-library/automating-safe-hands-off-deployments/)，也就是按故障域分步，确保没有一步同时跨越多个故障域边界。

具体来说，一次分阶段部署通常按故障域层级从最小单元向外扩张。第一波只更新 1 台或 1 个容器（单盒），观察 30～60 分钟；第二波扩展到 1 个可用区；第三波扩展到 1 个地域（Region）；最后一波才是其余所有地域。每波之间要留出观察时间，运行合成测试（至少每分钟一次）对比预期健康指标 [[13]](https://aws.amazon.com/builders-library/going-faster-with-continuous-delivery/)，观察错误率、延迟和关键业务指标是否超出对照范围。只有当本波观察指标正常且积累足够样本（例如 Amazon 文中举例等待 3,000 个正面数据点且无负面数据点）才继续下一波 [[13]](https://aws.amazon.com/builders-library/going-faster-with-continuous-delivery/)。这里的"正面数据点"指成功的请求或完整合成测试，"负面数据点"指错误或异常；等 3,000 个成功请求通过，意味着新版本已在真实负载下验证了基本可靠性。

Google 的做法是根据服务的风险等级调整波次粒度和推进速度 [[3]](https://sre.google/sre-book/release-engineering/)。在开发或预发环境，可每小时构建一次、测试通过自动推送，无需人工干预 [[3]](https://sre.google/sre-book/release-engineering/)；对于大型面向用户的服务，从一个集群起步，再按指数级扩展（如 1 → 10 → 100 个集群）到所有集群 [[3]](https://sre.google/sre-book/release-engineering/)；在敏感基础设施上，则将部署延长至数天，跨不同地理区域的实例交错推送。

波次的划分必须与故障域边界对齐。如果一个波次跨越两个可用区，就失去了"一次只让一个故障域冒险"的隔离保护。假设新版本存在内存泄漏，在第二波扩展到某个可用区时才因长连接流量分布不均触发；如果该波次同时包含两个可用区，整体容量下降幅度翻倍，且恢复时一个可用区要回滚、另一个正常运行，不对称回滚操作极易出错或需要更复杂的切流逻辑。

在实际操作中，每一波都要事先写下部署清单和通过/失败的判定标准。以一个示意场景为例：服务在一个区域内的 3 个可用区各有 30 台机器，共 90 台，峰值 9,000 QPS，每台约 100 QPS。部署计划如下：

| 波次 | 累计机器数 | 累计流量占比 | Bake 时长 | 观察指标 | 继续条件 |
|---|---|---|---|---|---|
| 第 1 波（单盒） | 1 台 | 约 1.1% | 30 分钟 | 错误率、延迟 p99、资源用量 | 与旧版本对照，错误率不高于基线 1.5 倍 |
| 第 2 波（可用区 1） | 30 台 | 约 33% | 1 小时 | 同上，加整个可用区的 SLI | 同上，且 SLI 达标 |
| 第 3 波（可用区 2） | 60 台 | 约 67% | 1 小时 | 同上 | 同上 |
| 第 4 波（可用区 3） | 90 台 | 100% | 1 小时 | 同上 | 观察期内无告警 |

示意：单盒的流量占比远低于 Amazon 给单盒定的上限（最多承载区域或可用区总流量的 10%） [[17]](https://aws.amazon.com/builders-library/automating-safe-hands-off-deployments/)；后面每一波正好对齐一个可用区，坏版本最多拖垮一个可用区，剩下两个仍在旧版本上。代价是仅四波观察等待就要 3.5 小时（加上每波部署操作耗时往往超过 4 小时），这是用时间换爆炸半径。

![分阶段放量：一次只让一个故障域冒险](assets/09-change-management/fig-05.svg)

这个流程体现了"每波之间留 bake 时间、合成测试每分钟一次、对照指标、满足继续条件才推下一波"的原则。成熟团队会把这些阈值写进配置文件，由部署系统自动判定，人工仅在异常时介入。

如何设定波次大小是实践中的常见难点：波次太小会把发布周期拉得过长（如每波 0.1% 需 100 波），太大又会扩大影响面。公开资料有两个锚点：Amazon 单盒最多承载 10% 流量，单盒与旧代码并行运行 30 分钟或 1 小时再继续 [[17]](https://aws.amazon.com/builders-library/automating-safe-hands-off-deployments/)。在这两个锚点间可按服务关键度与级联风险调整：直接面向用户或作为公共基础库的服务用更小首波、更长 bake；独立后台任务可用更大波次。缺乏历史数据时，先用保守策略跑一次，记录每波实际耗时和问题发现率再逐步优化。

每一波都卡在一个故障域边界上，坏版本最多拖垮一个故障域。波次一多，每一波的"继续还是回滚"就不能全靠人盯，要交给机器判断。

## 第 5 章 · 让机器判断继续还是回滚

有了明确的评估指标和阈值，自动化判定就成为可能。在每一波观察期间，系统持续对比金丝雀与对照组指标；若差异超出预设阈值（如错误率相对提升 50% 以上），立即暂停并回滚，不等人工确认。这省掉了人从看曲线到拿主意的时间：评估周期一结束，系统就给出结论。

机制上，自动判定解决两个问题。第一是检测：持续对照金丝雀与稳定版本的指标，排除时间波动干扰（如流量自然起伏）。第二是响应：一旦检出异常，立即暂停当前波次、回滚新版本或切走流量。如果回滚本身要花 30 分钟才能生效，自动判定就没有意义。

Facebook 的配置发布流水线体现了这种递进自动化。配置每天变更数千次，16% 的事故与配置管理有关；为防止配置错误，他们建了五道防线：配置校验器检查不变性、配置程序和生成 JSON 代码的审查、手工测试、自动集成测试，以及最后的自动金丝雀 [[11]](https://sigops.org/s/conferences/sosp/2015/current/2015-Monterey/printable/008-tang.pdf)。自动金丝雀分阶段把配置推向生产，实时监控系统健康并在出问题时自动回滚 [[11]](https://sigops.org/s/conferences/sosp/2015/current/2015-Monterey/printable/008-tang.pdf)。前面防线快速拦截大部分低级错误，最后一道防线兜住漏网之鱼。

Microsoft 的 Gandalf 系统专门用来拦截有问题的发布，能在坏发布造成大范围中断前将其拦住 [[18]](https://www.usenix.org/system/files/nsdi20-paper-li.pdf)。公开数据显示，Gandalf 在数据面发布上达到 92.4% 精确率和 100% 召回率，早期拦下 155 次严重故障；在控制面发布上达到 94.9% 精确率和 99.8% 召回率 [[18]](https://www.usenix.org/system/files/nsdi20-paper-li.pdf)。精确率衡量判定坏发布的准确性（1 − 误报率），召回率衡量捕获坏发布的全面性（1 − 漏报率）。数据面 100% 召回意味着没有漏掉严重故障，7.6% 的误判停止经人工审查后通常可继续放行；这种取舍帮助 Azure 接近 99.999% 的可用性目标 [[18]](https://www.usenix.org/system/files/nsdi20-paper-li.pdf)。

![自动判定能拦住大多数坏发布：Gandalf 的公开数字](assets/09-change-management/fig-06.svg)

Kubernetes 的 Deployment 资源把分阶段发布封装在控制器里。用户声明期望状态（如新镜像与副本数），控制器按受控速率推进迁移 [[19]](https://kubernetes.io/docs/concepts/workloads/controllers/deployment/)。速率由两个参数控制：maxSurge 限制最多超配多少 Pod（允许临时超配加速部署），maxUnavailable 限制最多多少 Pod 可不可用（保底最小容量） [[19]](https://kubernetes.io/docs/concepts/workloads/controllers/deployment/)。默认配置最多允许 25% 不可用，保证至少 75% 期望 Pod 可用，与 Amazon 的 33% 滚动批次给出不同权衡 [[19]](https://kubernetes.io/docs/concepts/workloads/controllers/deployment/)。progressDeadlineSeconds 默认 600 秒（10 分钟），超时未进展时控制器写入 Progressing=False、reason=ProgressDeadlineExceeded，防止新镜像因内存溢出反复重启导致部署卡死 [[19]](https://kubernetes.io/docs/concepts/workloads/controllers/deployment/)。更新途中可随时暂停、恢复，或在必要时回滚到上一个稳定 ReplicaSet [[19]](https://kubernetes.io/docs/concepts/workloads/controllers/deployment/)。

```yaml
apiVersion: apps/v1
kind: Deployment
metadata:
  name: frontend
spec:
  replicas: 10
  strategy:
    type: RollingUpdate
    rollingUpdate:
      maxSurge: 2
      maxUnavailable: 1
  progressDeadlineSeconds: 600
  revisionHistoryLimit: 3
  selector:
    matchLabels:
      app: frontend
  template:
    metadata:
      labels:
        app: frontend
    spec:
      containers:
      - name: frontend
        image: myrepo/frontend:v2
        ports:
        - containerPort: 8080
```

字段以官方文档为准。示意中 maxSurge=2 允许临时扩到 12 个 Pod，以便在旧 Pod 继续服务时先拉起新 Pod 加速灰度；maxUnavailable=1 保证全程至少 9 个 Pod 可用。progressDeadlineSeconds=600 给出 10 分钟推进窗口，超时后 Kubernetes 会写入失败状态条件，但 Deployment 控制器本身不会停止重试，暂停或回滚需由上层编排器或人工决定。revisionHistoryLimit=3 保留最近 3 个 ReplicaSet，回滚时直接切回旧模板而无需重拉镜像；设得太小历史丢失快，太大则会增加 etcd 存储负担。

渐进式交付工具进一步把指标判定纳入自动化。Argo Rollouts 是声明式渐进式交付控制器，支持金丝雀与蓝绿部署，先把新版本暴露给部分用户，验证通过后再逐步替代旧版本 [[20]](https://argoproj.github.io/argo-rollouts/concepts/)；Flagger 则通过逐步切流、测量指标和运行一致性测试来自动化 Kubernetes 发布 [[21]](https://docs.flagger.app/)。

以 Argo Rollouts 为例，每个 step 可定义流量权重、观察时长和分析模板，系统自动按步推进：

```yaml
apiVersion: argoproj.io/v1alpha1
kind: Rollout
metadata:
  name: example-rollout
spec:
  replicas: 10
  strategy:
    canary:
      steps:
      - setWeight: 10
      - pause:
          duration: 5m
      - analysis:
          templates:
          - templateName: check-error-rate
      - setWeight: 50
      - pause:
          duration: 5m
      - analysis:
          templates:
          - templateName: check-error-rate
      - setWeight: 100
  selector:
    matchLabels:
      app: example
  template:
    metadata:
      labels:
        app: example
    spec:
      containers:
      - name: example
        image: myrepo/example:v2
```

字段以官方文档为准。该 Rollout 定义了三步推进：10% 流量观察 5 分钟、50% 观察 5 分钟，最后推至 100%，每步由 analysis 模板决定继续或回滚。

自动判定的输入来自 SRE-02 的 SLI 和 SRE-06 的燃烧率规则。金丝雀分析与线上告警必须复用同一套录制规则（同一套 PromQL 和聚合口径），避免金丝雀按请求数算正常、线上告警按时间窗立刻触发的口径冲突。

自动判定同样存在局限。Gandalf 数据面 92.4% 精确率意味着 7.6% 停止判定属于误判、需人工复核放行；控制面 99.8% 召回率对应 1,200 余次区域部署中有 2 起真实问题漏报（论文注明原因为日志不完整，以及故障组件抛出泛化超时异常而非具体错误） [[18]](https://www.usenix.org/system/files/nsdi20-paper-li.pdf)。此外，不在常规指标上显露的逻辑缺陷也可能逃过检查。再加上从新 Pod 启动、收集足够样本到触发回滚的响应延迟（示意几分钟到十几分钟），自动判定只是真实流量下的额外防线，不能替代上线前测试，且必须配套快速回滚链路才能收窄受损窗口。

## 第 6 章 · 回滚要在写代码时就保证

能否安全回滚取决于协议设计，而不是部署流程有多完善。最常见的回滚失败原因是协议变更，例如数据序列化格式从 XML 改为 JSON，或通信协议改变 [[7]](https://aws.amazon.com/builders-library/ensuring-rollback-safety-during-deployments/)。如果新版本只写新格式而旧版本只读旧格式，回滚后旧版本无法解析新数据，系统就会报错或卡死。向后兼容指软件能够安全回滚而不引发错误、不中断前一版本提供的功能 [[7]](https://aws.amazon.com/builders-library/ensuring-rollback-safety-during-deployments/)，这必须在写代码阶段就考虑进去。

两阶段部署专门用来处理协议变更 [[7]](https://aws.amazon.com/builders-library/ensuring-rollback-safety-during-deployments/)。第一阶段叫"准备"（Prepare）：新版本全量部署后同时兼容读取新旧格式，但依然只写旧格式；此时若出问题可直接退回旧版本。等待足够长的 bake 周期（通常数天）确认不再需要退回 Prepare 之前版本后 [[7]](https://aws.amazon.com/builders-library/ensuring-rollback-safety-during-deployments/)，进入第二阶段"激活"（Activate）：切换为写新格式。由于全网节点已具备同时读新旧格式的能力，第二阶段若需回滚可安全退回第一阶段版本（但不能越过第一阶段退回最初只读旧格式的版本）。

![两阶段部署：先能读，再开始写](assets/09-change-management/fig-07.svg)

任意阶段出问题都可回退到上一阶段且不丢失既有功能，背后体现了一条通用原则：变更的反向操作应与变更本身同等优先级。开发时若只验证"怎么升级"而忽略"怎么降级"，结果就是升级顺畅、回滚卡死。

数据库 schema 变更同理。假设把 user 表的 varchar 字段 `user_type` 改为 int 编码列 `user_type_id`：

| 步骤 | 操作 | 代码状态 | 应用版本 | 说明 |
|---|---|---|---|---|
| 0 | 现状 | 读写 varchar 字段 `user_type` | v1 | 旧版本应用 v1 运行，`user_type` 存"admin"、"user" 等文本 |
| 1 | 加列 + 迁移 | 加新列 `user_type_id` int，迁移脚本初始化新列值；应用代码读新旧两列，写旧列 | v2a | v1 和 v2a 可并行。迁移脚本一次性把旧列数据转换到新列（admin → 1, user → 2）。v2a 新建记录时仍写旧列，回滚到 v1 无影响 |
| 1+ | Bake | v2a 运行，新建或修改记录时观察新旧列是否一致 | v2a | 运行 1 天，观察错误率正常。迁移脚本补齐任何遗漏的历史数据 |
| 2 | 切写 | 应用代码改为读新旧两列，写新列 | v2b | v2a 能读 v2b 写的新列（读旧列 → 对比 v2b 也写的新列）。从这一刻起新建或修改的记录都在新列，旧列保留但不再更新 |
| 2+ | Bake | v2b 运行，新旧列都存在，但只新列在实时更新 | v2b | 运行 3 天。如果需要回滚，只能回退到能读新列的 v2a；不能直接回滚到只读旧列的 v1，否则切写期间新建或更新的数据将不可见 |
| 3 | 删旧列 | 应用代码改为只读写新列；删旧列（如果业务逻辑允许）| v3 | 清理完成。旧列不再需要 |

每一步都是独立可回滚的发布。第 1 步出错只需回滚到 v1，新列留在库里成为不被读写的冷列，不影响业务；第 2 步出错回滚到 v2a，v2a 仍能读新列并继续更新旧列，业务不中断。反面做法是在第 2 步一次改列名、改读写逻辑并删旧列，一旦出缺陷，回滚后旧版本找不到旧列也读不懂新列，系统无法工作，恢复只能靠现场硬修。

验证向后兼容的方法叫升级-降级测试 [[7]](https://aws.amazon.com/builders-library/ensuring-rollback-safety-during-deployments/)。在与生产相似的测试环境中分三阶段执行：先部分部署新版本，新旧混跑验证数据一致；再全量升级继续运行；最后部分或全量回滚至旧版本验证不崩溃。任何阶段报错或数据不一致，就说明协议变更没有做好，必须回到代码阶段修改；这个测试比预生产阶段发现问题成本低得多。

因此回滚必须在设计阶段就考虑，而非部署后应急。每次改数据格式、API 签名或数据库 schema，都要问一句"旧版本能读这个新数据并继续工作吗"；若不能，就加中间层或走两阶段部署。回滚失败的故障往往最难处理，因为退路被堵死后只能仓促向前热修。

向后兼容还有两个常被忽略的边界：缓存和异步操作。若新版本修改了缓存 JSON 结构（如把 `{"user_id": 123}` 改成 `{"uid": 123}`），应用代码虽能兼容两种格式，但首次读到缓存里残留的旧数据时仍会解析失败，应在键名中引入版本前缀（如 `cache_v2_key` 替代 `cache_key`）强制隔离旧缓存。消息队列里积压的旧格式消息同样需要新消费者兼容，否则支付订单等关键路径可能被重复处理或丢失。此外，在两阶段部署的切写阶段运行几天后，新数据已全部写入新列；升级-降级测试必须明确标定"允许回滚的最早版本"（如只能退回 v2a，不能退回 v1），并在 v2a 上充分验证优先读新列、空值回退旧列的兼容路径。

代码做到可回滚之后，还可以更进一步，把"部署"和"发布"拆开。

## 第 7 章 · 功能开关：把"部署"和"发布"分开

功能开关是一组让团队快速且安全交付新功能的模式 [[22]](https://martinfowler.com/articles/feature-toggles.html)，核心在于将二进制部署（代码上线）与发布（用户可见）解耦，使已上线代码可以暂时对用户隐藏。没有开关时，尚未完成的功能要么阻塞同批已完成的改动上线，要么滞留在长期分支里不断积累合并冲突。

最常见的是发布开关（Release Toggle），它把未完成且未充分测试的代码路径作为隐藏代码随干线部署到生产，待功能就绪后再逐步或一次性开启 [[22]](https://martinfowler.com/articles/feature-toggles.html)。发布开关属于临时机制，通常不应保留超过一两周，而产品级开关（如高级功能切换）可能需要保留更长时间 [[22]](https://martinfowler.com/articles/feature-toggles.html)。

从发布到运维，常见开关还有三类：实验开关用于 A/B 测试，让一部分用户走新路径、另一部分走旧路径，按指标决定是否全量推出；运维开关用于线上快速止损，如关闭高耗能子功能释放容量或临时绕过缺陷路径；权限开关面向内部员工、VIP 客户或测试账户定向开放新功能。它们都改变代码执行路径，但生命周期与治理要求各不相同。

![功能开关的四种用途，寿命不同](assets/09-change-management/fig-08.svg)

寿命越长的开关越要有负责人和到期日，否则会变成没人敢删的历史分支。每增加一个开关，理论状态组合就翻倍（2^n），代码条件分支与测试覆盖成本随之上升；因此要限制开关数量、借助配置管理工具约束复杂度，并定期（如按月或按季）清理已完成上线或回滚的开关 [[22]](https://martinfowler.com/articles/feature-toggles.html)，避免残留开关在后续故障中增加排查干扰。

金丝雀发布与权限开关用途不同：金丝雀把新特性随机暴露给小比例样本，依赖时间维度与对照组统计评估风险；权限开关面向特定人群提供定向功能，不承担对照组评估职责 [[22]](https://martinfowler.com/articles/feature-toggles.html)。

Google Cloud 2025 年 6 月 12 日的全球事故直观体现了开关保护的价值。约 10:45 PDT，一条策略变更写入 Service Control 使用的 Spanner 表，引发全球多产品故障：新代码路径遇到策略空白字段触发空指针异常，导致 Service Control 二进制在全球范围内崩溃 [[10]](https://status.cloud.google.com/incidents/ow5i3PPK96RduMcb1SsW)。根因有两点：变更缺少空值检查（null check），且没有功能开关保护，导致缺陷路径直接生效 [[10]](https://status.cloud.google.com/incidents/ow5i3PPK96RduMcb1SsW)。

事故开始 10 分钟内定位根因并启动红按钮（red-button），约 25 分钟具备推送条件、40 分钟内完成推送；但由于 Service Control 任务重启缺少随机指数退避，大量实例同时请求依赖引发惊群效应、拖慢了恢复 [[10]](https://status.cloud.google.com/incidents/ow5i3PPK96RduMcb1SsW)。Google Cloud 随后承诺：关键二进制的所有变更都必须有功能开关保护且默认关闭 [[10]](https://status.cloud.google.com/incidents/ow5i3PPK96RduMcb1SsW)。

翻开关本身属于配置变更，也应分阶段放量：先对 1% 用户开启并观察错误率，5 分钟后扩到 10%，再逐步推至 100%。同时要认清开关的边界：若新旧代码紧密耦合（如共享同一把互斥锁或内存池），仅靠 if 判断无法隔离故障，必须从代码层面拆分；如果长期不清理旧开关，几百个僵尸分支会演变成沉重的技术债（建议发布开关两周内、实验开关结束后一周内清理）。

红按钮（kill switch）是专用于紧急止血的运维开关，呼应 SRE-07 "先止损再排查"的原则。红按钮必须事先建好并演练过（确认能快速下发且关闭后系统真正恢复），本身不能依赖可能随主系统一同故障的配置中心，且值班工程师应具备直接触发权限而无需等待审批，以免延误恢复。

功能开关把发布转化为可随时撤回的配置改动；但配置本身也是变更，而且传播速度远快于二进制。

## 第 8 章 · 配置和数据推送是变更，而且更快

配置变更和二进制推送一样是生产变更，但往往传播更快、波及面更广。Facebook 每天发生数千次配置修改，2014 年在线修改配置的工程师人数多于修改前端产品代码的人数，三个月高影响事故统计中 16% 与配置管理相关 [[11]](https://sigops.org/s/conferences/sosp/2015/current/2015-Monterey/printable/008-tang.pdf)。原因不难理解：配置可以快速修改，不需要编译、构建和完整回归，因此每天都产生数千次引入配置错误的机会。这一 16% 的数据来自已经建成五道防线的组织；防线更少的团队，配置事故占比只会更高（推断）。

配置推送的威胁常被低估，原因有三：第一，绕过了构建、测试和审批环节，看起来风险更小；第二，改动发生在二进制稳定的系统上，带来虚假安全感；第三，全网传播只需几秒到几分钟，快到人工反应不过来。下面四起全球性事故都源于"二进制有灰度，数据没有"的不对称：

- **Cloudflare 2019-07-02**：13:37 UTC 测试通过，13:42 UTC TeamCity 自动开始部署一项跨站脚本（XSS）检测 WAF 规则小改动 [[8]](https://blog.cloudflare.com/details-of-the-cloudflare-outage-on-july-2-2019/)。其中一条正则表达式触发严重回溯（excessive backtracking），使全球节点 CPU 飙升至接近 100% [[8]](https://blog.cloudflare.com/details-of-the-cloudflare-outage-on-july-2-2019/)。该规则通过 Quicksilver 分布式 KV 存储全球同步下发，未经分阶段推送，几秒内即传遍全网 [[8]](https://blog.cloudflare.com/details-of-the-cloudflare-outage-on-july-2-2019/)。
- **Cloudflare 2025-11-18**：11:20 UTC 起，Cloudflare 网络大面积无法投递核心流量 [[9]](https://blog.cloudflare.com/18-november-2025-outage/)。根因是数据库权限变更导致 Bot Management 特征文件输出重复条目、体积翻倍、超出读取方上限并传播到全网所有机器 [[9]](https://blog.cloudflare.com/18-november-2025-outage/)。文件由 ClickHouse 集群每 5 分钟生成一次，灰度升级权限期间部分节点已应用新权限、部分仍在旧权限，新旧节点交替产出好坏文件，导致系统反复恢复又失败，起初被误判为超大规模 DDoS 攻击 [[9]](https://blog.cloudflare.com/18-november-2025-outage/)。14:30 核心流量基本恢复，17:06 全部恢复，历时 5 小时 46 分钟；后续改进包括像对待外部用户输入一样加固内部生成配置的摄入校验，并增加更多全局关停开关 [[9]](https://blog.cloudflare.com/18-november-2025-outage/)。
- **CrowdStrike 2024-07-19**：04:09 UTC 推送 Windows 传感器内容配置更新，用于采集新型威胁遥测数据；内容校验器缺陷让两个模板实例之一携带问题数据通过校验 [[23]](https://www.crowdstrike.com/en-us/blog/falcon-content-update-preliminary-post-incident-report/)。根据 PIR，团队基于 2024-03-05 模板测试、对校验器的信任及过往成功记录，将实例未经分阶段直接推送生产；更新于 05:27 UTC 回滚，从推送算起 78 分钟 [[23]](https://www.crowdstrike.com/en-us/blog/falcon-content-update-preliminary-post-incident-report/)。事后改进包括快速响应内容改为先金丝雀再分阶段发布，并允许客户细粒度选择部署时机与范围 [[23]](https://www.crowdstrike.com/en-us/blog/falcon-content-update-preliminary-post-incident-report/)。
- **Google Cloud 2025-06-12**：配额管理依赖全球配额元数据，这类数据因全局性在数秒内复制到全球 [[10]](https://status.cloud.google.com/incidents/ow5i3PPK96RduMcb1SsW)，一条策略变更迅速触发全网 Service Control 崩溃；若采用分阶段推送，问题可能在少数地域即被拦截，而非全球同步受影响。

这四起事故涉及 WAF 规则、特征文件、内容配置与配额元数据，共同脆弱点在于凡是被大量机器读取的内部配置都被当作"可靠输入"直接广播全网，绕过了读取方校验、分阶段下发与一键回退。

![二进制有灰度，数据没有：三起全局事故](assets/09-change-management/fig-09.svg)

Cloudflare 每 5 分钟生成并同步全网、Google Cloud 数秒复制到全球、CrowdStrike 未经分阶段直接推生产，正是数据推送需要同等防护的原因。改进逻辑借鉴二进制部署，落到三点：

- **第一，读取方加校验和上限处理**：内部生成的配置也要像外部用户输入一样严格校验，包括文件大小上限（体积异常翻倍立即告警拒绝）、格式解析校验（JSON 失败或字段缺失即拒收）和关键字段枚举边界检查，用极低成本在读取入口挡住坏配置。
- **第二，分阶段下发**：配置文件同样先推 1% 机器对照观察错误率，5 分钟后扩到 10% 再逐步放量；支付参数或安全策略等关键配置甚至先推单机观察 1 小时确认稳定再继续。
- **第三，一键退回上一版本**：每次配置推送都记录版本与变更日志，配置存储保留最近 N 个历史版本，出问题时秒级激活上一已知良好版本，不必等待下次推送。

给配置和数据加上校验、灰度和一键回退，推送会从秒级变成分钟级甚至更慢，换来的是单个坏文件只影响一小部分机器。相比之下，冻结和审批只是让变更更少、更慢。


## 第 9 章 · 冻结和审批：只是减速

当错误预算耗尽时，常见做法是暂停新版本发布以稳定系统并重建预算 [[24]](https://sre.google/sre-book/embracing-risk/)。若服务在前 4 周内耗尽错误预算，停止所有非 P0 问题或安全修复以外的变更和发布，直到服务回到 SLO 内 [[25]](https://sre.google/workbook/error-budget-policy/)。这种有条件的冻结在 SRE-02 第 8 章已详述，这里只讲它作为错误预算反馈刹车的角色。

冻结的逻辑很直接：可靠性达不到承诺，就减少变更数量降低故障机率，直到恢复 [[24]](https://sre.google/sre-book/embracing-risk/)。但冻结也有副作用：解除时积压变更一股脑发出来，这个时间窗口的批量变大，单次发布的风险也随之放大。

节假日或大促期间冻结同样常见，逻辑是这些时期系统负载高、故障影响大，不适合做变更。但公开对照数据很少，本书在查阅过程中没找到有说服力的一手统计（如"实施冻结的企业事故率比不冻结的低多少"），因此这里只讲机制而不编数字。从机制看，冻结确实减少了窗口内的变更次数，降低了这段时间的故障率；但把变更延迟到解冻后一起发，会导致那一波的批量变大，按第 2 章 DORA 的结论，大批量会拉长前置时间并增加每次发布的失败率。划不划算取决于系统的流量波形、变更频率和故障恢复时间。

如果决定了要冻结，应配套明确规则，把冻结从"一律不动"的黑名单转为"哪些可以动"的白名单，方便协调执行。规则需要提前写明三项内容：冻结期间仍允许的变更类型（如只允许 P0 问题修复、安全补丁、严重 bug 修复）及各自审批路径（如 P0 需值班经理和两名工程师同意）；解冻后的分批计划（如解冻后 24 小时内分三批推送积压变更，每批间隔 8 小时，留出系统恢复和监控窗口）；以及半夜收到紧急 bug 修复时的授权流程。清晰的规则减少了临场拍板成本，让值班工程师在压力下有章可循，不必依赖某一个人的临时判断。

传统做法是由团队外的变更咨询委员会（CAB）或高级经理审批变更，初衷是引入不受项目压力影响的客观视角 [[5]](https://dora.dev/capabilities/streamlining-change-approval/)。但 DORA 2019 报告发现，变更审批最好通过开发过程中的同行评审加自动化检测来实现 [[5]](https://dora.dev/capabilities/streamlining-change-approval/)：同行评审发生在代码刚写出来的时刻，评审人对上下文最清楚；同行评审随每次提交持续进行，无需等待一周一次的 CAB 会议；代码仓库的自动化检测在提交前后就已跑完，不用额外排队。这些特点合起来就是更短的前置时间和更小的批量。依赖集中 CAB 拦错会陷入"加重审批 → 前置时间变长 → 开发者攒变更等窗口 → 每批变更变多 → 故障增多 → 继续加重审批"的恶性循环 [[5]](https://dora.dev/capabilities/streamlining-change-approval/)。在持续交付模式下，CAB 仍有作用，但角色转为促进跨团队通知与协调的信息中枢（如通知上下游值班工程师、协调高风险数据库迁移的测试与回滚计划），不再是阻塞守门人 [[5]](https://dora.dev/capabilities/streamlining-change-approval/)。

实际上，把"谁批准"换成"满足什么条件可以自动放行"更有效也更可靠：测试通过了吗（自动化检测）、金丝雀指标正常吗（自动化对比）、错误预算还有余额吗（自动化查询）、现在是否在冻结窗口（自动化时间检查），这些都能写成自动规则由系统判定。唯一需要人工评审的是规则本身的制定，规则由团队设计、SRE 审核并达成一致后生效。一旦规则生效，日常发布按统一标准自动校验，兼具一致性、速度和可审计性。

冻结必须配齐触发条件和退出条件。触发条件是错误预算耗尽，可靠性确实不够时降低变更速率才有道理；仅仅因为负载高就冻结，是在用减速代替容量规划和过载保护。冻结期间修复用户不可用问题和安全补丁照常上，非关键改动延后；退出条件写成预算恢复到多少，具体数字由团队事先定好。冻结和审批只能减速，降低风险靠的仍是前面几章的分阶段、自动判定和回滚机制。

## 第 10 章 · 每次变更留一行记录：事故时先查最近改了什么

DORA 提出了三个变更度量指标：变更失败率（部署后需立即干预的部署占比）、失败部署恢复时间，以及部署返工率（生产事故导致的计划外部署占比） [[12]](https://dora.dev/guides/dora-metrics/)。它们共同指向同一个问题：如何界定一次坏变更并在事故时快速定位它。

事故时第一个问题是"最近改了什么"，答案直接决定回滚、热修还是关开关。这要求每次变更都留下一条声明式记录，描述改动内容、放量方式与止损手段，以下字段是事故时最先核对的：

| 字段 | 含义 | 事故时的用处 |
|---|---|---|
| 变更 ID | 唯一标识符（如 MR 编号或发布 ID） | 快速定位变更 |
| 变更类型 | 二进制 / 配置 / 数据 / 基础设施 | 判断应回滚还是回切 |
| 作者、评审人 | 执行变更的工程师和批准人 | 升级时找人 |
| 影响范围 | 故障域（进程、主机、机架、可用区、区域）和占比 | 推测爆炸半径 |
| 变更时间戳 | 何时开始部署 | 时间线关联 |
| 放量计划 | 分几批、每批多少百分比、间隔多久 | 推测当前还有多少节点未受影响 |
| 金丝雀条件 | 对照组、监控指标、看多久才继续 | 判断金丝雀是否仍在运行 |
| 回滚方法 | 命令或流程（一键回滚或两阶段准备） | 执行止损 |
| 功能开关名 | 如有控制此变更的开关 | 快速翻开关 |
| 关联告警规则 | 金丝雀和灾难告警规则 ID | 知道告警何时触发 |

示意计算：某服务单月部署 200 次，其中 6 次需立即回滚或热修，变更失败率 = 6 / 200 = 3%；6 次失败平均恢复用时 15 分钟；由失败部署引发的计划外补丁计入部署返工率。

这些指标用于反馈学习，而非绩效评分：某类变更（如配置推送）失败率偏高，就补强校验与分阶段；某故障域频出问题，就排查金丝雀代表性；结合 SRE-02 的错误预算，还能用数据支撑稳定性投入优先级。

实践中，一条完整的变更记录要答清六个问题：这次改动涉及哪些组件、影响哪些用户或请求、旧版本能否直接回滚还是需要两阶段、有没有功能开关作为 kill switch、多久能验证成功，以及出问题时谁拍板回滚。

完整的变更记录同时服务于自动化系统与事后复盘。Kubernetes Deployment、Facebook 配置流水线、Microsoft Gandalf 等下游系统都会直接读取记录中的风险等级、监控指标与波次参数做自动决策，这是给机器的输入，而非仅给人看的日志。变更记录还应关联 changelog、release notes 以及配置版本号、校验和与上一版本回退方式，即使数小时后才暴露延迟副作用，也能准确溯源。事后复盘时拉出近 7 天变更，剖析金丝雀设置与开关覆盖情况，即可把"核心链路变更必须带开关"等教训固化进流水线规则。

落地变更记录要避开四个常见坑：第一，不要做成繁琐表格迫使工程师敷衍填写，应只保留核心八项必填并对重复配置推送使用模板自动填充；第二，记录必须直接集成到部署系统自动生成，不依赖易过时的手工文档；第三，支持按系统、时间、作者、变更类型快速过滤查询，事故时能迅速定位；第四，定期抽查完整性，紧急 hotfix 等旁路发布必须事后补齐记录。统计时按服务、按变更类型拆分，配置推送与二进制发布不合并。

## 第 11 章 · 反模式与边界

在应用本篇原则时，常见误区如下：

| 现象 | 为什么错 | 改法 |
|---|---|---|
| 大批量发布（一次改多件事） | 版本间变化大、难排障、难回滚，单个缺陷的影响范围也大 [[3]](https://sre.google/sre-book/release-engineering/)[[5]](https://dora.dev/capabilities/streamlining-change-approval/) | 拆成小的独立变更，每次发布前 MR 评审都只改一件事 |
| 金丝雀只看前后对比（无对照组） | 时间是指标变化的最大来源，前后对比无法判断降级是变更引起还是自然发生 [[6]](https://sre.google/workbook/canarying-releases/) | 金丝雀和对照组在同一时间段运行，数据来自同一天 |
| 在低峰发布验证新版本 | 性能缺陷多在高负载下出现，非高峰发布会触发不了 [[6]](https://sre.google/workbook/canarying-releases/) | 金丝雀的流量规模和时段要有代表性，最好跑一个完整的日周期 |
| 同时跑多个金丝雀 | 多个变更导致信号污染和系统状态追踪困难，难以判断是哪个变更出问题 [[6]](https://sre.google/workbook/canarying-releases/) | 同一时间只跑一个金丝雀 |
| 分阶段放量的波次跨故障域边界 | 失去了"一次只让一个故障域冒险"的隔离效果，一波失败会影响多个故障域 | 波次边界要对齐故障域：单盒 → 单可用区 → 单区域 → 其余（见第 4 章） |
| 改协议而不分两阶段部署 | 旧版本无法解析新协议的数据，直接导致回滚失败 [[7]](https://aws.amazon.com/builders-library/ensuring-rollback-safety-during-deployments/) | 两阶段部署：先准备（能读新格式），再激活（开始写新格式），中间 bake [[7]](https://aws.amazon.com/builders-library/ensuring-rollback-safety-during-deployments/) |
| 配置和数据直接全量推送无分阶段 | 推送速度比二进制快，坏配置能在分钟级扩散全网，单个错误的爆炸半径等于全网 | 配置和数据推送也要走分阶段流程，每一步配套监控、自动判定、能秒级回滚 |
| 功能开关永不清理 | 开关积累会导致代码复杂度爆炸，测试覆盖率下降，新人难理解执行路径 [[22]](https://martinfowler.com/articles/feature-toggles.html) | 发布开关一两周内必须清理，不再需要的权限开关也要归档和删除 |
| 依赖集中 CAB（变更审批委员会）拦错 | CAB 本身不能保证质量，倒会制造流程瓶颈、拉长前置时间、增大批量 [[5]](https://dora.dev/capabilities/streamlining-change-approval/) | 用同行评审 + 自动化检测（单测、集成测试、SAST）代替 CAB，CAB 转为跨团队协调角色 [[5]](https://dora.dev/capabilities/streamlining-change-approval/) |

这些做法也有适用边界：

- **按拓扑裁剪波次**：单机房、单机器服务不必照搬 Amazon 的五层波次设计，按实际拓扑简化为三层即可。但金丝雀本身仍要具备代表性：规模、时长、流量量级和时段都要贴近实际生产情况；若整个服务只跑在一个小集群里，也应从集群内部划出一小部分起步。
- **金丝雀覆盖不到全量或特定数据缺陷**：只在所有区域同时在线时才触发的一致性缺陷、或只命中特定用户 ID 范围的算法错误，无法靠小比例金丝雀检出，需要升级-降级测试、集成测试或灰度数据补齐。样本若在地域、业务类型或使用时段上与整体存在偏差，也会漏检问题。
- **自动判定总有误报和漏报**：即便如 Gandalf 在数据面做到 92.4% 精确率和 100% 召回率，仍有 7.6% 的停止判定属于误报、需人工复核后放行；控制面 99.8% 召回率对应 1,200 余次部署漏报 2 起，因此自动回滚之外仍需下游告警、人工备用保障以及事后规则迭代。
- **把防护建在系统层而非仅靠流程**：冻结、CAB 以及在 MR 里手写"风险/回滚/测试"检查清单，本质上是用流程提醒和协调，只能减速而不能拦截坏发布。真正的拦截应建在发布流水线里：强制要求配置金丝雀、指标定义与自动回滚条件，缺项即拒绝部署。
- **代码可回滚不等于数据可回滚**：二进制回滚虽是秒级，但如果新版本已写入旧版本无法解析的数据格式，回滚后旧版本仍会解析失败。Amazon 和 Google 因此坚持两阶段部署与向后兼容，数据库 schema 变更尤其须拆成加列、切写、删旧列三步独立发布。
- **物理波次还要防逻辑串扰**：单可用区波次的新版本若向其他可用区服务发起错误请求，即便物理隔离了部署范围，逻辑上依然会波及全网；波次边界必须对齐 SRE-03 第 2 章的物理及逻辑故障域隔离。

这些原则来自大规模系统的公开实践。小型服务可以简化流程，但分阶段推送和自动判定两条不要省，它们直接决定一次坏变更能波及多少用户。

## 第 12 章 · Runbook：一次变更上线前后的检查清单

下面从上线前、金丝雀、放量、配置推送四个阶段列出可检验条件，供团队制定流程规范时按需裁剪，优先依靠流水线自动化检查而非人工打勾。

**上线前准备**

- [ ] 确认变更的批量：这个 MR 或发布包最多改了几件事。如果改不止一件，拆成独立的发布；如果必须一起发（如依赖关系），评审里明确说明为什么不能分。判断标准：同行评审能否在 5 分钟内看清变更的影响。
- [ ] 完成同行代码评审：至少一人评审过，确认逻辑、边界条件、可维护性都通过。判断标准：评审通过意见链接在变更记录里。
- [ ] 编写升级-降级测试：在与生产相似的环境里，模拟部分部署 → 完全部署 → 回滚，验证每个步骤都成功。如果是 schema 变更，测试从旧版本能否安全读写新数据。判断标准：测试代码在版本控制系统里有记录，CI 每次运行都执行。
- [ ] 写下回滚方法：如果是二进制，就是特定的版本号；如果是配置，就是上一个已知好的版本号和回滚命令；如果需要两阶段，写出"激活"和"撤回"两个命令。把这个方法放进变更记录。判断标准：另一个工程师能用这个方法手工回滚，不需要请原作者。
- [ ] 确认或创建功能开关（如果适用）：新代码路径有没有被开关保护？开关名、默认值（通常是关闭）、翻开关的权限都要明确。如果没有开关但应该有，这个变更不能发。判断标准：写一行代码改开关状态，系统立刻响应，无需重启或部署。

**金丝雀设置**

- [ ] 明确对照组：金丝雀和对照组在同一时间段运行，从同一份数据服务。不用时间对比，不用昨天的数据做基线。判断标准：在监控系统里能看到两条线（金丝雀曲线和对照曲线），时间轴重叠。
- [ ] 选择关键指标：HTTP 返回码（成功率）和延迟是必选的，能直接对应用户体验。可选择的还有错误日志量、特定业务指标（如转化率）。不选 CPU、内存、磁盘这类噪声大的基础设施指标。判断标准：每个指标都能在监控系统里查到数值，能导出时间序列数据。
- [ ] 按最小可检回归计算金丝雀时长：用第 3 章的泊松公式，算出要检出多少百分比的错误率增长需要多久。例如总流量 10,000 QPS、金丝雀 1%（100 QPS）、基线错误率 0.1%，要检出错误率升至 0.2%（翻倍），10 分钟时期望 z ≈ 7.7。判断标准：金丝雀时长 ≥ 计算值，时长和流量写在变更记录里。
- [ ] 确保同一时刻只跑一个金丝雀：检查发布流水线，看有没有其他金丝雀在运行。如果有，等它完成再发起这个。判断标准：监控系统的金丝雀 dashboard 里只有一条活跃的金丝雀线。

金丝雀通过后才进入分阶段放量，每步之间必须留足 bake 时间、不能跳级；一旦金丝雀发现问题，回滚要在秒级完成。

**放量阶段**

- [ ] 验证波次与故障域对齐：波次顺序是单盒 → 单可用区 → 单区域 → 其余。每个波次的范围不能跨故障域边界。判断标准：在部署系统的日志里能看到每个波次部署了哪些主机或容器，能查到它们属于哪个可用区、哪个区域。
- [ ] 设置每个波次之间的 bake 时间：一个波次完成后，不要立刻进行下一个波次。先让新版本运行 15–30 分钟，确认没有延迟故障。bake 时间写进部署配置。判断标准：部署日志里有时间戳，显示"第 1 波完成于 10:05，第 2 波开始于 10:25"。
- [ ] 编写自动回滚条件：在每个波次之间，系统要检查监控指标（如错误率、延迟 p99），超过某个阈值就自动回滚。条件要用数字表示，例如"错误率增长超过 1%"或"延迟 p99 超过基线 50%"。判断标准：Argo Rollouts 的 analysis 条件、自定义回滚脚本，或由上层编排器监听 Kubernetes 的 progressDeadlineSeconds 超时状态并执行回滚。
- [ ] 预演一次回滚：在预发环境或灰度初期，故意制造出应该触发回滚的条件，验证自动回滚确实执行了。如果是手工回滚，要有一个人值班观察。判断标准：回滚命令或自动回滚逻辑能在低风险环境里测试，不要等到生产事故才发现回滚不工作。

放量把风险分摊到多个时间窗口，任何一波失败或超过自动回滚阈值都应立刻停止、分析根因，再决定修复重发还是全量回滚。

**配置与数据推送**

- [ ] 在读取方添加大小上限和格式校验：配置文件、特征文件、策略数据等被多个服务读取，任何一份错误的数据都能导致全网故障。读取方要检查：大小是否超过合理范围、格式是否能解析、值是否在已知的范围。判断标准：如果推送一个超大或格式错误的配置，读取方能正确拒绝或降级，不会崩溃。
- [ ] 写配置推送也要走分阶段流程：不能整个数据库权限一改就立刻生效、全网推送。先改小部分、监控、bake、再扩大。判断标准：配置推送系统有类似二进制部署的"百分比灰度"功能，金丝雀指标会被记录。
- [ ] 实现一键回退到上一版本：配置系统要能秒级回滚到上一个已知好的版本，不需要手工编辑或审批。判断标准：一行命令 `config rollback` 或在控制台一个按钮就能回滚，无需重启任何服务。
- [ ] 记录所有配置推送到变更日志：每一次配置推送都要有版本号、时间戳、推送人、内容 hash、前一个版本的 hash。这样事故时能快速定位是哪一次推送引入的问题。判断标准：变更日志系统能查询"2025-11-20 11:30 推送的配置版本 v1234"的具体内容。

这一篇管住了最大的故障来源：小批量、分阶段、跟对照组比、保证撤得回来、配置和数据同样对待。下一篇 [SRE-10](./10-capacity-overload.md) 讲另一类差距：负载超过容量时系统怎么失效，怎么事先算出余量。

## 延伸阅读

- 📎 [SRE-02｜地基｜可靠性从写下目标开始：SLI、SLO 与错误预算的算术](./02-slo-math.md)：预算策略与冻结条件
- 📎 [SRE-03｜地基｜可用性的乘法、冗余的加法：故障域、相关故障与爆炸半径](./03-failure-domains.md)：波次为什么要按故障域切
- 📎 [SRE-07｜地基｜事故管理：指挥体系、沟通与先止损](./07-incident-management.md)：止损动作
- 📎 [CTL-13｜配置秒级推送与异常载荷防护](https://zyaochen.github.io/sre-control/13-config-push-poison-pill/)（SRE-Control）：配置秒级推送的分阶段与最后已知良好版本
- 📎 [CTL-15｜金丝雀的统计判定](https://zyaochen.github.io/sre-control/15-canary-sequential-testing/)（SRE-Control）：金丝雀判定的样本量与序贯检验

## 已知局限与修订记录

1. **金丝雀算例是近似**：第 3 章的 z 值用泊松近似算出，假设错误相互独立、基线错误率稳定；真实流量有时段波动和相关性，判定时要用对照组同时段的数据，不能只用历史基线。
2. **厂商做法有语境**：Amazon 的单盒部署比例和观察时长、Google 的发布节奏、Facebook 的配置管道、Microsoft Gandalf 的精确率和召回率，都来自各自公开的文章或论文，对应各自的规模和工具，只能当量级参考。
3. **公开事故只按报告写**：Cloudflare、CrowdStrike、Google Cloud 事故的经过取自各自的报告；本文没有补报告之外的技术细节。
4. **工具字段以官方文档为准**：文中的 Kubernetes Deployment 和渐进式交付工具的配置片段是示意，字段名和默认值以所用版本的官方文档为准。
5. **没有覆盖的部分**：本篇没有讲数据库模式迁移工具的选型、移动端发布（应用商店审核）和固件发布的特殊约束。

修订记录：2026-11-28 初版。

## 参考文献

按正文首次引用顺序编号，资料核对于 2026 年 11 月。

[1] Ben Treynor Sloss et al. Site Reliability Engineering: How Google Runs Production Systems, O'Reilly, 2016, Ch. 1 [https://sre.google/sre-book/introduction/](https://sre.google/sre-book/introduction/)

[2] Google. Appendix C: Results of Postmortem Analysis. The Site Reliability Workbook (2018) [https://sre.google/workbook/postmortem-analysis/](https://sre.google/workbook/postmortem-analysis/)

[3] Dinah McNutt. Site Reliability Engineering: Chapter 8. Release Engineering (2016) [https://sre.google/sre-book/release-engineering/](https://sre.google/sre-book/release-engineering/)

[4] DORA. Capabilities: Working in small batches (dora.dev) [https://dora.dev/capabilities/working-in-small-batches/](https://dora.dev/capabilities/working-in-small-batches/)

[5] DORA. Capabilities: Streamlining change approval (dora.dev) [https://dora.dev/capabilities/streamlining-change-approval/](https://dora.dev/capabilities/streamlining-change-approval/)

[6] Alec Warner, Štěpán Davidovič, et al. Canarying Releases. The Site Reliability Workbook, Google (2018) [https://sre.google/workbook/canarying-releases/](https://sre.google/workbook/canarying-releases/)

[7] Sandeep Pokkunuri. Ensuring rollback safety during deployments. AWS Builders' Library (2019) [https://aws.amazon.com/builders-library/ensuring-rollback-safety-during-deployments/](https://aws.amazon.com/builders-library/ensuring-rollback-safety-during-deployments/)

[8] John Graham-Cumming. Details of the Cloudflare outage on July 2, 2019. Cloudflare Blog (2019) [https://blog.cloudflare.com/details-of-the-cloudflare-outage-on-july-2-2019/](https://blog.cloudflare.com/details-of-the-cloudflare-outage-on-july-2-2019/)

[9] Matthew Prince. Cloudflare outage on November 18, 2025. Cloudflare Blog (2025) [https://blog.cloudflare.com/18-november-2025-outage/](https://blog.cloudflare.com/18-november-2025-outage/)

[10] Google Cloud. Incident Report. Cloud Service Health Console (2025-06-12) [https://status.cloud.google.com/incidents/ow5i3PPK96RduMcb1SsW](https://status.cloud.google.com/incidents/ow5i3PPK96RduMcb1SsW)

[11] Chunqiang Tang et al. Holistic Configuration Management at Facebook. SOSP (2015) [https://sigops.org/s/conferences/sosp/2015/current/2015-Monterey/printable/008-tang.pdf](https://sigops.org/s/conferences/sosp/2015/current/2015-Monterey/printable/008-tang.pdf)

[12] DORA. DORA's software delivery performance metrics (dora.dev guides) [https://dora.dev/guides/dora-metrics/](https://dora.dev/guides/dora-metrics/)

[13] Mark Mansour. Going faster with continuous delivery. AWS Builders' Library (2019) [https://aws.amazon.com/builders-library/going-faster-with-continuous-delivery/](https://aws.amazon.com/builders-library/going-faster-with-continuous-delivery/)

[14] Liguori. Automating Safe, Hands-Off Deployments. AWS Builders' Library (2020) [https://d1.awsstatic.com/builderslibrary/pdfs/automating-safe-hands-off-deployments-clareliguori.pdf](https://d1.awsstatic.com/builderslibrary/pdfs/automating-safe-hands-off-deployments-clareliguori.pdf)

[15] NIST/SEMATECH. e-Handbook of Statistical Methods, 7.3.3: How can we determine whether two processes produce the same proportion of defectives? [https://www.itl.nist.gov/div898/handbook/prc/section3/prc33.htm](https://www.itl.nist.gov/div898/handbook/prc/section3/prc33.htm)

[16] NIST/SEMATECH. e-Handbook of Statistical Methods, 7.2.4.2: Sample sizes required [https://www.itl.nist.gov/div898/handbook/prc/section2/prc242.htm](https://www.itl.nist.gov/div898/handbook/prc/section2/prc242.htm)

[17] Clare Liguori. Automating safe, hands-off deployments. AWS Builders' Library (2020) [https://aws.amazon.com/builders-library/automating-safe-hands-off-deployments/](https://aws.amazon.com/builders-library/automating-safe-hands-off-deployments/)

[18] Ze Li et al. Gandalf: An Intelligent, End-To-End Analytics Service for Safe Deployment in Large-Scale Cloud Infrastructure. NSDI (2020) [https://www.usenix.org/system/files/nsdi20-paper-li.pdf](https://www.usenix.org/system/files/nsdi20-paper-li.pdf)

[19] Kubernetes. Deployments Documentation (official) [https://kubernetes.io/docs/concepts/workloads/controllers/deployment/](https://kubernetes.io/docs/concepts/workloads/controllers/deployment/)

[20] Argo Rollouts. Concepts Documentation (official) [https://argoproj.github.io/argo-rollouts/concepts/](https://argoproj.github.io/argo-rollouts/concepts/)

[21] Flagger. Flagger Documentation (official) [https://docs.flagger.app/](https://docs.flagger.app/)

[22] Pete Hodgson. Feature Toggles (aka Feature Flags). Martin Fowler's Website (2017) [https://martinfowler.com/articles/feature-toggles.html](https://martinfowler.com/articles/feature-toggles.html)

[23] CrowdStrike. Preliminary Post Incident Review (PIR): Content Configuration Update Impacting the Falcon Sensor and the Windows Operating System (BSOD) (2024-07-24) [https://www.crowdstrike.com/en-us/blog/falcon-content-update-preliminary-post-incident-report/](https://www.crowdstrike.com/en-us/blog/falcon-content-update-preliminary-post-incident-report/)

[24] Google. Embracing Risk. sre.google, 2017 [https://sre.google/sre-book/embracing-risk/](https://sre.google/sre-book/embracing-risk/)

[25] Google. Example Error Budget Policy. sre.google (2018) [https://sre.google/workbook/error-budget-policy/](https://sre.google/workbook/error-budget-policy/)

---

上一篇：[SRE-08｜地基｜复盘与组织学习：无责复盘、行动项完整链路、怎么读公开事故](./08-postmortem.md) · [目录](./README.md) · 下一篇：[SRE-10｜地基｜容量与过载：排队论、利用率与压测](./10-capacity-overload.md)
