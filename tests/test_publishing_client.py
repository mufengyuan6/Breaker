"""PublishingClient 真实发布 API 单元测试

覆盖:
- fail-closed: 凭证缺失抛 ConfigurationError
- 视频发布（抖音开放平台）
- 图文发布（小红书笔记）
- 429 重试后成功
- 4xx 立即失败不重试
"""
import pytest

from app.overseas.http_client import (
    APIRequestError, ConfigurationError, HTTPTransport,
)
from app.services.real_publishing_client import (
    DouyinOpenAPIClient, RealPublishingClient, XiaohongshuOpenAPIClient,
)


# ── Fake Transport ─────────────────────────────────

class FakeTransport:
    """可编程 fake transport：按脚本返回响应或抛错"""

    def __init__(self, script=None):
        self.script = script or []
        self.calls = []

    async def request(self, method, url, *, headers=None, params=None, json=None):
        self.calls.append({"method": method, "url": url, "json": json})
        if not self.script:
            return {"code": 0, "data": {"item_id": "fake-123"}}
        step = self.script.pop(0)
        if isinstance(step, Exception):
            raise step
        return step


def _douyin_config(**over):
    cfg = {
        "app_key": "dk_app_key",
        "app_secret": "dk_secret",
        "base_url": "https://open.douyin.com",
        "platform": "douyin",
    }
    cfg.update(over)
    return cfg


def _xhs_config(**over):
    cfg = {
        "app_key": "xhs_app_key",
        "app_secret": "xhs_secret",
        "base_url": "https://edith.xiaohongshu.com",
        "platform": "xiaohongshu",
    }
    cfg.update(over)
    return cfg


# ── fail-closed ────────────────────────────────────

class TestFailClosed:
    def test_missing_app_key_raises(self):
        """缺 app_key → ConfigurationError（fail-closed）"""
        with pytest.raises(ConfigurationError):
            DouyinOpenAPIClient({"app_secret": "x", "base_url": "http://x"})

    def test_missing_base_url_raises(self):
        """缺 base_url → ConfigurationError"""
        with pytest.raises(ConfigurationError):
            DouyinOpenAPIClient({"app_key": "x", "app_secret": "y"})

    def test_real_client_without_creds_raises(self):
        """RealPublishingClient 无平台凭证 → ConfigurationError"""
        with pytest.raises(ConfigurationError):
            RealPublishingClient({"platforms": {}})


# ── 视频发布 ──────────────────────────────────────

class TestVideoPublish:
    def test_douyin_video_publish_success(self):
        """抖音视频发布成功 → success + video_id"""
        transport = FakeTransport([
            {"code": 0, "data": {"video_id": "vid-1"}},
            {"code": 0, "data": {"item_id": "item-1"}},
        ])
        client = RealPublishingClient(
            {"platforms": {"douyin": _douyin_config()}},
            transport=transport,
        )
        result = client.publish({
            "platform": "douyin",
            "content_type": "video",
            "video_path": "/tmp/v.mp4",
            "scheduled_time": "2026-08-01T10:00:00",
            "metadata": {"title": "测试视频"},
        })
        assert result["success"] is True
        assert result["platform"] == "douyin"
        assert result["video_id"] == "vid-1"
        # 调用了两个端点：上传 + 排期
        assert len(transport.calls) == 2

    def test_xhs_image_text_publish_success(self):
        """小红书图文发布成功 → success + note_id"""
        transport = FakeTransport([
            {"code": 0, "data": {"note_id": "note-1"}},
        ])
        client = RealPublishingClient(
            {"platforms": {"xiaohongshu": _xhs_config()}},
            transport=transport,
        )
        result = client.publish({
            "platform": "xiaohongshu",
            "content_type": "image_text",
            "images": ["/tmp/a.png", "/tmp/b.png"],
            "title": "图文标题",
            "metadata": {"tags": ["宠物"]},
        })
        assert result["success"] is True
        assert result["note_id"] == "note-1"
        assert result["platform"] == "xiaohongshu"

    def test_upload_returns_error(self):
        """上传失败 → success=False 带 error"""
        transport = FakeTransport([
            {"code": 10001, "data": None, "message": "视频无效"},
        ])
        client = RealPublishingClient(
            {"platforms": {"douyin": _douyin_config()}},
            transport=transport,
        )
        result = client.publish({
            "platform": "douyin", "content_type": "video",
            "video_path": "/tmp/v.mp4", "metadata": {},
        })
        assert result["success"] is False
        assert "error" in result

    def test_unknown_platform_returns_error(self):
        """未知平台 → success=False"""
        transport = FakeTransport()
        client = RealPublishingClient(
            {"platforms": {"douyin": _douyin_config()}},
            transport=transport,
        )
        result = client.publish({
            "platform": "weibo", "content_type": "video",
            "video_path": "/tmp/v.mp4", "metadata": {},
        })
        assert result["success"] is False
        assert "platform" in result["error"]


# ── 重试 / 错误处理 ───────────────────────────────

class TestRetry:
    @pytest.mark.asyncio
    async def test_429_retry_then_success(self):
        """429 限流 → 重试后成功"""
        transport = FakeTransport([
            APIRequestError("HTTP 429", retryable=True),
            {"code": 0, "data": {"video_id": "vid-1"}},
        ])
        client = RealPublishingClient(
            {"platforms": {"douyin": _douyin_config()}},
            transport=transport,
            retry_sleep=lambda _: _noop_sleep(),
        )
        result = await client.apublish({
            "platform": "douyin", "content_type": "video",
            "video_path": "/tmp/v.mp4", "metadata": {},
        })
        assert result["success"] is True
        assert result["video_id"] == "vid-1"
        assert len(transport.calls) == 2  # 1 次失败 + 1 次成功

    @pytest.mark.asyncio
    async def test_4xx_no_retry(self):
        """4xx 业务错误 → 立即失败不重试"""
        transport = FakeTransport([
            APIRequestError("HTTP 400 invalid", retryable=False),
        ])
        client = RealPublishingClient(
            {"platforms": {"douyin": _douyin_config()}},
            transport=transport,
            retry_sleep=lambda _: _noop_sleep(),
        )
        result = await client.apublish({
            "platform": "douyin", "content_type": "video",
            "video_path": "/tmp/v.mp4", "metadata": {},
        })
        assert result["success"] is False
        assert len(transport.calls) == 1  # 未重试


async def _noop_sleep():
    return None


# ── 平台 API 客户端 ───────────────────────────────

class TestOpenAPIClients:
    def test_douyin_client_endpoints(self):
        client = DouyinOpenAPIClient(_douyin_config())
        assert client.endpoints["upload"] == "/video/upload/"
        assert client.endpoints["schedule"] == "/video/schedule/"
        assert client.endpoints["image_text"] == "/note/publish/"

    def test_xhs_client_endpoints(self):
        client = XiaohongshuOpenAPIClient(_xhs_config())
        assert client.endpoints["image_text"] == "/note/publish/"
