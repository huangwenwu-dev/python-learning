import asyncio
import time

async def ask(name, sec):
    print(f"{name} 开始")
    await asyncio.sleep(sec)   # 假装在等 DeepSeek
    print(f"{name} 结束")
    return name

async def main():
    t = time.perf_counter()
    for n in ["A", "B", "C"]:
        await ask(n, 2)
    print(f"串行用时 {time.perf_counter() - t:.1f} 秒")

    t = time.perf_counter()
    results = await asyncio.gather(ask("A", 2), ask("B", 2), ask("C", 2))
    print(results)
    print(f"并发用时 {time.perf_counter() - t:.1f} 秒")

asyncio.run(main())