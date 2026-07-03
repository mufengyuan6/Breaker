"""ExecutionEngine — DAG 状态机 + 并行调度 + 重试

职责：
1. 管理步骤执行状态（TaskState 状态机）
2. 按 DAG 依赖关系分组并行执行
3. 重试策略（指数退避/线性退避 + 降级）
4. 推送执行进度

参考 Design v5 §2.2a.4
"""

from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any, Callable, Dict, List, Optional

from app.agents.produce.skill_loader import WorkflowStep, RetryPolicy

logger = logging.getLogger(__name__)


# ============================================================================
# Data Models
# ============================================================================

class TaskState(str, Enum):
    """步骤执行状态"""
    PENDING = "pending"
    RUNNING = "running"
    WAITING_DEPENDENCY = "waiting_dependency"
    SUCCESS = "success"
    FAILED = "failed"
    CANCELLED = "cancelled"
    RETRYING = "retrying"


@dataclass
class StepExecution:
    """单步执行记录——每步可追踪"""
    step_id: str
    state: TaskState = TaskState.PENDING
    input_data: Dict[str, Any] = field(default_factory=dict)
    output_data: Optional[Dict[str, Any]] = None
    error: Optional[str] = None
    retry_count: int = 0
    started_at: Optional[str] = None
    completed_at: Optional[str] = None
    cost_usd: float = 0.0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "step_id": self.step_id,
            "state": self.state.value,
            "input_data": self.input_data,
            "output_data": self.output_data,
            "error": self.error,
            "retry_count": self.retry_count,
            "started_at": self.started_at,
            "completed_at": self.completed_at,
            "cost_usd": self.cost_usd,
        }


# ============================================================================
# ExecutionEngine
# ============================================================================

class ExecutionEngine:
    """DAG 状态机 + 并行调度

    核心流程：
    1. 接收 WorkflowStep 列表
    2. 按 DAG 依赖关系分组
    3. 并行执行同组步骤
    4. 重试 + 降级
    5. 推送进度
    """

    def __init__(
        self,
        tool_executor: Optional[Callable] = None,
        on_step_complete: Optional[Callable] = None,
    ):
        """
        Args:
            tool_executor: 工具执行回调 (step: WorkflowStep, input_data: dict) -> dict
            on_step_complete: 步骤完成回调 (step_exec: StepExecution) -> None
        """
        self.tool_executor = tool_executor or self._default_tool_executor
        self.on_step_complete = on_step_complete
        self._executions: Dict[str, StepExecution] = {}

    def execute_sync(self, steps: List[WorkflowStep],
                     prompts: Dict[str, str]) -> List[StepExecution]:
        """同步执行 DAG（按依赖顺序串行）"""
        self._executions = {}
        sorted_steps = self._topological_sort(steps)

        for step in sorted_steps:
            exec_record = StepExecution(
                step_id=step.step_id,
                state=TaskState.RUNNING,
                input_data=prompts.get(step.step_id, {}),
                started_at=datetime.now().isoformat(),
            )
            self._executions[step.step_id] = exec_record

            # 检查依赖是否全部成功
            if not self._check_dependencies(step):
                exec_record.state = TaskState.WAITING_DEPENDENCY
                exec_record.error = "Dependencies not met"
                exec_record.completed_at = datetime.now().isoformat()
                continue

            # 执行步骤（带重试）
            self._execute_step_with_retry(step, exec_record)

            # 回调
            if self.on_step_complete:
                try:
                    self.on_step_complete(exec_record)
                except Exception as e:
                    logger.warning("on_step_complete callback failed: %s", e)
                    pass

        return list(self._executions.values())

    async def execute_async(self, steps: List[WorkflowStep],
                            prompts: Dict[str, str]) -> List[StepExecution]:
        """异步并行执行 DAG"""
        self._executions = {}
        remaining = list(steps)

        while remaining:
            # 找所有依赖已满足的步骤
            ready = [
                s for s in remaining
                if all(
                    dep in self._executions
                    and self._executions[dep].state == TaskState.SUCCESS
                    for dep in s.depends_on
                )
            ]

            if not ready:
                # 检查是否有死锁
                if remaining:
                    for s in remaining:
                        if s.step_id not in self._executions:
                            self._executions[s.step_id] = StepExecution(
                                step_id=s.step_id,
                                state=TaskState.FAILED,
                                error="DAG deadlock: no ready steps",
                            )
                break

            # 并行执行所有 ready 步骤
            tasks = []
            for step in ready:
                exec_record = StepExecution(
                    step_id=step.step_id,
                    state=TaskState.RUNNING,
                    input_data=prompts.get(step.step_id, {}),
                    started_at=datetime.now().isoformat(),
                )
                self._executions[step.step_id] = exec_record
                tasks.append(self._execute_step_async(step, exec_record))

            await asyncio.gather(*tasks, return_exceptions=True)

            # 从 remaining 中移除已完成的
            remaining = [s for s in remaining if s.step_id not in self._executions
                         or self._executions[s.step_id].state not in
                         (TaskState.SUCCESS, TaskState.FAILED, TaskState.CANCELLED)]

        return list(self._executions.values())

    def get_execution(self, step_id: str) -> Optional[StepExecution]:
        """获取步骤执行记录"""
        return self._executions.get(step_id)

    def get_all_executions(self) -> Dict[str, StepExecution]:
        """获取所有执行记录"""
        return dict(self._executions)

    # ------------------------------------------------------------------
    # Internal
    # ------------------------------------------------------------------

    def _execute_step_with_retry(self, step: WorkflowStep,
                                  exec_record: StepExecution) -> None:
        """执行单步（带重试）"""
        policy = step.retry_policy
        last_error = None

        for attempt in range(policy.max_retries + 1):
            try:
                result = self.tool_executor(step, exec_record.input_data)
                exec_record.output_data = result if isinstance(result, dict) else {"result": str(result)}
                exec_record.state = TaskState.SUCCESS
                exec_record.completed_at = datetime.now().isoformat()
                return
            except Exception as e:
                last_error = str(e)
                exec_record.retry_count = attempt + 1

                if attempt < policy.max_retries:
                    exec_record.state = TaskState.RETRYING
                    logger.warning("Step %s attempt %d failed: %s, retrying...",
                                   step.step_id, attempt + 1, e)
                else:
                    # 重试耗尽 → 降级
                    if policy.fallback_tool:
                        try:
                            fallback_result = self.tool_executor(
                                WorkflowStep(
                                    step_id=step.step_id,
                                    tool=policy.fallback_tool,
                                ),
                                exec_record.input_data,
                            )
                            exec_record.output_data = (
                                fallback_result if isinstance(fallback_result, dict)
                                else {"result": str(fallback_result)}
                            )
                            exec_record.state = TaskState.SUCCESS
                            exec_record.completed_at = datetime.now().isoformat()
                            return
                        except Exception as fallback_err:
                            last_error = f"Primary: {e}, Fallback: {fallback_err}"

                    exec_record.state = TaskState.FAILED
                    exec_record.error = last_error
                    exec_record.completed_at = datetime.now().isoformat()

    async def _execute_step_async(self, step: WorkflowStep,
                                   exec_record: StepExecution) -> None:
        """异步执行单步"""
        try:
            if asyncio.iscoroutinefunction(self.tool_executor):
                result = await self.tool_executor(step, exec_record.input_data)
            else:
                result = self.tool_executor(step, exec_record.input_data)

            exec_record.output_data = result if isinstance(result, dict) else {"result": str(result)}
            exec_record.state = TaskState.SUCCESS
        except Exception as e:
            exec_record.state = TaskState.FAILED
            exec_record.error = str(e)
        finally:
            exec_record.completed_at = datetime.now().isoformat()
            if self.on_step_complete:
                try:
                    self.on_step_complete(exec_record)
                except Exception as e:
                    logger.warning("on_step_complete callback failed: %s", e)
                    pass

    def _check_dependencies(self, step: WorkflowStep) -> bool:
        """检查步骤依赖是否全部成功"""
        for dep_id in step.depends_on:
            dep_exec = self._executions.get(dep_id)
            if not dep_exec or dep_exec.state != TaskState.SUCCESS:
                return False
        return True

    def _topological_sort(self, steps: List[WorkflowStep]) -> List[WorkflowStep]:
        """拓扑排序（保证依赖在前）"""
        step_map = {s.step_id: s for s in steps}
        visited = set()
        result = []

        def visit(step_id: str):
            if step_id in visited:
                return
            visited.add(step_id)
            step = step_map.get(step_id)
            if step:
                for dep in step.depends_on:
                    visit(dep)
                result.append(step)

        for step in steps:
            visit(step.step_id)

        return result

    @staticmethod
    def _default_tool_executor(step: WorkflowStep, input_data: Dict[str, Any]) -> Dict[str, Any]:
        """默认工具执行器（mock）"""
        return {"step_id": step.step_id, "tool": step.tool, "status": "mock_success"}
