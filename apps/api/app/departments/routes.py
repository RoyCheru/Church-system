"""Departments: tree, CRUD, members and leaders (Phase 2; ADR-010).

Visibility: church-wide ``members.view`` or ``departments.manage`` sees every department; a
department scope sees its departments and their sub-teams (a sub-team leader sees only the
sub-team). Changes need ``departments.manage`` for the department (or its parent when creating).
"""

import uuid
from typing import Any, Literal

from flask import Blueprint, Response, make_response
from pydantic import BaseModel, Field
from sqlalchemy import func, select, update

from app.audit import service as audit
from app.authz.core import CHURCH, can, can_church, department_subtree, scope_for
from app.authz.leadership import assign_leader, remove_leader
from app.common.http import current_user, parse_body, parse_uuid, require
from app.common.time import utcnow
from app.errors import ApiError, conflict, forbidden, not_found
from app.extensions import db
from app.members.scope import live_member
from app.members.serialise import ContactPolicy, departments_by_member, summary
from app.models import Department, DepartmentLeader, DepartmentMember, Member, User

bp = Blueprint("departments", __name__, url_prefix="/api/v1/departments")

VIEW = ("members.view", "departments.manage")


class CreateBody(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    parent_id: uuid.UUID | None = None
    description: str | None = Field(default=None, max_length=1000)


class UpdateBody(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=120)
    parent_id: uuid.UUID | None = None
    description: str | None = Field(default=None, max_length=1000)


class AddMemberBody(BaseModel):
    member_id: uuid.UUID
    role_in_department: str | None = Field(default=None, max_length=80)


class LeaderBody(BaseModel):
    member_id: uuid.UUID
    kind: Literal["leader", "assistant"] = "leader"


# --- visibility ---


def _all_live() -> list[Department]:
    return list(
        db.session.scalars(
            select(Department)
            .where(Department.deleted_at.is_(None))
            .order_by(func.lower(Department.name))
        )
    )


def visible_ids(user: User) -> set[uuid.UUID] | None:
    """None = every department."""
    if can_church(user, "members.view") or can_church(user, "departments.manage"):
        return None
    ids: set[uuid.UUID] = set()
    for perm in VIEW:
        s = scope_for(user, perm)
        if s is not None and s != CHURCH:
            ids |= set(s)
    return ids


def _get_visible(user: User, dept_id: str) -> Department:
    dept = db.session.get(Department, parse_uuid(dept_id))
    if dept is None or dept.deleted_at is not None:
        raise not_found("Department not found.")
    vis = visible_ids(user)
    if vis is not None and dept.id not in vis:
        raise not_found("Department not found.")
    return dept


def _require_manage(user: User, dept_id: uuid.UUID | None) -> None:
    ok = (
        can_church(user, "departments.manage")
        if dept_id is None
        else can(user, "departments.manage", dept_id)
    )
    if not ok:
        raise forbidden()


# --- tree ---


def _member_sets(dept_ids: list[uuid.UUID]) -> dict[uuid.UUID, set[uuid.UUID]]:
    out: dict[uuid.UUID, set[uuid.UUID]] = {d: set() for d in dept_ids}
    if not dept_ids:
        return out
    rows = db.session.execute(
        select(DepartmentMember.department_id, DepartmentMember.member_id)
        .join(Member, Member.id == DepartmentMember.member_id)
        .where(
            DepartmentMember.department_id.in_(dept_ids),
            DepartmentMember.left_at.is_(None),
            live_member(),
        )
    )
    for d, m in rows:
        out[d].add(m)
    return out


def _leaders(dept_ids: list[uuid.UUID]) -> dict[uuid.UUID, list[dict[str, Any]]]:
    out: dict[uuid.UUID, list[dict[str, Any]]] = {d: [] for d in dept_ids}
    if not dept_ids:
        return out
    rows = db.session.execute(
        select(DepartmentLeader, Member)
        .join(Member, Member.id == DepartmentLeader.member_id)
        .where(DepartmentLeader.department_id.in_(dept_ids))
        .order_by(DepartmentLeader.kind.desc(), Member.full_name)
    )
    logins = set(db.session.scalars(select(User.member_id).where(User.member_id.is_not(None))))
    for leader, member in rows:
        out[leader.department_id].append(
            {
                "id": str(leader.id),
                "member_id": str(member.id),
                "full_name": member.full_name,
                "kind": leader.kind,
                "has_login": member.id in logins,
            }
        )
    return out


def _tree(user: User, depts: list[Department]) -> list[dict[str, Any]]:
    ids = [d.id for d in depts]
    sets = _member_sets(ids)
    leaders = _leaders(ids)
    children: dict[uuid.UUID | None, list[Department]] = {}
    present = set(ids)
    for d in depts:
        parent = d.parent_id if d.parent_id in present else None
        children.setdefault(parent, []).append(d)

    def build(d: Department) -> tuple[dict[str, Any], set[uuid.UUID]]:
        kids = [build(c) for c in children.get(d.id, [])]
        rolled = set(sets[d.id]).union(*(s for _, s in kids)) if kids else set(sets[d.id])
        node = {
            "id": str(d.id),
            "name": d.name,
            "description": d.description,
            "parent_id": str(d.parent_id) if d.parent_id else None,
            "member_count": len(rolled),
            "direct_member_count": len(sets[d.id]),
            "leaders": leaders[d.id],
            "can_manage": can(user, "departments.manage", d.id),
            "sub_teams": [n for n, _ in kids],
        }
        return node, rolled

    return [build(d)[0] for d in children.get(None, [])]


@bp.get("")
@require(*VIEW)
def tree() -> dict[str, Any]:
    user = current_user()
    vis = visible_ids(user)
    depts = [d for d in _all_live() if vis is None or d.id in vis]
    roots = _tree(user, depts)
    sub_teams = sum(1 for d in depts if d.parent_id is not None)
    return {
        "items": roots,
        "counts": {"departments": len(depts) - sub_teams, "sub_teams": sub_teams},
        "can_create": can_church(user, "departments.manage"),
    }


def _members_of(user: User, dept: Department) -> list[dict[str, Any]]:
    members = list(
        db.session.scalars(
            select(Member)
            .join(DepartmentMember, DepartmentMember.member_id == Member.id)
            .where(
                DepartmentMember.department_id == dept.id,
                DepartmentMember.left_at.is_(None),
                live_member(),
            )
            .order_by(Member.name_normalised)
        )
    )
    roles = {
        member_id: role
        for member_id, role in db.session.execute(
            select(DepartmentMember.member_id, DepartmentMember.role_in_department).where(
                DepartmentMember.department_id == dept.id, DepartmentMember.left_at.is_(None)
            )
        )
    }
    depts = departments_by_member([m.id for m in members])
    contacts = ContactPolicy(user)
    return [
        summary(m, depts.get(m.id, []), contacts) | {"role_in_department": roles.get(m.id)}
        for m in members
    ]


def _detail(user: User, dept: Department) -> dict[str, Any]:
    subtree = department_subtree({dept.id})
    depts = [d for d in _all_live() if d.id in subtree]
    node = next(n for n in _tree(user, depts) if n["id"] == str(dept.id))
    parent = db.session.get(Department, dept.parent_id) if dept.parent_id else None
    node["parent"] = (
        {"id": str(parent.id), "name": parent.name}
        if parent is not None and parent.deleted_at is None
        else None
    )
    node["members"] = _members_of(user, dept)
    node["can_create_sub_team"] = node["can_manage"]
    return node


@bp.get("/<dept_id>")
@require(*VIEW)
def get_one(dept_id: str) -> dict[str, Any]:
    user = current_user()
    return _detail(user, _get_visible(user, dept_id))


# --- create / update / delete ---


def _name_free(name: str, parent_id: uuid.UUID | None, exclude: uuid.UUID | None) -> None:
    stmt = select(Department.id).where(
        func.lower(Department.name) == name.lower(),
        Department.deleted_at.is_(None),
        Department.parent_id.is_(None) if parent_id is None else Department.parent_id == parent_id,
    )
    if exclude:
        stmt = stmt.where(Department.id != exclude)
    if db.session.scalar(stmt) is not None:
        raise conflict("A department with this name already exists here.")


def _live(dept_id: uuid.UUID) -> Department:
    dept = db.session.get(Department, dept_id)
    if dept is None or dept.deleted_at is not None:
        raise ApiError(422, "validation_error", "Parent department not found.")
    return dept


@bp.post("")
@require("departments.manage")
def create() -> tuple[dict[str, Any], int]:
    user = current_user()
    body = parse_body(CreateBody)
    if body.parent_id is not None:
        _live(body.parent_id)
    _require_manage(user, body.parent_id)
    name = " ".join(body.name.split())
    _name_free(name, body.parent_id, None)
    dept = Department(name=name, parent_id=body.parent_id, description=body.description)
    db.session.add(dept)
    db.session.flush()
    audit.record(
        "department.created",
        "department",
        dept.id,
        after={"name": name, "parent_id": str(body.parent_id) if body.parent_id else None},
    )
    db.session.commit()
    return _detail(user, dept), 201


@bp.patch("/<dept_id>")
@require("departments.manage")
def update_one(dept_id: str) -> dict[str, Any]:
    user = current_user()
    dept = _get_visible(user, dept_id)
    _require_manage(user, dept.id)
    body = parse_body(UpdateBody)
    fields = body.model_fields_set
    before = {"name": dept.name, "parent_id": str(dept.parent_id) if dept.parent_id else None}

    new_parent = body.parent_id if "parent_id" in fields else dept.parent_id
    if new_parent != dept.parent_id:
        if new_parent is not None:
            _live(new_parent)
            if new_parent in department_subtree({dept.id}):
                raise ApiError(
                    422, "validation_error", "A department can't move under its own sub-team."
                )
        _require_manage(user, new_parent)
    new_name = " ".join(body.name.split()) if body.name else dept.name
    if new_name != dept.name or new_parent != dept.parent_id:
        _name_free(new_name, new_parent, dept.id)
    dept.name, dept.parent_id = new_name, new_parent
    if "description" in fields:
        dept.description = body.description
    after = {"name": dept.name, "parent_id": str(dept.parent_id) if dept.parent_id else None}
    audit.record("department.updated", "department", dept.id, before=before, after=after)
    db.session.commit()
    return _detail(user, dept)


@bp.delete("/<dept_id>")
@require("departments.manage")
def delete_one(dept_id: str) -> Response:
    user = current_user()
    dept = _get_visible(user, dept_id)
    _require_manage(user, dept.id)
    live_children = db.session.scalar(
        select(Department.id).where(
            Department.parent_id == dept.id, Department.deleted_at.is_(None)
        )
    )
    if live_children is not None:
        raise conflict("Delete or move this department's sub-teams first.")
    for leader in db.session.scalars(
        select(DepartmentLeader).where(DepartmentLeader.department_id == dept.id)
    ).all():
        remove_leader(leader, user)
    now = utcnow()
    db.session.execute(
        update(DepartmentMember)
        .where(DepartmentMember.department_id == dept.id, DepartmentMember.left_at.is_(None))
        .values(left_at=now)
    )
    audit.record("department.deleted", "department", dept.id, before={"name": dept.name})
    dept.deleted_at = now
    # Free the name for a new department (unique per parent, including deleted rows).
    dept.name = f"{dept.name[:80]} (deleted {now:%Y-%m-%d} {str(dept.id)[:8]})"
    db.session.commit()
    return make_response("", 204)


# --- members ---


def _live_member(member_id: uuid.UUID) -> Member:
    member = db.session.get(Member, member_id)
    if member is None or member.deleted_at is not None or member.anonymised_at is not None:
        raise ApiError(422, "validation_error", "Member not found.")
    return member


@bp.get("/<dept_id>/members")
@require(*VIEW)
def list_members(dept_id: str) -> dict[str, Any]:
    user = current_user()
    dept = _get_visible(user, dept_id)
    if not can(user, "members.view", dept.id):
        raise forbidden()
    return {"items": _members_of(user, dept)}


@bp.post("/<dept_id>/members")
@require("departments.manage")
def add_member(dept_id: str) -> tuple[dict[str, Any], int]:
    user = current_user()
    dept = _get_visible(user, dept_id)
    _require_manage(user, dept.id)
    body = parse_body(AddMemberBody)
    member = _live_member(body.member_id)
    exists = db.session.scalar(
        select(DepartmentMember.id).where(
            DepartmentMember.department_id == dept.id,
            DepartmentMember.member_id == member.id,
            DepartmentMember.left_at.is_(None),
        )
    )
    if exists is not None:
        raise conflict(f"{member.full_name} is already in {dept.name}.")
    db.session.add(
        DepartmentMember(
            department_id=dept.id,
            member_id=member.id,
            role_in_department=body.role_in_department,
            joined_at=utcnow().date(),
        )
    )
    audit.record(
        "department.member_added", "department", dept.id, after={"member_id": str(member.id)}
    )
    db.session.commit()
    return {"items": _members_of(user, dept)}, 201


@bp.delete("/<dept_id>/members/<member_id>")
@require("departments.manage")
def remove_member(dept_id: str, member_id: str) -> dict[str, Any]:
    user = current_user()
    dept = _get_visible(user, dept_id)
    _require_manage(user, dept.id)
    row = db.session.scalar(
        select(DepartmentMember).where(
            DepartmentMember.department_id == dept.id,
            DepartmentMember.member_id == parse_uuid(member_id),
            DepartmentMember.left_at.is_(None),
        )
    )
    if row is None:
        raise not_found("This person is not in the department.")
    row.left_at = utcnow()
    audit.record("department.member_removed", "department", dept.id, after={"member_id": member_id})
    db.session.commit()
    return {"items": _members_of(user, dept)}


# --- leaders (derived scope, ADR-010) ---


@bp.get("/<dept_id>/leaders")
@require(*VIEW)
def list_leaders(dept_id: str) -> dict[str, Any]:
    user = current_user()
    dept = _get_visible(user, dept_id)
    return {"items": _leaders([dept.id])[dept.id]}


@bp.post("/<dept_id>/leaders")
@require("departments.manage")
def add_leader(dept_id: str) -> tuple[dict[str, Any], int]:
    user = current_user()
    dept = _get_visible(user, dept_id)
    _require_manage(user, dept.id)
    body = parse_body(LeaderBody)
    member = _live_member(body.member_id)
    if member.age_group != "adult":
        raise ApiError(422, "validation_error", "A department leader must be an adult.")
    assign_leader(dept.id, member.id, body.kind, user)
    db.session.commit()
    return {"items": _leaders([dept.id])[dept.id]}, 201


@bp.delete("/<dept_id>/leaders/<leader_id>")
@require("departments.manage")
def delete_leader(dept_id: str, leader_id: str) -> dict[str, Any]:
    user = current_user()
    dept = _get_visible(user, dept_id)
    _require_manage(user, dept.id)
    leader = db.session.get(DepartmentLeader, parse_uuid(leader_id))
    if leader is None or leader.department_id != dept.id:
        raise not_found("Leader not found.")
    remove_leader(leader, user)
    db.session.commit()
    return {"items": _leaders([dept.id])[dept.id]}
