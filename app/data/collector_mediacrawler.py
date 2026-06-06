"""MediaCrawler 辅助采集器 — 小红书/抖音公开数据补充

设计决策:
- 实现 DataCollector 同步协议（MediaCrawler 是同步库）
- 作为蝉妈妈的补充数据源，覆盖小红书等蝉妈妈不擅长的平台
- 采集结果带 source_name 标记，供 DataSourceBias 做偏性标注
"""
from __future__ import annotations

import logging
from typing import Optional

from app.data.protocols import DataCollector

logger = logging.getLogger(__name__)


class MediaCrawlerCollector:
    """MediaCrawler 辅助采集器

    核心方法:
    - collect_hot_topics: 采集小红书/抖音热门话题
    - collect_keyword_data: 采集关键词搜索数据
    - collect_account_data: 采集账号数据

    依赖 MediaCrawler 库（第三方），测试时注入 mock。
    """

    source_name: str = "mediacrawler"

    def __init__(
        self,
        crawler_client=None,
        config: Optional[dict] = None,
    ):
        """初始化采集器

        Args:
            crawler_client: MediaCrawler 客户端实例
                            测试时注入 MockCrawlerClient
            config: 采集器配置
        """
        self._client = crawler_client
        self._config = config or {}

    # ─── DataCollector 协议实现 ─────────────────

    def collect_hot_topics(
        self,
        category: str = "",
        limit: int = 20,
    ) -> list[dict]:
        """采集热门话题

        通过 MediaCrawler 采集小红书/抖音公开热门话题。

        Returns:
            话题列表，每项含:
            - name: 话题名称
            - heat_score: 热度分（0-100）
            - trend: 趋势方向
            - category: 所属类目
            - platform: 来源平台
        """
        logger.info("MediaCrawler: collecting hot topics, category=%s", category)

        if self._client is None:
            logger.warning("No crawler client, returning empty results")
            return []

        try:
            platform = self._config.get("default_platform", "xiaohongshu")
            raw = self._client.get_hot_topics(
                platform=platform,
                category=category,
                limit=limit,
            )

            # 标准化输出格式
            results = []
            for item in raw:
                results.append({
                    "name": item.get("title", item.get("name", "")),
                    "heat_score": self._normalize_heat(item.get("heat", 0)),
                    "trend": item.get("trend", "stable"),
                    "category": item.get("category", category),
                    "platform": platform,
                    "note_count": item.get("note_count", 0),
                    "view_count": item.get("view_count", 0),
                })

            return results[:limit]

        except Exception as e:
            logger.error("MediaCrawler: failed to collect hot topics: %s", e)
            return []

    def collect_keyword_data(
        self,
        keyword: str,
        platform: str = "xiaohongshu",
    ) -> Optional[dict]:
        """采集关键词搜索数据

        Returns:
            关键词数据，含:
            - keyword: 搜索关键词
            - search_volume: 估算月搜索量
            - competition: 竞争度
            - trend: 搜索趋势
            - related_keywords: 相关关键词
            - confidence: 数据置信度
        """
        logger.info("MediaCrawler: collecting keyword data: %s", keyword)

        if self._client is None:
            return None

        try:
            raw = self._client.search_keyword(
                keyword=keyword,
                platform=platform,
            )

            if not raw:
                return None

            return {
                "keyword": keyword,
                "search_volume": raw.get("search_volume", 0),
                "competition": raw.get("competition", "medium"),
                "trend": raw.get("trend", "stable"),
                "related_keywords": raw.get("related_keywords", [])[:10],
                "confidence": 0.75,  # MediaCrawler 置信度低于蝉妈妈
                "source": self.source_name,
            }

        except Exception as e:
            logger.error("MediaCrawler: failed to collect keyword '%s': %s",
                         keyword, e)
            return None

    def collect_account_data(
        self,
        account_id: str,
    ) -> Optional[dict]:
        """采集账号数据

        Returns:
            账号数据，含 followers, avg_plays, engagement_rate 等
        """
        logger.info("MediaCrawler: collecting account data: %s", account_id)

        if self._client is None:
            return None

        try:
            raw = self._client.get_account_info(account_id=account_id)

            if not raw:
                return None

            return {
                "account_id": account_id,
                "followers": raw.get("followers", 0),
                "avg_plays": raw.get("avg_plays", 0),
                "engagement_rate": raw.get("engagement_rate", 0.0),
                "platform": raw.get("platform", "xiaohongshu"),
                "source": self.source_name,
            }

        except Exception as e:
            logger.error("MediaCrawler: failed to collect account '%s': %s",
                         account_id, e)
            return None

    # ─── 扩展方法 ──────────────────────────────

    def collect_note_detail(
        self,
        note_id: str,
        platform: str = "xiaohongshu",
    ) -> Optional[dict]:
        """采集笔记/帖子详情

        Args:
            note_id: 笔记 ID
            platform: 平台

        Returns:
            笔记详情数据
        """
        logger.info("MediaCrawler: collecting note detail: %s", note_id)

        if self._client is None:
            return None

        try:
            raw = self._client.get_note_detail(
                note_id=note_id,
                platform=platform,
            )
            if not raw:
                return None

            return {
                "note_id": note_id,
                "title": raw.get("title", ""),
                "content": raw.get("content", ""),
                "likes": raw.get("likes", 0),
                "comments": raw.get("comments", 0),
                "collects": raw.get("collects", 0),
                "shares": raw.get("shares", 0),
                "platform": platform,
                "source": self.source_name,
            }

        except Exception as e:
            logger.error("MediaCrawler: failed to collect note '%s': %s",
                         note_id, e)
            return None

    # ─── 内部方法 ──────────────────────────────

    @staticmethod
    def _normalize_heat(raw_heat) -> float:
        """将原始热度值归一化到 0-100"""
        if isinstance(raw_heat, (int, float)):
            return min(100.0, max(0.0, float(raw_heat)))
        # 字符串如 "1.2万" → 12000 → 归一化
        if isinstance(raw_heat, str):
            multipliers = {"万": 10000, "亿": 100000000}
            for suffix, mult in multipliers.items():
                if suffix in raw_heat:
                    try:
                        return min(100.0, float(raw_heat.replace(suffix, "")) * mult / 1000)
                    except ValueError:
                        pass
        return 0.0
