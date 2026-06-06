"""Translation 多语言翻译层测试"""
from __future__ import annotations

import pytest

from app.overseas.translation import TranslationLayer, TranslationProvider


class MockProvider:
    """Mock 翻译服务"""
    def __init__(self):
        self.calls = []

    def translate(self, text: str, target_lang: str, source_lang: str = "auto") -> str:
        self.calls.append((text, target_lang, source_lang))
        # 简单规则: 返回 "[lang] text"
        return f"[{target_lang}] {text}"

    def detect_language(self, text: str) -> str:
        self.calls.append(("detect", text))
        if "你好" in text:
            return "zh"
        return "en"


def test_translate_without_provider_returns_original():
    layer = TranslationLayer(provider=None)
    result = layer.translate("hello world", target_lang="fr")
    assert result == "hello world"


def test_translate_with_provider():
    provider = MockProvider()
    layer = TranslationLayer(provider=provider)
    result = layer.translate("cat", target_lang="fr", source_lang="en")
    assert result == "[fr] cat"
    assert provider.calls[0] == ("cat", "fr", "en")


def test_translate_batch_all_success():
    provider = MockProvider()
    layer = TranslationLayer(provider=provider)
    texts = ["a", "b", "c"]
    results = layer.translate_batch(texts, target_lang="de")
    assert results == ["[de] a", "[de] b", "[de] c"]
    assert len(provider.calls) == 3


def test_translate_batch_partial_failure_keeps_original():
    class FailProvider:
        def translate(self, text, target, source):
            if text == "bad":
                raise RuntimeError("fail")
            return f"[{target}] {text}"
        def detect_language(self, text):
            return "en"

    layer = TranslationLayer(provider=FailProvider())
    results = layer.translate_batch(["good", "bad", "ok"], target_lang="jp")
    assert results == ["[jp] good", "bad", "[jp] ok"]


def test_detect_language_without_provider():
    layer = TranslationLayer(provider=None)
    assert layer.detect_language("any") == "auto"


def test_detect_language_with_provider():
    provider = MockProvider()
    layer = TranslationLayer(provider=provider)
    lang = layer.detect_language("你好世界")
    assert lang == "zh"


def test_translate_topic():
    provider = MockProvider()
    layer = TranslationLayer(provider=provider)
    topic = {
        "name": "cat",
        "description": " cute animal",
        "title": " cat videos",
        "heat_score": 80,
        "extra": {"nested": "value"},
    }
    translated = layer.translate_topic(topic, target_lang="ar")
    assert translated["name"] == "[ar] cat"
    assert translated["description"] == "[ar]  cute animal"
    assert translated["title"] == "[ar]  cat videos"
    assert translated["heat_score"] == 80  # 非文本字段不变
    assert translated["extra"]["nested"] == "value"


def test_localize_script():
    provider = MockProvider()
    layer = TranslationLayer(provider=provider)
    script = {
        "lines": ["line1", "line2"],
        "duration": 30,
        "extra": "stay",
    }
    localized = layer.localize_script(script, target_lang="es")
    assert localized["lines"] == ["[es] line1", "[es] line2"]
    assert localized["duration"] == 30
    assert localized["extra"] == "stay"