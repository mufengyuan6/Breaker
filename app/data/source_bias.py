"""数据源偏性标注 — 评估和修正各数据源的偏差

设计决策:
- 从 data_source_bias.yaml 加载配置
- 对每个数据源提供偏性标注（confidence, bias, bias_magnitude）
- 融合时按 confidence 加权，偏差方向决定修正系数
- 纯数据操作，完全可单元测试
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from enum import Enum
from typing import Optional

import yaml

logger = logging.getLogger(__name__)


class BiasDirection(str, Enum):
    """偏性方向"""
    OVER = "over"       # 数据偏高
    UNDER = "under"     # 数据偏低
    NEUTRAL = "neutral"  # 中性


@dataclass
class SourceBias:
    """单个数据源的偏性标注"""
    name: str
    confidence: float           # 置信度 0-1
    bias: BiasDirection         # 偏性方向
    bias_magnitude: float       # 偏性强度 0-1
    coverage: list[str]         # 覆盖范围描述
    known_issues: list[str]     # 已知问题
    suitable_for: list[str]     # 适用场景
    not_suitable_for: list[str]  # 不适用场景


@dataclass
class FusionConfig:
    """融合规则配置"""
    weighting_method: str = "confidence_weighted"
    normalize_before_fusion: bool = True
    min_sources_for_high_confidence: int = 2
    single_source_confidence_cap: float = 0.65


class DataSourceBias:
    """数据源偏性标注引擎

    核心方法:
    - get_bias: 获取数据源偏性标注
    - apply_bias_correction: 对原始值做偏差修正
    - fuse_multi_source: 多源融合（加权+偏差修正）
    - assess_source_suitability: 评估数据源适用性
    - get_confidence_weighted_average: 置信度加权平均

    配置来自 data_source_bias.yaml。
    """

    def __init__(self, config: Optional[dict] = None):
        """初始化偏性引擎

        Args:
            config: data_source_bias.yaml 的完整内容
        """
        self._config = config or {}
        self._sources: dict[str, SourceBias] = {}
        self._fusion_config: FusionConfig = FusionConfig()

        self._load_config()

    def _load_config(self) -> None:
        """加载配置"""
        # 加载数据源
        sources_config = self._config.get("sources", {})
        for name, src_cfg in sources_config.items():
            bias_str = src_cfg.get("bias", "neutral")
            try:
                bias = BiasDirection(bias_str)
            except ValueError:
                bias = BiasDirection.NEUTRAL

            self._sources[name] = SourceBias(
                name=name,
                confidence=src_cfg.get("confidence", 0.5),
                bias=bias,
                bias_magnitude=src_cfg.get("bias_magnitude", 0.0),
                coverage=src_cfg.get("coverage", []),
                known_issues=src_cfg.get("known_issues", []),
                suitable_for=src_cfg.get("suitable_for", []),
                not_suitable_for=src_cfg.get("not_suitable_for", []),
            )

        # 加载融合规则
        fusion_cfg = self._config.get("fusion_rules", {})
        self._fusion_config = FusionConfig(
            weighting_method=fusion_cfg.get("weighting_method", "confidence_weighted"),
            normalize_before_fusion=fusion_cfg.get("normalize_before_fusion", True),
            min_sources_for_high_confidence=fusion_cfg.get(
                "min_sources_for_high_confidence", 2
            ),
            single_source_confidence_cap=fusion_cfg.get(
                "single_source_confidence_cap", 0.65
            ),
        )

    # ─── 核心方法 ──────────────────────────────

    def get_bias(self, source_name: str) -> Optional[SourceBias]:
        """获取数据源偏性标注

        Args:
            source_name: 数据源名称

        Returns:
            SourceBias 或 None（未知数据源）
        """
        return self._sources.get(source_name)

    def apply_bias_correction(
        self,
        source_name: str,
        raw_value: float,
    ) -> float:
        """对原始值做偏差修正

        修正规则:
        - over 偏性 → 乘以 (1 - bias_magnitude)
        - under 偏性 → 乘以 (1 + bias_magnitude)
        - neutral → 不修正

        Args:
            source_name: 数据源名称
            raw_value: 原始数值

        Returns:
            修正后的值
        """
        bias_info = self.get_bias(source_name)
        if bias_info is None:
            return raw_value

        if bias_info.bias == BiasDirection.OVER:
            correction = 1.0 - bias_info.bias_magnitude
        elif bias_info.bias == BiasDirection.UNDER:
            correction = 1.0 + bias_info.bias_magnitude
        else:
            correction = 1.0

        return raw_value * correction

    def fuse_multi_source(
        self,
        values: dict[str, float],
    ) -> float:
        """多源融合（置信度加权 + 偏差修正）

        Args:
            values: {数据源名: 原始值} 字典

        Returns:
            融合后的值
        """
        if not values:
            return 0.0

        if len(values) == 1:
            source_name = next(iter(values))
            corrected = self.apply_bias_correction(source_name, values[source_name])
            # 单源置信度上限
            bias_info = self.get_bias(source_name)
            if bias_info and bias_info.confidence > self._fusion_config.single_source_confidence_cap:
                logger.info(
                    "Single source %s confidence %.2f capped at %.2f",
                    source_name, bias_info.confidence,
                    self._fusion_config.single_source_confidence_cap,
                )
            return corrected

        # 多源加权
        return self.get_confidence_weighted_average(values)

    def get_confidence_weighted_average(
        self,
        values: dict[str, float],
    ) -> float:
        """置信度加权平均

        步骤:
        1. 对每个数据源做偏差修正
        2. 按置信度加权平均
        3. 如果配置了 normalize_before_fusion，先归一化

        Args:
            values: {数据源名: 原始值} 字典

        Returns:
            加权平均值
        """
        if not values:
            return 0.0

        corrected_values = {}
        weights = {}

        for source_name, raw_value in values.items():
            corrected = self.apply_bias_correction(source_name, raw_value)
            corrected_values[source_name] = corrected

            bias_info = self.get_bias(source_name)
            weights[source_name] = bias_info.confidence if bias_info else 0.5

        # 归一化（可选）
        if self._fusion_config.normalize_before_fusion:
            max_val = max(corrected_values.values()) if corrected_values else 1.0
            if max_val > 0:
                corrected_values = {
                    k: v / max_val for k, v in corrected_values.items()
                }

        # 加权平均
        total_weight = sum(weights.values())
        if total_weight == 0:
            return 0.0

        weighted_sum = sum(
            corrected_values[source] * weights[source]
            for source in corrected_values
        )

        result = weighted_sum / total_weight

        # 如果归一化了，反归一化
        if self._fusion_config.normalize_before_fusion and max_val > 0:
            result *= max_val

        return result

    def assess_source_suitability(
        self,
        source_name: str,
        use_case: str,
    ) -> tuple[bool, str]:
        """评估数据源对特定用例的适用性

        Args:
            source_name: 数据源名称
            use_case: 使用场景描述

        Returns:
            (是否适用, 原因说明)
        """
        bias_info = self.get_bias(source_name)
        if bias_info is None:
            return False, f"未知数据源: {source_name}"

        # 检查适用场景
        for suitable in bias_info.suitable_for:
            if use_case in suitable or suitable in use_case:
                return True, f"适用: {suitable}"

        # 检查不适用场景
        for not_suitable in bias_info.not_suitable_for:
            if use_case in not_suitable or not_suitable in use_case:
                return False, f"不适用: {not_suitable}"

        # 默认：有条件适用
        return True, "未明确标注，默认有条件适用"

    def get_available_sources(self) -> list[str]:
        """获取所有可用数据源名称"""
        return list(self._sources.keys())

    def get_high_confidence_sources(self, min_confidence: float = 0.8) -> list[str]:
        """获取高置信度数据源"""
        return [
            name for name, bias in self._sources.items()
            if bias.confidence >= min_confidence
        ]

    # ─── 类方法 ──────────────────────────────

    @classmethod
    def from_yaml(cls, path: str) -> "DataSourceBias":
        """从 YAML 文件加载配置"""
        with open(path, "r", encoding="utf-8") as f:
            config = yaml.safe_load(f)
        return cls(config=config)
