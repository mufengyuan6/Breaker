"""IntentRouter — 渲染引擎路由判定（Design 19/19.1/19.2）

决策优先级:
1. 用户指定优先（检查引擎冲突）
2. 无账号数据 → 冷启动默认 Remotion
3. 内容类型判定（text/image_text/video）
4. video_style 判定（简单拼接→Remotion / 丰富动感→ViMax）
5. 默认 Remotion
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Optional, Protocol

from app.services.render_engine_registry import RenderEngineRegistry

logger = logging.getLogger(__name__)


@dataclass
class RouteResult:
    """路由结果"""
    render_engine: str           # "remotion" | "vimax" | "none"
    confidence: float = 1.0
    note: str = ""
    fallback: Optional[str] = None
    render_mode: str = "local"   # local | cloud
    conflict: bool = False
    warning: Optional[str] = None


@dataclass
class TopicIntent:
    """路由输入：选题意图信息"""
    topic_id: str = ""
    render_engine: Optional[str] = None       # 用户指定引擎
    content_type: str = "video"               # text | image_text | video
    video_style: Optional[str] = None         # 简单拼接 | 丰富动感
    has_account_data: bool = True
    user_has_aigc_tools: bool = True
    user_preference: Optional[str] = None     # 用户偏好
    is_template_content: bool = False


class AccountChecker(Protocol):
    """账号绑定检查协议"""
    async def check_binding(self, user_id: str) -> bool: ...


class EnvironmentChecker(Protocol):
    """环境能力检查协议"""
    async def check_gpu(self) -> bool: ...
    async def check_cuda(self) -> bool: ...


class IntentRouter:
    """IntentRouter: 渲染引擎路由判定（Design 19）

    决策边界:
    - 用户指定优先 → 检查冲突 → 冲突时发事件但仍遵从用户
    - 冷启动（无账号数据）→ 默认 Remotion + confidence=0.6
    - 内容类型: text→none, image_text→remotion, video→按style判定
    - video_style: 简单拼接→remotion, 丰富动感→vimax(检查环境)
    - 默认: remotion
    """

    def __init__(
        self,
        registry: Optional[RenderEngineRegistry] = None,
        account_checker: Optional[AccountChecker] = None,
        env_checker: Optional[EnvironmentChecker] = None,
    ):
        self._registry = registry or RenderEngineRegistry()
        self._account_checker = account_checker
        self._env_checker = env_checker

    def route(self, intent: TopicIntent) -> RouteResult:
        """同步路由判定（Design 19 核心逻辑）

        Args:
            intent: 选题意图信息

        Returns:
            RouteResult 包含引擎选择、置信度、冲突标记等
        """
        # === 1. 用户指定优先 ===
        if intent.render_engine:
            conflict = self._check_engine_conflict(
                intent.render_engine, intent.video_style
            )
            if conflict:
                logger.warning(
                    "Engine conflict: user chose %s but style=%s (topic=%s)",
                    intent.render_engine, intent.video_style, intent.topic_id,
                )
            # 检查指定引擎是否可用
            if not self._registry.is_available(intent.render_engine):
                fallback = self._get_fallback(intent.render_engine)
                return RouteResult(
                    render_engine=fallback or "remotion",
                    confidence=0.5,
                    note=f"用户指定 {intent.render_engine} 不可用，降级到 {fallback or 'remotion'}",
                    fallback=fallback,
                    conflict=conflict,
                )
            return RouteResult(
                render_engine=intent.render_engine,
                confidence=1.0,
                note="用户指定优先",
                conflict=conflict,
            )

        # === 2. 无账号数据 → 冷启动默认 Remotion ===
        if not intent.has_account_data:
            # 用户偏好优先
            if intent.user_preference == "简单拼接":
                return RouteResult(
                    render_engine="remotion",
                    confidence=0.6,
                    note="冷启动：用户偏好优先",
                    fallback=None,
                )
            return RouteResult(
                render_engine="remotion",
                confidence=0.6,
                note="冷启待验证（置信度 0.6）",
                fallback="remotion",
            )

        # === 3. 内容类型判定 ===
        if intent.content_type == "text":
            return RouteResult(
                render_engine="none",
                confidence=1.0,
                note="纯文本内容，无需渲染",
            )
        elif intent.content_type == "image_text":
            return RouteResult(
                render_engine="remotion",
                confidence=0.9,
                note="图文内容，使用模板渲染",
            )

        # === 4. video_style 判定 ===
        if intent.content_type == "video":
            if intent.video_style == "简单拼接":
                return RouteResult(
                    render_engine="remotion",
                    confidence=0.9,
                    note="简单拼接风格，使用模板渲染",
                )
            elif intent.video_style == "丰富动感":
                # 检查 ViMax 是否可用
                if not self._registry.is_available("vimax"):
                    return RouteResult(
                        render_engine="remotion",
                        confidence=0.7,
                        note="ViMax 不可用，降级到 Remotion",
                        fallback="vimax",
                    )
                # 检查用户是否有 AIGC 工具（Design 19.2）
                if not intent.user_has_aigc_tools:
                    return RouteResult(
                        render_engine="vimax",
                        confidence=0.75,
                        note="用户无 AIGC 工具，ViMax 云端渲染",
                        render_mode="cloud",
                        warning="你的本地环境不支持 ViMax，将通过云端 API 渲染",
                        fallback="remotion",
                    )
                return RouteResult(
                    render_engine="vimax",
                    confidence=0.9,
                    note="丰富动感风格，使用扩散模型渲染",
                )
            elif intent.video_style is not None:
                # 其他已知风格：模板内容→Remotion，否则→ViMax
                if intent.is_template_content:
                    return RouteResult(
                        render_engine="remotion",
                        confidence=0.8,
                        note="模板内容，使用模板渲染",
                    )
                if self._registry.is_available("vimax"):
                    return RouteResult(
                        render_engine="vimax",
                        confidence=0.8,
                        note="非模板内容，使用扩散模型渲染",
                    )
                return RouteResult(
                    render_engine="remotion",
                    confidence=0.7,
                    note="ViMax 不可用，降级到 Remotion",
                    fallback="vimax",
                )

        # === 5. 默认 Remotion ===
        return RouteResult(
            render_engine="remotion",
            confidence=0.8,
            note="默认模板渲染",
        )

    async def route_async(self, intent: TopicIntent) -> RouteResult:
        """异步路由判定（支持账号绑定检查等异步操作）

        先做同步路由，再根据需要做异步补充检查。
        """
        result = self.route(intent)

        # 如果冷启动且需要检查账号绑定
        if not intent.has_account_data and self._account_checker and intent.topic_id:
            has_account = await self._account_checker.check_binding(intent.topic_id)
            if has_account:
                # 有账号数据，重新路由
                intent.has_account_data = True
                result = self.route(intent)

        # 如果选了 ViMax，检查环境能力（Design 19.2）
        if result.render_engine == "vimax" and self._env_checker:
            has_gpu = await self._env_checker.check_gpu()
            has_cuda = await self._env_checker.check_cuda()
            if not has_gpu or not has_cuda:
                result.render_mode = "cloud"
                result.warning = "你的本地环境不支持 ViMax，将通过云端 API 渲染（需支付API费用）"
                result.confidence -= 0.15

        return result

    def _check_engine_conflict(self, user_engine: str, video_style: Optional[str]) -> bool:
        """检查引擎冲突（Design 19）"""
        if video_style == "简单拼接" and user_engine == "vimax":
            return True
        elif video_style == "丰富动感" and user_engine == "remotion":
            return True
        return False

    def _get_fallback(self, engine: str) -> Optional[str]:
        """获取降级引擎"""
        fallbacks = {
            "vimax": "remotion",
            "remotion": None,  # Remotion 是最终降级目标
        }
        return fallbacks.get(engine)
