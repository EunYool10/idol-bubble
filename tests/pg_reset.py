"""TEST_DATABASE_URL 이 있으면 그 PostgreSQL DB를 비우고 시험에 쓴다 (시험 전용 DB만 넣을 것)."""
import os

URL = os.environ.get("TEST_DATABASE_URL")
if URL:
    import psycopg
    with psycopg.connect(URL, autocommit=True) as c:
        c.execute("DROP SCHEMA IF EXISTS public CASCADE")
        c.execute("CREATE SCHEMA public")
    os.environ["DATABASE_URL"] = URL
