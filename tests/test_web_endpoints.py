import unittest
from unittest.mock import MagicMock
from fastapi.testclient import TestClient

from src.web.app import create_app


class TestWebAuthorEndpoints(unittest.TestCase):
    def setUp(self):
        self.device_mgr = MagicMock()
        self.runner = MagicMock()
        self.config = {
            "device": {"wda_url": "http://localhost:8100"},
            "follow": {"enabled": True},
        }
        self.app = create_app(
            runner=self.runner,
            device_manager=self.device_mgr,
            config=self.config,
        )
        self.client = TestClient(self.app)

    def test_author_profile_endpoint(self):
        self.runner.test_author_profile.return_value = {
            "status": "ok",
            "opened": True,
            "is_following": False,
            "is_private": False,
            "has_pink_button": True,
            "follow_coords": [150.0, 250.0],
            "message": "Profile opened",
        }
        # Test POST
        res = self.client.post("/api/actions/test-author-profile")
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertEqual(data["status"], "ok")
        self.assertTrue(data["opened"])
        self.assertTrue(data["has_pink_button"])
        self.runner.test_author_profile.assert_called_once_with(auto_return=True)

        # Test GET
        res_get = self.client.get("/api/actions/test-author-profile")
        self.assertEqual(res_get.status_code, 200)

    def test_author_follow_endpoint(self):
        self.runner.test_author_follow.return_value = {
            "status": "ok",
            "followed": True,
            "message": "Successfully followed creator & returned to FYP",
        }
        res = self.client.post("/api/actions/test-author-follow")
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertEqual(data["status"], "ok")
        self.assertTrue(data["followed"])
        self.runner.test_author_follow.assert_called_once()

    def test_system_doctor_endpoint(self):
        res = self.client.get("/api/system/doctor")
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertIn("overall_ready", data)
        self.assertIn("checks", data)
        check_ids = [c["id"] for c in data["checks"]]
        self.assertIn("macos", check_ids)
        self.assertIn("xcode", check_ids)
        self.assertIn("bridge", check_ids)

    def test_touch_endpoint_tap_swipe_and_running_guard(self):
        self.device_mgr.wda = MagicMock()
        self.device_mgr.wda.get_window_size.return_value = (400, 800)
        self.device_mgr.wda.tap.return_value = True
        self.device_mgr.wda.drag_from_to.return_value = True
        self.device_mgr.get_screen.return_value = None
        self.runner.stats = MagicMock(state="IDLE")

        res_tap = self.client.post("/api/actions/touch", json={"action": "tap", "x": 0.5, "y": 0.25})
        self.assertEqual(res_tap.status_code, 200)
        self.assertTrue(res_tap.json()["ok"])
        self.device_mgr.wda.tap.assert_called_once_with(200.0, 200.0)

        res_swipe = self.client.post(
            "/api/actions/touch",
            json={"action": "swipe", "from_x": 0.5, "from_y": 0.75, "to_x": 0.5, "to_y": 0.25, "duration_sec": 0.25},
        )
        self.assertEqual(res_swipe.status_code, 200)
        self.assertTrue(res_swipe.json()["ok"])
        self.device_mgr.wda.drag_from_to.assert_called_once_with(200.0, 600.0, 200.0, 200.0, duration_sec=0.25)

        self.runner.stats.state = "RUNNING"
        res_blocked = self.client.post("/api/actions/touch", json={"action": "tap", "x": 0.5, "y": 0.5})
        self.assertEqual(res_blocked.status_code, 409)


if __name__ == "__main__":
    unittest.main()
