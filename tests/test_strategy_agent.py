"""StrategyAgent 单元测试"""
import pytest
from app.agents.strategy_agent import StrategyAgent, StrategyDimension
from app.event_bus import EventType


@pytest.fixture
def agent():
    return StrategyAgent(config={})


class TestStrategyAgent:
    def test_init(self, agent):
        assert agent.agent_id == "strategy_agent"
        assert EventType.DATA_COLLECTED in agent.subscribed_events
        assert agent.pass_threshold == 0.65
        assert agent.review_threshold == 0.45

    def test_review_topic_pass(self, agent):
        """测试通过审核的选题"""
        topic = {
            "topic_id": "t1",
            "keyword": "ChatGPT教程：3步做出AI绘画",
            "tags": ["ChatGPT", "AI绘画", "教程", "入门"],
            "description": "手把手教你用ChatGPT做AI绘画",
        }
        review = agent._review_topic(topic)

        assert review.topic_id == "t1"
        assert review.keyword == "ChatGPT教程：3步做出AI绘画"
        assert review.verdict == "pass"
        assert review.overall_score >= 0.65
        assert len(review.dimensions) == 6
        # "chatgpt教程" 关键词命中红海词，会有一个 differentiation 建议
        # 但不影响通过判定

    def test_review_topic_reject(self, agent):
        """测试拒绝的选题（高风险+赛道不匹配）"""
        topic = {
            "topic_id": "t2",
            "keyword": "破解免费账号薅羊毛共享",
            "tags": ["破解", "免费", "共享", "薅羊毛"],
            "description": "分享破解漏洞方法白嫖付费工具",
        }
        review = agent._review_topic(topic)

        assert review.verdict == "reject"
        assert review.overall_score < 0.45
        assert any("high_risk" in f for f in review.risk_flags)

    def test_evaluate_positioning(self, agent):
        """测试账号定位评估"""
        d = agent._evaluate_positioning("ChatGPT教程", ["AI", "教程"])
        assert d.name == "positioning"
        assert d.score >= 0.7
        assert "AI知识传播" in d.reasoning

    def test_evaluate_positioning_mismatch(self, agent):
        """测试不匹配的选题"""
        d = agent._evaluate_positioning("美食探店", ["美食", "探店"])
        assert d.score < 0.4
        assert "关联度低" in d.reasoning
        assert "mismatch" in d.flags

    def test_evaluate_audience(self, agent):
        """测试受众匹配度"""
        d = agent._evaluate_audience("AI绘画入门教程", ["AI绘画", "教程"],
                                       "零基础学AI绘画")
        assert d.name == "audience"
        assert d.score >= 0.6
        assert "beginner_friendly" in d.flags

    def test_evaluate_tone(self, agent):
        """测试内容调性"""
        d = agent._evaluate_tone("AI工具测评", ["测评"], "对比5款AI工具")
        assert d.name == "tone"
        assert d.score >= 0.6

    def test_evaluate_differentiation_red_sea(self, agent):
        """测试红海词"""
        d = agent._evaluate_differentiation("chatgpt教程", [])
        assert d.score < 0.5
        assert "red_sea" in d.flags

    def test_evaluate_differentiation_blue_ocean(self, agent):
        """测试蓝海词"""
        d = agent._evaluate_differentiation("冷门AI工具首发实测", ["冷门", "首发"])
        assert d.score >= 0.8
        assert "blue_ocean" in d.flags

    def test_evaluate_long_term(self, agent):
        """测试长期价值"""
        d = agent._evaluate_long_term("AI工具周报第10期", ["周报", "系列"])
        assert d.score >= 0.8
        assert "可持续" in d.reasoning

    def test_evaluate_risk_high(self, agent):
        """测试高风险"""
        d = agent._evaluate_risk("破解软件教程", ["破解"], "分享破解方法")
        assert d.score < 0.2
        assert "high_risk" in d.flags

    def test_evaluate_risk_safe(self, agent):
        """测试安全内容"""
        d = agent._evaluate_risk("AI绘画入门", ["AI绘画"], "零基础教程")
        assert d.score >= 0.8
        assert len(d.flags) == 0
