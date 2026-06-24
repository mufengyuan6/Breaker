"""InfoRenderer 子包 — Remotion 信息图视频渲染

使用 Remotion（React）渲染信息图类视频内容。
需 Node.js + Chrome 环境。
"""
from app.production.info_renderer.renderer import (
    RemotionRenderer, InfoGraphDataBuilder, RemotionOutput,
)

__all__ = ["RemotionRenderer", "InfoGraphDataBuilder", "RemotionOutput"]
