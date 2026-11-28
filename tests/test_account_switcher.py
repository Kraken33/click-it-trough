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

    def test_finds_handle_when_ocr_inserts_space(self):
        # Regression for Instagram switcher OCR reading "edmos 3d" for @edmos3d
        switcher, _dm, _gesture, _recover_fn = self._make_switcher([])
        obs_sheet = [
            ("edmos.io", 0.28, 0.35, 0.15, 0.02),
            ("edmos 3d", 0.28, 0.41, 0.16, 0.02),
        ]
        coords = switcher.find_account_in_sheet(obs_sheet, "edmos3d")
        self.assertIsNotNone(coords)
        self.assertAlmostEqual(coords[0], 0.28, places=2)
        self.assertAlmostEqual(coords[1], 0.41, places=2)

    def test_skips_blind_taps_when_ensure_app_open_fails(self):
        # Regression for AccountSwitcher tapping Home Screen apps when ensure_app_open() returned False
        switcher, _dm, gesture, _recover_fn = self._make_switcher([])
        switcher.ensure_app_open_fn = MagicMock(return_value=False)

        with patch("time.sleep", return_value=None):
            ok, msg = switcher.switch_to_account("kseniia5487", max_attempts=2)

        self.assertFalse(ok)
        self.assertIn("Could not open", msg)
        gesture.tap_at.assert_not_called()

    def test_recovers_to_feed_before_profile_tap_when_on_search_reel(self):
        # Regression for Instagram sitting on a Search Reel (no bottom nav bar) when switching accounts
        obs_search_reel = [
            ("HOW TO USE AI", 0.50, 0.20, 0.80, 0.04),
            ("Add comment...", 0.22, 0.94, 0.28, 0.02),
        ]
        obs_feed = [("Profile", 0.90, 0.94, 0.10, 0.04)]
        obs_profile = [("@edmos3d", 0.50, 0.30, 0.30, 0.03)]
        switcher, _dm, gesture, recover_fn = self._make_switcher(
            [obs_search_reel, obs_feed, obs_profile]
        )
        detector = MagicMock()
        detector.classify_screen_state.return_value = ("search_video", ["search_reel_active"])
        switcher.detector = detector

        with patch("time.sleep", return_value=None):
            ok, msg = switcher.switch_to_account("edmos3d", max_attempts=1)

        self.assertTrue(ok)
        self.assertIn("Already on @edmos3d", msg)
        # Called once before Profile tap (to exit search_video) and once to return to feed
        self.assertEqual(recover_fn.call_count, 2)
        self.assertEqual(gesture.tap_at.call_count, 1)

    def test_device_manager_skip_if_busy_returns_cached_screen(self):
        from src.bridge.device_manager import DeviceManager

        dm = DeviceManager(wda_url="http://127.0.0.1:8100")
        cached = Image.new("RGB", (100, 200), color="blue")
        dm._last_screenshot = cached
        dm._last_screenshot_ts = 0.0  # stale
        dm.client.is_busy = MagicMock(return_value=True)
        dm.client.screenshot = MagicMock(side_effect=AssertionError("Should not call WDA while busy"))

        result = dm.get_screen(max_age=3.0, skip_if_busy=True)
        self.assertIs(result, cached)


if __name__ == "__main__":
    unittest.main()
