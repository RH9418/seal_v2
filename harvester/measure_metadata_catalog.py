"""
SEAL v2 — UI-DB Validation (Step 3A): harvester/measure_metadata_catalog.py
===========================================================================
Dedicated Metadata Loader, Dependency Indexer, and Priority Table Scorer for:
  1. `measures`
       - `measure_id` (PRI, bigint unsigned)
       - `measure_column_name` (varchar(64))
  2. `measure_aggregations`
       - `measure_aggregation_id` (PRI, bigint unsigned)
       - `measure_aggregation_column_name` (varchar(64))
       - `measure_aggregation_type` ('COUNT','SUM','MIN','MAX','BASE_ONLY','FORMULA','AVG','BASE_FORMULA')
       - `measure_id` (bigint unsigned)
       - `measure_formula` (varchar(4096))
       - `datatable` (varchar(64))
       - `datatable_id` (bigint)
       - `skip_grouping` (tinyint(1))
  3. `measure_aggregation_dependencies`
       - `target_measure_aggregation_id` (PRI, bigint unsigned)
       - `source_measure_aggregation_id` (PRI, bigint unsigned)

Zero-Lock Guarantee:
  - Performs 3 lightweight, single-table `SELECT` queries (no joins) at initialization
    and caches the entire metadata graph in memory.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Dict, List, Optional, Sequence, Tuple

from harvester.safe_readonly_db_adapter import SafeReadOnlyDatabaseAdapter


@dataclass
class MeasureRow:
    measure_id: int
    measure_column_name: str


@dataclass
class MeasureAggregationRow:
    measure_aggregation_id: int
    measure_aggregation_column_name: str
    measure_aggregation_type: str
    measure_id: Optional[int]
    measure_formula: str
    datatable: str
    datatable_id: Optional[int]
    skip_grouping: int


class MeasureMetadataCatalog:
    """
    In-memory index of `measures`, `measure_aggregations`, `measure_aggregation_dependencies`,
    and `information_schema.columns`, with deterministic priority scoring for duplicate
    measure names or multi-table `BASE_ONLY` columns.
    """

    def __init__(self, adapter: SafeReadOnlyDatabaseAdapter) -> None:
        self.adapter = adapter
        self.schema_map: Dict[str, List[str]] = self.adapter.fetch_all_schema_tables_and_columns()

        self.column_to_tables: Dict[str, List[str]] = {}
        for tbl, cols in self.schema_map.items():
            for col in cols:
                self.column_to_tables.setdefault(col.lower(), []).append(tbl.lower())

        self.measures_by_id: Dict[int, MeasureRow] = {}
        self.measures_by_col_name: Dict[str, List[MeasureRow]] = {}

        self.agg_by_id: Dict[int, MeasureAggregationRow] = {}
        self.agg_by_col_name: Dict[str, List[MeasureAggregationRow]] = {}
        self.agg_by_measure_id: Dict[int, List[MeasureAggregationRow]] = {}

        self.dependencies_by_target_id: Dict[int, List[int]] = {}

        self._load_all_metadata_tables()

    def _qualify(self, table_name: str) -> str:
        return self.adapter._qualify_table(table_name)

    def _load_all_metadata_tables(self) -> None:
        if "measures" in self.schema_map:
            m_sql = (
                f"SELECT measure_id, measure_column_name "
                f"FROM {self._qualify('measures')}"
            )
            for r in self.adapter.execute_safe_diagnostic_select(m_sql, max_rows=50000):
                m_id_raw = r.get("measure_id") if "measure_id" in r else r.get("MEASURE_ID")
                m_col_raw = (
                    r.get("measure_column_name")
                    if "measure_column_name" in r
                    else r.get("MEASURE_COLUMN_NAME")
                )
                if m_id_raw is None:
                    continue
                m_id = int(m_id_raw)
                m_col = str(m_col_raw or "").strip()
                row = MeasureRow(measure_id=m_id, measure_column_name=m_col)
                self.measures_by_id[m_id] = row
                if m_col:
                    self.measures_by_col_name.setdefault(m_col.lower(), []).append(row)

        if "measure_aggregations" in self.schema_map:
            ma_sql = (
                f"SELECT measure_aggregation_id, measure_aggregation_column_name, "
                f"measure_aggregation_type, measure_id, measure_formula, "
                f"datatable, datatable_id, skip_grouping "
                f"FROM {self._qualify('measure_aggregations')}"
            )
            for r in self.adapter.execute_safe_diagnostic_select(ma_sql, max_rows=50000):
                ma_id_raw = (
                    r.get("measure_aggregation_id")
                    if "measure_aggregation_id" in r
                    else r.get("MEASURE_AGGREGATION_ID")
                )
                if ma_id_raw is None:
                    continue
                ma_id = int(ma_id_raw)
                ma_col = str(
                    r.get("measure_aggregation_column_name")
                    or r.get("MEASURE_AGGREGATION_COLUMN_NAME")
                    or ""
                ).strip()
                ma_type = str(
                    r.get("measure_aggregation_type")
                    or r.get("MEASURE_AGGREGATION_TYPE")
                    or ""
                ).strip().upper()
                m_id_val = r.get("measure_id") if "measure_id" in r else r.get("MEASURE_ID")
                m_id_int = int(m_id_val) if m_id_val is not None else None
                formula = str(
                    r.get("measure_formula") or r.get("MEASURE_FORMULA") or ""
                ).strip()
                dt_str = str(r.get("datatable") or r.get("DATATABLE") or "").strip().lower()
                dt_id_val = r.get("datatable_id") if "datatable_id" in r else r.get("DATATABLE_ID")
                dt_id_int = int(dt_id_val) if dt_id_val is not None else None
                skip_grp = int(r.get("skip_grouping") or r.get("SKIP_GROUPING") or 0)

                ma_row = MeasureAggregationRow(
                    measure_aggregation_id=ma_id,
                    measure_aggregation_column_name=ma_col,
                    measure_aggregation_type=ma_type,
                    measure_id=m_id_int,
                    measure_formula=formula,
                    datatable=dt_str,
                    datatable_id=dt_id_int,
                    skip_grouping=skip_grp,
                )
                self.agg_by_id[ma_id] = ma_row
                if ma_col:
                    self.agg_by_col_name.setdefault(ma_col.lower(), []).append(ma_row)
                if m_id_int is not None:
                    self.agg_by_measure_id.setdefault(m_id_int, []).append(ma_row)

        if "measure_aggregation_dependencies" in self.schema_map:
            mad_sql = (
                f"SELECT target_measure_aggregation_id, source_measure_aggregation_id "
                f"FROM {self._qualify('measure_aggregation_dependencies')}"
            )
            for r in self.adapter.execute_safe_diagnostic_select(mad_sql, max_rows=100000):
                t_raw = (
                    r.get("target_measure_aggregation_id")
                    if "target_measure_aggregation_id" in r
                    else r.get("TARGET_MEASURE_AGGREGATION_ID")
                )
                s_raw = (
                    r.get("source_measure_aggregation_id")
                    if "source_measure_aggregation_id" in r
                    else r.get("SOURCE_MEASURE_AGGREGATION_ID")
                )
                if t_raw is None or s_raw is None:
                    continue
                t_id = int(t_raw)
                s_id = int(s_raw)
                lst = self.dependencies_by_target_id.setdefault(t_id, [])
                if s_id not in lst:
                    lst.append(s_id)

    def get_source_dependencies(
        self, target_measure_aggregation_id: int
    ) -> List[MeasureAggregationRow]:
        src_ids = self.dependencies_by_target_id.get(target_measure_aggregation_id, [])
        return [self.agg_by_id[sid] for sid in src_ids if sid in self.agg_by_id]

    def rank_physical_tables_for_column(
        self,
        column_name: str,
        payload_datatables: Sequence[str],
        ma_datatable_hint: str = "",
    ) -> List[Tuple[str, int]]:
        col_low = column_name.strip().lower()
        candidate_tables = list(self.column_to_tables.get(col_low, []))
        if not candidate_tables:
            return []

        req_dts = [d.strip().lower() for d in payload_datatables if d and d.strip()]
        hint_dt = ma_datatable_hint.strip().lower()

        scored: List[Tuple[str, int]] = []
        for tbl in candidate_tables:
            score = 0
            if req_dts and tbl == req_dts[0]:
                score += 1000
            elif tbl in req_dts:
                idx = req_dts.index(tbl)
                score += 800 - (idx * 25)

            if hint_dt and tbl == hint_dt:
                score += 600

            if any(
                bad in tbl
                for bad in ("_tmp", "_stage", "_deprecated", "_bak", "_backup", "_old")
            ):
                score -= 300
            else:
                score += 100

            scored.append((tbl, score))

        scored.sort(key=lambda item: (-item[1], item[0]))
        return scored

    def select_best_measure_aggregation_row(
        self,
        measure_agg_col_name: str,
        payload_datatables: Sequence[str],
    ) -> Optional[MeasureAggregationRow]:
        candidates = self.agg_by_col_name.get(measure_agg_col_name.strip().lower(), [])
        if not candidates:
            return None
        if len(candidates) == 1:
            return candidates[0]

        req_dts = [d.strip().lower() for d in payload_datatables if d and d.strip()]

        def _score_candidate(ma: MeasureAggregationRow) -> int:
            score = 0
            if ma.datatable:
                if req_dts and ma.datatable == req_dts[0]:
                    score += 500
                elif ma.datatable in req_dts:
                    score += 350
                else:
                    score -= 100

            formula_low = ma.measure_formula.lower()
            for idx, dt in enumerate(req_dts):
                if re.search(rf"\b{re.escape(dt)}\.", formula_low):
                    score += 400 if idx == 0 else 250

            if ma.measure_id and ma.measure_id in self.measures_by_id:
                phys_col = self.measures_by_id[ma.measure_id].measure_column_name.lower()
                ranked_tbls = self.rank_physical_tables_for_column(
                    phys_col, req_dts, ma.datatable
                )
                if ranked_tbls and ranked_tbls[0][0] in req_dts:
                    score += 300

            return score

        ranked = sorted(
            candidates,
            key=lambda c: (-_score_candidate(c), c.measure_aggregation_id),
        )
        return ranked[0]
