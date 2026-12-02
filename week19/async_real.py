import asyncio
import time

from dotenv import load_dotenv
from langchain.chat_models import init_chat_model

load_dotenv()
llm = init_chat_model("deepseek-v4-pro", model_provider="deepseek", max_retries=0)


async def ask_city(city):
    print(f"{city} 开始")
    resp = await llm.ainvoke(f"用20个字介绍{city}")
    print(f"{city} 结束")
    print(resp.content)
    return city


async def main():
    cities = ["哈尔滨", "成都", "三亚"]

    t = time.perf_counter()
    for city in cities:
        await ask_city(city)
    print(f"串行用时 {time.perf_counter() - t:.1f} 秒")

    t = time.perf_counter()
    await asyncio.gather(*(ask_city(city) for city in cities))
    print(f"并发用时 {time.perf_counter() - t:.1f} 秒")


asyncio.run(main())
