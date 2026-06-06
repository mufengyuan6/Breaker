"""DataCollectionAgent + AIHotspotCollector 测试"""
import pytest
import asyncio
from datetime import datetime
from unittest.mock import MagicMock, AsyncMock

from app.agents.data_collection_agent import (
    DataCollectionAgent, HotTopic, CollectedData
)
from app.data.collector_ai_hotspots import AIHotspotCollector
from app.event_bus import EventType


class TestAIHotspotCollector:
    """AI热点采集器测试"""

    def test_collector_initialization(self):
        """测试采集器初始化"""
        collector = AIHotspotCollector()
        assert collector.source_name == "ai_hotspots"
        assert collector.proxy_url == "http://127.0.0.1:7890"

    def test_is_ai_related(self):
        """测试AI相关度判断"""
        collector = AIHotspotCollector()

        # 应该识别的内容
        assert collector._is_ai_related("GPT-4新功能发布")
        assert collector._is_ai_related("AI绘画教程入门")
        assert collector._is_ai_related("Claude 3.5 update")

        # 不应该识别的内容
        assert not collector._is_ai_related("今天天气真好")
        assert not collector._is_ai_related("美食探店推荐")

    def test_is_tutorial(self):
        """测试教程判断"""
        collector = AIHotspotCollector()

        assert collector._is_tutorial("3步入门AI绘画教程")
        assert collector._is_tutorial("保姆级GPT使用指南")
        assert not collector._is_tutorial("今天OpenAI发布了新模型")

    def test_extract_tags(self):
        """测试标签提取"""
        collector = AIHotspotCollector()

        tags = collector._extract_tags("ChatGPT教程：如何用Claude做Agent")
        assert "ChatGPT" in tags or "GPT" in tags
        assert "Claude" in tags

    def test_parse_github_trending_empty(self):
        """测试GitHub解析（空HTML）"""
        collector = AIHotspotCollector()
        repos = collector._parse_github_trending("")
        assert repos == []


class TestDataCollectionAgent:
    """DataCollectionAgent测试"""

    @pytest.fixture
    def agent(self):
        return DataCollectionAgent()

    @pytest.fixture
    def mock_collector(self):
        """模拟采集器"""
        collector = MagicMock()
        collector.source_name = "mock"
        collector.collect = MagicMock(return_value={
            'hot_topics': [
                HotTopic(
                    id="test_1",
                    title="Test AI Tutorial",
                    source="mock",
                    url="http://example.com",
                    heat_score=80.0,
                    content="Test content",
                    published_at=datetime.now(),
                    collected_at=datetime.now(),
                    tags=["AI", "教程"],
                )
            ],
            'low_fan_hits': [],
            'search_trends': {'AI': 80.0},
        })
        return collector

    def test_agent_initialization(self, agent):
        """测试Agent初始化"""
        assert agent.agent_id == "data_collection_agent"
        assert agent.subscribed_events == []
        assert not agent._is_running

    def test_add_collector(self, agent, mock_collector):
        """测试添加采集器"""
        agent.add_collector(mock_collector)
        assert len(agent._collectors) == 1

    def test_get_stats(self, agent):
        """测试统计信息"""
        stats = agent.get_stats()
        assert stats['is_running'] is False
        assert stats['collectors_count'] == 0
        assert stats['interval_hours'] == 4.0

    @pytest.mark.asyncio
    async def test_collect_once(self, agent, mock_collector):
        """测试单次采集"""
        agent.add_collector(mock_collector)

        # 模拟EventBus
        agent._bus = MagicMock()
        agent._bus.publish_async = AsyncMock()

        data = await agent.collect_once()

        assert isinstance(data, CollectedData)
        assert len(data.hot_topics) == 1
        assert data.hot_topics[0].title == "Test AI Tutorial"
        assert data.source_stats['mock'] == 1

        # 验证事件发布
        agent._bus.publish_async.assert_called_once()
        call_args = agent._bus.publish_async.call_args
        assert call_args[0][0] == EventType.DATA_COLLECTED

    @pytest.mark.asyncio
    async def test_safe_collect_error(self, agent):
        """测试采集异常处理"""
        bad_collector = MagicMock()
        bad_collector.collect = MagicMock(side_effect=Exception("Network error"))

        result = await agent._safe_collect(bad_collector)

        assert result['hot_topics'] == []
        assert result['low_fan_hits'] == []

    @pytest.mark.asyncio
    async def test_scheduler_lifecycle(self, agent):
        """测试调度器生命周期"""
        # 启动
        await agent.start_scheduler()
        assert agent._is_running
        assert agent._scheduler_task is not None

        # 停止
        await agent.stop_scheduler()
        assert not agent._is_running


@pytest.mark.integration
class TestIntegration:
    """集成测试（需要网络）"""

    @pytest.mark.asyncio
    async def test_real_collector(self):
        """测试真实采集（可选）"""
        # 注意：此测试需要代理和网络
        collector = AIHotspotCollector()

        # 只测试GitHub（最稳定）
        try:
            items = collector._collect_github()
            assert isinstance(items, list)
        except Exception as e:
            pytest.skip(f"Network unavailable: {e}")
