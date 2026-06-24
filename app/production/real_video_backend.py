"""RealVideoBackend — 实现 ProduceAgent VideoBackend 协议，真实生成视频

v6.1: 切换到 YunwuVideoClient（统一多模型客户端），支持 model 参数选择。
"""
from __future__ import annotations

import logging
import os
import tempfile
import uuid
import urllib.request
from dataclasses import dataclass, field
from typing import Any, Optional

logger = logging.getLogger(__name__)


@dataclass
class VideoResult:
    """视频生成结果"""
    success: bool
    output_path: str = ""
    duration: float = 0.0
    metadata: dict = field(default_factory=dict)
    template_used: str = ""
    render_engine: str = ""
    model_used: str = ""
    error: str = ""


class RealVideoBackend:
    """真实视频生成后端（v3 SOP 路径，一键整段视频）

    实现 ProduceAgent VideoBackend 协议：generate(params: dict) -> VideoResult

    用法:
        from app.production.yunwu_video_client import YunwuVideoClient
        client = YunwuVideoClient(api_key="sk-xxx")
        backend = RealVideoBackend(client, default_model="kling")
        result = backend.generate({"topic_id": "t1", "script": "开场...", "model": "kling"})
    """

    def __init__(
        self,
        video_client,                  # YunwuVideoClient or compatible
        output_dir: str = "",
        proxy_url: str = "",
        default_model: str = "kling",
    ):
        self.client = video_client
        self.output_dir = output_dir or os.path.join(tempfile.gettempdir(), "breaker_videos")
        self.proxy_url = proxy_url
        self.default_model = default_model
        os.makedirs(self.output_dir, exist_ok=True)

    def generate(self, params: dict) -> VideoResult:
        """根据选题参数生成完整视频

        Args:
            params: ProduceAgent 传入的生成参数字典
                - topic_id, keyword: 选题信息
                - template: 模板名称
                - script: 完整脚本文本
                - target_duration: 目标时长（秒）
                - render_engine: 渲染引擎名称
                - model: 视频模型 provider 名（"kling"/"doubao"/"seedance"/"sora"/...）
                - scene_graph: Optional[SceneGraph]
        """
        topic_id = params.get("topic_id", str(uuid.uuid4().hex[:8]))
        keyword = params.get("keyword", "")
        template = params.get("template", "unknown")
        script = params.get("script", keyword)
        target_duration = params.get("target_duration", 25)
        render_engine = params.get("render_engine", "")
        model = params.get("model", self.default_model)

        # 构建 prompt
        script_preview = script[:500].replace("\n", " ")
        prompt = (
            f"短视频，{keyword}，{template}模板。"
            f"{script_preview}"
        )

        # 模型时长限制：大部分 T2V 只支持 5s 或 10s
        api_duration = 5 if target_duration <= 10 else 10

        logger.info(
            "RealVideoBackend: generating video for topic=%s model=%s "
            "template=%s duration=%ds prompt_len=%d",
            topic_id, model, template, api_duration, len(prompt),
        )

        # 调用 YunwuVideoClient（兼容旧 DoubaoVideoClient 的 generate_video 方法）
        if hasattr(self.client, "generate_video"):
            # DoubaoVideoClient interface
            result = self.client.generate_video(
                prompt=prompt, resolution="720p", aspect_ratio="9:16",
                fps=16, duration=api_duration,
            )
        elif hasattr(self.client, "generate"):
            # YunwuVideoClient interface
            from app.production.yunwu_video_client import VideoGenResult
            result = self.client.generate(
                prompt=prompt, model=model, resolution="720p",
                aspect_ratio="9:16", fps=16, duration=api_duration,
            )
        else:
            return VideoResult(
                success=False,
                error=f"Video client {type(self.client).__name__} lacks generate/generate_video method",
            )

        if not result.success:
            return VideoResult(
                success=False,
                error=f"Video generation failed: {result.error}",
                template_used=template,
                render_engine=render_engine,
            )

        # 下载视频到本地
        video_id = uuid.uuid4().hex[:8]
        output_path = os.path.join(self.output_dir, f"video_{topic_id}_{video_id}.mp4")

        try:
            self._download_file(result.video_url, output_path)
        except Exception as e:
            return VideoResult(
                success=False,
                error=f"Video download failed: {e}",
                template_used=template,
                render_engine=render_engine,
            )

        file_size = os.path.getsize(output_path)
        logger.info(
            "RealVideoBackend: video saved to %s (%.1f MB)",
            output_path, file_size / (1024 * 1024),
        )

        return VideoResult(
            success=True,
            output_path=output_path,
            duration=float(api_duration),
            metadata={
                "fps": 16, "resolution": "720p", "format": "mp4",
                "file_size": file_size,
                "video_url": result.video_url,
                "task_id": getattr(result, "task_id", ""),
            },
            template_used=template,
            render_engine=render_engine,
            model_used=getattr(result, "model_used", model),
        )

    def _download_file(self, url: str, local_path: str) -> None:
        """下载远程文件到本地"""
        handler_args = {}
        if self.proxy_url:
            proxy_handler = urllib.request.ProxyHandler({
                "http": self.proxy_url,
                "https": self.proxy_url,
            })
            handler_args["handlers"] = [proxy_handler]

        opener = urllib.request.build_opener(**handler_args)

        try:
            with opener.open(url, timeout=120) as resp:
                with open(local_path, "wb") as f:
                    while True:
                        chunk = resp.read(8192)
                        if not chunk:
                            break
                        f.write(chunk)
        except Exception as e:
            raise Exception(f"Failed to download {url}: {e}")

        if not os.path.exists(local_path) or os.path.getsize(local_path) == 0:
            raise Exception(f"Downloaded file is empty: {local_path}")


def build_real_video_backend(config: dict, proxy_url: str = "",
                             default_model: str = "kling") -> RealVideoBackend:
    """从配置构造 RealVideoBackend

    config = api_keys.yaml → video_generation 段。
    后端模式由 config["backend"] 决定:
      - "generic"（默认）：厂家直连，GenericOpenAIVideoClient
      - "yunwu"：yunwu.ai 代理，YunwuVideoClient
    """
    backend_mode = config.get("backend", "generic")
    if backend_mode == "yunwu":
        from app.production.yunwu_video_client import build_yunwu_client
        client = build_yunwu_client(config, proxy_url=proxy_url)
    else:
        from app.production.generic_video_client import build_generic_video_client
        client = build_generic_video_client(config, proxy_url=proxy_url)

    return RealVideoBackend(
        video_client=client,
        output_dir=config.get("output_dir", ""),
        proxy_url=proxy_url,
        default_model=config.get("default_model", default_model),
    )