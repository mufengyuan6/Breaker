"""IllustrationEngine → 图文 CONTENT 页面 接入测试。

验证观点配图引擎能为 CONTENT 页生成小黑风格 visual_prompt，
并保底回退（禁用 / 无 CONTENT 页 / 引擎异常）。
"""
import pytest

from app.production.image_text_project import (
    ImageTextProject, PageOutline, PageRole, PageAsset,
)
from app.production.illustration_bridge import enrich_content_illustrations


def _project() -> ImageTextProject:
    p = ImageTextProject(project_id="it_test", page_count=4, aspect_ratio="3:4")
    p.outline = [
        PageOutline(page_id="p0", role=PageRole.COVER, title="AI工具",
                    visual_prompt="cover-placeholder", order=0),
        PageOutline(page_id="p1", role=PageRole.CONTENT,
                    body="但是真正的坑在于工具太多，选择困难。", order=1),
        PageOutline(page_id="p2", role=PageRole.CONTENT,
                    body="对比之下，自动化流程把手动步骤收拢到一起。", order=2),
        PageOutline(page_id="p3", role=PageRole.CTA,
                    visual_prompt="cta-placeholder", order=3),
    ]
    return p


def test_content_pages_get_illustration_prompt():
    p = _project()
    enrich_content_illustrations(p)
    for page in p.outline:
        if page.role == PageRole.CONTENT:
            assert "小黑" in page.visual_prompt or "16:9" in page.visual_prompt
            assert page.visual_prompt != ""


def test_non_content_pages_untouched():
    p = _project()
    enrich_content_illustrations(p)
    cover = p.get_page("p0")
    cta = p.get_page("p3")
    assert cover.visual_prompt == "cover-placeholder"
    assert cta.visual_prompt == "cta-placeholder"


def test_disabled_keeps_original():
    p = _project()
    enrich_content_illustrations(p, enabled=False)
    for page in p.outline:
        if page.role == PageRole.CONTENT:
            assert page.visual_prompt == ""  # 原 outline 无 prompt


def test_no_content_pages_returns_early():
    p = ImageTextProject(project_id="it_empty")
    p.outline = [PageOutline(page_id="p0", role=PageRole.COVER, title="x")]
    # 不应抛异常
    assert enrich_content_illustrations(p) is p


def test_empty_body_returns_early():
    p = _project()
    for page in p.outline:
        if page.role == PageRole.CONTENT:
            page.body = ""
    # 不应抛异常，CONTENT 页 prompt 保持空
    enrich_content_illustrations(p)
    c1 = p.get_page("p1")
    assert c1.visual_prompt == ""


def test_engine_exception_falls_back(monkeypatch):
    p = _project()

    def _boom(*a, **k):
        raise RuntimeError("engine down")

    import app.services.illustration_engine as eng_mod
    monkeypatch.setattr(eng_mod.IllustrationEngine, "analyze_article", _boom)
    # 异常时保底：不抛、CONTENT 页 prompt 不变（此处为空）
    enrich_content_illustrations(p)
    assert p.get_page("p1").visual_prompt == ""
