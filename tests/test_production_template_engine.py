"""Phase 2.2 — TemplateEngine 单元测试

覆盖: 模板匹配(分类/时长/偏好类型)、渲染引擎选择、Remotion schema 校验、
海外时长区间、配置加载、评分解释。
"""
from __future__ import annotations

import os

import pytest

from app.production.template_engine import (
    TemplateEngine,
    TemplateMatch,
    TemplateType,
)

# 项目根目录下的真实模板配置, 用于集成断言
PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TEMPLATES_YAML = os.path.join(PROJECT_ROOT, "configs", "templates.yaml")

# 最小内联配置
MINIMAL_CONFIG = {
    "templates": [
        {
            "name": "AI工具教程_标准",
            "enabled": True,
            "render_engine": "hybrid",
            "duration_range": {"min": 25, "max": 34},
            "structure": ["hook", "demo", "cta"],
            "overseas": {"duration_range": {"min": 20, "max": 45}},
        },
        {
            "name": "工具对比_InfoGraph",
            "enabled": True,
            "render_engine": "remotion",
            "duration_range": {"min": 20, "max": 30},
            "structure": ["hook", "comparison", "cta"],
            "remotion_composition": "ToolComparison",
            "remotion_schema": {
                "title": {"type": "string", "required": True},
                "tools": {"type": "list[object]", "required": True, "min_count": 2, "max_count": 4},
                "criteria": {"type": "list[string]", "required": True, "min_count": 3, "max_count": 6},
                "winner": {"type": "string", "required": True},
                "cta": {"type": "string", "required": True},
            },
            "overseas": {"duration_range": {"min": 15, "max": 25}},
        },
        {
            "name": "已停用模板",
            "enabled": False,
            "render_engine": "video_generator",
            "duration_range": {"min": 10, "max": 20},
            "structure": ["hook", "cta"],
        },
    ],
    "render_engine_mapping": {
        "remotion": ["工具对比_InfoGraph"],
        "hybrid": ["AI工具教程_标准"],
        "video_generator": ["已停用模板"],
    },
}


# ─── 匹配 ─────────────────────────────────────────────────────
def test_match_template_returns_match_object():
    eng = TemplateEngine(config=MINIMAL_CONFIG)
    m = eng.match_template("AI工具", 30.0)
    assert isinstance(m, TemplateMatch)
    assert m.template.name == "AI工具教程_标准"
    assert m.score == pytest.approx(1.0)  # 0.5+0.3+0.2


def test_match_template_excludes_disabled():
    eng = TemplateEngine(config=MINIMAL_CONFIG)
    m = eng.match_template("AI工具", 15.0)
    assert m.template.name != "已停用模板"


def test_match_template_prefer_infograph():
    eng = TemplateEngine(config=MINIMAL_CONFIG)
    m = eng.match_template("AI工具", 25.0, prefer_type=TemplateType.INFOGRAPH)
    assert m.template.name == "工具对比_InfoGraph"
    assert m.template.template_type == TemplateType.INFOGRAPH


def test_match_template_unknown_category_returns_best_scored():
    # 类目无映射时, 引擎返回所有启用模板中打分最佳者(基础分), 不抛错
    cfg = {
        "templates": [
            {"name": "X", "enabled": True, "render_engine": "video_generator",
             "duration_range": {"min": 10, "max": 20}, "structure": ["hook"]}
        ],
        "default_template": "X",
    }
    eng = TemplateEngine(config=cfg)
    m = eng.match_template("完全不相关分类", 99.0)
    assert m.template.name == "X"
    # 无类目/时长匹配 -> 仅基础分 0.5
    assert m.score == pytest.approx(0.5)


def test_match_template_no_default_raises():
    # 没有任何模板时匹配应抛出 ValueError
    eng = TemplateEngine(config={"templates": []})
    with pytest.raises(ValueError):
        eng.match_template("不相关", 99.0)


def test_match_template_duration_match_bonus():
    eng = TemplateEngine(config=MINIMAL_CONFIG)
    m_in = eng.match_template("AI工具", 30.0)
    m_out = eng.match_template("AI工具", 12.0)
    assert m_in.score > m_out.score


# ─── 查询 ─────────────────────────────────────────────────────
def test_get_template_returns_definition():
    eng = TemplateEngine(config=MINIMAL_CONFIG)
    tpl = eng.get_template("工具对比_InfoGraph")
    assert tpl.render_engine == "remotion"
    assert tpl.remotion_composition == "ToolComparison"


def test_get_template_unknown_returns_none():
    eng = TemplateEngine(config=MINIMAL_CONFIG)
    assert eng.get_template("不存在") is None


def test_get_enabled_templates_excludes_disabled():
    eng = TemplateEngine(config=MINIMAL_CONFIG)
    enabled = eng.get_enabled_templates()
    names = [t.name for t in enabled]
    assert "已停用模板" not in names
    assert "AI工具教程_标准" in names


def test_get_templates_by_engine_remotion():
    eng = TemplateEngine(config=MINIMAL_CONFIG)
    rem = eng.get_templates_by_engine("remotion")
    assert [t.name for t in rem] == ["工具对比_InfoGraph"]


def test_select_render_engine_infograph():
    eng = TemplateEngine(config=MINIMAL_CONFIG)
    assert eng.select_render_engine("工具对比_InfoGraph") == "remotion"


def test_select_render_engine_hybrid():
    eng = TemplateEngine(config=MINIMAL_CONFIG)
    assert eng.select_render_engine("AI工具教程_标准") == "hybrid"


def test_select_render_engine_unknown_defaults():
    eng = TemplateEngine(config=MINIMAL_CONFIG)
    assert eng.select_render_engine("未知模板") == "video_generator"


# ─── Remotion schema 校验 ─────────────────────────────────────
def _valid_tool_comparison() -> dict:
    return {
        "title": "工具对比",
        "tools": [
            {"name": "A", "scores": {}},
            {"name": "B", "scores": {}},
        ],
        "criteria": ["价格", "速度", "易用性"],
        "winner": "A",
        "cta": "关注我",
    }


def test_validate_remotion_data_valid():
    eng = TemplateEngine(config=MINIMAL_CONFIG)
    ok, errors = eng.validate_remotion_data("工具对比_InfoGraph", _valid_tool_comparison())
    assert ok is True
    assert errors == []


def test_validate_remotion_data_missing_required():
    eng = TemplateEngine(config=MINIMAL_CONFIG)
    data = _valid_tool_comparison()
    del data["title"]
    ok, errors = eng.validate_remotion_data("工具对比_InfoGraph", data)
    assert ok is False
    assert any("title" in e for e in errors)


def test_validate_remotion_data_wrong_type():
    eng = TemplateEngine(config=MINIMAL_CONFIG)
    data = _valid_tool_comparison()
    data["tools"] = "不是列表"
    ok, errors = eng.validate_remotion_data("工具对比_InfoGraph", data)
    assert ok is False
    assert any("列表" in e for e in errors)


def test_validate_remotion_data_list_count_below_min():
    eng = TemplateEngine(config=MINIMAL_CONFIG)
    data = _valid_tool_comparison()
    data["tools"] = [{"name": "A"}]  # 仅 1 项, min 2
    ok, errors = eng.validate_remotion_data("工具对比_InfoGraph", data)
    assert ok is False
    assert any("2" in e for e in errors)


def test_validate_remotion_data_non_remotion_template():
    eng = TemplateEngine(config=MINIMAL_CONFIG)
    ok, errors = eng.validate_remotion_data("AI工具教程_标准", {"x": 1})
    assert ok is False
    assert any("Remotion" in e for e in errors)


# ─── 海外 ─────────────────────────────────────────────────────
def test_overseas_duration_range():
    eng = TemplateEngine(config=MINIMAL_CONFIG)
    rng = eng.get_overseas_duration_range("工具对比_InfoGraph")
    assert rng == {"min": 15, "max": 25}


def test_overseas_duration_range_default_when_missing():
    eng = TemplateEngine(config=MINIMAL_CONFIG)
    rng = eng.get_overseas_duration_range("AI工具教程_标准")
    assert rng == {"min": 20, "max": 45}


# ─── 配置加载 / 评分解释 ──────────────────────────────────────
def test_from_yaml_loads_real_templates():
    assert os.path.exists(TEMPLATES_YAML), TEMPLATES_YAML
    eng = TemplateEngine.from_yaml(TEMPLATES_YAML)
    enabled = eng.get_enabled_templates()
    # 真实配置含 11 个已启用模板（v5.1a 新增情感/剧情型模板）
    assert len(enabled) == 11
    rem = eng.get_templates_by_engine("remotion")
    assert len(rem) == 3


def test_score_explanation_reason_present():
    eng = TemplateEngine(config=MINIMAL_CONFIG)
    m = eng.match_template("AI工具", 30.0)
    assert isinstance(m.reason, str)
    assert len(m.reason) > 0


def test_build_returns_template_instance_type():
    eng = TemplateEngine(config=MINIMAL_CONFIG)
    m = eng.match_template("AI工具", 30.0)
    assert m.template.template_type in (TemplateType.VIDEO, TemplateType.INFOGRAPH)
