import sqlite3
from pathlib import Path

from django.apps import apps
from django.contrib.auth import get_permission_codename
from django.contrib.auth.management import create_permissions
from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction


SEEDED_TABLES = {"auth_permission", "django_content_type", "django_site"}
MARKER = "smile_journey_sqlite_import"


class Command(BaseCommand):
    help = "Import a read-only SQLite snapshot once into an empty, migrated classroom PostgreSQL database."

    def add_arguments(self, parser):
        parser.add_argument("snapshot", type=Path)

    def handle(self, snapshot, **options):
        if connection.vendor != "postgresql":
            raise CommandError("The destination must be PostgreSQL.")
        try:
            with sqlite3.connect(f"{snapshot.resolve().as_uri()}?mode=ro", uri=True) as source:
                if source.execute("PRAGMA integrity_check").fetchone() != ("ok",):
                    raise CommandError("SQLite snapshot did not pass its integrity check.")
                if source.execute("PRAGMA foreign_key_check").fetchone():
                    raise CommandError("SQLite snapshot has unresolved foreign keys.")
                counts = self.import_snapshot(source)
        except CommandError:
            raise
        except Exception as error:
            # SQL errors can contain private record contents.
            raise CommandError(f"Import stopped and rolled back ({type(error).__name__}).") from None

        for table, count in counts.items():
            self.stdout.write(f"{table}: {count}")
        self.stdout.write(self.style.SUCCESS("Imported successfully. The one-time marker is now set."))

    @transaction.atomic
    def import_snapshot(self, source):
        quote = connection.ops.quote_name
        with connection.cursor() as target:
            target.execute("SELECT pg_advisory_xact_lock(694272651)")
            target_tables = set(connection.introspection.table_names(target))
            if MARKER in target_tables:
                raise CommandError("This database already has the one-time import marker.")

            tables = sorted(target_tables - {"django_migrations"})
            quoted_tables = ", ".join(map(quote, tables))
            target.execute(f"LOCK TABLE {quoted_tables} IN ACCESS EXCLUSIVE MODE")
            for table in tables:
                if table not in SEEDED_TABLES:
                    target.execute(f"SELECT 1 FROM {quote(table)} LIMIT 1")
                    if target.fetchone():
                        raise CommandError(f"Destination table {table} already contains data.")

            target.execute("SELECT id, domain, name FROM django_site ORDER BY id")
            if target.fetchall() not in ([], [(1, "example.com", "example.com")]):
                raise CommandError("The destination already has a configured Django Site.")
            self.check_seeded_permissions(target)

            source_tables = {
                row[0] for row in source.execute("SELECT name FROM sqlite_master WHERE type='table'")
            } - {"sqlite_sequence", "django_migrations"}
            if source_tables - target_tables:
                raise CommandError("Source contains tables absent from the migrated destination.")

            target.execute(f"TRUNCATE TABLE {quoted_tables} RESTART IDENTITY")
            counts = {
                table: self.copy_table(source, target, table)
                for table in sorted(source_tables)
            }

            target.execute("SELECT 1 FROM django_site WHERE id = %s", [1])
            if not target.fetchone():
                raise CommandError("The source is missing Django Site ID 1.")

            target.execute("SET CONSTRAINTS ALL IMMEDIATE")
            for sequence in connection.introspection.sequence_list():
                table = sequence["table"]
                column = sequence.get("column")
                if table in source_tables and column:
                    target.execute("SELECT pg_get_serial_sequence(%s, %s)", [table, column])
                    name = target.fetchone()[0]
                    if name:
                        target.execute(
                            f"SELECT setval(%s, COALESCE(MAX({quote(column)}), 1), COUNT(*) > 0) FROM {quote(table)}",
                            [name],
                        )

            # Preserve imported permission IDs and create permissions added by newer migrations.
            for app in apps.get_app_configs():
                create_permissions(app, verbosity=0)
            target.execute(f"CREATE TABLE {quote(MARKER)} (imported_at timestamptz NOT NULL DEFAULT now())")
            target.execute(f"INSERT INTO {quote(MARKER)} DEFAULT VALUES")
        return counts

    def check_seeded_permissions(self, target):
        models = [model._meta for model in apps.get_models()]
        expected_types = {(meta.app_label, meta.model_name) for meta in models}
        target.execute("SELECT app_label, model FROM django_content_type")
        if set(target.fetchall()) - expected_types:
            raise CommandError("The destination contains additional Django content types.")

        expected_permissions = {
            (meta.app_label, meta.model_name, codename, str(name))
            for meta in models
            for codename, name in [
                *[(get_permission_codename(action, meta), f"Can {action} {meta.verbose_name_raw}")
                  for action in meta.default_permissions],
                *meta.permissions,
            ]
        }
        target.execute(
            "SELECT ct.app_label, ct.model, p.codename, p.name "
            "FROM auth_permission p JOIN django_content_type ct ON p.content_type_id = ct.id"
        )
        if set(target.fetchall()) - expected_permissions:
            raise CommandError("The destination contains additional or customized Django permissions.")

    def copy_table(self, source, target, table):
        quote = connection.ops.quote_name
        rows = source.execute(f"SELECT * FROM {quote(table)}")
        columns = [column[0] for column in rows.description]
        column_list = ", ".join(map(quote, columns))
        target.execute(f"SELECT {column_list} FROM {quote(table)} LIMIT 0")
        boolean_indexes = {
            index for index, column in enumerate(target.description) if column.type_code == 16
        }
        placeholders = ", ".join(["%s"] * len(columns))
        insert = f"INSERT INTO {quote(table)} ({column_list}) VALUES ({placeholders})"
        count = 0
        while True:
            batch = rows.fetchmany(500)
            if not batch:
                break
            target.executemany(insert, [
                tuple(bool(value) if index in boolean_indexes and value is not None else value
                      for index, value in enumerate(row))
                for row in batch
            ])
            count += len(batch)
        target.execute(f"SELECT COUNT(*) FROM {quote(table)}")
        if target.fetchone()[0] != count:
            raise CommandError(f"Row count mismatch for {table}.")
        return count
