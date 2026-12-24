from __future__ import annotations

from dataclasses import dataclass, field


class Refusal(Exception):
    """Input refused with every problem listed at once."""

    def __init__(self, problems):
        self.problems = list(problems)
        super().__init__("; ".join(self.problems))


@dataclass
class Parameter:
    name: str
    location: str
    required: bool = False
    type: str = "string"
    description: str = ""
    example: object = None
    enum: list = field(default_factory=list)
    default: object = None


@dataclass
class SchemaField:
    name: str
    type: str = "string"
    required: bool = False
    description: str = ""
    example: object = None
    enum: list = field(default_factory=list)
    format: str = ""


@dataclass
class ResponseInfo:
    status: str
    description: str = ""
    fields: list = field(default_factory=list)
    example: object = None


@dataclass
class Endpoint:
    method: str
    path: str
    operation_id: str = ""
    summary: str = ""
    description: str = ""
    tags: list = field(default_factory=list)
    parameters: list = field(default_factory=list)
    request_fields: list = field(default_factory=list)
    request_example: object = None
    responses: list = field(default_factory=list)
    security: list = field(default_factory=list)
    deprecated: bool = False

    @property
    def key(self):
        return f"{self.method} {self.path}"

    @property
    def slug(self):
        return self.operation_id or (self.method.lower() + "-" + self.path.strip("/").replace("/", "-").replace("{", "").replace("}", ""))


@dataclass
class ApiDoc:
    title: str
    version: str
    description: str = ""
    base_url: str = ""
    endpoints: list = field(default_factory=list)
    auth_schemes: dict = field(default_factory=dict)
    source: str = ""

    def endpoint(self, key):
        for ep in self.endpoints:
            if ep.key == key or ep.operation_id == key:
                return ep
        return None


@dataclass
class Chunk:
    chunk_id: str
    title: str
    body: str
    source: str
    kind: str = "endpoint"
    endpoint_key: str = ""


@dataclass
class Citation:
    index: int
    chunk_id: str
    title: str
    source: str
    score: float


@dataclass
class Answer:
    question: str
    text: str
    citations: list = field(default_factory=list)
    endpoint_key: str = ""
    intent: str = "general"
    snippets: dict = field(default_factory=dict)
    refused: bool = False
    reason: str = ""


@dataclass
class DriftChange:
    kind: str
    severity: str  # breaking, major, minor
    endpoint: str
    detail: str
