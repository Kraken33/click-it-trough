#!/usr/bin/env python3
"""
Intelligent USB Port Forwarding Tunnel for WebDriverAgent (iOS 15 - 18+).
Supports single-device forwarding on 8100, targeting a specific UDID, or
forwarding all connected devices concurrently (`--all --base-port 8100`).
"""

import argparse
import asyncio
import json
import os
import socket
import subprocess
import sys
from typing import Dict, List, Optional, Tuple


def _is_physically_attached(dev: dict) -> bool:
    conn_state = dev.get("connectionState")
    if not isinstance(conn_state, dict):
        return False
    val = conn_state.get("value")
    if isinstance(val, dict):
        return bool(val.get("attachedPhysically", False))
    if isinstance(val, bool):
        return val
    return False


def get_pm3_bin() -> str:
    venv_dir = os.path.dirname(sys.executable)
    pm3_bin = os.path.join(venv_dir, "pymobiledevice3")
    if os.path.exists(pm3_bin):
        return pm3_bin
    return "pymobiledevice3"


def list_ios17_tunnel_devices() -> List[Tuple[str, str, str]]:
    """
    Queries pymobiledevice3 remote browse and returns list of
    (name, udid, tunnel_ip) tuples sorted with physically attached devices first.
    """
    pm3_bin = get_pm3_bin()
    results: List[Tuple[str, str, str]] = []
    try:
        res = subprocess.run(
            [pm3_bin, "remote", "browse"],
            capture_output=True,
            text=True,
            timeout=6,
        )
        if res.returncode != 0 or not res.stdout.strip():
            return results

        devices = json.loads(res.stdout)
        if not isinstance(devices, list):
            return results

        devices.sort(key=_is_physically_attached, reverse=True)
        for dev in devices:
            if not isinstance(dev, dict):
                continue
            tunnel_ip = dev.get("tunnelDeviceAddress")
            if tunnel_ip:
                name = str(dev.get("name") or "iPhone")
                udid = str(dev.get("udid") or "unknown")
                results.append((name, udid, str(tunnel_ip)))
    except Exception as e:
        print(f"DEBUG: Error browsing remote devices: {e}", file=sys.stderr)
    return results


def get_ios17_tunnel_ip(target_udid: Optional[str] = None) -> Optional[Tuple[str, str, str]]:
    """
    Queries pymobiledevice3 remote browse to find connected iOS 17+ devices
    and their active CoreDevice tunnel IPv6 address.
    Returns (name, udid, tunnel_ip) or None.
    """
    candidates = list_ios17_tunnel_devices()
    if target_udid:
        candidates = [c for c in candidates if c[1] == target_udid]

    for name, udid, tunnel_ip in candidates:
        try:
            s = socket.create_connection((tunnel_ip, 8100), timeout=1.5)
            s.close()
            return name, udid, tunnel_ip
        except Exception:
            continue

    return candidates[0] if candidates else None


async def pipe(reader: asyncio.StreamReader, writer: asyncio.StreamWriter):
    try:
        while not reader.at_eof():
            data = await reader.read(65536)
            if not data:
                break
            writer.write(data)
            await writer.drain()
    except Exception:
        pass
    finally:
        try:
            writer.close()
            await writer.wait_closed()
        except Exception:
            pass


async def handle_connection(
    client_reader: asyncio.StreamReader,
    client_writer: asyncio.StreamWriter,
    target_ip: str,
    target_port: int,
):
    try:
        target_reader, target_writer = await asyncio.open_connection(target_ip, target_port)
    except Exception:
        client_writer.close()
        return

    await asyncio.gather(
        pipe(client_reader, target_writer),
        pipe(target_reader, client_writer),
        return_exceptions=True,
    )


def free_port(port: int):
    """If port is held by an older start_tunnel.py process, terminate it gracefully."""
    import time

    try:
        res = subprocess.run(["lsof", "-ti", f":{port}"], capture_output=True, text=True)
        pids = [p.strip() for p in res.stdout.split() if p.strip()]
        current_pid = str(os.getpid())
        for pid in pids:
            if pid == current_pid:
                continue
            cmd_check = subprocess.run(["ps", "-p", pid, "-o", "command="], capture_output=True, text=True)
            if "start_tunnel" in cmd_check.stdout:
                print(f"🔄 Releasing port {port} from previous tunnel instance (PID {pid})...")
                try:
                    os.kill(int(pid), 15)
                except Exception:
                    pass
        if pids:
            time.sleep(0.5)
    except Exception:
        pass


async def run_forwarder(local_port: int, target_ip: str, target_port: int):
    try:
        server = await asyncio.start_server(
            lambda r, w: handle_connection(r, w, target_ip, target_port),
            "127.0.0.1",
            local_port,
            reuse_address=True,
        )
    except OSError as e:
        if e.errno == 48:
            print(f"⚠️ Port {local_port} is already in use by another process.")
            res = subprocess.run(["lsof", "-i", f":{local_port}"], capture_output=True, text=True)
            if res.stdout:
                print(res.stdout.strip())
            print(f"💡 The tunnel is already active! Check with: curl http://127.0.0.1:{local_port}/status")
            return
        raise

    print(f"✅ Tunnel active! Listening on http://127.0.0.1:{local_port} -> [{target_ip}]:{target_port}")
    async with server:
        await server.serve_forever()


async def run_multi_forwarder(mappings: List[Tuple[int, str, str, str]]):
    """Starts concurrent forwarders for multiple (local_port, name, udid, tunnel_ip) entries."""
    tasks = []
    print("\nActive Multi-Device Tunnels:")
    print("-" * 72)
    for local_port, name, udid, tunnel_ip in mappings:
        free_port(local_port)
        print(f"  {udid} | {name:<18} | http://127.0.0.1:{local_port} -> [{tunnel_ip}]:8100")
        tasks.append(asyncio.create_task(run_forwarder(local_port, tunnel_ip, 8100)))
    print("-" * 72)
    print("Press Ctrl+C to stop all tunnels.")
    await asyncio.gather(*tasks)


def main():
    parser = argparse.ArgumentParser(description="USB Port Forwarding Tunnel for WebDriverAgent")
    parser.add_argument("legacy_port", nargs="?", type=int, default=None, help="Positional port (default 8100)")
    parser.add_argument("--port", type=int, default=8100, help="Local port for single-device forward")
    parser.add_argument("--base-port", type=int, default=8100, help="Starting local port for --all")
    parser.add_argument("--udid", type=str, default=None, help="Target specific device UDID")
    parser.add_argument("--all", action="store_true", help="Forward all connected CoreDevice iPhones concurrently")
    args = parser.parse_args()

    if args.all:
        devices = list_ios17_tunnel_devices()
        if not devices:
            print("❌ No iOS 17/18+ CoreDevice tunnels found.")
            sys.exit(1)
        mappings: List[Tuple[int, str, str, str]] = []
        for idx, (name, udid, tunnel_ip) in enumerate(devices):
            mappings.append((args.base_port + idx, name, udid, tunnel_ip))
        try:
            asyncio.run(run_multi_forwarder(mappings))
        except KeyboardInterrupt:
            print("\n🔌 All tunnels stopped.")
        return

    local_port = args.legacy_port if args.legacy_port is not None else args.port
    free_port(local_port)
    print(f"🔍 Detecting connected iOS devices for WDA tunnel on port {local_port}...")

    tunnel_info = get_ios17_tunnel_ip(target_udid=args.udid)
    if tunnel_info:
        name, udid, tunnel_ip = tunnel_info
        print(f"📱 Found iOS 17/18+ Device: {name} (UDID: {udid})")
        print(f"🌐 CoreDevice Tunnel Address: [{tunnel_ip}]")
        print("Press Ctrl+C to stop the tunnel.")
        try:
            asyncio.run(run_forwarder(local_port, tunnel_ip, 8100))
        except KeyboardInterrupt:
            print("\n🔌 Tunnel stopped.")
        return

    print("⚠️ No CoreDevice tunnel found. Falling back to legacy usbmux forward...")
    pm3_bin = get_pm3_bin()
    cmd = [pm3_bin, "usbmux", "forward", str(local_port), "8100"]
    if args.udid:
        cmd.extend(["--udid", args.udid])
    try:
        subprocess.run(cmd)
    except KeyboardInterrupt:
        print("\n🔌 Tunnel stopped.")


if __name__ == "__main__":
    main()
