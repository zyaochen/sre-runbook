# SRE 工程模板与最小配置样板（`templates/`）

把 `SRE-RunBook` 正文里的核心流程和公式，整理成可以直接复制、按自身业务参数改写后落地的文档模板与最小可运行配置。

> **使用边界**：模板里的阈值、窗口和标签均为公开工程基线示例（例如 99.9% SLO 对应 30 天 43.2 分钟错误预算），上线前必须替换为自己服务的真实 SLI、流量基线与审批链，并在预发/演练环境验证。

## 目录清单

### 一、文档模板（`docs/`）

| 文件 | 用途 | 适用时机 | 对应章节 |
|---|---|---|---|
| [`docs/01-prr-production-readiness.md`](docs/01-prr-production-readiness.md) | 生产就绪评审（PRR）检查表与准入红线 | 新服务上线、核心架构大改、SRE 接管存量服务 | `SRE-01`、`SRE-09`、`SRE-31` |
| [`docs/02-slo-error-budget-policy.md`](docs/02-slo-error-budget-policy.md) | SLO 与错误预算政策协议（研发与 SRE 对齐版） | 季度 SLO 评审、建立发布冻结与降级共识 | `SRE-02`、`SRE-17`、`SRE-30` |
| [`docs/03-blameless-postmortem.md`](docs/03-blameless-postmortem.md) | 无责复盘模板（时间线、影响算术、可验收行动项） | Sev0/Sev1/Sev2 事故或险兆（Near-Miss）结束后 48 小时内 | `SRE-08` |
| [`docs/04-incident-warroom-handover.md`](docs/04-incident-warroom-handover.md) | 事故战情室实时记录表 + On-call 值班交接单 | 事故拉群指挥（ICS）与每周值班换班交接 | `SRE-06`、`SRE-07` |
| [`docs/05-gameday-chaos-plan.md`](docs/05-gameday-chaos-plan.md) | Game Day / 混沌演练剧本与自动中止审批单 | 故障演练、容灾切流演练、上线前韧性验证 | `SRE-11`、`SRE-16` |

### 二、最小可用配置与代码样板（`configs/`）

| 路径 | 用途 | 核心护栏 | 对应章节 |
|---|---|---|---|
| [`configs/prometheus-slo-burn-rate.yaml`](configs/prometheus-slo-burn-rate.yaml) | Prometheus 多窗口多燃烧率告警规则 | 14.4×（5m/1h）、6×（30m/6h）、3×（2h/1d）、1×（6h/3d）四档告警 + 预聚合 Recording Rules | `SRE-02`、`SRE-06` |
| [`configs/otel-collector-backpressure.yaml`](configs/otel-collector-backpressure.yaml) | OpenTelemetry Collector 防 OOM 背压流水线 | `memory_limiter` 置顶 + `batch` + 有界 `sending_queue` + `file_storage` 落盘缓冲 | `SRE-05`、`SRE-21` |
| [`configs/k8s-graceful-deployment.yaml`](configs/k8s-graceful-deployment.yaml) | Kubernetes 优雅启停 Deployment + PDB 样板 | `preStop` 等待 Endpoints 摘除 + `terminationGracePeriodSeconds` 留足余量 + 三探针分工 + 反亲和 | `SRE-09`、`SRE-18` |
| [`configs/go-resilient-client/`](configs/go-resilient-client/main.go) | Go 客户端护栏与优雅停机参考实现（零第三方依赖） | Deadline 透传、滑动窗口重试预算（Retry Budget）、指数退避+Full Jitter、`SIGTERM` 排空 | `SRE-15`、`SRE-09` |

## 校验方式

```bash
python3 -m unittest discover -s tools -p 'test_templates.py'
cd templates/configs/go-resilient-client && go test -v ./...
```
