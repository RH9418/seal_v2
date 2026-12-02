/**
 * SEAL v2 — harvester/layer3_dom_engine.js (v3.1 — Runtime-Adaptive Structural & Behavioral Sensor)
 * ====================================================================================================
 * Zero brittle _ngcontent or dynamic ID hardcoding. Queries live structural roles, data-ref contracts,
 * semantic icon classes (e.g. zeb-adjustments, zeb-download-underline, zeb-nav-to-first), and live
 * AG Grid virtual list / filter form state transitions.
 * ====================================================================================================
 */
(() => {
  if (!window.__DARulesEngine) {
    window.__DARulesEngine = {};
  }
  const core = window.__DARulesEngine;

  const ensureDomUid =
    typeof core.ensureDomUid === "function"
      ? core.ensureDomUid
      : function (el) {
          if (!el || el.nodeType !== 1) return "";
          let uid = el.getAttribute("data-da-uid");
          if (!uid) {
            uid = "da-uid-" + Math.random().toString(36).slice(2, 9);
            el.setAttribute("data-da-uid", uid);
          }
          return uid;
        };

  const isVisible =
    typeof core.isVisible === "function"
      ? core.isVisible
      : function (el) {
          if (!el || el.nodeType !== 1) return false;
          const st = window.getComputedStyle(el);
          if (st.display === "none" || st.visibility === "hidden" || parseFloat(st.opacity || "1") === 0) {
            return false;
          }
          const r = el.getBoundingClientRect();
          return r.width > 1 && r.height > 1;
        };

  core.ensureDomUid = ensureDomUid;
  core.isVisible = isVisible;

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
    const parentLi = el.closest("li, button, [role='button'], [role='menuitem']");
    const parentCls = parentLi ? String(parentLi.className || "").toLowerCase() : "";
    return Boolean(
      el.disabled ||
      el.hasAttribute("disabled") ||
      el.getAttribute("aria-disabled") === "true" ||
      cls.includes("disabled") ||
      cls.includes("ag-disabled") ||
      parentCls.includes("disabled")
    );
  }

  function clampBox(r) {
    const vw = Math.max(300, window.innerWidth || 1440);
    const vh = Math.max(300, window.innerHeight || 900);
    const x = Math.max(2, Math.min(vw - 8, Math.round(r.left ?? r.x ?? 0)));
    const y = Math.max(2, Math.min(vh - 8, Math.round(r.top ?? r.y ?? 0)));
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

  function buildScopedLocator(el, scopeSelector, label) {
    if (!el || el.nodeType !== 1) return "";
    const scope = scopeSelector || "body";
    const tag = el.tagName.toLowerCase();
    for (const a of ["col-id", "data-ref", "data-testid", "aria-label", "uib-tooltip", "title", "placeholder", "name"]) {
      const v = el.getAttribute(a);
      if (v && v.length <= 70 && !v.includes('"')) {
        return scope !== "body" ? `${scope} ${tag}[${a}="${escapeQuotes(v)}"]` : `${tag}[${a}="${escapeQuotes(v)}"]`;
      }
    }
    const clsList = Array.from(el.classList || []).filter(
      (c) =>
        c.startsWith("zeb-") ||
        c.startsWith("fa-") ||
        c.includes("chevron") ||
        c.includes("fullscreen") ||
        c.includes("export") ||
        c.includes("adjustments") ||
        c.includes("pagination-")
    );
    if (clsList.length > 0) {
      return `${scope} ${tag}.${clsList.slice(0, 2).join(".")}`;
    }
    const cleanLbl = cleanText(label || el.innerText || "").slice(0, 50);
    if (cleanLbl && !cleanLbl.includes("\n")) {
      return `${scope} ${tag}:has-text("${escapeQuotes(cleanLbl)}")`;
    }
    return `${scope} ${tag}`;
  }

  function resolveEntityElement(sectionUid, title, scopeSelector) {
    if (window.__DAWorkspaceEngine && typeof window.__DAWorkspaceEngine.scrollSectionIntoWorkspaceView === "function") {
      window.__DAWorkspaceEngine.scrollSectionIntoWorkspaceView(sectionUid, title, scopeSelector);
    }
    if (sectionUid) {
      const byUid = document.querySelector(`[data-da-sec-uid="${sectionUid}"]`);
      if (byUid && isVisible(byUid)) return byUid;
    }
    if (scopeSelector && !scopeSelector.includes(">>") && !scopeSelector.includes(":has-text")) {
      try {
        const byScope = document.querySelector(scopeSelector);
        if (byScope && isVisible(byScope)) return byScope;
      } catch (e) {}
    }
    const wantLow = cleanText(title).toLowerCase();
    for (const c of Array.from(document.querySelectorAll("esp-grid-container, esp-chart-container, esp-card-component"))) {
      if (!isVisible(c)) continue;
      const t = cleanText((c.innerText || "").split("\n")[0]).toLowerCase();
      if (t === wantLow || t.includes(wantLow) || wantLow.includes(t)) return c;
    }
    return null;
  }

  /**
   * Determines whether a grid is an actual Time-Series Grid (columns are dates/weeks
   * or pinned-left header is "Measures") so non-time-series grids like `Alerts Summary`
   * never misclassify inline status dropdowns as #15 Parent/Child Measures.
   */
  function isTimeSeriesGridElement(secEl) {
    if (!secEl) return false;
    const gridRoot = secEl.querySelector(".ag-root-wrapper, [role='grid'], [role='treegrid']");
    if (!gridRoot) return false;
    let dateColCount = 0;
    let hasMeasuresHeader = false;
    gridRoot.querySelectorAll(".ag-header-cell, [role='columnheader']").forEach((hEl) => {
      if (!isVisible(hEl)) return;
      const t = cleanText(hEl.innerText);
      if (/^measures?$/i.test(t)) hasMeasuresHeader = true;
      if (/^\d{1,2}[/-]\d{1,2}[/-]\d{2,4}$|^\d{4}[/-]\d{2}[/-]\d{2}$|\b(?:wk|week)\s*\d+/i.test(t)) {
        dateColCount++;
      }
    });
    return hasMeasuresHeader || dateColCount >= 2;
  }

  // ============================================================================
  // 1. SHELL, TOOLBAR & PAGINATION INVENTORY + UNCLAIMED FRONTIER SCANNER
  // ============================================================================
  function inspectEntityShellAndToolbarFeatures(sectionUid, title, scopeSelector) {
    const secEl = resolveEntityElement(sectionUid, title, scopeSelector);
    if (!secEl || !isVisible(secEl)) return { found: false };

    const scope = secEl.getAttribute("data-da-scope-selector") || scopeSelector || secEl.tagName.toLowerCase();
    const titleBar = secEl.querySelector("div.title, .card-title, .card-header, .grid-header") || secEl;
    const claimedNodes = new Set();

    function markClaimed(el) {
      if (!el) return;
      claimedNodes.add(el);
      el.querySelectorAll("*").forEach((ch) => claimedNodes.add(ch));
    }

    // #1 Expand / Collapse Card Chevron (in title bar, outside dropdowns & grid body)
    const chevronEl = Array.from(
      titleBar.querySelectorAll("span.chevron, [class*='chevron'], .zeb-add, .zeb-minus")
    ).find((ch) => isVisible(ch) && !ch.closest("esp-multiselect-dropdown, button, .ag-root-wrapper, .pagination-pager"));
    markClaimed(chevronEl);

    // #14 "Show All / Hide All <Entity>" button/link
    const showHideAllEl = Array.from(
      secEl.querySelectorAll("a, button, span.pointer, div.pointer, label")
    ).find((el) => {
      if (!isVisible(el) || el.closest(".ag-root-wrapper")) return false;
      const t = getDirectText(el) || cleanText(el.innerText);
      return /^(?:show|hide)\s+all\b/i.test(t);
    });
    markClaimed(showHideAllEl);

    // #2 Blue `Columns` Button (Grids)
    const columnsBtnEl = Array.from(
      secEl.querySelectorAll("button, span.btn, div.btn, esp-grid-icons-component button, .ag-side-button-button")
    ).find((b) => isVisible(b) && /^columns$/i.test(cleanText(b.innerText)));
    markClaimed(columnsBtnEl);

    // Top-right utility icons (#4 Export, #3 Preferences, #11 Fullscreen)
    // IMPORTANT: Detect these BEFORE #16 Measure Selector so Preferences (`zeb-adjustments` inside an esp-multiselect-dropdown)
    // is never mistaken for a Measure Selector dropdown!
    let exportIconEl = null;
    let preferencesIconEl = null;
    let fullscreenIconEl = null;

    const iconCandidates = secEl.querySelectorAll(
      "esp-grid-icons-component div, esp-grid-icons-component span, esp-grid-icons-component button, esp-grid-icons-component i, " +
      "div.title div, div.title span, div.title button, div.title i, .float-right div, .float-right span, .float-right button, " +
      "[class*='zeb-adjustments'], [class*='zeb-download'], [class*='zeb-fullscreen'], [class*='zeb-expand'], [uib-tooltip], [title]"
    );
    iconCandidates.forEach((ic) => {
      if (!isVisible(ic) || claimedNodes.has(ic)) return;
      if (ic.closest(".ag-root-wrapper, .paging-container, .pagination-pager")) return;
      const meta = `${ic.className || ""} ${ic.getAttribute("title") || ""} ${ic.getAttribute("uib-tooltip") || ""} ${ic.getAttribute("aria-label") || ""} ${ic.getAttribute("ng-click") || ""}`.toLowerCase();

      if (!preferencesIconEl && /adjustments|zeb-adjustments|pref|setting|slider|zeb-settings|zeb-sliders|equalizer|configure/.test(meta)) {
        preferencesIconEl = ic;
        markClaimed(ic);
        const parentDd = ic.closest("esp-multiselect-dropdown");
        if (parentDd) markClaimed(parentDd);
      } else if (!exportIconEl && /export|download|zeb-download|fa-download|csv|excel/.test(meta)) {
        exportIconEl = ic;
        markClaimed(ic);
      } else if (!fullscreenIconEl && /fullscreen|maximize|zeb-fullscreen|zeb-expand|fa-expand|arrows-alt/.test(meta)) {
        fullscreenIconEl = ic;
        markClaimed(ic);
      }
    });

    // #16 Separate Measure / Series Selection Dropdown (Time-Series Grids & Charts)
    // Must NOT be a Preferences icon wrapper (`zeb-adjustments`), nor pagination (`View 10 row(s)`), nor inside `.ag-row`
    const measureDropdownRoot = Array.from(
      secEl.querySelectorAll("div.title esp-multiselect-dropdown, .card-header esp-multiselect-dropdown, .ag-pinned-left-header esp-multiselect-dropdown, esp-multiselect-dropdown")
    ).find((dd) => {
      if (!isVisible(dd) || dd.closest(".paging-container, .ag-root-wrapper")) return false;
      const txt = cleanText(dd.innerText || "");
      if (/view\s+\d+\s+row/i.test(txt)) return false;
      return true;
    });
    const measureDropdownToggle = measureDropdownRoot
      ? measureDropdownRoot.querySelector(".dropdown-label, .active-opt-label, .dropdown-toggle, [uib-dropdown-toggle], button") || measureDropdownRoot
      : null;
    markClaimed(measureDropdownRoot);

    // #10 Multi-Select Toggle Switch
    let multiSelectToggleEl = null;
    let multiSelectChecked = false;
    secEl.querySelectorAll("div.title, .card-header, .grid-header").forEach((hdr) => {
      if (multiSelectToggleEl || !isVisible(hdr)) return;
      if (/multi\s*select/i.test(cleanText(hdr.innerText))) {
        const inp = hdr.querySelector("input[type='checkbox']");
        if (inp) multiSelectChecked = Boolean(inp.checked);
        multiSelectToggleEl =
          Array.from(hdr.querySelectorAll(".zeb-slider, .switch, label, input[type='checkbox']")).find(isVisible) || inp;
        markClaimed(multiSelectToggleEl);
      }
    });

    // #13 Card-level Apply & Reset Buttons
    let cardApplyBtn = null;
    let cardResetBtn = null;
    secEl.querySelectorAll("button").forEach((btn) => {
      if (!isVisible(btn) || btn.closest(".ag-root-wrapper, .paging-container, .pagination-pager, esp-multiselect-dropdown")) return;
      const t = cleanText(btn.innerText);
      if (/^apply$/i.test(t)) {
        cardApplyBtn = btn;
        markClaimed(btn);
      } else if (/^reset$/i.test(t)) {
        cardResetBtn = btn;
        markClaimed(btn);
      }
    });

    // #5 & #6 Pagination & Rows Per Page (`View 10 row(s)`)
    const pagingInfo = inspectPaginationAndRowsPerPageLive(secEl, scope);

    // #9.2 Breadcrumb Trail
    const breadcrumbs = [];
    secEl.querySelectorAll("ul.breadcrumbs li, .breadcrumbs span, .breadcrumb-item, [class*='breadcrumb'] a, [class*='breadcrumb'] span").forEach((bEl) => {
      if (!isVisible(bEl)) return;
      markClaimed(bEl);
      const t = cleanText(bEl.innerText);
      if (t && t !== "/" && t !== ">" && !breadcrumbs.includes(t)) {
        breadcrumbs.push(t);
      }
    });

    // #20 UNCLAIMED INTERACTIVE FRONTIER SCANNER
    const unclaimedControls = [];
    const seenUnclaimed = new Set();
    secEl.querySelectorAll("button, a, input:not([type='hidden']), select, [ng-click], span.pointer, div.pointer, i.pointer, [uib-tooltip], [title]").forEach((el) => {
      if (!isVisible(el) || isDisabled(el) || claimedNodes.has(el)) return;
      if (el.closest(".ag-root-wrapper, .paging-container, .pagination-pager, esp-multiselect-dropdown, ul.breadcrumbs, .breadcrumbs")) return;
      let ancestorClaimed = false;
      let cur = el.parentElement;
      while (cur && cur !== secEl) {
        if (claimedNodes.has(cur)) {
          ancestorClaimed = true;
          break;
        }
        cur = cur.parentElement;
      }
      if (ancestorClaimed) return;

      const lbl = cleanText(
        getDirectText(el) ||
        el.getAttribute("uib-tooltip") ||
        el.getAttribute("title") ||
        el.getAttribute("aria-label") ||
        el.getAttribute("placeholder") ||
        ""
      );
      if (!lbl || lbl.length < 2 || lbl.length > 55) return;
      if (lbl.toLowerCase() === cleanText(title).toLowerCase()) return;
      if (/^(?:columns|apply|reset|multi\s*select|page\s*size|save\s*preference|reset\s*preference)$/i.test(lbl)) return;
      if (/^view\s+\d+\s+row/i.test(lbl)) return;

      const key = `${el.tagName.toLowerCase()}::${lbl.toLowerCase()}`;
      if (seenUnclaimed.has(key)) return;
      seenUnclaimed.add(key);

      unclaimedControls.push({
        uid: ensureDomUid(el),
        tag: el.tagName.toLowerCase(),
        label: lbl,
        bbox: clampBox(el.getBoundingClientRect()),
        locator: buildScopedLocator(el, scope, lbl)
      });
    });

    return {
      found: true,
      section_uid: ensureDomUid(secEl),
      scope_selector: scope,
      is_time_series_grid: isTimeSeriesGridElement(secEl),
      card_bbox: clampBox(secEl.getBoundingClientRect()),
      f01_expand_collapse_chevron: chevronEl
        ? {
            present: true,
            uid: ensureDomUid(chevronEl),
            bbox: clampBox(chevronEl.getBoundingClientRect()),
            locator: buildScopedLocator(chevronEl, scope, "Chevron")
          }
        : { present: false },
      f14_show_hide_all_button: showHideAllEl
        ? {
            present: true,
            uid: ensureDomUid(showHideAllEl),
            label: cleanText(showHideAllEl.innerText),
            bbox: clampBox(showHideAllEl.getBoundingClientRect()),
            locator: buildScopedLocator(showHideAllEl, scope, cleanText(showHideAllEl.innerText))
          }
        : { present: false },
      f02_columns_button: columnsBtnEl
        ? {
            present: true,
            uid: ensureDomUid(columnsBtnEl),
            label: cleanText(columnsBtnEl.innerText),
            bbox: clampBox(columnsBtnEl.getBoundingClientRect()),
            locator: buildScopedLocator(columnsBtnEl, scope, "Columns")
          }
        : { present: false },
      f16_measure_selector_dropdown: measureDropdownToggle
        ? {
            present: true,
            uid: ensureDomUid(measureDropdownToggle),
            root_uid: ensureDomUid(measureDropdownRoot),
            current_text: cleanText(measureDropdownToggle.innerText || measureDropdownRoot.innerText),
            bbox: clampBox(measureDropdownToggle.getBoundingClientRect()),
            locator: buildScopedLocator(measureDropdownToggle, scope, cleanText(measureDropdownToggle.innerText))
          }
        : { present: false },
      f03_preferences_icon: preferencesIconEl
        ? {
            present: true,
            uid: ensureDomUid(preferencesIconEl),
            bbox: clampBox(preferencesIconEl.getBoundingClientRect()),
            locator: buildScopedLocator(preferencesIconEl, scope, "Preferences")
          }
        : { present: false },
      f04_export_icon: exportIconEl
        ? {
            present: true,
            uid: ensureDomUid(exportIconEl),
            bbox: clampBox(exportIconEl.getBoundingClientRect()),
            locator: buildScopedLocator(exportIconEl, scope, "Export")
          }
        : { present: false },
      f11_fullscreen_icon: fullscreenIconEl
        ? {
            present: true,
            uid: ensureDomUid(fullscreenIconEl),
            bbox: clampBox(fullscreenIconEl.getBoundingClientRect()),
            locator: buildScopedLocator(fullscreenIconEl, scope, "Fullscreen")
          }
        : { present: false },
      f10_multi_select_toggle: multiSelectToggleEl
        ? {
            present: true,
            uid: ensureDomUid(multiSelectToggleEl),
            is_checked: multiSelectChecked,
            bbox: clampBox(multiSelectToggleEl.getBoundingClientRect()),
            locator: buildScopedLocator(multiSelectToggleEl, scope, "Multi Select")
          }
        : { present: false },
      f13_card_apply_reset: {
        has_apply: Boolean(cardApplyBtn),
        apply_uid: cardApplyBtn ? ensureDomUid(cardApplyBtn) : null,
        apply_disabled: cardApplyBtn ? isDisabled(cardApplyBtn) : null,
        apply_bbox: cardApplyBtn ? clampBox(cardApplyBtn.getBoundingClientRect()) : null,
        apply_locator: cardApplyBtn ? buildScopedLocator(cardApplyBtn, scope, "Apply") : "",
        has_reset: Boolean(cardResetBtn),
        reset_uid: cardResetBtn ? ensureDomUid(cardResetBtn) : null,
        reset_disabled: cardResetBtn ? isDisabled(cardResetBtn) : null,
        reset_bbox: cardResetBtn ? clampBox(cardResetBtn.getBoundingClientRect()) : null,
        reset_locator: cardResetBtn ? buildScopedLocator(cardResetBtn, scope, "Reset") : ""
      },
      f05_f06_pagination_and_page_size: pagingInfo,
      breadcrumbs_trail: breadcrumbs,
      unclaimed_frontier_controls: unclaimedControls.slice(0, 12)
    };
  }

  // ============================================================================
  // 2. PAGINATION (`pagination-pager`) & ROWS PER PAGE (`View 10 row(s)`)
  // ============================================================================
  function inspectPaginationAndRowsPerPageLive(secEl, scope) {
    const pagingRoot =
      secEl.querySelector(".pagination-pager, .paging-container, .ag-paging-panel, [class*='pagination'], .grid-footer") || secEl;

    const fullText = cleanText(secEl.innerText || "");
    const summaryMatch = fullText.match(
      /(?:\b\d+\s+to\s+\d+\s+of\s+[\d,]+|showing\s+\d+\s+out\s+of\s+[\d,]+|\b\d+\s+rows?\s+out\s+of\s+[\d,]+)/i
    );

    let pageSizeCtrl = null;
    let pageSizeCurrent = "";
    let pageSizeKind = "NONE";

    const nativeSelect = Array.from(secEl.querySelectorAll("select")).find(
      (s) => isVisible(s) && !s.closest(".ag-root-wrapper")
    );
    if (nativeSelect) {
      pageSizeCtrl = nativeSelect;
      pageSizeKind = "NATIVE_SELECT";
      pageSizeCurrent = nativeSelect.value || cleanText(nativeSelect.options?.[nativeSelect.selectedIndex]?.text || "");
    } else {
      // Detect "View 10 row(s)" or numeric page-size dropdowns anywhere in the card footer / header
      const customDd = Array.from(
        secEl.querySelectorAll(
          ".active-opt-label, esp-multiselect-dropdown, .page-size-dropdown, .dropdown-toggle, button"
        )
      ).find((el) => {
        if (!isVisible(el) || el.closest(".ag-root-wrapper")) return false;
        const t = cleanText(el.innerText);
        return /\bview\s+\d+\s+rows?(?:\(s\))?/i.test(t) || /^(?:10|15|20|25|50|100)\s*(?:rows?|per\s*page)?$/i.test(t);
      });
      if (customDd) {
        const ddWrapper = customDd.closest("esp-multiselect-dropdown, .dropdown") || customDd;
        pageSizeCtrl = ddWrapper.querySelector(".active-opt-label, .dropdown-label, .dropdown-toggle, button") || customDd;
        pageSizeKind = "CUSTOM_DROPDOWN";
        pageSizeCurrent = cleanText(pageSizeCtrl.innerText);
      }
    }

    let firstBtn = null;
    let prevBtn = null;
    let nextBtn = null;
    let lastBtn = null;
    let ellipsisTrigger = null;
    let directPageInput = null;
    const numberedPageBtns = [];

    secEl.querySelectorAll("input[type='text'], input[type='number']").forEach((inp) => {
      if (!isVisible(inp) || inp.closest(".ag-root-wrapper, esp-multiselect-dropdown")) return;
      directPageInput = inp;
    });

    // Scan pagination items including `li.pagination-first`, `li.pagination-previous`, `li.ellipsis`, `li.pagination-next`, `li.pagination-last`
    const pagerItems = secEl.querySelectorAll(
      ".pagination-pager li, .pagination-pager a, .pagination-pager span, .paging-container button, .paging-container li, .paging-container a, .ag-paging-panel button"
    );

    pagerItems.forEach((el) => {
      if (!isVisible(el) || el.closest(".ag-root-wrapper, esp-multiselect-dropdown")) return;
      if (el === pageSizeCtrl) return;

      const li = el.closest("li") || el;
      const t = cleanText(el.innerText);
      const childIconsCls = Array.from(li.querySelectorAll("span, i"))
        .map((n) => n.className || "")
        .join(" ");
      const combinedMeta = `${li.className || ""} ${el.className || ""} ${childIconsCls} ${el.getAttribute("aria-label") || ""} ${el.getAttribute("title") || ""}`.toLowerCase();

      if (
        !ellipsisTrigger &&
        (t === "..." || t === "…" || combinedMeta.includes("ellipsis") || el.getAttribute("triggers") === "click")
      ) {
        const clickNode = li.querySelector("a, span") || el;
        ellipsisTrigger = clickNode;
      } else if (!firstBtn && (/pagination-first|zeb-nav-to-first|first/.test(combinedMeta) || t === "|<" || t === "<<")) {
        firstBtn = li;
      } else if (!lastBtn && (/pagination-last|zeb-nav-to-last|last/.test(combinedMeta) || t === ">|" || t === ">>")) {
        lastBtn = li;
      } else if (!prevBtn && (/pagination-previous|zeb-chevron-left|prev|previous/.test(combinedMeta) || t === "<")) {
        prevBtn = li;
      } else if (!nextBtn && (/pagination-next|zeb-chevron-right|next/.test(combinedMeta) || t === ">")) {
        nextBtn = li;
      } else if (/^\d+$/.test(t) && parseInt(t, 10) <= 9999) {
        const pNum = parseInt(t, 10);
        if (!numberedPageBtns.some((b) => b.page_num === pNum)) {
          const clickTarget = li.querySelector("a, span") || el;
          numberedPageBtns.push({
            page_num: pNum,
            is_current: combinedMeta.includes("current") || combinedMeta.includes("hightlighted") || combinedMeta.includes("highlighted"),
            uid: ensureDomUid(clickTarget),
            disabled: isDisabled(li),
            bbox: clampBox(clickTarget.getBoundingClientRect())
          });
        }
      }
    });

    const hasPagination = Boolean(
      summaryMatch || firstBtn || prevBtn || nextBtn || lastBtn || ellipsisTrigger || directPageInput || numberedPageBtns.length > 0
    );

    return {
      has_pagination: hasPagination,
      summary_text: summaryMatch
        ? summaryMatch[0]
        : numberedPageBtns.length > 0
        ? `Pages: ${numberedPageBtns.map((b) => b.page_num).join(", ")}${ellipsisTrigger ? " ... " : ""}`
        : "",
      has_page_size_selector: Boolean(pageSizeCtrl),
      page_size_kind: pageSizeKind,
      page_size_uid: pageSizeCtrl ? ensureDomUid(pageSizeCtrl) : null,
      page_size_current: pageSizeCurrent,
      page_size_bbox: pageSizeCtrl ? clampBox(pageSizeCtrl.getBoundingClientRect()) : null,
      page_size_locator: pageSizeCtrl ? buildScopedLocator(pageSizeCtrl, scope, pageSizeCurrent) : "",
      specific_page_navigation_mode: directPageInput
        ? "DIRECT_PAGE_INPUT_BOX"
        : ellipsisTrigger
        ? "ELLIPSIS_TOOLTIP_INPUT_BOX"
        : numberedPageBtns.length > 0
        ? "NUMBERED_PAGE_BUTTONS"
        : "NONE",
      direct_page_input_uid: directPageInput ? ensureDomUid(directPageInput) : null,
      direct_page_input_value: directPageInput ? directPageInput.value : null,
      direct_page_input_locator: directPageInput ? buildScopedLocator(directPageInput, scope, "Page") : "",
      ellipsis_trigger_uid: ellipsisTrigger ? ensureDomUid(ellipsisTrigger) : null,
      ellipsis_trigger_bbox: ellipsisTrigger ? clampBox(ellipsisTrigger.getBoundingClientRect()) : null,
      ellipsis_trigger_locator: ellipsisTrigger ? buildScopedLocator(ellipsisTrigger, scope, "...") : "",
      numbered_page_buttons: numberedPageBtns.slice(0, 10),
      first_btn: firstBtn
        ? { uid: ensureDomUid(firstBtn), disabled: isDisabled(firstBtn), bbox: clampBox(firstBtn.getBoundingClientRect()) }
        : null,
      prev_btn: prevBtn
        ? { uid: ensureDomUid(prevBtn), disabled: isDisabled(prevBtn), bbox: clampBox(prevBtn.getBoundingClientRect()) }
        : null,
      next_btn: nextBtn
        ? { uid: ensureDomUid(nextBtn), disabled: isDisabled(nextBtn), bbox: clampBox(nextBtn.getBoundingClientRect()) }
        : null,
      last_btn: lastBtn
        ? { uid: ensureDomUid(lastBtn), disabled: isDisabled(lastBtn), bbox: clampBox(lastBtn.getBoundingClientRect()) }
        : null
    };
  }

  function inspectEllipsisPageInputPopoverLive() {
    const inputs = Array.from(
      document.querySelectorAll(
        ".popover input, .tooltip input, .dropdown-menu input, [class*='popover'] input, input[placeholder*='page' i], input[type='number']"
      )
    ).filter((inp) => isVisible(inp) && !inp.closest(".ag-root-wrapper, esp-simple-side-filter-panel-v1"));
    if (inputs.length === 0) return { is_open: false };
    const inp = inputs[inputs.length - 1];
    return {
      is_open: true,
      input_uid: ensureDomUid(inp),
      bbox: clampBox(inp.getBoundingClientRect())
    };
  }

  // ============================================================================
  // 3. COLUMNS CHOOSER (`div.ag-column-select` & Virtual List Tree Items)
  // ============================================================================
  function inspectOpenColumnsChooserLive() {
    const containers = Array.from(
      document.querySelectorAll(
        ".ag-column-select, .ag-column-panel-column-select, .ag-column-select-panel, .column-chooser, [class*='column-menu'], .dropdown-menu.show, .uib-dropdown-menu, .dropdown-options"
      )
    ).filter((el) => {
      if (!isVisible(el) || el.closest("esp-simple-side-filter-panel-v1")) return false;
      const r = el.getBoundingClientRect();
      return r.width >= 90 && r.height >= 50;
    });

    if (containers.length === 0) return { is_open: false };
    const menuEl = containers[containers.length - 1];

    // Searchbar inside `.ag-column-select-header-filter-wrapper` or `[data-ref="eFilterTextField"] input`
    const searchInput = menuEl.querySelector(
      "[data-ref='eFilterTextField'] input, input[aria-label*='Filter Columns' i], input[placeholder*='Search' i], input[type='text'], input[type='search']"
    );

    // Master "Toggle All Columns Visibility" checkbox in `.ag-column-select-header`
    const selectAllCb = menuEl.querySelector(
      ".ag-column-select-header-checkbox input[type='checkbox'], input[aria-label*='Toggle All Columns' i]"
    );

    const columnItems = [];
    const seen = new Set();

    // Support both AG Grid Virtual List items (`.ag-column-select-virtual-list-item`, `.ag-column-select-column`)
    // and standard dropdown items (`li`, `.dropdown-option`, `label`)
    const itemNodes = menuEl.querySelectorAll(
      ".ag-column-select-virtual-list-item, .ag-column-select-column, li, .dropdown-option, label"
    );

    itemNodes.forEach((item) => {
      if (!isVisible(item)) return;
      const cb = item.querySelector(
        "[data-ref='cbSelect'] input[type='checkbox'], input.ag-checkbox-input, input[type='checkbox'], [role='checkbox']"
      );
      if (!cb) return;

      const labelEl = item.querySelector(".ag-column-select-column-label, [data-ref='eLabel']") || item;
      const lbl = cleanText(
        labelEl.innerText ||
        item.getAttribute("aria-label")?.replace(/\s*Column$/i, "") ||
        ""
      );
      if (!lbl || lbl.length > 85 || lbl.includes("\n") || seen.has(lbl.toLowerCase())) return;
      seen.add(lbl.toLowerCase());

      const wrapper = cb.closest(".ag-checkbox-input-wrapper");
      const ariaLbl = (cb.getAttribute("aria-label") || "").toLowerCase();
      const isChecked = Boolean(
        cb.checked ||
        (wrapper && wrapper.classList.contains("ag-checked")) ||
        (ariaLbl.includes("(visible)") && !ariaLbl.includes("(not visible)"))
      );

      const clickTarget = wrapper || cb;
      columnItems.push({
        label: lbl,
        is_checked: isChecked,
        uid: ensureDomUid(clickTarget),
        label_uid: ensureDomUid(labelEl),
        bbox: clampBox(clickTarget.getBoundingClientRect())
      });
    });

    return {
      is_open: columnItems.length > 0 || Boolean(searchInput),
      menu_uid: ensureDomUid(menuEl),
      has_search_bar: Boolean(searchInput && isVisible(searchInput)),
      search_input_uid: searchInput ? ensureDomUid(searchInput) : null,
      search_input_bbox: searchInput ? clampBox(searchInput.getBoundingClientRect()) : null,
      search_input_locator: searchInput ? buildScopedLocator(searchInput, ".ag-column-select", "Search...") : "",
      has_select_all_checkbox: Boolean(selectAllCb),
      total_column_options: columnItems.length,
      checked_columns: columnItems.filter((c) => c.is_checked).map((c) => c.label),
      unchecked_columns: columnItems.filter((c) => !c.is_checked).map((c) => c.label),
      column_items: columnItems
    };
  }

  // ============================================================================
  // 4. PREFERENCES MENU (`Save Preference` / `Reset Preference`)
  // ============================================================================
  function inspectOpenPreferencesMenuLive() {
    const menus = Array.from(
      document.querySelectorAll(
        ".dropdown-options, .dropdown-menu.show, .uib-dropdown-menu, [role='menu'], .popover"
      )
    ).filter(isVisible);

    for (const m of menus) {
      const items = [];
      const seen = new Set();
      m.querySelectorAll(".dropdown-option, li, a, button, span, div.pointer").forEach((el) => {
        if (!isVisible(el)) return;
        const t = cleanText(el.innerText);
        if (!t || t.length > 40 || seen.has(t.toLowerCase())) return;
        if (/^(?:save|reset)\s*preferences?$/i.test(t)) {
          seen.add(t.toLowerCase());
          const clickRow = el.closest(".dropdown-option, li, button, a") || el;
          items.push({
            label: t,
            is_save: /save/i.test(t),
            is_reset: /reset/i.test(t),
            uid: ensureDomUid(clickRow),
            disabled: isDisabled(clickRow),
            bbox: clampBox(clickRow.getBoundingClientRect()),
            locator: buildScopedLocator(clickRow, ".dropdown-options", t)
          });
        }
      });
      if (items.length > 0) {
        return {
          is_open: true,
          options: items,
          save_option: items.find((i) => i.is_save) || null,
          reset_option: items.find((i) => i.is_reset) || null
        };
      }
    }
    return { is_open: false, options: [] };
  }

  // ============================================================================
  // 5. VISIBLE COLUMN HEADERS & STRICT FUNNEL ICON DETECTION
  // ============================================================================
  function discoverVisibleGridColumnHeadersLive(sectionUid, title, scopeSelector) {
    const secEl = resolveEntityElement(sectionUid, title, scopeSelector);
    if (!secEl || !isVisible(secEl)) return [];
    const scope = secEl.getAttribute("data-da-scope-selector") || scopeSelector || secEl.tagName.toLowerCase();
    const gridRoot = secEl.querySelector(".ag-root-wrapper, [role='grid'], [role='treegrid']");
    if (!gridRoot) return [];

    const sampleValuesByColId = {};
    gridRoot.querySelectorAll(".ag-row, [role='row']").forEach((rEl) => {
      if (!isVisible(rEl) || rEl.closest(".ag-header")) return;
      rEl.querySelectorAll(".ag-cell[col-id]").forEach((cEl) => {
        const cid = cEl.getAttribute("col-id");
        const val = cleanText(cEl.innerText);
        if (cid && val && val !== "-") {
          if (!sampleValuesByColId[cid]) sampleValuesByColId[cid] = [];
          if (sampleValuesByColId[cid].length < 5) sampleValuesByColId[cid].push(val);
        }
      });
    });

    function inferColumnDatatype(colId, headerText, isPinnedLeft) {
      const samples = sampleValuesByColId[colId] || [];
      if (/^\d{1,2}[/-]\d{1,2}[/-]\d{2,4}$|^\d{4}[/-]\d{2}[/-]\d{2}$/i.test(headerText)) {
        return "NUMERIC_OR_PERCENTAGE"; // Time-series date column holds numeric metric values
      }
      if (samples.length > 0) {
        const numCount = samples.filter((v) => /^-?[\d,]+(?:\.\d+)?\s*%?$/.test(v)).length;
        const dateCount = samples.filter((v) => /^\d{4}[-/]\d{2}[-/]\d{2}|\d{1,2}[-/]\d{1,2}[-/]\d{2,4}/.test(v)).length;
        if (dateCount >= Math.ceil(samples.length / 2)) return "DATE";
        if (numCount >= Math.ceil(samples.length / 2) && !isPinnedLeft) return "NUMERIC_OR_PERCENTAGE";
      }
      if (/date|week|period/i.test(headerText)) return "DATE";
      if (!isPinnedLeft && /%|forecast|demand|bias|wape|mape|stability|count|rate|sales|plan|override|yoy|value\s*add/i.test(headerText)) {
        return "NUMERIC_OR_PERCENTAGE";
      }
      return "TEXT_CATEGORICAL";
    }

    const headers = [];
    const seen = new Set();

    gridRoot.querySelectorAll(".ag-header-cell, [role='columnheader']").forEach((hEl) => {
      if (!isVisible(hEl)) return;
      const r = hEl.getBoundingClientRect();
      if (r.width < 24) return;
      const colId = hEl.getAttribute("col-id") || "";
      const textNode = hEl.querySelector(".ag-header-cell-text, [ref='eText'], .ag-header-cell-label span") || hEl;
      const hText = cleanText(textNode.innerText || hEl.innerText);
      const key = `${colId}::${hText}`.toLowerCase();
      if (!hText || seen.has(key)) return;
      seen.add(key);

      const isPinnedLeft = Boolean(hEl.closest(".ag-pinned-left-header"));

      // Strict check: funnel icon must not be `.ag-hidden` or `display: none`
      const funnelEl = Array.from(
        hEl.querySelectorAll(
          ".ag-header-cell-menu-button:not(.ag-hidden), .ag-floating-filter-button:not(.ag-hidden), " +
          "[ref='eMenu']:not(.ag-hidden), [ref='eFilterButton']:not(.ag-hidden), " +
          ".ag-icon-menu:not(.ag-hidden), .ag-icon-filter:not(.ag-hidden), span.zeb-filter:not(.ag-hidden)"
        )
      ).find((el) => {
        if (el.closest(".ag-hidden")) return false;
        const s = window.getComputedStyle(el);
        return s.display !== "none" && s.visibility !== "hidden";
      });

      const ariaSort = (hEl.getAttribute("aria-sort") || "").toLowerCase();
      const ascIcon = hEl.querySelector(".ag-sort-ascending-icon:not(.ag-hidden), [ref='eSortAsc']:not(.ag-hidden)");
      const descIcon = hEl.querySelector(".ag-sort-descending-icon:not(.ag-hidden), [ref='eSortDesc']:not(.ag-hidden)");
      let sortState = "none";
      if (ariaSort.includes("asc") || (ascIcon && isVisible(ascIcon))) sortState = "asc";
      else if (ariaSort.includes("desc") || (descIcon && isVisible(descIcon))) sortState = "desc";

      const hStyle = window.getComputedStyle(hEl);
      const hasPurpleUnderline = Boolean(
        hEl.querySelector("[class*='purple'], [style*='purple'], .current-week-header, .lag-week-header") ||
        (parseFloat(hStyle.borderBottomWidth || "0") >= 2 && /128,\s*0,\s*128|147,\s*51,\s*234|107,\s*33,\s*168|purple/i.test(hStyle.borderBottomColor || ""))
      );

      headers.push({
        col_id: colId,
        header_text: hText,
        is_pinned_left_anchor: isPinnedLeft,
        inferred_datatype: inferColumnDatatype(colId, hText, isPinnedLeft),
        sample_values: (sampleValuesByColId[colId] || []).slice(0, 3),
        sort_state: sortState,
        has_purple_underline: hasPurpleUnderline,
        header_uid: ensureDomUid(textNode),
        header_cell_uid: ensureDomUid(hEl),
        header_bbox: clampBox(textNode.getBoundingClientRect()),
        header_locator: buildScopedLocator(hEl, scope, hText),
        has_funnel_icon: Boolean(funnelEl),
        funnel_uid: funnelEl ? ensureDomUid(funnelEl) : null,
        funnel_bbox: funnelEl ? clampBox(funnelEl.getBoundingClientRect()) : null,
        funnel_locator: funnelEl ? buildScopedLocator(funnelEl, `${scope} .ag-header-cell[col-id="${escapeQuotes(colId)}"]`, "Filter") : ""
      });
    });

    return headers;
  }

  // ============================================================================
  // 6. AG GRID COLUMN FILTER FORM (`form.ag-filter-wrapper`) LIVE INSPECTOR
  // ============================================================================
  function inspectOpenColumnFilterModalLive() {
    const popups = Array.from(
      document.querySelectorAll(
        "form.ag-filter-wrapper, .ag-filter-wrapper, .ag-menu, .ag-filter, .column-filter-modal, .filter-popover"
      )
    ).filter((el) => {
      if (!isVisible(el) || el.closest("esp-simple-side-filter-panel-v1")) return false;
      const r = el.getBoundingClientRect();
      return r.width >= 130 && r.height >= 70;
    });

    if (popups.length === 0) return { is_open: false };
    const root = popups[popups.length - 1];

    // Operator dropdowns in `form.ag-filter-wrapper`: `.ag-picker-field.ag-filter-select`
    const operatorDropdowns = [];
    root.querySelectorAll(".ag-picker-field.ag-filter-select, select").forEach((dd) => {
      if (!isVisible(dd) || dd.closest(".ag-hidden")) return;
      const wrapper = dd.querySelector("[data-ref='eWrapper'], .ag-picker-field-wrapper") || dd;
      const displayField = dd.querySelector("[data-ref='eDisplayField'], .ag-picker-field-display") || dd;
      let nativeOpts = [];
      if (dd.tagName.toLowerCase() === "select") {
        nativeOpts = Array.from(dd.options || []).map((o) => cleanText(o.text)).filter(Boolean);
      }
      operatorDropdowns.push({
        index: operatorDropdowns.length + 1,
        tag: dd.tagName.toLowerCase(),
        uid: ensureDomUid(wrapper),
        current_operator: cleanText(displayField.innerText || dd.value || ""),
        native_options: nativeOpts,
        bbox: clampBox(wrapper.getBoundingClientRect())
      });
    });

    // Value inputs: distinguish visible inputs vs `.ag-filter-to:not(.ag-hidden)`
    const valueInputs = [];
    root.querySelectorAll(
      ".ag-filter-body input[data-ref='eInput'], input:not([type='radio']):not([type='checkbox']):not([type='hidden'])"
    ).forEach((inp) => {
      const fieldWrapper = inp.closest(".ag-input-field, .ag-filter-from, .ag-filter-to");
      if (fieldWrapper && (fieldWrapper.classList.contains("ag-hidden") || fieldWrapper.getAttribute("aria-hidden") === "true")) {
        return;
      }
      if (!isVisible(inp)) return;
      const isToField = Boolean(inp.closest(".ag-filter-to") || /to/i.test(inp.getAttribute("placeholder") || ""));
      valueInputs.push({
        index: valueInputs.length + 1,
        uid: ensureDomUid(inp),
        type: inp.type || "text",
        is_between_to_input: isToField,
        placeholder: inp.getAttribute("placeholder") || "",
        value: inp.value || "",
        bbox: clampBox(inp.getBoundingClientRect())
      });
    });

    // Dual-condition AND / OR radio buttons inside `.ag-filter-condition`
    const joinRadios = [];
    root.querySelectorAll(".ag-filter-condition .ag-filter-condition-operator, .ag-filter-condition label, input[type='radio']").forEach((rEl) => {
      if (!isVisible(rEl) || rEl.closest(".ag-hidden")) return;
      const lblNode = rEl.querySelector("[data-ref='eLabel'], .ag-radio-button-label") || rEl;
      const t = cleanText(lblNode.innerText || rEl.value || "");
      if (/^(?:and|or)$/i.test(t) && !joinRadios.some((j) => j.label.toUpperCase() === t.toUpperCase())) {
        const clickTarget = rEl.querySelector("[data-ref='eWrapper'], input[type='radio']") || rEl;
        joinRadios.push({
          label: t.toUpperCase(),
          uid: ensureDomUid(clickTarget),
          bbox: clampBox(clickTarget.getBoundingClientRect())
        });
      }
    });

    const applyBtn = root.querySelector("button[data-ref='applyFilterButton'], button.ag-filter-apply-panel-apply-button");
    const resetBtn = root.querySelector("button[data-ref='resetFilterButton']");
    const clearBtn = root.querySelector("button[data-ref='clearFilterButton']");

    return {
      is_open: operatorDropdowns.length > 0 || valueInputs.length > 0,
      popup_uid: ensureDomUid(root),
      operator_dropdowns_count: operatorDropdowns.length,
      operator_dropdowns: operatorDropdowns,
      visible_value_inputs_count: valueInputs.length,
      has_visible_between_to_input: valueInputs.some((i) => i.is_between_to_input),
      value_inputs: valueInputs,
      dual_condition_join_radios: joinRadios,
      is_dual_condition_visible: operatorDropdowns.length >= 2 && joinRadios.length >= 2,
      apply_btn_uid: applyBtn ? ensureDomUid(applyBtn) : null,
      reset_btn_uid: resetBtn ? ensureDomUid(resetBtn) : null,
      clear_btn_uid: clearBtn ? ensureDomUid(clearBtn) : null
    };
  }

  /**
   * Harvests the options from an open AG Grid `.ag-select-list` / `.ag-picker-field` popup
   * after clicking the operator combobox (`div.ag-picker-field-wrapper`).
   */
  function inspectOpenAgOperatorSelectListLive() {
    const lists = Array.from(
      document.querySelectorAll(".ag-select-list, .ag-popup-child[role='listbox'], .ag-list, .dropdown-options")
    ).filter(isVisible);
    if (lists.length === 0) return { is_open: false, options: [] };
    const listEl = lists[lists.length - 1];
    const options = [];
    const seen = new Set();
    listEl.querySelectorAll(".ag-select-list-item, .ag-list-item, [role='option'], .dropdown-option").forEach((item) => {
      if (!isVisible(item)) return;
      const t = cleanText(item.innerText);
      if (!t || seen.has(t.toLowerCase())) return;
      seen.add(t.toLowerCase());
      options.push({
        label: t,
        is_between_or_range: /between|in\s*range/i.test(t),
        uid: ensureDomUid(item),
        bbox: clampBox(item.getBoundingClientRect())
      });
    });
    return {
      is_open: options.length > 0,
      options: options,
      operator_labels: options.map((o) => o.label),
      between_option: options.find((o) => o.is_between_or_range) || null
    };
  }

  // ============================================================================
  // 7. DRILL CONTEXT MENU (`esp-right-menu-modal`, `.ag-menu`)
  // ============================================================================
  function inspectOpenDrillContextMenuLive() {
    const menus = Array.from(
      document.querySelectorAll("esp-right-menu-modal, .ag-menu, .dropdown-menu.show, .uib-dropdown-menu, [role='menu'], .context-menu")
    ).filter((el) => {
      if (!isVisible(el) || el.closest("esp-simple-side-filter-panel-v1")) return false;
      // Do not confuse a column filter form with a right-click drill menu
      if (el.querySelector("form.ag-filter-wrapper, .ag-filter-body-wrapper")) return false;
      return true;
    });

    if (menus.length === 0) return { is_open: false };
    const root = menus[menus.length - 1];
    const items = [];
    const seen = new Set();

    root.querySelectorAll("li, a, button, .dropdown-option, [role='menuitem'], div.pointer, span.pointer").forEach((el) => {
      if (!isVisible(el)) return;
      const t = getDirectText(el) || cleanText(el.innerText);
      if (!t || t.length > 55 || t.includes("\n") || seen.has(t.toLowerCase())) return;
      seen.add(t.toLowerCase());

      const parentLi = el.closest("li, [role='menuitem']");
      const disabled = isDisabled(el) || (parentLi ? isDisabled(parentLi) : false);

      items.push({
        label: t,
        is_drill_down: /^drill[\s-]*down$/i.test(t),
        is_drill_up: /^drill[\s-]*up$/i.test(t),
        is_export: /^export$/i.test(t),
        disabled: disabled,
        uid: ensureDomUid(el),
        bbox: clampBox(el.getBoundingClientRect()),
        locator: buildScopedLocator(el, "esp-right-menu-modal, .ag-menu", t)
      });
    });

    const drillDownItem = items.find((i) => i.is_drill_down) || null;
    const drillUpItem = items.find((i) => i.is_drill_up) || null;
    const drillAcrossTabs = items.filter((i) => !i.is_drill_down && !i.is_drill_up && !i.is_export);

    return {
      is_open: items.length > 0,
      all_items: items,
      drill_down: drillDownItem,
      drill_up: drillUpItem,
      drill_across_targets: drillAcrossTabs
    };
  }

  // ============================================================================
  // 8. ANCHOR ROW STATUS DROPDOWN (#12)
  // ============================================================================
  function inspectAnchorRowStatusDropdownsLive(sectionUid, title, scopeSelector) {
    const secEl = resolveEntityElement(sectionUid, title, scopeSelector);
    if (!secEl || !isVisible(secEl)) return { present: false };
    const scope = secEl.getAttribute("data-da-scope-selector") || scopeSelector || secEl.tagName.toLowerCase();
    const gridRoot = secEl.querySelector(".ag-root-wrapper, [role='grid']");
    if (!gridRoot) return { present: false };

    const statusTriggers = [];
    gridRoot.querySelectorAll(".ag-row, [role='row']").forEach((rEl) => {
      if (!isVisible(rEl) || rEl.closest(".ag-header")) return;
      const dd = rEl.querySelector(
        "esp-multiselect-dropdown, select, .status-dropdown, [uib-dropdown-toggle]"
      );
      if (dd && isVisible(dd)) {
        const clickTarget = dd.querySelector(".dropdown-label, .active-opt-label, .dropdown-toggle, button, .zeb-chevron-down") || dd;
        statusTriggers.push({
          row_index: rEl.getAttribute("row-index") || "0",
          row_label: cleanText(rEl.innerText).slice(0, 60),
          current_value: cleanText(dd.innerText || dd.getAttribute("uib-tooltip") || dd.getAttribute("title") || ""),
          uid: ensureDomUid(clickTarget),
          root_uid: ensureDomUid(dd),
          bbox: clampBox(clickTarget.getBoundingClientRect()),
          locator: buildScopedLocator(clickTarget, scope, "Status")
        });
      }
    });

    return {
      present: statusTriggers.length > 0,
      count: statusTriggers.length,
      first_trigger: statusTriggers[0] || null
    };
  }

  // ============================================================================
  // 9. TIME-SERIES MEASURES (#15), FLAGS (#18) & OVERRIDES (#19)
  // ============================================================================
  function inspectTimeSeriesMeasuresFlagsAndOverridesLive(sectionUid, title, scopeSelector) {
    const secEl = resolveEntityElement(sectionUid, title, scopeSelector);
    if (!secEl || !isVisible(secEl)) return { found: false };

    // CRITICAL FIX: Never run Time-Series Parent/Child Measure detection on non-time-series grids!
    if (!isTimeSeriesGridElement(secEl)) {
      return {
        found: false,
        not_time_series_grid: true,
        measure_rows_count: 0,
        measure_rows: [],
        f15_expandable_parent_measures: [],
        purple_underlined_boundary_columns: [],
        f18_representative_cell_flags: [],
        f19_override_cells: { has_override_rows: false, historical_locked_cells: [], future_editable_cells: [] }
      };
    }

    const scope = secEl.getAttribute("data-da-scope-selector") || scopeSelector || secEl.tagName.toLowerCase();
    const gridRoot = secEl.querySelector(".ag-root-wrapper, [role='grid'], [role='treegrid']");
    if (!gridRoot) return { found: false };

    const colIdToHeader = {};
    const purpleBoundaryCols = [];

    gridRoot.querySelectorAll(".ag-center-cols-clipper .ag-header-cell, .ag-header-viewport .ag-header-cell").forEach((hEl) => {
      if (!isVisible(hEl)) return;
      const cid = hEl.getAttribute("col-id") || "";
      const txt = cleanText(hEl.innerText);
      if (cid) {
        colIdToHeader[cid] = txt || cid;
      }
      const st = window.getComputedStyle(hEl);
      const isPurple = Boolean(
        hEl.querySelector("[class*='purple'], [style*='purple'], .current-week-header, .lag-week-header") ||
        (parseFloat(st.borderBottomWidth || "0") >= 2 && /128,\s*0,\s*128|147,\s*51,\s*234|107,\s*33,\s*168|purple/i.test(st.borderBottomColor || ""))
      );
      if (isPurple) purpleBoundaryCols.push(txt || cid);
    });

    const measureRows = [];
    const expandableParents = [];
    const rowIdxToMetric = {};

    gridRoot.querySelectorAll(".ag-pinned-left-cols-container .ag-row, .ag-pinned-left-cols-container [role='row']").forEach((rEl) => {
      if (!isVisible(rEl)) return;
      const rIdx = rEl.getAttribute("row-index") || "";
      const mTxt = cleanText(rEl.innerText);
      rowIdxToMetric[rIdx] = mTxt;

      // Exact AG Grid parent/child measure group chevron detection (`span.ag-group-contracted[data-ref="eContracted"] i.zeb-chevron-right`
      // or `span.ag-group-expanded[data-ref="eExpanded"] i.zeb-chevron-down`), explicitly excluding `esp-multiselect-dropdown`
      const groupContracted = rEl.querySelector(
        "span.ag-group-contracted:not(.ag-hidden), [data-ref='eContracted']:not(.ag-hidden)"
      );
      const groupExpanded = rEl.querySelector(
        "span.ag-group-expanded:not(.ag-hidden), [data-ref='eExpanded']:not(.ag-hidden)"
      );
      let chev = null;
      let isExpanded = false;

      if (groupExpanded && isVisible(groupExpanded) && !groupExpanded.closest("esp-multiselect-dropdown")) {
        chev = groupExpanded.querySelector("i, span") || groupExpanded;
        isExpanded = true;
      } else if (groupContracted && isVisible(groupContracted) && !groupContracted.closest("esp-multiselect-dropdown")) {
        chev = groupContracted.querySelector("i, span") || groupContracted;
        isExpanded = false;
      }

      measureRows.push({
        row_index: rIdx,
        measure_label: mTxt,
        is_expandable_parent: Boolean(chev),
        is_expanded: chev ? isExpanded : null
      });

      if (chev) {
        expandableParents.push({
          row_index: rIdx,
          measure_label: mTxt,
          is_expanded: isExpanded,
          chevron_uid: ensureDomUid(chev),
          bbox: clampBox(chev.getBoundingClientRect()),
          locator: buildScopedLocator(chev, scope, mTxt)
        });
      }
    });

    const allCellFlags = [];
    const seenFlagKeys = new Set();
    gridRoot.querySelectorAll(
      ".ag-center-cols-container .ag-cell img, .ag-center-cols-container .ag-cell svg, .ag-center-cols-container .ag-cell [class*='flag'], .ag-center-cols-container .ag-cell [class*='promo']"
    ).forEach((iconEl) => {
      if (!isVisible(iconEl)) return;
      const cellEl = iconEl.closest(".ag-cell");
      const rowEl = iconEl.closest(".ag-row, [role='row']");
      if (!cellEl || !rowEl) return;
      const rIdx = rowEl.getAttribute("row-index") || "";
      const colId = cellEl.getAttribute("col-id") || "";
      const mLabel = rowIdxToMetric[rIdx] || `Row_${rIdx}`;
      const dHeader = colIdToHeader[colId] || colId;

      if (seenFlagKeys.has(mLabel.toLowerCase())) return;
      seenFlagKeys.add(mLabel.toLowerCase());

      allCellFlags.push({
        metric_row_label: mLabel,
        date_column_header: dHeader,
        row_index: rIdx,
        col_id: colId,
        uid: ensureDomUid(iconEl),
        cell_uid: ensureDomUid(cellEl),
        bbox: clampBox(iconEl.getBoundingClientRect()),
        locator: buildScopedLocator(iconEl, scope, `${mLabel} ${dHeader}`)
      });
    });

    const historicalLockedSamples = [];
    const futureEditableSamples = [];

    gridRoot.querySelectorAll(".ag-center-cols-container .ag-row, .ag-center-cols-container [role='row']").forEach((rEl) => {
      if (!isVisible(rEl)) return;
      const rIdx = rEl.getAttribute("row-index") || "";
      const mLabel = rowIdxToMetric[rIdx] || "";
      if (!/override/i.test(mLabel)) return;

      const cells = Array.from(rEl.querySelectorAll(".ag-cell[col-id]")).filter(isVisible);
      cells.forEach((cEl, cPos) => {
        const colId = cEl.getAttribute("col-id") || "";
        const dHeader = colIdToHeader[colId] || colId;
        const st = window.getComputedStyle(cEl);
        const bg = (st.backgroundColor || "").toLowerCase();
        const cls = String(cEl.className || "").toLowerCase();

        const rgbMatch = bg.match(/rgba?\((\d+),\s*(\d+),\s*(\d+)/);
        const isBlueTint = rgbMatch
          ? parseInt(rgbMatch[3], 10) > parseInt(rgbMatch[1], 10) + 12 && parseInt(rgbMatch[3], 10) > 210
          : false;
        const isEditableFuture = Boolean(
          isBlueTint ||
          cls.includes("editable") ||
          cls.includes("override-cell") ||
          cEl.getAttribute("aria-readonly") === "false"
        );

        if (isEditableFuture) {
          if (futureEditableSamples.length < 4) {
            futureEditableSamples.push({
              metric_row_label: mLabel,
              date_column_header: dHeader,
              col_id: colId,
              uid: ensureDomUid(cEl),
              bg_color: bg,
              value: cleanText(cEl.innerText),
              bbox: clampBox(cEl.getBoundingClientRect())
            });
          }
        } else if (cPos < Math.max(2, Math.floor(cells.length / 2))) {
          if (historicalLockedSamples.length < 4) {
            historicalLockedSamples.push({
              metric_row_label: mLabel,
              date_column_header: dHeader,
              col_id: colId,
              uid: ensureDomUid(cEl),
              bg_color: bg,
              value: cleanText(cEl.innerText),
              bbox: clampBox(cEl.getBoundingClientRect()),
              locator: buildScopedLocator(cEl, scope, `${mLabel} ${dHeader}`)
            });
          }
        }
      });
    });

    return {
      found: true,
      measure_rows_count: measureRows.length,
      measure_rows: measureRows,
      f15_expandable_parent_measures: expandableParents,
      purple_underlined_boundary_columns: purpleBoundaryCols,
      f18_representative_cell_flags: allCellFlags,
      f19_override_cells: {
        has_override_rows: historicalLockedSamples.length > 0 || futureEditableSamples.length > 0,
        historical_locked_cells: historicalLockedSamples,
        future_editable_cells: futureEditableSamples
      }
    };
  }

  // ============================================================================
  // 10. CHART INTERACTIVE SVG LEGEND (#17)
  // ============================================================================
  function inspectChartInteractiveSvgLegendLive(sectionUid, title, scopeSelector) {
    const secEl = resolveEntityElement(sectionUid, title, scopeSelector);
    if (!secEl || !isVisible(secEl)) return { found: false, legend_items: [] };
    const scope = secEl.getAttribute("data-da-scope-selector") || scopeSelector || secEl.tagName.toLowerCase();

    const legendItems = [];
    const seenLabels = new Set();

    const candidates = secEl.querySelectorAll(
      ".highcharts-legend-item, [class*='legend-item'], .chart-legend span, .legend-container span, svg g[class*='legend'], .ag-chart-wrapper span"
    );

    candidates.forEach((el) => {
      if (!isVisible(el)) return;
      const lbl = cleanText(el.innerText || el.textContent);
      if (!lbl || lbl.length < 2 || lbl.length > 55 || seenLabels.has(lbl.toLowerCase())) return;
      seenLabels.add(lbl.toLowerCase());

      const clickNode = el.querySelector("svg, rect, path, circle, span") || el;
      const st = window.getComputedStyle(el);
      const cls = String(el.className?.baseVal ?? el.className ?? "").toLowerCase();
      const isMuted = Boolean(
        cls.includes("hidden") ||
        cls.includes("muted") ||
        cls.includes("inactive") ||
        cls.includes("disabled") ||
        parseFloat(st.opacity || "1") < 0.65 ||
        st.textDecoration.includes("line-through")
      );

      legendItems.push({
        measure_label: lbl,
        is_currently_muted: isMuted,
        uid: ensureDomUid(clickNode),
        wrapper_uid: ensureDomUid(el),
        opacity: parseFloat(st.opacity || "1"),
        bbox: clampBox(clickNode.getBoundingClientRect()),
        locator: buildScopedLocator(el, scope, lbl)
      });
    });

    const plottedSeriesCount = secEl.querySelectorAll(
      "svg .highcharts-series:not(.highcharts-series-inactive), svg path[class*='line'], svg rect[class*='bar']"
    ).length;

    return {
      found: true,
      legend_items_count: legendItems.length,
      legend_items: legendItems,
      plotted_svg_elements_count: plottedSeriesCount
    };
  }

  const layer3Ext = {
    __layer3_version: "3.1.0-runtime-adaptive-mbt-sensor",
    inspectEntityShellAndToolbarFeatures,
    inspectPaginationAndRowsPerPageLive,
    inspectEllipsisPageInputPopoverLive,
    inspectOpenColumnsChooserLive,
    inspectOpenPreferencesMenuLive,
    discoverVisibleGridColumnHeadersLive,
    inspectOpenColumnFilterModalLive,
    inspectOpenAgOperatorSelectListLive,
    inspectOpenDrillContextMenuLive,
    inspectAnchorRowStatusDropdownsLive,
    inspectTimeSeriesMeasuresFlagsAndOverridesLive,
    inspectChartInteractiveSvgLegendLive
  };

  window.__DALayer3Engine = layer3Ext;
  Object.assign(window.__DARulesEngine, layer3Ext);
})();
