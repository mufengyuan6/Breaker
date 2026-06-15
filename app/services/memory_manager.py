"""MemoryManager — 三级记忆管理器（v3 新增，P1）

Design_v3 §2.7:
- 短期记忆（Redis，TTL 7天）：Session 行为 + 即时反馈 + LLM 缓存
- 长期记忆（MySQL，持久化）：风格演化 + 反馈历史 + 赛道偏好 + 知识
- 语义记忆（MVP: MySQL FULLTEXT）：选题去重 + 相似搜索

用法:
    mm = MemoryManager(redis_client=r, db_session=db)
    mm.save_short_term(user_id, "session_behavior", data)
    mm.save_long_term(user_id, "feedback_history", data)
    similar = mm.search_similar("AI 工具评测选题", "knowledge", threshold=0.7)
"""

from __future__ import annotations

import json
from datetime import datetime
from typing import Any, Dict, List, Optional

import logging

logger = logging.getLogger(__name__)


class MemoryManager:
    """三级记忆管理器

    短期记忆（Redis，TTL 7天）：Session 行为 + 即时反馈 + LLM 缓存
    长期记忆（MySQL，持久化）：风格演化 + 反馈历史 + 赛道偏好
    语义记忆（可选，V1.5+）：选题去重 + 用户偏好向量 + 赛道聚类
    """

    def __init__(self, redis_client=None, db_session=None):
        """
        Args:
            redis_client: Redis 客户端（用于短期记忆 + LLM 缓存）
            db_session: SQLAlchemy/DBAPI session（用于长期记忆，可 None 降级）
        """
        self._redis = redis_client
        self._db = db_session

    # ========== 短期记忆（Redis List，TTL 7天）==========

    def save_short_term(
        self, user_id: str, memory_type: str, data: Any,
        ttl_seconds: int = 7 * 86400
    ) -> None:
        """写入短期记忆（Redis List，默认 7 天 TTL）

        Args:
            user_id: 用户 ID
            memory_type: 记忆类型（如 "session_behavior", "last_actions"）
            data: 要存储的数据（可以是 dict/list/str）
            ttl_seconds: TTL 秒数，默认 7 天
        """
        if self._redis is None:
            logger.debug("Redis unavailable; skip short-term memory save")
            return

        try:
            key = f"memory:short:{user_id}:{memory_type}"
            serialized = json.dumps(data, default=str, ensure_ascii=False)
            self._redis.rpush(key, serialized)
            self._redis.expire(key, ttl_seconds)
        except Exception as e:
            logger.warning("Failed to save short-term memory: %s", e)

    def get_short_term(
        self, user_id: str, memory_type: str, limit: int = 100
    ) -> List[Dict]:
        """读取短期记忆（最近 N 条）

        Args:
            user_id: 用户 ID
            memory_type: 记忆类型
            limit: 返回最近多少条，默认 100

        Returns:
            反序列化后的记忆列表（最近的在末尾）
        """
        if self._redis is None:
            return []

        try:
            key = f"memory:short:{user_id}:{memory_type}"
            items = self._redis.lrange(key, -limit, -1)
            result = []
            for item in items:
                text = item.decode() if isinstance(item, bytes) else item
                try:
                    result.append(json.loads(text))
                except json.JSONDecodeError:
                    result.append({"raw": text})
            return result
        except Exception as e:
            logger.warning("Failed to read short-term memory: %s", e)
            return []

    # ========== LLM 缓存（Redis String，TTL 24h）==========

    def get_llm_cache(self, cache_key: str) -> Optional[Dict]:
        """LLM 调用缓存读取

        Args:
            cache_key: 缓存键（如 "script:topic_123:hash_title"）

        Returns:
            缓存命中时返回 dict，未命中返回 None
        """
        if self._redis is None:
            return None

        try:
            key = f"llm_cache:{cache_key}"
            cached = self._redis.get(key)
            if cached:
                text = cached.decode() if isinstance(cached, bytes) else cached
                return json.loads(text)
            return None
        except Exception as e:
            logger.debug("LLM cache read failed: %s", e)
            return None

    def set_llm_cache(
        self, cache_key: str, result: Dict, ttl_seconds: int = 86400
    ) -> None:
        """LLM 调用缓存写入（默认 24h TTL）

        Args:
            cache_key: 缓存键
            result: LLM 返回结果 dict
            ttl_seconds: TTL 秒数，默认 24 小时
        """
        if self._redis is None:
            return

        try:
            key = f"llm_cache:{cache_key}"
            serialized = json.dumps(result, default=str, ensure_ascii=False)
            self._redis.setex(key, ttl_seconds, serialized)
        except Exception as e:
            logger.warning("LLM cache write failed: %s", e)

    # ========== 长期记忆（DB 持久化）==========

    def save_long_term(
        self, user_id: str, memory_type: str, data: Dict
    ) -> None:
        """写入长期记忆（MySQL）

        记忆类型:
        - feedback_history: 复盘归因结果
        - niche_preferences: 赛道偏好收敛
        - style_evolution: 风格演化记录
        - knowledge: 通用知识经验

        Args:
            user_id: 用户 ID
            memory_type: 记忆类型
            data: 记忆数据 dict
        """
        if self._db is None:
            logger.debug("DB unavailable; skip long-term memory save")
            return

        try:
            content = json.dumps(data, default=str, ensure_ascii=False)
            metadata = json.dumps(
                {"saved_at": datetime.now().isoformat()},
                default=str, ensure_ascii=False
            )

            self._db.execute(
                "INSERT INTO memory_long_term "
                "(user_id, memory_type, content, metadata, created_at) "
                "VALUES (?, ?, ?, ?, ?)",
                (user_id, memory_type, content, metadata, datetime.now())
            )
            self._db.commit()
        except Exception as e:
            logger.warning("Failed to save long-term memory: %s", e)
            try:
                self._db.rollback()
            except Exception:
                pass

    def get_long_term(
        self, user_id: str, memory_type: str, limit: int = 50
    ) -> List[Dict]:
        """读取长期记忆

        Args:
            user_id: 用户 ID
            memory_type: 记忆类型
            limit: 返回条数上限

        Returns:
            记忆记录列表（按时间降序）
        """
        if self._db is None:
            return []

        try:
            rows = self._db.execute(
                "SELECT content, metadata, created_at FROM memory_long_term "
                "WHERE user_id = ? AND memory_type = ? "
                "ORDER BY created_at DESC LIMIT ?",
                (user_id, memory_type, limit)
            ).fetchall()

            result = []
            for row in rows:
                try:
                    content = json.loads(row[0])
                except (json.JSONDecodeError, TypeError):
                    content = {"raw": row[0]}
                result.append({
                    "content": content,
                    "created_at": str(row[2]) if row[2] else "",
                })
            return result
        except Exception as e:
            logger.warning("Failed to read long-term memory: %s", e)
            return []

    # ========== 语义记忆（MVP: MySQL FULLTEXT）==========

    def search_similar(
        self, text: str, memory_type: str, threshold: float = 0.7, limit: int = 5
    ) -> List[Dict]:
        """语义相似搜索（MVP: MySQL FULLTEXT，V1.5: pgvector）

        Args:
            text: 搜索文本
            memory_type: 记忆类型（限定搜索范围）
            threshold: 相似度阈值（0.0-1.0），默认 0.7
            limit: 返回条数上限

        Returns:
            相似记忆列表（按相似度降序）
        """
        if self._db is None:
            return []

        try:
            # MVP: MySQL FULLTEXT MATCH...AGAINST
            rows = self._db.execute(
                "SELECT id, content, "
                "MATCH(content) AGAINST(? IN NATURAL LANGUAGE MODE) AS score "
                "FROM memory_long_term "
                "WHERE memory_type = ? "
                "AND MATCH(content) AGAINST(? IN NATURAL LANGUAGE MODE) > ? "
                "ORDER BY score DESC LIMIT ?",
                (text, memory_type, text, threshold, limit)
            ).fetchall()

            result = []
            for row in rows:
                try:
                    content = json.loads(row[1])
                except (json.JSONDecodeError, TypeError):
                    content = {"raw": row[1]}
                result.append({
                    "id": row[0],
                    "content": content,
                    "score": float(row[2]) if row[2] else 0.0,
                })
            return result
        except Exception as e:
            logger.debug("Semantic search failed (FULLTEXT may not exist): %s", e)
            return []

    def merge_long_term(self, existing_id: str, new_data: Dict) -> None:
        """合并已有记忆（语义去重时使用）

        当搜索到相似记忆时，不重复存储，而是合并更新。

        Args:
            existing_id: 已有记录的主键 ID
            new_data: 新的记忆数据（合并入已有记录）
        """
        if self._db is None:
            return

        try:
            # 读取已有记录
            row = self._db.execute(
                "SELECT content FROM memory_long_term WHERE id = ?",
                (existing_id,)
            ).fetchone()

            if row:
                try:
                    existing_content = json.loads(row[0])
                except (json.JSONDecodeError, TypeError):
                    existing_content = {"raw": row[0]}

                # 合并：已有数据为基础，新数据覆盖/追加
                merged = {**existing_content, **new_data}
                merged_content = json.dumps(merged, default=str, ensure_ascii=False)

                self._db.execute(
                    "UPDATE memory_long_term "
                    "SET content = ?, metadata = json_set(metadata, '$.merged_at', ?) "
                    "WHERE id = ?",
                    (merged_content, datetime.now().isoformat(), existing_id)
                )
                self._db.commit()
        except Exception as e:
            logger.warning("Failed to merge long-term memory: %s", e)
            try:
                self._db.rollback()
            except Exception:
                pass