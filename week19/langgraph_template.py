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
# 先想清楚：投单时要给你哪几样信息？就留那几栏，没用的删掉
AGENT_NAME = "template_agent"  # 【填这里】这个 Agent 叫什么名字，会当作 logger 名字，换个业务就换个名字
LOG_FILE = Path(__file__).resolve().parent / "logs" / "template.log"  # 【填这里】这个 Agent 的日志单独写到哪个文件，不要和别的 Agent 共用
CACHE_ENABLED = True  # 【填这里】这个 Agent 要不要用缓存，不需要就改成 False
CACHE_FILE = Path(__file__).resolve().parent / "cache" / "template_cache.json"  # 【填这里】缓存文件路径，CACHE_ENABLED=False 时这个路径不会被用到
PROMPT_VERSION = "v1"  # 【填这里】缓存版本号，改了下面 prompt 的写法就把这个换掉，不然会命中换版本之前存的老答案
THREAD_ID = "template-1"  # 【填这里】这个 Agent 自己的 thread_id，每个 Agent 用自己的名字，不要跟别的 Agent 共用
# ============================================

load_dotenv()
# max_retries=0：关掉模型客户端（openai SDK）自带的重试，只用 _invoke_with_retry 这一层
llm = init_chat_model("deepseek-v4-pro", model_provider="deepseek", max_retries=0, timeout=60)

LOG_FILE.parent.mkdir(exist_ok=True)

logger, _file_handler = _utils_build_logger(AGENT_NAME, LOG_FILE)  # 文件默认 mode="a"，接着写不覆盖


# 投单安检门：graph.invoke 之前先校验投单
class AgentRequest(BaseModel):
    # 【填这里】这个类整体换成这单真正需要的字段，下面两行只是能跑通的占位示例
    item: str  # 【填这里】业务输入字段1，换成真实字段名和类型（示例 item=要处理的对象）
    qty: int = Field(ge=1, le=15)  # 【填这里】业务输入字段2及其取值范围，没有这个字段就把这一行删掉（示例 qty=数量）

    @field_validator("item")
    @classmethod
    def _item_not_blank(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("字段不能为空")  # 【填这里】这个字段自己的校验失败提示，没有校验需求就删掉这个 validator
        return v


def validate_request(payload: dict) -> dict | None:
    try:
        req = AgentRequest(**payload)
    except ValidationError as e:
        first = e.errors()[0]
        field = first["loc"][0] if first["loc"] else "?"
        raw = payload.get(field, "（未提供）")
        if field == "qty" and first["type"] != "missing":
            message = "qty 要写在允许范围内的整数"  # 【填这里】具体字段对应的报错人话提示
        else:
            message = {"item": "请先输入 item", "qty": "请先输入 qty"}.get(field, "投单格式不对")  # 【填这里】每个字段缺失时的人话提示
        logger.warning(
            f"投单校验不通过：字段={field}，问题={first['type']}，原值={raw!r}",
            extra={"node": "entry_check", "thread_id": "-"},
        )
        print(f"✗ {message}")
        return None
    return {"item": req.item, "qty": req.qty}  # 【填这里】这里要跟 AgentRequest 的字段对上


def _cache_key(state: dict) -> str:
    return f"{PROMPT_VERSION}|{state['item']}|{state['qty']}|{state['prepared']}"  # 【填这里】把这单要用来区分缓存的字段拼进去，换字段只改这一行；不用缓存就不用管这个函数


def _log(level: int, node: str, config: RunnableConfig, message: str) -> None:
    _utils_log(logger, level, node, config, message)


# ① 单子长什么样
class AgentState(TypedDict):
    item: str          # 【填这里】投单时给的业务输入字段1，举例说明：这单处理的对象是什么（示例 item=要处理的对象）
    qty: int           # 【填这里】投单时给的业务输入字段2，举例说明：数量/次数之类，没有就删掉（示例 qty=数量）
    prepared: str      # prepare 交，给调模型用的中间结果
    answer: str        # 调模型交，这是主管要审批的内容
    decision: str      # ask_supervisor 交
    error: str         # 调模型失败时交，成功不交
    logs: Annotated[list, add]


# ② 模拟数据（假装是外部接口，能让流程跑通的占位值）
FAKE_LOOKUP = {"示例输入A": "情况1", "示例输入B": "情况2"}  # 【填这里】prepare 节点用的假数据表，key 换成业务输入，value 换成要查的外部状态
DEFAULT_PREPARED = "默认情况"  # 【填这里】查不到时的默认值


# ③ 任务1：准备中间结果
def prepare(state: AgentState, config: RunnableConfig):
    print("[prepare] 收到:", state)
    _log(logging.INFO, "prepare", config, "开始执行")
    t0 = time.monotonic()
    prepared = FAKE_LOOKUP.get(state["item"], DEFAULT_PREPARED)  # 【填这里】这里的查找逻辑换成真实的外部数据源调用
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
    cache_key = _cache_key(state)
    if CACHE_ENABLED:
        cached = _read_cache(cache_key, config)
        if cached is not None:
            _log(logging.INFO, "call_model", config, f"缓存命中，key={cache_key}")
            elapsed_ms = round((time.monotonic() - t0) * 1000, 1)
            _log(logging.INFO, "call_model", config, f"执行结束，耗时 {elapsed_ms}ms")
            return {"answer": cached, "logs": ["call_model 来过"]}
        _log(logging.INFO, "call_model", config, f"缓存未命中，key={cache_key}")
    prompt = f"请处理 item={state['item']}，qty={state['qty']}，prepared={state['prepared']}，用一段100字以内的中文回答。"  # 【填这里】真正要问模型的问题，把需要的字段拼进去
    _log(logging.DEBUG, "call_model", config, f"prompt 长度={len(prompt)} 字")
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
    answer = interrupt(f"{prefix}内容:{state['answer']},批准吗?")  # 【填这里】具体要给主管看的请示文案，把需要审批的信息拼进去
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
    print("[execute] 已执行")  # 【填这里】批准之后真正要做的动作，比如调下游接口、发通知、写记录
    _log(logging.INFO, "execute", config, "开始执行")
    t0 = time.monotonic()
    _log(logging.WARNING, "execute", config, "发生副作用动作")  # 【填这里】有副作用的动作在这里记一条 WARNING 日志，说明具体做了什么
    elapsed_ms = round((time.monotonic() - t0) * 1000, 1)
    _log(logging.INFO, "execute", config, f"执行结束，耗时 {elapsed_ms}ms")
    return {"logs": ["execute 来过"]}


def cancel(state: AgentState, config: RunnableConfig):
    print("[cancel] 已取消,标记为需要重新处理")  # 【填这里】拒绝之后要做的事，比如标记状态、通知、退回重排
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
    config = {"configurable": {"thread_id": THREAD_ID}}

    validated = validate_request({"item": "示例输入A", "qty": 2})  # 【填这里】这单具体要投的业务数据，换成真实输入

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
