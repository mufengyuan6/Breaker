"""真实音画合成后端 — FFmpeg 合成音频+视频片段为成品

替代 ProduceAgent._composite_audio_driven 中的 Mock（直接 return True）。

设计决策:
- 使用 FFmpeg 将 TTS 音频 + 视频片段合成为成品
- 输出真实 .mp4 文件
- fail-closed: FFmpeg 不可用或合成失败抛异常
"""
from __future__ import annotations

import logging
import os
import subprocess
import tempfile
import uuid
from typing import Optional

from app.production.video_project import AudioSegment, Clip

logger = logging.getLogger(__name__)


class CompositeError(Exception):
    """合成失败"""


class RealComposer:
    """真实音画合成器

    用法:
        composer = RealComposer()
        output_path = composer.compose(clips, audio_segments)
    """

    def __init__(
        self,
        output_dir: str = "",
        ffmpeg_path: str = "ffmpeg",
        timeout: int = 600,
    ):
        self.output_dir = output_dir or os.path.join(tempfile.gettempdir(), "breaker_output")
        self.ffmpeg_path = ffmpeg_path
        self.timeout = timeout
        os.makedirs(self.output_dir, exist_ok=True)

    def compose(
        self,
        clips: list[Clip],
        audio_segments: list[AudioSegment],
        output_path: Optional[str] = None,
    ) -> str:
        """合成音视频为成品

        Args:
            clips: 视频片段列表（visual_url 指向本地 .mp4）
            audio_segments: 音频片段列表（audio_url 指向本地 .mp3）
            output_path: 输出路径（可选）

        Returns:
            成品视频文件路径

        Raises:
            CompositeError: 合成失败
        """
        if not clips:
            raise CompositeError("No clips to compose")

        if output_path is None:
            video_id = uuid.uuid4().hex[:8]
            output_path = os.path.join(self.output_dir, f"final_{video_id}.mp4")

        # 策略：逐片段合并音频+视频，最后 concat
        merged_segments: list[str] = []

        for i, clip in enumerate(clips):
            # 找对应的音频段
            audio_seg = None
            for seg in audio_segments:
                if seg.scene_id == clip.scene_id:
                    audio_seg = seg
                    break

            visual_path = clip.visual_url
            if not os.path.exists(visual_path):
                raise CompositeError(f"Visual file not found: {visual_path}")

            # 合并单段音视频
            seg_output = os.path.join(self.output_dir, f"seg_{i:03d}.mp4")

            if audio_seg and os.path.exists(audio_seg.audio_url):
                # 有音频：替换视频音轨
                cmd = [
                    self.ffmpeg_path, "-y",
                    "-i", visual_path,
                    "-i", audio_seg.audio_url,
                    "-c:v", "copy",
                    "-c:a", "aac",
                    "-b:a", "128k",
                    "-map", "0:v:0",
                    "-map", "1:a:0",
                    "-shortest",
                    seg_output,
                ]
            else:
                # 无音频：直接复制视频
                cmd = [
                    self.ffmpeg_path, "-y",
                    "-i", visual_path,
                    "-c", "copy",
                    seg_output,
                ]

            self._run_ffmpeg(cmd)
            merged_segments.append(seg_output)

        # 如果只有一段，直接作为输出
        if len(merged_segments) == 1:
            import shutil
            shutil.copy2(merged_segments[0], output_path)
            return output_path

        # 多段 concat
        concat_file = os.path.join(self.output_dir, f"concat_{uuid.uuid4().hex[:6]}.txt")
        try:
            with open(concat_file, "w", encoding="utf-8") as f:
                for seg_path in merged_segments:
                    # FFmpeg concat demuxer 要求路径用 / 或转义
                    safe_path = seg_path.replace("\\", "/")
                    f.write(f"file '{safe_path}'\n")

            cmd = [
                self.ffmpeg_path, "-y",
                "-f", "concat",
                "-safe", "0",
                "-i", concat_file,
                "-c", "copy",
                output_path,
            ]
            self._run_ffmpeg(cmd)
        finally:
            if os.path.exists(concat_file):
                os.remove(concat_file)

        if not os.path.exists(output_path):
            raise CompositeError(f"Output file not created: {output_path}")

        file_size = os.path.getsize(output_path)
        logger.info(
            "Composition complete: %s (%.1f MB, %d segments)",
            output_path, file_size / (1024 * 1024), len(merged_segments),
        )

        return output_path

    def _run_ffmpeg(self, cmd: list[str]) -> None:
        """执行 FFmpeg 命令"""
        try:
            result = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=self.timeout,
            )
            if result.returncode != 0:
                raise CompositeError(
                    f"FFmpeg failed (code {result.returncode}): "
                    f"{result.stderr[:500]}"
                )
        except subprocess.TimeoutExpired:
            raise CompositeError(f"FFmpeg timed out after {self.timeout}s")
        except FileNotFoundError:
            raise CompositeError(
                f"FFmpeg not found at '{self.ffmpeg_path}'. "
                f"Please install FFmpeg and ensure it's in PATH."
            )


def build_real_composer(config: dict) -> RealComposer:
    """从配置构造 RealComposer

    config 示例:
        output_dir: "/tmp/breaker_output"  # 可选
        ffmpeg_path: "ffmpeg"              # 可选
        timeout: 600                        # 可选
    """
    return RealComposer(
        output_dir=config.get("output_dir", ""),
        ffmpeg_path=config.get("ffmpeg_path", "ffmpeg"),
        timeout=int(config.get("timeout", 600)),
    )
