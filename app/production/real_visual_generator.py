"""真实画面生成后端 — v6.1 切换到 YunwuVideoClient

为每个分镜调用 YunwuVideoClient 生成视频片段，支持 model 参数选择模型。
"""
from __future__ import annotations

import logging
import os
import tempfile
import urllib.request
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)


class VisualGenError(Exception):
    """画面生成失败"""


class RealVisualGenerator:
    """真实画面生成器（v5 Audio-Driven 路径，逐分镜生成视频）

    用法:
        from app.production.yunwu_video_client import YunwuVideoClient
        client = YunwuVideoClient(api_key="sk-xxx")
        gen = RealVisualGenerator(client, default_model="kling")
        clips = gen.generate(storyboard, model="kling")
    """

    def __init__(
        self,
        video_client,                  # YunwuVideoClient or DoubaoVideoClient (compat)
        output_dir: str = "",
        proxy_url: str = "",
        default_model: str = "kling",
    ):
        self.client = video_client
        self.output_dir = output_dir or os.path.join(tempfile.gettempdir(), "breaker_visuals")
        self.proxy_url = proxy_url
        self.default_model = default_model
        os.makedirs(self.output_dir, exist_ok=True)

    def generate(self, storyboard: dict, model: str = "") -> list:
        """为每个分镜生成视频片段

        Args:
            storyboard: 分镜数据，含 scenes 列表
            model: 视频模型 provider 名（"kling"/"doubao"/"seedance"/...）

        Returns:
            Clip 列表，visual_url 指向真实本地 .mp4 文件
        """
        from app.production.video_project import Clip

        model = model or self.default_model
        clips = []
        scenes = storyboard.get("scenes", [])

        for scene in scenes:
            scene_id = scene["id"]
            prompt = scene.get("visual_prompt", scene.get("dialogue", ""))
            duration_sec = scene.get("duration_sec", 5.0)

            # 大部分 T2V 只支持 5s/10s
            api_duration: int = 5 if duration_sec <= 7 else 10

            logger.info("Generating visual for scene %s model=%s (prompt: %.50s...)",
                        scene_id, model, prompt)

            # 兼容两种客户端接口
            if hasattr(self.client, "generate_video"):
                result = self.client.generate_video(
                    prompt=prompt, resolution="720p", aspect_ratio="9:16",
                    fps=16, duration=api_duration,
                )
            elif hasattr(self.client, "generate"):
                result = self.client.generate(
                    prompt=prompt, model=model, resolution="720p",
                    aspect_ratio="9:16", fps=16, duration=api_duration,
                )
            else:
                raise VisualGenError(
                    f"Video client {type(self.client).__name__} lacks generate/generate_video method"
                )

            if not result.success:
                raise VisualGenError(
                    f"Scene {scene_id} video generation failed: {result.error}"
                )

            # 下载视频到本地
            local_path = os.path.join(self.output_dir, f"scene_{scene_id}.mp4")
            self._download_file(result.video_url, local_path)

            clip = Clip(
                scene_id=scene_id,
                visual_url=local_path,
                visual_prompt=prompt,
                duration_sec=duration_sec,
                start_sec=scene.get("audio_start", 0.0),
                end_sec=scene.get("audio_start", 0.0) + duration_sec,
            )
            clips.append(clip)

            logger.info("Scene %s visual generated: %s (%.1fs)",
                        scene_id, local_path, duration_sec)

        return clips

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
            raise VisualGenError(f"Failed to download {url}: {e}")

        if not os.path.exists(local_path) or os.path.getsize(local_path) == 0:
            raise VisualGenError(f"Downloaded file is empty: {local_path}")