"""研究計画の画面．docs/ の Markdown と柔らかい研究計画のグラフを見せ，右下に Claude の欄（claude-dock）を置く．

    pixi run serve [--port 8795] [--root <プロジェクト>]

--root を渡さなければ，このリポジトリの直下をプロジェクトとして読む（fork して使うとき）．
別のリポジトリから submodule として使うときは，そのリポジトリを --root に渡す．
"""

from __future__ import annotations

import argparse
import html
import io
import json
import mimetypes
import re
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

from claude_dock import DockConfig
from claude_dock.comments import get_store
from claude_dock.httpserver import COMMENTS, STATIC_PREFIX, handle_get, handle_post, is_local_or_tailscale, register
from claude_dock.identity import who as default_who

import importlib
import importlib.util
import os
import sys


def _root_from_argv() -> None:
    """--root は settings を読む前に決める（pages・access が import のときに場所を読むため）．"""
    for i, a in enumerate(sys.argv):
        if a == "--root" and i + 1 < len(sys.argv):
            os.environ["PLANNER_ROOT"] = str(Path(sys.argv[i + 1]).resolve())
        elif a.startswith("--root="):
            os.environ["PLANNER_ROOT"] = str(Path(a.split("=", 1)[1]).resolve())


_root_from_argv()

import settings  # noqa: E402  planner/settings.py（プロジェクトの場所と planner.yaml）
import access  # planner/access.py（外から来た共著者．python planner/server.py で planner/ が sys.path の頭に入る）

import diaries  # noqa: E402  planner/diaries.py（作業日誌のタイムライン）
import pages as _pages  # planner/pages.py（中身．変わったら読み直す）

def _stamp():
    f = settings.ROOT / "planner.yaml"
    return Path(_pages.__file__).stat().st_mtime, f.stat().st_mtime if f.is_file() else None


_pages_mtime = _stamp()


def P():
    """pages を返す．pages.py か planner.yaml が直されていたら読み直す（起動し直さずに効くように）．"""
    global _pages, _pages_mtime
    m = _stamp()
    if m != _pages_mtime:
        try:
            _pages = importlib.reload(_pages)
            _pages_mtime = m
        except Exception as e:  # 書きかけで読めないときは前のまま
            print(f"pages.py を読み直せない：{e}", flush=True)
    return _pages


REPO = settings.ROOT
HERE = Path(__file__).resolve().parent


# 外から来た共著者（Cloudflare 経由）に見せてよい道（docs/ は全部見せる）
GUEST_PAGES = ("/", "/plan", "/refs", "/diary", "/api/plan", "/plan.js", "/style.css", COMMENTS)
GUEST_OPS = {"add", "reply", "edit", "delete"}  # comment の権限でできること
EDIT_OPS = GUEST_OPS | {"task", "state"}  # edit の権限：タスクを作る・状態を変えるまで
DOCK_TAG = re.compile(r"<claude-dock\b[^>]*></claude-dock>")
NO_CLAUDE = '<button class="dock-off" disabled title="このプロジェクトのオーナー以外は Claude にアクセスできません">Claude</button>'


def make_handler(config: DockConfig) -> type[BaseHTTPRequestHandler]:
    """画面の要求を受ける Handler（config ごとに作る．試験でも使う）．"""

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        guest: access.Guest | None = None

        def send(self, body: bytes, ctype: str, status=HTTPStatus.OK):
            if self.guest and ctype.startswith("text/html"):  # 外の人には Claude の欄を置かず，薄いボタンだけ
                body = DOCK_TAG.sub(NO_CLAUDE, body.decode("utf-8")).encode()
            self.send_response(status)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def deny(self, msg: str) -> bool:
            body = f"<!doctype html><meta charset=utf-8><title>403</title><p style='font:15px sans-serif;margin:3em'>{msg}</p>".encode()
            self.guest = None
            self.send(body, "text/html; charset=utf-8", HTTPStatus.FORBIDDEN)
            return True

        def chat_ok(self) -> bool:
            """Claude の欄を使える接続元か（この PC・Tailscale から直に来たものだけ．トンネル経由もこの PC から来たように見える）．"""
            return is_local_or_tailscale(self.client_address[0]) and not access.via_cloudflare(self.headers)

        def who(self) -> dict:
            if self.guest:  # kind を guest にしない（claude-dock は guest に名乗った名前を許すので，なりすませてしまう）
                return {"name": access.guest_name(self.guest), "kind": "member"}
            return access.owner_name(default_who(self.client_address[0]))  # 「名前（自宅）」のように（access.json の owner）

        def refuse(self, post: bool = False) -> bool:
            """断ったら True．この PC と Tailscale の端末には全部を見せる．
            Cloudflare 経由の人は，Access を通り access.json に登録された共著者だけ．見るだけ／コメントまで／編集まで（タスクと PDF）．"""
            self.guest = None
            if not access.via_cloudflare(self.headers):
                if is_local_or_tailscale(self.client_address[0]):
                    return False
                self.send_error(HTTPStatus.FORBIDDEN)
                return True
            g = access.guest(self.headers)
            if g is None:
                return self.deny("このページを見る権限がありません．持ち主に，メールを登録してもらってください．")
            self.guest = g
            path = urlsplit(self.path).path
            if path.startswith(("/api/chat", STATIC_PREFIX + "api")) and path != COMMENTS:
                return self.deny("このプロジェクトのオーナー以外は Claude にアクセスできません．")
            if not post:
                ok = path in GUEST_PAGES or path.startswith((STATIC_PREFIX, "/doc/", "/ref/", "/fonts/", "/diary/")) \
                    or (path.startswith("/pdf/") and g.can("edit"))  # 書庫の PDF は edit の権限から
            else:
                ok = (path == COMMENTS and g.can("comment") and self.guest_op_ok()) \
                    or (path == "/api/check" and g.can("edit"))  # 文書のチェックボックスは edit の権限から
            return False if ok else self.deny("この操作をする権限がありません．")

        def pdf_ok(self) -> bool:
            return not self.guest or self.guest.can("edit")

        def guest_op_ok(self) -> bool:
            """外の人のコメントの操作を確かめる（本文を読んで，claude-dock が読み直せるように戻す）．"""
            n = int(self.headers.get("Content-Length", 0) or 0)
            raw = self.rfile.read(n)
            self.rfile = io.BytesIO(raw)
            try:
                data = json.loads(raw or b"{}")
            except ValueError:
                return True  # 形の誤りは claude-dock が答える
            ops = EDIT_OPS if self.guest and self.guest.can("edit") else GUEST_OPS
            return isinstance(data, dict) and data.get("as") != "claude" and data.get("op") in ops

        def guest_comments(self):
            """外の人へのコメントの一覧（回収待ちの数は見せない）．"""
            q = parse_qs(urlsplit(self.path).query)
            store = get_store(config.comments_path)
            rev = store.rev()
            out = {"rev": rev, "same": True} if q.get("rev", [""])[0] == rev else \
                {"rev": rev, "items": store.list(q.get("page", [None])[0]), "pending": 0, "me": self.who()}
            self.send(json.dumps(out, ensure_ascii=False).encode(), "application/json; charset=utf-8")

        def do_GET(self):
            if self.refuse():
                return
            if self.guest and urlsplit(self.path).path == COMMENTS:
                self.guest_comments()
                return
            if handle_get(self, config, allow=lambda h: h.chat_ok(), allow_comment=lambda h: bool(h.guest) or h.chat_ok(),
                          who=lambda h: h.who()):
                return
            path = urlsplit(self.path).path
            if path == "/plan":
                self.send(P().fill("plan.html", title=f"グラフ — {html.escape(P().TITLE)}", tabs=P().tabs_html("plan")).encode(), "text/html; charset=utf-8")
                return
            if path == "/refs":  # 関連研究のタイムライン
                self.send(P().refs_html(not self.pdf_ok()).encode(), "text/html; charset=utf-8")
                return
            if path == "/diary" or path.startswith("/diary/"):  # 作業日誌のタイムラインと 1 日分
                if self.diary(path):
                    return
            if path == "/api/plan":
                self.send(json.dumps(P().load_plan(), ensure_ascii=False).encode(), "application/json; charset=utf-8")
                return
            if path.startswith("/ref/") and re.fullmatch(r"[\w-]+", key := path[5:]) and (P().REFS / f"{key}.md").is_file():
                body = P().MD.render((P().REFS / f"{key}.md").read_text(encoding="utf-8"))
                pdf = "" if not self.pdf_ok() else (' data-pdf="1"' if P().find_pdf(key) else ' data-pdf=""')  # 書庫の PDF は持ち主と edit の権限の人だけ
                self.send(P().fill("index.html", title=html.escape(key), tabs=P().tabs_html("", key), path=P().rel_root(P().REFS / f"{key}.md"),
                               body=f'<section data-comment-key="{key}"{pdf}>{body}</section>').encode(),
                          "text/html; charset=utf-8")
                return
            if path.startswith("/pdf/") and re.fullmatch(r"[\w-]+", key := path[5:]) and self.pdf_ok():  # 書庫の PDF（持ち主と edit の権限の人）
                f = P().find_pdf(key)
                if f:
                    self.send(f.read_bytes(), "application/pdf")
                    return
            if path.startswith("/fonts/") and re.fullmatch(r"[\w-]+\.woff2", name := path[7:]) and (HERE / "fonts" / name).is_file():
                self.send((HERE / "fonts" / name).read_bytes(), "font/woff2")  # 硬さの字体
                return
            if path in ("/plan.js",):
                self.send((HERE / "plan.js").read_bytes(), "text/javascript; charset=utf-8")
                return
            if path == "/":
                self.send_response(HTTPStatus.FOUND)
                self.send_header("Location", "/plan")
                self.end_headers()
                return
            if path.startswith("/doc/") and (f := P().inside_docs(path[5:])):
                if f.suffix == ".md":
                    self.send(P().page_html(f.relative_to(P().DOCS)).encode(), "text/html; charset=utf-8")
                else:  # 文書の中の絵など
                    self.send(f.read_bytes(), mimetypes.guess_type(f.name)[0] or "application/octet-stream")
                return
            if path == "/style.css":
                self.send((HERE / "style.css").read_bytes(), "text/css; charset=utf-8")
                return
            self.send_error(HTTPStatus.NOT_FOUND)

        def diary(self, path: str) -> bool:
            c = diaries.config(settings.get())
            if not c:
                return False
            q = parse_qs(urlsplit(self.path).query)
            if path == "/diary":
                view = q.get("view", [""])[0]
                body = diaries.switch(view) + (diaries.calendar_html(c) if view == "cal" else diaries.timeline_html(c))
                title, where = c["title"], str(c["dir"])
            else:
                m = re.fullmatch(r"/diary/([^/]+)/(\d{4}-\d{2}-\d{2})", unquote(path))
                if not m or not diaries.day_dir(c, m.group(1), m.group(2)):
                    return False
                if q.get("part"):  # 下まで読んだときに続けて読み込む 1 日分
                    self.send(diaries.day_html(c, m.group(1), m.group(2)).encode(), "text/html; charset=utf-8")
                    return True
                body, title, where = diaries.day_page(c, m.group(1), m.group(2)), f"{c['title']} {m.group(1)} {m.group(2)}", str(c["dir"] / m.group(1))
            self.send(P().fill("index.html", title=html.escape(f"{title} — {P().TITLE}"), tabs=P().tabs_html("diary"),
                               path=html.escape(where), body=body).encode(), "text/html; charset=utf-8")
            return True

        def do_POST(self):
            if self.refuse(post=True):
                return
            if urlsplit(self.path).path == "/api/check":  # 文書のチェックボックスを Markdown に書き戻す
                try:
                    d = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0) or 0)) or b"{}")
                    ok = P().toggle_check(str(d.get("path", "")), d.get("i"), bool(d.get("checked")))
                except (ValueError, AttributeError):
                    ok = False
                return self.send(b"ok", "text/plain; charset=utf-8") if ok else self.send_error(HTTPStatus.BAD_REQUEST)
            if not handle_post(self, config, allow=lambda h: h.chat_ok(), allow_comment=lambda h: bool(h.guest) or h.chat_ok(),
                               who=lambda h: h.who()):
                self.send_error(HTTPStatus.NOT_FOUND)

    return Handler


def extra_mcp() -> dict:
    """planner.yaml の dock_mcp（"<直下からのファイル>:<関数>"）が返す道具を Claude の欄に足す．無い・読めないときは足さない．"""
    spec = (settings.get().get("dock_mcp") or "").strip()
    if not spec:
        return {}
    file, _, func = spec.rpartition(":")
    try:
        sp = importlib.util.spec_from_file_location("planner_dock_mcp", settings.ROOT / file)
        mod = importlib.util.module_from_spec(sp)
        sp.loader.exec_module(mod)
        return getattr(mod, func)() or {}
    except Exception as e:  # noqa: BLE001  道具が無くても欄は動かす
        print(f"dock_mcp を読めない（道具を足さずに動く）：{e}", flush=True)
        return {}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8795)
    ap.add_argument("--host", default="0.0.0.0", help="待つ口（既定はすべて．断るのは refuse）")
    ap.add_argument("--root", help="見せるプロジェクト（docs/ や planner.yaml のあるディレクトリ）．既定はこのリポジトリの直下")
    a = ap.parse_args()
    config = DockConfig(cwd=REPO, app_name=f"{P().TITLE}の画面", app_note=P().app_note(), comments=True,
                        peer_name=P().TITLE, extra_mcp=extra_mcp)  # アプリどうしの会話での名前（@ の候補・吹き出しに出る）
    Handler = make_handler(config)

    print(f"{P().TITLE}の画面（{REPO}）：http://127.0.0.1:{a.port}/（Tailscale からは http://<この PC の名前>:{a.port}/）", flush=True)
    srv = ThreadingHTTPServer((a.host, a.port), Handler)
    srv.daemon_threads = True
    register(config, a.port)  # 同じ PC のほかのアプリ（claude-dock を使うもの）の一覧に載せる
    tunnel = access.start_tunnel()  # access.json に tunnel があれば，外向けの URL も立てる
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        if tunnel:
            tunnel.terminate()


if __name__ == "__main__":
    main()
