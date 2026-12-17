import sys
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "python_deps"))
sys.path.insert(0, str(ROOT / "_internal" / "extensions"))
from lifecycle import LifecycleManager
from fastapi import HTTPException


class LifecycleTests(unittest.TestCase):
    def setUp(self):
        self.stopped = threading.Event()
        self.calls = []
        self.manager = LifecycleManager(
            Path("D:/HID中控"), "http://127.0.0.1:8787",
            close_grace=.08, stale_after=30,
            stop_main=self.fake_stop,
        )
        self.server = SimpleNamespace(should_exit=False)
        self.manager.bind_server(self.server)

    def fake_stop(self):
        self.calls.append("main")
        self.stopped.set()

    def test_last_of_two_tabs_stops_verified_main_and_server(self):
        first = self.manager.register_tab()
        second = self.manager.register_tab()
        self.manager.close_tab(first["tab_id"], first["token"])
        self.assertFalse(self.stopped.wait(.16), "closing one tab must not stop shared services")
        self.manager.close_tab(second["tab_id"], second["token"])
        self.assertTrue(self.stopped.wait(1), "closing the final tab should stop services")
        deadline = time.monotonic() + 1
        while not self.server.should_exit and time.monotonic() < deadline:
            time.sleep(.01)
        self.assertEqual(["main"], self.calls)
        self.assertTrue(self.server.should_exit)

    def test_refresh_replacement_cancels_pending_close(self):
        old = self.manager.register_tab()
        self.manager.close_tab(old["tab_id"], old["token"])
        new = self.manager.register_tab()
        self.assertFalse(self.stopped.wait(.16), "a refreshed page must cancel old-tab shutdown")
        self.assertEqual(1, self.manager.status()["active_tabs"])
        self.manager.close_tab(new["tab_id"], new["token"])
        self.assertTrue(self.stopped.wait(1))

    def test_heartbeat_cancels_close_and_bad_token_is_rejected(self):
        tab = self.manager.register_tab()
        self.manager.close_tab(tab["tab_id"], tab["token"])
        self.manager.heartbeat(tab["tab_id"], tab["token"])
        self.assertFalse(self.stopped.wait(.16))
        with self.assertRaises(HTTPException) as caught:
            self.manager.close_tab(tab["tab_id"], "invalid-token")
        self.assertEqual(403, caught.exception.status_code)
        self.assertEqual(1, self.manager.status()["active_tabs"])

    def test_no_registered_page_never_stops_service(self):
        self.manager._shutdown_if_orphaned()
        self.assertFalse(self.stopped.wait(.02))
        self.assertFalse(self.manager.status()["stopping"])


if __name__ == "__main__":
    unittest.main()
