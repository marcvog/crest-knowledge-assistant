import os
import sys

from dotenv import load_dotenv
from langfuse import get_client

from crest_knowledge_assistant.indexing.embedder import Embedder
from crest_knowledge_assistant.indexing.index_store import PROJECT_ROOT
from crest_knowledge_assistant.indexing.vector_store import SearchHit, VectorStore
from crest_knowledge_assistant.rag.generator import Generator
from crest_knowledge_assistant.rag.model_factory import create_chat_model

load_dotenv()
langfuse = get_client()


def _require_env(name: str) -> str:
    value = os.getenv(name)

    if not value:
        raise RuntimeError(f"Missing required environment variable: {name!r}")

    return value


embedding_provider = _require_env("EMBEDDING_PROVIDER")
embedding_model = _require_env("EMBEDDING_MODEL")
embedding_dimensions: int = int(_require_env("EMBEDDING_DIMENSIONS"))

uri = _require_env("MILVUS_URI")
token = _require_env("MILVUS_KEY")
collection = _require_env("MILVUS_COLLECTION")

# uri = "db/milvus.db"
# token = None

llm_provider = os.getenv("LLM_PROVIDER", "openai")
llm_model = os.getenv("LLM_MODEL", "gpt-5-mini")

sys.path.append(PROJECT_ROOT)

model = create_chat_model(
    provider=llm_provider,
    model=llm_model,
)


class RAGPipeline:
    def __init__(self):
        self.generator = Generator(model=model)
        self.embedder = Embedder(
            embedding_model, embedding_dimensions, provider=embedding_provider
        )
        self.vector_store = VectorStore(uri, collection, embedding_dimensions, token)

    def retrieve(self, question: str, top_k: int = 5) -> list[SearchHit]:
        query_vector = self.embedder.embed_text(question)
        return self.vector_store.search(query_vector, top_k=top_k)

    def generate(
        self,
        question: str,
        hits: list[SearchHit],
        history: list[dict[str, str]] | None = None,
    ) -> str:

        context_block = "\n\n".join(
            (
                f"[{i + 1}] "
                f"(Source: {h.metadata['source_file']}, "
                f"lines {h.metadata['start_line']}-{h.metadata['end_line']})\n"
                f"{h.text}"
            )
            for i, h in enumerate(hits)
        )

        prompt = langfuse.get_prompt("crest-rag-system")
        system = prompt.compile()

        messages = [
            {"role": "system", "content": system},
        ]

        if history:
            messages.extend(history)

        messages.append(
            {
                "role": "user",
                "content": (
                    f"Retrieved context:\n{context_block}\n\nQuestion: {question}"
                ),
            }
        )

        return self.generator.generate(
            messages,
            langfuse_prompt=prompt,
        )

    def answer(
        self,
        question: str,
        top_k: int = 5,
        history: list[dict[str, str]] | None = None,
    ) -> tuple[str, list[SearchHit]]:

        with langfuse.start_as_current_observation(
            as_type="span",
            name="semantic-retrieval",
            input={"question": question, "top_k": top_k},
            metadata={
                "embedding_provider": self.embedder.provider,
                "embedding_model": self.embedder.model,
                "embedding_dimensions": self.embedder.dimensions,
                "collection_name": self.vector_store.collection_name,
                "vector_dimensions": self.vector_store.vector_dimension,
            },
        ) as retrieval_span:
            hits = self.retrieve(question, top_k)

            retrieval_span.update(
                output={
                    "hit_count": len(hits),
                    "retrieved_entities": [
                        {
                            "name": hit.metadata["qualified_name"],
                            "source_file": hit.metadata["source_file"],
                            "score": hit.score,
                        }
                        for hit in hits
                    ],
                }
            )

        _answer = self.generate(question, hits, history=history)
        return _answer, hits


def main() -> None:
    rag = RAGPipeline()

    question = input("Question: ")

    hits = rag.retrieve(question)

    print("\nRetrieved documents:\n")

    for i, hit in enumerate(hits, start=1):
        print(f"{i}. {hit.metadata['qualified_name']} (score={hit.score:.4f})")

    answer = rag.generate(question, hits)

    print("\nAnswer:\n")
    print(answer)


if __name__ == "__main__":
    main()
