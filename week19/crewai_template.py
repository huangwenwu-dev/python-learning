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
TEAM_NAME = "template_crew"  # 【填这里】这个小组叫什么名字，会当作 logger 名字，换个业务就换个名字
LOG_FILE = Path(__file__).resolve().parent / "logs" / "template_crew.log"  # 【填这里】这个小组的日志单独写到哪个文件，不要和别的 Agent 共用
MAX_INPUT_LEN = 500  # 【填这里】输入上限字数，默认500；超过就在安检门拦下，不会去调模型
NEED_CONFIRM = True  # 【填这里】跑完之后要不要停下来问人；不需要人工确认就改成 False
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
    # 【填这里】这个类整体换成这单真正需要的字段，下面这行只是能跑通的占位示例
    message: str  # 【填这里】业务输入字段1，换成真实字段名（示例 message=要处理的原始内容）

    @field_validator("message")
    @classmethod
    def _message_checked(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("字段不能为空")  # 【填这里】这个字段为空时的提示
        if len(v) > MAX_INPUT_LEN:
            over = len(v) - MAX_INPUT_LEN
            raise ValueError(f"字段太长，{len(v)}字，超过上限{MAX_INPUT_LEN}字{over}字")  # 【填这里】这个字段超长时的提示；不想带"超了几字"就把这行换成固定文案，同时第50行 over 也删掉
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
    return {"message": req.message}  # 【填这里】这里要跟 CrewRequest 的字段对上


# ① 两个示范角色：角色1 负责判断/拆解类工作，角色2 负责产出最终交付物
# 要第三个角色，复制下面某一段 Agent(...)，改 role/goal/backstory 三行就行，llm= 不用动
role_1 = Agent(
    role="角色1",  # 【填这里】这个角色叫什么（示例：客服小组可以填"留言分析员"）
    goal="看懂输入内容，给出结构化的判断",  # 【填这里】这个角色的目标
    backstory="做过几年同类判断工作，习惯先分类再下结论",  # 【填这里】这个角色的人设、经验背景；写具体经历，别写空头衔，顺带写清这个角色不能做什么
    llm=llm,
)

role_2 = Agent(
    role="角色2",  # 【填这里】这个角色叫什么（示例：客服小组可以填"回复员"）
    goal="基于前一个角色的判断，产出最终交付物",  # 【填这里】这个角色的目标
    backstory="做过几年同类产出工作，注重简洁、不啰嗦",  # 【填这里】这个角色的人设、经验背景；写具体经历，别写空头衔，顺带写清这个角色不能做什么
    llm=llm,
)

# ② 两个任务：按顺序接力，task_2 通过 context 拿到 task_1 的交付
# 要第三个任务，复制下面某一段 Task(...)，改 description/expected_output/agent 就行，别忘了 context 接上游任务
task_1 = Task(
    description="拿到的原始输入：{message}。先判断这是什么情况，给出结论。",  # 【填这里】这个任务具体要干什么，{message} 是占位符，会被 kickoff 的 inputs 替换
    expected_output="一段简短的判断结果",  # 【填这里】这个任务要交出什么样的东西；写清格式和字数（举例：客服小组可以要求"问题类型+情绪，不超过30字"）
    agent=role_1,
)

# 提醒：task_2 的 description 里一样能写 {message} 拿到最初的原始输入，不是只有 task_1 能用
task_2 = Task(
    description="拿到角色1的判断，基于它产出最终交付物。",  # 【填这里】这个任务具体要干什么
    expected_output="最终交付物",  # 【填这里】这个任务要交出什么样的东西；写清格式和字数（举例：客服小组可以要求"给顾客的回复，60字以内"）
    agent=role_2,
    context=[task_1],
)

# process=Process.sequential：按顺序接力，不并发。下面计时回调靠"相邻两次任务完成的时间差"算每站耗时，
# 这个算法只在顺序执行下成立；换成并发/hierarchical 之后时间差就不再等于那一站自己花的时间（不会报错，但数字是错的）。
# tracing=False：关掉"首次执行后问要不要分享执行轨迹给 CrewAI"这个提示，这个开关在创建追踪会话之前就拦住，
# 不会上传任何数据；不影响别的统计/遥测功能。
# 加第三个角色时，这一行的agents和tasks也要跟着加
crew = Crew(agents=[role_1, role_2], tasks=[task_1, task_2], process=Process.sequential, tracing=False)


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
    payload = {"message": "示例输入"}  # 【填这里】这次要跑的真实输入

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

            print("===== 角色1 交付 =====")  # 【填这里】
            print(task_1.output.raw)
            print("\n===== 角色2 交付（最终成品） =====")  # 【填这里】
            print(task_2.output.raw)

            if NEED_CONFIRM:
                decision = input("是否确认这份结果？(y/n):").strip()
                _log(logging.INFO, "confirm", f"人工确认结果={decision!r}")
                if decision == "y":
                    print("✓ 已确认")  # 【填这里】确认通过之后要做的事
                else:
                    print("✗ 未确认，先搁置")  # 【填这里】不通过要做的事
            else:
                _log(logging.INFO, "confirm", "NEED_CONFIRM=False，跳过人工确认")
                print("（跳过人工确认）")
