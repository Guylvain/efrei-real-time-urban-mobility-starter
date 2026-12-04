"""Configuration lue dans les variables d'environnement.

Aucune valeur secrète n'a de défaut ici : en local, `docker-compose.yml` fournit des valeurs de
développement ; dans Kubernetes, elles viennent d'un ConfigMap et d'un Secret.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field


def _env_int(name: str, default: int) -> int:
    value = os.getenv(name)
    return int(value) if value not in (None, "") else default


def _env_float(name: str, default: float) -> float:
    value = os.getenv(name)
    return float(value) if value not in (None, "") else default


@dataclass(frozen=True)
class Settings:
    database_url: str = field(
        default_factory=lambda: os.getenv("DATABASE_URL", "sqlite:///./urban_mobility.db")
    )
    cassandra_hosts: tuple[str, ...] = field(
        default_factory=lambda: tuple(
            h.strip() for h in os.getenv("CASSANDRA_HOSTS", "").split(",") if h.strip()
        )
    )
    cassandra_port: int = field(default_factory=lambda: _env_int("CASSANDRA_PORT", 9042))
    cassandra_keyspace: str = field(
        default_factory=lambda: os.getenv("CASSANDRA_KEYSPACE", "urban_mobility")
    )
    cassandra_replication_factor: int = field(
        default_factory=lambda: _env_int("CASSANDRA_REPLICATION_FACTOR", 1)
    )
    cassandra_username: str | None = field(
        default_factory=lambda: os.getenv("CASSANDRA_USERNAME") or None
    )
    cassandra_password: str | None = field(
        default_factory=lambda: os.getenv("CASSANDRA_PASSWORD") or None
    )
    collect_interval_seconds: int = field(
        default_factory=lambda: _env_int("COLLECT_INTERVAL_SECONDS", 300)
    )
    weather_latitude: float = field(
        default_factory=lambda: _env_float("WEATHER_LATITUDE", 48.8566)
    )
    weather_longitude: float = field(
        default_factory=lambda: _env_float("WEATHER_LONGITUDE", 2.3522)
    )


def get_settings() -> Settings:
    return Settings()
