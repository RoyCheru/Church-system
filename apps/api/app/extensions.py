"""Shared extension instances (initialised in the app factory)."""

from flask_sqlalchemy import SQLAlchemy
from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    """Declarative base for every model. Alembic reads ``Base.metadata``."""


db = SQLAlchemy(model_class=Base)
