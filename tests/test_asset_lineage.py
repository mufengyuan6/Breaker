"""AssetLineage 测试 — Redis Hash 血缘溯源（fakeredis）"""
from __future__ import annotations

import json
import time

import pytest
from fakeredis import FakeRedis  # type: ignore[import-untyped]

from app.services.asset_lineage import AssetLineage, LineageRecord


@pytest.fixture
def redis_client():
    return FakeRedis()


@pytest.fixture
def lineage(redis_client):
    return AssetLineage(redis_client=redis_client)


class TestLineageRecord:
    def test_create_record_basic(self):
        r = LineageRecord(
            task_id="T001",
            phase=1,
            step_name="topic_deconstruct",
            inputs={"topic_id": "t_001", "keyword": "AI工具"},
            output="script_t_001.json",
            metadata={"model": "qwen", "prompt_ver": "v2.1"},
        )
        assert r.task_id == "T001"
        assert r.phase == 1
        assert r.step_name == "topic_deconstruct"
        assert r.inputs["topic_id"] == "t_001"
        assert r.output == "script_t_001.json"
        assert r.metadata["model"] == "qwen"

    def test_timestamp_auto_set(self):
        r = LineageRecord(
            task_id="T001", phase=1, step_name="test",
            inputs={}, output="x",
        )
        assert r.timestamp is not None


class TestAssetLineageRecordGet:
    def test_record_and_get_single_step(self, lineage):
        lineage.record(
            task_id="P001",
            phase=1,
            step_name="topic_deconstruct",
            inputs={"topic_id": "t_001"},
            output="script.json",
            metadata={"model": "qwen"},
        )
        records = lineage.get_by_task_id("P001")
        assert len(records) == 1
        r = records[0]
        assert r["phase"] == 1
        assert r["step"] == "topic_deconstruct"
        assert r["inputs"]["topic_id"] == "t_001"
        assert r["output"] == "script.json"
        assert r["metadata"]["model"] == "qwen"
        assert "timestamp" in r

    def test_record_multi_phase_ordered(self, lineage):
        lineage.record("P002", 3, "render", {"script": "s1"}, "video.mp4")
        lineage.record("P002", 1, "deconstruct", {"topic": "t1"}, "script.json")
        lineage.record("P002", 4, "harness", {"video": "video.mp4"}, "final.mp4")
        lineage.record("P002", 2, "storyboard", {"script": "script.json"}, "storyboard.json")

        records = lineage.get_by_task_id("P002")
        assert len(records) == 4
        phases = [r["phase"] for r in records]
        assert phases == [1, 2, 3, 4]  # sorted by phase

    def test_get_nonexistent_task(self, lineage):
        records = lineage.get_by_task_id("NOEXIST")
        assert records == []

    def test_record_overwrite_same_phase_step(self, lineage):
        lineage.record("P003", 1, "deconstruct", {"v": 1}, "out_v1")
        lineage.record("P003", 1, "deconstruct", {"v": 2}, "out_v2")
        records = lineage.get_by_task_id("P003")
        assert len(records) == 1
        assert records[0]["output"] == "out_v2"

    def test_ttl_set_on_record(self, lineage):
        lineage.record("P004", 1, "deconstruct", {}, "out")
        ttl = lineage.redis.ttl("lineage:P004")
        # fakeredis TTL in seconds, should be around 30 days = 2592000
        assert ttl > 2590000  # ~30 days

    def test_metadata_default_empty(self, lineage):
        lineage.record("P005", 1, "step", {"a": 1}, "out")
        records = lineage.get_by_task_id("P005")
        assert records[0]["metadata"] == {}


class TestTraceOutput:
    def test_trace_found(self, lineage):
        lineage.record("T100", 1, "step1", {}, "unique_out_123")
        result = lineage.trace_output("unique_out_123")
        assert result is not None
        assert result["task_id"] == "T100"
        assert result["output"] == "unique_out_123"

    def test_trace_not_found(self, lineage):
        result = lineage.trace_output("nonexistent_output")
        assert result is None

    def test_trace_first_match(self, lineage):
        lineage.record("T201", 1, "a", {}, "shared_out")
        lineage.record("T202", 2, "b", {}, "shared_out")
        result = lineage.trace_output("shared_out")
        assert result is not None
        # Returns first match (either T201 or T202)
        assert result["task_id"] in ("T201", "T202")


class TestDefaultConstruction:
    """无注入 redis_client 时用内存 dict fallback，测试隔离"""

    def test_no_redis_client_fallback(self):
        """不传 redis_client 时应 fallback 到内存实现"""
        l = AssetLineage()
        l.record("T_FB", 1, "step", {"x": 1}, "out")
        records = l.get_by_task_id("T_FB")
        assert len(records) == 1
        assert records[0]["output"] == "out"

    def test_no_redis_trace(self):
        l = AssetLineage()
        l.record("T_FB2", 2, "s", {}, "unique")
        result = l.trace_output("unique")
        assert result is not None
        assert result["task_id"] == "T_FB2"