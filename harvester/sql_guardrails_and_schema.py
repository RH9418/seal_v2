"""
SEAL v2 — UI-DB Validation (Step 4A / Agent 3A): harvester/sql_guardrails_and_schema.py
=======================================================================================
Strict Pydantic Contracts, Scoped Context Slicer (< 120 lines per grid),
4-Gate SQL Guardrails, and Zero-Row `EXPLAIN` Plan Inspector.

4 AUTOMATED GUARDRAIL GATES (RUN BEFORE HITL PROMPT):
  - Gate 1: `ReadOnlySQLFirewall` (Single-statement SELECT, zero DDL/DML, valid `sqlglot` AST).
  - Gate 2: `SchemaAndAliasGuardrail` (Walks `sqlglot` AST to verify every referenced table
            is in `FROM`/`JOIN` and every `table.column` exists in `information_schema.columns`).
  - Gate 3: `EXPLAIN` Compile & `ONLY_FULL_GROUP_BY` Probe (Executes `EXPLAIN <sql>` via
            `SafeReadOnlyDatabaseAdapter` with 2500ms timeout and `READ UNCOMMITTED` so the DB
            validates syntax, column bindings, and `GROUP BY` rules without scanning/locking data).
  - Gate 4: `ExplainRiskInspector` (Extracts estimated row counts and scan types from `EXPLAIN`
            for the HITL review card).
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Literal, Optional, Set

from pydantic import BaseModel, Field
import sqlglot
from sqlglot import exp

from harvester.safe_readonly_db_adapter import (
    ReadOnlySQLFirewall,
    SafeReadOnlyDatabaseAdapter,
)


# ==============================================================================
# 1. STRICT PYDANTIC SCHEMA CONTRACT FOR SYNTHESIZED / REPAIRED SQL
# ==============================================================================
class SynthesizedSQLContract(BaseModel):
    grid_name: str = Field(..., description="Unique grid identifier.")
    operation_name: str = Field(..., description="GraphQL operationName.")
    dialect: Literal["mysql", "postgres"] = Field(
        default="mysql", description="Target SQL dialect."
    )
    sql_query: str = Field(
        ..., description="Single-statement, strictly read-only SELECT query."
    )
    select_dimension_aliases: List[str] = Field(
        default_factory=list,
        description="Ordered dimension column aliases in the SELECT clause.",
    )
    select_measure_aliases: List[str] = Field(
        default_factory=list,
        description="Ordered measure aliases in the SELECT clause matching requested_measures.",
    )
    tables_used: List[str] = Field(
        default_factory=list,
        description="Physical tables referenced in FROM and JOIN clauses.",
    )
    repairs_applied: List[str] = Field(
        default_factory=list,
        description="Log of deterministic or LLM auto-correction fixes applied.",
    )


@dataclass
class ValidationGateReport:
    passed_all_gates: bool
    gate1_readonly_ast_ok: bool = False
    gate2_schema_columns_ok: bool = False
    gate3_explain_compile_ok: bool = False
    gate4_cost_assessment_ok: bool = False
    error_gate: str = ""
    error_message: str = ""
    invalid_tables: List[str] = field(default_factory=list)
    invalid_columns: List[str] = field(default_factory=list)
    unjoined_tables: List[str] = field(default_factory=list)
    missing_measure_aliases: List[str] = field(default_factory=list)
    explain_plan_rows: List[Dict[str, Any]] = field(default_factory=list)
    estimated_max_rows: int = 0
    has_full_table_scan_warning: bool = False


# ==============================================================================
# 2. SCOPED CONTEXT SLICER (NEVER SENDS > 120 LINES PER GRID)
# ==============================================================================
class ScopedGridContextBuilder:
    """
    Extracts a tiny, self-contained context slice for ONE grid at a time from:
      - `agent1_fact_and_dim_blueprints.json`
      - `agent2_measure_resolved_blueprints.json`
      - `payloads/*_request.json` (`sort.entries`, `first`, `after`)
      - `information_schema.columns` (ONLY for the 2-5 tables used by this grid)
    """

    @staticmethod
    def extract_sort_and_pagination(raw_req_payload: Any) -> Dict[str, Any]:
        sort_entries: List[Dict[str, str]] = []
        first_limit: Optional[int] = None
        after_offset: int = 0

        def _walk(node: Any) -> None:
            nonlocal first_limit, after_offset
            if isinstance(node, dict):
                if "first" in node and isinstance(node["first"], int):
                    first_limit = node["first"]
                if "after" in node and node["after"] is not None:
                    try:
                        after_offset = int(str(node["after"]).strip())
                    except Exception:
                        pass
                if "sort" in node and isinstance(node["sort"], dict):
                    entries = node["sort"].get("entries")
                    if isinstance(entries, list):
                        for e in entries:
                            if isinstance(e, dict):
                                col = str(e.get("columnName") or "").strip()
                                direction = str(e.get("direction") or "ASC").strip().upper()
                                if col:
                                    sort_entries.append(
                                        {
                                            "columnName": col,
                                            "direction": "DESC" if direction == "DESC" else "ASC",
                                        }
                                    )
                for k, v in node.items():
                    if k in ("query", "postData") and isinstance(v, str) and v.strip().startswith("{"):
                        try:
                            _walk(json.loads(v))
                            continue
                        except Exception:
                            pass
                    _walk(v)
            elif isinstance(node, list):
                for item in node:
                    _walk(item)

        _walk(raw_req_payload)
        return {
            "sort_entries": sort_entries,
            "first": first_limit,
            "after": after_offset,
        }

    @classmethod
    def build_scoped_slice(
        cls,
        agent1_bp: Dict[str, Any],
        agent2_bp: Dict[str, Any],
        harvester_dir: Path,
        full_schema_map: Dict[str, List[str]],
    ) -> Dict[str, Any]:
        req_rel = (
            agent1_bp.get("request_payload_file")
            or agent2_bp.get("request_payload_file")
            or ""
        )
        req_path = harvester_dir / req_rel
        if not req_path.exists():
            req_path = harvester_dir.parent / req_rel

        modifiers = {"sort_entries": [], "first": None, "after": 0}
        if req_path.exists():
            try:
                raw_req = json.loads(req_path.read_text(encoding="utf-8"))
                modifiers = cls.extract_sort_and_pagination(raw_req)
            except Exception:
                pass

        # Collect only the 2-5 tables relevant to this specific grid
        relevant_tables: Set[str] = set()
        base_ft = str(agent1_bp.get("base_fact_table") or "").lower()
        if base_ft:
            relevant_tables.add(base_ft)
        for t in agent1_bp.get("secondary_datatables") or []:
            relevant_tables.add(str(t).lower())
        for t in agent2_bp.get("required_fact_tables_for_measures") or []:
            relevant_tables.add(str(t).lower())
        for dj in agent1_bp.get("resolved_dimension_joins") or []:
            if dj.get("desc_table"):
                relevant_tables.add(str(dj["desc_table"]).lower())
            if dj.get("xref_table"):
                relevant_tables.add(str(dj["xref_table"]).lower())

        scoped_schema: Dict[str, List[str]] = {
            t: full_schema_map.get(t, [])
            for t in sorted(relevant_tables)
            if t in full_schema_map
        }

        # Derive consolidated SQL dimension clauses if Agent 1 saved raw `resolved_dimension_joins`
        dim_selects: List[str] = list(
            agent1_bp.get("consolidated_sql_select_dimensions") or []
        )
        dim_joins: List[str] = list(
            agent1_bp.get("consolidated_sql_join_clauses") or []
        )
        dim_wheres: List[str] = list(
            agent1_bp.get("consolidated_sql_where_clauses") or []
        )
        dim_group_bys: List[str] = list(
            agent1_bp.get("consolidated_sql_group_by_columns") or []
        )

        if not dim_joins and agent1_bp.get("resolved_dimension_joins"):
            seen_joins: Set[str] = set()
            for dj in agent1_bp.get("resolved_dimension_joins") or []:
                role = str(dj.get("role") or "")
                for jc in dj.get("sql_join_clauses") or []:
                    if jc not in seen_joins:
                        seen_joins.add(jc)
                        dim_joins.append(jc)
                if "LEVEL" in role:
                    for sc in dj.get("sql_select_columns") or []:
                        if sc not in dim_selects:
                            dim_selects.append(sc)
                        raw_col = sc.split(" AS ")[0].strip()
                        if raw_col not in dim_group_bys:
                            dim_group_bys.append(raw_col)
                if "FILTER" in role and dj.get("filter_values"):
                    target_col = (
                        f"{dj['desc_table']}.{dj['dim_id_column']}"
                        if dj.get("desc_table")
                        else f"{base_ft}.{dj['dim_id_column']}"
                    )
                    op = str(dj.get("filter_operator") or "IN").upper()
                    vals = dj.get("filter_values") or []
                    fmt_vals = [
                        str(v)
                        if isinstance(v, (int, float))
                        or re.fullmatch(r"-?\d+(\.\d+)?", str(v).strip())
                        else f"'{str(v)}'"
                        for v in vals
                    ]
                    if op == "BETWEEN" and len(fmt_vals) >= 2:
                        w_str = f"{target_col} BETWEEN {fmt_vals[0]} AND {fmt_vals[1]}"
                    elif op in ("NOT_IN", "NOT IN"):
                        w_str = f"{target_col} NOT IN ({', '.join(fmt_vals)})"
                    else:
                        w_str = f"{target_col} IN ({', '.join(fmt_vals)})"
                    if w_str not in dim_wheres:
                        dim_wheres.append(w_str)

        base_only_measures: List[str] = []
        aggregated_or_formula_measures: List[str] = []
        for rm in agent2_bp.get("resolved_measures") or []:
            m_name = str(rm.get("measure_aggregation_column_name") or "")
            m_type = str(rm.get("measure_aggregation_type") or "").upper()
            if m_type in ("BASE_ONLY", "DIRECT_TABLE_COLUMN"):
                base_only_measures.append(m_name)
            else:
                aggregated_or_formula_measures.append(m_name)

        return {
            "grid_name": agent1_bp.get("grid_name"),
            "operation_name": agent1_bp.get("operation_name"),
            "request_payload_file": req_rel,
            "base_fact_table": base_ft,
            "secondary_datatables": agent1_bp.get("secondary_datatables") or [],
            "required_fact_tables_for_measures": agent2_bp.get("required_fact_tables_for_measures") or [],
            "fact_table_id_columns": agent1_bp.get("fact_table_id_columns") or [],
            "dimension_levels": agent1_bp.get("dimension_levels") or [],
            "resolved_dimension_joins": agent1_bp.get("resolved_dimension_joins") or [],
            "consolidated_sql_select_dimensions": dim_selects,
            "consolidated_sql_join_clauses": dim_joins,
            "consolidated_sql_where_clauses": dim_wheres,
            "consolidated_sql_group_by_columns": dim_group_bys,
            "requested_measures": agent2_bp.get("requested_measures") or [],
            "consolidated_measure_sql_projections": agent2_bp.get("consolidated_measure_sql_projections") or [],
            "base_only_measures": base_only_measures,
            "aggregated_or_formula_measures": aggregated_or_formula_measures,
            "sort_entries": modifiers["sort_entries"],
            "first": modifiers["first"],
            "after": modifiers["after"],
            "scoped_table_schemas": scoped_schema,
        }


# ==============================================================================
# 3. 4-GATE SQL GUARDRAIL & `EXPLAIN` VERIFIER
# ==============================================================================
class SQLGuardrailAndExplainValidator:
    """
    Runs the 4 automated verification gates on any candidate SQL query before
    it can be presented to HITL.
    """

    def __init__(self, adapter: SafeReadOnlyDatabaseAdapter) -> None:
        self.adapter = adapter
        self.schema_map: Dict[str, List[str]] = self.adapter.fetch_all_schema_tables_and_columns()

    def validate_sql_through_all_gates(
        self,
        sql_query: str,
        scoped_slice: Dict[str, Any],
    ) -> ValidationGateReport:
        report = ValidationGateReport(passed_all_gates=False)

        # ------------------------------------------------------------------
        # GATE 1: ReadOnlySQLFirewall + `sqlglot` AST Parse
        # ------------------------------------------------------------------
        try:
            clean_sql = ReadOnlySQLFirewall.assert_strictly_readonly_select(
                sql_query, dialect=self.adapter.dialect, allow_explain=False
            )
            parsed_list = sqlglot.parse(clean_sql, read=self.adapter.dialect)
            if not parsed_list or parsed_list[0] is None:
                report.error_gate = "GATE1_AST_PARSE"
                report.error_message = "Empty AST returned by sqlglot."
                return report
            root_ast = parsed_list[0]
            report.gate1_readonly_ast_ok = True
        except Exception as exc:
            report.error_gate = "GATE1_READONLY_FIREWALL"
            report.error_message = str(exc)
            return report

        # ------------------------------------------------------------------
        # GATE 2: Schema Table/Column Existence & Unjoined Table Check
        # ------------------------------------------------------------------
        tables_in_from_or_join: Set[str] = set()
        alias_to_table: Dict[str, str] = {}

        for tbl_node in root_ast.find_all(exp.Table):
            t_name = str(tbl_node.name or "").strip().lower()
            if not t_name:
                continue
            tables_in_from_or_join.add(t_name)
            alias_to_table[t_name] = t_name
            if tbl_node.alias:
                alias_to_table[str(tbl_node.alias).strip().lower()] = t_name
            if t_name not in self.schema_map:
                report.invalid_tables.append(t_name)

        select_aliases: Set[str] = set()
        if isinstance(root_ast, exp.Select):
            for proj in root_ast.expressions:
                alias_name = proj.alias_or_name
                if alias_name:
                    select_aliases.add(alias_name.strip().lower())

        for col_node in root_ast.find_all(exp.Column):
            c_name = str(col_node.name or "").strip().lower()
            t_qualifier = str(col_node.table or "").strip().lower()
            if not c_name or c_name == "*":
                continue

            if t_qualifier:
                phys_tbl = alias_to_table.get(t_qualifier, t_qualifier)
                if phys_tbl not in self.schema_map:
                    if phys_tbl not in report.invalid_tables:
                        report.invalid_tables.append(phys_tbl)
                else:
                    if phys_tbl not in tables_in_from_or_join:
                        if phys_tbl not in report.unjoined_tables:
                            report.unjoined_tables.append(phys_tbl)
                    if c_name not in self.schema_map.get(phys_tbl, []):
                        bad_ref = f"{phys_tbl}.{c_name}"
                        if bad_ref not in report.invalid_columns:
                            report.invalid_columns.append(bad_ref)

        for req_m in scoped_slice.get("requested_measures") or []:
            if req_m.lower() not in select_aliases:
                report.missing_measure_aliases.append(req_m)

        if (
            report.invalid_tables
            or report.invalid_columns
            or report.unjoined_tables
            or report.missing_measure_aliases
        ):
            report.error_gate = "GATE2_SCHEMA_AND_ALIAS_CHECK"
            parts: List[str] = []
            if report.invalid_tables:
                parts.append(f"Unknown tables: {report.invalid_tables}")
            if report.unjoined_tables:
                parts.append(
                    f"Tables referenced in SELECT/WHERE but missing from FROM/JOIN: {report.unjoined_tables}"
                )
            if report.invalid_columns:
                parts.append(f"Columns not found in table schema: {report.invalid_columns}")
            if report.missing_measure_aliases:
                parts.append(f"Missing SELECT measure aliases: {report.missing_measure_aliases}")
            report.error_message = " | ".join(parts)
            return report

        report.gate2_schema_columns_ok = True

        # ------------------------------------------------------------------
        # GATE 3: Zero-Row `EXPLAIN` Compile & `ONLY_FULL_GROUP_BY` Check
        # ------------------------------------------------------------------
        explain_sql = f"EXPLAIN {clean_sql}"
        try:
            explain_rows = self.adapter.execute_safe_diagnostic_select(
                explain_sql, max_rows=50
            )
            report.explain_plan_rows = explain_rows
            report.gate3_explain_compile_ok = True
        except Exception as exc:
            report.error_gate = "GATE3_DB_EXPLAIN_COMPILE"
            report.error_message = f"Database EXPLAIN rejected query: {exc}"
            return report

        # ------------------------------------------------------------------
        # GATE 4: `EXPLAIN` Cost & Full-Scan Risk Inspection
        # ------------------------------------------------------------------
        max_rows_est = 0
        full_scan = False
        for r in report.explain_plan_rows:
            for k, v in r.items():
                k_low = str(k).lower()
                v_str = str(v or "")
                if k_low in ("rows", "est_rows") and re.fullmatch(r"\d+", v_str.strip()):
                    max_rows_est = max(max_rows_est, int(v_str.strip()))
                if k_low == "type" and v_str.strip().upper() == "ALL":
                    full_scan = True
                if "table scan" in v_str.lower() or "seq scan" in v_str.lower():
                    full_scan = True

        report.estimated_max_rows = max_rows_est
        report.has_full_table_scan_warning = full_scan
        report.gate4_cost_assessment_ok = True
        report.passed_all_gates = True
        return report
