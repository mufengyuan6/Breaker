"""配置文件加载与校验测试"""

import os
import yaml
import pytest

CONFIG_DIR = os.path.join(os.path.dirname(__file__), "..", "configs")


def load_config(name):
    path = os.path.join(CONFIG_DIR, name)
    with open(path, encoding="utf-8") as f:
        return yaml.safe_load(f)


# ============== 所有配置文件存在 ==============

class TestConfigExists:

    @pytest.mark.parametrize("name", [
        "topic_scoring.yaml",
        "review_weights.yaml",
        "ab_test.yaml",
        "data_source_bias.yaml",
        "harness_rules.yaml",
        "api_keys.yaml",
        "collection_schedule.yaml",
        "markets.yaml",
        "model_routing.yaml",
        "templates.yaml",
    ])
    def test_all_configs_exist(self, name):
        path = os.path.join(CONFIG_DIR, name)
        assert os.path.isfile(path), f"Missing config: {name}"

    def test_all_configs_load_as_yaml(self):
        for f in os.listdir(CONFIG_DIR):
            if f.endswith(".yaml"):
                path = os.path.join(CONFIG_DIR, f)
                with open(path, encoding="utf-8") as fh:
                    data = yaml.safe_load(fh)
                assert data is not None, f"Empty or invalid YAML: {f}"


# ============== topic_scoring.yaml ==============

class TestTopicScoringConfig:

    @pytest.fixture
    def cfg(self):
        return load_config("topic_scoring.yaml")

    def test_weights_sum_to_one(self, cfg):
        w = cfg["weights"]
        total = sum(w.values())
        assert abs(total - 1.0) < 0.01, f"Weights sum to {total}, expected ~1.0"

    def test_weights_are_non_negative(self, cfg):
        for k, v in cfg["weights"].items():
            assert v >= 0, f"Weight {k}={v} is negative"

    def test_has_all_five_dimensions(self, cfg):
        required = {"H_history", "R_hot", "T_match", "U_fit", "S_search"}
        assert required <= cfg["weights"].keys(), f"Missing dims: {required - cfg['weights'].keys()}"

    def test_thresholds_exist(self, cfg):
        required = ["min_score", "recommended_score", "excellent_score"]
        for k in required:
            assert k in cfg["thresholds"], f"Missing threshold: {k}"

    def test_R_hot_subfactors_sum_to_one(self, cfg):
        sf = cfg["R_hot_subfactors"]
        total = sf["search_share"] + sf["recommend_share"] + sf["growth_share"]
        assert abs(total - 1.0) < 0.01

    def test_penalty_values_non_negative(self, cfg):
        for k, v in cfg["penalty"].items():
            assert 0 <= v <= 1, f"Penalty {k}={v} outside [0,1]"

    def test_overseas_weight_adjust(self, cfg):
        adj = cfg["overseas_adaptation"]["weight_adjustments"]
        assert "S_search" in adj
        assert "R_hot" in adj


# ============== review_weights.yaml ==============

class TestReviewWeightsConfig:

    @pytest.fixture
    def cfg(self):
        return load_config("review_weights.yaml")

    def test_tier1_has_four_metrics(self, cfg):
        assert len(cfg["tier1"]) == 4

    def test_tier1_weights_sum_to_one(self, cfg):
        total = sum(m["weight"] for m in cfg["tier1"])
        assert abs(total - 1.0) < 0.01

    def test_tier2_weights_sum_to_one(self, cfg):
        total = sum(m["weight"] for m in cfg["tier2"])
        assert abs(total - 1.0) < 0.01

    def test_tier3_weights_sum_to_one(self, cfg):
        total = sum(m["weight"] for m in cfg["tier3"])
        assert abs(total - 1.0) < 0.01

    def test_each_metric_has_key_qualified_excellent(self, cfg):
        for tier_name in ["tier1", "tier2"]:
            for m in cfg[tier_name]:
                assert "key" in m
                assert "qualified" in m
                assert "excellent" in m

    def test_attribution_enabled(self, cfg):
        assert cfg["attribution"]["enabled"] is True

    def test_search_blind_spot_enabled(self, cfg):
        assert cfg["search_blind_spot"]["enabled"] is True


# ============== ab_test.yaml ==============

class TestABTestConfig:

    @pytest.fixture
    def cfg(self):
        return load_config("ab_test.yaml")

    def test_default_params_exist(self, cfg):
        required = ["split_ratio", "min_sample_size", "confidence_threshold", "p_value_threshold"]
        for k in required:
            assert k in cfg["default"], f"Missing default: {k}"

    def test_split_ratio_valid(self, cfg):
        r = cfg["default"]["split_ratio"]
        assert 0 <= r <= 1

    def test_templates_exists(self, cfg):
        assert len(cfg["templates"]) > 0

    def test_auto_trigger_exists(self, cfg):
        assert cfg["auto_trigger"]["enabled"] is True

    def test_significance_config(self, cfg):
        sig = cfg["significance"]
        assert "method" in sig
        assert "direction" in sig
        assert "bonferroni_correction" in sig


# ============== data_source_bias.yaml ==============

class TestDataSourceBiasConfig:

    @pytest.fixture
    def cfg(self):
        return load_config("data_source_bias.yaml")

    def test_has_expected_sources(self, cfg):
        expected = {"chanmama", "mediacrawler", "oceanengine", "tiktok_creative"}
        sources = set(cfg["sources"].keys())
        assert expected <= sources, f"Missing sources: {expected - sources}"

    def test_each_source_has_required_fields(self, cfg):
        required = {"confidence", "bias", "bias_magnitude", "coverage", "suitable_for"}
        for name, src in cfg["sources"].items():
            missing = required - src.keys()
            assert not missing, f"Source {name} missing: {missing}"

    def test_confidence_range(self, cfg):
        for name, src in cfg["sources"].items():
            assert 0 <= src["confidence"] <= 1, f"{name}.confidence out of range"

    def test_bias_magnitude_range(self, cfg):
        for name, src in cfg["sources"].items():
            assert 0 <= src["bias_magnitude"] <= 1, f"{name}.bias_magnitude out of range"

    def test_fusion_rules_exist(self, cfg):
        assert "weighting_method" in cfg["fusion_rules"]
        assert cfg["fusion_rules"]["weighting_method"] == "confidence_weighted"

    def test_search_blind_spot_config(self, cfg):
        assert "search_blind_spot" in cfg
        assert cfg["search_blind_spot"]["coverage_threshold"] > 0


# ============== model_routing.yaml ==============

class TestModelRoutingConfig:

    @pytest.fixture
    def cfg(self):
        return load_config("model_routing.yaml")

    def test_domestic_layers_three_tiers(self, cfg):
        layers = cfg["layers"]
        assert set(["L1", "L2", "L3"]) <= set(layers.keys())

    def test_overseas_layers_three_tiers(self, cfg):
        """P1-03: 海外版必须有 L1/L2/L3 分层"""
        layers = cfg.get("overseas_layers", {})
        assert set(["L1", "L2", "L3"]) <= set(layers.keys()), \
            f"Missing overseas tiers: {set(['L1','L2','L3']) - set(layers.keys())}"

    def test_overseas_layers_have_models(self, cfg):
        layers = cfg["overseas_layers"]
        for tier in ("L1", "L2", "L3"):
            assert "model" in layers[tier], f"overseas {tier} missing model"

    def test_overseas_cheap_first_ordering(self, cfg):
        """L2 成本应低于 L3（cheap-first 保证）"""
        layers = cfg["overseas_layers"]
        assert layers["L2"]["cost_per_call"] <= layers["L3"]["cost_per_call"]

    def test_overseas_routing_rules_use_market_flag(self, cfg):
        """海外路由规则应以 market != 'cn' 区分"""
        rules = cfg.get("overseas_routing_rules", [])
        assert len(rules) > 0
        assert any("market != 'cn'" in r["condition"] for r in rules)
