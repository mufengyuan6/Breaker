"""适配器弹性测试（grill-me G2）

覆盖:
1. request_with_retry: 前 N 次失败(可重试)后成功 → 调用 N+1 次
2. 尊重 Retry-After（取 max(退避, Retry-After)）
3. 不可重试错误（4xx）立即抛出，不重试
4. 重试耗尽后抛出最后一个错误
5. BaseAPIClient 复用重试（TikTokAPIClient 集成）
6. UrllibTransport: 429/5xx 置 retryable=True 并解析 Retry-After
"""
from __future__ import annotations

import asyncio
import urllib.error
import urllib.request

import pytest

from app.overseas.http_client import (
    APIRequestError,
    UrllibTransport,
    TikTokAPIClient,
)
from app.overseas.retry import request_with_retry


class FlakyTransport:
    """测试用传输：前 fail_times 次抛 retryable 错误，之后返回响应"""
    def __init__(self, response, fail_times=0, retryable=True):
        self.response = response
        self.fail_times = fail_times
        self.retryable = retryable
        self.calls = 0

    async def request(self, *args, **kwargs):
        self.calls += 1
        if self.calls <= self.fail_times:
            raise APIRequestError(f"transient #{self.calls}", retryable=self.retryable)
        return self.response


async def _noop_sleep(_d: float):
    return None


# ─────────────────────────────────────────────
# 1. 失败后成功
# ─────────────────────────────────────────────

async def test_retry_then_success():
    t = FlakyTransport({"items": []}, fail_times=2)
    sleeps = []
    async def rec_sleep(d):
        sleeps.append(d)

    res = await request_with_retry(
        lambda: t.request("GET", "u"),
        max_retries=3, backoff_base=0.5, sleep=rec_sleep,
    )
    assert res == {"items": []}
    assert t.calls == 3
    assert len(sleeps) == 2  # 两次失败后各退避一次


# ─────────────────────────────────────────────
# 2. 尊重 Retry-After
# ─────────────────────────────────────────────

async def test_retry_after_honored():
    class RetryAfterTransport:
        def __init__(self):
            self.calls = 0
        async def request(self, *a, **k):
            self.calls += 1
            if self.calls == 1:
                raise APIRequestError("rate limited", retryable=True, retry_after=5)
            return {"ok": True}

    sleeps = []
    async def rec_sleep(d):
        sleeps.append(d)

    inst = RetryAfterTransport()
    await request_with_retry(
        lambda: inst.request(),
        max_retries=2, backoff_base=0.5, sleep=rec_sleep,
    )
    # 退避应为 max(0.5, 5) = 5
    assert sleeps == [5.0]


# ─────────────────────────────────────────────
# 3. 不可重试 → 立即抛出
# ─────────────────────────────────────────────

async def test_non_retryable_raises_immediately():
    t = FlakyTransport({"items": []}, fail_times=1, retryable=False)
    with pytest.raises(APIRequestError):
        await request_with_retry(lambda: t.request("GET", "u"), max_retries=3)
    assert t.calls == 1  # 未重试


# ─────────────────────────────────────────────
# 4. 重试耗尽
# ─────────────────────────────────────────────

async def test_exhausted_raises_last():
    t = FlakyTransport({"items": []}, fail_times=99, retryable=True)
    with pytest.raises(APIRequestError):
        await request_with_retry(lambda: t.request("GET", "u"), max_retries=3)
    assert t.calls == 3


# ─────────────────────────────────────────────
# 5. BaseAPIClient（TikTok）复用重试
# ─────────────────────────────────────────────

def test_base_client_uses_retry():
    t = FlakyTransport({"items": [{"title": "x"}]}, fail_times=2, retryable=True)
    client = TikTokAPIClient(
        config={"api_key": "k", "base_url": "https://x"},
        transport=t, retry_sleep=_noop_sleep,
    )
    items = asyncio.run(client.get_hot_topics("us"))
    assert items[0]["title"] == "x"
    assert t.calls == 3


# ─────────────────────────────────────────────
# 6. UrllibTransport 分类 retryable + Retry-After
# ─────────────────────────────────────────────

def test_urllib_transport_marks_503_retryable(monkeypatch):
    class FakeResp:
        def __enter__(self):
            return self
        def __exit__(self, *a):
            return False
        def read(self):
            return b""

    def fake_urlopen(req, timeout=None):
        raise urllib.error.HTTPError(
            req.full_url, 503, "Service Unavailable",
            {"Retry-After": "7"}, None,
        )

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    transport = UrllibTransport(timeout=1)
    with pytest.raises(APIRequestError) as exc:
        asyncio.run(transport.request("GET", "http://example.invalid/x"))
    assert exc.value.retryable is True
    assert exc.value.retry_after == 7.0


def test_urllib_transport_4xx_not_retryable(monkeypatch):
    def fake_urlopen(req, timeout=None):
        raise urllib.error.HTTPError(
            req.full_url, 400, "Bad Request", {}, None
        )

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    transport = UrllibTransport(timeout=1)
    with pytest.raises(APIRequestError) as exc:
        asyncio.run(transport.request("GET", "http://example.invalid/x"))
    assert exc.value.retryable is False
