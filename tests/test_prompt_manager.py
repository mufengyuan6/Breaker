"""PromptManager 测试"""
from __future__ import annotations

import pytest

from app.services.prompt_manager import PromptManager


class TestDefaultTemplates:

    def test_has_default_templates(self, pm):
        names = pm.list_templates()
        assert "script_generation" in names
        assert "scene_design_remotion" in names
        assert "topic_scoring" in names
        assert "review_analysis" in names

    def test_render_script_generation(self, pm):
        result = pm.render("script_generation", title="AI工具", niche="科技", audience="开发者")
        assert "AI工具" in result
        assert "科技" in result
        assert "开发者" in result

    def test_render_topic_scoring(self, pm):
        result = pm.render("topic_scoring", keyword="ChatGPT", niche="AI", market="cn")
        assert "ChatGPT" in result
        assert "cn" in result


class TestRenderErrors:

    def test_render_unknown_template_raises(self, pm):
        with pytest.raises(ValueError, match="Prompt未知"):
            pm.render("nonexistent_template")

    def test_render_missing_vars_partial(self, pm):
        """safe_substitute 不会因缺少变量报错，但保留 $var"""
        result = pm.render("script_generation", title="AI工具")
        assert "AI工具" in result
        # niche 和 audience 未提供，保留 $niche/$audience
        assert "$niche" in result


class TestCustomTemplates:

    def test_register_custom_template(self, pm):
        pm.register("custom_test", "Hello $name, welcome to $place!")
        assert pm.has_template("custom_test")

    def test_render_custom_template(self, pm):
        pm.register("custom_test", "Hello $name!")
        result = pm.render_raw("custom_test", name="World")
        assert result == "Hello World!"

    def test_init_with_custom_templates(self):
        pm = PromptManager(templates={"greet": "Hi $who!"})
        assert pm.has_template("greet")
        # v3: render() 会自动注入 InLLMGuard 约束，纯变量测试用 render_raw()
        result = pm.render_raw("greet", who="Alice")
        assert result == "Hi Alice!"


class TestHasTemplate:

    def test_has_existing(self, pm):
        assert pm.has_template("script_generation") is True

    def test_has_nonexistent(self, pm):
        assert pm.has_template("nonexistent") is False


@pytest.fixture
def pm():
    return PromptManager()
