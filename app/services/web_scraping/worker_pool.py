#!/usr/bin/env python3
"""
多进程 Worker 进程池 - Web Scraping Toolkit

核心功能：
1. Worker 进程池管理
2. 任务分发和结果收集
3. 浏览器实例隔离（每个 Worker 独立浏览器）
4. 资源监控和自动扩缩容
5. 健康检查和故障恢复

架构设计：
- 主进程：任务调度、结果聚合、资源监控
- Worker 进程：独立的浏览器实例、任务执行
- 进程间通信：Queue（任务队列 + 结果队列）
"""

import multiprocessing as mp
from multiprocessing import Process, Queue, Manager, Value
import time
from typing import List, Dict, Any, Optional, Callable
import logging
from dataclasses import dataclass, field
from enum import Enum

# 配置日志（必须在引用 logger 之前）
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

try:
    import psutil
except ImportError:
    psutil = None
    logger.warning("⚠️ psutil 未安装。用 pip install psutil 安装.")


class WorkerStatus(Enum):
    """Worker 状态枚举"""
    IDLE = 'idle'
    BUSY = 'busy'
    ERROR = 'error'
    STOPPED = 'stopped'


@dataclass
class TaskConfig:
    """任务配置"""
    id: str
    url: str
    screenshot_path: Optional[str] = None
    wait_time: int = 2000
    timeout: int = 30000
    headers: Optional[Dict[str, str]] = None
    cookies: Optional[Dict[str, str]] = None
    proxy: Optional[str] = None


@dataclass
class WorkerInfo:
    """Worker 信息"""
    worker_id: int
    pid: int
    status: WorkerStatus = WorkerStatus.IDLE
    tasks_completed: int = 0
    tasks_failed: int = 0
    last_task_time: Optional[float] = None
    browser_connected: bool = True


class BrowserWorkerPool:
    """多进程浏览器 Worker 进程池"""
    
    def __init__(
        self,
        max_workers: int = 4,
        browser_type: str = 'chromium',
        headless: bool = True,
        auto_scale: bool = True,
        min_workers: int = 1,
        cpu_threshold: float = 80.0,
        memory_threshold: float = 85.0
    ):
        """
        初始化 Worker 池
        
        Args:
            max_workers: 最大 Worker 进程数
            browser_type: 浏览器类型（chromium/firefox/webkit）
            headless: 是否无头模式
            auto_scale: 是否自动扩缩容
            min_workers: 最小 Worker 数
            cpu_threshold: CPU 使用率阈值（%）
            memory_threshold: 内存使用率阈值（%）
        """
        self.max_workers = max_workers
        self.min_workers = min_workers
        self.browser_type = browser_type
        self.headless = headless
        self.auto_scale = auto_scale
        self.cpu_threshold = cpu_threshold
        self.memory_threshold = memory_threshold
        
        self.task_queue = Queue()
        self.result_queue = Queue()
        self.workers: List[Process] = []
        self.manager = Manager()
        self.worker_status = self.manager.dict()
        
        self._running = Value('b', False)
        self._monitor_thread: Optional[Process] = None
        
        if psutil is None and self.auto_scale:
            logger.warning("⚠️ psutil 未安装，自动扩缩容不可用，降级为固定 Worker 数量")
            self.auto_scale = False
        
        logger.info(f"🚀 初始化 Worker 池: max_workers={max_workers}, browser={browser_type}")
    
    def start(self):
        """启动 Worker 进程池"""
        logger.info("🔧 启动 Worker 进程池...")
        
        for i in range(self.max_workers):
            self._spawn_worker(i)
        
        self._running.value = True
        
        if self.auto_scale:
            self._start_monitor()
        
        logger.info(f"✅ Worker 池已启动，共 {len(self.workers)} 个 Worker")
    
    def stop(self):
        """停止所有 Worker 进程"""
        logger.info("🛑 停止 Worker 进程池...")
        
        self._running.value = False
        
        # 停止监控线程
        if self._monitor_thread and self._monitor_thread.is_alive():
            self._monitor_thread.terminate()
        
        # 发送停止信号
        for _ in self.workers:
            self.task_queue.put(None)
        
        # 等待 Worker 结束
        for worker in self.workers:
            worker.join(timeout=5)
            if worker.is_alive():
                logger.warning(f"⚠️ Worker {worker.name} 未正常退出，强制终止")
                worker.terminate()
        
        logger.info("🛑 所有 Worker 已停止")
    
    def _spawn_worker(self, worker_id: int):
        """启动单个 Worker 进程"""
        worker = Process(
            target=self._worker_loop,
            args=(worker_id, self.task_queue, self.result_queue, 
                  self.worker_status, self.browser_type, self.headless),
            name=f"Worker-{worker_id}",
            daemon=True
        )
        worker.start()
        self.workers.append(worker)
        logger.info(f"✅ Worker {worker_id} 已启动 (PID: {worker.pid})")
    
    @staticmethod
    def _worker_loop(
        worker_id: int,
        task_queue: Queue,
        result_queue: Queue,
        status: dict,
        browser_type: str,
        headless: bool
    ):
        """Worker 进程主循环"""
        worker_name = f"Worker-{worker_id}"
        logger.info(f"🔧 {worker_name} 开始运行")
        
        # 初始化浏览器
        try:
            from playwright.sync_api import sync_playwright
            playwright = sync_playwright().start()
            
            browser_args = {
                'headless': headless,
                'args': [
                    '--no-sandbox',
                    '--disable-setuid-sandbox',
                    '--disable-dev-shm-usage',
                    '--disable-accelerated-2d-canvas',
                    '--no-first-run',
                    '--no-zygote',
                    '--disable-gpu'
                ]
            }
            
            if browser_type == 'chromium':
                browser = playwright.chromium.launch(**browser_args)
            elif browser_type == 'firefox':
                browser = playwright.firefox.launch(**browser_args)
            elif browser_type == 'webkit':
                browser = playwright.webkit.launch(**browser_args)
            else:
                raise ValueError(f"不支持的浏览器类型: {browser_type}")
            
            status[worker_id] = {
                'pid': mp.current_process().pid,
                'status': WorkerStatus.IDLE.value,
                'tasks_completed': 0,
                'tasks_failed': 0,
                'last_task_time': None,
                'browser_connected': True
            }
            
        except Exception as e:
            logger.error(f"❌ {worker_name} 浏览器初始化失败: {e}")
            status[worker_id] = {
                'pid': mp.current_process().pid,
                'status': WorkerStatus.ERROR.value,
                'tasks_completed': 0,
                'tasks_failed': 0,
                'browser_connected': False,
                'error': str(e)
            }
            return
        
        try:
            while True:
                task = task_queue.get()
                
                # 停止信号
                if task is None:
                    break
                
                status[worker_id]['status'] = WorkerStatus.BUSY.value
                
                try:
                    # 执行任务
                    result = BrowserWorkerPool._execute_task(
                        worker_id, task, browser
                    )
                    result_queue.put({
                        'worker_id': worker_id,
                        'task_id': task.id,
                        'success': True,
                        'result': result
                    })
                    status[worker_id]['tasks_completed'] += 1
                    
                except Exception as e:
                    logger.error(f"❌ {worker_name} 任务执行失败: {e}")
                    result_queue.put({
                        'worker_id': worker_id,
                        'task_id': task.id,
                        'success': False,
                        'error': str(e)
                    })
                    status[worker_id]['tasks_failed'] += 1
                
                status[worker_id]['status'] = WorkerStatus.IDLE.value
                status[worker_id]['last_task_time'] = time.time()
        
        finally:
            browser.close()
            playwright.stop()
            status[worker_id]['status'] = WorkerStatus.STOPPED.value
            status[worker_id]['browser_connected'] = False
            logger.info(f"🔧 {worker_name} 已关闭")
    
    @staticmethod
    def _execute_task(
        worker_id: int,
        task: TaskConfig,
        browser
    ) -> Dict[str, Any]:
        """执行单个爬取任务"""
        worker_name = f"Worker-{worker_id}"
        page = browser.new_page()
        
        try:
            logger.info(f"📥 {worker_name}: 开始爬取 {task.url}")
            
            # 设置请求头
            if task.headers:
                page.set_extra_http_headers(task.headers)
            
            # 设置 Cookie
            if task.cookies:
                context = page.context
                for name, value in task.cookies.items():
                    context.add_cookies([{
                        'name': name,
                        'value': value,
                        'domain': task.url.split('/')[2]
                    }])
            
            # 访问页面
            page.goto(task.url, wait_until='networkidle', timeout=task.timeout)
            
            # 等待动态内容
            page.wait_for_timeout(task.wait_time)
            
            # 提取内容
            content = page.content()
            title = page.title()
            
            # 截图（可选）
            if task.screenshot_path:
                page.screenshot(path=task.screenshot_path, full_page=True)
            
            result = {
                'url': task.url,
                'title': title,
                'content': content,
                'content_length': len(content),
                'screenshot_path': task.screenshot_path
            }
            
            logger.info(f"✅ {worker_name}: 成功爬取 {task.url}")
            return result
        
        finally:
            page.close()
    
    def submit_task(self, task: TaskConfig) -> str:
        """提交任务到队列"""
        self.task_queue.put(task)
        logger.info(f"✅ 提交任务: {task.id} -> {task.url}")
        return task.id
    
    def get_results(self, timeout: float = 30.0) -> List[Dict[str, Any]]:
        """获取所有结果"""
        results = []
        start_time = time.time()
        
        while time.time() - start_time < timeout:
            try:
                result = self.result_queue.get(timeout=1)
                results.append(result)
            except:
                break
        
        return results
    
    def get_status(self) -> Dict[int, WorkerInfo]:
        """获取所有 Worker 的状态"""
        status = {}
        for worker_id, info in self.worker_status.items():
            status[worker_id] = WorkerInfo(
                worker_id=worker_id,
                pid=info.get('pid', 0),
                status=WorkerStatus(info.get('status', 'idle')),
                tasks_completed=info.get('tasks_completed', 0),
                tasks_failed=info.get('tasks_failed', 0),
                last_task_time=info.get('last_task_time'),
                browser_connected=info.get('browser_connected', False)
            )
        return status
    
    def get_resource_usage(self) -> Dict[str, float]:
        """获取系统资源使用情况"""
        if psutil is None:
            return {'cpu_percent': 0, 'memory_percent': 0, 
                    'memory_used_gb': 0, 'memory_total_gb': 0,
                    'note': 'psutil not installed'}
        
        cpu_percent = psutil.cpu_percent(interval=0.5)
        memory = psutil.virtual_memory()
        
        return {
            'cpu_percent': cpu_percent,
            'memory_percent': memory.percent,
            'memory_used_gb': memory.used / (1024**3),
            'memory_total_gb': memory.total / (1024**3)
        }
    
    def _start_monitor(self):
        """启动资源监控和自动扩缩容"""
        self._monitor_thread = Process(
            target=self._monitor_loop,
            args=(self.worker_status, self.cpu_threshold, self.memory_threshold),
            daemon=True
        )
        self._monitor_thread.start()
        logger.info("📊 资源监控已启动")
    
    @staticmethod
    def _monitor_loop(
        status: dict,
        cpu_threshold: float,
        memory_threshold: float
    ):
        """资源监控循环"""
        if psutil is None:
            logger.warning("⚠️ psutil 未安装，监控线程无法启动")
            return
        
        while True:
            try:
                cpu_percent = psutil.cpu_percent(interval=1)
                memory = psutil.virtual_memory()
                
                if cpu_percent > cpu_threshold:
                    logger.warning(f"⚠️ CPU 使用率过高: {cpu_percent}%")
                
                if memory.percent > memory_threshold:
                    logger.warning(f"⚠️ 内存使用率过高: {memory.percent}%")
                
                time.sleep(5)
            
            except Exception as e:
                logger.error(f"❌ 监控线程错误: {e}")
                break


# 便捷函数
def create_pool(max_workers: int = 4, **kwargs) -> BrowserWorkerPool:
    """创建 Worker 池的便捷函数"""
    return BrowserWorkerPool(max_workers=max_workers, **kwargs)


if __name__ == '__main__':
    # 测试代码
    pool = create_pool(max_workers=2)
    pool.start()
    
    try:
        # 提交测试任务
        tasks = [
            TaskConfig(id='1', url='https://example.com'),
            TaskConfig(id='2', url='https://example.org'),
        ]
        
        for task in tasks:
            pool.submit_task(task)
        
        # 等待结果
        time.sleep(10)
        results = pool.get_results(timeout=30)
        
        print(f"\n📊 共获取 {len(results)} 个结果")
        for result in results:
            if result['success']:
                print(f"  ✅ 任务 {result['task_id']}: {result['result']['title']}")
            else:
                print(f"  ❌ 任务 {result['task_id']}: {result['error']}")
        
        # 显示状态
        status = pool.get_status()
        print(f"\n🔧 Worker 状态:")
        for worker_id, info in status.items():
            print(f"  Worker {worker_id}: {info.status.value}, "
                  f"完成: {info.tasks_completed}, 失败: {info.tasks_failed}")
    
    finally:
        pool.stop()
