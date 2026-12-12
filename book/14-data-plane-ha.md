# SRE-14｜韧性｜数据面高可用：数据库、缓存、KV 的副本、一致性与故障域

> **一句话**：数据面的可用性是用一致性和延迟换来的。多数派复制用每次写多等一个 RTT 换已确认的写不丢；异步复制用一个丢写窗口换延迟；Dynamo 式复制用冲突换写一直可用；缓存整片失效时会把读压力一次压到数据库上。选型和配置时回答三个问题：切换时最多丢多少已确认的写，切换要多久，谁来判定主已经死了。
>
> 🎯 **这篇文档解决什么问题**：数据层出故障时，常见的情形是：以为有从库就不会丢数据，切主后才发现最后几秒的写没了；副本数够，却摆在同一个故障域里；网络分区时两边各有一个主在写；缓存整片失效，数据库被读请求压垮；切主工具或元数据服务自己先出了问题。这篇讲多数派、主从、跨可用区仲裁、Dynamo 式四类复制各自能兑现多少 RPO 和切换用时，讲 Redis 和缓存的失效方式、主是否已死由谁判定，再读两起 DynamoDB 公开事故和几份 Jepsen 独立测试。
>
> 使用方式：第 1–3 章讲框架和多数派复制；第 4–6 章讲主从、云数据库的仲裁和 Dynamo 式复制，选型时最常用；第 7–9 章讲 Redis、缓存和判主；第 10–11 章讲公开事故和度量表。一个存储要上线，直接翻第 13 章的清单。读前最好知道 SRE-03 的故障域和 SRE-11 的 RPO。文中公开数据核对于 2026 年 11 月。

## 导读 · 先给结论

- **流量能切，已写的数据切不走。** SRE-13 讲的流量切过去只需几分钟；数据层要回答的是哪个副本上的数据最新，以及没复制出去的写怎么办[[1]](https://raft.github.io/raft.pdf)。

- **多数派复制用 RTT 换不丢已确认的写。** Raft 条目复制到多数派才算提交[[1]](https://raft.github.io/raft.pdf)；同一个数据中心里一次往返约 1 毫秒，美国境内约 45 毫秒，纽约到伦敦约 70 毫秒[[2]](https://sre.google/sre-book/managing-critical-state/)，副本摆得越远，每次写多等的就越多，换来的是已确认的写不丢。

- **异步复制无法保证不丢写，丢写窗口由参数限制。** Redis 是异步复制，无法保证从库收到写[[3]](https://redis.io/docs/latest/operate/oss_and_stack/management/replication/)；PostgreSQL 的 synchronous_commit 五档各自换不同的失败模式[[4]](https://www.postgresql.org/docs/current/runtime-config-wal.html)。窗口有多大，取决于配置。

- **副本摆法和份数一样重要。** Aurora 六份 4/3 仲裁，失去一个可用区加一个节点仍能读[[5]](https://web.stanford.edu/class/cs245/readings/aurora.pdf)；但 2023 年 Spanner 在 europe-west9 因为摆放错误，一栋楼断电就失去了仲裁[[6]](https://status.cloud.google.com/incidents/dS9ps52MUnxQfyDGPfkY)。摆对了才有容错能力。

- **谁判定主已经死了，比怎么切更难。** 仅靠心跳无法正确选主[[2]](https://sre.google/sre-book/managing-critical-state/)；2020 年 Jepsen 发现 etcd 3.4.3 的锁在根本上不安全[[7]](https://jepsen.io/analyses/etcd-3.4.3)。判错的代价是两个主同时写。

SRE-11 定了 RPO 和 RTO 的目标，SRE-13 讲了流量怎么切走；本篇回答数据层能兑现多少：每种复制方式在切换时最多丢多少已确认的写、切换要多久、谁来判定主已经死了。

![五种复制方式在 RPO、切换延迟、主选判定上的回答不同](assets/14-data-plane-ha/fig-01.svg)



## 第 1 章 · 流量切得走，已写的数据切不走

### 1.1 对照：流量改变指向，数据需要同步

SRE-13 讲的是故障时流量怎么改变指向，回答的是「请求去哪」。DNS 从一个区域的地址切到另一个区域，负载均衡把权重从一个可用区挪走，客户端从一台主机换到备用主机，按 SRE-13 的度量表，这些动作是秒级到分钟级的。流量是无状态的，切过去就完了。

数据层要回答的是另一个问题：流量切过去之后，新接手的副本上有没有旧主已经确认过的全部写入。GitHub 2018 年 10 月 21 日的事故是一个直观的例子。美东网络枢纽和美东主数据中心之间断网 43 秒[[8]](https://github.blog/2018-10-30-oct21-post-incident-analysis/)，期间数据库主库被切到了美西；东岸集群里有几秒钟的写入还没复制到西岸[[8]](https://github.blog/2018-10-30-oct21-post-incident-analysis/)。这几秒的写，在新主上不存在，在旧主上存在；网络恢复后应用层立刻切向美西新主，两边各自有了对方没有的写入。最终没有用户数据丢失，但这几秒的写要人工核对[[8]](https://github.blog/2018-10-30-oct21-post-incident-analysis/)，整个降级持续了 24 小时 11 分钟[[8]](https://github.blog/2018-10-30-oct21-post-incident-analysis/)，SRE-11 从 RPO 的角度读过这起事故。

这就是数据切不走的意思：流量的切换是一个指向的改变，数据的切换是一次「新主上的数据是否完整」的判断，判断错了，代价不是慢几分钟，而是丢写或分叉。

### 1.2 从 GitHub 2018 看三个决策点

GitHub 的事故暴露了选择复制方式时要回答的三个问题。首先，**切换时最多丢多少已确认的写**（RPO 的实际值）。异步复制时，这个值就是切换那一刻来不及复制出去的最后一批写，它的大小随复制延迟变化，第 4 章会把它算成一个数。

其次，**切换要多久**。从检测到主已经坏，到选出新主，到客户端发现新主地址，每一步都需要时间。快速检测需要心跳，快速选主需要多数派共识或者别的机制，快速发现需要客户端及时探测。整个链条最慢的地方决定了切换用时。

第三，**谁来判定主已经死了**。这个决定比怎么切还要关键。如果判错了，原来的主没死，只是网络分区了，你新选的主上写，原来的主也还在写，就成了两个主同时在线，双写的结果可能是数据不一致或冲突。

GitHub 的例子三个问题都碰到了：异步复制让切换时有几秒的写没出去（第一问）；切到美西之后，这几秒的写挡住了反向复制，恢复要花很长时间（第二问）；43 秒的断网就足以触发切主，判定主「死了」的门槛相对于网络抖动太低（第三问）。

### 1.3 三个问题的框架

后面各章依次看每种复制方式怎么回答这三个问题。先把答案的样子摆出来（细节和出处在各章）：

| 复制方式 | 切换时最多丢多少已确认的写 | 切换要多久 | 谁判定主已死 |
|---|---|---|---|
| 多数派（Raft、Paxos） | 不丢 | 约一个选举超时，加客户端找到新主 | 多数派投票 |
| 主从同步 | 按同步级别定，最严的一档不丢 | 取决于外部切换工具 | 外部工具或人 |
| 主从异步 | 复制延迟内的写 | 取决于外部切换工具 | 外部工具或人 |
| Dynamo 式无主 | 不切主，冲突留给读 | 无需切换 | 无主 |
| 缓存 | 缓存不是事实来源，丢的是命中率 | 预热时间 | 客户端或代理 |

这张表的每一格都要用自己系统的实测替换（第 11 章）。

以 Raft 为例。Raft 的日志条目只有复制到集群多数节点之后才算提交，这是 RPO = 0 的基础。切换用时下限是一次选举超时，通常 150–300 毫秒，加上客户端发现新主。谁来判定主死了？多数派的投票天然决定了只要多数派在线，就能选出新主；少数派分区不会选主，因为拿不到多数票。

代价是什么？每次写都要多等一个 RTT。三副本在一个数据中心内，RTT 约 1 毫秒，提交比单机多等约 1 毫秒；副本放到美国两岸，多等的就是 45 毫秒量级。用 RTT 换已确认的写不丢，就是第 2 章 PACELC 里「平时」那一半的代价。

三个问题背后是同一组取舍：一致性、可用性和延迟。CAP 讲的是网络分区时怎么选，平时付出的代价藏在每次写的延迟里。


## 第 2 章 · CAP 只说分区时的取舍，PACELC 补上平时的延迟

### 2.1 CAP 定理及其常见误读

CAP 定理由 Fox 和 Brewer 在 2000 年左右提出，表述为一致性（Consistency）、可用性（Availability）和分区容错性（Partition tolerance）不能同时满足[[9]](https://arxiv.org/pdf/1509.05393)，分布式系统必须从中选两个。这个定理常被误读成"三选二"，仿佛你可以选择要不要分区。但分区不是可选项，网络故障在实际运行中随时可能发生。

正确的理解是：当发生网络分区时，系统要在一致性（CP）和可用性（AP）之间选一个。停止服务以保证一致性，或者冒着不一致的风险继续服务。平时没有分区，系统可以同时拥有强一致性和高可用性。

这个理解很重要，因为它决定了平时和故障时的两套设计。平时我们可以用多数派复制保证一致性同时保持可用性。故障时一旦分区了，非多数派一侧要么停写（CP），要么继续写但接受数据丢失或冲突（AP）。

### 2.2 PACELC：平时一致性对延迟的代价

更完整的框架是 PACELC 定理，它补上了 CAP 中缺少的另一半。平时（Else，即没有分区时），一致性和延迟（Latency）之间也有权衡，这种权衡在每个请求里都在发生[[9]](https://arxiv.org/pdf/1509.05393)。

想要强一致性，就要在写时等待多个副本的确认。这个等待时间取决于网络延迟和磁盘延迟。要更低的延迟，就要降低一致性保证——可以让从库的更新变成异步的，也可以允许读到陈旧的数据。

这两个定理串起来的完整画面是：分区时在 CP 和 AP 中选，平时在强一致和低延迟中选。多数派复制在分区时选一致、平时付延迟；异步复制的主从平时选低延迟，代价是切换时那段丢写窗口。

### 2.3 【示意】多数派提交的延迟

多数派共识系统的提交延迟取决于第 ⌊N/2⌋ 个最快的跟随者的响应时间。三副本需要 1 个跟随者确认，五副本需要 2 个跟随者确认。

示意：三个副本放在一个区域里的三个可用区，往返按 1 毫秒量级算。每次写要等最快的那个跟随者确认，如果每次确认前还要落一次盘、一次小随机写 10 毫秒，提交就是 1 + 10 = 11 毫秒左右，这时瓶颈在磁盘，不在网络。

把三个副本放到纽约、美国西岸和伦敦。按 SRE 书给的典型值，美国境内往返约 45 毫秒，纽约到伦敦约 70 毫秒[[2]](https://sre.google/sre-book/managing-critical-state/)。领导者在纽约，两个跟随者里等更快的那个，提交要 45 毫秒。

五个副本：2 个在美东、2 个在美西、1 个在伦敦，领导者在美东。多数派是 3 个，除领导者外要再等 2 个跟随者：同在美东的那个约 1 毫秒就回来，第二个是美西两个里更快的那个，约 45 毫秒，提交仍是 45 毫秒。多加两个副本没有让写变慢，却多扛了一个副本的故障；代价是美西整体断开时，美东加伦敦只有 3 个，正好够多数派，再坏一个就写不进去。

另一个限制来自磁盘。SRE 书的估算是：小随机写要 10 毫秒量级时，共识操作的速率被限制在每秒约 100 次[[2]](https://sre.google/sre-book/managing-critical-state/)。生产上的系统靠批量提交和流水线绕过这个上限，但单个请求的提交延迟还是这个量级。

![多数派提交的延迟由第 ⌊N/2⌋ 个最快的跟随者决定](assets/14-data-plane-ha/fig-02.svg)


### 2.4 推论：副本越分散，扛的故障域越大，延迟的代价越高

这就是 PACELC 里「E」那一半：为了让副本分散到更大的故障域，每次写都要多付一个更长的 RTT。

只在一个区域里跑的系统，多数派复制多出来的 1 毫秒量级通常不是瓶颈；副本跨区域时，每次提交多等 45 或 70 毫秒，一个要串行写十次的请求就多出半秒以上。这时就要在设计上做权衡：是用更宽松的一致性级别（比如允许从库有延迟），还是接受全球同步的高延迟，或者在不同地区用不同的复制策略。

决定副本摆在哪里，就是在用 RTT 换能扛住的故障域大小。划不划算看 SRE-11 的分级：区域故障下 RPO 要求为零的数据，才值得每次写付跨区域的 RTT。


## 第 3 章 · 多数派复制：多等一个 RTT，换已确认的写不丢

### 3.1 多数派共识的核心机制

Raft 和 Paxos 都是通过多数派共识来实现强一致性的。Raft 把共识过程分解为三部分来提高可理解性：领导者选举、日志复制和安全性[[1]](https://raft.github.io/raft.pdf)。

核心思想很简单。日志条目只有复制到集群多数节点之后才算提交[[1]](https://raft.github.io/raft.pdf)。一旦提交了，这个条目就永远不会被丢弃，因为要选出新的领导者，候选者必须获得多数派的票。而任何多数派的投票，必然包含至少一个包含前一个已提交条目的节点[[1]](https://raft.github.io/raft.pdf)。这就保证了每个已提交的条目至少在一个投票节点那里。

在日志复制的过程中，只要多数派在线，系统就能接受、复制和应用新的条目[[1]](https://raft.github.io/raft.pdf)。领导者通过周期性心跳维持权威[[1]](https://raft.github.io/raft.pdf)。每个领导者都有一个 term 号，term 号随时间单调递增，新的候选者会有更大的 term 号，这样可以检测并替换过期的领导者[[1]](https://raft.github.io/raft.pdf)。

Paxos 的原理类似，只是表述不同。接受者可以接受多个提议者的提议，但只有获得多数派接受的值才算被选定[[10]](https://lamport.azurewebsites.net/pubs/paxos-simple.pdf)。每一轮共识都依赖于多数派，所以安全性有相同的保证。

### 3.2 切主时序和选举超时的关键性

Raft 对时序有一个重要的要求，即：广播时间 ≪ 选举超时 ≪ 平均故障间隔时间（MTBF）[[1]](https://raft.github.io/raft.pdf)。

广播时间是一条 RPC 往返的时间。由于 Raft 的 RPC 要持久化信息到磁盘，广播时间通常在 0.5 到 20 毫秒之间[[1]](https://raft.github.io/raft.pdf)。选举超时是一个随机的时间间隔，通常在 150 到 300 毫秒之间选取，以避免多个候选者同时分票[[1]](https://raft.github.io/raft.pdf)。

按这两个范围推算，选举超时是广播时间的 7.5 到 600 倍。这个比例保证了在正常情况下，领导者的心跳能在选举超时前到达所有跟随者，所以不会误触发选举。当领导者真的崩溃时，跟随者会在等不到心跳的情况下触发选举，通常需要一个选举超时的时间。

切主的总用时大约等于一个选举超时（150–300 毫秒），加上客户端发现新领导者的时间（可能需要重试，从毫秒到秒级不等）。如果想要更快的切主，就要调小选举超时；但调得太小会导致在网络不稳定时频繁误触发选举。这是一个权衡。

### 3.3 成员数与容错能力

三个成员的集群可以容忍 1 个故障，五个可以容忍 2 个，七个可以容忍 3 个[[11]](https://etcd.io/docs/v3.5/faq/)。模式很清楚：n 个成员可以容忍 ⌊(n-1)/2⌋ 个故障。

节点也不是越多越好。成员数加到偶数时，容错能力不增加[[11]](https://etcd.io/docs/v3.5/faq/)。比如 4 个成员要 3 个投票才能提交（多数派），和 3 个成员要 2 个投票一样，只能容忍 1 个故障。集群更大了，网络通信更多，可容忍的故障数却没变。

这就是为什么 etcd FAQ 建议奇数个成员[[11]](https://etcd.io/docs/v3.5/faq/)。而且在网络分区时，奇数可以保证始终有一侧是多数派，能继续运行[[11]](https://etcd.io/docs/v3.5/faq/)。

把容错个数换成概率：假设每个成员在任一时刻独立地以概率 p 不可用，每个成员是一次伯努利试验，多数派可用的概率可以从二项分布读出[[31]](https://brooker.co.za/blog/2021/01/06/quorum-availability.html)：

$$P(\text{多数派可用}) = \sum_{j=\lfloor n/2 \rfloor + 1}^{n} \binom{n}{j} (1-p)^{j} p^{\,n-j}$$

p = 1% 时，3、4、5、7 个成员丢失多数派的概率分别约为 3.0×10⁻⁴、5.9×10⁻⁴、9.9×10⁻⁶、3.4×10⁻⁷（本文推算）。4 个成员比 3 个更差：它同样只能坏 1 个，可能坏的成员却多了一个。这个算式只在故障相互独立时成立。Brooker 的看法是，单机故障只在 p 很小时近似独立，p 一高往往有共同原因（电源、网络、人为操作），一旦故障相关，上面的算式大多失效，起决定作用的是相关的原因[[31]](https://brooker.co.za/blog/2021/01/06/quorum-availability.html)。跨可用区部署时把整个可用区当作故障单元，3 个可用区可以选 9 个成员，丢掉一整个可用区（3 个成员）再坏一个，仍保有多数派[[31]](https://brooker.co.za/blog/2021/01/06/quorum-availability.html)。

![多数派：成员加到偶数不多容一个故障](assets/14-data-plane-ha/fig-03.svg)

SRE 书的建议是跑 5 个副本，这样可以容忍 2 个故障，同时不会太多[[2]](https://sre.google/sre-book/managing-critical-state/)。每多加一个成员，写的延迟和网络通信都会增加，因为需要复制到更多的节点。

### 3.4 已提交和未提交的边界

多数派保证的是已提交的条目不会丢。但什么是已提交？在 Raft 里很明确：领导者把条目复制到多数派后就算提交。切主时，Raft 的投票规则要求候选者自身日志至少与多数派一样新才能当选，因此新领导者当选那一刻就已经持有全部已提交的条目，无需从跟随者拉取日志。

但没有提交的写在切主时可能会丢。比如一个写请求到达了领导者但还没复制到多数派，这时领导者崩溃了。新选出的领导者的日志可能不包含这个写。客户端没有收到 ack，所以应该重试。这就是为什么 SRE-15 讲的依赖治理很重要——客户端要能幂等重试。

多数派复制把三个问题都交给了投票：已确认的写不丢，切换约一个选举超时，判定由多数派做出。代价是每次写多一个 RTT。主从复制不付这个代价，丢写窗口交给了参数。

## 第 4 章 · 主从复制：丢写窗口是一个参数

关系型数据库常见的高可用做法是主从复制：主库接受全部写入，把日志发给一个或几个从库，主库坏了就提升一个从库。和多数派复制相比，主从复制把「等谁确认」做成了配置项，于是切换时丢多少写，也成了一个参数。

PostgreSQL 是最好读的例子。配置了同步从库以后，事务提交要等这些从库确认收到 WAL 记录才能返回[[12]](https://www.postgresql.org/docs/current/runtime-config-replication.html)；用 `ANY N` 还可以写成仲裁式，等列表里任意 N 个同步从库确认即可[[13]](https://www.postgresql.org/docs/current/warm-standby.html)。等到哪一步，由 synchronous_commit 决定，它有五个取值：remote_apply、on（默认）、remote_write、local、off[[4]](https://www.postgresql.org/docs/current/runtime-config-wal.html)。文档用一张表列出每一档保证什么[[4]](https://www.postgresql.org/docs/current/runtime-config-wal.html)：

| synchronous_commit | 本地持久提交 | 从库 PG 崩溃后仍持久 | 从库操作系统崩溃后仍持久 | 从库查询可见 |
|---|---|---|---|---|
| remote_apply | ✓ | ✓ | ✓ | ✓ |
| on（默认） | ✓ | ✓ | ✓ | |
| remote_write | ✓ | ✓ | | |
| local | ✓ | | | |
| off | | | | |

remote_apply 要等从库收到并应用了提交记录，让它在从库的查询里可见[[4]](https://www.postgresql.org/docs/current/runtime-config-wal.html)；on 等从库把记录写到持久存储；remote_write 只等从库把记录交给操作系统，从库的操作系统崩溃时，还没刷盘的那部分会丢；local 只等本地刷盘；off 连本地刷盘都不等。从上往下每降一档，提交少等一步，多出一种会丢已确认写的故障。

![PostgreSQL synchronous_commit 五档的保证](assets/14-data-plane-ha/fig-04.svg)

这张表的粒度可以细到单个事务。即使开了同步复制，单个事务也可以把 synchronous_commit 设成 local 或 off，不等复制确认[[12]](https://www.postgresql.org/docs/current/runtime-config-replication.html)。同一个库里，日志类写入可以在会话级设成 local 换延迟，账务类写入保持 on 或 remote_apply。好处是灵活，代价是这个库的 RPO 不再是一个数：「这个库配了同步复制」推不出「RPO 是 0」，要看有多少事务、哪些事务在会话里把它调低了。度量表上要按事务类型分别记，第 11 章的表留了这一栏。

异步复制没有这张表，丢写窗口取决于两个量：写入速率和复制延迟。示意：每秒 5,000 个已确认的写，复制延迟 0.1 秒、1 秒、10 秒时，切主那一刻最多有 500、5,000、50,000 个已确认的写还没到从库。算式是「最多丢的写 = 写入速率 × 复制延迟」。复制延迟本身是一个分布，按平均延迟估会低估：如果 P99 延迟是 1 秒，那么有 1% 的时间里，未复制的写超过 1 秒的量，切主恰好落在这段时间就丢得更多（推论）。所以 RPO 依据要写成「按 P99 或最大延迟算」，并给复制延迟配告警。

![异步复制的丢写上限 = 写入速率 × 复制延迟](assets/14-data-plane-ha/fig-05.svg)

Redis 给了一个折中的参数。配置 `min-replicas-to-write 1` 和 `min-replicas-max-lag 10` 以后，主库写不到至少 1 个从库就停止接受写；文档同时说明，因为是异步复制，这种场景下无法完全避免丢数据，这组参数只是限制旧主和新主之间分叉的大小[[14]](https://redis.io/docs/latest/operate/oss_and_stack/management/sentinel/)。按参数推算，被隔离的主库最多再接受约 10 秒的写就会停下，所以丢写窗口的上界是约 10 秒的写入量，不是 0。这组参数用一部分可用性（主库在没有从库确认时停写）换了一个有上界的丢写窗口，第 7 章会看到它为什么必要。

Kafka 是同一个旋钮的另一种做法。acks=all 时，确认发生在当前所有 in-sync 副本（ISR）都收到消息之后[[15]](https://raw.githubusercontent.com/apache/kafka/trunk/docs/design/design.md)。「当前」两个字是关键：文档的例子是，topic 只有两个副本、坏了一个，ISR 只剩 1 个，这时 acks=all 的写仍然成功，但剩下那个副本也坏了，这些写就会丢[[15]](https://raw.githubusercontent.com/apache/kafka/trunk/docs/design/design.md)。acks=all 在这一刻等的只是一台机器。要给它加下限，用 topic 的 min.insync.replicas，producer 要求写到全部 ISR 时会检查这个下限[[15]](https://raw.githubusercontent.com/apache/kafka/trunk/docs/design/design.md)。按文档推算三种配置：

| 副本数 | min.insync.replicas | 还能写时最多坏几台 | ISR 最少时，已确认的写在几台上 |
|---|---|---|---|
| 2 | 1 | 1 | 1 |
| 3 | 1 | 2 | 1 |
| 3 | 2 | 1 | 2 |

前两行在最坏时都退化成一份副本，再坏一台就丢已确认的写；第三行少扛一台故障，但已确认的写至少在两台上。另一个参数 unclean.leader.election.enable 允许不在 ISR 里的副本当选领导者，用于宁要可用、不要一致的场景[[15]](https://raw.githubusercontent.com/apache/kafka/trunk/docs/design/design.md)。不在 ISR 里的副本可能缺一段已经确认过的消息，它当选以后，这段消息就没了。打开这个参数前，在度量表上写清楚最坏会丢多少。

主从复制把选择交给了每个库、每个 topic，甚至每个事务：参数配成什么样，丢写窗口就是什么样。另一些系统把这件事做进了存储层的仲裁，Aurora 和 Spanner 用份数和摆法回答「坏一个可用区再坏一台机器，还能不能读写」。

## 第 5 章 · 跨可用区的仲裁：份数和摆法一起决定扛什么

Aurora 把每段数据复制 6 份，写仲裁 4/6、读仲裁 3/6[[5]](https://web.stanford.edu/class/cs245/readings/aurora.pdf)：一次写要落到至少 4 份才算成功，一次读从任意 3 份里取。按仲裁的条件检查：读仲裁加写仲裁是 3 + 4 = 7，大于总份数 6，任何一次读至少和最近一次写共享一份，读得到最新的数据；写仲裁的两倍是 8，大于 6，两次互相冲突的写不可能都凑够 4 份。

6 份按每个可用区 2 份摆在 3 个可用区里。论文给出的结论是：丢一个可用区加一个节点（共 3 个节点）仍可读，丢任意两个节点（包括一整个可用区）仍可写[[5]](https://web.stanford.edu/class/cs245/readings/aurora.pdf)。逐个情形复算：

| 故障情形 | 剩余份数 | 可写（需 4） | 可读（需 3） |
|---|---|---|---|
| 坏 1 个节点 | 5 | ✓ | ✓ |
| 坏 1 个可用区（2 个节点） | 4 | ✓ | ✓ |
| 坏 1 个可用区加 1 个节点 | 3 | ✗ | ✓ |
| 坏 2 个可用区 | 2 | ✗ | ✗ |
| 对照：3 份每区 1 份、多数派 2/3，坏 1 个可用区加 1 个节点 | 1 | ✗ | ✗ |

最后一行是推论：常见的三副本每个可用区一份，在「一个可用区整体不可用，同时另一个可用区里恰好坏了一台」时读写都停。Aurora 多出来的 3 份，买的就是这种叠加故障下还能读。

![Aurora 6 份 4/3 仲裁：丢一个 AZ 加一个节点仍可读](assets/14-data-plane-ha/fig-06.svg)

份数只回答了一半。另一半是坏掉的那份多久能补回来：Aurora 的做法是把平均修复时间（MTTR）压得足够短，让修复期间再遇到一次不相关故障的概率足够低[[5]](https://web.stanford.edu/class/cs245/readings/aurora.pdf)。份数决定能同时坏几个，MTTR 决定「同时」这个窗口有多宽；两者合起来是实际能扛住的叠加故障。度量表上写副本这一栏时，要把补副本的实测时长一起写上。

Spanner 走的是共识路线。每个 spanserver 在每个 tablet 之上实现一个 Paxos 状态机来做复制[[16]](https://static.googleusercontent.com/media/research.google.com/en//archive/spanner-osdi2012.pdf)；写必须在 Paxos 领导者那里发起，读可以直接访问任何一个足够新的副本[[16]](https://static.googleusercontent.com/media/research.google.com/en//archive/spanner-osdi2012.pdf)。Cloud Spanner 的文档写得更直白：投票副本对每个写请求投票，通过以后才提交[[17]](https://cloud.google.com/spanner/docs/replication)。复制同时服务于全球可用性和就近访问，客户端在副本之间自动切换[[16]](https://static.googleusercontent.com/media/research.google.com/en//archive/spanner-osdi2012.pdf)。它的一致性保证是外部一致性：如果事务 T1 在 T2 开始之前提交，T1 的提交时间戳一定小于 T2 的[[16]](https://static.googleusercontent.com/media/research.google.com/en//archive/spanner-osdi2012.pdf)。

份数和协议都对，摆法错了照样出事。2023 年 4 月 25 日 16:46（美西时间），Google Cloud europe-west9 区域一个数据中心的冷却水管漏水[[6]](https://status.cloud.google.com/incidents/dS9ps52MUnxQfyDGPfkY)。这个区域由三栋冷却、供电、网络各自独立的楼组成[[6]](https://status.cloud.google.com/incidents/dS9ps52MUnxQfyDGPfkY)，Google 内部有一套区域 Spanner，作为 IAM 和多个区域控制面的后端数据库[[6]](https://status.cloud.google.com/incidents/dS9ps52MUnxQfyDGPfkY)。按设计，它应该在三栋楼里各有一个副本[[6]](https://status.cloud.google.com/incidents/dS9ps52MUnxQfyDGPfkY)；实际上副本没有在三栋楼之间正确分布，受影响的楼断电以后，它失去了仲裁[[6]](https://status.cloud.google.com/incidents/dS9ps52MUnxQfyDGPfkY)。区域 Spanner 在 4 月 26 日 12:47 恢复，依赖它的 IAM 到 14:42 才恢复[[6]](https://status.cloud.google.com/incidents/dS9ps52MUnxQfyDGPfkY)。从漏水算到 Spanner 恢复约 20 小时（复算 20.02 小时）。事后 Google 在逐个区域审计内部区域 Spanner 的分配，确认每个区域都满足故障隔离的要求[[6]](https://status.cloud.google.com/incidents/dS9ps52MUnxQfyDGPfkY)。

报告写明了具体摆错的方式：三个副本中有两个落在断电那栋楼的两个不同集群里，断电后只剩一个副本，凑不齐三份要两份的多数派[[6]](https://status.cloud.google.com/incidents/dS9ps52MUnxQfyDGPfkY)。这起事故说明两件事。第一，「三副本」写在设计文档里，不代表三份真的在三个故障域里，摆放要单独核对，而且要定期核对，因为扩容、迁移都可能把它悄悄改掉。第二，一个区域里被 IAM 和多个控制面共用的存储，它的摆法错误会变成整个区域的故障，SRE-11 从 RTO 的角度读过这起事故。第 11 章的度量表里，副本摆放一栏要写到「每个故障域几份」。

到这里讲的复制方式都有一个主或领导者，也都要回答「谁判定它死了」。Dynamo 式复制换了一个思路：不选主，每个节点都能写，冲突留到读的时候处理。

## 第 6 章 · Dynamo 式复制：写一直可用，冲突留到读时处理

Dynamo 用一致性哈希做分区和复制，用对象版本来协调一致性[[18]](https://www.allthingsdistributed.com/files/amazon-dynamo-sosp2007.pdf)。它不强制严格的仲裁成员，而是用「松弛仲裁」（sloppy quorum）：读写都在哈希环上排在前面的 N 个健康节点上执行[[18]](https://www.allthingsdistributed.com/files/amazon-dynamo-sosp2007.pdf)。某个本该存这份数据的节点暂时不在线，写就先落到环上的下一个健康节点，等原节点回来再交还，这叫提示移交（hinted handoff）；论文把松弛仲裁和提示移交列为处理临时故障的手段，在部分副本不可用时仍保证可用性和持久性[[18]](https://www.allthingsdistributed.com/files/amazon-dynamo-sosp2007.pdf)。不同节点上可能同时出现同一个对象的不同版本，Dynamo 用向量时钟记录版本之间的因果关系[[18]](https://www.allthingsdistributed.com/files/amazon-dynamo-sosp2007.pdf)，能排出先后的保留新的，排不出先后的就是并发版本，交给应用合并。写一直可用，代价是读的一方要会处理多个版本。

Cassandra 继承了这个思路。它是多主复制，每个分区复制到集群里的多个节点[[19]](https://cassandra.apache.org/doc/latest/cassandra/architecture/dynamo.html)，复制因子（RF）决定每个分区存几份[[19]](https://cassandra.apache.org/doc/latest/cassandra/architecture/dynamo.html)。和 Dynamo 不同，它不用向量时钟，而是用 mutation 时间戳做版本来保证最终一致[[19]](https://cassandra.apache.org/doc/latest/cassandra/architecture/dynamo.html)：同一列有多个版本时，时间戳大的赢，也就是「最后写赢」（LWW）。这样读的一方不用合并版本，但正确性压在了时钟上：一台时钟偏快的节点写入的旧值，时间戳可能比之后在别的节点写入的新值还大，新值就被旧值盖掉了。SRE-12 算过多活下这类冲突的量级。

一致性级别是 Dynamo 的 R + W > N 机制的一个版本：运维可以按操作配置读要多少个节点参与（R）、写要多少个节点参与（W），让两者之和大于复制因子（N）[[19]](https://cassandra.apache.org/doc/latest/cassandra/architecture/dynamo.html)。一般来说，读的一致性级别包含的节点足够多、能保证和写的仲裁相交时，写对后续的读可见[[19]](https://cassandra.apache.org/doc/latest/cassandra/architecture/dynamo.html)。

用 N = 3 把九种组合算一遍。ONE 是 1 个节点，QUORUM 是多数派 ⌊3/2⌋ + 1 = 2 个，ALL 是 3 个：

| 写 \ 读 | ONE | QUORUM | ALL |
|---|---|---|---|
| ONE | 1+1=2，可能读到旧值 | 1+2=3，可能读到旧值 | 1+3=4，读得到 |
| QUORUM | 2+1=3，可能读到旧值 | 2+2=4，读得到 | 2+3=5，读得到 |
| ALL | 3+1=4，读得到 | 3+2=5，读得到 | 3+3=6，读得到 |

和等于 3 的格子不保证相交：写落在一个节点上，读的两个节点可能恰好都不是它。常用的是 QUORUM 写加 QUORUM 读，坏一个节点读写都还能做。ONE 写加 ALL 读也满足不等式，但任何一个副本不在线，读就失败，等于把写的可用性换成了读的不可用。

![N=3 时，R+W>N 的组合才保证读到最后一次写](assets/14-data-plane-ha/fig-07.svg)

无主复制没有「切主」这一步，所以没有第 4 章那种切主时的丢写窗口，但不等于不丢。按上表推：用 ONE 写，确认时数据只在一个节点上，这个节点在把数据传给其他副本之前坏掉，这次已确认的写就没了（推论）；用时间戳决定胜负，时钟偏差会让新值被旧值覆盖，这在应用看来同样是丢了一次写。所以无主系统的度量表上，RPO 依据一栏写的是写的一致性级别和时钟同步的误差，复制延迟反而是次要的。

四类复制方式到这里讲完了，各自把三个问题交给了不同的地方。多数派复制交给投票，用每次写多一个往返换已确认的写不丢；主从复制交给参数，参数配成什么样，丢写窗口就是什么样；Aurora 和 Spanner 把份数和摆法放进仲裁，坏几个、坏在哪都能事先算出来；Dynamo 式复制不选主，写一直可用，冲突和时钟问题留给读和应用。Redis 是异步主从复制，再加一组外部的哨兵投票决定切换，「谁判定主已经死了」这个问题在它身上最明显。

## 第 7 章 · Redis 主从切换会丢写，哨兵的多数派也挡不住

Redis 默认使用异步复制，主库不等从库确认就返回客户端；即使客户端用 WAIT 等待副本确认，故障转移时仍可能丢失已确认的写[[3]](https://redis.io/docs/latest/operate/oss_and_stack/management/replication/)。平时从库就落后一点；到了切换的时候，被隔离的旧主在分区期间确认过的写，最后有没有人保留，全由这个特性决定。

### 7.1 哨兵管的是谁来切，管不到旧主停不停写

Redis Sentinel 在主库工作不正常时发起故障转移：提升一个从库，重新配置其他从库，并通知应用新主的地址[[20]](https://redis.io/docs/latest/operate/oss_and_stack/management/sentinel/#sentinel-as-a-distributed-system)。发起转移有一条多数派规则：只有多数 Sentinel 进程能互相通信时才会启动故障转移，少数派一侧不会[[14]](https://redis.io/docs/latest/operate/oss_and_stack/management/sentinel/)；Sentinel 之间说不上话、达不成一致，就永远不会执行转移[[14]](https://redis.io/docs/latest/operate/oss_and_stack/management/sentinel/)。这条规则防的是两边各自提升一个新主。

它防不到的是另一件事。示意：一主两从，三个 Sentinel 各跟一台 Redis 部署。网络分区把主库和它旁边的一个 Sentinel 隔到一边，两个从库和两个 Sentinel 在另一边。多数派那一边的两个 Sentinel 达成一致，提升其中一个从库做新主；少数派这边只有一个 Sentinel，什么也不做。问题在于旧主自己不知道发生了什么，和它在同一边的客户端继续往它写，它照常确认。这些写复制不出去，分区恢复以后，旧主被重新配置成新主的从库，它在分区期间确认的写被新主的数据覆盖。

### 7.2 【公开事件·审计报告】2013 年 Jepsen 的测试：分区期间 56% 的写丢失

Jepsen 在 2013 年 5 月 18 日发表了对当时 Redis Sentinel 的测试[[21]](https://aphyr.com/posts/283-jepsen-redis)。测试里，分区期间少数派一侧的节点仍然接受写入并立即确认，尽管它不可能把这些写复制到多数派一侧[[21]](https://aphyr.com/posts/283-jepsen-redis)；整个测试中 56% 的写丢失[[21]](https://aphyr.com/posts/283-jepsen-redis)。

![分区后旧主仍确认写入，切主后这些写全部丢失](assets/14-data-plane-ha/fig-08.svg)

56% 是那次测试的结果，取决于分区持续多久、分区期间有多少写落在旧主一侧，不能当成今天 Redis 的丢写率。它说明的是机制：只要复制是异步的，切换又由外部投票决定，被隔离一侧确认过的写就有可能整段丢掉。

### 7.3 参数能给丢写窗口加上界，不能让它变成 0

第 4 章提过的那组参数在这里派上用场。配置 `min-replicas-to-write 1` 和 `min-replicas-max-lag 10` 后，主库写不到至少 1 个从库就停止接受写[[14]](https://redis.io/docs/latest/operate/oss_and_stack/management/sentinel/)。回到 7.1 的分区：被隔离的旧主在约 10 秒内收不到从库的确认，就开始拒绝写，客户端拿到的是错误而不是虚假的成功。文档同时说明，异步复制下无法完全避免这种场景里的数据丢失[[14]](https://redis.io/docs/latest/operate/oss_and_stack/management/sentinel/)。

按第 4 章的示意算：每秒 5,000 个已确认的写，10 秒的窗口最多丢 50,000 个。有了上界，这个存储才能在度量表上写出一个 RPO 依据：「异步复制，min-replicas-max-lag 10，最坏约 10 秒的写」。如果 SRE-11 给这类数据定的 RPO 是 0，这一行就是红的，换存储或换复制方式，调参数补不上；如果定的是「可以丢几秒到十几秒」，这组参数加上复制延迟告警就能对上。

### 7.4 Redis Cluster 和 2013 年的 Kafka：同一类问题

Redis Cluster 同样用异步复制，文档把它列为故障转移时丢写的首要原因[[22]](https://redis.io/docs/latest/operate/oss_and_stack/management/scaling/)；文档还说明，即使用同步复制，Redis Cluster 也不实现强一致，在更复杂的故障下，没有收到写的从库仍可能被选为主[[22]](https://redis.io/docs/latest/operate/oss_and_stack/management/scaling/)。原因在于它的选主不像第 3 章的 Raft 那样要求新领导者持有全部已提交的条目。

Jepsen 同年测了 Kafka。当时的设计文档和博客声称「f 个节点可以容忍 f-1 个故障」[[23]](https://aphyr.com/posts/293-jepsen-kafka)，这比多数派强得多：多数派 f 个节点只能容忍不到一半。做到这一点的办法是允许 ISR 一直缩到只剩领导者自己[[23]](https://aphyr.com/posts/293-jepsen-kafka)。代价在分区时显现：测试中全部已确认的写丢了一半以上（987 条丢 520 条，分区期间的写全部丢失）[[23]](https://aphyr.com/posts/293-jepsen-kafka)。这和第 4 章 acks=all 在 ISR 只剩一台时的行为是同一个问题，后来 Kafka 用 min.insync.replicas 给 ISR 设了下限。

读独立测试要看年份和版本。2013 年的结论不能直接套到今天的 Redis 和 Kafka 上，后续版本修了什么，要去看对应版本的文档和修复说明；反过来，测试揭示的机制，比如异步复制加外部选主、ISR 可以缩到一台，只要配置允许，今天依然成立。所以第 11 章的度量表上要写复制参数和版本号。

Redis 常被当缓存用。缓存出问题的另一种方式和丢写无关：整片缓存失效，读压力一下子回到数据库上。

## 第 8 章 · 缓存失效会惊群：lease 和 gutter 挡住数据库

缓存不是事实来源，丢了可以从数据库重建；但缓存是数据库容量的一部分。命中率掉下来的那一刻，没有命中的读全部落到数据库上，这个放大倍数决定了数据库会不会跟着倒。

### 8.1 【示意】命中率从 95% 掉到 0，数据库负载翻 20 倍

示意：每秒 10 万次读。命中率 99% 时，每秒 1,000 次到数据库；95% 时 5,000 次；80% 时 20,000 次；全冷（0%）时 100,000 次。从 95% 掉到 0，数据库的读从每秒 5,000 次涨到 100,000 次，是 20 倍。

![命中率从 95% 掉到 0，数据库负载翻 20 倍](assets/14-data-plane-ha/fig-09.svg)

这个倍数要进容量度量表。SRE-10 按平时的峰值给数据库留余量，平时的峰值里已经隐含了「缓存命中率 95%」这个假设。缓存集群整体重启、一批热 key 同时过期、缓存所在的可用区被疏散，都会让这个假设在几秒内失效。数据库如果只按每秒 5,000 次加余量来备，缓存全冷时面对的是 20 倍的负载，余量留多少都不够。容量度量表上要把「缓存全冷」单列一行，写出这一刻到数据库的请求数，再写挡住它的手段。

### 8.2 Memcache 的 lease：数据库峰值从 17K/s 降到 1.3K/s

Facebook 的 Memcache 部署每秒处理超过 10 亿次请求，存储数万亿个条目[[24]](https://www.usenix.org/system/files/conference/nsdi13/nsdi13-final170_update.pdf)。这个规模下，缓存未命中时的两个问题天天发生：陈旧写入，一个慢的客户端把旧值写回缓存，盖掉了新值；惊群，一个热 key 失效后，大量客户端同时去数据库查同一行。论文的 lease 机制同时解决这两个问题[[24]](https://www.usenix.org/system/files/conference/nsdi13/nsdi13-final170_update.pdf)。按论文描述的机制，缓存未命中时，memcached 给客户端发一个 lease，只有持 lease 的客户端能把查到的值回填进缓存，其他客户端稍等再读。

论文对一组易发惊群的键统计了一周：没有 lease 时，缓存未命中让数据库查询峰值到每秒 17K 次；有了 lease，峰值是每秒 1.3K 次[[24]](https://www.usenix.org/system/files/conference/nsdi13/nsdi13-final170_update.pdf)。复算：峰值降到约十三分之一（13.1 倍），降幅 92.4%。数据库按峰值配容量，所以论文把它记为一笔可观的效率收益[[24]](https://www.usenix.org/system/files/conference/nsdi13/nsdi13-final170_update.pdf)。这是论文那套负载下的测量值，换一个负载，倍数要自己测。

### 8.3 Gutter：用约 1% 的服务器接住故障机器的流量

单台 memcached 坏掉时，最直接的做法是把它的 key 重新哈希到剩下的服务器上。论文没有这么做，理由是 key 的访问频率不均匀，重新哈希可能把一个热 key 压到某台健康的服务器上，引起级联故障[[24]](https://www.usenix.org/system/files/conference/nsdi13/nsdi13-final170_update.pdf)。它的做法是留一个小的应急池 Gutter，约占集群里 memcached 服务器的 1%[[24]](https://www.usenix.org/system/files/conference/nsdi13/nsdi13-final170_update.pdf)。客户端对某台服务器的请求没有响应时，就转去 Gutter 查，Gutter 里没有再查数据库并回填 Gutter。

效果是：一台 memcached 完全坏掉以后，Gutter 的命中率通常 4 分钟内超过 35%，经常接近 50%[[24]](https://www.usenix.org/system/files/conference/nsdi13/nsdi13-final170_update.pdf)。原本全部要落到数据库的那部分读，几分钟后有三到五成被 Gutter 接住。代价是 Gutter 里的数据可能略旧，论文接受用轻微陈旧的数据换后端不被打垮[[24]](https://www.usenix.org/system/files/conference/nsdi13/nsdi13-final170_update.pdf)。

### 8.4 度量表上写什么

两种手段挡的是不同的情形。lease 挡的是热 key 失效时的并发回源，Gutter 挡的是少数缓存服务器坏掉时的流量转移；整个缓存集群全冷，两者都挡不住全部流量，这时数据库能不能扛住，看的还是 8.1 的倍数和数据库的余量。所以第 11 章的度量表上，缓存这一行写三样：平时命中率、全冷时到数据库的倍数（示意表里是 20 倍）、挡住惊群的手段及其实测效果。

缓存和数据库讲完，前面每一种复制都留下同一个前提：有人能正确判断主已经死了。这个判断本身是最容易出错的一环。

## 第 9 章 · 谁来判定主已经死了：心跳不够，要租约和 fencing

切换时最难的决定是什么时候切。主可能真的死了，也可能只是网络慢了、进程卡在一次 GC 里。判断错了，结果是两个主同时接受写。

### 9.1 心跳加 STONITH 是常规做法，概念上不可靠

SRE 书举过一个案例：一对文件服务器互相发心跳，一方超时没收到对方的心跳，就关掉对方（STONITH，「爆掉另一个节点的头」）再接管。书里说这是业内减少脑裂的标准做法，但概念上不可靠[[2]](https://sre.google/sre-book/managing-critical-state/)：选主是分布式异步共识问题的另一种说法，仅靠心跳无法正确解决[[2]](https://sre.google/sre-book/managing-critical-state/)。

原因在于心跳超时只说明「一段时间内没收到」，分不清对方是死了、慢了，还是中间的网络断了。网络断了的时候，两边都可能认为对方死了，都去关对方、都去接管；关机的指令本身也要走网络，未必能送到。

### 9.2 锁服务把多数派集中到一处

另一种做法是把判定交给一个专门的锁服务。Chubby 的设计目的是让客户端同步各自的活动，并就环境的基本信息达成一致[[25]](https://static.googleusercontent.com/media/research.google.com/en//archive/chubby-osdi06.pdf)，比如谁是主。论文认为，锁服务减少了一个可靠的客户端系统要往前推进所需的服务器数量[[25]](https://static.googleusercontent.com/media/research.google.com/en//archive/chubby-osdi06.pdf)：客户端不用自己凑多数派，持有锁的就是主。

锁服务把判定做对了，客户端那一侧还可能出错。持锁的客户端如果经历了一次 GC 暂停，暂停时间超过了租约期，它醒来时不知道租约已经过期，可能接着做不安全的修改[[26]](https://martin.kleppmann.com/2016/02/08/how-to-do-distributed-locking.html)。这时锁服务已经把锁给了另一个客户端，两个客户端都认为自己是主。Kleppmann 指出这个 bug 不是纸上谈兵，HBase 曾经有过[[26]](https://martin.kleppmann.com/2016/02/08/how-to-do-distributed-locking.html)。

### 9.3 fencing token：让存储拒绝旧主的写

Kleppmann 给的修法是每个写请求都带一个 fencing token，一个单调递增的数，由存储服务检查[[26]](https://martin.kleppmann.com/2016/02/08/how-to-do-distributed-locking.html)。沿用他的例子：客户端 1 拿到锁和 token 33，随后进入长时间 GC 暂停，租约过期；客户端 2 拿到锁和 token 34，写入存储；客户端 1 醒来，带着 33 去写，存储已经见过 34，拒绝这次写。

![租约过期后旧主还在写：fencing token 让存储拒绝它](assets/14-data-plane-ha/fig-10.svg)

租约决定客户端什么时候认为自己能写，fencing token 决定存储接不接受这次写。只有租约，旧主醒来那一刻没人拦它；有了 token，判断交给了存储，旧主怎么想都不重要了。

实现也要经得起检验。Jepsen 在 2020 年 1 月 30 日发表的 etcd 3.4.3 分析认为，etcd 的锁在根本上不安全，另有一个等锁之后不检查租约是否仍然有效的 bug 加重了风险[[7]](https://jepsen.io/analyses/etcd-3.4.3)。用分布式锁选主时，要确认存储一侧有没有 fencing，别只看锁服务本身。

### 9.4 DynamoDB：判定放进每个复制组的共识里

DynamoDB 的每个复制组用 Multi-Paxos 做选主和共识[[27]](https://www.usenix.org/system/files/atc22-elhemali.pdf)；一个分区能不能写，取决于它有没有健康的领导者和健康的写仲裁[[27]](https://www.usenix.org/system/files/atc22-elhemali.pdf)；磁盘或节点坏了，系统自动重新复制[[27]](https://www.usenix.org/system/files/atc22-elhemali.pdf)。

这和第 3 章的 Raft 是一个思路：谁是主由多数派投票决定，不靠心跳超时，也不靠外部的锁服务。对使用托管服务的一方来说，判定已经在服务内部做了，度量表上这一栏写的是服务承诺的可用性和它的故障模式；而第 10 章的两起事故说明，问题常出在共识协议以外的地方。

心跳、锁、租约、fencing、共识，都是在回答「谁来判定主已经死了」。只靠心跳答不对；锁和租约要配 fencing 才安全；共识协议把判定做对了，元数据和外围的自动化还会出错。第 10 章的两起公开事故和一份独立测试，问题都出在这些地方。

## 第 10 章 · 读公开事故和独立测试：出事的常是元数据和判定

### 10.1 【公开事故】DynamoDB 2015：大量存储服务器同时向元数据服务要成员信息

DynamoDB 的存储服务器要从一个元数据服务取自己负责哪些分区的成员信息（membership）。规定时间内取不到，它就重试，并暂时停止接受请求[[28]](https://aws.amazon.com/message/5467D2/)。单看一台服务器，这是对的：不确定自己该不该服务，就先停下。

事故前几个月，客户快速采用了全局二级索引（GSI）[[28]](https://aws.amazon.com/message/5467D2/)，成员信息因此变大。2015 年 9 月 20 日一次短暂的网络抖动后，大量存储服务器同时请求这些变大的成员信息，处理进一步变慢，最终超过时限[[28]](https://aws.amazon.com/message/5467D2/)。超时的服务器重试并暂停服务，重试又加重元数据服务的负担。到凌晨 2:37（美西时间），客户请求的错误率超过过去 3 年的任何水平，最终稳定在约 55%[[28]](https://aws.amazon.com/message/5467D2/)；到 7:10，错误率降到大多数客户和依赖 DynamoDB 的 AWS 服务能恢复正常运行的水平[[28]](https://aws.amazon.com/message/5467D2/)。复算：从 2:37 到 7:10 是 273 分钟。

改进之一是降低存储节点请求成员信息的速率，并延长允许的处理时间[[28]](https://aws.amazon.com/message/5467D2/)。推论：单台服务器的自停是保护措施，所有服务器同时自停、同时重试，就成了整个服务的故障，这正是 SRE-15 要讲的亚稳态故障。度量表上这一行要问：元数据服务能不能扛住全部客户端同时来要。

### 10.2 【公开事故】DynamoDB 2025：检查和执行之间，状态变了

2025 年 10 月 19 日 23:48 到 20 日 02:40（美西时间），北弗吉尼亚（us-east-1）区域的 DynamoDB API 错误率升高[[29]](https://aws.amazon.com/message/101925/)。起因是 DynamoDB 自动化 DNS 管理系统里一个潜在的竞态条件，它让区域端点的 DNS 记录变成了空记录，而且自动化无法自行修复[[29]](https://aws.amazon.com/message/101925/)。

背景是规模：DynamoDB 这类服务在每个区域维护几十万条 DNS 记录，用来管理一个庞大的异构负载均衡器集群[[29]](https://aws.amazon.com/message/101925/)。负责把 DNS 计划写进去的 DNS Enactor 为了韧性，在三个可用区冗余且完全独立地运行[[29]](https://aws.amazon.com/message/101925/)。事件开始前，其中一个 Enactor 在几个端点上要重试，延迟异常地高[[29]](https://aws.amazon.com/message/101925/)。它在开始应用计划时检查过「这份计划比已经应用的新」，可是处理拖得太久，到写入时这个检查已经过时[[29]](https://aws.amazon.com/message/101925/)。结果这个延迟的 Enactor 把一份旧得多的计划写到了区域端点，覆盖了新计划[[29]](https://aws.amazon.com/message/101925/)；另一个 Enactor 的清理流程随后删掉了这份旧计划，因为它比自己刚应用的计划旧了许多代[[29]](https://aws.amazon.com/message/101925/)，端点的记录就此变空。

时间线复算：02:25 全部 DNS 信息恢复，02:32 全局表副本追平[[29]](https://aws.amazon.com/message/101925/)；客户端缓存的 DNS 记录在 02:25 到 02:40 之间陆续过期，之后才能重新解析、连上 DynamoDB[[29]](https://aws.amazon.com/message/101925/)。从 23:48 算起，DNS 修复用了 157 分钟，副本追平 164 分钟，客户端全部恢复 172 分钟，修好之后又等了 15 分钟缓存过期。整个事件波及其他服务，到 20 日 14:20 才结束，复算 14.53 小时。

![DynamoDB 2025：DNS 修好后，客户端缓存又拖了 15 分钟](assets/14-data-plane-ha/fig-11.svg)

推论：三个 Enactor 独立运行，防的是一个 Enactor 宕机；这次的问题是一个 Enactor 没宕，只是慢，它的检查和写入之间状态变了。这和第 9 章 GC 暂停后的旧主是同一个结构，只是换成了 DNS 计划。用版本号做条件写（只有当前版本仍是检查时看到的版本才写入），就是给 DNS 计划加了一个 fencing token。

### 10.3 【公开事件·审计报告】Jepsen MongoDB 4.2.6：读写两边要一起配

Jepsen 测了 MongoDB 4.2.6，发现即使用最强的读关注和写关注，它也没有保住快照隔离，观察到了读偏斜、循环信息流、重复写入和内部一致性违反[[30]](https://jepsen.io/analyses/mongodb-4.2.6)。而且 snapshot 读关注只有和 majority 写关注一起用，才保证快照隔离，只读事务也一样[[30]](https://jepsen.io/analyses/mongodb-4.2.6)。

这条结论只对被测的版本成立。它提醒的是读文档的方法：一致性保证常常要读写两边一起配才成立，只调读的一侧，度量表上那一格就是空的。第 11 章的度量表上，复制参数一栏要把读、写两边的级别都写出来。

### 10.4 三份材料的共同点

DynamoDB 2015 出在元数据服务和大量存储服务器同时重试；DynamoDB 2025 出在自动化的检查和执行之间；MongoDB 的测试出在读写两侧的配置要配合。三处都不在复制算法本身，而在元数据、外围自动化和参数组合上。复制方式决定了理论上丢多少、切多快，这些外围环节决定了实际兑现多少。

## 第 11 章 · 每个存储一行，写实测值

事故时要拍板「切不切主」的人，需要一眼看到三件事：切过去最多丢多少已确认的写，切要多久，谁有权判定旧主已经死了。这三件事散在各种复制方式、缓存和元数据里，要收进一份度量表，每个存储一行。

### 11.1 每个存储记八栏

| 栏目 | 回答的问题 | 出自 |
|---|---|---|
| 复制方式与关键参数 | synchronous_commit、acks 与 min.insync.replicas、一致性级别、min-replicas-max-lag，以及版本号 | 第 3、4、6、7 章 |
| RPO 目标 | 这类数据允许丢多少 | SRE-11 |
| RPO 现状与依据 | 从参数推导出的最坏丢写量，或演练测到的值；写明是哪一种 | 第 4、7 章 |
| 切换用时：目标与上次实测 | 从主不可用到客户端写到新主，要多久；实测带日期 | 第 3、9 章 |
| 谁判定主已死 | 多数派投票、哨兵多数派、外部工具，还是人 | 第 9 章 |
| 副本摆放 | 每个故障域几份；坏一个可用区再坏一台时还剩几份 | 第 5 章 |
| 缓存全冷倍数 | 缓存全部失效时，到数据库的请求是平时的几倍，靠什么挡 | 第 8 章 |
| 差距与负责角色 | 现状够不够目标；不够时由哪个值班角色跟进 | SRE-02、SRE-07 |

RPO 现状这一栏最容易写成一个空泛的「有从库」。第 4 章说过，异步复制的从库推不出 RPO 为 0；第 7 章说过，Redis 的参数只能给丢写窗口加上界。这一栏要写成一个数，并写明这个数是从参数算出来的，还是在演练里测到的。两者都没有，就写「未知」，这本身就是一条差距。

副本摆放这一栏要写到故障域。europe-west9 那次，区域 Spanner 本该在三栋楼里各有一个副本，实际上没有正确分布，一栋楼断电就失去了仲裁[[6]](https://status.cloud.google.com/incidents/dS9ps52MUnxQfyDGPfkY)。只写「3 副本」，看不出这个问题。

### 11.2 【示意】一份数据面度量表

下面的存储和数字都是示意，用来说明每一格怎么填：

| 存储 | 复制与关键参数 | RPO：目标 → 现状 | 切换：目标 → 上次实测 | 谁判定主已死 | 副本摆放 | 缓存全冷倍数 | 差距 |
|---|---|---|---|---|---|---|---|
| 订单库（PostgreSQL 主从） | 异步流复制，复制延迟 P99 1 秒 | 0 → 约 1 秒的写（参数推导，每秒 5,000 个写时约 5,000 个） | 60 秒 → 未演练 | 外部切换工具，人工确认 | 主在可用区 a，从在可用区 b | 不适用 | RPO 红；切换未测 |
| 配置存储（三副本 Raft） | 多数派 2/3 | 0 → 0（协议保证已提交的写不丢） | 10 秒 → 3 秒（上季度演练） | 多数派投票 | 每个可用区 1 份 | 不适用 | 坏一个可用区再坏一台即停写，已登记 |
| 会话存储（Redis 主从加 Sentinel） | 异步；min-replicas-to-write 1，min-replicas-max-lag 10 | 30 秒的写 → 约 10 秒的写（参数推导） | 30 秒 → 未演练 | 3 个 Sentinel 多数派，分在 3 个可用区 | 主在可用区 a，从在可用区 b | 不适用 | 切换未测 |
| 商品详情缓存（memcached） | 无复制，可从数据库重建 | 不适用 | 不适用 | 客户端判定后转应急池 | 3 个可用区均分 | 命中率 95%，全冷 20 倍；已开 lease | 数据库按 2 倍余量备，全冷时不够，红 |

每一行的数都能追回前面的章节。订单库那一行的现状按第 4 章的算式：每秒 5,000 个已确认的写乘以 P99 复制延迟 1 秒，约 5,000 个写；目标是 0，所以这一行是红的，要么改成同步复制并接受第 2 章说的延迟代价，要么回到 SRE-11 和业务重新谈这类数据的 RPO。配置存储那一行的现状来自协议：Raft 的条目复制到多数派才算提交[[1]](https://raft.github.io/raft.pdf)；它的差距在摆放上，按第 5 章的复算，三副本每区一份，坏一个可用区再坏一台只剩 1 份，凑不齐 2/3 的多数派。会话存储那一行的现状来自第 7 章的参数[[14]](https://redis.io/docs/latest/operate/oss_and_stack/management/sentinel/)，10 秒小于目标的 30 秒，够了，但切换没有测过。缓存那一行用第 8 章的倍数：95% 命中率掉到 0，数据库的读是平时的 20 倍，数据库只留了 2 倍余量，lease 挡得住热 key 失效时的并发回源，挡不住整个集群全冷。

负责角色按存储写：订单库和会话存储是数据库值班，配置存储是平台值班，缓存是缓存值班加数据库值班一起，因为缓存全冷的后果落在数据库上。写角色，不写人名。

![数据面度量表按存储列：复制参数推出 RPO，演练给出实测](assets/14-data-plane-ha/fig-12.svg)

### 11.3 一个存储一行，不合并

「数据库平均 RPO 3 秒」这种合并数，藏掉的是事故时最要紧的信息：哪个存储会丢写、丢多少。上表里订单库最坏丢约 1 秒的写，配置存储不丢，会话存储最坏丢约 10 秒，三个数平均起来没有任何意义。粒度要细到存储实例或集群；同一个 PostgreSQL 库里，如果有事务在会话级把 synchronous_commit 调成 local 或 off（第 4 章），这些事务要单独记一行。

更新的节奏和 SRE-13 的切流度量表一样：每次演练或真实切换以后，把实测填回去，带日期；超过一个季度没更新的实测标成过期（建议）。每次挑出目标和现状差得最多的一格，按 SRE-08 的做法追到原因，变成行动项。

这份度量表每一格都能追回前面的某一章，写错的方式也有规律，第 12 章按格子列出最常见的几种。

## 第 12 章 · 反模式与边界

| 反模式 | 现象 | 原因 | 改法 |
|---|---|---|---|
| **把「有从库」当成 RPO 为 0** | 主库宕机切到从库后，最近一段已确认的写不见了 | Redis 是异步复制，无法保证从库收到某次写，总有丢数据的窗口[[3]](https://redis.io/docs/latest/operate/oss_and_stack/management/replication/)；参数只能限制分叉的大小[[14]](https://redis.io/docs/latest/operate/oss_and_stack/management/sentinel/) | RPO 现状写成一个数：写入速率 × 复制延迟上限（第 4 章），并配复制延迟告警 |
| **同步复制悄悄退化成一份** | 平时 acks=all，一台 broker 坏掉后写照常成功，再坏一台消息就丢了 | 两副本的 topic 坏一个后只剩 1 个 ISR，acks=all 仍成功，剩下那台再坏这些写就会丢[[15]](https://raw.githubusercontent.com/apache/kafka/trunk/docs/design/design.md) | 配 min.insync.replicas 给 ISR 设下限[[15]](https://raw.githubusercontent.com/apache/kafka/trunk/docs/design/design.md)，三副本配 2；对 ISR 缩小配告警 |
| **事务级覆盖没人记** | 库配了同步复制，切换后仍丢了一批写 | 单个事务可以把 synchronous_commit 设成 local 或 off，不等复制确认[[12]](https://www.postgresql.org/docs/current/runtime-config-replication.html) | 盘点会话级、事务级的设置，调低的事务在度量表上单列一行 |
| **成员数加到偶数，以为更可靠** | 从 3 个加到 4 个成员，容错没变，写反而多等一台 | 3 个成员容 1 个故障、5 个容 2 个、7 个容 3 个，加到偶数不多容错[[11]](https://etcd.io/docs/v3.5/faq/) | 共识集群用奇数成员；SRE 书建议共识系统跑 5 副本，容 2 个故障[[2]](https://sre.google/sre-book/managing-critical-state/) |
| **份数对了，摆在同一个故障域** | 一栋楼、一个可用区断电，整个区域的存储失去仲裁 | europe-west9 的区域 Spanner 副本没有在三栋楼之间正确分布[[6]](https://status.cloud.google.com/incidents/dS9ps52MUnxQfyDGPfkY) | 度量表上写「每个故障域几份」；扩容、迁移后重新核对，定期审计摆放 |
| **只靠心跳和 STONITH 判主** | 网络抖动时两边都以为对方死了，出现两个主 | 心跳加 STONITH 是减少脑裂的常规做法，但概念上不可靠[[2]](https://sre.google/sre-book/managing-critical-state/)；选主是异步共识问题，心跳解决不了[[2]](https://sre.google/sre-book/managing-critical-state/) | 判定交给多数派投票或锁服务，再配 fencing |
| **锁和租约不带 fencing token** | GC 暂停醒来的旧主带着过期的租约继续写，覆盖了新主的数据 | 持锁客户端暂停超过租约期又不知道，就可能做出不安全的修改[[26]](https://martin.kleppmann.com/2016/02/08/how-to-do-distributed-locking.html) | 每个写请求带单调递增的 token，由存储拒绝旧 token[[26]](https://martin.kleppmann.com/2016/02/08/how-to-do-distributed-locking.html) |
| **把独立测试的结论直接套到今天的版本** | 拿 2013 年的 56% 去评估今天的 Redis，或者以为测试过时了就不读 | 2013 年 Jepsen 测的是当时的 Redis Sentinel[[21]](https://aphyr.com/posts/283-jepsen-redis)；MongoDB 的结论只对 4.2.6 成立[[30]](https://jepsen.io/analyses/mongodb-4.2.6) | 度量表上写版本号；读对应版本的修复说明，揭示的机制用自己的演练再验一次 |
| **缓存全冷时数据库没有容量** | 缓存集群重启后，数据库被打满，缓存也因为回填不上一直是冷的 | 命中率 95% 掉到 0，数据库的读是平时的 20 倍（第 8 章示意） | 容量度量表上单列「缓存全冷」一行；用 lease 挡热 key 的并发回源[[24]](https://www.usenix.org/system/files/conference/nsdi13/nsdi13-final170_update.pdf)，用应急池挡单台故障；缓存分批重启 |
| **所有节点同时自停、同时重试元数据服务** | 一次短暂的网络抖动后，整个服务的错误率稳定在一个高位，几个小时下不来 | DynamoDB 2015 年大量存储服务器同时请求变大的成员信息，处理超过时限后重试并暂停服务[[28]](https://aws.amazon.com/message/5467D2/) | 降低请求速率、延长允许的处理时间[[28]](https://aws.amazon.com/message/5467D2/)；元数据服务按「全部客户端同时来要」做容量（接 SRE-15） |
| **为了切得快，把选举超时调到接近广播时间** | 网络稍有抖动就重新选举，领导者来回换，写的可用性反而下降 | Raft 要求 broadcastTime ≪ electionTimeout ≪ MTBF[[1]](https://raft.github.io/raft.pdf) | 按论文的量级留出差距：广播时间 0.5–20 ms 时，选举超时取 150–300 ms 这一档[[1]](https://raft.github.io/raft.pdf) |

**边界**：

- Aurora、Spanner、DynamoDB、Memcache 的数字来自它们的论文和事故报告，是这些系统自己的口径；换一个实现或一个负载，要自己测。
- Jepsen 的结论只对被测的版本成立，本篇引用它们是为了说明机制，不是评价今天的版本。
- 第 2、4、8、11 章的算式和度量表都是示意，假设写入速率稳定、复制延迟按 P99 估；真实系统用演练的实测替换。
- 本篇讲单个存储在故障下丢多少、切多久。多个区域同时写同一份数据的冲突，SRE-12 讲；存储变慢时调用方怎么不被拖垮，SRE-15 讲。

## 第 13 章 · Runbook：一个存储上线前的高可用检查清单

清单分四组，对应第 11 章度量表上的栏目。每一条都写了判定标准，没有达标的项要么在上线前改掉，要么作为差距登记到度量表上。

### 13.1 复制与 RPO

- [ ] **写出复制方式和关键参数**：PostgreSQL 写同步从库列表和 synchronous_commit，Kafka 写 acks、min.insync.replicas、unclean.leader.election.enable，Cassandra 写复制因子和读写一致性级别，Redis 写 min-replicas-to-write 和 min-replicas-max-lag；加上版本号。判定：度量表上每个参数都有值，不写「已配高可用」这类描述。
- [ ] **从参数推导最坏丢写量**：异步复制按「写入速率 × 复制延迟上限」，无主复制看写的一致性级别（第 6 章）。判定：RPO 现状是一个数，并且和 SRE-11 的目标比过。
- [ ] **查事务级覆盖**：有没有会话或事务把 synchronous_commit 调成 local 或 off。判定：调低的事务类型在度量表上单列。
- [ ] **复制延迟有告警**：告警阈值由 RPO 目标倒推。判定：延迟超过「RPO 目标 ÷ 写入速率」对应的秒数时有人收到。

### 13.2 副本与故障域

- [ ] **份数和每个故障域的份数**：写成「3 份，每个可用区 1 份」或「6 份，每个可用区 2 份」。判定：从实际部署里查出来，和设计文档一致。
- [ ] **算过叠加故障**：坏一个可用区、坏一个可用区再坏一台时各剩几份，够不够写仲裁和读仲裁（第 5 章的表）。判定：两种情形的结论写在度量表上。
- [ ] **补副本的时长**：坏掉的副本多久能补回来。判定：有一次实测值；没有就登记为差距。
- [ ] **摆放会被变更改掉**：扩容、迁移、换机型之后重新核对摆放。判定：变更流程里有这一步，或者有定期的自动检查。

### 13.3 判定与切换

- [ ] **谁判定主已死**：多数派投票、哨兵多数派、外部工具还是人；人工的话，写清谁有权拍板。判定：值班手册里能查到。
- [ ] **超时参数留够差距**：选举超时或哨兵的判定超时，要远大于一次心跳或广播的耗时（第 3 章）。判定：两者的比值写在度量表上。
- [ ] **有 fencing**：用锁或租约选主时，存储会拒绝旧 token 的写。判定：演练里制造一次旧主暂停后恢复，旧主的写被拒绝。
- [ ] **演练实测切换用时**：从主不可用、判定、提升、客户端连上新主，到写成功，全流程测一遍，并检查切换前后已确认的写有没有缺。判定：度量表上有带日期的实测，最近一次在一个季度以内（建议）。

### 13.4 缓存与元数据

- [ ] **缓存全冷时的数据库负载**：按平时命中率算出全冷倍数，和数据库的余量比。判定：倍数和余量都写在容量度量表上，不够时有挡的手段。
- [ ] **挡惊群的手段**：lease、请求合并或应急池，至少有一种，并有实测效果。判定：演练里清掉一部分缓存，数据库的峰值在余量以内。
- [ ] **元数据服务扛得住全体同时请求**：存储节点、客户端在启动或网络抖动后会同时找它要什么，要多少。判定：重试有退避和速率上限，处理时限和数据规模一起评估过（第 10 章）。

清单跑完，度量表上每个存储都有了带依据的 RPO、带日期的切换实测和写到故障域的摆放。剩下的问题在存储之外：存储变慢、切换的那几十秒里，调用它的服务会重试、排队，有时把一次短暂的抖动放大成几个小时的故障。这是 SRE-15 的内容。

## 延伸阅读

- 📎 [SRE-03｜地基｜可用性的乘法、冗余的加法：故障域、相关故障与爆炸半径](./03-failure-domains.md)：故障域与相关故障
- 📎 [SRE-11｜韧性｜容灾的目标：RTO/RPO、容灾等级与成本](./11-dr-objectives.md)：RPO 从哪来
- 📎 [SRE-12｜韧性｜多活与单元化：从主备到 cell 架构](./12-multi-active-cells.md)：多活下的写冲突
- 📎 [SRE-13｜韧性｜流量调度与故障切换：DNS、Anycast、全局负载均衡与切流](./13-traffic-failover.md)：流量怎么切走
- 📎 [SRE-15｜韧性｜依赖治理：超时、重试预算、熔断、降级与亚稳态故障](./15-dependency-governance.md)：存储变慢时调用方怎么不被拖垮
- 📎 [SRE-16｜韧性｜演练与混沌工程：从 game day 到持续验证](./16-chaos-drills.md)：度量表上的实测怎么来

## 已知局限与修订记录

1. **厂商论文和事故报告的数字**：Aurora 的仲裁、Spanner 和 DynamoDB 的复制方式、两起 DynamoDB 事故的时间线来自各自的论文或官方报告，是厂商自述。
2. **独立测试只对被测版本成立**：Jepsen 对 Redis（2013）、Kafka（2013）、MongoDB 4.2.6、etcd 3.4.3 的结论只适用于当时的版本，后续版本可能已经修复；读的时候要同时看项目方的回应和修复记录。
3. **算例是示意**：提交延迟的副本摆放、异步复制的丢写量、缓存命中率与数据库负载都按示意参数算出；RTT 用的是 SRE 书给的典型值。
4. **参数以版本为准**：PostgreSQL 的 synchronous_commit、Kafka 的 acks 与 min.insync.replicas、Redis 的 min-replicas-to-write 等取自本文核对时的官方文档，照做前查所用版本。
5. **没有覆盖的部分**：本篇没有展开对象存储和文件系统的副本与纠删码、跨区域数据库的冲突合并实现，以及备份恢复（见 SRE-11）。

修订记录：2026-11-28 初版。

## 参考文献

按正文首次引用顺序编号，资料核对于 2026 年 11 月。

[1] Diego Ongaro, John Ousterhout. In Search of an Understandable Consensus Algorithm (2014) [https://raft.github.io/raft.pdf](https://raft.github.io/raft.pdf)

[2] Google SRE Book. Chapter 23: Managing Critical State: Distributed Consensus for Reliability [https://sre.google/sre-book/managing-critical-state/](https://sre.google/sre-book/managing-critical-state/)

[3] Redis. Replication. Official Documentation [https://redis.io/docs/latest/operate/oss_and_stack/management/replication/](https://redis.io/docs/latest/operate/oss_and_stack/management/replication/)

[4] PostgreSQL Documentation. 19.5 Write Ahead Log [https://www.postgresql.org/docs/current/runtime-config-wal.html](https://www.postgresql.org/docs/current/runtime-config-wal.html)

[5] Alexandre Verbitski et al. Amazon Aurora: Design Considerations for High Throughput Cloud-Native Relational Databases. SIGMOD 2017 [https://web.stanford.edu/class/cs245/readings/aurora.pdf](https://web.stanford.edu/class/cs245/readings/aurora.pdf)

[6] Google Cloud. Incident report: europe-west9 water leak and fire (2023) [https://status.cloud.google.com/incidents/dS9ps52MUnxQfyDGPfkY](https://status.cloud.google.com/incidents/dS9ps52MUnxQfyDGPfkY)

[7] Kyle Kingsbury. Jepsen: etcd 3.4.3 (2020) [https://jepsen.io/analyses/etcd-3.4.3](https://jepsen.io/analyses/etcd-3.4.3)

[8] GitHub. October 21 post-incident analysis. The GitHub Blog (2018) [https://github.blog/2018-10-30-oct21-post-incident-analysis/](https://github.blog/2018-10-30-oct21-post-incident-analysis/)

[9] Martin Kleppmann. A Critique of the CAP Theorem (2015) [https://arxiv.org/pdf/1509.05393](https://arxiv.org/pdf/1509.05393)

[10] Leslie Lamport. Paxos Made Simple. (2001) [https://lamport.azurewebsites.net/pubs/paxos-simple.pdf](https://lamport.azurewebsites.net/pubs/paxos-simple.pdf)

[11] etcd. FAQ (v3.5) [https://etcd.io/docs/v3.5/faq/](https://etcd.io/docs/v3.5/faq/)

[12] PostgreSQL Documentation. 19.6. Replication [https://www.postgresql.org/docs/current/runtime-config-replication.html](https://www.postgresql.org/docs/current/runtime-config-replication.html)

[13] PostgreSQL Documentation. 26.2. Log-Shipping Standby Servers [https://www.postgresql.org/docs/current/warm-standby.html](https://www.postgresql.org/docs/current/warm-standby.html)

[14] Redis Documentation. High availability with Redis Sentinel [https://redis.io/docs/latest/operate/oss_and_stack/management/sentinel/](https://redis.io/docs/latest/operate/oss_and_stack/management/sentinel/)

[15] Apache Kafka Documentation. Design: Replication [https://raw.githubusercontent.com/apache/kafka/trunk/docs/design/design.md](https://raw.githubusercontent.com/apache/kafka/trunk/docs/design/design.md)

[16] James C. Corbett et al. Spanner: Google's Globally-Distributed Database. OSDI 2012 [https://static.googleusercontent.com/media/research.google.com/en//archive/spanner-osdi2012.pdf](https://static.googleusercontent.com/media/research.google.com/en//archive/spanner-osdi2012.pdf)

[17] Google Cloud. Spanner - Replication. Official Documentation [https://cloud.google.com/spanner/docs/replication](https://cloud.google.com/spanner/docs/replication)

[18] Giuseppe DeCandia et al. Dynamo: Amazon's Highly Available Key-value Store. SOSP 2007 [https://www.allthingsdistributed.com/files/amazon-dynamo-sosp2007.pdf](https://www.allthingsdistributed.com/files/amazon-dynamo-sosp2007.pdf)

[19] Apache Cassandra. Dynamo Documentation [https://cassandra.apache.org/doc/latest/cassandra/architecture/dynamo.html](https://cassandra.apache.org/doc/latest/cassandra/architecture/dynamo.html)

[20] Redis Documentation. High availability with Redis Sentinel — Sentinel as a distributed system [https://redis.io/docs/latest/operate/oss_and_stack/management/sentinel/#sentinel-as-a-distributed-system](https://redis.io/docs/latest/operate/oss_and_stack/management/sentinel/#sentinel-as-a-distributed-system)

[21] Kyle Kingsbury. Jepsen: Redis. Blog post (2013) [https://aphyr.com/posts/283-jepsen-redis](https://aphyr.com/posts/283-jepsen-redis)

[22] Redis Documentation. Scale with Redis Cluster [https://redis.io/docs/latest/operate/oss_and_stack/management/scaling/](https://redis.io/docs/latest/operate/oss_and_stack/management/scaling/)

[23] Kyle Kingsbury. Jepsen: Kafka. Aphyr Blog (2013) [https://aphyr.com/posts/293-jepsen-kafka](https://aphyr.com/posts/293-jepsen-kafka)

[24] Rajesh Nishtala et al. Scaling Memcache at Facebook. USENIX NSDI 2013 [https://www.usenix.org/system/files/conference/nsdi13/nsdi13-final170_update.pdf](https://www.usenix.org/system/files/conference/nsdi13/nsdi13-final170_update.pdf)

[25] Mike Burrows. The Chubby lock service for loosely-coupled distributed systems. OSDI 2006 [https://static.googleusercontent.com/media/research.google.com/en//archive/chubby-osdi06.pdf](https://static.googleusercontent.com/media/research.google.com/en//archive/chubby-osdi06.pdf)

[26] Martin Kleppmann. How to do distributed locking (2016) [https://martin.kleppmann.com/2016/02/08/how-to-do-distributed-locking.html](https://martin.kleppmann.com/2016/02/08/how-to-do-distributed-locking.html)

[27] Mostafa Elhemali et al. Amazon DynamoDB: A Scalable, Predictably Performant, and Fully Managed NoSQL Database Service. USENIX ATC 2022 [https://www.usenix.org/system/files/atc22-elhemali.pdf](https://www.usenix.org/system/files/atc22-elhemali.pdf)

[28] AWS. Summary of the Amazon DynamoDB Service Disruption and Related Impacts in the US-East Region (2015) [https://aws.amazon.com/message/5467D2/](https://aws.amazon.com/message/5467D2/)

[29] AWS. Summary of the Amazon DynamoDB Service Disruption in the Northern Virginia (US-EAST-1) Region (2025) [https://aws.amazon.com/message/101925/](https://aws.amazon.com/message/101925/)

[30] Kyle Kingsbury. Jepsen: MongoDB 4.2.6. Analysis (2020) [https://jepsen.io/analyses/mongodb-4.2.6](https://jepsen.io/analyses/mongodb-4.2.6)

[31] Marc Brooker. Quorum Availability. Marc's Blog (2021) [https://brooker.co.za/blog/2021/01/06/quorum-availability.html](https://brooker.co.za/blog/2021/01/06/quorum-availability.html)

---

上一篇：[SRE-13｜韧性｜流量调度与故障切换：DNS、Anycast、全局负载均衡与切流](./13-traffic-failover.md) · [目录](./README.md) · 下一篇：[SRE-15｜韧性｜依赖治理：超时、重试预算、熔断、降级与亚稳态故障](./15-dependency-governance.md)
