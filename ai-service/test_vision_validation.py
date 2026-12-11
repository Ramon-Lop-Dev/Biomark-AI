import unittest

from vision.validation import validar_imagen


class VisionValidationTests(unittest.TestCase):
    def test_accepts_valid_png(self):
        image = b"\x89PNG\r\n\x1a\n" + b"data"
        self.assertEqual(validar_imagen(image, "image/png"), ("image/png", image))

    def test_rejects_mime_without_matching_content(self):
        with self.assertRaisesRegex(ValueError, "contenido"):
            validar_imagen(b"not-a-real-png", "image/png")

    def test_rejects_empty_image(self):
        with self.assertRaisesRegex(ValueError, "vacía"):
            validar_imagen(b"", "image/png")

    def test_detects_png_when_mime_is_generic(self):
        image = b"\x89PNG\r\n\x1a\n" + b"data"
        self.assertEqual(
            validar_imagen(image, "application/octet-stream"),
            ("image/png", image),
        )


if __name__ == "__main__":
    unittest.main()
