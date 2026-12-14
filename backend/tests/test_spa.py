from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.main import mount_spa


def test_spa_serves_files_and_falls_back_to_index(tmp_path: Path) -> None:
    (tmp_path / "index.html").write_text("INDEX")
    (tmp_path / "main.js").write_text("JS")
    (tmp_path.parent / "secret.txt").write_text("SECRET")
    app = FastAPI()
    mount_spa(app, tmp_path)
    c = TestClient(app)

    assert c.get("/main.js").text == "JS"
    assert c.get("/").text == "INDEX"
    assert c.get("/vacancies/42").text == "INDEX"  # client-side route
    assert c.get("/..%2Fsecret.txt").text == "INDEX"  # never leaves dist
    assert c.get("/a%00b").status_code == 404
    assert c.get("/api/nope").status_code == 404
    assert c.get("/__test__/reset").status_code == 404


def test_spa_refuses_a_dist_without_index(tmp_path: Path) -> None:
    with pytest.raises(RuntimeError, match="no index.html"):
        mount_spa(FastAPI(), tmp_path)
