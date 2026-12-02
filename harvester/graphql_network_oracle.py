"""
SEAL v2 — harvester/graphql_network_oracle.py (v2.1 — Exclusive 1:1 Grid-Only 3-Tier Waterfall Resolver)
========================================================================================================
Enforces a strict, mutually-exclusive 1:1 mapping between UI Grids (`MAIN_STANDARD_GRID` and
`TIME_SERIES_GRID` ONLY — never Complex Filters or Charts) and their data GraphQL operations:

  • Exclusive 1:1 Reservation: Once a GraphQL `operation_name` is claimed by a grid in Tier 1,
    Tier 2, or Tier 3 (sorted by highest confidence first), that `operation_name` is reserved and
    cannot be falsely double-assigned to another grid on the same tab.
  • Tier 1 (`TIER_1_OPERATION_NAME_SIMILARITY`):
    Normalizes `operationName` (stripping `fetch_`, `get_`, `_data`, `_grid`, etc.) and compares
    it against the Grid Card Title (`Alerts Summary` <-> `fetch_alerts_summary_data`).
  • Tier 2 (`TIER_2_AG_GRID_COLUMN_AND_MEASURE_SCHEMA`):
    Compares AG Grid API column definitions (`colId`, `field`, `headerName`) and DOM headers
    against the GraphQL request's `aggregatedMeasures`, `dimensionLevels`, and response field keys.
  • Tier 3 (`TIER_3_CELL_DATA_AND_ROW_TOTAL_VERIFICATION`):
    Requires positive Tier-3 evidence (`t3_sc > 0`) matching exact cell values (`dimensionMembers`
    uniqueID / description, `measureValues`, date literals, or `pageInfo.totalRows`).
========================================================================================================
"""

from __future__ import annotations

import difflib
import hashlib
import json
import re
import time
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Set, Tuple

from playwright.async_api import Page, Request, Response


DATE_LITERAL_RE = re.compile(
    r"^(?:\d{4}[-/]\d{2}[-/]\d{2}|\d{1,2}[-/]\d{1,2}[-/]\d{2,4}|\d{4}\s*W\d{1,2}|W\d{1,2}\s*\d{4})(?:\s*\(wk\))?$",
    re.I,
)

NON_GRID_DATA_OP_PATTERNS = re.compile(
    r"(?:^issuer$|^access_token$|expires_in|userconfiguration|auditlog|workbook|defaultfilter|"
    r"preferencedata$|gridpreference|chartpreference|getstatusoptions|getalertsdata|"
    r"geteventdata|getlocationdata|getnameduserdata|filterdata|timedatadashboard)",
    re.I,
)


def normalize_identifier_tokens(text: str) -> Tuple[str, Set[str]]:
    if not text:
        return "", set()
    s = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", str(text))
    s = re.sub(r"[^a-zA-Z0-9]+", " ", s).lower().strip()
    stop_words = {"fetch", "get", "load", "query", "data", "grid", "list", "table", "view", "gql", "da"}
    raw_tokens = [t for t in s.split() if t]
    core_tokens = [t for t in raw_tokens if t not in stop_words]
    if not core_tokens:
        core_tokens = raw_tokens
    return " ".join(core_tokens), set(core_tokens)


def compute_name_similarity(op_name: str, grid_title: str) -> float:
    op_norm, op_tokens = normalize_identifier_tokens(op_name)
    title_norm, title_tokens = normalize_identifier_tokens(grid_title)
    if not op_norm or not title_norm:
        return 0.0
    if op_norm == title_norm:
        return 1.0

    matched_tokens = 0
    for t_tok in title_tokens:
        if any(
            t_tok == o_tok
            or t_tok.rstrip("s") == o_tok.rstrip("s")
            or (len(t_tok) >= 4 and (t_tok in o_tok or o_tok in t_tok))
            for o_tok in op_tokens
        ):
            matched_tokens += 1

    union_len = max(1, len(op_tokens | title_tokens))
    jaccard = matched_tokens / union_len
    seq_ratio = difflib.SequenceMatcher(None, op_norm, title_norm).ratio()
    return round(0.60 * jaccard + 0.40 * seq_ratio, 4)


@dataclass
class CapturedGraphQLOperation:
    capture_id: str
    timestamp: float
    url: str
    operation_name: str
    query_signature_hash: str
    variables: Dict[str, Any]
    query_metadata: Dict[str, Any] = field(default_factory=dict)
    is_grid_data_query: bool = True
    response_row_count: int = 0
    exact_page_info_totals: Set[int] = field(default_factory=set)
    candidate_totals: Set[int] = field(default_factory=set)
    dimension_member_strings: Set[str] = field(default_factory=set)
    leaf_strings: Set[str] = field(default_factory=set)
    date_literals: Set[str] = field(default_factory=set)
    response_field_keys: Set[str] = field(default_factory=set)
    sample_numeric_values: Set[str] = field(default_factory=set)


class GraphQLNetworkOracle:
    """
    Passive Playwright network sniffer & Exclusive 3-Tier 1:1 GraphQL-to-Grid Resolver.
    """

    def __init__(self, page: Page) -> None:
        self.page = page
        self.operations: List[CapturedGraphQLOperation] = []
        self._counter: int = 1
        self._attached: bool = False
        self.in_flight_requests: int = 0
        self.last_network_activity_ts: float = time.time()

    def attach(self) -> None:
        if self._attached:
            return
        self.page.on("request", self._on_request_start)
        self.page.on("requestfinished", self._on_request_end)
        self.page.on("requestfailed", self._on_request_end)
        self.page.on("response", self._on_response)
        self._attached = True

    def _on_request_start(self, req: Request) -> None:
        if req.resource_type in ("xhr", "fetch"):
            self.in_flight_requests += 1
            self.last_network_activity_ts = time.time()

    def _on_request_end(self, req: Request) -> None:
        if req.resource_type in ("xhr", "fetch"):
            self.in_flight_requests = max(0, self.in_flight_requests - 1)
            self.last_network_activity_ts = time.time()

    def start_capture_window(self, label: str = "") -> int:
        return len(self.operations)

    def get_operations_since(self, cursor: int) -> List[CapturedGraphQLOperation]:
        return list(self.operations[cursor:])

    async def _on_response(self, response: Response) -> None:
        try:
            req = response.request
            if req.resource_type not in ("xhr", "fetch"):
                return
            url = response.url
            if any(ext in url.lower() for ext in (".js", ".css", ".png", ".svg", ".woff", ".ico")):
                return
            ctype = (response.headers.get("content-type") or "").lower()
            if "json" not in ctype and "graphql" not in url.lower():
                return

            self.last_network_activity_ts = time.time()
            raw_post = req.post_data
            req_payloads: List[Dict[str, Any]] = []
            if raw_post:
                try:
                    parsed_req = json.loads(raw_post)
                    if isinstance(parsed_req, list):
                        req_payloads = [p for p in parsed_req if isinstance(p, dict)]
                    elif isinstance(parsed_req, dict):
                        req_payloads = [parsed_req]
                except Exception:
                    pass

            resp_json = await response.json()
            resp_items: List[Any] = resp_json if isinstance(resp_json, list) else [resp_json]

            max_len = max(len(req_payloads), len(resp_items))
            for idx in range(max_len):
                req_obj = req_payloads[idx] if idx < len(req_payloads) else (req_payloads[0] if req_payloads else {})
                resp_obj = resp_items[idx] if idx < len(resp_items) else (resp_items[0] if resp_items else {})
                if not isinstance(resp_obj, dict):
                    continue
                op = self._build_captured_operation(url, req_obj, resp_obj)
                if op:
                    self.operations.append(op)
        except Exception:
            pass

    def _classify_is_grid_data_query(
        self,
        op_name: str,
        q_meta: Dict[str, Any],
        exact_totals: Set[int],
        dim_members: Set[str],
        resp_obj: Dict[str, Any],
    ) -> bool:
        if NON_GRID_DATA_OP_PATTERNS.search(op_name or ""):
            return False
        data_root = resp_obj.get("data") if isinstance(resp_obj.get("data"), dict) else resp_obj
        if isinstance(data_root, dict) and "daDataQueryMultiTable" in data_root:
            return True
        if q_meta.get("datatables") or q_meta.get("aggregated_measures") or q_meta.get("dimension_levels"):
            return True
        if exact_totals or dim_members:
            return True
        if op_name.lower().startswith("fetch_") and op_name.lower().endswith("_data"):
            return True
        return False

    def _build_captured_operation(
        self,
        url: str,
        req_obj: Dict[str, Any],
        resp_obj: Dict[str, Any],
    ) -> Optional[CapturedGraphQLOperation]:
        op_name = req_obj.get("operationName") or ""
        query_str = req_obj.get("query") or ""
        variables = req_obj.get("variables") if isinstance(req_obj.get("variables"), dict) else {}

        if not op_name and query_str:
            m = re.search(r"(?:query|mutation)\s+([a-zA-Z0-9_]+)", query_str)
            if m:
                op_name = m.group(1)

        data_root = resp_obj.get("data") if isinstance(resp_obj.get("data"), dict) else resp_obj
        if not op_name and isinstance(data_root, dict) and len(data_root) > 0:
            op_name = f"GQL_{next(iter(data_root.keys()))}"
        if not op_name:
            op_name = url.split("?")[0].rstrip("/").split("/")[-1] or "anonymous_query"

        q_meta = self._extract_da_query_input_metadata(variables)
        sig_basis = f"{op_name}::{query_str[:240]}::{json.dumps(q_meta, sort_keys=True, default=str)}"
        sig_hash = hashlib.md5(sig_basis.encode("utf-8", errors="ignore")).hexdigest()[:12]

        leaf_strings: Set[str] = set()
        dim_member_strings: Set[str] = set()
        date_literals: Set[str] = set()
        field_keys: Set[str] = set()
        exact_page_totals: Set[int] = set()
        candidate_totals: Set[int] = set()
        sample_numerics: Set[str] = set()
        max_row_list_len = 0

        def _walk_da_response(node: Any, depth: int = 0) -> None:
            nonlocal max_row_list_len
            if depth > 11 or node is None:
                return
            if isinstance(node, dict):
                if "totalRows" in node and isinstance(node["totalRows"], int):
                    exact_page_totals.add(node["totalRows"])
                    candidate_totals.add(node["totalRows"])

                if "uniqueID" in node or "description" in node:
                    uid_val = str(node.get("uniqueID") or "").strip()
                    desc_val = str(node.get("description") or "").strip()
                    if uid_val:
                        dim_member_strings.add(uid_val)
                        leaf_strings.add(uid_val)
                    if desc_val:
                        dim_member_strings.add(desc_val)
                        leaf_strings.add(desc_val)
                    if uid_val and desc_val:
                        combined = f"{uid_val}-{desc_val}"
                        dim_member_strings.add(combined)
                        leaf_strings.add(combined)

                if "measureValues" in node:
                    mv = node["measureValues"]
                    if isinstance(mv, list):
                        for item in mv[:25]:
                            if isinstance(item, (int, float, str)):
                                sample_numerics.add(str(item).strip())
                    elif isinstance(mv, dict):
                        for mk, mval in mv.items():
                            field_keys.add(str(mk))
                            if isinstance(mval, (int, float, str)):
                                sample_numerics.add(str(mval).strip())

                for k, v in node.items():
                    if k == "__typename":
                        continue
                    k_str = str(k)
                    field_keys.add(k_str)
                    if DATE_LITERAL_RE.match(k_str):
                        date_literals.add(re.sub(r"\s*\(wk\)", "", k_str, flags=re.I).strip())
                    if isinstance(v, int) and v >= 0 and re.search(r"(?:total|count|records|rows)", k_str, re.I):
                        candidate_totals.add(v)
                    _walk_da_response(v, depth + 1)

            elif isinstance(node, list):
                if len(node) > max_row_list_len and all(isinstance(x, dict) for x in node[:5]):
                    max_row_list_len = len(node)
                for item in node[:80]:
                    _walk_da_response(item, depth + 1)

            elif isinstance(node, str):
                s = node.strip()
                if not s or len(s) > 90:
                    return
                if DATE_LITERAL_RE.match(s):
                    date_literals.add(re.sub(r"\s*\(wk\)", "", s, flags=re.I).strip())
                elif len(leaf_strings) < 200:
                    leaf_strings.add(s)

        _walk_da_response(data_root)

        for m_name in q_meta.get("aggregated_measures") or []:
            field_keys.add(str(m_name))
        for d_lvl in q_meta.get("dimension_levels") or []:
            field_keys.add(str(d_lvl))

        is_grid_op = self._classify_is_grid_data_query(
            op_name, q_meta, exact_page_totals, dim_member_strings, resp_obj
        )

        cap_id = f"gql_{self._counter}"
        self._counter += 1

        return CapturedGraphQLOperation(
            capture_id=cap_id,
            timestamp=time.time(),
            url=url,
            operation_name=op_name,
            query_signature_hash=sig_hash,
            variables=variables,
            query_metadata=q_meta,
            is_grid_data_query=is_grid_op,
            response_row_count=max_row_list_len,
            exact_page_info_totals=exact_page_totals,
            candidate_totals=candidate_totals,
            dimension_member_strings=dim_member_strings,
            leaf_strings=leaf_strings,
            date_literals=date_literals,
            response_field_keys=field_keys,
            sample_numeric_values=sample_numerics,
        )

    @staticmethod
    def _extract_da_query_input_metadata(variables: Dict[str, Any]) -> Dict[str, Any]:
        q = variables.get("query")
        if isinstance(q, list) and q and isinstance(q[0], dict):
            q = q[0]
        if not isinstance(q, dict):
            q = variables

        datatables = q.get("datatable") if isinstance(q.get("datatable"), list) else []
        dim_levels = q.get("dimensionLevels") if isinstance(q.get("dimensionLevels"), list) else []
        agg_measures = q.get("aggregatedMeasures") if isinstance(q.get("aggregatedMeasures"), list) else []

        dim_filters_summary = []
        scope = q.get("scope") if isinstance(q.get("scope"), dict) else {}
        for df in (scope.get("dimensionFilters") or []):
            if isinstance(df, dict):
                col = df.get("dimensionColumnName")
                and_clauses = df.get("and") or []
                for cl in and_clauses:
                    if isinstance(cl, dict):
                        dim_filters_summary.append({
                            "dimension": col,
                            "level": cl.get("dimensionLevelColumnName"),
                            "operator": cl.get("cmpOperator"),
                            "values": (cl.get("values") or [])[:5],
                        })

        return {
            "dataset_id": q.get("datasetID"),
            "workbook_id": q.get("workbookId"),
            "template_id": q.get("templateId"),
            "datatables": datatables,
            "dimension_levels": dim_levels,
            "aggregated_measures": agg_measures[:40],
            "dimension_filters": dim_filters_summary,
        }

    # ==========================================================================
    # EXCLUSIVE 3-TIER 1:1 WATERFALL RESOLVER (GRIDS ONLY)
    # ==========================================================================
    def bind_operations_to_sections(
        self,
        ops: List[CapturedGraphQLOperation],
        sections: List[Dict[str, Any]],
    ) -> Dict[str, List[Dict[str, Any]]]:
        """
        Maps ONLY `MAIN_STANDARD_GRID` and `TIME_SERIES_GRID` sections to their
        undisputed, mutually-exclusive 1:1 GraphQL data operation:
          Pass 1 (Tier 1): Locks grids with high-confidence `operationName` <-> `grid_title`
                           similarity and removes claimed operations from the pool.
          Pass 2 (Tier 2): Matches remaining grids against unclaimed operations via AG Grid
                           Column API (`colId`, `field`, `headerName`) & measure schema.
          Pass 3 (Tier 3): Matches remaining grids against unclaimed operations via positive
                           cell/row-total/date-header evidence (`t3_sc > 0`).
        """
        grid_sections = [
            s for s in sections
            if s.get("entity_archetype") in ("MAIN_STANDARD_GRID", "TIME_SERIES_GRID")
            and (s.get("network_fingerprint") or {})
        ]
        data_ops = [op for op in ops if op.is_grid_data_query]

        latest_by_op_name: Dict[str, CapturedGraphQLOperation] = {}
        for op in data_ops:
            latest_by_op_name[op.operation_name] = op
        candidate_ops = list(latest_by_op_name.values())

        bindings: Dict[str, List[Dict[str, Any]]] = {}
        if not grid_sections or not candidate_ops:
            return bindings

        claimed_op_names: Set[str] = set()
        unmatched_grids: List[Dict[str, Any]] = []

        # ----------------------------------------------------------------------
        # PASS 1 (TIER 1): Operation Name Similarity (Sorted Highest First)
        # ----------------------------------------------------------------------
        t1_proposals: List[Tuple[float, float, Dict[str, Any], CapturedGraphQLOperation]] = []
        for grid_sec in grid_sections:
            grid_title = grid_sec.get("title") or grid_sec.get("raw_title") or ""
            scores = [
                (compute_name_similarity(op.operation_name, grid_title), op)
                for op in candidate_ops
            ]
            scores.sort(key=lambda x: x[0], reverse=True)
            best_sim, best_op = scores[0]
            runner_up = scores[1][0] if len(scores) > 1 else 0.0
            t1_proposals.append((best_sim, best_sim - runner_up, grid_sec, best_op))

        t1_proposals.sort(key=lambda x: (x[0], x[1]), reverse=True)

        for best_sim, margin, grid_sec, best_op in t1_proposals:
            grid_title = grid_sec.get("title") or grid_sec.get("raw_title") or ""
            if (
                best_op.operation_name not in claimed_op_names
                and best_sim >= 0.72
                and margin >= 0.15
            ):
                claimed_op_names.add(best_op.operation_name)
                bindings[grid_title] = [
                    self._format_1to1_binding(
                        best_op,
                        resolution_tier="TIER_1_OPERATION_NAME_SIMILARITY",
                        confidence_score=round(best_sim * 100, 1),
                        evidence=[
                            f"operationName='{best_op.operation_name}' matched grid title '{grid_title}' (similarity={best_sim:.2f})"
                        ],
                    )
                ]
            else:
                unmatched_grids.append(grid_sec)

        # ----------------------------------------------------------------------
        # PASS 2 (TIER 2): AG Grid Column & Measure Schema on Unclaimed Ops
        # ----------------------------------------------------------------------
        still_unmatched: List[Dict[str, Any]] = []
        for grid_sec in unmatched_grids:
            avail_ops = [op for op in candidate_ops if op.operation_name not in claimed_op_names]
            if not avail_ops:
                still_unmatched.append(grid_sec)
                continue

            grid_title = grid_sec.get("title") or grid_sec.get("raw_title") or ""
            fp = grid_sec.get("network_fingerprint") or {}

            tier2_scores: List[Tuple[float, float, List[str], CapturedGraphQLOperation]] = []
            for op in avail_ops:
                t1_sim = compute_name_similarity(op.operation_name, grid_title)
                t2_score, t2_ev = self._score_tier2_column_schema(op, fp)
                combined_t12 = round(t1_sim * 35.0 + t2_score, 2)
                tier2_scores.append((combined_t12, t2_score, t2_ev, op))
            tier2_scores.sort(key=lambda x: x[0], reverse=True)

            best_t12, best_t2_raw, best_t2_ev, best_t2_op = tier2_scores[0]
            runner_up_t12 = tier2_scores[1][0] if len(tier2_scores) > 1 else 0.0

            if best_t12 >= 45.0 and best_t2_raw >= 25.0 and (best_t12 - runner_up_t12) >= 12.0:
                claimed_op_names.add(best_t2_op.operation_name)
                bindings[grid_title] = [
                    self._format_1to1_binding(
                        best_t2_op,
                        resolution_tier="TIER_2_AG_GRID_COLUMN_AND_MEASURE_SCHEMA",
                        confidence_score=best_t12,
                        evidence=best_t2_ev,
                    )
                ]
            else:
                still_unmatched.append(grid_sec)

        # ----------------------------------------------------------------------
        # PASS 3 (TIER 3): Cell Data, Date Headers & Row Total Verification
        # ----------------------------------------------------------------------
        for grid_sec in still_unmatched:
            avail_ops = [op for op in candidate_ops if op.operation_name not in claimed_op_names]
            if not avail_ops:
                continue

            grid_title = grid_sec.get("title") or grid_sec.get("raw_title") or ""
            fp = grid_sec.get("network_fingerprint") or {}

            tier3_scores: List[Tuple[float, float, List[str], CapturedGraphQLOperation]] = []
            for op in avail_ops:
                t1_sim = compute_name_similarity(op.operation_name, grid_title)
                t2_sc, t2_ev = self._score_tier2_column_schema(op, fp)
                t3_sc, t3_ev = self._score_tier3_cell_data(op, fp)
                total_sc = round(t1_sim * 35.0 + t2_sc + t3_sc, 2)
                tier3_scores.append((total_sc, t3_sc, t2_ev + t3_ev, op))
            tier3_scores.sort(key=lambda x: x[0], reverse=True)

            best_total_sc, best_t3_raw, best_ev, best_op = tier3_scores[0]
            # Strict guard: Require positive Tier-3 cell/row-total/date evidence (`best_t3_raw > 0`)
            if best_total_sc >= 35.0 and best_t3_raw > 0.0:
                claimed_op_names.add(best_op.operation_name)
                bindings[grid_title] = [
                    self._format_1to1_binding(
                        best_op,
                        resolution_tier="TIER_3_CELL_DATA_AND_ROW_TOTAL_VERIFICATION",
                        confidence_score=best_total_sc,
                        evidence=best_ev[:5],
                    )
                ]

        return bindings

    @staticmethod
    def _score_tier2_column_schema(
        op: CapturedGraphQLOperation,
        fp: Dict[str, Any],
    ) -> Tuple[float, List[str]]:
        score = 0.0
        evidence: List[str] = []

        grid_col_ids = {str(c).lower() for c in (fp.get("col_ids") or []) if c}
        grid_headers = {str(h).lower() for h in (fp.get("column_headers") or []) if h}
        api_cols = fp.get("ag_grid_api_columns") or []
        for ac in api_cols:
            if ac.get("col_id"):
                grid_col_ids.add(str(ac["col_id"]).lower())
            if ac.get("field"):
                grid_col_ids.add(str(ac["field"]).lower())
            if ac.get("header_name"):
                grid_headers.add(str(ac["header_name"]).lower())

        req_measures = {str(m).lower() for m in (op.query_metadata.get("aggregated_measures") or [])}
        req_dims = {str(d).lower() for d in (op.query_metadata.get("dimension_levels") or [])}
        resp_keys = {str(k).lower() for k in op.response_field_keys}
        all_op_cols = req_measures | req_dims | resp_keys

        exact_col_matches = grid_col_ids & all_op_cols
        if exact_col_matches:
            pts = min(55.0, len(exact_col_matches) * 12.0)
            score += pts
            evidence.append(f"matched {len(exact_col_matches)} AG Grid colId/field(s): {list(exact_col_matches)[:4]}")

        header_token_hits = 0
        for h in grid_headers:
            _, h_toks = normalize_identifier_tokens(h)
            if not h_toks:
                continue
            for m in req_measures | resp_keys:
                _, m_toks = normalize_identifier_tokens(m)
                if h_toks and len(h_toks & m_toks) >= max(1, len(h_toks) - 1):
                    header_token_hits += 1
                    break
        if header_token_hits > 0:
            pts = min(35.0, header_token_hits * 7.0)
            score += pts
            evidence.append(f"matched {header_token_hits} column header token schema(s)")

        return score, evidence

    @staticmethod
    def _score_tier3_cell_data(
        op: CapturedGraphQLOperation,
        fp: Dict[str, Any],
    ) -> Tuple[float, List[str]]:
        score = 0.0
        evidence: List[str] = []

        pag_total = fp.get("pagination_total")
        if isinstance(pag_total, int) and pag_total > 0:
            if pag_total in op.exact_page_info_totals:
                score += 50.0
                evidence.append(f"exact pageInfo.totalRows == {pag_total}")
            elif pag_total in op.candidate_totals:
                score += 25.0
                evidence.append(f"candidate total == {pag_total}")

        pinned_labels = [str(x).strip() for x in (fp.get("pinned_left_entity_or_metric_labels") or []) if x]
        dim_pool_low = {s.lower() for s in op.dimension_member_strings}
        leaf_pool_low = {s.lower() for s in op.leaf_strings}

        dim_hits = []
        for lbl in pinned_labels:
            l_low = lbl.lower()
            code_part = l_low.split("-")[0].strip()
            if l_low in dim_pool_low or (len(code_part) >= 3 and code_part in dim_pool_low) or l_low in leaf_pool_low:
                dim_hits.append(lbl)
        if dim_hits:
            pts = min(55.0, len(dim_hits) * 14.0)
            score += pts
            evidence.append(f"matched {len(dim_hits)} row entity/metric value(s): {dim_hits[:3]}")

        date_headers = [str(d).strip() for d in (fp.get("date_headers") or []) if d]
        if date_headers and op.date_literals:
            date_hits = [d for d in date_headers if d in op.date_literals]
            if date_hits:
                pts = min(45.0, len(date_hits) * 9.0)
                score += pts
                evidence.append(f"matched {len(date_hits)} temporal date column(s)")

        return score, evidence

    @staticmethod
    def _format_1to1_binding(
        op: CapturedGraphQLOperation,
        resolution_tier: str,
        confidence_score: float,
        evidence: List[str],
    ) -> Dict[str, Any]:
        return {
            "capture_id": op.capture_id,
            "operation_name": op.operation_name,
            "resolution_tier": resolution_tier,
            "query_signature_hash": op.query_signature_hash,
            "confidence_score": confidence_score,
            "evidence": evidence,
            "query_metadata": op.query_metadata,
            "response_row_count": op.response_row_count,
            "page_info_total_rows": list(op.exact_page_info_totals),
        }
