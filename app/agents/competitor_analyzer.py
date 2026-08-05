"""CompetitorAnalyzer — 竞品选题分析组件

v6 新增：
- 分析给定关键词在当前赛道竞品中的覆盖度
- 计算差异化评分（D_diff 维度核心输入）
- 输出切入角度建议

依赖：无外部依赖，纯文本分析
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from typing import Any

logger = logging.getLogger(__name__)


@dataclass
class CompetitorAnalysis:
    """竞品分析结果"""
    keyword: str
    diff_score: float            # 差异化评分 0-1
    is_differentiated: bool      # 是否有足够差异化
    suggestions: list[str] = field(default_factory=list)
    cross_platform_coverage: float = 0.0  # 跨平台覆盖度 0-1
    market_saturation: float = 0.0        # 市场饱和度 0-1
    avg_competitor_heat: float | None = None  # 竞品平均热度
    competitor_count: int = 0

    def to_dict(self) -> dict[str, Any]:
        """转字典（用于事件 payload）"""
        return {
            "keyword": self.keyword,
            "diff_score": round(self.diff_score, 4),
            "is_differentiated": self.is_differentiated,
            "suggestions": self.suggestions,
            "cross_platform_coverage": round(self.cross_platform_coverage, 4),
            "market_saturation": round(self.market_saturation, 4),
            "avg_competitor_heat": round(self.avg_competitor_heat, 4) if self.avg_competitor_heat is not None else None,
            "competitor_count": self.competitor_count,
        }


class CompetitorAnalyzer:
    """竞品选题分析器

    用法:
        analyzer = CompetitorAnalyzer()
        result = analyzer.analyze(
            keyword="AI宠物剧情",
            competitors=[{"title": "...", "source": "抖音"}, ...]
        )
    """

    # 默认权重
    DEFAULT_THRESHOLD = 0.5          # 差异化判定阈值（低于=不差异化）
    TITLE_SIMILARITY_WEIGHT = 0.6    # 标题相似度权重
    PLATFORM_COVERAGE_WEIGHT = 0.3   # 平台覆盖度权重
    HEAT_SATURATION_WEIGHT = 0.1     # 热度饱和度权重

    def analyze(self, keyword: str,
                competitors: list[dict],
                threshold: float | None = None) -> CompetitorAnalysis:
        """执行竞品分析

        Args:
            keyword: 待分析的关键词/选题
            competitors: 竞品列表，每项包含 title(必选)、source(可选)、heat(可选)
            threshold: 差异化判定阈值（默认 0.5）

        Returns:
            CompetitorAnalysis 完整分析报告
        """
        if not competitors:
            return CompetitorAnalysis(
                keyword=keyword,
                diff_score=1.0,
                is_differentiated=True,
                suggestions=[],
                cross_platform_coverage=0.0,
                market_saturation=0.0,
                competitor_count=0,
            )

        threshold = threshold or self.DEFAULT_THRESHOLD

        # 1. 标题相似度——计算与所有竞品标题的文本重叠度
        title_scores = []
        for comp in competitors:
            title = comp.get("title", "")
            score = self._title_similarity(keyword, title)
            title_scores.append(score)

        avg_title_sim = sum(title_scores) / len(title_scores) if title_scores else 0.0

        # 2. 平台覆盖度
        platforms = set()
        for comp in competitors:
            if comp.get("source"):
                platforms.add(comp["source"])
        platform_coverage = len(platforms) / 5.0  # 假设主流平台5个
        platform_coverage = min(platform_coverage, 1.0)

        # 3. 市场饱和度——基于竞品数量和热度
        heats = []
        for comp in competitors:
            heat = comp.get("heat")
            if heat is not None:
                heats.append(heat)

        avg_heat = sum(heats) / len(heats) if heats else None
        count_factor = min(len(competitors) / 10.0, 1.0)
        heat_factor = avg_heat if avg_heat is not None else 0.5
        market_saturation = count_factor * 0.5 + heat_factor * 0.5

        # 4. 综合差异化评分
        overlap_score = (
            avg_title_sim * self.TITLE_SIMILARITY_WEIGHT +
            platform_coverage * self.PLATFORM_COVERAGE_WEIGHT +
            market_saturation * self.HEAT_SATURATION_WEIGHT
        )
        diff_score = 1.0 - overlap_score
        diff_score = max(0.0, min(1.0, diff_score))

        # 5. 生成建议
        suggestions = self._generate_suggestions(
            diff_score, avg_title_sim, platform_coverage, keyword, competitors
        )

        return CompetitorAnalysis(
            keyword=keyword,
            diff_score=diff_score,
            is_differentiated=diff_score >= threshold,
            suggestions=suggestions,
            cross_platform_coverage=platform_coverage,
            market_saturation=market_saturation,
            avg_competitor_heat=avg_heat,
            competitor_count=len(competitors),
        )

    def _title_similarity(self, keyword: str, title: str) -> float:
        """计算关键词和竞品标题的文本相似度"""
        # 标准化
        kw_lower = keyword.lower().strip()
        title_lower = title.lower().strip()

        # 直接匹配
        if kw_lower == title_lower:
            return 1.0
        if kw_lower in title_lower or title_lower in kw_lower:
            return 0.8

        # 分词匹配
        kw_words = set(kw_lower.replace(" ", "").replace("　", ""))
        title_words = set(title_lower.replace(" ", "").replace("　", ""))
        if kw_words and title_words:
            word_overlap = len(kw_words & title_words) / len(kw_words | title_words)
        else:
            word_overlap = 0.0

        # SequenceMatcher 语义相似度
        seq_sim = SequenceMatcher(None, kw_lower, title_lower).ratio()

        # 综合：字符集重叠40% + 序列相似度60%
        combined = word_overlap * 0.4 + seq_sim * 0.6
        return min(combined, 1.0)

    def _generate_suggestions(self, diff_score: float,
                              title_sim: float,
                              platform_coverage: float,
                              keyword: str,
                              competitors: list[dict]) -> list[str]:
        """生成差异化切入建议"""
        suggestions = []

        if diff_score < 0.3:
            suggestions.append(f"「{keyword}」赛道竞品高度重叠，建议寻找细分切入角度")
        elif diff_score < 0.5:
            suggestions.append(f"「{keyword}」有一定竞争，建议聚焦差异化视角")

        if title_sim > 0.7:
            suggestions.append("标题/内容角度与竞品过于相似，建议调整表达方式")

        if platform_coverage > 0.6:
            suggestions.append("跨平台覆盖度较高，建议选择未被密集覆盖的平台作为主阵地")

        # 如果竞品很多，建议窄化
        if len(competitors) >= 10:
            suggestions.append("竞品数量较多，建议窄化受众或角度以避其锋芒")

        # 检查竞品标题中的共性词
        common_words = self._find_common_words(competitors)
        if common_words:
            suggestions.append(f"竞品常用词: {', '.join(common_words[:3])}，尝试避开或反向使用")

        return suggestions

    def _find_common_words(self, competitors: list[dict]) -> list[str]:
        """找出竞品标题中最常见的词"""
        from collections import Counter

        words = []
        for comp in competitors:
            title = comp.get("title", "")
            # 简单分词（中文按字符，英文按空格）
            parts = title.replace(" ", "").replace("　", "")
            # 取2-4字符的组合作为词（模拟分词）
            for i in range(len(parts) - 1):
                words.append(parts[i:i+2])

        if not words:
            return []

        counter = Counter(words)
        # 过滤高频常见词
        common = [w for w, c in counter.most_common(10) if c >= len(competitors) * 0.3]
        # 去重（相邻重复）
        unique = []
        seen = set()
        for w in common:
            if w not in seen and len(w) >= 2:
                seen.add(w)
                unique.append(w)
        return unique[:3]
