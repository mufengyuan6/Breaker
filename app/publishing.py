"""Publishing — 多平台发布客户端

设计决策:
- 实现 PublishingClient 协议（ScheduleAgent 已定义）
- 平台适配层（抖音/小红书/TikTok/YouTube）通过注入 api_client
- MockPublishingClient 仅用于测试，生产环境换成真实平台 SDK
- publish 返回 dict {success, platform, scheduled_time, error}
- 支持海外平台 region 参数（TikTok/YouTube 按区域路由到对应 API）
"""
from __future__ import annotations

import logging
from typing import Optional, Protocol

logger = logging.getLogger(__name__)


class PlatformAPI(Protocol):
    """平台 API 协议（真实 SDK 薄包装）"""
    def upload(self, video_path: str, metadata: dict) -> dict: ...
    def schedule(self, video_id: str, scheduled_time: str) -> dict: ...


class DouyinPublisher:
    """抖音发布客户端"""
    platform = "douyin"

    def __init__(self, api_client: Optional[PlatformAPI] = None, config: Optional[dict] = None):
        self._client = api_client
        self._config = config or {}

    def publish(self, params: dict) -> dict:
        """发布到抖音（含排期）"""
        video_path = params.get("video_path", "")
        scheduled_time = params.get("scheduled_time", "")
        if self._client is None:
            logger.warning("DouyinPublisher: no api_client, returning mock success")
            return {"success": True, "platform": "douyin", "scheduled_time": scheduled_time}
        try:
            upload_res = self._client.upload(video_path, params.get("metadata", {}))
            if not upload_res.get("success", False):
                return {"success": False, "error": upload_res.get("error", "upload failed")}
            video_id = upload_res.get("video_id", "")
            schedule_res = self._client.schedule(video_id, scheduled_time)
            return {
                "success": schedule_res.get("success", True),
                "platform": "douyin",
                "scheduled_time": scheduled_time,
                "video_id": video_id,
            }
        except Exception as e:
            logger.error("DouyinPublisher failed: %s", e)
            return {"success": False, "error": str(e)}

    def can_publish(self, params: dict) -> bool:
        """前置检查（文件大小、时长等，可选）"""
        max_size = self._config.get("max_file_size", 100 * 1024 * 1024)
        max_duration = self._config.get("max_duration", 60)
        # params 含 video_metadata 子结构时可校验
        metadata = params.get("metadata", {})
        if metadata.get("file_size", 0) > max_size:
            return False
        if metadata.get("duration", 0) > max_duration:
            return False
        return True


class XiaohongshuPublisher:
    """小红书发布客户端"""
    platform = "xiaohongshu"

    def __init__(self, api_client: Optional[PlatformAPI] = None, config: Optional[dict] = None):
        self._client = api_client
        self._config = config or {}

    def publish(self, params: dict) -> dict:
        """发布到小红书"""
        video_path = params.get("video_path", "")
        scheduled_time = params.get("scheduled_time", "")
        if self._client is None:
            logger.warning("XiaohongshuPublisher: no api_client, returning mock")
            return {"success": True, "platform": "xiaohongshu", "scheduled_time": scheduled_time}
        try:
            upload_res = self._client.upload(video_path, params.get("metadata", {}))
            if not upload_res.get("success", False):
                return {"success": False, "error": upload_res.get("error", "upload failed")}
            video_id = upload_res.get("video_id", "")
            schedule_res = self._client.schedule(video_id, scheduled_time)
            return {
                "success": schedule_res.get("success", True),
                "platform": "xiaohongshu",
                "scheduled_time": scheduled_time,
                "video_id": video_id,
            }
        except Exception as e:
            logger.error("XiaohongshuPublisher failed: %s", e)
            return {"success": False, "error": str(e)}

    def can_publish(self, params: dict) -> bool:
        """小红书上限较抖音严格"""
        max_size = self._config.get("max_file_size", 50 * 1024 * 1024)
        max_duration = self._config.get("max_duration", 60)
        metadata = params.get("metadata", {})
        if metadata.get("file_size", 0) > max_size:
            return False
        if metadata.get("duration", 0) > max_duration:
            return False
        return True


class TikTokPublisher:
    """TikTok 海外发布客户端（支持区域路由）"""
    platform = "tiktok"

    def __init__(self, api_client: Optional[PlatformAPI] = None, config: Optional[dict] = None):
        self._client = api_client
        self._config = config or {}

    def publish(self, params: dict) -> dict:
        """发布到 TikTok（含区域参数）"""
        video_path = params.get("video_path", "")
        scheduled_time = params.get("scheduled_time", "")
        region = params.get("region", "us")
        if self._client is None:
            logger.warning("TikTokPublisher: no api_client, returning mock")
            return {"success": True, "platform": "tiktok", "scheduled_time": scheduled_time, "region": region}
        try:
            # 海外 API 需要传递 region/language 元数据
            metadata = params.get("metadata", {})
            metadata["region"] = region
            upload_res = self._client.upload(video_path, metadata)
            if not upload_res.get("success", False):
                return {"success": False, "error": upload_res.get("error", "upload failed")}
            video_id = upload_res.get("video_id", "")
            schedule_res = self._client.schedule(video_id, scheduled_time)
            return {
                "success": schedule_res.get("success", True),
                "platform": "tiktok",
                "scheduled_time": scheduled_time,
                "region": region,
                "video_id": video_id,
            }
        except Exception as e:
            logger.error("TikTokPublisher failed: %s", e)
            return {"success": False, "error": str(e)}

    def can_publish(self, params: dict) -> bool:
        """TikTok 区域合规前置检查（AI 标识等）"""
        region = params.get("region", "us")
        ai_required = self._config.get("ai_label_required_regions", ["us", "eu"])
        has_ai_label = params.get("metadata", {}).get("has_ai_label", False)
        if region in ai_required and not has_ai_label:
            logger.warning("TikTok region %s requires AI label", region)
            return False
        return True


class YouTubePublisher:
    """YouTube Shorts 海外发布客户端"""
    platform = "youtube_shorts"

    def __init__(self, api_client: Optional[PlatformAPI] = None, config: Optional[dict] = None):
        self._client = api_client
        self._config = config or {}

    def publish(self, params: dict) -> dict:
        """发布到 YouTube Shorts"""
        video_path = params.get("video_path", "")
        scheduled_time = params.get("scheduled_time", "")
        region = params.get("region", "us")
        if self._client is None:
            logger.warning("YouTubePublisher: no api_client, returning mock")
            return {"success": True, "platform": "youtube_shorts", "scheduled_time": scheduled_time, "region": region}
        try:
            metadata = params.get("metadata", {})
            metadata["region"] = region
            upload_res = self._client.upload(video_path, metadata)
            if not upload_res.get("success", False):
                return {"success": False, "error": upload_res.get("error", "upload failed")}
            video_id = upload_res.get("video_id", "")
            schedule_res = self._client.schedule(video_id, scheduled_time)
            return {
                "success": schedule_res.get("success", True),
                "platform": "youtube_shorts",
                "scheduled_time": scheduled_time,
                "region": region,
                "video_id": video_id,
            }
        except Exception as e:
            logger.error("YouTubePublisher failed: %s", e)
            return {"success": False, "error": str(e)}

    def can_publish(self, params: dict) -> bool:
        """YouTube Shorts 前置检查"""
        region = params.get("region", "us")
        ai_required = self._config.get("ai_label_required_regions", ["us", "eu"])
        has_ai_label = params.get("metadata", {}).get("has_ai_label", False)
        if region in ai_required and not has_ai_label:
            logger.warning("YouTube region %s requires AI label", region)
            return False
        return True


# ─── 发布器工厂 ───────────────────────────────────

def get_publisher(platform: str, api_client=None, config=None):
    """根据平台名返回对应发布器"""
    mapping = {
        "douyin": DouyinPublisher,
        "xiaohongshu": XiaohongshuPublisher,
        "tiktok": TikTokPublisher,
        "youtube_shorts": YouTubePublisher,
    }
    cls = mapping.get(platform)
    if cls is None:
        logger.warning("Unknown platform '%s', falling back to douyin", platform)
        cls = DouyinPublisher
    return cls(api_client=api_client, config=config)