# SRE-20｜云原生｜一切即代码：IaC、GitOps、策略即代码与平台工程

> **一句话**：把基础设施、部署和策略写成代码，目标有了可评审、可回滚、可比对的形态，期望和实际之间的差（漂移）可以持续计算。代码只管得住走代码路径的变更：手工修改、-target、例外工具、留空的参数和没人知道的默认值，以及策略引擎自己的可用性，成了新的故障源。度量表上要多记四样：哪些资源受代码管理，漂移有多少，有哪些例外路径，策略失败时是放行还是拒绝。
>
> 🎯 **这篇文档解决什么问题**：基础设施代码化以后常见的情形是：Terraform 的 plan 里有一行删除没人看见；有人在控制台上改了一个安全组，代码和实际从此不一致；GitOps 打开了自动 prune，一次错误的目录改动把一个命名空间清空；准入 webhook 挂了，failurePolicy 是默认的 Fail，整个集群建不出新 Pod；内部平台上线一年，团队抱怨发布反而变慢。这篇讲配置为什么要进版本库，IaC 的 state、计划和锁，例外路径怎样制造漂移，GitOps 的同步策略，策略即代码和准入 webhook 的失败模式，平台工程的定义和公开的研究证据，再用 Google Cloud 2024 年公开的 GCVE 事故看一个留空参数怎样在一年后删掉一整个私有云，最后把代码化本身列成一张度量表。
>
> 使用方式：第 1–3 章讲基础设施代码和 state；第 4–5 章讲 GitOps；第 6–7 章讲策略即代码；第 8–9 章讲平台工程；第 10 章是事故。要评审一套 IaC 或 GitOps 配置，直接翻第 13 章的清单。读前最好知道 SRE-09 的变更管理和 SRE-18 的控制循环。文中公开数据核对于 2026 年 11 月。

## 导读 · 先给结论

- **配置进版本库是老做法**。SRE 书写 Google 的发布工程时说，各种配置管理方案的共同点，是把配置存进主代码仓库，并强制严格的代码评审[[1]](https://sre.google/sre-book/release-engineering/)。它也写了这种做法的副作用：签入的配置和运行中的配置可能不一致，因为作业要更新才会读到变更[[1]](https://sre.google/sre-book/release-engineering/)。「一切即代码」要解决的，正是这个不一致。
- **IaC 的核心是 state**。Terraform 在任何操作之前先刷新，用真实的基础设施更新 state[[2]](https://developer.hashicorp.com/terraform/language/state)；只要所用 backend 支持，所有可能写 state 的操作都会自动加锁[[3]](https://developer.hashicorp.com/terraform/language/state/locking)。计划就是期望和实际的差，评审计划就是评审差距。
- **GitOps 把 apply 交给控制循环**。OpenGitOps 的第四条原则是：软件代理持续观察系统的实际状态，并尝试应用期望状态[[4]](https://opengitops.dev)。但默认的同步策略相当保守：Argo CD 的自动同步默认不删除 Git 里已经不存在的资源[[5]](https://argo-cd.readthedocs.io/en/stable/user-guide/auto_sync/)。
- **策略引擎站在每个请求的路上**。准入 webhook 的 failurePolicy 默认是 Fail，失败即拒绝[[6]](https://kubernetes.io/docs/reference/access-authn-authz/extensible-admission-controllers/)。策略写进了准入，策略引擎就成了集群的一个依赖。
- **平台不会自动带来稳定**。DORA 2024 的研究发现，使用内部开发者平台的团队，吞吐量比不用的低约 8%[[7]](https://services.google.com/fh/files/misc/2024_final_dora_report.pdf)，变更稳定性低 14%[[7]](https://services.google.com/fh/files/misc/2024_final_dora_report.pdf)。
- **例外路径和默认值是新的故障源**。Google Cloud 2024 年的说明里，运维人员用内部工具开通一个私有云时留空了一个参数[[8]](https://cloud.google.com/blog/products/infrastructure/details-of-google-cloud-gcve-incident)，系统给它赋了一个当时无人知晓的默认值：固定一年期限[[8]](https://cloud.google.com/blog/products/infrastructure/details-of-google-cloud-gcve-incident)。一年后，这个私有云被删除。

SRE-18 讲了控制器怎样替人执行闭环，那一篇的控制器读的期望状态，是有人写进 API 的。这一篇讲期望状态本身：它写在哪里、谁评审、怎样和实际比对。目标有了可以 diff 的形态；差距不再只是 SLI 的差，也包括配置的漂移。

![一切即代码：期望状态进版本库，计划是差距，控制循环负责收敛](assets/20-everything-as-code/fig-01.svg)

## 第 1 章 · 期望状态有了一个家

### 1.1 配置是变更，变更要评审

SRE 书讲发布工程时专门讲了配置管理，说它是发布工程师和 SRE 合作特别紧密的一个领域[[1]](https://sre.google/sre-book/release-engineering/)。书里的判断是：配置管理起初看起来是一个简单得骗人的问题，但配置变更是不稳定的一个潜在来源[[1]](https://sre.google/sre-book/release-engineering/)。SRE-09 第 8 章讲过，配置和数据推送是变更，而且往往比代码发布更快；这一篇关心的是另一面：配置写在哪里，怎样保证写下来的就是正在运行的。

Google 的做法有几种，共同点是把配置存进主代码仓库，并强制严格的代码评审[[1]](https://sre.google/sre-book/release-engineering/)。几种做法的差别在于配置和二进制是否一起发布：

| 做法 | 好处 | 代价 |
|---|---|---|
| 配置放在主分支，和二进制分开发布 | 二进制发布和配置变更解耦[[1]](https://sre.google/sre-book/release-engineering/) | 签入的配置和运行中的配置可能不一致，因为作业要更新才会读到变更[[1]](https://sre.google/sre-book/release-engineering/) |
| 二进制和配置分别打成两个包 | 每个包可以独立变更[[1]](https://sre.google/sre-book/release-engineering/) | 要管理两个包的版本对应 |
| 运行时从外部存储读配置 | 适合需要频繁或动态变更的配置[[1]](https://sre.google/sre-book/release-engineering/) | 变更绕开了二进制的发布流程（推论） |

表里第一行的「不一致」，就是本篇后面一直在处理的东西。签入的是期望状态，运行的是实际状态；两者之间的差，在 IaC 里叫漂移，在 GitOps 里叫 OutOfSync。

### 1.2 期望状态的三种落点

「一切即代码」不是一种工具，是同一个想法落在三个地方（推论）：

| 落点 | 期望状态写什么 | 谁负责收敛 | 本篇章节 |
|---|---|---|---|
| 基础设施即代码 | 网络、虚拟机、数据库、权限 | 人运行 plan 和 apply，或流水线运行 | 第 2–3 章 |
| GitOps | 集群里的工作负载和配置 | 集群里的代理持续拉取并应用 | 第 4–5 章 |
| 策略即代码 | 什么样的资源允许存在 | 准入控制器在每个请求上判定 | 第 6–7 章 |

三者共享一个结构：期望状态写成声明式的文件，放进版本库，经过评审，再由某个执行者让实际状态向它靠拢。SRE-18 第 1 章讲过，Kubernetes 的控制器通常用一种资源作为期望状态，管理另一种资源去实现它[[9]](https://kubernetes.io/docs/concepts/architecture/controller/)。GitOps 把同样的结构再往外推一层：期望状态不在 API 里，在版本库里。Flux 文档对 GitOps 的定义是：整个系统以声明方式描述并受版本控制，由一个自动化过程保证部署的环境与一个或多个 Git 仓库里指定的状态一致[[10]](https://fluxcd.io/flux/concepts/)。

### 1.3 目标有了 diff

对可靠性来说，这件事的意义是：目标的一部分，从文档里的一句话变成了可以执行的文件（推论）。以前「数据库要跨三个可用区」是写在设计文档里的要求，现在是 Terraform 文件里的一个参数；以前「生产命名空间不允许没有资源限制的 Pod」是一条规范，现在是一条准入策略。

文件可以做三件文档做不到的事：评审时能看到改了哪几行；出事时能回到上一个版本；任何时候都能和实际状态比对，算出差了什么。第三件最重要：差距不再要等事故来发现，可以持续计算。

![配置写在哪里：放进版本库、分开打包、运行时读取，各有代价](assets/20-everything-as-code/fig-02.svg)

能比对的前提，是有一份可靠的「实际状态」记录。在基础设施代码里，这份记录叫 state。

## 第 2 章 · IaC 的核心是 state：计划、锁和刷新

### 2.1 state 是什么

Terraform 把每个工作区的状态存成一个 JSON 文本文件[[2]](https://developer.hashicorp.com/terraform/language/state)。默认情况下，它存在本地一个叫 terraform.tfstate 的文件里，上一份 state 备份在 terraform.tfstate.backup 里[[2]](https://developer.hashicorp.com/terraform/language/state)。本地存储不需要额外配置，但限制了和别人协作，而且本地文件丢了，工作区的 state 也就丢了[[2]](https://developer.hashicorp.com/terraform/language/state)。

state 是 Terraform 对「实际状态」的记忆：它记着代码里的每个资源对应云上的哪个对象。所以 state 本身是要保护的数据。文档建议，不要把 state 存进不支持 state 锁和安全访问控制的版本控制系统或其他存储，否则可能丢数据，也可能暴露 state 文件里存着的机密[[2]](https://developer.hashicorp.com/terraform/language/state)。

这里有一个容易混淆的地方（推论）：代码进版本库，state 不进。代码是期望状态，要评审、要留历史；state 是执行者的工作记录，要加锁、要控制访问、要备份。两者的保护方式不同。

### 2.2 刷新：先看实际，再算差距

Terraform 在任何操作之前先做一次刷新，用真实的基础设施更新 state[[2]](https://developer.hashicorp.com/terraform/language/state)。每次计划都是拿代码和刚刚观测到的实际状态比，不是拿代码和上一次记住的状态比。这和 SRE-18 第 1 章说的控制循环是同一个道理：动作基于观测，而不是基于记忆。

旧的 terraform refresh 命令已经不推荐使用，文档建议改用 terraform apply -refresh-only 或 terraform plan -refresh-only[[11]](https://developer.hashicorp.com/terraform/cli/commands/refresh)。区别在于后者会先展示检测到的变化，让人审查以后再写进 state[[11]](https://developer.hashicorp.com/terraform/cli/commands/refresh)。refresh-only 模式的目标只是更新 state 和根模块的输出值，让它们匹配 Terraform 之外对远程对象做的变更[[12]](https://developer.hashicorp.com/terraform/cli/commands/plan)。它相当于一次只读的漂移检测：看看有谁在代码之外动了东西，不做任何配置上的变更。

### 2.3 计划是一份差距报告

terraform plan 不带 -out 参数运行时，产生的是一个推测性计划：描述计划的效果，但没有执行的意图[[12]](https://developer.hashicorp.com/terraform/cli/commands/plan)。在用版本控制和代码评审管理基础设施变更的团队里，开发者用推测性计划在提交评审之前确认改动的效果[[12]](https://developer.hashicorp.com/terraform/cli/commands/plan)。

文档同时提醒：在这之间，目标系统上可能有别的变更发生，最终的效果可能和早先的推测性计划不同，所以应用之前总要再看一遍最终的、非推测性的计划[[12]](https://developer.hashicorp.com/terraform/cli/commands/plan)。这句话对 SRE 的含义是（推论）：评审通过的是计划，执行的是另一份计划，两者之间的时间越长，差得越多。流水线里「评审时的计划」和「apply 时的计划」要比对，有差就停下来重新评审。

计划里最要紧的是删除。Terraform 有一种专门的销毁模式，目标是删除当前存在的所有远程对象，留下一个空的 state[[12]](https://developer.hashicorp.com/terraform/cli/commands/plan)。普通的计划里也可能出现删除，例如某个属性的改动让资源要先删再建（推论）。评审时按动作分类数一遍：新建多少、修改多少、删除多少；删除数不为零的计划，需要另外一个人确认（建议）。

![一份计划先按删除数分级：删除数不为零的，要第二个人看](assets/20-everything-as-code/fig-03.svg)

### 2.4 锁：同一时刻只有一个执行者

两个人同时对同一份 state 执行 apply，结果是不可预测的。只要所用的 backend 支持锁（并非所有 backend 都支持），Terraform 的 state 锁就会在所有可能写 state 的操作上自动发生[[3]](https://developer.hashicorp.com/terraform/language/state/locking)；加锁失败时，Terraform 不会继续[[3]](https://developer.hashicorp.com/terraform/language/state/locking)。大多数命令可以用 -lock=false 关掉锁，但官方不推荐[[3]](https://developer.hashicorp.com/terraform/language/state/locking)。

锁对应 SRE-18 讲过的一件事：控制循环可靠，前提是同一个对象只有一个控制器在管。两个执行者管同一份 state，就像两个控制器管同一组 Pod，它们会互相覆盖对方的结果（推论）。

state 有锁、有刷新、有计划，前提是变更都经过它。

## 第 3 章 · 例外路径制造看不见的漂移

### 3.1 漂移从哪里来

漂移是实际状态偏离了代码。来源大致有三类（推论）：

1. **代码之外的修改**。有人在控制台上改了安全组，有人用 CLI 临时扩了磁盘。
2. **只执行了一部分的代码**。用 -target 只应用了一个资源，其余的改动留在代码里没生效。
3. **代码管不到的资源**。手工建的资源，从来没进过代码。

三类漂移有一个共同点：在下一次完整的 plan 之前，没人知道它们存在。

### 3.2 -target 是例外，不是工具

Terraform 文档对 -target 的说法很明确：只在例外情况下使用，例如从错误中恢复，或者绕过 Terraform 的限制[[12]](https://developer.hashicorp.com/terraform/cli/commands/plan)。不建议在日常操作里用 -target，因为它会导致没被发现的配置漂移，也会让人搞不清资源的真实状态和配置之间的关系[[12]](https://developer.hashicorp.com/terraform/cli/commands/plan)。文档给的替代办法是：与其用 -target 去操作一个很大的配置的局部，不如把大配置拆成几个可以各自独立应用的小配置[[12]](https://developer.hashicorp.com/terraform/cli/commands/plan)。

这条建议和 SRE-03 讲的爆炸半径是同一件事（推论）。一份 state 管着整个环境，每次 plan 都很慢、改动都不少，人就会用 -target 只动一小块；拆成小 state 以后，每次 apply 的影响范围本来就小，-target 也就没有必要了。拆分的边界最好和故障域对齐：一个区域一份，或者一层一份。

工作区不是拆分的手段。Terraform 文档专门说明，工作区不适合用来做系统分解，也不适合需要独立凭据和访问控制的部署[[13]](https://developer.hashicorp.com/terraform/language/state/workspaces)。

### 3.3 把手工资源收回代码

代码管不到的资源，要收回来。terraform import 通过 ID 找到已有的资源，把它导入 state 里指定的地址[[14]](https://developer.hashicorp.com/terraform/cli/commands/import)。文档提醒，每个远程对象只能导入到一个 Terraform 资源地址[[14]](https://developer.hashicorp.com/terraform/cli/commands/import)；同一个对象被两个地址管着，就是 2.4 节说的两个执行者管同一个对象。除了手工导入，也可以在配置里写 import 块，让 Terraform 在 apply 时导入[[14]](https://developer.hashicorp.com/terraform/cli/commands/import)，这样导入本身也成了可评审的代码。

收回代码之后，漂移才变得可数：每次 refresh-only 计划列出的差异，就是这一刻的漂移（推论）。漂移的数量、哪些资源反复漂移、漂移从发现到收回用了多久，都可以记下来，第 11 章会把这些列成表。

![漂移的三个来源：代码之外的修改、只执行了一部分、代码管不到的资源](assets/20-everything-as-code/fig-04.svg)

基础设施代码靠人或流水线执行 plan 和 apply；漂移要等下一次 plan 才被发现。GitOps 把执行交给一个持续运行的循环。

## 第 4 章 · GitOps 把 apply 也交给控制循环

### 4.1 四条原则

OpenGitOps v1.0.0 把 GitOps 归纳成四条原则[[4]](https://opengitops.dev)：

| 原则 | 原文的意思 | 对应 SRE-18 的什么 |
|---|---|---|
| 声明式 | 由 GitOps 管理的系统，期望状态必须以声明的方式表达[[4]](https://opengitops.dev) | 期望状态 |
| 版本化且不可变 | 期望状态的存储方式要强制不可变、有版本，并保留完整的版本历史[[4]](https://opengitops.dev) | 修订历史 |
| 自动拉取 | 软件代理自动从源头拉取期望状态的声明[[4]](https://opengitops.dev) | 控制器读期望状态 |
| 持续调谐 | 软件代理持续观察系统的实际状态，并尝试应用期望状态[[4]](https://opengitops.dev) | 控制循环 |

对照第 2 章，差别在后两条（推论）。IaC 的执行是推送式的：人或流水线在某个时刻运行 apply，漂移要等下一次 plan 才能发现。GitOps 的执行是拉取式的：集群里的代理持续比较，漂移一出现就能看到。

「源头」不一定是 Git。Flux 团队在 2022 年引入了 OCIRepository 源类型和 Flux OCI Artifact 媒体类型，开创了 Gitless GitOps 的做法[[10]](https://fluxcd.io/flux/concepts/)，期望状态可以以容器镜像仓库里的制品为来源。原则里要的是版本化和不可变，Git 只是最常见的实现。

### 4.2 一个代理怎样工作

Argo CD 是一个面向 Kubernetes 的声明式 GitOps 持续交付工具[[15]](https://argo-cd.readthedocs.io/en/stable/)。它持续监控运行中的应用，把实时状态和 Git 仓库里指定的目标状态比较[[15]](https://argo-cd.readthedocs.io/en/stable/)；实时状态偏离目标状态的应用，被标记为 OutOfSync[[15]](https://argo-cd.readthedocs.io/en/stable/)。它可以回滚或切换到 Git 仓库里提交过的任何一个应用配置版本[[15]](https://argo-cd.readthedocs.io/en/stable/)。

代理多久看一次 Git，决定了从提交到生效的延迟。Argo CD 默认每 3 分钟轮询一次 Git 仓库[[16]](https://argo-cd.readthedocs.io/en/stable/faq/)；更准确地说，默认间隔是 120 秒加上最多 60 秒的随机抖动，抖动是为了避免所有应用同时轮询[[16]](https://argo-cd.readthedocs.io/en/stable/faq/)。

按这个默认值算一个提交在仓库里等多久才被发现（本文推算）：轮询间隔在 120 到 180 秒之间均匀分布，平均 150 秒，最长 180 秒。一个在任意时刻落下的提交，平均要等 76 秒，比间隔的一半 75 秒略长：长的间隔更容易「接住」提交，平均等待要按 $`E[T^2]/(2E[T])`$ 计算。最坏情况下，一个修复要在仓库里等满 180 秒才开始同步。要更快，可以配 Git 的 webhook 触发同步[[15]](https://argo-cd.readthedocs.io/en/stable/)。

![GitOps 的循环：代理拉取、比较、同步；默认 3 分钟看一次 Git](assets/20-everything-as-code/fig-05.svg)

### 4.3 GitOps 换来了什么

GitOps 给可靠性带来三样东西（推论）：

1. **期望状态只有一个来源**。集群里应当是什么样，以版本库为准，不以某个人的终端为准。
2. **漂移持续可见**。OutOfSync 是一个随时可以查询的状态，不用等下一次 plan。
3. **回滚是一次提交**。回到上一个版本，就是让版本库回到上一个版本。

代价是代理本身成了执行者，它的同步策略决定了一次错误的提交能走多远。

## 第 5 章 · 同步策略决定 GitOps 的爆炸半径

### 5.1 三个默认关闭的开关

Argo CD 的自动同步可以在 Application 资源的 spec.syncPolicy.automated 里打开[[5]](https://argo-cd.readthedocs.io/en/stable/user-guide/auto_sync/)。打开以后，有三件事默认仍然是关的：

| 开关 | 默认行为 | 打开后 |
|---|---|---|
| prune | 作为一种安全机制，Argo CD 发现某个资源在 Git 里已经没有定义时，自动同步不会删除它[[5]](https://argo-cd.readthedocs.io/en/stable/user-guide/auto_sync/) | 自动删除 Git 里已经不存在的资源 |
| self-heal | 直接对集群做的修改，不会触发自动同步[[5]](https://argo-cd.readthedocs.io/en/stable/user-guide/auto_sync/) | 集群偏离 Git 时自动改回来；默认 5 秒的 self-heal 超时后再试一次同步[[5]](https://argo-cd.readthedocs.io/en/stable/user-guide/auto_sync/) |
| allowEmpty | 开了 prune 的自动同步在目标资源为空时有保护，防止自动化或人为的错误把应用清空[[5]](https://argo-cd.readthedocs.io/en/stable/user-guide/auto_sync/) | 允许应用的期望状态为空 |

另外两条规则也和爆炸半径有关：自动同步对每个提交和应用参数的组合只尝试一次[[5]](https://argo-cd.readthedocs.io/en/stable/user-guide/auto_sync/)，失败了不会一直重试；开了自动同步的应用不能执行回滚[[5]](https://argo-cd.readthedocs.io/en/stable/user-guide/auto_sync/)，要回滚得先关掉自动同步，或者在 Git 里回退。

三个开关默认关闭，反映了工具作者的风险评估（推论）：删除比创建危险，自动纠正比提示危险，「期望状态为空」几乎总是一个错误。第 10 章的事故里，那个留空的参数也是「期望状态里少了一项」，只是发生在一个没有这种保护的工具里。

### 5.2 prune：删除要有上限

prune 打开以后，一次错误的提交就能删除资源：把一个目录挪了位置、改错了一个 kustomization 的路径、合并时丢了几个文件。期望状态里没有了，代理就删掉。allowEmpty 只挡住「全空」，挡不住「少了一半」（推论）。

prune 应当和下面几条一起用（建议）：

- 有状态的资源（存储卷、数据库、命名空间）加上不允许被自动删除的注解或单独的应用，不和无状态资源一起 prune。
- 同步前看一眼 diff 里的删除数，和 Terraform 计划一样按删除数分级；超过阈值的同步要人确认。
- 用 sync waves 控制资源的应用顺序[[17]](https://argo-cd.readthedocs.io/en/stable/user-guide/sync-waves/)，让依赖先于使用者创建、晚于使用者删除。

### 5.3 self-heal：和人抢方向盘

self-heal 打开以后，任何直接对集群做的修改都会被改回 Git 里的样子。平时这是优点：没人能悄悄改生产。事故里它可能是障碍（推论）：值班的人为了止损手动扩了副本、关了一个开关，几秒后被代理改回去。

两种工具都给了暂停的办法。Argo CD 可以关掉这个应用的自动同步，回滚本来就要求先关掉它[[5]](https://argo-cd.readthedocs.io/en/stable/user-guide/auto_sync/)；Flux 的 Kustomization 被挂起时，新的源版本不会应用到集群，漂移检测和纠正也暂停[[18]](https://fluxcd.io/flux/components/kustomize/kustomizations/)。事故手册里要有一步：先挂起这个应用的自动同步，再动手；事后把手动改的东西写回 Git，再恢复同步（建议）。挂起本身也要记下来：挂起了多久、谁挂起的、什么时候恢复，否则一个忘了恢复的挂起，就是一个永久的漂移。

### 5.4 有些差异要被忽略

不是所有的差异都是漂移。HPA 改了副本数，准入 webhook 给 Pod 注入了字段，这些差异是别的控制器合法造成的。Argo CD 允许在无法修好上游问题时，选择性地忽略某些资源的差异[[19]](https://argo-cd.readthedocs.io/en/stable/user-guide/diffing/)；Flux 的 spec.ignore 可以在漂移检测和纠正时忽略特定字段的变更[[18]](https://fluxcd.io/flux/components/kustomize/kustomizations/)。

忽略规则要克制（推论）：每一条忽略规则都是一块不再被比对的区域。要列出所有忽略规则和理由，定期复查。

![三个默认关闭的开关：prune、self-heal、allowEmpty 各自挡住一类错误](assets/20-everything-as-code/fig-06.svg)

GitOps 管的是「集群里应该有什么」。还有一类期望状态是「集群里不允许有什么」，它由策略来表达。

## 第 6 章 · 策略即代码：规则从文档搬进准入

### 6.1 把决策和执行分开

Open Policy Agent（OPA）的设计把策略决策和策略执行解耦[[20]](https://www.openpolicyagent.org/docs/latest/)：软件向 OPA 查询，OPA 结合策略和数据算出结果，返回给调用方去执行[[21]](https://www.openpolicyagent.org/docs/latest/philosophy/)。OPA 的设计理念文档说，软件服务应当允许以声明的方式指定策略，随时更新而不必重新编译或部署，并自动执行，这在决策要比人反应更快时尤其有价值[[21]](https://www.openpolicyagent.org/docs/latest/philosophy/)。解耦带来的好处包括：服务能适应变化的业务要求，更容易发现违规和冲突，策略执行更一致，人为错误的风险更低[[21]](https://www.openpolicyagent.org/docs/latest/philosophy/)。OPA 可以作为 sidecar、主机上的守护进程或库集成进来[[21]](https://www.openpolicyagent.org/docs/latest/philosophy/)。

和 SRE 有关的是「声明式、随时更新」（推论）：策略和配置一样，可以不经过二进制发布就生效。SRE-09 第 8 章讲过，这正是配置推送比代码发布更危险的原因。策略即代码让策略可以评审、可以回滚，也让它可以在几秒内改变整个集群的准入行为。

### 6.2 Kubernetes 里的几种策略引擎

| 引擎 | 写法 | 动作 | 出处 |
|---|---|---|---|
| Gatekeeper | 校验用 ConstraintTemplate 和 Constraint；变更用 Assign / AssignMetadata / ModifySet / AssignImage 等 mutator 资源 | 校验：评估资源，可以 deny、warn、dry-run，不改变资源；变更：在准入时修改匹配的资源，在校验之前执行 | [[22]](https://open-policy-agent.github.io/gatekeeper/website/docs/) |
| Kyverno | YAML 和 CEL | 作为准入控制器执行，也可以作为 CLI 扫描器；策略可以作用于任意 JSON，包括 Terraform 资源 | [[23]](https://kyverno.io/docs/)[[24]](https://kyverno.io/docs/introduction/) |
| ValidatingAdmissionPolicy | CEL 表达式 | Kubernetes 内置，用 CEL 校验准入请求 | [[25]](https://kubernetes.io/docs/reference/access-authn-authz/validating-admission-policy/) |
| PodSecurity | 内置的安全级别 | 取代了旧的 PodSecurityPolicy 准入控制器 | [[26]](https://kubernetes.io/docs/reference/access-authn-authz/admission-controllers/) |

云上也有同样的东西，落在账号和组织一层：AWS Control Tower 实现预防性、检测性和主动性三类控制[[27]](https://docs.aws.amazon.com/controltower/latest/userguide/controls.html)；服务控制策略（SCP）是 AWS Organizations 的一种组织策略[[28]](https://docs.aws.amazon.com/organizations/latest/userguide/orgs_manage_policies_scps.html)；Azure Policy 的 audit、deny 和 modify 或 append 这几种效果常常可以互换[[29]](https://docs.microsoft.com/en-us/azure/governance/policy/concepts/effects)；Google Cloud 的组织策略服务提供对组织资源的集中化、程序化控制[[30]](https://cloud.google.com/resource-manager/docs/organization-policy/overview)。

### 6.3 预防和检测要一起用

策略有两种执行时机（推论）：准入时拒绝（预防），事后扫描（检测）。只做预防，策略上线之前已经存在的违规资源看不到；只做检测，违规资源已经在运行了。

Gatekeeper 的审计功能就是检测的一面：它周期性地评估已有资源，让管理员看到当前违反策略的资源[[22]](https://open-policy-agent.github.io/gatekeeper/website/docs/)。审计默认每 60 秒运行一次[[31]](https://open-policy-agent.github.io/gatekeeper/website/docs/audit/)，每个约束默认只报告 20 条违规[[31]](https://open-policy-agent.github.io/gatekeeper/website/docs/audit/)。后一个默认值需要注意（本文推算，示意）：一个约束有 500 条违规时，报告里只看得到 20 条，占 4%。看审计报告的人如果把报告的条数当成总数，会严重低估问题的规模；要记的是总数，不是报告的条数。

新策略上线的顺序（建议）：先以审计或 warn、dry-run 模式运行，看清现有违规的数量；清理到一个可以接受的水平，再切到 deny。这和 SRE-09 讲的金丝雀是同一个思路：先看影响，再扩大范围。

![策略先审计后拒绝：先数清现有违规，再挡住新的](assets/20-everything-as-code/fig-07.svg)

策略在准入时执行，所以策略引擎坐在每一个写请求的路径上。它坏了会怎样，取决于 webhook 的失败策略。

## 第 7 章 · 策略引擎在每个请求的路上

### 7.1 准入 webhook 的顺序和超时

Kubernetes 有两种准入 webhook：变更型和校验型。变更型先被调用，可以修改发往 API server 的对象；校验型在对象校验之后调用，可以拒绝请求来执行自定义的策略[[6]](https://kubernetes.io/docs/reference/access-authn-authz/extensible-admission-controllers/)。变更型 webhook 按顺序调用，每一次调用都会增加准入的延迟[[32]](https://kubernetes.io/docs/concepts/cluster-administration/admission-webhooks-good-practices/)。

webhook 调用的默认超时是 10 秒，文档鼓励给 webhook 设一个短的超时[[6]](https://kubernetes.io/docs/reference/access-authn-authz/extensible-admission-controllers/)。最佳实践文档更具体：准入 webhook 应当尽快完成评估，通常是毫秒级，因为它会增加 API 请求的延迟[[32]](https://kubernetes.io/docs/concepts/cluster-administration/admission-webhooks-good-practices/)。

把顺序和超时放在一起算（本文推算）：3 个变更型 webhook 全部超时、失败策略都是放行时，一个请求要等 3 × 10 = 30 秒才被放行；5 个就是 50 秒。失败策略是拒绝时，第一个超时就在 10 秒处拒绝。前一种情况，匹配这些 webhook 的每个写请求都慢了几十秒；后一种情况，匹配的写请求全部失败。

### 7.2 failurePolicy：失败时放行还是拒绝

failurePolicy 决定了调用 webhook 出错时怎样处理[[6]](https://kubernetes.io/docs/reference/access-authn-authz/extensible-admission-controllers/)：Fail 时拒绝请求，Ignore 时放行请求、跳过这个 webhook[[6]](https://kubernetes.io/docs/reference/access-authn-authz/extensible-admission-controllers/)。默认是 Fail，也就是失败即关闭[[6]](https://kubernetes.io/docs/reference/access-authn-authz/extensible-admission-controllers/)。内置的 ValidatingAdmissionPolicy 同样如此，failurePolicy 为 Fail 或未指定时，失败按策略的动作执行[[25]](https://kubernetes.io/docs/reference/access-authn-authz/validating-admission-policy/)。

这个选择是 SRE-15 讲过的失败开放和失败关闭的取舍，用在了控制面上（推论）：

| failurePolicy | webhook 坏了时 | 风险 |
|---|---|---|
| Fail（默认） | 匹配的写请求全部被拒绝 | 可用性：新 Pod 建不出来，HPA 扩不了容，节点替换后 Pod 起不来 |
| Ignore | 匹配的请求跳过这条策略 | 合规：违规的资源在 webhook 恢复前进入集群 |

失败关闭的风险会叠加到 SRE-18 讲的所有控制器上：Deployment 的滚动、HPA 的扩容、节点替换后的重新调度，都要创建新对象，都要经过准入。webhook 一坏，自愈就停了（推论）。

最佳实践文档的建议之一是：变更型 webhook 失败开放，并校验最终状态[[32]](https://kubernetes.io/docs/concepts/cluster-administration/admission-webhooks-good-practices/)。变更型 webhook 用 Ignore，再由校验型的策略检查最终的对象是否合规，两层分开承担可用性和合规。

### 7.3 自锁和范围

最危险的情况是 webhook 挡住了它自己。集群里运行的 webhook，如果拦截了启动它自己的 Pod 所需的资源，可能让自己的部署陷入死锁[[32]](https://kubernetes.io/docs/concepts/cluster-administration/admission-webhooks-good-practices/)：webhook 的 Pod 挂了，要重建；重建要经过准入；准入要调用 webhook；webhook 不在。

最佳实践文档给了几条限定范围的建议：避免匹配 kube-system 命名空间里的对象[[32]](https://kubernetes.io/docs/concepts/cluster-administration/admission-webhooks-good-practices/)；用负载均衡来保证 webhook 的高可用和性能[[32]](https://kubernetes.io/docs/concepts/cluster-administration/admission-webhooks-good-practices/)。结合 7.2 节，一个 webhook 上线前要回答四个问题（建议）：它匹配哪些资源和命名空间，有没有排除它自己和系统组件；它有几个副本、分布在几个故障域；它的超时设了多少；它失败时放行还是拒绝，为什么。

![准入 webhook 失败时：Fail 停掉自愈，Ignore 放进违规](assets/20-everything-as-code/fig-08.svg)

策略引擎、GitOps 代理、IaC 流水线，一层层加上来，最后要有人把它们组织成开发者用得上的东西。这就是平台工程要做的事。

## 第 8 章 · 平台工程：把正确的做法做成默认路径

### 8.1 平台是什么

CNCF 应用交付 TAG 的平台白皮书给了一个定义：云原生计算的平台，是按平台用户的需要定义和呈现的一组集成的能力[[33]](https://tag-app-delivery.cncf.io/whitepapers/platforms/)。平台挑选并呈现基础能力、框架和体验，来加快应用开发者、数据科学家等内部客户的工作[[33]](https://tag-app-delivery.cncf.io/whitepapers/platforms/)。白皮书说，平台工程的兴起受到了 DevOps 所承诺的跨职能协作的启发[[33]](https://tag-app-delivery.cncf.io/whitepapers/platforms/)。

投资平台的理由，白皮书列的第一条是减轻产品团队的认知负荷[[33]](https://tag-app-delivery.cncf.io/whitepapers/platforms/)。这句话和 SRE 有关（推论）：前七章讲的每一样东西，Terraform 的 state 和锁、GitOps 的同步开关、准入 webhook 的失败策略，都要有人懂、有人配对。让每个产品团队各自去懂一遍，配错的概率乘以团队数，就是全组织配错的期望次数。

### 8.2 黄金路径：把护栏嵌进模板

平台团队负责平台能力的接口和体验，例如 Web 门户、自定义 API 和黄金路径模板[[33]](https://tag-app-delivery.cncf.io/whitepapers/platforms/)。黄金路径模板是集成好的代码和能力的模板组合，用来快速开始一个项目[[33]](https://tag-app-delivery.cncf.io/whitepapers/platforms/)。白皮书说，共享的平台模式还允许把治理和控制嵌进模板、模式和能力里[[33]](https://tag-app-delivery.cncf.io/whitepapers/platforms/)；概括地说，平台在底层能力的提供者和应用开发者之间架起一座桥，并在这个过程中落实安全、性能、成本治理和一致体验方面的期望做法[[33]](https://tag-app-delivery.cncf.io/whitepapers/platforms/)。

开源的开发者门户 Backstage 是这类平台的一个例子：它内置一个软件目录，用来管理所有的软件[[34]](https://backstage.io/docs/overview/what-is-backstage)；还有软件模板，用来快速启动新项目[[34]](https://backstage.io/docs/overview/what-is-backstage)。

黄金路径的价值是让「正确的配置」成为默认值（推论）：

| 前七章的要求 | 放进黄金路径以后 |
|---|---|
| state 远程存储、加锁、按故障域拆分 | 模板里的 backend 配置就是这样的 |
| GitOps 的 prune 只用于无状态资源 | 模板生成的 Application 已经分开 |
| 新策略先审计后拒绝 | 平台统一管理策略的上线顺序 |
| webhook 排除系统组件、多副本、短超时 | 平台提供的 webhook 已经配好 |
| SRE-18 的探针、PDB、资源 request | 服务模板里有合理的默认值 |

对照第 10 章的事故（推论）：黄金路径管得住走黄金路径的项目。走例外路径的，模板里的保护一样也用不上。所以平台要回答的不只是「黄金路径有多好」，还有「有多少比例的变更走了黄金路径，剩下的走了哪条路」。

![黄金路径：把前七章的要求嵌进模板，例外路径要单独列进度量表](assets/20-everything-as-code/fig-09.svg)

### 8.3 平台怎样度量

白皮书建议从三类指标看平台的影响。第一类是用户满意度和生产力：不少平台首先追求的是改善用户体验以提高生产力[[33]](https://tag-app-delivery.cncf.io/whitepapers/platforms/)，指标包括活跃用户和留存、净推荐值（NPS）之类的满意度调查[[33]](https://tag-app-delivery.cncf.io/whitepapers/platforms/)。第二类是组织效率；第三类是产品与特性交付，直接采用 DORA 的部署频率、变更前置时间、故障恢复时间和变更失败率[[33]](https://tag-app-delivery.cncf.io/whitepapers/platforms/)。

CNCF 还有一份平台工程成熟度模型，把平台的投入分成四级：第一级「临时」，投入是自愿的或临时的，个别能力为常用或关键功能提供共同的基础[[35]](https://tag-app-delivery.cncf.io/whitepapers/platform-eng-maturity-model/)；第二级「运营化」，有专门的团队，分配了持续的人和预算[[35]](https://tag-app-delivery.cncf.io/whitepapers/platform-eng-maturity-model/)；第三级「可扩展」，把平台当产品，对内部平台的投入和对外产品一样，按它预期给客户带来的价值决定[[35]](https://tag-app-delivery.cncf.io/whitepapers/platform-eng-maturity-model/)；第四级「优化」，平台团队在基本能力之外，找办法提高整个组织的效率和效果[[35]](https://tag-app-delivery.cncf.io/whitepapers/platform-eng-maturity-model/)。

白皮书的交付指标里已经列了故障恢复时间和变更失败率，但没有单独拆分平台本身的可用性，也没有把变更失败率按走平台与不走平台分开对照。这一篇要补的一列是（建议）：平台组件各自的 SLO（流水线、GitOps 代理、策略引擎），以及经过平台的变更失败率与不经过平台的对照。第 9 章的研究数据说明，这一列不能省。

## 第 9 章 · 平台的证据：DORA 的负面信号和 J 曲线

### 9.1 2024 年的数字

DORA 2024 年的报告专门研究了平台工程。总体结论是：平台工程对生产力和组织绩效有正面影响，但对软件交付表现有一些警示信号[[7]](https://services.google.com/fh/files/misc/2024_final_dora_report.pdf)。两个负面的数是：

- **吞吐量**：使用平台的团队，和不使用平台的相比，吞吐量下降了约 8%[[7]](https://services.google.com/fh/files/misc/2024_final_dora_report.pdf)。
- **变更稳定性**：使用内部开发者平台时，开发和运维中的应用的变更稳定性意外地下降了 14%[[7]](https://services.google.com/fh/files/misc/2024_final_dora_report.pdf)。

报告还提到，研究发现了性能先下降、随后有大的提升的模式，也就是所谓的 J 曲线，DevOps、SRE 都出现过，今年在平台工程上也看到了[[7]](https://services.google.com/fh/files/misc/2024_final_dora_report.pdf)。

### 9.2 2025 年的补充

DORA 的平台工程能力页汇总了之后的研究。到 2025 年，采用几乎普及：90% 的组织报告使用内部开发者平台，76% 建立了专门的平台团队[[36]](https://dora.dev/capabilities/platform-engineering/)。2024 年的研究还指出，开发者能独立完成任务、不依赖某个使能团队时，团队和个人层面的生产力都提高了 5%[[36]](https://dora.dev/capabilities/platform-engineering/)。

关于 J 曲线，DORA 内部有两种表述：能力页写平台工程往往遵循 J 曲线，组织可能先看到绩效提升，随着复杂度上升出现下降，平台成熟后才恢复并稳定在更高的水平[[36]](https://dora.dev/capabilities/platform-engineering/)；2024 年报告的平台工程章本身也写了「先升、再降、再恢复」[[7]](https://services.google.com/fh/files/misc/2024_final_dora_report.pdf)，但在后面的转型章节又把 J 曲线概括成「先降后升」[[7]](https://services.google.com/fh/files/misc/2024_final_dora_report.pdf)。两种表述都承认平台会经历一段绩效下降，区别在下降出现的时间。

2025 年研究的核心主题是：AI 是放大器，放大组织已有的长处，也放大它的问题[[36]](https://dora.dev/capabilities/platform-engineering/)。平台质量高时，AI 采用对组织绩效的影响变得强且正面[[36]](https://dora.dev/capabilities/platform-engineering/)。SRE-24、SRE-25 讲 Agent 进入运维时会再回到这一点：Agent 能做什么，很大程度上取决于它站在一个什么样的平台上。

![DORA 2024：用平台的团队吞吐量低约 8%，变更稳定性低 14%](assets/20-everything-as-code/fig-10.svg)

### 9.3 怎样读这些数

这些数要小心读（推论）：

1. **是相关，不是因果**。DORA 的数据来自调查，用平台的团队和不用平台的团队本来就可能不同，例如规模更大、系统更复杂。
2. **方向要重视**。即使不是因果，「上了平台，变更稳定性反而下降」也说明平台不会自动带来稳定。一个可能的解释是：平台把变更变得容易了，变更多了，每次变更经过的验证却没有变多。
3. **对应到度量表上**。平台上线以后，要把 SRE-09 的变更失败率按「走平台」和「不走平台」分开记，看 J 曲线的下降段在哪里、有多深、持续多久。

平台、模板、策略都是为了让变更走一条被保护的路。

## 第 10 章 · 【公开事故】GCVE：一个留空的参数和一条例外路径

### 10.1 经过

2024 年 5 月，Google Cloud 在官方博客上发布了一份事故说明，涉及它的一个客户在 Google Cloud VMware Engine（GCVE）上的私有云。经过是这样的：

- **2023 年初**：为了满足特定的容量放置需求，Google 的运维人员用一个内部工具部署了这个客户的一个 GCVE 私有云，走的是例外流程[[8]](https://cloud.google.com/blog/products/infrastructure/details-of-google-cloud-gcve-incident)。受影响的是客户多个 GCVE 私有云中的一个，跨两个可用区[[8]](https://cloud.google.com/blog/products/infrastructure/details-of-google-cloud-gcve-incident)。
- **开通时**：用内部工具开通这个私有云时，有一个输入参数留空了[[8]](https://cloud.google.com/blog/products/infrastructure/details-of-google-cloud-gcve-incident)。因为这个参数是空的，系统给它赋了一个当时无人知晓的默认值：固定一年的期限[[8]](https://cloud.google.com/blog/products/infrastructure/details-of-google-cloud-gcve-incident)。
- **一年后**：系统指定的一年期满，客户的 GCVE 私有云被删除[[8]](https://cloud.google.com/blog/products/infrastructure/details-of-google-cloud-gcve-incident)。因为删除是参数留空触发的，不是客户发起的删除请求，所以没有发出客户通知[[8]](https://cloud.google.com/blog/products/infrastructure/details-of-google-cloud-gcve-incident)。
- **恢复**：存放在同一区域 Google Cloud Storage 里的数据备份没有受到删除的影响，它们和第三方备份软件一起，对快速恢复起了关键作用[[8]](https://cloud.google.com/blog/products/infrastructure/details-of-google-cloud-gcve-incident)。

![GCVE：2023 年初走例外流程开通，一个参数留空，一年期满后私有云被删除](assets/20-everything-as-code/fig-11.svg)

### 10.2 和本篇的对应

这个事故没有涉及 Terraform 或 GitOps，但它的每一环都对应前面讲过的一个问题（推论）：

| 事故里的一环 | 对应的章节 | 本篇的做法会怎样挡 |
|---|---|---|
| 走例外流程，用内部工具开通 | 第 3 章例外路径、第 8 章黄金路径 | 例外路径单独列出，定期收回到标准路径 |
| 一个参数留空 | 第 5 章 allowEmpty | 期望状态里的空值要显式拒绝，不能静默取默认值 |
| 默认值是一年期限，当时无人知晓 | 第 2 章计划评审 | 计划里显示每个属性的最终值，包括默认值 |
| 到期自动删除，没有通知 | 第 2、5 章删除要第二个人确认 | 删除动作有通知、有等待期、有人确认 |
| 备份在别处，没被一起删 | SRE-11、SRE-14 的备份隔离 | 备份不和被保护对象在同一个删除路径上 |

最后一行是这次事故没有变成数据丢失的原因。备份没有和私有云一起被删，是因为它们不在同一个删除路径上；SRE-11 讲 RPO 时说过，备份的价值取决于它和主数据的故障是否独立。

### 10.3 整改

Google Cloud 列出的防范措施之一，是弃用触发这一连串事件的内部工具（该容量管理内部工具其实已在 2023 年第四季度弃用并完全自动化）[[8]](https://cloud.google.com/blog/products/infrastructure/details-of-google-cloud-gcve-incident)；这一环节现在完全自动化，由客户通过界面控制，即使需要特定的容量管理也一样[[8]](https://cloud.google.com/blog/products/infrastructure/details-of-google-cloud-gcve-incident)。说明里还说，Google Cloud 的服务按需要组合使用软删除、提前通知和人工介入作为保护措施[[8]](https://cloud.google.com/blog/products/infrastructure/details-of-google-cloud-gcve-incident)。

弃用例外工具、把那一步变成自动化的标准路径，正是第 8 章说的把例外路径收回黄金路径。对可靠性来说（推论），这次事故提醒的是：度量表上要有一列「哪些变更不走标准路径」，而且这一列要有到期日。例外流程开通的东西，一年以后还在运行，它当初的每一个参数也还在生效。

例外路径、空值、默认值、删除，这些东西在任何一种「即代码」的体系里都会出现。

## 第 11 章 · 把代码化列成一张度量表

### 11.1 度量表上多出的四列

代码化让目标有了可以比对的形态，度量表就可以多记四样东西（建议）：

1. **覆盖**：多少资源受代码管理，多少不受。
2. **漂移**：受管资源里，实际和代码不一致的有多少，多久收回。
3. **例外路径**：哪些变更不走标准路径，谁批准的，什么时候到期。
4. **执行者的失败模式**：IaC 流水线、GitOps 代理、策略引擎，各自坏了时是放行还是拒绝。

按「环境 × 执行者」一行记：

| 列 | 写什么 | 出自 |
|---|---|---|
| 覆盖率 | 受代码管理的资源数 ÷ 资源总数；未受管资源的清单 | 第 3 章 |
| 漂移 | refresh-only 计划或 OutOfSync 列出的差异数；平均收回时间 | 第 2–4 章 |
| state | 存在哪里、是否加锁、按什么边界拆分 | 第 2–3 章 |
| 同步策略 | prune、self-heal、allowEmpty 各开没开；忽略规则的清单 | 第 5 章 |
| 删除门槛 | 计划或同步里删除数超过多少要第二个人确认 | 第 2、5 章 |
| 策略 | 每条策略的模式（审计、warn、deny）；违规总数（不是报告条数） | 第 6 章 |
| 准入失败策略 | 每个 webhook 的 failurePolicy、超时、副本数、排除范围 | 第 7 章 |
| 例外路径 | 不走标准路径的变更和资源；批准人；到期日 | 第 3、8、10 章 |
| 平台变更失败率 | 走平台和不走平台的变更，各自的失败率 | 第 9 章 |

### 11.2 【示意】一张度量表

下面是一个虚构环境的几行（全部为示意数字）：

| 列 | 表上的值 | 读法 |
|---|---|---|
| 覆盖率 | 1,000 个资源，850 个受管 | 覆盖率 85%，150 个资源不在代码里，先列清单 |
| 漂移 | 受管资源中 12 个不一致 | 占受管的 1.4%，逐个查来源，收回或写进代码 |
| GitOps 同步 | 自动同步开，prune 只对无状态应用开，self-heal 开 | 事故手册里有「先挂起同步」一步 |
| 提交到生效 | Argo CD 默认轮询 | 平均等 76 秒，最长 180 秒；紧急修复配 webhook 触发 |
| 策略 | 「禁止无资源限制的 Pod」，审计模式 | 审计报告显示 20 条，总数 500 条，先清理再切 deny |
| 准入 webhook | 3 个变更型，Ignore，超时 10 秒 | 全部超时时写请求慢 30 秒，超时要改短 |
| 例外路径 | 2 个手工开通的数据库，批准于去年 | 已过到期日，本季度收回代码 |

这张表里的读法，每一条都来自前文的默认值和算例。和 SRE-18 的度量表一样，大部分风险可以在出事之前从配置里读出来（推论）。

![代码化的度量表：覆盖、漂移、例外路径、失败模式各占一列](assets/20-everything-as-code/fig-12.svg)

### 11.3 漂移是差距的一种

SRE-17 把差距定义为目标和现状的差，用错误预算表示。代码化以后，差距多了一种形态：配置的漂移。它不直接消耗错误预算，但它是错误预算的前兆（推论）：一个和代码不一致的安全组、一个忘了恢复的同步挂起、一条被忽略的差异，都是下一次事故里「为什么和我们以为的不一样」的来源。

所以漂移的处理节奏可以照搬 SRE-17 第 10 章的预算评审（建议）：每周按漂移数量和持续时间排序，前几项进入本周的工作；每季度复查例外路径和忽略规则，到期的收回。

漂移记下来、有人按周排序处理，代码化才算闭环：期望状态写下来了，和实际差多少也一直有人在看。

## 第 12 章 · 反模式与边界

### 12.1 反模式

| 反模式 | 现象 | 原因 | 改法 |
|---|---|---|---|
| state 放在本地或不加锁的存储 | state 丢失，或两次 apply 互相覆盖 | state 是执行者的记忆，没有锁就有两个执行者 | 远程存储、加锁、控制访问（第 2 章） |
| 评审推测性计划，apply 另一份 | 评审时没有的删除出现在执行里 | 两次计划之间实际状态变了 | apply 前比对两份计划，有差就重新评审（第 2 章） |
| 日常用 -target | 代码里的改动只生效了一部分 | -target 制造看不见的漂移 | 拆小配置，按故障域拆分（第 3 章） |
| 手工建的资源不收回 | 计划里永远看不到它们 | 代码管不到 | import 或 import 块收回（第 3 章） |
| prune 对所有资源打开 | 一次挪目录的提交删掉了数据库 | 期望状态里没有了就删 | 有状态资源单独管理，删除数分级（第 5 章） |
| 事故中手动修改，self-heal 改回 | 止损动作几秒后失效 | 代理按 Git 纠正 | 先挂起同步，事后写回 Git（第 5 章） |
| 忽略规则只增不减 | 越来越多的字段不再比对 | 忽略的区域不再有漂移检测 | 忽略规则列清单，定期复查（第 5 章） |
| 新策略直接 deny | 上线当天大量部署失败 | 现有违规没数清 | 先审计，再 deny（第 6 章） |
| 只看审计报告的条数 | 以为只有 20 条违规 | 每个约束默认只报 20 条 | 记总数（第 6 章） |
| webhook 默认 Fail、单副本、匹配所有命名空间 | webhook 一挂，集群建不出 Pod，自己也起不来 | 失败关闭加自锁 | 排除系统组件，多副本，短超时，变更型失败开放（第 7 章） |
| 黄金路径之外没人记 | 事故总出在没人知道的资源上 | 例外路径不受模板保护 | 例外路径单独列出，设到期日（第 8、10 章） |
| 空值静默取默认值 | 一年后某个默认行为生效 | 期望状态少了一项，没人发现 | 关键参数显式必填，计划里显示最终值（第 10 章） |

### 12.2 边界

- **工具的默认值会变**。本文引用的 Terraform、Argo CD、Flux、Gatekeeper 和 Kubernetes 的默认值，核对于 2026 年 11 月的文档；用到具体数字时查自己的版本。
- **DORA 的数字是调查数据**。8%、14%、90%、76%、5% 都来自 DORA 的调查研究，是相关关系；本文对原因的解释是推论。
- **GCVE 的经过以官方说明为准**。本文只用了说明里写明的内容；说明没有披露的内部细节，本文没有补。
- **算例是示意**。1,000 个资源、500 条违规、3 个 webhook 这些数字是构造的；轮询等待的 76 秒按均匀分布的假设推算。
- **本篇没有讲工具选型**。Terraform 与 OpenTofu、Argo CD 与 Flux、Gatekeeper 与 Kyverno 的取舍，取决于团队和已有的生态，本篇只讲它们共有的可靠性问题。
- **本篇没有讲供应链安全**。镜像签名、SBOM、依赖扫描也是「即代码」的一部分，但属于安全的范围。

这些边界之内，前面各章的做法可以排成一张清单，给一套基础设施代码和 GitOps 配置逐项检查。

## 第 13 章 · Runbook：评审一套基础设施代码和 GitOps 配置

按下面的顺序过一遍，每一项写下结果和日期。

### 13.1 IaC

- [ ] **state 受保护**：判定：state 在支持锁和访问控制的远程存储里；没有人用 -lock=false。
- [ ] **按故障域拆分**：判定：一份 state 的影响范围不超过一个区域或一层；日常操作不用 -target。
- [ ] **计划评审有门槛**：判定：评审的计划和执行的计划会被比对；删除数不为零的计划有第二个人确认。
- [ ] **漂移定期检测**：判定：refresh-only 计划按固定周期运行，差异数写进度量表。
- [ ] **覆盖率已知**：判定：有未受管资源的清单，并有收回计划。

### 13.2 GitOps

- [ ] **同步策略写明**：判定：每个应用的 prune、self-heal、allowEmpty 设置有记录和理由。
- [ ] **有状态资源单独管理**：判定：存储卷、数据库、命名空间不和无状态资源一起 prune。
- [ ] **事故时能暂停**：判定：事故手册里有挂起同步的步骤；挂起有记录，有恢复时间。
- [ ] **忽略规则可查**：判定：所有忽略规则有清单和理由，每季度复查。
- [ ] **提交到生效的时间已知**：判定：轮询间隔或 webhook 触发写在表上；紧急修复的路径算过最长等待。

### 13.3 策略和准入

- [ ] **策略先审计后拒绝**：判定：每条 deny 策略上线前有审计期，违规总数清理到可接受的水平。
- [ ] **违规记总数**：判定：表上的违规数来自总数，不是审计报告的条数上限。
- [ ] **webhook 的失败策略有理由**：判定：每个 webhook 的 failurePolicy 写明为什么是 Fail 或 Ignore；变更型的优先失败开放。
- [ ] **webhook 不会锁住自己**：判定：排除了 kube-system 和它自己的命名空间；多副本、跨故障域；超时远短于 10 秒的默认值。

### 13.4 平台和例外路径

- [ ] **黄金路径覆盖率已知**：判定：走标准路径的变更占比写进度量表。
- [ ] **例外路径有到期日**：判定：每个例外开通的资源有批准人和到期日，到期的收回。
- [ ] **关键参数不能留空**：判定：模板和工具对期限、保留期、删除保护这类参数显式必填，不静默取默认值。
- [ ] **平台本身有 SLO**：判定：流水线、GitOps 代理、策略引擎各有 SLO；走平台和不走平台的变更失败率分开记。

清单跑完，期望状态写在哪里、和实际差多少、哪些变更绕开了它，都在度量表上。下一篇讲怎样看清实际状态本身：云原生可观测，以及看清它要花多少钱。

## 延伸阅读

- 📎 [SRE-03｜地基｜可用性的乘法、冗余的加法：故障域、相关故障与爆炸半径](./03-failure-domains.md)：按故障域拆分 state 的依据
- 📎 [SRE-09｜地基｜变更是头号故障源：发布、灰度、回滚与冻结](./09-change-management.md)：配置和数据推送、变更失败率
- 📎 [SRE-11｜韧性｜容灾的目标：RTO/RPO、容灾等级与成本](./11-dr-objectives.md)：备份和主数据的故障独立
- 📎 [SRE-15｜韧性｜依赖治理：超时、重试预算、熔断、降级与亚稳态故障](./15-dependency-governance.md)：失败开放和失败关闭
- 📎 [SRE-17｜韧性｜可靠性度量：目标、现状、差距，口径与粒度](./17-reliability-metrics.md)：差距和预算评审的节奏
- 📎 [SRE-18｜云原生｜Kubernetes 时代的 SRE：控制循环、声明式与工作负载生命周期](./18-kubernetes-sre.md)：控制循环和控制器的参数
- 📎 [SRE-19｜云原生｜流量治理下沉：服务网格、网关与 Gateway API](./19-traffic-mesh-gateway.md)：网格和网关的配置也是期望状态
- 📎 [SRE-21｜云原生｜云原生可观测：OpenTelemetry、eBPF 与可观测的成本](./21-cloud-native-observability.md)：看清实际状态和它的成本

## 已知局限与修订记录

1. **默认值有版本**：工具的默认值核对于 2026 年 11 月的文档。
2. **DORA 的结论是相关**：本文对平台负面信号的解释是推论，没有因果证据。
3. **事故只用了公开说明**：GCVE 事故的细节以 Google Cloud 的说明为准。
4. **没有覆盖的部分**：没有讨论工具选型、供应链安全、多集群 GitOps 的拓扑。

修订记录：2026-11-29 初版。

## 参考文献

按正文首次引用顺序编号，资料核对于 2026 年 11 月。

[1] Google. Site Reliability Engineering: Chapter 8 Release Engineering (2016) [https://sre.google/sre-book/release-engineering/](https://sre.google/sre-book/release-engineering/)

[2] HashiCorp. Terraform State Documentation (2025) [https://developer.hashicorp.com/terraform/language/state](https://developer.hashicorp.com/terraform/language/state)

[3] HashiCorp. Terraform State Locking Documentation (2025) [https://developer.hashicorp.com/terraform/language/state/locking](https://developer.hashicorp.com/terraform/language/state/locking)

[4] OpenGitOps. GitOps Principles v1.0.0 (2021) [https://opengitops.dev](https://opengitops.dev)

[5] Argo CD Documentation (2025) [https://argo-cd.readthedocs.io/en/stable/user-guide/auto_sync/](https://argo-cd.readthedocs.io/en/stable/user-guide/auto_sync/)

[6] Kubernetes 文档 Dynamic Admission Control [https://kubernetes.io/docs/reference/access-authn-authz/extensible-admission-controllers/](https://kubernetes.io/docs/reference/access-authn-authz/extensible-admission-controllers/)

[7] Google. Accelerate State of DevOps 2024 Report. services.google.com (2024) [https://services.google.com/fh/files/misc/2024_final_dora_report.pdf](https://services.google.com/fh/files/misc/2024_final_dora_report.pdf)

[8] Google Cloud Blog, Details of Google Cloud GCVE incident (2024) [https://cloud.google.com/blog/products/infrastructure/details-of-google-cloud-gcve-incident](https://cloud.google.com/blog/products/infrastructure/details-of-google-cloud-gcve-incident)

[9] Kubernetes Documentation (2025) [https://kubernetes.io/docs/concepts/architecture/controller/](https://kubernetes.io/docs/concepts/architecture/controller/)

[10] Flux Documentation (2025) [https://fluxcd.io/flux/concepts/](https://fluxcd.io/flux/concepts/)

[11] HashiCorp. Terraform refresh Command Reference (2025) [https://developer.hashicorp.com/terraform/cli/commands/refresh](https://developer.hashicorp.com/terraform/cli/commands/refresh)

[12] HashiCorp. Terraform plan command reference (2025) [https://developer.hashicorp.com/terraform/cli/commands/plan](https://developer.hashicorp.com/terraform/cli/commands/plan)

[13] HashiCorp. Terraform Workspaces Documentation (2025) [https://developer.hashicorp.com/terraform/language/state/workspaces](https://developer.hashicorp.com/terraform/language/state/workspaces)

[14] HashiCorp. Terraform import Command Reference (2025) [https://developer.hashicorp.com/terraform/cli/commands/import](https://developer.hashicorp.com/terraform/cli/commands/import)

[15] Argo CD Documentation (2025) [https://argo-cd.readthedocs.io/en/stable/](https://argo-cd.readthedocs.io/en/stable/)

[16] Argo CD 文档 FAQ [https://argo-cd.readthedocs.io/en/stable/faq/](https://argo-cd.readthedocs.io/en/stable/faq/)

[17] Argo CD User Guide (2025) [https://argo-cd.readthedocs.io/en/stable/user-guide/sync-waves/](https://argo-cd.readthedocs.io/en/stable/user-guide/sync-waves/)

[18] Flux Documentation (2025) [https://fluxcd.io/flux/components/kustomize/kustomizations/](https://fluxcd.io/flux/components/kustomize/kustomizations/)

[19] Argo CD Documentation (2025) [https://argo-cd.readthedocs.io/en/stable/user-guide/diffing/](https://argo-cd.readthedocs.io/en/stable/user-guide/diffing/)

[20] Open Policy Agent. OPA 官方文档. openpolicyagent.org, 2026 [https://www.openpolicyagent.org/docs/latest/](https://www.openpolicyagent.org/docs/latest/)

[21] Open Policy Agent. Philosophy. openpolicyagent.org, 2026 [https://www.openpolicyagent.org/docs/latest/philosophy/](https://www.openpolicyagent.org/docs/latest/philosophy/)

[22] Gatekeeper. Introduction. open-policy-agent.github.io, 2026 [https://open-policy-agent.github.io/gatekeeper/website/docs/](https://open-policy-agent.github.io/gatekeeper/website/docs/)

[23] Kyverno. Introduction. kyverno.io, 2026 [https://kyverno.io/docs/](https://kyverno.io/docs/)

[24] Kyverno. Introduction. kyverno.io, 2026 [https://kyverno.io/docs/introduction/](https://kyverno.io/docs/introduction/)

[25] Kubernetes. Validating Admission Policy. kubernetes.io, 2026 [https://kubernetes.io/docs/reference/access-authn-authz/validating-admission-policy/](https://kubernetes.io/docs/reference/access-authn-authz/validating-admission-policy/)

[26] Kubernetes. Admission Control. kubernetes.io, 2026 [https://kubernetes.io/docs/reference/access-authn-authz/admission-controllers/](https://kubernetes.io/docs/reference/access-authn-authz/admission-controllers/)

[27] AWS. Controls in AWS Control Tower. docs.aws.amazon.com (2026) [https://docs.aws.amazon.com/controltower/latest/userguide/controls.html](https://docs.aws.amazon.com/controltower/latest/userguide/controls.html)

[28] AWS. Service Control Policies in AWS Organizations. docs.aws.amazon.com (2026) [https://docs.aws.amazon.com/organizations/latest/userguide/orgs_manage_policies_scps.html](https://docs.aws.amazon.com/organizations/latest/userguide/orgs_manage_policies_scps.html)

[29] Microsoft. Azure Policy definition effect basics. docs.microsoft.com (2025) [https://docs.microsoft.com/en-us/azure/governance/policy/concepts/effects](https://docs.microsoft.com/en-us/azure/governance/policy/concepts/effects)

[30] Google Cloud. Organization Policy overview. cloud.google.com (2026) [https://cloud.google.com/resource-manager/docs/organization-policy/overview](https://cloud.google.com/resource-manager/docs/organization-policy/overview)

[31] Gatekeeper. Audit. open-policy-agent.github.io (2026) [https://open-policy-agent.github.io/gatekeeper/website/docs/audit/](https://open-policy-agent.github.io/gatekeeper/website/docs/audit/)

[32] Kubernetes 文档 Admission Webhook Good Practices [https://kubernetes.io/docs/concepts/cluster-administration/admission-webhooks-good-practices/](https://kubernetes.io/docs/concepts/cluster-administration/admission-webhooks-good-practices/)

[33] CNCF TAG App Delivery. CNCF Platforms White Paper. tag-app-delivery.cncf.io (2023) [https://tag-app-delivery.cncf.io/whitepapers/platforms/](https://tag-app-delivery.cncf.io/whitepapers/platforms/)

[34] Backstage. What is Backstage. backstage.io (2026) [https://backstage.io/docs/overview/what-is-backstage](https://backstage.io/docs/overview/what-is-backstage)

[35] CNCF TAG App Delivery. Platform Engineering Maturity Model. tag-app-delivery.cncf.io [https://tag-app-delivery.cncf.io/whitepapers/platform-eng-maturity-model/](https://tag-app-delivery.cncf.io/whitepapers/platform-eng-maturity-model/)

[36] Google. DORA Capabilities: Platform Engineering. dora.dev (2025) [https://dora.dev/capabilities/platform-engineering/](https://dora.dev/capabilities/platform-engineering/)

---

上一篇：[SRE-19｜云原生｜流量治理下沉：服务网格、网关与 Gateway API](./19-traffic-mesh-gateway.md) · [目录](./README.md) · 下一篇：[SRE-21｜云原生｜云原生可观测：OpenTelemetry、eBPF 与可观测的成本](./21-cloud-native-observability.md)
