"""Server-only management commands (ADR-011, ADR-018)."""

import getpass
from pathlib import Path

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
from app.models import BishopHandover, Member, Role, RolePermission, User, UserRole, normalise_name
from app.notifications.service import bishop_user_ids, church_scope_user_ids, notify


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
    @app.cli.command("eval-extraction")
    @click.option(
        "--provider",
        type=click.Choice(["mock", "anthropic"]),
        default=None,
        help="Defaults to EXTRACTION_PROVIDER.",
    )
    @click.option(
        "--dir",
        "folder",
        type=click.Path(exists=True, file_okay=False, path_type=Path),
        default=None,
        help="Folder of NN.jpg + NN.expected.json (default: the synthetic set).",
    )
    def eval_extraction(provider: str | None, folder: Path | None) -> None:
        """Read the evaluation pages and print per-field accuracy (ADR-017)."""
        from app.imports.evaluate import report, run
        from app.providers import FIXTURES
        from app.providers.extraction import build_extraction

        settings: Settings = current_app.extensions["settings"]
        if provider:
            settings = settings.model_copy(update={"extraction_provider": provider})
        reader = build_extraction(settings, FIXTURES)
        click.echo(report(run(reader, folder or FIXTURES), reader.name))

    @app.cli.command("cron-tick")
    def cron_tick() -> None:
        """Run one job-runner tick now (what the external cron triggers, ADR-006)."""
        from app.jobs.runner import tick

        click.echo(tick())

    @app.cli.command("followups-run")
    def followups_run() -> None:
        """Run the follow-up rules now and announce new follow-ups (idempotent, ADR-044)."""
        from app.common.time import utcnow
        from app.extensions import db
        from app.followups import alerts, engine

        now = utcnow()
        result = engine.run(now).as_dict()
        result["notified"] = alerts.notify_new(now)
        db.session.commit()
        click.echo(result)

    @app.cli.command("sms-dispatch")
    def sms_dispatch() -> None:
        """One messaging tick now: phone health, scheduled messages, hand-over, polling."""
        from app.messaging import service as msg

        click.echo(msg.dispatch())

    @app.cli.command("sms-status")
    def sms_status() -> None:
        """Ask the gateway about the church phone and print what the app will show."""
        from app.common.time import utcnow
        from app.messaging import service as msg

        msg.refresh_health(utcnow())
        click.echo(msg.status(utcnow()))

    @app.cli.command("sms-setup-webhooks")
    @click.option("--url", envvar="SMS_WEBHOOK_URL", help="Public HTTPS URL of the webhook.")
    def sms_setup_webhooks(url: str | None) -> None:
        """Register the delivery-report webhooks with SMS Gateway for Android (ADR-046)."""
        from app.providers import sms_gateway
        from app.providers.sms import AndroidGateway

        provider = sms_gateway()
        if not isinstance(provider, AndroidGateway):
            raise click.ClickException("SMS_PROVIDER is not android.")
        if not url or not url.startswith("https://"):
            raise click.ClickException(
                "Give the public HTTPS URL, e.g. https://api.example.org/api/v1/webhooks/sms/android"
            )
        events = ["sms:sent", "sms:delivered", "sms:failed", "sms:received", "system:ping"]
        click.echo(f"Registered: {', '.join(provider.register_webhooks(url, events))}")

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
        if role_key == "bishop" and bishop_user_ids():
            raise click.ClickException(
                "There is already an active Bishop. Use Hand over Bishop role in the app, "
                "or `flask emergency-bishop` if the Bishop is unavailable (ADR-031)."
            )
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

    @app.cli.command("emergency-bishop")
    @click.option("--to", "to_identifier", required=True, help="New Bishop's email or phone")
    @click.option("--reference", required=True, help="Reference of the leadership's written letter")
    @click.option("--by", "by_identifier", required=True, help="Super Admin's email or phone")
    @click.option(
        "--password", envvar="BHMA_SUPERADMIN_PASSWORD", help="Super Admin password (prompted)."
    )
    def emergency_bishop(
        to_identifier: str, reference: str, by_identifier: str, password: str | None
    ) -> None:
        """Emergency only (ADR-031): move the Bishop role when the Bishop is unavailable."""
        from app.auth.passwords import verify_password
        from app.auth.routes import find_user_by_identifier
        from app.authz.core import compute_permissions
        from app.bishop.service import transfer_bishop

        reference = reference.strip()
        if len(reference) < 3:
            raise click.ClickException("--reference must identify the written letter.")
        by = find_user_by_identifier(by_identifier)
        if by is None or not by.is_active or "super_admin" not in compute_permissions(by).role_keys:
            raise click.ClickException("--by must be an active Super Admin.")
        pw = password or getpass.getpass(f"Password for {by.display_name}: ")
        if not verify_password(by.password_hash, pw):
            raise click.ClickException("Wrong password.")
        to = find_user_by_identifier(to_identifier)
        if to is None or not to.is_active or to.member_id is None:
            raise click.ClickException("--to must be an active user linked to a member.")
        previous = bishop_user_ids() - {to.id}
        transfer_bishop(previous, to, by)
        for h in db.session.scalars(
            select(BishopHandover).where(BishopHandover.status.in_(("pending", "confirmed")))
        ):
            h.status = "cancelled"
        audit.record(
            "bishop.emergency_transfer",
            "user",
            to.id,
            after={
                "reference": reference,
                "previous_bishop_user_ids": sorted(str(u) for u in previous),
            },
            actor=by,
        )
        notify(
            church_scope_user_ids() | {to.id} | previous,
            "bishop_emergency_transfer",
            "Bishop role changed (emergency)",
            f"{to.display_name} is now the Bishop, on the authority of letter {reference}. "
            f"Run on the server by {by.display_name}.",
            link="/settings",
        )
        db.session.commit()
        click.echo(f"{to.display_name} is now the Bishop (reference {reference}).")

    @app.cli.command("seed-demo")
    def seed_demo_cmd() -> None:
        """Demo data for development only. Refuses to run in production."""
        settings: Settings = current_app.extensions["settings"]
        if settings.app_env == "production":
            raise click.ClickException("seed-demo never runs in production.")
        from app.seed_demo import seed_demo

        click.echo(seed_demo())
