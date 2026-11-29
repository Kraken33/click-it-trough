import asyncio
import inspect
import ipaddress
import json
import logging
import os
import subprocess
import sys
import tempfile
import threading
from typing import Any, Dict, List, Optional
from urllib.parse import urlparse

from .wda_client import WDAClient

logger = logging.getLogger(__name__)


def normalize_wifi_wda_url(address: str, default_port: int = 8100) -> str:
    """
    Normalizes user-supplied Wi-Fi addresses into a valid WDA HTTP base URL.
    Accepts: '192.168.1.42', '192.168.1.42:8100', 'http://192.168.1.42:8100',
    'iphone.local', or IPv6 '[fd00::1]:8100'.
    """
    raw = (address or "").strip()
    if not raw:
        raise ValueError("Wi-Fi IP address or hostname is required.")

    if "://" not in raw:
        # Handle bare IPv6 without brackets
        try:
            ipaddress.IPv6Address(raw)
            raw = f"http://[{raw}]:{default_port}"
        except ValueError:
            raw = f"http://{raw}"

    parsed = urlparse(raw)
    scheme = parsed.scheme if parsed.scheme in ("http", "https") else "http"
    host = parsed.hostname
    if not host:
        raise ValueError(f"Invalid Wi-Fi address: {address}")

    port = parsed.port or default_port
    if ":" in host and not host.startswith("["):
        host_fmt = f"[{host}]"
    else:
        host_fmt = host
    return f"{scheme}://{host_fmt}:{port}"


def is_wifi_wda_url(wda_url: str) -> bool:
    """Returns True if the WDA URL points to a non-loopback network/LAN address."""
    if not wda_url:
        return False
    try:
        parsed = urlparse(wda_url if "://" in wda_url else f"http://{wda_url}")
        host = (parsed.hostname or "").strip().lower()
        if not host or host in ("localhost", "127.0.0.1", "::1"):
            return False
        return True
    except Exception:
        return False


def extract_wda_server_url_from_log(log_path: str) -> Optional[str]:
    """Parses the latest `ServerURLHere->http://...<-ServerURLHere` URL from a WDA log file."""
    if not log_path or not os.path.exists(log_path):
        return None
    marker_start = "ServerURLHere->"
    marker_end = "<-ServerURLHere"
    latest_url: Optional[str] = None
    try:
        # ServerURLHere is emitted near session start and long-running WDA logs can grow to
        # several MBs, so scan the entire log instead of only the last few KB.
        with open(log_path, "r", encoding="utf-8", errors="replace") as f:
            for line in f:
                if marker_start not in line:
                    continue
                idx = line.rfind(marker_start)
                start = idx + len(marker_start)
                end = line.find(marker_end, start)
                if end == -1:
                    continue
                url = line[start:end].strip()
                if url.startswith("http"):
                    latest_url = url
        return latest_url
    except Exception:
        return None


def probe_wifi_endpoint(wda_url: str, timeout: float = 2.5) -> Dict[str, Any]:
    """
    Probes a Wi-Fi WebDriverAgent HTTP endpoint (/status) and returns
    reachability, device metadata, and screen dimensions if online.
    """
    client = WDAClient(base_url=wda_url, timeout=timeout)
    try:
        if not client.is_alive():
            return {
                "reachable": False,
                "wda_url": wda_url,
                "error": (
                    f"Could not reach Phone Bridge at {wda_url}. "
                    "Make sure your Mac and iPhone are on the same Wi-Fi network and WebDriverAgent is running."
                ),
            }
        status = client.get_status()
        ios_info = status.get("ios") if isinstance(status.get("ios"), dict) else {}
        os_info = status.get("os") if isinstance(status.get("os"), dict) else {}
        udid = str(
            status.get("udid")
            or ios_info.get("udid")
            or status.get("deviceUdid")
            or ""
        ).strip()
        ios_version = str(os_info.get("version") or ios_info.get("version") or "").strip()
        screen_size = None
        try:
            w, h = client.get_window_size()
            if w and h:
                screen_size = {"width": w, "height": h}
        except Exception:
            pass
        return {
            "reachable": True,
            "wda_url": wda_url,
            "udid": udid,
            "ios_version": ios_version,
            "screen_size": screen_size,
        }
    except Exception as e:
        return {
            "reachable": False,
            "wda_url": wda_url,
            "error": f"Connection failed for {wda_url}: {e}",
        }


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
            "connection_type": "usb" if attached_physically else "wifi",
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

    def _query_devicectl(self) -> List[Dict[str, Any]]:
        """
        Queries Xcode's `xcrun devicectl list devices` to discover Wi-Fi (localNetwork)
        and USB-paired iPhones on macOS / iOS 17+.
        """
        devices: List[Dict[str, Any]] = []
        tmp_path = ""
        try:
            with tempfile.NamedTemporaryFile(suffix=".json", delete=False) as tf:
                tmp_path = tf.name
            res = subprocess.run(
                ["xcrun", "devicectl", "list", "devices", "--json-output", tmp_path],
                capture_output=True,
                text=True,
                timeout=6,
            )
            if res.returncode != 0 or not os.path.exists(tmp_path):
                return devices
            with open(tmp_path, "r", encoding="utf-8") as f:
                data = json.load(f)
            raw_list = (data.get("result") or {}).get("devices") or []
            for dev in raw_list:
                if not isinstance(dev, dict):
                    continue
                hw = dev.get("hardwareProperties") or {}
                props = dev.get("deviceProperties") or {}
                conn = dev.get("connectionProperties") or {}
                if str(hw.get("platform") or "").lower() not in ("ios", ""):
                    continue
                udid = str(hw.get("udid") or "").strip()
                if not udid:
                    continue
                transport = str(conn.get("transportType") or "").lower()
                tunnel_state = str(conn.get("tunnelState") or "").lower()
                tunnel_ip = str(conn.get("tunnelIPAddress") or "").strip()
                is_usb = transport == "wired"
                is_wifi = transport in ("localnetwork", "wifi")
                if not (is_usb or is_wifi or tunnel_state == "connected" or tunnel_ip):
                    continue
                devices.append({
                    "udid": udid,
                    "name": str(props.get("name") or "iPhone"),
                    "model": str(hw.get("marketingName") or hw.get("productType") or ""),
                    "tunnel_ip": tunnel_ip,
                    "attached_physically": is_usb,
                    "connected": tunnel_state == "connected" or is_usb or bool(tunnel_ip),
                    "connection_type": "usb" if is_usb else "wifi",
                    "wda_url": f"http://[{tunnel_ip}]:8100" if tunnel_ip else "",
                    "wda_alive": False,
                    "screen_size": None,
                })
        except Exception as e:
            logger.debug(f"devicectl discovery failed: {e}")
        finally:
            if tmp_path and os.path.exists(tmp_path):
                try:
                    os.remove(tmp_path)
                except OSError:
                    pass
        return devices

    def discover_devices(self, probe_wda: bool = True) -> List[Dict[str, Any]]:
        """Enumerates connected USB & Wi-Fi iOS devices with live WDA status."""
        by_udid: Dict[str, Dict[str, Any]] = {}

        for dev in self._query_remote_browse():
            by_udid[dev["udid"]] = dev

        for ddev in self._query_devicectl():
            udid = ddev["udid"]
            if udid not in by_udid:
                by_udid[udid] = ddev
            else:
                if not by_udid[udid].get("tunnel_ip") and ddev.get("tunnel_ip"):
                    by_udid[udid]["tunnel_ip"] = ddev["tunnel_ip"]
                    by_udid[udid]["wda_url"] = ddev["wda_url"]
                if not by_udid[udid].get("model") and ddev.get("model"):
                    by_udid[udid]["model"] = ddev["model"]
                if ddev.get("attached_physically"):
                    by_udid[udid]["attached_physically"] = True
                    by_udid[udid]["connection_type"] = "usb"

        for udev in self._query_usbmux():
            udid = udev["udid"]
            if udid not in by_udid:
                by_udid[udid] = udev
            else:
                by_udid[udid]["attached_physically"] = True
                by_udid[udid]["connected"] = True
                by_udid[udid]["connection_type"] = "usb"

        devices = list(by_udid.values())
        if probe_wda:
            logs_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), "../../logs"))
            for dev in devices:
                # Prefer direct Wi-Fi LAN URL printed by WDA (ServerURLHere->http://192.168.x.x:8100)
                # when device is not physically attached via USB, or if tunnel probe fails.
                candidates: List[str] = []
                if dev.get("wda_url"):
                    candidates.append(dev["wda_url"])
                wda_log = os.path.join(logs_dir, f"wda_{dev['udid'].replace('/', '_')}.log")
                lan_url = extract_wda_server_url_from_log(wda_log)
                if lan_url:
                    if not dev.get("attached_physically"):
                        candidates.insert(0, lan_url)
                    elif lan_url not in candidates:
                        candidates.append(lan_url)

                for cand in candidates:
                    client = WDAClient(base_url=cand, timeout=1.5)
                    if client.is_alive():
                        dev["wda_url"] = cand
                        dev["wda_alive"] = True
                        if is_wifi_wda_url(cand) and not dev.get("attached_physically"):
                            dev["connection_type"] = "wifi"
                        try:
                            w, h = client.get_window_size()
                            dev["screen_size"] = {"width": w, "height": h}
                        except Exception:
                            pass
                        break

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
        """Returns a live WDA URL (direct Wi-Fi LAN or CoreDevice tunnel) for the requested UDID."""
        if not udid:
            return None

        logs_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), "../../logs"))
        wda_log = os.path.join(logs_dir, f"wda_{udid.replace('/', '_')}.log")
        lan_url = extract_wda_server_url_from_log(wda_log)
        if lan_url:
            client = WDAClient(base_url=lan_url, timeout=2.0)
            if client.is_alive():
                return lan_url

        for dev in self._query_remote_browse():
            if dev.get("udid") == udid and dev.get("tunnel_ip"):
                candidate = f"http://[{dev['tunnel_ip']}]:8100"
                client = WDAClient(base_url=candidate, timeout=2.0)
                if client.is_alive():
                    return candidate
        return None


def classify_wda_install_error(log_text: str) -> Optional[Dict[str, Any]]:
    """
    Inspects xcodebuild / WDA output and returns structured, user-friendly
    remediation steps when Apple requires a manual action on the iPhone or Mac.
    """
    low = (log_text or "").lower()
    if not low.strip():
        return None

    if (
        "developer app certificate is not trusted" in low
        or "has not been explicitly trusted" in low
        or "invalid code signature, inadequate entitlements" in low
        or "verify the developer" in low
        or "0xe8008018" in low
        or "untrusted developer" in low
    ):
        return {
            "code": "trust_certificate",
            "title": "Trust Developer App on Your iPhone",
            "steps": [
                "On your iPhone, open Settings → General → VPN & Device Management.",
                "Tap your Apple ID under Developer App and tap Trust.",
                "Return here and click Retry Install.",
            ],
        }

    if (
        "developer mode is disabled" in low
        or "enable developer mode" in low
        or ("developer mode" in low and ("disabled" in low or "turn on" in low or "not enabled" in low))
    ):
        return {
            "code": "developer_mode",
            "title": "Enable Developer Mode on Your iPhone",
            "steps": [
                "On your iPhone, open Settings → Privacy & Security → Developer Mode.",
                "Toggle Developer Mode ON and allow your iPhone to restart.",
                "Unlock your iPhone after reboot, confirm Turn On, then click Retry Install.",
            ],
        }

    if (
        "device is locked" in low
        or "passcode protected" in low
        or ("locked" in low and ("unlock" in low or "unable to launch" in low))
    ):
        return {
            "code": "unlock_device",
            "title": "Unlock Your iPhone Screen",
            "steps": [
                "Unlock your iPhone with Face ID / Touch ID or your passcode.",
                "Keep the screen awake on the Home Screen and click Retry Install.",
            ],
        }

    if (
        "manual pairing of this device is already in progress" in low
        or "auto-pair failed" in low
        or "coredeviceerror code=4001" in low
        or "not paired" in low
        or "invalid hostid" in low
        or "trust this computer" in low
        or "pairing dialog" in low
    ):
        return {
            "code": "trust_computer",
            "title": "Finish 'Trust This Computer' Pairing on Your iPhone",
            "steps": [
                "Unlock the new iPhone and tap Trust on the 'Trust This Computer?' popup (then enter your passcode).",
                "If no popup appears, open Finder on your Mac, click the iPhone in the sidebar, and click Trust — or unplug and replug the USB cable.",
                "Once trusted, click Retry Install below.",
            ],
        }

    if (
        "requires a development team" in low
        or "no signing certificate" in low
        or "no profiles for" in low
        or "failed to register bundle identifier" in low
        or ("signing for" in low and "requires" in low)
    ):
        return {
            "code": "xcode_signing",
            "title": "One-Time Apple ID Signing Needed in Xcode",
            "steps": [
                "Click 'Open in Xcode' below.",
                "Select WebDriverAgentRunner → Signing & Capabilities → choose your Apple ID Team.",
                "Change the Bundle Identifier if prompted (e.g. com.yourname.wda), then click Retry Install here.",
            ],
        }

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
                # If stuck waiting on a manual pairing/cert prompt, restart cleanly on retry
                log_file = self._log_path(udid)
                tail_text = ""
                if os.path.exists(log_file):
                    try:
                        with open(log_file, "r", encoding="utf-8", errors="replace") as lf:
                            tail_text = "\n".join(lf.read().splitlines()[-40:])
                    except Exception:
                        pass
                if classify_wda_install_error(tail_text) is not None and "ServerURLHere->" not in tail_text:
                    existing.terminate()
                    try:
                        existing.wait(timeout=3)
                    except subprocess.TimeoutExpired:
                        existing.kill()
                else:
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
                    tail_lines = f.read().splitlines()[-220:]
            except Exception:
                pass
        tail_text = "\n".join(tail_lines)
        server_url = extract_wda_server_url_from_log(log_file)

        with self._lock:
            proc = self._processes.get(udid)
            is_alive = proc is not None and proc.poll() is None
            exit_code = proc.poll() if proc is not None else None

        last_error = ""
        for line in reversed(tail_lines):
            low = line.lower()
            if (
                "developer app certificate is not trusted" in low
                or "developer mode" in low
                or "device is locked" in low
                or "requires a development team" in low
                or "code signature" in low
                or "finished with error:" in low
                or "failed to launch" in low
                or "error:" in low
                or "** test failed **" in low
            ):
                last_error = line.strip()
                break

        action_required = classify_wda_install_error(tail_text)
        low_tail = tail_text.lower()

        if is_alive:
            if server_url or "ServerURLHere->" in tail_text:
                status = "running"
                phase = "running"
            elif action_required:
                status = "starting"
                phase = "action_required"
            elif "testing started" in low_tail or "installing" in low_tail or "test case" in low_tail:
                status = "starting"
                phase = "installing"
            else:
                status = "starting"
                phase = "building"
        elif action_required and os.path.exists(log_file):
            status = "error"
            phase = "action_required"
        elif exit_code is not None and exit_code != 0:
            status = "error"
            phase = "error"
        elif last_error and os.path.exists(log_file):
            status = "error"
            phase = "error"
        else:
            status = "stopped"
            phase = "idle"

        clean_tail = [ln.strip() for ln in tail_lines if ln.strip()][-10:]
        return {
            "udid": udid,
            "status": status,
            "phase": phase,
            "pid": proc.pid if proc else None,
            "exit_code": exit_code,
            "last_error": last_error,
            "action_required": action_required,
            "server_url": server_url or "",
            "log_tail": clean_tail,
            "log_file": log_file if os.path.exists(log_file) else "",
        }
