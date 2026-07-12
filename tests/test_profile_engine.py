"""ProfileEngine 测试 — T-01"""

import pytest

from app.services.profile_engine import (
    PenetrationTrigger,
    PenetrationType,
    PreferenceSource,
    PreferenceVector,
    ProfileEngine,
    UserStage,
)


# ============================================================================
# Mock MemoryManager
# ============================================================================

class MockMemoryManager:
    """Mock MemoryManager — 只模拟 ProfileEngine 需要的接口"""
    def __init__(self, store=None):
        self._store = store or {}
        self._saved = []  # track save calls

    def get_long_term(self, user_id, memory_type):
        return self._store.get(memory_type, None)

    def save_long_term(self, user_id, memory_type, data):
        self._saved.append((user_id, memory_type, data))
        if memory_type not in self._store:
            self._store[memory_type] = []
        self._store[memory_type].append(data)


class MockFeatureFlag:
    def __init__(self, enabled_flags=None):
        self._flags = enabled_flags or set()

    def is_enabled(self, flag_name):
        return flag_name in self._flags


# ============================================================================
# Test PreferenceVector
# ============================================================================

class TestPreferenceVector:

    def test_default_empty(self):
        v = PreferenceVector()
        assert v.niche_weights == {}
        assert v.style_weights == {}
        assert v.time_weights == {}
        assert v.color_weights == {}
        assert v.copy_weights == {}

    def test_to_dict(self):
        v = PreferenceVector(
            niche_weights={"food": 1.5},
            style_weights={"warm": 1.0},
        )
        d = v.to_dict()
        assert d["niche_weights"] == {"food": 1.5}
        assert d["style_weights"] == {"warm": 1.0}

    def test_from_dict(self):
        v = PreferenceVector.from_dict({
            "niche_weights": {"tech": 2.0},
            "style_weights": {"cool": 1.0},
        })
        assert v.niche_weights == {"tech": 2.0}
        assert v.style_weights == {"cool": 1.0}


# ============================================================================
# Test ProfileEngine — Basic
# ============================================================================

class TestProfileEngineBasic:

    def test_no_memory_returns_defaults(self):
        engine = ProfileEngine()
        vector = engine.get_preference_vector("u1")
        assert isinstance(vector, PreferenceVector)
        assert vector.niche_weights == {}

    def test_no_memory_stage_defaults_to_3(self):
        engine = ProfileEngine()
        assert engine.get_user_stage("u1") == UserStage.STAGE_3

    def test_no_memory_theme_defaults_to_general(self):
        engine = ProfileEngine()
        ctx = engine.get_theme_context("u1")
        assert ctx["primary_theme"] == "general"

    def test_no_memory_describe_profile_no_llm(self):
        engine = ProfileEngine()
        desc = engine.describe_profile("u1")
        assert "新手创作者" in desc
        assert len(desc) <= 100


# ============================================================================
# Test ProfileEngine — Preference Vector Calculation
# ============================================================================

class TestPreferenceCalculation:

    def test_niche_weights_with_source_weights(self):
        memory = MockMemoryManager({
            "niche_preferences": [
                {"niche": "food", "weight": 0.8, "source": "explicit"},
                {"niche": "food", "weight": 0.5, "source": "inferred"},
            ]
        })
        engine = ProfileEngine(memory_manager=memory)
        v = engine.get_preference_vector("u1")
        # explicit(1.5)*0.8 + inferred(1.0)*0.5 = 1.2 + 0.5 = 1.7
        assert abs(v.niche_weights["food"] - 1.7) < 0.01

    def test_style_weights_from_evolution(self):
        memory = MockMemoryManager({
            "style_evolution": [
                {"style": "warm", "weight": 0.6, "source": "inferred"},
            ]
        })
        engine = ProfileEngine(memory_manager=memory)
        v = engine.get_preference_vector("u1")
        assert abs(v.style_weights["warm"] - 0.6) < 0.01

    def test_time_weights_from_feedback(self):
        memory = MockMemoryManager({
            "feedback_history": [
                {"time_slot": "8:00", "weight": 0.9, "source": "inferred"},
            ]
        })
        engine = ProfileEngine(memory_manager=memory)
        v = engine.get_preference_vector("u1")
        assert "8:00" in v.time_weights
        assert abs(v.time_weights["8:00"] - 0.9) < 0.01

    def test_color_weights_from_collections(self):
        memory = MockMemoryManager({
            "collection_preferences": [
                {"color_theme": "warm", "weight": 0.7, "source": "explicit"},
            ]
        })
        engine = ProfileEngine(memory_manager=memory)
        v = engine.get_preference_vector("u1")
        # explicit(1.5)*0.7 = 1.05
        assert abs(v.color_weights["warm"] - 1.05) < 0.01


# ============================================================================
# Test User Stage
# ============================================================================

class TestUserStage:

    def test_stage_1_from_profile(self):
        memory = MockMemoryManager({
            "user_profile": [{"stage": 1}]
        })
        engine = ProfileEngine(memory_manager=memory)
        assert engine.get_user_stage("u1") == UserStage.STAGE_1

    def test_stage_2_from_profile(self):
        memory = MockMemoryManager({
            "user_profile": [{"stage": 2}]
        })
        engine = ProfileEngine(memory_manager=memory)
        assert engine.get_user_stage("u1") == UserStage.STAGE_2

    def test_last_record_takes_priority(self):
        memory = MockMemoryManager({
            "user_profile": [
                {"stage": 2},
                {"stage": 1},
            ]
        })
        engine = ProfileEngine(memory_manager=memory)
        assert engine.get_user_stage("u1") == UserStage.STAGE_1


# ============================================================================
# Test Theme Context
# ============================================================================

class TestThemeContext:

    def test_top_niches_and_styles(self):
        memory = MockMemoryManager({
            "niche_preferences": [
                {"niche": "food", "weight": 0.9, "source": "inferred"},
                {"niche": "tech", "weight": 0.6, "source": "inferred"},
                {"niche": "travel", "weight": 0.3, "source": "inferred"},
            ],
            "style_evolution": [
                {"style": "warm", "weight": 0.8, "source": "inferred"},
                {"style": "cool", "weight": 0.5, "source": "inferred"},
            ]
        })
        engine = ProfileEngine(memory_manager=memory)
        ctx = engine.get_theme_context("u1")
        assert ctx["primary_theme"] == "food"
        assert ctx["top_niches"] == ["food", "tech", "travel"]
        assert ctx["top_styles"] == ["warm", "cool"]


# ============================================================================
# Test Penetration Triggers
# ============================================================================

class TestTopicPenetration:

    def test_recommend_when_high_performance(self):
        engine = ProfileEngine()
        result = engine.trigger_penetration(
            "u1", "topic_recommend",
            {"performance": 150, "average": 100, "topic_type": "美食"}
        )
        assert result is not None
        assert result.trigger_state == "recommend"
        assert "美食" in result.content
        assert result.confidence == 0.85
        assert "采纳" in result.options

    def test_remind_when_low_performance(self):
        engine = ProfileEngine()
        result = engine.trigger_penetration(
            "u1", "topic_recommend",
            {"performance": 60, "average": 100, "topic_type": "科技"}
        )
        assert result is not None
        assert result.trigger_state == "remind"
        assert "科技" in result.content
        assert "更换" in result.options

    def test_info_when_only_topic_type(self):
        engine = ProfileEngine()
        result = engine.trigger_penetration(
            "u1", "topic_recommend",
            {"topic_type": "旅行"}
        )
        assert result is not None
        assert result.trigger_state == "info"

    def test_none_when_empty_data(self):
        engine = ProfileEngine()
        result = engine.trigger_penetration("u1", "topic_recommend", {})
        assert result is None

    def test_feature_flag_disables_penetration(self):
        ff = MockFeatureFlag(enabled_flags=set())  # memory_penetration NOT enabled
        engine = ProfileEngine(feature_flag=ff)
        result = engine.trigger_penetration(
            "u1", "topic_recommend",
            {"performance": 150, "average": 100}
        )
        assert result is None


class TestStylePenetration:

    def test_recommend_top_style(self):
        memory = MockMemoryManager({
            "style_evolution": [
                {"style": "warm", "weight": 0.9, "source": "inferred"},
            ]
        })
        engine = ProfileEngine(memory_manager=memory)
        result = engine.trigger_penetration("u1", "production_style")
        assert result is not None
        assert result.trigger_state == "recommend"
        assert "warm" in result.content

    def test_none_when_no_styles(self):
        engine = ProfileEngine()
        result = engine.trigger_penetration("u1", "production_style")
        assert result is None


class TestSchedulePenetration:

    def test_info_from_time_weights(self):
        memory = MockMemoryManager({
            "feedback_history": [
                {"time_slot": "8:00", "weight": 0.9, "source": "inferred"},
            ]
        })
        engine = ProfileEngine(memory_manager=memory)
        result = engine.trigger_penetration("u1", "schedule_time")
        assert result is not None
        assert result.trigger_state == "info"
        assert "8:00" in result.content

    def test_generic_when_no_time_weights(self):
        engine = ProfileEngine()
        result = engine.trigger_penetration("u1", "schedule_time")
        assert result is not None
        assert result.trigger_state == "info"
        assert result.source == "generic"


class TestOtherPenetrations:

    def test_ai_color_from_color_weights(self):
        memory = MockMemoryManager({
            "collection_preferences": [
                {"color_theme": "warm", "weight": 0.7, "source": "explicit"},
            ]
        })
        engine = ProfileEngine(memory_manager=memory)
        result = engine.trigger_penetration("u1", "ai_color")
        assert result is not None
        assert result.trigger_state == "recommend"
        assert "warm" in result.content

    def test_ai_color_none_when_no_colors(self):
        engine = ProfileEngine()
        result = engine.trigger_penetration("u1", "ai_color")
        assert result is None

    def test_cover_template(self):
        memory = MockMemoryManager({
            "feedback_history": [
                {"time_slot": "9:00", "weight": 0.5, "source": "inferred"},
            ]
        })
        engine = ProfileEngine(memory_manager=memory)
        result = engine.trigger_penetration("u1", "cover_template")
        assert result is not None
        assert result.trigger_state == "info"

    def test_copywriting_style(self):
        memory = MockMemoryManager({
            "collection_preferences": [
                {"copywriting_style": "清单体", "weight": 0.8, "source": "explicit"},
            ]
        })
        engine = ProfileEngine(memory_manager=memory)
        result = engine.trigger_penetration("u1", "copywriting_style")
        assert result is not None
        assert result.trigger_state == "recommend"

    def test_copywriting_from_feedback(self):
        memory = MockMemoryManager({
            "feedback_history": [
                {"copywriting_style": "故事体", "weight": 0.9, "source": "inferred"},
            ]
        })
        engine = ProfileEngine(memory_manager=memory)
        result = engine.trigger_penetration("u1", "copywriting_style")
        assert result is not None
        assert result.trigger_state == "recommend"

    def test_copywriting_none_when_no_weights(self):
        engine = ProfileEngine()
        result = engine.trigger_penetration("u1", "copywriting_style")
        assert result is None


# ============================================================================
# Test Dynamic Weighting
# ============================================================================

class TestDynamicWeighting:

    def test_new_record_saved(self):
        memory = MockMemoryManager()
        engine = ProfileEngine(memory_manager=memory)
        engine.update_with_new_data(
            "u1", "niche_preferences",
            {"food": 0.8}, PreferenceSource.EXPLICIT
        )
        assert len(memory._saved) == 1

    def test_decay_on_existing_data(self):
        memory = MockMemoryManager({
            "niche_preferences": [
                {"food": 1.0, "source": "inferred", "created_at": "2025-01-01T00:00:00"},
            ]
        })
        engine = ProfileEngine(memory_manager=memory)
        engine.set_alpha_preset("aggressive")
        engine.update_with_new_data(
            "u1", "niche_preferences",
            {"food": 0.5}, PreferenceSource.EXPLICIT
        )
        # After decay + merge, food should be less than original 1.0
        saved = memory._store["niche_preferences"][-1]
        # 2025-01-01 is ~18 months ago, decay factor 0.5, so old weight is very small
        assert saved["food"] < 1.0
        assert saved["source"] == "explicit"

    def test_no_memory_skips_update(self):
        engine = ProfileEngine()
        # Should not raise
        engine.update_with_new_data(
            "u1", "niche_preferences",
            {"food": 0.8}, PreferenceSource.EXPLICIT
        )


# ============================================================================
# Test Alpha Management
# ============================================================================

class TestAlphaManagement:

    def test_default_alpha(self):
        engine = ProfileEngine()
        assert engine.alpha == 0.30

    def test_set_alpha_preset(self):
        engine = ProfileEngine()
        engine.set_alpha_preset("conservative")
        assert engine.alpha == 0.15
        engine.set_alpha_preset("aggressive")
        assert engine.alpha == 0.50
        engine.set_alpha_preset("balanced")
        assert engine.alpha == 0.30

    def test_unknown_preset_falls_to_default(self):
        engine = ProfileEngine()
        engine.set_alpha_preset("nonexistent")
        assert engine.alpha == 0.30

    def test_alpha_presets_class_method(self):
        presets = ProfileEngine.alpha_presets()
        assert "conservative" in presets
        assert "balanced" in presets
        assert "aggressive" in presets


# ============================================================================
# Test Profile Description
# ============================================================================

class TestProfileDescription:

    def test_fallback_without_llm(self):
        memory = MockMemoryManager({
            "user_profile": [{"stage": 1}],
            "niche_preferences": [
                {"niche": "food", "weight": 0.9, "source": "inferred"},
            ],
            "style_evolution": [
                {"style": "warm", "weight": 0.8, "source": "inferred"},
            ]
        })
        engine = ProfileEngine(memory_manager=memory)
        desc = engine.describe_profile("u1")
        assert "有经验创作者" in desc
        assert "food" in desc

    def test_llm_caller_used(self):
        called = []
        def fake_llm(prompt, max_tokens=120):
            called.append((prompt, max_tokens))
            return "一位专注美食赛道的有经验创作者，偏好暖色调风格，发布时间偏好早晨。"
        engine = ProfileEngine(llm_caller=fake_llm)
        desc = engine.describe_profile("u1")
        assert len(called) == 1
        assert "美食" in desc
        assert "有经验" in desc


# ============================================================================
# Test PenetrationTrigger
# ============================================================================

class TestPenetrationTriggerDataclass:

    def test_to_dict(self):
        t = PenetrationTrigger(
            penetration_type=PenetrationType.TOPIC_RECOMMEND,
            trigger_state="recommend",
            content="测试内容",
            options=["采纳", "跳过"],
            confidence=0.85,
        )
        d = t.to_dict()
        assert d["penetration_type"] == "topic_recommend"
        assert d["trigger_state"] == "recommend"
        assert d["options"] == ["采纳", "跳过"]


# ============================================================================
# Test PreferenceSource
# ============================================================================

class TestPreferenceSource:

    def test_weight_values(self):
        assert PreferenceSource.EXPLICIT.value == "explicit"
        assert PreferenceSource.INFERRED.value == "inferred"
        assert PreferenceSource.INITIAL.value == "initial"


class TestUserStage:

    def test_stage_values(self):
        assert UserStage.STAGE_1.value == 1
        assert UserStage.STAGE_2.value == 2
        assert UserStage.STAGE_3.value == 3