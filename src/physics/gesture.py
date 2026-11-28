import math
import random
import time
from typing import Any, Dict, List, Optional, Tuple
import numpy as np

from ..bridge.wda_client import WDAClient, normalize_portrait_size
from ..platforms.base import normalize_platform
from ..platforms.registry import resolve_platform_coords


class BiometricGestureEngine:
    """
    Simulates authentic human touch biomechanics on mobile touchscreens.
    Generates cubic Bézier curved trajectories, non-linear velocity profiles,
    and micro-tremor coordinate jitter to defeat anti-bot telemetry.
    """

    def __init__(
        self,
        client: WDAClient,
        screen_width: int = 393,
        screen_height: int = 852,
        handedness: str = "right",
        curve_deviation_px: float = 24.0,
        jitter_intensity_px: float = 2.0,
        platform: str = "tiktok",
        platform_coords: Optional[Dict[str, Any]] = None,
    ):
        self.client = client
        pw, ph = normalize_portrait_size(screen_width, screen_height)
        self.screen_width = pw
        self.screen_height = ph
        self.handedness = handedness.lower()
        self.curve_deviation_px = curve_deviation_px
        self.jitter_intensity_px = jitter_intensity_px
        self.platform = normalize_platform(platform)
        self.coords = resolve_platform_coords(self.platform, platform_coords)

    def set_screen_size(self, width: int, height: int) -> Tuple[int, int]:
        """Updates screen dimensions while enforcing portrait orientation (width <= height)."""
        pw, ph = normalize_portrait_size(width, height)
        self.screen_width = pw
        self.screen_height = ph
        return pw, ph

    def set_platform(
        self, platform: str, platform_coords: Optional[Dict[str, Any]] = None
    ) -> None:
        """Switches active platform coordinate geometry."""
        self.platform = normalize_platform(platform)
        self.coords = resolve_platform_coords(self.platform, platform_coords)

    def _generate_bezier_curve(
        self,
        p0: Tuple[float, float],
        p1: Tuple[float, float],
        p2: Tuple[float, float],
        p3: Tuple[float, float],
        steps: int = 25,
    ) -> List[Tuple[float, float]]:
        """
        Computes 2D points along a cubic Bézier curve:
        B(t) = (1-t)³P₀ + 3(1-t)²tP₁ + 3(1-t)t²P₂ + t³P₃
        """
        t = np.linspace(0.0, 1.0, steps)
        # Compute coordinates
        x = (
            (1 - t) ** 3 * p0[0]
            + 3 * (1 - t) ** 2 * t * p1[0]
            + 3 * (1 - t) * t ** 2 * p2[0]
            + t ** 3 * p3[0]
        )
        y = (
            (1 - t) ** 3 * p0[1]
            + 3 * (1 - t) ** 2 * t * p1[1]
            + 3 * (1 - t) * t ** 2 * p2[1]
            + t ** 3 * p3[1]
        )

        # Inject subtle human micro-tremor jitter (except endpoints)
        noise_x = np.random.normal(0, self.jitter_intensity_px, steps)
        noise_y = np.random.normal(0, self.jitter_intensity_px, steps)
        noise_x[0] = noise_x[-1] = 0.0
        noise_y[0] = noise_y[-1] = 0.0

        x_jittered = x + noise_x
        y_jittered = y + noise_y

        points = [(float(px), float(py)) for px, py in zip(x_jittered, y_jittered)]
        return points

    def _compute_velocity_durations(self, steps: int, total_duration_ms: int) -> List[int]:
        """
        Calculates non-linear time step durations using ease-in-out curve.
        Human touch accelerates quickly, reaches max speed in the middle, and decelerates gently.
        """
        # Generate ease-out / bell curve distribution of speeds
        t = np.linspace(0, np.pi, steps - 1)
        # Weights higher in the middle means faster movement -> smaller duration per step
        weights = 1.0 / (np.sin(t) + 0.4)
        normalized_weights = weights / np.sum(weights)
        durations = [max(4, int(w * total_duration_ms)) for w in normalized_weights]

        # Ensure sum matches total_duration_ms
        diff = total_duration_ms - sum(durations)
        durations[len(durations) // 2] += diff
        return durations

    def swipe_next_video(
        self,
        duration_ms: Optional[int] = None,
        handedness: Optional[str] = None,
        velocity: Optional[float] = None,
    ) -> bool:
        """
        Performs an organic upward swipe to transition to the next video,
        or a smooth controlled scroll drag when platform == 'threads'.
        """
        hand = (handedness or self.handedness).lower()
        w, h = self.screen_width, self.screen_height

        # Safe horizontal corridor:
        # Avoids center carousel dots (35%-65% width) and sidebar icons (86%-100% width)
        if hand == "left":
            start_x = w * random.uniform(0.24, 0.32)
            end_x = start_x + random.uniform(6, 14)
        else:
            # Right-hand safe corridor: 68% to 76% width
            start_x = w * random.uniform(0.68, 0.76)
            end_x = start_x - random.uniform(6, 14)

        if self.platform == "threads":
            start_y = h * random.uniform(0.68, 0.76)
            end_y = h * random.uniform(0.24, 0.34)
            scroll_velocity = velocity or random.uniform(1150.0, 1500.0)
            if self.client.press_and_drag_with_velocity(
                start_x,
                start_y,
                end_x,
                end_y,
                velocity=scroll_velocity,
                press_duration=0.0,
                hold_duration=0.0,
            ):
                return True
            if self.client.drag_from_to(start_x, start_y, end_x, end_y, duration_sec=0.15):
                return True
            return self.client.swipe(direction="up", x=start_x, y=start_y, velocity=scroll_velocity)

        # Start position: Lower area (68% - 76%)
        start_y = h * random.uniform(0.68, 0.76)
        # End position: Upper screen (14% - 20%) - authoritatively crosses 50% snap threshold
        end_y = h * random.uniform(0.14, 0.20)

        fling_velocity = velocity or random.uniform(2800.0, 3500.0)

        # Execute native press & drag with fling velocity and ZERO hold duration
        success = self.client.press_and_drag_with_velocity(
            start_x,
            start_y,
            end_x,
            end_y,
            velocity=fling_velocity,
            press_duration=0.0,
            hold_duration=0.0,
        )
        if not success:
            return self.client.swipe(direction="up", x=start_x, y=start_y, velocity=fling_velocity)
        return True

    def swipe_previous_video(self, velocity: Optional[float] = None) -> bool:
        """Performs an organic downward swipe to return to the previous video (or gentle scroll up on Threads)."""
        w, h = self.screen_width, self.screen_height
        hand = self.handedness.lower()
        if hand == "left":
            start_x = w * random.uniform(0.24, 0.32)
            end_x = start_x - random.uniform(6, 14)
        else:
            start_x = w * random.uniform(0.68, 0.76)
            end_x = start_x + random.uniform(6, 14)

        if self.platform == "threads":
            start_y = h * random.uniform(0.28, 0.36)
            end_y = h * random.uniform(0.68, 0.76)
            scroll_velocity = velocity or random.uniform(1100.0, 1450.0)
            if self.client.press_and_drag_with_velocity(
                start_x,
                start_y,
                end_x,
                end_y,
                velocity=scroll_velocity,
                press_duration=0.0,
                hold_duration=0.0,
            ):
                return True
            if self.client.drag_from_to(start_x, start_y, end_x, end_y, duration_sec=0.15):
                return True
            return self.client.swipe(direction="down", x=start_x, y=start_y, velocity=scroll_velocity)

        start_y = h * random.uniform(0.16, 0.22)
        end_y = h * random.uniform(0.70, 0.76)
        fling_velocity = velocity or random.uniform(2800.0, 3500.0)

        success = self.client.press_and_drag_with_velocity(
            start_x,
            start_y,
            end_x,
            end_y,
            velocity=fling_velocity,
            press_duration=0.0,
            hold_duration=0.0,
        )
        if not success:
            return self.client.swipe(direction="down", x=start_x, y=start_y, velocity=fling_velocity)
        return True

    def reveal_bottom_bar(self) -> bool:
        """
        Gentle downward thumb drag to reveal auto-hiding top/bottom navigation bars (Threads)
        without triggering pull-to-refresh.
        """
        w, h = self.screen_width, self.screen_height
        hand = self.handedness.lower()
        x = w * (0.28 if hand == "left" else 0.72)
        start_y = h * 0.34
        end_y = h * 0.52
        if self.client.press_and_drag_with_velocity(
            x,
            start_y,
            x,
            end_y,
            velocity=950.0,
            press_duration=0.0,
            hold_duration=0.0,
        ):
            return True
        return self.client.drag_from_to(x, start_y, x, end_y, duration_sec=0.15)

    def micro_flick(self) -> bool:
        """Simulates an accidental small thumb twitch or partial scroll."""
        w, h = self.screen_width, self.screen_height
        hand = self.handedness.lower()
        base_x = w * 0.74 if hand != "left" else w * 0.28
        start_x = base_x + random.uniform(-15, 15)
        start_y = h * 0.58 + random.uniform(-20, 20)
        end_x = start_x + random.uniform(-8, 8)
        end_y = start_y - random.uniform(40, 75)

        return self.client.perform_w3c_actions([
            {
                "type": "pointer",
                "id": "finger1",
                "parameters": {"pointerType": "touch"},
                "actions": [
                    {"type": "pointerMove", "duration": 0, "x": int(start_x), "y": int(start_y)},
                    {"type": "pointerDown", "button": 0},
                    {"type": "pointerMove", "duration": 110, "x": int(end_x), "y": int(end_y)},
                    {"type": "pointerUp", "button": 0},
                ],
            }
        ])

    def double_tap_like(self) -> bool:
        """Double taps center-right of the video screen to send a like."""
        w, h = self.screen_width, self.screen_height
        # Target middle area of the video
        target_x = w * random.uniform(0.42, 0.58)
        target_y = h * random.uniform(0.42, 0.54)
        gap = random.randint(100, 150)
        return self.client.double_tap(target_x, target_y, gap_ms=gap)

    def tap_heart_icon(self) -> bool:
        """Taps the right-hand sidebar heart icon for the active platform."""
        w, h = self.screen_width, self.screen_height
        heart_x = w * random.uniform(*self.coords.heart_x_range)
        heart_y = h * random.uniform(*self.coords.heart_y_range)
        return self.client.tap(heart_x, heart_y, dwell_ms=random.randint(45, 75))

    def tap_bookmark_icon(self) -> bool:
        """Taps the right-hand sidebar bookmark / favorite icon (or More '...' on IG Reels)."""
        w, h = self.screen_width, self.screen_height
        bm_x = w * random.uniform(*self.coords.bookmark_x_range)
        bm_y = h * random.uniform(*self.coords.bookmark_y_range)
        return self.client.tap(bm_x, bm_y, dwell_ms=random.randint(45, 75))

    def tap_more_icon(self) -> bool:
        """Taps the right-hand sidebar '...' More options icon (used to open Save on Instagram Reels)."""
        w, h = self.screen_width, self.screen_height
        mx = w * random.uniform(*self.coords.more_x_range)
        my = h * random.uniform(*self.coords.more_y_range)
        return self.client.tap(mx, my, dwell_ms=random.randint(45, 75))

    def tap_comments_icon(self, x: Optional[float] = None, y: Optional[float] = None) -> bool:
        """Taps the right-hand sidebar comment icon to open the comments sheet."""
        w, h = self.screen_width, self.screen_height
        if x is not None and y is not None:
            if x > w or y > h:
                scale = max(2.0, round(max(x / w, y / h)))
                comm_x = (x / scale) + random.uniform(-2, 2)
                comm_y = (y / scale) + random.uniform(-2, 2)
            else:
                comm_x = x + random.uniform(-2, 2)
                comm_y = y + random.uniform(-2, 2)
        else:
            comm_x = w * random.uniform(*self.coords.comments_x_range)
            comm_y = h * random.uniform(*self.coords.comments_y_range)
        return self.client.tap(comm_x, comm_y, dwell_ms=random.randint(45, 75))

    def tap_home_tab(self) -> bool:
        """Taps the bottom-left Home tab."""
        w, h = self.screen_width, self.screen_height
        tx, ty = self.coords.home_tab
        return self.client.tap(w * (tx + random.uniform(-0.012, 0.012)), h * (ty + random.uniform(-0.006, 0.006)), dwell_ms=random.randint(45, 75))

    def tap_explore_tab(self) -> bool:
        """Taps the bottom-bar Search / Explore tab (Instagram)."""
        w, h = self.screen_width, self.screen_height
        tx, ty = self.coords.explore_tab
        return self.client.tap(w * (tx + random.uniform(-0.012, 0.012)), h * (ty + random.uniform(-0.006, 0.006)), dwell_ms=random.randint(45, 75))

    def tap_reels_tab(self) -> bool:
        """Taps the bottom-bar short-form feed tab (Instagram Reels / YouTube Shorts)."""
        w, h = self.screen_width, self.screen_height
        tx, ty = self.coords.reels_tab
        return self.client.tap(w * (tx + random.uniform(-0.012, 0.012)), h * (ty + random.uniform(-0.006, 0.006)), dwell_ms=random.randint(45, 75))

    def tap_shorts_tab(self) -> bool:
        """Alias for tap_reels_tab() targeting YouTube's bottom-bar Shorts tab."""
        return self.tap_reels_tab()

    def tap_search_icon(self) -> bool:
        """Taps the top-right Search magnifying glass icon (e.g. YouTube Shorts)."""
        w, h = self.screen_width, self.screen_height
        sx = w * random.uniform(*self.coords.search_icon_x_range)
        sy = h * random.uniform(*self.coords.search_icon_y_range)
        return self.client.tap(sx, sy, dwell_ms=random.randint(45, 75))

    def tap_profile_tab(self) -> bool:
        """Taps the bottom-right Profile tab."""
        w, h = self.screen_width, self.screen_height
        tx, ty = self.coords.profile_tab
        return self.client.tap(w * (tx + random.uniform(-0.012, 0.012)), h * (ty + random.uniform(-0.006, 0.006)), dwell_ms=random.randint(45, 75))

    def close_comments_drawer(self, use_x_button: bool = False) -> bool:
        """Closes the comment drawer via dimmed upper video backdrop or exact header 'X' button."""
        w, h = self.screen_width, self.screen_height
        if use_x_button:
            tap_x = w * random.uniform(*self.coords.comment_close_x_range)
            tap_y = h * random.uniform(*self.coords.comment_close_y_range)
            return self.client.tap(tap_x, tap_y, dwell_ms=random.randint(45, 75))
        tap_x = w * random.uniform(*self.coords.comment_backdrop_x_range)
        tap_y = h * random.uniform(*self.coords.comment_backdrop_y_range)
        return self.client.tap(tap_x, tap_y, dwell_ms=random.randint(45, 75))

    def swipe_down_dismiss_sheet(self) -> bool:
        """Pulls downward from near the top handle of a bottom sheet (comments/share) to dismiss it."""
        w, h = self.screen_width, self.screen_height
        start_x = w * random.uniform(0.42, 0.58)
        start_y = h * random.uniform(0.35, 0.40)
        end_y = h * random.uniform(0.84, 0.90)
        success = self.client.press_and_drag_with_velocity(
            start_x,
            start_y,
            start_x + random.uniform(-6, 6),
            end_y,
            velocity=random.uniform(2200.0, 2800.0),
            press_duration=0.02,
            hold_duration=0.0,
        )
        if not success:
            return self.client.swipe(direction="down", x=start_x, y=start_y, velocity=2400.0)
        return True

    def swipe_back_edge(self) -> bool:
        """Performs native iOS left-edge swipe-right gesture to pop profile / search views."""
        w, h = self.screen_width, self.screen_height
        start_x = max(4.0, w * 0.015)
        end_x = w * random.uniform(0.68, 0.78)
        y = h * random.uniform(0.44, 0.52)
        success = self.client.press_and_drag_with_velocity(
            start_x,
            y,
            end_x,
            y + random.uniform(-6, 6),
            velocity=random.uniform(2000.0, 2600.0),
            press_duration=0.01,
            hold_duration=0.0,
        )
        if not success:
            return self.client.swipe(direction="right", x=start_x, y=y, velocity=2200.0)
        return True

    def tap_author_avatar(self, x: Optional[float] = None, y: Optional[float] = None) -> bool:
        """Taps the creator's avatar on the right sidebar of the video feed to open their profile."""
        w, h = self.screen_width, self.screen_height
        if x is not None and y is not None:
            if x > w or y > h:
                scale = max(2.0, round(max(x / w, y / h)))
                target_x = (x / scale) + random.uniform(-2, 2)
                target_y = (y / scale) + random.uniform(-2, 2)
            else:
                target_x = x + random.uniform(-2, 2)
                target_y = y + random.uniform(-2, 2)
        else:
            # Avatar default on right action bar (~91.2-93.5% w, ~41.8-44.2% h)
            target_x = w * random.uniform(0.912, 0.935)
            target_y = h * random.uniform(0.418, 0.442)
        return self.client.tap(target_x, target_y, dwell_ms=random.randint(45, 75))

    def tap_author_handle(self, x: Optional[float] = None, y: Optional[float] = None) -> bool:
        """Taps the author's username (@handle) on the bottom-left of the video to open profile."""
        w, h = self.screen_width, self.screen_height
        if x is not None and y is not None:
            if x > w or y > h:
                scale = max(2.0, round(max(x / w, y / h)))
                target_x = (x / scale) + random.uniform(-4, 4)
                target_y = (y / scale) + random.uniform(-3, 3)
            else:
                target_x = x + random.uniform(-4, 4)
                target_y = y + random.uniform(-3, 3)
        else:
            target_x = w * random.uniform(*self.coords.author_handle_x_range)
            target_y = h * random.uniform(*self.coords.author_handle_y_range)
        return self.client.tap(target_x, target_y, dwell_ms=random.randint(45, 75))

    def swipe_to_profile(self) -> bool:
        """
        Swipes horizontally from right to left across the center video area to open the author profile.
        Starts well clear of the right sidebar buttons (starts at 72-77% w) to avoid touch conflict.
        """
        w, h = self.screen_width, self.screen_height
        start_x = w * random.uniform(0.72, 0.77)
        end_x = w * random.uniform(0.12, 0.18)
        y = h * random.uniform(0.40, 0.46)
        success = self.client.press_and_drag_with_velocity(
            start_x,
            y,
            end_x,
            y,
            velocity=random.uniform(2000.0, 2400.0),
            press_duration=0.02,
            hold_duration=0.0,
        )
        if not success:
            return self.client.swipe(
                direction="left",
                x=start_x,
                y=y,
                velocity=random.uniform(1800, 2200),
            )
        return True

    def tap_first_profile_video(self) -> bool:
        """Taps the first video thumbnail in the author profile's 3-column video grid."""
        w, h = self.screen_width, self.screen_height
        tile_x = w * random.uniform(*self.coords.profile_first_video_x_range)
        tile_y = h * random.uniform(*self.coords.profile_first_video_y_range)
        return self.client.tap(tile_x, tile_y, dwell_ms=random.randint(50, 80))

    def tap_follow_button(self, x: Optional[float] = None, y: Optional[float] = None) -> bool:
        """
        Taps the Follow button on the author's profile page.
        Accepts point coordinates or retina pixel coordinates (auto-scaled).
        """
        w, h = self.screen_width, self.screen_height
        if x is not None and y is not None:
            # If coordinates are in retina pixels (e.g. 2x or 3x image pixels), scale down to points
            if y > h * 0.48 or x > w:
                scale = max(2.0, round(max(x / w, y / h)))
                target_x = (x / scale) + random.uniform(-4, 4)
                target_y = (y / scale) + random.uniform(-3, 3)
            else:
                target_x = x + random.uniform(-4, 4)
                target_y = y + random.uniform(-3, 3)
        else:
            target_x = w * random.uniform(*self.coords.follow_btn_x_range)
            target_y = h * random.uniform(*self.coords.follow_btn_y_range)
        return self.client.tap(target_x, target_y, dwell_ms=random.randint(50, 85))

    def tap_at(self, x: float, y: float, dwell_ms: Optional[int] = None) -> bool:
        """Taps arbitrary screen coordinates (x, y) with natural slight jitter."""
        jitter_x = x + random.uniform(-2.0, 2.0)
        jitter_y = y + random.uniform(-2.0, 2.0)
        return self.client.tap(jitter_x, jitter_y, dwell_ms=dwell_ms or random.randint(45, 75))

    def tap_profile_back(self) -> bool:
        """Taps the top-left back chevron '<' on profile, search results, or video player."""
        w, h = self.screen_width, self.screen_height
        back_x = w * random.uniform(*self.coords.back_chevron_x_range)
        back_y = h * random.uniform(*self.coords.back_chevron_y_range)
        return self.client.tap(back_x, back_y, dwell_ms=random.randint(45, 75))


