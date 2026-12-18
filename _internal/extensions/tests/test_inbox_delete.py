from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest
from contextlib import closing

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "python_deps"))
sys.path.insert(0, str(ROOT / "_internal" / "extensions"))

from fastapi import FastAPI, HTTPException
import u2_review


class InboxDeleteTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "app.db"
        with closing(sqlite3.connect(self.path)) as db, db:
            db.executescript("""
                create table inbox_items(id integer primary key, device_id integer, contact text, text text, status text);
                create table assignments(id integer primary key, inbox_id integer);
                create table hid_u2_review(inbox_id integer primary key, reason text, prior_status text, decision text default '');
                create table hid_u3_repeats(inbox_id integer primary key, first_id integer, reason text);
                create table hid_u3_dialogue(inbox_id integer primary key, original_id integer);
                insert into inbox_items values(1,1,'老客户','积压测试','manual');
                insert into hid_u2_review values(1,'人工处理','manual','');
                insert into hid_u3_repeats values(1,1,'测试');
                insert into hid_u3_dialogue values(1,99);
            """)
        app = FastAPI()
        u2_review.install(app, lambda request: None, self.path)
        self.decide = next(route.endpoint for route in app.routes if getattr(route, "path", "") == "/api/admin/u2/review/{ident}")

    def tearDown(self):
        self.tmp.cleanup()

    def body(self, **changes):
        value = {"action": "delete", "confirm": "删除本机私信记录", "contact": "老客户", "text": "积压测试"}
        value.update(changes)
        return value

    def test_manual_delete_removes_only_local_inbox_records(self):
        result = self.decide(1, self.body(), None)
        self.assertEqual(result["scope"], "local_inbox_only")
        with closing(sqlite3.connect(self.path)) as db, db:
            for table in ("inbox_items", "hid_u2_review", "hid_u3_repeats", "hid_u3_dialogue"):
                self.assertEqual(db.execute("select count(*) from " + table).fetchone()[0], 0)

    def test_delete_requires_current_text_and_explicit_confirmation(self):
        with self.assertRaises(HTTPException) as caught:
            self.decide(1, self.body(confirm=""), None)
        self.assertEqual(caught.exception.status_code, 409)
        with closing(sqlite3.connect(self.path)) as db, db:
            self.assertEqual(db.execute("select count(*) from inbox_items").fetchone()[0], 1)

    def test_delete_protects_linked_assignment_and_repeat_anchor(self):
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("insert into assignments values(10,1)")
        with self.assertRaises(HTTPException) as caught:
            self.decide(1, self.body(), None)
        self.assertIn("关联接待作业", caught.exception.detail)
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("delete from assignments")
            db.execute("insert into inbox_items values(2,1,'老客户','重复','manual')")
            db.execute("insert into hid_u3_repeats values(2,1,'重复')")
        with self.assertRaises(HTTPException) as caught:
            self.decide(1, self.body(), None)
        self.assertIn("重复组首条", caught.exception.detail)


if __name__ == "__main__":
    unittest.main()
