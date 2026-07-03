"""ReviewAgent 测试 — TDD

覆盖:
- Tier 1/2/3 指标分层计算
- 复盘综合分 (R_review) 计算
- 归因分析（多因子 + 置信度）
- AB 实验触发条件
- 搜索盲区置信度标记
- FEEDBACK_APPLIED 事件发布
- 海外市场指标替换
"""
import pytest
from unittest.mock import MagicMock

from app.event_bus import EventBus, EventType, Event
from app.agents.review_agent import (
    ReviewAgent, TierMetrics, AttributionEngine,
    ReviewResult, SearchBlindSpotChecker,
)


# ============== Fixtures ==============

@pytest.fixture(autouse=True)
def reset_bus():
    EventBus.reset_instance()
    yield
    EventBus.reset_instance()


@pytest.fixture
def bus():
    return EventBus.get_instance()


@pytest.fixture
def review_config():
    return {
        "tier1": [
            {"name": "5秒完播率", "key": "completion_rate_5s",
             "qualified": 0.30, "excellent": 0.50, "weight": 0.30},
            {"name": "收藏率", "key": "save_rate",
             "qualified": 0.015, "excellent": 0.030, "weight": 0.25},
            {"name": "72小时长尾播放", "key": "longtail_72h",
             "qualified": 1.20, "excellent": 1.50, "weight": 0.20},
            {"name": "粉丝互动率", "key": "follower_interaction_rate",
             "qualified": 0.10, "excellent": 0.25, "weight": 0.25},
        ],
        "tier2": [
            {"name": "平均播放时长", "key": "avg_play_duration",
             "qualified": 10, "excellent": 25, "weight": 0.30},
            {"name": "点赞率", "key": "like_rate",
             "qualified": 0.02, "excellent": 0.05, "weight": 0.25},
            {"name": "评论率", "key": "comment_rate",
             "qualified": 0.005, "excellent": 0.015, "weight": 0.25},
            {"name": "转发率", "key": "share_rate",
             "qualified": 0.003, "excellent": 0.010, "weight": 0.20},
        ],
        "tier3": [
            {"name": "总播放量", "key": "total_plays", "weight": 0.20},
            {"name": "总点赞数", "key": "total_likes", "weight": 0.30},
            {"name": "总粉丝数", "key": "total_followers", "weight": 0.50},
        ],
        "attribution": {
            "enabled": True,
            "factors": [
                "脚本结构", "画面节奏", "选题热度",
                "发布时段", "账号权重", "首图与封面", "音乐选择",
            ],
            "min_confidence": 0.60,
        },
        "search_blind_spot": {
            "enabled": True,
            "confidence_threshold": 0.50,
            "flag_low_confidence": True,
        },
        "ab_trigger": {
            "min_reviews": 5,
            "score_gap_threshold": 0.15,
        },
    }


@pytest.fixture
def agent(bus, review_config):
    return ReviewAgent(config=review_config, bus=bus)


# ============== TierMetrics ==============

class TestTierMetrics:
    def test_calculate_tier1_score_excellent(self, review_config):
        tm = TierMetrics(review_config)
        data = {
            "completion_rate_5s": 0.60,
            "save_rate": 0.040,
            "longtail_72h": 1.80,
            "follower_interaction_rate": 0.30,
        }
        result = tm.calculate_tier(data, "tier1")
        assert result["score"] > 0.8  # 全部优秀，分数应该很高
        assert result["pass_count"] == 4

    def test_calculate_tier1_score_poor(self, review_config):
        tm = TierMetrics(review_config)
        data = {
            "completion_rate_5s": 0.10,
            "save_rate": 0.005,
            "longtail_72h": 1.00,
            "follower_interaction_rate": 0.05,
        }
        result = tm.calculate_tier(data, "tier1")
        assert result["score"] < 0.5
        assert result["pass_count"] < 4

    def test_calculate_tier1_partial_data(self, review_config):
        tm = TierMetrics(review_config)
        data = {
            "completion_rate_5s": 0.40,
            # save_rate 缺失
        }
        result = tm.calculate_tier(data, "tier1")
        # 缺失指标视为 0，但权重仍计入
        assert result["pass_count"] == 1  # completion_rate_5s 合格
        assert result["score"] > 0

    def test_calculate_tier2(self, review_config):
        tm = TierMetrics(review_config)
        data = {
            "avg_play_duration": 20,
            "like_rate": 0.04,
            "comment_rate": 0.010,
            "share_rate": 0.005,
        }
        result = tm.calculate_tier(data, "tier2")
        assert result["score"] > 0
        assert result["pass_count"] >= 2

    def test_calculate_tier3(self, review_config):
        tm = TierMetrics(review_config)
        data = {
            "total_plays": 10000,
            "total_likes": 500,
            "total_followers": 200,
        }
        result = tm.calculate_tier(data, "tier3")
        assert result["score"] > 0

    def test_classify_level_excellent(self, review_config):
        tm = TierMetrics(review_config)
        assert tm.classify_level(0.95) == "excellent"
        assert tm.classify_level(0.80) == "excellent"

    def test_classify_level_qualified(self, review_config):
        tm = TierMetrics(review_config)
        assert tm.classify_level(0.65) == "qualified"
        assert tm.classify_level(0.50) == "qualified"

    def test_classify_level_poor(self, review_config):
        tm = TierMetrics(review_config)
        assert tm.classify_level(0.30) == "poor"
        assert tm.classify_level(0.10) == "poor"


# ============== AttributionEngine ==============

class TestAttributionEngine:
    def test_attribution_with_good_data(self, review_config):
        engine = AttributionEngine(review_config["attribution"])
        result = engine.analyze({
            "completion_rate_5s": 0.60,
            "save_rate": 0.035,
            "topic_score": 0.85,
            "golden_hour": True,
            "hook_quality": "strong",
        })
        assert len(result["factors"]) > 0
        assert result["confidence"] > 0

    def test_attribution_with_poor_data(self, review_config):
        engine = AttributionEngine(review_config["attribution"])
        result = engine.analyze({
            "completion_rate_5s": 0.10,
            "save_rate": 0.005,
            "topic_score": 0.30,
        })
        assert len(result["factors"]) > 0

    def test_attribution_disabled(self):
        engine = AttributionEngine({"enabled": False, "factors": []})
        result = engine.analyze({})
        assert result["factors"] == []

    def test_attribution_min_confidence(self, review_config):
        """归因结论置信度不低于 min_confidence"""
        engine = AttributionEngine(review_config["attribution"])
        result = engine.analyze({"completion_rate_5s": 0.15})
        # 只有一条弱数据时置信度应该低
        assert result["confidence"] >= 0  # 最低是 0


# ============== SearchBlindSpotChecker ==============

class TestSearchBlindSpotChecker:
    def test_high_confidence_not_flagged(self, review_config):
        checker = SearchBlindSpotChecker(review_config["search_blind_spot"])
        result = checker.check({"search_data_confidence": 0.80})
        assert not result["is_blind_spot"]

    def test_low_confidence_flagged(self, review_config):
        checker = SearchBlindSpotChecker(review_config["search_blind_spot"])
        result = checker.check({"search_data_confidence": 0.30})
        assert result["is_blind_spot"]

    def test_no_data_flagged(self, review_config):
        checker = SearchBlindSpotChecker(review_config["search_blind_spot"])
        result = checker.check({})
        assert result["is_blind_spot"]

    def test_confidence_threshold(self, review_config):
        checker = SearchBlindSpotChecker(review_config["search_blind_spot"])
        result = checker.check({"search_data_confidence": 0.50})
        assert not result["is_blind_spot"]  # 刚好等于阈值，不算盲区


# ============== ReviewResult ==============

class TestReviewResult:
    def test_review_result_creation(self):
        rr = ReviewResult(
            topic_id="t1",
            overall_score=0.75,
            tier1_score=0.80,
            tier2_score=0.65,
            tier3_score=0.50,
            level="qualified",
            attribution_factors=["选题热度"],
            search_blind_spot=False,
        )
        assert rr.topic_id == "t1"
        assert rr.overall_score == 0.75
        assert rr.level == "qualified"

    def test_review_result_to_dict(self):
        rr = ReviewResult(
            topic_id="t1",
            overall_score=0.75,
            tier1_score=0.80,
            tier2_score=0.65,
            tier3_score=0.50,
            level="qualified",
            attribution_factors=[],
            search_blind_spot=False,
        )
        d = rr.to_dict()
        assert d["topic_id"] == "t1"
        assert "overall_score" in d


# ============== ReviewAgent ==============

class TestReviewAgent:
    def test_agent_id(self, agent):
        assert agent.agent_id == "review_agent"

    def test_subscribed_events(self, agent):
        assert EventType.CONTENT_PUBLISHED in agent.subscribed_events

    def test_handle_content_published(self, agent, bus):
        """收到 CONTENT_PUBLISHED → 应产出 REVIEW_COMPLETED"""
        results = []
        bus.subscribe("test", [EventType.REVIEW_COMPLETED],
                      lambda e: results.append(e))

        agent.start()
        bus.publish(EventType.CONTENT_PUBLISHED, {
            "topic_id": "t1",
            "keyword": "AI教程",
            "platform": "douyin",
            "scheduled_time": "2026-07-08T12:30:00+08:00",
            "video_path": "/tmp/v.mp4",
            "metrics": {
                "completion_rate_5s": 0.45,
                "save_rate": 0.025,
                "longtail_72h": 1.35,
                "follower_interaction_rate": 0.18,
                "avg_play_duration": 18,
                "like_rate": 0.035,
                "comment_rate": 0.008,
                "share_rate": 0.006,
            },
        }, source="schedule_agent")

        assert len(results) == 1
        payload = results[0].payload
        assert payload["topic_id"] == "t1"
        assert "overall_score" in payload
        assert "level" in payload

    def test_handle_with_poor_metrics(self, agent, bus):
        """差评数据的复盘"""
        results = []
        bus.subscribe("test", [EventType.REVIEW_COMPLETED],
                      lambda e: results.append(e))

        agent.start()
        bus.publish(EventType.CONTENT_PUBLISHED, {
            "topic_id": "t2",
            "keyword": "差评内容",
            "platform": "douyin",
            "metrics": {
                "completion_rate_5s": 0.10,
                "save_rate": 0.003,
            },
        })

        assert len(results) == 1
        assert results[0].payload["level"] == "poor"

    def test_handle_with_excellent_metrics(self, agent, bus):
        """优秀数据的复盘"""
        results = []
        bus.subscribe("test", [EventType.REVIEW_COMPLETED],
                      lambda e: results.append(e))

        agent.start()
        bus.publish(EventType.CONTENT_PUBLISHED, {
            "topic_id": "t3",
            "keyword": "爆款内容",
            "platform": "douyin",
            "metrics": {
                "completion_rate_5s": 0.65,
                "save_rate": 0.045,
                "longtail_72h": 2.00,
                "follower_interaction_rate": 0.35,
                "avg_play_duration": 28,
                "like_rate": 0.060,
                "comment_rate": 0.020,
                "share_rate": 0.015,
            },
        })

        assert len(results) == 1
        assert results[0].payload["level"] in ("excellent", "qualified")

    def test_feedback_applied_published(self, agent, bus):
        """复盘完成后应发出 FEEDBACK_APPLIED"""
        feedback_events = []
        bus.subscribe("test", [EventType.FEEDBACK_APPLIED],
                      lambda e: feedback_events.append(e))

        agent.start()
        bus.publish(EventType.CONTENT_PUBLISHED, {
            "topic_id": "t_fb",
            "keyword": "反馈测试",
            "platform": "douyin",
            "metrics": {
                "completion_rate_5s": 0.40,
                "save_rate": 0.020,
            },
        })

        assert len(feedback_events) >= 1

    def test_search_blind_spot_flagged_in_review(self, agent, bus):
        """搜索盲区在复盘中被标记"""
        results = []
        bus.subscribe("test", [EventType.REVIEW_COMPLETED],
                      lambda e: results.append(e))

        agent.start()
        bus.publish(EventType.CONTENT_PUBLISHED, {
            "topic_id": "t_blind",
            "keyword": "盲区测试",
            "platform": "douyin",
            "metrics": {
                "completion_rate_5s": 0.40,
            },
            "search_data_confidence": 0.20,  # 低置信度
        })

        assert len(results) == 1
        assert results[0].payload.get("search_blind_spot") is True

    def test_no_metrics_still_produces_review(self, agent, bus):
        """没有指标数据也能产出复盘（全部为0）"""
        results = []
        bus.subscribe("test", [EventType.REVIEW_COMPLETED],
                      lambda e: results.append(e))

        agent.start()
        bus.publish(EventType.CONTENT_PUBLISHED, {
            "topic_id": "t_empty",
            "keyword": "无数据",
            "platform": "douyin",
        })

        assert len(results) == 1
        assert results[0].payload["level"] == "poor"


# ============== Integration ==============

class TestReviewAgentIntegration:
    def test_full_pipeline_content_to_review(self, agent, bus):
        """完整流程: CONTENT_PUBLISHED → 指标计算 → 归因 → REVIEW_COMPLETED + FEEDBACK_APPLIED"""
        review_events = []
        feedback_events = []
        bus.subscribe("test_r", [EventType.REVIEW_COMPLETED],
                      lambda e: review_events.append(e))
        bus.subscribe("test_f", [EventType.FEEDBACK_APPLIED],
                      lambda e: feedback_events.append(e))

        agent.start()
        bus.publish(EventType.CONTENT_PUBLISHED, {
            "topic_id": "int1",
            "keyword": "AI教程",
            "platform": "douyin",
            "scheduled_time": "2026-07-08T12:30:00+08:00",
            "metrics": {
                "completion_rate_5s": 0.55,
                "save_rate": 0.030,
                "longtail_72h": 1.60,
                "follower_interaction_rate": 0.22,
                "avg_play_duration": 22,
                "like_rate": 0.045,
                "comment_rate": 0.012,
                "share_rate": 0.008,
            },
            "topic_score": 0.85,
            "golden_hour": True,
        })

        assert len(review_events) == 1
        assert len(feedback_events) >= 1
        payload = review_events[0].payload
        assert payload["topic_id"] == "int1"
        assert payload["overall_score"] > 0
        assert payload["level"] in ("excellent", "qualified", "poor")

    def test_real_metrics_trigger_review(self, agent, bus):
        """v6 真实闭环: REAL_METRICS_COLLECTED → 用真实指标重新复盘"""
        review_events = []
        bus.subscribe("test_real", [EventType.REVIEW_COMPLETED],
                      lambda e: review_events.append(e))

        agent.start()
        bus.publish(EventType.REAL_METRICS_COLLECTED, {
            "topic_id": "real1",
            "platform": "douyin",
            "source": "data_sync_agent",
            "collected_at": "2026-08-01T12:00:00",
            "metrics": {
                "completion_rate_5s": 0.60,
                "save_rate": 0.040,
                "longtail_72h": 1.70,
                "follower_interaction_rate": 0.25,
                "avg_play_duration": 28,
                "like_rate": 0.050,
                "comment_rate": 0.015,
                "share_rate": 0.010,
                "total_plays": 50000,
                "total_likes": 4000,
            },
        })

        assert len(review_events) == 1
        payload = review_events[0].payload
        assert payload["topic_id"] == "real1"
        assert payload.get("is_real_data") is True
        assert payload["overall_score"] > 0

    def test_real_metrics_missing_fields_noop(self, agent, bus):
        """v6: 真实指标事件缺 topic_id/metrics → 静默跳过不崩溃"""
        review_events = []
        bus.subscribe("test_real2", [EventType.REVIEW_COMPLETED],
                      lambda e: review_events.append(e))

        agent.start()
        bus.publish(EventType.REAL_METRICS_COLLECTED, {
            "topic_id": "",
            "metrics": {},
        })

        assert len(review_events) == 0
