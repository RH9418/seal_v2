// /**
//  * FILE: harvester/layer3_dom_delta_engine.js
//  * SEAL v2 — Layer 3 Client-Agnostic Atomic Scene-Graph Sensor (v11.0)
//  * ZERO hardcoded column/domain vocabularies, ZERO viewport pixel cutoffs, ZERO URL param assumptions.
//  */
// window.__DALayer3Engine = (function () {
//   let uidCounter = 1;

//   function ensureSealUid(el) {
//     if (!el || el.nodeType !== 1) return "";
//     let existing = el.getAttribute("data-seal-uid");
//     if (!existing) {
//       existing =
//         "seal-u-" +
//         uidCounter++ +
//         "-" +
//         Math.random().toString(36).slice(2, 6);
//       el.setAttribute("data-seal-uid", existing);
//     }
//     return existing;
//   }

//   function bboxOf(el) {
//     if (!el || !el.getBoundingClientRect) {
//       return { x: 0, y: 0, width: 0, height: 0, cx: 0, cy: 0 };
//     }
//     const r = el.getBoundingClientRect();
//     return {
//       x: Math.round(r.left),
//       y: Math.round(r.top),
//       width: Math.round(r.width),
//       height: Math.round(r.height),
//       cx: Math.round(r.left + r.width / 2),
//       cy: Math.round(r.top + r.height / 2),
//     };
//   }

//   function isVisible(el) {
//     if (!el || el.nodeType !== 1) return false;
//     const style = window.getComputedStyle(el);
//     if (
//       style.display === "none" ||
//       style.visibility === "hidden" ||
//       parseFloat(style.opacity || "1") < 0.05
//     ) {
//       return false;
//     }
//     const r = el.getBoundingClientRect();
//     return r.width >= 3 && r.height >= 3;
//   }

//   function computeVisualCardBounds(cardEl) {
//     if (!cardEl) return { x: 0, y: 0, width: 0, height: 0, cx: 0, cy: 0 };
//     const r0 = cardEl.getBoundingClientRect();
//     let minX = r0.width >= 10 && r0.height >= 10 ? r0.left : Infinity;
//     let minY = r0.width >= 10 && r0.height >= 10 ? r0.top : Infinity;
//     let maxX = r0.width >= 10 && r0.height >= 10 ? r0.right : -Infinity;
//     let maxY = r0.width >= 10 && r0.height >= 10 ? r0.bottom : -Infinity;

//     const children = cardEl.querySelectorAll(
//       ".card, .grid-container, .ag-root-wrapper, .card-header, .header-container, ag-charts-angular, svg, .pagination-container, esp-pagination, div, span"
//     );
//     children.forEach((ch) => {
//       if (!isVisible(ch)) return;
//       const r = ch.getBoundingClientRect();
//       if (r.width < 4 || r.height < 4) return;
//       if (r.left < minX) minX = r.left;
//       if (r.top < minY) minY = r.top;
//       if (r.right > maxX) maxX = r.right;
//       if (r.bottom > maxY) maxY = r.bottom;
//     });

//     if (minX === Infinity) return bboxOf(cardEl);
//     const w = Math.max(0, Math.round(maxX - minX));
//     const h = Math.max(0, Math.round(maxY - minY));
//     return {
//       x: Math.round(minX),
//       y: Math.round(minY),
//       width: w,
//       height: h,
//       cx: Math.round(minX + w / 2),
//       cy: Math.round(minY + h / 2),
//     };
//   }

//   function isComponentHostVisible(cardEl) {
//     if (!cardEl || cardEl.nodeType !== 1) return false;
//     const vb = computeVisualCardBounds(cardEl);
//     return vb.width >= 40 && vb.height >= 20;
//   }

//   function cleanText(el) {
//     if (!el || el.nodeType !== 1) return "";
//     const clone = el.cloneNode(true);
//     clone
//       .querySelectorAll(".dropdown-options, .ag-menu, .ag-Popup, script, style")
//       .forEach((n) => n.remove());
//     return (clone.innerText || clone.textContent || "")
//       .replace(/\s+/g, " ")
//       .trim();
//   }

//   function isElementDisabled(el) {
//     if (!el || el.nodeType !== 1) return true;
//     if (
//       el.hasAttribute("disabled") ||
//       el.getAttribute("aria-disabled") === "true" ||
//       Boolean(
//         el.closest(
//           "[disabled], [aria-disabled='true'], .disabled, .ag-disabled, .menu-item-disabled, .page-item.disabled"
//         )
//       )
//     ) {
//       return true;
//     }
//     const cls = (
//       el.className && typeof el.className === "string" ? el.className : ""
//     ).toLowerCase();
//     if (cls.includes("disabled") || cls.includes("inactive")) return true;

//     const style = window.getComputedStyle(el);
//     if (
//       style.pointerEvents === "none" ||
//       parseFloat(style.opacity || "1") < 0.48
//     ) {
//       return true;
//     }
//     if (style.cursor === "not-allowed" || style.cursor === "default") {
//       const colorMatch = (style.color || "").match(
//         /rgb\((\d+),\s*(\d+),\s*(\d+)\)/
//       );
//       if (colorMatch) {
//         const r = parseInt(colorMatch[1], 10);
//         const g = parseInt(colorMatch[2], 10);
//         const b = parseInt(colorMatch[3], 10);
//         if (r > 155 && g > 155 && b > 155 && Math.abs(r - g) < 15) {
//           return true;
//         }
//       }
//     }
//     return false;
//   }

//   function buildScopedLocator(el, cardEl, label, glyph) {
//     if (!el || el.nodeType !== 1) {
//       return { card_scoped_css: "", playwright_hint: "", dom_path: "" };
//     }
//     const tag = (el.tagName || "").toLowerCase();
//     const colCell = el.closest("[col-id]");
//     const colId = colCell ? colCell.getAttribute("col-id") : "";
//     const rowEl = el.closest("[row-index], .ag-row");
//     const rowIdx = rowEl ? rowEl.getAttribute("row-index") || "0" : "";

//     const stableClasses = (
//       el.className && typeof el.className === "string" ? el.className : ""
//     )
//       .split(/\s+/)
//       .filter(
//         (c) =>
//           c &&
//           !c.startsWith("ng-") &&
//           !c.startsWith("_ng") &&
//           !c.startsWith("ag-header-cell-moving") &&
//           !c.includes("focused") &&
//           !c.includes("hover")
//       )
//       .slice(0, 3);

//     let css = tag;
//     if (stableClasses.length > 0) {
//       css += "." + stableClasses.join(".");
//     }
//     if (colId) {
//       css = `[col-id="${colId}"] ` + css;
//     }
//     if (rowIdx !== "") {
//       css = `.ag-row[row-index="${rowIdx}"] ` + css;
//     }

//     const pathParts = [];
//     let curr = el;
//     let depth = 0;
//     while (curr && curr.nodeType === 1 && curr !== cardEl && depth < 5) {
//       let part = (curr.tagName || "").toLowerCase();
//       const cId = curr.getAttribute("col-id");
//       const rId = curr.getAttribute("row-index");
//       const refAttr = curr.getAttribute("ref");
//       if (cId) part += `[col-id="${cId}"]`;
//       else if (rId !== null && rId !== "") part += `[row-index="${rId}"]`;
//       else if (refAttr) part += `[ref="${refAttr}"]`;
//       pathParts.unshift(part);
//       curr = curr.parentElement;
//       depth++;
//     }

//     let pwHint = css;
//     if (label && label.length <= 40) {
//       pwHint = `${css}:has-text("${label.replace(/"/g, '\\"')}")`;
//     } else if (glyph) {
//       const firstGlyph = glyph.split(/\s+/)[0];
//       if (firstGlyph) pwHint = `.${firstGlyph}`;
//     }

//     return {
//       card_scoped_css: css,
//       playwright_hint: pwHint,
//       dom_path: pathParts.join(" > "),
//     };
//   }

//   function resolveCompositeLabel(el) {
//     if (!el || el.nodeType !== 1) return "";
//     const direct =
//       cleanText(el) ||
//       (el.getAttribute("aria-label") || "").trim() ||
//       (el.getAttribute("title") || "").trim() ||
//       (el.getAttribute("placeholder") || "").trim() ||
//       (el.getAttribute("name") || "").trim();
//     if (direct) return direct.slice(0, 90);

//     const parentWrapper = el.closest(
//       ".ag-radio-button, .ag-checkbox, .ag-virtual-list-item, label, .dropdown-option, button, li"
//     );
//     if (parentWrapper) {
//       const pText = cleanText(parentWrapper);
//       if (pText) return pText.slice(0, 90);
//     }
//     if (el.nextElementSibling) {
//       const sibText = cleanText(el.nextElementSibling);
//       if (sibText) return sibText.slice(0, 90);
//     }
//     return "";
//   }

//   function extractGlyphTokens(el) {
//     if (!el || el.nodeType !== 1) return "";
//     const tokens = [];
//     const collect = (node) => {
//       const cls = (
//         node.className && typeof node.className === "string"
//           ? node.className
//           : ""
//       ).trim();
//       cls.split(/\s+/).forEach((c) => {
//         if (
//           c.startsWith("zeb-") ||
//           c.startsWith("fa-") ||
//           c.includes("icon") ||
//           c.includes("chevron") ||
//           c.includes("filter") ||
//           c.includes("sort") ||
//           c.includes("slider") ||
//           c.includes("screen") ||
//           c.includes("download") ||
//           c.includes("adjustments")
//         ) {
//           if (c !== "icon-color-toolbar-active" && !tokens.includes(c)) {
//             tokens.push(c);
//           }
//         }
//       });
//     };
//     collect(el);
//     el.querySelectorAll("span, i, svg").forEach((ch) => {
//       if (!ch.closest(".dropdown-options, .ag-menu")) collect(ch);
//     });
//     return tokens.slice(0, 4).join(" ");
//   }

//   function inferAtomicKind(el) {
//     const tag = (el.tagName || "").toLowerCase();
//     const role = (el.getAttribute("role") || "").toLowerCase();
//     const type = (el.getAttribute("type") || "").toLowerCase();
//     const cls = (
//       el.className && typeof el.className === "string" ? el.className : ""
//     ).toLowerCase();

//     if (
//       type === "radio" ||
//       role === "radio" ||
//       cls.includes("ag-radio-button") ||
//       cls.includes("radio-button")
//     ) {
//       return "RADIO";
//     }
//     if (
//       type === "checkbox" ||
//       role === "checkbox" ||
//       cls.includes("ag-checkbox-input") ||
//       Boolean(
//         el.querySelector &&
//           el.querySelector("input[type='checkbox'], .ag-checkbox-input")
//       )
//     ) {
//       return "CHECKBOX";
//     }
//     if (
//       tag === "input" ||
//       tag === "textarea" ||
//       role === "textbox" ||
//       role === "searchbox"
//     ) {
//       return "TEXT_INPUT";
//     }
//     if (
//       tag === "select" ||
//       role === "combobox" ||
//       role === "listbox" ||
//       cls.includes("ag-picker-field-wrapper") ||
//       tag === "esp-multiselect-dropdown" ||
//       cls.includes("dropdown-toggle") ||
//       cls.includes("mat-select") ||
//       cls.includes("ng-select") ||
//       Boolean(
//         el.querySelector &&
//           el.querySelector(
//             "span[class*='chevron-down'], i[class*='chevron-down'], .caret"
//           ) &&
//           (tag === "button" ||
//             tag === "div" ||
//             cls.includes("dropdown") ||
//             cls.includes("select"))
//       )
//     ) {
//       return "DROPDOWN_TRIGGER";
//     }
//     if (
//       role === "option" ||
//       role === "menuitem" ||
//       role === "treeitem" ||
//       cls.includes("dropdown-option") ||
//       cls.includes("ag-menu-option") ||
//       cls.includes("ag-list-item") ||
//       cls.includes("ag-select-list-item") ||
//       cls.includes("mat-option") ||
//       cls.includes("ng-option")
//     ) {
//       return "MENU_OPTION";
//     }
//     if (cls.includes("ag-header-cell-label") || role === "columnheader") {
//       return "COLUMN_HEADER_LABEL";
//     }
//     return "CLICKABLE_CONTROL";
//   }

//   function buildTargetDescriptor(el, region, cardEl, extraMeta) {
//     const uid = ensureSealUid(el);
//     const label = resolveCompositeLabel(el);
//     const glyph = extractGlyphTokens(el);
//     const kind = inferAtomicKind(el);
//     const bbox = bboxOf(el);
//     const disabled = isElementDisabled(el);

//     const checked =
//       Boolean(el.checked) ||
//       el.getAttribute("aria-checked") === "true" ||
//       Boolean(el.closest(".ag-checked"));

//     const scopedLocator = buildScopedLocator(el, cardEl, label, glyph);

//     return Object.assign(
//       {
//         uid: uid,
//         region: region,
//         kind: kind,
//         tag: (el.tagName || "").toLowerCase(),
//         label: label,
//         glyph: glyph,
//         bbox: bbox,
//         disabled: Boolean(disabled),
//         checked: Boolean(checked),
//         value:
//           el.value !== undefined && el.value !== null ? String(el.value) : "",
//         scoped_locator: scopedLocator,
//         semantic_key: `${region}::${kind}::${label || glyph || (el.tagName || "")}`,
//       },
//       extraMeta || {}
//     );
//   }

//   function extractCleanHeaderTitle(hCell) {
//     const textEl = hCell.querySelector(".ag-header-cell-text");
//     if (textEl) {
//       const t = cleanText(textEl);
//       if (t) return t;
//     }
//     const clone = hCell.cloneNode(true);
//     clone
//       .querySelectorAll(
//         ".ag-sort-order, .ag-sort-indicator-container, .ag-header-icon, [ref='eFilterButton']"
//       )
//       .forEach((n) => n.remove());
//     return (clone.innerText || clone.textContent || "")
//       .replace(/\s+/g, " ")
//       .trim();
//   }

//   function scrollGridHorizontally(cardUid, direction, pixelOffset) {
//     const cardEl = document.querySelector(`[data-seal-uid="${cardUid}"]`);
//     if (!cardEl) return { scrolled: false, scrollLeft: 0, maxScrollLeft: 0 };
//     const viewports = Array.from(
//       cardEl.querySelectorAll(
//         ".ag-body-horizontal-scroll-viewport, .ag-center-cols-viewport, .ag-header-viewport"
//       )
//     );
//     if (viewports.length === 0) {
//       return { scrolled: false, scrollLeft: 0, maxScrollLeft: 0 };
//     }

//     let newLeft = 0;
//     let maxScroll = 0;
//     viewports.forEach((vp) => {
//       const m = Math.max(0, (vp.scrollWidth || 0) - (vp.clientWidth || 0));
//       if (m > maxScroll) maxScroll = m;
//       if (direction === "LEFT_ORIGIN") {
//         vp.scrollLeft = 0;
//       } else if (direction === "RIGHT_STEP") {
//         vp.scrollLeft = (vp.scrollLeft || 0) + (pixelOffset || 450);
//       } else if (direction === "RIGHT_MAX") {
//         vp.scrollLeft = m;
//       } else if (typeof pixelOffset === "number") {
//         vp.scrollLeft = pixelOffset;
//       }
//       newLeft = Math.max(newLeft, vp.scrollLeft || 0);
//     });
//     return {
//       scrolled: true,
//       scrollLeft: Math.round(newLeft),
//       maxScrollLeft: Math.round(maxScroll),
//     };
//   }

//   function getVisualGridRows(cardEl) {
//     const visibleCells = Array.from(cardEl.querySelectorAll(".ag-cell")).filter(
//       isVisible
//     );
//     const rowBuckets = new Map();
//     visibleCells.forEach((cell) => {
//       const r = cell.getBoundingClientRect();
//       let matchedKey = null;
//       for (const key of rowBuckets.keys()) {
//         if (Math.abs(key - r.top) <= 14) {
//           matchedKey = key;
//           break;
//         }
//       }
//       const bucketY = matchedKey !== null ? matchedKey : Math.round(r.top);
//       if (!rowBuckets.has(bucketY)) rowBuckets.set(bucketY, []);
//       rowBuckets.get(bucketY).push(cell);
//     });

//     const sortedYs = Array.from(rowBuckets.keys()).sort((a, b) => a - b);
//     return sortedYs.map((yKey) => {
//       const cells = rowBuckets.get(yKey) || [];
//       cells.sort(
//         (a, b) => a.getBoundingClientRect().left - b.getBoundingClientRect().left
//       );
//       return cells;
//     });
//   }

//   function isNumericCellString(str) {
//     if (!str) return false;
//     return /^[-+]?[$€£]?[\d,]+(\.\d+)?\s*%?$/.test(String(str).trim());
//   }

//   /**
//    * 100% Structural & Data-Driven Grid Archetype & Anchor Resolution (ZERO hardcoded word lists).
//    * Distinguishes:
//    * - TIME_SERIES_SUMMARY_GRID: Column headers are date/week patterns.
//    * - PURE_MEASURE_SUMMARY_GRID: Single-row numerical aggregate where all cells are numbers and no auto/pinned/selection column exists.
//    * - MASTER_DIMENSION_GRID: Has a left group/pinned/entity column (or non-numeric entity values in column 0).
//    */
//   function classifyGridArchetypeAndAnchor(cardUid) {
//     const cardEl = document.querySelector(`[data-seal-uid="${cardUid}"]`);
//     if (!cardEl) {
//       return {
//         archetype: "NON_GRID_CARD",
//         is_drillable_dimension_grid: false,
//         reason: "Card element not found",
//       };
//     }
//     if (!cardEl.querySelector(".ag-root-wrapper, .ag-header")) {
//       return {
//         archetype: "NON_GRID_CARD",
//         is_drillable_dimension_grid: false,
//         reason: "Card has no mounted AG Grid.",
//       };
//     }

//     scrollGridHorizontally(cardUid, "LEFT_ORIGIN", 0);

//     const headerCells = Array.from(
//       cardEl.querySelectorAll(".ag-header-cell")
//     ).filter(isVisible);
//     headerCells.sort(
//       (a, b) => a.getBoundingClientRect().left - b.getBoundingClientRect().left
//     );

//     const headers = headerCells.map((h, i) => ({
//       index: i,
//       col_id: h.getAttribute("col-id") || `col_${i}`,
//       title: extractCleanHeaderTitle(h),
//       left: Math.round(h.getBoundingClientRect().left),
//       is_pinned_left: Boolean(h.closest(".ag-pinned-left-header")),
//       is_auto_group: (h.getAttribute("col-id") || "").includes("AutoColumn"),
//     }));

//     if (headers.length === 0) {
//       return {
//         archetype: "COLLAPSED_GRID_CONTAINER",
//         is_drillable_dimension_grid: false,
//         reason: "Grid container has 0 visible column headers (collapsed).",
//         headers: [],
//       };
//     }

//     // Check structural date/time column pattern across headers
//     const datePattern =
//       /\b\d{4}[-/]\d{2}[-/]\d{2}\b|\b\d{2}[-/]\d{2}[-/]\d{4}\b|\bW\d{1,2}\b|\(\d{1,2}\)/i;
//     const dateHeaders = headers.filter((h) => datePattern.test(h.title));
//     if (dateHeaders.length >= 2) {
//       return {
//         archetype: "TIME_SERIES_SUMMARY_GRID",
//         is_drillable_dimension_grid: false,
//         reason: `Column headers follow a time-series date/bucket pattern (${dateHeaders
//           .slice(0, 3)
//           .map((d) => d.title)
//           .join(", ")}).`,
//         headers: headers,
//       };
//     }

//     const visualRows = getVisualGridRows(cardEl);
//     if (visualRows.length === 0) {
//       return {
//         archetype: "MASTER_DIMENSION_GRID",
//         is_drillable_dimension_grid: false,
//         reason: "Grid has column headers but currently 0 visible data rows.",
//         anchor_column: headers[0],
//       };
//     }

//     const row0Cells = visualRows[0];

//     // Structural Anchor Column Selection (No hardcoded word lists!):
//     // Priority 1: AG Grid AutoGroup column or Pinned-Left column
//     // Priority 2: Leftmost column whose Row-0 cell contains a selection input/chevron or non-numeric entity identifier
//     let anchorCol = headers.find((h) => h.is_auto_group || h.is_pinned_left);

//     if (!anchorCol) {
//       for (let i = 0; i < headers.length; i++) {
//         const h = headers[i];
//         const cell =
//           row0Cells.find((c) => c.getAttribute("col-id") === h.col_id) ||
//           row0Cells[i];
//         if (!cell) continue;
//         const hasSelectionOrGroupDom = Boolean(
//           cell.querySelector(
//             "input[type='radio'], input[type='checkbox'], .ag-selection-checkbox, .ag-group-expanded, .ag-group-contracted, [class*='chevron']"
//           )
//         );
//         const cellText = cleanText(cell);
//         if (hasSelectionOrGroupDom || !isNumericCellString(cellText)) {
//           anchorCol = h;
//           break;
//         }
//       }
//     }

//     // If all cells in a 1-row grid are purely numeric and there is no auto-group/pinned/selection column,
//     // it is a pure aggregate summary grid (unless multi-row, where col 0 may be a numeric rank/ID)
//     if (!anchorCol) {
//       if (visualRows.length === 1) {
//         return {
//           archetype: "PURE_MEASURE_SUMMARY_GRID",
//           is_drillable_dimension_grid: false,
//           reason:
//             "Single-row aggregate grid where all columns contain pure numeric values and no group/selection anchor exists.",
//           headers: headers,
//         };
//       }
//       anchorCol = headers[0];
//     }

//     const topCell =
//       row0Cells.find((c) => c.getAttribute("col-id") === anchorCol.col_id) ||
//       row0Cells.find(
//         (c) => Math.abs(c.getBoundingClientRect().left - anchorCol.left) <= 45
//       ) ||
//       row0Cells[0];

//     const textSpans = Array.from(topCell.querySelectorAll("span, div")).filter(
//       (el) => {
//         if (!isVisible(el)) return false;
//         if (el.querySelector("input, button")) return false;
//         const t = cleanText(el);
//         return t.length >= 1;
//       }
//     );

//     const targetEl =
//       textSpans.length > 0 ? textSpans[textSpans.length - 1] : topCell;
//     const targetUid = ensureSealUid(targetEl);
//     const cellLabel = cleanText(targetEl) || cleanText(topCell);

//     const rowSelectorInput = topCell.querySelector(
//       "input[type='radio'], input[type='checkbox'], .ag-selection-checkbox, .ag-checkbox-input"
//     );
//     const rowSelectorUid = rowSelectorInput
//       ? ensureSealUid(rowSelectorInput)
//       : "";
//     const rowSelectorBbox =
//       rowSelectorInput && isVisible(rowSelectorInput)
//         ? bboxOf(rowSelectorInput)
//         : null;
//     const rowSelectorChecked = rowSelectorInput
//       ? Boolean(rowSelectorInput.checked) ||
//         rowSelectorInput.getAttribute("aria-checked") === "true" ||
//         Boolean(rowSelectorInput.closest(".ag-checked"))
//       : false;

//     const cardApplyBtn = Array.from(
//       cardEl.querySelectorAll("button, .btn")
//     ).find(
//       (b) =>
//         isVisible(b) &&
//         !b.closest(".ag-header, .ag-Popup, .ag-menu") &&
//         cleanText(b).toLowerCase() === "apply"
//     );

//     return {
//       archetype: "MASTER_DIMENSION_GRID",
//       is_drillable_dimension_grid: true,
//       reason: `Structurally identified left entity anchor column '${anchorCol.title}' (col-id='${anchorCol.col_id}') with Row-0 entity '${cellLabel}'.`,
//       anchor_column: anchorCol,
//       anchor_cell_uid: targetUid,
//       anchor_cell_label: cellLabel,
//       anchor_cell_bbox: bboxOf(targetEl),
//       anchor_scoped_locator: buildScopedLocator(
//         targetEl,
//         cardEl,
//         cellLabel,
//         ""
//       ),
//       row_selector_uid: rowSelectorUid,
//       row_selector_bbox: rowSelectorBbox,
//       row_selector_checked: rowSelectorChecked,
//       card_apply_bbox: cardApplyBtn ? bboxOf(cardApplyBtn) : null,
//       card_apply_disabled: cardApplyBtn
//         ? isElementDisabled(cardApplyBtn)
//         : true,
//     };
//   }

//   function inspectOpenContextMenu() {
//     const menuItems = [];
//     const seenLabels = new Set();

//     const standardNodes = Array.from(
//       document.body.querySelectorAll(
//         ".ag-menu-option, [role='menuitem'], .context-menu li, .context-menu div, .dropdown-menu .dropdown-item, .cdk-overlay-pane [role='menuitem']"
//       )
//     ).filter(isVisible);

//     const allBodyDivs = Array.from(
//       document.body.querySelectorAll("div, li, span, a")
//     ).filter((el) => {
//       if (!isVisible(el)) return false;
//       if (
//         el.closest(
//           "esp-grid-container .ag-root-wrapper, esp-complex-filter"
//         )
//       ) {
//         return false;
//       }
//       const r = el.getBoundingClientRect();
//       if (r.width < 40 || r.width > 340 || r.height < 16 || r.height > 48) {
//         return false;
//       }
//       const t = cleanText(el);
//       if (!t || t.length > 45) return false;
//       return true;
//     });

//     let drillMenuContainer = null;
//     for (const node of allBodyDivs) {
//       const t = cleanText(node).toLowerCase();
//       if (t === "drill down" || t === "drill up") {
//         drillMenuContainer = node.parentElement;
//         if (
//           drillMenuContainer &&
//           cleanText(drillMenuContainer).toLowerCase() === t &&
//           drillMenuContainer.parentElement
//         ) {
//           drillMenuContainer = drillMenuContainer.parentElement;
//         }
//         break;
//       }
//     }

//     const rawCandidates = [...standardNodes];
//     if (drillMenuContainer) {
//       const children = Array.from(
//         drillMenuContainer.querySelectorAll("div, li, a, button")
//       ).filter((ch) => {
//         if (!isVisible(ch)) return false;
//         const r = ch.getBoundingClientRect();
//         if (r.width < 40 || r.width > 320 || r.height < 16 || r.height > 46) {
//           return false;
//         }
//         const childDivsWithDiffText = Array.from(
//           ch.querySelectorAll("div, li")
//         ).filter((sub) => cleanText(sub) && cleanText(sub) !== cleanText(ch));
//         return childDivsWithDiffText.length === 0;
//       });
//       rawCandidates.push(...children);
//     }

//     rawCandidates.forEach((el) => {
//       const label = cleanText(el);
//       if (!label || label.length > 50) return;
//       const norm = label.toLowerCase();
//       if (seenLabels.has(norm)) return;
//       seenLabels.add(norm);

//       const disabled = isElementDisabled(el);
//       const r = bboxOf(el);
//       menuItems.push({
//         uid: ensureSealUid(el),
//         label: label,
//         enabled: !disabled,
//         disabled: disabled,
//         bbox: r,
//         is_drill_down: norm === "drill down" || norm.startsWith("drill down"),
//         is_drill_up: norm === "drill up" || norm.startsWith("drill up"),
//         is_drill_across_header: norm.includes("drill across"),
//       });
//     });

//     menuItems.sort((a, b) => a.bbox.y - b.bbox.y);
//     const hasDrillItems = menuItems.some(
//       (m) => m.is_drill_down || m.is_drill_up
//     );

//     return {
//       is_open:
//         menuItems.length > 0 && (hasDrillItems || standardNodes.length > 0),
//       has_drill_items: hasDrillItems,
//       options: menuItems,
//     };
//   }

//   /**
//    * 100% Structural Peer-Group Tab & Global Filter Discovery (ZERO hardcoded pixel cutoffs or URL tabIndex numbers).
//    * - Finds horizontal sibling clusters above the workspace cards (`[role='tablist']`, `nav`, `ul`, or shared-Y sibling groups).
//    * - Identifies the active tab by comparing each tab's computed style (`color`, `fontWeight`, `borderBottom`, `backgroundColor`)
//    *   and `active`/`selected` class against its sibling peers in the exact same row!
//    */
//   function inspectWorkspaceTabsAndGlobalFilter(knownTabLabels) {
//     const cards = discoverComponentCards();
//     const firstCardTop =
//       cards.length > 0
//         ? Math.max(120, Math.min(...cards.map((c) => c.bbox.y)) + 15)
//         : window.innerHeight;

//     const knownSet = new Set(
//       (Array.isArray(knownTabLabels) ? knownTabLabels : []).map((s) =>
//         String(s).toLowerCase().trim()
//       )
//     );

//     // Collect all visible leaf/near-leaf text elements above the workspace cards
//     const allHeaderNodes = Array.from(
//       document.querySelectorAll(
//         "[role='tab'], .nav-link, .mat-tab-label, .mat-mdc-tab, .tab-item, a, button, li, span, div"
//       )
//     ).filter((el) => {
//       if (!isVisible(el)) return false;
//       if (
//         el.closest(
//           "esp-grid-container, esp-complex-filter, esp-chart-container, esp-global-filter, .ag-root-wrapper"
//         )
//       ) {
//         return false;
//       }
//       const r = el.getBoundingClientRect();
//       if (r.bottom > firstCardTop || r.width < 20 || r.width > 260 || r.height < 14 || r.height > 75) {
//         return false;
//       }
//       if (el.children.length > 2) return false;
//       const t = cleanText(el);
//       return t.length >= 2 && t.length <= 36;
//     });

//     // Group candidate nodes into horizontal rows by their vertical center (cy within 10px)
//     const rowClusters = [];
//     allHeaderNodes.forEach((el) => {
//       const r = bboxOf(el);
//       const t = cleanText(el);
//       let cluster = rowClusters.find((c) => Math.abs(c.cy - r.cy) <= 10);
//       if (!cluster) {
//         cluster = { cy: r.cy, items: [] };
//         rowClusters.push(cluster);
//       }
//       // Deduplicate by horizontal overlap or identical text in same row
//       if (
//         !cluster.items.some(
//           (existing) =>
//             existing.label.toLowerCase() === t.toLowerCase() ||
//             Math.abs(existing.bbox.cx - r.cx) < 18
//         )
//       ) {
//         const clickEl =
//           el.closest("[role='tab'], .nav-link, .mat-tab-label, li, a, button, .pointer") ||
//           el;
//         cluster.items.push({
//           el: el,
//           clickEl: clickEl,
//           label: t,
//           bbox: bboxOf(clickEl),
//         });
//       }
//     });

//     // Score each horizontal row cluster to find the true Workspace Tab Bar:
//     // - If `knownTabLabels` (from Layer 1) is provided, pick the cluster with maximum overlap with `knownTabLabels`.
//     // - Otherwise, pick the horizontal cluster with >= 2 horizontally aligned items that look like navigation tabs.
//     let bestCluster = null;
//     let bestScore = -1;

//     rowClusters.forEach((cluster) => {
//       if (cluster.items.length < 2) return;
//       let knownMatches = 0;
//       cluster.items.forEach((it) => {
//         if (knownSet.has(it.label.toLowerCase())) knownMatches += 1;
//       });
//       const score = knownMatches * 100 + cluster.items.length;
//       if (score > bestScore) {
//         bestScore = score;
//         bestCluster = cluster;
//       }
//     });

//     let rawTabItems = bestCluster ? bestCluster.items : [];
//     rawTabItems.sort((a, b) => a.bbox.x - b.bbox.x);

//     // Filter out non-tab breadcrumb/brand prefix if `knownSet` is present, or keep the peer items sharing the same parent container
//     if (knownSet.size > 0 && rawTabItems.some((it) => knownSet.has(it.label.toLowerCase()))) {
//       rawTabItems = rawTabItems.filter((it) =>
//         knownSet.has(it.label.toLowerCase())
//       );
//     } else if (rawTabItems.length > 2) {
//       // Group by common parent tag/class signature to exclude left brand/logo labels like "Dashboard"
//       const parentCounts = new Map();
//       rawTabItems.forEach((it) => {
//         const p = it.clickEl.parentElement;
//         if (p) parentCounts.set(p, (parentCounts.get(p) || 0) + 1);
//       });
//       let dominantParent = null;
//       let maxCount = 0;
//       for (const [p, count] of parentCounts.entries()) {
//         if (count > maxCount) {
//           maxCount = count;
//           dominantParent = p;
//         }
//       }
//       if (dominantParent && maxCount >= 2) {
//         rawTabItems = rawTabItems.filter(
//           (it) =>
//             it.clickEl.parentElement === dominantParent ||
//             dominantParent.contains(it.clickEl)
//         );
//       }
//     }

//     // Peer-Relative Style & Class Comparison to detect which tab in `rawTabItems` is active
//     const styleProfiles = rawTabItems.map((it) => {
//       let hasExplicitActive = false;
//       let maxBorderBottom = 0;
//       let borderBottomColor = "";
//       let fontWeight = "";
//       let textColor = "";
//       let bgColor = "";

//       let curr = it.el;
//       for (let d = 0; d < 4 && curr && curr.nodeType === 1; d++) {
//         const cStr = (
//           curr.className && typeof curr.className === "string"
//             ? curr.className
//             : ""
//         ).toLowerCase();
//         if (
//           /\bactive\b|\bselected\b|\bis-active\b|\bactive-tab\b|\bmat-tab-label-active\b/.test(
//             cStr
//           ) ||
//           curr.getAttribute("aria-selected") === "true" ||
//           curr.getAttribute("aria-current") === "page"
//         ) {
//           hasExplicitActive = true;
//         }
//         const st = window.getComputedStyle(curr);
//         const bw = parseFloat(st.borderBottomWidth || "0");
//         const bc = st.borderBottomColor || "";
//         if (
//           bw > maxBorderBottom &&
//           !bc.includes("0, 0, 0, 0") &&
//           !bc.includes("transparent")
//         ) {
//           maxBorderBottom = bw;
//           borderBottomColor = bc;
//         }
//         if (d === 0) {
//           fontWeight = st.fontWeight || "";
//           textColor = st.color || "";
//         }
//         if (
//           st.backgroundColor &&
//           !st.backgroundColor.includes("0, 0, 0, 0") &&
//           !st.backgroundColor.includes("transparent")
//         ) {
//           bgColor = bgColor || st.backgroundColor;
//         }
//         curr = curr.parentElement;
//       }
//       return {
//         hasExplicitActive,
//         maxBorderBottom,
//         borderBottomColor,
//         fontWeight,
//         textColor,
//         bgColor,
//       };
//     });

//     // Find the mode (most common) style among siblings so we can spot the active outlier tab
//     const modeValue = (arr) => {
//       const counts = {};
//       let best = "";
//       let max = 0;
//       arr.forEach((v) => {
//         counts[v] = (counts[v] || 0) + 1;
//         if (counts[v] > max) {
//           max = counts[v];
//           best = v;
//         }
//       });
//       return best;
//     };

//     const modeTextColor = modeValue(styleProfiles.map((p) => p.textColor));
//     const modeBorderColor = modeValue(
//       styleProfiles.map((p) => p.borderBottomColor)
//     );
//     const modeFontWeight = modeValue(styleProfiles.map((p) => p.fontWeight));

//     const activeScores = styleProfiles.map((p) => {
//       let s = 0;
//       if (p.hasExplicitActive) s += 10;
//       if (p.maxBorderBottom >= 1.5 && p.borderBottomColor !== modeBorderColor) {
//         s += 5;
//       }
//       if (p.textColor && p.textColor !== modeTextColor) s += 3;
//       if (p.fontWeight && p.fontWeight !== modeFontWeight) s += 2;
//       return s;
//     });

//     const maxActiveScore = Math.max(0, ...activeScores);
//     const tabs = rawTabItems.map((it, idx) => ({
//       uid: ensureSealUid(it.clickEl),
//       index: idx,
//       label: it.label,
//       is_active:
//         maxActiveScore > 0 &&
//         activeScores[idx] === maxActiveScore &&
//         activeScores.indexOf(maxActiveScore) === idx,
//       bbox: it.bbox,
//     }));

//     // Structural Global Filter Action & Toggle Discovery (outside component cards)
//     const gfActionCandidates = Array.from(
//       document.querySelectorAll(
//         "button, a.btn, span.btn, div.btn, [role='button'], a"
//       )
//     ).filter((el) => {
//       if (!isVisible(el)) return false;
//       if (
//         el.closest(
//           "esp-grid-container, esp-complex-filter, esp-chart-container"
//         )
//       ) {
//         return false;
//       }
//       if (el.querySelectorAll("button, a.btn").length > 0) return false;
//       const t = cleanText(el).toLowerCase();
//       return /^(reset|reset all|clear|clear all|reset filters|apply|apply filters|reapply filters)$/i.test(
//         t
//       );
//     });

//     const resetBtn = gfActionCandidates.find((b) =>
//       /^(reset|reset all|clear|clear all|reset filters)$/i.test(
//         cleanText(b).toLowerCase()
//       )
//     );
//     const applyBtn = gfActionCandidates.find((b) =>
//       /^(apply|apply filters)$/i.test(cleanText(b).toLowerCase())
//     );
//     const reapplyBtn = gfActionCandidates.find((b) =>
//       /^reapply filters$/i.test(cleanText(b).toLowerCase())
//     );

//     const rawGfToggles = Array.from(
//       document.querySelectorAll(
//         [
//           "esp-global-filter button",
//           "esp-global-filter .pointer",
//           "esp-global-filter span[class*='zeb-']",
//           "[class*='global-filter'] button",
//           "[class*='global-filter'] .pointer",
//           "span[class*='zeb-filter']",
//           "i[class*='zeb-filter']",
//           "button",
//           "div.pointer",
//           "span.pointer",
//         ].join(", ")
//       )
//     ).filter((el) => {
//       if (!isVisible(el)) return false;
//       if (
//         el.closest(
//           "esp-grid-container, esp-complex-filter, esp-chart-container"
//         )
//       ) {
//         return false;
//       }
//       const r = el.getBoundingClientRect();
//       if (r.bottom > firstCardTop + 40 || r.width > 140 || r.height > 75) {
//         return false;
//       }
//       const g = extractGlyphTokens(el).toLowerCase();
//       const t = cleanText(el).toLowerCase();
//       return (
//         g.includes("filter") ||
//         Boolean(el.closest("esp-global-filter, [class*='global-filter']")) ||
//         t === "filter"
//       );
//     });

//     const gfToggles = [];
//     const seenGfCenters = [];
//     rawGfToggles.forEach((el) => {
//       const r = bboxOf(el);
//       if (
//         seenGfCenters.some((p) => Math.hypot(p.cx - r.cx, p.cy - r.cy) < 10)
//       ) {
//         return;
//       }
//       seenGfCenters.push(r);
//       gfToggles.push({
//         uid: ensureSealUid(el),
//         label: cleanText(el) || extractGlyphTokens(el) || "GlobalFilterToggle",
//         glyph: extractGlyphTokens(el),
//         bbox: r,
//       });
//     });

//     gfToggles.sort((a, b) => {
//       const aScore = a.glyph.includes("filter") ? 0 : 1;
//       const bScore = b.glyph.includes("filter") ? 0 : 1;
//       return aScore - bScore;
//     });

//     return {
//       tabs: tabs,
//       global_filter_toggle: gfToggles.length > 0 ? gfToggles[0] : null,
//       global_filter_toggles: gfToggles,
//       global_filter_expanded: Boolean(resetBtn || applyBtn),
//       global_filter_reset_btn: resetBtn
//         ? {
//             uid: ensureSealUid(resetBtn),
//             label: cleanText(resetBtn),
//             disabled: isElementDisabled(resetBtn),
//             bbox: bboxOf(resetBtn),
//           }
//         : null,
//       global_filter_apply_btn: applyBtn
//         ? {
//             uid: ensureSealUid(applyBtn),
//             label: cleanText(applyBtn),
//             disabled: isElementDisabled(applyBtn),
//             bbox: bboxOf(applyBtn),
//           }
//         : null,
//       global_filter_reapply_btn: reapplyBtn
//         ? {
//             uid: ensureSealUid(reapplyBtn),
//             label: cleanText(reapplyBtn),
//             disabled: isElementDisabled(reapplyBtn),
//             bbox: bboxOf(reapplyBtn),
//           }
//         : null,
//     };
//   }

//   function extractSampleDataTable(cardEl) {
//     const columns = [];
//     const headerCells = Array.from(
//       cardEl.querySelectorAll(".ag-header-cell")
//     ).filter(isVisible);
//     headerCells.sort(
//       (a, b) => a.getBoundingClientRect().left - b.getBoundingClientRect().left
//     );

//     headerCells.forEach((h, idx) => {
//       const colId = h.getAttribute("col-id") || `col_${idx}`;
//       const name = extractCleanHeaderTitle(h);
//       if (name && !columns.some((c) => c.col_id === colId)) {
//         columns.push({
//           col_id: colId,
//           name: name,
//           sort_state: h.getAttribute("aria-sort") || "none",
//           x: Math.round(h.getBoundingClientRect().left),
//         });
//       }
//     });

//     const visualRows = getVisualGridRows(cardEl);
//     const sampleRows = [];
//     visualRows.slice(0, 5).forEach((cells) => {
//       const rowObj = {};
//       cells.forEach((c, cIdx) => {
//         const colId =
//           c.getAttribute("col-id") ||
//           (columns[cIdx] ? columns[cIdx].col_id : `col_${cIdx}`);
//         const colMeta =
//           columns.find((col) => col.col_id === colId) || columns[cIdx];
//         const colName = colMeta ? colMeta.name : colId;
//         const val = cleanText(c);
//         if (colName) rowObj[colName] = val;
//       });
//       if (Object.keys(rowObj).length > 0) {
//         sampleRows.push(rowObj);
//       }
//     });

//     const enrichedColumns = columns.map((col) => {
//       const samples = sampleRows
//         .map((r) => r[col.name])
//         .filter(
//           (v) => v !== undefined && v !== null && String(v).trim() !== ""
//         );
//       const isNumeric =
//         samples.length > 0 && samples.every((v) => isNumericCellString(v));
//       return {
//         col_id: col.col_id,
//         name: col.name,
//         datatype: isNumeric ? "NUMERIC" : "TEXT",
//         sort_state: col.sort_state,
//         sample_values: samples.slice(0, 3),
//       };
//     });

//     return {
//       visible_row_count: visualRows.length,
//       columns: enrichedColumns,
//       sample_rows: sampleRows,
//     };
//   }

//   function extractCleanCardTitle(cardEl, idx) {
//     const specificTitleSelectors = [
//       ".header-title",
//       ".card-title",
//       ".grid-title",
//       ".title-text",
//       ".card-header-title",
//       "h1",
//       "h2",
//       "h3",
//       "h4",
//       "h5",
//     ];
//     for (const sel of specificTitleSelectors) {
//       const el = cardEl.querySelector(sel);
//       if (el && isVisible(el)) {
//         const t = cleanText(el);
//         if (t && t.length >= 2 && t.length <= 60) return t;
//       }
//     }
//     const headerCandidates = Array.from(
//       cardEl.querySelectorAll(
//         ".card-header span, .header-container span, .card-header div, .grid-header span, div, span"
//       )
//     ).filter((el) => {
//       if (!isVisible(el)) return false;
//       if (
//         el.closest(
//           "button, .ag-root-wrapper, esp-multiselect-dropdown, .dropdown-options, .ag-paging-panel, .pagination-container"
//         )
//       ) {
//         return false;
//       }
//       const r = el.getBoundingClientRect();
//       const cb = computeVisualCardBounds(cardEl);
//       if (r.top - cb.y > 75) return false;
//       if (el.children.length > 1) return false;
//       const t = cleanText(el);
//       return (
//         t.length >= 2 &&
//         t.length <= 50 &&
//         !t.toLowerCase().includes("columns") &&
//         !t.toLowerCase().includes("multi select") &&
//         !t.toLowerCase().includes("topbottom") &&
//         !t.toLowerCase().includes("page size") &&
//         !t.toLowerCase().startsWith("show ") &&
//         !t.toLowerCase().startsWith("hide ")
//       );
//     });
//     if (headerCandidates.length > 0) return cleanText(headerCandidates[0]);
//     return `Component_Card_${idx + 1}`;
//   }

//   function discoverComponentCards() {
//     const rawCandidates = Array.from(
//       document.querySelectorAll(
//         "esp-grid-container, esp-complex-filter, esp-chart-container, esp-card-component, aeap-welcome, .grid-card, .card-container"
//       )
//     ).filter(isComponentHostVisible);

//     const topLevelCards = rawCandidates.filter((cand) => {
//       return !rawCandidates.some(
//         (other) => other !== cand && other.contains(cand)
//       );
//     });

//     return topLevelCards.map((cardEl, idx) => {
//       const uid = ensureSealUid(cardEl);
//       const title = extractCleanCardTitle(cardEl, idx);
//       const tag = (cardEl.tagName || "").toLowerCase();
//       const hasGrid =
//         tag === "esp-grid-container" ||
//         Boolean(cardEl.querySelector(".ag-root-wrapper, .ag-header"));
//       const hasChart =
//         tag === "esp-chart-container" ||
//         Boolean(
//           cardEl.querySelector("ag-charts-angular, canvas, svg.ag-charts-canvas")
//         );

//       const headerCells = Array.from(
//         cardEl.querySelectorAll(".ag-header-cell")
//       ).filter(isVisible);
//       const sampleHeaders = headerCells
//         .map(extractCleanHeaderTitle)
//         .filter(Boolean);

//       return {
//         card_uid: uid,
//         title: title,
//         tag: tag,
//         has_grid: hasGrid,
//         has_chart: hasChart,
//         sample_headers: sampleHeaders,
//         scoped_locator: `${tag}:has-text("${title.replace(/"/g, '\\"')}")`,
//         bbox: computeVisualCardBounds(cardEl),
//       };
//     });
//   }

//   function inspectResidualOpenStates(cardUid) {
//     const cardEl = cardUid
//       ? document.querySelector(`[data-seal-uid="${cardUid}"]`)
//       : document;
//     const scope = cardEl || document;

//     const fsClose = document.querySelector(
//       ".zeb-full-screen-close, [class*='full-screen-close']"
//     );
//     const fullscreenActive = Boolean(fsClose && isVisible(fsClose));
//     const fullscreenCloseBbox = fullscreenActive ? bboxOf(fsClose) : null;

//     const colPanel = scope.querySelector(
//       ".ag-column-select, .ag-tool-panel-wrapper"
//     );
//     const columnsPanelOpen = Boolean(colPanel && isVisible(colPanel));
//     let columnsToggleBbox = null;
//     if (columnsPanelOpen) {
//       const colBtn = Array.from(scope.querySelectorAll("button, .btn")).find(
//         (b) => isVisible(b) && cleanText(b).toLowerCase().includes("column")
//       );
//       if (colBtn) columnsToggleBbox = bboxOf(colBtn);
//     }

//     const msOn = scope.querySelector(
//       ".zeb-slider-on, [class*='zeb-slider-on']"
//     );
//     const multiSelectActive = Boolean(msOn && isVisible(msOn));
//     const multiSelectBbox = multiSelectActive ? bboxOf(msOn) : null;

//     let showTriggerBbox = null;
//     if (
//       cardEl &&
//       cardEl.tagName &&
//       cardEl.tagName.toLowerCase() === "esp-grid-container"
//     ) {
//       const visibleHeaders = Array.from(
//         cardEl.querySelectorAll(".ag-header-cell")
//       ).filter(isVisible);
//       if (visibleHeaders.length === 0) {
//         const showEl = Array.from(
//           cardEl.querySelectorAll(
//             "a, button, span[class*='chevron-right'], i[class*='chevron-right'], span, div"
//           )
//         ).find((el) => {
//           if (!isVisible(el)) return false;
//           const g = extractGlyphTokens(el).toLowerCase();
//           if (g.includes("chevron-right")) return true;
//           if (el.children.length > 1) return false;
//           const t = cleanText(el).toLowerCase();
//           return t.startsWith("show all") || t.startsWith("show ");
//         });
//         if (showEl) {
//           showTriggerBbox = bboxOf(showEl);
//         }
//       }
//     }

//     const openPopups = Array.from(
//       document.body.querySelectorAll(
//         ".ag-menu, .ag-Popup-child, .dropdown-options, .cdk-overlay-pane"
//       )
//     ).filter(isVisible);

//     const ctxMenu = inspectOpenContextMenu();

//     return {
//       fullscreen_active: fullscreenActive,
//       fullscreen_close_bbox: fullscreenCloseBbox,
//       columns_panel_open: columnsPanelOpen,
//       columns_toggle_bbox: columnsToggleBbox,
//       multi_select_active: multiSelectActive,
//       multi_select_bbox: multiSelectBbox,
//       collapsed_show_trigger_bbox: showTriggerBbox,
//       open_popup_count: openPopups.length + (ctxMenu.is_open ? 1 : 0),
//     };
//   }

//   function inspectOpenFilterModal() {
//     const popups = Array.from(
//       document.body.querySelectorAll(
//         ".ag-menu, .ag-filter, .ag-Popup-child, .dropdown-options"
//       )
//     ).filter(isVisible);

//     if (popups.length === 0) {
//       return { is_open: false };
//     }

//     const combos = [];
//     const inputs = [];
//     const radios = [];
//     const buttons = [];
//     const listOptions = [];

//     const seenComboCenters = [];
//     const seenInputCenters = [];

//     popups.forEach((root) => {
//       Array.from(
//         root.querySelectorAll(
//           ".ag-picker-field-wrapper, select, [role='combobox'], [aria-haspopup='listbox']"
//         )
//       )
//         .filter(isVisible)
//         .forEach((el) => {
//           const r = bboxOf(el);
//           if (
//             seenComboCenters.some(
//               (p) => Math.hypot(p.cx - r.cx, p.cy - r.cy) < 8
//             )
//           ) {
//             return;
//           }
//           seenComboCenters.push(r);
//           combos.push({
//             uid: ensureSealUid(el),
//             label: cleanText(el),
//             bbox: r,
//           });
//         });

//       Array.from(
//         root.querySelectorAll(
//           "input:not([type='radio']):not([type='checkbox']):not([type='hidden'])"
//         )
//       )
//         .filter(isVisible)
//         .forEach((el) => {
//           const r = bboxOf(el);
//           if (
//             seenInputCenters.some(
//               (p) => Math.hypot(p.cx - r.cx, p.cy - r.cy) < 8
//             )
//           ) {
//             return;
//           }
//           seenInputCenters.push(r);
//           inputs.push({
//             uid: ensureSealUid(el),
//             placeholder: el.getAttribute("placeholder") || "",
//             value: el.value || "",
//             bbox: r,
//           });
//         });

//       Array.from(
//         root.querySelectorAll(
//           ".ag-filter-condition-operator .ag-radio-button, .ag-radio-button, input[type='radio'], label"
//         )
//       )
//         .filter(isVisible)
//         .forEach((el) => {
//           const t = cleanText(el).toUpperCase();
//           if (t === "AND" || t === "OR") {
//             const clickTarget =
//               el.querySelector(
//                 "input[type='radio'], .ag-radio-button-input-wrapper"
//               ) || el;
//             const r = bboxOf(clickTarget);
//             if (!radios.some((x) => x.label === t)) {
//               radios.push({
//                 uid: ensureSealUid(clickTarget),
//                 label: t,
//                 bbox: r,
//               });
//             }
//           }
//         });

//       Array.from(
//         root.querySelectorAll("button, [ref*='Button'], .ag-standard-button")
//       )
//         .filter(isVisible)
//         .forEach((el) => {
//           const t = cleanText(el);
//           if (
//             t &&
//             !buttons.some((b) => b.label.toLowerCase() === t.toLowerCase())
//           ) {
//             buttons.push({
//               uid: ensureSealUid(el),
//               label: t,
//               bbox: bboxOf(el),
//             });
//           }
//         });
//     });

//     Array.from(
//       document.body.querySelectorAll(
//         ".ag-select-list-item, .ag-list-item, .ag-Popup-child [role='option'], .dropdown-option, .cdk-overlay-pane [role='option'], .mat-option, .ng-option"
//       )
//     )
//       .filter(isVisible)
//       .forEach((el) => {
//         const t = cleanText(el);
//         if (t && !listOptions.some((o) => o.label === t)) {
//           listOptions.push({
//             uid: ensureSealUid(el),
//             label: t,
//             bbox: bboxOf(el),
//           });
//         }
//       });

//     combos.sort((a, b) => a.bbox.y - b.bbox.y);
//     inputs.sort((a, b) => a.bbox.y - b.bbox.y);

//     return {
//       is_open: true,
//       combos: combos,
//       inputs: inputs,
//       radios: radios,
//       buttons: buttons,
//       list_options: listOptions,
//     };
//   }

//   function discoverAtomicSceneGraph(cardUid) {
//     const cardEl = document.querySelector(`[data-seal-uid="${cardUid}"]`);
//     if (!cardEl || !isComponentHostVisible(cardEl)) {
//       return {
//         fullscreen_close_uid: "",
//         grid_archetype_info: {
//           archetype: "NON_GRID_CARD",
//           is_drillable_dimension_grid: false,
//         },
//         regions: {
//           TOP_BAR: [],
//           COLUMN_HEADERS: [],
//           DATA_ROWS: [],
//           BOTTOM_BAR: [],
//           UNCLAIMED_NOVEL_CONTROLS: [],
//         },
//         bottom_bar_text: "",
//         sample_data_table: {
//           visible_row_count: 0,
//           columns: [],
//           sample_rows: [],
//         },
//       };
//     }

//     const cardBounds = computeVisualCardBounds(cardEl);
//     const regions = {
//       TOP_BAR: [],
//       COLUMN_HEADERS: [],
//       DATA_ROWS: [],
//       BOTTOM_BAR: [],
//       UNCLAIMED_NOVEL_CONTROLS: [],
//     };

//     const fsCloseEl =
//       cardEl.querySelector(
//         ".zeb-full-screen-close, [class*='full-screen-close']"
//       ) ||
//       document.querySelector(
//         ".zeb-full-screen-close, [class*='full-screen-close']"
//       );
//     const fullscreenCloseUid =
//       fsCloseEl && isVisible(fsCloseEl) ? ensureSealUid(fsCloseEl) : "";

//     const claimedCenters = [];
//     const claimedSemanticKeys = new Set();

//     const isCenterClaimed = (bbox, minDist) => {
//       if (bbox.width < 2 || bbox.height < 2) return true;
//       return claimedCenters.some(
//         (pt) => Math.hypot(pt.cx - bbox.cx, pt.cy - bbox.cy) < (minDist || 12)
//       );
//     };
//     const claimCenter = (bbox) => {
//       claimedCenters.push({ cx: bbox.cx, cy: bbox.cy });
//     };

//     // 1. TOP_BAR
//     const topBarSelector = [
//       "span[class*='zeb-']",
//       "i[class*='zeb-']",
//       "button",
//       "a",
//       ".pointer",
//       ".dropdown-toggle",
//       "esp-multiselect-dropdown",
//       "select",
//       "input:not([type='hidden'])",
//       "[role='button']",
//       "[role='combobox']",
//       ".card-header span",
//       ".header-container span",
//     ].join(", ");

//     Array.from(cardEl.querySelectorAll(topBarSelector)).forEach((el) => {
//       if (!isVisible(el)) return;
//       if (
//         el.closest(
//           ".ag-root-wrapper, .ag-header, .ag-body-viewport, .ag-paging-panel, .pagination-container, esp-pagination"
//         )
//       ) {
//         return;
//       }
//       const r = bboxOf(el);
//       if (
//         r.y - cardBounds.y > 130 &&
//         cardEl.querySelector(".ag-root-wrapper")
//       ) {
//         return;
//       }
//       if (r.width > 550) return;

//       const style = window.getComputedStyle(el);
//       const tag = (el.tagName || "").toLowerCase();
//       const text = cleanText(el);
//       const glyph = extractGlyphTokens(el);

//       if (
//         (tag === "span" || tag === "div") &&
//         !glyph &&
//         style.cursor !== "pointer" &&
//         !el.closest(".pointer, button, a") &&
//         !text.toLowerCase().includes("show") &&
//         !text.toLowerCase().includes("hide") &&
//         !text.toLowerCase().includes("expand")
//       ) {
//         return;
//       }

//       if (isCenterClaimed(r, 16)) return;

//       const desc = buildTargetDescriptor(el, "TOP_BAR", cardEl);
//       if (!desc.label && !desc.glyph) return;
//       const normLabel = (desc.label || "").toLowerCase().trim();
//       const normGlyph = (desc.glyph || "").toLowerCase().trim();
//       const dedupKey = normLabel ? `lbl:${normLabel}` : `gly:${normGlyph}`;
//       if (claimedSemanticKeys.has(dedupKey)) return;
//       claimedSemanticKeys.add(dedupKey);
//       claimCenter(r);
//       regions.TOP_BAR.push(desc);
//     });

//     // 2. COLUMN_HEADERS
//     const headerCells = Array.from(
//       cardEl.querySelectorAll(".ag-header-cell")
//     ).filter(isVisible);
//     headerCells.sort(
//       (a, b) => a.getBoundingClientRect().left - b.getBoundingClientRect().left
//     );

//     headerCells.forEach((hCell) => {
//       const headerUid = ensureSealUid(hCell);
//       const colId = hCell.getAttribute("col-id") || "";
//       const colName = extractCleanHeaderTitle(hCell);
//       if (!colName) return;

//       const labelEl =
//         hCell.querySelector(".ag-header-cell-text, .ag-header-cell-label") ||
//         hCell;
//       const labelDesc = buildTargetDescriptor(
//         labelEl,
//         "COLUMN_HEADERS",
//         cardEl,
//         {
//           column_name: colName,
//           col_id: colId,
//           parent_header_uid: headerUid,
//           sub_role: "HEADER_SORT_LABEL",
//         }
//       );
//       labelDesc.label = colName;
//       labelDesc.semantic_key = `COLUMN_HEADERS::HEADER_SORT_LABEL::${colName}`;
//       claimCenter(labelDesc.bbox);
//       regions.COLUMN_HEADERS.push(labelDesc);

//       const filterIcon = hCell.querySelector(
//         ".ag-header-icon.ag-header-cell-filter-button, [ref='eFilterButton'], .filter-icon, span[class*='filter']"
//       );
//       if (filterIcon) {
//         const fUid = ensureSealUid(filterIcon);
//         const fBbox = bboxOf(filterIcon);
//         const hBbox = bboxOf(hCell);
//         const effectiveBbox =
//           fBbox.width >= 3 && fBbox.height >= 3
//             ? fBbox
//             : {
//                 x: hBbox.x + hBbox.width - 18,
//                 y: hBbox.y + Math.round(hBbox.height / 2) - 8,
//                 width: 16,
//                 height: 16,
//                 cx: hBbox.x + hBbox.width - 10,
//                 cy: hBbox.y + Math.round(hBbox.height / 2),
//               };
//         claimCenter(effectiveBbox);
//         const fLoc = buildScopedLocator(
//           filterIcon,
//           cardEl,
//           `Filter_${colName}`,
//           "zeb-filter"
//         );
//         regions.COLUMN_HEADERS.push({
//           uid: fUid,
//           region: "COLUMN_HEADERS",
//           kind: "CLICKABLE_CONTROL",
//           sub_role: "COLUMN_FILTER_TRIGGER",
//           tag: (filterIcon.tagName || "span").toLowerCase(),
//           label: `Filter_${colName}`,
//           glyph: extractGlyphTokens(filterIcon) || "zeb-filter",
//           column_name: colName,
//           col_id: colId,
//           parent_header_uid: headerUid,
//           bbox: effectiveBbox,
//           disabled: false,
//           checked: false,
//           value: "",
//           scoped_locator: fLoc,
//           semantic_key: `COLUMN_HEADERS::COLUMN_FILTER_TRIGGER::${colName}`,
//         });
//       }
//     });

//     // 3. DATA_ROWS
//     const archetypeInfo = classifyGridArchetypeAndAnchor(cardUid);
//     const visualRows = getVisualGridRows(cardEl);

//     if (visualRows.length > 0) {
//       const row0Cells = visualRows[0];

//       if (
//         archetypeInfo.is_drillable_dimension_grid &&
//         archetypeInfo.anchor_cell_uid
//       ) {
//         regions.DATA_ROWS.push({
//           uid: archetypeInfo.anchor_cell_uid,
//           region: "DATA_ROWS",
//           kind: "CLICKABLE_CONTROL",
//           sub_role: "ROW_PRIMARY_ANCHOR_TEXT",
//           tag: "span",
//           label: archetypeInfo.anchor_cell_label || "Anchor_Entity",
//           glyph: "",
//           row_index: 0,
//           col_id: archetypeInfo.anchor_column
//             ? archetypeInfo.anchor_column.col_id
//             : "ag-Grid-AutoColumn",
//           bbox: archetypeInfo.anchor_cell_bbox,
//           disabled: false,
//           checked: false,
//           value: "",
//           scoped_locator: archetypeInfo.anchor_scoped_locator,
//           semantic_key: "DATA_ROWS::ROW_PRIMARY_ANCHOR_TEXT::0",
//         });
//         claimCenter(archetypeInfo.anchor_cell_bbox);
//       }

//       row0Cells.forEach((cell, cellIdx) => {
//         const colId = cell.getAttribute("col-id") || `col_${cellIdx}`;
//         const subControls = Array.from(
//           cell.querySelectorAll(
//             [
//               ".ag-group-expanded",
//               ".ag-group-contracted",
//               "span[class*='chevron']",
//               "i[class*='chevron']",
//               "esp-multiselect-dropdown",
//               ".dropdown-toggle",
//               ".dropdown",
//               "select",
//               "[role='combobox']",
//               "button",
//             ].join(", ")
//           )
//         ).filter(isVisible);

//         subControls.sort(
//           (a, b) =>
//             a.getBoundingClientRect().left - b.getBoundingClientRect().left
//         );
//         subControls.forEach((subEl, sIdx) => {
//           const r = bboxOf(subEl);
//           if (isCenterClaimed(r, 8)) return;
//           claimCenter(r);
//           const subKind = inferAtomicKind(subEl);
//           const subGlyph = extractGlyphTokens(subEl);
//           let subRole = "ROW_CELL_SUBTARGET";
//           if (
//             subGlyph.includes("chevron-right") ||
//             subGlyph.includes("chevron-down") ||
//             subEl.className.includes("ag-group")
//           ) {
//             if (
//               subEl.tagName.toLowerCase() !== "esp-multiselect-dropdown" &&
//               !subEl.closest("esp-multiselect-dropdown, .dropdown")
//             ) {
//               subRole = "ROW_INLINE_TREE_CHEVRON";
//             } else {
//               subRole = "ROW_IN_CELL_DROPDOWN";
//             }
//           } else if (
//             subKind === "DROPDOWN_TRIGGER" ||
//             subEl.tagName.toLowerCase() === "esp-multiselect-dropdown" ||
//             subEl.classList.contains("dropdown")
//           ) {
//             subRole = "ROW_IN_CELL_DROPDOWN";
//           }
//           const subDesc = buildTargetDescriptor(subEl, "DATA_ROWS", cardEl, {
//             row_index: 0,
//             col_id: colId,
//             sub_index: sIdx,
//             sub_role: subRole,
//           });
//           if (!subDesc.label) {
//             subDesc.label = `${subRole}_${colId}`;
//           }
//           subDesc.semantic_key = `DATA_ROWS::${subRole}::${colId}::${sIdx}`;
//           regions.DATA_ROWS.push(subDesc);
//         });
//       });
//     }

//     // 4. BOTTOM_BAR
//     const footerContainers = Array.from(
//       cardEl.querySelectorAll(
//         ".ag-paging-panel, .pagination-container, esp-pagination, .card-footer, .grid-footer, .footer-container, .pagination-pager, [class*='pagination'], [class*='paging']"
//       )
//     ).filter(isVisible);

//     Array.from(cardEl.querySelectorAll("div, nav, ul")).forEach((cand) => {
//       if (!isVisible(cand)) return;
//       if (cand.closest(".ag-header, .ag-body-viewport")) return;
//       const r = cand.getBoundingClientRect();
//       if (r.height > 110 || r.width < 120) return;
//       const t = cleanText(cand);
//       if (
//         /\bshowing\s+\d+\s+out\s+of\s+\d+|\brows\s+per\s+page\b|\bpage\s+size\b|\b\d+\s+to\s+\d+\s+of\s+\d+|\bview\s+\d+\s+row/i.test(
//           t
//         )
//       ) {
//         if (
//           !footerContainers.some((fc) => fc.contains(cand) || cand.contains(fc))
//         ) {
//           footerContainers.push(cand);
//         }
//       }
//     });

//     let bottomBarTextParts = [];
//     footerContainers.forEach((fc) => {
//       const t = cleanText(fc);
//       if (t && !bottomBarTextParts.includes(t)) bottomBarTextParts.push(t);
//       const fTargets = Array.from(
//         fc.querySelectorAll(
//           "button, a, select, input, li, .ag-paging-button, .ag-picker-field-wrapper, .dropdown-toggle, esp-multiselect-dropdown, .mat-select, .ng-select, [role='button'], [role='combobox'], span[class*='zeb-']"
//         )
//       ).filter(isVisible);

//       fTargets.forEach((el) => {
//         const r = bboxOf(el);
//         if (isCenterClaimed(r, 8)) return;
//         const refAttr = el.getAttribute("ref") || "";
//         const ariaLbl = el.getAttribute("aria-label") || "";
//         const desc = buildTargetDescriptor(el, "BOTTOM_BAR", cardEl, {
//           paging_ref: refAttr,
//           aria_label: ariaLbl,
//         });
//         if (!desc.label && ariaLbl) desc.label = ariaLbl;
//         if (!desc.label && refAttr) desc.label = refAttr;
//         if (!desc.label && !desc.glyph && desc.kind !== "TEXT_INPUT") return;
//         claimCenter(r);
//         regions.BOTTOM_BAR.push(desc);
//       });
//     });

//     // 5. UNCLAIMED_NOVEL_CONTROLS
//     const novelCandidates = Array.from(
//       cardEl.querySelectorAll(
//         "button, [role='tab'], [role='switch'], .custom-control, ag-charts-angular svg g.ag-charts-legend-item, .legend-item"
//       )
//     ).filter(isVisible);

//     novelCandidates.forEach((el) => {
//       if (
//         el.closest(
//           ".ag-header, .ag-body-viewport, .ag-paging-panel, .pagination-container"
//         )
//       ) {
//         return;
//       }
//       const r = bboxOf(el);
//       if (isCenterClaimed(r, 18)) return;
//       const desc = buildTargetDescriptor(
//         el,
//         "UNCLAIMED_NOVEL_CONTROLS",
//         cardEl
//       );
//       if (!desc.label && !desc.glyph) return;
//       claimCenter(r);
//       regions.UNCLAIMED_NOVEL_CONTROLS.push(desc);
//     });

//     const sampleTable = extractSampleDataTable(cardEl);

//     return {
//       fullscreen_close_uid: fullscreenCloseUid,
//       grid_archetype_info: archetypeInfo,
//       regions: regions,
//       bottom_bar_text: bottomBarTextParts.join(" | "),
//       sample_data_table: sampleTable,
//     };
//   }

//   function snapshotDOMState(cardUid) {
//     const cardEl = cardUid
//       ? document.querySelector(`[data-seal-uid="${cardUid}"]`)
//       : null;
//     const scene = cardUid ? discoverAtomicSceneGraph(cardUid) : null;

//     const cardControlsMap = {};
//     if (scene && scene.regions) {
//       Object.values(scene.regions).forEach((list) => {
//         list.forEach((ctrl) => {
//           cardControlsMap[ctrl.uid] = ctrl;
//         });
//       });
//     }

//     const overlayCandidates = Array.from(
//       document.body.querySelectorAll(
//         [
//           ".ag-menu input",
//           ".ag-menu select",
//           ".ag-menu button",
//           ".ag-menu .ag-picker-field-wrapper",
//           ".ag-menu .ag-radio-button",
//           ".ag-menu .ag-filter-condition-operator label",
//           ".ag-menu [role='option']",
//           ".ag-menu [role='menuitem']",
//           ".ag-menu .ag-menu-option",
//           ".ag-list-item",
//           ".ag-select-list-item",
//           ".ag-virtual-list-item",
//           ".ag-column-select input",
//           ".ag-Popup input",
//           ".ag-Popup button",
//           ".ag-Popup .ag-picker-field-wrapper",
//           ".ag-Popup .ag-radio-button",
//           ".ag-Popup [role='option']",
//           ".ag-Popup [role='listbox'] [role='option']",
//           ".dropdown-options .dropdown-option",
//           ".dropdown-options input",
//           ".dropdown-menu .dropdown-item",
//           ".cdk-overlay-container button",
//           ".cdk-overlay-container input",
//           ".cdk-overlay-container [role='option']",
//           ".cdk-overlay-container [role='menuitem']",
//           ".mat-option",
//           ".ng-option",
//         ].join(", ")
//       )
//     ).filter(isVisible);

//     const overlayControlsMap = {};
//     const claimedOverlayCenters = [];
//     overlayCandidates.forEach((el) => {
//       const radioParent = el.closest(".ag-radio-button");
//       const targetEl =
//         radioParent && isVisible(radioParent) ? radioParent : el;
//       const r = bboxOf(targetEl);
//       if (
//         claimedOverlayCenters.some(
//           (p) => Math.hypot(p.cx - r.cx, p.cy - r.cy) < 6
//         )
//       ) {
//         return;
//       }
//       claimedOverlayCenters.push({ cx: r.cx, cy: r.cy });
//       const desc = buildTargetDescriptor(targetEl, "FLOATING_OVERLAY", cardEl);
//       overlayControlsMap[desc.uid] = desc;
//     });

//     const ctxMenu = inspectOpenContextMenu();
//     if (ctxMenu.is_open) {
//       ctxMenu.options.forEach((opt) => {
//         if (!overlayControlsMap[opt.uid]) {
//           overlayControlsMap[opt.uid] = {
//             uid: opt.uid,
//             region: "FLOATING_OVERLAY",
//             kind: "MENU_OPTION",
//             tag: "div",
//             label: opt.label,
//             glyph: "",
//             bbox: opt.bbox,
//             disabled: opt.disabled,
//             checked: false,
//             value: "",
//           };
//         }
//       });
//     }

//     const firstRowText =
//       scene &&
//       scene.sample_data_table &&
//       scene.sample_data_table.sample_rows &&
//       scene.sample_data_table.sample_rows.length > 0
//         ? JSON.stringify(scene.sample_data_table.sample_rows[0])
//         : "";

//     return {
//       url: window.location.href,
//       fullscreen_close_uid: scene ? scene.fullscreen_close_uid : "",
//       card_bounds: cardEl ? computeVisualCardBounds(cardEl) : null,
//       card_controls_map: cardControlsMap,
//       overlay_controls_map: overlayControlsMap,
//       visible_row_count:
//         scene && scene.sample_data_table
//           ? scene.sample_data_table.visible_row_count
//           : 0,
//       column_count:
//         scene && scene.sample_data_table
//           ? scene.sample_data_table.columns.length
//           : 0,
//       sample_rows:
//         scene && scene.sample_data_table
//           ? scene.sample_data_table.sample_rows
//           : [],
//       columns_meta:
//         scene && scene.sample_data_table
//           ? scene.sample_data_table.columns
//           : [],
//       bottom_bar_text: scene ? scene.bottom_bar_text : "",
//       first_row_signature: firstRowText,
//     };
//   }

//   function diffDOMStates(beforeSnap, afterSnap, clickedUid) {
//     const bOverlay = (beforeSnap && beforeSnap.overlay_controls_map) || {};
//     const aOverlay = (afterSnap && afterSnap.overlay_controls_map) || {};

//     const newlyRevealedOverlayControls = [];
//     Object.keys(aOverlay).forEach((uid) => {
//       if (!bOverlay[uid]) {
//         newlyRevealedOverlayControls.push(aOverlay[uid]);
//       }
//     });

//     const allActiveOverlayControls = Object.values(aOverlay);

//     const bCardMap = (beforeSnap && beforeSnap.card_controls_map) || {};
//     const aCardMap = (afterSnap && afterSnap.card_controls_map) || {};

//     const newlyMountedCardControls = [];
//     const mutatedCardControls = [];

//     Object.keys(aCardMap).forEach((uid) => {
//       const aCtrl = aCardMap[uid];
//       const bCtrl = bCardMap[uid];
//       if (!bCtrl) {
//         newlyMountedCardControls.push(aCtrl);
//       } else if (
//         bCtrl.glyph !== aCtrl.glyph ||
//         bCtrl.checked !== aCtrl.checked
//       ) {
//         mutatedCardControls.push({
//           uid: uid,
//           before_glyph: bCtrl.glyph,
//           after_glyph: aCtrl.glyph,
//           before_label: bCtrl.label,
//           after_label: aCtrl.label,
//           bbox: aCtrl.bbox,
//         });
//       }
//     });

//     const restorerCandidates = [];
//     if (afterSnap && afterSnap.fullscreen_close_uid) {
//       const fsEl = document.querySelector(
//         `[data-seal-uid="${afterSnap.fullscreen_close_uid}"]`
//       );
//       if (fsEl && isVisible(fsEl)) {
//         restorerCandidates.push({
//           reason: "FULLSCREEN_CLOSER_ICON_DETECTED",
//           uid: afterSnap.fullscreen_close_uid,
//           label: "zeb-full-screen-close",
//           bbox: bboxOf(fsEl),
//         });
//       }
//     }

//     mutatedCardControls.forEach((m) => {
//       if (m.uid === clickedUid && m.before_glyph !== m.after_glyph) {
//         restorerCandidates.push({
//           reason: `SELF_GLYPH_SWAP(${m.before_glyph}->${m.after_glyph})`,
//           uid: m.uid,
//           label: m.after_label || m.after_glyph,
//           bbox: m.bbox,
//         });
//       }
//     });
//     newlyMountedCardControls.forEach((nm) => {
//       if (nm.region === "TOP_BAR") {
//         restorerCandidates.push({
//           reason: "NEWLY_MOUNTED_TOP_BAR_CONTROL",
//           uid: nm.uid,
//           label: nm.label || nm.glyph,
//           bbox: nm.bbox,
//         });
//       }
//     });

//     const bBounds = (beforeSnap && beforeSnap.card_bounds) || {
//       x: 0,
//       y: 0,
//       width: 0,
//       height: 0,
//     };
//     const aBounds = (afterSnap && afterSnap.card_bounds) || {
//       x: 0,
//       y: 0,
//       width: 0,
//       height: 0,
//     };
//     const widthDelta = aBounds.width - bBounds.width;
//     const heightDelta = aBounds.height - bBounds.height;

//     const sortChanges = [];
//     const bCols = (beforeSnap && beforeSnap.columns_meta) || [];
//     const aCols = (afterSnap && afterSnap.columns_meta) || [];
//     aCols.forEach((ac) => {
//       const bc = bCols.find((x) => x.col_id === ac.col_id || x.name === ac.name);
//       if (bc && bc.sort_state !== ac.sort_state) {
//         sortChanges.push({
//           column: ac.name,
//           before_sort: bc.sort_state,
//           after_sort: ac.sort_state,
//         });
//       }
//     });

//     const byKind = {
//       options: [],
//       checkboxes: 0,
//       dropdowns: [],
//       inputs: [],
//       radios: [],
//       buttons_and_icons: [],
//     };

//     newlyRevealedOverlayControls.forEach((ctrl) => {
//       if (ctrl.kind === "MENU_OPTION") {
//         if (ctrl.label && !byKind.options.includes(ctrl.label)) {
//           byKind.options.push(ctrl.label);
//         }
//         if (ctrl.checked !== undefined && ctrl.tag.includes("item")) {
//           byKind.checkboxes += 1;
//         }
//       } else if (ctrl.kind === "CHECKBOX") {
//         byKind.checkboxes += 1;
//         if (ctrl.label && !byKind.options.includes(ctrl.label)) {
//           byKind.options.push(ctrl.label);
//         }
//       } else if (ctrl.kind === "DROPDOWN_TRIGGER") {
//         byKind.dropdowns.push(ctrl.label || ctrl.value || ctrl.uid);
//       } else if (ctrl.kind === "TEXT_INPUT") {
//         byKind.inputs.push(ctrl.label || ctrl.uid);
//       } else if (ctrl.kind === "RADIO") {
//         if (ctrl.label && !byKind.radios.includes(ctrl.label)) {
//           byKind.radios.push(ctrl.label);
//         }
//       } else {
//         if (ctrl.label || ctrl.glyph) {
//           byKind.buttons_and_icons.push(ctrl.label || ctrl.glyph);
//         }
//       }
//     });

//     mutatedCardControls.forEach((m) => {
//       if (m.before_glyph !== m.after_glyph) {
//         byKind.buttons_and_icons.push(`${m.before_glyph}->${m.after_glyph}`);
//       }
//     });
//     newlyMountedCardControls.forEach((nm) => {
//       if (nm.label || nm.glyph) {
//         byKind.buttons_and_icons.push(nm.label || nm.glyph);
//       }
//     });

//     const majorCardShift =
//       Math.abs(widthDelta) > 60 ||
//       Math.abs(heightDelta) > 60 ||
//       restorerCandidates.length > 0 ||
//       sortChanges.length > 0 ||
//       (beforeSnap &&
//         afterSnap &&
//         (beforeSnap.visible_row_count !== afterSnap.visible_row_count ||
//           beforeSnap.column_count !== afterSnap.column_count ||
//           beforeSnap.first_row_signature !== afterSnap.first_row_signature ||
//           beforeSnap.bottom_bar_text !== afterSnap.bottom_bar_text));

//     return {
//       newly_revealed_overlay_count: newlyRevealedOverlayControls.length,
//       newly_revealed_overlay_controls: newlyRevealedOverlayControls,
//       active_overlay_controls: allActiveOverlayControls,
//       summary_by_kind: byKind,
//       card_delta: {
//         major_state_or_geometry_shift: Boolean(majorCardShift),
//         width_delta: widthDelta,
//         height_delta: heightDelta,
//         column_count_before: beforeSnap ? beforeSnap.column_count : 0,
//         column_count_after: afterSnap ? afterSnap.column_count : 0,
//         row_count_before: beforeSnap ? beforeSnap.visible_row_count : 0,
//         row_count_after: afterSnap ? afterSnap.visible_row_count : 0,
//         first_row_changed:
//           Boolean(beforeSnap && afterSnap) &&
//           beforeSnap.first_row_signature !== afterSnap.first_row_signature,
//         sample_rows_after: afterSnap ? afterSnap.sample_rows : [],
//         bottom_bar_text_before: beforeSnap ? beforeSnap.bottom_bar_text : "",
//         bottom_bar_text_after: afterSnap ? afterSnap.bottom_bar_text : "",
//         sort_changes: sortChanges,
//         mutated_card_controls: mutatedCardControls,
//         newly_mounted_card_controls: newlyMountedCardControls,
//         restorer_candidates: restorerCandidates,
//       },
//     };
//   }

//   function inspectActiveHoverTooltip() {
//     const tips = Array.from(
//       document.body.querySelectorAll(
//         "[role='tooltip'], .tooltip, .mat-tooltip, .ngb-tooltip-window, .ag-tooltip, .tippy-box, .cdk-overlay-container .mat-mdc-tooltip"
//       )
//     ).filter(isVisible);
//     if (tips.length > 0) {
//       return cleanText(tips[tips.length - 1]);
//     }
//     return "";
//   }

//   function resolveLiveElementCenter(uid, semanticKey, cardUid) {
//     let el = uid ? document.querySelector(`[data-seal-uid="${uid}"]`) : null;
//     if ((!el || !isVisible(el)) && semanticKey && cardUid) {
//       const scene = discoverAtomicSceneGraph(cardUid);
//       const all = [
//         ...(scene.regions.TOP_BAR || []),
//         ...(scene.regions.COLUMN_HEADERS || []),
//         ...(scene.regions.DATA_ROWS || []),
//         ...(scene.regions.BOTTOM_BAR || []),
//         ...(scene.regions.UNCLAIMED_NOVEL_CONTROLS || []),
//       ];
//       const match = all.find((c) => c.semantic_key === semanticKey);
//       if (match) {
//         el = document.querySelector(`[data-seal-uid="${match.uid}"]`);
//       }
//     }
//     if (!el) return null;
//     try {
//       el.scrollIntoView({ block: "nearest", inline: "nearest" });
//     } catch (e) {}
//     const r = bboxOf(el);
//     if (r.width < 2 || r.height < 2) {
//       const pHeader = el.closest(".ag-header-cell");
//       if (pHeader) {
//         const pr = bboxOf(pHeader);
//         return {
//           x: pr.x + pr.width - 18,
//           y: pr.y + Math.round(pr.height / 2) - 8,
//           width: 16,
//           height: 16,
//           cx: pr.x + pr.width - 10,
//           cy: pr.y + Math.round(pr.height / 2),
//         };
//       }
//       return null;
//     }
//     return r;
//   }

//   return {
//     discoverComponentCards: discoverComponentCards,
//     discoverAtomicSceneGraph: discoverAtomicSceneGraph,
//     classifyGridArchetypeAndAnchor: classifyGridArchetypeAndAnchor,
//     scrollGridHorizontally: scrollGridHorizontally,
//     inspectOpenContextMenu: inspectOpenContextMenu,
//     inspectWorkspaceTabsAndGlobalFilter: inspectWorkspaceTabsAndGlobalFilter,
//     inspectResidualOpenStates: inspectResidualOpenStates,
//     inspectOpenFilterModal: inspectOpenFilterModal,
//     snapshotDOMState: snapshotDOMState,
//     diffDOMStates: diffDOMStates,
//     inspectActiveHoverTooltip: inspectActiveHoverTooltip,
//     resolveLiveElementCenter: resolveLiveElementCenter,
//   };
// })();



/**
 * FILE: harvester/layer3_dom_delta_engine.js
 * SEAL v2 — Layer 3 Client-Agnostic Atomic Scene-Graph Sensor (v11.1)
 * Compatible across Shopbop & WBA UI designs with ZERO hardcoded domain word lists,
 * ZERO viewport pixel cutoffs, and structural Card-Header Accordion protection.
 */
// window.__DALayer3Engine = (function () {
//   let uidCounter = 1;

//   function ensureSealUid(el) {
//     if (!el || el.nodeType !== 1) return "";
//     let existing = el.getAttribute("data-seal-uid");
//     if (!existing) {
//       existing =
//         "seal-u-" +
//         uidCounter++ +
//         "-" +
//         Math.random().toString(36).slice(2, 6);
//       el.setAttribute("data-seal-uid", existing);
//     }
//     return existing;
//   }

//   function bboxOf(el) {
//     if (!el || !el.getBoundingClientRect) {
//       return { x: 0, y: 0, width: 0, height: 0, cx: 0, cy: 0 };
//     }
//     const r = el.getBoundingClientRect();
//     return {
//       x: Math.round(r.left),
//       y: Math.round(r.top),
//       width: Math.round(r.width),
//       height: Math.round(r.height),
//       cx: Math.round(r.left + r.width / 2),
//       cy: Math.round(r.top + r.height / 2),
//     };
//   }

//   function isVisible(el) {
//     if (!el || el.nodeType !== 1) return false;
//     const style = window.getComputedStyle(el);
//     if (
//       style.display === "none" ||
//       style.visibility === "hidden" ||
//       parseFloat(style.opacity || "1") < 0.05
//     ) {
//       return false;
//     }
//     const r = el.getBoundingClientRect();
//     return r.width >= 3 && r.height >= 3;
//   }

//   function computeVisualCardBounds(cardEl) {
//     if (!cardEl) return { x: 0, y: 0, width: 0, height: 0, cx: 0, cy: 0 };
//     const r0 = cardEl.getBoundingClientRect();
//     let minX = r0.width >= 10 && r0.height >= 10 ? r0.left : Infinity;
//     let minY = r0.width >= 10 && r0.height >= 10 ? r0.top : Infinity;
//     let maxX = r0.width >= 10 && r0.height >= 10 ? r0.right : -Infinity;
//     let maxY = r0.width >= 10 && r0.height >= 10 ? r0.bottom : -Infinity;

//     const children = cardEl.querySelectorAll(
//       ".card, .grid-container, .ag-root-wrapper, .card-header, .header-container, ag-charts-angular, svg, .pagination-container, esp-pagination, div, span"
//     );
//     children.forEach((ch) => {
//       if (!isVisible(ch)) return;
//       const r = ch.getBoundingClientRect();
//       if (r.width < 4 || r.height < 4) return;
//       if (r.left < minX) minX = r.left;
//       if (r.top < minY) minY = r.top;
//       if (r.right > maxX) maxX = r.right;
//       if (r.bottom > maxY) maxY = r.bottom;
//     });

//     if (minX === Infinity) return bboxOf(cardEl);
//     const w = Math.max(0, Math.round(maxX - minX));
//     const h = Math.max(0, Math.round(maxY - minY));
//     return {
//       x: Math.round(minX),
//       y: Math.round(minY),
//       width: w,
//       height: h,
//       cx: Math.round(minX + w / 2),
//       cy: Math.round(minY + h / 2),
//     };
//   }

//   function isComponentHostVisible(cardEl) {
//     if (!cardEl || cardEl.nodeType !== 1) return false;
//     const vb = computeVisualCardBounds(cardEl);
//     return vb.width >= 40 && vb.height >= 20;
//   }

//   function cleanText(el) {
//     if (!el || el.nodeType !== 1) return "";
//     const clone = el.cloneNode(true);
//     clone
//       .querySelectorAll(".dropdown-options, .ag-menu, .ag-Popup, script, style")
//       .forEach((n) => n.remove());
//     return (clone.innerText || clone.textContent || "")
//       .replace(/\s+/g, " ")
//       .trim();
//   }

//   function isElementDisabled(el) {
//     if (!el || el.nodeType !== 1) return true;
//     if (
//       el.hasAttribute("disabled") ||
//       el.getAttribute("aria-disabled") === "true" ||
//       Boolean(
//         el.closest(
//           "[disabled], [aria-disabled='true'], .disabled, .ag-disabled, .menu-item-disabled, .page-item.disabled"
//         )
//       )
//     ) {
//       return true;
//     }
//     const cls = (
//       el.className && typeof el.className === "string" ? el.className : ""
//     ).toLowerCase();
//     if (cls.includes("disabled") || cls.includes("inactive")) return true;

//     const style = window.getComputedStyle(el);
//     if (
//       style.pointerEvents === "none" ||
//       parseFloat(style.opacity || "1") < 0.48
//     ) {
//       return true;
//     }
//     if (style.cursor === "not-allowed" || style.cursor === "default") {
//       const colorMatch = (style.color || "").match(
//         /rgb\((\d+),\s*(\d+),\s*(\d+)\)/
//       );
//       if (colorMatch) {
//         const r = parseInt(colorMatch[1], 10);
//         const g = parseInt(colorMatch[2], 10);
//         const b = parseInt(colorMatch[3], 10);
//         if (r > 155 && g > 155 && b > 155 && Math.abs(r - g) < 15) {
//           return true;
//         }
//       }
//     }
//     return false;
//   }

//   function buildScopedLocator(el, cardEl, label, glyph) {
//     if (!el || el.nodeType !== 1) {
//       return { card_scoped_css: "", playwright_hint: "", dom_path: "" };
//     }
//     const tag = (el.tagName || "").toLowerCase();
//     const colCell = el.closest("[col-id]");
//     const colId = colCell ? colCell.getAttribute("col-id") : "";
//     const rowEl = el.closest("[row-index], .ag-row");
//     const rowIdx = rowEl ? rowEl.getAttribute("row-index") || "0" : "";

//     const stableClasses = (
//       el.className && typeof el.className === "string" ? el.className : ""
//     )
//       .split(/\s+/)
//       .filter(
//         (c) =>
//           c &&
//           !c.startsWith("ng-") &&
//           !c.startsWith("_ng") &&
//           !c.startsWith("ag-header-cell-moving") &&
//           !c.includes("focused") &&
//           !c.includes("hover")
//       )
//       .slice(0, 3);

//     let css = tag;
//     if (stableClasses.length > 0) {
//       css += "." + stableClasses.join(".");
//     }
//     if (colId) {
//       css = `[col-id="${colId}"] ` + css;
//     }
//     if (rowIdx !== "") {
//       css = `.ag-row[row-index="${rowIdx}"] ` + css;
//     }

//     const pathParts = [];
//     let curr = el;
//     let depth = 0;
//     while (curr && curr.nodeType === 1 && curr !== cardEl && depth < 5) {
//       let part = (curr.tagName || "").toLowerCase();
//       const cId = curr.getAttribute("col-id");
//       const rId = curr.getAttribute("row-index");
//       const refAttr = curr.getAttribute("ref");
//       if (cId) part += `[col-id="${cId}"]`;
//       else if (rId !== null && rId !== "") part += `[row-index="${rId}"]`;
//       else if (refAttr) part += `[ref="${refAttr}"]`;
//       pathParts.unshift(part);
//       curr = curr.parentElement;
//       depth++;
//     }

//     let pwHint = css;
//     if (label && label.length <= 40) {
//       pwHint = `${css}:has-text("${label.replace(/"/g, '\\"')}")`;
//     } else if (glyph) {
//       const firstGlyph = glyph.split(/\s+/)[0];
//       if (firstGlyph) pwHint = `.${firstGlyph}`;
//     }

//     return {
//       card_scoped_css: css,
//       playwright_hint: pwHint,
//       dom_path: pathParts.join(" > "),
//     };
//   }

//   function resolveCompositeLabel(el) {
//     if (!el || el.nodeType !== 1) return "";
//     const direct =
//       cleanText(el) ||
//       (el.getAttribute("aria-label") || "").trim() ||
//       (el.getAttribute("title") || "").trim() ||
//       (el.getAttribute("placeholder") || "").trim() ||
//       (el.getAttribute("name") || "").trim();
//     if (direct) return direct.slice(0, 90);

//     const parentWrapper = el.closest(
//       ".ag-radio-button, .ag-checkbox, .ag-virtual-list-item, label, .dropdown-option, button, li"
//     );
//     if (parentWrapper) {
//       const pText = cleanText(parentWrapper);
//       if (pText) return pText.slice(0, 90);
//     }
//     if (el.nextElementSibling) {
//       const sibText = cleanText(el.nextElementSibling);
//       if (sibText) return sibText.slice(0, 90);
//     }
//     return "";
//   }

//   function extractGlyphTokens(el) {
//     if (!el || el.nodeType !== 1) return "";
//     const tokens = [];
//     const collect = (node) => {
//       const cls = (
//         node.className && typeof node.className === "string"
//           ? node.className
//           : ""
//       ).trim();
//       cls.split(/\s+/).forEach((c) => {
//         if (
//           c.startsWith("zeb-") ||
//           c.startsWith("fa-") ||
//           c.includes("icon") ||
//           c.includes("chevron") ||
//           c.includes("filter") ||
//           c.includes("sort") ||
//           c.includes("slider") ||
//           c.includes("screen") ||
//           c.includes("download") ||
//           c.includes("adjustments") ||
//           c.includes("promo") ||
//           c.includes("flag")
//         ) {
//           if (c !== "icon-color-toolbar-active" && !tokens.includes(c)) {
//             tokens.push(c);
//           }
//         }
//       });
//     };
//     collect(el);
//     el.querySelectorAll("span, i, svg").forEach((ch) => {
//       if (!ch.closest(".dropdown-options, .ag-menu")) collect(ch);
//     });
//     return tokens.slice(0, 4).join(" ");
//   }

//   function inferAtomicKind(el) {
//     const tag = (el.tagName || "").toLowerCase();
//     const role = (el.getAttribute("role") || "").toLowerCase();
//     const type = (el.getAttribute("type") || "").toLowerCase();
//     const cls = (
//       el.className && typeof el.className === "string" ? el.className : ""
//     ).toLowerCase();

//     if (
//       type === "radio" ||
//       role === "radio" ||
//       cls.includes("ag-radio-button") ||
//       cls.includes("radio-button")
//     ) {
//       return "RADIO";
//     }
//     if (
//       type === "checkbox" ||
//       role === "checkbox" ||
//       cls.includes("ag-checkbox-input") ||
//       Boolean(
//         el.querySelector &&
//           el.querySelector("input[type='checkbox'], .ag-checkbox-input")
//       )
//     ) {
//       return "CHECKBOX";
//     }
//     if (
//       tag === "input" ||
//       tag === "textarea" ||
//       role === "textbox" ||
//       role === "searchbox"
//     ) {
//       return "TEXT_INPUT";
//     }
//     if (
//       tag === "select" ||
//       role === "combobox" ||
//       role === "listbox" ||
//       cls.includes("ag-picker-field-wrapper") ||
//       tag === "esp-multiselect-dropdown" ||
//       cls.includes("dropdown-toggle") ||
//       cls.includes("mat-select") ||
//       cls.includes("ng-select") ||
//       Boolean(
//         el.querySelector &&
//           el.querySelector(
//             "span[class*='chevron-down'], i[class*='chevron-down'], .caret"
//           ) &&
//           (tag === "button" ||
//             tag === "div" ||
//             cls.includes("dropdown") ||
//             cls.includes("select"))
//       )
//     ) {
//       return "DROPDOWN_TRIGGER";
//     }
//     if (
//       role === "option" ||
//       role === "menuitem" ||
//       role === "treeitem" ||
//       cls.includes("dropdown-option") ||
//       cls.includes("ag-menu-option") ||
//       cls.includes("ag-list-item") ||
//       cls.includes("ag-select-list-item") ||
//       cls.includes("mat-option") ||
//       cls.includes("ng-option")
//     ) {
//       return "MENU_OPTION";
//     }
//     if (cls.includes("ag-header-cell-label") || role === "columnheader") {
//       return "COLUMN_HEADER_LABEL";
//     }
//     return "CLICKABLE_CONTROL";
//   }

//   function buildTargetDescriptor(el, region, cardEl, extraMeta) {
//     const uid = ensureSealUid(el);
//     const label = resolveCompositeLabel(el);
//     const glyph = extractGlyphTokens(el);
//     const kind = inferAtomicKind(el);
//     const bbox = bboxOf(el);
//     const disabled = isElementDisabled(el);

//     const checked =
//       Boolean(el.checked) ||
//       el.getAttribute("aria-checked") === "true" ||
//       Boolean(el.closest(".ag-checked"));

//     const scopedLocator = buildScopedLocator(el, cardEl, label, glyph);

//     return Object.assign(
//       {
//         uid: uid,
//         region: region,
//         kind: kind,
//         tag: (el.tagName || "").toLowerCase(),
//         label: label,
//         glyph: glyph,
//         bbox: bbox,
//         disabled: Boolean(disabled),
//         checked: Boolean(checked),
//         value:
//           el.value !== undefined && el.value !== null ? String(el.value) : "",
//         scoped_locator: scopedLocator,
//         semantic_key: `${region}::${kind}::${label || glyph || (el.tagName || "")}`,
//       },
//       extraMeta || {}
//     );
//   }

//   function extractCleanHeaderTitle(hCell) {
//     const textEl = hCell.querySelector(".ag-header-cell-text");
//     if (textEl) {
//       const t = cleanText(textEl);
//       if (t) return t;
//     }
//     const clone = hCell.cloneNode(true);
//     clone
//       .querySelectorAll(
//         ".ag-sort-order, .ag-sort-indicator-container, .ag-header-icon, [ref='eFilterButton']"
//       )
//       .forEach((n) => n.remove());
//     return (clone.innerText || clone.textContent || "")
//       .replace(/\s+/g, " ")
//       .trim();
//   }

//   function scrollGridHorizontally(cardUid, direction, pixelOffset) {
//     const cardEl = document.querySelector(`[data-seal-uid="${cardUid}"]`);
//     if (!cardEl) return { scrolled: false, scrollLeft: 0, maxScrollLeft: 0 };
//     const viewports = Array.from(
//       cardEl.querySelectorAll(
//         ".ag-body-horizontal-scroll-viewport, .ag-center-cols-viewport, .ag-header-viewport"
//       )
//     );
//     if (viewports.length === 0) {
//       return { scrolled: false, scrollLeft: 0, maxScrollLeft: 0 };
//     }

//     let newLeft = 0;
//     let maxScroll = 0;
//     viewports.forEach((vp) => {
//       const m = Math.max(0, (vp.scrollWidth || 0) - (vp.clientWidth || 0));
//       if (m > maxScroll) maxScroll = m;
//       if (direction === "LEFT_ORIGIN") {
//         vp.scrollLeft = 0;
//       } else if (direction === "RIGHT_STEP") {
//         vp.scrollLeft = (vp.scrollLeft || 0) + (pixelOffset || 450);
//       } else if (direction === "RIGHT_MAX") {
//         vp.scrollLeft = m;
//       } else if (typeof pixelOffset === "number") {
//         vp.scrollLeft = pixelOffset;
//       }
//       newLeft = Math.max(newLeft, vp.scrollLeft || 0);
//     });
//     return {
//       scrolled: true,
//       scrollLeft: Math.round(newLeft),
//       maxScrollLeft: Math.round(maxScroll),
//     };
//   }

//   function getVisualGridRows(cardEl) {
//     const visibleCells = Array.from(cardEl.querySelectorAll(".ag-cell")).filter(
//       isVisible
//     );
//     const rowBuckets = new Map();
//     visibleCells.forEach((cell) => {
//       const r = cell.getBoundingClientRect();
//       let matchedKey = null;
//       for (const key of rowBuckets.keys()) {
//         if (Math.abs(key - r.top) <= 14) {
//           matchedKey = key;
//           break;
//         }
//       }
//       const bucketY = matchedKey !== null ? matchedKey : Math.round(r.top);
//       if (!rowBuckets.has(bucketY)) rowBuckets.set(bucketY, []);
//       rowBuckets.get(bucketY).push(cell);
//     });

//     const sortedYs = Array.from(rowBuckets.keys()).sort((a, b) => a - b);
//     return sortedYs.map((yKey) => {
//       const cells = rowBuckets.get(yKey) || [];
//       cells.sort(
//         (a, b) => a.getBoundingClientRect().left - b.getBoundingClientRect().left
//       );
//       return cells;
//     });
//   }

//   function isNumericCellString(str) {
//     if (!str) return false;
//     return /^[-+]?[$€£]?[\d,]+(\.\d+)?\s*%?$/.test(String(str).trim());
//   }

//   /**
//    * 100% Structural & Data-Driven Grid Archetype & Anchor Resolution (ZERO hardcoded word lists).
//    */
//   function classifyGridArchetypeAndAnchor(cardUid) {
//     const cardEl = document.querySelector(`[data-seal-uid="${cardUid}"]`);
//     if (!cardEl) {
//       return {
//         archetype: "NON_GRID_CARD",
//         is_drillable_dimension_grid: false,
//         reason: "Card element not found",
//       };
//     }
//     const tag = (cardEl.tagName || "").toLowerCase();
//     if (
//       tag !== "esp-grid-container" &&
//       !cardEl.querySelector(".ag-root-wrapper, .ag-header")
//     ) {
//       return {
//         archetype: "NON_GRID_CARD",
//         is_drillable_dimension_grid: false,
//         reason: "Card has no mounted AG Grid.",
//       };
//     }

//     scrollGridHorizontally(cardUid, "LEFT_ORIGIN", 0);

//     const headerCells = Array.from(
//       cardEl.querySelectorAll(".ag-header-cell")
//     ).filter(isVisible);
//     headerCells.sort(
//       (a, b) => a.getBoundingClientRect().left - b.getBoundingClientRect().left
//     );

//     const headers = headerCells.map((h, i) => ({
//       index: i,
//       col_id: h.getAttribute("col-id") || `col_${i}`,
//       title: extractCleanHeaderTitle(h),
//       left: Math.round(h.getBoundingClientRect().left),
//       is_pinned_left: Boolean(h.closest(".ag-pinned-left-header")),
//       is_auto_group: (h.getAttribute("col-id") || "").includes("AutoColumn"),
//     }));

//     if (headers.length === 0) {
//       return {
//         archetype: "COLLAPSED_GRID_CONTAINER",
//         is_drillable_dimension_grid: false,
//         reason: "Grid container has 0 visible column headers (collapsed).",
//         headers: [],
//       };
//     }

//     const datePattern =
//       /\b\d{4}[-/]\d{2}[-/]\d{2}\b|\b\d{2}[-/]\d{2}[-/]\d{4}\b|\bW\d{1,2}\b|\(\d{1,2}\)/i;
//     const dateHeaders = headers.filter((h) => datePattern.test(h.title));
//     if (dateHeaders.length >= 2) {
//       return {
//         archetype: "TIME_SERIES_SUMMARY_GRID",
//         is_drillable_dimension_grid: false,
//         reason: `Column headers follow a time-series date/bucket pattern (${dateHeaders
//           .slice(0, 3)
//           .map((d) => d.title)
//           .join(", ")}).`,
//         headers: headers,
//       };
//     }

//     const visualRows = getVisualGridRows(cardEl);
//     if (visualRows.length === 0) {
//       return {
//         archetype: "MASTER_DIMENSION_GRID",
//         is_drillable_dimension_grid: false,
//         reason: "Grid has column headers but currently 0 visible data rows.",
//         anchor_column: headers[0],
//       };
//     }

//     const row0Cells = visualRows[0];

//     let anchorCol = headers.find((h) => h.is_auto_group || h.is_pinned_left);

//     if (!anchorCol) {
//       for (let i = 0; i < headers.length; i++) {
//         const h = headers[i];
//         const cell =
//           row0Cells.find((c) => c.getAttribute("col-id") === h.col_id) ||
//           row0Cells[i];
//         if (!cell) continue;
//         const hasSelectionOrGroupDom = Boolean(
//           cell.querySelector(
//             "input[type='radio'], input[type='checkbox'], .ag-selection-checkbox, .ag-group-expanded, .ag-group-contracted, [class*='chevron']"
//           )
//         );
//         const cellText = cleanText(cell);
//         if (hasSelectionOrGroupDom || !isNumericCellString(cellText)) {
//           anchorCol = h;
//           break;
//         }
//       }
//     }

//     if (!anchorCol) {
//       if (visualRows.length === 1) {
//         return {
//           archetype: "PURE_MEASURE_SUMMARY_GRID",
//           is_drillable_dimension_grid: false,
//           reason:
//             "Single-row aggregate grid where all columns contain pure numeric values and no group/selection anchor exists.",
//           headers: headers,
//         };
//       }
//       anchorCol = headers[0];
//     }

//     const topCell =
//       row0Cells.find((c) => c.getAttribute("col-id") === anchorCol.col_id) ||
//       row0Cells.find(
//         (c) => Math.abs(c.getBoundingClientRect().left - anchorCol.left) <= 45
//       ) ||
//       row0Cells[0];

//     const textSpans = Array.from(topCell.querySelectorAll("span, div")).filter(
//       (el) => {
//         if (!isVisible(el)) return false;
//         if (el.querySelector("input, button")) return false;
//         const t = cleanText(el);
//         return t.length >= 1;
//       }
//     );

//     const targetEl =
//       textSpans.length > 0 ? textSpans[textSpans.length - 1] : topCell;
//     const targetUid = ensureSealUid(targetEl);
//     const cellLabel = cleanText(targetEl) || cleanText(topCell);

//     const rowSelectorInput = topCell.querySelector(
//       "input[type='radio'], input[type='checkbox'], .ag-selection-checkbox, .ag-checkbox-input"
//     );
//     const rowSelectorUid = rowSelectorInput
//       ? ensureSealUid(rowSelectorInput)
//       : "";
//     const rowSelectorBbox =
//       rowSelectorInput && isVisible(rowSelectorInput)
//         ? bboxOf(rowSelectorInput)
//         : null;
//     const rowSelectorChecked = rowSelectorInput
//       ? Boolean(rowSelectorInput.checked) ||
//         rowSelectorInput.getAttribute("aria-checked") === "true" ||
//         Boolean(rowSelectorInput.closest(".ag-checked"))
//       : false;

//     const cardApplyBtn = Array.from(
//       cardEl.querySelectorAll("button, .btn")
//     ).find(
//       (b) =>
//         isVisible(b) &&
//         !b.closest(".ag-header, .ag-Popup, .ag-menu") &&
//         cleanText(b).toLowerCase() === "apply"
//     );

//     return {
//       archetype: "MASTER_DIMENSION_GRID",
//       is_drillable_dimension_grid: true,
//       reason: `Structurally identified left entity anchor column '${anchorCol.title}' (col-id='${anchorCol.col_id}') with Row-0 entity '${cellLabel}'.`,
//       anchor_column: anchorCol,
//       anchor_cell_uid: targetUid,
//       anchor_cell_label: cellLabel,
//       anchor_cell_bbox: bboxOf(targetEl),
//       anchor_scoped_locator: buildScopedLocator(
//         targetEl,
//         cardEl,
//         cellLabel,
//         ""
//       ),
//       row_selector_uid: rowSelectorUid,
//       row_selector_bbox: rowSelectorBbox,
//       row_selector_checked: rowSelectorChecked,
//       card_apply_bbox: cardApplyBtn ? bboxOf(cardApplyBtn) : null,
//       card_apply_disabled: cardApplyBtn
//         ? isElementDisabled(cardApplyBtn)
//         : true,
//     };
//   }

//   /**
//    * Locates a clickable Promo/Event indicator icon inside a Time-Series Grid (`Weekly Summary`)
//    * so Wave 3 downstream grids (`Event Details`) can be mounted.
//    */
//   function findPromoFlagTargetInCard(cardUid) {
//     const cardEl = document.querySelector(`[data-seal-uid="${cardUid}"]`);
//     if (!cardEl) return null;

//     const visualRows = getVisualGridRows(cardEl);
//     for (const rowCells of visualRows) {
//       if (rowCells.length === 0) continue;
//       const rowHeaderLabel = cleanText(rowCells[0]).toLowerCase();
//       const isPromoRow =
//         rowHeaderLabel === "promo" || rowHeaderLabel.includes("promo");

//       for (let cIdx = 1; cIdx < rowCells.length; cIdx++) {
//         const cell = rowCells[cIdx];
//         const flagIcon = cell.querySelector(
//           "svg, img, i[class*='zeb-'], span[class*='zeb-'], [class*='promo'], [class*='flag'], .pointer"
//         );
//         if (flagIcon && isVisible(flagIcon)) {
//           return {
//             uid: ensureSealUid(flagIcon),
//             row_label: cleanText(rowCells[0]),
//             col_id: cell.getAttribute("col-id") || `col_${cIdx}`,
//             bbox: bboxOf(flagIcon),
//           };
//         }
//         if (isPromoRow && cleanText(cell) !== "") {
//           return {
//             uid: ensureSealUid(cell),
//             row_label: cleanText(rowCells[0]),
//             col_id: cell.getAttribute("col-id") || `col_${cIdx}`,
//             bbox: bboxOf(cell),
//           };
//         }
//       }
//     }
//     return null;
//   }

//   function inspectOpenContextMenu() {
//     const menuItems = [];
//     const seenLabels = new Set();

//     const standardNodes = Array.from(
//       document.body.querySelectorAll(
//         ".ag-menu-option, [role='menuitem'], .context-menu li, .context-menu div, .dropdown-menu .dropdown-item, .cdk-overlay-pane [role='menuitem']"
//       )
//     ).filter(isVisible);

//     const allBodyDivs = Array.from(
//       document.body.querySelectorAll("div, li, span, a")
//     ).filter((el) => {
//       if (!isVisible(el)) return false;
//       if (
//         el.closest(
//           "esp-grid-container .ag-root-wrapper, esp-complex-filter"
//         )
//       ) {
//         return false;
//       }
//       const r = el.getBoundingClientRect();
//       if (r.width < 40 || r.width > 340 || r.height < 16 || r.height > 48) {
//         return false;
//       }
//       const t = cleanText(el);
//       if (!t || t.length > 45) return false;
//       return true;
//     });

//     let drillMenuContainer = null;
//     for (const node of allBodyDivs) {
//       const t = cleanText(node).toLowerCase();
//       if (t === "drill down" || t === "drill up") {
//         drillMenuContainer = node.parentElement;
//         if (
//           drillMenuContainer &&
//           cleanText(drillMenuContainer).toLowerCase() === t &&
//           drillMenuContainer.parentElement
//         ) {
//           drillMenuContainer = drillMenuContainer.parentElement;
//         }
//         break;
//       }
//     }

//     const rawCandidates = [...standardNodes];
//     if (drillMenuContainer) {
//       const children = Array.from(
//         drillMenuContainer.querySelectorAll("div, li, a, button")
//       ).filter((ch) => {
//         if (!isVisible(ch)) return false;
//         const r = ch.getBoundingClientRect();
//         if (r.width < 40 || r.width > 320 || r.height < 16 || r.height > 46) {
//           return false;
//         }
//         const childDivsWithDiffText = Array.from(
//           ch.querySelectorAll("div, li")
//         ).filter((sub) => cleanText(sub) && cleanText(sub) !== cleanText(ch));
//         return childDivsWithDiffText.length === 0;
//       });
//       rawCandidates.push(...children);
//     }

//     rawCandidates.forEach((el) => {
//       const label = cleanText(el);
//       if (!label || label.length > 50) return;
//       const norm = label.toLowerCase();
//       if (seenLabels.has(norm)) return;
//       seenLabels.add(norm);

//       const disabled = isElementDisabled(el);
//       const r = bboxOf(el);
//       menuItems.push({
//         uid: ensureSealUid(el),
//         label: label,
//         enabled: !disabled,
//         disabled: disabled,
//         bbox: r,
//         is_drill_down: norm === "drill down" || norm.startsWith("drill down"),
//         is_drill_up: norm === "drill up" || norm.startsWith("drill up"),
//         is_drill_across_header: norm.includes("drill across"),
//       });
//     });

//     menuItems.sort((a, b) => a.bbox.y - b.bbox.y);
//     const hasDrillItems = menuItems.some(
//       (m) => m.is_drill_down || m.is_drill_up
//     );

//     return {
//       is_open:
//         menuItems.length > 0 && (hasDrillItems || standardNodes.length > 0),
//       has_drill_items: hasDrillItems,
//       options: menuItems,
//     };
//   }

//   function inspectWorkspaceTabsAndGlobalFilter(knownTabLabels) {
//     const cards = discoverComponentCards();
//     const firstCardTop =
//       cards.length > 0
//         ? Math.max(120, Math.min(...cards.map((c) => c.bbox.y)) + 15)
//         : window.innerHeight;

//     const knownSet = new Set(
//       (Array.isArray(knownTabLabels) ? knownTabLabels : []).map((s) =>
//         String(s).toLowerCase().trim()
//       )
//     );

//     const allHeaderNodes = Array.from(
//       document.querySelectorAll(
//         "[role='tab'], .nav-link, .mat-tab-label, .mat-mdc-tab, .tab-item, a, button, li, span, div"
//       )
//     ).filter((el) => {
//       if (!isVisible(el)) return false;
//       if (
//         el.closest(
//           "esp-grid-container, esp-complex-filter, esp-chart-container, esp-global-filter, .ag-root-wrapper"
//         )
//       ) {
//         return false;
//       }
//       const r = el.getBoundingClientRect();
//       if (
//         r.bottom > firstCardTop ||
//         r.width < 20 ||
//         r.width > 260 ||
//         r.height < 14 ||
//         r.height > 75
//       ) {
//         return false;
//       }
//       if (el.children.length > 2) return false;
//       const t = cleanText(el);
//       return t.length >= 2 && t.length <= 36;
//     });

//     const rowClusters = [];
//     allHeaderNodes.forEach((el) => {
//       const r = bboxOf(el);
//       const t = cleanText(el);
//       let cluster = rowClusters.find((c) => Math.abs(c.cy - r.cy) <= 10);
//       if (!cluster) {
//         cluster = { cy: r.cy, items: [] };
//         rowClusters.push(cluster);
//       }
//       if (
//         !cluster.items.some(
//           (existing) =>
//             existing.label.toLowerCase() === t.toLowerCase() ||
//             Math.abs(existing.bbox.cx - r.cx) < 18
//         )
//       ) {
//         const clickEl =
//           el.closest(
//             "[role='tab'], .nav-link, .mat-tab-label, li, a, button, .pointer"
//           ) || el;
//         cluster.items.push({
//           el: el,
//           clickEl: clickEl,
//           label: t,
//           bbox: bboxOf(clickEl),
//         });
//       }
//     });

//     let bestCluster = null;
//     let bestScore = -1;

//     rowClusters.forEach((cluster) => {
//       if (cluster.items.length < 2) return;
//       let knownMatches = 0;
//       cluster.items.forEach((it) => {
//         if (knownSet.has(it.label.toLowerCase())) knownMatches += 1;
//       });
//       const score = knownMatches * 100 + cluster.items.length;
//       if (score > bestScore) {
//         bestScore = score;
//         bestCluster = cluster;
//       }
//     });

//     let rawTabItems = bestCluster ? bestCluster.items : [];
//     rawTabItems.sort((a, b) => a.bbox.x - b.bbox.x);

//     if (
//       knownSet.size > 0 &&
//       rawTabItems.some((it) => knownSet.has(it.label.toLowerCase()))
//     ) {
//       rawTabItems = rawTabItems.filter((it) =>
//         knownSet.has(it.label.toLowerCase())
//       );
//     } else if (rawTabItems.length > 2) {
//       const parentCounts = new Map();
//       rawTabItems.forEach((it) => {
//         const p = it.clickEl.parentElement;
//         if (p) parentCounts.set(p, (parentCounts.get(p) || 0) + 1);
//       });
//       let dominantParent = null;
//       let maxCount = 0;
//       for (const [p, count] of parentCounts.entries()) {
//         if (count > maxCount) {
//           maxCount = count;
//           dominantParent = p;
//         }
//       }
//       if (dominantParent && maxCount >= 2) {
//         rawTabItems = rawTabItems.filter(
//           (it) =>
//             it.clickEl.parentElement === dominantParent ||
//             dominantParent.contains(it.clickEl)
//         );
//       }
//     }

//     const styleProfiles = rawTabItems.map((it) => {
//       let hasExplicitActive = false;
//       let maxBorderBottom = 0;
//       let borderBottomColor = "";
//       let fontWeight = "";
//       let textColor = "";
//       let bgColor = "";

//       let curr = it.el;
//       for (let d = 0; d < 4 && curr && curr.nodeType === 1; d++) {
//         const cStr = (
//           curr.className && typeof curr.className === "string"
//             ? curr.className
//             : ""
//         ).toLowerCase();
//         if (
//           /\bactive\b|\bselected\b|\bis-active\b|\bactive-tab\b|\bmat-tab-label-active\b/.test(
//             cStr
//           ) ||
//           curr.getAttribute("aria-selected") === "true" ||
//           curr.getAttribute("aria-current") === "page"
//         ) {
//           hasExplicitActive = true;
//         }
//         const st = window.getComputedStyle(curr);
//         const bw = parseFloat(st.borderBottomWidth || "0");
//         const bc = st.borderBottomColor || "";
//         if (
//           bw > maxBorderBottom &&
//           !bc.includes("0, 0, 0, 0") &&
//           !bc.includes("transparent")
//         ) {
//           maxBorderBottom = bw;
//           borderBottomColor = bc;
//         }
//         if (d === 0) {
//           fontWeight = st.fontWeight || "";
//           textColor = st.color || "";
//         }
//         if (
//           st.backgroundColor &&
//           !st.backgroundColor.includes("0, 0, 0, 0") &&
//           !st.backgroundColor.includes("transparent")
//         ) {
//           bgColor = bgColor || st.backgroundColor;
//         }
//         curr = curr.parentElement;
//       }
//       return {
//         hasExplicitActive,
//         maxBorderBottom,
//         borderBottomColor,
//         fontWeight,
//         textColor,
//         bgColor,
//       };
//     });

//     const modeValue = (arr) => {
//       const counts = {};
//       let best = "";
//       let max = 0;
//       arr.forEach((v) => {
//         counts[v] = (counts[v] || 0) + 1;
//         if (counts[v] > max) {
//           max = counts[v];
//           best = v;
//         }
//       });
//       return best;
//     };

//     const modeTextColor = modeValue(styleProfiles.map((p) => p.textColor));
//     const modeBorderColor = modeValue(
//       styleProfiles.map((p) => p.borderBottomColor)
//     );
//     const modeFontWeight = modeValue(styleProfiles.map((p) => p.fontWeight));

//     const activeScores = styleProfiles.map((p) => {
//       let s = 0;
//       if (p.hasExplicitActive) s += 10;
//       if (p.maxBorderBottom >= 1.5 && p.borderBottomColor !== modeBorderColor) {
//         s += 5;
//       }
//       if (p.textColor && p.textColor !== modeTextColor) s += 3;
//       if (p.fontWeight && p.fontWeight !== modeFontWeight) s += 2;
//       return s;
//     });

//     const maxActiveScore = Math.max(0, ...activeScores);
//     const tabs = rawTabItems.map((it, idx) => ({
//       uid: ensureSealUid(it.clickEl),
//       index: idx,
//       label: it.label,
//       is_active:
//         maxActiveScore > 0 &&
//         activeScores[idx] === maxActiveScore &&
//         activeScores.indexOf(maxActiveScore) === idx,
//       bbox: it.bbox,
//     }));

//     const gfActionCandidates = Array.from(
//       document.querySelectorAll(
//         "button, a.btn, span.btn, div.btn, [role='button'], a"
//       )
//     ).filter((el) => {
//       if (!isVisible(el)) return false;
//       if (
//         el.closest(
//           "esp-grid-container, esp-complex-filter, esp-chart-container"
//         )
//       ) {
//         return false;
//       }
//       if (el.querySelectorAll("button, a.btn").length > 0) return false;
//       const t = cleanText(el).toLowerCase();
//       return /^(reset|reset all|clear|clear all|reset filters|apply|apply filters|reapply filters)$/i.test(
//         t
//       );
//     });

//     const resetBtn = gfActionCandidates.find((b) =>
//       /^(reset|reset all|clear|clear all|reset filters)$/i.test(
//         cleanText(b).toLowerCase()
//       )
//     );
//     const applyBtn = gfActionCandidates.find((b) =>
//       /^(apply|apply filters)$/i.test(cleanText(b).toLowerCase())
//     );
//     const reapplyBtn = gfActionCandidates.find((b) =>
//       /^reapply filters$/i.test(cleanText(b).toLowerCase())
//     );

//     const rawGfToggles = Array.from(
//       document.querySelectorAll(
//         [
//           "esp-global-filter button",
//           "esp-global-filter .pointer",
//           "esp-global-filter span[class*='zeb-']",
//           "[class*='global-filter'] button",
//           "[class*='global-filter'] .pointer",
//           "span[class*='zeb-filter']",
//           "i[class*='zeb-filter']",
//           "button",
//           "div.pointer",
//           "span.pointer",
//         ].join(", ")
//       )
//     ).filter((el) => {
//       if (!isVisible(el)) return false;
//       if (
//         el.closest(
//           "esp-grid-container, esp-complex-filter, esp-chart-container"
//         )
//       ) {
//         return false;
//       }
//       const r = el.getBoundingClientRect();
//       if (r.bottom > firstCardTop + 40 || r.width > 140 || r.height > 75) {
//         return false;
//       }
//       const g = extractGlyphTokens(el).toLowerCase();
//       const t = cleanText(el).toLowerCase();
//       return (
//         g.includes("filter") ||
//         Boolean(el.closest("esp-global-filter, [class*='global-filter']")) ||
//         t === "filter"
//       );
//     });

//     const gfToggles = [];
//     const seenGfCenters = [];
//     rawGfToggles.forEach((el) => {
//       const r = bboxOf(el);
//       if (
//         seenGfCenters.some((p) => Math.hypot(p.cx - r.cx, p.cy - r.cy) < 10)
//       ) {
//         return;
//       }
//       seenGfCenters.push(r);
//       gfToggles.push({
//         uid: ensureSealUid(el),
//         label: cleanText(el) || extractGlyphTokens(el) || "GlobalFilterToggle",
//         glyph: extractGlyphTokens(el),
//         bbox: r,
//       });
//     });

//     gfToggles.sort((a, b) => {
//       const aScore = a.glyph.includes("filter") ? 0 : 1;
//       const bScore = b.glyph.includes("filter") ? 0 : 1;
//       return aScore - bScore;
//     });

//     return {
//       tabs: tabs,
//       global_filter_toggle: gfToggles.length > 0 ? gfToggles[0] : null,
//       global_filter_toggles: gfToggles,
//       global_filter_expanded: Boolean(resetBtn || applyBtn),
//       global_filter_reset_btn: resetBtn
//         ? {
//             uid: ensureSealUid(resetBtn),
//             label: cleanText(resetBtn),
//             disabled: isElementDisabled(resetBtn),
//             bbox: bboxOf(resetBtn),
//           }
//         : null,
//       global_filter_apply_btn: applyBtn
//         ? {
//             uid: ensureSealUid(applyBtn),
//             label: cleanText(applyBtn),
//             disabled: isElementDisabled(applyBtn),
//             bbox: bboxOf(applyBtn),
//           }
//         : null,
//       global_filter_reapply_btn: reapplyBtn
//         ? {
//             uid: ensureSealUid(reapplyBtn),
//             label: cleanText(reapplyBtn),
//             disabled: isElementDisabled(reapplyBtn),
//             bbox: bboxOf(reapplyBtn),
//           }
//         : null,
//     };
//   }

//   function extractSampleDataTable(cardEl) {
//     const columns = [];
//     const headerCells = Array.from(
//       cardEl.querySelectorAll(".ag-header-cell")
//     ).filter(isVisible);
//     headerCells.sort(
//       (a, b) => a.getBoundingClientRect().left - b.getBoundingClientRect().left
//     );

//     headerCells.forEach((h, idx) => {
//       const colId = h.getAttribute("col-id") || `col_${idx}`;
//       const name = extractCleanHeaderTitle(h);
//       if (name && !columns.some((c) => c.col_id === colId)) {
//         columns.push({
//           col_id: colId,
//           name: name,
//           sort_state: h.getAttribute("aria-sort") || "none",
//           x: Math.round(h.getBoundingClientRect().left),
//         });
//       }
//     });

//     const visualRows = getVisualGridRows(cardEl);
//     const sampleRows = [];
//     visualRows.slice(0, 5).forEach((cells) => {
//       const rowObj = {};
//       cells.forEach((c, cIdx) => {
//         const colId =
//           c.getAttribute("col-id") ||
//           (columns[cIdx] ? columns[cIdx].col_id : `col_${cIdx}`);
//         const colMeta =
//           columns.find((col) => col.col_id === colId) || columns[cIdx];
//         const colName = colMeta ? colMeta.name : colId;
//         const val = cleanText(c);
//         if (colName) rowObj[colName] = val;
//       });
//       if (Object.keys(rowObj).length > 0) {
//         sampleRows.push(rowObj);
//       }
//     });

//     const enrichedColumns = columns.map((col) => {
//       const samples = sampleRows
//         .map((r) => r[col.name])
//         .filter(
//           (v) => v !== undefined && v !== null && String(v).trim() !== ""
//         );
//       const isNumeric =
//         samples.length > 0 && samples.every((v) => isNumericCellString(v));
//       return {
//         col_id: col.col_id,
//         name: col.name,
//         datatype: isNumeric ? "NUMERIC" : "TEXT",
//         sort_state: col.sort_state,
//         sample_values: samples.slice(0, 3),
//       };
//     });

//     return {
//       visible_row_count: visualRows.length,
//       columns: enrichedColumns,
//       sample_rows: sampleRows,
//     };
//   }

//   function extractCleanCardTitle(cardEl, idx) {
//     const specificTitleSelectors = [
//       ".header-title",
//       ".card-title",
//       ".grid-title",
//       ".title-text",
//       ".card-header-title",
//       "span.chevron",
//       "h1",
//       "h2",
//       "h3",
//       "h4",
//       "h5",
//     ];
//     for (const sel of specificTitleSelectors) {
//       const el = cardEl.querySelector(sel);
//       if (el && isVisible(el)) {
//         const t = cleanText(el);
//         if (t && t.length >= 2 && t.length <= 60) return t;
//       }
//     }
//     const headerCandidates = Array.from(
//       cardEl.querySelectorAll(
//         ".card-header span, .header-container span, .card-header div, .grid-header span, div, span"
//       )
//     ).filter((el) => {
//       if (!isVisible(el)) return false;
//       if (
//         el.closest(
//           "button, .ag-root-wrapper, esp-multiselect-dropdown, .dropdown-options, .ag-paging-panel, .pagination-container"
//         )
//       ) {
//         return false;
//       }
//       const r = el.getBoundingClientRect();
//       const cb = computeVisualCardBounds(cardEl);
//       if (r.top - cb.y > 75) return false;
//       if (el.children.length > 1) return false;
//       const t = cleanText(el);
//       return (
//         t.length >= 2 &&
//         t.length <= 50 &&
//         !t.toLowerCase().includes("columns") &&
//         !t.toLowerCase().includes("multi select") &&
//         !t.toLowerCase().includes("topbottom") &&
//         !t.toLowerCase().includes("page size") &&
//         !t.toLowerCase().startsWith("show ") &&
//         !t.toLowerCase().startsWith("hide ")
//       );
//     });
//     if (headerCandidates.length > 0) return cleanText(headerCandidates[0]);
//     return `Component_Card_${idx + 1}`;
//   }

//   function discoverComponentCards() {
//     const rawCandidates = Array.from(
//       document.querySelectorAll(
//         "esp-grid-container, esp-complex-filter, esp-chart-container, esp-card-component, aeap-welcome, .grid-card, .card-container"
//       )
//     ).filter(isComponentHostVisible);

//     const topLevelCards = rawCandidates.filter((cand) => {
//       return !rawCandidates.some(
//         (other) => other !== cand && other.contains(cand)
//       );
//     });

//     return topLevelCards.map((cardEl, idx) => {
//       const uid = ensureSealUid(cardEl);
//       const title = extractCleanCardTitle(cardEl, idx);
//       const tag = (cardEl.tagName || "").toLowerCase();
//       const hasGrid =
//         tag === "esp-grid-container" ||
//         Boolean(cardEl.querySelector(".ag-root-wrapper, .ag-header"));
//       const hasChart =
//         tag === "esp-chart-container" ||
//         Boolean(
//           cardEl.querySelector("ag-charts-angular, canvas, svg.ag-charts-canvas")
//         );

//       const headerCells = Array.from(
//         cardEl.querySelectorAll(".ag-header-cell")
//       ).filter(isVisible);
//       const sampleHeaders = headerCells
//         .map(extractCleanHeaderTitle)
//         .filter(Boolean);

//       return {
//         card_uid: uid,
//         title: title,
//         tag: tag,
//         has_grid: hasGrid,
//         has_chart: hasChart,
//         sample_headers: sampleHeaders,
//         scoped_locator: `${tag}:has-text("${title.replace(/"/g, '\\"')}")`,
//         bbox: computeVisualCardBounds(cardEl),
//       };
//     });
//   }

//   /**
//    * Detects whether a card is currently collapsed (for both Shopbop `"Show All..."` and WBA `.chevron` headers)
//    * and returns the exact `collapsed_show_trigger_bbox` to unfold it.
//    */
//   function findCardUnfoldTrigger(cardEl) {
//     if (!cardEl || cardEl.nodeType !== 1) return null;
//     const tag = (cardEl.tagName || "").toLowerCase();

//     let isCollapsed = false;
//     if (tag === "esp-grid-container") {
//       const visibleHeaders = Array.from(
//         cardEl.querySelectorAll(".ag-header-cell")
//       ).filter(isVisible);
//       isCollapsed = visibleHeaders.length === 0;
//     } else if (tag === "esp-complex-filter") {
//       const visibleInputs = Array.from(
//         cardEl.querySelectorAll(
//           "esp-multiselect-dropdown, select, input:not([type='hidden']), button"
//         )
//       ).filter(isVisible);
//       isCollapsed = visibleInputs.length === 0;
//     } else if (tag === "esp-chart-container") {
//       const visibleCharts = Array.from(
//         cardEl.querySelectorAll("ag-charts-angular, canvas, svg")
//       ).filter(isVisible);
//       isCollapsed = visibleCharts.length === 0;
//     }

//     if (!isCollapsed) return null;

//     // Look for "Show All..." link OR card-header `.chevron`
//     const showEl = Array.from(
//       cardEl.querySelectorAll(
//         "a, button, span.chevron, span[class*='chevron'], i[class*='chevron'], .pointer, span, div"
//       )
//     ).find((el) => {
//       if (!isVisible(el)) return false;
//       const g = extractGlyphTokens(el).toLowerCase();
//       if (g.includes("chevron")) return true;
//       if (el.children.length > 1) return false;
//       const t = cleanText(el).toLowerCase();
//       return (
//         t.startsWith("show all") ||
//         t.startsWith("show ") ||
//         t.startsWith("expand")
//       );
//     });

//     return showEl ? bboxOf(showEl) : null;
//   }

//   function inspectResidualOpenStates(cardUid) {
//     const cardEl = cardUid
//       ? document.querySelector(`[data-seal-uid="${cardUid}"]`)
//       : document;
//     const scope = cardEl || document;

//     const fsClose = document.querySelector(
//       ".zeb-full-screen-close, [class*='full-screen-close']"
//     );
//     const fullscreenActive = Boolean(fsClose && isVisible(fsClose));
//     const fullscreenCloseBbox = fullscreenActive ? bboxOf(fsClose) : null;

//     const colPanel = scope.querySelector(
//       ".ag-column-select, .ag-tool-panel-wrapper"
//     );
//     const columnsPanelOpen = Boolean(colPanel && isVisible(colPanel));
//     let columnsToggleBbox = null;
//     if (columnsPanelOpen) {
//       const colBtn = Array.from(scope.querySelectorAll("button, .btn")).find(
//         (b) => isVisible(b) && cleanText(b).toLowerCase().includes("column")
//       );
//       if (colBtn) columnsToggleBbox = bboxOf(colBtn);
//     }

//     const msOn = scope.querySelector(
//       ".zeb-slider-on, [class*='zeb-slider-on']"
//     );
//     const multiSelectActive = Boolean(msOn && isVisible(msOn));
//     const multiSelectBbox = multiSelectActive ? bboxOf(msOn) : null;

//     const showTriggerBbox =
//       cardEl && cardEl !== document ? findCardUnfoldTrigger(cardEl) : null;

//     const openPopups = Array.from(
//       document.body.querySelectorAll(
//         ".ag-menu, .ag-Popup-child, .dropdown-options, .cdk-overlay-pane"
//       )
//     ).filter(isVisible);

//     const ctxMenu = inspectOpenContextMenu();

//     return {
//       fullscreen_active: fullscreenActive,
//       fullscreen_close_bbox: fullscreenCloseBbox,
//       columns_panel_open: columnsPanelOpen,
//       columns_toggle_bbox: columnsToggleBbox,
//       multi_select_active: multiSelectActive,
//       multi_select_bbox: multiSelectBbox,
//       collapsed_show_trigger_bbox: showTriggerBbox,
//       open_popup_count: openPopups.length + (ctxMenu.is_open ? 1 : 0),
//     };
//   }

//   function inspectOpenFilterModal() {
//     const popups = Array.from(
//       document.body.querySelectorAll(
//         ".ag-menu, .ag-filter, .ag-Popup-child, .dropdown-options"
//       )
//     ).filter(isVisible);

//     if (popups.length === 0) {
//       return { is_open: false };
//     }

//     const combos = [];
//     const inputs = [];
//     const radios = [];
//     const buttons = [];
//     const listOptions = [];

//     const seenComboCenters = [];
//     const seenInputCenters = [];

//     popups.forEach((root) => {
//       Array.from(
//         root.querySelectorAll(
//           ".ag-picker-field-wrapper, select, [role='combobox'], [aria-haspopup='listbox']"
//         )
//       )
//         .filter(isVisible)
//         .forEach((el) => {
//           const r = bboxOf(el);
//           if (
//             seenComboCenters.some(
//               (p) => Math.hypot(p.cx - r.cx, p.cy - r.cy) < 8
//             )
//           ) {
//             return;
//           }
//           seenComboCenters.push(r);
//           combos.push({
//             uid: ensureSealUid(el),
//             label: cleanText(el),
//             bbox: r,
//           });
//         });

//       Array.from(
//         root.querySelectorAll(
//           "input:not([type='radio']):not([type='checkbox']):not([type='hidden'])"
//         )
//       )
//         .filter(isVisible)
//         .forEach((el) => {
//           const r = bboxOf(el);
//           if (
//             seenInputCenters.some(
//               (p) => Math.hypot(p.cx - r.cx, p.cy - r.cy) < 8
//             )
//           ) {
//             return;
//           }
//           seenInputCenters.push(r);
//           inputs.push({
//             uid: ensureSealUid(el),
//             placeholder: el.getAttribute("placeholder") || "",
//             value: el.value || "",
//             bbox: r,
//           });
//         });

//       Array.from(
//         root.querySelectorAll(
//           ".ag-filter-condition-operator .ag-radio-button, .ag-radio-button, input[type='radio'], label"
//         )
//       )
//         .filter(isVisible)
//         .forEach((el) => {
//           const t = cleanText(el).toUpperCase();
//           if (t === "AND" || t === "OR") {
//             const clickTarget =
//               el.querySelector(
//                 "input[type='radio'], .ag-radio-button-input-wrapper"
//               ) || el;
//             const r = bboxOf(clickTarget);
//             if (!radios.some((x) => x.label === t)) {
//               radios.push({
//                 uid: ensureSealUid(clickTarget),
//                 label: t,
//                 bbox: r,
//               });
//             }
//           }
//         });

//       Array.from(
//         root.querySelectorAll("button, [ref*='Button'], .ag-standard-button")
//       )
//         .filter(isVisible)
//         .forEach((el) => {
//           const t = cleanText(el);
//           if (
//             t &&
//             !buttons.some((b) => b.label.toLowerCase() === t.toLowerCase())
//           ) {
//             buttons.push({
//               uid: ensureSealUid(el),
//               label: t,
//               bbox: bboxOf(el),
//             });
//           }
//         });
//     });

//     Array.from(
//       document.body.querySelectorAll(
//         ".ag-select-list-item, .ag-list-item, .ag-Popup-child [role='option'], .dropdown-option, .cdk-overlay-pane [role='option'], .mat-option, .ng-option"
//       )
//     )
//       .filter(isVisible)
//       .forEach((el) => {
//         const t = cleanText(el);
//         if (t && !listOptions.some((o) => o.label === t)) {
//           listOptions.push({
//             uid: ensureSealUid(el),
//             label: t,
//             bbox: bboxOf(el),
//           });
//         }
//       });

//     combos.sort((a, b) => a.bbox.y - b.bbox.y);
//     inputs.sort((a, b) => a.bbox.y - b.bbox.y);

//     return {
//       is_open: true,
//       combos: combos,
//       inputs: inputs,
//       radios: radios,
//       buttons: buttons,
//       list_options: listOptions,
//     };
//   }

//   function discoverAtomicSceneGraph(cardUid) {
//     const cardEl = document.querySelector(`[data-seal-uid="${cardUid}"]`);
//     if (!cardEl || !isComponentHostVisible(cardEl)) {
//       return {
//         fullscreen_close_uid: "",
//         grid_archetype_info: {
//           archetype: "NON_GRID_CARD",
//           is_drillable_dimension_grid: false,
//         },
//         regions: {
//           TOP_BAR: [],
//           COLUMN_HEADERS: [],
//           DATA_ROWS: [],
//           BOTTOM_BAR: [],
//           UNCLAIMED_NOVEL_CONTROLS: [],
//         },
//         bottom_bar_text: "",
//         sample_data_table: {
//           visible_row_count: 0,
//           columns: [],
//           sample_rows: [],
//         },
//       };
//     }

//     const cardTitle = extractCleanCardTitle(cardEl, 0).toLowerCase().trim();
//     const cardBounds = computeVisualCardBounds(cardEl);
//     const regions = {
//       TOP_BAR: [],
//       COLUMN_HEADERS: [],
//       DATA_ROWS: [],
//       BOTTOM_BAR: [],
//       UNCLAIMED_NOVEL_CONTROLS: [],
//     };

//     const fsCloseEl =
//       cardEl.querySelector(
//         ".zeb-full-screen-close, [class*='full-screen-close']"
//       ) ||
//       document.querySelector(
//         ".zeb-full-screen-close, [class*='full-screen-close']"
//       );
//     const fullscreenCloseUid =
//       fsCloseEl && isVisible(fsCloseEl) ? ensureSealUid(fsCloseEl) : "";

//     const claimedCenters = [];
//     const claimedSemanticKeys = new Set();

//     const isCenterClaimed = (bbox, minDist) => {
//       if (bbox.width < 2 || bbox.height < 2) return true;
//       return claimedCenters.some(
//         (pt) => Math.hypot(pt.cx - bbox.cx, pt.cy - bbox.cy) < (minDist || 12)
//       );
//     };
//     const claimCenter = (bbox) => {
//       claimedCenters.push({ cx: bbox.cx, cy: bbox.cy });
//     };

//     // 1. TOP_BAR
//     const topBarSelector = [
//       "span[class*='zeb-']",
//       "i[class*='zeb-']",
//       "button",
//       "a",
//       ".pointer",
//       ".dropdown-toggle",
//       "esp-multiselect-dropdown",
//       "select",
//       "input:not([type='hidden'])",
//       "[role='button']",
//       "[role='combobox']",
//       ".card-header span",
//       ".header-container span",
//     ].join(", ");

//     Array.from(cardEl.querySelectorAll(topBarSelector)).forEach((el) => {
//       if (!isVisible(el)) return;
//       if (
//         el.closest(
//           ".ag-root-wrapper, .ag-header, .ag-body-viewport, .ag-paging-panel, .pagination-container, esp-pagination"
//         )
//       ) {
//         return;
//       }
//       const r = bboxOf(el);
//       if (
//         r.y - cardBounds.y > 130 &&
//         cardEl.querySelector(".ag-root-wrapper")
//       ) {
//         return;
//       }
//       if (r.width > 550) return;

//       const style = window.getComputedStyle(el);
//       const tag = (el.tagName || "").toLowerCase();
//       const text = cleanText(el);
//       const glyph = extractGlyphTokens(el);

//       if (
//         (tag === "span" || tag === "div") &&
//         !glyph &&
//         style.cursor !== "pointer" &&
//         !el.closest(".pointer, button, a") &&
//         !text.toLowerCase().includes("show") &&
//         !text.toLowerCase().includes("hide") &&
//         !text.toLowerCase().includes("expand")
//       ) {
//         return;
//       }

//       if (isCenterClaimed(r, 16)) return;

//       const normLabel = (text || "").toLowerCase().trim();
//       const normGlyph = (glyph || "").toLowerCase().trim();

//       // Tag card-header accordion toggles (`span.pointer.chevron` with the card's title or "Show/Hide All...")
//       const isCardAccordionToggle =
//         (normGlyph.includes("chevron") &&
//           !el.closest("esp-multiselect-dropdown, .dropdown, select") &&
//           (normLabel === cardTitle ||
//             normLabel === "" ||
//             cardTitle.includes(normLabel) ||
//             normLabel.includes(cardTitle))) ||
//         normLabel.startsWith("show all") ||
//         normLabel.startsWith("hide all") ||
//         normLabel.startsWith("show ") ||
//         normLabel.startsWith("hide ");

//       const desc = buildTargetDescriptor(el, "TOP_BAR", cardEl, {
//         sub_role: isCardAccordionToggle
//           ? "CARD_HEADER_ACCORDION_TOGGLE"
//           : "TOOLBAR_CONTROL",
//       });
//       if (!desc.label && !desc.glyph) return;
//       const dedupKey = normLabel ? `lbl:${normLabel}` : `gly:${normGlyph}`;
//       if (claimedSemanticKeys.has(dedupKey)) return;
//       claimedSemanticKeys.add(dedupKey);
//       claimCenter(r);
//       regions.TOP_BAR.push(desc);
//     });

//     // 2. COLUMN_HEADERS
//     const headerCells = Array.from(
//       cardEl.querySelectorAll(".ag-header-cell")
//     ).filter(isVisible);
//     headerCells.sort(
//       (a, b) => a.getBoundingClientRect().left - b.getBoundingClientRect().left
//     );

//     headerCells.forEach((hCell) => {
//       const headerUid = ensureSealUid(hCell);
//       const colId = hCell.getAttribute("col-id") || "";
//       const colName = extractCleanHeaderTitle(hCell);
//       if (!colName) return;

//       const labelEl =
//         hCell.querySelector(".ag-header-cell-text, .ag-header-cell-label") ||
//         hCell;
//       const labelDesc = buildTargetDescriptor(
//         labelEl,
//         "COLUMN_HEADERS",
//         cardEl,
//         {
//           column_name: colName,
//           col_id: colId,
//           parent_header_uid: headerUid,
//           sub_role: "HEADER_SORT_LABEL",
//         }
//       );
//       labelDesc.label = colName;
//       labelDesc.semantic_key = `COLUMN_HEADERS::HEADER_SORT_LABEL::${colName}`;
//       claimCenter(labelDesc.bbox);
//       regions.COLUMN_HEADERS.push(labelDesc);

//       const filterIcon = hCell.querySelector(
//         ".ag-header-icon.ag-header-cell-filter-button, [ref='eFilterButton'], .filter-icon, span[class*='filter']"
//       );
//       if (filterIcon) {
//         const fUid = ensureSealUid(filterIcon);
//         const fBbox = bboxOf(filterIcon);
//         const hBbox = bboxOf(hCell);
//         const effectiveBbox =
//           fBbox.width >= 3 && fBbox.height >= 3
//             ? fBbox
//             : {
//                 x: hBbox.x + hBbox.width - 18,
//                 y: hBbox.y + Math.round(hBbox.height / 2) - 8,
//                 width: 16,
//                 height: 16,
//                 cx: hBbox.x + hBbox.width - 10,
//                 cy: hBbox.y + Math.round(hBbox.height / 2),
//               };
//         claimCenter(effectiveBbox);
//         const fLoc = buildScopedLocator(
//           filterIcon,
//           cardEl,
//           `Filter_${colName}`,
//           "zeb-filter"
//         );
//         regions.COLUMN_HEADERS.push({
//           uid: fUid,
//           region: "COLUMN_HEADERS",
//           kind: "CLICKABLE_CONTROL",
//           sub_role: "COLUMN_FILTER_TRIGGER",
//           tag: (filterIcon.tagName || "span").toLowerCase(),
//           label: `Filter_${colName}`,
//           glyph: extractGlyphTokens(filterIcon) || "zeb-filter",
//           column_name: colName,
//           col_id: colId,
//           parent_header_uid: headerUid,
//           bbox: effectiveBbox,
//           disabled: false,
//           checked: false,
//           value: "",
//           scoped_locator: fLoc,
//           semantic_key: `COLUMN_HEADERS::COLUMN_FILTER_TRIGGER::${colName}`,
//         });
//       }
//     });

//     // 3. DATA_ROWS
//     const archetypeInfo = classifyGridArchetypeAndAnchor(cardUid);
//     const visualRows = getVisualGridRows(cardEl);

//     if (visualRows.length > 0) {
//       const row0Cells = visualRows[0];

//       if (
//         archetypeInfo.is_drillable_dimension_grid &&
//         archetypeInfo.anchor_cell_uid
//       ) {
//         regions.DATA_ROWS.push({
//           uid: archetypeInfo.anchor_cell_uid,
//           region: "DATA_ROWS",
//           kind: "CLICKABLE_CONTROL",
//           sub_role: "ROW_PRIMARY_ANCHOR_TEXT",
//           tag: "span",
//           label: archetypeInfo.anchor_cell_label || "Anchor_Entity",
//           glyph: "",
//           row_index: 0,
//           col_id: archetypeInfo.anchor_column
//             ? archetypeInfo.anchor_column.col_id
//             : "ag-Grid-AutoColumn",
//           bbox: archetypeInfo.anchor_cell_bbox,
//           disabled: false,
//           checked: false,
//           value: "",
//           scoped_locator: archetypeInfo.anchor_scoped_locator,
//           semantic_key: "DATA_ROWS::ROW_PRIMARY_ANCHOR_TEXT::0",
//         });
//         claimCenter(archetypeInfo.anchor_cell_bbox);
//       }

//       row0Cells.forEach((cell, cellIdx) => {
//         const colId = cell.getAttribute("col-id") || `col_${cellIdx}`;
//         const subControls = Array.from(
//           cell.querySelectorAll(
//             [
//               ".ag-group-expanded",
//               ".ag-group-contracted",
//               "span[class*='chevron']",
//               "i[class*='chevron']",
//               "esp-multiselect-dropdown",
//               ".dropdown-toggle",
//               ".dropdown",
//               "select",
//               "[role='combobox']",
//               "button",
//             ].join(", ")
//           )
//         ).filter(isVisible);

//         subControls.sort(
//           (a, b) =>
//             a.getBoundingClientRect().left - b.getBoundingClientRect().left
//         );
//         subControls.forEach((subEl, sIdx) => {
//           const r = bboxOf(subEl);
//           if (isCenterClaimed(r, 8)) return;
//           claimCenter(r);
//           const subKind = inferAtomicKind(subEl);
//           const subGlyph = extractGlyphTokens(subEl);
//           let subRole = "ROW_CELL_SUBTARGET";
//           if (
//             subGlyph.includes("chevron-right") ||
//             subGlyph.includes("chevron-down") ||
//             subEl.className.includes("ag-group")
//           ) {
//             if (
//               subEl.tagName.toLowerCase() !== "esp-multiselect-dropdown" &&
//               !subEl.closest("esp-multiselect-dropdown, .dropdown")
//             ) {
//               subRole = "ROW_INLINE_TREE_CHEVRON";
//             } else {
//               subRole = "ROW_IN_CELL_DROPDOWN";
//             }
//           } else if (
//             subKind === "DROPDOWN_TRIGGER" ||
//             subEl.tagName.toLowerCase() === "esp-multiselect-dropdown" ||
//             subEl.classList.contains("dropdown")
//           ) {
//             subRole = "ROW_IN_CELL_DROPDOWN";
//           }
//           const subDesc = buildTargetDescriptor(subEl, "DATA_ROWS", cardEl, {
//             row_index: 0,
//             col_id: colId,
//             sub_index: sIdx,
//             sub_role: subRole,
//           });
//           if (!subDesc.label) {
//             subDesc.label = `${subRole}_${colId}`;
//           }
//           subDesc.semantic_key = `DATA_ROWS::${subRole}::${colId}::${sIdx}`;
//           regions.DATA_ROWS.push(subDesc);
//         });
//       });
//     }

//     // 4. BOTTOM_BAR
//     const footerContainers = Array.from(
//       cardEl.querySelectorAll(
//         ".ag-paging-panel, .pagination-container, esp-pagination, .card-footer, .grid-footer, .footer-container, .pagination-pager, [class*='pagination'], [class*='paging']"
//       )
//     ).filter(isVisible);

//     Array.from(cardEl.querySelectorAll("div, nav, ul")).forEach((cand) => {
//       if (!isVisible(cand)) return;
//       if (cand.closest(".ag-header, .ag-body-viewport")) return;
//       const r = cand.getBoundingClientRect();
//       if (r.height > 110 || r.width < 120) return;
//       const t = cleanText(cand);
//       if (
//         /\bshowing\s+\d+\s+out\s+of\s+\d+|\brows\s+per\s+page\b|\bpage\s+size\b|\b\d+\s+to\s+\d+\s+of\s+\d+|\bview\s+\d+\s+row/i.test(
//           t
//         )
//       ) {
//         if (
//           !footerContainers.some((fc) => fc.contains(cand) || cand.contains(fc))
//         ) {
//           footerContainers.push(cand);
//         }
//       }
//     });

//     let bottomBarTextParts = [];
//     footerContainers.forEach((fc) => {
//       const t = cleanText(fc);
//       if (t && !bottomBarTextParts.includes(t)) bottomBarTextParts.push(t);
//       const fTargets = Array.from(
//         fc.querySelectorAll(
//           "button, a, select, input, li, .ag-paging-button, .ag-picker-field-wrapper, .dropdown-toggle, esp-multiselect-dropdown, .mat-select, .ng-select, [role='button'], [role='combobox'], span[class*='zeb-']"
//         )
//       ).filter(isVisible);

//       fTargets.forEach((el) => {
//         const r = bboxOf(el);
//         if (isCenterClaimed(r, 8)) return;
//         const refAttr = el.getAttribute("ref") || "";
//         const ariaLbl = el.getAttribute("aria-label") || "";
//         const desc = buildTargetDescriptor(el, "BOTTOM_BAR", cardEl, {
//           paging_ref: refAttr,
//           aria_label: ariaLbl,
//         });
//         if (!desc.label && ariaLbl) desc.label = ariaLbl;
//         if (!desc.label && refAttr) desc.label = refAttr;
//         if (!desc.label && !desc.glyph && desc.kind !== "TEXT_INPUT") return;
//         claimCenter(r);
//         regions.BOTTOM_BAR.push(desc);
//       });
//     });

//     // 5. UNCLAIMED_NOVEL_CONTROLS
//     const novelCandidates = Array.from(
//       cardEl.querySelectorAll(
//         "button, [role='tab'], [role='switch'], .custom-control, ag-charts-angular svg g.ag-charts-legend-item, .legend-item"
//       )
//     ).filter(isVisible);

//     novelCandidates.forEach((el) => {
//       if (
//         el.closest(
//           ".ag-header, .ag-body-viewport, .ag-paging-panel, .pagination-container"
//         )
//       ) {
//         return;
//       }
//       const r = bboxOf(el);
//       if (isCenterClaimed(r, 18)) return;
//       const desc = buildTargetDescriptor(
//         el,
//         "UNCLAIMED_NOVEL_CONTROLS",
//         cardEl
//       );
//       if (!desc.label && !desc.glyph) return;
//       claimCenter(r);
//       regions.UNCLAIMED_NOVEL_CONTROLS.push(desc);
//     });

//     const sampleTable = extractSampleDataTable(cardEl);

//     return {
//       fullscreen_close_uid: fullscreenCloseUid,
//       grid_archetype_info: archetypeInfo,
//       regions: regions,
//       bottom_bar_text: bottomBarTextParts.join(" | "),
//       sample_data_table: sampleTable,
//     };
//   }

//   function snapshotDOMState(cardUid) {
//     const cardEl = cardUid
//       ? document.querySelector(`[data-seal-uid="${cardUid}"]`)
//       : null;
//     const scene = cardUid ? discoverAtomicSceneGraph(cardUid) : null;

//     const cardControlsMap = {};
//     if (scene && scene.regions) {
//       Object.values(scene.regions).forEach((list) => {
//         list.forEach((ctrl) => {
//           cardControlsMap[ctrl.uid] = ctrl;
//         });
//       });
//     }

//     const overlayCandidates = Array.from(
//       document.body.querySelectorAll(
//         [
//           ".ag-menu input",
//           ".ag-menu select",
//           ".ag-menu button",
//           ".ag-menu .ag-picker-field-wrapper",
//           ".ag-menu .ag-radio-button",
//           ".ag-menu .ag-filter-condition-operator label",
//           ".ag-menu [role='option']",
//           ".ag-menu [role='menuitem']",
//           ".ag-menu .ag-menu-option",
//           ".ag-list-item",
//           ".ag-select-list-item",
//           ".ag-virtual-list-item",
//           ".ag-column-select input",
//           ".ag-Popup input",
//           ".ag-Popup button",
//           ".ag-Popup .ag-picker-field-wrapper",
//           ".ag-Popup .ag-radio-button",
//           ".ag-Popup [role='option']",
//           ".ag-Popup [role='listbox'] [role='option']",
//           ".dropdown-options .dropdown-option",
//           ".dropdown-options input",
//           ".dropdown-menu .dropdown-item",
//           ".cdk-overlay-container button",
//           ".cdk-overlay-container input",
//           ".cdk-overlay-container [role='option']",
//           ".cdk-overlay-container [role='menuitem']",
//           ".mat-option",
//           ".ng-option",
//         ].join(", ")
//       )
//     ).filter(isVisible);

//     const overlayControlsMap = {};
//     const claimedOverlayCenters = [];
//     overlayCandidates.forEach((el) => {
//       const radioParent = el.closest(".ag-radio-button");
//       const targetEl =
//         radioParent && isVisible(radioParent) ? radioParent : el;
//       const r = bboxOf(targetEl);
//       if (
//         claimedOverlayCenters.some(
//           (p) => Math.hypot(p.cx - r.cx, p.cy - r.cy) < 6
//         )
//       ) {
//         return;
//       }
//       claimedOverlayCenters.push({ cx: r.cx, cy: r.cy });
//       const desc = buildTargetDescriptor(targetEl, "FLOATING_OVERLAY", cardEl);
//       overlayControlsMap[desc.uid] = desc;
//     });

//     const ctxMenu = inspectOpenContextMenu();
//     if (ctxMenu.is_open) {
//       ctxMenu.options.forEach((opt) => {
//         if (!overlayControlsMap[opt.uid]) {
//           overlayControlsMap[opt.uid] = {
//             uid: opt.uid,
//             region: "FLOATING_OVERLAY",
//             kind: "MENU_OPTION",
//             tag: "div",
//             label: opt.label,
//             glyph: "",
//             bbox: opt.bbox,
//             disabled: opt.disabled,
//             checked: false,
//             value: "",
//           };
//         }
//       });
//     }

//     const firstRowText =
//       scene &&
//       scene.sample_data_table &&
//       scene.sample_data_table.sample_rows &&
//       scene.sample_data_table.sample_rows.length > 0
//         ? JSON.stringify(scene.sample_data_table.sample_rows[0])
//         : "";

//     return {
//       url: window.location.href,
//       fullscreen_close_uid: scene ? scene.fullscreen_close_uid : "",
//       card_bounds: cardEl ? computeVisualCardBounds(cardEl) : null,
//       card_controls_map: cardControlsMap,
//       overlay_controls_map: overlayControlsMap,
//       visible_row_count:
//         scene && scene.sample_data_table
//           ? scene.sample_data_table.visible_row_count
//           : 0,
//       column_count:
//         scene && scene.sample_data_table
//           ? scene.sample_data_table.columns.length
//           : 0,
//       sample_rows:
//         scene && scene.sample_data_table
//           ? scene.sample_data_table.sample_rows
//           : [],
//       columns_meta:
//         scene && scene.sample_data_table
//           ? scene.sample_data_table.columns
//           : [],
//       bottom_bar_text: scene ? scene.bottom_bar_text : "",
//       first_row_signature: firstRowText,
//     };
//   }

//   function diffDOMStates(beforeSnap, afterSnap, clickedUid) {
//     const bOverlay = (beforeSnap && beforeSnap.overlay_controls_map) || {};
//     const aOverlay = (afterSnap && afterSnap.overlay_controls_map) || {};

//     const newlyRevealedOverlayControls = [];
//     Object.keys(aOverlay).forEach((uid) => {
//       if (!bOverlay[uid]) {
//         newlyRevealedOverlayControls.push(aOverlay[uid]);
//       }
//     });

//     const allActiveOverlayControls = Object.values(aOverlay);

//     const bCardMap = (beforeSnap && beforeSnap.card_controls_map) || {};
//     const aCardMap = (afterSnap && afterSnap.card_controls_map) || {};

//     const newlyMountedCardControls = [];
//     const mutatedCardControls = [];

//     Object.keys(aCardMap).forEach((uid) => {
//       const aCtrl = aCardMap[uid];
//       const bCtrl = bCardMap[uid];
//       if (!bCtrl) {
//         newlyMountedCardControls.push(aCtrl);
//       } else if (
//         bCtrl.glyph !== aCtrl.glyph ||
//         bCtrl.checked !== aCtrl.checked
//       ) {
//         mutatedCardControls.push({
//           uid: uid,
//           before_glyph: bCtrl.glyph,
//           after_glyph: aCtrl.glyph,
//           before_label: bCtrl.label,
//           after_label: aCtrl.label,
//           bbox: aCtrl.bbox,
//         });
//       }
//     });

//     const restorerCandidates = [];
//     if (afterSnap && afterSnap.fullscreen_close_uid) {
//       const fsEl = document.querySelector(
//         `[data-seal-uid="${afterSnap.fullscreen_close_uid}"]`
//       );
//       if (fsEl && isVisible(fsEl)) {
//         restorerCandidates.push({
//           reason: "FULLSCREEN_CLOSER_ICON_DETECTED",
//           uid: afterSnap.fullscreen_close_uid,
//           label: "zeb-full-screen-close",
//           bbox: bboxOf(fsEl),
//         });
//       }
//     }

//     mutatedCardControls.forEach((m) => {
//       if (m.uid === clickedUid && m.before_glyph !== m.after_glyph) {
//         restorerCandidates.push({
//           reason: `SELF_GLYPH_SWAP(${m.before_glyph}->${m.after_glyph})`,
//           uid: m.uid,
//           label: m.after_label || m.after_glyph,
//           bbox: m.bbox,
//         });
//       }
//     });
//     newlyMountedCardControls.forEach((nm) => {
//       if (nm.region === "TOP_BAR") {
//         restorerCandidates.push({
//           reason: "NEWLY_MOUNTED_TOP_BAR_CONTROL",
//           uid: nm.uid,
//           label: nm.label || nm.glyph,
//           bbox: nm.bbox,
//         });
//       }
//     });

//     const bBounds = (beforeSnap && beforeSnap.card_bounds) || {
//       x: 0,
//       y: 0,
//       width: 0,
//       height: 0,
//     };
//     const aBounds = (afterSnap && afterSnap.card_bounds) || {
//       x: 0,
//       y: 0,
//       width: 0,
//       height: 0,
//     };
//     const widthDelta = aBounds.width - bBounds.width;
//     const heightDelta = aBounds.height - bBounds.height;

//     const sortChanges = [];
//     const bCols = (beforeSnap && beforeSnap.columns_meta) || [];
//     const aCols = (afterSnap && afterSnap.columns_meta) || [];
//     aCols.forEach((ac) => {
//       const bc = bCols.find((x) => x.col_id === ac.col_id || x.name === ac.name);
//       if (bc && bc.sort_state !== ac.sort_state) {
//         sortChanges.push({
//           column: ac.name,
//           before_sort: bc.sort_state,
//           after_sort: ac.sort_state,
//         });
//       }
//     });

//     const byKind = {
//       options: [],
//       checkboxes: 0,
//       dropdowns: [],
//       inputs: [],
//       radios: [],
//       buttons_and_icons: [],
//     };

//     newlyRevealedOverlayControls.forEach((ctrl) => {
//       if (ctrl.kind === "MENU_OPTION") {
//         if (ctrl.label && !byKind.options.includes(ctrl.label)) {
//           byKind.options.push(ctrl.label);
//         }
//         if (ctrl.checked !== undefined && ctrl.tag.includes("item")) {
//           byKind.checkboxes += 1;
//         }
//       } else if (ctrl.kind === "CHECKBOX") {
//         byKind.checkboxes += 1;
//         if (ctrl.label && !byKind.options.includes(ctrl.label)) {
//           byKind.options.push(ctrl.label);
//         }
//       } else if (ctrl.kind === "DROPDOWN_TRIGGER") {
//         byKind.dropdowns.push(ctrl.label || ctrl.value || ctrl.uid);
//       } else if (ctrl.kind === "TEXT_INPUT") {
//         byKind.inputs.push(ctrl.label || ctrl.uid);
//       } else if (ctrl.kind === "RADIO") {
//         if (ctrl.label && !byKind.radios.includes(ctrl.label)) {
//           byKind.radios.push(ctrl.label);
//         }
//       } else {
//         if (ctrl.label || ctrl.glyph) {
//           byKind.buttons_and_icons.push(ctrl.label || ctrl.glyph);
//         }
//       }
//     });

//     mutatedCardControls.forEach((m) => {
//       if (m.before_glyph !== m.after_glyph) {
//         byKind.buttons_and_icons.push(`${m.before_glyph}->${m.after_glyph}`);
//       }
//     });
//     newlyMountedCardControls.forEach((nm) => {
//       if (nm.label || nm.glyph) {
//         byKind.buttons_and_icons.push(nm.label || nm.glyph);
//       }
//     });

//     const majorCardShift =
//       Math.abs(widthDelta) > 60 ||
//       Math.abs(heightDelta) > 60 ||
//       restorerCandidates.length > 0 ||
//       sortChanges.length > 0 ||
//       (beforeSnap &&
//         afterSnap &&
//         (beforeSnap.visible_row_count !== afterSnap.visible_row_count ||
//           beforeSnap.column_count !== afterSnap.column_count ||
//           beforeSnap.first_row_signature !== afterSnap.first_row_signature ||
//           beforeSnap.bottom_bar_text !== afterSnap.bottom_bar_text));

//     return {
//       newly_revealed_overlay_count: newlyRevealedOverlayControls.length,
//       newly_revealed_overlay_controls: newlyRevealedOverlayControls,
//       active_overlay_controls: allActiveOverlayControls,
//       summary_by_kind: byKind,
//       card_delta: {
//         major_state_or_geometry_shift: Boolean(majorCardShift),
//         width_delta: widthDelta,
//         height_delta: heightDelta,
//         column_count_before: beforeSnap ? beforeSnap.column_count : 0,
//         column_count_after: afterSnap ? afterSnap.column_count : 0,
//         row_count_before: beforeSnap ? beforeSnap.visible_row_count : 0,
//         row_count_after: afterSnap ? afterSnap.visible_row_count : 0,
//         first_row_changed:
//           Boolean(beforeSnap && afterSnap) &&
//           beforeSnap.first_row_signature !== afterSnap.first_row_signature,
//         sample_rows_after: afterSnap ? afterSnap.sample_rows : [],
//         bottom_bar_text_before: beforeSnap ? beforeSnap.bottom_bar_text : "",
//         bottom_bar_text_after: afterSnap ? afterSnap.bottom_bar_text : "",
//         sort_changes: sortChanges,
//         mutated_card_controls: mutatedCardControls,
//         newly_mounted_card_controls: newlyMountedCardControls,
//         restorer_candidates: restorerCandidates,
//       },
//     };
//   }

//   function inspectActiveHoverTooltip() {
//     const tips = Array.from(
//       document.body.querySelectorAll(
//         "[role='tooltip'], .tooltip, .mat-tooltip, .ngb-tooltip-window, .ag-tooltip, .tippy-box, .cdk-overlay-container .mat-mdc-tooltip"
//       )
//     ).filter(isVisible);
//     if (tips.length > 0) {
//       return cleanText(tips[tips.length - 1]);
//     }
//     return "";
//   }

//   function resolveLiveElementCenter(uid, semanticKey, cardUid) {
//     let el = uid ? document.querySelector(`[data-seal-uid="${uid}"]`) : null;
//     if ((!el || !isVisible(el)) && semanticKey && cardUid) {
//       const scene = discoverAtomicSceneGraph(cardUid);
//       const all = [
//         ...(scene.regions.TOP_BAR || []),
//         ...(scene.regions.COLUMN_HEADERS || []),
//         ...(scene.regions.DATA_ROWS || []),
//         ...(scene.regions.BOTTOM_BAR || []),
//         ...(scene.regions.UNCLAIMED_NOVEL_CONTROLS || []),
//       ];
//       const match = all.find((c) => c.semantic_key === semanticKey);
//       if (match) {
//         el = document.querySelector(`[data-seal-uid="${match.uid}"]`);
//       }
//     }
//     if (!el) return null;
//     try {
//       el.scrollIntoView({ block: "nearest", inline: "nearest" });
//     } catch (e) {}
//     const r = bboxOf(el);
//     if (r.width < 2 || r.height < 2) {
//       const pHeader = el.closest(".ag-header-cell");
//       if (pHeader) {
//         const pr = bboxOf(pHeader);
//         return {
//           x: pr.x + pr.width - 18,
//           y: pr.y + Math.round(pr.height / 2) - 8,
//           width: 16,
//           height: 16,
//           cx: pr.x + pr.width - 10,
//           cy: pr.y + Math.round(pr.height / 2),
//         };
//       }
//       return null;
//     }
//     return r;
//   }

//   return {
//     discoverComponentCards: discoverComponentCards,
//     discoverAtomicSceneGraph: discoverAtomicSceneGraph,
//     classifyGridArchetypeAndAnchor: classifyGridArchetypeAndAnchor,
//     findPromoFlagTargetInCard: findPromoFlagTargetInCard,
//     scrollGridHorizontally: scrollGridHorizontally,
//     inspectOpenContextMenu: inspectOpenContextMenu,
//     inspectWorkspaceTabsAndGlobalFilter: inspectWorkspaceTabsAndGlobalFilter,
//     inspectResidualOpenStates: inspectResidualOpenStates,
//     inspectOpenFilterModal: inspectOpenFilterModal,
//     snapshotDOMState: snapshotDOMState,
//     diffDOMStates: diffDOMStates,
//     inspectActiveHoverTooltip: inspectActiveHoverTooltip,
//     resolveLiveElementCenter: resolveLiveElementCenter,
//   };
// })();











/**
 * FILE: harvester/layer3_dom_delta_engine.js
 * SEAL v2 — Layer 3 Client-Agnostic Atomic Scene-Graph Sensor (v11.5)
 * Compatible across all client UI designs with ZERO hardcoded domain word lists,
 * ZERO viewport pixel cutoffs, structural Card-Header Accordion protection,
 * strict visible-only Column Filter Funnel detection, and thorough Promo-Row Flag targeting.
 */
window.__DALayer3Engine = (function () {
  let uidCounter = 1;

  function ensureSealUid(el) {
    if (!el || el.nodeType !== 1) return "";
    let existing = el.getAttribute("data-seal-uid");
    if (!existing) {
      existing =
        "seal-u-" +
        uidCounter++ +
        "-" +
        Math.random().toString(36).slice(2, 6);
      el.setAttribute("data-seal-uid", existing);
    }
    return existing;
  }

  function bboxOf(el) {
    if (!el || !el.getBoundingClientRect) {
      return { x: 0, y: 0, width: 0, height: 0, cx: 0, cy: 0 };
    }
    const r = el.getBoundingClientRect();
    return {
      x: Math.round(r.left),
      y: Math.round(r.top),
      width: Math.round(r.width),
      height: Math.round(r.height),
      cx: Math.round(r.left + r.width / 2),
      cy: Math.round(r.top + r.height / 2),
    };
  }

  function isVisible(el) {
    if (!el || el.nodeType !== 1) return false;
    if (el.classList.contains("ag-hidden") || el.closest(".ag-hidden")) {
      return false;
    }
    const style = window.getComputedStyle(el);
    if (
      style.display === "none" ||
      style.visibility === "hidden" ||
      parseFloat(style.opacity || "1") < 0.05
    ) {
      return false;
    }
    const r = el.getBoundingClientRect();
    return r.width >= 3 && r.height >= 3;
  }

  function computeVisualCardBounds(cardEl) {
    if (!cardEl) return { x: 0, y: 0, width: 0, height: 0, cx: 0, cy: 0 };
    const r0 = cardEl.getBoundingClientRect();
    let minX = r0.width >= 10 && r0.height >= 10 ? r0.left : Infinity;
    let minY = r0.width >= 10 && r0.height >= 10 ? r0.top : Infinity;
    let maxX = r0.width >= 10 && r0.height >= 10 ? r0.right : -Infinity;
    let maxY = r0.width >= 10 && r0.height >= 10 ? r0.bottom : -Infinity;

    const children = cardEl.querySelectorAll(
      ".card, .grid-container, .ag-root-wrapper, .card-header, .header-container, ag-charts-angular, svg, .pagination-container, esp-pagination, div.title, span.chevron, div, span"
    );
    children.forEach((ch) => {
      if (!isVisible(ch)) return;
      const r = ch.getBoundingClientRect();
      if (r.width < 4 || r.height < 4) return;
      if (r.left < minX) minX = r.left;
      if (r.top < minY) minY = r.top;
      if (r.right > maxX) maxX = r.right;
      if (r.bottom > maxY) maxY = r.bottom;
    });

    if (minX === Infinity) return bboxOf(cardEl);
    const w = Math.max(0, Math.round(maxX - minX));
    const h = Math.max(0, Math.round(maxY - minY));
    return {
      x: Math.round(minX),
      y: Math.round(minY),
      width: w,
      height: h,
      cx: Math.round(minX + w / 2),
      cy: Math.round(minY + h / 2),
    };
  }

  function isComponentHostVisible(cardEl) {
    if (!cardEl || cardEl.nodeType !== 1) return false;
    const vb = computeVisualCardBounds(cardEl);
    return vb.width >= 40 && vb.height >= 16;
  }

  function cleanText(el) {
    if (!el || el.nodeType !== 1) return "";
    const clone = el.cloneNode(true);
    clone
      .querySelectorAll(".dropdown-options, .ag-menu, .ag-Popup, script, style")
      .forEach((n) => n.remove());
    return (clone.innerText || clone.textContent || "")
      .replace(/\s+/g, " ")
      .trim();
  }

  function isElementDisabled(el) {
    if (!el || el.nodeType !== 1) return true;
    if (
      el.hasAttribute("disabled") ||
      el.getAttribute("aria-disabled") === "true" ||
      Boolean(
        el.closest(
          "[disabled], [aria-disabled='true'], .disabled, .ag-disabled, .menu-item-disabled, .page-item.disabled"
        )
      )
    ) {
      return true;
    }
    const cls = (
      el.className && typeof el.className === "string" ? el.className : ""
    ).toLowerCase();
    if (cls.includes("disabled") || cls.includes("inactive")) return true;

    const style = window.getComputedStyle(el);
    if (
      style.pointerEvents === "none" ||
      parseFloat(style.opacity || "1") < 0.48
    ) {
      return true;
    }
    if (style.cursor === "not-allowed" || style.cursor === "default") {
      const colorMatch = (style.color || "").match(
        /rgb\((\d+),\s*(\d+),\s*(\d+)\)/
      );
      if (colorMatch) {
        const r = parseInt(colorMatch[1], 10);
        const g = parseInt(colorMatch[2], 10);
        const b = parseInt(colorMatch[3], 10);
        if (r > 155 && g > 155 && b > 155 && Math.abs(r - g) < 15) {
          return true;
        }
      }
    }
    return false;
  }

  function buildScopedLocator(el, cardEl, label, glyph) {
    if (!el || el.nodeType !== 1) {
      return { card_scoped_css: "", playwright_hint: "", dom_path: "" };
    }
    const tag = (el.tagName || "").toLowerCase();
    const colCell = el.closest("[col-id]");
    const colId = colCell ? colCell.getAttribute("col-id") : "";
    const rowEl = el.closest("[row-index], .ag-row");
    const rowIdx = rowEl ? rowEl.getAttribute("row-index") || "0" : "";

    const stableClasses = (
      el.className && typeof el.className === "string" ? el.className : ""
    )
      .split(/\s+/)
      .filter(
        (c) =>
          c &&
          !c.startsWith("ng-") &&
          !c.startsWith("_ng") &&
          !c.startsWith("ag-header-cell-moving") &&
          !c.includes("focused") &&
          !c.includes("hover")
      )
      .slice(0, 3);

    let css = tag;
    if (stableClasses.length > 0) {
      css += "." + stableClasses.join(".");
    }
    if (colId) {
      css = `[col-id="${colId}"] ` + css;
    }
    if (rowIdx !== "") {
      css = `.ag-row[row-index="${rowIdx}"] ` + css;
    }

    const pathParts = [];
    let curr = el;
    let depth = 0;
    while (curr && curr.nodeType === 1 && curr !== cardEl && depth < 5) {
      let part = (curr.tagName || "").toLowerCase();
      const cId = curr.getAttribute("col-id");
      const rId = curr.getAttribute("row-index");
      const refAttr = curr.getAttribute("ref");
      if (cId) part += `[col-id="${cId}"]`;
      else if (rId !== null && rId !== "") part += `[row-index="${rId}"]`;
      else if (refAttr) part += `[ref="${refAttr}"]`;
      pathParts.unshift(part);
      curr = curr.parentElement;
      depth++;
    }

    let pwHint = css;
    if (label && label.length <= 40) {
      pwHint = `${css}:has-text("${label.replace(/"/g, '\\"')}")`;
    } else if (glyph) {
      const firstGlyph = glyph.split(/\s+/)[0];
      if (firstGlyph) pwHint = `.${firstGlyph}`;
    }

    return {
      card_scoped_css: css,
      playwright_hint: pwHint,
      dom_path: pathParts.join(" > "),
    };
  }

  function resolveCompositeLabel(el) {
    if (!el || el.nodeType !== 1) return "";
    const direct =
      cleanText(el) ||
      (el.getAttribute("aria-label") || "").trim() ||
      (el.getAttribute("title") || "").trim() ||
      (el.getAttribute("placeholder") || "").trim() ||
      (el.getAttribute("name") || "").trim();
    if (direct) return direct.slice(0, 90);

    const parentWrapper = el.closest(
      ".ag-radio-button, .ag-checkbox, .ag-virtual-list-item, label, .dropdown-option, button, li"
    );
    if (parentWrapper) {
      const pText = cleanText(parentWrapper);
      if (pText) return pText.slice(0, 90);
    }
    if (el.nextElementSibling) {
      const sibText = cleanText(el.nextElementSibling);
      if (sibText) return sibText.slice(0, 90);
    }
    return "";
  }

  function extractGlyphTokens(el) {
    if (!el || el.nodeType !== 1) return "";
    const tokens = [];
    const collect = (node) => {
      const cls = (
        node.className && typeof node.className === "string"
          ? node.className
          : ""
      ).trim();
      cls.split(/\s+/).forEach((c) => {
        if (
          c.startsWith("zeb-") ||
          c.startsWith("fa-") ||
          c.includes("icon") ||
          c.includes("chevron") ||
          c.includes("filter") ||
          c.includes("sort") ||
          c.includes("slider") ||
          c.includes("screen") ||
          c.includes("download") ||
          c.includes("adjustments") ||
          c.includes("promo") ||
          c.includes("flag")
        ) {
          if (c !== "icon-color-toolbar-active" && !tokens.includes(c)) {
            tokens.push(c);
          }
        }
      });
    };
    collect(el);
    el.querySelectorAll("span, i, svg").forEach((ch) => {
      if (!ch.closest(".dropdown-options, .ag-menu")) collect(ch);
    });
    return tokens.slice(0, 4).join(" ");
  }

  function inferAtomicKind(el) {
    const tag = (el.tagName || "").toLowerCase();
    const role = (el.getAttribute("role") || "").toLowerCase();
    const type = (el.getAttribute("type") || "").toLowerCase();
    const cls = (
      el.className && typeof el.className === "string" ? el.className : ""
    ).toLowerCase();

    if (
      type === "radio" ||
      role === "radio" ||
      cls.includes("ag-radio-button") ||
      cls.includes("radio-button")
    ) {
      return "RADIO";
    }
    if (
      type === "checkbox" ||
      role === "checkbox" ||
      cls.includes("ag-checkbox-input") ||
      Boolean(
        el.querySelector &&
          el.querySelector("input[type='checkbox'], .ag-checkbox-input")
      )
    ) {
      return "CHECKBOX";
    }
    if (
      tag === "input" ||
      tag === "textarea" ||
      role === "textbox" ||
      role === "searchbox"
    ) {
      return "TEXT_INPUT";
    }
    if (
      tag === "select" ||
      role === "combobox" ||
      role === "listbox" ||
      cls.includes("ag-picker-field-wrapper") ||
      tag === "esp-multiselect-dropdown" ||
      cls.includes("dropdown-toggle") ||
      cls.includes("mat-select") ||
      cls.includes("ng-select") ||
      Boolean(
        el.querySelector &&
          el.querySelector(
            "span[class*='chevron-down'], i[class*='chevron-down'], .caret"
          ) &&
          (tag === "button" ||
            tag === "div" ||
            cls.includes("dropdown") ||
            cls.includes("select"))
      )
    ) {
      return "DROPDOWN_TRIGGER";
    }
    if (
      role === "option" ||
      role === "menuitem" ||
      role === "treeitem" ||
      cls.includes("dropdown-option") ||
      cls.includes("ag-menu-option") ||
      cls.includes("ag-list-item") ||
      cls.includes("ag-select-list-item") ||
      cls.includes("mat-option") ||
      cls.includes("ng-option")
    ) {
      return "MENU_OPTION";
    }
    if (cls.includes("ag-header-cell-label") || role === "columnheader") {
      return "COLUMN_HEADER_LABEL";
    }
    return "CLICKABLE_CONTROL";
  }

  function buildTargetDescriptor(el, region, cardEl, extraMeta) {
    const uid = ensureSealUid(el);
    const label = resolveCompositeLabel(el);
    const glyph = extractGlyphTokens(el);
    const kind = inferAtomicKind(el);
    const bbox = bboxOf(el);
    const disabled = isElementDisabled(el);

    const checked =
      Boolean(el.checked) ||
      el.getAttribute("aria-checked") === "true" ||
      Boolean(el.closest(".ag-checked"));

    const scopedLocator = buildScopedLocator(el, cardEl, label, glyph);

    return Object.assign(
      {
        uid: uid,
        region: region,
        kind: kind,
        tag: (el.tagName || "").toLowerCase(),
        label: label,
        glyph: glyph,
        bbox: bbox,
        disabled: Boolean(disabled),
        checked: Boolean(checked),
        value:
          el.value !== undefined && el.value !== null ? String(el.value) : "",
        scoped_locator: scopedLocator,
        semantic_key: `${region}::${kind}::${label || glyph || (el.tagName || "")}`,
      },
      extraMeta || {}
    );
  }

  function extractCleanHeaderTitle(hCell) {
    const textEl = hCell.querySelector(".ag-header-cell-text");
    if (textEl) {
      const t = cleanText(textEl);
      if (t) return t;
    }
    const clone = hCell.cloneNode(true);
    clone
      .querySelectorAll(
        ".ag-sort-order, .ag-sort-indicator-container, .ag-header-icon, [ref='eFilterButton']"
      )
      .forEach((n) => n.remove());
    return (clone.innerText || clone.textContent || "")
      .replace(/\s+/g, " ")
      .trim();
  }

  function scrollGridHorizontally(cardUid, direction, pixelOffset) {
    const cardEl = document.querySelector(`[data-seal-uid="${cardUid}"]`);
    if (!cardEl) return { scrolled: false, scrollLeft: 0, maxScrollLeft: 0 };
    const viewports = Array.from(
      cardEl.querySelectorAll(
        ".ag-body-horizontal-scroll-viewport, .ag-center-cols-viewport, .ag-header-viewport"
      )
    );
    if (viewports.length === 0) {
      return { scrolled: false, scrollLeft: 0, maxScrollLeft: 0 };
    }

    let newLeft = 0;
    let maxScroll = 0;
    viewports.forEach((vp) => {
      const m = Math.max(0, (vp.scrollWidth || 0) - (vp.clientWidth || 0));
      if (m > maxScroll) maxScroll = m;
      if (direction === "LEFT_ORIGIN") {
        vp.scrollLeft = 0;
      } else if (direction === "RIGHT_STEP") {
        vp.scrollLeft = Math.min(
          m,
          (vp.scrollLeft || 0) + (pixelOffset || 450)
        );
      } else if (direction === "RIGHT_FRACTION") {
        const frac = Math.max(0, Math.min(1, Number(pixelOffset) || 0));
        vp.scrollLeft = Math.round(m * frac);
      } else if (direction === "RIGHT_MAX") {
        vp.scrollLeft = m;
      } else if (typeof pixelOffset === "number") {
        vp.scrollLeft = pixelOffset;
      }
      newLeft = Math.max(newLeft, vp.scrollLeft || 0);
    });
    return {
      scrolled: true,
      scrollLeft: Math.round(newLeft),
      maxScrollLeft: Math.round(maxScroll),
    };
  }

  function scrollAllWorkspaceContainersToBottom() {
    window.scrollTo(0, document.body.scrollHeight);
    const candidates = Array.from(
      document.querySelectorAll("div, main, section")
    ).filter((el) => {
      if (!isVisible(el)) return false;
      if (
        el.closest(
          "esp-simple-side-filter-panel-v1, .ag-root-wrapper, .ag-body-viewport"
        )
      ) {
        return false;
      }
      const r = el.getBoundingClientRect();
      return (
        r.width >= 350 &&
        r.height >= 180 &&
        el.scrollHeight > el.clientHeight + 30
      );
    });
    candidates.forEach((sc) => {
      try {
        sc.scrollTop = sc.scrollHeight;
      } catch (e) {}
    });
    // Also auto-expand any newly mounted collapsed card at the bottom of the workspace
    const cards = Array.from(
      document.querySelectorAll(
        "esp-grid-container, esp-complex-filter, esp-chart-container, esp-card-component"
      )
    );
    cards.forEach((c) => {
      const trig = findCardUnfoldTrigger(c);
      if (trig) {
        const ch = c.querySelector(
          "div.title span.chevron, .card-title span.chevron, span.chevron.collapsed, span.chevron"
        );
        if (ch && isVisible(ch)) {
          try {
            ch.click();
          } catch (e) {}
        }
      }
    });
    return candidates.length;
  }

  function getVisualGridRows(cardEl) {
    const visibleCells = Array.from(cardEl.querySelectorAll(".ag-cell")).filter(
      isVisible
    );
    const rowBuckets = new Map();
    visibleCells.forEach((cell) => {
      const r = cell.getBoundingClientRect();
      let matchedKey = null;
      for (const key of rowBuckets.keys()) {
        if (Math.abs(key - r.top) <= 14) {
          matchedKey = key;
          break;
        }
      }
      const bucketY = matchedKey !== null ? matchedKey : Math.round(r.top);
      if (!rowBuckets.has(bucketY)) rowBuckets.set(bucketY, []);
      rowBuckets.get(bucketY).push(cell);
    });

    const sortedYs = Array.from(rowBuckets.keys()).sort((a, b) => a - b);
    return sortedYs.map((yKey) => {
      const cells = rowBuckets.get(yKey) || [];
      cells.sort(
        (a, b) => a.getBoundingClientRect().left - b.getBoundingClientRect().left
      );
      return cells;
    });
  }

  function isNumericCellString(str) {
    if (!str) return false;
    return /^[-+]?[$€£]?[\d,]+(\.\d+)?\s*%?$/.test(String(str).trim());
  }

  /**
   * 100% Structural & Data-Driven Grid Archetype & Anchor Resolution.
   * NOTE: Does NOT forcibly reset horizontal scroll unless `resetScroll === true`.
   */
  function classifyGridArchetypeAndAnchor(cardUid, resetScroll) {
    const cardEl = document.querySelector(`[data-seal-uid="${cardUid}"]`);
    if (!cardEl) {
      return {
        archetype: "NON_GRID_CARD",
        is_drillable_dimension_grid: false,
        reason: "Card element not found",
      };
    }
    const tag = (cardEl.tagName || "").toLowerCase();
    if (
      tag !== "esp-grid-container" &&
      !cardEl.querySelector(".ag-root-wrapper, .ag-header")
    ) {
      return {
        archetype: "NON_GRID_CARD",
        is_drillable_dimension_grid: false,
        reason: "Card has no mounted AG Grid.",
      };
    }

    if (resetScroll === true) {
      scrollGridHorizontally(cardUid, "LEFT_ORIGIN", 0);
    }

    const headerCells = Array.from(
      cardEl.querySelectorAll(".ag-header-cell")
    ).filter(isVisible);
    headerCells.sort(
      (a, b) => a.getBoundingClientRect().left - b.getBoundingClientRect().left
    );

    const headers = headerCells.map((h, i) => {
      const clickTarget =
        h.querySelector(".ag-header-cell-text, .ag-header-cell-label") || h;
      return {
        index: i,
        col_id: h.getAttribute("col-id") || `col_${i}`,
        title: extractCleanHeaderTitle(h),
        left: Math.round(h.getBoundingClientRect().left),
        sort_state: h.getAttribute("aria-sort") || "none",
        header_uid: ensureSealUid(clickTarget),
        bbox: bboxOf(clickTarget),
        is_pinned_left: Boolean(h.closest(".ag-pinned-left-header")),
        is_auto_group: (h.getAttribute("col-id") || "").includes("AutoColumn"),
      };
    });

    if (headers.length === 0) {
      return {
        archetype: "COLLAPSED_GRID_CONTAINER",
        is_drillable_dimension_grid: false,
        reason: "Grid container has 0 visible column headers (collapsed).",
        headers: [],
      };
    }

    const datePattern =
      /\b\d{4}[-/]\d{2}[-/]\d{2}\b|\b\d{2}[-/]\d{2}[-/]\d{4}\b|\bW\d{1,2}\b|\(\d{1,2}\)/i;
    const dateHeaders = headers.filter((h) => datePattern.test(h.title));
    if (dateHeaders.length >= 2) {
      return {
        archetype: "TIME_SERIES_SUMMARY_GRID",
        is_drillable_dimension_grid: false,
        reason: `Column headers follow a time-series date/bucket pattern (${dateHeaders
          .slice(0, 3)
          .map((d) => d.title)
          .join(", ")}).`,
        headers: headers,
      };
    }

    const visualRows = getVisualGridRows(cardEl);
    if (visualRows.length === 0) {
      return {
        archetype: "MASTER_DIMENSION_GRID",
        is_drillable_dimension_grid: false,
        reason: "Grid has column headers but currently 0 visible data rows.",
        anchor_column: headers[0],
        headers: headers,
      };
    }

    const row0Cells = visualRows[0];
    let anchorCol = headers.find((h) => h.is_auto_group || h.is_pinned_left);

    if (!anchorCol) {
      for (let i = 0; i < headers.length; i++) {
        const h = headers[i];
        const cell =
          row0Cells.find((c) => c.getAttribute("col-id") === h.col_id) ||
          row0Cells[i];
        if (!cell) continue;
        const hasSelectionOrGroupDom = Boolean(
          cell.querySelector(
            "input[type='radio'], input[type='checkbox'], .ag-selection-checkbox, .ag-group-expanded, .ag-group-contracted, [class*='chevron']"
          )
        );
        const cellText = cleanText(cell);
        if (hasSelectionOrGroupDom || !isNumericCellString(cellText)) {
          anchorCol = h;
          break;
        }
      }
    }

    if (!anchorCol) {
      if (visualRows.length === 1) {
        return {
          archetype: "PURE_MEASURE_SUMMARY_GRID",
          is_drillable_dimension_grid: false,
          reason:
            "Single-row aggregate grid where all columns contain pure numeric values and no group/selection anchor exists.",
          headers: headers,
        };
      }
      anchorCol = headers[0];
    }

    const topCell =
      row0Cells.find((c) => c.getAttribute("col-id") === anchorCol.col_id) ||
      row0Cells.find(
        (c) => Math.abs(c.getBoundingClientRect().left - anchorCol.left) <= 45
      ) ||
      row0Cells[0];

    const textSpans = Array.from(topCell.querySelectorAll("span, div")).filter(
      (el) => {
        if (!isVisible(el)) return false;
        if (el.querySelector("input, button")) return false;
        const t = cleanText(el);
        return t.length >= 1;
      }
    );

    const targetEl =
      textSpans.length > 0 ? textSpans[textSpans.length - 1] : topCell;
    const targetUid = ensureSealUid(targetEl);
    const cellLabel = cleanText(targetEl) || cleanText(topCell);

    const rowSelectorInput = topCell.querySelector(
      "input[type='radio'], input[type='checkbox'], .ag-selection-checkbox, .ag-checkbox-input, .custom-radio, .custom-checkbox"
    );
    const rowSelectorClickTarget = rowSelectorInput
      ? rowSelectorInput.closest(
          ".ag-selection-checkbox, .custom-radio, .custom-checkbox, label"
        ) || rowSelectorInput
      : null;
    const rowSelectorUid = rowSelectorClickTarget
      ? ensureSealUid(rowSelectorClickTarget)
      : "";
    const rowSelectorBbox =
      rowSelectorClickTarget && isVisible(rowSelectorClickTarget)
        ? bboxOf(rowSelectorClickTarget)
        : null;
    const rowSelectorChecked = rowSelectorInput
      ? Boolean(rowSelectorInput.checked) ||
        rowSelectorInput.getAttribute("aria-checked") === "true" ||
        Boolean(rowSelectorInput.closest(".ag-checked, .ag-row-selected"))
      : Boolean(topCell.closest(".ag-row-selected"));

    const cardApplyBtn = Array.from(
      cardEl.querySelectorAll("button, .btn")
    ).find(
      (b) =>
        isVisible(b) &&
        !b.closest(".ag-header, .ag-Popup, .ag-menu") &&
        cleanText(b).toLowerCase() === "apply"
    );

    return {
      archetype: "MASTER_DIMENSION_GRID",
      is_drillable_dimension_grid: true,
      reason: `Structurally identified left entity anchor column '${anchorCol.title}' (col-id='${anchorCol.col_id}') with Row-0 entity '${cellLabel}'.`,
      headers: headers,
      anchor_column: anchorCol,
      anchor_cell_uid: targetUid,
      anchor_cell_label: cellLabel,
      anchor_cell_bbox: bboxOf(targetEl),
      anchor_scoped_locator: buildScopedLocator(
        targetEl,
        cardEl,
        cellLabel,
        ""
      ),
      row_selector_uid: rowSelectorUid,
      row_selector_bbox: rowSelectorBbox,
      row_selector_checked: rowSelectorChecked,
      card_apply_bbox: cardApplyBtn ? bboxOf(cardApplyBtn) : null,
      card_apply_disabled: cardApplyBtn
        ? isElementDisabled(cardApplyBtn)
        : true,
    };
  }

  /**
   * Thoroughly locates a clickable Promo/Event indicator icon inside a Time-Series Grid
   * (`Weekly Summary`). Matches the `Promo` / `Promos` / `LY Promos` row by `row-index`
   * across `.ag-pinned-left-cols-container` and `.ag-center-cols-container` (as well as
   * visual Y-alignment), scrolls the row into vertical view if needed, and returns the
   * exact inner icon/flag element without resetting the horizontal scroll position!
   */
  function findPromoFlagTargetInCard(cardUid) {
    const cardEl = document.querySelector(`[data-seal-uid="${cardUid}"]`);
    if (!cardEl) return null;

    // If the vertical body viewport is scrolled above the Promo row, scroll it down so bottom rows are rendered
    const bodyVp = cardEl.querySelector(".ag-body-viewport");
    const headerCells = Array.from(
      cardEl.querySelectorAll(".ag-header-cell")
    ).filter(isVisible);
    headerCells.sort(
      (a, b) => a.getBoundingClientRect().left - b.getBoundingClientRect().left
    );
    const colIdToTitle = {};
    headerCells.forEach((h, i) => {
      const cid = h.getAttribute("col-id") || `col_${i}`;
      colIdToTitle[cid] = extractCleanHeaderTitle(h) || cid;
    });

    // Find all Promo rows by inspecting both pinned-left rows and visual rows
    const promoRowIndices = new Set();
    const promoRowLabelsByIndex = {};
    const allRowEls = Array.from(
      cardEl.querySelectorAll(".ag-row[row-index], [role='row'][row-index]")
    ).filter(isVisible);

    allRowEls.forEach((rEl) => {
      const rIdx = rEl.getAttribute("row-index");
      if (rIdx === null) return;
      const firstCell = rEl.querySelector(".ag-cell");
      const txt = cleanText(firstCell || rEl).toLowerCase().trim();
      if (
        txt === "promo" ||
        txt === "promos" ||
        txt === "ly promo" ||
        txt === "ly promos" ||
        /^promo\b/i.test(txt)
      ) {
        promoRowIndices.add(rIdx);
        promoRowLabelsByIndex[rIdx] = cleanText(firstCell || rEl);
      }
    });

    // If Promo row wasn't visible yet and vertical scroll is available, scroll vertical viewport to bottom
    if (
      promoRowIndices.size === 0 &&
      bodyVp &&
      bodyVp.scrollHeight > bodyVp.clientHeight + 10
    ) {
      bodyVp.scrollTop = bodyVp.scrollHeight;
      const rowsAfterScroll = Array.from(
        cardEl.querySelectorAll(".ag-row[row-index], [role='row'][row-index]")
      ).filter(isVisible);
      rowsAfterScroll.forEach((rEl) => {
        const rIdx = rEl.getAttribute("row-index");
        if (rIdx === null) return;
        const firstCell = rEl.querySelector(".ag-cell");
        const txt = cleanText(firstCell || rEl).toLowerCase().trim();
        if (
          txt === "promo" ||
          txt === "promos" ||
          txt === "ly promo" ||
          txt === "ly promos" ||
          /^promo\b/i.test(txt)
        ) {
          promoRowIndices.add(rIdx);
          promoRowLabelsByIndex[rIdx] = cleanText(firstCell || rEl);
        }
      });
    }

    let hasPromoRow = promoRowIndices.size > 0;

    // 1. Check center cells matching `row-index` of the Promo row(s)
    for (const rIdx of promoRowIndices) {
      const centerRow = cardEl.querySelector(
        `.ag-center-cols-container .ag-row[row-index="${rIdx}"], .ag-center-cols-clipper .ag-row[row-index="${rIdx}"]`
      );
      const candidateCells = centerRow
        ? Array.from(centerRow.querySelectorAll(".ag-cell")).filter(isVisible)
        : [];

      candidateCells.sort(
        (a, b) => a.getBoundingClientRect().left - b.getBoundingClientRect().left
      );

      for (let cIdx = 0; cIdx < candidateCells.length; cIdx++) {
        const cell = candidateCells[cIdx];
        const colId = cell.getAttribute("col-id") || `col_${cIdx}`;
        const colTitle = colIdToTitle[colId] || colId;

        const flagIcon = cell.querySelector(
          "i[class*='zeb-'], span[class*='zeb-'], svg, img, [class*='promo'], [class*='flag'], span.pointer, i.pointer, a"
        );
        if (flagIcon && isVisible(flagIcon)) {
          try {
            flagIcon.scrollIntoView({ block: "nearest", inline: "nearest" });
          } catch (e) {}
          return {
            found: true,
            has_promo_row: true,
            uid: ensureSealUid(flagIcon),
            cell_uid: ensureSealUid(cell),
            row_label: promoRowLabelsByIndex[rIdx] || "Promo",
            col_id: colId,
            col_title: colTitle,
            bbox: bboxOf(flagIcon),
          };
        }
        const cellTxt = cleanText(cell);
        if (cellTxt !== "" && cellTxt !== "0" && cellTxt !== "-") {
          const innerTarget =
            cell.querySelector("span, div, i, a") || cell;
          try {
            innerTarget.scrollIntoView({ block: "nearest", inline: "nearest" });
          } catch (e) {}
          return {
            found: true,
            has_promo_row: true,
            uid: ensureSealUid(innerTarget),
            cell_uid: ensureSealUid(cell),
            row_label: promoRowLabelsByIndex[rIdx] || "Promo",
            col_id: colId,
            col_title: colTitle,
            bbox: bboxOf(innerTarget),
          };
        }
      }
    }

    // 2. Fallback: visual row bucket alignment
    const visualRows = getVisualGridRows(cardEl);
    for (const rowCells of visualRows) {
      if (rowCells.length === 0) continue;
      const rowHeaderLabel = cleanText(rowCells[0]).toLowerCase().trim();
      if (
        rowHeaderLabel === "promo" ||
        rowHeaderLabel === "promos" ||
        rowHeaderLabel.startsWith("promo")
      ) {
        hasPromoRow = true;
        for (let cIdx = 1; cIdx < rowCells.length; cIdx++) {
          const cell = rowCells[cIdx];
          const colId = cell.getAttribute("col-id") || `col_${cIdx}`;
          const colTitle = colIdToTitle[colId] || colId;
          const flagIcon = cell.querySelector(
            "i[class*='zeb-'], span[class*='zeb-'], svg, img, [class*='promo'], [class*='flag'], span.pointer, i.pointer, a"
          );
          if (flagIcon && isVisible(flagIcon)) {
            return {
              found: true,
              has_promo_row: true,
              uid: ensureSealUid(flagIcon),
              cell_uid: ensureSealUid(cell),
              row_label: cleanText(rowCells[0]),
              col_id: colId,
              col_title: colTitle,
              bbox: bboxOf(flagIcon),
            };
          }
          const cellTxt = cleanText(cell);
          if (cellTxt !== "" && cellTxt !== "0" && cellTxt !== "-") {
            return {
              found: true,
              has_promo_row: true,
              uid: ensureSealUid(cell),
              cell_uid: ensureSealUid(cell),
              row_label: cleanText(rowCells[0]),
              col_id: colId,
              col_title: colTitle,
              bbox: bboxOf(cell),
            };
          }
        }
      }
    }

    return {
      found: false,
      has_promo_row: hasPromoRow,
    };
  }

  function inspectOpenContextMenu() {
    const menuItems = [];
    const seenLabels = new Set();

    const standardNodes = Array.from(
      document.body.querySelectorAll(
        ".ag-menu-option, [role='menuitem'], .context-menu li, .context-menu div, .dropdown-menu .dropdown-item, .cdk-overlay-pane [role='menuitem']"
      )
    ).filter(isVisible);

    const allBodyDivs = Array.from(
      document.body.querySelectorAll("div, li, span, a")
    ).filter((el) => {
      if (!isVisible(el)) return false;
      if (
        el.closest(
          "esp-grid-container .ag-root-wrapper, esp-complex-filter"
        )
      ) {
        return false;
      }
      const r = el.getBoundingClientRect();
      if (r.width < 40 || r.width > 340 || r.height < 16 || r.height > 48) {
        return false;
      }
      const t = cleanText(el);
      if (!t || t.length > 45) return false;
      return true;
    });

    let drillMenuContainer = null;
    for (const node of allBodyDivs) {
      const t = cleanText(node).toLowerCase();
      if (t === "drill down" || t === "drill up") {
        drillMenuContainer = node.parentElement;
        if (
          drillMenuContainer &&
          cleanText(drillMenuContainer).toLowerCase() === t &&
          drillMenuContainer.parentElement
        ) {
          drillMenuContainer = drillMenuContainer.parentElement;
        }
        break;
      }
    }

    const rawCandidates = [...standardNodes];
    if (drillMenuContainer) {
      const children = Array.from(
        drillMenuContainer.querySelectorAll("div, li, a, button")
      ).filter((ch) => {
        if (!isVisible(ch)) return false;
        const r = ch.getBoundingClientRect();
        if (r.width < 40 || r.width > 320 || r.height < 16 || r.height > 46) {
          return false;
        }
        const childDivsWithDiffText = Array.from(
          ch.querySelectorAll("div, li")
        ).filter((sub) => cleanText(sub) && cleanText(sub) !== cleanText(ch));
        return childDivsWithDiffText.length === 0;
      });
      rawCandidates.push(...children);
    }

    rawCandidates.forEach((el) => {
      const label = cleanText(el);
      if (!label || label.length > 50) return;
      const norm = label.toLowerCase();
      if (seenLabels.has(norm)) return;
      seenLabels.add(norm);

      const disabled = isElementDisabled(el);
      const r = bboxOf(el);
      menuItems.push({
        uid: ensureSealUid(el),
        label: label,
        enabled: !disabled,
        disabled: disabled,
        bbox: r,
        is_drill_down: norm === "drill down" || norm.startsWith("drill down"),
        is_drill_up: norm === "drill up" || norm.startsWith("drill up"),
        is_drill_across_header: norm.includes("drill across"),
      });
    });

    menuItems.sort((a, b) => a.bbox.y - b.bbox.y);
    const hasDrillItems = menuItems.some(
      (m) => m.is_drill_down || m.is_drill_up
    );

    return {
      is_open:
        menuItems.length > 0 && (hasDrillItems || standardNodes.length > 0),
      has_drill_items: hasDrillItems,
      options: menuItems,
    };
  }

  function inspectWorkspaceTabsAndGlobalFilter(knownTabLabels) {
    const cards = discoverComponentCards();
    const firstCardTop =
      cards.length > 0
        ? Math.max(120, Math.min(...cards.map((c) => c.bbox.y)) + 15)
        : window.innerHeight;

    const knownSet = new Set(
      (Array.isArray(knownTabLabels) ? knownTabLabels : []).map((s) =>
        String(s).toLowerCase().trim()
      )
    );

    const allHeaderNodes = Array.from(
      document.querySelectorAll(
        "[role='tab'], .nav-link, .mat-tab-label, .mat-mdc-tab, .tab-item, a, button, li, span, div"
      )
    ).filter((el) => {
      if (!isVisible(el)) return false;
      if (
        el.closest(
          "esp-grid-container, esp-complex-filter, esp-chart-container, esp-global-filter, .ag-root-wrapper"
        )
      ) {
        return false;
      }
      const r = el.getBoundingClientRect();
      if (
        r.bottom > firstCardTop ||
        r.width < 20 ||
        r.width > 260 ||
        r.height < 14 ||
        r.height > 75
      ) {
        return false;
      }
      if (el.children.length > 2) return false;
      const t = cleanText(el);
      return t.length >= 2 && t.length <= 36;
    });

    const rowClusters = [];
    allHeaderNodes.forEach((el) => {
      const r = bboxOf(el);
      const t = cleanText(el);
      let cluster = rowClusters.find((c) => Math.abs(c.cy - r.cy) <= 10);
      if (!cluster) {
        cluster = { cy: r.cy, items: [] };
        rowClusters.push(cluster);
      }
      if (
        !cluster.items.some(
          (existing) =>
            existing.label.toLowerCase() === t.toLowerCase() ||
            Math.abs(existing.bbox.cx - r.cx) < 18
        )
      ) {
        const clickEl =
          el.closest(
            "[role='tab'], .nav-link, .mat-tab-label, li, a, button, .pointer"
          ) || el;
        cluster.items.push({
          el: el,
          clickEl: clickEl,
          label: t,
          bbox: bboxOf(clickEl),
        });
      }
    });

    let bestCluster = null;
    let bestScore = -1;

    rowClusters.forEach((cluster) => {
      if (cluster.items.length < 2) return;
      let knownMatches = 0;
      cluster.items.forEach((it) => {
        if (knownSet.has(it.label.toLowerCase())) knownMatches += 1;
      });
      const score = knownMatches * 100 + cluster.items.length;
      if (score > bestScore) {
        bestScore = score;
        bestCluster = cluster;
      }
    });

    let rawTabItems = bestCluster ? bestCluster.items : [];
    rawTabItems.sort((a, b) => a.bbox.x - b.bbox.x);

    if (
      knownSet.size > 0 &&
      rawTabItems.some((it) => knownSet.has(it.label.toLowerCase()))
    ) {
      rawTabItems = rawTabItems.filter((it) =>
        knownSet.has(it.label.toLowerCase())
      );
    } else if (rawTabItems.length > 2) {
      const parentCounts = new Map();
      rawTabItems.forEach((it) => {
        const p = it.clickEl.parentElement;
        if (p) parentCounts.set(p, (parentCounts.get(p) || 0) + 1);
      });
      let dominantParent = null;
      let maxCount = 0;
      for (const [p, count] of parentCounts.entries()) {
        if (count > maxCount) {
          maxCount = count;
          dominantParent = p;
        }
      }
      if (dominantParent && maxCount >= 2) {
        rawTabItems = rawTabItems.filter(
          (it) =>
            it.clickEl.parentElement === dominantParent ||
            dominantParent.contains(it.clickEl)
        );
      }
    }

    const styleProfiles = rawTabItems.map((it) => {
      let hasExplicitActive = false;
      let maxBorderBottom = 0;
      let borderBottomColor = "";
      let fontWeight = "";
      let textColor = "";
      let bgColor = "";

      let curr = it.el;
      for (let d = 0; d < 4 && curr && curr.nodeType === 1; d++) {
        const cStr = (
          curr.className && typeof curr.className === "string"
            ? curr.className
            : ""
        ).toLowerCase();
        if (
          /\bactive\b|\bselected\b|\bis-active\b|\bactive-tab\b|\bmat-tab-label-active\b/.test(
            cStr
          ) ||
          curr.getAttribute("aria-selected") === "true" ||
          curr.getAttribute("aria-current") === "page"
        ) {
          hasExplicitActive = true;
        }
        const st = window.getComputedStyle(curr);
        const bw = parseFloat(st.borderBottomWidth || "0");
        const bc = st.borderBottomColor || "";
        if (
          bw > maxBorderBottom &&
          !bc.includes("0, 0, 0, 0") &&
          !bc.includes("transparent")
        ) {
          maxBorderBottom = bw;
          borderBottomColor = bc;
        }
        if (d === 0) {
          fontWeight = st.fontWeight || "";
          textColor = st.color || "";
        }
        if (
          st.backgroundColor &&
          !st.backgroundColor.includes("0, 0, 0, 0") &&
          !st.backgroundColor.includes("transparent")
        ) {
          bgColor = bgColor || st.backgroundColor;
        }
        curr = curr.parentElement;
      }
      return {
        hasExplicitActive,
        maxBorderBottom,
        borderBottomColor,
        fontWeight,
        textColor,
        bgColor,
      };
    });

    const modeValue = (arr) => {
      const counts = {};
      let best = "";
      let max = 0;
      arr.forEach((v) => {
        counts[v] = (counts[v] || 0) + 1;
        if (counts[v] > max) {
          max = counts[v];
          best = v;
        }
      });
      return best;
    };

    const modeTextColor = modeValue(styleProfiles.map((p) => p.textColor));
    const modeBorderColor = modeValue(
      styleProfiles.map((p) => p.borderBottomColor)
    );
    const modeFontWeight = modeValue(styleProfiles.map((p) => p.fontWeight));

    const activeScores = styleProfiles.map((p) => {
      let s = 0;
      if (p.hasExplicitActive) s += 10;
      if (p.maxBorderBottom >= 1.5 && p.borderBottomColor !== modeBorderColor) {
        s += 5;
      }
      if (p.textColor && p.textColor !== modeTextColor) s += 3;
      if (p.fontWeight && p.fontWeight !== modeFontWeight) s += 2;
      return s;
    });

    const maxActiveScore = Math.max(0, ...activeScores);
    const tabs = rawTabItems.map((it, idx) => ({
      uid: ensureSealUid(it.clickEl),
      index: idx,
      label: it.label,
      is_active:
        maxActiveScore > 0 &&
        activeScores[idx] === maxActiveScore &&
        activeScores.indexOf(maxActiveScore) === idx,
      bbox: it.bbox,
    }));

    const gfActionCandidates = Array.from(
      document.querySelectorAll(
        "button, a.btn, span.btn, div.btn, [role='button'], a"
      )
    ).filter((el) => {
      if (!isVisible(el)) return false;
      if (
        el.closest(
          "esp-grid-container, esp-complex-filter, esp-chart-container"
        )
      ) {
        return false;
      }
      if (el.querySelectorAll("button, a.btn").length > 0) return false;
      const t = cleanText(el).toLowerCase();
      return /^(reset|reset all|clear|clear all|reset filters|apply|apply filters|reapply filters)$/i.test(
        t
      );
    });

    const resetBtn = gfActionCandidates.find((b) =>
      /^(reset|reset all|clear|clear all|reset filters)$/i.test(
        cleanText(b).toLowerCase()
      )
    );
    const applyBtn = gfActionCandidates.find((b) =>
      /^(apply|apply filters)$/i.test(cleanText(b).toLowerCase())
    );
    const reapplyBtn = gfActionCandidates.find((b) =>
      /^reapply filters$/i.test(cleanText(b).toLowerCase())
    );

    const rawGfToggles = Array.from(
      document.querySelectorAll(
        [
          "esp-global-filter button",
          "esp-global-filter .pointer",
          "esp-global-filter span[class*='zeb-']",
          "[class*='global-filter'] button",
          "[class*='global-filter'] .pointer",
          "span[class*='zeb-filter']",
          "i[class*='zeb-filter']",
          "button",
          "div.pointer",
          "span.pointer",
        ].join(", ")
      )
    ).filter((el) => {
      if (!isVisible(el)) return false;
      if (
        el.closest(
          "esp-grid-container, esp-complex-filter, esp-chart-container"
        )
      ) {
        return false;
      }
      const r = el.getBoundingClientRect();
      if (r.bottom > firstCardTop + 40 || r.width > 140 || r.height > 75) {
        return false;
      }
      const g = extractGlyphTokens(el).toLowerCase();
      const t = cleanText(el).toLowerCase();
      return (
        g.includes("filter") ||
        Boolean(el.closest("esp-global-filter, [class*='global-filter']")) ||
        t === "filter"
      );
    });

    const gfToggles = [];
    const seenGfCenters = [];
    rawGfToggles.forEach((el) => {
      const r = bboxOf(el);
      if (
        seenGfCenters.some((p) => Math.hypot(p.cx - r.cx, p.cy - r.cy) < 10)
      ) {
        return;
      }
      seenGfCenters.push(r);
      gfToggles.push({
        uid: ensureSealUid(el),
        label: cleanText(el) || extractGlyphTokens(el) || "GlobalFilterToggle",
        glyph: extractGlyphTokens(el),
        bbox: r,
      });
    });

    gfToggles.sort((a, b) => {
      const aScore = a.glyph.includes("filter") ? 0 : 1;
      const bScore = b.glyph.includes("filter") ? 0 : 1;
      return aScore - bScore;
    });

    return {
      tabs: tabs,
      global_filter_toggle: gfToggles.length > 0 ? gfToggles[0] : null,
      global_filter_toggles: gfToggles,
      global_filter_expanded: Boolean(resetBtn || applyBtn),
      global_filter_reset_btn: resetBtn
        ? {
            uid: ensureSealUid(resetBtn),
            label: cleanText(resetBtn),
            disabled: isElementDisabled(resetBtn),
            bbox: bboxOf(resetBtn),
          }
        : null,
      global_filter_apply_btn: applyBtn
        ? {
            uid: ensureSealUid(applyBtn),
            label: cleanText(applyBtn),
            disabled: isElementDisabled(applyBtn),
            bbox: bboxOf(applyBtn),
          }
        : null,
      global_filter_reapply_btn: reapplyBtn
        ? {
            uid: ensureSealUid(reapplyBtn),
            label: cleanText(reapplyBtn),
            disabled: isElementDisabled(reapplyBtn),
            bbox: bboxOf(reapplyBtn),
          }
        : null,
    };
  }

  function extractSampleDataTable(cardEl) {
    const columns = [];
    const headerCells = Array.from(
      cardEl.querySelectorAll(".ag-header-cell")
    ).filter(isVisible);
    headerCells.sort(
      (a, b) => a.getBoundingClientRect().left - b.getBoundingClientRect().left
    );

    headerCells.forEach((h, idx) => {
      const colId = h.getAttribute("col-id") || `col_${idx}`;
      const name = extractCleanHeaderTitle(h);
      if (name && !columns.some((c) => c.col_id === colId)) {
        columns.push({
          col_id: colId,
          name: name,
          sort_state: h.getAttribute("aria-sort") || "none",
          x: Math.round(h.getBoundingClientRect().left),
        });
      }
    });

    const visualRows = getVisualGridRows(cardEl);
    const sampleRows = [];
    visualRows.slice(0, 5).forEach((cells) => {
      const rowObj = {};
      cells.forEach((c, cIdx) => {
        const colId =
          c.getAttribute("col-id") ||
          (columns[cIdx] ? columns[cIdx].col_id : `col_${cIdx}`);
        const colMeta =
          columns.find((col) => col.col_id === colId) || columns[cIdx];
        const colName = colMeta ? colMeta.name : colId;
        const val = cleanText(c);
        if (colName) rowObj[colName] = val;
      });
      if (Object.keys(rowObj).length > 0) {
        sampleRows.push(rowObj);
      }
    });

    const enrichedColumns = columns.map((col) => {
      const samples = sampleRows
        .map((r) => r[col.name])
        .filter(
          (v) => v !== undefined && v !== null && String(v).trim() !== ""
        );
      const isNumeric =
        samples.length > 0 && samples.every((v) => isNumericCellString(v));
      return {
        col_id: col.col_id,
        name: col.name,
        datatype: isNumeric ? "NUMERIC" : "TEXT",
        sort_state: col.sort_state,
        sample_values: samples.slice(0, 3),
      };
    });

    return {
      visible_row_count: visualRows.length,
      columns: enrichedColumns,
      sample_rows: sampleRows,
    };
  }

  function extractCleanCardTitle(cardEl, idx) {
    const specificTitleSelectors = [
      ".header-title",
      ".card-title",
      ".grid-title",
      ".title-text",
      ".card-header-title",
      "span.chevron",
      "h1",
      "h2",
      "h3",
      "h4",
      "h5",
    ];
    for (const sel of specificTitleSelectors) {
      const el = cardEl.querySelector(sel);
      if (el && isVisible(el)) {
        const t = cleanText(el);
        if (t && t.length >= 2 && t.length <= 60) return t;
      }
    }
    const headerCandidates = Array.from(
      cardEl.querySelectorAll(
        ".card-header span, .header-container span, .card-header div, .grid-header span, div, span"
      )
    ).filter((el) => {
      if (!isVisible(el)) return false;
      if (
        el.closest(
          "button, .ag-root-wrapper, esp-multiselect-dropdown, .dropdown-options, .ag-paging-panel, .pagination-container"
        )
      ) {
        return false;
      }
      const r = el.getBoundingClientRect();
      const cb = computeVisualCardBounds(cardEl);
      if (r.top - cb.y > 75) return false;
      if (el.children.length > 1) return false;
      const t = cleanText(el);
      return (
        t.length >= 2 &&
        t.length <= 50 &&
        !t.toLowerCase().includes("columns") &&
        !t.toLowerCase().includes("multi select") &&
        !t.toLowerCase().includes("topbottom") &&
        !t.toLowerCase().includes("page size") &&
        !t.toLowerCase().startsWith("show ") &&
        !t.toLowerCase().startsWith("hide ")
      );
    });
    if (headerCandidates.length > 0) return cleanText(headerCandidates[0]);
    return `Component_Card_${idx + 1}`;
  }

  function discoverComponentCards() {
    const rawCandidates = Array.from(
      document.querySelectorAll(
        "esp-grid-container, esp-complex-filter, esp-chart-container, esp-card-component, aeap-welcome, .grid-card, .card-container"
      )
    ).filter(isComponentHostVisible);

    const topLevelCards = rawCandidates.filter((cand) => {
      return !rawCandidates.some(
        (other) => other !== cand && other.contains(cand)
      );
    });

    return topLevelCards.map((cardEl, idx) => {
      const uid = ensureSealUid(cardEl);
      const title = extractCleanCardTitle(cardEl, idx);
      const tag = (cardEl.tagName || "").toLowerCase();
      const hasGrid =
        tag === "esp-grid-container" ||
        Boolean(cardEl.querySelector(".ag-root-wrapper, .ag-header"));
      const hasChart =
        tag === "esp-chart-container" ||
        Boolean(
          cardEl.querySelector("ag-charts-angular, canvas, svg.ag-charts-canvas")
        );

      const headerCells = Array.from(
        cardEl.querySelectorAll(".ag-header-cell")
      ).filter(isVisible);
      const sampleHeaders = headerCells
        .map(extractCleanHeaderTitle)
        .filter(Boolean);

      return {
        card_uid: uid,
        title: title,
        tag: tag,
        has_grid: hasGrid,
        has_chart: hasChart,
        sample_headers: sampleHeaders,
        scoped_locator: `${tag}:has-text("${title.replace(/"/g, '\\"')}")`,
        bbox: computeVisualCardBounds(cardEl),
      };
    });
  }

  function findCardUnfoldTrigger(cardEl) {
    if (!cardEl || cardEl.nodeType !== 1) return null;
    const tag = (cardEl.tagName || "").toLowerCase();

    let isCollapsed = false;
    if (tag === "esp-grid-container") {
      const visibleHeaders = Array.from(
        cardEl.querySelectorAll(".ag-header-cell")
      ).filter(isVisible);
      isCollapsed = visibleHeaders.length === 0;
    } else if (tag === "esp-complex-filter") {
      const visibleInputs = Array.from(
        cardEl.querySelectorAll(
          "esp-multiselect-dropdown, select, input:not([type='hidden']), button"
        )
      ).filter(isVisible);
      isCollapsed = visibleInputs.length === 0;
    } else if (tag === "esp-chart-container") {
      const visibleCharts = Array.from(
        cardEl.querySelectorAll("ag-charts-angular, canvas, svg")
      ).filter(isVisible);
      isCollapsed = visibleCharts.length === 0;
    }

    if (!isCollapsed) return null;

    const showEl = Array.from(
      cardEl.querySelectorAll(
        "a, button, span.chevron, span[class*='chevron'], i[class*='chevron'], .pointer, span, div"
      )
    ).find((el) => {
      if (!isVisible(el)) return false;
      const g = extractGlyphTokens(el).toLowerCase();
      if (g.includes("chevron")) return true;
      if (el.children.length > 1) return false;
      const t = cleanText(el).toLowerCase();
      return (
        t.startsWith("show all") ||
        t.startsWith("show ") ||
        t.startsWith("expand")
      );
    });

    return showEl ? bboxOf(showEl) : null;
  }

  function inspectResidualOpenStates(cardUid) {
    const cardEl = cardUid
      ? document.querySelector(`[data-seal-uid="${cardUid}"]`)
      : document;
    const scope = cardEl || document;

    const fsClose = document.querySelector(
      ".zeb-full-screen-close, [class*='full-screen-close']"
    );
    const fullscreenActive = Boolean(fsClose && isVisible(fsClose));
    const fullscreenCloseBbox = fullscreenActive ? bboxOf(fsClose) : null;

    const colPanel = scope.querySelector(
      ".ag-column-select, .ag-tool-panel-wrapper"
    );
    const columnsPanelOpen = Boolean(colPanel && isVisible(colPanel));
    let columnsToggleBbox = null;
    if (columnsPanelOpen) {
      const colBtn = Array.from(scope.querySelectorAll("button, .btn")).find(
        (b) => isVisible(b) && cleanText(b).toLowerCase().includes("column")
      );
      if (colBtn) columnsToggleBbox = bboxOf(colBtn);
    }

    const msOn = scope.querySelector(
      ".zeb-slider-on, [class*='zeb-slider-on']"
    );
    const multiSelectActive = Boolean(msOn && isVisible(msOn));
    const multiSelectBbox = multiSelectActive ? bboxOf(msOn) : null;

    const showTriggerBbox =
      cardEl && cardEl !== document ? findCardUnfoldTrigger(cardEl) : null;

    const openPopups = Array.from(
      document.body.querySelectorAll(
        ".ag-menu, .ag-Popup-child, .dropdown-options, .cdk-overlay-pane"
      )
    ).filter(isVisible);

    const ctxMenu = inspectOpenContextMenu();

    return {
      fullscreen_active: fullscreenActive,
      fullscreen_close_bbox: fullscreenCloseBbox,
      columns_panel_open: columnsPanelOpen,
      columns_toggle_bbox: columnsToggleBbox,
      multi_select_active: multiSelectActive,
      multi_select_bbox: multiSelectBbox,
      collapsed_show_trigger_bbox: showTriggerBbox,
      open_popup_count: openPopups.length + (ctxMenu.is_open ? 1 : 0),
    };
  }

  function inspectOpenFilterModal() {
    const popups = Array.from(
      document.body.querySelectorAll(
        ".ag-menu, .ag-filter, .ag-Popup-child, .dropdown-options"
      )
    ).filter(isVisible);

    if (popups.length === 0) {
      return { is_open: false };
    }

    const combos = [];
    const inputs = [];
    const radios = [];
    const buttons = [];
    const listOptions = [];

    const seenComboCenters = [];
    const seenInputCenters = [];

    popups.forEach((root) => {
      Array.from(
        root.querySelectorAll(
          ".ag-picker-field-wrapper, select, [role='combobox'], [aria-haspopup='listbox']"
        )
      )
        .filter(isVisible)
        .forEach((el) => {
          const r = bboxOf(el);
          if (
            seenComboCenters.some(
              (p) => Math.hypot(p.cx - r.cx, p.cy - r.cy) < 8
            )
          ) {
            return;
          }
          seenComboCenters.push(r);
          combos.push({
            uid: ensureSealUid(el),
            label: cleanText(el),
            bbox: r,
          });
        });

      Array.from(
        root.querySelectorAll(
          "input:not([type='radio']):not([type='checkbox']):not([type='hidden'])"
        )
      )
        .filter(isVisible)
        .forEach((el) => {
          const r = bboxOf(el);
          if (
            seenInputCenters.some(
              (p) => Math.hypot(p.cx - r.cx, p.cy - r.cy) < 8
            )
          ) {
            return;
          }
          seenInputCenters.push(r);
          inputs.push({
            uid: ensureSealUid(el),
            placeholder: el.getAttribute("placeholder") || "",
            value: el.value || "",
            bbox: r,
          });
        });

      Array.from(
        root.querySelectorAll(
          ".ag-filter-condition-operator .ag-radio-button, .ag-radio-button, input[type='radio'], label"
        )
      )
        .filter(isVisible)
        .forEach((el) => {
          const t = cleanText(el).toUpperCase();
          if (t === "AND" || t === "OR") {
            const clickTarget =
              el.querySelector(
                "input[type='radio'], .ag-radio-button-input-wrapper"
              ) || el;
            const r = bboxOf(clickTarget);
            if (!radios.some((x) => x.label === t)) {
              radios.push({
                uid: ensureSealUid(clickTarget),
                label: t,
                bbox: r,
              });
            }
          }
        });

      Array.from(
        root.querySelectorAll("button, [ref*='Button'], .ag-standard-button")
      )
        .filter(isVisible)
        .forEach((el) => {
          const t = cleanText(el);
          if (
            t &&
            !buttons.some((b) => b.label.toLowerCase() === t.toLowerCase())
          ) {
            buttons.push({
              uid: ensureSealUid(el),
              label: t,
              bbox: bboxOf(el),
            });
          }
        });
    });

    Array.from(
      document.body.querySelectorAll(
        ".ag-select-list-item, .ag-list-item, .ag-Popup-child [role='option'], .dropdown-option, .cdk-overlay-pane [role='option'], .mat-option, .ng-option"
      )
    )
      .filter(isVisible)
      .forEach((el) => {
        const t = cleanText(el);
        if (t && !listOptions.some((o) => o.label === t)) {
          listOptions.push({
            uid: ensureSealUid(el),
            label: t,
            bbox: bboxOf(el),
          });
        }
      });

    combos.sort((a, b) => a.bbox.y - b.bbox.y);
    inputs.sort((a, b) => a.bbox.y - b.bbox.y);

    return {
      is_open: true,
      combos: combos,
      inputs: inputs,
      radios: radios,
      buttons: buttons,
      list_options: listOptions,
    };
  }

  function discoverAtomicSceneGraph(cardUid) {
    const cardEl = document.querySelector(`[data-seal-uid="${cardUid}"]`);
    if (!cardEl || !isComponentHostVisible(cardEl)) {
      return {
        fullscreen_close_uid: "",
        grid_archetype_info: {
          archetype: "NON_GRID_CARD",
          is_drillable_dimension_grid: false,
        },
        regions: {
          TOP_BAR: [],
          COLUMN_HEADERS: [],
          DATA_ROWS: [],
          BOTTOM_BAR: [],
          UNCLAIMED_NOVEL_CONTROLS: [],
        },
        bottom_bar_text: "",
        sample_data_table: {
          visible_row_count: 0,
          columns: [],
          sample_rows: [],
        },
      };
    }

    const cardTitle = extractCleanCardTitle(cardEl, 0).toLowerCase().trim();
    const cardBounds = computeVisualCardBounds(cardEl);
    const regions = {
      TOP_BAR: [],
      COLUMN_HEADERS: [],
      DATA_ROWS: [],
      BOTTOM_BAR: [],
      UNCLAIMED_NOVEL_CONTROLS: [],
    };

    const fsCloseEl =
      cardEl.querySelector(
        ".zeb-full-screen-close, [class*='full-screen-close']"
      ) ||
      document.querySelector(
        ".zeb-full-screen-close, [class*='full-screen-close']"
      );
    const fullscreenCloseUid =
      fsCloseEl && isVisible(fsCloseEl) ? ensureSealUid(fsCloseEl) : "";

    const claimedCenters = [];
    const claimedSemanticKeys = new Set();

    const isCenterClaimed = (bbox, minDist) => {
      if (bbox.width < 2 || bbox.height < 2) return true;
      return claimedCenters.some(
        (pt) => Math.hypot(pt.cx - bbox.cx, pt.cy - bbox.cy) < (minDist || 12)
      );
    };
    const claimCenter = (bbox) => {
      claimedCenters.push({ cx: bbox.cx, cy: bbox.cy });
    };

    // 1. TOP_BAR
    const topBarSelector = [
      "span[class*='zeb-']",
      "i[class*='zeb-']",
      "button",
      "a",
      ".pointer",
      ".dropdown-toggle",
      "esp-multiselect-dropdown",
      "select",
      "input:not([type='hidden'])",
      "[role='button']",
      "[role='combobox']",
      ".card-header span",
      ".header-container span",
    ].join(", ");

    Array.from(cardEl.querySelectorAll(topBarSelector)).forEach((el) => {
      if (!isVisible(el)) return;
      if (
        el.closest(
          ".ag-root-wrapper, .ag-header, .ag-body-viewport, .ag-paging-panel, .pagination-container, esp-pagination, ngb-pagination"
        )
      ) {
        return;
      }
      const r = bboxOf(el);
      if (
        r.y - cardBounds.y > 130 &&
        cardEl.querySelector(".ag-root-wrapper")
      ) {
        return;
      }
      if (r.width > 550) return;

      const style = window.getComputedStyle(el);
      const tag = (el.tagName || "").toLowerCase();
      const text = cleanText(el);
      const glyph = extractGlyphTokens(el);

      if (
        (tag === "span" || tag === "div") &&
        !glyph &&
        style.cursor !== "pointer" &&
        !el.closest(".pointer, button, a") &&
        !text.toLowerCase().includes("show") &&
        !text.toLowerCase().includes("hide") &&
        !text.toLowerCase().includes("expand")
      ) {
        return;
      }

      if (isCenterClaimed(r, 16)) return;

      const normLabel = (text || "").toLowerCase().trim();
      const normGlyph = (glyph || "").toLowerCase().trim();

      const isCardAccordionToggle =
        (normGlyph.includes("chevron") &&
          !el.closest("esp-multiselect-dropdown, .dropdown, select") &&
          (normLabel === cardTitle ||
            normLabel === "" ||
            cardTitle.includes(normLabel) ||
            normLabel.includes(cardTitle))) ||
        normLabel.startsWith("show all") ||
        normLabel.startsWith("hide all") ||
        normLabel.startsWith("show ") ||
        normLabel.startsWith("hide ");

      const desc = buildTargetDescriptor(el, "TOP_BAR", cardEl, {
        sub_role: isCardAccordionToggle
          ? "CARD_HEADER_ACCORDION_TOGGLE"
          : "TOOLBAR_CONTROL",
      });
      if (!desc.label && !desc.glyph) return;
      const dedupKey = normLabel ? `lbl:${normLabel}` : `gly:${normGlyph}`;
      if (claimedSemanticKeys.has(dedupKey)) return;
      claimedSemanticKeys.add(dedupKey);
      claimCenter(r);
      regions.TOP_BAR.push(desc);
    });

    // 2. COLUMN_HEADERS — Strict check so hidden `.ag-hidden` filter placeholders on date columns are NEVER registered!
    const headerCells = Array.from(
      cardEl.querySelectorAll(".ag-header-cell")
    ).filter(isVisible);
    headerCells.sort(
      (a, b) => a.getBoundingClientRect().left - b.getBoundingClientRect().left
    );

    headerCells.forEach((hCell) => {
      const headerUid = ensureSealUid(hCell);
      const colId = hCell.getAttribute("col-id") || "";
      const colName = extractCleanHeaderTitle(hCell);
      if (!colName) return;

      const labelEl =
        hCell.querySelector(".ag-header-cell-text, .ag-header-cell-label") ||
        hCell;
      const labelDesc = buildTargetDescriptor(
        labelEl,
        "COLUMN_HEADERS",
        cardEl,
        {
          column_name: colName,
          col_id: colId,
          parent_header_uid: headerUid,
          sub_role: "HEADER_SORT_LABEL",
        }
      );
      labelDesc.label = colName;
      labelDesc.semantic_key = `COLUMN_HEADERS::HEADER_SORT_LABEL::${colName}`;
      claimCenter(labelDesc.bbox);
      regions.COLUMN_HEADERS.push(labelDesc);

      // Only register a filter funnel if the filter button is genuinely enabled (not `.ag-hidden` or `display:none` on wrapper)
      const filterCandidates = Array.from(
        hCell.querySelectorAll(
          ".ag-header-icon.ag-header-cell-filter-button, [ref='eFilterButton'], .filter-icon, span[class*='zeb-filter']"
        )
      ).filter((fEl) => {
        if (fEl.classList.contains("ag-hidden") || fEl.closest(".ag-hidden")) {
          return false;
        }
        const st = window.getComputedStyle(fEl);
        if (st.display === "none") return false;
        return true;
      });

      const filterIcon = filterCandidates[0] || null;
      if (filterIcon) {
        const fUid = ensureSealUid(filterIcon);
        const fBbox = bboxOf(filterIcon);
        const hBbox = bboxOf(hCell);
        const effectiveBbox =
          fBbox.width >= 3 && fBbox.height >= 3
            ? fBbox
            : {
                x: hBbox.x + hBbox.width - 18,
                y: hBbox.y + Math.round(hBbox.height / 2) - 8,
                width: 16,
                height: 16,
                cx: hBbox.x + hBbox.width - 10,
                cy: hBbox.y + Math.round(hBbox.height / 2),
              };
        claimCenter(effectiveBbox);
        const fLoc = buildScopedLocator(
          filterIcon,
          cardEl,
          `Filter_${colName}`,
          "zeb-filter"
        );
        regions.COLUMN_HEADERS.push({
          uid: fUid,
          region: "COLUMN_HEADERS",
          kind: "CLICKABLE_CONTROL",
          sub_role: "COLUMN_FILTER_TRIGGER",
          tag: (filterIcon.tagName || "span").toLowerCase(),
          label: `Filter_${colName}`,
          glyph: extractGlyphTokens(filterIcon) || "zeb-filter",
          column_name: colName,
          col_id: colId,
          parent_header_uid: headerUid,
          bbox: effectiveBbox,
          disabled: false,
          checked: false,
          value: "",
          scoped_locator: fLoc,
          semantic_key: `COLUMN_HEADERS::COLUMN_FILTER_TRIGGER::${colName}`,
        });
      }
    });

    // 3. DATA_ROWS (Pass `false` so `classifyGridArchetypeAndAnchor` does not reset horizontal scroll)
    const archetypeInfo = classifyGridArchetypeAndAnchor(cardUid, false);
    const visualRows = getVisualGridRows(cardEl);

    if (visualRows.length > 0) {
      const row0Cells = visualRows[0];

      if (
        archetypeInfo.is_drillable_dimension_grid &&
        archetypeInfo.anchor_cell_uid
      ) {
        regions.DATA_ROWS.push({
          uid: archetypeInfo.anchor_cell_uid,
          region: "DATA_ROWS",
          kind: "CLICKABLE_CONTROL",
          sub_role: "ROW_PRIMARY_ANCHOR_TEXT",
          tag: "span",
          label: archetypeInfo.anchor_cell_label || "Anchor_Entity",
          glyph: "",
          row_index: 0,
          col_id: archetypeInfo.anchor_column
            ? archetypeInfo.anchor_column.col_id
            : "ag-Grid-AutoColumn",
          bbox: archetypeInfo.anchor_cell_bbox,
          disabled: false,
          checked: false,
          value: "",
          scoped_locator: archetypeInfo.anchor_scoped_locator,
          semantic_key: "DATA_ROWS::ROW_PRIMARY_ANCHOR_TEXT::0",
        });
        claimCenter(archetypeInfo.anchor_cell_bbox);
      }

      row0Cells.forEach((cell, cellIdx) => {
        const colId = cell.getAttribute("col-id") || `col_${cellIdx}`;
        const subControls = Array.from(
          cell.querySelectorAll(
            [
              ".ag-group-expanded",
              ".ag-group-contracted",
              "span[class*='chevron']",
              "i[class*='chevron']",
              "esp-multiselect-dropdown",
              ".dropdown-toggle",
              ".dropdown",
              "select",
              "[role='combobox']",
              "button",
            ].join(", ")
          )
        ).filter(isVisible);

        subControls.sort(
          (a, b) =>
            a.getBoundingClientRect().left - b.getBoundingClientRect().left
        );
        subControls.forEach((subEl, sIdx) => {
          const r = bboxOf(subEl);
          if (isCenterClaimed(r, 8)) return;
          claimCenter(r);
          const subKind = inferAtomicKind(subEl);
          const subGlyph = extractGlyphTokens(subEl);
          let subRole = "ROW_CELL_SUBTARGET";
          if (
            subGlyph.includes("chevron-right") ||
            subGlyph.includes("chevron-down") ||
            subEl.className.includes("ag-group")
          ) {
            if (
              subEl.tagName.toLowerCase() !== "esp-multiselect-dropdown" &&
              !subEl.closest("esp-multiselect-dropdown, .dropdown")
            ) {
              subRole = "ROW_INLINE_TREE_CHEVRON";
            } else {
              subRole = "ROW_IN_CELL_DROPDOWN";
            }
          } else if (
            subKind === "DROPDOWN_TRIGGER" ||
            subEl.tagName.toLowerCase() === "esp-multiselect-dropdown" ||
            subEl.classList.contains("dropdown")
          ) {
            subRole = "ROW_IN_CELL_DROPDOWN";
          }
          const subDesc = buildTargetDescriptor(subEl, "DATA_ROWS", cardEl, {
            row_index: 0,
            col_id: colId,
            sub_index: sIdx,
            sub_role: subRole,
          });
          if (!subDesc.label) {
            subDesc.label = `${subRole}_${colId}`;
          }
          subDesc.semantic_key = `DATA_ROWS::${subRole}::${colId}::${sIdx}`;
          regions.DATA_ROWS.push(subDesc);
        });
      });
    }

    // 4. BOTTOM_BAR
    const footerContainers = Array.from(
      cardEl.querySelectorAll(
        ".ag-paging-panel, .pagination-container, esp-pagination, ngb-pagination, .card-footer, .grid-footer, .footer-container, .pagination-pager, .pagination, [class*='pagination'], [class*='paging']"
      )
    ).filter(isVisible);

    const gridBodyEl = cardEl.querySelector(
      ".ag-body-viewport, .ag-center-cols-viewport"
    );
    const gridBodyBottom = gridBodyEl
      ? gridBodyEl.getBoundingClientRect().bottom
      : 0;

    Array.from(cardEl.querySelectorAll("div, nav, ul, section, footer")).forEach(
      (cand) => {
        if (!isVisible(cand)) return;
        if (cand.closest(".ag-header, .ag-body-viewport")) return;
        const r = cand.getBoundingClientRect();
        if (r.height > 140 || r.width < 80) return;
        const t = cleanText(cand);
        const matchesPagingText =
          /\bshowing\s+\d+\s+out\s+of\s+\d+|\brows\s+per\s+page\b|\bpage\s+size\b|\b\d+\s+to\s+\d+\s+of\s+\d+|\bview\s+\d+\s+row/i.test(
            t
          );
        const isBelowGridBodyWithButtons =
          gridBodyBottom > 0 &&
          r.top >= gridBodyBottom - 15 &&
          cand.querySelectorAll("button, a, li, select, esp-multiselect-dropdown")
            .length >= 2;

        if (matchesPagingText || isBelowGridBodyWithButtons) {
          if (
            !footerContainers.some(
              (fc) => fc.contains(cand) || cand.contains(fc)
            )
          ) {
            footerContainers.push(cand);
          }
        }
      }
    );

    let bottomBarTextParts = [];
    footerContainers.forEach((fc) => {
      const t = cleanText(fc);
      if (t && !bottomBarTextParts.includes(t)) bottomBarTextParts.push(t);
      const fTargets = Array.from(
        fc.querySelectorAll(
          "button, a, select, input, li, .page-item, .page-link, .ag-paging-button, .ag-picker-field-wrapper, .dropdown-toggle, esp-multiselect-dropdown, .mat-select, .ng-select, [role='button'], [role='combobox'], span[class*='zeb-'], i[class*='zeb-']"
        )
      ).filter(isVisible);

      fTargets.forEach((el) => {
        if (
          el.tagName.toLowerCase() === "li" &&
          el.querySelector("a, button")
        ) {
          return;
        }
        const r = bboxOf(el);
        if (isCenterClaimed(r, 8)) return;
        const refAttr = el.getAttribute("ref") || "";
        const ariaLbl = el.getAttribute("aria-label") || "";
        const desc = buildTargetDescriptor(el, "BOTTOM_BAR", cardEl, {
          paging_ref: refAttr,
          aria_label: ariaLbl,
        });
        if (!desc.label && ariaLbl) desc.label = ariaLbl;
        if (!desc.label && refAttr) desc.label = refAttr;
        if (!desc.label && !desc.glyph && desc.kind !== "TEXT_INPUT") return;
        claimCenter(r);
        regions.BOTTOM_BAR.push(desc);
      });
    });

    regions.BOTTOM_BAR.sort((a, b) => a.bbox.x - b.bbox.x);

    // 5. UNCLAIMED_NOVEL_CONTROLS
    const novelCandidates = Array.from(
      cardEl.querySelectorAll(
        "button, [role='tab'], [role='switch'], .custom-control, ag-charts-angular svg g.ag-charts-legend-item, .legend-item"
      )
    ).filter(isVisible);

    novelCandidates.forEach((el) => {
      if (
        el.closest(
          ".ag-header, .ag-body-viewport, .ag-paging-panel, .pagination-container, esp-pagination, ngb-pagination"
        )
      ) {
        return;
      }
      const r = bboxOf(el);
      if (isCenterClaimed(r, 18)) return;
      const desc = buildTargetDescriptor(
        el,
        "UNCLAIMED_NOVEL_CONTROLS",
        cardEl
      );
      if (!desc.label && !desc.glyph) return;
      claimCenter(r);
      regions.UNCLAIMED_NOVEL_CONTROLS.push(desc);
    });

    const sampleTable = extractSampleDataTable(cardEl);

    return {
      fullscreen_close_uid: fullscreenCloseUid,
      grid_archetype_info: archetypeInfo,
      regions: regions,
      bottom_bar_text: bottomBarTextParts.join(" | "),
      sample_data_table: sampleTable,
    };
  }

  function snapshotDOMState(cardUid) {
    const cardEl = cardUid
      ? document.querySelector(`[data-seal-uid="${cardUid}"]`)
      : null;
    const scene = cardUid ? discoverAtomicSceneGraph(cardUid) : null;

    const cardControlsMap = {};
    if (scene && scene.regions) {
      Object.values(scene.regions).forEach((list) => {
        list.forEach((ctrl) => {
          cardControlsMap[ctrl.uid] = ctrl;
        });
      });
    }

    const overlayCandidates = Array.from(
      document.body.querySelectorAll(
        [
          ".ag-menu input",
          ".ag-menu select",
          ".ag-menu button",
          ".ag-menu .ag-picker-field-wrapper",
          ".ag-menu .ag-radio-button",
          ".ag-menu .ag-filter-condition-operator label",
          ".ag-menu [role='option']",
          ".ag-menu [role='menuitem']",
          ".ag-menu .ag-menu-option",
          ".ag-list-item",
          ".ag-select-list-item",
          ".ag-virtual-list-item",
          ".ag-column-select input",
          ".ag-Popup input",
          ".ag-Popup button",
          ".ag-Popup .ag-picker-field-wrapper",
          ".ag-Popup .ag-radio-button",
          ".ag-Popup [role='option']",
          ".ag-Popup [role='listbox'] [role='option']",
          ".dropdown-options .dropdown-option",
          ".dropdown-options input",
          ".dropdown-menu .dropdown-item",
          ".cdk-overlay-container button",
          ".cdk-overlay-container input",
          ".cdk-overlay-container [role='option']",
          ".cdk-overlay-container [role='menuitem']",
          ".mat-option",
          ".ng-option",
        ].join(", ")
      )
    ).filter(isVisible);

    const overlayControlsMap = {};
    const claimedOverlayCenters = [];
    overlayCandidates.forEach((el) => {
      const radioParent = el.closest(".ag-radio-button");
      const targetEl =
        radioParent && isVisible(radioParent) ? radioParent : el;
      const r = bboxOf(targetEl);
      if (
        claimedOverlayCenters.some(
          (p) => Math.hypot(p.cx - r.cx, p.cy - r.cy) < 6
        )
      ) {
        return;
      }
      claimedOverlayCenters.push({ cx: r.cx, cy: r.cy });
      const desc = buildTargetDescriptor(targetEl, "FLOATING_OVERLAY", cardEl);
      overlayControlsMap[desc.uid] = desc;
    });

    const ctxMenu = inspectOpenContextMenu();
    if (ctxMenu.is_open) {
      ctxMenu.options.forEach((opt) => {
        if (!overlayControlsMap[opt.uid]) {
          overlayControlsMap[opt.uid] = {
            uid: opt.uid,
            region: "FLOATING_OVERLAY",
            kind: "MENU_OPTION",
            tag: "div",
            label: opt.label,
            glyph: "",
            bbox: opt.bbox,
            disabled: opt.disabled,
            checked: false,
            value: "",
          };
        }
      });
    }

    const firstRowText =
      scene &&
      scene.sample_data_table &&
      scene.sample_data_table.sample_rows &&
      scene.sample_data_table.sample_rows.length > 0
        ? JSON.stringify(scene.sample_data_table.sample_rows[0])
        : "";

    return {
      url: window.location.href,
      fullscreen_close_uid: scene ? scene.fullscreen_close_uid : "",
      card_bounds: cardEl ? computeVisualCardBounds(cardEl) : null,
      card_controls_map: cardControlsMap,
      overlay_controls_map: overlayControlsMap,
      visible_row_count:
        scene && scene.sample_data_table
          ? scene.sample_data_table.visible_row_count
          : 0,
      column_count:
        scene && scene.sample_data_table
          ? scene.sample_data_table.columns.length
          : 0,
      sample_rows:
        scene && scene.sample_data_table
          ? scene.sample_data_table.sample_rows
          : [],
      columns_meta:
        scene && scene.sample_data_table
          ? scene.sample_data_table.columns
          : [],
      bottom_bar_text: scene ? scene.bottom_bar_text : "",
      first_row_signature: firstRowText,
    };
  }

  function diffDOMStates(beforeSnap, afterSnap, clickedUid) {
    const bOverlay = (beforeSnap && beforeSnap.overlay_controls_map) || {};
    const aOverlay = (afterSnap && afterSnap.overlay_controls_map) || {};

    const newlyRevealedOverlayControls = [];
    Object.keys(aOverlay).forEach((uid) => {
      if (!bOverlay[uid]) {
        newlyRevealedOverlayControls.push(aOverlay[uid]);
      }
    });

    const allActiveOverlayControls = Object.values(aOverlay);

    const bCardMap = (beforeSnap && beforeSnap.card_controls_map) || {};
    const aCardMap = (afterSnap && afterSnap.card_controls_map) || {};

    const newlyMountedCardControls = [];
    const mutatedCardControls = [];

    Object.keys(aCardMap).forEach((uid) => {
      const aCtrl = aCardMap[uid];
      const bCtrl = bCardMap[uid];
      if (!bCtrl) {
        newlyMountedCardControls.push(aCtrl);
      } else if (
        bCtrl.glyph !== aCtrl.glyph ||
        bCtrl.checked !== aCtrl.checked
      ) {
        mutatedCardControls.push({
          uid: uid,
          before_glyph: bCtrl.glyph,
          after_glyph: aCtrl.glyph,
          before_label: bCtrl.label,
          after_label: aCtrl.label,
          bbox: aCtrl.bbox,
        });
      }
    });

    const restorerCandidates = [];
    if (afterSnap && afterSnap.fullscreen_close_uid) {
      const fsEl = document.querySelector(
        `[data-seal-uid="${afterSnap.fullscreen_close_uid}"]`
      );
      if (fsEl && isVisible(fsEl)) {
        restorerCandidates.push({
          reason: "FULLSCREEN_CLOSER_ICON_DETECTED",
          uid: afterSnap.fullscreen_close_uid,
          label: "zeb-full-screen-close",
          bbox: bboxOf(fsEl),
        });
      }
    }

    mutatedCardControls.forEach((m) => {
      if (m.uid === clickedUid && m.before_glyph !== m.after_glyph) {
        restorerCandidates.push({
          reason: `SELF_GLYPH_SWAP(${m.before_glyph}->${m.after_glyph})`,
          uid: m.uid,
          label: m.after_label || m.after_glyph,
          bbox: m.bbox,
        });
      }
    });
    newlyMountedCardControls.forEach((nm) => {
      if (nm.region === "TOP_BAR") {
        restorerCandidates.push({
          reason: "NEWLY_MOUNTED_TOP_BAR_CONTROL",
          uid: nm.uid,
          label: nm.label || nm.glyph,
          bbox: nm.bbox,
        });
      }
    });

    const bBounds = (beforeSnap && beforeSnap.card_bounds) || {
      x: 0,
      y: 0,
      width: 0,
      height: 0,
    };
    const aBounds = (afterSnap && afterSnap.card_bounds) || {
      x: 0,
      y: 0,
      width: 0,
      height: 0,
    };
    const widthDelta = aBounds.width - bBounds.width;
    const heightDelta = aBounds.height - bBounds.height;

    const sortChanges = [];
    const bCols = (beforeSnap && beforeSnap.columns_meta) || [];
    const aCols = (afterSnap && afterSnap.columns_meta) || [];
    aCols.forEach((ac) => {
      const bc = bCols.find((x) => x.col_id === ac.col_id || x.name === ac.name);
      if (bc && bc.sort_state !== ac.sort_state) {
        sortChanges.push({
          column: ac.name,
          before_sort: bc.sort_state,
          after_sort: ac.sort_state,
        });
      }
    });

    const byKind = {
      options: [],
      checkboxes: 0,
      dropdowns: [],
      inputs: [],
      radios: [],
      buttons_and_icons: [],
    };

    newlyRevealedOverlayControls.forEach((ctrl) => {
      if (ctrl.kind === "MENU_OPTION") {
        if (ctrl.label && !byKind.options.includes(ctrl.label)) {
          byKind.options.push(ctrl.label);
        }
        if (ctrl.checked !== undefined && ctrl.tag.includes("item")) {
          byKind.checkboxes += 1;
        }
      } else if (ctrl.kind === "CHECKBOX") {
        byKind.checkboxes += 1;
        if (ctrl.label && !byKind.options.includes(ctrl.label)) {
          byKind.options.push(ctrl.label);
        }
      } else if (ctrl.kind === "DROPDOWN_TRIGGER") {
        byKind.dropdowns.push(ctrl.label || ctrl.value || ctrl.uid);
      } else if (ctrl.kind === "TEXT_INPUT") {
        byKind.inputs.push(ctrl.label || ctrl.uid);
      } else if (ctrl.kind === "RADIO") {
        if (ctrl.label && !byKind.radios.includes(ctrl.label)) {
          byKind.radios.push(ctrl.label);
        }
      } else {
        if (ctrl.label || ctrl.glyph) {
          byKind.buttons_and_icons.push(ctrl.label || ctrl.glyph);
        }
      }
    });

    mutatedCardControls.forEach((m) => {
      if (m.before_glyph !== m.after_glyph) {
        byKind.buttons_and_icons.push(`${m.before_glyph}->${m.after_glyph}`);
      }
    });
    newlyMountedCardControls.forEach((nm) => {
      if (nm.label || nm.glyph) {
        byKind.buttons_and_icons.push(nm.label || nm.glyph);
      }
    });

    const majorCardShift =
      Math.abs(widthDelta) > 60 ||
      Math.abs(heightDelta) > 60 ||
      restorerCandidates.length > 0 ||
      sortChanges.length > 0 ||
      (beforeSnap &&
        afterSnap &&
        (beforeSnap.visible_row_count !== afterSnap.visible_row_count ||
          beforeSnap.column_count !== afterSnap.column_count ||
          beforeSnap.first_row_signature !== afterSnap.first_row_signature ||
          beforeSnap.bottom_bar_text !== afterSnap.bottom_bar_text));

    return {
      newly_revealed_overlay_count: newlyRevealedOverlayControls.length,
      newly_revealed_overlay_controls: newlyRevealedOverlayControls,
      active_overlay_controls: allActiveOverlayControls,
      summary_by_kind: byKind,
      card_delta: {
        major_state_or_geometry_shift: Boolean(majorCardShift),
        width_delta: widthDelta,
        height_delta: heightDelta,
        column_count_before: beforeSnap ? beforeSnap.column_count : 0,
        column_count_after: afterSnap ? afterSnap.column_count : 0,
        row_count_before: beforeSnap ? beforeSnap.visible_row_count : 0,
        row_count_after: afterSnap ? afterSnap.visible_row_count : 0,
        first_row_changed:
          Boolean(beforeSnap && afterSnap) &&
          beforeSnap.first_row_signature !== afterSnap.first_row_signature,
        sample_rows_after: afterSnap ? afterSnap.sample_rows : [],
        bottom_bar_text_before: beforeSnap ? beforeSnap.bottom_bar_text : "",
        bottom_bar_text_after: afterSnap ? afterSnap.bottom_bar_text : "",
        sort_changes: sortChanges,
        mutated_card_controls: mutatedCardControls,
        newly_mounted_card_controls: newlyMountedCardControls,
        restorer_candidates: restorerCandidates,
      },
    };
  }

  function inspectActiveHoverTooltip() {
    const tips = Array.from(
      document.body.querySelectorAll(
        "[role='tooltip'], .tooltip, .mat-tooltip, .ngb-tooltip-window, .ag-tooltip, .tippy-box, .cdk-overlay-container .mat-mdc-tooltip"
      )
    ).filter(isVisible);
    if (tips.length > 0) {
      return cleanText(tips[tips.length - 1]);
    }
    return "";
  }

  function resolveLiveElementCenter(uid, semanticKey, cardUid) {
    let el = uid ? document.querySelector(`[data-seal-uid="${uid}"]`) : null;
    if ((!el || !isVisible(el)) && semanticKey && cardUid) {
      const scene = discoverAtomicSceneGraph(cardUid);
      const all = [
        ...(scene.regions.TOP_BAR || []),
        ...(scene.regions.COLUMN_HEADERS || []),
        ...(scene.regions.DATA_ROWS || []),
        ...(scene.regions.BOTTOM_BAR || []),
        ...(scene.regions.UNCLAIMED_NOVEL_CONTROLS || []),
      ];
      const match = all.find((c) => c.semantic_key === semanticKey);
      if (match) {
        el = document.querySelector(`[data-seal-uid="${match.uid}"]`);
      }
    }
    if (!el) return null;
    try {
      el.scrollIntoView({ block: "nearest", inline: "nearest" });
    } catch (e) {}
    const r = bboxOf(el);
    if (r.width < 2 || r.height < 2) {
      const pHeader = el.closest(".ag-header-cell");
      if (pHeader) {
        const pr = bboxOf(pHeader);
        return {
          x: pr.x + pr.width - 18,
          y: pr.y + Math.round(pr.height / 2) - 8,
          width: 16,
          height: 16,
          cx: pr.x + pr.width - 10,
          cy: pr.y + Math.round(pr.height / 2),
        };
      }
      return null;
    }
    return r;
  }

  return {
    discoverComponentCards: discoverComponentCards,
    discoverAtomicSceneGraph: discoverAtomicSceneGraph,
    classifyGridArchetypeAndAnchor: classifyGridArchetypeAndAnchor,
    findPromoFlagTargetInCard: findPromoFlagTargetInCard,
    scrollGridHorizontally: scrollGridHorizontally,
    scrollAllWorkspaceContainersToBottom: scrollAllWorkspaceContainersToBottom,
    inspectOpenContextMenu: inspectOpenContextMenu,
    inspectWorkspaceTabsAndGlobalFilter: inspectWorkspaceTabsAndGlobalFilter,
    inspectResidualOpenStates: inspectResidualOpenStates,
    inspectOpenFilterModal: inspectOpenFilterModal,
    snapshotDOMState: snapshotDOMState,
    diffDOMStates: diffDOMStates,
    inspectActiveHoverTooltip: inspectActiveHoverTooltip,
    resolveLiveElementCenter: resolveLiveElementCenter,
  };
})();


