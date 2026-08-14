"""数据采集层单元测试 — 全部使用 Mock，不依赖外部服务

覆盖:
1. DataCollector/AsyncDataCollector 协议约束
2. ChanmamaCollector — Mock browser provider
3. MediaCrawlerCollector — Mock crawler client
4. SearchDataHandler — 双路径融合 + 盲区检测
5. DataSourceBias — 偏性修正 + 多源融合
"""
from __future__ import annotations

import asyncio
import pytest
from typing import Optional
from unittest.mock import AsyncMock, MagicMock, patch

from app.data.protocols import DataCollector, AsyncDataCollector
from app.data.collector_chanmama import ChanmamaCollector
from app.data.collector_mediacrawler import MediaCrawlerCollector
from app.data.search_data import SearchDataHandler, SearchResult, ConfidenceLevel
from app.data.source_bias import DataSourceBias, SourceBias, BiasDirection


# ─── Mock 实现 ──────────────────────────────

class MockBrowserProvider:
    """模拟 Playwright 浏览器"""

    def __init__(self, hot_topics=None, keyword_data=None, account_data=None,
                 viral_content=None, market_overview=None):
        self._hot_topics = hot_topics or []
        self._keyword_data = keyword_data or {}
        self._account_data = account_data or {}
        self._viral_content = viral_content or []
        self._market_overview = market_overview or {}

    async def new_page(self):
        return MockPage(self._hot_topics, self._keyword_data, self._account_data,
                        self._viral_content, self._market_overview)


class MockPage:
    """模拟 Playwright Page"""

    def __init__(self, hot_topics, keyword_data, account_data,
                 viral_content=None, market_overview=None):
        self._hot_topics = hot_topics
        self._keyword_data = keyword_data
        self._account_data = account_data
        self._viral_content = viral_content or []
        self._market_overview = market_overview or {}
        self._goto_url = ""
        self._closed = False

    async def goto(self, url):
        self._goto_url = url

    async def wait_for_timeout(self, ms):
        pass

    async def evaluate(self, script, *args):
        # 根据当前 URL 判断返回什么数据
        if "viral" in self._goto_url:
            return self._viral_content
        if "market" in self._goto_url:
            return self._market_overview
        if "hotTopic" in self._goto_url or "hot" in self._goto_url:
            return self._hot_topics
        elif "search" in self._goto_url:
            return self._keyword_data
        elif "profile" in self._goto_url:
            return self._account_data
        return None

    async def click(self, selector):
        pass

    async def close(self):
        self._closed = True


class MockCrawlerClient:
    """模拟 MediaCrawler 客户端"""

    def __init__(self, hot_topics=None, keyword_data=None, account_data=None, note_data=None):
        self._hot_topics = hot_topics or []
        self._keyword_data = keyword_data or {}
        self._account_data = account_data or {}
        self._note_data = note_data or {}

    def get_hot_topics(self, platform="", category="", limit=20):
        return self._hot_topics[:limit]

    def search_keyword(self, keyword="", platform=""):
        return self._keyword_data

    def get_account_info(self, account_id=""):
        return self._account_data

    def get_note_detail(self, note_id="", platform=""):
        return self._note_data


# ─── 测试 DataCollector 协议 ─────────────────

class TestProtocols:
    """协议约束测试"""

    def test_sync_collector_protocol_check(self):
        """实现 DataCollector 协议的类应通过 isinstance 检查"""
        class MyCollector:
            source_name = "test"
            def collect_hot_topics(self, category="", limit=20): return []
            def collect_keyword_data(self, keyword="", platform=""): return None
            def collect_account_data(self, account_id=""): return None

        assert isinstance(MyCollector(), DataCollector)

    def test_async_collector_protocol_check(self):
        """实现 AsyncDataCollector 协议的类应通过 isinstance 检查"""
        class MyAsyncCollector:
            source_name = "test"
            async def collect_hot_topics(self, category="", limit=20): return []
            async def collect_keyword_data(self, keyword="", platform=""): return None
            async def collect_account_data(self, account_id=""): return None

        assert isinstance(MyAsyncCollector(), AsyncDataCollector)

    def test_incomplete_implementation_fails(self):
        """缺少方法的类不应通过协议检查"""
        class BadCollector:
            source_name = "test"
            def collect_hot_topics(self, category="", limit=20): return []

        assert not isinstance(BadCollector(), DataCollector)


# ─── 测试 ChanmamaCollector ─────────────────

class TestChanmamaCollector:

    @pytest.fixture
    def mock_browser(self):
        return MockBrowserProvider(
            hot_topics=[
                {"name": "美食探店", "heat_score": 85, "trend": "rising",
                 "category": "美食", "play_count": 50000, "video_count": 120},
                {"name": "科技新品", "heat_score": 70, "trend": "stable",
                 "category": "科技", "play_count": 30000, "video_count": 80},
            ],
            keyword_data={
                "keyword": "美食探店",
                "search_volume": 50000,
                "competition": "medium",
                "trend": "rising",
                "related_keywords": ["美食推荐", "探店攻略"],
                "confidence": 0.85,
            },
            account_data={
                "account_id": "acc_001",
                "followers": 100000,
                "avg_plays": 20000,
                "engagement_rate": 0.035,
                "recent_videos": [
                    {"title": "视频1", "plays": 30000, "likes": 1500},
                ],
            },
            viral_content=[
                {"title": "爆款视频A", "plays": 2000000, "likes": 120000,
                 "comments": 8000, "shares": 5000, "save_rate": 0.12,
                 "author": "达人A", "published_at": 1700000000, "viral_score": 98.5},
                {"title": "爆款视频B", "plays": 1500000, "likes": 90000,
                 "comments": 6000, "shares": 4000, "save_rate": 0.10,
                 "author": "达人B", "published_at": 1700100000, "viral_score": 92.0},
            ],
            market_overview={
                "platform": "抖音",
                "total_videos": 3800000,
                "avg_play_rate": 0.15,
                "avg_engagement_rate": 0.045,
                "top_categories": ["美食", "剧情", "知识", "美妆", "游戏"],
                "growth_trend": "rising",
            },
        )

    @pytest.fixture
    def collector(self, mock_browser):
        return ChanmamaCollector(
            browser_provider=mock_browser,
            config={"hot_topics_url": "https://example.com/hotTopic"},
        )

    @pytest.mark.asyncio
    async def test_collect_hot_topics(self, collector):
        """应正确采集热门话题"""
        results = await collector.collect_hot_topics(category="美食", limit=10)
        assert len(results) == 2
        assert results[0]["name"] == "美食探店"
        assert results[0]["heat_score"] == 85

    @pytest.mark.asyncio
    async def test_collect_hot_topics_with_limit(self, collector):
        """limit 参数应限制返回数量"""
        results = await collector.collect_hot_topics(limit=1)
        assert len(results) <= 1

    @pytest.mark.asyncio
    async def test_collect_keyword_data(self, collector):
        """应正确采集关键词数据"""
        result = await collector.collect_keyword_data("美食探店")
        assert result is not None
        assert result["keyword"] == "美食探店"
        assert result["search_volume"] == 50000

    @pytest.mark.asyncio
    async def test_collect_account_data(self, collector):
        """应正确采集账号数据"""
        result = await collector.collect_account_data("acc_001")
        assert result is not None
        assert result["followers"] == 100000

    @pytest.mark.asyncio
    async def test_no_browser_returns_empty_topics(self):
        """无浏览器时应返回空列表"""
        c = ChanmamaCollector()
        results = await c.collect_hot_topics()
        assert results == []

    @pytest.mark.asyncio
    async def test_no_browser_returns_none_keyword(self):
        """无浏览器时关键词数据应为 None"""
        c = ChanmamaCollector()
        result = await c.collect_keyword_data("test")
        assert result is None

    @pytest.mark.asyncio
    async def test_no_browser_returns_none_account(self):
        """无浏览器时账号数据应为 None"""
        c = ChanmamaCollector()
        result = await c.collect_account_data("test")
        assert result is None

    @pytest.mark.asyncio
    async def test_source_name(self, collector):
        """source_name 应为 chanmama"""
        assert collector.source_name == "chanmama"

    @pytest.mark.asyncio
    async def test_collect_category_trend_no_browser(self):
        """无浏览器时类目趋势应为 None"""
        c = ChanmamaCollector()
        result = await c.collect_category_trend("美食")
        assert result is None

    @pytest.mark.asyncio
    async def test_browser_exception_returns_empty(self):
        """浏览器异常时应返回空列表"""
        class FailingBrowser:
            async def new_page(self):
                raise RuntimeError("Browser crashed")

        c = ChanmamaCollector(browser_provider=FailingBrowser())
        results = await c.collect_hot_topics()
        assert results == []

    @pytest.mark.asyncio
    async def test_keyword_browser_exception_returns_none(self):
        """浏览器异常时关键词应返回 None"""
        class FailingBrowser:
            async def new_page(self):
                raise RuntimeError("Browser crashed")

        c = ChanmamaCollector(browser_provider=FailingBrowser())
        result = await c.collect_keyword_data("test")
        assert result is None

    @pytest.mark.asyncio
    async def test_get_viral_content(self, collector):
        """应正确采集爆款内容"""
        results = await collector.get_viral_content(platform="douyin",
                                                     category="美食", days=7, limit=10)
        assert len(results) == 2
        assert results[0]["title"] == "爆款视频A"
        assert results[0]["plays"] == 2000000
        assert results[0]["viral_score"] == 98.5
        assert "save_rate" in results[0]
        assert "published_at" in results[0]

    @pytest.mark.asyncio
    async def test_get_viral_content_with_limit(self, collector):
        """limit 参数应限制返回数量"""
        results = await collector.get_viral_content(limit=1)
        assert len(results) <= 1

    @pytest.mark.asyncio
    async def test_get_viral_content_no_browser(self):
        """无浏览器时应返回空列表"""
        c = ChanmamaCollector()
        results = await c.get_viral_content()
        assert results == []

    @pytest.mark.asyncio
    async def test_get_market_overview(self, collector):
        """应正确采集市场概览"""
        result = await collector.get_market_overview(platform="douyin")
        assert result is not None
        assert result["platform"] == "抖音"
        assert result["total_videos"] == 3800000
        assert result["avg_play_rate"] == 0.15
        assert len(result["top_categories"]) == 5
        assert result["growth_trend"] == "rising"

    @pytest.mark.asyncio
    async def test_get_market_overview_no_browser(self):
        """无浏览器时应返回 None"""
        c = ChanmamaCollector()
        result = await c.get_market_overview()
        assert result is None

    @pytest.mark.asyncio
    async def test_get_viral_content_exception_returns_empty(self):
        """浏览器异常时爆款内容应返回空列表"""
        class FailingBrowser:
            async def new_page(self):
                raise RuntimeError("Browser crashed")

        c = ChanmamaCollector(browser_provider=FailingBrowser())
        results = await c.get_viral_content()
        assert results == []


# ─── 测试 MediaCrawlerCollector ─────────────────

class TestMediaCrawlerCollector:

    @pytest.fixture
    def mock_client(self):
        return MockCrawlerClient(
            hot_topics=[
                {"title": "小红书热门1", "heat": 75, "trend": "rising",
                 "category": "美妆", "note_count": 50, "view_count": 10000},
                {"title": "小红书热门2", "heat": 60, "trend": "stable",
                 "category": "美妆", "note_count": 30, "view_count": 5000},
            ],
            keyword_data={
                "search_volume": 30000,
                "competition": "medium",
                "trend": "stable",
                "related_keywords": ["美妆教程", "护肤心得"],
            },
            account_data={
                "followers": 50000,
                "avg_plays": 8000,
                "engagement_rate": 0.04,
                "platform": "xiaohongshu",
            },
        )

    @pytest.fixture
    def collector(self, mock_client):
        return MediaCrawlerCollector(
            crawler_client=mock_client,
            config={"default_platform": "xiaohongshu"},
        )

    def test_collect_hot_topics(self, collector):
        """应正确采集热门话题"""
        results = collector.collect_hot_topics(category="美妆", limit=10)
        assert len(results) == 2
        assert results[0]["name"] == "小红书热门1"
        assert results[0]["platform"] == "xiaohongshu"

    def test_collect_hot_topics_with_limit(self, collector):
        """limit 参数应限制返回数量"""
        results = collector.collect_hot_topics(limit=1)
        assert len(results) <= 1

    def test_collect_keyword_data(self, collector):
        """应正确采集关键词数据"""
        result = collector.collect_keyword_data("美妆教程")
        assert result is not None
        assert result["search_volume"] == 30000
        assert result["confidence"] == 0.75

    def test_collect_account_data(self, collector):
        """应正确采集账号数据"""
        result = collector.collect_account_data("acc_001")
        assert result is not None
        assert result["followers"] == 50000

    def test_no_client_returns_empty_topics(self):
        """无客户端时应返回空列表"""
        c = MediaCrawlerCollector()
        results = c.collect_hot_topics()
        assert results == []

    def test_no_client_returns_none_keyword(self):
        """无客户端时关键词数据应为 None"""
        c = MediaCrawlerCollector()
        result = c.collect_keyword_data("test")
        assert result is None

    def test_source_name(self, collector):
        """source_name 应为 mediacrawler"""
        assert collector.source_name == "mediacrawler"

    def test_client_exception_returns_empty(self):
        """客户端异常时应返回空列表"""
        class FailingClient:
            def get_hot_topics(self, **kwargs):
                raise RuntimeError("Crawler failed")

        c = MediaCrawlerCollector(crawler_client=FailingClient())
        results = c.collect_hot_topics()
        assert results == []

    def test_normalize_heat_numeric(self):
        """数值型热度应直接归一化"""
        assert MediaCrawlerCollector._normalize_heat(50) == 50.0
        assert MediaCrawlerCollector._normalize_heat(150) == 100.0
        assert MediaCrawlerCollector._normalize_heat(-10) == 0.0

    def test_normalize_heat_chinese(self):
        """中文数量级应正确解析"""
        result = MediaCrawlerCollector._normalize_heat("1.5万")
        assert result > 0  # "1.5万" → 1.5 * 10000 / 1000 = 15.0


# ─── 测试 SearchDataHandler ─────────────────

class TestSearchDataHandler:

    @pytest.fixture
    def handler(self):
        return SearchDataHandler(config={
            "search_blind_spot": {
                "coverage_threshold": 0.50,
                "long_tail_threshold": 1000,
                "long_tail_strategy": {
                    "method": "dual_path",
                    "quant_path_weight_default": 0.6,
                    "qual_path_weight_default": 0.4,
                    "quant_path_weight_low": 0.4,
                    "qual_path_weight_low": 0.6,
                    "when_coverage_below": 0.50,
                },
                "flag_in_output": True,
            },
            "fusion_rules": {
                "weighting_method": "confidence_weighted",
                "normalize_before_fusion": True,
                "min_sources_for_high_confidence": 2,
                "single_source_confidence_cap": 0.65,
            },
        })

    def test_full_coverage_high_confidence(self, handler):
        """双路径数据齐全 → high confidence"""
        result = handler.estimate_search_volume(
            keyword="美食探店",
            quant_data={"estimated_volume": 50000, "source": "chanmama", "confidence": 0.85},
            qual_data={"estimated_volume": 45000, "source": "oceanengine", "confidence": 0.80},
            coverage=0.80,
        )
        assert result.confidence == ConfidenceLevel.HIGH
        assert result.estimated_volume > 0
        assert not result.is_blind_spot

    def test_low_coverage_medium_confidence(self, handler):
        """覆盖度低 → medium confidence + 盲区标记"""
        result = handler.estimate_search_volume(
            keyword="小众关键词",
            quant_data={"estimated_volume": 500, "source": "chanmama", "confidence": 0.50},
            qual_data=None,
            coverage=0.30,
        )
        assert result.is_blind_spot
        assert result.confidence in (ConfidenceLevel.MEDIUM, ConfidenceLevel.LOW)

    def test_no_data_low_confidence(self, handler):
        """无数据 → low confidence + 盲区"""
        result = handler.estimate_search_volume(
            keyword="完全空白词",
            quant_data=None,
            qual_data=None,
            coverage=0.0,
        )
        assert result.confidence == ConfidenceLevel.LOW
        assert result.is_blind_spot
        assert result.estimated_volume == 0

    def test_only_quant_data(self, handler):
        """只有定量路径 → 单源 cap"""
        result = handler.estimate_search_volume(
            keyword="关键词A",
            quant_data={"estimated_volume": 20000, "source": "chanmama", "confidence": 0.85},
            qual_data=None,
            coverage=0.60,
        )
        assert result.estimated_volume == 20000

    def test_only_qual_data(self, handler):
        """只有定性路径"""
        result = handler.estimate_search_volume(
            keyword="关键词B",
            quant_data=None,
            qual_data={"estimated_volume": 10000, "source": "qual_analysis", "confidence": 0.50},
            coverage=0.40,
        )
        assert result.estimated_volume == 10000
        assert result.is_blind_spot

    def test_dual_path_fusion(self, handler):
        """双路径融合应介于两个估算值之间"""
        result = handler.estimate_search_volume(
            keyword="测试词",
            quant_data={"estimated_volume": 10000, "source": "chanmama", "confidence": 0.80},
            qual_data={"estimated_volume": 5000, "source": "qual", "confidence": 0.50},
            coverage=0.70,
        )
        # 默认权重 0.6/0.4
        assert 5000 <= result.estimated_volume <= 10000

    def test_low_coverage_switches_weights(self, handler):
        """覆盖度低于阈值时应切换权重"""
        result = handler.estimate_search_volume(
            keyword="低覆盖词",
            quant_data={"estimated_volume": 10000, "source": "chanmama", "confidence": 0.60},
            qual_data={"estimated_volume": 8000, "source": "qual", "confidence": 0.50},
            coverage=0.30,  # < 0.50
        )
        assert result.quant_weight == 0.4
        assert result.qual_weight == 0.6

    def test_detect_blind_spot(self, handler):
        """覆盖度 < 0.50 应为盲区"""
        assert handler.detect_blind_spot(0.30)
        assert handler.detect_blind_spot(0.49)
        assert not handler.detect_blind_spot(0.50)
        assert not handler.detect_blind_spot(0.80)

    def test_assess_coverage_both_paths(self, handler):
        """双路径齐全应高覆盖度"""
        coverage = handler.assess_coverage(
            "test",
            quant_data={"estimated_volume": 10000, "confidence": 0.80},
            qual_data={"estimated_volume": 5000, "confidence": 0.50},
        )
        assert coverage > 0.4

    def test_assess_coverage_no_data(self, handler):
        """无数据应零覆盖度"""
        coverage = handler.assess_coverage("test", None, None)
        assert coverage == 0.0

    def test_fuse_results_both(self, handler):
        """双路径融合"""
        result = handler.fuse_results(
            quant_estimate=10000, qual_estimate=5000,
            quant_weight=0.6, qual_weight=0.4,
            has_quant=True, has_qual=True,
        )
        assert result == 8000  # 10000*0.6 + 5000*0.4

    def test_fuse_results_only_quant(self, handler):
        """只有定量"""
        result = handler.fuse_results(
            quant_estimate=10000, qual_estimate=None,
            has_quant=True, has_qual=False,
        )
        assert result == 10000

    def test_fuse_results_no_data(self, handler):
        """无数据"""
        result = handler.fuse_results(
            quant_estimate=None, qual_estimate=None,
            has_quant=False, has_qual=False,
        )
        assert result == 0

    def test_confidence_score_range(self, handler):
        """置信度分数应在 0-1 之间"""
        result = handler.estimate_search_volume(
            keyword="test",
            quant_data={"estimated_volume": 1000, "source": "chanmama", "confidence": 0.90},
            qual_data={"estimated_volume": 800, "source": "qual", "confidence": 0.60},
            coverage=0.85,
        )
        assert 0.0 <= result.confidence_score <= 1.0


# ─── 测试 DataSourceBias ─────────────────

class TestDataSourceBias:

    @pytest.fixture
    def bias_engine(self):
        return DataSourceBias(config={
            "sources": {
                "chanmama": {
                    "confidence": 0.85,
                    "bias": "over",
                    "bias_magnitude": 0.10,
                    "coverage": ["抖音热门/带货数据"],
                    "known_issues": ["对低粉账号数据采集不完整"],
                    "suitable_for": ["选题热度评估"],
                    "not_suitable_for": ["小众长尾关键词"],
                },
                "mediacrawler": {
                    "confidence": 0.75,
                    "bias": "neutral",
                    "bias_magnitude": 0.05,
                    "coverage": ["小红书/抖音公开数据"],
                    "known_issues": ["受平台反爬限制"],
                    "suitable_for": ["小众关键词补充"],
                    "not_suitable_for": [],
                },
                "creator_center": {
                    "confidence": 0.95,
                    "bias": "neutral",
                    "bias_magnitude": 0.02,
                    "coverage": ["本账号数据（最准）"],
                    "known_issues": [],
                    "suitable_for": ["本账号复盘"],
                    "not_suitable_for": [],
                },
            },
            "fusion_rules": {
                "weighting_method": "confidence_weighted",
                "normalize_before_fusion": True,
                "min_sources_for_high_confidence": 2,
                "single_source_confidence_cap": 0.65,
            },
        })

    def test_get_bias(self, bias_engine):
        """应正确获取偏性标注"""
        bias = bias_engine.get_bias("chanmama")
        assert bias is not None
        assert bias.confidence == 0.85
        assert bias.bias == BiasDirection.OVER
        assert bias.bias_magnitude == 0.10

    def test_get_bias_unknown(self, bias_engine):
        """未知数据源应返回 None"""
        assert bias_engine.get_bias("unknown_source") is None

    def test_over_bias_correction(self, bias_engine):
        """over 偏性应降低值"""
        corrected = bias_engine.apply_bias_correction("chanmama", 100.0)
        assert corrected < 100.0
        assert corrected == 90.0  # 100 * (1 - 0.10)

    def test_under_bias_correction(self, bias_engine):
        """under 偏性应增加值"""
        engine = DataSourceBias(config={
            "sources": {
                "under_source": {
                    "confidence": 0.70,
                    "bias": "under",
                    "bias_magnitude": 0.15,
                    "coverage": [],
                    "known_issues": [],
                    "suitable_for": [],
                    "not_suitable_for": [],
                }
            },
        })
        corrected = engine.apply_bias_correction("under_source", 100.0)
        assert corrected > 100.0
        assert abs(corrected - 115.0) < 0.01  # 100 * (1 + 0.15)

    def test_neutral_no_correction(self, bias_engine):
        """neutral 偏性不应修正"""
        corrected = bias_engine.apply_bias_correction("mediacrawler", 100.0)
        assert corrected == 100.0

    def test_unknown_source_no_correction(self, bias_engine):
        """未知数据源不应修正"""
        corrected = bias_engine.apply_bias_correction("unknown", 100.0)
        assert corrected == 100.0

    def test_fuse_multi_source_two(self, bias_engine):
        """双源融合应按置信度加权"""
        result = bias_engine.fuse_multi_source({
            "chanmama": 100.0,
            "mediacrawler": 80.0,
        })
        # chanmama confidence 0.85, mediacrawler 0.75
        # 归一化后加权
        assert 80.0 <= result <= 100.0

    def test_fuse_multi_source_single(self, bias_engine):
        """单源融合应返回修正值"""
        result = bias_engine.fuse_multi_source({"chanmama": 100.0})
        # over bias: 100 * 0.9 = 90
        assert result == 90.0

    def test_fuse_multi_source_empty(self, bias_engine):
        """空输入应返回 0"""
        assert bias_engine.fuse_multi_source({}) == 0.0

    def test_assess_suitability_suitable(self, bias_engine):
        """适用场景应返回 True"""
        ok, reason = bias_engine.assess_source_suitability("chanmama", "选题热度评估")
        assert ok is True

    def test_assess_suitability_not_suitable(self, bias_engine):
        """不适用场景应返回 False"""
        ok, reason = bias_engine.assess_source_suitability("chanmama", "小众长尾关键词")
        assert ok is False

    def test_assess_suitability_unknown_source(self, bias_engine):
        """未知数据源应返回 False"""
        ok, reason = bias_engine.assess_source_suitability("unknown", "anything")
        assert ok is False

    def test_get_available_sources(self, bias_engine):
        """应列出所有数据源"""
        sources = bias_engine.get_available_sources()
        assert "chanmama" in sources
        assert "mediacrawler" in sources
        assert "creator_center" in sources

    def test_get_high_confidence_sources(self, bias_engine):
        """应筛选高置信度数据源"""
        high = bias_engine.get_high_confidence_sources(min_confidence=0.80)
        assert "chanmama" in high
        assert "creator_center" in high
        assert "mediacrawler" not in high

    def test_real_config_loads_new_sources(self):
        """真实 data_source_bias.yaml 应加载飞瓜/新抖/千瓜三家偏性"""
        import os
        cfg_path = os.path.join("configs", "data_source_bias.yaml")
        if not os.path.exists(cfg_path):
            pytest.skip("config file not present")
        import yaml
        with open(cfg_path, encoding="utf-8") as f:
            raw = yaml.safe_load(f)
        engine = DataSourceBias(config=raw)
        for src in ("feigua", "xindou", "qiangua"):
            bias = engine.get_bias(src)
            assert bias is not None, f"{src} 未在 data_source_bias.yaml 中定义"
            assert bias.confidence > 0
            assert bias.bias in (BiasDirection.OVER, BiasDirection.UNDER, BiasDirection.NEUTRAL)

    def test_new_source_bias_correction(self):
        """飞瓜(over) 应触发降权修正"""
        import os
        cfg_path = os.path.join("configs", "data_source_bias.yaml")
        if not os.path.exists(cfg_path):
            pytest.skip("config file not present")
        import yaml
        with open(cfg_path, encoding="utf-8") as f:
            raw = yaml.safe_load(f)
        engine = DataSourceBias(config=raw)
        corrected = engine.apply_bias_correction("feigua", 100.0)
        assert corrected < 100.0

    def test_confidence_weighted_average(self, bias_engine):
        """置信度加权平均应正确计算"""
        result = bias_engine.get_confidence_weighted_average({
            "chanmama": 100.0,
            "mediacrawler": 50.0,
        })
        # chanmama weight 0.85, mediacrawler weight 0.75
        # 归一化 → 比例 0.85/(0.85+0.75) 和 0.75/(0.85+0.75)
        assert 50.0 <= result <= 100.0


# ─── 集成测试: SearchDataHandler + DataSourceBias ────

class TestDataIntegration:
    """数据层集成测试"""

    @pytest.fixture
    def handler(self):
        return SearchDataHandler(config={
            "search_blind_spot": {
                "coverage_threshold": 0.50,
                "long_tail_threshold": 1000,
                "long_tail_strategy": {
                    "method": "dual_path",
                    "quant_path_weight_default": 0.6,
                    "qual_path_weight_default": 0.4,
                    "quant_path_weight_low": 0.4,
                    "qual_path_weight_low": 0.6,
                    "when_coverage_below": 0.50,
                },
            },
            "fusion_rules": {
                "min_sources_for_high_confidence": 2,
                "single_source_confidence_cap": 0.65,
            },
        })

    @pytest.fixture
    def bias_engine(self):
        return DataSourceBias(config={
            "sources": {
                "chanmama": {
                    "confidence": 0.85,
                    "bias": "over",
                    "bias_magnitude": 0.10,
                    "coverage": ["抖音热门"],
                    "known_issues": [],
                    "suitable_for": ["选题热度"],
                    "not_suitable_for": ["长尾词"],
                },
                "oceanengine": {
                    "confidence": 0.90,
                    "bias": "neutral",
                    "bias_magnitude": 0.05,
                    "coverage": ["搜索趋势"],
                    "known_issues": [],
                    "suitable_for": ["S_search"],
                    "not_suitable_for": [],
                },
            },
        })

    def test_search_with_bias_correction(self, handler, bias_engine):
        """搜索量估算 + 偏性修正联动"""
        # 蝉妈妈报搜索量偏高（over bias），修正后应降低
        raw_volume = 50000
        corrected = bias_engine.apply_bias_correction("chanmama", raw_volume)
        assert corrected < raw_volume

        # 用修正后的值做搜索量估算
        result = handler.estimate_search_volume(
            keyword="测试词",
            quant_data={"estimated_volume": corrected, "source": "chanmama", "confidence": 0.85},
            coverage=0.70,
        )
        assert result.estimated_volume > 0
