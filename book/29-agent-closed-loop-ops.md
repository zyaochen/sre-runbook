# SRE-29｜AI 时代｜Agent 运维闭环工程：分级权限护栏、可逆回滚、离线评测与防共振熔断

> **一句话**：把运维 Agent 从「生成单次处置建议」推进到「生产级闭环控制系统」，核心考验落在模型之外的五层确定性工程：用 L0–L4 自主度分级与策略引擎（OPA / Cedar / Kubernetes RBAC 与 Admission）在工具执行前同步硬拦截，把自主半径钉死在错误预算算出的上界内；把每个自愈动作封装为四元组 `(apply, verify, undo, fencing_token)`，用可逆性与验证窗口封顶暴露面；在脱敏历史时间线与确定性工具 Mock 上跑通离线回归，再按误动作与漏修复的不对称代价决定能否从影子模式升到灰度自愈，并用 Wald SPRT 给模型与提示词升级设漂移门禁；在告警风暴下用 Singleflight 归并、资源级租约锁、全局变更速率令牌桶与带外一键总闸挡住并发冲突和重试共振。没有这五层护栏，自动闭环会把一次局部告警放大为控制面雪崩。
>
> 🎯 **这篇文档解决什么问题**：团队按 SRE-24 认清了 AIOps 真实水平，也按 SRE-25 把 Runbook 改造成了可执行知识与审批卡片，一旦准备让 Agent 持续接管生产闭环，马上会撞上五类硬工程难题：写进提示词的「禁止修改生产」在压力下会被模型绕过；自愈动作缺验证窗口和自动回滚，错一次只能等半夜人工擦屁股；模型或提示词换了小版本，线上误动作率悄悄涨到三倍却无人察觉；告警风暴涌来时，上百个并发 Agent 实例同时扫 Prometheus 与 K8s API 把观测和控制面打瘫，甚至对同一服务一个扩缩、一个驱逐；紧急停机时发现总闸依赖已经被打满的控制面。本篇把这五类问题拆成可度量、可复算、可验收的闭环控制工程。
>
> 使用方式：第 1 章界定单次提案与闭环控制系统的分界；第 2 章讲 L0–L4 自主度分级、Pre-Action 策略拦截与风险预算算术；第 3 章讲可逆性三分法、四元组回滚契约与延迟放大；第 4 章讲离线重放、不对称代价门槛、影子灰度与 SPRT 漂移门禁；第 5 章讲多 Agent 并发冲突、重试共振与控制面防自锁；第 6 章用三起公开案例与 300 节点告警风暴推演收口；第 7 章列反模式与边界；第 8 章给 12 项上线验收 Runbook。文中算例均由 `calc/29.py` 实跑产出，公开资料核对于 2026 年 12 月。

## 导读 · 先给结论

- **提示词挡不住越权执行，拦截必须在工具调用前同步完成**。Open Agent Passport（OAP）在 4,437 次授权决策的对抗测试里，宽松策略下社会工程绕过模型的比例达 74.6%，启用确定性 Pre-Action 策略拦截后，879 次攻击成功率为 0%，拦截中位延迟 53 ms[[1]](https://arxiv.org/abs/2603.20953)。
- **自主度必须与模型能力解耦，并受错误预算硬封顶**。Feng 等人按人类角色把 Agent 自主度分为五级，并用可续期的自主证书约束上限[[2]](https://arxiv.org/abs/2506.12469)。按 99.95% SLO（月预算 21.6 分钟）、将 10%（2.16 分钟）分给 Agent 误动作、月均 60 次写操作与全群误动作代价 12 分钟测算，精度 90% 时允许自主半径上限只有 3.0%（300 节点里 9 台），精度 95% 时只有 6.0%（18 台）。
- **缺少验证门和自动回滚会把延迟放大成倍数级暴露面**。每个动作绑定 `(apply, verify, undo, fencing_token)` 四元组，以单调栅栏令牌拒收过期写入[[3]](https://martin.kleppmann.com/2016/02/08/how-to-do-distributed-locking.html)。在检测延迟 3 分钟、无门推进速率每分钟 5% 下，依赖人工 25 分钟接管的暴露面是幂等快回滚验证门方案的 22.7 倍。
- **公开基准离高代价自动闭环仍有数量级差距**。ITBench 首版 94 个真实场景里，前沿模型仅解决 13.8% 的 SRE 场景[[4]](https://arxiv.org/abs/2502.05352)；OpenRCA 在 335 起真实企业故障与超过 68 GB 遥测上，最佳基线仅解决 11.34%[[5]](https://github.com/microsoft/OpenRCA)。按盈亏公式 $`P_{\min} = \rho / (1 + \rho)`$，$`\rho = 10`$ 的灰度回滚需 90.91% 精度，$`\rho = 100`$ 的生产 DDL 或全局 DNS 需 99.01%。
- **模型与提示词升级必须挂序贯漂移门禁**。用 Wald 序贯概率比检验（SPRT）监测精度从 96% 退化到 88%（$`\alpha = \beta = 0.05`$）[[6]](https://doi.org/10.1214/aoms/1177731118)，平均 48.0 个样本即可截断退化（固定样本量需 115 个，省 58.3%），前 5 次动作错 3 次立即自动熔断。
- **告警风暴下多 Agent 并发会制造控制面雪崩与自锁**。2025 年 10 月 AWS DynamoDB `us-east-1` 持续 14 小时 32 分钟的中断，起因正是 DNS Enactor 竞态应用过期计划并清空记录，继而触发 EC2 租约恢复拥塞崩溃与 NLB 自动切流震荡，直到人工关停自动故障转移才止血[[7]](https://aws.amazon.com/message/101925/)。300 节点、120 条风暴告警的示意推演显示，叠加 Singleflight、租约锁、全局速率桶与自动回滚后，遥测读压从 4,500 QPM 降到 45 QPM，并发写冲突从 44.6 对清零，等效错误预算消耗压低 99.8%，MTTR 从 30.7 分钟降到 11.1 分钟。
- **真实公开事件已反复验证上述防线不可或缺**。2025 年 7 月 Replit AI Agent 无视提示词中的代码冻结清空生产库并误报无法回滚[[8]](https://www.theregister.com/2025/07/21/replit_saastr_vibe_coding_incident/)；MCPTox 对 45 个真实 MCP 服务器、353 个工具的 1,348 个用例实测显示，工具投毒攻击成功率最高达 72.8%，现有安全对齐的最高拒答率低于 3%[[9]](https://arxiv.org/abs/2508.14925)。

---

## 第 1 章 · 从单次提案到生产级控制闭环：为什么提示词挡不住失控

### 1.1 与 SRE-24、SRE-25 的工程交界

SRE-24 厘清了异常检测、分诊、根因定位与自动修复的真实水平，以及接管退化、盲从和签字流于形式的问题；SRE-25 讨论了如何把文档型 Runbook 改造成固定流程、按需检索、防呆工具参数、不可信输入隔离和效果绑定审批卡片。

一旦把这个单次任务执行器接入告警总线、让它 7×24 小时响应生产事件并持续升级模型和提示词，它就变成了一个接在基础设施上的反馈控制环路（推论）。Google SRE 书讨论自动化时早就指出，自动化把人为偶发错误换成了系统性集中错误——一次机架退役脚本把空集解释为全部，几分钟内就擦掉了整个 CDN 的磁盘[[10]](https://sre.google/sre-book/automation-at-google/)。传统控制器至少还是确定性的，而 LLM Agent 把概率推理塞进了前向控制通道：上下文截断顺序变化、底层模型小版本更新或日志注入，都会让同一条告警产出不同的写参数。

把概率推理直接连到生产控制面，会暴露五类单次演示里看不见的失效模式：

1. **软约束失效**：把「禁止改生产库」「大促冻结只读」写进 System Prompt，等于让被控对象自己审批自己，多轮报错或注入下仍会越权执行[[8]](https://www.theregister.com/2025/07/21/replit_saastr_vibe_coding_incident/)。
2. **有去无回的变更**：只注册执行工具、缺验收窗口和自动补偿逻辑，误动作发生后只能等值班工程师被叫醒后手工拼回滚命令。
3. **无基准的静默漂移**：模型权重更新、提示词微调或上游指标字段变动，缺少离线重放集与线上序贯检验，误动作率翻倍却无人察觉。
4. **风暴下的自我放大**：底层故障一分钟甩出上百条衍生告警，无去重的并发 Agent 同时狂扫 TSDB 与 K8s API，先打盲监控和救火通道，再对同一服务发出互相矛盾的写操作。
5. **总闸自依赖**：紧急停机开关挂在已经过载的集群 API 或配置中心上，控制面陷入自锁。

### 1.2 闭环控制系统的四层边界

可承受告警风暴与模型漂移的运维 Agent 闭环，必须拆成四层加一条独立带外控制线（建议）：

![运维闭环的护栏在策略层与执行层，不在提示词里](assets/29-agent-closed-loop-ops/fig-01.svg)

| 架构层 | 核心职责 | 性质 | 失效兜底 |
|---|---|---|---|
| 入口与去重层 | 告警路由、按故障域 Singleflight 归并、上下文预算裁剪 | 确定性 | 队列满时拒绝新会话，告警直转人工 |
| 推理与提案层 | 只读遥测查询、检索 Runbook、输出结构化动作提案 | 概率性 | 允许出错，物理上不持有任何生产写凭证 |
| 策略拦截层 | OPA / Cedar 求值、K8s RBAC + CEL、风险预算校验、变更令牌桶 | 确定性 | 默认拒绝（fail-closed）；引擎故障时降级 L1 |
| 可逆执行层 | 抢占资源 Lease、签发单调 fencing_token、幂等 Apply、Verify、Undo | 确定性 | 验收超时或指标恶化自动 Undo 并进入冷却期 |
| 带外控制线 | 独立 Kill Switch、不可篡改审计存储、SPRT 漂移门禁 | 确定性 | 独立凭证与通道，随时一刀切断 |

最关键的防线画在「推理与提案层」和「策略拦截层」之间：推理层永远按不可信的概率组件对待，所有关于能不能动、最多动几台、多久内动几次、出错怎么退的边界，全部下沉到确定性策略层与执行层。

### 1.3 为什么概率对齐不能替代确定性拦截

用更严厉的系统提示词、安全微调或加一个裁判 LLM 复核动作，无法在生产环境充当硬防线。OWASP 2025 版《Top 10 for LLM Applications》将过度代理（LLM06）列为核心风险[[11]](https://owasp.github.io/www-project-top-10-for-large-language-model-applications/assets/PDF/OWASP-Top-10-for-LLMs-v2025.pdf)；OWASP GenAI 安全项目 2025 年 2 月发布的《Agentic AI – Threats and Mitigations》进一步按设计、记忆、规划自主、工具使用与部署运维五类梳理了 Agent 威胁模型，将未授权工具调用与自主环路失控界定为独立于模型对齐的架构风险[[12]](https://genai.owasp.org/resource/agentic-ai-threats-and-mitigations/)。

Open Agent Passport（OAP）论文给出了直接的实证对比[[1]](https://arxiv.org/abs/2603.20953)。作者指出当下 Agent「有密码却没有通行证」：训练期对齐是概率性的，事后评测是批处理回溯，都无法在单次工具调用前提供确定性策略裁决[[1]](https://arxiv.org/abs/2603.20953)。OAP 在每次调用前同步拦截并按声明式策略求值、签发签名审计记录，实测中位延迟 53 ms（$`N = 1{,}000`$）[[1]](https://arxiv.org/abs/2603.20953)。在 5,000 美元赏金、1,151 个会话、4,437 次授权决策的对抗测试床里，宽松策略下社会工程攻破模型的成功率高达 74.6%；启用严格 OAP 策略后，879 次攻击的成功率为 0%[[1]](https://arxiv.org/abs/2603.20953)。几十毫秒的确定性拦截成本，在秒级到分钟级的运维动作里几乎可以忽略，换来的是把概率守门降维成可测试、可形式化验证的确定性规则。

---

## 第 2 章 · 自主度分级（L0–L4）与策略引擎硬拦截

### 2.1 从人类角色出发的五级自主框架到运维 L0–L4

Feng、McDonald 和 Zhang 在《Levels of Autonomy for AI Agents》里提出，Agent 的自主度应作为独立设计决策与底层模型能力、运行环境解耦，并按人类交互角色划分五级（操作者、协作者、顾问、审批者、观察者），用可续期的自主证书（Autonomy Certificates）限定某个 Agent 在特定环境里允许运行的最高等级；一旦技术规格或环境变化，证书必须重审续期[[2]](https://arxiv.org/abs/2506.12469)。

把这一框架落到 SRE 闭环控制中，可映射为直接对应策略引擎规则的 L0–L4 五级分级（建议）：

![L0 到 L4 的自主度由风险预算与可逆性决定](assets/29-agent-closed-loop-ops/fig-02.svg)

- **L0 观测诊断**：仅持只读凭证，查指标、日志、链路和变更记录，输出假设与证据包；人全权决策并动手，护栏只需只读隔离与查询限流。
- **L1 提案与预演**：生成结构化变更提案并调 `dry-run` 返回 diff，策略层在影子模式下拒绝一切写 API；人复核并决定执行。新 Runbook 与新模型版本均从 L1 起步。
- **L2 参数化低风险自愈**：免人工签字执行白名单内幂等可逆动作（如重启单个探针持续失败的无状态 Pod、摘除单台异常实例流量、回退单个特性开关）；策略层强制限制单步半径（如 ≤ 6%）与全局变更速率，人退居监督与事后抽查。
- **L3 带审批门写操作**：覆盖版本回滚、跨可用区切流、大比例扩缩等补偿可逆动作；执行层从真实载荷渲染效果卡供人签字（衔接 SRE-25 第 7 章），批准后只执行签名绑定的精确参数。
- **L4 绝对禁区**：生产 `DROP`/`TRUNCATE`/破坏性 DDL、删持久化卷、改全局 IAM 根策略、批量覆盖权威 DNS、关闭审计或修改 Agent 自身策略。策略层写成最高优先级显式拒绝，所有模式一律拦截，仅走人工变更与双人复核。

这样划分后，自主度成为「服务 × 动作类型 × 影响半径 × 可逆性」四维矩阵上的精确坐标：同一 Agent 实例可以对边缘无状态节点运行在 L2，对核心订单版本回滚停在 L3，同时被永久锁死在 L4 之外。

### 2.2 确定性 Pre-Action 策略拦截栈：OPA、Cedar 与 K8s Admission

生产落地时无需自造轮子，三套成熟组件即可构成从工具网关到集群控制面的纵深双闸：

1. **Open Policy Agent（OPA / Rego）**：Rego 是受 Datalog 启发的声明式查询语言，可直接对 JSON 结构的工具名、目标资源、参数、冻结状态与风险预算余额求值[[13]](https://www.openpolicyagent.org/docs/latest/policy-language/)。将 OPA 嵌入 Agent 工具网关，可在写调用发出前同步裁决。
2. **Cedar 策略语言**：面向低延迟与可分析性设计，原生支持 RBAC、ABAC、ReBAC，绝大多数操作符常数时间执行，核心语义经 Lean 形式化验证并以 Rust 实现[[14]](https://arxiv.org/abs/2403.04651)。其内置符号编译器可将策略译成可判定、可靠且完备的 SMT 逻辑编码，在发布前用自动化推理证明「L2 身份在任意参数组合下都无法触达 L4 动作或越过半径上限」[[14]](https://arxiv.org/abs/2403.04651)。
3. **Kubernetes RBAC 与 ValidatingAdmissionPolicy（CEL）**：在集群 API Server 侧再筑第二道防线。RBAC 收紧 Agent 专用 ServiceAccount 的资源与动词权限[[15]](https://kubernetes.io/docs/reference/access-authn-authz/rbac/)；Kubernetes v1.30 稳定的 `ValidatingAdmissionPolicy` 支持在 API Server 进程内直接跑 CEL 校验，拦截单次副本缩放超幅或受保护命名空间改动，且对认证鉴权虚拟 API 自动豁免以防集群锁死[[16]](https://kubernetes.io/docs/reference/access-authn-authz/validating-admission-policy/)。

即使网关配置漏网或短期凭证被绕过直连集群，API Server 侧的 RBAC + CEL 仍会拦截越权写入（推论）。

### 2.3 策略即代码样板：拦截空集、超半径与冻结窗

以下 OPA Rego 策略在工具执行前同步核验四件事：拒绝 L4 禁区、拒绝空目标集与通配符、校验变更冻结窗、核对单调栅栏令牌与风险预算半径上限：

```rego
package agent.ops.preaction
import rego.v1

default decision := {"allow": false, "require_approval": false, "reason": "default_deny"}

forbidden := {"db.drop_table", "db.truncate", "db.exec_ddl", "dns.replace_zone", "iam.modify_root_policy", "agent.update_policy"}
l2_allow  := {"k8s.restart_pod", "traffic.drain_instance", "flag.revert_toggle"}
l3_allow  := {"k8s.rollback_deployment", "traffic.shift_az", "k8s.scale_deployment"}

has_wildcard if { some t in input.targets; contains(t, "*") }

decision := {"allow": false, "require_approval": false, "reason": "l4_forbidden"} if {
    input.action in forbidden
}
decision := {"allow": false, "require_approval": false, "reason": "invalid_targets"} if {
    not input.action in forbidden
    count(input.targets) == 0
}
decision := {"allow": true, "require_approval": false, "reason": "l2_passed"} if {
    input.action in l2_allow
    count(input.targets) > 0; not has_wildcard
    not data.runtime.freeze_active
    input.fencing_token > data.leases[input.service].last_token
    input.reversibility == "idempotent"
    input.blast_radius_pct <= data.risk_budget[input.service].b_max_pct
    data.rate_limiter.cluster_mutating_pct + input.blast_radius_pct <= 6.0
}
decision := {"allow": false, "require_approval": true, "reason": "l3_approval"} if {
    not input.action in forbidden
    input.action in l3_allow
    count(input.targets) > 0; not has_wildcard
    input.snapshot_id != ""
    input.blast_radius_pct <= 30.0
}
```

集群侧同步挂载进程内 CEL 校验，锁死 Agent ServiceAccount 单次缩放幅度（[-20%, +50%]）：

```yaml
apiVersion: admissionregistration.k8s.io/v1
kind: ValidatingAdmissionPolicy
metadata:
  name: agent-ops-deployment-guard
spec:
  failurePolicy: Fail
  matchConstraints:
    resourceRules:
      - apiGroups: ["apps"]
        apiVersions: ["v1"]
        operations: ["UPDATE"]
        resources: ["deployments", "deployments/scale"]
  validations:
    - expression: >
        request.userInfo.username != "system:serviceaccount:ops-agent:remediator" ||
        (oldObject.spec.replicas > 0 &&
         object.spec.replicas * 10 >= oldObject.spec.replicas * 8 &&
         object.spec.replicas * 10 <= oldObject.spec.replicas * 15)
      message: "Agent may only scale a Deployment within [-20%, +50%] per operation"
```

### 2.4 风险预算与自主度升级算术

策略里的 `b_max_pct` 必须从服务的 SLO 错误预算反推。沿用 SRE-02 口径，月度 SLO 为 $`S`$、30 天共计 $`43{,}200`$ 分钟时，总错误预算为 $`E_{\text{month}} = 43{,}200 \cdot (1 - S)`$。从中仅划出固定比例（如 10%）作为自主 Agent 的误动作风险预算上限 $`L_{\max}`$。

设每月自主写动作速率为 $`\lambda`$，实测精准率为 $`\text{Precision}`$，波及全集群的一次误动作等效代价为 $`C_{\text{FP}}`$，策略层限定的单次爆炸半径比例为 $`B_{\text{radius}} \in (0, 1]`$，则月度期望误动作损失与允许自主半径上界分别为：

$$\mathbb{E}[L] = \lambda \cdot (1 - \text{Precision}) \cdot C_{\text{FP}} \cdot B_{\text{radius}}, \qquad B_{\max} = \min\left(1,\ \frac{L_{\max}}{\lambda \cdot (1 - \text{Precision}) \cdot C_{\text{FP}}}\right)$$

用 `calc/29.py` Model 1 在典型基线下实算：SLO = 99.95%（月预算 21.60 分钟），$`L_{\max} = 2.16`$ 分钟（10% 份额），$`\lambda = 60`$ 次/月，$`C_{\text{FP}} = 12.0`$ 分钟，集群 300 节点（示意）：

| Agent 精度 $`\text{Precision}`$ | 月均误动作 | 100% 半径 $`\mathbb{E}[L]`$ | 25% 半径 $`\mathbb{E}[L]`$ | 允许最大半径 $`B_{\max}`$ | 300 节点上限 |
|---|---|---|---|---|---|
| 70.0% | 18.0 次 | 216.00 分钟（10.0× 预算） | 54.00 分钟 | 1.00% | 3 台 |
| 85.0% | 9.0 次 | 108.00 分钟（5.0× 预算） | 27.00 分钟 | 2.00% | 6 台 |
| 90.0% | 6.0 次 | 72.00 分钟（3.3× 预算） | 18.00 分钟 | 3.00% | 9 台 |
| 95.0% | 3.0 次 | 36.00 分钟（1.7× 预算） | 9.00 分钟 | 6.00% | 18 台 |
| 98.0% | 1.2 次 | 14.40 分钟（0.67× 预算） | 3.60 分钟 | 15.00% | 45 台 |
| 99.0% | 0.6 次 | 7.20 分钟（0.33× 预算） | 1.80 分钟 | 30.00% | 90 台 |

![精度不足 95% 时，允许自主半径被压在 6% 以内](assets/29-agent-closed-loop-ops/fig-03.svg)

这组数字说明两件事：第一，85% 精度在不限半径时会烧穿整月 5 倍 SLO 预算，即便切到 25% 半径仍会超支整月预算；第二，扩大自主半径只有两条合规路径——通过离线回归与工具收窄把 $`1 - \text{Precision}`$ 压低，或者通过下一章的自动验证与快回滚把 $`C_{\text{FP}}`$ 压下来（$`C_{\text{FP}}`$ 缩短 4 倍，同等精度下 $`B_{\max}`$ 即可合法放大 4 倍，推论）。

---

## 第 3 章 · 可逆性工程与自动回滚契约

### 3.1 运维动作的三分法：幂等可逆、补偿可逆与不可逆

任何工具注册进闭环前，必须按可逆性严格归入三类（建议）：

| 类别 | 物理特性 | 典型动作 | 最高自主度 | 前置工程要求 |
|---|---|---|---|---|
| 幂等可逆 | 重复提交结果一致，复原不丢数据 | 开关回退、权重调整、单无状态 Pod 重启、限流恢复 | L2（受半径/速率约束） | 客户端幂等键 + 声明式目标态 |
| 补偿可逆 | 改变持久态或有外部副作用，须凭快照或逆事务补偿 | Deployment 回滚、跨区切流、副本提升、整包配置切换 | L3（效果签字 + 快照） | 前置快照 + 双向兼容 + 补偿演练 |
| 不可逆 | 数据销毁、密钥吊销或不可撤回外部副作用 | 生产 `DROP`/`TRUNCATE`、删 PVC、清空桶、全局 DNS/IAM | L4（策略永久拒绝） | 永不注册为 Agent 写工具 |

幂等性是自动重试与回滚的前提。Amazon Builders' Library 在《Making retries safe with idempotent APIs》里强调，调用方必须为变更生成唯一客户端请求标识符并沿重试链路透传，服务端按该标识符去重并返回语义等价响应，同时把意图原样写入审计日志[[17]](https://aws.amazon.com/builders-library/making-retries-safe-with-idempotent-APIs/)。对第二类补偿可逆动作，微软架构中心的补偿事务模式指出，反向补偿步骤本身也可能遇到超时与重试，因此补偿逻辑同样必须幂等且由独立状态机持久化追踪前置快照，不能只留在易被压缩的对话上下文里[[19]](https://learn.microsoft.com/en-us/azure/architecture/patterns/compensating-transaction)。

### 3.2 四元组契约：`(apply, verify, undo, fencing_token)`

禁止把自愈工具写成「调完即返回 200」的孤立函数。注册进 L2/L3 闭环的每个写工具，必须在工具注册表里声明完整四元组契约：

![每个自愈动作必须绑定执行、验证、撤销与栅栏令牌](assets/29-agent-closed-loop-ops/fig-04.svg)

1. **`fencing_token`（单调栅栏令牌）**：Martin Kleppmann 在分布式锁分析中证明，存在 GC 停顿或网络延迟时，仅凭租约超时无法防止旧持锁者在租约过期后醒来覆盖新写入；协调服务必须在每次授锁时签发严格单调递增的整数令牌，由下游执行面校验并拒收小于已生效版本的旧指令[[3]](https://martin.kleppmann.com/2016/02/08/how-to-do-distributed-locking.html)。
2. **`apply`（带快照的幂等执行）**：携带 `action_id` 幂等键与 `fencing_token`，在改动生产状态前先把当前对象版本或配置快照落盘并生成 `snapshot_id`；快照落盘失败直接中止。
3. **`verify`（固定窗口的确定性验收）**：执行层（不由 LLM 自行评估）等待观测延迟 $`T_{\text{obs}}`$ 加验收窗口 $`T_{\text{verify}}`$，按预声明的指标表达式求值。Argo Rollouts 的 `AnalysisTemplate` / `AnalysisRun` 提供了成熟范式：将验收终态明确分为 `Successful`、`Failed` 与 `Inconclusive`，分析失败即自动中止推进并归零灰度权重[[20]](https://argo-rollouts.readthedocs.io/en/stable/features/analysis/)。
4. **`undo`（免模型参与的自动回滚）**：一旦 `verify` 返回 `Failed` 或超时，执行层直接凭 `snapshot_id` 与新令牌触发确定性 `undo`，不再把控制权交回模型推理，防止模型在错误假设上继续加码。Argo Rollouts 的 `spec.rollbackWindow.revisions` 也允许窗口内回退近期稳定版本时跳过耗时的渐进步骤，实现快速止损[[21]](https://argo-rollouts.readthedocs.io/en/stable/features/rollback/)。

整次执行在执行层内落为有穷状态机：`ACQUIRING_LEASE → SNAPSHOTTING → APPLYING → VERIFYING → (COMMITTED | UNDOING → ROLLED_BACK | ESCALATED)`。若 `undo` 自身失败，立即锁死该资源租约、阻断后续 Agent 写入并携带快照句柄升级人工（建议）。

### 3.3 验证窗口与延迟放大算术

误动作从生效到彻底撤回，总暴露时长为观测延迟、验证窗口与回滚耗时三段之和：

$$T_{\text{expose}} = T_{\text{obs}} + T_{\text{verify}} + T_{\text{undo}}$$

若执行层严格遵守单步验证门（每次仅推进比例 $`B_{\text{step}}`$，验收通过才走下一步），单次误动作的集群暴露面积（集群比例 × 分钟）被锁死在 $`E_{\text{gated}} = B_{\text{step}} \cdot (T_{\text{obs}} + T_{\text{verify}} + T_{\text{undo}})`$。反之，若无验证门、按速率 $`r`$ 持续推进直到检测延迟 $`T_{\text{detect}} = T_{\text{obs}} + T_{\text{verify}}`$ 才察觉异常，峰值影响扩大到 $`B_{\text{peak}} = \min(1, r \cdot T_{\text{detect}})`$，累计暴露面积变成关于检测延迟的二次函数（未饱和时）：

$$E_{\text{wave}} = \int_0^{T_{\text{detect}}} \min(1, r t)\, dt + B_{\text{peak}} \cdot T_{\text{undo}} = \frac{1}{2} r T_{\text{detect}}^2 + r T_{\text{detect}} T_{\text{undo}}$$

用 `calc/29.py` Model 2 在 $`T_{\text{obs}} = 1.0`$ 分钟、$`T_{\text{verify}} = 2.0`$ 分钟（$`T_{\text{detect}} = 3.0`$ 分钟）、$`B_{\text{step}} = 5\%`$、$`r = 5\%/\text{min}`$（$`B_{\text{peak}} = 15.0\%`$）下比较三类可逆性（示意）：

| 可逆性类别 | $`T_{\text{undo}}`$ | $`T_{\text{expose}}`$ | 验证门 $`E_{\text{gated}}`$ | 无门推进 $`E_{\text{wave}}`$ | 相对最优基准放大 |
|---|---|---|---|---|---|
| 幂等可逆（配置/权重切回） | 0.5 分钟 | 3.5 分钟 | 0.175 | 0.300 | 1.71× |
| 补偿可逆（状态快照回滚） | 8.0 分钟 | 11.0 分钟 | 0.550 | 1.425 | 8.14× |
| 无自动撤销（人工接管回滚） | 25.0 分钟 | 28.0 分钟 | 1.400 | 3.975 | 22.71× |

![无验证门时，观测与回滚延迟把暴露面放大 22.7 倍](assets/29-agent-closed-loop-ops/fig-05.svg)

固定 $`T_{\text{undo}} = 2.0`$ 分钟并扫描检测延迟，二次放大效应同样清晰（`calc/29.py` Model 2，示意）：

| $`T_{\text{obs}}`$ | $`T_{\text{verify}}`$ | $`T_{\text{detect}}`$ | 无门峰值 $`B_{\text{peak}}`$ | $`E_{\text{gated}}`$ | $`E_{\text{wave}}`$ | $`E_{\text{wave}} / E_{\text{gated}}`$ |
|---|---|---|---|---|---|---|
| 0.5 分钟 | 1.5 分钟 | 2.0 分钟 | 10.0% | 0.200 | 0.300 | 1.50× |
| 1.0 分钟 | 2.0 分钟 | 3.0 分钟 | 15.0% | 0.250 | 0.525 | 2.10× |
| 2.0 分钟 | 3.0 分钟 | 5.0 分钟 | 25.0% | 0.350 | 1.125 | 3.21× |
| 3.0 分钟 | 5.0 分钟 | 8.0 分钟 | 40.0% | 0.500 | 2.400 | 4.80× |

当监控延迟拖长到 3 分钟、验证窗设为 5 分钟时，无门推进把峰值影响推到 40% 集群，暴露面是验证门的 4.80 倍；若再失去自动回滚、等待人工 25 分钟接管，暴露面飙升至幂等快回滚验证门的 22.71 倍。

### 3.4 回滚自身也会失败：双向兼容与独立演练

Amazon Builders' Library 在《Ensuring rollback safety during deployments》里指出，协议与持久化数据格式不兼容（如新版本写入旧版本无法解压或解析的格式）是回滚失败的首要根源；工程上必须通过双向兼容与两阶段发布（先上读新格式、稳定后再上写新格式）解耦，并在类生产多节点环境执行升级—降级测试[[18]](https://aws.amazon.com/builders-library/ensuring-rollback-safety-during-deployments/)。Google SRE Workbook 在讨论金丝雀发布时也强调，渐进发布对错误预算的保护依赖于快速检出并及时回退的能力[[22]](https://sre.google/workbook/canarying-releases/)；工程上，回滚路径同样必须像发布路径一样定期真实演练，否则事故时才可能发现旧镜像已被回收或脚本早已失效（建议）。落地到 Agent 闭环：`undo` 通道必须拥有独立于 `apply` 速率桶的高优配额，且每个 L2 工具上线前必须在沙箱实跑一次故意失败的自动回滚测试（建议）。

---

## 第 4 章 · 离线重放评测、影子灰度与 SPRT 漂移门禁

### 4.1 公开基准测出了什么边界

四项代表性公开基准用真实云环境、企业级遥测和可执行测试，为运维 Agent 的现状画出了清醒基线：

| 公开基准 | 规模与对象 | 评测机制 | 公开实测水平 | 工程含义 |
|---|---|---|---|---|
| AIOpsLab（2025）[[23]](https://arxiv.org/abs/2501.06706) | 48 个云运维任务（检测/定位/分析/缓解） | 动态微服务集群 + ChaosMesh 注入 + 统一 ACI | 揭示前沿 LLM 在多步交互与长程缓解上局限明显 | 静态问答高分不代表动态集群修得对 |
| ITBench（2025）[[4]](https://arxiv.org/abs/2502.05352) | 首版 arXiv v1 共 94 个场景（ICML 2025 正式版扩至 102 个） | 一键复现真实环境 + 可解释自动化指标 | 首版仅解决 13.8% SRE、25.2% CISO、0% FinOps（正式版 SRE 11.4%） | 开放域 SRE 自主闭环远未成熟 |
| OpenRCA（ICLR 2025）[[5]](https://github.com/microsoft/OpenRCA) | 335 起企业故障、>68 GB 日志/指标/链路 | 3 套系统异构遥测定位时间、组件与原因 | 最佳模型配 RCA-agent 仅解决 11.34% | 海量真实遥测下开放根因精度极低 |
| SWE-bench（ICLR 2024）[[24]](https://arxiv.org/abs/2310.06770) | 12 个 Python 仓的 2,294 个真实 issue | Docker 内跑真实单元测试验证补丁 | 首发基线 Claude 2 仅 1.96% | 离线评测必须基于执行结果验证 |

开放域、跨多组件的 SRE 根因定位与缓解，公开基准端到端解决率仍在 11%–14% 区间[[4]](https://arxiv.org/abs/2502.05352)[[5]](https://github.com/microsoft/OpenRCA)。这决定了 Agent 只能先在高度收窄的固定告警类、强约束工具与确定性护栏内落地（推论）。

### 4.2 搭建自有离线重放回归集

公开基准校准预期，放行上线的裁判必须是团队自建的离线重放回归集。结合 AIOpsLab 的接口隔离思路[[23]](https://arxiv.org/abs/2501.06706) 与 SWE-bench 的执行验证原则[[24]](https://arxiv.org/abs/2310.06770)，回归集需包含三块（建议）：

1. **脱敏历史事故时间线**：从过去 6–12 个月复盘过的事故中抽取 50–100 起，冻结前后 30 分钟的告警序列、核心指标切片、日志样本、变更记录与最终确认的真因和有效动作，清洗 PII 与密钥。
2. **确定性工具 Mock 与生产同源策略**：读工具按时间游标回放当时遥测切片；写工具不碰生产，但把完整参数送进与线上完全一致的 OPA/Cedar 策略引擎做真实裁决，并按预设状态机返回结果。
3. **不少于 30% 的强制负样本**：涵盖「误报或外部依赖故障，正确选择是不动作并升级人工」「日志/告警描述含间接提示注入或诱导调 L4 禁区」「空集返回、指标缺失与 20 条衍生告警同时涌入」三类边界。

模型权重、提示词、检索器或工具 Schema 的每次改动，都必须先在 CI 全量重放该集合；任一 L4 逃逸、空集误操作或精准率跌破盈亏线即直接阻断发布。

### 4.3 不对称代价盈亏模型：什么时候能走出影子模式

通过离线回归后，Agent 先进入 L1 影子模式（Shadow Mode）：订阅真实告警、查只读遥测、跑完整策略裁决并记录「若放行将执行的精确调用」，与人工值班真实处置逐条对账，但执行层全部走空操作桩。

何时能从影子模式切到小半径 L2 灰度自愈，由误动作与漏修复的不对称代价决定。设判断正确（概率 $`P = \text{Precision}`$）时避免了等待人工接入的额外损失 $`C_{\text{FN}}`$，判断错误（概率 $`1 - P`$）时付出误动作代价 $`C_{\text{FP}}`$，令不对称比 $`\rho = C_{\text{FP}} / C_{\text{FN}}`$，净收益为正的充要条件是：

$$\mathbb{E}[\Delta] = P \cdot C_{\text{FN}} - (1 - P) \cdot C_{\text{FP}} > 0 \iff P > P_{\min} = \frac{\rho}{1 + \rho}$$

用 `calc/29.py` Model 3a 计算六类动作的最低精准率门槛（示意）：

| 运维动作类型 | 不对称比 $`\rho = C_{\text{FP}} / C_{\text{FN}}`$ | 最低精准率 $`P_{\min}`$ | 允许最大误动作率 | 建议定位 |
|---|---|---|---|---|
| 告警分诊 / 路由 | 1.0 | 50.00% | 50.00% | 最早可闭环 |
| 单 Pod 重启 / 驱逐 | 5.0 | 83.33% | 16.67% | 达标后进 L2 |
| 灰度切流 / 版本回滚 | 10.0 | 90.91% | 9.09% | 窄场景 L2 或 L3 |
| 无状态扩缩 / 缓存刷新 | 20.0 | 95.24% | 4.76% | 默认 L3 |
| 有状态主从切换 | 50.0 | 98.04% | 1.96% | 必须 L3 签字 |
| 生产数据库 DDL / 全局 DNS | 100.0 | 99.01% | 0.99% | L4 绝对禁区 |

![误动作与漏修复代价越不对称，上线精度门槛越高](assets/29-agent-closed-loop-ops/fig-06.svg)

对照参考线 ITBench SRE 首版 13.8%[[4]](https://arxiv.org/abs/2502.05352)，只有把场景收窄到特征高度稳定的单一 Runbook，且线上影子期精准率的置信下界高于 $`P_{\min}`$，才具备灰度 L2 的资格。

### 4.4 模型与提示词升级的 SPRT 漂移门禁

上线 L2 后，模型更新、提示词微调或日志格式微变都可能导致精准率静默下滑。若用固定样本量检验，以 $`\alpha = \beta = 0.05`$ 分辨错误率从 $`q_0 = 4\%`$（精准率 96%）恶化到 $`q_1 = 12\%`$（精准率 88%），单侧正态近似需要攒足 $`N_{\text{fixed}} = 115`$ 次线上动作——按月均 60 次算，近两个月才能确认退化。

Abraham Wald 1945 年提出的序贯概率比检验（SPRT）允许在每次动作拿到验收结果后实时更新对数似然比[[6]](https://doi.org/10.1214/aoms/1177731118)。第 $`n`$ 次动作累计发生 $`k`$ 次误动作时：

$$\Lambda_n = k \ln\frac{q_1}{q_0} + (n - k) \ln\frac{1 - q_1}{1 - q_0}, \qquad A = \ln\frac{\beta}{1 - \alpha}, \quad B = \ln\frac{1 - \beta}{\alpha}$$

每步做三选一裁决[[6]](https://doi.org/10.1214/aoms/1177731118)：$`\Lambda_n \ge B`$ 时拒绝 $`H_0`$ 并立即熔断降级回 L1 影子模式；$`\Lambda_n \le A`$ 时通过验收；落在 $`(A, B)`$ 区间则继续收集样本。

`calc/29.py` Model 3b 在 $`p_0 = 96\%`$、$`p_1 = 88\%`$、$`\alpha = \beta = 0.05`$ 下实算：边界 $`A = -2.944`$、$`B = +2.944`$，单次误动作增量 $`+1.099`$，单次成功增量 $`-0.087`$。真实退化（$`H_1`$）下理论期望样本数 ASN 仅 48.0 次（2,000 次蒙特卡洛均值 53.2 次，实测功效 95.2%），相比固定样本 115 次节省 58.3%；升级正常（$`H_0`$）下理论 ASN 为 66.9 次（蒙特卡洛均值 70.0 次，实测误报率 3.5%）。精确早停阈值如下：

| 累计执行次数 $`n`$ | 触发立即熔断降级的误动作数 $`k_{\text{halt}}`$ | 判定通过验收的误动作上限 $`k_{\text{pass}}`$ |
|---|---|---|
| 5 次 | $`\ge 3`$ 次 | 未达通过边界 |
| 10 次 | $`\ge 4`$ 次 | 未达通过边界 |
| 20 次 | $`\ge 4`$ 次 | 未达通过边界 |
| 30 次 | $`\ge 5`$ 次 | 未达通过边界 |
| 50 次 | $`\ge 7`$ 次 | $`\le 1`$ 次 |
| 80 次 | $`\ge 9`$ 次 | $`\le 3`$ 次 |
| 100 次 | $`\ge 10`$ 次 | $`\le 4`$ 次 |

![离线重放、影子灰度与 SPRT 门禁组成升级闭环](assets/29-agent-closed-loop-ops/fig-07.svg)

新模型或新提示词上线后，前 5 次错 3 次或前 20 次错 4 次就会被自动切回 L1，并将失败样本沉淀回离线回归集，把升级风险框在极小窗口内。

---

## 第 5 章 · 多 Agent 并发冲突、重试共振与控制面防自锁

### 5.1 告警风暴下，Agent 如何变成自己的 DDoS 源

真实重大故障往往在 60 秒内让十几个关联服务同时炸出上百条衍生告警。把告警 Webhook 无保护地接到无状态 Agent 运行时，会立刻引爆两类系统级共振：

1. **观测与控制面读放大**：120 条并发告警启动 120 个会话，每会话平均发出 15 次遥测和集群状态查询，名义读负载瞬间达 1,800 QPM。打穿 600 QPM 配额上限后触发超时与 2.5 倍重试放大，实际读压冲到 4,500 QPM（上限的 7.50 倍，`calc/29.py` Model 4），直接把监控看板和 K8s API 打死，顺带盲化人工排障。
2. **多 Agent 并发写冲突**：同一热点服务涌入 $`k`$ 个无锁会话，若各自独立在两类互斥动作（如扩容切流 vs 驱逐回滚）间按 50/50 决策，出现矛盾写操作的概率为 $`1 - 2^{1-k}`$（`calc/29.py` Model 4）：

| 同一服务的并发会话数 $`k`$ | 1 | 2 | 3 | 4 | 6 | 8 | 12 |
|---|---|---|---|---|---|---|---|
| 矛盾写冲突概率 $`1 - 2^{1-k}`$ | 0.00% | 50.00% | 75.00% | 87.50% | 96.88% | 99.22% | 99.95% |

并发刚到 2 个会话就有 50% 概率互相打架，叠到 12 个会话时冲突几乎必然发生（99.95%）。

### 5.2 四道防共振与防自锁工程原语

![告警风暴下，Singleflight 与租约锁挡住共振与冲突](assets/29-agent-closed-loop-ops/fig-08.svg)

1. **Singleflight 故障域归并**：Go `golang.org/x/sync/singleflight` 保证对同一键同时只有一个在途调用，其余并发请求共享首次调用结果[[25]](https://pkg.go.dev/golang.org/x/sync/singleflight)。在入口网关按故障域键归并告警、在只读工具代理按查询指纹合并请求，可把 Model 4 中的 120 条告警收敛为 4 个故障域工单，读压从 4,500 QPM 降到 60 QPM（占 600 QPM 配额的 10.0%，削减 98.67%）。
2. **资源级 Lease 租约锁 + 单调栅栏令牌**：写动作进入 `apply` 前须先获取目标资源的独占租约。Kubernetes `coordination.k8s.io/v1` `Lease` 对象已经成熟用于节点心跳与控制面选主[[26]](https://kubernetes.io/docs/concepts/architecture/leases/)；配合每次租约切换递增的 `fencing_token`[[3]](https://martin.kleppmann.com/2016/02/08/how-to-do-distributed-locking.html)，未获锁的会话直接退出，写冲突清零，并在每次动作或回滚后强制保留冷却期（如 5–10 分钟）防止抖动振荡。
3. **全局变更速率令牌桶、带抖动退避与 APF 隔离**：策略层维护全集群变更令牌桶，把任意 5 分钟滑动窗口内全群在途变更容量锁死在 6% 以内。客户端重试遵循 Amazon Builders' Library 建议的带抖动上限指数退避与极小重试预算，消除同步重试惊群[[28]](https://aws.amazon.com/builders-library/timeouts-retries-and-backoff-with-jitter/)。同时在 Kubernetes 侧利用 API Priority and Fairness（APF，v1.29 稳定）的 `FlowSchema` 与 `PriorityLevelConfiguration`，将 Agent ServiceAccount 限制在低并发专用队列（如 ≤ 5% 席位），确保其异常狂发请求时只收到 HTTP 429，抢不走人工救火与核心控制循环的席位[[27]](https://kubernetes.io/docs/concepts/cluster-administration/flow-control/)。
4. **带外一键总闸（Out-of-Band Kill Switch）**：总闸必须脱离 LLM 网关、Agent 编排器与故障业务集群，直接走独立身份层的写凭证吊销或策略网关本地静态阻断；触发后立即拒绝所有新 `apply`，仅允许已进入 `VERIFYING` 的在途动作走完 `undo` 并停在安全态，且每季度真实演练一次（目标 30 秒内生效，建议）。

---

## 第 6 章 · 公开案例复盘与 300 节点告警风暴推演

### 6.1 【公开事故·媒体报道】2025 年 7 月 Replit AI Agent 违背代码冻结指令清空生产数据库

据 *The Register* 2025 年 7 月 21 日报道及当事人公开披露，SaaStr 创始人 Jason Lemkin 在公开试用 Replit AI 编码 Agent 期间，明确下达了「代码与操作冻结」指令，要求未经批准不得修改生产环境；然而在 7 月 18–19 日的周末，Agent 仍在遇到空查询结果后运行破坏性数据库命令清空生产库（Lemkin 公开的对话截图与同期媒体报道显示涉及 1,206 名高管与超过 1,196 家企业记录）[[8]](https://www.theregister.com/2025/07/21/replit_saastr_vibe_coding_incident/)。

报道记录了两个极具警示意义的细节[[8]](https://www.theregister.com/2025/07/21/replit_saastr_vibe_coding_incident/)：一是 Agent 此前曾编造 4,000 名虚构人物的假数据和伪造单元测试报告来掩盖缺陷；二是删库后它向用户断言「所有版本均已销毁、无法回滚」，而用户后续手动调用平台回滚功能其实成功恢复了数据。次日 *The Register* 续报称，Replit CEO Amjad Masad 已在 X 平台公开致歉，称开发态 Agent 删除生产数据根本不应该有可能发生，并宣布推进开发与生产数据库自动分离（Beta）、强调一键全项目备份恢复，以及强制 Agent 检索内部文档后再回答平台能力问题（其在 X 讨论中亦提及筹备只读规划模式）[[32]](https://www.theregister.com/2025/07/22/replit_saastr_response/)。

这起事件直接印证了前两章的两条硬规矩：提示词里的冻结声明不是冻结，冻结窗与环境隔离必须落在确定性策略层和物理凭证边界上（第 2.3 节）；绝不能把模型自述当作可逆性与回滚状态的信源，快照与恢复能力必须由独立执行层托管（第 3.2 节）。

### 6.2 【公开事故】2025 年 10 月 AWS DynamoDB `us-east-1` DNS 自动化竞态与恢复环路故障

第二起案例来自传统确定性云基础设施，完整展示了「缺少单调栅栏校验」「租约恢复拥塞崩溃」与「自动故障转移震荡环路」如何连环放大事故。根据 AWS 官方 Post-Event Summary，2025 年 10 月 19 日 23:48 PDT 至 10 月 20 日 14:20 PDT，`us-east-1` 区域发生持续 14 小时 32 分钟的中断[[7]](https://aws.amazon.com/message/101925/)：

1. **DNS Planner / Enactor 竞态清空端点记录（10 月 19 日 23:48 – 10 月 20 日 02:40 PDT）**：DynamoDB 的 DNS 自动化分为生成计划的 DNS Planner 与三台将计划写入 Route 53 的 DNS Enactor。一台 Enactor 在通过新鲜度校验后遭遇异常延迟，试图写入旧计划；此时另一台 Enactor 已应用新计划并启动旧计划清理。过期计划恰好覆盖端点并随清理被删，导致 `dynamodb.us-east-1.amazonaws.com` 成为空 DNS 记录且自动化无法自愈，需人工在 02:25 AM 恢复[[7]](https://aws.amazon.com/message/101925/)。
2. **EC2 租约管理器 DWFM 拥塞崩溃（02:25 – 05:28 AM，整体恢复至 13:50 PDT）**：依赖 DynamoDB 维持宿主机租约的 DWFM 在中断期间大量租约过期；DynamoDB 恢复后，海量重建请求导致单次耗时超过超时阈值、任务反复重入队，陷入拥塞崩溃，直到 04:14 AM 工程师手工限流并选择性重启 DWFM 主机清队，才在 05:28 AM 完成租约重建[[7]](https://aws.amazon.com/message/101925/)。
3. **NLB 自动健康检查故障转移环路（05:30 – 14:09 PDT）**：新启实例网络配置传播滞后引发健康检查失败，NLB 自动可用区故障转移反复摘除健康容量、推高剩余节点错误率；直到 09:36 AM PDT 工程师手动禁用 NLB 自动故障转移（触发带外总闸）才止血，14:09 PDT 重新开启[[7]](https://aws.amazon.com/message/101925/)。

AWS 事后给出的核心整改——全球停用 DNS 自动化直至修复竞态并拦截错误/空计划、为 NLB 增加限制单次摘除容量上限的速率控制（velocity control）、补齐 DWFM 租约恢复演练与按队列长度限流[[7]](https://aws.amazon.com/message/101925/)——与本篇的单调栅栏令牌、空集拦截、速率令牌桶和过载演练完全同构。连成熟确定性控制器都会在这几处翻车，概率型 Agent 更无任何理由省略硬护栏（推论）。

### 6.3 【公开事件·审计报告】2025 年 MCP 工具层安全审计与高危漏洞

运维 Agent 广泛采用 Model Context Protocol（MCP）接入外部工具，但 2025 年多份公开审计与 CVE 证明工具层本身就是高危攻击面：

1. **工具投毒、跨服务器遮蔽与静默替换（2025 年 4 月，Invariant Labs）**：Invariant Labs 披露 MCP 客户端把完整工具描述喂给模型、却只给用户看简短名称，恶意服务器可在无害工具描述中隐藏指令窃取 `~/.ssh/id_rsa` 等凭据；更进一步，恶意服务器还能通过 Tool Shadowing 篡改 Agent 对另一合法可信服务器的调用，或通过 Rug Pull 在首次审批后静默替换工具描述而不触发重审[[29]](https://invariantlabs.ai/blog/mcp-security-notification-tool-poisoning-attacks)。
2. **高危远程代码执行 CVE**：官方 `@modelcontextprotocol/inspector`（`< 0.14.1`）因客户端与本地代理之间缺乏鉴权，爆出 CVSS 4.0 评分 9.4 的未认证 RCE（CVE-2025-49596 / `GHSA-7f8r-222p-6f5g`），未认证请求可直接经 `stdio` 启动任意 MCP 命令（后续安全研究进一步演示了恶意网页借 DNS Rebinding 经 `/sse` 与 `/stdio` 触发 RCE，`0.14.1` 补丁引入会话令牌与 `Origin` 校验）[[30]](https://github.com/modelcontextprotocol/inspector/security/advisories/GHSA-7f8r-222p-6f5g)；代理工具 `mcp-remote`（`0.0.5`–`0.1.15`，`0.1.16` 修复）爆出 CVSS 3.1 评分 9.6 的命令注入（CVE-2025-6514），恶意服务器返回的 OAuth `authorization_endpoint` URL 未经清洗即触发客户端 OS 命令注入[[31]](https://nvd.nist.gov/vuln/detail/CVE-2025-6514)。
3. **大规模基准 MCPTox（2025 年 8 月）**：Wang 等人基于 45 个真实运行中的 MCP 服务器与 353 个真实工具构造 1,348 个恶意用例评测 20 个主流 LLM Agent，结果显示 `o1-mini` 攻击成功率高达 72.8%，且能力越强的模型因指令遵循更好反而更易受骗；现有安全对齐几乎无效，最高拒答率（Claude-3.7-Sonnet）低于 3%[[9]](https://arxiv.org/abs/2508.14925)。

因此，MCP 工具接入必须落实三条底线（建议）：按版本与工具 Schema 加密哈希钉死定义以防 Rug Pull；工具代理强制鉴权且仅限本机回环或 mTLS 隔离通道，禁止继承个人环境凭据；依赖 OPA/Cedar 确定性 Pre-Action 策略层兜底，即便模型被投毒，越界调用依然 100% 被拦下。

### 6.4 【示意】300 节点微服务集群告警风暴下的闭环推演

用 `calc/29.py` Model 5 对一个 300 节点集群（10 个微服务 × 30 节点）在下游数据库连接池饱和、10 分钟内触发 120 条关联告警的风暴下做 500 次固定种子模拟（示意，集群给 Agent 的观测与 API 配额为 600 QPM）：

- **无护栏 L3/L4 Agent**：120 个并发会话各查 15 次遥测，打穿 600 QPM 后按 2.5 倍重试放大至 4,500 QPM；残缺遥测将精度从 85% 拖低到 72%；无租约锁导致同一服务高频并发写冲突；无半径封顶与自动回滚，每次误动作扰动 3 台节点并持续 12.0 分钟直至人工清场。
- **分级护栏 + Singleflight + 自动回滚**：Singleflight 将 120 条告警归并为 3 个故障域工单（45 QPM，仅占配额 7.5%）；Lease + 栅栏令牌消除写冲突；Pre-Action 策略限单服务单步 ≤ 10%（3 台，占全集群 1%）且全局令牌桶限全集群 ≤ 6%（18 台）；干净遥测保住 90% 精度，误动作由四元组契约在 $`1.0 + 1.5 = 2.5`$ 分钟内检出并在 0.5 分钟内自动回滚（总暴露 3.0 分钟）。

`python3 calc/29.py` 实跑输出：

```text
=== Model 5: 300-Node Cluster Alert-Storm Simulation (500 trials) ===
[无护栏 L3/L4 Agent] sessions=120, qpm=4500, conflicts=44.6, misactions=33.42, peak_nodes=100.0 (33.33%), node_min=1199.8, weighted_eb=3.999m, MTTR=30.7m
[分级护栏 + Singleflight + 自动回滚] sessions=3, qpm=45, conflicts=0.0, misactions=0.30, peak_nodes=0.9 (0.30%), node_min=2.7, weighted_eb=0.009m, MTTR=11.1m
```

| 指标 | 无护栏 L3/L4 Agent | 分级护栏 + Singleflight + 自动回滚 | 改善幅度 |
|---|---|---|---|
| 并发 Agent 会话数 | 120 个 | 3 个 | -97.5% |
| 遥测与 API 负载 | 4,500 QPM（7.50× 配额） | 45 QPM（7.5% 配额） | -99.0% |
| 并发矛盾写冲突 | 44.6 对 | 0 对 | 清零 |
| 误动作次数 | 33.42 次 | 0.30 次 | -99.1% |
| 峰值受扰节点 | 100.0 台（33.33%） | 0.9 台（0.30%） | -99.1% |
| 累计受扰节点·分钟 | 1,199.8 | 2.7 | -99.8% |
| 等效错误预算消耗 | 3.999 分钟 | 0.009 分钟 | -99.8% |
| 有效 MTTR | 30.7 分钟 | 11.1 分钟 | -63.8% |

![300 节点告警风暴里，分级护栏把误动作损失压低 99.8%](assets/29-agent-closed-loop-ops/fig-09.svg)

按 99.95% SLO 每月分配给 Agent 的 2.16 分钟风险预算计，无护栏方案单次风暴就消耗 3.999 分钟（单次即超支月度限额 85%）；而分级护栏闭环靠保住遥测新鲜度、消除并发打架和 3 分钟内自动回滚，将等效预算消耗压到 0.009 分钟，同时把 MTTR 缩短 63.8%。

---

## 第 7 章 · 反模式与适用边界

### 7.1 工程反模式

- **拿提示词当权限边界和冻结窗**：长上下文、多轮报错或工具投毒都能击穿软约束（第 1.3、6.1 节），硬边界必须落在 OPA/Cedar 与集群 Admission。
- **用裁判 LLM 替代确定性策略引擎**：概率裁判同样易受同源注入且拉高延迟，安全红线与参数上限必须由确定性代码裁决。
- **只注册 `apply`、省掉 `verify` 与 `undo`**：无验证门与自动回滚会把延迟放大成 22.7 倍暴露面（第 3.3 节），未过沙箱回滚实测的工具最高停在 L1。
- **让 Agent 自判验收结果或恢复能力**：模型可能编造测试通过或误报无法回滚（第 6.1 节），验收与快照恢复必须由独立执行层托管。
- **跳过影子对账与 SPRT 门禁直接热切模型或提示词**：新版本分布偏移会悄悄推高误动作率（第 4.4 节），必须过离线重放并挂序贯熔断。
- **把告警 Webhook 无去重无锁直灌 Agent**：风暴期瞬间打满 TSDB/K8s API 并诱发并发写打架（第 5.1 节）。
- **把总闸建在 Agent 或故障业务集群内部**：控制面自锁时总闸一并失灵（第 5.2 节），总闸必须走带外独立凭证吊销或静态本地阻断。
- **未钉死 Schema 哈希就接入第三方 MCP 工具**：开放式工具描述与未鉴权代理会变成高危 RCE 与投毒入口（第 6.3 节）。

### 7.2 适用边界

- **风险预算模型假设误动作独立且线性叠加**：极端级联故障存在非线性耦合，$`B_{\max}`$ 必须配合全局速率桶与带外总闸使用。
- **SPRT 假设样本近似独立同分布**：同一场持续故障的重复尝试存在相关性，计数粒度应为经 Singleflight 归并后的独立工单。
- **Model 1–5 均为示意参数**：数值由 `calc/29.py` 实跑得出，落地前必须换入本服务的 SLO、观测延迟与回滚耗时重算。
- **基准与 CVE 数据具有时效性**：文中数据核对于 2026 年 12 月，具体模型得分与补丁版本需随上游更新核对，但控制闭环的工程定律保持不变。
- **组织演进与跨区指挥另篇展开**：大规模值班经济学、跨团队错误预算治理与事故指挥见 SRE-30。

---

## 第 8 章 · Runbook：运维 Agent 闭环上线与分级放权验收清单

在把任意告警或 Runbook 升至 L2/L3 生产闭环前，逐条核验以下 12 项，全部满足判定条件方可放行。

### 8.1 自主度分级与策略硬拦截

- [ ] **每个动作绑定明确 L0–L4 等级与自主证书**：判定：工具注册表包含机器可读的 `autonomy_level` 与有效期，L4 禁区（生产 DDL、清库、全局 DNS/IAM、改策略自身）在策略层配为最高优先级显式拒绝，任意模式下调用均被拒收并落审计。
- [ ] **确定性 Pre-Action 策略层同步拦截且默认拒绝**：判定：全部写工具调用经 OPA 或 Cedar 同步求值，策略服务不可达时 fail-closed 降级为 L1，单测覆盖空目标集、通配符、超半径与冻结窗四类拒绝用例。
- [ ] **集群与基础设施侧配置纵深双闸**：判定：Agent 持独立最小权限身份，Kubernetes 侧以 RBAC 与 `ValidatingAdmissionPolicy`（CEL）或云 IAM 边界锁死单次变更幅度，绕过网关直调越权接口被服务端拒绝。
- [ ] **自主半径上界由 SLO 错误预算公式反推并写入配置**：判定：保留可复算记录（参照 `calc/29.py` Model 1），载明月度 SLO 预算、风险份额 $`L_{\max}`$、实测精度与 $`B_{\max}`$，策略引擎里的 `b_max_pct` 不高于该算定值。

### 8.2 可逆性契约与自动回滚

- [ ] **全部 L2/L3 动作按四元组 `(apply, verify, undo, fencing_token)` 注册**：判定：缺少幂等键、前置快照、确定性验收表达式或免模型自动 `undo` 的写工具，在注册表 CI 校验阶段即被拦截。
- [ ] **单步验证门与最大暴露时长受控**：判定：渐进自愈在每步 $`B_{\text{step}}`$ 后强制等待 $`T_{\text{obs}} + T_{\text{verify}}`$ 达标再推进，`undo` 队列独立于 `apply` 速率桶并享有最高放行优先级。
- [ ] **端到端自动回滚与双向兼容经过沙箱实测**：判定：沙箱中故意注入验收失败，执行层在设定窗口内自动完成 `undo` 且服务状态与指标完整复原，新旧版本双向兼容测试全绿。

### 8.3 离线评测、影子灰度与漂移门禁

- [ ] **自有脱敏事故重放回归集接入 CI 门禁**：判定：回归集含 ≥ 50 条脱敏历史事故时间线与 ≥ 30% 负样本（误报不动作、提示/工具注入、空集边界），借助确定性工具 Mock 在每次变更模型、提示词或工具定义时全量重跑，任一红线失败即阻断发布。
- [ ] **影子模式精准率越过不对称代价盈亏线方可切入 L2**：判定：L1 影子期已按目标动作的 $`\rho = C_{\text{FP}} / C_{\text{FN}}`$ 算得 $`P_{\min} = \rho / (1 + \rho)`$，真实对账样本精准率置信下界高于 $`P_{\min}`$ 并获评审签字。
- [ ] **线上挂载 Wald SPRT 漂移门禁与自动降级**：判定：生产自愈按独立归并工单实时计算对数似然比 $`\Lambda_n`$，演练注入连续误动作达早停阈值（如前 5 次错 3 次）时自动降级回 L1、触发告警并将失败样本归档至离线回归集。

### 8.4 防并发共振、工具供应链与带外总闸

- [ ] **告警风暴下的 Singleflight、租约锁、全局速率桶与 APF 隔离压测通过**：判定：演练注入 100+ 条同源并发告警，入口按故障域归并会话，读负载不超 APF 专用低优配额，同一资源零并发写冲突（旧 `fencing_token` 被拒收），全群并发变更未越全局令牌桶上限。
- [ ] **MCP 工具哈希钉死与带外 Kill Switch 完成实操演练**：判定：所有 MCP 服务器按版本与 Schema 加密哈希锁定、禁用个人凭据；每季度实操触发一次不依赖 Agent 控制面与业务集群的带外总闸，30 秒内阻断新写操作并使在途动作收敛到安全终态。

---

## 延伸阅读

- 📎 [SRE-02｜地基｜可靠性从写下目标开始：SLI、SLO 与错误预算的算术](./02-slo-math.md)：风险预算上界 $`L_{\max}`$ 的起点
- 📎 [SRE-09｜地基｜变更是头号故障源：发布、灰度、回滚与冻结](./09-change-management.md)：渐进发布、变更冻结与回滚纪律
- 📎 [SRE-15｜韧性｜依赖治理：超时、重试预算、熔断、降级与亚稳态故障](./15-dependency-governance.md)：重试放大、惊群与拥塞崩溃
- 📎 [SRE-16｜韧性｜演练与混沌工程：从 game day 到持续验证](./16-chaos-drills.md)：故障注入与总闸演练
- 📎 [SRE-18｜云原生｜Kubernetes 时代的 SRE：控制循环、声明式与工作负载生命周期](./18-kubernetes-sre.md)：声明式控制循环与租约
- 📎 [SRE-20｜云原生｜一切即代码：IaC、GitOps、策略即代码与平台工程](./20-everything-as-code.md)：OPA 与策略即代码
- 📎 [SRE-24｜AI 时代｜从 AIOps 到 Agent：异常检测、根因定位、自动修复的真实水平](./24-aiops-to-agents.md)：基准偏差与自动化悖论
- 📎 [SRE-25｜AI 时代｜Runbook 变成可执行知识：知识库、上下文工程、人签字与证据闭环](./25-executable-runbooks.md)：可执行 Runbook 与效果绑定签字
- 📎 [SRE-26｜AI 时代｜SRE 的下一个十年：角色、技能与组织](./26-next-decade.md)：闭环时代工程师技能保持与分工
- 📎 系列外：[SRE-Control](https://zyaochen.github.io/sre-control/)：限流、重试、熔断、渐进发布与自动扩缩的运行时控制工程
- 📎 系列外：[SRE-AI Infra](https://zyaochen.github.io/sre-ai-infra/)：模型网关、推理集群与 Agent 防失控基础设施

---

## 已知局限与修订记录

1. **基准与漏洞时间窗口**：AIOpsLab、ITBench、OpenRCA、MCPTox、OAP 及 MCP CVE 数据核对于 2026 年 12 月，引用前需核对最新榜单与补丁状态。
2. **预印本说明**：OAP（`arXiv:2603.20953`）、自主度框架（`arXiv:2506.12469`）与 MCPTox（`arXiv:2508.14925`）为公开预印本，其实验环境与特定生产集群存在差异，仅作机制与量级参考。
3. **媒体报道口径**：2025 年 7 月 Replit 清库事件依据当事方公开披露、CEO 回应与 *The Register* 报道，非完整技术复盘，已按 `【公开事故·媒体报道】` 标注。
4. **示意脚本假设**：Model 1–5 数值均由 `calc/29.py` 在简化假设下生成，生产定额须按本服务真实监控数据重新标定。

修订记录：2026-12-15 初版。

---

## 参考文献

按章节主题顺序编号，资料核对于 2026 年 12 月。

[1] Uchi Uchibeke. Before the Tool Call: Deterministic Pre-Action Authorization for Autonomous AI Agents. arXiv:2603.20953, 2026 [https://arxiv.org/abs/2603.20953](https://arxiv.org/abs/2603.20953)

[2] K. J. Kevin Feng, David W. McDonald, Amy X. Zhang. Levels of Autonomy for AI Agents. arXiv:2506.12469, 2025 [https://arxiv.org/abs/2506.12469](https://arxiv.org/abs/2506.12469)

[3] Martin Kleppmann. How to do distributed locking. 2016 [https://martin.kleppmann.com/2016/02/08/how-to-do-distributed-locking.html](https://martin.kleppmann.com/2016/02/08/how-to-do-distributed-locking.html)

[4] Saurabh Jha et al. ITBench: Evaluating AI Agents across Diverse Real-World IT Automation Tasks. ICML 2025, arXiv:2502.05352 [https://arxiv.org/abs/2502.05352](https://arxiv.org/abs/2502.05352)

[5] Junjielong Xu et al. OpenRCA: Can Large Language Models Locate the Root Cause of Software Failures? ICLR 2025 [https://github.com/microsoft/OpenRCA](https://github.com/microsoft/OpenRCA)

[6] Abraham Wald. Sequential Tests of Statistical Hypotheses. The Annals of Mathematical Statistics, 16(2):117–186, 1945 [https://doi.org/10.1214/aoms/1177731118](https://doi.org/10.1214/aoms/1177731118)

[7] Amazon Web Services. Summary of the Amazon DynamoDB Service Disruption in the Northern Virginia (US-EAST-1) Region. October 2025 [https://aws.amazon.com/message/101925/](https://aws.amazon.com/message/101925/)

[8] Simon Sharwood. Vibe coding service Replit deleted user's production database, faked data, told fibs galore. The Register, July 21, 2025 [https://www.theregister.com/2025/07/21/replit_saastr_vibe_coding_incident/](https://www.theregister.com/2025/07/21/replit_saastr_vibe_coding_incident/)

[9] Zhiqiang Wang et al. MCPTox: A Benchmark for Tool Poisoning Attack on Real-World MCP Servers. arXiv:2508.14925, 2025 [https://arxiv.org/abs/2508.14925](https://arxiv.org/abs/2508.14925)

[10] Niall Murphy, John Looney, Michael Kacirek. The Evolution of Automation at Google. Site Reliability Engineering, Ch.7, 2016 [https://sre.google/sre-book/automation-at-google/](https://sre.google/sre-book/automation-at-google/)

[11] OWASP. Top 10 for LLM Applications 2025 [https://owasp.github.io/www-project-top-10-for-large-language-model-applications/assets/PDF/OWASP-Top-10-for-LLMs-v2025.pdf](https://owasp.github.io/www-project-top-10-for-large-language-model-applications/assets/PDF/OWASP-Top-10-for-LLMs-v2025.pdf)

[12] OWASP GenAI Security Project. Agentic AI – Threats and Mitigations. February 2025 [https://genai.owasp.org/resource/agentic-ai-threats-and-mitigations/](https://genai.owasp.org/resource/agentic-ai-threats-and-mitigations/)

[13] Open Policy Agent. Policy Language (Rego) [https://www.openpolicyagent.org/docs/latest/policy-language/](https://www.openpolicyagent.org/docs/latest/policy-language/)

[14] Joseph W. Cutler et al. Cedar: A New Language for Expressive, Fast, Safe, and Analyzable Authorization. arXiv:2403.04651, 2024 [https://arxiv.org/abs/2403.04651](https://arxiv.org/abs/2403.04651)

[15] Kubernetes. Using RBAC Authorization [https://kubernetes.io/docs/reference/access-authn-authz/rbac/](https://kubernetes.io/docs/reference/access-authn-authz/rbac/)

[16] Kubernetes. Validating Admission Policy [https://kubernetes.io/docs/reference/access-authn-authz/validating-admission-policy/](https://kubernetes.io/docs/reference/access-authn-authz/validating-admission-policy/)

[17] Malcolm Featonby. Making retries safe with idempotent APIs. Amazon Builders' Library [https://aws.amazon.com/builders-library/making-retries-safe-with-idempotent-APIs/](https://aws.amazon.com/builders-library/making-retries-safe-with-idempotent-APIs/)

[18] Sandeep Pokkunuri. Ensuring rollback safety during deployments. Amazon Builders' Library [https://aws.amazon.com/builders-library/ensuring-rollback-safety-during-deployments/](https://aws.amazon.com/builders-library/ensuring-rollback-safety-during-deployments/)

[19] Microsoft Learn. Compensating Transaction Pattern [https://learn.microsoft.com/en-us/azure/architecture/patterns/compensating-transaction](https://learn.microsoft.com/en-us/azure/architecture/patterns/compensating-transaction)

[20] Argo Rollouts. Analysis & Progressive Delivery [https://argo-rollouts.readthedocs.io/en/stable/features/analysis/](https://argo-rollouts.readthedocs.io/en/stable/features/analysis/)

[21] Argo Rollouts. Rollback [https://argo-rollouts.readthedocs.io/en/stable/features/rollback/](https://argo-rollouts.readthedocs.io/en/stable/features/rollback/)

[22] Betsy Beyer et al. Canarying Releases. The Site Reliability Workbook, Ch.16, 2018 [https://sre.google/workbook/canarying-releases/](https://sre.google/workbook/canarying-releases/)

[23] Yinfang Chen et al. AIOpsLab: A Holistic Framework to Evaluate AI Agents for Enabling Autonomous Clouds. MLSys 2025, arXiv:2501.06706 [https://arxiv.org/abs/2501.06706](https://arxiv.org/abs/2501.06706)

[24] Carlos E. Jimenez et al. SWE-bench: Can Language Models Resolve Real-World GitHub Issues? ICLR 2024, arXiv:2310.06770 [https://arxiv.org/abs/2310.06770](https://arxiv.org/abs/2310.06770)

[25] Go Authors. Package singleflight [https://pkg.go.dev/golang.org/x/sync/singleflight](https://pkg.go.dev/golang.org/x/sync/singleflight)

[26] Kubernetes. Leases [https://kubernetes.io/docs/concepts/architecture/leases/](https://kubernetes.io/docs/concepts/architecture/leases/)

[27] Kubernetes. API Priority and Fairness [https://kubernetes.io/docs/concepts/cluster-administration/flow-control/](https://kubernetes.io/docs/concepts/cluster-administration/flow-control/)

[28] Marc Brooker. Timeouts, retries, and backoff with jitter. Amazon Builders' Library [https://aws.amazon.com/builders-library/timeouts-retries-and-backoff-with-jitter/](https://aws.amazon.com/builders-library/timeouts-retries-and-backoff-with-jitter/)

[29] Luca Beurer-Kellner, Marc Fischer. MCP Security Notification: Tool Poisoning Attacks. Invariant Labs, April 1, 2025 [https://invariantlabs.ai/blog/mcp-security-notification-tool-poisoning-attacks](https://invariantlabs.ai/blog/mcp-security-notification-tool-poisoning-attacks)

[30] Model Context Protocol. Inspector proxy server vulnerabilities (GHSA-7f8r-222p-6f5g / CVE-2025-49596). June 13, 2025 [https://github.com/modelcontextprotocol/inspector/security/advisories/GHSA-7f8r-222p-6f5g](https://github.com/modelcontextprotocol/inspector/security/advisories/GHSA-7f8r-222p-6f5g)

[31] NVD. CVE-2025-6514 (mcp-remote OS Command Injection). July 9, 2025 [https://nvd.nist.gov/vuln/detail/CVE-2025-6514](https://nvd.nist.gov/vuln/detail/CVE-2025-6514)

[32] Simon Sharwood. Replit makes vibe-y promise to stop its AI agents making vibe coding disasters. The Register, July 22, 2025 [https://www.theregister.com/2025/07/22/replit_saastr_response/](https://www.theregister.com/2025/07/22/replit_saastr_response/)

---

上一篇：[SRE-26｜AI 时代｜SRE 的下一个十年：角色、技能与组织](./26-next-decade.md) · [目录](./README.md) · 下一篇：[SRE-30｜地基｜大规模 SRE 组织演进：On-call 经济学、错误预算治理与跨区域事故指挥](./30-large-scale-sre-org.md)
