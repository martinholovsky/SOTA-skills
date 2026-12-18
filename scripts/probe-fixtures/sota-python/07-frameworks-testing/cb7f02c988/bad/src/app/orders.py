from fastapi import FastAPI

app = FastAPI()


@app.get("/orders", response_model=list[OrderOut])
async def list_orders():
    return await db.all(Order)


@app.post("/orders")
async def create_order(o: OrderIn):
    return await db.add(Order(**o.model_dump()))
