/* ==========================================================================
   SRE-RunBook 手绘交互游乐场 · Modules
   8 个模块：Toil 50% 上限 / 可用性 与预算 / 失败域 k-of-n / Canary 泊松 /
   MTTR 右偏 / Leveling / Chaos 爆炸半径 / RunBook 剧场。
   数字口径取自 calc/01,02,03,07,09,16 与正文。
   ========================================================================== */
(function () {
  "use strict";

  const PG = window.PG;
  const { appState, awardBadge } = PG;
  const {
    $, esc, f1, toneVar, mkRng, hashSeed,
    sketchLine, sketchArrow, sketchRect, sketchCircle, sketchZigzag, sketchSpeechBubble,
    svgText, measureApprox, formatTs, wrapSvg,
    renderStatusCard, renderExplainer,
    setCaption, setPlaybackUI, stopPlayback,
  } = PG;

  /* =========================================================================
     TAB 0: Toil 与 50% 上限（calc/01 toil_rotation_and_cap）
     ========================================================================= */

  const tabToil = {
    team: 6, capPct: 50, ticketH: 90, oncallH: 80,
    totalH() { return this.team * 40; },
    capH() { return this.totalH() * (this.capPct / 100); },
    baselineH() { return this.ticketH + this.oncallH; },
    sharePct() { return this.baselineH() / this.totalH() * 100; },
    render() {
      const W = 780, H = 440;
      let svg = "";
      const tot = this.totalH(), cap = this.capH(), base = this.baselineH(), share = this.sharePct();

      // stacked
      const x0 = 100, yB = 330, wUnit = (W - 200) / (tot * 1.1);
      svg += sketchRect(x0, yB - 40, this.ticketH * wUnit, 40, { seed: "to-t", fill: "var(--amber-fill)", stroke: "var(--amber-stroke)", width: 2 });
      svg += svgText(x0 + (this.ticketH * wUnit) / 2, yB - 14, `工单 ${this.ticketH}h`, { size: 10.5, mono: true, weight: 700, fill: "var(--amber-text)" });
      svg += sketchRect(x0 + this.ticketH * wUnit, yB - 40, this.oncallH * wUnit, 40, { seed: "to-o", fill: "var(--red-fill)", stroke: "var(--red-stroke)", width: 2 });
      svg += svgText(x0 + this.ticketH * wUnit + (this.oncallH * wUnit) / 2, yB - 14, `值班 ${this.oncallH}h`, { size: 10.5, mono: true, weight: 700, fill: "var(--red-text)" });
      const otherX = x0 + this.baselineH() * wUnit;
      svg += sketchRect(otherX, yB - 40, (tot - this.baselineH()) * wUnit, 40, { seed: "to-r", fill: "var(--green-fill)", stroke: "var(--green-stroke)", width: 2 });
      svg += svgText(otherX + ((tot - this.baselineH()) * wUnit) / 2, yB - 14, `能做工程工作 ${tot - this.baselineH()}h (${((tot - this.baselineH()) / tot * 100).toFixed(0)}%)`, { size: 10.5, mono: true, weight: 700, fill: "var(--green-text)" });
      const capX = x0 + cap * wUnit;
      svg += sketchLine(capX, yB - 70, capX, yB + 20, { seed: "to-cap", stroke: "var(--blue-stroke)", width: 2.4, dashed: "6 4", single: true });
      svg += svgText(capX + 8, yB - 60, `50% 上限 ${cap.toFixed(0)}h`, { anchor: "start", size: 10.5, mono: true, fill: "var(--blue-stroke)" });

      const over = base - cap;
      svg += sketchRect(70, 358, W - 140, 74, { seed: "to-card", fill: over > 0 ? "var(--red-fill)" : "var(--green-fill)", stroke: "var(--ink)", width: 2, shadow: true });
      svg += svgText(94, 384, `${this.team} 人 × 40h/周 = ${tot}h/周总产位；toil 上限 50% = ${cap.toFixed(0)}h；现承载 ${base}h 工单+值班`, { anchor: "start", size: 12, mono: true, weight: 700, fill: "var(--ink)" });
      svg += svgText(94, 410, over > 0 ? `✗ toil 超 cap ${over.toFixed(0)}h（${share.toFixed(0)}% > 50%）：就要把工单给还开发、扩人、或减值班轮次——「超限不是优化问题是资源问题」` : `✓ toil ≤ 50%（${share.toFixed(0)}%）：剩 ${(tot - base).toFixed(0)}h是可主动改在提升、故障防御与自动化的时间`, { anchor: "start", size: 11.5, weight: 700, fill: over > 0 ? "var(--red-text)" : "var(--green-text)" });

      $("stage-host").innerHTML = wrapSvg(W, H, svg);
      setCaption(
        over > 0
          ? `${this.team} 人 SRE 小组：$\{tot\} h/周。\{toil\} = 工单 + 值班 = ${base} h（${share.toFixed(0)}%)—— 超过 50% 上限。这不是「大家加把劲」问题，是要么自己扩、要么把工单给还开发、要么减值班选择。把工单拖小看。`
          : `${this.team} 人小组：toil ${base}h 在 50% 上限内，剩 ${(tot - base).toFixed(0)}h 是能用于深主动改善 / 自动化 / 预算规避 的工程时间—— 这就是为什么 50% 上限那么重要。`,
        over > 0
      );
      setPlaybackUI(0, 0, false);
      $("stage-title").textContent = "Toil 上限：50% 不是 KPI，是防自食自甫的堤坝";
      $("stage-subtitle").textContent = "operational loading 超过 50% → 没时间改 in-system，toil 不跌反升";
      $("stage-header-extra").innerHTML = `<span class="stamp-badge" style="color:${over > 0 ? "var(--red-stroke)" : "var(--green-stroke)"}">${share.toFixed(0)}%</span>`;

      $("invariant-panel").innerHTML = renderStatusCard(
        over > 0 ? "violated" : "ok",
        "Toil 占比",
        `${share.toFixed(0)}%`,
        [
          { label: "团队", val: `${this.team} 人 × 40h`, cls: "blue" },
          { label: "工单", val: `${this.ticketH}h`, cls: "amber" },
          { label: "值班", val: `${this.oncallH}h`, cls: "red" },
          { label: "超 cap", val: over > 0 ? `+${over.toFixed(0)}h` : "未超", cls: over > 0 ? "red" : "green" },
        ]
      );

      $("controls-panel").innerHTML = `
        <div class="panel-heading"><span>团队规模与负荷</span></div>
        <div class="ctrl-group"><div class="ctrl-label"><span>团队 = <strong>${this.team}</strong> 人（4-12）</span></div>
          <input class="ctrl-slider" type="range" min="4" max="12" step="1" value="${this.team}" data-to="team" /></div>
        <div class="ctrl-group"><div class="ctrl-label"><span>工单 = <strong>${this.ticketH}</strong>h/周 · 值班 ${this.oncallH}h/周</span></div>
          <input class="ctrl-slider" type="range" min="20" max="180" step="10" value="${this.ticketH}" data-to="ticketH" /></div>
      `;

      $("explainer-panel").innerHTML = renderExplainer(
        "为什么 SRE 明确说「Toil ≤ 50%」？",
        `<p>Google SRE 的原则：如果 SRE 超过 50% 的时间花在 operational（值班 + 工单）上，会没有时间做「减少未来 toil 的工程工作」——于是 toil 累积、压力加剧、压力过度带来 attrition。</p>
         <ul>
           <li><strong>本案</strong>：6 人 × 40h = 240h/周，cap=120h。90h 工单 + 80h 值班 =170h（70.8%）——要把工单给还开发 50h 或扩到 9 人。</li>
           <li><strong>不是 KPI</strong>：©50% 不是「达标」，是「吃边绿」—— 超过就明 suggests 资源不够。</li>
           <li><strong>改建</strong>：每年都要用「工程工作」（模型自动化、告警优化、文档、ErrorProof）把未来的 toil 之anking.</li>
         </ul>`,
        "../01-history/",
        "RB-01 SRE 历史与 Toil"
      );

      $("controls-panel").querySelectorAll("[data-to]").forEach((el) => {
        el.oninput = () => { this[el.dataset.to] = Number(el.value); this.render(); };
      });
      if (share > 70) awardBadge("toil_over");
    },
    next() {}, prev() {}, seek() {},
    reset() { stopPlayback(); this.team = 6; this.capPct = 50; this.ticketH = 90; this.oncallH = 80; this.render(); },
  };

  /* =========================================================================
     TAB 1: 可用性级别与预算（calc/02 availability calibers）
     ========================================================================= */

  const tabSlo = {
    avail: 99.95, months: 12,
    budgetMin() { return (1 - this.avail / 100) * 43800; }, // per month 30.4d
    render() {
      const W = 780, H = 440;
      let svg = "";
      const levels = [
        { n: "Tier I （99.0%）", a: 99.0 },
        { n: "Tier II （99.5%）", a: 99.5 },
        { n: "Tier III （99.9%）", a: 99.9 },
        { n: "Tier IV （99.95%）", a: 99.95 },
        { n: "Tier V （99.99%）", a: 99.99 },
        { n: "Tier VI （99.999%）", a: 99.999 },
      ];
      const x0 = 96, x1 = W - 40, yB = 320;
      const wBar = 90;
      levels.forEach((t, i) => {
        const x = x0 + i * 105 + 20;
        const nines = -Math.log10(1 - t.a / 100);
        const h = (nines / 5) * 220;
        const active = Math.abs(t.a - this.avail) < 0.0001;
        const down = (1 - t.a / 100) * 43800;
        svg += sketchRect(x, yB - h, wBar, h, { seed: `sl-${i}`, fill: active ? "var(--purple-fill)" : "var(--paper-card)", stroke: active ? "var(--purple-stroke)" : "var(--ink-muted)", width: active ? 3 : 2 });
        svg += svgText(x + wBar / 2, yB - h - 8, `${down >= 60 ? (down / 60).toFixed(1) + "h" : down.toFixed(0) + "min"}`, { size: 10, mono: true, weight: 700, fill: active ? "var(--purple-text)" : "var(--ink-muted)" });
        svg += svgText(x + wBar / 2, yB + 16, t.n, { size: 8.5, weight: 700, fill: active ? "var(--ink)" : "var(--ink-muted)" });
      });

      const b = this.budgetMin();
      svg += sketchRect(70, 358, W - 140, 74, { seed: "sl-card", fill: "var(--purple-fill)", stroke: "var(--purple-stroke)", width: 2, shadow: true });
      svg += svgText(94, 384, `${this.avail}%：每月错误预算 ${b >= 60 ? (b / 60).toFixed(1) + "h" : b.toFixed(0) + "min"}；年 ${(b * 12 / 60).toFixed(1)}h`, { anchor: "start", size: 12.5, mono: true, weight: 700, fill: "var(--ink)" });
      svg += svgText(94, 410, `一个 99.99% 服务一年的预算只剩 52.6 min——每一个多的 9 都代价是个数量级`, { anchor: "start", size: 11, weight: 700, fill: "var(--purple-text)" });

      $("stage-host").innerHTML = wrapSvg(W, H, svg);
      setCaption(
        `每级可用性对应「月预算」：99.0%是 ~7.3h、99.95%是 ${(this.budgetMin()).toFixed(0)} min、99.999%是 26 min。SLI 选择不是「想尽办法再加一个 9」，而是「你愿意一年承担多少停机时间」。拖可用性看水平阶梯。`,
        false
      );
      setPlaybackUI(0, 0, false);
      $("stage-title").textContent = "可用性数字是一种「预算兑换」";
      $("stage-subtitle").textContent = "99.0 / 99.9 / 99.99 不是连续，是月预算按数量级递减：你只在为你的预算付款";
      $("stage-header-extra").innerHTML = `<span class="stamp-badge" style="color:var(--purple-stroke)">${this.avail}%</span>`;

      $("invariant-panel").innerHTML = renderStatusCard(
        "ok", "SLO 预算",
        `${this.budgetMin() >= 60 ? (this.budgetMin() / 60).toFixed(1) + "h" : this.budgetMin().toFixed(0) + "min"}/mo`,
        [
          { label: "可用性", val: `${this.avail}%`, cls: "blue" },
          { label: "月预算", val: `${this.budgetMin().toFixed(0)} min`, cls: "amber" },
          { label: "年预算", val: `${(this.budgetMin() * 12 / 60).toFixed(1)} h`, cls: "amber" },
          { label: "对比", val: `${(43800 / this.budgetMin()).toFixed(0)}×收紧 vs 99.0%`, cls: "purple" },
        ]
      );

      $("controls-panel").innerHTML = `
        <div class="panel-heading"><span>SLO 级别</span></div>
        <div class="ctrl-group"><div class="ctrl-label"><span>可用性 = <strong>${this.avail}%</strong>（99.0-99.999）</span></div>
          <input class="ctrl-slider" type="range" min="99.0" max="99.999" step="0.001" value="${this.avail}" data-slo="avail" /></div>
        <div class="ctrl-group"><div class="ctrl-label"><span>月预算：${(this.budgetMin()).toFixed(0)} min · 年 ${(this.budgetMin() * 12 / 60).toFixed(1)}h · 每多一 9 预算窄 10×</span></div></div>
      `;

      $("explainer-panel").innerHTML = renderExplainer(
        "为什么「尽量多几个 9」不是对的？",
        `<p>可用性目标是一种「预算兑换」：99.0%（月预算 ~7.3h）→ 99.9%（43.8 min）→ 99.99%（4.4 min）→ 99.999%（0.4 min）——每多一个 9 要把宕机容忍压小一个数量级，成本却升两个数量级。SLI 选 99.95% 而不是 99.99% 可能就是一个月整个 push HTTP behind a request budget or daily heap of their users would not be satisfied with 99.9%.</p>
         <ul>
           <li><strong>本案</strong>：99.95% = 每月 21.9 min； 99.999% = 每月 0.4 min; 每多一个9 预算窄 10× 代价升量��。</li>
           <li><strong>依赖细化</strong>： SLO 是「整体 vs per-path vs per-epoch」的复合选择。</li>
           <li><strong>避免过泰</strong>：错把功能（送礼的前端 / 改不的桥出 / への的启动）加到同个 SLI，预算仍有预警与分辨力。</li>
         </ul>`,
        "../02-slo-math/",
        "RB-02 SLO 数学"
      );

      $("controls-panel").querySelectorAll("[data-slo]").forEach((el) => {
        el.oninput = () => { this[el.dataset.slo] = Number(el.value); this.render(); };
      });
      if (this.avail >= 99.999) awardBadge("slo_five9");
    },
    next() {}, prev() {}, seek() {},
    reset() { stopPlayback(); this.avail = 99.95; this.months = 12; this.render(); },
  };

  /* =========================================================================
     TAB 2: 失败域 k-of-n（calc/03 serial_parallel_quorum）
     ========================================================================= */

  const tabDomain = {
    mode: "quorum", // serial|quorum
    n: 3, k: 2, a: 99,
    serial() { return Math.pow(this.a / 100, this.n) * 100; },
    kOfN() {
      // binomial P(at least k of n alive) with a=99%
      const a = this.a / 100;
      let sum = 0;
      for (let i = this.k; i <= this.n; i++) {
        const c = (this.comb(this.n, i)) * Math.pow(a, i) * Math.pow(1 - a, this.n - i);
        sum += c;
      }
      return sum * 100;
    },
    comb(n, k) { let r = 1; for (let i = 0; i < k; i++) r = r * (n - i) / (i + 1); return r; },
    render() {
      const W = 780, H = 440;
      let svg = "";
      const ser = this.serial(), q = this.kOfN();
      const x0 = 96, x1 = W - 40, yB = 330;
      const wB = 120;
      const rows = [
        { label: `${this.n}×${this.a}% 串行（每个单点都忍受）`, v: ser, tone: "red", x: x0 + 40 },
        { label: `${this.k}-of-${this.n} 主数法定 ${this.a}%`, v: q, tone: "green", x: x0 + 320 },
      ];
      rows.forEach((r, i) => {
        const h = (r.v / 100) * 200;
        svg += sketchRect(r.x, yB - h, wB, h, { seed: `dm-${i}`, fill: toneVar(r.tone, "fill"), stroke: toneVar(r.tone, "stroke"), width: 2, shadow: i === 1 });
        svg += svgText(r.x + wB / 2, yB - h - 8, `${r.v.toFixed(3)}%`, { size: 11.5, mono: true, weight: 700, fill: toneVar(r.tone, "text") });
        svg += svgText(r.x + wB / 2, yB + 18, r.label, { size: 9, weight: 700, fill: "var(--ink)" });
      });

      svg += sketchRect(70, 358, W - 140, 74, { seed: "dm-card", fill: "var(--green-fill)", stroke: "var(--green-stroke)", width: 2, shadow: true });
      svg += svgText(94, 384, `${this.n}×${this.a}% 节点：串行 ${ser.toFixed(2)}%（${((1 - ser / 100) * 43200 / 60).toFixed(1)}h/mo 停机） vs ${this.k}-of-${this.n} ${q.toFixed(3)}%（${((1 - q / 100) * 43200 / 60).toFixed(3)}h/mo）`, { anchor: "start", size: 11.5, mono: true, weight: 700, fill: "var(--ink)" });
      svg += svgText(94, 410, `k-of-n 法定从「所有节点必须好」变成「大部分节点好即可」——故障可并行为什可用性高`, { anchor: "start", size: 11.5, weight: 700, fill: "var(--green-text)" });

      $("stage-host").innerHTML = wrapSvg(W, H, svg);
      setCaption(
        `${this.n} 个 ${this.a}% 节点：要求全部在线的串行是 ${ser.toFixed(2)}%（月停机 ${((1 - ser / 100) * 720).toFixed(1)}h）；k-of-n 只要求多数可用， 变 ${q.toFixed(3)}%（月停机 ${((1 - q / 100) * 720 * 60).toFixed(2)}min）——失败域结构的直接数量级影响。`,
        false
      );
      setPlaybackUI(0, 0, false);
      $("stage-title").textContent = "失败域：serial 乘法 vs 法定多数的镜像决定论";
      $("stage-subtitle").textContent = "所有节点都必须好的串行 vs 法定多数的 k-of-n——架构选择的「数学决定」";
      $("stage-header-extra").innerHTML = `<span class="stamp-badge" style="color:var(--green-stroke)">${q.toFixed(3)}%</span>`;

      $("invariant-panel").innerHTML = renderStatusCard(
        "ok", "失败域结构",
        `k-of-n ${q.toFixed(3)}%`,
        [
          { label: "节点数", val: `${this.n}`, cls: "blue" },
          { label: "单节点 SLA", val: `${this.a}%`, cls: "blue" },
          { label: "串行", val: `${ser.toFixed(2)}%`, cls: "red" },
          { label: `${this.k}-of-${this.n}`, val: `${q.toFixed(3)}%`, cls: "green" },
        ]
      );

      $("controls-panel").innerHTML = `
        <div class="panel-heading"><span>失败域阵列</span></div>
        <div class="ctrl-group"><div class="ctrl-label"><span>节点数 n = <strong>${this.n}</strong>（3-9）</span></div>
          <input class="ctrl-slider" type="range" min="3" max="9" step="1" value="${this.n}" data-dm="n" /></div>
        <div class="ctrl-group"><div class="ctrl-label"><span>法定 k = <strong>${this.k}</strong> of n（1/2 + 1 是典型）</span></div>
          <input class="ctrl-slider" type="range" min="1" max="5" step="1" value="${this.k}" data-dm="k" /></div>
      `;

      $("explainer-panel").innerHTML = renderExplainer(
        "为什么 sync replica 却让系统更脆弱？",
        `<p>失败域结构决定可用性。所有节点都必须好的串行 = 乘法小化（多个 99% 群乘积）。 k-of-n（Majority Vote）= 联合分布求和，多数节点好即可 ->出现少故障互不依赖高可用。</p>
         <ul>
           <li><strong>本案</strong>：3×99%节点，串行 = 97.03%（停机 21.6h/mo）; 2-of-3 = 99.97%（停机 0.13h/mo）。</li>
           <li><strong>变型</strong>：sync write 秤守 1-of-n 是最坏的情况（任何一个节点掉扯住）——sync replication 是「为一致而牺牲可用性」。</li>
           <li><strong>搭建</strong>： 尽量把应用层 multi-cell、 multi-AZ 成「失败域不共用依赖」的结构。用“不动故障隔离”。 </li>
         </ul>`,
        "../03-failure-domains/",
        "RB-03 失败域与隔离"
      );

      $("controls-panel").querySelectorAll("[data-dm]").forEach((el) => {
        el.oninput = () => { this[el.dataset.dm] = Number(el.value); this.render(); };
      });
      if (q > 99.99) awardBadge("quorum_99");
    },
    next() {}, prev() {}, seek() {},
    reset() { stopPlayback(); this.mode = "quorum"; this.n = 3; this.k = 2; this.a = 99; this.render(); },
  };

  /* =========================================================================
     TAB 3: Canary 泊松检验（calc/09 canary_poisson_and_power）
     ========================================================================= */

  const tabCanary = {
    p0: 0.001, p1: 0.005, qps: 100, minutes: 10,
    z() {
      const n = this.qps * 60 * this.minutes;
      const exp = n * this.p0, obs = n * this.p1;
      return (obs - exp) / Math.sqrt(exp);
    },
    render() {
      const W = 780, H = 440;
      let svg = "";
      const n = this.qps * 60 * this.minutes, exp = n * this.p0, obs = n * this.p1, z = this.z();

      // Poisson distribution of errors
      const x0 = 96, x1 = W - 40, yBot = 330, yTop = 60;
      const maxK = Math.max(exp * 3, obs * 1.5);
      svg += sketchLine(x0, yBot, x1, yBot, { seed: "cn-ax", stroke: "var(--ink)", width: 2, single: true });
      svg += svgText(x1, yBot + 20, "错误次数 k →", { anchor: "end", size: 11, mono: true, fill: "var(--ink-muted)" });
      svg += sketchLine(x0, yBot, x0, yTop, { seed: "cn-ay", stroke: "var(--ink)", width: 2, single: true });

      // bin around exp (expected) vs obs
      for (let k = Math.max(0, Math.floor(exp - 3 * Math.sqrt(exp))); k <= exp + 3 * Math.sqrt(exp); k++) {
        const prob = Math.exp(-exp) * Math.pow(exp, k) / this.fact(k);
        const bh = prob * 200;
        const px = x0 + (k / maxK) * (x1 - x0);
        const inExp = Math.abs(k - exp) < Math.sqrt(exp);
        const inObs = Math.abs(k - obs) < Math.sqrt(obs);
        svg += sketchRect(px, yBot - bh, (x1 - x0) / maxK - 3, bh, { seed: `cn-${k}`, fill: inObs ? "var(--red-fill)" : inExp ? "var(--green-fill)" : "var(--paper-card)", stroke: "var(--ink-muted)", width: 1 });
      }
      // markers
      const ex = x0 + (exp / maxK) * (x1 - x0);
      const oy = x0 + (obs / maxK) * (x1 - x0);
      svg += sketchLine(ex, yBot, ex, yTop, { seed: "cn-e", stroke: "var(--green-stroke)", width: 2, dashed: "5 4", single: true });
      svg += sketchLine(oy, yBot, oy, yBot - 50, { seed: "cn-o", stroke: "var(--red-stroke)", width: 2.4, single: true });
      svg += sketchCircle(oy, yBot - 44, 7, { seed: "cn-oc", fill: "var(--red-fill)", stroke: "var(--red-stroke)", width: 2.4 });
      svg += svgText(oy + 10, yBot - 48, `观察 ${obs.toFixed(1)}（新错误率 ${(this.p1 * 100).toFixed(1)}%）`, { anchor: "start", size: 10.5, mono: true, fill: "var(--red-stroke)" });
      svg += svgText(ex + 6, yBot - 140, `期望 ${exp.toFixed(1)}（老错误率 ${(this.p0 * 100).toFixed(2)}%）`, { anchor: "start", size: 10.5, mono: true, fill: "var(--green-stroke)" });

      svg += sketchRect(70, 358, W - 140, 74, { seed: "cn-card", fill: z > 3 ? "var(--red-fill)" : z > 1.6 ? "var(--amber-fill)" : "var(--green-fill)", stroke: "var(--ink)", width: 2, shadow: true });
      svg += svgText(94, 384, `${this.minutes}min × ${this.qps} QPS = ${(n / 1000).toFixed(0)}K 样本：期望 ${exp.toFixed(1)} err vs 观察 ${obs.toFixed(1)}，z=${z.toFixed(1)}`, { anchor: "start", size: 12, mono: true, weight: 700, fill: "var(--ink)" });
      svg += svgText(94, 410, z > 3 ? `✗ z>3（α=0.135%）：初初新错误率选 5× 且统计显著 —— Canary 应该报警回滚` : z > 1.6 ? "⚠z>1.6：接近显著边界，延长观察或扩大 Canary 样本" : `z=${z.toFixed(1)}：未显著——暂时投事后观察`, { anchor: "start", size: 11.5, weight: 700, fill: z > 3 ? "var(--red-text)" : z > 1.6 ? "var(--amber-text)" : "var(--green-text)" });

      $("stage-host").innerHTML = wrapSvg(W, H, svg);
      setCaption(
        `Canary 检验不是「上报观察多少错误」而是「统计意义下，新错误率是真的比老高」：${(this.minutes)}min × ${this.qps}QPS = ${(n / 1000).toFixed(0)}K 样本，期望错误 ${exp.toFixed(1)} vs 观察 ${obs.toFixed(1)}，z=${z.toFixed(1)}。z>3 是 Canary 报警经典阈值。`,
        z > 3
      );
      setPlaybackUI(0, 0, false);
      $("stage-title").textContent = "Canary 泊松检验：统计意义下的 Canary";
      $("stage-subtitle").textContent = "1 位 1% Canary 需要多少样本才能「找到真实的新错误」——Z 检验 / NIST 样本量";
      $("stage-header-extra").innerHTML = `<span class="stamp-badge" style="color:${z > 3 ? "var(--red-stroke)" : "var(--green-stroke)"}">z=${z.toFixed(1)}</span>`;

      $("invariant-panel").innerHTML = renderStatusCard(
        z > 3 ? "violated" : "ok",
        "Canary 检验",
        `z=${z.toFixed(1)}`,
        [
          { label: "样本量", val: `${(n / 1000).toFixed(0)}K`, cls: "blue" },
          { label: "预期", val: `${exp.toFixed(1)} err`, cls: "green" },
          { label: "观察", val: `${obs.toFixed(1)} err`, cls: "red" },
          { label: "决策", val: z > 3 ? "回滚" : z > 1.6 ? "延迟观察" : "继续推", cls: z > 3 ? "red" : "green" },
        ]
      );

      $("controls-panel").innerHTML = `
        <div class="panel-heading"><span>Canary 参数</span></div>
        <div class="ctrl-group"><div class="ctrl-label"><span>老错误率 = <strong>${(this.p0 * 100).toFixed(2)}%</strong> · 新 ${(this.p1 * 100).toFixed(1)}%</span></div>
          <input class="ctrl-slider" type="range" min="0.001" max="0.02" step="0.0005" value="${this.p1}" data-cn="p1" /></div>
        <div class="ctrl-group"><div class="ctrl-label"><span>QPS = <strong>${this.qps}</strong> · 观察 ${this.minutes}min</span></div>
          <input class="ctrl-slider" type="range" min="5" max="500" step="5" value="${this.qps}" data-cn="qps" /></div>
        <div class="ctrl-group"><div class="ctrl-label"><span>观察窗口 = <strong>${this.minutes}</strong> min</span></div>
          <input class="ctrl-slider" type="range" min="1" max="60" step="1" value="${this.minutes}" data-cn="minutes" /></div>
      `;

      $("explainer-panel").innerHTML = renderExplainer(
        "为什么 1% Canary 要「等这么久」才能发现真实问题？",
        `<p>Canary 检验不是「看一看错误率」：要检验「新错误率是不是真的比老错误率高」的统计意义。错误是表柏泊松分布，这个项目可置信度处理取「关成样本量 × 错误率」成明检验：足够量，才能「稳回滚」。</p>
         <ul>
           <li><strong>本案</strong>：1% Canary = 100 QPS、10 分钟有 60K 样本；老错误率 0.1% → 预期 60个 err，新错误 0.5% → 观察 300个 err，z${z.toFixed(1)} 显著。<li>
           <li><strong>NIST 最小样本量</strong>：新错误 0.5% vs 老 0.1%, $\alpha = 0.135%$, power = 90%：只需在 1% Canary 上约 ~1.2 分钟观察。</li>
           <li><strong>不可能</strong>：1% Canary + 1分钟 = 600样本，0.5%新错误率不能被显著拒置—— 这就是大家低估 Canary 的原因。</li>
         </ul>`,
        "../09-change-management/",
        "RB-09 变更管理与 Canary"
      );

      $("controls-panel").querySelectorAll("[data-cn]").forEach((el) => {
        el.oninput = () => { this[el.dataset.cn] = Number(el.value); this.render(); };
      });
      if (z > 3) awardBadge("canary_z3");
    },
    fact(n) { let r = 1; for (let i = 2; i <= n; i++) r *= i; return r; },
    next() {}, prev() {}, seek() {},
    reset() { stopPlayback(); this.p0 = 0.001; this.p1 = 0.005; this.qps = 100; this.minutes = 10; this.render(); },
  };

  /* =========================================================================
     TAB 4: MTTR 右偏与中位数（calc/07 mttr_outlier_sensitivity）
     ========================================================================= */

  const tabMttr = {
    cutTail: 1,
    before: [5, 8, 12, 15, 20, 30, 45, 60, 240, 600],
    after: [5, 8, 12, 15, 20, 30, 45, 60, 60, 60],
    mean(arr) { return arr.reduce((a, b) => a + b, 0) / arr.length; },
    median(arr) { const s = [...arr].sort((a, b) => a - b); return s[Math.floor(s.length / 2)]; },
    render() {
      const W = 780, H = 440;
      let svg = "";
      const data = this.cutTail ? this.after : this.before;
      const mean = this.mean(data), median = this.median(data);

      // dot plot
      const x0 = 96, x1 = W - 40, y = 200;
      const maxV = 600;
      svg += sketchLine(x0, y, x1, y, { seed: "mt-ax", stroke: "var(--ink)", width: 2, single: true });
      svg += svgText(x1, y + 20, "MTTR min →", { anchor: "end", size: 11, mono: true, fill: "var(--ink-muted)" });
      data.forEach((v, i) => {
        const px = x0 + (v / maxV) * (x1 - x0);
        const py = y - 30 - (i % 3) * 26;
        svg += sketchCircle(px, py, 7, { seed: `mt-${i}`, fill: "var(--blue-fill)", stroke: "var(--blue-stroke)", width: 2 });
        svg += svgText(px, py + 18, `${v}`, { size: 9, mono: true, fill: "var(--ink-muted)" });
      });
      // mean vs median lines
      const amX = x0 + (mean / maxV) * (x1 - x0), anX = x0 + (median / maxV) * (x1 - x0);
      svg += sketchLine(amX, y + 30, amX, y - 100, { seed: "mt-m1", stroke: "var(--red-stroke)", width: 2, dashed: "5 4", single: true });
      svg += svgText(amX + 5, y - 100, `均值 ${mean.toFixed(0)}min`, { anchor: "start", size: 10.5, mono: true, weight: 700, fill: "var(--red-stroke)" });
      svg += sketchLine(anX, y + 30, anX, y - 60, { seed: "mt-m2", stroke: "var(--green-stroke)", width: 2, single: true });
      svg += svgText(anX + 5, y - 60, `中位 ${median}min`, { anchor: "start", size: 10.5, mono: true, weight: 700, fill: "var(--green-stroke)" });

      const mb = this.mean(this.before), mdB = this.median(this.before);
      const ma = this.mean(this.after), mdA = this.median(this.after);
      const pctDrop = (mb - ma) / mb * 100;
      svg += sketchRect(70, 300, W - 140, 130, { seed: "mt-card", fill: "var(--green-fill)", stroke: "var(--green-stroke)", width: 2, shadow: true });
      svg += svgText(94, 326, `10 起 incident MTTR 分布：右偏最长 240 vs 600 min`, { anchor: "start", size: 12.5, weight: 700, fill: "var(--ink)" });
      svg += svgText(94, 352, `before: 均值=${mb.toFixed(0)}min（偏右）、中位=${mdB}min；after（砍尾 600→60）: 均值=${ma.toFixed(0)}min、中位=${mdA}min`, { anchor: "start", size: 11, mono: true, fill: "var(--ink)" });
      svg += svgText(94, 380, `砍掉最长 600min的 incident，中位数不变；均值下降 ${pctDrop.toFixed(0)}%——为什么「统计意义」要用中位`, { anchor: "start", size: 11, weight: 700, fill: "var(--green-text)" });
      svg += svgText(94, 406, `「大多数事故 10min 以内处理完」是中位数，「一整起 600min根因溶解」是均值——报 MTTR 几乎必用中位`, { anchor: "start", size: 10.5, mono: true, fill: "var(--blue-text)" });

      $("stage-host").innerHTML = wrapSvg(W, H, svg);
      setCaption(
        `10 起 incident MTTR 分布有右偏（5..600min）：「少数特别長」拉了均值——均值 ${mb.toFixed(0)}min vs 中位 ${mdA}min。砍掉最长 600min 后 均值从 ${mb.toFixed(0)}→${ma.toFixed(0)}min（降 ${pctDrop.toFixed(0)}%） 、中位不变。这就是 MTTR 该用中位数与中位数的直觉——真实大屏上的差距。`,
        false
      );
      setPlaybackUI(0, 0, false);
      $("stage-title").textContent = "MTTR 右偏：中位数为什么更有意义";
      $("stage-subtitle").textContent = "右偏长尾（大多数小、个别特大）：均值被拖高，中位数代表大多数 incident 的典型 MTTR";
      $("stage-header-extra").innerHTML = `<span class="stamp-badge" style="color:var(--green-stroke)">中位 ${mdA}min</span>`;

      $("invariant-panel").innerHTML = renderStatusCard(
        "ok", "MTTR 分布",
        `中位 ${mdA}min`,
        [
          { label: "样本", val: `10 起 incident`, cls: "blue" },
          { label: "均值（右偏受影）", val: `${mean.toFixed(0)} min`, cls: "red" },
          { label: "中位数", val: `${median} min`, cls: "green" },
          { label: "意义", val: "用中位报 MTTR", cls: "" },
        ]
      );

      $("controls-panel").innerHTML = `
        <div class="panel-heading"><span>分布</span></div>
        <div class="ctrl-group">
          <label class="check-row"><input type="checkbox" data-mt-ct ${this.cutTail ? "checked" : ""}/> 剪掉最长尾部（600→60 min，模拟改进了 worst case）</label>
        </div>
        <div class="ctrl-group"><div class="ctrl-label"><span>中位数代表大多数；均值被少数特别长的右偏尾拖高</span></div></div>
      `;

      $("explainer-panel").innerHTML = renderExplainer(
        "为什么 Toast Downtime Report 用「P90 起极」？",
        `<p>MTTR 分布几乎都是长尾右偏的（大多数小 MTTR、少数很长的复杂 incident). 均值很会敏感 —— 几起灾难性 incident 会把均值可不可以拉到没意义。</p>
         <ul>
           <li><strong>本案</strong>：10 起 MTTR 5..600min， 均值 104min、中位 25min—— 前者是「算交」，后者是「大多数」。</li>
           <li><strong>用中位</strong>：只需报「一半多于 X、 一半少于 X，典型与 median」 ；多描述 tail 用 P90 / P99 加「意见面」抗。</li>
           <li><strong>策略</strong>：早期被「平均 MTTR」误导以为其实该用「median+P90+P99」来报 MTTR 和左健解释。</li>
         </ul>`,
        "../07-incident-management/",
        "RB-07 事故管理"
      );

      $("controls-panel").querySelector("[data-mt-ct]").onchange = (e) => {
        this.cutTail = e.target.checked ? 1 : 0;
        this.render();
      };
      awardBadge("mttr_median");
    },
    next() {}, prev() {}, seek() {},
    reset() { stopPlayback(); this.cutTail = 1; this.render(); },
  };

  /* =========================================================================
     TAB 5: Leveling 削峰填谷（book/05）
     ========================================================================= */

  const tabLeveling = {
    qps: 1000, slope: 2, batch: 1, probNeg: 0.01,
    render() {
      const W = 780, H = 440;
      let svg = "";
      const x0 = 96, x1 = W - 40, yBot = 330, yTop = 70;
      // demand w/ peaks
      svg += sketchLine(x0, yBot, x1, yBot, { seed: "lv-ax", stroke: "var(--ink)", width: 2, single: true });
      svg += sketchLine(x0, yBot, x0, yTop, { seed: "lv-ay", stroke: "var(--ink)", width: 2, single: true });
      const rng = mkRng(hashSeed("lv"));
      let prev = null;
      for (let t = 0; t < 160; t++) {
        const base = 200 + 500 * Math.sin(t / 40) ** 2 + rng() * 40;
        const px = x0 + (t / 160) * (x1 - x0), py = yBot - (base / 800) * (yBot - yTop);
        if (prev) svg += sketchLine(prev[0], prev[1], px, py, { seed: `lv-${t}`, stroke: "var(--blue-stroke)", width: 1.8, single: true });
        prev = [px, py];
      }
      // level cap
      const cap = 260;
      const capY = yBot - (cap / 800) * (yBot - yTop);
      svg += sketchLine(x0, capY, x1, capY, { seed: "lv-c", stroke: "var(--green-stroke)", width: 2.4, dashed: "6 4", single: true });
      svg += svgText(x1, capY - 8, `连长 capacity ${cap} QPS（削峰岸谷）`, { anchor: "end", size: 10.5, mono: true, fill: "var(--green-stroke)" });

      svg += sketchRect(70, 358, W - 140, 74, { seed: "lv-card", fill: "var(--blue-fill)", stroke: "var(--blue-stroke)", width: 2, shadow: true });
      svg += svgText(94, 384, `流量波动周期、峰值谷比高：以为长 capacity ${cap} QPS（比均值不足 30% 头）也「测不出」`, { anchor: "start", size: 12, mono: true, weight: 700, fill: "var(--ink)" });
      svg += svgText(94, 410, `Leveling = 排空队列把峰石接到谷—— 多压 30% 容量，把 50% 需要的高资 源类在长间中平衡、排队贻留`, { anchor: "start", size: 11.5, weight: 700, fill: "var(--blue-text)" });

      $("stage-host").innerHTML = wrapSvg(W, H, svg);
      setCaption(
        `为「 peaks 临时」买足够容量是 为「peaks 持续性」买 3-5×： Leveling 用排队 + 慎务池在长间中平衡—— 队里还是可能加 30% 容量的，比「为50%峰值」多付的成本价廉。`,
        false
      );
      setPlaybackUI(0, 0, false);
      $("stage-title").textContent = "Leveling：削峰岸谷是 排队 = 容量的代价对换";
      $("stage-subtitle").textContent = "稳定性 = 峰值所需要的资源 与 队列可接受的延迟 —— Leveling 可以買到倍质的成本";
      $("stage-header-extra").innerHTML = `<span class="stamp-badge" style="color:var(--blue-stroke)">${cap} QPS</span>`;

      $("invariant-panel").innerHTML = renderStatusCard(
        "ok", "Leveling",
        `cap ${cap} QPS`,
        [
          { label: "平均", val: "~600 QPS", cls: "blue" },
          { label: "峰值", val: "~750 QPS", cls: "red" },
          { label: "长 capacity", val: `${cap} QPS`, cls: "green" },
          { label: "对策", val: "queue leveling", cls: "" },
        ]
      );

      $("controls-panel").innerHTML = `
        <div class="panel-heading"><span>削峰</span></div>
        <div class="ctrl-group"><div class="ctrl-label"><span>capacity 选比峰值高 20-30% 即可接「通过排队把流量按断切平」的低值</span></div></div>
      `;

      $("explainer-panel").innerHTML = renderExplainer(
        "为什么「 during rush hour 50%崩溃」不是「不够」？",
        `<p>「不够」是到了过载为止；「Leveling」是「接受进到 overload 的一部分 」作为代价、 横换「弦容量不用为 peak 比均值多付 3-5×」。</p>
         <ul>
           <li><strong>本案</strong>： 平均值 600 QPS、峰值 750 QPS、周期性 波动大，长 capacity 只有 260 QPS（加了 30% 比均值）、队里 level》。</li>
           <li><strong>排队起况</strong>： queue leveling 本质上是「切 traffic off 当低 fitness，切成 别的间中去算」— 延迟上去了吓， capacity 不下。</li>
           <li><strong>原则</strong>：Leveling 決策要低分为「fin alts、队吸 wait、长尾延迟、 加权綠找」四个可量化幾。</li>
         </ul>`,
        "../10-capacity-overload/",
        "RB-10 容量与过载"
      );

      awardBadge("leveling_eq");
    },
    next() {}, prev() {}, seek() {},
    reset() { stopPlayback(); this.qps = 1000; this.slope = 2; this.batch = 1; this.probNeg = 0.01; this.render(); },
  };

  /* =========================================================================
     TAB 6: Chaos 实验爆炸半径（calc/16 blast_radius_and_stop_conditions）
     ========================================================================= */

  const tabChaos = {
    cohort: 10, budgetPct: 8, watchMin: 30,
    render() {
      const W = 780, H = 440;
      let svg = "";
      // blast ring
      const cx = 250, cy = 200, r0 = 30;
      for (let i = 0; i < 5; i++) {
        svg += sketchCircle(cx, cy, r0 + i * 32, { seed: `ch-r-${i}`, fill: "none", stroke: i === 0 ? "var(--red-stroke)" : i === 2 ? "var(--amber-stroke)" : "var(--paper-border)", width: i === 0 ? 2.6 : 1.6 });
      }
      svg += sketchCircle(cx, cy, 14, { seed: "ch-c", fill: "var(--red-fill)", stroke: "var(--red-stroke)", width: 2.4 });
      svg += svgText(cx, cy + 4, "实验", { size: 9, weight: 700, fill: "var(--red-text)" });
      svg += svgText(cx + 140, cy, `cohort = ${this.cohort}%`, { anchor: "start", size: 11.5, mono: true, weight: 700, fill: "var(--red-stroke)" });

      svg += sketchRect(430, 80, 290, 220, { seed: "ch-card", fill: "var(--green-fill)", stroke: "var(--green-stroke)", width: 2, shadow: true });
      svg += svgText(450, 106, "护栏参数", { anchor: "start", size: 12, weight: 700, fill: "var(--ink)" });
      svg += svgText(450, 132, `实验 cohort：${this.cohort}% (可控) `, { anchor: "start", size: 11, mono: true, fill: "var(--ink)" });
      svg += svgText(450, 158, `30 天预算 burn ≤ ${this.budgetPct}% `, { anchor: "start", size: 11, mono: true, fill: "var(--ink)" });
      svg += svgText(450, 184, `观察窗_${this.watchMin}min_：中断即停止`, { anchor: "start", size: 11, mono: true, fill: "var(--ink)" });
      svg += svgText(450, 210, `abort / 自动中止：✓`, { anchor: "start", size: 11, mono: true, fill: "var(--green-text)" });
      svg += svgText(450, 236, `手动 rollback：✓`, { anchor: "start", size: 11, mono: true, fill: "var(--green-text)" });
      svg += svgText(450, 262, `Greenhouse/CD base月报: stable`, { anchor: "start", size: 10, mono: true, fill: "var(--ink-muted)" });

      svg += sketchRect(70, 330, W - 140, 96, { seed: "ch-scale", fill: "var(--green-fill)", stroke: "var(--green-stroke)", width: 2, shadow: true });
      svg += svgText(94, 356, `Chaos 的纯使用价值 = 在小团体 + 楛有限爆炸下找到「现实中断才会发生的不耦合 bug」`, { anchor: "start", size: 12, weight: 700, fill: "var(--ink)" });
      svg += svgText(94, 382, `首选政治：FIS + PERCENT(n) 只作用于 ${this.cohort}% 台节点·设 abort 事件与 30min 观察窗`, { anchor: "start", size: 11, mono: true, fill: "var(--ink)" });
      svg += svgText(94, 410, `爆炸半径 ≠ 可靠性——「有控制中断才能有钱买到真实故障的失败」`, { anchor: "start", size: 11, weight: 700, fill: "var(--green-text)" });

      $("stage-host").innerHTML = wrapSvg(W, H, svg);
      setCaption(
        `Chaos 工程的核心不是「打碎」而是「为答案付出最小的预算」：实验只作用 ${this.cohort}% 节点）、预算 ${this.budgetPct}% 不超过的墙（如》 abo rt 止候与 rollback 自月报。把 cohort 拖小看爆半径怎么控。`,
        false
      );
      setPlaybackUI(0, 0, false);
      $("stage-title").textContent = "Chaos 实验爆炸半径：为答案付出最低预算";
      $("stage-subtitle").textContent = "Chaos = 用可靠的护栏中止 & 恢复，把「故障防御」提供 预算化作可靠的学习";
      $("stage-header-extra").innerHTML = `<span class="stamp-badge" style="color:var(--red-stroke)">${this.cohort}% cohort</span>`;

      $("invariant-panel").innerHTML = renderStatusCard(
        "ok", "Chaos 护栏",
        `cohort ${this.cohort}%`,
        [
          { label: "cohort", val: `${this.cohort}%`, cls: "red" },
          { label: "预算 burn", val: `≤${this.budgetPct}%/30d`, cls: "green" },
          { label: "观察窗", val: `${this.watchMin} min`, cls: "amber" },
          { label: "rollback", val: "auto + manual", cls: "green" },
        ]
      );

      $("controls-panel").innerHTML = `
        <div class="panel-heading"><span>实验参数</span></div>
        <div class="ctrl-group"><div class="ctrl-label"><span>cohort = <strong>${this.cohort}%</strong>（0.1-50）</span></div>
          <input class="ctrl-slider" type="range" min="0.1" max="50" step="0.1" value="${this.cohort}" data-chs="cohort" /></div>
        <div class="ctrl-group"><div class="ctrl-label"><span>30 天预算 = <strong>${this.budgetPct}%</strong>·观察窗 ${this.watchMin}min</span></div>
          <input class="ctrl-slider" type="range" min="1" max="30" step="1" value="${this.budgetPct}" data-chs="budgetPct" /></div>
      `;

      $("explainer-panel").innerHTML = renderExplainer(
        "为什么「在生产打 chaos」不是疯狂的？",
        `<p>Chaos 工程在金融界（ Netflix）是通过「受控的爆炸半径」来格式的：在你能输入故障一点、看会残容明什么部分之后， 资 questions 不是「会中断多少次」，而是「我了解我的系统吗」。</p>
         <ul>
           <li><strong>本案</strong>：FIS/antropic 使用 cohort 10%、预算 8%、观察窗 30min；abort = 学欠。</li>
           <li><strong>重点</strong>： 爆炸半径怎么控（FIS PERCENT、abort event、rollback）。</li>
           <li><strong>培养</strong>：周期、 重复，还由「 game day」代表性「能全套测件的」</li>
         </ul>`,
        "../16-chaos-drills/",
        "RB-16 Chaos 演练"
      );

      $("controls-panel").querySelectorAll("[data-chs]").forEach((el) => {
        el.oninput = () => { this[el.dataset.chs] = Number(el.value); this.render(); };
      });
      if (this.cohort < 1) awardBadge("chaos_safe");
    },
    next() {}, prev() {}, seek() {},
    reset() { stopPlayback(); this.cohort = 10; this.budgetPct = 8; this.watchMin = 30; this.render(); },
  };

  /* =========================================================================
     TAB 7: RunBook 时间剧场
     ========================================================================= */

  const tabTheater = {
    sel: 1,
    items: [
      { icon: "⏱", name: "Toil 上限", tab: 0, tone: "blue", line: "50% 不是 KPI 是堤" },
      { icon: "🏛", name: "SLO 预算", tab: 1, tone: "purple", line: "每多一 9 数量级" },
      { icon: "🧩", name: "失败域", tab: 2, tone: "amber", line: "结构定稳定性" },
      { icon: "🕵", name: "Canary 检验", tab: 3, tone: "red", line: "统计意义是下限" },
      { icon: "📊", name: "MTTR 中位", tab: 4, tone: "green", line: "右偏与典型" },
      { icon: "🌊", name: "Leveling", tab: 5, tone: "teal", line: "削峰岸谷" },
      { icon: "💥", name: "Chaos 爆半", tab: 6, tone: "red", line: "为答案付出最低" },
    ],
    render() {
      const W = 780, H = 460;
      let svg = "";
      const x0 = 80, x1 = W - 60, y = 130;
      svg += sketchLine(x0, y, x1, y, { seed: "rb-ax", stroke: "var(--ink)", width: 2.4, single: true });
      svg += sketchArrow(x1 - 20, y, x1, y, { seed: "rb-ax-a", stroke: "var(--ink)", width: 2, single: true });
      this.items.forEach((it, i) => {
        const x = x0 + (i / (this.items.length - 1)) * (x1 - x0);
        const up = i % 2 === 0;
        const yy = up ? y - 40 : y + 40;
        const active = i === this.sel;
        svg += sketchLine(x, y, x, yy + (up ? 10 : -10), { seed: `rb-t-${i}`, stroke: active ? toneVar(it.tone, "stroke") : "var(--paper-border)", width: active ? 2.6 : 1.6 });
        svg += sketchCircle(x, yy, active ? 17 : 12, { seed: `rb-c-${i}`, fill: active ? toneVar(it.tone, "fill") : "var(--paper-card)", stroke: toneVar(it.tone, "stroke"), width: active ? 2.6 : 2, shadow: active });
        svg += svgText(x, yy + 3, it.icon, { size: active ? 14 : 11 });
        svg += `<g class="svg-clickable" data-rb="${i}"><circle cx="${x}" cy="${yy}" r="22" fill="transparent"/></g>`;
        svg += svgText(x, yy + (up ? -24 : 24), it.name, { size: 10.5, weight: 700, fill: active ? toneVar(it.tone, "text") : "var(--ink-muted)" });
      });
      const m = this.items[this.sel];
      svg += sketchRect(80, 230, W - 160, 140, { seed: "rb-card", fill: toneVar(m.tone, "fill"), stroke: toneVar(m.tone, "stroke"), width: 2.4, shadow: true });
      svg += svgText(W / 2, 268, `${m.icon} ${m.name}`, { size: 20, hand: true, weight: 800, fill: toneVar(m.tone, "text") });
      svg += svgText(W / 2, 300, m.line, { size: 13, fill: "var(--ink)" });
      svg += svgText(W / 2, 332, "点上方里程碑切换，或下方按钮直达对应实验", { size: 11.5, mono: true, fill: toneVar(m.tone, "stroke") });
      svg += `<g><rect x="${W / 2 - 190}" y="${H - 42}" width="380" height="30" rx="8" fill="var(--paper-card)" stroke="${toneVar(m.tone, "stroke")}" stroke-width="2"/>`;
      svg += svgText(W / 2, H - 22, "七个 RunBook 课题：从制度到演习", { size: 12, weight: 700, fill: "var(--ink)" });
      svg += `</g>`;

      $("stage-host").innerHTML = wrapSvg(W, H, svg);
      setCaption(`选中「${m.name}」：${m.line}。`, "SRE 的动本体不是「修故障」，而是「通过结构与原则让未来发生更少的事故」。");
      setPlaybackUI(0, 0, false);
      $("stage-title").textContent = "SRE-RunBook 时间剧场：从事故响应走向事前原则";
      $("stage-subtitle").textContent = "Toil / SLO / failure domain / Canary / MTTR / Leveling / Chaos";
      $("stage-header-extra").innerHTML = `<span class="stamp-badge" style="color:${toneVar(m.tone, "stroke")}">${m.name}</span>`;

      $("invariant-panel").innerHTML = renderStatusCard("ok", "RunBook 主线", "7 个实验",
        [
          { label: "当前选中", val: m.name, cls: m.tone },
          { label: "主线", val: m.line, cls: "" },
          { label: "直达实验", val: `Tab ${m.tab + 1}`, cls: "blue" },
        ]
      );

      $("controls-panel").innerHTML = `
        <div class="panel-heading"><span>进入实验</span></div>
        <div class="ctrl-group"><div class="btn-row">
          <button class="action-btn" data-rb-go="${m.tab}" type="button">打开「${esc(m.name)}」实验 →</button>
        </div></div>
        <div class="ctrl-group"><div class="ctrl-label"><span>点上方任一里程碑圆点切换选中</span></div></div>
      `;

      $("explainer-panel").innerHTML = renderExplainer(
        "为什么按「原则、结构、实践、演习」展开？",
        `<p>SRE 不是「你如何响应一个事故」，而是「如何通过原则 / 结构 / 实践 / 演习让未来的事故更少」。这门课是把 Toil / SLO / 失败域 / Canary / MTTR / Leveling / Chaos 这七个从「「严格事故")'], 「第二点」被代替本质原则」，后者的原则意义是「为防台更重要。」</p>
         <ul>
           <li><strong>原则</strong>：Toil 上限 50%、SLI 作为预算兑换；</li>
           <li><strong>结构</strong>：失败域、可用性级别；</li>
           <li><strong>实践演习</strong>：Canary/MTTR/Leveling/Chaos 的检验与残容。</li>
         </ul>`, "../README/", "SRE-RunBook 全书地图"
      );

      $("stage-host").querySelectorAll("[data-rb]").forEach((g) => { g.onclick = () => { this.sel = Number(g.dataset.rb); this.render(); }; });
      $("controls-panel").querySelectorAll("[data-rb-go]").forEach((b) => { b.onclick = () => { PG.switchTab(Number(b.dataset.rbGo)); }; });
      awardBadge("runbook_map");
    },
    next() { this.sel = (this.sel + 1) % this.items.length; this.render(); },
    prev() { this.sel = (this.sel - 1 + this.items.length) % this.items.length; this.render(); },
    seek(i) { this.sel = i % this.items.length; this.render(); },
    reset() { stopPlayback(); this.sel = 1; this.render(); },
  };

  /* -- Badges & boot ----------------------------------------------------------- */


  /* =========================================================================
     TAB 09: 前沿新章交互实验台（数字口径 100% 取自对应章节 calc/NN.py 实跑）
     ========================================================================= */
  const FRONTIER_SCENARIOS = [
  {
    "id": "sre31",
    "chapter": "SRE-31",
    "href": "../31-peak-event-lrr-warroom/",
    "name": "大促峰值 M/M/c 排队拐点（calc/31.py）",
    "xLabel": "单 Pod 利用率 ρ (%)",
    "yLabel": "响应延迟 W (ms)",
    "xMin": 50,
    "xMax": 98,
    "xStep": 2,
    "xDefault": 88,
    "critX": 80,
    "critNote": "80% 稳态红线",
    "riskName": "无削峰直扛延迟 (ms)",
    "safeName": "80% 水位上限 (ms)",
    "xs": [
      50,
      60,
      70,
      75,
      80,
      85,
      90,
      95,
      98
    ],
    "riskYs": [
      20.3,
      20.87,
      22.26,
      23.57,
      25.72,
      29.54,
      37.54,
      62.21,
      137.01
    ],
    "safeYs": [
      20.3,
      20.87,
      22.26,
      23.57,
      25.72,
      25.72,
      25.72,
      25.72,
      25.72
    ],
    "unit": "ms",
    "blurb": "c=8, E[S]=20ms, max=400 QPS/pod：利用率跨过 80% 后延迟从 25.7ms 非线性飙至 98% 的 137.0ms（6.85 倍）。"
  },
  {
    "id": "sre32",
    "chapter": "SRE-32",
    "href": "../32-multi-agent-arbitration-autonomy/",
    "name": "多 Agent 共模误判 vs 异质仲裁（calc/32.py）",
    "xLabel": "单 Agent 基础误判率 p (%)",
    "yLabel": "仲裁委员会失效率 (%)",
    "xMin": 5,
    "xMax": 25,
    "xStep": 5,
    "xDefault": 15,
    "critX": 15,
    "critNote": "β=0.35 共模地板",
    "riskName": "同质 N=7 (β=0.35) (%)",
    "safeName": "异质 N=5 (β=0.05) (%)",
    "xs": [
      5,
      10,
      15,
      25
    ],
    "riskYs": [
      1.75,
      3.55,
      5.49,
      10.22
    ],
    "safeYs": [
      0.35,
      1.24,
      3.04,
      10.21
    ],
    "unit": "%",
    "blurb": "同质 7 个 Agent 受共模 β=0.35 制约（p=15% 仍 5.49%，是独立假设 4.53 倍）；异质 5 Agent 加判别探针压低 49%。"
  }
];

  function interpSeries(xs, ys, x) {
    if (x <= xs[0]) return ys[0];
    if (x >= xs[xs.length - 1]) return ys[ys.length - 1];
    for (let i = 0; i < xs.length - 1; i++) {
      if (x >= xs[i] && x <= xs[i + 1]) {
        const t = (x - xs[i]) / (xs[i + 1] - xs[i]);
        return ys[i] + t * (ys[i + 1] - ys[i]);
      }
    }
    return ys[ys.length - 1];
  }

  const tabFrontier = {
    scenIdx: 0,
    x: FRONTIER_SCENARIOS[0].xDefault,
    render() {
      const s = FRONTIER_SCENARIOS[this.scenIdx % FRONTIER_SCENARIOS.length];
      if (this.x < s.xMin || this.x > s.xMax) this.x = s.xDefault;
      const W = 780, H = 430;
      const x0 = 74, x1 = W - 46, y0 = 64, y1 = 286;
      const allYs = [...s.riskYs, ...s.safeYs];
      const minY = Math.min(0, ...allYs);
      const maxY = Math.max(...allYs) * 1.12 || 1;
      const px = (xv) => x0 + ((xv - s.xMin) / (s.xMax - s.xMin)) * (x1 - x0);
      const py = (yv) => y1 - ((yv - minY) / (maxY - minY)) * (y1 - y0);

      let svg = "";
      svg += svgText(W / 2, 24, `${s.chapter} · ${s.name}`, { size: 13.5, weight: 800, fill: "var(--ink)" });
      svg += sketchLine(x0, y1, x1, y1, { seed: `fr-ax-${s.id}`, stroke: "var(--ink)", width: 2, single: true });
      svg += sketchLine(x0, y1, x0, y0, { seed: `fr-ay-${s.id}`, stroke: "var(--ink)", width: 2, single: true });
      svg += svgText(x0 - 10, y0 - 6, s.yLabel, { size: 10, mono: true, fill: "var(--ink-muted)", anchor: "end" });
      svg += svgText((x0 + x1) / 2, y1 + 24, s.xLabel, { size: 10.5, mono: true, fill: "var(--ink-muted)" });

      // 临界参考虚线（不用 sketchZigzag，用标准虚线 + 圆点）
      const cx = px(s.critX);
      svg += sketchLine(cx, y1, cx, y0, { seed: `fr-cr-${s.id}`, stroke: "var(--amber-stroke)", width: 1.8, dashed: "6 4", single: true });
      svg += svgText(Math.min(x1 - 54, Math.max(x0 + 54, cx)), y0 + 10, s.critNote, { size: 10, mono: true, weight: 700, fill: "var(--amber-text)" });

      // 风险曲线（红）与稳态/治理曲线（绿）
      for (let i = 0; i < s.xs.length - 1; i++) {
        svg += sketchLine(px(s.xs[i]), py(s.riskYs[i]), px(s.xs[i + 1]), py(s.riskYs[i + 1]), { seed: `fr-r-${s.id}-${i}`, stroke: "var(--red-stroke)", width: 2.8 });
        svg += sketchLine(px(s.xs[i]), py(s.safeYs[i]), px(s.xs[i + 1]), py(s.safeYs[i + 1]), { seed: `fr-g-${s.id}-${i}`, stroke: "var(--green-stroke)", width: 2.4, dashed: "6 4" });
      }
      const curRisk = interpSeries(s.xs, s.riskYs, this.x);
      const curSafe = interpSeries(s.xs, s.safeYs, this.x);
      const curPx = px(this.x);
      svg += sketchLine(curPx, y1, curPx, y0, { seed: `fr-cur-${s.id}`, stroke: "var(--blue-stroke)", width: 2, dashed: "4 4", single: true });
      svg += sketchCircle(curPx, py(curRisk), 7, { seed: `fr-pr-${s.id}`, fill: "var(--red-fill)", stroke: "var(--red-stroke)", width: 2.4, shadow: true });
      svg += sketchCircle(curPx, py(curSafe), 6, { seed: `fr-pg-${s.id}`, fill: "var(--green-fill)", stroke: "var(--green-stroke)", width: 2.2 });

      // 图例 + 底栏判词
      svg += sketchLine(x0 + 10, y1 + 48, x0 + 38, y1 + 48, { seed: `fr-lr-${s.id}`, stroke: "var(--red-stroke)", width: 2.8, single: true });
      svg += svgText(x0 + 46, y1 + 52, `${s.riskName}: ${curRisk.toFixed(2)}${s.unit}`, { size: 10.5, mono: true, fill: "var(--red-text)", anchor: "start" });
      svg += sketchLine(W / 2 + 10, y1 + 48, W / 2 + 38, y1 + 48, { seed: `fr-lg-${s.id}`, stroke: "var(--green-stroke)", width: 2.4, dashed: "5 3", single: true });
      svg += svgText(W / 2 + 46, y1 + 52, `${s.safeName}: ${curSafe.toFixed(2)}${s.unit}`, { size: 10.5, mono: true, fill: "var(--green-text)", anchor: "start" });

      const crossed = this.x >= s.critX;
      svg += sketchRect(x0, y1 + 72, x1 - x0, 44, {
        seed: `fr-box-${s.id}`,
        fill: crossed ? "var(--red-fill)" : "var(--green-fill)",
        stroke: crossed ? "var(--red-stroke)" : "var(--green-stroke)",
        width: 1.8, shadow: true, rx: 8,
      });
      svg += svgText((x0 + x1) / 2, y1 + 98, crossed ? `⚠ 参数 ${this.x} 已跨过临界区（${s.critNote}）· 对比红/绿曲线落差` : `✓ 参数 ${this.x} 尚处安全区 · 继续向右拖动可触发临界拐点`, {
        size: 11.5, weight: 800, fill: crossed ? "var(--red-text)" : "var(--green-text)",
      });

      $("stage-host").innerHTML = wrapSvg(W, H, svg);
      setCaption(s.blurb, crossed);
      setPlaybackUI(0, 0, false);
      $("stage-title").textContent = `${s.chapter} · ${s.name}`;
      $("stage-subtitle").textContent = "前沿补篇可拖参数实验室 · 红线无治理 vs 绿线护栏口径（全部源自 calc/ 实算）";
      $("stage-header-extra").innerHTML = `<span class="stamp-badge" style="color:${crossed ? "var(--red-stroke)" : "var(--green-stroke)"}">${s.chapter}</span>`;

      $("invariant-panel").innerHTML = renderStatusCard(
        crossed ? "violated" : "ok",
        crossed ? "已跨临界拐点" : "处于稳态安全区",
        `${s.chapter} · x=${this.x}`,
        [
          { label: s.riskName, val: `${curRisk.toFixed(2)}${s.unit}`, cls: "red" },
          { label: s.safeName, val: `${curSafe.toFixed(2)}${s.unit}`, cls: "green" },
          { label: "临界阈值", val: s.critNote, cls: "blue" },
        ]
      );
      if (crossed) awardBadge("frontier_lab");

      const scenButtons = FRONTIER_SCENARIOS.length > 1
        ? `<div class="ctrl-group"><div class="ctrl-label"><span>切换前沿新章场景</span></div><div class="seg-control">${FRONTIER_SCENARIOS.map((sc, i) => `<button class="seg-btn ${i === this.scenIdx ? "active" : ""}" data-fr-sc="${i}" type="button">${esc(sc.chapter)}</button>`).join("")}</div></div>`
        : "";
      $("controls-panel").innerHTML = `
        <div class="panel-heading"><span>前沿新章参数调节</span></div>
        ${scenButtons}
        <div class="ctrl-group">
          <div class="ctrl-label"><span>${esc(s.xLabel)} = <strong>${this.x}</strong></span></div>
          <input type="range" id="fr-slider" min="${s.xMin}" max="${s.xMax}" step="${s.xStep}" value="${this.x}" style="width:100%" />
        </div>
      `;
      $("controls-panel").querySelectorAll("[data-fr-sc]").forEach((b) => {
        b.onclick = () => {
          this.scenIdx = Number(b.dataset.frSc);
          this.x = FRONTIER_SCENARIOS[this.scenIdx].xDefault;
          this.render();
        };
      });
      const sl = $("fr-slider");
      if (sl) sl.oninput = () => { this.x = Number(sl.value); this.render(); };

      $("explainer-panel").innerHTML = renderExplainer(
        `${s.chapter} 为什么必须用定量曲线卡红线？`,
        `<p>${esc(s.blurb)}</p>`,
        s.href,
        `阅读 ${s.chapter} 完整正文章节`
      );
    },
    next() { stopPlayback(); },
    prev() { stopPlayback(); },
    seek() {},
    reset() {
      const s = FRONTIER_SCENARIOS[this.scenIdx % FRONTIER_SCENARIOS.length];
      this.x = s.xDefault;
      this.render();
    },
  };

  const BADGES = {
    toil_over: { icon: "⏱", name: "Toil 危险", desc: "让 toil 占比超 70%看自食自甫" },
    slo_five9: { icon: "🏛", name: "三个 9", desc: "推到 99.999%看月预算只剩 26 min" },
    quorum_99: { icon: "🧩", name: "法定结构", desc: "发现法定多数能提升到 99.99%+" },
    canary_z3: { icon: "🕵", name: "Canary 报警", desc: "让 z>3 统计显著报警回滚" },
    mttr_median: { icon: "📊", name: "中位真谛", desc: "看 right-skew 下平均值 vs 中位差" },
    leveling_eq: { icon: "🌊", name: "削峰岸谷", desc: "看 Leveling 用低容量延时换高" },
    chaos_safe: { icon: "💥", name: "1% 实验", desc: "Chaos cohort 推到 1%以下看护栏" },
    runbook_map: { icon: "🗺", name: "RunBook 地图", desc: "打开 RunBook 时间剧场看全书结构" },
    frontier_lab: { icon: "🛡", name: "前沿新章通关", desc: "在 SRE-31/32 前沿实验台拖过拐点阈值" },
  };

  const TABS = [tabToil, tabSlo, tabDomain, tabCanary, tabMttr, tabLeveling, tabChaos, tabTheater, tabFrontier];

  const TAB_STATE_FIELDS = {
    0: ["team", "ticketH", "oncallH"],
    1: ["avail"],
    2: ["n", "k", "a"],
    3: ["p1", "qps", "minutes"],
    4: ["cutTail"],
    5: ["qps"],
    6: ["cohort", "budgetPct", "watchMin"],
    7: ["sel"],
    8: ["scenIdx", "x"],
  };

  PG.boot({
    book: { slug: "sre-runbook", title: "SRE-RunBook", siteTitle: "SRE-RunBook", home: "../" },
    tabs: TABS,
    badges: BADGES,
    stateFields: TAB_STATE_FIELDS,
  });
})();
