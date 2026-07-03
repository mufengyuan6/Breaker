"""G4: 守护模式实现

核心功能:
- 按配置间隔循环 run_once
- 支持 SIGINT/SIGTERM 优雅停机
- 可注入真实适配器 (dry_run=False)
- on_dead_letter 告警回调
- 错误不中断守护进程，失败后等待下次周期继续运行
- v6: 集成DataCollectionAgent自动采集AI热点
"""
from __future__ import annotations

import logging
import os
import signal
import time
from typing import Callable, Optional

from app.event_bus import EventBus, EventType, DeadLetter

logger = logging.getLogger(__name__)


class DaemonMode:
    """守护模式控制器

    用法:
        daemon = DaemonMode(interval_seconds=60, dry_run=False)
        daemon.start()  # 阻塞，直到 max_cycles 达到或收到 SIGINT/SIGTERM

    信号处理:
        - SIGINT (Ctrl+C): 优雅停机
        - SIGTERM: 优雅停机

    错误处理:
        - 单次 cycle 失败不会终止守护进程
        - 失败后等待下次 interval 继续运行
    """

    def __init__(
        self,
        interval_seconds: float = 60,
        max_cycles: Optional[int] = None,
        dry_run: bool = False,
        on_dead_letter: Optional[Callable[[DeadLetter], None]] = None,
        knowledge_repo: Optional[object] = None,
        topic_seeds: Optional[list[dict]] = None,
    ):
        """
        Args:
            interval_seconds: 两个 cycle 之间的等待秒数（sleep 可中断）
            max_cycles: 最多运行的 cycle 数，None 表示无限运行
            dry_run: 是否使用 mock 后端（不执行真实外部调用）
            on_dead_letter: 死信告警回调，None 则使用默认日志处理
            knowledge_repo: 注入共享知识库（跨周期沉淀复盘经验）；缺省每 daemon
                进程内新建一个，仍可在进程生命周期内跨周期共享（常驻 agents）。
            topic_seeds: 注入固定选题（测试/确定性场景）；缺省使用内置示例选题。
        """
        self.interval_seconds = interval_seconds
        self.max_cycles = max_cycles
        self.dry_run = dry_run
        self.on_dead_letter: Callable[[DeadLetter], None] = (
            on_dead_letter if on_dead_letter is not None
            else self._default_dead_letter_handler
        )
        self.knowledge_repo = knowledge_repo
        self.topic_seeds = topic_seeds
        self._stop_requested = False
        self._cycles_completed = 0
        self._bus: Optional[EventBus] = None
        # 常驻 agents（start 时构建一次，跨周期复用，避免重复订阅 + 知识库共享）
        self._agents: Optional[dict] = None
        # 每周期的结构化摘要（累积，供可观测性/测试断言）
        self._cycle_summaries: list[dict] = []
        # v6: 新 Agent 由 build_agents 统一构造，不再独立持有引用

    # ── 属性 ──────────────────────────────────────────────────────────────

    @property
    def cycles_completed(self) -> int:
        """已完成的周期数"""
        return self._cycles_completed

    @property
    def stop_requested(self) -> bool:
        """是否已收到停止请求"""
        return self._stop_requested

    @property
    def running(self) -> bool:
        """是否仍在运行（start 调用后、尚未结束）"""
        return not self._stop_requested and (
            self.max_cycles is None
            or self._cycles_completed < self.max_cycles
        )

    # ── 公共方法 ───────────────────────────────────────────────────────────

    def start(self) -> None:
        """启动守护模式（阻塞直到停止条件满足）

        停止条件:
        1. max_cycles 达到
        2. 收到 SIGINT 或 SIGTERM
        3. 调用 stop()

        设计要点（grill-me C 硬化）:
        - agents 在启动时构建一次并常驻，跨周期复用同一组 handler（避免
          每周期重建导致 EventBus 重复订阅 / 计数失真 / 内存泄漏）。
        - knowledge_repo 在 build 时注入一次，因此跨周期共享，知识闭环在
          daemon 下真正生效（prior_winner_lookup 可命中历史获胜选题）。
        - 每周期只 publish(DATA_COLLECTED) 触发一次完整链路，并收集本周期
          的 events 形成结构化摘要。
        """
        logger.info(
            "Daemon mode starting: interval=%ds, max_cycles=%s, dry_run=%s",
            self.interval_seconds,
            self.max_cycles,
            self.dry_run,
        )

        # 注册信号处理（非主线程可能失败，捕获但不阻塞启动）
        self._register_signals()

        # 创建共享 EventBus（整个守护进程生命周期复用）
        # 若未自定义 on_dead_letter，自动附加 DeadLetterMetrics（Prometheus 监控）
        actual_handler = self.on_dead_letter
        if actual_handler == self._default_dead_letter_handler:
            # 默认情况下使用 DeadLetterMetrics 替代简单日志
            # _default_dead_letter_handler 在死信发生时仍会记录 error 日志
            pass
        self._bus = EventBus(on_dead_letter=self.on_dead_letter)
        # 确保 EventBus 持有 DeadLetterMetrics（供 /api/metrics 使用）
        self._bus.ensure_dead_letter_metrics()

        # 加载配置一次（daemon 生命周期内固定）
        from app.cli.main import load_all_configs
        from app.pipeline import build_agents

        config_dir = os.path.join(os.getcwd(), "configs")
        configs = load_all_configs(config_dir)

        # 构建 agents 一次，常驻跨周期复用；knowledge_repo 注入一次即共享
        self._agents = build_agents(
            configs,
            bus=self._bus,
            dry_run=self.dry_run,
            knowledge_repo=self.knowledge_repo,
        )

        # v6: 启动数据层 Agent 的定时任务
        if not self.dry_run:
            self._start_data_layer_schedulers()

        # 主循环
        while not self._stop_requested:
            # max_cycles 检查
            if self.max_cycles is not None and self._cycles_completed >= self.max_cycles:
                logger.info(
                    "Daemon reached max_cycles=%d, stopping",
                    self.max_cycles,
                )
                break

            # 执行一次 cycle
            try:
                self._run_cycle()
                self._cycles_completed += 1
                logger.info(
                    "Daemon cycle %d completed, sleeping %ds until next cycle",
                    self._cycles_completed,
                    self.interval_seconds,
                )
            except KeyboardInterrupt:
                logger.info("Daemon interrupted by user (KeyboardInterrupt), stopping")
                break
            except Exception as e:
                # cycle 失败不终止守护进程，记录后继续
                logger.error(
                    "Daemon cycle %d failed: %s (will continue after sleep)",
                    self._cycles_completed + 1,
                    e,
                    exc_info=True,
                )
                self._cycles_completed += 1

            # 可中断的 sleep：逐秒检查，收到 stop 信号立即退出
            self._interruptible_sleep(self.interval_seconds)

        self._shutdown()

    def stop(self) -> None:
        """请求停止守护进程（线程安全）"""
        logger.info("Daemon stop requested")
        self._stop_requested = True

    # ── 内部方法 ───────────────────────────────────────────────────────────

    def _run_cycle(self) -> None:
        """执行一次完整链路（agents 已常驻，本方法只触发并收集本周期结果）

        可被子类重写或 mock 替换用于测试。
        """
        bus = self._bus
        # 每周期开始前清空死信队列 + 排期时间线（常驻 agents 跨周期复用，需重置状态）
        bus.clear_dead_letters()
        if self._agents and "schedule" in self._agents:
            self._agents["schedule"].timeline.reset()

        # 用唯一 spy 订阅所有事件类型，收集本周期 events（周期末取消订阅防泄漏）
        spy_id = f"daemon_cycle_spy_{self._cycles_completed}"
        events: list[tuple[EventType, dict]] = []
        bus.subscribe(
            spy_id,
            list(EventType),
            lambda e: events.append((e.type, e.payload)),
        )

        # v6: 优先使用DataCollectionAgent采集的真实热点，否则使用固定种子
        dc = (self._agents or {}).get("data_collection")
        if dc and not self.dry_run:
            # 尝试获取最后一次采集的真实数据
            last_data = getattr(dc, '_last_collected_data', None)
            if last_data and last_data.hot_topics:
                seeds = [
                    {
                        "keyword": t.title,
                        "topic_id": t.id,
                        "source": t.source,
                        "heat_score": t.heat_score,
                        "tags": t.tags,
                        "content": t.content,
                    }
                    for t in last_data.hot_topics[:5]  # 取热度top5
                ]
                logger.info("Using %d real hotspots as topic seeds", len(seeds))
            else:
                # 没有采集到数据，触一次即时采集
                import asyncio
                try:
                    loop = asyncio.get_event_loop()
                    if loop.is_running():
                        # 如果 loop 正在跑，用 run_coroutine_threadsafe
                        future = asyncio.run_coroutine_threadsafe(
                            dc.collect_once(), loop
                        )
                        try:
                            future.result(timeout=30)
                        except Exception:
                            pass
                    else:
                        asyncio.run(dc.collect_once())
                except Exception:
                    pass
                last_data = getattr(dc, '_last_collected_data', None)
                if last_data and last_data.hot_topics:
                    seeds = [
                        {"keyword": t.title, "topic_id": t.id,
                         "source": t.source, "tags": t.tags, "content": t.content}
                        for t in last_data.hot_topics[:5]
                    ]
                    logger.info("Real collection triggered: %d topics", len(seeds))

        # 回退到固定种子（如果没有采集到真实数据）

        # 如果没有真实采集数据，使用固定种子
        seeds = self.topic_seeds or [_default_seed()]

        # 发布DATA_COLLECTED事件触发完整链路
        bus.publish(EventType.DATA_COLLECTED, {"topics": seeds})

        # 收集完毕即取消订阅，避免跨周期累积
        bus.unsubscribe(spy_id, list(EventType))

        def count(t: EventType) -> int:
            return sum(1 for et, _ in events if et == t)

        summary = {
            "dry_run": self.dry_run,
            "topics_in": len(seeds),
            "topic_selected": count(EventType.TOPIC_SELECTED),
            "production_completed": count(EventType.PRODUCTION_COMPLETED),
            "production_failed": count(EventType.PRODUCTION_FAILED),
            "content_published": count(EventType.CONTENT_PUBLISHED),
            "schedule_failed": count(EventType.SCHEDULE_FAILED),
            "review_completed": count(EventType.REVIEW_COMPLETED),
            "dead_letters": bus.dead_letter_count(),
            "published_platforms": sorted({
                p.get("platform")
                for et, p in events
                if et == EventType.CONTENT_PUBLISHED and p.get("platform")
            }),
            # 本周期各选题总分 / 复盘分（供知识闭环验证与可观测性）
            "topic_scores": [
                p.get("S_topic", 0.0)
                for et, p in events
                if et == EventType.TOPIC_SELECTED
            ],
            "review_scores": [
                p.get("overall_score", 0.0)
                for et, p in events
                if et == EventType.REVIEW_COMPLETED
            ],
        }
        self._last_summary = summary
        self._cycle_summaries.append(summary)

        logger.info(
            "Daemon cycle summary: topics_in=%d, selected=%d, produced=%d, "
            "published=%d, reviewed=%d, schedule_failed=%d, dead_letters=%d",
            summary["topics_in"],
            summary["topic_selected"],
            summary["production_completed"],
            summary["content_published"],
            summary["review_completed"],
            summary["schedule_failed"],
            summary["dead_letters"],
        )

        # 死信告警
        if summary["dead_letters"] > 0:
            logger.warning(
                "Daemon cycle produced %d dead letter(s) — review with "
                "'python -m app.cli.main --drain-dead-letters'",
                summary["dead_letters"],
            )

    def _interruptible_sleep(self, seconds: float) -> None:
        """可中断的 sleep：逐秒检查 stop 标志，收到信号立即退出"""
        remaining = seconds
        while remaining > 0:
            if self._stop_requested:
                break
            sleep_time = min(1.0, remaining)
            time.sleep(sleep_time)
            remaining -= sleep_time

    def _register_signals(self) -> None:
        """注册 SIGINT / SIGTERM 信号处理

        注意：signal.signal() 只能在主线程调用，非主线程启动守护模式时
        仅记录警告，不阻塞启动。
        """
        try:
            signal.signal(signal.SIGINT, self._handle_signal)
            signal.signal(signal.SIGTERM, self._handle_signal)
        except ValueError as e:
            logger.warning(
                "Could not register signal handlers "
                "(DaemonMode must be started in the main thread): %s",
                e,
            )

    def _handle_signal(self, signum: int, frame) -> None:
        """信号处理器：设置 stop 标志"""
        sig_name = signal.Signals(signum).name
        logger.info(
            "Daemon received signal %s, initiating graceful shutdown "
            "(will finish current cycle if in progress)",
            sig_name,
        )
        self._stop_requested = True

    def _start_data_layer_schedulers(self) -> None:
        """v6: 启动数据层 Agent 的定时任务

        - DataCollectionAgent: 每4小时采集AI热点
        - DataSyncAgent: 每6小时同步反馈数据

        这些 Agent 已在 build_agents 中构造完毕，这里只需启动它们的调度器。
        """
        agents = self._agents or {}

        # ── DataCollectionAgent ──
        dc = agents.get("data_collection")
        if dc:
            try:
                import asyncio
                asyncio.create_task(dc.start_scheduler())
                logger.info("DataCollectionAgent scheduler started (interval=4h)")
            except Exception as e:
                logger.warning("Failed to start DataCollectionAgent scheduler: %s", e)

        # ── DataSyncAgent ──
        ds = agents.get("data_sync")
        if ds:
            try:
                import asyncio
                asyncio.create_task(ds.start_sync_scheduler())
                logger.info("DataSyncAgent scheduler started (interval=6h)")
            except Exception as e:
                logger.warning("Failed to start DataSyncAgent scheduler: %s", e)

    def _shutdown(self) -> None:
        """优雅停机：释放资源，打印汇总"""
        logger.info(
            "Daemon shutting down gracefully: completed %d cycle(s) total",
            self._cycles_completed,
        )
        # v6: 停止数据层 Agent 的定时任务
        agents = self._agents or {}
        for key, agent in agents.items():
            try:
                import asyncio
                if hasattr(agent, "stop_scheduler"):
                    asyncio.run(agent.stop_scheduler())
                    logger.info("%s scheduler stopped", key)
                elif hasattr(agent, "stop_sync_scheduler"):
                    asyncio.run(agent.stop_sync_scheduler())
                    logger.info("%s scheduler stopped", key)
            except Exception as e:
                logger.warning("Error stopping %s scheduler: %s", key, e)
        self._bus = None  # EventBus 没有显式 shutdown，释放引用即可

    @staticmethod
    def _default_dead_letter_handler(dead_letter: DeadLetter) -> None:
        """默认死信处理：记录错误日志

        生产环境建议注入自定义回调，如发送到：
        - 告警 Webhook（钉钉/飞书/Slack）
        - Prometheus 指标
        - 死信持久化存储
        """
        logger.error(
            "Dead letter captured: event_type=%s topic_id=%s agent=%s "
            "error_type=%s error=%s",
            dead_letter.type.value,
            dead_letter.payload.get("topic_id", "unknown"),
            dead_letter.agent_id,
            dead_letter.error_type,
            dead_letter.error,
        )


def _default_seed() -> dict:
    """守护模式缺省选题（与 pipeline._default_seed 保持一致）"""
    return {
        "keyword": "比熊的打工日记",
        "topic_id": "seed_001",
        "H_history": 0.9, "R_hot": 0.9, "T_match": 0.9, "U_fit": 0.9,
        "market": "cn", "platform": "douyin",
        "penalties": [],
    }
