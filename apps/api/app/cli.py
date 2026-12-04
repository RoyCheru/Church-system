"""Server-only management commands (ADR-011, ADR-018)."""

import getpass

import click
from flask import Flask, current_app
from sqlalchemy import select

from app.audit import service as audit
from app.auth.passwords import hash_password
from app.authz.catalogue import ALL_KEYS, SENSITIVE_KEYS
from app.authz.grants import announce_sensitive_change
from app.authz.seed import sync_permissions
from app.common.phone import normalise_phone
from app.config import Settings
from app.extensions import db
from app.models import Member, Role, RolePermission, User, UserRole, normalise_name


def _password(value: str | None) -> str:
    if value:
        return value
    pw = getpass.getpass("Password (min 8 chars): ")
    if len(pw) < 8 or pw != getpass.getpass("Repeat password: "):
        raise click.ClickException("Passwords must match and be at least 8 characters.")
    return pw


def _identifiers(email: str | None, phone: str | None) -> tuple[str | None, str | None]:
    norm_phone = normalise_phone(phone) if phone else None
    if phone and norm_phone is None:
        raise click.ClickException("Phone must be a Kenyan mobile number.")
    if not email and not norm_phone:
        raise click.ClickException("Give --email or --phone.")
    return (email.lower() if email else None), norm_phone


def register_cli(app: Flask) -> None:
    @app.cli.command("sync-permissions")
    def sync_permissions_cmd() -> None:
        """Insert missing permissions, system roles and the settings row (idempotent)."""
        click.echo(sync_permissions())

    @app.cli.command("create-superadmin")
    @click.option("--email")
    @click.option("--phone")
    @click.option("--password", envvar="BHMA_ADMIN_PASSWORD", help="Prompted if omitted.")
    def create_superadmin(email: str | None, phone: str | None, password: str | None) -> None:
        """Create the developer super admin (member link optional, ADR-020)."""
        sync_permissions()
        email, phone = _identifiers(email, phone)
        role = db.session.scalar(select(Role).where(Role.system_key == "super_admin"))
        assert role is not None  # noqa: S101
        user = User(email=email, phone=phone, password_hash=hash_password(_password(password)))
        db.session.add(user)
        db.session.flush()
        db.session.add(UserRole(user_id=user.id, role_id=role.id, scope="church"))
        audit.record("user.created_by_cli", "user", user.id, after={"role": "super_admin"})
        db.session.commit()
        click.echo(f"Super admin created: {email or phone}")

    @app.cli.command("create-user")
    @click.option("--name", "full_name", required=True)
    @click.option("--gender", type=click.Choice(["male", "female"]), required=True)
    @click.option("--role", "role_key", required=True, help="System key, e.g. bishop")
    @click.option("--email")
    @click.option("--phone")
    @click.option("--password", envvar="BHMA_USER_PASSWORD", help="Prompted if omitted.")
    def create_user(
        full_name: str,
        gender: str,
        role_key: str,
        email: str | None,
        phone: str | None,
        password: str | None,
    ) -> None:
        """Create a user + member with a church-scoped role (e.g. the first Bishop)."""
        sync_permissions()
        email, phone = _identifiers(email, phone)
        role = db.session.scalar(select(Role).where(Role.system_key == role_key))
        if role is None:
            raise click.ClickException(f"No system role {role_key!r}.")
        member = Member(
            full_name=full_name,
            name_normalised=normalise_name(full_name),
            phone=phone,
            gender=gender,
            age_group="adult",
            status="member",
            source="manual",
        )
        db.session.add(member)
        db.session.flush()
        user = User(
            member_id=member.id,
            email=email,
            phone=phone,
            password_hash=hash_password(_password(password)),
        )
        db.session.add(user)
        db.session.flush()
        db.session.add(UserRole(user_id=user.id, role_id=role.id, scope="church"))
        audit.record("user.created_by_cli", "user", user.id, after={"role": role_key})
        announce_sensitive_change(
            None,
            f"{role.name} role given to {full_name}",
            role.permission_keys,
            "user",
            str(user.id),
        )
        db.session.commit()
        click.echo(f"{role.name} created: {full_name} ({email or phone})")

    @app.cli.command("grant-sensitive")
    @click.option("--to", "identifier", required=True, help="User's email or phone")
    @click.option("--permission", "perm", required=True)
    def grant_sensitive(identifier: str, perm: str) -> None:
        """Recovery only (ADR-011): grant a sensitive permission when no holder can.

        Creates/uses a church-scoped role "Recovery: <permission>". Audited; notifies the Bishop.
        """
        from app.auth.routes import find_user_by_identifier

        if perm not in SENSITIVE_KEYS:
            raise click.ClickException(
                f"{perm!r} is not a sensitive permission. Sensitive: {sorted(SENSITIVE_KEYS)}"
            )
        assert perm in ALL_KEYS  # noqa: S101
        user = find_user_by_identifier(identifier)
        if user is None:
            raise click.ClickException("User not found.")
        name = f"Recovery: {perm}"
        role = db.session.scalar(select(Role).where(Role.name == name))
        if role is None:
            role = Role(name=name, description="Created by grant-sensitive (server recovery).")
            role.permissions = [RolePermission(permission_key=perm)]
            db.session.add(role)
            db.session.flush()
        db.session.add(UserRole(user_id=user.id, role_id=role.id, scope="church"))
        audit.record(
            "sensitive_permission.recovery_grant", "user", user.id, after={"permission": perm}
        )
        announce_sensitive_change(
            None, f"Recovery grant to {user.display_name}", [perm], "user", str(user.id)
        )
        db.session.commit()
        click.echo(f"Granted {perm} to {user.display_name}.")

    @app.cli.command("seed-demo")
    def seed_demo_cmd() -> None:
        """Demo data for development only. Refuses to run in production."""
        settings: Settings = current_app.extensions["settings"]
        if settings.app_env == "production":
            raise click.ClickException("seed-demo never runs in production.")
        from app.seed_demo import seed_demo

        click.echo(seed_demo())
