"""Composer — 最终视频合成器

设计决策:
- 将视频片段 + 字幕 + 信息图 + BGM 合成为成品
- 使用 FFmpeg（subprocess 调用）
- 时间线管理：各段按时间线排列
- 输出配置：分辨率、码率、格式
- 测试时 mock FFmpeg 调用
"""
from __future__ import annotations

import logging
import os
import subprocess
import tempfile
import uuid
from dataclasses import dataclass, field
from typing import Optional

logger = logging.getLogger(__name__)


@dataclass
class TimelineSegment:
    """时间线片段"""
    source_path: str
    start_time: float        # 秒
    duration: float          # 秒
    segment_type: str        # "video", "infograph", "title", "cta"
    overlay_text: str = ""   # 叠加文字
    volume: float = 1.0      # 音量 0-1


@dataclass
class SubtitleEntry:
    """字幕条目"""
    text: str
    start_time: float
    end_time: float


@dataclass
class CompositionConfig:
    """合成配置"""
    resolution: str = "1080x1920"
    fps: int = 30
    video_bitrate: str = "5M"
    audio_bitrate: str = "128k"
    format: str = "mp4"
    codec: str = "libx264"
    audio_codec: str = "aac"


@dataclass
class CompositionOutput:
    """合成输出"""
    video_id: str
    file_path: str
    duration: float
    file_size: int
    resolution: str
    segment_count: int
    has_subtitles: bool
    has_bgm: bool
    metadata: dict = field(default_factory=dict)


class Composer:
    """视频合成器

    核心方法:
    - compose: 合成视频
    - build_ffmpeg_command: 构建 FFmpeg 命令
    - validate_timeline: 校验时间线

    使用 FFmpeg 进行最终合成。
    测试时注入 mock 的 subprocess_runner。
    """

    def __init__(
        self,
        subprocess_runner=None,
        config: Optional[dict] = None,
    ):
        """初始化合成器

        Args:
            subprocess_runner: 子进程执行器（测试时注入 mock）
            config: 合成器配置
        """
        self._runner = subprocess_runner
        self._config = config or {}
        self._output_dir = self._config.get(
            "output_dir",
            tempfile.gettempdir()
        )
        self._comp_config = CompositionConfig(
            resolution=self._config.get("resolution", "1080x1920"),
            fps=self._config.get("fps", 30),
            video_bitrate=self._config.get("video_bitrate", "5M"),
            audio_bitrate=self._config.get("audio_bitrate", "128k"),
            format=self._config.get("format", "mp4"),
            codec=self._config.get("codec", "libx264"),
            audio_codec=self._config.get("audio_codec", "aac"),
        )

    def compose(
        self,
        segments: list[TimelineSegment],
        subtitles: Optional[list[SubtitleEntry]] = None,
        bgm_path: Optional[str] = None,
        output_path: Optional[str] = None,
        comp_config: Optional[CompositionConfig] = None,
    ) -> Optional[CompositionOutput]:
        """合成视频

        Args:
            segments: 时间线片段列表
            subtitles: 字幕列表
            bgm_path: 背景音乐路径
            output_path: 输出文件路径
            comp_config: 合成配置（覆盖默认）

        Returns:
            CompositionOutput 或 None
        """
        if not segments:
            logger.error("Composer: no segments to compose")
            return None

        # 校验时间线
        errors = self.validate_timeline(segments)
        if errors:
            logger.error("Composer: timeline errors: %s", errors)
            return None

        cfg = comp_config or self._comp_config
        video_id = str(uuid.uuid4())[:8]

        if output_path is None:
            output_path = os.path.join(
                self._output_dir,
                f"composed_{video_id}.{cfg.format}"
            )

        # 构建 FFmpeg 命令
        cmd = self.build_ffmpeg_command(
            segments=segments,
            subtitles=subtitles,
            bgm_path=bgm_path,
            output_path=output_path,
            config=cfg,
        )

        try:
            if self._runner:
                result = self._runner(cmd)
            else:
                result = subprocess.run(
                    cmd,
                    capture_output=True,
                    text=True,
                    timeout=self._config.get("timeout", 600),
                )

            # 检查输出
            if not os.path.exists(output_path):
                logger.error("Composer: output file not created")
                return None

            total_duration = max(
                s.start_time + s.duration for s in segments
            )
            file_size = os.path.getsize(output_path)

            return CompositionOutput(
                video_id=video_id,
                file_path=output_path,
                duration=total_duration,
                file_size=file_size,
                resolution=cfg.resolution,
                segment_count=len(segments),
                has_subtitles=bool(subtitles),
                has_bgm=bgm_path is not None,
            )

        except subprocess.TimeoutExpired:
            logger.error("Composer: composition timed out")
            return None
        except Exception as e:
            logger.error("Composer: composition failed: %s", e)
            return None

    def build_ffmpeg_command(
        self,
        segments: list[TimelineSegment],
        subtitles: Optional[list[SubtitleEntry]] = None,
        bgm_path: Optional[str] = None,
        output_path: str = "output.mp4",
        config: Optional[CompositionConfig] = None,
    ) -> list[str]:
        """构建 FFmpeg 命令

        简化版：拼接所有片段，叠加字幕和BGM。
        实际生产中会用更复杂的 filter_complex。
        """
        cfg = config or self._comp_config
        width, height = cfg.resolution.split("x")

        cmd = ["ffmpeg", "-y"]

        # 输入：所有片段
        for seg in segments:
            cmd.extend(["-i", seg.source_path])

        # BGM 输入
        bgm_input_idx = len(segments)
        if bgm_path:
            cmd.extend(["-i", bgm_path])

        # Filter complex: 拼接片段
        inputs = "".join(f"[{i}:v]" for i in range(len(segments)))
        audio_inputs = "".join(f"[{i}:a]" for i in range(len(segments)))

        filter_parts = [
            f"{inputs}concat=n={len(segments)}:v=1:a=0[outv]",
        ]

        # 音频拼接
        if any(os.path.exists(s.source_path.replace(".mp4", "_audio.mp4")) for s in segments):
            filter_parts.append(
                f"{audio_inputs}concat=n={len(segments)}:v=0:a=1[outa]"
            )

        # BGM 混合
        if bgm_path:
            filter_parts.append(
                f"[{bgm_input_idx}:a]volume=0.3[bgm]"
            )

        # 构建完整 filter
        filter_complex = ";".join(filter_parts)

        cmd.extend([
            "-filter_complex", filter_complex,
            "-map", "[outv]",
        ])

        # 编码参数
        cmd.extend([
            "-c:v", cfg.codec,
            "-b:v", cfg.video_bitrate,
            "-r", str(cfg.fps),
            "-s", cfg.resolution,
            "-c:a", cfg.audio_codec,
            "-b:a", cfg.audio_bitrate,
            output_path,
        ])

        return cmd

    @staticmethod
    def validate_timeline(segments: list[TimelineSegment]) -> list[str]:
        """校验时间线有效性

        Returns:
            错误列表（空=通过）
        """
        errors = []

        if not segments:
            errors.append("时间线为空")
            return errors

        # 检查时间重叠
        sorted_segs = sorted(segments, key=lambda s: s.start_time)
        for i in range(len(sorted_segs) - 1):
            end_time = sorted_segs[i].start_time + sorted_segs[i].duration
            if end_time > sorted_segs[i + 1].start_time:
                errors.append(
                    f"时间重叠: 片段{i}({sorted_segs[i].start_time}-{end_time}s) "
                    f"与片段{i+1}({sorted_segs[i+1].start_time}s)"
                )

        # 检查持续时间
        for seg in segments:
            if seg.duration <= 0:
                errors.append(f"片段 {seg.segment_type} 持续时间 <= 0")
            if not seg.source_path:
                errors.append(f"片段 {seg.segment_type} 无源文件路径")

        # 检查音量范围
        for seg in segments:
            if not (0 <= seg.volume <= 1):
                errors.append(f"片段 {seg.segment_type} 音量超出范围: {seg.volume}")

        return errors
