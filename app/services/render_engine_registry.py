"""RenderEngineRegistry — 渲染引擎注册表（Design 33.1）

管理 remotion/vimax 引擎元数据、支持的风格类型、健康状态。
IntentRouter 通过此注册表查询引擎能力，做路由判定。
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from enum import Enum
from typing import Optional

logger = logging.getLogger(__name__)


class EngineType(str, Enum):
    """引擎类型"""
    TEMPLATE = "template"       # Remotion: 模板渲染
    DIFFUSION = "diffusion"     # ViMax: 扩散模型渲染


@dataclass
class EngineInfo:
    """引擎元数据"""
    name: str
    version: str = "1.0.0"
    engine_type: EngineType = EngineType.TEMPLATE
    supported_styles: list[str] = field(default_factory=list)
    healthy: bool = True
    render_mode: str = "local"  # local | cloud

    def supports_style(self, style: str) -> bool:
        return style in self.supported_styles


class RenderEngineRegistry:
    """渲染引擎注册表（Design 33.1）

    职责:
    1. 注册/注销引擎
    2. 查询引擎能力（是否支持某风格）
    3. 健康状态管理（标记不可用→IntentRouter 自动降级）
    4. 列出所有可用引擎
    """

    def __init__(self):
        self._engines: dict[str, EngineInfo] = {}
        # 注册默认引擎（Design 33.1）
        self._register_defaults()

    def _register_defaults(self) -> None:
        """注册 Design 33.1 定义的默认引擎"""
        self.register(EngineInfo(
            name="remotion",
            version="1.0.0",
            engine_type=EngineType.TEMPLATE,
            supported_styles=["text_card", "image_stitch", "简单拼接"],
        ))
        self.register(EngineInfo(
            name="vimax",
            version="1.0.0",
            engine_type=EngineType.DIFFUSION,
            supported_styles=["rich_dynamic", "character_narrative", "丰富动感"],
        ))

    def register(self, engine: EngineInfo) -> None:
        """注册引擎"""
        self._engines[engine.name] = engine
        logger.info("Engine registered: %s (type=%s, styles=%s)",
                     engine.name, engine.engine_type.value, engine.supported_styles)

    def unregister(self, name: str) -> None:
        """注销引擎"""
        if name in self._engines:
            del self._engines[name]
            logger.info("Engine unregistered: %s", name)

    def get(self, name: str) -> Optional[EngineInfo]:
        """获取引擎信息"""
        return self._engines.get(name)

    def list_engines(self, healthy_only: bool = False) -> list[EngineInfo]:
        """列出所有引擎"""
        engines = list(self._engines.values())
        if healthy_only:
            engines = [e for e in engines if e.healthy]
        return engines

    def find_by_style(self, style: str) -> list[EngineInfo]:
        """查找支持指定风格的引擎"""
        return [e for e in self._engines.values()
                if e.supports_style(style) and e.healthy]

    def mark_unhealthy(self, name: str) -> None:
        """标记引擎不可用"""
        engine = self._engines.get(name)
        if engine:
            engine.healthy = False
            logger.warning("Engine marked unhealthy: %s", name)

    def mark_healthy(self, name: str) -> None:
        """标记引擎恢复可用"""
        engine = self._engines.get(name)
        if engine:
            engine.healthy = True
            logger.info("Engine marked healthy: %s", name)

    def is_available(self, name: str) -> bool:
        """检查引擎是否可用"""
        engine = self._engines.get(name)
        return engine is not None and engine.healthy
