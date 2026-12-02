/**
 * SEAL v2 — harvester/browser_dom_engine.js (v8.0 — Zero-Hardcoding & Exact Scoped Resolution)
 * ============================================================================================
 */
window.__DARulesEngine = (() => {
  const OVERLAY_ID = "__da_visual_overlay_root__";
  if (typeof window.__daUidCounter === "undefined") {
    window.__daUidCounter = 1;
  }
  if (typeof window.__daSecCounter === "undefined") {
    window.__daSecCounter = 1;
  }

  function ensureDomUid(el) {
    if (!el || el.nodeType !== 1) return null;
    if (!el.hasAttribute("data-da-uid")) {
      el.setAttribute("data-da-uid", `u_${window.__daUidCounter++}`);
    }
    return el.getAttribute("data-da-uid");
  }
  const ensureUid = ensureDomUid;

  function ensureSectionUid(el) {
    if (!el || el.nodeType !== 1) return null;
    if (!el.hasAttribute("data-da-sec-uid")) {
      el.setAttribute("data-da-sec-uid", `sec_${window.__daSecCounter++}`);
    }
    return el.getAttribute("data-da-sec-uid");
  }

  function cleanText(str) {
    if (!str) return "";
    return String(str).replace(/\s+/g, " ").trim();
  }

  function getDirectText(el) {
    if (!el || el.nodeType !== 1) return "";
    let txt = "";
    for (const n of Array.from(el.childNodes || [])) {
      if (n.nodeType === 3 && n.textContent.trim()) {
        txt += n.textContent.trim() + " ";
      }
    }
    return cleanText(txt);
  }

  function escapeQuotes(str) {
    return String(str || "")
      .replace(/\\/g, "\\\\")
      .replace(/"/g, '\\"')
      .replace(/'/g, "\\'");
  }

  function isVisible(el) {
    if (!el || el.nodeType !== 1 || el.id === OVERLAY_ID) return false;
    if (el.closest(`#${OVERLAY_ID}, esp-loader, .loader-container, esp-toast, .toast-container`)) {
      return false;
    }
    const s = window.getComputedStyle(el);
    if (s.display === "none" || s.visibility === "hidden" || parseFloat(s.opacity) === 0) {
      return false;
    }
    const r = el.getBoundingClientRect();
    return r.width >= 4 && r.height >= 4;
  }

  function isLoaderVisible() {
    const loaders = document.querySelectorAll(
      "esp-loader, .loader-container, .loader, .spinner, [class*='loading-spinner'], .ag-overlay-loading-center"
    );
    for (const l of Array.from(loaders)) {
      const s = window.getComputedStyle(l);
      if (s.display !== "none" && s.visibility !== "hidden" && parseFloat(s.opacity) > 0) {
        const r = l.getBoundingClientRect();
        if (r.width >= 8 && r.height >= 8) return true;
      }
    }
    return false;
  }

  function isDisabled(el) {
    if (!el || el.nodeType !== 1) return false;
    const cls = String(el.className || "").toLowerCase();
    return Boolean(
      el.disabled ||
      el.hasAttribute("disabled") ||
      el.getAttribute("aria-disabled") === "true" ||
      cls.includes("disabled") ||
      cls.includes("ag-disabled")
    );
  }

  function clampBox(r) {
    const vw = Math.max(300, window.innerWidth || 1440);
    const vh = Math.max(300, window.innerHeight || 900);
    const x = Math.max(2, Math.min(vw - 10, Math.round(r.left ?? r.x ?? 0)));
    const y = Math.max(2, Math.min(vh - 10, Math.round(r.top ?? r.y ?? 0)));
    const width = Math.max(8, Math.min(vw - x - 2, Math.round(r.width || 12)));
    const height = Math.max(8, Math.min(vh - y - 2, Math.round(r.height || 12)));
    return {
      x,
      y,
      width,
      height,
      cx: Math.round(x + width / 2),
      cy: Math.round(y + height / 2)
    };
  }
  const rectObj = clampBox;

  /**
   * FIXED v8.0 Authoritative Checkbox/Switch State Reader:
   * NEVER uses `el.closest("div")` (which climbed up to outer containers and read
   * the wrong checkbox!). Strictly inspects `el` itself, its immediate siblings,
   * its `parentElement`, and tight semantic wrappers (`label, li, [role='checkbox']`).
   */
  function readLiveCheckboxState(el) {
    if (!el || el.nodeType !== 1) return false;
    const tightWrapper = el.closest("label, li, [role='checkbox'], [role='switch']") || el.parentElement || el;
    const candidates = [
      el,
      el.previousElementSibling,
      el.nextElementSibling,
      ...Array.from(el.querySelectorAll("input[type='checkbox'], [class*='custom-checkbox'], [role='checkbox'], .zeb-slider")),
      ...Array.from(tightWrapper.querySelectorAll(":scope > input[type='checkbox'], :scope > [class*='custom-checkbox'], :scope > [role='checkbox']"))
    ];

    for (const n of candidates) {
      if (!n || n.nodeType !== 1) continue;
      const cls = String(n.className || "").toLowerCase();
      if (cls.includes("custom-checkbox-unchecked")) return false;
      if (cls.includes("custom-checkbox-checked")) return true;
      if (n.tagName.toLowerCase() === "input" && (n.type === "checkbox" || n.type === "radio")) {
        return Boolean(n.checked);
      }
      if (n.getAttribute("aria-checked") === "true") return true;
      if (n.getAttribute("aria-checked") === "false") return false;
    }
    return false;
  }
  const readCheckboxState = readLiveCheckboxState;

  function inspectCheckboxStateByUid(uid) {
    const el = uid ? document.querySelector(`[data-da-uid="${uid}"]`) : null;
    if (!el) return { found: false, checked: false };
    const tightWrapper = el.closest("label, li, [role='checkbox']") || el.parentElement || el;
    const boxIcon =
      (String(el.className || "").includes("custom-checkbox") ? el : null) ||
      el.querySelector("[class*='custom-checkbox'], input[type='checkbox']") ||
      (el.previousElementSibling && String(el.previousElementSibling.className || "").includes("custom-checkbox")
        ? el.previousElementSibling
        : null) ||
      tightWrapper.querySelector(":scope > [class*='custom-checkbox'], :scope > input[type='checkbox']") ||
      el;

    const textSibling =
      Array.from(tightWrapper.querySelectorAll("span, label")).find(
        (s) => s !== boxIcon && !String(s.className || "").includes("custom-checkbox") && cleanText(s.innerText).length > 0
      ) || tightWrapper;

    return {
      found: true,
      checked: readLiveCheckboxState(boxIcon),
      box_uid: ensureDomUid(boxIcon),
      text_uid: ensureDomUid(textSibling),
      wrapper_uid: ensureDomUid(tightWrapper)
    };
  }

  function getLabelForElement(el) {
    if (!el || el.nodeType !== 1) return "";
    const direct = getDirectText(el);
    if (direct && direct.length <= 80) return direct;
    for (const attr of ["aria-label", "title", "uib-tooltip", "placeholder", "name", "col-id"]) {
      const v = cleanText(el.getAttribute(attr) || "");
      if (v && v.length <= 80) return v;
    }
    const inner = cleanText((el.innerText || el.textContent || "").split("\n")[0]);
    if (inner && inner.length <= 80) return inner;
    if (el.previousElementSibling) {
      const prev = cleanText(el.previousElementSibling.innerText || "");
      if (prev && prev.length <= 60) return prev;
    }
    if (el.nextElementSibling) {
      const next = cleanText(el.nextElementSibling.innerText || "");
      if (next && next.length <= 60) return next;
    }
    return "";
  }

  function resolveInnerClickTarget(el) {
    if (!el || el.nodeType !== 1) return el;
    const tag = el.tagName.toLowerCase();
    if (tag === "esp-multiselect-dropdown") {
      return el.querySelector(".dropdown-label, .dropdown-toggle, [uib-dropdown-toggle], button") || el;
    }
    if (tag === "esp-filter-accordion-v1" || tag === "esp-filter-sub-accordion-v1") {
      return el.querySelector(".accordion-label, .zeb-add, .zeb-minus, div.pointer, span.pointer") || el;
    }
    if (tag === "esp-filter-panel-tab") {
      return el.querySelector(".tab-container > div, .ibmplexsans, span") || el;
    }
    return el;
  }

  // ============================================================================
  // 1. 5-TIER SEMANTIC LOCATOR SYNTHESIZER
  // ============================================================================
  function computeRelativeCss(el, stopAtRoot) {
    const parts = [];
    let curr = el;
    while (curr && curr.nodeType === 1 && curr !== document.body && curr !== stopAtRoot && parts.length < 5) {
      let seg = curr.tagName.toLowerCase();
      let attrAdded = false;
      for (const a of ["col-id", "role", "name", "type", "aria-label", "uib-tooltip", "title", "placeholder"]) {
        const val = curr.getAttribute(a);
        if (val && val.length < 48 && !val.includes('"') && val.toLowerCase() !== "select") {
          seg += `[${a}="${escapeQuotes(val)}"]`;
          attrAdded = true;
          break;
        }
      }
      if (!attrAdded) {
        const cls = Array.from(curr.classList || [])
          .filter(
            (c) =>
              !/\d+/.test(c) &&
              !c.startsWith("ng-") &&
              !["active", "selected", "hover", "pointer", "d-flex", "align-items-center"].includes(c.toLowerCase())
          )
          .slice(0, 2);
        if (cls.length) seg += "." + cls.join(".");
      }
      parts.unshift(seg);
      curr = curr.parentElement;
    }
    return parts.join(" ") || (el ? el.tagName.toLowerCase() : "body");
  }

  function buildScopedLocatorBundle(el, sectionEl, sectionScopeSelector, cleanLabel) {
    if (!el || el.nodeType !== 1) {
      return {
        section_scope_selector: sectionScopeSelector || "body",
        primary: "",
        primary_locator: "",
        css: "",
        xpath: "",
        playwright_expr: "",
        fallback_strategies: [],
        bounding_box: { x: 0, y: 0, width: 0, height: 0, cx: 0, cy: 0 }
      };
    }

    const scope = sectionScopeSelector || "body";
    const tag = el.tagName.toLowerCase();
    const label = cleanText(cleanLabel || getLabelForElement(el) || "");
    const strategies = [];

    for (const a of ["col-id", "data-testid", "aria-label", "uib-tooltip", "title", "placeholder", "name", "ng-click", "ng-model"]) {
      const v = el.getAttribute(a);
      if (v && v.length <= 80 && !v.includes('"') && v.toLowerCase() !== "select") {
        const scopedCss = scope !== "body" ? `${scope} ${tag}[${a}="${escapeQuotes(v)}"]` : `${tag}[${a}="${escapeQuotes(v)}"]`;
        strategies.push({
          kind: `tier1_attr_${a}`,
          scoped_css: scopedCss,
          playwright_expr: `page.locator('${escapeQuotes(scopedCss)}').first`
        });
      }
    }

    const iconClasses = Array.from(el.classList || []).filter(
      (c) =>
        c.startsWith("zeb-") ||
        c.startsWith("fa-") ||
        c.includes("dropdown-toggle-split") ||
        c.includes("custom-checkbox") ||
        c.includes("zeb-slider") ||
        c.includes("accordion-label")
    );
    if (iconClasses.length > 0) {
      const clsSel = `${scope} ${tag}.${iconClasses.slice(0, 2).join(".")}`;
      strategies.push({
        kind: "tier2_semantic_class",
        scoped_css: clsSel,
        playwright_expr: `page.locator('${escapeQuotes(clsSel)}').first`
      });
    }

    if (label && label.length >= 1 && label.length <= 65 && !label.startsWith("<")) {
      const safeTxt = escapeQuotes(label);
      const textSel = scope !== "body" ? `${scope} ${tag}:has-text("${safeTxt}")` : `${tag}:has-text("${safeTxt}")`;
      strategies.push({
        kind: "tier3_scoped_tag_text",
        scoped_css: textSel,
        playwright_expr:
          scope !== "body"
            ? `page.locator(${JSON.stringify(scope)}).get_by_text(${JSON.stringify(label)}, exact=False).first`
            : `page.get_by_text(${JSON.stringify(label)}, exact=False).first`
      });
    }

    const relCss = computeRelativeCss(el, sectionEl || document.body);
    const fullStruct = scope !== "body" ? `${scope} ${relCss}` : relCss;
    strategies.push({
      kind: "tier4_structural_css",
      scoped_css: fullStruct,
      playwright_expr: `page.locator('${escapeQuotes(fullStruct)}').first`
    });

    const best = strategies[0] || { scoped_css: fullStruct, playwright_expr: `page.locator('${escapeQuotes(fullStruct)}').first` };
    const xpath = label ? `//${tag}[contains(normalize-space(.), "${escapeQuotes(label)}")]` : `//${tag}`;

    return {
      section_scope_selector: scope,
      primary: best.scoped_css,
      primary_locator: best.scoped_css,
      css: best.scoped_css,
      xpath: xpath,
      playwright_expr: best.playwright_expr,
      strategy_used: best.kind,
      fallback_strategies: strategies,
      bounding_box: clampBox(el.getBoundingClientRect())
    };
  }

  function buildTieredLocators(el, scopeSelector) {
    return buildScopedLocatorBundle(el, null, scopeSelector || "body", getLabelForElement(el));
  }

  // ============================================================================
  // 2. STATE-AWARE CARD EXPANSION & ANCESTOR-WALK SCROLL DISCOVERY
  // ============================================================================
  function isCardCurrentlyCollapsed(cardEl) {
    if (!cardEl || !isVisible(cardEl)) return false;
    const tag = cardEl.tagName.toLowerCase();
    if (
      tag === "aeap-primary-toolbar" ||
      tag === "aeap-simple-active-toolbar" ||
      tag === "esp-simple-side-filter-panel-v1"
    ) {
      return false;
    }

    const bodyContent = cardEl.querySelector(
      ".ag-root-wrapper, [role='grid'], [role='treegrid'], canvas, svg, esp-multiselect-dropdown, .card-body"
    );
    if (bodyContent && isVisible(bodyContent)) {
      const br = bodyContent.getBoundingClientRect();
      if (br.height >= 24) {
        return false;
      }
    }

    const cardRect = cardEl.getBoundingClientRect();
    if (cardRect.height > 75) {
      return false;
    }

    const chevron = findCardHeaderChevron(cardEl);
    return Boolean(chevron);
  }

  function findCardHeaderChevron(cardEl) {
    if (!cardEl) return null;
    const candidates = cardEl.querySelectorAll(
      "div.title span.chevron, .card-title span.chevron, span.chevron.collapsed, " +
      "div.title span[class*='zeb-chevron'], div.title i[class*='chevron'], span.chevron"
    );
    for (const ch of Array.from(candidates)) {
      if (!isVisible(ch)) continue;
      if (ch.closest(".ag-root-wrapper, esp-multiselect-dropdown, .paging-container")) continue;
      return ch;
    }
    return null;
  }

  function expandOnlyTrulyCollapsedWorkspaceCards() {
    const expandedNow = [];
    const cards = document.querySelectorAll(
      "esp-grid-container, esp-complex-filter, esp-chart-container, esp-alert-filter, esp-card-component"
    );

    cards.forEach((cardEl) => {
      if (!isVisible(cardEl)) return;
      if (
        cardEl.tagName.toLowerCase() === "esp-card-component" &&
        cardEl.closest("esp-grid-container, esp-complex-filter, esp-chart-container, esp-alert-filter")
      ) {
        return;
      }

      const collapsedNow = isCardCurrentlyCollapsed(cardEl);

      if (!cardEl.hasAttribute("data-da-initial-expansion")) {
        cardEl.setAttribute(
          "data-da-initial-expansion",
          collapsedNow ? "COLLAPSED_ON_LOAD" : "EXPANDED_ON_LOAD"
        );
      }

      if (collapsedNow) {
        const ch = findCardHeaderChevron(cardEl);
        if (ch) {
          const title = inferRawSectionTitle(cardEl, "Card");
          try {
            ch.click();
            cardEl.setAttribute("data-da-was-auto-expanded", "true");
            expandedNow.push(title);
          } catch (e) {}
        }
      }
    });

    return expandedNow;
  }

  function getScrollableWorkspaceContainers() {
    const scrollables = [];
    const seen = new Set();

    function checkAndAddScroller(el) {
      if (!el || el.nodeType !== 1 || seen.has(el) || !isVisible(el)) return;
      if (el.closest("esp-simple-side-filter-panel-v1, .ag-root-wrapper, .ag-body-viewport")) return;
      const r = el.getBoundingClientRect();
      if (r.width < 350 || r.height < 180) return;
      if (el.scrollHeight > el.clientHeight + 30) {
        const s = window.getComputedStyle(el);
        const ovY = (s.overflowY || "").toLowerCase();
        if (
          ovY === "auto" ||
          ovY === "scroll" ||
          ovY === "overlay" ||
          el === document.scrollingElement ||
          el === document.documentElement ||
          el === document.body
        ) {
          seen.add(el);
          scrollables.push(el);
        }
      }
    }

    document.querySelectorAll("esp-grid-container, esp-complex-filter, esp-chart-container, esp-card-component").forEach((card) => {
      let cur = card.parentElement;
      while (cur && cur !== document.body && cur !== document.documentElement) {
        checkAndAddScroller(cur);
        cur = cur.parentElement;
      }
    });

    document.querySelectorAll("div, main, section").forEach((el) => {
      checkAndAddScroller(el);
    });

    if (document.scrollingElement) {
      checkAndAddScroller(document.scrollingElement);
    }

    scrollables.sort((a, b) => (b.scrollHeight - b.clientHeight) - (a.scrollHeight - a.clientHeight));
    return scrollables;
  }

  function ensureMasterGridRow0Selected() {
    const firstGrid = document.querySelector("esp-grid-container .ag-root-wrapper, [role='grid']");
    if (!firstGrid || !isVisible(firstGrid)) return { triggered: false, reason: "No master grid found" };

    const row0 = firstGrid.querySelector(".ag-pinned-left-cols-container [role='row'][row-index='0'], [role='row'][row-index='0']");
    if (!row0 || !isVisible(row0)) return { triggered: false, reason: "Row 0 not found" };

    const rawInput = row0.querySelector("input[type='radio'], input[type='checkbox'], .ag-selection-checkbox, .custom-radio, label");
    if (!rawInput) return { triggered: false, reason: "No selector in Row 0" };

    const clickTarget = rawInput.closest(".ag-selection-checkbox, .custom-radio, .custom-checkbox, label, .ag-cell") || rawInput;
    try {
      clickTarget.click();
      return { triggered: true, row_text: cleanText(row0.innerText).slice(0, 50) };
    } catch (e) {
      return { triggered: false, reason: String(e) };
    }
  }

  // ============================================================================
  // 3. LIVE SCROLL-SYNCED VISUAL OVERLAYS
  // ============================================================================
  function clearOverlay() {
    window.__daTrackedOverlaySections = null;
    if (window.__daOverlayScrollHandler) {
      window.removeEventListener("scroll", window.__daOverlayScrollHandler, true);
      window.removeEventListener("resize", window.__daOverlayScrollHandler, true);
      window.__daOverlayScrollHandler = null;
    }
    const old = document.getElementById(OVERLAY_ID);
    if (old) old.remove();
  }

  function createOverlayRoot() {
    const existing = document.getElementById(OVERLAY_ID);
    if (existing) existing.remove();
    const ov = document.createElement("div");
    ov.id = OVERLAY_ID;
    ov.style.cssText =
      "position:fixed;top:0;left:0;width:100vw;height:100vh;pointer-events:none;z-index:2147483647;overflow:hidden;";
    document.body.appendChild(ov);
    return ov;
  }

  function drawStaticBadgeBox(ov, box, badgeText, color, dashed = false) {
    if (!box || box.width < 4 || box.height < 4) return;
    const d = document.createElement("div");
    d.style.cssText = `
      position:fixed;left:${box.x}px;top:${box.y}px;width:${box.width}px;height:${box.height}px;
      border:${dashed ? "2px dashed" : "2px solid"} ${color};
      background:${dashed ? "rgba(225,29,72,0.06)" : "rgba(37,99,235,0.10)"};
      box-sizing:border-box;border-radius:3px;pointer-events:none;
    `;
    if (badgeText) {
      const b = document.createElement("span");
      b.innerText = String(badgeText).slice(0, 44);
      b.style.cssText = `
        position:absolute;top:${box.y > 20 ? "-18px" : "2px"};left:0;
        background:${color};color:#fff;font:bold 10px monospace;
        padding:1px 5px;border-radius:3px;white-space:nowrap;
        box-shadow:0 1px 2px rgba(0,0,0,0.35);pointer-events:none;
      `;
      d.appendChild(b);
    }
    ov.appendChild(d);
  }

  function renderPopupOverlay(triggerBox, triggerLabel, popupBox, popupLabel, popupControls = []) {
    clearOverlay();
    const ov = createOverlayRoot();
    if (triggerBox) {
      drawStaticBadgeBox(ov, triggerBox, `Trigger: ${triggerLabel}`, "#d97706", false);
    }
    if (popupBox) {
      drawStaticBadgeBox(ov, popupBox, `Revealed: ${popupLabel}`, "#e11d48", true);
    }
    (popupControls || []).slice(0, 28).forEach((pc, idx) => {
      const b = pc.locators && pc.locators.bounding_box ? pc.locators.bounding_box : pc.bbox;
      if (b) {
        drawStaticBadgeBox(ov, b, `P.${idx + 1}:${(pc.label || "").slice(0, 18)}`, "#2563eb", false);
      }
    });
  }

  function paintTrackedSectionsNow() {
    const sections = window.__daTrackedOverlaySections;
    if (!sections || !Array.isArray(sections)) return 0;
    const ov = createOverlayRoot();

    let headerFloorY = 0;
    const pillBar = document.querySelector("aeap-simple-active-toolbar");
    const topNav = document.querySelector("aeap-primary-toolbar");
    if (pillBar && isVisible(pillBar)) {
      headerFloorY = Math.max(headerFloorY, Math.round(pillBar.getBoundingClientRect().bottom));
    } else if (topNav && isVisible(topNav)) {
      headerFloorY = Math.max(headerFloorY, Math.round(topNav.getBoundingClientRect().bottom));
    }

    const vw = window.innerWidth || 1440;
    const vh = window.innerHeight || 900;
    let drawn = 0;

    sections.forEach((s) => {
      const el =
        (s.section_uid ? document.querySelector(`[data-da-sec-uid="${s.section_uid}"]`) : null) ||
        (s.dom_uid ? document.querySelector(`[data-da-uid="${s.dom_uid}"]`) : null);
      if (!el || !isVisible(el)) return;

      const r = el.getBoundingClientRect();
      const isStickyShell = ["aeap-primary-toolbar", "aeap-simple-active-toolbar", "esp-simple-side-filter-panel-v1"].includes(s.tag);
      const minTopY = isStickyShell ? 0 : Math.max(0, headerFloorY - 2);

      if (r.bottom <= minTopY + 8 || r.top >= vh - 8) return;

      const x = Math.max(2, Math.min(vw - 10, Math.round(r.left)));
      const y = Math.max(minTopY, Math.min(vh - 10, Math.round(r.top)));
      const right = Math.min(vw - 2, Math.round(r.right));
      const bottom = Math.min(vh - 2, Math.round(r.bottom));
      const width = Math.max(8, right - x);
      const height = Math.max(8, bottom - y);

      const isAmber = s.initial_expansion_state === "COLLAPSED_ON_LOAD";
      const color = isAmber ? "#d97706" : "#16a34a";
      const initBadge = isAmber ? " [Was Collapsed]" : "";
      const badgeText = `${s.section_id}: ${s.title}${initBadge}`;

      const d = document.createElement("div");
      d.style.cssText = `
        position:fixed;left:${x}px;top:${y}px;width:${width}px;height:${height}px;
        border:2px dashed ${color};
        background:${isAmber ? "rgba(217,119,6,0.06)" : "rgba(22,163,74,0.05)"};
        box-sizing:border-box;border-radius:3px;pointer-events:none;
      `;

      if (r.top >= minTopY - 6) {
        const b = document.createElement("span");
        b.innerText = String(badgeText).slice(0, 54);
        b.style.cssText = `
          position:absolute;top:${y > 20 ? "-18px" : "2px"};left:0;
          background:${color};color:#fff;font:bold 10px monospace;
          padding:1px 6px;border-radius:3px;white-space:nowrap;
          box-shadow:0 1px 2px rgba(0,0,0,0.35);pointer-events:none;
        `;
        d.appendChild(b);
      }

      ov.appendChild(d);
      drawn++;
    });

    return drawn;
  }

  function renderMacroSectionsOverlay(sections) {
    clearOverlay();
    window.__daTrackedOverlaySections = sections || [];
    const drawn = paintTrackedSectionsNow();

    let rafPending = false;
    window.__daOverlayScrollHandler = () => {
      if (rafPending) return;
      rafPending = true;
      window.requestAnimationFrame(() => {
        rafPending = false;
        paintTrackedSectionsNow();
      });
    };
    window.addEventListener("scroll", window.__daOverlayScrollHandler, true);
    window.addEventListener("resize", window.__daOverlayScrollHandler, true);
    return drawn;
  }

  // ============================================================================
  // 4. CLOSED-LOOP CONTAINER & ELEMENT STATE INSPECTORS
  // ============================================================================
  function inspectGlobalFilterSidebarState() {
    const panel = document.querySelector("esp-simple-side-filter-panel-v1");
    const toggleIcon = document.querySelector("aeap-simple-active-toolbar span.zeb-filter, .filter-toggle-icon span.zeb-filter");
    const panelVisible = Boolean(panel && isVisible(panel));
    return {
      is_open: panelVisible,
      panel_uid: panel ? ensureDomUid(panel) : null,
      panel_bbox: panel && panelVisible ? clampBox(panel.getBoundingClientRect()) : null,
      toggle_icon_uid: toggleIcon ? ensureDomUid(toggleIcon) : null,
      toggle_icon_visible: Boolean(toggleIcon && isVisible(toggleIcon)),
      toggle_icon_locators: toggleIcon
        ? buildScopedLocatorBundle(toggleIcon, document.querySelector("aeap-simple-active-toolbar"), "aeap-simple-active-toolbar", "Filter Toggle")
        : null
    };
  }

  function isPointerInteractive(el) {
    if (!el || el.nodeType !== 1 || !isVisible(el)) return false;
    const tag = el.tagName.toLowerCase();
    if (["a", "button", "input", "select", "textarea"].includes(tag)) return true;
    if (el.hasAttribute("ng-click") || el.getAttribute("role") === "button") return true;
    const s = window.getComputedStyle(el);
    if (s.cursor === "pointer") {
      const direct = getDirectText(el);
      if (direct && direct.length >= 2 && direct.length <= 60) return true;
    }
    return false;
  }

  function inspectActiveContextPillBar() {
    const toolbar = document.querySelector("aeap-simple-active-toolbar, .pills-container");
    if (!toolbar || !isVisible(toolbar)) {
      return { present: false, pills: [], toolbar_actions: [], toggle_icon: null };
    }

    const toggleEl = toolbar.querySelector("span.zeb-filter, .filter-toggle-icon span, .filter-icon-wrapper span");
    const toggleInfo =
      toggleEl && isVisible(toggleEl)
        ? {
            uid: ensureUid(toggleEl),
            locators: buildTieredLocators(toggleEl, "aeap-simple-active-toolbar")
          }
        : null;

    const pills = [];
    toolbar.querySelectorAll("aeap-active-toolbar-pill, .pill-wrapper").forEach((pillEl) => {
      if (!isVisible(pillEl)) return;
      const uid = ensureUid(pillEl);
      const rawText = cleanText(pillEl.innerText);
      if (!rawText) return;

      const leftChev = pillEl.querySelector(
        ".zeb-chevron-left, [class*='chevron-left'], [class*='angle-left'], [title*='Prev' i], [uib-tooltip*='Prev' i]"
      );
      const rightChev = pillEl.querySelector(
        ".zeb-chevron-right, [class*='chevron-right'], [class*='angle-right'], [title*='Next' i], [uib-tooltip*='Next' i]"
      );
      const dropdownCaret = pillEl.querySelector(".caret, .dropdown-toggle, [class*='caret']");

      pills.push({
        uid: uid,
        text: rawText,
        bbox: clampBox(pillEl.getBoundingClientRect()),
        has_left_chevron: Boolean(leftChev && isVisible(leftChev)),
        left_chevron_uid: leftChev && isVisible(leftChev) ? ensureUid(leftChev) : null,
        left_chevron_bbox: leftChev && isVisible(leftChev) ? clampBox(leftChev.getBoundingClientRect()) : null,
        left_chevron_locators: leftChev && isVisible(leftChev) ? buildTieredLocators(leftChev, "aeap-active-toolbar-pill") : null,
        has_right_chevron: Boolean(rightChev && isVisible(rightChev)),
        right_chevron_uid: rightChev && isVisible(rightChev) ? ensureUid(rightChev) : null,
        right_chevron_bbox: rightChev && isVisible(rightChev) ? clampBox(rightChev.getBoundingClientRect()) : null,
        right_chevron_locators: rightChev && isVisible(rightChev) ? buildTieredLocators(rightChev, "aeap-active-toolbar-pill") : null,
        has_dropdown: Boolean(dropdownCaret && isVisible(dropdownCaret)),
        locators: buildTieredLocators(pillEl, "aeap-simple-active-toolbar")
      });
    });

    const toolbarActions = [];
    const seenActionLabels = new Set();
    toolbar.querySelectorAll("*").forEach((el) => {
      if (!isPointerInteractive(el)) return;
      if (el.closest("aeap-active-toolbar-pill, .pill-wrapper, .filter-toggle-icon")) return;
      const lbl = getDirectText(el) || getLabelForElement(el);
      if (!lbl || lbl.length < 2 || lbl.length > 60) return;
      const key = lbl.toLowerCase();
      if (seenActionLabels.has(key)) return;
      seenActionLabels.add(key);
      const uid = ensureUid(el);
      toolbarActions.push({
        uid: uid,
        label: lbl,
        bbox: clampBox(el.getBoundingClientRect()),
        locators: buildTieredLocators(el, "aeap-simple-active-toolbar")
      });
    });

    return {
      present: true,
      toggle_icon: toggleInfo,
      pills: pills,
      toolbar_actions: toolbarActions
    };
  }

  function inspectLevel1AccordionLive(l1Label) {
    const panel = document.querySelector("esp-simple-side-filter-panel-v1");
    if (!panel || !isVisible(panel)) return { found: false };
    const targetLow = cleanText(l1Label).toLowerCase();

    for (const hdrEl of Array.from(panel.querySelectorAll(".accordion-label"))) {
      if (!isVisible(hdrEl) || hdrEl.closest("esp-filter-sub-accordion-v1")) continue;
      const rawTxt = cleanText(getDirectText(hdrEl) || hdrEl.innerText || "");
      if (rawTxt.toLowerCase() === targetLow || rawTxt.toLowerCase().startsWith(targetLow)) {
        hdrEl.scrollIntoView({ block: "nearest", inline: "nearest" });
        const accWrapper = hdrEl.closest("esp-filter-accordion-v1, .filter-accordion-element") || hdrEl.parentElement;
        const hasMinus = Boolean(hdrEl.querySelector(".zeb-minus") || (accWrapper && accWrapper.querySelector(":scope > .zeb-minus")));
        const hasVisibleSubs = Boolean(
          accWrapper && Array.from(accWrapper.querySelectorAll("esp-filter-sub-accordion-v1")).some(isVisible)
        );
        const isExpanded = hasMinus || hasVisibleSubs;
        const iconEl = hdrEl.querySelector(".zeb-add, .zeb-minus") || hdrEl;
        return {
          found: true,
          label: rawTxt,
          is_expanded: isExpanded,
          header_uid: ensureDomUid(hdrEl),
          icon_uid: ensureDomUid(iconEl),
          wrapper_uid: accWrapper ? ensureDomUid(accWrapper) : ensureDomUid(hdrEl),
          bbox: clampBox(hdrEl.getBoundingClientRect()),
          locators: buildScopedLocatorBundle(hdrEl, panel, "esp-simple-side-filter-panel-v1", rawTxt)
        };
      }
    }
    return { found: false };
  }

  function inspectSubAccordionLive(parentLabel, subLabel) {
    const panel = document.querySelector("esp-simple-side-filter-panel-v1");
    if (!panel || !isVisible(panel)) return { found: false };
    const sTarget = cleanText(subLabel).replace(/\s+\d+\s+selected$/i, "").toLowerCase();

    const allSubs = Array.from(panel.querySelectorAll("esp-filter-sub-accordion-v1")).filter(isVisible);
    for (const subEl of allSubs) {
      const firstLine = cleanText((subEl.innerText || "").split("\n")[0]);
      const baseTitle = firstLine.replace(/\s+\d+\s+selected$/i, "").trim();
      if (baseTitle.toLowerCase() === sTarget || firstLine.toLowerCase().startsWith(sTarget)) {
        subEl.scrollIntoView({ block: "nearest", inline: "nearest" });
        const addIcon = subEl.querySelector(".zeb-add");
        const minusIcon = subEl.querySelector(".zeb-minus");
        const headerBar =
          subEl.querySelector(".accordion-label, .sub-accordion-header, div.pointer, span.pointer") ||
          Array.from(subEl.querySelectorAll("div, span")).find(
            (n) => isVisible(n) && !n.classList.contains("zeb-add") && !n.classList.contains("zeb-minus") && cleanText(n.innerText).length >= 2
          ) ||
          subEl;

        const hasVisibleOptions = Array.from(
          subEl.querySelectorAll("input[type='checkbox'], [class*='custom-checkbox'], [role='checkbox'], input[type='text'], input[type='search']")
        ).some(isVisible);
        const isExpanded = Boolean((minusIcon && isVisible(minusIcon)) || hasVisibleOptions);

        const openClickTarget = (addIcon && isVisible(addIcon) ? addIcon : null) || headerBar;
        const closeClickTarget = (minusIcon && isVisible(minusIcon) ? minusIcon : null) || headerBar;

        return {
          found: true,
          sub_uid: ensureDomUid(subEl),
          header_uid: ensureDomUid(headerBar),
          open_target_uid: ensureDomUid(openClickTarget),
          close_target_uid: ensureDomUid(closeClickTarget),
          label: baseTitle || firstLine,
          verbatim_header: firstLine,
          is_expanded: isExpanded,
          bbox: clampBox(headerBar.getBoundingClientRect()),
          locators: buildScopedLocatorBundle(headerBar, panel, "esp-simple-side-filter-panel-v1", baseTitle || firstLine)
        };
      }
    }
    return { found: false };
  }

  function extractGlobalFilterShellControls() {
    const panel = document.querySelector("esp-simple-side-filter-panel-v1");
    if (!panel || !isVisible(panel)) return { found: false };
    const scope = "esp-simple-side-filter-panel-v1";

    const viewSavedIcon =
      panel.querySelector("span[title='view' i], span[uib-tooltip*='Saved' i], .zeb-bookmark, [class*='bookmark']") ||
      Array.from(panel.querySelectorAll(".filter-header span.pointer, .header span.pointer"))[0];
    const savePresetIcon =
      panel.querySelector("span[title='Save' i], span[uib-tooltip*='Save' i], .zeb-save, [class*='save']") ||
      Array.from(panel.querySelectorAll(".filter-header span.pointer, .header span.pointer"))[1];

    const dimensionTabs = [];
    const seenTabLabels = new Set();
    panel.querySelectorAll("esp-filter-panel-tab").forEach((tEl, idx) => {
      if (!isVisible(tEl)) return;
      const lbl = cleanText(tEl.innerText || tEl.textContent);
      if (!lbl || seenTabLabels.has(lbl.toLowerCase())) return;
      seenTabLabels.add(lbl.toLowerCase());
      const clickTarget = tEl.querySelector(".tab-container > div, .ibmplexsans, span") || tEl;
      const isSelected = Boolean(
        tEl.querySelector(".tab-selected, .active") ||
        String(tEl.className || "").includes("tab-selected")
      );
      dimensionTabs.push({
        index: idx + 1,
        uid: ensureDomUid(clickTarget),
        tab_root_uid: ensureDomUid(tEl),
        label: lbl,
        is_selected: isSelected,
        bbox: clampBox(tEl.getBoundingClientRect()),
        locators: buildScopedLocatorBundle(clickTarget, panel, scope, lbl)
      });
    });

    const searchInRoot = panel.querySelector("esp-filter-panel-search esp-multiselect-dropdown, esp-multiselect-dropdown");
    const searchInClickable = searchInRoot
      ? searchInRoot.querySelector(".dropdown-label, .dropdown-toggle, [uib-dropdown-toggle], button") || searchInRoot
      : null;
    const searchInput = panel.querySelector("input[placeholder*='search' i], input[type='text'], input[type='search']");
    const matchListToggle = panel.querySelector(".zeb-slider, [class*='switch'], input[type='checkbox'][ng-model*='match' i]");

    let retainSelectionBox = null;
    panel.querySelectorAll("label, div, span").forEach((n) => {
      if (retainSelectionBox || !isVisible(n)) return;
      const t = getDirectText(n);
      if (t && t.length >= 3 && !n.closest("esp-filter-accordion-v1, esp-filter-action-panel, esp-filter-panel-tab")) {
        const container = n.closest("label") || n.parentElement || n;
        const cb = container.querySelector(":scope > [class*='custom-checkbox'], :scope > input[type='checkbox']");
        if (cb && isVisible(cb)) {
          retainSelectionBox = { cb, label: t };
        }
      }
    });

    const level1Accordions = [];
    const seenL1Labels = new Set();
    panel.querySelectorAll(".accordion-label").forEach((hdrEl) => {
      if (!isVisible(hdrEl)) return;
      if (hdrEl.closest("esp-filter-sub-accordion-v1")) return;

      const rawLabel = cleanText(getDirectText(hdrEl) || hdrEl.innerText || "");
      if (!rawLabel || seenL1Labels.has(rawLabel.toLowerCase())) return;
      seenL1Labels.add(rawLabel.toLowerCase());

      const liveInfo = inspectLevel1AccordionLive(rawLabel);
      level1Accordions.push({
        index: level1Accordions.length + 1,
        uid: liveInfo.header_uid || ensureDomUid(hdrEl),
        icon_uid: liveInfo.icon_uid || ensureDomUid(hdrEl),
        label: rawLabel,
        is_expanded: Boolean(liveInfo.is_expanded),
        bbox: clampBox(hdrEl.getBoundingClientRect()),
        locators: buildScopedLocatorBundle(hdrEl, panel, scope, rawLabel)
      });
    });

    let aggregateBoxEl = null;
    let aggregateWrapperEl = null;
    let aggregateLabelTxt = "";
    const actionPanel = panel.querySelector("esp-filter-action-panel") || panel;
    actionPanel.querySelectorAll("[class*='custom-checkbox'], input[type='checkbox']").forEach((cb) => {
      if (aggregateBoxEl || !isVisible(cb)) return;
      if (cb.closest("esp-filter-accordion-v1, esp-filter-panel-search")) return;
      const wrapper = cb.closest("label") || cb.parentElement || cb;
      const txt = cleanText(wrapper.innerText || "");
      if (txt) {
        aggregateBoxEl = cb;
        aggregateWrapperEl = wrapper;
        aggregateLabelTxt = txt;
      }
    });

    const footerButtons = Array.from(actionPanel.querySelectorAll("button")).filter(isVisible);
    const splitCaretBtn = actionPanel.querySelector(
      "button.dropdown-toggle-split, .btn-group button.dropdown-toggle, .dropdown-toggle"
    );
    const nonCaretBtns = footerButtons.filter((b) => b !== splitCaretBtn);
    const resetBtn = nonCaretBtns[0] || null;
    const applyBtn = nonCaretBtns[1] || nonCaretBtns[0] || null;

    const aggChecked = aggregateBoxEl ? readLiveCheckboxState(aggregateBoxEl) : null;

    return {
      found: true,
      panel_uid: ensureDomUid(panel),
      header_controls: {
        view_saved_presets:
          viewSavedIcon && isVisible(viewSavedIcon)
            ? {
                uid: ensureDomUid(viewSavedIcon),
                label: getLabelForElement(viewSavedIcon) || "View Presets",
                bbox: clampBox(viewSavedIcon.getBoundingClientRect()),
                locators: buildScopedLocatorBundle(viewSavedIcon, panel, scope, getLabelForElement(viewSavedIcon) || "view")
              }
            : null,
        save_preset:
          savePresetIcon && isVisible(savePresetIcon)
            ? {
                uid: ensureDomUid(savePresetIcon),
                label: getLabelForElement(savePresetIcon) || "Save Preset",
                bbox: clampBox(savePresetIcon.getBoundingClientRect()),
                locators: buildScopedLocatorBundle(savePresetIcon, panel, scope, getLabelForElement(savePresetIcon) || "Save")
              }
            : null
      },
      dimension_tabs: dimensionTabs,
      search_controls: {
        search_in_dropdown:
          searchInClickable && isVisible(searchInClickable)
            ? {
                uid: ensureDomUid(searchInClickable),
                current_value: cleanText(searchInRoot.innerText),
                bbox: clampBox(searchInClickable.getBoundingClientRect()),
                locators: buildScopedLocatorBundle(searchInClickable, panel, `${scope} esp-filter-panel-search`, cleanText(searchInRoot.innerText))
              }
            : null,
        search_input:
          searchInput && isVisible(searchInput)
            ? {
                uid: ensureDomUid(searchInput),
                placeholder: searchInput.getAttribute("placeholder") || "",
                bbox: clampBox(searchInput.getBoundingClientRect()),
                locators: buildScopedLocatorBundle(searchInput, panel, scope, searchInput.getAttribute("placeholder") || "")
              }
            : null,
        match_list_toggle:
          matchListToggle && isVisible(matchListToggle)
            ? {
                uid: ensureDomUid(matchListToggle),
                label: getLabelForElement(matchListToggle) || "Toggle Switch",
                checked: readLiveCheckboxState(matchListToggle),
                bbox: clampBox(matchListToggle.getBoundingClientRect()),
                locators: buildScopedLocatorBundle(matchListToggle, panel, scope, getLabelForElement(matchListToggle) || "")
              }
            : null,
        retain_previous_selection:
          retainSelectionBox && isVisible(retainSelectionBox.cb)
            ? {
                uid: ensureDomUid(retainSelectionBox.cb),
                label: retainSelectionBox.label,
                checked: readLiveCheckboxState(retainSelectionBox.cb),
                bbox: clampBox(retainSelectionBox.cb.getBoundingClientRect()),
                locators: buildScopedLocatorBundle(retainSelectionBox.cb, panel, scope, retainSelectionBox.label)
              }
            : null
      },
      level_1_accordions: level1Accordions,
      footer_controls: {
        aggregate_values_checkbox:
          aggregateBoxEl && isVisible(aggregateBoxEl)
            ? {
                uid: ensureDomUid(aggregateBoxEl),
                wrapper_uid: aggregateWrapperEl ? ensureDomUid(aggregateWrapperEl) : ensureDomUid(aggregateBoxEl),
                label: aggregateLabelTxt,
                checked: aggChecked,
                bbox: clampBox(aggregateBoxEl.getBoundingClientRect()),
                locators: buildScopedLocatorBundle(aggregateBoxEl, actionPanel, `${scope} esp-filter-action-panel`, aggregateLabelTxt)
              }
            : null,
        reset_button: resetBtn
          ? {
              uid: ensureDomUid(resetBtn),
              label: cleanText(resetBtn.innerText),
              disabled: isDisabled(resetBtn),
              bbox: clampBox(resetBtn.getBoundingClientRect()),
              locators: buildScopedLocatorBundle(resetBtn, actionPanel, `${scope} esp-filter-action-panel`, cleanText(resetBtn.innerText))
            }
          : null,
        apply_filters_button: applyBtn
          ? {
              uid: ensureDomUid(applyBtn),
              label: cleanText(applyBtn.innerText),
              disabled: isDisabled(applyBtn),
              bbox: clampBox(applyBtn.getBoundingClientRect()),
              locators: buildScopedLocatorBundle(applyBtn, actionPanel, `${scope} esp-filter-action-panel`, cleanText(applyBtn.innerText))
            }
          : null,
        split_dropdown_caret:
          splitCaretBtn && isVisible(splitCaretBtn)
            ? {
                uid: ensureDomUid(splitCaretBtn),
                label: "Split Action Caret",
                disabled: isDisabled(splitCaretBtn),
                bbox: clampBox(splitCaretBtn.getBoundingClientRect()),
                locators: buildScopedLocatorBundle(splitCaretBtn, actionPanel, `${scope} esp-filter-action-panel`, "")
              }
            : null
      }
    };
  }

  function discoverLiveSubAccordionsInParent(parentLabel) {
    const panel = document.querySelector("esp-simple-side-filter-panel-v1");
    if (!panel || !isVisible(panel)) return [];
    const pTarget = cleanText(parentLabel).toLowerCase();

    let parentAccEl = null;
    for (const hdrEl of Array.from(panel.querySelectorAll(".accordion-label"))) {
      if (!isVisible(hdrEl) || hdrEl.closest("esp-filter-sub-accordion-v1")) continue;
      const txt = cleanText(getDirectText(hdrEl) || hdrEl.innerText).toLowerCase();
      if (txt === pTarget || txt.startsWith(pTarget)) {
        parentAccEl = hdrEl.closest("esp-filter-accordion-v1, .filter-accordion-element") || hdrEl.parentElement;
        break;
      }
    }

    const searchRoot = parentAccEl && parentAccEl.querySelectorAll("esp-filter-sub-accordion-v1").length > 0 ? parentAccEl : panel;
    const subs = [];
    const seenSubLabels = new Set();

    searchRoot.querySelectorAll("esp-filter-sub-accordion-v1").forEach((subEl) => {
      if (!isVisible(subEl)) return;
      const firstLine = cleanText((subEl.innerText || "").split("\n")[0]);
      const baseTitle = firstLine.replace(/\s+\d+\s+selected$/i, "").trim();
      const titleKey = (baseTitle || firstLine).toLowerCase();
      if (!titleKey || titleKey === pTarget || seenSubLabels.has(titleKey)) return;

      seenSubLabels.add(titleKey);
      const liveSub = inspectSubAccordionLive(parentLabel, baseTitle || firstLine);
      if (liveSub.found) {
        subs.push({
          index: subs.length + 1,
          ...liveSub
        });
      }
    });

    return subs;
  }

  function collapseAllOpenSubAccordionsInSidebar() {
    const panel = document.querySelector("esp-simple-side-filter-panel-v1");
    if (!panel || !isVisible(panel)) return 0;
    let count = 0;
    panel.querySelectorAll("esp-filter-sub-accordion-v1").forEach((subEl) => {
      if (!isVisible(subEl)) return;
      const minusIcon = subEl.querySelector(".zeb-minus, [aria-expanded='true']");
      const hasVisibleOptions = Array.from(
        subEl.querySelectorAll("input[type='checkbox'], [class*='custom-checkbox'], [role='checkbox']")
      ).some(isVisible);
      if (minusIcon && isVisible(minusIcon)) {
        try {
          minusIcon.click();
          count++;
        } catch (e) {}
      } else if (hasVisibleOptions) {
        const hdr = subEl.querySelector(".accordion-label, span.pointer, div.pointer");
        if (hdr && isVisible(hdr)) {
          try {
            hdr.click();
            count++;
          } catch (e) {}
        }
      }
    });
    return count;
  }

  function extractCleanSubAccordionOptions(parentLabel, childLabel) {
    const panel = document.querySelector("esp-simple-side-filter-panel-v1");
    if (!panel || !isVisible(panel)) return { detected: false };
    const cTarget = cleanText(childLabel).replace(/\s+\d+\s+selected$/i, "").toLowerCase();

    let targetSubEl = null;
    for (const subEl of Array.from(panel.querySelectorAll("esp-filter-sub-accordion-v1"))) {
      if (!isVisible(subEl)) continue;
      const firstLine = cleanText((subEl.innerText || "").split("\n")[0]).replace(/\s+\d+\s+selected$/i, "").toLowerCase();
      if (firstLine === cTarget || firstLine.startsWith(cTarget)) {
        targetSubEl = subEl;
        break;
      }
    }

    if (!targetSubEl) return { detected: false };

    const subScope = `esp-simple-side-filter-panel-v1 esp-filter-sub-accordion-v1:has-text("${escapeQuotes(childLabel)}")`;
    const headerBar = targetSubEl.querySelector(".accordion-label, .sub-accordion-header");
    const rawOptions = [];
    const seenLabels = new Set();

    const searchInp = targetSubEl.querySelector(
      "input[type='text'], input[type='search']"
    );
    if (searchInp && isVisible(searchInp)) {
      const ph = searchInp.getAttribute("placeholder") || "Search";
      rawOptions.push({
        uid: ensureDomUid(searchInp),
        tag: "input",
        role: "searchbox",
        label: ph,
        checked: false,
        locators: buildScopedLocatorBundle(searchInp, targetSubEl, subScope, ph)
      });
      seenLabels.add(ph.toLowerCase());
    }

    let checkboxRank = 0;
    targetSubEl.querySelectorAll("label, li, div, span").forEach((node) => {
      if (!isVisible(node)) return;
      if (headerBar && (headerBar === node || headerBar.contains(node) || node.contains(headerBar))) return;

      const rawTxt = (node.innerText || "").trim();
      if (!rawTxt || rawTxt.includes("\n")) return;
      const cleanTxt = cleanText(rawTxt);
      if (!cleanTxt || cleanTxt.length > 85) return;
      if (cleanTxt.toLowerCase() === cTarget || /^\d+\s+selected$/i.test(cleanTxt)) return;

      const cbEl =
        node.querySelector(":scope > input[type='checkbox'], :scope > [class*='custom-checkbox']") ||
        (node.previousElementSibling && String(node.previousElementSibling.className || "").includes("custom-checkbox")
          ? node.previousElementSibling
          : null) ||
        node.parentElement?.querySelector(":scope > input[type='checkbox'], :scope > [class*='custom-checkbox']");
      if (!cbEl) return;

      if (seenLabels.has(cleanTxt.toLowerCase())) return;
      seenLabels.add(cleanTxt.toLowerCase());

      checkboxRank++;
      const targetCb = cbEl;
      const wrapperNode = node.closest("label, li") || node.parentElement || node;
      rawOptions.push({
        uid: ensureDomUid(targetCb),
        text_uid: ensureDomUid(node),
        wrapper_uid: ensureDomUid(wrapperNode),
        tag: targetCb.tagName.toLowerCase(),
        role: "checkbox",
        is_master_toggle_candidate: checkboxRank === 1,
        label: cleanTxt,
        checked: readLiveCheckboxState(targetCb),
        locators: buildScopedLocatorBundle(targetCb, targetSubEl, subScope, cleanTxt)
      });
    });

    const regularOpts = rawOptions.filter((o) => o.role === "checkbox" && !o.is_master_toggle_candidate);
    const masterToggle = rawOptions.find((o) => o.role === "checkbox" && o.is_master_toggle_candidate);
    return {
      detected: rawOptions.length > 0,
      sub_uid: ensureDomUid(targetSubEl),
      sub_scope_selector: subScope,
      bbox: clampBox(targetSubEl.getBoundingClientRect()),
      total_options_count: regularOpts.length,
      has_select_all: Boolean(masterToggle),
      master_toggle_control: masterToggle || null,
      has_search_box: rawOptions.some((o) => o.role === "searchbox"),
      sample_options: regularOpts.slice(0, 12).map((o) => o.label),
      interactive_controls: rawOptions.slice(0, 22)
    };
  }

  // ============================================================================
  // 5. PERSISTENT vs. TRANSIENT FULL-PAGE INTERACTIVE SNAPSHOT & DIFFING (v8.0)
  // ============================================================================
  function isInsideTransientDropdownMenu(el) {
    if (!el || el.nodeType !== 1) return false;
    return Boolean(
      el.closest(
        ".dropdown-menu, .uib-dropdown-menu, [role='listbox'], [role='menu'], .ag-menu, .ag-popup"
      )
    );
  }

  function inferUniversalControlRole(el) {
    if (!el || el.nodeType !== 1) return "any";
    const tag = el.tagName.toLowerCase();
    const cls = String(el.className || "").toLowerCase();
    if (
      cls.includes("custom-checkbox") ||
      cls.includes("zeb-slider") ||
      (tag === "input" && (el.type === "checkbox" || el.type === "radio")) ||
      el.getAttribute("role") === "checkbox" ||
      el.getAttribute("role") === "switch"
    ) {
      return "checkbox_or_switch";
    }
    if (tag === "input" || tag === "textarea") return "input";
    if (
      tag === "esp-multiselect-dropdown" ||
      tag === "select" ||
      cls.includes("dropdown-toggle") ||
      el.hasAttribute("uib-dropdown-toggle")
    ) {
      return "dropdown";
    }
    if (
      cls.includes("accordion-label") ||
      cls.includes("zeb-add") ||
      cls.includes("zeb-minus") ||
      cls.includes("chevron") ||
      tag === "esp-filter-sub-accordion-v1"
    ) {
      return "expandable";
    }
    if (cls.includes("ag-header-cell")) return "grid_header";
    if (cls.includes("ag-cell")) return "grid_cell";
    return "button_or_link";
  }

  function snapshotFullPageInteractiveState() {
    const sections = discoverVisualSectionsSnapshot();
    const sectionSummaries = sections.map((s) => {
      const secEl = document.querySelector(`[data-da-sec-uid="${s.section_uid}"]`) || document.querySelector(`[data-da-uid="${s.dom_uid}"]`);
      return {
        section_id: s.section_id || s.section_uid,
        section_uid: s.section_uid,
        dom_uid: s.dom_uid,
        title: s.raw_title,
        tag: s.tag,
        bbox: secEl ? clampBox(secEl.getBoundingClientRect()) : { x: 0, y: 0, width: 0, height: 0, cx: 0, cy: 0 },
        ag_grid_summary: s.grid_summary
      };
    });

    function findOwningSection(el) {
      for (const s of sections) {
        const secEl = document.querySelector(`[data-da-sec-uid="${s.section_uid}"]`) || document.querySelector(`[data-da-uid="${s.dom_uid}"]`);
        if (secEl && secEl.contains(el)) {
          return { title: s.raw_title, tag: s.tag, section_uid: s.section_uid };
        }
      }
      if (el.closest("modal-container, [role='dialog'], .modal-dialog")) {
        return { title: "Modal Dialog", tag: "modal-container", section_uid: "modal" };
      }
      return { title: "Main Workspace", tag: "body", section_uid: "body" };
    }

    const persistentControlsBySig = {};
    const transientMenuOptions = [];

    const q = [
      "button",
      "a",
      "input",
      "select",
      "aeap-active-toolbar-pill",
      "[class*='chevron-left']",
      "[class*='chevron-right']",
      "esp-filter-sub-accordion-v1",
      ".accordion-label",
      "[class*='custom-checkbox']",
      ".zeb-slider",
      ".ag-header-cell",
      "span[title]",
      "[ng-click]"
    ].join(", ");

    const candidates = new Set(Array.from(document.querySelectorAll(q)));
    document.querySelectorAll("aeap-simple-active-toolbar *, esp-simple-side-filter-panel-v1 *, div.title *").forEach((el) => {
      if (isPointerInteractive(el)) candidates.add(el);
    });

    candidates.forEach((el) => {
      if (!isVisible(el)) return;
      const r = el.getBoundingClientRect();
      if (r.width < 5 || r.height < 5) return;

      const uid = ensureUid(el);
      const lbl = getLabelForElement(el).slice(0, 80);
      if (!lbl && !el.matches("[class*='chevron'], [class*='custom-checkbox'], .zeb-slider, button.dropdown-toggle-split")) {
        return;
      }

      if (isInsideTransientDropdownMenu(el)) {
        if (lbl) transientMenuOptions.push(lbl);
        return;
      }

      const secInfo = findOwningSection(el);
      const role = inferUniversalControlRole(el);
      const cleanLbl = lbl || el.className || el.tagName.toLowerCase();
      const sig = `${secInfo.title}::${role}::${cleanLbl}`;

      const cbState = role === "checkbox_or_switch" ? readLiveCheckboxState(el) : null;
      persistentControlsBySig[sig] = {
        signature: sig,
        uid: uid,
        section_title: secInfo.title,
        section_scope: secInfo.tag,
        tag: (el.tagName || "").toLowerCase(),
        control_role: role,
        label: cleanLbl,
        checked: cbState,
        disabled: isDisabled(el),
        bbox: clampBox(r),
        locators: buildTieredLocators(el, secInfo.tag)
      };
    });

    const pillBar = inspectActiveContextPillBar();
    return {
      active_tab: getActiveWorkspaceTabName(),
      sections: sectionSummaries,
      pill_bar: {
        pills: (pillBar.pills || []).map((p) => p.text),
        toolbar_actions: (pillBar.toolbar_actions || []).map((a) => a.label)
      },
      persistent_controls: persistentControlsBySig,
      transient_menu_options: Array.from(new Set(transientMenuOptions))
    };
  }

  function diffFullPageInteractiveState(beforeSnap) {
    const afterSnap = snapshotFullPageInteractiveState();
    const beforeMap = (beforeSnap && beforeSnap.persistent_controls) || {};
    const afterMap = afterSnap.persistent_controls || {};

    const newlyMountedPersistent = [];
    const unmountedPersistent = [];
    const stateMutated = [];

    Object.keys(afterMap).forEach((sig) => {
      const a = afterMap[sig];
      const b = beforeMap[sig];
      if (!b) {
        if (!/^\d+\s+selected$/i.test(a.label)) {
          newlyMountedPersistent.push(a);
        }
      } else {
        if (a.checked !== b.checked && a.checked !== null) {
          stateMutated.push({
            signature: sig,
            uid: a.uid,
            section_title: a.section_title,
            label: a.label,
            change: `checked: ${b.checked} -> ${a.checked}`,
            bbox: a.bbox
          });
        } else if (a.disabled !== b.disabled) {
          stateMutated.push({
            signature: sig,
            uid: a.uid,
            section_title: a.section_title,
            label: a.label,
            change: `disabled: ${b.disabled} -> ${a.disabled}`,
            bbox: a.bbox
          });
        }
      }
    });

    Object.keys(beforeMap).forEach((sig) => {
      if (!afterMap[sig]) {
        unmountedPersistent.push(beforeMap[sig]);
      }
    });

    const beforeMenu = new Set((beforeSnap && beforeSnap.transient_menu_options) || []);
    const newlyOpenedMenuOptions = (afterSnap.transient_menu_options || []).filter((x) => !beforeMenu.has(x));

    const activeModal = document.querySelector("modal-container[role='dialog'], .modal-dialog, .modal-content");
    const modalOpen = Boolean(activeModal && isVisible(activeModal));
    const modalText = modalOpen ? cleanText(activeModal.innerText).slice(0, 300) : null;

    return {
      active_tab_before: beforeSnap ? beforeSnap.active_tab : null,
      active_tab_after: afterSnap.active_tab,
      pills_before: beforeSnap && beforeSnap.pill_bar ? beforeSnap.pill_bar.pills : [],
      pills_after: afterSnap.pill_bar.pills,
      toolbar_actions_before: beforeSnap && beforeSnap.pill_bar ? beforeSnap.pill_bar.toolbar_actions : [],
      toolbar_actions_after: afterSnap.pill_bar.toolbar_actions,
      modal_opened: modalOpen,
      modal_preview_text: modalText,
      transient_menu_opened: newlyOpenedMenuOptions.length > 0,
      transient_menu_options: newlyOpenedMenuOptions,
      newly_mounted_persistent_controls: newlyMountedPersistent,
      unmounted_persistent_controls: unmountedPersistent,
      state_mutated: stateMutated,
      sections_after: afterSnap.sections
    };
  }

  /**
   * Resolves a control live in the DOM using its registered ControlDescriptor:
   * 1. First checks live `[data-da-uid]` if still attached and visible.
   * 2. Next checks the verified scoped CSS locator (`primary_locator`).
   * 3. Next falls back to coordinate hit-testing (`elementFromPoint(cx, cy)`) if bbox matches role.
   */
  function resolveRegisteredControlLive(descriptor) {
    if (!descriptor) return { found: false };

    if (descriptor.uid) {
      const byUid = document.querySelector(`[data-da-uid="${descriptor.uid}"]`);
      if (byUid && isVisible(byUid)) {
        const target = resolveInnerClickTarget(byUid);
        return {
          found: true,
          uid: ensureDomUid(target),
          bbox: clampBox(target.getBoundingClientRect()),
          current_boolean_state: descriptor.control_role === "checkbox_or_switch" ? readLiveCheckboxState(target) : null
        };
      }
    }

    const locBundle = descriptor.locators || {};
    const candidatesCss = [
      locBundle.primary,
      ...(locBundle.fallback_strategies || []).map((s) => s.scoped_css)
    ].filter(Boolean);

    for (const css of candidatesCss) {
      try {
        if (css.includes(":has-text(") || css.includes(">>")) continue;
        const nodes = Array.from(document.querySelectorAll(css)).filter(isVisible);
        if (nodes.length === 1) {
          const target = resolveInnerClickTarget(nodes[0]);
          return {
            found: true,
            uid: ensureDomUid(target),
            bbox: clampBox(target.getBoundingClientRect()),
            current_boolean_state: descriptor.control_role === "checkbox_or_switch" ? readLiveCheckboxState(target) : null
          };
        } else if (nodes.length > 1 && descriptor.label) {
          const wantLow = cleanText(descriptor.label).toLowerCase();
          const matched = nodes.find((n) => getLabelForElement(n).toLowerCase().includes(wantLow)) || nodes[0];
          const target = resolveInnerClickTarget(matched);
          return {
            found: true,
            uid: ensureDomUid(target),
            bbox: clampBox(target.getBoundingClientRect()),
            current_boolean_state: descriptor.control_role === "checkbox_or_switch" ? readLiveCheckboxState(target) : null
          };
        }
      } catch (e) {}
    }

    // Fallback: Scoped search inside section + label
    let scopeRoot = document.body;
    if (locBundle.section_scope_selector && locBundle.section_scope_selector !== "body") {
      try {
        const sr = document.querySelector(locBundle.section_scope_selector);
        if (sr && isVisible(sr)) scopeRoot = sr;
      } catch (e) {}
    }

    if (descriptor.label) {
      const wantLow = cleanText(descriptor.label).toLowerCase();
      const allInScope = Array.from(scopeRoot.querySelectorAll("*")).filter(isVisible);
      for (const el of allInScope) {
        const l = (getDirectText(el) || getLabelForElement(el)).toLowerCase();
        if (l === wantLow) {
          const target = resolveInnerClickTarget(el);
          return {
            found: true,
            uid: ensureDomUid(target),
            bbox: clampBox(target.getBoundingClientRect()),
            current_boolean_state: descriptor.control_role === "checkbox_or_switch" ? readLiveCheckboxState(target) : null
          };
        }
      }
    }

    return { found: false };
  }

  function snapshotVisibleDomState() {
    const uids = [];
    document.querySelectorAll("*").forEach((el) => {
      if (isVisible(el)) {
        uids.push(ensureDomUid(el));
      }
    });
    return { uids };
  }

  function diffFloatingOverlayOrModal(beforeState) {
    const beforeSet = new Set((beforeState && beforeState.uids) || []);
    const modalRoot = Array.from(
      document.querySelectorAll(
        "modal-container, [role='dialog'], .modal-dialog, esp-save-filter-modal, .dropdown-menu.show, .uib-dropdown-menu, .ag-menu, .popover"
      )
    ).find((el) => isVisible(el) && (!beforeSet.has(ensureDomUid(el)) || el.matches("modal-container, [role='dialog'], .dropdown-menu.show")));

    const newEls = [];
    document.querySelectorAll("*").forEach((el) => {
      if (!isVisible(el)) return;
      if (el.closest(`#${OVERLAY_ID}, esp-loader, .loader-container, esp-toast`)) return;
      const uid = ensureDomUid(el);
      if (!beforeSet.has(uid) || (modalRoot && modalRoot.contains(el))) {
        newEls.push(el);
      }
    });

    if (newEls.length === 0 && !modalRoot) return { detected: false };

    const mainRoot =
      modalRoot ||
      newEls.filter((el) => !newEls.some((other) => other !== el && other.contains(el)))[0] ||
      newEls[0];

    const popupScope = computeRelativeCss(mainRoot, document.body);
    const controls = [];
    const seenLabels = new Set();

    mainRoot.querySelectorAll("button, input, select, textarea, a, li, [role='option'], [role='menuitem'], label, span.pointer").forEach((el) => {
      if (!isVisible(el)) return;
      const rawTxt = cleanText(
        el.getAttribute("placeholder") ||
        el.getAttribute("title") ||
        el.getAttribute("aria-label") ||
        getDirectText(el) ||
        el.innerText ||
        ""
      );
      if (!rawTxt || rawTxt.length > 75 || rawTxt.includes("\n")) return;
      const key = rawTxt.toLowerCase();
      if (seenLabels.has(key)) return;
      seenLabels.add(key);

      controls.push({
        uid: ensureDomUid(el),
        tag: el.tagName.toLowerCase(),
        label: rawTxt,
        disabled: isDisabled(el),
        bbox: clampBox(el.getBoundingClientRect()),
        locators: buildScopedLocatorBundle(el, mainRoot, popupScope, rawTxt)
      });
    });

    return {
      detected: controls.length > 0 || Boolean(modalRoot),
      popup_uid: ensureDomUid(mainRoot),
      popup_tag: mainRoot.tagName.toLowerCase(),
      popup_scope: popupScope,
      is_modal_dialog: Boolean(mainRoot.closest("modal-container, [role='dialog']") || mainRoot.matches("modal-container, [role='dialog']")),
      bbox: clampBox(mainRoot.getBoundingClientRect()),
      controls_count: controls.length,
      option_labels: controls.map((c) => c.label).slice(0, 25),
      interactive_controls: controls.slice(0, 30)
    };
  }

  function closeOpenModalOrDropdown() {
    let closed = false;
    const modals = document.querySelectorAll("modal-container, [role='dialog'], .modal.show, .modal-dialog");
    modals.forEach((m) => {
      if (!isVisible(m)) return;
      const closeBtn =
        m.querySelector(".zeb-close, .close, [aria-label='Close' i], [title='Close' i], .button-cancel button") ||
        Array.from(m.querySelectorAll("button")).find((b) => isVisible(b) && isDisabled(b) === false && b.
          innerText && /^(cancel|close)$/i.test(cleanText(b.innerText)));
      if (closeBtn && isVisible(closeBtn)) {
        try {
          closeBtn.click();
          closed = true;
        } catch (e) {}
      }
    });
    return closed;
  }

  // ============================================================================
  // 6. WORKSPACE TAB & SECTION DISCOVERY
  // ============================================================================
  function discoverWorkspaceTabs() {
    const tabs = [];
    const seen = new Set();
    const candidates = document.querySelectorAll(
      "aeap-primary-toolbar .analysis-tabs span, aeap-primary-toolbar [role='tab'], .analysis-tabs span"
    );
    candidates.forEach((el, idx) => {
      if (!isVisible(el)) return;
      const txt = cleanText(el.innerText || el.textContent);
      if (!txt || txt.length < 2 || txt.length > 40 || seen.has(txt.toLowerCase())) return;
      seen.add(txt.toLowerCase());

      const wrapper = el.parentElement || el;
      const s = window.getComputedStyle(el);
      const ws = window.getComputedStyle(wrapper);
      const cls = `${el.className || ""} ${wrapper.className || ""}`.toLowerCase();
      const hasBottomBorder =
        parseFloat(s.borderBottomWidth || "0") >= 2 ||
        parseFloat(ws.borderBottomWidth || "0") >= 2;
      const isActive =
        cls.includes("active") ||
        cls.includes("selected") ||
        el.getAttribute("aria-selected") === "true" ||
        hasBottomBorder;

      const r = el.getBoundingClientRect();
      tabs.push({
        tab_index: idx,
        label: txt,
        is_export_action: txt.toLowerCase() === "export",
        is_active: isActive,
        dom_uid: ensureDomUid(el),
        bbox: { x: Math.round(r.left), y: Math.round(r.top), width: Math.round(r.width), height: Math.round(r.height) }
      });
    });

    if (tabs.length > 0 && !tabs.some((t) => t.is_active)) {
      const m = window.location.href.match(/[?&]tabIndex=(\d+)/i);
      const urlIdx = m ? parseInt(m[1], 10) : 0;
      if (tabs[urlIdx]) {
        tabs[urlIdx].is_active = true;
      } else {
        tabs[0].is_active = true;
      }
    }
    return tabs;
  }

  function getActiveWorkspaceTabName() {
    const tabs = discoverWorkspaceTabs();
    const active = tabs.find((t) => t.is_active);
    if (active) return active.label;
    const m = window.location.href.match(/[?&]tabIndex=(\d+)/i);
    if (m && tabs[parseInt(m[1], 10)]) {
      return tabs[parseInt(m[1], 10)].label;
    }
    return tabs.length > 0 ? tabs[0].label : "Workspace";
  }

  function inferRawSectionTitle(secEl, fallbackTitle) {
    const tag = secEl.tagName.toLowerCase();
    if (tag === "esp-simple-side-filter-panel-v1") return "Global Filter Sidebar";
    if (tag === "aeap-primary-toolbar") return "Top Workspace Navigation Bar";
    if (tag === "aeap-simple-active-toolbar") return "Active Filter Summary Pill Bar";

    const titleCandidates = secEl.querySelectorAll(
      "div.title, .card-title, .panel-title, h1, h2, h3, h4, h5, [class*='header-title']"
    );
    for (const tc of Array.from(titleCandidates)) {
      if (!isVisible(tc)) continue;
      for (const ch of Array.from(tc.querySelectorAll("span, label, div, h1, h2, h3, h4"))) {
        if (ch.closest("button, esp-multiselect-dropdown, .float-right, ul.breadcrumbs, .breadcrumbs")) continue;
        const d = getDirectText(ch);
        if (d && d.length >= 2 && d.length <= 55 && !/^\d+\s+rows?\s+out\s+of/i.test(d)) {
          return d;
        }
      }
      const dTc = getDirectText(tc);
      if (dTc && dTc.length >= 2 && dTc.length <= 55 && !/^\d+\s+rows?\s+out\s+of/i.test(dTc)) {
        return dTc;
      }
    }
    return fallbackTitle;
  }

  function extractDistinctFieldLabelsInSection(secEl) {
    const labels = [];
    secEl.querySelectorAll("label, .filter-label, span, div").forEach((n) => {
      if (!isVisible(n)) return;
      if (n.closest("esp-multiselect-dropdown, button, .ag-root-wrapper, div.title, .card-title")) return;
      const t = getDirectText(n).replace(/\*$/, "").replace(/:$/, "").trim();
      if (t && t.length >= 2 && t.length <= 28 && !labels.includes(t)) {
        labels.push(t);
      }
    });
    return labels;
  }

  function countSectionInteractiveControls(secEl) {
    const ctrls = secEl.querySelectorAll(
      "button, esp-multiselect-dropdown, esp-filter-panel-tab, aeap-active-toolbar-pill, " +
      "esp-filter-accordion-v1, input, select, [role='tab'], [uib-tooltip], [title]"
    );
    let count = 0;
    ctrls.forEach((c) => {
      if (!isVisible(c)) return;
      if (c.closest(".ag-body-viewport")) return;
      if (c.closest("esp-filter-sub-accordion-v1")) return;
      count++;
    });
    return count;
  }

  function extractQuickGridSummary(secEl) {
    const gridRoot = secEl.querySelector(".ag-root-wrapper, [role='grid'], [role='treegrid']");
    if (!gridRoot || !isVisible(gridRoot)) return null;
    const cols = [];
    const seen = new Set();
    gridRoot.querySelectorAll("[role='columnheader'], .ag-header-cell").forEach((hEl) => {
      if (!isVisible(hEl)) return;
      const colId = hEl.getAttribute("col-id") || "";
      const txt = cleanText(hEl.innerText || hEl.textContent);
      const key = colId || txt;
      if (key && !seen.has(key)) {
        seen.add(key);
        cols.push(txt || colId);
      }
    });

    const rowSet = new Set();
    gridRoot.querySelectorAll(".ag-pinned-left-cols-container [role='row'], .ag-center-cols-container [role='row']").forEach((rEl) => {
      if (!isVisible(rEl)) return;
      const rIdx = rEl.getAttribute("row-index") || rEl.getAttribute("row-id");
      if (rIdx !== null) rowSet.add(rIdx);
    });

    const pagMatch = cleanText(secEl.innerText).match(/(?:Showing\s+\d+\s+out\s+of|rows?\s+out\s+of)\s+([\d,]+)/i);
    return {
      visible_col_count: cols.length,
      sample_headers: cols.slice(0, 6),
      visible_row_count: rowSet.size,
      pagination_total: pagMatch ? pagMatch[1] : null
    };
  }

  function discoverVisualSectionsSnapshot() {
    const vw = window.innerWidth || 1440;
    const vh = window.innerHeight || 900;
    const candidates = [];

    const ATOMIC_OR_INNER_TAGS = new Set([
      "esp-row-dimentional-grid",
      "aeap-active-toolbar-pill",
      "esp-filter-panel-tab",
      "esp-filter-accordion-v1",
      "esp-filter-sub-accordion-v1",
      "esp-multiselect-dropdown",
      "esp-filter-panel-search",
      "esp-filter-action-panel",
      "esp-grid-icons-component",
      "esp-right-menu-modal",
      "esp-footer-v2",
      "aeap-left-side-menu-nav",
      "ag-grid-angular"
    ]);

    const CANONICAL_SECTION_TAGS = new Set([
      "aeap-primary-toolbar",
      "aeap-simple-active-toolbar",
      "esp-simple-side-filter-panel-v1",
      "esp-grid-container",
      "esp-complex-filter",
      "esp-chart-container",
      "esp-alert-filter"
    ]);

    function addCandidate(el, kind, fallback) {
      if (!el || !isVisible(el) || el === document.body || el === document.documentElement) return;
      const tagLow = el.tagName.toLowerCase();
      if (ATOMIC_OR_INNER_TAGS.has(tagLow)) return;

      if (tagLow === "esp-card-component" && el.closest("esp-grid-container, esp-complex-filter, esp-chart-container, esp-alert-filter")) {
        return;
      }
      if (!CANONICAL_SECTION_TAGS.has(tagLow)) {
        const innerCanonical = el.querySelector(
          "esp-grid-container, esp-complex-filter, esp-chart-container, esp-simple-side-filter-panel-v1"
        );
        if (innerCanonical && isVisible(innerCanonical)) {
          return;
        }
      }

      if (el.closest("modal-container, [role='dialog'], esp-toast")) return;
      if (el.parentElement && el.parentElement.closest("esp-simple-side-filter-panel-v1")) return;

      const r = el.getBoundingClientRect();
      if (r.width < 80 || r.height < 28) return;
      if (r.width > vw * 0.96 && r.height > vh * 0.92 && !CANONICAL_SECTION_TAGS.has(tagLow)) return;

      if (!el.hasAttribute("data-da-initial-expansion")) {
        el.setAttribute(
          "data-da-initial-expansion",
          isCardCurrentlyCollapsed(el) ? "COLLAPSED_ON_LOAD" : "EXPANDED_ON_LOAD"
        );
      }

      candidates.push({
        el,
        tag: tagLow,
        isCanonical: CANONICAL_SECTION_TAGS.has(tagLow),
        kind,
        fallback,
        rawRect: { left: r.left, top: r.top, width: r.width, height: r.height },
        area: r.width * r.height
      });
    }

    document.querySelectorAll(
      "aeap-primary-toolbar, aeap-simple-active-toolbar, esp-simple-side-filter-panel-v1, " +
      "esp-grid-container, esp-complex-filter, esp-chart-container, esp-alert-filter, esp-card-component"
    ).forEach((el) => {
      addCandidate(el, "CANONICAL_COMPONENT", `<${el.tagName.toLowerCase()}>`);
    });

    document.querySelectorAll("*").forEach((el) => {
      if (!isVisible(el)) return;
      const tag = el.tagName.toLowerCase();
      if (tag.includes("-") && !CANONICAL_SECTION_TAGS.has(tag) && !ATOMIC_OR_INNER_TAGS.has(tag)) {
        const r = el.getBoundingClientRect();
        if (r.width >= 180 && r.height >= 40 && !(r.width > vw * 0.94 && r.height > vh * 0.88)) {
          addCandidate(el, "CUSTOM_COMPONENT", `<${tag}>`);
        }
      }
    });

    const pruned = [];
    for (const cand of candidates) {
      const duplicate = pruned.find((existing) => {
        if (existing.el === cand.el) return true;
        const ix1 = Math.max(cand.rawRect.left, existing.rawRect.left);
        const iy1 = Math.max(cand.rawRect.top, existing.rawRect.top);
        const ix2 = Math.min(cand.rawRect.left + cand.rawRect.width, existing.rawRect.left + existing.rawRect.width);
        const iy2 = Math.min(cand.rawRect.top + cand.rawRect.height, existing.rawRect.top + existing.rawRect.height);
        const inter = Math.max(0, ix2 - ix1) * Math.max(0, iy2 - iy1);
        const union = cand.area + existing.area - inter;
        return union > 0 && inter / union > 0.78;
      });
      if (duplicate) continue;

      if (!cand.isCanonical) {
        const childCount = candidates.filter(
          (other) => other !== cand && cand.el.contains(other.el) && other.area < cand.area * 0.80 && other.rawRect.height >= 35
        ).length;
        if (childCount >= 1) continue;
      }

      pruned.push(cand);
    }

    const finalSections = pruned.filter((cand) => {
      const enclosing = pruned.find((other) => other !== cand && other.el.contains(cand.el));
      if (!enclosing) return true;
      if (cand.isCanonical && !enclosing.isCanonical) return true;
      return false;
    });

    return finalSections.map((sec, idx) => {
      const uid = ensureDomUid(sec.el);
      const secUid = ensureSectionUid(sec.el);
      const rawTitle = inferRawSectionTitle(sec.el, `Section_${idx + 1}`);
      const fields = extractDistinctFieldLabelsInSection(sec.el);
      const gridSummary = extractQuickGridSummary(sec.el);
      const ctrlCount = countSectionInteractiveControls(sec.el);
      const initExp = sec.el.getAttribute("data-da-initial-expansion") || "EXPANDED_ON_LOAD";

      return {
        section_uid: secUid,
        dom_uid: uid,
        tag: sec.tag,
        raw_title: rawTitle,
        initial_expansion_state: initExp,
        was_auto_expanded: sec.el.getAttribute("data-da-was-auto-expanded") === "true",
        field_labels: fields,
        controls_count: ctrlCount,
        has_ag_grid: Boolean(gridSummary),
        grid_summary: gridSummary,
        has_svg_chart: Boolean(sec.el.querySelector("canvas, svg, [class*='ag-chart']")),
        is_currently_collapsed: isCardCurrentlyCollapsed(sec.el)
      };
    });
  }

  async function discoverAllSectionsAcrossVerticalScroll() {
    clearOverlay();
    const bySecUid = new Map();

    function mergePass(passSections, scrollOrderBase) {
      passSections.forEach((s, idx) => {
        if (!bySecUid.has(s.section_uid)) {
          bySecUid.set(s.section_uid, {
            ...s,
            discovery_order: scrollOrderBase + idx
          });
        } else {
          const ex = bySecUid.get(s.section_uid);
          if (!ex.has_ag_grid && s.has_ag_grid) {
            ex.has_ag_grid = true;
            ex.grid_summary = s.grid_summary;
          }
          if ((s.controls_count || 0) > (ex.controls_count || 0)) {
            ex.controls_count = s.controls_count;
          }
          if ((s.field_labels || []).length > (ex.field_labels || []).length) {
            ex.field_labels = s.field_labels;
          }
          ex.is_currently_collapsed = s.is_currently_collapsed;
          ex.was_auto_expanded = ex.was_auto_expanded || s.was_auto_expanded;
        }
      });
    }

    mergePass(discoverVisualSectionsSnapshot(), 0);
    const expandedPass0 = expandOnlyTrulyCollapsedWorkspaceCards();
    if (expandedPass0.length > 0) {
      await new Promise((r) => setTimeout(r, 450));
      mergePass(discoverVisualSectionsSnapshot(), 10);
    }

    const scrollables = getScrollableWorkspaceContainers();
    for (const scroller of scrollables.slice(0, 2)) {
      const origScrollTop = scroller.scrollTop;
      scroller.scrollTop = 0;
      await new Promise((r) => setTimeout(r, 200));
      mergePass(discoverVisualSectionsSnapshot(), 50);

      const stepPx = Math.max(350, Math.floor(scroller.clientHeight * 0.65));
      for (let pass = 1; pass <= 8; pass++) {
        const prevTop = scroller.scrollTop;
        const maxTop = scroller.scrollHeight - scroller.clientHeight;
        if (prevTop >= maxTop - 5) break;
        scroller.scrollTop = Math.min(maxTop, prevTop + stepPx);
        await new Promise((r) => setTimeout(r, 260));

        mergePass(discoverVisualSectionsSnapshot(), pass * 100);
        const expandedHere = expandOnlyTrulyCollapsedWorkspaceCards();
        if (expandedHere.length > 0) {
          await new Promise((r) => setTimeout(r, 450));
          mergePass(discoverVisualSectionsSnapshot(), pass * 100 + 10);
        }
      }
      scroller.scrollTop = origScrollTop;
      await new Promise((r) => setTimeout(r, 220));
    }

    const allList = Array.from(bySecUid.values());
    const titleCounts = {};
    allList.forEach((s) => {
      const k = (s.raw_title || "").toLowerCase();
      titleCounts[k] = (titleCounts[k] || 0) + 1;
    });

    allList.forEach((s, idx) => {
      s.section_id = `S${idx + 1}`;
      const el = document.querySelector(`[data-da-sec-uid="${s.section_uid}"]`);
      let uniqueTitle = s.raw_title;
      if (titleCounts[(s.raw_title || "").toLowerCase()] > 1) {
        if (s.field_labels && s.field_labels.length > 0) {
          uniqueTitle = `${s.raw_title} (${s.field_labels.slice(0, 3).join(", ")})`;
        } else {
          uniqueTitle = `${s.raw_title} #${idx + 1}`;
        }
      }
      s.title = uniqueTitle;

      const tag = s.tag;
      let scopeSelector = tag;
      if (el && !["aeap-primary-toolbar", "aeap-simple-active-toolbar", "esp-simple-side-filter-panel-v1"].includes(tag)) {
        const allSameTag = Array.from(document.querySelectorAll(tag)).filter(isVisible);
        const tagIdx = allSameTag.indexOf(el);
        if (allSameTag.length === 1) {
          scopeSelector = tag;
        } else if (titleCounts[(s.raw_title || "").toLowerCase()] === 1 && !s.raw_title.startsWith("Section_")) {
          scopeSelector = `${tag}:has-text("${escapeQuotes(s.raw_title)}")`;
        } else if (tagIdx >= 0) {
          scopeSelector = `${tag} >> nth=${tagIdx}`;
        }
      }
      s.section_scope_selector = scopeSelector;
    });

    return allList;
  }

  return {
    __version: "8.0.0-control-registry-and-backward-slicer",
    ensureDomUid,
    isVisible,
    isLoaderVisible,
    clearOverlay,
    isCardCurrentlyCollapsed,
    expandOnlyTrulyCollapsedWorkspaceCards,
    ensureMasterGridRow0Selected,
    renderMacroSectionsOverlay,
    renderPopupOverlay,
    discoverWorkspaceTabs,
    getActiveWorkspaceTabName,
    discoverVisualSections: discoverVisualSectionsSnapshot,
    discoverAllSectionsAcrossVerticalScroll,
    inspectGlobalFilterSidebarState,
    inspectActiveContextPillBar,
    inspectLevel1AccordionLive,
    inspectSubAccordionLive,
    inspectCheckboxStateByUid,
    extractGlobalFilterShellControls,
    discoverLiveSubAccordionsInParent,
    collapseAllOpenSubAccordionsInSidebar,
    extractCleanSubAccordionOptions,
    snapshotVisibleDomState,
    diffFloatingOverlayOrModal,
    closeOpenModalOrDropdown,
    snapshotFullPageInteractiveState,
    diffFullPageInteractiveState,
    resolveRegisteredControlLive
  };
})();
