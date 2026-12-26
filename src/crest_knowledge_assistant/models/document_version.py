from dataclasses import asdict, dataclass


@dataclass
class DocumentVersion:
    document_version_id: str
    extraction_id: str

    source_git_reference: str
    extractor_git_reference: str
    document_builder_git_reference: str

    source_git_dirty: bool
    extractor_git_dirty: bool
    document_builder_git_dirty: bool

    document_build_date: str

    entity_count: int
    document_count: int

    entities_collection_sha256: str
    documents_collection_sha256: str

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "DocumentVersion":
        return cls(**data)
