#!/usr/bin/env python3
"""
Scrapling 适配器 — 第 3 层：反爬绕过 / 自适应解析 / 批量抓取

核心能力：
1. 自适应解析：自动适应网页改版
2. 反爬绕过：Cloudflare 等常见反爬
3. 三级升级：静态 → JS 渲染 → 反爬隐身
4. 批量爬取：按域名分组并行（同域名串行防封，跨域名并行提速）

何时使用：
- 需要绕过反爬（Cloudflare 等）
- 页面经常改版
- 需要批量抓取大量页面
"""

from typing import Dict, Any, Optional, List, Callable
from dataclasses import dataclass
from concurrent.futures import ThreadPoolExecutor, as_completed
from urllib.parse import urlparse
from collections import defaultdict
import logging
import time
import threading

logger = logging.getLogger(__name__)

try:
    from scrapling import Fetcher as ScraplingFetcher
    HAS_SCRAPLING = True
except ImportError:
    HAS_SCRAPLING = False
    logger.warning("⚠️ scrapling 未安装。用 pip install scrapling 安装.")


class ScraplingAdapter:
    """Scrapling 反爬绕过适配器"""
    
    def __init__(
        self,
        auto_match: bool = True,
        retry_times: int = 3,
        retry_delay: int = 2,
        timeout: int = 30,
        use_stealth: bool = False,
        use_playwright: bool = False
    ):
        self.auto_match = auto_match
        self.retry_times = retry_times
        self.retry_delay = retry_delay
        self.timeout = timeout
        self.use_stealth = use_stealth
        self.use_playwright = use_playwright
        self.fetcher = None
        
        if HAS_SCRAPLING:
            self._init_fetcher()
    
    def _init_fetcher(self):
        """初始化 Scrapling Fetcher"""
        try:
            if self.use_stealth:
                from scrapling import StealthFetcher
                self.fetcher = StealthFetcher(
                    auto_match=self.auto_match,
                    retry_times=self.retry_times,
                    retry_delay=self.retry_delay,
                    timeout=self.timeout
                )
                logger.info("🔒 Scrapling Stealth 模式已启用")
            
            elif self.use_playwright:
                from scrapling import PlayWrightFetcher
                self.fetcher = PlayWrightFetcher(
                    auto_match=self.auto_match,
                    headless=True,
                    retry_times=self.retry_times,
                    retry_delay=self.retry_delay,
                    timeout=self.timeout
                )
                logger.info("🎭 Scrapling Playwright 模式已启用")
            
            else:
                self.fetcher = ScraplingFetcher(
                    auto_match=self.auto_match,
                    retry_times=self.retry_times,
                    retry_delay=self.retry_delay,
                    timeout=self.timeout
                )
                logger.info("✅ Scrapling 基础模式已启用")
        
        except Exception as e:
            logger.error(f"❌ Scrapling 初始化失败: {e}")
    
    def fetch(self, url: str, **kwargs) -> Dict[str, Any]:
        """
        反爬绕过抓取
        
        Args:
            url: 目标 URL
            **kwargs: 额外参数
        
        Returns:
            爬取结果
        """
        if not HAS_SCRAPLING or not self.fetcher:
            return self._fallback_fetch(url)
        
        start_time = time.time()
        
        try:
            response = self.fetcher.get(url)
            elapsed = time.time() - start_time
            
            result = {
                'url': url,
                'success': response.status == 200,
                'status_code': response.status,
                'html': response.text if hasattr(response, 'text') else '',
                'content': str(response.content)[:1000] if hasattr(response, 'content') else '',
                'elapsed': elapsed
            }
            
            # 提取结构化数据
            if hasattr(response, 'css'):
                result['title'] = response.css('title::text').get()
                
                # 提取所有链接
                links = response.css('a::attr(href)').getall()
                result['links'] = links[:50] if links else []
                
                # 提取所有图片
                images = response.css('img::attr(src)').getall()
                result['images'] = images[:20] if images else []
            
            logger.info(f"✅ Scrapling 抓取成功: {url} (stealth={self.use_stealth})")
            return result
        
        except Exception as e:
            elapsed = time.time() - start_time
            logger.error(f"❌ Scrapling 抓取失败: {url} - {e}")
            return {
                'url': url,
                'success': False,
                'error': str(e),
                'elapsed': elapsed
            }
    
    def fetch_batch(
        self,
        urls: List[str],
        callback: Optional[Callable] = None,
        max_workers: int = 4
    ) -> List[Dict[str, Any]]:
        """
        批量抓取 — v2.3 按域名分组并行

        策略：
        - 同域名 URL 串行（防止触发反爬/DDoS 检测）
        - 不同域名之间并行（ThreadPoolExecutor）
        - 并行上限 = max_workers

        Args:
            urls: URL 列表
            callback: 每个 URL 完成后的回调
            max_workers: 最大并发域名数

        Returns:
            结果列表（保持原始顺序）
        """
        if len(urls) <= 1:
            results = []
            for url in urls:
                r = self.fetch(url)
                results.append(r)
                if callback:
                    callback(url, r)
            return results

        # 按域名分组
        groups = defaultdict(list)
        for url in urls:
            try:
                domain = urlparse(url).netloc
            except Exception:
                domain = '__unknown__'
            groups[domain].append(url)

        # 收集结果（保持原始 URL 顺序）
        url_to_result: Dict[str, Dict[str, Any]] = {}
        lock = threading.Lock()

        def _fetch_domain_group(domain: str, group_urls: List[str]):
            """单个域名组内串行抓取"""
            for url in group_urls:
                logger.info(f"📥 [{domain}] 抓取: {url}")
                result = self.fetch(url)
                with lock:
                    url_to_result[url] = result
                if callback:
                    callback(url, result)

        logger.info(f"🔄 批量抓取: {len(urls)} 个 URL / {len(groups)} 个域名 / {min(max_workers, len(groups))} 路并行")

        with ThreadPoolExecutor(max_workers=min(max_workers, len(groups))) as executor:
            futures = {
                executor.submit(_fetch_domain_group, domain, group_urls): domain
                for domain, group_urls in groups.items()
            }
            for future in as_completed(futures):
                domain = futures[future]
                try:
                    future.result()
                except Exception as e:
                    logger.error(f"❌ 域名组 {domain} 抓取异常: {e}")

        # 按原始顺序返回
        return [url_to_result.get(url, {'url': url, 'success': False, 'error': 'not fetched'}) for url in urls]
    
    def extract_articles(self, url: str) -> List[Dict[str, str]]:
        """
        提取文章列表（自适应解析示例）
        
        Args:
            url: 页面 URL
        
        Returns:
            文章列表
        """
        result = self.fetch(url)
        if not result['success']:
            return []
        
        articles = []
        
        if hasattr(self.fetcher, 'get'):
            response = result  # 重新获取
            response = self.fetcher.get(url)
            
            if hasattr(response, 'css'):
                # 尝试多种选择器（自适应）
                selectors = [
                    '.article-item', '.post-item',
                    '[data-article]', 'article',
                    '.blog-post', '.entry',
                    '.card', '.item'
                ]
                
                for selector in selectors:
                    items = response.css(selector)
                    if items:
                        for item in items[:20]:
                            articles.append({
                                'title': item.css('h2::text, h3::text, .title::text').get('') or '',
                                'link': item.css('a::attr(href)').get('') or '',
                                'date': item.css('.date::text, time::text, .meta::text').get('') or '',
                                'summary': item.css('p::text, .summary::text, .desc::text').get('') or ''
                            })
                        break
        
        return articles
    
    def _fallback_fetch(self, url: str) -> Dict[str, Any]:
        """
        Scrapling 不可用时的降级方案
        
        Args:
            url: 目标 URL
        
        Returns:
            结果（含降级提示）
        """
        logger.warning("⚠️ 降级为 requests 抓取（功能受限）")
        
        import requests
        try:
            response = requests.get(
                url,
                timeout=self.timeout,
                headers={
                    "User-Agent": (
                        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                        "AppleWebKit/537.36 (KHTML, like Gecko) "
                        "Chrome/120.0.0.0 Safari/537.36"
                    )
                }
            )
            
            return {
                'url': url,
                'success': response.status_code == 200,
                'status_code': response.status_code,
                'html': response.text,
                'fallback': True,
                'note': 'Scrapling 未安装，使用 requests 降级'
            }
        
        except Exception as e:
            return {
                'url': url,
                'success': False,
                'error': str(e),
                'fallback': True
            }


# 工厂函数
def create_scrapling(
    use_stealth: bool = False,
    use_playwright: bool = False,
    **kwargs
) -> ScraplingAdapter:
    """创建 Scrapling 适配器的便捷函数"""
    return ScraplingAdapter(
        use_stealth=use_stealth,
        use_playwright=use_playwright,
        **kwargs
    )
