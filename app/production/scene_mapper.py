"""SceneMapper — Remotion ↔ ViMax SceneGraph 转换（Design 20.3）

职责：
1. remotion_to_vimax: 将 Remotion SceneGraph 转为 ViMax 专用结构
2. vimax_to_remotion: 将 ViMax SceneGraph 转为 Remotion 专用结构（预览模式）
3. generate_diffusion_prompt: 从 Remotion Scene 生成 diffusion prompt
"""
from __future__ import annotations

import logging
from typing import Optional

from app.production.scene_graph import Scene, SceneGraph, ViMaxSceneGraph

logger = logging.getLogger(__name__)

# Remotion 场景类型 → ViMax 场景语义映射
REMOTION_TO_VIMAX_TYPE = {
    "text_card": "text_overlay_dynamic",
    "image_stitch": "image_composite_dynamic",
    "motion_graphic": "motion_graphic_dynamic",
    "video": "video_clip_dynamic",
    "hook": "hook_dynamic",
    "cta": "cta_dynamic",
}

# ViMax 场景语义 → Remotion 场景类型映射（反向）
VIMAX_TO_REMOTION_TYPE = {v: k for k, v in REMOTION_TO_VIMAX_TYPE.items()}
# 补充：ViMax 可能返回的额外类型
VIMAX_TO_REMOTION_TYPE.update({
    "character_1_fight": "video",
    "background_cloud": "image_stitch",
    "landscape_pan": "image_stitch",
    "portrait_close": "video",
})


class SceneMapper:
    """Remotion ↔ ViMax SceneGraph 转换器（Design 20.3）"""

    @staticmethod
    def remotion_to_vimax(scene_graph: SceneGraph) -> ViMaxSceneGraph:
        """将 Remotion SceneGraph 转换为 ViMax 专用结构

        转换规则：
        - scene.subtype → ViMax 场景语义（带 _dynamic 后缀）
        - scene.content → diffusion prompt（通过 generate_diffusion_prompt）
        - 运镜参数直接复用
        """
        scene_sequence = []
        diffusion_prompts = []
        camera_params = []

        for scene in scene_graph.scenes:
            # 场景语义映射：先按 subtype 查，再按 type 查，最后兜底
            vimax_type = REMOTION_TO_VIMAX_TYPE.get(
                scene.subtype,
                REMOTION_TO_VIMAX_TYPE.get(scene.type, f"{scene.subtype}_dynamic")
            )
            scene_sequence.append(vimax_type)

            # 生成 diffusion prompt
            prompt = SceneMapper.generate_diffusion_prompt(scene, scene_graph.script)
            diffusion_prompts.append(prompt)

            # 运镜参数
            cam = scene.content.get("camera_params", {
                "zoom": "medium",
                "movement": "static",
                "speed": 1.0,
            })
            camera_params.append(cam)

        # 风格引导
        style_guidance = {}
        for scene in scene_graph.scenes:
            if "style_guidance" in scene.content:
                style_guidance = scene.content["style_guidance"]
                break

        if not style_guidance:
            style_guidance = {
                "lighting": "natural",
                "color_tone": "warm",
                "character_style": "realistic",
            }

        # 渲染设置
        total_duration = scene_graph.total_duration() or (scene_graph.scene_count * 3)
        render_settings = {
            "resolution": "1080x1920",
            "fps": 30,
            "duration": total_duration,
        }

        return ViMaxSceneGraph(
            topic_id=scene_graph.topic_id,
            script=scene_graph.script,
            scene_sequence=scene_sequence,
            diffusion_prompts=diffusion_prompts,
            camera_params=camera_params,
            style_guidance=style_guidance,
            render_settings=render_settings,
        )

    @staticmethod
    def vimax_to_remotion(vimax_graph: ViMaxSceneGraph) -> SceneGraph:
        """将 ViMax SceneGraph 转换为 Remotion 专用结构（用于预览模式）

        转换规则：
        - ViMax 场景语义 → Remotion 场景类型
        - 每个 ViMax 场景 → 5s Remotion Scene
        - diffusion prompt 保留在 content 中
        """
        scenes = []

        for i, seq in enumerate(vimax_graph.scene_sequence):
            # 类型映射
            scene_type = VIMAX_TO_REMOTION_TYPE.get(seq, "video")

            # 构建 content
            content = {
                "video_url": f"vimax_frame_{i}",
                "diffusion_prompt": vimax_graph.diffusion_prompts[i] if i < len(vimax_graph.diffusion_prompts) else "",
            }

            # 运镜参数
            if i < len(vimax_graph.camera_params):
                content["camera_zoom"] = vimax_graph.camera_params[i].get("zoom", "medium")

            scenes.append(Scene(
                position=i * 5,
                duration=5.0,
                type=scene_type,
                subtype=seq,
                content=content,
            ))

        return SceneGraph(
            topic_id=vimax_graph.topic_id,
            script=vimax_graph.script,
            scene_count=len(vimax_graph.scene_sequence),
            scenes=scenes,
        )

    @staticmethod
    def generate_diffusion_prompt(scene: Scene, script: str = "") -> str:
        """从 Remotion Scene 生成 diffusion prompt

        规则：
        - text_card → 文字描述 + 动效
        - image_stitch → 图片拼接描述
        - motion_graphic → 动效描述
        - video → 视频内容描述
        - 兜底 → subtype + script 片段
        """
        content_text = scene.content.get("text", "")
        animation = scene.content.get("animation", "fade_in")

        if scene.type == "text_card" and content_text:
            return f"Text overlay showing '{content_text[:50]}' with {animation} animation, clean background"

        if scene.type == "image_stitch":
            images = scene.content.get("images", [])
            return f"Composite of {len(images)} images stitched together, smooth transitions"

        if scene.type == "motion_graphic":
            return f"Motion graphic animation, {animation} effect, dynamic visual"

        if scene.type == "video":
            desc = content_text or script[:100] if script else "Dynamic video content"
            return f"Video scene: {desc}"

        # 兜底
        return f"Scene: {scene.subtype}, duration {scene.duration}s, {animation}"
