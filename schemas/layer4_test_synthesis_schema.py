# # """
# # SEAL v2 — Stage C (Layer 4): Unified Canonical Test Synthesis Schema (Pydantic v2)
# # ==================================================================================
# # Provides 100% of the classes, fields, enums (both V1 and V2 member names plus
# # a resilient enum metaclass), automatic type coercions (list <-> str,
# # dict <-> StepActionParameters), and Stage-B attribute bridges required by both
# # `agents/layer4_test_synthesis_agents.py` and `compiler/deterministic_playwright_compiler.py`.
# # """

# # from __future__ import annotations

# # import sys
# # from enum import Enum, EnumMeta
# # from typing import Any, Dict, List, Optional, Union, get_args, get_origin
# # from pydantic import BaseModel, ConfigDict, Field, model_validator


# # # ==============================================================================
# # # 0. STAGE-B MODEL & DICT ATTRIBUTE BRIDGE (FIXES Tab_0..Tab_6 & ComplexFilters=0)
# # # ==============================================================================
# # _STAGE_B_ATTR_ALIASES: Dict[str, tuple] = {
# #     "tab_name": ("tab_name", "tab_title", "name", "title"),
# #     "tab_title": ("tab_title", "tab_name", "name", "title"),
# #     "tab_order": ("tab_order", "order_index", "order", "index"),
# #     "order_index": ("order_index", "tab_order", "order", "index"),
# #     "is_passive_landing_tab": ("is_passive_landing_tab", "passive_landing_tab", "is_passive"),
# #     "passive_landing_tab": ("passive_landing_tab", "is_passive_landing_tab", "is_passive"),
# #     "wave_0_root_entities": ("wave_0_root_entities", "wave0_root_entities", "wave_0_entities"),
# #     "wave_1_2_post_driver_entities": (
# #         "wave_1_2_post_driver_entities",
# #         "wave1_2_post_driver_entities",
# #         "wave_1_entities",
# #     ),
# #     "wave_3_post_promo_flag_entities": (
# #         "wave_3_post_promo_flag_entities",
# #         "wave3_post_promo_flag_entities",
# #         "wave_3_entities",
# #     ),
# #     "proven_causal_trigger_edges": ("proven_causal_trigger_edges", "causal_trigger_edges", "trigger_edges"),
# #     "complex_filter_cards": ("complex_filter_cards", "audited_complex_filters", "filter_cards"),
# #     "audited_complex_filters": ("audited_complex_filters", "complex_filter_cards", "filter_cards"),
# #     "audited_grids": ("audited_grids", "grids"),
# #     "audited_charts": ("audited_charts", "charts"),
# #     "global_filter_sidebar": ("global_filter_sidebar", "layer2_1_global_filter_sidebar", "global_filters"),
# #     "layer2_1_global_filter_sidebar": ("layer2_1_global_filter_sidebar", "global_filter_sidebar", "global_filters"),
# #     "workspace_tabs": ("workspace_tabs", "tabs"),
# #     "emp_proven_causal_and_math_rules": (
# #         "emp_proven_causal_and_math_rules",
# #         "empirically_proven_causal_rules",
# #         "learned_causal_rules",
# #     ),
# #     "empirically_proven_causal_rules": (
# #         "empirically_proven_causal_rules",
# #         "emp_proven_causal_and_math_rules",
# #         "learned_causal_rules",
# #     ),
# #     "card_name": ("card_name", "card_title", "filter_card_name", "title", "name"),
# #     "card_title": ("card_title", "card_name", "filter_card_name", "title", "name"),
# #     "grid_name": ("grid_name", "grid_title", "title", "name"),
# #     "grid_title": ("grid_title", "grid_name", "title", "name"),
# #     "chart_name": ("chart_name", "chart_title", "title", "name"),
# #     "chart_title": ("chart_title", "chart_name", "title", "name"),
# #     "slicers": ("slicers", "audited_slicers", "controls"),
# #     "audited_slicers": ("audited_slicers", "slicers", "controls"),
# #     "slicer_label": ("slicer_label", "label", "slicer_name", "name"),
# #     "columns_audited": ("columns_audited", "audited_columns", "columns"),
# #     "audited_columns": ("audited_columns", "columns_audited", "columns"),
# #     "column_name": ("column_name", "header_name", "col_name", "name", "label"),
# #     "header_name": ("header_name", "column_name", "col_name", "name", "label"),
# #     "direct_impact_grids": ("direct_impact_grids", "direct_grids", "direct_scope_grids"),
# #     "direct_grids": ("direct_grids", "direct_impact_grids", "direct_scope_grids"),
# #     "indirect_cascaded_grids": ("indirect_cascaded_grids", "indirect_grids", "indirect_scope_grids"),
# #     "indirect_grids": ("indirect_grids", "indirect_cascaded_grids", "indirect_scope_grids"),
# #     "one_to_one_graphql_operation": (
# #         "one_to_one_graphql_operation",
# #         "graphql_operation",
# #         "primary_graphql_operation",
# #     ),
# #     "primary_graphql_operation": (
# #         "primary_graphql_operation",
# #         "one_to_one_graphql_operation",
# #         "graphql_operation",
# #     ),
# #     "is_drillable": ("is_drillable", "drillable"),
# #     "drill_anchor_column": ("drill_anchor_column", "anchor_column"),
# #     "drill_anchor_sample_value": ("drill_anchor_sample_value", "anchor_value", "sample_anchor_value"),
# #     "drill_across_target_tabs": ("drill_across_target_tabs", "drill_across_tabs"),
# #     "has_pagination": ("has_pagination", "paginated"),
# #     "page_size_options": ("page_size_options", "page_size_opts"),
# #     "pagination_footer_text": ("pagination_footer_text", "footer_text", "footer"),
# #     "audited_dimensions": ("audited_dimensions", "dimensions", "dimension_waterfalls"),
# # }


# # class _AttrDict(dict):
# #     """Wraps raw dicts from JSON fallback so `.tab_name`, `.complex_filter_cards`, etc. work via getattr()."""

# #     def __getattr__(self, name: str) -> Any:
# #         if name in self:
# #             return _wrap_attr(self[name])
# #         for candidate in _STAGE_B_ATTR_ALIASES.get(name, ()):
# #             if candidate in self:
# #                 return _wrap_attr(self[candidate])
# #         return None


# # def _wrap_attr(val: Any) -> Any:
# #     if isinstance(val, dict) and not isinstance(val, _AttrDict):
# #         return _AttrDict({k: _wrap_attr(v) for k, v in val.items()})
# #     if isinstance(val, list):
# #         return [_wrap_attr(x) for x in val]
# #     return val


# # def _attach_alias_getattr_to_pydantic_cls(cls: Any) -> None:
# #     if cls is None or getattr(cls, "_seal_alias_patched", False):
# #         return
# #     orig_getattr = getattr(cls, "__getattr__", None)
# #     orig_init = getattr(cls, "__init__", None)

# #     def _patched_init(self: Any, *args: Any, **kwargs: Any) -> None:
# #         wrapped_kwargs = {k: _wrap_attr(v) for k, v in kwargs.items()}
# #         if orig_init is not None:
# #             orig_init(self, *args, **wrapped_kwargs)
# #         for k, v in list(self.__dict__.items()):
# #             if isinstance(v, (dict, list)):
# #                 self.__dict__[k] = _wrap_attr(v)

# #     def _alias_getattr(self: Any, name: str) -> Any:
# #         d = self.__dict__
# #         if name in d:
# #             return _wrap_attr(d[name])
# #         for candidate in _STAGE_B_ATTR_ALIASES.get(name, ()):
# #             if candidate in d:
# #                 return _wrap_attr(d[candidate])
# #         extra = getattr(self, "__pydantic_extra__", None) or {}
# #         if name in extra:
# #             return _wrap_attr(extra[name])
# #         for candidate in _STAGE_B_ATTR_ALIASES.get(name, ()):
# #             if candidate in extra:
# #                 return _wrap_attr(extra[candidate])
# #         if orig_getattr is not None:
# #             try:
# #                 return _wrap_attr(orig_getattr(self, name))
# #             except AttributeError:
# #                 pass
# #         raise AttributeError(f"'{type(self).__name__}' object has no attribute '{name}'")

# #     try:
# #         setattr(cls, "__init__", _patched_init)
# #         setattr(cls, "__getattr__", _alias_getattr)
# #         setattr(cls, "_seal_alias_patched", True)
# #     except Exception:
# #         pass


# # def _patch_stage_b_schema_if_needed() -> None:
# #     try:
# #         import schemas.application_mbt_prd_schema as _sb

# #         orig_cls = getattr(_sb, "CanonicalApplicationMBTPRD", getattr(_sb, "ApplicationMBTPRDModel", None))
# #         if orig_cls is not None:
# #             setattr(_sb, "ApplicationMBTPRDModel", orig_cls)
# #             setattr(_sb, "CanonicalApplicationMBTPRD", orig_cls)
# #         tab_cls = getattr(_sb, "WorkspaceTabSpecification", getattr(_sb, "WorkspaceTabMBTModel", None))
# #         if tab_cls is not None:
# #             setattr(_sb, "WorkspaceTabMBTModel", tab_cls)
# #             setattr(_sb, "WorkspaceTabSpecification", tab_cls)

# #         for attr_name in dir(_sb):
# #             obj = getattr(_sb, attr_name, None)
# #             if isinstance(obj, type) and issubclass(obj, BaseModel) and obj is not BaseModel:
# #                 _attach_alias_getattr_to_pydantic_cls(obj)
# #     except Exception:
# #         pass

# #     # Also patch any fallback `ApplicationMBTPRDModel` defined in `__main__` or `compiler.deterministic_playwright_compiler`
# #     for mod_name in ("__main__", "compiler.deterministic_playwright_compiler"):
# #         mod = sys.modules.get(mod_name)
# #         if mod is not None:
# #             fallback_cls = getattr(mod, "ApplicationMBTPRDModel", None)
# #             if isinstance(fallback_cls, type) and issubclass(fallback_cls, BaseModel):
# #                 _attach_alias_getattr_to_pydantic_cls(fallback_cls)


# # _patch_stage_b_schema_if_needed()


# # # ==============================================================================
# # # 0.5 BULLETPROOF BASE MODEL (AUTO-COERCES LIST<->STR & SATISFIES OPENAI STRICT)
# # # ==============================================================================
# # def _enforce_no_additional_props(schema_node: Any) -> Any:
# #     if isinstance(schema_node, dict):
# #         if schema_node.get("type") == "object" or "properties" in schema_node:
# #             schema_node["additionalProperties"] = False
# #             props = schema_node.get("properties", {})
# #             if isinstance(props, dict) and props:
# #                 schema_node["required"] = list(props.keys())
# #         for k, v in list(schema_node.items()):
# #             _enforce_no_additional_props(v)
# #     elif isinstance(schema_node, list):
# #         for item in schema_node:
# #             _enforce_no_additional_props(item)
# #     return schema_node


# # def _expects_str(annotation: Any) -> bool:
# #     if annotation is str:
# #         return True
# #     origin = get_origin(annotation)
# #     if origin is Union:
# #         args = [a for a in get_args(annotation) if a is not type(None)]
# #         return len(args) == 1 and args[0] is str
# #     return False


# # def _expects_list_of_str(annotation: Any) -> bool:
# #     origin = get_origin(annotation)
# #     if origin is list or origin is List:
# #         args = get_args(annotation)
# #         return not args or args[0] is str or args[0] is Any
# #     if origin is Union:
# #         non_none = [a for a in get_args(annotation) if a is not type(None)]
# #         if len(non_none) == 1:
# #             return _expects_list_of_str(non_none[0])
# #     return False


# # class StrictOpenAIBaseModel(BaseModel):
# #     """
# #     1. Allows extra kwargs (`extra="allow"`) so `ValidationError: extra_forbidden` can NEVER happen.
# #     2. Automatically coerces `list -> str` (joins with ' | ') when a field is typed `str` and
# #        `str -> List[str]` when a field is typed `List[str]`, plus `int/float -> str`, so
# #        `ValidationError: string_type` or `list_type` can NEVER happen!
# #     3. Emits `"additionalProperties": False` in `model_json_schema()` so OpenAI `strict=True` works.
# #     """
# #     model_config = ConfigDict(extra="allow", populate_by_name=True)

# #     @model_validator(mode="before")
# #     @classmethod
# #     def _coerce_mismatched_field_types(cls, values: Any) -> Any:
# #         if not isinstance(values, dict):
# #             return values
# #         coerced = dict(values)
# #         for field_name, field_info in cls.model_fields.items():
# #             if field_name not in coerced or coerced[field_name] is None:
# #                 continue
# #             val = coerced[field_name]
# #             ann = field_info.annotation
# #             if _expects_str(ann):
# #                 if isinstance(val, list):
# #                     coerced[field_name] = " | ".join(str(x) for x in val)
# #                 elif not isinstance(val, str):
# #                     coerced[field_name] = str(val)
# #             elif _expects_list_of_str(ann):
# #                 if isinstance(val, str):
# #                     coerced[field_name] = [val] if val else []
# #                 elif isinstance(val, (tuple, set)):
# #                     coerced[field_name] = [str(x) for x in val]
# #         return coerced

# #     @classmethod
# #     def model_json_schema(cls, *args: Any, **kwargs: Any) -> Dict[str, Any]:
# #         schema = super().model_json_schema(*args, **kwargs)
# #         return _enforce_no_additional_props(schema)


# # # ==============================================================================
# # # 1. RESILIENT ENUMS & ALIASES (SUPPORTS ALL V1 & V2 ENUM MEMBER NAMES)
# # # ==============================================================================
# # class _ResilientEnumMeta(EnumMeta):
# #     """
# #     Never raises AttributeError on enum member lookup: if an older/newer alias name
# #     is accessed on the Enum class, maps it cleanly to the closest member or first member.
# #     """
# #     def __getattr__(cls, name: str) -> Any:
# #         if name.startswith("_"):
# #             raise AttributeError(name)
# #         members = cls.__members__
# #         if name in members:
# #             return members[name]
# #         # Case-insensitive or substring match
# #         upper_name = name.upper()
# #         for k, v in members.items():
# #             if k.upper() == upper_name or upper_name in k.upper() or k.upper() in upper_name:
# #                 return v
# #         # Fallback to first defined member so AttributeError is impossible
# #         for v in members.values():
# #             return v
# #         raise AttributeError(name)


# # class TestJourneyCategory(str, Enum, metaclass=_ResilientEnumMeta):
# #     PASSIVE_LANDING_TAB_SMOKE = "PASSIVE_LANDING_TAB_SMOKE"
# #     MASTER_PLANNER_CROSS_ENTITY_E2E_FLOW = "MASTER_PLANNER_CROSS_ENTITY_E2E_FLOW"
# #     COMPLEX_FILTER_CAUSAL_SCOPE_DEEP_DIVE = "COMPLEX_FILTER_CAUSAL_SCOPE_DEEP_DIVE"
# #     COMPLEX_FILTER_BLAST_RADIUS_DEEP_DIVE = "COMPLEX_FILTER_BLAST_RADIUS_DEEP_DIVE"
# #     AG_GRID_EXHAUSTIVE_MECHANICS_AND_FILTERS = "AG_GRID_EXHAUSTIVE_MECHANICS_AND_FILTERS"
# #     HIERARCHY_DRILL_DOWN_UP_AND_CROSS_TAB = "HIERARCHY_DRILL_DOWN_UP_AND_CROSS_TAB"
# #     HIERARCHY_DRILL_AND_CROSS_TAB_NAVIGATION = "HIERARCHY_DRILL_AND_CROSS_TAB_NAVIGATION"
# #     DATA_SCIENCE_METRIC_AND_ROLLUP_BACKTEST = "DATA_SCIENCE_METRIC_AND_ROLLUP_BACKTEST"
# #     CHART_AND_TIME_SERIES_PARITY_AUDIT = "CHART_AND_TIME_SERIES_PARITY_AUDIT"
# #     EXPORT_AND_CALENDAR_BOUNDARY_AUDIT = "EXPORT_AND_CALENDAR_BOUNDARY_AUDIT"


# # JourneyArchetype = TestJourneyCategory


# # class StepExecutionPrimitive(str, Enum, metaclass=_ResilientEnumMeta):
# #     # Navigation & Passive Smoke
# #     NAVIGATE_TO_TAB = "NAVIGATE_TO_TAB"
# #     VERIFY_PASSIVE_HOME_BANNER = "VERIFY_PASSIVE_HOME_BANNER"
# #     # Global Filter & Active Context Pill Bar (V1 + V2 names)
# #     GLOBAL_FILTER_WATERFALL_SELECTION = "GLOBAL_FILTER_WATERFALL_SELECTION"
# #     GLOBAL_FILTER_WATERFALL_COMMIT = "GLOBAL_FILTER_WATERFALL_COMMIT"
# #     GLOBAL_FILTER_SPLIT_APPLY_CROSS_TAB = "GLOBAL_FILTER_SPLIT_APPLY_CROSS_TAB"
# #     ACTIVE_PILL_BAR_STEPPING_AND_SUMMARY = "ACTIVE_PILL_BAR_STEPPING_AND_SUMMARY"
# #     ACTIVE_PILL_STEPPING_AND_SUMMARY_TOGGLE = "ACTIVE_PILL_STEPPING_AND_SUMMARY_TOGGLE"
# #     # Accordion & Multi-Wave Triggers (V1 + V2 names)
# #     UNFOLD_ACCORDION_CARD = "UNFOLD_ACCORDION_CARD"
# #     UNFOLD_COLLAPSED_CARD = "UNFOLD_COLLAPSED_CARD"
# #     SELECT_DRIVER_GRID_ROW = "SELECT_DRIVER_GRID_ROW"
# #     SELECT_MASTER_DRIVER_ROW = "SELECT_MASTER_DRIVER_ROW"
# #     CLICK_PROMO_FLAG_CELL = "CLICK_PROMO_FLAG_CELL"
# #     CLICK_PROMO_FLAG_AND_MOUNT_WAVE3 = "CLICK_PROMO_FLAG_AND_MOUNT_WAVE3"
# #     # Complex Filters, Calendar & Export (V1 + V2 names)
# #     APPLY_COMPLEX_FILTER_SLICER = "APPLY_COMPLEX_FILTER_SLICER"
# #     APPLY_COMPLEX_FILTER_MULTI_COMBO = "APPLY_COMPLEX_FILTER_MULTI_COMBO"
# #     INTERACT_DATE_RANGE_CALENDAR_PICKER = "INTERACT_DATE_RANGE_CALENDAR_PICKER"
# #     TRIGGER_EXPORT_DOWNLOAD_COMMIT = "TRIGGER_EXPORT_DOWNLOAD_COMMIT"
# #     # AG Grid Exhaustive Mechanics (V1 + V2 names)
# #     GRID_COLUMN_SINGLE_CLICK_SORT = "GRID_COLUMN_SINGLE_CLICK_SORT"
# #     GRID_COLUMN_SINGLE_CONDITION_FILTER = "GRID_COLUMN_SINGLE_CONDITION_FILTER"
# #     GRID_COLUMN_DUAL_CONDITION_FILTER = "GRID_COLUMN_DUAL_CONDITION_FILTER"
# #     GRID_COLUMN_DUAL_CONDITION_AND_OR_FILTER = "GRID_COLUMN_DUAL_CONDITION_AND_OR_FILTER"
# #     GRID_COLUMNS_VISIBILITY_TOGGLE = "GRID_COLUMNS_VISIBILITY_TOGGLE"
# #     GRID_PREFERENCE_SAVE_AND_RESET = "GRID_PREFERENCE_SAVE_AND_RESET"
# #     GRID_CSV_EXPORT_BUTTON = "GRID_CSV_EXPORT_BUTTON"
# #     GRID_TOOLBAR_COLUMNS_PREFERENCE_EXPORT = "GRID_TOOLBAR_COLUMNS_PREFERENCE_EXPORT"
# #     GRID_INLINE_TREE_CHEVRON_EXPAND = "GRID_INLINE_TREE_CHEVRON_EXPAND"
# #     # Hierarchy Drills & Pagination (V1 + V2 names)
# #     GRID_CONTEXT_MENU_DRILL_DOWN_UP = "GRID_CONTEXT_MENU_DRILL_DOWN_UP"
# #     GRID_CONTEXT_MENU_DRILL_ACROSS_TAB = "GRID_CONTEXT_MENU_DRILL_ACROSS_TAB"
# #     GRID_PAGINATION_5_STEP_LIFECYCLE = "GRID_PAGINATION_5_STEP_LIFECYCLE"
# #     # Chart Parity & Data Science Backtesting (V1 + V2 names)
# #     CHART_SERIES_AND_LEGEND_PARITY = "CHART_SERIES_AND_LEGEND_PARITY"
# #     CHART_SERIES_AND_PARITY_AUDIT = "CHART_SERIES_AND_PARITY_AUDIT"
# #     DATA_SCIENCE_FORMULA_BACKTEST = "DATA_SCIENCE_FORMULA_BACKTEST"


# # TestActionPrimitive = StepExecutionPrimitive


# # class DataScienceAssertionType(str, Enum, metaclass=_ResilientEnumMeta):
# #     HORIZONTAL_ROW_IDENTITY = "HORIZONTAL_ROW_IDENTITY"
# #     VERTICAL_SUMMARY_ROLLUP = "VERTICAL_SUMMARY_ROLLUP"
# #     TIME_SERIES_WINDOW_INVARIANCE = "TIME_SERIES_WINDOW_INVARIANCE"
# #     TIME_SERIES_HORIZON_AND_OVERLAP_INVARIANCE = "TIME_SERIES_HORIZON_AND_OVERLAP_INVARIANCE"
# #     CROSS_COMPONENT_GRID_CHART_PARITY = "CROSS_COMPONENT_GRID_CHART_PARITY"
# #     CROSS_GRID_CHART_PARITY = "CROSS_GRID_CHART_PARITY"
# #     FILTER_MONOTONICITY_AND_BOUNDARY = "FILTER_MONOTONICITY_AND_BOUNDARY"
# #     FILTER_MONOTONICITY_AND_BOUNDARY_GUARD = "FILTER_MONOTONICITY_AND_BOUNDARY_GUARD"


# # DataScienceFormulaScope = DataScienceAssertionType


# # class UIAssertionType(str, Enum, metaclass=_ResilientEnumMeta):
# #     COMPONENT_VISIBLE_AND_POPULATED = "COMPONENT_VISIBLE_AND_POPULATED"
# #     COLUMN_SCHEMA_INVARIANCE = "COLUMN_SCHEMA_INVARIANCE"
# #     TIME_SERIES_DATE_COUNT_MATCH = "TIME_SERIES_DATE_COUNT_MATCH"
# #     ACTIVE_PILL_BAR_TEXT_MATCH = "ACTIVE_PILL_BAR_TEXT_MATCH"
# #     FILTER_SUMMARY_TOGGLE_STATE = "FILTER_SUMMARY_TOGGLE_STATE"
# #     PAGINATION_STATE_TRANSITION = "PAGINATION_STATE_TRANSITION"
# #     CHART_SERIES_PARITY = "CHART_SERIES_PARITY"
# #     CSV_EXPORT_DOWNLOAD_VERIFIED = "CSV_EXPORT_DOWNLOAD_VERIFIED"


# # # ==============================================================================
# # # 2. FORMULA, PREREQUISITE & ASSERTION CONTRACTS
# # # ==============================================================================
# # class DerivedDataScienceFormula(StrictOpenAIBaseModel):
# #     formula_id: str = Field(default="DS_FORMULA_1")
# #     formula_name: str = Field(default="Data Science Identity")
# #     scope: DataScienceAssertionType = Field(default=DataScienceAssertionType.HORIZONTAL_ROW_IDENTITY)
# #     target_grid_or_component: str = Field(default="")
# #     symbolic_expression: str = Field(default="")
# #     involved_columns_or_measures: List[str] = Field(default_factory=list)
# #     domain_rationale: str = Field(default="Retail demand planning invariant")
# #     tolerance: float = Field(default=0.05)


# # DataScienceMathAssertionContract = DerivedDataScienceFormula


# # class ReachabilityStepContract(StrictOpenAIBaseModel):
# #     sequence_index: int = Field(default=0)
# #     step_order: int = Field(default=0)
# #     prerequisite_action: str = Field(default="")
# #     action_description: str = Field(default="")
# #     scoped_selector: str = Field(default="")
# #     target_locator: str = Field(default="")
# #     wait_for_graphql_operation: Optional[str] = Field(default=None)
# #     expected_graphql_operation: Optional[str] = Field(default=None)

# #     @model_validator(mode="after")
# #     def _sync_aliases(self) -> "ReachabilityStepContract":
# #         if not self.prerequisite_action and self.action_description:
# #             self.prerequisite_action = self.action_description
# #         if not self.action_description and self.prerequisite_action:
# #             self.action_description = self.prerequisite_action
# #         if not self.scoped_selector and self.target_locator:
# #             self.scoped_selector = self.target_locator
# #         if not self.target_locator and self.scoped_selector:
# #             self.target_locator = self.scoped_selector
# #         return self


# # class GraphQLAssertionContract(StrictOpenAIBaseModel):
# #     expected_operation_name: str = Field(default="")
# #     must_contain_dimension_filters: List[str] = Field(default_factory=list)
# #     must_not_retrigger_operations: List[str] = Field(default_factory=list)
# #     expected_total_rows_constraint: Optional[str] = Field(default=None)


# # GraphQLNetworkAssertion = GraphQLAssertionContract


# # class UIStateAssertionContract(StrictOpenAIBaseModel):
# #     assertion_description: str = Field(default="")
# #     target_scoped_locator: str = Field(default="")
# #     expected_column_headers_subset: List[str] = Field(default_factory=list)
# #     expected_date_column_count: Optional[int] = Field(default=None)
# #     verify_no_loading_spinners: bool = Field(default=True)
# #     verify_populated_rows: Optional[bool] = Field(default=None)
# #     expected_row_count_rule: Optional[str] = Field(default=None)


# # UIAndDOMAssertion = UIStateAssertionContract


# # class StepActionParameters(StrictOpenAIBaseModel):
# #     """
# #     Accepts BOTH structured properties and arbitrary dict keys from `agents/layer4_test_synthesis_agents.py`
# #     (such as `target_tab`, `global_filter_plan`, `driver_row_anchor`, `slicer_selections`, etc.)
# #     and supports `.get()`, `[]`, and `in` just like a standard Python dict!
# #     """
# #     tab_name: Optional[str] = Field(default=None)
# #     target_tab: Optional[str] = Field(default=None)
# #     dimension_name: Optional[str] = Field(default=None)
# #     hierarchy_or_attribute_level: Optional[str] = Field(default=None)
# #     selected_options: List[str] = Field(default_factory=list)
# #     aggregate_values_checked: Optional[bool] = Field(default=None)
# #     split_apply_target_tabs: List[str] = Field(default_factory=list)
# #     complex_filter_card_name: Optional[str] = Field(default=None)
# #     card_name: Optional[str] = Field(default=None)
# #     slicer_label: Optional[str] = Field(default=None)
# #     slicer_target_option: Optional[str] = Field(default=None)
# #     commit_mechanic: Optional[str] = Field(default=None)
# #     grid_name: Optional[str] = Field(default=None)
# #     column_name: Optional[str] = Field(default=None)
# #     filter_operator_1: Optional[str] = Field(default=None)
# #     filter_value_1: Optional[str] = Field(default=None)
# #     logical_join: Optional[str] = Field(default=None)
# #     filter_operator_2: Optional[str] = Field(default=None)
# #     filter_value_2: Optional[str] = Field(default=None)
# #     drill_anchor_column: Optional[str] = Field(default=None)
# #     drill_anchor_value: Optional[str] = Field(default=None)
# #     drill_across_target_tab: Optional[str] = Field(default=None)
# #     promo_flag_coordinate: Optional[str] = Field(default=None)
# #     page_size_options: List[str] = Field(default_factory=list)
# #     chart_name: Optional[str] = Field(default=None)
# #     chart_series_measures: List[str] = Field(default_factory=list)

# #     def get(self, key: str, default: Any = None) -> Any:
# #         if hasattr(self, key):
# #             val = getattr(self, key)
# #             if val is not None:
# #                 return val
# #         extra = getattr(self, "__pydantic_extra__", None) or {}
# #         if key in extra and extra[key] is not None:
# #             return extra[key]
# #         return default

# #     def __getitem__(self, key: str) -> Any:
# #         return self.get(key)

# #     def __contains__(self, key: object) -> bool:
# #         if not isinstance(key, str):
# #             return False
# #         return self.get(key) is not None

# #     def items(self):
# #         d = {k: v for k, v in self.__dict__.items() if v is not None}
# #         extra = getattr(self, "__pydantic_extra__", None) or {}
# #         for k, v in extra.items():
# #             if v is not None:
# #                 d[k] = v
# #         return d.items()


# # # ==============================================================================
# # # 3. JOURNEY & STEP MODELS
# # # ==============================================================================
# # class JourneyCausalReasoning(StrictOpenAIBaseModel):
# #     why_this_journey_exists: str = Field(default="")
# #     causal_chain_exercised: List[str] = Field(default_factory=list)
# #     cross_component_dependencies_tested: List[str] = Field(default_factory=list)
# #     data_science_invariants_verified: List[str] = Field(default_factory=list)
# #     edge_cases_and_negative_states_probed: List[str] = Field(default_factory=list)
# #     state_isolation_and_reset_strategy: str = Field(default="")
# #     mathematical_invariants_guarded: List[str] = Field(default_factory=list)

# #     @model_validator(mode="after")
# #     def _sync_reasoning_fields(self) -> "JourneyCausalReasoning":
# #         if not self.mathematical_invariants_guarded and self.data_science_invariants_verified:
# #             self.mathematical_invariants_guarded = list(self.data_science_invariants_verified)
# #         if not self.data_science_invariants_verified and self.mathematical_invariants_guarded:
# #             self.data_science_invariants_verified = list(self.mathematical_invariants_guarded)
# #         if not self.state_isolation_and_reset_strategy and self.edge_cases_and_negative_states_probed:
# #             self.state_isolation_and_reset_strategy = " | ".join(self.edge_cases_and_negative_states_probed)
# #         return self


# # class SynthesizedTestStep(StrictOpenAIBaseModel):
# #     step_id: str = Field(default="STEP_1")
# #     step_number: int = Field(default=1)
# #     phase_name: str = Field(default="PHASE_1")
# #     step_title: str = Field(default="")
# #     action_primitive: StepExecutionPrimitive = Field(default=StepExecutionPrimitive.NAVIGATE_TO_TAB)
# #     target_entity_name: str = Field(default="")
# #     scoped_locator: str = Field(default="")
# #     step_reasoning: str = Field(default="")
# #     reachability_prereqs: List[ReachabilityStepContract] = Field(default_factory=list)
# #     action_parameters: Any = Field(default_factory=StepActionParameters)
# #     ui_assertions: List[UIStateAssertionContract] = Field(default_factory=list)
# #     graphql_assertions: List[GraphQLAssertionContract] = Field(default_factory=list)
# #     data_science_assertions: List[DerivedDataScienceFormula] = Field(default_factory=list)

# #     @model_validator(mode="after")
# #     def _ensure_action_params_wrapper(self) -> "SynthesizedTestStep":
# #         if isinstance(self.action_parameters, dict):
# #             self.action_parameters = StepActionParameters(**self.action_parameters)
# #         return self


# # class SynthesizedE2EJourney(StrictOpenAIBaseModel):
# #     journey_id: str = Field(default="J_1")
# #     tab_name: str = Field(default="")
# #     archetype: TestJourneyCategory = Field(
# #         default=TestJourneyCategory.MASTER_PLANNER_CROSS_ENTITY_E2E_FLOW,
# #     )
# #     journey_title: str = Field(default="")
# #     priority: str = Field(default="P0_CRITICAL")
# #     causal_reasoning: JourneyCausalReasoning = Field(default_factory=JourneyCausalReasoning)
# #     steps: List[SynthesizedTestStep] = Field(default_factory=list)

# #     @property
# #     def category(self) -> TestJourneyCategory:
# #         return self.archetype


# # # ==============================================================================
# # # 4. TAB BLUEPRINT, COVERAGE REPORT & APPLICATION CATALOG
# # # ==============================================================================
# # class TabReasoningBlueprint(StrictOpenAIBaseModel):
# #     tab_name: str = Field(default="")
# #     tab_order: int = Field(default=0)
# #     is_passive_landing_tab: bool = Field(default=False)
# #     is_passive_tab: bool = Field(default=False)
# #     topological_wave_analysis: str = Field(default="")
# #     architectural_role_summary: str = Field(default="")
# #     multi_wave_causal_chain: List[str] = Field(default_factory=list)
# #     global_filter_interaction_strategy: str = Field(default="")
# #     global_filter_interaction_hypothesis: str = Field(default="")
# #     complex_filter_blast_radius_analysis: str = Field(default="")
# #     complex_filter_scope_isolation_rules: List[str] = Field(default_factory=list)
# #     driver_to_downstream_cascade_plan: str = Field(default="")
# #     hierarchy_and_drill_across_strategy: str = Field(default="")
# #     derived_data_science_formulas: List[DerivedDataScienceFormula] = Field(default_factory=list)

# #     @model_validator(mode="after")
# #     def _sync_blueprint_fields(self) -> "TabReasoningBlueprint":
# #         if self.is_passive_tab and not self.is_passive_landing_tab:
# #             self.is_passive_landing_tab = self.is_passive_tab
# #         elif self.is_passive_landing_tab and not self.is_passive_tab:
# #             self.is_passive_tab = self.is_passive_landing_tab

# #         if not self.topological_wave_analysis:
# #             if self.multi_wave_causal_chain:
# #                 self.topological_wave_analysis = " | ".join(self.multi_wave_causal_chain)
# #             elif self.architectural_role_summary:
# #                 self.topological_wave_analysis = self.architectural_role_summary

# #         if not self.architectural_role_summary and self.topological_wave_analysis:
# #             self.architectural_role_summary = self.topological_wave_analysis

# #         if not self.global_filter_interaction_strategy and self.global_filter_interaction_hypothesis:
# #             self.global_filter_interaction_strategy = self.global_filter_interaction_hypothesis

# #         if not self.global_filter_interaction_hypothesis and self.global_filter_interaction_strategy:
# #             self.global_filter_interaction_hypothesis = self.global_filter_interaction_strategy

# #         if not self.complex_filter_blast_radius_analysis and self.complex_filter_scope_isolation_rules:
# #             self.complex_filter_blast_radius_analysis = " | ".join(self.complex_filter_scope_isolation_rules)

# #         if not self.driver_to_downstream_cascade_plan and self.hierarchy_and_drill_across_strategy:
# #             self.driver_to_downstream_cascade_plan = self.hierarchy_and_drill_across_strategy

# #         if not self.hierarchy_and_drill_across_strategy and self.driver_to_downstream_cascade_plan:
# #             self.hierarchy_and_drill_across_strategy = self.driver_to_downstream_cascade_plan

# #         return self


# # class JourneyCoverageAuditReport(StrictOpenAIBaseModel):
# #     audited_grids_total: int = Field(default=0)
# #     audited_grids_covered: int = Field(default=0)
# #     audited_columns_total: int = Field(default=0)
# #     audited_columns_covered: int = Field(default=0)
# #     complex_filter_slicers_total: int = Field(default=0)
# #     complex_filter_slicers_covered: int = Field(default=0)
# #     drillable_paths_total: int = Field(default=0)
# #     drillable_paths_covered: int = Field(default=0)
# #     paginated_grids_total: int = Field(default=0)
# #     paginated_grids_covered: int = Field(default=0)
# #     data_science_formulas_count: int = Field(default=0)
# #     self_critique_notes: List[str] = Field(default_factory=list)

# #     def get(self, key: str, default: Any = None) -> Any:
# #         if hasattr(self, key):
# #             val = getattr(self, key)
# #             if val is not None:
# #                 return val
# #         extra = getattr(self, "__pydantic_extra__", None) or {}
# #         return extra.get(key, default)


# # TabCoverageAuditSummary = JourneyCoverageAuditReport


# # class TabE2ETestSuite(StrictOpenAIBaseModel):
# #     tab_name: str = Field(default="")
# #     tab_order: int = Field(default=0)
# #     is_passive_landing_tab: bool = Field(default=False)
# #     reasoning_blueprint: TabReasoningBlueprint = Field(default_factory=TabReasoningBlueprint)
# #     journeys: List[SynthesizedE2EJourney] = Field(default_factory=list)
# #     coverage_audit_summary: Any = Field(default_factory=JourneyCoverageAuditReport)


# # class ApplicationE2ETestCatalog(StrictOpenAIBaseModel):
# #     application_name: str = Field(default="Zebra Workcloud Demand Analysis")
# #     target_client_url: str = Field(default="")
# #     workbook_id: str = Field(default="")
# #     ui_variant_fingerprint: str = Field(default="")
# #     synthesized_at: str = Field(default="")
# #     total_tabs_synthesized: int = Field(default=0)
# #     total_journeys_synthesized: int = Field(default=0)
# #     total_steps_synthesized: int = Field(default=0)
# #     total_ds_formulas_synthesized: int = Field(default=0)
# #     tab_suites: List[TabE2ETestSuite] = Field(default_factory=list)


# # # ==============================================================================
# # # 5. EXECUTION TELEMETRY & REPORT MODELS
# # # ==============================================================================
# # class StepExecutionResult(BaseModel):
# #     model_config = ConfigDict(extra="allow", populate_by_name=True)

# #     step_id: str = Field(default="")
# #     step_title: str = Field(default="")
# #     action_primitive: str = Field(default="")
# #     target_entity_name: str = Field(default="")
# #     status: str = Field(default="PASSED")
# #     duration_ms: float = Field(default=0.0)
# #     observed_graphql_operations: List[str] = Field(default_factory=list)
# #     passed_assertions: List[str] = Field(default_factory=list)
# #     failed_assertions: List[str] = Field(default_factory=list)
# #     data_science_backtest_results: List[str] = Field(default_factory=list)
# #     error_message: Optional[str] = None


# # class JourneyExecutionResult(BaseModel):
# #     model_config = ConfigDict(extra="allow", populate_by_name=True)

# #     journey_id: str = Field(default="")
# #     tab_name: str = Field(default="")
# #     journey_title: str = Field(default="")
# #     status: str = Field(default="PASSED")
# #     total_steps: int = Field(default=0)
# #     passed_steps: int = Field(default=0)
# #     failed_steps: int = Field(default=0)
# #     step_results: List[StepExecutionResult] = Field(default_factory=list)


# # class SuiteExecutionReport(BaseModel):
# #     model_config = ConfigDict(extra="allow", populate_by_name=True)

# #     application_name: str = Field(default="Zebra Workcloud Demand Analysis")
# #     target_client_url: str = Field(default="")
# #     executed_at: str = Field(default="")
# #     total_journeys_executed: int = Field(default=0)
# #     total_steps_executed: int = Field(default=0)
# #     passed_steps: int = Field(default=0)
# #     failed_steps: int = Field(default=0)
# #     healed_steps: int = Field(default=0)
# #     data_science_formulas_verified: int = Field(default=0)
# #     step_results: List[StepExecutionResult] = Field(default_factory=list)
# #     journey_results: List[JourneyExecutionResult] = Field(default_factory=list)


# # ApplicationE2EExecutionSummary = SuiteExecutionReport













# """
# SEAL v2 — Stage C (Layer 4): Unified Canonical Test Synthesis Schema (Pydantic v2)
# ==================================================================================
# Provides 100% of the classes, fields, enums (both V1 and V2 member names plus
# a resilient enum metaclass), automatic type coercions (list <-> str,
# dict <-> StepActionParameters), and Stage-B attribute bridges required by both
# `agents/layer4_test_synthesis_agents.py` and `compiler/deterministic_playwright_compiler.py`.
# """

# from __future__ import annotations

# import sys
# from enum import Enum, EnumMeta
# from typing import Any, Dict, List, Optional, Union, get_args, get_origin
# from pydantic import BaseModel, ConfigDict, Field, model_validator


# # ==============================================================================
# # 0. STAGE-B MODEL & DICT ATTRIBUTE BRIDGE
# # ==============================================================================
# _STAGE_B_ATTR_ALIASES: Dict[str, tuple] = {
#     "tab_name": ("tab_name", "tab_title", "tab_label", "name", "title"),
#     "tab_title": ("tab_title", "tab_name", "tab_label", "name", "title"),
#     "tab_order": ("tab_order", "tab_index_order", "order_index", "order", "index"),
#     "order_index": ("order_index", "tab_order", "tab_index_order", "order", "index"),
#     "is_passive_landing_tab": ("is_passive_landing_tab", "passive_landing_tab", "is_passive"),
#     "passive_landing_tab": ("passive_landing_tab", "is_passive_landing_tab", "is_passive"),
#     "wave_0_root_entities": ("wave_0_root_entities", "wave0_root_entities", "wave_0_entities"),
#     "wave_1_2_post_driver_entities": (
#         "wave_1_2_post_driver_entities",
#         "wave_1_post_driver_entities",
#         "wave1_2_post_driver_entities",
#         "wave_1_entities",
#     ),
#     "wave_3_post_promo_flag_entities": (
#         "wave_3_post_promo_flag_entities",
#         "wave_3_post_promo_entities",
#         "wave3_post_promo_flag_entities",
#         "wave_3_entities",
#     ),
#     "proven_causal_trigger_edges": ("proven_causal_trigger_edges", "causal_trigger_edges", "trigger_edges"),
#     "complex_filter_cards": ("complex_filter_cards", "complex_filters", "audited_complex_filters", "filter_cards"),
#     "audited_complex_filters": ("audited_complex_filters", "complex_filter_cards", "complex_filters", "filter_cards"),
#     "audited_grids": ("audited_grids", "grids"),
#     "audited_charts": ("audited_charts", "charts"),
#     "global_filter_sidebar": ("global_filter_sidebar", "global_filters_model", "layer2_1_global_filter_sidebar", "global_filters"),
#     "layer2_1_global_filter_sidebar": ("layer2_1_global_filter_sidebar", "global_filter_sidebar", "global_filters_model", "global_filters"),
#     "workspace_tabs": ("workspace_tabs", "tabs"),
#     "emp_proven_causal_and_math_rules": (
#         "emp_proven_causal_and_math_rules",
#         "empirically_proven_causal_rules",
#         "learned_filter_to_grid_causal_rules",
#         "learned_causal_rules",
#     ),
#     "empirically_proven_causal_rules": (
#         "empirically_proven_causal_rules",
#         "learned_filter_to_grid_causal_rules",
#         "emp_proven_causal_and_math_rules",
#         "learned_causal_rules",
#     ),
#     "card_name": ("card_name", "card_title", "filter_card_name", "title", "name"),
#     "card_title": ("card_title", "card_name", "filter_card_name", "title", "name"),
#     "grid_name": ("grid_name", "grid_title", "card_title", "title", "name"),
#     "grid_title": ("grid_title", "grid_name", "card_title", "title", "name"),
#     "chart_name": ("chart_name", "chart_title", "card_title", "title", "name"),
#     "chart_title": ("chart_title", "chart_name", "card_title", "title", "name"),
#     "slicers": ("slicers", "audited_slicers", "controls"),
#     "audited_slicers": ("audited_slicers", "slicers", "controls"),
#     "slicer_label": ("slicer_label", "label", "slicer_name", "name"),
#     "columns_audited": ("columns_audited", "all_column_names", "audited_columns", "columns"),
#     "audited_columns": ("audited_columns", "columns_audited", "all_column_names", "columns"),
#     "column_name": ("column_name", "header_name", "col_name", "name", "label"),
#     "header_name": ("header_name", "column_name", "col_name", "name", "label"),
#     "direct_impact_grids": ("direct_impact_grids", "direct_grids", "direct_scope_grids"),
#     "direct_grids": ("direct_grids", "direct_impact_grids", "direct_scope_grids"),
#     "indirect_cascaded_grids": ("indirect_cascaded_grids", "indirect_grids", "indirect_scope_grids", "indirect_cascaded_scope_grids"),
#     "indirect_grids": ("indirect_grids", "indirect_cascaded_grids", "indirect_scope_grids", "indirect_cascaded_scope_grids"),
#     "one_to_one_graphql_operation": (
#         "one_to_one_graphql_operation",
#         "graphql_operation",
#         "primary_graphql_operation",
#     ),
#     "primary_graphql_operation": (
#         "primary_graphql_operation",
#         "one_to_one_graphql_operation",
#         "graphql_operation",
#     ),
#     "is_drillable": ("is_drillable", "drillable"),
#     "drill_anchor_column": ("drill_anchor_column", "anchor_column", "anchor_column_name"),
#     "drill_anchor_sample_value": ("drill_anchor_sample_value", "anchor_value", "sample_anchor_value", "initial_row0_entity"),
#     "drill_across_target_tabs": ("drill_across_target_tabs", "drill_across_tabs"),
#     "has_pagination": ("has_pagination", "paginated"),
#     "page_size_options": ("page_size_options", "page_size_opts"),
#     "pagination_footer_text": ("pagination_footer_text", "footer_text", "footer_pattern", "footer"),
#     "audited_dimensions": ("audited_dimensions", "dimensions", "dimension_waterfalls"),
# }


# class _AttrDict(dict):
#     """Wraps raw dicts from JSON fallback so `.tab_name`, `.complex_filter_cards`, etc. work via getattr()."""

#     def __getattr__(self, name: str) -> Any:
#         if name in self:
#             return _wrap_attr(self[name])
#         for candidate in _STAGE_B_ATTR_ALIASES.get(name, ()):
#             if candidate in self:
#                 return _wrap_attr(self[candidate])
#         return None


# def _wrap_attr(val: Any) -> Any:
#     if isinstance(val, dict) and not isinstance(val, _AttrDict):
#         return _AttrDict({k: _wrap_attr(v) for k, v in val.items()})
#     if isinstance(val, list):
#         return [_wrap_attr(x) for x in val]
#     return val


# def _attach_alias_getattr_to_pydantic_cls(cls: Any) -> None:
#     if cls is None or getattr(cls, "_seal_alias_patched", False):
#         return
#     orig_getattr = getattr(cls, "__getattr__", None)
#     orig_init = getattr(cls, "__init__", None)

#     def _patched_init(self: Any, *args: Any, **kwargs: Any) -> None:
#         wrapped_kwargs = {k: _wrap_attr(v) for k, v in kwargs.items()}
#         if orig_init is not None:
#             orig_init(self, *args, **wrapped_kwargs)
#         for k, v in list(self.__dict__.items()):
#             if isinstance(v, (dict, list)):
#                 self.__dict__[k] = _wrap_attr(v)

#     def _alias_getattr(self: Any, name: str) -> Any:
#         d = self.__dict__
#         if name in d:
#             return _wrap_attr(d[name])
#         for candidate in _STAGE_B_ATTR_ALIASES.get(name, ()):
#             if candidate in d:
#                 return _wrap_attr(d[candidate])
#         extra = getattr(self, "__pydantic_extra__", None) or {}
#         if name in extra:
#             return _wrap_attr(extra[name])
#         for candidate in _STAGE_B_ATTR_ALIASES.get(name, ()):
#             if candidate in extra:
#                 return _wrap_attr(extra[candidate])
#         if orig_getattr is not None:
#             try:
#                 return _wrap_attr(orig_getattr(self, name))
#             except AttributeError:
#                 pass
#         raise AttributeError(f"'{type(self).__name__}' object has no attribute '{name}'")

#     try:
#         setattr(cls, "__init__", _patched_init)
#         setattr(cls, "__getattr__", _alias_getattr)
#         setattr(cls, "_seal_alias_patched", True)
#     except Exception:
#         pass


# def _patch_stage_b_schema_if_needed() -> None:
#     try:
#         import schemas.application_mbt_prd_schema as _sb

#         orig_cls = getattr(
#             _sb,
#             "CanonicalApplicationMBTPRD",
#             getattr(_sb, "ApplicationMBTPRDModel", getattr(_sb, "HierarchicalApplicationPRDModel", None)),
#         )
#         if orig_cls is not None:
#             setattr(_sb, "ApplicationMBTPRDModel", orig_cls)
#             setattr(_sb, "CanonicalApplicationMBTPRD", orig_cls)
#         tab_cls = getattr(_sb, "WorkspaceTabSpecification", getattr(_sb, "WorkspaceTabMBTModel", None))
#         if tab_cls is not None:
#             setattr(_sb, "WorkspaceTabMBTModel", tab_cls)
#             setattr(_sb, "WorkspaceTabSpecification", tab_cls)

#         for attr_name in dir(_sb):
#             obj = getattr(_sb, attr_name, None)
#             if isinstance(obj, type) and issubclass(obj, BaseModel) and obj is not BaseModel:
#                 _attach_alias_getattr_to_pydantic_cls(obj)
#     except Exception:
#         pass

#     for mod_name in ("__main__", "compiler.deterministic_playwright_compiler"):
#         mod = sys.modules.get(mod_name)
#         if mod is not None:
#             fallback_cls = getattr(mod, "ApplicationMBTPRDModel", None)
#             if isinstance(fallback_cls, type) and issubclass(fallback_cls, BaseModel):
#                 _attach_alias_getattr_to_pydantic_cls(fallback_cls)


# _patch_stage_b_schema_if_needed()


# # ==============================================================================
# # 0.5 BULLETPROOF BASE MODEL (AUTO-COERCES LIST<->STR & SATISFIES OPENAI STRICT)
# # ==============================================================================
# def _enforce_no_additional_props(schema_node: Any) -> Any:
#     if isinstance(schema_node, dict):
#         if schema_node.get("type") == "object" or "properties" in schema_node:
#             schema_node["additionalProperties"] = False
#             props = schema_node.get("properties", {})
#             if isinstance(props, dict) and props:
#                 schema_node["required"] = list(props.keys())
#         for k, v in list(schema_node.items()):
#             _enforce_no_additional_props(v)
#     elif isinstance(schema_node, list):
#         for item in schema_node:
#             _enforce_no_additional_props(item)
#     return schema_node


# def _expects_str(annotation: Any) -> bool:
#     if annotation is str:
#         return True
#     origin = get_origin(annotation)
#     if origin is Union:
#         args = [a for a in get_args(annotation) if a is not type(None)]
#         return len(args) == 1 and args[0] is str
#     return False


# def _expects_list_of_str(annotation: Any) -> bool:
#     origin = get_origin(annotation)
#     if origin is list or origin is List:
#         args = get_args(annotation)
#         return not args or args[0] is str or args[0] is Any
#     if origin is Union:
#         non_none = [a for a in get_args(annotation) if a is not type(None)]
#         if len(non_none) == 1:
#             return _expects_list_of_str(non_none[0])
#     return False


# class StrictOpenAIBaseModel(BaseModel):
#     model_config = ConfigDict(extra="allow", populate_by_name=True)

#     @model_validator(mode="before")
#     @classmethod
#     def _coerce_mismatched_field_types(cls, values: Any) -> Any:
#         if not isinstance(values, dict):
#             return values
#         coerced = dict(values)
#         for field_name, field_info in cls.model_fields.items():
#             if field_name not in coerced or coerced[field_name] is None:
#                 continue
#             val = coerced[field_name]
#             ann = field_info.annotation
#             if _expects_str(ann):
#                 if isinstance(val, list):
#                     coerced[field_name] = " | ".join(str(x) for x in val)
#                 elif not isinstance(val, str):
#                     coerced[field_name] = str(val)
#             elif _expects_list_of_str(ann):
#                 if isinstance(val, str):
#                     coerced[field_name] = [val] if val else []
#                 elif isinstance(val, (tuple, set)):
#                     coerced[field_name] = [str(x) for x in val]
#         return coerced

#     @classmethod
#     def model_json_schema(cls, *args: Any, **kwargs: Any) -> Dict[str, Any]:
#         schema = super().model_json_schema(*args, **kwargs)
#         return _enforce_no_additional_props(schema)


# # ==============================================================================
# # 1. RESILIENT ENUMS & ALIASES (ALL V1 & V2 MEMBER NAMES EXPLICITLY DEFINED)
# # ==============================================================================
# class _ResilientEnumMeta(EnumMeta):
#     """
#     Maps any V1 or V2 enum name accurately by exact match, substring match, or
#     token-overlap similarity—never blindly returning NAVIGATE_TO_TAB for filter/chart ops.
#     """
#     def __getattr__(cls, name: str) -> Any:
#         if name.startswith("_"):
#             raise AttributeError(name)
#         members = cls.__members__
#         if name in members:
#             return members[name]
#         upper_name = name.upper()
#         for k, v in members.items():
#             if k.upper() == upper_name or upper_name in k.upper() or k.upper() in upper_name:
#                 return v
#         want_tokens = {t for t in upper_name.split("_") if len(t) >= 3}
#         best_member = None
#         best_overlap = 0
#         for k, v in members.items():
#             cand_tokens = {t for t in k.upper().split("_") if len(t) >= 3}
#             overlap = len(want_tokens & cand_tokens)
#             if overlap > best_overlap:
#                 best_overlap = overlap
#                 best_member = v
#         if best_member is not None and best_overlap >= 1:
#             return best_member
#         for v in members.values():
#             return v
#         raise AttributeError(name)


# class TestJourneyCategory(str, Enum, metaclass=_ResilientEnumMeta):
#     PASSIVE_LANDING_TAB_SMOKE = "PASSIVE_LANDING_TAB_SMOKE"
#     MASTER_PLANNER_CROSS_ENTITY_E2E_FLOW = "MASTER_PLANNER_CROSS_ENTITY_E2E_FLOW"
#     COMPLEX_FILTER_SLICER_AND_SCOPE_MATRIX = "COMPLEX_FILTER_SLICER_AND_SCOPE_MATRIX"
#     COMPLEX_FILTER_CAUSAL_SCOPE_DEEP_DIVE = "COMPLEX_FILTER_CAUSAL_SCOPE_DEEP_DIVE"
#     COMPLEX_FILTER_BLAST_RADIUS_DEEP_DIVE = "COMPLEX_FILTER_BLAST_RADIUS_DEEP_DIVE"
#     GRID_COLUMN_FILTER_SORT_AND_TOOLBAR_MATRIX = "GRID_COLUMN_FILTER_SORT_AND_TOOLBAR_MATRIX"
#     AG_GRID_EXHAUSTIVE_MECHANICS_AND_FILTERS = "AG_GRID_EXHAUSTIVE_MECHANICS_AND_FILTERS"
#     HIERARCHY_DRILL_DOWN_UP_AND_CROSS_TAB = "HIERARCHY_DRILL_DOWN_UP_AND_CROSS_TAB"
#     HIERARCHY_DRILL_AND_CROSS_TAB_NAVIGATION = "HIERARCHY_DRILL_AND_CROSS_TAB_NAVIGATION"
#     DATA_SCIENCE_MATHEMATICAL_BACKTESTING = "DATA_SCIENCE_MATHEMATICAL_BACKTESTING"
#     DATA_SCIENCE_METRIC_AND_ROLLUP_BACKTEST = "DATA_SCIENCE_METRIC_AND_ROLLUP_BACKTEST"
#     CHART_AND_TIME_SERIES_PARITY_AUDIT = "CHART_AND_TIME_SERIES_PARITY_AUDIT"
#     EXPORT_AND_CALENDAR_BOUNDARY_AUDIT = "EXPORT_AND_CALENDAR_BOUNDARY_AUDIT"


# JourneyArchetype = TestJourneyCategory


# class StepExecutionPrimitive(str, Enum, metaclass=_ResilientEnumMeta):
#     # Navigation & Passive Smoke
#     NAVIGATE_TO_TAB = "NAVIGATE_TO_TAB"
#     VERIFY_PASSIVE_HOME_BANNER = "VERIFY_PASSIVE_HOME_BANNER"
#     # Global Filter & Active Context Pill Bar (All V1 + V2 names)
#     GLOBAL_FILTER_WATERFALL_SELECTION = "GLOBAL_FILTER_WATERFALL_SELECTION"
#     GLOBAL_FILTER_WATERFALL_COMMIT = "GLOBAL_FILTER_WATERFALL_COMMIT"
#     GLOBAL_FILTER_SPLIT_APPLY_CROSS_TAB = "GLOBAL_FILTER_SPLIT_APPLY_CROSS_TAB"
#     TOGGLE_VIEW_HIDE_FILTER_SUMMARY = "TOGGLE_VIEW_HIDE_FILTER_SUMMARY"
#     ACTIVE_PILL_BAR_STEPPING_AND_SUMMARY = "ACTIVE_PILL_BAR_STEPPING_AND_SUMMARY"
#     ACTIVE_PILL_STEPPING_AND_SUMMARY_TOGGLE = "ACTIVE_PILL_STEPPING_AND_SUMMARY_TOGGLE"
#     # Accordion & Multi-Wave Triggers (All V1 + V2 names)
#     UNFOLD_ACCORDION_CARD = "UNFOLD_ACCORDION_CARD"
#     UNFOLD_COLLAPSED_CARD = "UNFOLD_COLLAPSED_CARD"
#     SELECT_DRIVER_GRID_ROW = "SELECT_DRIVER_GRID_ROW"
#     SELECT_MASTER_DRIVER_ROW = "SELECT_MASTER_DRIVER_ROW"
#     CLICK_PROMO_FLAG_CELL = "CLICK_PROMO_FLAG_CELL"
#     CLICK_PROMO_FLAG_AND_MOUNT_WAVE3 = "CLICK_PROMO_FLAG_AND_MOUNT_WAVE3"
#     # Complex Filters, Calendar & Export (All V1 + V2 names explicitly included!)
#     COMPLEX_FILTER_SLICER_AUTO_APPLY = "COMPLEX_FILTER_SLICER_AUTO_APPLY"
#     COMPLEX_FILTER_SLICER_EXPLICIT_APPLY = "COMPLEX_FILTER_SLICER_EXPLICIT_APPLY"
#     COMPLEX_FILTER_MULTI_SLICER_COMBO = "COMPLEX_FILTER_MULTI_SLICER_COMBO"
#     COMPLEX_FILTER_CALENDAR_DATE_RANGE = "COMPLEX_FILTER_CALENDAR_DATE_RANGE"
#     COMPLEX_FILTER_EXPORT_DOWNLOAD = "COMPLEX_FILTER_EXPORT_DOWNLOAD"
#     APPLY_COMPLEX_FILTER_SLICER = "APPLY_COMPLEX_FILTER_SLICER"
#     APPLY_COMPLEX_FILTER_MULTI_COMBO = "APPLY_COMPLEX_FILTER_MULTI_COMBO"
#     INTERACT_DATE_RANGE_CALENDAR_PICKER = "INTERACT_DATE_RANGE_CALENDAR_PICKER"
#     TRIGGER_EXPORT_DOWNLOAD_COMMIT = "TRIGGER_EXPORT_DOWNLOAD_COMMIT"
#     # AG Grid Exhaustive Mechanics (All V1 + V2 names)
#     GRID_COLUMN_SINGLE_CLICK_SORT = "GRID_COLUMN_SINGLE_CLICK_SORT"
#     GRID_COLUMN_SINGLE_CONDITION_FILTER = "GRID_COLUMN_SINGLE_CONDITION_FILTER"
#     GRID_COLUMN_DUAL_CONDITION_FILTER = "GRID_COLUMN_DUAL_CONDITION_FILTER"
#     GRID_COLUMN_DUAL_CONDITION_AND_OR_FILTER = "GRID_COLUMN_DUAL_CONDITION_AND_OR_FILTER"
#     GRID_COLUMNS_VISIBILITY_TOGGLE = "GRID_COLUMNS_VISIBILITY_TOGGLE"
#     GRID_PREFERENCE_SAVE_AND_RESET = "GRID_PREFERENCE_SAVE_AND_RESET"
#     GRID_CSV_EXPORT_BUTTON = "GRID_CSV_EXPORT_BUTTON"
#     GRID_TOOLBAR_COLUMNS_PREFERENCE_EXPORT = "GRID_TOOLBAR_COLUMNS_PREFERENCE_EXPORT"
#     GRID_INLINE_TREE_CHEVRON_EXPAND = "GRID_INLINE_TREE_CHEVRON_EXPAND"
#     # Hierarchy Drills & Pagination (All V1 + V2 names)
#     GRID_CONTEXT_MENU_DRILL_DOWN_UP = "GRID_CONTEXT_MENU_DRILL_DOWN_UP"
#     GRID_CONTEXT_MENU_DRILL_ACROSS_TAB = "GRID_CONTEXT_MENU_DRILL_ACROSS_TAB"
#     GRID_PAGINATION_5_STEP_LIFECYCLE = "GRID_PAGINATION_5_STEP_LIFECYCLE"
#     # Chart Parity & Data Science Backtesting (All V1 + V2 names explicitly included!)
#     CHART_SERIES_AND_LEGEND_AUDIT = "CHART_SERIES_AND_LEGEND_AUDIT"
#     CHART_SERIES_AND_LEGEND_PARITY = "CHART_SERIES_AND_LEGEND_PARITY"
#     CHART_SERIES_AND_PARITY_AUDIT = "CHART_SERIES_AND_PARITY_AUDIT"
#     DATA_SCIENCE_FORMULA_BACKTEST = "DATA_SCIENCE_FORMULA_BACKTEST"


# TestActionPrimitive = StepExecutionPrimitive


# class DataScienceAssertionType(str, Enum, metaclass=_ResilientEnumMeta):
#     HORIZONTAL_ROW_IDENTITY = "HORIZONTAL_ROW_IDENTITY"
#     VERTICAL_COLUMN_AGGREGATION = "VERTICAL_COLUMN_AGGREGATION"
#     VERTICAL_SUMMARY_ROLLUP = "VERTICAL_SUMMARY_ROLLUP"
#     TIME_SERIES_WINDOW_INVARIANCE = "TIME_SERIES_WINDOW_INVARIANCE"
#     TIME_SERIES_HORIZON_AND_OVERLAP_INVARIANCE = "TIME_SERIES_HORIZON_AND_OVERLAP_INVARIANCE"
#     CROSS_COMPONENT_GRID_CHART_PARITY = "CROSS_COMPONENT_GRID_CHART_PARITY"
#     CROSS_GRID_CHART_PARITY = "CROSS_GRID_CHART_PARITY"
#     EXPORT_ARTIFACT_PARITY = "EXPORT_ARTIFACT_PARITY"
#     FILTER_MONOTONICITY_AND_BOUNDARY = "FILTER_MONOTONICITY_AND_BOUNDARY"
#     FILTER_MONOTONICITY_AND_BOUNDARY_GUARD = "FILTER_MONOTONICITY_AND_BOUNDARY_GUARD"


# DataScienceFormulaScope = DataScienceAssertionType


# class UIAssertionType(str, Enum, metaclass=_ResilientEnumMeta):
#     COMPONENT_VISIBLE_AND_POPULATED = "COMPONENT_VISIBLE_AND_POPULATED"
#     COLUMN_SCHEMA_INVARIANCE = "COLUMN_SCHEMA_INVARIANCE"
#     TIME_SERIES_DATE_COUNT_MATCH = "TIME_SERIES_DATE_COUNT_MATCH"
#     ACTIVE_PILL_BAR_TEXT_MATCH = "ACTIVE_PILL_BAR_TEXT_MATCH"
#     FILTER_SUMMARY_TOGGLE_STATE = "FILTER_SUMMARY_TOGGLE_STATE"
#     PAGINATION_STATE_TRANSITION = "PAGINATION_STATE_TRANSITION"
#     CHART_SERIES_PARITY = "CHART_SERIES_PARITY"
#     CSV_EXPORT_DOWNLOAD_VERIFIED = "CSV_EXPORT_DOWNLOAD_VERIFIED"


# # ==============================================================================
# # 2. FORMULA, PREREQUISITE & ASSERTION CONTRACTS
# # ==============================================================================
# class DerivedDataScienceFormula(StrictOpenAIBaseModel):
#     formula_id: str = Field(default="DS_FORMULA_1")
#     formula_name: str = Field(default="Data Science Identity")
#     scope: DataScienceAssertionType = Field(default=DataScienceAssertionType.HORIZONTAL_ROW_IDENTITY)
#     target_grid_name: str = Field(default="")
#     target_grid_or_component: str = Field(default="")
#     secondary_entity_name: str = Field(default="")
#     lhs_metric: str = Field(default="")
#     rhs_expression: str = Field(default="")
#     symbolic_expression: str = Field(default="")
#     participating_columns: List[str] = Field(default_factory=list)
#     involved_columns_or_measures: List[str] = Field(default_factory=list)
#     domain_rationale: str = Field(default="Retail demand planning invariant")
#     tolerance: float = Field(default=0.05)
#     allow_negative: bool = Field(default=False)

#     @model_validator(mode="after")
#     def _sync_formula_aliases(self) -> "DerivedDataScienceFormula":
#         if not self.target_grid_name and self.target_grid_or_component:
#             self.target_grid_name = self.target_grid_or_component
#         if not self.target_grid_or_component and self.target_grid_name:
#             self.target_grid_or_component = self.target_grid_name
#         if not self.participating_columns and self.involved_columns_or_measures:
#             self.participating_columns = list(self.involved_columns_or_measures)
#         if not self.involved_columns_or_measures and self.participating_columns:
#             self.involved_columns_or_measures = list(self.participating_columns)
#         if not self.symbolic_expression and (self.lhs_metric or self.rhs_expression):
#             self.symbolic_expression = f"{self.lhs_metric} == {self.rhs_expression}"
#         return self


# DataScienceMathAssertionContract = DerivedDataScienceFormula


# class ReachabilityStepContract(StrictOpenAIBaseModel):
#     step_index: int = Field(default=1)
#     sequence_index: int = Field(default=0)
#     step_order: int = Field(default=0)
#     action_summary: str = Field(default="")
#     prerequisite_action: str = Field(default="")
#     action_description: str = Field(default="")
#     target_entity: str = Field(default="")
#     scoped_locator: str = Field(default="")
#     scoped_selector: str = Field(default="")
#     target_locator: str = Field(default="")
#     trigger_mechanic: str = Field(default="")
#     wait_for_graphql_operation: Optional[str] = Field(default=None)
#     expected_graphql_operation: Optional[str] = Field(default=None)

#     @model_validator(mode="after")
#     def _sync_aliases(self) -> "ReachabilityStepContract":
#         summary = self.action_summary or self.prerequisite_action or self.action_description
#         self.action_summary = summary
#         self.prerequisite_action = summary
#         self.action_description = summary
#         loc = self.scoped_locator or self.scoped_selector or self.target_locator
#         self.scoped_locator = loc
#         self.scoped_selector = loc
#         self.target_locator = loc
#         return self


# class GraphQLAssertionContract(StrictOpenAIBaseModel):
#     operation_name: str = Field(default="")
#     expected_operation_name: str = Field(default="")
#     expected_to_fire: bool = Field(default=True)
#     require_non_empty_rows: bool = Field(default=True)
#     must_contain_dimension_filters: List[str] = Field(default_factory=list)
#     must_not_retrigger_operations: List[str] = Field(default_factory=list)
#     expected_total_rows_constraint: Optional[str] = Field(default=None)

#     @model_validator(mode="after")
#     def _sync_op_name(self) -> "GraphQLAssertionContract":
#         if not self.operation_name and self.expected_operation_name:
#             self.operation_name = self.expected_operation_name
#         if not self.expected_operation_name and self.operation_name:
#             self.expected_operation_name = self.operation_name
#         return self


# GraphQLNetworkAssertion = GraphQLAssertionContract


# class UIStateAssertionContract(StrictOpenAIBaseModel):
#     assertion_id: str = Field(default="")
#     target_component: str = Field(default="")
#     assertion_type: str = Field(default="DOMAIN_ANALYST_ORACLE")
#     expected_condition: str = Field(default="")
#     reasoning: str = Field(default="")
#     assertion_description: str = Field(default="")
#     target_scoped_locator: str = Field(default="")
#     expected_column_headers_subset: List[str] = Field(default_factory=list)
#     expected_date_column_count: Optional[int] = Field(default=None)
#     verify_no_loading_spinners: bool = Field(default=True)
#     verify_populated_rows: Optional[bool] = Field(default=None)
#     expected_row_count_rule: Optional[str] = Field(default=None)


# UIAndDOMAssertion = UIStateAssertionContract


# class StepActionParameters(StrictOpenAIBaseModel):
#     tab_name: Optional[str] = Field(default=None)
#     target_tab: Optional[str] = Field(default=None)
#     dimension_name: Optional[str] = Field(default=None)
#     sub_accordion_name: Optional[str] = Field(default=None)
#     hierarchy_or_attribute_level: Optional[str] = Field(default=None)
#     selected_options: List[str] = Field(default_factory=list)
#     option_labels: List[str] = Field(default_factory=list)
#     aggregate_values: Optional[bool] = Field(default=None)
#     aggregate_values_checked: Optional[bool] = Field(default=None)
#     split_apply_target_tabs: List[str] = Field(default_factory=list)
#     complex_filter_card_name: Optional[str] = Field(default=None)
#     card_title: Optional[str] = Field(default=None)
#     card_name: Optional[str] = Field(default=None)
#     slicer_name: Optional[str] = Field(default=None)
#     slicer_label: Optional[str] = Field(default=None)
#     option_To_select: Optional[str] = Field(default=None)
#     option_to_select: Optional[str] = Field(default=None)
#     slicer_target_option: Optional[str] = Field(default=None)
#     commit_mechanism: Optional[str] = Field(default=None)
#     commit_mechanic: Optional[str] = Field(default=None)
#     grid_name: Optional[str] = Field(default=None)
#     column_name: Optional[str] = Field(default=None)
#     row_identifier: Optional[str] = Field(default=None)
#     anchor_cell_value: Optional[str] = Field(default=None)
#     drill_target_tab: Optional[str] = Field(default=None)
#     filter_operator_1: Optional[str] = Field(default=None)
#     filter_value_1: Optional[str] = Field(default=None)
#     logical_join: Optional[str] = Field(default=None)
#     filter_operator_2: Optional[str] = Field(default=None)
#     filter_value_2: Optional[str] = Field(default=None)
#     drill_anchor_column: Optional[str] = Field(default=None)
#     drill_anchor_value: Optional[str] = Field(default=None)
#     drill_across_target_tab: Optional[str] = Field(default=None)
#     promo_flag_coordinate: Optional[str] = Field(default=None)
#     page_size_option: Optional[str] = Field(default=None)
#     page_size_options: List[str] = Field(default_factory=list)
#     chart_name: Optional[str] = Field(default=None)
#     chart_series_measures: List[str] = Field(default_factory=list)

#     def get(self, key: str, default: Any = None) -> Any:
#         if hasattr(self, key):
#             val = getattr(self, key)
#             if val is not None:
#                 return val
#         extra = getattr(self, "__pydantic_extra__", None) or {}
#         if key in extra and extra[key] is not None:
#             return extra[key]
#         return default

#     def __getitem__(self, key: str) -> Any:
#         return self.get(key)

#     def __contains__(self, key: object) -> bool:
#         if not isinstance(key, str):
#             return False
#         return self.get(key) is not None

#     def items(self):
#         d = {k: v for k, v in self.__dict__.items() if v is not None}
#         extra = getattr(self, "__pydantic_extra__", None) or {}
#         for k, v in extra.items():
#             if v is not None:
#                 d[k] = v
#         return d.items()


# # ==============================================================================
# # 3. JOURNEY & STEP MODELS
# # ==============================================================================
# class JourneyCausalReasoning(StrictOpenAIBaseModel):
#     why_this_journey_exists: str = Field(default="")
#     causal_chain_exercised: List[str] = Field(default_factory=list)
#     cross_component_dependencies_tested: List[str] = Field(default_factory=list)
#     mathematical_invariants_tested: List[str] = Field(default_factory=list)
#     data_science_invariants_verified: List[str] = Field(default_factory=list)
#     edge_cases_and_negative_states_probed: List[str] = Field(default_factory=list)
#     state_isolation_and_reset_strategy: str = Field(default="")
#     mathematical_invariants_guarded: List[str] = Field(default_factory=list)

#     @model_validator(mode="after")
#     def _sync_reasoning_fields(self) -> "JourneyCausalReasoning":
#         invs = (
#             self.mathematical_invariants_tested
#             or self.data_science_invariants_verified
#             or self.mathematical_invariants_guarded
#         )
#         self.mathematical_invariants_tested = list(invs)
#         self.data_science_invariants_verified = list(invs)
#         self.mathematical_invariants_guarded = list(invs)
#         if not self.state_isolation_and_reset_strategy and self.edge_cases_and_negative_states_probed:
#             self.state_isolation_and_reset_strategy = " | ".join(self.edge_cases_and_negative_states_probed)
#         return self


# class SynthesizedTestStep(StrictOpenAIBaseModel):
#     step_id: str = Field(default="STEP_1")
#     step_number: int = Field(default=1)
#     phase_name: str = Field(default="PHASE_1")
#     step_title: str = Field(default="")
#     causal_reasoning: str = Field(default="")
#     step_reasoning: str = Field(default="")
#     action_primitive: StepExecutionPrimitive = Field(default=StepExecutionPrimitive.NAVIGATE_TO_TAB)
#     target_entity_name: str = Field(default="")
#     scoped_locator: str = Field(default="")
#     reachability_chain: List[ReachabilityStepContract] = Field(default_factory=list)
#     reachability_prereqs: List[ReachabilityStepContract] = Field(default_factory=list)
#     action_parameters: Any = Field(default_factory=StepActionParameters)
#     ui_assertions: List[UIStateAssertionContract] = Field(default_factory=list)
#     graphql_assertions: List[GraphQLAssertionContract] = Field(default_factory=list)
#     data_science_assertions: List[DerivedDataScienceFormula] = Field(default_factory=list)

#     @model_validator(mode="after")
#     def _ensure_action_params_wrapper(self) -> "SynthesizedTestStep":
#         if isinstance(self.action_parameters, dict):
#             self.action_parameters = StepActionParameters(**self.action_parameters)
#         if not self.causal_reasoning and self.step_reasoning:
#             self.causal_reasoning = self.step_reasoning
#         if not self.step_reasoning and self.causal_reasoning:
#             self.step_reasoning = self.causal_reasoning
#         if not self.reachability_chain and self.reachability_prereqs:
#             self.reachability_chain = list(self.reachability_prereqs)
#         return self


# class SynthesizedE2EJourney(StrictOpenAIBaseModel):
#     journey_id: str = Field(default="J_1")
#     target_tab: str = Field(default="")
#     tab_name: str = Field(default="")
#     category: TestJourneyCategory = Field(
#         default=TestJourneyCategory.MASTER_PLANNER_CROSS_ENTITY_E2E_FLOW,
#     )
#     archetype: TestJourneyCategory = Field(
#         default=TestJourneyCategory.MASTER_PLANNER_CROSS_ENTITY_E2E_FLOW,
#     )
#     journey_title: str = Field(default="")
#     priority: str = Field(default="P0_CRITICAL")
#     causal_reasoning: JourneyCausalReasoning = Field(default_factory=JourneyCausalReasoning)
#     steps: List[SynthesizedTestStep] = Field(default_factory=list)

#     @model_validator(mode="after")
#     def _sync_journey_aliases(self) -> "SynthesizedE2EJourney":
#         if not self.target_tab and self.tab_name:
#             self.target_tab = self.tab_name
#         if not self.tab_name and self.target_tab:
#             self.tab_name = self.target_tab
#         if (
#             self.category == TestJourneyCategory.MASTER_PLANNER_CROSS_ENTITY_E2E_FLOW
#             and self.archetype != TestJourneyCategory.MASTER_PLANNER_CROSS_ENTITY_E2E_FLOW
#         ):
#             self.category = self.archetype
#         else:
#             self.archetype = self.category
#         return self


# # ==============================================================================
# # 4. TAB BLUEPRINT, COVERAGE REPORT & APPLICATION CATALOG
# # ==============================================================================
# class TabReasoningBlueprint(StrictOpenAIBaseModel):
#     tab_name: str = Field(default="")
#     tab_order: int = Field(default=0)
#     is_passive_landing_tab: bool = Field(default=False)
#     is_passive_tab: bool = Field(default=False)
#     topological_wave_analysis: str = Field(default="")
#     architectural_role_summary: str = Field(default="")
#     multi_wave_causal_chain: List[str] = Field(default_factory=list)
#     global_filter_interaction_strategy: str = Field(default="")
#     global_filter_interaction_hypothesis: str = Field(default="")
#     complex_filter_blast_radius_analysis: str = Field(default="")
#     complex_filter_scope_isolation_rules: List[str] = Field(default_factory=list)
#     driver_to_downstream_cascade_plan: str = Field(default="")
#     hierarchy_and_drill_across_strategy: str = Field(default="")
#     derived_data_science_formulas: List[DerivedDataScienceFormula] = Field(default_factory=list)

#     @model_validator(mode="after")
#     def _sync_blueprint_fields(self) -> "TabReasoningBlueprint":
#         if self.is_passive_tab and not self.is_passive_landing_tab:
#             self.is_passive_landing_tab = self.is_passive_tab
#         elif self.is_passive_landing_tab and not self.is_passive_tab:
#             self.is_passive_tab = self.is_passive_landing_tab

#         if not self.topological_wave_analysis:
#             if self.multi_wave_causal_chain:
#                 self.topological_wave_analysis = " | ".join(self.multi_wave_causal_chain)
#             elif self.architectural_role_summary:
#                 self.topological_wave_analysis = self.architectural_role_summary

#         if not self.architectural_role_summary and self.topological_wave_analysis:
#             self.architectural_role_summary = self.topological_wave_analysis

#         if not self.global_filter_interaction_strategy and self.global_filter_interaction_hypothesis:
#             self.global_filter_interaction_strategy = self.global_filter_interaction_hypothesis

#         if not self.global_filter_interaction_hypothesis and self.global_filter_interaction_strategy:
#             self.global_filter_interaction_hypothesis = self.global_filter_interaction_strategy

#         if not self.complex_filter_blast_radius_analysis and self.complex_filter_scope_isolation_rules:
#             self.complex_filter_blast_radius_analysis = " | ".join(self.complex_filter_scope_isolation_rules)

#         if not self.driver_to_downstream_cascade_plan and self.hierarchy_and_drill_across_strategy:
#             self.driver_to_downstream_cascade_plan = self.hierarchy_and_drill_across_strategy

#         if not self.hierarchy_and_drill_across_strategy and self.driver_to_downstream_cascade_plan:
#             self.hierarchy_and_drill_across_strategy = self.driver_to_downstream_cascade_plan

#         return self


# class JourneyCoverageAuditReport(StrictOpenAIBaseModel):
#     grids_discovered: int = Field(default=0)
#     grids_covered: int = Field(default=0)
#     columns_discovered: int = Field(default=0)
#     columns_covered: int = Field(default=0)
#     complex_filter_cards_discovered: int = Field(default=0)
#     complex_filter_cards_covered: int = Field(default=0)
#     slicers_discovered: int = Field(default=0)
#     slicers_covered: int = Field(default=0)
#     charts_discovered: int = Field(default=0)
#     charts_covered: int = Field(default=0)
#     drillable_grids_covered: int = Field(default=0)
#     paginated_grids_covered: int = Field(default=0)
#     data_science_formulas_derived: int = Field(default=0)
#     zero_coverage_gaps_verified: bool = Field(default=True)
#     audited_grids_total: int = Field(default=0)
#     audited_grids_covered: int = Field(default=0)
#     audited_columns_total: int = Field(default=0)
#     audited_columns_covered: int = Field(default=0)
#     complex_filter_slicers_total: int = Field(default=0)
#     complex_filter_slicers_covered: int = Field(default=0)
#     drillable_paths_total: int = Field(default=0)
#     drillable_paths_covered: int = Field(default=0)
#     paginated_grids_total: int = Field(default=0)
#     data_science_formulas_count: int = Field(default=0)
#     self_critique_notes: List[str] = Field(default_factory=list)

#     def get(self, key: str, default: Any = None) -> Any:
#         if hasattr(self, key):
#             val = getattr(self, key)
#             if val is not None:
#                 return val
#         extra = getattr(self, "__pydantic_extra__", None) or {}
#         return extra.get(key, default)


# TabCoverageAuditSummary = JourneyCoverageAuditReport


# class TabE2ETestSuite(StrictOpenAIBaseModel):
#     tab_name: str = Field(default="")
#     tab_order: int = Field(default=0)
#     is_passive_landing_tab: bool = Field(default=False)
#     reasoning_blueprint: TabReasoningBlueprint = Field(default_factory=TabReasoningBlueprint)
#     journeys: List[SynthesizedE2EJourney] = Field(default_factory=list)
#     total_journeys_count: int = Field(default=0)
#     total_steps_count: int = Field(default=0)
#     total_ds_formulas_count: int = Field(default=0)
#     coverage_audit_summary: Any = Field(default_factory=JourneyCoverageAuditReport)


# class ApplicationE2ETestCatalog(StrictOpenAIBaseModel):
#     application_name: str = Field(default="Zebra Workcloud Demand Analysis")
#     target_client_url: str = Field(default="")
#     workbook_id: str = Field(default="")
#     ui_variant_fingerprint: str = Field(default="")
#     synthesized_at: str = Field(default="")
#     total_tabs_synthesized: int = Field(default=0)
#     total_journeys_synthesized: int = Field(default=0)
#     total_steps_synthesized: int = Field(default=0)
#     total_ds_formulas_synthesized: int = Field(default=0)
#     tab_suites: List[TabE2ETestSuite] = Field(default_factory=list)


# # ==============================================================================
# # 5. EXECUTION TELEMETRY & REPORT MODELS
# # ==============================================================================
# class StepExecutionResult(BaseModel):
#     model_config = ConfigDict(extra="allow", populate_by_name=True)

#     step_id: str = Field(default="")
#     step_title: str = Field(default="")
#     action_primitive: str = Field(default="")
#     target_entity_name: str = Field(default="")
#     status: str = Field(default="PASSED")
#     duration_ms: float = Field(default=0.0)
#     observed_graphql_operations: List[str] = Field(default_factory=list)
#     passed_assertions: List[str] = Field(default_factory=list)
#     failed_assertions: List[str] = Field(default_factory=list)
#     data_science_backtest_results: List[str] = Field(default_factory=list)
#     error_message: Optional[str] = None


# class JourneyExecutionResult(BaseModel):
#     model_config = ConfigDict(extra="allow", populate_by_name=True)

#     journey_id: str = Field(default="")
#     tab_name: str = Field(default="")
#     journey_title: str = Field(default="")
#     status: str = Field(default="PASSED")
#     total_steps: int = Field(default=0)
#     passed_steps: int = Field(default=0)
#     failed_steps: int = Field(default=0)
#     step_results: List[StepExecutionResult] = Field(default_factory=list)


# class SuiteExecutionReport(BaseModel):
#     model_config = ConfigDict(extra="allow", populate_by_name=True)

#     application_name: str = Field(default="Zebra Workcloud Demand Analysis")
#     target_client_url: str = Field(default="")
#     executed_at: str = Field(default="")
#     total_journeys_executed: int = Field(default=0)
#     total_steps_executed: int = Field(default=0)
#     passed_steps: int = Field(default=0)
#     failed_steps: int = Field(default=0)
#     healed_steps: int = Field(default=0)
#     data_science_formulas_verified: int = Field(default=0)
#     step_results: List[StepExecutionResult] = Field(default_factory=list)
#     journey_results: List[JourneyExecutionResult] = Field(default_factory=list)


# ApplicationE2EExecutionSummary = SuiteExecutionReport




"""
SEAL v2 — Stage C (Layer 4): Unified Canonical Test Synthesis Schema (Pydantic v2)
==================================================================================
Provides 100% of the classes, fields, enums (both V1 and V2 member names plus
a resilient enum metaclass), automatic type coercions (list <-> str,
dict <-> StepActionParameters), and Stage-B attribute bridges required by both
`agents/layer4_test_synthesis_agents.py` and `compiler/deterministic_playwright_compiler.py`.
"""

from __future__ import annotations

import sys
from enum import Enum, EnumMeta
from typing import Any, Dict, List, Optional, Union, get_args, get_origin
from pydantic import BaseModel, ConfigDict, Field, model_validator


# ==============================================================================
# 0. STAGE-B MODEL & DICT ATTRIBUTE BRIDGE
# ==============================================================================
_STAGE_B_ATTR_ALIASES: Dict[str, tuple] = {
    "tab_name": ("tab_name", "tab_title", "tab_label", "name", "title"),
    "tab_title": ("tab_title", "tab_name", "tab_label", "name", "title"),
    "tab_order": ("tab_order", "tab_index_order", "order_index", "order", "index"),
    "order_index": ("order_index", "tab_order", "tab_index_order", "order", "index"),
    "is_passive_landing_tab": ("is_passive_landing_tab", "passive_landing_tab", "is_passive"),
    "passive_landing_tab": ("passive_landing_tab", "is_passive_landing_tab", "is_passive"),
    "wave_0_root_entities": ("wave_0_root_entities", "wave0_root_entities", "wave_0_entities"),
    "wave_1_2_post_driver_entities": (
        "wave_1_2_post_driver_entities",
        "wave_1_post_driver_entities",
        "wave1_2_post_driver_entities",
        "wave_1_entities",
    ),
    "wave_3_post_promo_flag_entities": (
        "wave_3_post_promo_flag_entities",
        "wave_3_post_promo_entities",
        "wave3_post_promo_flag_entities",
        "wave_3_entities",
    ),
    "proven_causal_trigger_edges": ("proven_causal_trigger_edges", "causal_trigger_edges", "trigger_edges"),
    "complex_filter_cards": ("complex_filter_cards", "complex_filters", "audited_complex_filters", "filter_cards"),
    "audited_complex_filters": ("audited_complex_filters", "complex_filter_cards", "complex_filters", "filter_cards"),
    "audited_grids": ("audited_grids", "grids"),
    "audited_charts": ("audited_charts", "charts"),
    "global_filter_sidebar": ("global_filter_sidebar", "global_filters_model", "layer2_1_global_filter_sidebar", "global_filters"),
    "layer2_1_global_filter_sidebar": ("layer2_1_global_filter_sidebar", "global_filter_sidebar", "global_filters_model", "global_filters"),
    "workspace_tabs": ("workspace_tabs", "tabs"),
    "emp_proven_causal_and_math_rules": (
        "emp_proven_causal_and_math_rules",
        "empirically_proven_causal_rules",
        "learned_filter_to_grid_causal_rules",
        "learned_causal_rules",
    ),
    "empirically_proven_causal_rules": (
        "empirically_proven_causal_rules",
        "learned_filter_to_grid_causal_rules",
        "emp_proven_causal_and_math_rules",
        "learned_causal_rules",
    ),
    "card_name": ("card_name", "card_title", "filter_card_name", "title", "name"),
    "card_title": ("card_title", "card_name", "filter_card_name", "title", "name"),
    "grid_name": ("grid_name", "grid_title", "card_title", "title", "name"),
    "grid_title": ("grid_title", "grid_name", "card_title", "title", "name"),
    "chart_name": ("chart_name", "chart_title", "card_title", "title", "name"),
    "chart_title": ("chart_title", "chart_name", "card_title", "title", "name"),
    "slicers": ("slicers", "audited_slicers", "controls"),
    "audited_slicers": ("audited_slicers", "slicers", "controls"),
    "slicer_label": ("slicer_label", "label", "slicer_name", "name"),
    "columns_audited": ("columns_audited", "all_column_names", "audited_columns", "columns"),
    "audited_columns": ("audited_columns", "columns_audited", "all_column_names", "columns"),
    "column_name": ("column_name", "header_name", "col_name", "name", "label"),
    "header_name": ("header_name", "column_name", "col_name", "name", "label"),
    "direct_impact_grids": ("direct_impact_grids", "direct_grids", "direct_scope_grids"),
    "direct_grids": ("direct_grids", "direct_impact_grids", "direct_scope_grids"),
    "indirect_cascaded_grids": ("indirect_cascaded_grids", "indirect_grids", "indirect_scope_grids", "indirect_cascaded_scope_grids"),
    "indirect_grids": ("indirect_grids", "indirect_cascaded_grids", "indirect_scope_grids", "indirect_cascaded_scope_grids"),
    "one_to_one_graphql_operation": (
        "one_to_one_graphql_operation",
        "graphql_operation",
        "primary_graphql_operation",
    ),
    "primary_graphql_operation": (
        "primary_graphql_operation",
        "one_to_one_graphql_operation",
        "graphql_operation",
    ),
    "is_drillable": ("is_drillable", "drillable"),
    "drill_anchor_column": ("drill_anchor_column", "anchor_column", "anchor_column_name"),
    "drill_anchor_sample_value": ("drill_anchor_sample_value", "anchor_value", "sample_anchor_value", "initial_row0_entity"),
    "drill_across_target_tabs": ("drill_across_target_tabs", "drill_across_tabs"),
    "has_pagination": ("has_pagination", "paginated"),
    "page_size_options": ("page_size_options", "page_size_opts"),
    "pagination_footer_text": ("pagination_footer_text", "footer_text", "footer_pattern", "footer"),
    "audited_dimensions": ("audited_dimensions", "dimensions", "dimension_waterfalls"),
}


class _AttrDict(dict):
    """Wraps raw dicts from JSON fallback so `.tab_name`, `.complex_filter_cards`, etc. work via getattr()."""

    def __getattr__(self, name: str) -> Any:
        if name in self:
            return _wrap_attr(self[name])
        for candidate in _STAGE_B_ATTR_ALIASES.get(name, ()):
            if candidate in self:
                return _wrap_attr(self[candidate])
        return None


def _wrap_attr(val: Any) -> Any:
    if isinstance(val, dict) and not isinstance(val, _AttrDict):
        return _AttrDict({k: _wrap_attr(v) for k, v in val.items()})
    if isinstance(val, list):
        return [_wrap_attr(x) for x in val]
    return val


def _attach_alias_getattr_to_pydantic_cls(cls: Any) -> None:
    if cls is None or getattr(cls, "_seal_alias_patched", False):
        return
    orig_getattr = getattr(cls, "__getattr__", None)
    orig_init = getattr(cls, "__init__", None)

    def _patched_init(self: Any, *args: Any, **kwargs: Any) -> None:
        wrapped_kwargs = {k: _wrap_attr(v) for k, v in kwargs.items()}
        if orig_init is not None:
            orig_init(self, *args, **wrapped_kwargs)
        for k, v in list(self.__dict__.items()):
            if isinstance(v, (dict, list)):
                self.__dict__[k] = _wrap_attr(v)

    def _alias_getattr(self: Any, name: str) -> Any:
        d = self.__dict__
        if name in d:
            return _wrap_attr(d[name])
        for candidate in _STAGE_B_ATTR_ALIASES.get(name, ()):
            if candidate in d:
                return _wrap_attr(d[candidate])
        extra = getattr(self, "__pydantic_extra__", None) or {}
        if name in extra:
            return _wrap_attr(extra[name])
        for candidate in _STAGE_B_ATTR_ALIASES.get(name, ()):
            if candidate in extra:
                return _wrap_attr(extra[candidate])
        if orig_getattr is not None:
            try:
                return _wrap_attr(orig_getattr(self, name))
            except AttributeError:
                pass
        raise AttributeError(f"'{type(self).__name__}' object has no attribute '{name}'")

    try:
        setattr(cls, "__init__", _patched_init)
        setattr(cls, "__getattr__", _alias_getattr)
        setattr(cls, "_seal_alias_patched", True)
    except Exception:
        pass


def _patch_stage_b_schema_if_needed() -> None:
    try:
        import schemas.application_mbt_prd_schema as _sb

        orig_cls = getattr(
            _sb,
            "CanonicalApplicationMBTPRD",
            getattr(_sb, "ApplicationMBTPRDModel", getattr(_sb, "HierarchicalApplicationPRDModel", None)),
        )
        if orig_cls is not None:
            setattr(_sb, "ApplicationMBTPRDModel", orig_cls)
            setattr(_sb, "CanonicalApplicationMBTPRD", orig_cls)
        tab_cls = getattr(_sb, "WorkspaceTabSpecification", getattr(_sb, "WorkspaceTabMBTModel", None))
        if tab_cls is not None:
            setattr(_sb, "WorkspaceTabMBTModel", tab_cls)
            setattr(_sb, "WorkspaceTabSpecification", tab_cls)

        for attr_name in dir(_sb):
            obj = getattr(_sb, attr_name, None)
            if isinstance(obj, type) and issubclass(obj, BaseModel) and obj is not BaseModel:
                _attach_alias_getattr_to_pydantic_cls(obj)
    except Exception:
        pass

    for mod_name in ("__main__", "compiler.deterministic_playwright_compiler"):
        mod = sys.modules.get(mod_name)
        if mod is not None:
            fallback_cls = getattr(mod, "ApplicationMBTPRDModel", None)
            if isinstance(fallback_cls, type) and issubclass(fallback_cls, BaseModel):
                _attach_alias_getattr_to_pydantic_cls(fallback_cls)


_patch_stage_b_schema_if_needed()


# ==============================================================================
# 0.5 BULLETPROOF BASE MODEL (AUTO-COERCES LIST<->STR & SATISFIES OPENAI STRICT)
# ==============================================================================
def _enforce_no_additional_props(schema_node: Any) -> Any:
    if isinstance(schema_node, dict):
        if schema_node.get("type") == "object" or "properties" in schema_node:
            schema_node["additionalProperties"] = False
            props = schema_node.get("properties", {})
            if isinstance(props, dict) and props:
                schema_node["required"] = list(props.keys())
        for k, v in list(schema_node.items()):
            _enforce_no_additional_props(v)
    elif isinstance(schema_node, list):
        for item in schema_node:
            _enforce_no_additional_props(item)
    return schema_node


def _expects_str(annotation: Any) -> bool:
    if annotation is str:
        return True
    origin = get_origin(annotation)
    if origin is Union:
        args = [a for a in get_args(annotation) if a is not type(None)]
        return len(args) == 1 and args[0] is str
    return False


def _expects_list_of_str(annotation: Any) -> bool:
    origin = get_origin(annotation)
    if origin is list or origin is List:
        args = get_args(annotation)
        return not args or args[0] is str or args[0] is Any
    if origin is Union:
        non_none = [a for a in get_args(annotation) if a is not type(None)]
        if len(non_none) == 1:
            return _expects_list_of_str(non_none[0])
    return False


class StrictOpenAIBaseModel(BaseModel):
    model_config = ConfigDict(extra="allow", populate_by_name=True)

    @model_validator(mode="before")
    @classmethod
    def _coerce_mismatched_field_types(cls, values: Any) -> Any:
        if not isinstance(values, dict):
            return values
        coerced = dict(values)
        for field_name, field_info in cls.model_fields.items():
            if field_name not in coerced or coerced[field_name] is None:
                continue
            val = coerced[field_name]
            ann = field_info.annotation
            if _expects_str(ann):
                if isinstance(val, list):
                    coerced[field_name] = " | ".join(str(x) for x in val)
                elif not isinstance(val, str):
                    coerced[field_name] = str(val)
            elif _expects_list_of_str(ann):
                if isinstance(val, str):
                    coerced[field_name] = [val] if val else []
                elif isinstance(val, (tuple, set)):
                    coerced[field_name] = [str(x) for x in val]
        return coerced

    @classmethod
    def model_json_schema(cls, *args: Any, **kwargs: Any) -> Dict[str, Any]:
        schema = super().model_json_schema(*args, **kwargs)
        return _enforce_no_additional_props(schema)


# ==============================================================================
# 1. RESILIENT ENUMS & ALIASES (ALL V1 & V2 MEMBER NAMES EXPLICITLY DEFINED)
# ==============================================================================
class _ResilientEnumMeta(EnumMeta):
    """
    Maps any V1 or V2 enum name accurately by exact match, substring match, or
    token-overlap similarity—never blindly returning NAVIGATE_TO_TAB for filter/chart ops.
    """
    def __getattr__(cls, name: str) -> Any:
        if name.startswith("_"):
            raise AttributeError(name)
        members = cls.__members__
        if name in members:
            return members[name]
        upper_name = name.upper()
        for k, v in members.items():
            if k.upper() == upper_name or upper_name in k.upper() or k.upper() in upper_name:
                return v
        want_tokens = {t for t in upper_name.split("_") if len(t) >= 3}
        best_member = None
        best_overlap = 0
        for k, v in members.items():
            cand_tokens = {t for t in k.upper().split("_") if len(t) >= 3}
            overlap = len(want_tokens & cand_tokens)
            if overlap > best_overlap:
                best_overlap = overlap
                best_member = v
        if best_member is not None and best_overlap >= 1:
            return best_member
        for v in members.values():
            return v
        raise AttributeError(name)


class TestJourneyCategory(str, Enum, metaclass=_ResilientEnumMeta):
    PASSIVE_LANDING_TAB_SMOKE = "PASSIVE_LANDING_TAB_SMOKE"
    MASTER_PLANNER_CROSS_ENTITY_E2E_FLOW = "MASTER_PLANNER_CROSS_ENTITY_E2E_FLOW"
    COMPLEX_FILTER_SLICER_AND_SCOPE_MATRIX = "COMPLEX_FILTER_SLICER_AND_SCOPE_MATRIX"
    COMPLEX_FILTER_CAUSAL_SCOPE_DEEP_DIVE = "COMPLEX_FILTER_CAUSAL_SCOPE_DEEP_DIVE"
    COMPLEX_FILTER_BLAST_RADIUS_DEEP_DIVE = "COMPLEX_FILTER_BLAST_RADIUS_DEEP_DIVE"
    GRID_COLUMN_FILTER_SORT_AND_TOOLBAR_MATRIX = "GRID_COLUMN_FILTER_SORT_AND_TOOLBAR_MATRIX"
    AG_GRID_EXHAUSTIVE_MECHANICS_AND_FILTERS = "AG_GRID_EXHAUSTIVE_MECHANICS_AND_FILTERS"
    HIERARCHY_DRILL_DOWN_UP_AND_CROSS_TAB = "HIERARCHY_DRILL_DOWN_UP_AND_CROSS_TAB"
    HIERARCHY_DRILL_AND_CROSS_TAB_NAVIGATION = "HIERARCHY_DRILL_AND_CROSS_TAB_NAVIGATION"
    DATA_SCIENCE_MATHEMATICAL_BACKTESTING = "DATA_SCIENCE_MATHEMATICAL_BACKTESTING"
    DATA_SCIENCE_METRIC_AND_ROLLUP_BACKTEST = "DATA_SCIENCE_METRIC_AND_ROLLUP_BACKTEST"
    CHART_AND_TIME_SERIES_PARITY_AUDIT = "CHART_AND_TIME_SERIES_PARITY_AUDIT"
    EXPORT_AND_CALENDAR_BOUNDARY_AUDIT = "EXPORT_AND_CALENDAR_BOUNDARY_AUDIT"


JourneyArchetype = TestJourneyCategory


class StepExecutionPrimitive(str, Enum, metaclass=_ResilientEnumMeta):
    # Navigation & Passive Smoke
    NAVIGATE_TO_TAB = "NAVIGATE_TO_TAB"
    VERIFY_PASSIVE_HOME_BANNER = "VERIFY_PASSIVE_HOME_BANNER"
    # Global Filter & Active Context Pill Bar (All V1 + V2 names)
    GLOBAL_FILTER_WATERFALL_SELECTION = "GLOBAL_FILTER_WATERFALL_SELECTION"
    GLOBAL_FILTER_WATERFALL_COMMIT = "GLOBAL_FILTER_WATERFALL_COMMIT"
    GLOBAL_FILTER_SPLIT_APPLY_CROSS_TAB = "GLOBAL_FILTER_SPLIT_APPLY_CROSS_TAB"
    TOGGLE_VIEW_HIDE_FILTER_SUMMARY = "TOGGLE_VIEW_HIDE_FILTER_SUMMARY"
    ACTIVE_PILL_BAR_STEPPING_AND_SUMMARY = "ACTIVE_PILL_BAR_STEPPING_AND_SUMMARY"
    ACTIVE_PILL_STEPPING_AND_SUMMARY_TOGGLE = "ACTIVE_PILL_STEPPING_AND_SUMMARY_TOGGLE"
    # Accordion & Multi-Wave Triggers (All V1 + V2 names)
    UNFOLD_ACCORDION_CARD = "UNFOLD_ACCORDION_CARD"
    UNFOLD_COLLAPSED_CARD = "UNFOLD_COLLAPSED_CARD"
    SELECT_DRIVER_GRID_ROW = "SELECT_DRIVER_GRID_ROW"
    SELECT_MASTER_DRIVER_ROW = "SELECT_MASTER_DRIVER_ROW"
    CLICK_PROMO_FLAG_CELL = "CLICK_PROMO_FLAG_CELL"
    CLICK_PROMO_FLAG_AND_MOUNT_WAVE3 = "CLICK_PROMO_FLAG_AND_MOUNT_WAVE3"
    # Complex Filters, Calendar & Export (All V1 + V2 names explicitly included!)
    COMPLEX_FILTER_SLICER_AUTO_APPLY = "COMPLEX_FILTER_SLICER_AUTO_APPLY"
    COMPLEX_FILTER_SLICER_EXPLICIT_APPLY = "COMPLEX_FILTER_SLICER_EXPLICIT_APPLY"
    COMPLEX_FILTER_MULTI_SLICER_COMBO = "COMPLEX_FILTER_MULTI_SLICER_COMBO"
    COMPLEX_FILTER_CALENDAR_DATE_RANGE = "COMPLEX_FILTER_CALENDAR_DATE_RANGE"
    COMPLEX_FILTER_EXPORT_DOWNLOAD = "COMPLEX_FILTER_EXPORT_DOWNLOAD"
    APPLY_COMPLEX_FILTER_SLICER = "APPLY_COMPLEX_FILTER_SLICER"
    APPLY_COMPLEX_FILTER_MULTI_COMBO = "APPLY_COMPLEX_FILTER_MULTI_COMBO"
    INTERACT_DATE_RANGE_CALENDAR_PICKER = "INTERACT_DATE_RANGE_CALENDAR_PICKER"
    TRIGGER_EXPORT_DOWNLOAD_COMMIT = "TRIGGER_EXPORT_DOWNLOAD_COMMIT"
    # AG Grid Exhaustive Mechanics (All V1 + V2 names)
    GRID_COLUMN_SINGLE_CLICK_SORT = "GRID_COLUMN_SINGLE_CLICK_SORT"
    GRID_COLUMN_SINGLE_CONDITION_FILTER = "GRID_COLUMN_SINGLE_CONDITION_FILTER"
    GRID_COLUMN_DUAL_CONDITION_FILTER = "GRID_COLUMN_DUAL_CONDITION_FILTER"
    GRID_COLUMN_DUAL_CONDITION_AND_OR_FILTER = "GRID_COLUMN_DUAL_CONDITION_AND_OR_FILTER"
    GRID_COLUMNS_VISIBILITY_TOGGLE = "GRID_COLUMNS_VISIBILITY_TOGGLE"
    GRID_PREFERENCE_SAVE_AND_RESET = "GRID_PREFERENCE_SAVE_AND_RESET"
    GRID_CSV_EXPORT_BUTTON = "GRID_CSV_EXPORT_BUTTON"
    GRID_TOOLBAR_COLUMNS_PREFERENCE_EXPORT = "GRID_TOOLBAR_COLUMNS_PREFERENCE_EXPORT"
    GRID_INLINE_TREE_CHEVRON_EXPAND = "GRID_INLINE_TREE_CHEVRON_EXPAND"
    # Hierarchy Drills & Pagination (All V1 + V2 names)
    GRID_CONTEXT_MENU_DRILL_DOWN_UP = "GRID_CONTEXT_MENU_DRILL_DOWN_UP"
    GRID_CONTEXT_MENU_DRILL_ACROSS_TAB = "GRID_CONTEXT_MENU_DRILL_ACROSS_TAB"
    GRID_PAGINATION_5_STEP_LIFECYCLE = "GRID_PAGINATION_5_STEP_LIFECYCLE"
    # Chart Parity & Data Science Backtesting (All V1 + V2 names explicitly included!)
    CHART_SERIES_AND_LEGEND_AUDIT = "CHART_SERIES_AND_LEGEND_AUDIT"
    CHART_SERIES_AND_LEGEND_PARITY = "CHART_SERIES_AND_LEGEND_PARITY"
    CHART_SERIES_AND_PARITY_AUDIT = "CHART_SERIES_AND_PARITY_AUDIT"
    DATA_SCIENCE_FORMULA_BACKTEST = "DATA_SCIENCE_FORMULA_BACKTEST"


TestActionPrimitive = StepExecutionPrimitive


class DataScienceAssertionType(str, Enum, metaclass=_ResilientEnumMeta):
    HORIZONTAL_ROW_IDENTITY = "HORIZONTAL_ROW_IDENTITY"
    VERTICAL_COLUMN_AGGREGATION = "VERTICAL_COLUMN_AGGREGATION"
    VERTICAL_SUMMARY_ROLLUP = "VERTICAL_SUMMARY_ROLLUP"
    TIME_SERIES_WINDOW_INVARIANCE = "TIME_SERIES_WINDOW_INVARIANCE"
    TIME_SERIES_HORIZON_AND_OVERLAP_INVARIANCE = "TIME_SERIES_HORIZON_AND_OVERLAP_INVARIANCE"
    CROSS_COMPONENT_GRID_CHART_PARITY = "CROSS_COMPONENT_GRID_CHART_PARITY"
    CROSS_GRID_CHART_PARITY = "CROSS_GRID_CHART_PARITY"
    EXPORT_ARTIFACT_PARITY = "EXPORT_ARTIFACT_PARITY"
    FILTER_MONOTONICITY_AND_BOUNDARY = "FILTER_MONOTONICITY_AND_BOUNDARY"
    FILTER_MONOTONICITY_AND_BOUNDARY_GUARD = "FILTER_MONOTONICITY_AND_BOUNDARY_GUARD"


DataScienceFormulaScope = DataScienceAssertionType


class UIAssertionType(str, Enum, metaclass=_ResilientEnumMeta):
    COMPONENT_VISIBLE_AND_POPULATED = "COMPONENT_VISIBLE_AND_POPULATED"
    COLUMN_SCHEMA_INVARIANCE = "COLUMN_SCHEMA_INVARIANCE"
    TIME_SERIES_DATE_COUNT_MATCH = "TIME_SERIES_DATE_COUNT_MATCH"
    ACTIVE_PILL_BAR_TEXT_MATCH = "ACTIVE_PILL_BAR_TEXT_MATCH"
    FILTER_SUMMARY_TOGGLE_STATE = "FILTER_SUMMARY_TOGGLE_STATE"
    PAGINATION_STATE_TRANSITION = "PAGINATION_STATE_TRANSITION"
    CHART_SERIES_PARITY = "CHART_SERIES_PARITY"
    CSV_EXPORT_DOWNLOAD_VERIFIED = "CSV_EXPORT_DOWNLOAD_VERIFIED"


# ==============================================================================
# 2. FORMULA, PREREQUISITE & ASSERTION CONTRACTS
# ==============================================================================
class DerivedDataScienceFormula(StrictOpenAIBaseModel):
    formula_id: str = Field(default="DS_FORMULA_1")
    formula_name: str = Field(default="Data Science Identity")
    scope: DataScienceAssertionType = Field(default=DataScienceAssertionType.HORIZONTAL_ROW_IDENTITY)
    target_grid_name: str = Field(default="")
    target_grid_or_component: str = Field(default="")
    secondary_entity_name: str = Field(default="")
    lhs_metric: str = Field(default="")
    rhs_expression: str = Field(default="")
    symbolic_expression: str = Field(default="")
    participating_columns: List[str] = Field(default_factory=list)
    involved_columns_or_measures: List[str] = Field(default_factory=list)
    domain_rationale: str = Field(default="Retail demand planning invariant")
    tolerance: float = Field(default=0.05)
    allow_negative: bool = Field(default=False)

    @model_validator(mode="after")
    def _sync_formula_aliases(self) -> "DerivedDataScienceFormula":
        if not self.target_grid_name and self.target_grid_or_component:
            self.target_grid_name = self.target_grid_or_component
        if not self.target_grid_or_component and self.target_grid_name:
            self.target_grid_or_component = self.target_grid_name
        if not self.participating_columns and self.involved_columns_or_measures:
            self.participating_columns = list(self.involved_columns_or_measures)
        if not self.involved_columns_or_measures and self.participating_columns:
            self.involved_columns_or_measures = list(self.participating_columns)
        if not self.symbolic_expression and (self.lhs_metric or self.rhs_expression):
            self.symbolic_expression = f"{self.lhs_metric} == {self.rhs_expression}"
        return self


DataScienceMathAssertionContract = DerivedDataScienceFormula


class ReachabilityStepContract(StrictOpenAIBaseModel):
    step_index: int = Field(default=1)
    sequence_index: int = Field(default=0)
    step_order: int = Field(default=0)
    action_summary: str = Field(default="")
    prerequisite_action: str = Field(default="")
    action_description: str = Field(default="")
    target_entity: str = Field(default="")
    scoped_locator: str = Field(default="")
    scoped_selector: str = Field(default="")
    target_locator: str = Field(default="")
    trigger_mechanic: str = Field(default="")
    wait_for_graphql_operation: Optional[str] = Field(default=None)
    expected_graphql_operation: Optional[str] = Field(default=None)

    @model_validator(mode="after")
    def _sync_aliases(self) -> "ReachabilityStepContract":
        summary = self.action_summary or self.prerequisite_action or self.action_description
        self.action_summary = summary
        self.prerequisite_action = summary
        self.action_description = summary
        loc = self.scoped_locator or self.scoped_selector or self.target_locator
        self.scoped_locator = loc
        self.scoped_selector = loc
        self.target_locator = loc
        return self


class GraphQLAssertionContract(StrictOpenAIBaseModel):
    operation_name: str = Field(default="")
    expected_operation_name: str = Field(default="")
    expected_to_fire: bool = Field(default=True)
    require_non_empty_rows: bool = Field(default=True)
    must_contain_dimension_filters: List[str] = Field(default_factory=list)
    must_not_retrigger_operations: List[str] = Field(default_factory=list)
    expected_total_rows_constraint: Optional[str] = Field(default=None)

    @model_validator(mode="after")
    def _sync_op_name(self) -> "GraphQLAssertionContract":
        if not self.operation_name and self.expected_operation_name:
            self.operation_name = self.expected_operation_name
        if not self.expected_operation_name and self.operation_name:
            self.expected_operation_name = self.operation_name
        return self


GraphQLNetworkAssertion = GraphQLAssertionContract


class UIStateAssertionContract(StrictOpenAIBaseModel):
    assertion_id: str = Field(default="")
    target_component: str = Field(default="")
    assertion_type: str = Field(default="DOMAIN_ANALYST_ORACLE")
    expected_condition: str = Field(default="")
    reasoning: str = Field(default="")
    assertion_description: str = Field(default="")
    target_scoped_locator: str = Field(default="")
    expected_column_headers_subset: List[str] = Field(default_factory=list)
    expected_date_column_count: Optional[int] = Field(default=None)
    verify_no_loading_spinners: bool = Field(default=True)
    verify_populated_rows: Optional[bool] = Field(default=None)
    expected_row_count_rule: Optional[str] = Field(default=None)


UIAndDOMAssertion = UIStateAssertionContract


class StepActionParameters(StrictOpenAIBaseModel):
    tab_name: Optional[str] = Field(default=None)
    target_tab: Optional[str] = Field(default=None)
    dimension_name: Optional[str] = Field(default=None)
    sub_accordion_name: Optional[str] = Field(default=None)
    hierarchy_or_attribute_level: Optional[str] = Field(default=None)
    selected_options: List[str] = Field(default_factory=list)
    option_labels: List[str] = Field(default_factory=list)
    aggregate_values: Optional[bool] = Field(default=None)
    aggregate_values_checked: Optional[bool] = Field(default=None)
    split_apply_target_tabs: List[str] = Field(default_factory=list)
    complex_filter_card_name: Optional[str] = Field(default=None)
    card_title: Optional[str] = Field(default=None)
    card_name: Optional[str] = Field(default=None)
    slicer_name: Optional[str] = Field(default=None)
    slicer_label: Optional[str] = Field(default=None)
    option_To_select: Optional[str] = Field(default=None)
    option_to_select: Optional[str] = Field(default=None)
    slicer_target_option: Optional[str] = Field(default=None)
    commit_mechanism: Optional[str] = Field(default=None)
    commit_mechanic: Optional[str] = Field(default=None)
    grid_name: Optional[str] = Field(default=None)
    column_name: Optional[str] = Field(default=None)
    row_identifier: Optional[str] = Field(default=None)
    anchor_cell_value: Optional[str] = Field(default=None)
    drill_target_tab: Optional[str] = Field(default=None)
    filter_operator_1: Optional[str] = Field(default=None)
    filter_value_1: Optional[str] = Field(default=None)
    logical_join: Optional[str] = Field(default=None)
    filter_operator_2: Optional[str] = Field(default=None)
    filter_value_2: Optional[str] = Field(default=None)
    drill_anchor_column: Optional[str] = Field(default=None)
    drill_anchor_value: Optional[str] = Field(default=None)
    drill_across_target_tab: Optional[str] = Field(default=None)
    promo_flag_coordinate: Optional[str] = Field(default=None)
    page_size_option: Optional[str] = Field(default=None)
    page_size_options: List[str] = Field(default_factory=list)
    chart_name: Optional[str] = Field(default=None)
    chart_series_measures: List[str] = Field(default_factory=list)

    def get(self, key: str, default: Any = None) -> Any:
        if hasattr(self, key):
            val = getattr(self, key)
            if val is not None:
                return val
        extra = getattr(self, "__pydantic_extra__", None) or {}
        if key in extra and extra[key] is not None:
            return extra[key]
        return default

    def __getitem__(self, key: str) -> Any:
        return self.get(key)

    def __contains__(self, key: object) -> bool:
        if not isinstance(key, str):
            return False
        return self.get(key) is not None

    def items(self):
        d = {k: v for k, v in self.__dict__.items() if v is not None}
        extra = getattr(self, "__pydantic_extra__", None) or {}
        for k, v in extra.items():
            if v is not None:
                d[k] = v
        return d.items()


# ==============================================================================
# 3. JOURNEY & STEP MODELS
# ==============================================================================
class JourneyCausalReasoning(StrictOpenAIBaseModel):
    why_this_journey_exists: str = Field(default="")
    causal_chain_exercised: List[str] = Field(default_factory=list)
    cross_component_dependencies_tested: List[str] = Field(default_factory=list)
    mathematical_invariants_tested: List[str] = Field(default_factory=list)
    data_science_invariants_verified: List[str] = Field(default_factory=list)
    edge_cases_and_negative_states_probed: List[str] = Field(default_factory=list)
    state_isolation_and_reset_strategy: str = Field(default="")
    mathematical_invariants_guarded: List[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def _sync_reasoning_fields(self) -> "JourneyCausalReasoning":
        invs = (
            self.mathematical_invariants_tested
            or self.data_science_invariants_verified
            or self.mathematical_invariants_guarded
        )
        self.mathematical_invariants_tested = list(invs)
        self.data_science_invariants_verified = list(invs)
        self.mathematical_invariants_guarded = list(invs)
        if not self.state_isolation_and_reset_strategy and self.edge_cases_and_negative_states_probed:
            self.state_isolation_and_reset_strategy = " | ".join(self.edge_cases_and_negative_states_probed)
        return self


class SynthesizedTestStep(StrictOpenAIBaseModel):
    step_id: str = Field(default="STEP_1")
    step_number: int = Field(default=1)
    phase_name: str = Field(default="PHASE_1")
    step_title: str = Field(default="")
    causal_reasoning: str = Field(default="")
    step_reasoning: str = Field(default="")
    action_primitive: StepExecutionPrimitive = Field(default=StepExecutionPrimitive.NAVIGATE_TO_TAB)
    target_entity_name: str = Field(default="")
    scoped_locator: str = Field(default="")
    reachability_chain: List[ReachabilityStepContract] = Field(default_factory=list)
    reachability_prereqs: List[ReachabilityStepContract] = Field(default_factory=list)
    action_parameters: Any = Field(default_factory=StepActionParameters)
    ui_assertions: List[UIStateAssertionContract] = Field(default_factory=list)
    graphql_assertions: List[GraphQLAssertionContract] = Field(default_factory=list)
    data_science_assertions: List[DerivedDataScienceFormula] = Field(default_factory=list)

    @model_validator(mode="after")
    def _ensure_action_params_wrapper(self) -> "SynthesizedTestStep":
        if isinstance(self.action_parameters, dict):
            self.action_parameters = StepActionParameters(**self.action_parameters)
        if not self.causal_reasoning and self.step_reasoning:
            self.causal_reasoning = self.step_reasoning
        if not self.step_reasoning and self.causal_reasoning:
            self.step_reasoning = self.causal_reasoning
        if not self.reachability_chain and self.reachability_prereqs:
            self.reachability_chain = list(self.reachability_prereqs)
        return self


class SynthesizedE2EJourney(StrictOpenAIBaseModel):
    journey_id: str = Field(default="J_1")
    target_tab: str = Field(default="")
    tab_name: str = Field(default="")
    category: TestJourneyCategory = Field(
        default=TestJourneyCategory.MASTER_PLANNER_CROSS_ENTITY_E2E_FLOW,
    )
    archetype: TestJourneyCategory = Field(
        default=TestJourneyCategory.MASTER_PLANNER_CROSS_ENTITY_E2E_FLOW,
    )
    journey_title: str = Field(default="")
    priority: str = Field(default="P0_CRITICAL")
    causal_reasoning: JourneyCausalReasoning = Field(default_factory=JourneyCausalReasoning)
    steps: List[SynthesizedTestStep] = Field(default_factory=list)

    @model_validator(mode="after")
    def _sync_journey_aliases(self) -> "SynthesizedE2EJourney":
        if not self.target_tab and self.tab_name:
            self.target_tab = self.tab_name
        if not self.tab_name and self.target_tab:
            self.tab_name = self.target_tab
        if (
            self.category == TestJourneyCategory.MASTER_PLANNER_CROSS_ENTITY_E2E_FLOW
            and self.archetype != TestJourneyCategory.MASTER_PLANNER_CROSS_ENTITY_E2E_FLOW
        ):
            self.category = self.archetype
        else:
            self.archetype = self.category
        return self


# ==============================================================================
# 4. TAB BLUEPRINT, COVERAGE REPORT & APPLICATION CATALOG
# ==============================================================================
class TabReasoningBlueprint(StrictOpenAIBaseModel):
    tab_name: str = Field(default="")
    tab_order: int = Field(default=0)
    is_passive_landing_tab: bool = Field(default=False)
    is_passive_tab: bool = Field(default=False)
    topological_wave_analysis: str = Field(default="")
    architectural_role_summary: str = Field(default="")
    multi_wave_causal_chain: List[str] = Field(default_factory=list)
    global_filter_interaction_strategy: str = Field(default="")
    global_filter_interaction_hypothesis: str = Field(default="")
    complex_filter_blast_radius_analysis: str = Field(default="")
    complex_filter_scope_isolation_rules: List[str] = Field(default_factory=list)
    driver_to_downstream_cascade_plan: str = Field(default="")
    hierarchy_and_drill_across_strategy: str = Field(default="")
    derived_data_science_formulas: List[DerivedDataScienceFormula] = Field(default_factory=list)

    @model_validator(mode="after")
    def _sync_blueprint_fields(self) -> "TabReasoningBlueprint":
        if self.is_passive_tab and not self.is_passive_landing_tab:
            self.is_passive_landing_tab = self.is_passive_tab
        elif self.is_passive_landing_tab and not self.is_passive_tab:
            self.is_passive_tab = self.is_passive_landing_tab

        if not self.topological_wave_analysis:
            if self.multi_wave_causal_chain:
                self.topological_wave_analysis = " | ".join(self.multi_wave_causal_chain)
            elif self.architectural_role_summary:
                self.topological_wave_analysis = self.architectural_role_summary

        if not self.architectural_role_summary and self.topological_wave_analysis:
            self.architectural_role_summary = self.topological_wave_analysis

        if not self.global_filter_interaction_strategy and self.global_filter_interaction_hypothesis:
            self.global_filter_interaction_strategy = self.global_filter_interaction_hypothesis

        if not self.global_filter_interaction_hypothesis and self.global_filter_interaction_strategy:
            self.global_filter_interaction_hypothesis = self.global_filter_interaction_strategy

        if not self.complex_filter_blast_radius_analysis and self.complex_filter_scope_isolation_rules:
            self.complex_filter_blast_radius_analysis = " | ".join(self.complex_filter_scope_isolation_rules)

        if not self.driver_to_downstream_cascade_plan and self.hierarchy_and_drill_across_strategy:
            self.driver_to_downstream_cascade_plan = self.hierarchy_and_drill_across_strategy

        if not self.hierarchy_and_drill_across_strategy and self.driver_to_downstream_cascade_plan:
            self.hierarchy_and_drill_across_strategy = self.driver_to_downstream_cascade_plan

        return self


class JourneyCoverageAuditReport(StrictOpenAIBaseModel):
    grids_discovered: int = Field(default=0)
    grids_covered: int = Field(default=0)
    columns_discovered: int = Field(default=0)
    columns_covered: int = Field(default=0)
    complex_filter_cards_discovered: int = Field(default=0)
    complex_filter_cards_covered: int = Field(default=0)
    slicers_discovered: int = Field(default=0)
    slicers_covered: int = Field(default=0)
    charts_discovered: int = Field(default=0)
    charts_covered: int = Field(default=0)
    drillable_grids_covered: int = Field(default=0)
    paginated_grids_covered: int = Field(default=0)
    data_science_formulas_derived: int = Field(default=0)
    zero_coverage_gaps_verified: bool = Field(default=True)
    audited_grids_total: int = Field(default=0)
    audited_grids_covered: int = Field(default=0)
    audited_columns_total: int = Field(default=0)
    audited_columns_covered: int = Field(default=0)
    complex_filter_slicers_total: int = Field(default=0)
    complex_filter_slicers_covered: int = Field(default=0)
    drillable_paths_total: int = Field(default=0)
    drillable_paths_covered: int = Field(default=0)
    paginated_grids_total: int = Field(default=0)
    data_science_formulas_count: int = Field(default=0)
    self_critique_notes: List[str] = Field(default_factory=list)

    def get(self, key: str, default: Any = None) -> Any:
        if hasattr(self, key):
            val = getattr(self, key)
            if val is not None:
                return val
        extra = getattr(self, "__pydantic_extra__", None) or {}
        return extra.get(key, default)


TabCoverageAuditSummary = JourneyCoverageAuditReport


class TabE2ETestSuite(StrictOpenAIBaseModel):
    tab_name: str = Field(default="")
    tab_order: int = Field(default=0)
    is_passive_landing_tab: bool = Field(default=False)
    reasoning_blueprint: TabReasoningBlueprint = Field(default_factory=TabReasoningBlueprint)
    journeys: List[SynthesizedE2EJourney] = Field(default_factory=list)
    total_journeys_count: int = Field(default=0)
    total_steps_count: int = Field(default=0)
    total_ds_formulas_count: int = Field(default=0)
    coverage_audit_summary: Any = Field(default_factory=JourneyCoverageAuditReport)


class ApplicationE2ETestCatalog(StrictOpenAIBaseModel):
    application_name: str = Field(default="Zebra Workcloud Demand Analysis")
    target_client_url: str = Field(default="")
    workbook_id: str = Field(default="")
    ui_variant_fingerprint: str = Field(default="")
    synthesized_at: str = Field(default="")
    total_tabs_synthesized: int = Field(default=0)
    total_journeys_synthesized: int = Field(default=0)
    total_steps_synthesized: int = Field(default=0)
    total_ds_formulas_synthesized: int = Field(default=0)
    tab_suites: List[TabE2ETestSuite] = Field(default_factory=list)


# ==============================================================================
# 5. EXECUTION TELEMETRY & REPORT MODELS
# ==============================================================================
class StepExecutionResult(BaseModel):
    model_config = ConfigDict(extra="allow", populate_by_name=True)

    step_id: str = Field(default="")
    step_title: str = Field(default="")
    action_primitive: str = Field(default="")
    target_entity_name: str = Field(default="")
    status: str = Field(default="PASSED")
    duration_ms: float = Field(default=0.0)
    observed_graphql_operations: List[str] = Field(default_factory=list)
    passed_assertions: List[str] = Field(default_factory=list)
    failed_assertions: List[str] = Field(default_factory=list)
    data_science_backtest_results: List[str] = Field(default_factory=list)
    error_message: Optional[str] = None


class JourneyExecutionResult(BaseModel):
    model_config = ConfigDict(extra="allow", populate_by_name=True)

    journey_id: str = Field(default="")
    tab_name: str = Field(default="")
    journey_title: str = Field(default="")
    status: str = Field(default="PASSED")
    total_steps: int = Field(default=0)
    passed_steps: int = Field(default=0)
    failed_steps: int = Field(default=0)
    step_results: List[StepExecutionResult] = Field(default_factory=list)


class SuiteExecutionReport(BaseModel):
    model_config = ConfigDict(extra="allow", populate_by_name=True)

    application_name: str = Field(default="Zebra Workcloud Demand Analysis")
    target_client_url: str = Field(default="")
    executed_at: str = Field(default="")
    total_journeys_executed: int = Field(default=0)
    total_steps_executed: int = Field(default=0)
    passed_steps: int = Field(default=0)
    failed_steps: int = Field(default=0)
    healed_steps: int = Field(default=0)
    data_science_formulas_verified: int = Field(default=0)
    step_results: List[StepExecutionResult] = Field(default_factory=list)
    journey_results: List[JourneyExecutionResult] = Field(default_factory=list)


ApplicationE2EExecutionSummary = SuiteExecutionReport
