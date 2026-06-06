"""AI知识传播赛道热点采集器

集成web-scraping-toolkit（已内化到项目），采集：
1. Twitter/X AI大佬（Nitter RSS）— 新模型/教程/观点
2. GitHub Trending AI — 开源工具/新项目
3. Hacker News AI话题 — 深度讨论/工具评测
4. 小红书AI工具话题（公开）— 图文教程/测评

筛选标准：新颖性、实用性、低门槛、有结果
"""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Optional

# 使用项目内化的web-scraping-toolkit
from app.services.web_scraping.tools.nitter_fetcher import fetch_user_rss
from app.services.web_scraping.tools.web_access import create_web_access

logger = logging.getLogger(__name__)


@dataclass
class AIHotspotItem:
    """AI热点项"""
    id: str
    title: str
    source: str
    url: str
    content: str
    author: str
    published_at: datetime
    heat_score: float
    tags: list[str]
    engagement: dict  # likes/comments/shares


class AIHotspotCollector:
    """AI知识传播赛道热点采集器

    source_name: str = "ai_hotspots"

    采集策略：
    - Twitter/X: @ylecun @AndrewYNg @karpathy @goodside @svpino
    - GitHub: trending repos with AI/ML tags
    - HN: AI相关帖子（points>50）
    - 小红书: AI工具关键词搜索（公开页面）

    筛选逻辑：
    1. 关键词过滤：tutorial/guide/new/发布/推出/教程
    2. 内容质量：长度>100字符
    3. AI相关度：含AI/Agent/LLM/模型/工具等关键词
    4. 时效性：7天内
    """

    source_name: str = "ai_hotspots"

    # AI大佬Twitter账号列表
    TWITTER_AI_EXPERTS = [
        'ylecun',      # Yann LeCun
        'AndrewYNg',   # 吴恩达
        'karpathy',    # Andrej Karpathy
        'goodside',    # Riley Goodside
        'svpino',      # Santiago
    ]

    # AI关键词（用于内容筛选）
    AI_KEYWORDS = [
        'ai', 'artificial intelligence', 'llm', 'large language model',
        'agent', 'gpt', 'claude', 'gemini', 'stable diffusion', 'midjourney',
        '人工智能', '大模型', '智能体', 'AI工具', '教程', '指南',
        '新功能', '发布了', '推出', 'update', 'new feature',
    ]

    # 实用教程关键词
    TUTORIAL_KEYWORDS = [
        'tutorial', 'guide', 'how to', '入门', '教程', '指南', '实战',
        'step by step', 'quick start', '保姆级', '零基础',
    ]

    def __init__(self, proxy_url: str = "http://127.0.0.1:7890"):
        self.proxy_url = proxy_url
        self._nitter_available = True
        self._web_access = None

    def _get_web_access(self):
        """懒加载web-access工具"""
        if self._web_access is None:
            try:
                from app.services.web_scraping.tools.web_access import create_web_access
                self._web_access = create_web_access(timeout=30)
            except Exception as e:
                logger.warning("Web-access not available: %s", e)
        return self._web_access

    def collect(self) -> dict:
        """执行采集

        Returns:
            {
                'hot_topics': list[HotTopic],
                'low_fan_hits': [],
                'search_trends': dict[str, float],
            }
        """
        from app.agents.data_collection_agent import HotTopic

        logger.info("AIHotspotCollector: starting collection...")
        all_items = []

        # 1. 采集Twitter/X AI大佬
        try:
            items = self._collect_twitter()
            all_items.extend(items)
            logger.info("Twitter/X collected: %d items", len(items))
        except Exception as e:
            logger.warning("Twitter collection failed: %s", e)

        # 2. 采集GitHub Trending
        try:
            items = self._collect_github()
            all_items.extend(items)
            logger.info("GitHub collected: %d items", len(items))
        except Exception as e:
            logger.warning("GitHub collection failed: %s", e)

        # 3. 采集Hacker News
        try:
            items = self._collect_hn()
            all_items.extend(items)
            logger.info("HN collected: %d items", len(items))
        except Exception as e:
            logger.warning("HN collection failed: %s", e)

        # 4. 采集小红书（公开页面）
        try:
            items = self._collect_xiaohongshu()
            all_items.extend(items)
            logger.info("Xiaohongshu collected: %d items", len(items))
        except Exception as e:
            logger.warning("Xiaohongshu collection failed: %s", e)

        # 转换为HotTopic格式
        hot_topics = []
        search_trends = {}

        for item in all_items:
            if self._is_valid_hotspot(item):
                topic = HotTopic(
                    id=item.id,
                    title=item.title,
                    source=item.source,
                    url=item.url,
                    heat_score=item.heat_score,
                    content=item.content,
                    published_at=item.published_at,
                    collected_at=datetime.now(),
                    tags=item.tags,
                    author=item.author,
                    engagement=item.engagement,
                )
                hot_topics.append(topic)

                # 构建搜索趋势词
                for tag in item.tags[:3]:
                    search_trends[tag] = search_trends.get(tag, 0) + item.heat_score

        # 按热度排序
        hot_topics.sort(key=lambda x: x.heat_score, reverse=True)

        logger.info("AIHotspotCollector: %d valid hotspots", len(hot_topics))

        return {
            'hot_topics': hot_topics,
            'low_fan_hits': [],
            'search_trends': search_trends,
        }

    def _collect_twitter(self) -> list[AIHotspotItem]:
        """采集Twitter/X AI大佬推文（Nitter RSS）"""
        items = []

        try:
            from app.services.web_scraping.tools.nitter_fetcher import fetch_user_rss

            for username in self.TWITTER_AI_EXPERTS[:3]:  # 前3位，控制频率
                try:
                    posts = fetch_user_rss(username, max_entries=5,
                                           proxy_url=self.proxy_url)
                    for post in posts:
                        # 筛选AI相关内容
                        if self._is_ai_related(post.title):
                            # 过滤纯转发（Nitter RT 摘要通常不包含AI关键词的原文）
                            if post.title.startswith('RT by'):
                                continue
                            # 解析Nitter RSS日期
                            published_dt = self._parse_rss_date(post.published)
                            item = AIHotspotItem(
                                id=f"tw_{username}_{hash(post.link)}",
                                title=post.title[:100],
                                source="twitter",
                                url=post.link,
                                content=post.title,
                                author=username,
                                published_at=published_dt,
                                heat_score=self._calc_heat_score(post),
                                tags=self._extract_tags(post.title),
                                engagement={'likes': 0},  # RSS无engagement数据
                            )
                            items.append(item)
                except Exception as e:
                    logger.warning("Failed to fetch %s: %s", username, e)

        except ImportError:
            logger.warning("Nitter fetcher not available")

        return items

    def _collect_github(self) -> list[AIHotspotItem]:
        """采集GitHub Trending AI项目（通过GitHub API search）"""
        items = []

        try:
            import requests

            # 使用 GitHub Search API 查找 AI/ML 热门项目
            url = "https://api.github.com/search/repositories"
            params = {
                'q': 'ai agent llm machine-learning language:python',
                'sort': 'stars',
                'order': 'desc',
                'per_page': 15,
            }
            headers = {
                'User-Agent': 'Breaker-DataCollection/1.0',
                'Accept': 'application/vnd.github.v3+json',
            }

            session = requests.Session()
            session.proxies = {'http': self.proxy_url, 'https': self.proxy_url}
            # 跳过代理SSL验证问题
            session.verify = False
            import urllib3
            urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

            resp = session.get(url, headers=headers, params=params, timeout=30)

            if resp.status_code == 200:
                data = resp.json()
                repos = data.get('items', [])
                logger.info("GitHub API returned %d repos", len(repos))

                for repo in repos[:10]:
                    desc = repo.get('description') or ''
                    if self._is_ai_related(desc):
                        item = AIHotspotItem(
                            id=f"gh_{repo['id']}",
                            title=f"GitHub: {repo['full_name']}",
                            source="github",
                            url=repo['html_url'],
                            content=desc,
                            author=repo['owner']['login'],
                            published_at=datetime.fromisoformat(
                                repo['created_at'].replace('Z', '+00:00')
                            ),
                            heat_score=min(repo['stargazers_count'] / 100, 100),
                            tags=['GitHub', '开源工具'] + self._extract_tags(desc),
                            engagement={'stars': repo['stargazers_count']},
                        )
                        items.append(item)
            else:
                logger.warning("GitHub API returned %d: %s", resp.status_code, resp.text[:200])

        except Exception as e:
            logger.warning("GitHub collection error: %s", e)

        return items

    def _collect_hn(self) -> list[AIHotspotItem]:
        """采集Hacker News AI话题"""
        items = []

        try:
            import requests

            # HN API
            url = "https://hacker-news.firebaseio.com/v0/topstories.json"
            proxies = {'http': self.proxy_url, 'https': self.proxy_url}

            resp = requests.get(url, proxies=proxies, timeout=30)
            if resp.status_code == 200:
                story_ids = resp.json()[:30]  # 前30条

                for story_id in story_ids:
                    try:
                        story_url = f"https://hacker-news.firebaseio.com/v0/item/{story_id}.json"
                        story_resp = requests.get(story_url, proxies=proxies, timeout=10)

                        if story_resp.status_code == 200:
                            story = story_resp.json()
                            if story and self._is_ai_related(story.get('title', '')):
                                score = story.get('score', 0)
                                if score > 50:  # 只取高互动
                                    item = AIHotspotItem(
                                        id=f"hn_{story_id}",
                                        title=story['title'][:100],
                                        source="hackernews",
                                        url=story.get('url', f"https://news.ycombinator.com/item?id={story_id}"),
                                        content=story.get('text', '')[:500],
                                        author=story.get('by', 'unknown'),
                                        published_at=datetime.fromtimestamp(story.get('time', 0)),
                                        heat_score=min(score, 100),  # 封顶100
                                        tags=['HackerNews', '技术讨论'] + self._extract_tags(story['title']),
                                        engagement={'points': score, 'comments': story.get('descendants', 0)},
                                    )
                                    items.append(item)
                    except Exception:
                        continue

        except Exception as e:
            logger.warning("HN collection error: %s", e)

        return items

    def _collect_xiaohongshu(self) -> list[AIHotspotItem]:
        """采集小红书AI工具话题（公开页面）"""
        items = []

        try:
            wa = self._get_web_access()
            if wa is None:
                return items

            # 小红书搜索页面（公开，不需要登录）
            keywords = ['AI工具', 'ChatGPT教程', 'AI绘画入门']

            for keyword in keywords[:2]:  # 控制频率
                try:
                    # 模拟搜索（实际需要更复杂的反爬处理）
                    search_url = f"https://www.xiaohongshu.com/search_result?keyword={keyword}"
                    result = wa.fetch(search_url)

                    if result.get('success'):
                        # 解析内容（简化版，实际需要适配小红书页面结构）
                        content = result.get('text', '')
                        # 这里简化处理，实际应该解析具体笔记内容
                        logger.debug("Xiaohongshu content length: %d", len(content))

                except Exception as e:
                    logger.warning("Xiaohongshu search failed: %s", e)

        except Exception as e:
            logger.warning("Xiaohongshu collection error: %s", e)

        return items

    def _is_ai_related(self, text: str) -> bool:
        """判断内容是否与AI相关（双模式匹配：严格正则 + 中文关键词）"""
        import re
        text_lower = text.lower()

        # 严格模式：英文词边界匹配（re.ASCII 避免 Unicode 匹配）
        strict_patterns = [
            r'\bai\b', r'\bllms?\b', r'\bgpt', r'\bchatgpt', r'\bclaude',
            r'\bgemini\b', r'\bdeepseek\b', r'\bmidjourney\b',
            r'\bopenai\b', r'\banthropic\b', r'\bcopilot\b',
            r'\bartificial intelligence\b', r'\bmachine learning\b',
            r'\bagent\b', r'\bprompt\b',
        ]
        for pattern in strict_patterns:
            if re.search(pattern, text_lower, re.ASCII):
                return True

        # 中文关键词（不会误匹配英文单词）
        cn_keywords = [
            '人工智能', '大模型', '智能体', '机器学习', '深度学习',
            '提示词', '微调', '绘画', '教程',
        ]
        if any(kw in text_lower for kw in cn_keywords):
            return True

        return False

    def _is_tutorial(self, text: str) -> bool:
        """判断是否为教程内容"""
        text_lower = text.lower()
        return any(kw.lower() in text_lower for kw in self.TUTORIAL_KEYWORDS)

    @staticmethod
    def _parse_rss_date(date_val):
        """解析RSS日期字符串为datetime"""
        if isinstance(date_val, datetime):
            return date_val
        try:
            from email.utils import parsedate_to_datetime
            return parsedate_to_datetime(date_val)
        except Exception:
            return datetime.now()

    def _is_valid_hotspot(self, item: AIHotspotItem) -> bool:
        """热点有效性校验"""
        # 1. 必须是AI相关
        if not self._is_ai_related(item.content):
            return False

        # 2. 内容长度检查
        if len(item.content) < 50:
            return False

        # 3. 时效性检查（7天内）
        published = item.published_at
        if isinstance(published, str):
            try:
                from email.utils import parsedate_to_datetime
                published = parsedate_to_datetime(published)
            except Exception:
                published = datetime.now()
        # 统一为 naive datetime 比较
        import datetime as _dt
        if isinstance(published, _dt.datetime) and published.tzinfo is not None:
            from datetime import timezone
            published = published.replace(tzinfo=None)
        now = _dt.datetime.now()
        if now - published > timedelta(days=7):
            return False

        # 4. 热度分检查
        if item.heat_score < 10:
            return False

        return True

    def _calc_heat_score(self, post) -> float:
        """计算热度分（0-100）"""
        base_score = 50

        # 教程加分
        title = getattr(post, 'title', '') or ''
        if self._is_tutorial(title):
            base_score += 20

        # 新发布加分（24小时内）
        published = getattr(post, 'published', None)
        if published:
            try:
                if isinstance(published, str):
                    # 尝试多种日期格式：RSS格式 / ISO格式
                    from email.utils import parsedate_to_datetime
                    published = parsedate_to_datetime(published)
                if datetime.now() - published < timedelta(hours=24):
                    base_score += 15
            except Exception:
                pass  # 解析失败忽略时效加分

        # 来源权重
        source = getattr(post, 'source', '')
        if not source and hasattr(post, 'author'):
            source = 'twitter'

        source_bonus = {
            'twitter': 10,
            'github': 15,
            'hackernews': 12,
        }.get(source, 0)

        return min(base_score + source_bonus, 100)

    def _extract_tags(self, text: str) -> list[str]:
        """从文本提取标签"""
        tags = []

        # 常用AI标签映射
        tag_patterns = {
            'chatgpt': 'ChatGPT',
            'gpt': 'GPT',
            'claude': 'Claude',
            'midjourney': 'Midjourney',
            'stable diffusion': 'Stable Diffusion',
            'llm': '大模型',
            'agent': 'AI Agent',
            'tutorial': '教程',
            'guide': '指南',
        }

        text_lower = text.lower()
        for pattern, tag in tag_patterns.items():
            if pattern in text_lower:
                tags.append(tag)

        return tags[:5]  # 最多5个标签

    def _parse_github_trending(self, html: str) -> list[dict]:
        """解析GitHub Trending页面"""
        repos = []

        try:
            from bs4 import BeautifulSoup
            soup = BeautifulSoup(html, 'html.parser')

            # 查找repo卡片
            articles = soup.find_all('article', class_='Box-row')

            for article in articles[:10]:
                try:
                    # 提取repo名称
                    h2 = article.find('h2', class_='h3')
                    if h2:
                        repo_name = h2.get_text(strip=True).replace(' ', '').replace('\n', '')

                        # 提取描述
                        p = article.find('p', class_='col-9')
                        description = p.get_text(strip=True) if p else ''

                        # 提取今日star数
                        stars_span = article.find('span', class_='d-inline-block')
                        stars_today = 0
                        if stars_span:
                            text = stars_span.get_text(strip=True)
                            match = re.search(r'(\d+)', text.replace(',', ''))
                            if match:
                                stars_today = int(match.group(1))

                        repos.append({
                            'name': repo_name,
                            'description': description,
                            'url': f"https://github.com/{repo_name}",
                            'stars_today': stars_today,
                        })
                except Exception:
                    continue

        except ImportError:
            logger.warning("BeautifulSoup not available for GitHub parsing")
        except Exception as e:
            logger.warning("GitHub parsing error: %s", e)

        return repos
