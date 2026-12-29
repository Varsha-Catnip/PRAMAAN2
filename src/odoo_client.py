"""
PRAMAAN: small Odoo 19 client (JSON-2 API). Every script that talks to Odoo imports this.

    POST {ODOO_URL}/json/2/<model>/<method>
    headers: Authorization: bearer <API key>,  X-Odoo-Database: <db>
    body:    the method's keyword arguments as JSON

Settings come from the .env file in the project folder (the folder that contains src and data):
    ODOO_URL=http://localhost:8069
    ODOO_DB=pramaan
    ODOO_API_KEY=<your key>
    ODOO_COMPANY=Catnip Infotech Private Limited

Rules built in: reads (search_read, read, ...) are retried up to 3 times; writes (create, write, unlink,
action_post, ...) are NEVER retried automatically, because a retry could create a double record.
"""
import os
import time

import requests
from dotenv import load_dotenv

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
load_dotenv(os.path.join(ROOT, ".env"))

READ_METHODS = {"search_read", "read", "search", "search_count", "fields_get", "name_search", "read_group", "search_fetch"}


class OdooError(Exception):
    pass


class Odoo:
    def __init__(self, url=None, db=None, api_key=None, company_name=None):
        self.url = (url or os.getenv("ODOO_URL", "")).rstrip("/")
        self.db = db or os.getenv("ODOO_DB", "")
        self.key = api_key or os.getenv("ODOO_API_KEY", "")
        self.company_name = company_name or os.getenv("ODOO_COMPANY", "")
        missing = [n for n, v in (("ODOO_URL", self.url), ("ODOO_DB", self.db), ("ODOO_API_KEY", self.key)) if not v]
        if missing:
            raise OdooError("These settings are empty in .env: " + ", ".join(missing) +
                            f"\n(.env is read from {os.path.join(ROOT, '.env')})")
        self.session = requests.Session()
        self.session.headers.update({
            "Authorization": f"bearer {self.key}",
            "X-Odoo-Database": self.db,
            "Content-Type": "application/json; charset=utf-8",
        })
        self.company_id = None  # set by use_company()

    # ------------------------------------------------------------ low level
    def call(self, model, method, **kwargs):
        if self.company_id and "context" not in kwargs:
            kwargs["context"] = {"allowed_company_ids": [self.company_id]}
        elif self.company_id:
            kwargs["context"] = {**kwargs["context"], "allowed_company_ids": [self.company_id]}
        tries = 3 if method in READ_METHODS else 1
        last = None
        for attempt in range(tries):
            try:
                r = self.session.post(f"{self.url}/json/2/{model}/{method}", json=kwargs, timeout=120)
            except requests.RequestException as e:
                last = OdooError(f"Cannot reach Odoo at {self.url}: {e}")
                if attempt + 1 < tries:
                    time.sleep(1.5)
                    continue
                raise last
            if r.status_code == 200:
                return r.json()
            msg = self._explain(r)
            if r.status_code >= 500 and attempt + 1 < tries:
                last = OdooError(msg)
                time.sleep(1.5)
                continue
            raise OdooError(msg)
        raise last

    @staticmethod
    def _explain(r):
        try:
            body = r.json()
            detail = body.get("message") or body.get("name") or str(body)
        except ValueError:
            detail = r.text[:300]
        hint = {
            401: "The API key was rejected. Check ODOO_API_KEY in .env (create a new key in Odoo: your avatar > My Profile > Account Security > New API Key).",
            403: "Access denied for this user/model.",
            404: "Not found. Check ODOO_URL and ODOO_DB (the database name must be exactly the one shown in Odoo's database manager).",
        }.get(r.status_code, "")
        return f"Odoo answered HTTP {r.status_code}. {hint}\n{detail}".strip()

    # ------------------------------------------------------------ helpers
    def search_read(self, model, domain=None, fields=None, limit=None, order=None):
        kw = {"domain": domain or []}
        if fields:
            kw["fields"] = fields
        if limit:
            kw["limit"] = limit
        if order:
            kw["order"] = order
        return self.call(model, "search_read", **kw)

    def search_count(self, model, domain=None):
        return self.call(model, "search_count", domain=domain or [])

    def create(self, model, vals):
        """Create ONE record and return its id. Never retried."""
        res = self.call(model, "create", vals_list=[vals])
        return res[0] if isinstance(res, list) else res

    def use_company(self):
        """Find the company named in ODOO_COMPANY and use it for every later call."""
        rows = self.search_read("res.company", [], ["name"])
        names = [r["name"] for r in rows]
        wanted = self.company_name.strip().lower()
        hit = [r for r in rows if r["name"].strip().lower() == wanted] or \
              [r for r in rows if wanted and wanted in r["name"].lower()]
        if not hit:
            raise OdooError(f"Company '{self.company_name}' not found. Companies in this database: {names}")
        self.company_id = hit[0]["id"]
        return hit[0]
