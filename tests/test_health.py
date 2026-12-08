def test_health_returns_healthy(client):
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {
        "status": "healthy",
        "application": "paysplit",
    }


def test_readiness_returns_ready_when_database_is_available(
    client, stub_session, override_database
):
    override_database(stub_session)

    response = client.get("/ready")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ready",
        "checks": {"database": "ok"},
    }


def test_readiness_returns_503_when_database_is_unavailable(
    client, failing_session, override_database
):
    override_database(failing_session)

    response = client.get("/ready")

    assert response.status_code == 503
    assert response.json() == {
        "status": "not_ready",
        "checks": {"database": "unavailable"},
    }


def test_not_found_uses_consistent_error_envelope(client):
    response = client.get("/missing")

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "http_404"
    assert response.json()["error"]["message"] == "Not Found"
