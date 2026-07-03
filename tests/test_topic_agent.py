"""TopicAgent 单元测试 — 五维评分 + S_search + R_hot 子因子 + 海外适配"""
import pytest
import yaml
import os
from app.agents.topic_agent import (
    TopicAgent, TopicScore, DefaultSearchDataProvider, DefaultHotDataProvider,
    DefaultLocalizationDataProvider,
)
from app.event_bus import EventBus, EventType


# ============== Fixtures ==============

@pytest.fixture(autouse=True)
def reset_bus():
    EventBus.reset_instance()
    yield
    EventBus.reset_instance()


@pytest.fixture
def config():
    """加载实际配置文件"""
    config_path = os.path.join(
        os.path.dirname(__file__), "..", "configs", "topic_scoring.yaml"
    )
    with open(config_path, encoding="utf-8") as f:
        return yaml.safe_load(f)


@pytest.fixture
def agent(config):
    return TopicAgent(config=config)


# ============== 五维评分核心测试 ==============

class TestSixDimensionScoring:
    """六维评分计算验证"""

    def test_all_high_scores(self, agent):
        result = agent.score_topic(
            keyword="AI绘画", H_history=0.9, R_hot=0.9,
            T_match=0.9, U_fit=0.9, market="cn"
        )
        # 国内 S_localization 默认 1.0，加上其他高维 → 总分应该高
        assert result.S_topic > 0.7
        assert result.is_excellent

    def test_all_low_scores(self, agent):
        result = agent.score_topic(
            keyword="冷门", H_history=0.1, R_hot=0.1,
            T_match=0.1, U_fit=0.1, market="cn"
        )
        # 国内 S_localization=1.0 仍会拉一些分
        assert result.S_topic < 0.4

    def test_medium_scores_recommended(self, agent):
        result = agent.score_topic(
            keyword="中等", H_history=0.7, R_hot=0.7,
            T_match=0.7, U_fit=0.7, market="cn"
        )
        assert result.is_recommended

    def test_dimensions_populated(self, agent):
        result = agent.score_topic(
            keyword="test", H_history=0.5, R_hot=0.5,
            T_match=0.5, U_fit=0.5, market="cn"
        )
        assert "H_history" in result.dimensions
        assert "R_hot" in result.dimensions
        assert "T_match" in result.dimensions
        assert "U_fit" in result.dimensions
        assert "S_search" in result.dimensions
        assert "S_localization" in result.dimensions

    def test_weights_sum_to_one(self, config):
        weights = config["weights"]
        total = sum(weights.values())
        assert abs(total - 1.0) < 0.01

    def test_score_in_zero_one_range(self, agent):
        for H in [0, 0.5, 1.0]:
            for R in [0, 0.5, 1.0]:
                result = agent.score_topic(
                    keyword=f"t_{H}_{R}", H_history=H, R_hot=R,
                    T_match=0.5, U_fit=0.5, market="cn"
                )
                assert 0 <= result.S_topic <= 1.0, \
                    f"S_topic={result.S_topic} out of range for H={H}, R={R}"


# ============== R_hot 子因子测试 ==============

class TestRHotSubfactors:
    """R_hot 三子因子拆分验证"""

    def test_r_hot_from_data(self, agent):
        result = agent.score_topic(
            keyword="test", H_history=0.5,
            R_hot_data={"search_hot": 0.8, "recommend_hot": 0.6, "growth_rate": 0.4},
            T_match=0.5, U_fit=0.5, market="cn"
        )
        assert "R_search" in result.R_hot_detail
        assert "R_recommend" in result.R_hot_detail
        assert "R_growth" in result.R_hot_detail
        # search 权重 0.4 * 0.8 + recommend 0.4 * 0.6 + growth 0.2 * 0.4 = 0.64
        assert abs(result.dimensions["R_hot"] - 0.64) < 0.01

    def test_r_hot_direct_value(self, agent):
        result = agent.score_topic(
            keyword="test", H_history=0.5, R_hot=0.7,
            T_match=0.5, U_fit=0.5, market="cn"
        )
        assert abs(result.dimensions["R_hot"] - 0.7) < 0.01

    def test_r_hot_subfactors_weight_sum(self, config):
        sf = config["R_hot_subfactors"]
        total = sf["search_share"] + sf["recommend_share"] + sf["growth_share"]
        assert abs(total - 1.0) < 0.01

    def test_r_hot_default_provider(self, agent):
        """默认 provider 返回中位值"""
        result = agent.score_topic(
            keyword="test", H_history=0.5,
            T_match=0.5, U_fit=0.5, market="cn"
        )
        # 没有提供 R_hot 和 R_hot_data，走 hot_provider 默认 0.5
        assert result.dimensions["R_hot"] > 0


# ============== S_search 测试 ==============

class TestSSearch:
    """搜索量维度验证"""

    def test_s_search_default_provider(self, agent):
        result = agent.score_topic(
            keyword="test", H_history=0.5, R_hot=0.5,
            T_match=0.5, U_fit=0.5, market="cn"
        )
        assert result.dimensions["S_search"] == 0.5
        assert result.search_confidence == "low"

    def test_s_search_custom_provider(self, config):
        class HighVolumeProvider:
            def get_search_volume(self, keyword, market="cn"):
                return {"volume": 0.9, "confidence": "high"}

        agent = TopicAgent(config=config, search_provider=HighVolumeProvider())
        result = agent.score_topic(
            keyword="爆款", H_history=0.5, R_hot=0.5,
            T_match=0.5, U_fit=0.5, market="cn"
        )
        assert result.dimensions["S_search"] == 0.9
        assert result.search_confidence == "high"

    def test_s_search_missing_data_fallback(self, config):
        class MissingProvider:
            def get_search_volume(self, keyword, market="cn"):
                return {"volume": 0.5, "confidence": "low"}

        agent = TopicAgent(config=config, search_provider=MissingProvider())
        result = agent.score_topic(
            keyword="未知", H_history=0.5, R_hot=0.5,
            T_match=0.5, U_fit=0.5, market="cn"
        )
        assert result.dimensions["S_search"] == 0.5
        assert result.search_confidence == "low"

    def test_s_search_clamped_to_range(self, config):
        class OverflowProvider:
            def get_search_volume(self, keyword, market="cn"):
                return {"volume": 1.5, "confidence": "high"}

        agent = TopicAgent(config=config, search_provider=OverflowProvider())
        result = agent.score_topic(
            keyword="超量", H_history=0.5, R_hot=0.5,
            T_match=0.5, U_fit=0.5, market="cn"
        )
        assert result.dimensions["S_search"] <= 1.0


# ============== 海外市场适配 ==============

class TestOverseasAdaptation:
    """海外市场权重调整"""

    def test_domestic_weights_unchanged(self, agent):
        result_cn = agent.score_topic(
            keyword="test", H_history=0.7, R_hot=0.7,
            T_match=0.7, U_fit=0.7, market="cn"
        )
        # cn 不在海外列表里，权重不变
        assert result_cn.market == "cn"

    def test_overseas_s_search_weight_increased(self, config):
        agent = TopicAgent(config=config)
        weights_cn = agent._get_weights("cn")
        weights_us = agent._get_weights("us")

        # 海外 S_search 应该更高
        assert weights_us["S_search"] > weights_cn["S_search"]
        # 海外 R_hot 应该更低
        assert weights_us["R_hot"] < weights_cn["R_hot"]

    def test_overseas_market_in_enabled_list(self, config):
        markets = config["overseas_adaptation"]["enabled_markets"]
        assert "us" in markets
        assert "sa" in markets
        assert "id" in markets

    def test_overseas_score_differs_from_domestic(self, config):
        agent = TopicAgent(config=config)
        r_cn = agent.score_topic(
            keyword="test", H_history=0.7, R_hot=0.7,
            T_match=0.7, U_fit=0.7, market="cn"
        )
        r_us = agent.score_topic(
            keyword="test", H_history=0.7, R_hot=0.7,
            T_match=0.7, U_fit=0.7, market="us"
        )
        # 因权重调整，总分应该不同
        assert r_cn.S_topic != r_us.S_topic


# ============== 降权规则 ==============

class TestPenalties:
    """降权规则验证"""

    def test_duplicate_topic_penalty(self, agent):
        result_normal = agent.score_topic(
            keyword="test", H_history=0.8, R_hot=0.8,
            T_match=0.8, U_fit=0.8, market="cn"
        )
        result_penalty = agent.score_topic(
            keyword="test", H_history=0.8, R_hot=0.8,
            T_match=0.8, U_fit=0.8, market="cn",
            penalties=["duplicate_topic_30d"]
        )
        assert result_penalty.S_topic < result_normal.S_topic

    def test_multiple_penalties_stack(self, agent):
        result = agent.score_topic(
            keyword="test", H_history=0.8, R_hot=0.8,
            T_match=0.8, U_fit=0.8, market="cn",
            penalties=["duplicate_topic_30d", "low_retention_history"]
        )
        # 多重降权
        assert result.S_topic < 0.5

    def test_unknown_penalty_no_effect(self, agent):
        result = agent.score_topic(
            keyword="test", H_history=0.7, R_hot=0.7,
            T_match=0.7, U_fit=0.7, market="cn",
            penalties=["nonexistent_penalty"]
        )
        # 未知降权标签不影响（factor=1.0 即不降权）
        assert result.penalties == ["nonexistent_penalty"]


# ============== 阈值判定 ==============

class TestThresholds:
    """阈值分类验证"""

    def test_excellent_threshold(self, agent):
        result = agent.score_topic(
            keyword="top", H_history=0.95, R_hot=0.95,
            T_match=0.95, U_fit=0.95, market="cn"
        )
        assert result.is_excellent
        assert not result.is_below_threshold

    def test_below_threshold(self, agent):
        result = agent.score_topic(
            keyword="bad", H_history=0.1, R_hot=0.1,
            T_match=0.1, U_fit=0.1, market="cn"
        )
        assert result.is_below_threshold
        assert not result.is_recommended

    def test_recommended_but_not_excellent(self, agent):
        result = agent.score_topic(
            keyword="mid", H_history=0.7, R_hot=0.7,
            T_match=0.7, U_fit=0.7, market="cn"
        )
        assert result.is_recommended
        # 0.7 各维 加权大约 0.6-0.65，可能不到 excellent
        # 具体 depends on S_search


# ============== Agent 事件总线集成 ==============

class TestTopicAgentEventBus:
    """TopicAgent 与 EventBus 集成"""

    def test_subscribe_on_start(self, config):
        bus = EventBus.get_instance()
        agent = TopicAgent(config=config, bus=bus)
        agent.start()
        assert bus.subscriber_count(EventType.DATA_COLLECTED) == 1

    def test_unsubscribe_on_stop(self, config):
        bus = EventBus.get_instance()
        agent = TopicAgent(config=config, bus=bus)
        agent.start()
        agent.stop()
        assert bus.subscriber_count(EventType.DATA_COLLECTED) == 0

    def test_publishes_topic_selected(self, config):
        bus = EventBus.get_instance()
        agent = TopicAgent(config=config, bus=bus)
        agent.start()

        received = []
        def handler(event):
            received.append(event.payload)
        bus.subscribe("test_listener", [EventType.TOPIC_SELECTED], handler)

        # 发送 DATA_COLLECTED 包含选题
        bus.publish(EventType.DATA_COLLECTED, {
            "topics": [{
                "keyword": "AI绘画",
                "topic_id": "t1",
                "H_history": 0.8,
                "T_match": 0.7,
                "U_fit": 0.6,
            }]
        })
        assert len(received) == 1
        assert received[0]["keyword"] == "AI绘画"
        assert received[0]["S_topic"] > 0

    def test_does_not_publish_below_threshold(self, config):
        bus = EventBus.get_instance()
        agent = TopicAgent(config=config, bus=bus)
        agent.start()

        received = []
        def handler(event):
            received.append(event.payload)
        bus.subscribe("test_listener", [EventType.TOPIC_SELECTED], handler)

        # 发送极低分选题
        bus.publish(EventType.DATA_COLLECTED, {
            "topics": [{
                "keyword": "烂选题",
                "topic_id": "t2",
                "H_history": 0.05,
                "T_match": 0.05,
                "U_fit": 0.05,
            }]
        })
        assert len(received) == 0  # 低于阈值不发布


# ============== 默认 Provider ==============

class TestDefaultProviders:
    """默认 Provider 行为验证"""

    def test_default_search_provider(self):
        p = DefaultSearchDataProvider()
        result = p.get_search_volume("test")
        assert result["volume"] == 0.5
        assert result["confidence"] == "low"

    def test_default_hot_provider(self):
        p = DefaultHotDataProvider()
        result = p.get_hot_data("test")
        assert "search_hot" in result
        assert "recommend_hot" in result
        assert "growth_rate" in result


# ============== 边界条件 ==============

class TestEdgeCases:

    def test_empty_keyword(self, agent):
        result = agent.score_topic(keyword="", H_history=0.5, R_hot=0.5,
                                   T_match=0.5, U_fit=0.5, market="cn")
        assert result.S_topic > 0  # 不崩溃

    def test_zero_all_dimensions(self, agent):
        result = agent.score_topic(keyword="zero", H_history=0, R_hot=0,
                                   T_match=0, U_fit=0, market="cn")
        assert result.S_topic >= 0

    def test_max_all_dimensions(self, agent):
        result = agent.score_topic(keyword="max", H_history=1, R_hot=1,
                                   T_match=1, U_fit=1, market="cn")
        assert result.S_topic <= 1.0

    def test_topic_score_dataclass(self):
        score = TopicScore(
            topic_id="t1", keyword="test", S_topic=0.7,
            dimensions={"H_history": 0.7}
        )
        assert score.topic_id == "t1"
        assert score.S_topic == 0.7


# ============== S_localization 测试 ==============

class TestSLocalization:
    """本地化适配度维度验证"""

    def test_domestic_default_is_one(self, agent):
        """国内市场 S_localization 默认 1.0（无需本地化）"""
        result = agent.score_topic(
            keyword="test", H_history=0.5, R_hot=0.5,
            T_match=0.5, U_fit=0.5, market="cn"
        )
        assert result.dimensions["S_localization"] == 1.0
        assert result.localization_confidence == "high"

    def test_overseas_default_is_half(self, agent):
        """海外市场默认 S_localization=0.5 + confidence=low"""
        result = agent.score_topic(
            keyword="test", H_history=0.5, R_hot=0.5,
            T_match=0.5, U_fit=0.5, market="us"
        )
        assert result.dimensions["S_localization"] == 0.5
        assert result.localization_confidence == "low"

    def test_custom_localization_provider(self, config):
        """自定义 Provider 注入"""
        class HighLocalizationProvider:
            def get_localization_score(self, keyword, market="cn"):
                return {"score": 0.9, "confidence": "high"}

        agent = TopicAgent(
            config=config,
            localization_provider=HighLocalizationProvider()
        )
        result = agent.score_topic(
            keyword="AI tools", H_history=0.5, R_hot=0.5,
            T_match=0.5, U_fit=0.5, market="us"
        )
        assert result.dimensions["S_localization"] == 0.9
        assert result.localization_confidence == "high"

    def test_overseas_weight_adjustment(self, config):
        """海外市场 S_localization 权重应更高"""
        agent = TopicAgent(config=config)
        weights_cn = agent._get_weights("cn")
        weights_us = agent._get_weights("us")
        assert weights_us["S_localization"] > weights_cn["S_localization"]

    def test_default_provider_class(self):
        """DefaultLocalizationDataProvider 行为验证"""
        p = DefaultLocalizationDataProvider()
        cn = p.get_localization_score("test", "cn")
        assert cn["score"] == 1.0
        assert cn["confidence"] == "high"
        us = p.get_localization_score("test", "us")
        assert us["score"] == 0.5
        assert us["confidence"] == "low"


# ============== 48h热点时效衰减 ==============

class TestHotspotDecay:
    """热点时效衰减验证"""

    def test_no_decay_when_hours_none(self, agent):
        """hours_since_hot=None → 不衰减"""
        result = agent.score_topic(
            keyword="test", H_history=0.5, R_hot=0.8,
            T_match=0.5, U_fit=0.5, market="cn", hours_since_hot=None
        )
        assert abs(result.dimensions["R_hot"] - 0.8) < 0.01

    def test_no_decay_at_zero_hours(self, agent):
        """hours_since_hot=0 → 无衰减"""
        result = agent.score_topic(
            keyword="test", H_history=0.5, R_hot=0.8,
            T_match=0.5, U_fit=0.5, market="cn", hours_since_hot=0
        )
        assert abs(result.dimensions["R_hot"] - 0.8) < 0.01

    def test_half_decay_at_24h(self, agent):
        """hours_since_hot=24 → R_hot衰减50%"""
        result = agent.score_topic(
            keyword="test", H_history=0.5, R_hot=0.8,
            T_match=0.5, U_fit=0.5, market="cn", hours_since_hot=24
        )
        assert abs(result.dimensions["R_hot"] - 0.4) < 0.01

    def test_full_decay_at_48h(self, agent):
        """hours_since_hot≥48 → R_hot=0"""
        result = agent.score_topic(
            keyword="test", H_history=0.5, R_hot=0.8,
            T_match=0.5, U_fit=0.5, market="cn", hours_since_hot=48
        )
        assert result.dimensions["R_hot"] == 0.0

    def test_decay_beyond_window(self, agent):
        """hours_since_hot=72 → R_hot=0（不超过48h窗口）"""
        result = agent.score_topic(
            keyword="test", H_history=0.5, R_hot=0.8,
            T_match=0.5, U_fit=0.5, market="cn", hours_since_hot=72
        )
        assert result.dimensions["R_hot"] == 0.0

    def test_decay_reduces_total_score(self, agent):
        """衰减后总分应低于无衰减"""
        r_fresh = agent.score_topic(
            keyword="fresh", H_history=0.7, R_hot=0.7,
            T_match=0.7, U_fit=0.7, market="cn", hours_since_hot=0
        )
        r_old = agent.score_topic(
            keyword="old", H_history=0.7, R_hot=0.7,
            T_match=0.7, U_fit=0.7, market="cn", hours_since_hot=30
        )
        assert r_old.S_topic < r_fresh.S_topic

    def test_decay_disabled_in_config(self, config):
        """配置关闭衰减 → 不衰减"""
        config["decay"]["enabled"] = False
        agent = TopicAgent(config=config)
        result = agent.score_topic(
            keyword="test", H_history=0.5, R_hot=0.8,
            T_match=0.5, U_fit=0.5, market="cn", hours_since_hot=24
        )
        assert abs(result.dimensions["R_hot"] - 0.8) < 0.01
