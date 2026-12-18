from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "python_deps"))
sys.path.insert(0, str(ROOT / "_internal" / "extensions"))
import wechat_mute as guard


class MuteGuardTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / "app.db"
        self.db = sqlite3.connect(self.path)
        self.db.executescript("""
        create table contact_states(
          id integer primary key,device_id integer,account_key text,contact text,
          closed_for_manual integer default 0,updated_at text
        );
        create table inbox_items(id integer primary key,device_id integer,account_key text,contact text,status text);
        create table hid_u2_review(inbox_id integer primary key,reason text,prior_status text,decision text default '');
        create table assignments(id integer primary key,inbox_id integer,status text,last_error text default '');
        create table commands(id integer primary key,assignment_id integer,status text,detail text default '');
        insert into contact_states(id,device_id,account_key,contact) values(40,1,'account-1','人生');
        insert into contact_states(id,device_id,account_key,contact) values(41,2,'account-2','人生');
        """)
        guard.migrate(self.path)

    def tearDown(self):
        self.db.close()
        self.temp.cleanup()

    def mute(self, value=1, ident=40):
        self.db.execute("update contact_states set muted=? where id=?", (value, ident))

    def test_history_schema_is_migrated_without_deleting_contacts(self):
        columns = {x[1] for x in self.db.execute("pragma table_info(contact_states)")}
        self.assertTrue({"muted", "muted_at", "muted_source", "muted_note"}.issubset(columns))
        self.assertEqual(self.db.execute("select count(*) from contact_states").fetchone()[0], 2)
        self.assertEqual(self.db.execute("select muted from contact_states where id=40").fetchone()[0], 0)

    def test_muted_new_inbox_is_manual_and_never_gets_active_assignment(self):
        self.mute()
        self.db.execute("insert into inbox_items values(900,1,'account-1','人生','queued')")
        self.assertEqual(self.db.execute("select status from inbox_items where id=900").fetchone()[0], "manual")
        self.assertIn("免打扰", self.db.execute("select reason from hid_u2_review where inbox_id=900").fetchone()[0])
        self.db.execute("insert into assignments values(410,900,'pending','')")
        self.assertEqual(self.db.execute("select status from assignments where id=410").fetchone()[0], "cancelled")
        self.db.execute("insert into commands values(500,410,'queued','')")
        self.assertEqual(self.db.execute("select status from commands where id=500").fetchone()[0], "cancelled")

    def test_enabling_mute_cancels_existing_pending_work_and_commands(self):
        self.db.execute("insert into inbox_items values(901,1,'account-1','人生','queued')")
        self.db.execute("insert into assignments values(411,901,'running','')")
        self.db.execute("insert into commands values(501,411,'queued','')")
        self.mute()
        self.assertEqual(self.db.execute("select status from assignments where id=411").fetchone()[0], "cancelled")
        self.assertEqual(self.db.execute("select status from commands where id=501").fetchone()[0], "cancelled")
        self.assertEqual(self.db.execute("select status from inbox_items where id=901").fetchone()[0], "manual")
        self.assertEqual(self.db.execute("select closed_for_manual from contact_states where id=40").fetchone()[0], 0)

    def test_command_insert_rechecks_mute_even_for_old_assignment(self):
        self.db.execute("insert into inbox_items values(902,1,'account-1','人生','queued')")
        self.db.execute("insert into assignments values(412,902,'running','')")
        self.mute()
        self.db.execute("update assignments set status='running' where id=412")
        self.db.execute("insert into commands values(502,412,'queued','')")
        self.assertEqual(self.db.execute("select status from commands where id=502").fetchone()[0], "cancelled")
        self.assertEqual(self.db.execute("select status from assignments where id=412").fetchone()[0], "cancelled")

    def test_same_name_on_other_account_is_not_blocked(self):
        self.mute()
        self.db.execute("insert into inbox_items values(903,2,'account-2','人生','queued')")
        self.db.execute("insert into assignments values(413,903,'pending','')")
        self.db.execute("insert into commands values(503,413,'queued','')")
        self.assertEqual(self.db.execute("select status from inbox_items where id=903").fetchone()[0], "queued")
        self.assertEqual(self.db.execute("select status from assignments where id=413").fetchone()[0], "pending")
        self.assertEqual(self.db.execute("select status from commands where id=503").fetchone()[0], "queued")

    def test_unmute_does_not_fabricate_success_or_resend_old_commands(self):
        self.db.execute("insert into inbox_items values(904,1,'account-1','人生','queued')")
        self.db.execute("insert into assignments values(414,904,'running','')")
        self.db.execute("insert into commands values(504,414,'queued','')")
        self.mute(1)
        self.mute(0)
        self.assertEqual(self.db.execute("select status from commands where id=504").fetchone()[0], "cancelled")
        self.assertEqual(self.db.execute("select status from assignments where id=414").fetchone()[0], "cancelled")
        self.db.execute("insert into inbox_items values(905,1,'account-1','人生','queued')")
        self.assertEqual(self.db.execute("select status from inbox_items where id=905").fetchone()[0], "queued")


if __name__ == "__main__":
    unittest.main(verbosity=2)
