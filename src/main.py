from typing import Optional
import logging
import os
import sys
import time
import typer
import uvicorn
import yaml
from rich.console import Console
from rich.markup import escape
from rich.panel import Panel
from rich.table import Table

app = typer.Typer(help="Social iOS Automation Suite (TikTok & Instagram) - MacBook Controller")
console = Console()
logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")


@app.command()
def doctor(
    config_file: str = typer.Option("config/default_config.yaml", help="Path to config file")
):
    """
    Runs comprehensive diagnostics: Xcode, USB devices, WDA status, and Vision OCR.
    """
    console.print(Panel.fit("[bold cyan]TikTok iOS Automation - System Diagnostics[/bold cyan]"))

    table = Table(title="Diagnostic Checks")
    table.add_column("Component", style="cyan")
    table.add_column("Status", style="bold")
    table.add_column("Details", style="dim")

    # 1. Check Python & Platform
    table.add_row("Operating System", "✅ macOS", sys.platform)
    table.add_row("Python Runtime", "✅ Active", sys.version.split()[0])

    # 2. Check Xcode
    import shutil
    has_xcode = shutil.which("xcodebuild") is not None
    if has_xcode:
        table.add_row("Xcode CLI Tools", "✅ Installed", "/usr/bin/xcodebuild")
    else:
        table.add_row("Xcode CLI Tools", "❌ Missing", "Install via Xcode or xcode-select --install")

    # 3. Check Apple Vision OCR
    try:
        from src.vision.ocr import VisionOCR
        ocr = VisionOCR()
        if ocr._has_vision:
            table.add_row("Apple Vision OCR", "✅ Native Active", "Hardware-accelerated Apple Vision")
        else:
            table.add_row("Apple Vision OCR", "⚠️ Fallback", "Running without native Vision")
    except Exception as e:
        table.add_row("Apple Vision OCR", "❌ Error", str(e))

    # 4. Check All Connected iOS Devices & WDA
    try:
        with open(config_file, "r") as f:
            cfg = yaml.safe_load(f)
        from src.bridge.device_discovery import DeviceDiscovery
        from src.bridge.device_manager import DeviceManager

        discovered = DeviceDiscovery().discover_devices(probe_wda=True)
        if discovered:
            for idx, dev in enumerate(discovered, start=1):
                udid = dev.get("udid", "")
                name = dev.get("name", "iPhone")
                model = dev.get("model", "")
                tunnel_ip = dev.get("tunnel_ip", "")
                conn_label = "USB" if dev.get("attached_physically") else "Remote/Paired"
                table.add_row(
                    f"iOS Device #{idx} ({name})",
                    f"✅ {conn_label}" if dev.get("connected") else "⚠️ Not Connected",
                    f"{udid} ({model})" if model else udid,
                )
                if dev.get("wda_alive"):
                    sz = dev.get("screen_size") or {}
                    sz_str = f"{sz.get('width')}x{sz.get('height')} pt" if sz else "Ready"
                    table.add_row(
                        f"WDA #{idx} ({udid[:12]}...)",
                        "✅ Online & Ready",
                        f"{escape(str(dev.get('wda_url') or ''))} ({sz_str})",
                    )
                else:
                    hint = f"Tunnel [{tunnel_ip}]" if tunnel_ip else "Run WDA + ./scripts/start_tunnel.sh --all"
                    table.add_row(
                        f"WDA #{idx} ({udid[:12]}...)",
                        "❌ Offline",
                        escape(hint),
                    )
        else:
            mgr = DeviceManager(wda_url=cfg.get("device", {}).get("wda_url", "http://localhost:8100"))
            status = mgr.check_connection()
            usb_count = status.get("usb_devices_count", 0)
            if usb_count > 0:
                dev_str = ", ".join([d.get("udid", "")[:12] + "..." for d in status.get("usb_devices", [])])
                table.add_row("USB iPhone Connection", f"✅ Found {usb_count} Device(s)", dev_str)
            else:
                table.add_row("USB iPhone Connection", "⚠️ No Devices Detected", "Plug in iPhone and unlock")

            if status.get("wda_alive"):
                sz = status.get("screen_size", {})
                table.add_row("WebDriverAgent (WDA)", "✅ Online & Ready", f"Port 8100 ({sz.get('width')}x{sz.get('height')} pt)")
            else:
                table.add_row("WebDriverAgent (WDA)", "❌ Offline (Port 8100)", "Run ./scripts/start_tunnel.sh")
    except Exception as e:
        table.add_row("Device Bridge", "❌ Error", str(e))

    console.print(table)


def get_app():
    from src.web.app import create_app
    return create_app()


@app.command()
def serve(
    host: str = typer.Option("127.0.0.1", help="Host interface to bind"),
    port: int = typer.Option(8000, help="Port to listen on"),
    config_file: str = typer.Option("config/default_config.yaml", help="Path to config file"),
    reload: bool = typer.Option(False, "--reload", "-r", help="Enable auto-reload on code changes"),
):
    """
    Starts the FastAPI server and WebSocket backend for the React Web Dashboard.
    """
    console.print(f"[bold green]Starting TikTok Automation Server on http://{host}:{port}[/bold green]")
    if reload:
        uvicorn.run("src.main:get_app", host=host, port=port, reload=True, factory=True, log_level="info")
    else:
        from src.web.app import create_app
        web_app = create_app(config_path=config_file)
        uvicorn.run(web_app, host=host, port=port, log_level="info")


@app.command()
def test_touch(
    config_file: str = typer.Option("config/default_config.yaml", help="Path to config file"),
    platform: str = typer.Option("tiktok", "--platform", "-p", help="Target platform (tiktok, instagram, youtube, or threads)"),
):
    """
    Tests biometric Bézier curve gestures and double-tap like on the connected iPhone.
    """
    console.print("[cyan]Connecting to device for touch test...[/cyan]")
    with open(config_file, "r") as f:
        cfg = yaml.safe_load(f)

    from src.bridge.wda_client import WDAClient
    from src.physics.gesture import BiometricGestureEngine

    client = WDAClient(base_url=cfg.get("device", {}).get("wda_url", "http://localhost:8100"))
    if not client.is_alive():
        console.print("[bold red]❌ WebDriverAgent is not reachable on localhost:8100[/bold red]")
        console.print("Ensure your iPhone is connected and ./scripts/start_tunnel.sh is running.")
        raise typer.Exit(1)

    w, h = client.get_window_size()
    console.print(f"Screen size: {w}x{h} pt (platform={platform})")
    engine = BiometricGestureEngine(client=client, screen_width=w, screen_height=h, platform=platform)

    console.print("Executing biometric upward swipe (Bézier arc)...")
    engine.swipe_next_video()
    time.sleep(2)

    console.print("Executing authentic double-tap like...")
    engine.double_tap_like()
    console.print("[bold green]✅ Touch test completed successfully![/bold green]")


@app.command()
def warm(
    duration: int = typer.Option(15, help="Session duration in minutes"),
    config_file: str = typer.Option("config/default_config.yaml", help="Path to config file"),
    device: Optional[str] = typer.Option(None, "--device", "-d", help="Target device UDID"),
    account: Optional[str] = typer.Option(None, "--account", "-a", help="Target @handle on device"),
    platform: Optional[str] = typer.Option(None, "--platform", "-p", help="Target platform (tiktok, instagram, youtube, or threads)"),
):
    """
    Runs a headless TikTok or Instagram warming session directly from the terminal.
    """
    with open(config_file, "r") as f:
        cfg = yaml.safe_load(f)

    from src.bridge.device_manager import DeviceManager
    from src.engine.account_switcher import AccountSwitcher
    from src.engine.fleet_manager import deep_merge
    from src.engine.session_runner import SessionRunner
    from src.platforms.base import normalize_platform
    from src.platforms.registry import get_driver
    from src.storage.session_db import SessionDatabase

    db = SessionDatabase()
    wda_url = cfg.get("device", {}).get("wda_url", "http://localhost:8100")
    device_id = device or "default"
    if device:
        dev_rec = db.get_device(device)
        if dev_rec and dev_rec.get("wda_url"):
            wda_url = dev_rec["wda_url"]

    mgr = DeviceManager(wda_url=wda_url, udid=device)
    account_id = "default"
    account_handle = (account or "").strip().lstrip("@")
    resolved_platform = normalize_platform(platform) if platform else "tiktok"
    acct_overrides = {}
    acct_seed_profile_id = ""
    if account_handle:
        for acct in db.get_accounts(device_id):
            if acct.get("handle", "").lower() == account_handle.lower():
                account_id = acct["account_id"]
                if not platform:
                    resolved_platform = normalize_platform(acct.get("platform"))
                acct_overrides = acct.get("config_overrides") or {}
                acct_seed_profile_id = str(acct.get("seed_profile_id") or "").strip()
                break

    driver = get_driver(resolved_platform)
    if driver.profile.default_config_overrides:
        cfg = deep_merge(cfg, driver.profile.default_config_overrides)
    plat_yaml = (cfg.get("platforms") or {}).get(resolved_platform)
    if isinstance(plat_yaml, dict):
        for section in ("safety", "probabilities", "follow", "warming", "dwell_time", "niche", "scheduler"):
            if isinstance(plat_yaml.get(section), dict):
                cfg = deep_merge(cfg, {section: plat_yaml[section]})
    if acct_overrides:
        cfg = deep_merge(cfg, acct_overrides)
    if acct_seed_profile_id:
        sp = db.get_seed_profile(acct_seed_profile_id)
        if sp is not None:
            cfg.setdefault("niche", {})
            cfg["niche"]["seed_terms"] = list(sp.get("seed_terms") or [])
    cfg.setdefault("device", {})
    cfg["device"]["platform"] = resolved_platform
    if resolved_platform != "tiktok" and cfg["device"].get("bundle_id") in (None, "", "com.zhiliaoapp.musically"):
        cfg["device"]["bundle_id"] = driver.profile.bundle_id

    runner = SessionRunner(
        config=cfg,
        device_manager=mgr,
        db=db,
        device_id=device_id,
        account_id=account_id,
        account_handle=account_handle,
        platform=resolved_platform,
    )

    if account_handle:
        console.print(f"[cyan]Switching {driver.profile.display_name} account to @{account_handle}...[/cyan]")
        switcher = AccountSwitcher(
            device_manager=mgr,
            gesture=runner.gesture,
            ocr=runner.ocr,
            detector=runner.detector,
            ensure_app_open_fn=runner.ensure_app_open,
            recover_to_feed_fn=runner.recover_to_feed,
            platform=resolved_platform,
        )
        ok, msg = switcher.switch_to_account(account_handle)
        if not ok:
            console.print(f"[bold red]❌ Account switch failed: {msg}[/bold red]")
            raise typer.Exit(1)
        console.print(f"[green]✅ {msg}[/green]")

    console.print(
        f"[bold green]Starting {duration}-minute headless {driver.profile.display_name} "
        f"warming session ({device_id})...[/bold green]"
    )
    runner.start(duration_minutes=duration, account_id=account_id, account_handle=account_handle)

    try:
        while runner.stats.state == "RUNNING":
            s = runner.stats
            console.print(
                f"[dim]{s.duration_seconds}s[/dim] | "
                f"Videos: [bold cyan]{s.videos_watched}[/bold cyan] | "
                f"Likes: [bold red]{s.likes_count}[/bold red] | "
                f"Action: [yellow]{s.current_action}[/yellow]"
            )
            time.sleep(2)
    except KeyboardInterrupt:
        console.print("\n[yellow]Stopping session...[/yellow]")
        runner.stop()

    console.print("[bold green]Session completed.[/bold green]")


@app.command()
def test_screen(
    config_file: str = typer.Option("config/default_config.yaml", help="Path to config file"),
    recover: bool = typer.Option(False, "--recover", "-r", help="Automatically attempt recovery to feed"),
    platform: str = typer.Option("tiktok", "--platform", "-p", help="Target platform (tiktok, instagram, youtube, or threads)"),
):
    """
    Analyzes the current iPhone screen: detects interface type (feed, likes list, comments,
    more_sheet, shop, sound, camera, live, profile, search, wrong tab, popup, homescreen) and tests recovery.
    """
    with open(config_file, "r") as f:
        cfg = yaml.safe_load(f)

    from src.bridge.device_manager import DeviceManager
    from src.platforms.base import normalize_platform
    from src.vision.detector import create_screen_detector
    from src.vision.ocr import VisionOCR

    target_platform = normalize_platform(platform)
    console.print(Panel.fit(f"[bold cyan]Screen Interface Analysis & Diagnostics ({target_platform})[/bold cyan]"))
    mgr = DeviceManager(wda_url=cfg.get("device", {}).get("wda_url", "http://localhost:8100"))
    screen = mgr.get_screen()
    if not screen:
        console.print("[bold red]❌ Could not capture screen from device. Ensure WDA is running.[/bold red]")
        raise typer.Exit(1)

    ocr = VisionOCR()
    detector = create_screen_detector(target_platform, ocr)

    state, markers = detector.detect_screen_state(screen)
    metrics = detector.extract_sidebar_metrics(screen)

    table = Table(title="Screen Detection Result")
    table.add_column("Property", style="cyan")
    table.add_column("Value", style="bold")

    table.add_row("Platform", target_platform)
    table.add_row("Detected State", f"[bold green]{state}[/bold green]" if state == "feed" else f"[bold yellow]{state}[/bold yellow]")
    table.add_row("Matched Markers", ", ".join(markers) if markers else "[dim]None[/dim]")
    table.add_row("Sidebar Metrics", str(metrics) if metrics else "[dim]None detected[/dim]")
    console.print(table)

    if state == "feed":
        console.print("[bold green]✅ Screen is already on clean feed.[/bold green]")
        return

    if recover:
        console.print(f"[yellow]Executing return-to-feed recovery from state '{state}'...[/yellow]")
        from src.engine.session_runner import SessionRunner
        runner = SessionRunner(config=cfg, device_manager=mgr, platform=target_platform)
        ok, final_state = runner.recover_to_feed(max_attempts=3)
        if ok:
            console.print(f"[bold green]✅ Successfully recovered to feed (state='{final_state}')![/bold green]")
        else:
            console.print(f"[bold red]❌ Recovery failed: remaining state is '{final_state}'[/bold red]")


@app.command()
def recover_now(
    config_file: str = typer.Option("config/default_config.yaml", help="Path to config file"),
    platform: str = typer.Option("tiktok", "--platform", "-p", help="Target platform (tiktok, instagram, youtube, or threads)"),
):
    """
    Executes immediate recovery from any screen/interface back to the clean TikTok FYP or Instagram Reels feed.
    """
    test_screen(config_file=config_file, recover=True, platform=platform)


@app.command()
def test_live_recovery(
    config_file: str = typer.Option("config/default_config.yaml", help="Path to config file"),
):
    """
    Runs automated on-phone test: opens all key TikTok interfaces (comments, keyboard,
    share sheet, profile, search, camera, tabs, sound) and verifies recovery to FYP.
    """
    from tests.test_live_phone_recovery import LivePhoneRecoveryTester
    tester = LivePhoneRecoveryTester(config_path=config_file)
    if not tester.check_prerequisites():
        raise typer.Exit(1)
    tester.run_all_interface_tests()


@app.command()
def failures(
    limit: int = typer.Option(20, help="Number of recent failure reports to display"),
    unresolved: bool = typer.Option(False, "--unresolved", "-u", help="Show only unresolved failures"),
    category: Optional[str] = typer.Option(None, "--category", "-c", help="Filter by category"),
    show: Optional[str] = typer.Option(None, "--show", "-s", help="Display full diagnostic report for a failure ID"),
):
    """
    Lists captured failure screenshots and diagnostic reports, or prints a specific report.
    """
    from src.safety.failure_reporter import render_markdown_report
    from src.storage.session_db import SessionDatabase

    db = SessionDatabase()
    if show:
        report = db.get_failure_report_by_id(show)
        if not report:
            console.print(f"[bold red]Failure report '{escape(show)}' not found.[/bold red]")
            raise typer.Exit(1)
        md_path = report.get("report_md_path") or ""
        if md_path and os.path.isfile(md_path):
            with open(md_path, "r", encoding="utf-8") as f:
                console.print(f.read())
        else:
            console.print(render_markdown_report(report))
        return

    items = db.get_failure_reports(
        limit=limit,
        category=category,
        resolved=False if unresolved else None,
    )
    if not items:
        console.print("[green]No matching failure reports found.[/green]")
        return

    table = Table(title=f"Failure Reports ({len(items)})")
    table.add_column("ID", style="cyan", no_wrap=True)
    table.add_column("Time", style="dim")
    table.add_column("Severity", style="bold")
    table.add_column("Category", style="yellow")
    table.add_column("Platform")
    table.add_column("State")
    table.add_column("Summary")
    table.add_column("Shot", justify="center")
    table.add_column("Status")

    for r in items:
        sev = str(r.get("severity", "error")).upper()
        sev_cell = f"[red]{sev}[/red]" if sev == "CRITICAL" else (f"[yellow]{sev}[/yellow]" if sev == "WARNING" else sev)
        status_cell = "[green]Resolved[/green]" if r.get("resolved") else "[red]Open[/red]"
        shot_cell = "✅" if (r.get("has_annotated_screenshot") or r.get("has_screenshot")) else "—"
        table.add_row(
            str(r.get("failure_id", "")),
            str(r.get("timestamp", ""))[:19].replace("T", " "),
            sev_cell,
            str(r.get("category", "")),
            str(r.get("platform", "")),
            str(r.get("detected_state") or "—"),
            str(r.get("summary") or "")[:60],
            shot_cell,
            status_cell,
        )
    console.print(table)


if __name__ == "__main__":
    app()
