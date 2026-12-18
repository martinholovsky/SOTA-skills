from fastapi import FastAPI

app = FastAPI()


@app.get(
    "/orders/{oid}",
    response_model=OrderOut,
)
async def get_order(oid: int):
    return await db.get(Order, oid)
