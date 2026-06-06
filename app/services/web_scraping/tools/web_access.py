#!/usr/bin/env python3
"""
Web-access 工具 — 第 1 层：轻量联网

核心能力：
1. 多后端自动择优（curl → WebFetch → CDP → 搜索）
2. 公开页面优先，最省资源
3. 支持 HTTP/HTTPS 协议

何时使用：
- 页面不需要登录
- 不需要 JS 渲染
- 只需要简单的页面内容
"""

from typing import Dict, Any, Optional, List
import logging
import time
import requests
from bs4 import BeautifulSoup

logger = logging.getLogger(__name__)

class WebAccess:
    """Web-access 轻量联网工具"""
    
    def __init__(self, timeout: int = 30, user_agent: Optional[str] = None):
        self.timeout = timeout
        self.user_agent = user_agent or (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/120.0.0.0 Safari/537.36"
        )
        self.session = requests.Session()
        self.session.headers.update({"User-Agent": self.user_agent})
    
    def fetch(self, url: str, method: str = 'GET', **kwargs) -> Dict[str, Any]:
        """
        获取页面内容
        
        Args:
            url: 目标 URL
            method: HTTP 方法（GET/POST）
            **kwargs: 额外参数
        
        Returns:
            {
                'url': str,
                'html': str,
                'title': str,
                'text': str,
                'status_code': int,
                'headers': dict,
                'success': bool,
                'error': Optional[str]
            }
        """
        start_time = time.time()
        
        try:
            response = self.session.request(
                method=method,
                url=url,
                timeout=self.timeout,
                allow_redirects=True,
                **kwargs
            )
            
            result = {
                'url': response.url,
                'html': response.text,
                'status_code': response.status_code,
                'headers': dict(response.headers),
                'success': response.status_code == 200,
                'elapsed': time.time() - start_time,
                'error': None if response.status_code == 200 else f"HTTP {response.status_code}"
            }
            
            # 提取标题
            try:
                soup = BeautifulSoup(response.text, 'html.parser')
                title_tag = soup.find('title')
                result['title'] = title_tag.get_text(strip=True) if title_tag else ''
                result['text'] = soup.get_text(separator='\n', strip=True)
            except Exception:
                result['title'] = ''
                result['text'] = ''
            
            logger.info(f"✅ Web-access 获取成功: {url} ({response.status_code})")
            return result
        
        except requests.RequestException as e:
            logger.error(f"❌ Web-access 获取失败: {url} - {e}")
            return {
                'url': url,
                'html': '',
                'title': '',
                'text': '',
                'status_code': 0,
                'headers': {},
                'success': False,
                'error': str(e),
                'elapsed': time.time() - start_time
            }
    
    def fetch_batch(
        self,
        urls: List[str],
        max_concurrent: int = 3
    ) -> List[Dict[str, Any]]:
        """批量获取多个页面"""
        results = []
        from concurrent.futures import ThreadPoolExecutor, as_completed
        
        with ThreadPoolExecutor(max_workers=max_concurrent) as executor:
            futures = {
                executor.submit(self.fetch, url): url
                for url in urls
            }
            
            for future in as_completed(futures):
                url = futures[future]
                try:
                    result = future.result()
                    results.append(result)
                except Exception as e:
                    results.append({
                        'url': url, 'success': False, 'error': str(e)
                    })
        
        # 按原始顺序排序
        url_order = {url: i for i, url in enumerate(urls)}
        results.sort(key=lambda r: url_order.get(r.get('url', ''), 0))
        
        return results
    
    def fetch_markdown(self, url: str, rich: bool = True) -> str:
        """
        获取页面并转为 Markdown。

        v2.1 升级：rich=True 时优先使用 markdownify 库（表格/代码块/嵌套列表等完整转换），
        未安装时自动回退到内置简化转换。

        Args:
            url: 目标 URL
            rich: True 使用 markdownify（需安装），False 使用内置简化转换
        """
        result = self.fetch(url)
        if not result['success']:
            return f"❌ 获取失败: {result['error']}"

        html = result['html']
        soup = BeautifulSoup(html, 'html.parser')

        # 移除不需要的标签
        for tag in soup(['script', 'style', 'nav', 'footer', 'header', 'aside']):
            tag.decompose()

        # 尝试 markdownify（完整转换）
        if rich:
            try:
                from markdownify import markdownify as md
                md_content = md(
                    str(soup),
                    heading_style='ATX',       # # Heading 风格
                    bullets='-',               # 无序列表 -
                    strip=['script', 'style'],
                    convert=['table', 'img', 'code', 'pre'],
                )
                if md_content and len(md_content.strip()) > 50:
                    return f"# {result['title']}\n\n{md_content}"
            except ImportError:
                logger.debug("markdownify 未安装，使用内置简化转换")
            except Exception as e:
                logger.debug(f"markdownify 转换失败: {e}，回退内置")

        # Fallback: 内置简化转换（原有逻辑）
        return self._simple_markdown(soup, result['title'])

    @staticmethod
    def _simple_markdown(soup: BeautifulSoup, title: str) -> str:
        """内置简化 HTML→Markdown 转换（零依赖 fallback）"""
        lines = [f"# {title}\n"]

        for element in soup.find_all(['h1', 'h2', 'h3', 'h4', 'h5', 'h6',
                                      'p', 'li', 'a', 'blockquote', 'pre',
                                      'table', 'img']):
            if element.name in ['h1', 'h2', 'h3', 'h4', 'h5', 'h6']:
                level = int(element.name[1])
                text = element.get_text(strip=True)
                if text:
                    lines.append(f"{'#' * level} {text}\n")
            elif element.name == 'li':
                text = element.get_text(strip=True)
                if text:
                    lines.append(f"- {text}")
            elif element.name == 'a':
                text = element.get_text(strip=True)
                href = element.get('href', '')
                if text:
                    lines.append(f"[{text}]({href})")
            elif element.name == 'blockquote':
                text = element.get_text(strip=True)
                if text:
                    lines.append(f"> {text}\n")
            elif element.name == 'pre':
                code = element.get_text()
                if code.strip():
                    lines.append(f"```\n{code}\n```\n")
            elif element.name == 'table':
                # 极简表格转换
                rows = element.find_all('tr')
                if rows:
                    for row in rows[:20]:  # 最多 20 行
                        cells = row.find_all(['td', 'th'])
                        line = '| ' + ' | '.join(c.get_text(strip=True) for c in cells) + ' |'
                        lines.append(line)
                    lines.append('')
            elif element.name == 'img':
                alt = element.get('alt', '')
                src = element.get('src', '')
                if src:
                    lines.append(f'![{alt}]({src})')
            else:
                text = element.get_text(strip=True)
                if text:
                    lines.append(f"{text}\n")

        return '\n'.join(lines)


# 工厂函数
def create_web_access(**kwargs) -> WebAccess:
    """创建 Web-access 实例的便捷函数"""
    return WebAccess(**kwargs)
