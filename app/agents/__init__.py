"""Agents 子包 — 四Agent 编排核心

四Agent 通过 EventBus 解耦通信：
1. TopicAgent   — 选题：五维评分 + 搜索量预测
2. ProduceAgent — 生产：模板匹配 + 视频生成双后端
3. ScheduleAgent— 排期：带约束排期 + 多平台时段
4. ReviewAgent  — 复盘：Tier1/2/3 指标 + 归因分析 + AB实验
"""
