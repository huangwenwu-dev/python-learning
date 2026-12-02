import json
import logging
import random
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

load_dotenv()
# max_retries=0：关掉 DeepSeek 客户端（openai SDK）自带的重试，只用 _invoke_with_retry 这一层
llm = init_chat_model("deepseek-v4-pro", model_provider="deepseek", max_retries=0, timeout=60)

# 日志：按本文件所在目录定位 logs/trip.log，不管从哪个目录运行都写到 week18/logs/ 下
LOG_DIR = Path(__file__).resolve().parent / "logs"
LOG_DIR.mkdir(exist_ok=True)

logger = logging.getLogger("trip_agent")
logger.setLevel(logging.DEBUG)
_file_handler = logging.FileHandler(LOG_DIR / "trip.log", encoding="utf-8")  # 默认 mode="a"，接着写不覆盖
_file_handler.setFormatter(logging.Formatter(
    "%(asctime)s.%(msecs)03d | %(levelname)s | %(node)s | %(thread_id)s | %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
))
logger.addHandler(_file_handler)
logger.propagate = False  # 不往 root logger 冒泡，屏幕上只保留原有的 print


# 投单安检门：graph.invoke 之前先校验投单
class TripRequest(BaseModel):
    city: str
    days: int = Field(ge=1, le=15)

    @field_validator("city")
    @classmethod
    def _city_not_blank(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("城市不能为空")
        return v


def validate_trip_request(payload: dict) -> dict | None:
    try:
        req = TripRequest(**payload)
    except ValidationError as e:
        first = e.errors()[0]
        field = first["loc"][0] if first["loc"] else "?"
        raw = payload.get(field, "（未提供）")
        if field == "days" and first["type"] != "missing":
            message = "天数要写 1~15 之间的整数"
        else:
            message = {"city": "请先输入城市", "days": "请先输入天数"}.get(field, "投单格式不对")
        logger.warning(
            f"投单校验不通过：字段={field}，问题={first['type']}，原值={raw!r}",
            extra={"node": "entry_check", "thread_id": "-"},
        )
        print(f"✗ {message}")
        return None
    return {"city": req.city, "days": req.days}


# 缓存：按 版本号|城市|天数|style 做键，weather 不进键（已经折算成 style 了）
PROMPT_VERSION = "v1"
CACHE_DIR = Path(__file__).resolve().parent / "cache"
CACHE_FILE = CACHE_DIR / "itinerary_cache.json"


def _cache_key(city: str, days: int, style: str) -> str:
    return f"{PROMPT_VERSION}|{city}|{days}|{style}"


def _log(level: int, node: str, config: RunnableConfig, message: str) -> None:
    thread_id = config.get("configurable", {}).get("thread_id", "unknown")
    logger.log(level, message, extra={"node": node, "thread_id": thread_id})


# ① 单子长什么样
class TripState(TypedDict):
    city: str          # 投单时给
    days: int          # 投单时给
    weather: str       # check_weather 交
    style: str         # make_itinerary 交
    itinerary: str     # make_itinerary 交
    budget: int        # check_budget 交
    decision: str      # ask_human 交
    error: str          # make_itinerary 失败时交，成功不交
    logs: Annotated[list, add]


# ② 模拟数据(假装是外部接口)
FAKE_WEATHER = {"成都": "雨", "三亚": "晴", "北京": "晴", "哈尔滨": "雪"}
DAILY_COST = {"室内": 400, "户外": 600}


# ③ 任务1:查天气
def check_weather(state: TripState, config: RunnableConfig):
    print("[check_weather] 收到:", state)
    _log(logging.INFO, "check_weather", config, "开始执行")
    t0 = time.monotonic()
    weather = FAKE_WEATHER.get(state["city"], "未知")
    elapsed_ms = round((time.monotonic() - t0) * 1000, 1)
    _log(logging.INFO, "check_weather", config, f"执行结束，耗时 {elapsed_ms}ms")
    return {"weather": weather, "logs": ["check_weather 来过"]}


_RETRYABLE_ERRORS = (APIConnectionError, APITimeoutError, RateLimitError)
_RETRY_DELAYS = [2, 4, 8]


def _invoke_with_retry(prompt: str, node: str, config: RunnableConfig):
    for attempt, delay in enumerate(_RETRY_DELAYS):
        try:
            return llm.invoke(prompt).content
        except _RETRYABLE_ERRORS as e:
            wait = delay + random.uniform(0, 1)
            _log(
                logging.WARNING, node, config,
                f"第{attempt + 1}次重试，异常类名={type(e).__name__}，等待{wait:.1f}秒",
            )
            time.sleep(wait)
    return llm.invoke(prompt).content


def _read_cache(key: str, config: RunnableConfig) -> str | None:
    if not CACHE_FILE.exists():
        return None
    try:
        with open(CACHE_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, json.JSONDecodeError) as e:
        _log(logging.WARNING, "make_itinerary", config, f"缓存文件读取失败，当作未命中，异常类名={type(e).__name__}")
        return None
    if not isinstance(data, dict):
        _log(logging.WARNING, "make_itinerary", config, "缓存文件内容不是字典，当作未命中")
        return None
    return data.get(key)


def _write_cache(key: str, value: str, config: RunnableConfig) -> None:
    try:
        CACHE_DIR.mkdir(exist_ok=True)
        data = {}
        if CACHE_FILE.exists():
            try:
                with open(CACHE_FILE, "r", encoding="utf-8") as f:
                    loaded = json.load(f)
                if isinstance(loaded, dict):
                    data = loaded
            except (OSError, json.JSONDecodeError):
                data = {}
        data[key] = value
        with open(CACHE_FILE, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
    except OSError as e:
        _log(logging.WARNING, "make_itinerary", config, f"缓存写入失败，异常类名={type(e).__name__}")


# ④ 任务2:生成行程
def make_itinerary(state: TripState, config: RunnableConfig):
    print("[make_itinerary] 收到:", state)
    _log(logging.INFO, "make_itinerary", config, "开始执行")
    t0 = time.monotonic()
    if state["weather"] == "雨" or state["weather"] == "雪":
        style = "室内"
    else:
        style = "户外"
    cache_key = _cache_key(state['city'], state['days'], style)
    cached = _read_cache(cache_key, config)
    if cached is not None:
        _log(logging.INFO, "make_itinerary", config, f"缓存命中，key={cache_key}")
        elapsed_ms = round((time.monotonic() - t0) * 1000, 1)
        _log(logging.INFO, "make_itinerary", config, f"执行结束，耗时 {elapsed_ms}ms")
        return {"style": style, "itinerary": cached, "logs": ["make_itinerary 来过"]}
    _log(logging.INFO, "make_itinerary", config, f"缓存未命中，key={cache_key}")
    prompt = f"请为去{state['city']}玩{state['days']}天、倾向{style}活动的行程，写一段100字以内的中文行程描述。"
    _log(
        logging.DEBUG, "make_itinerary", config,
        f"city={state['city']}, days={state['days']}, weather={state['weather']}, style={style}",
    )
    _log(logging.INFO, "make_itinerary", config, "开始调模型")
    try:
        itinerary = _invoke_with_retry(prompt, "make_itinerary", config)
    except AuthenticationError as e:
        elapsed_ms = round((time.monotonic() - t0) * 1000, 1)
        _log(logging.ERROR, "make_itinerary", config, f"调模型失败，异常类名={type(e).__name__}，耗时 {elapsed_ms}ms")
        return {"style": style, "itinerary": "行程生成失败（原因：key 不对）", "error": type(e).__name__, "logs": ["make_itinerary 来过"]}
    except APITimeoutError as e:
        elapsed_ms = round((time.monotonic() - t0) * 1000, 1)
        _log(logging.ERROR, "make_itinerary", config, f"调模型失败，异常类名={type(e).__name__}，耗时 {elapsed_ms}ms")
        return {"style": style, "itinerary": "行程生成失败（原因：超时）", "error": type(e).__name__, "logs": ["make_itinerary 来过"]}
    except APIConnectionError as e:
        elapsed_ms = round((time.monotonic() - t0) * 1000, 1)
        _log(logging.ERROR, "make_itinerary", config, f"调模型失败，异常类名={type(e).__name__}，耗时 {elapsed_ms}ms")
        return {"style": style, "itinerary": "行程生成失败（原因：连不上）", "error": type(e).__name__, "logs": ["make_itinerary 来过"]}
    except RateLimitError as e:
        elapsed_ms = round((time.monotonic() - t0) * 1000, 1)
        _log(logging.ERROR, "make_itinerary", config, f"调模型失败，异常类名={type(e).__name__}，耗时 {elapsed_ms}ms")
        return {"style": style, "itinerary": "行程生成失败（原因：限流）", "error": type(e).__name__, "logs": ["make_itinerary 来过"]}
    _log(logging.INFO, "make_itinerary", config, f"模型返回，共 {len(itinerary)} 字")
    _write_cache(cache_key, itinerary, config)
    elapsed_ms = round((time.monotonic() - t0) * 1000, 1)
    _log(logging.INFO, "make_itinerary", config, f"执行结束，耗时 {elapsed_ms}ms")
    return {"style": style, "itinerary": itinerary, "logs": ["make_itinerary 来过"]}


# ⑤ 任务3:核算预算
def check_budget(state: TripState, config: RunnableConfig):
    print("[check_budget] 收到:", state)
    _log(logging.INFO, "check_budget", config, "开始执行")
    t0 = time.monotonic()
    budget = DAILY_COST[state["style"]] * state["days"]
    elapsed_ms = round((time.monotonic() - t0) * 1000, 1)
    _log(logging.INFO, "check_budget", config, f"执行结束，耗时 {elapsed_ms}ms")
    return {"budget": budget, "logs": ["check_budget 来过"]}


# ⑥ 人工确认
def ask_human(state: TripState, config: RunnableConfig):
    print("[ask_human] 开始执行")
    _log(logging.INFO, "ask_human", config, "开始执行")
    t0 = time.monotonic()
    prefix = "⚠ 行程生成失败\n" if state.get("error") else ""
    answer = interrupt(f"{prefix}行程:{state['itinerary']},预算 {state['budget']} 元,批准吗?")
    print("[ask_human] 拿到回答:", answer)
    elapsed_ms = round((time.monotonic() - t0) * 1000, 1)
    _log(logging.INFO, "ask_human", config, f"执行结束，耗时 {elapsed_ms}ms")
    return {"decision": answer, "logs": ["ask_human 来过"]}


# ⑦ 分拣员 + 两个出口
def route_by_decision(state: TripState) -> str:
    if state["decision"] == "批准":
        return "book"
    return "replan"


def book(state: TripState, config: RunnableConfig):
    print(f"[book] 已预订,扣款 {state['budget']} 元")   # 有副作用的动作放在批准之后
    _log(logging.INFO, "book", config, "开始执行")
    t0 = time.monotonic()
    _log(logging.WARNING, "book", config, f"发生扣款，金额 {state['budget']}")
    elapsed_ms = round((time.monotonic() - t0) * 1000, 1)
    _log(logging.INFO, "book", config, f"执行结束，耗时 {elapsed_ms}ms")
    return {"logs": ["book 来过"]}


def replan(state: TripState, config: RunnableConfig):
    print("[replan] 预算被拒,标记为需要重新规划")
    _log(logging.INFO, "replan", config, "开始执行")
    t0 = time.monotonic()
    elapsed_ms = round((time.monotonic() - t0) * 1000, 1)
    _log(logging.INFO, "replan", config, f"执行结束，耗时 {elapsed_ms}ms")
    return {"logs": ["replan 来过"]}


# ⑧ 接线 + 装档案柜
builder = StateGraph(TripState)
builder.add_node("check_weather", check_weather)
builder.add_node("make_itinerary", make_itinerary)
builder.add_node("check_budget", check_budget)
builder.add_node("ask_human", ask_human)
builder.add_node("book", book)
builder.add_node("replan", replan)

builder.add_edge(START, "check_weather")
builder.add_edge("check_weather", "make_itinerary")
builder.add_edge("make_itinerary", "check_budget")
builder.add_edge("check_budget", "ask_human")
builder.add_conditional_edges("ask_human", route_by_decision, {"book": "book", "replan": "replan"})
builder.add_edge("book", END)
builder.add_edge("replan", END)

graph = builder.compile(checkpointer=InMemorySaver())


# ⑨ 投单、暂停、恢复
if __name__ == "__main__":
    config = {"configurable": {"thread_id": "trip-3"}}

    validated = validate_trip_request({"city": "哈尔滨", "days": 2})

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