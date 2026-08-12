import os
from typing import TypedDict, List, Dict, Any
from langgraph.graph import StateGraph, END

from app.chunks import get_or_create_collection
from app.structured_prompt import build_policy_prompt, build_general_prompt
from pydantic import BaseModel, Field

class AskRequest(BaseModel):
    query: str
    
class AskResponse(BaseModel):
    answer: str = Field(..., description="The final answer text shown to the user.")
    sources: List[str] = Field(
        default_factory=list,
        description="Chunk/document IDs used to ground the answer. Empty for general_question answers.",
    )
    confidence: float = Field(
        ..., ge=0.0, le=1.0, description="Confidence score between 0 and 1."
    )
    
    
POLICY_KEYWORDS = [
    "delivery",
    "return",
    "refund",
    "membership",
    "tracking",
    "cancel",
    "gift card",
    "support hours",
]

TOP_K = 3
SNIPPET_LEN = 200

class GraphState(TypedDict, total=False):
    query :str
    intent : str
    retrieved_chunks : List[Dict[str, Any]]
    response : AskResponse
    
def _is_mock_mode()-> bool:
    return os.environ.get("MOCK_LLM", "1") != "0"
    
# Node 1: classify_intent

def classify_intent(state: GraphState) -> GraphState:
    query = state["query"]

    if _is_mock_mode():
        lowered = query.lower()
        intent = "policy_question" if any(kw in lowered for kw in POLICY_KEYWORDS) else "general_question"
    else:
        
        from app.llm import _call_raw_llm  # local import to avoid requiring `requests` in mock-only use

        classify_prompt = (
            "Classify the following user question as exactly one word: "
            "'policy_question' if it relates to Zepto's delivery, returns, refunds, membership, "
            "order tracking, cancellations, gift cards, or support hours, otherwise 'general_question'.\n"
            f"Question: {query}\nAnswer with exactly one word."
        )
        try:
            raw = _call_raw_llm(classify_prompt).strip().lower()
            intent = "policy_question" if "policy" in raw else "general_question"
        except Exception:
            
            lowered = query.lower()
            intent = "policy_question" if any(kw in lowered for kw in POLICY_KEYWORDS) else "general_question"

    return {**state, "intent": intent}


def _route_from_intent(state: GraphState) -> str:
    return "retrieve_and_answer" if state["intent"] == "policy_question" else "direct_answer"

# Node 2: retrieve_and_answer (policy_question branch)

def retrieve_and_answer(state: GraphState) -> GraphState:
    query = state["query"]
    collection = get_or_create_collection()

    results = collection.query(query_texts=[query], n_results=TOP_K)
    ids = results["ids"][0]
    documents = results["documents"][0]
    distances = results["distances"][0]

    retrieved_chunks = [
        {"id": ids[i], "document": documents[i], "distance": distances[i]} for i in range(len(ids))
    ]
    top_chunk = retrieved_chunks[0]

    if _is_mock_mode():
        snippet = top_chunk["document"][:SNIPPET_LEN]
        answer_text = f"Based on the retrieved context: {snippet}"
        response = AskResponse(
            answer=answer_text,
            sources=[c["id"] for c in retrieved_chunks],
            confidence=1.0,
        )
    else:
        from app.llm import call_llm_structured

        prompt = build_policy_prompt(
            context=top_chunk["document"], doc_id=top_chunk["id"], query=query
        )
        response = call_llm_structured(prompt)

    return {**state, "retrieved_chunks": retrieved_chunks, "response": response}

   
 
# Node 3: direct_answer (general_question branch)

def direct_answer(state: GraphState) -> GraphState:
    query = state["query"]

    if _is_mock_mode():
        response = AskResponse(
            answer="I can only answer questions about Zepto policies right now.",
            sources=[],
            confidence=0.5,
        )
    else:
        from app.llm import call_llm_structured

        prompt = build_general_prompt(query=query)
        response = call_llm_structured(prompt)

    return {**state, "response": response}



# Build the graph

def build_graph():
    graph = StateGraph(GraphState)
    graph.add_node("classify_intent", classify_intent)
    graph.add_node("retrieve_and_answer", retrieve_and_answer)
    graph.add_node("direct_answer", direct_answer)

    graph.set_entry_point("classify_intent")
    graph.add_conditional_edges(
        "classify_intent",
        _route_from_intent,
        {"retrieve_and_answer": "retrieve_and_answer", "direct_answer": "direct_answer"},
    )
    graph.add_edge("retrieve_and_answer", END)
    graph.add_edge("direct_answer", END)

    return graph.compile()


_compiled_graph = None


def get_graph():
    global _compiled_graph
    if _compiled_graph is None:
        _compiled_graph = build_graph()
    return _compiled_graph