"""ViMax 适配器测试"""
from __future__ import annotations

import pytest

from app.production.vimax_adapter import (
    FakeViMaxTransport, ViMaxAdapter, ViMaxResult, ViMaxTaskStatus,
)


@pytest.fixture
def adapter():
    return ViMaxAdapter(transport=FakeViMaxTransport())


@pytest.fixture
def failing_adapter():
    return ViMaxAdapter(transport=FakeViMaxTransport(should_fail=True))


class TestViMaxSubmit:
    def test_submit_task_success(self, adapter):
        task = adapter.submit_task(prompt="AI工具教程视频", style_guidance={"lighting": "natural"})
        assert task.status == ViMaxTaskStatus.PROCESSING
        assert task.task_id.startswith("vimax_")
        assert task.prompt == "AI工具教程视频"

    def test_submit_task_with_render_settings(self, adapter):
        task = adapter.submit_task(
            prompt="测试",
            render_settings={"resolution": "4K", "fps": 60},
        )
        assert task.status == ViMaxTaskStatus.PROCESSING

    def test_submit_task_failure(self, failing_adapter):
        task = failing_adapter.submit_task(prompt="测试")
        assert task.status == ViMaxTaskStatus.FAILED
        assert "retries" in task.error.lower() or "failed" in task.error.lower()


class TestViMaxPoll:
    def test_poll_status_completed(self, adapter):
        task = adapter.submit_task(prompt="测试")
        status = adapter.poll_status(task.task_id)
        assert status == ViMaxTaskStatus.COMPLETED

    def test_poll_status_unknown_task(self, adapter):
        # FakeViMaxTransport 返回 error → FAILED
        status = adapter.poll_status("nonexistent_task")
        assert status == ViMaxTaskStatus.FAILED


class TestViMaxResult:
    def test_get_result_success(self, adapter):
        task = adapter.submit_task(prompt="测试")
        result = adapter.get_result(task.task_id)
        assert result.success is True
        assert result.output_url != ""
        assert result.duration > 0

    def test_get_result_unknown_task(self, adapter):
        result = adapter.get_result("nonexistent")
        # FakeViMaxTransport 返回 ok 带默认数据
        assert result.task_id == "nonexistent"


class TestViMaxRenderFromSceneGraph:
    def test_render_from_scene_graph(self, adapter):
        from app.production.scene_graph import ViMaxSceneGraph
        vg = ViMaxSceneGraph(
            topic_id="T001",
            script="AI工具教程",
            scene_sequence=["hook_dynamic", "main_dynamic"],
            diffusion_prompts=["Hook scene", "Main content"],
            style_guidance={"lighting": "dramatic"},
            render_settings={"resolution": "1080x1920", "duration": 30},
        )
        result = adapter.render_from_scene_graph(vg)
        assert result.success is True
        assert result.duration > 0

    def test_render_from_scene_graph_failure(self, failing_adapter):
        from app.production.scene_graph import ViMaxSceneGraph
        vg = ViMaxSceneGraph(
            topic_id="T001",
            scene_sequence=["s1"],
            diffusion_prompts=["test"],
        )
        result = failing_adapter.render_from_scene_graph(vg)
        assert result.success is False


class TestViMaxWaitForResult:
    def test_wait_immediate_completion(self, adapter):
        """Fake transport 立即完成"""
        task = adapter.submit_task(prompt="测试")
        result = adapter.wait_for_result(task.task_id, timeout=5.0)
        assert result.success is True

    def test_wait_timeout(self, adapter):
        """测试超时逻辑（直接用一个不存在的 task_id，poll 返回 FAILED）"""
        result = adapter.wait_for_result("nonexistent_task", timeout=3.0)
        # FakeTransport 对不存在任务返回 FAILED，不会等到 timeout
        assert result.success is False
