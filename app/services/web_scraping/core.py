#!/usr/bin/env python3
"""
核心调度模块 v2 — Web Scraping Toolkit

v2 升级：
- 决策引擎：互斥条件 → 加权评分多维度评估
- 真实执行：模拟代码 → 真正调用各工具类 API
- 降级链：单工具失败 → 自动升级到更重工具（最多 3 级）
- URL 发现：支持搜索引擎 / sitemap / RSS 自动发现 URL
- Proxy 管理：统一代理注入 + 速率限制

决策流程（加权评分 / 6 层能力金字塔）：
Web-access → Agent-reach → Scrapling → Crawl4AI → Browser-use → Claude in Chrome
"""
from __future__ import annotations
from typing import List, Dict, Any, Optional, Callable, Tuple
from dataclasses import dataclass, field
from enum import Enum
import logging
import json
import time
import sys
import os

# 路径设置
_SRC_DIR = os.path.dirname(os.path.abspath(__file__))
if _SRC_DIR not in sys.path:
    sys.path.insert(0, _SRC_DIR)

try:
    from worker_pool import BrowserWorkerPool, TaskConfig, WorkerStatus
except ImportError:
    from .worker_pool import BrowserWorkerPool, TaskConfig, WorkerStatus

logger = logging.getLogger(__name__)


class ToolType(Enum):
    WEB_ACCESS = 'web_access'
    AGENT_REACH = 'agent_reach'
    HORIZON = 'horizon'             # v2.5: 每日热点简报信号源
    MEDIACRAWLER = 'mediacrawler'   # v2.5: 社媒评论/内容深度采集
    LINGZAO_API = 'lingzao_api'     # v2.6: 远程社媒 API（免登录，公众号独占+字幕提取）
    SCRAPLING = 'scrapling'
    CRAWL4AI = 'crawl4ai'
    BROWSER_USE = 'browser_use'
    CLAUDE_IN_CHROME = 'claude_chrome'


# ─── 加权评分维度 ────────────────────────────────────────────

@dataclass
class ToolScore:
    tool: ToolType
    score: float
    reasons: List[str] = field(default_factory=list)


@dataclass
class ScrapingTask:
    """爬取任务"""
    id: str
    urls: Optional[List[str]] = None
    query: Optional[str] = None                   # 搜索关键词（自动发现 URL）
    domain: Optional[str] = None                  # 域名（sitemap 发现）
    feed_url: Optional[str] = None                # RSS feed
    tool_type: Optional[ToolType] = None           # 强制指定工具
    platform: Optional[str] = None                 # 社媒平台
    need_login: bool = False
    need_batch: bool = False
    need_anti_scraping: bool = False
    need_human_supervision: bool = False
    output_format: str = 'json'
    max_results: int = 50
    # v2.5: 任务类型，可取 'content'(默认)/'comments'/'trending'
    task_type: str = 'content'
    options: Dict[str, Any] = field(default_factory=dict)

    # 运行时状态（调度器填）
    _discovered_urls: Optional[List[str]] = None
    _effective_tool: Optional[ToolType] = None
    _fallback_chain: List[ToolType] = field(default_factory=list)


# ─── 社媒平台列表 ───────────────────────────────────────────

SOCIAL_MEDIA_PLATFORMS = {
    '小红书', 'xhs',
    'X', 'twitter',
    '抖音', 'douyin',
    'YouTube', 'youtube',
    'B站', 'bilibili',
    'Reddit', 'reddit',
    '公众号', 'wechat_article',
    # v2 新增
    'Facebook', 'facebook',
    'Instagram', 'instagram',
    'TikTok', 'tiktok',
    '知乎', 'zhihu',
    'LinkedIn', 'linkedin',
    '微博', 'weibo',
    'Pinterest', 'pinterest',
    'Telegram', 'telegram',
    'Discord', 'discord',
    'Snapchat', 'snapchat',
    'Twitch', 'twitch',
    'Threads', 'threads',
}


# ─── 评分系统 ───────────────────────────────────────────────

class ToolScorer:
    """工具加权评分器 —— 多维度评估选最合适的工具"""

    # 评分维度权重常量
    W_SCORE_PUBLIC = 5        # 公开页面 → WebAccess 加分
    W_SCORE_SOCIAL = 10       # 社媒平台 → AgentReach 加分
    W_SCORE_JS_RENDER = 8     # 需要 JS 渲染 → BrowserUse/Scrapling 加分
    W_SCORE_ANTI = 8          # 有反爬 → Scrapling 加分
    W_SCORE_LOGIN = 7         # 需要登录 → BrowserUse 加分
    W_SCORE_BATCH = 5         # 批量抓取 → Scrapling/WorkerPool 加分
    W_SCORE_HUMAN = 10        # 需要人工监督 → Claude in Chrome
    W_SCORE_API = 4           # API 端点 → WebAccess 加分
    W_SCORE_AI_FRIENDLY = 6  # AI 友好输出 → Crawl4AI 加分（fit_markdown）
    W_SCORE_LLM_EXTRACT = 8  # 需要 LLM 结构化提取 → Crawl4AI 加分
    # v2.5 新增维度
    W_SCORE_COMMENTS = 10     # 评论采集任务 → MediaCrawler 加分
    W_SCORE_TRENDING = 10     # 热点选题任务 → Horizon 加分
    # v2.6 新增维度
    W_SCORE_WECHAT = 10       # 微信公众号 → LingzaoApi 独占能力加分
    W_SCORE_TRANSCRIPT = 10  # 短视频口播稿/字幕提取 → LingzaoApi 独占加分
    W_SCORE_PROFILE_DEEP = 8 # 创作者深度画像 → LingzaoApi 加分

    def evaluate(self, task: ScrapingTask, url_hints: Dict[str, Any] = None) -> List[ToolScore]:
        """
        对任务的所有 URL 做多维度评分，返回排名

        Args:
            task: 爬取任务
            url_hints: URL 探测信息（可选，如 Content-Type 等）

        Returns:
            按得分从高到低排列的 ToolScore 列表
        """
        scores: Dict[ToolType, float] = {
            ToolType.WEB_ACCESS: 0.0,
            ToolType.AGENT_REACH: 0.0,
            ToolType.HORIZON: 0.0,
            ToolType.MEDIACRAWLER: 0.0,
            ToolType.LINGZAO_API: 0.0,
            ToolType.SCRAPLING: 0.0,
            ToolType.CRAWL4AI: 0.0,
            ToolType.BROWSER_USE: 0.0,
            ToolType.CLAUDE_IN_CHROME: 0.0,
        }
        reasons: Dict[ToolType, List[str]] = {t: [] for t in scores}

        hints = url_hints or {}
        urls = task.urls or task._discovered_urls or []

        # 维度 1：是否需要登录
        if task.need_login:
            if not task.need_human_supervision:
                scores[ToolType.BROWSER_USE] += self.W_SCORE_LOGIN
                reasons[ToolType.BROWSER_USE].append('need_login')
            else:
                scores[ToolType.CLAUDE_IN_CHROME] += self.W_SCORE_HUMAN
                reasons[ToolType.CLAUDE_IN_CHROME].append('need_human')

        # 维度 2：是否为社媒平台
        if task.platform and task.platform in SOCIAL_MEDIA_PLATFORMS:
            scores[ToolType.AGENT_REACH] += self.W_SCORE_SOCIAL
            reasons[ToolType.AGENT_REACH].append(f'社媒平台: {task.platform}')
        else:
            # 检查 URL 域名是否匹配社媒平台
            for url in urls:
                domain = self._extract_domain(url)
                if domain and any(p.lower() in domain for p in self.PLATFORM_DOMAIN_HINTS):
                    scores[ToolType.AGENT_REACH] += self.W_SCORE_SOCIAL * 0.5
                    reasons[ToolType.AGENT_REACH].append(f'社媒域名: {domain}')
                    break

        # 维度 3：是否需要反爬绕过
        if task.need_anti_scraping:
            scores[ToolType.SCRAPLING] += self.W_SCORE_ANTI
            reasons[ToolType.SCRAPLING].append('需要反爬绕过')

        if hints.get('has_cloudflare'):
            scores[ToolType.SCRAPLING] += self.W_SCORE_ANTI
            reasons[ToolType.SCRAPLING].append('检测到 Cloudflare')

        # 维度 4：是否需要 JS 渲染
        if hints.get('needs_js_render'):
            scores[ToolType.SCRAPLING] += self.W_SCORE_JS_RENDER * 0.5
            scores[ToolType.BROWSER_USE] += self.W_SCORE_JS_RENDER
            reasons[ToolType.SCRAPLING].append('需要 JS 渲染')
            reasons[ToolType.BROWSER_USE].append('需要 JS 渲染')

        # 维度 5：批量需求
        if task.need_batch or len(urls) > 5:
            scores[ToolType.SCRAPLING] += self.W_SCORE_BATCH
            reasons[ToolType.SCRAPLING].append('批量抓取')

        # 维度 6：是否需要人工监督
        if task.need_human_supervision:
            scores[ToolType.CLAUDE_IN_CHROME] += self.W_SCORE_HUMAN
            reasons[ToolType.CLAUDE_IN_CHROME].append('需要人工监督')

        # 维度 7：Crawl4AI 偏好（AI 友好 + LLM 提取）
        if hints.get('needs_ai_friendly') or task.options.get('use_fit_markdown', True):
            scores[ToolType.CRAWL4AI] += self.W_SCORE_AI_FRIENDLY
            reasons[ToolType.CRAWL4AI].append('AI 友好输出（fit_markdown）')
        if task.options.get('llm_extract') or hints.get('needs_structured'):
            scores[ToolType.CRAWL4AI] += self.W_SCORE_LLM_EXTRACT
            reasons[ToolType.CRAWL4AI].append('需要 LLM 结构化提取')
        if task.need_batch or len(urls) > 3:
            scores[ToolType.CRAWL4AI] += self.W_SCORE_BATCH * 0.8
            reasons[ToolType.CRAWL4AI].append('批量爬取 + 智能去噪')
        if hints.get('needs_js_render'):
            scores[ToolType.CRAWL4AI] += self.W_SCORE_JS_RENDER * 0.6
            reasons[ToolType.CRAWL4AI].append('支持 JS 渲染')

        # 维度 8：API 端点
        if hints.get('is_api_endpoint'):
            scores[ToolType.WEB_ACCESS] += self.W_SCORE_API
            reasons[ToolType.WEB_ACCESS].append('API 端点')

        # 维度 9：公开页面默认加分
        if not task.need_login and not task.need_anti_scraping and not task.platform:
            scores[ToolType.WEB_ACCESS] += self.W_SCORE_PUBLIC
            reasons[ToolType.WEB_ACCESS].append('公开页面')

        # 维度 10：评论/反馈采集 → MediaCrawler 优先
        if task.task_type == 'comments':
            scores[ToolType.MEDIACRAWLER] += self.W_SCORE_COMMENTS
            reasons[ToolType.MEDIACRAWLER].append('任务类型=评论/反馈采集')
            # MediaCrawler 不可用时自然被排除（适配器会检查 is_available）
            try:
                from tools.mediacrawler_adapter import create_mediacrawler
                mc = create_mediacrawler()
                if not mc.is_available():
                    scores[ToolType.MEDIACRAWLER] = -1  # 标记不可用
                    reasons[ToolType.MEDIACRAWLER].append('MediaCrawler 仓库未安装')
            except Exception:
                scores[ToolType.MEDIACRAWLER] = -1
                reasons[ToolType.MEDIACRAWLER].append('MediaCrawler 模块导入失败')

        # 维度 11：热点选题 → Horizon 简报信号源
        if task.task_type == 'trending' or task.options.get('use_horizon'):
            scores[ToolType.HORIZON] += self.W_SCORE_TRENDING
            reasons[ToolType.HORIZON].append('任务类型=热点选题/趋势简报')
            # 检查 Horizon 是否有输出数据
            try:
                from tools.horizon_adapter import create_horizon
                horizon = create_horizon()
                test_items = horizon.discover(max_results=1)
                if not test_items:
                    scores[ToolType.HORIZON] = -1  # 无数据（可能没装/没跑过）
                    reasons[ToolType.HORIZON].append('Horizon 简报目录为空（可能未配置或未生成）')
            except Exception:
                scores[ToolType.HORIZON] = -1
                reasons[ToolType.HORIZON].append('Horizon 适配器不可用')

        # 维度 12：微信公众号文章 → LingzaoApi 独占
        if task.platform in ('公众号', 'wechat_article', '微信公众号'):
            scores[ToolType.LINGZAO_API] += self.W_SCORE_WECHAT
            reasons[ToolType.LINGZAO_API].append('微信公众号文章 → 灵造 API 独占')
            # 检查 API key
            try:
                from tools.lingzao_adapter import create_lingzao
                lz = create_lingzao()
                if not lz.is_available():
                    scores[ToolType.LINGZAO_API] = -1
                    reasons[ToolType.LINGZAO_API].append('灵造 API key 未配置（环境变量 LINGZAO_API_KEY）')
            except Exception:
                scores[ToolType.LINGZAO_API] = -1
                reasons[ToolType.LINGZAO_API].append('灵造适配器导入失败')

        # 维度 13：短视频口播稿/字幕提取 → LingzaoApi 独占
        if task.task_type == 'transcript' or task.options.get('extract_transcript'):
            scores[ToolType.LINGZAO_API] += self.W_SCORE_TRANSCRIPT
            reasons[ToolType.LINGZAO_API].append('任务类型=口播稿/字幕提取')
            try:
                from tools.lingzao_adapter import create_lingzao
                lz = create_lingzao()
                if not lz.is_available():
                    scores[ToolType.LINGZAO_API] = -1
                    reasons[ToolType.LINGZAO_API].append('灵造 API key 未配置')
            except Exception:
                scores[ToolType.LINGZAO_API] = -1
                reasons[ToolType.LINGZAO_API].append('灵造适配器导入失败')

        # 维度 14：创作者深度画像 → LingzaoApi 独占
        if task.task_type == 'creator_profile' or task.options.get('deep_profile'):
            scores[ToolType.LINGZAO_API] += self.W_SCORE_PROFILE_DEEP
            reasons[ToolType.LINGZAO_API].append('任务类型=创作者深度画像')
            try:
                from tools.lingzao_adapter import create_lingzao
                lz = create_lingzao()
                if not lz.is_available():
                    scores[ToolType.LINGZAO_API] = -1
                    reasons[ToolType.LINGZAO_API].append('灵造 API key 未配置')
            except Exception:
                scores[ToolType.LINGZAO_API] = -1
                reasons[ToolType.LINGZAO_API].append('灵造适配器导入失败')

        # 排序
        scored = [ToolScore(t, s, reasons[t]) for t, s in scores.items()]
        scored.sort(key=lambda x: x.score, reverse=True)

        return scored

    # 域名匹配时排除过短的平台名（如 'X' → 子串误匹配）
    PLATFORM_DOMAIN_HINTS = {p.lower() for p in SOCIAL_MEDIA_PLATFORMS if len(p) >= 4}

    @staticmethod
    def _extract_domain(url: str) -> str:
        from urllib.parse import urlparse
        try:
            return urlparse(url).netloc.lower()
        except Exception:
            return ''


# ─── 调度器 v2 ───────────────────────────────────────────────

class ScrapingScheduler:
    """
    调度器 v2：加权决策 + 真实调用 + 自动降级

    使用方式：
        scheduler = ScrapingScheduler()
        result = scheduler.execute(task)

    或指定 proxy_manager：
        scheduler = ScrapingScheduler(proxy_manager=pm)
    """

    # 降级链：工具 A 失败 → 自动升级到 B → C
    FALLBACK_CHAIN = {
        ToolType.WEB_ACCESS: [ToolType.SCRAPLING, ToolType.CRAWL4AI, ToolType.BROWSER_USE],
        ToolType.AGENT_REACH: [ToolType.MEDIACRAWLER, ToolType.SCRAPLING, ToolType.CRAWL4AI],
        ToolType.HORIZON: [ToolType.AGENT_REACH, ToolType.WEB_ACCESS],  # 简报信号源失败 → 直搜社媒/网页
        ToolType.MEDIACRAWLER: [ToolType.AGENT_REACH, ToolType.SCRAPLING, ToolType.BROWSER_USE],
        ToolType.LINGZAO_API: [ToolType.MEDIACRAWLER, ToolType.AGENT_REACH, ToolType.SCRAPLING],  # v2.6: 灵造失败 → MediaCrawler→AgentReach
        ToolType.SCRAPLING: [ToolType.CRAWL4AI, ToolType.BROWSER_USE, ToolType.CLAUDE_IN_CHROME],
        ToolType.CRAWL4AI: [ToolType.BROWSER_USE, ToolType.CLAUDE_IN_CHROME],
        ToolType.BROWSER_USE: [ToolType.CLAUDE_IN_CHROME],
        ToolType.CLAUDE_IN_CHROME: [],
    }

    # 需要触发降级的 HTTP 状态码和错误特征
    RETRYABLE_ERRORS = {403, 429, 502, 503, 504}
    RETRYABLE_MSGS = {'cloudflare', 'captcha', 'bot', 'blocked', 'timeout', 'connection'}

    def __init__(
        self,
        worker_pool: Optional[BrowserWorkerPool] = None,
        proxy_manager: Optional[Any] = None,
        request_cache: Optional[Any] = None,
        max_fallback_levels: int = 3
    ):
        self.worker_pool = worker_pool
        self.proxy_manager = proxy_manager
        self.max_fallback_levels = max_fallback_levels
        self.task_history: List[Dict[str, Any]] = []
        self.scorer = ToolScorer()

        # 懒加载的工具实例
        self._tools: Dict[ToolType, Any] = {}

        # 请求缓存（懒初始化：首次执行 WebAccess 时自动创建）
        self._cache = request_cache
        if self._cache is None:
            try:
                from tools.request_cache import create_request_cache
                self._cache = create_request_cache()
                logger.info("📦 请求缓存已启用（SQLite，TTL=24h）")
            except Exception:
                logger.debug("请求缓存未启用")
        else:
            logger.info("📦 使用外部注入的请求缓存")

        # 代理管理器（若未注入则自动检测本地代理端口）
        if proxy_manager is None:
            try:
                from tools.proxy_manager import create_default_proxy_manager, ProxyType
                self.proxy_manager = create_default_proxy_manager()
                self.proxy_manager.add_proxy('http://127.0.0.1:7890', ProxyType.HTTP)
                logger.info("🔌 代理管理器已启用 → http://127.0.0.1:7890")
            except Exception as e:
                self.proxy_manager = None
                logger.debug(f"代理管理器未启用: {e}")
        else:
            self.proxy_manager = proxy_manager
            logger.info("🔌 使用外部注入的代理管理器")

        logger.info("🚀 初始化调度器 v2（加权评分 + 真实调用 + 自动降级）")

    # ─── URL 发现 ────────────────────────────────────────────

    def discover_urls(self, task: ScrapingTask) -> List[str]:
        """URL 发现 — 平台感知路由：社交平台走 agent-reach 站内搜索，开放网页走搜索引擎"""
        if task.urls and len(task.urls) > 0:
            return task.urls

        if task._discovered_urls:
            return task._discovered_urls

        # ── 分支 0：v2.5 trending 任务 → Horizon 信号源 ──
        if task.task_type == 'trending' or task.options.get('use_horizon'):
            horizon_urls = self._discover_horizon_urls(task)
            if horizon_urls:
                return horizon_urls
            # Horizon 没数据 → 降级到搜索引擎
            logger.warning("⚠️ Horizon 无数据 → 降级到搜索引擎")

        # ── 分支 1：社交平台 → agent-reach 站内搜索 ──
        if task.platform and task.platform in SOCIAL_MEDIA_PLATFORMS:
            return self._discover_social_urls(task)

        # ── 分支 2：开放网页 → 搜索引擎 / sitemap / RSS ──
        from tools.url_discovery import URLDiscoverer, DiscoveryStrategy, create_url_discoverer

        discoverer = create_url_discoverer(max_results=task.max_results)

        # 注入代理（绕过 GFW）
        if self.proxy_manager:
            try:
                import requests as req_lib
                proxy = self.proxy_manager.get_next_proxy()
                if proxy and proxy.url:
                    proxy_session = req_lib.Session()
                    proxy_session.proxies.update(
                        self.proxy_manager.get_proxy_dict(proxy.url)
                    )
                    discoverer.set_session(proxy_session)
                    logger.debug(f"  🔌 URLDiscoverer 已注入代理: {proxy.url}")
            except Exception:
                pass

        if task.query:
            result = discoverer.discover_urls(query=task.query, max_results=task.max_results)
        elif task.domain:
            result = discoverer.discover_urls(domain=task.domain, strategy=DiscoveryStrategy.SITEMAP)
        elif task.feed_url:
            result = discoverer.discover_urls(feed_url=task.feed_url, strategy=DiscoveryStrategy.RSS)
        else:
            logger.warning("⚠️ 未提供 URL / query / domain / feed_url")
            return []

        task._discovered_urls = result.urls
        logger.info(f"🔍 URL 发现完成: {result.source} → {len(result.urls)} 个 URL")
        return result.urls

    def _discover_social_urls(self, task: ScrapingTask) -> List[str]:
        """社交平台站内搜索 — 用 agent-reach 代替搜索引擎"""
        from tools.agent_reach_adapter import create_agent_reach

        ar = create_agent_reach()
        mapped_platform = ar._map_platform(task.platform)

        query = task.query or ''
        if not query:
            logger.warning(f"⚠️ 社交平台搜索({task.platform})需要 query")
            return []

        logger.info(f"📱 社交平台站内搜索: {task.platform}({mapped_platform}) '{query}'")

        try:
            result = ar.search(
                platform=mapped_platform,
                query=query,
                max_results=task.options.get('max_results', 20)
            )
        except Exception as e:
            logger.error(f"❌ agent-reach 搜索失败: {e} → 降级到搜索引擎")
            # 降级：agent-reach 不可用时回退到搜索引擎
            return self._fallback_search(task)

        urls = []
        if result.get('success') and result.get('data'):
            data = result['data']
            # 兼容多种 CLI 返回格式
            posts = data.get('posts') or data.get('results') or data.get('items') or []
            if isinstance(posts, list):
                for post in posts:
                    if isinstance(post, dict):
                        url = post.get('url') or post.get('link') or post.get('permalink') or post.get('share_url')
                        if url:
                            urls.append(url)
                    elif isinstance(post, str) and post.startswith('http'):
                        urls.append(post)

        task._discovered_urls = urls
        logger.info(f"🔍 社交平台发现: {task.platform} '{query}' → {len(urls)} 个 URL")
        return urls

    def _discover_horizon_urls(self, task: ScrapingTask) -> List[str]:
        """v2.5: Horizon 信号源 URL 发现 — 读取每日简报解析出热点链接"""
        try:
            from tools.horizon_adapter import create_horizon
        except ImportError:
            logger.debug("horizon_adapter 模块不可用")
            return []

        horizon = create_horizon()
        topic = task.query or task.options.get('topic', '')
        date = task.options.get('date')

        items = horizon.discover(
            topic=topic,
            max_results=task.max_results,
            date=date,
        )

        urls = [item.url for item in items if item.url]
        if urls:
            task._discovered_urls = urls
            logger.info(f"🛰️ Horizon 信号源发现: {len(urls)} 条热点链接")
        else:
            logger.info("🛰️ Horizon 信号源返回空（简报目录可能为空）")

        return urls

    def _fallback_search(self, task: ScrapingTask) -> List[str]:
        """agent-reach 不可用时的搜索引擎降级"""
        from tools.url_discovery import create_url_discoverer
        discoverer = create_url_discoverer(max_results=task.max_results)
        result = discoverer.discover_urls(query=f"{task.platform} {task.query}", max_results=task.max_results)
        task._discovered_urls = result.urls
        logger.info(f"🔍 搜索引擎降级: {result.source} → {len(result.urls)} 个 URL")
        return result.urls

    # ─── 决策引擎 ─────────────────────────────────────────────

    def decide_tool(self, task: ScrapingTask) -> Tuple[ToolType, List[ToolScore]]:
        """
        决策引擎 v2：加权评分多维度评估

        Args:
            task: 爬取任务

        Returns:
            (工具类型, 评分排名列表)
        """
        # 先确保有 URL
        all_urls = task.urls or task._discovered_urls or self.discover_urls(task)

        # URL 探测
        hints = {}
        if all_urls:
            hints = self._probe_urls(all_urls[:3])

        # 评分
        scored = self.scorer.evaluate(task, hints)
        best = scored[0]

        logger.info(f"🔍 决策分析:")
        for s in scored:
            logger.info(f"  {s.tool.value}: {s.score:.1f} ← {', '.join(s.reasons) if s.reasons else '无'}")
        logger.info(f"✅ 决策: {best.tool.value} (评分 {best.score:.15f})")

        task._effective_tool = best.tool
        return best.tool, scored

    # ─── URL 探测 ─────────────────────────────────────────────

    def _probe_urls(self, urls: List[str]) -> Dict[str, Any]:
        """轻量探测 URL 特征"""
        hints = {'needs_js_render': False, 'has_cloudflare': False, 'is_api_endpoint': False}

        for url in urls:
            try:
                from urllib.parse import urlparse
                parsed = urlparse(url)

                # 检查是否是 API 端点
                path = parsed.path.lower()
                if any(p in path for p in ['/api/', '/graphql', '/v1/', '/v2/', '.json']):
                    hints['is_api_endpoint'] = True
                    break

                # 快速 HEAD 请求探测
                import requests
                resp = requests.head(url, timeout=5, allow_redirects=True,
                                     headers={'User-Agent': 'Mozilla/5.0'})

                # 检查 Cloudflare 特征
                server = resp.headers.get('server', '').lower()
                if 'cloudflare' in server:
                    hints['has_cloudflare'] = True

                # 检查是否返回 JSON
                content_type = resp.headers.get('content-type', '').lower()
                if 'application/json' in content_type:
                    hints['is_api_endpoint'] = True

                # 检查是否空壳（SPA 特征）
                if 'text/html' in content_type:
                    text = resp.text[:2000].lower()
                    if not any(html_tag in text for html_tag in ['<p>', '<h1>', '<h2>', '<article']):
                        if '<div id="app"' in text or '<div id="root"' in text:
                            hints['needs_js_render'] = True

            except Exception:
                continue

        return hints

    # ─── 真实执行器 ───────────────────────────────────────────

    def execute_web_access(self, task: ScrapingTask) -> Dict[str, Any]:
        """真实调用 WebAccess 工具"""
        logger.info(f"🌐 执行 Web-access 任务: {task.id}")
        from tools.web_access import create_web_access

        urls = task._discovered_urls or task.urls or self.discover_urls(task)
        wa = create_web_access(timeout=task.options.get('timeout', 30))

        # 注入请求缓存（透明装饰 requests.Session.get）
        if self._cache is not None:
            self._cache.wrap_session(wa.session)
            logger.debug(f"  📦 请求缓存已注入")

        # 注入 ProxyManager
        if self.proxy_manager and hasattr(self.proxy_manager, 'inject_to_session'):
            self.proxy_manager.inject_to_session(wa.session)

        results = []
        if task.need_batch or len(urls) > 1:
            results = wa.fetch_batch(urls, max_concurrent=task.options.get('max_concurrent', 3))
        else:
            for url in urls:
                r = wa.fetch(url)
                results.append(r)

        success_count = sum(1 for r in results if r.get('success'))
        failed_count = len(results) - success_count

        return {
            'task_id': task.id,
            'tool': ToolType.WEB_ACCESS.value,
            'results': results,
            'total': len(results),
            'success': success_count,
            'failed': failed_count
        }

    def execute_agent_reach(self, task: ScrapingTask) -> Dict[str, Any]:
        """真实调用 AgentReachAdapter"""
        logger.info(f"📱 执行 Agent-reach 任务: {task.id}")

        from tools.agent_reach_adapter import create_agent_reach
        ar = create_agent_reach()

        results = []

        # 根据任务类型选择操作
        query = task.query or task.options.get('query', '')
        post_ids = task.options.get('post_ids', [])
        user_id = task.options.get('user_id')

        if query:
            # 搜索模式
            r = ar.search(
                platform=ar._map_platform(task.platform),
                query=query,
                max_results=task.options.get('max_results', 20)
            )
            results.append(r)
        elif post_ids:
            r = ar.get_posts(
                platform=ar._map_platform(task.platform),
                post_ids=post_ids
            )
            results = r  # get_posts 返回列表
        elif user_id:
            r = ar.get_user(
                platform=ar._map_platform(task.platform),
                user_id=user_id
            )
            results = [r]
        else:
            # 无具体操作，尝试获取 URL 中的帖子
            urls = task._discovered_urls or task.urls or self.discover_urls(task)
            post_ids = ar._extract_post_ids_from_urls(urls, task.platform)
            if post_ids:
                results = ar.get_posts(
                    platform=ar._map_platform(task.platform),
                    post_ids=post_ids
                )

        return {
            'task_id': task.id,
            'tool': ToolType.AGENT_REACH.value,
            'platform': task.platform,
            'results': results,
            'total': len(results)
        }

    def execute_scrapling(self, task: ScrapingTask) -> Dict[str, Any]:
        """真实调用 ScraplingAdapter"""
        logger.info(f"🛡️ 执行 Scrapling 任务: {task.id}")

        from tools.scrapling_adapter import create_scrapling

        sp = create_scrapling(
            use_stealth=task.options.get('use_stealth', task.need_anti_scraping),
            use_playwright=task.options.get('use_playwright', False),
            timeout=task.options.get('timeout', 30),
            retry_times=task.options.get('retry_times', 3),
            retry_delay=task.options.get('retry_delay', 2),
        )

        urls = task._discovered_urls or task.urls or self.discover_urls(task)

        # 注入 Proxy
        if self.proxy_manager:
            proxy_url = None
            if hasattr(self.proxy_manager, 'get_next_proxy'):
                proxy = self.proxy_manager.get_next_proxy()
                proxy_url = proxy.url if proxy else None

            # 如果 scrapling 支持代理，这里做注入（目前通过 requests 降级方案处理）
            if proxy_url and self.proxy_manager:
                pass  # Scrapling 的代理配置通过其自身初始化参数

        results = sp.fetch_batch(urls, max_workers=task.options.get('max_workers', 4))

        return {
            'task_id': task.id,
            'tool': ToolType.SCRAPLING.value,
            'results': results,
            'total': len(results)
        }

    def execute_browser_use(self, task: ScrapingTask) -> Dict[str, Any]:
        """真实调用 BrowserUseAdapter 或 Worker 池"""
        logger.info(f"🤖 执行 Browser-use 任务: {task.id}")

        urls = task._discovered_urls or task.urls or self.discover_urls(task)

        # 有 Worker 池且是批量
        if self.worker_pool and len(urls) > 1:
            task_configs = [
                TaskConfig(
                    id=f"{task.id}-{i}",
                    url=url,
                    timeout=task.options.get('timeout', 30000),
                    wait_time=task.options.get('wait_time', 2000),
                    screenshot_path=task.options.get('screenshot_path'),
                    cookies=task.options.get('cookies'),
                    proxy=task.options.get('proxy'),
                    headers=task.options.get('headers'),
                )
                for i, url in enumerate(urls)
            ]
            for tc in task_configs:
                self.worker_pool.submit_task(tc)

            worker_results = self.worker_pool.get_results(timeout=task.options.get('pool_timeout', 60))
            return {
                'task_id': task.id,
                'tool': ToolType.BROWSER_USE.value,
                'results': worker_results,
                'total': len(worker_results)
            }

        # 无 Worker 池：直接使用 BrowserUseAdapter
        from tools.browser_use_adapter import create_browser_use

        user_data_dir = task.options.get('user_data_dir')
        bu = create_browser_use(
            headless=task.options.get('headless', True),
            user_data_dir=user_data_dir,
            viewport_width=task.options.get('viewport_width', 1440),
            viewport_height=task.options.get('viewport_height', 900),
            proxy=task.options.get('proxy'),
        )

        results = []
        try:
            if task.options.get('screenshot'):
                for url in urls:
                    path = f"scr_{task.id}_{time.time()}.png"
                    r = {'url': url, 'screenshot': bu.screenshot(url, path)}
                    results.append(r)
            else:
                for url in urls:
                    r = bu.navigate(url)
                    results.append(r)
        except Exception as e:
            logger.error(f"❌ Browser-use 执行失败: {e}")
            results.append({'url': urls[0] if urls else '', 'success': False, 'error': str(e)})
        finally:
            bu.close()

        return {
            'task_id': task.id,
            'tool': ToolType.BROWSER_USE.value,
            'results': results,
            'total': len(results)
        }

    def execute_crawl4ai(self, task: ScrapingTask) -> Dict[str, Any]:
        """真实调用 Crawl4AI SDK — AI 增强层（第 6 层）"""
        logger.info(f"🧠 执行 Crawl4AI 任务: {task.id}（fit_markdown + LLM 提取）")

        from tools.crawl4ai_adapter import create_crawl4ai, Crawl4AIConfig

        urls = task._discovered_urls or task.urls or self.discover_urls(task)

        ca = create_crawl4ai(
            fit_markdown=task.options.get('use_fit_markdown', True),
            js_enabled=task.options.get('js_enabled', False),
            proxy=task.options.get('proxy'),
            timeout=task.options.get('timeout', 30),
            css_selector=task.options.get('css_selector'),
            bypass_cache=task.options.get('bypass_cache', True),
            verbose=task.options.get('verbose', False),
        )

        max_concurrent = task.options.get('max_concurrent', 3)
        try:
            if len(urls) > 1:
                raw_results = ca.fetch_batch(urls, max_concurrent=max_concurrent)
            else:
                raw_results = [ca.fetch(urls[0])]
        finally:
            ca.close()

        # 转换为统一格式
        results = []
        for cr in raw_results:
            if cr.success:
                content = cr.fit_markdown if task.options.get('use_fit_markdown', True) else cr.markdown
                # fit_markdown 为 AI 优化版，省 token
                results.append({
                    'url': cr.url,
                    'success': True,
                    'content': content,
                    'html': cr.html,
                    'title': cr.metadata.get('title', ''),
                    'links_count': cr.metadata.get('links', 0),
                    'source': 'crawl4ai',
                })
            else:
                results.append({
                    'url': cr.url,
                    'success': False,
                    'error': cr.error,
                    'source': 'crawl4ai',
                })

        success_count = sum(1 for r in results if r.get('success'))
        failed_count = len(results) - success_count

        total_content_len = sum(len(str(r.get('content', ''))) for r in results)
        logger.info(f"  ✅ {success_count}/{len(results)} 成功，总内容 {total_content_len:,} 字符")

        return {
            'task_id': task.id,
            'tool': ToolType.CRAWL4AI.value,
            'results': results,
            'total': len(results),
            'success': success_count,
            'failed': failed_count,
        }

    def execute_horizon(self, task: ScrapingTask) -> Dict[str, Any]:
        """v2.5: Horizon 每日热点简报信号源"""
        logger.info(f"🛰️ 执行 Horizon 信号源任务: {task.id}")
        from tools.horizon_adapter import create_horizon

        horizon = create_horizon()
        topic = task.query or task.options.get('topic', '')
        date = task.options.get('date')
        items = horizon.discover(
            topic=topic,
            max_results=task.max_results,
            date=date,
        )

        items_dicts = [item.to_dict() for item in items]

        # 把 URL 也填到 task._discovered_urls，方便后续如有降级用
        if items and not task._discovered_urls:
            task._discovered_urls = [item['url'] for item in items_dicts if item.get('url')]

        return {
            'task_id': task.id,
            'tool': ToolType.HORIZON.value,
            'topic': topic,
            'date': date,
            'items': items_dicts,
            'results': items_dicts,   # 兼容字段
            'total': len(items_dicts),
            'success': len(items_dicts) > 0,
        }

    def execute_mediacrawler(self, task: ScrapingTask) -> Dict[str, Any]:
        """v2.5: MediaCrawler 评论/反馈深度采集"""
        logger.info(f"💬 执行 MediaCrawler 任务: {task.id}")
        from tools.mediacrawler_adapter import create_mediacrawler

        mc = create_mediacrawler()
        if not mc.is_available():
            return {
                'task_id': task.id,
                'tool': ToolType.MEDIACRAWLER.value,
                'success': False,
                'error': f"MediaCrawler 仓库未安装: {mc.repo_path}",
                'results': [],
                'total': 0,
            }

        platform = task.platform or task.options.get('platform', '')
        if not platform:
            return {
                'task_id': task.id,
                'tool': ToolType.MEDIACRAWLER.value,
                'success': False,
                'error': 'MediaCrawler 任务需要 platform 参数',
                'results': [],
                'total': 0,
            }

        post_ids = task.options.get('post_ids')
        keywords = task.query or task.options.get('keywords', '')
        max_results = task.options.get('max_results', 100)

        if task.task_type == 'comments':
            result = mc.get_comments(
                platform=platform,
                post_ids=post_ids,
                keywords=keywords,
                max_results=max_results,
            )
        elif post_ids:
            result = mc.get_posts(platform=platform, post_ids=post_ids)
        elif keywords:
            result = mc.search(
                platform=platform,
                keywords=keywords,
                max_results=task.options.get('max_search_results', 20),
            )
        else:
            return {
                'task_id': task.id,
                'tool': ToolType.MEDIACRAWLER.value,
                'success': False,
                'error': 'MediaCrawler 任务需要 keywords 或 post_ids',
                'results': [],
                'total': 0,
            }

        # 解析结果
        results_data = result.get('results', []) if isinstance(result, dict) else []
        return {
            'task_id': task.id,
            'tool': ToolType.MEDIACRAWLER.value,
            'platform': platform,
            'success': result.get('success', False) if isinstance(result, dict) else False,
            'error': result.get('error') if isinstance(result, dict) else None,
            'results': results_data,
            'total': len(results_data),
        }

    def execute_lingzao(self, task: ScrapingTask) -> Dict[str, Any]:
        """v2.6: 灵造 API 执行器 — 覆盖公众号/口播稿/深度画像等独占能力"""
        logger.info(f"🎯 执行灵造 API 任务: {task.id}")
        from tools.lingzao_adapter import create_lingzao

        lz = create_lingzao()
        if not lz.is_available():
            return {
                'task_id': task.id,
                'tool': ToolType.LINGZAO_API.value,
                'success': False,
                'error': '灵造 API key 未配置（LINGZAO_API_KEY 环境变量或 ~/.lingzao/config.json）',
                'results': [],
                'total': 0,
            }

        platform = task.platform or task.options.get('platform', '')
        urls = task.urls or task._discovered_urls or []
        url = urls[0] if urls else task.options.get('url', '')
        user_id = task.options.get('user_id')

        # 按 task_type 分发
        if task.task_type == 'transcript' or task.options.get('extract_transcript'):
            video_urls = task.options.get('video_urls', urls)
            if not video_urls:
                return {
                    'task_id': task.id,
                    'tool': ToolType.LINGZAO_API.value,
                    'success': False,
                    'error': '口播稿提取需要 video_urls 参数（列表）',
                    'results': [],
                    'total': 0,
                }
            r = lz.extract_video_copy(video_urls)
            return self._pack_lingzao_result(task, r, 'transcript')

        elif task.task_type == 'creator_profile' or task.options.get('deep_profile'):
            r = lz.analyze_user_profile(
                platform=platform,
                user_id=user_id,
                url=url,
                limit=task.options.get('limit', 20),
                force_new=task.options.get('force_new', False),
            )
            return self._pack_lingzao_result(task, r, 'profile')

        elif platform in ('公众号', 'wechat_article', '微信公众号'):
            if task.options.get('get_stats'):
                r = lz.get_article_stats(url)
            elif task.options.get('get_related'):
                r = lz.get_related_articles(url)
            else:
                r = lz.get_article_detail(url)
            return self._pack_lingzao_result(task, r, 'wechat_article')

        # fallback：尝试通用 search-notes
        elif task.query and platform:
            try:
                body = {
                    "platform": lz.PLATFORM_MAP.get(platform, platform) if hasattr(lz, 'PLATFORM_MAP') else platform,
                    "query": task.query,
                    "limit": task.options.get('limit', 20),
                    "sort": task.options.get('sort', 'general'),
                }
                payload = lz._request("POST", "/api/v1/research/search-notes", body)
                items = payload.get('data', {}).get('items', [])
                return {
                    'task_id': task.id,
                    'tool': ToolType.LINGZAO_API.value,
                    'success': True,
                    'results': items,
                    'total': len(items),
                    'time_saved_minutes': 20,
                }
            except Exception as e:
                return {
                    'task_id': task.id,
                    'tool': ToolType.LINGZAO_API.value,
                    'success': False,
                    'error': str(e),
                    'results': [],
                    'total': 0,
                }

        return {
            'task_id': task.id,
            'tool': ToolType.LINGZAO_API.value,
            'success': False,
            'error': f'灵造 API 需要明确的 task_type（transcript/creator_profile）或 platform=公众号，当前 task={task.task_type}',
            'results': [],
            'total': 0,
        }

    @staticmethod
    def _pack_lingzao_result(task: "ScrapingTask", r: Dict[str, Any], kind: str) -> Dict[str, Any]:
        """统一包装灵造 API 返回"""
        return {
            'task_id': task.id,
            'tool': ToolType.LINGZAO_API.value,
            'success': r.get('success', False),
            'error': r.get('error'),
            'kind': kind,
            'results': r.get('article') or r.get('transcripts') or r.get('profile') or r.get('related') or r.get('results') or [],
            'time_saved_minutes': r.get('time_saved_minutes', 0),
            'total': 1 if r.get('success') else 0,
        }

    def execute_claude_chrome(self, task: ScrapingTask) -> Dict[str, Any]:
        """Claude in Chrome 人工监督模式"""
        logger.info(f"👁️ Claude in Chrome 任务: {task.id}")
        logger.info("⚠️ 此任务需要人工在 Chrome 中操作")

        return {
            'task_id': task.id,
            'tool': ToolType.CLAUDE_IN_CHROME.value,
            'status': 'requires_human_action',
            'message': '请打开 Claude in Chrome 扩展，手动完成操作',
            'urls': task.urls or task._discovered_urls or [],
            'note': '此层是最重方案，建议先尝试自动工具'
        }

    # ─── 降级机制 ─────────────────────────────────────────────

    def _is_retryable(self, error_msg: str) -> bool:
        """判断错误是否需要触发降级"""
        lower = error_msg.lower()
        if any(msg in lower for msg in self.RETRYABLE_MSGS):
            return True
        return False

    def _should_fallback(self, result: Dict[str, Any], tool: ToolType) -> bool:
        """判断是否应该降级到下一个工具"""
        # 空结果
        if not result.get('results'):
            return True

        # 全部失败的检查
        all_results = result.get('results', [])
        if not isinstance(all_results, list):
            all_results = [all_results]

        if not all_results:
            return True

        # 检查成功列表
        all_failed = True
        for r in all_results:
            if isinstance(r, dict) and r.get('success', False):
                all_failed = False
                break
            # 如果有 content/haml/json 说明有内容，算半成功
            if isinstance(r, dict) and any(k in r for k in ['content', 'html', 'data', 'text']):
                val = r.get('content') or r.get('html') or r.get('data') or r.get('text')
                if val and len(str(val)) > 50:
                    all_failed = False
                    break

        if all_failed:
            return True

        # 错误信息检测
        for r in all_results:
            error = None
            if isinstance(r, dict):
                error = r.get('error', '')
                # 也检查 status_code
                status = r.get('status_code', 0)
                if status in self.RETRYABLE_ERRORS:
                    return True
            if error and self._is_retryable(str(error)):
                return True

        return False

    # ─── 执行主循环 ───────────────────────────────────────────

    def execute(self, task: ScrapingTask) -> Dict[str, Any]:
        """
        执行任务的主入口

        流程:
        1. URL 发现
        2. 加权决策
        3. 执行 + 自动降级
        4. 任务历史记录

        Args:
            task: 爬取任务

        Returns:
            完整结果，包含 _fallback_chain 记录
        """
        start_time = time.time()

        # 确保有 URL
        if not task.urls and not task._discovered_urls:
            self.discover_urls(task)

        # 决策
        if task.tool_type is None:
            tool, scores = self.decide_tool(task)
        else:
            tool = task.tool_type
            scores = []

        executed_tool = task._effective_tool = tool

        # 执行器注册
        executor_map = {
            ToolType.WEB_ACCESS: self.execute_web_access,
            ToolType.AGENT_REACH: self.execute_agent_reach,
            ToolType.HORIZON: self.execute_horizon,
            ToolType.MEDIACRAWLER: self.execute_mediacrawler,
            ToolType.LINGZAO_API: self.execute_lingzao,
            ToolType.SCRAPLING: self.execute_scrapling,
            ToolType.CRAWL4AI: self.execute_crawl4ai,
            ToolType.BROWSER_USE: self.execute_browser_use,
            ToolType.CLAUDE_IN_CHROME: self.execute_claude_chrome,
        }

        # True 执行 + 降级链
        result = None
        fallback_count = 0

        while fallback_count <= self.max_fallback_levels:
            executor = executor_map.get(tool)
            if not executor:
                break

            task._fallback_chain.append(tool.value)
            result = executor(task)

            # 成功则退出
            if not self._should_fallback(result, tool):
                logger.info(f"✅ 任务 {task.id} 成功完成 (工具: {tool.value})")
                break

            # 需要降级
            chain = self.FALLBACK_CHAIN.get(tool, [])
            if fallback_count < len(chain):
                next_tool = chain[fallback_count]
                logger.warning(f"⚠️ 降级: {tool.value} → {next_tool.value}")
                tool = next_tool
                fallback_count += 1
            else:
                logger.error(f"❌ 降级耗尽，任务 {task.id} 失败")
                break

        if result is None:
            result = {
                'task_id': task.id,
                'error': 'all_tools_exhausted',
                'results': []
            }

        result['decision_scores'] = [{'tool': s.tool.value, 'score': s.score, 'reasons': s.reasons} for s in scores]
        result['fallback_chain'] = task._effective_tool.value
        result['elapsed'] = time.time() - start_time
        if not result.get('total'):
            result['total'] = len(result.get('results', []))

        # 记录历史
        self.task_history.append({
            'task_id': task.id,
            'tool': executed_tool.value,
            'timestamp': time.time(),
            'urls_count': result.get('total', 0),
            'fallback_used': executed_tool.value != tool.value,
        })

        return result

    def execute_multi_tool(self, tasks: List[ScrapingTask]) -> List[Dict[str, Any]]:
        """批量执行多个任务（跨层组合）"""
        return [self.execute(task) for task in tasks]

    def get_task_history(self) -> List[Dict[str, Any]]:
        return self.task_history

    def export_results(
        self,
        results: List[Dict[str, Any]],
        output_format: str = 'json',
        output_path: Optional[str] = None
    ) -> str:
        """导出结果"""
        if output_format == 'json':
            content = json.dumps(results, indent=2, ensure_ascii=False)

        elif output_format == 'csv':
            lines = ['url,tool,success,title,timestamp']
            for r in results:
                for item in r.get('results', []):
                    if isinstance(item, dict):
                        status = 'OK' if item.get('success') else 'FAIL'
                        title = str(item.get('title', ''))[:50]
                        ts = item.get('timestamp', '')
                        lines.append(f'{item.get("url","")},{item.get("tool","")},{status},{title},{ts}')
            content = '\n'.join(lines)

        elif output_format == 'markdown':
            lines = ['# 📊 爬取结果报告\n\n']
            for r in results:
                lines.append(f"## 任务: {r.get('task_id', '?')}\n\n")
                lines.append(f"- **工具**: {r.get('tool', '?')}\n")
                lines.append(f"- **总数**: {r.get('total', 0)}\n")
                lines.append(f"- **成功**: {r.get('success', 0)}\n")
                lines.append(f"- **失败**: {r.get('failed', 0)}\n")
                fallback = r.get('fallback_chain', '')
                if fallback:
                    lines.append(f"- **降级链**: {fallback}\n")
                elapsed = r.get('elapsed', 0)
                if elapsed:
                    lines.append(f"- **耗时**: {elapsed:.2f}s\n")
                lines.append('\n')

                # 追加详细结果
                for item in r.get('results', [])[:10]:
                    if isinstance(item, dict):
                        status = '✅' if item.get('success') else '❌'
                        url = item.get('url', '?')
                        lines.append(f"  {status} {url}\n")
                lines.append('\n')

            content = ''.join(lines)

        else:
            raise ValueError(f"不支持的输出格式: {output_format}")

        if output_path:
            if not os.path.isabs(output_path):
                output_path = os.path.abspath(output_path)
            os.makedirs(os.path.dirname(output_path), exist_ok=True)
            with open(output_path, 'w', encoding='utf-8') as f:
                f.write(content)
            logger.info(f"✅ 结果已导出到: {output_path}")
            return output_path

        return content


# ─── 便捷函数 ─────────────────────────────────────────────────

def scrape_urls(
    urls: List[str],
    need_login: bool = False,
    platform: Optional[str] = None,
    need_batch: bool = False,
    proxy_manager: Optional[Any] = None,
    worker_pool: Optional[BrowserWorkerPool] = None
) -> Dict[str, Any]:
    """快速爬取 URL 的便捷函数"""
    task = ScrapingTask(
        id=f'quick-{time.time()}',
        urls=urls,
        need_login=need_login,
        platform=platform,
        need_batch=need_batch
    )
    scheduler = ScrapingScheduler(worker_pool=worker_pool, proxy_manager=proxy_manager)
    return scheduler.execute(task)


def scrape_by_query(
    query: str,
    max_results: int = 20,
    need_batch: bool = True,
    proxy_manager: Optional[Any] = None
) -> Dict[str, Any]:
    """通过搜索关键词快速爬取"""
    task = ScrapingTask(
        id=f'query-{time.time()}',
        query=query,
        max_results=max_results,
        need_batch=need_batch
    )
    scheduler = ScrapingScheduler(proxy_manager=proxy_manager)
    return scheduler.execute(task)


def scrape_site(
    domain: str,
    max_results: int = 100,
    need_batch: bool = True,
    proxy_manager: Optional[Any] = None,
    worker_pool: Optional[BrowserWorkerPool] = None
) -> Dict[str, Any]:
    """通过 sitemap 批量爬取整个站点"""
    task = ScrapingTask(
        id=f'site-{time.time()}',
        domain=domain,
        max_results=max_results,
        need_batch=need_batch
    )
    scheduler = ScrapingScheduler(worker_pool=worker_pool, proxy_manager=proxy_manager)
    return scheduler.execute(task)


if __name__ == '__main__':
    # 测试代码
    scheduler = ScrapingScheduler()

    # 测试 1: 加权决策
    print("=" * 60)
    print("测试 1: 加权决策")
    print("=" * 60)
    task1 = ScrapingTask(
        id='test-1',
        urls=['https://example.com', 'https://example.org'],
        need_login=False
    )
    tool, scores = scheduler.decide_tool(task1)
    print(f"决策结果: {tool.value}")
    for s in scores:
        print(f"  {s.tool.value}: {s.score:.12f} — {', '.join(s.reasons) if s.reasons else 'N/A'}")

    # 测试 2: URL 发现
    print("\n" + "=" * 60)
    print("测试 2: URL 发现")
    print("=" * 60)
    from tools.url_discovery import create_url_discoverer
    discoverer = create_url_discoverer(max_results=5)
    result = discoverer.discover_from_sitemap('https://example.com')
    print(f"Sitemap 发现: {result.total_found} 个 URL")

    # 测试 3: 完整执行
    print("\n" + "=" * 60)
    print("测试 3: 完整执行")
    print("=" * 60)
    task3 = ScrapingTask(
        id='test-3',
        urls=['https://example.com'],
        need_login=False
    )
    result = scheduler.execute(task3)
    print(f"结果摘要: {result['tool']} — {result['total']} 个 URL")
    if result.get('fallback_chain'):
        print(f"降级链: {result['fallback_chain']}")
    print(f"耗时: {result.get('elapsed', 0):.2}s")