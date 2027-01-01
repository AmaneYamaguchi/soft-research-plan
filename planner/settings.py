"""プロジェクトの場所と設定（planner.yaml）．

画面のコード（planner/）と，見せる研究計画（docs/ など）は別の場所に置ける．
- fork して使うとき：このリポジトリの直下がプロジェクト（既定）．
- 別のリポジトリから submodule として使うとき：server.py に --root <そのリポジトリ> を渡す（環境変数 PLANNER_ROOT でもよい）．

設定はプロジェクトの直下の planner.yaml．無ければ既定値で動く（書き方は README.md の「設定」）．
pages.py は直すたびに読み直されるが，このモジュールは読み直さない（ROOT を起動時に一度だけ決めるため）．
planner.yaml は変わるたびに読み直す．
"""

from __future__ import annotations

import os
from pathlib import Path

import yaml

HERE = Path(__file__).resolve().parent
ROOT = Path(os.environ.get("PLANNER_ROOT") or HERE.parent).resolve()

# 種類（kind）の既定：色と，グラフの横の流れでの列（小さいほど左）
DEFAULT_KINDS = {
    "問い": {"color": "#c03a5b", "column": 1},
    "問題意識": {"color": "#b35c1e", "column": 2},
    "前提": {"color": "#7a6a58", "column": 2},
    "先行研究": {"color": "#5b6bbf", "column": 3},
    "主張": {"color": "#8b4fb3", "column": 3.5},
    "論点": {"color": "#b08a00", "column": 3.5},
    "手法": {"color": "#2f8a6b", "column": 4},
    "プロトタイプ": {"color": "#1f7fa8", "column": 4.2},
    "観察": {"color": "#8a5a3c", "column": 5},
    "実験": {"color": "#4c8a2f", "column": 6},
}

DEFAULTS = {
    "title": "研究計画",              # タブの題の後ろに付く名前，アプリどうしの会話での名前
    "storage_prefix": "srp",          # ブラウザの localStorage の名前の頭（同じ PC で複数のプロジェクトを開くときに分ける）
    "app_note": "",                   # Claude の欄への追加の説明（プロジェクト固有のこと）
    "dock_mcp": "",                   # Claude の欄に足す道具（MCP）．"<直下からのファイル>:<関数>"．関数は {名前: MCP サーバ} を返す（claude-dock の extra_mcp）
    "paths": {
        "docs": "docs",
        "overview": "docs/overview.md",   # グラフの「道筋」になる文書
        "nodes": "docs/plan/nodes",
        "groups": "docs/plan/groups.yaml",
        "views": "docs/plan/views",
        "notes": "references/notes",      # 文献メモ（1本1ファイル）
        "bib": "references/references.bib",
        "pdfs": "",                       # 書庫に無いときに見る，プロジェクトの中の PDF の置き場所（任意）
        "state": ".planner-state",        # 外向けの公開の設定（access.json）．git に入れない
    },
    # 上のタブ．doc は docs/ からの相対パス．nodes: true の文書は，ノードへのリンクを印にして脇に浮かべる
    "tabs": [
        {"name": "グラフ", "href": "/plan", "key": "plan"},
        {"name": "研究計画", "doc": "overview.md", "nodes": True},
        {"name": "関連研究", "href": "/refs", "key": "refs"},
    ],
    # ミーティング・連絡のタイムライン（任意）．docs/meetings/<相手>/<YYYY-MM-DD>-<名前>.md を相手ごとに並べる．
    # 例 {"doc": "meetings.md", "columns": {"coauthors": "共著者", "participants": "参加者"}}．tabs にも同じ doc を置く
    "meetings": None,
    # 作業日誌のタイムライン（任意）．<dir>/<列>/<YYYY-MM-DD>/ に届いた 1 日分の記録を /diary に日付ごと・列ごとに並べる（planner/diaries.py）．
    # 例 {"dir": "~/inbox", "columns": {"a": "A さん"}, "title": "作業日誌", "short": {"efficacy": "自信"}}．tabs に {name: 作業日誌, href: /diary, key: diary} を置く
    "diaries": None,
    "note_implication": "この研究",   # 文献メモの「## この研究…への示唆」の見出しの頭（関連研究の一覧に出す）
    "kinds": DEFAULT_KINDS,
}

_cache: dict = {"mtime": None, "data": None}


def path(name: str) -> Path:
    return ROOT / get()["paths"][name]


def get() -> dict:
    """planner.yaml を既定値に重ねたもの（変わったら読み直す）．"""
    f = ROOT / "planner.yaml"
    try:
        m = f.stat().st_mtime
    except OSError:
        m = None
    if _cache["data"] is None or m != _cache["mtime"]:
        user = {}
        if m is not None:
            try:
                user = yaml.safe_load(f.read_text(encoding="utf-8")) or {}
            except yaml.YAMLError as e:
                print(f"planner.yaml が読めない（既定値で動く）：{e}", flush=True)
        d = {**DEFAULTS, **{k: v for k, v in user.items() if k in DEFAULTS}}
        d["paths"] = {**DEFAULTS["paths"], **(user.get("paths") or {})}
        _cache.update(mtime=m, data=d)
    return _cache["data"]
