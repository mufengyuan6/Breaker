"""CopyComplianceGuard — fail-closed 合规闸 v5.1"""

import pytest

from app.harness.copy_compliance import (
    ComplianceBlockedError,
    CopyComplianceGuard,
)


class TestCopyComplianceGuard:
    def test_pass_clean_text(self):
        guard = CopyComplianceGuard(lexicon={
            "categories": {
                "ad_absolute": ["国家级"],
                "medical_beauty": ["包治"],
                "finance_promise": ["稳赚"],
            },
            "platforms": {
                "xiaohongshu": {"max_title_chars": 20, "max_body_chars": 1000},
            },
        })
        r = guard.check("今天分享3个学习小技巧", platform="xiaohongshu", title="学习笔记")
        assert r["pass"] is True
        assert r["hits"] == []
        assert r["block_skip"] is False

    def test_hit_medical_high_block(self):
        guard = CopyComplianceGuard(lexicon={
            "categories": {"medical_beauty": ["包治"], "ad_absolute": []},
            "platforms": {},
        })
        r = guard.check("这个方法包治一切", title="神药")
        assert r["pass"] is False
        assert r["block_skip"] is True
        assert any(h["term"] == "包治" for h in r["hits"])

    def test_hit_finance_high(self):
        guard = CopyComplianceGuard(lexicon={
            "categories": {"finance_promise": ["稳赚"], "ad_absolute": []},
            "platforms": {},
        })
        r = guard.check("跟我一起稳赚不赔", title="理财")
        assert r["pass"] is False
        assert r["block_skip"] is True

    def test_ad_absolute_medium_allows_rewrite(self):
        guard = CopyComplianceGuard(lexicon={
            "categories": {"ad_absolute": ["国家级"], "medical_beauty": []},
            "platforms": {},
        })
        r = guard.check("采用国家级工艺", title="好物")
        assert r["pass"] is False
        assert r["block_skip"] is False
        assert r["allow_rewrite"] is True

    def test_title_length_limit(self):
        guard = CopyComplianceGuard(lexicon={
            "categories": {},
            "platforms": {"xiaohongshu": {"max_title_chars": 5}},
        })
        r = guard.check("正文", platform="xiaohongshu", title="这是一个很长的标题")
        assert r["pass"] is False
        assert any(h["term"] == "title_length" for h in r["hits"])

    def test_external_contact_xiaohongshu(self):
        guard = CopyComplianceGuard(lexicon={
            "categories": {},
            "platforms": {
                "xiaohongshu": {"require_no_external_contact": True},
            },
        })
        r = guard.check("加我微信详聊", platform="xiaohongshu", title="笔记")
        assert r["pass"] is False
        assert any(h["term"] == "微信" for h in r["hits"])

    def test_lexicon_missing_require_manual_ack(self):
        guard = CopyComplianceGuard(lexicon_path="/nonexistent/lexicon.yaml")
        assert guard.lexicon_loaded is False
        r = guard.check("普通文案", title="标题")
        assert r["pass"] is False
        assert r["require_manual_ack"] is True
        assert r["block_skip"] is True

    def test_assert_pass_or_raise(self):
        guard = CopyComplianceGuard(lexicon={
            "categories": {"medical_beauty": ["根治"]},
            "platforms": {},
        })
        r = guard.check("根治问题", title="t")
        with pytest.raises(ComplianceBlockedError) as ei:
            guard.assert_pass_or_raise(r)
        assert ei.value.hits

    def test_assert_pass_clean(self):
        guard = CopyComplianceGuard(lexicon={"categories": {}, "platforms": {}})
        r = guard.check("干净文案", title="ok")
        guard.assert_pass_or_raise(r)  # no raise

    def test_load_real_yaml_if_present(self):
        """仓库内 configs/compliance_lexicon.yaml 可加载"""
        guard = CopyComplianceGuard(lexicon_path="configs/compliance_lexicon.yaml")
        if guard.lexicon_loaded:
            r = guard.check("稳赚秘籍", title="理财")
            assert r["pass"] is False
