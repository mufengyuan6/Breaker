"""G3: 启动配置校验 (fail-fast) 测试

验证:
- 缺失必需 section 立即报错
- templates 无 enabled 模板立即报错
- 配置完整时通过
"""
from __future__ import annotations

import pytest
from app.pipeline import validate_configs, ConfigError


def test_validate_configs_passes_with_minimal_valid():
    """最小合法配置应通过"""
    configs = {
        "topic": {"weights": {}, "thresholds": {}},
        "templates": {"templates": [{"name": "t1", "enabled": True}]},
        "markets": {"domestic": {"douyin": {"golden_hours": [19]}}, "overseas": {}},
        "review": {"weights": {}, "thresholds": {}},
    }
    validate_configs(configs)  # 不抛异常


def test_validate_configs_missing_topic_section():
    configs = {
        "templates": {"templates": [{"name": "t1", "enabled": True}]},
        "markets": {"domestic": {}, "overseas": {}},
        "review": {},
    }
    with pytest.raises(ConfigError, match="topic"):
        validate_configs(configs)


def test_validate_configs_missing_templates_section():
    configs = {
        "topic": {},
        "markets": {},
        "review": {},
    }
    with pytest.raises(ConfigError, match="templates"):
        validate_configs(configs)


def test_validate_configs_no_enabled_templates():
    """templates section 存在但无 enabled 模板 → 报错"""
    configs = {
        "topic": {},
        "templates": {"templates": [{"name": "t1", "enabled": False}]},
        "markets": {"domestic": {}, "overseas": {}},
        "review": {},
    }
    with pytest.raises(ConfigError, match="enabled"):
        validate_configs(configs)


def test_validate_configs_empty_templates_list():
    """templates 列表为空 → 报错"""
    configs = {
        "topic": {},
        "templates": {"templates": []},
        "markets": {},
        "review": {},
    }
    with pytest.raises(ConfigError, match="enabled"):
        validate_configs(configs)
