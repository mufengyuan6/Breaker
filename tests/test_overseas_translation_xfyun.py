"""xf-yun 翻译 Provider 真实适配器测试

验证点:
1. 缺失 api_key → fail-closed 抛 ConfigurationError
2. translate 构造正确请求(POST /chat/completions, Bearer, 模型, 翻译 prompt)
3. 响应解析(取 choices[0].message.content)
4. detect_language 解析首个 token
5. 重试: 前两次失败第三次成功, 且调用了 sleep(注入空实现不真睡)
6. 与 TranslationLayer 集成可工作
"""
from __future__ import annotations

import pytest

from app.overseas.http_client import APIRequestError, ConfigurationError
from app.overseas.translation import TranslationLayer
from app.overseas.translation_xfyun import XfYunTranslationProvider

# 测试用 key（不泄露真实凭证）
_TEST_KEY = "4b27b4886803ed71f9d46a68fe564cfa:MmI4ZDFjYjhhMDQwZjBiODMyOTE4ZjQx"


@pytest.fixture(autouse=True)
def _set_test_key(monkeypatch):
    """为所有测试注入测试 key，避免依赖硬编码生产 key"""
    monkeypatch.setenv("BREAKER_XF_YUN_API_KEY", _TEST_KEY)


class FakeTransport:
    def __init__(self, responses=None, fail_times=0, fail_retryable=True):
        self.responses = list(responses or [{"choices": [{"message": {"content": "ok"}}]}])
        self.fail_times = fail_times
        self.fail_retryable = fail_retryable
        self.calls = []
        self._attempt = 0

    async def request(self, method, url, *, headers=None, params=None, json=None):
        self.calls.append({
            "method": method, "url": url,
            "headers": headers or {}, "params": params, "json": json,
        })
        self._attempt += 1
        if self._attempt <= self.fail_times:
            raise APIRequestError(f"fake fail #{self._attempt}", retryable=self.fail_retryable)
        return self.responses.pop(0)


def test_missing_api_key_raises_when_default_disabled():
    # 显式禁用默认 key 且未提供 → fail-closed
    with pytest.raises(ConfigurationError):
        XfYunTranslationProvider(config={"api_key": ""}, use_default_key=False)


def test_uses_env_when_config_missing(monkeypatch):
    """无 config key 时回退到环境变量 BREAKER_XF_YUN_API_KEY"""
    _KEY = "4b27b4886803ed71f9d46a68fe564cfa:MmI4ZDFjYjhhMDQwZjBiODMyOTE4ZjQx"
    monkeypatch.setenv("BREAKER_XF_YUN_API_KEY", _KEY)
    p = XfYunTranslationProvider(config={}, transport=FakeTransport())
    assert p.api_key == _KEY


def test_translate_builds_correct_request():
    t = FakeTransport(responses=[{"choices": [{"message": {"content": "AI cat tutorial"}}]}])
    p = XfYunTranslationProvider(config={}, transport=t)

    out = p.translate("AI猫教程", "en")

    assert out == "AI cat tutorial"
    assert len(t.calls) == 1
    c = t.calls[0]
    assert c["method"] == "POST"
    assert c["url"].endswith("/chat/completions")
    assert c["headers"]["Authorization"].startswith("Bearer ")
    assert c["json"]["model"] == "astron-code-latest"
    # 系统提示为翻译, 用户提示含目标语言
    sys_msg = c["json"]["messages"][0]["content"]
    user_msg = c["json"]["messages"][1]["content"]
    assert "translator" in sys_msg.lower()
    assert "en" in user_msg
    assert "AI猫教程" in user_msg


def test_detect_language_parses_token():
    t = FakeTransport(responses=[{"choices": [{"message": {"content": "en"}}]}])
    p = XfYunTranslationProvider(config={}, transport=t)
    assert p.detect_language("hello world") == "en"


def test_detect_language_takes_first_token_if_verbose():
    t = FakeTransport(responses=[{"choices": [{"message": {"content": "ja\n(the language is Japanese)"}}]}])
    p = XfYunTranslationProvider(config={}, transport=t)
    assert p.detect_language("こんにちは") == "ja"


def test_retry_then_success():
    sleeps = []

    async def _fake_sleep(d):
        sleeps.append(d)

    t = FakeTransport(responses=[{"choices": [{"message": {"content": "done"}}]}], fail_times=2)
    p = XfYunTranslationProvider(
        config={}, transport=t,
        async_sleep=_fake_sleep,
    )
    out = p.translate("x", "en")
    assert out == "done"
    # 失败2次 → 重试2次, 调用 async_sleep 2 次
    assert len(t.calls) == 3
    assert len(sleeps) == 2


def test_retry_exhausted_raises():
    t = FakeTransport(responses=[], fail_times=99)

    async def _no_sleep(d):
        pass

    p = XfYunTranslationProvider(
        config={}, transport=t,
        async_sleep=_no_sleep,
    )
    with pytest.raises(APIRequestError):
        p.translate("x", "en")
    assert len(t.calls) == p.max_retries


def test_integration_with_translation_layer():
    t = FakeTransport(responses=[
        {"choices": [{"message": {"content": "AI Cat Tutorial"}}]},
        {"choices": [{"message": {"content": "Learn AI cat tricks"}}]},
    ])
    provider = XfYunTranslationProvider(config={}, transport=t)
    layer = TranslationLayer(provider=provider)

    topic = {"name": "AI猫教程", "description": "学AI猫技巧", "heat": 90}
    translated = layer.translate_topic(topic, "en")
    assert translated["name"] == "AI Cat Tutorial"
    assert translated["description"] == "Learn AI cat tricks"
    assert translated["heat"] == 90  # 非文本字段保留
