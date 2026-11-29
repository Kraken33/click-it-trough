import base64
import io
import logging
import threading
import time
from typing import Any, Dict, List, Optional, Tuple
from PIL import Image
import requests

logger = logging.getLogger(__name__)


def normalize_portrait_size(width: int, height: int) -> Tuple[int, int]:
    """Ensures device UI point dimensions are always portrait (width <= height)."""
    w = int(width)
    h = int(height)
    if w > h > 0:
        return h, w
    return w, h


class WDAClientError(Exception):
    """Exception raised for WebDriverAgent communication errors."""
    pass


class WDAClient:
    """
    Lightweight, direct HTTP client communicating with Apple's WebDriverAgent (WDA).
    Connects to http://localhost:8100 over USB port forwarding.
    """

    def __init__(self, base_url: str = "http://127.0.0.1:8100", timeout: float = 10.0):
        # Force 127.0.0.1 to avoid IPv6 ::1 resolution failures on macOS
        cleaned = base_url.rstrip("/")
        if "localhost" in cleaned:
            cleaned = cleaned.replace("localhost", "127.0.0.1")
        self.base_url = cleaned
        self.timeout = timeout
        self.session_id: Optional[str] = None
        self._window_size: Optional[Tuple[int, int]] = None
        self._settings_applied: bool = False
        # Serialize all HTTP calls per device: requests.Session is not thread-safe and
        # iOS WebDriverAgentRunner drops Wi-Fi sockets under concurrent /screenshot + /wda/* calls.
        self._lock = threading.RLock()
        self.http = self._build_http_session()

    def _build_http_session(self) -> requests.Session:
        sess = requests.Session()
        from urllib3.util import Retry
        from requests.adapters import HTTPAdapter
        retries = Retry(
            total=2,
            connect=1,
            read=2,
            backoff_factor=0.1,
            status_forcelist=[500, 502, 503, 504],
        )
        sess.mount("http://", HTTPAdapter(max_retries=retries, pool_connections=4, pool_maxsize=6))
        return sess

    def _reset_http_session(self) -> None:
        with self._lock:
            try:
                self.http.close()
            except Exception:
                pass
            self.http = self._build_http_session()

    def is_busy(self) -> bool:
        """Returns True if another thread is currently executing a WDA HTTP call on this device."""
        acquired = self._lock.acquire(blocking=False)
        if acquired:
            self._lock.release()
            return False
        return True

    def _url(self, endpoint: str) -> str:
        return f"{self.base_url}/{endpoint.lstrip('/')}"

    def is_alive(self) -> bool:
        """Checks if WDA server is responding on the given endpoint without retry backoff."""
        try:
            resp = requests.get(self._url("/status"), timeout=1.2)
            return resp.status_code == 200
        except Exception:
            return False

    def get_status(self) -> Dict[str, Any]:
        """Returns WDA server status, device UDID, iOS version, and capabilities."""
        with self._lock:
            resp = self.http.get(self._url("/status"), timeout=self.timeout)
            if resp.status_code != 200:
                raise WDAClientError(f"Failed to fetch status: {resp.status_code} {resp.text}")
            data = resp.json()
            return data.get("value", data)

    def ensure_session(self, force_new: bool = False) -> str:
        """Retrieves existing active session or creates a new one."""
        with self._lock:
            if not force_new and self.session_id:
                try:
                    resp = self.http.get(self._url(f"/session/{self.session_id}"), timeout=3.0)
                    if resp.status_code == 200:
                        val = resp.json().get("value", {})
                        if not isinstance(val, dict) or "error" not in val:
                            return self.session_id
                except Exception:
                    pass

            # Try active session from status ONLY if it actually validates
            if not force_new:
                try:
                    status = self.get_status()
                    active_id = status.get("sessionId")
                    if active_id:
                        resp = self.http.get(self._url(f"/session/{active_id}"), timeout=3.0)
                        if resp.status_code == 200:
                            val = resp.json().get("value", {})
                            if not isinstance(val, dict) or "error" not in val:
                                self.session_id = active_id
                                self._apply_session_settings()
                                return self.session_id
                except Exception:
                    pass

            # Create fresh session (retry once on stale keep-alive socket drop over Wi-Fi)
            payload = {
                "capabilities": {
                    "alwaysMatch": {
                        "shouldWaitForQuiescence": False,
                        "waitForIdleTimeout": 0,
                        "animationCoolOffTimeout": 0,
                        "accessibilityDeadline": 0,
                        "disableAutomaticScreenshots": True,
                        "eventloopIdleDelaySec": 0,
                        "useNewWDA": False,
                    }
                }
            }
            try:
                resp = self.http.post(self._url("/session"), json=payload, timeout=self.timeout)
            except requests.exceptions.ConnectionError:
                self._reset_http_session()
                resp = self.http.post(self._url("/session"), json=payload, timeout=self.timeout)
            if resp.status_code not in (200, 201):
                raise WDAClientError(f"Failed to create WDA session: {resp.status_code} {resp.text}")
            data = resp.json()
            self.session_id = data.get("sessionId") or data.get("value", {}).get("sessionId")

            # Disable XCTest quiescence waiting to prevent UI freezing in video apps
            self._apply_session_settings()
            return self.session_id

    def _apply_session_settings(self):
        """Disables quiescence, enables fast compressed screenshots, and routes touches through SpringBoard."""
        with self._lock:
            if not self.session_id:
                return
            try:
                settings_payload = {
                    "settings": {
                        "defaultActiveApplication": "com.apple.springboard",
                        "waitForIdleTimeout": 0,
                        "animationCoolOffTimeout": 0,
                        "accessibilityDeadline": 0,
                        "snapshotMaxDepth": 1,
                        "screenshotQuality": 2,
                    }
                }
                resp = self.http.post(
                    self._url(f"/session/{self.session_id}/appium/settings"),
                    json=settings_payload,
                    timeout=2.0,
                )
                if resp.status_code == 200:
                    self._settings_applied = True
            except Exception:
                pass

    def drag_from_to(self, from_x: float, from_y: float, to_x: float, to_y: float, duration_sec: float = 0.35) -> bool:
        """Executes native XCTest drag from (from_x, from_y) to (to_x, to_y). Fast, smooth, and non-blocking."""
        with self._lock:
            session_id = self.ensure_session()
            payload = {
                "fromX": int(from_x),
                "fromY": int(from_y),
                "toX": int(to_x),
                "toY": int(to_y),
                "duration": float(duration_sec),
            }
            resp = self.http.post(
                self._url(f"/session/{session_id}/wda/dragfromtoforduration"),
                json=payload,
                timeout=self.timeout,
            )
            if resp.status_code != 200 or "invalid session id" in resp.text:
                # Recreate session and retry once
                session_id = self.ensure_session(force_new=True)
                resp = self.http.post(
                    self._url(f"/session/{session_id}/wda/dragfromtoforduration"),
                    json=payload,
                    timeout=self.timeout,
                )
            return resp.status_code == 200

    def swipe(
        self,
        direction: str = "up",
        x: Optional[float] = None,
        y: Optional[float] = None,
        velocity: Optional[float] = None,
    ) -> bool:
        """Executes native Apple XCTest swipe on screen or coordinate directly without process hooks."""
        with self._lock:
            session_id = self.ensure_session()
            payload: Dict[str, Any] = {"direction": direction.lower()}
            if x is not None and y is not None:
                payload["x"] = int(x)
                payload["y"] = int(y)
            if velocity:
                payload["velocity"] = float(velocity)
            resp = self.http.post(
                self._url(f"/session/{session_id}/wda/swipe"),
                json=payload,
                timeout=self.timeout,
            )
            if resp.status_code != 200 or "invalid session id" in resp.text:
                session_id = self.ensure_session(force_new=True)
                resp = self.http.post(
                    self._url(f"/session/{session_id}/wda/swipe"),
                    json=payload,
                    timeout=self.timeout,
                )
            return resp.status_code == 200

    def press_and_drag_with_velocity(
        self,
        from_x: float,
        from_y: float,
        to_x: float,
        to_y: float,
        velocity: float = 2600.0,
        press_duration: float = 0.01,
        hold_duration: float = 0.0,
    ) -> bool:
        """Executes native Apple XCTest drag with specified fling velocity for guaranteed pagination."""
        with self._lock:
            session_id = self.ensure_session()
            payload = {
                "fromX": int(from_x),
                "fromY": int(from_y),
                "toX": int(to_x),
                "toY": int(to_y),
                "pressDuration": float(press_duration),
                "velocity": float(velocity),
                "holdDuration": float(hold_duration),
            }
            resp = self.http.post(
                self._url(f"/session/{session_id}/wda/pressAndDragWithVelocity"),
                json=payload,
                timeout=self.timeout,
            )
            if resp.status_code != 200 or "invalid session id" in resp.text:
                session_id = self.ensure_session(force_new=True)
                resp = self.http.post(
                    self._url(f"/session/{session_id}/wda/pressAndDragWithVelocity"),
                    json=payload,
                    timeout=self.timeout,
                )
            return resp.status_code == 200

    def tap(self, x: float, y: float, dwell_ms: int = 60) -> bool:
        """Executes native WDA tap at coordinates (x, y)."""
        with self._lock:
            session_id = self.ensure_session()
            payload = {"x": int(x), "y": int(y)}
            resp = self.http.post(
                self._url(f"/session/{session_id}/wda/tap"),
                json=payload,
                timeout=self.timeout,
            )
            if resp.status_code != 200 or "invalid session id" in resp.text:
                session_id = self.ensure_session(force_new=True)
                resp = self.http.post(
                    self._url(f"/session/{session_id}/wda/tap"),
                    json=payload,
                    timeout=self.timeout,
                )
            return resp.status_code == 200

    def double_tap(self, x: float, y: float, gap_ms: int = 120) -> bool:
        """Executes native WDA double-tap (like heart gesture in TikTok)."""
        with self._lock:
            session_id = self.ensure_session()
            payload = {"x": int(x), "y": int(y)}
            resp = self.http.post(
                self._url(f"/session/{session_id}/wda/doubleTap"),
                json=payload,
                timeout=self.timeout,
            )
            if resp.status_code != 200 or "invalid session id" in resp.text:
                session_id = self.ensure_session(force_new=True)
                resp = self.http.post(
                    self._url(f"/session/{session_id}/wda/doubleTap"),
                    json=payload,
                    timeout=self.timeout,
                )
            return resp.status_code == 200

    def send_keys(self, text: str) -> bool:
        """Sends keystrokes to active iOS input field via WDA /wda/keys."""
        with self._lock:
            session_id = self.ensure_session()
            payload = {"value": list(text)}
            resp = self.http.post(
                self._url(f"/session/{session_id}/wda/keys"),
                json=payload,
                timeout=self.timeout,
            )
            if resp.status_code != 200 or "invalid session id" in resp.text:
                session_id = self.ensure_session(force_new=True)
                resp = self.http.post(
                    self._url(f"/session/{session_id}/wda/keys"),
                    json=payload,
                    timeout=self.timeout,
                )
            return resp.status_code == 200

    def clear_active_input(self) -> bool:
        """Clears the currently focused iOS text input via WDA /element/active + /clear."""
        with self._lock:
            try:
                session_id = self.ensure_session()
                req_timeout = min(self.timeout, 4.0)
                resp = self.http.get(
                    self._url(f"/session/{session_id}/element/active"),
                    timeout=req_timeout,
                )
                if resp.status_code != 200 or "invalid session id" in resp.text:
                    session_id = self.ensure_session(force_new=True)
                    resp = self.http.get(
                        self._url(f"/session/{session_id}/element/active"),
                        timeout=req_timeout,
                    )
                if resp.status_code != 200:
                    return False
                val = resp.json().get("value")
                if not isinstance(val, dict):
                    return False
                elem_id = val.get("ELEMENT") or val.get("element-6066-11e4-a52e-4f735466cecf")
                if not elem_id:
                    return False
                clear_resp = self.http.post(
                    self._url(f"/session/{session_id}/element/{elem_id}/clear"),
                    json={},
                    timeout=req_timeout,
                )
                return clear_resp.status_code == 200
            except Exception as e:
                logger.debug(f"Error clearing active input via WDA: {e}")
                return False

    def dismiss_keyboard(self) -> bool:
        """Dismisses the on-screen keyboard via native WDA /wda/keyboard/dismiss endpoint."""
        with self._lock:
            try:
                session_id = self.ensure_session()
                resp = self.http.post(
                    self._url(f"/session/{session_id}/wda/keyboard/dismiss"),
                    timeout=self.timeout,
                )
                return resp.status_code == 200
            except Exception as e:
                logger.debug(f"Error dismissing keyboard via WDA: {e}")
                return False

    def get_window_size(self) -> Tuple[int, int]:
        """Returns (width, height) of the device screen in UI points."""
        if self._window_size:
            return self._window_size
        with self._lock:
            if self._window_size:
                return self._window_size
            session_id = self.ensure_session()
            resp = self.http.get(self._url(f"/session/{session_id}/window/size"), timeout=self.timeout)
            if resp.status_code != 200 or "invalid session id" in resp.text:
                session_id = self.ensure_session(force_new=True)
                resp = self.http.get(self._url(f"/session/{session_id}/window/size"), timeout=self.timeout)
            if resp.status_code != 200:
                raise WDAClientError(f"Failed to get window size: {resp.status_code} {resp.text}")
            val = resp.json().get("value", {})
            width = int(val.get("width", 393))
            height = int(val.get("height", 852))
            if width > height > 0:
                logger.warning(
                    f"WDA reported landscape window size ({width}x{height}); normalizing to portrait ({height}x{width})."
                )
                width, height = height, width
            self._window_size = (width, height)
            return self._window_size

    def screenshot(self) -> Image.Image:
        """Captures a screenshot of the iPhone screen and returns a PIL Image."""
        with self._lock:
            if not self._settings_applied:
                try:
                    if self.session_id:
                        self._apply_session_settings()
                    else:
                        self.ensure_session()
                except Exception:
                    pass
                self._settings_applied = True
            resp = self.http.get(self._url("/screenshot"), timeout=self.timeout)
            if resp.status_code != 200:
                raise WDAClientError(f"Failed to capture screenshot: {resp.status_code} {resp.text}")
            data = resp.json()
            b64_str = data.get("value")
            if not b64_str:
                raise WDAClientError("WDA returned empty screenshot value")
            img_bytes = base64.b64decode(b64_str)
            return Image.open(io.BytesIO(img_bytes))

    def launch_app(self, bundle_id: str) -> bool:
        """Launches target app by bundle id (e.g. com.zhiliaoapp.musically)."""
        with self._lock:
            try:
                session_id = self.ensure_session()
                payload = {"bundleId": bundle_id}
                resp = self.http.post(
                    self._url(f"/session/{session_id}/wda/apps/launch"),
                    json=payload,
                    timeout=self.timeout,
                )
                if resp.status_code != 200 or "invalid session id" in resp.text:
                    session_id = self.ensure_session(force_new=True)
                    resp = self.http.post(
                        self._url(f"/session/{session_id}/wda/apps/launch"),
                        json=payload,
                        timeout=self.timeout,
                    )
                return resp.status_code == 200
            except Exception as e:
                logger.debug(f"Error launching app {bundle_id}: {e}")
                return False

    def terminate_app(self, bundle_id: str) -> bool:
        """Terminates target app by bundle id."""
        with self._lock:
            try:
                session_id = self.ensure_session()
                payload = {"bundleId": bundle_id}
                resp = self.http.post(
                    self._url(f"/session/{session_id}/wda/apps/terminate"),
                    json=payload,
                    timeout=self.timeout,
                )
                if resp.status_code != 200 or "invalid session id" in resp.text:
                    session_id = self.ensure_session(force_new=True)
                    resp = self.http.post(
                        self._url(f"/session/{session_id}/wda/apps/terminate"),
                        json=payload,
                        timeout=self.timeout,
                    )
                return resp.status_code == 200
            except Exception as e:
                logger.debug(f"Error terminating app {bundle_id}: {e}")
                return False

    def homescreen(self) -> bool:
        """Navigates to the iOS home screen."""
        with self._lock:
            try:
                resp = self.http.post(self._url("/wda/homescreen"), timeout=self.timeout)
                return resp.status_code == 200
            except Exception as e:
                logger.debug(f"Error navigating to homescreen: {e}")
                return False

    def is_app_foreground(self, bundle_id: str) -> Optional[bool]:
        """Checks whether target iOS bundleId is running in the foreground (XCUIApplicationState == 4)."""
        with self._lock:
            try:
                session_id = self.ensure_session()
                resp = self.http.post(
                    self._url(f"/session/{session_id}/wda/apps/state"),
                    json={"bundleId": bundle_id},
                    timeout=5.0,
                )
                if resp.status_code != 200 or "invalid session id" in resp.text:
                    session_id = self.ensure_session(force_new=True)
                    resp = self.http.post(
                        self._url(f"/session/{session_id}/wda/apps/state"),
                        json={"bundleId": bundle_id},
                        timeout=5.0,
                    )
                if resp.status_code == 200:
                    val = resp.json().get("value")
                    if isinstance(val, int) and not isinstance(val, bool):
                        return val == 4
            except Exception:
                pass
            return None

    def perform_w3c_actions(self, actions: List[Dict[str, Any]]) -> bool:
        """
        Executes raw W3C Actions API actions on the active session.
        Enables microsecond-precise synthetic touch sequences.
        """
        with self._lock:
            session_id = self.ensure_session()
            payload = {"actions": actions}
            resp = self.http.post(
                self._url(f"/session/{session_id}/actions"),
                json=payload,
                timeout=self.timeout,
            )
            if resp.status_code != 200:
                raise WDAClientError(f"Action execution failed: {resp.status_code} {resp.text}")
            return True



    def dismiss_alert(self) -> bool:
        """Dismisses any active iOS system modal alert."""
        try:
            session_id = self.ensure_session()
            resp = requests.post(self._url(f"/session/{session_id}/alert/dismiss"), timeout=3.0)
            return resp.status_code == 200
        except Exception:
            return False

    def accept_alert(self) -> bool:
        """Accepts any active iOS system modal alert."""
        try:
            session_id = self.ensure_session()
            resp = requests.post(self._url(f"/session/{session_id}/alert/accept"), timeout=3.0)
            return resp.status_code == 200
        except Exception:
            return False
