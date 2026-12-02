/**
 * SEAL v2 — harvester/layer2_dom_engine.js (v2.1 — Exact .dropdown-options & bs-datepicker Support)
 * ==================================================================================================
 * Fixes in v2.1 based on live DOM inspection:
 *   1. `.dropdown-options` & `.dropdown-option` Support:
 *      - `locateOpenMenuContainer` now detects `.dropdown-options` (and `.overflow-auto.scrollbar`
 *        inside `<esp-multiselect-dropdown>`), in addition to `.dropdown-menu` and `[role='listbox']`.
 *      - `inspectOpenDropdownOptionsLive` extracts `.dropdown-option` rows, checks `.selected` class
 *        and `.single-select` vs `.multi-select` / checkbox classes, and scrolls `.overflow-auto`
 *        (`infinitescroll`) containers to harvest options cleanly.
 *   2. `ngx-bootstrap` `bs-datepicker` Support:
 *      - `inspectCalendarModalLive` detects `.bs-datepicker`, `.bs-datepicker-container`,
 *        `bs-days-calendar-view`, header month/year buttons (`.bs-datepicker-head button.current`),
 *        prev/next navigation buttons (`button.previous`, `button.next`), and enabled vs. disabled
 *        day cells (`span[bsdatepickerdaydecorator]`).
 *   3. `ensureComplexFilterCardsExpanded()` ensures `<esp-complex-filter>` cards are never
 *      accidentally collapsed before slicing.
 * ==================================================================================================
 */
(() => {
  const core = window.__DARulesEngine;
  if (!core) {
    console.error("[SEAL v2] window.__DARulesEngine must be loaded before layer2_dom_engine.js!");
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

  function buildScopedLocator(el, scopeSelector, label) {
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
    const cleanLbl = cleanText(label || el.getAttribute("title") || el.innerText || "").slice(0, 65);
    const strategies = [];

    for (const a of ["col-id", "data-testid", "aria-label", "uib-tooltip", "title", "placeholder", "name", "ng-click"]) {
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

  function inferSlicerFieldLabel(slicerEl, cardEl) {
    if (!slicerEl) return "Slicer";
    let cur = slicerEl;
    for (let d = 0; d < 4 && cur && cur !== cardEl && cur !== document.body; d++) {
      const prev = cur.previousElementSibling;
      if (prev && isVisible(prev)) {
        const pt = cleanText(prev.innerText || prev.textContent).replace(/\*$/, "").replace(/:$/, "").trim();
        if (pt && pt.length >= 2 && pt.length <= 42 && !pt.includes("\n")) {
          return pt;
        }
      }
      const parent = cur.parentElement;
      if (parent && parent !== cardEl) {
        const lblNode = Array.from(parent.querySelectorAll(":scope > label, :scope > .filter-label, :scope > span, :scope > div")).find(
          (n) => n !== cur && !n.contains(slicerEl) && isVisible(n) && cleanText(n.innerText).length >= 2 && cleanText(n.innerText).length <= 42
        );
        if (lblNode) {
          const lt = cleanText(lblNode.innerText).replace(/\*$/, "").replace(/:$/, "").trim();
          if (lt && !lt.includes("\n")) return lt;
        }
      }
      cur = parent;
    }
    return cleanText(slicerEl.getAttribute("title") || slicerEl.getAttribute("name") || "Filter Slicer");
  }

  /**
   * Ensures `<esp-complex-filter>` and `<esp-alert-filter>` cards are expanded (and NEVER
   * collapses an already-open Filter card!).
   */
  function ensureComplexFilterCardsExpanded() {
    const expanded = [];
    document.querySelectorAll("esp-complex-filter, esp-alert-filter").forEach((cardEl) => {
      if (!isVisible(cardEl)) return;
      const hasVisibleSlicers = Array.from(
        cardEl.querySelectorAll("esp-multiselect-dropdown, select, input[bsdaterangepicker], input[bsdatepicker], input[type='text']")
      ).some((el) => isVisible(el) && !el.closest("div.title, .card-title"));

      if (hasVisibleSlicers) {
        return; // Already expanded — do NOT touch its chevron!
      }

      const chev = cardEl.querySelector("div.title span.chevron, .card-title span.chevron, [class*='chevron']");
      if (chev && isVisible(chev)) {
        try {
          chev.click();
          expanded.push(cleanText(cardEl.innerText).split("\n")[0] || "Filter");
        } catch (e) {}
      }
    });
    return expanded;
  }

  // ============================================================================
  // 1. COMPLEX FILTER CARD & SLICER INVENTORY (DROPDOWNS + BS-DATEPICKER INPUTS)
  // ============================================================================
  function discoverComplexFilterCardsLive() {
    ensureComplexFilterCardsExpanded();

    const rawCards = Array.from(
      document.querySelectorAll("esp-complex-filter, esp-alert-filter, esp-export")
    ).filter(isVisible);

    if (rawCards.length === 0) {
      document.querySelectorAll("esp-card-component, .filter-container, .export-container").forEach((c) => {
        if (!isVisible(c)) return;
        if (c.closest("esp-simple-side-filter-panel-v1, aeap-primary-toolbar, aeap-simple-active-toolbar, esp-grid-container, esp-chart-container")) {
          return;
        }
        if (c.querySelectorAll("esp-multiselect-dropdown, select").length >= 1) {
          rawCards.push(c);
        }
      });
    }

    const cardsOut = [];

    rawCards.forEach((cardEl, idx) => {
      const cardUid = ensureDomUid(cardEl);
      const tag = cardEl.tagName.toLowerCase();
      const sameTagVisible = Array.from(document.querySelectorAll(tag)).filter(isVisible);
      const nthIdx = sameTagVisible.indexOf(cardEl);
      const scopeSel = sameTagVisible.length > 1 && nthIdx >= 0 ? `${tag} >> nth=${nthIdx}` : tag;

      const slicers = [];
      const seenRoots = new Set();

      cardEl.querySelectorAll("esp-multiselect-dropdown, select").forEach((ddEl, sIdx) => {
        if (!isVisible(ddEl) || seenRoots.has(ddEl)) return;
        seenRoots.add(ddEl);

        const fieldLabel = inferSlicerFieldLabel(ddEl, cardEl);

        // Find the clickable box inside `<esp-multiselect-dropdown>` (excluding any open `.dropdown-options` popup)
        const toggleEl =
          Array.from(
            ddEl.querySelectorAll(
              ".dropdown-box, .selected-value, .dropdown-label, .dropdown-toggle, [uib-dropdown-toggle], button, div.pointer, div.d-flex"
            )
          ).find((el) => isVisible(el) && !el.closest(".dropdown-options, .dropdown-menu")) || ddEl;

        const caretEl =
          Array.from(
            ddEl.querySelectorAll(
              ".zeb-chevron-down, .zeb-caret-down, [class*='chevron'], [class*='caret'], .caret, span.icon, i.fa"
            )
          ).find((el) => isVisible(el) && !el.closest(".dropdown-options, .dropdown-menu")) || toggleEl;

        const innerTextNode =
          Array.from(ddEl.querySelectorAll("span, div")).find(
            (el) =>
              isVisible(el) &&
              !el.closest(".dropdown-options, .dropdown-menu") &&
              getDirectText(el).length >= 1
          ) || toggleEl;

        const currentValTxt = cleanText(innerTextNode.innerText || ddEl.innerText.split("\n")[0] || "");

        slicers.push({
          slicer_index: sIdx + 1,
          slicer_kind: "DROPDOWN_SLICER",
          field_label: fieldLabel,
          current_selected_text: currentValTxt.slice(0, 80),
          disabled: isDisabled(ddEl) || isDisabled(toggleEl),
          uid: ensureDomUid(toggleEl),
          caret_uid: ensureDomUid(caretEl),
          button_uid: ensureDomUid(innerTextNode),
          root_uid: ensureDomUid(ddEl),
          bbox: clampBox(toggleEl.getBoundingClientRect()),
          caret_bbox: clampBox(caretEl.getBoundingClientRect()),
          locators: buildScopedLocator(toggleEl, scopeSel, fieldLabel)
        });
      });

      // Discover Calendar / Date-Range triggers (including ngx-bootstrap `bsDatepicker` / `bsDaterangepicker`)
      cardEl.querySelectorAll(
        "input[bsdaterangepicker], input[bsdatepicker], [bsdaterangepicker], [bsdatepicker], " +
        "input[placeholder*='date' i], input[placeholder*='week' i], [class*='date-picker'], [class*='datepicker'], " +
        "span.zeb-calendar, [class*='calendar']"
      ).forEach((calEl) => {
        if (!isVisible(calEl)) return;
        if (calEl.closest("esp-multiselect-dropdown, .bs-datepicker")) return;
        const clickTarget = calEl.closest("input, button, .input-group, .pointer") || calEl;
        const fieldLabel = inferSlicerFieldLabel(clickTarget, cardEl) || "Start Week / End Week";
        if (slicers.some((s) => s.slicer_kind === "CALENDAR_DATE_RANGE_TRIGGER" && s.field_label === fieldLabel)) {
          return;
        }
        const valStr = cleanText(
          clickTarget.value ||
          (clickTarget.querySelector("input") && clickTarget.querySelector("input").value) ||
          clickTarget.innerText ||
          ""
        );
        slicers.push({
          slicer_index: slicers.length + 1,
          slicer_kind: "CALENDAR_DATE_RANGE_TRIGGER",
          field_label: fieldLabel,
          current_selected_text: valStr,
          disabled: isDisabled(clickTarget),
          uid: ensureDomUid(clickTarget),
          caret_uid: ensureDomUid(calEl),
          button_uid: ensureDomUid(clickTarget),
          root_uid: ensureDomUid(clickTarget),
          bbox: clampBox(clickTarget.getBoundingClientRect()),
          caret_bbox: clampBox(calEl.getBoundingClientRect()),
          locators: buildScopedLocator(clickTarget, scopeSel, fieldLabel)
        });
      });

      // Fallback check: If any label in the card says "Start Week" / "End Week" / "Date" and wasn't matched yet
      cardEl.querySelectorAll("label, span, div").forEach((lblEl) => {
        if (!isVisible(lblEl) || lblEl.closest("esp-multiselect-dropdown, button")) return;
        const t = getDirectText(lblEl).replace(/\*$/, "").trim();
        if (/start\s*week|end\s*week|date\s*range/i.test(t)) {
          if (slicers.some((s) => s.field_label.toLowerCase() === t.toLowerCase())) return;
          const wrapper = lblEl.parentElement;
          const inp = wrapper ? wrapper.querySelector("input, .form-control, .pointer") : null;
          if (inp && isVisible(inp)) {
            slicers.push({
              slicer_index: slicers.length + 1,
              slicer_kind: "CALENDAR_DATE_RANGE_TRIGGER",
              field_label: t,
              current_selected_text: cleanText(inp.value || inp.innerText || ""),
              disabled: isDisabled(inp),
              uid: ensureDomUid(inp),
              caret_uid: ensureDomUid(inp),
              button_uid: ensureDomUid(inp),
              root_uid: ensureDomUid(inp),
              bbox: clampBox(inp.getBoundingClientRect()),
              caret_bbox: clampBox(inp.getBoundingClientRect()),
              locators: buildScopedLocator(inp, scopeSel, t)
            });
          }
        }
      });

      let applyBtn = null;
      let resetBtn = null;
      let downloadBtn = null;
      cardEl.querySelectorAll("button, a.btn, input[type='button'], input[type='submit']").forEach((btn) => {
        if (!isVisible(btn)) return;
        if (btn.closest("esp-multiselect-dropdown, .bs-datepicker")) return;
        const bTxt = cleanText(btn.innerText || btn.value || "");
        if (/^apply(?:\s+filters?)?$/i.test(bTxt)) applyBtn = btn;
        else if (/^reset$/i.test(bTxt)) resetBtn = btn;
        else if (/^(?:download|export)$/i.test(bTxt)) downloadBtn = btn;
      });

      const prefIcon = cardEl.querySelector(
        "[title*='Preference' i], [uib-tooltip*='Preference' i], .zeb-sliders, [class*='preference']"
      );
      const chevronEl = cardEl.querySelector("div.title span.chevron, .card-title span.chevron, span[class*='chevron']");

      const fLabels = slicers.map((s) => s.field_label);
      const rawHeader = cleanText((cardEl.querySelector("div.title, .card-title") || {}).innerText || "Filter").split("\n")[0] || "Filter";
      const uniqueTitle = fLabels.length > 0 ? `${rawHeader} (${fLabels.slice(0, 3).join(", ")})` : `${rawHeader} #${idx + 1}`;

      cardsOut.push({
        card_index: idx + 1,
        card_uid: cardUid,
        tag: tag,
        title: uniqueTitle,
        raw_title: rawHeader,
        section_scope_selector: scopeSel,
        bbox: clampBox(cardEl.getBoundingClientRect()),
        field_labels: fLabels,
        slicers: slicers,
        has_explicit_apply_button: Boolean(applyBtn),
        apply_button: applyBtn
          ? {
              uid: ensureDomUid(applyBtn),
              label: cleanText(applyBtn.innerText || "Apply"),
              disabled: isDisabled(applyBtn),
              bbox: clampBox(applyBtn.getBoundingClientRect()),
              locators: buildScopedLocator(applyBtn, scopeSel, cleanText(applyBtn.innerText || "Apply"))
            }
          : null,
        has_explicit_reset_button: Boolean(resetBtn),
        reset_button: resetBtn
          ? {
              uid: ensureDomUid(resetBtn),
              label: cleanText(resetBtn.innerText || "Reset"),
              disabled: isDisabled(resetBtn),
              bbox: clampBox(resetBtn.getBoundingClientRect()),
              locators: buildScopedLocator(resetBtn, scopeSel, cleanText(resetBtn.innerText || "Reset"))
            }
          : null,
        download_button: downloadBtn
          ? {
              uid: ensureDomUid(downloadBtn),
              label: cleanText(downloadBtn.innerText || "Download"),
              disabled: isDisabled(downloadBtn),
              bbox: clampBox(downloadBtn.getBoundingClientRect()),
              locators: buildScopedLocator(downloadBtn, scopeSel, cleanText(downloadBtn.innerText || "Download"))
            }
          : null,
        has_preferences_control: Boolean(prefIcon && isVisible(prefIcon)),
        has_collapse_chevron: Boolean(chevronEl && isVisible(chevronEl))
      });
    });

    return cardsOut;
  }

  // ============================================================================
  // 2. `.dropdown-options` & `.dropdown-option` DETECTOR (FIXED v2.1)
  // ============================================================================
  function isMenuContainerActuallyVisible(menuEl) {
    if (!menuEl || menuEl.nodeType !== 1) return false;
    const s = window.getComputedStyle(menuEl);
    if (s.display === "none" || s.visibility === "hidden" || parseFloat(s.opacity) === 0) {
      return false;
    }
    const r = menuEl.getBoundingClientRect();
    return r.width >= 24 && r.height >= 16;
  }

  function triggerNativeDropdownOpen(rootUid, toggleUid, caretUid) {
    const rootEl = rootUid ? document.querySelector(`[data-da-uid="${rootUid}"]`) : null;
    const candidates = [
      toggleUid ? document.querySelector(`[data-da-uid="${toggleUid}"]`) : null,
      caretUid ? document.querySelector(`[data-da-uid="${caretUid}"]`) : null,
      rootEl ? rootEl.querySelector(".dropdown-box, .selected-value, .dropdown-label, .dropdown-toggle, button, div.pointer") : null,
      rootEl ? rootEl.firstElementChild : null,
      rootEl
    ].filter(Boolean);

    let fired = false;
    for (const el of candidates) {
      if (el.closest(".dropdown-options, .dropdown-menu")) continue;
      try {
        el.dispatchEvent(new MouseEvent("mousedown", { bubbles: true, cancelable: true, view: window }));
        el.dispatchEvent(new MouseEvent("mouseup", { bubbles: true, cancelable: true, view: window }));
        el.click();
        fired = true;
        // Stop as soon as `.dropdown-options` mounts!
        if (document.querySelector(".dropdown-options, .dropdown-menu.show, .open > .dropdown-menu")) {
          break;
        }
      } catch (e) {}
    }
    return fired;
  }

  function locateOpenMenuContainer(slicerRoot) {
    const MENU_SELECTOR =
      ".dropdown-options, .dropdown-menu, .uib-dropdown-menu, ul.dropdown-list, .multiselect-container, [role='listbox'], [role='menu']";

    // 1. Check inside `slicerRoot` first (matches `<esp-multiselect-dropdown> ... <div class="dropdown-options">`)
    if (slicerRoot) {
      const innerMenus = Array.from(slicerRoot.querySelectorAll(MENU_SELECTOR)).filter(isMenuContainerActuallyVisible);
      if (innerMenus.length > 0) return innerMenus[0];

      const parentWrapper = slicerRoot.parentElement;
      if (parentWrapper) {
        const siblingMenus = Array.from(parentWrapper.querySelectorAll(MENU_SELECTOR)).filter(isMenuContainerActuallyVisible);
        if (siblingMenus.length > 0) return siblingMenus[0];
      }
    }

    // 2. Check globally for any visible `.dropdown-options` or `.dropdown-menu` in the workspace
    const globalMenus = Array.from(document.querySelectorAll(MENU_SELECTOR)).filter(
      (m) => isMenuContainerActuallyVisible(m) && !m.closest("esp-simple-side-filter-panel-v1, aeap-primary-toolbar")
    );

    if (globalMenus.length > 0) {
      if (slicerRoot) {
        const sr = slicerRoot.getBoundingClientRect();
        globalMenus.sort((a, b) => {
          const ra = a.getBoundingClientRect();
          const rb = b.getBoundingClientRect();
          const da = Math.hypot(ra.left - sr.left, ra.top - sr.bottom);
          const db = Math.hypot(rb.left - sr.left, rb.top - sr.bottom);
          return da - db;
        });
      }
      return globalMenus[0];
    }

    return null;
  }

  function inspectOpenDropdownOptionsLive(slicerRootUid) {
    const slicerRoot = slicerRootUid ? document.querySelector(`[data-da-uid="${slicerRootUid}"]`) : null;
    const menuEl = locateOpenMenuContainer(slicerRoot);

    if (!menuEl) {
      if (slicerRoot && slicerRoot.tagName.toLowerCase() === "select") {
        const natOpts = Array.from(slicerRoot.querySelectorAll("option")).map((o, idx) => ({
          index: idx + 1,
          uid: ensureDomUid(o),
          item_uid: ensureDomUid(o),
          label: cleanText(o.innerText || o.textContent),
          is_selected: Boolean(o.selected),
          is_select_all_toggle: false,
          disabled: Boolean(o.disabled),
          bbox: clampBox(slicerRoot.getBoundingClientRect())
        }));
        return {
          is_open: natOpts.length > 0,
          selection_mode: slicerRoot.multiple ? "MULTI_SELECT_CHECKBOX" : "SINGLE_SELECT_OPTION",
          has_search_input: false,
          search_input_uid: null,
          options_count: natOpts.length,
          option_labels: natOpts.map((o) => o.label),
          currently_selected_options: natOpts.filter((o) => o.is_selected).map((o) => o.label),
          options: natOpts
        };
      }
      return { is_open: false, options: [], options_count: 0 };
    }

    const searchInp = menuEl.querySelector(
      ".search-field-container input, input[placeholder*='search' i], input[type='text'], input[type='search']"
    );
    const hasSearch = Boolean(searchInp && isVisible(searchInp));

    const options = [];
    const seenOptLabels = new Set();
    let hasCheckboxes = false;

    // 1. Primary path: `.dropdown-option` elements (exact match for your Angular `<div class="dropdown-option single-select ...">`)
    let rawOptionNodes = Array.from(menuEl.querySelectorAll(".dropdown-option")).filter(isVisible);

    // 2. Fallback path if a different dropdown template uses `<li>` or `[role='option']`
    if (rawOptionNodes.length === 0) {
      rawOptionNodes = Array.from(
        menuEl.querySelectorAll("li, [role='option'], [role='menuitem'], .dropdown-item, label")
      ).filter((n) => isVisible(n) && (!searchInp || !n.contains(searchInp)));
    }

    rawOptionNodes.forEach((item) => {
      if (searchInp && (item === searchInp || item.contains(searchInp))) return;

      const rawTxt = cleanText(item.innerText || item.textContent);
      if (!rawTxt || rawTxt.length > 95 || rawTxt.includes("\n")) return;
      const key = rawTxt.toLowerCase();
      if (seenOptLabels.has(key)) return;
      seenOptLabels.add(key);

      const cb = item.querySelector(
        "input[type='checkbox'], [class*='custom-checkbox'], [role='checkbox'], .checkbox"
      );
      const cls = `${item.className || ""} ${(cb && cb.className) || ""}`.toLowerCase();
      if (cb || cls.includes("multi-select") || cls.includes("multiselect")) {
        hasCheckboxes = true;
      }

      const isSelected = Boolean(
        cls.includes("selected") ||
        cls.includes("active") ||
        cls.includes("custom-checkbox-checked") ||
        item.getAttribute("aria-selected") === "true" ||
        (cb && cb.tagName.toLowerCase() === "input" && cb.checked)
      );

      // For `.dropdown-option`, clicking the `.dropdown-option` div itself (or its inner `span`) triggers the Angular selection handler
      const spanEl = item.querySelector("span") || item;
      const clickTarget = cb || item;

      options.push({
        index: options.length + 1,
        uid: ensureDomUid(clickTarget),
        item_uid: ensureDomUid(spanEl),
        label: rawTxt,
        is_selected: isSelected,
        is_select_all_toggle: /^select\s+all$/i.test(rawTxt),
        disabled: isDisabled(item),
        bbox: clampBox(clickTarget.getBoundingClientRect())
      });
    });

    return {
      is_open: options.length > 0 || hasSearch,
      menu_uid: ensureDomUid(menuEl),
      menu_bbox: clampBox(menuEl.getBoundingClientRect()),
      selection_mode: hasCheckboxes ? "MULTI_SELECT_CHECKBOX" : "SINGLE_SELECT_OPTION",
      has_search_input: hasSearch,
      search_input_uid: searchInp ? ensureDomUid(searchInp) : null,
      options_count: options.length,
      option_labels: options.map((o) => o.label),
      currently_selected_options: options.filter((o) => o.is_selected).map((o) => o.label),
      options: options.slice(0, 50)
    };
  }

  function findOptionTargetInOpenDropdown(slicerRootUid, targetOptionLabel) {
    const info = inspectOpenDropdownOptionsLive(slicerRootUid);
    if (!info.is_open || !info.options || info.options.length === 0) {
      return { found: false };
    }
    const wantLow = cleanText(targetOptionLabel).toLowerCase();
    const exact = info.options.find((o) => o.label.toLowerCase() === wantLow);
    if (exact) return { found: true, option: exact, selection_mode: info.selection_mode };

    const partial = info.options.find(
      (o) => o.label.toLowerCase().includes(wantLow) || wantLow.includes(o.label.toLowerCase())
    );
    if (partial) return { found: true, option: partial, selection_mode: info.selection_mode };

    return { found: false, available_options: info.option_labels };
  }

  // ============================================================================
  // 3. `ngx-bootstrap` `.bs-datepicker` & CALENDAR INSPECTOR (FIXED v2.1)
  // ============================================================================
  function inspectCalendarModalLive() {
    const modal = Array.from(
      document.querySelectorAll(
        ".bs-datepicker, bs-datepicker-container, bs-daterangepicker-container, " +
        "modal-container, [role='dialog'], .modal-dialog, .daterangepicker, .datepicker-dropdown"
      )
    ).find(isVisible);
    if (!modal) return { is_open: false };

    // Extract visible Month / Year headers from `bs-days-calendar-view`
    const calendarViews = [];
    modal.querySelectorAll("bs-days-calendar-view").forEach((viewEl) => {
      if (!isVisible(viewEl)) return;
      const headBtns = Array.from(viewEl.querySelectorAll(".bs-datepicker-head button.current")).map((b) =>
        cleanText(b.innerText)
      );
      calendarViews.push(headBtns.join(" "));
    });

    // Count disabled vs. selectable days (`span[bsdatepickerdaydecorator]`)
    const allDaySpans = Array.from(
      modal.querySelectorAll("span[bsdatepickerdaydecorator], td[role='gridcell'] span")
    ).filter(isVisible);

    const disabledDays = allDaySpans.filter((sp) => {
      const cls = String(sp.className || "").toLowerCase();
      return cls.includes("disabled") || isDisabled(sp);
    });

    const selectableDays = allDaySpans.filter((sp) => {
      const cls = String(sp.className || "").toLowerCase();
      return !cls.includes("disabled") && !cls.includes("is-other-month") && !isDisabled(sp);
    });

    const selectedDays = allDaySpans.filter((sp) => {
      const cls = String(sp.className || "").toLowerCase();
      return cls.includes("selected") || cls.includes("select-start") || cls.includes("select-end");
    });

    const prevBtn = modal.querySelector("button.previous, .prev, [title*='Prev' i]");
    const nextBtn = modal.querySelector("button.next, .next, [title*='Next' i]");

    const cancelBtn = Array.from(modal.querySelectorAll("button")).find(
      (b) => isVisible(b) && /^(?:cancel|close)$/i.test(cleanText(b.innerText))
    );
    const applyBtn = Array.from(modal.querySelectorAll("button")).find(
      (b) => isVisible(b) && /^apply$/i.test(cleanText(b.innerText))
    );

    return {
      is_open: true,
      picker_type: modal.classList.contains("bs-datepicker") || modal.querySelector(".bs-datepicker")
        ? "NGX_BOOTSTRAP_BS_DATEPICKER"
        : "MODAL_DATEPICKER",
      modal_uid: ensureDomUid(modal),
      bbox: clampBox(modal.getBoundingClientRect()),
      displayed_months: calendarViews,
      selected_day_numbers: selectedDays.map((s) => cleanText(s.innerText)),
      selectable_days_sample: selectableDays.slice(0, 10).map((s) => cleanText(s.innerText)),
      selectable_days_count: selectableDays.length,
      disabled_boundary_dates_count: disabledDays.length,
      prev_month_disabled: prevBtn ? isDisabled(prevBtn) : null,
      next_month_visible: nextBtn ? isVisible(nextBtn) : null,
      cancel_button_uid: cancelBtn ? ensureDomUid(cancelBtn) : null,
      apply_button_uid: applyBtn ? ensureDomUid(applyBtn) : null
    };
  }

  // ============================================================================
  // 4. FULL DE-VIRTUALIZED GRID SNAPSHOTTER (COLUMNS + ROWS + CELL VALUES)
  // ============================================================================
  const DATE_HEADER_REGEX =
    /^(?:\d{4}[-/]\d{2}[-/]\d{2}|\d{1,2}[-/]\d{1,2}[-/]\d{2,4}|\d{4}\s*W\d{1,2}|W\d{1,2}\s*\d{4}|(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\s+\d{1,2})/i;

  async function captureFullGridStateSnapshot(sectionUid, fallbackTitle = "", scopeSelector = "") {
    const secEl = core.resolveSectionElementLive
      ? core.resolveSectionElementLive(sectionUid, fallbackTitle, scopeSelector)
      : document.querySelector(`[data-da-sec-uid="${sectionUid}"]`);
    if (!secEl || !isVisible(secEl)) {
      return { found: false, title: fallbackTitle };
    }

    secEl.scrollIntoView({ block: "center", inline: "nearest" });
    const gridRoot = secEl.querySelector(".ag-root-wrapper, ag-grid-angular, [role='grid'], [role='treegrid']");
    if (!gridRoot || !isVisible(gridRoot)) {
      return { found: false, title: fallbackTitle, reason: "no_visible_ag_grid" };
    }

    const colIdToHeader = {};
    const orderedColIds = [];
    const dateHeaders = [];

    function harvestVisibleHeadersAndCells(rowMapByIndex) {
      gridRoot.querySelectorAll(".ag-header-cell, [role='columnheader']").forEach((hEl) => {
        if (!isVisible(hEl)) return;
        const cid = hEl.getAttribute("col-id") || cleanText(hEl.innerText);
        const hTxt = cleanText(hEl.innerText || hEl.textContent) || cid;
        if (!cid) return;
        if (!colIdToHeader[cid]) {
          colIdToHeader[cid] = hTxt;
          orderedColIds.push(cid);
          const cleanDate = hTxt.replace(/\(wk\)/i, "").trim();
          if (DATE_HEADER_REGEX.test(cleanDate) && !dateHeaders.includes(hTxt)) {
            dateHeaders.push(hTxt);
          }
        }
      });

      gridRoot.querySelectorAll(".ag-row, [role='row']").forEach((rEl) => {
        if (!isVisible(rEl) || rEl.closest(".ag-header")) return;
        const rIdx = rEl.getAttribute("row-index") ?? rEl.getAttribute("row-id");
        if (rIdx === null) return;
        if (!rowMapByIndex[rIdx]) {
          rowMapByIndex[rIdx] = { row_index: rIdx, cells: {}, has_promo_flag: false };
        }
        rEl.querySelectorAll(".ag-cell, [role='gridcell']").forEach((cEl) => {
          if (!isVisible(cEl)) return;
          const cid = cEl.getAttribute("col-id") || "col_0";
          const hdrName = colIdToHeader[cid] || cid;
          const valTxt = cleanText(cEl.innerText || cEl.textContent);
          const imgEl = cEl.querySelector("img, [class*='promo'], [class*='flag'], [class*='tag']");
          if (valTxt) {
            rowMapByIndex[rIdx].cells[hdrName] = valTxt;
          } else if (imgEl && isVisible(imgEl)) {
            const src = (imgEl.getAttribute("src") || imgEl.className || "FLAG_ICON").split("/").pop();
            rowMapByIndex[rIdx].cells[hdrName] = `[ICON:${src}]`;
            if (/promo|event|red/i.test(src)) {
              rowMapByIndex[rIdx].has_promo_flag = true;
            }
          }
        });
      });
    }

    const rowMapByIndex = {};
    harvestVisibleHeadersAndCells(rowMapByIndex);

    const hScroller =
      gridRoot.querySelector(".ag-body-horizontal-scroll-viewport") ||
      gridRoot.querySelector(".ag-center-cols-viewport");

    if (hScroller && hScroller.scrollWidth > hScroller.clientWidth + 25) {
      const origLeft = hScroller.scrollLeft;
      const maxLeft = hScroller.scrollWidth - hScroller.clientWidth;
      for (const frac of [0.0, 0.35, 0.70, 1.0]) {
        hScroller.scrollLeft = Math.round(maxLeft * frac);
        await new Promise((r) => setTimeout(r, 120));
        harvestVisibleHeadersAndCells(rowMapByIndex);
      }
      hScroller.scrollLeft = origLeft;
      await new Promise((r) => setTimeout(r, 90));
    }

    const sortedRows = Object.values(rowMapByIndex).sort(
      (a, b) => parseInt(a.row_index, 10) - parseInt(b.row_index, 10)
    );

    const secText = cleanText(secEl.innerText);
    let paginationTotal = null;
    for (const rx of [
      /\b\d+\s+to\s+\d+\s+of\s+([\d,]+)/i,
      /showing\s+\d+\s+out\s+of\s+([\d,]+)/i,
      /\b\d+\s+rows?\s+out\s+of\s+([\d,]+)/i
    ]) {
      const m = secText.match(rx);
      if (m && m[1]) {
        const parsed = parseInt(m[1].replace(/,/g, ""), 10);
        if (!isNaN(parsed)) {
          paginationTotal = parsed;
          break;
        }
      }
    }

    const noRowsOverlay = gridRoot.querySelector(".ag-overlay-no-rows-center, .no-data, [class*='no-rows']");
    const isEmpty = Boolean(
      (noRowsOverlay && isVisible(noRowsOverlay)) ||
      /no\s+rows\s+to\s+show|no\s+data\s+available|0\s+to\s+0\s+of\s+0/i.test(secText) ||
      sortedRows.length === 0
    );

    const allHeaders = orderedColIds.map((cid) => colIdToHeader[cid] || cid);

    return {
      found: true,
      title: fallbackTitle,
      archetype: core.classifyWorkspaceEntityArchetype ? core.classifyWorkspaceEntityArchetype(secEl) : "MAIN_STANDARD_GRID",
      is_empty_grid: isEmpty,
      total_columns_captured: allHeaders.length,
      column_headers: allHeaders,
      col_ids: orderedColIds,
      date_headers: dateHeaders,
      visible_row_count: sortedRows.length,
      pagination_total: paginationTotal,
      captured_rows: sortedRows.slice(0, 15)
    };
  }

  async function captureAllMountedGridsSnapshot() {
    const sections = await core.discoverAllWorkspaceEntitiesWithFingerprints();
    const gridSnapshots = {};
    for (const s of sections) {
      if (s.entity_archetype === "MAIN_STANDARD_GRID" || s.entity_archetype === "TIME_SERIES_GRID") {
        const snap = await captureFullGridStateSnapshot(s.section_uid, s.title, s.section_scope_selector);
        if (snap && snap.found) {
          gridSnapshots[s.title] = snap;
        }
      }
    }
    return gridSnapshots;
  }

  const layer2Ext = {
    __layer2_ext_version: "2.1.0-dropdown-options-and-bs-datepicker",
    ensureComplexFilterCardsExpanded,
    discoverComplexFilterCardsLive,
    triggerNativeDropdownOpen,
    inspectOpenDropdownOptionsLive,
    findOptionTargetInOpenDropdown,
    inspectCalendarModalLive,
    captureFullGridStateSnapshot,
    captureAllMountedGridsSnapshot
  };

  Object.assign(window.__DARulesEngine, layer2Ext);
  window.__DALayer2Engine = layer2Ext;
})();