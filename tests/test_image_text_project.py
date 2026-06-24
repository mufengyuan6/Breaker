"""ImageTextProject / PageOutline / CopyPack — v5.1"""

from app.production.image_text_project import (
    CopyPack,
    ImageTextProject,
    PageAsset,
    PageOutline,
    PageRole,
)


class TestPageOutline:
    def test_to_dict(self):
        p = PageOutline(
            page_id="p0",
            role=PageRole.COVER,
            title="封面",
            body="hook",
            visual_prompt="bold cover",
            text_on_image="砸脸字",
            order=0,
        )
        d = p.to_dict()
        assert d["page_id"] == "p0"
        assert d["role"] == "cover"
        assert d["text_on_image"] == "砸脸字"


class TestPageAsset:
    def test_to_dict(self):
        a = PageAsset(page_id="p1", image_url="mock://x.png", status="ready", seed=1)
        d = a.to_dict()
        assert d["status"] == "ready"
        assert d["image_url"] == "mock://x.png"


class TestCopyPack:
    def test_to_dict_defaults(self):
        pack = CopyPack(title="t1", caption="body", tags=["#a"], cta="收藏")
        d = pack.to_dict()
        assert d["title"] == "t1"
        assert d["tags"] == ["#a"]
        assert d["compliance"] == {}


class TestImageTextProject:
    def _project(self) -> ImageTextProject:
        return ImageTextProject(
            project_id="it_demo",
            topic_id="t1",
            platform="xiaohongshu",
            page_count=4,
            outline=[
                PageOutline(page_id="p0", role=PageRole.COVER, title="封面", order=0),
                PageOutline(page_id="p1", role=PageRole.CONTENT, title="点1", order=1),
                PageOutline(page_id="p2", role=PageRole.CONTENT, title="点2", order=2),
                PageOutline(page_id="p3", role=PageRole.CTA, title="CTA", order=3),
            ],
        )

    def test_get_page(self):
        proj = self._project()
        assert proj.get_page("p1").title == "点1"
        assert proj.get_page("missing") is None

    def test_all_pages_ready_false_until_assets(self):
        proj = self._project()
        assert proj.all_pages_ready() is False
        for p in proj.outline:
            proj.set_asset(PageAsset(page_id=p.page_id, status="ready", image_url="u"))
        assert proj.all_pages_ready() is True

    def test_cover_ready(self):
        proj = self._project()
        assert proj.cover_ready() is False
        proj.set_asset(PageAsset(page_id="p0", status="ready", image_url="cover.png"))
        assert proj.cover_ready() is True

    def test_export_pack_schema(self):
        proj = self._project()
        proj.style_anchor_url = "anchor.png"
        proj.set_asset(PageAsset(page_id="p0", status="ready", image_url="c.png"))
        proj.copy_pack = CopyPack(
            title="标题",
            title_variants=["标题", "变体2"],
            caption="配文",
            tags=["#干货"],
            cta="收藏",
            cover_text="砸脸",
            compliance={"pass": True},
        )
        pack = proj.export_pack()
        assert pack["content_type"] == "image_text"
        assert pack["platform"] == "xiaohongshu"
        assert pack["aspect_ratio"] == "3:4"
        assert pack["style_anchor_url"] == "anchor.png"
        assert len(pack["pages"]) == 4
        assert pack["pages"][0]["page_id"] == "p0"
        assert pack["caption"] == "配文"
        assert pack["title_variants"] == ["标题", "变体2"]
        assert pack["project_id"] == "it_demo"

    def test_log_generation(self):
        proj = self._project()
        proj.log_generation("IT-2", {"pages": 4})
        assert len(proj.generation_log) == 1
        assert proj.generation_log[0]["stage"] == "IT-2"

    def test_to_dict(self):
        proj = self._project()
        d = proj.to_dict()
        assert d["project_id"] == "it_demo"
        assert len(d["outline"]) == 4
