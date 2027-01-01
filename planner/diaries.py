"""作業日誌のタイムライン（planner.yaml の diaries）．

参加者の PC から届いた 1 日分の記録を，<dir>/<列>/<YYYY-MM-DD>/ に置いたものとして読む．どれも無くてよい：
- diary.json：日誌の問いと答え（{"questions": [{id, text, type, options|min|max|labels}], "answers": {id: 答え}}）
- conversations/*.jsonl：Claude Code との会話（Claude Code の記録の形．その日の発言だけを出す）
- runs/<YYYYMMDD-HHMMSS>_<名前>/：動作を 1 回動かした記録（events.jsonl，meta.json，*.csv）
- workspace/：その日の終わりの作業場所のファイル（前に届いた日と比べ，増えた・変わったファイルを出す）

/diary に日付ごと・列ごとのカードを並べ，/diary/<列>/<日付> でその日の全部を見せる．
記録は git の外に置く前提（dir は ~ から書ける）．画面で見せるだけで，書き換えない．
"""

from __future__ import annotations

import csv
import difflib
import html
import json
import re
from datetime import datetime
from pathlib import Path

DAY = re.compile(r"\d{4}-\d{2}-\d{2}")
TEXT_EXT = {".py", ".yaml", ".yml", ".md", ".txt", ".json", ".csv", ".toml", ".sh"}
e = html.escape


def config(cfg: dict) -> dict | None:
    d = cfg.get("diaries")
    if not isinstance(d, dict) or not d.get("dir"):
        return None
    return {"dir": Path(str(d["dir"])).expanduser(), "columns": {str(k): str(v) for k, v in (d.get("columns") or {}).items()},
            "title": str(d.get("title") or "作業日誌"), "short": {str(k): str(v) for k, v in (d.get("short") or {}).items()}}


def days(c: dict, col: str) -> list[str]:
    base = c["dir"] / col
    return sorted(p.name for p in base.iterdir() if p.is_dir() and DAY.fullmatch(p.name)) if base.is_dir() else []


def day_dir(c: dict, col: str, day: str) -> Path | None:
    if col not in c["columns"] or not DAY.fullmatch(day):
        return None
    p = c["dir"] / col / day
    return p if p.is_dir() else None


def _json(p: Path):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


# ---- 日誌 ----
def diary(p: Path) -> tuple[list[dict], dict]:
    d = _json(p / "diary.json") or {}
    return [q for q in d.get("questions") or [] if isinstance(q, dict)], d.get("answers") or {}


def _scale(q: dict, v) -> str:
    return f'<span class="dscale">{e(str(v))}<small>／{q.get("max", "")}</small></span>'


# ---- 会話 ----
def _local_day(ts: str) -> str:
    try:
        return datetime.fromisoformat(ts.replace("Z", "+00:00")).astimezone().strftime("%Y-%m-%d")
    except ValueError:
        return ""


def _hm(ts: str) -> str:
    try:
        return datetime.fromisoformat(ts.replace("Z", "+00:00")).astimezone().strftime("%H:%M")
    except ValueError:
        return ""


def talk(p: Path, day: str) -> list[dict]:
    """その日の会話を {who: user|claude|tool, text, t} の並びにする（道具の結果や仕組みの知らせは除く）．"""
    out = []
    for f in sorted((p / "conversations").glob("*.jsonl")):
        try:
            lines = f.read_text(encoding="utf-8").splitlines()
        except OSError:
            continue
        for ln in lines:
            try:
                d = json.loads(ln)
            except ValueError:
                continue
            if d.get("type") not in ("user", "assistant") or d.get("isMeta") or _local_day(d.get("timestamp", "")) != day:
                continue
            c = (d.get("message") or {}).get("content")
            blocks = [{"type": "text", "text": c}] if isinstance(c, str) else c if isinstance(c, list) else []
            for b in blocks:
                if not isinstance(b, dict):
                    continue
                if b.get("type") == "text":
                    t = (b.get("text") or "").strip()
                    if not t or "<command-" in t or "<system-reminder>" in t or t.startswith("<local-command"):
                        continue
                    t = re.sub(r"^(?:\s*<([\w-]+)>.*?</\1>)+\s*", "", t, flags=re.S).strip()  # 頭に添えた知らせ（<app-context> など）は除く
                    if not t:
                        continue
                    out.append({"who": "user" if d["type"] == "user" else "claude", "text": t, "t": d.get("timestamp", "")})
                elif b.get("type") == "tool_use" and d["type"] == "assistant":
                    inp = b.get("input") or {}
                    arg = inp.get("file_path") or inp.get("command") or inp.get("pattern") or inp.get("description") or ""
                    out.append({"who": "tool", "text": f'{b.get("name", "")} {str(arg)[:120]}'.strip(), "t": d.get("timestamp", "")})
    out.sort(key=lambda x: x["t"])
    return out


# ---- 実行 ----
def runs(p: Path) -> list[dict]:
    out = []
    for r in sorted((p / "runs").glob("*")) if (p / "runs").is_dir() else []:
        if not r.is_dir():
            continue
        m = re.match(r"(\d{8})-(\d{2})(\d{2})(\d{2})_(.+)", r.name)
        meta = _json(r / "meta.json") or {}
        name = meta.get("mode") or (m.group(5) if m else r.name)
        ev = []
        try:
            ev = [json.loads(x) for x in (r / "events.jsonl").read_text(encoding="utf-8").splitlines() if x.strip()]
        except (OSError, ValueError):
            pass
        ts = [x.get("t") for x in ev if isinstance(x.get("t"), (int, float))]
        dur = (max(ts) - min(ts)) if len(ts) > 1 else 0
        rows = 0
        for f in r.glob("*.csv"):  # 記録の表（1 列目が秒）があれば，その長さも動いた時間に数える
            try:
                with f.open(encoding="utf-8") as fh:
                    last = None
                    for row in csv.reader(fh):
                        rows += 1
                        last = row
                    if last:
                        dur = max(dur, float(last[0]))
            except (OSError, ValueError, IndexError):
                pass
        result = next((x.get("text") or x.get("result") for x in reversed(ev) if x.get("kind") == "result"), "")
        err = next((x.get("error") or x.get("text") for x in ev if x.get("kind") in ("error", "exception")), "")
        out.append({"id": r.name, "name": str(name), "time": f"{m.group(2)}:{m.group(3)}" if m else "", "dur": dur,
                    "result": str(result or ""), "error": str(err or ""), "rows": rows, "files": sorted(x.name for x in r.iterdir())})
    return out


def _dur(s: float) -> str:
    if not s:
        return ""
    if s < 90:
        return f"{s:.0f} 秒"
    m = round(s / 60)
    return f"{m} 分" if m < 90 else f"{m // 60} 時間 {m % 60} 分"


# ---- 作業場所 ----
def files(p: Path) -> dict[str, Path]:
    w = p / "workspace"
    if not w.is_dir():
        return {}
    return {str(f.relative_to(w)): f for f in sorted(w.rglob("*")) if f.is_file() and not any(x.startswith(".") or x == "__pycache__" for x in f.relative_to(w).parts)}


def _text(f: Path) -> str | None:
    if f.suffix not in TEXT_EXT and f.suffix:
        return None
    try:
        return f.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None


def changes(c: dict, col: str, day: str) -> tuple[dict, list, list, list]:
    """前に届いた日と比べた作業場所の変化：(今日のファイル, 増えた, 変わった, 消えた)．"""
    now = files(c["dir"] / col / day)
    before: dict[str, Path] = {}
    for d in [d for d in days(c, col) if d < day]:  # 作業場所は変わったファイルだけ届くこともあるので，前の日々の一番新しい版を重ねる
        before.update(files(c["dir"] / col / d))
    added = [k for k in now if k not in before]
    changed = [k for k in now if k in before and now[k].read_bytes() != before[k].read_bytes()]
    gone: list[str] = []  # 変わったファイルだけ届くこともあるので，消えたかどうかは分からない
    return {"now": now, "before": before}, added, changed, gone


# ---- タイムライン ----
def card(c: dict, col: str, day: str) -> str:
    p = c["dir"] / col / day
    qs, ans = diary(p)
    byid = {q.get("id"): q for q in qs}
    used = ans.get("involved")
    tk = talk(p, day)
    rs = runs(p)
    _, added, changed, _ = changes(c, col, day)
    head = f'<span class="mdate">{day[5:].replace("-", "/")}</span>'
    tags = []
    if used:
        tags.append(f'<span class="dtag{" no" if used == "いいえ" else ""}">使った：{e(str(used))}</span>')
    for k, v in ans.items():
        if byid.get(k, {}).get("type") == "scale" and v not in (None, ""):
            name = c["short"].get(k) or str(byid[k].get("text", k))[:12] + "…"  # 短い名前は planner.yaml の diaries.short
            tags.append(f'<span class="dtag" title="{e(byid[k].get("text", ""))}">{e(name)} {_scale(byid[k], v)}</span>')
    body = []
    for k, v in ans.items():
        q = byid.get(k, {})
        if q.get("type") in ("text", None) and isinstance(v, str) and v.strip() and k != "involved":
            body.append(f'<p class="dans"><b>{e(q.get("text", k))}</b>{e(v.strip())}</p>')
    user = [x for x in tk if x["who"] == "user"]
    stats = []
    if tk:
        stats.append(f"会話 {len(user)} 回（{e(user[0]['text'][:40]) if user else ''}…）" if user else f"会話 {len(tk)} 件")
    if rs:
        kinds = {}
        for r in rs:
            kinds[r["name"]] = kinds.get(r["name"], 0) + 1
        stats.append("実行 " + "，".join(f"{e(k)}×{n}" for k, n in kinds.items()))
    if added or changed:
        stats.append("ファイル " + "，".join([f"＋{e(x)}" for x in added] + [f"✎{e(x)}" for x in changed])[:160])
    if not (qs or tk or rs):
        stats.append("日誌なし（記録だけ）")
    key = f"日誌:{col}/{day}"
    return (f'<a class="dcard" href="/diary/{e(col)}/{day}" data-comment-key="{e(key)}" data-comment-label="{e(c["columns"][col])} {day}">'
            f'<div class="dhead">{head}{"".join(tags)}</div>{"".join(body)}'
            f'{"<ul class=dstats>" + "".join(f"<li>{s}</li>" for s in stats) + "</ul>" if stats else ""}</a>')


def timeline_html(c: dict) -> str:
    cols = list(c["columns"])
    all_days = sorted({d for col in cols for d in days(c, col)}, reverse=True)
    head = "".join(f"<div class=dcolh>{e(c['columns'][col])}（{len(days(c, col))} 日）</div>" for col in cols)
    rows = []
    for d in all_days:
        cells = "".join(f"<div class=dcell>{card(c, col, d) if (c['dir'] / col / d).is_dir() else ''}</div>" for col in cols)
        rows.append(cells)
    style = f"grid-template-columns: repeat({len(cols)}, minmax(0, 1fr))"
    return (f'<section class="diaries" data-comment-key="（日誌）" style="{style}">{head}{"".join(rows)}</section>'
            if all_days else f"<p>{e(str(c['dir']))} にまだ記録がありません．</p>")


# ---- 1 日分 ----
def day_html(c: dict, col: str, day: str) -> str:
    p = c["dir"] / col / day
    qs, ans = diary(p)
    parts = []
    # 日誌
    if qs or ans:
        li = []
        for q in qs or [{"id": k, "text": k} for k in ans]:
            v = ans.get(q.get("id"))
            v = "" if v is None else _scale(q, v) if q.get("type") == "scale" else e(str(v))
            li.append(f"<dt>{e(q.get('text', q.get('id', '')))}</dt><dd>{v or '<span class=dnone>（答えなし）</span>'}</dd>")
        parts.append(("日誌", f"<dl class=dqa>{''.join(li)}</dl>"))
    # 実行
    rs = runs(p)
    if rs:
        tr = "".join(f"<tr><td>{r['time']}</td><td><b>{e(r['name'])}</b></td><td>{_dur(r['dur'])}</td>"
                     f"<td>{e(r['result'])}{' <span class=derr>' + e(r['error']) + '</span>' if r['error'] else ''}</td>"
                     f"<td class=dfiles>{e('，'.join(r['files']))}</td></tr>" for r in rs)
        parts.append((f"実行（{len(rs)} 回）", f"<table class=druns><tr><th>時刻</th><th>動作</th><th>長さ</th><th>結果</th><th>記録</th></tr>{tr}</table>"))
    # 会話
    tk = talk(p, day)
    if tk:
        out, tools = [], []
        def flush():
            if tools:
                out.append(f"<details class=dtools><summary>Claude の操作 {len(tools)} 件</summary><ul>{''.join(f'<li>{e(x)}</li>' for x in tools)}</ul></details>")
                tools.clear()
        for x in tk:
            if x["who"] == "tool":
                tools.append(x["text"])
                continue
            flush()
            out.append(f'<div class="dmsg {x["who"]}"><span class=dt>{_hm(x["t"])}</span>{e(x["text"])}</div>')
        flush()
        parts.append((f"会話（発言 {sum(1 for x in tk if x['who'] == 'user')} 回）", f"<div class=dtalk>{''.join(out)}</div>"))
    # 作業場所
    fs, added, changed, gone = changes(c, col, day)
    if fs["now"]:
        items = []
        for k, f in fs["now"].items():
            mark = "＋ 増えた" if k in added else "✎ 変わった" if k in changed else ""
            t = _text(f)
            if k in changed and t is not None and (b := _text(fs["before"][k])) is not None:
                diff = "".join(difflib.unified_diff(b.splitlines(True), t.splitlines(True), "前", "この日", n=2))
                inner = f"<pre class=ddiff>{''.join(_diffline(ln) for ln in diff.splitlines(True))}</pre>"
            else:
                inner = f"<pre>{e(t[:20000])}</pre>" if t is not None else "<p class=dnone>（文字のファイルではない）</p>"
            items.append(f"<details{' open' if mark and k in changed else ''}><summary><code>{e(k)}</code> <span class=dmark>{mark}</span></summary>{inner}</details>")
        if gone:
            items.append(f"<p class=dnone>消えた：{e('，'.join(gone))}</p>")
        parts.append((f"作業場所のファイル（増えた {len(added)}，変わった {len(changed)}）", "".join(items)))
    if not parts:
        parts.append(("記録", "<p>この日の記録はありません．</p>"))
    secs = "".join(f'<section data-comment-key="{e(f"日誌:{col}/{day}:{h.split("（")[0]}")}" data-comment-label="{e(h)}"><h2>{e(h)}</h2>{b}</section>'
                   for h, b in parts)
    all_days = days(c, col)
    i = all_days.index(day) if day in all_days else -1
    prev = all_days[i - 1] if i > 0 else ""
    return (f'<article class="dday" data-day="{day}" data-prev="{prev}"><h1 id="d{day}">{e(c["columns"][col])} {day}</h1>{secs}</article>')


def day_page(c: dict, col: str, day: str) -> str:
    """1 日分のページ．下まで読むと，その前の日を続けて読み込む（/diary/<列>/<日付>?part=1 で 1 日分だけ返す）．"""
    all_days = days(c, col)
    i = all_days.index(day) if day in all_days else -1
    nav = ['<a href="/diary">一覧へ</a>', '<a href="/diary?view=cal">カレンダー</a>']
    if 0 <= i < len(all_days) - 1:
        nav.insert(0, f'<a href="/diary/{e(col)}/{all_days[i + 1]}">↑ 次の日（{all_days[i + 1]}）</a>')
    return (f'<nav class="dnav">{"".join(nav)}</nav><div id="ddays" data-col="{e(col)}">{day_html(c, col, day)}</div>'
            '<p id="dmore" class="dnone">前の日を読み込み中…</p>' + MORE_JS)


MORE_JS = """<script>
(() => {
  const box = document.getElementById("ddays"), more = document.getElementById("dmore");
  let busy = false;
  const next = () => box.lastElementChild?.dataset.prev || "";
  const load = async () => {
    const d = next();
    if (busy || !d) { if (!d) more.textContent = "これより前の記録はありません"; return; }
    busy = true;
    try {
      const r = await fetch(`/diary/${encodeURIComponent(box.dataset.col)}/${d}?part=1`);
      if (!r.ok) throw new Error(r.status);
      box.insertAdjacentHTML("beforeend", await r.text());
    } catch (err) { more.textContent = "前の日を読み込めませんでした"; return; }
    busy = false;
    if (!next()) more.textContent = "これより前の記録はありません";
  };
  new IntersectionObserver((es) => { if (es.some((x) => x.isIntersecting)) load(); }, { rootMargin: "600px" }).observe(more);
})();
</script>"""


# ---- カレンダー ----
def calendar_html(c: dict) -> str:
    """月ごとのカレンダー．日ごとに列（世帯など）の印を並べ，押すとその日を開く．新しい月が上．"""
    import calendar as _cal
    cols = list(c["columns"])
    have = {col: set(days(c, col)) for col in cols}
    alld = sorted(set().union(*have.values())) if cols else []
    if not alld:
        return f"<p>{e(str(c['dir']))} にまだ記録がありません．</p>"
    y0, m0 = map(int, alld[0][:7].split("-"))
    y1, m1 = map(int, alld[-1][:7].split("-"))
    months = []
    y, m = y1, m1
    while (y, m) >= (y0, m0):
        months.append((y, m))
        y, m = (y, m - 1) if m > 1 else (y - 1, 12)
    legend = "".join(f'<span class="dchip c{k}">{e(c["columns"][col])}</span>' for k, col in enumerate(cols))
    out = [f'<p class="dlegend">{legend}<span class=dnone>色が濃い：ロボットを使った日．数字は尺度の答え</span></p>']
    for y, m in months:
        cells = []
        for week in _cal.Calendar(firstweekday=0).monthdatescalendar(y, m):
            for d in week:
                ds = d.isoformat()
                if d.month != m:
                    cells.append("<div class='dday0 out'></div>")
                    continue
                chips = []
                for k, col in enumerate(cols):
                    if ds not in have[col]:
                        continue
                    qs, ans = diary(c["dir"] / col / ds)
                    sc = next((str(ans[q["id"]]) for q in qs if q.get("type") == "scale" and ans.get(q.get("id")) not in (None, "")), "")
                    used = ans.get("involved")
                    cls = "used" if used == "はい" else "no" if used == "いいえ" else "rec"
                    chips.append(f'<a class="dchip c{k} {cls}" href="/diary/{e(col)}/{ds}" title="{e(c["columns"][col])} {ds}">{e(c["columns"][col])}{" " + e(sc) if sc else ""}</a>')
                cells.append(f"<div class='dday0'><span class=dn>{d.day}</span>{''.join(chips)}</div>")
        head = "".join(f"<div class=dwk>{w}</div>" for w in "月火水木金土日")
        out.append(f'<section data-comment-key="日誌:{y}-{m:02d}" data-comment-label="{y} 年 {m} 月"><h2>{y} 年 {m} 月</h2><div class="dcal">{head}{"".join(cells)}</div></section>')
    return "".join(out)


def switch(view: str) -> str:
    a = '<a href="/diary"{}>タイムライン</a><a href="/diary?view=cal"{}>カレンダー</a>'
    return '<nav class="dnav dswitch">' + a.format(' class="on"' if view != "cal" else "", ' class="on"' if view == "cal" else "") + "</nav>"


def _diffline(ln: str) -> str:
    cls = "add" if ln.startswith("+") and not ln.startswith("+++") else "del" if ln.startswith("-") and not ln.startswith("---") else ""
    return f'<span class="{cls}">{e(ln)}</span>' if cls else e(ln)
