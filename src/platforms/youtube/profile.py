from ..base import PLATFORM_YOUTUBE, PlatformCoords, PlatformProfile

YOUTUBE_DEFAULT_OVERRIDES = {
    "safety": {
        "max_daily_videos": 120,
        "max_daily_likes": 25,
        "max_daily_favorites": 0,
        "max_daily_follows": 10,
    },
    "probabilities": {
        "like_base_min": 0.04,
        "like_base_max": 0.12,
        "like_base": 0.08,
        "like_niche_min": 0.28,
        "like_niche_max": 0.45,
        "like_niche": 0.35,
        # Save disabled on YouTube initially
        "favorite_base_min": 0.0,
        "favorite_base_max": 0.0,
        "favorite_base": 0.0,
        "favorite_niche_min": 0.0,
        "favorite_niche_max": 0.0,
        "favorite_niche": 0.0,
    },
    "follow": {
        "follows_per_session_min": 1,
        "follows_per_session_max": 2,
        "watch_profile_videos": False,
    },
}

# Calibrated against live iPhone YouTube iOS (414x896 pt / 1242x2688 px, 4-tab floating pill bar)
YOUTUBE_COORDS = PlatformCoords(
    heart_x_range=(0.900, 0.942),
    heart_y_range=(0.514, 0.538),
    comments_x_range=(0.900, 0.942),
    comments_y_range=(0.580, 0.604),
    bookmark_x_range=(0.900, 0.942),
    bookmark_y_range=(0.648, 0.672),
    more_x_range=(0.910, 0.948),
    more_y_range=(0.066, 0.084),
    home_tab=(0.174, 0.949),
    explore_tab=(0.812, 0.075),
    reels_tab=(0.391, 0.949),
    profile_tab=(0.826, 0.949),
    author_handle_x_range=(0.14, 0.36),
    author_handle_y_range=(0.800, 0.855),
    profile_first_video_x_range=(0.15, 0.30),
    profile_first_video_y_range=(0.45, 0.55),
    follow_btn_x_range=(0.42, 0.58),
    follow_btn_y_range=(0.798, 0.855),
    comment_backdrop_x_range=(0.40, 0.60),
    comment_backdrop_y_range=(0.12, 0.22),
    comment_close_x_range=(0.91, 0.96),
    comment_close_y_range=(0.37, 0.40),
    back_chevron_x_range=(0.048, 0.075),
    back_chevron_y_range=(0.068, 0.084),
    search_icon_x_range=(0.795, 0.830),
    search_icon_y_range=(0.066, 0.084),
)

YOUTUBE_PROFILE = PlatformProfile(
    platform_id=PLATFORM_YOUTUBE,
    display_name="YouTube",
    feed_label="Shorts",
    bundle_id="com.google.ios.youtube",
    save_via_more_sheet=False,
    swipe_left_opens_profile=False,
    search_from_bottom_bar=False,
    follow_button_color="white",
    coords=YOUTUBE_COORDS,
    default_config_overrides=YOUTUBE_DEFAULT_OVERRIDES,
    save_action_label="Save",
    follow_action_label="Subscribe",
)
