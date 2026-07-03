"""MultimodalCostTracker — 多模态 API 成本追踪

独立于 TokenBudgetManager（只追踪 LLM Token 成本），
本模块追踪图像/视频/TTS 三类 API 的调用成本。

参考 Design v5 §2.2a.5
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)


@dataclass
class CostRecord:
    """单次 API 调用成本记录"""
    model_id: str
    modality: str               # image / video / tts
    cost_usd: float
    call_time: str = ""
    topic_id: str = ""
    user_id: str = ""
    metadata: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "model_id": self.model_id,
            "modality": self.modality,
            "cost_usd": self.cost_usd,
            "call_time": self.call_time,
            "topic_id": self.topic_id,
            "user_id": self.user_id,
        }


@dataclass
class CostSummary:
    """成本汇总"""
    total_usd: float = 0.0
    by_modality: Dict[str, float] = field(default_factory=dict)
    by_model: Dict[str, float] = field(default_factory=dict)
    call_count: int = 0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "total_usd": self.total_usd,
            "by_modality": self.by_modality,
            "by_model": self.by_model,
            "call_count": self.call_count,
        }


class MultimodalCostTracker:
    """多模态 API 成本追踪

    职责：
    1. 记录每次 API 调用的成本
    2. 按模态/模型/用户汇总
    3. 成本超限告警
    """

    def __init__(self, budget_limit_usd: float = 100.0):
        """
        Args:
            budget_limit_usd: 预算上限（USD）
        """
        self.budget_limit_usd = budget_limit_usd
        self._records: List[CostRecord] = []

    def record(self, model_id: str, modality: str, cost_usd: float,
               topic_id: str = "", user_id: str = "",
               metadata: Optional[Dict[str, Any]] = None) -> None:
        """记录一次 API 调用成本"""
        record = CostRecord(
            model_id=model_id,
            modality=modality,
            cost_usd=cost_usd,
            call_time=datetime.now().isoformat(),
            topic_id=topic_id,
            user_id=user_id,
            metadata=metadata or {},
        )
        self._records.append(record)

        # 超限告警
        current_total = sum(r.cost_usd for r in self._records)
        if current_total > self.budget_limit_usd:
            logger.warning(
                "Multimodal cost exceeded budget: $%.2f > $%.2f",
                current_total, self.budget_limit_usd,
            )

    def get_summary(self, topic_id: Optional[str] = None,
                    user_id: Optional[str] = None) -> CostSummary:
        """获取成本汇总"""
        records = self._records
        if topic_id:
            records = [r for r in records if r.topic_id == topic_id]
        if user_id:
            records = [r for r in records if r.user_id == user_id]

        by_modality: Dict[str, float] = {}
        by_model: Dict[str, float] = {}
        for r in records:
            by_modality[r.modality] = by_modality.get(r.modality, 0.0) + r.cost_usd
            by_model[r.model_id] = by_model.get(r.model_id, 0.0) + r.cost_usd

        return CostSummary(
            total_usd=sum(r.cost_usd for r in records),
            by_modality=by_modality,
            by_model=by_model,
            call_count=len(records),
        )

    def is_within_budget(self) -> bool:
        """是否在预算内"""
        return sum(r.cost_usd for r in self._records) <= self.budget_limit_usd

    def reset(self) -> None:
        """重置记录"""
        self._records = []
