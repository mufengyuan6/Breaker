"""CopyProject — v5.1 出口包"""

from app.production.copy_project import CopyProject
from app.production.image_text_project import CopyPack


class TestCopyProject:
    def test_export_pack_schema(self):
        proj = CopyProject(
            project_id="cp_1",
            topic_id="t1",
            platform="xiaohongshu",
            template_id="xhs_pain_method_cta",
            content_md="## 正文\n\n内容",
            pack=CopyPack(
                title="主标题",
                title_variants=["主标题", "备选"],
                content="## 正文\n\n内容",
                tags=["#笔记"],
                cta="点赞",
                cover_text="封面字",
                cover_text_variants=["封面字"],
                tone="种草风",
                compliance={"pass": True},
            ),
        )
        pack = proj.export_pack()
        assert pack["content_type"] == "text"
        assert pack["title"] == "主标题"
        assert pack["title_variants"] == ["主标题", "备选"]
        assert pack["content"] == "## 正文\n\n内容"
        assert pack["template_id"] == "xhs_pain_method_cta"
        assert pack["project_id"] == "cp_1"
        assert pack["compliance"]["pass"] is True

    def test_export_title_fallback_from_variants(self):
        proj = CopyProject(
            project_id="cp_2",
            pack=CopyPack(title="", title_variants=["变体A"]),
        )
        pack = proj.export_pack()
        assert pack["title"] == "变体A"

    def test_card_pages_in_export(self):
        proj = CopyProject(
            project_id="cp_3",
            card_pages=[{"page_id": "card_0", "status": "ready"}],
        )
        pack = proj.export_pack()
        assert pack["card_pages"][0]["page_id"] == "card_0"

    def test_log_and_to_dict(self):
        proj = CopyProject(project_id="cp_4")
        proj.log_generation("C-1", {"template_id": "x"})
        d = proj.to_dict()
        assert d["project_id"] == "cp_4"
        assert len(proj.generation_log) == 1
