from dataclasses import asdict, dataclass


@dataclass
class IndexVersion:
    index_id: str
    extraction_id: str

    source_git_reference: str
    extractor_git_reference: str
    indexer_git_reference: str

    source_git_dirty: bool
    extractor_git_dirty: bool
    indexer_git_dirty: bool

    indexing_date: str

    collection_name: str

    embedding_provider: str
    embedding_model: str
    embedding_dimensions: int

    document_count: int
    inserted_count: int

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "IndexVersion":
        return cls(**data)
