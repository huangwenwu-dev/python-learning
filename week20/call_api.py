import httpx

r = httpx.get("http://127.0.0.1:8000/price/香蕉")
print(r.status_code, r.json())

r = httpx.post("http://127.0.0.1:8000/order", json={"name": "苹果", "qty": 3})
print(r.status_code, r.json())

r = httpx.post("http://127.0.0.1:8000/order", json={"name": "苹果"})
print(r.status_code)