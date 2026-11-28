import logging
import threading
import time
from typing import Any, Dict, List, Optional, Tuple
from PIL import Image

from .device_discovery import DeviceDiscovery, parse_remote_browse_devices
from .wda_client import WDAClient, WDAClientError

logger = logging.getLogger(__name__)


class DeviceManager:
    """
    Manages physical iPhone connection state, USB detection, and WDA health.
    Can be bound to a specific device UDID for multi-device operation.
    """

    def __init__(self, wda_url: str = "http://localhost:8100", udid: Optional[str] = None):
        self.udid = udid
        self.wda_url = wda_url
        self.client = WDAClient(base_url=wda_url)
        self._discovery = DeviceDiscovery()
        self._device_info: Dict[str, Any] = {}
        self._last_screenshot: Optional[Image.Image] = None
        self._last_screenshot_ts: float = 0.0
        self._last_screenshot_err_ts: float = 0.0
        self._screenshot_lock = threading.Lock()
        self._conn_cache: Optional[Dict[str, Any]] = None
        self._conn_cache_ts: float = 0.0
        self._tunnel_discovery_ts: float = 0.0

    def list_usb_devices(self) -> List[Dict[str, Any]]:
        """Scans for connected iOS devices via pymobiledevice3."""
        devices = []
        try:
            import inspect
            from pymobiledevice3.usbmux import list_devices
            
            res = list_devices()
            if inspect.iscoroutine(res):
                import asyncio
                try:
                    mux_devices = asyncio.run(res)
                except RuntimeError:
                    # If already in an event loop
                    loop = asyncio.get_event_loop()
                    mux_devices = loop.run_until_complete(res)
            else:
                mux_devices = res

            for dev in mux_devices:
                devices.append({
                    "serial": dev.serial,
                    "connection_type": getattr(dev, "connection_type", "usb"),
                    "udid": dev.serial,
                })
        except Exception as e:
            logger.debug(f"USB discovery via pymobiledevice3 failed: {e}")
        return devices

    def discover_tunnel_url(self, force: bool = False) -> Optional[str]:
        """Discovers iOS 17/18+ CoreDevice tunnel IP, strictly scoped to self.udid when set."""
        now = time.time()
        if not force and (now - self._tunnel_discovery_ts) < 20.0:
            return None
        self._tunnel_discovery_ts = now
        try:
            if self.udid and self.udid != "default":
                return self._discovery.find_tunnel_url_for_udid(self.udid)

            import json, subprocess
            pm3 = self._discovery.pm3_bin
            res = subprocess.run(
                [pm3, "remote", "browse"],
                capture_output=True,
                text=True,
                timeout=4,
            )
            if res.returncode == 0 and res.stdout.strip():
                devices = parse_remote_browse_devices(json.loads(res.stdout))
                for dev in devices:
                    tunnel_ip = dev.get("tunnel_ip")
                    if tunnel_ip:
                        candidate_url = f"http://[{tunnel_ip}]:8100"
                        test_client = WDAClient(base_url=candidate_url, timeout=2.0)
                        if test_client.is_alive():
                            return candidate_url
        except Exception as e:
            logger.debug(f"Tunnel auto-discovery error: {e}")
        return None

    def check_connection(self, force: bool = False) -> Dict[str, Any]:
        """
        Tests connection to WDA and fetches device information.
        Caches result for 5s when force=False to avoid saturating WDA during dashboard polling.
        """
        now = time.time()
        if not force and self._conn_cache is not None and (now - self._conn_cache_ts) < 5.0:
            return self._conn_cache

        usb_devices = self.list_usb_devices()
        is_wda_alive = self.client.is_alive()

        if not is_wda_alive:
            tunnel_url = self.discover_tunnel_url()
            if tunnel_url:
                self.wda_url = tunnel_url
                self.client = WDAClient(base_url=tunnel_url)
                is_wda_alive = True

        status_info: Dict[str, Any] = {
            "connected": is_wda_alive,
            "wda_alive": is_wda_alive,
            "usb_devices_count": len(usb_devices),
            "usb_devices": usb_devices,
            "wda_url": self.wda_url,
            "details": {},
            "screen_size": None,
        }

        if is_wda_alive:
            try:
                status = self.client.get_status()
                status_info["details"] = status
                width, height = self.client.get_window_size()
                status_info["screen_size"] = {"width": width, "height": height}
                self._device_info = status_info
            except Exception as e:
                logger.warning(f"Error fetching WDA status details: {e}")

        self._conn_cache = status_info
        self._conn_cache_ts = now
        return status_info

    def get_screen(
        self,
        max_width: int = 400,
        force_fresh: bool = False,
        max_age: float = 1.0,
        skip_if_busy: bool = False,
    ) -> Optional[Image.Image]:
        """
        Captures latest screen frame, with optional thumbnail scaling for the web dashboard.
        Caches frames briefly and avoids queueing concurrent dashboard grabs behind active actions.
        """
        now = time.time()
        if not force_fresh:
            if self._last_screenshot and (now - self._last_screenshot_ts) < max_age:
                return self._last_screenshot
            if self._screenshot_lock.locked() and self._last_screenshot is not None:
                return self._last_screenshot
            if skip_if_busy:
                is_busy_fn = getattr(self.client, "is_busy", None)
                if callable(is_busy_fn) and is_busy_fn() and self._last_screenshot is not None:
                    return self._last_screenshot
            # Back off after a recent connection error so dead Wi-Fi hosts aren't hammered every 2.5s
            if self._last_screenshot_err_ts and (now - self._last_screenshot_err_ts) < 8.0:
                return self._last_screenshot

        with self._screenshot_lock:
            now = time.time()
            if not force_fresh and self._last_screenshot and (now - self._last_screenshot_ts) < max_age:
                return self._last_screenshot
            if not force_fresh and self._last_screenshot_err_ts and (now - self._last_screenshot_err_ts) < 8.0:
                return self._last_screenshot
            try:
                img = self.client.screenshot()
                if img is not None:
                    img.load()
                self._last_screenshot = img
                self._last_screenshot_ts = time.time()
                self._last_screenshot_err_ts = 0.0
                return img
            except Exception as e:
                # Try discovering direct CoreDevice tunnel if localhost failed (rate-limited to once per 20s)
                tunnel_url = self.discover_tunnel_url()
                if tunnel_url and tunnel_url != self.wda_url:
                    try:
                        self.wda_url = tunnel_url
                        self.client = WDAClient(base_url=tunnel_url)
                        img = self.client.screenshot()
                        if img is not None:
                            img.load()
                        self._last_screenshot = img
                        self._last_screenshot_ts = time.time()
                        self._last_screenshot_err_ts = 0.0
                        return img
                    except Exception:
                        pass
                self._last_screenshot_err_ts = time.time()
                logger.debug(f"Screenshot capture failed: {e}")
                return self._last_screenshot
