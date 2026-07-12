"""Compensation Saga — 借鉴 Temporal，每步注册补偿，失败反向执行"""

from typing import Callable, Dict, List, Tuple
import logging

logger = logging.getLogger(__name__)


class CompensationSaga:
    """补偿事务 Saga
    
    用法：
    1. 每步成功后注册补偿：register_compensation(task_id, step, undo_fn)
    2. 失败时执行补偿：execute_compensation(task_id) → 反向顺序
    
    替代 v1.0 _rollback：每步自定义补偿逻辑（不是一个函数删所有文件）
    """

    def __init__(self):
        self._compensations: Dict[str, List[Tuple[str, Callable]]] = {}

    def register_compensation(self, task_id: str, step_name: str, undo_fn: Callable):
        """注册一步的补偿动作"""
        if task_id not in self._compensations:
            self._compensations[task_id] = []
        self._compensations[task_id].append((step_name, undo_fn))

    def execute_compensation(self, task_id: str):
        """执行补偿（反向顺序）。
        
        注意：此为同步版本，设计为在同步 SOP 异常处理中调用。
        异步版本可通过 asyncio.get_event_loop() 包装。
        """
        if task_id not in self._compensations:
            return

        steps = list(self._compensations[task_id])
        for step_name, undo_fn in reversed(steps):
            try:
                undo_fn()
                logger.info("Saga补偿成功: task=%s, step=%s", task_id, step_name)
            except Exception as e:
                logger.error("Saga补偿失败: task=%s, step=%s, error=%s", task_id, step_name, e)

        del self._compensations[task_id]

    def get_registered_steps(self, task_id: str) -> List[str]:
        """查看已注册的补偿步骤"""
        if task_id not in self._compensations:
            return []
        return [step for step, _ in self._compensations[task_id]]