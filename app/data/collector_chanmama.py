"""蝉妈妈数据采集器 — Playwright 自动化

设计决策:
- 实现 AsyncDataCollector 协议
- Playwright 操作封装在内部方法中
- 所有外部依赖通过构造器注入（浏览器实例、配置）
- 标记 @pytest.mark.integration 用于需要浏览器的测试
"""
from __future__ import annotations

import logging
import time
from typing import Optional

from app.data.protocols import AsyncDataCollector

logger = logging.getLogger(__name__)


class ChanmamaCollector:
    """蝉妈妈数据采集器

    核心方法:
    - collect_hot_topics: 采集热门话题榜
    - collect_keyword_data: 采集关键词搜索量
    - collect_account_data: 采集竞品账号数据
    - collect_category_trend: 采集类目趋势

    使用 Playwright 自动化登录蝉妈妈网站采集数据。
    测试时注入 mock 的 browser_provider。
    """

    source_name: str = "chanmama"

    def __init__(
        self,
        browser_provider=None,
        config: Optional[dict] = None,
    ):
        """初始化采集器

        Args:
            browser_provider: 浏览器提供者（需提供 new_page() 方法）
                              测试时注入 MockBrowserProvider
            config: 采集器配置，覆盖默认值
        """
        self._browser_provider = browser_provider
        self._config = config or {}
        self._last_collect_time: dict[str, float] = {}

    # ─── AsyncDataCollector 协议实现 ─────────────────

    async def collect_hot_topics(
        self,
        category: str = "",
        limit: int = 20,
    ) -> list[dict]:
        """采集热门话题榜

        通过 Playwright 自动化:
        1. 打开蝉妈妈"热门话题"页面
        2. 按类目筛选（可选）
        3. 提取话题名称、热度、趋势

        Returns:
            话题列表，每项含:
            - name: 话题名称
            - heat_score: 热度分（0-100）
            - trend: 趋势方向 (rising/stable/declining)
            - category: 所属类目
            - play_count: 关联播放量
            - video_count: 关联视频数
        """
        self._rate_limit("hot_topics")
        logger.info("Collecting hot topics, category=%s, limit=%d",
                     category, limit)

        if self._browser_provider is None:
            logger.warning("No browser provider, returning empty results")
            return []

        try:
            page = await self._browser_provider.new_page()
            try:
                # 导航到蝉妈妈热门话题页
                await page.goto(
                    self._config.get("hot_topics_url",
                                     "https://www.chanmama.com/hotTopic")
                )

                # 类目筛选
                if category:
                    selector = self._config.get(
                        "category_selector",
                        f'text="{category}"'
                    )
                    await page.click(selector)
                    await page.wait_for_timeout(1000)

                # 提取数据
                items = await page.evaluate("""() => {
                    const rows = document.querySelectorAll(
                        '.hot-topic-item, .topic-list-item'
                    );
                    return Array.from(rows).map(row => ({
                        name: row.querySelector('.topic-name, .name')?.textContent?.trim() || '',
                        heat_score: parseFloat(
                            row.querySelector('.heat, .score')?.textContent || '0'
                        ),
                        trend: row.querySelector('.trend-up') ? 'rising'
                             : row.querySelector('.trend-down') ? 'declining'
                             : 'stable',
                        category: row.querySelector('.category')?.textContent?.trim() || '',
                        play_count: parseInt(
                            row.querySelector('.play-count')?.textContent?.replace(/[^0-9]/g, '') || '0'
                        ),
                        video_count: parseInt(
                            row.querySelector('.video-count')?.textContent?.replace(/[^0-9]/g, '') || '0'
                        ),
                    })).filter(item => item.name);
                }""")

                return items[:limit]

            finally:
                await page.close()

        except Exception as e:
            logger.error("Failed to collect hot topics: %s", e)
            return []

    async def collect_keyword_data(
        self,
        keyword: str,
        platform: str = "douyin",
    ) -> Optional[dict]:
        """采集关键词搜索量数据

        通过蝉妈妈搜索功能获取关键词的搜索量、竞争度等。

        Returns:
            关键词数据，含:
            - keyword: 搜索关键词
            - search_volume: 月搜索量
            - competition: 竞争度 (low/medium/high)
            - trend: 搜索趋势 (rising/stable/declining)
            - related_keywords: 相关关键词列表
            - confidence: 数据置信度
        """
        self._rate_limit(f"keyword_{keyword}")
        logger.info("Collecting keyword data: %s", keyword)

        if self._browser_provider is None:
            return None

        try:
            page = await self._browser_provider.new_page()
            try:
                search_url = self._config.get(
                    "search_url",
                    "https://www.chanmama.com/search"
                )
                await page.goto(f"{search_url}?keyword={keyword}")
                await page.wait_for_timeout(2000)

                data = await page.evaluate("""(keyword) => {
                    const container = document.querySelector(
                        '.search-result, .keyword-analysis'
                    );
                    if (!container) return null;
                    return {
                        keyword: keyword,
                        search_volume: parseInt(
                            container.querySelector('.search-volume, .volume')
                                ?.textContent?.replace(/[^0-9]/g, '') || '0'
                        ),
                        competition: container.querySelector('.competition-high') ? 'high'
                                   : container.querySelector('.competition-medium') ? 'medium'
                                   : 'low',
                        trend: container.querySelector('.trend-up') ? 'rising'
                             : container.querySelector('.trend-down') ? 'declining'
                             : 'stable',
                        related_keywords: Array.from(
                            container.querySelectorAll('.related-keyword, .related-word')
                        ).map(el => el.textContent?.trim()).filter(Boolean).slice(0, 10),
                        confidence: 0.85,
                    };
                }""", keyword)

                return data

            finally:
                await page.close()

        except Exception as e:
            logger.error("Failed to collect keyword data for '%s': %s",
                         keyword, e)
            return None

    async def collect_account_data(
        self,
        account_id: str,
    ) -> Optional[dict]:
        """采集竞品账号数据

        Returns:
            账号数据，含:
            - account_id: 账号 ID
            - followers: 粉丝数
            - avg_plays: 近30天平均播放量
            - engagement_rate: 互动率
            - recent_videos: 近期视频列表
        """
        self._rate_limit(f"account_{account_id}")
        logger.info("Collecting account data: %s", account_id)

        if self._browser_provider is None:
            return None

        try:
            page = await self._browser_provider.new_page()
            try:
                profile_url = self._config.get(
                    "profile_url",
                    "https://www.chanmama.com/profile"
                )
                await page.goto(f"{profile_url}/{account_id}")
                await page.wait_for_timeout(2000)

                data = await page.evaluate("""(accountId) => {
                    const profile = document.querySelector(
                        '.profile-info, .account-detail'
                    );
                    if (!profile) return null;
                    return {
                        account_id: accountId,
                        followers: parseInt(
                            profile.querySelector('.followers, .fans')
                                ?.textContent?.replace(/[^0-9]/g, '') || '0'
                        ),
                        avg_plays: parseInt(
                            profile.querySelector('.avg-plays')
                                ?.textContent?.replace(/[^0-9]/g, '') || '0'
                        ),
                        engagement_rate: parseFloat(
                            profile.querySelector('.engagement-rate')
                                ?.textContent?.replace('%', '') || '0'
                        ) / 100,
                        recent_videos: Array.from(
                            profile.querySelectorAll('.video-item')
                        ).map(v => ({
                            title: v.querySelector('.title')?.textContent?.trim() || '',
                            plays: parseInt(
                                v.querySelector('.plays')?.textContent?.replace(/[^0-9]/g, '') || '0'
                            ),
                            likes: parseInt(
                                v.querySelector('.likes')?.textContent?.replace(/[^0-9]/g, '') || '0'
                            ),
                        })).slice(0, 10),
                    };
                }""", account_id)

                return data

            finally:
                await page.close()

        except Exception as e:
            logger.error("Failed to collect account data for '%s': %s",
                         account_id, e)
            return None

    # ─── 扩展方法（非协议，蝉妈妈特有）─────────────

    async def get_viral_content(
        self,
        platform: str = "douyin",
        category: str = "",
        days: int = 7,
        limit: int = 20,
    ) -> list[dict]:
        """采集爆款内容

        通过蝉妈妈"爆款视频"页面获取近期高播放/高互动的内容。

        Args:
            platform: 平台 (douyin/xiaohongshu/kuaishou)
            category: 类目筛选
            days: 回看天数
            limit: 返回条数上限

        Returns:
            爆款内容列表，每项含:
            - title: 视频标题
            - plays: 播放量
            - likes: 点赞数
            - comments: 评论数
            - shares: 转发数
            - save_rate: 收藏率估算
            - author: 创作者昵称
            - published_at: 发布时间戳
            - viral_score: 爆款指数 (0-100)
        """
        self._rate_limit("viral_content")
        logger.info("Collecting viral content: platform=%s, category=%s, days=%d",
                     platform, category, days)

        if self._browser_provider is None:
            logger.warning("No browser provider, returning empty results")
            return []

        try:
            page = await self._browser_provider.new_page()
            try:
                url = self._config.get(
                    "viral_content_url",
                    "https://www.chanmama.com/viralContent"
                )
                await page.goto(
                    f"{url}?platform={platform}&cat={category}&days={days}"
                )
                await page.wait_for_timeout(2000)

                items = await page.evaluate("""() => {
                    const rows = document.querySelectorAll(
                        '.viral-item, .content-list-item'
                    );
                    return Array.from(rows).map(row => ({
                        title: row.querySelector('.title, .content-title')
                            ?.textContent?.trim() || '',
                        plays: parseInt(
                            row.querySelector('.plays, .play-count')
                                ?.textContent?.replace(/[^0-9]/g, '') || '0'
                        ),
                        likes: parseInt(
                            row.querySelector('.likes')
                                ?.textContent?.replace(/[^0-9]/g, '') || '0'
                        ),
                        comments: parseInt(
                            row.querySelector('.comments')
                                ?.textContent?.replace(/[^0-9]/g, '') || '0'
                        ),
                        shares: parseInt(
                            row.querySelector('.shares, .forwards')
                                ?.textContent?.replace(/[^0-9]/g, '') || '0'
                        ),
                        save_rate: parseFloat(
                            row.querySelector('.save-rate')
                                ?.textContent?.replace('%', '') || '0'
                        ) / 100,
                        author: row.querySelector('.author, .nickname')
                            ?.textContent?.trim() || '',
                        published_at: parseInt(
                            row.querySelector('.time, .date')
                                ?.getAttribute('data-ts') || '0'
                        ),
                        viral_score: parseFloat(
                            row.querySelector('.viral-score, .score')
                                ?.textContent || '0'
                        ),
                    })).filter(item => item.title);
                }""")

                return items[:limit]

            finally:
                await page.close()

        except Exception as e:
            logger.error("Failed to collect viral content: %s", e)
            return []

    async def get_market_overview(
        self,
        platform: str = "douyin",
    ) -> Optional[dict]:
        """采集市场概览数据

        通过蝉妈妈"行业大盘"页面获取市场级数据。

        Args:
            platform: 平台 (douyin/xiaohongshu/kuaishou)

        Returns:
            市场概览，含:
            - platform: 平台标识
            - total_videos: 当日新增视频数
            - avg_play_rate: 全市场平均播放率
            - avg_engagement_rate: 全市场平均互动率
            - top_categories: 热门类目 TOP5
            - growth_trend: 市场增长趋势 (rising/stable/declining)
        """
        self._rate_limit("market_overview")
        logger.info("Collecting market overview: platform=%s", platform)

        if self._browser_provider is None:
            return None

        try:
            page = await self._browser_provider.new_page()
            try:
                url = self._config.get(
                    "market_overview_url",
                    "https://www.chanmama.com/marketOverview"
                )
                await page.goto(f"{url}?platform={platform}")
                await page.wait_for_timeout(2000)

                data = await page.evaluate("""() => {
                    const container = document.querySelector(
                        '.market-overview, .overview-panel'
                    );
                    if (!container) return null;
                    return {
                        platform: document.querySelector('.platform-name')
                            ?.textContent?.trim() || '',
                        total_videos: parseInt(
                            container.querySelector('.total-videos')
                                ?.textContent?.replace(/[^0-9]/g, '') || '0'
                        ),
                        avg_play_rate: parseFloat(
                            container.querySelector('.avg-play-rate')
                                ?.textContent?.replace('%', '') || '0'
                        ) / 100,
                        avg_engagement_rate: parseFloat(
                            container.querySelector('.avg-engagement-rate')
                                ?.textContent?.replace('%', '') || '0'
                        ) / 100,
                        top_categories: Array.from(
                            container.querySelectorAll('.top-category, .hot-cat')
                        ).map(el => el.textContent?.trim()).filter(Boolean).slice(0, 5),
                        growth_trend: container.querySelector('.trend-up') ? 'rising'
                                    : container.querySelector('.trend-down') ? 'declining'
                                    : 'stable',
                    };
                }""")

                return data

            finally:
                await page.close()

        except Exception as e:
            logger.error("Failed to collect market overview: %s", e)
            return None

    async def collect_category_trend(
        self,
        category: str,
        days: int = 30,
    ) -> Optional[dict]:
        """采集类目趋势数据

        Args:
            category: 类目名称
            days: 回看天数

        Returns:
            类目趋势数据，含 daily_trend 列表
        """
        self._rate_limit(f"category_{category}")
        logger.info("Collecting category trend: %s, days=%d", category, days)

        if self._browser_provider is None:
            return None

        try:
            page = await self._browser_provider.new_page()
            try:
                trend_url = self._config.get(
                    "category_trend_url",
                    "https://www.chanmama.com/category/trend"
                )
                await page.goto(f"{trend_url}?cat={category}&days={days}")
                await page.wait_for_timeout(2000)

                data = await page.evaluate("""() => {
                    const chart = document.querySelector(
                        '.trend-chart, .category-chart'
                    );
                    if (!chart) return null;
                    const points = chart.querySelectorAll('.data-point, .chart-point');
                    return {
                        category: document.querySelector('.category-name')
                            ?.textContent?.trim() || '',
                        daily_trend: Array.from(points).map(p => ({
                            date: p.getAttribute('data-date') || '',
                            heat_index: parseFloat(
                                p.getAttribute('data-value') || '0'
                            ),
                        })),
                    };
                }""")

                return data

            finally:
                await page.close()

        except Exception as e:
            logger.error("Failed to collect category trend for '%s': %s",
                         category, e)
            return None

    # ─── 内部方法 ──────────────────────────────

    def _rate_limit(self, key: str, min_interval: float = 2.0) -> None:
        """简单限流：同一 key 两次调用间隔不小于 min_interval 秒"""
        now = time.time()
        last = self._last_collect_time.get(key, 0)
        if now - last < min_interval:
            wait = min_interval - (now - last)
            logger.debug("Rate limiting: waiting %.1fs for %s", wait, key)
            time.sleep(wait)
        self._last_collect_time[key] = time.time()
