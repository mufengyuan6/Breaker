"""DirectorAgent — 对话式视频编辑

职责：
1. 解析自然语言修改指令 → 结构化 EditTarget
2. 在 VideoProject 中定位修改范围
3. 调用局部重生成（只影响未确认片段）
4. 更新 Timeline

修改指令分类：
- REPLACE: "把第30-40秒换成海浪画面" → locate → regenerate → replace
- INSERT:  "在开头加3秒品牌Logo" → locate → insert → shift
- DELETE:  "删掉第2个场景" → locate → delete → compact
- ADJUST:  "把这段节奏加快" → locate → adjust parameters

参考：Medeo 核心设计 + JoyAI-Echo Slot-Paired Memory
"""

from __future__ import annotations

import re
import logging
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Callable, Dict, List, Optional, Tuple

from app.production.video_project import VideoProject, Clip, AudioSegment

logger = logging.getLogger(__name__)


# ============================================================================
# Data Models
# ============================================================================

class EditType(str, Enum):
    """修改指令类型"""
    REPLACE = "replace"
    INSERT = "insert"
    DELETE = "delete"
    ADJUST = "adjust"


@dataclass
class EditTarget:
    """定位到的修改目标"""
    edit_type: EditType
    scene_id: Optional[str] = None
    start_sec: Optional[float] = None
    end_sec: Optional[float] = None
    description: str = ""
    parameters: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "edit_type": self.edit_type.value,
            "scene_id": self.scene_id,
            "start_sec": self.start_sec,
            "end_sec": self.end_sec,
            "description": self.description,
            "parameters": self.parameters,
        }


@dataclass
class EditResult:
    """修改执行结果"""
    status: str  # replaced / inserted / deleted / adjusted / error
    scene_id: Optional[str] = None
    message: str = ""
    details: Dict[str, Any] = field(default_factory=dict)
    # 🆕 v6: undo 所需快照
    before_snapshot: Optional[Dict[str, Any]] = None
    edit_id: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return {
            "status": self.status,
            "scene_id": self.scene_id,
            "message": self.message,
            "details": self.details,
            "edit_id": self.edit_id,
        }


# ============================================================================
# DirectorAgent
# ============================================================================

class DirectorAgent:
    """Director Agent: 对话式视频编辑

    职责：
    1. 解析自然语言修改指令 → 结构化 EditTarget
    2. 在 VideoProject 中定位修改范围
    3. 调用局部重生成
    4. 更新 Timeline（只影响未确认片段）
    """

    def __init__(
        self,
        project: Optional[VideoProject] = None,
        llm_client: Any = None,
        video_generator: Optional[Callable] = None,
    ):
        """
        Args:
            project: 当前视频项目上下文
            llm_client: LLM 客户端，用于指令解析
            video_generator: 视频生成回调（scene_id, prompt, duration → Clip）
        """
        self.project = project
        self.llm = llm_client
        self.video_generator = video_generator
        self._edit_history: List[Dict[str, Any]] = []
        # 🆕 v6: 确认/拒绝队列 + 编辑计数器
        self._pending_edits: Dict[str, EditResult] = {}
        self._edit_counter: int = 0

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def locate_edit_target(self, instruction: str) -> EditTarget:
        """自然语言指令 → 结构化修改目标

        1. LLM 解析指令类型和范围
        2. 在 timeline 中定位
        3. 检查是否已确认（已确认片段不可修改）
        """
        if not self.project:
            raise ValueError("No VideoProject attached")

        # 1. 解析指令
        parsed = self._parse_instruction(instruction)

        # 2. 在 timeline 中定位
        target = self._locate_in_timeline(parsed)

        # 3. 检查是否已确认
        if target.scene_id and self.project.is_confirmed(target.scene_id):
            raise ValueError(
                f"Scene {target.scene_id} is confirmed and locked"
            )

        return target

    def execute_edit(self, target: EditTarget) -> EditResult:
        """执行修改（同步版本）"""
        if not self.project:
            return EditResult(status="error", message="No VideoProject attached")

        try:
            if target.edit_type == EditType.REPLACE:
                result = self._replace_scene(target)
            elif target.edit_type == EditType.INSERT:
                result = self._insert_scene(target)
            elif target.edit_type == EditType.DELETE:
                result = self._delete_scene(target)
            elif target.edit_type == EditType.ADJUST:
                result = self._adjust_scene(target)
            else:
                return EditResult(status="error", message=f"Unknown edit type: {target.edit_type}")

            # 记录编辑历史（含 before_snapshot 用于 undo）
            edit_id = f"edit_{self._edit_counter}"
            self._edit_counter += 1
            result.edit_id = edit_id
            result.before_snapshot = self._snapshot_clip(target.scene_id) if target.scene_id else None

            self._edit_history.append({
                "edit_id": edit_id,
                "edit_type": target.edit_type.value,
                "scene_id": result.scene_id or target.scene_id,
                "description": target.description,
                "result_status": result.status,
            })

            # 加入待确认队列
            self._pending_edits[edit_id] = result

            return result
        except Exception as e:
            logger.error("DirectorAgent execute_edit failed: %s", e)
            return EditResult(status="error", message=str(e))

    def get_edit_history(self) -> List[Dict[str, Any]]:
        """获取编辑历史"""
        return list(self._edit_history)

    def set_project(self, project: VideoProject) -> None:
        """切换项目上下文"""
        self.project = project

    # ------------------------------------------------------------------
    # v6: 可编辑工作流增强
    # ------------------------------------------------------------------

    def undo(self, edit_id: Optional[str] = None) -> EditResult:
        """撤销最近一次编辑

        Args:
            edit_id: 指定撤销的操作 ID，None = 撤销最近一次

        Returns:
            撤销结果
        """
        if not self._edit_history:
            return EditResult(status="error", message="No edit history to undo")

        # 确定要撤销的 edit
        if edit_id:
            target = next(
                (h for h in self._edit_history if h.get("edit_id") == edit_id),
                None,
            )
            if not target:
                return EditResult(status="error", message=f"Edit {edit_id} not found")
        else:
            target = self._edit_history[-1]

        scene_id = target.get("scene_id")
        edit_type = target.get("edit_type")

        if edit_type == "replace":
            # 从 pending_edits 取 before_snapshot 恢复
            pending = self._pending_edits.get(target.get("edit_id", ""))
            if pending and pending.before_snapshot:
                self._restore_clip(scene_id, pending.before_snapshot)
                return EditResult(
                    status="undone",
                    scene_id=scene_id,
                    message=f"Undid replace of {scene_id}",
                )

        elif edit_type == "insert":
            # 删除插入的片段
            if scene_id and self.project:
                for track in self.project.timeline.tracks:
                    track.delete_clip(scene_id)
                return EditResult(
                    status="undone",
                    scene_id=scene_id,
                    message=f"Undid insert of {scene_id}",
                )

        elif edit_type == "delete":
            # 无法撤销删除（需要重新生成）
            return EditResult(
                status="error",
                message=f"Cannot undo delete of {scene_id}—requires regeneration",
            )

        elif edit_type == "adjust":
            pending = self._pending_edits.get(target.get("edit_id", ""))
            if pending and pending.before_snapshot:
                self._restore_clip(scene_id, pending.before_snapshot)
                return EditResult(
                    status="undone",
                    scene_id=scene_id,
                    message=f"Undid adjust of {scene_id}",
                )

        return EditResult(status="error", message=f"Cannot undo {edit_type}")

    def diff_preview(self, edit_id: str) -> Dict[str, Any]:
        """对比预览：修改前 vs 修改后

        Args:
            edit_id: 编辑操作 ID

        Returns:
            {before: {...}, after: {...}, diff: {...}}
        """
        pending = self._pending_edits.get(edit_id)
        if not pending:
            return {"error": f"Edit {edit_id} not found"}

        before = pending.before_snapshot or {}
        after = self._snapshot_clip(pending.scene_id) if pending.scene_id else {}

        return {
            "edit_id": edit_id,
            "status": pending.status,
            "scene_id": pending.scene_id,
            "before": before,
            "after": after,
            "diff": self._compute_diff(before, after, pending.status),
        }

    def confirm(self, edit_id: str) -> Dict[str, Any]:
        """确认编辑生效"""
        if edit_id not in self._pending_edits:
            return {"status": "error", "message": f"Edit {edit_id} not found or already handled"}

        result = self._pending_edits.pop(edit_id)
        # 标记历史为 confirmed
        for h in self._edit_history:
            if h.get("edit_id") == edit_id:
                h["confirmed"] = True
                break

        return {"status": "confirmed", "edit_id": edit_id, "scene_id": result.scene_id}

    def reject(self, edit_id: str) -> Dict[str, Any]:
        """拒绝编辑 → 自动 undo"""
        if edit_id not in self._pending_edits:
            return {"status": "error", "message": f"Edit {edit_id} not found or already handled"}

        undo_result = self.undo(edit_id)
        self._pending_edits.pop(edit_id, None)

        return {
            "status": "rejected",
            "edit_id": edit_id,
            "undo_result": undo_result.to_dict(),
        }

    def pending_count(self) -> int:
        """待确认编辑数"""
        return len(self._pending_edits)

    # ------------------------------------------------------------------
    # Snapshot helpers
    # ------------------------------------------------------------------

    def _snapshot_clip(self, scene_id: str) -> Dict[str, Any]:
        """保存 clip 快照（用于 undo）"""
        clip = self._find_clip(scene_id)
        if not clip:
            return {}
        return {
            "scene_id": clip.scene_id,
            "start_sec": clip.start_sec,
            "end_sec": clip.end_sec,
            "duration_sec": clip.duration_sec,
        }

    def _restore_clip(self, scene_id: str, snapshot: Dict[str, Any]) -> None:
        """从快照恢复 clip"""
        if not self.project or not snapshot:
            return
        restored = Clip(
            scene_id=snapshot["scene_id"],
            start_sec=snapshot.get("start_sec", 0.0),
            end_sec=snapshot.get("end_sec", 5.0),
        )
        for track in self.project.timeline.tracks:
            track.replace_clip(scene_id, restored)

    @staticmethod
    def _compute_diff(
        before: Dict[str, Any],
        after: Dict[str, Any],
        edit_type: str,
    ) -> Dict[str, Any]:
        """计算 before/after 差异"""
        diff: Dict[str, Any] = {"changed_fields": []}
        for key in set(before.keys()) | set(after.keys()):
            if before.get(key) != after.get(key):
                diff["changed_fields"].append(key)
                diff[key] = {"before": before.get(key), "after": after.get(key)}
        diff["edit_type"] = edit_type
        return diff

    # ------------------------------------------------------------------
    # Instruction Parsing
    # ------------------------------------------------------------------

    def _parse_instruction(self, instruction: str) -> Dict[str, Any]:
        """解析用户指令

        优先使用 LLM，无 LLM 时用规则解析。
        """
        if self.llm and hasattr(self.llm, "invoke"):
            try:
                return self._llm_parse_instruction(instruction)
            except Exception as e:
                logger.warning("LLM instruction parse failed, falling back to rule-based: %s", e)
                pass

        return self._rule_based_parse(instruction)

    def _llm_parse_instruction(self, instruction: str) -> Dict[str, Any]:
        """LLM 解析指令"""
        prompt = (
            f'解析以下视频编辑指令，提取关键信息：\n'
            f'指令："{instruction}"\n\n'
            f'输出格式：\n'
            f'{{\n'
            f'    "edit_type": "replace|insert|delete|adjust",\n'
            f'    "time_reference": "时间描述",\n'
            f'    "target_description": "要修改的内容描述",\n'
            f'    "new_content": "替换后的内容"\n'
            f'}}'
        )
        result = self.llm.invoke(prompt, response_model=dict)
        return result if isinstance(result, dict) else {}

    def _rule_based_parse(self, instruction: str) -> Dict[str, Any]:
        """规则解析（无 LLM 时的 fallback）"""
        lower = instruction.lower()

        # 判断 edit_type（adjust 优先于 insert，因为"加快"含"加"）
        if any(kw in lower for kw in ("加快", "调", "adjust", "变慢", "加速", "节奏")):
            edit_type = "adjust"
        elif any(kw in lower for kw in ("换成", "替换", "replace")):
            edit_type = "replace"
        elif any(kw in lower for kw in ("删", "delete", "去掉", "移除")):
            edit_type = "delete"
        elif any(kw in lower for kw in ("加", "插入", "insert", "添加")):
            edit_type = "insert"
        else:
            edit_type = "replace"  # 默认替换

        # 提取时间引用
        time_ref = self._extract_time_reference(instruction)

        # 提取描述
        description = instruction

        # 提取新内容（替换指令）
        new_content = ""
        for sep in ("换成", "替换为", "→", "->"):
            if sep in instruction:
                new_content = instruction.split(sep)[-1].strip()
                break

        return {
            "edit_type": edit_type,
            "time_reference": time_ref,
            "target_description": description,
            "new_content": new_content,
        }

    def _extract_time_reference(self, instruction: str) -> str:
        """从指令中提取时间引用文本"""
        # 匹配 "第X-Y秒" 或 "X-Y秒" 或 "第X秒"
        match = re.search(r"第?\d+(?:\.\d+)?(?:\s*[-–]\s*\d+(?:\.\d+)?)?\s*秒", instruction)
        if match:
            return match.group(0)

        # 匹配 "开头" / "结尾" / "中间"
        for keyword in ("开头", "结尾", "中间", "最后", "开始"):
            if keyword in instruction:
                return keyword

        return ""

    # ------------------------------------------------------------------
    # Timeline Location
    # ------------------------------------------------------------------

    def _locate_in_timeline(self, parsed: Dict[str, Any]) -> EditTarget:
        """在 timeline 中定位具体片段"""
        time_ref = parsed.get("time_reference", "")
        edit_type = EditType(parsed.get("edit_type", "replace"))

        # 解析时间描述 → 秒数
        start_sec, end_sec = self._parse_time_reference(time_ref)

        # 找到对应的 scene
        scene_id = None
        if start_sec is not None and self.project:
            scene_id = self._find_scene_by_time(start_sec, end_sec)

        return EditTarget(
            edit_type=edit_type,
            scene_id=scene_id,
            start_sec=start_sec,
            end_sec=end_sec,
            description=parsed.get("target_description", ""),
            parameters={"new_content": parsed.get("new_content", "")},
        )

    def _parse_time_reference(self, time_ref: str) -> Tuple[Optional[float], Optional[float]]:
        """解析时间描述（如'第30-40秒' → 30.0, 40.0）"""
        if not time_ref:
            return None, None

        # 匹配 "第X-Y秒" 或 "X-Y秒" 或 "X秒"
        pattern = r"第?(\d+(?:\.\d+)?)(?:\s*[-–]\s*(\d+(?:\.\d+)?))?\s*秒"
        match = re.search(pattern, time_ref)

        if match:
            start = float(match.group(1))
            end = float(match.group(2)) if match.group(2) else start + 1.0
            return start, end

        # 语义时间
        if time_ref in ("开头", "开始"):
            return 0.0, 0.0
        if time_ref in ("结尾", "最后"):
            total = self.project.timeline.duration_sec if self.project else 60.0
            return total - 5.0, total
        if time_ref == "中间":
            total = self.project.timeline.duration_sec if self.project else 60.0
            mid = total / 2
            return mid - 2.5, mid + 2.5

        return None, None

    def _find_scene_by_time(self, start_sec: float, end_sec: float) -> Optional[str]:
        """根据时间范围找到对应的 scene_id"""
        if not self.project:
            return None

        for track in self.project.timeline.tracks:
            for clip in track.clips:
                if clip.start_sec <= start_sec < clip.end_sec:
                    return clip.scene_id
                if clip.start_sec < end_sec and clip.end_sec > start_sec:
                    return clip.scene_id

        return None

    # ------------------------------------------------------------------
    # Edit Operations
    # ------------------------------------------------------------------

    def _replace_scene(self, target: EditTarget) -> EditResult:
        """替换场景：局部重生成"""
        if not target.scene_id:
            return EditResult(status="error", message="No scene_id for replace")

        # 获取原 clip 的时长
        original_clip = self._find_clip(target.scene_id)
        if not original_clip:
            return EditResult(status="error", message=f"Scene {target.scene_id} not found")

        duration = original_clip.duration_sec
        new_content = target.parameters.get("new_content", "")

        # 局部重生成
        new_clip = self._regenerate_clip(
            scene_id=target.scene_id,
            visual_prompt=new_content,
            duration_sec=duration,
        )

        # 更新 timeline
        if new_clip and self.project:
            self.project.timeline.tracks[0].replace_clip(target.scene_id, new_clip)

        return EditResult(
            status="replaced",
            scene_id=target.scene_id,
            message=f"Replaced scene {target.scene_id}",
            details={"new_content": new_content, "duration": duration},
        )

    def _insert_scene(self, target: EditTarget) -> EditResult:
        """插入新场景"""
        start = target.start_sec or 0.0
        new_content = target.parameters.get("new_content", target.description)
        duration = 3.0  # 默认插入3秒

        new_clip = Clip(
            scene_id=f"inserted_{len(self._edit_history)}",
            start_sec=start,
            end_sec=start + duration,
        )

        if self.project and self.project.timeline.tracks:
            self.project.timeline.tracks[0].insert_clip(start, new_clip)

        return EditResult(
            status="inserted",
            scene_id=new_clip.scene_id,
            message=f"Inserted scene at {start}s",
            details={"duration": duration, "content": new_content},
        )

    def _delete_scene(self, target: EditTarget) -> EditResult:
        """删除场景"""
        if not target.scene_id:
            return EditResult(status="error", message="No scene_id for delete")

        if self.project and self.project.timeline.tracks:
            self.project.timeline.tracks[0].delete_clip(target.scene_id)

        return EditResult(
            status="deleted",
            scene_id=target.scene_id,
            message=f"Deleted scene {target.scene_id}",
        )

    def _adjust_scene(self, target: EditTarget) -> EditResult:
        """调整场景参数（时长、节奏等）"""
        if not target.scene_id:
            return EditResult(status="error", message="No scene_id for adjust")

        clip = self._find_clip(target.scene_id)
        if not clip:
            return EditResult(status="error", message=f"Scene {target.scene_id} not found")

        adjustments = {}
        if "speed" in target.parameters:
            speed = target.parameters["speed"]
            old_duration = clip.duration_sec
            new_duration = old_duration / speed
            new_clip = Clip(
                scene_id=clip.scene_id,
                start_sec=clip.start_sec,
                end_sec=clip.start_sec + new_duration,
            )
            if self.project and self.project.timeline.tracks:
                self.project.timeline.tracks[0].replace_clip(target.scene_id, new_clip)
            adjustments["speed"] = speed
            adjustments["old_duration"] = old_duration
            adjustments["new_duration"] = new_duration

        return EditResult(
            status="adjusted",
            scene_id=target.scene_id,
            message=f"Adjusted scene {target.scene_id}",
            details=adjustments,
        )

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    def _find_clip(self, scene_id: str) -> Optional[Clip]:
        """在 timeline 中查找 clip"""
        if not self.project:
            return None
        for track in self.project.timeline.tracks:
            for clip in track.clips:
                if clip.scene_id == scene_id:
                    return clip
        return None

    def _regenerate_clip(
        self,
        scene_id: str,
        visual_prompt: str,
        duration_sec: float,
    ) -> Optional[Clip]:
        """局部重生成单个 clip"""
        if self.video_generator:
            try:
                result = self.video_generator(
                    scene_id=scene_id,
                    prompt=visual_prompt,
                    duration_sec=duration_sec,
                )
                if isinstance(result, Clip):
                    return result
            except Exception as e:
                logger.error("Regenerate clip failed: %s", e)

        # Fallback: 创建新 clip（保持时长）
        original = self._find_clip(scene_id)
        if original:
            return Clip(
                scene_id=scene_id,
                start_sec=original.start_sec,
                end_sec=original.end_sec,
            )

        return Clip(scene_id=scene_id, start_sec=0.0, end_sec=duration_sec)
