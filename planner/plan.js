// 柔らかい研究計画のグラフ．docs/plan/nodes/*.md を /api/plan から読み，物理的な力で動かし続ける．
//
// 柔らかさを物理として描く：
// - ノードの硬さ＝重さと漂い方．ネタは軽くいつも漂い，確定は重くほとんど動かない（ストーリーの錨）
// - 関係の硬さ＝ばねの強さ．確定の関係は強く引き合い，仮の関係はゆるい
// - 種類は弱い引力（問題意識が左，観察が右のゆるい流れ）．列には縛らない
// - 引けば周りもつられて動き，離すとまた落ち着き直す．ダブルクリックでその場に留める（もう一度で外す）

const HARD = ["ネタ", "仮", "検討中", "確定"];
// 種類（kind）・色・横の列は planner.yaml の kinds（server が window.PLANNER に入れる）
const CFG = window.PLANNER || {};
const KINDS = (CFG.kinds || []).map((k) => k.name);
// 横の流れ：研究計画（overview）の節の順（1 RQ，2 重要性，3 先行研究，4 提案手法，5 有効性，6 実証方法）．
// 研究計画に出てくるノードはその節の列へ，出てこないノードは種類から近い列へ，弱く引かれる
const COLUMN = Object.fromEntries((CFG.kinds || []).map((k) => [k.name, k.column ?? 3.5]));
let TX = {}, TY = {}, RING = new Set(), RINGP = null;  // ノードごとの目安の位置（道筋から決める）．RING は環に並べたノード（強く引く）
function targets() {
  TX = {}; TY = {};
  const bySec = {};
  for (const p of plan.path || []) (bySec[p.index] ||= []).push(p.id);
  const onPath = new Set((plan.path || []).map((p) => p.id));
  for (const [sec, ids] of Object.entries(bySec)) ids.forEach((id, k) => { TX[id] = Number(sec) * COLW; TY[id] = (k - (ids.length - 1) / 2) * (H + 60); });
  // 道筋にないノードは，つながっている先（の目安）の近くへ．つながりがなければ種類の列へ（サーベイのノードが増えて一つの列に積み上がるため）
  const nb = {};
  for (const e of plan.edges) { (nb[e.from] ||= []).push(e.to); (nb[e.to] ||= []).push(e.from); }
  for (let pass = 0; pass < 3; pass++) {
    for (const n of plan.nodes) {
      if (onPath.has(n.id)) continue;
      const ks = (nb[n.id] || []).filter((k) => TX[k] !== undefined && k !== n.id);
      if (!ks.length) continue;
      TX[n.id] = ks.reduce((t, k) => t + TX[k], 0) / ks.length;
      TY[n.id] = ks.reduce((t, k) => t + (TY[k] ?? 0), 0) / ks.length;
    }
  }
  for (const n of plan.nodes) if (TX[n.id] === undefined) TX[n.id] = (COLUMN[n.kind] ?? 3.5) * COLW;
  // 道筋にないノードは，節の列のあいだの列に，縦に間をあけて並べる（重ならないように）
  const lanes = {};
  for (const n of plan.nodes) {
    if (onPath.has(n.id)) continue;
    const lane = Math.min(6, Math.max(0, Math.floor(TX[n.id] / COLW)));
    (lanes[lane] ||= []).push(n.id);
  }
  // 多い列（6つより多い）は2列にして，縦に長く積み上がらないようにする
  for (const [lane, ids] of Object.entries(lanes)) {
    ids.sort((a, b) => (TY[a] ?? 0) - (TY[b] ?? 0));
    const cols = ids.length > 6 ? 2 : 1, rows = Math.ceil(ids.length / cols);
    ids.forEach((id, k) => {
      const c = cols === 1 ? 0 : (k % 2 ? 0.5 : -0.5), r = cols === 1 ? k : Math.floor(k / 2);
      TX[id] = (Number(lane) + 0.5) * COLW + c * (W + 50); TY[id] = (r - (rows - 1) / 2) * (H + 40);
    });
  }
  ring();
}
// 環状の並べ方（ビューの layout: ring）
// 出したノードを楕円に並べ，小さく出した外のノードはつながる先の向きで外側に置く
function ring() {
  RING = new Set(); RINGP = null;
  if (curView().layout !== "ring") return;
  const main = plan.nodes.filter((n) => !n.small && !n.group), out = plan.nodes.filter((n) => n.small && !n.group);
  if (main.length < 3) return;
  // 並び：種類ごとにまとめ，その中はつながりの多い順に，前のノードとつながるものを先に
  const nb = {};
  for (const e of plan.edges) { (nb[e.from] ||= new Set()).add(e.to); (nb[e.to] ||= new Set()).add(e.from); }
  const byKind = {};
  for (const n of main) (byKind[n.kind] ||= []).push(n);
  const order = [];
  for (const k of Object.keys(byKind).sort((a, b) => (COLUMN[a] ?? 3.5) - (COLUMN[b] ?? 3.5))) {
    const left = byKind[k].sort((a, b) => (nb[b.id]?.size || 0) - (nb[a.id]?.size || 0));
    while (left.length) {
      const prev = order[order.length - 1];
      const i = Math.max(0, left.findIndex((n) => prev && nb[prev.id]?.has(n.id)));
      order.push(left.splice(i, 1)[0]);
    }
  }
  const m = order.length, rx = Math.max(320, m * 1.1 * (W + 40) / (2 * Math.PI)), ry = Math.max(220, m * 1.1 * (H + 40) / (2 * Math.PI));
  const ang = {};
  const hw = H + 30;  // 輪の半分の幅（ノードの中心が動ける幅）
  RINGP = { rx, ry, m, hw, idx: Object.fromEntries(order.map((n, k) => [n.id, k])) };
  order.forEach((n, k) => {
    const a = -Math.PI / 2 + 2 * Math.PI * k / m;
    ang[n.id] = a; TX[n.id] = rx * Math.cos(a); TY[n.id] = ry * Math.sin(a); RING.add(n.id);
  });
  for (const n of out) {
    const ks = [...(nb[n.id] || [])].filter((k) => ang[k] !== undefined);
    if (!ks.length) continue;
    const a = Math.atan2(ks.reduce((t, k) => t + Math.sin(ang[k]), 0), ks.reduce((t, k) => t + Math.cos(ang[k]), 0));
    TX[n.id] = (rx + hw + W * 0.7 + 60) * Math.cos(a); TY[n.id] = (ry + hw + H + 70) * Math.sin(a); RING.add(n.id);
  }
}
const COLOR = Object.fromEntries((CFG.kinds || []).map((k) => [k.name, k.color]));
const MASS = { ネタ: 1, 仮: 2, 検討中: 4, 確定: 8 };            // 重いほど押されても動かない
// 居場所：ノードは自分の居場所へ引かれ，居場所もゆっくりノードを追う．硬いほど強く引かれ，居場所はゆっくりしか動かない
const HOLD = { ネタ: 0, 仮: 0.004, 検討中: 0.04, 確定: 0.35 };
const FOLLOW = { ネタ: 1, 仮: 0.02, 検討中: 0.004, 確定: 0.0008 };
const DAMP = { ネタ: 0.88, 仮: 0.86, 検討中: 0.8, 確定: 0.6 };     // 重いものほど揺れがすぐ収まる
const DRIFT = { ネタ: 0.8, 仮: 0.5, 検討中: 0.15, 確定: 0 };      // 漂う力の大きさ
const SPRING = { ネタ: 0.0025, 仮: 0.005, 検討中: 0.01, 確定: 0.02 };  // 関係のばね
const W = 200, H = 70, PAD = 24, COLW = 760, REST = 250, SP = CFG.storage || "srp", PIN_KEY = `${SP}-plan-pins`;
// localStorage の名前は planner.yaml の storage_prefix で分ける．頭の付いていない古い名前があれば引き継ぐ
for (const k of Object.keys(localStorage)) if (/^plan-(pins|seen)(:|$)/.test(k) && localStorage.getItem(`${SP}-${k}`) === null) localStorage.setItem(`${SP}-${k}`, localStorage.getItem(k));
const GW = 330, GH = 130;  // 畳んだまとまりの箱は大きく
const sz = (n) => (n?.group ? [GW, GH] : [W, H]);

const svg = document.getElementById("graph"), view = document.getElementById("view");
const gEdges = document.getElementById("edges"), gNodes = document.getElementById("nodes");
const detail = document.getElementById("detail");
const NS = "http://www.w3.org/2000/svg";
const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]);

let plan = { nodes: [], edges: [] }, last = "", selected = null, running = true;
// ビュー（視点）：docs/plan/views/*.yaml．ビューごとに並べ直し，留めた位置もビューごとに覚える
// 開くビュー：URL の ?view= ，なければ最後に見ていたビュー（論文のページから戻ったときも同じビューに）
const VIEW_KEY = `${SP}-plan-view`;
// 埋め込み（?embed=1）：まとまりの欄の中に小さく出すときの姿．道具の帯や欄を出さず，最後に見たビューも覚えない
const EMBED = new URLSearchParams(location.search).has("embed");
if (EMBED) document.body.classList.add("embed");
let raw = { nodes: [], edges: [] }, viewId = new URLSearchParams(location.search).get("view") || localStorage.getItem(VIEW_KEY) || "";
const pinKey = () => (!viewId || viewId === "all" ? PIN_KEY : `${PIN_KEY}:${viewId}`);
const savePins = () => localStorage.setItem(pinKey(), JSON.stringify(pins));
let pins = {};
// 新しいノード・変わったノードを緑で示す．
// この端末で最後に開いたときより後にファイルが直されたノードが緑．開くと消える．
// 初めてこの画面を開いた端末では，いちばん新しい直しから FRESH_FIRST 秒以内のもの（最後のひとまとまりの直し）だけを緑にする
const SEEN_KEY = `${SP}-plan-seen`, FRESH_FIRST = 3600;
let seen = JSON.parse(localStorage.getItem(SEEN_KEY) || "null");
const isFresh = (n) => seen && n.mtime > (seen[n.id] ?? 0);
function markSeen(ids) {
  for (const id of ids) { const n = nodeOf(id); if (n) seen[id] = n.mtime; }
  localStorage.setItem(SEEN_KEY, JSON.stringify(seen));
}
function initSeen() {
  if (seen) return;
  const cut = Math.max(0, ...plan.nodes.map((n) => n.mtime)) - FRESH_FIRST;
  seen = Object.fromEntries(plan.nodes.filter((n) => n.mtime <= cut).map((n) => [n.id, n.mtime]));
  localStorage.setItem(SEEN_KEY, JSON.stringify(seen));
}
const when = (t) => { const d = new Date(t * 1000), p = (x) => String(x).padStart(2, "0"); return `${d.getMonth() + 1}-${p(d.getDate())} ${p(d.getHours())}:${p(d.getMinutes())}`; };
const hidden = { hard: new Set(), kind: new Set() };
const cam = { x: 40, y: 70, k: 0.8 };
let S = {};  // ノードの物理の状態（今のビューのもの）
const SV = {};  // ビューごとの S：id → {x, y, vx, vy, el, phase}
let E = [];    // 描いている関係：{e, el, path, text}

const shown = (n) => n && !hidden.hard.has(n.hardness) && !hidden.kind.has(n.kind);
const nodeOf = (id) => plan.nodes.find((n) => n.id === id);
const setView = () => view.setAttribute("transform", `translate(${cam.x},${cam.y}) scale(${cam.k})`);

// ── 物理：1こま進める
function step(t, warm = false) {
  const ns = plan.nodes.filter(shown);
  const F = {};
  for (const n of ns) F[n.id] = { x: 0, y: 0 };
  // 押し合い（近いほど強い）．x で並べ，横に届かない相手からは打ち切る（ノードが多くても重くならないように）
  ns.sort((p, q) => S[p.id].x - S[q.id].x);
  const RX = 260 * W / H;
  for (let i = 0; i < ns.length; i++) for (let j = i + 1; j < ns.length; j++) {
    const a = S[ns[i].id], b = S[ns[j].id];
    let dx = b.x - a.x, dy = b.y - a.y;
    if (dx > RX) break;
    // 箱は横長なので，横の距離を縮めて測る
    const d2 = (dx * H / W) ** 2 + dy * dy + 1;
    if (d2 > 260 * 260) continue;  // 遠いノードとは押し合わない（合計が列への引力に勝って流れが崩れるため）
    const f = Math.min(4, 9000 / d2);
    const d = Math.sqrt(dx * dx + dy * dy) || 1;
    dx /= d; dy /= d;
    F[ns[i].id].x -= dx * f; F[ns[i].id].y -= dy * f;
    F[ns[j].id].x += dx * f; F[ns[j].id].y += dy * f;
  }
  // 関係のばね
  for (const { e } of E) {
    const a = S[e.from], b = S[e.to];
    if (!F[e.from] || !F[e.to]) continue;
    const dx = b.x - a.x, dy = b.y - a.y, d = Math.sqrt(dx * dx + dy * dy) || 1;
    const f = (SPRING[e.hardness] ?? SPRING.仮) * Math.max(-200, Math.min(200, d - REST));  // 遠い関係が流れを崩さないよう上限
    const k = RINGP ? 0.6 : 4;  // 環のときは関係で環が崩れないよう弱める
    F[e.from].x += dx / d * f * k; F[e.from].y += dy / d * f * k;
    F[e.to].x -= dx / d * f * k; F[e.to].y -= dy / d * f * k;
  }
  // まとまり：同じまとまりのノードを，その重心へゆるく寄せる
  if (grpOn() && !RINGP) for (const g of plan.groups || []) {
    const ms = ns.filter((n) => (n.groups || []).includes(g.id));
    if (ms.length < 2) continue;
    const cx = ms.reduce((a, n) => a + S[n.id].x, 0) / ms.length, cy = ms.reduce((a, n) => a + S[n.id].y, 0) / ms.length;
    for (const n of ms) { F[n.id].x += (cx - S[n.id].x) * 0.004; F[n.id].y += (cy - S[n.id].y) * 0.02; }
  }
  const sp = RINGP ? [] : (plan.path || []).map((p) => p.id).filter((id) => F[id]);
  for (let k = 0; k + 1 < sp.length; k++) {
    const a = S[sp[k]], b = S[sp[k + 1]];
    const dx = b.x - a.x, dy = b.y - a.y, d = Math.sqrt(dx * dx + dy * dy) || 1, f = 0.02 * Math.max(-200, Math.min(200, d - REST));
    F[sp[k]].x += dx / d * f; F[sp[k]].y += dy / d * f; F[sp[k + 1]].x -= dx / d * f; F[sp[k + 1]].y -= dy / d * f;
  }
  for (const n of ns) {
    const s = S[n.id], f = F[n.id];
    // 種類のゆるい流れと，真ん中へのゆるい引力
    if (RINGP && RINGP.idx[n.id] !== undefined) {
      // 環のノード：輪（帯）の中では自由に動き，押し合いで間隔を保つ．帯から出たら戻す．順番はゆるく保つ
      const { rx, ry, hw } = RINGP, len = Math.hypot(s.x, s.y) || 1, r = Math.hypot(s.x / rx, s.y / ry) || 1;
      const off = (r - 1) * len / r, ux = s.x / len, uy = s.y / len;
      if (Math.abs(off) > hw) { const g = (Math.abs(off) - hw) * Math.sign(off) * 0.15; f.x -= ux * g; f.y -= uy * g; }
      f.x += (TX[n.id] - s.x) * 0.004; f.y += (TY[n.id] - s.y) * 0.004;
    } else {
    f.x += (TX[n.id] - s.x) * (RING.has(n.id) ? 0.12 : 0.05);
    f.y += ((TY[n.id] ?? 0) - s.y) * (RING.has(n.id) ? 0.12 : TY[n.id] !== undefined ? 0.006 : 0.0015);
    }
    // 漂い：ノードごとにずらした，ゆっくりした揺れ
    const dr = DRIFT[n.hardness] ?? 0.3;
    f.x += dr * Math.sin(t * 0.00031 + s.phase) + dr * 0.6 * Math.sin(t * 0.00077 + s.phase * 2.3);
    f.y += dr * Math.cos(t * 0.00027 + s.phase * 1.7) + dr * 0.6 * Math.sin(t * 0.00061 + s.phase * 0.7);
    const fo = warm || drag?.id === n.id ? 1 : FOLLOW[n.hardness] ?? 0.02;
    s.ax += (s.x - s.ax) * fo; s.ay += (s.y - s.ay) * fo;
    const hold = HOLD[n.hardness] ?? 0;
    f.x += (s.ax - s.x) * hold * 10; f.y += (s.ay - s.y) * hold * 10;
    if (pins[n.id] || drag?.id === n.id || n.id === selected) { s.vx = s.vy = 0; continue; }  // 開いているノードは止める（読めるように）
    const m = MASS[n.hardness] ?? 2;
    const damp = DAMP[n.hardness] ?? 0.86;
    s.vx = (s.vx + f.x / m) * damp;
    s.vy = (s.vy + f.y / m) * damp;
    s.x += s.vx; s.y += s.vy;
  }
  // 箱が重なったら押し離す（軽い方がよけい動く．留めたもの・引いているものは動かさない）
  const OX = GW + 40 + 1;  // 箱の幅の半分どうしと間を足した最大．x がこれより離れれば重ならない
  for (let pass = 0; pass < 3; pass++) {
   ns.sort((p, q) => S[p.id].x - S[q.id].x);
   for (let i = 0; i < ns.length; i++) for (let j = i + 1; j < ns.length; j++) {
    const a = S[ns[i].id], b = S[ns[j].id];
    if (b.x - a.x > OX) break;
    const [wa, ha] = sz(ns[i]), [wb, hb] = sz(ns[j]);
    const ox = (wa + wb) / 2 + 40 - Math.abs(b.x - a.x), oy = (ha + hb) / 2 + 32 - Math.abs(b.y - a.y);  // 箱のあいだに間をあける
    if (ox <= 0 || oy <= 0) continue;
    const fixedA = pins[ns[i].id] || drag?.id === ns[i].id, fixedB = pins[ns[j].id] || drag?.id === ns[j].id;
    if (fixedA && fixedB) continue;
    const ia = fixedA ? 0 : 1 / (MASS[ns[i].hardness] ?? 2), ib = fixedB ? 0 : 1 / (MASS[ns[j].hardness] ?? 2);
    const share = 0.5 / (ia + ib);
    if (ox * H < oy * W) { const d = Math.sign(b.x - a.x) || 1; a.x -= d * ox * ia * share; b.x += d * ox * ib * share; }
    else { const d = Math.sign(b.y - a.y) || 1; a.y -= d * oy * ia * share; b.y += d * oy * ib * share; }
   }
  }
}

// ── 描く：形は読み込んだときに一度だけ作り，こまごとに位置だけ動かす
let firstBuild = true;
function build() {
  gEdges.textContent = ""; gNodes.textContent = ""; gGroups.textContent = "";  // まとまりの名前や色の直しもすぐ出す
  targets();
  E = [];
  const ids = new Set(plan.nodes.map((n) => n.id));
  plan.nodes.forEach((n, i) => {
    if (!S[n.id]) {
      // 新しいノードは，つながる先のそばか，種類の列から入る
      // 初めはその列の目安の位置から．あとで足されたノードは，つながる先のそばから入る
      const nb = !firstBuild && plan.edges.find((e) => (e.from === n.id && S[e.to]) || (e.to === n.id && S[e.from]));
      const at = nb ? S[nb.from === n.id ? nb.to : nb.from] : { x: TX[n.id] ?? 0, y: TY[n.id] ?? (i % 9 - 4) * 90 };
      S[n.id] = { x: at.x + (Math.random() - 0.5) * 80, y: at.y + (Math.random() - 0.5) * 80, vx: 0, vy: 0, phase: Math.random() * 100 };
      Object.assign(S[n.id], { ax: S[n.id].x, ay: S[n.id].y });
    }
    if (pins[n.id]) Object.assign(S[n.id], pins[n.id]);
    const g = document.createElementNS(NS, "g");
    g.dataset.id = n.id;
    // 描く枠（foreignObject）は箱より PAD だけ広くとる．緑の光や選んだときの縁が，四角い枠で切れて角ばって見えないように
    const [bw, bh] = sz(n);
    g.innerHTML = `<foreignObject x="${-PAD}" y="${-PAD}" width="${bw + 2 * PAD}" height="${bh + 2 * PAD}"><div xmlns="http://www.w3.org/1999/xhtml" class="pad" style="padding:${PAD}px"><div class="box" style="height:${bh}px;--kc:${n.color || (plan.colors || COLOR)[n.kind] || "#777"}">` +
      `${n.by === "Claude" ? '<span class="by">Claude</span>' : ""}<span class="pin" title="留めてある（ダブルクリックで外す）">📌</span>` +
      `<div class="kind">${esc(n.kind)}・${esc(n.hardness)}</div>${esc(n.title)}<span class="step"></span><span class="cm" hidden></span></div></div></foreignObject>`;
    S[n.id].el = g;
    gNodes.appendChild(g);
  });
  for (const id of Object.keys(S)) if (!ids.has(id)) delete S[id];
  firstBuild = false;
  ringPanel();
  for (const e of plan.edges) {
    const g = document.createElementNS(NS, "g");
    g.innerHTML = `<path marker-end="url(#arrow)"/><text text-anchor="middle">${esc(e.rel)}</text>`;
    gEdges.appendChild(g);
    E.push({ e, el: g, path: g.firstChild, text: g.lastChild });
  }
  restyle();
}

const storyline = document.getElementById("storyline");
const gGroups = document.getElementById("groups"), grpBox = document.getElementById("grp");
const grpOn = () => grpBox.checked;
grpBox.addEventListener("change", () => { gGroups.style.display = grpOn() ? "" : "none"; });
// まとまりの囲み：メンバーの箱の角の凸包を，太い丸い縁で描く
function hull(pts) {
  pts.sort((a, b) => a[0] - b[0] || a[1] - b[1]);
  const cross = (o, a, b) => (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0]);
  const lo = [], up = [];
  for (const p of pts) { while (lo.length >= 2 && cross(lo[lo.length - 2], lo[lo.length - 1], p) <= 0) lo.pop(); lo.push(p); }
  for (const p of pts.slice().reverse()) { while (up.length >= 2 && cross(up[up.length - 2], up[up.length - 1], p) <= 0) up.pop(); up.push(p); }
  return lo.slice(0, -1).concat(up.slice(0, -1));
}
function drawGroups() {
  const gs = plan.groups || [];
  if (gGroups.childElementCount !== gs.length) {
    gGroups.innerHTML = gs.map((g) => `<g class="grp" style="--gc:${esc(g.color)}"><title>${esc(g.name)}：${esc(g.note)}</title><path/><text>${esc(g.name)}</text></g>`).join("");
  }
  gs.forEach((g, i) => {
    const el = gGroups.children[i];
    const v = curView(), skip = (v.fold || []).includes(g.id) || (!RINGP && (v.focus || []).includes(g.id));  // 畳んだもの・見ているまとまり自身は囲まない（環のときは輪で囲む）
    const ms = skip ? [] : plan.nodes.filter((n) => shown(n) && (n.groups || []).includes(g.id) && S[n.id]);
    el.style.display = ms.length ? "" : "none";
    if (!ms.length) return;
    if (RINGP && ringBand(g, el, ms)) return;
    el.querySelector("path").classList.remove("band"); el.querySelector("path").style.strokeWidth = "";
    const m = 14, pts = [];
    for (const n of ms) { const s = S[n.id]; for (const dx of [-1, 1]) for (const dy of [-1, 1]) pts.push([s.x + dx * (W / 2 + m), s.y + dy * (H / 2 + m)]); }
    const h = hull(pts);
    el.querySelector("path").setAttribute("d", "M" + h.map((p) => p.join(",")).join(" L") + " Z");
    const top = h.reduce((a, p) => (p[1] < a[1] ? p : a), h[0]);
    const t = el.querySelector("text");
    t.setAttribute("x", top[0]); t.setAttribute("y", top[1] - 20);
  });
}
// 環状のビューの囲い：楕円に沿った輪（帯）にする．見ているまとまりは一周，ほかのまとまりは環の上で続く所ごとの弧
function ringBand(g, el, ms) {
  const { rx, ry, m, idx } = RINGP;
  const ks = ms.map((n) => idx[n.id]).filter((k) => k !== undefined).sort((a, b) => a - b);
  if (!ks.length) return false;
  const focus = (curView().focus || []).includes(g.id);
  const sc = focus ? 1 : 1 - 0.3 * (1 + (plan.groups || []).filter((x) => !(curView().focus || []).includes(x.id)).findIndex((x) => x.id === g.id));
  const at = (a) => [rx * sc * Math.cos(a), ry * sc * Math.sin(a)];
  const step = 2 * Math.PI / m, a0 = -Math.PI / 2;
  const arc = (from, to) => { const n = Math.max(2, Math.ceil((to - from) / 0.05)); return Array.from({ length: n + 1 }, (_, i) => at(from + (to - from) * i / n)); };
  let d = "";
  if (focus || ks.length === m) {
    const pts = arc(0, 2 * Math.PI);
    d = "M" + pts.map((p) => p.join(",")).join(" L") + " Z";
  } else {
    // 続いている番号をまとめる（環なので最後と最初もつなぐ）
    const runs = [];
    for (const k of ks) { const r = runs[runs.length - 1]; if (r && k === r[1] + 1) r[1] = k; else runs.push([k, k]); }
    if (runs.length > 1 && runs[0][0] === 0 && runs[runs.length - 1][1] === m - 1) { const last = runs.pop(); runs[0] = [last[0] - m, runs[0][1]]; }
    for (const [i, j] of runs) d += "M" + arc(a0 + (i - 0.45) * step, a0 + (j + 0.45) * step).map((p) => p.join(",")).join(" L") + " ";
    const [i, j] = runs.reduce((a, r) => (r[1] - r[0] > a[1] - a[0] ? r : a));
    var mid = a0 + (i + j) / 2 * step;  // 名前は一番長い弧の真ん中に
  }
  const path = el.querySelector("path");
  path.setAttribute("d", d); path.classList.add("band");
  path.style.strokeWidth = focus ? `${2 * RINGP.hw + H + 50}px` : "36px";
  const t = el.querySelector("text"), [tx, ty] = at(mid ?? a0);
  t.setAttribute("x", focus ? 0 : tx * 0.86); t.setAttribute("y", focus ? 0 : ty * 0.86);
  t.style.display = focus ? "none" : "";  // 見ているまとまりの名前は，輪の中央の窓に出す
  return true;
}
// 環のビューの中央の窓：まとまりの名前，中心的な主張，そのほかの情報（説明，ノードの一覧）をスクロールできる窓に出す
const gCenter = document.createElementNS(NS, "g");
gCenter.id = "ringcenter";
view.insertBefore(gCenter, gNodes);
function ringPanel() {
  gCenter.textContent = "";
  const v = curView(), g = (v.focus || []).length === 1 ? (plan.groups || []).find((x) => x.id === v.focus[0]) : null;
  if (!RINGP || !g) return;
  const ix = RINGP.rx - RINGP.hw - W / 2 - 30, iy = RINGP.ry - RINGP.hw - H / 2 - 30;
  const w = Math.max(320, Math.min(900, ix * 1.6)), h = Math.max(220, iy * 1.5);
  const ms = plan.nodes.filter((n) => !n.small && (n.groups || []).includes(g.id));
  const core = new Set(g.core || []);
  const li = (n) => `<li><a data-go="${esc(n.id)}">${esc(n.title)}</a></li>`;
  const coreN = ms.filter((n) => core.has(n.id)), rest = ms.filter((n) => !core.has(n.id));
  const fo = document.createElementNS(NS, "foreignObject");
  fo.setAttribute("x", -w / 2); fo.setAttribute("y", -h / 2); fo.setAttribute("width", w); fo.setAttribute("height", h);
  fo.innerHTML = `<div xmlns="http://www.w3.org/1999/xhtml" class="rc" style="--gc:${esc(g.color)}">
    <div class="rc-name"><span>まとまり</span>${esc(g.name)}</div>
    <div class="rc-scroll">
      ${g.claim ? `<div class="rc-claim">${esc(g.claim)}</div>` : ""}
      ${g.note ? `<p class="rc-note">${esc(g.note)}</p>` : ""}
      ${coreN.length ? `<div class="rc-h">主張と強く関係するノード（${coreN.length}）</div><ul>${coreN.map(li).join("")}</ul>` : ""}
      ${rest.length ? `<div class="rc-h">${coreN.length ? "そのほかの" : ""}ノード（${rest.length}）</div><ul>${rest.map(li).join("")}</ul>` : ""}
    </div></div>`;
  gCenter.appendChild(fo);
  const sc = fo.querySelector(".rc-scroll");
  // 窓の中では，ホイールは窓をめくるだけ．端まで来ても，グラフの拡大縮小や全体へ戻る操作には回さない．押すとノードを開く
  sc.addEventListener("wheel", (ev) => {
    ev.stopPropagation();
    const down = ev.deltaY > 0, can = down ? sc.scrollTop + sc.clientHeight < sc.scrollHeight - 1 : sc.scrollTop > 0;
    if (!can) ev.preventDefault();
  }, { passive: false });
  sc.addEventListener("pointerdown", (ev) => ev.stopPropagation());
  sc.addEventListener("click", (ev) => { const a = ev.target.closest("[data-go]"); if (a && nodeOf(a.dataset.go) && !EMBED) { select(a.dataset.go); center(a.dataset.go); } });
}
function restyle() {
  const order = Object.fromEntries((plan.path || []).map((p, i) => [p.id, i + 1]));
  const near = new Set();
  if (selected) for (const e of plan.edges) if (e.from === selected || e.to === selected) near.add(e.from).add(e.to);
  for (const n of plan.nodes) {
    const el = S[n.id].el;
    el.querySelector(".step").textContent = order[n.id] || "";
    const cm = el.querySelector(".cm"), c = commentCount[n.id] || 0;
    cm.hidden = !c; cm.textContent = `💬${c}`;
    el.setAttribute("class", `node h-${n.hardness}` + (pins[n.id] ? " pinned" : "") + (isFresh(n) ? " fresh" : "") + (order[n.id] ? " onpath" : "") + (n.small ? " small" : "") + (n.group ? " groupbox" : "") +
      (n.id === selected ? " selected" : selected && !near.has(n.id) ? " dim" : ""));
    el.style.display = shown(n) ? "" : "none";
  }
  const fresh = plan.nodes.filter(isFresh);
  freshBtn.hidden = seenAll.hidden = !fresh.length;
  freshBtn.textContent = `更新 ${fresh.length}`;
  for (const { e, el } of E) {
    const vis = shown(nodeOf(e.from)) && shown(nodeOf(e.to));
    el.setAttribute("class", `edge h-${e.hardness}` + (selected ? (e.from === selected || e.to === selected ? " hl" : " dim") : ""));
    el.style.display = vis ? "" : "none";
  }
}

function storyIds() { return (plan.path || []).map((p) => p.id).filter((id) => S[id] && shown(nodeOf(id))); }
function drawStory() {
  const ids = storyIds();
  if (ids.length < 2) { storyline.textContent = ""; return; }
  const pts = ids.map((id) => [S[id].x, S[id].y]);
  if (!storyline.firstChild) storyline.innerHTML = `<path class="band"/><path class="arrow" marker-end="url(#sarrow)"/>`;
  const d = "M" + pts.map((q) => q.join(",")).join(" L");
  storyline.firstChild.setAttribute("d", d);
  storyline.lastChild.setAttribute("d", d);
}

function draw() {
  placeDetail();
  if (document.body.classList.contains("story")) drawStory();
  if (grpOn()) drawGroups();
  for (const n of plan.nodes) { const s = S[n.id], [w, h] = sz(n); s.el.setAttribute("transform", `translate(${s.x - w / 2},${s.y - h / 2})`); }
  const clip = (x0, y0, x1, y1, id) => {  // (x1,y1) の箱（id）の縁で止める
    const dx = x1 - x0, dy = y1 - y0, [w, h] = sz(nodeOf(id));
    const k = Math.min(Math.abs((w / 2 + 4) / (dx || 1e-9)), Math.abs((h / 2 + 4) / (dy || 1e-9)));
    return [x1 - dx * k, y1 - dy * k];
  };
  for (const { e, path, text } of E) {
    const a = S[e.from], b = S[e.to];
    if (!a || !b) continue;
    const [sx, sy] = clip(b.x, b.y, a.x, a.y, e.from), [tx, ty] = clip(a.x, a.y, b.x, b.y, e.to);
    path.setAttribute("d", `M${sx},${sy} L${tx},${ty}`);
    text.setAttribute("x", (sx + tx) / 2); text.setAttribute("y", (sy + ty) / 2 - 3);
  }
}

// 触っている間（とその後しばらく）は毎こま，何もしていないときは3こまに1回だけ動かして描く（漂いはゆっくりなので見た目は変わらない）
let lastInput = 0, frame = 0;
for (const ev of ["pointerdown", "pointermove", "wheel", "keydown"]) addEventListener(ev, () => { lastInput = performance.now(); }, { passive: true, capture: true });
function loop(t) {
  const busy = drag || t - lastInput < 3000;
  if (busy || ++frame % 3 === 0) {
    if (running || drag) step(t);
    draw();
  }
  requestAnimationFrame(loop);
}

// ── 詳しく（右の欄）
function showDetail(id) {
  const n = nodeOf(id);
  if (!n) { detail.hidden = true; return; }
  const title = (x) => nodeOf(x)?.title || x;
  const out = plan.edges.filter((e) => e.from === id), inn = plan.edges.filter((e) => e.to === id);
  const rel = (e, other, dir) => `<li>${dir}<b>${esc(e.rel)}</b>（${esc(e.hardness)}）<a data-go="${esc(other)}">${esc(title(other))}</a></li>`;
  const src = n.source ? `<a href="/doc/${encodeURI(n.source.split("#")[0])}">${esc(n.source)}</a>` : "";
  detail.innerHTML = `<button class="close" title="閉じる" aria-label="閉じる">−</button>
    <section data-comment-key="${esc(n.id)}" data-comment-label="${esc(n.title)}">
      <h2>${esc(n.title)}</h2>
      ${inStory(n.id)}
      <div class="actions">${n.group ? (viewForGroup(n.group) ? `<button data-view="${esc(viewForGroup(n.group).id)}">このまとまりのビューを見る</button>` : "") : `<button data-comment="${esc(n.id)}">コメントを付ける</button>`}</div>
      <div class="meta">${esc(n.kind)}・硬さ：${esc(n.hardness)}・${esc(n.by)} ${esc(n.date)}<br>${esc(n.file)}（最後に直した日時 ${when(n.mtime)}）${src ? `<br>出どころ：${src}` : ""}${(n.groups || []).length ? `<br>まとまり：${n.groups.map((g) => esc((plan.groups || []).find((x) => x.id === g)?.name || g)).join("，")}` : ""}</div>
      ${n.error ? `<p class="error">${esc(n.error)}</p>` : ""}
      ${n.html}
      ${n.refs.length ? `<p class="meta">文献：${n.refs.map((r) => `<a href="/ref/${encodeURIComponent(r)}">${esc(r)}</a>`).join("，")}</p>` : ""}
      ${out.length || inn.length ? `<h3>関係</h3><ul class="rels">${out.map((e) => rel(e, e.to, "→ ")).join("")}${inn.map((e) => rel(e, e.from, "← ")).join("")}</ul>` : ""}
    </section>`;
  const opening = detail.hidden || detail.dataset.id !== id;
  detail.dataset.id = id;
  detail.style.setProperty("--kc", n.color || (plan.colors || COLOR)[n.kind] || "#777");
  detail.hidden = false;
  if (opening) {  // ノードを画面の真ん中へ寄せてから開く（欄が端で押し戻されず，ノードと真ん中がそろうように）
    const r = svg.getBoundingClientRect();
    cam.x = r.width / 2 - S[id].x * cam.k; cam.y = r.height / 2 - S[id].y * cam.k;
    setView();
  }
  placeDetail();
  if (opening) { detail.classList.remove("pop"); void detail.offsetWidth; detail.classList.add("pop"); }
}
// 詳しい欄を，選んだノードの上に重ねて置く（ノードが大きくなったように．画面の端と右下の Claude のボタンは避ける）
function placeDetail() {
  if (detail.hidden || !selected || !S[selected]) return;
  const s = S[selected], stage = detail.parentElement.getBoundingClientRect(), r = svg.getBoundingClientRect();
  const w = detail.offsetWidth, h = detail.offsetHeight;
  const nx = r.left - stage.left + s.x * cam.k + cam.x, ny = r.top - stage.top + s.y * cam.k + cam.y;  // ノードの真ん中（stage の中の位置）
  let left = nx - w / 2, top = ny - h / 2;  // 欄の真ん中をノードの真ん中に
  left = Math.max(8, Math.min(stage.width - w - 8, left));
  top = Math.max(r.top - stage.top + 8, Math.min(stage.height - h - 8, top));
  if (left + w > stage.width - 96 && top + h > stage.height - 96) top = Math.max(r.top - stage.top + 8, stage.height - h - 96);  // 右下の Claude のボタン
  detail.style.left = `${left}px`; detail.style.top = `${top}px`;
  detail.style.transformOrigin = `${nx - left}px ${ny - top}px`;
}
function inStory(id) {
  const i = (plan.path || []).findIndex((p) => p.id === id);
  if (i < 0) return `<div class="instory">研究計画（overview）にはまだ出てこない</div>`;
  const p = plan.path[i];
  return `<div class="instory">研究計画の ${i + 1} 番目：<a href="/doc/overview.md#s${p.index}">「${esc(p.section)}」の節</a></div>`;
}
const freshBtn = document.getElementById("fresh"), seenAll = document.getElementById("seenall");
freshBtn.addEventListener("click", () => {  // 緑のノードを，新しく直された順に開く
  const n = plan.nodes.filter(isFresh).sort((a, b) => b.mtime - a.mtime)[0];
  if (n) { select(n.id); center(n.id); }
});
seenAll.addEventListener("click", () => { markSeen(plan.nodes.map((n) => n.id)); restyle(); });
function select(id) {
  const n = nodeOf(id);
  if (n) markSeen([id]);
  selected = id; restyle();
  if (!EMBED && n?.group && viewForGroup(n.group)) { detail.hidden = true; openGcard(n); }
  else { closeGcard(); showDetail(id); }
  history.replaceState(null, "", id ? `#${id}` : location.pathname + location.search);
}
detail.addEventListener("click", (ev) => {
  if (ev.target.closest(".close")) { select(null); return; }
  const cb = ev.target.closest("[data-comment]");
  if (cb) { document.querySelector("claude-comments").compose({ key: cb.dataset.comment }); return; }
  const vb = ev.target.closest("[data-view]");
  if (vb) { enterView(vb.dataset.view); return; }
  const go = ev.target.closest("[data-go]");
  if (go && nodeOf(go.dataset.go)) select(go.dataset.go);
});

// ── 操作：ノードを引く（周りもつられる），背景を引いて動かす，ホイールで拡大，ダブルクリックで留める
let drag = null;
const toWorld = (ev) => { const r = svg.getBoundingClientRect(); return { x: (ev.clientX - r.left - cam.x) / cam.k, y: (ev.clientY - r.top - cam.y) / cam.k }; };
// ノードを動かすのは左ボタンで引いたときだけ．ホイールのボタン・右ボタンで引くと画面全体が動く
svg.addEventListener("contextmenu", (ev) => ev.preventDefault());
svg.addEventListener("pointerdown", (ev) => {
  if (ev.button === 1) ev.preventDefault();  // ホイールのボタンでの自動スクロールを出さない
  const g = ev.button === 0 ? ev.target.closest(".node") : null, w = toWorld(ev);
  drag = g ? { id: g.dataset.id, dx: w.x - S[g.dataset.id].x, dy: w.y - S[g.dataset.id].y, moved: false, sx: ev.clientX, sy: ev.clientY }
           : { pan: true, left: ev.button === 0, x: ev.clientX - cam.x, y: ev.clientY - cam.y, moved: false, sx: ev.clientX, sy: ev.clientY };
  svg.setPointerCapture(ev.pointerId);
  if (drag.pan) svg.classList.add("panning");
});
svg.addEventListener("pointermove", (ev) => {
  if (!drag) return;
  if (Math.hypot(ev.clientX - drag.sx, ev.clientY - drag.sy) > 4) drag.moved = true;
  if (!drag.moved) return;
  if (drag.pan) { cam.x = ev.clientX - drag.x; cam.y = ev.clientY - drag.y; setView(); return; }
  const w = toWorld(ev), s = S[drag.id];
  s.x = w.x - drag.dx; s.y = w.y - drag.dy;
  if (pins[drag.id]) { pins[drag.id] = { x: s.x, y: s.y }; savePins(); }
});
svg.addEventListener("pointerup", () => {
  svg.classList.remove("panning");
  // 押しただけ：左なら選ぶ・外す．何かを開いているときは閉じるだけ（下にあった別のノードは開かない）
  if (drag && !drag.moved && (!drag.pan || drag.left)) select(selected ? null : drag.pan ? null : drag.id);
  drag = null;
});
svg.addEventListener("dblclick", (ev) => {
  const g = ev.target.closest(".node");
  if (!g) return;
  const id = g.dataset.id;
  const gn = nodeOf(id);
  if (gn?.group && viewForGroup(gn.group)) { enterView(viewForGroup(gn.group).id); return; }  // まとまりの箱：そのビューに入る
  if (pins[id]) delete pins[id]; else pins[id] = { x: S[id].x, y: S[id].y };
  savePins();
  restyle();
});
let outAcc = 0;
svg.addEventListener("wheel", (ev) => {
  ev.preventDefault();
  // まとまりのビューで，全部が収まる大きさより縮めようとすると，逆の手順で全体へ戻る
  if (!back.hidden && ev.deltaY > 0 && cam.k <= fitK * 1.02) {
    outAcc += ev.deltaY * (ev.deltaMode === 1 ? 30 : 1);
    if (outAcc > 120) { outAcc = 0; goBack(false); }
    return;
  }
  outAcc = 0;
  const r = svg.getBoundingClientRect(), mx = ev.clientX - r.left, my = ev.clientY - r.top;
  const k = Math.min(2.5, Math.max(0.2, cam.k * Math.exp(-ev.deltaY * 0.0015)));
  cam.x = mx - (mx - cam.x) * (k / cam.k); cam.y = my - (my - cam.y) * (k / cam.k); cam.k = k;
  setView();
}, { passive: false });

function center(id) {  // ノードが詳しい欄の陰や画面の外にあれば，見える所の真ん中へ寄せる
  const s = S[id]; if (!s) return;
  const r = svg.getBoundingClientRect(), right = r.width;
  const x = s.x * cam.k + cam.x, y = s.y * cam.k + cam.y;
  if (x > 40 && x < right - 40 && y > 70 && y < r.height - 40) return;
  cam.x = right / 2 - s.x * cam.k; cam.y = (r.height + 50) / 2 - s.y * cam.k;
  setView();
}
// 最初は道筋のノードが収まる大きさで見せる（全体だと字が読めないほど小さくなるため）．「全体」のボタンで全部を収める
let fitK = 1;  // 最後に収めたときの大きさ（まとまりのビューでこれより縮めようとすると全体へ戻る）
function fit(all = false) {
  const path = new Set(storyIds());
  const xs = plan.nodes.filter((n) => shown(n) && (all || !path.size || path.has(n.id))).map((n) => S[n.id]);
  if (!xs.length) return;
  const x0 = Math.min(...xs.map((q) => q.x)) - W / 2, x1 = Math.max(...xs.map((q) => q.x)) + W / 2;
  const y0 = Math.min(...xs.map((q) => q.y)) - H / 2, y1 = Math.max(...xs.map((q) => q.y)) + H / 2;
  const r = svg.getBoundingClientRect(), top = 50;
  const wid = r.width;
  cam.k = Math.min(1.4, (wid - 40) / (x1 - x0), (r.height - top - 30) / (y1 - y0));
  cam.x = 20 - x0 * cam.k; cam.y = top - y0 * cam.k;
  // 道筋を見るときは，字が読める大きさ（READ_K）より小さくしない．そのときは道筋の始め（左）から見せ，縦は真ん中に合わせる
  if (!all && cam.k < READ_K) { cam.k = READ_K; cam.x = 20 - x0 * cam.k; cam.y = (r.height + top) / 2 - (y0 + y1) / 2 * cam.k; }
  fitK = cam.k;
  setView();
}
const READ_K = 0.6;
document.getElementById("fitall").onclick = () => fit(true);
document.getElementById("fitpath").onclick = () => fit(false);
const story = document.getElementById("story");
const setStory = () => { document.body.classList.toggle("story", story.checked); if (!story.checked) storyline.textContent = ""; };
story.onchange = setStory; setStory();
const pause = document.getElementById("pause");
pause.onclick = () => { running = !running; pause.textContent = running ? "止める" : "動かす"; };
document.getElementById("shake").onclick = () => {
  for (const n of plan.nodes) if (!pins[n.id]) { const s = S[n.id]; s.vx += (Math.random() - 0.5) * 40 / (MASS[n.hardness] ?? 2); s.vy += (Math.random() - 0.5) * 40 / (MASS[n.hardness] ?? 2); }
};

// ── 絞り込み（硬さ・種類）
function chips(el, items, set) {
  el.innerHTML = items.map((x) => `<button class="chip" data-v="${esc(x)}">${esc(x)}</button>`).join("");
  el.onclick = (ev) => {
    const b = ev.target.closest(".chip"); if (!b) return;
    set.has(b.dataset.v) ? set.delete(b.dataset.v) : set.add(b.dataset.v);
    b.classList.toggle("off", set.has(b.dataset.v));
    restyle();
  };
}
chips(document.getElementById("hardness"), HARD, hidden.hard);
chips(document.getElementById("kinds"), KINDS, hidden.kind);
for (const b of document.querySelectorAll("#kinds .chip")) b.style.borderColor = COLOR[b.dataset.v];

// ── 読み込み．ファイルが直されたら（Claude が書いたときなど）形を作り直す．位置と速さは引き継ぐ
// 今のビューから，描くノードと関係を作る（畳むまとまりは1つの箱に．2つ以上の畳むまとまりに入るノードは畳まない）
function curView() { return (raw.views || []).find((v) => v.id === viewId) || (raw.views || [])[0] || { id: "all", nodes: null, fold: [], focus: [] }; }
function derive() {
  const v = curView();
  if (viewId !== v.id) switchState(v.id);
  const marks = v.nodes || Object.fromEntries(raw.nodes.map((n) => [n.id, "show"]));
  const groups = raw.groups || [], fold = (v.fold || []).filter((g) => groups.some((x) => x.id === g));
  const into = {};
  for (const n of raw.nodes) {
    if (!marks[n.id]) continue;
    // 畳むのは，そのまとまりの主張と強く関係するノード（core）だけ．core が無ければ全部
    const fs = (n.groups || []).filter((g) => fold.includes(g) && (() => { const c = groups.find((x) => x.id === g)?.core || []; return !c.length || c.includes(n.id); })());
    if (fs.length === 1) into[n.id] = `group:${fs[0]}`;
  }
  const nodes = raw.nodes.filter((n) => marks[n.id] && !into[n.id]).map((n) => ({ ...n, small: marks[n.id] === "small" }));
  for (const g of fold) {
    const cnt = Object.values(into).filter((x) => x === `group:${g}`).length;
    if (!cnt) continue;
    const gr = groups.find((x) => x.id === g);
    const folded = raw.nodes.filter((n) => into[n.id] === `group:${g}`);
    nodes.push({ id: `group:${g}`, group: g, title: gr.claim || `${gr.name}（${cnt}）`, kind: gr.claim ? `${gr.name}（${cnt}）` : "まとまり", hardness: gr.claim ? "仮" : "検討中", by: gr.by, date: "", source: "",
      refs: [], groups: [], file: "docs/plan/groups.yaml", mtime: 0, color: gr.color,
      html: `<p>${esc(gr.note)}</p>` + (folded.length ? `<details><summary>畳んだノード（${folded.length}）</summary><ul>${folded.map((n) => `<li>${esc(n.title)}</li>`).join("")}</ul></details>` : "") });
  }
  const ids = new Set(nodes.map((n) => n.id)), seenE = new Set(), edges = [];
  for (const e of raw.edges) {
    const f = into[e.from] || e.from, t = into[e.to] || e.to, folded = f !== e.from || t !== e.to;
    if (f === t || !ids.has(f) || !ids.has(t)) continue;
    const k = `${f}>${t}>${folded ? "" : e.rel}`;
    if (seenE.has(k)) continue;
    seenE.add(k);
    edges.push({ ...e, from: f, to: t, rel: folded ? "" : e.rel });
  }
  const path = [];
  for (const p of raw.path || []) { const id = into[p.id] || p.id; if (ids.has(id) && !path.some((q) => q.id === id)) path.push({ ...p, id }); }
  plan = { ...raw, nodes, edges, path };
}
function switchState(id) {  // ビューを替える：位置と留めをそのビューのものに
  SV[viewId] = S;
  viewId = id;
  if (!EMBED) localStorage.setItem(VIEW_KEY, id);
  S = SV[id] || {};
  pins = JSON.parse(localStorage.getItem(pinKey()) || "{}");
}
const viewSel = document.getElementById("viewsel");
function fillViews() {
  const vs = raw.views || [];
  const want = vs.map((v) => `${v.id}:${v.name}`).join("|");
  if (viewSel.dataset.sig !== want) {
    viewSel.innerHTML = vs.map((v) => `<option value="${esc(v.id)}" title="${esc(v.note)}">${esc(v.name)}（${Object.keys(v.nodes || {}).length}）</option>`).join("");
    viewSel.dataset.sig = want;
  }
  viewSel.value = curView().id;
}
function enterView(id, preset) {  // preset：{pos, cam}（まとまりの欄から入るとき，その姿のまま続ける）
  if (id === curView().id) return;
  closeGcard();
  switchState(id);
  const u = new URL(location.href);
  u.searchParams.set("view", id); u.hash = "";
  history.replaceState(null, "", u);
  selected = null; detail.hidden = true;
  derive(); fillViews(); build();
  if (preset) {
    for (const n of plan.nodes) { const q = preset.pos[n.id]; if (q) Object.assign(S[n.id], { x: q[0], y: q[1], ax: q[0], ay: q[1], vx: 0, vy: 0 }); }
    Object.assign(cam, preset.cam); fitK = cam.k; setView(); draw();
  } else {
    for (let i = 0; i < 600; i++) step(i * 16, true);
    draw(); fit(curView().layout === "ring");  // 環のビューは全部を収める（まとまりの欄の小さな姿と続くように）
  }
  backTab();
}
viewSel.addEventListener("change", () => enterView(viewSel.value));
const viewForGroup = (g) => (raw.views || []).find((v) => (v.focus || []).length === 1 && v.focus[0] === g);

async function load(first) {
  const r = await fetch("/api/plan", { cache: "no-store" });
  const text = await r.text();
  if (text === last) return;
  const next = JSON.parse(text);
  // 画面の部品（plan.js・plan.html・style.css）が直されたら，自分で読み直す（留めた位置は localStorage に残る）
  if (!first && raw.assets && next.assets && next.assets !== raw.assets) { location.reload(); return; }
  last = text; raw = next;
  derive();
  fillViews();
  initSeen();
  build();
  if (first) {
    for (let i = 0; i < 800; i++) step(i * 16, true);
    draw(); fit(EMBED); requestAnimationFrame(loop);
    const want = decodeURIComponent(location.hash.slice(1));  // 研究計画のページのノードの印から来たとき
    if (want && nodeOf(want)) select(want);
    backTab(); preloadCards();
  }
  if (selected && !gcard.el) showDetail(selected);
}
// ノードごとのコメント（済みでないもの）の数を，グラフのノードに札で出す
let commentCount = {};
document.querySelector("claude-comments").addEventListener("claude-comments-change", (ev) => {
  commentCount = {};
  for (const c of ev.detail?.comments || []) if (c.state !== "done") commentCount[c.key] = (commentCount[c.key] || 0) + 1;
  if (plan.nodes.length) restyle();
});
load(true);
setInterval(() => load(false), 4000);

const dock = document.querySelector("claude-dock");  // 外から来た共著者の画面には無い
if (dock) dock.context = () => {
  const n = nodeOf(selected);
  const v = curView(), vt = `ビュー「${v.name}」（docs/plan/views/${v.id}.yaml）`;
  return n ? `研究計画のグラフの${vt}で，ノード ${n.id}（${n.file}，「${n.title}」）を選んでいる` : `研究計画のグラフ（docs/plan/nodes）を${vt}で見ている`;
};

// ── 埋め込みの姿：大きさが変わったら，真ん中を保って同じ割合で拡大・縮小する（連続に見えるように）．最初だけ全部を収める
// 親（全体のビュー）から位置とカメラを読み書きできるようにする（ビューの切り替えを連続にするため）
if (EMBED) {
  let vw = 0, vh = 0;
  const resized = () => {
    const r = svg.getBoundingClientRect();
    if (r.width < 20 || r.height < 20) return;
    if (vw < 20 || vh < 20 || !plan.nodes.length) fit(true);
    else {
      const f = Math.sqrt((r.width * r.height) / (vw * vh));
      const cx = (vw / 2 - cam.x) / cam.k, cy = (vh / 2 - cam.y) / cam.k;  // 真ん中にある世界の点
      cam.k *= f; cam.x = r.width / 2 - cx * cam.k; cam.y = r.height / 2 - cy * cam.k;
      setView();
    }
    vw = r.width; vh = r.height;
  };
  addEventListener("resize", resized);
  window.__plan = {  // 埋め込みの中だけ
    get: () => ({ pos: Object.fromEntries(Object.entries(S).map(([id, q]) => [id, [q.x, q.y]])), cam: { ...cam }, w: vw, h: vh }),
    set: (st) => {
      for (const [id, [x, y]] of Object.entries(st.pos)) if (S[id]) Object.assign(S[id], { x, y, ax: x, ay: y, vx: 0, vy: 0 });
      Object.assign(cam, st.cam); setView();
      const r = svg.getBoundingClientRect(); vw = r.width; vh = r.height;
    },
  };
}

// ── まとまりの欄：まとまりの箱を押すと，そのまとまりのビューを小さく見せ，主張を重ねる．
// 欄を下へ引く（またはホイールを上へ回す）と欄が広がり，主張はタイトルの下の説明へ移り，広がり切るとそのビューに切り替わる．
// まとまりのビューで縮めきってさらにホイールを下へ回すと，逆の手順で全体へ戻る．
// 切り替えは連続に：欄の中の小さなビューは本物の画面で，広がり切ったときの位置とカメラをそのまま本体に移す．逆も同じ．
// 欄はまとまりごとに1つ作って隠しておく（iframe は付け替えると読み直すため）
const stage = detail.parentElement;
const gcard = { el: null, t: 0, node: null, view: null };
const cards = {};
const ease = (t) => t * t * (3 - 2 * t);
function cardFor(g) {
  if (cards[g]) return cards[g];
  const gr = (raw.groups || []).find((x) => x.id === g), v = viewForGroup(g);
  if (!v) return null;
  const el = document.createElement("div");
  el.className = "gcard"; el.hidden = true;
  el.style.setProperty("--kc", gr?.color || "#777");
  el.innerHTML = `<iframe src="/plan?view=${encodeURIComponent(v.id)}&embed=1" tabindex="-1"></iframe>
    <div class="gc-head"><span class="gc-tag">まとまり</span><b>${esc(gr?.name || g)}</b>
      <button class="gc-x" title="閉じる" aria-label="閉じる">×</button></div>
    <div class="gc-hint">下へ引く（ホイールを上へ）と「${esc(v.name)}」のビューに入る</div>`;
  stage.appendChild(el);
  el.querySelector(".gc-x").onclick = () => select(null);
  el.addEventListener("wheel", (ev) => { ev.preventDefault(); const d = -ev.deltaY * (ev.deltaMode === 1 ? 30 : 1) / 700; setGcard(gcard.t + d); settleSoon(Math.sign(d)); }, { passive: false });
  el.addEventListener("pointerdown", (ev) => { if (ev.button === 0 && !ev.target.closest("button")) pull(ev); });
  return (cards[g] = { el, view: v.id, frame: el.querySelector("iframe") });
}
function preloadCards() {  // 全体のビューで畳むまとまりの欄を，先に読み込んでおく
  if (EMBED) return;
  for (const v of raw.views || []) for (const g of v.fold || []) cardFor(g);
}
function openGcard(n) {
  closeGcard();
  const c = cardFor(n.group);
  if (!c) return;
  c.el.hidden = false; c.el.classList.remove("gone");
  Object.assign(gcard, { el: c.el, node: n.id, view: c.view, card: c });
  setGcard(0);
}
function closeGcard() { if (gcard.el) { gcard.el.hidden = true; Object.assign(gcard, { el: null, t: 0, node: null, view: null, card: null }); } }
function gcardRects() {
  const st = stage.getBoundingClientRect(), r = svg.getBoundingClientRect();
  const end = { x: r.left - st.left, y: r.top - st.top, w: r.width, h: r.height };
  const w = Math.min(600, end.w - 24), h = Math.min(430, end.h - 24), s = S[gcard.node];
  let cx = end.x + end.w / 2, cy = end.y + end.h / 2;
  if (s) { cx = end.x + s.x * cam.k + cam.x; cy = end.y + s.y * cam.k + cam.y; }
  const x = Math.max(end.x + 12, Math.min(end.x + end.w - w - 12, cx - w / 2)), y = Math.max(end.y + 12, Math.min(end.y + end.h - h - 12, cy - h / 2));
  return { a: { x, y, w, h }, b: end };
}
function setGcard(t) {
  if (!gcard.el) return;
  gcard.t = Math.max(0, Math.min(1, t));
  const e = ease(gcard.t), { a, b } = gcardRects(), L = (p, q) => p + (q - p) * e;
  Object.assign(gcard.el.style, { left: `${L(a.x, b.x)}px`, top: `${L(a.y, b.y)}px`, width: `${L(a.w, b.w)}px`, height: `${L(a.h, b.h)}px`,
    borderRadius: `${L(16, 0)}px`, borderWidth: `${L(3, 0)}px` });
  gcard.el.style.setProperty("--t", e);  // 主張：重ねた大きな字（0）→ タイトルの下の説明（1）
  if (gcard.t >= 1) commitGcard();
}
let settleTimer = 0;
function settleSoon(dir) {  // 回し終えたら，回していた向きに寄せる（広げていて 3/4 を超えたら入る，縮めていて 1/4 を切ったら閉じた大きさへ）
  clearTimeout(settleTimer);
  settleTimer = setTimeout(() => {
    if (!gcard.el) return;
    if (dir > 0 && gcard.t > 0.75) animateGcard(1);
    else if (dir < 0 && gcard.t < 0.25) animateGcard(0);
  }, 400);
}
function animateGcard(to) {
  const from = gcard.t, t0 = performance.now(), ms = 260;
  const tick = (now) => {
    if (!gcard.el) return;
    const k = Math.min(1, (now - t0) / ms);
    setGcard(from + (to - from) * k);
    if (k < 1 && gcard.el) requestAnimationFrame(tick);
  };
  requestAnimationFrame(tick);
}
const frameState = (c) => { try { return c.frame.contentWindow.__plan?.get(); } catch { return null; } };
function commitGcard() {  // 広がり切った：欄の中の位置とカメラのまま本体をそのビューに切り替え，欄は薄れて消える
  const c = gcard.card, el = gcard.el;
  if (!c) return;
  const st = frameState(c);
  if (st?.w && st?.h) {  // 欄の中の画面がまだ前の大きさのカメラなら，本体の大きさに合わせて同じ割合で直す（真ん中を保つ）
    const r = svg.getBoundingClientRect(), f = Math.sqrt((r.width * r.height) / (st.w * st.h));
    const cx = (st.w / 2 - st.cam.x) / st.cam.k, cy = (st.h / 2 - st.cam.y) / st.cam.k;
    st.cam = { k: st.cam.k * f, x: r.width / 2 - cx * st.cam.k * f, y: r.height / 2 - cy * st.cam.k * f };
  }
  Object.assign(gcard, { el: null, t: 0, node: null, view: null, card: null });
  enterView(c.view, st);
  el.classList.add("gone");
  setTimeout(() => { el.hidden = true; el.classList.remove("gone"); }, 300);
}
function pull(ev) {  // 欄を下へ引くと広がる，上へ引くと縮む
  ev.preventDefault();
  const y0 = ev.clientY, t0 = gcard.t;
  const move = (e) => setGcard(t0 + (e.clientY - y0) / 380);
  const up = () => {
    removeEventListener("pointermove", move); removeEventListener("pointerup", up);
    if (!gcard.el) return;
    if (gcard.t > 0.75) animateGcard(1);
    else if (gcard.t < 0.25 && gcard.t < t0) animateGcard(0);
  };
  addEventListener("pointermove", move); addEventListener("pointerup", up);
}
if (!EMBED) window.__planMain = { get: () => ({ cam: { ...cam }, fitK, outAcc, back: back.hidden }) };  // 確かめ用
// まとまりのビューの札
const back = document.createElement("div");
back.id = "gback"; back.hidden = true;
stage.appendChild(back);
function backTab() {
  const v = curView();
  const parent = (raw.views || []).find((x) => (x.fold || []).some((g) => (v.focus || []).includes(g)));
  const g = (v.focus || []).length === 1 ? v.focus[0] : null;
  back.hidden = EMBED || !parent || !g;
  if (back.hidden) return;
  back.innerHTML = `縮めきって，さらにホイールを下へ回すと「${esc(parent.name)}」へ戻る（この札を押しても戻る）`;
  back.dataset.parent = parent.id; back.dataset.group = g;
}
function goBack(animate) {  // 全体へ戻る：今の位置とカメラを欄の中の画面に移し，画面いっぱいの欄から縮めていく
  const parent = back.dataset.parent, g = back.dataset.group, id = `group:${g}`;
  const c = cardFor(g);
  const st = { pos: Object.fromEntries(Object.entries(S).map(([k, q]) => [k, [q.x, q.y]])), cam: { ...cam } };
  enterView(parent); backTab();
  if (!nodeOf(id) || !c) return;
  center(id); select(id);
  gcard.el.classList.add("enter");
  setGcard(1 - 1e-6);
  try { c.frame.contentWindow.__plan?.set(st); } catch {}
  requestAnimationFrame(() => gcard.el?.classList.remove("enter"));
  if (animate) animateGcard(0);
}
back.addEventListener("click", () => goBack(true));
addEventListener("resize", () => gcard.el && setGcard(gcard.t));
