// 研究計画の文書の脇にノードを浮かべ，文と線でつなぐ．
// 文の末尾の空のリンク [](plan/nodes/x.md) が span.fa になる（pages.py の side_anchor）．
// 白い枠（節）は，つながるノードにばねで引かれる物体：スクロールするとノードが先に動き，枠は遅れてついてくる．
// つながるノードの多い枠ほど強く引かれて早く追いつく．枠どうしは重ならない．
(() => {
  const main = document.querySelector("main");
  const anchors = [...main.querySelectorAll("span.fa")];
  if (!anchors.length) return;
  const NW = 200, GAP = 6, MARKS = 40;        // ノードの幅，ノードの間，左脇でタスクの番号に空ける幅
  const K0 = 220, ZETA = 0.72, MAXOFF = 420;  // ばねの強さ（止まってから約0.3秒で落ち着く），減衰，枠の遅れの上限
  const NS = "http://www.w3.org/2000/svg";

  // 文を，そのノードと同じ枠（種類の色，硬さの線の形）で囲む．
  // 文は，同じ段落（項目）の中で直前の「．」（無ければ段落の頭）から印まで．印が続くときは最初の印のノードの枠にする
  const sentOf = new Map();
  const isFa = (n) => n?.nodeType === 1 && n.classList.contains("fa");
  for (const a of anchors) {
    let p = a.previousSibling;
    while (p && p.nodeType === 3 && !p.data.trim()) p = p.previousSibling;
    if (isFa(p)) { sentOf.set(a, sentOf.get(p)); continue; }
    const block = a.closest("p, li, td, blockquote, h2, h3") || a.parentElement;
    const w = document.createTreeWalker(block, NodeFilter.SHOW_TEXT);
    const texts = [];
    for (let n; (n = w.nextNode());) {
      if (n.parentElement.closest("span.fa")) continue;
      if (n.parentElement.closest("li") !== a.closest("li")) continue;  // 入れ子の項目は別の文
      if (a.compareDocumentPosition(n) & Node.DOCUMENT_POSITION_PRECEDING) texts.push(n);
    }
    if (!texts.length) continue;
    // 後ろから「．」を探す．印のすぐ前の「．」（今の文の終わり）は数えない
    let sn = texts[0], so = 0, tail = true, after = null;
    for (let k = texts.length - 1; k >= 0; k--) {
      const d = texts[k].data;
      const fs = texts[k].parentElement.closest(".fsent");
      if (fs) {  // 前の文の枠に当たった：その文の印（続く印）の後から
        after = fs;
        for (let q = fs.nextSibling; q; q = q.nextSibling) { if (isFa(q)) after = q; else if (q.nodeType !== 3 || q.data.trim()) break; }
        break;
      }
      let end = d.length;
      if (tail) {
        const t = d.trimEnd();
        if (!t) continue;
        end = t.endsWith("．") ? t.length - 1 : t.length;
        tail = false;
      }
      const at = d.lastIndexOf("．", end - 1);
      if (at >= 0) { sn = texts[k]; so = at + 1; break; }
    }
    while (!after && so < sn.data.length && /\s/.test(sn.data[so])) so++;
    const r = document.createRange();
    if (after) r.setStartAfter(after); else r.setStart(sn, so);
    r.setEndBefore(a);
    if (!r.toString().trim()) continue;
    const chip = a.querySelector("a.nref");
    const span = document.createElement("span");
    span.className = "fsent " + ([...(chip?.classList || [])].find((c) => c.startsWith("h-")) || "");
    span.style.setProperty("--kc", getComputedStyle(a).getPropertyValue("--kc"));
    span.append(r.extractContents());
    r.insertNode(span);
    sentOf.set(a, span);
  }

  const layer = document.createElement("div");
  layer.id = "flow";
  const svg = document.createElementNS(NS, "svg");
  svg.id = "flowlines";
  document.body.append(svg, layer);

  // ばねの硬さはノードの硬さに合わせる（ネタほど柔らかく大きく揺れ，確定はほとんど揺れない）
  const SKR = { "h-ネタ": 300, "h-仮": 450, "h-検討中": 700, "h-確定": 1400 };
  const hardOf = (el) => [...(el?.classList || [])].find((c) => c.startsWith("h-"));
  const clamp = (v, m) => Math.max(-m, Math.min(m, v));
  // ばね1つを dt だけ進める．x を目当て tg へ．動いていれば true
  const spring = (o, x, v, tg, k, z, dt, eps = 0.3) => {
    const a = -k * (o[x] - tg) - 2 * Math.sqrt(k) * z * o[v];
    o[v] += a * dt; o[x] += o[v] * dt;
    if (Math.abs(o[x] - tg) < eps && Math.abs(o[v]) < 4) { o[x] = tg; o[v] = 0; return false; }
    return true;
  };

  const items = anchors.map((a) => {
    const box = document.createElement("div");
    box.className = "fnode";
    const chip = a.querySelector("a.nref");
    if (chip) box.append(chip);
    layer.append(box);
    const line = document.createElementNS(NS, "path");
    line.style.stroke = getComputedStyle(a).getPropertyValue("--kc") || "#999";
    svg.append(line);
    // ノードも物体：置き場所（layout）からのずれ dx, dy をばねで戻す．tdx, tdy は手で引いたり指したりしたときの目当て
    return { a, box, line, sec: a.closest("section"), pref: a.dataset.side || "l", side: "l", y: 0, h: 0,
      k: (SKR[hardOf(chip)] || 600) * 0.5, dx: 0, dy: 0, vx: 0, vy: 0, tdx: 0, tdy: 0, drag: null,
      // 漂い：何もしていない間もゆっくり揺れる．幅は硬さに合わせる（ネタほど大きく，確定はほとんど動かない）
      amp: { "h-ネタ": 4, "h-仮": 3, "h-検討中": 2, "h-確定": 0.8 }[hardOf(chip)] ?? 2,
      ph: Math.random() * 6.283, fq: 0.9 + Math.random() * 0.7 };
  });

  // 節（白い枠）ごとの遅れ（off）と速さ（v）．tg は引っぱられたときの目当て
  const secs = [...main.querySelectorAll(":scope > section")].map((el) => {
    const n = items.filter((i) => i.sec === el).length;
    return { el, n, off: 0, v: 0, a: 0, tg: 0, k: K0 * (0.75 + 0.12 * Math.min(n, 5)) };
  });
  const secOf = new Map(secs.map((s) => [s.el, s]));
  // 枠で囲った文も物体：枠（節）にばねでつながれた重りで，枠が動き出すと慣性で遅れ，止まると行き過ぎて揺れる．
  // 行に重なりすぎないよう，節からのずれは SREL まで．脇のノードの方へわずかに傾く
  const SREL = 12, SZETA = 0.35, GAIN = 0.15;
  const sents = [...new Set(sentOf.values())].filter(Boolean).map((el) => {
    const it = items.find((i) => sentOf.get(i.a) === el);
    return { el, sec: secOf.get(el.closest("section")), it, k: SKR[hardOf(el)] || 600, rel: 0, v: 0, ty: 0, x: 0, vx: 0, tx: 0 };
  });
  const sentItem = new Map(sents.map((t) => [t.el, t]));
  for (const i of items) i.st = sentItem.get(sentOf.get(i.a));
  const toward = (i) => (i.side === "l" ? -1 : 1);  // 文から見てノードのある向き

  // 指す：ノードか文にマウスを乗せると，ノードと文が互いに少し寄る
  const hover = (i, v) => {
    for (const el of [i.line, i.a, i.box, i.st?.el]) el?.classList.toggle("on", v);
    if (i.drag) return;
    i.tdx = v ? -toward(i) * 10 : 0;
    if (i.st) i.st.tx = v ? toward(i) * 5 : 0;
    kick();
  };
  for (const i of items) for (const el of [i.box, i.a, i.st?.el].filter(Boolean)) {
    el.addEventListener("mouseenter", () => hover(i, true));
    el.addEventListener("mouseleave", () => hover(i, false));
  }

  // 掴んで動かす機能は外した．押すとその場で札が開く（nodepop.js）

  let wide = false, entered = false;
  // ノードを置く：目当ては文の高さ（枠の遅れを除いた位置）．同じ脇で重なれば下へ押す．
  // 目当てから大きくずれるものは，空いている反対の脇へ逃がす（傾向であって縛りではない）
  function layout() {
    const mr = main.getBoundingClientRect();
    const colL = mr.left + 24, colR = mr.right - 24;
    wide = colL - MARKS - NW - 16 >= 4 && colR + 16 + NW <= innerWidth - 4;
    document.body.classList.toggle("flow-on", wide);
    if (!wide) return;
    for (const i of items) {
      const r = i.a.getBoundingClientRect(), s = secOf.get(i.sec);
      i.h = i.box.offsetHeight || 24;
      i.ty = r.top + scrollY - (s ? s.off : 0) + r.height / 2 - i.h / 2;
      i.side = i.pref;
    }
    const place = () => {
      for (const side of ["l", "r"]) {
        const col = items.filter((i) => i.side === side).sort((a, b) => a.ty - b.ty);
        let last = -1e9;
        for (const i of col) { i.y = Math.max(i.ty, last + GAP); last = i.y + i.h; }
        for (let k = col.length - 2; k >= 0; k--) {
          const a = col[k], b = col[k + 1];
          a.y = Math.min(a.y, b.y - GAP - a.h);
          a.y = Math.max(a.y, a.ty - 60);
        }
      }
    };
    place();
    let moved = false;
    for (const i of items) if (Math.abs(i.y - i.ty) > 120) { i.side = i.side === "l" ? "r" : "l"; moved = true; }
    if (moved) place();
    for (const i of items) {
      i.box.style.width = `${NW}px`;
      i.box.style.left = `${i.side === "l" ? colL - MARKS - NW - 16 : colR + 16}px`;
      i.box.style.top = `${i.y}px`;
      i.box.classList.toggle("r", i.side === "r");
    }
    // 開いたとき：ノードは文書の縁から，少しずつずれて脇へ飛び出す
    if (!entered) {
      entered = true;
      items.forEach((i, n) => { i.dx = -toward(i) * (90 + (n % 6) * 25); i.dy = 12 * ((n % 3) - 1); });
      kick();
    }
    draw();
  }

  // 線：枠の縁（文の高さ）からノードまで．文の上を横切らないよう，文の中には点だけ置く
  function draw() {
    if (!wide) return;
    for (const i of items) {
      const rs = i.st?.el.getClientRects();
      const r = rs?.length ? rs[rs.length - 1] : i.a.getBoundingClientRect(), sr = i.sec.getBoundingClientRect(), b = i.box.getBoundingClientRect();
      const y1 = r.top + r.height / 2, y2 = b.top + b.height / 2;
      const x1 = i.side === "l" ? sr.left : sr.right, x2 = i.side === "l" ? b.right : b.left;
      const mx = (x1 + x2) / 2;
      i.line.setAttribute("d", `M${x1},${y1} C${mx},${y1} ${mx},${y2} ${x2},${y2}`);
    }
  }

  // ばね：スクロールした分だけ枠を逆へずらし（その場に残る），ばねでノードの方へ戻す
  let lastY = scrollY, raf = 0, prev = 0, ticks = 0, wasMoving = false;
  // 漂いは，動きを減らす設定の人には出さない
  const REDUCED = matchMedia("(prefers-reduced-motion: reduce)").matches;
  // 硬さの見せ方：字体＝硬さが下がるほどポップな字体にする（動きは止める）／動き＝ばねと漂い／両方
  const MODES = { font: "字体", motion: "動き", both: "両方" };
  let mode = localStorage.getItem(`${(window.PLANNER || {}).storage || "srp"}-flow-mode`) || "font";
  const motion = () => mode !== "font" && !REDUCED;
  let IDLE = motion();
  const setMode = (m) => {
    mode = MODES[m] ? m : "font";
    localStorage.setItem(`${(window.PLANNER || {}).storage || "srp"}-flow-mode`, mode);
    document.body.classList.toggle("flow-font", mode !== "motion");
    IDLE = motion();
    for (const b of bar.querySelectorAll("button")) b.classList.toggle("on", b.dataset.m === mode);
    if (!IDLE) { for (const st of sents) { st.rel = st.v = 0; st.el.style.top = ""; } for (const sc of secs) { sc.off = sc.v = 0; sc.el.style.transform = ""; } }
    kick();
  };
  const bar = document.createElement("div");
  bar.id = "flowmode";
  bar.innerHTML = `<span>硬さの見せ方</span>` + Object.entries(MODES).map(([k, v]) => `<button type="button" data-m="${k}">${v}</button>`).join("");
  bar.addEventListener("click", (e) => { const b = e.target.closest("button"); if (b) setMode(b.dataset.m); });
  document.body.append(bar);
  // 裏のタブで読み込まれると（アプリの再起動で自動で読み直すときなど）幅を測り損ねるので，前に出たときに置き直す
  document.addEventListener("visibilitychange", () => { if (!document.hidden) layout(); kick(); });
  function frame(t) {
    const dt = Math.min(0.033, prev ? (t - prev) / 1000 : 0.016);
    prev = t;
    let moving = false;
    for (const s of secs) {
      const before = s.v;
      if (spring(s, "off", "v", s.tg, s.k, ZETA, dt, 0.4)) moving = true;
      s.a = (s.v - before) / dt;
    }
    // 枠どうしを重ねない（間を 4px までは詰めてよい）
    for (let k = 1; k < secs.length; k++) secs[k].off = Math.max(secs[k].off, secs[k - 1].off - 8);
    for (let k = secs.length - 2; k >= 0; k--) secs[k].off = Math.min(secs[k].off, secs[k + 1].off + 8);
    for (const s of secs) s.el.style.transform = s.off ? `translateY(${s.off.toFixed(1)}px)` : "";
    for (const st of sents) {
      // 縦：節の加速に慣性で遅れる（重り）．横：指したり引いたりしたときの寄り
      const c = 2 * Math.sqrt(st.k) * SZETA;
      st.v += (-st.k * (st.rel - st.ty) - c * st.v - (st.sec ? st.sec.a : 0) * GAIN) * dt;
      st.rel += st.v * dt;
      if (Math.abs(st.rel) > SREL) { st.rel = Math.sign(st.rel) * SREL; st.v *= 0.5; }
      if (Math.abs(st.rel - st.ty) < 0.3 && Math.abs(st.v) < 4 && !(st.sec && st.sec.off)) { st.rel = st.ty; st.v = 0; } else moving = true;
      if (spring(st, "x", "vx", st.tx, st.k * 0.6, 0.45, dt, 0.2)) moving = true;
      st.el.style.top = st.rel ? `${st.rel.toFixed(1)}px` : "";
      st.el.style.left = st.x ? `${st.x.toFixed(1)}px` : "";
    }
    for (const i of items) {
      if (!i.drag) {
        if (spring(i, "dx", "vx", i.tdx, i.k, 0.5, dt)) moving = true;
        if (spring(i, "dy", "vy", i.tdy, i.k, 0.5, dt)) moving = true;
      } else moving = true;
      // 漂い：ゆっくりした2つの波を重ねる．掴んでいる間は止める
      const w = IDLE && !i.drag ? t / 1000 : 0;
      const ox = w ? Math.sin(w * i.fq * 0.7 + i.ph) * i.amp * 0.6 : 0, oy = w ? Math.sin(w * i.fq + i.ph * 1.3) * i.amp : 0;
      const X = i.dx + ox, Y = i.dy + oy;
      i.box.style.transform = X || Y ? `translate(${X.toFixed(1)}px, ${Y.toFixed(1)}px)` : "";
    }
    draw();
    // コメントの印（ピン・番号）を置き直してもらう（揺れが収まるまで）
    if (moving || wasMoving) { if (++ticks % 6 === 0 || !moving) dispatchEvent(new Event("resize")); }
    wasMoving = moving;
    if (moving || (IDLE && wide && !document.hidden)) raf = requestAnimationFrame(frame); else { raf = 0; prev = 0; }
  }
  const kick = () => { if (!raf) raf = requestAnimationFrame(frame); };

  addEventListener("scroll", () => {
    const d = scrollY - lastY;
    lastY = scrollY;
    if (wide && d && motion()) {
      for (const s of secs) s.off = Math.max(-MAXOFF, Math.min(MAXOFF, s.off + d));
      // ノードも，速くスクロールするとわずかに引きずられる（行き過ぎて戻る）
      for (const i of items) if (!i.drag) i.vy += clamp(-d, 60) * 6;
    }
    draw();
    kick();
  }, { passive: true });
  let rt = 0;
  addEventListener("resize", (e) => { if (!e.isTrusted) return; clearTimeout(rt); rt = setTimeout(layout, 80); });
  addEventListener("pageshow", layout);  // 戻る・進むで戻ってきたとき
  new ResizeObserver(() => { clearTimeout(rt); rt = setTimeout(layout, 80); }).observe(main);  // 本文の幅が変わったら（幅 0 で測ったあとも）
  setMode(mode);
  layout();
  addEventListener("load", layout);
  document.fonts?.ready.then(layout);
  window.__flow = { items, secs, sents, layout };
})();
