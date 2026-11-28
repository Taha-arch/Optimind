from pathlib import Path

import pytest

from app.core import paths


@pytest.mark.parametrize(
    "module_relative_path",
    ["backend/app/core/paths.py", "app/core/paths.py"],
)
def test_get_data_directory_supports_host_and_container_layouts(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    module_relative_path: str,
) -> None:
    data_directory = tmp_path / "data"
    (data_directory / "synthetic").mkdir(parents=True)
    module_path = tmp_path.joinpath(*module_relative_path.split("/"))
    module_path.parent.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(paths, "__file__", str(module_path))

    assert paths.get_data_directory() == data_directory
