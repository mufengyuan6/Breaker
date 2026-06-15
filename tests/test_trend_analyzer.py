"""TrendAnalyzer 单元测试"""
import pytest
from datetime import datetime, timedelta
from app.agents.trend_analyzer import TrendAnalyzer, TrendSignal
from app.event_bus import EventType


@pytest.fixture
def analyzer():
    return TrendAnalyzer(config={})


class TestTrendAnalyzer:
    def test_init(self, analyzer):
        assert analyzer.agent_id == "trend_analyzer"
        assert EventType.DATA_COLLECTED in analyzer.subscribed_events
        assert analyzer.spike_threshold == 0.5
        assert analyzer.rising_threshold == 0.2

    def test_analyze_new_topic(self, analyzer):
        """测试新话题分析"""
        topic = {
            "topic_id": "t1",
            "keyword": "Claude 3.7",
            "score": 75.0,
            "source": "twitter",
        }
        analysis = analyzer._analyze_trend(topic, datetime.now().isoformat())

        assert analysis.keyword == "Claude 3.7"
        assert analysis.overall_trend in ("hot", "rising", "stable")
        assert 0 <= analysis.trend_score <= 1
        assert len(analysis.signals) == 1
        assert analysis.signals[0].trend == "new"

    def test_analyze_rising_topic(self, analyzer):
        """测试上升趋势"""
        now = datetime.now()
        keyword = "AI Agent"

        # 添加历史数据
        analyzer._update_history(keyword, now - timedelta(hours=8), 40.0)
        analyzer._update_history(keyword, now - timedelta(hours=4), 55.0)

        topic = {
            "topic_id": "t2",
            "keyword": keyword,
            "score": 70.0,
            "source": "github",
        }
        analysis = analyzer._analyze_trend(topic, now.isoformat())

        assert analysis.overall_trend == "rising"
        assert analysis.trend_score >= 0.6
        assert analysis.signals[0].trend == "rising"

    def test_analyze_spiking_topic(self, analyzer):
        """测试飙升话题"""
        now = datetime.now()
        keyword = "GPT-5"

        # 添加历史数据（大幅上升）
        analyzer._update_history(keyword, now - timedelta(hours=4), 30.0)

        topic = {
            "topic_id": "t3",
            "keyword": keyword,
            "score": 80.0,
            "source": "twitter",
        }
        analysis = analyzer._analyze_trend(topic, now.isoformat())

        # 30 -> 80，变化率 166%，超过 spike_threshold 0.5
        assert analysis.signals[0].trend == "spiking"
        assert analysis.overall_trend == "hot"
        assert analysis.recommendation == "立即跟进"

    def test_analyze_falling_topic(self, analyzer):
        """测试下降趋势"""
        now = datetime.now()
        keyword = "旧模型"

        analyzer._update_history(keyword, now - timedelta(hours=4), 80.0)

        topic = {
            "topic_id": "t4",
            "keyword": keyword,
            "score": 50.0,
            "source": "hackernews",
        }
        analysis = analyzer._analyze_trend(topic, now.isoformat())

        assert analysis.signals[0].trend == "falling"
        assert analysis.overall_trend == "cooling"
        assert analysis.recommendation == "放弃"

    def test_get_trending_keywords(self, analyzer):
        """测试获取trending关键词"""
        now = datetime.now()
        analyzer._update_history("AI1", now - timedelta(hours=4), 40.0)
        analyzer._update_history("AI1", now, 70.0)
        analyzer._update_history("AI2", now - timedelta(hours=4), 60.0)
        analyzer._update_history("AI2", now, 65.0)

        trending = analyzer.get_trending_keywords()
        assert len(trending) >= 1
        assert trending[0]["keyword"] == "AI1"
        assert trending[0]["change_rate"] > 0

    def test_get_spiking_keywords(self, analyzer):
        """测试获取飙升词"""
        now = datetime.now()
        analyzer._update_history("Spike1", now - timedelta(hours=4), 20.0)
        analyzer._update_history("Spike1", now, 60.0)

        spiking = analyzer.get_spiking_keywords()
        assert len(spiking) >= 1
        assert spiking[0]["keyword"] == "Spike1"
        assert spiking[0]["spike_rate"] > 0.5

    def test_history_limit(self, analyzer):
        """测试历史数据限制"""
        now = datetime.now()
        keyword = "Test"

        # 添加超过限制的历史数据
        for i in range(15):
            analyzer._update_history(keyword, now - timedelta(hours=i), float(i))

        history = analyzer.get_history(keyword)
        assert len(history) <= analyzer._max_history
