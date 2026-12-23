from pathlib import Path
import hashlib
import json
import sqlite3
import sys
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "python_deps"))
sys.path.insert(0, str(ROOT / "_internal" / "extensions"))

import line_agents as agents
import line_agent_api as agent_api
import line_review as grades
import line_api as api
import line_assets as assets
import line_maker as maker


def candidate(board="BGO"):
    return {"title": board + "候场反转", "body": "我：领队刚举手；姐妹：全组先笑了。",
            "parts": ["领队刚举手", "全组先笑了"], "mood": "欢快", "action": "手舞足蹈",
            "dialogue": "双人补刀", "partner_action": "笑-憋笑-吃瓜", "partner_mood": "憋笑",
            "pace": "短停再接", "meme": "情绪反差", "reaction_type": "通用绿幕", "source": "unit-test"}


def media(root, name, role, scope="", duration=8, audio=True, sha=None):
    path = root / name
    path.write_bytes(name.encode("utf8"))
    sha = sha or hashlib.sha256(path.read_bytes()).hexdigest()
    return {"id": "id-" + name, "path": str(path), "sha": sha, "kind": "视频",
            "role": role, "scope": scope, "stat": assets.stat(path), "name": name, "duration": duration,
            "audio": audio, "w": 720, "h": 1280, "tags": "手舞足蹈 欢快", "rights": "仅内部",
            "proof": "", "usage": "", "checked": False, "labelRev": 0, "review": "", "fixed": True}


def schema(db):
    db.executescript("""create table assets(id text primary key,path text,sha text,kind text,role text,scope text,info text);
                     create table meta(key text primary key,info text);
                     create table marks(id text primary key,info text);
                     create table tasks(id text primary key,batch text,rev int,status text,info text);
                     create table events(id text,ts text,action text,info text);""")


def insert(db, x):
    db.execute("insert into assets values(?,?,?,?,?,?,?)", (x["id"], x["path"], x["sha"], x["kind"], x["role"], x["scope"], json.dumps(x, ensure_ascii=False)))


class ControlledAgentTests(unittest.TestCase):
    def test_copy_contract_and_separate_board(self):
        for board in agents.BOARDS:
            result = agents.copy_agent(board, "dy", candidate(board))
            self.assertTrue(result["approved"])
            self.assertEqual(result["board"], board)
            self.assertEqual(result["copy"]["parts"], ["领队刚举手", "全组先笑了"])
            self.assertTrue(result["advisory_only"])
            self.assertFalse(result["can_publish"])

    def test_unsafe_copy_is_rejected(self):
        z = candidate()
        z["body"] = "这条必火，加我联系方式"
        result = agents.copy_agent("BGO", "dy", z)
        self.assertFalse(result["approved"])
        self.assertIn("COPY_UNSAFE", {x["code"] for x in result["issues"]})

    def test_dual_copy_requires_short_progressive_lines(self):
        repeated = candidate()
        repeated["parts"] = ["同一句话", "同一句话"]
        repeated["body"] = "我：同一句话；姐妹：同一句话。"
        result = agents.copy_agent("BGO", "dy", repeated)
        self.assertFalse(result["approved"])
        self.assertIn("COPY_NOT_PROGRESSIVE", {x["code"] for x in result["issues"]})
        long_line = candidate()
        long_line["parts"][1] = "这句台词超过七字"
        result = agents.copy_agent("BGO", "dy", long_line)
        self.assertFalse(result["approved"])
        self.assertIn("COPY_PARTS", {x["code"] for x in result["issues"]})

    def test_storyboard_has_no_asset_identity(self):
        result = agents.storyboard_agent("BGO", "dy", candidate())
        self.assertTrue(result["approved"], result["issues"])
        self.assertEqual(len(result["shots"]), 2)
        self.assertEqual(result["fixed_matcher"]["scope"], "BGO/抖音")
        self.assertFalse(result["fixed_matcher"]["allow_cross_board"])
        self.assertFalse(agents.validate_storyboard_plan(result)["issues"])

    def test_storyboard_rejects_path_and_bad_time(self):
        result = agents.storyboard_agent("BGO", "dy", candidate())
        result["shots"][1]["path"] = "D:/not-allowed.mp4"
        result["shots"][1]["at"] = 99
        codes = {x["code"] for x in agents.validate_storyboard_plan(result)["issues"]}
        self.assertIn("AGENT_ASSET_IDENTITY", codes)
        self.assertIn("SHOT_GAP", codes)
        bad = agents.storyboard_agent("BGO", "dy", candidate(), length=30, split=-1)
        self.assertFalse(bad["approved"])

    def test_quality_is_advisory_and_checks_scope_audio(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = media(Path(tmp), "base.mp4", "底图", "BGO/抖音")
            layer = api.putlayer(base, "底图", 0, 5.5, 540, "中央", 0)
            layer.update(scope=base["scope"], kind=base["kind"])
            green = media(Path(tmp), "green.mp4", "绿幕", "手舞足蹈")
            foreground = api.putlayer(green, "绿幕", 0, 2.3, 310, "左", 100, True, "我", audio_seconds=2.3)
            partner = media(Path(tmp), "partner.mp4", "绿幕", "笑-憋笑-吃瓜")
            punchline = api.putlayer(partner, "绿幕", 2.3, 3.2, 310, "右", 100, True, "姐妹")
            task = {"board": "BGO", "platform": "dy", "copy": candidate(), "layers": [layer, foreground, punchline]}
            good = agents.quality_agent(task)
            self.assertTrue(good["approved"], good["issues"])
            self.assertFalse(good["can_publish"])
            self.assertEqual(good["mutations"], [])
            layer["volume"] = 20
            layer["scope"] = "商务KTV/抖音"
            bad = agents.quality_agent(task)
            self.assertFalse(bad["approved"])
            self.assertIn("BASE_AUDIO", {x["code"] for x in bad["issues"]})
            self.assertIn("BASE_SCOPE", {x["code"] for x in bad["issues"]})

    def test_dual_green_audio_cannot_overlap(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = media(Path(tmp), "base.mp4", "底图", "BGO/抖音")
            layer = api.putlayer(base, "底图", 0, 5.5, 540, "中央", 0)
            me = media(Path(tmp), "me.mp4", "绿幕", "手舞足蹈")
            sister = media(Path(tmp), "sister.mp4", "绿幕", "笑-憋笑-吃瓜")
            foreground = api.putlayer(me, "绿幕", 0, 3, 310, "左", 100, True, "我", audio_seconds=2.3)
            punchline = api.putlayer(sister, "绿幕", 2.0, 3.2, 310, "右", 100, True, "姐妹")
            task = {"board": "BGO", "platform": "dy", "copy": candidate(), "layers": [layer, foreground, punchline]}
            result = agents.quality_agent(task)
            self.assertFalse(result["approved"])
            self.assertIn("GREEN_AUDIO_OVERLAP", {x["code"] for x in result["issues"]})

    def test_visual_flags_return_to_material_not_publish(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = media(Path(tmp), "base.mp4", "底图", "BGO/抖音")
            layer = api.putlayer(base, "底图", 0, 5.5, 540, "中央", 0)
            layer.update(scope=base["scope"], kind=base["kind"])
            result = agents.quality_agent({"board": "BGO", "platform": "dy", "copy": candidate(),
                                           "layers": [layer], "visual_flags": {base["sha"]: ["手机屏摄"]}})
            self.assertFalse(result["approved"])
            issue = next(x for x in result["issues"] if x["code"] == "VISUAL_FLAG")
            self.assertEqual(issue["node"], "素材")
            self.assertFalse(result["publish_action"])
    def test_legacy_candidate_is_in_memory_and_explicit(self):
        old = candidate()
        del old["meme"]
        del old["reaction_type"]
        normalized, filled = agent_api.legacy_candidate(old, True)
        self.assertEqual(set(filled), {"meme", "reaction_type"})
        self.assertEqual(normalized["reaction_type"], "通用绿幕")
        self.assertNotIn("meme", old)
        unchanged, filled = agent_api.legacy_candidate(old, False)
        self.assertIs(unchanged, old)
        self.assertEqual(filled, [])

    def test_xhs_rejects_douyin_copy_and_uses_independent_storyboard(self):
        z = candidate()
        z.update(dialogue="单人兼容", partner_action="", partner_mood="",
                 body="窗边的光慢慢移过来，把这一刻收进今天的图文里。",
                 parts=["窗边的光慢慢移过来", "把这一刻收进今天"], title="光线刚刚好")
        good = agents.copy_agent("BGO", "xhs", z)
        self.assertTrue(good["approved"], good["issues"])
        storyboard = agents.storyboard_agent("BGO", "xhs", z)
        self.assertTrue(all("通用绿幕" not in shot["visual_need"] for shot in storyboard["shots"]))
        self.assertTrue(all("自带音效" not in shot["audio_need"] for shot in storyboard["shots"]))
        z["body"] = "夜场BGO候场，姐妹用绿幕自带音效补刀。"
        bad = agents.copy_agent("BGO", "xhs", z)
        self.assertFalse(bad["approved"])
        self.assertIn("XHS_INDEPENDENT", {x["code"] for x in bad["issues"]})
        z.update(body="今天只记录一件小事。", dialogue="双人补刀", partner_action="笑-憋笑-吃瓜", partner_mood="憋笑")
        dual = agents.copy_agent("BGO", "xhs", z)
        self.assertIn("XHS_ROUTE", {x["code"] for x in dual["issues"]})

    def test_model_storyboard_contract_and_fixed_timeline(self):
        plan = {"shots": [
            {"at": 0, "seconds": 2.12, "text": "领队刚举手", "mood": "欢快", "action": "手舞足蹈",
             "visual_need": "BGO底图", "audio_need": "底图原声静音"},
            {"at": 2.3, "seconds": 3.2, "text": "全组先笑了", "mood": "憋笑", "action": "笑-憋笑-吃瓜",
             "reaction_type": "通用绿幕", "visual_need": "通用绿幕手舞足蹈", "audio_need": "绿幕自带音效"}]}
        result = agents.model_storyboard_agent("BGO", "dy", candidate(), plan, 5.5, 2.3)
        self.assertTrue(result["approved"], result["issues"])
        self.assertTrue(result["external_model"])
        plan["shots"][1]["path"] = "D:/not-allowed.mp4"
        plan["shots"][1]["at"] = 1.2
        result = agents.model_storyboard_agent("BGO", "dy", candidate(), plan, 5.5, 2.3)
        codes = {x["code"] for x in result["issues"]}
        self.assertIn("AGENT_ASSET_IDENTITY", codes)
        self.assertIn("MODEL_SPLIT", codes)
        self.assertFalse(result["approved"])

    def test_model_quality_cannot_override_fixed_safety(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = media(Path(tmp), "base.mp4", "底图", "BGO/抖音")
            layer = api.putlayer(base, "底图", 0, 5.5, 540, "中央", 20)
            layer.update(scope=base["scope"], kind=base["kind"])
            task = {"board": "BGO", "platform": "dy", "copy": candidate(), "layers": [layer]}
            report = {"approved": True, "can_publish": True, "issues": [
                {"code": "MODEL_NOTE", "node": "文案", "severity": "warning", "message": "建议缩短第二句"}]}
            result = agents.model_quality_agent(task, report)
            self.assertIn("BASE_AUDIO", {x["code"] for x in result["issues"]})
            self.assertFalse(result["approved"])
            self.assertFalse(result["can_publish"])
            self.assertFalse(result["publish_action"])
            self.assertEqual(result["model_issues_accepted"], 1)

    def test_model_storyboard_rejects_cross_route_dialogue(self):
        plan = {"shots": [
            {"at": 0, "seconds": 2.12, "text": "完全不相关的候场句", "mood": "欢快", "action": "手舞足蹈",
             "visual_need": "BGO底图", "audio_need": "底图原声静音"},
            {"at": 2.3, "seconds": 3.2, "text": "全组先笑了", "mood": "憋笑", "action": "笑-憋笑-吃瓜",
             "reaction_type": "通用绿幕", "visual_need": "通用绿幕", "audio_need": "绿幕自带音效"}]}
        result = agents.model_storyboard_agent("BGO", "dy", candidate(), plan, 5.5, 2.3)
        self.assertFalse(result["approved"])
        self.assertIn("MODEL_SHOT_COPY", {x["code"] for x in result["issues"]})

    def test_green_tail_padding_and_source_background_gate(self):
        self.assertGreaterEqual(maker.green_padding({"seconds": 3.2, "source_seconds": 3.2, "pad_mode": ""}), .12)
        self.assertAlmostEqual(maker.green_padding({"seconds": 5.5, "source_seconds": 1, "pad_mode": "freeze"}), 4.62)
        pixels = 64 * 64
        green = bytes([0, 255, 0]) * (pixels // 2) + bytes([210, 210, 210]) * (pixels // 2)
        yellow = bytes([255, 255, 0]) * (pixels // 2) + bytes([80, 80, 180]) * (pixels // 2)
        task = {"layers": [
            {"role": "绿幕", "label": "我", "path": "valid.mp4", "start": 0, "seconds": 3.2, "source_seconds": 3.2},
            {"role": "绿幕", "label": "姐妹", "path": "yellow.mp4", "start": 0, "seconds": 3.2, "source_seconds": 3.2}]}
        def frame(command, **kwargs):
            path = command[command.index("-i") + 1]
            return mock.Mock(returncode=0, stdout=green if path == "valid.mp4" else yellow)
        with mock.patch.object(maker.subprocess, "run", side_effect=frame):
            report = maker.green_source_report(task)
        self.assertGreaterEqual(report[0]["min_green_ratio"], .08)
        self.assertGreaterEqual(report[0]["min_subject_ratio"], .005)
        self.assertLess(report[1]["min_green_ratio"], .08)


class MaterialReviewTests(unittest.TestCase):
    def test_seed_deduplicates_and_manual_annotation_wins(self):
        sha = next(iter(grades.SEED))
        rows = [{"id": "original", "sha": sha, "name": "original.mp4"},
                {"id": "copy", "sha": sha, "name": "copy.mp4"}]
        result = grades.catalog(rows)
        self.assertEqual(result["total_unique"], 1)
        self.assertEqual(result["counts"]["review"], 1)
        rows.append({"id": "reviewed", "sha": sha, "name": "reviewed.mp4",
                     "quality": "approved", "review": "已复核使用范围"})
        result = grades.catalog(rows)
        self.assertEqual(result["counts"]["review"], 0)
        self.assertEqual(result["counts"]["approved"], 1)
        self.assertEqual(grades.flag_map(rows), {})

    def test_quality_annotation_and_blacklist_exclusion(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            old = assets.FIXED["BGO/抖音"]
            assets.FIXED["BGO/抖音"] = root
            try:
                with sqlite3.connect(":memory:") as db:
                    schema(db)
                    blocked = media(root, "blocked.mp4", "底图", "BGO/抖音")
                    insert(db, blocked)
                    saved = api.change(db, {"op": "mark", "id": blocked["id"], "sha": blocked["sha"],
                                            "labelRev": 0, "tags": "跳舞 欢快", "rights": "仅内部",
                                            "proof": "", "usage": "", "confirm": True,
                                            "quality": "blocked", "review": "测试禁用"})
                    self.assertEqual(saved["quality"], "blocked")
                    task = {"id": "shadow", "number": 1, "board": "BGO", "platform": "dy",
                            "copy": candidate(), "length": 5.5, "split": 2.3}
                    self.assertEqual(api.suggest(db, task), [])
            finally:
                assets.FIXED["BGO/抖音"] = old


class FixedProgramRegressionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.old_fixed = assets.FIXED.copy()
        self.old_store = assets.STORE
        self.old_out = assets.OUT
        self.old_green = assets.GREEN
        self.old_emotion_dirs = assets.EMOTION_DIRS.copy()
        self.old_copy = assets.COPY.copy()
        self.old_verify = maker.verify_render
        av=mock.patch.object(api.senses,"inspect_result",return_value={"vision":{"frames":[{}]},"audio":[],"warnings":[],"hard_faults":[]})
        av.start()
        self.addCleanup(av.stop)
        maker.verify_render = lambda task, path: {"decoded_frames": round(task["length"] * 25), "expected_frames": round(task["length"] * 25),
            "green_coverage": [], "hard_faults": [], "warnings": [], "codes": [], "full_decode": True}
        for scope, folder in [("BGO/抖音", "bgo"), ("商务KTV/抖音", "ktv"), ("BGO/小红书", "xhs")]:
            path = self.root / folder
            path.mkdir()
            assets.FIXED[scope] = path
        assets.STORE = self.root / "store"
        assets.STORE.mkdir()
        assets.OUT = self.root / "out"
        assets.OUT.mkdir()
        assets.GREEN = self.root / "green"
        assets.EMOTION_DIRS = {}
        for i, emotion in enumerate(assets.EMOTIONS, 1):
            path = assets.GREEN / (str(i) + emotion)
            path.mkdir(parents=True)
            assets.EMOTION_DIRS[emotion] = path
        assets.COPY = {"BGO": self.root / "copy-bgo", "商务KTV": self.root / "copy-ktv"}
        for path in assets.COPY.values():path.mkdir()

    def tearDown(self):
        assets.FIXED.clear()
        assets.FIXED.update(self.old_fixed)
        assets.STORE = self.old_store
        assets.OUT = self.old_out
        assets.GREEN = self.old_green
        assets.EMOTION_DIRS = self.old_emotion_dirs
        assets.COPY = self.old_copy
        maker.verify_render = self.old_verify
        self.tmp.cleanup()

    def fake_finish(self, c, task, offline=False):
        folder = assets.OUT / ("内部样片" if offline else "成片") / (task["board"] if task["platform"] == "dy" else "小红书")
        folder.mkdir(parents=True, exist_ok=True)
        seq = hashlib.sha256((task["id"] + str(task["rev"])).encode()).hexdigest()
        dest = folder / (seq + (".jpg" if task["platform"] == "xhs" else ".mp4"))
        dest.write_bytes(("internal-auto-" + seq).encode())
        task["result"] = {"id": seq, "path": str(dest),
                          "sha": hashlib.sha256(dest.read_bytes()).hexdigest(),
                          "meta": {"duration": task["length"], "tracks": 0, "mean_db": -20},
                          "internal": offline}
        task["state"] = "内部待审" if offline else "待验片"

    def create_auto(self, platform="dy", board="BGO", include_green=True, green_duration=8):
        db_path = assets.STORE / "desk.db"
        db = sqlite3.connect(db_path)
        try:
            db.row_factory = sqlite3.Row
            schema(db)
            if platform == "xhs":
                base = media(assets.FIXED["BGO/小红书"], "photo.jpg", "底图", "BGO/小红书")
                base["kind"] = "图片"
                insert(db, base)
            else:
                insert(db, media(assets.FIXED[board + "/抖音"], "base.mp4", "底图", board + "/抖音"))
                if include_green:
                    for emotion in assets.EMOTIONS:
                        insert(db, media(assets.EMOTION_DIRS[emotion], "green-" + emotion + ".mp4", "绿幕", emotion, duration=green_duration))
            payload = {"platform": platform, "qty": 1, "token": "auto-test-0001", "auto": True, "script_version":"F25"}
            if platform == "dy":
                payload["board"] = board
            task = api.create(db, payload)
            db.commit()
            return task["id"]
        finally:
            db.close()

    def read_task(self, key):
        db = sqlite3.connect(assets.STORE / "desk.db")
        try:
            return json.loads(db.execute("select info from tasks where id=?", (key,)).fetchone()[0])
        finally:
            db.close()

    def write_task(self, task):
        db = sqlite3.connect(assets.STORE / "desk.db")
        try:
            with db:
                db.execute("update tasks set status=?,info=? where id=?", (task["state"], json.dumps(task, ensure_ascii=False), task["id"]))
        finally:
            db.close()

    def test_auto_pipeline_reaches_local_receipt_and_keeps_green(self):
        key = self.create_auto()
        original_finish = api.finish
        api.finish = self.fake_finish
        try:
            api.run_auto(key)
            task = self.read_task(key)
            first_green = [x["sha"] for x in task["layers"] if x["role"] == "绿幕"]
            self.assertEqual(task["state"], "内部已完成")
            self.assertEqual(task["auto"]["progress"], 80)
            self.assertEqual(task["auto"]["status"], "completed")
            self.assertEqual([x["role"] for x in task["layers"]], ["底图", "绿幕", "绿幕"])
            self.assertTrue(task["result"]["internal"])
            self.assertTrue(task["internal_only"])
            self.assertTrue(task["qc"]["approved"])
            self.assertTrue(task["qc"]["automatic"])
            self.assertTrue(task["qc"]["mobile_review_required"])
            self.assertFalse(task["postproduction"]["auto_publish"])
            self.assertTrue(task["qc"]["automatic"])
            self.assertEqual(task["auto_receipt"]["state"], "local_checked")
            self.assertFalse(task["preflight"]["sent"])
            self.assertFalse(task["preflight"]["submitted"])
            self.assertNotIn("package", task)
            db = sqlite3.connect(assets.STORE / "desk.db")
            try:
                with db:
                    api.update(db, task, {"op": "auto_retry"})
            finally:
                db.close()
            api.run_auto(key)
            task = self.read_task(key)
            second_green = [x["sha"] for x in task["layers"] if x["role"] == "绿幕"]
            self.assertEqual(first_green, second_green)
            self.assertEqual(task["auto"]["attempt"], 1)
            self.assertEqual(task["layers"][0]["volume"], 0)
            self.assertEqual(task["layers"][1]["volume"], 100)
            self.assertEqual(task["layers"][2]["volume"], 100)
            self.assertEqual(task["layers"][1]["audio_seconds"], task["split"])
            self.assertEqual([task["layers"][1]["side"], task["layers"][2]["side"]], ["左", "右"])
        finally:
            api.finish = original_finish

    def test_auto_pipeline_blocks_missing_green_at_matching(self):
        key = self.create_auto(include_green=False)
        api.run_auto(key)
        task = self.read_task(key)
        self.assertEqual(task["state"], "失败队列")
        self.assertEqual(task["auto"]["status"], "failed")
        self.assertEqual(task["auto"]["step"], 6)
        self.assertEqual(task["auto"]["attempt"], 4)
        self.assertEqual(len(task["auto"]["retry_history"]), 3)
        self.assertIn("绿幕", task["reason"])
        self.assertNotIn("result", task)
        self.assertNotIn("auto_receipt", task)

    def test_xhs_auto_uses_independent_copy_and_finishes_internally(self):
        key = self.create_auto("xhs")
        original_finish, original_people = api.finish, api.people
        api.finish = self.fake_finish
        api.people = lambda x: (None, False)
        try:
            api.run_auto(key)
            task = self.read_task(key)
            self.assertEqual(task["state"], "内部已完成")
            self.assertEqual(task["route"], "xhs_independent")
            self.assertEqual(task["copy"]["source"], "xhs_independent_builtin")
            self.assertEqual(len(task["layers"]), 1)
            self.assertTrue(task["example"])
            self.assertNotIn("package", task)
        finally:
            api.finish = original_finish
            api.people = original_people

    def test_short_base_and_cross_board_are_excluded(self):
        with sqlite3.connect(":memory:") as db:
            schema(db)
            short = media(assets.FIXED["BGO/抖音"], "short.mp4", "底图", "BGO/抖音", 2.9)
            long = media(assets.FIXED["BGO/抖音"], "long.mp4", "底图", "BGO/抖音", 8)
            other = media(assets.FIXED["商务KTV/抖音"], "other.mp4", "底图", "商务KTV/抖音", 8)
            for x in (short, long, other):
                insert(db, x)
            task = {"id": "shadow", "number": 1, "board": "BGO", "platform": "dy",
                    "copy": candidate(), "length": 5.5, "split": 2.3}
            layers = api.suggest(db, task)
            self.assertEqual(layers[0]["id"], long["id"])
            self.assertEqual(layers[0]["volume"], 0)
            self.assertNotEqual(layers[0]["scope"] if "scope" in layers[0] else "BGO/抖音", "商务KTV/抖音")

    def test_green_matching_uses_emotion_scope_and_own_audio(self):
        with sqlite3.connect(":memory:") as db:
            schema(db)
            insert(db, media(assets.FIXED["BGO/抖音"], "base.mp4", "底图", "BGO/抖音"))
            wanted = media(assets.EMOTION_DIRS["手舞足蹈"], "wanted.mp4", "绿幕", "手舞足蹈")
            other = media(assets.EMOTION_DIRS["笑-憋笑-吃瓜"], "other.mp4", "绿幕", "笑-憋笑-吃瓜")
            insert(db, wanted)
            insert(db, other)
            task = {"id": "shadow", "number": 1, "board": "BGO", "platform": "dy",
                    "copy": candidate(), "length": 5.5, "split": 2.3}
            layers = api.suggest(db, task)
            self.assertEqual([x["role"] for x in layers], ["底图", "绿幕", "绿幕"])
            self.assertEqual(layers[1]["sha"], wanted["sha"])
            self.assertEqual(layers[2]["sha"], other["sha"])
            self.assertEqual(layers[1]["volume"], 100)
            self.assertTrue(layers[1]["green"])
            self.assertEqual((layers[1]["label"], layers[2]["label"]), ("我", "姐妹"))

    def test_platform_first_route_cuts_douyin_board_for_xhs(self):
        self.assertEqual(api.route_input({"platform": "dy", "board": "BGO"}), ("BGO", "dy"))
        self.assertEqual(api.route_input({"platform": "dy", "board": "商务KTV"}), ("商务KTV", "dy"))
        custom = "图文测试|第一段|第二段|温和|点头"
        board, plat = api.route_input({"platform": "xhs"})
        self.assertEqual((board, plat), ("BGO", "xhs"))  # 共享03目录的旧索引键，不是业务选择。
        for payload in ({"platform": "dy"}, {"platform": "xhs", "board": "BGO", "custom": custom},
                        {"platform": "", "board": "BGO"}):
            with self.subTest(payload=payload), self.assertRaises(Exception):
                api.route_input(payload)

    def test_shadow_endpoint_makes_no_database_or_history_writes(self):
        db_path = assets.STORE / "desk.db"
        db = sqlite3.connect(db_path)
        try:
            with db:
                schema(db)
                insert(db, media(assets.FIXED["BGO/抖音"], "base.mp4", "底图", "BGO/抖音"))
                insert(db, media(assets.EMOTION_DIRS["手舞足蹈"], "green.mp4", "绿幕", "手舞足蹈"))
                insert(db, media(assets.EMOTION_DIRS["笑-憋笑-吃瓜"], "partner.mp4", "绿幕", "笑-憋笑-吃瓜"))
                db.execute("insert into meta values('sentinel',?)", (json.dumps({"keep": True}),))
        finally:
            db.close()
        before = hashlib.sha256(db_path.read_bytes()).hexdigest()
        result = agent_api.shadow({"board": "BGO", "platform": "dy", "candidate": candidate()})
        after = hashlib.sha256(db_path.read_bytes()).hexdigest()
        self.assertEqual(before, after)
        self.assertTrue(result["copy"]["approved"])
        self.assertTrue(result["storyboard"]["approved"])
        self.assertEqual(result["writes"], {"tasks": 0, "events": 0, "assets": 0})
        self.assertFalse(result["published"])
        self.assertIsNone(result["boundaries"]["production_task_id"])
        db = sqlite3.connect(db_path)
        try:
            self.assertEqual(db.execute("select count(*) from tasks").fetchone()[0], 0)
            self.assertEqual(db.execute("select count(*) from events").fetchone()[0], 0)
            self.assertEqual(assets.meta(db, "sentinel", {}), {"keep": True})
        finally:
            db.close()
    def test_model_shadow_validates_without_database_writes(self):
        db_path = assets.STORE / "desk.db"
        db = sqlite3.connect(db_path)
        try:
            with db:
                schema(db)
                insert(db, media(assets.FIXED["BGO/抖音"], "base.mp4", "底图", "BGO/抖音"))
                insert(db, media(assets.EMOTION_DIRS["手舞足蹈"], "green.mp4", "绿幕", "手舞足蹈"))
                insert(db, media(assets.EMOTION_DIRS["笑-憋笑-吃瓜"], "partner.mp4", "绿幕", "笑-憋笑-吃瓜"))
        finally:
            db.close()
        before = hashlib.sha256(db_path.read_bytes()).hexdigest()
        plan = {"shots": [
            {"at": 0, "seconds": 2.12, "text": "领队刚举手", "mood": "欢快", "action": "手舞足蹈",
             "visual_need": "BGO底图", "audio_need": "底图原声静音"},
            {"at": 2.3, "seconds": 3.2, "text": "全组先笑了", "mood": "憋笑", "action": "笑-憋笑-吃瓜",
             "reaction_type": "通用绿幕", "visual_need": "通用绿幕手舞足蹈", "audio_need": "绿幕自带音效"}]}
        result = agent_api.model_shadow({"board": "BGO", "platform": "dy", "candidate": candidate(),
                                         "storyboard": plan, "quality": {"issues": []}})
        self.assertEqual(hashlib.sha256(db_path.read_bytes()).hexdigest(), before)
        self.assertTrue(result["copy"]["external_model"])
        self.assertTrue(result["storyboard"]["approved"], result["storyboard"]["issues"])
        self.assertFalse(result["published"])
        self.assertEqual(result["writes"], {"tasks": 0, "events": 0, "assets": 0})
        self.assertTrue(result["model"]["validated_by_fixed_program"])

    def test_short_greens_are_frozen_to_cover_the_last_frame(self):
        key = self.create_auto(green_duration=1)
        original_finish = api.finish
        api.finish = self.fake_finish
        try:
            api.run_auto(key)
            task = self.read_task(key)
            greens = [x for x in task["layers"] if x["role"] == "绿幕"]
            self.assertEqual(task["auto"]["status"], "completed")
            self.assertEqual([x["seconds"] for x in greens], [5.5, 3.2])
            self.assertEqual([x["source_seconds"] for x in greens], [1, 1])
            self.assertTrue(all(x["pad_mode"] == "freeze" for x in greens))
            self.assertEqual(greens[0]["at"], 0)
            self.assertEqual(greens[1]["at"] + greens[1]["seconds"], task["length"])
            self.assertEqual(greens[0]["audio_seconds"], task["split"])
        finally:
            api.finish = original_finish

    def test_hard_fault_rotates_assets_and_renders_again_automatically(self):
        key = self.create_auto()
        db = sqlite3.connect(assets.STORE / "desk.db")
        try:
            with db:
                insert(db, media(assets.FIXED["BGO/抖音"], "base-alt.mp4", "底图", "BGO/抖音"))
                for emotion in assets.EMOTIONS:
                    insert(db, media(assets.EMOTION_DIRS[emotion], "alt-" + emotion + ".mp4", "绿幕", emotion))
        finally:
            db.close()
        original_finish, original_quality = api.finish, api.machine_quality
        calls = []
        def fail_once(c, task):
            calls.append(task["layers"][0]["sha"])
            if len(calls) == 1:
                raise api.AutoHardFault("测试素材硬伤", "素材", ["TEST_HARD"])
            return original_quality(c, task)
        api.finish, api.machine_quality = self.fake_finish, fail_once
        try:
            api.run_auto(key)
            task = self.read_task(key)
            self.assertEqual(task["auto"]["status"], "completed")
            self.assertEqual(task["auto"]["attempt"], 2)
            self.assertNotEqual(calls[0], calls[1])
            self.assertEqual(len(task["auto"]["retry_history"]), 1)
            self.assertTrue(task["auto"]["excluded"])
        finally:
            api.finish, api.machine_quality = original_finish, original_quality

    def test_checkpoint_resumes_after_completed_matching_step(self):
        key = self.create_auto()
        original_finish = api.finish
        api.finish = self.fake_finish
        try:
            api.run_auto(key)
            task = self.read_task(key)
            task["auto"].update(status="running", step=6, phase="completed", progress=50)
            task["state"] = "素材匹配中"
            self.write_task(task)
            api.run_auto(key)
            resumed = self.read_task(key)
            self.assertEqual(resumed["auto"]["status"], "completed")
            self.assertEqual(resumed["auto"]["step"], 10)
            self.assertEqual(resumed["result"]["sha"], task["result"]["sha"])
        finally:
            api.finish = original_finish

    def test_ai_warning_is_flagged_and_flows_without_human_wait(self):
        key = self.create_auto()
        task = self.read_task(key)
        task["auto"]["ai"] = {"status": "ready", "model": "unit-model", "message": "test"}
        task["auto"]["ai_bundle"] = {"quality": {"issues": [{"code": "AI_NOTE", "node": "文案", "severity": "warning", "message": "存疑但继续"}]}}
        self.write_task(task)
        original_finish = api.finish
        api.finish = self.fake_finish
        try:
            api.run_auto(key)
            result = self.read_task(key)
            self.assertEqual(result["auto"]["status"], "completed")
            self.assertEqual(result["auto"]["quality"]["decision"], "flag_and_continue")
            self.assertTrue(result["auto"]["quality"]["ai_review"])
            self.assertTrue(result["qc"]["approved"])
            self.assertEqual(result["qc"]["flag_count"], 2)  # AI warning + visual-review marker
            self.assertNotIn("package", result)
        finally:
            api.finish = original_finish


if __name__ == "__main__":
    unittest.main(verbosity=2)
