TEST_USERNAME = "test-admin"
TEST_PASSWORD = "test-password-for-tests"


def login(client):
    response = client.post("/api/auth/login", json={"username": TEST_USERNAME, "password": TEST_PASSWORD})
    assert response.status_code == 200
