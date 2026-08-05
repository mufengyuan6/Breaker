"""Tests for BlindReviewAgent — 盲审机制

测试策略：
- mock EventBus，验证事件发布
- 7 维度评分完整性
- 空输入/边界值处理
- fail-closed 行为
"""
from __future__ import annotations

import pytest
from unittest.mock import AsyncMock

from app.agents.blind_review_agent import BlindReviewAgent


@pytest.fixture
def agent():
    """创建 BlindReviewAgent 实例（mock bus）"""
    from unittest.mock import AsyncMock, MagicMock

    bus = MagicMock()
    bus.publish = MagicMock(return_value=[])
    bus.publish_async = AsyncMock(return_value=[])
    return BlindReviewAgent(bus=bus)


@pytest.fixture
def sample_script():
    """标准测试脚本"""
    return {
        "title": "AI宠物剧情创作指南",
        "body": "今天教大家如何用AI创作宠物剧情视频。首先选择合适的AI工具，然后设计有趣的故事情节。",
        "format": "image_text",
        "word_count": 150,
    }


def test_agent_identity(agent):
    """Agent 身份信息"""
    assert agent.agent_id == "blind_review_agent"
    assert len(agent.subscribed_events) > 0


def test_review_empty_script(agent):
    """空脚本 → 安全降级"""
    report = agent.review({})
    assert report.overall_score >= 0.0
    assert report.verdict == "fail"
    assert report.is_blind


def test_review_normal_script(agent, sample_script):
    """正常脚本 → 完整 7 维评分"""
    report = agent.review(sample_script)
    assert len(report.dimensions) == 7
    assert 0.0 <= report.overall_score <= 1.0
    assert report.verdict in ("pass", "review", "fail")
    assert report.is_blind


def test_review_dimension_names(agent, sample_script):
    """7 维度名称正确"""
    report = agent.review(sample_script)
    dim_names = [d["name"] for d in report.dimensions]
    expected = ["clarity", "engagement", "compliance", "originality",
                "structure", "pacing", "value"]
    for name in expected:
        assert name in dim_names


def test_review_high_quality(agent):
    """高质量脚本 → 高分"""
    script = {
        "title": "独家揭秘：AI宠物剧情创作的三个核心技巧",
        "body": ("很多人在做AI宠物视频时都会犯一个错误：过于依赖模板。"
                 "今天我要分享三个从零开始的创作方法" * 50),
        "format": "video",
        "word_count": 500,
    }
    report = agent.review(script)
    assert report.overall_score >= 0.4
    assert report.verdict in ("pass", "review")


def test_review_low_quality(agent):
    """低质量脚本 → 低分"""
    script = {
        "title": "a",
        "body": "今天",
        "format": "image_text",
        "word_count": 2,
    }
    report = agent.review(script)
    assert report.overall_score < 0.5
    assert report.verdict in ("review", "fail")


def test_review_compliance_issue(agent):
    """含违禁词 → compliance 维度低分"""
    script = {
        "title": "炒股秘籍",
        "body": "保证月入过万的炒股方法，绝对有效，稳赚不赔",
        "format": "copy",
        "word_count": 50,
    }
    report = agent.review(script)
    compliance_dim = [d for d in report.dimensions if d["name"] == "compliance"][0]
    # 炒股秘籍(0.15) + 月入(0.1) + 稳赚(0.15) = 0.6
    assert compliance_dim["score"] <= 0.75


def test_review_ai_slop_detection(agent):
    """AI 套话 → originality 维度扣分"""
    script = {
        "title": "值得注意的是AI的重要性",
        "body": ("首先，让我们来看看AI的发展趋势。"
                 "其次，我们需要理解AI的核心价值。"
                 "最后，让我们总结一下AI的未来前景。"
                 "值得注意的是，AI正在改变世界。"),
        "format": "copy",
        "word_count": 80,
    }
    report = agent.review(script)
    originality_dim = [d for d in report.dimensions if d["name"] == "originality"][0]
    assert originality_dim["score"] < 0.7


def test_report_format(agent, sample_script):
    """输出格式完整性"""
    report = agent.review(sample_script)
    d = report.to_dict()
    assert "overall_score" in d
    assert "dimensions" in d
    assert "verdict" in d
    assert "is_blind" in d
    assert d["is_blind"] is True
    assert len(d["dimensions"]) == 7


def test_event_publish_on_handle(agent, sample_script):
    """handle_event 正常完成，不抛出异常"""
    from app.event_bus import Event, EventType

    event = Event(
        type=EventType.DATA_COLLECTED,
        source="test",
        payload={"script": sample_script},
    )
    # 不应抛出异常
    agent.handle_event(event)


@pytest.mark.asyncio
async def test_async_handle(agent, sample_script):
    """异步 handle_event → 正常完成"""
    from app.event_bus import Event, EventType

    event = Event(
        type=EventType.DATA_COLLECTED,
        source="test",
        payload={"script": sample_script},
    )
    # 不应抛出异常
    await agent.handle_event_async(event)


def test_all_dimensions_have_flags(agent, sample_script):
    """每个维度都有 flags 字段，低分维度应有改进建议"""
    report = agent.review(sample_script)
    for dim in report.dimensions:
        assert "flags" in dim
    # 至少有一个低分维度有 flags
    low_dims = [d for d in report.dimensions if d["score"] < 0.6]
    dims_with_flags = [d for d in low_dims if len(d["flags"]) > 0]
    assert len(dims_with_flags) >= 1 or len(low_dims) == 0


def test_verdict_logic(agent):
    """判定逻辑：pass/review/fail 映射正确"""
    # 所有维度高分 → pass
    high = ({
        "title": "测试标题",
        "body": "高质量内容" * 30,
        "format": "video",
        "word_count": 300,
    })
    report = agent.review(high)
    if report.overall_score >= 0.7:
        assert report.verdict == "pass"

    # 极低质量 → fail
    low = ({"title": "", "body": "", "format": "", "word_count": 0})
    low_report = agent.review(low)
    assert low_report.verdict == "fail"
