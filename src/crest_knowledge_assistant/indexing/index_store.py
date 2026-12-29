import json
from pathlib import Path

from crest_knowledge_assistant.models.document_version import DocumentVersion
from crest_knowledge_assistant.models.extraction_version import ExtractionVersion
from crest_knowledge_assistant.models.index_document import IndexDocument
from crest_knowledge_assistant.models.index_version import IndexVersion
from crest_knowledge_assistant.models.semantic_entity import SemanticEntity

path = Path(__file__).resolve()
while not (path / "pyproject.toml").exists():
    path = path.parent

PROJECT_ROOT = path

VERSION_DIR = PROJECT_ROOT / "version"
INDEX_DIR = PROJECT_ROOT / "index"
DOCUMENT_DIR = PROJECT_ROOT / "documents"

VERSION_STORE = VERSION_DIR / "index_versions.json"
EXTRACTION_VERSION_STORE = VERSION_DIR / "extraction_version.json"
DOCUMENT_VERSION_STORE = VERSION_DIR / "document_version.json"
ENTITY_STORE = INDEX_DIR / "semantic_entities.jsonl"
DOCUMENT_STORE = DOCUMENT_DIR / "index_documents.json"


class IndexStore:
    def __init__(
        self, entity_path: Path = ENTITY_STORE, document_path: Path = DOCUMENT_STORE
    ) -> None:
        self.entity_path = entity_path
        self.document_path = document_path

    def save_version(self, version: IndexVersion) -> None:
        VERSION_DIR.mkdir(
            parents=True,
            exist_ok=True,
        )
        with VERSION_STORE.open("w", encoding="utf-8") as file:
            json.dump(version.to_dict(), file)
            file.write("\n")

    def save_extraction_version(self, version: ExtractionVersion) -> None:
        VERSION_DIR.mkdir(
            parents=True,
            exist_ok=True,
        )
        with EXTRACTION_VERSION_STORE.open("w", encoding="utf-8") as file:
            json.dump(version.to_dict(), file, indent=4)
            file.write("\n")

    def load_extraction_version(self) -> ExtractionVersion:
        with EXTRACTION_VERSION_STORE.open("r", encoding="utf-8") as file:
            data = json.load(file)

        return ExtractionVersion.from_dict(data)

    def invalidate_extraction_version(self) -> None:
        EXTRACTION_VERSION_STORE.unlink(missing_ok=True)

    def save_document_version(self, version: DocumentVersion) -> None:
        VERSION_DIR.mkdir(
            parents=True,
            exist_ok=True,
        )
        with DOCUMENT_VERSION_STORE.open("w", encoding="utf-8") as file:
            json.dump(version.to_dict(), file, indent=4)
            file.write("\n")

    def load_document_version(self) -> DocumentVersion:
        with DOCUMENT_VERSION_STORE.open("r", encoding="utf-8") as file:
            data = json.load(file)

        return DocumentVersion.from_dict(data)

    def invalidate_document_version(self) -> None:
        DOCUMENT_VERSION_STORE.unlink(missing_ok=True)

    def save_entities(self, entities: list[SemanticEntity]) -> None:
        INDEX_DIR.mkdir(
            parents=True,
            exist_ok=True,
        )
        with self.entity_path.open("w", encoding="utf-8") as file:
            for entity in entities:
                json.dump(entity.to_dict(), file)
                file.write("\n")

    def load_entities(self) -> list[SemanticEntity]:
        entities = []
        with self.entity_path.open("r", encoding="utf-8") as file:
            for line in file:
                data = json.loads(line)
                entity = SemanticEntity.from_dict(data)
                entities.append(entity)
        return entities

    def save_documents(self, documents: list[IndexDocument]) -> None:
        DOCUMENT_DIR.mkdir(
            parents=True,
            exist_ok=True,
        )
        with self.document_path.open("w", encoding="utf-8") as file:
            for document in documents:
                json.dump(document.to_dict(), file)
                file.write("\n")

    def load_documents(self) -> list[IndexDocument]:
        documents = []
        with self.document_path.open("r", encoding="utf-8") as file:
            for line in file:
                data = json.loads(line)
                document = IndexDocument.from_dict(data)
                documents.append(document)
        return documents
