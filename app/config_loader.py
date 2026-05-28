"""共享配置加载器 — 支持环境变量展开

问题: configs/api_keys.yaml 里用 `yunwu_api_key: "${YUNWU_API_KEY}"` 占位，
但 yaml.safe_load 不会展开，导致即使设置了环境变量也读到字面占位符。
本模块递归展开 ${VAR}/$VAR，让密钥从环境注入（fail-closed：未设置的变量保留
原样 "${VAR}"，避免静默拿到空串）。
"""
from __future__ import annotations

import logging
import os
from typing import Any

import yaml

logger = logging.getLogger(__name__)


def expand_env(obj: Any) -> Any:
    """递归展开嵌套 dict/list/str 中的 ${VAR} 与 $VAR。"""
    if isinstance(obj, dict):
        return {k: expand_env(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [expand_env(v) for v in obj]
    if isinstance(obj, str):
        return os.path.expandvars(obj)
    return obj


def load_config_dir(config_dir: str, expand: bool = True) -> dict:
    """加载目录下所有 *.yaml 为 {name: data}。"""
    if not os.path.isdir(config_dir):
        logger.warning("Config directory not found: %s", config_dir)
        return {}
    configs: dict = {}
    for fname in sorted(os.listdir(config_dir)):
        if not fname.endswith(".yaml"):
            continue
        path = os.path.join(config_dir, fname)
        name = fname[: -len(".yaml")]
        try:
            with open(path, encoding="utf-8") as f:
                data = yaml.safe_load(f) or {}
            if expand and isinstance(data, (dict, list, str)):
                data = expand_env(data)
            configs[name] = data
        except Exception as e:
            logger.warning("Failed to load %s: %s", path, e)
            configs[name] = {}
    logger.info("Loaded %d config files from %s (expand_env=%s)", len(configs), config_dir, expand)
    return configs


def load_single(path: str, expand: bool = True) -> dict:
    """加载单个 yaml 文件。"""
    try:
        with open(path, encoding="utf-8") as f:
            data = yaml.safe_load(f) or {}
        if expand and isinstance(data, (dict, list, str)):
            data = expand_env(data)
        return data
    except Exception as e:
        logger.warning("Failed to load %s: %s", path, e)
        return {}
