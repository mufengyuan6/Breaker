"""RenderEngineRegistry 测试"""
from __future__ import annotations

import pytest

from app.services.render_engine_registry import (
    EngineInfo, EngineType, RenderEngineRegistry,
)


class TestEngineInfo:

    def test_supports_style_true(self):
        info = EngineInfo(name="remotion", supported_styles=["text_card", "image_stitch"])
        assert info.supports_style("text_card") is True

    def test_supports_style_false(self):
        info = EngineInfo(name="remotion", supported_styles=["text_card"])
        assert info.supports_style("rich_dynamic") is False


class TestRegistry:

    def test_default_engines_registered(self, registry):
        """默认注册 remotion + vimax"""
        assert registry.get("remotion") is not None
        assert registry.get("vimax") is not None

    def test_remotion_is_template_type(self, registry):
        engine = registry.get("remotion")
        assert engine.engine_type == EngineType.TEMPLATE

    def test_vimax_is_diffusion_type(self, registry):
        engine = registry.get("vimax")
        assert engine.engine_type == EngineType.DIFFUSION

    def test_register_custom_engine(self, registry):
        custom = EngineInfo(name="custom", engine_type=EngineType.TEMPLATE,
                            supported_styles=["custom_style"])
        registry.register(custom)
        assert registry.get("custom") is not None
        assert registry.get("custom").supports_style("custom_style")

    def test_unregister_engine(self, registry):
        registry.unregister("remotion")
        assert registry.get("remotion") is None

    def test_list_all_engines(self, registry):
        engines = registry.list_engines()
        assert len(engines) == 2

    def test_list_healthy_only(self, registry):
        registry.mark_unhealthy("vimax")
        healthy = registry.list_engines(healthy_only=True)
        assert len(healthy) == 1
        assert healthy[0].name == "remotion"

    def test_find_by_style(self, registry):
        engines = registry.find_by_style("text_card")
        assert len(engines) == 1
        assert engines[0].name == "remotion"

    def test_find_by_style_excludes_unhealthy(self, registry):
        registry.mark_unhealthy("remotion")
        engines = registry.find_by_style("text_card")
        assert len(engines) == 0

    def test_mark_unhealthy(self, registry):
        registry.mark_unhealthy("remotion")
        assert registry.get("remotion").healthy is False
        assert registry.is_available("remotion") is False

    def test_mark_healthy(self, registry):
        registry.mark_unhealthy("remotion")
        registry.mark_healthy("remotion")
        assert registry.get("remotion").healthy is True
        assert registry.is_available("remotion") is True

    def test_is_available_nonexistent(self, registry):
        assert registry.is_available("nonexistent") is False

    def test_mark_unhealthy_nonexistent_no_error(self, registry):
        registry.mark_unhealthy("nonexistent")  # 不应抛异常


@pytest.fixture
def registry():
    return RenderEngineRegistry()
