from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.main import mount_spa


def test_spa_serves_files_and_falls_back_to_index(tmp_path: Path) -> None:
    dist = tmp_path / "dist"
    dist.mkdir()
    (dist / "index.html").write_text("INDEX")
    (dist / "main.js").write_text("JS")
    (tmp_path / "secret.txt").write_text("SECRET")
    (tmp_path / "secret").write_text("SECRET")
    app = FastAPI()
    mount_spa(app, dist)
    c = TestClient(app)

    assert c.get("/main.js").text == "JS"
    assert c.get("/").text == "INDEX"
    assert c.get("/").headers["cache-control"] == "no-cache"
    assert c.get("/index.html").headers["cache-control"] == "no-cache"
    assert c.get("/vacancies/42").text == "INDEX"  # client-side route
    assert c.get("/main-OLDHASH.js").status_code == 404  # a missing asset is not the app
    assert c.get("/..%2Fsecret.txt").status_code == 404  # never leaves dist
    assert c.get("/..%2Fsecret").text == "INDEX"
    assert c.get("/a%00b").status_code == 404
    assert c.get("/api/nope").status_code == 404
    assert c.get("/__test__/reset").status_code == 404


def test_spa_refuses_a_dist_without_index(tmp_path: Path) -> None:
    with pytest.raises(RuntimeError, match="no index.html"):
        mount_spa(FastAPI(), tmp_path)
