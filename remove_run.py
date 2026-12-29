"""Keeps only the first bank statement run. A backup of the database is made first. Run once:  python remove_run.py"""
import os, shutil, sqlite3, time
db = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "pramaan.db")
shutil.copy(db, f"{db}.backup-{int(time.time())}")
c = sqlite3.connect(db)
first = c.execute("select min(id) from runs").fetchone()[0]
for table, col in (("transactions", "run_id"), ("utr_register", "run_id"), ("runs", "id")):
    print(table, c.execute(f"delete from {table} where {col} != ?", (first,)).rowcount, "rows removed")
c.commit()
