CREATE TABLE IF NOT EXISTS kv (key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS parties (
  id INTEGER PRIMARY KEY, kind TEXT, name TEXT UNIQUE, contact TEXT, phone TEXT, email TEXT, gstin TEXT,
  language TEXT DEFAULT 'hi', notes TEXT DEFAULT '');
CREATE TABLE IF NOT EXISTS facts (
  id INTEGER PRIMARY KEY, party TEXT, text TEXT, source TEXT, created TEXT);
CREATE TABLE IF NOT EXISTS documents (
  id INTEGER PRIMARY KEY, kind TEXT, number TEXT UNIQUE, party TEXT, gstin TEXT, date TEXT, due_date TEXT,
  taxable REAL, cgst REAL, sgst REAL, igst REAL, total REAL, paid REAL DEFAULT 0, credited REAL DEFAULT 0,
  status TEXT DEFAULT 'open', source TEXT, file TEXT, meta TEXT DEFAULT '{}');
CREATE TABLE IF NOT EXISTS bank_txns (
  id INTEGER PRIMARY KEY, date TEXT, narration TEXT, ref TEXT, debit REAL, credit REAL, balance REAL,
  matched_doc TEXT, source TEXT, UNIQUE(date, narration, ref, debit, credit));
CREATE TABLE IF NOT EXISTS workflows (
  id INTEGER PRIMARY KEY, kind TEXT, period TEXT, status TEXT, created TEXT, state TEXT DEFAULT '{}');
CREATE TABLE IF NOT EXISTS steps (
  workflow_id INTEGER, step TEXT, title TEXT, seq INTEGER, status TEXT, run_after TEXT, result TEXT DEFAULT '{}',
  updated TEXT, PRIMARY KEY (workflow_id, step));
CREATE TABLE IF NOT EXISTS approvals (
  id TEXT PRIMARY KEY, workflow_id INTEGER, kind TEXT, title TEXT, detail TEXT, amount REAL, status TEXT,
  created TEXT, decided TEXT, decided_by TEXT, via TEXT);
CREATE TABLE IF NOT EXISTS calls (
  id INTEGER PRIMARY KEY, workflow_id INTEGER, party TEXT, phone TEXT, language TEXT, status TEXT,
  outcome TEXT DEFAULT '{}', transcript TEXT DEFAULT '[]', started TEXT, ended TEXT);
CREATE TABLE IF NOT EXISTS audit (
  id INTEGER PRIMARY KEY, ts TEXT, business_ts TEXT, actor TEXT, action TEXT, detail TEXT, screenshot TEXT,
  prev_hash TEXT, hash TEXT);
