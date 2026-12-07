from dataclasses import dataclass, field


@dataclass
class SourceFile:
    name: str
    source: str
    is_reference: bool = False


@dataclass
class Params:
    k: int = 3
    threshold: float = 0.70
    use_weights: bool = True
    baseline_delta: float = 0.15
    min_nodes_warn: int = 15
    text_top_n: int = 300


@dataclass
class FileInfo:
    name: str
    ok: bool
    error: str | None
    node_count: int
    fingerprint_count: int
    line_count: int
    too_short: bool


@dataclass
class Fragment:
    hash: str
    weight: float
    size: int
    a_start: int
    a_end: int
    b_start: int
    b_end: int
    universal: bool


@dataclass
class PairResult:
    a: str
    b: str
    ast: float
    coverage_a: float
    coverage_b: float
    text: float | None
    shared_fragments: int
    verdict: str
    degenerate: bool = False
    insufficient: bool = False


@dataclass
class Cluster:
    members: list[str]
    max_score: float
    avg_score: float


@dataclass
class Report:
    run_id: str
    created_at: str
    params: Params
    files: list[FileInfo]
    references: list[str]
    pairs: list[PairResult]
    clusters: list[Cluster]
    baseline_mean: float
    baseline_median: float
    degenerate: bool
    warnings: list[str] = field(default_factory=list)
