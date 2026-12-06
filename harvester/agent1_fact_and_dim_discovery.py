"""
SEAL v2 — UI-DB Validation (Step 2 / Agent 1): harvester/agent1_fact_and_dim_discovery.py
=========================================================================================
Focused Fact Table & Dimension (`*_dim_desc` / `*xref*`) Join Path Discovery Agent.
(Measure resolution is handled separately in `harvester/agent2_measure_resolution.py`.)
"""

from __future__ import annotations

import argparse
import json
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

from harvester.safe_readonly_db_adapter import SafeReadOnlyDatabaseAdapter


@dataclass
class ResolvedDimensionJoinPath:
    dimension_entity: str
    role: str  # "DIMENSION_LEVEL", "DIMENSION_FILTER", or "LEVEL+FILTER"
    desc_table: Optional[str] = None
    dim_id_column: Optional[str] = None
    display_columns: List[str] = field(default_factory=list)
    xref_table: Optional[str] = None
    join_type: str = "UNRESOLVED"  # "DIRECT_FACT_TO_DESC", "FACT_TO_XREF_TO_DESC", "DIRECT_COLUMN_ON_FACT"
    fact_join_key: Optional[str] = None
    xref_to_desc_key: Optional[str] = None
    verified_non_null_join: bool = False
    filter_operator: Optional[str] = None
    filter_values: List[Any] = field(default_factory=list)
    sql_select_columns: List[str] = field(default_factory=list)
    sql_join_clauses: List[str] = field(default_factory=list)
    sql_where_clause: Optional[str] = None
    candidate_xrefs_checked: List[str] = field(default_factory=list)


@dataclass
class GridFactAndDimensionBlueprint:
    tab_name: str
    grid_name: str
    operation_name: str
    request_payload_file: str
    response_has_rows: bool
    requested_datatables: List[str]
    base_fact_table: Optional[str]
    secondary_datatables: List[str]
    fact_table_id_columns: List[str]
    dimension_levels: List[str]
    dimension_filters: List[Dict[str, Any]]
    resolved_dimension_joins: List[ResolvedDimensionJoinPath]
    consolidated_sql_select_dimensions: List[str] = field(default_factory=list)
    consolidated_sql_join_clauses: List[str] = field(default_factory=list)
    consolidated_sql_where_clauses: List[str] = field(default_factory=list)
    consolidated_sql_group_by_columns: List[str] = field(default_factory=list)
    unresolved_dimensions: List[str] = field(default_factory=list)


class GraphQLDimensionAndTableExtractor:
    """
    Unwraps any harvester envelope (`post_data_json`, `request_body`, `body`, list wrapper,
    or JSON-encoded string) and extracts:
      - `operation_name`
      - `datatables` (`datatable: ["alert_fact"]`)
      - `dimension_levels` (`dimensionLevels: ["opstudy"]`)
      - `dimension_filters` (`scope.dimensionFilters`)
      - `aggregated_measures` (`aggregatedMeasures` / `measures`)
    """

    @classmethod
    def unwrap_graphql_body(cls, raw_json: Any) -> Dict[str, Any]:
        if isinstance(raw_json, list):
            for item in raw_json:
                unwrapped = cls.unwrap_graphql_body(item)
                if "variables" in unwrapped or "query" in unwrapped:
                    return unwrapped
            return raw_json[0] if raw_json and isinstance(raw_json[0], dict) else {}

        if not isinstance(raw_json, dict):
            return {}

        if isinstance(raw_json.get("variables"), dict) and raw_json.get("variables"):
            return raw_json

        for wrapper_key in (
            "post_data_json",
            "request_body",
            "request_payload",
            "graphql_payload",
            "payload",
            "body",
            "postData",
            "data",
        ):
            inner = raw_json.get(wrapper_key)
            if isinstance(inner, str) and inner.strip().startswith(("{", "[")):
                try:
                    inner = json.loads(inner)
                except Exception:
                    pass
            if isinstance(inner, (dict, list)):
                unwrapped = cls.unwrap_graphql_body(inner)
                if unwrapped:
                    return unwrapped

        return raw_json

    @classmethod
    def extract_datatables_and_dimensions(cls, raw_payload: Any) -> Dict[str, Any]:
        gql_body = cls.unwrap_graphql_body(raw_payload)

        op_name = str(
            gql_body.get("operationName")
            or (raw_payload.get("operation_name") if isinstance(raw_payload, dict) else "")
            or (raw_payload.get("operationName") if isinstance(raw_payload, dict) else "")
            or ""
        ).strip()

        datatables: List[str] = []
        dimension_levels: List[str] = []
        dimension_filters: List[Dict[str, Any]] = []
        aggregated_measures: List[str] = []

        def _walk(node: Any, in_sort: bool = False) -> None:
            if in_sort:
                return
            if isinstance(node, dict):
                for dt_key in ("datatable", "datatables", "dataTables", "tableName"):
                    if dt_key in node:
                        val = node[dt_key]
                        if isinstance(val, list):
                            for item in val:
                                if isinstance(item, str) and item.strip():
                                    datatables.append(item.strip())
                        elif isinstance(val, str) and val.strip():
                            datatables.append(val.strip())

                for dl_key in ("dimensionLevels", "rowDimensions", "columnDimensions"):
                    if dl_key in node and isinstance(node[dl_key], list):
                        for item in node[dl_key]:
                            if isinstance(item, str) and item.strip():
                                dimension_levels.append(item.strip())
                            elif isinstance(item, dict):
                                d_col = (
                                    item.get("dimensionLevelColumnName")
                                    or item.get("dimensionColumnName")
                                    or item.get("columnName")
                                    or item.get("name")
                                )
                                if isinstance(d_col, str) and d_col.strip():
                                    dimension_levels.append(d_col.strip())

                for m_key in ("aggregatedMeasures", "measures", "measureNames"):
                    if m_key in node and isinstance(node[m_key], list):
                        for item in node[m_key]:
                            if isinstance(item, str) and item.strip():
                                aggregated_measures.append(item.strip())
                            elif isinstance(item, dict):
                                m_col = (
                                    item.get("measureName")
                                    or item.get("columnName")
                                    or item.get("name")
                                )
                                if isinstance(m_col, str) and m_col.strip():
                                    aggregated_measures.append(m_col.strip())

                if "dimensionFilters" in node and isinstance(node["dimensionFilters"], list):
                    for df in node["dimensionFilters"]:
                        if not isinstance(df, dict):
                            continue
                        parent_col = str(df.get("dimensionColumnName") or "").strip()
                        and_list = df.get("and")
                        if isinstance(and_list, list) and and_list:
                            for cond in and_list:
                                if isinstance(cond, dict):
                                    lvl_col = str(
                                        cond.get("dimensionLevelColumnName")
                                        or parent_col
                                    ).strip()
                                    op = str(cond.get("cmpOperator") or "IN").strip().upper()
                                    vals = cond.get("values")
                                    if lvl_col and isinstance(vals, list):
                                        dimension_filters.append(
                                            {
                                                "dimension": lvl_col,
                                                "parent_dimension": parent_col or lvl_col,
                                                "operator": op,
                                                "values": vals,
                                            }
                                        )
                        elif parent_col:
                            dimension_filters.append(
                                {
                                    "dimension": parent_col,
                                    "parent_dimension": parent_col,
                                    "operator": str(df.get("cmpOperator") or "IN").upper(),
                                    "values": df.get("values") if isinstance(df.get("values"), list) else [],
                                }
                            )

                for k, v in node.items():
                    if k in ("query", "postData") and isinstance(v, str) and v.strip().startswith("{"):
                        try:
                            _walk(json.loads(v), in_sort=in_sort)
                            continue
                        except Exception:
                            pass
                    _walk(v, in_sort=in_sort or (k.lower() in ("sort", "sortby", "orderby")))

            elif isinstance(node, list):
                for item in node:
                    _walk(item, in_sort=in_sort)

        _walk(raw_payload, in_sort=False)

        dedup_dt: List[str] = []
        for d in datatables:
            if d.lower() not in {x.lower() for x in dedup_dt}:
                dedup_dt.append(d)

        dedup_dl: List[str] = []
        for dl in dimension_levels:
            if dl.lower() not in {x.lower() for x in dedup_dl}:
                dedup_dl.append(dl)

        dedup_m: List[str] = []
        for m in aggregated_measures:
            if m.lower() not in {x.lower() for x in dedup_m}:
                dedup_m.append(m)

        dedup_df: List[Dict[str, Any]] = []
        seen_df: Set[Tuple[str, str]] = set()
        for df in dimension_filters:
            key = (df["dimension"].lower(), json.dumps(df["values"], default=str))
            if key not in seen_df:
                seen_df.add(key)
                dedup_df.append(df)

        return {
            "operation_name": op_name,
            "datatables": dedup_dt,
            "dimension_levels": dedup_dl,
            "dimension_filters": dedup_df,
            "aggregated_measures": dedup_m,
        }

    @staticmethod
    def check_response_has_non_null_rows(resp_payload: Any) -> bool:
        if not resp_payload:
            return True
        found_rows = False

        def _walk(node: Any) -> None:
            nonlocal found_rows
            if found_rows:
                return
            if isinstance(node, dict):
                edges = node.get("edges")
                if isinstance(edges, list) and len(edges) > 0:
                    found_rows = True
                    return
                total_rows = node.get("totalRows")
                if isinstance(total_rows, int) and total_rows > 0:
                    found_rows = True
                    return
                for v in node.values():
                    _walk(v)
            elif isinstance(node, list):
                for item in node[:10]:
                    _walk(item)

        _walk(resp_payload)
        return found_rows


class FactAndDimensionJoinAgent:
    """
    Focused strictly on:
      1. Identifying the Base Fact Table from `datatable` and its `*_id` columns.
      2. Identifying each Dimension's `_dim_desc` table, its `<dim>_id` column,
         and its `name` + `external_id` display columns.
      3. Finding how to join `<dim>_dim_desc` to the Fact Table:
         - Direct join if `<dim>_id` is already in `fact_table`.
         - Otherwise, querying all `%xref%` tables in `information_schema.columns`
           to find an `xref` table that has BOTH `<dim>_id` AND a `fact_table` `*_id`,
           and verifying with a lightweight bounded join check that the join has data.
    """

    def __init__(self, adapter: SafeReadOnlyDatabaseAdapter) -> None:
        self.adapter = adapter
        self.schema_map: Dict[str, List[str]] = self.adapter.fetch_all_schema_tables_and_columns()

        self.xref_tables: List[str] = sorted(
            [t for t in self.schema_map.keys() if "xref" in t.lower()]
        )
        self.desc_tables: List[str] = sorted(
            [
                t
                for t in self.schema_map.keys()
                if t not in self.xref_tables
                and (t.lower().endswith("_dim_desc") or t.lower().endswith("_dim"))
            ]
        )
        self._join_verify_cache: Dict[Tuple[str, ...], bool] = {}

    def _quote_ident(self, ident: str) -> str:
        if hasattr(self.adapter, "_quote_ident"):
            return self.adapter._quote_ident(ident)
        if hasattr(self.adapter, "quote_ident"):
            return self.adapter.quote_ident(ident)
        clean = re.sub(r"[^a-zA-Z0-9_]", "", str(ident or ""))
        return f"`{clean}`" if self.adapter.dialect == "mysql" else f'"{clean}"'

    def _qualify_table(self, table_name: str) -> str:
        if hasattr(self.adapter, "_qualify_table"):
            return self.adapter._qualify_table(table_name)
        if hasattr(self.adapter, "qualify_table"):
            return self.adapter.qualify_table(table_name)
        t = self._quote_ident(table_name)
        eff_schema = getattr(self.adapter, "effective_schema", "") or getattr(
            self.adapter, "schema", ""
        )
        if eff_schema:
            return f"{self._quote_ident(eff_schema)}.{t}"
        return t

    def get_fact_table_id_columns(self, fact_table: str) -> List[str]:
        cols = self.schema_map.get(fact_table.lower(), [])
        return [
            c
            for c in cols
            if (c.endswith("_id") or c == "id") and not c.endswith("_external_id") and c != "external_id"
        ]

    def find_dimension_desc_table(
        self, dim_name: str
    ) -> Tuple[Optional[str], Optional[str], List[str]]:
        clean_dim = re.sub(r"(_dim_desc|_dim_xref|_dim|_id)$", "", dim_name.lower().strip())
        target_id_col = f"{clean_dim}_id"

        desc_table: Optional[str] = None
        if f"{clean_dim}_dim_desc" in self.schema_map:
            desc_table = f"{clean_dim}_dim_desc"
        elif f"{clean_dim}_dim" in self.schema_map:
            desc_table = f"{clean_dim}_dim"
        else:
            for t in self.desc_tables:
                if target_id_col in self.schema_map.get(t, []):
                    desc_table = t
                    break

        if not desc_table:
            return None, None, []

        cols = self.schema_map.get(desc_table, [])
        if target_id_col in cols:
            dim_id_col = target_id_col
        else:
            id_cols = [
                c
                for c in cols
                if c.endswith("_id") and not c.endswith("_external_id") and c != "external_id"
            ]
            dim_id_col = id_cols[0] if id_cols else None

        display_cols: List[str] = []
        for candidate in (
            "name",
            f"{clean_dim}_name",
            "external_id",
            f"{clean_dim}_external_id",
        ):
            if candidate in cols and candidate not in display_cols:
                display_cols.append(candidate)

        if not display_cols:
            for c in cols:
                if c != dim_id_col and ("name" in c or "external_id" in c or "desc" in c):
                    display_cols.append(c)

        if not display_cols:
            display_cols = [c for c in cols if c != dim_id_col][:2]

        return desc_table, dim_id_col, display_cols

    @staticmethod
    def _build_clean_select_projections(
        desc_tbl: str, dim_entity: str, dim_id_col: str, display_cols: List[str]
    ) -> List[str]:
        projections = [f"{desc_tbl}.{dim_id_col}"]
        prefix = f"{dim_entity.lower()}_"
        for c in display_cols:
            alias = c if c.lower().startswith(prefix) else f"{dim_entity}_{c}"
            projections.append(f"{desc_tbl}.{c} AS {alias}")
        return projections

    @staticmethod
    def _build_where_predicate(
        table_name: str,
        col_name: str,
        operator: Optional[str],
        values: Optional[List[Any]],
    ) -> Optional[str]:
        if not operator or not values:
            return None

        op = operator.strip().upper()
        qualified_col = f"{table_name}.{col_name}"

        def _fmt_val(v: Any) -> str:
            if isinstance(v, (int, float)):
                return str(v)
            s = str(v).strip()
            if re.fullmatch(r"-?\d+(\.\d+)?", s):
                return s
            escaped = s.replace("'", "''")
            return f"'{escaped}'"

        if op == "BETWEEN" and len(values) >= 2:
            return f"{qualified_col} BETWEEN {_fmt_val(values[0])} AND {_fmt_val(values[1])}"
        if op in ("NOT_IN", "NOT IN"):
            joined = ", ".join(_fmt_val(v) for v in values)
            return f"{qualified_col} NOT IN ({joined})"
        if op in ("=", "EQ", "EQUALS") and len(values) == 1:
            return f"{qualified_col} = {_fmt_val(values[0])}"
        if op in ("!=", "<>", "NE", "NOT_EQUALS") and len(values) == 1:
            return f"{qualified_col} <> {_fmt_val(values[0])}"

        joined = ", ".join(_fmt_val(v) for v in values)
        return f"{qualified_col} IN ({joined})"

    def verify_direct_join_has_data(
        self, fact_table: str, desc_table: str, shared_id_col: str
    ) -> bool:
        cache_key = ("DIRECT", fact_table.lower(), desc_table.lower(), shared_id_col.lower())
        if cache_key in self._join_verify_cache:
            return self._join_verify_cache[cache_key]

        ok_keys = self.adapter.test_bounded_join_keys(
            fact_table, desc_table, [shared_id_col], sample_window=500
        )
        ok = len(ok_keys) > 0
        self._join_verify_cache[cache_key] = ok
        return ok

    def verify_xref_join_has_data(
        self,
        fact_table: str,
        xref_table: str,
        desc_table: str,
        fact_id_col: str,
        dim_id_col: str,
    ) -> bool:
        cache_key = (
            "XREF",
            fact_table.lower(),
            xref_table.lower(),
            desc_table.lower(),
            fact_id_col.lower(),
            dim_id_col.lower(),
        )
        if cache_key in self._join_verify_cache:
            return self._join_verify_cache[cache_key]

        f_q = self._qualify_table(fact_table)
        x_q = self._qualify_table(xref_table)
        d_q = self._qualify_table(desc_table)
        fk = self._quote_ident(fact_id_col)
        dk = self._quote_ident(dim_id_col)

        sql = (
            f"SELECT 1 AS join_ok "
            f"FROM (SELECT {fk}, {dk} FROM {x_q} WHERE {fk} IS NOT NULL AND {dk} IS NOT NULL LIMIT 5000) x "
            f"INNER JOIN (SELECT {dk} FROM {d_q} WHERE {dk} IS NOT NULL LIMIT 5000) d "
            f"ON x.{dk} = d.{dk} "
            f"INNER JOIN (SELECT {fk} FROM {f_q} WHERE {fk} IS NOT NULL LIMIT 5000) f "
            f"ON f.{fk} = x.{fk} "
            f"LIMIT 1"
        )
        try:
            rows = self.adapter.execute_safe_diagnostic_select(sql, max_rows=1)
            ok = len(rows) > 0
        except Exception:
            ok = False

        self._join_verify_cache[cache_key] = ok
        return ok

    def resolve_single_dimension_join(
        self,
        base_fact_table: str,
        dim_entity: str,
        role: str,
        filter_operator: Optional[str] = None,
        filter_values: Optional[List[Any]] = None,
        response_has_rows: bool = True,
    ) -> Optional[ResolvedDimensionJoinPath]:
        fact_tbl = base_fact_table.lower()
        fact_cols = set(self.schema_map.get(fact_tbl, []))
        fact_id_cols = self.get_fact_table_id_columns(fact_tbl)

        desc_tbl, dim_id_col, display_cols = self.find_dimension_desc_table(dim_entity)

        if desc_tbl and dim_id_col:
            select_cols = self._build_clean_select_projections(
                desc_tbl=desc_tbl,
                dim_entity=dim_entity,
                dim_id_col=dim_id_col,
                display_cols=display_cols,
            )
            where_pred = self._build_where_predicate(
                table_name=desc_tbl,
                col_name=dim_id_col,
                operator=filter_operator,
                values=filter_values,
            )

            if dim_id_col in fact_cols:
                has_data = self.verify_direct_join_has_data(fact_tbl, desc_tbl, dim_id_col)
                return ResolvedDimensionJoinPath(
                    dimension_entity=dim_entity,
                    role=role,
                    desc_table=desc_tbl,
                    dim_id_column=dim_id_col,
                    display_columns=display_cols,
                    xref_table=None,
                    join_type="DIRECT_FACT_TO_DESC",
                    fact_join_key=dim_id_col,
                    xref_to_desc_key=dim_id_col,
                    verified_non_null_join=has_data,
                    filter_operator=filter_operator,
                    filter_values=filter_values or [],
                    sql_select_columns=select_cols,
                    sql_join_clauses=[
                        f"INNER JOIN {desc_tbl} ON {fact_tbl}.{dim_id_col} = {desc_tbl}.{dim_id_col}"
                    ],
                    sql_where_clause=where_pred,
                    candidate_xrefs_checked=[],
                )

            candidate_xrefs: List[Tuple[str, List[str]]] = []
            for x_tbl in self.xref_tables:
                x_cols = set(self.schema_map.get(x_tbl, []))
                if dim_id_col not in x_cols:
                    continue
                shared_fact_ids = [
                    fid for fid in fact_id_cols if fid in x_cols and fid != dim_id_col
                ]
                if shared_fact_ids:
                    candidate_xrefs.append((x_tbl, shared_fact_ids))

            checked_xref_names = [x[0] for x in candidate_xrefs]

            for x_tbl, shared_fact_ids in candidate_xrefs:
                for fid in shared_fact_ids:
                    has_data = self.verify_xref_join_has_data(
                        fact_table=fact_tbl,
                        xref_table=x_tbl,
                        desc_table=desc_tbl,
                        fact_id_col=fid,
                        dim_id_col=dim_id_col,
                    )
                    if has_data or not response_has_rows:
                        return ResolvedDimensionJoinPath(
                            dimension_entity=dim_entity,
                            role=role,
                            desc_table=desc_tbl,
                            dim_id_column=dim_id_col,
                            display_columns=display_cols,
                            xref_table=x_tbl,
                            join_type="FACT_TO_XREF_TO_DESC",
                            fact_join_key=fid,
                            xref_to_desc_key=dim_id_col,
                            verified_non_null_join=has_data,
                            filter_operator=filter_operator,
                            filter_values=filter_values or [],
                            sql_select_columns=select_cols,
                            sql_join_clauses=[
                                f"INNER JOIN {x_tbl} ON {fact_tbl}.{fid} = {x_tbl}.{fid}",
                                f"INNER JOIN {desc_tbl} ON {x_tbl}.{dim_id_col} = {desc_tbl}.{dim_id_col}",
                            ],
                            sql_where_clause=where_pred,
                            candidate_xrefs_checked=checked_xref_names,
                        )

            if candidate_xrefs:
                x_tbl, shared_fact_ids = candidate_xrefs[0]
                fid = shared_fact_ids[0]
                return ResolvedDimensionJoinPath(
                    dimension_entity=dim_entity,
                    role=role,
                    desc_table=desc_tbl,
                    dim_id_column=dim_id_col,
                    display_columns=display_cols,
                    xref_table=x_tbl,
                    join_type="FACT_TO_XREF_TO_DESC",
                    fact_join_key=fid,
                    xref_to_desc_key=dim_id_col,
                    verified_non_null_join=False,
                    filter_operator=filter_operator,
                    filter_values=filter_values or [],
                    sql_select_columns=select_cols,
                    sql_join_clauses=[
                        f"INNER JOIN {x_tbl} ON {fact_tbl}.{fid} = {x_tbl}.{fid}",
                        f"INNER JOIN {desc_tbl} ON {x_tbl}.{dim_id_col} = {desc_tbl}.{dim_id_col}",
                    ],
                    sql_where_clause=where_pred,
                    candidate_xrefs_checked=checked_xref_names,
                )

        if dim_entity.lower() in fact_cols:
            col = dim_entity.lower()
            where_pred = self._build_where_predicate(
                table_name=fact_tbl,
                col_name=col,
                operator=filter_operator,
                values=filter_values,
            )
            return ResolvedDimensionJoinPath(
                dimension_entity=dim_entity,
                role=role,
                desc_table=None,
                dim_id_column=col,
                display_columns=[col],
                xref_table=None,
                join_type="DIRECT_COLUMN_ON_FACT",
                fact_join_key=col,
                xref_to_desc_key=None,
                verified_non_null_join=True,
                filter_operator=filter_operator,
                filter_values=filter_values or [],
                sql_select_columns=[f"{fact_tbl}.{col}"],
                sql_join_clauses=[],
                sql_where_clause=where_pred,
                candidate_xrefs_checked=[],
            )

        return None

    def build_blueprint_for_grid_entry(
        self, grid_entry: Dict[str, Any], harvester_dir: Path
    ) -> Optional[GridFactAndDimensionBlueprint]:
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

        resp_path = Path(str(req_path).replace("_request.json", "_response.json"))
        resp_has_rows = True
        if resp_path.exists():
            try:
                raw_resp = json.loads(resp_path.read_text(encoding="utf-8"))
                resp_has_rows = GraphQLDimensionAndTableExtractor.check_response_has_non_null_rows(
                    raw_resp
                )
            except Exception:
                resp_has_rows = True

        req_datatables = [
            dt.lower()
            for dt in extracted["datatables"]
            if dt.lower() in self.schema_map
        ]
        base_fact_table = req_datatables[0] if req_datatables else None
        secondary_datatables = req_datatables[1:] if len(req_datatables) > 1 else []
        fact_id_cols = (
            self.get_fact_table_id_columns(base_fact_table) if base_fact_table else []
        )

        dim_specs: Dict[str, Dict[str, Any]] = {}
        for dl in extracted["dimension_levels"]:
            k = dl.lower().strip()
            dim_specs[k] = {
                "entity": dl.strip(),
                "role": "DIMENSION_LEVEL",
                "operator": None,
                "values": [],
            }

        for df in extracted["dimension_filters"]:
            ent = df["dimension"].strip()
            k = ent.lower()
            if k in dim_specs:
                dim_specs[k]["role"] = "LEVEL+FILTER"
                dim_specs[k]["operator"] = df["operator"]
                dim_specs[k]["values"] = df["values"]
            else:
                dim_specs[k] = {
                    "entity": ent,
                    "role": "DIMENSION_FILTER",
                    "operator": df["operator"],
                    "values": df["values"],
                }

        resolved_joins: List[ResolvedDimensionJoinPath] = []
        unresolved_dims: List[str] = []

        consolidated_selects: List[str] = []
        consolidated_joins: List[str] = []
        consolidated_wheres: List[str] = []
        consolidated_group_bys: List[str] = []

        if base_fact_table:
            for _, spec in dim_specs.items():
                join_path = self.resolve_single_dimension_join(
                    base_fact_table=base_fact_table,
                    dim_entity=spec["entity"],
                    role=spec["role"],
                    filter_operator=spec["operator"],
                    filter_values=spec["values"],
                    response_has_rows=resp_has_rows,
                )
                if join_path:
                    resolved_joins.append(join_path)

                    for jc in join_path.sql_join_clauses:
                        if jc not in consolidated_joins:
                            consolidated_joins.append(jc)

                    if join_path.sql_where_clause and join_path.sql_where_clause not in consolidated_wheres:
                        consolidated_wheres.append(join_path.sql_where_clause)

                    if join_path.role in ("DIMENSION_LEVEL", "LEVEL+FILTER"):
                        for sc in join_path.sql_select_columns:
                            if sc not in consolidated_selects:
                                consolidated_selects.append(sc)
                            gb_col = sc.split(" AS ")[0].strip()
                            if gb_col not in consolidated_group_bys:
                                consolidated_group_bys.append(gb_col)
                else:
                    unresolved_dims.append(spec["entity"])

        return GridFactAndDimensionBlueprint(
            tab_name=str(grid_entry.get("tab_name") or ""),
            grid_name=str(grid_entry.get("grid_name") or req_path.stem),
            operation_name=extracted["operation_name"],
            request_payload_file=str(req_rel),
            response_has_rows=resp_has_rows,
            requested_datatables=extracted["datatables"],
            base_fact_table=base_fact_table,
            secondary_datatables=secondary_datatables,
            fact_table_id_columns=fact_id_cols,
            dimension_levels=extracted["dimension_levels"],
            dimension_filters=extracted["dimension_filters"],
            resolved_dimension_joins=resolved_joins,
            consolidated_sql_select_dimensions=consolidated_selects,
            consolidated_sql_join_clauses=consolidated_joins,
            consolidated_sql_where_clauses=consolidated_wheres,
            consolidated_sql_group_by_columns=consolidated_group_bys,
            unresolved_dimensions=unresolved_dims,
        )


def resolve_harvester_dir_and_entries(
    user_specified_path: str = "",
    base_outputs: Path = Path("harvester_outputs"),
) -> Tuple[Optional[Path], Optional[Path], List[Dict[str, Any]]]:
    harvester_dir: Optional[Path] = None

    if user_specified_path.strip():
        raw_p = Path(user_specified_path.strip())
        if raw_p.is_file() and raw_p.name.endswith(".json"):
            harvester_dir = raw_p.parent
        elif raw_p.is_dir():
            if (raw_p / "ui_db_harvester").is_dir():
                harvester_dir = raw_p / "ui_db_harvester"
            else:
                harvester_dir = raw_p
        else:
            rel_cand = base_outputs / raw_p
            if (rel_cand / "ui_db_harvester").is_dir():
                harvester_dir = rel_cand / "ui_db_harvester"
            elif rel_cand.is_dir():
                harvester_dir = rel_cand
    else:
        if base_outputs.exists():
            candidates = sorted(
                [
                    d / "ui_db_harvester"
                    for d in base_outputs.iterdir()
                    if d.is_dir()
                    and (
                        (d / "ui_db_harvester" / "ui_db_harvester_manifest.json").exists()
                        or (d / "ui_db_harvester" / "payloads").is_dir()
                    )
                ],
                key=lambda p: p.stat().st_mtime,
                reverse=True,
            )
            if candidates:
                harvester_dir = candidates[0]

    if not harvester_dir or not harvester_dir.exists():
        return None, None, []

    manifest_path = harvester_dir / "ui_db_harvester_manifest.json"
    if manifest_path.exists():
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            grids = (
                manifest.get("grids")
                or manifest.get("harvested_grids")
                or manifest.get("entries")
                or []
            )
            if grids:
                return harvester_dir, manifest_path, grids
        except Exception:
            pass

    payloads_dir = harvester_dir / "payloads"
    search_root = payloads_dir if payloads_dir.is_dir() else harvester_dir
    req_files = sorted(search_root.glob("*_request.json"))
    synthesized_entries: List[Dict[str, Any]] = []
    for rf in req_files:
        stem = rf.name[: -len("_request.json")]
        rel_req = rf.relative_to(harvester_dir)
        synthesized_entries.append(
            {
                "tab_name": "DiscoveredFromPayloads",
                "grid_name": stem,
                "graphql_request_file": str(rel_req),
            }
        )

    return harvester_dir, (manifest_path if manifest_path.exists() else None), synthesized_entries


def main() -> None:
    parser = argparse.ArgumentParser(
        description="SEAL v2 Agent 1: Focused Fact Table & Dimension Joins Discovery"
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
    harvester_dir, manifest_path, grids = resolve_harvester_dir_and_entries(chosen_path_str)

    print("\n" + "═" * 95)
    print("🧭 SEAL v2 — AGENT 1: FACT TABLE & DIMENSION JOINS DISCOVERY (NO MEASURE GUESSING)")
    print("═" * 95)

    adapter = SafeReadOnlyDatabaseAdapter()
    schema_map = adapter.fetch_all_schema_tables_and_columns()
    agent1 = FactAndDimensionJoinAgent(adapter=adapter)

    print(
        f"• Connected Read-Only to {adapter.dialect.upper()} (`{adapter.effective_schema}`) "
        f"| {len(schema_map)} total tables | {len(agent1.desc_tables)} `*_dim_desc` tables | {len(agent1.xref_tables)} `*xref*` tables"
    )

    if not harvester_dir or not grids:
        print("⚠️  No manifest or `*_request.json` payloads found.")
        return

    print(f"• Target Harvester Dir  : `{harvester_dir}` ({len(grids)} payload files)")

    blueprints: List[Dict[str, Any]] = []
    for idx, g_entry in enumerate(grids, start=1):
        g_name = g_entry.get("grid_name")
        bp = agent1.build_blueprint_for_grid_entry(g_entry, harvester_dir)
        if not bp:
            continue
        blueprints.append(asdict(bp))

        print(f"\n[{idx}/{len(grids)}] 📊 Grid=`{g_name}` | Op=`{bp.operation_name}`")
        print(
            f"   ├─ Fact Table (`datatable`) : `{bp.base_fact_table}` "
            f"(Secondary: {bp.secondary_datatables} | Fact ID Columns: {bp.fact_table_id_columns})"
        )
        print(
            f"   ├─ Payload Dimensions       : dimensionLevels={bp.dimension_levels} | "
            f"dimensionFilters={[f['dimension'] for f in bp.dimension_filters]}"
        )
        print(
            f"   └─ Resolved Dimension Joins : {len(bp.resolved_dimension_joins)} join(s) "
            f"(Unresolved: {bp.unresolved_dimensions})"
        )
        for dj in bp.resolved_dimension_joins:
            print(
                f"        • [{dj.role}] `{dj.dimension_entity}` -> desc=`{dj.desc_table}` "
                f"(join_id=`{dj.dim_id_column}`, display={dj.display_columns}, "
                f"xref=`{dj.xref_table}`, fact_key=`{dj.fact_join_key}`, verified_data={dj.verified_non_null_join})"
            )
            for jc in dj.sql_join_clauses:
                print(f"            ↳ JOIN : {jc}")
            if dj.sql_where_clause:
                print(f"            ↳ WHERE: {dj.sql_where_clause}")

    out_path = harvester_dir / "agent1_fact_and_dim_blueprints.json"
    out_path.write_text(json.dumps({"blueprints": blueprints}, indent=2), encoding="utf-8")
    print("\n" + "═" * 95)
    print(f"✅ Saved {len(blueprints)} Fact & Dimension Join Blueprint(s) to: `{out_path}`")
    print("═" * 95)


if __name__ == "__main__":
    main()
