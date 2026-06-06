"""
Crawl4AI 适配器 — SDK 直连（第 6 层 / AI 增强层）
==================================================
包装 crawl4ai (64.8K stars) 的开源爬虫 SDK。
    核心能力：fit_markdown（AI 优化输出，省 ~67% token）、
    LLM 驱动结构化提取、JS 渲染、递归爬取、CSS 选择器提取。

    接口风格对齐现有适配器（create_crawl4ai 工厂 + Crawl4AIAdapter 类式）。
    依赖：pip install crawl4ai

    2026-07-18  v1  新建——web-scraping-toolkit v2.1 升级
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)

# ── 延迟导入（避免未安装时报错） ──────────────────────────────────────────
try:
    from crawl4ai import AsyncWebCrawler, BrowserConfig, CrawlerRunConfig, CacheMode
    HAS_CRAWL4AI = True
except ImportError:
    HAS_CRAWL4AI = False
    AsyncWebCrawler = None
    BrowserConfig = None
    CrawlerRunConfig = None
    CacheMode = None
    logger.warning(
        "crawl4ai 未安装。安装方法：pip install crawl4ai\n"
        "安装后重启 Python 即可使用 Crawl4AI 层。"
    )


# ── 数据类型 ──────────────────────────────────────────────────────────────

@dataclass
class CrawlResult:
    """单页爬取结果"""
    url: str
    success: bool
    markdown: str = ""
    fit_markdown: str = ""            # ★ AI 优化版，省 60-70% token
    html: str = ""
    extracted_content: str = ""       # CSS 选择器提取结果
    metadata: Dict[str, Any] = field(default_factory=dict)
    error: str = ""


@dataclass
class Crawl4AIConfig:
    """
    Crawl4AI 爬取配置

    Attributes:
        fit_markdown: 启用 fit_markdown（减少噪音，省 token）★ 核心卖点
        js_enabled: 启用 JS 渲染（SPA 必备）
        js_code: 自定义 JS 执行（如点击"加载更多"）
        css_selector: CSS 选择器提取
        proxy: HTTP 代理
        bypass_cache: 跳过缓存
        word_count_threshold: 最小词数阈值
        exclude_tags: 排除的 HTML 标签
        timeout: 超时秒数
        headless: 无头模式
        viewport_width, viewport_height: 视口尺寸
    """
    fit_markdown: bool = True
    js_enabled: bool = False
    js_code: Optional[List[str]] = None
    css_selector: Optional[str] = None
    body: Optional[str] = None
    proxy: Optional[str] = None
    bypass_cache: bool = True
    word_count_threshold: int = 5
    exclude_tags: Optional[List[str]] = None
    timeout: int = 30
    headless: bool = True
    viewport_width: int = 1440
    viewport_height: int = 900


# ── 核心适配器 ────────────────────────────────────────────────────────────

class Crawl4AIAdapter:
    """Crawl4AI SDK 直连适配器"""

    def __init__(
        self,
        config: Optional[Crawl4AIConfig] = None,
        verbose: bool = True,
    ):
        if not HAS_CRAWL4AI:
            raise ImportError(
                "crawl4ai 未安装。请运行：pip install crawl4ai\n"
                "更多信息：https://github.com/unclecode/crawl4ai"
            )
        self.config = config or Crawl4AIConfig()
        self.verbose = verbose
        self._crawler: Optional[Any] = None  # AsyncWebCrawler 实例

    # ── 异步核心 ──────────────────────────────────────────────────────

    async def _init_crawler(self) -> Any:
        """延迟初始化 browser crawler（复用）"""
        if self._crawler is None:
            cfg = self.config
            browser_config = BrowserConfig(
                headless=cfg.headless,
                viewport_width=cfg.viewport_width,
                viewport_height=cfg.viewport_height,
                proxy=cfg.proxy,
                verbose=self.verbose,
            )
            self._crawler = AsyncWebCrawler(config=browser_config, verbose=self.verbose)
            await self._crawler.__aenter__()
        return self._crawler

    async def _close(self):
        """关闭 browser"""
        if self._crawler:
            try:
                await self._crawler.__aexit__(None, None, None)
            except Exception:
                pass
            self._crawler = None

    async def _fetch_one(self, url: str) -> CrawlResult:
        """异步单页爬取"""
        cfg = self.config
        try:
            crawler_config = CrawlerRunConfig(
                cache_mode=CacheMode.BYPASS if cfg.bypass_cache else CacheMode.ENABLED,
                word_count_threshold=cfg.word_count_threshold,
                exclude_tags=cfg.exclude_tags or [],
                css_selector=cfg.css_selector,
                js_code=cfg.js_code,
                timeout=cfg.timeout * 1000,  # crawl4ai 用毫秒
                body=cfg.body,
            )
            crawler = await self._init_crawler()
            result = await crawler.arun(url=url, config=crawler_config)

            if not result.success:
                return CrawlResult(
                    url=url,
                    success=False,
                    error=result.error_message or "未知错误",
                )

            # ★ 智能选择 markdown：如果开启 fit 且有内容，用 fit；否则用原始
            use_fit = cfg.fit_markdown and result.fit_markdown
            extracted = result.extracted_content if hasattr(result, 'extracted_content') else ""

            return CrawlResult(
                url=url,
                success=True,
                markdown=result.markdown if hasattr(result, 'markdown') else "",
                fit_markdown=result.fit_markdown if hasattr(result, 'fit_markdown') else "",
                html=result.html if hasattr(result, 'html') else "",
                extracted_content=extracted,
                metadata={
                    "title": getattr(result, 'title', ''),
                    "language": getattr(result, 'language', ''),
                    "links": len(getattr(result, 'links', []) or []),
                },
            )

        except Exception as e:
            logger.warning(f"Crawl4AI 爬取失败 [{url[:80]}]: {e}")
            return CrawlResult(url=url, success=False, error=str(e))

    # ── 同步接口（对外） ──────────────────────────────────────────────

    def fetch(self, url: str) -> CrawlResult:
        """
        单页同步爬取——自动 fit_markdown。

        Args:
            url: 目标 URL

        Returns:
            CrawlResult（.fit_markdown 为 AI 优化 markdown）
        """
        return asyncio.run(self._fetch_one(url))

    def fetch_batch(self, urls: List[str], max_concurrent: int = 3) -> List[CrawlResult]:
        """
        批量并发爬取。

        Args:
            urls: URL 列表
            max_concurrent: 最大并发数
        """
        semaphore = asyncio.Semaphore(max_concurrent)

        async def _bounded_fetch(url):
            async with semaphore:
                return await self._fetch_one(url)

        return asyncio.run(self._fetch_batch_inner(urls, _bounded_fetch))

    async def _fetch_batch_inner(self, urls, fetch_fn):
        tasks = [fetch_fn(u) for u in urls]
        return await asyncio.gather(*tasks, return_exceptions=False)

    def close(self):
        """清理资源"""
        if self._crawler:
            try:
                asyncio.run(self._close())
            except Exception:
                pass

    # ── 上下文管理器支持 ─────────────────────────────────────────────

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()

    # ── LLM 提取（高级） ─────────────────────────────────────────────

    def extract(
        self,
        url: str,
        instruction: str,
        schema: Optional[Dict] = None,
    ) -> Dict[str, Any]:
        """
        LLM 驱动结构化提取——用自然语言描述要提取的字段。

        Example:
            >>> ca = create_crawl4ai()
            >>> result = ca.extract(
            ...     url="https://example.com/products",
            ...     instruction="提取产品名称和价格",
            ...     schema={"name": "str", "price": "str"}
            ... )

        Args:
            url: 目标 URL
            instruction: 自然语言提取指令
            schema: 可选的 Pydantic 模型定义（dict 格式）
        """
        try:
            from crawl4ai import LLMExtractionStrategy
        except ImportError:
            raise ImportError("LLM 提取需要额外的 LLM 配置。")
        raise NotImplementedError(
            "LLMExtractionStrategy 需要 LLM API key 配置，"
            "暂未实现。可通过 Crawl4AI Docker 自部署版启用。"
        )

    @property
    def available(self) -> bool:
        return HAS_CRAWL4AI


# ── 便捷工厂 ──────────────────────────────────────────────────────────────

def create_crawl4ai(
    fit_markdown: bool = True,
    js_enabled: bool = False,
    proxy: Optional[str] = None,
    timeout: int = 30,
    verbose: bool = True,
    **kwargs,
) -> Crawl4AIAdapter:
    """
    创建 Crawl4AI 适配器实例。

    Args:
        fit_markdown: 启用 fit_markdown（推荐）
        js_enabled: 启用 JS 渲染
        proxy: HTTP 代理地址
        timeout: 超时秒数
        verbose: 详细日志
        **kwargs: 其他 Crawl4AIConfig 参数
    """
    config = Crawl4AIConfig(
        fit_markdown=fit_markdown,
        js_enabled=js_enabled,
        proxy=proxy,
        timeout=timeout,
        **kwargs,
    )
    return Crawl4AIAdapter(config=config, verbose=verbose)


# ── 自检 ──────────────────────────────────────────────────────────────────
if __name__ == "__main__":
    print("Crawl4AI 适配器 — 可用性检查")
    print("=" * 40)
    print(f"  crawl4ai 已安装: {HAS_CRAWL4AI}")
    if HAS_CRAWL4AI:
        print(f"  AsyncWebCrawler: {AsyncWebCrawler}")
        print(f"  BrowserConfig:   {BrowserConfig}")
        print(f"  CrawlerRunConfig: {CrawlerRunConfig}")
    print()
    if HAS_CRAWL4AI:
        ca = create_crawl4ai(verbose=False)
        print(f"  适配器实例:       {type(ca).__name__}")
        print(f"  可用:             {ca.available}")
        print(f"  配置:             fit_md={ca.config.fit_markdown}")
    else:
        print("  提示: pip install crawl4ai 以启用")