from confetti.app import create_app


def test_year_planned_from_list_page_returns_to_list(monkeypatch):
    monkeypatch.setattr("confetti.routes.conferences.load_and_validate_conferences", lambda: ([], []))
    client = create_app().test_client()

    result = client.post(
        "/conferences/Conf/update-year-planned", data={"year": "2027", "planned": "true", "from_page": "index"}
    )

    assert result.headers["Location"] == "/conferences"


def test_year_planned_from_detail_page_returns_to_detail(monkeypatch):
    monkeypatch.setattr("confetti.routes.conferences.load_and_validate_conferences", lambda: ([], []))
    client = create_app().test_client()

    result = client.post("/conferences/Conf/update-year-planned", data={"year": "2027", "planned": "true"})

    assert result.headers["Location"] == "/conferences/Conf"
