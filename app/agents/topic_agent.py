"""TopicAgent — 选题Agent（六维评分 + S_search + S_localization + R_hot 四子因子 + 海外适配）

核心逻辑:
1. 接收 DATA_COLLECTED 事件（数据就绪）
2. 六维评分: S_topic = w1·H_history + w2·R_hot + w3·T_match + w4·U_fit + w5·S_search + w6·S_localization
3. R_hot 拆分为三子因子: R_search + R_recommend + R_growth
4. S_search 数据缺失时回退中位值 0.5 + confidence=low
5. S_localization: 国内市场默认 1.0（无需本地化），海外评估适配难度/潜力
6. 海外市场权重调整（S_localization 加权、R_hot/U_fit 降权）
7. 发出 TOPIC_SELECTED 事件
"""
from __future__ import annotations
import logging
from dataclasses import dataclass, field
from typing import Optional, Protocol

from app.agents.base import BaseAgent
from app.agents.competitor_analyzer import CompetitorAnalyzer
from app.agents.low_fan_hit_boost import LowFanHitBoost
from app.event_bus import Event, EventType
from app.services.circuit_breaker import CircuitBreaker, CircuitState
from app.services.output_guard import PreLLMGuard          # v3 新增
from app.services.trace_manager import TraceManager         # v3 新增
from app.services.profile_engine import ProfileEngine       # v5 新增

logger = logging.getLogger(__name__)


# ============== 数据提供者协议 ==============

class SearchDataProvider(Protocol):
    """搜索量数据提供者接口"""
    def get_search_volume(self, keyword: str, market: str = "cn") -> dict:
        """返回 {"volume": float, "confidence": str}"""
        ...


class HotDataProvider(Protocol):
    """热度数据提供者接口"""
    def get_hot_data(self, keyword: str, market: str = "cn") -> dict:
        """返回 {"search_hot": float, "recommend_hot": float, "growth_rate": float}"""
        ...


class DefaultSearchDataProvider:
    """默认搜索数据提供者 — 返回中位值（用于测试或数据缺失时）

    DEPRECATED (v6): v6 已由 DataCollectionAgent 真实采集替代，仅保留作
    数据缺失时的兜底 fallback（三层降级 L3）。生产路径应注入真实数据源。
    """
    DEPRECATED = True

    def __init__(self, *args, **kwargs):
        logger.warning("DefaultSearchDataProvider is DEPRECATED (v6): 请注入真实搜索数据源")
        super().__init__()

    def get_search_volume(self, keyword: str, market: str = "cn") -> dict:
        return {"volume": 0.5, "confidence": "low"}


class LocalizationDataProvider(Protocol):
    """本地化适配度数据提供者接口"""
    def get_localization_score(self, keyword: str, market: str = "cn") -> dict:
        """返回 {"score": float, "confidence": str}"""
        ...


class DefaultLocalizationDataProvider:
    """默认本地化数据提供者 — 国内返回1.0（无需本地化），海外返回0.5+low

    DEPRECATED (v6): 由真实本地化数据源替代；保留作 fallback。
    """
    DEPRECATED = True

    def __init__(self, *args, **kwargs):
        logger.warning("DefaultLocalizationDataProvider is DEPRECATED (v6)")
        super().__init__()

    def get_localization_score(self, keyword: str, market: str = "cn") -> dict:
        if market == "cn":
            return {"score": 1.0, "confidence": "high"}
        return {"score": 0.5, "confidence": "low"}


class DefaultHotDataProvider:
    """默认热度数据提供者 — 返回中位值

    DEPRECATED (v6): 由 DataCollectionAgent 真实热搜数据替代；保留作 fallback。
    """
    DEPRECATED = True

    def __init__(self, *args, **kwargs):
        logger.warning("DefaultHotDataProvider is DEPRECATED (v6)")
        super().__init__()

    def get_hot_data(self, keyword: str, market: str = "cn") -> dict:
        return {"search_hot": 0.5, "recommend_hot": 0.5, "growth_rate": 0.5}


# ============== 评分结果 ==============

@dataclass
class TopicScore:
    """选题评分结果"""
    topic_id: str
    keyword: str
    S_topic: float                          # 总分
    dimensions: dict[str, float]            # 六维各分
    R_hot_detail: dict[str, float] = field(default_factory=dict)  # R_hot 子因子
    penalties: list[str] = field(default_factory=list)
    search_confidence: str = "high"         # high / medium / low
    localization_confidence: str = "high"   # high / medium / low
    market: str = "cn"
    is_excellent: bool = False
    is_recommended: bool = False
    is_below_threshold: bool = False

    def __post_init__(self):
        # 根据阈值标记
        # 这些值会在 TopicAgent.score_topic() 中被正确设置
        pass


# ============== TopicAgent ==============

class TopicAgent(BaseAgent):
    """选题Agent — 五维评分模型

    用法:
        agent = TopicAgent(config=scoring_config)
        result = agent.score_topic(
            keyword="AI绘画",
            H_history=0.7, R_hot=0.8, T_match=0.6, U_fit=0.5,
            market="cn"
        )
    """

    agent_id = "topic_agent"
    subscribed_events = [
        EventType.DATA_COLLECTED,
        EventType.STRATEGY_REVIEWED,  # v6: 战略审核结果
        EventType.TREND_ANALYZED,     # v6: 趋势分析结果
    ]

    def __init__(self, config: dict,
                 search_provider: Optional[SearchDataProvider] = None,
                 hot_provider: Optional[HotDataProvider] = None,
                 localization_provider: Optional[LocalizationDataProvider] = None,
                 prior_winner_lookup: Optional[Callable[[str, str], bool]] = None,
                 knowledge_boost: float = 0.05,
                 circuit_breakers: Optional[dict[str, CircuitBreaker]] = None,
                 fallback_sources: Optional[dict[str, str]] = None,
                 pre_guard: Optional[PreLLMGuard] = None,       # v3
                 tracer: Optional[TraceManager] = None,          # v3
                 profile_engine: Optional[ProfileEngine] = None, # v5: 偏好渗透
                 bus=None):
        super().__init__(bus=bus)
        self.config = config
        self.search_provider = search_provider or DefaultSearchDataProvider()
        self.hot_provider = hot_provider or DefaultHotDataProvider()
        self.localization_provider = localization_provider or DefaultLocalizationDataProvider()
        # v6: 竞品分析和低粉爆款注入
        self.competitor_analyzer: Optional[CompetitorAnalyzer] = None
        self.low_fan_hit_boost: Optional[LowFanHitBoost] = None
        # 知识闭环：历史曾达 excellent 的选题 → 下次评分加成（grill-me G1）
        self.prior_winner_lookup = prior_winner_lookup
        self.knowledge_boost = knowledge_boost
        self._pending_data: dict = {}  # 存储等待评分的数据

        # v2 可靠性架构：数据源熔断器（Design 2.6.1）
        self.circuit_breakers = circuit_breakers or {}
        # fallback_sources: {"chandama": "baidu_hot", "douyin_hot": "baidu_hot", ...}
        self.fallback_sources = fallback_sources or {}

        # v3 安全与追踪
        self.pre_guard = pre_guard or PreLLMGuard()
        self.tracer = tracer or TraceManager()

        # v5 偏好渗透
        self.profile_engine = profile_engine

        # v6: 战略审核 + 趋势分析结果缓存
        self._strategy_cache: dict[str, dict] = {}
        self._trend_cache: dict[str, dict] = {}

    def handle_event(self, event: Event) -> None:
        """处理事件（DATA_COLLECTED / STRATEGY_REVIEWED / TREND_ANALYZED）"""
        if event.type == EventType.DATA_COLLECTED:
            self._handle_data_collected(event)
        elif event.type == EventType.STRATEGY_REVIEWED:
            self._handle_strategy_reviewed(event)
        elif event.type == EventType.TREND_ANALYZED:
            self._handle_trend_analyzed(event)

    def _handle_data_collected(self, event: Event) -> None:
        """处理数据采集事件 — 评分并发布"""
        payload = event.payload
        self._pending_data.update(payload)
        logger.info("TopicAgent received data: %d items", len(payload))

        # 如果数据包含待评分选题，立即评分
        topics = payload.get("topics", [])
        for topic in topics:
            self._evaluate_and_publish(topic)

    def _handle_strategy_reviewed(self, event: Event) -> None:
        """缓存战略审核结果，供评分时加成"""
        payload = event.payload
        keyword = payload.get("keyword", "")
        if keyword:
            self._strategy_cache[keyword] = payload
            logger.debug("TopicAgent cached strategy review for '%s': %s",
                         keyword, payload.get("verdict"))

    def _handle_trend_analyzed(self, event: Event) -> None:
        """缓存趋势分析结果，供评分时加成"""
        payload = event.payload
        keyword = payload.get("keyword", "")
        if keyword:
            self._trend_cache[keyword] = payload
            logger.debug("TopicAgent cached trend analysis for '%s': %s",
                         keyword, payload.get("overall_trend"))

    def _evaluate_and_publish(self, topic: dict) -> None:
        """评分并发布 TOPIC_SELECTED 事件"""
        result = self.score_topic(
            keyword=topic.get("keyword", ""),
            topic_id=topic.get("topic_id", ""),
            H_history=topic.get("H_history", 0.5),
            T_match=topic.get("T_match", 0.5),
            U_fit=topic.get("U_fit", 0.5),
            R_hot_data=topic.get("R_hot_data"),
            market=topic.get("market", "cn"),
            penalties=topic.get("penalties", []),
        )
        if not result.is_below_threshold:
            # v5: 偏好渗透 — 注入用户偏好上下文
            user_id = topic.get("user_id", "default")
            profile_ctx = {}
            if self.profile_engine:
                try:
                    profile_ctx = self.profile_engine.get_theme_context(user_id)
                except Exception as e:
                    logger.warning("Profile engine get_theme_context failed for %s: %s", user_id, e)
                    pass

            self.publish(EventType.TOPIC_SELECTED, {
                "topic_id": result.topic_id,
                "keyword": result.keyword,
                "S_topic": result.S_topic,
                "dimensions": result.dimensions,
                "R_hot_detail": result.R_hot_detail,
                "search_confidence": result.search_confidence,
                "market": result.market,
                # platform 透传：海外内容必须携带正确平台（tiktok/youtube/douyin...）
                # 否则下游 ScheduleAgent 会静默回退 douyin，导致错排（grill-me Q2 修复）
                "platform": topic.get("platform", "douyin"),
                # 内容元数据透传：供 ProduceAgent 海外合规闸门做真实文本校验（grill-me Q1 修复）
                "description": topic.get("description", ""),
                "script": topic.get("script", ""),
                "tags": topic.get("tags", []),
                # v5: 偏好渗透上下文
                "profile_context": profile_ctx,
            })

    def score_topic(
        self,
        keyword: str,
        topic_id: str = "",
        H_history: float = 0.5,
        R_hot: Optional[float] = None,
        T_match: float = 0.5,
        U_fit: float = 0.5,
        R_hot_data: Optional[dict] = None,
        market: str = "cn",
        penalties: Optional[list[str]] = None,
        hours_since_hot: Optional[float] = None,
        D_diff: Optional[float] = None,           # v6: 差异化维度
        competitor_data: Optional[list[dict]] = None,  # v6: 竞品数据
        low_fan_hits: Optional[list] = None,       # v6: 低粉爆款数据
    ) -> TopicScore:
        """七维选题评分（v6 升级：六维→七维，新增 D_diff）

        Args:
            keyword: 选题关键词
            topic_id: 选题ID
            H_history: 历史维度分 (0-1)
            R_hot: 热度维度分 (0-1)，若提供则直接使用，否则从 R_hot_data 计算
            T_match: 话题匹配分 (0-1)
            U_fit: 用户匹配分 (0-1)
            R_hot_data: 热度子因子 {"search_hot", "recommend_hot", "growth_rate"}
            market: 市场代码 (cn/us/sa/...)
            penalties: 降权标签列表
            hours_since_hot: 热点产生后经过的小时数（None=不衰减）
            D_diff: 差异化维度分 (0-1)，v6 新增；若不提供则从 competitor_data/low_fan_hits 计算
            competitor_data: 竞品数据列表（用于计算 D_diff）
            low_fan_hits: 低粉爆款数据列表（用于 D_diff 加成）

        Returns:
            TopicScore 包含总分和各维度分
        """
        penalties = penalties or []
        weights = self._get_weights(market)

        # 计算 R_hot（含子因子拆分）
        R_hot_val, R_hot_detail = self._calculate_R_hot(
            keyword, R_hot, R_hot_data, market, weights
        )

        # 应用48h热点时效衰减
        R_hot_val = self._apply_decay(R_hot_val, hours_since_hot)

        # 计算 S_search
        S_search_val, search_confidence = self._calculate_S_search(
            keyword, market
        )

        # 计算 S_localization
        S_localization_val, localization_confidence = self._calculate_S_localization(
            keyword, market
        )

        # 计算 D_diff（差异化维度，v6 新增）
        D_diff_val = self._calculate_D_diff(
            keyword, D_diff, competitor_data, low_fan_hits
        )

        # 七维加权（v6 升级：六维→七维，新增 D_diff）
        dimensions = {
            "H_history": H_history,
            "R_hot": R_hot_val,
            "T_match": T_match,
            "U_fit": U_fit,
            "S_search": S_search_val,
            "S_localization": S_localization_val,
            "D_diff": D_diff_val,
        }

        S_topic = (
            weights.get("H_history", 0.18) * H_history +
            weights.get("R_hot", 0.18) * R_hot_val +
            weights.get("T_match", 0.18) * T_match +
            weights.get("U_fit", 0.13) * U_fit +
            weights.get("S_search", 0.13) * S_search_val +
            weights.get("S_localization", 0.08) * S_localization_val +
            weights.get("D_diff", 0.12) * D_diff_val  # v6: 差异化维度
        )

        # 应用降权
        penalty_factors = self.config.get("penalty", {})
        for p in penalties:
            factor = penalty_factors.get(p, 1.0)
            S_topic *= (1.0 - factor)
            logger.info("Applied penalty '%s': factor=%.2f", p, factor)

        # 知识闭环加成：历史曾达 excellent 的选题 → 小幅加成（grill-me G1）
        if self.prior_winner_lookup is not None and self.prior_winner_lookup(keyword, market):
            S_topic = min(1.0, S_topic * (1.0 + self.knowledge_boost))
            logger.info("Knowledge boost applied for keyword=%s (x%.2f)",
                        keyword, 1.0 + self.knowledge_boost)

        # v6 加成：战略审核 + 趋势分析
        strategy = self._strategy_cache.get(keyword, {})
        if strategy:
            verdict = strategy.get("verdict", "")
            if verdict == "pass":
                S_topic = min(1.0, S_topic + 0.05)
            elif verdict == "reject":
                S_topic *= 0.90  # 10% 惩罚
            logger.debug("Strategy boost applied for '%s' (verdict=%s)", keyword, verdict)

        trend = self._trend_cache.get(keyword, {})
        if trend:
            overall = trend.get("overall_trend", "")
            if overall in ("hot", "spiking"):
                S_topic = min(1.0, S_topic + 0.03)
            elif overall == "cooling":
                S_topic *= 0.95
            logger.debug("Trend boost applied for '%s' (trend=%s)", keyword, overall)

        # 阈值判断
        thresholds = self.config.get("thresholds", {})
        min_score = thresholds.get("min_score", 0.40)
        recommended = thresholds.get("recommended_score", 0.65)
        excellent = thresholds.get("excellent_score", 0.80)

        return TopicScore(
            topic_id=topic_id,
            keyword=keyword,
            S_topic=round(S_topic, 4),
            dimensions=dimensions,
            R_hot_detail=R_hot_detail,
            penalties=penalties,
            search_confidence=search_confidence,
            localization_confidence=localization_confidence,
            market=market,
            is_excellent=S_topic >= excellent,
            is_recommended=S_topic >= recommended,
            is_below_threshold=S_topic < min_score,
        )

    def _get_weights(self, market: str) -> dict:
        """获取权重，海外市场做调整"""
        weights = dict(self.config.get("weights", {}))
        overseas = self.config.get("overseas_adaptation", {})
        enabled_markets = overseas.get("enabled_markets", [])
        if market in enabled_markets:
            adjustments = overseas.get("weight_adjustments", {})
            for k, delta in adjustments.items():
                if k in weights:
                    weights[k] = round(weights[k] + delta, 2)
        return weights

    def _calculate_R_hot(
        self,
        keyword: str,
        R_hot: Optional[float],
        R_hot_data: Optional[dict],
        market: str,
        weights: dict,
    ) -> tuple[float, dict]:
        """计算 R_hot 维度（含子因子拆分）"""
        subfactors = self.config.get("R_hot_subfactors", {})
        search_share = subfactors.get("search_share", 0.40)
        recommend_share = subfactors.get("recommend_share", 0.40)
        growth_share = subfactors.get("growth_share", 0.20)

        if R_hot is not None:
            # 直接提供了 R_hot 总分，按子因子比例反推
            return R_hot, {
                "R_search": round(R_hot * search_share / (search_share + recommend_share + growth_share) * 3, 4),
                "R_recommend": round(R_hot * recommend_share / (search_share + recommend_share + growth_share) * 3, 4),
                "R_growth": round(R_hot * growth_share / (search_share + recommend_share + growth_share) * 3, 4),
            }

        # 从 R_hot_data 或 hot_provider 计算
        if R_hot_data is None:
            R_hot_data = self.hot_provider.get_hot_data(keyword, market)

        R_search = R_hot_data.get("search_hot", 0.5)
        R_recommend = R_hot_data.get("recommend_hot", 0.5)
        R_growth = R_hot_data.get("growth_rate", 0.5)

        R_hot_val = (
            search_share * R_search +
            recommend_share * R_recommend +
            growth_share * R_growth
        )

        return round(R_hot_val, 4), {
            "R_search": R_search,
            "R_recommend": R_recommend,
            "R_growth": R_growth,
        }

    def _calculate_S_search(
        self, keyword: str, market: str
    ) -> tuple[float, str]:
        """计算 S_search 维度"""
        data = self.search_provider.get_search_volume(keyword, market)
        volume = data.get("volume", 0.5)
        confidence = data.get("confidence", "low")

        # 归一化 volume 到 [0, 1]
        # volume 假设已经是归一化后的值（0-1）
        S_search = min(max(volume, 0.0), 1.0)

        return round(S_search, 4), confidence

    def _calculate_S_localization(
        self, keyword: str, market: str
    ) -> tuple[float, str]:
        """计算 S_localization 维度（本地化适配度）

        国内市场(market=cn)默认1.0 — 无需本地化；
        海外市场由 localization_provider 评估适配难度/潜力。
        """
        data = self.localization_provider.get_localization_score(keyword, market)
        score = data.get("score", 0.5)
        confidence = data.get("confidence", "low")

        # 归一化到 [0, 1]
        S_localization = min(max(score, 0.0), 1.0)

        return round(S_localization, 4), confidence

    def _calculate_D_diff(
        self,
        keyword: str,
        D_diff: Optional[float] = None,
        competitor_data: Optional[list[dict]] = None,
        low_fan_hits: Optional[list] = None,
    ) -> float:
        """计算 D_diff 差异化维度（v6 新增）

        策略：
        1. 如果 explicit D_diff 提供，直接使用
        2. 否则从 competitor_data 用 CompetitorAnalyzer 计算
        3. 再加低粉爆款加成
        4. 兜底返回 0.5（中性）
        """
        if D_diff is not None:
            return round(max(0.0, min(1.0, D_diff)), 4)

        base_diff = 0.5  # 默认中性

        # 竞品分析
        if competitor_data is not None and self.competitor_analyzer:
            try:
                analysis = self.competitor_analyzer.analyze(keyword, competitor_data)
                base_diff = analysis.diff_score
            except Exception:
                logger.warning("CompetitorAnalyzer failed, using default D_diff")
                base_diff = 0.5

        # 低粉爆款加成
        if low_fan_hits and self.low_fan_hit_boost:
            try:
                boost = self.low_fan_hit_boost.calculate_boost(keyword, low_fan_hits)
                # 低粉爆款加成最多提升 0.15
                base_diff = min(1.0, base_diff + boost.boost_score * 0.15)
            except Exception:
                logger.warning("LowFanHitBoost failed, skipping boost")

        return round(max(0.0, min(1.0, base_diff)), 4)

    def _apply_decay(
        self, R_hot_val: float, hours_since_hot: Optional[float]
    ) -> float:
        """应用热点时效衰减

        R_hot_effective = R_hot * max(0, 1 - hours / decay_window)
        - hours=0  → 无衰减(1.0)
        - hours=24 → 50%
        - hours≥48 → 0%（不再作为热点输入）
        """
        if hours_since_hot is None:
            return R_hot_val

        decay_cfg = self.config.get("decay", {})
        if not decay_cfg.get("enabled", True):
            return R_hot_val

        window = decay_cfg.get("window_hours", 48)
        decay_factor = max(0.0, 1.0 - hours_since_hot / window)
        result = R_hot_val * decay_factor

        if decay_factor < 1.0:
            logger.info(
                "Applied decay: R_hot %.4f → %.4f (hours=%.1f, window=%dh, factor=%.2f)",
                R_hot_val, result, hours_since_hot, window, decay_factor
            )

        return round(result, 4)

    # ============== v2 可靠性架构：熔断器集成 ==============

    def get_source_statuses(self) -> list[dict]:
        """获取所有数据源熔断器状态（供 API 端点查询）"""
        return [cb.status for cb in self.circuit_breakers.values()]

    def _fetch_with_cb(
        self,
        fetch_fn,
        source_name: str,
        fallback_name: Optional[str] = None,
        *args,
        **kwargs,
    ):
        """用 CircuitBreaker 保护数据源调用

        Args:
            fetch_fn: 数据获取函数
            source_name: 数据源名称（对应 circuit_breakers 的 key）
            fallback_name: 降级数据源名称

        Returns:
            数据获取结果，若熔断则返回 None
        """
        cb = self.circuit_breakers.get(source_name)
        if cb is None:
            # 无熔断器配置，直接调用
            return fetch_fn(*args, **kwargs)

        if not cb.can_execute():
            # 熔断中，尝试 fallback
            logger.warning(
                "CircuitBreaker[%s] is OPEN, trying fallback '%s'",
                source_name, fallback_name
            )
            self.publish(EventType.DATA_SOURCE_DEGRADED, {
                "source": source_name,
                "state": cb.status["state"],
                "fallback": fallback_name,
            })
            return None

        try:
            result = fetch_fn(*args, **kwargs)
            prev_state = cb.state
            state_change = cb.record_success()
            if state_change == CircuitState.CLOSED and prev_state == CircuitState.HALF_OPEN:
                self.publish(EventType.CIRCUIT_BREAKER_RECOVERED, {
                    "source": source_name,
                })
            return result
        except Exception as e:
            prev_state = cb.state
            state_change = cb.record_failure()
            if state_change == CircuitState.OPEN and prev_state != CircuitState.OPEN:
                self.publish(EventType.CIRCUIT_BREAKER_TRIPPED, {
                    "source": source_name,
                    "failure_count": cb.failure_count,
                })
            logger.warning("CircuitBreaker[%s] failure: %s", source_name, e)
            # 尝试 fallback
            if fallback_name and fallback_name in self.circuit_breakers:
                fallback_cb = self.circuit_breakers[fallback_name]
                if fallback_cb.can_execute():
                    logger.info("Trying fallback source '%s'", fallback_name)
                    try:
                        return fetch_fn(*args, **kwargs)
                    except Exception as e:
                        logger.warning("Fallback source '%s' fetch failed: %s", fallback_name, e)
                        fallback_cb.record_failure()
            return None

    def fetch_hot_data(self, keyword: str, market: str = "cn") -> Optional[dict]:
        """带熔断保护的热度数据获取"""
        return self._fetch_with_cb(
            self.hot_provider.get_hot_data,
            source_name="hot_provider",
            fallback_name=self.fallback_sources.get("hot_provider"),
            keyword=keyword,
            market=market,
        )

    def fetch_search_data(self, keyword: str, market: str = "cn") -> Optional[dict]:
        """带熔断保护的搜索数据获取"""
        return self._fetch_with_cb(
            self.search_provider.get_search_volume,
            source_name="search_provider",
            fallback_name=self.fallback_sources.get("search_provider"),
            keyword=keyword,
            market=market,
        )
