from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "python_deps"))
sys.path.insert(0, str(ROOT / "_internal" / "extensions"))

import line_organize as organizer
import line_maker as maker


class GreenOrganizerTests(unittest.TestCase):
    def test_four_emotions_are_explicit_and_conflicts_wait(self):
        self.assertEqual(organizer.emotion_for_text("跳舞猫.mp4"), "手舞足蹈")
        self.assertEqual(organizer.emotion_for_text("委屈猫.mp4"), "哭-委屈-难受")
        self.assertEqual(organizer.emotion_for_text("嘲笑猫.mp4"), "笑-憋笑-吃瓜")
        self.assertEqual(organizer.emotion_for_text("目瞪口呆猫.mp4"), "无语-呆滞-破防")
        self.assertEqual(organizer.emotion_for_text("哭笑两难.mp4"), "")

    def test_archive_paths_cannot_escape(self):
        self.assertTrue(organizer.safe_member("folder/cat.mp4"))
        self.assertFalse(organizer.safe_member("../outside.mp4"))
        self.assertFalse(organizer.safe_member("C:/outside.mp4"))
        self.assertFalse(organizer.safe_member("..\\outside.mp4"))

    def test_target_name_is_bounded_and_content_addressed(self):
        one = organizer.target_for(Path("folder"), "a" * 300 + ".mp4", "ab" * 32, ".mp4")
        self.assertLess(len(one.name), 100)
        self.assertIn("abababababab", one.name)

    def test_hardlink_preserves_source_and_does_not_overwrite(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "source.mp4"
            dest = root / "dest.mp4"
            source.write_bytes(b"media")
            method = organizer.link_without_duplicate(source, dest)
            self.assertEqual(source.read_bytes(), b"media")
            self.assertEqual(dest.read_bytes(), b"media")
            self.assertIn(method, ("hardlink", "copy"))

    def test_subject_crop_ignores_green_and_keeps_padding(self):
        side = 96
        frame = bytearray((0, 255, 0) * side * side)
        for y in range(20, 71):
            for x in range(30, 51):
                at = (y * side + x) * 3
                frame[at:at + 3] = b'\xff\xff\xff'
        box = maker.subject_bounds(bytes(frame), side)
        self.assertIsNotNone(box)
        x, y, w, h = box
        self.assertLess(x, 30 / side)
        self.assertLess(y, 20 / side)
        self.assertGreater(x + w, 50 / side)
        self.assertGreater(y + h, 70 / side)
        self.assertLess(w, .4)
        self.assertGreater(h, .6)
        self.assertIsNone(maker.subject_bounds(bytes((0, 255, 0) * side * side), side))


if __name__ == "__main__":
    unittest.main(verbosity=2)
