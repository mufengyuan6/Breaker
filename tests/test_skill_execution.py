"""SkillLoader + ExecutionEngine 单元测试"""

import pytest
import asyncio
from app.agents.produce.skill_loader import (
    SkillLoader, SkillDefinition, WorkflowStep, RetryPolicy,
)
from app.agents.produce.execution_engine import (
    ExecutionEngine, StepExecution, TaskState,
)


# ============== SkillLoader ==============

class TestSkillLoader:
    def test_builtin_skills_loaded(self):
        loader = SkillLoader()
        skills = loader.list_skills()
        assert "video-sop-v5" in skills
        assert "image-sop" in skills
        assert "text-sop" in skills
        assert "edit-sop" in skills

    def test_load_video_sop(self):
        loader = SkillLoader()
        skill = loader.load_skill("video_sop", "video")
        assert skill.skill_id == "video-sop-v5"
        assert len(skill.workflow) == 6

    def test_load_image_sop(self):
        loader = SkillLoader()
        skill = loader.load_skill("video_sop", "image_text")
        # v5.1: IT-1～IT-5；兼容别名 image-sop 仍可 list
        assert skill.skill_id in ("image-sop-v51", "image-sop")
        assert len(skill.workflow) == 5
        assert "image-sop" in loader.list_skills()
        assert "image-sop-v51" in loader.list_skills()

    def test_load_text_sop(self):
        loader = SkillLoader()
        skill = loader.load_skill("video_sop", "text")
        assert skill.skill_id in ("text-sop-v51", "text-sop")
        assert len(skill.workflow) == 4
        assert "text-sop" in loader.list_skills()
        assert "text-sop-v51" in loader.list_skills()

    def test_load_edit_sop(self):
        loader = SkillLoader()
        skill = loader.load_skill("edit", "video")
        assert skill.skill_id == "edit-sop"
        assert len(skill.workflow) == 3

    def test_load_fallback_to_default(self):
        loader = SkillLoader()
        # 未知 content_type → fallback 到 video-sop-v5
        skill = loader.load_skill("video_sop", "unknown")
        assert skill.skill_id == "video-sop-v5"

    def test_load_no_skill_raises(self):
        loader = SkillLoader(skills={}, load_builtins=False)
        with pytest.raises(ValueError, match="No skill found"):
            loader.load_skill("nonexistent")

    def test_inject_prompts(self):
        loader = SkillLoader()
        skill = loader.load_skill("video-sop", "video")
        prompts = loader.inject_prompts(skill, {"top_style": "minimalist"})
        assert "script_generation" in prompts
        assert "storyboard_split" in prompts

    def test_inject_prompts_missing_vars(self):
        loader = SkillLoader()
        skill = loader.load_skill("video-sop", "video")
        # 模板变量缺失 → 保留原文
        prompts = loader.inject_prompts(skill, {})
        assert "script_generation" in prompts

    def test_expand_to_steps(self):
        loader = SkillLoader()
        skill = loader.load_skill("video-sop", "video")
        steps = loader.expand_to_steps(skill)
        assert len(steps) == 6
        assert steps[0].step_id == "script_generation"
        assert steps[0].depends_on == []

    def test_register_custom_skill(self):
        loader = SkillLoader()
        custom = SkillDefinition(
            skill_id="custom-sop",
            name="自定义SOP",
            workflow=[
                WorkflowStep(step_id="step1", tool="llm", depends_on=[]),
            ],
        )
        loader.register_skill(custom)
        assert "custom-sop" in loader.list_skills()
        skill = loader.get_skill("custom-sop")
        assert skill.name == "自定义SOP"

    def test_get_skill_nonexistent(self):
        loader = SkillLoader()
        assert loader.get_skill("nonexistent") is None


# ============== WorkflowStep / RetryPolicy ==============

class TestWorkflowModels:
    def test_workflow_step_to_dict(self):
        step = WorkflowStep(
            step_id="test_step",
            name="测试步骤",
            tool="llm",
            depends_on=["dep1"],
            retry_policy=RetryPolicy(max_retries=5, backoff="linear"),
        )
        d = step.to_dict()
        assert d["step_id"] == "test_step"
        assert d["depends_on"] == ["dep1"]
        assert d["retry_policy"]["max_retries"] == 5

    def test_skill_definition_to_dict(self):
        skill = SkillDefinition(
            skill_id="test-skill",
            name="测试技能",
            workflow=[WorkflowStep(step_id="s1")],
        )
        d = skill.to_dict()
        assert d["skill_id"] == "test-skill"
        assert len(d["workflow"]) == 1


# ============== ExecutionEngine ==============

class TestExecutionEngine:
    def test_sync_execution_simple(self):
        steps = [
            WorkflowStep(step_id="s1", tool="llm", depends_on=[]),
            WorkflowStep(step_id="s2", tool="tts_api", depends_on=["s1"]),
        ]
        engine = ExecutionEngine()
        results = engine.execute_sync(steps, {"s1": "prompt1", "s2": "prompt2"})
        assert len(results) == 2
        assert results[0].state == TaskState.SUCCESS
        assert results[1].state == TaskState.SUCCESS

    def test_sync_execution_with_dependency(self):
        steps = [
            WorkflowStep(step_id="s1", tool="llm", depends_on=[]),
            WorkflowStep(step_id="s2", tool="tts_api", depends_on=["s1"]),
            WorkflowStep(step_id="s3", tool="ffmpeg", depends_on=["s2"]),
        ]
        engine = ExecutionEngine()
        results = engine.execute_sync(steps, {})
        assert all(r.state == TaskState.SUCCESS for r in results)

    def test_sync_execution_with_failure(self):
        def failing_executor(step, input_data):
            if step.step_id == "s2":
                raise RuntimeError("TTS failed")
            return {"status": "ok"}

        steps = [
            WorkflowStep(step_id="s1", tool="llm", depends_on=[]),
            WorkflowStep(step_id="s2", tool="tts_api", depends_on=["s1"],
                         retry_policy=RetryPolicy(max_retries=0)),
        ]
        engine = ExecutionEngine(tool_executor=failing_executor)
        results = engine.execute_sync(steps, {})
        assert results[0].state == TaskState.SUCCESS
        assert results[1].state == TaskState.FAILED

    def test_sync_execution_with_retry(self):
        call_count = {"s2": 0}

        def retry_executor(step, input_data):
            if step.step_id == "s2":
                call_count["s2"] += 1
                if call_count["s2"] < 3:
                    raise RuntimeError("Temporary failure")
            return {"status": "ok"}

        steps = [
            WorkflowStep(step_id="s1", tool="llm", depends_on=[]),
            WorkflowStep(step_id="s2", tool="tts_api", depends_on=["s1"],
                         retry_policy=RetryPolicy(max_retries=3)),
        ]
        engine = ExecutionEngine(tool_executor=retry_executor)
        results = engine.execute_sync(steps, {})
        assert results[1].state == TaskState.SUCCESS
        assert results[1].retry_count == 2

    def test_sync_execution_with_fallback(self):
        def primary_executor(step, input_data):
            if step.tool == "kling_api":
                raise RuntimeError("Kling API down")
            return {"status": "ok"}

        steps = [
            WorkflowStep(step_id="s1", tool="kling_api", depends_on=[],
                         retry_policy=RetryPolicy(max_retries=0, fallback_tool="llm")),
        ]
        engine = ExecutionEngine(tool_executor=primary_executor)
        results = engine.execute_sync(steps, {})
        assert results[0].state == TaskState.SUCCESS

    def test_get_execution(self):
        steps = [WorkflowStep(step_id="s1", tool="llm", depends_on=[])]
        engine = ExecutionEngine()
        engine.execute_sync(steps, {})
        exec_record = engine.get_execution("s1")
        assert exec_record is not None
        assert exec_record.step_id == "s1"

    def test_step_execution_to_dict(self):
        exec_record = StepExecution(
            step_id="s1",
            state=TaskState.SUCCESS,
            output_data={"result": "ok"},
        )
        d = exec_record.to_dict()
        assert d["step_id"] == "s1"
        assert d["state"] == "success"

    def test_on_step_complete_callback(self):
        completed = []

        def on_complete(exec_record):
            completed.append(exec_record.step_id)

        steps = [
            WorkflowStep(step_id="s1", tool="llm", depends_on=[]),
            WorkflowStep(step_id="s2", tool="tts_api", depends_on=["s1"]),
        ]
        engine = ExecutionEngine(on_step_complete=on_complete)
        engine.execute_sync(steps, {})
        assert "s1" in completed
        assert "s2" in completed


# ============== ExecutionEngine Async ==============

class TestExecutionEngineAsync:
    @pytest.mark.asyncio
    async def test_async_parallel_execution(self):
        steps = [
            WorkflowStep(step_id="s1", tool="llm", depends_on=[]),
            WorkflowStep(step_id="s2", tool="tts_api", depends_on=["s1"]),
            WorkflowStep(step_id="s3", tool="kling_api", depends_on=["s1"]),
            WorkflowStep(step_id="s4", tool="ffmpeg", depends_on=["s2", "s3"]),
        ]
        engine = ExecutionEngine()
        results = await engine.execute_async(steps, {})
        assert len(results) == 4
        # s2 和 s3 应该并行执行
        assert all(r.state == TaskState.SUCCESS for r in results)

    @pytest.mark.asyncio
    async def test_async_with_failure(self):
        def failing_executor(step, input_data):
            if step.step_id == "s2":
                raise RuntimeError("Failed")
            return {"status": "ok"}

        steps = [
            WorkflowStep(step_id="s1", tool="llm", depends_on=[]),
            WorkflowStep(step_id="s2", tool="tts_api", depends_on=["s1"],
                         retry_policy=RetryPolicy(max_retries=0)),
        ]
        engine = ExecutionEngine(tool_executor=failing_executor)
        results = await engine.execute_async(steps, {})
        assert results[0].state == TaskState.SUCCESS
        assert results[1].state == TaskState.FAILED


# ============== TaskState ==============

class TestTaskState:
    def test_all_states(self):
        assert TaskState.PENDING.value == "pending"
        assert TaskState.RUNNING.value == "running"
        assert TaskState.SUCCESS.value == "success"
        assert TaskState.FAILED.value == "failed"
        assert TaskState.RETRYING.value == "retrying"
        assert TaskState.CANCELLED.value == "cancelled"
        assert TaskState.WAITING_DEPENDENCY.value == "waiting_dependency"
