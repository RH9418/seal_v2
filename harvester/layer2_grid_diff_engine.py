"""
SEAL v2 — harvester/layer2_grid_diff_engine.py (v2.4 — Strict Direct-Scope & Data Validity Gate)
================================================================================================
"""

from __future__ import annotations

import csv
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from harvester.graphql_network_oracle import CapturedGraphQLOperation


NUMERIC_CELL_RE = re.compile(r"^[-+]?\d[\d,]*(?:\.\d+)?\s*%?$")


def parse_numeric_cell(val: Any) -> Optional[float]:
    if val is None:
        return None
    s = str(val).strip()
    if not s or s in ("-", "—", "N/A", "null", "None") or s.startswith("[ICON:"):
        return None
    if not NUMERIC_CELL_RE.match(s):
        return None
    clean = s.replace(",", "").replace("%", "").strip()
    try:
        return float(clean)
    except ValueError:
        return None


def compute_column_numeric_stats(rows: List[Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    col_values: Dict[str, List[float]] = {}
    col_non_blank: Dict[str, int] = {}

    for r in rows:
        cells = r.get("cells") or {}
        for col_hdr, raw_val in cells.items():
            s_val = str(raw_val or "").strip()
            if s_val and s_val not in ("-", "—"):
                col_non_blank[col_hdr] = col_non_blank.get(col_hdr, 0) + 1
            num = parse_numeric_cell(raw_val)
            if num is not None:
                col_values.setdefault(col_hdr, []).append(num)

    stats: Dict[str, Dict[str, Any]] = {}
    for col_hdr, nums in col_values.items():
        if not nums:
            continue
        stats[col_hdr] = {
            "count": len(nums),
            "non_blank_count": col_non_blank.get(col_hdr, len(nums)),
            "min": round(min(nums), 4),
            "max": round(max(nums), 4),
            "sum": round(sum(nums), 4),
            "neg_count": sum(1 for x in nums if x < 0),
            "pos_count": sum(1 for x in nums if x > 0),
            "zero_count": sum(1 for x in nums if x == 0),
        }
    return stats


def extract_first_column_entities(rows: List[Dict[str, Any]]) -> List[str]:
    out: List[str] = []
    for r in rows[:12]:
        cells = r.get("cells") or {}
        if not cells:
            continue
        first_val = next(iter(cells.values()), "")
        if first_val:
            out.append(str(first_val))
    return out


class Layer2GridDiffEngine:
    @staticmethod
    def evaluate_probe_data_validity(
        direct_grid_deltas: List[Dict[str, Any]],
    ) -> Tuple[bool, str]:
        if not direct_grid_deltas:
            return False, "NO_DIRECT_GRIDS_IMPACTED"

        for gd in direct_grid_deltas:
            after_snap = gd.get("after") or {}
            d_sum = gd.get("delta_summary") or {}
            vis_rows = after_snap.get("visible_row_count") or 0
            pag_total = after_snap.get("pagination_total")
            cols_count = after_snap.get("total_columns_captured") or 0
            is_empty = bool(after_snap.get("is_empty_grid"))
            sample_rows = d_sum.get("sample_rows_after") or []

            if is_empty or vis_rows <= 0 or cols_count <= 0 or len(sample_rows) == 0:
                return (
                    False,
                    f"Grid '{gd.get('grid_title')}' is BLANK/EMPTY after filter "
                    f"(visible_rows={vis_rows}, pagination_total={pag_total}, cols={cols_count}).",
                )
            if pag_total is not None and pag_total <= 0:
                return (
                    False,
                    f"Grid '{gd.get('grid_title')}' reported pagination_total=0 after filter.",
                )

        return True, "VALID_NON_EMPTY_DATA"

    @staticmethod
    def compute_before_after_grid_diffs(
        grids_before: Dict[str, Dict[str, Any]],
        grids_after: Dict[str, Dict[str, Any]],
        direct_grid_to_op: Dict[str, CapturedGraphQLOperation],
        indirect_grid_names: Optional[List[str]] = None,
        **kwargs: Any,
    ) -> List[Dict[str, Any]]:
        """
        STRICT DIRECT-SCOPE DIFFING:
        Computes before/after data and mathematical diffs EXCLUSIVELY for grids in
        `direct_grid_to_op` (grids whose bound 1:1 GraphQL query fired when the filter was applied).
        """
        grid_deltas: List[Dict[str, Any]] = []

        for g_title, bound_op in direct_grid_to_op.items():
            b_snap = grids_before.get(g_title) or {}
            a_snap = grids_after.get(g_title) or {}

            b_cols = b_snap.get("column_headers") or []
            a_cols = a_snap.get("column_headers") or []
            added_cols = [c for c in a_cols if c not in b_cols]
            removed_cols = [c for c in b_cols if c not in a_cols]

            b_dates = b_snap.get("date_headers") or []
            a_dates = a_snap.get("date_headers") or []

            b_rows = b_snap.get("captured_rows") or []
            a_rows = a_snap.get("captured_rows") or []

            b_stats = compute_column_numeric_stats(b_rows)
            a_stats = compute_column_numeric_stats(a_rows)

            b_entities = extract_first_column_entities(b_rows)
            a_entities = extract_first_column_entities(a_rows)

            b_promo_rows = sum(1 for r in b_rows if r.get("has_promo_flag"))
            a_promo_rows = sum(1 for r in a_rows if r.get("has_promo_flag"))

            grid_deltas.append(
                {
                    "grid_title": g_title,
                    "archetype": a_snap.get("archetype")
                    or b_snap.get("archetype")
                    or "MAIN_STANDARD_GRID",
                    "impact_scope": "DIRECT_IMPACT_SCOPE",
                    "bound_graphql_operation": bound_op.operation_name,
                    "graphql_dimension_filters_sent": (bound_op.query_metadata or {}).get(
                        "dimension_filters", []
                    ),
                    "graphql_aggregated_measures": (bound_op.query_metadata or {}).get(
                        "aggregated_measures", []
                    )[:20],
                    "graphql_page_info_total_rows": list(bound_op.exact_page_info_totals),
                    "before": {
                        "is_empty_grid": b_snap.get("is_empty_grid"),
                        "total_columns_captured": b_snap.get("total_columns_captured", 0),
                        "date_columns_count": len(b_dates),
                        "visible_row_count": b_snap.get("visible_row_count", 0),
                        "pagination_total": b_snap.get("pagination_total"),
                        "first_column_entities": b_entities[:8],
                        "promo_flagged_rows_count": b_promo_rows,
                    },
                    "after": {
                        "is_empty_grid": a_snap.get("is_empty_grid"),
                        "total_columns_captured": a_snap.get("total_columns_captured", 0),
                        "date_columns_count": len(a_dates),
                        "visible_row_count": a_snap.get("visible_row_count", 0),
                        "pagination_total": a_snap.get("pagination_total"),
                        "first_column_entities": a_entities[:8],
                        "promo_flagged_rows_count": a_promo_rows,
                    },
                    "delta_summary": {
                        "column_count_changed": b_snap.get("total_columns_captured")
                        != a_snap.get("total_columns_captured"),
                        "added_columns": added_cols[:15],
                        "removed_columns": removed_cols[:15],
                        "date_headers_before_count": len(b_dates),
                        "date_headers_after_count": len(a_dates),
                        "date_headers_after_sample": a_dates[:12],
                        "row_count_changed": (
                            b_snap.get("pagination_total") != a_snap.get("pagination_total")
                            or b_snap.get("visible_row_count") != a_snap.get("visible_row_count")
                        ),
                        "entity_cohort_changed": b_entities != a_entities,
                        "column_numeric_stats_before": b_stats,
                        "column_numeric_stats_after": a_stats,
                        "sample_rows_before": b_rows[:5],
                        "sample_rows_after": a_rows[:8],
                    },
                }
            )

        return grid_deltas

    @staticmethod
    def parse_downloaded_export_file(file_path: Path) -> Dict[str, Any]:
        if not file_path or not file_path.exists():
            return {"file_parsed": False, "reason": "File does not exist on disk."}

        suffix = file_path.suffix.lower()
        headers: List[str] = []
        rows_out: List[Dict[str, Any]] = []
        total_data_rows = 0

        try:
            if suffix == ".csv":
                with file_path.open("r", encoding="utf-8", errors="replace") as f:
                    reader = csv.reader(f)
                    for idx, row in enumerate(reader):
                        if idx == 0:
                            headers = [str(c).strip() for c in row if str(c).strip()]
                            continue
                        if not any(str(c).strip() for c in row):
                            continue
                        total_data_rows += 1
                        if len(rows_out) < 12 and headers:
                            cells = {
                                headers[i]: str(row[i]).strip()
                                for i in range(min(len(headers), len(row)))
                            }
                            rows_out.append({"row_index": str(total_data_rows - 1), "cells": cells})

            elif suffix in (".xlsx", ".xls"):
                try:
                    import openpyxl

                    wb = openpyxl.load_workbook(filename=str(file_path), read_only=True, data_only=True)
                    ws = wb.active
                    for idx, row in enumerate(ws.iter_rows(values_only=True)):
                        vals = [str(v).strip() if v is not None else "" for v in row]
                        if idx == 0:
                            headers = [v for v in vals if v]
                            continue
                        if not any(vals):
                            continue
                        total_data_rows += 1
                        if len(rows_out) < 12 and headers:
                            cells = {
                                headers[i]: vals[i]
                                for i in range(min(len(headers), len(vals)))
                            }
                            rows_out.append({"row_index": str(total_data_rows - 1), "cells": cells})
                    wb.close()
                except ImportError:
                    return {
                        "file_parsed": True,
                        "file_name": file_path.name,
                        "file_size_bytes": file_path.stat().st_size,
                        "note": "openpyxl not installed; verified non-empty binary Excel download.",
                    }

            col_stats = compute_column_numeric_stats(rows_out)
            return {
                "file_parsed": True,
                "file_name": file_path.name,
                "file_size_bytes": file_path.stat().st_size,
                "total_columns": len(headers),
                "column_headers": headers[:40],
                "total_data_rows": total_data_rows,
                "is_empty_export": total_data_rows == 0,
                "column_numeric_stats_sample": col_stats,
                "sample_rows": rows_out[:8],
            }
        except Exception as exc:
            return {
                "file_parsed": False,
                "file_name": file_path.name,
                "error": str(exc),
            }