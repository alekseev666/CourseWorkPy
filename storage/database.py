"""История запусков в PostgreSQL"""

import os
from contextlib import contextmanager

import psycopg
from psycopg.types.json import Json


class Database:
    """Хранит историю запусков в PostgreSQL"""
    def __init__(self, dbname=None):
        """Запоминает имя базы данных"""
        self.dbname = dbname or os.getenv("PGDATABASE", "nam")
        self.ready = False

    @contextmanager
    def connection(self):
        """Открывает соединение и при первом обращении создаёт таблицу"""
        with psycopg.connect(
            host=os.getenv("PGHOST", "127.0.0.1"), port=os.getenv("PGPORT", "55432"),
            dbname=self.dbname, user=os.getenv("PGUSER", "nam"),
            password=os.getenv("PGPASSWORD", "nam"), connect_timeout=3,
        ) as conn:
            conn.execute("SET LOCAL statement_timeout = '10s'")
            if not self.ready:
                # Два одновременно открытых окна могут впервые создать таблицы
                conn.execute("SELECT pg_advisory_xact_lock(58024, 1)")
                conn.execute("""
                    CREATE TABLE IF NOT EXISTS nam_runs (
                        id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
                        created_at timestamptz NOT NULL DEFAULT now(),
                        name text NOT NULL,
                        document json NOT NULL,
                        steps integer[] NOT NULL,
                        reason text NOT NULL CHECK (reason IN ('no_match', 'final_rule', 'limit'))
                    )
                """)
            yield conn
        self.ready = True

    def save_run(self, name, source, rules, result, steps, reason):
        """Сохраняет запуск и возвращает его номер"""
        document = Json({"source": source, "rules": rules, "result": result})
        with self.connection() as conn:
            return conn.execute("""
                INSERT INTO nam_runs (name, document, steps, reason)
                VALUES (%s, %s, %s, %s) RETURNING id
            """, (name, document, steps, reason)).fetchone()[0]

    def list_runs(self):
        """Читает список запусков от новых к старым"""
        with self.connection() as conn:
            return conn.execute("""
                SELECT id, created_at, name, cardinality(steps), reason
                FROM nam_runs ORDER BY id DESC
            """).fetchall()

    def load_run(self, run_id):
        """Загружает один запуск вместе с правилами и шагами"""
        with self.connection() as conn:
            return conn.execute("""
                SELECT name, document, steps, reason FROM nam_runs WHERE id = %s
            """, (run_id,)).fetchone()
