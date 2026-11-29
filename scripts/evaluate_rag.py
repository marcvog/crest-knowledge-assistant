from dotenv import load_dotenv
from langfuse import get_client

from crest_knowledge_assistant.evaluation.groundedness import (
    groundedness_evaluator,
)
from crest_knowledge_assistant.rag.rag_pipeline import RAGPipeline

load_dotenv()

langfuse = get_client()
rag = RAGPipeline()

dataset = langfuse.get_dataset("crest/crest-rag-evaluation-v1")


def evaluate_item(*, item, **kwargs):
    question = item.input["question"]

    answer, hits = rag.answer(question)

    context = "\n\n".join(f"[{i}] {hit.text}" for i, hit in enumerate(hits, start=1))

    return {
        "answer": answer,
        "context": context,
        "hit_count": len(hits),
    }


result = dataset.run_experiment(
    name="crest-rag-baseline-v1",
    description="CREST semantic RAG pipeline with groundedness evaluation",
    task=evaluate_item,
    evaluators=[groundedness_evaluator],
    max_concurrency=1,
)

print(result.format(include_item_results=True))

langfuse.flush()
