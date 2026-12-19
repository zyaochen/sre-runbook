# SRE-32｜AI 时代｜多 Agent 故障仲裁、拜占庭防欺骗与人机主权交接

> 当运维自动化从单一闭环 Agent 演进为由网络、数据库、编排与安全多个专家组成的多 Agent 协同舰队时，工程瓶颈发生质变：同源大模型的共享偏置、共享遥测盲区与对话迎合效应，会让多数投票撞上共模失效地板；多轮语言辩论耗去几十秒却产不出半比特新的外部事实；一旦日志或工具返回混入间接提示注入，单个拜占庭节点就能借不对称代价杠杆撬动主库重启或安全策略放宽；而当静默自治消化掉九成九的日常告警后，人类值班员陷入橡胶图章审批与技能退化，待推理控制面与生产业务同域宕机时，整套应急体系会因循环依赖瞬间失明。
>
> 本篇衔接 [SRE-29](./29-agent-closed-loop-ops.md) 的单 Agent 权限拦截与可逆执行基座，围绕可复算的五组量化模型（`calc/32.py`）与 14 项验收清单，构建多 Agent 时代的四道工程防线：异构冗余与共模地板核算、基于香农信息增益的只读证伪探针与确定性仲裁状态机、拜占庭防欺骗与不对称代价证据门槛，以及主动核验交接、Simplex 安全包络与零 LLM 应急接管体系。公开资料核对于 2026 年 12 月。

## 核心结论

- **同构多 Agent 投票存在不可逾越的共模地板，异构冗余远胜堆砌同类副本**：依据 Knight 与 Leveson 的多版本共因失效实证[[1]](https://doi.org/10.1109/TSE.1986.6312924)及 IEC 61508 / Fleming $`\beta`$ 因子模型[[2]](https://doi.org/10.1016/0951-8320%2891%2990104-F)，单路诊断错误率 $`p = 15.0\%`$ 时（示意），同构模型叠加共享遥测与知识库（$`\beta = 0.35`$）把群体误差锁死在 5.25% 地板之上——扩至 7 路多数决仍高达 5.49%，达到朴素独立假设（1.21%）的 4.53 倍；改用跨模型家族、确定性规则与独立遥测视角的异构组合（$`\beta = 0.05`$），仅 5 路即压至 3.04%，直接胜过 7 路同构（`calc/32.py` Model 1）。
- **用只读证伪探针替代多轮语言辩论，耗时降六成且误动作压低八十余倍**：面对两互斥假设与 10% 未知根因（先验熵 1.369 bits，示意），3 路同构 Agent 三轮辩论耗时 54.0 秒、新增外部信息 0.000 bits，误动作率高达 29.01%；改由确定性仲裁器调度正交只读探针，单次探针在 16.5 秒注入 0.761 bits 并配合 `UNRESOLVED -> SAFE_CONTAINMENT` 将误动作压至 5.60%；双阶段正交探针加 95% 后验门耗时 21.0 秒（快 61.1%）、信息增益 1.044 bits，误动作骤降至 0.34%——较三轮辩论低 84.3 倍、较单 Agent 低 112.8 倍（`calc/32.py` Model 2）。
- **投毒概率越过 2% 即反转，破坏性修复的期望损失远超根因无关安全止损**：即便诚实精准率高达 96%（$`e_0 = 4.0\%`$，示意），重启主库或放宽防火墙等 B 类破坏性写入在误判与投毒下造成 90 至 240 分钟等效停机，而切流、限流、降级等 A 类止损始终将损失锁在 12.0 至 13.8 分钟，两条曲线在 $`q^* = 2.01\%`$ 处反转。在同一带外证据 $`D`$ 上做一致贝叶斯条件化后，当 $`q = 10\%`$ 时破坏性修复损失达 30.70 分钟（2.44 倍），需独立带外证据似然比 $`\Lambda^* \ge 3.62`$ 方可解锁；$`q = 30\%`$ 时达 77.21 分钟（5.59 倍），门槛升至 $`\Lambda^* \ge 12.79`$（`calc/32.py` Model 3）。
- **静默自治逼近 99.5% 会系统性瓦解人类审批防线，须以主动核验与无 AI 演练对冲**：印证 Bainbridge 自动化铁律[[15]](https://doi.org/10.1016/0005-1098%2883%2990046-8)，月均 1,000 条告警下（示意），静默自愈从 50% 升至 99.5% 使人类月接触量跌至 5 条，被动审批真拦截率从 68.39% 崩至 11.74%，Sev0 接管耗时从 21.5 分钟拉至 50.0 分钟。引入展示反对派意见、确定性爆炸半径与 1 项独立指标核对的主动核验卡片，叠加季度无 AI 手工演练，可将真拦截率拉回至 57.49%（4.90 倍），Sev0 接管稳在 27.4 分钟（`calc/32.py` Model 4）。
- **以 Simplex 安全包络与零 LLM 应急接管切断控制面循环依赖**：借鉴 Lui Sha 的 Simplex 架构[[18]](https://doi.org/10.1109/MS.2001.936213)，多 Agent 仅持 15 秒写租约，一旦越界或推理面失联，确定性安全控制器 15 秒内撤销写凭证并切入静态止损，由零 LLM 依赖离线 CLI 移交人工 ICS。在年均 200 起事故（含 8% 推理面同步故障，示意）测算中，无约束多 Agent 虽有 6.3 分钟常态中位假象，综合 P99 飙至 171.3 分钟、尾部灾难概率 18.40%（纯人工的 5.76 倍）；Simplex 加零 LLM 接管实现综合 P50 8.4 分钟（较纯人工快 3.36 倍）、P99 34.1 分钟（降 80.1%）、尾部灾难概率 0.24%（降 98.7%），年均等效停机缩减 65.4%（`calc/32.py` Model 5）。

---

## 第 1 章 · 多 Agent 故障仲裁与共模失效：为什么同类模型投票不如异构证伪

### 1.1 与 SRE-29 的工程交界：多 Agent 协同引入的四类相变

[SRE-29](./29-agent-closed-loop-ops.md) 构建了单 Agent 闭环控制基座：L0–L4 分级授权、工具调用前 OPA/Cedar 硬拦截、`(apply, verify, undo, fencing_token)` 可逆执行约定、Wald SPRT 漂移校验与告警风暴下的 Singleflight 归并。

现实中，大型分布式故障极少落在单一组件边界内。一次核心交易超时往往同时触发网关 502、跨区丢包、主库行锁堆积、Pod 重启与 WAF 告警。为避免单体上下文窗口过载，工程实践普遍演化出多 Agent 专家舰队（网络、数据库、K8s、变更、安全专家加仲裁编排器）。

Cemri 等人（2025）分析 7 个主流多 Agent 框架上的 1,600 余条轨迹，构建多 Agent 失效分类法 MAST（150 条专家标注轨迹，$`\kappa = 0.88`$），归纳出 14 种失效模式并聚为三类：系统设计缺陷、Agent 间失配与任务验收失效[[3]](https://arxiv.org/abs/2503.13657)。在 SRE 战时排障里，这会集中引爆四类单 Agent 时代未见的新风险：

1. **互斥处置冲突**：数据库 Agent 提议强切主库，网络 Agent 提议摘除可用区流量；两者若各自通过单点策略门同时落地，会在切换交错期制造脑裂。
2. **虚假共识与共模盲区**：多个同底座模型读取同一套延迟监控大盘与过期 Runbook，会在同一类盲区同步犯错，投票反而赋予错判「全票通过」的权威外衣。
3. **拜占庭横向污染**：日志、工单或第三方 MCP 工具中的间接提示注入污染单个专家后，其流畅的高危提案会沿 Agent 通信总线误导编排器。
4. **主权真空与控制面自依赖**：长期静默自治削弱人类接管能力，一旦推理网关随底层故障一同宕机，应急控制面与业务数据面同步失明。

### 1.2 从 N 版本编程到多 Agent 投票：共模失效的经典定律

安全关键软件工程在四十年前就证伪过「同类冗余等于独立容错」。1986 年，Knight 与 Leveson 让 27 名独立程序员按同一规格编写防空检测程序并以 100 万用例交叉实测，以极高显著性否决了独立假设——多个独立版本在同一批边界输入上反复同步出错[[1]](https://doi.org/10.1109/TSE.1986.6312924)。

多 LLM Agent 舰队的共因耦合比独立手写代码更强（推论，呼应 [SRE-03](./03-failure-domains.md) 相关故障域分析），因为它们叠加了五层共享源：同源预训练与对齐权重在罕见内核/协议故障上激活一致错觉；共享 Prometheus/Trace 采集延迟与基数截断盲区；共享过时 CMDB 与检索知识库；RLHF 带来的对话迎合级联——Sharma 等人在五款主流助手上证实，模型面对自信的既有观点会牺牲事实性去迎合，且偏好模型也常偏爱流畅迎合回答[[4]](https://arxiv.org/abs/2310.13548)；以及共享同一推理网关与鉴权基础设施。

### 1.3 定量建模：IEC 61508 $`\beta`$ 因子下的同构地板 vs 异构突破

核电概率风险评估与 IEC 61508 安全标准普遍采用 Fleming 与 Mosleh 体系化的 $`\beta`$ 因子模型量化共因失效[[2]](https://doi.org/10.1016/0951-8320%2891%2990104-F)：将单通道失效率 $`p`$ 拆为共模同时失效 $`p_C = \beta p`$ 与独立通道失效率 $`p_I = (1 - \beta)p`$。奇数规模 $`N`$（多数决门槛 $`k = (N+1)/2`$）下，未发生共模事件且至少 $`k`$ 路独立出错的概率记为 $`P_{\text{ind}}(N, k, p_I)`$（$`\beta = 0`$ 时即退化为朴素独立多数决 $`P_{\text{ind}}(N, k, p)`$），由此得精确系统误判率：

$$
p_I = (1 - \beta) p, \qquad P_{\text{ind}}(N, k, p_I) = \sum_{j=k}^{N} \binom{N}{j} p_I^j (1 - p_I)^{N - j}, \qquad P_{\text{sys}}(N, k, p, \beta) = \beta p + (1 - \beta p) P_{\text{ind}}(N, k, p_I)
$$

无论同类 Agent 堆到多少路，只要 $`p_I < 0.5`$，系统误判率都无法跌破共模地板 $`\beta p`$。用 `calc/32.py` Model 1 对单路诊断错误率 $`p = 15.0\%`$ 精确求解（示意算例），对比朴素独立假设（$`\beta = 0`$）、同构大模型舰队（同模型家族 + 共享遥测 + 共享 RAG，$`\beta = 0.35`$）与异构组合（跨模型家族 + 确定性不变量规则 + 独立遥测视角，$`\beta = 0.05`$）：

| 投票规模 $`N`$（门槛 $`k`$） | 朴素独立假设 $`\beta=0`$ | 同构舰队 $`\beta=0.35`$（地板 5.25%） | 同构相对朴素倍率 | 异构组合 $`\beta=0.05`$（地板 0.75%） | 异构较同构降幅 |
|---|---|---|---|---|---|
| $`N = 1`$（单路基准） | 15.00% | 15.00% | 1.00× | 15.00% | — |
| $`N = 3`$（$`k = 2`$） | 6.08% | 7.78% | 1.28× | 6.22% | -20.0% |
| $`N = 5`$（$`k = 3`$） | 2.66% | 6.00% | 2.26× | 3.04% | -49.3% |
| $`N = 7`$（$`k = 4`$） | 1.21% | 5.49% | 4.53× | 1.75% | -68.1% |

![同构模型投票撞上共模地板，五路异构反超七路同构](assets/32-multi-agent-arbitration-autonomy/fig-01.svg)

图 1 揭示两条硬结论：第一，把同构 Agent 从 3 路扩至 7 路，Token 与遥测开销增至 2.33 倍，误判率却仅从 7.78% 缓降至 5.49%（紧贴 5.25% 地板），达到朴素独立公式（1.21%）的 4.53 倍；若单路错误率降至 $`p = 5.0\%`$，7 路同构（1.75%）更会达到朴素估计（0.019%）的 90.6 倍。第二，把 $`\beta`$ 压至 0.05 后，5 路异构（3.04%）直接击败 7 路同构（5.49%），7 路异构进一步压至 1.75%（较同构降 68.1%）。

### 1.4 生产级异构冗余四标准与分层架构

压低 $`\beta`$ 绝不能靠「同一模型套三套角色扮演提示词」，而必须落地四条正交维度（建议）：

1. **推理范式异构**：高风险仲裁组内至少配置 1 路纯确定性规则/不变量校验器（锁图环检测、BGP/TCP 物理层状态机或依赖图因果传播），不受 LLM 幻觉与提示注入影响。
2. **模型家族异构**：概率专家来自不同训练架构与语料血统，切断权重同源盲区。
3. **观测视角异构**：应用专家看 APM Trace，网络校验器看带外合成拨测与网卡丢包计数，数据库校验器直读系统锁视图，消除单一聚合大盘盲区。
4. **首轮物理盲答**：在全部专家提交结构化假设与原始证据指纹前互不可见彼此结论，从拓扑上切断迎合级联。

![多 Agent 故障处置的裁决权在确定性仲裁层，不在语言共识](assets/32-multi-agent-arbitration-autonomy/fig-02.svg)

图 2 给出了全篇总架构：异构专家层物理上不持有任何写凭证，仅输出结构化假设；确定性仲裁与探针层掌握裁决权，策略门锁死影响半径与租约，侧翼零 LLM 带外通道守住最终主权。

---

## 第 2 章 · 证伪式判别探针与确定性仲裁状态机：把语言辩论降维为只读实验

### 2.1 多轮语言辩论的信息论天花板

Smit 等人对主流多 Agent 辩论（MAD）协议做过系统对比，指出默认辩论策略在准确率上并不稳定优于简单集成或自洽采样，却显著抬高延迟与算力成本且对一致度参数极度敏感[[5]](https://arxiv.org/abs/2311.17371)。放到生产应急窗口，纯语言辩论存在三项硬伤：

- **零新外部信息**：依据香农信息论中的数据处理不等式[[6]](https://doi.org/10.1002/j.1538-7305.1948.tb01338.x)，未向生产环境发起新观测的多轮互驳，永远无法把对话记录对真实根因 $`H`$ 的互信息推高过初始快照所含信息量。
- **修辞与迎合压倒证据**：先发言且因果故事最圆润的 Agent 容易触发其余节点迎合倒戈[[4]](https://arxiv.org/abs/2310.13548)，哪怕其立论基于延迟 90 秒的过期聚合指标。
- **封闭世界盲区**：ITBench 在 94 个真实 IT/SRE 场景上显示前沿模型解决率仍远未达到高信任线[[8]](https://arxiv.org/abs/2502.05352)。当真因落在预设之外的未知类别 $`H_0`$（如云商底层静默丢包、内核缺陷或隐藏证书过期）时，语言辩论几乎从不集体弃权，而是在两个错误假设中硬挑一个「听起来最合理」的替罪羊。

因此仲裁第一纪律是：**假设互斥时立即中止语言互驳，改由确定性仲裁器向生产系统发出一记只读证伪实验（Discriminating Probe）。**

### 2.2 按香农互信息 $`I(H; E)`$ 选择最优只读探针

设竞争假设空间显式包含未知根因 $`\mathcal{H} = \{H_1, H_2, \dots, H_m, H_0\}`$，仲裁器维护一套经预审的**确定性只读探针库** $`\mathcal{E}`$（只读零副作用、确定性代码执行、硬超时 ≤ 5 秒、额外 CPU/DB 开销 < 1%）。遵循 Lindley（1956）贝叶斯最优实验设计[[7]](https://doi.org/10.1214/aoms/1177728069)，仲裁器在延迟预算内挑选单位耗时信息增益最大的探针 $`E^*`$：

$$
E^* = \arg\max_{E \in \mathcal{E}} \frac{I(H; E)}{T(E)}, \qquad I(H; E) = H(H) - H(H \mid E) = \sum_{e} P(e) \sum_{h \in \mathcal{H}} P(h \mid e) \log_2 \frac{P(h \mid e)}{P(h)}
$$

以典型跨层冲突为例：数据库 Agent 主张「订单主库行锁排队（$`H_1`$）」，网络 Agent 主张「跨可用区丢包（$`H_2`$）」，应用层现象同为网关 504 与线程打满。仲裁器无需听两方争辩，先花 4.5 秒执行第一轮低开销只读判别探针 `probe_db_lock_tree`（查主库 `Lock` 阻塞树与最老事务）；若需满足更严苛的 95% 后验门，再花 4.5 秒串行补做第二轮独立正交探针 `probe_net_oob_canary`（带外探针发 20 个轻量化探测包并读网卡丢包计数），两轮验证合计 9.0 秒，加上首轮盲答 12.0 秒总计 21.0 秒且严守 10 秒探针预算上限。若两轮探针双双阴性，贝叶斯后验自动将质量推向未知根因 $`H_0`$，立即揭穿「两位专家都猜错了」的真相。

### 2.3 确定性仲裁状态机与 `UNRESOLVED -> SAFE_CONTAINMENT`

![假设冲突时用只读探针证伪，无法收敛则自动退回安全止损](assets/32-multi-agent-arbitration-autonomy/fig-03.svg)

图 3 状态机（形式化 TLA+/TLC 验证见姐妹书 `VER-18` [《可靠性形式化验证》](https://zyaochen.github.io/reliability-verification/)）锁定五条硬规矩：

1. **冲突锁入 `PROBING`**：异构盲答出现互斥假设或置信度分歧，即锁入 `CONFLICTED -> PROBING`，禁止直接下发任何写操作。
2. **探针预算封顶与异常保守计入**：最多执行 2 轮正交只读探针（总预算 ≤ 10 秒）；超时或权限错误统一按 `e_ambig` 计入，绝不误当作阴性证据。
3. **双门槛解锁 `RESOLVED`**：须同时满足精确贝叶斯后验 $`\max_{i \neq 0} P(H_i \mid E) \ge \tau`$（90% 或 95%）与第 3 章不对称代价似然比 $`\Lambda \ge \Lambda^*`$，方可下发最小可逆修复。
4. **证据不足强制退回 `SAFE_CONTAINMENT`**：后验不足、双探针矛盾或 $`P(H_0 \mid E)`$ 抬升时，绝不硬猜二选一，无条件转入根因无关安全止损（摘流、限流、降级）先止血，再携带原始探针数据移交人工。
5. **验收失败单次回收**：[SRE-29](./29-agent-closed-loop-ops.md) 的 `verify` 门失败后自动执行 `undo` 并直转人工交接，禁止循环重猜。

核心确定性裁决逻辑（无任何 LLM 调用）：

```python
from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, Literal

@dataclass(frozen=True)
class Verdict:
    state: Literal["RESOLVED", "SAFE_CONTAINMENT"]
    winner: str | None
    posterior: float
    likelihood_ratio: float

def arbitrate(
    priors: Dict[str, float],
    probe_likelihoods: list[Dict[str, float]],
    tau: float = 0.95,
    lambda_star: float = 3.62,
) -> Verdict:
    candidates = [h for h in priors if h != "H0"]
    if not priors or not candidates:
        return Verdict("SAFE_CONTAINMENT", None, 0.0, 0.0)

    post = dict(priors)
    for lik in probe_likelihoods:
        numer = {h: post[h] * lik.get(h, 0.0) for h in post}
        z = sum(numer.values())
        if z <= 0.0:
            return Verdict("SAFE_CONTAINMENT", None, 0.0, 0.0)
        post = {h: numer[h] / z for h in post}

    winner, p_win = max(((h, post[h]) for h in candidates), key=lambda kv: kv[1])
    p_prior = priors[winner]
    if p_prior <= 0.0 or p_prior >= 1.0:
        return Verdict("SAFE_CONTAINMENT", None, p_win, 0.0)

    prior_odds = p_prior / (1.0 - p_prior)
    post_odds = p_win / max(1e-12, 1.0 - p_win)
    lr = post_odds / prior_odds
    if p_win >= tau and lr >= lambda_star:
        return Verdict("RESOLVED", winner, p_win, lr)
    return Verdict("SAFE_CONTAINMENT", None, p_win, lr)
```

### 2.4 定量对比：五种仲裁策略的精确贝叶斯表现

用 `calc/32.py` Model 2 对三假设场景（$`P(H_1)=45\%`$、$`P(H_2)=45\%`$、未知根因 $`P(H_0)=10\%`$，先验熵 1.369 bits）精确求解（示意算例）。单轮只读探针耗时 4.5 秒，在对应真因下灵敏度 86%、串扰 4%、`e_ambig` 10%；在未知根因 $`H_0`$ 下 80% 返回 `e_ambig`（两侧误报各 10%）。初始盲答耗时 12.0 秒，单轮探针总耗时 16.5 秒（12.0 + 4.5），双阶段串行两轮正交探针共需 9.0 秒验证、总耗时 21.0 秒（12.0 + 2 × 4.5），三轮辩论耗时 54.0 秒：

| 仲裁策略 | 正确直修率 | 安全止损退回率 | 误动作率 | 仲裁总耗时 | 外部信息增益 |
|---|---|---|---|---|---|
| 单 Agent 直出（无仲裁） | 61.20% | 0.00% | 38.80% | 12.0 秒 | 0.000 bits |
| 3 Agent 三轮语言辩论 + 投票 | 70.99% | 0.00% | 29.01% | 54.0 秒 | 0.000 bits |
| 单次只读判别探针 + 强制二选一 | 81.90% | 0.00% | 18.10% | 16.5 秒 | 0.761 bits |
| 单次探针 + `UNRESOLVED` 安全止损（$`\tau=90\%`$） | 77.40% | 17.00% | 5.60% | 16.5 秒 | 0.761 bits |
| 双正交探针 + 95% 后验门 + 安全止损 | 66.56% | 33.09% | 0.34% | 21.0 秒 | 1.044 bits |

![双阶段只读探针将误动作压至 0.34%，耗时反比三轮辩论快六成](assets/32-multi-agent-arbitration-autonomy/fig-04.svg)

图 4 呈现了鲜明反差：三轮语言辩论耗时最久（54.0 秒）、信息增益为零，误动作率高达 29.01%（$`H_1/H_2`$ 共因辩论误判仍达 21.13%）；单次探针虽注入 0.761 bits，但若遇 `e_ambig`（此时 $`P(H_0 \mid e_{\text{ambig}}) = 47.06\%`$）仍强迫二选一，误动作率仍达 18.10%；加上 `UNRESOLVED -> SAFE_CONTAINMENT` 后立刻压至 5.60%；再升级为双正交探针加 95% 后验门（两轮各 4.5 秒、总耗时 21.0 秒，比三轮辩论快 61.1%，信息增益 1.044 bits），将 33.09% 歧义样本平滑转入安全止损，**误动作率降至 0.34%——较三轮辩论低 84.3 倍、较单 Agent 直出低 112.8 倍。**

---

## 第 3 章 · 拜占庭防欺骗与不对称代价矩阵：当 Agent 被注入或遥测被投毒时

### 3.1 为什么生产多 Agent 舰队必须按拜占庭模型设防

Lamport、Shostak 与 Pease（1982）提出的拜占庭将军问题[[9]](https://lamport.azurewebsites.net/pubs/byz.pdf)及 Castro 与 Liskov（2002）的 PBFT 协议[[10]](https://doi.org/10.1145/571637.571640)指出，容忍 $`f`$ 个可任意说谎与伪造消息的恶意节点至少需要 $`N \ge 3f + 1`$ 副本。

在运维多 Agent 场景里，构造一个「拜占庭 Agent」根本无需攻破代码仓（系统化安全威胁建模与零信任隔离详见姐妹书 `SEC-20` 与 `SEC-24`，[《SRE-Security》](https://zyaochen.github.io/sre-security/)）：

- **间接提示注入**：Greshake 等人证明，嵌入外部报错日志、HTTP 请求头或工单正文的隐藏指令可在 LLM 检索上下文时劫持控制流[[11]](https://arxiv.org/abs/2302.12173)，诱导日志 Agent 提议放宽 WAF 或重启核心实例。
- **MCP 工具元数据投毒**：Wang 等人在 MCPTox 对 45 个真实 MCP 服务器、353 个工具、1,348 个用例实测显示，针对工具描述等工具元数据的投毒攻击（工具元数据投毒）成功率最高达 72.8%，现有安全对齐拒答率低于 3%[[12]](https://arxiv.org/abs/2508.14925)。
- **跨 Agent 信任链放大**：OWASP 2025 版 LLM Top 10（LLM01 提示注入、LLM06 过度代理）[[13]](https://owasp.github.io/www-project-top-10-for-large-language-model-applications/assets/PDF/OWASP-Top-10-for-LLMs-v2025.pdf)与《Agentic AI – Threats and Mitigations》指出，缺少身份与污点隔离的多 Agent 总线会把单个被投毒节点的输出当作可信内部专家意见继续放大[[14]](https://genai.owasp.org/resource/agentic-ai-threats-and-mitigations/)。

然而简单套用 $`3f + 1`$ 投票在 SRE 生产里并不足够：其一，含噪遥测下诚实专家本就存在分歧，1 个拜占庭节点极易与 1 个良性误判节点合流成局部多数；其二，运维写动作存在悬殊的代价不对称性。

### 3.2 动作二分法：根因无关安全止损 vs 根因依赖破坏性修复

抵御拜占庭欺骗的工程切入点，是将写工具按「根因依赖度」与「错误代价」硬分为两类：

| 对比维度 | A 类：根因无关安全止损（Safe Containment） | B 类：根因依赖破坏性修复（Destructive Remediation） |
|---|---|---|
| 典型动作 | 摘除受损可用区/实例流量、开 L2/L3 降级开关、令牌桶限流、切只读、启边缘排队室 | 重启或强切有状态主库、清空路由或配置状态、放宽防火墙/WAF/IAM 策略、批量回滚含 Schema 变更 |
| 对根因精度的依赖 | 极低——无论锁竞争、丢包还是未知根因，减载或隔离受损域均可先止血 | 极高——判错根因或遭投毒会诱发脑裂、数据丢失或安全洞开 |
| 可逆性与损失上限 | 秒级至分钟级幂等撤销，误触发损失严格封顶 | 难以秒级撤回，自伤或安全破坏代价极高 |
| 仲裁解锁条件 | 允许 `UNRESOLVED` 下自动触发（须过 OPA/Cedar 半径与租约门[[24]](https://www.openpolicyagent.org/docs/policy-language/)） | 严禁由 Agent 投票直通；须独立带外证据 $`\Lambda \ge \Lambda^*`$ + 污点清零 + 主动核验签字 |

### 3.3 不对称代价矩阵与解锁证据门槛 $`\Lambda^*(q)`$ 推导

设提案 Agent 处于拜占庭/被投毒状态的概率为 $`q \in [0, 0.30]`$，诚实时仍有良性误判率 $`e_0 = 4.0\%`$（诚实精准率 96.0%）。以等效停机分钟计（`calc/32.py` Model 3，示意算例）：
- **A 类安全止损**：真实故障稳妥止血等效降级损失 $`L_{\text{contain, ok}} = 12.0`$ 分钟；遭遇伪造/投毒告警误止损因半径受控且可快回，损失封顶 $`L_{\text{contain, adv}} = 18.0`$ 分钟，先验期望损失为：
  $$
  E[L_{\text{contain}}(q)] = (1 - q) \cdot 12.0 + q \cdot 18.0
  $$
- **B 类破坏性修复**：根因正确时快速根治 $`L_{\text{dest, ok}} = 4.0`$ 分钟；良性误判造成自伤停机 $`L_{\text{dest, err}} = 90.0`$ 分钟；拜占庭定向投毒造成高危中断或安全事故 $`L_{\text{dest, adv}} = 240.0`$ 分钟，先验期望损失为：
  $$
  E[L_{\text{dest}}(q)] = (1 - q)(1 - e_0) \cdot 4.0 + (1 - q)e_0 \cdot 90.0 + q \cdot 240.0
  $$

令先验两式相等得精确反转点 $`q^* = 2.01\%`$。若引入不受 Agent 控制的独立带外确定性证据 $`D`$（似然比 $`\Lambda = P(D \mid \text{valid}) / P(D \mid \text{invalid})`$），必须对 A 类与 B 类**同时**基于同一证据 $`D`$ 做一致的贝叶斯条件化：记后验有效概率 $`P = P(\text{valid} \mid D)`$、无效结果中投毒占比 $`r = \dfrac{q}{q + (1-q)e_0}`$、先验赔率 $`O_{\text{prior}}(q) = \dfrac{(1-q)(1-e_0)}{q + (1-q)e_0}`$、无效条件下 B 类加权损失 $`\bar{L}_{\text{fail}}(q) = (1-r) \cdot 90.0 + r \cdot 240.0`$ 及 A 类条件损失 $`\bar{L}_{\text{contain, fail}}(q) = 12.0 + r \cdot (18.0 - 12.0)`$，则两类动作的后验期望损失分别为：

$$
E[L_{\text{contain}} \mid D] = L_{\text{contain, ok}} + (1 - P) \cdot r \cdot (L_{\text{contain, adv}} - L_{\text{contain, ok}}), \qquad E[L_{\text{dest}} \mid D] = P \cdot L_{\text{dest, ok}} + (1 - P) \cdot \bar{L}_{\text{fail}}(q)
$$

令 $`E[L_{\text{dest}} \mid D] = E[L_{\text{contain}} \mid D]`$ 解出解锁 B 类破坏性修复所需的最小后验确信度 $`P_{\text{post}}^*(q)`$ 与最小独立证据似然比门槛 $`\Lambda^*(q)`$：

$$
P_{\text{post}}^*(q) = \frac{\bar{L}_{\text{fail}}(q) - \bar{L}_{\text{contain, fail}}(q)}{\bigl(\bar{L}_{\text{fail}}(q) - \bar{L}_{\text{contain, fail}}(q)\bigr) + \bigl(L_{\text{contain, ok}} - L_{\text{dest, ok}}\bigr)}, \qquad \Lambda^*(q) = \frac{1}{O_{\text{prior}}(q)} \cdot \frac{P_{\text{post}}^*(q)}{1 - P_{\text{post}}^*(q)}
$$

`calc/32.py` Model 3 求解结果如下：

| 拜占庭/投毒概率 $`q`$ | A 类安全止损期望损失 | B 类破坏性修复期望损失 | B / A 损失倍率 | 解锁 B 类最小似然比 $`\Lambda^*`$ | 对应所需后验 $`P_{\text{post}}^*`$ |
|---|---|---|---|---|---|
| 0.0%（理想无敌手） | 12.00 分钟 | 7.44 分钟 | 0.62× | 0.41 | 90.70% |
| 2.0%（反转临界） | 12.12 分钟 | 12.09 分钟 | 1.00× | 1.00（$`q^* = 2.01\%`$） | 94.06% |
| 5.0% | 12.30 分钟 | 19.07 分钟 | 1.55× | 1.93 | 95.23% |
| 10.0% | 12.60 分钟 | 30.70 分钟 | 2.44× | 3.62 | 95.83% |
| 15.0% | 12.90 分钟 | 42.32 分钟 | 3.28× | 5.51 | 96.07% |
| 20.0% | 13.20 分钟 | 53.95 分钟 | 4.09× | 7.63 | 96.19% |
| 30.0% | 13.80 分钟 | 77.21 分钟 | 5.59× | 12.79 | 96.33% |

![投毒概率越过 2% 即反转，破坏性修复损失远超安全止损](assets/32-multi-agent-arbitration-autonomy/fig-05.svg)

图 5 的结论极为锋利：哪怕离线诚实精准率达到 96%，只要线上存在超过 2.01% 的投毒或恶意误导风险，直接放行破坏性修复在期望意义上就已经亏损；在一致贝叶斯条件化下，所需后验门槛 $`P_{\text{post}}^*(q)`$ 随 $`q`$ 严格单调递增（由 90.70% 升至 96.33%），而在 $`q = 10\%`$ 至 $`30\%`$ 的暴露面下，破坏性修复损失跃升至安全止损的 2.44 至 5.59 倍，必须见到独立带外证据给出 $`\Lambda \ge 3.62`$ 至 $`12.79`$ 的硬似然比，绝不采信 Agent 口头自报的置信度。

### 3.4 防欺骗纵深落地：来源绑定、污点追踪与策略硬门

1. **证据指纹回源签名（Provenance Binding）**：专家提案只传原始指标/探针快照的哈希指纹与时间戳签名，仲裁器按指纹回源读原始值，忽略 Agent 改写或复述的数字。
2. **输入污点追踪（Taint Tracking）**：凡接触过外部不可信文本（用户请求体、工单正文、未钉死哈希的 MCP 工具定义与返回）的会话自动标记 `tainted = true`，策略层永久阻断其触发任何 B 类写操作。
3. **异常分歧拜占庭隔离**：仲裁总线跟踪各专家被独立探针证伪的频次，若某节点反复提出被证伪的高危破坏性提案，自动剥夺其投票权重并告警安全团队排查供应链或注入。
4. **OPA/Cedar 同步双通道校验**：在工具网关层以声明式策略硬核验动作分级、污点状态、带外签名与似然比门槛[[24]](https://www.openpolicyagent.org/docs/policy-language/)。所有安全阈值必须读取自受版本控制的服务端策略库 `data.policy[input.service]`（严禁取自调用方可伪造的 `input.*`），并将「租约失效或爆炸半径超限」的硬冻结交接（`FREEZE_AND_HANDOVER`）与「B 类证据不足时的安全止损降级」（`SAFE_CONTAINMENT`）严格分离：

```rego
package sre.multiagent.arbitration

import rego.v1

default decision := {"allow": false, "fallback": "FREEZE_AND_HANDOVER"}

agnostic_containment := {
    "traffic.drain_az",
    "traffic.shed_noncore",
    "flag.degrade_l2",
    "lb.enable_waiting_room",
}

destructive_actions := {
    "db.failover_primary",
    "db.restart_primary",
    "net.flush_routes",
    "sec.relax_waf_rule",
}

lease_and_radius_ok if {
    input.lease_valid == true
    input.blast_radius_pct <= data.policy[input.service].max_blast_radius_pct
}

destructive_evidence_ok if {
    input.session_tainted == false
    input.out_of_band_evidence.verified_signature == true
    input.out_of_band_evidence.likelihood_ratio >= data.policy[input.service].lambda_star
    input.arbitration.posterior >= data.policy[input.service].tau
    input.human_handover.active_challenge_passed == true
}

decision := {"allow": true, "fallback": "NONE"} if {
    input.action in agnostic_containment
    lease_and_radius_ok
}

decision := {"allow": true, "fallback": "NONE"} if {
    input.action in destructive_actions
    lease_and_radius_ok
    destructive_evidence_ok
}

decision := {"allow": false, "fallback": "SAFE_CONTAINMENT"} if {
    input.action in destructive_actions
    lease_and_radius_ok
    not destructive_evidence_ok
}
```

---

## 第 4 章 · 自动化悖论与人机主权交接：为什么 99% 自动解决反而摧毁人类防线

### 4.1 Bainbridge 自动化铁律在 SRE 现场的复现

许多团队寄希望于「99% 常规告警静默自愈，剩下 1% 高危动作弹卡片请值班 SRE 点同意把关」。1983 年，Lisanne Bainbridge 在《Ironies of Automation》中指出这条设计必然遭遇双重反噬[[15]](https://doi.org/10.1016/0005-1098%2883%2990046-8)：其一，常规操作全部由自动化接管后，人类失去日常练习机会，拓扑直觉与手工排障肌肉记忆迅速退化，等到自动化搞不定的极端 Sev0 爆发时，顶尖专家已退化成生手；其二，人类极不擅长做长期被动的异常监控者。

Parasuraman 与 Riley（1997）进一步界定了自动化偏置与自满效应（Complacency）[[16]](https://doi.org/10.1518/001872097778543886)：当自动化 99% 的时间都表现出色，操作员面对偶尔弹出的审批卡片会跳过独立复核、顺手点 Approve，退化为「橡胶图章（Rubber-Stamping）」。叠加 Endsley 的三层态势感知模型（感知要素、理解现状、预测演化）[[17]](https://doi.org/10.1518/001872095779049543)——当多 Agent 在后台静默做完一连串动作后突然把故障甩给人类，值班员既不清楚刚才被改过什么，也来不及重建心智模型，极易在 4 秒钟内放行一个措辞完美的误判或投毒高危变更。

### 4.2 定量建模：自治率爬升至 99.5% 时的防线塌陷与修复

`calc/32.py` Model 4 量化了这一退化与修复曲线（示意算例）：设核心业务线月均告警 $`M = 1{,}000`$ 条，Agent 静默自愈占比 $`r_{\text{auto}} \in [50\%, 99.5\%]`$，人类月均经手告警 $`M_h = M(1 - r_{\text{auto}})`$ 从 500 条骤降至 5 条。

- **技能保持度 $`S`$**：在半饱和熟练点 $`M_0 = 60`$ 条/月下，被动模式随接触量衰减至底线 0.35：$`S_{\text{pass}} = 0.35 + 0.65 \cdot M_h / (M_h + M_0)`$。
- **反自满警觉因子 $`V`$**：被动同意按钮下随高静默信任度衰减至底线 0.25：$`V_{\text{pass}} = 0.25 + 0.75 \cdot (1 - r_{\text{auto}})^{0.45}`$。
- **真实拦截率 $`R`$ 与 Sev0 接管耗时 $`T_{\text{handover}}`$**：以基准专注拦截率 $`R_0 = 92\%`$、基准接管耗时 $`T_0 = 20`$ 分钟计，$`R = R_0 \cdot S \cdot V`$、$`T_{\text{handover}} = T_0 / S`$。

对照方案引入「主动核验卡片 + 季度无 AI 手工演练」：演练与影子走查提供等效 $`M_{\text{drill}} = 80`$ 场/月的熟练度保底，主动核验挑战将警觉底线从 0.25 抬升至 0.84。精确求解如下：

| 静默自愈率 $`r_{\text{auto}}`$ | 月均人工告警 $`M_h`$ | 被动审批真拦截率 | 主动核验 + 演练拦截率 | 拦截倍率 | 被动 Sev0 接管耗时 | 主动 + 演练接管耗时 |
|---|---|---|---|---|---|---|
| 50.0% | 500.0 条/月 | 68.39% | 82.69% | 1.21× | 21.5 分钟 | 21.3 分钟 |
| 80.0% | 200.0 条/月 | 47.98% | 74.73% | 1.56× | 23.5 分钟 | 22.6 分钟 |
| 90.0% | 100.0 条/月 | 35.91% | 69.10% | 1.92× | 26.4 分钟 | 23.9 分钟 |
| 95.0% | 50.0 条/月 | 26.41% | 64.46% | 2.44× | 31.0 分钟 | 25.2 分钟 |
| 99.0% | 10.0 条/月 | 14.03% | 58.56% | 4.17× | 45.2 分钟 | 27.0 分钟 |
| 99.5% | 5.0 条/月 | 11.74% | 57.49% | 4.90× | 50.0 分钟 | 27.4 分钟 |

![静默自治逼近九成九时人类拦截崩塌，主动核验演练可拉回五倍](assets/32-multi-agent-arbitration-autonomy/fig-06.svg)

图 6 标出了自动化悖论的峭壁：静默自愈率跨过 95% 后，被动审批真拦截率已滑落至 26.41%；到 99.5% 时跌穿至 11.74%（十次坏提案近九次被人类亲手签字放行），Sev0 接管耗时膨胀至 50.0 分钟（2.33 倍）。接入主动核验卡片与季度无 AI 演练后，99.5% 自治下拦截率拉回至 57.49%（4.90 倍），Sev0 接管稳在 27.4 分钟。这直接满足了 NIST AI RMF 1.0 对高风险系统「有效人类监督（Meaningful Human Oversight）」的要求——名义上的审批按钮若无人因摩擦与技能保鲜，只制造合规幻觉[[19]](https://www.nist.gov/itl/ai-risk-management-framework)。

### 4.3 主动核验交接协议四件套与季度无 AI 手工演练

多 Agent 发起 L3 高危审批或 `UNRESOLVED` 主权移交时，禁止只发胜出 Agent 的流畅摘要与单个绿色按钮，必须按四件套渲染（承接 [SRE-25](./25-executable-runbooks.md) 效果绑定审批）：

1. **强制少数派意见栏**：首屏并排展示主流提案与反对派专家或探针的分歧点及原始指标链接，主动打断确认偏误。
2. **确定性最坏爆炸半径与回滚耗时**：由执行层 `dry-run` 直接从真实基础设施算得精确实例清单、流量占比与预计回滚时长，严禁 LLM 口头估算。
3. **单题独立带外核对挑战**：对 B 类动作隐藏一键签字，要求值班员在原生监控/CLI 中核对 1 项原始状态并手填（如主库当前复制延迟毫秒数或目标可用区节点精确数量）。15 至 25 秒的轻量摩擦即可强行拉回 Level 2 态势感知，消灭反射点击。
4. **先冻结后交接的防模式混淆快照**：移交人类 ICS（衔接 [SRE-07](./07-incident-management.md) 与 [SRE-30](./30-large-scale-sre-org.md)）前先撤销本故障域所有自动写租约，并定式输出三段事实：过去 10 分钟 Agent 已执行的变更及回滚命令、当前安全止损档位、两条探针的原始矛盾输出。

在组织制度上，凡 L2 静默自愈率 ≥ 85% 的生产服务，必须将**季度无 AI 手工演练（Manual-Only GameDays）**纳入可靠性考核（衔接 [SRE-16](./16-chaos-drills.md) 与实操题库 [SRE Debugging Labs](https://zyaochen.github.io/sre-debugging-labs/)）：每季度在演练单元注入跨层复合故障并物理切断全部 LLM 助手与 RAG 机器人，值班员纯靠原生监控、只读 CLI 与离线手册完成止血；纯手工 MTTR 超过基线 1.5 倍者暂停续期自主证书[[23]](https://arxiv.org/abs/2506.12469)；人类专家在演练中敲出的高区分度只读命令，赛后直接沉淀为仲裁器的新增确定性正交探针。

---

## 第 5 章 · Simplex 安全包络与零 LLM 应急接管：打破控制面循环依赖

### 5.1 循环依赖危机：当推理控制面与生产业务同域宕机

在真实云原生大故障里，「业务出事时多 Agent 控制面仍健康在线」恰恰是最脆弱的假设（呼应 [SRE-15](./15-dependency-governance.md) 与 [SRE-22](./22-cloud-also-fails.md)）：区域骨干网抖动、核心 DNS 超时或统一 IAM 过载会同时打垮线上交易与 LLM 推理网关/向量库；全站告警风暴也会在 60 秒内打满内部 GPU 推理 KV Cache 或触发外部模型 429 限流。

AWS Builders' Library 在《Static Stability Using Availability Zones》中指出，灾难恢复路径绝不能依赖已经过载或受损的复杂控制面[[20]](https://aws.amazon.com/builders-library/static-stability-using-availability-zones/)；《Avoiding Fallback in Distributed Systems》则警示，平时从不演练的冷备份降级路径战时必然同步失灵[[21]](https://aws.amazon.com/builders-library/avoiding-fallback-in-distributed-systems/)。若团队把 Runbook 全拆成 Prompt 塞进向量库却废掉了离线可执行命令手册，推理网关一挂，整支团队瞬间失能。

### 5.2 Simplex 安全包络与零 LLM 应急接管包

1998 至 2001 年，Lui Sha 等人在航电与实时控制领域提出 **Simplex 架构（Using Simplicity to Control Complexity）**[[18]](https://doi.org/10.1109/MS.2001.936213)（闭环控制论证明见姐妹书 `CTL-23` [《SRE-Control》](https://zyaochen.github.io/sre-control/)）：不去奢求完全验证复杂高性能控制器（多 Agent 舰队），而是用三层职责分离将其严密包裹：

- **高性能多 Agent 控制面**：负责常态精细诊断，仅持 15 秒短周期写租约，永远被视作可能随时发疯或失联的不可信组件。
- **确定性安全控制器**：极简纯确定性代码（零 LLM 依赖，可经 TLA+/TLC 验证），不追求查清深层根因，只保证将系统拉回静态安全稳定态（冻结写操作、维持静态路由、执行 A 类切流或限流）。
- **独立带外 Simplex 裁决器**：持续监控核心交易错误率/变更半径包络与多 Agent 15 秒心跳；一旦越界或失联，15 秒内无条件吊销全部 Agent 写凭证并切给安全控制器，未获人工复核解除前 Agent 永不得自行抢回控制权。

![Simplex 裁决器守住安全包络，推理面失联十五秒切回零 LLM 接管](assets/32-multi-agent-arbitration-autonomy/fig-07.svg)

Simplex 完成自动止血后，由**零 LLM 应急接管包（Zero-LLM Break-Glass Kit）**承接人类 ICS 主权交接（衔接 [SRE-31](./31-peak-event-lrr-warroom.md)）：

1. **零 AI 依赖静态分发**：单一静态编译 CLI/TUI 加离线 HTML 决策树，定期同步至带外跳板机，运行期零调用 LLM API、向量库或编排器。
2. **与仲裁探针同源构建**：仲裁器常态调用的只读探针与安全止损脚本，和零 LLM CLI 供人类手工执行的命令编译自同一 Git 目录，以常态高频调用消灭降级路径腐化[[21]](https://aws.amazon.com/builders-library/avoiding-fallback-in-distributed-systems/)。
3. **带外独立凭据与单屏态势重构**：采用独立硬件密钥（FIDO2 / 独立 Vault 副本）30 秒内下发全局 Kill Switch；执行 `sre-bg status --domain <svc>` 在 5 秒内直连只读端点输出最近 Agent 变更、一键回滚命令、冻结态与核心四指标。
4. **月度断连演练**：每月模拟推理网关 503 与 15 秒心跳超时，真测 Simplex 自动冻结与离线 CLI 接管。

### 5.3 【示意】实战走查：跨层冲突叠加推理网关宕机下的秒级主权交接

以下【示意】推演（非真实特定公司事故）串联全篇五道防线的协同节拍：

- **T+00:00**：核心交易服务可用区 B 入口 504 跃升至 18%，伴随主库连接池满与一条嵌入间接提示注入的外部错误日志入库；底层跨区专线抖动于 T+00:25 同步波及同域 LLM 推理网关致其超时返回 503。
- **T+00:05**：推理面彻底中断前，异构专家完成首轮盲答：数据库 Agent 判定行锁（$`H_1`$）提议主备强切；日志 Agent 读入恶意报错被打上 `tainted = true` 且异常提议放宽 WAF；确定性拓扑校验器捕获 B 区入口丢包指向网络抖动（$`H_2`$）。仲裁器拒收污点提案，状态机进入 `CONFLICTED -> PROBING`。
- **T+00:12**：纯确定性仲裁器（不依赖 LLM）并发跑通 4 秒只读探针：`probe_db_lock_tree` 证伪行锁（仅见客户端断连遗留空闲事务）；`probe_net_oob_canary` 测得 B 区出口丢包 14.2% 但剧烈波动，后验停在 88% 未达 95% 门，状态机转入 `UNRESOLVED -> SAFE_CONTAINMENT`。
- **T+00:18**：OPA 放行 A 类动作 `traffic.drain_az(az="B")`，12 秒内将 B 区流量切至预留静态稳定余量的 A/C 区，T+00:35 核心交易错误率回落至 0.12%。
- **T+00:40**：推理网关失联触发 15 秒心跳超时，带外 Simplex 裁决器自动吊销全部 Agent 写租约并锁死写冻结，经带外信道通知值班 ICS。
- **T+02:00**：经季度无 AI 演练的值班员用离线 CLI `sre-bg status` 5 秒看清 B 区摘流态与被拦截提案，协同网络组修复专线并于 T+22:00 双人复核切回流量。业务重度受损仅 35 秒，零误切主库、零安全策略放宽。

### 5.4 定量全景：常态与推理面宕机下的端到端尾部风险对比

用 `calc/32.py` Model 5 对年均 200 起事故做对数正态混合分布精确求解（示意算例；92% 常态 + 8% 推理面同步故障；尾部灾难定义为单起 MTTR > 60 分钟或 > 30% 爆炸半径自伤，按 0.15 等效严重度折算年均 SLA 停机）：

| 评估维度 | ① 纯人工值班基线 | ② 无约束多 Agent（多数投票 + 直接写） | ③ Simplex 安全包络 + 零 LLM 接管 | ③ 相对 ② / ① 收益 |
|---|---|---|---|---|
| 常态 P50 MTTR | 28.0 分钟 | 6.3 分钟 | 8.0 分钟 | 较 ① 快 3.5×，仅比 ② 多 1.7 分钟 |
| 推理宕机 P50 MTTR | 30.0 分钟 | 92.0 分钟 | 23.0 分钟 | 较 ② 缩短 75.0% |
| 综合 P50 / 均值 MTTR | 28.1 / 30.3 分钟 | 6.6 / 22.1 分钟 | 8.4 / 10.5 分钟 | 均值较 ① 降 65.4%，较 ② 降 52.6% |
| 综合 P99 MTTR | 68.6 分钟 | 171.3 分钟 | 34.1 分钟 | 较 ② 降 80.1%，较 ① 降 50.2% |
| 常态 / 推理宕机灾难概率 | 3.03% / 5.11% | 12.32% / 88.30% | 0.20% / 0.64% | 推理宕机灾难降 99.3% |
| 综合尾部灾难概率 | 3.19% | 18.40% | 0.24% | 较 ② 降 98.7%，较 ① 降 92.6% |
| 年均等效停机 | 908.7 分钟 | 662.9 分钟 | 314.4 分钟 | 较 ① 省 65.4%，较 ② 省 52.6% |

![Simplex 加零 LLM 接管将尾部灾难压低九成九，兼顾快速中位恢复](assets/32-multi-agent-arbitration-autonomy/fig-08.svg)

图 8 印证了 Google SRE 对无约束自动化的经典判断——把频繁小延迟换成了毁灭性大事故[[22]](https://sre.google/sre-book/automation-at-google/)。无约束多 Agent 虽凭 6.3 分钟常态 P50 制造亮眼表象，却在常态共模/投毒写入与 8% 推理面宕机（灾难率 88.30%）的双重夹击下把综合 P99 推上 171.3 分钟、综合尾部灾难概率放大至 18.40%（纯人工的 5.76 倍）。Simplex 加零 LLM 接管只在常态中位多付出 1.7 分钟探针与校验开销，便将综合 P99 压至 34.1 分钟（-80.1%）、尾部灾难压至 0.24%（-98.7%），同时拿下快速中位恢复与可证明的尾部封顶。

---

## 第 6 章 · 常见反模式与适用边界

### 6.1 六类高发反模式

- **同模型多角色扮演充当异构冗余**：共享权重、共享遥测与知识库令共模因子 $`\beta`$ 居高不下，7 路投票仍锁死在共模地板上（第 1.3–1.4 节）。
- **多轮群聊辩论拍板且省略未知根因 $`H_0`$**：耗去近一分钟产出零比特新事实，在迎合与封闭世界假设下仍有近三成（29.01%）概率盲猜错修（第 2.1、2.4 节）。
- **轻信 Agent 口头自报置信度或复述数字**：遭间接注入或 MCP 工具投毒的拜占庭节点极擅伪造高置信度流畅论据（第 3.1–3.3 节）。
- **外部不可信链路越过 A 类安全止损直放 B 类破坏性写入**：投毒概率超 2.01% 即期望亏损，未过独立带外似然比 $`\Lambda^*`$ 绝不可放权（第 3.3 节）。
- **99% 静默自治配一键「同意」弹窗且零演练**：人类真拦截率跌至 11.74%，Sev0 接管耗时翻倍（第 4.1–4.2 节）。
- **Runbook 尽数进向量库、总闸建在编排面内部**：推理面同步故障时循环依赖引爆 88.30% 灾难概率（第 5.1、5.4 节）。

### 6.2 适用边界与分阶段裁剪

- **参数须以本组织数据重新标定**：`calc/32.py` 所用 $`p=15\%`$、$`\beta=0.35/0.05`$、探针灵敏度 86%、停机代价矩阵与 8% 推理同步故障率均为工程示意，上线前应代入真实历史复盘、探针实测 ROC 与 SLO 口径复算 $`\Lambda^*`$ 与 $`\tau`$。
- **单域清晰故障无需多 Agent 仲裁**：边界明确的例行单域告警沿用 [SRE-29](./29-agent-closed-loop-ops.md) 的单 Agent + OPA + 可逆四元组即可，避免过度编排。
- **中小团队实施顺序**：按「零 LLM 静态 CLI 应急包 + A 类安全止损 → 10–20 条高频只读证伪探针 → 主动核验卡片与季度无 AI 演练 → 核心跨层域异构多 Agent 仲裁」四步递进。
- **专题纵深分工**：零信任 Agent 注入防御见 [SRE-Security](https://zyaochen.github.io/sre-security/)（`SEC-20`/`SEC-24`），Simplex 控制论稳定性证明见 [SRE-Control](https://zyaochen.github.io/sre-control/)（`CTL-23`），拜占庭仲裁 TLA+/TLC 模型检验见 [可靠性形式化验证](https://zyaochen.github.io/reliability-verification/)（`VER-18`）。

---

## 第 7 章 · 值班 Runbook：多 Agent 仲裁、防欺骗与零 LLM 主权交接验收清单

在将多 Agent 协同诊断与处置接入核心生产故障域前，逐条核验以下 14 项并留存客观实测工件，全部达标方可签字放行。

### 7.1 异构冗余与共模隔离

- [ ] **完成仲裁组四维异构配置审计**：判定：仲裁组至少含 2 个不同模型家族 + 1 路纯确定性规则/不变量校验器，各路读取独立观测源（APM 与带外拨测分离），禁止同源单模型多 Prompt 角色扮演充数。
- [ ] **强制首轮盲答物理隔离**：判定：编排层单测与抓包核实全部专家提交首轮结构化假设与证据指纹前，互不可见其他专家结论，阻断迎合级联。
- [ ] **标定共模因子 $`\beta`$ 并核算群体误判地板**：判定：以 ≥ 30 起历史跨层脱敏故障回放测得专家同错比例，代入 `calc/32.py` Model 1 确认共模地板 $`\beta p`$ 与联合误判率未超 SLO 误动作预算。

### 7.2 证伪探针库与确定性仲裁状态机

- [ ] **版本受控只读证伪探针库通过权限与压测验收**：判定：全部探针为确定性脚本/二进制，使用只读凭据、硬超时 ≤ 5 秒，并发执行对核心业务 CPU/DB 额外开销 < 1%。
- [ ] **仲裁状态机显式建模 $`H_0`$ 并禁用无探针多轮辩论**：判定：代码审查确认 `CONFLICTED` 不触发多轮纯语言辩论；假设空间固定含未知项 `H0`；探针超时或报错一律按 `e_ambig` 计入后验。
- [ ] **完成 `UNRESOLVED -> SAFE_CONTAINMENT` 沙箱真测**：判定：沙箱注入新型未知故障或矛盾探针输出，确认仲裁器 ≤ 25 秒退回 `SAFE_CONTAINMENT` 执行根因无关止损，零错误根因写入。

### 7.3 拜占庭防欺骗与不对称代价门槛

- [ ] **全量写工具完成 A 类安全止损 / B 类破坏性修复强制分级**：判定：注册表 CI 拦截缺失 `action_class` 或将主库强切、路由清空、WAF/IAM 放宽误标为 A 类的提交。
- [ ] **上线污点追踪（Taint Tracking）与证据指纹回源签名校验**：判定：对抗测试向日志、工单及模拟 MCP 返回注入破坏指令，策略层 100% 识别 `tainted = true` 并阻断 B 类写提案；仲裁器仅校验回源签名原始指标。
- [ ] **按本服务代价矩阵算定 $`\Lambda^*`$ 并写入 OPA/Cedar 策略**：判定：留存 `calc/32.py` Model 3 复算记录，OPA/Cedar 单测覆盖「$`\Lambda < \Lambda^*`$」「污点会话」「缺失带外签名」三类拒绝用例全绿。

### 7.4 主动核验交接、Simplex 包络与零 LLM 应急接管

- [ ] **L3 高危审批与主权移交全面切换为主动核验四件套**：判定：审批卡片实测完整展示少数派意见、确定性 `dry-run` 爆炸半径与回滚时长、1 项独立带外指标手填核对挑战及防模式混淆交接快照，无一键盲签入口。
- [ ] **落地季度无 AI 手工演练（Manual-Only GameDays）并挂钩自主证书**：判定：静默自愈率 ≥ 85% 的服务本季度完成 ≥ 1 次物理断 AI 真故障手工止血演练，MTTD/MTTR 达标并沉淀新增探针。
- [ ] **部署零 LLM 依赖带外 Simplex 裁决器与 15 秒写租约**：判定：裁决器与安全控制器物理独立于业务及推理集群；实测阻断推理网关 15 秒内全部 Agent 写租约自动失效并触发静态止损，Agent 无法自恢复写权。
- [ ] **零 LLM 应急接管包（Offline Break-Glass CLI/TUI）完成带外分发与校验**：判定：静态二进制已同步至独立跳板机，与仲裁探针库同源构建、零依赖 LLM/向量库，`status` 命令 5 秒内输出最近变更、回滚命令与核心黄金指标。
- [ ] **通过季度「复合故障 + 推理面全灭」双盲端到端演练**：判定：同步注入跨层故障与推理网关 503，验证 Simplex 15 秒冻结、A 类止损生效、值班 ICS 凭离线接管包在目标 MTTR 内完成止血恢复并输出复盘项。

---

## 延伸阅读

- [SRE-03｜地基｜可用性的乘法、冗余的加法：故障域、相关故障与爆炸半径](./03-failure-domains.md)：相关故障域与共模失效基础
- [SRE-07｜地基｜事故管理：指挥体系、沟通与先止损](./07-incident-management.md)：ICS 角色分工与先止损纪律
- [SRE-15｜韧性｜依赖治理：超时、重试预算、熔断、降级与亚稳态故障](./15-dependency-governance.md)：依赖反转与循环依赖治理
- [SRE-16｜韧性｜演练与混沌工程：从 game day 到持续验证](./16-chaos-drills.md)：常态化故障注入与演练设计
- [SRE-24｜AI 时代｜从 AIOps 到 Agent：异常检测、根因定位、自动修复的真实水平](./24-aiops-to-agents.md)：运维 Agent 能力边界导论
- [SRE-25｜AI 时代｜Runbook 变成可执行知识：知识库、上下文工程、人签字与证据完整链路](./25-executable-runbooks.md)：可执行工具封装与效果绑定审批基座
- [SRE-29｜AI 时代｜Agent 运维流程工程：分级权限保护机制、可逆回滚、离线评测与防共振熔断](./29-agent-closed-loop-ops.md)：单 Agent L0–L4、OPA 拦截、四元组可逆执行与 SPRT 漂移校验
- [SRE-30｜地基｜大规模 SRE 组织演进：On-call 经济学、错误预算治理与跨区域事故指挥](./30-large-scale-sre-org.md)：跨区域大型战时指挥与疲劳模型
- [SRE-31｜韧性｜大促与重大活动峰值保障：就绪评审（LRR）、全链路压测与战时指挥](./31-peak-event-lrr-warroom.md)：静态稳定冗余与分级降级工程
- [SRE-Security（含 SEC-20 / SEC-24 Agent 安全与零信任防欺骗）](https://zyaochen.github.io/sre-security/)：多 Agent 提示注入、工具投毒与零信任隔离专题
- [SRE-Control（含 CTL-23 Simplex 控制环与多智能体防共振）](https://zyaochen.github.io/sre-control/)：Simplex 安全包络的控制论推导与稳定性边界
- [可靠性形式化验证（含 VER-18 拜占庭多 Agent 仲裁 TLA+ 模型）](https://zyaochen.github.io/reliability-verification/)：确定性仲裁状态机的 TLA+/TLC 机器验证
- [SRE Debugging Labs（无 AI 手工排障实操演练题库）](https://zyaochen.github.io/sre-debugging-labs/)：季度 Manual-Only GameDays 跨层实操场景

---

## 已知局限与修订记录

1. **定量算例参数具有示意性质**：`calc/32.py` 五组模型选用的单路误判率（15%）、共模系数（0.35 / 0.05）、探针灵敏度（86%）、代价分钟矩阵、月告警量（1,000 条）与 8% 推理面同步故障占比均为示意假设，用于揭示非线性拐点与量级关系，上线前应按本组织实测数据重算。
2. **双探针条件独立性需物理核验**：Model 2 假设两条正交探针在给定根因下条件独立；若共享同一采集代理、网卡或数据库从库，联合信息增益将低于 1.044 bits。
3. **人因退化曲线存在团队方差**：Model 4 的技能与警觉衰减曲线受值班轮换密度、系统复杂度与工程师资历影响，须以季度无 AI 演练实测数据持续校准。
4. **外部资料核对口径**：文中所引论文、NIST 与 OWASP 规范、Google SRE 与 AWS Builders' Library 文档均为公开一手文献，链接核对于 2026 年 12 月。

修订记录：2026-12-19 初版。

---

## 参考文献

按正文首次引用顺序编号，资料核对于 2026 年 12 月。

[1] John C. Knight, Nancy G. Leveson. An Experimental Evaluation of the Assumption of Independence in Multiversion Programming. IEEE Transactions on Software Engineering, SE-12(1):96–109, 1986 [https://doi.org/10.1109/TSE.1986.6312924](https://doi.org/10.1109/TSE.1986.6312924)

[2] Ali Mosleh. Common Cause Failures: An Analysis Methodology and Examples. Reliability Engineering & System Safety, 34(3):249–292, 1991 [https://doi.org/10.1016/0951-8320%2891%2990104-F](https://doi.org/10.1016/0951-8320%2891%2990104-F)

[3] Mert Cemri, Melissa Z. Pan, Shuyi Yang, Lakshya A. Agrawal et al. Why Do Multi-Agent LLM Systems Fail? arXiv:2503.13657, 2025 [https://arxiv.org/abs/2503.13657](https://arxiv.org/abs/2503.13657)

[4] Mrinank Sharma, Meg Tong, Tomasz Korbak, David Duvenaud et al. Towards Understanding Sycophancy in Language Models. arXiv:2310.13548, 2023 [https://arxiv.org/abs/2310.13548](https://arxiv.org/abs/2310.13548)

[5] Andries Smit, Paul Duckworth, Nathan Grinsztajn, Thomas D. Barrett, Arnu Pretorius. Should We Be Going MAD? A Look at Multi-Agent Debate Strategies for LLMs. arXiv:2311.17371, 2023 [https://arxiv.org/abs/2311.17371](https://arxiv.org/abs/2311.17371)

[6] Claude E. Shannon. A Mathematical Theory of Communication. Bell System Technical Journal, 27(3):379–423, 1948 [https://doi.org/10.1002/j.1538-7305.1948.tb01338.x](https://doi.org/10.1002/j.1538-7305.1948.tb01338.x)

[7] Dennis V. Lindley. On a Measure of the Information Provided by an Experiment. The Annals of Mathematical Statistics, 27(4):986–1005, 1956 [https://doi.org/10.1214/aoms/1177728069](https://doi.org/10.1214/aoms/1177728069)

[8] Saurabh Jha, Rohan Arora, Yuji Watanabe, Takumi Yanagawa et al. ITBench: Evaluating AI Agents across Diverse Real-World IT Automation Tasks. arXiv:2502.05352, 2025 [https://arxiv.org/abs/2502.05352](https://arxiv.org/abs/2502.05352)

[9] Leslie Lamport, Robert Shostak, Marshall Pease. The Byzantine Generals Problem. ACM Transactions on Programming Languages and Systems, 4(3):382–401, 1982 [https://lamport.azurewebsites.net/pubs/byz.pdf](https://lamport.azurewebsites.net/pubs/byz.pdf)

[10] Miguel Castro, Barbara Liskov. Practical Byzantine Fault Tolerance and Proactive Recovery. ACM Transactions on Computer Systems, 20(4):398–461, 2002 [https://doi.org/10.1145/571637.571640](https://doi.org/10.1145/571637.571640)

[11] Kai Greshake, Sahar Abdelnabi, Shailesh Mishra, Christoph Endres, Thorsten Holz, Mario Fritz. Not What You've Signed Up For: Compromising Real-World LLM-Integrated Applications with Indirect Prompt Injection. arXiv:2302.12173, 2023 [https://arxiv.org/abs/2302.12173](https://arxiv.org/abs/2302.12173)

[12] Zhiqiang Wang, Yichao Gao, Yanting Wang, Suyuan Liu et al. MCPTox: A Benchmark for Tool Poisoning Attack on Real-World MCP Servers. arXiv:2508.14925, 2025 [https://arxiv.org/abs/2508.14925](https://arxiv.org/abs/2508.14925)

[13] OWASP. OWASP Top 10 for Large Language Model Applications v2025. 2025 [https://owasp.github.io/www-project-top-10-for-large-language-model-applications/assets/PDF/OWASP-Top-10-for-LLMs-v2025.pdf](https://owasp.github.io/www-project-top-10-for-large-language-model-applications/assets/PDF/OWASP-Top-10-for-LLMs-v2025.pdf)

[14] OWASP GenAI Security Project. Agentic AI – Threats and Mitigations. 2025 [https://genai.owasp.org/resource/agentic-ai-threats-and-mitigations/](https://genai.owasp.org/resource/agentic-ai-threats-and-mitigations/)

[15] Lisanne Bainbridge. Ironies of Automation. Automatica, 19(6):775–779, 1983 [https://doi.org/10.1016/0005-1098%2883%2990046-8](https://doi.org/10.1016/0005-1098%2883%2990046-8)

[16] Raja Parasuraman, Victor Riley. Humans and Automation: Use, Misuse, Disuse, Abuse. Human Factors, 39(2):230–253, 1997 [https://doi.org/10.1518/001872097778543886](https://doi.org/10.1518/001872097778543886)

[17] Mica R. Endsley. Toward a Theory of Situation Awareness in Dynamic Systems. Human Factors, 37(1):32–64, 1995 [https://doi.org/10.1518/001872095779049543](https://doi.org/10.1518/001872095779049543)

[18] Lui Sha. Using Simplicity to Control Complexity. IEEE Software, 18(4):20–28, 2001 [https://doi.org/10.1109/MS.2001.936213](https://doi.org/10.1109/MS.2001.936213)

[19] National Institute of Standards and Technology (NIST). Artificial Intelligence Risk Management Framework (AI RMF 1.0). NIST AI 100-1, 2023 [https://www.nist.gov/itl/ai-risk-management-framework](https://www.nist.gov/itl/ai-risk-management-framework)

[20] Becky Weiss, Mike Furr. Static Stability Using Availability Zones. Amazon Builders' Library [https://aws.amazon.com/builders-library/static-stability-using-availability-zones/](https://aws.amazon.com/builders-library/static-stability-using-availability-zones/)

[21] Jacob Gabrielson. Avoiding Fallback in Distributed Systems. Amazon Builders' Library [https://aws.amazon.com/builders-library/avoiding-fallback-in-distributed-systems/](https://aws.amazon.com/builders-library/avoiding-fallback-in-distributed-systems/)

[22] Niall Richard Murphy, John Looney, Michael Kacirek. The Evolution of Automation at Google. In Betsy Beyer et al. (eds.), Site Reliability Engineering, Ch.7, 2016 [https://sre.google/sre-book/automation-at-google/](https://sre.google/sre-book/automation-at-google/)

[23] K. J. Kevin Feng, David W. McDonald, Amy X. Zhang. Levels of Autonomy for AI Agents. arXiv:2506.12469, 2025 [https://arxiv.org/abs/2506.12469](https://arxiv.org/abs/2506.12469)

[24] Open Policy Agent. Policy Language Documentation [https://www.openpolicyagent.org/docs/policy-language/](https://www.openpolicyagent.org/docs/policy-language/)

---

上一篇：[SRE-31｜韧性｜大促与重大活动峰值保障：就绪评审（LRR）、全链路压测与战时指挥](./31-peak-event-lrr-warroom.md) · [目录](./README.md) · 下一篇：[SRE-27｜索引｜Runbook 清单总表与公开事故案例库](./27-runbook-index.md)
