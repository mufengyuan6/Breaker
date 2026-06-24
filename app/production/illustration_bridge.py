"""illustration_bridge — 把 IllustrationEngine 接入 ImageTextProject 的 CONTENT 页面。

SOP 里 CONTENT 页原本是通用占位 prompt（"illustration for tip N of X"），
这里用观点配图引擎（小黑风格）按正文提炼认知锚点、生成更贴合的 visual_prompt。

fail-closed：导入/运行异常时保底回退到原 prompt，绝不影响主链路。
"""
from __future__ import annotations

import logging
from typing import Optional

from app.production.image_text_project import ImageTextProject, PageRole

logger = logging.getLogger(__name__)


def enrich_content_illustrations(
    project: ImageTextProject,
    enabled: bool = True,
    max_shots: int = 6,
) -> ImageTextProject:
    """为 CONTENT 页面用 IllustrationEngine 生成观点配图 prompt，覆盖通用占位 prompt。

    Args:
        project: 图文项目（含 outline）
        enabled: 总开关，False 时直接返回原 project
        max_shots: 最多配图数量（根据实际段落数自动收敛）

    Returns:
        原地修改后的 project（CONTENT 页 visual_prompt 被替换）
    """
    if not enabled:
        return project

    content_pages = [p for p in project.outline if p.role == PageRole.CONTENT]
    if not content_pages:
        return project

    # 把 CONTENT 页 body 拼成"文章"喂给引擎（顺序与 content_pages 一致）
    article = "\n\n".join(p.body for p in content_pages if p.body).strip()
    if not article:
        return project

    cover = next((p for p in project.outline if p.role == PageRole.COVER), None)
    title = cover.title if cover else (project.topic_id or "topic")

    try:
        from app.services.illustration_engine import IllustrationEngine
        engine = IllustrationEngine()
        shot_list = engine.analyze_article(article, title=title, max_shots=max_shots)
        engine.generate_prompts(shot_list)  # 填充每个 shot.visual_prompt
    except Exception as e:  # 语义层异常不得影响主链路
        logger.warning("IllustrationEngine enrich failed, keep original prompts: %s", e)
        return project

    # 按段落序号映射 shot → CONTENT 页（after_paragraph 是 1-based 段号）
    for shot in shot_list.shots:
        para_idx = shot.after_paragraph - 1
        if 0 <= para_idx < len(content_pages) and shot.visual_prompt:
            content_pages[para_idx].visual_prompt = shot.visual_prompt

    return project
