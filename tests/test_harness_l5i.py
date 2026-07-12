"""L5i 图文一致性 Harness 测试（TDD）

覆盖:
- 结构阻断：缺页 / 失败页 / 非法比例 / 页数越界
- 栅格建议（不阻断）：色漂超阈 / 对比度过低
- 栅格阻断：真实比例与声明严重不符
- mock/http URL 优雅跳过（不误伤既有生产链路）
- ProduceAgent._it5_image_text_harness 委托给 L5i
"""
from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from app.harness.layer5i_image_text import (
    ImageTextIntegrityHarness, L5iReport, L5iRuleResult,
)
from app.production.image_text_project import (
    ImageTextProject, PageOutline, PageAsset, PageRole,
)


def _img(path: Path, color=(255, 255, 255), text: str = "", band: bool = False,
         size=(300, 400)) -> str:
    img = Image.new("RGB", size, color)
    d = ImageDraw.Draw(img)
    if text:
        try:
            f = ImageFont.load_default()
        except Exception:
            f = None
        d.text((20, 20), text, fill=(0, 0, 0), font=f)
    if band:
        # 顶部黑色色块（不依赖字体），保证真实对比度与可读性语义
        d.rectangle([0, 0, size[0], max(1, size[1] // 6)], fill=(0, 0, 0))
    img.save(path)
    return str(path)


def _project(outline_ids, assets, aspect="3:4", page_count=None, anchor=None):
    outline = [
        PageOutline(page_id=pid, role=PageRole.COVER if i == 0 else PageRole.CONTENT,
                    order=i)
        for i, pid in enumerate(outline_ids)
    ]
    proj = ImageTextProject(
        project_id="proj_l5i",
        outline=outline,
        assets=assets,
        aspect_ratio=aspect,
        page_count=page_count or len(outline_ids),
        style_anchor_url=anchor,
    )
    return proj


def _asset(pid, url, status="ready"):
    return pid, PageAsset(page_id=pid, image_url=url, status=status)


# ============== 结构阻断 ==============

class TestStructureBlock:
    def test_missing_page_blocks(self, tmp_path):
        assets = dict([_asset("p0", "mock://a.png"), _asset("p1", "mock://b.png")])
        proj = _project(["p0", "p1", "p2"], assets)
        report = ImageTextIntegrityHarness().run(proj)
        assert report.blocked is True
        assert any(r.rule == "missing_pages" for r in report.rules)
        assert report.passed is False

    def test_failed_page_blocks(self, tmp_path):
        assets = dict([
            _asset("p0", "mock://a.png"),
            _asset("p1", "mock://b.png", status="failed"),
            _asset("p2", "mock://c.png"),
        ])
        proj = _project(["p0", "p1", "p2"], assets)
        report = ImageTextIntegrityHarness().run(proj)
        assert report.blocked is True
        assert any(r.rule == "failed_pages" for r in report.rules)

    def test_bad_ratio_declared_blocks(self, tmp_path):
        assets = dict([_asset("p0", "mock://a.png"), _asset("p1", "mock://b.png")])
        proj = _project(["p0", "p1"], assets, aspect="2:3")
        report = ImageTextIntegrityHarness().run(proj)
        assert report.blocked is True
        assert any(r.rule == "bad_ratio_declared" for r in report.rules)

    def test_page_count_out_of_range_blocks(self, tmp_path):
        assets = dict([_asset("p0", "mock://a.png")])
        proj = _project(["p0"], assets, page_count=2)
        report = ImageTextIntegrityHarness().run(proj)
        assert report.blocked is True
        assert any(r.rule == "page_count" for r in report.rules)


# ============== mock 链路不误伤 ==============

class TestMockNoFalseBlock:
    def test_clean_mock_project_passes(self, tmp_path):
        assets = dict([
            _asset("p0", "mock://a.png"),
            _asset("p1", "mock://b.png"),
            _asset("p2", "mock://c.png"),
        ])
        proj = _project(["p0", "p1", "p2"], assets)
        report = ImageTextIntegrityHarness().run(proj)
        assert report.blocked is False
        assert report.passed is True
        # 栅格级检查对 mock URL 跳过，不应产生 block / warn
        assert not any(r.action == "block" for r in report.rules)


# ============== 栅格建议（不阻断）==============

class TestRasterWarn:
    def test_color_drift_warn(self, tmp_path):
        anchor = _img(tmp_path / "anchor.png", color=(255, 255, 255))
        red = _img(tmp_path / "red.png", color=(230, 20, 20))
        assets = dict([
            _asset("p0", anchor),
            _asset("p1", red),
            _asset("p2", anchor),
        ])
        proj = _project(["p0", "p1", "p2"], assets, anchor=anchor)
        report = ImageTextIntegrityHarness().run(proj)
        assert report.blocked is False
        assert any(r.rule == "color_drift" for r in report.rules)
        assert report.passed is True

    def test_low_contrast_warn(self, tmp_path):
        anchor = _img(tmp_path / "anchor.png", color=(255, 255, 255))
        gray = _img(tmp_path / "gray.png", color=(128, 128, 128))
        assets = dict([
            _asset("p0", anchor),
            _asset("p1", gray),
            _asset("p2", anchor),
        ])
        proj = _project(["p0", "p1", "p2"], assets, anchor=anchor)
        report = ImageTextIntegrityHarness().run(proj)
        assert report.blocked is False
        assert any(r.rule == "low_contrast" for r in report.rules)


# ============== 栅格阻断 ==============

class TestRasterBlock:
    def test_ratio_mismatch_blocks(self, tmp_path):
        anchor = _img(tmp_path / "anchor.png", color=(255, 255, 255), size=(300, 400))
        # 比例 200x400 = 0.5，声明 3:4 = 0.75，偏差 33% > 容差
        wrong = _img(tmp_path / "wrong.png", color=(230, 20, 20), size=(200, 400))
        assets = dict([
            _asset("p0", anchor),
            _asset("p1", wrong),
        ])
        proj = _project(["p0", "p1"], assets, aspect="3:4", anchor=anchor)
        report = ImageTextIntegrityHarness().run(proj)
        assert report.blocked is True
        assert any(r.rule == "ratio_mismatch" for r in report.rules)
        assert report.passed is False


# ============== 真实干净项目全通过 ==============

class TestCleanRealProject:
    def test_real_images_all_pass(self, tmp_path):
        anchor = _img(tmp_path / "anchor.png", band=True, size=(300, 400))
        p1 = _img(tmp_path / "p1.png", band=True, size=(300, 400))
        p2 = _img(tmp_path / "p2.png", band=True, size=(300, 400))
        assets = dict([_asset("p0", anchor), _asset("p1", p1), _asset("p2", p2)])
        proj = _project(["p0", "p1", "p2"], assets, aspect="3:4", anchor=anchor)
        report = ImageTextIntegrityHarness().run(proj)
        assert report.blocked is False
        assert report.passed is True
        # 真实图均可加载：无 block、无 warn
        assert not any(r.action in ("block", "warn") for r in report.rules)


# ============== ProduceAgent 委托 ==============

class TestProduceAgentDelegation:
    def test_it5_delegates_to_l5i(self, tmp_path):
        from app.agents.produce_agent import ProduceAgent, MockVideoBackend
        from app.event_bus import EventBus

        agent = ProduceAgent(
            config={}, backend=MockVideoBackend(), bus=EventBus.get_instance(),
        )
        # 缺页：p2 不在 assets
        assets = dict([_asset("p0", "mock://a.png"), _asset("p1", "mock://b.png")])
        proj = _project(["p0", "p1", "p2"], assets)
        ok, reasons = agent._it5_image_text_harness(proj)
        assert ok is False
        assert any("缺页" in r for r in reasons)
        # harness 结果已挂在 project 上
        assert proj.harness_l5i["blocked"] is True
        assert proj.harness_l5i["blocked_reasons"]

    def test_it5_clean_mock_passes(self, tmp_path):
        from app.agents.produce_agent import ProduceAgent, MockVideoBackend
        from app.event_bus import EventBus

        agent = ProduceAgent(
            config={}, backend=MockVideoBackend(), bus=EventBus.get_instance(),
        )
        assets = dict([
            _asset("p0", "mock://a.png"),
            _asset("p1", "mock://b.png"),
            _asset("p2", "mock://c.png"),
        ])
        proj = _project(["p0", "p1", "p2"], assets)
        ok, reasons = agent._it5_image_text_harness(proj)
        assert ok is True
        assert proj.harness_l5i["passed"] is True
