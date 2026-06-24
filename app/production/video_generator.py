"""视频生成后端协议 + 双后端调度器

设计决策:
- VideoBackend 协议统一 API 和 GPU 两种后端
- DualBackendVideoGenerator 先试 API，失败/超时降级 GPU
- 所有后端返回 VideoOutput 统一格式
- 测试时注入 MockBackend
"""
from __future__ import annotations

import logging
import time
import uuid
from dataclasses import dataclass, field
from enum import Enum
from typing import Optional, Protocol, runtime_checkable

logger = logging.getLogger(__name__)


class RenderEngine(str, Enum):
    """渲染引擎类型"""
    VIDEO_GENERATOR = "video_generator"
    REMOTION = "remotion"
    HYBRID = "hybrid"


class BackendStatus(str, Enum):
    """后端状态"""
    AVAILABLE = "available"
    DEGRADED = "degraded"
    UNAVAILABLE = "unavailable"


@dataclass
class VideoOutput:
    """视频生成输出"""
    video_id: str
    file_path: str
    duration: float               # 秒
    resolution: str               # 如 "1080x1920"
    file_size: int                # 字节
    render_engine: RenderEngine
    backend_used: str             # "api" 或 "gpu"
    generation_time: float        # 生成耗时（秒）
    metadata: dict = field(default_factory=dict)


@dataclass
class VideoRequest:
    """视频生成请求"""
    topic: str
    template_name: str
    script: str
    duration: float = 30.0
    resolution: str = "1080x1920"
    render_engine: RenderEngine = RenderEngine.VIDEO_GENERATOR
    metadata: dict = field(default_factory=dict)
    # Remotion 专用
    remotion_data: Optional[dict] = None
    # 画面模板段
    segments: Optional[list[dict]] = None


@runtime_checkable
class VideoBackend(Protocol):
    """视频生成后端协议"""

    backend_name: str

    def status(self) -> BackendStatus:
        """查询后端状态"""
        ...

    def generate(self, request: VideoRequest) -> Optional[VideoOutput]:
        """同步生成视频"""
        ...

    async def generate_async(self, request: VideoRequest) -> Optional[VideoOutput]:
        """异步生成视频"""
        ...


class APIBackend:
    """API 后端 — 调用云端视频生成 API

    优先使用，速度快但依赖网络。
    测试时注入 mock_api_client。
    """

    backend_name: str = "api"

    def __init__(self, api_client=None, config: Optional[dict] = None):
        self._client = api_client
        self._config = config or {}
        self._timeout = self._config.get("timeout", 120)
        self._max_retries = self._config.get("max_retries", 2)

    def status(self) -> BackendStatus:
        """查询 API 后端状态"""
        if self._client is None:
            return BackendStatus.UNAVAILABLE
        try:
            if hasattr(self._client, "health_check"):
                healthy = self._client.health_check()
                return BackendStatus.AVAILABLE if healthy else BackendStatus.UNAVAILABLE
        except Exception as e:
            logger.warning("Video client health check failed: %s", e)
            return BackendStatus.UNAVAILABLE
        return BackendStatus.AVAILABLE

    def generate(self, request: VideoRequest) -> Optional[VideoOutput]:
        """通过 API 生成视频"""
        if self._client is None:
            logger.warning("APIBackend: no client configured")
            return None

        for attempt in range(self._max_retries + 1):
            try:
                start = time.time()
                result = self._client.generate_video(
                    topic=request.topic,
                    template=request.template_name,
                    script=request.script,
                    duration=request.duration,
                    resolution=request.resolution,
                    metadata=request.metadata,
                )

                if result is None:
                    logger.warning("APIBackend: attempt %d returned None", attempt + 1)
                    continue

                gen_time = time.time() - start
                return VideoOutput(
                    video_id=result.get("video_id", str(uuid.uuid4())),
                    file_path=result.get("file_path", ""),
                    duration=result.get("duration", request.duration),
                    resolution=result.get("resolution", request.resolution),
                    file_size=result.get("file_size", 0),
                    render_engine=request.render_engine,
                    backend_used=self.backend_name,
                    generation_time=gen_time,
                    metadata=result.get("metadata", {}),
                )

            except Exception as e:
                logger.error("APIBackend: attempt %d failed: %s", attempt + 1, e)
                if attempt == self._max_retries:
                    return None

        return None

    async def generate_async(self, request: VideoRequest) -> Optional[VideoOutput]:
        """异步生成视频"""
        # 默认实现：在线程池里跑同步方法
        import asyncio
        loop = asyncio.get_event_loop()
        return await loop.run_in_executor(None, self.generate, request)


class GPUBackend:
    """GPU 本地后端 — 本地渲染降级方案

    API 不可用时使用，速度较慢但不依赖网络。
    测试时注入 mock_gpu_renderer。
    """

    backend_name: str = "gpu"

    def __init__(self, gpu_renderer=None, config: Optional[dict] = None):
        self._renderer = gpu_renderer
        self._config = config or {}

    def status(self) -> BackendStatus:
        """查询 GPU 后端状态"""
        if self._renderer is None:
            return BackendStatus.UNAVAILABLE
        try:
            if hasattr(self._renderer, "is_available"):
                return BackendStatus.AVAILABLE if self._renderer.is_available() else BackendStatus.UNAVAILABLE
        except Exception as e:
            logger.warning("Video client health check failed: %s", e)
            return BackendStatus.UNAVAILABLE
        return BackendStatus.AVAILABLE

    def generate(self, request: VideoRequest) -> Optional[VideoOutput]:
        """通过 GPU 本地渲染生成视频"""
        if self._renderer is None:
            logger.warning("GPUBackend: no renderer configured")
            return None

        try:
            start = time.time()
            result = self._renderer.render(
                topic=request.topic,
                template=request.template_name,
                script=request.script,
                duration=request.duration,
                resolution=request.resolution,
            )

            if result is None:
                return None

            gen_time = time.time() - start
            return VideoOutput(
                video_id=result.get("video_id", str(uuid.uuid4())),
                file_path=result.get("file_path", ""),
                duration=result.get("duration", request.duration),
                resolution=result.get("resolution", request.resolution),
                file_size=result.get("file_size", 0),
                render_engine=request.render_engine,
                backend_used=self.backend_name,
                generation_time=gen_time,
                metadata=result.get("metadata", {}),
            )

        except Exception as e:
            logger.error("GPUBackend: generation failed: %s", e)
            return None

    async def generate_async(self, request: VideoRequest) -> Optional[VideoOutput]:
        """异步生成视频"""
        import asyncio
        loop = asyncio.get_event_loop()
        return await loop.run_in_executor(None, self.generate, request)


class DualBackendVideoGenerator:
    """双后端视频生成器

    调度逻辑:
    1. 检查 API 后端状态
    2. API 可用 → 优先使用 API 生成
    3. API 生成失败/不可用 → 降级到 GPU
    4. GPU 也不可用 → 返回 None
    """

    def __init__(
        self,
        api_backend: Optional[APIBackend] = None,
        gpu_backend: Optional[GPUBackend] = None,
        config: Optional[dict] = None,
    ):
        self._api = api_backend or APIBackend()
        self._gpu = gpu_backend or GPUBackend()
        self._config = config or {}
        self._fallback_on_failure = self._config.get("fallback_on_failure", True)
        self._fallback_on_timeout = self._config.get("fallback_on_timeout", True)
        self._timeout = self._config.get("timeout", 120)

    @property
    def api_backend(self) -> APIBackend:
        return self._api

    @property
    def gpu_backend(self) -> GPUBackend:
        return self._gpu

    def generate(self, request: VideoRequest) -> Optional[VideoOutput]:
        """双后端生成视频（API 优先 + GPU 降级）"""
        # 先尝试 API
        api_status = self._api.status()
        if api_status == BackendStatus.AVAILABLE:
            logger.info("Trying API backend for topic: %s", request.topic)
            result = self._api.generate(request)
            if result is not None:
                return result

            if not self._fallback_on_failure:
                logger.error("API backend failed and fallback disabled")
                return None

        # 降级到 GPU
        gpu_status = self._gpu.status()
        if gpu_status == BackendStatus.AVAILABLE:
            logger.info("Falling back to GPU backend for topic: %s", request.topic)
            return self._gpu.generate(request)

        logger.error("Both backends unavailable for topic: %s", request.topic)
        return None

    async def generate_async(self, request: VideoRequest) -> Optional[VideoOutput]:
        """异步双后端生成"""
        # 先尝试 API
        api_status = self._api.status()
        if api_status == BackendStatus.AVAILABLE:
            result = await self._api.generate_async(request)
            if result is not None:
                return result

            if not self._fallback_on_failure:
                return None

        # 降级到 GPU
        gpu_status = self._gpu.status()
        if gpu_status == BackendStatus.AVAILABLE:
            return await self._gpu.generate_async(request)

        return None

    def get_status(self) -> dict[str, BackendStatus]:
        """查询双后端状态"""
        return {
            "api": self._api.status(),
            "gpu": self._gpu.status(),
        }
