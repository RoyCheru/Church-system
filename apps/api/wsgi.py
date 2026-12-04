"""WSGI entry point: ``gunicorn wsgi:app`` (Render) or ``flask --app wsgi run`` (local)."""

from app import create_app

app = create_app()
