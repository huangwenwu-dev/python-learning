import json
import logging
from pathlib import Path


def _log(logger, level, node, config, message) -> None:
    thread_id = config.get("configurable", {}).get("thread_id", "unknown")
    logger.log(level, message, extra={"node": node, "thread_id": thread_id})


def read_cache(key: str, cache_file, logger, node: str, config) -> str | None:
    cache_file = Path(cache_file)
    if not cache_file.exists():
        return None
    try:
        with open(cache_file, "r", encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, json.JSONDecodeError) as e:
        _log(logger, logging.WARNING, node, config, f"缓存文件读取失败，当作未命中，异常类名={type(e).__name__}")
        return None
    if not isinstance(data, dict):
        _log(logger, logging.WARNING, node, config, "缓存文件内容不是字典，当作未命中")
        return None
    return data.get(key)


def write_cache(key: str, value: str, cache_file, logger, node: str, config) -> None:
    cache_file = Path(cache_file)
    try:
        cache_file.parent.mkdir(exist_ok=True)
        data = {}
        if cache_file.exists():
            try:
                with open(cache_file, "r", encoding="utf-8") as f:
                    loaded = json.load(f)
                if isinstance(loaded, dict):
                    data = loaded
            except (OSError, json.JSONDecodeError):
                data = {}
        data[key] = value
        with open(cache_file, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
    except OSError as e:
        _log(logger, logging.WARNING, node, config, f"缓存写入失败，异常类名={type(e).__name__}")
