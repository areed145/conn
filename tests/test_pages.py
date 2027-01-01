"""Pages of other sites in Conn's header."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from conn.app import Conn, create_app
from conn.settings import Config, SitePage


def test_a_site_page_is_in_the_header_under_its_group(cfg: Config, conn: Conn) -> None:
    cfg.pages = [SitePage(title="Tower", url="https://field.example/#/", group="Field", note="Made-up"),
                 SitePage(title="Status", url="https://status.example/"),
                 SitePage(title="Explore", url="https://field.example/#/browse", group="Field")]  # fmt: skip
    c = TestClient(create_app(cfg, conn))
    field, status = c.get("/api/pages").json()[-2:]
    assert field["title"] == "Field" and [p["title"] for p in field["pages"]] == ["Tower", "Explore"]
    tower = {"title": "Tower", "url": "/page/field-tower", "shows": "https://field.example/#/", "note": "Made-up"}
    assert field["pages"][0] == tower
    assert (status["url"], status["shows"]) == ("/page/status", "https://status.example/")
    page = c.get("/page/field-tower")
    assert page.status_code == 200 and "/static/page.js?v=" in page.text
    assert c.get("/static/page.js").status_code == 200


def test_who_is_not_let_in_does_not_learn_the_address(cfg: Config, conn: Conn) -> None:
    cfg.http.token = "secret"
    cfg.pages = [SitePage(title="Tower", url="https://field.example/")]
    c = TestClient(create_app(cfg, conn))
    assert c.get("/api/pages").status_code == 401
    assert "field.example" not in c.get("/page/tower").text


@pytest.mark.parametrize("pages", [
    [{"title": "Tower", "url": "field.example"}], [{"title": "Tower", "url": "javascript:alert(1)"}], [{"title": "!", "url": "https://x"}],
    [{"title": "Tower", "url": "https://x"}, {"title": "tower", "url": "https://y"}],
])  # fmt: skip
def test_a_page_needs_an_address_and_a_title_of_its_own(pages: list[dict[str, str]]) -> None:
    with pytest.raises(ValidationError):
        Config.model_validate({"pages": pages})
