"""Local Ollama chat with validated model selection and cancellable streaming."""
import asyncio
import json
import os
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal

import httpx
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware
from project_workspace import router as project_router, ProjectRequestLimit
from research_workspace import router as research_router, ResearchRequestLimit
from research_execution import router as research_execution_router
from pydantic import BaseModel, Field
from studio_metrics import host_counters, storage_metrics, manifest_inventory
from connectivity import Connectivity
from news_reference import news_digest
from current_requests import current_request, current_rules, OFFLINE_NOTICE
from grammar_reference import retrieve, reference_prompt
from currency_reference import currency_intent, clarification, currency_answer, local_currency
from online_reference import web_search, web_prompt, verified_release_answer

ROOT = Path(__file__).resolve().parent
OLLAMA_BASE_URL = os.getenv("OLLAMA_BASE_URL", "http://127.0.0.1:11434").rstrip("/")
MODELS = ["deepseek-r1:7b", "llama3.2:latest"]
SYSTEM_PROMPT = (
    "You are a helpful, precise assistant. Respond using clear Markdown, concise paragraphs, "
    "headings and lists when useful. Put code in fenced blocks with a language identifier. "
    "Provide code only when the user requests code or a programming solution. Never add code to general factual answers. "
    "For a simple factual question, give a direct answer in one or two sentences. Avoid unrelated history or details. "
    "Explain assumptions and do not invent facts. "
    "You have no live web access; do not claim to have searched the internet.\n"
    "Always answer in clear English, regardless of the language of the question, sources or chat history.\n"
    "Preserve code, commands, variable names, and necessary technical terms.\n"
    "Preserve foreign-language text only when quoting or correcting it.\n"
    "If the user's wording is ambiguous, ask for clarification."
)


@asynccontextmanager
async def lifespan(app):
    async with httpx.AsyncClient(timeout=httpx.Timeout(300, connect=5)) as client:
        app.state.ollama = client
        app.state.connectivity = Connectivity()
        yield


app = FastAPI(lifespan=lifespan)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1", "[::1]", "testserver"])
app.add_middleware(ProjectRequestLimit)
app.add_middleware(ResearchRequestLimit)
app.include_router(project_router)
app.include_router(research_router)
app.include_router(research_execution_router)
app.mount("/static", StaticFiles(directory=ROOT / "static"), name="static")


class Message(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=40000)


class ChatRequest(BaseModel):
    local_currency: str = Field(default="auto", pattern=r"^(auto|[A-Z]{3})$")
    timezone: str = Field(default="", max_length=80)
    language: Literal["auto", "english", "burmese"] = "english"  # Legacy clients accepted; replies are English.
    mode: Literal["auto", "offline", "online"] = "offline"
    web_topic: Literal["auto", "web", "news"] = "auto"
    freshness: Literal["auto", "any", "day", "week", "month", "year"] = "auto"
    target_version: str = Field(default="", max_length=120)
    grammar_mode: Literal["auto", "on", "off"] = "auto"
    model: Literal["deepseek-r1:7b", "llama3.2:latest"] = "llama3.2:latest"
    messages: list[Message] = Field(min_length=1, max_length=100)


@app.get("/")
def home():
    return FileResponse(ROOT / "static" / "index.html")


@app.get("/connectivity")
async def connectivity():
    online = await app.state.connectivity.check(app.state.ollama)
    return {"mode": "online" if online else "offline"}


@app.get("/studio/metrics")
async def studio_metrics():
    async def inventory(path):
        try:
            response = await app.state.ollama.get(f"{OLLAMA_BASE_URL}/api/{path}", timeout=2)
            response.raise_for_status()
            rows = response.json()["models"]
            return [{"name": row["name"], "size": row.get("size"), "vram": row.get("size_vram")}
                    for row in rows]
        except (httpx.HTTPError, KeyError, TypeError, ValueError):
            return None

    counters, storage, loaded, installed = await asyncio.gather(
        asyncio.to_thread(host_counters), asyncio.to_thread(storage_metrics),
        inventory("ps"), inventory("tags"))
    if installed is None and httpx.URL(OLLAMA_BASE_URL).host in {"localhost", "127.0.0.1", "::1"}:
        installed = await asyncio.to_thread(manifest_inventory)
    return {**counters, **storage, "loaded": loaded, "installed": installed}


@app.get("/models")
async def models():
    try:
        response = await app.state.ollama.get(f"{OLLAMA_BASE_URL}/api/tags", timeout=5)
        response.raise_for_status()
        installed = {item["name"] for item in response.json().get("models", [])}
        return {"models": [{"id": model, "installed": model in installed or f"{model}:latest" in installed} for model in MODELS]}
    except (httpx.HTTPError, ValueError, KeyError):
        raise HTTPException(503, "Cannot reach Ollama. Start it with ollama serve, then refresh models.")


def event(data):
    return json.dumps(data) + "\n"


@app.post("/chat")
async def chat(body: ChatRequest):
    if body.messages[-1].role != "user":
        raise HTTPException(422, "The last message must be from the user.")
    if sum(len(m.content) for m in body.messages) > 120000:
        raise HTTPException(422, "This conversation is too long. Please start a new chat.")

    automatic = body.mode == "auto"
    if automatic:
        online = await app.state.connectivity.check(app.state.ollama, fresh=True)
        body = body.model_copy(update={"mode": "online" if online else "offline"})

    sources, reference_note = retrieve(body.messages, body.grammar_mode)
    base_prompt = SYSTEM_PROMPT + reference_prompt(sources, reference_note)
    base_prompt += "\nOnly when providing requested code, state the target language/library/database version and dependencies. Do not invent minimum supported versions. Ask which SQL engine if unspecified. Never claim code was tested unless it was executed.\n"
    if body.target_version:
        base_prompt += "User-specified target version: " + body.target_version + "\n"

    question = body.messages[-1].content
    language = "english"
    users = [m.content for m in body.messages if m.role == "user"]
    is_currency, currency = currency_intent(question, users[-2] if len(users) > 1 else "")

    current_kind, search_question, followup = current_request(body.messages)
    currency_note = ""
    if is_currency and not currency:
        currency, currency_note = local_currency(body.local_currency, body.timezone)

    async def generate():
        prompt = base_prompt
        if automatic:
            yield event({"mode": body.mode})
        if is_currency and body.mode == "online":
            if not currency:
                yield event({"content": clarification(language), "done": True})
                return
            if body.mode != "online":
                text = "ယနေ့ ငွေလဲနှုန်းကို စစ်ရန် Online mode ကို ရွေးပါ။ Offline mode တွင် လက်ရှိနှုန်းကို အတည်မပြုနိုင်ပါ။" if language == "burmese" else "Switch to Online mode to check the current USD exchange rate. Offline mode cannot verify today’s rate."
                yield event({"content": text, "done": True})
                return
            yield event({"status": "Checking the exchange-rate service…"})
            text, web = await currency_answer(app.state.ollama, currency, language)
            if web:
                if currency_note:
                    text += "\n\n" + currency_note
                yield event({"web": web})
            yield event({"content": text, "done": True})
            return
        if body.mode == "online" and current_kind in ("news", "updates"):
            yield event({"status": "Checking dated local and world news from selected publishers…"})
            text, web = await news_digest(search_question or question, body.timezone)
            yield event({"web": web})
            yield event({"content": text, "done": True})
            return
        if current_kind and body.mode == "online":
            if followup:
                yield event({"content": followup, "done": True})
                return
            if body.mode != "online":
                yield event({"content": OFFLINE_NOTICE, "done": True})
                return
            prompt += current_rules(current_kind)
        if body.mode == "online":
            yield event({"status": "Searching the web…"})
            topic = "news" if current_kind == "news" else body.web_topic
            freshness = "day" if current_kind == "news" and body.freshness == "auto" else body.freshness
            if current_kind in ("gold", "price"):
                benchmark = "current global gold spot price USD per troy ounce quote timestamp" if current_kind == "gold" else search_question + " international benchmark price timestamp"
                local, global_result = await asyncio.gather(
                    web_search(search_question, body.target_version, "web", freshness),
                    web_search(benchmark, "", "web", freshness))
                web = {**local, "query": local["query"] + " | Global comparison: " + global_result["query"], "sources": []}
                seen = set()
                for scope, result in [("Local/requested market", local), ("Global comparison", global_result)]:
                    if not result["sources"]:
                        web["note"] = (web.get("note", "") + " " + scope + ": no sources retrieved.").strip()
                    for source in result["sources"][:3]:
                        if source["url"] not in seen:
                            seen.add(source["url"])
                            web["sources"].append({**source, "id": f"W{len(seen)}", "scope": scope, "content": source["content"][:1500]})
            else:
                web = await web_search(search_question, body.target_version, topic, freshness)
            prompt = prompt.replace("You have no live web access; do not claim to have searched the internet.", "Use only the provided web evidence for current information. Give a clear answer, useful supporting details and source citations. Separate supported facts from general background; do not invent details to make an answer longer.") + web_prompt(web)
            yield event({"web": {**web, "sources": [{k: v for k, v in source.items() if k != "content"} for source in web["sources"]]}, "status": "Generating answer…"})
            if not web["sources"]:
                text = "လက်ရှိ ဝဘ်အချက်အလက်ကို ရှာမတွေ့ပါ။ မေးခွန်းကို ပိုမိုတိကျစွာရေးပြီး ပြန်စမ်းပါ၊ သို့မဟုတ် အထွေထွေအဖြေအတွက် Offline mode ကို ရွေးပါ။" if language == "burmese" else "I could not retrieve current web sources for this question. Please try a more specific search or try again later. I cannot verify today’s information without sources."
                yield event({"content": text, "done": True})
                return
            if current_kind in ("gold", "price"):
                # Search snippets have no verified quote time. Never let the model
                # relabel retrieval time as a market-price timestamp.
                lines = ["I found price references, but **I could not verify a current quote and its quote timestamp**. I will not label search-snippet prices as today’s price."]
                for scope in ("Local/requested market", "Global comparison"):
                    refs = [source for source in web["sources"] if source.get("scope") == scope]
                    lines.append("\n**" + scope + "**")
                    lines.append("Retrieved references: " + ", ".join("[" + source["id"] + "]" for source in refs) if refs else "No matching references retrieved.")
                if current_kind == "gold":
                    lines.append("\nThe global comparison is gold spot in USD per troy ounce. Local purity, weight units, premiums and buy/sell prices can differ.")
                lines.append("\nOpen the sources below to check their live quotes. Buy/sell ranges are unavailable unless a source explicitly provides them. The search time below is not a quote time.")
                yield event({"content": "\n\n".join(lines), "done": True})
                return
            verified = verified_release_answer(body.messages[-1].content, web)
            if verified:
                yield event({"content": verified, "done": True})
                return
        else:
            prompt += "\nOFFLINE MODE: No web search was performed. Answer directly using model knowledge and provide helpful background. For time-sensitive questions clearly say that current facts cannot be verified offline; never invent today’s events, live weather or prices.\n"
        if sources or reference_note:
            yield event({"sources": [{k: v for k, v in source.items() if k != "text"} for source in sources], "reference_note": reference_note})
        prompt += "\nRESPONSE LANGUAGE: " + ("Burmese Unicode" if language == "burmese" else "English") + ". Answer in this language, regardless of the source language, prior replies, currency, or timezone. Do not switch to Thai because a source mentions Thailand or THB.\n"
        try:
            async with app.state.ollama.stream(
                "POST", f"{OLLAMA_BASE_URL}/api/chat",
                json={"model": body.model, "messages": [{"role": "system", "content": prompt}] + [m.model_dump() for m in body.messages],
                      "stream": True, "keep_alive": "5m", "options": {"num_ctx": 8192, "temperature": 0.2}},
            ) as response:
                if response.status_code == 404:
                    yield event({"error": f"Model not installed. Run ollama pull {body.model}, then refresh models."})
                    return
                response.raise_for_status()
                async for line in response.aiter_lines():
                    if not line:
                        continue
                    data = json.loads(line)
                    if data.get("error"):
                        yield event({"error": str(data["error"])})
                        return
                    message = data.get("message", {})
                    yield event({"content": message.get("content", ""), "thinking": message.get("thinking", ""), "done": data.get("done", False)})
                    if data.get("done"):
                        return
                yield event({"error": "The model connection ended early. Please try again."})
        except httpx.TimeoutException:
            yield event({"error": "The model took too long to respond. Try again or choose a different model."})
        except httpx.HTTPError:
            yield event({"error": "Cannot reach Ollama. Check that ollama serve is running and try again."})
        except (ValueError, TypeError, AttributeError):
            yield event({"error": "Ollama returned an invalid response. Please try again."})

    return StreamingResponse(generate(), media_type="application/x-ndjson", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("Ai_agent:app", host="127.0.0.1", port=8000, reload=True)
