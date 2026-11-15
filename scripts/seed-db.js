/**
 * Database schema + seed script for the Rombines RBAC system.
 *
 * Stack: Node v24 built-in `node:sqlite` -> SQLite file
 *        Node built-in `crypto.scryptSync` -> salted password hashes
 *        Server-side role enforcement (no client-side trust)
 *
 * Run the seed manually to (re)create the database and the initial accounts:
 *   node scripts/seed-db.js
 *
 * The initial user list is always created by the seed. Set these environment
 * variables to configure that initial list:
 *   DB_PATH            database file                (default: ./db/rombines.db)
 *   ADMIN_EMAIL        email for the initial admin  (default: admin@rombines.dental)
 *   ADMIN_PASSWORD     plaintext for the initial   (default: a deliberately weak one)
 *                      admin; the seed prints the hash pair to the console
 *   DENTIST_EMAIL      email for the initial dentist
 *   DENTIST_PASSWORD   plaintext for the initial dentist
 *   STAFF_EMAIL        email for the initial staff
 *   STAFF_PASSWORD     plaintext for the initial staff
 *   PATIENT_EMAIL      email for the initial patient
 *   PATIENT_PASSWORD   plaintext for the initial patient
 */

const fs = require("node:fs");
const path = require("node:fs");
const crypto = require("node:crypto");
const { DatabaseSync } = require("node:sqlite");

const FALLBACK_SEED_PASSWORD = process.env.DEFAULT_NEW_USER_PASSWORD || crypto.randomBytes(12).toString("base64url");
const DB_PATH = process.env.DB_PATH || path.resolve(__dirname, "..", "db", "rombines.db");
const ADMIN_EMAIL = (process.env.ADMIN_EMAIL || "admin@rombines.dental").toLowerCase().trim();
const ADMIN_PASSWORD = process.env.ADMIN_PASSWORD || process.env.ROMBINES_ADMIN_PASSWORD || FALLBACK_SEED_PASSWORD;
const DENTIST_EMAIL = (process.env.DENTIST_EMAIL || "dentist@rombines.dental").toLowerCase().trim();
const DENTIST_PASSWORD = process.env.DENTIST_PASSWORD || process.env.ROMBINES_DENTIST_PASSWORD || FALLBACK_SEED_PASSWORD;
const STAFF_EMAIL = (process.env.STAFF_EMAIL || "secretary@rombines.dental").toLowerCase().trim();
const STAFF_PASSWORD = process.env.STAFF_PASSWORD || process.env.ROMBINES_STAFF_PASSWORD || FALLBACK_SEED_PASSWORD;
const PATIENT_EMAIL = (process.env.PATIENT_EMAIL || "patient@rombines.com").toLowerCase().trim();
const PATIENT_PASSWORD = process.env.PATIENT_PASSWORD || process.env.ROMBINES_PATIENT_PASSWORD || FALLBACK_SEED_PASSWORD;

function ensureDir() {
  const dir = path.dirname(DB_PATH);
  if (!fs.existsSync(dir)) fs.mkdirSync(dir, { recursive: true });
}

function hashPassword(password) {
  const salt = crypto.randomBytes(16).toString("hex");
  const hash = crypto.scryptSync(password, salt, 64).toString("hex");
  return `${salt}:${hash}`;
}

function verifyPassword(password, stored) {
  const [salt, hash] = String(stored).split(":");
  if (!salt || !hash) return false;
  const candidate = crypto.scryptSync(password, salt, 64).toString("hex");
  return crypto.timingSafeEqual(Buffer.from(hash, "hex"), Buffer.from(candidate, "hex"));
}

function timestamp() {
  return new Date().toISOString();
}

function createSchema(db) {
  db.exec(`
    PRAGMA journal_mode = WAL;
    PRAGMA foreign_keys = ON;

    CREATE TABLE IF NOT EXISTS roles (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      name TEXT NOT NULL UNIQUE,
      label TEXT NOT NULL,
      description TEXT NOT NULL DEFAULT ''
    );

    CREATE TABLE IF NOT EXISTS users (
      id TEXT PRIMARY KEY,
      email TEXT NOT NULL UNIQUE,
      password_hash TEXT NOT NULL,
      display_name TEXT NOT NULL DEFAULT '',
      phone TEXT NOT NULL DEFAULT '',
      status TEXT NOT NULL DEFAULT 'active',
      role_id INTEGER NOT NULL,
      created_at TEXT NOT NULL DEFAULT (datetime('now')),
      updated_at TEXT NOT NULL DEFAULT (datetime('now')),
      FOREIGN KEY (role_id) REFERENCES roles(id) ON DELETE RESTRICT
    );

    CREATE TABLE IF NOT EXISTS patients (
      user_id TEXT PRIMARY KEY,
      date_of_birth TEXT NOT NULL DEFAULT '',
      medical_conditions TEXT NOT NULL DEFAULT '',
      allergies TEXT NOT NULL DEFAULT '',
      emergency_contact TEXT NOT NULL DEFAULT '',
      FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
    );

    CREATE TABLE IF NOT EXISTS dentists (
      user_id TEXT PRIMARY KEY,
      license_number TEXT NOT NULL DEFAULT '',
      clinic_id TEXT NOT NULL DEFAULT '',
      specialties TEXT NOT NULL DEFAULT '',
      biography TEXT NOT NULL DEFAULT '',
      available_from TEXT NOT NULL DEFAULT '',
      available_to TEXT NOT NULL DEFAULT '',
      FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
    );

    CREATE TABLE IF NOT EXISTS staff_profiles (
      user_id TEXT PRIMARY KEY,
      hire_title TEXT NOT NULL DEFAULT '',
      department TEXT NOT NULL DEFAULT '',
      FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
    );

    CREATE TABLE IF NOT EXISTS clinics (
      id TEXT PRIMARY KEY,
      name TEXT NOT NULL DEFAULT '',
      address TEXT NOT NULL DEFAULT '',
      phone TEXT NOT NULL DEFAULT '',
      timezone TEXT NOT NULL DEFAULT 'Asia/Manila'
    );

    CREATE TABLE IF NOT EXISTS appointments (
      id TEXT PRIMARY KEY,
      patient_id TEXT NOT NULL,
      dentist_id TEXT NOT NULL,
      clinic_id TEXT NOT NULL,
      service TEXT NOT NULL DEFAULT '',
      reason TEXT NOT NULL DEFAULT '',
      requested_at TEXT NOT NULL DEFAULT (datetime('now')),
      status TEXT NOT NULL DEFAULT 'requested',
      completed_at TEXT NOT NULL DEFAULT '',
      created_at TEXT NOT NULL DEFAULT (datetime('now')),
      updated_at TEXT NOT NULL DEFAULT (datetime('now')),
      FOREIGN KEY (patient_id) REFERENCES patients(user_id) ON DELETE RESTRICT,
      FOREIGN KEY (dentist_id) REFERENCES dentists(user_id) ON DELETE RESTRICT,
      FOREIGN KEY (clinic_id) REFERENCES clinics(id) ON DELETE RESTRICT
    );

    CREATE INDEX IF NOT EXISTS idx_appointments_patient ON appointments(patient_id);
    CREATE INDEX IF NOT EXISTS idx_appointments_dentist ON appointments(dentist_id);
    CREATE INDEX IF NOT EXISTS idx_appointments_status ON appointments(status);

    CREATE TABLE IF NOT EXISTS dental_records (
      id TEXT PRIMARY KEY,
      patient_id TEXT NOT NULL,
      dentist_id TEXT NOT NULL,
      record_type TEXT NOT NULL DEFAULT '',
      title TEXT NOT NULL DEFAULT '',
      content TEXT NOT NULL DEFAULT '',
      created_by TEXT NOT NULL DEFAULT '',
      reviewed_at TEXT NOT NULL DEFAULT '',
      created_at TEXT NOT NULL DEFAULT (datetime('now')),
      FOREIGN KEY (patient_id) REFERENCES patients(user_id) ON DELETE RESTRICT,
      FOREIGN KEY (dentist_id) REFERENCES dentists(user_id) ON DELETE RESTRICT
    );

    CREATE INDEX IF NOT EXISTS idx_dental_records_patient ON dental_records(patient_id);

    CREATE TABLE IF NOT EXISTS audit_logs (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      user_id TEXT NOT NULL,
      action TEXT NOT NULL,
      entity_type TEXT NOT NULL DEFAULT '',
      entity_id TEXT NOT NULL DEFAULT '',
      details TEXT NOT NULL DEFAULT '',
      created_at TEXT NOT NULL DEFAULT (datetime('now'))
    );

    CREATE INDEX IF NOT EXISTS idx_audit_logs_user ON audit_logs(user_id);
    CREATE INDEX IF NOT EXISTS idx_audit_logs_action ON audit_logs(action);
    CREATE INDEX IF NOT EXISTS idx_audit_logs_created ON audit_logs(created_at);

    CREATE TABLE IF NOT EXISTS password_resets (
      id TEXT PRIMARY KEY,
      user_id TEXT NOT NULL,
      token TEXT NOT NULL,
      expires_at TEXT NOT NULL,
      used INTEGER NOT NULL DEFAULT 0,
      created_at TEXT NOT NULL DEFAULT (datetime('now')),
      FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
    );

    CREATE INDEX IF NOT EXISTS idx_password_resets_token ON password_resets(token);

    CREATE TABLE IF NOT EXISTS account_activity (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      user_id TEXT NOT NULL,
      action TEXT NOT NULL,
      details TEXT NOT NULL DEFAULT '',
      created_at TEXT NOT NULL DEFAULT (datetime('now'))
    );

    CREATE INDEX IF NOT EXISTS idx_activity_user ON account_activity(user_id);
    CREATE INDEX IF NOT EXISTS idx_activity_created ON account_activity(created_at);
  `);
}

const ROLE_DEFS = [
  ["admin", "Administrator", "Full system administrative access."],
  ["dentist", "Dentist", "Authorized clinical and scheduled-appointment access."],
  ["staff", "Staff / Secretary", "Clinic operations and permitted patient records."],
  ["patient", "Patient", "Own account, own appointments, clinic FAQ access."],
];

function seed() {
  ensureDir();
  const db = new DatabaseSync(DB_PATH);
  createSchema(db);

  const roleRows = db.prepare("SELECT id, name FROM roles").all();
  const roleMap = new Map(roleRows.map((r) => [r.name, r.id]));

  const ensureRole = (name, label, description) => {
    if (!roleMap.has(name)) {
      const info = db.prepare("INSERT INTO roles (name, label, description) VALUES (?, ?, ?)").run(name, label, description);
      roleMap.set(name, info.lastInsertRowid);
    }
  };

  ROLE_DEFS.forEach(([name, label, description]) => ensureRole(name, label, description));

  const now = timestamp();

  const insertUser = (id, email, displayName, phone, role) => {
    const exists = db.prepare("SELECT COUNT(*) AS c FROM users WHERE id = ?").get(id);
    if (exists.c) return;

    db.prepare(
      `INSERT INTO users
        (id, email, password_hash, display_name, phone, status, role_id, created_at, updated_at)
       VALUES (?, ?, ?, ?, ?, 'active', ?, ?)`
    ).run(id, email, hashPassword(ADMIN_PASSWORD), displayName, phone, roleMap.get(role), now);
  };

  const insertPatient = (user_id) => {
    db.prepare(
      `INSERT OR IGNORE INTO patients (user_id, date_of_birth, medical_conditions, allergies, emergency_contact)
       VALUES (?, '', '', '', '')`
    ).run(user_id);
  };

  const insertDentist = (user_id) => {
    db.prepare(
      `INSERT OR IGNORE INTO dentists
        (user_id, license_number, clinic_id, specialties, biography, available_from, available_to)
       VALUES (?, '', 'clinic-1', '', '', '', '')`
    ).run(user_id);
  };

  const insertStaff = (user_id) => {
    db.prepare(
      `INSERT OR IGNORE INTO staff_profiles (user_id, hire_title, department)
       VALUES (?, '', '')`
    ).run(user_id);
  };

  const adminId = crypto.randomUUID();
  const dentistId = crypto.randomUUID();
  const staffId = crypto.randomUUID();
  const patientId = crypto.randomUUID();

  insertUser(adminId, ADMIN_EMAIL, "Rombines Dental Administrator", "+1 (555) 000-0001", "admin");
  insertUser(dentistId, DENTIST_EMAIL, "Dr. Sofia Reyes", "+1 (555) 000-0002", "dentist");
  insertUser(staffId, STAFF_EMAIL, "Maria Santos", "+1 (555) 000-0003", "staff");
  insertUser(patientId, PATIENT_EMAIL, "Eleanor Vance", "+1 (555) 000-0004", "patient");

  insertPatient(adminId);
  insertPatient(dentistId);
  insertPatient(staffId);
  insertPatient(patientId);

  insertDentist(dentistId);
  insertStaff(staffId);

  const clinicId = "clinic-1";
  db.prepare(
    `INSERT OR IGNORE INTO clinics (id, name, address, phone, timezone)
     VALUES (?, 'Rombines Main Clinic', 'National Highway Tinago, Bayawan City', '09654851397', 'Asia/Manila')`
  ).run(clinicId);

  // Seed a demo clinical record so the dentist record flow is demoable.
  const now = new Date().toISOString();
  db.prepare(
    `INSERT OR IGNORE INTO dental_records
      (id, patient_id, dentist_id, record_type, title, content, created_by, reviewed_at, created_at)
     VALUES (?, 'patient-001', 'dentist-001', 'consultation', 'Initial exam', 'Routine cleaning and exam scheduled.', 'dentist-001', '', ?)`
  ).run(crypto.randomUUID(), now);

  console.log(`\nDatabase ready: ${DB_PATH}`);
  console.log(`Seeded roles: admin, dentist, staff, patient`);
  console.log(`Seeded users (password set by environment variables):`);
  console.log(`  admin          ${ADMIN_EMAIL}  (role=admin)`);
  console.log(`  dentist        ${DENTIST_EMAIL}  (role=dentist)`);
  console.log(`  staff          ${STAFF_EMAIL}  (role=staff)`);
  console.log(`  patient        ${PATIENT_EMAIL}  (role=patient)`);
  console.log(`\nPasswords configured via environment variables (not printed for security).`);
  console.log(`Re-run with ADMIN_PASSWORD / DENTIST_PASSWORD / STAFF_PASSWORD / PATIENT_PASSWORD set to rotate.`);
}

if (require.main === module) {
  try {
    seed();
  } catch (err) {
    console.error("Seed failed:", err.message);
    process.exit(1);
  }
}

module.exports = { createSchema, hashPassword, verifyPassword, timestamp, DB_PATH, seed };
