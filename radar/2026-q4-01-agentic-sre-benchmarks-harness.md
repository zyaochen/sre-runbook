# RADAR 2026-Q4-01｜Agentic SRE 真实水位与 Harness 杠杆季报

| 字段 | 内容 |
|---|---|
| 观测日期 | `2026-12` |
| 当前状态 | `观察中` |
| 追踪问题 | 旗舰大模型 Agent 在真实云原生故障中的端到端独立解决率到底到了哪里？瓶颈在模型还是在工具 Harness？ |
| 关联正传 | [`SRE-24`](../book/24-aiops-to-agents.md) · [`SRE-29`](../book/29-agent-closed-loop-ops.md) · [`SRE-32`](../book/32-multi-agent-arbitration-autonomy.md) |

## 一、核心判断

1. **到 2026 年底，「全自动驾驶运维」依然远未成熟**：在最接近真实生产 K8s 环境的公开评测基准上，前沿旗舰模型做端到端根因定位（RCA）仍普遍卡在 **50% 以下**，且主要失败于多跳状态空间迷失、噪声上下文淹没与无保护试错引发的次生破坏。
2. **现阶段决定 Agentic SRE 上限的头号杠杆是 Harness 工程（事务回滚安全壳 + 遥测结构化摘要 + 分阶段状态机），而不是换更贵的基础模型**。

## 二、四项权威公开基准与实证数据追踪

### 1. AIOpsLab（Microsoft Research，2025–2026）
- **出处**：Yinfang Chen et al., *AIOpsLab: A Holistic Framework to Evaluate AI Agents for Enabling Autonomous Clouds*（[arXiv:2501.06706](https://arxiv.org/abs/2501.06706)，MLSys/FSE 2025）。
- **设计亮点**：开源动态 Kubernetes 微服务故障注入与交互评测沙箱，覆盖检测、定位、RCA 与缓解四个完整阶段；截至 2026 年 10 月已扩展至覆盖 7 套微服务应用的 86 个场景。
- **工程启示**：相比静态日志问答集，AIOpsLab 暴露出 Agent 在真实环境里会因盲目重启 Pod 或误删配置导致故障形态漂移，使静态离线评测分数严重虚高。

### 2. ITBench 与 ITBench-AA 榜单（IBM Research & Artificial Analysis，2025–2026.05）
- **出处**：Saurabh Jha et al., *ITBench: Evaluating AI Agents across Diverse Real-World IT Automation Tasks*（ICML 2025，[arXiv:2502.05352](https://arxiv.org/abs/2502.05352)）及 2026 年 5 月发布的 ITBench-AA（59 项 K8s RCA 任务）。
- **关键水位变化**：
  - 2025 年初基线论文中，当时旗舰模型在真实 SRE 场景的端到端独立解决率仅为 **11.4%–13.8%**（CISO 合规 25.2%，FinOps 0%）；
  - 到 2026 年 5 月 ITBench-AA 在统一 Harness（`Stirrup`）下复测，前沿模型已大幅进步，但**依然全员低于 50%**：Claude Opus 4.7（47%）、GPT-5.5（46%）、Qwen3.7 Max（42%）、开源权重领先模型 GLM-5.1（40%）、DeepSeek V4 Pro（38%）。
- **工程启示**：不到 50% 的根因精度意味着 Agent 可以作为**一线信息汇总与只读探针执行副驾**，但直接授予无审批、无回滚保护的生产写权限在数学上等同于制造高危事故源。

### 3. STRATUS 与事务性无退化安全壳 TNR（UIUC & IBM，NeurIPS 2025）
- **出处**：Yinfang Chen et al., *STRATUS: A Multi-agent System for Autonomous Reliability Engineering of Modern Clouds*（NeurIPS 2025，[arXiv:2506.02009](https://arxiv.org/abs/2506.02009)）。
- **核心机制**：不放任单个大模型自由调用工具，而是把检测、诊断、缓解拆进确定性状态机，并引入 **Transactional No-Regression（TNR，事务性无退化）**——为每次缓解写入建立栈式撤销（Undo）与健康 Oracle，探索动作未达预期立即回栈复原。
- **实证收益**：同样使用 GPT-4o 底座，STRATUS 在 AIOpsLab 缓解任务达到 **69.2%（9/13）**、在 ITBench 达到 **50.0%（9/18）**，较此前单环基线提升 **1.5× 至 5.4×**。这与本书 `SRE-29` 的可逆执行四元组和 `SRE-32` 的 Simplex 安全包络高度互证。

### 4. DSTBench 揭示的评测盲区与 Harness 杠杆（2026）
- **关键发现**：2026 年新基准指出，AIOpsLab 与 ITBench 的故障目录仍偏重崩溃与配置错误类故障，缺少需要对比故障前基线的**性能劣化与灰故障（Gray Failures）**；更具冲击力的是，仅靠重构 Agent 的观测工具 Harness（引入结构化分页与 Trace 统计摘要），就能把同一底座模型在 AIOpsLab 上的检测准确率从 **18% 拉升至 80%**。

## 三、待下一季度继续观察的信号

- 开源基准能否系统纳入**多区域网络灰故障、慢查询计划跳变、GPU/RDMA 掉队节点**等真正高价值的长尾生产故障；
- 生产侧 TNR 栈式回滚在面对**有状态数据库不可逆 DDL 与外部支付副作用**时的工程边界。
