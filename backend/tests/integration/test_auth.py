from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.models import AuthSession, User
from tests.auth_helpers import TEST_PASSWORD, TEST_USERNAME


def test_default_account_login_protects_api_and_logout(data_dir):
    app = create_app(Settings(), start_worker=False)
    with TestClient(app) as client:
        assert client.get("/api/jobs").status_code == 401
        assert client.get("/api/model-settings").status_code == 401
        assert client.get("/api/health").status_code == 200

        invalid = client.post("/api/auth/login", json={"username": TEST_USERNAME, "password": "wrong-pass"})
        assert invalid.status_code == 401
        assert invalid.json()["error"]["message"] == "Tên đăng nhập hoặc mật khẩu không đúng."

        response = client.post(
            "/api/auth/login",
            json={"username": TEST_USERNAME.upper(), "password": TEST_PASSWORD},
        )
        assert response.status_code == 200
        assert response.json() == {"username": TEST_USERNAME}
        cookie = response.cookies.get("video_sub_session")
        assert cookie and "HttpOnly" in response.headers["set-cookie"]
        assert "SameSite=strict" in response.headers["set-cookie"]

        with app.state.db.session() as db:
            user = db.query(User).one()
            stored_session = db.query(AuthSession).one()
            assert user.username == TEST_USERNAME
            assert user.password_hash != TEST_PASSWORD
            assert cookie not in stored_session.token_hash

        assert client.get("/api/auth/me").json() == {"username": TEST_USERNAME}
        assert client.get("/api/jobs").status_code == 200
        assert client.post("/api/auth/logout").status_code == 204
        assert client.get("/api/jobs").status_code == 401


def test_default_account_is_seeded_once_and_env_password_does_not_reset_it(data_dir, monkeypatch):
    settings = Settings()
    app = create_app(settings, start_worker=False)
    monkeypatch.setenv("PASSWORD", "different-password")
    restarted = create_app(Settings(), start_worker=False)
    with TestClient(restarted) as client:
        assert client.post(
            "/api/auth/login",
            json={"username": TEST_USERNAME, "password": TEST_PASSWORD},
        ).status_code == 200
        assert client.post(
            "/api/auth/login",
            json={"username": TEST_USERNAME, "password": "different-password"},
        ).status_code == 401
