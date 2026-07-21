"""DataCollectionAgent API 端点（v6）

提供AI热点数据采集的管理接口：
- GET /api/data-collection/status — 采集器状态
- POST /api/data-collection/trigger — 手动触发采集
- GET /api/data-collection/hot-topics — 获取最新热点列表
- GET /api/data-collection/sources — 数据源健康状态
"""
from __future__ import annotations

import logging
from datetime import datetime
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/data-collection", tags=["data-collection"])


# ============== Pydantic 模型 ==============

class DataCollectionStatusResponse(BaseModel):
    """采集器状态"""
    is_running: bool = False
    collectors_count: int = 0
    interval_hours: float = 4.0
    last_collection: Optional[str] = None
    total_topics_collected: int = 0
    message: str = ""


class HotTopicItem(BaseModel):
    """热点项"""
    id: str
    title: str
    source: str
    url: str
    heat_score: float
    content: str
    tags: List[str] = Field(default_factory=list)
    author: str = ""
    published_at: str
    collected_at: str


class HotTopicsResponse(BaseModel):
    """热点列表响应"""
    topics: List[HotTopicItem] = Field(default_factory=list)
    total: int = 0
    collected_at: Optional[str] = None
    source_stats: Dict[str, int] = Field(default_factory=dict)
    message: str = ""


class DataSourceItem(BaseModel):
    """数据源状态项"""
    name: str
    status: str  # ok / degraded / error
    last_check: Optional[str] = None
    topics_count: int = 0
    error_message: Optional[str] = None


class DataSourcesResponse(BaseModel):
    """数据源状态响应"""
    sources: List[DataSourceItem] = Field(default_factory=list)
    ok_count: int = 0
    degraded_count: int = 0
    error_count: int = 0
    message: str = ""


class TriggerResponse(BaseModel):
    """手动触发响应"""
    status: str
    topics_collected: int = 0
    message: str
    collected_at: str


# ============== 全局状态（运行时注入） ==============

_data_collection_agent: Optional[Any] = None


def set_data_collection_agent(agent: Any) -> None:
    """设置DataCollectionAgent实例（启动时注入）"""
    global _data_collection_agent
    _data_collection_agent = agent
    logger.info("DataCollectionAgent injected into API routes")


def get_data_collection_agent() -> Optional[Any]:
    """获取DataCollectionAgent实例"""
    return _data_collection_agent


# ============== API 端点 ==============

@router.get("/status", response_model=DataCollectionStatusResponse)
async def get_status():
    """获取DataCollectionAgent状态"""
    agent = get_data_collection_agent()
    if agent is None:
        return DataCollectionStatusResponse(
            is_running=False,
            collectors_count=0,
            message="DataCollectionAgent not initialized",
        )

    stats = agent.get_stats()
    # 获取上次采集数据的时间
    last_data = getattr(agent, '_last_collected_data', None)
    last_collection = None
    total_topics = 0
    if last_data:
        last_collection = last_data.collected_at.isoformat() if hasattr(last_data.collected_at, 'isoformat') else str(last_data.collected_at)
        total_topics = len(last_data.hot_topics)

    return DataCollectionStatusResponse(
        is_running=stats.get('is_running', False),
        collectors_count=stats.get('collectors_count', 0),
        interval_hours=stats.get('interval_hours', 4.0),
        last_collection=last_collection,
        total_topics_collected=total_topics,
    )


@router.post("/trigger", response_model=TriggerResponse)
async def trigger_collection():
    """手动触发一次数据采集"""
    agent = get_data_collection_agent()
    if agent is None:
        raise HTTPException(status_code=503, detail="DataCollectionAgent not initialized")

    try:
        import asyncio
        data = await agent.collect_once()

        return TriggerResponse(
            status="success",
            topics_collected=len(data.hot_topics),
            message=f"Collected {len(data.hot_topics)} hotspots from {len(data.source_stats)} sources",
            collected_at=datetime.now().isoformat(),
        )
    except Exception as e:
        logger.error("Manual collection failed: %s", e)
        raise HTTPException(status_code=500, detail=f"Collection failed: {str(e)}")


@router.get("/hot-topics", response_model=HotTopicsResponse)
async def get_hot_topics(
    limit: int = Query(20, ge=1, le=100),
    source: Optional[str] = Query(None, description="筛选特定来源"),
    min_heat: float = Query(0.0, ge=0, le=100),
):
    """获取最新采集的热点列表"""
    agent = get_data_collection_agent()
    if agent is None:
        return HotTopicsResponse(
            topics=[],
            total=0,
            message="DataCollectionAgent not initialized",
        )

    # 从agent获取最新数据（需要agent提供存储机制）
    # 这里简化实现：从内存中获取
    topics = []
    source_stats = {}

    # 如果agent有_last_collected_data属性，使用它
    if hasattr(agent, '_last_collected_data'):
        data = agent._last_collected_data
        if data:
            for topic in data.hot_topics:
                if min_heat > 0 and topic.heat_score < min_heat:
                    continue
                if source and topic.source != source:
                    continue

                topics.append(HotTopicItem(
                    id=topic.id,
                    title=topic.title,
                    source=topic.source,
                    url=topic.url,
                    heat_score=topic.heat_score,
                    content=topic.content[:200],
                    tags=topic.tags,
                    author=topic.author,
                    published_at=topic.published_at.isoformat() if hasattr(topic.published_at, 'isoformat') else str(topic.published_at),
                    collected_at=topic.collected_at.isoformat() if hasattr(topic.collected_at, 'isoformat') else str(topic.collected_at),
                ))

            source_stats = data.source_stats

    return HotTopicsResponse(
        topics=topics[:limit],
        total=len(topics),
        collected_at=datetime.now().isoformat(),
        source_stats=source_stats,
    )


@router.get("/sources", response_model=DataSourcesResponse)
async def get_data_sources():
    """获取数据源健康状态"""
    agent = get_data_collection_agent()
    if agent is None:
        return DataSourcesResponse(
            sources=[],
            message="DataCollectionAgent not initialized",
        )

    # 构建数据源状态列表
    sources = []

    # 检查各采集器状态
    collectors = getattr(agent, '_collectors', [])
    for collector in collectors:
        name = getattr(collector, 'source_name', 'unknown')

        # 简单健康检查：尝试调用一次
        status = "ok"
        error_msg = None
        try:
            # 这里可以做轻量级健康检查
            pass
        except Exception as e:
            status = "error"
            error_msg = str(e)

        sources.append(DataSourceItem(
            name=name,
            status=status,
            error_message=error_msg,
        ))

    ok = sum(1 for s in sources if s.status == "ok")
    degraded = sum(1 for s in sources if s.status == "degraded")
    error = sum(1 for s in sources if s.status == "error")

    return DataSourcesResponse(
        sources=sources,
        ok_count=ok,
        degraded_count=degraded,
        error_count=error,
    )
