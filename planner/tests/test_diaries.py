"""作業日誌のタイムライン（planner/diaries.py）．pixi run test．"""

import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # planner/

import diaries  # noqa: E402


class DiaryTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        d1, d2 = base / "a" / "2026-01-01", base / "a" / "2026-01-02"
        for d in (d1, d2):
            (d / "workspace").mkdir(parents=True)
        (d1 / "workspace" / "m.py").write_text("x = 1\n")
        (d2 / "workspace" / "m.py").write_text("x = 2\n")
        (d2 / "workspace" / "n.py").write_text("y = 1\n")
        (d2 / "diary.json").write_text(json.dumps({
            "questions": [{"id": "did", "text": "したこと", "type": "text"}, {"id": "ef", "text": "自信", "type": "scale", "max": 7}],
            "answers": {"did": "<動かした>", "ef": 5}}), encoding="utf-8")
        (d2 / "conversations").mkdir()
        (d2 / "conversations" / "c.jsonl").write_text("\n".join(json.dumps(x) for x in [
            {"type": "user", "timestamp": "2026-01-02T03:00:00Z", "message": {"content": "<app-context>x</app-context>こんにちは"}},
            {"type": "assistant", "timestamp": "2026-01-02T03:00:05Z", "message": {"content": [
                {"type": "text", "text": "はい"}, {"type": "tool_use", "name": "Read", "input": {"file_path": "m.py"}}]}},
            {"type": "user", "timestamp": "2025-12-01T03:00:00Z", "message": {"content": "前の日の発言"}},
        ]), encoding="utf-8")
        r = d2 / "runs" / "20260102-120000_wave"
        r.mkdir(parents=True)
        (r / "events.jsonl").write_text('{"t": 0, "kind": "session_start"}\n{"t": 12, "kind": "result", "text": "振った"}\n')
        self.c = {"dir": base, "columns": {"a": "A さん"}, "title": "作業日誌", "short": {"ef": "自信"}}

    def tearDown(self):
        self.tmp.cleanup()

    def test_timeline(self):
        h = diaries.timeline_html(self.c)
        self.assertIn("A さん（2 日）", h)
        self.assertIn("&lt;動かした&gt;", h)  # 答えは escape する
        self.assertIn("自信 <span", h)
        self.assertIn("会話 1 回（こんにちは", h)  # その日の発言だけ．頭の知らせは除く
        self.assertIn("wave×1", h)
        self.assertIn("＋n.py", h)
        self.assertIn("✎m.py", h)

    def test_day(self):
        h = diaries.day_html(self.c, "a", "2026-01-02")
        self.assertIn("data-prev=\"2026-01-01\"", h)
        self.assertIn("カレンダー", diaries.switch("cal"))
        self.assertIn("2026 年 1 月", diaries.calendar_html(self.c))
        self.assertIn("振った", h)
        self.assertIn("12 秒", h)
        self.assertIn("Claude の操作 1 件", h)
        self.assertNotIn("前の日の発言", h)
        self.assertIn('<span class="add">+x = 2', h)
        self.assertIn("↑ 次の日（2026-01-02）", diaries.day_page(self.c, "a", "2026-01-01"))

    def test_day_dir(self):
        self.assertIsNone(diaries.day_dir(self.c, "b", "2026-01-02"))  # 設定に無い列
        self.assertIsNone(diaries.day_dir(self.c, "a", "../x"))
        self.assertIsNotNone(diaries.day_dir(self.c, "a", "2026-01-01"))


if __name__ == "__main__":
    unittest.main()
