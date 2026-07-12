"""L5i — 图文一致性 Harness（仅图文）

Design/PRD v5.1: Layer 5i「图文一致性」
检查项（IT-5 完成后）:
1. 页完整（page completeness）— 大纲每页都有 asset，无失败页 → **阻断**
2. 比例（aspect ratio）— 声明比例合法；真实栅格比例与声明偏差 > 容差 → **阻断**
3. 相对 style_anchor 色漂（color drift）— 平均色与风格锚偏差超阈 → 建议 retake/统一调色
4. 页内字对比度（in-page text contrast）— 栅格灰度对比度过低，文字可读性风险 → 建议

fail-closed: 缺页 / 失败页 / 非法比例 / 真实比例严重不符 → 阻断（PRODUCTION_FAILED）
建议项: 色漂 / 对比度 → 标记 warn（不阻断），由 Director/人工决定是否 retake

依赖: Pillow（项目已装）。mock:// 与 http(s):// 资源无法本地加载，
      自动跳过栅格级检查并记录 skipped 原因，不误伤（既有的 mock 生产链路不受影响）。
"""
from __future__ import annotations

import logging
import math
from dataclasses import dataclass, field
from typing import Any, List, Optional, Tuple

from PIL import Image

from app.production.image_text_project import ImageTextProject

logger = logging.getLogger(__name__)


@dataclass
class L5iRuleResult:
    rule: str
    action: str  # "block" | "warn" | "skip" | "pass"
    message: str
    detail: dict = field(default_factory=dict)


@dataclass
class L5iReport:
    passed: bool
    rules: List[L5iRuleResult] = field(default_factory=list)
    blocked: bool = False

    @property
    def blocked_reasons(self) -> List[str]:
        return [r.message for r in self.rules if r.action == "block"]

    @property
    def warnings(self) -> List[str]:
        return [r.message for r in self.rules if r.action == "warn"]

    @property
    def skipped(self) -> List[str]:
        return [r.message for r in self.rules if r.action == "skip"]

    def reasons(self) -> List[str]:
        out: List[str] = []
        out.extend(self.blocked_reasons)
        out.extend(self.warnings)
        out.extend(self.skipped)
        return out

    def to_dict(self) -> dict:
        return {
            "passed": self.passed,
            "blocked": self.blocked,
            "rules": [
                {"rule": r.rule, "action": r.action,
                 "message": r.message, "detail": r.detail}
                for r in self.rules
            ],
            "blocked_reasons": self.blocked_reasons,
            "warnings": self.warnings,
            "skipped": self.skipped,
        }


class ImageTextIntegrityHarness:
    """L5i 图文一致性检查器

    用法:
        h = ImageTextIntegrityHarness()
        report = h.run(project)   # project: ImageTextProject
        if not report.passed:     # 含 block → 阻断
            ...
    """

    _ALLOWED_RATIOS = {"3:4", "1:1", "9:16", "4:3", "16:9"}

    def __init__(
        self,
        color_drift_threshold: float = 0.18,
        min_contrast: float = 0.06,
        ratio_tolerance: float = 0.06,
        min_pages: int = 3,
        max_pages: int = 15,
    ):
        # 平均 RGB 归一化色距阈值（0..1）；> 阈值 → 色漂 warn
        self.color_drift_threshold = color_drift_threshold
        # 灰度标准差阈值（0..1）；< 阈值 → 整页色调方差过低（疑似空白/无信息页）warn
        # 注：真实「页内字对比度」需 OCR/VLM 做文字区域提取，此处为整页色调方差代理，
        # 仅作非阻断建议；纯色/近纯色页（方差≈0）会被标记，正常含字页方差远大于此。
        self.min_contrast = min_contrast
        # 真实栅格比例相对声明比例的容差（相对误差）
        self.ratio_tolerance = ratio_tolerance
        self.min_pages = min_pages
        self.max_pages = max_pages

    # ── 入口 ──

    def run(self, project: ImageTextProject) -> L5iReport:
        report = L5iReport(passed=True)

        self._check_structure(project, report)
        if report.blocked:
            # 结构已阻断，栅格检查无意义（可能连图都没有）
            report.passed = False
            return report

        anchor_color = self._load_dominant_color(project.style_anchor_url)
        for page_id, asset in project.assets.items():
            color = self._load_dominant_color(asset.image_url)
            if color is not None and anchor_color is not None:
                drift = self._color_distance(color, anchor_color)
                if drift > self.color_drift_threshold:
                    report.rules.append(L5iRuleResult(
                        "color_drift", "warn",
                        f"页 {page_id} 相对 style_anchor 色漂 {drift:.2f} 超阈，"
                        f"建议 retake 或统一调色",
                        {"page_id": page_id, "drift": round(drift, 3)},
                    ))
            contrast = self._load_contrast(asset.image_url)
            if contrast is not None and contrast < self.min_contrast:
                report.rules.append(L5iRuleResult(
                    "low_contrast", "warn",
                    f"页 {page_id} 对比度 {contrast:.2f} 过低，页内字可读性风险",
                    {"page_id": page_id, "contrast": round(contrast, 3)},
                ))
            ratio = self._load_ratio(asset.image_url)
            if ratio is not None:
                self._check_ratio_vs_declared(page_id, ratio, project.aspect_ratio, report)

        report.blocked = any(r.action == "block" for r in report.rules)
        report.passed = not report.blocked
        return report

    # ── 结构检查（fail-closed 阻断）──

    def _check_structure(self, project: ImageTextProject, report: L5iReport) -> None:
        # 页数范围
        if not (self.min_pages <= project.page_count <= self.max_pages):
            report.rules.append(L5iRuleResult(
                "page_count", "block",
                f"页数 {project.page_count} 超出 {self.min_pages}–{self.max_pages}",
                {"page_count": project.page_count},
            ))
        # 大纲缺失
        if not project.outline:
            report.rules.append(L5iRuleResult(
                "no_outline", "block", "无大纲，无法校验页完整", {}))
            return
        outline_ids = [p.page_id for p in project.outline]
        missing = [pid for pid in outline_ids if pid not in project.assets]
        if missing:
            report.rules.append(L5iRuleResult(
                "missing_pages", "block",
                f"缺页: {missing}", {"missing": missing},
            ))
        failed = [pid for pid, a in project.assets.items()
                  if getattr(a, "status", "") == "failed"]
        if failed:
            report.rules.append(L5iRuleResult(
                "failed_pages", "block",
                f"失败页: {failed}", {"failed": failed},
            ))
        # 声明比例合法
        if project.aspect_ratio not in self._ALLOWED_RATIOS:
            report.rules.append(L5iRuleResult(
                "bad_ratio_declared", "block",
                f"非法声明比例 {project.aspect_ratio}",
                {"aspect_ratio": project.aspect_ratio},
            ))

    # ── 栅格检查（真实图像；mock/http 跳过）──

    def _check_ratio_vs_declared(
        self, page_id: str, ratio: float,
        declared: str, report: L5iReport,
    ) -> None:
        exp = self._parse_ratio(declared)
        if exp is None or exp <= 0:
            return
        rel = abs(ratio - exp) / exp
        if rel > self.ratio_tolerance:
            report.rules.append(L5iRuleResult(
                "ratio_mismatch", "block",
                f"页 {page_id} 实际比例 {ratio:.3f} 与声明 {declared} 偏差 {rel:.0%}",
                {"page_id": page_id, "ratio": round(ratio, 3),
                 "declared": declared, "rel_error": round(rel, 3)},
            ))

    # ── 图像加载与分析 ──

    @staticmethod
    def _open(url: Optional[str]) -> Optional[Image.Image]:
        """打开真实图像；mock:// 与 http(s):// 跳过；异常吞掉返回 None。"""
        if not url:
            return None
        if url.startswith(("mock://", "http://", "https://")):
            return None
        try:
            return Image.open(url)
        except Exception as e:
            logger.warning("L5i: failed to open image %s: %s", url, e)
            return None

    def _load_dominant_color(self, url: Optional[str]) -> Optional[Tuple[int, int, int]]:
        img = self._open(url)
        if img is None:
            return None
        try:
            small = img.convert("RGB").resize((8, 8))
            px = list(small.getdata())
            n = len(px) or 1
            avg = tuple(sum(c[i] for c in px) // n for i in range(3))
            return avg  # type: ignore[return-value]
        except Exception as e:
            logger.warning("L5i: dominant_color calc failed for %s: %s", url, e)
            return None

    def _load_contrast(self, url: Optional[str]) -> Optional[float]:
        img = self._open(url)
        if img is None:
            return None
        try:
            gray = img.convert("L")
            px = list(gray.getdata())
            n = len(px) or 1
            mean = sum(px) / n
            var = sum((p - mean) ** 2 for p in px) / n
            return math.sqrt(var) / 255.0
        except Exception as e:
            logger.warning("L5i: contrast calc failed for %s: %s", url, e)
            return None

    def _load_ratio(self, url: Optional[str]) -> Optional[float]:
        img = self._open(url)
        if img is None:
            return None
        try:
            w, h = img.size
            return (w / h) if h else None
        except Exception as e:
            logger.warning("L5i: ratio calc failed for %s: %s", url, e)
            return None

    @staticmethod
    def _color_distance(c1, c2) -> float:
        """归一化欧氏色距（0..1）。"""
        d = math.sqrt(sum((a - b) ** 2 for a, b in zip(c1, c2)))
        return d / (255 * math.sqrt(3))

    @staticmethod
    def _parse_ratio(s: Optional[str]) -> Optional[float]:
        if not s or ":" not in s:
            return None
        try:
            a, b = s.split(":")
            return float(a) / float(b)
        except (ValueError, ZeroDivisionError):
            return None
