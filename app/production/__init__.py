"""Production 子包 — 视频/图文生产模块

v6.1:
- YunwuVideoClient — 统一云 API（7 模型代理）
- ViMaxAdapter      — 本地 GPU 渲染接口（ComfyUI 桥接，待实现）
- VideoGenerator    — 双后端（API / GPU）
- TemplateEngine    — 6 画面模板 + 3 信息图模板
- InfoVideoRenderer — Remotion 信息图渲染
"""
from app.production.video_generator import (
    DualBackendVideoGenerator, APIBackend, GPUBackend,
    VideoOutput, VideoRequest, VideoBackend,
    RenderEngine, BackendStatus,
)
from app.production.template_engine import (
    TemplateEngine, TemplateDefinition, TemplateMatch, TemplateType,
)
from app.production.info_renderer.renderer import (
    RemotionRenderer, InfoGraphDataBuilder, RemotionOutput,
)
from app.production.composer import (
    Composer, TimelineSegment, SubtitleEntry,
    CompositionConfig, CompositionOutput,
)
# v6.1: 统一云 API 客户端
from app.production.yunwu_video_client import (
    YunwuVideoClient, VideoGenResult, VideoGenConfigError, VideoGenError,
    ModelConfig, build_yunwu_client,
)
# v6.1: 本地渲染接口（保留接口壳）
from app.production.vimax_adapter import (
    ViMaxAdapter, ViMaxTask, ViMaxResult, ViMaxTaskStatus,
    ViMaxTransport, FakeViMaxTransport,
)

__all__ = [
    # Cloud API
    "YunwuVideoClient", "VideoGenResult", "VideoGenConfigError", "VideoGenError",
    "ModelConfig", "build_yunwu_client",
    # Dual backend
    "DualBackendVideoGenerator", "APIBackend", "GPUBackend",
    "VideoOutput", "VideoRequest", "VideoBackend",
    "RenderEngine", "BackendStatus",
    # Templates
    "TemplateEngine", "TemplateDefinition", "TemplateMatch", "TemplateType",
    # Rendering
    "RemotionRenderer", "InfoGraphDataBuilder", "RemotionOutput",
    # Composition
    "Composer", "TimelineSegment", "SubtitleEntry",
    "CompositionConfig", "CompositionOutput",
    # Local GPU
    "ViMaxAdapter", "ViMaxTask", "ViMaxResult", "ViMaxTaskStatus",
    "ViMaxTransport", "FakeViMaxTransport",
]
