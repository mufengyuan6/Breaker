"""MultimodalModelRouter — 多模态模型路由

独立于 CostAwareRouter（CostAwareRouter 只做 LLM 路由），
本模块负责图像/视频/TTS 三类模型的选型与路由。

参考 Design v5 §2.2a.5
"""

from __future__ import annotations

import hashlib
import logging
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)


# ============================================================================
# Enums & Data Models
# ============================================================================

class ModalityType(str, Enum):
    """模态类型"""
    IMAGE = "image"
    VIDEO = "video"
    TTS = "tts"


class ModelTier(str, Enum):
    """模型档次"""
    PREMIUM = "premium"      # 高质量（Kling-Pro, GPT-4o）
    STANDARD = "standard"    # 标准（Kling-Std, TTS-HD）
    ECONOMY = "economy"      # 经济（开源模型, TTS-Lite）


@dataclass
class ModelEntry:
    """模型条目"""
    model_id: str                  # "kling-pro-v1"
    modality: ModalityType
    tier: ModelTier
    provider: str = ""             # "kling" / "openai" / "xfyun"
    max_resolution: str = "1080p"
    cost_per_call: float = 0.0     # USD
    latency_p50_ms: int = 0
    enabled: bool = True
    metadata: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "model_id": self.model_id,
            "modality": self.modality.value,
            "tier": self.tier.value,
            "provider": self.provider,
            "max_resolution": self.max_resolution,
            "cost_per_call": self.cost_per_call,
            "latency_p50_ms": self.latency_p50_ms,
            "enabled": self.enabled,
        }


@dataclass
class RouteDecision:
    """路由决策结果"""
    model_id: str
    modality: ModalityType
    tier: ModelTier
    reason: str = ""
    estimated_cost: float = 0.0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "model_id": self.model_id,
            "modality": self.modality.value,
            "tier": self.tier.value,
            "reason": self.reason,
            "estimated_cost": self.estimated_cost,
        }


# ============================================================================
# MultimodalModelRouter
# ============================================================================

class MultimodalModelRouter:
    """多模态模型路由

    路由策略：
    1. 信任等级决定 tier（L3→premium, L2→standard, L1→economy）
    2. 同 tier 内选延迟最低的
    3. 降级链：premium → standard → economy
    """

    def __init__(self, models: Optional[List[ModelEntry]] = None):
        self._models: Dict[str, ModelEntry] = {}
        if models:
            for m in models:
                self._models[m.model_id] = m
        else:
            self._load_default_models()

    def _load_default_models(self) -> None:
        """加载默认模型配置"""
        # v6: 对齐前端 ModelMarket.vue 的 7 个视频模型
        defaults = [
            # PREMIUM tier
            ModelEntry(model_id="sora", modality=ModalityType.VIDEO,
                       tier=ModelTier.PREMIUM, provider="openai",
                       cost_per_call=0.50, latency_p50_ms=12000),
            ModelEntry(model_id="veo", modality=ModalityType.VIDEO,
                       tier=ModelTier.PREMIUM, provider="google",
                       cost_per_call=0.24, latency_p50_ms=10000),
            ModelEntry(model_id="kling", modality=ModalityType.VIDEO,
                       tier=ModelTier.PREMIUM, provider="kling",
                       cost_per_call=0.15, latency_p50_ms=5000),
            # STANDARD tier
            ModelEntry(model_id="seedance", modality=ModalityType.VIDEO,
                       tier=ModelTier.STANDARD, provider="jimeng",
                       cost_per_call=0.08, latency_p50_ms=4000),
            ModelEntry(model_id="doubao", modality=ModalityType.VIDEO,
                       tier=ModelTier.STANDARD, provider="volc",
                       cost_per_call=0.06, latency_p50_ms=3500),
            # ECONOMY tier
            ModelEntry(model_id="pika", modality=ModalityType.VIDEO,
                       tier=ModelTier.ECONOMY, provider="pika",
                       cost_per_call=0.02, latency_p50_ms=6000),
            ModelEntry(model_id="wan", modality=ModalityType.VIDEO,
                       tier=ModelTier.ECONOMY, provider="wan",
                       cost_per_call=0.03, latency_p50_ms=8000),
            ModelEntry(model_id="local", modality=ModalityType.VIDEO,
                       tier=ModelTier.ECONOMY, provider="local",
                       cost_per_call=0.0, latency_p50_ms=15000),
            ModelEntry(model_id="kling-image-pro", modality=ModalityType.IMAGE,
                       tier=ModelTier.PREMIUM, provider="kling",
                       cost_per_call=0.08, latency_p50_ms=2000),
            ModelEntry(model_id="kling-image-std", modality=ModalityType.IMAGE,
                       tier=ModelTier.STANDARD, provider="kling",
                       cost_per_call=0.02, latency_p50_ms=1500),
            ModelEntry(model_id="stable-diffusion-xl", modality=ModalityType.IMAGE,
                       tier=ModelTier.ECONOMY, provider="local",
                       cost_per_call=0.0, latency_p50_ms=8000),
            ModelEntry(model_id="xfyun-tts-hd", modality=ModalityType.TTS,
                       tier=ModelTier.PREMIUM, provider="xfyun",
                       cost_per_call=0.01, latency_p50_ms=500),
            ModelEntry(model_id="xfyun-tts-std", modality=ModalityType.TTS,
                       tier=ModelTier.STANDARD, provider="xfyun",
                       cost_per_call=0.005, latency_p50_ms=300),
            ModelEntry(model_id="edge-tts", modality=ModalityType.TTS,
                       tier=ModelTier.ECONOMY, provider="microsoft",
                       cost_per_call=0.0, latency_p50_ms=200),
        ]
        for m in defaults:
            self._models[m.model_id] = m

    def route(self, modality: ModalityType,
              trust_level: str = "L1",
              prefer_tier: Optional[ModelTier] = None) -> RouteDecision:
        """路由决策

        Args:
            modality: 模态类型（image/video/tts）
            trust_level: 信任等级（L1/L2/L3）
            prefer_tier: 手动指定档位（优先于 trust_level 推断）
        """
        # 1. 确定目标 tier
        target_tier = prefer_tier or self._trust_to_tier(trust_level)

        # 2. 找匹配的模型
        candidates = [
            m for m in self._models.values()
            if m.modality == modality and m.tier == target_tier and m.enabled
        ]

        # 3. 降级链
        if not candidates:
            for fallback_tier in self._degradation_chain(target_tier):
                candidates = [
                    m for m in self._models.values()
                    if m.modality == modality and m.tier == fallback_tier and m.enabled
                ]
                if candidates:
                    target_tier = fallback_tier
                    break

        if not candidates:
            return RouteDecision(
                model_id="",
                modality=modality,
                tier=target_tier,
                reason=f"No available model for {modality.value}",
            )

        # 4. 同 tier 内选延迟最低的
        best = min(candidates, key=lambda m: m.latency_p50_ms)

        return RouteDecision(
            model_id=best.model_id,
            modality=modality,
            tier=best.tier,
            reason=f"Selected {best.model_id} ({best.tier.value}, latency={best.latency_p50_ms}ms)",
            estimated_cost=best.cost_per_call,
        )

    def register_model(self, model: ModelEntry) -> None:
        """注册模型"""
        self._models[model.model_id] = model

    def disable_model(self, model_id: str) -> None:
        """禁用模型"""
        if model_id in self._models:
            self._models[model_id].enabled = False

    def list_models(self, modality: Optional[ModalityType] = None) -> List[ModelEntry]:
        """列出模型"""
        if modality:
            return [m for m in self._models.values() if m.modality == modality]
        return list(self._models.values())

    # ------------------------------------------------------------------
    # Internal
    # ------------------------------------------------------------------

    @staticmethod
    def _trust_to_tier(trust_level: str) -> ModelTier:
        """信任等级 → 模型档位"""
        mapping = {
            "L3": ModelTier.PREMIUM,
            "L2": ModelTier.STANDARD,
            "L1": ModelTier.ECONOMY,
        }
        return mapping.get(trust_level, ModelTier.ECONOMY)

    @staticmethod
    def _degradation_chain(tier: ModelTier) -> List[ModelTier]:
        """降级链"""
        chains = {
            ModelTier.PREMIUM: [ModelTier.STANDARD, ModelTier.ECONOMY],
            ModelTier.STANDARD: [ModelTier.ECONOMY],
            ModelTier.ECONOMY: [],
        }
        return chains.get(tier, [])


# ============================================================================
# v6: R&D 动态模型评测体系
# ============================================================================

@dataclass
class ModelCallLog:
    """每次模型调用的评测记录"""
    model: str
    task_type: str
    prompt_hash: str           # prompt 内容 hash（去重用）
    latency_ms: int
    quality_score: float = 0.5  # 初始 0.5，Harness 通过后更新
    cost_usd: float = 0.0
    timestamp: datetime = field(default_factory=datetime.now)
    success: bool = True

    def to_dict(self) -> Dict[str, Any]:
        return {
            "model": self.model,
            "task_type": self.task_type,
            "prompt_hash": self.prompt_hash,
            "latency_ms": self.latency_ms,
            "quality_score": self.quality_score,
            "cost_usd": self.cost_usd,
            "timestamp": self.timestamp.isoformat(),
            "success": self.success,
        }


class ModelEvalEngine:
    """模型评测引擎——自动化 R&D 前置评测

    与光AI 人工评测 100+ 模型，Breaker 用自动日志 + KnowledgeAgent 分析。
    """

    MIN_SAMPLES = 20  # 最少 20 次同 task_type 调用才更新权重

    def __init__(self, knowledge_agent: Any = None):
        self.knowledge = knowledge_agent
        self._call_logs: List[ModelCallLog] = []

    def log_call(
        self, model: str, task_type: str, prompt: str,
        latency_ms: int, cost_usd: float, success: bool = True,
    ) -> None:
        """记录每次模型调用"""
        self._call_logs.append(ModelCallLog(
            model=model,
            task_type=task_type,
            prompt_hash=hashlib.md5(prompt.encode()).hexdigest()[:8],
            latency_ms=latency_ms,
            cost_usd=cost_usd,
            success=success,
        ))

        # 积累足够样本后触发分析
        samples = [l for l in self._call_logs if l.task_type == task_type]
        if len(samples) >= self.MIN_SAMPLES:
            self._update_model_weights(task_type, samples)

    def _update_model_weights(
        self, task_type: str, samples: List[ModelCallLog],
    ) -> None:
        """KnowledgeAgent 分析最优模型→更新路由动态权重"""
        model_stats: Dict[str, Dict[str, float]] = {}
        for s in samples:
            if s.model not in model_stats:
                model_stats[s.model] = {
                    "count": 0, "avg_latency": 0.0,
                    "avg_cost": 0.0, "success_rate": 0.0,
                }
            ms = model_stats[s.model]
            ms["count"] += 1
            ms["avg_latency"] += s.latency_ms
            ms["avg_cost"] += s.cost_usd
            ms["success_rate"] += 1.0 if s.success else 0.0

        for model, stats in model_stats.items():
            n = stats["count"]
            stats["avg_latency"] /= n
            stats["avg_cost"] /= n
            stats["success_rate"] /= n

        # 综合评分：success_rate 0.5 + latency_score 0.2 + cost_score 0.3
        if self.knowledge:
            self.knowledge.update_model_performance(task_type, model_stats)

    def update_quality_from_harness(
        self, model: str, task_type: str, harness_passed: bool,
    ) -> None:
        """Harness 通过后更新 quality_score（延迟反馈）"""
        recent = [
            l for l in self._call_logs
            if l.model == model and l.task_type == task_type
        ]
        if recent:
            recent[-1].quality_score = 1.0 if harness_passed else 0.3

    def get_stats(self, task_type: Optional[str] = None) -> Dict[str, Any]:
        """获取评测统计"""
        logs = [
            l for l in self._call_logs
            if task_type is None or l.task_type == task_type
        ]
        if not logs:
            return {"total_calls": 0, "models": {}}

        model_stats: Dict[str, Dict[str, Any]] = {}
        for l in logs:
            if l.model not in model_stats:
                model_stats[l.model] = {
                    "calls": 0, "avg_latency_ms": 0,
                    "avg_cost_usd": 0.0, "success_rate": 0.0,
                    "avg_quality": 0.0,
                }
            ms = model_stats[l.model]
            ms["calls"] += 1
            ms["avg_latency_ms"] += l.latency_ms
            ms["avg_cost_usd"] += l.cost_usd
            ms["success_rate"] += 1.0 if l.success else 0.0
            ms["avg_quality"] += l.quality_score

        for m, stats in model_stats.items():
            n = stats["calls"]
            stats["avg_latency_ms"] = round(stats["avg_latency_ms"] / n, 1)
            stats["avg_cost_usd"] = round(stats["avg_cost_usd"] / n, 4)
            stats["success_rate"] = round(stats["success_rate"] / n, 3)
            stats["avg_quality"] = round(stats["avg_quality"] / n, 2)

        return {"total_calls": len(logs), "models": model_stats}

    def recommend_model(self, task_type: str) -> Optional[str]:
        """基于历史评测数据推荐最优模型"""
        stats = self.get_stats(task_type)
        models = stats.get("models", {})
        if not models:
            return None

        # 综合评分：quality 0.4 + success_rate 0.3 - cost_penalty 0.2 - latency_penalty 0.1
        best_model = None
        best_score = -1.0
        for model, s in models.items():
            score = (
                s["avg_quality"] * 0.4
                + s["success_rate"] * 0.3
                - (s["avg_cost_usd"] / 0.15) * 0.2
                - (s["avg_latency_ms"] / 5000) * 0.1
            )
            if score > best_score:
                best_score = score
                best_model = model

        return best_model
