"""TrendAnalyzer — 趋势分析Agent（热搜趋势/飙升词识别/热度预测）

核心职责：
1. 分析采集到的热点数据，识别趋势模式
2. 识别飙升词（短时间内热度快速上升的关键词）
3. 预测热度走势（上升/下降/平稳）
4. 输出趋势分析报告，供TopicAgent评分参考

v6新增：从"功能描述"升级为真实趋势分析Agent
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Optional

from app.agents.base import BaseAgent
from app.event_bus import Event, EventType

logger = logging.getLogger(__name__)


# ============== 数据结构 ==============

@dataclass
class TrendSignal:
    """趋势信号"""
    keyword: str
    current_score: float  # 当前热度分 0-100
    previous_score: float  # 上一次热度分
    change_rate: float  # 变化率（正=上升，负=下降）
    trend: str  # "rising" / "falling" / "stable" / "spiking"
    confidence: float  # 置信度 0-1
    sources: list[str] = field(default_factory=list)
    first_seen: Optional[datetime] = None
    peak_time: Optional[datetime] = None


@dataclass
class TrendAnalysis:
    """趋势分析结果"""
    keyword: str
    overall_trend: str  # "hot" / "rising" / "stable" / "cooling" / "cold"
    trend_score: float  # 0-1，越高表示趋势越好
    signals: list[TrendSignal]
    prediction: str  # "继续上升" / "即将下降" / "保持稳定"
    prediction_confidence: float
    recommendation: str  # "立即跟进" / "观望" / "放弃"

    def to_dict(self) -> dict:
        return {
            "keyword": self.keyword,
            "overall_trend": self.overall_trend,
            "trend_score": round(self.trend_score, 4),
            "signals": [
                {
                    "keyword": s.keyword,
                    "current_score": round(s.current_score, 2),
                    "change_rate": round(s.change_rate, 4),
                    "trend": s.trend,
                    "confidence": round(s.confidence, 2),
                    "sources": s.sources,
                }
                for s in self.signals
            ],
            "prediction": self.prediction,
            "prediction_confidence": round(self.prediction_confidence, 4),
            "recommendation": self.recommendation,
        }


# ============== TrendAnalyzer ==============

class TrendAnalyzer(BaseAgent):
    """趋势分析Agent — 热搜趋势/飙升词识别/热度预测

    用法:
        analyzer = TrendAnalyzer(config=trend_config)
        analyzer.start()
        # 自动订阅 DATA_COLLECTED 事件并分析
    """

    agent_id = "trend_analyzer"
    subscribed_events = [EventType.DATA_COLLECTED]

    def __init__(self, config: dict, bus=None):
        super().__init__(bus=bus)
        self.config = config or {}
        # 趋势阈值
        self.spike_threshold = self.config.get("spike_threshold", 0.5)  # 飙升阈值（变化率>50%）
        self.rising_threshold = self.config.get("rising_threshold", 0.2)  # 上升阈值
        self.falling_threshold = self.config.get("falling_threshold", -0.2)  # 下降阈值
        # 历史数据缓存（keyword -> list of (timestamp, score)）
        self._history: dict[str, list[tuple[datetime, float]]] = {}
        self._max_history = self.config.get("max_history_points", 10)

    def handle_event(self, event: Event) -> None:
        """处理 DATA_COLLECTED 事件 — 分析趋势"""
        payload = event.payload
        topics = payload.get("topics", [])
        collected_at = payload.get("collected_at", datetime.now().isoformat())

        for topic in topics:
            analysis = self._analyze_trend(topic, collected_at)
            logger.info(
                "Trend analysis for '%s': %s (score=%.3f, %s)",
                analysis.keyword, analysis.overall_trend,
                analysis.trend_score, analysis.recommendation
            )

            # 发布趋势分析结果（供TopicAgent参考）
            self.publish(EventType.TREND_ANALYZED, {
                "topic_id": topic.get("topic_id", ""),
                "keyword": analysis.keyword,
                "trend_score": analysis.trend_score,
                "overall_trend": analysis.overall_trend,
                "prediction": analysis.prediction,
                "recommendation": analysis.recommendation,
                "signals": analysis.to_dict()["signals"],
            })

    def _analyze_trend(self, topic: dict, collected_at: str) -> TrendAnalysis:
        """分析单个选题的趋势"""
        keyword = topic.get("keyword", "")
        current_score = topic.get("score", 50.0)  # 当前热度分 0-100
        source = topic.get("source", "unknown")

        # 更新历史
        now = datetime.fromisoformat(collected_at) if isinstance(collected_at, str) else datetime.now()
        self._update_history(keyword, now, current_score)

        # 获取历史信号
        signals = self._get_signals(keyword, current_score, source)

        # 计算整体趋势
        overall_trend, trend_score = self._calculate_overall_trend(signals)

        # 预测
        prediction, pred_confidence = self._predict_trend(keyword, signals)

        # 推荐
        recommendation = self._get_recommendation(overall_trend, trend_score, pred_confidence)

        return TrendAnalysis(
            keyword=keyword,
            overall_trend=overall_trend,
            trend_score=trend_score,
            signals=signals,
            prediction=prediction,
            prediction_confidence=pred_confidence,
            recommendation=recommendation,
        )

    def _update_history(self, keyword: str, timestamp: datetime, score: float) -> None:
        """更新关键词历史数据"""
        if keyword not in self._history:
            self._history[keyword] = []
        self._history[keyword].append((timestamp, score))
        # 限制历史长度
        if len(self._history[keyword]) > self._max_history:
            self._history[keyword] = self._history[keyword][-self._max_history:]

    def _get_signals(self, keyword: str, current_score: float,
                     source: str) -> list[TrendSignal]:
        """获取趋势信号"""
        signals = []
        history = self._history.get(keyword, [])

        if len(history) >= 2:
            # 计算变化率
            prev_time, prev_score = history[-2]
            curr_time, curr_score = history[-1]
            time_diff = (curr_time - prev_time).total_seconds() / 3600  # 小时

            if time_diff > 0:
                change_rate = (curr_score - prev_score) / prev_score if prev_score > 0 else 0.0
            else:
                change_rate = 0.0

            # 判断趋势
            if change_rate > self.spike_threshold:
                trend = "spiking"
            elif change_rate > self.rising_threshold:
                trend = "rising"
            elif change_rate < self.falling_threshold:
                trend = "falling"
            else:
                trend = "stable"

            # 置信度：数据点越多置信度越高
            confidence = min(len(history) / 5, 1.0)

            signals.append(TrendSignal(
                keyword=keyword,
                current_score=current_score,
                previous_score=prev_score,
                change_rate=change_rate,
                trend=trend,
                confidence=confidence,
                sources=[source],
                first_seen=history[0][0] if history else None,
            ))
        else:
            # 首次出现
            signals.append(TrendSignal(
                keyword=keyword,
                current_score=current_score,
                previous_score=0.0,
                change_rate=0.0,
                trend="new",
                confidence=0.3,  # 新出现，置信度低
                sources=[source],
            ))

        return signals

    def _calculate_overall_trend(self, signals: list[TrendSignal]) -> tuple[str, float]:
        """计算整体趋势和趋势分"""
        if not signals:
            return "unknown", 0.5

        signal = signals[0]  # 主要信号

        # 趋势分计算
        if signal.trend == "spiking":
            trend_score = 0.95
            overall = "hot"
        elif signal.trend == "rising":
            trend_score = 0.8
            overall = "rising"
        elif signal.trend == "stable":
            trend_score = 0.6
            overall = "stable"
        elif signal.trend == "falling":
            trend_score = 0.3
            overall = "cooling"
        elif signal.trend == "new":
            # 新出现的内容，根据当前分判断
            if signal.current_score >= 70:
                trend_score = 0.75
                overall = "hot"
            elif signal.current_score >= 50:
                trend_score = 0.6
                overall = "rising"
            else:
                trend_score = 0.4
                overall = "stable"
        else:
            trend_score = 0.5
            overall = "unknown"

        return overall, trend_score

    def _predict_trend(self, keyword: str, signals: list[TrendSignal]) -> tuple[str, float]:
        """预测未来趋势"""
        if not signals:
            return "无法预测", 0.0

        signal = signals[0]
        history = self._history.get(keyword, [])

        if len(history) < 3:
            # 数据不足，基于当前趋势简单预测
            if signal.trend in ("spiking", "rising"):
                return "继续上升", 0.5
            elif signal.trend == "falling":
                return "即将下降", 0.5
            else:
                return "保持稳定", 0.5

        # 有足够历史数据，做简单线性回归
        scores = [s for _, s in history]
        if len(scores) >= 3:
            # 最近3个点的斜率
            recent_slope = scores[-1] - scores[-3]
            if recent_slope > 10:
                return "继续上升", 0.7
            elif recent_slope < -10:
                return "即将下降", 0.7
            else:
                return "保持稳定", 0.6

        return "保持稳定", 0.5

    def _get_recommendation(self, overall_trend: str, trend_score: float,
                            confidence: float) -> str:
        """根据趋势给出推荐"""
        if overall_trend == "hot" and trend_score >= 0.8:
            return "立即跟进"
        elif overall_trend in ("hot", "rising") and trend_score >= 0.6:
            return "立即跟进"
        elif overall_trend == "stable" and trend_score >= 0.5:
            return "观望"
        elif overall_trend == "cooling":
            return "放弃"
        else:
            return "观望"

    def get_history(self, keyword: str) -> list[tuple[datetime, float]]:
        """获取关键词历史数据（供外部查询）"""
        return self._history.get(keyword, [])

    def get_trending_keywords(self, min_score: float = 0.7,
                              limit: int = 20) -> list[dict]:
        """获取当前 trending 关键词列表"""
        results = []
        for keyword, history in self._history.items():
            if len(history) >= 2:
                latest_score = history[-1][1]
                prev_score = history[-2][1]
                change = (latest_score - prev_score) / prev_score if prev_score > 0 else 0

                if change > self.rising_threshold and latest_score >= 50:
                    results.append({
                        "keyword": keyword,
                        "current_score": latest_score,
                        "change_rate": round(change, 4),
                        "data_points": len(history),
                    })

        # 按变化率排序
        results.sort(key=lambda x: x["change_rate"], reverse=True)
        return results[:limit]

    def get_spiking_keywords(self, limit: int = 10) -> list[dict]:
        """获取飙升词列表（变化率超过阈值）"""
        results = []
        for keyword, history in self._history.items():
            if len(history) >= 2:
                latest_score = history[-1][1]
                prev_score = history[-2][1]
                change = (latest_score - prev_score) / prev_score if prev_score > 0 else 0

                if change > self.spike_threshold:
                    results.append({
                        "keyword": keyword,
                        "current_score": latest_score,
                        "previous_score": prev_score,
                        "spike_rate": round(change, 4),
                        "data_points": len(history),
                    })

        results.sort(key=lambda x: x["spike_rate"], reverse=True)
        return results[:limit]
