"""
SEAL v2 — UI-DB Validation (Step 3B / Agent 2): harvester/agent2_measure_resolution.py
======================================================================================
4-Tier Recursive Measure & Dependency Resolution Agent:
  - Tier 1 (`BASE_ONLY`):
      Resolves physical column directly in `information_schema.columns` (via `measures`
      or `measure_aggregation_column_name`), prioritizing the payload's `datatable` list.
  - Tier 2 (Basic Aggregates: `SUM`, `MAX`, `MIN`, `COUNT`, `AVG`):
      Method 1: Strip aggregate prefix (`sum_`, `max_`, `min_`, `count_`, `avg_`) and check
                `information_schema.columns` (prioritizing payload `datatable`s).
      Method 2: Fallback to `ma.measure_id` -> `measures.measure_column_name` -> check
                `information_schema.columns` (prioritizing payload `datatable`s).
  - Tier 3 (`BASE_FORMULA`):
      Uses `measure_formula` (e.g., `COUNT(DISTINCT alert_fact.product_id)` or
      `SUM(ssis_ratio * accmlt_sls_lag3)`). Queries `measure_aggregation_dependencies`
      where `target_measure_aggregation_id = ma.measure_aggregation_id`, resolves each
      `source_measure_aggregation_id` via Tier 1 / Tier 2, and qualifies physical columns.
  - Tier 4 (`FORMULA`):
      Uses `measure_formula` (e.g., `(ssis_x_sales / sum_accmlt_sls_lag3) * 100`).
      Queries `measure_aggregation_dependencies` for `target_measure_aggregation_id`,
      recursively resolves each `source_measure_aggregation_id` (plus any implicit sibling
      measures referenced in the formula like `row_count`), prevents nested `SUM(SUM(...))`,
      resolves `special_filter.` alias placeholders, and balances parentheses.
"""

from __future__ import annotations

import argparse
import json
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

from harvester.agent1_fact_and_dim_discovery import (
    GraphQLDimensionAndTableExtractor,
    resolve_harvester_dir_and_entries,
)
from harvester.measure_metadata_catalog import (
    MeasureAggregationRow,
    MeasureMetadataCatalog,
)
from harvester.safe_readonly_db_adapter import SafeReadOnlyDatabaseAdapter


BASIC_AGG_TYPES: Set[str] = {"SUM", "MAX", "MIN", "COUNT", "AVG"}
AGG_PREFIX_RE = re.compile(r"^(sum|max|min|count|avg)_(.+)$", re.IGNORECASE)


@dataclass
class ResolvedMeasureDependency:
    measure_aggregation_id: int
    measure_aggregation_column_name: str
    measure_aggregation_type: str
    measure_id: Optional[int]
    raw_formula: str
    resolved_table: Optional[str]
    resolved_column: Optional[str]
    resolved_sql_expression: str
    resolution_method: str
    dependencies: List["ResolvedMeasureDependency"] = field(default_factory=list)


@dataclass
class GridMeasureResolutionBlueprint:
    tab_name: str
    grid_name: str
    operation_name: str
    request_payload_file: str
    requested_datatables: List[str]
    base_fact_table: Optional[str]
    secondary_datatables: List[str]
    requested_measures: List[str]
    resolved_measures: List[ResolvedMeasureDependency]
    required_fact_tables_for_measures: List[str]
    consolidated_measure_sql_projections: List[str]
    unresolved_measures: List[str] = field(default_factory=list)


class TieredMeasureResolutionAgent:
    """
    Executes the 4-tier measure resolution algorithm using `MeasureMetadataCatalog`.
    """

    def __init__(self, catalog: MeasureMetadataCatalog) -> None:
        self.catalog = catalog

    def _resolve_base_column_and_table(
        self,
        candidate_col_names: Sequence[str],
        payload_datatables: Sequence[str],
        ma_datatable_hint: str = "",
    ) -> Tuple[Optional[str], Optional[str]]:
        best_choice: Optional[Tuple[str, str, int]] = None
        for col in candidate_col_names:
            c_clean = col.strip().lower()
            if not c_clean:
                continue
            ranked_tables = self.catalog.rank_physical_tables_for_column(
                c_clean, payload_datatables, ma_datatable_hint
            )
            if ranked_tables:
                top_tbl, top_score = ranked_tables[0]
                if best_choice is None or top_score > best_choice[2]:
                    best_choice = (top_tbl, c_clean, top_score)

        if best_choice:
            return best_choice[0], best_choice[1]
        return None, None

    @staticmethod
    def _balance_formula_parentheses(sql_expr: str) -> str:
        """
        Repairs metadata formulas with unbalanced parentheses (such as `fva_or_mape` id=358).
        """
        if not sql_expr:
            return sql_expr
        min_depth = 0
        depth = 0
        for ch in sql_expr:
            if ch == "(":
                depth += 1
            elif ch == ")":
                depth -= 1
                if depth < min_depth:
                    min_depth = depth

        leading_opens = -min_depth if min_depth < 0 else 0
        total_after_leading = depth + leading_opens
        trailing_closes = total_after_leading if total_after_leading > 0 else 0
        return ("(" * leading_opens) + sql_expr + (")" * trailing_closes)

    @staticmethod
    def _collapse_nested_duplicate_aggregates(sql_expr: str) -> str:
        """
        Prevents invalid nested SQL aggregates like `SUM((SUM(fact_data.ssis_daily * ...)))`
        when a parent `FORMULA` writes `SUM(ssis_x_sales_fact)` and `ssis_x_sales_fact` already
        starts with `SUM(...)`.
        """
        pattern = re.compile(
            r"\b(SUM|MAX|MIN|AVG|COUNT)\s*\(\s*\(?\s*\1\s*\(",
            re.IGNORECASE,
        )
        prev = None
        cur = sql_expr
        while prev != cur:
            prev = cur
            m = pattern.search(cur)
            if not m:
                break
            agg_name = m.group(1).upper()
            start_idx = m.start()
            inner_open_idx = m.end() - 1
            depth = 1
            i = inner_open_idx + 1
            while i < len(cur) and depth > 0:
                if cur[i] == "(":
                    depth += 1
                elif cur[i] == ")":
                    depth -= 1
                i += 1
            if depth == 0:
                inner_body = cur[inner_open_idx + 1 : i - 1]
                rest = cur[i:]
                # Strip matching outer closing parens corresponding to the collapsed prefix
                outer_parens_to_strip = m.group(0).count("(") - 1
                stripped = 0
                j = 0
                while j < len(rest) and stripped < outer_parens_to_strip:
                    if rest[j].isspace():
                        j += 1
                    elif rest[j] == ")":
                        stripped += 1
                        j += 1
                    else:
                        break
                if stripped == outer_parens_to_strip:
                    cur = cur[:start_idx] + f"{agg_name}({inner_body})" + rest[j:]
                else:
                    break
        return cur

    def _resolve_special_filter_alias(
        self,
        sql_expr: str,
        payload_datatables: Sequence[str],
    ) -> str:
        """
        Resolves placeholder table aliases like `special_filter.<col>` (used in FVA measures
        `adjusted_scope_count` and `adjustment_rate`) to the actual table in `payload_datatables`
        that owns `<col>` (preferring secondary override tables like `fact_override_audit` / `fact_override`
        when present).
        """
        if "special_filter." not in sql_expr.lower():
            return sql_expr

        req_dts = [d.strip().lower() for d in payload_datatables if d and d.strip()]
        secondary_first = (req_dts[1:] + [req_dts[0]]) if len(req_dts) > 1 else req_dts

        def _repl(match: re.Match) -> str:
            col = match.group(1).lower()
            for dt in secondary_first:
                if col in self.catalog.schema_map.get(dt, []):
                    return f"{dt}.{col}"
            tbl, resolved_col = self._resolve_base_column_and_table([col], req_dts)
            if tbl and resolved_col:
                return f"{tbl}.{resolved_col}"
            return match.group(0)

        return re.sub(
            r"\bspecial_filter\.([a-zA-Z_][a-zA-Z0-9_]*)\b",
            _repl,
            sql_expr,
            flags=re.IGNORECASE,
        )

    def _resolve_tier1_base_only(
        self,
        ma: MeasureAggregationRow,
        payload_datatables: Sequence[str],
    ) -> ResolvedMeasureDependency:
        candidate_cols: List[str] = []
        if ma.measure_id and ma.measure_id in self.catalog.measures_by_id:
            m_col = self.catalog.measures_by_id[ma.measure_id].measure_column_name
            if m_col:
                candidate_cols.append(m_col)
        if ma.measure_aggregation_column_name not in candidate_cols:
            candidate_cols.append(ma.measure_aggregation_column_name)

        tbl, col = self._resolve_base_column_and_table(
            candidate_cols, payload_datatables, ma.datatable
        )
        if tbl and col:
            sql_expr = f"{tbl}.{col}"
            method = "TIER1_BASE_ONLY_PHYSICAL_COLUMN"
        elif ma.measure_formula:
            sql_expr = ma.measure_formula
            method = "TIER1_BASE_ONLY_FORMULA_FALLBACK"
        else:
            fallback_col = candidate_cols[0] if candidate_cols else ma.measure_aggregation_column_name
            default_tbl = payload_datatables[0] if payload_datatables else (ma.datatable or "fact_data")
            sql_expr = f"{default_tbl}.{fallback_col}"
            method = "TIER1_BASE_ONLY_UNVERIFIED_FALLBACK"

        return ResolvedMeasureDependency(
            measure_aggregation_id=ma.measure_aggregation_id,
            measure_aggregation_column_name=ma.measure_aggregation_column_name,
            measure_aggregation_type=ma.measure_aggregation_type,
            measure_id=ma.measure_id,
            raw_formula=ma.measure_formula,
            resolved_table=tbl,
            resolved_column=col,
            resolved_sql_expression=sql_expr,
            resolution_method=method,
            dependencies=[],
        )

    def _resolve_tier2_basic_aggregate(
        self,
        ma: MeasureAggregationRow,
        payload_datatables: Sequence[str],
    ) -> ResolvedMeasureDependency:
        agg_op = ma.measure_aggregation_type.upper()
        col_name = ma.measure_aggregation_column_name.strip()

        stripped_col: Optional[str] = None
        m_prefix = AGG_PREFIX_RE.match(col_name)
        if m_prefix:
            stripped_col = m_prefix.group(2).strip()

        tbl: Optional[str] = None
        phys_col: Optional[str] = None
        method = ""

        if stripped_col:
            tbl, phys_col = self._resolve_base_column_and_table(
                [stripped_col], payload_datatables, ma.datatable
            )
            if tbl and phys_col:
                method = "TIER2_WAY1_STRIPPED_PREFIX_COLUMN"

        if (not tbl or not phys_col) and ma.measure_id and ma.measure_id in self.catalog.measures_by_id:
            m_row = self.catalog.measures_by_id[ma.measure_id]
            if m_row.measure_column_name:
                tbl, phys_col = self._resolve_base_column_and_table(
                    [m_row.measure_column_name], payload_datatables, ma.datatable
                )
                if tbl and phys_col:
                    method = f"TIER2_WAY2_MEASURES_TABLE_ID_{ma.measure_id}"

        if not tbl or not phys_col:
            tbl, phys_col = self._resolve_base_column_and_table(
                [col_name], payload_datatables, ma.datatable
            )
            if tbl and phys_col:
                method = "TIER2_EXACT_AGG_COL_IN_TABLE"

        child_deps: List[ResolvedMeasureDependency] = []
        if not tbl or not phys_col:
            src_rows = self.catalog.get_source_dependencies(ma.measure_aggregation_id)
            for s_row in src_rows:
                resolved_child = self.resolve_measure_aggregation_row(
                    s_row, payload_datatables, visited_ids={ma.measure_aggregation_id}
                )
                child_deps.append(resolved_child)
                if resolved_child.resolved_table and resolved_child.resolved_column:
                    tbl = resolved_child.resolved_table
                    phys_col = resolved_child.resolved_column
                    method = f"TIER2_DEPENDENCY_SOURCE_ID_{s_row.measure_aggregation_id}"

        if tbl and phys_col:
            sql_expr = f"{agg_op}({tbl}.{phys_col})"
        elif ma.measure_formula:
            sql_expr = ma.measure_formula
            method = method or "TIER2_FORMULA_COLUMN_FALLBACK"
        else:
            default_tbl = payload_datatables[0] if payload_datatables else (ma.datatable or "fact_data")
            target_c = stripped_col or col_name
            sql_expr = f"{agg_op}({default_tbl}.{target_c})"
            method = "TIER2_UNVERIFIED_FALLBACK"

        return ResolvedMeasureDependency(
            measure_aggregation_id=ma.measure_aggregation_id,
            measure_aggregation_column_name=ma.measure_aggregation_column_name,
            measure_aggregation_type=ma.measure_aggregation_type,
            measure_id=ma.measure_id,
            raw_formula=ma.measure_formula,
            resolved_table=tbl,
            resolved_column=phys_col,
            resolved_sql_expression=sql_expr,
            resolution_method=method,
            dependencies=child_deps,
        )

    def _substitute_dependencies_into_formula(
        self,
        raw_formula: str,
        resolved_children: Sequence[ResolvedMeasureDependency],
        payload_datatables: Sequence[str],
        ma_datatable_hint: str = "",
        is_tier4_formula: bool = False,
    ) -> str:
        if not raw_formula:
            return ""

        expr = self._balance_formula_parentheses(raw_formula.strip())
        expr = self._resolve_special_filter_alias(expr, payload_datatables)

        sorted_children = sorted(
            resolved_children,
            key=lambda c: len(c.measure_aggregation_column_name),
            reverse=True,
        )

        for child in sorted_children:
            token = child.measure_aggregation_column_name.strip()
            if not token:
                continue

            if (
                is_tier4_formula
                or child.measure_aggregation_type in ("BASE_FORMULA", "FORMULA")
                or child.measure_aggregation_type in BASIC_AGG_TYPES
            ):
                if (
                    not is_tier4_formula
                    and child.measure_aggregation_type == "BASE_ONLY"
                    and child.resolved_table
                    and child.resolved_column
                ):
                    replacement = f"{child.resolved_table}.{child.resolved_column}"
                else:
                    replacement = f"({child.resolved_sql_expression})"
            else:
                if child.resolved_table and child.resolved_column:
                    replacement = f"{child.resolved_table}.{child.resolved_column}"
                else:
                    replacement = child.resolved_sql_expression

            pattern = re.compile(
                rf"(?<![a-zA-Z0-9_.]){re.escape(token)}(?![a-zA-Z0-9_])",
                re.IGNORECASE,
            )
            expr = pattern.sub(replacement, expr)

            if (
                not is_tier4_formula
                and child.resolved_table
                and child.resolved_column
                and child.resolved_column.lower() != token.lower()
            ):
                col_tok = child.resolved_column
                col_pat = re.compile(
                    rf"(?<![a-zA-Z0-9_.]){re.escape(col_tok)}(?![a-zA-Z0-9_])",
                    re.IGNORECASE,
                )
                expr = col_pat.sub(f"{child.resolved_table}.{child.resolved_column}", expr)

        if not is_tier4_formula:
            sql_keywords = {
                "SELECT", "FROM", "WHERE", "AND", "OR", "NOT", "IN", "IS", "NULL",
                "COUNT", "SUM", "MIN", "MAX", "AVG", "DISTINCT", "CASE", "WHEN",
                "THEN", "ELSE", "END", "COALESCE", "IFNULL", "NULLIF", "ABS",
                "ROUND", "CAST", "AS", "DECIMAL", "FLOAT", "DOUBLE", "INT", "SIGNED",
                "IF", "CONCAT", "ANY_VALUE",
            }
            known_tables = set(self.catalog.schema_map.keys())

            def _qualify_unqualified_ident(match: re.Match) -> str:
                ident = match.group(0)
                if ident.upper() in sql_keywords or ident.lower() in known_tables:
                    return ident
                tbl, col = self._resolve_base_column_and_table(
                    [ident], payload_datatables, ma_datatable_hint
                )
                if tbl and col:
                    return f"{tbl}.{col}"
                return ident

            expr = re.sub(
                r"(?<![a-zA-Z0-9_.'\"])[a-zA-Z_][a-zA-Z0-9_]*(?![a-zA-Z0-9_.\s]*\()",
                _qualify_unqualified_ident,
                expr,
            )

        expr = self._collapse_nested_duplicate_aggregates(expr)
        return self._balance_formula_parentheses(expr)

    def _resolve_tier3_or_tier4_formula(
        self,
        ma: MeasureAggregationRow,
        payload_datatables: Sequence[str],
        visited_ids: Set[int],
    ) -> ResolvedMeasureDependency:
        is_tier4 = ma.measure_aggregation_type.upper() == "FORMULA"
        src_rows = list(self.catalog.get_source_dependencies(ma.measure_aggregation_id))
        seen_src_ids: Set[int] = {s.measure_aggregation_id for s in src_rows}

        # Catch any implicit sibling measure_aggregations referenced by token in `ma.measure_formula`
        # (such as `row_count` inside `imputed_flag`, which was omitted in `measure_aggregation_dependencies`)
        if ma.measure_formula:
            for ident in re.findall(r"\b[a-zA-Z_][a-zA-Z0-9_]*\b", ma.measure_formula):
                ident_low = ident.lower()
                if ident_low == ma.measure_aggregation_column_name.lower():
                    continue
                cand_ma = self.catalog.select_best_measure_aggregation_row(
                    ident_low, payload_datatables
                )
                if (
                    cand_ma is not None
                    and cand_ma.measure_aggregation_id != ma.measure_aggregation_id
                    and cand_ma.measure_aggregation_id not in seen_src_ids
                    and cand_ma.measure_aggregation_id not in visited_ids
                ):
                    if is_tier4 or cand_ma.measure_aggregation_type.upper() == "BASE_ONLY":
                        src_rows.append(cand_ma)
                        seen_src_ids.add(cand_ma.measure_aggregation_id)

        resolved_children: List[ResolvedMeasureDependency] = []
        for s_row in src_rows:
            if s_row.measure_aggregation_id in visited_ids:
                continue
            child_res = self.resolve_measure_aggregation_row(
                s_row,
                payload_datatables=payload_datatables,
                visited_ids=visited_ids | {ma.measure_aggregation_id},
            )
            resolved_children.append(child_res)

        resolved_sql = self._substitute_dependencies_into_formula(
            raw_formula=ma.measure_formula,
            resolved_children=resolved_children,
            payload_datatables=payload_datatables,
            ma_datatable_hint=ma.datatable,
            is_tier4_formula=is_tier4,
        )

        referenced_tables: List[str] = []
        for c in resolved_children:
            if c.resolved_table and c.resolved_table not in referenced_tables:
                referenced_tables.append(c.resolved_table)

        for dt in payload_datatables:
            if re.search(rf"\b{re.escape(dt.lower())}\.", resolved_sql.lower()):
                if dt.lower() not in referenced_tables:
                    referenced_tables.append(dt.lower())

        primary_tbl = (
            referenced_tables[0]
            if len(referenced_tables) == 1
            else (payload_datatables[0].lower() if payload_datatables else None)
        )

        tier_label = "TIER4_FORMULA" if is_tier4 else "TIER3_BASE_FORMULA"
        method = (
            f"{tier_label}_WITH_{len(resolved_children)}_DEPS"
            if resolved_children
            else f"{tier_label}_DIRECT_EXPRESSION"
        )

        return ResolvedMeasureDependency(
            measure_aggregation_id=ma.measure_aggregation_id,
            measure_aggregation_column_name=ma.measure_aggregation_column_name,
            measure_aggregation_type=ma.measure_aggregation_type,
            measure_id=ma.measure_id,
            raw_formula=ma.measure_formula,
            resolved_table=primary_tbl,
            resolved_column=None,
            resolved_sql_expression=resolved_sql,
            resolution_method=method,
            dependencies=resolved_children,
        )

    def resolve_measure_aggregation_row(
        self,
        ma: MeasureAggregationRow,
        payload_datatables: Sequence[str],
        visited_ids: Optional[Set[int]] = None,
    ) -> ResolvedMeasureDependency:
        visited = visited_ids or set()
        m_type = ma.measure_aggregation_type.upper()

        if m_type == "BASE_ONLY":
            return self._resolve_tier1_base_only(ma, payload_datatables)

        if m_type in BASIC_AGG_TYPES:
            return self._resolve_tier2_basic_aggregate(ma, payload_datatables)

        if m_type in ("BASE_FORMULA", "FORMULA"):
            return self._resolve_tier3_or_tier4_formula(ma, payload_datatables, visited)

        return self._resolve_tier3_or_tier4_formula(ma, payload_datatables, visited)

    def resolve_single_measure_name(
        self,
        measure_name: str,
        payload_datatables: Sequence[str],
    ) -> Optional[ResolvedMeasureDependency]:
        ma_row = self.catalog.select_best_measure_aggregation_row(
            measure_name, payload_datatables
        )
        if ma_row is not None:
            return self.resolve_measure_aggregation_row(ma_row, payload_datatables)

        tbl, col = self._resolve_base_column_and_table(
            [measure_name], payload_datatables
        )
        if tbl and col:
            return ResolvedMeasureDependency(
                measure_aggregation_id=-1,
                measure_aggregation_column_name=measure_name,
                measure_aggregation_type="DIRECT_TABLE_COLUMN",
                measure_id=None,
                raw_formula="",
                resolved_table=tbl,
                resolved_column=col,
                resolved_sql_expression=f"{tbl}.{col}",
                resolution_method="DIRECT_FACT_COLUMN_NOT_IN_MA",
                dependencies=[],
            )

        return None

    @staticmethod
    def _collect_referenced_tables(
        resolved_measure: ResolvedMeasureDependency,
        known_schema_tables: Set[str],
    ) -> List[str]:
        tables: List[str] = []

        def _walk(node: ResolvedMeasureDependency) -> None:
            if node.resolved_table and node.resolved_table.lower() in known_schema_tables:
                if node.resolved_table.lower() not in tables:
                    tables.append(node.resolved_table.lower())
            for match in re.findall(
                r"\b([a-zA-Z_][a-zA-Z0-9_]*)\.[a-zA-Z_]",
                node.resolved_sql_expression,
            ):
                t_low = match.lower()
                if t_low in known_schema_tables and t_low not in tables:
                    tables.append(t_low)
            for dep in node.dependencies:
                _walk(dep)

        _walk(resolved_measure)
        return tables

    def build_measure_blueprint_for_grid(
        self,
        grid_entry: Dict[str, Any],
        harvester_dir: Path,
    ) -> Optional[GridMeasureResolutionBlueprint]:
        req_rel = (
            grid_entry.get("graphql_request_file")
            or grid_entry.get("request_payload_file")
            or grid_entry.get("request_file")
        )
        if not req_rel:
            return None

        req_path = Path(req_rel)
        if not req_path.is_absolute():
            c1 = harvester_dir / req_rel
            c2 = harvester_dir.parent / req_rel
            req_path = c1 if c1.exists() else c2

        if not req_path.exists():
            return None

        raw_req = json.loads(req_path.read_text(encoding="utf-8"))
        extracted = GraphQLDimensionAndTableExtractor.extract_datatables_and_dimensions(raw_req)

        req_datatables = [
            dt.lower()
            for dt in extracted["datatables"]
            if dt.lower() in self.catalog.schema_map
        ]
        base_fact_table = req_datatables[0] if req_datatables else None
        secondary_datatables = req_datatables[1:] if len(req_datatables) > 1 else []
        requested_measures: List[str] = extracted.get("aggregated_measures", [])

        resolved_list: List[ResolvedMeasureDependency] = []
        unresolved_list: List[str] = []
        required_tables: List[str] = []
        sql_projections: List[str] = []

        known_tables = set(self.catalog.schema_map.keys())

        for m_name in requested_measures:
            res = self.resolve_single_measure_name(m_name, req_datatables)
            if res is not None:
                resolved_list.append(res)
                sql_projections.append(
                    f"{res.resolved_sql_expression} AS {res.measure_aggregation_column_name}"
                )
                for t in self._collect_referenced_tables(res, known_tables):
                    if t not in required_tables:
                        required_tables.append(t)
            else:
                unresolved_list.append(m_name)

        return GridMeasureResolutionBlueprint(
            tab_name=str(grid_entry.get("tab_name") or ""),
            grid_name=str(grid_entry.get("grid_name") or req_path.stem),
            operation_name=extracted["operation_name"],
            request_payload_file=str(req_rel),
            requested_datatables=extracted["datatables"],
            base_fact_table=base_fact_table,
            secondary_datatables=secondary_datatables,
            requested_measures=requested_measures,
            resolved_measures=resolved_list,
            required_fact_tables_for_measures=required_tables,
            consolidated_measure_sql_projections=sql_projections,
            unresolved_measures=unresolved_list,
        )


def main() -> None:
    parser = argparse.ArgumentParser(
        description="SEAL v2 Agent 2: 4-Tier Measure & Dependency Resolution Agent"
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
    args = parser.parse_args()

    chosen_path_str = args.flag_dir or args.target_dir
    harvester_dir, _, grids = resolve_harvester_dir_and_entries(chosen_path_str)

    print("\n" + "═" * 95)
    print("🧮 SEAL v2 — AGENT 2: 4-TIER MEASURE & DEPENDENCY RESOLUTION AGENT")
    print("═" * 95)

    adapter = SafeReadOnlyDatabaseAdapter()
    catalog = MeasureMetadataCatalog(adapter=adapter)
    agent2 = TieredMeasureResolutionAgent(catalog=catalog)

    print(
        f"• Connected Read-Only to {adapter.dialect.upper()} (`{adapter.effective_schema}`)\n"
        f"• Cached Metadata Tables (Zero Joins): "
        f"`measures`={len(catalog.measures_by_id)} rows | "
        f"`measure_aggregations`={len(catalog.agg_by_id)} rows | "
        f"`measure_aggregation_dependencies`={sum(len(v) for v in catalog.dependencies_by_target_id.values())} edges"
    )

    if not harvester_dir or not grids:
        print("⚠️  No manifest or `*_request.json` payloads found.")
        return

    print(f"• Target Harvester Dir  : `{harvester_dir}` ({len(grids)} payload files)")

    blueprints: List[Dict[str, Any]] = []
    for idx, g_entry in enumerate(grids, start=1):
        g_name = g_entry.get("grid_name")
        bp = agent2.build_measure_blueprint_for_grid(g_entry, harvester_dir)
        if not bp:
            continue
        blueprints.append(asdict(bp))

        print(f"\n[{idx}/{len(grids)}] 📊 Grid=`{g_name}` | Op=`{bp.operation_name}`")
        print(
            f"   ├─ Payload Datatables : {bp.requested_datatables} "
            f"| Fact Tables Used by Measures: {bp.required_fact_tables_for_measures}"
        )
        print(
            f"   ├─ Resolved Measures  : {len(bp.resolved_measures)}/{len(bp.requested_measures)} "
            f"(Unresolved: {bp.unresolved_measures})"
        )
        for rm in bp.resolved_measures[:8]:
            dep_names = [d.measure_aggregation_column_name for d in rm.dependencies]
            print(
                f"        • [{rm.measure_aggregation_type}] `{rm.measure_aggregation_column_name}` "
                f"(agg_id={rm.measure_aggregation_id}, measure_id={rm.measure_id}, deps={dep_names})\n"
                f"            ↳ SQL: {rm.resolved_sql_expression}"
            )
        if len(bp.resolved_measures) > 8:
            print(f"        • ... (+{len(bp.resolved_measures) - 8} more resolved measures)")

    out_path = harvester_dir / "agent2_measure_resolved_blueprints.json"
    out_path.write_text(json.dumps({"measure_blueprints": blueprints}, indent=2), encoding="utf-8")
    print("\n" + "═" * 95)
    print(f"✅ Saved {len(blueprints)} Measure Resolution Blueprint(s) to: `{out_path}`")
    print("═" * 95)


if __name__ == "__main__":
    main()
