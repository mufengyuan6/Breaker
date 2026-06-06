#!/usr/bin/env python3
"""
URL 发现层 — 自动发现需要抓取的 URL 列表

核心能力：
1. 搜索引擎集成（DuckDuckGo → Google → Bing 链路）→ 搜索关键词返回 URL 列表
2. Sitemap.xml 解析 → 从站点地图发现所有页面
3. RSS/Atom Feed 解析 → 从订阅源发现最新内容
4. 统一入口 discover_urls() → 按策略自动选择发现方式
5. v2.3: DuckDuckGo 国内可访问（零 API key）+ 降级链路 + session 代理注入

何时使用：
- 用户只有关键词/域名，没有具体 URL
- 需要批量发现某个站点的所有页面
- 需要搜索某个话题的相关页面
"""

from typing import Dict, Any, Optional, List
from dataclasses import dataclass, field
from enum import Enum
import logging
import time
import re
import xml.etree.ElementTree as ET
from urllib.parse import urljoin, urlparse

logger = logging.getLogger(__name__)

try:
    import requests
    from bs4 import BeautifulSoup
except ImportError:
    requests = None
    BeautifulSoup = None

# DuckDuckGo SDK（延迟检查，不装也不报错）
try:
    from duckduckgo_search import DDGS
    HAS_DDG = True
except ImportError:
    DDGS = None
    HAS_DDG = False


class DiscoveryStrategy(Enum):
    """发现策略"""
    SEARCH_DDG = 'ddg'        # DuckDuckGo — 国内可访问
    SEARCH_GOOGLE = 'google'
    SEARCH_BING = 'bing'
    SITEMAP = 'sitemap'
    RSS = 'rss'
    HORIZON = 'horizon'       # v2.5: Horizon 每日热点简报信号源
    AUTO = 'auto'             # 自动选择（DDG → Google → Bing 降级链）


@dataclass
class DiscoveryResult:
    """发现结果"""
    urls: List[str] = field(default_factory=list)
    source: str = ''
    total_found: int = 0
    elapsed: float = 0.0
    error: Optional[str] = None


class URLDiscoverer:
    """URL 自动发现器"""

    # 常见 sitemap 路径
    COMMON_SITEMAP_PATHS = [
        '/sitemap.xml',
        '/sitemap_index.xml',
        '/sitemap-index.xml',
        '/sitemap.php',
        '/sitemap.txt',
        '/sitemaps/sitemap.xml',
        '/wp-sitemap.xml',           # WordPress
        '/sitemap.xml.gz',
    ]

    # robots.txt 中常见的 sitemap 声明
    ROBOTS_TXT = '/robots.txt'

    def __init__(self, timeout: int = 30, user_agent: Optional[str] = None, max_results: int = 50):
        self.timeout = timeout
        self.max_results = max_results
        self.user_agent = user_agent or (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/120.0.0.0 Safari/537.36"
        )
        self.session = self._create_session() if requests else None

    def _create_session(self):
        if requests is None:
            return None
        s = requests.Session()
        s.headers.update({"User-Agent": self.user_agent})
        return s

    def set_session(self, session):
        """注入外部 requests session（如经 ProxyManager 代理的 session）"""
        self.session = session
        logger.info("🔌 URL 发现器已注入外部 session")

    # ─── DuckDuckGo 搜索（国内可访问，零 API key）─────────────

    def search_duckduckgo(self, query: str, max_results: int = None) -> DiscoveryResult:
        """
        DuckDuckGo 搜索 → 结构化结果（零 API key，国内可访问）

        使用 duckduckgo_search SDK，返回 title/url/description 结构化数据。

        Args:
            query: 搜索关键词
            max_results: 最大结果数

        Returns:
            DiscoveryResult
        """
        if max_results is None:
            max_results = self.max_results

        start_time = time.time()

        if not HAS_DDG:
            return DiscoveryResult(
                urls=[],
                source='ddg',
                error='duckduckgo_search not installed (pip install duckduckgo_search)',
                elapsed=time.time() - start_time
            )

        try:
            ddgs = DDGS()
            results = list(ddgs.text(query, max_results=min(max_results, 50)))
            urls = []
            for r in results:
                href = r.get('href') or r.get('url') or ''
                if href and href.startswith('http'):
                    urls.append(href)

            logger.info(f"✅ DuckDuckGo 搜索: '{query}' → {len(urls)} 个 URL")
            return DiscoveryResult(
                urls=urls,
                source='ddg',
                total_found=len(urls),
                elapsed=time.time() - start_time
            )
        except Exception as e:
            logger.error(f"❌ DuckDuckGo 搜索失败: {e}")
            return DiscoveryResult(
                urls=[],
                source='ddg',
                error=str(e),
                elapsed=time.time() - start_time
            )

    # ─── 搜索引擎集成 ─────────────────────────────────────────

    def search_google(self, query: str, max_results: int = None) -> DiscoveryResult:
        """
        Google 搜索 → 返回结果 URL 列表

        Args:
            query: 搜索关键词
            max_results: 最大结果数

        Returns:
            DiscoveryResult
        """
        if max_results is None:
            max_results = self.max_results

        start_time = time.time()
        urls = []

        try:
            if self.session is None:
                return DiscoveryResult(
                    urls=[],
                    source='google',
                    error='requests not installed'
                )

            # 构造 Google 搜索 URL
            search_url = f"https://www.google.com/search?q={requests.utils.quote(query)}&num={min(max_results, 100)}"

            response = self.session.get(search_url, timeout=self.timeout)
            if response.status_code != 200:
                return DiscoveryResult(
                    urls=[],
                    source='google',
                    error=f'HTTP {response.status_code}',
                    elapsed=time.time() - start_time
                )

            soup = BeautifulSoup(response.text, 'html.parser')

            # 提取搜索结果中的链接
            for link in soup.find_all('a'):
                href = link.get('href', '')
                # Google 搜索结果链接通常以 /url?q= 开头
                if href.startswith('/url?q=') or href.startswith('/url?esrc='):
                    match = re.search(r'[?&](?:q|url)=([^&]+)', href)
                    if match:
                        real_url = requests.utils.unquote(match.group(1))
                        if real_url.startswith('http') and 'google.com' not in real_url:
                            urls.append(real_url)
                elif href.startswith('http') and 'google.com' not in href:
                    if href not in urls:
                        urls.append(href)

            urls = urls[:max_results]
            logger.info(f"✅ Google 搜索: '{query}' → {len(urls)} 个 URL")

            return DiscoveryResult(
                urls=urls,
                source='google',
                total_found=len(urls),
                elapsed=time.time() - start_time
            )

        except Exception as e:
            logger.error(f"❌ Google 搜索失败: {e}")
            return DiscoveryResult(
                urls=[],
                source='google',
                error=str(e),
                elapsed=time.time() - start_time
            )

    def search_bing(self, query: str, max_results: int = None) -> DiscoveryResult:
        """
        Bing 搜索 → 返回结果 URL 列表

        Args:
            query: 搜索关键词
            max_results: 最大结果数

        Returns:
            DiscoveryResult
        """
        if max_results is None:
            max_results = self.max_results

        start_time = time.time()
        urls = []

        try:
            if self.session is None:
                return DiscoveryResult(
                    urls=[],
                    source='bing',
                    error='requests not installed'
                )

            search_url = f"https://www.bing.com/search?q={requests.utils.quote(query)}&count={min(max_results, 50)}"

            response = self.session.get(search_url, timeout=self.timeout)
            if response.status_code != 200:
                return DiscoveryResult(
                    urls=[],
                    source='bing',
                    error=f'HTTP {response.status_code}',
                    elapsed=time.time() - start_time
                )

            soup = BeautifulSoup(response.text, 'html.parser')

            # Bing 搜索结果在 <li class="b_algo"> 中的 <a> 标签
            for result in soup.find_all('li', class_='b_algo'):
                link = result.find('a', href=True)
                if link:
                    href = link['href']
                    if href.startswith('http') and 'bing.com' not in href:
                        urls.append(href)

            # 备选：直接提取所有外部链接
            if not urls:
                for link in soup.find_all('a', href=True):
                    href = link['href']
                    if href.startswith('http') and 'bing.com' not in href and 'microsoft.com' not in href:
                        if href not in urls:
                            urls.append(href)

            urls = urls[:max_results]
            logger.info(f"✅ Bing 搜索: '{query}' → {len(urls)} 个 URL")

            return DiscoveryResult(
                urls=urls,
                source='bing',
                total_found=len(urls),
                elapsed=time.time() - start_time
            )

        except Exception as e:
            logger.error(f"❌ Bing 搜索失败: {e}")
            return DiscoveryResult(
                urls=[],
                source='bing',
                error=str(e),
                elapsed=time.time() - start_time
            )

    # ─── Sitemap 解析 ─────────────────────────────────────────

    def discover_from_sitemap(self, domain: str) -> DiscoveryResult:
        """
        从 sitemap.xml 发现站点的所有 URL

        Args:
            domain: 域名（如 https://example.com）

        Returns:
            DiscoveryResult
        """
        start_time = time.time()
        domain = domain.rstrip('/')

        if self.session is None:
            return DiscoveryResult(urls=[], source='sitemap', error='requests not installed')

        # 1. 先尝试 robots.txt 中声明的 sitemap
        sitemap_urls = self._find_sitemaps_from_robots(domain)

        # 2. 如果 robots.txt 没找到，尝试常见路径
        if not sitemap_urls:
            sitemap_urls = self._probe_common_sitemaps(domain)

        if not sitemap_urls:
            return DiscoveryResult(
                urls=[],
                source='sitemap',
                error='no sitemap found',
                elapsed=time.time() - start_time
            )

        # 3. 解析所有 sitemap
        all_urls = []
        for sitemap_url in sitemap_urls:
            urls = self._parse_sitemap(sitemap_url, domain)
            all_urls.extend(urls)

        # 去重并限制数量
        all_urls = list(dict.fromkeys(all_urls))[:self.max_results]
        logger.info(f"✅ Sitemap 发现: {domain} → {len(all_urls)} 个 URL")

        return DiscoveryResult(
            urls=all_urls,
            source='sitemap',
            total_found=len(all_urls),
            elapsed=time.time() - start_time
        )

    def _find_sitemaps_from_robots(self, domain: str) -> List[str]:
        """从 robots.txt 提取 sitemap URL"""
        try:
            robots_url = f"{domain}/robots.txt"
            resp = self.session.get(robots_url, timeout=10)
            if resp.status_code == 200:
                sitemaps = []
                for line in resp.text.split('\n'):
                    line = line.strip().lower()
                    if line.startswith('sitemap:'):
                        url = line.split(':', 1)[1].strip()
                        sitemaps.append(url)
                return sitemaps
        except Exception:
            pass
        return []

    def _probe_common_sitemaps(self, domain: str) -> List[str]:
        """探测常见 sitemap 路径"""
        found = []
        for path in self.COMMON_SITEMAP_PATHS:
            try:
                url = urljoin(domain, path)
                resp = self.session.head(url, timeout=5, allow_redirects=True)
                if resp.status_code == 200:
                    found.append(url)
                    break  # 找到一个就够了
            except Exception:
                continue
        return found

    def _parse_sitemap(self, sitemap_url: str, domain: str) -> List[str]:
        """解析 sitemap XML，提取所有 URL"""
        urls = []
        try:
            resp = self.session.get(sitemap_url, timeout=self.timeout)
            if resp.status_code != 200:
                return urls

            # 处理 gzip 压缩的 sitemap
            content = resp.content
            if sitemap_url.endswith('.gz'):
                import gzip
                content = gzip.decompress(content)

            root = ET.fromstring(content)

            # XML namespace 处理
            ns = {'sm': 'http://www.sitemaps.org/schemas/sitemap/0.9'}

            # 检查是否是 sitemap index（包含子 sitemap）
            sitemap_refs = root.findall('.//sm:sitemap/sm:loc', ns)
            if not sitemap_refs:
                sitemap_refs = root.findall('.//{http://www.sitemaps.org/schemas/sitemap/0.9}sitemap/{http://www.sitemaps.org/schemas/sitemap/0.9}loc')

            if sitemap_refs:
                # 这是 sitemap index，递归解析子 sitemap
                for ref in sitemap_refs:
                    child_url = ref.text.strip() if ref.text else ''
                    if child_url:
                        child_urls = self._parse_sitemap(child_url, domain)
                        urls.extend(child_urls)
            else:
                # 直接提取 URL
                url_elements = root.findall('.//sm:url/sm:loc', ns)
                if not url_elements:
                    url_elements = root.findall('.//{http://www.sitemaps.org/schemas/sitemap/0.9}url/{http://www.sitemaps.org/schemas/sitemap/0.9}loc')
                if not url_elements:
                    # fallback: 不用 namespace
                    url_elements = root.findall('.//loc')

                for elem in url_elements:
                    url_text = elem.text.strip() if elem.text else ''
                    if url_text and url_text.startswith('http'):
                        urls.append(url_text)

        except ET.ParseError:
            logger.warning(f"⚠️ Sitemap XML 解析失败: {sitemap_url}")
        except Exception as e:
            logger.warning(f"⚠️ Sitemap 解析异常: {sitemap_url} - {e}")

        return urls

    # ─── RSS/Atom Feed 解析 ──────────────────────────────────

    def discover_from_rss(self, feed_url: str, max_results: int = None) -> DiscoveryResult:
        """
        从 RSS/Atom Feed 发现最新内容的 URL

        Args:
            feed_url: RSS/Atom feed URL
            max_results: 最大结果数

        Returns:
            DiscoveryResult
        """
        if max_results is None:
            max_results = self.max_results

        start_time = time.time()

        try:
            if self.session is None:
                return DiscoveryResult(urls=[], source='rss', error='requests not installed')

            resp = self.session.get(feed_url, timeout=self.timeout)
            if resp.status_code != 200:
                return DiscoveryResult(
                    urls=[],
                    source='rss',
                    error=f'HTTP {resp.status_code}',
                    elapsed=time.time() - start_time
                )

            root = ET.fromstring(resp.content)
            urls = []

            # RSS 2.0: <item><link>...</link></item>
            for item in root.findall('.//item/link'):
                url = item.text.strip() if item.text else ''
                if url and url.startswith('http'):
                    urls.append(url)

            # Atom: <entry><link href="..."/></entry>
            if not urls:
                ns = {'atom': 'http://www.w3.org/2005/Atom'}
                for link in root.findall('.//atom:entry/atom:link', ns):
                    href = link.get('href', '')
                    if href and href.startswith('http'):
                        urls.append(href)

            urls = urls[:max_results]
            logger.info(f"✅ RSS 发现: {feed_url} → {len(urls)} 个 URL")

            return DiscoveryResult(
                urls=urls,
                source='rss',
                total_found=len(urls),
                elapsed=time.time() - start_time
            )

        except ET.ParseError:
            return DiscoveryResult(
                urls=[],
                source='rss',
                error='XML parse failed',
                elapsed=time.time() - start_time
            )
        except Exception as e:
            logger.error(f"❌ RSS 发现失败: {e}")
            return DiscoveryResult(
                urls=[],
                source='rss',
                error=str(e),
                elapsed=time.time() - start_time
            )

    # ─── Horizon 每日热点简报 ────────────────────────────────────

    def discover_from_horizon(
        self,
        topic: str = "",
        max_results: int = None,
        date: Optional[str] = None,
        horizon_path: Optional[str] = None,
    ) -> "DiscoveryResult":
        """
        v2.5: 从 Horizon 每日热点简报发现 URL

        Horizon 是自托管 AI 新闻雷达，聚合 HN/Reddit/RSS/Telegram/GitHub/Twitter
        每日输出 Markdown 简报到 data/summaries/ 目录。本方法解析这些简报，
        返回结构化 URL 列表（按 AI 评分排序）。

        Args:
            topic: 关键词过滤（可选）
            max_results: 最大结果数
            date: 指定日期 YYYY-MM-DD（可选）
            horizon_path: Horizon 仓库本地路径（可选，默认读 HORIZON_PATH 环境变量）

        Returns:
            DiscoveryResult: source 标记为 'horizon'
        """
        if max_results is None:
            max_results = self.max_results

        start_time = time.time()

        try:
            from tools.horizon_adapter import create_horizon
            horizon = create_horizon(horizon_path=horizon_path)
            result = horizon.discover_urls(topic=topic, max_results=max_results, date=date)
            result.elapsed = time.time() - start_time
            return result
        except ImportError:
            return DiscoveryResult(
                urls=[],
                source='horizon',
                error='horizon_adapter not available',
                elapsed=time.time() - start_time,
            )
        except Exception as e:
            logger.error(f"❌ Horizon 发现失败: {e}")
            return DiscoveryResult(
                urls=[],
                source='horizon',
                error=str(e),
                elapsed=time.time() - start_time,
            )

    # ─── 统一入口 ─────────────────────────────────────────────

    def discover_urls(
        self,
        query: Optional[str] = None,
        domain: Optional[str] = None,
        feed_url: Optional[str] = None,
        strategy: DiscoveryStrategy = DiscoveryStrategy.AUTO,
        max_results: int = None
    ) -> DiscoveryResult:
        """
        统一入口：根据输入自动选择发现策略

        优先级：
        1. 有 query + strategy=auto → 先 Google 再 Bing（合并去重）
        2. 有 domain + strategy=auto → sitemap + robots.txt
        3. 有 feed_url → RSS 解析
        4. 明确 strategy → 强制使用指定策略

        Args:
            query: 搜索关键词
            domain: 域名
            feed_url: RSS feed URL
            strategy: 发现策略（auto / google / bing / sitemap / rss）
            max_results: 最大结果数

        Returns:
            DiscoveryResult
        """
        if max_results is None:
            max_results = self.max_results

        start_time = time.time()

        # 策略分发
        if strategy == DiscoveryStrategy.AUTO:
            if query:
                # v2.3: DDG 优先（国内可访问），失败降级 Google → Bing
                ddg_result = self.search_duckduckgo(query, max_results)
                if ddg_result.urls:
                    # DDG 成功，Google/Bing 作为补充异步跑（不阻塞）
                    google_result = self.search_google(query, max_results)
                    bing_result = self.search_bing(query, max_results)
                    all_urls = list(dict.fromkeys(
                        ddg_result.urls + google_result.urls + bing_result.urls
                    ))[:max_results]
                    source = f'ddg:{ddg_result.total_found}_g:{google_result.total_found}_b:{bing_result.total_found}'
                else:
                    # DDG 失败 → 降级 Google → Bing
                    logger.warning(f"⚠️ DDG 搜索失败({ddg_result.error}) → 降级 Google + Bing")
                    google_result = self.search_google(query, max_results)
                    bing_result = self.search_bing(query, max_results)
                    all_urls = list(dict.fromkeys(google_result.urls + bing_result.urls))[:max_results]
                    source = f'google+{google_result.total_found}_bing+{bing_result.total_found}'

                return DiscoveryResult(
                    urls=all_urls,
                    source=source,
                    total_found=len(all_urls),
                    elapsed=time.time() - start_time
                )

            elif domain:
                return self.discover_from_sitemap(domain)

            elif feed_url:
                return self.discover_from_rss(feed_url, max_results)

            else:
                return DiscoveryResult(
                    urls=[],
                    source='auto',
                    error='no query, domain, or feed_url provided',
                    elapsed=0
                )

        elif strategy == DiscoveryStrategy.SEARCH_DDG:
            return self.search_duckduckgo(query or '', max_results)

        elif strategy == DiscoveryStrategy.SEARCH_GOOGLE:
            return self.search_google(query or '', max_results)

        elif strategy == DiscoveryStrategy.SEARCH_BING:
            return self.search_bing(query or '', max_results)

        elif strategy == DiscoveryStrategy.SITEMAP:
            return self.discover_from_sitemap(domain or '')

        elif strategy == DiscoveryStrategy.RSS:
            return self.discover_from_rss(feed_url or '', max_results)

        elif strategy == DiscoveryStrategy.HORIZON:
            # v2.5: Horizon 每日热点简报 — query 作为 topic 关键词
            return self.discover_from_horizon(
                topic=query or '',
                max_results=max_results,
            )

        else:
            return DiscoveryResult(urls=[], source='unknown', error=f'invalid strategy: {strategy}')


# ─── 工厂函数 ─────────────────────────────────────────────────

def create_url_discoverer(**kwargs) -> URLDiscoverer:
    """创建 URL 发现器实例"""
    return URLDiscoverer(**kwargs)