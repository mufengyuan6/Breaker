"""Web Scraping Toolkit 工具包 — v2.6（+ 灵造远程 API 独占能力）"""

from .web_access import WebAccess, create_web_access
from .agent_reach_adapter import AgentReachAdapter, create_agent_reach
from .horizon_adapter import HorizonAdapter, HorizonItem, create_horizon
from .mediacrawler_adapter import MediaCrawlerAdapter, create_mediacrawler
from .lingzao_adapter import (
    LingzaoAdapter, LingzaoError, LingzaoApiError,
    WechatArticle, VideoTranscript, CreatorProfile,
    PLATFORM_MAP as LINGZAO_PLATFORM_MAP,
    TIME_SAVED_MINUTES as LINGZAO_TIME_SAVED,
    PUBLIC_SERVICE_ERROR_LABELS as LINGZAO_ERROR_LABELS,
    create_lingzao,
)
from .scrapling_adapter import ScraplingAdapter, create_scrapling
from .crawl4ai_adapter import Crawl4AIAdapter, CrawlResult, Crawl4AIConfig, create_crawl4ai
from .browser_use_adapter import BrowserUseAdapter, create_browser_use
from .url_discovery import URLDiscoverer, DiscoveryStrategy, DiscoveryResult, create_url_discoverer, HAS_DDG
from .proxy_manager import ProxyManager, ProxyConfig, ProxyType, RateLimitConfig, create_proxy_manager, create_default_proxy_manager
from .request_cache import RequestCache, CacheStats, create_request_cache
from .nitter_fetcher import NitterFetcher, NitterPost, NITTER_INSTANCES, fetch_user_rss, fetch_user_timeline

__all__ = [
    'WebAccess', 'create_web_access',
    'AgentReachAdapter', 'create_agent_reach',
    'HorizonAdapter', 'HorizonItem', 'create_horizon',
    'MediaCrawlerAdapter', 'create_mediacrawler',
    'LingzaoAdapter', 'LingzaoError', 'LingzaoApiError',
    'WechatArticle', 'VideoTranscript', 'CreatorProfile',
    'LINGZAO_PLATFORM_MAP', 'LINGZAO_TIME_SAVED', 'LINGZAO_ERROR_LABELS',
    'create_lingzao',
    'ScraplingAdapter', 'create_scrapling',
    'Crawl4AIAdapter', 'CrawlResult', 'Crawl4AIConfig', 'create_crawl4ai',
    'BrowserUseAdapter', 'create_browser_use',
    'URLDiscoverer', 'DiscoveryStrategy', 'DiscoveryResult', 'create_url_discoverer', 'HAS_DDG',
    'ProxyManager', 'ProxyConfig', 'ProxyType', 'RateLimitConfig',
    'create_proxy_manager', 'create_default_proxy_manager',
    'RequestCache', 'CacheStats', 'create_request_cache',
    'NitterFetcher', 'NitterPost', 'NITTER_INSTANCES', 'fetch_user_rss', 'fetch_user_timeline',
]