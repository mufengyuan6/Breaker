"""cover_bridge — 把 VisualToolbox 接入 ImageTextProject 的 COVER 页面。

SOP 里 COVER 页原本是通用占位 prompt（"3:4 social cover about X"），
这里用 VisualToolbox.generate_cover_prompt 生成更精细、按平台尺寸定制的封面 prompt。

fail-closed：导入/运行异常时保底回退到原 prompt，绝不影响主链路。
"""
from __future__ import annotations

import logging
from typing import Optional

from app.production.image_text_project import ImageTextProject, PageRole
from app.services.visual_toolbox import (
    VisualToolbox, VisualType, PlatformSize, VisualSpec,
)

logger = logging.getLogger(__name__)


def _resolve_platform_size(platform: str, aspect_ratio: str) -> PlatformSize:
    """按 platform + aspect_ratio 选封面尺寸"""
    plat = (platform or "").lower()
    if plat in ("douyin", "抖音"):
        return PlatformSize.DOUYIN_9_16
    if plat in ("xiaohongshu", "小红书"):
        return PlatformSize.XHS_1_1 if aspect_ratio == "1:1" else PlatformSize.XHS_3_4
    if plat in ("wechat", "公众号", "weixin"):
        return PlatformSize.WECHAT_1_1 if aspect_ratio == "1:1" else PlatformSize.WECHAT_21_9
    return PlatformSize.GENERIC_16_9


def enrich_cover_prompt(
    project: ImageTextProject,
    enabled: bool = True,
    style: str = "editorial",
) -> ImageTextProject:
    """用 VisualToolbox 为 COVER 页生成封面 prompt（按平台尺寸定制）。"""
    if not enabled:
        return project

    cover = next((p for p in project.outline if p.role == PageRole.COVER), None)
    if cover is None:
        return project

    try:
        toolbox = VisualToolbox()
        spec = VisualSpec(
            visual_type=VisualType.COVER,
            platform_size=_resolve_platform_size(project.platform, project.aspect_ratio),
            title=cover.title or cover.text_on_image or "",
            subtitle=cover.body or "",
            style=style,
        )
        prompt = toolbox.generate_cover_prompt(spec)
    except Exception as e:  # 异常不得影响主链路
        logger.warning("VisualToolbox cover enrich failed, keep original: %s", e)
        return project

    if prompt:
        cover.visual_prompt = prompt
    return project
