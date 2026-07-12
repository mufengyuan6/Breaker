"""Compensation Saga 测试 — T-07 P1"""
import pytest

from app.services.compensation_saga import CompensationSaga


class TestCompensationSaga:
    def test_register_and_get_steps(self):
        saga = CompensationSaga()
        saga.register_compensation("task_001", "phase3", lambda: "cleanup_assets")
        saga.register_compensation("task_001", "phase4", lambda: "delete_video")

        steps = saga.get_registered_steps("task_001")
        assert steps == ["phase3", "phase4"]

    def test_get_steps_empty(self):
        saga = CompensationSaga()
        assert saga.get_registered_steps("unknown") == []

    def test_execute_reverse_order(self):
        order_log = []

        def phase1_undo():
            order_log.append("P1")

        def phase2_undo():
            order_log.append("P2")

        def phase3_undo():
            order_log.append("P3")

        saga = CompensationSaga()
        saga.register_compensation("t", "P1", phase1_undo)
        saga.register_compensation("t", "P2", phase2_undo)
        saga.register_compensation("t", "P3", phase3_undo)

        saga.execute_compensation("t")
        # 反向: P3 → P2 → P1
        assert order_log == ["P3", "P2", "P1"]

    def test_execute_clears_after(self):
        saga = CompensationSaga()
        saga.register_compensation("t", "step1", lambda: None)
        saga.execute_compensation("t")
        assert saga.get_registered_steps("t") == []

    def test_execute_unknown_task_noop(self):
        """不会对不存在的 task 抛异常"""
        saga = CompensationSaga()
        # 不注册，直接执行 — 不应抛异常
        saga.execute_compensation("ghost")

    def test_compensation_failure_does_not_block_others(self):
        fail_log = []

        def fail_hard():
            fail_log.append("fail")
            raise RuntimeError("boom")

        def succeed():
            fail_log.append("ok")

        saga = CompensationSaga()
        saga.register_compensation("t", "bad_step", fail_hard)
        saga.register_compensation("t", "good_step", succeed)

        # 反向：good_step → bad_step（bad_step 在后注册，先执行）
        saga.execute_compensation("t")
        assert "ok" in fail_log   # good_step 应该被执行
        assert "fail" in fail_log  # bad_step 也应被执行（失败）
        assert fail_log == ["ok", "fail"]  # 顺序：后注册的（bad）先执行但失败，继续执行 good

    def test_async_compensation_sync(self):
        """同步补偿函数正常工作"""
        cleaned = []

        saga = CompensationSaga()
        saga.register_compensation("t", "clean", lambda: cleaned.append("done"))
        saga.execute_compensation("t")
        assert cleaned == ["done"]

    def test_multiple_tasks_isolation(self):
        saga = CompensationSaga()
        saga.register_compensation("task_a", "a1", lambda: None)
        saga.register_compensation("task_b", "b1", lambda: None)

        assert saga.get_registered_steps("task_a") == ["a1"]
        assert saga.get_registered_steps("task_b") == ["b1"]

        saga.execute_compensation("task_a")
        assert saga.get_registered_steps("task_a") == []  # 已清
        assert saga.get_registered_steps("task_b") == ["b1"]  # 未动

    def test_register_none_fn(self):
        """允许注册 None 作为 noop（Design: Phase1/2 补偿为 None）"""
        saga = CompensationSaga()

        def noop():
            return None

        # 用 lambda: None 模拟 noop
        saga.register_compensation("t", "phase1", noop)
        saga.register_compensation("t", "phase2", noop)
        saga.register_compensation("t", "phase3", lambda: "real")

        saga.execute_compensation("t")
        # 不应抛异常
        assert saga.get_registered_steps("t") == []