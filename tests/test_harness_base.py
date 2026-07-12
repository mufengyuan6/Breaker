"""BaseHarness 规则引擎测试"""

import pytest
from app.harness.base import (
    BaseHarness, HarnessResult, RuleAction, RuleResult,
)


@pytest.fixture
def harness():
    return BaseHarness()


# ============== 注册 / 计数 ==============

class TestRegistration:

    def test_initial_rules_empty(self, harness):
        assert harness.rule_count() == 0
        for layer in BaseHarness.LAYER_ORDER:
            assert harness.rule_count(layer) == 0

    def test_register_rule_increments(self, harness):
        harness.register_rule("L0_asset", "r1", lambda ctx: None)
        assert harness.rule_count() == 1
        assert harness.rule_count("L0_asset") == 1

    def test_register_invalid_layer_raises(self, harness):
        with pytest.raises(ValueError, match="Unknown layer"):
            harness.register_rule("invalid_layer", "r", lambda ctx: None)

    def test_register_old_layer_name_raises(self, harness):
        """旧层名 hard 不再有效，应抛 ValueError"""
        with pytest.raises(ValueError, match="Unknown layer"):
            harness.register_rule("hard", "r", lambda ctx: None)

    def test_clear_all_rules(self, harness):
        harness.register_rule("L0_asset", "r1", lambda ctx: None)
        harness.register_rule("L1_render", "r2", lambda ctx: None)
        harness.clear_rules()
        assert harness.rule_count() == 0

    def test_clear_one_layer(self, harness):
        harness.register_rule("L0_asset", "r1", lambda ctx: None)
        harness.register_rule("L1_render", "r2", lambda ctx: None)
        harness.clear_rules("L0_asset")
        assert harness.rule_count("L0_asset") == 0
        assert harness.rule_count("L1_render") == 1


# ============== 执行顺序 / 终止 ==============

class TestExecution:

    def test_no_rules_passes(self, harness):
        result = harness.run({})
        assert result.passed is True
        assert result.has_reject is False
        assert len(result.rule_results) == 0
        assert result.rejected_at_layer is None

    def test_rule_not_triggered_returns_none(self, harness):
        """规则返回 None 表示条件未触发"""
        harness.register_rule("L0_asset", "noop", lambda ctx: None)
        result = harness.run({})
        assert result.passed is True
        assert len(result.rule_results) == 0

    def test_rule_triggered_with_allow(self, harness):
        def rule(ctx):
            return RuleResult(
                rule_name="test", layer="L0_asset",
                action=RuleAction.ALLOW, message="ok"
            )
        harness.register_rule("L0_asset", "test", rule)
        result = harness.run({})
        assert result.passed is True
        assert len(result.rule_results) == 1
        assert result.rule_results[0].rule_name == "test"

    def test_rule_reject_terminates(self, harness):
        """reject 立即终止后续层"""
        executed = []
        def reject_rule(ctx):
            executed.append("L0_asset")
            return RuleResult(
                rule_name="hard1", layer="L0_asset",
                action=RuleAction.REJECT, message="rejected"
            )
        def later_rule(ctx):
            executed.append("L1_render")
            return None
        harness.register_rule("L0_asset", "hard1", reject_rule)
        harness.register_rule("L1_render", "biz1", later_rule)

        result = harness.run({})
        assert result.passed is False
        assert result.has_reject is True
        assert result.rejected_at_layer == "L0_asset"
        assert "L0_asset" in executed
        assert "L1_render" not in executed  # 后续层没有执行

    def test_allow_with_warning_collects_warning(self, harness):
        def warn_rule(ctx):
            return RuleResult(
                rule_name="w1", layer="L4_platform",
                action=RuleAction.ALLOW_WITH_WARNING, message="warn msg"
            )
        harness.register_rule("L4_platform", "w1", warn_rule)
        result = harness.run({})
        assert result.passed is True
        assert len(result.warnings) == 1
        assert "warn msg" in result.warnings[0]

    def test_regenerate_does_not_terminate(self, harness):
        """regenerate 不终止，但记录在 actions"""
        executed = []
        def regen_rule(ctx):
            executed.append("L0_asset")
            return RuleResult(
                rule_name="regen1", layer="L0_asset",
                action=RuleAction.REGENERATE, message="please regen"
            )
        def later(ctx):
            executed.append("L1_render")
            return None
        harness.register_rule("L0_asset", "regen1", regen_rule)
        harness.register_rule("L1_render", "later", later)
        result = harness.run({})
        assert result.passed is True
        assert result.has_regenerate is True
        assert "L0_asset" in executed
        assert "L1_render" in executed

    def test_layer_order(self, harness):
        """规则按 L0_asset → L1_render → L2_subtitle → L3_ai_taste → L4_platform 顺序"""
        execution_order = []
        for layer in BaseHarness.LAYER_ORDER:
            def make_rule(l):
                def rule(ctx):
                    execution_order.append(l)
                    return None
                return rule
            harness.register_rule(layer, f"r_{layer}", make_rule(layer))
        harness.run({})
        assert execution_order == BaseHarness.LAYER_ORDER


# ============== 异常处理 ==============

class TestExceptionHandling:

    def test_rule_raises_becomes_reject(self, harness):
        """规则抛异常 → 自动转换为 reject"""
        def bad_rule(ctx):
            raise RuntimeError("boom")
        harness.register_rule("L0_asset", "bad", bad_rule)
        result = harness.run({})
        assert result.passed is False
        assert result.has_reject is True
        assert "boom" in result.rule_results[0].message

    def test_rule_raises_does_not_crash_harness(self, harness):
        def bad_rule(ctx):
            raise ValueError("bad")
        def later(ctx):
            return None
        harness.register_rule("L0_asset", "bad", bad_rule)
        harness.register_rule("L1_render", "later", later)
        # 不应抛出异常
        result = harness.run({})
        assert result.passed is False  # 因为 L0_asset 层 reject


# ============== 审计日志 ==============

class TestAuditLog:

    def test_audit_log_on_completion(self, harness):
        harness.register_rule("L0_asset", "r1", lambda ctx: None)
        harness.run({})
        log = harness.get_audit_log()
        # 5 个 layer_completed + 1 harness_completed + 1 audit
        assert any(e["action"] == "harness_completed" for e in log)
        assert any(e["action"] == "layer_completed" and e["layer"] == "L0_asset" for e in log)

    def test_audit_log_on_reject(self, harness):
        def reject(ctx):
            return RuleResult(
                rule_name="r", layer="L0_asset",
                action=RuleAction.REJECT, message="no"
            )
        harness.register_rule("L0_asset", "r", reject)
        harness.run({})
        log = harness.get_audit_log()
        # 应该有 reject 记录
        assert any(e["action"] == "reject" and e["rule"] == "r" for e in log)

    def test_clear_audit_log(self, harness):
        harness.run({})
        harness.clear_audit_log()
        assert len(harness.get_audit_log()) == 0

    def test_audit_log_returns_copy(self, harness):
        harness.run({})
        log = harness.get_audit_log()
        log.clear()
        assert len(harness.get_audit_log()) > 0  # 不受外部影响


# ============== Helper properties ==============

class TestResultProperties:

    def test_needs_manual_review(self, harness):
        def rule(ctx):
            return RuleResult(
                rule_name="mr", layer="L0_asset",
                action=RuleAction.MANUAL_REVIEW, message="check plz"
            )
        harness.register_rule("L0_asset", "mr", rule)
        result = harness.run({})
        assert result.needs_manual_review is True

    def test_has_regenerate(self, harness):
        def rule(ctx):
            return RuleResult(
                rule_name="rg", layer="L0_asset",
                action=RuleAction.REGENERATE, message=""
            )
        harness.register_rule("L0_asset", "rg", rule)
        result = harness.run({})
        assert result.has_regenerate is True
