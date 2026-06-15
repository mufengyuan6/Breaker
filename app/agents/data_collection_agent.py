"""DataCollectionAgent — 数据采集层完整负责人

v6核心升级：替代Default*Provider，提供真实社媒数据
- 多源采集：Twitter/X + GitHub + HN + 小红书
- AI知识传播赛道专项：热点识别、筛选、格式化
- 每4小时自动采集，发布DATA_COLLECTED事件
"""
from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Optional, Callable

from app.agents.base import BaseAgent
from app.event_bus import EventType, Event

logger = logging.getLogger(__name__)


@dataclass
class HotTopic:
    """热点话题数据结构"""
    id: str
    title: str
    source: str  # twitter/github/hn/xiaohongshu
    url: str
    heat_score: float  # 0-100
    content: str
    published_at: datetime
    collected_at: datetime
    tags: list[str]
    author: str = ""
    engagement: dict = None  # likes/comments/shares


@dataclass
class LowFanHit:
    """低粉爆款数据结构"""
    id: str
    title: str
    platform: str
    author: str
    author_followers: int
    likes: int
    content: str
    url: str
    published_at: datetime


@dataclass
class CollectedData:
    """采集结果聚合"""
    hot_topics: list[HotTopic]
    low_fan_hits: list[LowFanHit]
    search_trends: dict[str, float]
    collected_at: datetime
    source_stats: dict[str, int]  # 各来源采集数量


class DataCollectionAgent(BaseAgent):
    """数据采集层Agent

    职责：
    1. 每4小时自动采集AI知识传播赛道热点
    2. 多源聚合：Twitter/X + GitHub + HN + 小红书
    3. 热点筛选：新颖性、实用性、低门槛、有结果
    4. 发布DATA_COLLECTED事件，供StrategyAgent/TopicAgent消费

    事件流：
    DataCollectionAgent → DATA_COLLECTED → StrategyAgent → TopicAgent
    """

    agent_id: str = "data_collection_agent"
    subscribed_events: list[EventType] = []  # 不订阅其他Agent事件

    def __init__(self, bus=None, collectors: Optional[list] = None):
        super().__init__(bus)
        self._collectors = collectors or []
        self._scheduler_task: Optional[asyncio.Task] = None
        self._is_running = False
        self._collection_interval = timedelta(hours=4)  # 每4小时
        self._last_collected_data: Optional[CollectedData] = None  # 缓存上次采集结果

    async def start_scheduler(self) -> None:
        """启动定时采集调度器"""
        if self._is_running:
            return
        self._is_running = True
        self._scheduler_task = asyncio.create_task(self._scheduler_loop())
        logger.info("DataCollectionAgent scheduler started, interval=%s",
                    self._collection_interval)

    async def stop_scheduler(self) -> None:
        """停止定时采集"""
        self._is_running = False
        if self._scheduler_task:
            self._scheduler_task.cancel()
            try:
                await self._scheduler_task
            except asyncio.CancelledError:
                pass
        logger.info("DataCollectionAgent scheduler stopped")

    async def _scheduler_loop(self) -> None:
        """定时采集循环"""
        while self._is_running:
            try:
                await self.collect_once()
            except Exception as e:
                logger.error("Scheduled collection failed: %s", e)

            # 等待下一次采集
            await asyncio.sleep(self._collection_interval.total_seconds())

    async def collect_once(self) -> CollectedData:
        """执行一次完整采集

        Returns:
            采集结果，同时发布DATA_COLLECTED事件
        """
        logger.info("Starting AI hotspot collection...")
        collected_at = datetime.now()

        # 并行采集各数据源
        tasks = []
        for collector in self._collectors:
            tasks.append(self._safe_collect(collector))

        results = await asyncio.gather(*tasks, return_exceptions=True)

        # 聚合结果
        all_topics = []
        all_low_fan_hits = []
        all_trends = {}
        source_stats = {}

        for collector, result in zip(self._collectors, results):
            source_name = getattr(collector, 'source_name', 'unknown')
            if isinstance(result, Exception):
                logger.warning("Collector %s failed: %s", source_name, result)
                source_stats[source_name] = 0
            else:
                all_topics.extend(result.get('hot_topics', []))
                all_low_fan_hits.extend(result.get('low_fan_hits', []))
                all_trends.update(result.get('search_trends', {}))
                source_stats[source_name] = len(result.get('hot_topics', []))

        # 去重（按title+source）
        seen = set()
        unique_topics = []
        for topic in all_topics:
            key = f"{topic.title}:{topic.source}"
            if key not in seen:
                seen.add(key)
                unique_topics.append(topic)

        data = CollectedData(
            hot_topics=unique_topics,
            low_fan_hits=all_low_fan_hits,
            search_trends=all_trends,
            collected_at=collected_at,
            source_stats=source_stats,
        )

        # 缓存采集结果（供API查询）
        self._last_collected_data = data

        # 发布事件
        await self._publish_collected(data)

        logger.info("Collection completed: %d topics from %d sources",
                    len(unique_topics), len(source_stats))

        return data

    async def _safe_collect(self, collector) -> dict:
        """安全采集（带异常处理）"""
        try:
            if asyncio.iscoroutinefunction(collector.collect):
                return await collector.collect()
            else:
                # 同步采集器在线程中执行
                loop = asyncio.get_event_loop()
                return await loop.run_in_executor(None, collector.collect)
        except Exception as e:
            logger.error("Collector failed: %s", e)
            return {'hot_topics': [], 'low_fan_hits': [], 'search_trends': {}}

    async def _publish_collected(self, data: CollectedData) -> None:
        """发布DATA_COLLECTED事件"""
        payload = {
            'hot_topics_count': len(data.hot_topics),
            'low_fan_hits_count': len(data.low_fan_hits),
            'source_stats': data.source_stats,
            'collected_at': data.collected_at.isoformat(),
            'topics': [
                {
                    'id': t.id,
                    'title': t.title,
                    'source': t.source,
                    'url': t.url,
                    'heat_score': t.heat_score,
                    'content': t.content[:200],  # 截断
                    'tags': t.tags,
                }
                for t in data.hot_topics[:20]  # 只传前20条
            ],
        }
        await self.publish_async(EventType.DATA_COLLECTED, payload)

    def handle_event(self, event: Event) -> None:
        """DataCollectionAgent不处理外部事件"""
        pass

    def add_collector(self, collector) -> None:
        """添加采集器"""
        self._collectors.append(collector)

    def get_stats(self) -> dict:
        """获取采集统计"""
        return {
            'is_running': self._is_running,
            'collectors_count': len(self._collectors),
            'interval_hours': self._collection_interval.total_seconds() / 3600,
        }
