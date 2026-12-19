from fastapi.testclient import TestClient
from sqlmodel import SQLModel, Session, create_engine
from sqlalchemy.pool import StaticPool

from src.main import app
from src.database.database import get_session
from src.models.user import User
from src.api import admin_router


def test_admin_header_required_and_password_hash_never_returned(monkeypatch):
    monkeypatch.setattr(admin_router, 'ADMIN_TOKEN', 'test-admin-only')
    engine = create_engine('sqlite://', connect_args={'check_same_thread': False}, poolclass=StaticPool)
    SQLModel.metadata.create_all(engine)
    with Session(engine) as session:
        user = User(username='privacy-test', email='privacy@example.com', hashed_password='private-test-value')
        session.add(user)
        session.commit()
        session.refresh(user)
        user_id = str(user.id)

    def override():
        with Session(engine) as session:
            yield session

    app.dependency_overrides[get_session] = override
    try:
        client = TestClient(app)
        assert client.get('/api/v1/admin/users?admin_token=test-admin-only').status_code == 401
        assert client.get('/api/v1/admin/users', headers={'Authorization': 'Bearer wrong'}).status_code == 401
        headers = {'Authorization': 'Bearer test-admin-only'}
        response = client.get('/api/v1/admin/users', headers=headers)
        assert response.status_code == 200
        assert response.json()[0]['email'] == 'privacy@example.com'
        assert 'hashed_password' not in response.json()[0]
        response = client.get(f'/api/v1/admin/users/{user_id}', headers=headers)
        assert response.status_code == 200
        assert 'hashed_password' not in response.json()
        client.close()
    finally:
        app.dependency_overrides.clear()
        engine.dispose()
