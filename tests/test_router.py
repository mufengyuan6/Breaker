"""Router 测试（同步路由决策）— 模块已废弃，测试保留兼容性验证"""
from __future__ import annotations

import warnings

import pytest

from app.router import AgentRouter, TopicData, _resolve_agent_routing


# AgentRouter 已废弃，所有测试需过滤 DeprecationWarning
@pytest.fixture(autouse=True)
def suppress_deprecation():
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", DeprecationWarning)
        yield


def test_routing_domestic_douyin():
    key = _resolve_agent_routing(
        TopicData(name="cat", description="", category="pets", heat_score=80),
        platform="douyin", region="cn"
    )
    assert key == "douyin.domestic"


def test_routing_overseas_tiktok():
    key = _resolve_agent_routing(
        TopicData(name="cat", description="", category="pets", heat_score=80),
        platform="tiktok", region="us"
    )
    assert key == "tiktok.overseas"


def test_routing_overseas_unknown_region():
    # region 不在海外列表中 → 回退到 domestic
    key = _resolve_agent_routing(
        TopicData(name="cat", description="", category="pets", heat_score=80),
        platform="douyin", region="jp"
    )
    assert key == "douyin.domestic"


def test_router_select_agent_returns_topic_for_new_topic():
    router = AgentRouter()
    topic = TopicData(name="cat", description="", category="pets", heat_score=80, proceed_to="topic")
    agent_type = router.select_agent(topic, platform="douyin", region="cn")
    assert agent_type == "topic"


def test_router_select_agent_proceed_to_override():
    router = AgentRouter()
    topic = TopicData(name="cat", description="", category="pets", heat_score=80)
    topic.proceed_to = "produce"  # 动态标记
    agent_type = router.select_agent(topic, platform="douyin", region="cn")
    assert agent_type == "produce"


def test_router_with_collector_enriches_topic():
    class MockCollector:
        source_name = "mock"

        async def collect_category_trend(self, category, days=30):
            return {"daily_trend": []}

    router = AgentRouter(topics_collector=MockCollector())
    topic = TopicData(name="cat", description="", category="pets", heat_score=80)
    enriched = router._enrich_with_tracker(topic, platform="douyin", region="cn")
    assert enriched.proc.get("source") == "mock"
    assert enriched.proc.get("platform_tag") == "douyin"


@pytest.mark.asyncio
async def test_router_orchestrate_pipeline_without_collector():
    router = AgentRouter()
    bus = None  # 使用 EventBus 单例
    result = await router.orchestrate_pipeline(
        {"name": "cat", "heat_score": 90, "category": "pets"},
        platform="douyin", region="cn", bus=bus
    )
    assert result["success"] is True
    assert result["platform"] == "douyin"
    assert result["region"] == "cn"