"""
SEAL v2 — UI-DB Validation (Step 1): harvester/safe_readonly_db_adapter.py
==========================================================================
Production-Safe, Strictly Read-Only, Lock-Free Database Adapter & HITL Gate.
Supports both MySQL / SingleStore and PostgreSQL.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

from dotenv import load_dotenv
import sqlglot
from sqlglot import exp


class UnsafeSQLBlockedError(RuntimeError):
    """Raised whenever any SQL statement violates strict Read-Only / Lock-Free rules."""


class QueryCostTooHighError(RuntimeError):
    """Raised when an EXPLAIN plan or diagnostic query exceeds safety thresholds."""


class ReadOnlySQLFirewall:
    """
    Defense-in-Depth Layer 1: Lexical + AST Firewall.
    Guarantees that ONLY single-statement `SELECT` or `EXPLAIN` queries can ever pass.
    """

    FORBIDDEN_KEYWORDS_RE = re.compile(
        r"\b("
        r"INSERT|UPDATE|DELETE|DROP|ALTER|TRUNCATE|CREATE|REPLACE|MERGE|UPSERT|"
        r"GRANT|REVOKE|CALL|EXEC|EXECUTE|COPY|LOAD|LOCK|UNLOCK|"
        r"INTO\s+OUTFILE|INTO\s+DUMPFILE|FOR\s+UPDATE|FOR\s+SHARE|LOCK\s+IN\s+SHARE\s+MODE|"
        r"PG_SLEEP|SLEEP|BENCHMARK"
        r")\b",
        re.IGNORECASE,
    )

    BIND_PARAM_RE = re.compile(r"%\([a-zA-Z0-9_]+\)s|%s")

    FORBIDDEN_AST_EXPRESSIONS = tuple(
        cls
        for cls in (
            getattr(exp, "Insert", None),
            getattr(exp, "Update", None),
            getattr(exp, "Delete", None),
            getattr(exp, "Drop", None),
            getattr(exp, "Alter", None),
            getattr(exp, "Create", None),
            getattr(exp, "Command", None),
            getattr(exp, "Set", None),
            getattr(exp, "Lock", None),
            getattr(exp, "Commit", None),
            getattr(exp, "Rollback", None),
            getattr(exp, "Transaction", None),
            getattr(exp, "Grant", None),
            getattr(exp, "Merge", None),
        )
        if cls is not None
    )

    @classmethod
    def assert_strictly_readonly_select(
        cls,
        sql: str,
        dialect: str = "postgres",
        allow_explain: bool = True,
    ) -> str:
        if not sql or not str(sql).strip():
            raise UnsafeSQLBlockedError("Empty SQL query blocked.")

        cleaned = str(sql).strip()
        while cleaned.endswith(";"):
            cleaned = cleaned[:-1].strip()

        if ";" in cleaned:
            raise UnsafeSQLBlockedError(
                "Multi-statement SQL (`;`) is strictly forbidden for production safety."
            )

        m = cls.FORBIDDEN_KEYWORDS_RE.search(cleaned)
        if m:
            raise UnsafeSQLBlockedError(
                f"Forbidden SQL keyword `{m.group(1).upper()}` detected and blocked by ReadOnlySQLFirewall!"
            )

        first_tok = cleaned.split(None, 1)[0].upper() if cleaned.split(None, 1) else ""
        allowed_starters = {"SELECT", "WITH"} | ({"EXPLAIN"} if allow_explain else set())
        if first_tok not in allowed_starters:
            raise UnsafeSQLBlockedError(
                f"Query must start with SELECT/WITH (got `{first_tok}`). Blocked!"
            )

        if not first_tok.startswith("EXPLAIN"):
            sql_for_ast = cls.BIND_PARAM_RE.sub("'__bind_param__'", cleaned)
            try:
                statements = sqlglot.parse(sql_for_ast, read=dialect)
            except Exception as exc:
                raise UnsafeSQLBlockedError(
                    f"SQL failed AST safety parse ({dialect}): {exc}"
                ) from exc

            if len(statements) != 1 or statements[0] is None:
                raise UnsafeSQLBlockedError(
                    f"Expected exactly 1 AST statement, got {len(statements)}."
                )

            root_ast = statements[0]
            if not isinstance(root_ast, (exp.Select, exp.Union)):
                raise UnsafeSQLBlockedError(
                    f"Root AST node must be `exp.Select` (got `{type(root_ast).__name__}`)."
                )

            for node in root_ast.walk():
                if cls.FORBIDDEN_AST_EXPRESSIONS and isinstance(
                    node, cls.FORBIDDEN_AST_EXPRESSIONS
                ):
                    raise UnsafeSQLBlockedError(
                        f"Forbidden AST node `{type(node).__name__}` inside query!"
                    )

        return cleaned


@dataclass
class ExplainSafetyAssessment:
    dialect: str
    is_safe_for_hitl_review: bool
    has_unfiltered_full_table_scan: bool
    max_estimated_rows: int
    total_estimated_cost: float
    warnings: List[str] = field(default_factory=list)
    explain_rows: List[Dict[str, Any]] = field(default_factory=list)


class SafeReadOnlyDatabaseAdapter:
    """
    Production-Safe, Strictly Read-Only, Lock-Free Database Adapter.
    Supports PostgreSQL (`psycopg2`) and MySQL / SingleStore (`pymysql` / `mysql.connector`).
    """

    def __init__(
        self,
        env_path: Optional[Path] = None,
        diagnostic_timeout_ms: int = 2500,
        approved_query_timeout_ms: int = 12000,
        lock_timeout_ms: int = 500,
        ledger_path: Optional[Path] = None,
    ) -> None:
        if env_path and env_path.exists():
            load_dotenv(dotenv_path=env_path)
        else:
            load_dotenv()

        self.host = os.getenv("DB_HOST", "").strip()
        self.port = int(os.getenv("DB_PORT", "5432").strip() or "5432")
        self.user = os.getenv("DB_USER", "").strip()
        self.password = os.getenv("DB_PASSWORD", "").strip()
        self.database = os.getenv("DB_DATABASE", "").strip()
        self.schema = os.getenv("DB_SCHEMA", "").strip()

        explicit_dialect = os.getenv("DB_DIALECT", "").strip().lower()
        if explicit_dialect in ("mysql", "mariadb", "singlestore"):
            self.dialect = "mysql"
        elif explicit_dialect in ("postgres", "postgresql", "pg"):
            self.dialect = "postgres"
        elif self.port == 3306 or "mysql" in self.host.lower() or "singlestore" in self.host.lower():
            self.dialect = "mysql"
        else:
            self.dialect = "postgres"

        if self.dialect == "mysql":
            self.effective_schema = self.schema or self.database
        else:
            self.effective_schema = self.schema or "public"

        self.diagnostic_timeout_ms = diagnostic_timeout_ms
        self.approved_query_timeout_ms = approved_query_timeout_ms
        self.lock_timeout_ms = lock_timeout_ms

        self.ledger_path = ledger_path or Path("harvester_outputs/approved_safe_sql_ledger.json")
        self._schema_cache: Optional[Dict[str, List[str]]] = None

    def _quote_ident(self, ident: str) -> str:
        clean = re.sub(r"[^a-zA-Z0-9_]", "", str(ident or ""))
        if self.dialect == "mysql":
            return f"`{clean}`"
        return f'"{clean}"'

    def _qualify_table(self, table_name: str) -> str:
        t = self._quote_ident(table_name)
        if self.effective_schema:
            return f"{self._quote_ident(self.effective_schema)}.{t}"
        return t

    def _open_readonly_connection(self, timeout_ms: int) -> Any:
        if self.dialect == "postgres":
            return self._connect_postgres_readonly(timeout_ms)
        return self._connect_mysql_readonly(timeout_ms)

    def _connect_postgres_readonly(self, timeout_ms: int) -> Any:
        import psycopg2

        conn = psycopg2.connect(
            host=self.host,
            port=self.port,
            user=self.user,
            password=self.password,
            dbname=self.database,
            connect_timeout=5,
            options=(
                f"-c default_transaction_read_only=on "
                f"-c statement_timeout={int(timeout_ms)} "
                f"-c lock_timeout={int(self.lock_timeout_ms)} "
                f"-c idle_in_transaction_session_timeout=5000"
            ),
        )
        conn.set_session(readonly=True, autocommit=True)
        with conn.cursor() as cur:
            cur.execute("SET SESSION CHARACTERISTICS AS TRANSACTION READ ONLY;")
            cur.execute("SET default_transaction_read_only = ON;")
            cur.execute(f"SET statement_timeout = {int(timeout_ms)};")
            cur.execute(f"SET lock_timeout = {int(self.lock_timeout_ms)};")
            if self.effective_schema:
                cur.execute(f"SET search_path TO {self._quote_ident(self.effective_schema)}, public;")
        return conn

    def _connect_mysql_readonly(self, timeout_ms: int) -> Any:
        read_timeout_sec = max(2, int((timeout_ms / 1000.0) + 2))
        try:
            import pymysql

            conn = pymysql.connect(
                host=self.host,
                port=self.port,
                user=self.user,
                password=self.password,
                database=self.database,
                connect_timeout=5,
                read_timeout=read_timeout_sec,
                write_timeout=5,
                autocommit=True,
                cursorclass=pymysql.cursors.DictCursor,
            )
        except ImportError:
            import mysql.connector

            conn = mysql.connector.connect(
                host=self.host,
                port=self.port,
                user=self.user,
                password=self.password,
                database=self.database,
                connection_timeout=5,
                autocommit=True,
            )

        cur = conn.cursor()
        try:
            for pragma in (
                "SET SESSION TRANSACTION ISOLATION LEVEL READ UNCOMMITTED;",
                "SET SESSION TRANSACTION READ ONLY;",
                f"SET SESSION max_execution_time = {int(timeout_ms)};",
                f"SET SESSION innodb_lock_wait_timeout = {max(1, int(self.lock_timeout_ms / 1000))};",
            ):
                try:
                    cur.execute(pragma)
                except Exception:
                    pass
        finally:
            cur.close()
        return conn

    def execute_safe_diagnostic_select(
        self,
        sql: str,
        params: Optional[Sequence[Any]] = None,
        max_rows: int = 500,
    ) -> List[Dict[str, Any]]:
        safe_sql = ReadOnlySQLFirewall.assert_strictly_readonly_select(
            sql, dialect=self.dialect, allow_explain=True
        )
        conn = self._open_readonly_connection(timeout_ms=self.diagnostic_timeout_ms)
        try:
            cur = conn.cursor()
            try:
                cur.execute(safe_sql, params or ())
                raw_rows = cur.fetchmany(max_rows)
                if not raw_rows:
                    return []
                if isinstance(raw_rows[0], dict):
                    return [dict(r) for r in raw_rows]
                col_names = [desc[0] for desc in (cur.description or [])]
                return [dict(zip(col_names, row)) for row in raw_rows]
            finally:
                cur.close()
        finally:
            conn.close()

    def fetch_all_schema_tables_and_columns(
        self, force_refresh: bool = False
    ) -> Dict[str, List[str]]:
        if self._schema_cache is not None and not force_refresh:
            return self._schema_cache

        sql = """
            SELECT table_name, column_name
            FROM information_schema.columns
            WHERE LOWER(table_schema) = LOWER(%s)
            ORDER BY table_name, ordinal_position
        """
        rows = self.execute_safe_diagnostic_select(
            sql, params=(self.effective_schema,), max_rows=50000
        )
        schema_map: Dict[str, List[str]] = {}
        for r in rows:
            t_name = str(r.get("table_name") or r.get("TABLE_NAME") or "").strip().lower()
            c_name = str(r.get("column_name") or r.get("COLUMN_NAME") or "").strip().lower()
            if t_name and c_name:
                schema_map.setdefault(t_name, []).append(c_name)

        self._schema_cache = schema_map
        return schema_map

    def check_column_has_non_null_sample(
        self,
        table_name: str,
        column_name: str,
        sample_window: int = 500,
    ) -> bool:
        q_table = self._qualify_table(table_name)
        q_col = self._quote_ident(column_name)
        w = max(10, min(int(sample_window), 1000))
        sql = (
            f"SELECT 1 AS has_val "
            f"FROM (SELECT {q_col} FROM {q_table} LIMIT {w}) t_sub "
            f"WHERE t_sub.{q_col} IS NOT NULL "
            f"LIMIT 1"
        )
        try:
            rows = self.execute_safe_diagnostic_select(sql, max_rows=1)
            return len(rows) > 0
        except Exception:
            return False

    def test_bounded_join_keys(
        self,
        left_table: str,
        right_table: str,
        shared_key_columns: List[str],
        sample_window: int = 500,
    ) -> List[str]:
        if not shared_key_columns:
            return []

        l_tbl = self._qualify_table(left_table)
        r_tbl = self._qualify_table(right_table)
        w = max(50, min(int(sample_window), 1000))

        verified_keys: List[str] = []
        for k in shared_key_columns:
            qk = self._quote_ident(k)
            sql = (
                f"SELECT 1 AS join_ok "
                f"FROM (SELECT {qk} FROM {l_tbl} WHERE {qk} IS NOT NULL LIMIT {w}) l_sub "
                f"INNER JOIN (SELECT {qk} FROM {r_tbl} WHERE {qk} IS NOT NULL LIMIT {w}) r_sub "
                f"ON l_sub.{qk} = r_sub.{qk} "
                f"LIMIT 1"
            )
            try:
                res = self.execute_safe_diagnostic_select(sql, max_rows=1)
                if res:
                    verified_keys.append(k)
            except Exception:
                continue

        return verified_keys
