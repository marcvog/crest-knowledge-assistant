from datetime import UTC, datetime
from uuid import uuid4

from crest_knowledge_assistant.file_utils import (
    clear_generated_files,
    compute_artifact_checksum,
)
from crest_knowledge_assistant.git_utils import get_git_state
from crest_knowledge_assistant.indexing.index_store import (
    DOCUMENT_DIR,
    INDEX_DIR,
    PROJECT_ROOT,
    IndexStore,
)
from crest_knowledge_assistant.models.document_version import DocumentVersion
from crest_knowledge_assistant.models.index_document import IndexDocument
from crest_knowledge_assistant.models.semantic_entity import SemanticEntity


class DocumentBuilder:
    def __init__(self) -> None:
        self.semantic_entities: list[SemanticEntity] = []
        self.index_documents: list[IndexDocument] = []
        self.store = IndexStore()

    def build(self, entity: SemanticEntity) -> IndexDocument:
        return IndexDocument(
            fragment_id=entity.id,
            entity_id=entity.id,
            text=self.build_text(entity),
            metadata=self.build_metadata(entity),
        )

    def build_text(self, entity: SemanticEntity) -> str:
        parts: list[str] = []

        parts.append(f"Kind: {entity.kind.value}")
        if entity.test_suite and entity.test_macro:
            parts.append(f"Test suite: {entity.test_suite}")
            parts.append(f"Test macro: {entity.test_macro}")

        if entity.test_parameter_expression:
            parts.append(f"Parameter expression: {entity.test_parameter_expression}")

        parts.append(f"Qualified name: {entity.qualified_name}")

        if entity.constant_value:
            parts.append(f"Value: {entity.constant_value}")

        if entity.namespace:
            parts.append(f"Namespace: {entity.namespace}")

        parts.append(f"\nSignature:\n{entity.signature}")

        if entity.documentation:
            parts.append(f"\nDocumentation:\n{entity.documentation}")

        parts.append(f"\nSource code:\n{entity.source_code}")

        return "\n".join(parts)

    def build_metadata(self, entity: SemanticEntity) -> dict[str, str | int]:
        return {
            "kind": entity.kind.value,
            "name": entity.name,
            "qualified_name": entity.qualified_name,
            "namespace": entity.namespace or "",
            "source_file": str(entity.source_file),
            "start_line": entity.start_line,
            "end_line": entity.end_line,
            "test_macro": entity.test_macro or "",
            "test_suite": entity.test_suite or "",
        }

    def clear(self) -> None:
        self.semantic_entities.clear()
        self.index_documents.clear()


def main() -> None:

    builder = DocumentBuilder()

    extraction_version = builder.store.load_extraction_version()

    file_paths = sorted(path for path in INDEX_DIR.rglob("*.jsonl") if path.is_file())

    if not file_paths:
        raise RuntimeError("No semantic entity files found.")

    actual_checksum = compute_artifact_checksum(
        file_paths,
        base_dir=INDEX_DIR,
    )

    if actual_checksum != extraction_version.entities_collection_sha256:
        raise RuntimeError(
            "Semantic entity collection checksum mismatch.\n"
            f"Expected: {extraction_version.entities_collection_sha256}\n"
            f"Actual:   {actual_checksum}"
        )

    print("Semantic entity collection checksum verified.")
    print(f"Extraction ID: {extraction_version.extraction_id}")
    print(f"Semantic entity files: {len(file_paths)}")

    # Capture document builder provenance.
    document_builder_git_reference, document_builder_git_dirty = get_git_state(
        PROJECT_ROOT,
        ignore_submodules=True,
    )

    # Prepare output directory.
    DOCUMENT_DIR.mkdir(
        parents=True,
        exist_ok=True,
    )

    # Invalidate previous document provenance.
    builder.store.invalidate_document_version()

    # Remove previously generated documents.
    clear_generated_files(
        DOCUMENT_DIR,
        pattern="*_index_documents.json",
    )

    entity_count = 0
    document_count = 0

    # Build new index documents.
    for path in file_paths:
        builder.store.entity_path = path
        builder.semantic_entities = builder.store.load_entities()

        entity_count += len(builder.semantic_entities)

        for entity in builder.semantic_entities:
            document = builder.build(entity)
            builder.index_documents.append(document)

        builder.store.document_path = DOCUMENT_DIR / f"{path.stem}_index_documents.json"

        builder.store.save_documents(builder.index_documents)

        document_count += len(builder.index_documents)

        builder.clear()

    if entity_count != extraction_version.entity_count:
        raise RuntimeError(
            "Semantic entity count mismatch.\n"
            f"Expected: {extraction_version.entity_count}\n"
            f"Actual:   {entity_count}"
        )

    if document_count != entity_count:
        raise RuntimeError(
            "Index document count mismatch.\n"
            f"Expected: {entity_count}\n"
            f"Actual:   {document_count}"
        )

    print(f"Semantic entities processed: {entity_count}")
    print(f"Index documents generated: {document_count}")
    print("Entity and document counts verified.")

    document_paths = sorted(
        path for path in DOCUMENT_DIR.rglob("*_index_documents.json") if path.is_file()
    )

    if not document_paths:
        raise RuntimeError("No index document files found.")

    if len(document_paths) != len(file_paths):
        raise RuntimeError(
            "Index document file count mismatch.\n"
            f"Expected: {len(file_paths)}\n"
            f"Actual:   {len(document_paths)}"
        )

    print(f"Index document files: {len(document_paths)}")

    documents_collection_sha256 = compute_artifact_checksum(
        document_paths,
        base_dir=DOCUMENT_DIR,
    )

    print(f"Index document collection SHA-256: {documents_collection_sha256}")

    document_version = DocumentVersion(
        document_version_id=str(uuid4()),
        extraction_id=extraction_version.extraction_id,
        source_git_reference=extraction_version.source_git_reference,
        extractor_git_reference=extraction_version.extractor_git_reference,
        document_builder_git_reference=document_builder_git_reference,
        source_git_dirty=extraction_version.source_git_dirty,
        extractor_git_dirty=extraction_version.extractor_git_dirty,
        document_builder_git_dirty=document_builder_git_dirty,
        document_build_date=datetime.now(UTC).isoformat(),
        entity_count=entity_count,
        document_count=document_count,
        entities_collection_sha256=actual_checksum,
        documents_collection_sha256=documents_collection_sha256,
    )

    builder.store.save_document_version(document_version)

    print("Document provenance saved successfully.")
    print(f"Document version ID: {document_version.document_version_id}")


if __name__ == "__main__":
    main()
