"""DataSyncAgent 单元测试"""
import pytest
import asyncio
from app.agents.data_sync_agent import (
    DataSyncAgent, ContentMetrics, SyncResult, MockPlatformAdapter
)
from app.event_bus import EventType, Event


@pytest.fixture
def agent():
    return DataSyncAgent(config={})


class TestDataSyncAgent:
    def test_init(self, agent):
        assert agent.agent_id == "data_sync_agent"
        assert EventType.CONTENT_PUBLISHED in agent.subscribed_events
        assert agent.sync_interval.total_seconds() == 6 * 3600

    def test_handle_event_queues_topic(self, agent):
        """测试收到 CONTENT_PUBLISHED 后加入同步队列"""
        event = Event(
            type=EventType.CONTENT_PUBLISHED,
            payload={"topic_id": "t1", "platform": "douyin"}
        )
        agent.handle_event(event)
        assert len(agent._pending_sync) == 1
        assert agent._pending_sync[0]["topic_id"] == "t1"

    def test_add_adapter(self, agent):
        """测试添加适配器"""
        adapter = MockPlatformAdapter("xiaohongshu", {})
        agent.add_adapter(adapter)
        assert "xiaohongshu" in agent.adapters


class TestContentMetrics:
    def test_to_dict(self):
        m = ContentMetrics(
            topic_id="t1", platform="douyin",
            views=1000, likes=100, collects=50,
            comments=20, shares=10,
            ctr=0.05, engagement_rate=0.08, completion_rate=0.6,
        )
        d = m.to_dict()
        assert d["topic_id"] == "t1"
        assert d["views"] == 1000
        assert d["likes"] == 100
        assert d["ctr"] == 0.05

    def test_defaults(self):
        m = ContentMetrics(topic_id="t1", platform="douyin")
        assert m.views == 0
        assert m.ctr == 0.0


class TestDataSyncAgentScore:
    @pytest.fixture
    def agent(self):
        return DataSyncAgent(config={})

    def test_calculate_overall_score_excellent(self, agent):
        m = ContentMetrics(
            topic_id="t1", platform="douyin",
            views=50000, likes=5000, collects=2000,
            comments=500, shares=200,
            ctr=0.15, engagement_rate=0.12, completion_rate=0.85,
        )
        score = agent._calculate_overall_score(m)
        assert score >= 0.7

    def test_calculate_overall_score_poor(self, agent):
        m = ContentMetrics(
            topic_id="t2", platform="douyin",
            views=500, likes=10, collects=5,
            comments=2, shares=1,
            ctr=0.02, engagement_rate=0.02, completion_rate=0.2,
        )
        score = agent._calculate_overall_score(m)
        assert score < 0.5

    def test_determine_level(self, agent):
        m_good = ContentMetrics(topic_id="t1", platform="douyin",
                                views=50000, engagement_rate=0.12, ctr=0.15, completion_rate=0.85)
        assert agent._determine_level(m_good) == "excellent"

        m_poor = ContentMetrics(topic_id="t2", platform="douyin",
                                views=500, engagement_rate=0.02, ctr=0.02, completion_rate=0.2)
        assert agent._determine_level(m_poor) == "poor"

    def test_get_attribution_factors(self, agent):
        m = ContentMetrics(topic_id="t1", platform="douyin",
                           engagement_rate=0.12, ctr=0.12, completion_rate=0.75, views=20000)
        factors = agent._get_attribution_factors(m)
        assert len(factors) >= 3
        assert "high_engagement" in factors

    def test_get_attribution_average(self, agent):
        m = ContentMetrics(topic_id="t1", platform="douyin",
                           engagement_rate=0.03, ctr=0.03, completion_rate=0.4, views=1000)
        factors = agent._get_attribution_factors(m)
        assert "average_performance" in factors

    def test_get_recommendations(self, agent):
        m = ContentMetrics(topic_id="t1", platform="douyin",
                           ctr=0.03, completion_rate=0.4, engagement_rate=0.03)
        recs = agent._get_recommendations(m)
        assert len(recs) >= 2  # 低CTR和低完播都有建议

    def test_get_sync_stats(self, agent):
        stats = agent.get_sync_stats()
        assert stats["total_synced"] == 0
        assert stats["pending"] == 0
        assert stats["is_running"] is False


class TestMockPlatformAdapter:
    @pytest.mark.asyncio
    async def test_fetch_metrics(self):
        adapter = MockPlatformAdapter("test", {})
        metrics = await adapter.fetch_metrics("t1")
        assert metrics is not None
        assert metrics.topic_id == "t1"
        assert metrics.views > 0
        assert metrics.engagement_rate > 0

    def test_is_available(self):
        adapter = MockPlatformAdapter("test", {})
        assert adapter.is_available()


class TestRealMetricsPublishing:
    """v6 真实闭环：同步成功后必须发布 REAL_METRICS_COLLECTED"""

    @pytest.mark.asyncio
    async def test_sync_publishes_real_metrics(self, monkeypatch):
        """同步成功 → 发布 REAL_METRICS_COLLECTED（含真实指标）"""
        agent = DataSyncAgent(config={})
        agent.add_adapter(MockPlatformAdapter("douyin", {}))
        agent._pending_sync = [{
            "topic_id": "t1", "platform": "douyin",
            "published_at": None, "sync_count": 0,
        }]

        published = []
        monkeypatch.setattr(
            agent, "publish",
            lambda etype, payload: published.append((etype, payload)),
        )

        await agent._sync_all_pending()

        event_types = [t for t, _ in published]
        assert EventType.REAL_METRICS_COLLECTED in event_types, \
            "同步成功必须发布 REAL_METRICS_COLLECTED"

        for t, payload in published:
            if t == EventType.REAL_METRICS_COLLECTED:
                assert payload["topic_id"] == "t1"
                assert "metrics" in payload
                assert payload["metrics"]["views"] > 0
                assert payload["source"] == "data_sync_agent"
                assert "collected_at" in payload

    @pytest.mark.asyncio
    async def test_sync_still_publishes_feedback(self, monkeypatch):
        """兼容性：FEEDBACK_APPLIED 仍照常发布"""
        agent = DataSyncAgent(config={})
        agent.add_adapter(MockPlatformAdapter("douyin", {}))
        agent._pending_sync = [{
            "topic_id": "t1", "platform": "douyin",
            "published_at": None, "sync_count": 0,
        }]

        published = []
        monkeypatch.setattr(
            agent, "publish",
            lambda etype, payload: published.append((etype, payload)),
        )

        await agent._sync_all_pending()

        event_types = [t for t, _ in published]
        assert EventType.FEEDBACK_APPLIED in event_types

    @pytest.mark.asyncio
    async def test_no_metrics_no_real_metrics_event(self, monkeypatch):
        """同步失败/无指标 → 不发布 REAL_METRICS_COLLECTED"""
        agent = DataSyncAgent(config={})

        class UnavailableAdapter(MockPlatformAdapter):
            def is_available(self):
                return False

        agent.add_adapter(UnavailableAdapter("douyin", {}))
        agent._pending_sync = [{
            "topic_id": "t1", "platform": "douyin",
            "published_at": None, "sync_count": 0,
        }]

        published = []
        monkeypatch.setattr(
            agent, "publish",
            lambda etype, payload: published.append((etype, payload)),
        )

        await agent._sync_all_pending()

        event_types = [t for t, _ in published]
        assert EventType.REAL_METRICS_COLLECTED not in event_types