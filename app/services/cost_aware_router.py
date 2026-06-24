"""Cost-Aware Router — LLM 模型路由调度器（v3 新增，P1）

三维度路由：
1. 模型路由：按任务复杂度选择模型（高/中/低配）
2. 缓存路由：命中即返回缓存结果
3. 回退路由：主模型不可用时降级（三级回退链）

设计决策（Design_v3 §2.8）：
独立于 IntentRouter（渲染引擎路由），两者并行存在。
通过 Feature Flag 联动（cost_aware_routing 开关）。
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from enum import Enum
from typing import Dict, List, Optional


class ModelTier(Enum):
    HIGH = "high"         # GPT-4o / 等效高配
    MEDIUM = "medium"     # GPT-4o-mini / 等效中配
    LOW = "low"           # Gemini Flash / 等效低配
    FALLBACK = "fallback" # 预置文案 / 模板降级


@dataclass
class RouteDecision:
    """路由决策结果"""
    model_tier: ModelTier
    model_name: str
    reason: str
    cache_hit: bool = False
    cache_key: str = ""
    fallback_chain: List[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "model_tier": self.model_tier.value,
            "model_name": self.model_name,
            "reason": self.reason,
            "cache_hit": self.cache_hit,
            "cache_key": self.cache_key,
            "fallback_chain": self.fallback_chain,
        }


class CostAwareRouter:
    """Cost-Aware LLM 路由调度器

    用法:
        router = CostAwareRouter(memory_manager=mm, feature_flag=ff)
        decision = router.route("script_generation", complexity="high",
                                cache_key="script:topic_123:abc")
        if decision.cache_hit:
            return cached_result
        else:
            result = call_llm(decision.model_name, prompt)
    """

    # 任务复杂度 → 模型映射
    TASK_MODEL_MAP: Dict[str, dict] = {
        "script_generation": {
            "high":   {"model": "gpt-4o",       "condition": "complex_topic"},
            "medium": {"model": "gpt-4o-mini",  "condition": "standard"},
            "low":    {"model": "gemini-flash",  "condition": "remotion_simple"},
        },
        "topic_scoring": {
            "high":   {"model": "gpt-4o",       "condition": "new_niche"},
            "medium": {"model": "gpt-4o-mini",  "condition": "known_top3_niche"},
            "low":    {"model": "gpt-4o-mini",  "condition": "always"},
        },
        "attribution_analysis": {
            "high":   {"model": "gpt-4o",       "condition": "long_time_span"},
            "medium": {"model": "gpt-4o-mini",  "condition": "short_time_span"},
            "low":    {"model": "gpt-4o-mini",  "condition": "always"},
        },
        "translation": {
            "low": {"model": "gpt-4o-mini", "condition": "always"},
        },
    }

    # 回退链（从当前 tier 逐个降级）
    FALLBACK_CHAIN: Dict[ModelTier, List[ModelTier]] = {
        ModelTier.HIGH:     [ModelTier.MEDIUM, ModelTier.LOW, ModelTier.FALLBACK],
        ModelTier.MEDIUM:   [ModelTier.LOW, ModelTier.FALLBACK],
        ModelTier.LOW:      [ModelTier.FALLBACK],
        ModelTier.FALLBACK: [],
    }

    def __init__(self, memory_manager=None, feature_flag=None):
        """
        Args:
            memory_manager: MemoryManager 实例（提供 LLM 缓存）
            feature_flag: FeatureFlag 实例（控制路由开关）
        """
        self._memory = memory_manager
        self._flags = feature_flag

    def route(
        self,
        task_type: str,
        complexity: str = "medium",
        cache_key: Optional[str] = None,
        timeout_ms: int = 5000,
    ) -> RouteDecision:
        """路由决策（三维度）"""
        # 1. Feature Flag 检查
        if self._flags is not None and not self._flags.is_enabled("cost_aware_routing"):
            default_model = self._get_default_model(task_type)
            decision = RouteDecision(
                model_tier=ModelTier.HIGH,
                model_name=default_model,
                reason="routing_disabled_use_default",
            )
            self._publish_route_event(decision, task_type, complexity)
            return decision

        # 2. 缓存路由
        if cache_key and self._memory:
            try:
                cached = self._memory.get_llm_cache(cache_key)
                if cached:
                    decision = RouteDecision(
                        model_tier=ModelTier.MEDIUM,
                        model_name="cache",
                        reason="cache_hit",
                        cache_hit=True,
                        cache_key=cache_key,
                    )
                    self._publish_route_event(decision, task_type, complexity)
                    return decision
            except Exception as e:
                logger.warning("Cost-aware route decision failed for %s: %s", task_type, e)
                pass

        # 3. 模型路由（按复杂度）
        task_config = self.TASK_MODEL_MAP.get(task_type, {})
        tier = self._complexity_to_tier(complexity)
        model_config = task_config.get(
            tier.value,
            task_config.get("medium", {"model": "gpt-4o-mini"})
        )
        model_name = model_config.get("model", "gpt-4o-mini")

        decision = RouteDecision(
            model_tier=tier,
            model_name=model_name,
            reason=f"complexity={complexity}, tier={tier.value}",
            cache_key=cache_key or "",
            fallback_chain=[t.value for t in self.FALLBACK_CHAIN.get(tier, [])],
        )
        self._publish_route_event(decision, task_type, complexity)
        return decision

    def route_fallback(self, current_tier: ModelTier, reason: str) -> RouteDecision:
        """回退路由"""
        chain = self.FALLBACK_CHAIN.get(current_tier, [ModelTier.FALLBACK])
        if not chain:
            decision = RouteDecision(
                model_tier=ModelTier.FALLBACK,
                model_name="fallback_template",
                reason=f"all_models_exhausted, original={reason}",
            )
            self._publish_route_event(decision, "fallback", "low")
            return decision

        next_tier = chain[0]
        model_name = self._tier_to_default_model(next_tier)
        decision = RouteDecision(
            model_tier=next_tier,
            model_name=model_name,
            reason=f"fallback_from_{current_tier.value}, reason={reason}",
            fallback_chain=[t.value for t in self.FALLBACK_CHAIN.get(next_tier, [])],
        )
        self._publish_route_event(decision, "fallback", next_tier.value)
        return decision

    def get_status(self) -> dict:
        """获取路由系统当前状态"""
        enabled = True
        if self._flags is not None:
            enabled = self._flags.is_enabled("cost_aware_routing")
        return {
            "enabled": enabled,
            "available_tiers": [t.value for t in ModelTier],
            "task_types": list(self.TASK_MODEL_MAP.keys()),
        }

    def _complexity_to_tier(self, complexity: str) -> ModelTier:
        mapping = {
            "high": ModelTier.HIGH,
            "medium": ModelTier.MEDIUM,
            "low": ModelTier.LOW,
        }
        return mapping.get(complexity, ModelTier.MEDIUM)

    def _get_default_model(self, task_type: str) -> str:
        """获取任务类型的默认高配模型"""
        task_config = self.TASK_MODEL_MAP.get(task_type, {})
        high_config = task_config.get("high", task_config.get("medium", {}))
        return high_config.get("model", "gpt-4o-mini")

    def _tier_to_default_model(self, tier: ModelTier) -> str:
        """tier → 默认模型名"""
        mapping = {
            ModelTier.HIGH: "gpt-4o",
            ModelTier.MEDIUM: "gpt-4o-mini",
            ModelTier.LOW: "gemini-flash",
            ModelTier.FALLBACK: "fallback_template",
        }
        return mapping.get(tier, "gpt-4o-mini")

    def _publish_route_event(
        self, decision: RouteDecision, task_type: str, complexity: str
    ) -> None:
        """发布 LLM_ROUTE_DECIDED 事件（v3 可观测性）"""
        try:
            from app.event_bus import EventBus
            EventBus.publish(
                "LLM_ROUTE_DECIDED",
                "cost_aware_router",
                {
                    "task_type": task_type,
                    "complexity": complexity,
                    **decision.to_dict(),
                },
            )
        except Exception:
            pass  # EventBus 不可用时静默跳过