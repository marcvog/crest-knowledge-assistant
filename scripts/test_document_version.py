from datetime import UTC, datetime
from uuid import uuid4

from crest_knowledge_assistant.indexing.index_store import (
    DOCUMENT_VERSION_STORE,
    IndexStore,
)
from crest_knowledge_assistant.models.document_version import (
    DocumentVersion,
)


def main() -> None:

    store = IndexStore()

    # Avoid overwriting existing provenance.
    if DOCUMENT_VERSION_STORE.exists():
        raise RuntimeError("A document version already exists.")

    version = DocumentVersion(
        document_version_id=str(uuid4()),
        extraction_id=str(uuid4()),
        source_git_reference="a" * 40,
        extractor_git_reference="b" * 40,
        document_builder_git_reference="c" * 40,
        source_git_dirty=False,
        extractor_git_dirty=False,
        document_builder_git_dirty=False,
        document_build_date=datetime.now(UTC).isoformat(),
        entity_count=912,
        document_count=912,
        entities_collection_sha256="d" * 64,
        documents_collection_sha256="e" * 64,
    )

    try:
        # Test saving.
        store.save_document_version(version)

        assert DOCUMENT_VERSION_STORE.exists()
        print("Save test passed.")

        # Test loading.
        loaded_version = store.load_document_version()

        assert loaded_version == version
        print("Round-trip test passed.")

        # Test invalidation.
        store.invalidate_document_version()

        assert not DOCUMENT_VERSION_STORE.exists()
        print("Invalidation test passed.")

        # Test repeated invalidation.
        store.invalidate_document_version()
        print("Repeated invalidation test passed.")

        # Test loading missing provenance.
        try:
            store.load_document_version()
        except FileNotFoundError:
            print("Missing provenance test passed.")
        else:
            raise AssertionError("Expected FileNotFoundError.")

    finally:
        store.invalidate_document_version()


if __name__ == "__main__":
    main()
