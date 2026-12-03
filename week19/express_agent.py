import logging
import time
from pathlib import Path
from typing import Annotated, TypedDict
from operator import add
from langchain_core.runnables import RunnableConfig
from langgraph.graph import StateGraph, START, END
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import interrupt, Command
from dotenv import load_dotenv
from langchain.chat_models import init_chat_model
from openai import AuthenticationError, APIConnectionError, APITimeoutError, RateLimitError
from pydantic import BaseModel, Field, ValidationError, field_validator

from utils import (
    build_logger as _utils_build_logger,
    invoke_with_retry as _utils_invoke_with_retry,
    log as _utils_log,
    read_cache as _utils_read_cache,
    write_cache as _utils_write_cache,
)

# ========== 套模板的人集中改这几行 ==========
AGENT_NAME = "express_agent"
LOG_FILE = Path(__file__).resolve().parent / "logs" / "express.log"
CACHE_ENABLED = False
CACHE_FILE = Path(__file__).resolve().parent / "cache" / "template_cache.json"
PROMPT_VERSION = "v1"
# ============================================

load_dotenv()
# max_retries=0：关掉模型客户端（openai SDK）自带的重试，只用 _invoke_with_retry 这一层
llm = init_chat_model("deepseek-v4-pro", model_provider="deepseek", max_retries=0, timeout=60)

LOG_FILE.parent.mkdir(exist_ok=True)

logger, _file_handler = _utils_build_logger(AGENT_NAME, LOG_FILE)  # 文件默认 mode="a"，接着写不覆盖


# 投单安检门：graph.invoke 之前先校验投单
class AgentRequest(BaseModel):
    waybill_no: str

    @field_validator("waybill_no")
    @classmethod
    def _waybill_no_not_blank(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("快递单号不能为空")
        return v


def validate_request(payload: dict) -> dict | None:
    try:
        req = AgentRequest(**payload)
    except ValidationError as e:
        first = e.errors()[0]
        field = first["loc"][0] if first["loc"] else "?"
        raw = payload.get(field, "（未提供）")
        message = {"waybill_no": "请先输入快递单号"}.get(field, "投单格式不对")
        logger.warning(
            f"投单校验不通过：字段={field}，问题={first['type']}，原值={raw!r}",
            extra={"node": "entry_check", "thread_id": "-"},
        )
        print(f"✗ {message}")
        return None
    return {"waybill_no": req.waybill_no}


def _cache_key(waybill_no: str, prepared: str) -> str:
    return f"{PROMPT_VERSION}|{waybill_no}|{prepared}"


def _log(level: int, node: str, config: RunnableConfig, message: str) -> None:
    _utils_log(logger, level, node, config, message)


# ① 单子长什么样
class AgentState(TypedDict):
    waybill_no: str    # 投单时给的快递单号
    prepared: str      # prepare 交，给调模型用的中间结果
    answer: str        # 调模型交，这是主管要审批的内容
    decision: str      # ask_supervisor 交
    error: str         # 调模型失败时交，成功不交
    logs: Annotated[list, add]


# ② 模拟数据（假装是外部接口，能让流程跑通的占位值）
FAKE_LOOKUP = {"SF123": "运输中", "YT456": "派送中", "ZT789": "已签收"}
DEFAULT_PREPARED = "未查到快递"


# ③ 任务1：准备中间结果
def prepare(state: AgentState, config: RunnableConfig):
    print("[prepare] 收到:", state)
    _log(logging.INFO, "prepare", config, "开始执行")
    t0 = time.monotonic()
    prepared = FAKE_LOOKUP.get(state["waybill_no"], DEFAULT_PREPARED)
    elapsed_ms = round((time.monotonic() - t0) * 1000, 1)
    _log(logging.INFO, "prepare", config, f"执行结束，耗时 {elapsed_ms}ms")
    return {"prepared": prepared, "logs": ["prepare 来过"]}


def _invoke_with_retry(prompt: str, node: str, config: RunnableConfig):
    return _utils_invoke_with_retry(llm, prompt, logger, node, config)


def _read_cache(key: str, config: RunnableConfig) -> str | None:
    return _utils_read_cache(key, CACHE_FILE, logger, "call_model", config)


def _write_cache(key: str, value: str, config: RunnableConfig) -> None:
    _utils_write_cache(key, value, CACHE_FILE, logger, "call_model", config)


# ④ 任务2：调模型
def call_model(state: AgentState, config: RunnableConfig):
    print("[call_model] 收到:", state)
    _log(logging.INFO, "call_model", config, "开始执行")
    t0 = time.monotonic()
    cache_key = _cache_key(state["waybill_no"], state["prepared"])
    if CACHE_ENABLED:
        cached = _read_cache(cache_key, config)
        if cached is not None:
            _log(logging.INFO, "call_model", config, f"缓存命中，key={cache_key}")
            elapsed_ms = round((time.monotonic() - t0) * 1000, 1)
            _log(logging.INFO, "call_model", config, f"执行结束，耗时 {elapsed_ms}ms")
            return {"answer": cached, "logs": ["call_model 来过"]}
        _log(logging.INFO, "call_model", config, f"缓存未命中，key={cache_key}")
    prompt = f"快递单号{state['waybill_no']}，当前物流状态是：{state['prepared']}。请用一句话告诉顾客。"
    _log(
        logging.DEBUG, "call_model", config,
        f"waybill_no={state['waybill_no']}, prepared={state['prepared']}",
    )
    _log(logging.INFO, "call_model", config, "开始调模型")
    try:
        answer = _invoke_with_retry(prompt, "call_model", config)
    except AuthenticationError as e:
        elapsed_ms = round((time.monotonic() - t0) * 1000, 1)
        _log(logging.ERROR, "call_model", config, f"调模型失败，异常类名={type(e).__name__}，耗时 {elapsed_ms}ms")
        return {"answer": "生成失败（原因：key 不对）", "error": type(e).__name__, "logs": ["call_model 来过"]}
    except APITimeoutError as e:
        elapsed_ms = round((time.monotonic() - t0) * 1000, 1)
        _log(logging.ERROR, "call_model", config, f"调模型失败，异常类名={type(e).__name__}，耗时 {elapsed_ms}ms")
        return {"answer": "生成失败（原因：超时）", "error": type(e).__name__, "logs": ["call_model 来过"]}
    except APIConnectionError as e:
        elapsed_ms = round((time.monotonic() - t0) * 1000, 1)
        _log(logging.ERROR, "call_model", config, f"调模型失败，异常类名={type(e).__name__}，耗时 {elapsed_ms}ms")
        return {"answer": "生成失败（原因：连不上）", "error": type(e).__name__, "logs": ["call_model 来过"]}
    except RateLimitError as e:
        elapsed_ms = round((time.monotonic() - t0) * 1000, 1)
        _log(logging.ERROR, "call_model", config, f"调模型失败，异常类名={type(e).__name__}，耗时 {elapsed_ms}ms")
        return {"answer": "生成失败（原因：限流）", "error": type(e).__name__, "logs": ["call_model 来过"]}
    _log(logging.INFO, "call_model", config, f"模型返回，共 {len(answer)} 字")
    if CACHE_ENABLED:
        _write_cache(cache_key, answer, config)
    elapsed_ms = round((time.monotonic() - t0) * 1000, 1)
    _log(logging.INFO, "call_model", config, f"执行结束，耗时 {elapsed_ms}ms")
    return {"answer": answer, "logs": ["call_model 来过"]}


# ⑤ 人工确认
def ask_supervisor(state: AgentState, config: RunnableConfig):
    print("[ask_supervisor] 开始执行")
    _log(logging.INFO, "ask_supervisor", config, "开始执行")
    t0 = time.monotonic()
    prefix = "⚠ 调模型失败\n" if state.get("error") else ""
    answer = interrupt(f"{prefix}要不要发短信通知顾客？内容：{state['answer']}")
    print("[ask_supervisor] 拿到回答:", answer)
    elapsed_ms = round((time.monotonic() - t0) * 1000, 1)
    _log(logging.INFO, "ask_supervisor", config, f"执行结束，耗时 {elapsed_ms}ms")
    return {"decision": answer, "logs": ["ask_supervisor 来过"]}


# ⑥ 分拣员 + 两个出口
def route_by_decision(state: AgentState) -> str:
    if state["decision"] == "批准":
        return "execute"
    return "cancel"


def execute(state: AgentState, config: RunnableConfig):
    print("[execute] 已通知")
    _log(logging.INFO, "execute", config, "开始执行")
    t0 = time.monotonic()
    _log(logging.WARNING, "execute", config, "已发短信通知")
    elapsed_ms = round((time.monotonic() - t0) * 1000, 1)
    _log(logging.INFO, "execute", config, f"执行结束，耗时 {elapsed_ms}ms")
    return {"logs": ["execute 来过"]}


def cancel(state: AgentState, config: RunnableConfig):
    print("[cancel] 已取消，不发短信")
    _log(logging.INFO, "cancel", config, "开始执行")
    t0 = time.monotonic()
    elapsed_ms = round((time.monotonic() - t0) * 1000, 1)
    _log(logging.INFO, "cancel", config, f"执行结束，耗时 {elapsed_ms}ms")
    return {"logs": ["cancel 来过"]}


# ⑦ 接线 + 装档案柜
builder = StateGraph(AgentState)
builder.add_node("prepare", prepare)
builder.add_node("call_model", call_model)
builder.add_node("ask_supervisor", ask_supervisor)
builder.add_node("execute", execute)
builder.add_node("cancel", cancel)

builder.add_edge(START, "prepare")
builder.add_edge("prepare", "call_model")
builder.add_edge("call_model", "ask_supervisor")
builder.add_conditional_edges("ask_supervisor", route_by_decision, {"execute": "execute", "cancel": "cancel"})
builder.add_edge("execute", END)
builder.add_edge("cancel", END)

graph = builder.compile(checkpointer=InMemorySaver())


# ⑧ 投单、暂停、恢复
if __name__ == "__main__":
    config = {"configurable": {"thread_id": "template-1"}}

    validated = validate_request({"waybill_no": "SF123"})

    if validated is None:
        pass
    else:
        first = graph.invoke({**validated, "logs": ["进门"]}, config)
        print("暂停,请示内容:", first["__interrupt__"][0].value)
        print("暂停中 next:", graph.get_state(config).next)

        decision = input("主管意见(批准/拒绝):").strip()

        final = graph.invoke(Command(resume=decision), config)
        print("最终单子:", final)

        print(graph.get_graph().draw_mermaid())
