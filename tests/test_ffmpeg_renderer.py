"""FFmpegRenderer 测试 —— v6.1 互操作降级渲染"""
from __future__ import annotations

import os
import subprocess
from unittest.mock import MagicMock, patch

import pytest

from app.production.ffmpeg_renderer import (
    FFmpegClip,
    FFmpegRenderer,
    FFmpegTimeline,
    check_ffmpeg_available,
)


# ============== 基础结构测试 ==============

class TestFFmpegClip:
    def test_clip_creation(self):
        clip = FFmpegClip(
            start=0.0,
            duration=5.0,
            asset_path="/tmp/test.jpg",
            asset_type="image",
        )
        assert clip.start == 0.0
        assert clip.duration == 5.0
        assert clip.asset_path == "/tmp/test.jpg"
        assert clip.asset_type == "image"
        assert clip.text_overlay is None
        assert clip.audio_path is None

    def test_clip_defaults(self):
        clip = FFmpegClip(start=3.0, duration=2.0)
        assert clip.asset_path is None
        assert clip.asset_type == "image"
        assert clip.text_overlay is None


class TestFFmpegTimeline:
    def test_timeline_creation(self):
        tl = FFmpegTimeline(width=1080, height=1920, fps=30)
        assert tl.width == 1080
        assert tl.height == 1920
        assert tl.fps == 30
        assert tl.clips == []
        assert tl.background_color == "#000000"

    def test_timeline_with_clips(self):
        clips = [
            FFmpegClip(start=0, duration=3.0),
            FFmpegClip(start=3, duration=5.0),
        ]
        tl = FFmpegTimeline(clips=clips)
        assert len(tl.clips) == 2


# ============== FFmpegRenderer 测试 ==============

class TestFFmpegRenderer:
    def test_renderer_creation(self):
        """测试渲染器创建（不依赖 FFmpeg 可用性）"""
        renderer = FFmpegRenderer(ffmpeg_path="/fake/ffmpeg")
        assert renderer.ffmpeg_path == "/fake/ffmpeg"
        assert os.path.exists(renderer.temp_dir)
        renderer.cleanup()

    def test_find_ffmpeg_from_path(self):
        """测试从 PATH 查找 FFmpeg"""
        with patch("shutil.which") as mock_which:
            mock_which.return_value = "/usr/bin/ffmpeg"
            renderer = FFmpegRenderer()
            assert renderer.ffmpeg_path == "/usr/bin/ffmpeg"
            renderer.cleanup()

    def test_find_ffmpeg_fallback_paths(self):
        """测试回退路径查找"""
        with patch("shutil.which") as mock_which:
            mock_which.return_value = None
            with patch("os.path.exists") as mock_exists:
                mock_exists.side_effect = [False, False, True]  # 第三个路径存在
                renderer = FFmpegRenderer()
                assert "ffmpeg.exe" in renderer.ffmpeg_path
                renderer.cleanup()

    def test_find_ffmpeg_not_found(self):
        """测试 FFmpeg 未找到时抛出异常"""
        with patch("shutil.which") as mock_which:
            mock_which.return_value = None
            with patch("os.path.exists") as mock_exists:
                mock_exists.return_value = False
                with pytest.raises(RuntimeError, match="FFmpeg not found"):
                    FFmpegRenderer()

    def test_check_available_success(self):
        """测试 FFmpeg 可用性检查成功"""
        with patch("subprocess.run") as mock_run:
            mock_run.return_value = MagicMock(returncode=0)
            renderer = FFmpegRenderer(ffmpeg_path="/fake/ffmpeg")
            assert renderer.check_available() is True
            renderer.cleanup()

    def test_check_available_failure(self):
        """测试 FFmpeg 可用性检查失败"""
        with patch("subprocess.run") as mock_run:
            mock_run.return_value = MagicMock(returncode=1)
            renderer = FFmpegRenderer(ffmpeg_path="/fake/ffmpeg")
            assert renderer.check_available() is False
            renderer.cleanup()

    def test_check_available_exception(self):
        """测试 FFmpeg 可用性检查异常"""
        with patch("subprocess.run") as mock_run:
            mock_run.side_effect = OSError("Permission denied")
            renderer = FFmpegRenderer(ffmpeg_path="/fake/ffmpeg")
            assert renderer.check_available() is False
            renderer.cleanup()

    def test_generate_color_frame(self):
        """测试纯色背景帧生成"""
        with patch("subprocess.run") as mock_run:
            mock_run.return_value = MagicMock(returncode=0)
            renderer = FFmpegRenderer(ffmpeg_path="/fake/ffmpeg")
            path = renderer._generate_color_frame(1080, 1920, "#FF0000", 0)
            assert "color_0.png" in path
            assert renderer.temp_dir in path
            # 验证命令包含正确参数
            call_args = mock_run.call_args
            cmd = call_args[0][0]
            assert "color=c=0xFF0000:s=1080x1920:d=1" in cmd
            renderer.cleanup()

    def test_build_filter_complex_single_clip(self):
        """测试单片段 filter_complex"""
        renderer = FFmpegRenderer(ffmpeg_path="/fake/ffmpeg")
        timeline = FFmpegTimeline(
            width=1080,
            height=1920,
            clips=[FFmpegClip(start=0, duration=5.0)],
        )
        filter_str = renderer._build_filter_complex(timeline, ["/tmp/img.jpg"])
        assert "[0:v]scale=1080:1920" in filter_str
        assert "trim=duration=5.0" in filter_str
        assert "copy[outv]" in filter_str
        renderer.cleanup()

    def test_build_filter_complex_multi_clips(self):
        """测试多片段 filter_complex"""
        renderer = FFmpegRenderer(ffmpeg_path="/fake/ffmpeg")
        timeline = FFmpegTimeline(
            width=1080,
            height=1920,
            clips=[
                FFmpegClip(start=0, duration=3.0),
                FFmpegClip(start=3, duration=5.0),
            ],
        )
        filter_str = renderer._build_filter_complex(timeline, ["/tmp/1.jpg", "/tmp/2.jpg"])
        assert "concat=n=2:v=1:a=0[outv]" in filter_str
        renderer.cleanup()

    def test_build_ffmpeg_cmd_preview(self):
        """测试预览质量命令构建"""
        renderer = FFmpegRenderer(ffmpeg_path="/fake/ffmpeg")
        cmd = renderer._build_ffmpeg_cmd(
            ["/tmp/img.jpg"],
            "[0:v]scale=1080:1920[v0];[v0]trim=duration=5.0[t0];[t0]copy[outv]",
            "/tmp/output.mp4",
            FFmpegTimeline(width=1080, height=1920, fps=30),
            "preview",
        )
        assert cmd[0] == "/fake/ffmpeg"
        assert "-y" in cmd
        assert "-i" in cmd
        assert "-filter_complex" in cmd
        assert "-map" in cmd
        assert "[outv]" in cmd
        assert "libx264" in cmd
        assert "ultrafast" in cmd
        assert "-an" in cmd  # 无音频
        assert "/tmp/output.mp4" in cmd
        renderer.cleanup()

    def test_build_ffmpeg_cmd_standard(self):
        """测试标准质量命令构建"""
        renderer = FFmpegRenderer(ffmpeg_path="/fake/ffmpeg")
        cmd = renderer._build_ffmpeg_cmd(
            ["/tmp/img.jpg"],
            "filter",
            "/tmp/output.mp4",
            FFmpegTimeline(width=1080, height=1920, fps=30),
            "standard",
        )
        assert "medium" in cmd
        assert "-crf" in cmd
        renderer.cleanup()

    def test_render_from_timeline_success(self):
        """测试完整渲染流程成功"""
        with patch("subprocess.run") as mock_run:
            mock_run.return_value = MagicMock(returncode=0, stderr="")
            renderer = FFmpegRenderer(ffmpeg_path="/fake/ffmpeg")
            timeline = FFmpegTimeline(
                width=1080,
                height=1920,
                clips=[FFmpegClip(start=0, duration=5.0, asset_path="/tmp/test.jpg")],
            )
            with patch.object(renderer, "check_available", return_value=True):
                with patch.object(renderer, "_generate_color_frame", return_value="/tmp/color.png"):
                    with patch("os.path.exists") as mock_exists:
                        mock_exists.return_value = True
                        result = renderer.render_from_timeline(timeline, "/tmp/output.mp4")
                        assert result == "/tmp/output.mp4"
            renderer.cleanup()

    def test_render_from_timeline_ffmpeg_not_available(self):
        """测试 FFmpeg 不可用时抛出异常"""
        renderer = FFmpegRenderer(ffmpeg_path="/fake/ffmpeg")
        with patch.object(renderer, "check_available", return_value=False):
            with pytest.raises(RuntimeError, match="FFmpeg not available"):
                renderer.render_from_timeline(FFmpegTimeline())
        renderer.cleanup()

    def test_render_from_timeline_failure(self):
        """测试渲染失败处理"""
        with patch("subprocess.run") as mock_run:
            mock_run.return_value = MagicMock(returncode=1, stderr="Error: codec not found")
            renderer = FFmpegRenderer(ffmpeg_path="/fake/ffmpeg")
            timeline = FFmpegTimeline(
                clips=[FFmpegClip(start=0, duration=5.0)],
            )
            with patch.object(renderer, "check_available", return_value=True):
                with patch.object(renderer, "_generate_color_frame", return_value="/tmp/color.png"):
                    with pytest.raises(RuntimeError, match="FFmpeg render failed"):
                        renderer.render_from_timeline(timeline, "/tmp/output.mp4")
            renderer.cleanup()

    def test_render_from_timeline_timeout(self):
        """测试渲染超时"""
        with patch("subprocess.run") as mock_run:
            mock_run.side_effect = subprocess.TimeoutExpired("ffmpeg", 300)
            renderer = FFmpegRenderer(ffmpeg_path="/fake/ffmpeg")
            timeline = FFmpegTimeline(
                clips=[FFmpegClip(start=0, duration=5.0)],
            )
            with patch.object(renderer, "check_available", return_value=True):
                with patch.object(renderer, "_generate_color_frame", return_value="/tmp/color.png"):
                    with pytest.raises(RuntimeError, match="FFmpeg render timeout"):
                        renderer.render_from_timeline(timeline, "/tmp/output.mp4")
            renderer.cleanup()

    def test_render_from_standard_timeline(self):
        """测试从标准时间轴 JSON 渲染"""
        standard_timeline = {
            "version": "1.0",
            "metadata": {
                "topic_id": "T001",
                "topic_title": "测试",
                "total_duration": 8.0,
            },
            "timeline": {
                "tracks": [
                    {
                        "type": "video",
                        "clips": [
                            {"id": "c1", "start": 0.0, "end": 3.0, "asset_url": "http://example.com/1.jpg"},
                            {"id": "c2", "start": 3.0, "end": 8.0, "asset_url": "http://example.com/2.jpg"},
                        ],
                    },
                ],
            },
        }

        def mock_resolver(url: str) -> str:
            return f"/tmp/{url.split('/')[-1]}"

        with patch("subprocess.run") as mock_run:
            mock_run.return_value = MagicMock(returncode=0, stderr="")
            renderer = FFmpegRenderer(ffmpeg_path="/fake/ffmpeg")
            with patch.object(renderer, "check_available", return_value=True):
                with patch.object(renderer, "_generate_color_frame", return_value="/tmp/color.png"):
                    with patch("os.path.exists") as mock_exists:
                        mock_exists.return_value = True
                        result = renderer.render_from_standard_timeline(
                            standard_timeline,
                            asset_resolver=mock_resolver,
                            output_path="/tmp/test_output.mp4",
                        )
                        assert result == "/tmp/test_output.mp4"
            renderer.cleanup()

    def test_render_from_standard_timeline_no_video_tracks(self):
        """测试无视频轨时抛出异常"""
        standard_timeline = {
            "version": "1.0",
            "timeline": {
                "tracks": [
                    {"type": "audio", "clips": []},
                ],
            },
        }
        renderer = FFmpegRenderer(ffmpeg_path="/fake/ffmpeg")
        with pytest.raises(ValueError, match="No video clips found"):
            renderer.render_from_standard_timeline(standard_timeline)
        renderer.cleanup()

    def test_cleanup(self):
        """测试临时文件清理"""
        renderer = FFmpegRenderer(ffmpeg_path="/fake/ffmpeg")
        temp_dir = renderer.temp_dir
        assert os.path.exists(temp_dir)
        renderer.cleanup()
        assert not os.path.exists(temp_dir)


# ============== 工具函数测试 ==============

class TestCheckFFmpegAvailable:
    def test_check_available_true(self):
        """测试全局可用性检查"""
        with patch("app.production.ffmpeg_renderer.FFmpegRenderer") as MockRenderer:
            instance = MagicMock()
            instance.check_available.return_value = True
            MockRenderer.return_value = instance
            assert check_ffmpeg_available() is True

    def test_check_available_false(self):
        """测试全局不可用"""
        with patch("app.production.ffmpeg_renderer.FFmpegRenderer") as MockRenderer:
            instance = MagicMock()
            instance.check_available.return_value = False
            MockRenderer.return_value = instance
            assert check_ffmpeg_available() is False

    def test_check_available_exception(self):
        """测试全局检查异常"""
        with patch("app.production.ffmpeg_renderer.FFmpegRenderer") as MockRenderer:
            MockRenderer.side_effect = RuntimeError("FFmpeg not found")
            assert check_ffmpeg_available() is False
