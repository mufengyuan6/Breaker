"""PublishingClient 真实发布 API（小红书/抖音开放平台）

v6 升级 6：发布层真实化 — 替代 MockPublishingClient。

设计决策（与海外采集适配器同一哲学）:
- fail-closed: 凭证(app_key/app_secret)或 base_url 缺失 → 抛 ConfigurationError,
  绝不静默返回 mock 成功.
- 传输层复用 app.overseas 的 HTTPTransport / UrllibTransport / APIRequestError,
  零重复造轮子; 重试复用 request_with_retry (429/5xx 指数退避 + Retry-After).
- 内容格式转换: content_type=video (视频上传+排期) / image_text (图文笔记).
- publish(params) 同步入口满足 ScheduleAgent 的 PublishingClient Protocol;
  apublish(params) 异步入口供事件循环内直接调用.
- 返回结构: {success, platform, video_id|note_id, scheduled_time, error}.
"""
from __future__ import annotations

import asyncio
import logging
from typing import Optional

from app.overseas.http_client import (
    APIRequestError,
    ConfigurationError,
    HTTPTransport,
    UrllibTransport,
)
from app.overseas.retry import request_with_retry

logger = logging.getLogger(__name__)


# ─────────────────────────────────────────────
# 开放平台 API 客户端基类
# ─────────────────────────────────────────────

class BaseOpenAPIClient:
    """小红书/抖音开放平台客户端基类

    子类声明 DEFAULT_ENDPOINTS; 凭证校验、请求构造、业务码检查统一在此.
    """

    DEFAULT_ENDPOINTS: dict = {}

    def __init__(
        self,
        config: dict,
        transport: Optional[HTTPTransport] = None,
        retry_sleep=None,
    ):
        self._config = config or {}
        self.app_key = self._config.get("app_key")
        self.app_secret = self._config.get("app_secret")
        self.base_url = (self._config.get("base_url") or "").rstrip("/")

        if not self.app_key or not self.app_secret:
            raise ConfigurationError(
                f"{self.__class__.__name__}: 缺失 app_key/app_secret, "
                f"无法接入真实 API (fail-closed, 不返回 mock 成功)"
            )
        if not self.base_url:
            raise ConfigurationError(
                f"{self.__class__.__name__}: 缺失 base_url, 无法接入真实 API"
            )

        self.transport = transport or UrllibTransport(
            timeout=self._config.get("timeout", 10.0)
        )
        self.max_retries = int(self._config.get("max_retries", 3))
        self.backoff_base = float(self._config.get("backoff_base", 0.5))
        self._retry_sleep = retry_sleep

        endpoints = self.DEFAULT_ENDPOINTS.copy()
        endpoints.update(self._config.get("endpoints", {}) or {})
        self.endpoints = endpoints

    async def _request(self, endpoint: str, json_body: Optional[dict] = None) -> dict:
        """POST JSON 到平台端点（统一重试）"""
        path = self.endpoints.get(endpoint)
        if not path:
            raise ConfigurationError(f"endpoint '{endpoint}' 未配置")
        url = self.base_url + "/" + path.lstrip("/")
        headers = {
            "X-App-Key": self.app_key,
            "X-App-Secret": self.app_secret,
        }
        return await request_with_retry(
            lambda: self.transport.request(
                "POST", url, headers=headers, json=json_body
            ),
            max_retries=self.max_retries,
            backoff_base=self.backoff_base,
            sleep=self._retry_sleep,
        )

    @staticmethod
    def _ok(resp: dict) -> bool:
        """平台业务码检查: code==0 视为成功"""
        return resp.get("code") == 0

    @staticmethod
    def _err(resp: dict) -> str:
        return str(resp.get("message") or resp.get("msg") or "unknown platform error")


# ─────────────────────────────────────────────
# 抖音开放平台客户端
# ─────────────────────────────────────────────

class DouyinOpenAPIClient(BaseOpenAPIClient):
    """抖音开放平台（视频上传/排期/图文发布）"""

    DEFAULT_ENDPOINTS = {
        "upload": "/video/upload/",
        "schedule": "/video/schedule/",
        "image_text": "/note/publish/",
    }

    async def publish_content(self, params: dict, content_type: str) -> dict:
        """按内容类型发布: video → 上传+排期; image_text → 图文"""
        if content_type == "image_text":
            return await self._publish_image_text(params)

        # 默认 video 路径
        resp = await self._request("upload", json_body={
            "video_path": params.get("video_path", ""),
            "metadata": params.get("metadata", {}),
        })
        if not self._ok(resp):
            return {"success": False, "error": self._err(resp)}

        data = resp.get("data") or {}
        video_id = data.get("video_id", "")
        scheduled_time = params.get("scheduled_time", "")
        if scheduled_time:
            sched = await self._request("schedule", json_body={
                "video_id": video_id,
                "scheduled_time": scheduled_time,
            })
            if not self._ok(sched):
                return {"success": False, "error": self._err(sched)}

        return {
            "success": True,
            "platform": "douyin",
            "video_id": video_id,
            "scheduled_time": scheduled_time,
        }

    async def _publish_image_text(self, params: dict) -> dict:
        resp = await self._request("image_text", json_body={
            "images": params.get("images", []),
            "title": params.get("title", ""),
            "metadata": params.get("metadata", {}),
        })
        if not self._ok(resp):
            return {"success": False, "error": self._err(resp)}
        data = resp.get("data") or {}
        return {
            "success": True,
            "platform": "douyin",
            "note_id": data.get("note_id", data.get("item_id", "")),
        }


# ─────────────────────────────────────────────
# 小红书开放平台客户端
# ─────────────────────────────────────────────

class XiaohongshuOpenAPIClient(BaseOpenAPIClient):
    """小红书开放平台（图文笔记发布）"""

    DEFAULT_ENDPOINTS = {
        "image_text": "/note/publish/",
    }

    async def publish_content(self, params: dict, content_type: str) -> dict:
        """小红书以图文笔记为主; video 走笔记携带视频字段"""
        resp = await self._request("image_text", json_body={
            "images": params.get("images", []),
            "title": params.get("title", ""),
            "video_path": params.get("video_path", ""),
            "metadata": params.get("metadata", {}),
        })
        if not self._ok(resp):
            return {"success": False, "error": self._err(resp)}
        data = resp.get("data") or {}
        return {
            "success": True,
            "platform": "xiaohongshu",
            "note_id": data.get("note_id", data.get("item_id", "")),
        }


# ─────────────────────────────────────────────
# RealPublishingClient — 调度层发布客户端
# ─────────────────────────────────────────────

class RealPublishingClient:
    """真实发布客户端（实现 ScheduleAgent 的 PublishingClient Protocol）

    用法:
        client = RealPublishingClient({
            "platforms": {
                "douyin": {"app_key": "...", "app_secret": "...", "base_url": "..."},
                "xiaohongshu": {"app_key": "...", "app_secret": "...", "base_url": "..."},
            }
        })
        result = client.publish({
            "platform": "douyin",
            "content_type": "video",
            "video_path": "/data/out/x.mp4",
            "scheduled_time": "2026-08-01T10:00:00",
            "metadata": {"title": "..."},
        })
    """

    def __init__(
        self,
        config: dict,
        transport: Optional[HTTPTransport] = None,
        retry_sleep=None,
    ):
        self._config = config or {}
        self._platforms = self._config.get("platforms", {})
        if not self._platforms:
            raise ConfigurationError(
                "RealPublishingClient: 未配置任何平台凭证 (fail-closed)"
            )
        self._transport = transport
        self._retry_sleep = retry_sleep
        self._clients: dict = {}

    # ── 同步入口（满足 PublishingClient Protocol）──

    def publish(self, params: dict) -> dict:
        """同步发布入口（ScheduleAgent 调用链为同步）"""
        return asyncio.run(self.apublish(params))

    # ── 异步入口 ──

    async def apublish(self, params: dict) -> dict:
        """异步发布入口（事件循环内直接调用）"""
        platform = params.get("platform", "")
        client = self._get_client(platform)
        if client is None:
            return {
                "success": False,
                "error": f"unsupported platform: {platform}",
            }
        content_type = params.get("content_type", "video")
        try:
            return await client.publish_content(params, content_type)
        except APIRequestError as e:
            logger.error("Publish failed (%s): %s", platform, e)
            return {"success": False, "error": str(e)}
        except Exception as e:  # noqa: BLE001 — 发布失败必须落 error 返回
            logger.error("Publish unexpected error (%s): %s", platform, e)
            return {"success": False, "error": str(e)}

    # ── 内部 ──

    def _get_client(self, platform: str):
        """惰性构造平台客户端; 未知平台返回 None"""
        if platform in self._clients:
            return self._clients[platform]
        pcfg = self._platforms.get(platform)
        if not pcfg:
            return None
        if platform == "douyin":
            self._clients[platform] = DouyinOpenAPIClient(
                pcfg, transport=self._transport, retry_sleep=self._retry_sleep
            )
        elif platform == "xiaohongshu":
            self._clients[platform] = XiaohongshuOpenAPIClient(
                pcfg, transport=self._transport, retry_sleep=self._retry_sleep
            )
        else:
            return None
        return self._clients[platform]
