from sqlalchemy import select

from app.authz.catalogue import ALL_KEYS, SENSITIVE_KEYS, SYSTEM_ROLES
from app.authz.core import CHURCH, can, can_church, compute_permissions, scope_for
from app.authz.leadership import assign_leader, remove_leader, sync_leadership_for_user
from app.authz.seed import sync_permissions
from app.extensions import db
from app.models import DepartmentLeader, Permission, Role, RolePermission, UserRole
from tests.factories import make_department, make_member, make_user, role


def test_sensitive_set_matches_adrs() -> None:
    assert {
        "finance.view_totals",
        "finance.view_individual",
        "finance.record",
        "finance.verify",
        "pastoral_notes.view",
        "pastoral_notes.edit",
        "members.approve_deletion",
        "finance.grant",
        "pastoral_notes.grant",
    } == SENSITIVE_KEYS


def test_seeded_defaults_follow_brief_and_adr_019() -> None:
    perms = {r.system_key: r.permissions for r in SYSTEM_ROLES}
    assert perms["bishop"] == ALL_KEYS - {"roles.manage", "settings.manage"}
    assert not perms["super_admin"] & SENSITIVE_KEYS
    assert not perms["secretary"] & SENSITIVE_KEYS  # pastoral notes off at install (ADR-019)
    assert "members.export_data" in perms["secretary"]
    assert perms["gate_usher"] == {"attendance.gate", "visitors.quick_add"}
    assert perms["treasurer"] == {"finance.record", "finance.verify"}
    assert perms["department_leader"] == perms["assistant_department_leader"]
    assert not perms["department_leader"] & SENSITIVE_KEYS


def test_sync_is_idempotent_and_keeps_edited_roles() -> None:
    secretary = role("secretary")
    secretary.permissions = [RolePermission(permission_key="members.view")]
    db.session.commit()
    result = sync_permissions()
    assert result == {"permissions_created": 0, "roles_created": 0}
    db.session.refresh(secretary)
    assert secretary.permission_keys == {"members.view"}
    verify = db.session.scalar(select(Permission).where(Permission.key == "finance.verify"))
    assert verify is not None and verify.is_sensitive


def test_church_scope_and_department_subtree() -> None:
    worship = make_department("Worship")
    choir = make_department("Choir", parent=worship)
    youth = make_department("Youth")
    leader = make_user("department_leader", departments=[worship])
    assert scope_for(leader, "members.view") == frozenset({worship.id, choir.id})
    assert can(leader, "members.view", choir.id)
    assert not can(leader, "members.view", youth.id)
    assert can(leader, "members.view")
    assert not can_church(leader, "members.view")
    assert not can(leader, "finance.view_totals")

    secretary = make_user("secretary")
    assert scope_for(secretary, "members.view") == CHURCH
    assert can(secretary, "members.view", youth.id)


def test_sub_team_leader_sees_only_sub_team() -> None:
    worship = make_department("Worship")
    choir = make_department("Choir", parent=worship)
    leader = make_user("department_leader", departments=[choir])
    assert scope_for(leader, "members.view") == frozenset({choir.id})
    assert not can(leader, "members.view", worship.id)


def test_church_scope_wins_over_department_scope() -> None:
    d = make_department()
    user = make_user("department_leader", departments=[d])
    db.session.add(UserRole(user_id=user.id, role_id=role("secretary").id, scope="church"))
    db.session.commit()
    eff = compute_permissions(user)
    assert eff.scope("members.view") == CHURCH
    assert eff.scope("meetings.manage") == frozenset({d.id})


def test_soft_deleted_department_drops_out_of_scope() -> None:
    from app.common.time import utcnow

    worship = make_department("Worship")
    choir = make_department("Choir", parent=worship)
    leader = make_user("department_leader", departments=[worship])
    choir.deleted_at = utcnow()
    db.session.commit()
    assert scope_for(leader, "members.view") == frozenset({worship.id})


def test_inactive_user_has_no_permissions() -> None:
    user = make_user("bishop", is_active=False)
    assert compute_permissions(user).keys() == set()


def test_leadership_derives_scope_and_removal_cascades() -> None:
    worship = make_department("Worship")
    user = make_user()  # no roles
    assert user.member_id is not None
    leader = assign_leader(worship.id, user.member_id, "leader", actor=None)
    db.session.commit()
    derived = db.session.scalars(select(UserRole).where(UserRole.user_id == user.id)).all()
    assert len(derived) == 1
    assert derived[0].derived_from_leadership
    assert derived[0].role.system_key == "department_leader"
    assert derived[0].department_ids == {worship.id}
    assert compute_permissions(user).scope("meetings.manage") == frozenset({worship.id})

    remove_leader(leader, actor=None)
    db.session.commit()
    assert db.session.scalars(select(UserRole).where(UserRole.user_id == user.id)).all() == []


def test_assistant_gets_assistant_role() -> None:
    d = make_department()
    user = make_user()
    assert user.member_id is not None
    assign_leader(d.id, user.member_id, "assistant", actor=None)
    db.session.commit()
    ur = db.session.scalar(select(UserRole).where(UserRole.user_id == user.id))
    assert ur is not None and ur.role.system_key == "assistant_department_leader"


def test_leader_without_login_gets_scope_when_user_is_created() -> None:
    d = make_department()
    member = make_member("Future Leader")
    assign_leader(d.id, member.id, "leader", actor=None)
    db.session.commit()
    user = make_user()
    user.member_id = member.id
    old_member = user.member
    db.session.commit()
    sync_leadership_for_user(user, actor=None)
    db.session.commit()
    assert compute_permissions(user).scope("members.view") == frozenset({d.id})
    assert old_member is not None


def test_department_leader_rows_are_source_of_truth() -> None:
    d = make_department()
    user = make_user()
    assert user.member_id is not None
    assign_leader(d.id, user.member_id, "leader", actor=None)
    db.session.commit()
    assert db.session.scalar(select(DepartmentLeader).where(DepartmentLeader.department_id == d.id))
    assert db.session.scalar(select(Role).where(Role.system_key == "department_leader"))
