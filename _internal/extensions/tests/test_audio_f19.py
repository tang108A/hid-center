from pathlib import Path
import json
import math
import sqlite3
import sys
import tempfile
import unittest
import wave
from contextlib import closing
from array import array
from unittest import mock

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "python_deps"))
sys.path.insert(0, str(ROOT / "_internal" / "extensions"))

import line_audio as audio
import line_agents as agents


def tone(path, seconds=.4, frequency=660):
    rate = 8000
    frames = array("h", (int(12000 * math.sin(2 * math.pi * frequency * i / rate))
                         for i in range(int(rate * seconds))))
    if sys.byteorder != "little":
        frames.byteswap()
    with wave.open(str(path), "wb") as out:
        out.setnchannels(1);out.setsampwidth(2);out.setframerate(rate);out.writeframes(frames.tobytes())


def database():
    db = sqlite3.connect(":memory:")
    db.execute("create table meta(key text primary key,info text)")
    return db


def report(**changes):
    value = dict(emotion="笑-憋笑-吃瓜", sound_type="反应音效", confidence=.94,
                 has_voice=False, has_music=False, trim_start=0, trim_seconds=.35, note="短反应")
    value.update(changes)
    return value


class AudioLibraryTests(unittest.TestCase):
    def test_pcm_metrics_distinguish_tone_and_silence(self):
        samples = array("h", [0] * 800 + [10000] * 800)
        result = audio.pcm_metrics(samples.tobytes())
        self.assertGreater(result["rms_db"], -45)
        self.assertGreater(result["active_ratio"], .4)
        self.assertFalse(result["clipping"])
        self.assertEqual(audio.pcm_metrics(b"")["samples"], 0)

    def test_scan_ai_rights_and_low_confidence_gate(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp);tone(root / "笑声反应.wav")
            with mock.patch.object(audio, "SOURCE", root):
                with closing(database()) as db:
                    result = audio.scan(db)
                    self.assertEqual(result["files"], 1)
                    self.assertEqual(result["counts"]["review"], 1)
                    self.assertFalse(result["audio_multimodal_connected"])
                    item = result["items"][0]
                    self.assertTrue(item["local_pass"], item)
                    audio.set_rights(db, item["sha"], "仅内部")
                    tagged = audio.apply_ai(db, item["sha"], report(), "test-model")
                    self.assertEqual(tagged["pool_status"], "approved")
                    self.assertEqual(tagged["ai_mode"], "semantic_only_not_audio_listening")
                    low = audio.apply_ai(db, item["sha"], report(confidence=.2), "test-model")
                    self.assertEqual(low["pool_status"], "review")
                    residual = audio.apply_ai(db, item["sha"], report(has_music=True), "test-model")
                    self.assertEqual(residual["pool_status"], "blocked")

    def test_ai_cannot_inject_bad_type_or_overlong_trim(self):
        with self.assertRaises(ValueError):
            audio.normalize_ai(report(emotion="任意"))
        with self.assertRaises(ValueError):
            audio.normalize_ai(report(has_voice="否"))
        with self.assertRaises(ValueError):
            audio.normalize_ai(report(trim_seconds=100))

    def test_zip_inventory_does_not_misclassify_video_as_audio(self):
        import zipfile
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            with zipfile.ZipFile(root / "sample.zip", "w") as z:
                z.writestr("live.mov", "not-audio")
            with mock.patch.object(audio, "SOURCE", root):
                result = audio.archive_inventory()
            self.assertEqual(result[0]["audio_entries"], 0)
            self.assertIn("没有", result[0]["note"])

    def test_match_replaces_only_same_role_and_rotates(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            first = root / "笑1.wav";second = root / "笑2.wav"
            tone(first);tone(second, frequency=880)
            with mock.patch.object(audio, "SOURCE", root):
                with closing(database()) as db:
                    audio.scan(db)
                    for item in audio.summary(db)["items"]:
                        audio.set_rights(db, item["sha"], "仅内部")
                        audio.apply_ai(db, item["sha"], report(trim_seconds=.3), "test-model")
                    task = dict(platform="dy", length=5.5, copy={"action": "笑-憋笑-吃瓜", "partner_action": "笑-憋笑-吃瓜"}, auto={"excluded": []}, match_notes=[])
                    layers = [dict(role="绿幕", label="我", at=0, seconds=2.3, audio_seconds=2.3, volume=100),
                              dict(role="绿幕", label="姐妹", at=2.3, seconds=3.2, audio_seconds=3.2, volume=100)]
                    effects = audio.match(db, task, layers)
                    self.assertEqual(len(effects), 2)
                    self.assertNotEqual(effects[0]["sha"], effects[1]["sha"])
                    self.assertEqual([x["volume"] for x in layers], [0, 0])
                    audio.validate_task(db, task)
                    self.assertEqual([x[0] for x in audio.audio_segments(task)], [0, 2.3])

    def test_overlap_and_xhs_audio_are_rejected(self):
        with closing(database()) as db, self.assertRaises(ValueError):
            audio.validate_task(db, dict(platform="xhs", length=5.5, layers=[], sound_effects=[{}]))
        task = dict(platform="dy", length=5.5, layers=[
            dict(role="绿幕", label="我", at=0, seconds=3, audio_seconds=3, volume=100),
            dict(role="绿幕", label="姐妹", at=2, seconds=3, audio_seconds=3, volume=100)], sound_effects=[])
        with closing(database()) as db, self.assertRaises(ValueError):
            audio.validate_task(db, task)

    def test_agent_quality_accepts_replacement_not_double_audio(self):
        task = dict(platform="dy", board="BGO", copy=dict(action="笑-憋笑-吃瓜", partner_action="笑-憋笑-吃瓜", dialogue="双人补刀"),
                    layers=[dict(role="底图", scope="BGO/抖音", kind="视频", volume=0, at=0, seconds=5.5),
                            dict(role="绿幕", label="我", side="左", scope="笑-憋笑-吃瓜", kind="视频", audio=True, volume=0, at=0, seconds=2.3),
                            dict(role="绿幕", label="姐妹", side="右", scope="笑-憋笑-吃瓜", kind="视频", audio=True, volume=0, at=2.3, seconds=3.2)],
                    sound_effects=[dict(label="我", at=0, seconds=.3, confidence=.9, rights="仅内部"),
                                   dict(label="姐妹", at=2.3, seconds=.3, confidence=.9, rights="仅内部")], tags=[])
        result = agents.quality_agent(task)
        self.assertNotIn("GREEN_AUDIO", {x["code"] for x in result["issues"]})
        self.assertNotIn("GREEN_AUDIO_OVERLAP", {x["code"] for x in result["issues"]})
        task["sound_effects"][1]["at"] = .1
        overlapped = agents.quality_agent(task)
        self.assertIn("GREEN_AUDIO_OVERLAP", {x["code"] for x in overlapped["issues"]})

    def test_post_render_audio_gate_is_real_local_fallback(self):
        task = dict(platform="dy", layers=[], sound_effects=[])
        good = dict(samples=8000, full_decode=True, rms_db=-20, clipping=False)
        with mock.patch.object(audio, "decode_pcm", return_value=good):
            result = audio.verify_mix(task, Path("sample.mp4"))
        self.assertFalse(result["hard_faults"])
        self.assertFalse(result["ai_audio_listening"])
        self.assertTrue(result["warnings"])
        bad = dict(good, full_decode=False, samples=0, rms_db=-100)
        with mock.patch.object(audio, "decode_pcm", return_value=bad):
            result = audio.verify_mix(task, Path("sample.mp4"))
        self.assertIn("AUDIO_DECODE", result["codes"])
        self.assertIn("AUDIO_EMPTY", result["codes"])


if __name__ == "__main__":
    unittest.main()
