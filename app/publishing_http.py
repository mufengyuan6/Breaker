"""发布客户端真实 HTTP 适配器

设计决策:
- 实现 publishing.PlatformAPI 协议(upload / schedule), 可直接注入现有
  DouyinPublisher / TikTokPublisher / YouTubePublisher 等(零改动).
- 复用 HTTPTransport 抽象(可注入 FakeTransport 测试; 真实 UrllibTransport 部署).
- fail-closed: 缺失 api_key / base_url 抛 ConfigurationError, 不返回 mock 成功.
- 同步包装: 发布器协议是同步的, 内部用事件循环跑异步传输(与翻译 Provider 同模式).
"""
from __future__ import annotations

import asyncio
import logging
from typing import Callable, Optional

from app.overseas.http_client import (
    APIRequestError,
    ConfigurationError,
    HTTPTransport,
    UrllibTransport,
)
from app.publishing import (
    DouyinPublisher,
    TikTokPublisher,
    YouTubePublisher,
    XiaohongshuPublisher,
)

logger = logging.getLogger(__name__)


class HTTPPlatformClient:
    """真实平台 API 客户端(实现 PlatformAPI 协议)"""

    def __init__(
        self,
        config: dict,
        transport: Optional[HTTPTransport] = None,
        async_sleep: Optional[Callable[[float], "Awaitable"]] = None,
        max_retries: int = 3,
        backoff_base: float = 0.5,
    ):
        cfg = config or {}
        self.api_key = cfg.get("api_key")
        self.base_url = (cfg.get("base_url") or "").rstrip("/")
        if not self.api_key or not self.base_url:
            raise ConfigurationError(
                "发布客户端缺失 api_key / base_url (fail-closed, 不返回 mock 成功)"
            )
        self.auth_scheme = cfg.get("auth_scheme", "bearer")
        self.auth_param = cfg.get("auth_param", "key")
        self.endpoints = cfg.get("endpoints", {}) or {}
        self.upload_path = self.endpoints.get("upload", "/upload")
        self.schedule_path = self.endpoints.get("schedule", "/schedule")
        self.timeout = cfg.get("timeout", 30.0)
        self.max_retries = cfg.get("max_retries", max_retries)
        self.backoff_base = float(cfg.get("backoff_base", backoff_base))
        self._async_sleep = async_sleep  # 默认 asyncio.sleep；测试注入 no-op
        self.transport = transport or UrllibTransport(timeout=self.timeout)

    # ── PlatformAPI 协议 ──

    def upload(self, video_path: str, metadata: dict) -> dict:
        url = self.base_url + "/" + self.upload_path.lstrip("/")
        headers = self._auth_headers()
        if self.auth_scheme == "query":
            params = {self.auth_param: self.api_key}
        else:
            params = None
        body = {"video_path": video_path, "metadata": metadata}
        resp = self._request_with_retry("POST", url, headers, params, body)
        return {
            "success": bool(resp.get("success", False)),
            "video_id": resp.get("video_id", ""),
            "error": resp.get("error", ""),
        }

    def schedule(self, video_id: str, scheduled_time: str) -> dict:
        url = self.base_url + "/" + self.schedule_path.lstrip("/")
        headers = self._auth_headers()
        params = {self.auth_param: self.api_key} if self.auth_scheme == "query" else None
        body = {"video_id": video_id, "scheduled_time": scheduled_time}
        resp = self._request_with_retry("POST", url, headers, params, body)
        return {"success": bool(resp.get("success", True))}

    # ── 内部 ──

    def _auth_headers(self) -> dict:
        if self.auth_scheme == "bearer":
            return {"Authorization": f"Bearer {self.api_key}"}
        return {}

    def _request_with_retry(self, method, url, headers, params, body) -> dict:
        from app.overseas.retry import request_with_retry

        return self._run_coro(
            request_with_retry(
                lambda: self.transport.request(
                    method, url, headers=headers, params=params, json=body
                ),
                max_retries=self.max_retries,
                backoff_base=self.backoff_base,
                sleep=self._async_sleep,
            )
        )

    @staticmethod
    def _run_coro(coro):
        """在同步上下文运行传输层协程（发布协议是同步的）

        兼容 Python 3.13：主线程无事件循环时新建；已存在运行中的循环时，
        在独立线程跑新事件循环，避免 'event loop is already running'。
        """
        try:
            loop = asyncio.get_event_loop()
            if loop.is_closed():
                raise RuntimeError("loop closed")
            if loop.is_running():
                import concurrent.futures
                with concurrent.futures.ThreadPoolExecutor(1) as ex:
                    return ex.submit(
                        lambda: asyncio.new_event_loop().run_until_complete(coro)
                    ).result()
            return loop.run_until_complete(coro)
        except RuntimeError:
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)
            return loop.run_until_complete(coro)


# ─── 工厂: 由配置构造真实发布器(无凭证 fail-closed) ───

_PUBLISHER_MAP = {
    "douyin": DouyinPublisher,
    "xiaohongshu": XiaohongshuPublisher,
    "tiktok": TikTokPublisher,
    "youtube_shorts": YouTubePublisher,
}


def build_real_publisher(
    platform: str,
    config: dict,
    transport: Optional[HTTPTransport] = None,
):
    """构造带真实 HTTP 客户端的发布器

    Args:
        platform: douyin / xiaohongshu / tiktok / youtube_shorts
        config: 含 api_key / base_url 等真实接入配置
        transport: 注入测试用 fake transport; 默认真实 UrllibTransport
    """
    if not config or not config.get("api_key") or not config.get("base_url"):
        raise ConfigurationError(
            f"无法为 '{platform}' 构造真实发布器: 缺少 api_key / base_url (fail-closed)"
        )
    cls = _PUBLISHER_MAP.get(platform)
    if cls is None:
        logger.warning("未知平台 '%s', 回退抖音", platform)
        cls = DouyinPublisher
    client = HTTPPlatformClient(config, transport=transport)
    return cls(api_client=client, config=config)
