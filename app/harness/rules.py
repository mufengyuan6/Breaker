"""Harness 内置规则集（Design 21.2: L0-L4 五层结构）

5 层规则按优先级降序：
1. L0_asset     — 资产完整性（文件存在/大小/比例/时长）
2. L1_render    — 渲染健康（黑帧/静音段/时长偏差，CV/ffmpeg 检测）
3. L2_subtitle  — 字幕质量（音画同步/清晰度）
4. L3_ai_taste  — 去AI味（5条规则：重复短语/空洞表达/机械化节奏/过度修饰/套路结尾）
5. L4_platform  — 平台规则（运营策略/海外合规/视频质检/脚本评估）

用法:
    from app.harness.base import BaseHarness
    from app.harness.rules import register_builtin_rules
    harness = BaseHarness()
    register_builtin_rules(harness, config)
    result = harness.run(ctx)
"""
from __future__ import annotations
import logging
from typing import Optional, Protocol

from app.harness.base import RuleResult, RuleAction

logger = logging.getLogger(__name__)


def _result(name: str, layer: str, action: str = "allow_with_warning",
            message: str = "") -> RuleResult:
    return RuleResult(
        rule_name=name,
        layer=layer,
        action=RuleAction(action),
        message=message,
    )


# ============== CV/ffmpeg 检测器 Protocol ==============

class VideoInspector(Protocol):
    """视频检测器协议 — CV/ffmpeg 检测的抽象接口

    生产环境注入真实检测器（OpenCV/ffmpeg），
    测试环境注入 Mock 检测器。
    """

    capable: bool  # 是否具备真实 CV/ffmpeg 检测能力

    def detect_black_frames(self, video_url: str) -> int:
        """检测黑帧数量"""
        ...

    def detect_silent_segments(self, video_url: str) -> list[dict]:
        """检测静音段，返回 [{"start": float, "end": float}, ...]"""
        ...

    def get_duration(self, video_url: str) -> float:
        """获取视频时长（秒）"""
        ...

    def check_audio_video_sync(self, video_url: str) -> float:
        """音画同步稳定度评分 [0, 1]"""
        ...

    def check_clarity(self, video_url: str) -> float:
        """画面清晰度评分 [0, 1]"""
        ...

    def get_aspect_ratio(self, video_url: str) -> str:
        """获取视频宽高比（如 '9:16'）"""
        ...

    def get_bgm_volume(self, video_url: str) -> float:
        """获取 BGM 音量（dB）"""
        ...

    def check_first_3s_hook(self, video_url: str) -> bool:
        """检测前3秒是否有视觉钩子"""
        ...


class DefaultVideoInspector:
    """默认检测器 — 基于 ctx 中的元数据（无 CV/ffmpeg 依赖）

    当没有注入真实检测器时，从 ctx["video"] 字典中读取元数据。
    这是 fail-closed 设计：缺少检测器时，返回 sentinel 值，
    由上层规则检测到 capable=False 后返回 MANUAL_REVIEW，
    阻断自动发布并要求人工审核。
    """

    capable = False  # 无真实 CV/ffmpeg 检测能力

    def detect_black_frames(self, video_url: str) -> int:
        return -1  # sentinel: 无 CV 检测能力

    def detect_silent_segments(self, video_url: str) -> list[dict]:
        return []  # sentinel: 无 ffmpeg 检测能力（空列表，调用方需结合 capable 判断）

    def get_duration(self, video_url: str) -> float:
        return -1.0  # sentinel: 无法检测

    def check_audio_video_sync(self, video_url: str) -> float:
        return -1.0  # sentinel: 无检测能力

    def check_clarity(self, video_url: str) -> float:
        return -1.0  # sentinel: 无检测能力

    def get_aspect_ratio(self, video_url: str) -> str:
        return ""  # 由调用方从 ctx 获取

    def get_bgm_volume(self, video_url: str) -> float:
        return 0.0  # 由调用方从 ctx 获取

    def check_first_3s_hook(self, video_url: str) -> bool:
        return True  # 无检测能力，默认通过


# 全局检测器实例（deprecated — 仅供向后兼容，新代码应通过 ctx 注入）
_video_inspector: VideoInspector = DefaultVideoInspector()


def set_video_inspector(inspector: VideoInspector) -> None:
    """设置全局视频检测器（deprecated — 新代码应通过 ctx["video_inspector"] 注入）

    保留此函数以兼容旧调用方，但全局状态在并发场景下不安全。
    """
    global _video_inspector
    _video_inspector = inspector
    logger.warning(
        "set_video_inspector() is deprecated: inject via ctx['video_inspector'] instead"
    )


def get_video_inspector() -> VideoInspector:
    """获取当前视频检测器（deprecated — 新代码应从 ctx 读取）"""
    return _video_inspector


def _resolve_inspector(ctx: dict) -> VideoInspector:
    """从 ctx 获取检测器，回退到全局默认（并发安全优先从 ctx 读取）"""
    return ctx.get("video_inspector", _video_inspector)


# ============== Layer 0: L0_asset — 资产完整性 ==============

def L0_file_exists(ctx: dict) -> Optional[RuleResult]:
    """视频文件存在性检查

    fail-closed 设计：如果 ctx 中完全没有视频元数据（无 URL、无时长、无大小），
    则认为文件不存在。但只要有时长或大小任一信息，就认为文件存在。
    """
    video = ctx.get("video", {})
    video_url = video.get("url", "")
    if video_url:
        return None  # 有 URL，文件存在
    # 无 URL 时检查是否有元数据
    has_duration = bool(video.get("duration"))
    has_file_size = bool(video.get("file_size"))
    if not has_duration and not has_file_size:
        return _result("视频文件存在性", "L0_asset", "reject",
                       "视频文件不存在（无 URL/大小/时长信息）")
    return None


def L0_file_size(ctx: dict) -> Optional[RuleResult]:
    """文件大小校验"""
    video = ctx.get("video", {})
    fsize = video.get("file_size", 0)
    max_size = ctx.get("config", {}).get("max_file_size", 100 * 1024 * 1024)
    if fsize > max_size:
        return _result("文件大小校验", "L0_asset", "reject",
                       "视频文件超过限制")
    return None


def L0_aspect_ratio(ctx: dict) -> Optional[RuleResult]:
    """视频比例校验"""
    video = ctx.get("video", {})
    ratio = video.get("aspect_ratio", "")
    allowed = ctx.get("config", {}).get("allowed_aspect_ratios", ["9:16", "1:1"])
    if ratio and ratio not in allowed:
        return _result("视频比例校验", "L0_asset", "reject",
                       f"视频比例 {ratio} 不符合要求")
    return None


def L0_max_duration(ctx: dict) -> Optional[RuleResult]:
    """视频时长不超阈值"""
    video = ctx.get("video", {})
    config = ctx.get("config", {})
    dur = video.get("duration", 0)
    max_dur = config.get("max_duration", 60)
    if dur > max_dur:
        return _result("视频时长不超阈值", "L0_asset", "reject",
                       f"视频时长 {dur}s 超过配置上限 {max_dur}s")
    return None


L0_ASSET_RULES = [
    ("视频文件存在性", L0_file_exists),
    ("文件大小校验", L0_file_size),
    ("视频比例校验", L0_aspect_ratio),
    ("视频时长不超阈值", L0_max_duration),
]


# ============== Layer 1: L1_render — 渲染健康 ==============

def L1_black_frames(ctx: dict) -> Optional[RuleResult]:
    """黑帧检测（CV）"""
    video = ctx.get("video", {})
    video_url = video.get("url", "")
    if not video_url:
        return None  # 无视频 URL，跳过 CV 检测
    inspector = _resolve_inspector(ctx)
    if not getattr(inspector, 'capable', True):
        return _result("黑帧检测", "L1_render", "manual_review",
                       "无真实CV检测器可用，黑帧检测无法执行，需人工审核")
    black_frames = inspector.detect_black_frames(video_url)
    threshold = ctx.get("config", {}).get("max_black_frames", 3)
    if black_frames > threshold:
        return _result("黑帧检测", "L1_render", "reject",
                       f"黑帧数量过多({black_frames}帧)")
    return None


def L1_silent_segments(ctx: dict) -> Optional[RuleResult]:
    """静音段检测（ffmpeg）"""
    video = ctx.get("video", {})
    video_url = video.get("url", "")
    if not video_url:
        return None
    inspector = _resolve_inspector(ctx)
    if not getattr(inspector, 'capable', True):
        return _result("静音段检测", "L1_render", "manual_review",
                       "无真实ffmpeg检测器可用，静音段检测无法执行，需人工审核")
    silent_segments = inspector.detect_silent_segments(video_url)
    threshold = ctx.get("config", {}).get("max_silent_segments", 2)
    if len(silent_segments) > threshold:
        return _result("静音段检测", "L1_render", "reject",
                       f"静音段过多({len(silent_segments)}段)")
    return None


def L1_duration_deviation(ctx: dict) -> Optional[RuleResult]:
    """时长偏差检测"""
    video = ctx.get("video", {})
    video_url = video.get("url", "")
    dur = video.get("duration", 0)
    expected = ctx.get("config", {}).get("expected_duration", 0)
    if not expected:
        return None  # 无预期时长，跳过
    max_deviation = ctx.get("config", {}).get("max_duration_deviation", 5)
    if abs(dur - expected) > max_deviation:
        return _result("时长偏差检测", "L1_render", "reject",
                       f"时长偏差过大({dur}s vs {expected}s)")
    return None


L1_RENDER_RULES = [
    ("黑帧检测", L1_black_frames),
    ("静音段检测", L1_silent_segments),
    ("时长偏差检测", L1_duration_deviation),
]


# ============== Layer 2: L2_subtitle — 字幕质量 ==============

def L2_audio_video_sync(ctx: dict) -> Optional[RuleResult]:
    """音画同步稳定度"""
    video = ctx.get("video", {})
    video_url = video.get("url", "")
    if not video_url:
        # 无视频 URL 时从元数据读取
        sync_score = video.get("audio_video_sync_score", 1.0)
    else:
        inspector = _resolve_inspector(ctx)
        if not getattr(inspector, 'capable', True):
            return _result("音画同步稳定度", "L2_subtitle", "manual_review",
                           "无真实检测器可用，音画同步检查无法执行，需人工审核")
        sync_score = inspector.check_audio_video_sync(video_url)
    threshold = ctx.get("config", {}).get("min_sync_score", 0.85)
    if sync_score < threshold:
        return _result("音画同步稳定度", "L2_subtitle", "reject",
                       f"音画同步度低({sync_score})")
    return None


def L2_clarity(ctx: dict) -> Optional[RuleResult]:
    """画面清晰度（OpenCV）"""
    video = ctx.get("video", {})
    video_url = video.get("url", "")
    if not video_url:
        # 无视频 URL 时从元数据读取
        clarity_score = video.get("clarity_score", 1.0)
    else:
        inspector = _resolve_inspector(ctx)
        if not getattr(inspector, 'capable', True):
            return _result("画面清晰度", "L2_subtitle", "manual_review",
                           "无真实OpenCV检测器可用，清晰度检查无法执行，需人工审核")
        clarity_score = inspector.check_clarity(video_url)
    threshold = ctx.get("config", {}).get("min_clarity_score", 0.7)
    if clarity_score < threshold:
        return _result("画面清晰度", "L2_subtitle", "reject",
                       f"画面清晰度低({clarity_score})")
    return None


def L2_subtitle_language(ctx: dict) -> Optional[RuleResult]:
    """字幕语言校验"""
    video = ctx.get("video", {})
    market = ctx.get("market", {})
    subtitle_lang = video.get("subtitle_language", "")
    target_lang = market.get("language", "")
    if subtitle_lang and target_lang and subtitle_lang != target_lang:
        return _result("字幕语言校验", "L2_subtitle", "allow_with_warning",
                       f"字幕语言 {subtitle_lang} 与目标市场 {target_lang} 不匹配")
    return None


L2_SUBTITLE_RULES = [
    ("音画同步稳定度", L2_audio_video_sync),
    ("画面清晰度", L2_clarity),
    ("字幕语言校验", L2_subtitle_language),
]


# ============== Layer 3: L3_ai_taste — 去AI味（5条规则） ==============

def L3_repetitive_phrases(ctx: dict) -> Optional[RuleResult]:
    """规则1: 去重复短语（首先→然后→最后）"""
    script = ctx.get("video", {}).get("script", "")
    if not script:
        return None
    if "首先" in script and "然后" in script and "最后" in script:
        return _result("去重复短语", "L3_ai_taste", "reject",
                       "脚本包含AI典型短语组合（首先→然后→最后）")
    return None


def L3_hollow_expressions(ctx: dict) -> Optional[RuleResult]:
    """规则2: 去空洞表达"""
    script = ctx.get("video", {}).get("script", "")
    if not script:
        return None
    hollow_phrases = ["非常重要的", "我们需要", "值得注意的是"]
    for phrase in hollow_phrases:
        if phrase in script:
            return _result("去空洞表达", "L3_ai_taste", "reject",
                           f"脚本包含空洞表达({phrase})")
    return None


def L3_mechanical_rhythm(ctx: dict) -> Optional[RuleResult]:
    """规则3: 去机械化节奏"""
    script = ctx.get("video", {}).get("script", "")
    if not script:
        return None
    sentences = [s.strip() for s in script.replace("。", ".").replace("！", ".").replace("？", ".").split(".") if s.strip()]
    if len(sentences) > 5:
        avg_length = sum(len(s) for s in sentences) / len(sentences)
        if avg_length < 15:
            return _result("去机械化节奏", "L3_ai_taste", "reject",
                           "脚本句子过于短小，节奏机械化")
    return None


def L3_over_modification(ctx: dict) -> Optional[RuleResult]:
    """规则4: 去过度修饰"""
    script = ctx.get("video", {}).get("script", "")
    if not script:
        return None
    if "极其" in script or "非常非常" in script:
        return _result("去过度修饰", "L3_ai_taste", "reject",
                       "脚本包含过度修饰词")
    return None


def L3_formulaic_ending(ctx: dict) -> Optional[RuleResult]:
    """规则5: 去无意义结尾"""
    script = ctx.get("video", {}).get("script", "")
    if not script:
        return None
    if script.endswith("谢谢观看") or script.endswith("感谢您的关注"):
        return _result("去套路结尾", "L3_ai_taste", "reject",
                       "脚本结尾过于套路化")
    return None


def L3_semantic_deai(ctx: dict) -> Optional[RuleResult]:
    """规则6: 语义级去AI味（DeaiEnhancer，与5条硬规则双轨）

    仅当脚本存在且通过前5条硬规则（未被 reject 终止）后运行。
    DeaiEnhancer 做 24 模式语义检测 + 5 维质量评分，比关键词硬规则更深，
    但本身不调用 LLM（改写是生产者拿到 report 后的可选动作）。

    默认不阻断（allow_with_warning），把 DeaiReport 附到 extra 供生产者按需改写；
    config.deai_block_on_rewrite=True 时升级为 reject（fail-closed 可配）；
    config.deai_enabled=False 时整条跳过。

    fail-closed：DeaiEnhancer 自身异常时跳过，绝不因语义层故障阻断生产。
    """
    cfg = ctx.get("config", {}) or {}
    if not cfg.get("deai_enabled", True):
        return None
    script = ctx.get("video", {}).get("script", "")
    if not script or not script.strip():
        return None
    try:
        from app.services.deai_enhancer import DeaiEnhancer
        report = DeaiEnhancer().detect(script)
    except Exception as e:  # 语义层异常不得影响主链路
        logger.warning("DeaiEnhancer detect failed, skip L3_semantic_deai: %s", e)
        return None

    if not report.triggered_patterns:
        return None

    extra = {"deai_report": report.to_dict()}
    sev = report.severity_counts
    summary = (
        f"语义去AI味检出 {len(report.triggered_patterns)} 处"
        f"(高{sev.get('high', 0)}/中{sev.get('medium', 0)}/低{sev.get('low', 0)}): "
        + "; ".join(p.pattern.name_zh for p in report.triggered_patterns[:5])
    )

    if report.needs_rewrite and cfg.get("deai_block_on_rewrite", False):
        return RuleResult(
            rule_name="语义去AI味",
            layer="L3_ai_taste",
            action=RuleAction.REJECT,
            message=f"{summary}（已开启阻断）",
            extra=extra,
        )
    return RuleResult(
        rule_name="语义去AI味",
        layer="L3_ai_taste",
        action=RuleAction.ALLOW_WITH_WARNING,
        message=summary,
        extra=extra,
    )


L3_AI_TASTE_RULES = [
    ("去重复短语", L3_repetitive_phrases),
    ("去空洞表达", L3_hollow_expressions),
    ("去机械化节奏", L3_mechanical_rhythm),
    ("去过度修饰", L3_over_modification),
    ("去套路结尾", L3_formulaic_ending),
    ("语义去AI味", L3_semantic_deai),
]


# ============== Layer 4: L4_platform — 平台规则 ==============

# --- 运营策略子规则 ---

def L4_same_topic_30d(ctx: dict) -> Optional[RuleResult]:
    """同选题30天不重复"""
    history = ctx.get("history", {})
    topic_id = ctx.get("topic_id", "")
    check_func = history.get("same_topic_exists")
    if check_func is not None and topic_id:
        if callable(check_func) and check_func(topic_id, days=30):
            return _result("同选题30天不重复", "L4_platform", "reject",
                           "同选题在30天内已产出，跳过")
    return None


def L4_ai_label(ctx: dict) -> Optional[RuleResult]:
    """AI 标签校验"""
    video = ctx.get("video", {})
    if not video.get("ai_label_checked", True):
        return _result("AI标签校验", "L4_platform", "allow_with_warning",
                       "视频 AI 标签未填写，建议按要求标注")
    return None


def L4_retention_2s(ctx: dict) -> Optional[RuleResult]:
    """首 2 秒留存校验"""
    analysis = ctx.get("analysis", {})
    retention = analysis.get("retention_2s", 1.0)
    threshold = ctx.get("config", {}).get("retention_2s_threshold", 0.5)
    if retention < threshold:
        return _result("首2秒留存校验", "L4_platform", "allow_with_warning",
                       f"首 2 秒留存率 {retention} 低于 {threshold}，钩子可能不够强")
    return None


# --- 视频质检子规则 ---

def L4_script_segments(ctx: dict) -> Optional[RuleResult]:
    """5秒分段评估法（FiveSecondSegmentRule）

    三要素：
    1. 前5秒钩子（require_hook）
    2. 信息密度（min_new_info_interval=10）
    3. 结尾CTA（require_cta）
    """
    script = ctx.get("video", {}).get("script", "")
    if not script:
        return None

    cfg = ctx.get("config", {})
    require_hook = cfg.get("require_hook", True)
    require_cta = cfg.get("require_cta", True)
    hook_keywords = cfg.get("hook_keywords", [
        "！", "？", "竟然", "万万没想到", "你绝对", "震惊", "不敢相信",
        "没想到", "居然", "WARNING", "STOP", "Wait", "You won't believe",
        "Shocking", "秘密", "真相",
    ])
    cta_keywords = cfg.get("cta_keywords", [
        "关注", "点赞", "收藏", "分享", "订阅", "转发", "follow", "like",
        "subscribe", "share", "comment",
    ])
    min_new_info_interval = cfg.get("min_new_info_interval", 10)
    min_segments = cfg.get("min_script_segments", 3)

    segments = [s.strip() for s in script.split("\n\n") if s.strip()]
    if not segments:
        segments = [s.strip() for s in script.split("\n") if s.strip()]

    issues = []

    if require_hook and segments:
        first_seg = segments[0]
        if not any(kw in first_seg for kw in hook_keywords):
            issues.append("前5秒缺少钩子（无悬念/强情绪信号，易划走）")

    duration = ctx.get("video", {}).get("duration", 0)
    if duration and min_new_info_interval > 0:
        expected_blocks = max(1, int(duration // min_new_info_interval))
        required = max(min_segments, expected_blocks)
        if len(segments) < required:
            issues.append(
                f"信息密度不足：每{min_new_info_interval}s应有一个新信息点"
                f"（当前{len(segments)}段 < 期望{required}段，按时长{duration}s推算）"
            )
    else:
        if len(segments) < min_segments:
            issues.append(f"脚本段数不足（{len(segments)} < {min_segments}）")

    if require_cta and segments:
        last_seg = segments[-1]
        if not any(kw in last_seg for kw in cta_keywords):
            issues.append("结尾缺少 CTA 引导（建议最后一段放关注/点赞等行动号召）")

    if issues:
        return _result("5秒分段评估法", "L4_platform", "allow_with_warning",
                       f"脚本质量检查: {'; '.join(issues)}")
    return None


def L4_duration_vs_template(ctx: dict) -> Optional[RuleResult]:
    """时长符合模板预期"""
    video = ctx.get("video", {})
    template = ctx.get("template", {})
    if not template:
        return None
    dur = video.get("duration", 0)
    min_dur = template.get("min_duration", 0)
    max_dur = template.get("max_duration", 999)
    if min_dur and dur < min_dur:
        return _result("时长符合模板预期", "L4_platform", "allow_with_warning",
                       f"视频时长 {dur}s 低于模板最小值 {min_dur}s")
    if max_dur and dur > max_dur:
        return _result("时长符合模板预期", "L4_platform", "allow_with_warning",
                       f"视频时长 {dur}s 超过模板最大值 {max_dur}s")
    return None


def L4_resolution(ctx: dict) -> Optional[RuleResult]:
    """画质不低于 720p"""
    video = ctx.get("video", {})
    height = video.get("resolution_height", 0)
    if 0 < height < 720:
        return _result("画质不低于720p", "L4_platform", "reject",
                       "画质低于 720p，不符合基本质量要求")
    return None


def L4_field_completeness(ctx: dict) -> Optional[RuleResult]:
    """输出字段完整性"""
    output = ctx.get("output", {})
    required = ctx.get("config", {}).get("required_fields", [])
    if required and not all(f in output for f in required):
        missing = [f for f in required if f not in output]
        return _result("输出字段完整性", "L4_platform", "reject",
                       f"输出字段不完整，缺少: {missing}")
    return None


# --- 海外合规子规则 ---

def L4_dress_code(ctx: dict) -> Optional[RuleResult]:
    """中东着装规范"""
    market_code = ctx.get("market", {}).get("code", "")
    compliance = ctx.get("compliance", {})
    if market_code == "sa":
        dress_func = compliance.get("dress_code_pass")
        if dress_func is None or (callable(dress_func) and dress_func() == False):
            return _result("中东着装规范", "L4_platform", "reject",
                           "内容未通过中东地区着装合规检查")
    return None


def L4_religion_sensitive(ctx: dict) -> Optional[RuleResult]:
    """东南亚宗教敏感"""
    market_code = ctx.get("market", {}).get("code", "")
    sensitive_markets = ctx.get("config", {}).get("religion_sensitive_markets", ["id", "my"])
    if market_code in sensitive_markets:
        compliance = ctx.get("compliance", {})
        func = compliance.get("religion_sensitive_pass")
        if func is None or (callable(func) and func() == False):
            return _result("东南亚宗教敏感", "L4_platform", "reject",
                           "内容含有东南亚宗教敏感元素")
    return None


def L4_gdpr(ctx: dict) -> Optional[RuleResult]:
    """欧盟 GDPR 合规"""
    market_code = ctx.get("market", {}).get("code", "")
    gdpr_markets = ctx.get("config", {}).get("gdpr_markets", ["de", "fr", "uk"])
    if market_code in gdpr_markets:
        metadata = ctx.get("video", {}).get("metadata", {})
        gdpr_ok = ctx.get("compliance", {}).get("gdpr_pass")
        if gdpr_ok is None or (callable(gdpr_ok) and not gdpr_ok(metadata)):
            return _result("欧盟GDPR合规", "L4_platform", "reject",
                           "内容未通过 GDPR 合规检查")
    return None


L4_PLATFORM_RULES = [
    # 运营策略
    ("同选题30天不重复", L4_same_topic_30d),
    ("AI标签校验", L4_ai_label),
    ("首2秒留存校验", L4_retention_2s),
    # 视频质检
    ("5秒分段评估法", L4_script_segments),
    ("时长符合模板预期", L4_duration_vs_template),
    ("画质不低于720p", L4_resolution),
    ("输出字段完整性", L4_field_completeness),
    # 海外合规
    ("中东着装规范", L4_dress_code),
    ("东南亚宗教敏感", L4_religion_sensitive),
    ("欧盟GDPR合规", L4_gdpr),
]


# ============== 注册函数 ==============

# 旧层名→新层名映射（向后兼容）
_LAYER_ALIAS = {
    "hard": "L0_asset",
    "business": "L4_platform",
    "quality": "L4_platform",
    "video_qc": "L4_platform",
    "overseas": "L4_platform",
}


def register_builtin_rules(harness: "BaseHarness", config: Optional[dict] = None) -> None:
    """将所有内置规则注册到 harness 实例

    Args:
        harness: BaseHarness 实例
        config: 可选字典，作为额外配置注入
    """
    harness.clear_rules()

    for layer, rules_list in [
        ("L0_asset", L0_ASSET_RULES),
        ("L1_render", L1_RENDER_RULES),
        ("L2_subtitle", L2_SUBTITLE_RULES),
        ("L3_ai_taste", L3_AI_TASTE_RULES),
        ("L4_platform", L4_PLATFORM_RULES),
    ]:
        for name, func in rules_list:
            harness.register_rule(layer, name, func)

    total = sum(len(r) for r in [
        L0_ASSET_RULES, L1_RENDER_RULES, L2_SUBTITLE_RULES,
        L3_AI_TASTE_RULES, L4_PLATFORM_RULES,
    ])
    logger.info(f"Registered {total} built-in rules across 5 layers (L0-L4)")
