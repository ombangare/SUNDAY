import sqlite3
from contextlib import contextmanager
from pathlib import Path
from decimal import Decimal, ROUND_HALF_UP
import uuid

class Store:
    def __init__(self, path):
        self.path = Path(path); self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.db() as c:
            c.executescript('''CREATE TABLE IF NOT EXISTS messages(id INTEGER PRIMARY KEY,role TEXT,text TEXT,created TEXT DEFAULT CURRENT_TIMESTAMP);
            CREATE TABLE IF NOT EXISTS tasks(id TEXT PRIMARY KEY,command TEXT,status TEXT,detail TEXT DEFAULT '',created TEXT DEFAULT CURRENT_TIMESTAMP);
            CREATE TABLE IF NOT EXISTS customers(id INTEGER PRIMARY KEY,name TEXT UNIQUE COLLATE NOCASE,phone TEXT NOT NULL DEFAULT '');
            CREATE TABLE IF NOT EXISTS invoices(id TEXT PRIMARY KEY,customer_id INTEGER REFERENCES customers(id),description TEXT,quantity INTEGER,unit_cents INTEGER,tax_bp INTEGER,created TEXT DEFAULT CURRENT_TIMESTAMP);
            CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY,value TEXT); PRAGMA user_version=1;''')
            c.execute("UPDATE tasks SET status='interrupted',detail='Outcome unknown; review before retrying' WHERE status='running'")
    @contextmanager
    def db(self):
        c=sqlite3.connect(self.path,timeout=5); c.row_factory=sqlite3.Row
        try:
            c.execute('PRAGMA foreign_keys=ON'); yield c; c.commit()
        except BaseException:
            c.rollback(); raise
        finally: c.close()
    def message(self,role,text):
        with self.db() as c:
            c.execute('INSERT INTO messages(role,text) VALUES (?,?)',(role,text)); c.execute('DELETE FROM messages WHERE id NOT IN (SELECT id FROM messages ORDER BY id DESC LIMIT 200)')
    def history(self):
        with self.db() as c: return [dict(r) for r in c.execute('SELECT role,text FROM messages ORDER BY id DESC LIMIT 12').fetchall()[::-1]]
    def mic_muted(self):
        with self.db() as c:
            row = c.execute("SELECT value FROM settings WHERE key='mic_muted'").fetchone()
            return row is not None and row["value"] == "1"
    def set_mic_muted(self, muted):
        with self.db() as c:
            c.execute("INSERT OR REPLACE INTO settings(key,value) VALUES('mic_muted',?)", (str(int(muted)),))
    def start(self,cmd):
        id=uuid.uuid4().hex
        with self.db() as c: c.execute('INSERT INTO tasks(id,command,status) VALUES (?,?,?)',(id,cmd,'running'))
        return id
    def finish(self,id,status,detail):
        with self.db() as c: c.execute('UPDATE tasks SET status=?,detail=? WHERE id=?',(status,detail,id))
    def customers(self):
        with self.db() as c: return [dict(r) for r in c.execute('SELECT * FROM customers ORDER BY name')]
    def customer(self,name):
        with self.db() as c:
            r=c.execute('SELECT * FROM customers WHERE name=? COLLATE NOCASE',(name,)).fetchone(); return dict(r) if r else None
    def add_customer(self,name,phone):
        with self.db() as c: c.execute('INSERT INTO customers(name,phone) VALUES (?,?)',(name,phone))
    def edit_customer(self,name,phone):
        with self.db() as c:
            if c.execute('UPDATE customers SET phone=? WHERE name=? COLLATE NOCASE',(phone,name)).rowcount!=1: raise ValueError('Customer not found.')
    def add_invoice(self,name,description,quantity,price,tax):
        customer=self.customer(name)
        if not customer: raise ValueError('Customer not found.')
        price=Decimal(price); tax=Decimal(tax)
        if not price.is_finite() or not tax.is_finite() or not 0<=tax<=100 or not 0<=price<=Decimal('100000000') or not 1<=quantity<=100000: raise ValueError('Invalid quantity, price or tax.')
        if price!=price.quantize(Decimal('.01')) or tax!=tax.quantize(Decimal('.01')): raise ValueError('Use at most two decimal places.')
        id=uuid.uuid4().hex[:12]
        with self.db() as c: c.execute('INSERT INTO invoices(id,customer_id,description,quantity,unit_cents,tax_bp) VALUES (?,?,?,?,?,?)',(id,customer['id'],description,quantity,int(price*100),int(tax*100)))
        return id
    def invoices(self,month=None,name=None,before=None):
        with self.db() as c:
            sql='SELECT invoices.*, customers.name FROM invoices JOIN customers ON customers.id=customer_id WHERE 1=1'; args=[]
            if month: sql+=' AND substr(invoices.created,1,7)=?'; args.append(month)
            if name: sql+=' AND customers.name=? COLLATE NOCASE'; args.append(name)
            if before: sql+=' AND invoices.created < ?'; args.append(before)
            return [dict(r) for r in c.execute(sql+' ORDER BY invoices.created,invoices.id',args)]

def totals(row):
    sub=row['quantity']*row['unit_cents']; tax=int((Decimal(sub)*row['tax_bp']/10000).quantize(Decimal('1'),rounding=ROUND_HALF_UP)); return sub,tax,sub+tax
