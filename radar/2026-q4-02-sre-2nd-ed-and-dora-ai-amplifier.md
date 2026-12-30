# RADAR 2026-Q4-02｜Google SRE 2nd Edition (2026.10) 与 DORA 2025 实证精读

| 字段 | 内容 |
|---|---|
| 观测日期 | `2026-12` |
| 当前状态 | `已验证`（变更治理与非确定性发布核心方法论已并入 [`SRE-33`](../book/33-ai-change-governance-nondeterministic-rollout.md)） |
| 追踪问题 | 时隔十年的 Google SRE 第二版删掉了什么、新写了什么？DORA 2025 对 SRE 推动组织投入有哪些硬证据？ |
| 关联正传 | [`SRE-01`](../book/01-history.md) · [`SRE-26`](../book/26-next-decade.md) · [`SRE-33`](../book/33-ai-change-governance-nondeterministic-rollout.md) |

## 一、十年知识折旧清单：Google SRE 2nd Edition（2026.10）的范式迁移

2026 年 10 月，O'Reilly Media 正式出版了由 Betsy Beyer、Chris Jones、Christof Leng、David Huska、Jennifer Petoff 与 Niall Richard Murphy 编著的 *Site Reliability Engineering: How Google Runs Production Systems, 2nd Edition*（796 页，ISBN `9798341607651` / `9798341607682`）。对比 2016 年初版（[sre.google/sre-book](https://sre.google/sre-book/table-of-contents/)），可以清晰看到过去十年 SRE 知识的折旧与新增边界：

1. **退出主舞台的旧叙事**：早期「如何从零说服传统运维转型」「单一单体/同构 CPU 机群的人工脚本式运维」大幅压缩，转为默认读者身处多云、Serverless 与内部开发者平台（IDP）共存的环境。
2. **全面平台化的老原则**：SLO、错误预算与燃烧率告警不再只是某个团队的手工报表，而是下沉为平台级自动化能力（多层级用户感知 SLO + 动态燃烧率 + 自动执行错误预算策略）。
3. **新增双轴——AI for SRE 与 SRE for AI Infrastructure**：
   - *AI for SRE*：生成式 AI 用于实时事故分诊、自然语言查询遥测、草拟复盘与容量瓶颈预判，核心篇幅落在风险护栏而非鼓吹无人值守；
   - *SRE for AI Infrastructure*：面向大规模 GPU/TPU 集群、模型训练数据管线与非确定性 LLM 输出质量监控的专门可靠性工程方法。
4. **可靠性投入经济学**：更直接回答管理层反复拷问的「再多买一个 9 到底值不值」，把可靠性从纯技术口号推向投入产出与风险估值模型。

## 二、DORA 2025 实证报告给 SRE 的三张硬立项牌

Google Cloud & DORA 2025 年 9 月发布的 *State of AI-assisted Software Development*（[dora.dev/research/2025/](https://dora.dev/research/2025/)，近 5,000 名全球工程人员调研）延续并深化了 2024 报告（[dora.dev/research/2024/dora-report/](https://dora.dev/research/2024/dora-report/)），对一线 SRE 与研发谈投入极有用：

- **AI 采纳率约 90%，但 30% 工程师对 AI 代码持低信任或零信任**：证明“信任缺口”是真实存在的组织瓶颈，靠人眼全审已经补不上，必须靠自动化测试、契约检查与渐进发布兜底；
- **吞吐转正、不稳定度依然抬头**：说明 AI 写代码确实让开发更快产出了 PR，但在缺少高成熟度 IDP 与自动化灰度验证的团队，这些速度直接转化成线上变更拥塞与故障率上升；
- **AI 是组织能力放大器（Amplifier）**：不建平台、不缩批次、不补回滚护栏而单买 AI 编程许可证，只会把原有系统漏洞更快推向生产。

## 三、毕业与继续观察边界

- **已并入正传**：AI 编程变更速率翻倍下的人工评审排队崩塌、风险分级动态路由、通用止损开关与非确定性发布门禁，已完整数学化并沉淀进 [`SRE-33`](../book/33-ai-change-governance-nondeterministic-rollout.md)。
- **继续观察**：O'Reilly 第二版中「可靠性投入经济学估值模型」在不同行业（金融/电商/AI SaaS）落地时的真实量化案例，待积累跨团队公开数据后再评估是否并入 `SRE-17` 或 `SRE-30`。
