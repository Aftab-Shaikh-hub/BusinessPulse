from ai import classify
from app import app


def test_classify():
    assert classify("wifi not working") == ("IT", "High")
    assert classify("salary not credited")[0] == "Finance"


def test_dashboard_needs_login():
    response = app.test_client().get("/")
    assert response.status_code == 302


def test_post_without_csrf_is_rejected():
    response = app.test_client().post("/login", data={"email": "a", "password": "b"})
    assert response.status_code == 400
