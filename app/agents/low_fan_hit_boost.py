"""LowFanHitBoost — 低粉爆款同款加分组件

v6 新增：
- 识别低粉丝量但高互动量的爆款内容
- 对同款/相似选题提供额外加权加成
- 作为 D_diff 差异化维度的加分因子

核心逻辑：
- 粉丝数越低 + 互动量越高 = 加分越高
- 近期爆款权重 > 早期爆款
- 标题/关键词匹配度决定是否触发加分
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from difflib import SequenceMatcher
from typing import Any

logger = logging.getLogger(__name__)


@dataclass
class LowFanHit:
    """低粉爆款数据结构"""
    id: str
    title: str
    platform: str
    author: str
    author_followers: int
    likes: int
    content: str
    url: str
    published_at: datetime


@dataclass
class BoostResult:
    """加成计算结果"""
    original_keyword: str
    boost_score: float          # 最终加成 0-1
    matched_hits: list[dict]    # 匹配的爆款
    match_reasons: list[str]    # 匹配原因

    def to_dict(self) -> dict[str, Any]:
        return {
            "original_keyword": self.original_keyword,
            "boost_score": round(self.boost_score, 4),
            "matched_hits": self.matched_hits,
            "match_reasons": self.match_reasons,
        }


class LowFanHitBoost:
    """低粉爆款同款加分计算器"""

    # 低粉阈值——粉丝数低于此值视为"低粉"
    LOW_FAN_THRESHOLD = 10000
    # 高互动阈值——点赞数高于此值的低粉内容视为爆款
    HIGH_LIKES_THRESHOLD = 10000
    # 最大加成上限
    MAX_BOOST = 1.0
    # 标题匹配相似度阈值
    MATCH_THRESHOLD = 0.3
    # 近期判定窗口（天数）
    RECENCY_WINDOW_DAYS = 14

    def calculate_boost(self, keyword: str, hits: list[LowFanHit]) -> BoostResult:
        """计算关键词的低粉爆款同款加成

        Args:
            keyword: 待评分的选题关键词
            hits: 低粉爆款数据列表

        Returns:
            BoostResult 加成结果
        """
        if not hits:
            return BoostResult(
                original_keyword=keyword,
                boost_score=0.0,
                matched_hits=[],
                match_reasons=["无低粉爆款数据"],
            )

        matched = []
        reasons = []

        for hit in hits:
            # 检查标题匹配度
            sim = self._title_similarity(keyword, hit.title)
            if sim < self.MATCH_THRESHOLD:
                continue

            # 计算单条爆款的加权分数
            score = self._single_hit_score(hit, sim)
            matched.append({
                "id": hit.id,
                "title": hit.title,
                "platform": hit.platform,
                "author_followers": hit.author_followers,
                "likes": hit.likes,
                "match_score": round(score, 4),
                "published_at": hit.published_at.isoformat() if isinstance(hit.published_at, datetime) else str(hit.published_at),
            })

            reason = f"匹配爆款「{hit.title}」（粉丝{hit.author_followers}·点赞{hit.likes}）"
            reasons.append(reason)

        if not matched:
            return BoostResult(
                original_keyword=keyword,
                boost_score=0.0,
                matched_hits=[],
                match_reasons=["无匹配的低粉爆款"],
            )

        # 合并多条匹配的分数（取最高 + 叠加衰减）
        scores = [m["match_score"] for m in matched]
        scores.sort(reverse=True)

        combined = scores[0]
        for s in scores[1:]:
            combined += s * 0.3  # 次优匹配衰减

        boost_score = min(combined, self.MAX_BOOST)

        return BoostResult(
            original_keyword=keyword,
            boost_score=boost_score,
            matched_hits=matched,
            match_reasons=reasons,
        )

    def _single_hit_score(self, hit: LowFanHit, similarity: float) -> float:
        """计算单条爆款的加权分数

        考虑因素：
        - 标题匹配度 (similarity)
        - 低粉程度 (粉丝越少越好)
        - 爆款程度 (点赞越高越好)
        - 时效性 (越新越好)
        """
        # 1. 基础分数：标题匹配度
        base = similarity * 0.4

        # 2. 低粉加成：粉丝越少加分越多
        fan_factor = max(0, 1 - hit.author_followers / self.LOW_FAN_THRESHOLD)
        fan_score = fan_factor * 0.3

        # 3. 爆款加成：点赞越高加分越多
        like_ratio = min(hit.likes / self.HIGH_LIKES_THRESHOLD, 10.0)
        like_score = (like_ratio / 10.0) * 0.2

        # 4. 时效性加成：越新的爆款权重越高
        if isinstance(hit.published_at, datetime):
            days_ago = (datetime.now() - hit.published_at).days
        else:
            days_ago = 30  # 无法判断时默认30天前
        recency = max(0, 1 - days_ago / self.RECENCY_WINDOW_DAYS)
        recency_score = recency * 0.1

        score = base + fan_score + like_score + recency_score
        return min(score, 1.0)

    def _title_similarity(self, keyword: str, title: str) -> float:
        """计算关键词与爆款标题的文本相似度"""
        kw_lower = keyword.lower().strip()
        title_lower = title.lower().strip()

        if not kw_lower or not title_lower:
            return 0.0

        if kw_lower == title_lower:
            return 1.0
        if kw_lower in title_lower or title_lower in kw_lower:
            return 0.85

        # 分词重叠
        kw_words = set(kw_lower.replace(" ", ""))
        title_words = set(title_lower.replace(" ", ""))
        if kw_words and title_words:
            overlap = len(kw_words & title_words) / len(kw_words | title_words)
        else:
            overlap = 0.0

        seq_sim = SequenceMatcher(None, kw_lower, title_lower).ratio()
        return min(overlap * 0.3 + seq_sim * 0.7, 1.0)
