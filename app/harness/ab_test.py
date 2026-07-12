"""ABTestEngine — 实验引擎（Design 15.1: Z-test + scipy）

支持:
  - propose_test: 创建 AB 分组方案，按配置分流
  - evaluate: 比较 A/B 组核心指标，Z-test 统计显著性
  - confidence: 置信度 ≥ 0.85（Design 15.2）
  - min_sample_size: 最小 20 条（Design 15.2）
"""
from __future__ import annotations
import logging
import time
import uuid
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Optional

import numpy as np
from scipy.stats import norm

logger = logging.getLogger(__name__)


class Group(str, Enum):
    A = "control"
    B = "treatment"


@dataclass
class ABExperiment:
    """一个 AB 实验"""
    experiment_id: str
    name: str
    topic_id: str
    created_at: float = 0.0
    config: dict = field(default_factory=dict)
    exposures: dict = field(default_factory=lambda: {"control": 0, "treatment": 0})
    results: dict = field(default_factory=lambda: {
        "control": {},
        "treatment": {},
    })
    # 存储原始数据点（用于 Z-test 计算标准差）
    _raw_data: dict = field(default_factory=lambda: {
        "control": [],
        "treatment": [],
    })
    status: str = "running"  # running | completed | cancelled

    def __post_init__(self):
        self.experiment_id = self.experiment_id or str(uuid.uuid4())


@dataclass
class ABTestResult:
    """评估结果（Design 15.1: Z-test）"""
    experiment_id: str
    group_metrics: dict[str, dict[str, float]]
    winner: Optional[str]  # "control" | "treatment" | None
    p_value: float
    significant: bool
    lift: float  # B vs A 的提升（百分比）
    confidence_level: float
    z_score: float = 0.0
    sample_size_a: int = 0
    sample_size_b: int = 0
    reason: str = ""


class ABTestEngine:
    """AB 测试引擎 — Design 15.1: Z-test + scipy

    关键参数（Design 15.2）:
    - min_sample_size: 20（最小样本量）
    - confidence_threshold: 0.85（置信度阈值）
    - 停止条件: 达到最小样本量（20条）或运行超过14天
    - 应用条件: 置信度 ≥ 0.85 且用户确认
    - 控限策略: 限制最多调整5个参数，每个参数每次调整 < 20%
    """

    def __init__(self, config: Optional[dict] = None):
        self._experiments: dict[str, ABExperiment] = {}
        self.default_config = config or {
            "split_ratio": 0.5,          # 默认50/50分流
            "min_sample_size": 20,        # Design 15.2: 最小20条
            "confidence_threshold": 0.85,  # Design 15.2: 置信度≥0.85
            "p_value_threshold": 0.15,     # 对应 confidence 0.85
        }

    def propose_test(self, name: str, topic_id: str,
                     config: Optional[dict] = None) -> ABExperiment:
        """创建新的 AB 实验

        Args:
            name: 实验名称（如"标题-钩子-AB"）
            topic_id: 关联选题 ID
            config: 实验配置（覆盖默认）

        Returns:
            ABExperiment 实例
        """
        merged = dict(self.default_config)
        merged.update(config or {})

        exp = ABExperiment(
            experiment_id=str(uuid.uuid4()),
            name=name,
            topic_id=topic_id,
            config=merged,
            created_at=time.time(),
        )
        self._experiments[exp.experiment_id] = exp
        logger.info("AB test created: %s (topic=%s, id=%s)",
                    name, topic_id, exp.experiment_id)
        return exp

    def assign_group(self, experiment_id: str,
                     user_id: str = "") -> Group:
        """按分流比例为用户分配试验组

        Args:
            experiment_id: 实验 ID
            user_id: 用户标识符（用于稳定分流，相同 user_id 分配到同组）

        Returns:
            Group.A 或 Group.B
        """
        exp = self._get_experiment(experiment_id)
        split = exp.config.get("split_ratio", 0.5)

        if user_id:
            # 基于 hash 实现稳定分流
            hash_val = hash(f"{experiment_id}:{user_id}") % 10000
            group = Group.A if (hash_val / 10000) < split else Group.B
        else:
            group = Group.A if (time.time() % 100 / 100) < split else Group.B

        exp.exposures[group.value] += 1
        return group

    def record_result(self, experiment_id: str, group: Group,
                      metrics: dict[str, float]) -> None:
        """记录一组实验结果

        Args:
            experiment_id: 实验 ID
            group: control 或 treatment
            metrics: 指标字典，如 {"play_rate": 0.35, "likes": 120}
        """
        exp = self._get_experiment(experiment_id)
        existing = exp.results[group.value]
        n = exp.exposures[group.value]

        # 存储原始数据点（用于 Z-test 计算标准差）
        exp._raw_data[group.value].append(metrics)

        if n == 0:
            existing.update(metrics)
            return
        # 迭代平均
        for k, v in metrics.items():
            if k in existing:
                existing[k] = (existing[k] * (n - 1) + v) / n
            else:
                existing[k] = v

    def evaluate(self, experiment_id: str) -> ABTestResult:
        """评估实验结果 — Design 15.1: Z-test (scipy.stats.norm)

        Args:
            experiment_id: 实验 ID

        Returns:
            ABTestResult 包含胜者、P值、显著性、提升度、Z分数

        Raises:
            ValueError: 实验不存在或数据不足
        """
        exp = self._get_experiment(experiment_id)
        control = exp.results.get("control", {})
        treatment = exp.results.get("treatment", {})

        if not control or not treatment:
            raise ValueError("Insufficient data: both control and treatment groups need results")

        min_sample = exp.config.get("min_sample_size", 20)
        if exp.exposures["control"] < min_sample or \
           exp.exposures["treatment"] < min_sample:
            raise ValueError(
                f"Insufficient sample size: control={exp.exposures['control']}, "
                f"treatment={exp.exposures['treatment']}, "
                f"min={min_sample}"
            )

        # 取互动率作为主要比较指标
        primary_metric = exp.config.get("primary_metric", "play_rate")
        control_val = control.get(primary_metric, 0)
        treatment_val = treatment.get(primary_metric, 0)

        # 计算 lift（B vs A 的提升百分比）
        if control_val == 0:
            lift = 0.0
        else:
            lift = ((treatment_val - control_val) / control_val) * 100

        # Z-test (Design 15.1)
        z_score, p_value = self._perform_z_test(exp, primary_metric)

        confidence = 1 - p_value
        threshold = exp.config.get("confidence_threshold", 0.85)
        significant = confidence >= threshold

        winner = None
        if significant and abs(lift) > 1.0:  # 最小可感知提升>1%
            winner = Group.B.value if treatment_val > control_val else Group.A.value

        exp.status = "completed" if significant else "running"

        return ABTestResult(
            experiment_id=experiment_id,
            group_metrics={"control": control, "treatment": treatment},
            winner=winner,
            p_value=p_value,
            significant=significant,
            lift=lift,
            confidence_level=confidence,
            z_score=z_score,
            sample_size_a=exp.exposures["control"],
            sample_size_b=exp.exposures["treatment"],
        )

    def get_experiment(self, experiment_id: str) -> Optional[ABExperiment]:
        return self._experiments.get(experiment_id)

    def list_experiments(self, status: Optional[str] = None) -> list[ABExperiment]:
        if status is None:
            return list(self._experiments.values())
        return [e for e in self._experiments.values() if e.status == status]

    def cancel_experiment(self, experiment_id: str) -> None:
        exp = self._get_experiment(experiment_id)
        exp.status = "cancelled"

    # ============== 内部辅助 ==============

    def _get_experiment(self, experiment_id: str) -> ABExperiment:
        exp = self._experiments.get(experiment_id)
        if exp is None:
            raise ValueError(f"Experiment not found: {experiment_id}")
        return exp

    @staticmethod
    def _perform_z_test(exp: ABExperiment, metric_name: str) -> tuple[float, float]:
        """Z-test 计算 (Design 15.1: scipy.stats.norm)

        使用原始数据点计算标准差，而非代理方差。

        Returns:
            (z_score, p_value)
        """
        control_data = [d.get(metric_name, 0) for d in exp._raw_data.get("control", [])]
        treatment_data = [d.get(metric_name, 0) for d in exp._raw_data.get("treatment", [])]

        # 如果没有原始数据，回退到使用代理方差
        if not control_data or not treatment_data:
            control_val = exp.results.get("control", {}).get(metric_name, 0)
            treatment_val = exp.results.get("treatment", {}).get(metric_name, 0)
            n_a = exp.exposures["control"]
            n_b = exp.exposures["treatment"]
            # 使用比例的标准误（Design 15.1 的公式）
            se = np.sqrt(control_val * (1 - control_val) / max(n_a, 1) +
                         treatment_val * (1 - treatment_val) / max(n_b, 1))
            if se == 0:
                return 0.0, 1.0
            z_score = (treatment_val - control_val) / se
            p_value = 2 * (1 - norm.cdf(abs(z_score)))
            return float(z_score), float(p_value)

        # 有原始数据：使用 numpy + scipy 的标准 Z-test
        group_a = np.array(control_data)
        group_b = np.array(treatment_data)

        mean_a = np.mean(group_a)
        mean_b = np.mean(group_b)
        std_a = np.std(group_a, ddof=1) if len(group_a) > 1 else 0.05
        std_b = np.std(group_b, ddof=1) if len(group_b) > 1 else 0.05
        n_a, n_b = len(group_a), len(group_b)

        # Z 分数
        se = np.sqrt(std_a**2 / n_a + std_b**2 / n_b)
        if se == 0:
            return 0.0, 1.0
        z_score = (mean_b - mean_a) / se

        # p-value (双尾检验)
        p_value = 2 * (1 - norm.cdf(abs(z_score)))

        return float(z_score), float(p_value)
