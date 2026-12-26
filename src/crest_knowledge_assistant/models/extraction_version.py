from dataclasses import asdict, dataclass


@dataclass
class ExtractionVersion:
    extraction_id: str
    source_git_reference: str
    extractor_git_reference: str
    extraction_date: str
    entity_count: int
    source_git_dirty: bool
    extractor_git_dirty: bool

    entities_collection_sha256: str

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "ExtractionVersion":
        return cls(**data)
