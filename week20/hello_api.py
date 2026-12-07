from fastapi import FastAPI
from pydantic import BaseModel, Field
from fastapi import HTTPException

app = FastAPI(title="小店接口")

PRICES = {"苹果": 5, "香蕉": 3}

@app.get("/hello")
def hello():
    return {"msg": "今天苹果打折"}

@app.get("/price/{name}")
def get_price(name: str):
    if name not in PRICES:
        raise HTTPException(status_code=404, detail="没这个货")
    return {"name": name, "price": PRICES[name]}

class Order(BaseModel):
    name: str = Field(min_length=1)
    qty: int = Field(ge=1, le=99)

@app.post("/order")
def make_order(order: Order):
    print("make_order 被调用了:", order)
    price = PRICES.get(order.name)
    if price is None:
        return {"ok": False, "note": "没这个货"}
    return {"ok": True, "total": price * order.qty}