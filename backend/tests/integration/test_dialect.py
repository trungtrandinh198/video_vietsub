from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from tests.auth_helpers import login


def test_dialect_packs_are_editable_and_persist_without_reseeding(data_dir):
    settings = Settings()
    app = create_app(settings, start_worker=False)
    with TestClient(app) as client:
        assert client.get("/api/dialect-packs").status_code == 401
        login(client)
        packs = client.get("/api/dialect-packs").json()
        assert [pack["name"] for pack in packs] == [
            "Tiếng Huế (gợi ý)", "Miền Nam (gợi ý)", "Miền Bắc (gợi ý)",
        ]
        assert {"source": "mày", "target": "mi"} in packs[0]["rules"]
        invalid = {"name": "Bộ mới", "rules": [
            {"source": " Mày ", "target": "mi"}, {"source": "mày", "target": "bạn"},
        ]}
        assert client.post("/api/dialect-packs", json=invalid).status_code == 422
        assert client.post("/api/dialect-packs", json={"name": " ", "rules": []}).status_code == 422
        body = {"name": " Bộ mới ", "rules": [{"source": " cậu ", "target": " mi "}]}
        created = client.post("/api/dialect-packs", json=body)
        assert created.status_code == 201
        custom = created.json()
        assert custom["name"] == "Bộ mới"
        assert custom["rules"] == [{"source": "cậu", "target": "mi"}]
        body["rules"][0]["target"] = "bạn"
        assert client.put(f"/api/dialect-packs/{custom['id']}", json=body).json()["rules"][0]["target"] == "bạn"
        assert client.delete(f"/api/dialect-packs/{packs[0]['id']}").status_code == 204
        assert client.delete("/api/dialect-packs/99999").status_code == 404

    restarted = create_app(settings, start_worker=False)
    with TestClient(restarted) as client:
        login(client)
        packs = client.get("/api/dialect-packs").json()
        assert len(packs) == 3
        assert all(pack["name"] != "Tiếng Huế (gợi ý)" for pack in packs)
        assert packs[-1]["rules"] == [{"source": "cậu", "target": "bạn"}]
