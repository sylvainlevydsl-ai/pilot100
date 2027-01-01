import os
from fastapi import FastAPI, Header, HTTPException
from pydantic import BaseModel
from polyphony_engine import run_debate

app = FastAPI()

API_KEY = os.getenv("DEBATE_API_KEY")


class DebateRequest(BaseModel):
    topic: str
    rounds: int = 2


@app.get("/")
def health():
    return {"status": "ok", "service": "polyphony-engine"}


@app.post("/debate")
def debate(req: DebateRequest, x_api_key: str = Header(default=None)):
    if not API_KEY:
        raise HTTPException(status_code=503, detail="Clé d'accès non configurée sur le service.")
    if x_api_key != API_KEY:
        raise HTTPException(status_code=401, detail="Non autorisé.")
    transcript = run_debate(req.topic, req.rounds)
    return transcript or {"error": "moins de deux IA disponibles"}
