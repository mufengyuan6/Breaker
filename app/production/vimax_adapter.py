"""ViMax 本地渲染引擎适配器（Design 20.2）

ViMax 是本地 GPU 扩散模型渲染引擎，通过 ComfyUI HTTP API 调用：
1. submit_task — 提交 ComfyUI workflow
2. poll_status — 轮询渲染进度
3. get_result — 获取渲染视频

与 YunwuVideoClient（云端 API 代理）的区别：
- ViMaxAdapter: 本地 GPU 渲染 → ComfyUI + SD/Flux → 免费但需本地 GPU
- YunwuVideoClient: 云端 API → yunwu.ai 代理 Kling/Sora 等 → 付费但随时可用

用 Protocol 注入 HTTP 调用，测试时用 FakeTransport。
当前状态：接口就绪，RealViMaxTransport（ComfyUI 桥接）待实现。
"""
from __future__ import annotations

import json
import logging
import time
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Dict, Optional, Protocol

logger = logging.getLogger(__name__)


class ViMaxTaskStatus(Enum):
    """ViMax 任务状态"""
    PENDING = "pending"
    PROCESSING = "processing"
    COMPLETED = "completed"
    FAILED = "failed"


@dataclass
class ViMaxTask:
    """ViMax 渲染任务"""
    task_id: str = ""
    status: ViMaxTaskStatus = ViMaxTaskStatus.PENDING
    prompt: str = ""
    style_guidance: Dict[str, Any] = field(default_factory=dict)
    render_settings: Dict[str, Any] = field(default_factory=dict)
    result_url: str = ""
    result_duration: float = 0.0
    error: str = ""
    created_at: float = 0.0
    completed_at: float = 0.0

    def __post_init__(self):
        if not self.created_at:
            self.created_at = time.time()


@dataclass
class ViMaxResult:
    """ViMax 渲染结果"""
    success: bool
    task_id: str = ""
    output_url: str = ""
    duration: float = 0.0
    metadata: Dict[str, Any] = field(default_factory=dict)
    error: str = ""


# ============== HTTP 传输协议 ==============

class ViMaxTransport(Protocol):
    """ViMax HTTP 传输层（测试时注入 FakeTransport）"""
    def post(self, path: str, body: dict) -> dict:
        ...

    def get(self, path: str) -> dict:
        ...


class FakeViMaxTransport:
    """Fake ViMax 传输层 — 用于测试"""
    def __init__(self, should_fail: bool = False, process_delay: float = 0.0):
        self.should_fail = should_fail
        self.process_delay = process_delay
        self._tasks: Dict[str, dict] = {}
        self._counter = 0

    def post(self, path: str, body: dict) -> dict:
        if self.should_fail:
            return {"status": "error", "message": "ViMax service unavailable"}

        if "/submit" in path:
            self._counter += 1
            task_id = f"vimax_{self._counter:06d}"
            self._tasks[task_id] = {
                "task_id": task_id,
                "status": "processing",
                "prompt": body.get("prompt", ""),
            }
            return {"status": "ok", "task_id": task_id}

        return {"status": "error", "message": "Unknown endpoint"}

    def get(self, path: str) -> dict:
        if "/status/" in path:
            task_id = path.split("/status/")[-1]
            task = self._tasks.get(task_id)
            if task is None:
                return {"status": "error", "message": "Task not found"}
            return {"status": "ok", "task_status": "completed", "result_url": f"https://vimax.example.com/result/{task_id}"}

        if "/result/" in path:
            task_id = path.split("/result/")[-1]
            return {
                "status": "ok",
                "task_id": task_id,
                "result_url": f"https://vimax.example.com/result/{task_id}",
                "duration": 30.0,
                "metadata": {"fps": 30, "resolution": "1080x1920"},
            }

        return {"status": "error", "message": "Unknown endpoint"}


# ============== ViMax 适配器 ==============

class ViMaxAdapter:
    """ViMax 渲染引擎适配器

    用法:
        adapter = ViMaxAdapter(endpoint="https://vimax.example.com")
        task = adapter.submit_task(prompt="...", style_guidance={...})
        result = adapter.wait_for_result(task.task_id, timeout=120)
    """

    DEFAULT_ENDPOINT = "https://vimax.example.com/api/v1"
    POLL_INTERVAL = 5.0       # 轮询间隔（秒）
    DEFAULT_TIMEOUT = 180.0   # 默认超时（秒）
    MAX_RETRIES = 3           # 最大重试次数

    def __init__(self,
                 endpoint: str = "",
                 transport: Optional[ViMaxTransport] = None,
                 api_key: str = ""):
        self.endpoint = endpoint or self.DEFAULT_ENDPOINT
        self.transport = transport or FakeViMaxTransport()
        self.api_key = api_key

    def submit_task(self, prompt: str,
                    style_guidance: Optional[Dict] = None,
                    render_settings: Optional[Dict] = None) -> ViMaxTask:
        """提交渲染任务"""
        body = {
            "prompt": prompt,
            "style_guidance": style_guidance or {},
            "render_settings": render_settings or {"resolution": "1080x1920", "fps": 30},
        }

        if self.api_key:
            body["api_key"] = self.api_key

        for attempt in range(self.MAX_RETRIES):
            try:
                resp = self.transport.post(f"{self.endpoint}/submit", body)
                if resp.get("status") == "ok":
                    task_id = resp["task_id"]
                    return ViMaxTask(
                        task_id=task_id,
                        status=ViMaxTaskStatus.PROCESSING,
                        prompt=prompt,
                        style_guidance=style_guidance or {},
                        render_settings=render_settings or {},
                    )
                else:
                    logger.warning("ViMax submit failed (attempt %d): %s",
                                   attempt + 1, resp.get("message"))
            except Exception as e:
                logger.warning("ViMax submit error (attempt %d): %s", attempt + 1, e)

        return ViMaxTask(
            status=ViMaxTaskStatus.FAILED,
            prompt=prompt,
            error="Failed to submit task after retries",
        )

    def poll_status(self, task_id: str) -> ViMaxTaskStatus:
        """轮询任务状态"""
        try:
            resp = self.transport.get(f"{self.endpoint}/status/{task_id}")
            if resp.get("status") == "ok":
                status_str = resp.get("task_status", "pending")
                return ViMaxTaskStatus(status_str)
            return ViMaxTaskStatus.FAILED
        except Exception as e:
            logger.error("ViMax poll error: %s", e)
            return ViMaxTaskStatus.FAILED

    def get_result(self, task_id: str) -> ViMaxResult:
        """获取渲染结果"""
        try:
            resp = self.transport.get(f"{self.endpoint}/result/{task_id}")
            if resp.get("status") == "ok":
                return ViMaxResult(
                    success=True,
                    task_id=resp.get("task_id", task_id),
                    output_url=resp.get("result_url", ""),
                    duration=resp.get("duration", 0.0),
                    metadata=resp.get("metadata", {}),
                )
            return ViMaxResult(success=False, task_id=task_id,
                               error=resp.get("message", "Unknown error"))
        except Exception as e:
            return ViMaxResult(success=False, task_id=task_id, error=str(e))

    def wait_for_result(self, task_id: str,
                        timeout: Optional[float] = None) -> ViMaxResult:
        """等待渲染完成（轮询）"""
        timeout = timeout or self.DEFAULT_TIMEOUT
        deadline = time.time() + timeout

        while time.time() < deadline:
            status = self.poll_status(task_id)

            if status == ViMaxTaskStatus.COMPLETED:
                return self.get_result(task_id)

            if status == ViMaxTaskStatus.FAILED:
                return ViMaxResult(success=False, task_id=task_id,
                                   error="Task failed on ViMax side")

            time.sleep(self.POLL_INTERVAL)

        return ViMaxResult(success=False, task_id=task_id,
                           error=f"Timeout after {timeout}s")

    def render_from_scene_graph(self, vimax_scene_graph) -> ViMaxResult:
        """从 ViMaxSceneGraph 渲染视频（便捷方法）"""
        # 合并所有 prompt 为一个
        combined_prompt = "; ".join(vimax_scene_graph.diffusion_prompts)

        task = self.submit_task(
            prompt=combined_prompt,
            style_guidance=dict(vimax_scene_graph.style_guidance),
            render_settings=dict(vimax_scene_graph.render_settings),
        )

        if task.status == ViMaxTaskStatus.FAILED:
            return ViMaxResult(success=False, error=task.error)

        # Mock transport 立即完成，真实环境需要轮询
        return self.get_result(task.task_id)
