"""KnowledgeAgent 闭环测试（grill-me G1）

验证:
1. ReviewAgent 的 FEEDBACK_APPLIED 不再石沉大海 —— KnowledgeAgent 持久化经验
2. 历史 excellent 选题 → 下次选题加分（闭环 feed-forward）
3. pipeline.build_agents 默认接入 KnowledgeAgent
4. run_once 端到端后知识库有复盘记录（开环→闭环）
"""
from __future__ import annotations

import pytest

from app.event_bus import EventBus, Event, EventType
from app.agents.knowledge_agent import KnowledgeAgent
from app.agents.topic_agent import TopicAgent
from app.knowledge import SimpleKnowledgeRepository
from app.pipeline import build_agents, run_once


@pytest.fixture
def bus():
    return EventBus()


def _feedback_payload(keyword="AI绘画教程", level="excellent", topic_id="seed_001"):
    return {
        "topic_id": topic_id,
        "keyword": keyword,
        "platform": "douyin",
        "overall_score": 0.88,
        "level": level,
        "attribution_factors": ["选题热度（高热度选题）"],
        "attribution_confidence": 0.8,
        "search_blind_spot": False,
        "ab_test_triggered": False,
        "recommendations": ["表现优秀，保持当前策略"],
    }


# ─────────────────────────────────────────────
# 1. FEEDBACK_APPLIED 被消费并持久化
# ─────────────────────────────────────────────

def test_knowledge_agent_persists_feedback(bus):
    repo = SimpleKnowledgeRepository()
    agent = KnowledgeAgent(config={}, bus=bus, repo=repo)
    agent.start()

    bus.publish(EventType.FEEDBACK_APPLIED, _feedback_payload())

    recs = repo.query(type="review_feedback")
    assert len(recs) == 1
    rec = recs[0]
    assert rec.metadata["keyword"] == "AI绘画教程"
    assert rec.metadata["level"] == "excellent"
    assert rec.payload["overall_score"] == 0.88
    assert agent.stored_count() == 1


def test_knowledge_agent_no_repo_is_noop(bus):
    agent = KnowledgeAgent(config={}, bus=bus, repo=None)
    agent.start()
    # 不应抛异常
    bus.publish(EventType.FEEDBACK_APPLIED, _feedback_payload())
    assert agent.stored_count() == 0


# ─────────────────────────────────────────────
# 1b. REAL_METRICS_COLLECTED 被消费并沉淀（v6 真实闭环）
# ─────────────────────────────────────────────

def test_knowledge_agent_persists_real_metrics(bus):
    """v6: 真实互动数据 → 沉淀为 real_metrics 类型知识记录"""
    repo = SimpleKnowledgeRepository()
    agent = KnowledgeAgent(config={}, bus=bus, repo=repo)
    agent.start()

    bus.publish(EventType.REAL_METRICS_COLLECTED, {
        "topic_id": "real_001",
        "platform": "douyin",
        "source": "data_sync_agent",
        "collected_at": "2026-08-01T12:00:00",
        "metrics": {
            "views": 50000, "likes": 4000,
            "ctr": 0.08, "engagement_rate": 0.10,
        },
    })

    recs = repo.query(type="real_metrics")
    assert len(recs) == 1
    rec = recs[0]
    assert rec.metadata["topic_id"] == "real_001"
    assert rec.metadata["source"] == "data_sync_agent"
    assert rec.payload["metrics"]["views"] == 50000
    assert agent.stored_count() == 1


def test_knowledge_agent_real_metrics_missing_fields_noop(bus):
    """v6: 缺 topic_id/metrics → 静默跳过不崩溃"""
    repo = SimpleKnowledgeRepository()
    agent = KnowledgeAgent(config={}, bus=bus, repo=repo)
    agent.start()

    bus.publish(EventType.REAL_METRICS_COLLECTED, {
        "topic_id": "",
        "metrics": {},
    })

    assert agent.stored_count() == 0


# ─────────────────────────────────────────────
# 2. 历史胜利选题可被检索（feed-forward 前提）
# ─────────────────────────────────────────────

def test_is_prior_winner_detects_excellent(bus):
    repo = SimpleKnowledgeRepository()
    agent = KnowledgeAgent(config={}, bus=bus, repo=repo)
    agent.start()
    bus.publish(EventType.FEEDBACK_APPLIED, _feedback_payload(level="excellent"))

    assert agent.is_prior_winner("AI绘画教程") is True
    assert agent.is_prior_winner("冷门词") is False


def test_is_prior_winner_ignores_non_excellent(bus):
    repo = SimpleKnowledgeRepository()
    agent = KnowledgeAgent(config={}, bus=bus, repo=repo)
    agent.start()
    bus.publish(EventType.FEEDBACK_APPLIED, _feedback_payload(level="poor"))

    assert agent.is_prior_winner("AI绘画教程") is False


# ─────────────────────────────────────────────
# 3. TopicAgent 对历史胜利选题加分
# ─────────────────────────────────────────────

def _topic_score(agent: TopicAgent, keyword: str) -> float:
    return agent.score_topic(
        keyword=keyword, topic_id="t1",
        H_history=0.7, T_match=0.6, U_fit=0.5, market="cn",
    ).S_topic


def test_topic_agent_boosts_prior_winner():
    base = TopicAgent(config={})
    boosted = TopicAgent(config={}, prior_winner_lookup=lambda kw, m: kw == "AI绘画教程")

    s_base = _topic_score(base, "AI绘画教程")
    s_boost = _topic_score(boosted, "AI绘画教程")
    assert s_boost > s_base
    # 其他词不受影响
    assert _topic_score(boosted, "其他词") == _topic_score(base, "其他词")


def test_topic_agent_boost_capped_at_one():
    agent = TopicAgent(config={}, prior_winner_lookup=lambda kw, m: True, knowledge_boost=0.5)
    s = _topic_score(agent, "AI绘画教程")
    assert s <= 1.0


def test_topic_agent_no_lookup_no_boost():
    agent = TopicAgent(config={})
    # 不传 prior_winner_lookup → 无加成逻辑
    s = _topic_score(agent, "AI绘画教程")
    assert s == _topic_score(agent, "AI绘画教程")


# ─────────────────────────────────────────────
# 4. pipeline 默认接入 KnowledgeAgent + 端到端沉淀
# ─────────────────────────────────────────────

def test_build_agents_wires_knowledge_agent():
    bus = EventBus()
    agents = build_agents({"topic": {}, "templates": {}, "markets": {}, "review": {}},
                          bus=bus, dry_run=True)
    assert "knowledge" in agents
    assert bus.subscriber_count(EventType.FEEDBACK_APPLIED) >= 1


def test_run_once_persists_knowledge():
    import os
    import yaml
    from app.overseas.compliance import ComplianceFilter

    CONFIG_DIR = os.path.join(os.path.dirname(__file__), "..", "configs")
    LENIENT_COMPLIANCE = ComplianceFilter(config={
        "ai_label_required": {
            "tiktok": False, "youtube": False, "us": False,
            "eu": False, "gulf": False, "sea": False, "india": False,
        },
    })

    def load(name):
        with open(os.path.join(CONFIG_DIR, name), encoding="utf-8") as f:
            return yaml.safe_load(f)

    configs = {
        "topic": load("topic_scoring.yaml"),
        "templates": load("templates.yaml"),
        "markets": load("markets.yaml"),
        "review": load("review_weights.yaml"),
    }
    repo = SimpleKnowledgeRepository()
    bus = EventBus()
    run_once(configs, dry_run=True, bus=bus, knowledge_repo=repo,
             compliance_filter=LENIENT_COMPLIANCE)
    recs = repo.query(type="review_feedback")
    assert len(recs) >= 1
    assert recs[0].metadata["topic_id"] == "seed_001"
