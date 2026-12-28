from fastapi import FastAPI

from app.assistant import answer
from app.db import feedback_rows
from app.shipping import shipping_cost

app = FastAPI()


@app.post("/chat")
def chat(body: dict):
    return {"reply": answer(body["messages"])}


@app.post("/feedback")
def feedback(body: dict):
    feedback_rows.append({"thumbs_up": body["thumbs_up"]})
    return {"ok": True}


@app.get("/shipping")
def shipping(region: str, weight_kg: float):
    return {"cost": shipping_cost(region, weight_kg)}
