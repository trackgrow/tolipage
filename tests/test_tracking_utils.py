import unittest

from tracking_utils import page_view_already_counted, telegram_event_id


class TrackingUtilsTests(unittest.TestCase):
    def test_telegram_event_id_is_stable(self):
        self.assertEqual(telegram_event_id(42, "1001"), telegram_event_id(42, "1001"))

    def test_telegram_event_id_differs_between_members(self):
        self.assertNotEqual(telegram_event_id(42, "1001"), telegram_event_id(42, "1002"))

    def test_telegram_event_id_is_fixed_length(self):
        self.assertEqual(len(telegram_event_id(42, "x" * 500)), 64)

    def test_page_view_is_counted_only_once_per_session_and_page(self):
        seen = ["7", "9"]
        self.assertTrue(page_view_already_counted(seen, 7))
        self.assertFalse(page_view_already_counted(seen, 8))

    def test_invalid_session_value_does_not_break_view_counting(self):
        self.assertFalse(page_view_already_counted(None, 7))
        self.assertFalse(page_view_already_counted("7", 7))


if __name__ == "__main__":
    unittest.main()
