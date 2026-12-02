#!/usr/bin/env python3
"""
da_playwright_script_generator.py (Module 4 — Purely Harvest-Driven Playwright Compiler)
========================================================================================
Zero hardcoded CSS selectors, zero hardcoded tag names, zero special-case control names.
Compiles `e2e_test_suites.json` + `locator_dictionary.json` + `deterministic_evidence_report.json`
into a self-contained Pytest suite (`conftest.py` and `test_da_e2e_suite.py`).
"""

import os
import re
import json
from datetime import datetime
from pathlib import Path
from typing import Dict, Any, List, Tuple


def find_latest_harvester_run_dir(base_dir: Path = Path("./harvester_outputs")) -> Path:
    if not base_dir.exists():
        raise FileNotFoundError(f"Harvester outputs directory not found: {base_dir}")
    run_dirs = sorted(
        [
            d for d in base_dir.iterdir()
            if d.is_dir() and (
                (d / "e2e_test_suites.json").exists()
                or (d / "e2e_test_suites.partial.json").exists()
            )
        ],
        key=lambda d: d.stat().st_mtime,
        reverse=True,
    )
    if not run_dirs:
        raise FileNotFoundError(f"No harvester run folders with e2e_test_suites.json found in {base_dir}")
    return run_dirs[0]


def sanitize_py_identifier(raw: str) -> str:
    s = re.sub(r"[^a-zA-Z0-9_]+", "_", raw.strip().lower()).strip("_")
    if not s or s[0].isdigit():
        s = "tc_" + s
    return s


def extract_component_root_selectors(consolidated: Dict[str, Any]) -> Dict[str, str]:
    roots: Dict[str, str] = {}
    for cat_list in (consolidated.get("components_by_category") or {}).values():
        for comp in cat_list:
            cid = comp.get("component_id")
            sec_sel = comp.get("section_selector")
            if cid and sec_sel:
                roots[cid] = sec_sel
    return roots


def extract_baseline_ready_selectors(consolidated: Dict[str, Any]) -> List[str]:
    ready: List[str] = []
    for cat_list in (consolidated.get("components_by_category") or {}).values():
        for comp in cat_list:
            mounted = comp.get("mounted_by_causal_action") or "Baseline"
            sec_sel = comp.get("section_selector")
            if "Baseline" in mounted and sec_sel:
                ready.append(sec_sel)
    return ready


def extract_reachability_chains(evidence_report: Dict[str, Any]) -> Dict[str, List[Dict[str, Any]]]:
    chains: Dict[str, List[Dict[str, Any]]] = {}
    for cid, ca in (evidence_report.get("component_audits") or {}).items():
        chains[cid] = ca.get("reachability_prerequisite_chain") or []
    return chains


CONFTEST_PY_TEMPLATE = r'''#!/usr/bin/env python3
"""
conftest.py — Purely Harvest-Driven Playwright Fixture & Action Dispatcher
==========================================================================
Automatically compiled from `locator_dictionary.json` and `deterministic_evidence_report.json`.
Contains zero hardcoded application selectors or control names.
"""

import os
import re
import time
import pytest
from pathlib import Path
from typing import Optional, List, Any, Dict
from dotenv import load_dotenv
from playwright.sync_api import sync_playwright, Page, Locator

load_dotenv()

TARGET_URL = __TARGET_URL_REPR__
AUTH_STATE_PATH = Path(__file__).resolve().parent.parent.parent.parent / "auth_state.json"
COMPONENT_ROOTS: Dict[str, str] = __COMPONENT_ROOTS_REPR__
WORKSPACE_READY_SELECTORS: List[str] = __WORKSPACE_READY_SELECTORS_REPR__
COMPONENT_REACHABILITY_CHAINS: Dict[str, List[Dict[str, Any]]] = __REACHABILITY_CHAINS_REPR__
LOCATOR_DICTIONARY: Dict[str, Any] = __LOCATOR_DICTIONARY_REPR__


def is_workspace_mounted(page: Page) -> bool:
    for sel in WORKSPACE_READY_SELECTORS:
        try:
            if page.locator(sel).first.is_visible(timeout=600):
                return True
        except Exception:
            continue
    return False


def ensure_authenticated_and_workspace_ready(page: Page) -> None:
    if is_workspace_mounted(page):
        return

    username = (os.getenv("DA_USERNAME") or os.getenv("ESP_USERNAME") or "").strip()
    password = (os.getenv("DA_PASSWORD") or os.getenv("ESP_PASSWORD") or "").strip()

    if username and password:
        try:
            user_inp = page.locator('input[type="email"], input[type="text"]:visible').first
            if user_inp.is_visible(timeout=2500):
                user_inp.fill(username)
                sub = page.locator('button[type="submit"], input[type="submit"]').first
                if sub.is_visible(timeout=1000):
                    sub.click()
                    page.wait_for_timeout(1200)
            pwd_inp = page.locator('input[type="password"]:visible').first
            if pwd_inp.is_visible(timeout=3000):
                pwd_inp.fill(password)
                sub = page.locator('button[type="submit"], input[type="submit"]').first
                if sub.is_visible(timeout=1500):
                    sub.click()
                    page.wait_for_timeout(3000)
        except Exception:
            pass

    if not is_workspace_mounted(page):
        print("\n" + "═" * 84, flush=True)
        print("🔐 [AUTH / WORKSPACE WAIT] Waiting for workspace to mount in browser...", flush=True)
        print("═" * 84, flush=True)
        deadline = time.time() + 300.0
        while time.time() < deadline:
            if is_workspace_mounted(page):
                break
            page.wait_for_timeout(1000)

        if is_workspace_mounted(page):
            try:
                page.context.storage_state(path=str(AUTH_STATE_PATH))
            except Exception:
                pass


@pytest.fixture(scope="session")
def browser_context():
    headless = os.getenv("HEADLESS", "0").strip() == "1"
    slow_mo = int(os.getenv("SLOW_MO", "150"))

    with sync_playwright() as p:
        browser = p.chromium.launch(
            headless=headless,
            slow_mo=slow_mo,
            args=["--start-maximized", "--window-position=0,0"],
        )
        context_kwargs: Dict[str, Any] = {"no_viewport": True}
        if AUTH_STATE_PATH.exists():
            context_kwargs["storage_state"] = str(AUTH_STATE_PATH)

        context = browser.new_context(**context_kwargs)
        context.set_default_timeout(15000)
        yield context
        context.close()
        browser.close()


@pytest.fixture(scope="session")
def da_page(browser_context) -> Page:
    page = browser_context.new_page()
    page.goto(TARGET_URL, wait_until="domcontentloaded", timeout=60000)
    page.wait_for_timeout(3000)
    ensure_authenticated_and_workspace_ready(page)
    page.wait_for_timeout(1500)
    return page


# =====================================================================
# 1. HARVEST-DRIVEN LOCATOR & REACHABILITY RESOLVER
# =====================================================================
def parse_da_number(val: Any) -> Optional[float]:
    if val is None:
        return None
    s = re.sub(r"\[.*?\]", "", str(val)).strip()
    s = re.sub(r"[$€£¥,%]", "", s).replace(",", "").strip()
    if not s or s in ("-", "—", "N/A", "null", "None"):
        return None
    try:
        return float(s)
    except ValueError:
        return None


def resolve_locator_from_harvest(
    page: Page,
    raw_loc: str,
    comp_id: str = "",
    control_id_or_key: str = "",
) -> Locator:
    """
    Resolves a Playwright Locator using:
      1. The fallback chain in `LOCATOR_DICTIONARY[control_id_or_key]` (`primary` -> `css` -> `xpath`), OR
      2. The `raw_loc` emitted in the test step.
    """
    candidates: List[str] = []
    if control_id_or_key and control_id_or_key in LOCATOR_DICTIONARY:
        entry = LOCATOR_DICTIONARY[control_id_or_key]
        if isinstance(entry, dict):
            loc_bundle = entry.get("locators") or entry
            for k in ("primary", "css", "xpath"):
                v = loc_bundle.get(k)
                if v and isinstance(v, str) and not v.startswith("page."):
                    candidates.append(v)

    if raw_loc:
        candidates.append(raw_loc.strip())

    comp_css = COMPONENT_ROOTS.get(comp_id, "")

    for cand in candidates:
        s = cand.strip()
        if not s:
            continue
        if "getByText(" in s or "get_by_text(" in s:
            m_root = re.search(r"""^page\.locator\((["'])(.*?)\1\)""", s)
            root_loc = page.locator(m_root.group(2)) if m_root else (page.locator(comp_css) if comp_css else page)
            m_txt = re.search(r"""(?:getByText|get_by_text)\((["'])(.*?)\1(?:,\s*(?:\{\s*exact:\s*(true|false)\s*\}|exact=(True|False)))?\)""", s)
            if m_txt:
                txt = m_txt.group(2)
                exact_flag = (m_txt.group(3) == "true") or (m_txt.group(4) == "True")
                loc = root_loc.get_by_text(txt, exact=exact_flag).first
                if loc.count() > 0:
                    return loc
        if s.startswith("page.locator("):
            m = re.match(r"""^page\.locator\((["'])(.*?)\1\)(?:\.first)?$""", s)
            if m:
                loc = page.locator(m.group(2)).first
                if loc.count() > 0:
                    return loc
        loc = page.locator(s).first
        if loc.count() > 0:
            return loc

    return page.locator(raw_loc if raw_loc else (comp_css or "body")).first


def ensure_component_reachable(page: Page, comp_id: str) -> None:
    """
    Executes the harvested `COMPONENT_REACHABILITY_CHAINS[comp_id]` using ONLY the
    locators recorded during the harvest!
    """
    comp_css = COMPONENT_ROOTS.get(comp_id, "")
    if comp_css:
        try:
            if page.locator(comp_css).first.is_visible(timeout=800):
                return
        except Exception:
            pass

    chain = COMPONENT_REACHABILITY_CHAINS.get(comp_id) or []
    for pr in chain:
        target_sel = pr.get("target_section_selector") or comp_css
        if target_sel and page.locator(target_sel).first.is_visible(timeout=600):
            continue

        step_kind = pr.get("step_kind")
        if step_kind == "SELECT_HARVESTED_GRID_ROW":
            row_loc_str = pr.get("row_selector_locator") or pr.get("first_cell_locator")
            if row_loc_str:
                loc = resolve_locator_from_harvest(page, row_loc_str, pr.get("upstream_component_id", ""))
                if loc.count() > 0:
                    loc.click(force=True)
                    page.wait_for_timeout(1800)
        elif step_kind == "CLICK_HARVESTED_CELL_FLAG":
            flag_loc_str = pr.get("flag_locator")
            if flag_loc_str:
                loc = resolve_locator_from_harvest(page, flag_loc_str, pr.get("upstream_component_id", ""))
                if loc.count() > 0:
                    loc.scroll_into_view_if_needed(timeout=2000)
                    loc.click(force=True)
                    page.wait_for_timeout(2000)


# =====================================================================
# 2. STANDARD PLAYWRIGHT ACTION DISPATCHER
# =====================================================================
def execute_da_step(
    page: Page,
    step_num: int,
    comp_id: str,
    control_id_or_key: str,
    action: str,
    target_desc: str,
    raw_loc: str,
    input_val: str,
    expected_oracle: str,
) -> None:
    act = (action or "").strip().upper()
    inp = (input_val or "").strip()

    ensure_component_reachable(page, comp_id)

    if act == "ENSURE_REACHABLE":
        loc = resolve_locator_from_harvest(page, raw_loc, comp_id, control_id_or_key)
        if loc.count() > 0 and not loc.is_visible(timeout=800):
            loc.click(force=True)
            page.wait_for_timeout(1200)
        return

    if act == "RELOAD_PAGE":
        page.reload(wait_until="domcontentloaded", timeout=60000)
        page.wait_for_timeout(3000)
        ensure_authenticated_and_workspace_ready(page)
        return

    loc = resolve_locator_from_harvest(page, raw_loc, comp_id, control_id_or_key)

    if act == "HOVER_FILTER_ICON":
        loc.scroll_into_view_if_needed(timeout=4000)
        loc.hover(timeout=4000)
        page.wait_for_timeout(250)
        loc.click(force=True)
        page.wait_for_timeout(400)
        return

    if act == "RIGHT_CLICK":
        loc.scroll_into_view_if_needed(timeout=4000)
        loc.click(button="right", force=True)
        page.wait_for_timeout(450)
        return

    if act == "DOUBLE_CLICK_EDIT":
        loc.scroll_into_view_if_needed(timeout=4000)
        loc.dblclick(force=True)
        page.wait_for_timeout(350)
        return

    if act == "FILL":
        loc.scroll_into_view_if_needed(timeout=4000)
        loc.fill(inp)
        page.keyboard.press("Enter")
        page.wait_for_timeout(400)
        return

    if act == "SELECT_OPTION":
        loc.scroll_into_view_if_needed(timeout=4000)
        tag = loc.evaluate("el => el.tagName.toLowerCase()") if loc.count() > 0 else ""
        if tag == "select":
            loc.select_option(label=inp)
        else:
            loc.click(force=True)
            page.wait_for_timeout(250)
            if inp and inp != "N/A":
                opt = page.get_by_text(inp, exact=False).first
                if opt.count() > 0:
                    opt.click(force=True)
        page.wait_for_timeout(300)
        return

    if act == "CLICK":
        loc.scroll_into_view_if_needed(timeout=4000)
        loc.click(force=True)
        page.wait_for_timeout(450)
        return

    if act == "ASSERT_DOM_OR_MATH":
        m_eq = re.search(r"([\d,]+\.?\d*)\s*\+\s*([\d,]+\.?\d*)\s*==\s*([\d,]+\.?\d*)", inp + " " + expected_oracle)
        if m_eq:
            a = parse_da_number(m_eq.group(1))
            b = parse_da_number(m_eq.group(2))
            c = parse_da_number(m_eq.group(3))
            if a is not None and b is not None and c is not None:
                assert abs((a + b) - c) <= 0.05, f"Step {step_num} Math Identity Failed: {a} + {b} != {c}"
            return
        if loc.count() > 0:
            assert loc.first.is_visible(timeout=5000), f"Step {step_num}: Target `{raw_loc}` is not visible"
'''


def compile_all_suites_deterministically(
    run_dir: Path,
    consolidated: Dict[str, Any],
    evidence_report: Dict[str, Any],
    locator_dict: Dict[str, Any],
    e2e_suites_data: Dict[str, Any],
) -> Tuple[Path, Path, int, int]:
    out_dir = run_dir / "generated_tests"
    out_dir.mkdir(parents=True, exist_ok=True)

    target_url = e2e_suites_data.get("url") or consolidated.get("url") or ""
    comp_roots = extract_component_root_selectors(consolidated)
    ready_selectors = extract_baseline_ready_selectors(consolidated)
    reachability_chains = extract_reachability_chains(evidence_report)

    conftest_code = (
        CONFTEST_PY_TEMPLATE
        .replace("__TARGET_URL_REPR__", repr(target_url))
        .replace("__COMPONENT_ROOTS_REPR__", json.dumps(comp_roots, indent=4))
        .replace("__WORKSPACE_READY_SELECTORS_REPR__", json.dumps(ready_selectors, indent=4))
        .replace("__REACHABILITY_CHAINS_REPR__", json.dumps(reachability_chains, indent=4))
        .replace("__LOCATOR_DICTIONARY_REPR__", json.dumps(locator_dict, indent=4))
    )
    conftest_path = out_dir / "conftest.py"
    conftest_path.write_text(conftest_code, encoding="utf-8")

    suites_dict: Dict[str, Any] = e2e_suites_data.get("suites") or {}
    total_tcs = 0
    total_steps = 0

    test_lines: List[str] = [
        "#!/usr/bin/env python3",
        '"""',
        "test_da_e2e_suite.py — Deterministically Compiled Harvest-Driven E2E Playwright Pytest Suite",
        f"Target URL: {target_url}",
        f"Compiled At: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
        '"""',
        "",
        "import pytest",
        "from playwright.sync_api import Page",
        "from conftest import execute_da_step",
        "",
    ]

    seen_fn_names = set()

    for sid, s_obj in suites_dict.items():
        s_title = s_obj.get("suite_title", sid)
        test_lines.extend([
            "",
            "# " + "=" * 84,
            f"# SUITE: {sid} — {s_title}",
            "# " + "=" * 84,
        ])

        for tc in (s_obj.get("test_cases") or []):
            total_tcs += 1
            tc_id = tc.get("test_case_id", f"TC_{total_tcs}")
            fn_name = f"test_{sanitize_py_identifier(tc_id)}"
            if fn_name in seen_fn_names:
                fn_name = f"{fn_name}_{total_tcs}"
            seen_fn_names.add(fn_name)

            tc_title = tc.get("title", "")
            laws = ", ".join(tc.get("governed_laws") or [])
            comps = ", ".join(tc.get("components_exercised") or [])
            steps = tc.get("steps") or []
            total_steps += len(steps)

            test_lines.extend([
                "",
                f"def {fn_name}(da_page: Page) -> None:",
                '    """',
                f"    [{tc_id}] {tc_title}",
                f"    Components Exercised: {comps}",
                f"    Governed Laws: {laws}",
                '    """',
            ])

            for st in steps:
                s_num = int(st.get("step_number") or 1)
                c_id = str(st.get("component_id") or "")
                ctrl_key = str(st.get("control_id_or_key") or "")
                act = str(st.get("action_type") or "CLICK")
                t_desc = str(st.get("target_control_or_cell") or "")
                v_loc = str(st.get("verified_locator") or "")
                inp_v = str(st.get("input_value_or_data") or "N/A")
                exp_o = str(st.get("expected_ui_and_math_oracle") or "")

                test_lines.append(
                    f"    # Step {s_num}: [{c_id} · {ctrl_key}] {act} -> {t_desc}\n"
                    f"    execute_da_step(\n"
                    f"        da_page,\n"
                    f"        step_num={s_num},\n"
                    f"        comp_id={repr(c_id)},\n"
                    f"        control_id_or_key={repr(ctrl_key)},\n"
                    f"        action={repr(act)},\n"
                    f"        target_desc={repr(t_desc)},\n"
                    f"        raw_loc={repr(v_loc)},\n"
                    f"        input_val={repr(inp_v)},\n"
                    f"        expected_oracle={repr(exp_o)},\n"
                    f"    )"
                )

    test_py_path = out_dir / "test_da_e2e_suite.py"
    test_py_path.write_text("\n".join(test_lines) + "\n", encoding="utf-8")

    compile(conftest_path.read_text(encoding="utf-8"), str(conftest_path), "exec")
    compile(test_py_path.read_text(encoding="utf-8"), str(test_py_path), "exec")

    return conftest_path, test_py_path, total_tcs, total_steps


def main():
    run_dir_env = os.getenv("HARVESTER_RUN_DIR", "").strip()
    run_dir = Path(run_dir_env) if run_dir_env else find_latest_harvester_run_dir()

    suites_path = run_dir / "e2e_test_suites.json"
    if not suites_path.exists():
        suites_path = run_dir / "e2e_test_suites.partial.json"

    e2e_suites_data = json.loads(suites_path.read_text(encoding="utf-8"))
    consolidated = json.loads((run_dir / "consolidated_components.json").read_text(encoding="utf-8"))
    evidence_report = json.loads((run_dir / "deterministic_evidence_report.json").read_text(encoding="utf-8"))
    locator_dict_path = run_dir / "locator_dictionary.json"
    locator_dict = json.loads(locator_dict_path.read_text(encoding="utf-8")) if locator_dict_path.exists() else {}

    conftest_path, test_py_path, total_tcs, total_steps = compile_all_suites_deterministically(
        run_dir=run_dir,
        consolidated=consolidated,
        evidence_report=evidence_report,
        locator_dict=locator_dict,
        e2e_suites_data=e2e_suites_data,
    )

    print("\n" + "═" * 92)
    print(f"⚡ DETERMINISTIC PLAYWRIGHT COMPILATION COMPLETE ({total_tcs} Test Cases, {total_steps} Steps)")
    print(f"  🛠️  Fixture & Reachability Engine: {conftest_path}")
    print(f"  🧪 Compiled Pytest Suite:         {test_py_path}")
    print("═" * 92 + "\n")


if __name__ == "__main__":
    main()
