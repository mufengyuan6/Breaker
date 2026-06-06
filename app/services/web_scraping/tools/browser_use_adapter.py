#!/usr/bin/env python3
"""
Browser-use 适配器 — 第 4 层：LLM 驱动浏览器自动化

核心能力：
1. LLM 驱动浏览器自动化
2. Playwright 底层实现
3. 可复用 Chrome 登录态
4. 多步复杂流程（填表、点击、导航）
5. 每个 Worker 进程独立浏览器实例

何时使用：
- 需要登录后操作
- 需要多步复杂流程
- 页面依赖 JS 渲染与用户交互
"""

from typing import Dict, Any, Optional, List
import logging
import time
import json

logger = logging.getLogger(__name__)


class BrowserUseAdapter:
    """Browser-use 浏览器自动化适配器"""
    
    def __init__(
        self,
        headless: bool = True,
        user_data_dir: Optional[str] = None,
        viewport_width: int = 1440,
        viewport_height: int = 900,
        proxy: Optional[str] = None
    ):
        self.headless = headless
        self.user_data_dir = user_data_dir
        self.viewport = {'width': viewport_width, 'height': viewport_height}
        self.proxy = proxy
        self.browser = None
        self.playwright = None
    
    def _ensure_browser(self):
        """确保浏览器实例已初始化"""
        if not self.browser:
            from playwright.sync_api import sync_playwright
            self.playwright = sync_playwright().start()
            
            launch_args = {}
            if not self.headless:
                # 混搭 - 使用有头模式
                pass
            
            if self.user_data_dir:
                # 使用用户数据目录（复用登录态）
                context = self.playwright.chromium.launch_persistent_context(
                    user_data_dir=self.user_data_dir,
                    headless=self.headless,
                    viewport=self.viewport
                )
                self.context = context
                self.browser = context.browser
            else:
                self.browser = self.playwright.chromium.launch(
                    headless=self.headless,
                    args=[
                        '--no-sandbox',
                        '--disable-setuid-sandbox',
                        '--disable-dev-shm-usage',
                    ]
                )
                self.context = self.browser.new_context(
                    viewport=self.viewport,
                    user_agent=(
                        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                        "AppleWebKit/537.36 (KHTML, like Gecko) "
                        "Chrome/120.0.0.0 Safari/537.36"
                    )
                )
    
    def navigate(self, url: str, wait_until: str = 'networkidle') -> Dict[str, Any]:
        """
        导航到页面
        
        Args:
            url: 目标 URL
            wait_until: 等待条件
        
        Returns:
            页面信息
        """
        self._ensure_browser()
        page = self.context.new_page()
        
        try:
            start_time = time.time()
            
            page.goto(url, wait_until=wait_until, timeout=30000)
            page.wait_for_timeout(2000)
            
            result = {
                'url': page.url,
                'title': page.title(),
                'content': page.content(),
                'viewport': self.viewport,
                'elapsed': time.time() - start_time
            }
            
            logger.info(f"✅ 已导航到: {url} -> {page.title()}")
            return result
        
        finally:
            page.close()
    
    def screenshot(self, url: str, output_path: str) -> str:
        """
        截图
        
        Args:
            url: 目标 URL
            output_path: 截图输出路径
        
        Returns:
            截图路径
        """
        self._ensure_browser()
        page = self.context.new_page()
        
        try:
            page.goto(url, wait_until='networkidle', timeout=30000)
            page.wait_for_timeout(2000)
            page.screenshot(path=output_path, full_page=True)
            logger.info(f"✅ 截图已保存: {output_path}")
            return output_path
        
        finally:
            page.close()
    
    def extract_text(self, url: str, selector: str = 'body') -> Dict[str, Any]:
        """
        提取文本内容
        
        Args:
            url: 目标 URL
            selector: CSS 选择器
        
        Returns:
            提取结果
        """
        self._ensure_browser()
        page = self.context.new_page()
        
        try:
            page.goto(url, wait_until='networkidle', timeout=30000)
            page.wait_for_timeout(2000)
            
            elements = page.query_selector_all(selector)
            
            result = {
                'url': url,
                'title': page.title(),
                'text': page.inner_text(selector) if elements else '',
                'html': page.inner_html(selector) if elements else '',
                'elements_count': len(elements)
            }
            
            logger.info(f"✅ 提取文本完成: {url} ({len(elements)} 个元素)")
            return result
        
        finally:
            page.close()
    
    def execute_js(self, url: str, js_code: str) -> Dict[str, Any]:
        """
        执行 JavaScript
        
        Args:
            url: 目标 URL
            js_code: JavaScript 代码
        
        Returns:
            执行结果
        """
        self._ensure_browser()
        page = self.context.new_page()
        
        try:
            page.goto(url, wait_until='networkidle', timeout=30000)
            page.wait_for_timeout(2000)
            
            result = page.evaluate(js_code)
            
            logger.info(f"✅ JS 执行完成: {url}")
            return {'url': url, 'result': result}
        
        finally:
            page.close()
    
    def close(self):
        """关闭浏览器"""
        if self.browser:
            self.browser.close()
        if self.playwright:
            self.playwright.stop()
        logger.info("🛑 Browser-use 浏览器已关闭")


# 工厂函数
def create_browser_use(**kwargs) -> BrowserUseAdapter:
    """创建 Browser-use 适配器的便捷函数"""
    return BrowserUseAdapter(**kwargs)
