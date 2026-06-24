"""IntentRouter 测试"""
from __future__ import annotations

import pytest

from app.services.intent_router import IntentRouter, RouteResult, TopicIntent
from app.services.render_engine_registry import RenderEngineRegistry


@pytest.fixture
def router():
    return IntentRouter()


@pytest.fixture
def registry():
    return RenderEngineRegistry()


@pytest.fixture
def router_with_registry(registry):
    return IntentRouter(registry=registry)


# ============== 用户指定优先 ==============

class TestUserSpecified:

    def test_user_specified_remotion(self, router):
        intent = TopicIntent(topic_id="t1", render_engine="remotion")
        result = router.route(intent)
        assert result.render_engine == "remotion"
        assert result.conflict is False

    def test_user_specified_vimax(self, router):
        intent = TopicIntent(topic_id="t1", render_engine="vimax")
        result = router.route(intent)
        assert result.render_engine == "vimax"
        assert result.conflict is False

    def test_user_specified_conflict_simple_style_vimax(self, router):
        """简单拼接 + vimax → 冲突"""
        intent = TopicIntent(
            topic_id="t1", render_engine="vimax", video_style="简单拼接"
        )
        result = router.route(intent)
        assert result.render_engine == "vimax"  # 仍遵从用户
        assert result.conflict is True

    def test_user_specified_conflict_rich_style_remotion(self, router):
        """丰富动感 + remotion → 冲突"""
        intent = TopicIntent(
            topic_id="t1", render_engine="remotion", video_style="丰富动感"
        )
        result = router.route(intent)
        assert result.render_engine == "remotion"
        assert result.conflict is True

    def test_user_specified_unavailable_engine_fallback(self, router_with_registry, registry):
        """指定不可用引擎 → 降级"""
        registry.mark_unhealthy("vimax")
        intent = TopicIntent(topic_id="t1", render_engine="vimax")
        result = router_with_registry.route(intent)
        assert result.render_engine == "remotion"  # 降级
        assert result.confidence < 1.0


# ============== 冷启动 ==============

class TestColdStart:

    def test_cold_start_defaults_remotion(self, router):
        intent = TopicIntent(topic_id="t1", has_account_data=False)
        result = router.route(intent)
        assert result.render_engine == "remotion"
        assert result.confidence == 0.6
        assert "冷启" in result.note

    def test_cold_start_user_preference_simple(self, router):
        intent = TopicIntent(
            topic_id="t1", has_account_data=False, user_preference="简单拼接"
        )
        result = router.route(intent)
        assert result.render_engine == "remotion"
        assert "偏好" in result.note


# ============== 内容类型判定 ==============

class TestContentType:

    def test_text_content_no_render(self, router):
        intent = TopicIntent(topic_id="t1", content_type="text")
        result = router.route(intent)
        assert result.render_engine == "none"

    def test_image_text_content_remotion(self, router):
        intent = TopicIntent(topic_id="t1", content_type="image_text")
        result = router.route(intent)
        assert result.render_engine == "remotion"

    def test_video_simple_stitch_remotion(self, router):
        intent = TopicIntent(
            topic_id="t1", content_type="video", video_style="简单拼接"
        )
        result = router.route(intent)
        assert result.render_engine == "remotion"

    def test_video_rich_dynamic_vimax(self, router):
        intent = TopicIntent(
            topic_id="t1", content_type="video", video_style="丰富动感",
            user_has_aigc_tools=True,
        )
        result = router.route(intent)
        assert result.render_engine == "vimax"

    def test_video_rich_dynamic_no_aigc_tools_cloud(self, router):
        """无 AIGC 工具 → ViMax 云端渲染"""
        intent = TopicIntent(
            topic_id="t1", content_type="video", video_style="丰富动感",
            user_has_aigc_tools=False,
        )
        result = router.route(intent)
        assert result.render_engine == "vimax"
        assert result.render_mode == "cloud"
        assert result.warning is not None

    def test_video_rich_dynamic_vimax_unavailable_fallback(self, router_with_registry, registry):
        """ViMax 不可用 → 降级 Remotion"""
        registry.mark_unhealthy("vimax")
        intent = TopicIntent(
            topic_id="t1", content_type="video", video_style="丰富动感",
        )
        result = router_with_registry.route(intent)
        assert result.render_engine == "remotion"
        assert result.fallback == "vimax"


# ============== 其他风格 ==============

class TestOtherStyle:

    def test_template_content_remotion(self, router):
        intent = TopicIntent(
            topic_id="t1", content_type="video", is_template_content=True
        )
        result = router.route(intent)
        assert result.render_engine == "remotion"

    def test_non_template_content_vimax(self, router):
        intent = TopicIntent(
            topic_id="t1", content_type="video", video_style="其他风格",
            is_template_content=False,
        )
        result = router.route(intent)
        assert result.render_engine == "vimax"

    def test_non_template_vimax_unavailable_fallback(self, router_with_registry, registry):
        registry.mark_unhealthy("vimax")
        intent = TopicIntent(
            topic_id="t1", content_type="video", video_style="其他风格",
            is_template_content=False,
        )
        result = router_with_registry.route(intent)
        assert result.render_engine == "remotion"


# ============== 默认 ==============

class TestDefault:

    def test_default_remotion(self, router):
        intent = TopicIntent(topic_id="t1")
        result = router.route(intent)
        assert result.render_engine == "remotion"


# ============== 异步路由 ==============

class TestAsyncRoute:

    @pytest.mark.asyncio
    async def test_async_route_basic(self, router):
        intent = TopicIntent(topic_id="t1", content_type="video", video_style="简单拼接")
        result = await router.route_async(intent)
        assert result.render_engine == "remotion"

    @pytest.mark.asyncio
    async def test_async_env_check_cloud_mode(self, registry):
        """ViMax + 无GPU → 云端模式"""
        class MockEnvChecker:
            async def check_gpu(self): return False
            async def check_cuda(self): return False

        router = IntentRouter(registry=registry, env_checker=MockEnvChecker())
        intent = TopicIntent(
            topic_id="t1", content_type="video", video_style="丰富动感",
            user_has_aigc_tools=True,
        )
        result = await router.route_async(intent)
        assert result.render_mode == "cloud"
        assert result.warning is not None
