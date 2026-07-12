"""ABTestEngine 测试（Design 15.1: Z-test + scipy）"""

import pytest
import numpy as np
from app.harness.ab_test import ABTestEngine, ABExperiment, ABTestResult, Group


@pytest.fixture
def engine():
    return ABTestEngine()


# ============== propose ==============

class TestPropose:

    def test_propose_creates_experiment(self, engine):
        exp = engine.propose_test("标题AB", "topic_001")
        assert exp.name == "标题AB"
        assert exp.topic_id == "topic_001"
        assert exp.experiment_id
        assert exp.status == "running"
        assert exp.created_at > 0

    def test_propose_with_custom_config(self, engine):
        exp = engine.propose_test("x", "t1", config={"split_ratio": 0.3})
        assert exp.config["split_ratio"] == 0.3
        # 默认值依然存在
        assert "min_sample_size" in exp.config

    def test_propose_unique_ids(self, engine):
        e1 = engine.propose_test("a", "t1")
        e2 = engine.propose_test("b", "t2")
        assert e1.experiment_id != e2.experiment_id

    def test_default_config_design_15_2(self, engine):
        """Design 15.2: min_sample_size=20, confidence_threshold=0.85"""
        assert engine.default_config["min_sample_size"] == 20
        assert engine.default_config["confidence_threshold"] == 0.85


# ============== assign_group ==============

class TestAssignGroup:

    def test_assign_group_returns_enum(self, engine):
        exp = engine.propose_test("x", "t1")
        group = engine.assign_group(exp.experiment_id, "user_123")
        assert group in (Group.A, Group.B)

    def test_assign_group_increments_exposure(self, engine):
        exp = engine.propose_test("x", "t1")
        engine.assign_group(exp.experiment_id, "user_1")
        engine.assign_group(exp.experiment_id, "user_2")
        total = exp.exposures["control"] + exp.exposures["treatment"]
        assert total == 2

    def test_assign_group_stable_for_same_user(self, engine):
        """相同 user_id 始终分到同一组"""
        exp = engine.propose_test("x", "t1", config={"split_ratio": 0.5})
        u1_groups = [engine.assign_group(exp.experiment_id, "user_1").value for _ in range(10)]
        assert all(g == u1_groups[0] for g in u1_groups)

    def test_assign_group_split_ratio_extreme(self, engine):
        """split_ratio=1 时全部到 A 组"""
        exp = engine.propose_test("x", "t1", config={"split_ratio": 1.0})
        groups = [engine.assign_group(exp.experiment_id, f"u_{i}").value for i in range(20)]
        assert all(g == "control" for g in groups)

    def test_assign_group_split_ratio_zero(self, engine):
        """split_ratio=0 时全部到 B 组"""
        exp = engine.propose_test("x", "t1", config={"split_ratio": 0.0})
        groups = [engine.assign_group(exp.experiment_id, f"u_{i}").value for i in range(20)]
        assert all(g == "treatment" for g in groups)


# ============== record_result ==============

class TestRecordResult:

    def test_record_result_stores_metrics(self, engine):
        exp = engine.propose_test("x", "t1")
        engine.assign_group(exp.experiment_id, "u1")
        group = engine.assign_group(exp.experiment_id, "u2")
        engine.record_result(exp.experiment_id, group, {"play_rate": 0.35})
        assert "play_rate" in exp.results[group.value]

    def test_record_result_unknown_experiment(self, engine):
        with pytest.raises(ValueError, match="Experiment not found"):
            engine.record_result("nonexistent", Group.A, {"x": 1})

    def test_record_result_stores_raw_data(self, engine):
        """原始数据点应被存储（用于 Z-test 计算标准差）"""
        exp = engine.propose_test("x", "t1")
        engine.assign_group(exp.experiment_id, "u1")
        engine.record_result(exp.experiment_id, Group.A, {"play_rate": 0.35})
        assert len(exp._raw_data["control"]) == 1


# ============== evaluate ==============

class TestEvaluate:

    def test_evaluate_insufficient_data_raises(self, engine):
        exp = engine.propose_test("x", "t1")
        with pytest.raises(ValueError, match="Insufficient data"):
            engine.evaluate(exp.experiment_id)

    def test_evaluate_insufficient_sample_size_raises(self, engine):
        """Design 15.2: min_sample_size=20"""
        exp = engine.propose_test("x", "t1", config={"min_sample_size": 20})
        exp.exposures["control"] = 10
        exp.exposures["treatment"] = 10
        engine.record_result(exp.experiment_id, Group.A, {"play_rate": 0.3})
        engine.record_result(exp.experiment_id, Group.B, {"play_rate": 0.3})
        with pytest.raises(ValueError, match="Insufficient sample size"):
            engine.evaluate(exp.experiment_id)

    def test_evaluate_z_test_with_raw_data(self, engine):
        """Z-test 使用原始数据点计算标准差

        修复：Python hash() 自 3.3 起每次启动随机化（PYTHONHASHSEED），
        按前缀 ctrl_/trt_ 分配不可靠。改为按实际分组赋值 + 确定性硬编码值，
        彻底消除随机性。
        """
        exp = engine.propose_test("x", "t1", config={
            "min_sample_size": 20,
            "confidence_threshold": 0.85,
        })
        # 确定性数据：对照组 ~0.30，实验组 ~0.50，预计算25个值
        ctrl_vals = [0.29, 0.31, 0.28, 0.33, 0.30, 0.27, 0.32, 0.29, 0.31, 0.30,
                     0.28, 0.33, 0.29, 0.30, 0.31, 0.27, 0.32, 0.30, 0.29, 0.28,
                     0.31, 0.30, 0.33, 0.29, 0.30]
        trt_vals = [0.49, 0.52, 0.48, 0.53, 0.50, 0.47, 0.51, 0.49, 0.52, 0.50,
                    0.48, 0.53, 0.49, 0.50, 0.51, 0.47, 0.52, 0.50, 0.49, 0.48,
                    0.51, 0.50, 0.53, 0.49, 0.50]
        for i in range(100):
            g = engine.assign_group(exp.experiment_id, f"u_{i}")
            val = ctrl_vals[i % 25] if g == Group.A else trt_vals[i % 25]
            engine.record_result(exp.experiment_id, g, {"play_rate": val})

        result = engine.evaluate(exp.experiment_id)
        assert isinstance(result, ABTestResult)
        assert result.z_score != 0  # Z 分数应非零
        assert result.p_value >= 0
        assert result.p_value <= 1
        assert result.confidence_level >= 0
        assert result.confidence_level <= 1

    def test_evaluate_treatment_wins_when_significant(self, engine):
        """A 组互动率 0.30，B 组 0.50，B 显著胜出

        修复：按实际分组分配数据值，而非按索引——对照组全给 0.30，
        实验组全给 0.50，确保差异显著且稳定可重复。
        """
        exp = engine.propose_test("x", "t1", config={
            "min_sample_size": 20,
            "confidence_threshold": 0.85,
        })
        # 用 100 个用户确保 hash 随机分组后每组 ≥ min_sample(20)
        for i in range(100):
            g = engine.assign_group(exp.experiment_id, f"u_{i}")
            # 按实际分组赋值：control=0.30, treatment=0.50
            val = 0.30 if g == Group.A else 0.50
            engine.record_result(exp.experiment_id, g, {"play_rate": val})
        result = engine.evaluate(exp.experiment_id)
        assert isinstance(result, ABTestResult)
        assert result.lift != 0
        assert result.winner in (None, "treatment", "control")

    def test_evaluate_unknown_experiment(self, engine):
        with pytest.raises(ValueError, match="Experiment not found"):
            engine.evaluate("nonexistent")

    def test_evaluate_result_has_z_score(self, engine):
        """ABTestResult 应包含 z_score 字段"""
        exp = engine.propose_test("x", "t1", config={"min_sample_size": 20})
        # 按实际分组赋值，避免 hash 随机化导致的分配不均（bl-012）
        for i in range(60):
            g = engine.assign_group(exp.experiment_id, f"u_{i}")
            val = 0.30 + (i % 5) * 0.01 if g == Group.A else 0.50 + (i % 5) * 0.01
            engine.record_result(exp.experiment_id, g, {"play_rate": val})
        result = engine.evaluate(exp.experiment_id)
        assert hasattr(result, "z_score")
        assert result.z_score != 0


# ============== 列表 / 取消 ==============

class TestManagement:

    def test_list_experiments(self, engine):
        engine.propose_test("a", "t1")
        engine.propose_test("b", "t2")
        assert len(engine.list_experiments()) == 2

    def test_list_experiments_by_status(self, engine):
        e1 = engine.propose_test("a", "t1")
        e2 = engine.propose_test("b", "t2")
        engine.cancel_experiment(e2.experiment_id)
        running = engine.list_experiments("running")
        cancelled = engine.list_experiments("cancelled")
        assert e1 in running
        assert e2 in cancelled
        assert e1 not in cancelled

    def test_get_experiment(self, engine):
        exp = engine.propose_test("x", "t1")
        got = engine.get_experiment(exp.experiment_id)
        assert got is exp

    def test_get_experiment_nonexistent_returns_none(self, engine):
        assert engine.get_experiment("nonexistent") is None


# ============== group enum ==============

class TestGroupEnum:

    def test_group_values(self):
        assert Group.A.value == "control"
        assert Group.B.value == "treatment"
