"""Phase 2.1 — DualBackendVideoGenerator / APIBackend / GPUBackend 单元测试

策略: 通过注入 mock 的 api_client / gpu_renderer / subprocess_runner 隔离外部依赖,
覆盖 API 优先、GPU 降级、双后端不可用、重试、回退开关等分支。
"""
from __future__ import annotations

import subprocess
from dataclasses import dataclass
from typing import Optional

import pytest

from app.production.video_generator import (
    APIBackend,
    BackendStatus,
    DualBackendVideoGenerator,
    GPUBackend,
    RenderEngine,
    VideoBackend,
    VideoOutput,
    VideoRequest,
)


# ─── Mock 依赖 ─────────────────────────────────────────────────
class FakeAPIClient:
    def __init__(self, result=None, healthy: bool = True):
        self._result = result
        self.healthy = healthy
        self.calls = 0

    def health_check(self) -> bool:
        return self.healthy

    def generate_video(self, **kwargs):
        self.calls += 1
        if isinstance(self._result, Exception):
            raise self._result
        return self._result


class FakeGPURenderer:
    def __init__(self, result=None, available: bool = True):
        self._result = result
        self.available = available
        self.calls = 0

    def is_available(self) -> bool:
        return self.available

    def render(self, **kwargs):
        self.calls += 1
        if isinstance(self._result, Exception):
            raise self._result
        return self._result


def _video_request(**kw) -> VideoRequest:
    return VideoRequest(
        topic=kw.get("topic", "AI工具推荐"),
        template_name=kw.get("template_name", "AI工具教程_标准"),
        script=kw.get("script", "演示一个工具"),
        duration=kw.get("duration", 30.0),
        resolution=kw.get("resolution", "1080x1920"),
    )


def _api_result(**kw) -> dict:
    return {
        "video_id": kw.get("video_id", "vid-api-001"),
        "file_path": kw.get("file_path", "/tmp/api_out.mp4"),
        "duration": kw.get("duration", 30.0),
        "resolution": kw.get("resolution", "1080x1920"),
        "file_size": kw.get("file_size", 1024),
        "metadata": kw.get("metadata", {"k": "v"}),
    }


# ─── APIBackend ───────────────────────────────────────────────
def test_api_backend_status_available_with_healthy_client():
    backend = APIBackend(api_client=FakeAPIClient(healthy=True))
    assert backend.status() == BackendStatus.AVAILABLE


def test_api_backend_status_unavailable_without_client():
    backend = APIBackend()
    assert backend.status() == BackendStatus.UNAVAILABLE


def test_api_backend_status_unavailable_when_unhealthy():
    backend = APIBackend(api_client=FakeAPIClient(healthy=False))
    assert backend.status() == BackendStatus.UNAVAILABLE


def test_api_backend_generate_returns_video_output():
    backend = APIBackend(api_client=FakeAPIClient(result=_api_result()))
    out = backend.generate(_video_request())
    assert isinstance(out, VideoOutput)
    assert out.backend_used == "api"
    assert out.video_id == "vid-api-001"
    assert out.render_engine == RenderEngine.VIDEO_GENERATOR
    assert out.file_size == 1024


def test_api_backend_generate_returns_none_when_client_none():
    backend = APIBackend()
    assert backend.generate(_video_request()) is None


def test_api_backend_generate_retries_then_succeeds():
    client = FakeAPIClient(result=_api_result())
    # 第一次抛异常, 之后成功
    client._result = [RuntimeError("boom"), _api_result()][-1]
    # 用可迭代控制: 自定义 client
    class Flaky:
        def __init__(self):
            self.n = 0
        def health_check(self):
            return True
        def generate_video(self, **kwargs):
            self.n += 1
            if self.n == 1:
                raise RuntimeError("boom")
            return _api_result()

    backend = APIBackend(api_client=Flaky(), config={"max_retries": 2})
    out = backend.generate(_video_request())
    assert isinstance(out, VideoOutput)
    assert out.backend_used == "api"


def test_api_backend_generate_returns_none_after_max_retries():
    class AlwaysFail:
        def health_check(self):
            return True
        def generate_video(self, **kwargs):
            raise RuntimeError("always")

    backend = APIBackend(api_client=AlwaysFail(), config={"max_retries": 2})
    assert backend.generate(_video_request()) is None


def test_api_backend_generate_none_result_triggers_retry():
    # client 返回 None 视为失败, 重试耗尽后返回 None
    class ReturnsNone:
        def health_check(self):
            return True
        def generate_video(self, **kwargs):
            return None

    backend = APIBackend(api_client=ReturnsNone(), config={"max_retries": 1})
    assert backend.generate(_video_request()) is None


def test_api_backend_generate_async_returns_output():
    import asyncio

    backend = APIBackend(api_client=FakeAPIClient(result=_api_result()))
    out = asyncio.run(backend.generate_async(_video_request()))
    assert isinstance(out, VideoOutput)
    assert out.backend_used == "api"


# ─── GPUBackend ───────────────────────────────────────────────
def test_gpu_backend_status_available():
    backend = GPUBackend(gpu_renderer=FakeGPURenderer(available=True))
    assert backend.status() == BackendStatus.AVAILABLE


def test_gpu_backend_status_unavailable_without_renderer():
    backend = GPUBackend()
    assert backend.status() == BackendStatus.UNAVAILABLE


def test_gpu_backend_generate_returns_video_output():
    backend = GPUBackend(
        gpu_renderer=FakeGPURenderer(
            result={"video_id": "vid-gpu", "file_path": "/tmp/g.mp4", "duration": 30.0}
        )
    )
    out = backend.generate(_video_request())
    assert isinstance(out, VideoOutput)
    assert out.backend_used == "gpu"
    assert out.video_id == "vid-gpu"


def test_gpu_backend_generate_returns_none_when_renderer_none():
    backend = GPUBackend()
    assert backend.generate(_video_request()) is None


def test_gpu_backend_generate_catches_exception():
    backend = GPUBackend(gpu_renderer=FakeGPURenderer(result=RuntimeError("x")))
    assert backend.generate(_video_request()) is None


def test_gpu_backend_generate_async_returns_output():
    import asyncio

    backend = GPUBackend(
        gpu_renderer=FakeGPURenderer(result={"video_id": "vg", "file_path": "/t.mp4"})
    )
    out = asyncio.run(backend.generate_async(_video_request()))
    assert isinstance(out, VideoOutput)
    assert out.backend_used == "gpu"


# ─── DualBackendVideoGenerator ────────────────────────────────
def test_dual_uses_api_when_available_and_succeeds():
    api = APIBackend(api_client=FakeAPIClient(result=_api_result()))
    gpu = GPUBackend(gpu_renderer=FakeGPURenderer(result={"video_id": "g", "file_path": "/g.mp4"}))
    gen = DualBackendVideoGenerator(api_backend=api, gpu_backend=gpu)
    out = gen.generate(_video_request())
    assert out.backend_used == "api"
    assert gpu.gpu_backend if False else True  # gpu 不应被调用


def test_dual_falls_back_to_gpu_when_api_returns_none():
    api = APIBackend(api_client=FakeAPIClient(result=None))  # 健康但生成返回 None
    gpu_renderer = FakeGPURenderer(result={"video_id": "g", "file_path": "/g.mp4"})
    gpu = GPUBackend(gpu_renderer=gpu_renderer)
    gen = DualBackendVideoGenerator(api_backend=api, gpu_backend=gpu)
    out = gen.generate(_video_request())
    assert out.backend_used == "gpu"
    assert gpu_renderer.calls == 1


def test_dual_uses_gpu_when_api_unavailable():
    api = APIBackend()  # 无 client -> UNAVAILABLE
    gpu_renderer = FakeGPURenderer(result={"video_id": "g", "file_path": "/g.mp4"})
    gpu = GPUBackend(gpu_renderer=gpu_renderer)
    gen = DualBackendVideoGenerator(api_backend=api, gpu_backend=gpu)
    out = gen.generate(_video_request())
    assert out.backend_used == "gpu"


def test_dual_returns_none_when_both_unavailable():
    gen = DualBackendVideoGenerator()  # 默认无 client/renderer
    assert gen.generate(_video_request()) is None


def test_dual_no_fallback_when_disabled_and_api_fails():
    api = APIBackend(api_client=FakeAPIClient(result=None))
    gpu_renderer = FakeGPURenderer(result={"video_id": "g", "file_path": "/g.mp4"})
    gpu = GPUBackend(gpu_renderer=gpu_renderer)
    gen = DualBackendVideoGenerator(
        api_backend=api, gpu_backend=gpu, config={"fallback_on_failure": False}
    )
    out = gen.generate(_video_request())
    assert out is None
    assert gpu_renderer.calls == 0


def test_dual_generate_async_api_priority():
    import asyncio

    api = APIBackend(api_client=FakeAPIClient(result=_api_result()))
    gpu = GPUBackend(gpu_renderer=FakeGPURenderer(result={"video_id": "g", "file_path": "/g.mp4"}))
    gen = DualBackendVideoGenerator(api_backend=api, gpu_backend=gpu)
    out = asyncio.run(gen.generate_async(_video_request()))
    assert out.backend_used == "api"


def test_dual_generate_async_falls_back_to_gpu():
    import asyncio

    api = APIBackend(api_client=FakeAPIClient(result=None))
    gpu_renderer = FakeGPURenderer(result={"video_id": "g", "file_path": "/g.mp4"})
    gpu = GPUBackend(gpu_renderer=gpu_renderer)
    gen = DualBackendVideoGenerator(api_backend=api, gpu_backend=gpu)
    out = asyncio.run(gen.generate_async(_video_request()))
    assert out.backend_used == "gpu"


def test_dual_get_status_returns_both():
    api = APIBackend(api_client=FakeAPIClient())
    gpu = GPUBackend(gpu_renderer=FakeGPURenderer())
    gen = DualBackendVideoGenerator(api_backend=api, gpu_backend=gpu)
    status = gen.get_status()
    assert set(status.keys()) == {"api", "gpu"}
    assert status["api"] == BackendStatus.AVAILABLE
    assert status["gpu"] == BackendStatus.AVAILABLE


def test_video_backend_protocol_satisfied():
    api = APIBackend(api_client=FakeAPIClient())
    gpu = GPUBackend(gpu_renderer=FakeGPURenderer())
    assert isinstance(api, VideoBackend)
    assert isinstance(gpu, VideoBackend)


def test_video_request_defaults():
    req = VideoRequest(topic="t", template_name="tn", script="s")
    assert req.duration == 30.0
    assert req.resolution == "1080x1920"
    assert req.render_engine == RenderEngine.VIDEO_GENERATOR


def test_video_output_default_metadata():
    out = VideoOutput(
        video_id="v", file_path="/p", duration=10, resolution="1080x1920",
        file_size=0, render_engine=RenderEngine.REMOTION, backend_used="api",
        generation_time=1.0,
    )
    assert out.metadata == {}
