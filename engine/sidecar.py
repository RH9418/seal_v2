# engine/sidecar.py
import os
import json
import time
import base64
import asyncio
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, Any, List, Optional, Set
import httpx
from dotenv import load_dotenv
from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, StreamingResponse, FileResponse, JSONResponse
from openai import AsyncOpenAI
from playwright.async_api import async_playwright, Page, Response, Error as PlaywrightError

load_dotenv()
os.environ["NODE_TLS_REJECT_UNAUTHORIZED"] = os.getenv("NODE_TLS_REJECT_UNAUTHORIZED", "0")

from engine.schemas import MasterKnowledgeBase
from engine.context_hub import WorkspaceContextHub
from engine.preprocessor import ArtifactPreprocessor
from engine.explorer import (
    execute_exploration_plan,
    probe_and_synthesize_container
)
from engine.synthesizer import generate_workspace_tests

DOM_BRIDGE_JS = (Path(__file__).parent / "dom_bridge.js").read_text(encoding="utf-8")


class NetworkActivitySniffer:
    def __init__(self):
        self.recent_payloads: List[Dict[str, Any]] = []

    def attach(self, page: Page):
        async def on_res(res: Response):
            try:
                if res.request.resource_type in ("xhr", "fetch") and "json" in res.headers.get("content-type", "").lower():
                    txt = await res.text()
                    if txt and len(txt) > 5:
                        self.recent_payloads.append({"url": res.url.split("?")[0][-80:], "json_preview": txt[:1200]})
                        if len(self.recent_payloads) > 12:
                            self.recent_payloads.pop(0)
            except Exception:
                pass
        page.on("response", lambda r: asyncio.create_task(on_res(r)))

    def get_recent_summary(self, limit: int = 4) -> List[Dict[str, Any]]:
        return self.recent_payloads[-limit:]


class SidecarStateBridge:
    def __init__(self):
        self.hub = WorkspaceContextHub()
        self.preprocessor = ArtifactPreprocessor(self.hub)

        self.subscribers: List[asyncio.Queue] = []
        self.state: Dict[str, Any] = {
            "layer": 0, "phase": f"Workspace [{self.hub.client_id}] · Waiting for sign in",
            "paused": False, "holding": False, "checkpoint": None
        }
        self.tree: Dict[str, Dict[str, Any]] = {}
        self.asks: Dict[str, Dict[str, Any]] = {}
        self.coverage: Dict[str, Dict[str, Any]] = {}
        self.logs: List[str] = []

        self.ask_events: Dict[str, asyncio.Event] = {}
        self.signoff_event = asyncio.Event()
        self.resume_event = asyncio.Event()
        self.resume_event.set()
        self.stop_requested = False

        self.intervention_queue: asyncio.Queue = asyncio.Queue()
        self.supervisor_directives: List[str] = []
        self.rejected_node_ids: Set[str] = set()
        self.kb: Optional[MasterKnowledgeBase] = None
        self.active_page: Optional[Page] = None
        self.openai_client: Optional[AsyncOpenAI] = None
        self.model_name: str = os.getenv("OPENAI_MODEL", "gpt-5")
        self.sniffer = NetworkActivitySniffer()

    def broadcast(self, event_name: str, data: Any):
        payload = f"event: {event_name}\ndata: {json.dumps(data)}\n\n"
        for q in list(self.subscribers):
            try:
                q.put_nowait(payload)
            except Exception:
                pass

    def log(self, message: str):
        ts = datetime.now().strftime("%H:%M:%S")
        line = f"[{ts}] {message}"
        print(line)
        self.logs.append(line)
        self.broadcast("log", line)

    def update_state(self, **kwargs):
        self.state.update(kwargs)
        self.broadcast("state", self.state)

    def upsert_node(self, node: Dict[str, Any]):
        self.tree[node["id"]] = node
        self.broadcast("node", node)

    def upsert_coverage(self, cov: Dict[str, Any]):
        self.coverage[cov["containerId"]] = cov
        self.broadcast("coverage", cov)

    def save_kb(self):
        if self.kb:
            self.hub.kb_output_path.write_text(self.kb.model_dump_json(indent=2), encoding="utf-8")

    async def wait_for_spa_quiescence(self, page: Page, max_wait_ms: int = 1400):
        try:
            await page.evaluate(f"""
                () => new Promise(resolve => {{
                    if (!document.body) return resolve();
                    const hardCap = setTimeout(resolve, {max_wait_ms});
                    let quiet = setTimeout(() => {{ clearTimeout(hardCap); resolve(); }}, 240);
                    const obs = new MutationObserver(() => {{
                        clearTimeout(quiet);
                        quiet = setTimeout(() => {{ clearTimeout(hardCap); obs.disconnect(); resolve(); }}, 240);
                    }});
                    obs.observe(document.body, {{ childList: true, subtree: true, attributes: true }});
                }})
            """)
        except PlaywrightError:
            await asyncio.sleep(0.35)

    async def safe_evaluate(self, page: Page, expression: str) -> Any:
        for _ in range(3):
            try:
                if not await page.evaluate("() => typeof window.__AgentExplorer !== 'undefined'"):
                    await page.evaluate(DOM_BRIDGE_JS)
                return await page.evaluate(expression)
            except PlaywrightError:
                await asyncio.sleep(0.35)
        return None

    async def save_evidence_shot(
        self, page: Page, prefix: str, clip: dict = None, highlight_label: str = ""
    ) -> Optional[str]:
        try:
            filename = f"{prefix}_{int(time.time() * 1000)}.jpg"
            filepath = self.hub.shots_dir / filename
            vp = page.viewport_size or {"width": 1440, "height": 900}
            vw, vh = vp["width"], vp["height"]

            # 1. Clear noisy multi-badge debug overlays before taking a human-facing evidence shot
            await self.safe_evaluate(page, "window.__AgentExplorer.clearOverlay()")

            kwargs = {"type": "jpeg", "quality": 86, "path": str(filepath)}

            if clip and clip.get("width", 0) > 4 and clip.get("height", 0) > 4:
                tx = max(0, min(vw - 10, int(clip["x"])))
                ty = max(0, min(vh - 10, int(clip["y"])))
                tw = max(8, min(vw - tx, int(clip["width"])))
                th = max(8, min(vh - ty, int(clip["height"])))

                # 2. Draw ONE clean red/amber highlight box on the exact target element so the human
                # supervisor can see precisely which control/container this tree node represents!
                label_txt = (highlight_label or prefix)[:32]
                await self.safe_evaluate(
                    page,
                    f"""(() => {{
                        window.__AgentExplorer.clearOverlay();
                        const ov = document.createElement('div');
                        ov.id = '__agent_som_overlay__';
                        ov.style.cssText = 'position:fixed;top:0;left:0;width:100vw;height:100vh;pointer-events:none;z-index:2147483647;';
                        const box = document.createElement('div');
                        box.style.cssText = 'position:fixed;left:{tx}px;top:{ty}px;width:{tw}px;height:{th}px;border:3px solid #e11d48;background:rgba(225,29,72,0.10);box-sizing:border-box;border-radius:4px;box-shadow:0 0 0 2px rgba(255,255,255,0.85);';
                        const badge = document.createElement('span');
                        badge.innerText = {json.dumps(label_txt)};
                        badge.style.cssText = 'position:absolute;top:' + ({ty} > 24 ? '-22px' : '2px') + ';left:0px;background:#e11d48;color:#fff;font:bold 11px sans-serif;padding:2px 6px;border-radius:3px;white-space:nowrap;box-shadow:0 1px 3px rgba(0,0,0,0.3);';
                        box.appendChild(badge);
                        ov.appendChild(box);
                        document.body.appendChild(ov);
                    }})()"""
                )

                # 3. Compute a generous contextual camera frame around the target
                # (Never crop a tiny 40x20 sliver; enforce at least 520x300 with +140px/+100px context padding!)
                pad_x = 140 if tw < 400 else 40
                pad_y = 100 if th < 300 else 40
                min_frame_w = min(vw, 520)
                min_frame_h = min(vh, 300)

                cx1 = max(0, tx - pad_x)
                cy1 = max(0, ty - pad_y)
                cx2 = min(vw, tx + tw + pad_x)
                cy2 = min(vh, ty + th + pad_y)

                # Expand symmetrically if frame is still smaller than min_frame_w / min_frame_h
                cur_w = cx2 - cx1
                if cur_w < min_frame_w:
                    extra = (min_frame_w - cur_w) // 2
                    cx1 = max(0, cx1 - extra)
                    cx2 = min(vw, cx1 + min_frame_w)
                    cx1 = max(0, cx2 - min_frame_w)

                cur_h = cy2 - cy1
                if cur_h < min_frame_h:
                    extra = (min_frame_h - cur_h) // 2
                    cy1 = max(0, cy1 - extra)
                    cy2 = min(vh, cy1 + min_frame_h)
                    cy1 = max(0, cy2 - min_frame_h)

                kwargs["clip"] = {
                    "x": int(cx1),
                    "y": int(cy1),
                    "width": max(50, int(cx2 - cx1)),
                    "height": max(50, int(cy2 - cy1))
                }

            await page.screenshot(**kwargs)
            await self.safe_evaluate(page, "window.__AgentExplorer.clearOverlay()")
            return f"shots/{filename}"
        except Exception:
            await self.safe_evaluate(page, "window.__AgentExplorer.clearOverlay()")
            return None


    async def capture_base64_screenshot(self, page: Page, clip: dict = None) -> str:
        vp = page.viewport_size or {"width": 1440, "height": 900}
        if clip and clip.get("width", 0) > 15 and clip.get("height", 0) > 15:
            cx = max(0, min(vp["width"] - 20, int(clip["x"])))
            cy = max(0, min(vp["height"] - 20, int(clip["y"])))
            cw = max(16, min(vp["width"] - cx, int(clip["width"])))
            ch = max(16, min(vp["height"] - cy, int(clip["height"])))
            try:
                raw = await page.screenshot(type="jpeg", quality=85, clip={"x": cx, "y": cy, "width": cw, "height": ch})
                return base64.b64encode(raw).decode("utf-8")
            except Exception:
                pass
        raw = await page.screenshot(type="jpeg", quality=85)
        return base64.b64encode(raw).decode("utf-8")

    async def ask_human(self, kind: str, question: str, detail: str, options: List[Dict[str, str]], node_id: Optional[str] = None, image: Optional[str] = None) -> Dict[str, Any]:
        ask_id = f"ask_{len(self.asks) + 1}"
        ev = asyncio.Event()
        self.ask_events[ask_id] = ev
        ask_obj = {
            "id": ask_id, "kind": kind, "nodeId": node_id, "question": question, "detail": detail,
            "options": options, "image": image, "meta": {}, "createdAt": datetime.now(timezone.utc).isoformat(), "answer": None
        }
        self.asks[ask_id] = ask_obj
        self.broadcast("ask", ask_obj)
        self.log(f"❓ Question ({ask_id}): {question}")
        await ev.wait()
        return self.asks[ask_id]["answer"] or {"option": "skip", "note": ""}

    async def check_pause_and_interventions(self):
        if self.state["paused"]:
            self.update_state(holding=True)
            await self.resume_event.wait()
            self.update_state(holding=False)
        while not self.intervention_queue.empty():
            cmd = await self.intervention_queue.get()
            await self.execute_human_intervention(cmd)

    async def execute_human_intervention(self, cmd: Dict[str, Any]):
        if not self.active_page or not self.openai_client:
            return
        ctype = cmd.get("type")
        if ctype == "add-missing":
            x, y, note = cmd["x"], cmd["y"], cmd.get("note", "")
            self.hub.evolve_supervisor_rule(f"Missed feature at ({x},{y}): {note}", logger=self.log)
            container_uid = await self.safe_evaluate(
                self.active_page, f"window.__AgentExplorer.resolveContainerUidAtPoint({int(x)}, {int(y)})"
            ) or "document.body"
            await probe_and_synthesize_container(
                self, self.active_page, self.openai_client, self.model_name,
                container_uid=container_uid, instruction=note
            )
            if self.state.get("checkpoint"):
                self.log("🛑 Ready at Checkpoint: Click 'Sign off layer' in the top bar to advance!")

        elif ctype == "guide_explore":
            note = cmd.get("note", "")
            self.hub.evolve_supervisor_rule(note, logger=self.log)
            container_uid = await self.safe_evaluate(
                self.active_page, "window.__AgentExplorer.tagAndGetUid(document.body)"
            ) or "document.body"
            await probe_and_synthesize_container(
                self, self.active_page, self.openai_client, self.model_name,
                container_uid=container_uid, instruction=note
            )
            if self.state.get("checkpoint"):
                self.log("🛑 Ready at Checkpoint: Click 'Sign off layer' in the top bar to advance!")

    async def wait_for_checkpoint(self, stage_num: int, label: str, counts: Dict[str, Any]):
        self.signoff_event.clear()
        self.update_state(layer=stage_num, phase=f"🛑 Checkpoint: {label} — Click 'Sign off layer' to advance", checkpoint=counts)
        self.log(f"🛑 CHECKPOINT [{label}]: Review Tree/Coverage, use 'Report missed feature' / 'Guide' if needed, OR click 'Sign off layer' to proceed!")
        while not self.signoff_event.is_set() and not self.stop_requested:
            await self.check_pause_and_interventions()
            try:
                await asyncio.wait_for(self.signoff_event.wait(), timeout=0.35)
            except asyncio.TimeoutError:
                pass
        self.update_state(phase=f"Signed off: {label}", checkpoint=None)
        self.log(f"✅ Advancing past checkpoint: {label}")


bridge = SidecarStateBridge()


async def run_workspace_explorer():
    try:
        start_url = os.getenv("TARGET_APP_URL", "https://stage.shopbop.antuit.ai/dp/")
        api_key = os.getenv("OPENAI_API_KEY")
        base_url = os.getenv("OPENAI_BASE_URL") or None
        verify_ssl = os.getenv("VERIFY_SSL", "false").lower() == "true"

        bridge.openai_client = AsyncOpenAI(
            api_key=api_key, base_url=base_url, http_client=httpx.AsyncClient(verify=verify_ssl, timeout=240.0)
        )
        bridge.kb = MasterKnowledgeBase(client_id=bridge.hub.client_id, app_url=start_url)

        bridge.log(f"🏢 Loaded Client Workspace: '{bridge.hub.client_id}' -> {bridge.hub.client_dir.resolve()}")
        if bridge.preprocessor.has_raw_artifacts():
            pre_info = await bridge.preprocessor.build_or_update_exploration_plan()
            bridge.log(f"📚 Raw Artifacts Detected in Workspace: {pre_info}")

        async with async_playwright() as p:
            context = await p.chromium.launch_persistent_context(
                user_data_dir=str(bridge.hub.auth_profile_dir.resolve()),
                headless=False, viewport={"width": 1440, "height": 900},
                ignore_https_errors=True, args=["--ignore-certificate-errors", "--disable-blink-features=AutomationControlled"]
            )
            await context.add_init_script(DOM_BRIDGE_JS)
            page = context.pages[0] if context.pages else await context.new_page()
            bridge.active_page = page
            bridge.sniffer.attach(page)

            await page.expose_function(
                "__notifySidecarDemoStep",
                lambda s: bridge.log(f"🎥 [Observed Human Step] {s['event_type']} on <{s['tag']}> '{s['verbatim_text']}' at ({s['x']}, {s['y']})")
            )

            cdp = await context.new_cdp_session(page)
            cdp.on("Page.screencastFrame", lambda params: (
                bridge.broadcast("frame", params["data"]),
                asyncio.create_task(cdp.send("Page.screencastFrameAck", {"sessionId": params["sessionId"]}))
            ))
            await cdp.send("Page.startScreencast", {"format": "jpeg", "quality": 70, "maxWidth": 1280})

            await page.goto(start_url, wait_until="domcontentloaded")
            await bridge.ask_human(
                kind="sign-in",
                question=f"Ready to explore [{bridge.hub.client_id.upper()}] workspace?",
                detail="Log in if prompted, wait for the initial screen to load, then click 'Start exploring'.",
                options=[{"id": "start", "label": "Start exploring"}]
            )

            page = context.pages[-1]
            bridge.active_page = page
            starting_url = page.url

            # Rule 1: Pure Plan-Driven Execution Orchestrator
            await execute_exploration_plan(
                bridge=bridge,
                page=page,
                client=bridge.openai_client,
                model=bridge.model_name,
                starting_url=starting_url
            )

            bridge.save_kb()
            bridge.log(f"🧠 Generating Playwright Test Suite in {bridge.hub.generated_tests_dir}...")
            await asyncio.to_thread(generate_workspace_tests, bridge.hub, api_key)
            bridge.update_state(layer=3, phase="Complete · Workspace KB & Test Suite Generated")
    except Exception as e:
        import traceback
        bridge.log(f"❌ Error: {repr(e)}")
        traceback.print_exc()


@asynccontextmanager
async def lifespan(app: FastAPI):
    task = asyncio.create_task(run_workspace_explorer())
    yield
    task.cancel()


app = FastAPI(lifespan=lifespan)


@app.get("/")
async def serve_ui():
    for candidate in (Path("sidecar.html"), Path("engine/sidecar.html")):
        if candidate.exists():
            return HTMLResponse(candidate.read_text(encoding="utf-8"))
    return HTMLResponse("<h3>Place sidecar.html in project root or engine/sidecar.html</h3>", status_code=404)


@app.get("/shots/{filename}")
async def serve_shot(filename: str):
    return FileResponse(bridge.hub.shots_dir / filename)


@app.get("/events")
async def sse_events(request: Request):
    q: asyncio.Queue = asyncio.Queue()
    bridge.subscribers.append(q)

    async def gen():
        try:
            yield f"event: hello\ndata: {json.dumps({'state': bridge.state, 'tree': list(bridge.tree.values()), 'asks': list(bridge.asks.values()), 'coverage': list(bridge.coverage.values()), 'log': bridge.logs[-100:]})}\n\n"
            while not await request.is_disconnected():
                yield await q.get()
        finally:
            if q in bridge.subscribers:
                bridge.subscribers.remove(q)

    return StreamingResponse(gen(), media_type="text/event-stream")


@app.post("/command")
async def handle_command(request: Request):
    cmd = await request.json()
    ctype = cmd.get("type")

    if ctype == "pause":
        bridge.resume_event.clear()
        bridge.update_state(paused=True, holding=True)
        bridge.log("⏸️ Paused by supervisor.")
    elif ctype == "resume":
        bridge.update_state(paused=False, holding=False)
        bridge.resume_event.set()
        bridge.log("▶️ Resumed.")
    elif ctype == "signoff":
        bridge.signoff_event.set()
    elif ctype == "stop":
        bridge.stop_requested = True
        bridge.resume_event.set()
        bridge.signoff_event.set()
        bridge.save_kb()
    elif ctype == "guide":
        note = cmd.get("note", "").strip()
        if note:
            bridge.supervisor_directives.append(note)
            bridge.log(f"🧭 Supervisor Guidance: \"{note}\"")
            await bridge.intervention_queue.put({"type": "guide_explore", "note": note})
    elif ctype == "add-missing":
        await bridge.intervention_queue.put(cmd)
    elif ctype == "answer":
        aid = cmd.get("askId")
        if aid in bridge.asks:
            bridge.asks[aid]["answer"] = {"option": cmd.get("option"), "note": cmd.get("note", "")}
            bridge.broadcast("ask", bridge.asks[aid])
            bridge.ask_events[aid].set()
    elif ctype == "approve":
        for nid in cmd.get("nodeIds", []):
            if nid in bridge.tree:
                bridge.tree[nid]["status"] = "approved"
                bridge.upsert_node(bridge.tree[nid])
    elif ctype == "reject":
        for nid in cmd.get("nodeIds", []):
            bridge.rejected_node_ids.add(nid)
            if nid in bridge.tree:
                bridge.tree[nid]["status"] = "rejected"
                bridge.upsert_node(bridge.tree[nid])

    return JSONResponse({"ok": True})
