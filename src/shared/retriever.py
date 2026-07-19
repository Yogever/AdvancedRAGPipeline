from langchain_ollama import OllamaEmbeddings
from langchain_qdrant import QdrantVectorStore

from shared.config import PipelineConfig
from shared.reranker import wrap_with_reranking


def build_vectorstore(config: PipelineConfig) -> QdrantVectorStore:
    embeddings = OllamaEmbeddings(model=config.embedding_model_id, base_url=config.ollama_base_url)
    return QdrantVectorStore.from_existing_collection(
        embedding=embeddings,
        collection_name=config.qdrant_collection_name,
        url=f"http://{config.qdrant_host}:{config.qdrant_port}",
        content_payload_key="content",
    )


def build_retriever(config: PipelineConfig, k: int):
    vectorstore = build_vectorstore(config)
    if not config.rerank_enabled:
        return vectorstore.as_retriever(search_kwargs={"k": k})
    base_retriever = vectorstore.as_retriever(search_kwargs={"k": max(config.rerank_fetch_k, k)})
    return wrap_with_reranking(base_retriever, config, k)
