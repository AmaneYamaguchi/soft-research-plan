"""研究計画の画面の中身（文書・グラフ・まとまりの読み込みと HTML）．server.py が，このファイルか planner.yaml が変わるたびに
読み直す（画面を起動し直さずに，ここの直しが効くように）．"""

from __future__ import annotations

import base64
import html
import json
import mimetypes
import re
import time
from pathlib import Path
from urllib.parse import unquote

import yaml
from markdown_it import MarkdownIt
from mdit_py_plugins.anchors import anchors_plugin
from mdit_py_plugins.tasklists import tasklists_plugin

import settings

CFG = settings.get()
ROOT = settings.ROOT
DOCS = settings.path("docs")
HERE = Path(__file__).resolve().parent
NODES = settings.path("nodes")
REFS = settings.path("notes")
BIB = settings.path("bib")
OLD_PDFS = settings.path("pdfs") if CFG["paths"].get("pdfs") else None  # 書庫に無いときだけ見る
OVERVIEW = settings.path("overview")
GROUPS = settings.path("groups")  # まとまり
VIEWS = settings.path("views")  # ビュー（視点）．1ビュー1ファイル
VIEW_MARKS = ("show", "small")
TITLE = str(CFG["title"])
# 種類の色（plan.js と研究計画のページで同じものを使う）
KINDS = {str(k): (v or {}) for k, v in (CFG["kinds"] or {}).items()}
COLOR = {k: str(v.get("color") or "#777") for k, v in KINDS.items()}
NODE_LINK = re.compile(r'<a href="(?:\./)?plan/nodes/([\w-]+)\.md">(.*?)</a>')
NODE_REF = re.compile(r"\]\((?:\./)?plan/nodes/([\w-]+)\.md\)")


def rel_root(p: Path) -> str:
    """プロジェクトの直下からの相対パス（Claude への説明や画面の表示に使う）．"""
    try:
        return str(p.relative_to(ROOT))
    except ValueError:
        return str(p)


def client_config() -> str:
    """画面の JavaScript に渡す設定（window.PLANNER）．"""
    kinds = [{"name": k, "color": COLOR[k], "column": v.get("column", 3.5)} for k, v in KINDS.items()]
    return "<script>window.PLANNER=" + json.dumps({"storage": str(CFG["storage_prefix"]), "kinds": kinds, "title": TITLE},
                                                   ensure_ascii=False).replace("</", "<\\/") + "</script>"


MD = MarkdownIt("commonmark", {"linkify": False}).enable("table").enable("strikethrough").use(anchors_plugin, max_level=3).use(tasklists_plugin)

def app_note() -> str:
    """Claude の欄への説明（場所は planner.yaml の paths に合わせる．プロジェクト固有の説明は app_note を後ろに足す）．"""
    docs, ov, nodes = rel_root(DOCS), rel_root(OVERVIEW), rel_root(NODES)
    ovrel = OVERVIEW.relative_to(DOCS) if DOCS in OVERVIEW.parents else OVERVIEW.name
    return f"""
この画面は研究計画の画面（soft-research-plan の planner/server.py）．{docs}/ の Markdown を整形して見せる．
画面の文書は {docs}/ のファイルそのもの．直すときは {docs}/ のファイルを直す（画面は開き直すと新しい中身を出す）．
研究計画（{ov}）は，グラフのノードを一通りなぞって書いた文章：本文の中のノードへのリンク（[言葉](plan/nodes/<名前>.md)）がノードの印になり，
その出てくる順がグラフの上の「道筋」になる．研究計画を書き換えるときは，言っていることのもとになるノードへリンクする（なければノードを足す）．
「グラフ」（/plan）は柔らかい研究計画：{nodes}/*.md の1ファイルが1ノード（書き方は {docs}/plan/README.md）．
ノードを足す・直す・つなぐときはそのファイルを書く．Claude が足すノードは by: Claude，硬さは「仮」以下にする（持ち主が認めたら上げる）．
グラフの画面のコメントの場所はノードの名前（ファイル名）．
文書は「## 」の見出しごとに区切ってあり，コメントの場所（data-comment-key）は見出しの文字．
グラフには「ビュー」（視点）がある：{rel_root(VIEWS)}/<id>.yaml の1ファイルが1ビュー（書き方は {docs}/plan/README.md の「ビュー」）．
利用者が「このノードは消して」「小さく」と言ったら，今のビュー（欄の頭の状態に出る）のファイルの hide・small を直す（すぐ画面に出る）．
ビューを足すときはファイルを足す．まとまり（{rel_root(GROUPS)}，ノードの groups:）とは別：まとまりは何が仲間か，ビューはどこから見るか．
ページを直したら，返事にそのページへのリンクを [名前](/パス) の形で付ける（欄の中で同じタブに開く）．
パスは {docs}/ の文書が /doc/<{docs} からの相対パス>（例 /doc/{ovrel}），文献メモ {rel_root(REFS)}/<key>.md が /ref/<key>，グラフが /plan．
画面の設定（タブ，種類の色など）はプロジェクトの直下の planner.yaml．
""" + str(CFG.get("app_note") or "")


def load_plan() -> dict:
    """柔らかい研究計画のノードと関係（docs/plan/nodes/*.md）．"""
    nodes, edges = [], []
    for f in sorted(NODES.glob("*.md")):
        text = f.read_text(encoding="utf-8")
        meta, body = {}, text
        if text.startswith("---"):
            parts = text.split("---", 2)
            if len(parts) < 3:
                meta = {"kind": "論点", "hardness": "ネタ", "error": "頭書きを閉じる --- が無い"}
                body = text[3:]
            else:
                _, head, body = parts
                try:
                    meta = yaml.safe_load(head) or {}
                except yaml.YAMLError as e:
                    meta = {"kind": "論点", "hardness": "ネタ", "error": f"頭の書き方が読めない：{e}"}
        title = next((ln[2:].strip() for ln in body.splitlines() if ln.startswith("# ")), f.stem)
        body = re.sub(r"^# .*\n", "", body.lstrip(), count=1)
        nid = f.stem
        nodes.append({"id": nid, "title": title, "kind": meta.get("kind", "論点"), "hardness": meta.get("hardness", "ネタ"),
                      "by": meta.get("by", ""), "date": str(meta.get("date", "")), "source": meta.get("source", ""),
                      "refs": [r for r in meta.get("refs") or [] if isinstance(r, str)], "error": meta.get("error"),
                      "groups": [str(g) for g in meta.get("groups") or [] if isinstance(g, (str, int))],
                      "html": MD.render(body), "file": rel_root(f),
                      "mtime": int(f.stat().st_mtime)})
        for ln in meta.get("links") or []:
            if isinstance(ln, dict) and ln.get("to"):
                edges.append({"from": nid, "to": str(ln["to"]), "rel": str(ln.get("rel", "")),
                              "hardness": str(ln.get("hardness", "仮"))})
    ids = {n["id"] for n in nodes}
    return {"nodes": nodes, "edges": [e for e in edges if e["to"] in ids],
            "broken": [e for e in edges if e["to"] not in ids], "colors": COLOR, "path": story_path(ids), "groups": load_groups(), "views": load_views(nodes, edges),
            "assets": max(int((HERE / f).stat().st_mtime) for f in ("plan.js", "plan.html", "style.css"))}  # 変わったら画面が自分で読み直す


def load_groups() -> list[dict]:
    """まとまり（docs/plan/groups.yaml）：[{id, name, color, note, by, claim, core}]．
    claim はまとまりの主な主張（畳んだ箱に出す），core はその主張と強く関係するノード（畳むのはこれだけ．無ければ全部畳む）．"""
    try:
        data = yaml.safe_load(GROUPS.read_text(encoding="utf-8")) or []
    except (OSError, yaml.YAMLError):
        return []
    return [{"id": str(g["id"]), "name": str(g.get("name") or g["id"]), "color": str(g.get("color") or "#888"),
             "note": str(g.get("note") or ""), "by": str(g.get("by") or ""), "claim": str(g.get("claim") or ""),
             "core": [str(x) for x in g.get("core") or [] if isinstance(x, (str, int))]}
            for g in data if isinstance(g, dict) and g.get("id")]


def load_views(nodes: list[dict], edges: list[dict]) -> list[dict]:
    """ビュー（docs/plan/views/*.yaml）．ファイルが無ければ「全体」だけ（0・1・いくつでも同じ形）．
    返す形：[{id, name, note, by, order, nodes: {id: "show"|"small"}, fold: [まとまりの id]}]．nodes に無いノードはそのビューで出さない．

    ファイルの書き方（どれも省ける）
      name: 名前        note: 何を見るためのビューか      by: 著者|Claude      order: 並び順（小さいほど前）
      show: all か {groups: [まとまり], nodes: [ノード]}（既定 all）
      neighbors: hide|small|show   show で出したノードとつながる外のノードの扱い（既定 hide）
      fold: [まとまり]             そのまとまりを1つの箱に畳む（2つ以上の畳むまとまりに入るノードは畳まずに出す．
                                   まとまりに core: があれば，畳むのはその主張と強く関係するノードだけで，ほかは出す）
      small: [ノード]              小さく出す（関係は薄いかもしれないもの）
      hide: [ノード]               出さない（関係ないもの）
      add: [ノード]                show の外でも出す
      layout: ring                 出したノードを環状に並べる（既定は道筋と種類の列）
    """
    by_id = {n["id"]: n for n in nodes}
    files = sorted(VIEWS.glob("*.yaml")) if VIEWS.is_dir() else []
    specs = []
    for f in files:
        try:
            d = yaml.safe_load(f.read_text(encoding="utf-8")) or {}
        except yaml.YAMLError as e:
            d = {"name": f.stem, "note": f"書き方が読めない：{e}"}
        if isinstance(d, dict):
            specs.append((f.stem, d))
    if not specs:
        specs = [("all", {"name": "全体"})]
    ids_list = lambda v: [str(x) for x in v or [] if isinstance(x, (str, int))]
    out = []
    for vid, d in specs:
        show = d.get("show", "all")
        if show == "all" or not isinstance(show, dict):
            base = set(by_id)
        else:
            gs = set(ids_list(show.get("groups")))
            base = {n["id"] for n in nodes if gs & set(n.get("groups") or [])} | (set(ids_list(show.get("nodes"))) & set(by_id))
        marks = {i: "show" for i in base}
        nb = str(d.get("neighbors", "hide"))
        if nb in VIEW_MARKS:
            for e in edges:
                for a, b in ((e["from"], e["to"]), (e["to"], e["from"])):
                    if a in base and b in by_id and b not in marks:
                        marks[b] = nb
        for i in ids_list(d.get("add")):
            if i in by_id:
                marks.setdefault(i, "show")
        for i in ids_list(d.get("small")):
            if i in marks:
                marks[i] = "small"
        for i in ids_list(d.get("hide")):
            marks.pop(i, None)
        out.append({"id": vid, "name": str(d.get("name") or vid), "note": str(d.get("note") or ""), "by": str(d.get("by") or ""),
                    "order": d.get("order", 100) if isinstance(d.get("order", 100), (int, float)) else 100,
                    "nodes": marks, "fold": ids_list(d.get("fold")), "layout": str(d.get("layout") or ""),
                    "focus": ids_list(show.get("groups")) if isinstance(show, dict) else []})
    out.sort(key=lambda v: (v["order"], v["id"]))
    return out


def story_path(ids: set[str] | None = None) -> list[dict]:
    """研究計画（overview.md）がノードをなぞる順：本文で初めて出てくる順．[{id, section, index}]．"""
    out, seen = [], set()
    try:
        text = OVERVIEW.read_text(encoding="utf-8")
    except OSError:
        return out
    for i, (title, body) in enumerate(split_sections(text)):
        for m in NODE_REF.finditer(body):
            nid = m.group(1)
            if nid not in seen and (ids is None or nid in ids):
                seen.add(nid)
                out.append({"id": nid, "section": title, "index": i})
    return out


def node_chip(n: dict, text: str | None = None) -> str:
    t = html.escape(n["title"])
    return (f'<a class="nref h-{html.escape(n["hardness"])}" href="/plan#{n["id"]}" data-node="{n["id"]}" '
            f'style="--kc:{COLOR.get(n["kind"], "#777")}" title="{html.escape(n["kind"])}・{html.escape(n["hardness"])}：{t}">'
            f'<i></i>{text if text is not None else t}</a>')


SIDE_REF = re.compile(r"\[\]\((?:\./|(?:\.\./)+)?plan/nodes/[\w-]+\.md\)")


def side_anchor(n: dict) -> str:
    """文の末尾の空のリンク：文の中では小さな点．広い画面では flow.js が中の札を文書の脇に出して線でつなぐ．
    脇は傾向として，先行研究は右，自分たちの考えは左（縛りではない）．"""
    side = "r" if n["kind"] == "先行研究" else "l"
    t = html.escape(n["title"])
    return (f'<span class="fa" data-node="{n["id"]}" data-side="{side}" style="--kc:{COLOR.get(n["kind"], "#777")}">'
            f'<a class="fdot" href="/plan#{n["id"]}" title="{html.escape(n["kind"])}・{html.escape(n["hardness"])}：{t}"></a>{node_chip(n)}</span>')


def doc_title(rel: Path) -> str:
    """文書の最初の「# 」見出し（なければファイル名）．"""
    try:
        with open(DOCS / rel, encoding="utf-8") as f:
            for line in f:
                if line.startswith("# "):
                    return line[2:].strip()
    except OSError:
        pass
    return rel.stem


HOWTO = "この文書の読み方"


def split_sections(text: str) -> list[tuple[str, str]]:
    """「## 」の見出しで区切る（符号の囲みの中は除く）．[(見出し, 中身の Markdown)]．頭の部分は見出し ""．"""
    out, title, buf, fence = [], "", [], False
    for line in text.splitlines(keepends=True):
        if line.lstrip().startswith(("```", "~~~")):
            fence = not fence
        if not fence and line.startswith("## "):
            out.append((title, "".join(buf)))
            title, buf = line[3:].strip(), []
        buf.append(line)
    out.append((title, "".join(buf)))
    return [(t, b) for t, b in out if b.strip()]


def tab_key(t: dict) -> str:
    return str(t.get("key") or t.get("doc") or t.get("href") or t.get("name"))


TABS = [t for t in CFG["tabs"] or [] if isinstance(t, dict)]
# ノードの印を脇に浮かべる文書と，そのタブ（planner.yaml の tabs で nodes: true のもの）
NODE_DOCS = {Path(t["doc"]): tab_key(t) for t in TABS if t.get("doc") and t.get("nodes")}
# ミーティング・連絡のタイムライン（planner.yaml の meetings．docs/meetings/<相手>/<YYYY-MM-DD>-<名前>.md）
_M = CFG.get("meetings") if isinstance(CFG.get("meetings"), dict) else {}
MEETINGS = {str(k): str(v) for k, v in (_M.get("columns") or {}).items()}
MEETINGS_DOC = Path(_M["doc"]) if _M.get("doc") else None


def node_doc(rel: Path) -> str:
    """ノードの印を出す文書なら，上のタブの名前．ミーティング・連絡の1件ずつもそのタブに入る．"""
    if rel in NODE_DOCS:
        return NODE_DOCS[rel]
    if MEETINGS_DOC and len(rel.parts) == 3 and rel.parts[0] == "meetings" and rel.parts[1] in MEETINGS:
        return NODE_DOCS.get(MEETINGS_DOC) or str(MEETINGS_DOC)
    return ""


def meetings_html() -> str:
    """共著者と参加者のタイムラインを左右に並べる．新しい順．やることが残っている件は「予定・やりかけ」．"""
    today = time.strftime("%Y-%m-%d")
    cols = []
    for who, name in MEETINGS.items():
        cards = []
        for f in sorted((DOCS / "meetings" / who).glob("*.md"), reverse=True):
            m = re.match(r"(\d{4}-\d{2}-\d{2})", f.stem)
            date = m.group(1) if m else ""
            text = f.read_text(encoding="utf-8")
            secs = [(h, b) for h, b in split_sections(text) if h and h != HOWTO]
            first = next((ln.strip() for _, b in secs for ln in b.splitlines()
                          if ln.strip() and not ln.lstrip().startswith(("#", "|"))), "")
            first = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", first).lstrip("-* ").strip()[:110]
            todo = len(TASK_LINE_OPEN.findall(text))
            state = "予定・やりかけ" if date > today or todo else "済み"
            heads = "".join(f"<li>{html.escape(h)}</li>" for h, _ in secs)
            cards.append(f'<a class="mcard{" open" if state != "済み" else ""}" href="/doc/meetings/{who}/{html.escape(f.name)}">'
                         f'<span class="mdate">{date}</span><span class="mstate">{state}{f"（残り {todo}）" if todo else ""}</span>'
                         f'<b>{html.escape(doc_title(f.relative_to(DOCS)))}</b><span class="msum">{html.escape(first)}</span>'
                         f'{f"<ul>{heads}</ul>" if heads else ""}</a>')
        cols.append(f'<div class="mcol"><h2>{name}</h2>{"".join(cards) or "<p>まだない</p>"}</div>')
    return f'<section class="meetings" data-comment-key="（タイムライン）">{"".join(cols)}</section>'


TASK_LINE_OPEN = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s+\[ \]\s", re.M)


def tab_icon(path) -> str:
    """タブの頭の小さな絵（planner.yaml の tabs の icon．プロジェクトの直下からの相対の SVG か PNG）．ページに埋める．"""
    if not path:
        return ""
    f = (ROOT / str(path)).resolve()
    if not f.is_file() or ROOT not in f.parents:
        return ""
    mime = "image/svg+xml" if f.suffix == ".svg" else (mimetypes.guess_type(f.name)[0] or "image/png")
    return f'<img class="ticon" alt="" src="data:{mime};base64,{base64.b64encode(f.read_bytes()).decode()}">'


def tabs_html(active: str = "", title: str = "") -> str:
    """上のタブ（planner.yaml の tabs）．ほかの文書を開いているときはその名前を添える．"""
    out = []
    for t in TABS:
        if t.get("gap"):  # ここから右に寄せる
            out.append('<span class="tabgap"></span>')
            continue
        href = f"/doc/{t['doc']}" if t.get("doc") else str(t.get("href") or "/")
        on = ' class="on"' if active and active == tab_key(t) else ""
        name = str(t.get("name") or "")
        ext = ' target="_blank" rel="noopener"' if re.match(r"https?://", href) else ""  # 外のサイトは新しいタブで
        icon = tab_icon(t.get("icon"))
        label = icon + (f"<span>{html.escape(name)}</span>" if name and not t.get("icon_only") else "")
        tip = f' title="{html.escape(str(t.get("title") or name))}"' if (t.get("title") or (icon and t.get("icon_only"))) else ""
        out.append(f'<a href="{html.escape(href)}"{on}{ext}{tip}{" class=\"tabicon\"" if icon and not on else ""}>{label or html.escape(href)}</a>')
    extra = f'<span class="doc">{html.escape(title)}</span>' if title else ""
    return f'<header class="tabs">{"".join(out)}{extra}</header>'


def fill(template: str, **values: str) -> str:
    values = {"planner": client_config(), "app_title": html.escape(TITLE), **values}
    return re.sub(r"\{\{(\w+)\}\}", lambda m: values[m.group(1)], (HERE / template).read_text(encoding="utf-8"))


IMG_TAG = re.compile(r'<img (?![^>]*data-comment-key)([^>]*?)src="([^"]+)"([^>]*?)\s*/?>')


def img_comment(m: re.Match) -> str:
    """図の <img> にコメントの印（data-comment-key＝図の場所，data-comment-points＝押した所・なぞった線を指せる）を付ける．"""
    src = html.unescape(m.group(2))
    alt = re.search(r'alt="([^"]*)"', m.group(0))
    label = html.unescape(alt.group(1)) if alt and alt.group(1) else src
    return (f'<img {m.group(1)}src="{m.group(2)}"{m.group(3)} data-comment-key="{html.escape("図:" + src)}" '
            f'data-comment-label="{html.escape(label)}" data-comment-points draggable="false">')


def page_html(rel: Path) -> str:
    text = (DOCS / rel).read_text(encoding="utf-8")
    nodes = {n["id"]: n for n in load_plan()["nodes"]} if node_doc(rel) else {}
    secs = []
    nbox = iter(range(10**6))  # チェックボックスの通し番号（Markdown の中の順．toggle_check と同じ数え方）
    for i, (t, body) in enumerate(split_sections(text)):
        h = MD.render(body)
        h = TASK_BOX.sub(lambda m: m.group(0).replace(' disabled="disabled"', "").replace("<input ", f'<input data-box="{next(nbox)}" '), h)
        h = IMG_TAG.sub(img_comment, h)  # 図はその上に場所を指すコメント・手書きのコメントを付けられるように
        if nodes:  # ノードへのリンクを，種類の色と硬さの形の印にする．節（白い枠）の一番下にその節でなぞるノードを並べる
            used = list(dict.fromkeys(m.group(1) for m in NODE_REF.finditer(body) if m.group(1) in nodes))
            if used and t:
                h = re.sub(r"<p>ノード：.*?</p>\s*", "", h, flags=re.S)  # Markdown の「ノード：…」の行は下の並びに置き換える
            h = NODE_LINK.sub(lambda m: (side_anchor(nodes[m.group(1)]) if m.group(2) == "" else node_chip(nodes[m.group(1)], m.group(2)))
                              if m.group(1) in nodes else m.group(0), h)
            # 文の末尾の空のリンクで書いた節は，ノードを脇に浮かべる（flow.js）ので，一番下の並びは出さない
            # 画面が狭くて脇に浮かべられないとき（flow-on でないとき）は，同じ並びを出す（fallback）
            if used and t:
                fb = " fallback" if SIDE_REF.search(body) else ""
                h += f'<div class="secnodes{fb}">' + "".join(node_chip(nodes[x]) for x in used) + "</div>"
        secs.append((t, f'<section id="s{i}"{' class="howto"' if t == HOWTO else ""} data-comment-key="{html.escape(t or "（頭）")}" data-comment-label="{html.escape(t or rel.stem)}">{h}</section>'))
    # 「この文書の読み方」は Markdown では頭に置き（Claude や外の人が先に読む），画面では一番下に回す
    secs = [x for t, x in secs if t != HOWTO] + [x for t, x in secs if t == HOWTO]
    if any("data-box=" in x for x in secs):  # クリックでチェックを付け外しし，Markdown に書き戻す
        secs.append(CHECK_JS.replace("{{path}}", json.dumps(str(rel))))
    if nodes and any('class="fa"' in x for x in secs):  # 脇のノード（flow.js．サーバを立て直さずに直せるよう，ページに埋める）
        secs.append(f"<script>{(HERE / 'flow.js').read_text(encoding='utf-8')}</script>")
    if any('class="nref' in x for x in secs):  # 押すとその場でノードの札を開く（nodepop.js）
        secs.append(f"<script>{(HERE / 'nodepop.js').read_text(encoding='utf-8')}</script>")
    if MEETINGS_DOC and rel == MEETINGS_DOC:
        secs.insert(0, meetings_html())
    active = node_doc(rel)
    return fill("index.html", title=html.escape(f"{doc_title(rel)} — {TITLE}"), tabs=tabs_html(active, "" if active else doc_title(rel)),
                body="".join(secs), path=html.escape(rel_root(DOCS / rel)))


TASK_BOX = re.compile(r'<input class="task-list-item-checkbox"[^>]*>')
TASK_LINE = re.compile(r"^(\s*(?:[-*+]|\d+[.)])\s+\[)([ xX])(\])(?=\s)")
CHECK_JS = """<script>
document.querySelectorAll("input[data-box]").forEach((b) => b.addEventListener("change", async () => {
  const want = b.checked;
  b.disabled = true;
  try {
    const r = await fetch("/api/check", {method: "POST", headers: {"Content-Type": "application/json"},
      body: JSON.stringify({path: {{path}}, i: +b.dataset.box, checked: want})});
    if (!r.ok) throw new Error(r.status === 404 ? "画面（サーバ）が古い版です．再起動してください" : r.status === 403 ? "編集の権限がありません" : "文書の中にそのチェックボックスが見つかりません");
  } catch (e) { b.checked = !want; alert("チェックを書き戻せませんでした：" + e.message); }
  b.disabled = false;
}));
</script>"""


def toggle_check(path: str, i: int, checked: bool) -> bool:
    """docs/ の Markdown の i 番目のチェックボックス（- [ ] / - [x]）を付け外しする．コードの囲みの中は数えない．"""
    f = inside_docs(path)
    if f is None or f.suffix != ".md" or not isinstance(i, int):
        return False
    lines, n, fence = f.read_text(encoding="utf-8").split("\n"), 0, False
    for k, line in enumerate(lines):
        if line.lstrip().startswith(("```", "~~~")):
            fence = not fence
        m = None if fence else TASK_LINE.match(line)
        if not m:
            continue
        if n == i:
            lines[k] = m.group(1) + ("x" if checked else " ") + m.group(3) + line[m.end():]
            f.write_text("\n".join(lines), encoding="utf-8")
            return True
        n += 1
    return False


def inside_docs(path: str) -> Path | None:
    p = (DOCS / unquote(path)).resolve()
    return p if p.is_file() and DOCS in p.parents else None


# ── 論文の PDF の書庫：PDF はどのプロジェクトでも同じなので，PC（ユーザ）ごとに1か所に置く．
# 場所は環境変数 PAPERS_DIR（無ければ ~/papers）．リポジトリには書かない．
# 名前は bibkey（例 li2015benefit）＋.pdf
def papers_dir() -> Path:
    import os
    return Path(os.environ.get("PAPERS_DIR") or "~/papers").expanduser()


def find_pdf(key: str) -> Path | None:
    for d in (papers_dir(), OLD_PDFS):
        if d and (d / f"{key}.pdf").is_file():
            return d / f"{key}.pdf"
    return None


# ── 関連研究のタイムライン（/refs）：ノードとほぼ同じ見た目を縦一列に出し，最初は大事な情報だけ，押すと詳細．
# 載せるのは，グラフのノードが refs で引く文献と，メモ（references/notes）のある文献．
def load_bib() -> dict[str, dict]:
    """references.bib を {key: {type, 欄…}} に読む（入れ子の波括弧に対応した簡単な読み手）．"""
    try:
        text = BIB.read_text(encoding="utf-8")
    except OSError:
        return {}
    out: dict[str, dict] = {}
    for m in re.finditer(r"@(\w+)\s*\{\s*([^,\s]+)\s*,", text):
        i, depth = m.end(), 1
        j = i
        while j < len(text) and depth:
            depth += {"{": 1, "}": -1}.get(text[j], 0)
            j += 1
        body, e = text[i:j - 1], {"type": m.group(1).lower()}
        k = 0
        for f in re.finditer(r"(\w+)\s*=\s*", body):
            if f.start() < k:
                continue
            p = f.end()
            if p < len(body) and body[p] == "{":
                d, q = 0, p
                while q < len(body):
                    d += {"{": 1, "}": -1}.get(body[q], 0)
                    q += 1
                    if d == 0:
                        break
                val = body[p + 1:q - 1]
            elif p < len(body) and body[p] == '"':
                q = body.find('"', p + 1) + 1
                val = body[p + 1:q - 1]
            else:
                q = p
                while q < len(body) and body[q] not in ",\n":
                    q += 1
                val = body[p:q]
            k = q
            e[f.group(1).lower()] = re.sub(r"\s+", " ", val.replace("{", "").replace("}", "")).strip()
        out[m.group(2)] = e
    return out


def _note_parts(key: str) -> dict:
    """メモから：読んだ範囲，どんなもの？（落合式があれば）または最初の要点，この研究への示唆（planner.yaml の note_implication）．"""
    f = REFS / f"{key}.md"
    if not f.is_file():
        return {}
    t = f.read_text(encoding="utf-8")
    read = (re.search(r"^- 読んだ範囲：(.*)$", t, re.M) or [None, ""])[1]
    sec = lambda h: (re.search(rf"^## {h}[^\n]*\n(.*?)(?=^## |\Z)", t, re.M | re.S) or [None, ""])[1].strip()
    what = sec("どんなもの") or sec("要点")
    imp = sec(re.escape(str(CFG["note_implication"])))
    return {"read": read, "what": what, "imp": imp}


def _read_level(read: str) -> str:
    if not read:
        return "メモなし"
    if read.startswith("全文") or read.startswith("本文全文"):
        return "全文"
    if "要旨のみ" in read or read.startswith("要旨"):
        return "要旨"
    return "一部"


def short_authors(a: str) -> str:
    names = [x.strip() for x in a.split(" and ") if x.strip()]
    last = lambda n: (n.split(",")[0] if "," in n else n.split()[-1]).strip()
    if not names:
        return "?"
    return last(names[0]) + (" et al." if len(names) > 2 else f" & {last(names[1])}" if len(names) == 2 else "")


def refs_html(guest: bool = False) -> str:
    plan = load_plan()
    nodes, bib = plan["nodes"], load_bib()
    groups = {g["id"]: g for g in load_groups()}
    cite: dict[str, list[dict]] = {}
    for n in nodes:
        for r in n.get("refs") or []:
            cite.setdefault(r, []).append(n)
    keys = set(cite) | {p.stem for p in REFS.glob("*.md")}
    order = {"ネタ": 0, "仮": 1, "検討中": 2, "確定": 3}
    items = []
    for k in keys:
        b, note = bib.get(k, {}), _note_parts(k)
        year = int(m.group()) if (m := re.search(r"\d{4}", b.get("year", "") or k)) else 0
        ns = cite.get(k, [])
        gs = list(dict.fromkeys(g for n in ns for g in n.get("groups") or [] if g in groups))
        hard = max((n["hardness"] for n in ns), key=lambda h: order.get(h, 0), default="ネタ")
        items.append((year, k, b, note, ns, gs, hard))
    items.sort(key=lambda x: (-x[0], x[1]))
    md = lambda s: MD.render(s) if s else ""
    rows, last = [], None
    for year, k, b, note, ns, gs, hard in items:
        if year != last:
            rows.append(f'<div class="tyear">{year or "年不明"}</div>')
            last = year
        col = groups[gs[0]]["color"] if gs else "#9a9a94"
        lvl = _read_level(note.get("read", ""))
        title = html.escape(b.get("title") or k)
        venue = html.escape(b.get("booktitle") or b.get("journal") or b.get("publisher") or "")
        who = html.escape(short_authors(b.get("author", "")))
        first = re.split(r"(?<=[．。])", re.sub(r"\s+", " ", re.sub(r"[#*`>\-\[\]]", "", note.get("what", ""))).strip())[0][:120]
        summary = html.escape(first) if first else (html.escape(ns[0]["title"]) if ns else "")
        dots = "".join(f'<i style="background:{groups[g]["color"]}" title="{html.escape(groups[g]["name"])}"></i>' for g in gs)
        doi = b.get("doi", "")
        links = []
        if (REFS / f"{k}.md").is_file():
            links.append(f'<a href="/ref/{k}">メモを開く</a>')
        if doi:
            links.append(f'<a href="https://doi.org/{html.escape(doi)}" target="_blank" rel="noopener">DOI</a>')
        if not guest and find_pdf(k):
            links.append(f'<a href="/pdf/{k}" target="_blank">PDF</a>')
        chips = "".join(node_chip(n) for n in ns)
        read_html = f'<div class="tread-full">読んだ範囲：{html.escape(note["read"])}</div>' if note.get("read") else ""
        what_html = f"<h4>どんなもの</h4>{md(note['what'])}" if note.get("what") else ""
        imp_html = f"<h4>{html.escape(str(CFG["note_implication"]))}への示唆</h4>{md(note['imp'])}" if note.get("imp") else ""
        cite_html = f'<h4>引いているノード</h4><div class="secnodes">{chips}</div>' if chips else ""
        rows.append(
            f'<details class="tcard h-{html.escape(hard)}" data-comment-key="{k}" data-comment-label="{who} {year}" '
            f'data-groups="{" ".join(gs)}" style="--gc:{col}"><summary>'
            f'<span class="tdots">{dots}</span><b>{who} {year or ""}</b><span class="tread r-{lvl}">{lvl}</span>'
            f'<span class="ttitle">{title}</span>{f"<span class=tsum>{summary}</span>" if summary else ""}</summary>'
            f'<div class="tbody"><div class="tmeta">{html.escape(b.get("author", ""))}．{venue}{"．" if venue else ""}'
            f'<code>{k}</code></div>'
            f'{read_html}{what_html}{imp_html}{cite_html}'
            f'<div class="tlinks">{"".join(links)}</div></div></details>')
    gbar = "".join(f'<button type="button" data-g="{g["id"]}" style="--gc:{g["color"]}"><i></i>{html.escape(g["name"])}</button>'
                   for g in groups.values())
    head = (f'<div class="tlhead"><h1>関連研究</h1><p>グラフのノードが引く文献と，メモのある文献（{len(items)}本）．新しい順．'
            f'押すと詳しく開く．色はまとまり，枠の線の形は引いているノードの硬さ（一番硬いもの）．</p>'
            f'<div class="tfilter"><button type="button" data-g="" class="on">すべて</button>{gbar}</div></div>')
    script = """<script>(()=>{const bar=document.querySelector('.tfilter');bar.addEventListener('click',e=>{const b=e.target.closest('button');if(!b)return;
for(const x of bar.children)x.classList.toggle('on',x===b);const g=b.dataset.g;
for(const c of document.querySelectorAll('.tcard'))c.hidden=!!g&&!c.dataset.groups.split(' ').includes(g);
for(const y of document.querySelectorAll('.tyear')){let n=y.nextElementSibling,any=false;while(n&&!n.classList.contains('tyear')){if(!n.hidden)any=true;n=n.nextElementSibling;}y.hidden=!any;}});
const h=decodeURIComponent(location.hash.slice(1));if(h){const c=document.querySelector(`.tcard[data-comment-key="${CSS.escape(h)}"]`);if(c){c.open=true;c.scrollIntoView({block:'center'});}}})();</script>"""
    script += f"<script>{(HERE / 'nodepop.js').read_text(encoding='utf-8')}</script>"  # 引いているノードもその場で開く
    return fill("index.html", title=f"関連研究 — {html.escape(TITLE)}", tabs=tabs_html("refs"), path=html.escape(rel_root(REFS)) + "/",
                body=f'<section class="timeline" data-comment-key="（関連研究）">{head}<div class="tline">{"".join(rows)}</div></section>{script}')
