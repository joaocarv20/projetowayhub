"""Testes da estimativa por foto. Uso (na pasta backend): python -m unittest tests.test_vision"""
import io
import sys
import tempfile
import unittest
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import vision  # noqa: E402
from app import create_app  # noqa: E402
from rules import RuleError  # noqa: E402
from seed import make_cnpj  # noqa: E402

PX = 3  # pixels por mm nas fotos sintéticas


def make_photo(box_w_mm, box_h_mm, with_a4=True, with_box=True):
    """Fundo cinza, A4 branca (retrato) à esquerda e caixa azul à direita, no mesmo plano."""
    img = np.full((1400, 1900, 3), 120, np.uint8)
    if with_a4:
        x, y = 100, 150
        cv2.rectangle(img, (x, y), (x + 210 * PX, y + 297 * PX), (255, 255, 255), -1)
    if with_box:
        x, y = 850, 300
        cv2.rectangle(img, (x, y), (x + int(box_w_mm * PX), y + int(box_h_mm * PX)), (40, 90, 200), -1)
    return img


def png(img):
    return cv2.imencode(".png", img)[1].tobytes()


class VisionTest(unittest.TestCase):
    def test_top_measures_box(self):
        length, width = vision.measure_top(make_photo(300, 200))
        self.assertAlmostEqual(length, 30.0, delta=1.0)
        self.assertAlmostEqual(width, 20.0, delta=1.0)

    def test_side_measures_height(self):
        height, horizontal = vision.measure_side(make_photo(150, 250))
        self.assertAlmostEqual(height, 25.0, delta=1.0)
        self.assertAlmostEqual(horizontal, 15.0, delta=1.0)

    def test_no_a4_is_refused(self):
        for fn in (vision.measure_top, vision.measure_side):
            with self.assertRaises(RuleError):
                fn(make_photo(300, 200, with_a4=False))

    def test_no_box_is_refused(self):
        with self.assertRaises(RuleError):
            vision.measure_top(make_photo(300, 200, with_box=False))

    def test_decode_rejects_garbage(self):
        with self.assertRaises(RuleError):
            vision.decode(b"nao sou imagem")

    def test_weight_uses_keyword_and_default(self):
        self.assertNotEqual(vision.estimate_weight_kg(10000, "livros"), vision.estimate_weight_kg(10000, "coisa xyz"))
        self.assertEqual(vision.estimate_weight_kg(10000, "coisa xyz"), round(10000 * vision.DEFAULT_DENSITY / 1000, 2))


class EstimateRouteTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.c = create_app({"DATABASE": f"{self.tmp.name}/t.db", "TESTING": True}).test_client()
        r = self.c.post("/api/auth/register/hub", json={
            "name": "Hub 1", "cnpj": make_cnpj(1), "email": "h1@t.com", "password": "123456", "phone": "62999",
            "cep": "75000000", "street": "Rua A", "neighborhood": "Centro", "city": "Anápolis", "state": "GO"})
        self.assertEqual(r.status_code, 201, r.get_json())
        self.token = r.get_json()["token"]

    def tearDown(self):
        self.tmp.cleanup()

    def post(self, top=None, side=None, description="livros", token=True):
        data = {"description": description}
        if top is not None:
            data["top"] = (io.BytesIO(top), "top.png")
        if side is not None:
            data["side"] = (io.BytesIO(side), "side.png")
        headers = {"Authorization": f"Bearer {self.token}"} if token else {}
        return self.c.post("/api/estimate/package", data=data, headers=headers, content_type="multipart/form-data")

    def test_estimates_package(self):
        r = self.post(png(make_photo(300, 200)), png(make_photo(150, 250)))
        self.assertEqual(r.status_code, 200, r.get_json())
        j = r.get_json()
        self.assertTrue(j["estimated"])
        self.assertAlmostEqual(j["length_cm"], 30, delta=1.5)
        self.assertAlmostEqual(j["width_cm"], 20, delta=1.5)
        self.assertAlmostEqual(j["height_cm"], 25, delta=1.5)
        self.assertGreater(j["weight_kg"], 0)

    def test_requires_hub(self):
        self.assertEqual(self.post(png(make_photo(300, 200)), png(make_photo(150, 250)), token=False).status_code, 401)

    def test_missing_side_is_422(self):
        self.assertEqual(self.post(png(make_photo(300, 200))).status_code, 422)

    def test_non_image_is_422(self):
        self.assertEqual(self.post(b"texto", png(make_photo(150, 250))).status_code, 422)

    def test_photo_without_a4_is_422(self):
        r = self.post(png(make_photo(300, 200, with_a4=False)), png(make_photo(150, 250)))
        self.assertEqual(r.status_code, 422)
        self.assertIn("A4", r.get_json()["error"])

    def test_cross_check_warning(self):
        r = self.post(png(make_photo(300, 200)), png(make_photo(180, 250)))
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.get_json()["warnings"])


if __name__ == "__main__":
    unittest.main()
