import json
import logging
import random
import time
from pathlib import Path

from openai import APIConnectionError, APITimeoutError, RateLimitError


def log(logger, level, node, config, message) -> None:
    thread_id = config.get("configurable", {}).get("thread_id", "unknown")
    logger.log(level, message, extra={"node": node, "thread_id": thread_id})


def build_logger(name: str, log_file_path) -> tuple[logging.Logger, logging.FileHandler]:
    logger = logging.getLogger(name)
    logger.setLevel(logging.DEBUG)
    file_handler = logging.FileHandler(Path(log_file_path), encoding="utf-8")
    file_handler.setFormatter(logging.Formatter(
        "%(asctime)s.%(msecs)03d | %(levelname)s | %(node)s | %(thread_id)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    ))
    logger.addHandler(file_handler)
    logger.propagate = False
    return logger, file_handler


_RETRYABLE_ERRORS = (APIConnectionError, APITimeoutError, RateLimitError)
_RETRY_DELAYS = [2, 4, 8]


def invoke_with_retry(llm, prompt: str, logger, node: str, config):
    for attempt, delay in enumerate(_RETRY_DELAYS):
        try:
            return llm.invoke(prompt).content
        except _RETRYABLE_ERRORS as e:
            wait = delay + random.uniform(0, 1)
            log(
                logger, logging.WARNING, node, config,
                f"第{attempt + 1}次重试，异常类名={type(e).__name__}，等待{wait:.1f}秒",
            )
            time.sleep(wait)
    return llm.invoke(prompt).content


def read_cache(key: str, cache_file, logger, node: str, config) -> str | None:
    cache_file = Path(cache_file)
    if not cache_file.exists():
        return None
    try:
        with open(cache_file, "r", encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, json.JSONDecodeError) as e:
        log(logger, logging.WARNING, node, config, f"缓存文件读取失败，当作未命中，异常类名={type(e).__name__}")
        return None
    if not isinstance(data, dict):
        log(logger, logging.WARNING, node, config, "缓存文件内容不是字典，当作未命中")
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
        log(logger, logging.WARNING, node, config, f"缓存写入失败，异常类名={type(e).__name__}")
