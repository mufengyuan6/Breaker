"""Tests for CompetitorAnalyzer — 竞品选题分析组件

测试策略：
- 零外部依赖：mock 所有输入
- 覆盖：竞品相似度计算、差异化评分、空输入处理、边界值
"""
from __future__ import annotations

import pytest

from app.agents.competitor_analyzer import CompetitorAnalyzer


@pytest.fixture
def analyzer():
    """创建默认 CompetitorAnalyzer 实例"""
    return CompetitorAnalyzer()


def test_analyze_empty_input(analyzer):
    """空输入返回空结果"""
    result = analyzer.analyze(keyword="测试选题", competitors=[])
    assert result.diff_score >= 0.0
    assert result.suggestions == []


def test_analyze_no_overlap(analyzer):
    """竞品与选题无重叠 → 高差异化"""
    result = analyzer.analyze(
        keyword="AI宠物剧情创作",
        competitors=[
            {"title": "Python入门教程", "source": "抖音"},
            {"title": "美食制作方法", "source": "小红书"},
        ]
    )
    assert result.diff_score >= 0.7
    assert result.is_differentiated


def test_analyze_high_overlap(analyzer):
    """竞品与选题高度重叠 → 低差异化"""
    result = analyzer.analyze(
        keyword="AI绘画教程",
        competitors=[
            {"title": "AI绘画从入门到精通", "source": "抖音"},
            {"title": "AI绘画教程三步走", "source": "小红书"},
            {"title": "用AI画出你的梦境", "source": "B站"},
        ]
    )
    assert result.diff_score < 0.5
    assert not result.is_differentiated


def test_analyze_partial_overlap(analyzer):
    """竞品部分重叠 → 中等差异化"""
    result = analyzer.analyze(
        keyword="用AI做短视频剧情",
        competitors=[
            {"title": "AI绘画教程", "source": "抖音"},
            {"title": "短视频剪辑技巧", "source": "B站"},
        ]
    )
    assert 0.3 <= result.diff_score <= 0.8
    assert result.suggestions  # 应该有建议


def test_analyze_custom_threshold(analyzer):
    """自定义差异化阈值——提高阈值让 is_differentiated=False"""
    result = analyzer.analyze(
        keyword="AI宠物",
        competitors=[{"title": "AI宠物奇妙日常", "source": "抖音"}],
        threshold=0.9  # 高阈值，要求极高差异化
    )
    # diff_score 对于高相似度竞品会较低
    assert result.diff_score < 0.9
    assert not result.is_differentiated


def test_analyze_many_competitors(analyzer):
    """大量竞品 → 差异化较低"""
    many_competitors = [
        {"title": f"AI相关选题{i}", "source": "平台"}
        for i in range(20)
    ]
    result = analyzer.analyze(keyword="AI相关选题", competitors=many_competitors)
    # 20个竞品且高度相似，差异化评分应在较低区间
    assert result.diff_score < 0.5
    assert result.market_saturation > 0.5
    assert result.competitor_count == 20


def test_analyze_cross_platform(analyzer):
    """跨平台竞品分析"""
    result = analyzer.analyze(
        keyword="AI副业赚钱",
        competitors=[
            {"title": "AI副业月入过万", "source": "抖音"},
            {"title": "AI副业赚钱方法", "source": "小红书"},
            {"title": "ChatGPT副业指南", "source": "B站"},
        ]
    )
    # 应该识别跨平台覆盖
    assert result.cross_platform_coverage >= 0.3
    assert "cross" in str(result.suggestions).lower() or len(result.suggestions) > 0


def test_analyze_with_heat_data(analyzer):
    """带有热度数据的竞品分析"""
    result = analyzer.analyze(
        keyword="AI视频生成",
        competitors=[
            {"title": "AI视频生成工具", "source": "抖音", "heat": 0.9},
            {"title": "用AI做视频", "source": "小红书", "heat": 0.7},
        ]
    )
    assert result.market_saturation > 0.0
    assert result.avg_competitor_heat is not None


def test_differentiation_suggestions(analyzer):
    """差异化建议生成"""
    result = analyzer.analyze(
        keyword="AI绘画",
        competitors=[
            {"title": "AI绘画教程", "source": "抖音"},
            {"title": "AI绘画入门", "source": "小红书"},
        ]
    )
    # 应该给出切入角度建议
    if not result.is_differentiated:
        assert any(len(s) > 0 for s in result.suggestions)


def test_analyze_unicode_keywords(analyzer):
    """中英文混合关键词"""
    result = analyzer.analyze(
        keyword="AI painting 教程 2026",
        competitors=[{"title": "AI Painting Guide 2026", "source": "YouTube"}]
    )
    assert 0.0 <= result.diff_score <= 1.0


def test_report_format(analyzer):
    """输出报告格式完整性"""
    result = analyzer.analyze(
        keyword="宠物短视频",
        competitors=[{"title": "宠物短视频拍摄", "source": "抖音"}]
    )
    report = result.to_dict()
    assert "diff_score" in report
    assert "is_differentiated" in report
    assert "suggestions" in report
    assert "cross_platform_coverage" in report
    assert "market_saturation" in report
