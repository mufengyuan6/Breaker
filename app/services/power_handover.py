"""PowerHandoverFSM — 权力交接有限状态机

状态转换：
draft_pending → draft_confirmed → production_mode
                ↑                    │
                └────────────────────┘ (暂停生产回到编辑)

每个状态对应不同的 AI 对话位置和交互模式：
- draft_pending: AI对话居中，主导引导
- draft_confirmed: AI对话退至右侧，用户主导
- production_mode: AI待命，仅响应求助

参考 ClawReel HITL Checkpoint 设计：每次状态转换记录结构化日志用于复盘归因。
"""

from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Any, Dict, Optional


class ProductionMode(str, Enum):
    """生产模式状态"""
    DRAFT_PENDING = "draft_pending"       # AI 初稿前居中主导
    DRAFT_CONFIRMED = "draft_confirmed"   # AI 退让为助手
    PRODUCTION_MODE = "production_mode"   # AI 待命


class PowerHandoverFSM:
    """权力交接有限状态机

    职责：
    1. 管理 draft_pending → confirmed → production_mode 三态转换
    2. 每个状态提供 AI 行为配置（对话位置/主动性/建议频率）
    3. 状态转换时记录结构化 Checkpoint 日志
    4. 提供当前状态下用户可触发的事件列表
    """

    TRANSITIONS: Dict[ProductionMode, Dict[str, ProductionMode]] = {
        ProductionMode.DRAFT_PENDING: {
            "confirm_draft": ProductionMode.DRAFT_CONFIRMED,
        },
        ProductionMode.DRAFT_CONFIRMED: {
            "start_production": ProductionMode.PRODUCTION_MODE,
            "edit_draft": ProductionMode.DRAFT_PENDING,
        },
        ProductionMode.PRODUCTION_MODE: {
            "pause_production": ProductionMode.DRAFT_CONFIRMED,
        },
    }

    AI_BEHAVIOR: Dict[ProductionMode, Dict[str, str]] = {
        ProductionMode.DRAFT_PENDING: {
            "dialog_position": "center",
            "proactivity": "high",
            "suggestion_frequency": "high",
        },
        ProductionMode.DRAFT_CONFIRMED: {
            "dialog_position": "right",
            "proactivity": "low",
            "suggestion_frequency": "medium",
        },
        ProductionMode.PRODUCTION_MODE: {
            "dialog_position": "right",
            "proactivity": "standby",
            "suggestion_frequency": "low",
        },
    }

    def __init__(
        self,
        initial_state: ProductionMode = ProductionMode.DRAFT_PENDING,
        trace_manager: Any = None,
    ):
        self._state: ProductionMode = initial_state
        self._trace = trace_manager
        self._checkpoints: list[Dict[str, Any]] = []

    # ------------------------------------------------------------------
    # Properties
    # ------------------------------------------------------------------

    @property
    def state(self) -> ProductionMode:
        return self._state

    @property
    def checkpoints(self) -> list:
        return list(self._checkpoints)

    # ------------------------------------------------------------------
    # Core: Transition
    # ------------------------------------------------------------------

    def transition(
        self,
        event: str,
        user_input: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """状态转换 + Checkpoint 日志

        Args:
            event: 事件名（confirm_draft / start_production / edit_draft / pause_production）
            user_input: 用户触发状态转换时的上下文（可选）

        Returns:
            checkpoint 字典

        Raises:
            ValueError: 当前状态下该事件不允许转换
        """
        old_state = self._state
        allowed = self.TRANSITIONS.get(self._state, {})

        if event not in allowed:
            raise ValueError(
                f"Invalid transition: from '{self._state.value}' with event '{event}'. "
                f"Allowed: {list(allowed.keys())}"
            )

        self._state = allowed[event]

        checkpoint: Dict[str, Any] = {
            "from_state": old_state.value,
            "to_state": self._state.value,
            "event": event,
            "user_input": user_input or {},
            "ai_behavior": self.get_ai_behavior(),
            "timestamp": datetime.now().isoformat(),
        }

        self._checkpoints.append(checkpoint)

        if self._trace and hasattr(self._trace, "record_checkpoint"):
            self._trace.record_checkpoint(checkpoint)

        return checkpoint

    # ------------------------------------------------------------------
    # Behavior
    # ------------------------------------------------------------------

    def get_ai_behavior(self) -> Dict[str, str]:
        """获取当前 AI 行为配置"""
        return dict(self.AI_BEHAVIOR.get(self._state, {}))

    def get_available_events(self) -> list[str]:
        """获取当前状态下可触发的事件列表"""
        return list(self.TRANSITIONS.get(self._state, {}).keys())

    def is_ai_leading(self) -> bool:
        """AI 是否处于主导状态"""
        return self._state == ProductionMode.DRAFT_PENDING

    def is_production_active(self) -> bool:
        """是否处于生产模式"""
        return self._state == ProductionMode.PRODUCTION_MODE

    # ------------------------------------------------------------------
    # Reset
    # ------------------------------------------------------------------

    def reset(self) -> None:
        """重置到初始状态"""
        self._state = ProductionMode.DRAFT_PENDING
        self._checkpoints = []