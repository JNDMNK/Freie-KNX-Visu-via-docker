import json
import sqlite3
from contextlib import closing
from pathlib import Path

from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from fastapi.testclient import TestClient
from sqlalchemy import text

from app import db as db_module
from app.config import Settings
from app.db import make_engine, migrate
from app.main import create_app
from app.models import Base

from .conftest import PASSWORD


def test_models_match_migrations(settings: Settings) -> None:
    settings.data_dir.mkdir()
    engine = make_engine(settings.database_path)
    assert migrate(settings, engine) is None  # nothing to back up yet
    with engine.connect() as connection:
        assert compare_metadata(MigrationContext.configure(connection), Base.metadata) == []


def test_existing_data_is_backed_up_before_a_migration(settings: Settings) -> None:
    settings.data_dir.mkdir()
    engine = make_engine(settings.database_path)
    migrate(settings, engine)
    with closing(sqlite3.connect(settings.database_path)) as raw:
        raw.execute("INSERT INTO setting VALUES ('probe', '{\"kept\": true}')")
        # Pretend an older version wrote this file and replay the migration.
        raw.execute("UPDATE alembic_version SET version_num = '0000'")
        raw.commit()

    # An unknown revision makes the upgrade fail, but only after the backup.
    try:
        migrate(settings, engine)
    except Exception as error:
        assert "0000" in str(error)
    backups = list(settings.backup_dir.glob("before-migration-*-0000.db"))
    assert len(backups) == 1
    with closing(sqlite3.connect(backups[0])) as raw:
        assert raw.execute("SELECT value FROM setting").fetchone() == ('{"kept": true}',)


def test_data_survives_a_restart(settings: Settings) -> None:
    for expected_setup in (True, False):
        with TestClient(create_app(settings)) as client:
            client.headers["X-KNX-Visu"] = "1"
            assert client.get("/api/session").json()["setup_required"] is expected_setup
            if expected_setup:
                local = TestClient(client.app, client=("127.0.0.1", 1), headers=client.headers)
                local.post("/api/setup", json={"username": "Jan", "password": PASSWORD})


def test_backup_never_leaves_a_half_written_file(tmp_path: Path) -> None:
    source = tmp_path / "a.db"
    with closing(sqlite3.connect(source)) as raw:
        raw.execute("CREATE TABLE t (x)")
        raw.commit()
    db_module.backup_database(source, tmp_path / "out" / "b.db")
    assert [p.name for p in (tmp_path / "out").iterdir()] == ["b.db"]


def test_first_release_upgrades_with_a_backup(settings: Settings) -> None:
    settings.data_dir.mkdir()
    engine = make_engine(settings.database_path)
    config = Config(str(db_module.ALEMBIC_INI))
    with engine.begin() as connection:
        config.attributes["connection"] = connection
        command.upgrade(config, "0001")
        connection.execute(text("INSERT INTO setting VALUES ('probe', '{}')"))
    backup = migrate(settings, engine)
    assert backup is not None
    assert backup.name.endswith("-0001.db")
    with engine.connect() as connection:
        assert connection.scalar(text("SELECT key FROM setting")) == "probe"
        assert connection.scalar(text("SELECT count(*) FROM datapoint")) == 0


def test_new_data_types_arrive_with_the_next_import(settings: Settings) -> None:
    """Addresses that an older version could not use must not count as deleted by the admin."""
    settings.data_dir.mkdir()
    engine = make_engine(settings.database_path)
    config = Config(str(db_module.ALEMBIC_INI))
    with engine.begin() as connection:
        config.attributes["connection"] = connection
        command.upgrade(config, "0009")
        connection.execute(
            text(
                "INSERT INTO driver_instance (id, type, name, enabled, config)"
                " VALUES (1, 'knx', 'KNX', 1, '{}')"
            )
        )
        project = '{"addresses": [{"address": "1/1/1", "dpt": "232.600"},'
        project += ' {"address": "1/1/2", "dpt": "1.001"}]}'
        connection.execute(
            text(
                "INSERT INTO project_import (driver_id, file_name, imported_at, project)"
                " VALUES (1, 'x', '2026-01-01', :project)"
            ),
            {"project": project},
        )
        connection.execute(
            text(
                "INSERT INTO datapoint (driver_id, address, name, value_type, readable, writable,"
                " imported, options) VALUES (1, '1/1/3', 'Szene', 'number', 0, 1, 1, :options)"
            ),
            {"options": '{"dpt": "17.001"}'},
        )
    migrate(settings, engine)
    with engine.connect() as connection:
        (stored,) = connection.execute(text("SELECT project FROM project_import")).one()
        assert [item["dpt"] for item in json.loads(stored)["addresses"]] == [None, "1.001"]
        assert connection.execute(text("SELECT value_type FROM datapoint")).one() == ("scene",)
