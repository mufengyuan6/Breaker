"""Phase 2.3 — RemotionRenderer / InfoGraphDataBuilder 单元测试

通过注入 mock runner (模拟 subprocess.run) 隔离真实 npx remotion 调用,
覆盖: 数据构建、渲染成功、超时、异常、输出路径、可用性探测、props 透传。
"""
from __future__ import annotations

import json
import os
import subprocess
import tempfile

import pytest

from app.production.info_renderer.renderer import (
    InfoGraphDataBuilder,
    RemotionOutput,
    RemotionRenderer,
)


class MockRunner:
    """模拟 subprocess.run: 在输出路径创建文件以通过存在性检查, 并记录调用。"""

    def __init__(self, create_file: bool = True, raise_exc: Exception = None):
        self.calls = []
        self.props_data = None
        self.create_file = create_file
        self.raise_exc = raise_exc

    def __call__(self, cmd):
        self.calls.append(cmd)
        if self.raise_exc is not None:
            raise self.raise_exc
        # 透传 props 文件, 验证数据正确序列化
        for arg in cmd:
            if arg.startswith("--props=@"):
                p = arg.split("@", 1)[1]
                if os.path.exists(p):
                    with open(p, encoding="utf-8") as f:
                        self.props_data = json.load(f)
        if self.create_file:
            out = cmd[4]
            with open(out, "w", encoding="utf-8") as f:
                f.write("fake remotion video")
        Result = type("R", (), {"returncode": 0, "stdout": "", "stderr": ""})
        return Result()


def _tmp_output(tmp_path) -> str:
    return str(tmp_path / "out.mp4")


# ─── InfoGraphDataBuilder ─────────────────────────────────────
def test_build_tool_comparison():
    data = InfoGraphDataBuilder.build_tool_comparison(
        title="工具对比",
        tools=[
            {"name": "A", "scores": {"价格": 9}},
            {"name": "B", "scores": {"价格": 7}},
        ],
        criteria=["价格", "速度"],
        winner="A",
        cta="关注",
    )
    assert data["title"] == "工具对比"
    assert len(data["tools"]) == 2
    assert data["criteria"] == ["价格", "速度"]
    assert data["winner"] == "A"
    assert data["cta"] == "关注"


def test_build_weekly_digest():
    data = InfoGraphDataBuilder.build_weekly_digest(
        episode_number=12,
        news_items=[
            {"title": "n1", "summary": "s1"},
            {"title": "n2", "summary": "s2"},
            {"title": "n3", "summary": "s3"},
        ],
        cta="订阅",
    )
    assert data["episode_number"] == 12
    assert len(data["news_items"]) == 3
    assert data["cta"] == "订阅"


def test_build_knowledge_card():
    data = InfoGraphDataBuilder.build_knowledge_card(
        title="概念",
        concept="什么是 X",
        steps=["第一步", "第二步"],
        applications=["场景1"],
        cta="收藏",
    )
    assert data["concept"] == "什么是 X"
    assert data["steps"] == ["第一步", "第二步"]
    assert data["applications"] == ["场景1"]
    assert data["cta"] == "收藏"


# ─── RemotionRenderer ─────────────────────────────────────────
def test_render_success_returns_output(tmp_path):
    runner = MockRunner()
    r = RemotionRenderer(subprocess_runner=runner)
    data = InfoGraphDataBuilder.build_tool_comparison(
        title="t", tools=[{"name": "A"}, {"name": "B"}],
        criteria=["a", "b", "c"], winner="A", cta="c",
    )
    out = r.render("ToolComparison", data, duration=30.0, output_path=str(tmp_path / "rem_out.mp4"))
    assert isinstance(out, RemotionOutput)
    assert out.composition == "ToolComparison"
    assert out.duration == 30.0
    assert out.backend == "remotion"
    assert out.file_path.endswith(".mp4")


def test_render_creates_output_file(tmp_path):
    runner = MockRunner()
    r = RemotionRenderer(subprocess_runner=runner)
    data = InfoGraphDataBuilder.build_tool_comparison(
        title="t", tools=[{"name": "A"}, {"name": "B"}],
        criteria=["a", "b", "c"], winner="A", cta="c",
    )
    out_path = str(tmp_path / "final.mp4")
    out = r.render("ToolComparison", data, duration=25.0, output_path=out_path)
    assert out.file_path == out_path
    assert os.path.exists(out_path)
    assert len(runner.calls) == 1
    assert "render" in runner.calls[0]
    assert out.composition in runner.calls[0]


def test_render_passes_props_data(tmp_path):
    runner = MockRunner()
    r = RemotionRenderer(subprocess_runner=runner)
    data = InfoGraphDataBuilder.build_tool_comparison(
        title="比对", tools=[{"name": "A"}, {"name": "B"}],
        criteria=["a", "b", "c"], winner="A", cta="c",
    )
    r.render("ToolComparison", data, duration=20.0, output_path=str(tmp_path / "p.mp4"))
    assert runner.props_data is not None
    assert runner.props_data["title"] == "比对"
    assert runner.props_data["winner"] == "A"


def test_render_with_project_path(tmp_path):
    runner = MockRunner()
    r = RemotionRenderer(subprocess_runner=runner, project_path="/proj")
    data = InfoGraphDataBuilder.build_weekly_digest(
        episode_number=1, news_items=[{"title": "x", "summary": "y"},
                                       {"title": "z", "summary": "w"}], cta="c")
    r.render("WeeklyDigest", data, duration=30.0, output_path=str(tmp_path / "w.mp4"))
    # 命令应包含 --project
    assert any("--project" in str(a) for a in runner.calls[0])


def test_render_timeout_returns_none(tmp_path):
    runner = MockRunner(raise_exc=subprocess.TimeoutExpired(cmd="npx remotion", timeout=10))
    r = RemotionRenderer(subprocess_runner=runner)
    data = InfoGraphDataBuilder.build_knowledge_card(
        title="t", concept="c", steps=["a", "b"], applications=["x"], cta="c")
    out = r.render("KnowledgeCard", data, duration=20.0, output_path=str(tmp_path / "k.mp4"))
    assert out is None


def test_render_generic_exception_returns_none(tmp_path):
    runner = MockRunner(raise_exc=RuntimeError("render crashed"))
    r = RemotionRenderer(subprocess_runner=runner)
    data = InfoGraphDataBuilder.build_tool_comparison(
        title="t", tools=[{"name": "A"}, {"name": "B"}],
        criteria=["a", "b", "c"], winner="A", cta="c")
    out = r.render("ToolComparison", data, duration=20.0, output_path=str(tmp_path / "k.mp4"))
    assert out is None


def test_render_no_output_file_returns_none(tmp_path):
    # runner 不创建文件 -> 存在性检查失败
    runner = MockRunner(create_file=False)
    r = RemotionRenderer(subprocess_runner=runner)
    data = InfoGraphDataBuilder.build_tool_comparison(
        title="t", tools=[{"name": "A"}, {"name": "B"}],
        criteria=["a", "b", "c"], winner="A", cta="c")
    out = r.render("ToolComparison", data, duration=20.0, output_path=str(tmp_path / "k.mp4"))
    assert out is None


def test_is_available_with_mock_runner_true():
    runner = MockRunner()
    r = RemotionRenderer(subprocess_runner=runner)
    assert r.is_available() is True


def test_remotion_output_dataclass():
    out = RemotionOutput(
        video_id="v1", file_path="/p.mp4", duration=30.0,
        composition="ToolComparison", render_time=1.5,
    )
    assert out.video_id == "v1"
    assert out.backend == "remotion"
    assert out.render_time == 1.5


def test_render_frames_calculation(tmp_path):
    # duration * fps 反映在帧数参数 (--frames=0-{n})
    runner = MockRunner()
    r = RemotionRenderer(subprocess_runner=runner, config={"fps": 30})
    data = InfoGraphDataBuilder.build_tool_comparison(
        title="t", tools=[{"name": "A"}, {"name": "B"}],
        criteria=["a", "b", "c"], winner="A", cta="c")
    r.render("ToolComparison", data, duration=10.0, output_path=str(tmp_path / "f.mp4"))
    frames_arg = [a for a in runner.calls[0] if a.startswith("--frames=")]
    assert frames_arg == ["--frames=0-300"]  # 10 * 30
