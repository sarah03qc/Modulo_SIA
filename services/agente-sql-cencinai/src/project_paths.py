from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = PROJECT_ROOT / "data"
ARTIFACTS_DIR = PROJECT_ROOT / "artifacts"
RESULTS_DIR = PROJECT_ROOT / "results"


def ensure_dir(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    return path


def resolve_artifact_path(filename: str) -> Path:
    return ensure_dir(ARTIFACTS_DIR) / filename


def resolve_results_path(filename: str) -> Path:
    return ensure_dir(RESULTS_DIR) / filename


def resolve_graph_path() -> Path:
    return resolve_artifact_path("graph.pkl")


def resolve_pipeline_state_path(filename: str = "pipeline_state.json") -> Path:
    return resolve_artifact_path(filename)


def resolve_multibase_artifact_path(filename: str) -> Path:
    """Separate provisional artifacts from the historical approved files."""
    if Path(filename).name != filename:
        raise ValueError("An artifact filename is required")
    return ensure_dir(ARTIFACTS_DIR / "multibase") / filename
