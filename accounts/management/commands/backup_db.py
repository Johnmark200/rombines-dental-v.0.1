"""
Management command to create automated, timestamped backups of the clinic database
and provide disaster recovery capabilities.

Usage:
    python manage.py backup_db
    python manage.py backup_db --keep 14
    python manage.py backup_db --restore path/to/backup.sqlite3
"""
import os
import shutil
import sqlite3
import gzip
from datetime import datetime
from pathlib import Path
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError


class Command(BaseCommand):
    help = "Backup and restore the clinic database with rotation and gzip compression"

    def add_arguments(self, parser):
        parser.add_argument(
            "--keep",
            type=int,
            default=30,
            help="Number of most recent backups to retain (older ones pruned)",
        )
        parser.add_argument(
            "--restore",
            type=str,
            help="Path to an existing backup file to restore into active database",
        )
        parser.add_argument(
            "--dump-sql",
            action="store_true",
            help="Also create an uncompressed SQL script dump",
        )

    def handle(self, *args, **options):
        db_path = Path(settings.DATABASES["default"]["NAME"])
        backup_dir = Path(settings.BASE_DIR) / "backups"
        backup_dir.mkdir(parents=True, exist_ok=True)

        restore_path = options.get("restore")
        if restore_path:
            self._handle_restore(restore_path, db_path)
            return

        if not db_path.exists():
            raise CommandError(f"Database file not found at: {db_path}")

        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        target_name = f"rombines_backup_{timestamp}.sqlite3.gz"
        target_path = backup_dir / target_name

        self.stdout.write(f"Initiating live backup of: {db_path.name}...")

        # 1. Use SQLite Online Backup API for atomic snapshot without locking writes
        temp_raw = backup_dir / f"temp_{timestamp}.sqlite3"
        try:
            src_conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
            dst_conn = sqlite3.connect(temp_raw)
            with dst_conn:
                src_conn.backup(dst_conn)
            src_conn.close()
            dst_conn.close()

            # 2. Gzip compress the snapshot
            with open(temp_raw, "rb") as f_in, gzip.open(target_path, "wb", compresslevel=9) as f_out:
                shutil.copyfileobj(f_in, f_out)

            temp_raw.unlink(missing_ok=True)
            size_kb = target_path.stat().st_size / 1024
            self.stdout.write(
                self.style.SUCCESS(f"[OK] Backup created successfully: {target_name} ({size_kb:.1f} KB)")
            )

            # Optional SQL dump
            if options.get("dump_sql"):
                sql_name = f"rombines_dump_{timestamp}.sql"
                sql_path = backup_dir / sql_name
                conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
                with open(sql_path, "w", encoding="utf-8") as f_sql:
                    for line in conn.iterdump():
                        f_sql.write(f"{line}\n")
                conn.close()
                self.stdout.write(self.style.SUCCESS(f"[OK] SQL dump generated: {sql_name}"))

        except Exception as e:
            if temp_raw.exists():
                temp_raw.unlink(missing_ok=True)
            raise CommandError(f"Backup failed: {e}")

        # 3. Rotate older backups
        keep_count = options["keep"]
        backups = sorted(backup_dir.glob("rombines_backup_*.sqlite3.gz"), key=lambda p: p.stat().st_mtime)
        if len(backups) > keep_count:
            to_remove = backups[:-keep_count]
            for old_p in to_remove:
                old_p.unlink()
                self.stdout.write(f"Pruned older backup: {old_p.name}")

    def _handle_restore(self, restore_file, active_db):
        r_path = Path(restore_file)
        if not r_path.exists():
            raise CommandError(f"Restore source file not found: {r_path}")

        self.stdout.write(self.style.WARNING(f"WARNING: Restoring will overwrite active database: {active_db}"))
        confirm = input("Type 'RESTORE' to proceed: ").strip()
        if confirm != "RESTORE":
            self.stdout.write(self.style.ERROR("Restore operation aborted by user."))
            return

        # Backup existing database before overwriting
        pre_restore = active_db.with_suffix(".pre_restore.bak")
        shutil.copy2(active_db, pre_restore)
        self.stdout.write(f"Pre-restore safety snapshot created: {pre_restore.name}")

        if r_path.suffix == ".gz":
            with gzip.open(r_path, "rb") as f_in, open(active_db, "wb") as f_out:
                shutil.copyfileobj(f_in, f_out)
        else:
            shutil.copy2(r_path, active_db)

        self.stdout.write(self.style.SUCCESS("✓ Database restored successfully!"))
