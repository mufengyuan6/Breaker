#!/usr/bin/env python3
"""
Agent-reach 适配器 — 第 2 层：社媒 API 标准化访问

核心能力：
1. 15+ 社媒平台标准化 API 访问
2. 数据结构化程度高
3. 比浏览器渲染快得多

支持平台：
- 小红书、X、抖音、YouTube、B站、Reddit、公众号等

何时使用：
- 用户需要社媒数据（评论、帖子、用户信息）
- 需要标准化 API 而非浏览器渲染
"""

from typing import Dict, Any, Optional, List
import logging
import subprocess
import json
import time

logger = logging.getLogger(__name__)


class AgentReachAdapter:
    """Agent-reach CLI 适配器"""
    
    # 平台名到 CLI 参数的映射
    PLATFORM_MAP = {
        '小红书': 'xhs', 'xhs': 'xhs',
        'X': 'twitter', 'twitter': 'twitter',
        '抖音': 'douyin', 'douyin': 'douyin',
        'YouTube': 'youtube', 'youtube': 'youtube',
        'B站': 'bilibili', 'bilibili': 'bilibili',
        'Reddit': 'reddit', 'reddit': 'reddit',
        '公众号': 'wechat', 'Facebook': 'facebook', 'facebook': 'facebook',
        'Instagram': 'instagram', 'instagram': 'instagram',
        'TikTok': 'tiktok', 'tiktok': 'tiktok',
        '知乎': 'zhihu', 'zhihu': 'zhihu',
        'LinkedIn': 'linkedin', 'linkedin': 'linkedin',
        '微博': 'weibo', 'weibo': 'weibo',
    }

    def __init__(self, cli_path: str = 'agent-reach'):
        self.cli_path = cli_path

    def _map_platform(self, platform: str) -> str:
        """将中文/常用平台名映射为 CLI 参数"""
        if not platform:
            return 'unknown'
        return self.PLATFORM_MAP.get(platform, platform)

    def _extract_post_ids_from_urls(self, urls: List[str], platform: str) -> List[str]:
        """从 URL 列表中提取帖子/视频 ID"""
        ids = []
        patterns = {
            'xhs': r'/explore/([a-f0-9]+)|/note/(\d+)',
            'twitter': r'/status/(\d+)',
            'douyin': r'/video/(\d+)|/note/(\d+)',
            'youtube': r'v=([\w-]+)',
            'bilibili': r'/video/(BV[\w]+)',
            'reddit': r'/comments/([\w]+)',
        }
        import re
        mapped = self._map_platform(platform)
        pattern = patterns.get(mapped, r'/([a-zA-Z0-9_-]{8,})')
        for url in urls:
            match = re.search(pattern, url)
            if match:
                post_id = next(g for g in match.groups() if g)
                ids.append(post_id)
        return ids

    def search(self, platform: str, query: str, **kwargs) -> Dict[str, Any]:
        """
        在社媒平台搜索
        
        Args:
            platform: 平台名称（xhs/twitter/douyin/youtube/bilibili/reddit）
            query: 搜索关键词
            **kwargs: 额外参数（如 max_results, date_from 等）
        
        Returns:
            搜索结果的标准化格式
        """
        logger.info(f"📱 Agent-reach 搜索: {platform} {query}")
        
        cmd = [self.cli_path, platform, 'search', query]
        if kwargs:
            for key, value in kwargs.items():
                cmd.extend([f'--{key}', str(value)])
        
        return self._run_command(cmd, 'search')
    
    def get_user(self, platform: str, user_id: str) -> Dict[str, Any]:
        """
        获取用户信息
        
        Args:
            platform: 平台名称
            user_id: 用户 ID
        
        Returns:
            用户信息的标准化格式
        """
        logger.info(f"📱 Agent-reach 获取用户: {platform} {user_id}")
        
        cmd = [self.cli_path, platform, 'user', user_id]
        return self._run_command(cmd, 'user')
    
    def get_posts(self, platform: str, post_ids: List[str]) -> List[Dict[str, Any]]:
        """
        获取帖子
        
        Args:
            platform: 平台名称
            post_ids: 帖子 ID 列表
        
        Returns:
            帖子列表
        """
        logger.info(f"📱 Agent-reach 获取帖子: {platform} {len(post_ids)} 条")
        
        results = []
        for post_id in post_ids:
            cmd = [self.cli_path, platform, 'post', post_id]
            result = self._run_command(cmd, 'post')
            results.append(result)
        
        return results
    
    def get_comments(self, platform: str, post_id: str, max_results: int = 50) -> Dict[str, Any]:
        """
        获取帖子评论
        
        Args:
            platform: 平台名称
            post_id: 帖子 ID
            max_results: 最大结果数
        
        Returns:
            评论列表
        """
        logger.info(f"📱 Agent-reach 获取评论: {platform} {post_id}")
        
        cmd = [
            self.cli_path, platform, 'comments', post_id,
            '--max', str(max_results)
        ]
        return self._run_command(cmd, 'comments')
    
    def _run_command(self, cmd: list, task_type: str) -> Dict[str, Any]:
        """
        执行 Agent-reach CLI 命令
        
        Args:
            cmd: 命令列表
            task_type: 任务类型
        
        Returns:
            命令输出
        """
        start_time = time.time()
        
        try:
            result = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=60
            )
            
            elapsed = time.time() - start_time
            
            if result.returncode == 0:
                try:
                    data = json.loads(result.stdout)
                except json.JSONDecodeError:
                    data = {'raw': result.stdout}
                
                logger.info(f"✅ Agent-reach {task_type} 成功 ({elapsed:.1f}s)")
                return {
                    'success': True,
                    'data': data,
                    'platform': cmd[1] if len(cmd) > 1 else 'unknown',
                    'elapsed': elapsed
                }
            else:
                logger.error(f"❌ Agent-reach {task_type} 失败: {result.stderr}")
                return {
                    'success': False,
                    'error': result.stderr,
                    'platform': cmd[1] if len(cmd) > 1 else 'unknown',
                    'elapsed': elapsed
                }
        
        except subprocess.TimeoutExpired:
            logger.error(f"❌ Agent-reach {task_type} 超时")
            return {
                'success': False,
                'error': 'timeout',
                'platform': cmd[1] if len(cmd) > 1 else 'unknown',
                'elapsed': time.time() - start_time
            }
        
        except FileNotFoundError:
            logger.warning("⚠️ Agent-reach 未安装，执行 pip install agent-reach")
            return {
                'success': False,
                'error': 'agent-reach not installed. Run: pip install agent-reach',
                'platform': cmd[1] if len(cmd) > 1 else 'unknown',
                'elapsed': time.time() - start_time
            }


# 工厂函数
def create_agent_reach(**kwargs) -> AgentReachAdapter:
    """创建 Agent-reach 适配器的便捷函数"""
    return AgentReachAdapter(**kwargs)
