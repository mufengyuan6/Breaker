"""CostTracker — 费用追踪三级下钻（v6.1 互操作）

Design v6.1 §2.2.7:
- 总费用 → Phase 拆分 → API 调用明细
- 三级下钻：总览 → Phase 详情 → 单次调用
- 用于复盘页展示成本构成，优化预算分配

来源：与光同尘「费用追踪」功能启发
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any, Dict, List, Optional


class CostCategory(str, Enum):
    """费用类别"""
    LLM = "llm"                    # LLM 调用
    TTS = "tts"                    # 语音合成
    VIDEO_GENERATION = "video"     # 视频生成
    IMAGE_GENERATION = "image"     # 图片生成
    TRANSLATION = "translation"    # 翻译
    HTTP = "http"                  # HTTP 调用


class PhaseName(str, Enum):
    """生产阶段"""
    PHASE_1_SCRIPT = "phase_1_script"           # 脚本生成
    PHASE_2_TTS = "phase_2_tts"                 # 配音生成
    PHASE_3_STORYBOARD = "phase_3_storyboard"   # 分镜生成
    PHASE_4_VISUALS = "phase_4_visuals"         # 视觉生成
    PHASE_5_COMPOSITE = "phase_5_composite"     # 视频合成


@dataclass
class APICall:
    """单次 API 调用记录"""
    call_id: str
    timestamp: str
    category: CostCategory
    provider: str              # 如：xfyun / openai / doubao / vimax
    model: str                 # 如：astron-code / gpt-4 / doubao-pro
    input_tokens: int = 0
    output_tokens: int = 0
    cost_cny: float = 0.0      # 人民币费用
    duration_ms: float = 0.0   # 调用耗时（毫秒）
    status: str = "success"    # success / failed / timeout
    metadata: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "call_id": self.call_id,
            "timestamp": self.timestamp,
            "category": self.category.value,
            "provider": self.provider,
            "model": self.model,
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
            "cost_cny": self.cost_cny,
            "duration_ms": self.duration_ms,
            "status": self.status,
            "metadata": self.metadata,
        }


@dataclass
class PhaseCost:
    """单个 Phase 的费用汇总"""
    phase: PhaseName
    phase_name: str
    total_cost: float = 0.0
    call_count: int = 0
    api_calls: List[APICall] = field(default_factory=list)
    duration_ms: float = 0.0  # Phase 总耗时
    start_time: Optional[str] = None
    end_time: Optional[str] = None

    def add_call(self, call: APICall) -> None:
        self.api_calls.append(call)
        self.total_cost += call.cost_cny
        self.call_count += 1
        if self.start_time is None:
            self.start_time = call.timestamp
        self.end_time = call.timestamp

    def to_dict(self) -> Dict[str, Any]:
        return {
            "phase": self.phase.value,
            "phase_name": self.phase_name,
            "total_cost": round(self.total_cost, 4),
            "call_count": self.call_count,
            "duration_ms": self.duration_ms,
            "start_time": self.start_time,
            "end_time": self.end_time,
            "api_calls": [c.to_dict() for c in self.api_calls],
        }

    def get_cost_by_category(self) -> Dict[str, float]:
        """按类别汇总费用"""
        result: Dict[str, float] = {}
        for call in self.api_calls:
            cat = call.category.value
            result[cat] = result.get(cat, 0.0) + call.cost_cny
        return result


@dataclass
class CostBreakdown:
    """完整费用拆解（三级下钻根节点）"""
    production_id: str
    topic_id: str
    total_cost: float = 0.0
    phase_costs: Dict[PhaseName, PhaseCost] = field(default_factory=dict)
    start_time: Optional[str] = None
    end_time: Optional[str] = None
    metadata: Dict[str, Any] = field(default_factory=dict)

    PHASE_NAME_MAP = {
        PhaseName.PHASE_1_SCRIPT: "脚本生成",
        PhaseName.PHASE_2_TTS: "配音生成",
        PhaseName.PHASE_3_STORYBOARD: "分镜生成",
        PhaseName.PHASE_4_VISUALS: "视觉生成",
        PhaseName.PHASE_5_COMPOSITE: "视频合成",
    }

    def get_or_create_phase(self, phase: PhaseName) -> PhaseCost:
        """获取或创建 PhaseCost"""
        if phase not in self.phase_costs:
            self.phase_costs[phase] = PhaseCost(
                phase=phase,
                phase_name=self.PHASE_NAME_MAP.get(phase, phase.value),
            )
        return self.phase_costs[phase]

    def add_call(self, phase: PhaseName, call: APICall) -> None:
        """添加 API 调用记录"""
        phase_cost = self.get_or_create_phase(phase)
        phase_cost.add_call(call)
        self.total_cost += call.cost_cny

    def record_phase_start(self, phase: PhaseName) -> None:
        """记录 Phase 开始"""
        phase_cost = self.get_or_create_phase(phase)
        phase_cost.start_time = datetime.now().isoformat()
        if self.start_time is None:
            self.start_time = phase_cost.start_time

    def record_phase_end(self, phase: PhaseName) -> None:
        """记录 Phase 结束"""
        phase_cost = self.get_or_create_phase(phase)
        phase_cost.end_time = datetime.now().isoformat()
        self.end_time = phase_cost.end_time

    def to_dict(self) -> Dict[str, Any]:
        """序列化（三级下钻格式）"""
        return {
            "production_id": self.production_id,
            "topic_id": self.topic_id,
            "total_cost": round(self.total_cost, 4),
            "start_time": self.start_time,
            "end_time": self.end_time,
            "duration_ms": self.get_total_duration_ms(),
            "phases": {p.value: pc.to_dict() for p, pc in self.phase_costs.items()},
            "summary": self.get_summary(),
            "metadata": self.metadata,
        }

    def get_summary(self) -> Dict[str, Any]:
        """获取一级总览"""
        return {
            "total_cost": round(self.total_cost, 4),
            "total_calls": sum(p.call_count for p in self.phase_costs.values()),
            "phase_count": len(self.phase_costs),
            "duration_ms": self.get_total_duration_ms(),
            "cost_by_phase": {
                p.value: round(pc.total_cost, 4)
                for p, pc in self.phase_costs.items()
            },
        }

    def get_phase_detail(self, phase: PhaseName) -> Optional[Dict[str, Any]]:
        """获取二级 Phase 详情"""
        phase_cost = self.phase_costs.get(phase)
        if not phase_cost:
            return None

        return {
            "phase": phase.value,
            "phase_name": phase_cost.phase_name,
            "total_cost": round(phase_cost.total_cost, 4),
            "call_count": phase_cost.call_count,
            "duration_ms": phase_cost.duration_ms,
            "cost_by_category": phase_cost.get_cost_by_category(),
            "api_call_ids": [c.call_id for c in phase_cost.api_calls],
        }

    def get_api_call_detail(self, phase: PhaseName, call_id: str) -> Optional[APICall]:
        """获取三级单次调用详情"""
        phase_cost = self.phase_costs.get(phase)
        if not phase_cost:
            return None
        for call in phase_cost.api_calls:
            if call.call_id == call_id:
                return call
        return None

    def get_cost_by_category(self) -> Dict[str, float]:
        """按类别汇总全部费用"""
        result: Dict[str, float] = {}
        for phase_cost in self.phase_costs.values():
            for cat, cost in phase_cost.get_cost_by_category().items():
                result[cat] = result.get(cat, 0.0) + cost
        return result

    def get_total_duration_ms(self) -> float:
        """获取总耗时（毫秒）"""
        if self.start_time and self.end_time:
            try:
                start = datetime.fromisoformat(self.start_time.replace("Z", "+00:00"))
                end = datetime.fromisoformat(self.end_time.replace("Z", "+00:00"))
                return (end - start).total_seconds() * 1000
            except Exception:
                pass
        return sum(p.duration_ms for p in self.phase_costs.values())

    def get_most_expensive_phase(self) -> Optional[PhaseName]:
        """获取最贵的 Phase"""
        if not self.phase_costs:
            return None
        return max(self.phase_costs.items(), key=lambda x: x[1].total_cost)[0]

    def get_failed_calls(self) -> List[APICall]:
        """获取所有失败的调用"""
        failed = []
        for phase_cost in self.phase_costs.values():
            for call in phase_cost.api_calls:
                if call.status != "success":
                    failed.append(call)
        return failed


class CostTracker:
    """费用追踪器（全局单例模式）"""

    _instance: Optional[CostTracker] = None
    _breakdowns: Dict[str, CostBreakdown] = {}

    def __new__(cls) -> CostTracker:
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance

    def start_production(self, production_id: str, topic_id: str) -> CostBreakdown:
        """开始追踪一个生产任务"""
        breakdown = CostBreakdown(
            production_id=production_id,
            topic_id=topic_id,
            start_time=datetime.now().isoformat(),
        )
        self._breakdowns[production_id] = breakdown
        return breakdown

    def get_breakdown(self, production_id: str) -> Optional[CostBreakdown]:
        """获取费用拆解"""
        return self._breakdowns.get(production_id)

    def record_call(
        self,
        production_id: str,
        phase: PhaseName,
        call: APICall,
    ) -> None:
        """记录 API 调用"""
        breakdown = self._breakdowns.get(production_id)
        if breakdown:
            breakdown.add_call(phase, call)

    def end_production(self, production_id: str) -> Optional[CostBreakdown]:
        """结束追踪，返回最终费用拆解"""
        breakdown = self._breakdowns.get(production_id)
        if breakdown:
            breakdown.end_time = datetime.now().isoformat()
        return breakdown

    def get_all_breakdowns(self) -> Dict[str, CostBreakdown]:
        """获取所有追踪中的费用拆解"""
        return self._breakdowns.copy()

    def clear(self) -> None:
        """清除所有追踪（测试用）"""
        self._breakdowns.clear()


# ============================================================================
# 工具函数
# ============================================================================

def estimate_llm_cost(
    input_tokens: int,
    output_tokens: int,
    model: str = "gpt-4",
) -> float:
    """估算 LLM 调用费用（人民币）

    价格参考（2024年）：
    - GPT-4: 输入 $0.03/1K, 输出 $0.06/1K → 约 ¥0.22/1K, ¥0.44/1K
    - 讯飞: 约 ¥0.012/1K tokens
    """
    rates = {
        "gpt-4": (0.22, 0.44),
        "gpt-3.5": (0.015, 0.03),
        "xfyun": (0.012, 0.012),
        "default": (0.05, 0.1),
    }
    in_rate, out_rate = rates.get(model, rates["default"])
    return (input_tokens / 1000 * in_rate) + (output_tokens / 1000 * out_rate)


def estimate_video_cost(
    duration_sec: float,
    resolution: str = "1080p",
    provider: str = "doubao",
) -> float:
    """估算视频生成费用（人民币）"""
    # 参考价格
    rates = {
        "doubao": 0.5,      # 5毛/秒
        "vimax": 2.0,       # 2元/秒
        "kling": 1.5,       # 1.5元/秒
        "sora": 5.0,        # 5元/秒
    }
    rate = rates.get(provider, 1.0)
    return duration_sec * rate


def create_call_record(
    category: CostCategory,
    provider: str,
    model: str,
    cost_cny: float,
    **kwargs,
) -> APICall:
    """工厂函数：创建 API 调用记录"""
    return APICall(
        call_id=kwargs.get("call_id", f"call_{datetime.now().timestamp()}"),
        timestamp=datetime.now().isoformat(),
        category=category,
        provider=provider,
        model=model,
        cost_cny=cost_cny,
        input_tokens=kwargs.get("input_tokens", 0),
        output_tokens=kwargs.get("output_tokens", 0),
        duration_ms=kwargs.get("duration_ms", 0.0),
        status=kwargs.get("status", "success"),
        metadata=kwargs.get("metadata", {}),
    )
