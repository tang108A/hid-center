from pathlib import Path
import json
import sqlite3
import sys
import time
import unittest
from contextlib import closing

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "python_deps"))
sys.path.insert(0, str(ROOT / "_internal" / "extensions"))

import line_ai as ai


def database():
    db = sqlite3.connect(":memory:")
    db.row_factory = sqlite3.Row
    ai.init(db)
    return db


def request(route="copy", key="task-1:copy:abc"):
    return {"route": route, "task_id": "task-1", "idempotency_key": key,
            "requested_model": "auto", "prompt_version": ai.ROUTES[route]["prompt_version"]}


class AIRouterTests(unittest.TestCase):
    def test_defaults_are_persistent_and_route_specific(self):
        with closing(database()) as db:
            original = ai.configs(db)
            self.assertEqual(set(original), {"copy", "storyboard", "quality", "audio_tag"})
            changed = {route: dict(value) for route, value in original.items()}
            changed["copy"].update(model="fixed-copy", fallback_model="backup-copy", timeout_ms=42000)
            changed["quality"].update(model="fast-quality", max_retries=0)
            saved = ai.save_configs(db, changed)
            self.assertEqual(saved["copy"]["model"], "fixed-copy")
            self.assertEqual(ai.configs(db)["copy"]["fallback_model"], "backup-copy")
            self.assertEqual(ai.configs(db)["quality"]["max_retries"], 0)
            self.assertEqual(ai.configs(db)["storyboard"]["prompt_version"], "storyboard.f20.v1")

    def test_invalid_provider_url_credentials_and_limits_are_rejected(self):
        with closing(database()) as db:
            value = ai.configs(db)
            value["copy"]["model"] = "https://example.com/v1?key=secret"
            with self.assertRaises(ValueError):
                ai.save_configs(db, value)
            value = ai.configs(db);value["copy"]["timeout_ms"] = 1000
            with self.assertRaises(ValueError):
                ai.save_configs(db, value)
            value = ai.configs(db);value["copy"]["max_retries"] = 9
            with self.assertRaises(ValueError):
                ai.save_configs(db, value)

    def test_successful_result_is_reused_by_idempotency_key(self):
        with closing(database()) as db:
            started = ai.begin(db, request())
            self.assertEqual(started["status"], "running")
            finished = ai.finish(db, {"run_id": started["run_id"], "status": "succeeded",
                                      "actual_model": "actual-copy", "duration_ms": 321,
                                      "usage": {"total_tokens": 88}, "result": {"title": "候场问收工"},
                                      "trace": [{"model": "auto", "status": "succeeded"}]})
            self.assertEqual(finished["actual_model"], "actual-copy")
            cached = ai.begin(db, request())
            self.assertTrue(cached["cached"])
            self.assertEqual(cached["result"]["title"], "候场问收工")
            self.assertEqual(cached["cache_hits"], 1)
            self.assertEqual(db.execute("select count(*) from ai_runs").fetchone()[0], 1)

    def test_running_lease_blocks_duplicate_and_stale_run_can_resume(self):
        with closing(database()) as db:
            started = ai.begin(db, request())
            with self.assertRaises(RuntimeError):
                ai.begin(db, request())
            db.execute("update ai_runs set lease_until=? where run_id=?", (time.time() - 1, started["run_id"]))
            resumed = ai.begin(db, request())
            self.assertEqual(resumed["run_id"], started["run_id"])
            self.assertEqual(resumed["attempt"], 2)
            self.assertEqual(resumed["status"], "running")

    def test_failed_run_records_reason_and_can_be_retried(self):
        with closing(database()) as db:
            started = ai.begin(db, request())
            failed = ai.finish(db, {"run_id": started["run_id"], "status": "failed",
                                    "actual_model": "auto", "error": "模型响应中断",
                                    "trace": [{"model": "auto", "error": "模型响应中断"}]})
            self.assertEqual(failed["status"], "failed")
            self.assertIn("中断", failed["error"])
            retry = ai.begin(db, request())
            self.assertEqual(retry["attempt"], 2)

    def test_finish_rejects_non_json_success_and_empty_failure(self):
        with closing(database()) as db:
            first = ai.begin(db, request())
            with self.assertRaises(ValueError):
                ai.finish(db, {"run_id": first["run_id"], "status": "succeeded", "result": "not-json"})
            with self.assertRaises(ValueError):
                ai.finish(db, {"run_id": first["run_id"], "status": "failed", "error": ""})

    def test_precreation_run_is_rebound_to_real_task(self):
        with closing(database()) as db:
            started = ai.begin(db, request())
            self.assertEqual(ai.rebind(db, {"copy": started["run_id"]}, "real-task-id"), 1)
            self.assertEqual(ai.rebind(db, {"copy": "not-a-run", "unknown": started["run_id"]}, "real-task-id"), 0)
            self.assertEqual(db.execute("select task_id from ai_runs where run_id=?", (started["run_id"],)).fetchone()[0], "real-task-id")

    def test_ledger_filters_task_and_never_grants_publish(self):
        with closing(database()) as db:
            one = ai.begin(db, request())
            ai.finish(db, {"run_id": one["run_id"], "status": "succeeded", "result": {"ok": True}})
            two = request(key="task-2:copy:def");two["task_id"] = "task-2"
            ai.begin(db, two)
            mine = ai.runs(db, "task-1")
            self.assertEqual(len(mine["items"]), 1)
            self.assertEqual(mine["counts"]["succeeded"], 1)
            self.assertEqual(mine["counts"]["running"], 1)
            self.assertFalse(mine["publish_action"])
            self.assertNotIn("result", mine["items"][0])


if __name__ == "__main__":
    unittest.main()
