import os
import glob

import chromadb
from chromadb.utils import embedding_functions


DOCS_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "docs")
CHROMA_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "chroma_db")
COLLECTION_NAME = "zepto_docs"


_embedding_function = embedding_functions.ONNXMiniLM_L6_V2()

_client = chromadb.PersistentClient(path=CHROMA_DIR)


def _load_documents():
    paths = sorted(glob.glob(os.path.join(DOCS_DIR, "*.txt")))
    ids, texts, metadatas = [], [], []
    for path in paths:
        doc_id = os.path.splitext(os.path.basename(path))[0]  # e.g. "doc_01"
        with open(path, "r", encoding="utf-8") as f:
            text = f.read().strip()
        ids.append(doc_id)
        texts.append(text)
        metadatas.append({"source": os.path.basename(path)})
    return ids, texts, metadatas


def get_or_create_collection():
    collection = _client.get_or_create_collection(
        name = COLLECTION_NAME, embedding_function = _embedding_function
    )
    if collection.count() == 0:
        ids,texts,metadatas = _load_documents()
        collection.add(ids = ids, documents=texts, metadatas= metadatas)
    return collection


def rebuild_collection():
    try:
        _client.delete_collection(COLLECTION_NAME)
    except Exception:
        pass
    return get_or_create_collection()

if __name__ == "__main__":
    col = rebuild_collection()
    print(f" Ingested {col.count()} documents into chromaDB collection'{COLLECTION_NAME}'.")






