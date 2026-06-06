"""TikTok / YouTube 海外采集器测试（注入 Mock 异步 client）"""
from __future__ import annotations

import pytest

from app.overseas.collector_tiktok import TikTokCollector
from app.overseas.collector_youtube import YouTubeShortsCollector


class MockTikTokClient:
    def __init__(self, data=None):
        self._data = data or {}
        self.calls = []

    async def get_hot_topics(self, region, category, limit):
        self.calls.append(("hot_topics", region, category, limit))
        return self._data.get("hot_topics", [
            {"title": "cats", "heat": 92, "trend": "rising", "category": "pets",
             "play_count": 1000, "video_count": 50},
        ])

    async def get_keyword_data(self, keyword, region):
        self.calls.append(("keyword", keyword, region))
        return {"search_volume": 5000, "competition": "medium", "trend": "rising",
                "related_keywords": ["a", "b"], "confidence": 0.9}

    async def get_account_data(self, account_id):
        self.calls.append(("account", account_id))
        return {"followers": 10000, "avg_plays": 2000, "engagement_rate": 0.05,
                "recent_videos": [{"title": "v1"}]}

    async def get_region_trend(self, region, days):
        self.calls.append(("trend", region, days))
        return {"daily_trend": [{"date": "2026-01-01", "heat_index": 80}]}


class MockYouTubeClient:
    def __init__(self, data=None):
        self._data = data or {}
        self.calls = []

    async def get_hot_topics(self, region, category, limit):
        self.calls.append(("hot_topics", region, category, limit))
        return [{"title": "diy", "heat": 70, "trend": "stable", "category": "howto",
                 "view_count": 800, "video_count": 20}]

    async def get_keyword_data(self, keyword, region):
        self.calls.append(("keyword", keyword, region))
        return {"search_volume": 3000, "competition": "low", "trend": "stable",
                "related_keywords": ["x"], "confidence": 0.85}

    async def get_account_data(self, account_id):
        self.calls.append(("account", account_id))
        return {"subscribers": 5000, "avg_views": 1500, "engagement_rate": 0.04,
                "recent_videos": [{"title": "s1"}]}

    async def get_shorts_trend(self, region, days):
        self.calls.append(("shorts_trend", region, days))
        return {"daily_trend": [{"date": "2026-01-01", "heat_index": 60}]}


# ─── TikTok ─────────────────────────────────────

@pytest.mark.asyncio
async def test_tiktok_hot_topics_normalized():
    c = TikTokCollector(api_client=MockTikTokClient(), config={"default_region": "us"})
    items = await c.collect_hot_topics(category="pets", limit=10, region="us")
    assert len(items) == 1
    it = items[0]
    assert it["name"] == "cats"
    assert it["heat_score"] == 92.0
    assert it["platform"] == "tiktok"
    assert it["region"] == "us"
    assert it["trend"] == "rising"


@pytest.mark.asyncio
async def test_tiktok_keyword_data_normalized():
    c = TikTokCollector(api_client=MockTikTokClient())
    d = await c.collect_keyword_data("cat", region="us")
    assert d["keyword"] == "cat"
    assert d["search_volume"] == 5000
    assert d["region"] == "us"
    assert d["confidence"] == 0.9


@pytest.mark.asyncio
async def test_tiktok_account_data_normalized():
    c = TikTokCollector(api_client=MockTikTokClient())
    d = await c.collect_account_data("acc1", region="us")
    assert d["account_id"] == "acc1"
    assert d["followers"] == 10000
    assert d["region"] == "us"


@pytest.mark.asyncio
async def test_tiktok_region_trend():
    c = TikTokCollector(api_client=MockTikTokClient())
    d = await c.collect_region_trend(region="us", days=30)
    assert d["region"] == "us"
    assert d["daily_trend"][0]["heat_index"] == 80


@pytest.mark.asyncio
async def test_tiktok_no_client_returns_empty():
    c = TikTokCollector(api_client=None)
    assert await c.collect_hot_topics() == []
    assert await c.collect_keyword_data("x") is None
    assert await c.collect_account_data("a") is None
    assert await c.collect_region_trend() is None


@pytest.mark.asyncio
async def test_tiktok_passes_region_to_client():
    client = MockTikTokClient()
    c = TikTokCollector(api_client=client, config={"default_region": "sea"})
    await c.collect_hot_topics(region="sea")
    assert client.calls[0] == ("hot_topics", "sea", "", 20)


# ─── YouTube ────────────────────────────────────

@pytest.mark.asyncio
async def test_youtube_hot_topics_normalized():
    c = YouTubeShortsCollector(api_client=MockYouTubeClient(), config={"default_region": "us"})
    items = await c.collect_hot_topics(category="howto", region="us")
    it = items[0]
    assert it["name"] == "diy"
    assert it["platform"] == "youtube_shorts"
    assert it["region"] == "us"


@pytest.mark.asyncio
async def test_youtube_account_uses_subscribers_field():
    c = YouTubeShortsCollector(api_client=MockYouTubeClient())
    d = await c.collect_account_data("ch1", region="us")
    assert d["followers"] == 5000  # mapped from subscribers
    assert d["avg_plays"] == 1500  # mapped from avg_views


@pytest.mark.asyncio
async def test_youtube_shorts_trend():
    c = YouTubeShortsCollector(api_client=MockYouTubeClient())
    d = await c.collect_shorts_trend(region="us", days=30)
    assert d["region"] == "us"
    assert d["daily_trend"][0]["heat_index"] == 60


@pytest.mark.asyncio
async def test_youtube_no_client_returns_empty():
    c = YouTubeShortsCollector(api_client=None)
    assert await c.collect_hot_topics() == []
    assert await c.collect_keyword_data("x") is None
    assert await c.collect_shorts_trend() is None
