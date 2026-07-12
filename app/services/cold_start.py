"""ColdStartService — 冷启动多数据多测试快速预览（Design 26）

生成3种样例（tech_demo/simple_stitch/rich_dynamic），缓存机制。
不依赖 Redis，用内存缓存+Protocol注入。
"""
from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from typing import Optional, Protocol

logger = logging.getLogger(__name__)

# Design 26 定义的3种预览类型
PREVIEW_TYPES = ["tech_demo", "simple_stitch", "rich_dynamic"]


@dataclass
class PreviewResult:
    """预览结果"""
    topic_type: str
    url: str = ""
    cached: bool = False
    generated_at: float = 0.0

    def __post_init__(self):
        self.generated_at = self.generated_at or time.time()


class QuickRenderer(Protocol):
    """快速渲染协议（测试时 Mock，生产时接 Remotion/ViMax）"""
    async def quick_render(self, topic_id: str, topic_type: str,
                           duration: int = 5) -> str: ...


class PreviewCache(Protocol):
    """预览缓存协议（测试时 Mock，生产时接 Redis）"""
    def get(self, topic_id: str, topic_type: str) -> Optional[str]: ...
    def set(self, topic_id: str, topic_type: str, url: str, ttl: int = 86400) -> None: ...


class _MemoryPreviewCache:
    """内存缓存实现"""
    def __init__(self):
        self._cache: dict[str, str] = {}

    def get(self, topic_id: str, topic_type: str) -> Optional[str]:
        return self._cache.get(f"{topic_id}:{topic_type}")

    def set(self, topic_id: str, topic_type: str, url: str, ttl: int = 86400) -> None:
        self._cache[f"{topic_id}:{topic_type}"] = url


class ColdStartService:
    """冷启动：多数据多测试快速预览（Design 26）

    功能:
    1. 为新用户生成3种样例预览
    2. 支持缓存（避免重复渲染）
    3. 快速渲染配置（Framerate=1，5s时长）

    性能优化（Design 26）:
    - 提前24小时预生成冷启动样例
    - 快速渲染使用 Framerate=1
    - 缓存 key = cold_start:{topic_id}:{topic_type}
    """

    def __init__(
        self,
        renderer: Optional[QuickRenderer] = None,
        cache: Optional[PreviewCache] = None,
    ):
        self._renderer = renderer
        self._cache = cache or _MemoryPreviewCache()

    async def generate_previews(self, topic_id: str) -> list[PreviewResult]:
        """生成3个样例预览（Design 26.1）

        Args:
            topic_id: 选题ID

        Returns:
            3个 PreviewResult，每个对应一种预览类型
        """
        previews = []
        for topic_type in PREVIEW_TYPES:
            # 检查缓存
            cached_url = self._cache.get(topic_id, topic_type)
            if cached_url:
                previews.append(PreviewResult(
                    topic_type=topic_type, url=cached_url, cached=True
                ))
                continue

            # 快速渲染
            if self._renderer:
                url = await self._renderer.quick_render(
                    topic_id, topic_type, duration=5
                )
            else:
                # 无渲染器时使用占位符
                url = f"preview://{topic_id}/{topic_type}"

            # 缓存结果
            self._cache.set(topic_id, topic_type, url, ttl=86400)
            previews.append(PreviewResult(
                topic_type=topic_type, url=url, cached=False
            ))

        logger.info("Cold start previews generated: topic=%s types=%s",
                     topic_id, [p.topic_type for p in previews])
        return previews

    def clear_cache(self, topic_id: Optional[str] = None) -> None:
        """清除缓存"""
        if isinstance(self._cache, _MemoryPreviewCache):
            if topic_id:
                keys_to_remove = [
                    k for k in self._cache._cache if k.startswith(f"{topic_id}:")
                ]
                for k in keys_to_remove:
                    del self._cache._cache[k]
            else:
                self._cache._cache.clear()
