import importlib.util
from pathlib import Path

import pytest

spec = importlib.util.spec_from_file_location(
    "check_upstream", Path(__file__).resolve().parents[1] / "scripts/check_upstream.py"
)
upstream = importlib.util.module_from_spec(spec)
spec.loader.exec_module(upstream)


def test_review(tmp_path):
    git = upstream.git
    git(tmp_path, "init")
    path = tmp_path / "src/tin_lite/ai_visibility.py"
    path.parent.mkdir(parents=True)
    for i in range(2):
        path.write_text(str(i))
        git(tmp_path, "add", ".")
        git(
            tmp_path,
            "-c",
            "user.name=test",
            "-c",
            "user.email=test@example.org",
            "commit",
            "-m",
            f"update {i}",
        )
    base = git(tmp_path, "rev-parse", "HEAD^")
    head = git(tmp_path, "rev-parse", "HEAD")
    assert "Up to date" in upstream.review(tmp_path, head, head)
    report = upstream.review(tmp_path, base, head)
    assert "ai_visibility.py" in report and "update 1" in report
    with pytest.raises(ValueError, match="diverged"):
        upstream.review(tmp_path, head, base)
    with pytest.raises(ValueError, match="full commit"):
        upstream.review(tmp_path, "--stat", head)
