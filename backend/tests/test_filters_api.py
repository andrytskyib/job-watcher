def test_filters_crud(client):
    r = client.post(
        "/api/filters", json={"name": "Remote py", "criteria": {"q": "python", "remote": True}}
    )
    assert r.status_code == 201
    f = r.json()
    assert f["criteria"]["q"] == "python" and f["criteria"]["sources"] == []
    assert (
        client.post("/api/filters", json={"name": "x", "criteria": {"days": 0}}).status_code == 422
    )

    r = client.patch(f"/api/filters/{f['id']}", json={"notify": True})
    assert r.json()["notify"] is True and r.json()["criteria"]["q"] == "python"
    assert [x["name"] for x in client.get("/api/filters").json()] == ["Remote py"]

    assert client.delete(f"/api/filters/{f['id']}").status_code == 204
    assert client.delete(f"/api/filters/{f['id']}").status_code == 404
