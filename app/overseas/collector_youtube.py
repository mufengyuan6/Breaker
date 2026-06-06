"""YouTube Shorts 数据采集器 — 海外短视频趋势

设计决策:
- 实现 AsyncDataCollector 协议, 与 TikTokCollector 对称
- 外部依赖(api_client)注入; 无 client 返回空/None
- 标准化 dict 带 region / language / platform="youtube_shorts"
- 特有方法 collect_shorts_trend(region): Shorts 子模块趋势
"""
from __future__ import annotations

import logging
from typing import Optional

from app.data.protocols import AsyncDataCollector

logger = logging.getLogger(__name__)


class YouTubeShortsCollector:
    """YouTube Shorts 数据采集器

    核心方法:
    - collect_hot_topics: 采集区域热门话题
    - collect_keyword_data: 采集关键词搜索数据
    - collect_account_data: 采集竞品账号数据
    - collect_shorts_trend: 采集 Shorts 趋势(YouTube 特有)
    """

    source_name: str = "youtube_shorts"

    def __init__(
        self,
        api_client=None,
        config: Optional[dict] = None,
    ):
        """初始化采集器

        Args:
            api_client: 异步 YouTube Data API 客户端(测试注入 Mock)
            config: 采集器配置(默认 region/language 等)
        """
        self._client = api_client
        self._config = config or {}

    # ─── AsyncDataCollector 协议实现 ─────────────────

    async def collect_hot_topics(
        self,
        category: str = "",
        limit: int = 20,
        region: str = "us",
    ) -> list[dict]:
        """采集区域热门 Shorts 话题

        Returns:
            话题列表, 每项含 name / heat_score / trend / category /
            platform="youtube_shorts" / region / language / view_count / video_count
        """
        region = region or self._config.get("default_region", "us")
        logger.info("YouTube: collecting hot topics, region=%s, category=%s",
                    region, category)

        if self._client is None:
            logger.warning("No YouTube api_client, returning empty results")
            return []

        try:
            raw = await self._client.get_hot_topics(
                region=region, category=category, limit=limit,
            )
            results = []
            for item in raw:
                results.append({
                    "name": item.get("title", item.get("name", "")),
                    "heat_score": self._normalize_heat(item.get("heat", 0)),
                    "trend": item.get("trend", "stable"),
                    "category": item.get("category", category),
                    "platform": "youtube_shorts",
                    "region": region,
                    "language": self._config.get("region_language", {}).get(region, "en"),
                    "view_count": item.get("view_count", 0),
                    "video_count": item.get("video_count", 0),
                })
            return results[:limit]
        except Exception as e:
            logger.error("YouTube hot topics failed: %s", e)
            return []

    async def collect_keyword_data(
        self,
        keyword: str,
        platform: str = "youtube_shorts",
        region: str = "us",
    ) -> Optional[dict]:
        """采集关键词搜索量数据"""
        region = region or self._config.get("default_region", "us")
        logger.info("YouTube: keyword data '%s', region=%s", keyword, region)

        if self._client is None:
            return None

        try:
            data = await self._client.get_keyword_data(
                keyword=keyword, region=region,
            )
            if data is None:
                return None
            return {
                "keyword": keyword,
                "search_volume": data.get("search_volume", 0),
                "competition": data.get("competition", "low"),
                "trend": data.get("trend", "stable"),
                "region": region,
                "related_keywords": data.get("related_keywords", []),
                "confidence": data.get("confidence", 0.8),
            }
        except Exception as e:
            logger.error("YouTube keyword data failed for '%s': %s", keyword, e)
            return None

    async def collect_account_data(
        self,
        account_id: str,
        region: str = "us",
    ) -> Optional[dict]:
        """采集竞品频道数据"""
        region = region or self._config.get("default_region", "us")
        logger.info("YouTube: account data '%s', region=%s", account_id, region)

        if self._client is None:
            return None

        try:
            data = await self._client.get_account_data(account_id=account_id)
            if data is None:
                return None
            return {
                "account_id": account_id,
                "followers": data.get("subscribers", data.get("followers", 0)),
                "avg_plays": data.get("avg_views", data.get("avg_plays", 0)),
                "engagement_rate": data.get("engagement_rate", 0.0),
                "region": region,
                "recent_videos": data.get("recent_videos", []),
            }
        except Exception as e:
            logger.error("YouTube account data failed for '%s': %s", account_id, e)
            return None

    # ─── YouTube 特有方法 ───────────────────────────

    async def collect_shorts_trend(
        self,
        region: str = "us",
        days: int = 30,
    ) -> Optional[dict]:
        """采集 Shorts 趋势(每日热度走势)

        Returns:
            {"region": str, "daily_trend": [{"date": str, "heat_index": float}]}
        """
        logger.info("YouTube: shorts trend %s, days=%d", region, days)

        if self._client is None:
            return None

        try:
            data = await self._client.get_shorts_trend(region=region, days=days)
            if data is None:
                return None
            return {
                "region": region,
                "daily_trend": data.get("daily_trend", []),
            }
        except Exception as e:
            logger.error("YouTube shorts trend failed for '%s': %s", region, e)
            return None

    # ─── 内部 ────────────────────────────────────

    @staticmethod
    def _normalize_heat(value) -> float:
        try:
            return float(value)
        except (TypeError, ValueError):
            return 0.0
