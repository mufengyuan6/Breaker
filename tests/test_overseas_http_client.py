"""海外采集器真实 HTTP 适配器测试

设计验证点:
1. 凭证缺失 → fail-closed 抛 ConfigurationError(不静默返回空数据)
2. 真实 HTTP 客户端能正确构造请求(URL/Header/Params)并通过注入的
   fake transport 验证, 不触网
3. 响应按配置字段映射解析为标准结构
4. UrllibTransport 真实实现存在且接口一致(冒烟)
"""
from __future__ import annotations

import pytest

from app.overseas.http_client import (
    ConfigurationError,
    HTTPTransport,
    UrllibTransport,
    TikTokAPIClient,
    YouTubeAPIClient,
    build_overseas_collector,
)


class FakeTransport:
    """记录请求并返回预设响应(不触网)"""

    def __init__(self, response=None):
        self.calls = []
        self.response = response if response is not None else {"items": []}

    async def request(self, method, url, *, headers=None, params=None, json=None):
        self.calls.append({
            "method": method, "url": url,
            "headers": headers or {}, "params": params or {}, "json": json,
        })
        # 返回副本, 避免测试篡改
        return dict(self.response)


# ─────────────────────────────────────────────
# 1. 凭证缺失 → fail-closed
# ─────────────────────────────────────────────

def test_tiktok_client_missing_api_key_raises():
    with pytest.raises(ConfigurationError):
        TikTokAPIClient(config={})  # 无 api_key


def test_youtube_client_missing_api_key_raises():
    with pytest.raises(ConfigurationError):
        YouTubeAPIClient(config={})


def test_build_collector_without_creds_raises():
    with pytest.raises(ConfigurationError):
        build_overseas_collector("tiktok", {"enabled": True}, transport=FakeTransport())


# ─────────────────────────────────────────────
# 2. 请求构造正确(通过 fake transport 验证)
# ─────────────────────────────────────────────

def test_tiktok_get_hot_topics_request_shape():
    cfg = {
        "api_key": "tk_test_key",
        "base_url": "https://api.tiktok.example/v1",
        "endpoints": {"hot_topics": "/research/hot/topics"},
        "auth_scheme": "bearer",
        "response_items_key": "items",
    }
    t = FakeTransport(response={"items": [
        {"title": "AI cat", "heat": 92, "trend": "rising", "category": "tech",
         "play_count": 1000, "video_count": 50}
    ]})
    client = TikTokAPIClient(config=cfg, transport=t)

    import asyncio
    raw = asyncio.run(
        client.get_hot_topics(region="us", category="tech", limit=10)
    )

    # 验证请求
    assert len(t.calls) == 1
    call = t.calls[0]
    assert call["method"] == "GET"
    assert call["url"] == "https://api.tiktok.example/v1/research/hot/topics"
    assert call["headers"]["Authorization"] == "Bearer tk_test_key"
    assert call["params"]["region"] == "us"
    assert call["params"]["limit"] == 10
    # 验证响应解析
    assert raw[0]["title"] == "AI cat"
    assert raw[0]["heat"] == 92


def test_youtube_get_hot_topics_query_auth():
    cfg = {
        "api_key": "yt_key_123",
        "base_url": "https://www.googleapis.com/youtube/v3",
        "endpoints": {"hot_topics": "/videos"},
        "auth_scheme": "query",
        "auth_param": "key",
        "response_items_key": "items",
    }
    t = FakeTransport(response={"items": [
        {"title": "shorts trend", "heat": 70, "trend": "stable", "category": "ent",
         "view_count": 500, "video_count": 12}
    ]})
    client = YouTubeAPIClient(config=cfg, transport=t)

    import asyncio
    raw = asyncio.run(
        client.get_hot_topics(region="US", category="ent", limit=5)
    )
    call = t.calls[0]
    # query 方式: key 作为 URL 参数
    assert call["params"]["key"] == "yt_key_123"
    assert call["headers"].get("Authorization") is None
    assert raw[0]["title"] == "shorts trend"


# ─────────────────────────────────────────────
# 3. 字段映射可配置
# ─────────────────────────────────────────────

def test_tiktok_custom_field_mapping():
    cfg = {
        "api_key": "k",
        "base_url": "https://x.example",
        "endpoints": {"hot_topics": "/t"},
        "auth_scheme": "bearer",
        "response_items_key": "data",
        "field_map": {
            "title": "topic_name", "heat": "score", "trend": "dir",
            "category": "cat", "play_count": "plays", "video_count": "vids",
        },
    }
    t = FakeTransport(response={"data": [
        {"topic_name": "X", "score": 88, "dir": "up", "cat": "c",
         "plays": 9, "vids": 3}
    ]})
    client = TikTokAPIClient(config=cfg, transport=t)
    import asyncio
    raw = asyncio.run(
        client.get_hot_topics(region="us", category="c", limit=1)
    )
    assert raw[0]["title"] == "X"
    assert raw[0]["heat"] == 88
    assert raw[0]["trend"] == "up"


# ─────────────────────────────────────────────
# 4. 多方法端点齐全
# ─────────────────────────────────────────────

def test_tiktok_all_endpoints_configured():
    cfg = {
        "api_key": "k", "base_url": "https://x",
        "auth_scheme": "bearer", "response_items_key": "items",
        "endpoints": {
            "hot_topics": "/hot", "keyword_data": "/kw",
            "account_data": "/acc", "region_trend": "/trend",
        },
    }
    t = FakeTransport(response={"items": []})
    client = TikTokAPIClient(config=cfg, transport=t)
    import asyncio
    asyncio.run(client.get_hot_topics("us"))
    asyncio.run(client.get_keyword_data("ai"))
    asyncio.run(client.get_account_data("acc1"))
    asyncio.run(client.get_region_trend("us"))
    paths = [c["url"].split("https://x")[1] for c in t.calls]
    assert paths == ["/hot", "/kw", "/acc", "/trend"]


# ─────────────────────────────────────────────
# 5. UrllibTransport 真实实现冒烟(不与网络交互, 仅验证接口存在)
# ─────────────────────────────────────────────

def test_urllib_transport_is_http_transport():
    assert isinstance(UrllibTransport(), HTTPTransport)
