from ..base import PLATFORM_INSTAGRAM, PlatformCoords, PlatformProfile

INSTAGRAM_DEFAULT_OVERRIDES = {
    "safety": {
        "max_daily_videos": 120,
        "max_daily_likes": 25,
        "max_daily_favorites": 12,
        "max_daily_follows": 10,
    },
    "probabilities": {
        "like_base_min": 0.04,
        "like_base_max": 0.12,
        "like_base": 0.08,
        "like_niche_min": 0.28,
        "like_niche_max": 0.45,
        "like_niche": 0.35,
        "favorite_base_min": 0.01,
        "favorite_base_max": 0.03,
        "favorite_base": 0.02,
        "favorite_niche_min": 0.10,
        "favorite_niche_max": 0.18,
        "favorite_niche": 0.14,
    },
    "follow": {
        "follows_per_session_min": 1,
        "follows_per_session_max": 2,
    },
}

INSTAGRAM_COORDS = PlatformCoords(
    heart_x_range=(0.900, 0.945),
    heart_y_range=(0.482, 0.505),
    comments_x_range=(0.900, 0.945),
    comments_y_range=(0.560, 0.582),
    bookmark_x_range=(0.900, 0.945),
    bookmark_y_range=(0.802, 0.822),
    more_x_range=(0.900, 0.945),
    more_y_range=(0.802, 0.822),
    home_tab=(0.10, 0.935),
    explore_tab=(0.70, 0.935),
    reels_tab=(0.30, 0.935),
    profile_tab=(0.90, 0.935),
    author_handle_x_range=(0.18, 0.36),
    author_handle_y_range=(0.815, 0.840),
    profile_first_video_x_range=(0.14, 0.22),
    profile_first_video_y_range=(0.62, 0.70),
    follow_btn_x_range=(0.20, 0.34),
    follow_btn_y_range=(0.35, 0.39),
    comment_backdrop_x_range=(0.40, 0.60),
    comment_backdrop_y_range=(0.12, 0.19),
    comment_close_x_range=(0.90, 0.95),
    comment_close_y_range=(0.32, 0.36),
    back_chevron_x_range=(0.056, 0.075),
    back_chevron_y_range=(0.070, 0.084),
)

INSTAGRAM_PROFILE = PlatformProfile(
    platform_id=PLATFORM_INSTAGRAM,
    display_name="Instagram",
    feed_label="Reels",
    bundle_id="com.burbn.instagram",
    save_via_more_sheet=True,
    swipe_left_opens_profile=False,
    search_from_bottom_bar=True,
    follow_button_color="blue",
    coords=INSTAGRAM_COORDS,
    default_config_overrides=INSTAGRAM_DEFAULT_OVERRIDES,
)
