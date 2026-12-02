# engine/context_hub.py
import os
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import List, Dict, Any, Optional

from engine.schemas import (
    ExplorationPlanDocument,
    ExplorationPhaseStep,
    SectionHint,
    BusinessLogicRule,
)

WORKSPACES_ROOT = Path("./workspaces")


class WorkspaceContextHub:
    def __init__(self, client_id: Optional[str] = None):
        self.client_id = (client_id or os.getenv("CLIENT_ID", "shopbop")).strip().lower()
        self.universal_dir = WORKSPACES_ROOT / "_universal_da_kb"
        self.client_dir = WORKSPACES_ROOT / self.client_id

        self.raw_excel_dir = self.client_dir / "raw_inputs" / "excel_test_cases"
        self.raw_screenshots_dir = self.client_dir / "raw_inputs" / "screenshots"
        self.raw_docs_dir = self.client_dir / "raw_inputs" / "docs_and_scripts"
        self.compiled_plan_dir = self.client_dir / "compiled_plan"

        self.outputs_dir = self.client_dir / "outputs"
        self.auth_profile_dir = self.outputs_dir / "auth_profile"
        self.shots_dir = self.outputs_dir / "shots"
        self.generated_tests_dir = self.outputs_dir / "generated_tests"
        self.kb_output_path = self.outputs_dir / "knowledge_base.json"

        self._ensure_workspace_directories()

        self.universal_plan_path = self.universal_dir / "da_playbook.json"
        self.client_plan_path = self.compiled_plan_dir / "exploration_plan.json"

        self._seed_default_plans_if_missing()
        self.universal_plan = ExplorationPlanDocument.model_validate_json(
            self.universal_plan_path.read_text(encoding="utf-8")
        )
        self.client_plan = ExplorationPlanDocument.model_validate_json(
            self.client_plan_path.read_text(encoding="utf-8")
        )

    def _ensure_workspace_directories(self):
        for d in (
            self.universal_dir,
            self.raw_excel_dir,
            self.raw_screenshots_dir,
            self.raw_docs_dir,
            self.compiled_plan_dir,
            self.outputs_dir,
            self.auth_profile_dir,
            self.shots_dir,
            self.generated_tests_dir,
        ):
            d.mkdir(parents=True, exist_ok=True)

    def save_client_plan(self):
        self.client_plan_path.write_text(
            self.client_plan.model_dump_json(indent=2), encoding="utf-8"
        )

    def get_active_steps(self) -> List[ExplorationPhaseStep]:
        steps = self.client_plan.exploration_steps or self.universal_plan.exploration_steps
        return sorted(steps, key=lambda s: s.step_order)

    def get_merged_section_hints(self, section_ids: Optional[List[str]] = None, screen_or_section: str = "") -> List[SectionHint]:
        by_id: Dict[str, SectionHint] = {}
        for h in self.universal_plan.section_hints:
            by_id[h.section_id] = h
        for h in self.client_plan.section_hints:
            by_id[h.section_id] = h
        all_hints = list(by_id.values())
        if section_ids:
            id_set = {s.lower() for s in section_ids}
            filtered = [h for h in all_hints if h.section_id.lower() in id_set]
            if filtered:
                return filtered
        if screen_or_section:
            q = screen_or_section.lower()
            return [
                h for h in all_hints
                if h.expected_location_or_tab.lower() in ("any", "global")
                or h.section_name.lower() in q
                or q in h.section_name.lower()
                or q in h.expected_location_or_tab.lower()
            ]
        return all_hints

    def get_merged_business_rules(self, rule_ids: Optional[List[str]] = None) -> List[BusinessLogicRule]:
        by_id: Dict[str, BusinessLogicRule] = {}
        for r in self.universal_plan.business_logic_rules:
            by_id[r.rule_id] = r
        for r in self.client_plan.business_logic_rules:
            by_id[r.rule_id] = r
        rules = list(by_id.values())
        if rule_ids:
            rset = {rid.lower() for rid in rule_ids}
            filtered = [r for r in rules if r.rule_id.lower() in rset]
            if filtered:
                return filtered
        return rules

    def get_mutative_keywords(self, screen_or_section: str = "") -> List[str]:
        hints = self.get_merged_section_hints(screen_or_section=screen_or_section)
        kws = set()
        for h in hints:
            for k in h.mutative_action_keywords:
                kws.add(k.lower().strip())
        return sorted(kws)

    def get_merged_prompt_context(self, stage_key: str, screen_or_section: str = "") -> str:
        lines = [f"=== WORKSPACE CONTEXT (Client: {self.client_id.upper()} | Family: Demand Analysis) ==="]

        steps = self.get_active_steps()
        lines.append("Exploration Plan Steps:")
        for s in steps:
            prefix = "👉 [ACTIVE STEP]" if (stage_key.lower() in s.phase_id.lower() or stage_key.lower() in s.phase_archetype.lower()) else "  "
            lines.append(f"  {prefix} Step {s.step_order} [{s.phase_archetype}] ({s.title}): {s.directive}")

        vocab = sorted(set(self.universal_plan.domain_keywords) | set(self.client_plan.domain_keywords))
        ignored = sorted(set(self.universal_plan.ignored_boilerplate_keywords) | set(self.client_plan.ignored_boilerplate_keywords))
        lines.append(f"\nKnown Domain Vocabulary (Use verbatim UI text; never hallucinate absent items): {vocab}")
        lines.append(f"Boilerplate Chrome to Ignore: {ignored}")

        matching_hints = self.get_merged_section_hints(screen_or_section=screen_or_section)
        if matching_hints:
            lines.append("\nPlan-Defined Section Hints & Trigger Directives:")
            for h in matching_hints:
                lines.append(
                    f"  • [{h.section_id} | {h.section_name}] (Scope={h.scope_type}, Location={h.expected_location_or_tab}): "
                    f"Features={h.expected_features} | Triggers={h.known_trigger_actions} | "
                    f"MutativeKeywords={h.mutative_action_keywords} | BusinessRules={h.applicable_business_rule_ids} | WatchOut={h.watch_out_for}"
                )

        rules = self.get_merged_business_rules()
        if rules:
            lines.append("\nDeclarative Business Logic Rules & Invariants to Validate:")
            for r in rules:
                lines.append(
                    f"  ⚖️ [{r.rule_id} | {r.category}] {r.name}: When ({r.trigger_condition}) -> Assert ({r.expected_invariant})"
                )

        if self.client_plan.preprocessed_application_context:
            pre_ctx = json.dumps(self.client_plan.preprocessed_application_context, indent=2)[:4000]
            lines.append(f"\nPreprocessed Application Knowledge (From Excel/Docs/Screenshots):\n{pre_ctx}")

        evo = self.client_plan.auto_evolved_discoveries
        if evo.get("supervisor_learned_rules"):
            lines.append(f"\nSupervisor Learned Rules: {evo['supervisor_learned_rules'][-10:]}")
        if evo.get("verified_causal_triggers"):
            lines.append(f"Verified Causal Mount Triggers: {evo['verified_causal_triggers'][-8:]}")
        if evo.get("verified_business_invariants"):
            lines.append(f"Previously Verified Business Invariants: {evo['verified_business_invariants'][-8:]}")

        return "\n".join(lines)

    # =====================================================================
    # SELF-EVOLUTION HOOKS: AUTOMATICALLY UPDATES exploration_plan.json
    # =====================================================================
    def evolve_tabs(self, tabs: List[Dict[str, str]], logger=None):
        evo = self.client_plan.auto_evolved_discoveries
        existing = {t["label"] for t in evo.get("discovered_tabs", [])}
        added = []
        for t in tabs:
            if t["label"] not in existing:
                evo.setdefault("discovered_tabs", []).append(t)
                added.append(t["label"])
        if added:
            self._log_evolution(f"Discovered tab(s): {added}", logger)
            self.save_client_plan()

    def evolve_filter_hierarchy(self, parent_section: str, layer_name: str, options: List[str], logger=None):
        evo = self.client_plan.auto_evolved_discoveries
        hier = evo.setdefault("discovered_filter_hierarchies", {})
        sec = hier.setdefault(parent_section, {})
        if layer_name not in sec or (not sec[layer_name] and options):
            sec[layer_name] = options[:10]
            if layer_name not in self.client_plan.domain_keywords:
                self.client_plan.domain_keywords.append(layer_name)
            self._log_evolution(f"Mapped hierarchy '{parent_section} ▸ {layer_name}' (Options: {options[:4]})", logger)
            self.save_client_plan()

    def evolve_component(self, screen_key: str, title: str, measures: List[str], controls: List[str], logger=None):
        evo = self.client_plan.auto_evolved_discoveries
        s_map = evo.setdefault("discovered_screen_components", {}).setdefault(screen_key, {})
        s_map[title] = {
            "measures": measures,
            "controls": controls,
            "updated_at": datetime.now(timezone.utc).isoformat()
        }
        self._log_evolution(f"Updated component '{title}' on '{screen_key}' ({len(measures)} measures, {len(controls)} controls)", logger)
        self.save_client_plan()

    def evolve_trigger(self, rule: str, logger=None):
        evo = self.client_plan.auto_evolved_discoveries
        triggers = evo.setdefault("verified_causal_triggers", [])
        if rule not in triggers:
            triggers.append(rule)
            self._log_evolution(f"Learned causal mount trigger: {rule}", logger)
            self.save_client_plan()

    def evolve_business_invariant(self, statement: str, logger=None):
        evo = self.client_plan.auto_evolved_discoveries
        invs = evo.setdefault("verified_business_invariants", [])
        if statement not in invs:
            invs.append(statement)
            self._log_evolution(f"Verified business invariant: {statement}", logger)
            self.save_client_plan()

    def evolve_supervisor_rule(self, note: str, logger=None):
        evo = self.client_plan.auto_evolved_discoveries
        rules = evo.setdefault("supervisor_learned_rules", [])
        if note not in rules:
            rules.append(note)
            self._log_evolution(f"Saved supervisor guidance: '{note}'", logger)
            self.save_client_plan()

    def _log_evolution(self, msg: str, logger=None):
        ts = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
        self.client_plan.auto_evolved_discoveries.setdefault("evolution_changelog", []).append(f"[{ts}] {msg}")
        if logger:
            logger(f"🧬 [Plan Evolved] {msg}")

    def _seed_default_plans_if_missing(self):
        if not self.universal_plan_path.exists():
            uni = ExplorationPlanDocument(
                plan_id="universal_demand_analysis_v2",
                tier="UNIVERSAL_DA",
                target_name="Universal Demand Analysis UI Playbook",
                description="Declarative exploration playbook & business logic invariants across Demand Analysis SPA deployments.",
                domain_keywords=[
                    "Hierarchy", "Attribute", "Demand Plan", "Forecast", "Override",
                    "Actuals", "SKU", "Time Series", "FVA", "Export", "Alerts", "Saved Filters",
                    "R4W", "R12W", "R26W", "R52W", "LTD", "Markdown"
                ],
                ignored_boilerplate_keywords=[
                    "Zebra.com", "Terms & Condition", "Legal Notice", "Privacy", "Logout"
                ],
                exploration_steps=[
                    ExplorationPhaseStep(
                        step_order=1,
                        phase_id="step_1_navigation_and_persistent_containers",
                        phase_archetype="NAVIGATION_AND_PERSISTENT_CONTAINERS",
                        title="Discover Workspace Navigation & Persistent Containers",
                        directive="Visually and structurally identify all top-level navigation tabs/views and any persistent global containers present on the screen.",
                        target_section_ids=["persistent_filter_container", "top_navigation_bar"],
                        require_checkpoint=True
                    ),
                    ExplorationPhaseStep(
                        step_order=2,
                        phase_id="step_2_persistent_container_hierarchy",
                        phase_archetype="CONTAINER_HIERARCHY_DEEP_DIVE",
                        title="Explore Persistent Container Subtrees & Local/Global Popovers",
                        directive="For each persistent container identified in Step 1, lock onto its containerUid and probe its expandable sections, local dropdowns, and global preset popovers according to blast radius.",
                        target_section_ids=["persistent_filter_container"],
                        require_checkpoint=True
                    ),
                    ExplorationPhaseStep(
                        step_order=3,
                        phase_id="step_3_screen_components_and_controls",
                        phase_archetype="SCREEN_COMPONENT_AND_CONTROL_EXPLORATION",
                        title="Per-Screen Component Segmentation, Multi-Step Feature Episodes & Business Logic Validation",
                        directive="On each screen, segment component cards, snap to containerUid, sweep virtualized scrollbars, and execute stateful multi-step micro-episodes (e.g., open filter -> fill value -> apply -> assert business logic -> clear).",
                        target_section_ids=["master_and_metric_grids", "visual_chart_panels"],
                        require_checkpoint=True
                    ),
                    ExplorationPhaseStep(
                        step_order=4,
                        phase_id="step_4_causal_downstream_triggers",
                        phase_archetype="CAUSAL_DOWNSTREAM_TRIGGER_HUNT",
                        title="Causal Downstream Trigger Verification & Watch-and-Replicate",
                        directive="Execute candidate causal triggers to mount downstream detail components and validate cross-component synchronization.",
                        target_section_ids=["master_and_metric_grids", "downstream_detail_views"],
                        require_checkpoint=True,
                        escalate_to_hitl_if_trigger_missed=True
                    )
                ],
                section_hints=[
                    SectionHint(
                        section_id="persistent_filter_container",
                        section_name="Global or Persistent Filter Container",
                        expected_location_or_tab="global",
                        scope_type="GLOBAL_PERSISTENT",
                        expected_features=["Saved Filter Preset switcher", "Search In selector", "Expandable Hierarchy/Attribute accordions", "Reset & Apply controls"],
                        known_trigger_actions=["Click accordion header to reveal child levels", "Click child level to open local option popover"],
                        mutative_action_keywords=["reset", "apply filters", "apply", "save", "delete", "clear all"],
                        applicable_business_rule_ids=["BR_GLOBAL_PRESET_PROTECTION", "BR_FILTER_PREDICATE_COMPLIANCE"],
                        watch_out_for=[
                            "Saved Filter preset dropdowns have GLOBAL_OR_MUTATIVE blast radius: catalog visible preset names and dismiss immediately without clicking presets."
                        ]
                    ),
                    SectionHint(
                        section_id="master_and_metric_grids",
                        section_name="Master Hierarchy & Time-Series Metric Grids",
                        expected_location_or_tab="any",
                        scope_type="SCREEN_SPECIFIC",
                        expected_features=["Pinned hierarchy columns", "Virtualized horizontal time-series columns", "Column filter/sort menu", "Editable Forecast Override cells", "Rolling Summary columns (R4W, R12W, R26W, R52W)"],
                        known_trigger_actions=["Open column filter menu -> fill threshold -> click Apply -> verify filtered rows -> Clear filter", "Double-click editable forecast cell -> enter override value -> press Enter -> verify summary rollup delta"],
                        mutative_action_keywords=["save", "submit", "export", "delete", "commit"],
                        applicable_business_rule_ids=[
                            "BR_FILTER_PREDICATE_COMPLIANCE",
                            "BR_OVERRIDE_ROLLUP_CONSERVATION",
                            "BR_HISTORICAL_READONLY_IMMUTABILITY",
                            "BR_CROSS_COMPONENT_SYNC",
                            "BR_UI_TO_API_RECONCILIATION"
                        ],
                        watch_out_for=["Always sweep horizontal scrollbars inside containerUid to capture virtualized ag-Grid columns."]
                    )
                ],
                business_logic_rules=[
                    BusinessLogicRule(
                        rule_id="BR_FILTER_PREDICATE_COMPLIANCE",
                        category="FILTER_PREDICATE",
                        name="Column & Attribute Filter Predicate Compliance",
                        trigger_condition="When a column filter or search input is filled (e.g., '10' or text query) and applied on a grid",
                        expected_invariant="All visible rows in the filtered column must satisfy the filter operator and value; visible_row_count <= baseline_row_count; clearing the filter restores baseline rows.",
                        verification_evidence_required=["rows_sample before vs. after", "visible_row_count delta", "API filter payload if server-side"]
                    ),
                    BusinessLogicRule(
                        rule_id="BR_OVERRIDE_ROLLUP_CONSERVATION",
                        category="OVERRIDE_ROLLUP_CONSERVATION",
                        name="Forecast Override & Rolling Summary Math Conservation",
                        trigger_condition="When an editable time-series forecast cell is overridden from V_old to V_new (Delta = V_new - V_old)",
                        expected_invariant="The cell updates to V_new, is flagged dirty/modified, and dependent row/footer summary totals (e.g., Total, R4W, R12W, R26W, R52W) shift by +Delta (or proportional weighted delta).",
                        verification_evidence_required=["cell_mutations (before_value vs. after_value)", "footer_mutations or summary column delta"]
                    ),
                    BusinessLogicRule(
                        rule_id="BR_HISTORICAL_READONLY_IMMUTABILITY",
                        category="READONLY_GUARD",
                        name="Historical Actuals & Locked Period Immutability",
                        trigger_condition="When attempting to inline-edit historical sales/actuals (e.g., LTD Sales, Historical Actuals) or locked time buckets",
                        expected_invariant="Cell must not accept an override value; value remains strictly unchanged before vs. after.",
                        verification_evidence_required=["input_mutations == empty", "cell_mutations == empty"]
                    ),
                    BusinessLogicRule(
                        rule_id="BR_CROSS_COMPONENT_SYNC",
                        category="CROSS_COMPONENT_SYNC",
                        name="Master-Detail & Cross-Component Context Synchronization",
                        trigger_condition="When selecting a hierarchy row or applying a filter that updates a downstream summary table or chart",
                        expected_invariant="Downstream component header/context and aggregated series values must reflect the selected parent entity and match the parent row's totals.",
                        verification_evidence_required=["Parent selected row values", "Downstream component snapshot"]
                    ),
                    BusinessLogicRule(
                        rule_id="BR_UI_TO_API_RECONCILIATION",
                        category="UI_API_RECONCILIATION",
                        name="Front-End Grid to Back-End GraphQL/REST Payload Reconciliation",
                        trigger_condition="When grid measures or adjustment summaries are fetched or recalculated via XHR/Fetch",
                        expected_invariant="Displayed numerical measures in the UI grid cells match the underlying JSON payload values (accounting for display rounding/formatting).",
                        verification_evidence_required=["rows_sample cell values", "NetworkActivitySniffer recent JSON payload"]
                    )
                ]
            )
            self.universal_plan_path.write_text(uni.model_dump_json(indent=2), encoding="utf-8")

        if not self.client_plan_path.exists():
            cli = ExplorationPlanDocument(
                plan_id=f"client_{self.client_id}_v2",
                tier="CLIENT_SPECIFIC",
                target_name=f"{self.client_id.capitalize()} Demand Analysis Workspace",
                description=f"Living declarative exploration plan & business rules for {self.client_id}.",
                domain_keywords=[],
                ignored_boilerplate_keywords=[],
                exploration_steps=[],
                section_hints=[],
                business_logic_rules=[]
            )
            self.client_plan_path.write_text(cli.model_dump_json(indent=2), encoding="utf-8")
