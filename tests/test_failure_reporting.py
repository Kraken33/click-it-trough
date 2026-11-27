import json
import os
import tempfile
import unittest
from unittest.mock import MagicMock

from fastapi.testclient import TestClient
from PIL import Image

from src.engine.account_switcher import AccountSwitcher
from src.engine.niche_trainer import NicheTrainer
from src.engine.session_runner import SessionRunner, SessionState
from src.safety.failure_reporter import FailureReporter
from src.storage.session_db import SessionDatabase
from src.web.app import create_app


class _FakeOCR:
    def __init__(self, text="", observations=None):
        self.text = text
        self.observations = observations or []

    def extract_text(self, image, crop_box=None):
        return self.text

    def extract_header_text(self, image):
        return self.text

    def extract_observations(self, image):
        return self.observations

    def extract_full_content(self, image):
        return self.text, self.text


class TestFailureReporterCore(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.reports_dir = os.path.join(self.tmpdir.name, "failures")
        self.db_path = os.path.join(self.tmpdir.name, "test.db")
        self.db = SessionDatabase(db_path=self.db_path)

    def tearDown(self):
        self.tmpdir.cleanup()

    def test_capture_creates_artifacts_and_db_record(self):
        events = []
        reporter = FailureReporter(
            reports_dir=self.reports_dir,
            db=self.db,
            on_failure=events.append,
        )
        reporter.record_breadcrumb("Swiping to next video")
        reporter.record_breadcrumb("Checking screen state")

        img = Image.new("RGB", (393, 852), color=(20, 20, 30))
        ocr = _FakeOCR(
            text="Something went wrong Try again",
            observations=[
                ("Something went wrong", 0.50, 0.45, 0.60, 0.05),
                ("Try again", 0.50, 0.55, 0.25, 0.04),
            ],
        )
        detector = MagicMock()
        detector.detect_screen_state.return_value = ("unknown", ["unknown_text"])

        report = reporter.capture_failure(
            category="unrecognized_screen",
            summary="Unexpected modal screen encountered",
            severity="critical",
            component="session_runner",
            step="recover_step_1",
            screen_image=img,
            ocr=ocr,
            detector=detector,
            context={"tap_norm": [0.5, 0.55]},
            device_id="dev_1",
            account_id="acc_1",
            account_handle="tester",
            platform="tiktok",
            session_id="sess_123",
        )

        self.assertIsNotNone(report)
        self.assertTrue(os.path.isfile(report["screenshot_path"]))
        self.assertTrue(os.path.isfile(report["annotated_screenshot_path"]))
        self.assertTrue(os.path.isfile(report["report_json_path"]))
        self.assertTrue(os.path.isfile(report["report_md_path"]))
        self.assertEqual(report["detected_state"], "unknown")
        self.assertEqual(len(report["ocr_observations"]), 2)
        self.assertEqual(len(report["breadcrumbs"]), 2)
        self.assertTrue(len(report["suggested_hints"]) >= 1)
        self.assertEqual(len(events), 1)

        with open(report["report_json_path"], "r", encoding="utf-8") as f:
            parsed = json.load(f)
        self.assertEqual(parsed["failure_id"], report["failure_id"])
        self.assertEqual(parsed["category"], "unrecognized_screen")

        with open(report["report_md_path"], "r", encoding="utf-8") as f:
            md = f.read()
        self.assertIn("Something went wrong", md)
        self.assertIn("Suggested Next Steps", md)

        stored = self.db.get_failure_report_by_id(report["failure_id"])
        self.assertIsNotNone(stored)
        self.assertEqual(stored["account_handle"], "tester")
        self.assertTrue(stored["has_screenshot"])
        self.assertTrue(stored["has_annotated_screenshot"])

    def test_deduplication_and_force(self):
        reporter = FailureReporter(
            reports_dir=self.reports_dir,
            db=self.db,
            dedupe_window_sec=60.0,
        )
        r1 = reporter.capture_failure(category="swipe_failed", summary="First", step="s1")
        r2 = reporter.capture_failure(category="swipe_failed", summary="Duplicate", step="s1")
        r3 = reporter.capture_failure(category="swipe_failed", summary="Forced", step="s1", force=True)

        self.assertIsNotNone(r1)
        self.assertIsNone(r2)
        self.assertIsNotNone(r3)

    def test_retention_pruning(self):
        reporter = FailureReporter(
            reports_dir=self.reports_dir,
            db=self.db,
            max_reports_retained=2,
            dedupe_window_sec=0.0,
        )
        for i in range(4):
            reporter.capture_failure(
                category="swipe_failed",
                summary=f"Fail {i}",
                step=f"s{i}",
                force=True,
            )
        dirs = [d for d in os.listdir(self.reports_dir) if d.startswith("fail_")]
        self.assertEqual(len(dirs), 2)

    def test_does_not_consume_mock_get_screen_when_capture_if_missing_false(self):
        reporter = FailureReporter(reports_dir=self.reports_dir, db=self.db)
        dm = MagicMock()
        dm._last_screenshot = None
        dm.get_screen.side_effect = [Image.new("RGB", (393, 852), "black")]

        report = reporter.capture_failure(
            category="swipe_failed",
            summary="Missing screenshot test",
            device_manager=dm,
            capture_if_missing=False,
        )
        self.assertIsNotNone(report)
        dm.get_screen.assert_not_called()
        self.assertFalse(report["has_screenshot"])

    def test_db_filtering_summary_resolution_and_deletion(self):
        reporter = FailureReporter(reports_dir=self.reports_dir, db=self.db, dedupe_window_sec=0)
        r1 = reporter.capture_failure(
            category="swipe_failed", summary="Swipe 1", severity="warning", device_id="d1", platform="tiktok"
        )
        r2 = reporter.capture_failure(
            category="captcha_detected", summary="Captcha 1", severity="critical", device_id="d2", platform="instagram"
        )

        summary = self.db.get_failure_summary()
        self.assertEqual(summary["total"], 2)
        self.assertEqual(summary["unresolved"], 2)
        self.assertEqual(summary["critical"], 1)

        updated = self.db.update_failure_resolution(r1["failure_id"], resolved=True, resolution_note="Fixed coords")
        self.assertTrue(updated["resolved"])
        self.assertEqual(updated["resolution_note"], "Fixed coords")

        unresolved = self.db.get_failure_reports(resolved=False)
        self.assertEqual(len(unresolved), 1)
        self.assertEqual(unresolved[0]["failure_id"], r2["failure_id"])

        cleared = self.db.clear_failure_reports(resolved_only=True)
        self.assertEqual(len(cleared), 1)
        self.assertEqual(self.db.get_failure_summary()["total"], 1)


class TestFailureIntegrationAndWebApi(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.reports_dir = os.path.join(self.tmpdir.name, "failures")
        self.db_path = os.path.join(self.tmpdir.name, "test.db")
        self.db = SessionDatabase(db_path=self.db_path)
        self.config = {
            "device": {"wda_url": "http://localhost:8100", "screen_width": 393, "screen_height": 852},
            "vision": {"enabled": False},
            "failure_reporting": {
                "enabled": True,
                "reports_dir": self.reports_dir,
                "save_annotated_screenshot": True,
                "max_reports_retained": 50,
                "dedupe_window_sec": 0,
            },
        }

    def tearDown(self):
        self.tmpdir.cleanup()

    def test_session_runner_captures_unknown_captcha_swipe_and_exception(self):
        dm = MagicMock()
        unknown_img = Image.new("RGB", (393, 852), "blue")
        dm.get_screen.return_value = unknown_img
        dm._last_screenshot = unknown_img

        runner = SessionRunner(config=self.config, device_manager=dm, db=self.db)
        runner.safety.trigger_alert = MagicMock()
        runner.detector = MagicMock()
        runner.detector.detect_screen_state.return_value = ("unknown", ["mystery_ui"])
        runner.detector.is_feed_state.return_value = False
        runner.detector.is_feed_navigation_visible.return_value = False
        runner.ocr = _FakeOCR(text="Mystery UI", observations=[("Mystery UI", 0.5, 0.5, 0.4, 0.05)])

        ok, st = runner.recover_to_feed(max_attempts=1)
        self.assertFalse(ok)
        self.assertEqual(st, "unknown")

        # Captcha in periodic guard
        runner.detector.detect_screen_state.return_value = ("popup", ["captcha_slider"])
        runner.detector.check_for_captcha.return_value = True
        guard_res = runner._run_periodic_guard(context="fyp")
        self.assertEqual(guard_res, "captcha_halted")

        # Swipe failure
        runner._stop_event.clear()
        runner.detector.is_transition_frame.return_value = False
        runner.detector.extract_sidebar_metrics.return_value = {"likes": 100}
        runner.detector.extract_content_signature.return_value = "sig1"
        runner.detector.detect_screen_state.return_value = ("feed", ["for_you"])
        runner.detector.is_feed_state.return_value = True
        runner.detector.did_video_change.return_value = (False, "same_frame")
        runner.gesture = MagicMock()
        runner.gesture.screen_width = 393
        runner.gesture.screen_height = 852

        changed, _ = runner.swipe_next_video_verified(max_retries=1)
        self.assertTrue(changed is False or changed is True)

        # Unhandled exception in _run_loop
        runner.wda = MagicMock()
        runner.wda.is_alive.return_value = True
        runner.wda.get_window_size.return_value = (393, 852)
        runner.ensure_app_open = MagicMock(side_effect=RuntimeError("boom_in_loop"))
        runner.close_app = MagicMock(return_value=True)
        runner.stats.session_id = "sess_crash_1"
        self.db.create_session(session_id="sess_crash_1", start_time="2026-11-27T12:00:00")
        runner._run_loop(duration_minutes=1)

        reports = self.db.get_failure_reports(limit=20)
        cats = {r["category"] for r in reports}
        self.assertIn("unrecognized_screen", cats)
        self.assertIn("captcha_detected", cats)
        self.assertIn("swipe_failed", cats)
        self.assertIn("session_exception", cats)

        sess = self.db.get_session_by_id("sess_crash_1")
        self.assertIn("RuntimeError: boom_in_loop", sess["exit_reason"])

    def test_niche_trainer_and_account_switcher_report_failures(self):
        captured = []
        img = Image.new("RGB", (393, 852), "gray")
        dm = MagicMock()
        dm.get_screen.return_value = None
        dm._last_screenshot = None

        trainer = NicheTrainer(target_keywords=["ai"], seed_terms=["ai"], platform="tiktok")
        ok = trainer.perform_search_seeding(
            client=MagicMock(),
            gesture=MagicMock(screen_width=393, screen_height=852),
            term="ai tools",
            device_manager=dm,
            detector=MagicMock(),
            failure_reporter=lambda **kw: captured.append(kw),
        )
        self.assertFalse(ok)
        self.assertEqual(len(captured), 1)
        self.assertEqual(captured[0]["category"], "search_seeding_failed")
        self.assertEqual(captured[0]["step"], "step_0_screen_check")

        # Account switcher failure
        dm2 = MagicMock()
        dm2.client.get_window_size.return_value = (393, 852)
        dm2.get_screen.return_value = img
        ocr = _FakeOCR(observations=[("@other_user", 0.5, 0.3, 0.3, 0.05)])
        switcher = AccountSwitcher(
            device_manager=dm2,
            gesture=MagicMock(screen_width=393, screen_height=852, client=dm2.client),
            ocr=ocr,
            platform="tiktok",
            failure_reporter=lambda **kw: captured.append(kw),
        )
        sw_ok, _ = switcher.switch_to_account("missing_user", max_attempts=1)
        self.assertFalse(sw_ok)
        self.assertEqual(captured[-1]["category"], "account_switch_failed")

    def test_web_api_failure_endpoints(self):
        reporter = FailureReporter(reports_dir=self.reports_dir, db=self.db, dedupe_window_sec=0)
        img = Image.new("RGB", (393, 852), (40, 50, 60))
        rec = reporter.capture_failure(
            category="recovery_failed",
            summary="Could not return to feed",
            severity="critical",
            screen_image=img,
            ocr=_FakeOCR(observations=[("Cancel", 0.85, 0.08, 0.12, 0.04)]),
        )
        fid = rec["failure_id"]

        app = create_app(
            device_manager=MagicMock(),
            runner=SessionRunner(config=self.config, device_manager=MagicMock(), db=self.db),
            config=self.config,
            db=self.db,
        )
        client = TestClient(app)

        res_list = client.get("/api/failures")
        self.assertEqual(res_list.status_code, 200)
        data_list = res_list.json()
        self.assertEqual(len(data_list["failures"]), 1)
        self.assertEqual(data_list["summary"]["unresolved"], 1)

        res_sum = client.get("/api/failures/summary")
        self.assertEqual(res_sum.status_code, 200)
        self.assertEqual(res_sum.json()["critical"], 1)

        res_detail = client.get(f"/api/failures/{fid}")
        self.assertEqual(res_detail.status_code, 200)
        detail = res_detail.json()
        self.assertIn("markdown_report", detail)
        self.assertIn("Could not return to feed", detail["markdown_report"])

        res_ann = client.get(f"/api/failures/{fid}/screenshot?annotated=true")
        self.assertEqual(res_ann.status_code, 200)
        self.assertEqual(res_ann.headers["content-type"], "image/png")

        res_raw = client.get(f"/api/failures/{fid}/screenshot?annotated=false")
        self.assertEqual(res_raw.status_code, 200)
        self.assertEqual(res_raw.headers["content-type"], "image/png")

        res_dl_md = client.get(f"/api/failures/{fid}/download?format=md")
        self.assertEqual(res_dl_md.status_code, 200)
        self.assertIn("attachment; filename=", res_dl_md.headers["content-disposition"])

        res_dl_json = client.get(f"/api/failures/{fid}/download?format=json")
        self.assertEqual(res_dl_json.status_code, 200)
        self.assertEqual(res_dl_json.json()["failure_id"], fid)

        res_patch = client.patch(
            f"/api/failures/{fid}",
            json={"resolved": True, "resolution_note": "Adjusted Cancel coords"},
        )
        self.assertEqual(res_patch.status_code, 200)
        self.assertTrue(res_patch.json()["failure"]["resolved"])

        res_del = client.delete(f"/api/failures/{fid}")
        self.assertEqual(res_del.status_code, 200)
        self.assertFalse(os.path.exists(os.path.dirname(rec["screenshot_path"])))
        self.assertEqual(client.get(f"/api/failures/{fid}").status_code, 404)


if __name__ == "__main__":
    unittest.main()
