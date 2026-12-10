"""Monthly reports, exports and the member Attendance tab (PRD 5.10, 5.11; ADR-041/042)."""

import io
import uuid
from collections.abc import Callable, Iterator
from datetime import UTC, date, datetime, time
from typing import Any

import pytest
import time_machine
from flask.testing import FlaskClient
from openpyxl import load_workbook
from pypdf import PdfReader
from sqlalchemy import delete, select

from app.extensions import db
from app.models import AuditLog, Department, Meeting, MeetingAttendance, Member, User
from tests.conftest import Headers
from tests.factories import leader_of, make_department, make_member, make_user
from tests.phase6 import WEDNESDAY, check_in, old_member, service, sunday

Auth = Callable[[User], Headers]


@pytest.fixture(autouse=True)
def wednesday() -> Iterator[None]:
    with time_machine.travel(WEDNESDAY, tick=False):
        yield


def meeting(dept: Department, day: date, marks: list[tuple[Member, str, str | None]]) -> Meeting:
    m = Meeting(
        department_id=dept.id,
        title="Worship practice",
        type="practice",
        starts_at=datetime.combine(day, time(13, 0), UTC),
        status="locked",
    )
    db.session.add(m)
    db.session.flush()
    for member, status, reason in marks:
        db.session.add(
            MeetingAttendance(
                id=uuid.uuid4(),
                meeting_id=m.id,
                member_id=member.id,
                status=status,
                absence_reason=reason,
                note="Away" if reason == "other" else None,
                marked_at=m.starts_at,
            )
        )
    db.session.commit()
    return m


@pytest.fixture
def church() -> dict[str, Any]:
    """Worship (with a Choir sub-team) and Youth; November and December Sundays."""
    worship = make_department("Worship")
    choir = make_department("Choir", parent=worship)
    youth = make_department("Youth")
    grace = old_member("Grace", "female", departments=[choir])
    otieno = old_member("Otieno", departments=[worship])
    kevin = old_member("Kevin", departments=[youth])
    faith = old_member("Faith", "female", departments=[youth])
    visitor = make_member("Sharon", "female", status="visitor", first_visit_date=date(2026, 12, 6))
    sunday(date(2026, 11, 29), [grace, otieno, kevin, faith])  # 4
    sunday(date(2026, 12, 6), [grace, otieno, visitor])  # 3
    second = service(date(2026, 12, 13), status="open")
    check_in(second, [grace, kevin, visitor])
    evening = service(date(2026, 12, 13), time(17, 0), "Evening service")
    check_in(evening, [grace, faith])  # Grace twice on 13 Dec: counted once
    meeting(worship, date(2026, 12, 5), [(grace, "present", None), (otieno, "absent", "sick")])
    meeting(youth, date(2026, 12, 12), [(kevin, "late", None), (faith, "absent", "travel")])
    return {"worship": worship, "choir": choir, "youth": youth, "grace": grace, "faith": faith}


def report(client: FlaskClient, h: Headers, **params: str) -> Any:
    return client.get(
        "/api/v1/reports/monthly", query_string={"month": "2026-12", **params}, headers=h
    )


def test_church_report(client: FlaskClient, auth: Auth, church: dict[str, Any]) -> None:
    res = report(client, auth(make_user("secretary", with_member=False)))
    assert res.status_code == 200
    r = res.get_json()
    k = r["kpis"]
    # Sundays: 6 Dec = 3 present; 13 Dec = Grace, Kevin, Sharon, Faith = 4. Average 3.5 → 4.
    assert [s["total"] for s in r["sundays"]] == [3, 4]
    assert (k["average_attendance"], k["previous_average"], k["change"]) == (4, 4, 0)
    # Members: 4. 6 Dec: 2 of 4; 13 Dec: 3 of 4 → 62.5%, shown as 63 (half up, ADR-041).
    assert k["rate"]["percent"] == 63
    assert k["members"] == 4
    assert k["services_counted"] == 3
    assert k["all_closed"] is False  # 13 Dec morning still open
    assert [(s["title"], s["present"]) for s in r["services"]] == [
        ("Main service", 3),
        ("Main service", 3),
        ("Evening service", 2),
    ]
    assert r["visitors"] == {"new": 1, "need_followup": 0, "returned": 1, "became_members": 0}
    assert {a["reason"]: a["count"] for a in r["absence_reasons"]} == {"sick": 1, "travel": 1}
    assert r["meetings"] == {"percent": 50, "present": 2, "marked": 4, "outside_guests": 0}
    by_dept = {d["name"]: d for d in r["by_department"]}
    assert by_dept["Worship"]["percent"] == 75  # Grace 2/2, Otieno 1/2 → (2/2 + 1/2) / 2
    assert by_dept["Youth"]["percent"] == 50  # (0/2 + 2/2) / 2
    assert by_dept["Youth"]["below_church"] is True
    assert r["top_attenders"][0]["full_name"] == "Grace"
    assert [a["full_name"] for a in r["frequent_absentees"]] == ["Faith", "Kevin", "Otieno"]


def test_department_report_and_scope(
    client: FlaskClient, auth: Auth, church: dict[str, Any]
) -> None:
    leader = leader_of(church["worship"])
    h = auth(leader)
    r = report(client, h, department_id=str(church["worship"].id)).get_json()
    assert r["scope"] == "department"
    assert [m["full_name"] for m in r["by_member"]][:2] == ["Grace", "Otieno"]
    assert {a["reason"] for a in r["absence_reasons"]} == {"sick"}  # Worship's meetings only
    assert r["can_export"] is True
    # Sub-team allowed; another department and the whole church are not.
    assert report(client, h, department_id=str(church["choir"].id)).status_code == 200
    assert report(client, h, department_id=str(church["youth"].id)).status_code == 404
    assert report(client, h).status_code == 403

    options = client.get("/api/v1/reports/options", headers=h).get_json()
    assert options == {
        "church": False,
        "departments": [{"id": str(church["worship"].id), "name": "Worship"}],
        "can_export_church": False,
    }


def test_leader_cannot_export_another_department(
    client: FlaskClient, auth: Auth, church: dict[str, Any]
) -> None:
    """PRD 5.10 AC1."""
    h = auth(leader_of(church["worship"]))
    for ext in ("pdf", "xlsx"):
        other = client.get(
            f"/api/v1/reports/monthly.{ext}",
            query_string={"month": "2026-12", "department_id": str(church["youth"].id)},
            headers=h,
        )
        assert other.status_code == 404
        church_wide = client.get(
            f"/api/v1/reports/monthly.{ext}", query_string={"month": "2026-12"}, headers=h
        )
        assert church_wide.status_code == 403


def test_exports_open(client: FlaskClient, auth: Auth, church: dict[str, Any]) -> None:
    h = auth(make_user("bishop", with_member=False))
    res = client.get("/api/v1/reports/monthly.xlsx", query_string={"month": "2026-12"}, headers=h)
    assert res.status_code == 200
    assert (
        res.headers["Content-Disposition"]
        == 'attachment; filename="attendance-whole-church-2026-12.xlsx"'
    )
    wb = load_workbook(io.BytesIO(res.data))
    assert wb.sheetnames == [
        "Summary",
        "Sundays",
        "Departments",
        "Absence reasons",
        "Top attenders",
        "Frequent absentees",
        "Services",
    ]
    summary = [[c.value for c in row] for row in wb["Summary"].iter_rows()]
    assert summary[0][0] == "Banana Hills Main Altar · Attendance report"
    assert ["Average attendance", "4"] in summary
    sundays = [[c.value for c in row] for row in wb["Sundays"].iter_rows(min_row=2)]
    assert [row[1] for row in sundays] == [3, 4]

    res = client.get(
        "/api/v1/reports/monthly.pdf",
        query_string={"month": "2026-12", "department_id": str(church["worship"].id)},
        headers=h,
    )
    assert res.status_code == 200
    assert res.mimetype == "application/pdf"
    assert res.data.startswith(b"%PDF")
    text = "\n".join(page.extract_text() for page in PdfReader(io.BytesIO(res.data)).pages)
    assert "Banana Hills Main Altar" in text
    assert "Worship · December 2026" in text
    assert "Grace" in text
    actions = list(
        db.session.scalars(select(AuditLog.after).where(AuditLog.action == "report.exported"))
    )
    assert {a["format"] for a in actions} == {"pdf", "xlsx"}


def test_export_needs_reports_export(
    client: FlaskClient, auth: Auth, church: dict[str, Any]
) -> None:
    from app.models import Role, RolePermission

    secretary = make_user("secretary")
    role = db.session.scalar(select(Role).where(Role.system_key == "secretary"))
    assert role is not None
    db.session.execute(
        delete(RolePermission).where(
            RolePermission.role_id == role.id, RolePermission.permission_key == "reports.export"
        )
    )
    db.session.commit()
    h = auth(secretary)
    assert report(client, h).get_json()["can_export"] is False
    res = client.get("/api/v1/reports/monthly.pdf", query_string={"month": "2026-12"}, headers=h)
    assert res.status_code == 403


def test_empty_month(client: FlaskClient, auth: Auth) -> None:
    r = report(client, auth(make_user("bishop")), month="2026-03").get_json()
    assert r["sundays"] == []
    assert r["kpis"]["average_attendance"] is None
    assert r["kpis"]["rate"]["percent"] is None
    res = client.get(
        "/api/v1/reports/monthly.pdf",
        query_string={"month": "2026-03"},
        headers=auth(make_user("bishop")),
    )
    assert res.status_code == 200
    bad = report(client, auth(make_user("bishop")), month="March")
    assert bad.status_code == 422


# --- member Attendance tab (PRD 5.11) -------------------------------------------------------


def test_member_attendance(client: FlaskClient, auth: Auth, church: dict[str, Any]) -> None:
    faith = church["faith"]
    h = auth(make_user("secretary"))
    res = client.get(f"/api/v1/members/{faith.id}/attendance", headers=h)
    assert res.status_code == 200
    a = res.get_json()
    assert a["year"] == {"year": 2026, "percent": 67, "present": 2, "sundays": 3}
    assert [g["state"] for g in a["last_12"]] == ["present", "absent", "present"]
    assert a["meetings"] == [
        {
            "department_id": str(church["youth"].id),
            "name": "Youth",
            "present": 0,
            "marked": 1,
            "percent": 0,
        }
    ]
    assert a["absences"][0]["reason_label"] == "Travel"
    assert a["can_export"] is True

    pdf = client.get(f"/api/v1/members/{faith.id}/attendance.pdf", headers=h)
    assert pdf.status_code == 200 and pdf.data.startswith(b"%PDF")
    assert "Faith" in PdfReader(io.BytesIO(pdf.data)).pages[0].extract_text()


def test_member_attendance_scope(client: FlaskClient, auth: Auth, church: dict[str, Any]) -> None:
    leader = auth(leader_of(church["worship"]))
    assert (
        client.get(f"/api/v1/members/{church['grace'].id}/attendance", headers=leader).status_code
        == 200
    )
    assert (
        client.get(f"/api/v1/members/{church['faith'].id}/attendance", headers=leader).status_code
        == 404
    )
    # Super admin views members but holds no reports.export: no PDF.
    admin = auth(make_user("super_admin"))
    grace = church["grace"].id
    assert (
        client.get(f"/api/v1/members/{grace}/attendance", headers=admin).get_json()["can_export"]
        is False
    )
    assert client.get(f"/api/v1/members/{grace}/attendance.pdf", headers=admin).status_code == 403
