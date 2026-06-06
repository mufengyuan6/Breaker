"""搜索盲区处理器 — 双路径（定量+定性）搜索量估算

设计决策:
- 当数据源覆盖度不足时，自动切换到"双路径"模式
- 定量路径：从蝉妈妈+创作者中心联合估计搜索量
- 定性路径：从话题榜单+同类型号近期表现推断
- 覆盖度低于阈值时降权定量、升权定性
- 结果带 confidence 标记（high/medium/low）
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from enum import Enum
from typing import Optional

import yaml

logger = logging.getLogger(__name__)


class ConfidenceLevel(str, Enum):
    """搜索置信度级别"""
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"


@dataclass
class SearchResult:
    """搜索量估算结果"""
    keyword: str
    estimated_volume: int           # 估算月搜索量
    confidence: ConfidenceLevel     # 置信度
    confidence_score: float         # 置信度分数 0-1
    quant_estimate: Optional[int] = None     # 定量路径估算值
    qual_estimate: Optional[int] = None      # 定性路径估算值
    quant_weight: float = 0.6       # 定量路径权重
    qual_weight: float = 0.4        # 定性路径权重
    coverage: float = 1.0           # 数据源覆盖度 0-1
    sources_used: list[str] = field(default_factory=list)  # 使用的数据源
    is_blind_spot: bool = False     # 是否为搜索盲区
    metadata: dict = field(default_factory=dict)


class SearchDataHandler:
    """搜索盲区处理器

    核心方法:
    - estimate_search_volume: 估算关键词搜索量
    - assess_coverage: 评估数据源覆盖度
    - detect_blind_spot: 检测搜索盲区
    - fuse_results: 融合定量+定性结果

    配置来自 data_source_bias.yaml 的 search_blind_spot 节。
    """

    def __init__(self, config: Optional[dict] = None):
        """初始化处理器

        Args:
            config: 搜索盲区配置，来自 data_source_bias.yaml
        """
        self._config = config or {}
        self._fusion_rules = self._config.get("fusion_rules", {})
        self._blind_spot_config = self._config.get("search_blind_spot", {})

        # 默认参数
        self._coverage_threshold = self._blind_spot_config.get(
            "coverage_threshold", 0.50
        )
        self._long_tail_threshold = self._blind_spot_config.get(
            "long_tail_threshold", 1000
        )
        self._flag_in_output = self._blind_spot_config.get("flag_in_output", True)

        # 双路径权重
        strategy = self._blind_spot_config.get("long_tail_strategy", {})
        self._quant_weight_default = strategy.get("quant_path_weight_default", 0.6)
        self._qual_weight_default = strategy.get("qual_path_weight_default", 0.4)
        self._quant_weight_low = strategy.get("quant_path_weight_low", 0.4)
        self._qual_weight_low = strategy.get("qual_path_weight_low", 0.6)
        self._when_coverage_below = strategy.get("when_coverage_below", 0.50)

        # 单源置信度上限
        self._single_source_cap = self._fusion_rules.get(
            "single_source_confidence_cap", 0.65
        )
        self._min_sources_high = self._fusion_rules.get(
            "min_sources_for_high_confidence", 2
        )

    # ─── 核心方法 ──────────────────────────────

    def estimate_search_volume(
        self,
        keyword: str,
        quant_data: Optional[dict] = None,
        qual_data: Optional[dict] = None,
        coverage: Optional[float] = None,
    ) -> SearchResult:
        """估算关键词搜索量（双路径融合）

        Args:
            keyword: 搜索关键词
            quant_data: 定量路径数据，含 estimated_volume, source, confidence
            qual_data: 定性路径数据，含 estimated_volume, source, confidence
            coverage: 数据源覆盖度（0-1），不传则自动评估

        Returns:
            SearchResult 包含估算值、置信度、是否盲区等
        """
        # 评估覆盖度
        if coverage is None:
            coverage = self.assess_coverage(keyword, quant_data, qual_data)

        # 检测盲区
        is_blind_spot = self.detect_blind_spot(coverage)

        # 计算路径权重
        if coverage < self._when_coverage_below:
            quant_weight = self._quant_weight_low
            qual_weight = self._qual_weight_low
        else:
            quant_weight = self._quant_weight_default
            qual_weight = self._qual_weight_default

        # 提取估算值
        quant_est = self._extract_volume(quant_data)
        qual_est = self._extract_volume(qual_data)

        # 融合
        estimated_volume = self.fuse_results(
            quant_estimate=quant_est,
            qual_estimate=qual_est,
            quant_weight=quant_weight,
            qual_weight=qual_weight,
            has_quant=quant_data is not None,
            has_qual=qual_data is not None,
        )

        # 收集使用的数据源
        sources_used = []
        if quant_data and quant_data.get("source"):
            sources_used.append(quant_data["source"])
        if qual_data and qual_data.get("source"):
            sources_used.append(qual_data["source"])

        # 计算置信度
        confidence_score = self._calculate_confidence(
            coverage=coverage,
            num_sources=len(sources_used),
            quant_confidence=quant_data.get("confidence", 0.5) if quant_data else 0.0,
            qual_confidence=qual_data.get("confidence", 0.3) if qual_data else 0.0,
        )

        confidence = self._score_to_level(confidence_score)

        return SearchResult(
            keyword=keyword,
            estimated_volume=estimated_volume,
            confidence=confidence,
            confidence_score=confidence_score,
            quant_estimate=quant_est,
            qual_estimate=qual_est,
            quant_weight=quant_weight,
            qual_weight=qual_weight,
            coverage=coverage,
            sources_used=sources_used,
            is_blind_spot=is_blind_spot,
        )

    def assess_coverage(
        self,
        keyword: str,
        quant_data: Optional[dict] = None,
        qual_data: Optional[dict] = None,
    ) -> float:
        """评估数据源覆盖度

        覆盖度基于:
        1. 有多少数据源提供了数据
        2. 数据的完整性
        3. 数据源的置信度

        Returns:
            覆盖度 0-1
        """
        score = 0.0
        max_score = 0.0

        # 定量路径（权重 0.6）
        max_score += 0.6
        if quant_data is not None:
            source_confidence = quant_data.get("confidence", 0.5)
            has_volume = quant_data.get("estimated_volume", 0) > 0
            if has_volume:
                score += 0.6 * source_confidence
            else:
                score += 0.6 * source_confidence * 0.3  # 有数据但无搜索量

        # 定性路径（权重 0.4）
        max_score += 0.4
        if qual_data is not None:
            source_confidence = qual_data.get("confidence", 0.3)
            has_signal = qual_data.get("estimated_volume", 0) > 0
            if has_signal:
                score += 0.4 * source_confidence
            else:
                score += 0.4 * source_confidence * 0.5

        return min(1.0, score / max_score) if max_score > 0 else 0.0

    def detect_blind_spot(self, coverage: float) -> bool:
        """检测是否为搜索盲区

        Args:
            coverage: 数据源覆盖度

        Returns:
            True 表示搜索盲区
        """
        return coverage < self._coverage_threshold

    def fuse_results(
        self,
        quant_estimate: Optional[int],
        qual_estimate: Optional[int],
        quant_weight: float = 0.6,
        qual_weight: float = 0.4,
        has_quant: bool = True,
        has_qual: bool = True,
    ) -> int:
        """融合定量+定性路径结果

        Args:
            quant_estimate: 定量估算值
            qual_estimate: 定性估算值
            quant_weight: 定量权重
            qual_weight: 定性权重
            has_quant: 是否有定量数据
            has_qual: 是否有定性数据

        Returns:
            融合后的估算搜索量
        """
        if has_quant and has_qual and quant_estimate and qual_estimate:
            # 双路径融合
            return int(quant_estimate * quant_weight + qual_estimate * qual_weight)

        elif has_quant and quant_estimate:
            # 只有定量
            return quant_estimate

        elif has_qual and qual_estimate:
            # 只有定性
            return qual_estimate

        else:
            # 无数据
            return 0

    # ─── 辅助方法 ──────────────────────────────

    @staticmethod
    def _extract_volume(data: Optional[dict]) -> Optional[int]:
        """从数据中提取估算搜索量"""
        if data is None:
            return None
        vol = data.get("estimated_volume", data.get("search_volume", 0))
        return int(vol) if vol else None

    def _calculate_confidence(
        self,
        coverage: float,
        num_sources: int,
        quant_confidence: float,
        qual_confidence: float,
    ) -> float:
        """计算综合置信度

        规则:
        - 基础置信度 = 覆盖度 × 数据源平均置信度
        - 单源置信度上限 cap
        - 多源加成
        """
        # 数据源平均置信度
        confidences = []
        if quant_confidence > 0:
            confidences.append(quant_confidence)
        if qual_confidence > 0:
            confidences.append(qual_confidence)

        if not confidences:
            return 0.0

        avg_confidence = sum(confidences) / len(confidences)

        # 基础置信度
        base = coverage * avg_confidence

        # 多源加成
        if num_sources >= self._min_sources_high:
            base = min(1.0, base * 1.1)
        elif num_sources == 1:
            base = min(self._single_source_cap, base)

        return round(min(1.0, base), 3)

    def _score_to_level(self, score: float) -> ConfidenceLevel:
        """置信度分数转级别"""
        if score >= 0.7:
            return ConfidenceLevel.HIGH
        elif score >= 0.5:
            return ConfidenceLevel.MEDIUM
        else:
            return ConfidenceLevel.LOW

    @classmethod
    def from_yaml(cls, path: str) -> "SearchDataHandler":
        """从 YAML 文件加载配置"""
        with open(path, "r", encoding="utf-8") as f:
            config = yaml.safe_load(f)
        return cls(config=config)
