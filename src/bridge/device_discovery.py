import asyncio
import inspect
import json
import logging
import os
import subprocess
import sys
import threading
from typing import Any, Dict, List, Optional

from .wda_client import WDAClient

logger = logging.getLogger(__name__)


def _find_pymobiledevice3_bin() -> str:
    venv_dir = os.path.dirname(sys.executable)
    candidate = os.path.join(venv_dir, "pymobiledevice3")
    if os.path.exists(candidate):
        return candidate
    repo_candidate = os.path.abspath(
        os.path.join(os.path.dirname(__file__), "../../.venv/bin/pymobiledevice3")
    )
    if os.path.exists(repo_candidate):
        return repo_candidate
    return "pymobiledevice3"


def parse_remote_browse_devices(raw_devices: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """
    Safely parses `pymobiledevice3 remote browse` JSON output.
    Guards against non-dict connectionState/value payloads (e.g., bool values).
    """
    parsed: List[Dict[str, Any]] = []
    if not isinstance(raw_devices, list):
        return parsed

    for dev in raw_devices:
        if not isinstance(dev, dict):
            continue
        udid = str(dev.get("udid") or "").strip()
        if not udid:
            continue

        conn_state = dev.get("connectionState")
        raw_case = ""
        attached_physically = False
        if isinstance(conn_state, dict):
            raw_case = str(conn_state.get("rawCase") or "")
            conn_val = conn_state.get("value")
            if isinstance(conn_val, dict):
                attached_physically = bool(conn_val.get("attachedPhysically", False))
            elif isinstance(conn_val, bool):
                attached_physically = conn_val

        tunnel_ip = str(dev.get("tunnelDeviceAddress") or "").strip()
        parsed.append({
            "udid": udid,
            "name": str(dev.get("name") or "iPhone"),
            "model": str(dev.get("model") or ""),
            "tunnel_ip": tunnel_ip,
            "attached_physically": attached_physically,
            "connected": raw_case == "connected" or bool(tunnel_ip),
            "connection_type": "usb" if attached_physically else "remote",
            "wda_url": f"http://[{tunnel_ip}]:8100" if tunnel_ip else "",
            "wda_alive": False,
            "screen_size": None,
        })

    parsed.sort(key=lambda d: (not d["attached_physically"], d["name"], d["udid"]))
    return parsed


class DeviceDiscovery:
    """
    Discovers all connected physical iOS devices across CoreDevice (iOS 17/18+)
    and legacy usbmux, and probes per-UDID WebDriverAgent availability.
    """

    def __init__(self, pm3_bin: Optional[str] = None):
        self.pm3_bin = pm3_bin or _find_pymobiledevice3_bin()

    def _query_remote_browse(self) -> List[Dict[str, Any]]:
        try:
            res = subprocess.run(
                [self.pm3_bin, "remote", "browse"],
                capture_output=True,
                text=True,
                timeout=5,
            )
            if res.returncode == 0 and res.stdout.strip():
                raw = json.loads(res.stdout)
                return parse_remote_browse_devices(raw)
        except Exception as e:
            logger.debug(f"remote browse discovery failed: {e}")
        return []

    def _query_usbmux(self) -> List[Dict[str, Any]]:
        devices: List[Dict[str, Any]] = []
        try:
            from pymobiledevice3.usbmux import list_devices

            res = list_devices()
            if inspect.iscoroutine(res):
                try:
                    mux_devices = asyncio.run(res)
                except RuntimeError:
                    loop = asyncio.get_event_loop()
                    mux_devices = loop.run_until_complete(res)
            else:
                mux_devices = res

            for dev in mux_devices:
                udid = str(getattr(dev, "serial", "") or "").strip()
                if not udid:
                    continue
                devices.append({
                    "udid": udid,
                    "name": "iPhone",
                    "model": "",
                    "tunnel_ip": "",
                    "attached_physically": True,
                    "connected": True,
                    "connection_type": getattr(dev, "connection_type", "usb"),
                    "wda_url": "",
                    "wda_alive": False,
                    "screen_size": None,
                })
        except Exception as e:
            logger.debug(f"usbmux discovery failed: {e}")
        return devices

    def discover_devices(self, probe_wda: bool = True) -> List[Dict[str, Any]]:
        """Enumerates connected iOS devices with tunnel address and live WDA status."""
        by_udid: Dict[str, Dict[str, Any]] = {}

        for dev in self._query_remote_browse():
            by_udid[dev["udid"]] = dev

        for udev in self._query_usbmux():
            udid = udev["udid"]
            if udid not in by_udid:
                by_udid[udid] = udev
            else:
                by_udid[udid]["attached_physically"] = True
                by_udid[udid]["connected"] = True

        devices = list(by_udid.values())
        if probe_wda:
            for dev in devices:
                if dev.get("wda_url"):
                    client = WDAClient(base_url=dev["wda_url"], timeout=1.5)
                    if client.is_alive():
                        dev["wda_alive"] = True
                        try:
                            w, h = client.get_window_size()
                            dev["screen_size"] = {"width": w, "height": h}
                        except Exception:
                            pass

        devices.sort(
            key=lambda d: (
                not d.get("attached_physically", False),
                not d.get("wda_alive", False),
                d.get("name", ""),
                d.get("udid", ""),
            )
        )
        return devices

    def find_tunnel_url_for_udid(self, udid: str) -> Optional[str]:
        """Returns live CoreDevice WDA URL strictly for the requested device UDID."""
        if not udid:
            return None
        for dev in self._query_remote_browse():
            if dev.get("udid") == udid and dev.get("tunnel_ip"):
                candidate = f"http://[{dev['tunnel_ip']}]:8100"
                client = WDAClient(base_url=candidate, timeout=2.0)
                if client.is_alive():
                    return candidate
        return None


class WDALauncher:
    """
    Launches and monitors per-UDID WebDriverAgentRunner xcodebuild test processes
    using isolated DerivedData directories so multiple devices can run concurrently.
    """

    def __init__(self, project_root: Optional[str] = None):
        root = project_root or os.path.abspath(os.path.join(os.path.dirname(__file__), "../.."))
        self.project_root = root
        self.wda_xcodeproj = os.path.join(root, "WebDriverAgent", "WebDriverAgent.xcodeproj")
        self.logs_dir = os.path.join(root, "logs")
        self.derived_root = os.path.join(self.logs_dir, "wda_derived")
        self._processes: Dict[str, subprocess.Popen] = {}
        self._lock = threading.Lock()

    def _log_path(self, udid: str) -> str:
        safe = udid.replace("/", "_")
        return os.path.join(self.logs_dir, f"wda_{safe}.log")

    def launch(self, udid: str) -> Dict[str, Any]:
        if not udid or udid == "default":
            return {"status": "error", "udid": udid, "message": "Real device UDID required to launch WDA"}
        if not os.path.exists(self.wda_xcodeproj):
            return {"status": "error", "udid": udid, "message": f"WebDriverAgent project not found at {self.wda_xcodeproj}"}

        with self._lock:
            existing = self._processes.get(udid)
            if existing and existing.poll() is None:
                return self.get_status(udid)

            os.makedirs(self.logs_dir, exist_ok=True)
            derived_path = os.path.join(self.derived_root, udid.replace("/", "_"))
            os.makedirs(derived_path, exist_ok=True)
            log_file = self._log_path(udid)

            cmd = [
                "xcodebuild",
                "-project",
                self.wda_xcodeproj,
                "-scheme",
                "WebDriverAgentRunner",
                "-destination",
                f"id={udid}",
                "-derivedDataPath",
                derived_path,
                "-allowProvisioningUpdates",
                "test",
            ]
            f = open(log_file, "w", encoding="utf-8", errors="replace")
            try:
                proc = subprocess.Popen(
                    cmd,
                    stdout=f,
                    stderr=subprocess.STDOUT,
                    stdin=subprocess.DEVNULL,
                    cwd=self.project_root,
                )
            except Exception as e:
                f.close()
                return {"status": "error", "udid": udid, "message": str(e)}
            self._processes[udid] = proc
            return {
                "status": "starting",
                "udid": udid,
                "pid": proc.pid,
                "log_file": log_file,
                "message": "Launching WebDriverAgentRunner via xcodebuild test",
            }

    def stop(self, udid: str) -> bool:
        with self._lock:
            proc = self._processes.get(udid)
            if not proc:
                return False
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()
            return True

    def get_status(self, udid: str) -> Dict[str, Any]:
        log_file = self._log_path(udid)
        tail_lines: List[str] = []
        if os.path.exists(log_file):
            try:
                with open(log_file, "r", encoding="utf-8", errors="replace") as f:
                    tail_lines = f.read().splitlines()[-60:]
            except Exception:
                pass
        tail_text = "\n".join(tail_lines)

        with self._lock:
            proc = self._processes.get(udid)
            is_alive = proc is not None and proc.poll() is None
            exit_code = proc.poll() if proc is not None else None

        last_error = ""
        for line in reversed(tail_lines):
            low = line.lower()
            if (
                "developer app certificate is not trusted" in low
                or "code signature" in low
                or "finished with error:" in low
                or "failed to launch" in low
                or "error:" in low
                or "** test failed **" in low
            ):
                last_error = line.strip()
                break

        if is_alive:
            if "ServerURLHere->" in tail_text:
                status = "running"
            else:
                status = "starting"
        elif exit_code is not None and exit_code != 0:
            status = "error"
        elif last_error and os.path.exists(log_file):
            status = "error"
        else:
            status = "stopped"

        return {
            "udid": udid,
            "status": status,
            "pid": proc.pid if proc else None,
            "exit_code": exit_code,
            "last_error": last_error,
            "log_file": log_file if os.path.exists(log_file) else "",
        }
