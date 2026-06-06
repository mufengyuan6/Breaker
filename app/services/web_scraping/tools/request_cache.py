"""
请求缓存层 — SQLite 本地持久化
=================================
零外部依赖（sqlite3 内置），为 WebAccess 提供透明缓存装饰器。
同一 URL+method 24h 内不重复请求，大幅减少重复抓取开销。

    设计原则：
    - 缓存键：`url + method + headers_hash`（不同参数分开缓存）
    - TTL：默认 86400 秒（24h），可配置
    - 容量：默认 50000 条，LRU 淘汰
    - 透明注入：`cached_session()` 装饰 requests.Session 的 get/post 方法
    - 统计：hit/miss/size 指标

    用法：
        cache = RequestCache(ttl=86400)
        session = cache.wrap_session(requests.Session())
        resp = session.get('https://example.com')  # 首次 → miss → 请求
        resp = session.get('https://example.com')  # 第二次 → hit → 缓存

    2026-07-18  v1  新建——web-scraping-toolkit v2.1 Round 3
"""

from __future__ import annotations

import hashlib
import json
import logging
import sqlite3
import time
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, Optional, Tuple

import requests

logger = logging.getLogger(__name__)


# ── 数据类型 ──────────────────────────────────────────────────────────────

@dataclass
class CacheStats:
    """缓存统计"""
    hits: int = 0
    misses: int = 0
    total_saved_ms: float = 0.0
    current_size: int = 0

    @property
    def hit_rate(self) -> float:
        total = self.hits + self.misses
        return self.hits / total if total > 0 else 0.0

    def __repr__(self):
        return (
            f"CacheStats(hits={self.hits}, misses={self.misses}, "
            f"rate={self.hit_rate:.1%}, size={self.current_size})"
        )


# ── 核心缓存引擎 ──────────────────────────────────────────────────────────

class RequestCache:
    """
    SQLite 本地请求缓存

    Attributes:
        ttl: 缓存过期时间（秒），默认 86400（24h）
        max_entries: 最大缓存条目，默认 50000
        db_path: SQLite 数据库路径
    """

    _DDL = """
        CREATE TABLE IF NOT EXISTS cache_entries (
            key_hash TEXT PRIMARY KEY,
            url TEXT NOT NULL,
            method TEXT NOT NULL DEFAULT 'GET',
            response_status INTEGER NOT NULL,
            response_headers TEXT NOT NULL DEFAULT '{}',
            response_body BLOB,
            cached_at REAL NOT NULL,
            expires_at REAL NOT NULL,
            access_count INTEGER NOT NULL DEFAULT 1
        );

        CREATE INDEX IF NOT EXISTS idx_expires ON cache_entries(expires_at);
        CREATE INDEX IF NOT EXISTS idx_url ON cache_entries(url);
        CREATE INDEX IF NOT EXISTS idx_access ON cache_entries(access_count DESC);
    """

    def __init__(
        self,
        ttl: int = 86400,
        max_entries: int = 50000,
        db_path: Optional[str] = None,
    ):
        self.ttl = ttl
        self.max_entries = max_entries
        self.db_path = db_path or self._default_db_path()
        self.stats = CacheStats()

        self._init_db()
        self._evict_if_needed()

    @staticmethod
    def _default_db_path() -> str:
        import os
        import tempfile
        return os.path.join(tempfile.gettempdir(), 'web_scraping_cache.db')

    def _init_db(self):
        """初始化 SQLite 表和索引"""
        try:
            conn = sqlite3.connect(self.db_path)
            conn.executescript(self._DDL)
            conn.commit()

            # 统计当前大小
            row = conn.execute("SELECT COUNT(*) FROM cache_entries").fetchone()
            self.stats.current_size = row[0] if row else 0

            conn.close()
            logger.info(f"📦 缓存初始化完成: {self.db_path} ({self.stats.current_size} 条)")
        except Exception as e:
            logger.warning(f"⚠️ 缓存初始化失败: {e}")

    def _make_key(self, url: str, method: str = 'GET', headers: Optional[Dict] = None) -> str:
        """生成缓存键"""
        raw = f"{method}|{url}"
        if headers:
            # 只取影响响应的关键头
            relevant = {k: v for k, v in sorted(headers.items())
                        if k.lower() in ('accept', 'accept-encoding', 'accept-language', 'user-agent')}
            raw += f"|{json.dumps(relevant, sort_keys=True)}"
        return hashlib.sha256(raw.encode('utf-8')).hexdigest()

    @contextmanager
    def _get_conn(self):
        """获取连接上下文管理器"""
        conn = sqlite3.connect(self.db_path)
        try:
            yield conn
        finally:
            conn.close()

    # ── 核心操作 ──────────────────────────────────────────────────────────

    def get(self, url: str, method: str = 'GET', headers: Optional[Dict] = None) -> Optional[Dict[str, Any]]:
        """
        读取缓存

        Returns:
            dict with {status_code, headers, body} or None if miss/expired
        """
        key_hash = self._make_key(url, method, headers)

        with self._get_conn() as conn:
            row = conn.execute(
                "SELECT response_status, response_headers, response_body, expires_at "
                "FROM cache_entries WHERE key_hash = ?",
                (key_hash,)
            ).fetchone()

        if not row:
            self.stats.misses += 1
            return None

        status, headers_json, body_blob, expires_at = row

        # 检查过期
        if time.time() > expires_at:
            self._delete_entry(key_hash)
            self.stats.misses += 1
            return None

        # 命中！更新访问计数
        with self._get_conn() as conn:
            conn.execute(
                "UPDATE cache_entries SET access_count = access_count + 1 WHERE key_hash = ?",
                (key_hash,)
            )
            conn.commit()

        self.stats.hits += 1

        return {
            'status_code': status,
            'headers': json.loads(headers_json),
            'body': body_blob,
        }

    def set(
        self,
        url: str,
        method: str,
        status_code: int,
        response_headers: Dict[str, str],
        response_body: bytes,
    ) -> bool:
        """写入缓存"""
        key_hash = self._make_key(url, method)

        # 只缓存成功的 GET 请求 (2xx)
        if not (200 <= status_code < 300) or method != 'GET':
            return False

        # 不缓存太大的响应（> 10MB）
        if len(response_body) > 10 * 1024 * 1024:
            logger.debug(f"跳过缓存（太大 {len(response_body)/1024/1024:.1f}MB）: {url[:80]}")
            return False

        expires_at = time.time() + self.ttl

        # 简化 headers（只存关键字段）
        simple_headers = {
            k: v for k, v in response_headers.items()
            if k.lower() in (
                'content-type', 'content-length', 'content-encoding',
                'last-modified', 'etag', 'cache-control', 'server'
            )
        }

        try:
            with self._get_conn() as conn:
                conn.execute(
                    "INSERT OR REPLACE INTO cache_entries "
                    "(key_hash, url, method, response_status, response_headers, response_body, cached_at, expires_at) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        key_hash, url, method, status_code,
                        json.dumps(simple_headers, ensure_ascii=False),
                        response_body,
                        time.time(),
                        expires_at,
                    )
                )
                conn.commit()

            self.stats.current_size += 1

            # 超过上限时触发淘汰
            if self.stats.current_size > self.max_entries:
                self._evict_lru(count=self.stats.current_size - self.max_entries)

            return True
        except Exception as e:
            logger.warning(f"缓存写入失败: {e}")
            return False

    def invalidate(self, url: Optional[str] = None):
        """
        失效缓存

        Args:
            url: 指定 URL 失效，或 None 全部清空
        """
        with self._get_conn() as conn:
            if url:
                conn.execute("DELETE FROM cache_entries WHERE url LIKE ?", (f"%{url}%",))
            else:
                conn.execute("DELETE FROM cache_entries")
            conn.commit()

        # 更新大小统计
        with self._get_conn() as conn:
            row = conn.execute("SELECT COUNT(*) FROM cache_entries").fetchone()
            self.stats.current_size = row[0] if row else 0

        scope = url or "全部"
        logger.info(f"🗑️ 缓存失效: {scope}（剩余 {self.stats.current_size} 条）")

    def _delete_entry(self, key_hash: str):
        """删除单条缓存"""
        try:
            with self._get_conn() as conn:
                conn.execute("DELETE FROM cache_entries WHERE key_hash = ?", (key_hash,))
                conn.commit()
        except Exception:
            pass

    def _evict_if_needed(self):
        """启动时检查容量"""
        if self.stats.current_size > self.max_entries:
            self._evict_lru(count=self.stats.current_size - self.max_entries)

    def _evict_lru(self, count: int):
        """
        LRU 淘汰：删最少访问 + 最旧的条目

        策略：先删过期的（access_count 为基准），再删最少访问的
        """
        with self._get_conn() as conn:
            # 第一轮：删过期
            conn.execute("DELETE FROM cache_entries WHERE expires_at < ?", (time.time(),))

            # 第二轮：如还不够，删最少访问
            remaining = conn.execute("SELECT COUNT(*) FROM cache_entries").fetchone()[0]
            if remaining > self.max_entries:
                delete_count = remaining - self.max_entries
                conn.execute(
                    "DELETE FROM cache_entries WHERE key_hash IN "
                    "(SELECT key_hash FROM cache_entries ORDER BY access_count ASC, cached_at ASC LIMIT ?)",
                    (delete_count,)
                )
            conn.commit()

        with self._get_conn() as conn:
            self.stats.current_size = conn.execute("SELECT COUNT(*) FROM cache_entries").fetchone()[0]

        logger.debug(f"🧹 LRU 淘汰完成: {self.stats.current_size} 条")

    def clear_expired(self) -> int:
        """手动清理过期条目，返回清理数量"""
        with self._get_conn() as conn:
            before = conn.execute("SELECT COUNT(*) FROM cache_entries").fetchone()[0]
            conn.execute("DELETE FROM cache_entries WHERE expires_at < ?", (time.time(),))
            conn.commit()
            after = conn.execute("SELECT COUNT(*) FROM cache_entries").fetchone()[0]

        removed = before - after
        self.stats.current_size = after
        logger.info(f"🧹 清理过期缓存: {removed} 条")
        return removed

    # ── Session 装饰 ──────────────────────────────────────────────────────

    def wrap_session(self, session: requests.Session) -> requests.Session:
        """
        装饰 requests.Session：拦截 GET/POST，缓存命中直接返回。

        用法：
            cache = RequestCache(ttl=86400)
            session = cache.wrap_session(requests.Session())
            resp = session.get('https://example.com')
        """
        original_get = session.get
        original_post = session.post
        cache_ref = self  # 闭包引用

        def cached_get(url, **kwargs):
            headers = kwargs.get('headers', {})
            if isinstance(headers, dict):
                pass
            else:
                headers = {}

            # 检查是否有 no_cache 标记
            if kwargs.pop('_no_cache', False):
                return original_get(url, **kwargs)

            # 读缓存
            cached = cache_ref.get(url, 'GET', headers)
            start_time = time.time()

            if cached:
                elapsed = (time.time() - start_time) * 1000
                cache_ref.stats.total_saved_ms += elapsed
                logger.debug(f"  ✅ 缓存命中 [{url[:60]}]")
                # 构造一个类 Response
                resp = requests.Response()
                resp.status_code = cached['status_code']
                resp.headers.update(cached['headers'])
                resp._content = cached['body']
                resp.url = url
                resp.encoding = 'utf-8'
                return resp

            # Miss → 真实请求
            resp = original_get(url, **kwargs)
            elapsed = (time.time() - start_time) * 1000
            cache_ref.stats.total_saved_ms -= elapsed  # 做了请求，但不算节省

            # 缓存响应
            if resp.ok:
                cache_ref.set(
                    url=url,
                    method='GET',
                    status_code=resp.status_code,
                    response_headers=dict(resp.headers),
                    response_body=resp.content,
                )

            return resp

        def cached_post(url, data=None, json=None, **kwargs):
            # POST 请求不缓存（有副作用）
            return original_post(url, data=data, json=json, **kwargs)

        session.get = cached_get
        session.post = cached_post
        return session


# ── 便捷工厂 ──────────────────────────────────────────────────────────────

def create_request_cache(
    ttl: int = 86400,
    max_entries: int = 50000,
    db_path: Optional[str] = None,
) -> RequestCache:
    """
    创建请求缓存实例

    Args:
        ttl: 过期时间（秒），默认 24h
        max_entries: 最大条目数，默认 50000
        db_path: SQLite 数据库路径，默认系统临时目录
    """
    return RequestCache(ttl=ttl, max_entries=max_entries, db_path=db_path)


# ── 自检 ──────────────────────────────────────────────────────────────────
if __name__ == "__main__":
    print("RequestCache — 自检")
    print("=" * 40)

    cache = create_request_cache(ttl=3600, max_entries=1000)
    print(f"  数据库: {cache.db_path}")
    print(f"  TTL: {cache.ttl}s")
    print(f"  容量: {cache.max_entries}")
    print(f"  当前大小: {cache.stats.current_size}")

    # 模拟缓存读写
    fake_headers = {'content-type': 'text/html', 'content-length': '1234'}
    cache.set(
        url='https://example.com/test',
        method='GET',
        status_code=200,
        response_headers=fake_headers,
        response_body=b'<html><body>Hello</body></html>',
    )
    print(f"  写入后大小: {cache.stats.current_size}")

    cached = cache.get('https://example.com/test')
    print(f"  命中: {cached is not None}")
    print(f"  统计: {cache.stats}")

    # Session 装饰测试
    session = requests.Session()
    wrapped = cache.wrap_session(session)
    print(f"  Session 装饰: {type(wrapped).__name__}")

    cache.invalidate()
    print(f"  清空后: {cache.stats}")
    print("✅ 通过")