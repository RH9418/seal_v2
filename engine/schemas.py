# engine/schemas.py
from enum import Enum
from typing import List, Optional, Literal, Dict, Any
from pydantic import BaseModel, Field
import json

class BoundingBox(BaseModel):
    x: int = 0
    y: int = 0
    width: int = 0
    height: int = 0


class LocatorBundle(BaseModel):
    custom_attributes: List[str] = Field(default_factory=list)
    text_anchored_xpath: Optional[str] = None
    structural_css: str = "div"
    bounding_box: BoundingBox = Field(default_factory=BoundingBox)


# =====================================================================
# HIERARCHICAL CONTEXT LINEAGE STACK (PASS 0 -> SCREEN -> SECTION -> MODAL)
# =====================================================================
class ContextLineageFrame(BaseModel):
    level: Literal["WORKSPACE_PLAN", "SCREEN_ORIENTATION", "SECTION", "SUB_SECTION", "SPAWNED_MODAL_OR_WATERFALL"]
    node_uid: str
    verbatim_title: str
    purpose_and_role: str
    triggered_by_action: Optional[str] = None
    active_data_context: Dict[str, Any] = Field(default_factory=dict)
    cross_component_dependencies: List[str] = Field(default_factory=list)
    active_business_rule_ids: List[str] = Field(default_factory=list)


class ContextLineageStack(BaseModel):
    frames: List[ContextLineageFrame] = Field(default_factory=list)

    def push(self, frame: ContextLineageFrame) -> None:
        self.frames.append(frame)

    def pop(self) -> Optional[ContextLineageFrame]:
        return self.frames.pop() if self.frames else None

    def format_inherited_context(self) -> str:
        if not self.frames:
            return "No ancestor context."
        lines = ["=== INHERITED HIERARCHICAL CONTEXT LINEAGE (ROOT -> CURRENT FOCUS) ==="]
        for idx, f in enumerate(self.frames):
            indent = "  " * idx
            lines.append(f"{indent}📍 [Level {idx} · {f.level}] '{f.verbatim_title}' (uid={f.node_uid})")
            lines.append(f"{indent}   • Role/Purpose: {f.purpose_and_role}")
            if f.triggered_by_action:
                lines.append(f"{indent}   • Triggered By: {f.triggered_by_action}")
            if f.active_data_context:
                lines.append(f"{indent}   • Baseline Data Context: {json.dumps(f.active_data_context)}")
            if f.cross_component_dependencies:
                lines.append(f"{indent}   • Causal Dependencies: {f.cross_component_dependencies}")
            if f.active_business_rule_ids:
                lines.append(f"{indent}   • Governed By Business Rules: {f.active_business_rule_ids}")
        return "\n".join(lines)


class PopupBlastRadiusScope(str, Enum):
    GLOBAL_OR_MUTATIVE = "GLOBAL_OR_MUTATIVE"
    LOCAL_SECTION_OR_CONTROL = "LOCAL_SECTION_OR_CONTROL"


class PopupScopeAssessment(BaseModel):
    trigger_action_description: str
    blast_radius_scope: PopupBlastRadiusScope
    blast_radius_rationale: str
    cataloged_visible_options: List[str] = Field(default_factory=list)
    controls_to_probe_inside: List[str] = Field(default_factory=list)
    confidence_score: float = Field(ge=0.0, le=1.0)
    confidence_rationale: str


class BusinessLogicRule(BaseModel):
    rule_id: str
    category: str
    name: str
    trigger_condition: str
    expected_invariant: str
    verification_evidence_required: List[str] = Field(default_factory=list)


class VerifiedBusinessAssertion(BaseModel):
    rule_id: str = Field(description="Matching BusinessLogicRule.rule_id from the plan, or 'DYNAMIC_DOMAIN_RULE'")
    category: str
    business_invariant_statement: str
    before_evidence_summary: str
    after_evidence_summary: str
    validation_status: Literal["PASSED_EMPIRICALLY", "VIOLATION_DETECTED", "INCONCLUSIVE"] = "PASSED_EMPIRICALLY"
    playwright_assertion_blueprint: str


class EmpiricalConfidenceBreakdown(BaseModel):
    locator_stability_score: float = Field(ge=0.0, le=1.0)
    empirical_diff_score: float = Field(ge=0.0, le=1.0)
    llm_confidence_score: float = Field(ge=0.0, le=1.0)
    zero_diff_penalty_applied: bool = False
    final_understanding_score: float = Field(ge=0.0, le=1.0)
    confidence_rationale: str


def calculate_empirical_confidence(
    locators: Optional[LocatorBundle],
    dom_diff_count: int = 0,
    api_diff_count: int = 0,
    input_or_cell_diff_count: int = 0,
    business_assertions_passed: int = 0,
    popup_detected: bool = False,
    url_changed: bool = False,
    expected_expansion_or_change: bool = True,
    llm_confidence_score: float = 0.8,
    llm_confidence_rationale: str = "Empirical observation verified.",
) -> EmpiricalConfidenceBreakdown:
    if locators is None:
        loc_score = 0.4
    else:
        has_custom = len(locators.custom_attributes) > 0
        has_xpath = bool(locators.text_anchored_xpath)
        if has_custom and has_xpath:
            loc_score = 1.0
        elif has_custom or has_xpath:
            loc_score = 0.85
        elif locators.structural_css:
            loc_score = 0.55
        else:
            loc_score = 0.35

    empirical_signals = (
        abs(dom_diff_count)
        + (api_diff_count * 3)
        + (input_or_cell_diff_count * 4)
        + (business_assertions_passed * 4)
        + (5 if popup_detected else 0)
        + (5 if url_changed else 0)
    )
    zero_diff_penalty = False

    if empirical_signals > 0:
        diff_score = min(1.0, 0.65 + 0.07 * min(empirical_signals, 5))
    else:
        if expected_expansion_or_change:
            diff_score = 0.0
            zero_diff_penalty = True
        else:
            diff_score = 0.75

    llm_clamped = max(0.0, min(1.0, float(llm_confidence_score)))
    raw = (0.30 * loc_score) + (0.40 * diff_score) + (0.30 * llm_clamped)

    if zero_diff_penalty:
        raw *= 0.45

    final_score = round(max(0.05, min(1.0, raw)), 2)
    return EmpiricalConfidenceBreakdown(
        locator_stability_score=round(loc_score, 2),
        empirical_diff_score=round(diff_score, 2),
        llm_confidence_score=round(llm_clamped, 2),
        zero_diff_penalty_applied=zero_diff_penalty,
        final_understanding_score=final_score,
        confidence_rationale=llm_confidence_rationale,
    )


AtomicActionType = Literal[
    "click", "double_click", "right_click", "hover",
    "fill", "fill_and_enter", "type_text", "clear", "press_key", "select_option", "escape"
]


class EpisodeStepRecord(BaseModel):
    step_index: int
    action_type: str
    target_uid: Optional[str] = None
    target_label: str = ""
    value_or_key: Optional[str] = None
    action_succeeded: bool = True
    error_if_failed: Optional[str] = None
    observed_delta_summary: str


class EpisodeStepDecision(BaseModel):
    episode_status: Literal[
        "CONTINUE_NEXT_STEP",
        "COMPLETE_FEATURE_VERIFIED",
        "ABORT_GLOBAL_MUTATIVE_POPUP",
        "ABORT_UNRESPONSIVE"
    ]
    thought_rationale: str
    next_action_type: Optional[AtomicActionType] = None
    next_target_uid: Optional[str] = None
    next_target_verbatim_label: Optional[str] = None
    next_action_value_or_key: Optional[str] = None
    requires_human_permission_for_next_step: bool = False
    spawned_popup_scope: Optional[PopupBlastRadiusScope] = None
    cataloged_visible_options: List[str] = Field(default_factory=list)
    mounted_downstream_container: bool = False
    verified_business_assertions: List[VerifiedBusinessAssertion] = Field(default_factory=list)
    confidence_score: float = Field(default=0.88, ge=0.0, le=1.0)
    confidence_rationale: str = Field(default="Verified via empirical observation.")


class SectionHint(BaseModel):
    section_id: str = Field(default="section")
    section_name: str
    expected_location_or_tab: str = Field(default="any")
    scope_type: Literal["GLOBAL_PERSISTENT", "SCREEN_SPECIFIC"] = "SCREEN_SPECIFIC"
    expected_features: List[str] = Field(default_factory=list)
    known_trigger_actions: List[str] = Field(default_factory=list)
    mutative_action_keywords: List[str] = Field(
        default_factory=lambda: ["save", "apply", "reset", "delete", "submit", "export", "overwrite"]
    )
    applicable_business_rule_ids: List[str] = Field(default_factory=list)
    watch_out_for: List[str] = Field(default_factory=list)


class ExplorationPhaseStep(BaseModel):
    step_order: int
    phase_id: str
    phase_archetype: Literal[
        "NAVIGATION_AND_PERSISTENT_CONTAINERS",
        "CONTAINER_HIERARCHY_DEEP_DIVE",
        "SCREEN_COMPONENT_AND_CONTROL_EXPLORATION",
        "CAUSAL_DOWNSTREAM_TRIGGER_HUNT"
    ] = "SCREEN_COMPONENT_AND_CONTROL_EXPLORATION"
    title: str
    directive: str
    target_section_ids: List[str] = Field(default_factory=list)
    require_checkpoint: bool = True
    escalate_to_hitl_if_trigger_missed: bool = False


class ExplorationPlanDocument(BaseModel):
    plan_id: str
    tier: Literal["UNIVERSAL_DA", "CLIENT_SPECIFIC"]
    target_name: str
    description: str
    domain_keywords: List[str] = Field(default_factory=list)
    ignored_boilerplate_keywords: List[str] = Field(default_factory=list)
    exploration_steps: List[ExplorationPhaseStep] = Field(default_factory=list)
    section_hints: List[SectionHint] = Field(default_factory=list)
    business_logic_rules: List[BusinessLogicRule] = Field(default_factory=list)
    preprocessed_application_context: Dict[str, Any] = Field(default_factory=dict)
    auto_evolved_discoveries: Dict[str, Any] = Field(
        default_factory=lambda: {
            "discovered_tabs": [],
            "discovered_filter_hierarchies": {},
            "discovered_screen_components": {},
            "verified_causal_triggers": [],
            "verified_business_invariants": [],
            "supervisor_learned_rules": [],
            "evolution_changelog": []
        }
    )


class Stage1Target(BaseModel):
    dom_uid: str = Field(description="Pick the exact uid from Compact Live DOM Candidates.")
    verbatim_label: str
    target_kind: Literal["WORKSPACE_TAB", "GLOBAL_FILTER_SIDEBAR", "APP_MODULE_SWITCHER", "PERSISTENT_CONTAINER"]
    matched_section_id: Optional[str] = None
    evidence: List[str] = Field(default_factory=list)
    expected_outcome: str = ""
    confidence_score: float = Field(default=0.85, ge=0.0, le=1.0)
    confidence_rationale: str = Field(default="Identified from live DOM.")
    locators: Optional[LocatorBundle] = None


class Stage1Plan(BaseModel):
    verbatim_app_title: str
    ignored_chrome: List[str] = Field(default_factory=list)
    targets: List[Stage1Target]


class VerifiedStage1Target(BaseModel):
    node_id: str
    dom_uid: str = ""
    verbatim_label: str
    target_kind: str
    matched_section_id: Optional[str] = None
    source_url: str
    target_url_after_click: str
    observed_effect: str
    status: Literal["CONFIRMED_TAB", "CONFIRMED_FILTER_SIDEBAR", "CONFIRMED_VIEW_CHANGE", "NO_EFFECT"]
    understanding: float = 0.5
    confidence_breakdown: Optional[EmpiricalConfidenceBreakdown] = None
    locators: LocatorBundle = Field(default_factory=LocatorBundle)


class DiscoveredFilterLayer(BaseModel):
    parent_section_verbatim: str
    layer_verbatim_name: str
    available_options_sample: List[str] = Field(default_factory=list)
    scope_classification: Optional[PopupBlastRadiusScope] = None
    confidence_score: float = Field(default=0.85, ge=0.0, le=1.0)
    confidence_rationale: str = Field(default="Verified via empirical subtree diff ledger.")
    locators: Optional[LocatorBundle] = None


class Stage2FilterSynthesis(BaseModel):
    container_verbatim_title: str
    container_purpose_summary: str
    data_organization_overview: str
    discovered_layers: List[DiscoveredFilterLayer] = Field(default_factory=list)


class ClassifiedComponentCard(BaseModel):
    region_id: str = Field(description="Short ID like R1, R2, R3")
    verbatim_ui_title: str
    matched_section_id: Optional[str] = None
    archetype: str
    visual_bbox: BoundingBox
    business_purpose: str
    is_irrelevant_chrome: bool = False
    confidence_score: float = Field(default=0.88, ge=0.0, le=1.0)
    confidence_rationale: str = Field(default="Visually segmented and matched to DOM container.")


class TabComponentMap(BaseModel):
    verbatim_tab_title: str
    tab_summary: str = Field(description="Pass 0 Orientation Summary: explain what this screen does, active global context, and how its sections depend on each other.")
    cross_component_dependencies: List[str] = Field(
        default_factory=list,
        description="Explain causal relationships between sections on this screen (e.g. 'Selecting rows in Alerts Summary and clicking Apply filters Locations and Weekly Trend')."
    )
    components: List[ClassifiedComponentCard]


class MeasureAnalysis(BaseModel):
    verbatim_header: str
    col_id: Optional[str] = None
    sample_values: List[str] = Field(default_factory=list)
    business_meaning: str
    is_editable: bool = False


class ComponentControlItem(BaseModel):
    dom_uid: str = Field(description="Exact uid from COMPACT LIVE DOM SUBTREE ELEMENTS.")
    verbatim_label: str
    capability: str
    pre_action_hypothesis: str
    interaction_type: AtomicActionType = "click"
    sample_input_value: Optional[str] = None
    permission_tier: Literal["SAFE_AUTO_PROBE", "MUTATIVE_ASK_HUMAN_PERMISSION"] = "SAFE_AUTO_PROBE"
    expected_expansion_or_change: bool = True
    business_rule_ids_to_validate: List[str] = Field(default_factory=list)
    is_candidate_downstream_mount_trigger: bool = False
    confidence_score: float = Field(default=0.85, ge=0.0, le=1.0)
    confidence_rationale: str = Field(default="Identified inside scoped container DOM subtree.")
    locators: Optional[LocatorBundle] = None


class DeepComponentPlan(BaseModel):
    verbatim_component_title: str
    section_orientation_summary: str = Field(
        default="",
        description="Context summary of this section before interacting: how its data is structured and how it relates to the parent screen."
    )
    measures: List[MeasureAnalysis] = Field(default_factory=list)
    controls: List[ComponentControlItem] = Field(default_factory=list)


class VerifiedControlResult(BaseModel):
    control_id: str
    verbatim_label: str
    capability: str
    interaction_type: str
    hypothesis: str
    observed_outcome: str
    status: Literal[
        "CONFIRMED",
        "MOUNTED_DOWNSTREAM",
        "GLOBAL_POPUP_CATALOGED",
        "LOCAL_POPUP_EXPLORED",
        "DROPDOWN_OPTIONS_DETERMINISTICALLY_VERIFIED",
        "BUSINESS_RULE_VERIFIED",
        "BUSINESS_RULE_VIOLATION",
        "NO_CHANGE",
        "SKIPPED_BY_HUMAN"
    ]
    popup_scope: Optional[PopupBlastRadiusScope] = None
    cataloged_options: List[str] = Field(default_factory=list)
    episode_steps: List[EpisodeStepRecord] = Field(default_factory=list)
    verified_business_assertions: List[VerifiedBusinessAssertion] = Field(default_factory=list)
    understanding: float = 0.5
    confidence_breakdown: Optional[EmpiricalConfidenceBreakdown] = None
    locators: LocatorBundle = Field(default_factory=LocatorBundle)
    children: List["VerifiedControlResult"] = Field(default_factory=list)


VerifiedControlResult.model_rebuild()


class CatalogedComponentSection(BaseModel):
    region_id: str
    verbatim_ui_title: str
    archetype: str
    business_purpose: str
    matched_dom_tag: str
    dom_uid: str
    real_dom_bbox: BoundingBox
    understanding: float = 0.85
    confidence_breakdown: Optional[EmpiricalConfidenceBreakdown] = None
    measures: List[MeasureAnalysis] = Field(default_factory=list)
    verified_controls: List[VerifiedControlResult] = Field(default_factory=list)
    is_downstream: bool = False
    mounted_by_trigger: Optional[str] = None


class MasterKnowledgeBase(BaseModel):
    client_id: str
    app_url: str
    stage_1_targets: List[VerifiedStage1Target] = Field(default_factory=list)
    discovered_tab_urls: List[str] = Field(default_factory=list)
    stage_2_global_filters: Optional[Stage2FilterSynthesis] = None
    explored_persistent_containers: Dict[str, Stage2FilterSynthesis] = Field(default_factory=dict)
    stage_3_tab_components: Dict[str, List[CatalogedComponentSection]] = Field(default_factory=dict)
    stage_4_downstream_mount_rules: List[str] = Field(default_factory=list)
    verified_business_assertions: List[VerifiedBusinessAssertion] = Field(default_factory=list)
    human_replications: List[Dict[str, Any]] = Field(default_factory=list)
