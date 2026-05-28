"""Services 层 — 业务服务与基础设施

v1: 渲染引擎注册表 + 意图路由 + Token 预算 + 健康监控
v2: 熔断器 + 资产溯源 + 补偿事务
v3: 输出安全(PreLLMGuard/InLLMGuard) + LLM路由(CostAwareRouter) + 全链路追踪(TraceManager)
    + 分层记忆(MemoryManager) + Prompt模板(PromptManager) + 冷启动(ColdStartService) + 信任等级(TrustLevelManager)
v4: 偏好引擎(ProfileEngine) + 权力交接(PowerHandoverFSM) + 内容路由(ContentTypeRouter)
"""
