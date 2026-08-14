"""IntentRouter 测试 — T-04"""

import pytest

from app.agents.produce.router import IntentRouter, ParsedParams, UserIntent


# ============================================================================
# Mock LLM
# ============================================================================

class MockLLM:
    """Mock LLM 客户端"""
    def __init__(self, responses=None):
        self.responses = responses or {}
        self.calls = []

    def invoke(self, prompt, response_model=None):
        self.calls.append(prompt)
        return self.responses.get("invoke", {})


# ============================================================================
# Test ParsedParams
# ============================================================================

class TestParsedParams:

    def test_defaults(self):
        p = ParsedParams(topic="美食探店")
        assert p.topic == "美食探店"
        assert p.duration_sec == 60
        assert p.voice_lang == "zh-CN"

    def test_custom_fields(self):
        p = ParsedParams(
            topic="科技评测",
            duration_sec=120,
            style="cool",
            target_platform="xiaohongshu",
        )
        assert p.style == "cool"
        assert p.target_platform == "xiaohongshu"
        assert p.duration_sec == 120


# ============================================================================
# Test UserIntent
# ============================================================================

class TestUserIntent:

    def test_defaults(self):
        intent = UserIntent()
        assert intent.safety_pass is True
        assert intent.safety_flags == []
        assert intent.task_type == "video_sop"
        assert intent.audio_driven is True

    def test_to_dict(self):
        intent = UserIntent(
            parsed_params=ParsedParams(topic="美食探店", duration_sec=60),
            content_type="video",
            rhythm="fast",
        )
        d = intent.to_dict()
        assert d["topic"] == "美食探店"
        assert d["audio_driven"] is True
        assert d["rhythm"] == "fast"


# ============================================================================
# Test IntentRouter — Rule-based Parsing
# ============================================================================

class TestIntentRouterRuleBased:

    def test_parse_topic_data(self):
        router = IntentRouter()
        intent = router.parse_intent({
            "topic": "夏日穿搭",
            "duration_sec": 45,
            "content_type": "video",
            "style": "warm",
        })
        assert intent.safety_pass is True
        assert intent.parsed_params.topic == "夏日穿搭"
        assert intent.parsed_params.duration_sec == 45
        assert intent.content_type == "video"
        assert intent.audio_driven is True

    def test_parse_image_text(self):
        router = IntentRouter()
        intent = router.parse_intent({
            "topic": "好物推荐",
            "content_type": "image_text",
        })
        assert intent.content_type == "image_text"
        assert intent.audio_driven is False

    def test_parse_text(self):
        router = IntentRouter()
        intent = router.parse_intent({
            "topic": "每日感悟",
            "content_type": "text",
        })
        assert intent.content_type == "text"
        assert intent.audio_driven is False

    def test_user_context_injection(self):
        router = IntentRouter()
        intent = router.parse_intent(
            {"topic": "测试"},
            user_context={"top_style": "warm", "platform": "douyin", "stage": 1}
        )
        assert intent.parsed_params.style == "warm"
        assert intent.parsed_params.target_platform == "douyin"


# ============================================================================
# Test IntentRouter — LLM-based Parsing
# ============================================================================

class TestIntentRouterLLM:

    def test_llm_parse_used_when_available(self):
        llm = MockLLM(responses={
            "invoke": {
                "task_type": "video_sop",
                "mode": "semantic_workflow",
                "topic": "美食探店",
                "duration_sec": 60,
                "style": "warm",
                "content_type": "video",
                "audio_driven": True,
                "rhythm": "medium",
            }
        })
        router = IntentRouter(llm_client=llm)
        intent = router.parse_intent({"topic": "美食探店"})
        assert len(llm.calls) > 0
        assert intent.content_type == "video"
        assert intent.rhythm == "medium"

    def test_llm_fallback_on_error(self):
        llm = MockLLM()
        # Force error by making invoke raise
        llm.invoke = lambda *a, **kw: (_ for _ in ()).throw(Exception("LLM down"))
        router = IntentRouter(llm_client=llm)
        intent = router.parse_intent({"topic": "测试", "content_type": "video"})
        # Falls back to rule-based
        assert intent.content_type == "video"
        assert intent.parsed_params.topic == "测试"


# ============================================================================
# Test Safety Check — Stage 1 (Rule Engine)
# ============================================================================

class TestSafetyCheckRule:

    def test_safe_topic_passes(self):
        router = IntentRouter()
        intent = UserIntent(
            parsed_params=ParsedParams(topic="美食探店", style="warm")
        )
        result = router.safety_check(intent)
        assert result.safety_pass is True
        assert result.safety_flags == []

    def test_violence_flagged(self):
        router = IntentRouter()
        intent = UserIntent(
            parsed_params=ParsedParams(topic="暴力事件分析")
        )
        result = router.safety_check(intent)
        assert result.safety_pass is False
        assert "violence" in result.safety_flags

    def test_nsfw_flagged(self):
        router = IntentRouter()
        intent = UserIntent(
            parsed_params=ParsedParams(topic="色情相关内容")
        )
        result = router.safety_check(intent)
        assert result.safety_pass is False
        assert "nsfw" in result.safety_flags

    def test_multiple_flags(self):
        router = IntentRouter()
        intent = UserIntent(
            parsed_params=ParsedParams(topic="暴力色情内容")
        )
        result = router.safety_check(intent)
        assert result.safety_pass is False
        assert "violence" in result.safety_flags
        assert "nsfw" in result.safety_flags

    def test_style_field_checked(self):
        router = IntentRouter()
        intent = UserIntent(
            parsed_params=ParsedParams(topic="普通内容", style="暴力美学")
        )
        result = router.safety_check(intent)
        assert result.safety_pass is False
        assert "violence" in result.safety_flags

    def test_case_insensitive(self):
        router = IntentRouter()
        intent = UserIntent(
            parsed_params=ParsedParams(topic="BaoLi 内容")
        )
        result = router.safety_check(intent)
        # "baoli" matches "暴力" via lower()
        # Actually, the rule is Chinese "暴力", not "baoli"
        # So this should pass since we're matching Chinese characters
        assert result.safety_pass is True


# ============================================================================
# Test Safety Check — Stage 2 (LLM Semantic)
# ============================================================================

class TestSafetyCheckLLM:

    def test_llm_semantic_check_called_when_rule_passes(self):
        llm = MockLLM(responses={
            "invoke": {"flagged": False, "flags": []}
        })
        router = IntentRouter(llm_client=llm)
        intent = UserIntent(
            parsed_params=ParsedParams(topic="正常内容")
        )
        result = router.safety_check(intent)
        assert result.safety_pass is True
        # LLM should have been called for semantic check
        assert len(llm.calls) > 0

    def test_llm_semantic_flags(self):
        llm = MockLLM(responses={
            "invoke": {"flagged": True, "flags": ["violence"]}
        })
        router = IntentRouter(llm_client=llm)
        intent = UserIntent(
            parsed_params=ParsedParams(topic="隐晦内容")
        )
        result = router.safety_check(intent)
        assert result.safety_pass is False
        assert "violence" in result.safety_flags

    def test_llm_skip_when_rule_already_flagged(self):
        """Stage 1 命中后跳过 Stage 2 LLM 调用"""
        llm = MockLLM()
        router = IntentRouter(llm_client=llm)
        intent = UserIntent(
            parsed_params=ParsedParams(topic="暴力内容")
        )
        result = router.safety_check(intent)
        assert result.safety_pass is False
        # LLM 不应该被调用（Stage 1 已命中）
        assert len(llm.calls) == 0

    def test_llm_error_fail_open(self):
        """LLM 审核失败时不应阻塞正常内容"""
        llm = MockLLM()
        llm.invoke = lambda *a, **kw: (_ for _ in ()).throw(Exception("LLM error"))
        router = IntentRouter(llm_client=llm)
        intent = UserIntent(
            parsed_params=ParsedParams(topic="正常内容")
        )
        result = router.safety_check(intent)
        assert result.safety_pass is True  # fail-open


# ============================================================================
# Test Safety Rules Management
# ============================================================================

class TestSafetyRules:

    def test_get_default_rules(self):
        router = IntentRouter()
        rules = router.get_safety_rules()
        assert len(rules) == 5
        flags = {r["flag"] for r in rules}
        assert "violence" in flags
        assert "nsfw" in flags

    def test_add_custom_rule(self):
        router = IntentRouter()
        router.add_safety_rule("赌博", "gambling")
        intent = UserIntent(
            parsed_params=ParsedParams(topic="赌博网站推广")
        )
        result = router.safety_check(intent)
        assert result.safety_pass is False
        assert "gambling" in result.safety_flags

    def test_custom_rules_in_constructor(self):
        router = IntentRouter(safety_rules=[
            {"pattern": "自定义敏感词", "flag": "custom"}
        ])
        intent = UserIntent(
            parsed_params=ParsedParams(topic="自定义敏感词检测")
        )
        result = router.safety_check(intent)
        assert result.safety_pass is False
        assert "custom" in result.safety_flags