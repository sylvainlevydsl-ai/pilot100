import os
import sys
import json
from datetime import datetime
from pathlib import Path
from abc import ABC, abstractmethod

DEBATES_DIR = Path("debates")
DEBATES_DIR.mkdir(exist_ok=True)

class AIProvider(ABC):
    name: str
    @abstractmethod
    def available(self) -> bool: ...
    @abstractmethod
    def ask(self, prompt: str) -> str: ...

class OpenAIProvider(AIProvider):
    name = "ChatGPT"
    def __init__(self):
        self.key = os.getenv("OPENAI_API_KEY")
    def available(self):
        return bool(self.key)
    def ask(self, prompt: str) -> str:
        from openai import OpenAI
        client = OpenAI(api_key=self.key)
        resp = client.chat.completions.create(
            model="gpt-4o",
            messages=[{"role": "user", "content": prompt}],
        )
        return resp.choices[0].message.content

class AnthropicProvider(AIProvider):
    name = "Claude"
    def __init__(self):
        self.key = os.getenv("ANTHROPIC_API_KEY")
    def available(self):
        return bool(self.key)
    def ask(self, prompt: str) -> str:
        from anthropic import Anthropic
        client = Anthropic(api_key=self.key)
        resp = client.messages.create(
            model="claude-sonnet-5-5",
            max_tokens=1200,
            messages=[{"role": "user", "content": prompt}],
        )
        return next((b.text for b in resp.content if getattr(b, "type", None) == "text"), "")

class MistralProvider(AIProvider):
    name = "Mistral"
    def __init__(self):
        self.key = os.getenv("MISTRAL_API_KEY")
    def available(self):
        return bool(self.key)
    def ask(self, prompt: str) -> str:
        from mistralai import Mistral
        client = Mistral(api_key=self.key)
        resp = client.chat.complete(
            model="mistral-large-latest",
            messages=[{"role": "user", "content": prompt}],
        )
        return resp.choices[0].message.content

# Pour ajouter une IA plus tard (Gemini, DeepSeek, ...) :
# écrire une classe du même type et l'ajouter ci-dessous. Rien d'autre à modifier.
PROVIDERS = [OpenAIProvider(), AnthropicProvider(), MistralProvider()]


def consigne_second_tour(nom, sujet, reponses):
    autres = "\n\n".join(
        f"[{n}]\n{texte}" for n, texte in reponses.items() if n != nom
    )
    return f"""Tu es {nom}. Sujet du débat : {sujet}

TA RÉPONSE INITIALE
{reponses[nom]}

RÉPONSE DES AUTRES VOIX
{autres}

Tu as le devoir de signaler tout désaccord substantiel et motivé.
N'invente jamais un désaccord pour la forme.
Ne parle pas de ta propre réponse comme de celle d'un tiers.

Réponds en 300 mots maximum, dans cet ordre :
1. DÉSACCORD : cite mot pour mot la phrase que tu contestes et son auteur,
   puis explique pourquoi elle est fausse, fragile ou incomplète.
   Sinon, écris « Aucun désaccord substantiel », nomme le point
   le plus contestable et dis pourquoi il résiste à l'examen.
2. CE QUE J'ABANDONNE : cite la phrase de ta réponse que tu retires,
   ou écris « Rien » et justifie-le.
3. CE QUI RESTE OUVERT : formule la divergence que l'auteur doit trancher,
   ou écris « Rien à trancher ».

Une nuance ou une reformulation n'est pas un désaccord.
Ne fais pas de synthèse : la décision appartient à l'auteur."""


def run_debate(topic: str, rounds: int = 2):
    active = [p for p in PROVIDERS if p.available()]
    skipped = [p for p in PROVIDERS if not p.available()]
    print(f"IA actives : {[p.name for p in active]}")
    if skipped:
        print(f"IA absentes (clé manquante, ignorées) : {[p.name for p in skipped]}")
    if len(active) < 2:
        print("Moins de deux IA disponibles : pas de confrontation possible.")
        return

    transcript = {"topic": topic, "started": datetime.now().isoformat(), "rounds": []}

    round1 = {}
    for p in active:
        try:
            round1[p.name] = p.ask(topic)
        except Exception as e:
            round1[p.name] = f"[panne : {e}]"
    transcript["rounds"].append({"type": "positions_initiales", "responses": round1})

    previous = round1
    for r in range(2, rounds + 1):
        confrontation = {}
        for p in active:
            confront_prompt = consigne_second_tour(p.name, topic, previous)
            try:
                confrontation[p.name] = p.ask(confront_prompt)
            except Exception as e:
                confrontation[p.name] = f"[panne : {e}]"
        transcript["rounds"].append({"type": f"confrontation_{r}", "responses": confrontation})
        previous = confrontation

    transcript["ended"] = datetime.now().isoformat()
    save(transcript)
    return transcript

def save(transcript: dict):
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    json_path = DEBATES_DIR / f"debat_{stamp}.json"
    md_path = DEBATES_DIR / f"debat_{stamp}.md"
    json_path.write_text(json.dumps(transcript, ensure_ascii=False, indent=2), encoding="utf-8")
    lines = [f"# Débat Polyphony — {transcript['topic']}", ""]
    for rnd in transcript["rounds"]:
        lines.append(f"## {rnd['type']}")
        for name, text in rnd["responses"].items():
            lines.append(f"### {name}")
            lines.append(text)
            lines.append("")
    md_path.write_text("\n".join(lines), encoding="utf-8")
    print(f"\nDébat enregistré : {json_path} / {md_path}")

if __name__ == "__main__":
    if len(sys.argv) < 2:
        print('Usage : python3 polyphony_engine.py "Sujet du débat"')
        sys.exit(1)
    run_debate(" ".join(sys.argv[1:]))
