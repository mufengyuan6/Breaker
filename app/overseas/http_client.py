"""海外采集器真实 HTTP 适配器

设计决策:
- 与现有 TikTokCollector / YouTubeShortsCollector 的 api_client 注入点对齐:
  真实客户端实现同样的 async 接口(get_hot_topics / get_keyword_data /
  get_account_data / get_region_trend), 可直接注入现有采集器, 零改动吸收逻辑.
- 传输层抽象 HTTPTransport(可注入): 真实实现 UrllibTransport 用标准库
  urllib, 零额外第三方依赖 → 便于直接部署.
- fail-closed: 凭证(api_key)或 base_url 缺失时抛 ConfigurationError,
  绝不静默返回空数据(与全局合规/排期 fail-closed 哲学一致).
- 字段映射可配置(field_map), 适配不同厂商响应结构.
"""
from __future__ import annotations

import asyncio
import json
import logging
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Callable, Optional, Protocol, runtime_checkable

from app.overseas.collector_tiktok import TikTokCollector
from app.overseas.collector_youtube import YouTubeShortsCollector

logger = logging.getLogger(__name__)

# 可重试的 HTTP 状态码（限流/服务端瞬时故障）
_RETRYABLE_STATUS = frozenset({429, 500, 502, 503, 504})


def _parse_retry_after(headers) -> Optional[float]:
    """解析响应头 Retry-After（秒或 HTTP-date）；无法解析时返回 None"""
    if headers is None:
        return None
    raw = headers.get("Retry-After") if hasattr(headers, "get") else None
    if not raw:
        return None
    raw = str(raw).strip()
    try:
        return float(raw)  # 形式一：秒数
    except ValueError:
        return None        # 形式二：HTTP-date，退化为指数退避，不解析


class ConfigurationError(Exception):
    """配置缺失/非法(用于 fail-closed 拦截)"""


class APIRequestError(Exception):
    """真实 HTTP 请求失败

    属性:
        retryable: 是否为可重试错误（429/5xx/网络抖动）。4xx 业务错误为 False。
        retry_after: 服务端 Retry-After 指示的等待秒数（若有）。
    """

    def __init__(
        self,
        message: str,
        *,
        retryable: bool = False,
        retry_after: Optional[float] = None,
    ):
        super().__init__(message)
        self.retryable = retryable
        self.retry_after = retry_after


# ─────────────────────────────────────────────
# 传输层
# ─────────────────────────────────────────────

@runtime_checkable
class HTTPTransport(Protocol):
    """可注入的 HTTP 传输抽象(测试注入 FakeTransport)"""

    async def request(
        self,
        method: str,
        url: str,
        *,
        headers: Optional[dict] = None,
        params: Optional[dict] = None,
        json: Optional[dict] = None,
    ) -> dict:
        ...


class UrllibTransport:
    """真实 HTTP 传输: 标准库 urllib, 零第三方依赖"""

    def __init__(self, timeout: float = 10.0):
        self.timeout = timeout

    async def request(
        self,
        method: str,
        url: str,
        *,
        headers: Optional[dict] = None,
        params: Optional[dict] = None,
        json: Optional[dict] = None,
    ) -> dict:
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(
            None, self._sync, method, url, headers, params, json
        )

    def _sync(self, method, url, headers, params, json) -> dict:
        if params:
            url = url + "?" + urllib.parse.urlencode(params, doseq=True)
        data = None
        if json is not None:
            data = json_module_dumps(json).encode("utf-8")
            headers = dict(headers or {})
            headers["Content-Type"] = "application/json"
        req = urllib.request.Request(
            url, data=data, headers=headers or {}, method=method
        )
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                body = resp.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            body = e.read().decode("utf-8", "replace")
            retryable = e.code in _RETRYABLE_STATUS
            retry_after = _parse_retry_after(e.headers)
            raise APIRequestError(
                f"HTTP {e.code} for {url}: {body[:200]}",
                retryable=retryable,
                retry_after=retry_after,
            ) from e
        except urllib.error.URLError as e:
            # 网络层抖动（DNS/连接中断等）视为可重试
            raise APIRequestError(
                f"URL error for {url}: {e.reason}", retryable=True
            ) from e
        if not body:
            return {}
        try:
            return json.loads(body)
        except json.JSONDecodeError as e:
            raise APIRequestError(f"Invalid JSON from {url}: {e}") from e


def json_module_dumps(obj) -> str:
    return json.dumps(obj, ensure_ascii=False)


# ─────────────────────────────────────────────
# API 客户端(通用基类 + TikTok/YouTube 特化)
# ─────────────────────────────────────────────

class BaseAPIClient:
    """海外平台 API 客户端基类

    子类只需声明默认 endpoints / auth 默认值; 请求构造、字段映射、凭证校验
    统一在此实现。
    """

    # 子类可覆盖的默认端点
    DEFAULT_ENDPOINTS: dict = {
        "hot_topics": "/hot/topics",
        "keyword_data": "/keyword/data",
        "account_data": "/account/data",
        "region_trend": "/region/trend",
    }
    DEFAULT_AUTH_SCHEME: str = "bearer"
    DEFAULT_ITEMS_KEY: str = "items"
    DEFAULT_FIELD_MAP: dict = {
        "title": "title", "heat": "heat", "trend": "trend",
        "category": "category", "play_count": "play_count",
        "video_count": "video_count",
    }

    def __init__(
        self,
        config: dict,
        transport: Optional[HTTPTransport] = None,
        retry_sleep: Optional[Callable] = None,
    ):
        self._config = config or {}
        self.api_key = self._config.get("api_key")
        self.base_url = (self._config.get("base_url") or "").rstrip("/")
        if not self.api_key:
            raise ConfigurationError(
                f"{self.__class__.__name__}: 缺失 api_key, 无法接入真实 API "
                f"(fail-closed, 不返回空数据)"
            )
        if not self.base_url:
            raise ConfigurationError(
                f"{self.__class__.__name__}: 缺失 base_url, 无法接入真实 API"
            )
        self.auth_scheme = self._config.get("auth_scheme", self.DEFAULT_AUTH_SCHEME)
        self.auth_param = self._config.get("auth_param", "key")
        self.items_key = self._config.get("response_items_key", self.DEFAULT_ITEMS_KEY)
        self.field_map = self._config.get("field_map", self.DEFAULT_FIELD_MAP)
        endpoints = self.DEFAULT_ENDPOINTS.copy()
        endpoints.update(self._config.get("endpoints", {}) or {})
        self.endpoints = endpoints
        self.transport = transport or UrllibTransport(
            timeout=self._config.get("timeout", 10.0)
        )
        # 重试配置（grill-me G2）：默认 3 次 + 指数退避；可注入 async sleep 加速测试
        self.max_retries = int(self._config.get("max_retries", 3))
        self.backoff_base = float(self._config.get("backoff_base", 0.5))
        self._retry_sleep = retry_sleep

    # ── 请求核心 ──

    async def _request(self, endpoint: str, *, params: Optional[dict] = None) -> dict:
        path = self.endpoints.get(endpoint)
        if not path:
            raise ConfigurationError(f"endpoint '{endpoint}' 未配置")
        url = self.base_url + "/" + path.lstrip("/")
        headers = self._auth_headers()
        if self.auth_scheme == "query":
            params = dict(params or {})
            params[self.auth_param] = self.api_key

        # 统一重试（grill-me G2）：指数退避 + 尊重 Retry-After + 仅重试 retryable 错误
        from app.overseas.retry import request_with_retry

        return await request_with_retry(
            lambda: self.transport.request("GET", url, headers=headers, params=params),
            max_retries=self.max_retries,
            backoff_base=self.backoff_base,
            sleep=self._retry_sleep,
        )

    def _auth_headers(self) -> dict:
        if self.auth_scheme == "bearer":
            return {"Authorization": f"Bearer {self.api_key}"}
        return {}

    # ── 响应解析 ──

    def _parse_items(self, resp: dict) -> list[dict]:
        raw_items = resp.get(self.items_key) or []
        out = []
        fm = self.field_map
        for it in raw_items:
            if not isinstance(it, dict):
                continue
            out.append({
                "title": it.get(fm.get("title", "title")),
                "heat": it.get(fm.get("heat", "heat"), 0),
                "trend": it.get(fm.get("trend", "trend"), "stable"),
                "category": it.get(fm.get("category", "category")),
                "play_count": it.get(fm.get("play_count", "play_count"), 0),
                "video_count": it.get(fm.get("video_count", "video_count"), 0),
            })
        return out

    # ── 协议方法 ──

    async def get_hot_topics(self, region: str = "us", category: str = "",
                             limit: int = 20) -> list[dict]:
        resp = await self._request(
            "hot_topics", params={"region": region, "category": category, "limit": limit}
        )
        return self._parse_items(resp)

    async def get_keyword_data(self, keyword: str, region: str = "us") -> list[dict]:
        resp = await self._request(
            "keyword_data", params={"keyword": keyword, "region": region}
        )
        return self._parse_items(resp)

    async def get_account_data(self, account_id: str, region: str = "us") -> list[dict]:
        resp = await self._request(
            "account_data", params={"account_id": account_id, "region": region}
        )
        return self._parse_items(resp)

    async def get_region_trend(self, region: str = "us", days: int = 30) -> list[dict]:
        resp = await self._request(
            "region_trend", params={"region": region, "days": days}
        )
        return self._parse_items(resp)


class TikTokAPIClient(BaseAPIClient):
    DEFAULT_ENDPOINTS = {
        "hot_topics": "/research/hot/topics",
        "keyword_data": "/research/keyword/data",
        "account_data": "/research/account/data",
        "region_trend": "/research/region/trend",
    }


class YouTubeAPIClient(BaseAPIClient):
    DEFAULT_ENDPOINTS = {
        "hot_topics": "/videos",
        "keyword_data": "/search",
        "account_data": "/channels",
        "region_trend": "/videos",
    }
    DEFAULT_AUTH_SCHEME = "query"
    DEFAULT_ITEMS_KEY = "items"


# ─────────────────────────────────────────────
# 工厂: 由配置构造真实采集器(无凭证 fail-closed)
# ─────────────────────────────────────────────

def build_overseas_collector(
    source: str,
    config: dict,
    transport: Optional[HTTPTransport] = None,
):
    """构造带真实 HTTP 客户端的海外采集器

    Args:
        source: "tiktok" / "youtube_shorts" / "youtube"
        config: 含 api_key / base_url 等真实接入配置
        transport: 注入测试用 fake transport; 默认真实 UrllibTransport
    """
    if not config or not config.get("api_key") or not config.get("base_url"):
        raise ConfigurationError(
            f"无法为 '{source}' 构造真实采集器: 缺少 api_key / base_url "
            f"(fail-closed)"
        )
    if source in ("tiktok",):
        return TikTokCollector(api_client=TikTokAPIClient(config, transport), config=config)
    if source in ("youtube_shorts", "youtube"):
        return YouTubeShortsCollector(
            api_client=YouTubeAPIClient(config, transport), config=config
        )
    raise ConfigurationError(f"未知海外采集源: {source}")
