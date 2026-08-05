"""Tests for LowFanHitBoost — 低粉爆款同款加分组件

测试策略：
- 零外部依赖
- 覆盖：爆款匹配、热度加成、空输入、边界值、跨平台
"""
from __future__ import annotations

import pytest
from datetime import datetime, timedelta

from app.agents.low_fan_hit_boost import LowFanHitBoost, LowFanHit


@pytest.fixture
def booster():
    return LowFanHitBoost()


def test_empty_hits(booster):
    """无低粉爆款数据 → 加成 0"""
    result = booster.calculate_boost(keyword="AI绘画", hits=[])
    assert result.boost_score == 0.0
    assert result.matched_hits == []


def test_exact_match(booster):
    """关键词与爆款标题完全匹配 → 高加成"""
    hits = [
        LowFanHit(
            id="hit1", title="AI绘画入门保姆级教程", platform="抖音",
            author="小美", author_followers=5000, likes=50000,
            content="AI绘画从零开始", url="https://example.com/1",
            published_at=datetime.now() - timedelta(days=2),
        )
    ]
    result = booster.calculate_boost(keyword="AI绘画入门保姆级教程", hits=hits)
    assert result.boost_score >= 0.7
    assert len(result.matched_hits) == 1


def test_partial_match(booster):
    """关键词与爆款标题部分匹配 → 中等加成"""
    hits = [
        LowFanHit(
            id="hit2", title="用AI绘画做宠物头像", platform="小红书",
            author="小王", author_followers=3000, likes=20000,
            content="AI绘画宠物头像教程", url="https://example.com/2",
            published_at=datetime.now() - timedelta(days=5),
        )
    ]
    result = booster.calculate_boost(keyword="AI绘画", hits=hits)
    assert 0.3 <= result.boost_score <= 0.9
    assert len(result.matched_hits) >= 1


def test_no_match(booster):
    """关键词与任何爆款不匹配 → 加成 0"""
    hits = [
        LowFanHit(
            id="hit3", title="美食制作教程", platform="抖音",
            author="大厨", author_followers=2000, likes=30000,
            content="红烧肉教程", url="https://example.com/3",
            published_at=datetime.now() - timedelta(days=1),
        )
    ]
    result = booster.calculate_boost(keyword="AI绘画", hits=hits)
    assert result.boost_score < 0.3
    assert result.matched_hits == []


def test_multiple_hits(booster):
    """多个匹配爆款 → 叠加加成（有上限）"""
    hits = [
        LowFanHit(
            id=f"hit{i}", title=f"AI绘画教程{i}", platform="抖音",
            author=f"作者{i}", author_followers=5000, likes=10000,
            content=f"AI绘画教程{i}", url=f"https://example.com/{i}",
            published_at=datetime.now() - timedelta(days=i),
        )
        for i in range(5)
    ]
    result = booster.calculate_boost(keyword="AI绘画教程", hits=hits)
    assert result.boost_score >= 0.5
    assert len(result.matched_hits) >= 2


def test_follower_weight(booster):
    """低粉权重更高（粉丝少但爆款 → 更高加成）"""
    low_fan = LowFanHit(
        id="low", title="AI绘画教程", platform="抖音",
        author="新人", author_followers=500, likes=50000,
        content="AI绘画教程", url="https://example.com/low",
        published_at=datetime.now() - timedelta(days=1),
    )
    high_fan = LowFanHit(
        id="high", title="AI绘画教程", platform="抖音",
        author="大V", author_followers=50000, likes=50000,
        content="AI绘画教程", url="https://example.com/high",
        published_at=datetime.now() - timedelta(days=1),
    )
    low_result = booster.calculate_boost(keyword="AI绘画教程", hits=[low_fan])
    high_result = booster.calculate_boost(keyword="AI绘画教程", hits=[high_fan])
    assert low_result.boost_score > high_result.boost_score


def test_recency_weight(booster):
    """近期爆款权重更高"""
    old_hit = LowFanHit(
        id="old", title="AI绘画教程", platform="抖音",
        author="小明", author_followers=3000, likes=20000,
        content="AI绘画教程", url="https://example.com/old",
        published_at=datetime.now() - timedelta(days=30),
    )
    new_hit = LowFanHit(
        id="new", title="AI绘画教程", platform="抖音",
        author="小红", author_followers=3000, likes=20000,
        content="AI绘画教程", url="https://example.com/new",
        published_at=datetime.now() - timedelta(days=1),
    )
    old_result = booster.calculate_boost(keyword="AI绘画教程", hits=[old_hit])
    new_result = booster.calculate_boost(keyword="AI绘画教程", hits=[new_hit])
    assert new_result.boost_score > old_result.boost_score


def test_high_likes_boost(booster):
    """高点赞数 → 更高加成"""
    low_likes = LowFanHit(
        id="low_likes", title="AI绘画教程", platform="抖音",
        author="小明", author_followers=3000, likes=5000,
        content="AI绘画教程", url="https://example.com/low_likes",
        published_at=datetime.now() - timedelta(days=1),
    )
    high_likes = LowFanHit(
        id="high_likes", title="AI绘画教程", platform="抖音",
        author="小红", author_followers=3000, likes=100000,
        content="AI绘画教程", url="https://example.com/high_likes",
        published_at=datetime.now() - timedelta(days=1),
    )
    low_result = booster.calculate_boost(keyword="AI绘画教程", hits=[low_likes])
    high_result = booster.calculate_boost(keyword="AI绘画教程", hits=[high_likes])
    assert high_result.boost_score > low_result.boost_score


def test_report_format(booster):
    """输出报告格式完整性"""
    hits = [
        LowFanHit(
            id="hit1", title="AI绘画入门", platform="抖音",
            author="小明", author_followers=3000, likes=50000,
            content="AI绘画入门教程", url="https://example.com/1",
            published_at=datetime.now(),
        )
    ]
    result = booster.calculate_boost(keyword="AI绘画入门", hits=hits)
    report = result.to_dict()
    assert "boost_score" in report
    assert "matched_hits" in report
    assert "match_reasons" in report
    assert "original_keyword" in report
