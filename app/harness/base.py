"""Harness 规则引擎 — 基类与执行框架

5 层规则按优先级降序执行（Design 21.2）：
1. L0_asset       — 资产完整性（文件存在/大小/比例/时长） → reject
2. L1_render      — 渲染健康（黑帧/静音段/时长偏差）     → reject
3. L2_subtitle    — 字幕质量（音画同步/清晰度）           → reject 或 warn
4. L3_ai_taste    — 去AI味（5条规则）                     → reject 或 warn
5. L4_platform    — 平台规则（运营策略/海外合规/视频质检） → reject 或 warn

任一层 reject 立即终止后续层。
"""
from __future__ import annotations
import logging
import time
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Callable, Optional, Protocol

logger = logging.getLogger(__name__)


class RuleAction(str, Enum):
    PASS = "pass"                       # 通过
    ALLOW = "allow"                     # 允许通过
    ALLOW_WITH_WARNING = "allow_with_warning"  # 允许但有警告
    REJECT = "reject"                   # 拒绝（硬性终止）
    REGENERATE = "regenerate"          # 要求重新生成
    MANUAL_REVIEW = "manual_review"     # 要求人工审核


@dataclass
class RuleResult:
    """单条规则评估结果"""
    rule_name: str
    layer: str
    action: RuleAction
    message: str = ""
    triggered: bool = True              # 是否触发（条件成立）
    extra: dict = field(default_factory=dict)


@dataclass
class HarnessResult:
    """整次 harness 执行的总结果"""
    passed: bool                       # 是否最终通过（没有 reject）
    actions: list[RuleAction]          # 收集到的所有 action
    rule_results: list[RuleResult]     # 所有触发的规则详情
    rejected_at_layer: Optional[str] = None  # 如果被 reject，记录在哪一层
    audit_id: str = ""                 # 审计标识
    timestamp: float = 0.0
    warnings: list[str] = field(default_factory=list)

    @property
    def has_reject(self) -> bool:
        return RuleAction.REJECT in self.actions

    @property
    def has_regenerate(self) -> bool:
        return RuleAction.REGENERATE in self.actions

    @property
    def needs_manual_review(self) -> bool:
        return RuleAction.MANUAL_REVIEW in self.actions


class Rule(Protocol):
    """规则协议 — 任何 callable 实现这个接口都能作为规则

    约定：函数签名 (ctx: dict) -> Optional[RuleResult]
    返回 None 表示条件不触发（pass）；返回 RuleResult 表示触发。
    """
    name: str
    layer: str

    def __call__(self, ctx: dict) -> Optional[RuleResult]: ...


@dataclass
class FunctionRule:
    """通用函数规则 — 把一个 callable 包装成 Rule"""
    name: str
    layer: str
    func: Callable[[dict], Optional[RuleResult]]
    description: str = ""

    def __call__(self, ctx: dict) -> Optional[RuleResult]:
        return self.func(ctx)


class BaseHarness:
    """规则引擎基类

    使用方式:
        harness = BaseHarness()
        harness.register_rule("hard", "duration_check", my_check_func)
        result = harness.run({"video": {...}, "config": {...}, "market": "cn"})
    """

    # 5 层规则的执行顺序（Design 21.2: L0→L1→L2→L3→L4）
    LAYER_ORDER = ["L0_asset", "L1_render", "L2_subtitle", "L3_ai_taste", "L4_platform"]

    def __init__(self):
        # layer -> list of (name, rule_callable)
        self._rules: dict[str, list[tuple[str, Rule]]] = {
            layer: [] for layer in self.LAYER_ORDER
        }
        self._audit_log: list[dict] = []

    def register_rule(self, layer: str, name: str,
                      func: Callable[[dict], Optional[RuleResult]]) -> None:
        """注册一条规则到指定层"""
        if layer not in self.LAYER_ORDER:
            raise ValueError(
                f"Unknown layer: {layer}. Valid: {self.LAYER_ORDER}"
            )
        rule = FunctionRule(name=name, layer=layer, func=func)
        self._rules[layer].append((name, rule))

    def clear_rules(self, layer: Optional[str] = None) -> None:
        """清空某层或所有规则"""
        if layer is None:
            for k in self._rules:
                self._rules[k] = []
        else:
            self._rules[layer] = []

    def rule_count(self, layer: Optional[str] = None) -> int:
        if layer is None:
            return sum(len(rules) for rules in self._rules.values())
        return len(self._rules.get(layer, []))

    def run(self, ctx: dict) -> HarnessResult:
        """对 ctx 执行所有规则，按层顺序，遇到 reject 立即终止"""
        import uuid
        audit_id = str(uuid.uuid4())
        timestamp = time.time()

        result = HarnessResult(
            passed=True,
            actions=[],
            rule_results=[],
            audit_id=audit_id,
            timestamp=timestamp,
        )

        for layer in self.LAYER_ORDER:
            for name, rule in self._rules.get(layer, []):
                try:
                    rule_result = rule(ctx)
                except Exception as e:
                    logger.error(
                        "Rule %s/%s raised: %s", layer, name, e
                    )
                    rule_result = RuleResult(
                        rule_name=name,
                        layer=layer,
                        action=RuleAction.REJECT,
                        message=f"Rule raised exception: {e}",
                        triggered=True,
                    )

                if rule_result is None:
                    continue  # 条件未触发

                result.rule_results.append(rule_result)
                result.actions.append(rule_result.action)

                if rule_result.action == RuleAction.ALLOW_WITH_WARNING:
                    result.warnings.append(
                        f"[{layer}/{name}] {rule_result.message}"
                    )

                if rule_result.action == RuleAction.REJECT:
                    result.passed = False
                    result.rejected_at_layer = layer
                    self._audit_log.append({
                        "audit_id": audit_id,
                        "timestamp": timestamp,
                        "layer": layer,
                        "rule": name,
                        "action": "reject",
                        "message": rule_result.message,
                        "passed": False,
                    })
                    return result

                if rule_result.action == RuleAction.MANUAL_REVIEW:
                    # 阻断自动发布，要求人工审核
                    result.passed = False
                    result.warnings.append(
                        f"[{layer}/{name}] 需人工审核: {rule_result.message}"
                    )
                    self._audit_log.append({
                        "audit_id": audit_id,
                        "timestamp": timestamp,
                        "layer": layer,
                        "rule": name,
                        "action": "manual_review",
                        "message": rule_result.message,
                        "passed": False,
                    })
                    return result

                if rule_result.action == RuleAction.REGENERATE:
                    # 要求重生成，记录日志但不终止
                    self._audit_log.append({
                        "audit_id": audit_id,
                        "timestamp": timestamp,
                        "layer": layer,
                        "rule": name,
                        "action": "regenerate",
                        "message": rule_result.message,
                    })

            self._audit_log.append({
                "audit_id": audit_id,
                "timestamp": timestamp,
                "layer": layer,
                "action": "layer_completed",
                "rule_count": len(self._rules.get(layer, [])),
            })

        self._audit_log.append({
            "audit_id": audit_id,
            "timestamp": timestamp,
            "action": "harness_completed",
            "passed": result.passed,
            "warnings_count": len(result.warnings),
        })
        return result

    # ========== v3: 单层/多层检查方法 ==========

    def check_layer(self, layer: str, **kwargs) -> HarnessResult:
        """检查单层规则（v3: 用于 Harness 前移触发）

        Args:
            layer: 层名（如 "L0_asset", "L3_ai_taste"）
            **kwargs: 传递给规则的上下文参数

        Returns:
            HarnessResult: 该层所有规则的执行结果
        """
        layer_idx = self.LAYER_ORDER.index(layer) if layer in self.LAYER_ORDER else -1
        if layer_idx < 0:
            return HarnessResult(passed=True, actions=[], rule_results=[])

        import uuid
        audit_id = str(uuid.uuid4())
        timestamp = time.time()

        result = HarnessResult(
            passed=True,
            actions=[],
            rule_results=[],
            audit_id=audit_id,
            timestamp=timestamp,
        )

        for name, rule in self._rules.get(layer, []):
            try:
                rule_result = rule(kwargs)
            except Exception as e:
                logger.error("Rule %s/%s raised: %s", layer, name, e)
                rule_result = RuleResult(
                    rule_name=name, layer=layer,
                    action=RuleAction.REJECT,
                    message=f"Rule raised exception: {e}",
                    triggered=True,
                )

            if rule_result is None:
                continue

            result.rule_results.append(rule_result)
            result.actions.append(rule_result.action)

            if rule_result.action == RuleAction.ALLOW_WITH_WARNING:
                result.warnings.append(f"[{layer}/{name}] {rule_result.message}")

            if rule_result.action == RuleAction.REJECT:
                result.passed = False
                result.rejected_at_layer = layer
                return result

            if rule_result.action == RuleAction.MANUAL_REVIEW:
                result.passed = False
                result.warnings.append(
                    f"[{layer}/{name}] 需人工审核: {rule_result.message}"
                )
                return result

        return result

    def check_layers(self, layers: list[str], **kwargs) -> HarnessResult:
        """检查多层规则（v3: 支持指定层列表）

        Args:
            layers: 层名列表（如 ["L1_render", "L2_subtitle", "L4_platform"]）
            **kwargs: 传递给规则的上下文参数

        Returns:
            HarnessResult: 指定层所有规则的执行结果
        """
        import uuid
        audit_id = str(uuid.uuid4())
        timestamp = time.time()

        result = HarnessResult(
            passed=True,
            actions=[],
            rule_results=[],
            audit_id=audit_id,
            timestamp=timestamp,
        )

        for layer in layers:
            layer_result = self.check_layer(layer, **kwargs)
            result.rule_results.extend(layer_result.rule_results)
            result.actions.extend(layer_result.actions)
            result.warnings.extend(layer_result.warnings)

            if not layer_result.passed:
                result.passed = False
                result.rejected_at_layer = layer
                return result

        return result

    def get_audit_log(self) -> list[dict]:
        return [dict(entry) for entry in self._audit_log]

    def clear_audit_log(self) -> None:
        self._audit_log.clear()
