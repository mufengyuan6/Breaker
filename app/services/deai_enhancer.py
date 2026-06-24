"""DeaiEnhancer — 语义级去AI味增强器（内化自 Humanizer-zh）

与 Harness L3 硬规则双轨：
- L3 五条硬规则：关键词快速拦截（零成本）
- DeaiEnhancer：语义深度检测 + 自动改写（有 LLM 调用成本，仅在硬规则通过后触发）

24 条检测模式（源自 Wikipedia:Signs of AI writing + Humanizer-zh 中文适配）：
  内容模式(1-6): 过度强调意义/宣传语言/肤浅分析/模糊归因/提纲式展望/空洞表达
  语言模式(7-12): AI词汇/系动词回避/否定排比/三段式/同义循环/虚假范围
  风格模式(13-18): 破折号过度/粗体过度/内联标题/标题大写/emoji/弯引号
  交流模式(19-21): 协作痕迹/截止免责/谄媚语气
  填充模式(22-24): 填充短语/过度限定/通用积极结论

质量评分 5 维度（总分 50）：
  直接性/节奏/信任度/真实性/精炼度
  45+ 优秀 | 35-44 良好 | <35 需重修
"""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)


# ============== 24 条检测模式定义 ==============

class PatternCategory(str, Enum):
    CONTENT = "content"
    LANGUAGE = "language"
    STYLE = "style"
    COMMUNICATION = "communication"
    FILLER = "filler"


@dataclass
class DetectionPattern:
    """单条 AI 写作痕迹检测模式"""
    id: int
    name: str
    name_zh: str
    category: PatternCategory
    keywords: List[str]               # 关键词/短语列表
    regex: Optional[str] = None       # 可选正则（更灵活的匹配）
    severity: str = "medium"          # low / medium / high
    description: str = ""
    rewrite_hint: str = ""            # 改写提示


# ============== 模式库 ==============

PATTERNS: List[DetectionPattern] = [
    # --- 内容模式 (1-6) ---
    DetectionPattern(
        id=1, name="exaggerated_significance", name_zh="过度强调意义",
        category=PatternCategory.CONTENT,
        keywords=[
            "标志着", "见证了", "是……的体现", "是……的证明", "是……的提醒",
            "极其重要的", "至关重要的", "核心的", "关键性的作用",
            "凸显了其重要性", "彰显了其意义", "反映了更广泛的",
            "象征着其持续的", "永恒的", "持久的",
            "为……做出贡献", "为……奠定基础", "塑造着",
            "代表着一个转变", "关键转折点", "不断演变的格局",
            "不可磨灭的印记", "深深植根于",
        ],
        regex=r"(标志着|见证了|是.{1,6}的(体现|证明|提醒)|至关重要的|不断演变的格局|不可磨灭的印记)",
        severity="high",
        description="LLM 通过添加关于任意方面如何代表或促进更广泛主题的陈述来夸大重要性",
        rewrite_hint="删除象征性陈述，直接陈述事实",
    ),
    DetectionPattern(
        id=2, name="promotional_language", name_zh="宣传式语言",
        category=PatternCategory.CONTENT,
        keywords=[
            "充满活力的", "丰富的文化遗产", "深刻的", "增强其",
            "展示", "体现", "致力于", "自然之美",
            "坐落于", "位于……的中心", "开创性的",
            "著名的", "令人叹为观止的", "必游之地", "迷人的",
        ],
        regex=r"(坐落于|令人叹为观止|充满活力的|丰富的文化|致力于|开创性的)",
        severity="high",
        description="LLM 倾向使用夸张的宣传性语言，尤其是对'文化遗产'话题",
        rewrite_hint="用具体事实替代宣传性描述",
    ),
    DetectionPattern(
        id=3, name="shallow_analysis", name_zh="肤浅分析(-ing式)",
        category=PatternCategory.CONTENT,
        keywords=[
            "突出……的重要性", "确保……", "反映……", "象征……",
            "为……做出贡献", "培养……", "促进……", "涵盖……", "展示……",
        ],
        regex=r"(突出.{1,8}的重要性|确保.{2,10}|反映了?……|象征着?……)",
        severity="medium",
        description="AI 在句子末尾添加现在分词短语来增加虚假深度",
        rewrite_hint="删除分词短语，让句子在主句自然结束",
    ),
    DetectionPattern(
        id=4, name="vague_attribution", name_zh="模糊归因",
        category=PatternCategory.CONTENT,
        keywords=[
            "行业报告显示", "观察者指出", "专家认为",
            "一些批评者认为", "多个来源", "多个出版物",
        ],
        regex=r"(行业报告显示|观察者指出|专家认为|一些批评者认为|多个(来源|出版物))",
        severity="high",
        description="AI 将观点归因于模糊的权威而不提供具体来源",
        rewrite_hint="提供具体来源，或删除模糊归因直接陈述",
    ),
    DetectionPattern(
        id=5, name="formulaic_challenges", name_zh="提纲式展望",
        category=PatternCategory.CONTENT,
        keywords=[
            "尽管其", "面临若干挑战", "尽管存在这些挑战",
            "挑战与遗产", "未来展望",
        ],
        regex=r"(尽管.{2,6}(面临|存在).{2,8}挑战|挑战与遗产|未来展望)",
        severity="medium",
        description="LLM 生成的文章包含公式化的'挑战'部分",
        rewrite_hint="用具体事实替代公式化转折",
    ),
    DetectionPattern(
        id=6, name="hollow_expressions", name_zh="空洞表达",
        category=PatternCategory.CONTENT,
        keywords=[
            "非常重要的", "我们需要", "值得注意的是",
            "不言而喻", "毋庸置疑", "众所周知",
        ],
        regex=r"(非常重要的|我们需要|值得注意的是|不言而喻|毋庸置疑|众所周知)",
        severity="medium",
        description="空洞的强调性短语，不增加信息量",
        rewrite_hint="直接删除，或替换为具体事实",
    ),

    # --- 语言模式 (7-12) ---
    DetectionPattern(
        id=7, name="ai_vocabulary", name_zh="AI高频词汇",
        category=PatternCategory.LANGUAGE,
        keywords=[
            "此外", "至关重要", "深入探讨", "强调",
            "持久的", "增强", "培养", "获得",
            "突出", "相互作用", "复杂", "复杂性",
            "格局", "关键性的", "展示", "织锦",
            "证明", "宝贵的", "充满活力的",
        ],
        regex=r"(此外[，,]|至关重要|深入探讨|充满活力的|不断演变的格局)",
        severity="medium",
        description="这些词在 2023 年后的 AI 生成文本中出现频率显著偏高",
        rewrite_hint="用更日常的替代词，或直接删除连接词",
    ),
    DetectionPattern(
        id=8, name="copula_avoidance", name_zh="系动词回避",
        category=PatternCategory.LANGUAGE,
        keywords=[
            "作为", "代表", "标志着", "充当",
        ],
        regex=r"(作为.{1,8}的(展览|空间|平台|中心)|充当.{1,6}的)",
        severity="low",
        description="LLM 用复杂结构替代简单的'是/有'",
        rewrite_hint="用'是'或'有'替代复杂结构",
    ),
    DetectionPattern(
        id=9, name="negative_parallelism", name_zh="否定式排比",
        category=PatternCategory.LANGUAGE,
        keywords=[],
        regex=r"(不仅.{2,15}[，,]而且|这不仅仅.{2,10}[，,]而是|不只是.{2,10}更是)",
        severity="medium",
        description="'不仅……而且……'或'这不仅仅是……而是……'等结构被过度使用",
        rewrite_hint="合并为一句直接陈述，或改为两项列举",
    ),
    DetectionPattern(
        id=10, name="rule_of_three", name_zh="三段式法则",
        category=PatternCategory.LANGUAGE,
        keywords=[],
        regex=r"([，,].{2,8}[、，,].{2,8}和.{2,8}[。.])",
        severity="medium",
        description="LLM 强行将想法分成三组以显得全面",
        rewrite_hint="改为两项或四项，打破三的节奏",
    ),
    DetectionPattern(
        id=11, name="synonym_cycling", name_zh="同义循环",
        category=PatternCategory.LANGUAGE,
        keywords=[],
        regex=None,  # 需要上下文分析，无法用简单正则
        severity="low",
        description="AI 因重复惩罚导致过度使用同义词替换同一概念",
        rewrite_hint="统一用一个词，不要刻意换说法",
    ),
    DetectionPattern(
        id=12, name="false_range", name_zh="虚假范围",
        category=PatternCategory.LANGUAGE,
        keywords=[],
        regex=r"(从.{2,10}到.{2,10}的(旅程|探索|演变|历程))",
        severity="low",
        description="'从 X 到 Y'结构中 X 和 Y 不在有意义的尺度上",
        rewrite_hint="直接列举内容，不用'从……到……'框架",
    ),

    # --- 风格模式 (13-18) ---
    DetectionPattern(
        id=13, name="dash_overuse", name_zh="破折号过度",
        category=PatternCategory.STYLE,
        keywords=[],
        regex=r"(——.{1,30}——)",  # 双破折号嵌套
        severity="low",
        description="LLM 使用破折号比人类更频繁",
        rewrite_hint="用逗号或句号替代破折号",
    ),
    DetectionPattern(
        id=14, name="bold_overuse", name_zh="粗体过度",
        category=PatternCategory.STYLE,
        keywords=[],
        regex=r"(\*\*.{1,20}\*\*[：:])",  # **粗体**：模式
        severity="low",
        description="AI 机械地用粗体强调短语后接冒号",
        rewrite_hint="删除粗体标记，融入正文",
    ),
    DetectionPattern(
        id=15, name="inline_heading_list", name_zh="内联标题列表",
        category=PatternCategory.STYLE,
        keywords=[],
        regex=r"(- \*\*.{1,10}\*\*[：:])",  # - **标题**：模式
        severity="medium",
        description="AI 输出列表以粗体标题+冒号开头",
        rewrite_hint="改为连贯段落或简单列表",
    ),
    DetectionPattern(
        id=16, name="title_case", name_zh="标题大写",
        category=PatternCategory.STYLE,
        keywords=[],
        regex=None,  # 中文不适用
        severity="low",
        description="中文标题通常不涉及大小写问题，此模式在中文中不太适用",
        rewrite_hint="中文场景可跳过",
    ),
    DetectionPattern(
        id=17, name="emoji_decoration", name_zh="emoji装饰",
        category=PatternCategory.STYLE,
        keywords=[],
        regex=r"([\U0001F680-\U0001F6FF\U0001F4A1\U0001F4AA\U0001F525\U0001F308\U0001F4E6\U0001F680]\s*\*\*)",  # emoji + 粗体
        severity="medium",
        description="AI 用 emoji 装饰标题或项目符号",
        rewrite_hint="删除 emoji，用文字表达",
    ),
    DetectionPattern(
        id=18, name="curly_quotes", name_zh="弯引号",
        category=PatternCategory.STYLE,
        keywords=[],
        regex=r'(["\u201c\u201d])',  # 英文弯引号
        severity="low",
        description="ChatGPT 使用弯引号而非中文引号",
        rewrite_hint="替换为中文引号「」或\"\"",
    ),

    # --- 交流模式 (19-21) ---
    DetectionPattern(
        id=19, name="collaborative_traces", name_zh="协作交流痕迹",
        category=PatternCategory.COMMUNICATION,
        keywords=[
            "希望这对您有帮助", "当然！", "一定！",
            "您说得完全正确！", "请告诉我", "这是一个",
        ],
        regex=r"(希望这对(您|你)(有|有所)帮助|您说得完全正确|请告诉我如果)",
        severity="high",
        description="聊天机器人对话痕迹被粘贴为内容",
        rewrite_hint="删除所有协作性语句",
    ),
    DetectionPattern(
        id=20, name="cutoff_disclaimer", name_zh="截止免责",
        category=PatternCategory.COMMUNICATION,
        keywords=[
            "截至", "根据我最后的训练更新",
            "虽然具体细节有限", "基于可用信息",
        ],
        regex=r"(截至\d{4}年|根据我最后的训练|虽然具体细节(有限|稀缺)|基于可用信息)",
        severity="high",
        description="AI 信息不完整的免责声明留在文本中",
        rewrite_hint="删除免责声明，补充具体来源或直接陈述",
    ),
    DetectionPattern(
        id=21, name="sycophantic_tone", name_zh="谄媚语气",
        category=PatternCategory.COMMUNICATION,
        keywords=[
            "好问题！", "很好的观点！", "您提到了一个重要的问题",
        ],
        regex=r"(好问题[！!]|很好的观点|您提到了一个重要)",
        severity="high",
        description="过于积极、讨好的语言",
        rewrite_hint="直接回应内容，删除恭维",
    ),

    # --- 填充模式 (22-24) ---
    DetectionPattern(
        id=22, name="filler_phrases", name_zh="填充短语",
        category=PatternCategory.FILLER,
        keywords=[
            "为了实现这一目标", "由于……的事实",
            "在这个时间点", "在您需要帮助的情况下",
            "系统具有处理的能力", "值得注意的是数据显示",
        ],
        regex=r"(为了实现这一目标|由于.{2,8}的事实|在这个时间点|值得注意的是数据显示)",
        severity="medium",
        description="冗余的填充短语",
        rewrite_hint="简化为直接表达",
    ),
    DetectionPattern(
        id=23, name="over_qualification", name_zh="过度限定",
        category=PatternCategory.FILLER,
        keywords=[],
        regex=r"(可以潜在地可能|可能被认为.{2,10}可能会|似乎有可能也许)",
        severity="medium",
        description="过度限定陈述，堆叠模糊词",
        rewrite_hint="删除多余的限定词，保留一个即可",
    ),
    DetectionPattern(
        id=24, name="generic_positive_ending", name_zh="通用积极结论",
        category=PatternCategory.FILLER,
        keywords=[
            "未来看起来光明", "激动人心的时代", "继续追求卓越",
            "向正确方向迈出的重要一步",
        ],
        regex=r"(未来看起来光明|激动人心的时代|继续追求卓越|向正确方向迈出的重要一步)",
        severity="high",
        description="模糊的乐观结尾",
        rewrite_hint="用具体计划或事实替代空泛结论",
    ),
]


# ============== 快速检查清单 ==============

QUICK_CHECKS: List[Dict[str, str]] = [
    {"check": "连续三个句子长度相同？", "action": "打断其中一个"},
    {"check": "段落以简洁的单行结尾？", "action": "变换结尾方式"},
    {"check": "揭示前有破折号？", "action": "删除它"},
    {"check": "解释隐喻或比喻？", "action": "相信读者能理解"},
    {"check": "使用了'此外''然而'等连接词？", "action": "考虑删除"},
    {"check": "三段式列举？", "action": "改为两项或四项"},
]


# ============== 质量评分维度 ==============

@dataclass
class QualityScore:
    """去AI味质量评分（5维度，总分50）"""
    directness: int = 0       # 直接性：直接陈述事实还是绕圈宣告？(1-10)
    rhythm: int = 0           # 节奏：句子长度是否变化？(1-10)
    trust: int = 0            # 信任度：是否尊重读者智慧？(1-10)
    authenticity: int = 0     # 真实性：听起来像真人说话吗？(1-10)
    conciseness: int = 0      # 精炼度：还有可删减的内容吗？(1-10)

    @property
    def total(self) -> int:
        return self.directness + self.rhythm + self.trust + self.authenticity + self.conciseness

    @property
    def grade(self) -> str:
        t = self.total
        if t >= 45:
            return "excellent"
        elif t >= 35:
            return "good"
        else:
            return "needs_revision"

    def to_dict(self) -> Dict[str, Any]:
        return {
            "directness": self.directness,
            "rhythm": self.rhythm,
            "trust": self.trust,
            "authenticity": self.authenticity,
            "conciseness": self.conciseness,
            "total": self.total,
            "grade": self.grade,
        }


# ============== 检测结果 ==============

@dataclass
class DetectionResult:
    """单条模式检测结果"""
    pattern: DetectionPattern
    matched: bool = False
    match_count: int = 0
    matched_text: List[str] = field(default_factory=list)
    positions: List[Tuple[int, int]] = field(default_factory=list)


@dataclass
class DeaiReport:
    """去AI味检测报告"""
    text_length: int = 0
    detections: List[DetectionResult] = field(default_factory=list)
    triggered_patterns: List[DetectionResult] = field(default_factory=list)
    severity_counts: Dict[str, int] = field(default_factory=dict)
    quick_check_notes: List[str] = field(default_factory=list)
    quality_score: Optional[QualityScore] = None
    needs_rewrite: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return {
            "text_length": self.text_length,
            "triggered_count": len(self.triggered_patterns),
            "severity_counts": dict(self.severity_counts),
            "triggered_patterns": [
                {
                    "id": d.pattern.id,
                    "name_zh": d.pattern.name_zh,
                    "severity": d.pattern.severity,
                    "match_count": d.match_count,
                    "matched_text": d.matched_text[:3],  # 最多展示3个
                    "rewrite_hint": d.pattern.rewrite_hint,
                }
                for d in self.triggered_patterns
            ],
            "quick_check_notes": self.quick_check_notes,
            "quality_score": self.quality_score.to_dict() if self.quality_score else None,
            "needs_rewrite": self.needs_rewrite,
        }


# ============== 核心引擎 ==============

class DeaiEnhancer:
    """语义级去AI味增强器

    用法:
        enhancer = DeaiEnhancer()
        report = enhancer.detect(text)
        if report.needs_rewrite:
            rewritten = enhancer.rewrite_with_llm(text, report, llm_call_fn)
    """

    def __init__(self, custom_patterns: Optional[List[DetectionPattern]] = None):
        self.patterns = list(PATTERNS)
        if custom_patterns:
            self.patterns.extend(custom_patterns)
        # 预编译：按 category 合并 regex，减少 finditer 调用次数
        self._category_regex: Dict[PatternCategory, Tuple[re.Pattern, Dict[str, int]]] = {}
        self._compile_category_regex()
        # 预构建：所有关键词 → pattern 映射（一次遍历用）
        self._keyword_to_patterns: Dict[str, List[DetectionPattern]] = {}
        self._build_keyword_index()

    def _compile_category_regex(self) -> None:
        """按 category 合并所有 pattern 的 regex 为单条编译正则

        合并后一次 finditer 即可覆盖同 category 下所有 regex pattern，
        将 O(24×N) 降为 O(categories×N)。
        """
        for cat in PatternCategory:
            parts: List[str] = []
            group_map: Dict[str, int] = {}  # group name → pattern id
            for p in self.patterns:
                if p.category != cat or not p.regex:
                    continue
                group_name = f"p{p.id}"
                parts.append(f"(?P<{group_name}>{p.regex})")
                group_map[group_name] = p.id
            if parts:
                combined = "|".join(parts)
                try:
                    self._category_regex[cat] = (re.compile(combined), group_map)
                except re.error:
                    logger.warning("Failed to compile combined regex for %s", cat.value)

    def _build_keyword_index(self) -> None:
        """构建关键词 → pattern 映射，用于一次遍历关键词检测"""
        for p in self.patterns:
            for kw in p.keywords:
                if not kw:
                    continue
                self._keyword_to_patterns.setdefault(kw, []).append(p)

    def detect(self, text: str) -> DeaiReport:
        """检测文本中的 AI 写作痕迹

        Args:
            text: 待检测文本

        Returns:
            DeaiReport: 检测报告，包含触发的模式、严重度统计、改写建议
        """
        if not text or not text.strip():
            return DeaiReport(text_length=0)

        report = DeaiReport(text_length=len(text))
        severity_counts: Dict[str, int] = {"high": 0, "medium": 0, "low": 0}

        # ---- 阶段1: 合并 regex 扫描（按 category 一次 finditer） ----
        pattern_results: Dict[int, DetectionResult] = {
            p.id: DetectionResult(pattern=p) for p in self.patterns
        }

        for cat, (compiled, group_map) in self._category_regex.items():
            for m in compiled.finditer(text):
                for gname, pid in group_map.items():
                    try:
                        if m.group(gname) is not None:
                            result = pattern_results[pid]
                            result.matched = True
                            result.match_count += 1
                            result.positions.append((m.start(), m.end()))
                            ctx_start = max(0, m.start() - 10)
                            ctx_end = min(len(text), m.end() + 10)
                            result.matched_text.append(text[ctx_start:ctx_end])
                    except IndexError:
                        pass

        # ---- 阶段2: 关键词一次遍历（扫描全文找所有关键词） ----
        for kw, kpatterns in self._keyword_to_patterns.items():
            count = text.count(kw)
            if count == 0:
                continue
            for p in kpatterns:
                result = pattern_results[p.id]
                result.matched = True
                result.match_count += count
                start = 0
                for _ in range(min(count, 3)):
                    idx = text.find(kw, start)
                    if idx >= 0:
                        result.positions.append((idx, idx + len(kw)))
                        ctx_start = max(0, idx - 10)
                        ctx_end = min(len(text), idx + len(kw) + 10)
                        result.matched_text.append(text[ctx_start:ctx_end])
                        start = idx + len(kw)

        # ---- 汇总 ----
        for p in self.patterns:
            result = pattern_results[p.id]
            report.detections.append(result)
            if result.matched:
                report.triggered_patterns.append(result)
                severity_counts[p.severity] = severity_counts.get(p.severity, 0) + result.match_count

        report.severity_counts = severity_counts

        # 快速检查
        report.quick_check_notes = self._quick_check(text)

        # 判断是否需要改写
        high_count = severity_counts.get("high", 0)
        medium_count = severity_counts.get("medium", 0)
        report.needs_rewrite = high_count >= 1 or medium_count >= 3

        return report

    def _quick_check(self, text: str) -> List[str]:
        """执行快速检查清单"""
        notes: List[str] = []

        # 检查1: 连续三个句子长度相同
        sentences = re.split(r'[。！？.!?]', text)
        sentences = [s.strip() for s in sentences if s.strip()]
        if len(sentences) >= 3:
            lengths = [len(s) for s in sentences[:10]]
            for i in range(len(lengths) - 2):
                if abs(lengths[i] - lengths[i+1]) <= 2 and abs(lengths[i+1] - lengths[i+2]) <= 2:
                    notes.append(f"连续三个句子长度相近({lengths[i]},{lengths[i+1]},{lengths[i+2]})，打断其中一个")
                    break

        # 检查2: 破折号揭示
        if "——" in text:
            dash_count = text.count("——")
            if dash_count >= 2:
                notes.append(f"破折号出现{dash_count}次，考虑减少")

        # 检查3: 连接词
        connectors = ["此外", "然而", "因此", "与此同时", "不仅如此"]
        found_connectors = [c for c in connectors if c in text]
        if len(found_connectors) >= 2:
            notes.append(f"发现多个连接词{found_connectors}，考虑删除部分")

        # 检查4: 三段式
        three_part_patterns = [
            r"[，,].{2,8}[、，,].{2,8}和.{2,8}[。.]",
        ]
        for p in three_part_patterns:
            if re.search(p, text):
                notes.append("发现三段式列举，改为两项或四项")
                break

        return notes

    def compute_quality_score(self, text: str) -> QualityScore:
        """计算去AI味质量评分

        基于文本的统计特征自动评分（不依赖 LLM）。
        如需更精确的评分，可调用 rewrite_with_llm 让 LLM 评分。
        """
        score = QualityScore()

        if not text or not text.strip():
            return score

        sentences = re.split(r'[。！？.!?]', text)
        sentences = [s.strip() for s in sentences if s.strip()]
        n = len(sentences)

        if n == 0:
            return score

        # 直接性：检测填充短语密度
        filler_count = sum(1 for p in PATTERNS if p.category == PatternCategory.FILLER
                          for kw in p.keywords if kw and kw in text)
        filler_ratio = filler_count / max(n, 1)
        score.directness = max(1, min(10, 10 - int(filler_ratio * 20)))

        # 节奏：句子长度标准差
        lengths = [len(s) for s in sentences]
        if len(lengths) >= 2:
            avg = sum(lengths) / len(lengths)
            variance = sum((l - avg) ** 2 for l in lengths) / len(lengths)
            std = variance ** 0.5
            # 标准差越大，节奏变化越丰富
            score.rhythm = max(1, min(10, int(std / 3) + 3))
        else:
            score.rhythm = 5

        # 信任度：检测过度解释
        explanation_phrases = ["也就是说", "换句话说", "简单来说", "需要注意的是", "需要指出的是"]
        expl_count = sum(1 for p in explanation_phrases if p in text)
        score.trust = max(1, min(10, 10 - expl_count * 2))

        # 真实性：检测AI腔密度
        ai_vocabulary_hits = 0
        for p in PATTERNS:
            if p.category in (PatternCategory.CONTENT, PatternCategory.LANGUAGE):
                for kw in p.keywords:
                    if kw and kw in text:
                        ai_vocabulary_hits += 1
        score.authenticity = max(1, min(10, 10 - ai_vocabulary_hits))

        # 精炼度：文本冗余度（平均句长 vs 信息密度）
        avg_len = sum(lengths) / max(n, 1)
        if avg_len > 40:
            score.conciseness = max(1, 5)
        elif avg_len > 25:
            score.conciseness = 7
        else:
            score.conciseness = 9

        return score

    def rewrite_with_llm(
        self,
        text: str,
        report: DeaiReport,
        llm_call_fn: Any,  # Callable[[str], str]
    ) -> str:
        """使用 LLM 进行去AI味改写

        Args:
            text: 原始文本
            report: 检测报告
            llm_call_fn: LLM 调用函数，接收 prompt 返回响应

        Returns:
            改写后的文本
        """
        # 构建改写 prompt
        triggered_desc = "\n".join(
            f"- {d.pattern.name_zh}（严重度：{d.pattern.severity}）：{d.pattern.rewrite_hint}"
            for d in report.triggered_patterns
        )

        prompt = f"""你是一位文字编辑，专门去除 AI 生成文本的痕迹，使文字更自然、更有人味。

## 核心原则
1. 删除填充短语 - 去除开场白和强调性拐杖词
2. 打破公式结构 - 避免二元对比、戏剧性分段、修辞性设置
3. 变化节奏 - 混合句子长度。两项优于三项。段落结尾要多样化
4. 信任读者 - 直接陈述事实，跳过软化、辩解和手把手引导
5. 删除金句 - 如果听起来像可引用的语句，重写它

## 检测到的问题
{triggered_desc}

## 待改写文本
{text}

## 要求
- 保留核心信息和含义
- 维持适当语调
- 注入真实个性：有观点、变化节奏、承认复杂性、适当使用第一人称
- 直接输出改写后的文本，不要解释"""

        try:
            result = llm_call_fn(prompt)
            return result.strip() if result else text
        except Exception as e:
            logger.error("DeaiEnhancer LLM rewrite failed: %s", e)
            return text

    def get_rewrite_prompt(self, text: str, report: DeaiReport) -> str:
        """获取改写 prompt（不调用 LLM，仅返回 prompt 文本）

        适用于外部 LLM 调用场景。
        """
        triggered_desc = "\n".join(
            f"- {d.pattern.name_zh}（严重度：{d.pattern.severity}）：{d.pattern.rewrite_hint}"
            for d in report.triggered_patterns
        )

        return f"""你是一位文字编辑，专门去除 AI 生成文本的痕迹，使文字更自然、更有人味。

## 核心原则
1. 删除填充短语 - 去除开场白和强调性拐杖词
2. 打破公式结构 - 避免二元对比、戏剧性分段、修辞性设置
3. 变化节奏 - 混合句子长度。两项优于三项。段落结尾要多样化
4. 信任读者 - 直接陈述事实，跳过软化、辩解和手把手引导
5. 删除金句 - 如果听起来像可引用的语句，重写它

## 检测到的问题
{triggered_desc}

## 待改写文本
{text}

## 要求
- 保留核心信息和含义
- 维持适当语调
- 注入真实个性：有观点、变化节奏、承认复杂性、适当使用第一人称
- 直接输出改写后的文本，不要解释"""
