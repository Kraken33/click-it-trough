import unittest
from unittest.mock import MagicMock, patch
from PIL import Image

from src.engine.account_switcher import AccountSwitcher, normalize_handle


class TestAccountSwitcher(unittest.TestCase):
    def _make_switcher(self, obs_sequence):
        dm = MagicMock()
        dm.client.get_window_size.return_value = (400, 800)
        dm.get_screen.return_value = Image.new("RGB", (400, 800), color="black")

        gesture = MagicMock()
        gesture.screen_width = 400
        gesture.screen_height = 800
        gesture.tap_at = MagicMock(return_value=True)
        gesture.client = dm.client

        ocr = MagicMock()
        ocr.extract_observations.side_effect = obs_sequence

        recover_fn = MagicMock(return_value=(True, "feed"))
        ensure_fn = MagicMock(return_value=True)

        switcher = AccountSwitcher(
            device_manager=dm,
            gesture=gesture,
            ocr=ocr,
            ensure_app_open_fn=ensure_fn,
            recover_to_feed_fn=recover_fn,
        )
        return switcher, dm, gesture, recover_fn

    def test_already_active_short_circuits(self):
        # 1) Feed screen with Profile tab at bottom-right
        # 2) Profile screen showing @scooter_one
        obs_feed = [("Profile", 0.90, 0.94, 0.1, 0.04)]
        obs_profile = [("@scooter_one", 0.50, 0.30, 0.3, 0.03)]
        switcher, _dm, gesture, recover_fn = self._make_switcher([obs_feed, obs_profile])

        with patch("time.sleep", return_value=None):
            ok, msg = switcher.switch_to_account("scooter_one")

        self.assertTrue(ok)
        self.assertIn("Already on @scooter_one", msg)
        recover_fn.assert_called_once()
        # Should tap Profile tab once, never open switcher dropdown
        self.assertEqual(gesture.tap_at.call_count, 1)

    def test_switches_via_dropdown_and_sheet(self):
        obs_feed = [("Profile", 0.90, 0.94, 0.1, 0.04)]
        obs_profile = [("Scooter One", 0.50, 0.07, 0.3, 0.03), ("@scooter_one", 0.50, 0.30, 0.3, 0.03)]
        obs_sheet = [
            ("Switch account", 0.50, 0.42, 0.4, 0.04),
            ("@scooter_one", 0.35, 0.52, 0.3, 0.04),
            ("@drift_two", 0.35, 0.65, 0.3, 0.04),
        ]
        switcher, _dm, gesture, recover_fn = self._make_switcher([obs_feed, obs_profile, obs_sheet])

        with patch("time.sleep", return_value=None):
            ok, msg = switcher.switch_to_account("@DRIFT_TWO")

        self.assertTrue(ok)
        self.assertIn("Switched to @drift_two", msg)
        recover_fn.assert_called_once()
        # Taps: Profile tab, dropdown, @drift_two row
        self.assertEqual(gesture.tap_at.call_count, 3)
        last_call = gesture.tap_at.call_args_list[-1][0]
        self.assertAlmostEqual(last_call[0], 0.35 * 400, places=1)
        self.assertAlmostEqual(last_call[1], 0.65 * 800, places=1)

    def test_scrolls_sheet_to_find_handle(self):
        obs_feed = [("Profile", 0.90, 0.94, 0.1, 0.04)]
        obs_profile = [("Main", 0.50, 0.07, 0.2, 0.03), ("@acct1", 0.50, 0.30, 0.2, 0.03)]
        obs_sheet_1 = [("@acct1", 0.35, 0.52, 0.2, 0.04), ("@acct2", 0.35, 0.64, 0.2, 0.04)]
        obs_sheet_2 = [("@acct3", 0.35, 0.72, 0.2, 0.04)]
        switcher, dm, _gesture, recover_fn = self._make_switcher([obs_feed, obs_profile, obs_sheet_1, obs_sheet_2])

        with patch("time.sleep", return_value=None):
            ok, msg = switcher.switch_to_account("acct3")

        self.assertTrue(ok)
        self.assertIn("Switched to @acct3", msg)
        dm.client.drag_from_to.assert_called_once()
        recover_fn.assert_called_once()

    def test_aborts_safely_when_handle_missing(self):
        obs_feed = [("Profile", 0.90, 0.94, 0.1, 0.04)]
        obs_profile = [("@acct1", 0.50, 0.30, 0.2, 0.03)]
        obs_sheet = [("@acct1", 0.35, 0.52, 0.2, 0.04)]
        switcher, _dm, _gesture, recover_fn = self._make_switcher(
            [obs_feed, obs_profile, obs_sheet, obs_sheet, obs_sheet]
        )

        with patch("time.sleep", return_value=None):
            ok, msg = switcher.switch_to_account("missing_acct", max_attempts=1)

        self.assertFalse(ok)
        self.assertIn("not found", msg)
        recover_fn.assert_not_called()

    def test_normalize_handle(self):
        self.assertEqual(normalize_handle("  @My_Handle "), "my_handle")


if __name__ == "__main__":
    unittest.main()
