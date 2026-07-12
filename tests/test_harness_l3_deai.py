"""L3 语义去AI味（DeaiEnhancer 双轨）测试。

与 L3 五条硬规则构成双轨：
- 硬规则：关键词快速拦截（零成本，reject）
- 语义层：DeaiEnhancer 24 模式检测（更深，默认 warning，可配阻断）
"""
import pytest

from app.harness.base import BaseHarness, RuleAction
from app.harness.rules import register_builtin_rules


def _harness() -> BaseHarness:
    h = BaseHarness()
    register_builtin_rules(h)
    return h


# 强 AI 痕迹脚本：只命中 DeaiEnhancer 高严重度模式（标志着/专家认为/未来看起来光明），
# 且不命中任何 5 条硬规则（无"首先/然后/最后"、无"我们需要/值得注意的是"、句数<5、不以套路结尾），
# 这样能越过硬规则到达语义层。
AI_SCRIPT = (
    "这项技术标志着一个时代。专家认为其潜力巨大，未来看起来光明。"
    "它见证了行业的转型，凸显了其重要性。"
)

# 干净脚本（人类口吻，无 AI 模式）
CLEAN_SCRIPT = "你有没有想过，为什么猫咪总喜欢推东西下桌？"


def test_rule_registered_as_6th_l3():
    h = _harness()
    assert h.rule_count("L3_ai_taste") == 6
    names = [n for n, _ in h._rules["L3_ai_taste"]]
    assert "语义去AI味" in names


def test_clean_script_no_semantic_trigger():
    h = _harness()
    result = h.run({
        "video": {
            "duration": 30, "aspect_ratio": "9:16", "file_size": 1024,
            "script": CLEAN_SCRIPT,
            "ai_label_checked": True,
        },
        "config": {"max_duration": 60},
    })
    assert result.passed is True
    # 干净脚本不应出现语义去AI味警告
    assert not any("语义去AI味" in w for w in result.warnings)


def test_ai_script_warns_with_report():
    h = _harness()
    result = h.run({
        "video": {
            "duration": 30, "aspect_ratio": "9:16", "file_size": 1024,
            "script": AI_SCRIPT,
            "ai_label_checked": True,
        },
        "config": {"max_duration": 60},
    })
    # 默认不阻断
    assert result.passed is True
    deai_warns = [w for w in result.warnings if "语义去AI味" in w]
    assert deai_warns
    # 找到语义层 rule_result 并校验 extra
    deai_results = [
        r for r in result.rule_results
        if r.rule_name == "语义去AI味"
    ]
    assert deai_results
    rep = deai_results[0].extra.get("deai_report")
    assert rep is not None
    assert rep["needs_rewrite"] is True
    assert rep["triggered_count"] >= 1


def test_block_on_rewrite_upgrades_to_reject():
    h = _harness()
    result = h.run({
        "video": {
            "duration": 30, "aspect_ratio": "9:16", "file_size": 1024,
            "script": AI_SCRIPT,
            "ai_label_checked": True,
        },
        "config": {"max_duration": 60, "deai_block_on_rewrite": True},
    })
    assert result.passed is False
    assert result.rejected_at_layer == "L3_ai_taste"
    deai_results = [r for r in result.rule_results if r.rule_name == "语义去AI味"]
    assert deai_results
    assert deai_results[0].action == RuleAction.REJECT


def test_deai_disabled_skips_rule():
    h = _harness()
    result = h.run({
        "video": {
            "duration": 30, "aspect_ratio": "9:16", "file_size": 1024,
            "script": AI_SCRIPT,
            "ai_label_checked": True,
        },
        "config": {"max_duration": 60, "deai_enabled": False},
    })
    assert not any("语义去AI味" in w for w in result.warnings)
    assert not any(r.rule_name == "语义去AI味" for r in result.rule_results)


def test_empty_script_no_trigger():
    h = _harness()
    result = h.run({
        "video": {"duration": 30, "aspect_ratio": "9:16", "file_size": 1024, "script": ""},
        "config": {"max_duration": 60},
    })
    assert not any(r.rule_name == "语义去AI味" for r in result.rule_results)


def test_deai_enhancer_exception_fail_closed(monkeypatch):
    """DeaiEnhancer 抛出异常时，语义层规则跳过而非崩溃"""
    import app.services.deai_enhancer as deai_module

    def _raise_detect(*_a, **_kw):
        raise RuntimeError("simulated DeaiEnhancer crash")

    monkeypatch.setattr(deai_module.DeaiEnhancer, "detect", _raise_detect)

    h = _harness()
    result = h.run({
        "video": {
            "duration": 30, "aspect_ratio": "9:16", "file_size": 1024,
            "script": AI_SCRIPT,
        },
        "config": {"max_duration": 60},
    })
    # 异常时语义层跳过，不应阻断整体
    assert result.passed is True
    assert not any(r.rule_name == "语义去AI味" for r in result.rule_results)
