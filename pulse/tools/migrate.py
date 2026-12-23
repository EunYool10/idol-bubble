"""SQLite(data.db) → PostgreSQL 옮기기

  python -m pulse.tools.migrate data.db postgresql://사용자:비밀번호@주소:5432/DB이름

1. 원래 SQLite 파일의 표 구조를 최신으로 맞춘다 (원본은 바꾸지 않도록 임시 복사본에서).
2. PostgreSQL 에 같은 표를 만들고, 모든 행을 id 그대로 옮긴다.
3. id 번호 이어 붙이기(sequence)를 맞추고, 표마다 행 수를 비교해 보여 준다.
옮길 PostgreSQL DB는 비어 있어야 한다.
"""
import os
import shutil
import sys
import tempfile


def migrate(sqlite_path, pg_url, verbose=True):
    from .. import db as dbmod
    from ..db import Database
    from ..schema import migrate as schema_migrate
    from .backup import export_data, import_data
    if not os.path.isfile(sqlite_path):
        raise SystemExit(f"SQLite 파일이 없습니다: {sqlite_path}")
    tmp = os.path.join(tempfile.mkdtemp(), "copy.db")
    shutil.copyfile(sqlite_path, tmp)
    src = Database(path=tmp)
    before = dbmod._Proxy._current
    dbmod.use(src)
    try:
        schema_migrate()                 # 예전 구조였다면 복사본에서 최신 구조로
        data = export_data(src)
    finally:
        src.close()
        dbmod.use(before)
    if pg_url.startswith("postgres://"):
        pg_url = "postgresql://" + pg_url[len("postgres://"):]
    dst = Database(url=pg_url)
    counts = import_data(data, dst)
    ok = True
    for table, n in counts.items():
        got = dst.val(f"SELECT COUNT(*) FROM {table}")
        ok &= got == n
        if verbose:
            print(f"  {table:16s} {n:6d} → {got:6d} {'같음' if got == n else '다름!'}")
    dst.close()
    if verbose:
        print("옮기기 끝" if ok else "행 수가 다른 표가 있습니다")
    return ok


if __name__ == "__main__":
    if len(sys.argv) != 3:
        print(__doc__)
        sys.exit(1)
    sys.exit(0 if migrate(sys.argv[1], sys.argv[2]) else 2)
