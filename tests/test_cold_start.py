"""ColdStartService 测试"""
from __future__ import annotations

import pytest

from app.services.cold_start import ColdStartService, PreviewResult, PREVIEW_TYPES


class MockRenderer:
    async def quick_render(self, topic_id, topic_type, duration=5):
        return f"https://cdn.example.com/{topic_id}/{topic_type}.mp4"


class MockCache:
    def __init__(self):
        self._store = {}

    def get(self, topic_id, topic_type):
        return self._store.get(f"{topic_id}:{topic_type}")

    def set(self, topic_id, topic_type, url, ttl=86400):
        self._store[f"{topic_id}:{topic_type}"] = url


@pytest.fixture
def service():
    return ColdStartService(renderer=MockRenderer())


@pytest.fixture
def service_with_cache():
    cache = MockCache()
    return ColdStartService(renderer=MockRenderer(), cache=cache), cache


class TestGeneratePreviews:

    @pytest.mark.asyncio
    async def test_generates_three_previews(self, service):
        previews = await service.generate_previews("topic1")
        assert len(previews) == 3
        types = [p.topic_type for p in previews]
        assert types == PREVIEW_TYPES

    @pytest.mark.asyncio
    async def test_preview_urls_populated(self, service):
        previews = await service.generate_previews("topic1")
        for p in previews:
            assert p.url != ""
            assert "topic1" in p.url

    @pytest.mark.asyncio
    async def test_first_generation_not_cached(self, service):
        previews = await service.generate_previews("topic1")
        assert all(not p.cached for p in previews)

    @pytest.mark.asyncio
    async def test_second_generation_uses_cache(self, service):
        await service.generate_previews("topic1")
        previews = await service.generate_previews("topic1")
        assert all(p.cached for p in previews)


class TestWithCustomCache:

    @pytest.mark.asyncio
    async def test_custom_cache_used(self, service_with_cache):
        service, cache = service_with_cache
        await service.generate_previews("topic1")
        # 缓存中应有3条
        assert len(cache._store) == 3

    @pytest.mark.asyncio
    async def test_cache_hit_returns_cached_url(self, service_with_cache):
        service, cache = service_with_cache
        first = await service.generate_previews("topic1")
        second = await service.generate_previews("topic1")
        for a, b in zip(first, second):
            assert a.url == b.url
            assert b.cached is True


class TestNoRenderer:

    @pytest.mark.asyncio
    async def test_placeholder_url_without_renderer(self):
        service = ColdStartService()
        previews = await service.generate_previews("topic1")
        for p in previews:
            assert p.url.startswith("preview://")


class TestClearCache:

    @pytest.mark.asyncio
    async def test_clear_specific_topic(self, service):
        await service.generate_previews("topic1")
        await service.generate_previews("topic2")
        service.clear_cache("topic1")
        previews = await service.generate_previews("topic1")
        assert all(not p.cached for p in previews)

    @pytest.mark.asyncio
    async def test_clear_all_cache(self, service):
        await service.generate_previews("topic1")
        service.clear_cache()
        previews = await service.generate_previews("topic1")
        assert all(not p.cached for p in previews)
