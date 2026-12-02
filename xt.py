#!/usr/bin/env python3
"""
standalone_dom_harvester.py (v6 — Enterprise Multi-Dimension, Complex-Filter & TreeGrid Harvester)
==================================================================================================
Fixes all 6 issues exposed by the WBA Multi-Dimension & Store Details run:

1. Toast & Modal Blocker Dismissal (`closeAnyOpenModalDialogAndToasts`):
   - Automatically dismisses/hides `<esp-toast>` notification banners (e.g., "Please note that a maximum
     of 60000 rows...") so they NEVER intercept pointer events on tabs like `'Promo Details'` or toolbar icons!

2. Pre-Pass Screen Preparation (`prepareScreenBeforeHarvest`):
   - Waits for both `<esp-loader>` AND `ag-Grid` loading overlays (`Loading...`, `.ag-overlay-loading-center`)
     to finish before scanning.
   - If the Left Global Filter Sidebar (`<esp-simple-side-filter-panel-v1>`) is collapsed behind the
     `span.zeb-filter` toggle icon, automatically clicks `span.zeb-filter` to open it as a first-class Section
     (instead of accidentally treating the entire sidebar as a popup of `zeb-filter`!).
   - If any workspace section card (`<esp-grid-container>`, `<esp-card-component>`) is collapsed
     (`span.chevron.collapsed`), expands it before Pass 1 so its inner grid (e.g. `Location Total`) is
     de-virtualized and harvested as a full `data_grid`!

3. 100% Probing of All Dropdowns, Dimension Tabs & Accordions (No False Equivalence Skipping):
   - In v5, `<esp-complex-filter>` had 7 `<esp-multiselect-dropdown>` controls (`Event`, `Ad Location`,
     `Segment`, `Vendor`, `Season`, `Season Category`, `Alerts`), and `totalInClass <= 6` skipped #2-#7!
   - In v6, dropdowns, dimension tabs (`Product`, `Location`, `User`/`Customer`), accordions, and toolbar
     buttons NEVER get skipped by equivalence-class size — 100% of them are probed!
   - Every form control & dropdown automatically prefixes its preceding `<label>` (e.g., `Event: All Events`,
     `Ad Location: All Ad Locations`, `Season: BASIC`, `Season Category: BASIC`, `Alerts: All`).

4. `[role="treegrid"]` Support + Grid-Cell Exclusion from Popup Diffs:
   - Recognizes `[role="treegrid"]` and `<esp-row-dimentional-grid>` as full `data_grid` instances.
   - Excludes `.ag-cell`, `[role="gridcell"]`, `[role="row"]`, and `<esp-toast>` from `diffNewlyVisibleElements`
     so asynchronous grid cell rendering (`695`, `20.67`, `69.7`) NEVER pollutes popup/waterfall diffs!
"""

import os
import re
import json
import time
import asyncio
from datetime import datetime
from pathlib import Path
from typing import Dict, Any, List, Optional
from dotenv import load_dotenv
from playwright.async_api import async_playwright, Page, CDPSession

load_dotenv()
os.environ["NODE_TLS_REJECT_UNAUTHORIZED"] = os.getenv("NODE_TLS_REJECT_UNAUTHORIZED", "0")


HARVESTER_JS = r"""
window.__Harvester = (() => {
  const OVERLAY_ID = '__harvester_som_overlay__';
  if (typeof window.__harvestUidCounter === 'undefined') {
    window.__harvestUidCounter = 1;
  }

  function ensureUid(el) {
    if (!el || el.nodeType !== 1) return null;
    if (!el.hasAttribute('data-harvest-uid')) {
      el.setAttribute('data-harvest-uid', `h_${window.__harvestUidCounter++}`);
    }
    return el.getAttribute('data-harvest-uid');
  }

  function isVisible(el) {
    if (!el || el.nodeType !== 1 || el.id === OVERLAY_ID) return false;
    if (el.closest('esp-loader, .loader-container, esp-toast, .toast-container')) return false;
    const s = window.getComputedStyle(el);
    if (s.display === 'none' || s.visibility === 'hidden' || parseFloat(s.opacity) === 0) return false;
    const r = el.getBoundingClientRect();
    return r.width >= 5 && r.height >= 5;
  }

  function isLoaderVisible() {
    const loaders = document.querySelectorAll(
      'esp-loader, .loader-container, .loader, .spinner, [class*="loading-spinner"], .ag-overlay-loading-center'
    );
    for (const l of Array.from(loaders)) {
      const s = window.getComputedStyle(l);
      if (s.display !== 'none' && s.visibility !== 'hidden' && parseFloat(s.opacity) > 0) {
        const r = l.getBoundingClientRect();
        if (r.width >= 8 && r.height >= 8) return true;
      }
    }
    // Also check if an ag-Grid fullWidth row currently says "Loading"
    const fullWidthRows = document.querySelectorAll('div[name="fullWidth"]');
    for (const fw of Array.from(fullWidthRows)) {
      if (isVisible(fw) && /^loading/i.test((fw.innerText || '').trim())) {
        return true;
      }
    }
    return false;
  }

  function clampBox(r) {
    const vw = Math.max(300, window.innerWidth || 1440);
    const vh = Math.max(300, window.innerHeight || 900);
    const x = Math.max(0, Math.min(vw - 8, Math.round(r.left ?? r.x ?? 0)));
    const y = Math.max(0, Math.min(vh - 8, Math.round(r.top ?? r.y ?? 0)));
    const w = Math.max(8, Math.min(vw - x, Math.round(r.width || 12)));
    const h = Math.max(8, Math.min(vh - y, Math.round(r.height || 12)));
    return { x, y, width: w, height: h };
  }

  function getDirectText(el) {
    if (!el || el.nodeType !== 1) return '';
    let txt = '';
    for (const n of Array.from(el.childNodes || [])) {
      if (n.nodeType === 3 && n.textContent.trim()) {
        txt += n.textContent.trim() + ' ';
      }
    }
    return txt.trim().replace(/\s+/g, ' ');
  }

  // Finds an associated field `<label>` for form inputs and `<esp-multiselect-dropdown>` controls
  function getAssociatedFieldLabel(el) {
    if (!el || el.nodeType !== 1) return '';
    // Check preceding sibling or parent wrapper for a `<label>` or field title
    let curr = el;
    for (let d = 0; d < 3 && curr && curr.parentElement; d++) {
      const parent = curr.parentElement;
      const rParent = parent.getBoundingClientRect();
      if (rParent.width > 380 || rParent.height > 110) break;
      const lblEl = parent.querySelector('label, .field-label, .filter-label');
      if (lblEl && !el.contains(lblEl) && isVisible(lblEl)) {
        const lTxt = (lblEl.innerText || '').trim().replace(/\s+/g, ' ').replace(/\*$/, '').trim();
        if (lTxt && lTxt.length >= 2 && lTxt.length <= 40) return lTxt;
      }
      curr = parent;
    }
    return '';
  }

  function getCleanLabel(el) {
    if (!el || el.nodeType !== 1) return '';
    const direct = getDirectText(el);
    if (direct) return direct.slice(0, 90);

    const attr =
      el.getAttribute('aria-label') ||
      el.getAttribute('title') ||
      el.getAttribute('uib-tooltip') ||
      el.getAttribute('data-tooltip') ||
      el.getAttribute('placeholder') ||
      (el.value !== undefined && typeof el.value === 'string' && el.tagName !== 'LI' ? el.value : '') ||
      '';
    if (String(attr).trim() && String(attr).trim().toLowerCase() !== 'select') {
      return String(attr).trim().slice(0, 90);
    }

    const inner = (el.innerText || '').trim().replace(/\s+/g, ' ');
    if (inner.length > 0 && inner.length <= 65 && el.children.length <= 4) {
      return inner;
    }

    if (el.parentElement && el.parentElement.parentElement) {
      const pTxt = (el.parentElement.parentElement.innerText || '').trim().replace(/\s+/g, ' ');
      const cls = String(el.className || '').toLowerCase();
      if ((cls.includes('checkbox') || cls.includes('slider') || cls.includes('switch')) && pTxt.length > 0 && pTxt.length <= 45) {
        return pTxt;
      }
    }
    return '';
  }

  function getIconAndSemanticHints(el) {
    if (!el || el.nodeType !== 1) return {};
    const hints = {};
    for (const a of ['ng-click', 'ng-model', 'ng-change', 'ng-disabled', 'col-id', 'role', 'type', 'name', 'uib-tooltip', 'title', 'aria-label', 'aria-expanded', 'aria-haspopup', 'data-cdp-listeners']) {
      const v = el.getAttribute(a);
      if (v) hints[a] = v.slice(0, 100);
    }
    const iconEl = el.querySelector('i[class], svg[class], span[class*="icon"], span[class*="zeb-"], span[class*="fa-"], span[class*="ag-icon"]') || el;
    const classes = Array.from(iconEl.classList || []).filter(
      c => !['ng-scope', 'ng-binding', 'ng-isolate-scope', 'ng-star-inserted', 'btn', 'ag-cell', 'ag-row', 'd-flex', 'align-items-center', 'position-relative'].includes(c.toLowerCase())
    );
    if (classes.length) hints.classes = classes.slice(0, 5).join(' ');
    return hints;
  }

  function isDisabled(el) {
    if (!el || el.nodeType !== 1) return false;
    const cls = String(el.className || '').toLowerCase();
    return Boolean(
      el.disabled ||
      el.hasAttribute('disabled') ||
      el.getAttribute('aria-disabled') === 'true' ||
      cls.includes('disabled') ||
      cls.includes('ag-disabled')
    );
  }

  function isDimensionOrSubTabControl(el) {
    if (!el || el.nodeType !== 1) return false;
    const tag = el.tagName.toLowerCase();
    const cls = String(el.className || '').toLowerCase();
    const role = (el.getAttribute('role') || '').toLowerCase();
    if (tag === 'esp-filter-panel-tab') return true;
    if (el.closest('esp-filter-panel-tab')) return true;
    if (role === 'tab' || cls.includes('tab-selected') || cls.includes('tab-container')) return true;
    return false;
  }

  function isAlreadySelectedTab(el) {
    if (!el || el.nodeType !== 1) return false;
    const cls = String(el.className || '').toLowerCase();
    const childSelected = el.querySelector && el.querySelector('.tab-selected, .active');
    const parentTab = el.closest('esp-filter-panel-tab');
    const parentHasSelected = parentTab && parentTab.querySelector('.tab-selected, .active');
    return Boolean(
      cls.includes('tab-selected') ||
      cls.includes('active-tab') ||
      el.getAttribute('aria-selected') === 'true' ||
      childSelected ||
      parentHasSelected
    );
  }

  function isInteractiveNode(el) {
    if (!el || el.nodeType !== 1) return false;
    const tag = el.tagName.toUpperCase();
    const role = (el.getAttribute('role') || '').toLowerCase();
    const style = window.getComputedStyle(el);
    const cdpListeners = el.getAttribute('data-cdp-listeners') || '';
    const cls = String(el.className || '').toLowerCase();

    // Never treat structural grid body containers or outer accordion wrappers as standalone interactive buttons
    if (
      cls.includes('filter-accordion-element') ||
      cls.includes('accordion-container') ||
      cls.includes('ag-pinned-left-cols-container') ||
      cls.includes('ag-center-cols-container') ||
      cls.includes('ag-body-viewport') ||
      ['rowgroup', 'treegrid', 'grid', 'presentation'].includes(role) ||
      el.getAttribute('name') === 'left' ||
      el.getAttribute('name') === 'fullWidth'
    ) {
      return false;
    }

    if (['BUTTON', 'A', 'INPUT', 'SELECT', 'TEXTAREA', 'SUMMARY', 'OPTION', 'ESP-FILTER-PANEL-TAB', 'ESP-MULTISELECT-DROPDOWN'].includes(tag)) return true;
    if (['button', 'tab', 'menuitem', 'option', 'checkbox', 'radio', 'switch', 'combobox', 'textbox', 'treeitem', 'columnheader'].includes(role)) return true;
    if (
      el.hasAttribute('ng-click') ||
      el.hasAttribute('ng-change') ||
      el.hasAttribute('ng-model') ||
      el.hasAttribute('uib-dropdown-toggle') ||
      el.hasAttribute('aria-expanded') ||
      el.hasAttribute('aria-haspopup') ||
      el.hasAttribute('col-id') ||
      cls.includes('accordion-label') ||
      cls.includes('dropdown-label') ||
      cls.includes('dropdown-toggle') ||
      cls.includes('custom-checkbox') ||
      cls.includes('zeb-slider') ||
      cls.includes('togglebutton')
    ) return true;
    if (cdpListeners && /(click|dblclick|contextmenu|mousedown|mouseup|change)/.test(cdpListeners)) return true;

    const r = el.getBoundingClientRect();
    if (style.cursor === 'pointer' && r.width <= 420 && r.height <= 64) {
      const clickableChildCount = Array.from(el.children || []).filter(c => window.getComputedStyle(c).cursor === 'pointer').length;
      if (clickableChildCount <= 2) return true;
    }
    return false;
  }

  function computeRelativeCss(el, stopAtRoot) {
    const parts = [];
    let curr = el;
    while (curr && curr !== document.body && curr !== stopAtRoot && parts.length < 6) {
      let seg = curr.tagName.toLowerCase();
      const stableAttrs = ['col-id', 'role', 'name', 'type', 'aria-label', 'uib-tooltip', 'title', 'placeholder'];
      let attrAdded = false;
      for (const a of stableAttrs) {
        const val = curr.getAttribute(a);
        if (val && val.length < 48 && !val.includes('"') && val.toLowerCase() !== 'select') {
          seg += `[${a}="${val}"]`;
          attrAdded = true;
          break;
        }
      }
      if (!attrAdded) {
        const cls = Array.from(curr.classList || [])
          .filter(c => !/\d+/.test(c) && !['ng-scope', 'ng-binding', 'ng-isolate-scope', 'ng-star-inserted', 'ng-pristine', 'ng-valid', 'active', 'selected', 'hover'].includes(c))
          .slice(0, 2);
        if (cls.length) seg += '.' + cls.join('.');
      }
      if (curr.parentElement) {
        const sibs = Array.from(curr.parentElement.children).filter(c => c.tagName === curr.tagName);
        if (sibs.length > 1) {
          seg += `:nth-of-type(${sibs.indexOf(curr) + 1})`;
        }
      }
      parts.unshift(seg);
      curr = curr.parentElement;
    }
    return parts.join(' > ') || el.tagName.toLowerCase();
  }

  function buildScopedLocatorBundle(el, sectionEl, sectionSelector, cleanLabel) {
    const tag = el.tagName.toLowerCase();
    const role = (el.getAttribute('role') || '').toLowerCase();
    const strategies = [];

    for (const a of ['col-id', 'data-testid', 'aria-label', 'uib-tooltip', 'title', 'placeholder', 'name', 'ng-click', 'ng-model']) {
      const v = el.getAttribute(a);
      if (v && v.length <= 80 && !v.includes('"') && v.toLowerCase() !== 'select') {
        strategies.push({
          kind: `attr_${a}`,
          scoped_css: sectionSelector ? `${sectionSelector} ${tag}[${a}="${v}"]` : `${tag}[${a}="${v}"]`,
          relative_css: `${tag}[${a}="${v}"]`
        });
      }
    }

    const relCss = computeRelativeCss(el, sectionEl || document.body);
    strategies.push({
      kind: 'structural_css',
      scoped_css: sectionSelector ? `${sectionSelector} ${relCss}` : relCss,
      relative_css: relCss
    });

    if (cleanLabel && cleanLabel.length >= 1 && !cleanLabel.startsWith('<') && !cleanLabel.includes('Split Button') && !cleanLabel.includes(':')) {
      const safeTxt = cleanLabel.replace(/"/g, '\\"');
      if (role || ['button', 'a', 'option', 'tab', 'th', 'label', 'span', 'div'].includes(tag)) {
        strategies.push({
          kind: 'role_or_text',
          playwright_expr: sectionSelector
            ? `page.locator(${JSON.stringify(sectionSelector)}).getByText(${JSON.stringify(cleanLabel)}, { exact: true }).first()`
            : `page.getByText(${JSON.stringify(cleanLabel)}, { exact: true }).first()`,
          xpath: `//${tag}[normalize-space(.)="${safeTxt}"]`
        });
      }
    }

    return {
      section_scope_selector: sectionSelector || 'body',
      primary_locator: strategies[0]?.scoped_css || strategies[0]?.playwright_expr || relCss,
      fallback_strategies: strategies,
      bounding_box: clampBox(el.getBoundingClientRect())
    };
  }

  function deduplicateCompositeControls(rawList) {
    const deduplicated = [];

    for (const item of rawList) {
      const el = item._el;
      const cls = String(el.className || '').toLowerCase();

      if (el.tagName === 'DIV' && (cls.includes('multiselect-dropdown') || cls === 'ng-star-inserted')) {
        const innerLabel = el.querySelector('.dropdown-label, .accordion-label, button, input');
        if (innerLabel && rawList.some(other => other._el === innerLabel)) {
          continue;
        }
      }

      const enclosingParent = deduplicated.find(parent => {
        if (!parent._el.contains(el) || parent._el === el) return false;
        if (el.tagName === 'BUTTON' && parent._el.tagName === 'BUTTON') return false;
        if (el.tagName === 'ESP-FILTER-PANEL-TAB' || parent._el.tagName === 'ESP-FILTER-PANEL-TAB') {
          return parent._el.closest('esp-filter-panel-tab') === el.closest('esp-filter-panel-tab');
        }
        if (el.tagName === 'INPUT') return false;
        const pRect = parent.locators.bounding_box;
        return pRect.height <= 64;
      });

      if (enclosingParent) {
        if (item.verbatim_text && (!enclosingParent.verbatim_text || enclosingParent.label.includes('-'))) {
          enclosingParent.verbatim_text = item.verbatim_text;
          enclosingParent.label = item.field_prefix
            ? `${item.field_prefix}: ${item.verbatim_text}`
            : item.verbatim_text;
        }
        const childHasClick = (item.semantic_hints?.['data-cdp-listeners'] || '').includes('click') ||
                              cls.includes('accordion-label') || cls.includes('dropdown-label');
        const parentHasClick = (enclosingParent.semantic_hints?.['data-cdp-listeners'] || '').includes('click');
        if (childHasClick && !parentHasClick) {
          enclosingParent.uid = item.uid;
          enclosingParent.locators = item.locators;
          enclosingParent.semantic_hints = { ...enclosingParent.semantic_hints, ...item.semantic_hints };
        }
        continue;
      }

      deduplicated.push(item);
    }

    return deduplicated.map(it => {
      const copy = { ...it };
      delete copy._el;
      return copy;
    });
  }

  function foldHighCardinalityPopupControls(controls) {
    if (controls.length <= 10) {
      return {
        total_raw_controls: controls.length,
        folded_equivalence_summary: null,
        controls
      };
    }

    const specialControls = [];
    const regularOptions = [];

    for (const c of controls) {
      const lbl = (c.label || '').trim().toLowerCase();
      if (
        (c.tag === 'input' && ['text', 'search'].includes(c.input_type)) ||
        /^(select all|all|clear|reset|apply|save|cancel|search)/i.test(lbl)
      ) {
        specialControls.push(c);
      } else {
        regularOptions.push(c);
      }
    }

    if (regularOptions.length <= 8) {
      return {
        total_raw_controls: controls.length,
        folded_equivalence_summary: null,
        controls
      };
    }

    const keptRegular = [
      ...regularOptions.slice(0, 4),
      regularOptions[regularOptions.length - 1]
    ];

    return {
      total_raw_controls: controls.length,
      folded_equivalence_summary: {
        total_options_in_list: regularOptions.length,
        sample_option_labels: regularOptions.slice(0, 20).map(o => o.label),
        note: `Folded ${regularOptions.length} homogeneous options into 5 boundary samples.`
      },
      controls: [...specialControls, ...keptRegular]
    };
  }

  // =====================================================================
  // PRE-PASS SCREEN PREPARATION:
  // 1. Opens Left Global Filter Sidebar if collapsed behind `span.zeb-filter`
  // 2. Expands any collapsed workspace section cards (`span.chevron.collapsed`)
  // =====================================================================
  function prepareScreenBeforeHarvest() {
    const actionsTaken = [];

    // 1. If `<esp-simple-side-filter-panel-v1>` is not visible, check if `span.zeb-filter` toggle icon is visible
    const filterPanel = document.querySelector('esp-simple-side-filter-panel-v1');
    if (!filterPanel || !isVisible(filterPanel)) {
      const filterToggle = document.querySelector('aeap-simple-active-toolbar span.zeb-filter, .filter-toggle-icon span.zeb-filter');
      if (filterToggle && isVisible(filterToggle)) {
        try {
          filterToggle.click();
          actionsTaken.push('Opened collapsed Global Filter Sidebar');
        } catch (e) {}
      }
    }

    // 2. If any workspace card (`esp-card-component`, `esp-grid-container`) has a collapsed header chevron, click to expand it!
    document.querySelectorAll('esp-card-component span.chevron.collapsed, esp-grid-container span.chevron.collapsed').forEach(ch => {
      if (isVisible(ch)) {
        try {
          ch.click();
          actionsTaken.push('Expanded collapsed workspace section card');
        } catch (e) {}
      }
    });

    return actionsTaken;
  }

  // =====================================================================
  // 1. NON-DESTRUCTIVE DE-VIRTUALIZATION OF AG-GRID & TREEGRID CONTAINERS
  // =====================================================================
  async function extractDeVirtualizedAgGrid(gridRootEl, sectionSelector) {
    const headersMap = new Map();
    const rowsMap = new Map();
    const footerRowsMap = new Map();
    const sampleCellArchetypes = new Map();

    function scanVisibleGridDom() {
      const hCells = gridRootEl.querySelectorAll('[role="columnheader"], .ag-header-cell, th');
      hCells.forEach(hEl => {
        if (!isVisible(hEl)) return;
        const hUid = ensureUid(hEl);
        const colId = hEl.getAttribute('col-id') || hEl.getAttribute('data-field') || '';
        const text = (hEl.innerText || '').trim().replace(/\s+/g, ' ').slice(0, 65);
        const key = colId || text;
        if (!key) return;

        const pinnedZone = hEl.closest('.ag-pinned-left-header')
          ? 'pinned-left'
          : (hEl.closest('.ag-pinned-right-header') ? 'pinned-right' : 'center');

        const sortAsc = hEl.querySelector('.ag-sort-ascending-icon:not(.ag-hidden), [class*="sort-asc"]:not(.ng-hide)');
        const sortDesc = hEl.querySelector('.ag-sort-descending-icon:not(.ag-hidden), [class*="sort-desc"]:not(.ng-hide)');
        const filterIcon = hEl.querySelector('.ag-header-cell-menu-button, .ag-floating-filter-button, [class*="filter"], .ag-icon-filter, .ag-icon-menu, i, svg');
        const selectAllCb = hEl.querySelector('input[type="checkbox"], [role="checkbox"], .ag-header-select-all');

        if (!headersMap.has(key)) {
          headersMap.set(key, {
            uid: hUid,
            col_id: colId,
            verbatim_header: text || colId,
            pinned_zone: pinnedZone,
            sort_state: sortAsc ? 'asc' : (sortDesc ? 'desc' : 'none'),
            has_filter_menu_icon: Boolean(filterIcon),
            filter_icon_uid: filterIcon ? ensureUid(filterIcon) : null,
            has_header_checkbox: Boolean(selectAllCb),
            header_checkbox_uid: selectAllCb ? ensureUid(selectAllCb) : null,
            locators: buildScopedLocatorBundle(hEl, gridRootEl, sectionSelector, text)
          });
        }
      });

      const rowEls = gridRootEl.querySelectorAll('[role="row"], .ag-row, tbody tr, tfoot tr');
      rowEls.forEach(rEl => {
        if (!isVisible(rEl)) return;
        const cells = rEl.querySelectorAll('[role="gridcell"], .ag-cell, td');
        if (cells.length === 0) return;

        const isFooter =
          rEl.closest('.ag-floating-bottom') !== null ||
          rEl.closest('tfoot') !== null ||
          String(rEl.className || '').toLowerCase().includes('footer');

        const rowKey =
          rEl.getAttribute('row-id') ||
          rEl.getAttribute('row-index') ||
          `y_${Math.round(rEl.getBoundingClientRect().top / 10)}`;

        const targetMap = isFooter ? footerRowsMap : rowsMap;
        if (!targetMap.has(rowKey)) {
          targetMap.set(rowKey, {
            row_key: rowKey,
            row_uid: ensureUid(rEl),
            is_footer: isFooter,
            has_tree_expander: false,
            tree_expander_uid: null,
            has_row_selector: false,
            row_selector_uid: null,
            cells: {}
          });
        }
        const rowObj = targetMap.get(rowKey);

        cells.forEach(cEl => {
          if (!isVisible(cEl)) return;
          const cUid = ensureUid(cEl);
          const colId = cEl.getAttribute('col-id') || cEl.getAttribute('data-field') || `col_${Math.round(cEl.getBoundingClientRect().left)}`;
          const hdrMatch = headersMap.get(colId);
          const colLabel = hdrMatch ? hdrMatch.verbatim_header : colId;

          const inp = cEl.querySelector('input:not([type="checkbox"]):not([type="radio"]), select, textarea');
          const val = inp && inp.value !== undefined
            ? String(inp.value).trim()
            : (cEl.innerText || '').trim().replace(/\s+/g, ' ').slice(0, 70);

          const expander = cEl.querySelector('.ag-group-contracted, .ag-group-expanded, [class*="tree-expander"], [class*="chevron"]');
          if (expander && isVisible(expander)) {
            rowObj.has_tree_expander = true;
            rowObj.tree_expander_uid = ensureUid(expander);
          }

          const rowSel = cEl.querySelector('input[type="checkbox"], input[type="radio"], [role="checkbox"], [role="radio"], .ag-selection-checkbox');
          if (rowSel && isVisible(rowSel)) {
            rowObj.has_row_selector = true;
            rowObj.row_selector_uid = ensureUid(rowSel);
          }

          const style = window.getComputedStyle(cEl);
          const bg = style.backgroundColor || '';
          const cls = String(cEl.className || '').toLowerCase();
          let editability = 'standard';
          if (cls.includes('editable') || cls.includes('override') || inp) {
            editability = 'editable';
          } else if (cls.includes('readonly') || cls.includes('disabled') || cls.includes('locked')) {
            editability = 'locked_readonly';
          } else {
            const m = bg.match(/rgba?\((\d+),\s*(\d+),\s*(\d+)/);
            if (m) {
              const [_, r, g, b] = m.map(Number);
              if (b > r + 12 && b > 200) editability = 'editable_highlighted';
              else if (Math.abs(r - b) <= 6 && r >= 210 && r <= 246) editability = 'locked_shaded';
            }
          }

          rowObj.cells[colLabel] = {
            value: val,
            col_id: colId,
            cell_uid: cUid,
            editability
          };

          const archKey = `${colId}|${editability}`;
          if (!isFooter && !sampleCellArchetypes.has(archKey)) {
            sampleCellArchetypes.set(archKey, {
              archetype_key: archKey,
              col_id: colId,
              column_header: colLabel,
              editability,
              sample_value: val,
              cell_uid: cUid,
              locators: buildScopedLocatorBundle(cEl, gridRootEl, sectionSelector, val)
            });
          }
        });
      });
    }

    scanVisibleGridDom();

    const hViewport = gridRootEl.querySelector('.ag-center-cols-viewport, .ag-body-horizontal-scroll-viewport');
    if (hViewport && hViewport.scrollWidth > hViewport.clientWidth + 30) {
      const origLeft = hViewport.scrollLeft;
      const maxLeft = hViewport.scrollWidth - hViewport.clientWidth;
      const stepPx = Math.max(300, Math.floor(hViewport.clientWidth * 0.75));
      for (let pos = stepPx; pos <= maxLeft + stepPx; pos += stepPx) {
        hViewport.scrollLeft = Math.min(maxLeft, pos);
        await new Promise(r => setTimeout(r, 120));
        scanVisibleGridDom();
        if (hViewport.scrollLeft >= maxLeft) break;
      }
      hViewport.scrollLeft = origLeft;
      await new Promise(r => setTimeout(r, 90));
    }

    return {
      total_columns_discovered: headersMap.size,
      columns: Array.from(headersMap.values()),
      stitched_rows_sample: Array.from(rowsMap.values()).slice(0, 12),
      total_stitched_rows_sampled: rowsMap.size,
      footer_summary_rows: Array.from(footerRowsMap.values()),
      representative_cell_archetypes: Array.from(sampleCellArchetypes.values()).slice(0, 8)
    };
  }

  // =====================================================================
  // 2. SEMANTIC SECTION DISCOVERY
  // =====================================================================
  function inferSectionTitle(secEl, fallbackTitle) {
    // Check explicit card title containers first (`.title`, `.card-title`, `h1..h5`)
    const titleCandidates = secEl.querySelectorAll('div.title, .card-title, .panel-title, h1, h2, h3, h4, h5, [class*="header-title"]');
    for (const tc of Array.from(titleCandidates)) {
      if (!isVisible(tc)) continue;
      // Extract direct text or first non-button span text inside `tc`
      for (const ch of Array.from(tc.querySelectorAll('span, label, div, h1, h2, h3, h4'))) {
        if (ch.closest('button, esp-multiselect-dropdown, .float-right')) continue;
        const d = getDirectText(ch);
        if (d && d.length >= 2 && d.length <= 55) return d;
      }
      const dTc = getDirectText(tc);
      if (dTc && dTc.length >= 2 && dTc.length <= 55) return dTc;
    }
    return fallbackTitle;
  }

  function discoverMajorSections() {
    const vw = window.innerWidth || 1440;
    const vh = window.innerHeight || 900;
    const vpArea = vw * vh;
    const candidates = [];

    function addCandidate(el, kind, titleFallback) {
      if (!el || !isVisible(el) || el === document.body || el === document.documentElement) return;
      if (el.closest('modal-container, [role="dialog"], esp-toast')) return;
      const r = el.getBoundingClientRect();
      if (r.width < 80 || r.height < 28) return;
      if (r.width > vw * 0.94 && r.height > vh * 0.90) return;
      candidates.push({ el, kind, titleFallback, rect: clampBox(r), area: r.width * r.height });
    }

    document.querySelectorAll('header, nav, [role="tablist"], .nav-tabs, [class*="navbar"], [class*="tab-bar"]').forEach(el => {
      const r = el.getBoundingClientRect();
      if (r.top < 130 && r.height <= 110 && r.width >= 250) {
        addCandidate(el, 'NAVIGATION_BAR', 'Top Navigation / Workspace Tabs');
      }
    });

    document.querySelectorAll('*').forEach(el => {
      if (!isVisible(el)) return;
      const tag = el.tagName.toLowerCase();
      const hasCustomTag = tag.includes('-');
      const hasController = el.hasAttribute('ng-controller') || el.hasAttribute('ui-view');
      if (hasCustomTag || hasController) {
        const r = el.getBoundingClientRect();
        if (r.width >= 180 && r.height >= 45 && !(r.width > vw * 0.92 && r.height > vh * 0.88)) {
          addCandidate(el, 'CUSTOM_COMPONENT_SECTION', `<${tag}>`);
        }
      }
    });

    document.querySelectorAll('aside, [class*="sidebar"], [class*="filter-panel"], [class*="left-panel"], [class*="drawer"], .card, .panel, [class*="card-container"], [class*="section-container"]').forEach(el => {
      addCandidate(el, 'WORKSPACE_PANEL_OR_CARD', 'Workspace Panel');
    });

    const pruned = [];
    candidates.sort((a, b) => (Math.abs(a.rect.y - b.rect.y) > 15 ? a.rect.y - b.rect.y : a.rect.x - b.rect.x));

    for (const cand of candidates) {
      const duplicate = pruned.find(existing => {
        const ix1 = Math.max(cand.rect.x, existing.rect.x);
        const iy1 = Math.max(cand.rect.y, existing.rect.y);
        const ix2 = Math.min(cand.rect.x + cand.rect.width, existing.rect.x + existing.rect.width);
        const iy2 = Math.min(cand.rect.y + cand.rect.height, existing.rect.y + existing.rect.height);
        const inter = Math.max(0, ix2 - ix1) * Math.max(0, iy2 - iy1);
        const union = cand.area + existing.area - inter;
        return union > 0 && (inter / union) > 0.78;
      });
      if (duplicate) continue;

      const childSectionsCount = candidates.filter(
        other => other !== cand && cand.el.contains(other.el) && other.area < cand.area * 0.75 && other.rect.height >= 60
      ).length;
      if (childSectionsCount >= 2) continue;

      pruned.push(cand);
    }

    const finalSections = pruned.filter(cand => {
      const parentSec = pruned.find(other => other !== cand && other.el.contains(cand.el));
      return !parentSec;
    });

    return finalSections.map((sec, idx) => {
      const sId = `S${idx + 1}`;
      const uid = ensureUid(sec.el);
      const title = inferSectionTitle(sec.el, sec.titleFallback);
      return {
        section_id: sId,
        dom_uid: uid,
        tag: sec.el.tagName.toLowerCase(),
        section_kind: sec.kind,
        title,
        section_selector: computeRelativeCss(sec.el, document.body),
        bbox: sec.rect,
        _el: sec.el
      };
    });
  }

  function extractSectionControlsAndContext(rootEl, secId, secBbox, secSelector) {
    const staticContext = [];
    const seenStatic = new Set();
    rootEl.querySelectorAll('*').forEach(el => {
      if (!isVisible(el) || isInteractiveNode(el)) return;
      if (el.closest('[role="gridcell"], .ag-cell')) return;
      const txt = getDirectText(el);
      if (!txt || txt.length < 2 || txt.length > 140) return;
      if (seenStatic.has(txt)) return;
      seenStatic.add(txt);
      staticContext.push({
        uid: ensureUid(el),
        tag: el.tagName.toLowerCase(),
        text: txt,
        bbox: clampBox(el.getBoundingClientRect())
      });
    });

    const rawInteractive = [];
    const seenPositions = new Set();

    rootEl.querySelectorAll('*').forEach(el => {
      if (!isVisible(el)) return;
      if (!isInteractiveNode(el)) return;

      const role = (el.getAttribute('role') || '').toLowerCase();
      if (role === 'gridcell' || el.classList.contains('ag-cell') || el.closest('.ag-cell, [role="gridcell"]')) return;

      const r = el.getBoundingClientRect();
      if (r.width > secBbox.width * 0.96 && r.height > 85 && el.children.length > 2) return;

      const cleanLabel = getCleanLabel(el);
      const fieldPrefix = getAssociatedFieldLabel(el);
      const hints = getIconAndSemanticHints(el);
      const clsStr = String(el.className || '').toLowerCase();

      let displayLabel = cleanLabel || hints['uib-tooltip'] || hints['aria-label'] || hints['title'];
      if (!displayLabel || displayLabel === 'Split Button!') {
        if (clsStr.includes('dropdown-toggle-split')) displayLabel = 'Split Dropdown Caret (▾)';
        else if (clsStr.includes('zeb-search') || clsStr.includes('search-button')) displayLabel = 'Search Icon Button';
        else displayLabel = hints['ng-click'] || hints.classes || `<${el.tagName.toLowerCase()}>`;
      }

      // Attach field prefix (e.g. `Season: BASIC`, `Season Category: BASIC`, `Alerts: All`) so form dropdowns are 100% distinct!
      if (fieldPrefix && displayLabel && !displayLabel.toLowerCase().startsWith(fieldPrefix.toLowerCase())) {
        displayLabel = `${fieldPrefix}: ${displayLabel}`;
      }

      const posKey = `${Math.round(r.top / 5)}_${Math.round(r.left / 5)}_${displayLabel.slice(0, 24)}`;
      if (seenPositions.has(posKey)) return;
      seenPositions.add(posKey);

      const uid = ensureUid(el);
      const relY = r.top - secBbox.y;
      let subzone = 'BODY_CONTROLS';
      if (isDimensionOrSubTabControl(el) && secId !== 'S1') {
        subzone = 'DIMENSION_OR_VIEW_TABS';
      } else if (el.closest('[role="columnheader"], .ag-header-cell, th')) {
        subzone = 'GRID_COLUMN_HEADERS';
      } else if (el.closest('[class*="paging"], [class*="pagination"]')) {
        subzone = 'PAGINATION_BAR';
      } else if (relY <= 60) {
        subzone = 'HEADER_AND_TOOLBAR';
      } else if (secBbox.height > 180 && relY >= secBbox.height - 95) {
        subzone = 'FOOTER_ACTION_BAR';
      }

      const locBundle = buildScopedLocatorBundle(el, rootEl, secSelector, cleanLabel);
      const structStrat = locBundle.fallback_strategies.find(s => s.kind === 'structural_css') || {};
      const templateSig = (structStrat.relative_css || el.tagName.toLowerCase()).replace(/:nth-of-type\(\d+\)/g, '');

      rawInteractive.push({
        _el: el,
        uid,
        subzone,
        tag: el.tagName.toLowerCase(),
        role,
        input_type: el.getAttribute('type') || '',
        field_prefix: fieldPrefix,
        label: displayLabel,
        verbatim_text: cleanLabel,
        disabled: isDisabled(el),
        is_dimension_tab: (subzone === 'DIMENSION_OR_VIEW_TABS'),
        is_already_selected_tab: isAlreadySelectedTab(el),
        checked: Boolean(el.checked || el.getAttribute('aria-checked') === 'true' || clsStr.includes('checkbox-checked')),
        current_value: el.value !== undefined ? String(el.value).slice(0, 60) : '',
        semantic_hints: hints,
        template_signature: `${templateSig}|${el.tagName.toLowerCase()}|${role}`,
        locators: locBundle,
        spawned_popups: []
      });
    });

    const dedupedInteractive = deduplicateCompositeControls(rawInteractive);
    dedupedInteractive.forEach((ctrl, idx) => {
      ctrl.hierarchical_id = `${secId}.${idx + 1}`;
      // NEVER skip dropdowns, dimension tabs, accordions, or buttons via equivalence-class size!
      ctrl.should_speculative_probe = true;
    });

    return {
      static_context: staticContext.slice(0, 40),
      deduped_controls: dedupedInteractive,
      subzones: {
        HEADER_AND_TOOLBAR: dedupedInteractive.filter(c => c.subzone === 'HEADER_AND_TOOLBAR'),
        DIMENSION_OR_VIEW_TABS: dedupedInteractive.filter(c => c.subzone === 'DIMENSION_OR_VIEW_TABS'),
        BODY_CONTROLS: dedupedInteractive.filter(c => c.subzone === 'BODY_CONTROLS'),
        GRID_COLUMN_HEADERS: dedupedInteractive.filter(c => c.subzone === 'GRID_COLUMN_HEADERS'),
        PAGINATION_BAR: dedupedInteractive.filter(c => c.subzone === 'PAGINATION_BAR'),
        FOOTER_ACTION_BAR: dedupedInteractive.filter(c => c.subzone === 'FOOTER_ACTION_BAR')
      }
    };
  }

  function rescanSectionBodyControls(sectionUid, secId, secSelector) {
    const rootEl = document.querySelector(`[data-harvest-uid="${sectionUid}"]`) ||
                   (secSelector ? document.querySelector(secSelector) : null);
    if (!rootEl || !isVisible(rootEl)) return [];
    const r = clampBox(rootEl.getBoundingClientRect());
    const extracted = extractSectionControlsAndContext(rootEl, secId, r, secSelector);
    return extracted.subzones.BODY_CONTROLS || [];
  }

  // =====================================================================
  // 3. HIERARCHICAL AST BUILDER INSIDE EACH SECTION
  // =====================================================================
  async function buildFullPageHierarchy() {
    clearOverlay();
    const sectionsMeta = discoverMajorSections();
    const claimedElements = new Set();
    const sectionTrees = [];

    for (const sec of sectionsMeta) {
      const rootEl = sec._el;
      claimedElements.add(rootEl);
      rootEl.querySelectorAll('*').forEach(d => claimedElements.add(d));

      // Include `[role="treegrid"]`, `.ag-root`, and `<esp-row-dimentional-grid>` so TreeGrids are 100% captured!
      const gridSelector = '.ag-root-wrapper, .ag-root, [role="grid"], [role="treegrid"], esp-row-dimentional-grid, table';
      const gridEl = rootEl.querySelector(gridSelector) || (rootEl.matches(gridSelector) ? rootEl : null);
      let gridData = null;
      if (gridEl && isVisible(gridEl)) {
        gridData = await extractDeVirtualizedAgGrid(gridEl, sec.section_selector);
      }

      const extracted = extractSectionControlsAndContext(rootEl, sec.section_id, sec.bbox, sec.section_selector);

      sectionTrees.push({
        section_id: sec.section_id,
        dom_uid: sec.dom_uid,
        title: sec.title,
        section_kind: sec.section_kind,
        tag: sec.tag,
        section_selector: sec.section_selector,
        bbox: sec.bbox,
        static_context: extracted.static_context,
        data_grid: gridData,
        subzones: extracted.subzones,
        dimension_tab_states: {},
        all_controls_count: extracted.deduped_controls.length
      });
    }

    const unclaimedControls = [];
    document.querySelectorAll('*').forEach(el => {
      if (claimedElements.has(el) || !isVisible(el) || !isInteractiveNode(el)) return;
      const lbl = getCleanLabel(el);
      const hints = getIconAndSemanticHints(el);
      if (!lbl && Object.keys(hints).length === 0) return;
      unclaimedControls.push({
        uid: ensureUid(el),
        tag: el.tagName.toLowerCase(),
        label: lbl || hints.classes || `<${el.tagName.toLowerCase()}>`,
        hints,
        locators: buildScopedLocatorBundle(el, document.body, 'body', lbl)
      });
    });

    return {
      url: window.location.href,
      title: document.title,
      viewport: { width: window.innerWidth || 1440, height: window.innerHeight || 900 },
      sections: sectionTrees,
      downstream_mounted_sections: [],
      unclaimed_interactive_controls: unclaimedControls.slice(0, 40)
    };
  }

  // =====================================================================
  // 4. SEMANTIC SIGNATURE + UID SNAPSHOT DIFF (EXCLUDES GRID CELLS & TOASTS!)
  // =====================================================================
  function computeElementSignature(el) {
    const lbl = getCleanLabel(el);
    const r = el.getBoundingClientRect();
    const xBand = Math.round(r.left / 45);
    return `${el.tagName.toLowerCase()}|${lbl}|x${xBand}`;
  }

  function snapshotVisibleState() {
    const uids = [];
    const sigs = [];
    document.querySelectorAll('*').forEach(el => {
      if (isVisible(el)) {
        uids.push(ensureUid(el));
        sigs.push(computeElementSignature(el));
      }
    });
    return { uids, sigs };
  }

  function diffNewlyVisibleElements(beforeState) {
    const beforeUids = new Set((beforeState && beforeState.uids) || []);
    const beforeSigs = new Set((beforeState && beforeState.sigs) || []);
    const newEls = [];

    document.querySelectorAll('*').forEach(el => {
      if (!isVisible(el)) return;
      // NEVER include background ag-Grid data rows/cells, loaders, or toast banners in popup/waterfall diffs!
      if (el.closest('esp-loader, .loader-container, esp-toast, .toast-container, .ag-cell, [role="gridcell"], .ag-center-cols-container, .ag-pinned-left-cols-container')) {
        return;
      }
      const uid = ensureUid(el);
      const sig = computeElementSignature(el);
      if (!beforeUids.has(uid) && !beforeSigs.has(sig)) {
        const r = el.getBoundingClientRect();
        if (r.width >= 10 && r.height >= 10 && r.width <= (window.innerWidth || 1440) * 0.96) {
          newEls.push(el);
        }
      }
    });

    if (newEls.length === 0) return { detected: false };

    const rootContainers = newEls.filter(el => !newEls.some(other => other !== el && other.contains(el)));
    const mainRoot = rootContainers.sort((a, b) => {
      const ra = a.getBoundingClientRect();
      const rb = b.getBoundingClientRect();
      return (rb.width * rb.height) - (ra.width * ra.height);
    })[0] || newEls[0];

    const pUid = ensureUid(mainRoot);
    const pRect = clampBox(mainRoot.getBoundingClientRect());
    const pStyle = window.getComputedStyle(mainRoot);
    const isModalDialog = Boolean(mainRoot.closest('modal-container, [role="dialog"]') || mainRoot.matches('modal-container, [role="dialog"]'));
    const isFloatingOverlay =
      isModalDialog ||
      pStyle.position === 'fixed' ||
      pStyle.position === 'absolute' ||
      (parseInt(pStyle.zIndex, 10) || 0) >= 10 ||
      ['dialog', 'menu', 'listbox', 'tree', 'tooltip'].includes((mainRoot.getAttribute('role') || '').toLowerCase()) ||
      String(mainRoot.className || '').toLowerCase().includes('dropdown-menu');

    const popupSelector = computeRelativeCss(mainRoot, document.body);
    const rawControls = [];
    const staticTexts = [];
    const seenKeys = new Set();

    newEls.forEach(el => {
      const lbl = getCleanLabel(el);
      const hints = getIconAndSemanticHints(el);
      const clsStr = String(el.className || '').toLowerCase();

      if (isInteractiveNode(el)) {
        const r = el.getBoundingClientRect();
        const key = `${Math.round(r.top / 5)}_${Math.round(r.left / 5)}_${(lbl || '').slice(0, 24)}`;
        if (seenKeys.has(key)) return;
        seenKeys.add(key);

        rawControls.push({
          _el: el,
          uid: ensureUid(el),
          tag: el.tagName.toLowerCase(),
          role: (el.getAttribute('role') || '').toLowerCase(),
          input_type: el.getAttribute('type') || '',
          label: lbl || hints['placeholder'] || hints['aria-label'] || hints.classes || `<${el.tagName.toLowerCase()}>`,
          verbatim_text: lbl,
          checked: Boolean(el.checked || el.getAttribute('aria-checked') === 'true' || clsStr.includes('checkbox-checked')),
          disabled: isDisabled(el),
          locators: buildScopedLocatorBundle(el, mainRoot, popupSelector, lbl),
          spawned_children: []
        });
      } else {
        const dTxt = getDirectText(el);
        if (dTxt && dTxt.length >= 2 && dTxt !== 'Loading...' && !staticTexts.includes(dTxt)) {
          staticTexts.push(dTxt);
        }
      }
    });

    const dedupedControls = deduplicateCompositeControls(rawControls);
    const folded = foldHighCardinalityPopupControls(dedupedControls);

    let minX = pRect.x, minY = pRect.y, maxX = pRect.x + pRect.width, maxY = pRect.y + pRect.height;
    newEls.forEach(el => {
      const r = clampBox(el.getBoundingClientRect());
      minX = Math.min(minX, r.x);
      minY = Math.min(minY, r.y);
      maxX = Math.max(maxX, r.x + r.width);
      maxY = Math.max(maxY, r.y + r.height);
    });
    const unionBox = { x: minX, y: minY, width: Math.max(20, maxX - minX), height: Math.max(20, maxY - minY) };

    return {
      detected: folded.controls.length > 0 || staticTexts.length > 0,
      popup_uid: pUid,
      popup_tag: mainRoot.tagName.toLowerCase(),
      popup_kind: isModalDialog
        ? 'MODAL_DIALOG'
        : (isFloatingOverlay ? 'FLOATING_POPUP_OR_DROPDOWN' : 'INLINE_ACCORDION_OR_WATERFALL'),
      popup_selector: popupSelector,
      bbox: unionBox,
      total_raw_controls_count: folded.total_raw_controls,
      folded_equivalence_summary: folded.folded_equivalence_summary,
      static_texts: staticTexts.slice(0, 35),
      interactive_controls: folded.controls.slice(0, 60)
    };
  }

  function resolveAndClickControl(uid, label, locators) {
    let el = uid ? document.querySelector(`[data-harvest-uid="${uid}"]`) : null;

    if ((!el || !isVisible(el)) && locators) {
      for (const strat of (locators.fallback_strategies || [])) {
        if (strat.scoped_css) {
          try {
            const cand = document.querySelector(strat.scoped_css);
            if (cand && isVisible(cand)) {
              el = cand;
              break;
            }
          } catch (e) {}
        }
      }
    }

    if ((!el || !isVisible(el)) && label && !label.startsWith('<')) {
      const cleanSearchLabel = label.includes(':') ? label.split(':').slice(-1)[0].trim() : label.trim();
      const scopeRoot = (locators && locators.section_scope_selector && locators.section_scope_selector !== 'body')
        ? document.querySelector(locators.section_scope_selector) || document
        : document;
      const targetLower = cleanSearchLabel.toLowerCase();
      scopeRoot.querySelectorAll('*').forEach(cand => {
        if (el || !isVisible(cand)) return;
        if (getCleanLabel(cand).trim().toLowerCase() === targetLower) {
          el = cand;
        }
      });
    }

    if (!el || !isVisible(el)) return { found: false };
    if (uid) el.setAttribute('data-harvest-uid', uid);
    el.scrollIntoView({ block: 'nearest', inline: 'nearest' });

    const clickTarget = el.querySelector('.accordion-label, .dropdown-label, .zeb-add, .dropdown-caret, .tab-container') || el;
    try {
      clickTarget.click();
      return { found: true, bbox: clampBox(el.getBoundingClientRect()) };
    } catch (e) {
      return { found: false };
    }
  }

  /**
   * DISMISSES BOTH MODAL DIALOGS AND FLOATING `<esp-toast>` BANNERS:
   * Prevents `<esp-toast>` ("Please note that a maximum of 60000 rows...") from intercepting pointer events!
   */
  function closeAnyOpenModalDialogAndToasts() {
    let closedAny = false;
    // 1. Hide or close any floating `<esp-toast>` / `.toast` notifications
    document.querySelectorAll('esp-toast, .toast, .toast-container').forEach(t => {
      const closeIcon = t.querySelector('.zeb-close, .close, button');
      if (closeIcon) {
        try { closeIcon.click(); closedAny = true; } catch (e) {}
      }
      t.style.pointerEvents = 'none';
      t.style.display = 'none';
    });

    // 2. Close any open modal dialog
    const modals = document.querySelectorAll('modal-container, [role="dialog"], .modal.show, .modal-dialog');
    modals.forEach(m => {
      if (!isVisible(m)) return;
      const closeBtn = m.querySelector(
        '.zeb-close, .close, [aria-label="Close" i], [title="Close" i], .button-cancel button'
      ) || Array.from(m.querySelectorAll('button')).find(b => /^(cancel|close)$/i.test((b.innerText || '').trim()));
      if (closeBtn) {
        try {
          closeBtn.click();
          closedAny = true;
        } catch (e) {}
      }
    });
    return closedAny;
  }

  // =====================================================================
  // 5. VISUAL ANNOTATION OVERLAY RENDERER
  // =====================================================================
  function clearOverlay() {
    const old = document.getElementById(OVERLAY_ID);
    if (old) old.remove();
  }

  function createOverlay() {
    clearOverlay();
    const ov = document.createElement('div');
    ov.id = OVERLAY_ID;
    ov.style.cssText = 'position:fixed;top:0;left:0;width:100vw;height:100vh;pointer-events:none;z-index:2147483647;';
    document.body.appendChild(ov);
    return ov;
  }

  function drawBadgeBox(ov, box, badgeText, color, dashed = false) {
    const d = document.createElement('div');
    d.style.cssText = `
      position:fixed;left:${box.x}px;top:${box.y}px;width:${box.width}px;height:${box.height}px;
      border:${dashed ? '2px dashed' : '2px solid'} ${color};
      background:${dashed ? 'rgba(22,163,74,0.06)' : 'rgba(37,99,235,0.10)'};
      box-sizing:border-box;border-radius:3px;
    `;
    const b = document.createElement('span');
    b.innerText = badgeText.slice(0, 28);
    b.style.cssText = `
      position:absolute;top:${box.y > 20 ? '-18px' : '2px'};left:0;
      background:${color};color:#fff;font:bold 10px monospace;
      padding:1px 5px;border-radius:3px;white-space:nowrap;
      box-shadow:0 1px 2px rgba(0,0,0,0.35);
    `;
    d.appendChild(b);
    ov.appendChild(d);
  }

  function renderMacroSectionsOverlay(sections, unclaimed = []) {
    const ov = createOverlay();
    sections.forEach(s => {
      drawBadgeBox(ov, s.bbox, `${s.section_id}: ${s.title}`, '#16a34a', true);
    });
    unclaimed.forEach((u, i) => {
      drawBadgeBox(ov, u.locators.bounding_box, `UNCLAIMED_${i + 1}:${u.label}`, '#dc2626', false);
    });
  }

  function renderSectionControlsOverlay(sec) {
    const ov = createOverlay();
    drawBadgeBox(ov, sec.bbox, `${sec.section_id}: ${sec.title}`, '#16a34a', true);
    const allCtrls = Object.values(sec.subzones || {}).flat();
    allCtrls.forEach(c => {
      const col = c.disabled ? '#64748b' : '#2563eb';
      drawBadgeBox(ov, c.locators.bounding_box, `${c.hierarchical_id}:${c.label.slice(0, 16)}`, col, false);
    });
  }

  function renderPopupOverlay(triggerBox, triggerLabel, popupBox, popupLabel, popupControls = []) {
    const ov = createOverlay();
    if (triggerBox) {
      drawBadgeBox(ov, triggerBox, `Trigger: ${triggerLabel}`, '#d97706', false);
    }
    drawBadgeBox(ov, popupBox, `Revealed: ${popupLabel}`, '#e11d48', true);
    popupControls.slice(0, 25).forEach((pc, idx) => {
      drawBadgeBox(ov, pc.locators.bounding_box, `P.${idx + 1}:${pc.label.slice(0, 16)}`, '#2563eb', false);
    });
  }

  return {
    ensureUid,
    isVisible,
    isLoaderVisible,
    prepareScreenBeforeHarvest,
    buildFullPageHierarchy,
    rescanSectionBodyControls,
    snapshotVisibleState,
    diffNewlyVisibleElements,
    resolveAndClickControl,
    closeAnyOpenModalDialog: closeAnyOpenModalDialogAndToasts,
    clearOverlay,
    renderMacroSectionsOverlay,
    renderSectionControlsOverlay,
    renderPopupOverlay
  };
})();
"""


async def ensure_harvester_injected(page: Page):
    exists = await page.evaluate("() => typeof window.__Harvester !== 'undefined'")
    if not exists:
        await page.evaluate(HARVESTER_JS)


async def wait_for_loader_and_dom_ready(page: Page, max_wait_sec: float = 6.0):
    await asyncio.sleep(0.35)
    t0 = time.time()
    while (time.time() - t0) < max_wait_sec:
        try:
            busy = await page.evaluate("window.__Harvester.isLoaderVisible()")
            if not busy:
                break
        except Exception:
            break
        await asyncio.sleep(0.25)
    await asyncio.sleep(0.25)


async def tag_elements_with_cdp_event_listeners(page: Page, cdp: CDPSession) -> int:
    tagged_count = 0
    try:
        eval_res = await cdp.send(
            "Runtime.evaluate",
            {
                "expression": "Array.from(document.querySelectorAll('*')).filter(el => el.offsetWidth > 4 && el.offsetHeight > 4)",
                "objectGroup": "harvester_listeners"
            }
        )
        obj_id = eval_res.get("result", {}).get("objectId")
        if not obj_id:
            return 0

        props = await cdp.send("Runtime.getProperties", {"objectId": obj_id, "ownProperties": True})
        for prop in props.get("result", [])[:450]:
            if not prop.get("name", "").isdigit():
                continue
            el_obj_id = prop.get("value", {}).get("objectId")
            if not el_obj_id:
                continue
            try:
                listeners_res = await cdp.send("DOMDebugger.getEventListeners", {"objectId": el_obj_id, "depth": 1})
                listeners = listeners_res.get("listeners", [])
                if listeners:
                    types = sorted({l.get("type") for l in listeners if l.get("type")})
                    if types:
                        await cdp.send(
                            "Runtime.callFunctionOn",
                            {
                                "objectId": el_obj_id,
                                "functionDeclaration": f"function() {{ this.setAttribute('data-cdp-listeners', {json.dumps(','.join(types))}); }}"
                            }
                        )
                        tagged_count += 1
            except Exception:
                continue

        await cdp.send("Runtime.releaseObjectGroup", {"objectGroup": "harvester_listeners"})
    except Exception:
        pass
    return tagged_count


SKIP_MUTATIVE_COMMIT_WORDS = {
    "delete", "remove", "submit", "logout", "sign out", "apply filters",
    "reapply filters", "reset", "clear all", "overwrite", "export"
}


def is_safe_for_speculative_popup_probe(ctrl: Dict[str, Any], section_kind: str) -> bool:
    if section_kind == "NAVIGATION_BAR":
        return False
    if ctrl.get("disabled"):
        return False
    if ctrl.get("is_dimension_tab") or ctrl.get("is_already_selected_tab"):
        return False
    lbl = (ctrl.get("label") or "").strip().lower()
    cls = (ctrl.get("semantic_hints", {}).get("classes") or "").lower()
    # Skip the blue `zeb-filter` sidebar collapse/expand button and card collapse chevrons during Pass 2
    # so Pass 2 never collapses an already-open sidebar or section card!
    if "zeb-filter" in lbl or "zeb-filter" in cls or "chevron" in cls:
        return False
    if "split dropdown" in lbl or "caret" in lbl or "split button" in lbl:
        return True
    if any(w == lbl or lbl.startswith(w + " ") for w in SKIP_MUTATIVE_COMMIT_WORDS):
        return False
    if ctrl.get("tag") == "input" and ctrl.get("input_type") in ("text", "search", "number", "checkbox", "radio"):
        return False
    if "press enter to search" in lbl or "search icon button" in lbl or "daterange" in str(ctrl.get("locators", "")):
        return False
    if "checkbox" in lbl or "slider" in lbl or "retain previous" in lbl or "aggregate values" in lbl or "match list" in lbl or "multi select" in lbl:
        return False
    return True


async def click_control_by_uid_or_locators(
    page: Page,
    uid: str,
    label: str,
    locators: Optional[Dict[str, Any]] = None
) -> bool:
    await page.evaluate("window.__Harvester.closeAnyOpenModalDialog()")
    loc = page.locator(f'[data-harvest-uid="{uid}"]').first
    try:
        if await loc.is_visible(timeout=350):
            await loc.click(timeout=1000)
            return True
    except Exception:
        pass

    res = await page.evaluate(
        f"window.__Harvester.resolveAndClickControl({json.dumps(uid)}, {json.dumps(label)}, {json.dumps(locators)})"
    ) or {}
    return bool(res.get("found"))


async def close_spawned_popup_or_accordion(
    page: Page,
    popup_info: Dict[str, Any],
    trigger_uid: Optional[str],
    trigger_label: str = "",
    trigger_locators: Optional[Dict[str, Any]] = None
):
    try:
        closed_modal = await page.evaluate("window.__Harvester.closeAnyOpenModalDialog()")
        if closed_modal:
            await wait_for_loader_and_dom_ready(page, max_wait_sec=2.5)
            return

        popup_uid = popup_info.get("popup_uid")
        is_inline = popup_info.get("popup_kind") == "INLINE_ACCORDION_OR_WATERFALL"

        if not is_inline:
            await page.keyboard.press("Escape")
            await asyncio.sleep(0.25)

        still_vis = await page.evaluate(
            f"() => {{ const el = document.querySelector('[data-harvest-uid={json.dumps(popup_uid)}]'); return window.__Harvester.isVisible(el); }}"
        )
        if still_vis and trigger_uid:
            await click_control_by_uid_or_locators(page, trigger_uid, trigger_label, trigger_locators)
            await asyncio.sleep(0.35)
    except Exception:
        pass


async def probe_control_list_for_popups_and_waterfalls(
    page: Page,
    controls_to_probe: List[Dict[str, Any]],
    shots_dir: Path,
    starting_url: str,
    prefix_tag: str = ""
) -> int:
    popups_discovered = 0

    for ctrl in controls_to_probe:
        uid = ctrl["uid"]
        lbl = ctrl["label"]
        locs = ctrl.get("locators")

        try:
            await page.evaluate("window.__Harvester.closeAnyOpenModalDialog()")
            await asyncio.sleep(0.15)

            before_state = await page.evaluate("window.__Harvester.snapshotVisibleState()")
            ok = await click_control_by_uid_or_locators(page, uid, lbl, locs)
            if not ok:
                print(f"      ⚠️ Could not resolve/click '{lbl}' [{uid}] — skipping.")
                continue

            await wait_for_loader_and_dom_ready(page, max_wait_sec=5.0)

            if page.url != starting_url:
                print(f"      ↩️ Control '{lbl}' navigated to {page.url} — returning to {starting_url}")
                await page.goto(starting_url, wait_until="domcontentloaded")
                await wait_for_loader_and_dom_ready(page, max_wait_sec=4.0)
                await ensure_harvester_injected(page)
                continue

            diff_res = await page.evaluate(
                f"window.__Harvester.diffNewlyVisibleElements({json.dumps(before_state)})"
            ) or {"detected": False}

            if not diff_res.get("detected"):
                print(f"      ℹ️ {prefix_tag}'{lbl}' [{uid}] clicked -> 0 new popups/waterfalls.")
                continue

            popups_discovered += 1
            p_id = f"{ctrl['hierarchical_id']}_{prefix_tag}L1_{popups_discovered}".replace(" ", "_")
            await page.evaluate(
                f"window.__Harvester.renderPopupOverlay({json.dumps(ctrl['locators']['bounding_box'])}, {json.dumps(lbl)}, {json.dumps(diff_res['bbox'])}, {json.dumps(lbl)}, {json.dumps(diff_res['interactive_controls'])})"
            )
            shot_path = shots_dir / f"popup_{p_id.replace('.', '_')}.jpg"
            await page.screenshot(path=str(shot_path), type="jpeg", quality=86)
            await page.evaluate("window.__Harvester.clearOverlay()")

            diff_res["trigger_interaction"] = "click"
            diff_res["screenshot"] = f"shots/{shot_path.name}"

            l1_controls = diff_res.get("interactive_controls", [])
            raw_cnt = diff_res.get("total_raw_controls_count", len(l1_controls))
            print(
                f"      📦 [{prefix_tag}Level-1 {diff_res['popup_kind']}] '{lbl}' revealed "
                f"{raw_cnt} controls (kept {len(l1_controls)}): {[c['label'] for c in l1_controls[:8]]} ({shot_path.name})"
            )

            # RECURSIVE DEPTH-2 WATERFALL CRAWLER
            if diff_res["popup_kind"] == "INLINE_ACCORDION_OR_WATERFALL" and 1 <= len(l1_controls) <= 15:
                for l1_idx, child_ctrl in enumerate(l1_controls[:10], 1):
                    c_uid = child_ctrl["uid"]
                    c_lbl = child_ctrl["label"]
                    c_locs = child_ctrl.get("locators")
                    if any(w in c_lbl.lower() for w in SKIP_MUTATIVE_COMMIT_WORDS):
                        continue
                    if c_lbl.strip().lower() in (lbl.strip().lower(), "hierarchy", "attribute", "product", "location", "user", "customer"):
                        continue
                    try:
                        before_l2 = await page.evaluate("window.__Harvester.snapshotVisibleState()")
                        c_ok = await click_control_by_uid_or_locators(page, c_uid, c_lbl, c_locs)
                        if not c_ok:
                            continue
                        await wait_for_loader_and_dom_ready(page, max_wait_sec=4.0)

                        l2_diff = await page.evaluate(
                            f"window.__Harvester.diffNewlyVisibleElements({json.dumps(before_l2)})"
                        ) or {"detected": False}

                        if l2_diff.get("detected"):
                            popups_discovered += 1
                            p2_id = f"{ctrl['hierarchical_id']}_{prefix_tag}L2_{l1_idx}_{popups_discovered}".replace(" ", "_")
                            await page.evaluate(
                                f"window.__Harvester.renderPopupOverlay({json.dumps(child_ctrl['locators']['bounding_box'])}, {json.dumps(c_lbl)}, {json.dumps(l2_diff['bbox'])}, {json.dumps(lbl + ' > ' + c_lbl)}, {json.dumps(l2_diff['interactive_controls'])})"
                            )
                            shot2_path = shots_dir / f"popup_{p2_id.replace('.', '_')}.jpg"
                            await page.screenshot(path=str(shot2_path), type="jpeg", quality=86)
                            await page.evaluate("window.__Harvester.clearOverlay()")

                            l2_diff["trigger_interaction"] = "click_waterfall_child"
                            l2_diff["screenshot"] = f"shots/{shot2_path.name}"
                            child_ctrl["spawned_children"] = [l2_diff]

                            l2_labels = [x["label"] for x in l2_diff.get("interactive_controls", [])[:10]]
                            l2_raw_cnt = l2_diff.get("total_raw_controls_count", len(l2_labels))
                            print(
                                f"         🌿 [{prefix_tag}Level-2 Waterfall] '{lbl} ▸ {c_lbl}' revealed "
                                f"{l2_raw_cnt} items (kept {len(l2_diff.get('interactive_controls', []))}): {l2_labels[:6]} ({shot2_path.name})"
                            )

                            await close_spawned_popup_or_accordion(page, l2_diff, c_uid, c_lbl, c_locs)
                    except Exception as e_l2:
                        print(f"         ⚠️ Level-2 probe error on '{c_lbl}': {e_l2}")
                        await page.evaluate("window.__Harvester.clearOverlay()")

            ctrl.setdefault("spawned_popups", []).append(diff_res)
            await close_spawned_popup_or_accordion(page, diff_res, uid, lbl, locs)

        except Exception as e_ctrl:
            print(f"      ⚠️ Probe error on '{lbl}': {e_ctrl}")
            await page.evaluate("window.__Harvester.clearOverlay()")
            await page.evaluate("window.__Harvester.closeAnyOpenModalDialog()")
            continue

    return popups_discovered


async def run_pass_2_stateful_section_harvester(
    page: Page,
    hierarchy: Dict[str, Any],
    shots_dir: Path,
    skip_persistent_filter_if_done: bool = False
) -> int:
    starting_url = page.url
    popups_discovered = 0

    for sec in hierarchy.get("sections", []):
        sec_id = sec["section_id"]
        sec_kind = sec["section_kind"]
        # In Section S1 (Top Toolbar), still probe any workbook/module dropdown (`<esp-multiselect-dropdown>` like `Demand Review`),
        # while skipping the navigation tabs (`Home`, `Alerts`, etc.)
        if sec_id == "S1":
            s1_dropdowns = [
                c for c in sec.get("subzones", {}).get("HEADER_AND_TOOLBAR", [])
                if "dropdown" in c.get("tag", "") or "dropdown" in str(c.get("locators", ""))
            ]
            if s1_dropdowns:
                print(f"   🔎 [S1: {sec['title']}] Probing {len(s1_dropdowns)} workbook switcher dropdown(s)...")
                popups_discovered += await probe_control_list_for_popups_and_waterfalls(
                    page, s1_dropdowns, shots_dir, starting_url, prefix_tag="Workbook_"
                )
            continue

        if skip_persistent_filter_if_done and sec.get("tag") == "esp-simple-side-filter-panel-v1":
            print(f"   ⏭️ [{sec_id}: {sec['title']}] Persistent Global Filter already harvested — skipping repeat crawl.")
            continue

        subzones = sec.get("subzones", {})
        dim_tabs = subzones.get("DIMENSION_OR_VIEW_TABS", [])
        header_ctrls = [c for c in subzones.get("HEADER_AND_TOOLBAR", []) if is_safe_for_speculative_popup_probe(c, sec_kind)]
        footer_ctrls = [c for c in subzones.get("FOOTER_ACTION_BAR", []) if is_safe_for_speculative_popup_probe(c, sec_kind)]
        body_ctrls = [c for c in subzones.get("BODY_CONTROLS", []) if is_safe_for_speculative_popup_probe(c, sec_kind)]
        page_ctrls = [c for c in subzones.get("PAGINATION_BAR", []) if is_safe_for_speculative_popup_probe(c, sec_kind)]

        print(f"   🔎 [{sec_id}: {sec['title']}] Harvesting popups & stateful waterfalls (Dimension Tabs={len(dim_tabs)}, Body Ctrls={len(body_ctrls)})...")

        if header_ctrls:
            popups_discovered += await probe_control_list_for_popups_and_waterfalls(
                page, header_ctrls, shots_dir, starting_url, prefix_tag=""
            )

        if len(dim_tabs) >= 1:
            initial_dim = dim_tabs[0]
            for d_idx, d_tab in enumerate(dim_tabs, 1):
                d_lbl = d_tab["label"]
                print(f"      🗂️ [Dimension Tab {d_idx}/{len(dim_tabs)}: '{d_lbl}'] Harvesting dimension-specific controls & waterfalls...")
                if d_idx > 1 or not d_tab.get("is_already_selected_tab"):
                    await click_control_by_uid_or_locators(page, d_tab["uid"], d_lbl, d_tab.get("locators"))
                    await wait_for_loader_and_dom_ready(page, max_wait_sec=4.0)
                    fresh_body = await page.evaluate(
                        f"window.__Harvester.rescanSectionBodyControls({json.dumps(sec['dom_uid'])}, {json.dumps(sec_id)}, {json.dumps(sec['section_selector'])})"
                    ) or []
                    dim_body_to_probe = [c for c in fresh_body if is_safe_for_speculative_popup_probe(c, sec_kind)]
                else:
                    dim_body_to_probe = body_ctrls

                popups_discovered += await probe_control_list_for_popups_and_waterfalls(
                    page, dim_body_to_probe, shots_dir, starting_url, prefix_tag=f"{d_lbl}_"
                )
                sec.setdefault("dimension_tab_states", {})[d_lbl] = dim_body_to_probe

            if len(dim_tabs) > 1:
                await click_control_by_uid_or_locators(page, initial_dim["uid"], initial_dim["label"], initial_dim.get("locators"))
                await wait_for_loader_and_dom_ready(page, max_wait_sec=3.0)
        else:
            if body_ctrls:
                popups_discovered += await probe_control_list_for_popups_and_waterfalls(
                    page, body_ctrls, shots_dir, starting_url, prefix_tag=""
                )

        if page_ctrls or footer_ctrls:
            popups_discovered += await probe_control_list_for_popups_and_waterfalls(
                page, page_ctrls + footer_ctrls, shots_dir, starting_url, prefix_tag=""
            )

        grid_info = sec.get("data_grid")
        if grid_info:
            for col in (grid_info.get("columns") or [])[:2]:
                f_uid = col.get("filter_icon_uid")
                h_uid = col.get("uid")
                if not f_uid or not h_uid:
                    continue
                try:
                    h_loc = page.locator(f'[data-harvest-uid="{h_uid}"]').first
                    f_loc = page.locator(f'[data-harvest-uid="{f_uid}"]').first
                    if await h_loc.is_visible(timeout=400):
                        before_state = await page.evaluate("window.__Harvester.snapshotVisibleState()")
                        await h_loc.hover(timeout=600)
                        await asyncio.sleep(0.2)
                        await f_loc.click(timeout=900, force=True)
                        await wait_for_loader_and_dom_ready(page, max_wait_sec=3.0)

                        col_pop = await page.evaluate(
                            f"window.__Harvester.diffNewlyVisibleElements({json.dumps(before_state)})"
                        ) or {"detected": False}
                        if col_pop.get("detected"):
                            popups_discovered += 1
                            shot_path = shots_dir / f"popup_{sec_id}_colfilter_{popups_discovered}.jpg"
                            await page.evaluate(
                                f"window.__Harvester.renderPopupOverlay({json.dumps(col['locators']['bounding_box'])}, {json.dumps(col['verbatim_header'])}, {json.dumps(col_pop['bbox'])}, {json.dumps('Filter: ' + col['verbatim_header'])}, {json.dumps(col_pop['interactive_controls'])})"
                            )
                            await page.screenshot(path=str(shot_path), type="jpeg", quality=85)
                            await page.evaluate("window.__Harvester.clearOverlay()")
                            col_pop["trigger_interaction"] = "hover_header_then_click_filter_icon"
                            col_pop["screenshot"] = f"shots/{shot_path.name}"
                            col["spawned_filter_popup"] = col_pop
                            print(f"      🌪️ [Column Filter Popup Grafted] '{col['verbatim_header']}' -> {len(col_pop['interactive_controls'])} controls ({shot_path.name})")
                            await close_spawned_popup_or_accordion(page, col_pop, f_uid)
                except Exception:
                    await page.evaluate("window.__Harvester.clearOverlay()")

    return popups_discovered


async def run_pass_3_causal_downstream_harvester(
    page: Page,
    cdp: CDPSession,
    hierarchy: Dict[str, Any],
    shots_dir: Path
) -> int:
    baseline_titles = {s["title"].strip().lower() for s in hierarchy.get("sections", [])}
    downstream_discovered = 0

    for sec in hierarchy.get("sections", []):
        grid = sec.get("data_grid")
        if not grid:
            continue

        rows = grid.get("stitched_rows_sample") or []
        row_with_sel = next((r for r in rows if r.get("has_row_selector") and r.get("row_selector_uid")), None)
        footer_btns = sec.get("subzones", {}).get("FOOTER_ACTION_BAR", [])
        apply_btn = next((b for b in footer_btns if b.get("label", "").strip().lower() == "apply"), None)

        if not row_with_sel or not apply_btn:
            continue

        print(f"   🚀 [Pass 3 · Causal Trigger] In '{sec['title']}': Selecting Row 1 [{row_with_sel['row_selector_uid']}] -> Clicking section-local 'Apply' [{apply_btn['uid']}]...")
        try:
            await click_control_by_uid_or_locators(page, row_with_sel["row_selector_uid"], "Row 1 Select", None)
            await asyncio.sleep(0.35)
            await click_control_by_uid_or_locators(page, apply_btn["uid"], "Apply", apply_btn.get("locators"))
            await wait_for_loader_and_dom_ready(page, max_wait_sec=6.0)

            await tag_elements_with_cdp_event_listeners(page, cdp)
            after_hierarchy = await page.evaluate("window.__Harvester.buildFullPageHierarchy()")

            for new_sec in after_hierarchy.get("sections", []):
                t_low = new_sec["title"].strip().lower()
                if t_low not in baseline_titles:
                    baseline_titles.add(t_low)
                    downstream_discovered += 1
                    ds_id = f"DS_{downstream_discovered}"
                    new_sec["section_id"] = ds_id
                    new_sec["mounted_by_causal_action"] = f"Select Row 1 in '{sec['title']}' -> Click 'Apply'"

                    safe_title = re.sub(r"[^a-zA-Z0-9]+", "_", new_sec["title"])[:25].strip("_")
                    ds_shot = f"section_{ds_id}_{safe_title}.jpg"
                    await page.evaluate(f"window.__Harvester.renderSectionControlsOverlay({json.dumps(new_sec)})")
                    await page.screenshot(path=str(shots_dir / ds_shot), type="jpeg", quality=86)
                    await page.evaluate("window.__Harvester.clearOverlay()")
                    new_sec["annotated_screenshot"] = f"shots/{ds_shot}"

                    print(f"      ✨ [Downstream Section Mounted] [{ds_id}] '{new_sec['title']}' ({new_sec['all_controls_count']} ctrls) -> {ds_shot}")
                    hierarchy.setdefault("downstream_mounted_sections", []).append(new_sec)

                    ds_ctrls = [c for sub in new_sec.get("subzones", {}).values() for c in sub]
                    show_loc_btn = next((c for c in ds_ctrls if "show all locations" in c.get("label", "").lower()), None)
                    if show_loc_btn:
                        print(f"      🚀 [Pass 3 · Stage-2 Causal Trigger] Clicking '{show_loc_btn['label']}' [{show_loc_btn['uid']}]...")
                        await click_control_by_uid_or_locators(page, show_loc_btn["uid"], show_loc_btn["label"], show_loc_btn.get("locators"))
                        await wait_for_loader_and_dom_ready(page, max_wait_sec=6.0)
                        await tag_elements_with_cdp_event_listeners(page, cdp)
                        stage2_hierarchy = await page.evaluate("window.__Harvester.buildFullPageHierarchy()")
                        for s2_sec in stage2_hierarchy.get("sections", []):
                            s2_low = s2_sec["title"].strip().lower()
                            if s2_low not in baseline_titles:
                                baseline_titles.add(s2_low)
                                downstream_discovered += 1
                                ds2_id = f"DS_{downstream_discovered}"
                                s2_sec["section_id"] = ds2_id
                                s2_sec["mounted_by_causal_action"] = f"Click '{show_loc_btn['label']}'"
                                safe_t2 = re.sub(r"[^a-zA-Z0-9]+", "_", s2_sec["title"])[:25].strip("_")
                                ds2_shot = f"section_{ds2_id}_{safe_t2}.jpg"
                                await page.evaluate(f"window.__Harvester.renderSectionControlsOverlay({json.dumps(s2_sec)})")
                                await page.screenshot(path=str(shots_dir / ds2_shot), type="jpeg", quality=86)
                                await page.evaluate("window.__Harvester.clearOverlay()")
                                s2_sec["annotated_screenshot"] = f"shots/{ds2_shot}"
                                print(f"         ✨ [Stage-2 Downstream Mounted] [{ds2_id}] '{s2_sec['title']}' ({s2_sec['all_controls_count']} ctrls) -> {ds2_shot}")
                                hierarchy.setdefault("downstream_mounted_sections", []).append(s2_sec)
        except Exception as e_ds:
            print(f"      ⚠️ Pass 3 causal trigger error in '{sec['title']}': {e_ds}")

    return downstream_discovered


def compile_outputs(hierarchy: Dict[str, Any], out_dir: Path):
    locator_dict: Dict[str, Any] = {}
    all_sections = list(hierarchy.get("sections", [])) + list(hierarchy.get("downstream_mounted_sections", []))

    md_lines = [
        f"# 🏛️ Hierarchical Application & Business Blueprint",
        f"- **URL:** `{hierarchy.get('url')}`",
        f"- **Page Title:** `{hierarchy.get('title')}`",
        f"- **Macro Section Map Screenshot:** `shots/00_macro_sections.jpg`",
        f"- **Baseline Major Sections:** `{len(hierarchy.get('sections', []))}`",
        f"- **Causal Downstream Sections Mounted:** `{len(hierarchy.get('downstream_mounted_sections', []))}`",
        f"- **Unclaimed Interactive Controls Outside Sections:** `{len(hierarchy.get('unclaimed_interactive_controls', []))}`\n",
        "---\n"
    ]

    for sec in all_sections:
        s_id = sec["section_id"]
        causal_note = f" *(Mounted by Causal Action: `{sec['mounted_by_causal_action']}`)*" if sec.get("mounted_by_causal_action") else ""
        md_lines.append(f"## 📦 [{s_id}] Section: `{sec['title']}` (`{sec['section_kind']}`){causal_note}")
        md_lines.append(f"- **DOM Container Tag:** `<{sec['tag']}>` | **Scoped Root Selector:** `{sec['section_selector']}`")
        md_lines.append(f"- **Visual Bounding Box:** `{sec['bbox']}`")
        md_lines.append(f"- **Annotated Section Screenshot:** `{sec.get('annotated_screenshot', 'N/A')}`\n")

        statics = [s["text"] for s in sec.get("static_context", [])]
        if statics:
            md_lines.append(f"### 📝 Non-Interactive Business Context & Labels ({len(statics)})")
            md_lines.append(" > " + " | ".join(statics[:25]) + "\n")

        grid = sec.get("data_grid")
        if grid:
            cols = grid.get("columns", [])
            md_lines.append(f"### 📊 De-Virtualized Data Grid (`{grid.get('total_columns_discovered', 0)}` Columns, `{grid.get('total_stitched_rows_sampled', 0)}` Stitched Rows)")
            md_lines.append("| Col ID | Verbatim Header | Pinned Zone | Sort State | Filter Icon | Spawned Filter Popup |")
            md_lines.append("|:---|:---|:---|:---|:---|:---|")
            for c in cols:
                f_pop = c.get("spawned_filter_popup")
                f_pop_str = f"✅ `{len(f_pop.get('interactive_controls', []))} controls` ({f_pop.get('screenshot')})" if f_pop else ("Yes" if c.get("has_filter_menu_icon") else "No")
                md_lines.append(f"| `{c.get('col_id')}` | **{c.get('verbatim_header')}** | `{c.get('pinned_zone')}` | `{c.get('sort_state')}` | `{c.get('has_filter_menu_icon')}` | {f_pop_str} |")
                locator_dict[f"{s_id}.Col.{c.get('verbatim_header')}"] = c.get("locators")
            md_lines.append("")

            sample_rows = grid.get("stitched_rows_sample", [])[:4]
            if sample_rows:
                md_lines.append("#### Sample Stitched Data Rows (Pinned-Left + Center + Pinned-Right):")
                for r in sample_rows:
                    compact_cells = {k: f"{v['value']} [{v['editability']}]" for k, v in list(r.get("cells", {}).items())[:8]}
                    md_lines.append(f"- **Row `{r['row_key']}`** (TreeExpander=`{r['has_tree_expander']}`, RowSelect=`{r['has_row_selector']}`): `{json.dumps(compact_cells)}`")
                md_lines.append("")

        md_lines.append(f"### 🎛️ Hierarchical Interactive Controls (`{sec.get('all_controls_count', 0)}` deduplicated controls)")
        for zone_name, ctrls in sec.get("subzones", {}).items():
            if not ctrls:
                continue
            md_lines.append(f"#### ▸ Subzone: `{zone_name}` ({len(ctrls)} controls)")
            for c in ctrls:
                hid = c["hierarchical_id"]
                locator_dict[hid] = {
                    "section_title": sec["title"],
                    "subzone": zone_name,
                    "label": c["label"],
                    "tag": c["tag"],
                    "locators": c["locators"]
                }
                state_flags = []
                if c.get("disabled"):
                    state_flags.append("DISABLED")
                if c.get("checked"):
                    state_flags.append("CHECKED")
                if c.get("is_already_selected_tab"):
                    state_flags.append("ACTIVE_TAB")
                if c.get("current_value"):
                    state_flags.append(f"val='{c['current_value']}'")
                flag_str = f" `[{', '.join(state_flags)}]`" if state_flags else ""

                md_lines.append(
                    f"- **`[{hid}]` {c['label']}** (`<{c['tag']}>`){flag_str} — Locator: `{c['locators']['primary_locator']}`"
                )
                for pop in c.get("spawned_popups", []):
                    p_ctrls = pop.get("interactive_controls", [])
                    p_lbls = [pc["label"] for pc in p_ctrls]
                    p_statics = pop.get("static_texts", [])
                    raw_cnt = pop.get("total_raw_controls_count", len(p_ctrls))
                    md_lines.append(
                        f"  - 📦 **Level-1 Spawned `{pop['popup_kind']}`** (Screenshot: `{pop.get('screenshot')}`) — "
                        f"Controls (`{raw_cnt}` total, `{len(p_ctrls)}` kept): `{', '.join(p_lbls[:15])}` | Static Text: `{', '.join(p_statics[:10])}`"
                    )
                    for pc in p_ctrls:
                        for l2 in pc.get("spawned_children", []):
                            l2_lbls = [x["label"] for x in l2.get("interactive_controls", [])]
                            l2_raw = l2.get("total_raw_controls_count", len(l2_lbls))
                            md_lines.append(
                                f"    - 🌿 **Level-2 Waterfall `{pc['label']}`** (Screenshot: `{l2.get('screenshot')}`) — "
                                f"Options (`{l2_raw}` total, `{len(l2_lbls)}` kept): `{', '.join(l2_lbls[:15])}`"
                            )
            md_lines.append("")

        dim_states = sec.get("dimension_tab_states") or {}
        if len(dim_states) > 1:
            md_lines.append(f"### 🗂️ Stateful Dimension-Tab Waterfalls (`{len(dim_states)}` dimensions)")
            for d_name, d_ctrls in dim_states.items():
                md_lines.append(f"#### ▸ Dimension State: `{d_name}`")
                for dc in d_ctrls:
                    for pop in dc.get("spawned_popups", []):
                        p_ctrls = pop.get("interactive_controls", [])
                        p_lbls = [pc["label"] for pc in p_ctrls]
                        md_lines.append(f"- **`{d_name} ▸ {dc['label']}`**: `{', '.join(p_lbls[:15])}`")
                        for pc in p_ctrls:
                            for l2 in pc.get("spawned_children", []):
                                l2_lbls = [x["label"] for x in l2.get("interactive_controls", [])]
                                l2_raw = l2.get("total_raw_controls_count", len(l2_lbls))
                                md_lines.append(f"  - 🌿 **`{pc['label']}`** (`{l2_raw}` total): `{', '.join(l2_lbls[:12])}`")
            md_lines.append("")

        md_lines.append("---\n")

    (out_dir / "hierarchical_app_graph.json").write_text(json.dumps(hierarchy, indent=2), encoding="utf-8")
    (out_dir / "locator_dictionary.json").write_text(json.dumps(locator_dict, indent=2), encoding="utf-8")
    (out_dir / "business_blueprint.md").write_text("\n".join(md_lines), encoding="utf-8")


async def harvest_active_screen(
    page: Page,
    cdp: CDPSession,
    run_pass_2: bool = True,
    skip_persistent_filter_if_done: bool = False
) -> Dict[str, Any]:
    t0 = time.time()
    slug = re.sub(r"[^a-zA-Z0-9]+", "_", page.url.split("//")[-1])[:40].strip("_")
    ts = datetime.now().strftime("%H%M%S")
    out_dir = Path("./harvester_outputs") / f"{ts}_{slug}"
    shots_dir = out_dir / "shots"
    shots_dir.mkdir(parents=True, exist_ok=True)

    print("\n" + "═" * 78)
    print(f"🚀 STARTING HIERARCHICAL DOM + WATERFALL + CAUSAL HARVEST ON: {page.url}")
    print("═" * 78)

    await page.evaluate(HARVESTER_JS)
    await page.evaluate("window.__Harvester.closeAnyOpenModalDialog()")
    await wait_for_loader_and_dom_ready(page, max_wait_sec=6.0)

    # Pre-Pass Screen Preparation: Open collapsed Global Filter Sidebar & expand collapsed section cards!
    prep_actions = await page.evaluate("window.__Harvester.prepareScreenBeforeHarvest()") or []
    if prep_actions:
        print(f"🛠️ [Pre-Pass Prep] {prep_actions} — waiting for sections/grids to settle...")
        await wait_for_loader_and_dom_ready(page, max_wait_sec=6.0)

    print("🔌 [Step 1/5] Inspecting invisible JS event listeners via Chrome DevTools Protocol (CDP)...")
    cdp_count = await tag_elements_with_cdp_event_listeners(page, cdp)
    print(f"   ✅ Tagged {cdp_count} live DOM nodes with bound JS event listeners.")

    print("🌳 [Step 2/5] Building Deduplicated Hierarchical AST & De-Virtualizing ag-Grid / TreeGrid...")
    hierarchy = await page.evaluate("window.__Harvester.buildFullPageHierarchy()")

    print("📸 [Step 3/5] Capturing Macro Section Map & Per-Section Annotated Screenshots...")
    await page.evaluate(
        f"window.__Harvester.renderMacroSectionsOverlay({json.dumps(hierarchy['sections'])}, {json.dumps(hierarchy['unclaimed_interactive_controls'])})"
    )
    macro_shot = shots_dir / "00_macro_sections.jpg"
    await page.screenshot(path=str(macro_shot), type="jpeg", quality=88)
    await page.evaluate("window.__Harvester.clearOverlay()")

    for sec in hierarchy.get("sections", []):
        s_id = sec["section_id"]
        safe_title = re.sub(r"[^a-zA-Z0-9]+", "_", sec["title"])[:25].strip("_")
        sec_shot_name = f"section_{s_id}_{safe_title}.jpg"
        await page.evaluate(f"window.__Harvester.renderSectionControlsOverlay({json.dumps(sec)})")
        await page.screenshot(path=str(shots_dir / sec_shot_name), type="jpeg", quality=86)
        await page.evaluate("window.__Harvester.clearOverlay()")
        sec["annotated_screenshot"] = f"shots/{sec_shot_name}"

    popups_count = 0
    ds_count = 0
    if run_pass_2:
        print("🧪 [Step 4/5] Running Pass 2 Stateful Dimension-Tab, Waterfall, Dropdown & Modal Harvester...")
        popups_count = await run_pass_2_stateful_section_harvester(
            page, hierarchy, shots_dir, skip_persistent_filter_if_done=skip_persistent_filter_if_done
        )
        print("🚀 [Step 5/5] Running Pass 3 Causal Action & Downstream Section Harvester...")
        ds_count = await run_pass_3_causal_downstream_harvester(page, cdp, hierarchy, shots_dir)

    compile_outputs(hierarchy, out_dir)
    elapsed = round(time.time() - t0, 1)

    print("\n" + "╔" + "═" * 76 + "╗")
    print(f"║ ✅ HARVEST COMPLETE in {elapsed}s -> {str(out_dir):<43} ║")
    print("╠" + "═" * 76 + "╣")
    for sec in list(hierarchy.get("sections", [])) + list(hierarchy.get("downstream_mounted_sections", [])):
        grid_str = (
            f" | Grid: {sec['data_grid']['total_columns_discovered']} cols, {sec['data_grid']['total_stitched_rows_sampled']} rows"
            if sec.get("data_grid") else ""
        )
        line = f"[{sec['section_id']}] {sec['title']} ({sec['section_kind']}): {sec['all_controls_count']} ctrls, {len(sec['static_context'])} texts{grid_str}"
        print(f"║  • {line[:72]:<72} ║")
    print("╠" + "═" * 76 + "╣")
    print(f"║  📦 Popups/Waterfalls: {popups_count:<4} | Downstream Mounted: {ds_count:<3} | Unclaimed: {len(hierarchy['unclaimed_interactive_controls']):<5} ║")
    print(f"║  📄 Blueprint: {str(out_dir / 'business_blueprint.md'):<60} ║")
    print(f"║  🗂️  AST JSON:  {str(out_dir / 'hierarchical_app_graph.json'):<60} ║")
    print("╚" + "═" * 76 + "╝\n")
    return hierarchy


async def harvest_all_workspace_tabs(page: Page, cdp: CDPSession):
    first_hierarchy = await harvest_active_screen(page, cdp, run_pass_2=True, skip_persistent_filter_if_done=False)
    s1 = next((s for s in first_hierarchy.get("sections", []) if s["section_id"] == "S1"), None)
    if not s1:
        return

    # Filter out workbook switcher dropdowns (`Demand Review`) so we only iterate over actual workspace tabs (`Home`, `Alerts`, ..., `Promo Details`)
    tab_controls = [
        t for t in s1.get("subzones", {}).get("HEADER_AND_TOOLBAR", [])
        if t.get("label") and "dropdown" not in t.get("tag", "")
    ]
    tab_labels = [t["label"] for t in tab_controls]
    print(f"🧭 [Multi-Tab Sweep] Discovered {len(tab_labels)} Workspace Tabs: {tab_labels}")

    for idx, t_ctrl in enumerate(tab_controls[1:], 2):
        t_lbl = t_ctrl["label"]
        print(f"\n👉 [Multi-Tab Sweep · Tab {idx}/{len(tab_controls)}] Switching to tab '{t_lbl}'...")
        await page.evaluate("window.__Harvester.closeAnyOpenModalDialog()")
        try:
            ok = await click_control_by_uid_or_locators(page, t_ctrl["uid"], t_lbl, t_ctrl.get("locators"))
            if not ok:
                await page.get_by_text(t_lbl, exact=True).first.click(timeout=1500, force=True)
            await wait_for_loader_and_dom_ready(page, max_wait_sec=6.0)
            await harvest_active_screen(page, cdp, run_pass_2=True, skip_persistent_filter_if_done=True)
        except Exception as e:
            print(f"⚠️ Failed switching to tab '{t_lbl}': {e}")


async def main():
    client_id = os.getenv("CLIENT_ID", "shopbop").strip().lower()
    start_url = os.getenv("TARGET_APP_URL", "https://stage.shopbop.antuit.ai/dp/")
    auth_dir = Path(f"./workspaces/{client_id}/outputs/auth_profile").resolve()
    auth_dir.mkdir(parents=True, exist_ok=True)

    async with async_playwright() as p:
        context = await p.chromium.launch_persistent_context(
            user_data_dir=str(auth_dir),
            headless=False,
            viewport={"width": 1440, "height": 900},
            ignore_https_errors=True,
            args=["--ignore-certificate-errors", "--disable-blink-features=AutomationControlled"]
        )
        page = context.pages[0] if context.pages else await context.new_page()
        cdp = await context.new_cdp_session(page)

        print(f"🌐 Navigating to {start_url} (using cached profile: {auth_dir})...")
        await page.goto(start_url, wait_until="domcontentloaded")

        while True:
            cmd = await asyncio.to_thread(
                input,
                "\n👉 [Standalone Harvester v6 Controls]\n"
                "   • Press [Enter] to run Full Harvest on CURRENT screen (Pre-Pass Prep + Pass 1 AST + Pass 2 Waterfalls + Pass 3 Causal)\n"
                "   • Type  'a' + [Enter] to Sweep & Harvest ALL Workspace Tabs automatically\n"
                "   • Type  's' + [Enter] for Fast Static Harvest Only (Pass 1 + Screenshots, ~1s)\n"
                "   • Type  'q' + [Enter] to Quit\n"
                "   Choice > "
            )
            choice = cmd.strip().lower()
            if choice == "q":
                break
            page = context.pages[-1]
            cdp = await context.new_cdp_session(page)
            if choice == "a":
                await harvest_all_workspace_tabs(page, cdp)
            else:
                await harvest_active_screen(page, cdp, run_pass_2=(choice != "s"))


if __name__ == "__main__":
    asyncio.run(main())
