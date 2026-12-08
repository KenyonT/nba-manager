import pytest

from nba_manager.web.app import create_app


@pytest.fixture
def client(tmp_path):
    return create_app(tmp_path / "save.pkl").test_client()


def test_new_game_and_sim(client):
    assert client.get("/api/state").get_json() == {"active": False}
    assert client.get("/").status_code == 200
    r = client.post("/api/new", json={"team": "BOS", "seed": 3})
    assert r.status_code == 200 and r.get_json()["user_team"]["id"] == "BOS"
    r = client.post("/api/sim", json={"mode": "week"}).get_json()
    assert r["state"]["day"] == 7 and len(r["games"]) == 7
    idx = r["games"][0]["idx"]
    box = client.get(f"/api/game/{idx}").get_json()["box"]
    assert set(box) == {r["games"][0]["home"], r["games"][0]["away"]}


def test_roster_starters_and_market(client):
    client.post("/api/new", json={"team": "LAL", "seed": 1})
    team = client.get("/api/team/LAL").get_json()
    ids = [p["id"] for p in team["roster"]][-5:]
    r = client.post("/api/starters", json={"ids": ids}).get_json()
    assert {p["id"] for p in r["roster"] if p["starter"]} == set(ids)
    assert client.post("/api/starters", json={"ids": ids[:3]}).status_code == 400
    assert client.get("/api/free-agents").get_json()


def test_full_season_flow(client):
    client.post("/api/new", json={"team": "MIA", "seed": 2})
    assert client.post("/api/advance", json={}).status_code == 400
    client.post("/api/sim", json={"mode": "phase"})
    client.post("/api/sim", json={"mode": "phase"})
    assert client.get("/api/playoffs").get_json()[-1]["name"] == "Finais da NBA"
    r = client.post("/api/advance", json={}).get_json()
    assert r["state"]["season"] == 2027


def test_player_page(client):
    client.post("/api/new", json={"team": "PHI"})
    client.post("/api/sim", json={"mode": "week"})
    roster = client.get("/api/team/PHI").get_json()["roster"]
    pid = roster[0]["id"]
    d = client.get(f"/api/player/{pid}").get_json()
    assert d["name"] == roster[0]["name"]
    assert d["bio"].get("height")
    assert any(s["source"] == "real" for s in d["seasons"])
    assert any(s.get("current") for s in d["seasons"])
    assert len(d["gamelog"]) == 7
    assert client.get("/api/player/999999").status_code == 404
