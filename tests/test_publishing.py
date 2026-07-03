"""Publishing 多平台发布器测试"""
from __future__ import annotations

import pytest

from app.publishing import (
    DouyinPublisher,
    XiaohongshuPublisher,
    TikTokPublisher,
    YouTubePublisher,
    get_publisher,
)


class MockAPI:
    def __init__(self, fail_upload=False, fail_schedule=False):
        self.fail_upload = fail_upload
        self.fail_schedule = fail_schedule
        self.calls = []

    def upload(self, video_path, metadata):
        self.calls.append(("upload", video_path, metadata))
        if self.fail_upload:
            return {"success": False, "error": "upload error"}
        return {"success": True, "video_id": "VID123"}

    def schedule(self, video_id, scheduled_time):
        self.calls.append(("schedule", video_id, scheduled_time))
        if self.fail_schedule:
            return {"success": False, "error": "schedule error"}
        return {"success": True}


# ─── Douyin ───────────────────────────────────

def test_douyin_publish_success():
    api = MockAPI()
    pub = DouyinPublisher(api_client=api)
    res = pub.publish({
        "video_path": "/tmp/v.mp4",
        "scheduled_time": "2026-07-07T18:00",
        "metadata": {"title": "test"},
    })
    assert res["success"] is True
    assert res["platform"] == "douyin"
    assert res["video_id"] == "VID123"
    assert len(api.calls) == 2


def test_douyin_publish_upload_fail():
    api = MockAPI(fail_upload=True)
    pub = DouyinPublisher(api_client=api)
    res = pub.publish({"video_path": "/tmp/v.mp4", "scheduled_time": "2026-07-07T18:00"})
    assert res["success"] is False
    assert "upload error" in res["error"]


def test_douyin_no_client_returns_mock():
    pub = DouyinPublisher(api_client=None)
    res = pub.publish({"video_path": "/tmp/v.mp4", "scheduled_time": "2026-07-07T18:00"})
    assert res["success"] is True
    assert res["platform"] == "douyin"


def test_douyin_can_publish_size_and_duration():
    pub = DouyinPublisher(config={"max_file_size": 10 * 1024 * 1024, "max_duration": 30})
    ok = pub.can_publish({"metadata": {"file_size": 5 * 1024 * 1024, "duration": 20}})
    assert ok is True
    ok2 = pub.can_publish({"metadata": {"file_size": 20 * 1024 * 1024, "duration": 20}})
    assert ok2 is False
    ok3 = pub.can_publish({"metadata": {"file_size": 5 * 1024 * 1024, "duration": 40}})
    assert ok3 is False


# ─── Xiaohongshu ───────────────────────────────

def test_xiaohongshu_publish_success():
    api = MockAPI()
    pub = XiaohongshuPublisher(api_client=api)
    res = pub.publish({"video_path": "/tmp/v.mp4", "scheduled_time": "2026-07-07T20:00"})
    assert res["success"] is True
    assert res["platform"] == "xiaohongshu"


def test_xiaohongshu_can_publish_stricter_limits():
    pub = XiaohongshuPublisher(config={"max_file_size": 50 * 1024 * 1024, "max_duration": 60})
    ok = pub.can_publish({"metadata": {"file_size": 40 * 1024 * 1024, "duration": 60}})
    assert ok is True
    ok2 = pub.can_publish({"metadata": {"file_size": 80 * 1024 * 1024, "duration": 30}})
    assert ok2 is False


# ─── TikTok ────────────────────────────────────

def test_tiktok_publish_with_region():
    api = MockAPI()
    pub = TikTokPublisher(api_client=api)
    res = pub.publish({
        "video_path": "/tmp/v.mp4",
        "scheduled_time": "2026-07-07T18:00",
        "region": "us",
        "metadata": {"title": "us video"},
    })
    assert res["success"] is True
    assert res["platform"] == "tiktok"
    assert res["region"] == "us"
    # 检查 metadata 被注入 region
    assert api.calls[0][2].get("region") == "us"


def test_tiktok_can_publish_ai_label_required():
    pub = TikTokPublisher(config={"ai_label_required_regions": ["us", "eu"]})
    ok = pub.can_publish({"region": "us", "metadata": {"has_ai_label": True}})
    assert ok is True
    ok2 = pub.can_publish({"region": "us", "metadata": {"has_ai_label": False}})
    assert ok2 is False
    # 其他区域不强制
    ok3 = pub.can_publish({"region": "sea", "metadata": {"has_ai_label": False}})
    assert ok3 is True


# ─── YouTube ───────────────────────────────────

def test_youtube_publish_with_region():
    api = MockAPI()
    pub = YouTubePublisher(api_client=api)
    res = pub.publish({
        "video_path": "/tmp/v.mp4",
        "scheduled_time": "2026-07-07T17:00",
        "region": "eu",
        "metadata": {},
    })
    assert res["success"] is True
    assert res["platform"] == "youtube_shorts"
    assert res["region"] == "eu"


def test_youtube_can_publish_ai_label():
    pub = YouTubePublisher(config={"ai_label_required_regions": ["us", "eu"]})
    ok = pub.can_publish({"region": "eu", "metadata": {"has_ai_label": True}})
    assert ok is True
    ok2 = pub.can_publish({"region": "eu", "metadata": {"has_ai_label": False}})
    assert ok2 is False


# ─── 工厂 ─────────────────────────────────────

def test_get_publisher_known_platform():
    pub = get_publisher("douyin")
    assert isinstance(pub, DouyinPublisher)

    pub2 = get_publisher("tiktok")
    assert isinstance(pub2, TikTokPublisher)


def test_get_publisher_unknown_fallback():
    pub = get_publisher("unknown_platform")
    assert isinstance(pub, DouyinPublisher)  # fallback