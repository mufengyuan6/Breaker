"""IllustrationEngine — 观点配图引擎（内化自 ian-xiaohei-illustrations）

核心能力：把文章里的观点、流程、情绪、隐喻画成"小黑"风格插图。
不是随便生成一张图，而是先消化正文→提炼认知锚点→出配图策略→逐张生成。

8 种构图模式：Workflow / 系统局部 / 前后对比 / 角色状态 / 概念隐喻 / 方法分层 / 地图路线 / 小漫画分镜

视觉 DNA：
  - 16:9 横版，纯白背景，黑色手绘线稿
  - 少量红/橙/蓝中文手写批注
  - 大量留白（主体占 40%-60%）
  - 小黑（黑色实心、白点眼、细腿）承担核心动作

与 ImageTextProject 对接：
  - PageRole.CONTENT 页面 → IllustrationEngine 生成观点配图
  - PageRole.COVER 页面 → 走 VisualToolbox 或通用 ImageGen
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)


# ============== 枚举定义 ==============

class CompositionType(str, Enum):
    """构图类型"""
    WORKFLOW = "workflow"           # 流程：输入→处理→输出
    SYSTEM_PARTIAL = "system_partial"  # 系统局部：3-5个核心模块
    BEFORE_AFTER = "before_after"   # 前后对比
    ROLE_STATE = "role_state"       # 角色状态
    CONCEPT_METAPHOR = "concept_metaphor"  # 概念隐喻
    METHOD_LAYERS = "method_layers"  # 方法分层
    MAP_ROUTE = "map_route"         # 地图路线
    COMIC_PANEL = "comic_panel"     # 小漫画分镜


class ColorRole(str, Enum):
    """颜色角色"""
    BLACK = "black"     # 主体线稿、角色、框线
    RED = "red"         # 重点批注、问题、情绪点
    ORANGE = "orange"   # 主流程、路径、箭头
    BLUE = "blue"       # 补充说明、系统状态


# ============== 数据结构 ==============

@dataclass
class ShotItem:
    """单张配图策略项"""
    shot_id: int
    after_paragraph: int = 0       # 放在第几段后
    theme: str = ""                # 图的主题
    core_idea: str = ""            # 核心意思
    composition: CompositionType = CompositionType.CONCEPT_METAPHOR
    xiaohei_action: str = ""       # 小黑在图里做什么
    suggested_elements: List[str] = field(default_factory=list)
    suggested_labels: List[str] = field(default_factory=list)
    visual_prompt: str = ""        # 最终生图 prompt


@dataclass
class ShotList:
    """配图策略（shot list）"""
    article_title: str = ""
    total_shots: int = 0
    shots: List[ShotItem] = field(default_factory=list)
    style_note: str = ""


@dataclass
class IllustrationResult:
    """单张配图生成结果"""
    shot_id: int
    image_url: Optional[str] = None
    image_path: Optional[str] = None
    status: str = "pending"        # pending | generating | ready | failed
    qa_passed: bool = False
    qa_issues: List[str] = field(default_factory=list)
    error: Optional[str] = None


# ============== 构图模式映射 ==============

COMPOSITION_DESCRIPTIONS: Dict[CompositionType, Dict[str, str]] = {
    CompositionType.WORKFLOW: {
        "suitable": "输入→处理→输出，内容生产，AI 工作流，自动化链路",
        "draw": "左侧输入，中间小黑或怪机器处理，右侧输出，橙色箭头表达主流向",
    },
    CompositionType.SYSTEM_PARTIAL: {
        "suitable": "信息来源、过滤器、数据库、渲染器、agent 系统局部",
        "draw": "只画 3-5 个核心模块，小黑参与其中一个关键动作",
    },
    CompositionType.BEFORE_AFTER: {
        "suitable": "混乱/有序，手动/自动，分散/收拢，焦虑/稳定",
        "draw": "左混乱，右稳定，中间橙色箭头。角色可以更夸张",
    },
    CompositionType.ROLE_STATE: {
        "suitable": "用户痛点、创作者状态、工具太多、信息焦虑、卡住到跑起来",
        "draw": "2-4 个小状态，每个状态一个短标注",
    },
    CompositionType.CONCEPT_METAPHOR: {
        "suitable": "内容工厂、信息仓库、脑内黑盒、工作流机器、自动日报",
        "draw": "一个大的怪物件或机器，少量输入，一个输出。要有记忆点",
    },
    CompositionType.METHOD_LAYERS: {
        "suitable": "方法论框架、系统层级、能力栈、内容系统分层",
        "draw": "一层层盒子，不要正式金字塔；小黑在旁边搬砖或搭建",
    },
    CompositionType.MAP_ROUTE: {
        "suitable": "从想法到上线、用户路径、内容承接路径、学习路线",
        "draw": "一条弯曲路径，少量节点，小黑牵线或走路",
    },
    CompositionType.COMIC_PANEL: {
        "suitable": "失败到成功、真实过程、吐槽、使用前后变化",
        "draw": "2-4 个小场景，每格只表达一个动作",
    },
}

# 可用物件池（用于原创隐喻生成）
OBJECT_POOL: List[str] = [
    "纸箱", "抽屉", "旧机器", "漏斗", "秤", "邮筒", "门",
    "井", "梯子", "水管", "线团", "闸门", "转盘", "黑盒",
    "打孔器", "压面机", "晾衣绳", "怪工位",
]

# 小黑动作池
XIAOHEI_ACTION_POOL: List[str] = [
    "拉", "扛", "塞", "捞", "压", "称", "缝", "剪",
    "拧", "守", "推", "接", "拆", "标记", "回收",
]


# ============== QA Checklist ==============

QA_MUST_PASS: List[Dict[str, str]] = [
    {"check": "is_16_9", "desc": "是 16:9 横版"},
    {"check": "white_bg", "desc": "背景是干净白底"},
    {"check": "has_xiaohei", "desc": "有小黑"},
    {"check": "xiaohei_core_action", "desc": "小黑承担核心动作，不只是装饰"},
    {"check": "fresh_metaphor", "desc": "没有复刻旧案例构图，生成了新隐喻"},
    {"check": "absurd_creative", "desc": "画面怪诞、有创意、有意思"},
    {"check": "sparse_clean", "desc": "简洁清爽，主体不超过画面约 60%"},
    {"check": "one_core", "desc": "一张图只讲一个核心结构"},
    {"check": "short_labels", "desc": "中文标注少、短、能读"},
    {"check": "color_restraint", "desc": "颜色克制：橙=主路径，红=重点，蓝=补充"},
]

QA_FAIL_SIGNALS: List[Dict[str, str]] = [
    {"signal": "title_in_corner", "desc": "左上角有标题"},
    {"signal": "cute_mascot", "desc": "小黑像吉祥物/可爱卡通"},
    {"signal": "ppt_look", "desc": "画面像 PPT/课程课件/正式流程图"},
    {"signal": "too_dense", "desc": "元素/箭头/节点太多"},
    {"signal": "long_text", "desc": "文字变成大段解释"},
    {"signal": "textured_bg", "desc": "背景有纸纹/阴影/渐变"},
    {"signal": "real_ui", "desc": "真实 UI 截图或科技感界面"},
    {"signal": "unreadable_chinese", "desc": "中文错字严重或标注不可读"},
    {"signal": "boring", "desc": "画面太死板，没有荒诞隐喻"},
]


# ============== 核心引擎 ==============

class IllustrationEngine:
    """观点配图引擎

    用法:
        engine = IllustrationEngine()
        # 1. 分析正文，出配图策略
        shot_list = engine.analyze_article(article_text, title="...")
        # 2. 为每张图生成 visual_prompt
        prompts = engine.generate_prompts(shot_list)
        # 3. 调用 ImageGen 生成图片
        # 4. QA 检查
    """

    def analyze_article(
        self,
        article_text: str,
        title: str = "",
        max_shots: int = 6,
    ) -> ShotList:
        """分析正文，提炼认知锚点，输出配图策略

        Args:
            article_text: 文章正文
            title: 文章标题
            max_shots: 最多配图数量（默认6，短文1-3，长文不超过9）

        Returns:
            ShotList: 配图策略
        """
        # 按段落拆分
        paragraphs = [p.strip() for p in article_text.split("\n\n") if p.strip()]
        n_paragraphs = len(paragraphs)

        # 根据文章长度调整配图数
        if n_paragraphs <= 3:
            actual_max = min(max_shots, 3)
        elif n_paragraphs <= 8:
            actual_max = min(max_shots, 5)
        else:
            actual_max = min(max_shots, 8)

        shot_list = ShotList(
            article_title=title,
            total_shots=0,
            style_note="纯白背景、黑色手绘线稿、少量红橙蓝批注、大量留白、小黑承担核心动作",
        )

        # 识别认知锚点段落
        anchor_indices = self._find_cognitive_anchors(paragraphs)

        # 为每个锚点创建 shot
        for i, para_idx in enumerate(anchor_indices[:actual_max]):
            if para_idx >= n_paragraphs:
                continue

            para = paragraphs[para_idx]
            comp_type = self._infer_composition(para)
            core_idea = self._extract_core_idea(para)
            xiaohei_action = self._suggest_xiaohei_action(comp_type)
            elements = self._suggest_elements(comp_type, core_idea)
            labels = self._suggest_labels(core_idea)

            shot = ShotItem(
                shot_id=i + 1,
                after_paragraph=para_idx + 1,
                theme=self._generate_theme(core_idea, comp_type),
                core_idea=core_idea,
                composition=comp_type,
                xiaohei_action=xiaohei_action,
                suggested_elements=elements,
                suggested_labels=labels,
            )
            shot_list.shots.append(shot)

        shot_list.total_shots = len(shot_list.shots)
        return shot_list

    def generate_prompt_for_shot(self, shot: ShotItem) -> str:
        """为单张配图生成 visual prompt

        Args:
            shot: 配图策略项

        Returns:
            str: 可直接传给 ImageGen 的 prompt
        """
        comp_desc = COMPOSITION_DESCRIPTIONS.get(shot.composition, {})
        draw_method = comp_desc.get("draw", "")

        labels_str = " / ".join(shot.suggested_labels[:5]) if shot.suggested_labels else "（无标注）"
        elements_str = " / ".join(shot.suggested_elements[:4]) if shot.suggested_elements else ""

        prompt = f"""Generate one standalone 16:9 horizontal Chinese article illustration.

Visual DNA:
Pure white background. Minimalist black hand-drawn line art. Slightly wobbly pen lines. Lots of empty white space. Sparse red/orange/blue handwritten Chinese annotations. Clean absurd product-sketch feeling. No gradients, no shadows, no paper texture, no complex background, no commercial vector style, no PPT infographic look, no cute mascot poster, no children's illustration, no realistic UI.

Recurring IP character required:
小黑, a small solid-black absurd creature with white dot eyes, tiny thin legs, blank serious expression, slightly uneven hand-drawn body shape. 小黑 must perform the core conceptual action, not decorate the scene. Make 小黑 serious, deadpan, and slightly bizarre, not cute.

Theme: {shot.theme}

Structure type: {shot.composition.value}

Core idea: {shot.core_idea}

Composition: {draw_method} {shot.xiaohei_action}

Suggested elements: {elements_str}

Chinese handwritten labels: {labels_str}

Color use:
Black for main line art and 小黑. Orange for main flow/path/arrows. Red only for key warnings/problems/results. Blue only for secondary notes or feedback/system state.

Constraints:
One image explains only one core structure. Keep the main subject around 40%-60% of the canvas. Preserve at least 35% blank white space. Use at most 5-8 short handwritten Chinese labels. Do not write a title in the top-left corner. Do not write the structure type on the image. Do not make it a formal diagram, course slide, or dense explainer. It should be clear but not instructional, interesting but not childish, strange but clean."""

        return prompt.strip()

    def generate_prompts(self, shot_list: ShotList) -> List[str]:
        """为所有 shot 生成 prompt 生成 visual prompt

        Args:
            shot_list: 配图策略

        Returns:
            List[str]: visual prompt 列表
        """
        prompts = []
        for shot in shot_list.shots:
            prompt = self.generate_prompt_for_shot(shot)
            shot.visual_prompt = prompt
            prompts.append(prompt)
        return prompts

    def qa_check(self, image_description: str, shot: ShotItem) -> IllustrationResult:
        """对生成结果做 QA 检查（基于图像描述/元数据）

        注意：真正的视觉 QA 需要多模态模型，这里做基于描述的规则检查。

        Args:
            image_description: 图像描述或元数据
            shot: 对应的配图策略

        Returns:
            IllustrationResult: 包含 QA 结果
        """
        result = IllustrationResult(shot_id=shot.shot_id)
        issues: List[str] = []

        # 基于描述的规则检查
        desc_lower = image_description.lower()

        fail_keywords = {
            "title_in_corner": ["流程图", "架构图", "常见坑", "路线图", "workflow", "system"],
            "cute_mascot": ["可爱", "萌", "卡通", "cute", "kawaii"],
            "ppt_look": ["ppt", "课件", "幻灯片", "slide"],
            "textured_bg": ["渐变", "阴影", "纸纹", "gradient", "shadow", "texture"],
        }

        for signal, keywords in fail_keywords.items():
            if any(kw in desc_lower for kw in keywords):
                issues.append(f"QA fail: {signal} - 检测到关键词")

        result.qa_issues = issues
        result.qa_passed = len(issues) == 0
        return result

    # ============== 内部方法 ==============

    def _find_cognitive_anchors(self, paragraphs: List[str]) -> List[int]:
        """识别认知锚点段落

        优先选择：核心判断、转折、对比、流程描述、痛点描述
        """
        anchor_indices: List[int] = []
        anchor_signals = [
            "但是", "然而", "关键是", "核心是", "本质是",
            "区别在于", "不同之处", "对比", "之前", "之后",
            "第一步", "第二步", "流程", "步骤",
            "痛点", "问题", "坑", "误区",
            "因此", "所以", "结论",
        ]

        for i, para in enumerate(paragraphs):
            # 段落包含锚点信号词
            if any(signal in para for signal in anchor_signals):
                anchor_indices.append(i)
                continue
            # 段落较长且包含结构化内容
            if len(para) > 50 and ("：" in para or ":" in para or "→" in para or "->" in para):
                anchor_indices.append(i)
                continue
            # 首段和末段通常是锚点
            if i == 0 or i == len(paragraphs) - 1:
                anchor_indices.append(i)

        # 去重并排序
        anchor_indices = sorted(set(anchor_indices))

        # 如果锚点太少，均匀补充
        if len(anchor_indices) < 3 and len(paragraphs) >= 3:
            step = max(1, len(paragraphs) // 4)
            for i in range(0, len(paragraphs), step):
                if i not in anchor_indices:
                    anchor_indices.append(i)
            anchor_indices = sorted(set(anchor_indices))

        return anchor_indices

    def _infer_composition(self, paragraph: str) -> CompositionType:
        """从段落内容推断最佳构图类型"""
        # 流程类
        if any(kw in paragraph for kw in ["流程", "步骤", "第一步", "→", "->", "输入", "输出"]):
            return CompositionType.WORKFLOW

        # 前后对比
        if any(kw in paragraph for kw in ["之前", "之后", "对比", "从……到", "以前", "现在"]):
            return CompositionType.BEFORE_AFTER

        # 角色状态
        if any(kw in paragraph for kw in ["痛点", "焦虑", "卡住", "状态", "困境"]):
            return CompositionType.ROLE_STATE

        # 方法分层
        if any(kw in paragraph for kw in ["层级", "分层", "框架", "栈", "体系", "架构"]):
            return CompositionType.METHOD_LAYERS

        # 地图路线
        if any(kw in paragraph for kw in ["路径", "路线", "从想法", "到上线", "旅程"]):
            return CompositionType.MAP_ROUTE

        # 小漫画
        if any(kw in paragraph for kw in ["失败", "成功", "吐槽", "真实过程"]):
            return CompositionType.COMIC_PANEL

        # 系统局部
        if any(kw in paragraph for kw in ["模块", "组件", "过滤器", "数据库", "渲染器"]):
            return CompositionType.SYSTEM_PARTIAL

        # 默认：概念隐喻
        return CompositionType.CONCEPT_METAPHOR

    def _extract_core_idea(self, paragraph: str) -> str:
        """从段落提取核心意思（取第一句或关键句）"""
        # 尝试取第一句
        sentences = [s.strip() for s in paragraph.replace("。", ".\n").split("\n") if s.strip()]
        if sentences:
            # 如果第一句太长，截断
            first = sentences[0].rstrip(".")
            if len(first) > 40:
                return first[:40] + "……"
            return first
        return paragraph[:40]

    def _suggest_xiaohei_action(self, comp_type: CompositionType) -> str:
        """根据构图类型建议小黑动作"""
        action_map = {
            CompositionType.WORKFLOW: "小黑在中间拉判断杆/操作机器",
            CompositionType.SYSTEM_PARTIAL: "小黑在其中一个模块里做关键动作",
            CompositionType.BEFORE_AFTER: "小黑从左边混乱状态走到右边稳定状态",
            CompositionType.ROLE_STATE: "小黑在不同状态间切换",
            CompositionType.CONCEPT_METAPHOR: "小黑在怪物件里做核心操作",
            CompositionType.METHOD_LAYERS: "小黑在旁边搬砖/搭建层级",
            CompositionType.MAP_ROUTE: "小黑沿路径走路/牵线",
            CompositionType.COMIC_PANEL: "小黑在每个分镜格做不同动作",
        }
        return action_map.get(comp_type, "小黑承担核心动作")

    def _suggest_elements(self, comp_type: CompositionType, core_idea: str) -> List[str]:
        """建议画面元素"""
        base = {
            CompositionType.WORKFLOW: ["输入框", "处理机器", "输出箭头"],
            CompositionType.SYSTEM_PARTIAL: ["模块框", "连接线"],
            CompositionType.BEFORE_AFTER: ["左侧混乱区", "右侧有序区", "中间箭头"],
            CompositionType.ROLE_STATE: ["状态框", "表情标注"],
            CompositionType.CONCEPT_METAPHOR: ["怪物件", "输入口", "输出口"],
            CompositionType.METHOD_LAYERS: ["层叠盒子", "标签"],
            CompositionType.MAP_ROUTE: ["弯曲路径", "节点", "终点旗"],
            CompositionType.COMIC_PANEL: ["分镜框", "动作线"],
        }
        return base.get(comp_type, ["核心物件"])

    def _suggest_labels(self, core_idea: str) -> List[str]:
        """建议中文标注词"""
        # 从核心意思中提取关键词
        labels: List[str] = []
        # 简单策略：按标点拆分，取短词
        parts = core_idea.replace("，", " ").replace("、", " ").split()
        for p in parts:
            p = p.strip()
            if 2 <= len(p) <= 6:
                labels.append(p)
            if len(labels) >= 5:
                break

        if not labels:
            labels = ["核心", "关键"]

        return labels

    def _generate_theme(self, core_idea: str, comp_type: CompositionType) -> str:
        """生成配图主题"""
        return f"{core_idea}（{comp_type.value}构图）"
