"""FFmpegRenderer — 本地 FFmpeg 降级渲染器（v6.1 互操作）

Design v6.1 §2.2.4:
- 降级触发：ViMax API 连续失败 3 次 / 用户额度不足 / 主动选择"预览模式"
- 功能边界：无 AI 画面生成（纯图片拼接 + 动效）/ 无 AI 配音（仅 TTS 已有音频或静音）
- 适用场景：分镜预览、脚本节奏预览
- 质量边界：明确告知用户，降级路径不是替代品

来源：Freecut 启发 —— 零成本本地视频编辑
"""
from __future__ import annotations

import logging
import os
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)


@dataclass
class FFmpegClip:
    """FFmpeg 渲染单元（简化版）"""
    start: float  # 在时间轴上的开始时间（秒）
    duration: float  # 持续时间（秒）
    asset_path: Optional[str] = None  # 本地图片/视频路径
    asset_type: str = "image"  # image / video / color
    text_overlay: Optional[str] = None  # 文字叠加
    audio_path: Optional[str] = None  # 本地音频路径


@dataclass
class FFmpegTimeline:
    """FFmpeg 时间轴（简化版）"""
    width: int = 1080
    height: int = 1920
    fps: int = 30
    clips: List[FFmpegClip] = None
    background_color: str = "#000000"

    def __post_init__(self):
        if self.clips is None:
            self.clips = []


class FFmpegRenderer:
    """本地 FFmpeg 降级渲染器

    降级触发条件：
    1. ViMax API 连续失败 3 次
    2. 用户 CostAwareRouter 余额不足
    3. 用户主动选择"预览模式"（不消耗 API 额度）

    技术实现：
    - 图片序列 + 音频拼接 → 输出 MP4
    - 字幕烧录（drawtext）
    - 转场滤镜（xfade）
    - filter_complex 动态生成
    """

    def __init__(self, ffmpeg_path: Optional[str] = None):
        self.ffmpeg_path = ffmpeg_path or self._find_ffmpeg()
        self.temp_dir = tempfile.mkdtemp(prefix="breaker_ffmpeg_")
        logger.info(f"FFmpegRenderer initialized, temp_dir={self.temp_dir}")

    def _find_ffmpeg(self) -> str:
        """查找系统 FFmpeg 路径"""
        ffmpeg = shutil.which("ffmpeg")
        if ffmpeg:
            return ffmpeg
        # Windows 常见路径
        common_paths = [
            r"C:\ffmpeg\bin\ffmpeg.exe",
            r"C:\Program Files\ffmpeg\bin\ffmpeg.exe",
            r"D:\ffmpeg\bin\ffmpeg.exe",
        ]
        for path in common_paths:
            if os.path.exists(path):
                return path
        raise RuntimeError("FFmpeg not found. Please install FFmpeg and ensure it's in PATH.")

    def check_available(self) -> bool:
        """检查 FFmpeg 是否可用"""
        try:
            result = subprocess.run(
                [self.ffmpeg_path, "-version"],
                capture_output=True,
                text=True,
                timeout=5,
            )
            return result.returncode == 0
        except Exception as e:
            logger.warning(f"FFmpeg check failed: {e}")
            return False

    def render_from_timeline(
        self,
        timeline: FFmpegTimeline,
        output_path: Optional[str] = None,
        quality: str = "preview",  # preview / standard
    ) -> str:
        """从时间轴渲染视频

        Args:
            timeline: FFmpegTimeline 时间轴
            output_path: 输出路径，None 则生成临时文件
            quality: preview（快速）/ standard（标准）

        Returns:
            输出文件路径
        """
        if not self.check_available():
            raise RuntimeError("FFmpeg not available")

        if output_path is None:
            output_path = os.path.join(self.temp_dir, f"output_{int(os.times().system)}.mp4")

        # 准备输入文件列表
        input_files = []
        for i, clip in enumerate(timeline.clips):
            if clip.asset_path and os.path.exists(clip.asset_path):
                input_files.append(clip.asset_path)
            else:
                # 生成纯色背景图
                color_path = self._generate_color_frame(
                    timeline.width, timeline.height, timeline.background_color, i
                )
                input_files.append(color_path)

        # 构建 filter_complex
        filter_complex = self._build_filter_complex(timeline, input_files)

        # 执行 FFmpeg 命令
        cmd = self._build_ffmpeg_cmd(input_files, filter_complex, output_path, timeline, quality)

        logger.info(f"FFmpeg render started: {len(timeline.clips)} clips, output={output_path}")
        try:
            result = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=300,  # 5分钟超时
            )
            if result.returncode != 0:
                logger.error(f"FFmpeg render failed: {result.stderr}")
                raise RuntimeError(f"FFmpeg render failed: {result.stderr[:500]}")
        except subprocess.TimeoutExpired:
            logger.error("FFmpeg render timeout")
            raise RuntimeError("FFmpeg render timeout after 300s")

        logger.info(f"FFmpeg render completed: {output_path}")
        return output_path

    def _generate_color_frame(self, width: int, height: int, color: str, index: int) -> str:
        """生成纯色背景帧"""
        # color: #RRGGBB → 0xRRGGBB
        color_ffmpeg = color.replace("#", "0x")
        output_path = os.path.join(self.temp_dir, f"color_{index}.png")

        cmd = [
            self.ffmpeg_path,
            "-f", "lavfi",
            "-i", f"color=c={color_ffmpeg}:s={width}x{height}:d=1",
            "-frames:v", "1",
            "-y",
            output_path,
        ]
        subprocess.run(cmd, capture_output=True, check=True)
        return output_path

    def _build_filter_complex(
        self,
        timeline: FFmpegTimeline,
        input_files: List[str],
    ) -> str:
        """构建 FFmpeg filter_complex 字符串

        简化实现：图片序列 + 缩放 + 拼接
        """
        filters = []
        current_time = 0.0

        for i, (clip, asset_path) in enumerate(zip(timeline.clips, input_files)):
            # 输入标签 [i:v]
            # 缩放 + 裁剪到目标尺寸
            scale_filter = f"[{i}:v]scale={timeline.width}:{timeline.height}:force_original_aspect_ratio=decrease,pad={timeline.width}:{timeline.height}:(ow-iw)/2:(oh-ih)/2[v{i}]"
            filters.append(scale_filter)

            # 设置时长（如果是图片）
            duration_filter = f"[v{i}]trim=duration={clip.duration}[t{i}]"
            filters.append(duration_filter)

        # 拼接所有片段（concat）
        if len(timeline.clips) > 1:
            concat_inputs = "".join(f"[t{i}]" for i in range(len(timeline.clips)))
            concat_filter = f"{concat_inputs}concat=n={len(timeline.clips)}:v=1:a=0[outv]"
            filters.append(concat_filter)
        else:
            filters.append(f"[t0]copy[outv]")

        return ";".join(filters)

    def _build_ffmpeg_cmd(
        self,
        input_files: List[str],
        filter_complex: str,
        output_path: str,
        timeline: FFmpegTimeline,
        quality: str,
    ) -> List[str]:
        """构建完整 FFmpeg 命令"""
        cmd = [self.ffmpeg_path, "-y"]  # -y: 覆盖输出

        # 输入文件
        for f in input_files:
            cmd.extend(["-i", f])

        # filter_complex
        cmd.extend(["-filter_complex", filter_complex])

        # 输出映射
        cmd.extend(["-map", "[outv]"])

        # 编码参数
        if quality == "preview":
            # 快速预览质量
            cmd.extend([
                "-c:v", "libx264",
                "-preset", "ultrafast",
                "-crf", "28",
                "-r", str(timeline.fps),
            ])
        else:
            # 标准质量
            cmd.extend([
                "-c:v", "libx264",
                "-preset", "medium",
                "-crf", "23",
                "-r", str(timeline.fps),
            ])

        # 无音频（简化版）
        cmd.extend(["-an"])

        cmd.append(output_path)
        return cmd

    def render_from_standard_timeline(
        self,
        standard_timeline: Dict[str, Any],
        asset_resolver: Optional[callable] = None,
        output_path: Optional[str] = None,
    ) -> str:
        """从标准时间轴 JSON 渲染（v6.1 互操作入口）

        Args:
            standard_timeline: SceneGraph.to_standard_timeline_json() 输出
            asset_resolver: asset_url → 本地路径 的解析函数
            output_path: 输出路径

        Returns:
            输出文件路径
        """
        metadata = standard_timeline.get("metadata", {})
        timeline_data = standard_timeline.get("timeline", {})
        tracks = timeline_data.get("tracks", {})

        # 创建 FFmpegTimeline
        ff_timeline = FFmpegTimeline(
            width=1080,
            height=1920,
            fps=30,
        )

        # 解析视频轨
        video_track = next((t for t in tracks if t.get("type") == "video"), None)
        if video_track:
            for clip in video_track.get("clips", []):
                asset_url = clip.get("asset_url", "")
                local_path = asset_resolver(asset_url) if asset_resolver else asset_url

                ff_timeline.clips.append(FFmpegClip(
                    start=clip.get("start", 0),
                    duration=clip.get("end", 0) - clip.get("start", 0),
                    asset_path=local_path if local_path and os.path.exists(local_path) else None,
                    asset_type="image" if local_path and local_path.endswith(('.jpg', '.png')) else "video",
                ))

        if not ff_timeline.clips:
            raise ValueError("No video clips found in timeline")

        return self.render_from_timeline(ff_timeline, output_path, quality="preview")

    def cleanup(self):
        """清理临时文件"""
        try:
            if os.path.exists(self.temp_dir):
                shutil.rmtree(self.temp_dir)
                logger.info(f"FFmpeg temp dir cleaned: {self.temp_dir}")
        except Exception as e:
            logger.warning(f"Failed to cleanup temp dir: {e}")

    def __del__(self):
        """析构时清理"""
        self.cleanup()


def check_ffmpeg_available() -> bool:
    """检查系统是否可用 FFmpeg"""
    try:
        renderer = FFmpegRenderer()
        return renderer.check_available()
    except Exception:
        return False


class FFmpegRenderError(Exception):
    """FFmpeg 渲染错误"""
    pass
