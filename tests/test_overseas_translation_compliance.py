"""翻译层 & 合规过滤器测试"""
from __future__ import annotations

import pytest

from app.overseas.translation import TranslationLayer, TranslationProvider
from app.overseas.compliance import ComplianceFilter, ComplianceResult, ComplianceViolation


# ─── Mock Translation Provider ──────────────────

class MockProvider:
    """内存 Mock: en→加 [EN], ja→加 [JA], 其余原样返回"""
    def __init__(self):
        self.calls = []

    def translate(self, text: str, target_lang: str, source_lang: str = "auto") -> str:
        self.calls.append((text, target_lang, source_lang))
        if target_lang == "en":
            return f"[EN]{text}"
        if target_lang == "ja":
            return f"[JA]{text}"
        return text

    def detect_language(self, text: str) -> str:
        if any("\u4e00" <= c <= "\u9fff" for c in text):
            return "zh"
        return "en"


# ─── TranslationLayer ───────────────────────────

def test_translate_with_provider():
    p = MockProvider()
    tl = TranslationLayer(provider=p)
    assert tl.translate("你好", "en") == "[EN]你好"
    assert p.calls == [("你好", "en", "auto")]


def test_translate_without_provider_returns_original():
    tl = TranslationLayer(provider=None)
    assert tl.translate("你好", "en") == "你好"


def test_translate_batch():
    p = MockProvider()
    tl = TranslationLayer(provider=p)
    out = tl.translate_batch(["猫", "狗"], "en")
    assert out == ["[EN]猫", "[EN]狗"]


def test_translate_batch_partial_failure_keeps_original():
    class FlakyProvider:
        def translate(self, text, target_lang, source_lang="auto"):
            if text == "坏":
                raise RuntimeError("boom")
            return f"[OK]{text}"
        def detect_language(self, text):
            return "zh"

    tl = TranslationLayer(provider=FlakyProvider())
    out = tl.translate_batch(["好", "坏", "行"], "en")
    assert out == ["[OK]好", "坏", "[OK]行"]


def test_detect_language():
    p = MockProvider()
    tl = TranslationLayer(provider=p)
    assert tl.detect_language("hello") == "en"
    assert tl.detect_language("你好") == "zh"


def test_detect_language_no_provider_returns_auto():
    tl = TranslationLayer(provider=None)
    assert tl.detect_language("hello") == "auto"


def test_translate_topic_translates_text_fields():
    p = MockProvider()
    tl = TranslationLayer(provider=p)
    topic = {"name": "猫", "description": "可爱", "score": 0.9, "extra": 42}
    out = tl.translate_topic(topic, "en")
    assert out["name"] == "[EN]猫"
    assert out["description"] == "[EN]可爱"
    assert out["score"] == 0.9  # 非文本字段不动


def test_localize_script():
    p = MockProvider()
    tl = TranslationLayer(provider=p)
    script = {"lines": ["第一行", "第二行"], "duration": 30}
    out = tl.localize_script(script, "ja")
    assert out["lines"] == ["[JA]第一行", "[JA]第二行"]
    assert out["duration"] == 30


def test_translate_batch_no_provider():
    tl = TranslationLayer(provider=None)
    assert tl.translate_batch(["a", "b"], "en") == ["a", "b"]


# ─── ComplianceFilter ───────────────────────────

def _content(**overrides) -> dict:
    base = {
        "title": "Fun cat video",
        "description": "Cute kittens playing",
        "tags": ["pets", "fun"],
        "has_ai_label": True,
        "collects_personal_data": False,
    }
    base.update(overrides)
    return base


def test_compliant_content_us():
    cf = ComplianceFilter()
    r = cf.check(_content(), "us")
    assert r.compliant is True
    assert r.violations == []


def test_us_missing_ai_label_reject():
    cf = ComplianceFilter()
    r = cf.check(_content(has_ai_label=False), "us")
    assert r.compliant is False
    assert any(v.rule == "ai_label" for v in r.violations)


def test_eu_gdpr_rejects_personal_data_without_consent():
    cf = ComplianceFilter()
    r = cf.check(_content(collects_personal_data=True, has_consent=False), "eu")
    assert r.compliant is False
    assert any(v.rule == "gdpr_consent" for v in r.violations)


def test_eu_gdpr_allows_with_consent():
    cf = ComplianceFilter()
    r = cf.check(_content(collects_personal_data=True, has_consent=True), "eu")
    # may have ai_label issue, but no gdpr
    assert not any(v.rule == "gdpr_consent" for v in r.violations)


def test_gulf_dress_code_violation():
    cf = ComplianceFilter()
    r = cf.check(_content(title="Summer bikini try-on"), "gulf")
    assert r.compliant is False
    assert any(v.rule == "dress_code" for v in r.violations)


def test_gulf_religion_violation():
    cf = ComplianceFilter()
    r = cf.check(_content(description="Learn from the quran"), "gulf")
    assert r.compliant is False
    assert any(v.rule == "religion" for v in r.violations)


def test_profanity_any_market():
    cf = ComplianceFilter()
    r = cf.check(_content(title="Drug dealing 101"), "us")
    assert r.compliant is False
    assert any(v.rule == "profanity" for v in r.violations)


def test_unknown_market_fail_closed():
    cf = ComplianceFilter(fail_closed=True)
    r = cf.check(_content(), "mars")
    assert r.compliant is False
    assert any(v.rule == "unknown_market" for v in r.violations)


def test_unknown_market_fail_open():
    cf = ComplianceFilter(fail_closed=False)
    r = cf.check(_content(), "mars")
    assert r.compliant is True


def test_sea_market_no_ai_label_ok():
    cf = ComplianceFilter()
    r = cf.check(_content(has_ai_label=False), "sea")
    assert not any(v.rule == "ai_label" for v in r.violations)


def test_is_compliant_shorthand():
    cf = ComplianceFilter()
    assert cf.is_compliant(_content(), "us") is True
    assert cf.is_compliant(_content(has_ai_label=False), "us") is False


def test_compliance_result_messages():
    r = ComplianceResult(market="us", compliant=False,
                         violations=[ComplianceViolation("ai_label", "us", "reject", "no label")])
    assert r.messages == ["no label"]


def test_custom_config_overrides_blocklists():
    cf = ComplianceFilter(config={
        "dress_blocklist": {"gulf": ["forbidden_word"]},
        "ai_label_required": {"gulf": False},
    })
    # custom blocklist: "bikini" no longer blocked
    r = cf.check(_content(title="bikini try-on"), "gulf")
    assert not any(v.rule == "dress_code" and "bikini" in v.message for v in r.violations)
    # custom blocklist: "forbidden_word" is blocked
    r2 = cf.check(_content(title="check forbidden_word here"), "gulf")
    assert any(v.rule == "dress_code" and "forbidden_word" in v.message for v in r2.violations)


def test_script_list_text_scanned():
    cf = ComplianceFilter()
    r = cf.check(_content(script=["line one", "bikini is fun"]), "gulf")
    assert r.compliant is False
    assert any(v.rule == "dress_code" for v in r.violations)


def test_visual_tags_scanned():
    cf = ComplianceFilter()
    r = cf.check(_content(visual_tags=["bikini", "summer"]), "gulf")
    assert r.compliant is False
