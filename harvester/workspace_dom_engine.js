/**
 * SEAL v2 — harvester/workspace_dom_engine.js (v1.8 — Strict Promo Targeting & Sortable Column Inspector)
 * ======================================================================================================
 * Enhancements in v1.8:
 *   1. STRICT PROMO-ONLY FLAG TARGETING (`findClickableTimeSeriesCellFlags`):
 *      - Strictly requires the resolved pinned-left row metric label to match `/\bpromo(?:s|tion|tions)?\b/i`.
 *      - Explicitly blocks `Planner Flag`, `Forecast Explainability`, `Instock`, `Imputed`, `Override`,
 *        and `Comment` rows/icons so Layer 1 NEVER clicks a Planner Flag or Explainability icon!
 *   2. SORTABLE METRIC COLUMN INSPECTOR (`discoverSortableMetricColumnsInGrid` & `inspectColumnSortState`):
 *      - Discovers all visible sortable metric columns in the master grid (excluding pinned-left identifier,
 *        checkbox/radio, and status columns) and inspects their live sort state (`asc`, `desc`, `none`)
 *        so Layer 1 can sort each metric column in Descending order one at a time when hunting for a Promo flag.
 *   3. HORIZONTAL SCROLL HELPER FOR TIME-SERIES GRIDS (`scrollGridCenterViewportToFraction`):
 *      - Scrolls `.ag-body-horizontal-scroll-viewport` / `.ag-center-cols-viewport` horizontally so Promo
 *        flags in off-screen date columns are de-virtualized and discovered.
 * ======================================================================================================
 */
(() => {
  const core = window.__DARulesEngine;
  if (!core) {
    console.error("[SEAL v2] window.__DARulesEngine must be loaded before workspace_dom_engine.js!");
    return;
  }

  const ensureDomUid = core.ensureDomUid;
  const isVisible = core.isVisible;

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
    const width = Math.max(6, Math.min(vw - x - 2, Math.round(r.width || 12)));
    const height = Math.max(6, Math.min(vh - y - 2, Math.round(r.height || 12)));
    return {
      x,
      y,
      width,
      height,
      cx: Math.round(x + width / 2),
      cy: Math.round(y + height / 2)
    };
  }

  function buildQuickScopedLocator(el, scopeSelector, label) {
    if (!el || el.nodeType !== 1) {
      return {
        section_scope_selector: scopeSelector || "body",
        primary: "",
        primary_locator: "",
        bounding_box: { x: 0, y: 0, width: 0, height: 0, cx: 0, cy: 0 }
      };
    }
    const scope = scopeSelector || "body";
    const tag = el.tagName.toLowerCase();
    const cleanLbl = cleanText(label || el.getAttribute("title") || el.getAttribute("aria-label") || el.innerText || "").slice(0, 65);
    const strategies = [];

    for (const a of ["col-id", "row-index", "data-testid", "aria-label", "uib-tooltip", "title", "placeholder", "name", "ng-click"]) {
      const v = el.getAttribute(a);
      if (v && v.length <= 80 && !v.includes('"')) {
        const css = scope !== "body" ? `${scope} ${tag}[${a}="${escapeQuotes(v)}"]` : `${tag}[${a}="${escapeQuotes(v)}"]`;
        strategies.push({
          kind: `tier1_attr_${a}`,
          scoped_css: css,
          playwright_expr: `page.locator('${escapeQuotes(css)}').first`
        });
      }
    }

    if (cleanLbl && !cleanLbl.startsWith("<")) {
      const textSel = scope !== "body" ? `${scope} ${tag}:has-text("${escapeQuotes(cleanLbl)}")` : `${tag}:has-text("${escapeQuotes(cleanLbl)}")`;
      strategies.push({
        kind: "tier2_scoped_tag_text",
        scoped_css: textSel,
        playwright_expr: `page.locator('${escapeQuotes(textSel)}').first`
      });
    }

    const best = strategies[0] || {
      kind: "tier3_tag",
      scoped_css: scope !== "body" ? `${scope} ${tag}` : tag,
      playwright_expr: `page.locator('${escapeQuotes(scope !== "body" ? `${scope} ${tag}` : tag)}').first`
    };

    return {
      section_scope_selector: scope,
      primary: best.scoped_css,
      primary_locator: best.scoped_css,
      css: best.scoped_css,
      playwright_expr: best.playwright_expr,
      strategy_used: best.kind,
      fallback_strategies: strategies,
      bounding_box: clampBox(el.getBoundingClientRect())
    };
  }

  // ============================================================================
  // 1. PRECISE WORKSPACE TAB DISCOVERY & ACTIVE TAB DETECTION
  // ============================================================================
  function discoverWorkspaceTabsPrecise() {
    const rawTabs = [];
    const seen = new Set();
    const candidates = document.querySelectorAll(
      "aeap-primary-toolbar .analysis-tabs span, aeap-primary-toolbar [role='tab'], .analysis-tabs span"
    );

    candidates.forEach((el) => {
      if (!isVisible(el)) return;
      const txt = cleanText(el.innerText || el.textContent);
      if (!txt || txt.length < 2 || txt.length > 40 || seen.has(txt.toLowerCase())) return;
      seen.add(txt.toLowerCase());

      let hasActiveClassOrAttr = false;
      let hasBottomBorder = false;
      let computedColor = "";
      let fontWeightNum = 400;
      let clickNode = el;

      let cur = el;
      for (let depth = 0; depth < 4 && cur && cur !== document.body; depth++) {
        const cls = String(cur.className || "").toLowerCase();
        if (
          cls.includes("active") ||
          cls.includes("selected") ||
          cur.getAttribute("aria-selected") === "true"
        ) {
          hasActiveClassOrAttr = true;
        }
        const st = window.getComputedStyle(cur);
        if (
          parseFloat(st.borderBottomWidth || "0") >= 1.5 &&
          st.borderBottomStyle !== "none" &&
          st.borderBottomColor !== "rgba(0, 0, 0, 0)" &&
          st.borderBottomColor !== "transparent"
        ) {
          hasBottomBorder = true;
        }
        if (depth === 0) {
          computedColor = st.color || "";
          fontWeightNum = parseInt(st.fontWeight || "400", 10) || (st.fontWeight === "bold" ? 700 : 400);
        }
        if (cur.tagName.toLowerCase() === "li" || cur.tagName.toLowerCase() === "a" || cur.hasAttribute("ng-click")) {
          clickNode = cur;
        }
        if (cur.classList && cur.classList.contains("analysis-tabs")) break;
        cur = cur.parentElement;
      }

      rawTabs.push({
        tab_index: rawTabs.length,
        label: txt,
        is_export_action: txt.toLowerCase() === "export",
        has_active_dom_signal: hasActiveClassOrAttr || hasBottomBorder,
        computed_color: computedColor,
        font_weight: fontWeightNum,
        dom_uid: ensureDomUid(el),
        wrapper_uid: ensureDomUid(clickNode),
        bbox: clampBox(el.getBoundingClientRect()),
        locators: buildQuickScopedLocator(el, "aeap-primary-toolbar", txt)
      });
    });

    const urlMatch = window.location.href.match(/[?&]tabIndex=(\d+)/i);
    const urlTabIdx = urlMatch ? parseInt(urlMatch[1], 10) : null;
    const domActiveTabs = rawTabs.filter((t) => t.has_active_dom_signal);

    const colorCounts = {};
    rawTabs.forEach((t) => {
      colorCounts[t.computed_color] = (colorCounts[t.computed_color] || 0) + 1;
    });
    const uniqueColoredTab = rawTabs.find((t) => colorCounts[t.computed_color] === 1 && rawTabs.length > 2);

    let activeIdx = 0;
    if (domActiveTabs.length === 1) {
      activeIdx = domActiveTabs[0].tab_index;
    } else if (urlTabIdx !== null && urlTabIdx >= 0 && urlTabIdx < rawTabs.length) {
      activeIdx = urlTabIdx;
    } else if (uniqueColoredTab) {
      activeIdx = uniqueColoredTab.tab_index;
    }

    rawTabs.forEach((t, idx) => {
      t.is_active = idx === activeIdx;
    });

    return rawTabs;
  }

  function getActiveWorkspaceTabNamePrecise() {
    const tabs = discoverWorkspaceTabsPrecise();
    const active = tabs.find((t) => t.is_active);
    return active ? active.label : (tabs[0] ? tabs[0].label : "Workspace");
  }

  // ============================================================================
  // 2. AUTHORITATIVE COLLAPSED CARD DETECTOR & MULTI-TARGET EXPANDER
  // ============================================================================
  function refineSectionTitle(secEl, currentTitle) {
    if (!secEl) return currentTitle;
    const tag = secEl.tagName.toLowerCase();
    if (tag === "esp-complex-filter" || tag === "esp-alert-filter") {
      if (!currentTitle || currentTitle.startsWith("Section_")) {
        return "Filter";
      }
    }
    if (!currentTitle || currentTitle.startsWith("Section_") || currentTitle === "Collapsed Card") {
      const hdrCandidates = secEl.querySelectorAll(
        "div.title, .card-title, .header-title, .filter-title, h1, h2, h3, h4, h5, span.title, .card-header span, .title span, .title label"
      );
      for (const h of Array.from(hdrCandidates)) {
        if (!isVisible(h)) continue;
        if (h.closest("button, esp-multiselect-dropdown, .ag-root-wrapper")) continue;
        const t = getDirectText(h) || cleanText(h.innerText.split("\n")[0]);
        if (
          t &&
          t.length >= 2 &&
          t.length <= 60 &&
          !/^\d+\s+rows?\s+out\s+of/i.test(t) &&
          !/^(?:columns|hide\s+all|show\s+all|multi\s+select)$/i.test(t)
        ) {
          return t;
        }
      }
      const firstHeader = secEl.querySelector(".ag-pinned-left-header .ag-header-cell-text, .ag-header-cell-text");
      if (firstHeader && isVisible(firstHeader)) {
        const hTxt = cleanText(firstHeader.innerText);
        if (hTxt) return `Grid (${hTxt})`;
      }
    }
    return currentTitle;
  }

  function inspectWorkspaceCardCollapseState(cardEl) {
    if (!cardEl || !isVisible(cardEl)) {
      return { is_collapsed: false, reason: "not_visible" };
    }
    const tag = cardEl.tagName.toLowerCase();
    if (["aeap-primary-toolbar", "aeap-simple-active-toolbar", "esp-simple-side-filter-panel-v1"].includes(tag)) {
      return { is_collapsed: false, reason: "shell_toolbar" };
    }

    const cardRect = cardEl.getBoundingClientRect();
    const titleBar = cardEl.querySelector("div.title, .card-title, .card-header, .panel-heading") || cardEl;

    const headerChevrons = Array.from(
      titleBar.querySelectorAll(
        "span.chevron, [class*='chevron'], [class*='caret'], .zeb-add, .zeb-minus, i.fa"
      )
    ).filter((ch) => isVisible(ch) && !ch.closest("esp-multiselect-dropdown, button, .ag-root-wrapper"));

    const explicitCollapsedChevron = headerChevrons.find((ch) => {
      const cls = `${ch.className || ""} ${(ch.parentElement && ch.parentElement.className) || ""}`.toLowerCase();
      return (
        cls.includes("collapsed") ||
        cls.includes("chevron-right") ||
        cls.includes("caret-right") ||
        cls.includes("zeb-add") ||
        cls.includes("fa-plus") ||
        ch.getAttribute("aria-expanded") === "false"
      );
    });

    const agGridBody = Array.from(
      cardEl.querySelectorAll(".ag-root-wrapper, [role='grid'], [role='treegrid']")
    ).find((g) => isVisible(g) && g.getBoundingClientRect().height >= 36);

    const chartBody = Array.from(
      cardEl.querySelectorAll("canvas, svg.highcharts-root, .ag-chart-wrapper")
    ).find((c) => isVisible(c) && !titleBar.contains(c) && c.getBoundingClientRect().height >= 45);

    const filterDropdownsInBody = Array.from(
      cardEl.querySelectorAll("esp-multiselect-dropdown, input[type='text'], select")
    ).filter((d) => isVisible(d) && !titleBar.contains(d));

    let hasExpandedBody = false;
    if (tag === "esp-grid-container" || cardEl.querySelector("ag-grid-angular, esp-row-dimentional-grid")) {
      hasExpandedBody = Boolean(agGridBody);
    } else if (tag === "esp-chart-container") {
      hasExpandedBody = Boolean(chartBody);
    } else if (tag === "esp-complex-filter" || tag === "esp-alert-filter") {
      hasExpandedBody = filterDropdownsInBody.length > 0 && cardRect.height >= 68;
    } else {
      hasExpandedBody = Boolean(agGridBody || chartBody || filterDropdownsInBody.length > 0 || cardRect.height > 110);
    }

    const isCollapsed = Boolean(
      explicitCollapsedChevron ||
      (!hasExpandedBody && (cardRect.height <= 98 || headerChevrons.length > 0))
    );

    const primaryChevron = explicitCollapsedChevron || headerChevrons[0] || null;
    const titleTextSpan = Array.from(titleBar.querySelectorAll("span, label, h1, h2, h3, h4, div")).find((n) => {
      if (!isVisible(n) || n === primaryChevron) return false;
      if (n.closest("button, esp-multiselect-dropdown, .float-right")) return false;
      const t = getDirectText(n);
      return t && t.length >= 2 && !/^\d+\s+rows?\s+out\s+of/i.test(t) && !/^hide\s+all/i.test(t);
    }) || titleBar;

    return {
      is_collapsed: isCollapsed,
      has_expanded_body: hasExpandedBody,
      card_height: Math.round(cardRect.height),
      chevron_el: primaryChevron,
      title_text_el: titleTextSpan,
      title_bar_el: titleBar
    };
  }

  function verifyCardExpandedLive(cardUid) {
    const cardEl = cardUid ? document.querySelector(`[data-da-uid="${cardUid}"]`) : null;
    if (!cardEl || !isVisible(cardEl)) return { found: false, is_expanded: false };
    const st = inspectWorkspaceCardCollapseState(cardEl);
    return {
      found: true,
      is_expanded: !st.is_collapsed && st.has_expanded_body,
      is_collapsed: st.is_collapsed,
      card_height: st.card_height
    };
  }

  function triggerNativeCardExpand(cardUid, chevronUid, titleTextUid, titleBarUid) {
    const candidates = [
      chevronUid ? document.querySelector(`[data-da-uid="${chevronUid}"]`) : null,
      titleTextUid ? document.querySelector(`[data-da-uid="${titleTextUid}"]`) : null,
      titleBarUid ? document.querySelector(`[data-da-uid="${titleBarUid}"]`) : null,
      cardUid ? document.querySelector(`[data-da-uid="${cardUid}"] [ng-click]`) : null
    ].filter(Boolean);

    let fired = false;
    for (const el of candidates) {
      try {
        el.click();
        if (window.angular && typeof window.angular.element === "function") {
          const ngEl = window.angular.element(el);
          if (ngEl && typeof ngEl.triggerHandler === "function") {
            ngEl.triggerHandler("click");
          }
        }
        fired = true;
      } catch (e) {}
    }
    return fired;
  }

  function findCollapsedCardsAndMountTriggers() {
    const triggers = [];
    const seenCardUids = new Set();

    document.querySelectorAll("a, button, span, div, label").forEach((el) => {
      if (!isVisible(el) || isDisabled(el)) return;
      if (el.closest("aeap-primary-toolbar, aeap-simple-active-toolbar, esp-simple-side-filter-panel-v1, .ag-root-wrapper")) return;
      const directTxt = getDirectText(el) || cleanText(el.innerText);
      if (!directTxt || directTxt.length < 4 || directTxt.length > 60 || directTxt.includes("\n")) return;
      if (/^hide\b/i.test(directTxt)) return;

      if (
        /^(?:show\s+all\s+\w+|show\s+locations?|view\s+all\s+locations?|expand\s+all|show\s+details)/i.test(directTxt) ||
        /\bshow\s+all\s+locations\b/i.test(directTxt)
      ) {
        const clickEl = el.closest("a, button, [ng-click], .pointer") || el;
        const uid = ensureDomUid(clickEl);
        if (!seenCardUids.has(uid)) {
          seenCardUids.add(uid);
          triggers.push({
            kind: "DEDICATED_SHOW_MOUNT_TRIGGER",
            uid: uid,
            chevron_uid: uid,
            title_text_uid: ensureDomUid(el),
            title_bar_uid: ensureDomUid(clickEl.parentElement || clickEl),
            card_uid: uid,
            label: directTxt,
            bbox: clampBox(clickEl.getBoundingClientRect()),
            locators: buildQuickScopedLocator(clickEl, "body", directTxt)
          });
        }
      }
    });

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

      const collapseState = inspectWorkspaceCardCollapseState(cardEl);

      if (!cardEl.hasAttribute("data-da-initial-expansion")) {
        cardEl.setAttribute(
          "data-da-initial-expansion",
          collapseState.is_collapsed ? "COLLAPSED_ON_LOAD" : "EXPANDED_ON_LOAD"
        );
      }

      if (collapseState.is_collapsed) {
        const cardUid = ensureDomUid(cardEl);
        if (seenCardUids.has(cardUid)) return;
        seenCardUids.add(cardUid);

        const chevEl = collapseState.chevron_el;
        const txtEl = collapseState.title_text_el;
        const barEl = collapseState.title_bar_el;
        const primaryEl = chevEl || txtEl || barEl || cardEl;

        const rawTitle = refineSectionTitle(cardEl, cleanText(barEl ? barEl.innerText : "").split("\n")[0] || "Collapsed Card");
        triggers.push({
          kind: "COLLAPSED_CARD_HEADER",
          uid: ensureDomUid(primaryEl),
          chevron_uid: chevEl ? ensureDomUid(chevEl) : null,
          title_text_uid: txtEl ? ensureDomUid(txtEl) : null,
          title_bar_uid: barEl ? ensureDomUid(barEl) : null,
          card_uid: cardUid,
          label: rawTitle,
          bbox: clampBox(primaryEl.getBoundingClientRect()),
          title_bbox: txtEl ? clampBox(txtEl.getBoundingClientRect()) : clampBox(primaryEl.getBoundingClientRect()),
          locators: buildQuickScopedLocator(primaryEl, cardEl.tagName.toLowerCase(), rawTitle)
        });
      }
    });

    return triggers;
  }

  function readRowSelectionState(rowEl) {
    if (!rowEl) return false;
    const rowCls = String(rowEl.className || "").toLowerCase();
    if (rowCls.includes("ag-row-selected") || rowEl.getAttribute("aria-selected") === "true") {
      return true;
    }
    const uncheckExplicit = rowEl.querySelector(
      ".custom-checkbox-unchecked, .custom-radio-unchecked"
    );
    const checkedNode = rowEl.querySelector(
      ".custom-checkbox-checked, .custom-radio-checked, .ag-checked, " +
      "input[type='radio']:checked, input[type='checkbox']:checked, [aria-checked='true']"
    );
    if (checkedNode) return true;
    if (uncheckExplicit) return false;
    return false;
  }

  function resolveSectionElementLive(sectionUid, fallbackTitle, scopeSelector) {
    if (sectionUid) {
      const bySec = document.querySelector(`[data-da-sec-uid="${sectionUid}"]`);
      if (bySec && isVisible(bySec)) return bySec;
    }
    if (scopeSelector && !scopeSelector.includes(">>") && !scopeSelector.includes(":has-text")) {
      try {
        const byScope = document.querySelector(scopeSelector);
        if (byScope && isVisible(byScope)) return byScope;
      } catch (e) {}
    }
    if (fallbackTitle) {
      const wantLow = cleanText(fallbackTitle).toLowerCase();
      const allCards = document.querySelectorAll(
        "esp-grid-container, esp-complex-filter, esp-chart-container, esp-alert-filter, esp-card-component"
      );
      for (const c of Array.from(allCards)) {
        if (!isVisible(c)) continue;
        const t = refineSectionTitle(c, "").toLowerCase();
        if (t === wantLow || wantLow.includes(t) || cleanText(c.innerText).toLowerCase().startsWith(wantLow)) {
          return c;
        }
      }
    }
    return null;
  }

  // ============================================================================
  // 3. 4-ARCHETYPE WORKSPACE ENTITY CLASSIFIER
  // ============================================================================
  const DATE_HEADER_REGEX =
    /^(?:\d{4}[-/]\d{2}[-/]\d{2}|\d{1,2}[-/]\d{1,2}[-/]\d{2,4}|\d{4}\s*W\d{1,2}|W\d{1,2}\s*\d{4}|(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\s+\d{1,2})/i;

  function isTemporalDateHeader(txt) {
    if (!txt) return false;
    const clean = cleanText(txt).replace(/\(wk\)/i, "").trim();
    return DATE_HEADER_REGEX.test(clean);
  }

  function classifyWorkspaceEntityArchetype(secEl) {
    if (!secEl || secEl.nodeType !== 1) return "GENERIC_WORKSPACE_CARD";
    const tag = secEl.tagName.toLowerCase();
    if (tag === "aeap-primary-toolbar") return "SHELL_NAVIGATION_BAR";
    if (tag === "aeap-simple-active-toolbar") return "ACTIVE_PILL_BAR";
    if (tag === "esp-simple-side-filter-panel-v1") return "GLOBAL_FILTER_SIDEBAR";
    if (tag === "esp-complex-filter" || tag === "esp-alert-filter") return "COMPLEX_FILTER_CARD";

    const hasChartCanvas = Boolean(
      tag === "esp-chart-container" ||
      secEl.querySelector("esp-chart-container, .ag-chart, canvas, svg.highcharts-root, [class*='chart-container'] svg")
    );
    const hasAgGrid = Boolean(
      tag === "esp-grid-container" ||
      secEl.querySelector("esp-grid-container, ag-grid-angular, .ag-root-wrapper, [role='grid'], [role='treegrid']")
    );

    if (hasChartCanvas && !hasAgGrid) {
      return "TIME_SERIES_CHART";
    }

    if (hasAgGrid) {
      const allHeaders = [];
      secEl.querySelectorAll(".ag-header-cell, [role='columnheader']").forEach((hEl) => {
        if (!isVisible(hEl)) return;
        if (hEl.closest(".ag-pinned-left-header")) return;
        const t = cleanText(hEl.innerText || hEl.textContent);
        const colId = hEl.getAttribute("col-id") || "";
        if (t) allHeaders.push(t);
        else if (colId) allHeaders.push(colId);
      });

      const dateMatchCount = allHeaders.filter(isTemporalDateHeader).length;
      const hasPurpleUnderlinedHeader = Boolean(
        secEl.querySelector(".ag-header-cell [class*='purple'], .ag-header-cell [style*='underline'], .current-week-header, .lag-week-header")
      );
      const hasRowMetricsDropdown = Boolean(
        secEl.querySelector(".ag-pinned-left-header esp-multiselect-dropdown, div.title esp-multiselect-dropdown")
      );

      if (
        (allHeaders.length >= 2 && dateMatchCount / allHeaders.length >= 0.45) ||
        (dateMatchCount >= 1 && (hasPurpleUnderlinedHeader || hasRowMetricsDropdown)) ||
        (allHeaders.length === 0 && hasRowMetricsDropdown)
      ) {
        return "TIME_SERIES_GRID";
      }
      return "MAIN_STANDARD_GRID";
    }

    if (secEl.querySelectorAll("esp-multiselect-dropdown").length >= 1 && !hasAgGrid && !hasChartCanvas) {
      return "COMPLEX_FILTER_CARD";
    }

    return "GENERIC_WORKSPACE_CARD";
  }

  // ============================================================================
  // 4. AG GRID COLUMN API + DOM SCHEMA & FINGERPRINT EXTRACTOR
  // ============================================================================
  function extractAgGridApiSchema(secEl) {
    const apiCols = [];
    const seenKeys = new Set();

    function addColDef(colId, field, headerName) {
      const key = `${colId || ""}|${field || ""}|${headerName || ""}`.toLowerCase();
      if (!key || key === "||" || seenKeys.has(key)) return;
      seenKeys.add(key);
      apiCols.push({
        col_id: cleanText(colId || ""),
        field: cleanText(field || ""),
        header_name: cleanText(headerName || "")
      });
    }

    const gridCandidates = [
      secEl,
      secEl.querySelector("ag-grid-angular, [ag-grid], .ag-root-wrapper, esp-row-dimentional-grid")
    ].filter(Boolean);

    for (const gNode of gridCandidates) {
      try {
        let gridOptions = gNode.gridOptions || gNode.__agComponent || null;
        if (!gridOptions && window.angular && typeof window.angular.element === "function") {
          const ngEl = window.angular.element(gNode);
          const sc = (ngEl && typeof ngEl.isolateScope === "function" && ngEl.isolateScope()) ||
                     (ngEl && typeof ngEl.scope === "function" && ngEl.scope());
          if (sc) {
            gridOptions = sc.gridOptions || (sc.vm && sc.vm.gridOptions) || (sc.$ctrl && sc.$ctrl.gridOptions);
          }
        }
        if (gridOptions) {
          const colApi = gridOptions.columnApi;
          const api = gridOptions.api;
          if (colApi && typeof colApi.getAllColumns === "function") {
            const allCols = colApi.getAllColumns() || [];
            allCols.forEach((c) => {
              const def = (typeof c.getColDef === "function" ? c.getColDef() : c.colDef) || {};
              const cid = typeof c.getColId === "function" ? c.getColId() : c.colId;
              addColDef(cid || def.colId, def.field, def.headerName);
            });
          } else if (api && typeof api.getColumnDefs === "function") {
            const defs = api.getColumnDefs() || [];
            defs.forEach((def) => {
              addColDef(def.colId, def.field, def.headerName);
            });
          } else if (Array.isArray(gridOptions.columnDefs)) {
            gridOptions.columnDefs.forEach((def) => {
              addColDef(def.colId, def.field, def.headerName);
            });
          }
        }
      } catch (e) {}
    }

    const gridRoot = secEl.querySelector(".ag-root-wrapper, ag-grid-angular, [role='grid'], [role='treegrid']");
    if (gridRoot) {
      gridRoot.querySelectorAll(".ag-header-cell, [role='columnheader']").forEach((hEl) => {
        const cid = hEl.getAttribute("col-id") || "";
        const hTxt = cleanText(hEl.innerText || hEl.textContent);
        if (cid || hTxt) addColDef(cid, cid, hTxt);
      });
      gridRoot.querySelectorAll(".ag-row[row-index='0'] .ag-cell[col-id]").forEach((cEl) => {
        const cid = cEl.getAttribute("col-id") || "";
        if (cid) addColDef(cid, cid, "");
      });
    }

    return apiCols;
  }

  function checkGridEmptyState(secEl, gridRoot, visibleRowCount, paginationTotal) {
    if (!gridRoot) return true;
    const noRowsOverlay = gridRoot.querySelector(".ag-overlay-no-rows-center, .ag-overlay-no-rows-wrapper, .no-data, [class*='no-rows']");
    if (noRowsOverlay && isVisible(noRowsOverlay)) return true;
    const txt = cleanText(gridRoot.innerText || "");
    if (/no\s+rows\s+to\s+show|no\s+data\s+available|no\s+records\s+found|0\s+to\s+0\s+of\s+0/i.test(txt)) {
      return true;
    }
    if (paginationTotal === 0 && visibleRowCount === 0) return true;
    return visibleRowCount === 0;
  }

  function extractSectionNetworkFingerprint(secEl) {
    if (!secEl || !isVisible(secEl)) return null;
    const archetype = classifyWorkspaceEntityArchetype(secEl);

    const pinnedLeftLabels = [];
    const columnHeaders = [];
    const colIds = [];
    const dateHeaders = [];
    const sampleCellValues = [];
    let paginationTotal = null;
    let visibleRowCount = 0;
    let isEmptyGrid = false;
    let agGridApiColumns = [];

    const gridRoot = secEl.querySelector(".ag-root-wrapper, ag-grid-angular, [role='grid'], [role='treegrid']");
    if (gridRoot && isVisible(gridRoot)) {
      agGridApiColumns = extractAgGridApiSchema(secEl);

      const seenHeaders = new Set();
      gridRoot.querySelectorAll(".ag-header-cell, [role='columnheader']").forEach((hEl) => {
        if (!isVisible(hEl)) return;
        const txt = cleanText(hEl.innerText || hEl.textContent);
        const colId = hEl.getAttribute("col-id") || "";
        if (colId && !colIds.includes(colId)) colIds.push(colId);
        const key = txt || colId;
        if (key && !seenHeaders.has(key.toLowerCase())) {
          seenHeaders.add(key.toLowerCase());
          columnHeaders.push(txt || colId);
          if (isTemporalDateHeader(txt) || isTemporalDateHeader(colId)) {
            dateHeaders.push((txt || colId).replace(/\(wk\)/i, "").trim());
          }
        }
      });

      agGridApiColumns.forEach((c) => {
        if (c.col_id && !colIds.includes(c.col_id)) colIds.push(c.col_id);
        if (c.field && !colIds.includes(c.field)) colIds.push(c.field);
        if (c.header_name && !columnHeaders.includes(c.header_name)) columnHeaders.push(c.header_name);
      });

      const rowElements = Array.from(gridRoot.querySelectorAll(".ag-row, [role='row']")).filter(isVisible);
      const rowIndices = new Set();

      rowElements.forEach((rEl) => {
        if (rEl.closest(".ag-header, .ag-header-container")) return;
        const rIdx = rEl.getAttribute("row-index") ?? rEl.getAttribute("row-id");
        if (rIdx !== null) rowIndices.add(rIdx);
        else rowIndices.add(rEl);

        if (rEl.closest(".ag-pinned-left-cols-container")) {
          const txt = cleanText(rEl.innerText || rEl.textContent);
          if (txt && pinnedLeftLabels.length < 30 && !pinnedLeftLabels.includes(txt)) {
            pinnedLeftLabels.push(txt);
          }
        } else {
          rEl.querySelectorAll(".ag-cell").forEach((cEl, cIdx) => {
            const v = cleanText(cEl.innerText || cEl.textContent);
            if (!v || v === "-") return;
            if (cIdx === 0 && pinnedLeftLabels.length < 30 && !pinnedLeftLabels.includes(v)) {
              pinnedLeftLabels.push(v);
            } else if (sampleCellValues.length < 40 && !sampleCellValues.includes(v)) {
              sampleCellValues.push(v);
            }
          });
        }
      });

      visibleRowCount = rowIndices.size;

      const secText = cleanText(secEl.innerText);
      const pagRegexes = [
        /\b\d+\s+to\s+\d+\s+of\s+([\d,]+)/i,
        /showing\s+\d+\s+out\s+of\s+([\d,]+)/i,
        /\b\d+\s+rows?\s+out\s+of\s+([\d,]+)/i,
        /\bof\s+([\d,]+)\s*(?:rows|records|items)\b/i
      ];
      for (const rx of pagRegexes) {
        const m = secText.match(rx);
        if (m && m[1]) {
          const parsed = parseInt(m[1].replace(/,/g, ""), 10);
          if (!isNaN(parsed)) {
            paginationTotal = parsed;
            break;
          }
        }
      }

      isEmptyGrid = checkGridEmptyState(secEl, gridRoot, visibleRowCount, paginationTotal);
    }

    return {
      archetype,
      is_empty_grid: isEmptyGrid,
      visible_row_count: visibleRowCount,
      pagination_total: paginationTotal,
      ag_grid_api_columns: agGridApiColumns.slice(0, 50),
      column_headers: columnHeaders.slice(0, 40),
      col_ids: colIds.slice(0, 45),
      date_headers: dateHeaders.slice(0, 35),
      pinned_left_entity_or_metric_labels: pinnedLeftLabels.slice(0, 30),
      sample_cell_values: sampleCellValues.slice(0, 40)
    };
  }

  function scrollWorkspaceContainerToFraction(fraction) {
    const scrollables = [];
    document.querySelectorAll("esp-grid-container, esp-complex-filter, esp-chart-container, esp-card-component").forEach((card) => {
      let cur = card.parentElement;
      while (cur && cur !== document.body && cur !== document.documentElement) {
        if (cur.scrollHeight > cur.clientHeight + 30 && !scrollables.includes(cur)) {
          scrollables.push(cur);
        }
        cur = cur.parentElement;
      }
    });
    if (document.scrollingElement && document.scrollingElement.scrollHeight > document.scrollingElement.clientHeight + 30) {
      scrollables.push(document.scrollingElement);
    }
    scrollables.forEach((sc) => {
      const maxTop = Math.max(0, sc.scrollHeight - sc.clientHeight);
      sc.scrollTop = Math.round(maxTop * Math.max(0, Math.min(1, fraction)));
    });
    return scrollables.length;
  }

  function scrollGridCenterViewportToFraction(sectionUid, fallbackTitle = "", scopeSelector = "", fraction = 0.0) {
    const secEl = resolveSectionElementLive(sectionUid, fallbackTitle, scopeSelector);
    if (!secEl || !isVisible(secEl)) return false;
    const hScrollers = secEl.querySelectorAll(
      ".ag-body-horizontal-scroll-viewport, .ag-center-cols-viewport, .ag-body-viewport"
    );
    let scrolled = false;
    hScrollers.forEach((sc) => {
      if (sc.scrollWidth > sc.clientWidth + 10) {
        const maxLeft = Math.max(0, sc.scrollWidth - sc.clientWidth);
        sc.scrollLeft = Math.round(maxLeft * Math.max(0, Math.min(1, fraction)));
        scrolled = true;
      }
    });
    return scrolled;
  }

  async function discoverAllWorkspaceEntitiesWithFingerprints() {
    const rawSections = await core.discoverAllSectionsAcrossVerticalScroll();
    for (const s of rawSections) {
      const secEl =
        resolveSectionElementLive(s.section_uid, s.raw_title, s.section_scope_selector) ||
        (s.dom_uid ? document.querySelector(`[data-da-uid="${s.dom_uid}"]`) : null);
      if (secEl) {
        if (s.section_uid && !secEl.hasAttribute("data-da-sec-uid")) {
          secEl.setAttribute("data-da-sec-uid", s.section_uid);
        }
        s.raw_title = refineSectionTitle(secEl, s.raw_title);
        if (!s.title || s.title.startsWith("Section_")) {
          if (s.field_labels && s.field_labels.length > 0 && s.raw_title === "Filter") {
            s.title = `Filter (${s.field_labels.slice(0, 3).join(", ")})`;
          } else {
            s.title = s.raw_title;
          }
        }
        if (s.section_scope_selector) {
          secEl.setAttribute("data-da-scope-selector", s.section_scope_selector);
        }
        secEl.scrollIntoView({ block: "nearest", inline: "nearest" });
        const fp = extractSectionNetworkFingerprint(secEl);
        s.entity_archetype = fp ? fp.archetype : classifyWorkspaceEntityArchetype(secEl);
        s.network_fingerprint = fp;
        if (fp) {
          s.has_ag_grid = s.entity_archetype === "MAIN_STANDARD_GRID" || s.entity_archetype === "TIME_SERIES_GRID";
          s.grid_summary = {
            is_empty_grid: fp.is_empty_grid,
            visible_col_count: fp.column_headers.length,
            sample_headers: fp.column_headers.slice(0, 6),
            col_ids: fp.col_ids.slice(0, 10),
            date_headers: fp.date_headers.slice(0, 8),
            pinned_left_samples: fp.pinned_left_entity_or_metric_labels.slice(0, 8),
            visible_row_count: fp.visible_row_count,
            pagination_total: fp.pagination_total
          };
        }
      } else {
        s.entity_archetype = "GENERIC_WORKSPACE_CARD";
        s.network_fingerprint = null;
      }
    }
    return rawSections;
  }

  // ============================================================================
  // 5. EXACT ROW RADIO/CHECKBOX & HEADER SELECT-ALL INSPECTOR
  // ============================================================================
  function inspectGridDriverTriggerAffordances(sectionUid, fallbackTitle = "", scopeSelector = "") {
    const secEl = resolveSectionElementLive(sectionUid, fallbackTitle, scopeSelector);
    if (!secEl || !isVisible(secEl)) {
      return { found: false, reason: `Section '${fallbackTitle || sectionUid}' not visible in DOM` };
    }

    const scope = secEl.getAttribute("data-da-scope-selector") || scopeSelector || secEl.tagName.toLowerCase();
    const gridRoot = secEl.querySelector(".ag-root-wrapper, ag-grid-angular, [role='grid'], [role='treegrid']");
    if (!gridRoot || !isVisible(gridRoot)) {
      return { found: false, reason: "No visible AG Grid wrapper inside section" };
    }

    let multiSelectSwitch = null;
    let multiSelectIsOn = false;
    secEl.querySelectorAll("div.title, .card-header, .grid-header, .title").forEach((hdr) => {
      if (multiSelectSwitch || !isVisible(hdr)) return;
      if (/multi\s*select/i.test(cleanText(hdr.innerText))) {
        const cbInp = hdr.querySelector("input[type='checkbox']");
        if (cbInp) multiSelectIsOn = Boolean(cbInp.checked);
        const visibleToggle =
          Array.from(hdr.querySelectorAll(".zeb-slider, .switch, label, [class*='switch'], input[type='checkbox']")).find(isVisible) ||
          cbInp;
        if (visibleToggle) multiSelectSwitch = visibleToggle;
      }
    });

    let headerMasterCheckbox = null;
    let headerMasterChecked = false;
    const pinnedHeader = gridRoot.querySelector(".ag-pinned-left-header, .ag-header");
    if (pinnedHeader && isVisible(pinnedHeader)) {
      const hdrCb = Array.from(
        pinnedHeader.querySelectorAll(
          "[class*='custom-checkbox'], .ag-header-select-all, input[type='checkbox'], [role='checkbox']"
        )
      ).find(isVisible);
      if (hdrCb) {
        headerMasterCheckbox = hdrCb;
        const cls = String(hdrCb.className || "").toLowerCase();
        headerMasterChecked = Boolean(
          cls.includes("checked") && !cls.includes("unchecked")
        ) || Boolean(hdrCb.checked) || hdrCb.getAttribute("aria-checked") === "true";
      }
    }

    let cardApplyBtn = null;
    let cardResetBtn = null;
    secEl.querySelectorAll("button").forEach((btn) => {
      if (!isVisible(btn)) return;
      if (btn.closest(".ag-root-wrapper, .paging-container, esp-multiselect-dropdown")) return;
      const bTxt = cleanText(btn.innerText);
      if (/^apply$/i.test(bTxt)) cardApplyBtn = btn;
      if (/^reset$/i.test(bTxt)) cardResetBtn = btn;
    });

    const pinnedRows = Array.from(
      gridRoot.querySelectorAll(".ag-pinned-left-cols-container .ag-row, .ag-pinned-left-cols-container [role='row']")
    ).filter((r) => isVisible(r) && !r.closest(".ag-header"));

    const centerRows = Array.from(
      gridRoot.querySelectorAll(".ag-center-cols-container .ag-row, .ag-body-viewport .ag-row, [role='row']")
    ).filter((r) => isVisible(r) && !r.closest(".ag-header, .ag-pinned-left-cols-container"));

    const candidateRows = pinnedRows.length > 0 ? pinnedRows : centerRows;
    candidateRows.sort((a, b) => {
      const ia = parseInt(a.getAttribute("row-index") ?? "999", 10);
      const ib = parseInt(b.getAttribute("row-index") ?? "999", 10);
      return ia - ib;
    });

    const fp = extractSectionNetworkFingerprint(secEl);
    const visibleRowCount = candidateRows.length || (fp ? fp.visible_row_count : 0);
    const isEmptyGrid = checkGridEmptyState(secEl, gridRoot, visibleRowCount, fp ? fp.pagination_total : null);

    const rowSelectors = [];
    const seenRowIndices = new Set();
    let hasExplicitRadioOrCheckboxInRows = false;

    for (const rEl of candidateRows) {
      const rIdx = rEl.getAttribute("row-index") ?? rEl.getAttribute("row-id") ?? String(seenRowIndices.size);
      if (seenRowIndices.has(rIdx)) continue;
      seenRowIndices.add(rIdx);

      const firstCell = rEl.querySelector(".ag-cell") || rEl;

      const rawInput = Array.from(
        rEl.querySelectorAll("input[type='radio'], input[type='checkbox']")
      ).find((inp) => !inp.closest("esp-multiselect-dropdown, .status-dropdown"));

      const customVisualSelector = Array.from(
        rEl.querySelectorAll(
          "[class*='custom-radio'], [class*='custom-checkbox'], .ag-selection-checkbox, " +
          "[role='radio'], [role='checkbox'], span.radio, span.checkbox, label.radio, label.checkbox"
        )
      ).find((el) => isVisible(el) && !el.closest("esp-multiselect-dropdown, .status-dropdown"));

      let tightLabel = rawInput ? rawInput.closest("label") : null;
      if (tightLabel && !isVisible(tightLabel)) tightLabel = null;

      const entityTextEl =
        Array.from(rEl.querySelectorAll(".ag-cell span, .ag-cell div")).find((n) => {
          if (!isVisible(n)) return false;
          if (n.closest("esp-multiselect-dropdown, .ag-selection-checkbox")) return false;
          const cls = String(n.className || "").toLowerCase();
          if (cls.includes("chevron") || cls.includes("custom-") || cls.includes("zeb-")) return false;
          const t = getDirectText(n);
          return t && t.length >= 2;
        }) || firstCell;

      const hasVisibleSelector = Boolean(
        customVisualSelector ||
        tightLabel ||
        (rawInput && isVisible(rawInput))
      );

      let selType = "ANCHOR_ROW_CELL";
      let primaryClickEl = entityTextEl;

      if (hasVisibleSelector || rawInput) {
        const clsAndType = `${(rawInput && rawInput.type) || ""} ${(customVisualSelector && customVisualSelector.className) || ""}`.toLowerCase();
        selType = clsAndType.includes("radio") ? "RADIO" : "CHECKBOX";
        primaryClickEl = customVisualSelector || tightLabel || (rawInput && isVisible(rawInput) ? rawInput : entityTextEl);
        if (hasVisibleSelector) {
          hasExplicitRadioOrCheckboxInRows = true;
        }
      }

      const targetRect = primaryClickEl.getBoundingClientRect();
      const textRect = entityTextEl.getBoundingClientRect();
      const cellRect = firstCell.getBoundingClientRect();

      const selectorBbox = clampBox(targetRect);
      const anchorBbox = {
        x: Math.round(textRect.left),
        y: Math.round(textRect.top),
        width: Math.max(10, Math.round(textRect.width)),
        height: Math.max(10, Math.round(textRect.height)),
        cx: Math.round(Math.min(textRect.right - 4, textRect.left + Math.min(35, Math.max(8, textRect.width / 2)))),
        cy: Math.round(textRect.top + textRect.height / 2)
      };

      const isSelected = readRowSelectionState(rEl);
      const rowText = cleanText(entityTextEl.innerText || rEl.innerText || rEl.textContent);

      rowSelectors.push({
        row_index: rIdx,
        row_label: rowText.slice(0, 75),
        selector_type: selType,
        has_explicit_selector: hasVisibleSelector,
        has_raw_input_in_dom: Boolean(rawInput),
        is_selected: isSelected,
        uid: ensureDomUid(primaryClickEl),
        raw_input_uid: rawInput ? ensureDomUid(rawInput) : null,
        visual_selector_uid: customVisualSelector ? ensureDomUid(customVisualSelector) : (tightLabel ? ensureDomUid(tightLabel) : null),
        anchor_cell_uid: ensureDomUid(entityTextEl),
        cell_uid: ensureDomUid(firstCell),
        row_uid: ensureDomUid(rEl),
        bbox: selectorBbox,
        anchor_bbox: anchorBbox,
        cell_left_selector_point: {
          cx: Math.round(cellRect.left + 18),
          cy: Math.round(cellRect.top + cellRect.height / 2)
        },
        locators: buildQuickScopedLocator(primaryClickEl, scope, rowText)
      });

      if (rowSelectors.length >= 10) break;
    }

    const currentlySelectedRows = rowSelectors.filter((r) => r.is_selected);
    const allRowsSelected = rowSelectors.length > 0 && currentlySelectedRows.length === rowSelectors.length;

    return {
      found: true,
      section_uid: ensureDomUid(secEl),
      is_empty_grid: isEmptyGrid,
      visible_row_count: visibleRowCount,
      pagination_total: fp ? fp.pagination_total : null,
      has_row_selectors: rowSelectors.length > 0 && !isEmptyGrid,
      has_explicit_radio_or_checkbox: hasExplicitRadioOrCheckboxInRows,
      selector_kind: rowSelectors[0] ? rowSelectors[0].selector_type : "NONE",
      any_row_currently_selected: currentlySelectedRows.length > 0,
      all_rows_currently_selected: allRowsSelected,
      currently_selected_row_labels: currentlySelectedRows.map((r) => r.row_label),
      row_candidates: rowSelectors,
      has_header_master_checkbox: Boolean(headerMasterCheckbox),
      header_master_checkbox_checked: headerMasterChecked,
      header_master_checkbox_uid: headerMasterCheckbox ? ensureDomUid(headerMasterCheckbox) : null,
      header_master_checkbox_bbox: headerMasterCheckbox ? clampBox(headerMasterCheckbox.getBoundingClientRect()) : null,
      has_multi_select_toggle: Boolean(multiSelectSwitch),
      multi_select_is_on: multiSelectIsOn,
      multi_select_toggle_uid: multiSelectSwitch ? ensureDomUid(multiSelectSwitch) : null,
      multi_select_toggle_locators: multiSelectSwitch ? buildQuickScopedLocator(multiSelectSwitch, scope, "Multi Select") : null,
      has_card_apply_button: Boolean(cardApplyBtn),
      card_apply_button: cardApplyBtn
        ? {
            uid: ensureDomUid(cardApplyBtn),
            disabled: isDisabled(cardApplyBtn),
            bbox: clampBox(cardApplyBtn.getBoundingClientRect()),
            locators: buildQuickScopedLocator(cardApplyBtn, scope, "Apply")
          }
        : null,
      card_reset_button: cardResetBtn
        ? {
            uid: ensureDomUid(cardResetBtn),
            disabled: isDisabled(cardResetBtn),
            bbox: clampBox(cardResetBtn.getBoundingClientRect()),
            locators: buildQuickScopedLocator(cardResetBtn, scope, "Reset")
          }
        : null
    };
  }

  // ============================================================================
  // 6. SORTABLE METRIC COLUMN INSPECTOR FOR PROMO-HUNTING ESCALATION (NEW v1.8)
  // ============================================================================
  function readHeaderSortState(hEl) {
    if (!hEl) return "none";
    const ariaSort = (hEl.getAttribute("aria-sort") || "").toLowerCase();
    if (ariaSort === "descending" || ariaSort === "desc") return "desc";
    if (ariaSort === "ascending" || ariaSort === "asc") return "asc";

    const cls = String(hEl.className || "").toLowerCase();
    if (cls.includes("ag-header-cell-sorted-desc")) return "desc";
    if (cls.includes("ag-header-cell-sorted-asc")) return "asc";

    const descIcon = hEl.querySelector(
      ".ag-sort-descending-icon:not(.ag-hidden), [ref='eSortDesc']:not(.ag-hidden), .zeb-arrow-down, .fa-sort-desc, .fa-arrow-down"
    );
    if (descIcon && isVisible(descIcon)) return "desc";

    const ascIcon = hEl.querySelector(
      ".ag-sort-ascending-icon:not(.ag-hidden), [ref='eSortAsc']:not(.ag-hidden), .zeb-arrow-up, .fa-sort-asc, .fa-arrow-up"
    );
    if (ascIcon && isVisible(ascIcon)) return "asc";

    return "none";
  }

  function discoverSortableMetricColumnsInGrid(sectionUid, fallbackTitle = "", scopeSelector = "") {
    const secEl = resolveSectionElementLive(sectionUid, fallbackTitle, scopeSelector);
    if (!secEl || !isVisible(secEl)) return [];
    const scope = secEl.getAttribute("data-da-scope-selector") || scopeSelector || secEl.tagName.toLowerCase();
    const gridRoot = secEl.querySelector(".ag-root-wrapper, ag-grid-angular, [role='grid'], [role='treegrid']");
    if (!gridRoot || !isVisible(gridRoot)) return [];

    const columns = [];
    const seenCols = new Set();

    gridRoot.querySelectorAll(".ag-center-cols-header .ag-header-cell, .ag-header-viewport .ag-header-cell, [role='columnheader']").forEach((hEl) => {
      if (!isVisible(hEl)) return;
      if (hEl.closest(".ag-pinned-left-header")) return;

      const colId = hEl.getAttribute("col-id") || "";
      const labelEl = hEl.querySelector(".ag-header-cell-text, .ag-header-cell-label, span") || hEl;
      const headerText = cleanText(labelEl.innerText || hEl.innerText || "");
      const key = (colId || headerText).toLowerCase();
      if (!key || seenCols.has(key)) return;
      if (/^(?:status|action|actions|select|comment|comments|description)$/i.test(headerText)) return;

      seenCols.add(key);

      // Prefer clicking the `.ag-header-cell-label` or `.ag-header-cell-text` (avoiding the column filter funnel icon!)
      const clickTarget =
        hEl.querySelector(".ag-header-cell-label, .ag-header-cell-text") ||
        labelEl;
      const r = clickTarget.getBoundingClientRect();
      const safeClickBbox = {
        x: Math.round(r.left),
        y: Math.round(r.top),
        width: Math.max(8, Math.round(r.width)),
        height: Math.max(8, Math.round(r.height)),
        // Click slightly left of center to avoid right-aligned column filter funnel icons
        cx: Math.round(r.left + Math.max(10, Math.min(45, r.width * 0.35))),
        cy: Math.round(r.top + r.height / 2)
      };

      columns.push({
        col_id: colId,
        header_text: headerText,
        header_uid: ensureDomUid(hEl),
        click_target_uid: ensureDomUid(clickTarget),
        sort_state: readHeaderSortState(hEl),
        bbox: safeClickBbox,
        locators: buildQuickScopedLocator(clickTarget, scope, headerText)
      });
    });

    return columns;
  }

  function inspectColumnSortState(sectionUid, fallbackTitle = "", scopeSelector = "", colIdOrHeader = "") {
    const cols = discoverSortableMetricColumnsInGrid(sectionUid, fallbackTitle, scopeSelector);
    const targetLow = cleanText(colIdOrHeader).toLowerCase();
    const matched = cols.find(
      (c) => (c.col_id && c.col_id.toLowerCase() === targetLow) || (c.header_text && c.header_text.toLowerCase() === targetLow)
    );
    return matched || { found: false, sort_state: "none" };
  }

  function triggerNativeRowInputClick(rawInputUid, visualUid, rowUid) {
    const targets = [
      rawInputUid ? document.querySelector(`[data-da-uid="${rawInputUid}"]`) : null,
      visualUid ? document.querySelector(`[data-da-uid="${visualUid}"]`) : null,
      rowUid ? document.querySelector(`[data-da-uid="${rowUid}"] input[type='radio'], [data-da-uid="${rowUid}"] input[type='checkbox']`) : null
    ].filter(Boolean);

    let triggered = false;
    for (const el of targets) {
      try {
        el.click();
        el.dispatchEvent(new Event("change", { bubbles: true }));
        el.dispatchEvent(new Event("input", { bubbles: true }));
        if (window.angular && typeof window.angular.element === "function") {
          const ngEl = window.angular.element(el);
          if (ngEl && typeof ngEl.triggerHandler === "function") {
            ngEl.triggerHandler("click");
            ngEl.triggerHandler("change");
          }
        }
        triggered = true;
      } catch (e) {}
    }
    return triggered;
  }

  function findDrillDownMenuOption() {
    const menus = document.querySelectorAll(
      "esp-right-menu-modal, .ag-menu, .dropdown-menu.show, .uib-dropdown-menu, [role='menu'], .context-menu"
    );
    const searchRoots = menus.length > 0 ? Array.from(menus) : [document.body];
    for (const root of searchRoots) {
      for (const el of Array.from(root.querySelectorAll("li, a, button, span, div, [role='menuitem']"))) {
        if (!isVisible(el) || isDisabled(el)) continue;
        const txt = getDirectText(el) || cleanText(el.innerText);
        if (/^drill[\s-]*down$/i.test(txt)) {
          return {
            found: true,
            uid: ensureDomUid(el),
            label: txt,
            bbox: clampBox(el.getBoundingClientRect()),
            locators: buildQuickScopedLocator(el, "body", txt)
          };
        }
      }
    }
    return { found: false };
  }

  // ============================================================================
  // 7. STRICT PROMO-ONLY FLAG TARGETING IN TIME-SERIES GRIDS (FIXED v1.8)
  // ============================================================================
  function findClickableTimeSeriesCellFlags(sectionUid, fallbackTitle = "", scopeSelector = "") {
    const secEl = resolveSectionElementLive(sectionUid, fallbackTitle, scopeSelector);
    if (!secEl || !isVisible(secEl)) return [];
    const scope = secEl.getAttribute("data-da-scope-selector") || scopeSelector || secEl.tagName.toLowerCase();

    const colIdToHeader = {};
    secEl.querySelectorAll(".ag-header-cell, [role='columnheader']").forEach((hEl) => {
      const cid = hEl.getAttribute("col-id");
      if (cid) colIdToHeader[cid] = cleanText(hEl.innerText || hEl.textContent);
    });

    const pinnedLeftRowRecords = [];
    const rowIdxToMetric = {};
    secEl.querySelectorAll(".ag-pinned-left-cols-container .ag-row, .ag-pinned-left-cols-container [role='row']").forEach((rEl) => {
      if (!isVisible(rEl)) return;
      const rIdx = rEl.getAttribute("row-index");
      const mTxt = cleanText(rEl.innerText || rEl.textContent);
      const rRect = rEl.getBoundingClientRect();
      if (rIdx !== null && mTxt) rowIdxToMetric[rIdx] = mTxt;
      if (mTxt) {
        pinnedLeftRowRecords.push({
          row_index: rIdx,
          metric_name: mTxt,
          top: rRect.top,
          cy: rRect.top + rRect.height / 2
        });
      }
    });

    function resolveMetricNameForRow(rowEl, cellRect) {
      if (rowEl) {
        const rIdx = rowEl.getAttribute("row-index");
        if (rIdx !== null && rowIdxToMetric[rIdx]) return rowIdxToMetric[rIdx];
      }
      const cellCy = cellRect.top + cellRect.height / 2;
      let bestMatch = null;
      let bestDist = 999;
      for (const pr of pinnedLeftRowRecords) {
        const dist = Math.abs(pr.cy - cellCy);
        if (dist < 16 && dist < bestDist) {
          bestDist = dist;
          bestMatch = pr.metric_name;
        }
      }
      return bestMatch || "";
    }

    const flags = [];
    secEl
      .querySelectorAll(
        ".ag-center-cols-container .ag-cell img, .ag-center-cols-container .ag-cell [class*='promo']"
      )
      .forEach((imgEl) => {
        if (!isVisible(imgEl)) return;
        const cellEl = imgEl.closest(".ag-cell") || imgEl;
        const rowEl = cellEl.closest(".ag-row, [role='row']");
        const cellRect = cellEl.getBoundingClientRect();
        const colId = cellEl.getAttribute("col-id") || "";
        const rowIdx = rowEl ? rowEl.getAttribute("row-index") : "";
        const metricName = resolveMetricNameForRow(rowEl, cellRect);
        const dateHeader = colIdToHeader[colId] || colId;

        const src = (imgEl.getAttribute("src") || "").toLowerCase();
        const altTitleCls = `${imgEl.getAttribute("alt") || ""} ${imgEl.getAttribute("title") || ""} ${imgEl.className || ""}`.toLowerCase();
        const metricLow = metricName.toLowerCase();

        // STRICT GUARD 1: Reject any non-promo row or icon (Planner Flag, Explainability, Instock, Imputed, Override, Lock)
        if (
          /instock|in[\s-]*stock|imputed|planner|explain|forecast|override|demand|bias|wape|mape|lock|comment/i.test(metricLow) ||
          /instock|check|tick|green|imputed|balloon|planner|explain|info|lock/i.test(src) ||
          /instock|check|tick|imputed|balloon|planner|explain/i.test(altTitleCls)
        ) {
          return;
        }

        // STRICT GUARD 2: The row's metric label MUST explicitly be a Promo / Promotion row!
        const isExplicitPromoRow = /\bpromo(?:s|tion|tions)?\b/i.test(metricLow);
        if (!isExplicitPromoRow) {
          return;
        }

        const isLyPromoRow = /\bly\b/i.test(metricLow);
        const priorityScore = isLyPromoRow ? 75 : 100;

        flags.push({
          uid: ensureDomUid(imgEl),
          cell_uid: ensureDomUid(cellEl),
          metric_row_label: metricName,
          date_column_header: dateHeader,
          col_id: colId,
          row_index: rowIdx,
          img_src: src,
          priority_score: priorityScore,
          is_likely_interactive_trigger: true,
          bbox: clampBox(imgEl.getBoundingClientRect()),
          locators: buildQuickScopedLocator(imgEl, scope, `${metricName} ${dateHeader}`)
        });
      });

    flags.sort((a, b) => b.priority_score - a.priority_score);
    return flags.slice(0, 15);
  }

  function scrollSectionIntoWorkspaceView(sectionUid, fallbackTitle = "", scopeSelector = "") {
    const secEl = resolveSectionElementLive(sectionUid, fallbackTitle, scopeSelector);
    if (!secEl) return false;
    try {
      secEl.scrollIntoView({ block: "center", inline: "nearest" });
      return true;
    } catch (e) {}
    return false;
  }

  const workspaceExt = {
    __workspace_ext_version: "1.8.0-strict-promo-and-metric-sort-hunter",
    discoverWorkspaceTabs: discoverWorkspaceTabsPrecise,
    discoverWorkspaceTabsPrecise,
    getActiveWorkspaceTabName: getActiveWorkspaceTabNamePrecise,
    getActiveWorkspaceTabNamePrecise,
    inspectWorkspaceCardCollapseState,
    verifyCardExpandedLive,
    triggerNativeCardExpand,
    findCollapsedCardsAndMountTriggers,
    scrollWorkspaceContainerToFraction,
    scrollGridCenterViewportToFraction,
    classifyWorkspaceEntityArchetype,
    extractAgGridApiSchema,
    extractSectionNetworkFingerprint,
    discoverAllWorkspaceEntitiesWithFingerprints,
    inspectGridDriverTriggerAffordances,
    discoverSortableMetricColumnsInGrid,
    inspectColumnSortState,
    triggerNativeRowInputClick,
    findDrillDownMenuOption,
    findClickableTimeSeriesCellFlags,
    scrollSectionIntoWorkspaceView
  };

  Object.assign(window.__DARulesEngine, workspaceExt);
  window.__DAWorkspaceEngine = workspaceExt;
})();