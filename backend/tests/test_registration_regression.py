import bcrypt
import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, SQLModel, create_engine
from sqlalchemy.pool import StaticPool

from src.main import app
from src.database.database import get_session
from src.services.auth import AuthService


@pytest.fixture
def client():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    SQLModel.metadata.create_all(engine)

    def session_override():
        with Session(engine) as session:
            yield session

    app.dependency_overrides[get_session] = session_override
    # Avoid application startup touching the configured development database.
    client = TestClient(app)
    yield client
    client.close()
    app.dependency_overrides.clear()
    engine.dispose()


def test_register_then_login(client):
    origin = {"Origin": "http://localhost:3000"}
    user = {"username": "regression", "email": "regression@example.com", "password": "Regression123!"}
    response = client.post("/api/v1/auth/register", json=user, headers=origin)
    assert response.status_code == 200, response.text
    assert response.headers["access-control-allow-origin"] == origin["Origin"]
    response = client.post("/api/v1/auth/login", json=user)
    assert response.status_code == 200, response.text
    token = response.json()["access_token"]
    response = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 200
    assert response.json()["email"] == user["email"]


def test_existing_bcrypt_hash():
    hashed = bcrypt.hashpw(b"Existing123!", bcrypt.gensalt()).decode("ascii")
    assert AuthService.verify_password("Existing123!", hashed)
    assert not AuthService.verify_password("Wrong123!", hashed)


def test_unicode_password_limit(client):
    response = client.post("/api/v1/auth/register", json={
        "username": "longpassword", "email": "long@example.com", "password": "Aa1!" + "é" * 35,
    })
    assert response.status_code == 400
    assert "72" in response.json()["detail"]
