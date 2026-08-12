from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException

from app.graph import AskResponse, AskRequest, get_graph
from app.chunks import get_or_create_collection


@asynccontextmanager
async def lifespan(app: FastAPI):
    # --- startup ---
    get_or_create_collection()
    get_graph()
    yield
    # --- shutdown ---
    # (nothing to clean up yet)


app = FastAPI(
    title="Zepto Policy RAG Service",
    description="GenAI service that routes queries through a LangGraph pipeline "
    "to answer Zepto policy questions grounded in a document corpus.",
    version="1.0.0",
    lifespan=lifespan,
)


@app.get("/")
def root():
    return {"status": "ok", "message": "Zepto Policy RAG Service is running. POST to /ask."}


@app.post("/ask", response_model=AskResponse)
def ask(request: AskRequest) -> AskResponse:
    if not request.query or not request.query.strip():
        raise HTTPException(status_code=400, detail="query must not be empty")

    graph = get_graph()
    final_state = graph.invoke({"query": request.query})
    response: AskResponse = final_state["response"]
    return response