import unittest

from tracking_utils import page_view_already_counted, telegram_event_id, meta_external_id, valid_meta_pixel_id


class TrackingUtilsTests(unittest.TestCase):
    def test_telegram_event_id_is_stable(self):
        self.assertEqual(telegram_event_id(42, "1001"), telegram_event_id(42, "1001"))

    def test_telegram_event_id_differs_between_members(self):
        self.assertNotEqual(telegram_event_id(42, "1001"), telegram_event_id(42, "1002"))

    def test_telegram_event_id_is_fixed_length(self):
        self.assertEqual(len(telegram_event_id(42, "x" * 500)), 64)

    def test_meta_external_id_is_sha256_and_stable(self):
        value = meta_external_id(' 123456 ')
        self.assertEqual(value, meta_external_id('123456'))
        self.assertEqual(len(value), 64)
        self.assertNotEqual(value, meta_external_id('654321'))

    def test_empty_meta_external_id_is_empty(self):
        self.assertEqual(meta_external_id(''), '')

    def test_meta_pixel_id_validation(self):
        self.assertTrue(valid_meta_pixel_id('123456789012345'))
        self.assertFalse(valid_meta_pixel_id(''))
        self.assertFalse(valid_meta_pixel_id('12345abc'))
        self.assertFalse(valid_meta_pixel_id('1234'))

    def test_page_view_is_counted_only_once_per_session_and_page(self):
        seen = ["7", "9"]
        self.assertTrue(page_view_already_counted(seen, 7))
        self.assertFalse(page_view_already_counted(seen, 8))

    def test_invalid_session_value_does_not_break_view_counting(self):
        self.assertFalse(page_view_already_counted(None, 7))
        self.assertFalse(page_view_already_counted("7", 7))


class ImageUploadSignatureTests(unittest.TestCase):
    def test_accepts_jpeg_signature(self):
        from upload_utils import valid_image_signature
        self.assertTrue(valid_image_signature(b"\xff\xd8\xff\xe0rest", "image/jpeg"))

    def test_accepts_png_signature(self):
        from upload_utils import valid_image_signature
        self.assertTrue(valid_image_signature(b"\x89PNG\r\n\x1a\nrest", "image/png"))

    def test_accepts_gif_signatures(self):
        from upload_utils import valid_image_signature
        self.assertTrue(valid_image_signature(b"GIF87arest", "image/gif"))
        self.assertTrue(valid_image_signature(b"GIF89arest", "image/gif"))

    def test_accepts_webp_signature(self):
        from upload_utils import valid_image_signature
        self.assertTrue(valid_image_signature(b"RIFF1234WEBPrest", "image/webp"))

    def test_rejects_mismatched_or_unknown_content(self):
        from upload_utils import valid_image_signature
        self.assertFalse(valid_image_signature(b"<html>not an image</html>", "image/png"))
        self.assertFalse(valid_image_signature(b"\x89PNG\r\n\x1a\n", "image/jpeg"))
        self.assertFalse(valid_image_signature(b"anything", "image/svg+xml"))
        self.assertFalse(valid_image_signature(b"", "image/png"))



class ImageUploadMimeResolutionTests(unittest.TestCase):
    def test_resolves_android_jpeg_with_empty_mime(self):
        from upload_utils import resolve_image_content_type
        self.assertEqual(resolve_image_content_type("photo.jpg", ""), "image/jpeg")

    def test_resolves_generic_octet_stream_by_extension(self):
        from upload_utils import resolve_image_content_type
        self.assertEqual(resolve_image_content_type("photo.webp", "application/octet-stream"), "image/webp")

    def test_accepts_declared_supported_mime(self):
        from upload_utils import resolve_image_content_type
        self.assertEqual(resolve_image_content_type("photo.bin", "image/png"), "image/png")

    def test_rejects_explicit_unsupported_mime_even_with_image_extension(self):
        from upload_utils import resolve_image_content_type
        self.assertIsNone(resolve_image_content_type("photo.jpg", "image/svg+xml"))

    def test_rejects_unknown_extension_when_mime_is_missing(self):
        from upload_utils import resolve_image_content_type
        self.assertIsNone(resolve_image_content_type("photo.bin", ""))


if __name__ == "__main__":
    unittest.main()
