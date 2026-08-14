"""Feature Flag 测试 — T-08 P1"""
import pytest

from app.services.feature_flag import FeatureFlag


class TestFeatureFlag:
    def test_L1_defaults(self):
        ff = FeatureFlag(trust_level="L1")
        assert ff.is_enabled("auto_publish") is False
        assert ff.is_enabled("skip_checkpoint_b") is False
        assert ff.is_enabled("batch_production") is True

    def test_L2_defaults(self):
        ff = FeatureFlag(trust_level="L2")
        assert ff.is_enabled("auto_publish") is True
        assert ff.is_enabled("auto_next_topic") is False
        assert ff.is_enabled("skip_checkpoint_b") is True
        assert ff.is_enabled("shadow_test_enabled") is True

    def test_L3_defaults(self):
        ff = FeatureFlag(trust_level="L3")
        assert ff.is_enabled("auto_publish") is True
        assert ff.is_enabled("auto_next_topic") is True
        assert ff.is_enabled("skip_checkpoint_a") is True
        assert ff.is_enabled("ab_test_auto_apply") is True
        assert ff.is_enabled("auto_maintain_style") is True

    def test_unknown_flag_fail_closed(self):
        ff = FeatureFlag(trust_level="L3")
        assert ff.is_enabled("nonexistent_flag") is False

    def test_user_override(self):
        """L2 用户可手动覆盖部分开关"""
        ff = FeatureFlag(trust_level="L2")
        # L2 default: skip_checkpoint_a = False
        assert ff.is_enabled("skip_checkpoint_a") is False
        # Override
        ff.set_override("skip_checkpoint_a", True)
        assert ff.is_enabled("skip_checkpoint_a") is True
        # Other flags unaffected
        assert ff.is_enabled("auto_publish") is True

    def test_override_takes_priority(self):
        ff = FeatureFlag(trust_level="L1")
        ff.set_override("auto_publish", True)
        # L1 default = False, but override = True
        assert ff.is_enabled("auto_publish") is True

    def test_override_can_disable_L3_flag(self):
        """L2 用户手动关闭 auto_publish"""
        ff = FeatureFlag(trust_level="L2")
        assert ff.is_enabled("auto_publish") is True
        ff.set_override("auto_publish", False)
        assert ff.is_enabled("auto_publish") is False

    def test_get_all_flags(self):
        ff = FeatureFlag(trust_level="L2")
        all_flags = ff.get_all_flags()
        assert isinstance(all_flags, dict)
        assert "auto_publish" in all_flags
        assert "batch_production" in all_flags
        assert all_flags["auto_publish"] is True
        assert all_flags["skip_checkpoint_a"] is False

    def test_get_all_flags_with_override(self):
        ff = FeatureFlag(trust_level="L2")
        ff.set_override("skip_checkpoint_a", True)
        flags = ff.get_all_flags()
        assert flags["skip_checkpoint_a"] is True  # override wins

    def test_default_trust_level_L1(self):
        ff = FeatureFlag()
        assert ff.trust_level == "L1"
        assert ff.is_enabled("auto_publish") is False