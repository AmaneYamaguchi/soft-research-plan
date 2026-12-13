// 文書の中のノードの印（脇の札，文の中の点，ノードの名前のリンク）を押すと，その場でノードの札を開く
(() => {
  let plan = null, box = null, anchor = null;
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
  const load = () => plan ? Promise.resolve(plan) : fetch("/api/plan", { cache: "no-store" }).then((r) => r.json()).then((p) => (plan = p));
  const nodeOf = (id) => plan?.nodes.find((n) => n.id === id);
  function close() { if (box) box.remove(); box = null; anchor = null; }
  function place() {
    if (!box || !anchor) return;
    const narrow = innerWidth <= 760;
    box.classList.toggle("narrow", narrow);
    if (narrow) { box.style.left = box.style.top = ""; return; }
    const r = anchor.getBoundingClientRect(), w = box.offsetWidth, h = box.offsetHeight;
    let left = r.left + r.width / 2 - w / 2, top = r.bottom + 8;
    if (top + h > innerHeight - 8) top = Math.max(8, r.top - h - 8);
    left = Math.max(8, Math.min(innerWidth - w - 8, left));
    box.style.left = `${left}px`; box.style.top = `${top}px`;
  }
  function show(id, el) {
    const n = nodeOf(id);
    if (!n) { location.href = `/plan#${id}`; return; }
    if (!box) { box = document.createElement("div"); box.className = "npop"; document.body.append(box); }
    anchor = el || anchor;
    const title = (x) => nodeOf(x)?.title || x;
    const out = plan.edges.filter((e) => e.from === id), inn = plan.edges.filter((e) => e.to === id);
    const rel = (e, other, dir) => `<li>${dir}<b>${esc(e.rel)}</b>（${esc(e.hardness)}）<a data-go="${esc(other)}">${esc(title(other))}</a></li>`;
    const src = n.source ? `<a href="/doc/${encodeURI(n.source.split("#")[0])}">${esc(n.source)}</a>` : "";
    const groups = (n.groups || []).map((g) => esc((plan.groups || []).find((x) => x.id === g)?.name || g)).join("，");
    box.style.setProperty("--kc", n.color || (plan.colors || {})[n.kind] || "#777");
    box.innerHTML = `<button class="close" title="閉じる" aria-label="閉じる">−</button>
      <h2>${esc(n.title)}</h2>
      <div class="meta">${esc(n.kind)}・硬さ：${esc(n.hardness)}・${esc(n.by)} ${esc(n.date)}${src ? `<br>出どころ：${src}` : ""}${groups ? `<br>まとまり：${groups}` : ""}</div>
      ${n.html}
      ${n.refs.length ? `<p class="meta">文献：${n.refs.map((r) => `<a href="/ref/${encodeURIComponent(r)}">${esc(r)}</a>`).join("，")}</p>` : ""}
      ${out.length || inn.length ? `<h3>関係</h3><ul class="rels">${out.map((e) => rel(e, e.to, "→ ")).join("")}${inn.map((e) => rel(e, e.from, "← ")).join("")}</ul>` : ""}
      <p class="meta"><a href="/plan#${esc(n.id)}">グラフで見る</a></p>`;
    box.scrollTop = 0;
    place();
  }
  document.addEventListener("click", (e) => {
    if (box && box.contains(e.target)) {
      if (e.target.closest(".close")) { close(); return; }
      const go = e.target.closest("[data-go]");
      if (go) { e.preventDefault(); show(go.dataset.go); }
      return;
    }
    const a = e.target.closest("a.nref, a.fdot");
    if (!a || e.metaKey || e.ctrlKey || e.shiftKey || e.button !== 0) { if (box) close(); return; }
    const id = a.dataset.node || a.closest("[data-node]")?.dataset.node;
    if (!id) return;
    e.preventDefault();
    load().then(() => show(id, a)).catch(() => { location.href = a.href; });
  });
  addEventListener("keydown", (e) => { if (e.key === "Escape") close(); });
  addEventListener("resize", place);
  addEventListener("scroll", place, { passive: true });
})();
