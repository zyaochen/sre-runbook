# SRE-RunBook

我写的一本 SRE 电子书，讲可靠性工作怎么做：先写下目标，再按对的口径量出现状，最后用反馈闭环把差距收回来。全书 31 篇正文加 2 篇索引卷，分四层：地基（度量、排障、值班、事故、变更、容量与大规模 SRE 组织演进）、韧性（容灾、多活、切流、数据面、依赖治理、演练、可靠性度量与大促峰值保障 LRR）、云原生（控制循环、流量治理、一切即代码、可观测、公有云故障）、AI 时代（AI 基础设施、AIOps 与 Agent、可执行的 Runbook、Agent 运维流程工程、多 Agent 故障仲裁与主权交接、AI 编程时代变更治理与非确定性发布，以及 SRE 的下一个十年）。每篇末尾有一节能照着做的 Runbook 清单。两篇索引卷：SRE-27 汇总清单和公开事故，SRE-28 是公式速查和复算脚本。

正文在 [`book/`](book/README.md)，从总览 SRE-00 读起；各篇末尾有上一篇、目录、下一篇的链接。

在线阅读：<https://zyaochen.github.io/sre-runbook/>，带侧边目录、全文搜索和公式渲染。它由 `mkdocs.yml` 从 `book/` 生成，推送到 main 后自动发布；本地预览：`pip install -r docs-site/requirements.txt && mkdocs serve`。

交互游乐场：<https://zyaochen.github.io/sre-runbook/playground/>，纯浏览器绘制的手绘风格交互演示，共 9 个交互模块：把 Toil 50% 上限防自食、可用性级别与预算兑换、失败域 k-of-n vs 串行、Canary 泊松统计检验、MTTR 右偏与中位数、Leveling 削峰岸谷、Chaos 实验爆炸半径、大促峰值排队与多 Agent 拜占庭仲裁（SRE-31/32）做成 8 个可拖参数、可回放的实验，外加 1 个时间剧场当全书结构总览；附通关徽章与单幅图导出。入口与电子书一致：免装依赖、深浅色初始化、分享链接直达具体实验。

工程模板包：[`templates/`](templates/README.md)，整理了 5 份可直接复制落地的 SRE 流程模板（PRR 生产就绪评审表、SLO 与错误预算政策协议、无责复盘模板、事故战情室记录与值班交接单、Game Day 混沌演练剧本）以及 4 份最小可运行配置与代码样板（Prometheus 多窗口燃烧率告警 YAML、OTel Collector 防 OOM 背压配置、K8s 优雅启停 Deployment/PDB、Go 重试预算与优雅排空参考实现）。

前沿观测站：[`radar/`](radar/README.md)，采用轻量短文与「观察中 → 已验证 → 已并入正传」毕业机制，持续追踪 Agentic SRE 基准水位、Google SRE 第二版、DORA 实证与 USENIX SREcon 最新工业实践；成熟后沉淀进 `book/`，内容规模扩大后再独立拆仓。

## 目录结构

| 路径 | 内容 |
|---|---|
| `book/README.md` | SRE-00 总览：全书地图、篇目清单、阅读路径 |
| `book/NN-slug.md` | 第 NN 篇正文，文件名里的编号与标题里的 `SRE-NN` 一致 |
| `book/assets/NN-slug/fig-KK.svg` | 第 NN 篇的配图，按正文出现顺序编号 |
| `figures/NN-slug/KK.json` | 配图的 spec：只写内容（一句判断、要素、数字、来源），版式由排版引擎算 |
| `book.json` | 篇号前缀、阶段名与校验机制阈值，由 `tools/check_book.py` 读取；检查脚本、配图构建、站点钩子和 CI 与我的其他书稿仓库共用同一份 |
| `tools/check_book.py` | 全书规则检查：标题格式、引用编号与文献表一一对应、配图、Runbook 清单、篇幅和禁用词 |
| `tools/build_figures.py` | 从 spec 生成 SVG；`--check` 检查 SVG 是否过期 |
| `tools/arith.py` | 复算书里的公式（错误预算、串并联、排队、样本量、多数派等），只用标准库；`--help` 列出子命令，`test_arith.py` 把书里的算例写成断言，`run <NN\|all>` 调度逐章脚本 |
| `calc/NN.py` | 31 篇正文独立算例脚本（`calc/01.py`–`26.py`、`29.py`–`33.py`），纯标准库；支持无参报告、`--selftest` 断言、`--json` 输出，也可经 `tools/arith.py run <NN\|all>` 运行 |
| `templates/` | 开箱即用的 SRE 工程模板与最小配置样板（PRR、SLO 政策、无责复盘、战情室/交接单、Game Day + Prometheus/OTel/K8s/Go 护栏实现） |
| `radar/` | SRE 前沿观测站：轻量追踪 AI 时代基准、顶会与大厂一线实践，带三条毕业标准并入正传 |
| `mkdocs.yml`、`docs-site/` | 在线阅读版的配置、构建钩子和锁定的依赖，与我的其他系列仓库共用 |

## 怎么检查

```bash
python3 -m unittest discover -s tools     # check_book 和 arith 的单测
python3 tools/check_book.py --all         # 每篇都要 OK，最后一行是 N/N files pass
```

CI 在每次推送与 PR 上运行 `ruff` 和这两条，并用 `mkdocs build --strict` 构建在线版。

## 限制

- **事实只来自公开资料**：Google SRE 的三本书、论文、官方文档和各家公开的事故报告。文中的数字核对于写作当月，链接和数字都可能随时间变化；部分厂商自己公布的数字标了「厂商自报」。所有案例小节标题按统一口径标注来源类型：`【公开事故】`（运营方一手复盘）、`【公开事故·媒体报道】`（媒体或监管/执法文件）、`【厂商公告】`（厂商安全公告或官方工程实践）、`【公开事件·审计报告】`（独立测试/社区缺陷调查）、`【示意】`（按公开机制构造的推演）。
- **算例是示意**：没有公开出处的数字都是算例，正文写明了「示意」和算法，可以自己复算，但不代表任何真实系统。
- **不是操作手册的替代品**：Runbook 清单给的是检查顺序和判断依据，命令和阈值要按自己的系统改过、演练过再用。
- **配图的排版引擎没有公开**：SVG 已经提交，直接能看；想改图要改 `figures/` 里的 spec，再用引擎重新生成。

## 许可

[MIT](LICENSE)。正文里引用的书籍、论文和事故报告，版权归原作者。
