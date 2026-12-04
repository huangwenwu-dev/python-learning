import logging
import time
from pathlib import Path

from dotenv import load_dotenv
from crewai import Agent, Crew, LLM, Process, Task  # type: ignore
from pydantic import BaseModel, ValidationError, field_validator

from utils import (
    build_logger as _utils_build_logger,
    log as _utils_log,
)

# ========== 套模板的人集中改这几行 ==========
MODEL_NAME = "deepseek/deepseek-v4-pro"  # 【填这里】要换模型就改这一行
TEAM_NAME = "service_crew"
LOG_FILE = Path(__file__).resolve().parent / "logs" / "service_crew.log"
MAX_INPUT_LEN = 500
NEED_CONFIRM = True
# ============================================

load_dotenv()
# max_retries=2（默认值）：出错时由 openai 库在背后自己重试，我们这边的日志看不到这几次重试过程。
# CrewAI 自己另外只管限流（429）错误，跟这个 max_retries 是两件事，互不替代。
llm = LLM(model=MODEL_NAME, timeout=60, max_retries=2)

LOG_FILE.parent.mkdir(exist_ok=True)

logger, _file_handler = _utils_build_logger(TEAM_NAME, LOG_FILE)  # 文件默认 mode="a"，接着写不覆盖

_RUN_CONFIG = {"configurable": {"thread_id": TEAM_NAME}}  # CrewAI 没有 LangGraph 那种 config/thread_id，这里固定一个占位值，复用 utils.log 的签名


def _log(level: int, node: str, message: str) -> None:
    _utils_log(logger, level, node, _RUN_CONFIG, message)


# 投单安检门：crew.kickoff 之前先校验投单
class CrewRequest(BaseModel):
    message: str  # 顾客留言原文

    @field_validator("message")
    @classmethod
    def _message_checked(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("请问有什么能帮到您")
        if len(v) > MAX_INPUT_LEN:
            over = len(v) - MAX_INPUT_LEN
            raise ValueError("留言有点长，请精简到 500 字以内")
        return v


def validate_request(payload: dict) -> dict | None:
    try:
        req = CrewRequest(**payload)
    except ValidationError as e:
        first = e.errors()[0]
        field = first["loc"][0] if first["loc"] else "?"
        raw = payload.get(field, "（未提供）")
        raw_display = raw if len(str(raw)) <= 50 else f"{str(raw)[:50]}...(共{len(str(raw))}字)"
        message = first["msg"].removeprefix("Value error, ")  # 校验失败提示直接用上面 validator 里写的话，超没超、超多少都在那句话里
        _log(logging.WARNING, "entry_check", f"投单校验不通过：字段={field}，问题={first['type']}，原值={raw_display!r}")
        print(f"✗ {message}")
        return None
    return {"message": req.message}


# ① 两个示范角色：角色1 负责判断/拆解类工作，角色2 负责产出最终交付物
# 要第三个角色，复制下面某一段 Agent(...)，改 role/goal/backstory 三行就行，llm= 不用动
role_1 = Agent(
    role="留言分析员",
    goal="看懂留言，判断售前或售后、细分小类（售前：商品参数、价格优惠、发货时间；售后：物流、退换货、质量问题）、情绪（平静、着急、不满、愤怒）",
    backstory="在电商店铺做了3年客服主管，看过上万条顾客留言，能从一句话里听出顾客真正想问什么、情绪到了哪一步；只根据留言里写了的内容判断，不瞎猜",
    llm=llm,
)

role_2 = Agent(
    role="留言回复员",
    goal="照分析员给的问题类型和情绪，写一段给顾客的回复，150字以内",
    backstory="在电商店铺做了3年金牌客服，询单转化率能到30%。说话亲切，习惯称'亲'；顾客着急或不满时先安抚再给办法；不替店铺乱承诺，比如退款、赔偿、具体到货时间，没有依据就不说死",
    llm=llm,
)

# ② 两个任务：按顺序接力，task_2 通过 context 拿到 task_1 的交付
# 要第三个任务，复制下面某一段 Task(...)，改 description/expected_output/agent 就行，别忘了 context 接上游任务
task_1 = Task(
    description="顾客留言：{message}。判断这条留言是售前还是售后、属于哪个小类，以及顾客的情绪。",
    expected_output="固定三行，不超过 30 字：类型：售前/售后；小类：（如物流、退换货、质量问题）；情绪：平静/着急/不满/愤怒",
    agent=role_1,
)

task_2 = Task(
    description="顾客原话：{message}。根据分析员给的类型、小类和情绪，写一段给顾客的回复。着急的先说进度，不满或愤怒的先道歉安抚；不承诺退款、赔偿、具体到货时间。",
    expected_output="一段可以直接发给顾客的回复，150字以内，口气亲切，称'亲'",
    agent=role_2,
    context=[task_1],
)

# process=Process.sequential：按顺序接力，不并发。下面计时回调靠"相邻两次任务完成的时间差"算每站耗时，
# 这个算法只在顺序执行下成立；换成并发/hierarchical 之后时间差就不再等于那一站自己花的时间（不会报错，但数字是错的）。
crew = Crew(agents=[role_1, role_2], tasks=[task_1, task_2], process=Process.sequential)


# ③ 给每个任务挂一个计时回调：用相邻两次任务完成的时间差算这一站花了多久（仅在 Process.sequential 下准确，见上）
_timing: dict[str, float | None] = {"last": None}


def _make_task_callback(node_name: str):
    def _on_task_done(output) -> None:
        now = time.monotonic()
        elapsed_ms = round((now - _timing["last"]) * 1000, 1) if _timing["last"] is not None else None
        _timing["last"] = now
        _log(logging.INFO, node_name, f"执行结束，耗时 {elapsed_ms}ms，交付 {len(str(output.raw))} 字")

    return _on_task_done


task_1.callback = _make_task_callback("role_1")
task_2.callback = _make_task_callback("role_2")


# ④ 投单、跑流水线、人工确认
if __name__ == "__main__":
    payload = {"message": "等了一个星期还没到，你们到底发没发货"}

    validated = validate_request(payload)

    if validated is None:
        pass
    else:
        _timing["last"] = time.monotonic()
        _log(logging.INFO, "crew", "开始执行")
        t0 = time.monotonic()
        try:
            result = crew.kickoff(inputs=validated)
        except Exception as e:
            elapsed_ms = round((time.monotonic() - t0) * 1000, 1)
            _log(logging.ERROR, "crew", f"执行失败，异常类名={type(e).__name__}，耗时 {elapsed_ms}ms")
            print(f"✗ 执行失败：{type(e).__name__}")
        else:
            elapsed_ms = round((time.monotonic() - t0) * 1000, 1)
            _log(logging.INFO, "crew", f"执行结束，总耗时 {elapsed_ms}ms")

            print("===== 分析结果 =====")
            print(task_1.output.raw)
            print("\n===== 回复草稿 =====")
            print(task_2.output.raw)

            print("\n===== 最终成品 =====")
            print(result.raw)

            if NEED_CONFIRM:
                decision = input("是否确认这份结果？(y/n):").strip()
                _log(logging.INFO, "confirm", f"人工确认结果={decision!r}")
                if decision == "y":
                    print("✓ 已发送给顾客（模拟）")
                else:
                    print("✗ 已退回，请人工改写")
            else:
                _log(logging.INFO, "confirm", "NEED_CONFIRM=False，跳过人工确认")
                print("（跳过人工确认）")
