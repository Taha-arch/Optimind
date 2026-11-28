"""Path helpers for repository data mounted in both host and container layouts."""

from pathlib import Path


def get_data_directory() -> Path:
    """Find the nearest ancestor data directory in host or Docker layouts."""
    module_path = Path(__file__).resolve()
    for parent in module_path.parents:
        candidate = parent / "data"
        if (candidate / "synthetic").is_dir() or (candidate / "documents").is_dir():
            return candidate
    return module_path.parents[3] / "data"
