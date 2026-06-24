"""Phase 2.4 — Composer 单元测试

通过注入 mock subprocess_runner 隔离真实 FFmpeg 调用,
覆盖: 合成成功、空时间线、时间线校验(重叠/负时长/无源/音量越界)、
FFmpeg 命令构建、字幕/BGM 标记、超时与异常分支。
"""
from __future__ import annotations

import os
import subprocess

import pytest

from app.production.composer import (
    CompositionConfig,
    CompositionOutput,
    Composer,
    SubtitleEntry,
    TimelineSegment,
)


class MockRunner:
    """模拟 subprocess.run, 创建输出文件以通过存在性检查。"""

    def __init__(self, raise_exc: Exception = None):
        self.calls = []
        self.raise_exc = raise_exc

    def __call__(self, cmd):
        self.calls.append(cmd)
        if self.raise_exc is not None:
            raise self.raise_exc
        out = cmd[-1]
        with open(out, "w", encoding="utf-8") as f:
            f.write("fake composed video")
        Result = type("R", (), {"returncode": 0, "stdout": "", "stderr": ""})
        return Result()


def _seg(start: float, dur: float, typ: str = "video", path: str = "/tmp/seg.mp4") -> TimelineSegment:
    return TimelineSegment(source_path=path, start_time=start, duration=dur, segment_type=typ)


# ─── 合成成功 ─────────────────────────────────────────────────
def test_compose_success_returns_output(tmp_path):
    runner = MockRunner()
    c = Composer(subprocess_runner=runner, config={"output_dir": str(tmp_path)})
    segs = [_seg(0, 10), _seg(10, 10), _seg(20, 5)]
    out = c.compose(segs, output_path=str(tmp_path / "final.mp4"))
    assert isinstance(out, CompositionOutput)
    assert out.segment_count == 3
    assert out.duration == pytest.approx(25.0)
    assert out.has_subtitles is False
    assert out.has_bgm is False
    assert os.path.exists(out.file_path)


def test_compose_with_subtitles_and_bgm(tmp_path):
    runner = MockRunner()
    c = Composer(subprocess_runner=runner, config={"output_dir": str(tmp_path)})
    segs = [_seg(0, 10), _seg(10, 10)]
    subs = [SubtitleEntry(text="你好", start_time=0, end_time=10)]
    out = c.compose(segs, subtitles=subs, bgm_path="/tmp/bgm.mp3",
                    output_path=str(tmp_path / "f.mp4"))
    assert out.has_subtitles is True
    assert out.has_bgm is True


def test_compose_records_resolution(tmp_path):
    runner = MockRunner()
    c = Composer(subprocess_runner=runner, config={"output_dir": str(tmp_path)})
    out = c.compose([_seg(0, 5)], output_path=str(tmp_path / "f.mp4"))
    assert out.resolution == "1080x1920"


# ─── 空 / 失败 ────────────────────────────────────────────────
def test_compose_empty_segments_returns_none():
    c = Composer(subprocess_runner=MockRunner())
    assert c.compose([]) is None


def test_compose_no_output_file_returns_none(tmp_path):
    # runner 不创建文件 -> 存在性检查失败
    class NoFileRunner:
        def __init__(self):
            self.calls = []
        def __call__(self, cmd):
            self.calls.append(cmd)
            return type("R", (), {"returncode": 0})()

    c = Composer(subprocess_runner=NoFileRunner())
    out = c.compose([_seg(0, 5)], output_path=str(tmp_path / "f.mp4"))
    assert out is None


def test_compose_timeout_returns_none(tmp_path):
    runner = MockRunner(raise_exc=subprocess.TimeoutExpired(cmd="ffmpeg", timeout=1))
    c = Composer(subprocess_runner=runner)
    out = c.compose([_seg(0, 5)], output_path=str(tmp_path / "f.mp4"))
    assert out is None


def test_compose_generic_exception_returns_none(tmp_path):
    runner = MockRunner(raise_exc=RuntimeError("ffmpeg crash"))
    c = Composer(subprocess_runner=runner)
    out = c.compose([_seg(0, 5)], output_path=str(tmp_path / "f.mp4"))
    assert out is None


# ─── 时间线校验 ───────────────────────────────────────────────
def test_validate_timeline_clean():
    segs = [_seg(0, 10), _seg(10, 10), _seg(20, 5)]
    assert Composer.validate_timeline(segs) == []


def test_validate_timeline_empty():
    assert Composer.validate_timeline([]) == ["时间线为空"]


def test_validate_timeline_overlap():
    segs = [_seg(0, 10), _seg(5, 10)]  # 重叠 5-10
    errors = Composer.validate_timeline(segs)
    assert any("重叠" in e for e in errors)


def test_validate_timeline_negative_duration():
    segs = [TimelineSegment(source_path="/t.mp4", start_time=0, duration=-1, segment_type="video")]
    errors = Composer.validate_timeline(segs)
    assert any("持续时间" in e for e in errors)


def test_validate_timeline_missing_source():
    segs = [TimelineSegment(source_path="", start_time=0, duration=5, segment_type="video")]
    errors = Composer.validate_timeline(segs)
    assert any("源文件" in e for e in errors)


def test_validate_timeline_volume_out_of_range():
    segs = [TimelineSegment(source_path="/t.mp4", start_time=0, duration=5,
                            segment_type="video", volume=1.5)]
    errors = Composer.validate_timeline(segs)
    assert any("音量" in e for e in errors)


def test_compose_rejects_invalid_timeline(tmp_path):
    c = Composer(subprocess_runner=MockRunner())
    segs = [_seg(0, 10), _seg(5, 10)]  # 重叠
    assert c.compose(segs, output_path=str(tmp_path / "f.mp4")) is None


# ─── FFmpeg 命令构建 ──────────────────────────────────────────
def test_build_ffmpeg_command_structure():
    c = Composer()
    segs = [_seg(0, 10, path="/a.mp4"), _seg(10, 10, path="/b.mp4")]
    cmd = c.build_ffmpeg_command(segs, output_path="/out.mp4")
    assert cmd[0] == "ffmpeg"
    assert "-y" in cmd
    assert "-i" in cmd
    assert "/a.mp4" in cmd and "/b.mp4" in cmd
    assert "-filter_complex" in cmd
    assert cmd[-1] == "/out.mp4"


def test_build_ffmpeg_command_includes_bgm_and_subtitles():
    c = Composer()
    segs = [_seg(0, 10)]
    subs = [SubtitleEntry(text="x", start_time=0, end_time=10)]
    cmd = c.build_ffmpeg_command(segs, subtitles=subs, bgm_path="/bgm.mp3",
                                 output_path="/out.mp4")
    assert "/bgm.mp3" in cmd
    assert "-i" in cmd


def test_build_ffmpeg_command_resolution_flag():
    c = Composer()
    cmd = c.build_ffmpeg_command([_seg(0, 5)], output_path="/o.mp4")
    idx = cmd.index("-s")
    assert cmd[idx + 1] == "1080x1920"


# ─── 配置 ─────────────────────────────────────────────────────
def test_composition_config_defaults():
    cfg = CompositionConfig()
    assert cfg.resolution == "1080x1920"
    assert cfg.fps == 30
    assert cfg.format == "mp4"
    assert cfg.codec == "libx264"


def test_composer_uses_custom_config():
    c = Composer(config={"resolution": "720x1280", "fps": 24})
    assert c._comp_config.resolution == "720x1280"
    assert c._comp_config.fps == 24


def test_compose_with_custom_config(tmp_path):
    runner = MockRunner()
    c = Composer(subprocess_runner=runner, config={"output_dir": str(tmp_path)})
    out = c.compose([_seg(0, 5)], output_path=str(tmp_path / "f.mp4"),
                    comp_config=CompositionConfig(resolution="720x1280"))
    assert out.resolution == "720x1280"
