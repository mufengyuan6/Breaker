"""VisualToolbox → 图文 COVER 页面 接入测试。

验证封面引擎能为 COVER 页生成按平台尺寸定制的封面 prompt，并保底回退。
"""
import pytest

from app.production.image_text_project import ImageTextProject, PageOutline, PageRole
from app.production.cover_bridge import enrich_cover_prompt, _resolve_platform_size
from app.services.visual_toolbox import PlatformSize


def _project(platform: str = "xiaohongshu", aspect: str = "3:4") -> ImageTextProject:
    p = ImageTextProject(project_id="it_cover", platform=platform, aspect_ratio=aspect)
    p.outline = [
        PageOutline(page_id="p0", role=PageRole.COVER, title="AI工具｜必看",
                    body="AI工具", visual_prompt="cover-placeholder", order=0),
        PageOutline(page_id="p1", role=PageRole.CONTENT, body="要点1", order=1),
    ]
    return p


def test_cover_gets_cover_prompt():
    p = _project()
    enrich_cover_prompt(p)
    cover = p.get_page("p0")
    assert "cover image" in cover.visual_prompt.lower()
    assert cover.visual_prompt != "cover-placeholder"


def test_platform_size_resolution():
    assert _resolve_platform_size("xiaohongshu", "3:4") == PlatformSize.XHS_3_4
    assert _resolve_platform_size("xiaohongshu", "1:1") == PlatformSize.XHS_1_1
    assert _resolve_platform_size("douyin", "9:16") == PlatformSize.DOUYIN_9_16
    assert _resolve_platform_size("wechat", "1:1") == PlatformSize.WECHAT_1_1


def test_xhs_3_4_size_in_prompt():
    p = _project("xiaohongshu", "3:4")
    enrich_cover_prompt(p)
    # XHS_3_4 → 1080x1440
    assert "1080x1440" in p.get_page("p0").visual_prompt


def test_douyin_size_in_prompt():
    p = _project("douyin", "9:16")
    enrich_cover_prompt(p)
    assert "1080x1920" in p.get_page("p0").visual_prompt


def test_disabled_keeps_original():
    p = _project()
    enrich_cover_prompt(p, enabled=False)
    assert p.get_page("p0").visual_prompt == "cover-placeholder"


def test_no_cover_returns_early():
    p = ImageTextProject(project_id="it_nocover")
    p.outline = [PageOutline(page_id="p1", role=PageRole.CONTENT, body="x")]
    assert enrich_cover_prompt(p) is p


def test_engine_exception_falls_back(monkeypatch):
    p = _project()

    def _boom(self, spec):
        raise RuntimeError("toolbox down")

    import app.services.visual_toolbox as vt_mod
    monkeypatch.setattr(vt_mod.VisualToolbox, "generate_cover_prompt", _boom)
    enrich_cover_prompt(p)
    assert p.get_page("p0").visual_prompt == "cover-placeholder"
