"""The one place that opens a database connection."""

import os

import psycopg


def connect() -> psycopg.Connection:
    """Connect with the POSTGRES_* environment settings."""
    return psycopg.connect(
        host=os.environ["POSTGRES_HOST"],
        port=int(os.environ["POSTGRES_PORT"]),
        dbname=os.environ["POSTGRES_DB"],
        user=os.environ["POSTGRES_USER"],
        password=os.environ["POSTGRES_PASSWORD"],
        connect_timeout=10,
    )
