#!/usr/bin/env python3
"""
灵造 (Lingzao) API 适配器 — v2.6

定位：第 2.7 层。覆盖 web-scraping-toolkit 原生工具栈拿不到的"独占能力"：
  1. 微信公众号文章（detail / stats / related-articles）— 阅读数/在看数有反爬护城河
  2. 短视频口播稿/字幕提取（extract-video-copy）— 短视频创作者 daily workflow 强需求
  3. 创作者深度画像（analyze-user-profile）— 粉丝画像/近期爆款/互动数据
  4. 国际 LSDM 平台差异化（TikTok/Instagram/YouTube/shorts 字幕与详情）

特性：
  - 通过环境变量 LINGZAO_API_KEY / LINGZAO_BASE_URL 注入凭证
  - 无 API key 时 is_available() 返回 False，调度器评分标 -1 排除
  - 失败返回结构化 dict（success=False, error=...），不抛异常
  - 不依赖第三方库（仅 urllib），与 toolkit 隔离原则一致
  - 内置优雅降级：超时/网络错误/API key 缺失都明确返回错误码

依赖的灵造 API：
  - https://lingzao.atian.vip 文档
  - /api/v1/research/get-article-detail     公众号全文
  - /api/v1/research/get-article-stats      公众号阅读/在看
  - /api/v1/research/get-related-articles    公众号相关文章
  - /api/v1/research/extract-video-copy      短视频口播稿
  - /api/v1/research/analyze-user-profile    创作者深度画像
  - /api/v1/research/get-note-comments       单条评论（v2.6 备用）
"""
from __future__ import annotations

import json
import os
import socket
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

# 默认 API URL（用户可覆盖）
DEFAULT_BASE_URL = "https://api.lingzao.atian.vip"
DEFAULT_TIMEOUT = 180


# ─── 错误码 → 中文 Hint 映射（借鉴灵造 PUBLIC_SERVICE_ERROR_LABELS）──────────

PUBLIC_SERVICE_ERROR_LABELS = {
    "NOTE_NOT_FOUND_OR_INACCESSIBLE": "目标内容未读取到或不可访问",
    "CREATOR_NOT_FOUND_OR_RESTRICTED": "目标频道未读取到或不可访问",
    "CONTENT_NOT_FOUND_OR_RESTRICTED": "目标视频未读取到或不可访问",
    "COMMENTS_UNAVAILABLE": "该视频的公开评论不可用",
    "YOUTUBE_CONTENT_TYPE_REQUIRED": "请指定 YouTube 视频类型",
    "YOUTUBE_CONTENT_TYPE_MISMATCH": "YouTube 视频类型与 URL 不一致",
    "UNSUPPORTED_CONTENT_TYPE_HINT": "当前平台不接受该视频类型参数",
    "PROVIDER_UNAVAILABLE": "灵造服务暂时不可用",
    "PROVIDER_TIMEOUT": "灵造服务响应超时",
}


# ─── 节省时间估算表（分钟）—— 借鉴灵造 FIXED_TIME_SAVED_MINUTES ────────────

TIME_SAVED_MINUTES = {
    "get-article-detail": 8,
    "get-article-stats": 5,
    "get-related-articles": 15,
    "extract-video-copy": 25,    # 字幕提取 + 时间戳对齐 = 大幅节省人工
    "analyze-user-profile": 30,  # 深度画像分析 = 极大节省调研时间
    "search-notes": 20,
    "search-users": 20,
    "get-user-info": 5,
    "get-user-posted-notes": 15,
    "get-note-detail": 8,
    "get-note-comments": 12,
}


# ─── 平台 → 灵造 platform 代码 ───────────────────────────────────────────

PLATFORM_MAP = {
    '小红书': 'xhs', 'xhs': 'xhs',
    '抖音': 'dy', 'douyin': 'dy', 'dy': 'dy',
    'TikTok': 'tiktok', 'tiktok': 'tiktok',
    'YouTube': 'youtube', 'youtube': 'youtube',
    'B站': 'bili', 'bilibili': 'bili', 'bili': 'bili',
    '微博': 'wb', 'weibo': 'wb', 'wb': 'wb',
    '知乎': 'zhihu', 'zhihu': 'zhihu',
    'Instagram': 'instagram', 'instagram': 'instagram',
    '快手': 'ks', 'kuaishou': 'ks', 'ks': 'ks',
    '公众号': 'wechat_article', 'wechat_article': 'wechat_article',
    # 灵造国际平台代码可能与咱们不同，按需扩展
}


# ─── 数据类 ──────────────────────────────────────────────────────────

@dataclass
class WechatArticle:
    """微信公众号文章结构化结果"""
    url: str
    title: str = ""
    author: str = ""
    publish_time: str = ""
    content_markdown: str = ""
    raw: Dict[str, Any] = field(default_factory=dict)


@dataclass
class VideoTranscript:
    """短视频口播稿/字幕"""
    url: str
    transcript: str = ""
    segments: List[Dict[str, Any]] = field(default_factory=list)  # 带时间戳的段落
    language: str = ""
    duration_seconds: int = 0
    raw: Dict[str, Any] = field(default_factory=dict)


@dataclass
class CreatorProfile:
    """创作者深度画像"""
    platform: str
    user_id: str = ""
    nickname: str = ""
    follower_count: int = 0
    notes_count: int = 0
    top_notes: List[Dict[str, Any]] = field(default_factory=list)
    fan_portrait: Dict[str, Any] = field(default_factory=dict)
    raw: Dict[str, Any] = field(default_factory=dict)


# ─── 适配器主体 ──────────────────────────────────────────────────────

class LingzaoAdapter:
    """灵造 API 适配器（覆盖咱们独占能力）"""

    CONFIG_FILE = Path.home() / ".lingzao" / "config.json"

    def __init__(
        self,
        api_key: Optional[str] = None,
        base_url: Optional[str] = None,
        timeout: int = DEFAULT_TIMEOUT,
        proxy_url: Optional[str] = None,
    ):
        # 优先级：参数 > 环境变量 > 配置文件
        self.api_key = (
            api_key
            or os.environ.get("LINGZAO_API_KEY")
            or self._load_config().get("api_key")
        )
        self.base_url = (
            base_url
            or os.environ.get("LINGZAO_BASE_URL")
            or os.environ.get("LINGZAO_API_BASE_URL")
            or self._load_config().get("base_url")
            or DEFAULT_BASE_URL
        ).rstrip("/")
        self.timeout = timeout
        self.proxy_url = proxy_url or os.environ.get("LINGZAO_PROXY_URL")
        self._proxy_handler: Optional[urllib.request.ProxyHandler] = None
        if self.proxy_url:
            self._proxy_handler = urllib.request.ProxyHandler({
                "http": self.proxy_url,
                "https": self.proxy_url,
            })

    # ─── 配置 ────────────────────────────────────────────────────

    @classmethod
    def _load_config(cls) -> Dict[str, Any]:
        if not cls.CONFIG_FILE.exists():
            return {}
        try:
            with cls.CONFIG_FILE.open("r", encoding="utf-8") as f:
                return json.load(f)
        except (OSError, json.JSONDecodeError):
            return {}

    def is_available(self) -> bool:
        """是否可用（有 API key 即可）"""
        return bool(self.api_key) and bool(self.base_url)

    def doctor(self) -> Dict[str, Any]:
        """健康检查（不消耗积分）"""
        if not self.is_available():
            return {
                "success": False,
                "available": False,
                "error": "灵造 API key 未配置（环境变量 LINGZAO_API_KEY 或 ~/.lingzao/config.json）",
            }
        try:
            result = self._request("GET", "/api/v1/me")
            return {
                "success": True,
                "available": True,
                "user": result.get("data", {}).get("user", {}),
                "credits": result.get("data", {}).get("credits", 0),
            }
        except Exception as e:
            return {
                "success": False,
                "available": True,
                "error": str(e),
            }

    # ─── 核心 HTTP 调用 ──────────────────────────────────────────

    def _request(
        self,
        method: str,
        path: str,
        body: Optional[Dict[str, Any]] = None,
        timeout: Optional[int] = None,
    ) -> Dict[str, Any]:
        if not self.is_available():
            raise LingzaoError("Missing Lingzao API key or base URL")

        url = self.base_url + path
        data = None
        headers = {
            "accept": "application/json",
            "authorization": f"Bearer {self.api_key}",
        }
        if body is not None:
            data = json.dumps(body, ensure_ascii=False).encode("utf-8")
            headers["content-type"] = "application/json"

        req = urllib.request.Request(url, data=data, headers=headers, method=method)

        # 注入代理（如果有）
        if self._proxy_handler:
            opener = urllib.request.build_opener(self._proxy_handler)
        else:
            opener = urllib.request.build_opener()

        try:
            with opener.open(req, timeout=timeout or self.timeout) as resp:
                raw = resp.read()
                return json.loads(raw) if raw else {}
        except urllib.error.HTTPError as e:
            payload = {}
            try:
                payload = json.loads(e.read()) if e.fp else {}
            except (json.JSONDecodeError, OSError):
                pass
            raise self._build_api_error(e.code, payload) from e
        except urllib.error.URLError as e:
            raise LingzaoError(f"网络错误: {e.reason}") from e
        except (TimeoutError, socket.timeout) as e:
            raise LingzaoError("灵造 API 请求超时") from e

    @staticmethod
    def _build_api_error(status_code: int, payload: Dict[str, Any]) -> "LingzaoApiError":
        err = payload.get("error") or payload.get("errors") or {}
        code = err.get("code") if isinstance(err, dict) else None
        message = err.get("message") if isinstance(err, dict) else str(err)
        hint = PUBLIC_SERVICE_ERROR_LABELS.get(code or "", "")
        full_msg = f"[{status_code}] {code or 'UNKNOWN'}: {message}"
        if hint:
            full_msg += f"（{hint}）"
        return LingzaoApiError(full_msg, status_code=status_code, code=code)

    # ─── 公众号文章（独占能力）───────────────────────────────────

    def get_article_detail(self, url: str, platform: str = "wechat_article") -> Dict[str, Any]:
        """公众号文章全文"""
        if not self.is_available():
            return {"success": False, "error": "灵造 API key 未配置"}
        try:
            payload = self._request("POST", "/api/v1/research/get-article-detail", {
                "platform": platform,
                "url": url,
            })
            return {
                "success": True,
                "article": self._parse_article(payload, url),
                "time_saved_minutes": TIME_SAVED_MINUTES["get-article-detail"],
                "raw": payload,
            }
        except LingzaoApiError as e:
            return {"success": False, "error": str(e), "url": url}
        except Exception as e:
            return {"success": False, "error": f"未知错误: {e}", "url": url}

    def get_article_stats(self, url: str, platform: str = "wechat_article") -> Dict[str, Any]:
        """公众号文章阅读数 / 在看数 / 点赞数（独占）"""
        if not self.is_available():
            return {"success": False, "error": "灵造 API key 未配置"}
        try:
            payload = self._request("POST", "/api/v1/research/get-article-stats", {
                "platform": platform,
                "url": url,
            })
            return {
                "success": True,
                "stats": payload.get("data", {}),
                "time_saved_minutes": TIME_SAVED_MINUTES["get-article-stats"],
                "raw": payload,
            }
        except LingzaoApiError as e:
            return {"success": False, "error": str(e), "url": url}
        except Exception as e:
            return {"success": False, "error": f"未知错误: {e}", "url": url}

    def get_related_articles(self, url: str, platform: str = "wechat_article") -> Dict[str, Any]:
        """相关公众号文章（独占）"""
        if not self.is_available():
            return {"success": False, "error": "灵造 API key 未配置"}
        try:
            payload = self._request("POST", "/api/v1/research/get-related-articles", {
                "platform": platform,
                "url": url,
            })
            return {
                "success": True,
                "related": payload.get("data", {}).get("related_articles", []),
                "time_saved_minutes": TIME_SAVED_MINUTES["get-related-articles"],
                "raw": payload,
            }
        except LingzaoApiError as e:
            return {"success": False, "error": str(e), "url": url}
        except Exception as e:
            return {"success": False, "error": f"未知错误: {e}", "url": url}

    # ─── 短视频口播稿（独占能力）─────────────────────────────────

    def extract_video_copy(self, urls: List[str]) -> Dict[str, Any]:
        """短视频口播稿/字幕提取（独占能力，daily workflow 强需求）"""
        if not self.is_available():
            return {"success": False, "error": "灵造 API key 未配置"}
        if not urls:
            return {"success": False, "error": "URL 列表为空"}
        try:
            body = {"url": urls[0]} if len(urls) == 1 else {"urls": urls}
            payload = self._request("POST", "/api/v1/research/extract-video-copy", body)
            return {
                "success": True,
                "transcripts": self._parse_transcripts(payload, urls),
                "time_saved_minutes": TIME_SAVED_MINUTES["extract-video-copy"] * len(urls),
                "raw": payload,
            }
        except LingzaoApiError as e:
            return {"success": False, "error": str(e), "urls": urls}
        except Exception as e:
            return {"success": False, "error": f"未知错误: {e}", "urls": urls}

    # ─── 创作者深度画像（独占能力）──────────────────────────────

    def analyze_user_profile(
        self,
        platform: str,
        user_id: Optional[str] = None,
        url: Optional[str] = None,
        limit: int = 20,
        force_new: bool = False,
    ) -> Dict[str, Any]:
        """创作者深度画像（粉丝画像 / 近期爆款 / 互动数据）"""
        if not self.is_available():
            return {"success": False, "error": "灵造 API key 未配置"}
        try:
            body = {
                "platform": PLATFORM_MAP.get(platform, platform),
                "user_id": user_id,
                "url": url,
                "limit": limit,
                "force_new": force_new,
            }
            body = {k: v for k, v in body.items() if v is not None}
            payload = self._request("POST", "/api/v1/research/analyze-user-profile", body)
            return {
                "success": True,
                "profile": self._parse_profile(payload, platform),
                "time_saved_minutes": TIME_SAVED_MINUTES["analyze-user-profile"],
                "raw": payload,
            }
        except LingzaoApiError as e:
            return {"success": False, "error": str(e)}
        except Exception as e:
            return {"success": False, "error": f"未知错误: {e}"}

    # ─── 解析器 ──────────────────────────────────────────────────

    @staticmethod
    def _parse_article(payload: Dict[str, Any], url: str) -> WechatArticle:
        data = payload.get("data", {})
        return WechatArticle(
            url=url,
            title=data.get("title", ""),
            author=data.get("author_name", "") or data.get("author", ""),
            publish_time=data.get("publish_time", "") or data.get("published_at", ""),
            content_markdown=data.get("content_markdown", "") or data.get("content", ""),
            raw=data,
        )

    @staticmethod
    def _parse_transcripts(payload: Dict[str, Any], urls: List[str]) -> List[VideoTranscript]:
        data = payload.get("data", {})
        # 单 URL → 单 transcript；多 URL → list
        if "transcript" in data or "content" in data:
            return [VideoTranscript(
                url=urls[0] if urls else "",
                transcript=data.get("transcript", "") or data.get("content", ""),
                segments=data.get("segments", []),
                language=data.get("language", ""),
                duration_seconds=data.get("duration_seconds", 0),
                raw=data,
            )]
        # 多 URL：data 是 list
        items = data.get("items") if isinstance(data, dict) else data
        if not isinstance(items, list):
            items = []
        result = []
        for idx, item in enumerate(items):
            if not isinstance(item, dict):
                continue
            result.append(VideoTranscript(
                url=item.get("url", urls[idx] if idx < len(urls) else ""),
                transcript=item.get("transcript", "") or item.get("content", ""),
                segments=item.get("segments", []),
                language=item.get("language", ""),
                duration_seconds=item.get("duration_seconds", 0),
                raw=item,
            ))
        return result

    @staticmethod
    def _parse_profile(payload: Dict[str, Any], platform: str) -> CreatorProfile:
        data = payload.get("data", {})
        return CreatorProfile(
            platform=platform,
            user_id=data.get("user_id", ""),
            nickname=data.get("nickname", "") or data.get("name", ""),
            follower_count=data.get("follower_count", 0) or data.get("followers", 0),
            notes_count=data.get("notes_count", 0) or data.get("posts_count", 0),
            top_notes=data.get("top_notes", []) or data.get("recent_notes", []),
            fan_portrait=data.get("fan_portrait", {}) or data.get("follower_portrait", {}),
            raw=data,
        )


# ─── 异常类 ──────────────────────────────────────────────────────────

class LingzaoError(Exception):
    pass


class LingzaoApiError(LingzaoError):
    def __init__(self, message: str, status_code: int = 0, code: Optional[str] = None):
        super().__init__(message)
        self.status_code = status_code
        self.code = code


# ─── 工厂函数 ─────────────────────────────────────────────────────────

_adapter_instance: Optional[LingzaoAdapter] = None


def create_lingzao(
    api_key: Optional[str] = None,
    base_url: Optional[str] = None,
    proxy_url: Optional[str] = None,
    use_cache: bool = True,
) -> LingzaoAdapter:
    """创建灵造适配器（单例模式，可选）"""
    global _adapter_instance
    if use_cache and _adapter_instance is None:
        _adapter_instance = LingzaoAdapter(
            api_key=api_key,
            base_url=base_url,
            proxy_url=proxy_url,
        )
        return _adapter_instance
    # 显式传参时创建新实例
    if not use_cache or api_key or base_url:
        return LingzaoAdapter(api_key=api_key, base_url=base_url, proxy_url=proxy_url)
    return _adapter_instance
