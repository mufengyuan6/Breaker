"""MarketRegistry 市场码映射测试

验证点:
1. normalize_region 别名归一(USA→us, southeast_asia→sea)
2. to_compliance_market 区域码→合规市场码
3. is_known_region 校验
4. build_registry_from_markets 自动纳入子市场名
5. 空值回退 cn, 未知值原样(交由 is_known_region 判定)
"""
from __future__ import annotations

from app.overseas.market_registry import MarketRegistry, build_registry_from_markets


def test_normalize_region_aliases():
    r = MarketRegistry()
    assert r.normalize_region("USA") == "us"
    assert r.normalize_region("united_states") == "us"
    assert r.normalize_region("Southeast_Asia") == "sea"
    assert r.normalize_region("IN") == "india"
    assert r.normalize_region("middle_east") == "gulf"


def test_normalize_empty_falls_back_cn():
    r = MarketRegistry()
    assert r.normalize_region("") == "cn"
    assert r.normalize_region(None) == "cn"


def test_to_compliance_market():
    r = MarketRegistry()
    assert r.to_compliance_market("us") == "us"
    assert r.to_compliance_market("sea") == "sea"
    # 未知区域原样透传
    assert r.to_compliance_market("xxx") == "xxx"


def test_is_known_region():
    r = MarketRegistry()
    assert r.is_known_region("us") is True
    assert r.is_known_region("USA") is True  # 归一后
    assert r.is_known_region("gulf") is True
    assert r.is_known_region("unknown_region") is False


def test_config_extension():
    r = MarketRegistry(config={
        "region_aliases": {"nus": "us"},
        "region_to_compliance": {"nus": "us"},
        "sub_markets": ["my_custom_region"],
    })
    assert r.normalize_region("nus") == "us"
    assert r.is_known_region("my_custom_region") is True


def test_build_from_markets_includes_submarkets():
    markets = {
        "domestic": {},
        "overseas": {
            "tiktok": {"markets": [{"name": "us"}, {"name": "sea"}]},
            "youtube": {"markets": [{"name": "india"}]},
        },
    }
    r = build_registry_from_markets(markets)
    assert r.is_known_region("us")
    assert r.is_known_region("sea")
    assert r.is_known_region("india")
    assert r.is_known_region("gulf")  # 默认已知
