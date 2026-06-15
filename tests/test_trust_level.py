"""TrustLevelManager 测试"""
from __future__ import annotations

import pytest

from app.services.trust_level import TrustLevel, TrustLevelManager


@pytest.fixture
def mgr():
    return TrustLevelManager()


class TestInitial:

    def test_new_user_is_l1(self, mgr):
        record = mgr.get_or_create("user1")
        assert record.level == TrustLevel.L1

    def test_get_level_unknown_user(self, mgr):
        assert mgr.get_level("unknown") == TrustLevel.L1


class TestUpgrade:

    def test_l1_to_l2_after_10_passes(self, mgr):
        for i in range(10):
            mgr.record_pass("user1")
        assert mgr.get_level("user1") == TrustLevel.L2

    def test_l1_not_upgraded_with_redo(self, mgr):
        for i in range(9):
            mgr.record_pass("user1")
        mgr.record_redo("user1")
        mgr.record_pass("user1")
        # 有重做记录，不满足 L2 条件
        assert mgr.get_level("user1") == TrustLevel.L1

    def test_l1_to_l3_after_30_passes(self, mgr):
        for i in range(30):
            mgr.record_pass("user1")
        assert mgr.get_level("user1") == TrustLevel.L3

    def test_l1_not_l3_with_too_many_rollbacks(self, mgr):
        for i in range(29):
            mgr.record_pass("user1")
        mgr.record_rollback("user1")
        mgr.record_rollback("user1")
        mgr.record_rollback("user1")  # 3次回滚 > 2次上限
        mgr.record_pass("user1")
        # 回滚3次 > MAX_ROLLBACK_FOR_L3(2)，不能直升L3
        # 但连续11条通过 + 无重做 → L2
        assert mgr.get_level("user1") == TrustLevel.L2

    def test_l2_to_l3_after_30_passes(self, mgr):
        for i in range(10):
            mgr.record_pass("user1")
        assert mgr.get_level("user1") == TrustLevel.L2
        for i in range(20):
            mgr.record_pass("user1")
        assert mgr.get_level("user1") == TrustLevel.L3


class TestDowngrade:

    def test_l3_to_l2_after_3_below_baseline(self, mgr):
        # 先升级到 L3
        for i in range(30):
            mgr.record_pass("user1")
        assert mgr.get_level("user1") == TrustLevel.L3
        # 连续3条低于基准线
        for i in range(3):
            mgr.record_below_baseline("user1")
        assert mgr.get_level("user1") == TrustLevel.L2

    def test_l2_to_l1_after_5_below_baseline(self, mgr):
        # 升级到 L2
        for i in range(10):
            mgr.record_pass("user1")
        assert mgr.get_level("user1") == TrustLevel.L2
        # 连续5条低于基准线
        for i in range(5):
            mgr.record_below_baseline("user1")
        assert mgr.get_level("user1") == TrustLevel.L1

    def test_pass_resets_below_baseline_counter(self, mgr):
        for i in range(30):
            mgr.record_pass("user1")
        # 2次低于基准线 → 不降级
        mgr.record_below_baseline("user1")
        mgr.record_below_baseline("user1")
        assert mgr.get_level("user1") == TrustLevel.L3
        # 1次通过 → 重置计数器
        mgr.record_pass("user1")
        # 再2次低于基准线 → 仍不降级
        mgr.record_below_baseline("user1")
        mgr.record_below_baseline("user1")
        assert mgr.get_level("user1") == TrustLevel.L3


class TestFailResetsConsecutive:

    def test_fail_resets_consecutive_passes(self, mgr):
        for i in range(9):
            mgr.record_pass("user1")
        mgr.record_fail("user1")
        assert mgr.get_record("user1").consecutive_passes == 0
        assert mgr.get_level("user1") == TrustLevel.L1


class TestRecordKeeping:

    def test_total_published_increments(self, mgr):
        mgr.record_pass("user1")
        mgr.record_fail("user1")
        assert mgr.get_record("user1").total_published == 2

    def test_redo_count(self, mgr):
        mgr.record_redo("user1")
        mgr.record_redo("user1")
        assert mgr.get_record("user1").redo_count == 2

    def test_rollback_count(self, mgr):
        mgr.record_rollback("user1")
        assert mgr.get_record("user1").rollback_count == 1
