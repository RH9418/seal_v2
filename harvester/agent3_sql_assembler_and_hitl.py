"""
SEAL v2 — UI-DB Validation (Step 4B / Agent 3B): harvester/agent3_sql_assembler_and_hitl.py
===========================================================================================
Deterministic SQL Assembler + Auto-Correction Loop (Max 3 Retries) + HITL Execution Gate.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import time
from dataclasses import asdict
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from harvester.safe_readonly_db_adapter import SafeReadOnlyDatabaseAdapter
from harvester.sql_guardrails_and_schema import (
    ScopedGridContextBuilder,
    SQLGuardrailAndExplainValidator,
    SynthesizedSQLContract,
    ValidationGateReport,
)


class DeterministicSQLAssembler:
    """
    Assembles a complete, dialect-accurate `SELECT` query from a single grid's
    Scoped Context Slice, and repairs specific Gate 2 / Gate 3 errors automatically.
    """

    def __init__(self, dialect: str, schema_map: Dict[str, List[str]]) -> None:
        self.dialect = dialect
        self.schema_map = schema_map

    def _build_multi_fact_left_joins(
        self,
        base_fact_table: str,
        required_fact_tables: List[str],
        existing_join_clauses: List[str],
    ) -> List[str]:
        extra_joins: List[str] = []
        already_joined_tables = {base_fact_table}
        for jc in existing_join_clauses:
            m = re.search(r"\bJOIN\s+([a-zA-Z0-9_]+)\b", jc, re.IGNORECASE)
            if m:
                already_joined_tables.add(m.group(1).lower())

        for req_tbl in required_fact_tables:
            t_low = req_tbl.strip().lower()
            if not t_low or t_low in already_joined_tables:
                continue
            sec_cols = set(self.schema_map.get(t_low, []))
            shared_ids = [
                c
                for c in self.schema_map.get(base_fact_table, [])
                if c in sec_cols
                and c.endswith("_id")
                and not c.endswith("_external_id")
                and c not in ("user_id", "active_user_id", "version_id", "vendor_id", "segment_id")
            ]
            if not shared_ids:
                shared_ids = [
                    c
                    for c in self.schema_map.get(base_fact_table, [])
                    if c in sec_cols and c.endswith("_id")
                ][:3]

            if shared_ids:
                on_cond = " AND ".join(
                    f"{base_fact_table}.{k} = {t_low}.{k}" for k in shared_ids
                )
                extra_joins.append(f"LEFT JOIN {t_low} ON {on_cond}")
                already_joined_tables.add(t_low)

        return extra_joins

    def _adapt_measure_projections_for_grouping(
        self,
        scoped_slice: Dict[str, Any],
        force_wrap_base_only: bool = True,
    ) -> Tuple[List[str], List[str], List[str]]:
        raw_projections: List[str] = list(
            scoped_slice.get("consolidated_measure_sql_projections") or []
        )
        base_only_set = {
            m.lower() for m in (scoped_slice.get("base_only_measures") or [])
        }
        agg_measures = scoped_slice.get("aggregated_or_formula_measures") or []
        group_by_cols: List[str] = list(
            scoped_slice.get("consolidated_sql_group_by_columns") or []
        )
        repairs: List[str] = []

        is_detail_row_query = (
            len(base_only_set) > len(agg_measures) and len(base_only_set) >= 5
        )

        adapted_projections: List[str] = []
        for proj in raw_projections:
            if " AS " not in proj:
                adapted_projections.append(proj)
                continue
            expr_part, alias_part = proj.rsplit(" AS ", 1)
            expr_clean = expr_part.strip()
            alias_clean = alias_part.strip()

            if alias_clean.lower() in base_only_set:
                if is_detail_row_query:
                    adapted_projections.append(f"{expr_clean} AS {alias_clean}")
                    if expr_clean not in group_by_cols and len(agg_measures) > 0:
                        group_by_cols.append(expr_clean)
                elif force_wrap_base_only and (
                    len(group_by_cols) > 0 or len(agg_measures) > 0
                ):
                    if not re.match(
                        r"^(ANY_VALUE|MAX|MIN|SUM|AVG|COUNT)\s*\(",
                        expr_clean,
                        re.IGNORECASE,
                    ):
                        wrapper_fn = "ANY_VALUE" if self.dialect == "mysql" else "MAX"
                        adapted_projections.append(
                            f"{wrapper_fn}({expr_clean}) AS {alias_clean}"
                        )
                        repairs.append(
                            f"Wrapped BASE_ONLY measure `{alias_clean}` in `{wrapper_fn}({expr_clean})` for GROUP BY compatibility."
                        )
                    else:
                        adapted_projections.append(proj)
                else:
                    adapted_projections.append(proj)
            else:
                adapted_projections.append(proj)

        if is_detail_row_query and len(agg_measures) > 0:
            repairs.append(
                f"Added {len(base_only_set)} BASE_ONLY detail columns to GROUP BY for detail-grain query."
            )

        return adapted_projections, group_by_cols, repairs

    def _build_order_by_clause(
        self,
        scoped_slice: Dict[str, Any],
        select_dim_projections: List[str],
        select_measure_aliases: List[str],
    ) -> List[str]:
        sort_entries = scoped_slice.get("sort_entries") or []
        order_by_items: List[str] = []
        measure_alias_set = {m.lower(): m for m in select_measure_aliases}

        for entry in sort_entries:
            col_want = str(entry.get("columnName") or "").strip()
            direction = str(entry.get("direction") or "ASC").strip().upper()
            if not col_want:
                continue
            col_low = col_want.lower()

            if col_low in measure_alias_set:
                order_by_items.append(f"{measure_alias_set[col_low]} {direction}")
                continue

            matched_dim_col: Optional[str] = None
            for dj in scoped_slice.get("resolved_dimension_joins") or []:
                if str(dj.get("dimension_entity") or "").lower() == col_low:
                    desc_tbl = dj.get("desc_table")
                    dim_id = dj.get("dim_id_column")
                    disp_cols = dj.get("display_columns") or []
                    if desc_tbl and disp_cols:
                        name_col = next(
                            (c for c in disp_cols if "name" in c.lower()),
                            disp_cols[0],
                        )
                        matched_dim_col = f"{desc_tbl}.{name_col}"
                    elif desc_tbl and dim_id:
                        matched_dim_col = f"{desc_tbl}.{dim_id}"
                    break

            if matched_dim_col:
                order_by_items.append(f"{matched_dim_col} {direction}")

        if not order_by_items and select_dim_projections:
            first_dim_expr = select_dim_projections[0].split(" AS ")[0].strip()
            order_by_items.append(f"{first_dim_expr} ASC")

        return order_by_items

    def assemble_initial_sql(
        self, scoped_slice: Dict[str, Any]
    ) -> SynthesizedSQLContract:
        base_fact = str(scoped_slice.get("base_fact_table") or "")
        dim_selects = list(
            scoped_slice.get("consolidated_sql_select_dimensions") or []
        )

        measure_projs, group_by_cols, repairs = (
            self._adapt_measure_projections_for_grouping(
                scoped_slice, force_wrap_base_only=True
            )
        )

        dim_joins = list(scoped_slice.get("consolidated_sql_join_clauses") or [])
        multi_fact_joins = self._build_multi_fact_left_joins(
            base_fact_table=base_fact,
            required_fact_tables=scoped_slice.get(
                "required_fact_tables_for_measures"
            )
            or [],
            existing_join_clauses=dim_joins,
        )
        if multi_fact_joins:
            repairs.append(f"Added multi-fact LEFT JOIN(s): {multi_fact_joins}")

        all_joins = dim_joins + multi_fact_joins
        where_clauses = list(
            scoped_slice.get("consolidated_sql_where_clauses") or []
        )

        dim_aliases: List[str] = []
        for ds in dim_selects:
            if " AS " in ds:
                dim_aliases.append(ds.rsplit(" AS ", 1)[1].strip())
            elif "." in ds:
                dim_aliases.append(ds.split(".", 1)[1].strip())
            else:
                dim_aliases.append(ds.strip())

        measure_aliases: List[str] = []
        for mp in measure_projs:
            if " AS " in mp:
                measure_aliases.append(mp.rsplit(" AS ", 1)[1].strip())

        all_selects = dim_selects + measure_projs
        select_block = (
            ",\n    ".join(all_selects) if all_selects else "1 AS dummy_col"
        )

        sql_lines = [
            "SELECT",
            f"    {select_block}",
            f"FROM {base_fact}",
        ]

        for jc in all_joins:
            sql_lines.append(jc)

        if where_clauses:
            sql_lines.append("WHERE " + "\n  AND ".join(where_clauses))

        if group_by_cols:
            sql_lines.append("GROUP BY\n    " + ",\n    ".join(group_by_cols))

        order_by_items = self._build_order_by_clause(
            scoped_slice, dim_selects, measure_aliases
        )
        if order_by_items:
            sql_lines.append("ORDER BY " + ", ".join(order_by_items))

        first_limit = scoped_slice.get("first")
        after_offset = int(scoped_slice.get("after") or 0)
        if isinstance(first_limit, int) and first_limit > 0:
            if after_offset > 0:
                sql_lines.append(f"LIMIT {first_limit} OFFSET {after_offset}")
            else:
                sql_lines.append(f"LIMIT {first_limit}")

        final_sql = "\n".join(sql_lines)

        tables_used = [base_fact]
        for jc in all_joins:
            m = re.search(r"\bJOIN\s+([a-zA-Z0-9_]+)\b", jc, re.IGNORECASE)
            if m and m.group(1).lower() not in tables_used:
                tables_used.append(m.group(1).lower())

        return SynthesizedSQLContract(
            grid_name=str(scoped_slice.get("grid_name") or ""),
            operation_name=str(scoped_slice.get("operation_name") or ""),
            dialect="mysql" if self.dialect == "mysql" else "postgres",
            sql_query=final_sql,
            select_dimension_aliases=dim_aliases,
            select_measure_aliases=measure_aliases,
            tables_used=tables_used,
            repairs_applied=repairs,
        )

    def apply_targeted_auto_repair(
        self,
        contract: SynthesizedSQLContract,
        gate_report: ValidationGateReport,
        scoped_slice: Dict[str, Any],
        attempt_num: int,
    ) -> SynthesizedSQLContract:
        sql = contract.sql_query
        base_fact = str(scoped_slice.get("base_fact_table") or "")

        if gate_report.unjoined_tables:
            extra_joins = self._build_multi_fact_left_joins(
                base_fact_table=base_fact,
                required_fact_tables=gate_report.unjoined_tables,
                existing_join_clauses=[],
            )
            for ej in extra_joins:
                if ej not in sql:
                    sql = sql.replace(
                        f"FROM {base_fact}",
                        f"FROM {base_fact}\n{ej}",
                        1,
                    )
                    contract.repairs_applied.append(
                        f"[Retry {attempt_num}] Injected missing LEFT JOIN: `{ej}`"
                    )

        err_low = gate_report.error_message.lower()
        if (
            "group by" in err_low
            or "nonaggregated" in err_low
            or "not functionally dependent" in err_low
        ):
            m_col = re.search(
                r"'([a-zA-Z0-9_]+\.[a-zA-Z0-9_]+)'", gate_report.error_message
            )
            if m_col:
                offending_col = m_col.group(1).split(".")[-1]
                fn_wrap = "ANY_VALUE" if self.dialect == "mysql" else "MAX"
                pattern = re.compile(
                    rf"(?<!ANY_VALUE\()(?<!MAX\()(?<!MIN\()(?<!SUM\()(?<!COUNT\()\b({re.escape(base_fact)}\.{re.escape(offending_col)})\b",
                    re.IGNORECASE,
                )
                sql = pattern.sub(rf"{fn_wrap}(\1)", sql)
                contract.repairs_applied.append(
                    f"[Retry {attempt_num}] Wrapped offending non-grouped column `{offending_col}` in `{fn_wrap}(...)`."
                )
            elif "ORDER BY" in sql:
                sql = re.sub(r"\nORDER BY\s+[^\n]+", "", sql)
                contract.repairs_applied.append(
                    f"[Retry {attempt_num}] Removed ORDER BY on ungrouped column to satisfy GROUP BY."
                )

        if "unknown column" in err_low and "order clause" in err_low:
            sql = re.sub(r"\nORDER BY\s+[^\n]+", "", sql)
            contract.repairs_applied.append(
                f"[Retry {attempt_num}] Removed invalid ORDER BY clause rejected by EXPLAIN."
            )

        contract.sql_query = sql
        return contract


class GraphQLToDBParityComparator:
    """
    Compares the executed Read-Only DB rows against the saved GraphQL response
    (`*_response.json`) to verify Glass-to-Wire-to-DB data parity.
    """

    @staticmethod
    def extract_graphql_response_rows(
        resp_payload: Any,
        requested_measures: List[str],
    ) -> Tuple[int, List[Dict[str, Any]]]:
        edges_found: List[Dict[str, Any]] = []
        total_rows_reported = 0

        def _walk(node: Any) -> None:
            nonlocal total_rows_reported
            if isinstance(node, dict):
                if isinstance(node.get("totalRows"), int):
                    total_rows_reported = max(total_rows_reported, node["totalRows"])
                if isinstance(node.get("edges"), list) and not edges_found:
                    for edge in node["edges"]:
                        if isinstance(edge, dict) and isinstance(edge.get("node"), dict):
                            edges_found.append(edge["node"])
                for v in node.values():
                    _walk(v)
            elif isinstance(node, list):
                for item in node:
                    _walk(item)

        _walk(resp_payload)

        parsed_rows: List[Dict[str, Any]] = []
        for n in edges_found:
            row_dict: Dict[str, Any] = {}
            dim_members = n.get("dimensionMembers") or []
            if isinstance(dim_members, list):
                for dm in dim_members:
                    if isinstance(dm, dict):
                        d_col = str(dm.get("dimensionLevelColumnName") or "dim")
                        row_dict[f"{d_col}_uniqueID"] = dm.get("uniqueID")
                        row_dict[f"{d_col}_name"] = dm.get("name")
            m_vals = n.get("measureValues") or []
            if isinstance(m_vals, list):
                for idx, m_name in enumerate(requested_measures):
                    if idx < len(m_vals):
                        row_dict[m_name] = m_vals[idx]
            parsed_rows.append(row_dict)

        return (total_rows_reported or len(parsed_rows)), parsed_rows

    @classmethod
    def compare_db_rows_with_graphql(
        cls,
        db_rows: List[Dict[str, Any]],
        resp_path: Path,
        requested_measures: List[str],
    ) -> Dict[str, Any]:
        if not resp_path.exists():
            return {
                "response_file_found": False,
                "db_row_count": len(db_rows),
                "graphql_edge_count": 0,
                "status": "NO_RESPONSE_FILE",
            }

        raw_resp = json.loads(resp_path.read_text(encoding="utf-8"))
        total_gql_rows, gql_rows = cls.extract_graphql_response_rows(
            raw_resp, requested_measures
        )

        if not db_rows and not gql_rows:
            return {
                "response_file_found": True,
                "db_row_count": 0,
                "graphql_edge_count": 0,
                "graphql_total_rows": total_gql_rows,
                "matched_measures_on_first_row": 0,
                "total_measures_checked": 0,
                "status": "BOTH_EMPTY_MATCH",
            }

        matched_cols = 0
        checked_cols = 0
        sample_diffs: List[Dict[str, Any]] = []

        if db_rows and gql_rows:
            db_r0 = {str(k).lower(): v for k, v in db_rows[0].items()}
            gql_r0 = {str(k).lower(): v for k, v in gql_rows[0].items()}

            for m in requested_measures:
                m_low = m.lower()
                if m_low not in db_r0 or m_low not in gql_r0:
                    continue
                checked_cols += 1
                v_db = db_r0[m_low]
                v_gql = gql_r0[m_low]

                if v_db is None and (
                    v_gql is None
                    or str(v_gql).strip().upper() in ("", "NULL", "NONE", "NAN")
                ):
                    matched_cols += 1
                    continue

                try:
                    f_db = float(v_db)
                    f_gql = float(v_gql)
                    denom = max(abs(f_gql), 1e-6)
                    if abs(f_db - f_gql) <= 0.02 or (abs(f_db - f_gql) / denom) <= 0.015:
                        matched_cols += 1
                    else:
                        sample_diffs.append(
                            {"measure": m, "db": f_db, "graphql": f_gql}
                        )
                except Exception:
                    if str(v_db).strip() == str(v_gql).strip():
                        matched_cols += 1
                    else:
                        sample_diffs.append(
                            {"measure": m, "db": v_db, "graphql": v_gql}
                        )

        return {
            "response_file_found": True,
            "db_row_count": len(db_rows),
            "graphql_edge_count": len(gql_rows),
            "graphql_total_rows": total_gql_rows,
            "matched_measures_on_first_row": matched_cols,
            "total_measures_checked": checked_cols,
            "sample_mismatches": sample_diffs[:5],
            "status": (
                "PARITY_VERIFIED"
                if checked_cols > 0 and matched_cols == checked_cols
                else "PARTIAL_OR_SORT_OFFSET_DIFF"
            ),
        }


def run_agent3_pipeline(
    harvester_dir: Path,
    auto_approve_explain_only: bool = False,
    grid_filter: str = "",
) -> List[Dict[str, Any]]:
    bp1_path = harvester_dir / "agent1_fact_and_dim_blueprints.json"
    bp2_path = harvester_dir / "agent2_measure_resolved_blueprints.json"

    if not bp1_path.exists() or not bp2_path.exists():
        raise FileNotFoundError(
            f"Missing blueprint files in `{harvester_dir}`. Run Agent 1 and Agent 2 first!"
        )

    bp1_list = json.loads(bp1_path.read_text(encoding="utf-8")).get("blueprints") or []
    bp2_list = (
        json.loads(bp2_path.read_text(encoding="utf-8")).get("measure_blueprints") or []
    )
    bp2_by_grid = {str(b.get("grid_name")): b for b in bp2_list}

    adapter = SafeReadOnlyDatabaseAdapter()
    schema_map = adapter.fetch_all_schema_tables_and_columns()
    assembler = DeterministicSQLAssembler(
        dialect=adapter.dialect, schema_map=schema_map
    )
    validator = SQLGuardrailAndExplainValidator(adapter=adapter)

    sql_out_dir = harvester_dir / "synthesized_sql"
    sql_out_dir.mkdir(parents=True, exist_ok=True)

    print("\n" + "═" * 100)
    print(
        "🛡️  SEAL v2 — AGENT 3: SCOPED SQL SYNTHESIS, 4-GATE GUARDRAILS, & HITL EXECUTION GATE"
    )
    print("═" * 100)
    print(
        f"• Connected Read-Only to {adapter.dialect.upper()} (`{adapter.effective_schema}`) | "
        f"SQL Output Dir: `{sql_out_dir}`"
    )

    results_ledger: List[Dict[str, Any]] = []

    for idx, b1 in enumerate(bp1_list, start=1):
        g_name = str(b1.get("grid_name") or "")
        if grid_filter and grid_filter.lower() not in g_name.lower():
            continue

        b2 = bp2_by_grid.get(g_name)
        if not b2:
            continue

        scoped_slice = ScopedGridContextBuilder.build_scoped_slice(
            agent1_bp=b1,
            agent2_bp=b2,
            harvester_dir=harvester_dir,
            full_schema_map=schema_map,
        )

        contract = assembler.assemble_initial_sql(scoped_slice)
        gate_report: Optional[ValidationGateReport] = None

        max_attempts = 3
        for attempt in range(1, max_attempts + 1):
            gate_report = validator.validate_sql_through_all_gates(
                sql_query=contract.sql_query,
                scoped_slice=scoped_slice,
            )
            if gate_report.passed_all_gates:
                break
            contract = assembler.apply_targeted_auto_repair(
                contract=contract,
                gate_report=gate_report,
                scoped_slice=scoped_slice,
                attempt_num=attempt,
            )

        sql_file_path = sql_out_dir / f"{g_name}.sql"
        sql_file_path.write_text(contract.sql_query + ";\n", encoding="utf-8")

        print("\n" + "━" * 100)
        print(
            f"[{idx}/{len(bp1_list)}] 🔎 GRID: `{g_name}` | OP: `{contract.operation_name}`"
        )
        print(
            f"   • Tables Used       : {contract.tables_used} | Saved SQL: `{sql_file_path}`"
        )
        if contract.repairs_applied:
            print(f"   • Auto-Repairs      : {contract.repairs_applied}")

        if gate_report and gate_report.passed_all_gates:
            print(
                f"   • 4-Gate Guardrails : ✅ PASSED (Gate1=AST_OK, Gate2=SCHEMA_OK, Gate3=EXPLAIN_OK, "
                f"EstMaxRows={gate_report.estimated_max_rows}, FullScanWarn={gate_report.has_full_table_scan_warning})"
            )
        else:
            err_g = gate_report.error_gate if gate_report else "UNKNOWN"
            err_m = gate_report.error_message if gate_report else "Unknown error"
            print(f"   • 4-Gate Guardrails : ❌ FAILED at `{err_g}` -> {err_m}")

        print("   • Synthesized SQL   :")
        for line in contract.sql_query.splitlines():
            print(f"       {line}")

        if gate_report and gate_report.explain_plan_rows:
            print("   • EXPLAIN Summary   :")
            for er in gate_report.explain_plan_rows[:6]:
                print(f"       {dict(er)}")

        user_decision = "APPROVED_EXPLAIN_ONLY"
        parity_summary: Optional[Dict[str, Any]] = None
        exec_time_ms: Optional[float] = None

        if not auto_approve_explain_only:
            while True:
                prompt_msg = (
                    "\n👉 [HITL GATE] Choose action for this query — "
                    "[r] Run on DB & Check Parity | [s] Scrap/Skip | [e] Reload edited .sql file | [a] Approve without running | [q] Quit: "
                )
                choice = input(prompt_msg).strip().lower()

                if choice == "e":
                    contract.sql_query = (
                        sql_file_path.read_text(encoding="utf-8").strip().rstrip(";")
                    )
                    gate_report = validator.validate_sql_through_all_gates(
                        contract.sql_query, scoped_slice
                    )
                    print(
                        f"   🔄 Re-validated `{sql_file_path.name}`: Passed={gate_report.passed_all_gates} "
                        f"({gate_report.error_message or 'All 4 Gates OK'})"
                    )
                    continue

                if choice == "s":
                    user_decision = "SCRAPPED_BY_HITL"
                    print(
                        f"   🗑️  Query for `{g_name}` marked as SCRAPPED/SKIPPED by HITL."
                    )
                    break

                if choice == "a" or choice == "":
                    user_decision = "APPROVED_TEMPLATE_ONLY"
                    print(
                        f"   ✅ Query template for `{g_name}` approved (not executed)."
                    )
                    break

                if choice == "q":
                    user_decision = "QUIT_REQUESTED"
                    break

                if choice == "r":
                    user_decision = "EXECUTED_BY_HITL"
                    t0 = time.perf_counter()
                    try:
                        db_rows = adapter.execute_safe_diagnostic_select(
                            contract.sql_query, max_rows=500
                        )
                        exec_time_ms = round((time.perf_counter() - t0) * 1000.0, 2)
                        req_rel = str(scoped_slice.get("request_payload_file") or "")
                        resp_path = harvester_dir / req_rel.replace(
                            "_request.json", "_response.json"
                        )
                        if not resp_path.exists():
                            resp_path = harvester_dir.parent / req_rel.replace(
                                "_request.json", "_response.json"
                            )

                        parity_summary = (
                            GraphQLToDBParityComparator.compare_db_rows_with_graphql(
                                db_rows=db_rows,
                                resp_path=resp_path,
                                requested_measures=scoped_slice.get(
                                    "requested_measures"
                                )
                                or [],
                            )
                        )
                        print(
                            f"   🚀 Executed in {exec_time_ms}ms | Returned {len(db_rows)} DB row(s) | "
                            f"GQL Edges={parity_summary.get('graphql_edge_count')} | "
                            f"First-Row Measure Matches={parity_summary.get('matched_measures_on_first_row')}/{parity_summary.get('total_measures_checked')} "
                            f"({parity_summary.get('status')})"
                        )
                        if db_rows:
                            sample_preview = dict(list(db_rows[0].items())[:8])
                            print(f"   📊 Sample DB Row[0] : {sample_preview}")
                        if parity_summary.get("sample_mismatches"):
                            print(
                                f"   ⚠️  Sample Diffs     : {parity_summary['sample_mismatches']}"
                            )
                    except Exception as exc:
                        print(f"   ❌ Execution Error  : {exc}")
                    break

        sql_hash = hashlib.sha256(contract.sql_query.encode("utf-8")).hexdigest()[:16]
        results_ledger.append(
            {
                "grid_name": g_name,
                "operation_name": contract.operation_name,
                "sql_file": str(sql_file_path.relative_to(harvester_dir)),
                "sql_sha256_short": sql_hash,
                "passed_all_4_gates": bool(
                    gate_report and gate_report.passed_all_gates
                ),
                "gate_report": asdict(gate_report) if gate_report else {},
                "contract": contract.model_dump(),
                "hitl_decision": user_decision,
                "execution_time_ms": exec_time_ms,
                "parity_summary": parity_summary,
            }
        )

        if user_decision == "QUIT_REQUESTED":
            print("\n🛑 HITL requested early quit. Saving progress...")
            break

    report_path = harvester_dir / "agent3_verified_sql_and_parity_report.json"
    report_path.write_text(
        json.dumps({"grids": results_ledger}, indent=2, default=str),
        encoding="utf-8",
    )
    print("\n" + "═" * 100)
    print(
        f"✅ Saved {len(results_ledger)} Verified SQL & Parity Entry(s) to: `{report_path}`"
    )
    print("═" * 100)
    return results_ledger


def main() -> None:
    parser = argparse.ArgumentParser(
        description="SEAL v2 Agent 3: Scoped SQL Assembler, 4-Gate Guardrails, & HITL Gate"
    )
    parser.add_argument(
        "target_dir",
        nargs="?",
        default="",
        help="Path to `ui_db_harvester` directory or run directory.",
    )
    parser.add_argument(
        "--dir",
        "--run-dir",
        dest="flag_dir",
        type=str,
        default="",
        help="Path to `ui_db_harvester` directory or run directory.",
    )
    parser.add_argument(
        "--explain-only",
        action="store_true",
        help="Run all 4 automated gates (including DB EXPLAIN) across all 21 grids without pausing for interactive HITL input.",
    )
    parser.add_argument(
        "--grid",
        type=str,
        default="",
        help="Optional substring filter to run a single grid (e.g., --grid alerts_summary).",
    )
    args = parser.parse_args()

    raw_p = Path((args.flag_dir or args.target_dir or "").strip())
    if raw_p.is_dir() and (raw_p / "ui_db_harvester").is_dir():
        harvester_dir = raw_p / "ui_db_harvester"
    else:
        harvester_dir = raw_p

    run_agent3_pipeline(
        harvester_dir=harvester_dir,
        auto_approve_explain_only=args.explain_only,
        grid_filter=args.grid,
    )


if __name__ == "__main__":
    main()
