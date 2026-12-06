"""
SEAL v2 — Stage C: compiler/excel_test_summary_reporter.py
==========================================================
100% Client-Agnostic, QA-Readable Excel Test Summary Report Generator with Embedded Screenshots:
  1. ZERO Code Enums / ZERO DOM Locators:
     - Never exposes internal enum names (`UNFOLD_ACCORDION_CARD`, `GLOBAL_FILTER_WATERFALL_COMMIT`)
       or ugly DOM/CSS strings (`esp-grid-container`, `ChevronClasses=...`) in the Excel sheets.
     - Pulls the plain-English `step_title`, `phase_name`, and `causal_reasoning` ("Why Tested")
       directly from the synthesized Test Plan (`ApplicationE2ETestCatalog` / `e2e_test_plan.md`).
  2. Structural UI Component Normalization (Zero Domain Hardcoding):
     - Never lists Global Filter dimensions (`Product`, `Location`, `User`) or tab names as "Grids".
     - Groups steps cleanly by their structural UI zone (`Global Filter Sidebar`,
       `Active Filter Summary Pill Bar`, `In-Tab Filter Card`, `Data Grid`, `Visualization Chart`).
  3. Embedded Execution Screenshots (`Pre-Action`, `Highlighted Target`, `Post-Action`):
     - Resolves the `.jpg` files in `<run_dir>/layer4_execution_shots/` and embeds resized
       thumbnails directly inside the Excel cells alongside clickable full-size image links.
"""

from __future__ import annotations

import io
import json
import re
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import parse_qs, urlparse


def _s(val: Any) -> str:
    if val is None:
        return ""
    return str(val).strip()


def _low(val: Any) -> str:
    return _s(val).lower()


def _slug(text: str, max_len: int = 32) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9]+", "_", _s(text)).strip("_")
    return cleaned[:max_len] if cleaned else ""


def _g(obj: Any, *keys: str, default: Any = None) -> Any:
    if obj is None:
        return default
    if isinstance(obj, dict):
        for k in keys:
            if k in obj and obj[k] is not None:
                return obj[k]
        return default
    for k in keys:
        if hasattr(obj, k):
            v = getattr(obj, k)
            if v is not None:
                return v
    return default


def _as_list(val: Any) -> List[Any]:
    if val is None:
        return []
    if isinstance(val, list):
        return val
    if isinstance(val, (tuple, set)):
        return list(val)
    return [val]


# ==============================================================================
# 1. STRUCTURAL UI COMPONENT & PLAIN-ENGLISH ACTION MAPPER (ZERO HARDCODING)
# ==============================================================================
_PRIMITIVE_TO_QA_ACTION_LABEL: Dict[str, str] = {
    "NAVIGATE_TO_TAB": "Workspace Tab Navigation",
    "VERIFY_PASSIVE_HOME_BANNER": "Landing Workspace Verification",
    "GLOBAL_FILTER_WATERFALL_COMMIT": "Global Filter Selection & Apply",
    "GLOBAL_FILTER_WATERFALL_SELECTION": "Global Filter Selection & Apply",
    "GLOBAL_FILTER_SPLIT_APPLY_CROSS_TAB": "Global Filter Cross-Tab Apply",
    "TOGGLE_VIEW_HIDE_FILTER_SUMMARY": "Filter Summary Pill Bar Toggle",
    "ACTIVE_PILL_BAR_STEPPING_AND_SUMMARY": "Active Context Pill Stepping (< / >)",
    "ACTIVE_PILL_STEPPING_AND_SUMMARY_TOGGLE": "Active Context Pill Stepping (< / >)",
    "UNFOLD_ACCORDION_CARD": "Expand & Verify Component Card",
    "UNFOLD_COLLAPSED_CARD": "Expand & Verify Component Card",
    "SELECT_DRIVER_GRID_ROW": "Select Master Row & Trigger Downstream Cards",
    "SELECT_MASTER_DRIVER_ROW": "Select Master Row & Trigger Downstream Cards",
    "CLICK_PROMO_FLAG_CELL": "Click Time-Series Flag & Mount Details Grid",
    "CLICK_PROMO_FLAG_AND_MOUNT_WAVE3": "Click Time-Series Flag & Mount Details Grid",
    "COMPLEX_FILTER_SLICER_AUTO_APPLY": "In-Tab Filter Selection (Auto-Apply)",
    "COMPLEX_FILTER_SLICER_EXPLICIT_APPLY": "In-Tab Filter Selection & Apply",
    "APPLY_COMPLEX_FILTER_SLICER": "In-Tab Filter Selection & Apply",
    "COMPLEX_FILTER_MULTI_SLICER_COMBO": "Multi-Filter Combination & Apply",
    "APPLY_COMPLEX_FILTER_MULTI_COMBO": "Multi-Filter Combination & Apply",
    "COMPLEX_FILTER_CALENDAR_DATE_RANGE": "Calendar Date-Range Picker Verification",
    "INTERACT_DATE_RANGE_CALENDAR_PICKER": "Calendar Date-Range Picker Verification",
    "COMPLEX_FILTER_EXPORT_DOWNLOAD": "Export Data Download & Validation",
    "TRIGGER_EXPORT_DOWNLOAD_COMMIT": "Export Data Download & Validation",
    "GRID_CONTEXT_MENU_DRILL_DOWN_UP": "Hierarchy Right-Click Drill Down / Up",
    "GRID_CONTEXT_MENU_DRILL_ACROSS_TAB": "Cross-Tab Hierarchy Drill Across",
    "CHART_SERIES_AND_LEGEND_AUDIT": "Chart & Grid Data Synchronization Check",
    "CHART_SERIES_AND_LEGEND_PARITY": "Chart & Grid Data Synchronization Check",
    "CHART_SERIES_AND_PARITY_AUDIT": "Chart & Grid Data Synchronization Check",
    "DATA_SCIENCE_FORMULA_BACKTEST": "Business Math & Data Reconciliation Check",
    "GRID_COLUMN_DUAL_CONDITION_FILTER": "Grid Column Sort, Filter, Toolbar & Pagination Audit",
    "GRID_COLUMN_SINGLE_CLICK_SORT": "Grid Column Sort Verification",
    "GRID_COLUMN_SINGLE_CONDITION_FILTER": "Grid Column Filter Verification",
    "GRID_COLUMNS_VISIBILITY_TOGGLE": "Grid Column Show/Hide Chooser Check",
    "GRID_PAGINATION_5_STEP_LIFECYCLE": "Grid Pagination & Page-Size Check",
}


def resolve_qa_component_and_action(
    primitive_raw: str,
    raw_target_entity: str,
    tab_name: str,
    step_title: str = "",
) -> Tuple[str, str, str]:
    """
    Maps any step structurally into `(component_type, clean_component_name, qa_action_type)`
    without any hardcoded domain names:
      - Global Filter steps are ALWAYS grouped under `Global Filter Sidebar` (never treating
        dimension names as separate grids!).
      - Pill Bar / Filter Summary steps are ALWAYS grouped under `Active Filter Summary Pill Bar`.
      - Tab navigation steps are grouped under `Workspace Tab Bar`.
    """
    prim = _s(primitive_raw).upper()
    target = _s(raw_target_entity)
    qa_action = _PRIMITIVE_TO_QA_ACTION_LABEL.get(
        prim, prim.replace("_", " ").title() if prim else "UI Verification"
    )

    if prim in ("NAVIGATE_TO_TAB", "VERIFY_PASSIVE_HOME_BANNER"):
        return "Workspace Navigation", f"Tab: {target or tab_name}", qa_action

    if "GLOBAL_FILTER" in prim:
        return "Global Filter Sidebar", "Global Filter Sidebar", qa_action

    if "FILTER_SUMMARY" in prim or "ACTIVE_PILL" in prim or "filter summary" in _low(step_title):
        return "Active Filter Summary Bar", "Active Filter Summary Pill Bar", qa_action

    if "COMPLEX_FILTER" in prim or "CALENDAR" in prim or "EXPORT_DOWNLOAD" in prim or target.lower().startswith("filter"):
        return "In-Tab Filter Card", target or "In-Tab Filter Card", qa_action

    if "CHART" in prim:
        return "Visualization Chart", target or "Chart Component", qa_action

    return "Data Grid", target or "Data Grid", qa_action


def clean_technical_jargon_for_qa(raw_text: str) -> str:
    """
    Transforms internal executor telemetry into clean, human-readable QA sentences,
    stripping DOM classes (`ChevronClasses='...'`), internal boolean flags (`KeepOpen=True`),
    GraphQL function names (`fetch_...`), and code-sweep prefixes.
    """
    s = _s(raw_text)
    if not s:
        return ""

    # Strip `[Code-Driven Loop]` prefix from step titles
    s = re.sub(r"^\[Code-Driven Loop\]\s*", "", s, flags=re.I)

    # Clean internal DOM telemetry in outcomes
    s = re.sub(r"\(Expanded=True,\s*ChevronClasses='[^']*',\s*HeaderCells=(\d+)\)", r"(Card expanded with \1 visible columns)", s)
    s = re.sub(r"\(KeepOpen=(?:True|False)(?:,\s*Applied=(?:True|False))?\)", "", s)
    s = re.sub(r"\(VerifiedChecked=True\)", "(Selected)", s)
    s = re.sub(r"\(VerifiedChecked=False\)", "(Not Selected)", s)
    s = re.sub(r"via __DAWorkspaceEngine:\s*", "", s)
    s = re.sub(r"via Layer3StateGuardian:\s*", "", s)
    s = re.sub(r"->\s*Fired GraphQL=\[[^\]]*\]", "-> Refreshed downstream data", s)
    s = re.sub(r"->\s*Direct GraphQL Fired=\[[^\]]*\]", "-> Updated target grid data", s)
    s = re.sub(r"`", "", s)

    # Clean Formula list representation if present
    if "| Formulas:" in s:
        base_part, f_part = s.split("| Formulas:", 1)
        f_items = re.findall(r"'([^']+)'|\"([^\"]+)\"", f_part)
        clean_f = [x[0] or x[1] for x in f_items if (x[0] or x[1]) and "No formulas attached" not in (x[0] or x[1])]
        if clean_f:
            s = f"{base_part.strip()} — Verified {len(clean_f)} business math rule(s)"
        else:
            s = base_part.strip()

    # Clean Combinatorial Sweep outcome into readable summary
    if s.startswith("Combinatorial Sweep on") or s.startswith("Validated Combinatorial Sweep on"):
        m_cs = re.search(r"ColsSorted(?:\(\d+\))?=(\d+|\[.*?\])", s)
        m_fp = re.search(r"Filter(?:Perms|Permutations)(?:\(\d+\))?=(\d+|\[.*?\])", s)
        has_cols = "ColumnsValidated" in s
        has_pref = "PreferencesValidated" in s
        has_exp = "ExportValidated" in s or "ExportTriggered" in s
        tb_parts = [name for cond, name in [(has_cols, "Columns Show/Hide"), (has_pref, "Preferences Menu"), (has_exp, "CSV Export")] if cond]
        tb_str = ", ".join(tb_parts) if tb_parts else "None"
        sort_cnt = m_cs.group(1) if (m_cs and m_cs.group(1).isdigit()) else "All"
        filt_cnt = m_fp.group(1) if (m_fp and m_fp.group(1).isdigit()) else "All"
        s = (
            f"Verified Toolbar ({tb_str}), Column Sorting ({sort_cnt} columns), "
            f"Column Filter Funnels & Reset ({filt_cnt} columns), and Pagination."
        )

    return re.sub(r"\s+", " ", s).strip()


def derive_client_and_app_label(
    app_name: str,
    target_url: str,
    workbook_id: str = "",
) -> Tuple[str, str]:
    parsed = urlparse(_s(target_url))
    host = (parsed.hostname or "").lower()
    qs = parse_qs(parsed.query)
    wb = _s(workbook_id) or (_s(qs["workbookId"][0]) if qs.get("workbookId") else "")

    client_token = ""
    if host:
        parts = [
            p
            for p in host.split(".")
            if p not in ("stage", "qa", "dev", "prod", "esp", "antuit", "ai", "com", "net", "org", "www")
        ]
        if parts:
            client_token = parts[0].upper()

    base_app = _s(app_name) or "Demand Analysis"
    base_short = "DA" if "demand analysis" in base_app.lower() else (_slug(base_app, 20) or "DA")

    if client_token:
        display_name = f"{client_token} — {base_app}" + (f" (Workbook #{wb})" if wb else "")
        app_slug = f"{client_token}_{base_short}" + (f"_WB{wb}" if wb else "")
    else:
        display_name = base_app + (f" (Workbook #{wb})" if wb else "")
        app_slug = base_short + (f"_WB{wb}" if wb else "")

    return display_name, _slug(app_slug, 36)


# ==============================================================================
# 2. CATALOG METADATA ENRICHER (LINKS TEST PLAN REASONING & FORMULAS TO STEPS)
# ==============================================================================
def build_catalog_enrichment_index(catalog: Any) -> Dict[str, Any]:
    """
    Indexes `ApplicationE2ETestCatalog` (or `e2e_test_catalog.json` dict) so every
    executed step and formula is enriched with its plain-English `causal_reasoning`
    ("Why This Step Is Tested"), `phase_name`, `journey_why`, and `DerivedDataScienceFormula`
    definitions (`formula_name`, `lhs_metric == rhs_expression`, `domain_rationale`).
    """
    index: Dict[str, Any] = {
        "steps_by_id": {},
        "journeys_by_id": {},
        "formulas_by_id": {},
        "tab_blueprints": {},
    }
    if not catalog:
        return index

    for suite in _as_list(_g(catalog, "tab_suites", default=[])):
        t_name = _s(_g(suite, "tab_name"))
        bp = _g(suite, "reasoning_blueprint", default={}) or {}
        index["tab_blueprints"][t_name] = {
            "role": _s(_g(bp, "architectural_role_summary")),
            "causal_chain": _as_list(_g(bp, "multi_wave_causal_chain", default=[])),
        }
        for f in _as_list(_g(bp, "derived_data_science_formulas", default=[])):
            fid = _s(_g(f, "formula_id"))
            if fid:
                lhs = _s(_g(f, "lhs_metric"))
                rhs = _s(_g(f, "rhs_expression", "symbolic_expression"))
                expr = f"{lhs} == {rhs}" if (lhs and rhs and "==" not in rhs) else (rhs or lhs)
                index["formulas_by_id"][fid] = {
                    "formula_id": fid,
                    "formula_name": _s(_g(f, "formula_name")),
                    "target_grid": _s(_g(f, "target_grid_name", "target_grid_or_component")),
                    "expression": expr,
                    "rationale": _s(_g(f, "domain_rationale")),
                }

        for j in _as_list(_g(suite, "journeys", default=[])):
            jid = _s(_g(j, "journey_id"))
            j_cr = _g(j, "causal_reasoning", default={}) or {}
            index["journeys_by_id"][jid] = {
                "journey_title": _s(_g(j, "journey_title")),
                "priority": _s(_g(j, "priority", default="P0_CRITICAL")),
                "why_exists": _s(_g(j_cr, "why_this_journey_exists")),
            }
            for st in _as_list(_g(j, "steps", default=[])):
                sid = _s(_g(st, "step_id"))
                if sid:
                    index["steps_by_id"][sid] = {
                        "phase_name": _s(_g(st, "phase_name")),
                        "step_title": _s(_g(st, "step_title")),
                        "causal_reasoning": _s(_g(st, "causal_reasoning", "step_reasoning")),
                    }
                    for sf in _as_list(_g(st, "data_science_assertions", default=[])):
                        sf_id = _s(_g(sf, "formula_id"))
                        if sf_id and sf_id not in index["formulas_by_id"]:
                            lhs = _s(_g(sf, "lhs_metric"))
                            rhs = _s(_g(sf, "rhs_expression", "symbolic_expression"))
                            expr = f"{lhs} == {rhs}" if (lhs and rhs and "==" not in rhs) else (rhs or lhs)
                            index["formulas_by_id"][sf_id] = {
                                "formula_id": sf_id,
                                "formula_name": _s(_g(sf, "formula_name")),
                                "target_grid": _s(_g(sf, "target_grid_name", "target_grid_or_component")),
                                "expression": expr,
                                "rationale": _s(_g(sf, "domain_rationale")),
                            }

    return index


# ==============================================================================
# 3. IMAGE RESOLVER & OPENPYXL THUMBNAIL EMBEDDER
# ==============================================================================
def resolve_screenshot_file(
    rel_shot_path: str,
    source_run_dir: Optional[Path],
    report_dir: Path,
) -> Optional[Path]:
    if not _s(rel_shot_path):
        return None
    rel = Path(_s(rel_shot_path))
    candidates: List[Path] = []
    if rel.is_absolute():
        candidates.append(rel)
    if source_run_dir:
        candidates.append(source_run_dir / rel)
        candidates.append(source_run_dir / "layer4_execution_shots" / rel.name)
    candidates.append(report_dir / rel)
    candidates.append(Path(_s(rel_shot_path)))

    for cand in candidates:
        if cand.exists() and cand.is_file():
            return cand.resolve()
    return None


def embed_thumbnail_in_cell(
    ws: Any,
    img_path: Optional[Path],
    col_letter: str,
    row_idx: int,
    max_w: int = 230,
    max_h: int = 135,
) -> bool:
    """
    Resizes `img_path` in memory via Pillow (`PIL.Image`) and embeds it cleanly
    into `f"{col_letter}{row_idx}"` in the Excel worksheet.
    """
    if not img_path or not img_path.exists():
        return False
    try:
        from openpyxl.drawing.image import Image as OpenpyxlImage
        from PIL import Image as PILImage

        with PILImage.open(img_path) as pil_img:
            rgb_img = pil_img.convert("RGB")
            rgb_img.thumbnail((max_w, max_h), PILImage.Resampling.LANCZOS)
            buf = io.BytesIO()
            rgb_img.save(buf, format="JPEG", quality=82)
            buf.seek(0)

        xl_img = OpenpyxlImage(buf)
        ws.add_image(xl_img, f"{col_letter}{row_idx}")
        return True
    except Exception:
        return False


# ==============================================================================
# 4. MAIN EXCEL REPORT GENERATOR
# ==============================================================================
def generate_excel_test_summary_report(
    exec_report: Dict[str, Any],
    base_reports_root: Path = Path("test_summary_reports"),
    app_name: str = "Zebra Workcloud Demand Analysis",
    workbook_id: str = "",
    ui_variant: str = "",
    tab_filter: Optional[str] = None,
    grid_filter: Optional[str] = None,
    catalog: Any = None,
    source_run_dir: Optional[Path] = None,
    existing_report_dir: Optional[Path] = None,
    existing_excel_path: Optional[Path] = None,
) -> Tuple[Path, Path]:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter

    # Auto-load `e2e_test_catalog.json` from `source_run_dir` if `catalog` was not passed
    if catalog is None and source_run_dir and (source_run_dir / "e2e_test_catalog.json").exists():
        try:
            catalog = json.loads(
                (source_run_dir / "e2e_test_catalog.json").read_text(encoding="utf-8")
            )
        except Exception:
            catalog = None

    cat_index = build_catalog_enrichment_index(catalog)

    target_url = _s(exec_report.get("locked_url") or exec_report.get("target_url"))
    wb_id = _s(workbook_id) or _s(exec_report.get("workbook_id")) or _s(_g(catalog, "workbook_id"))
    ui_var = _s(ui_variant) or _s(exec_report.get("ui_variant_fingerprint")) or _s(_g(catalog, "ui_variant_fingerprint"))
    display_app_name, app_slug = derive_client_and_app_label(app_name, target_url, wb_id)

    journey_results = exec_report.get("journey_results") or []
    executed_tabs = list(dict.fromkeys(_s(jr.get("tab")) for jr in journey_results if _s(jr.get("tab"))))

    scope_parts: List[str] = []
    if _s(tab_filter) and _s(tab_filter).lower() != "all":
        scope_parts.append(_slug(tab_filter, 22))
    elif len(executed_tabs) == 1:
        scope_parts.append(_slug(executed_tabs[0], 22))
    elif len(executed_tabs) > 1:
        scope_parts.append(f"{len(executed_tabs)}Tabs")

    if _s(grid_filter):
        scope_parts.append(_slug(grid_filter, 22))

    scope_slug = "_".join([p for p in scope_parts if p])
    ts_str = datetime.now().strftime("%Y%m%d_%H%M%S")

    if existing_report_dir and existing_excel_path:
        report_dir = existing_report_dir
        excel_path = existing_excel_path
    else:
        folder_name = f"{app_slug}_{scope_slug}_{ts_str}" if scope_slug else f"{app_slug}_{ts_str}"
        report_dir = (base_reports_root / folder_name).resolve()
        report_dir.mkdir(parents=True, exist_ok=True)
        file_name = (
            f"SEAL_Test_Summary_{app_slug}_{scope_slug}_{ts_str}.xlsx"
            if scope_slug
            else f"SEAL_Test_Summary_{app_slug}_{ts_str}.xlsx"
        )
        excel_path = report_dir / file_name

    # Collect & enrich rows
    all_step_rows: List[Dict[str, Any]] = []
    all_formula_rows: List[Dict[str, Any]] = []
    tab_stats: Dict[str, Dict[str, Any]] = {}
    comp_stats: Dict[Tuple[str, str, str], Dict[str, Any]] = {}

    for jr in journey_results:
        t_name = _s(jr.get("tab")) or "Workspace"
        j_id = _s(jr.get("journey_id"))
        j_meta = cat_index["journeys_by_id"].get(j_id, {})
        j_title = _s(jr.get("journey_title")) or _s(j_meta.get("journey_title")) or j_id

        t_entry = tab_stats.setdefault(
            t_name,
            {"journeys": 0, "steps_total": 0, "steps_passed": 0, "steps_failed": 0, "elapsed_sec": 0.0},
        )
        t_entry["journeys"] += 1

        for st in jr.get("steps") or []:
            sid = _s(st.get("step_id"))
            st_meta = cat_index["steps_by_id"].get(sid, {})
            passed = bool(st.get("passed"))
            el = float(st.get("elapsed_sec") or 0.0)
            prim_raw = _s(st.get("action_primitive"))
            raw_target = _s(st.get("target_entity")) or t_name
            raw_title = _s(st.get("step_title")) or _s(st_meta.get("step_title"))
            why_tested = _s(st_meta.get("causal_reasoning")) or _s(j_meta.get("why_exists")) or "Verifies application behavior and data integrity."

            comp_type, clean_comp_name, qa_action_label = resolve_qa_component_and_action(
                prim_raw, raw_target, t_name, raw_title
            )
            clean_title = clean_technical_jargon_for_qa(raw_title)
            clean_outcome = clean_technical_jargon_for_qa(_s(st.get("details")))

            t_entry["steps_total"] += 1
            t_entry["elapsed_sec"] += el
            if passed:
                t_entry["steps_passed"] += 1
            else:
                t_entry["steps_failed"] += 1

            c_key = (t_name, comp_type, clean_comp_name)
            c_entry = comp_stats.setdefault(
                c_key,
                {
                    "tab": t_name,
                    "comp_type": comp_type,
                    "comp_name": clean_comp_name,
                    "qa_actions": [],
                    "steps_total": 0,
                    "steps_passed": 0,
                    "steps_failed": 0,
                },
            )
            c_entry["steps_total"] += 1
            if passed:
                c_entry["steps_passed"] += 1
            else:
                c_entry["steps_failed"] += 1
            if qa_action_label not in c_entry["qa_actions"]:
                c_entry["qa_actions"].append(qa_action_label)

            # Extract any Data Science formulas verified in this step
            raw_details = _s(st.get("details"))
            if "Formulas:" in raw_details:
                m_flist = re.search(r"Formulas:\s*(\[.*\])$", raw_details)
                if m_flist:
                    for t1, t2 in re.findall(r"'([^']+)'|\"([^\"]+)\"", m_flist.group(1)):
                        f_str = (t1 or t2).strip()
                        if not f_str or "No formulas attached" in f_str:
                            continue
                        m_fid = re.match(r"^([A-Za-z0-9_]+)\s*(?:\(([^)]*)\)|:\s*(.+))$", f_str)
                        if m_fid:
                            fid = m_fid.group(1)
                            meta_part = m_fid.group(2) or m_fid.group(3) or f_str
                            m_neg = re.search(r"NegViolations=(\d+)", meta_part)
                            neg_v = int(m_neg.group(1)) if m_neg else 0
                            m_rows = re.search(r"Rows=(\d+)|on\s+(\d+)\s+live\s+rows", meta_part)
                            r_cnt = (m_rows.group(1) or m_rows.group(2)) if m_rows else "Live"
                            f_cat = cat_index["formulas_by_id"].get(fid, {})
                            all_formula_rows.append(
                                {
                                    "tab": t_name,
                                    "grid_name": _s(f_cat.get("target_grid")) or clean_comp_name,
                                    "formula_name": _s(f_cat.get("formula_name")) or fid.replace("_", " ").title(),
                                    "expression": _s(f_cat.get("expression")) or meta_part,
                                    "rationale": _s(f_cat.get("rationale")) or "Retail Demand Planning mathematical invariant.",
                                    "rows_checked": r_cnt,
                                    "neg_violations": neg_v,
                                    "status": "PASS" if (passed and neg_v == 0) else "FAIL",
                                }
                            )

            shots = st.get("screenshots") or {}
            all_step_rows.append(
                {
                    "seq": len(all_step_rows) + 1,
                    "tab": t_name,
                    "journey_title": j_title,
                    "step_number": st.get("step_number", 1),
                    "comp_type": comp_type,
                    "comp_name": clean_comp_name,
                    "qa_action": qa_action_label,
                    "step_title": clean_title,
                    "why_tested": why_tested,
                    "outcome": clean_outcome,
                    "status": "PASS" if passed else "FAIL",
                    "elapsed_sec": round(el, 2),
                    "pre_shot_file": resolve_screenshot_file(_s(shots.get("pre_action")), source_run_dir, report_dir),
                    "intent_shot_file": resolve_screenshot_file(_s(shots.get("intent_highlight")), source_run_dir, report_dir),
                    "post_shot_file": resolve_screenshot_file(_s(shots.get("post_action")), source_run_dir, report_dir),
                }
            )

    # ── BUILD OPENPYXL WORKBOOK ──
    wb = Workbook()

    navy_header_fill = PatternFill(start_color="1E293B", end_color="1E293B", fill_type="solid")
    sub_header_fill = PatternFill(start_color="334155", end_color="334155", fill_type="solid")
    zebra_fill = PatternFill(start_color="F8FAFC", end_color="F8FAFC", fill_type="solid")
    white_fill = PatternFill(start_color="FFFFFF", end_color="FFFFFF", fill_type="solid")
    pass_fill = PatternFill(start_color="DCFCE7", end_color="DCFCE7", fill_type="solid")
    fail_fill = PatternFill(start_color="FEE2E2", end_color="FEE2E2", fill_type="solid")
    meta_key_fill = PatternFill(start_color="F1F5F9", end_color="F1F5F9", fill_type="solid")

    title_font = Font(name="Calibri", size=15, bold=True, color="FFFFFF")
    tbl_header_font = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
    bold_font = Font(name="Calibri", size=10, bold=True, color="0F172A")
    reg_font = Font(name="Calibri", size=10, bold=False, color="1E293B")
    pass_font = Font(name="Calibri", size=10, bold=True, color="166534")
    fail_font = Font(name="Calibri", size=10, bold=True, color="991B1B")

    thin_side = Side(border_style="thin", color="CBD5E1")
    grid_border = Border(left=thin_side, right=thin_side, top=thin_side, bottom=thin_side)

    def _style_status_cell(cell: Any, status_str: str) -> None:
        cell.alignment = Alignment(horizontal="center", vertical="center")
        if status_str.upper() == "PASS":
            cell.fill = pass_fill
            cell.font = pass_font
        else:
            cell.fill = fail_fill
            cell.font = fail_font

    # ==========================================================================
    # SHEET 1: EXECUTIVE SUMMARY (CLEAN QA-READABLE COMPONENT ROLLUP)
    # ==========================================================================
    ws_exec = wb.active
    ws_exec.title = "Executive_Summary"
    ws_exec.views.sheetView[0].showGridLines = True

    ws_exec.merge_cells("A1:H1")
    ws_exec["A1"] = f"SEAL v2 — Automated QA Test Execution Summary ({display_app_name})"
    ws_exec["A1"].fill = navy_header_fill
    ws_exec["A1"].font = title_font
    ws_exec["A1"].alignment = Alignment(horizontal="left", vertical="center", indent=1)
    ws_exec.row_dimensions[1].height = 32

    total_steps = len(all_step_rows)
    passed_steps = sum(1 for r in all_step_rows if r["status"] == "PASS")
    failed_steps = total_steps - passed_steps
    pass_rate = round((passed_steps / max(1, total_steps)) * 100.0, 1)
    total_duration = round(sum(r["elapsed_sec"] for r in all_step_rows), 1)
    overall_status = "PASS" if (total_steps > 0 and failed_steps == 0) else ("FAIL" if failed_steps > 0 else "IN_PROGRESS")

    meta_rows = [
        ("Application Name", display_app_name, "Overall Test Run Result", overall_status),
        ("Target Application URL", target_url, "Total Test Steps Executed", total_steps),
        ("Workbook ID", wb_id or "Auto-Detected", "Test Steps Passed", passed_steps),
        ("Audited Workspace Tabs", ", ".join(executed_tabs) or "None", "Test Steps Failed", failed_steps),
        ("Executed At (UTC)", _s(exec_report.get("executed_at")), "Overall Pass Rate (%)", f"{pass_rate}%"),
        ("Business Math Rules Checked", len(all_formula_rows), "Total Execution Time", f"{total_duration} sec"),
    ]

    row_cursor = 3
    for k1, v1, k2, v2 in meta_rows:
        ws_exec.cell(row=row_cursor, column=1, value=k1).fill = meta_key_fill
        ws_exec.cell(row=row_cursor, column=1).font = bold_font
        ws_exec.merge_cells(start_row=row_cursor, start_column=2, end_row=row_cursor, end_column=4)
        ws_exec.cell(row=row_cursor, column=2, value=v1).font = reg_font

        ws_exec.cell(row=row_cursor, column=5, value=k2).fill = meta_key_fill
        ws_exec.cell(row=row_cursor, column=5).font = bold_font
        ws_exec.merge_cells(start_row=row_cursor, start_column=6, end_row=row_cursor, end_column=8)
        c_v2 = ws_exec.cell(row=row_cursor, column=6, value=v2)
        if k2 == "Overall Test Run Result":
            _style_status_cell(c_v2, "PASS" if overall_status == "PASS" else "FAIL")
        else:
            c_v2.font = bold_font
            c_v2.alignment = Alignment(horizontal="left", vertical="center")

        for col_i in range(1, 9):
            ws_exec.cell(row=row_cursor, column=col_i).border = grid_border
        ws_exec.row_dimensions[row_cursor].height = 21
        row_cursor += 1

    # Section 1: Workspace Tab Summary
    row_cursor += 2
    ws_exec.merge_cells(start_row=row_cursor, start_column=1, end_row=row_cursor, end_column=8)
    ws_exec.cell(row=row_cursor, column=1, value="1. Workspace Tab Pass / Fail Summary").fill = sub_header_fill
    ws_exec.cell(row=row_cursor, column=1).font = tbl_header_font
    ws_exec.row_dimensions[row_cursor].height = 24
    row_cursor += 1

    tab_headers = [
        "Workspace Tab",
        "Test Journeys Executed",
        "Total Steps",
        "Steps Passed",
        "Steps Failed",
        "Pass Rate (%)",
        "Duration (sec)",
        "Tab Result",
    ]
    for c_idx, h_text in enumerate(tab_headers, start=1):
        c = ws_exec.cell(row=row_cursor, column=c_idx, value=h_text)
        c.fill = navy_header_fill
        c.font = tbl_header_font
        c.alignment = Alignment(horizontal="center" if c_idx > 1 else "left", vertical="center")
        c.border = grid_border
    ws_exec.row_dimensions[row_cursor].height = 22
    row_cursor += 1

    for idx_t, (t_name, st_d) in enumerate(tab_stats.items()):
        t_tot = st_d["steps_total"]
        t_pas = st_d["steps_passed"]
        t_fal = st_d["steps_failed"]
        t_rate = round((t_pas / max(1, t_tot)) * 100.0, 1)
        t_status = "PASS" if (t_tot > 0 and t_fal == 0) else "FAIL"
        vals = [t_name, st_d["journeys"], t_tot, t_pas, t_fal, f"{t_rate}%", round(st_d["elapsed_sec"], 1), t_status]
        fill_to_use = zebra_fill if idx_t % 2 == 1 else white_fill
        for c_idx, val in enumerate(vals, start=1):
            cell = ws_exec.cell(row=row_cursor, column=c_idx, value=val)
            cell.border = grid_border
            if c_idx == 8:
                _style_status_cell(cell, t_status)
            else:
                cell.fill = fill_to_use
                cell.font = bold_font if c_idx == 1 else reg_font
                cell.alignment = Alignment(horizontal="left" if c_idx == 1 else "center", vertical="center")
        ws_exec.row_dimensions[row_cursor].height = 20
        row_cursor += 1

    # Section 2: Clean UI Component & Grid-Level Breakdown (No Raw Enums, No Dimension-as-Grid Confusion!)
    row_cursor += 2
    ws_exec.merge_cells(start_row=row_cursor, start_column=1, end_row=row_cursor, end_column=8)
    ws_exec.cell(
        row=row_cursor,
        column=1,
        value="2. UI Component & Grid-Level Pass / Fail Breakdown",
    ).fill = sub_header_fill
    ws_exec.cell(row=row_cursor, column=1).font = tbl_header_font
    ws_exec.row_dimensions[row_cursor].height = 24
    row_cursor += 1

    comp_headers = [
        "Workspace Tab",
        "Component Type",
        "Component / Grid Name",
        "QA Capabilities Verified",
        "Steps Run",
        "Steps Passed",
        "Steps Failed",
        "Component Result",
    ]
    for c_idx, h_text in enumerate(comp_headers, start=1):
        c = ws_exec.cell(row=row_cursor, column=c_idx, value=h_text)
        c.fill = navy_header_fill
        c.font = tbl_header_font
        c.alignment = Alignment(horizontal="center" if c_idx >= 5 else "left", vertical="center")
        c.border = grid_border
    ws_exec.row_dimensions[row_cursor].height = 22
    row_cursor += 1

    for idx_c, c_d in enumerate(comp_stats.values()):
        c_status = "PASS" if (c_d["steps_total"] > 0 and c_d["steps_failed"] == 0) else "FAIL"
        vals = [
            c_d["tab"],
            c_d["comp_type"],
            c_d["comp_name"],
            " • ".join(c_d["qa_actions"]),
            c_d["steps_total"],
            c_d["steps_passed"],
            c_d["steps_failed"],
            c_status,
        ]
        fill_to_use = zebra_fill if idx_c % 2 == 1 else white_fill
        for c_idx, val in enumerate(vals, start=1):
            cell = ws_exec.cell(row=row_cursor, column=c_idx, value=val)
            cell.border = grid_border
            if c_idx == 8:
                _style_status_cell(cell, c_status)
            else:
                cell.fill = fill_to_use
                cell.font = bold_font if c_idx in (1, 3) else reg_font
                cell.alignment = Alignment(
                    horizontal="left" if c_idx <= 4 else "center",
                    vertical="center",
                    wrap_text=(c_idx == 4),
                )
        ws_exec.row_dimensions[row_cursor].height = 24
        row_cursor += 1

    exec_col_widths = {1: 18, 2: 24, 3: 28, 4: 54, 5: 14, 6: 14, 7: 14, 8: 18}
    for c_i, w_val in exec_col_widths.items():
        ws_exec.column_dimensions[get_column_letter(c_i)].width = w_val

    # ==========================================================================
    # SHEET 2: E2E TEST STEPS & EMBEDDED VISUAL EVIDENCE (WITH SCREENSHOTS!)
    # ==========================================================================
    ws_steps = wb.create_sheet(title="Test_Steps_&_Screenshots")
    ws_steps.views.sheetView[0].showGridLines = True
    ws_steps.freeze_panes = "A2"

    step_headers = [
        "Step #",
        "Workspace Tab",
        "Test Scenario / Journey",
        "Component Type",
        "Component / Grid Name",
        "QA Action Type",
        "Test Step Description (What Was Tested)",
        "Analytical Purpose (Why Tested)",
        "Observed Result & Verification",
        "Result",
        "Time (s)",
        "Pre-Action Screenshot",
        "Target Highlight Screenshot",
        "Post-Action Screenshot",
    ]
    for c_idx, h_text in enumerate(step_headers, start=1):
        c = ws_steps.cell(row=1, column=c_idx, value=h_text)
        c.fill = navy_header_fill
        c.font = tbl_header_font
        c.alignment = Alignment(
            horizontal="center" if c_idx in (1, 10, 11, 12, 13, 14) else "left",
            vertical="center",
            wrap_text=True,
        )
        c.border = grid_border
    ws_steps.row_dimensions[1].height = 28

    for idx_s, s_row in enumerate(all_step_rows, start=2):
        fill_to_use = zebra_fill if idx_s % 2 == 1 else white_fill
        vals = [
            s_row["seq"],
            s_row["tab"],
            s_row["journey_title"],
            s_row["comp_type"],
            s_row["comp_name"],
            s_row["qa_action"],
            s_row["step_title"],
            s_row["why_tested"],
            s_row["outcome"],
            s_row["status"],
            s_row["elapsed_sec"],
            "",
            "",
            "",
        ]
        for c_idx, val in enumerate(vals, start=1):
            cell = ws_steps.cell(row=idx_s, column=c_idx, value=val)
            cell.border = grid_border
            if c_idx == 10:
                _style_status_cell(cell, s_row["status"])
            else:
                cell.fill = fill_to_use
                cell.font = bold_font if c_idx in (2, 5, 7) else reg_font
                cell.alignment = Alignment(
                    horizontal="center" if c_idx in (1, 11) else "left",
                    vertical="center",
                    wrap_text=(c_idx in (3, 6, 7, 8, 9)),
                )

        # Embed Pre, Intent, and Post thumbnails directly in columns L, M, N
        has_pre = embed_thumbnail_in_cell(ws_steps, s_row["pre_shot_file"], "L", idx_s)
        has_int = embed_thumbnail_in_cell(ws_steps, s_row["intent_shot_file"], "M", idx_s)
        has_pst = embed_thumbnail_in_cell(ws_steps, s_row["post_shot_file"], "N", idx_s)

        if has_pre or has_int or has_pst:
            ws_steps.row_dimensions[idx_s].height = 108
        else:
            ws_steps.row_dimensions[idx_s].height = 42

    step_col_widths = {
        1: 9,
        2: 16,
        3: 32,
        4: 22,
        5: 24,
        6: 28,
        7: 38,
        8: 42,
        9: 44,
        10: 12,
        11: 11,
        12: 34,
        13: 34,
        14: 34,
    }
    for c_i, w_val in step_col_widths.items():
        ws_steps.column_dimensions[get_column_letter(c_i)].width = w_val
    ws_steps.auto_filter.ref = f"A1:N{max(1, len(all_step_rows) + 1)}"

    # ==========================================================================
    # SHEET 3: BUSINESS MATH & DATA RECONCILIATION RULES
    # ==========================================================================
    ws_ds = wb.create_sheet(title="Business_Math_&_Data_Rules")
    ws_ds.views.sheetView[0].showGridLines = True
    ws_ds.freeze_panes = "A2"

    ds_headers = [
        "#",
        "Workspace Tab",
        "Target Data Grid",
        "Business Rule / Formula Name",
        "Mathematical Relationship Checked",
        "Business Purpose (What Bug This Catches)",
        "Live Rows Checked",
        "Rule Violations",
        "Result",
    ]
    for c_idx, h_text in enumerate(ds_headers, start=1):
        c = ws_ds.cell(row=1, column=c_idx, value=h_text)
        c.fill = navy_header_fill
        c.font = tbl_header_font
        c.alignment = Alignment(horizontal="center" if c_idx in (1, 7, 8, 9) else "left", vertical="center")
        c.border = grid_border
    ws_ds.row_dimensions[1].height = 26

    for idx_d, d_row in enumerate(all_formula_rows, start=2):
        fill_to_use = zebra_fill if idx_d % 2 == 1 else white_fill
        vals = [
            idx_d - 1,
            d_row["tab"],
            d_row["grid_name"],
            d_row["formula_name"],
            d_row["expression"],
            d_row["rationale"],
            d_row["rows_checked"],
            d_row["neg_violations"],
            d_row["status"],
        ]
        for c_idx, val in enumerate(vals, start=1):
            cell = ws_ds.cell(row=idx_d, column=c_idx, value=val)
            cell.border = grid_border
            if c_idx == 9:
                _style_status_cell(cell, d_row["status"])
            else:
                cell.fill = fill_to_use
                cell.font = bold_font if c_idx in (2, 3, 4) else reg_font
                cell.alignment = Alignment(
                    horizontal="center" if c_idx in (1, 7, 8) else "left",
                    vertical="center",
                    wrap_text=(c_idx in (4, 5, 6)),
                )
        ws_ds.row_dimensions[idx_d].height = 32

    ds_col_widths = {1: 8, 2: 16, 3: 24, 4: 36, 5: 42, 6: 50, 7: 18, 8: 16, 9: 14}
    for c_i, w_val in ds_col_widths.items():
        ws_ds.column_dimensions[get_column_letter(c_i)].width = w_val
    ws_ds.auto_filter.ref = f"A1:I{max(1, len(all_formula_rows) + 1)}"

    wb.save(str(excel_path))
    return report_dir, excel_path
