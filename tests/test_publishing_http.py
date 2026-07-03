"""发布客户端真实 HTTP 适配器测试

验证点:
1. 缺失凭证 → fail-closed 抛 ConfigurationError
2. build_real_publisher 返回正确的真实发布器类型(Douyin/TikTok/YouTube)
3. upload 构造正确请求(POST /upload, Bearer, body 含 video_path/metadata)
4. schedule 构造正确请求(POST /schedule, body 含 video_id/scheduled_time)
5. 响应解析(映射到 {success, video_id, error})
6. 重试: 失败两次后成功
7. query 认证方式(scheduled_time 通过 URL 参数传 key)
"""
from __future__ import annotations

import pytest

from app.overseas.http_client import APIRequestError, ConfigurationError
from app.publishing import DouyinPublisher, TikTokPublisher, YouTubePublisher
from app.publishing_http import HTTPPlatformClient, build_real_publisher


class FakeTransport:
    def __init__(self, responses=None, fail_times=0, fail_retryable=True):
        self.responses = list(responses or [{"success": True, "video_id": "v1"}])
        self.fail_times = fail_times
        self.fail_retryable = fail_retryable
        self.calls = []
        self._attempt = 0

    async def request(self, method, url, *, headers=None, params=None, json=None):
        self.calls.append({
            "method": method, "url": url,
            "headers": headers or {}, "params": params, "json": json,
        })
        self._attempt += 1
        if self._attempt <= self.fail_times:
            raise APIRequestError(
                f"fake fail #{self._attempt}", retryable=self.fail_retryable
            )
        return self.responses.pop(0)


def test_missing_creds_raises():
    with pytest.raises(ConfigurationError):
        build_real_publisher("douyin", {"api_key": ""}, transport=FakeTransport())


def test_build_real_publisher_returns_correct_type():
    p = build_real_publisher("tiktok", {"api_key": "k", "base_url": "https://x"}, transport=FakeTransport())
    assert isinstance(p, TikTokPublisher)
    p2 = build_real_publisher("youtube_shorts", {"api_key": "k", "base_url": "https://x"}, transport=FakeTransport())
    assert isinstance(p2, YouTubePublisher)
    p3 = build_real_publisher("douyin", {"api_key": "k", "base_url": "https://x"}, transport=FakeTransport())
    assert isinstance(p3, DouyinPublisher)


def test_upload_request_shape():
    t = FakeTransport(responses=[{"success": True, "video_id": "VID123"}])
    c = HTTPPlatformClient({"api_key": "k", "base_url": "https://pub.example"}, transport=t)
    res = c.upload("/tmp/v.mp4", {"title": "AI cat", "file_size": 1024})
    assert res["success"] is True
    assert res["video_id"] == "VID123"
    call = t.calls[0]
    assert call["method"] == "POST"
    assert call["url"] == "https://pub.example/upload"
    assert call["headers"]["Authorization"] == "Bearer k"
    assert call["json"]["video_path"] == "/tmp/v.mp4"
    assert call["json"]["metadata"]["title"] == "AI cat"


def test_schedule_request_shape():
    t = FakeTransport()
    c = HTTPPlatformClient({"api_key": "k", "base_url": "https://pub.example"}, transport=t)
    res = c.schedule("VID123", "2026-07-10T09:00:00")
    assert res["success"] is True
    call = t.calls[0]
    assert call["url"] == "https://pub.example/schedule"
    assert call["json"]["video_id"] == "VID123"
    assert call["json"]["scheduled_time"] == "2026-07-10T09:00:00"


def test_response_parsing_failure_mapped():
    t = FakeTransport(responses=[{"success": False, "error": "quota"}])
    c = HTTPPlatformClient({"api_key": "k", "base_url": "https://pub.example"}, transport=t)
    res = c.upload("/tmp/v.mp4", {})
    assert res["success"] is False
    assert res["error"] == "quota"


def test_retry_then_success():
    sleeps = []

    async def async_sleep(d):
        sleeps.append(d)

    t = FakeTransport(responses=[{"success": True, "video_id": "v9"}], fail_times=2)
    c = HTTPPlatformClient(
        {"api_key": "k", "base_url": "https://pub.example"},
        transport=t, async_sleep=async_sleep,
    )
    res = c.upload("/tmp/v.mp4", {})
    assert res["video_id"] == "v9"
    assert len(t.calls) == 3
    assert len(sleeps) == 2


def test_query_auth_scheme():
    t = FakeTransport()
    c = HTTPPlatformClient(
        {"api_key": "k", "base_url": "https://pub.example", "auth_scheme": "query", "auth_param": "key"},
        transport=t,
    )
    c.upload("/tmp/v.mp4", {})
    call = t.calls[0]
    assert call["params"]["key"] == "k"
    assert call["headers"].get("Authorization") is None
