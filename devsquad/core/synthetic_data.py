# Copyright (c) 2026 Sanjaydeep Gowrishankar. All rights reserved.
# Licensed under the MIT License. See LICENSE in the project root.

"""Synthetic data factory: realistic, repeatable test data from your schema, plus hostile inputs.

Give it SQL `CREATE TABLE` statements or Pydantic / dataclass models and it writes seed data that
fits each column (names, emails, amounts, timestamps), with foreign keys pointing at rows that exist.
The same seed always gives the same data, so a test that fails can be rerun exactly.

The fuzz rows put classic attacks into every text column (SQL injection, oversized Unicode, null
bytes, script tags, path traversal), so you can check your code stores them as plain data.

Nothing here is real. Emails use example.com, the reserved test domain, and UAE identifiers
(Emirates IDs, IBANs, TRNs) are made up but pass their check digits, so validation code can be
tested without anyone's real data. Files go to .devsquad/synthetic/, never over your own files.
"""

import datetime as dt
import json
import pathlib
import random
import re
from typing import Any, Dict, List, Optional

from . import uae_data_guard as uae

FIRST = ["Aisha", "Omar", "Priya", "Arjun", "Fatima", "Yusuf", "Maria", "John", "Mei", "Rahul", "Layla", "Ahmed",
         "Sara", "Karthik", "Noor", "Daniel", "Ananya", "Hassan", "Elena", "Vikram"]
LAST = ["Al Mansoori", "Khan", "Nair", "Fernandes", "Haddad", "Iyer", "Smith", "Chen", "Al Hashimi", "Reddy",
        "Santos", "Mehta", "Rahman", "Kovacs", "Pillai"]
CITIES = ["Dubai", "Abu Dhabi", "Sharjah", "Ajman", "Ras Al Khaimah", "Fujairah", "Umm Al Quwain"]
BASE_TIME = dt.datetime(2026, 1, 1, tzinfo=dt.timezone.utc)
MAX_ROWS = 1000

SQL_TYPES = [
    (r"bool", "bool"), (r"serial|int", "int"), (r"decimal|numeric|real|float|double|money", "float"),
    (r"timestamp|datetime", "datetime"), (r"\bdate\b|^date", "date"), (r"time", "datetime"), (r"json", "json"),
    (r"uuid", "uuid"), (r"blob|bytea|binary", "bytes"),
]
PY_TYPES = {"int": "int", "float": "float", "Decimal": "float", "bool": "bool", "datetime": "datetime",
            "date": "date", "UUID": "uuid", "uuid": "uuid", "dict": "json", "list": "json", "bytes": "bytes"}
CONSTRAINT = re.compile(r"^(primary\s+key|foreign\s+key|unique|check|constraint|key|index)\b", re.IGNORECASE)


def _sql_type(raw: str) -> str:
    low = raw.lower()
    for pattern, name in SQL_TYPES:
        if re.search(pattern, low):
            return name
    return "str"


def _split_top(body: str) -> List[str]:
    parts, depth, cur = [], 0, []
    for ch in body:
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
        if ch == "," and depth == 0:
            parts.append("".join(cur)); cur = []
        else:
            cur.append(ch)
    parts.append("".join(cur))
    return [p.strip() for p in parts if p.strip()]


def _parse_sql(text: str) -> List[Dict[str, Any]]:
    tables = []
    for m in re.finditer(r"create\s+table\s+(?:if\s+not\s+exists\s+)?[`\"\[]?([\w.]+)[`\"\]]?\s*\(", text, re.IGNORECASE):
        depth, i = 1, m.end()
        while i < len(text) and depth:
            depth += {"(": 1, ")": -1}.get(text[i], 0)
            i += 1
        cols = []
        for part in _split_top(text[m.end():i - 1]):
            if CONSTRAINT.match(part):
                continue
            bits = part.split(None, 1)
            name = bits[0].strip('`"[]')
            rest = bits[1] if len(bits) > 1 else ""
            cols.append({"name": name, "type": _sql_type(rest.split()[0] if rest else ""),
                         "primary_key": bool(re.search(r"primary\s+key", rest, re.IGNORECASE)),
                         "not_null": bool(re.search(r"not\s+null", rest, re.IGNORECASE))})
        tables.append({"name": m.group(1).split(".")[-1], "columns": cols})
    return tables


def _parse_python(text: str) -> List[Dict[str, Any]]:
    tables = []
    for m in re.finditer(r"^class\s+(\w+)\s*(\([^)]*\))?\s*:\s*\n((?:[ \t]+.*\n?|\s*\n)+)", text, re.MULTILINE):
        bases = m.group(2) or ""
        before = text[max(0, m.start() - 40):m.start()]
        if "BaseModel" not in bases and "@dataclass" not in before and "SQLModel" not in bases:
            continue
        cols = []
        for line in m.group(3).splitlines():
            f = re.match(r"^\s+(\w+)\s*:\s*([^=#]+)", line)
            if not f or f.group(1).startswith("_") or f.group(1) == "model_config":
                continue
            raw = f.group(2).strip()
            inner = re.sub(r"^(Optional|List|Annotated)\[(.*)\]$", r"\2", raw).split(",")[0].strip()
            kind = PY_TYPES.get(inner.split(".")[-1], "json" if raw.startswith(("List", "list", "Dict", "dict")) else "str")
            cols.append({"name": f.group(1), "type": kind, "primary_key": f.group(1) == "id", "not_null": "Optional" not in raw})
        if cols:
            tables.append({"name": m.group(1).lower(), "columns": cols})
    return tables


def parse_schema(text: str) -> List[Dict[str, Any]]:
    """Tables and their columns from SQL CREATE TABLE statements, or Pydantic / dataclass models."""
    return _parse_sql(text or "") or _parse_python(text or "")


def _person(rng: random.Random) -> Dict[str, str]:
    return {"first": rng.choice(FIRST), "last": rng.choice(LAST)}


def _value(col: Dict[str, Any], i: int, rng: random.Random, person: Dict[str, str], rows: int) -> Any:
    name, kind = col["name"].lower(), col["type"]
    if col.get("primary_key") or name == "id":
        return i + 1
    if name.endswith("_id") and kind in ("int", "str") and name not in ("emirates_id", "national_id", "tax_id"):
        return rng.randint(1, max(rows, 1))
    if "emirates" in name or name in ("eid", "national_id"):
        return uae.make_emirates_id(rng.randint(1960, 2006), rng.randrange(10_000_000))
    if "iban" in name:
        return uae.make_iban(str(rng.choice([3, 26, 33, 35, 44, 46])), str(rng.randrange(10**16)))
    if name in ("trn", "tax_registration_number", "vat_number"):
        return f"100{rng.randrange(10**12):012d}"
    if "email" in name:
        return f"{person['first']}.{person['last'].replace(' ', '')}{i + 1}@example.com".lower()
    if name in ("first_name", "firstname", "given_name"):
        return person["first"]
    if name in ("last_name", "lastname", "surname", "family_name"):
        return person["last"]
    if name in ("name", "full_name", "fullname", "customer_name", "display_name"):
        return f"{person['first']} {person['last']}"
    if "phone" in name or "mobile" in name:
        return f"+971 5{rng.choice('024568')} 000 {rng.randrange(10000):04d}"
    if name in ("city", "emirate"):
        return rng.choice(CITIES)
    if name in ("country", "country_code"):
        return "AE" if "code" in name else "United Arab Emirates"
    if name == "currency":
        return "AED"
    if kind == "bool":
        return rng.random() < 0.5
    if kind == "int":
        return rng.randint(1, 100) if any(w in name for w in ("qty", "quantity", "count")) else rng.randint(0, 10_000)
    if kind == "float":
        return round(rng.uniform(10, 5000), 2)
    if kind in ("datetime", "date") or name.endswith(("_at", "_on", "date", "time")):
        t = BASE_TIME + dt.timedelta(seconds=rng.randrange(365 * 86400))
        return t.date().isoformat() if kind == "date" else t.isoformat().replace("+00:00", "Z")
    if kind == "uuid":
        return "%08x-%04x-4%03x-%04x-%012x" % (rng.getrandbits(32), rng.getrandbits(16), rng.getrandbits(12),
                                               0x8000 | rng.getrandbits(14), rng.getrandbits(48))
    if kind == "json":
        return {}
    if kind == "bytes":
        return None
    if "status" in name:
        return rng.choice(["active", "pending", "closed"])
    return f"{col['name']}_{i + 1}"


def generate(tables: List[Dict[str, Any]], rows: int = 10, seed: int = 42) -> Dict[str, List[Dict[str, Any]]]:
    """`rows` rows per table. The same tables, rows and seed always give the same data."""
    rows = max(1, min(int(rows), MAX_ROWS))
    out: Dict[str, List[Dict[str, Any]]] = {}
    for t in tables:
        rng = random.Random(f"{seed}:{t['name']}")
        out[t["name"]] = []
        for i in range(rows):
            person = _person(rng)
            out[t["name"]].append({c["name"]: _value(c, i, rng, person, rows) for c in t["columns"]})
    return out


def fuzz_cases() -> List[Dict[str, str]]:
    """Hostile strings every text field should store as plain data."""
    return [
        {"kind": "sql_injection", "value": "Robert'); DROP TABLE users; --"},
        {"kind": "sql_injection", "value": "' OR '1'='1' -- "},
        {"kind": "unicode_overflow", "value": "Ǆ" * 4097},
        {"kind": "unicode_overflow", "value": "‮evil‭ 𝕏🧪" * 64},
        {"kind": "null_byte", "value": "admin\x00.txt"},
        {"kind": "xss", "value": "<script>alert('x')</script>"},
        {"kind": "path_traversal", "value": "../../../../etc/passwd"},
        {"kind": "format_string", "value": "%s%s%s%n {0} ${jndi:ldap://x}"},
        {"kind": "empty", "value": ""},
        {"kind": "whitespace", "value": " \t\r\n "},
    ]


def fuzz_rows(table: Dict[str, Any], seed: int = 42) -> List[Dict[str, Any]]:
    """One row per fuzz case, with the hostile string in every text column and fitting values elsewhere."""
    base = generate([table], rows=1, seed=seed)[table["name"]][0]
    rows = []
    for n, case in enumerate(fuzz_cases()):
        row = dict(base)
        for c in table["columns"]:
            if c.get("primary_key") or c["name"].lower() == "id":
                row[c["name"]] = 900_001 + n
            elif c["type"] == "str":
                row[c["name"]] = case["value"]
        rows.append(row)
    return rows


def _sql_literal(v: Any) -> str:
    if v is None:
        return "NULL"
    if isinstance(v, bool):
        return "1" if v else "0"
    if isinstance(v, (int, float)):
        return repr(v)
    if isinstance(v, (dict, list)):
        v = json.dumps(v)
    s = str(v)
    if any(ord(ch) < 32 and ch not in "\t\r\n" for ch in s):
        return "CAST(X'" + s.encode("utf-8").hex() + "' AS TEXT)"   # bytes a plain quoted string can't carry
    return "'" + s.replace("'", "''") + "'"


def to_sql(tables: List[Dict[str, Any]], data: Dict[str, List[Dict[str, Any]]]) -> str:
    lines = ["-- Synthetic data from DevSquad. Every value is made up.", "BEGIN;"]
    for t in tables:
        cols = [c["name"] for c in t["columns"]]
        quoted = ", ".join('"' + c.replace('"', '""') + '"' for c in cols)
        for row in data.get(t["name"], []):
            values = ", ".join(_sql_literal(row.get(c)) for c in cols)
            lines.append(f'INSERT INTO "{t["name"]}" ({quoted}) VALUES ({values});')
    lines.append("COMMIT;")
    return "\n".join(lines) + "\n"


def write(root: pathlib.Path, schema: str, rows: int = 10, seed: int = 42, fuzz: bool = False) -> Dict[str, Any]:
    """Writes JSON and SQL seed files (and fuzz fixtures) to .devsquad/synthetic/."""
    tables = parse_schema(schema)
    if not tables:
        raise ValueError("No tables found. Paste SQL CREATE TABLE statements or Pydantic / dataclass models.")
    data = generate(tables, rows=rows, seed=seed)
    if fuzz:
        for t in tables:
            data[t["name"]] = data[t["name"]] + fuzz_rows(t, seed)
    out = pathlib.Path(root) / ".devsquad" / "synthetic"
    out.mkdir(parents=True, exist_ok=True)
    stem = f"seed-{seed}"
    files = [out / f"{stem}.json", out / f"{stem}.sql"]
    files[0].write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    files[1].write_text(to_sql(tables, data), encoding="utf-8")
    if fuzz:
        files.append(out / "fuzz-cases.json")
        files[2].write_text(json.dumps(fuzz_cases(), indent=2, ensure_ascii=False), encoding="utf-8")
    return {"tables": [t["name"] for t in tables], "rows": {k: len(v) for k, v in data.items()},
            "files": [f.relative_to(root).as_posix() for f in files]}
