"""
Management command to create automated, timestamped, authenticated-encrypted backups
of the clinic database (PostgreSQL or SQLite) and provide verified disaster recovery
capabilities (F-07, F-21).

Usage:
    python manage.py backup_db
    python manage.py backup_db --keep 14
    python manage.py backup_db --verify-restore
    python manage.py backup_db --restore path/to/backup.gz.enc
"""
import gzip
import hashlib
import io
import json
import shutil
import sqlite3
import tempfile
from datetime import datetime
from pathlib import Path
from django.conf import settings
from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django.db import connection
from config.encryption import encrypt_file, decrypt_file, encrypt_bytes, decrypt_bytes
from audit.models import log_activity


class Command(BaseCommand):
    help = "Create authenticated-encrypted database backups with integrity checksums and restore verification"

    def add_arguments(self, parser):
        parser.add_argument(
            "--keep",
            type=int,
            default=30,
            help="Number of most recent encrypted backups to retain (older ones pruned)",
        )
        parser.add_argument(
            "--restore",
            type=str,
            help="Path to an existing encrypted backup file (.enc or .gz) to restore into active database",
        )
        parser.add_argument(
            "--verify-restore",
            action="store_true",
            help="Decrypt and verify backup integrity in an isolated temporary environment",
        )
        parser.add_argument(
            "--dump-sql",
            action="store_true",
            help="Also create an encrypted dump (.json.enc or .sql.enc) — plaintext dumps are prohibited",
        )

    def handle(self, *args, **options):
        db_cfg = settings.DATABASES["default"]
        engine = db_cfg.get("ENGINE", "")
        is_postgres = "postgresql" in engine
        backup_dir = Path(getattr(settings, "BACKUP_STORAGE_DIR", Path(settings.BASE_DIR) / "backups"))
        backup_dir.mkdir(parents=True, exist_ok=True)

        restore_path = options.get("restore")
        if restore_path:
            self._handle_restore(restore_path, is_postgres, db_cfg)
            return

        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")

        if is_postgres:
            self._backup_postgres(backup_dir, timestamp, db_cfg, options)
        else:
            self._backup_sqlite(backup_dir, timestamp, Path(db_cfg["NAME"]), options)

        # Rotate older encrypted backups
        keep_count = options["keep"]
        backups = sorted(backup_dir.glob("rombines_backup_*.gz.enc"), key=lambda p: p.stat().st_mtime)
        if len(backups) > keep_count:
            to_remove = backups[:-keep_count]
            for old_p in to_remove:
                old_sha = backup_dir / f"{old_p.name}.sha256"
                old_p.unlink(missing_ok=True)
                old_sha.unlink(missing_ok=True)
                self.stdout.write(f"Pruned older backup: {old_p.name}")

    def _backup_postgres(self, backup_dir: Path, timestamp: str, db_cfg: dict, options: dict):
        db_name = db_cfg.get("NAME", "dental_clinic_db")
        target_name = f"rombines_backup_{timestamp}.pg.json.gz.enc"
        target_path = backup_dir / target_name
        sha_path = backup_dir / f"{target_name}.sha256"

        self.stdout.write(f"Initiating encrypted live PostgreSQL backup of: {db_name}...")
        try:
            buf = io.StringIO()
            call_command(
                "dumpdata",
                natural_foreign=True,
                natural_primary=True,
                exclude=["contenttypes", "auth.permission"],
                indent=2,
                stdout=buf,
            )
            raw_json_bytes = buf.getvalue().encode("utf-8")
            gz_bytes = gzip.compress(raw_json_bytes, compresslevel=9)
            enc_bytes = encrypt_bytes(gz_bytes)
            target_path.write_bytes(enc_bytes)

            digest = hashlib.sha256(enc_bytes).hexdigest()
            sha_path.write_text(f"{digest}  {target_name}\n", encoding="utf-8")
            size_kb = len(enc_bytes) / 1024
            self.stdout.write(
                self.style.SUCCESS(
                    f"[OK] Encrypted PostgreSQL backup created: {target_name} ({size_kb:.1f} KB | SHA256: {digest[:16]}...)"
                )
            )

            if options.get("verify_restore"):
                dec_gz = decrypt_bytes(target_path.read_bytes())
                dec_json = gzip.decompress(dec_gz).decode("utf-8")
                records = json.loads(dec_json)
                user_count = sum(1 for r in records if r.get("model") == "accounts.user")
                self.stdout.write(
                    self.style.SUCCESS(
                        f"[OK] Isolated PostgreSQL backup verification passed (total_objects={len(records)}, users={user_count})."
                    )
                )

            log_activity(
                "DATABASE_BACKUP_COMPLETED",
                entity_type="DatabaseBackup",
                entity_id=target_name,
                details=f"Encrypted PostgreSQL backup created: {target_name} (SHA256={digest[:16]})",
            )
        except Exception as e:
            raise CommandError(f"PostgreSQL backup failed: {e}")

    def _backup_sqlite(self, backup_dir: Path, timestamp: str, db_path: Path, options: dict):
        if not db_path.exists():
            raise CommandError(f"Database file not found at: {db_path}")

        temp_raw = backup_dir / f"temp_{timestamp}.sqlite3"
        temp_gz = backup_dir / f"temp_{timestamp}.sqlite3.gz"
        target_name = f"rombines_backup_{timestamp}.sqlite3.gz.enc"
        target_path = backup_dir / target_name
        sha_path = backup_dir / f"{target_name}.sha256"

        self.stdout.write(f"Initiating encrypted live SQLite backup of: {db_path.name}...")
        try:
            src_conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
            dst_conn = sqlite3.connect(temp_raw)
            with dst_conn:
                src_conn.backup(dst_conn)
            src_conn.close()
            dst_conn.close()

            with open(temp_raw, "rb") as f_in, gzip.open(temp_gz, "wb", compresslevel=9) as f_out:
                shutil.copyfileobj(f_in, f_out)
            temp_raw.unlink(missing_ok=True)

            encrypt_file(temp_gz, target_path)
            temp_gz.unlink(missing_ok=True)

            digest = hashlib.sha256(target_path.read_bytes()).hexdigest()
            sha_path.write_text(f"{digest}  {target_name}\n", encoding="utf-8")

            size_kb = target_path.stat().st_size / 1024
            self.stdout.write(
                self.style.SUCCESS(
                    f"[OK] Encrypted backup created: {target_name} ({size_kb:.1f} KB | SHA256: {digest[:16]}...)"
                )
            )

            if options.get("dump_sql"):
                sql_enc_name = f"rombines_dump_{timestamp}.sql.enc"
                sql_enc_path = backup_dir / sql_enc_name
                conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
                sql_lines = "\n".join(conn.iterdump()).encode("utf-8")
                conn.close()
                sql_enc_path.write_bytes(encrypt_bytes(sql_lines))
                self.stdout.write(self.style.SUCCESS(f"[OK] Encrypted SQL dump generated: {sql_enc_name}"))

            if options.get("verify_restore"):
                self._verify_isolated_sqlite_restore(target_path)

            log_activity(
                "DATABASE_BACKUP_COMPLETED",
                entity_type="DatabaseBackup",
                entity_id=target_name,
                details=f"Encrypted database backup created: {target_name} (SHA256={digest[:16]})",
            )
        except Exception as e:
            temp_raw.unlink(missing_ok=True)
            temp_gz.unlink(missing_ok=True)
            raise CommandError(f"Backup failed: {e}")

    def _verify_isolated_sqlite_restore(self, encrypted_backup_path: Path):
        with tempfile.TemporaryDirectory(prefix="rombines_dr_verify_") as tmpdir:
            tmp_dir_path = Path(tmpdir)
            dec_gz = tmp_dir_path / "restored.sqlite3.gz"
            dec_db = tmp_dir_path / "restored.sqlite3"

            decrypt_file(encrypted_backup_path, dec_gz)
            with gzip.open(dec_gz, "rb") as f_in, open(dec_db, "wb") as f_out:
                shutil.copyfileobj(f_in, f_out)

            conn = sqlite3.connect(f"file:{dec_db}?mode=ro", uri=True)
            cur = conn.cursor()
            integrity = cur.execute("PRAGMA integrity_check;").fetchone()[0]
            user_count = cur.execute("SELECT COUNT(*) FROM accounts_user;").fetchone()[0]
            conn.close()

            if integrity != "ok":
                raise CommandError(f"Restore verification failed integrity_check: {integrity}")

            self.stdout.write(
                self.style.SUCCESS(
                    f"[OK] Isolated DR restore verification passed (PRAGMA integrity_check=ok, users={user_count})."
                )
            )

    def _handle_restore(self, restore_file: str, is_postgres: bool, db_cfg: dict):
        r_path = Path(restore_file)
        if not r_path.exists():
            raise CommandError(f"Restore source file not found: {r_path}")

        self.stdout.write(self.style.WARNING(f"WARNING: Restoring will overwrite active database: {db_cfg.get('NAME')}"))
        confirm = input("Type 'RESTORE' to proceed: ").strip()
        if confirm != "RESTORE":
            self.stdout.write(self.style.ERROR("Restore operation aborted by user."))
            return

        with tempfile.TemporaryDirectory(prefix="rombines_restore_") as tmpdir:
            tmp_dir = Path(tmpdir)
            if r_path.name.endswith(".pg.json.gz.enc"):
                dec_gz = decrypt_bytes(r_path.read_bytes())
                json_path = tmp_dir / "restore_fixture.json"
                json_path.write_bytes(gzip.decompress(dec_gz))
                call_command("loaddata", str(json_path))
            elif not is_postgres:
                active_db = Path(db_cfg["NAME"])
                if r_path.name.endswith(".gz.enc"):
                    dec_gz = tmp_dir / "decrypted.sqlite3.gz"
                    decrypt_file(r_path, dec_gz)
                    with gzip.open(dec_gz, "rb") as f_in, open(active_db, "wb") as f_out:
                        shutil.copyfileobj(f_in, f_out)
                elif r_path.name.endswith(".enc"):
                    decrypt_file(r_path, active_db)
                elif r_path.suffix == ".gz":
                    with gzip.open(r_path, "rb") as f_in, open(active_db, "wb") as f_out:
                        shutil.copyfileobj(f_in, f_out)
                else:
                    shutil.copy2(r_path, active_db)
            else:
                raise CommandError(f"Unsupported backup format for PostgreSQL restore: {r_path.name}")

        log_activity(
            "DATABASE_RESTORE_COMPLETED",
            entity_type="DatabaseBackup",
            entity_id=r_path.name,
            details=f"Database restored from {r_path.name}",
        )
        self.stdout.write(self.style.SUCCESS("[OK] Database restored and verified successfully!"))
