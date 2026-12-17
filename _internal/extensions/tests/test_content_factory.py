from pathlib import Path
import hashlib
import json
import sqlite3
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "python_deps"))
sys.path.insert(0, str(ROOT / "_internal" / "extensions"))

import line_agents as agents
import line_agent_api as agent_api
import line_review as grades
import line_api as api
import line_assets as assets


def candidate(board="BGO"):
    return {"title": board + "候场反转", "body": "领队刚举手，全组先笑了。",
            "parts": ["领队刚举手", "全组先笑了"], "mood": "欢快", "action": "跳舞",
            "pace": "短停再接", "meme": "反差踩点", "reaction_type": "宠物动态", "source": "unit-test"}


def media(root, name, role, scope="", duration=8, audio=True, sha=None):
    path = root / name
    path.write_bytes(name.encode("utf8"))
    sha = sha or hashlib.sha256(path.read_bytes()).hexdigest()
    return {"id": "id-" + name, "path": str(path), "sha": sha, "kind": "音频" if role in ("背景音乐", "配音") else "视频",
            "role": role, "scope": scope, "stat": assets.stat(path), "name": name, "duration": duration,
            "audio": audio, "w": 720, "h": 1280, "tags": "跳舞 欢快", "rights": "仅内部",
            "proof": "", "usage": "", "checked": False, "labelRev": 0, "review": "", "fixed": True}


def schema(db):
    db.executescript("""create table assets(id text primary key,path text,sha text,kind text,role text,scope text,info text);
                     create table meta(key text primary key,info text);
                     create table marks(id text primary key,info text);
                     create table tasks(id text primary key,info text);
                     create table events(id text,info text);""")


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
            task = {"board": "BGO", "platform": "dy", "copy": candidate(), "layers": [layer]}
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
        self.assertEqual(normalized["reaction_type"], "宠物动态")
        self.assertNotIn("meme", old)
        unchanged, filled = agent_api.legacy_candidate(old, False)
        self.assertIs(unchanged, old)
        self.assertEqual(filled, [])

    def test_model_storyboard_contract_and_fixed_timeline(self):
        plan = {"shots": [
            {"at": 0, "seconds": 2.12, "text": "领队刚举手", "mood": "铺垫", "action": "等待",
             "visual_need": "BGO底图", "audio_need": "底图原声静音"},
            {"at": 2.3, "seconds": 3.2, "text": "全组先笑了", "mood": "欢快", "action": "跳舞",
             "reaction_type": "宠物动态", "visual_need": "宠物跳舞", "audio_need": "欢快地配音"}]}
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
        for scope, folder in [("BGO/抖音", "bgo"), ("商务KTV/抖音", "ktv")]:
            path = self.root / folder
            path.mkdir()
            assets.FIXED[scope] = path
        assets.STORE = self.root / "store"
        assets.STORE.mkdir()

    def tearDown(self):
        assets.FIXED.clear()
        assets.FIXED.update(self.old_fixed)
        assets.STORE = self.old_store
        self.tmp.cleanup()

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

    def test_bgm_rotation_and_same_task_stability(self):
        with sqlite3.connect(":memory:") as db:
            schema(db)
            for name in ("one.mp3", "two.mp3"):
                insert(db, media(self.root, name, "背景音乐", sha="sha-" + name))
            one = api.popular_bgm(db, {"id": "task-one"})
            two = api.popular_bgm(db, {"id": "task-two"})
            third = api.popular_bgm(db, {"id": "task-three"})
            again = api.popular_bgm(db, {"id": "task-one"})
            self.assertNotEqual(one["sha"], two["sha"])
            self.assertIsNone(third)
            self.assertEqual(one["sha"], again["sha"])
            history = assets.meta(db, "bgm_use", {})
            self.assertEqual(len(history), 2)

    def test_platform_first_route_cuts_douyin_board_for_xhs(self):
        self.assertEqual(api.route_input({"platform": "dy", "board": "BGO"}), ("BGO", "dy"))
        self.assertEqual(api.route_input({"platform": "dy", "board": "商务KTV"}), ("商务KTV", "dy"))
        custom = "图文测试|第一段|第二段|温和|点头"
        board, plat = api.route_input({"platform": "xhs", "custom": custom})
        self.assertEqual((board, plat), ("BGO", "xhs"))  # 共享03目录的旧索引键，不是业务选择。
        for payload in ({"platform": "dy"}, {"platform": "xhs", "board": "BGO", "custom": custom},
                        {"platform": "xhs", "custom": ""}, {"platform": "", "board": "BGO"}):
            with self.subTest(payload=payload), self.assertRaises(Exception):
                api.route_input(payload)

    def test_shadow_endpoint_makes_no_database_or_history_writes(self):
        db_path = assets.STORE / "desk.db"
        db = sqlite3.connect(db_path)
        try:
            with db:
                schema(db)
                insert(db, media(assets.FIXED["BGO/抖音"], "base.mp4", "底图", "BGO/抖音"))
                insert(db, media(self.root, "voice.mp3", "配音"))
                db.execute("insert into meta values('bgm_use',?)", (json.dumps({"sentinel": {"sha": "keep", "at": 1}}),))
        finally:
            db.close()
        before = hashlib.sha256(db_path.read_bytes()).hexdigest()
        result = agent_api.shadow({"board": "BGO", "platform": "dy", "candidate": candidate()})
        after = hashlib.sha256(db_path.read_bytes()).hexdigest()
        self.assertEqual(before, after)
        self.assertTrue(result["copy"]["approved"])
        self.assertTrue(result["storyboard"]["approved"])
        self.assertEqual(result["writes"], {"tasks": 0, "events": 0, "bgm_history": 0})
        self.assertFalse(result["published"])
        self.assertIsNone(result["boundaries"]["production_task_id"])
        db = sqlite3.connect(db_path)
        try:
            self.assertEqual(db.execute("select count(*) from tasks").fetchone()[0], 0)
            self.assertEqual(db.execute("select count(*) from events").fetchone()[0], 0)
            self.assertIn("sentinel", assets.meta(db, "bgm_use", {}))
        finally:
            db.close()
    def test_model_shadow_validates_without_database_writes(self):
        db_path = assets.STORE / "desk.db"
        db = sqlite3.connect(db_path)
        try:
            with db:
                schema(db)
                insert(db, media(assets.FIXED["BGO/抖音"], "base.mp4", "底图", "BGO/抖音"))
                insert(db, media(self.root, "voice.mp3", "配音"))
        finally:
            db.close()
        before = hashlib.sha256(db_path.read_bytes()).hexdigest()
        plan = {"shots": [
            {"at": 0, "seconds": 2.12, "text": "领队刚举手", "mood": "铺垫", "action": "等待",
             "visual_need": "BGO底图", "audio_need": "底图原声静音"},
            {"at": 2.3, "seconds": 3.2, "text": "全组先笑了", "mood": "欢快", "action": "跳舞",
             "reaction_type": "宠物动态", "visual_need": "宠物跳舞", "audio_need": "欢快地配音"}]}
        result = agent_api.model_shadow({"board": "BGO", "platform": "dy", "candidate": candidate(),
                                         "storyboard": plan, "quality": {"issues": []}})
        self.assertEqual(hashlib.sha256(db_path.read_bytes()).hexdigest(), before)
        self.assertTrue(result["copy"]["external_model"])
        self.assertTrue(result["storyboard"]["approved"], result["storyboard"]["issues"])
        self.assertFalse(result["published"])
        self.assertEqual(result["writes"], {"tasks": 0, "events": 0, "bgm_history": 0})
        self.assertTrue(result["model"]["validated_by_fixed_program"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
