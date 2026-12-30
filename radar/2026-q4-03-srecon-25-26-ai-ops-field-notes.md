# RADAR 2026-Q4-03｜USENIX SREcon25/26 工业界一线实战精读

| 字段 | 内容 |
|---|---|
| 观测日期 | `2026-12` |
| 当前状态 | `观察中` |
| 追踪问题 | Google、Microsoft、Meta、OpenAI、ING 等一线工程团队在 2025–2026 年真实跑在线上的 AI 时代 SRE 架构长什么样？ |
| 关联正传 | [`SRE-26`](../book/26-next-decade.md) · [`SRE-29`](../book/29-agent-closed-loop-ops.md) · [`SRE-33`](../book/33-ai-change-governance-nondeterministic-rollout.md) |

## 一、精选五场高含金量一线报告与核心拆解

全部来源均取自 USENIX SREcon 公开会议档案（[SREcon25 Americas](https://www.usenix.org/conference/srecon25americas/presentation/burns)、[SREcon26 Americas](https://www.usenix.org/conference/srecon26americas/program)、[SREcon26 EMEA](https://www.usenix.org/conference/srecon26emea/program)）：

### 1. Microsoft（Brendan Burns，SREcon25）：非确定性 AI 服务的概率发布
- **报告**：*Safe Evaluation and Rollout of AI Models*（Azure Copilot 生产实践）。
- **核心拆解**：当服务包含 LLM 与 Prompt 时，不存在“全对 / 全错”的确定性健康信号，同一次更新可能提升 60% 场景却击伤 15% 长尾。必须靠跨多样输入分布的聚合概率评测驱动自动回滚（方法论已并入 `SRE-33` 第 3 章）。

### 2. Google（Michelle Brush & 自主控制面实践，SREcon26）：通用止损与确定性执行壳
- **报告**：*Taming the Unpredictable: Reliability in Chaos* 及 Google SRE 公开自主控制面架构（**AI Operator + Actus + IRM Analyzer + AI Insights**）。
- **核心拆解**：
  - 面对 AI 生成代码带来的准非确定性复杂度，靠**通用止损（Generic Mitigations）**、严格 Eval、可复现性与人类在环守住底线；
  - 把运维 Agent 拆解成「推理提案（AI Operator）→ 确定性执行护栏（Actus）→ 历史事故库评测管线（IRM Analyzer）」，并借由 MCP 工具接入向量化历史事故上下文。

### 3. OpenAI（Andrew Guenther，SREcon26 EMEA）：打造运维 Agent 的难点不在 AI
- **报告**：*The Hard Part of AISRE Isn't the AI*（基于内部 SEVBot 实战）。
- **核心拆解**：做好一个线上能用的运维 Agent 更像培养一个新入职的 SRE 团队——真正卡脖子的不是大模型推理智商，而是**共享上下文维护、Runbook 技能化（Skills）、聚焦先止损而非沉迷查根因、双环学习与人机信任建立**。

### 4. ING（Ehsan Khodadadi）& TikTok（Salman Munaf，SREcon26）：AISRE 与四层 LLM 观测
- **报告**：*When 200 OK Is Not OK: Reliability for AI-Powered Systems* 与 *Observability for LLMs*。
- **核心拆解**：明确把 **AISRE** 与传统 AIOps/MLOps 区分开来——专注捕获 200 OK 背后的静默行为失效（供应商暗换模型、RAG 索引过期、Agent 死循环），通过「用户体验 / 模型与 Token / 检索与工具 / GPU 底座」四层观测把语义健康分接入 SLO。

### 5. Meta（Canturk Isci）& Brendan Gregg（SREcon26）：初级 SRE 断层与性能提示词评分
- **核心警示一（The Junior SRE Cliff）**：当 AI 接管大部分常规 Pager 与一线排障后，人类 SRE 的角色转向定义护栏、评测与处理未知大停机，但**初级工程师失去了在简单故障中积累直觉的练兵场**，未来谁来接班做 Sev0 事故指挥官？这直接印证了可运行故障沙箱与定期无 AI Game Day 的战略必要性。
- **核心警示二（Performance Prompts）**：Brendan Gregg 指出性能分析正转向 AI Agent + Skills，但大模型极易产出「叙事流畅、看似专业却根因完全错误」的性能结论，**严格的可复现评分校验（Grading）** 必须成为必选项。

## 二、后续追踪重点

- 追踪 2027 年各大厂针对「初级 SRE 断层」实际落地的训练体系与轮值制度改革；
- 追踪 OpenAI / Google / Meta 在运维 Agent 线上误动作率与 MTTR 真实公开统计的进一步披露。
