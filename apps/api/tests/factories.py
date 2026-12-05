"""Test data builders. Everything is committed so API calls see it."""

import itertools
import uuid

from sqlalchemy import select

from app.auth.passwords import hash_password
from app.extensions import db
from app.models import (
    Department,
    DepartmentMember,
    Member,
    Role,
    User,
    UserRole,
    UserRoleDepartment,
    normalise_name,
)

PASSWORD = "Correct-horse-1"  # noqa: S105
_seq = itertools.count(1)
_HASH: str | None = None


def _hash() -> str:
    global _HASH
    if _HASH is None:
        _HASH = hash_password(PASSWORD)
    return _HASH


def role(system_key: str) -> Role:
    r = db.session.scalar(select(Role).where(Role.system_key == system_key))
    assert r is not None
    return r


def make_member(
    name: str | None = None,
    gender: str = "male",
    departments: list[Department] | None = None,
    **kw: object,
) -> Member:
    n = next(_seq)
    name = name or f"Member {n}"
    fields: dict[str, object] = {"age_group": "adult", "status": "member", "source": "manual"}
    fields.update(kw)
    m = Member(full_name=name, name_normalised=normalise_name(name), gender=gender, **fields)
    db.session.add(m)
    db.session.flush()
    for d in departments or []:
        db.session.add(DepartmentMember(member_id=m.id, department_id=d.id))
    db.session.commit()
    return m


def leader_of(dept: Department, kind: str = "leader") -> User:
    """A user who leads ``dept`` through department_leaders (derived scope, ADR-010)."""
    from app.authz.leadership import assign_leader

    user = make_user()
    assert user.member_id is not None
    assign_leader(dept.id, user.member_id, kind, actor=None)
    db.session.commit()
    return user


def make_department(name: str | None = None, parent: Department | None = None) -> Department:
    d = Department(name=name or f"Dept {next(_seq)}", parent_id=parent.id if parent else None)
    db.session.add(d)
    db.session.commit()
    return d


def make_user(
    *role_keys: str,
    departments: list[Department] | None = None,
    with_member: bool = True,
    email: str | None = None,
    phone: str | None = None,
    is_active: bool = True,
    must_change_password: bool = False,
) -> User:
    n = next(_seq)
    member = make_member(f"Person {n}") if with_member else None
    user = User(
        member_id=member.id if member else None,
        email=email if email is not None else f"user{n}@example.test",
        phone=phone,
        password_hash=_hash(),
        is_active=is_active,
        must_change_password=must_change_password,
    )
    db.session.add(user)
    db.session.flush()
    for key in role_keys:
        scope = "departments" if departments else "church"
        ur = UserRole(user_id=user.id, role_id=role(key).id, scope=scope)
        ur.departments = [UserRoleDepartment(department_id=d.id) for d in departments or []]
        db.session.add(ur)
    db.session.commit()
    return user


def uid() -> str:
    return str(uuid.uuid4())
