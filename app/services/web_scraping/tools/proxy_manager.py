#!/usr/bin/env python3
"""
ProxyManager — 统一代理管理与速率限制

核心能力：
1. 代理池轮转（round-robin / random）
2. 速率限制（RPS 控制）
3. 代理健康检查 + 自动切换
4. 统一注入到 WebAccess / Scrapling / BrowserUse

何时使用：
- 所有需要网络请求的工具层都应接入 ProxyManager
- 自动处理代理失效、429 降速、IP 被封等场景
"""

from typing import Dict, Any, Optional, List, Callable
from dataclasses import dataclass, field
from enum import Enum
import logging
import time
import threading
import random
from collections import defaultdict
from urllib.parse import urlparse

logger = logging.getLogger(__name__)


class ProxyType(Enum):
    """代理类型"""
    HTTP = 'http'
    HTTPS = 'https'
    SOCKS5 = 'socks5'
    RESIDENTIAL = 'residential'  # 住宅代理
    DATACENTER = 'datacenter'    # 数据中心代理


@dataclass
class ProxyConfig:
    """单个代理配置"""
    url: str                      # 代理 URL，如 http://user:pass@host:port
    proxy_type: ProxyType = ProxyType.HTTP
    weight: int = 1               # 权重（越高越优先）
    region: Optional[str] = None  # 地区标签
    max_rps: int = 10             # 此代理的最大请求速率
    cooldown_seconds: int = 30    # 失败后的冷却时间
    # 运行时状态
    failures: int = 0
    successes: int = 0
    last_used: float = 0.0
    cooldown_until: float = 0.0
    active: bool = True


@dataclass
class RateLimitConfig:
    """全局速率限制配置"""
    max_requests_per_second: int = 20     # 全局最大 RPS
    max_requests_per_minute: int = 500    # 全局最大 RPM
    per_domain_rps: int = 5               # 单域名最大 RPS
    per_domain_cooldown: int = 60         # 单域名触发限速后的冷却时间
    auto_throttle: bool = True            # 收到 429 自动降速


class ProxyManager:
    """统一代理管理器"""

    def __init__(
        self,
        proxies: Optional[List[ProxyConfig]] = None,
        rate_limit: Optional[RateLimitConfig] = None,
        enable_health_check: bool = True,
        health_check_interval: int = 60
    ):
        """
        初始化代理管理器

        Args:
            proxies: 代理配置列表
            rate_limit: 速率限制配置
            enable_health_check: 是否启用健康检查
            health_check_interval: 健康检查间隔（秒）
        """
        self.proxies: List[ProxyConfig] = proxies or []
        self.rate_limit = rate_limit or RateLimitConfig()

        # 运行时速率计数器
        self._request_timestamps: List[float] = []         # 全局请求时间戳
        self._domain_timestamps: Dict[str, List[float]] = defaultdict(list)  # 域名级时间戳
        self._lock = threading.Lock()

        # 代理索引
        self._proxy_index: int = 0
        self._fallback_count: int = 0

        # 健康检查
        self.enable_health_check = enable_health_check
        self.health_check_interval = health_check_interval
        self._last_health_check: float = 0.0

        # 统计
        self.total_requests: int = 0
        self.total_failures: int = 0
        self.rate_limited_count: int = 0
        self.proxy_switches: int = 0

    # ─── 代理池管理 ──────────────────────────────────────────

    def add_proxy(self, proxy_url: str, proxy_type: ProxyType = ProxyType.HTTP,
                  weight: int = 1, region: Optional[str] = None, max_rps: int = 10):
        """添加一个代理到池中"""
        config = ProxyConfig(
            url=proxy_url,
            proxy_type=proxy_type,
            weight=weight,
            region=region,
            max_rps=max_rps
        )
        self.proxies.append(config)
        logger.info(f"✅ 添加代理: {proxy_url} (type={proxy_type.value})")

    def remove_proxy(self, proxy_url: str):
        """从池中移除代理"""
        self.proxies = [p for p in self.proxies if p.url != proxy_url]
        logger.info(f"🗑️ 移除代理: {proxy_url}")

    def get_active_proxies(self) -> List[ProxyConfig]:
        """获取当前活跃的代理列表"""
        now = time.time()
        active = []
        for p in self.proxies:
            if p.active and p.cooldown_until < now:
                active.append(p)
        return sorted(active, key=lambda p: p.weight, reverse=True)

    def get_next_proxy(self) -> Optional[ProxyConfig]:
        """
        获取下一个可用的代理（轮转 + 权重）

        Returns:
            ProxyConfig 或 None（无可用代理）
        """
        active = self.get_active_proxies()
        if not active:
            return None

        # 加权轮转
        total_weight = sum(p.weight for p in active)
        if total_weight == 0:
            return active[self._proxy_index % len(active)]

        # 按权重随机选择
        rand = random.uniform(0, total_weight)
        cumulative = 0
        for p in active:
            cumulative += p.weight
            if rand <= cumulative:
                p.last_used = time.time()
                return p

        return active[-1]

    def mark_proxy_failure(self, proxy_url: str):
        """标记代理请求失败，触发冷却"""
        for p in self.proxies:
            if p.url == proxy_url:
                p.failures += 1
                p.cooldown_until = time.time() + p.cooldown_seconds * min(p.failures, 10)
                if p.failures >= 5:
                    p.active = False
                    logger.warning(f"⚠️ 代理已禁用（连续 5 次失败）: {proxy_url}")
                else:
                    logger.warning(f"⚠️ 代理进入冷却: {proxy_url} ({p.cooldown_seconds * p.failures}s)")
                self.proxy_switches += 1
                break

    def mark_proxy_success(self, proxy_url: str):
        """标记代理请求成功"""
        for p in self.proxies:
            if p.url == proxy_url:
                p.successes += 1
                p.failures = 0  # 成功重置失败计数
                break

    def get_proxy_dict(self, proxy_url: str) -> Optional[Dict[str, str]]:
        """
        将代理 URL 转为 requests / Playwright 可用的字典形式

        Args:
            proxy_url: 代理 URL（如 http://user:pass@host:port）

        Returns:
            {'http': 'http://user:pass@host:port', 'https': 'http://user:pass@host:port'}
        """
        if not proxy_url:
            return None

        parsed = urlparse(proxy_url)
        scheme = parsed.scheme or 'http'

        if parsed.username and parsed.password:
            # 有认证信息
            proxy_str = f"{scheme}://{parsed.username}:{parsed.password}@{parsed.hostname}:{parsed.port}"
        else:
            proxy_str = f"{scheme}://{parsed.hostname}:{parsed.port}"

        return {
            'http': proxy_str,
            'https': proxy_str
        }

    def get_playwright_proxy(self, proxy_url: str) -> Optional[Dict[str, str]]:
        """
        转为 Playwright 兼容的代理配置

        Returns:
            {'server': 'http://host:port', 'username': 'user', 'password': 'pass'}
        """
        if not proxy_url:
            return None

        parsed = urlparse(proxy_url)
        result = {'server': f"{parsed.scheme or 'http'}://{parsed.hostname}:{parsed.port}"}
        if parsed.username:
            result['username'] = parsed.username
        if parsed.password:
            result['password'] = parsed.password
        return result

    # ─── 速率限制 ─────────────────────────────────────────────

    def _clean_old_timestamps(self, timestamps: List[float], window: float):
        """清理超出时间窗口的时间戳"""
        cutoff = time.time() - window
        return [t for t in timestamps if t > cutoff]

    def check_rate_limit(self, domain: Optional[str] = None) -> bool:
        """
        检查当前是否允许发送请求

        Args:
            domain: 目标域名（用于域名级限速）

        Returns:
            True = 可以发请求，False = 被限速
        """
        with self._lock:
            now = time.time()

            # 全局 RPS 检查
            self._request_timestamps = self._clean_old_timestamps(self._request_timestamps, 1.0)
            current_rps = len(self._request_timestamps)
            if current_rps >= self.rate_limit.max_requests_per_second:
                self.rate_limited_count += 1
                return False

            # 全局 RPM 检查
            rpm_window = [t for t in self._request_timestamps if t > now - 60]
            if len(rpm_window) >= self.rate_limit.max_requests_per_minute:
                self.rate_limited_count += 1
                return False

            # 域名级 RPS 检查
            if domain and self.rate_limit.per_domain_rps > 0:
                self._domain_timestamps[domain] = self._clean_old_timestamps(
                    self._domain_timestamps[domain], 1.0
                )
                if len(self._domain_timestamps[domain]) >= self.rate_limit.per_domain_rps:
                    self.rate_limited_count += 1
                    return False

            return True

    def record_request(self, domain: Optional[str] = None):
        """记录一次请求（用于速率计算）"""
        with self._lock:
            now = time.time()
            self._request_timestamps.append(now)
            self.total_requests += 1
            if domain:
                self._domain_timestamps[domain].append(now)

    def wait_if_rate_limited(self, domain: Optional[str] = None, max_wait: float = 5.0):
        """
        如果被限速，等待直到可以发请求

        Args:
            domain: 域名
            max_wait: 最大等待时间
        """
        waited = 0.0
        while not self.check_rate_limit(domain) and waited < max_wait:
            time.sleep(0.1)
            waited += 0.1

    def handle_429(self, domain: str):
        """
        处理 429 Too Many Requests 响应

        自动降速：单域名 RPS 减半，增加冷却时间
        """
        if not self.rate_limit.auto_throttle:
            return

        with self._lock:
            old_rps = self.rate_limit.per_domain_rps
            self.rate_limit.per_domain_rps = max(1, old_rps // 2)
            logger.warning(
                f"⚠️ 收到 429 响应，{domain} 自动降速: {old_rps} → {self.rate_limit.per_domain_rps} RPS"
            )

    # ─── 健康检查 ─────────────────────────────────────────────

    def health_check(self, force: bool = False):
        """
        代理健康检查

        对每个代理发送测试请求，标记不可用的代理

        Args:
            force: 强制检查（忽略间隔）
        """
        if not self.enable_health_check:
            return

        now = time.time()
        if not force and now - self._last_health_check < self.health_check_interval:
            return

        self._last_health_check = now

        try:
            import requests
        except ImportError:
            logger.warning("⚠️ requests 未安装，健康检查不可用")
            return

        for p in self.proxies:
            if not p.active:
                continue
            try:
                proxy_dict = self.get_proxy_dict(p.url)
                resp = requests.get(
                    'https://httpbin.org/ip',
                    proxies=proxy_dict,
                    timeout=10
                )
                if resp.status_code == 200:
                    p.active = True
                    p.failures = 0
                else:
                    p.failures += 1
            except Exception:
                p.failures += 1
                if p.failures >= 3:
                    p.active = False
                    logger.warning(f"⚠️ 健康检查失败，代理已禁用: {p.url}")

    # ─── 会话注入 ─────────────────────────────────────────────

    def inject_to_session(self, session, proxy_url: Optional[str] = None):
        """
        将代理注入到 requests.Session

        Args:
            session: requests.Session 实例
            proxy_url: 指定代理 URL（None = 自动轮转）
        """
        if proxy_url is None:
            proxy = self.get_next_proxy()
            proxy_url = proxy.url if proxy else None

        if proxy_url:
            proxy_dict = self.get_proxy_dict(proxy_url)
            session.proxies.update(proxy_dict)
            logger.info(f"🔗 代理已注入 Session: {proxy_url}")

    def get_transport_adapter(self, proxy_url: Optional[str] = None):
        """
        获取带代理的 HTTPAdapter（用于 requests 的 mount）

        Args:
            proxy_url: 代理 URL

        Returns:
            requests.adapters.HTTPAdapter 或类似
        """
        try:
            from requests.adapters import HTTPAdapter
        except ImportError:
            return None

        adapter = HTTPAdapter()
        return adapter

    # ─── 统计 ─────────────────────────────────────────────────

    def get_stats(self) -> Dict[str, Any]:
        """获取代理管理器统计信息"""
        active_count = len(self.get_active_proxies())
        return {
            'total_proxies': len(self.proxies),
            'active_proxies': active_count,
            'total_requests': self.total_requests,
            'total_failures': self.total_failures,
            'rate_limited_count': self.rate_limited_count,
            'proxy_switches': self.proxy_switches,
            'current_global_rps': self.rate_limit.max_requests_per_second,
            'current_domain_rps': self.rate_limit.per_domain_rps,
            'proxies': [
                {
                    'url': p.url[:30] + '...' if len(p.url) > 30 else p.url,
                    'type': p.proxy_type.value,
                    'active': p.active,
                    'successes': p.successes,
                    'failures': p.failures,
                    'weight': p.weight
                }
                for p in self.proxies
            ]
        }


# ─── 便捷函数 ─────────────────────────────────────────────────

def create_proxy_manager(
    proxy_urls: Optional[List[str]] = None,
    proxy_types: Optional[List[ProxyType]] = None,
    **kwargs
) -> ProxyManager:
    """
    快速创建代理管理器

    Args:
        proxy_urls: 代理 URL 列表
        proxy_types: 对应代理类型列表
        **kwargs: 传递给 ProxyManager 的其他参数

    Returns:
        ProxyManager 实例
    """
    proxies = []
    if proxy_urls:
        types = proxy_types or [ProxyType.HTTP] * len(proxy_urls)
        for url, ptype in zip(proxy_urls, types):
            proxies.append(ProxyConfig(url=url, proxy_type=ptype))

    return ProxyManager(proxies=proxies, **kwargs)


def create_default_proxy_manager() -> ProxyManager:
    """创建无代理的默认管理器（只做速率限制）"""
    return ProxyManager(proxies=[], rate_limit=RateLimitConfig())


if __name__ == '__main__':
    # 测试
    pm = create_default_proxy_manager()

    # 测试速率限制
    print("=== 速率限制测试 ===")
    for i in range(25):
        ok = pm.check_rate_limit('example.com')
        if ok:
            pm.record_request('example.com')
            print(f"  [{i}] ✅ 允许")
        else:
            print(f"  [{i}] ❌ 限速")

    print(f"\n统计: {pm.get_stats()}")

    # 测试代理添加
    pm.add_proxy('http://user:pass@proxy1.example.com:8080', ProxyType.HTTP)
    pm.add_proxy('http://user:pass@proxy2.example.com:8080', ProxyType.HTTP, weight=3)
    print(f"\n代理数: {len(pm.get_active_proxies())}")
    for _ in range(5):
        proxy = pm.get_next_proxy()
        print(f"  轮转选择: {proxy.url if proxy else 'None'}")

    # 测试健康检查
    pm.health_check(force=True)
    print(f"\n健康检查完成，活跃代理: {len(pm.get_active_proxies())}")