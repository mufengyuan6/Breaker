"""数据采集器协议 — 所有 Collector 的统一接口

设计决策:
- 用 Protocol（结构化子类型）而非 ABC，因为采集器可以是第三方库的薄包装
- 所有方法返回 dict，不依赖外部类型
- 异步方法用 async def，同步采集器可以套一层
"""
from __future__ import annotations

from typing import Protocol, Optional, runtime_checkable


@runtime_checkable
class DataCollector(Protocol):
    """数据采集器协议

    所有数据采集器必须实现:
    - collect_hot_topics: 采集热门话题
    - collect_keyword_data: 采集关键词数据
    - collect_account_data: 采集账号数据
    - source_name: 数据源名称
    """

    source_name: str

    def collect_hot_topics(
        self,
        category: str = "",
        limit: int = 20,
    ) -> list[dict]:
        """采集热门话题

        Args:
            category: 类目筛选（如"美食"/"科技"）
            limit: 返回数量上限

        Returns:
            话题列表，每项含 name, heat_score, trend, category 等
        """
        ...

    def collect_keyword_data(
        self,
        keyword: str,
        platform: str = "douyin",
    ) -> Optional[dict]:
        """采集关键词搜索数据

        Args:
            keyword: 搜索关键词
            platform: 目标平台

        Returns:
            关键词数据，含 search_volume, competition, trend 等；无数据返回 None
        """
        ...

    def collect_account_data(
        self,
        account_id: str,
    ) -> Optional[dict]:
        """采集账号运营数据

        Args:
            account_id: 账号 ID

        Returns:
            账号数据，含 followers, avg_plays, engagement_rate 等；无数据返回 None
        """
        ...


@runtime_checkable
class AsyncDataCollector(Protocol):
    """异步数据采集器协议（用于 Playwright 等异步采集）"""

    source_name: str

    async def collect_hot_topics(
        self,
        category: str = "",
        limit: int = 20,
    ) -> list[dict]:
        ...

    async def collect_keyword_data(
        self,
        keyword: str,
        platform: str = "douyin",
    ) -> Optional[dict]:
        ...

    async def collect_account_data(
        self,
        account_id: str,
    ) -> Optional[dict]:
        ...
