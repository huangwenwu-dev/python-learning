# AI Agent 学习之路 🐍

记录我从零基础开始学 Python、迈向 AI Agent 开发的全过程。

## 📖 项目结构
- `week1/` -- 基础语法: 变量、列表、字典、条件判断与循环
- `week2/` -- 面向对象: 函数、类、继承、封装
- `week3/` -- 工程工作流: Git、模块化、异常处理
- `week4/` —- 数据校验与异步：Pydantic v2、async/await 并发
- `week5/` -- 文件读写+JSON持久化
- `week6/` -- SQLite + SQL 基础 + 用 Python 操作数据库
- `week7/` -- 数据科学基础：NumPy 数组与矩阵运算（摸到 AI 的边，实现极简神经元）
- `week8/` -- 数据分析与可视化: 读/选取与筛选、数据清洗、分组统计、数据可视化
- `week9/` -- 大模型原理:下一个词预测、注意力、Transformer
- `week10/` -- 提示工程与 API 调用
- `week11/` -- 手写 RAG：分块、向量化(embedding)、余弦检索、注入生成全流程
- `week12/` -- LangChain 1.x：ReAct Agent、结构化输出、工具调用
- `week13/` -- 向量数据库(Chroma) + 记忆系统：短期/长期记忆、摘要压缩、上下文工程
- `week14/` -- Agent 系统化评测：评测集、LLM裁判、trace定位、experiment对比
- `week15/` -- LangGraph 入门：StateGraph、reducer、条件边、checkpointer、interrupt
- `week16/` -- MCP 协议 + A2A：工具/资源服务器、路径安全、Agent名片
- `week17/` -- CrewAI 多 Agent + 框架选型：顺序/分层协作、七框架对比
- `week18/` -- 旅行 Agent 生产级加固：真调用、日志、异常、重试、缓存、测试
- `week19/` -- 工程化重构 + 模板化：utils 公共模块、LangGraph/CrewAI 流水线模板、asyncio 并发对比

## ✨ 阶段性产出
- **猜数字游戏** (week1): 随机出题、计数、防呆输入
- **Student 成绩管理类** (week2): 算平均分、找最高分
- **mymath.py 自定义模块** (week3): 含异常处理的计算器
- **注册表单校验器** (week4)：Pydantic 自定义校验、拦截非法数据、结构化报错
- **同步/异步并发对比** (week4)：asyncio.gather 实测并发提速
- **持久化待办清单** (week5): JSON存盘+增删查
- **学生成绩库** (week6): Python + sqlite3 完成增删改查 + 查平均分
- **SQL速查表** (week6): CRUD + 聚合 + JOIN 自己整理
- **极简神经元** (week7)：NumPy 实现 输入 @ 权重 + 偏置，理解神经元 = 加权求和 + 偏置
- **NumPy速查表** (week7)：创建/索引/reshape/广播/矩阵乘法 自己整理
- **销售数据分析 + 趋势图**（week8）：脏数据清洗（去重/缺失/类型/空格）→ groupby 分组 → 折线图 + 数据结论
- **Pandas速查表**（week8）：读取/筛选/清洗/分组/绘图 自己整理
- **手算注意力(Numpy)**（week9）：Q@K.T→softmax→@V
- **提示策略测评表**（week10）：三策略×多任务，含稳定性列（跑三次看一致性）
- **API封装函数**（week10）：五环：调用→解析→Pydantic校验→异常→重试
- **手写 RAG 五环闭环**（week11）：分块→向量化→检索→注入→生成，纯 Python+NumPy 实现余弦检索
- **ReAct 时间天气 Agent**（week12）：LangChain 1.x 搭 Agent + 结构化输出，手动模拟过 ReAct 循环
- **Chroma 记忆系统**（week13）：短期记忆(checkpointer)+长期记忆(文件)+摘要压缩中间件，治长对话失忆/跑偏/烧钱三病
- **Agent 系统化评测**（week14）：评测集+LLM裁判+trace定位+experiment对比，定位出"万能块"检索故障
- **LangGraph 旅行 Agent**（week15）：StateGraph+条件边+checkpointer+interrupt，人工审批流程
- **MCP 工具/资源服务器 + 路径安全**（week16）：stdio/HTTP 服务器、`../` 路径穿越攻防、A2A Agent 名片
- **CrewAI 文案组 + 七框架选型表**（week17）：顺序/分层两种协作模式，存稿工具，框架选型对比
- **旅行 Agent 生产级加固**（week18）：真调用+结构化日志+异常分类+重试退避+文件缓存+pytest测试
- **公共模块重构 + 两个流水线模板**（week19）：日志/重试/缓存抽成 utils.py；LangGraph/CrewAI 两个模板，可快速套出新 Agent

## 🛠️ 已掌握技术点
Python 基础 · 面向对象编程 · Git/GitHub · 模块化 · 异常处理 · 数据校验(Pydantic) · 异步编程(asyncio)· 文件读写和JSON序列化· SQLite 数据库 / SQL 增删改查· NumPy 数组与矩阵运算· Pandas 数据清洗与分析 · Matplotlib 数据可视化·Transformer 原理 · 注意力机制 · 提示工程 · Few-shot/CoT · API 调用与稳定 JSON · Pydantic 校验闭环 · RAG(检索增强生成) · Embedding 与余弦检索 · LangChain 1.x · ReAct Agent · 向量数据库(Chroma) · 短期/长期记忆 · 上下文工程 · Agent 系统化评测(evaluator/trace/experiment) · LangGraph(StateGraph/checkpointer/interrupt) · MCP 协议 · A2A 协议 · CrewAI 多 Agent 协作 · 结构化日志 · 异常分类处理与重试退避 · 文件缓存 · pytest 单元测试

## 📅 学习周期
2026 年 5 月开始, 每周7天, 目标:24周 能独立开发 AI Agent
目前进行到第19周。

## 🤖 我的 AI 使用守则（第 3~10 周）
我用 AI 是为了"学得更快"，而不是"逃避思考"。所以我约定：
1. **AI 只当"答疑老师"，不当"代码枪手"。**
   可以问概念、问思路、让它帮我看报错，但不让它直接替我写完整功能。
2. **先自己想、自己写，卡住了再问。**
   每个问题至少独立尝试 15 分钟，再求助 AI。
3. **抄来的每一行都要看懂。**
   凡是参考 AI 的代码，我必须能逐行解释、能自己默写出来——否则就是没学会。
4. **报错先自己读。**
   先看错误类型和行号、自己搜，再问 AI"为什么会这样"。
5. **定期"关掉 AI"自测。**
   每周至少独立完成一个小程序，全程不看任何提示。

## 🤖 我的 AI 使用守则(第 11 周起 · 结对编程)
1. **我先写业务需求单。** 列清楚要做什么、验收标准是什么。
2. **Claude Code 先侦察、出方案，不写代码。** 看代码、看环境，列改动清单和风险。
3. **我复述、确认后才批准。** 方案没过关不动手写。
4. **Claude Code 写代码，但不运行。** 写完停在那，不替我验证。
5. **我自己读关键行、预测结果，再运行对答案。** 跑不跑、跑完是不是对的，我说了算。

## 🚀 怎么跑
这个仓库同时用着三套 Python 环境，哪个文件用哪套，看下面对应表：

### 1. 主环境（Python 3.14.5）—— 大多数文件
覆盖 week1~19 里除下面两组之外的全部文件。运行方式：`py 文件路径.py`

| 库 | 版本 | 库 | 版本 |
|---|---|---|---|
| python-dotenv | 1.2.2 | mcp | 2.3.0 |
| openai | 2.46.0 | pytest | 9.2.0 |
| pydantic | 2.13.4 | httpx | 0.28.1 |
| numpy | 2.5.1 | pandas | 3.0.3 |
| tiktoken | 0.13.0 | matplotlib | 3.11.0 |
| langchain | 1.3.14 | langgraph | 1.2.9 |
| langchain-core | 1.5.1 | langchain-openai | 1.4.1 |
| langchain-chroma | 1.1.0 | langchain-deepseek | 1.1.0 |
| langsmith | 0.10.10 | chromadb | 1.5.9 |
| langgraph-checkpoint-sqlite | 3.1.1 | | |

### 2. `week17/venv_crew`（Python 3.12.10）—— CrewAI 相关
CrewAI 装不进 3.14，单独建的环境。覆盖：week17 的 `*_crew.py`/`save_tool.py`/`attack_tool.py`，week19 的 `crewai_template.py`/`service_crew.py`。
运行方式：`week17\venv_crew\Scripts\python.exe 文件路径.py`

| 库 | 版本 |
|---|---|
| crewai | 1.15.41 |
| python-dotenv | 1.2.4 |
| pydantic | 2.12.5 |
| openai | 2.54.0（间接用到，经 `utils.py` 带入） |

### 3. `week16/venv_b`（Python 3.14.5）—— 只给 `week16/agent.py` 用
`langchain_mcp_adapters` 这个适配器只支持 mcp 1.x，和主环境装的 mcp 2.3.0 冲突，装不到一起，所以单独建了这个环境专门跑这一个文件。
运行方式：`week16\venv_b\Scripts\python.exe week16\agent.py`

| 库 | 版本 |
|---|---|
| mcp | 1.30.0 |
| langchain-mcp-adapters | 0.3.2 |
| langchain | 1.5.0 |
| langchain-core | 1.8.0 |
| python-dotenv | 1.2.4 |

API key 统一放在根目录 `.env` 文件里（不进 git），每个脚本开头 `load_dotenv()` 自动读取。

## 🧩 第19周两个模板
- **`langgraph_template.py`**：单 Agent + 人工审批流程的骨架。适合"查一下 → 调一次模型 → 停下来等人工批准要不要执行"这种需要中断、还要能从中断处恢复的活。套的时候填：Agent 名字/日志文件、输入字段与校验、prepare 节点查什么、调模型的 prompt、审批话术、批准/拒绝各做什么。
- **`crewai_template.py`**：两个角色接力的流水线骨架。适合"先分析判断、再产出交付物"这种分工明确、顺序执行、跑完才问人要不要确认（不需要中途打断）的活。套的时候填：小组名字/日志文件、输入字段与安检规则、两个角色的人设、两个任务各干什么交什么、最终结果怎么处理。`service_crew.py`（客服留言分析+回复）就是照这个模板套出来的例子。

[我的GitHub](https://github.com/huangwenwu-dev/python-learning)
