"""백업 · 복구 (SQLite / PostgreSQL 어느 쪽이든 같은 형식)

  내보내기:  python -m pulse.tools.backup export pulse-backup.json.gz
  들여오기:  python -m pulse.tools.backup import pulse-backup.json.gz   (비어 있는 DB에만)

DATABASE_URL 이 있으면 PostgreSQL, 없으면 DB_PATH(기본 data.db)를 쓴다.
파일 안의 사진·첨부(BLOB)는 base64 글자로 바꿔 담는다.
"""
import base64
import gzip
import json
import sys
import time

FORMAT = "pulse-backup/1"


def export_data(database=None):
    from ..db import db as default
    from ..schema import TABLE_ORDER
    d = database or default
    have = d.tables()
    out = {"format": FORMAT, "created_at": time.time(), "source": d.kind, "tables": {}}
    for table in TABLE_ORDER:
        if table not in have:
            continue
        rows = []
        for r in d.all(f"SELECT * FROM {table}"):
            row = {}
            for k, v in r.items():
                if isinstance(v, (bytes, bytearray, memoryview)):
                    v = {"$b64": base64.b64encode(bytes(v)).decode()}
                row[k] = v
            rows.append(row)
        out["tables"][table] = rows
    return out


def import_data(data, database=None, allow_nonempty=False):
    from ..schema import TABLE_ORDER, migrate
    if data.get("format") != FORMAT:
        raise SystemExit("백업 파일 형식이 다릅니다.")
    from .. import db as dbmod
    before = dbmod.current()
    d = database or before
    dbmod.use(d)
    try:
        return _import(data, d, allow_nonempty, migrate, TABLE_ORDER)
    finally:
        dbmod.use(before)


def _import(data, d, allow_nonempty, migrate, TABLE_ORDER):
    migrate()
    if not allow_nonempty:
        for table in ("users", "idols", "messages"):
            if d.val(f"SELECT COUNT(*) FROM {table}"):
                raise SystemExit(f"'{table}' 표가 비어 있지 않습니다. 빈 DB에만 들여올 수 있어요.")
    d.run("DELETE FROM users")
    d.run("DELETE FROM settings")
    counts = {}
    for table in TABLE_ORDER:
        rows = data["tables"].get(table)
        if not rows:
            continue
        cols_have = d.columns(table)
        for r in rows:
            cols = [c for c in r if c in cols_have]
            vals = []
            for c in cols:
                v = r[c]
                if isinstance(v, dict) and "$b64" in v:
                    v = base64.b64decode(v["$b64"])
                vals.append(v)
            d.execute(f"INSERT INTO {table}({','.join(cols)}) VALUES ({','.join('?' * len(cols))})", vals)
        d.reset_sequence(table)
        counts[table] = len(rows)
    d.commit()
    return counts


def main(argv):
    if len(argv) != 3 or argv[1] not in ("export", "import"):
        print(__doc__)
        return 1
    if argv[1] == "export":
        data = json.dumps(export_data(), ensure_ascii=False).encode()
        with open(argv[2], "wb") as f:
            f.write(gzip.compress(data, 6))
        print(f"내보냄: {argv[2]} ({len(data):,}바이트, 압축 전)")
    else:
        with open(argv[2], "rb") as f:
            raw = f.read()
        data = json.loads(gzip.decompress(raw) if raw[:2] == b"\x1f\x8b" else raw)
        counts = import_data(data)
        print("들여옴:", ", ".join(f"{k} {v}" for k, v in counts.items()))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
