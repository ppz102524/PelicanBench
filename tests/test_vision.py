import io
import json
from pathlib import Path
import sys
import tempfile
import unittest

from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import vision


import demo
ASSETS = Path(__file__).resolve().parents[1] / "assets"
SVG = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 50 50">{}</svg>'
MARK = '<rect width="20" height="20" fill="red"/>'
MOTION = '<!doctype html><html><body>' + SVG.format(MARK) + '</body></html>'


class VisionTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.temp = Path(temp.name)
        self.static_image = self.temp / "still.png"
        sample = Image.new("RGB", (50,50), "white")
        ImageDraw.Draw(sample).rectangle((0,0,19,19),fill="red")
        sample.save(self.static_image)
        self.motion_image = ASSETS / "demo.webp"

    def test_saved_static(self):
        result = vision.audit(SVG.format(MARK), "still", self.static_image)
        self.assertEqual((result["score"], result["frames"], result["valid"]), (100, 1, True))
        self.assertEqual(len(vision.frames(self.static_image, "still")), 1)

    def test_saved_animation(self):
        source = demo.artwork()
        result = vision.audit(source, "motion", self.motion_image)
        self.assertTrue(result["moving"])
        self.assertTrue(result["valid"])
        self.assertEqual(result["frames"], 50)
        images = vision.frames(self.motion_image, "motion")
        self.assertEqual(len(images), 6)
        self.assertEqual(len(set(images)), 6)
        for png in images:
            with Image.open(io.BytesIO(png)) as image:
                self.assertEqual(image.format, "PNG")
                self.assertLessEqual(max(image.size), 700)
                self.assertEqual(image.mode, "RGB")

    def test_missing_renderer_and_invalid_source_are_distinct(self):
        self.assertIsNone(vision.audit(SVG.format(MARK), "still", None)["score"])
        source = MOTION.replace("</body>", "")
        invalid = vision.audit(source, "motion", None)
        self.assertFalse(invalid["valid"])
        self.assertEqual(invalid["score"], 0)
        corrupt = self.temp / "corrupt.webp"
        corrupt.write_bytes(b"not an image")
        self.assertIsNone(vision.audit(MOTION, "motion", corrupt)["score"])

    def test_blank_and_single_pixel_motion(self):
        blank = self.temp / "blank.png"
        Image.new("RGBA", (120, 100), (90, 100, 110, 0)).save(blank)
        result = vision.audit(SVG.format(MARK), "still", blank)
        self.assertEqual(result["score"], 0)
        self.assertFalse(result["valid"])

        first = Image.new("RGB", (120, 100), "white")
        ImageDraw.Draw(first).rectangle((10, 10, 45, 45), fill="red")
        last = first.copy()
        last.putpixel((90, 90), (0, 0, 0))
        subtle = self.temp / "subtle.webp"
        first.save(subtle, save_all=True, append_images=[last], duration=80, lossless=True)
        result = vision.audit(MOTION, "motion", subtle)
        self.assertEqual(result["frames"], 2)
        self.assertFalse(result["moving"])
        self.assertFalse(result["valid"])

    def test_external_and_embedded_resources(self):
        for markup in (
            '<img src="data:image/png;base64,AAAA">',
            '<script src="/script.js"></script>',
            '<style>body {background: url(https://example.invalid/art.png)}</style>',
            '<script>const asset = new Image();</script>',
        ):
            with self.subTest(markup=markup):
                result = vision.audit(MOTION.replace("</body>", markup + "</body>"),
                                      "motion", self.motion_image)
                self.assertFalse(result["valid"])
                self.assertEqual(result["score"], 0)
        linked = SVG.format('<use href="//example.invalid/shape.svg#bike"/>')
        self.assertEqual(vision.audit(linked, "still", self.static_image)["score"], 0)
        canvas = '<html><body><canvas></canvas></body></html>'
        self.assertEqual(vision.audit(canvas, "motion", self.motion_image)["score"], 0)

    def test_svg_only_scene_and_code(self):
        challenge = {"code": "AB-123", "scene": "落日海边"}
        text = '<text x="5" y="18">口令<tspan>AB-123</tspan></text>'
        pulse = '<animate attributeName="x" from="0" to="20" dur="2s"/>'
        valid_svg = SVG.format(f'<rect width="20" height="20">{pulse}</rect>{text}')
        self.assertTrue(vision.audit(valid_svg, "scene", self.motion_image, challenge)["valid"])
        for markup in (
            f"<defs>{text}</defs>",
            f'<g style="display:none">{text}</g>',
            f"<!-- {text} -->",
            text.replace("AB-123", "AB-1234"),
        ):
            with self.subTest(markup=markup):
                result = vision.audit(SVG.format(MARK + markup), "scene",
                                      self.motion_image, challenge)
                self.assertFalse(result["valid"])
        for markup in (f"<html><body>{valid_svg}</body></html>",
                       SVG.format(text + '<script>forbidden()</script>')):
            self.assertEqual(vision.audit(markup, "scene", self.motion_image)["score"], 0)


class VisualRubricTests(unittest.TestCase):
    def report(self, **checks):
        return {
            "scores": dict(pelican=9, bicycle=8, pose=7, composition=6, errors=5),
            "checks": dict(long_beak=True, wheels=True, rider_contact=True) | checks,
            "comment": "鹈鹕长嘴清晰，脚踏细节较少。",
        }

    def test_weighting_and_core_caps(self):
        base = vision.parse(json.dumps(self.report()), "still")
        self.assertEqual(base["score"], 73.0)
        self.assertEqual([dim["weight"] for dim in base["dimensions"]], [25, 25, 20, 15, 15])
        self.assertEqual(vision.parse(json.dumps(self.report(wheels=False)), "still")["score"], 59)
        moving = self.report(logical_motion=False)
        self.assertEqual(vision.parse(json.dumps(moving), "motion")["score"], 69)

    def test_scene_and_code_checks_required(self):
        challenge = {"scene": "落日海边", "code": "AB-123"}
        text = vision.prompt("scene", challenge)
        self.assertIn("落日海边", text)
        self.assertIn("AB-123", text)
        report = self.report(logical_motion=True, code=True, scene=True)
        self.assertEqual(len(vision.parse(json.dumps(report), "scene", challenge)["checks"]), 6)
        del report["checks"]["scene"]
        with self.assertRaises(ValueError):
            vision.parse(json.dumps(report), "scene", challenge)

    def test_invalid_reply_never_infers_scores(self):
        report = self.report()
        bad = ["", "没有评分", json.dumps(self.report(rider_contact="true"))]
        for number in (True, 8.0, 0, 11, None):
            report["scores"]["pelican"] = number
            bad.append(json.dumps(report))
        report = json.dumps(self.report(), ensure_ascii=False)
        bad.extend(["```json\n" + report + "\n```", report.replace('"pelican": 9', '"pelican": 1, "pelican": 9')])
        for text in bad:
            with self.subTest(text=text), self.assertRaises(ValueError):
                vision.parse(text, "still")


if __name__ == "__main__":
    unittest.main()
