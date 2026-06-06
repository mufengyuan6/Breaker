"""海外市场配置测试"""
from __future__ import annotations

import pytest

from app.overseas.market_config import MarketConfig, Market, OverseasPlatformConfig


def _cfg() -> dict:
    return {
        "tiktok": {
            "enabled": True,
            "language": "en",
            "timezone": "America/New_York",
            "max_daily_posts": 4,
            "content_duration_range": {"min_seconds": 15, "max_seconds": 60},
            "ai_label_required": True,
            "markets": [
                {"name": "us", "timezone": "America/New_York", "language": "en",
                 "golden_hours": [18, 21]},
                {"name": "sea", "timezone": "Asia/Singapore", "language": "en",
                 "golden_hours": [12, 20]},
            ],
        },
        "youtube_shorts": {
            "enabled": False,
            "language": "en",
            "timezone": "UTC",
            "max_daily_posts": 3,
            "content_duration_range": {"min_seconds": 15, "max_seconds": 60},
            "ai_label_required": True,
            "markets": [
                {"name": "us", "timezone": "America/Los_Angeles", "language": "en",
                 "golden_hours": [17, 22]},
            ],
        },
    }


def test_loads_platforms_and_enabled_flag():
    mc = MarketConfig(config=_cfg())
    assert set(mc.platforms()) == {"tiktok", "youtube_shorts"}
    assert mc.enabled_platforms() == ["tiktok"]  # youtube_shorts enabled=False


def test_get_platform_returns_config():
    mc = MarketConfig(config=_cfg())
    p = mc.get_platform("tiktok")
    assert isinstance(p, OverseasPlatformConfig)
    assert p.max_daily_posts == 4
    assert p.ai_label_required is True


def test_get_market_returns_submarket():
    mc = MarketConfig(config=_cfg())
    m = mc.get_market("tiktok", "sea")
    assert isinstance(m, Market)
    assert m.timezone == "Asia/Singapore"
    assert m.language == "en"


def test_get_market_missing_returns_none():
    mc = MarketConfig(config=_cfg())
    assert mc.get_market("tiktok", "nope") is None


def test_golden_hours_prefers_market_then_platform_fallback():
    mc = MarketConfig(config=_cfg())
    assert mc.golden_hours("tiktok", "sea") == [12, 20]
    # platform-level fallback (first market) when market not given and no platform-level
    assert mc.golden_hours("tiktok") == [18, 21]


def test_language_and_timezone_resolution():
    mc = MarketConfig(config=_cfg())
    assert mc.language("tiktok", "sea") == "en"
    assert mc.timezone("tiktok", "sea") == "Asia/Singapore"
    assert mc.timezone("unknown_platform") == "UTC"
    assert mc.language("unknown_platform") == "en"


def test_content_duration_range_and_daily_posts():
    mc = MarketConfig(config=_cfg())
    assert mc.content_duration_range("tiktok") == {"min_seconds": 15, "max_seconds": 60}
    assert mc.max_daily_posts("tiktok") == 4
    assert mc.max_daily_posts("unknown") == 3  # default
    assert mc.ai_label_required("tiktok") is True


def test_get_platform_missing_returns_none():
    mc = MarketConfig(config=_cfg())
    assert mc.get_platform("does_not_exist") is None


def test_empty_config_safe():
    mc = MarketConfig(config={})
    assert mc.platforms() == []
    assert mc.enabled_platforms() == []
    assert mc.content_duration_range("x") == {"min_seconds": 15, "max_seconds": 60}
