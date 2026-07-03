"""pipeline 编排层测试

验证点:
1. build_agents 构建四 Agent 并接入 bus
2. run_once 跑通国内链路(dry_run), 各阶段事件计数正确
3. run_once 海外合规拦截 → production_failed + 无 content_published
4. health_check 返回死信信息与 ok 标志
5. drain_dead_letters 导出并清空死信
"""
from __future__ import annotations

import pytest

from app.event_bus import EventBus, EventType
from app.pipeline import (
    build_agents, run_once, health_check, drain_dead_letters, _default_seed,
)
from app.overseas.compliance import ComplianceFilter


@pytest.fixture
def configs():
    return {
        "topic": {"min_score_threshold": 0.6},
        "templates": {
            "templates": [
                {"name": "AI工具教程_标准", "enabled": True,
                 "render_engine": "video_generator", "duration_range": {"min": 15, "max": 30},
                 "structure": ["hook", "body", "cta"]},
            ],
            "render_engine_mapping": {"video_generator": ["AI工具教程_标准"]},
        },
        "markets": {
            "domestic": {
                "douyin": {"enabled": True, "timezone": "Asia/Shanghai",
                           "golden_hours": ["12:00-14:00", "19:00-22:00"],
                           "max_daily_posts": 3},
            },
            "overseas": {},
        },
        "review": {"min_sample_size": 2},
    }


def test_build_agents(configs):
    bus = EventBus.get_instance()
    agents = build_agents(configs, bus=bus, dry_run=True)
    # 五核心 Agent + v6 四数据层 Agent
    assert set(agents.keys()) == {
        "topic", "produce", "schedule", "review", "knowledge",
        "data_collection", "strategy", "trend", "data_sync",
    }


def test_run_once_domestic_dry_run(configs):
    bus = EventBus.get_instance()
    bus.reset_instance()
    bus = EventBus.get_instance()
    summary = run_once(configs, dry_run=True, bus=bus)
    assert summary["topics_in"] == 1
    assert summary["topic_selected"] == 1
    assert summary["production_completed"] == 1
    assert summary["content_published"] == 1
    assert summary["review_completed"] == 1
    assert summary["dead_letters"] == 0
    assert summary["published_platforms"] == ["douyin"]


def test_run_once_overseas_blocked_by_compliance(configs):
    bus = EventBus.get_instance()
    bus.reset_instance()
    bus = EventBus.get_instance()
    # 宽松合规过滤器会放行 us/sea/india, 但 gulf 是默认 blocklist 含 bikini
    cf = ComplianceFilter(config={"dress_blocklist": {"gulf": ["bikini"]}})
    from app.overseas.market_registry import MarketRegistry
    registry = MarketRegistry()
    seed = {
        "keyword": "summer", "topic_id": "blk", "H_history": 0.9, "R_hot": 0.9,
        "T_match": 0.9, "U_fit": 0.9, "market": "gulf", "platform": "tiktok",
        "description": "wear a bikini", "penalties": [],
    }
    summary = run_once(
        configs, dry_run=True, topic_seeds=[seed], bus=bus,
        compliance_filter=cf, market_registry=registry,
    )
    assert summary["production_failed"] == 1
    assert summary["content_published"] == 0


def test_health_check(configs):
    bus = EventBus.get_instance()
    bus.reset_instance()
    bus = EventBus.get_instance()
    run_once(configs, dry_run=True, bus=bus)
    h = health_check(bus=bus)
    assert h["dead_letters"] == 0
    assert h["ok"] is True
    assert "content_published" in h["events_seen"]


def test_drain_dead_letters(configs):
    bus = EventBus.get_instance()
    bus.reset_instance()
    bus = EventBus.get_instance()

    def bad(event):
        raise RuntimeError("boom")
    bus.subscribe("bad", [EventType.DATA_COLLECTED], bad)
    bus.publish(EventType.DATA_COLLECTED, {"topics": [_default_seed()]})

    drained = drain_dead_letters(bus=bus)
    assert len(drained) == 1
    assert drained[0]["error_type"] == "RuntimeError"
    assert bus.dead_letter_count() == 0


class TestReviewScoringWiring:
    """回归：ReviewAgent 必须拿到 review_weights 配置，否则复盘恒为 0 分

    build_agents 曾把 configs.get('review', {}) 传给 ReviewAgent，
    但真实配置键是 'review_weights'，导致 TierMetrics 无定义、分数全 0。
    """

    def test_review_produces_nonzero_score_with_real_configs(self):
        from app.cli.main import load_all_configs
        cfgs = load_all_configs("configs")
        # 前置条件：真实配置必须含 review_weights
        assert "review_weights" in cfgs and cfgs["review_weights"]

        bus = EventBus.get_instance()
        bus.reset_instance()
        bus = EventBus.get_instance()
        captured = []
        bus.subscribe(
            "spy", [EventType.REVIEW_COMPLETED],
            lambda e: captured.append(e.payload),
        )
        run_once(cfgs, dry_run=True, bus=bus)
        assert captured, "应有 REVIEW_COMPLETED 事件"
        review = captured[0]
        assert review["overall_score"] > 0, \
            "复盘分数必须 > 0，ReviewAgent 未正确加载 review_weights 配置"
        assert review["tier1_score"] > 0
        assert review["level"] != "poor" or review["overall_score"] >= 0.6

    def test_review_agent_gets_real_config(self):
        """build_agents 传给 ReviewAgent 的配置必须非空且含 tier 定义"""
        from app.cli.main import load_all_configs
        cfgs = load_all_configs("configs")
        bus = EventBus.get_instance()
        bus.reset_instance()
        bus = EventBus.get_instance()
        agents = build_agents(cfgs, bus=bus, dry_run=True)
        review_cfg = agents["review"].config
        assert "tier1" in review_cfg, "ReviewAgent config 缺少 tier1 定义"
        assert "tier2" in review_cfg
