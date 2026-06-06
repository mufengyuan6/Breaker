"""TikTok 数据采集器 — 海外热门话题/关键词/账号

设计决策:
- 实现 AsyncDataCollector 协议, 与国内 ChanmamaCollector 保持接口一致
- 外部依赖(api_client)通过构造器注入, 测试注入 Mock; 无 client 时返回空结果(不抛异常)
- 采集结果统一标准化为 dict, 在 chanmama 字段基础上额外带 region / language / platform="tiktok"
- 新增 collect_region_trend 海外特有方法(区域趋势)
"""
from __future__ import annotations

import logging
from typing import Optional

from app.data.protocols import AsyncDataCollector

logger = logging.getLogger(__name__)


class TikTokCollector:
    """TikTok 数据采集器

    核心方法:
    - collect_hot_topics: 采集区域热门话题
    - collect_keyword_data: 采集关键词搜索数据
    - collect_account_data: 采集竞品账号数据
    - collect_region_trend: 采集区域趋势(TikTok 特有)

    使用注入的 api_client(异步)访问 TikTok 数据。
    """

    source_name: str = "tiktok"

    def __init__(
        self,
        api_client=None,
        config: Optional[dict] = None,
    ):
        """初始化采集器

        Args:
            api_client: 异步 TikTok API 客户端(需提供对应的 async 方法)
                        测试时注入 MockTikTokClient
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
        """采集区域热门话题

        Returns:
            话题列表, 每项含:
            - name: 话题名称
            - heat_score: 热度分(0-100)
            - trend: 趋势方向 (rising/stable/declining)
            - category: 所属类目
            - platform: "tiktok"
            - region: 区域
            - language: 区域语言
            - play_count / video_count: 关联量
        """
        region = region or self._config.get("default_region", "us")
        logger.info("TikTok: collecting hot topics, region=%s, category=%s",
                    region, category)

        if self._client is None:
            logger.warning("No TikTok api_client, returning empty results")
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
                    "platform": "tiktok",
                    "region": region,
                    "language": self._config.get("region_language", {}).get(region, "en"),
                    "play_count": item.get("play_count", 0),
                    "video_count": item.get("video_count", 0),
                })
            return results[:limit]
        except Exception as e:
            logger.error("TikTok hot topics failed: %s", e)
            return []

    async def collect_keyword_data(
        self,
        keyword: str,
        platform: str = "tiktok",
        region: str = "us",
    ) -> Optional[dict]:
        """采集关键词搜索量数据

        Returns:
            关键词数据, 含 search_volume / competition / trend / region / related_keywords / confidence
        """
        region = region or self._config.get("default_region", "us")
        logger.info("TikTok: keyword data '%s', region=%s", keyword, region)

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
            logger.error("TikTok keyword data failed for '%s': %s", keyword, e)
            return None

    async def collect_account_data(
        self,
        account_id: str,
        region: str = "us",
    ) -> Optional[dict]:
        """采集竞品账号数据

        Returns:
            账号数据, 含 followers / avg_plays / engagement_rate / region / recent_videos
        """
        region = region or self._config.get("default_region", "us")
        logger.info("TikTok: account data '%s', region=%s", account_id, region)

        if self._client is None:
            return None

        try:
            data = await self._client.get_account_data(account_id=account_id)
            if data is None:
                return None
            return {
                "account_id": account_id,
                "followers": data.get("followers", 0),
                "avg_plays": data.get("avg_plays", 0),
                "engagement_rate": data.get("engagement_rate", 0.0),
                "region": region,
                "recent_videos": data.get("recent_videos", []),
            }
        except Exception as e:
            logger.error("TikTok account data failed for '%s': %s", account_id, e)
            return None

    # ─── TikTok 特有方法 ───────────────────────────

    async def collect_region_trend(
        self,
        region: str = "us",
        days: int = 30,
    ) -> Optional[dict]:
        """采集区域趋势(每日热度走势)

        Returns:
            {"region": str, "daily_trend": [{"date": str, "heat_index": float}]}
        """
        logger.info("TikTok: region trend %s, days=%d", region, days)

        if self._client is None:
            return None

        try:
            data = await self._client.get_region_trend(region=region, days=days)
            if data is None:
                return None
            return {
                "region": region,
                "daily_trend": data.get("daily_trend", []),
            }
        except Exception as e:
            logger.error("TikTok region trend failed for '%s': %s", region, e)
            return None

    # ─── 内部 ────────────────────────────────────

    @staticmethod
    def _normalize_heat(value) -> float:
        try:
            return float(value)
        except (TypeError, ValueError):
            return 0.0
