"""Households: church-scope management, one household per member, shown on the profile."""

from collections.abc import Callable

from flask.testing import FlaskClient

from app.models import User
from tests.conftest import Headers
from tests.factories import leader_of, make_department, make_member, make_user

Auth = Callable[[User], Headers]


def test_household_lifecycle(client: FlaskClient, auth: Auth) -> None:
    mum = make_member("Grace Wanjiru", "female")
    kid = make_member("Baraka Kimani", age_group="child")
    dad = make_member("Peter Kimani")
    h = auth(make_user("secretary"))
    res = client.post(
        "/api/v1/households",
        json={
            "name": " Kimani   family ",
            "members": [
                {"member_id": str(kid.id), "relation": "child"},
                {"member_id": str(mum.id), "relation": "parent"},
            ],
        },
        headers=h,
    )
    assert res.status_code == 201, res.get_json()
    hh = res.get_json()
    assert hh["name"] == "Kimani family"
    assert [m["full_name"] for m in hh["members"]] == ["Grace Wanjiru", "Baraka Kimani"]

    url = f"/api/v1/households/{hh['id']}"
    res = client.post(
        f"{url}/members", json={"member_id": str(dad.id), "relation": "spouse"}, headers=h
    )
    assert res.status_code == 201

    profile = client.get(f"/api/v1/members/{mum.id}", headers=h).get_json()
    assert profile["household"]["relation"] == "parent"
    assert {m["full_name"] for m in profile["household"]["members"]} == {
        "Baraka Kimani",
        "Peter Kimani",
    }

    other = client.post("/api/v1/households", json={"name": "Other"}, headers=h).get_json()
    clash = client.post(
        f"/api/v1/households/{other['id']}/members",
        json={"member_id": str(kid.id), "relation": "child"},
        headers=h,
    )
    assert clash.status_code == 409

    found = client.get("/api/v1/households?q=baraka", headers=h).get_json()
    assert [x["name"] for x in found["items"]] == ["Kimani family"]

    res = client.delete(f"{url}/members/{dad.id}", headers=h)
    assert len(res.get_json()["members"]) == 2
    assert client.patch(url, json={"name": "The Kimanis"}, headers=h).get_json()["name"] == (
        "The Kimanis"
    )
    assert client.delete(url, headers=h).status_code == 204
    assert client.get(url, headers=h).status_code == 404
    assert client.get(f"/api/v1/members/{mum.id}", headers=h).get_json()["household"] is None


def test_households_need_church_scope(client: FlaskClient, auth: Auth) -> None:
    for user in (make_user("gate_usher"), leader_of(make_department()), make_user("treasurer")):
        assert client.get("/api/v1/households", headers=auth(user)).status_code == 403
