"""RealDataProvider — 真实数据提供者

从 AIHotspotCollector 获取真实热点数据，替代 Mock 数据。
支持缓存到 SQLite，避免每次请求重新采集。
"""
from __future__ import annotations

import json
import logging
import sqlite3
import time
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)


class RealDataProvider:
    """真实数据提供者 — 从 GitHub/Twitter/HN 采集AI热点

    特点:
    - 使用 AIHotspotCollector 采集真实数据
    - SQLite 缓存 (24小时 TTL)
    - 支持 fail-closed: 采集失败时返回缓存数据
    """

    def __init__(self, cache_db_path: str = "data/real_topics.db"):
        super().__init__()
        self._cache_db_path = cache_db_path
        self._collector: Optional[Any] = None
        self._init_db()

    def _init_db(self):
        """初始化 SQLite 缓存表"""
        import os
        os.makedirs(os.path.dirname(self._cache_db_path), exist_ok=True)

        with sqlite3.connect(self._cache_db_path) as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS topics_cache (
                    id TEXT PRIMARY KEY,
                    keyword TEXT NOT NULL,
                    category TEXT,
                    format TEXT DEFAULT 'text',
                    content_type TEXT DEFAULT 'text',
                    score REAL DEFAULT 0.0,
                    confidence REAL DEFAULT 0.0,
                    description TEXT,
                    summary TEXT,
                    tags TEXT,
                    source TEXT,
                    metrics TEXT,
                    trend TEXT DEFAULT 'stable',
                    trend_pct REAL DEFAULT 0.0,
                    url TEXT,
                    author TEXT,
                    published_at TEXT,
                    collected_at TEXT,
                    ttl_hours INTEGER DEFAULT 24
                )
            """)

            # 创建索引
            conn.execute("CREATE INDEX IF NOT EXISTS idx_collected ON topics_cache(collected_at)")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_source ON topics_cache(source)")
            conn.commit()

    def _get_collector(self) -> Optional[Any]:
        """懒加载 AIHotspotCollector"""
        if self._collector is None:
            try:
                from app.data.collector_ai_hotspots import AIHotspotCollector
                self._collector = AIHotspotCollector()
            except Exception as e:
                logger.warning("AIHotspotCollector init failed: %s", e)
        return self._collector

    def _convert_hotspot_to_topic(self, hotspot: Any) -> Dict[str, Any]:
        """将 Hotspot 转换为前端期望的 Topic 格式"""
        # 计算五维评分
        base_score = min(95, max(50, int(hotspot.heat_score * 10)))

        # 根据内容类型确定 format
        content_type = "text"
        if any(kw in hotspot.title.lower() for kw in ['video', '教程', 'demo']):
            content_type = "video"
        elif any(kw in hotspot.title.lower() for kw in ['image', '图', 'visual']):
            content_type = "image_text"

        # 置信度计算
        engagement = getattr(hotspot, 'engagement', {}) or {}
        has_engagement = bool(engagement.get('likes') or engagement.get('comments'))
        confidence = 0.85 if has_engagement else 0.70

        # 趋势判断
        trend = "stable"
        trend_pct = 0.0
        published = getattr(hotspot, 'published_at', datetime.now())
        if isinstance(published, datetime):
            # 统一处理时区：将 aware datetime 转为 naive
            now = datetime.now()
            if published.tzinfo is not None:
                published = published.replace(tzinfo=None)
            if now.tzinfo is not None:
                now = now.replace(tzinfo=None)
            hours_ago = (now - published).total_seconds() / 3600
            if hours_ago < 12:
                trend = "rising"
                trend_pct = min(50.0, hotspot.heat_score * 2)

        # 生成摘要
        summary = hotspot.content[:80] if len(hotspot.content) > 80 else hotspot.content

        return {
            "id": f"t_{hotspot.id}",
            "topic_id": f"t_{hotspot.id}",
            "keyword": hotspot.title[:50],
            "category": self._categorize_topic(hotspot.title, hotspot.tags),
            "format": content_type,
            "content_type": content_type,
            "score": base_score,
            "confidence": round(confidence, 2),
            "description": hotspot.content[:200] if hotspot.content else hotspot.title,
            "summary": summary,
            "tags": hotspot.tags[:5] if hotspot.tags else ["AI", "技术"],
            "source": hotspot.source.upper(),
            "metrics": engagement,
            "trend": trend,
            "trend_pct": round(trend_pct, 1),
            "url": getattr(hotspot, 'url', ''),
            "author": getattr(hotspot, 'author', ''),
            "published_at": published.isoformat() if isinstance(published, datetime) else str(published),
        }

    def _categorize_topic(self, title: str, tags: List[str]) -> str:
        """基于标题和标签分类"""
        title_lower = title.lower()
        tags_lower = [t.lower() for t in tags]

        categories = {
            "AI工具": ['tool', '工具', '实用', '推荐', 'library', 'package'],
            "AI教程": ['tutorial', '教程', 'guide', '入门', 'learn', 'learning'],
            "模型发布": ['release', '发布', 'new model', 'version', 'update'],
            "行业观点": ['opinion', '观点', '思考', 'future', 'trend'],
            "开源项目": ['github', 'open source', 'repo', 'repository'],
        }

        for cat, keywords in categories.items():
            if any(kw in title_lower for kw in keywords):
                return cat
            if any(kw in ' '.join(tags_lower) for kw in keywords):
                return cat

        return "AI资讯"

    def _save_to_cache(self, topics: List[Dict]):
        """保存到 SQLite 缓存"""
        with sqlite3.connect(self._cache_db_path) as conn:
            now = datetime.now().isoformat()
            for topic in topics:
                conn.execute("""
                    INSERT OR REPLACE INTO topics_cache
                    (id, keyword, category, format, content_type, score, confidence,
                     description, summary, tags, source, metrics, trend, trend_pct,
                     url, author, published_at, collected_at, ttl_hours)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 24)
                """, (
                    topic['id'],
                    topic['keyword'],
                    topic['category'],
                    topic['format'],
                    topic['content_type'],
                    topic['score'],
                    topic['confidence'],
                    topic['description'],
                    topic['summary'],
                    json.dumps(topic['tags']),
                    topic['source'],
                    json.dumps(topic['metrics']),
                    topic['trend'],
                    topic['trend_pct'],
                    topic.get('url', ''),
                    topic.get('author', ''),
                    topic.get('published_at', ''),
                    now,
                ))
            conn.commit()
        logger.info("Cached %d topics to SQLite", len(topics))

    def _get_from_cache(self, max_age_hours: int = 24) -> List[Dict]:
        """从缓存读取（带 TTL 检查）"""
        cutoff = (datetime.now() - timedelta(hours=max_age_hours)).isoformat()

        with sqlite3.connect(self._cache_db_path) as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.execute(
                "SELECT * FROM topics_cache WHERE collected_at > ? ORDER BY score DESC LIMIT 20",
                (cutoff,)
            )
            rows = cursor.fetchall()

        topics = []
        for row in rows:
            topics.append({
                "id": row['id'],
                "topic_id": row['topic_id'],
                "keyword": row['keyword'],
                "category": row['category'],
                "format": row['format'],
                "content_type": row['content_type'],
                "score": row['score'],
                "confidence": row['confidence'],
                "description": row['description'],
                "summary": row['summary'],
                "tags": json.loads(row['tags']) if row['tags'] else [],
                "source": row['source'],
                "metrics": json.loads(row['metrics']) if row['metrics'] else {},
                "trend": row['trend'],
                "trend_pct": row['trend_pct'],
                "url": row['url'],
                "author": row['author'],
                "published_at": row['published_at'],
            })

        logger.info("Loaded %d topics from cache", len(topics))
        return topics

    def _collect_real_topics(self) -> List[Dict]:
        """采集真实热点数据"""
        collector = self._get_collector()
        if collector is None:
            logger.error("Collector not available")
            return []

        try:
            result = collector.collect()
            hotspots = result.get('hot_topics', [])

            topics = [self._convert_hotspot_to_topic(h) for h in hotspots]
            logger.info("Collected %d real topics", len(topics))
            return topics

        except Exception as e:
            logger.error("Collection failed: %s", e)
            return []

    # ============ DataProvider 接口实现 ============

    def get_topics_strategy(self, user_id: str = "") -> Dict[str, Any]:
        """获取今日选题策略 — 优先真实数据，失败用缓存"""
        # 先尝试采集真实数据
        topics = self._collect_real_topics()

        if topics:
            # 采集成功，更新缓存
            self._save_to_cache(topics)
        else:
            # 采集失败，使用缓存（fail-closed降级）
            logger.warning("Real collection failed, falling back to cache")
            topics = self._get_from_cache(max_age_hours=48)  # 缓存48小时内仍可用

        if not topics:
            # 连缓存都没有，返回空但不崩溃
            logger.error("No topics available (real or cached)")
            return {
                "date": datetime.now().strftime("%Y-%m-%d"),
                "topics": [],
                "strategy_note": "数据采集服务暂时不可用，请稍后重试",
            }

        # 生成策略报告
        return {
            "date": datetime.now().strftime("%Y-%m-%d"),
            "topics": topics[:7],  # 取评分最高的7个
            "strategy_note": f"今日采集到 {len(topics)} 条AI热点，精选 Top {min(7, len(topics))}",
            "data_source": "real",  # 标记为真实数据
            "collected_at": datetime.now().isoformat(),
        }

    def get_user_identity(self, user_id: str) -> Dict[str, Any]:
        """获取用户身份"""
        return {
            "user_id": user_id,
            "niche": "AI知识传播",
            "style": "technical",
            "trust_level": "L1",
            "interests": ["AI工具", "开源项目", "技术教程"],
        }

    def get_production_queue(self, user_id: str = "") -> Dict[str, Any]:
        """获取生产队列"""
        return {
            "active": [],
            "completed": [],
            "queue": [],
            "total": 0,
        }

    def get_weekly_review(self, user_id: str = "") -> Dict[str, Any]:
        """获取周复盘"""
        return {
            "period_start": (datetime.now() - timedelta(days=7)).strftime("%Y-%m-%d"),
            "period_end": datetime.now().strftime("%Y-%m-%d"),
            "metrics": {},
            "top_topics": [],
            "suggestions": [],
            "note": "真实业务数据需接入发布平台后才能统计",
        }

    def get_style_registry(self) -> Dict[str, Any]:
        """获取风格注册表"""
        return {
            "engines": [
                {"id": "yunwu", "name": "云物 AI", "type": "video", "status": "active"},
            ],
            "styles": [
                {"id": "tech_tutorial", "name": "技术教程", "category": "视频"},
                {"id": "code_walkthrough", "name": "代码解读", "category": "图文"},
            ],
        }

    # 其他必需接口（空实现或简化）
    def submit_interest(self, user_id: str, interests: List[str]) -> Dict[str, Any]:
        return {"status": "ok", "identity_id": user_id}

    def select_topic(self, user_id: str, topic_id: str) -> Dict[str, Any]:
        return {"status": "ok", "production_id": f"prod_{topic_id}"}

    def approve_production(self, user_id: str, production_id: str) -> Dict[str, Any]:
        return {"status": "ok"}

    def apply_suggestions(self, user_id: str, suggestion_ids: List[str]) -> Dict[str, Any]:
        return {"status": "ok"}


def create_data_provider() -> DataProvider:
    """工厂函数：创建真实数据提供者"""
    return RealDataProvider()
