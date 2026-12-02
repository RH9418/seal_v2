# engine/synthesizer.py
import os
from pathlib import Path
import httpx
from openai import OpenAI
from pydantic import BaseModel

from engine.context_hub import WorkspaceContextHub


class SynthesizedTestSuite(BaseModel):
    markdown_test_cases: str
    smart_locate_ts_helper: str
    playwright_spec_ts: str


def generate_workspace_tests(hub: WorkspaceContextHub, api_key: str = None):
    if not hub.kb_output_path.exists():
        print("⚠️ No knowledge_base.json found to synthesize tests from.")
        return

    kb_json = hub.kb_output_path.read_text(encoding="utf-8")
    plan_json = hub.client_plan_path.read_text(encoding="utf-8")

    key = api_key or os.getenv("OPENAI_API_KEY")
    base_url = os.getenv("OPENAI_BASE_URL") or None
    verify_ssl = os.getenv("VERIFY_SSL", "false").lower() == "true"
    model = os.getenv("OPENAI_MODEL", "gpt-5")

    client = OpenAI(
        api_key=key,
        base_url=base_url,
        http_client=httpx.Client(verify=verify_ssl, timeout=240.0)
    )

    prompt = f"""
    You are a Principal QA Architect generating an enterprise test suite for client '{hub.client_id}'.
    Use the discovered Live UI Knowledge Base AND the evolved Exploration Plan below to generate:
    1. `markdown_test_cases`: Comprehensive BDD/Gherkin test cases covering navigation, filter hierarchies, grid measures, controls, and downstream causal triggers.
    2. `smart_locate_ts_helper`: TypeScript helper `smartLocate(page, locatorBundle)` that tries custom_attributes -> structural_css -> text_anchored_xpath.
    3. `playwright_spec_ts`: Executable Playwright TypeScript test suite (`{hub.client_id}.spec.ts`) importing `smartLocate`.

    Evolved Client Exploration Plan:
    {plan_json[:12000]}

    Discovered Application Knowledge Base:
    {kb_json[:28000]}
    """
    resp = client.responses.parse(
        model=model,
        reasoning={"effort": "high"},
        input=[{"role": "user", "content": prompt}],
        text_format=SynthesizedTestSuite
    )
    out = resp.output_parsed

    (hub.generated_tests_dir / "TEST_CASES.md").write_text(out.markdown_test_cases, encoding="utf-8")
    (hub.generated_tests_dir / "smartLocate.ts").write_text(out.smart_locate_ts_helper, encoding="utf-8")
    (hub.generated_tests_dir / f"{hub.client_id}.spec.ts").write_text(out.playwright_spec_ts, encoding="utf-8")
    print(f"✅ Generated Test Suite in: {hub.generated_tests_dir.resolve()}")
