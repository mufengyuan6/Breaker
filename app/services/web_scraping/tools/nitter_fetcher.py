#!/usr/bin/env python3
"""
Nitter RSS Fetcher — 通过 nitter.net 的 RSS 端口拉取 X/Twitter 内容

核心公式（用户实测验证）：
    nitter.net/{username}/rss + requests.Session(proxy=7890) + feedparser

关键要点：
1. 必须挂代理（nitter 在国内被墙）
2. 必须设置 User-Agent（否则 400/403/空响应）
3. 多实例切换（nitter.net / nitter.poast.org / nitter.privacydev.net）

用法：
    from tools.nitter_fetcher import fetch_user_timeline
    posts = fetch_user_timeline('kaboroe', max_entries=20)
    # → [{title, link, published, summary, author}]
"""

from typing import Dict, Any, Optional, List
from dataclasses import dataclass, field
import logging
import time
import re

logger = logging.getLogger(__name__)


@dataclass
class NitterPost:
    """Nitter RSS 帖子结构"""
    title: str
    link: str
    published: str
    summary: str = ''
    author: str = ''
    id: str = ''


# Nitter 实例列表（按优先级排序，实测结论 2026-07-18）
NITTER_INSTANCES = [
    'https://nitter.net',          # ✅ 实测通：FreshRSS UA + 7890 代理
    'https://xcancel.com',         # ⚠️ 部分通：需要用户被 whitelist
    'https://nitter.poast.org',    # ❌ 403 浏览器验证
    'https://nitter.1d4.us',       # ❌ SSL 错误
]

# User-Agent 必须设置为 RSS 阅读器（浏览器 UA 会触发 404/403）
DEFAULT_USER_AGENT = (
    'FreshRSS/1.20 (+https://freshrss.org)'
)


class NitterFetcher:
    """
    Nitter RSS 抓取器

    自动处理：
    - 代理注入（走平行网 7890）
    - User-Agent 设置
    - 多实例切换（当前实例挂掉自动换）
    - RSS 解析
    """

    def __init__(
        self,
        proxy_url: str = 'http://127.0.0.1:7890',
        user_agent: str = DEFAULT_USER_AGENT,
        instances: Optional[List[str]] = None,
        timeout: int = 30
    ):
        self.proxy_url = proxy_url
        self.user_agent = user_agent
        self.instances = instances or NITTER_INSTANCES
        self.timeout = timeout
        self._feeparser = None

    @property
    def feedparser(self):
        """懒加载 feedparser"""
        if self._feeparser is None:
            try:
                import feedparser
                self._feeparser = feedparser
            except ImportError:
                raise ImportError(
                    "需要 feedparser 包。安装: pip install feedparser"
                )
        return self._feeparser

    def _create_session(self) -> 'requests.Session':
        import requests
        session = requests.Session()
        session.headers['User-Agent'] = self.user_agent
        if self.proxy_url:
            session.proxies = {
                'http': self.proxy_url,
                'https': self.proxy_url,
            }
        return session

    def fetch_user_rss(
        self,
        username: str,
        max_entries: int = 20,
        instance_index: int = 0
    ) -> List[NitterPost]:
        """
        获取 X 用户的 RSS 时间线。

        Args:
            username: X 用户名（不含 @）
            max_entries: 最大帖子数
            instance_index: 尝试的实例索引（0=nitter.net）

        Returns:
            NitterPost 列表
        """
        session = self._create_session()

        for i in range(instance_index, len(self.instances)):
            instance = self.instances[i]
            url = f'{instance}/{username}/rss'

            try:
                logger.info(f'📡 [{i+1}/{len(self.instances)}] 尝试: {url}')
                resp = session.get(url, timeout=self.timeout)

                if resp.status_code != 200:
                    logger.warning(f'  ⚠️ HTTP {resp.status_code} — 换实例')
                    continue

                feed = self.feedparser.parse(resp.text)

                if not feed.entries:
                    logger.warning(f'  ⚠️ 空 RSS — 换实例')
                    continue

                # xcancel.com whitelist 检测
                first_title = (feed.entries[0].get('title', '') or '').lower()
                if 'whitelisted' in first_title or 'not yet' in first_title:
                    logger.warning(f'  ⚠️ 用户未 whitelist — 换实例')
                    continue

                posts = []
                for entry in feed.entries[:max_entries]:
                    post = NitterPost(
                        title=entry.get('title', ''),
                        link=entry.get('link', ''),
                        published=entry.get('published', ''),
                        summary=self._clean_html(entry.get('summary', '')),
                        author=entry.get('author', username),
                        id=entry.get('id', ''),
                    )
                    posts.append(post)

                logger.info(f'  ✅ 成功拉取 {len(posts)} 条帖子 from {instance}')
                return posts

            except Exception as e:
                logger.warning(f'  ❌ 实例 {instance} 失败: {e}')
                continue

        logger.error(f'❌ 所有 Nitter 实例均失败')
        return []

    @staticmethod
    def _clean_html(text: str) -> str:
        """去除 HTML 标签，保留纯文本"""
        text = re.sub(r'<br\s*/?>', '\n', text)
        text = re.sub(r'<[^>]+>', '', text)
        return text.strip()


# ─── 便捷函数 ─────────────────────────────────────────────────

def fetch_user_rss(
    username: str,
    max_entries: int = 20,
    proxy_url: str = 'http://127.0.0.1:7890'
) -> List[NitterPost]:
    """便捷函数：获取 X 用户 RSS 时间线"""
    fetcher = NitterFetcher(proxy_url=proxy_url)
    return fetcher.fetch_user_rss(username, max_entries=max_entries)


# 别名
fetch_user_timeline = fetch_user_rss


__all__ = [
    'NitterPost',
    'NitterFetcher',
    'fetch_user_rss',
    'fetch_user_timeline',
    'NITTER_INSTANCES',
]