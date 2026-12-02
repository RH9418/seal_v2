/**
 * SEAL v2 — Layer 3 Feature-Blind Atomic Scene-Graph & DOM-Delta Sensor (v6.0)
 * 100% Zero-Feature-Hardcoding: Pure geometry, atomic hit-target decomposition,
 * visual coordinate deduplication, sample table extraction, and DOM state diffing.
 */
window.__DALayer3Engine = (function () {
  let uidCounter = 1;

  function ensureSealUid(el) {
    if (!el || el.nodeType !== 1) return "";
    let existing = el.getAttribute("data-seal-uid");
    if (!existing) {
      existing = "seal-u-" + (uidCounter++) + "-" + Math.random().toString(36).slice(2, 6);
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
      ".card, .grid-container, .ag-root-wrapper, .card-header, .header-container, ag-charts-angular, svg, .pagination-container, esp-pagination"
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
    return vb.width >= 40 && vb.height >= 25;
  }

  function cleanText(el) {
    if (!el || el.nodeType !== 1) return "";
    const clone = el.cloneNode(true);
    clone
      .querySelectorAll(".dropdown-options, .ag-menu, .ag-Popup, script, style")
      .forEach((n) => n.remove());
    return (clone.innerText || clone.textContent || "").replace(/\s+/g, " ").trim();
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
      const cls = (node.className && typeof node.className === "string" ? node.className : "").trim();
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
          c.includes("adjustments")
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

  function inferAtomicKind(el, glyph, label) {
    const tag = (el.tagName || "").toLowerCase();
    const role = (el.getAttribute("role") || "").toLowerCase();
    const type = (el.getAttribute("type") || "").toLowerCase();
    const cls = (el.className && typeof el.className === "string" ? el.className : "").toLowerCase();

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
      cls.includes("dropdown-toggle")
    ) {
      return "DROPDOWN_TRIGGER";
    }
    if (
      role === "option" ||
      role === "menuitem" ||
      role === "treeitem" ||
      cls.includes("dropdown-option") ||
      cls.includes("ag-menu-option")
    ) {
      return "MENU_OPTION";
    }
    if (cls.includes("ag-header-cell-label") || role === "columnheader") {
      return "COLUMN_HEADER_LABEL";
    }
    return "CLICKABLE_CONTROL";
  }

  function buildTargetDescriptor(el, region, extraMeta) {
    const uid = ensureSealUid(el);
    const label = resolveCompositeLabel(el);
    const glyph = extractGlyphTokens(el);
    const kind = inferAtomicKind(el, glyph, label);
    const bbox = bboxOf(el);
    const disabled =
      el.hasAttribute("disabled") ||
      el.getAttribute("aria-disabled") === "true" ||
      (el.className &&
        typeof el.className === "string" &&
        (el.className.includes("disabled") || el.className.includes("ag-disabled"))) ||
      Boolean(el.closest(".disabled, .ag-disabled, [disabled]"));

    const checked =
      Boolean(el.checked) ||
      el.getAttribute("aria-checked") === "true" ||
      Boolean(el.closest(".ag-checked"));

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
        value: el.value !== undefined && el.value !== null ? String(el.value) : "",
        semantic_key: `${region}::${kind}::${label || glyph || (el.tagName || "")}`,
      },
      extraMeta || {}
    );
  }

  /**
   * Universal Y-Aligned Grid Sample Data Harvester:
   * Joins pinned-left, center, and pinned-right AG Grid containers by visual row Y-bucket
   * so `sample_data_table` always has complete rows even under DOM virtualization.
   */
  function extractSampleDataTable(cardEl) {
    const columns = [];
    const headerCells = Array.from(cardEl.querySelectorAll(".ag-header-cell")).filter(isVisible);
    headerCells.sort((a, b) => a.getBoundingClientRect().left - b.getBoundingClientRect().left);

    headerCells.forEach((h, idx) => {
      const colId = h.getAttribute("col-id") || `col_${idx}`;
      const labelEl = h.querySelector(".ag-header-cell-text, .ag-header-cell-label") || h;
      const name = cleanText(labelEl);
      if (name && !columns.some((c) => c.col_id === colId)) {
        columns.push({
          col_id: colId,
          name: name,
          sort_state: h.getAttribute("aria-sort") || "none",
          x: Math.round(h.getBoundingClientRect().left),
        });
      }
    });

    // Group visible .ag-cell elements by their visual vertical row bucket (rounded top / 14px)
    const visibleCells = Array.from(cardEl.querySelectorAll(".ag-cell")).filter(isVisible);
    const rowBuckets = new Map();
    visibleCells.forEach((cell) => {
      const r = cell.getBoundingClientRect();
      // Find matching bucket within 12px vertical tolerance
      let matchedKey = null;
      for (const key of rowBuckets.keys()) {
        if (Math.abs(key - r.top) <= 12) {
          matchedKey = key;
          break;
        }
      }
      const bucketY = matchedKey !== null ? matchedKey : Math.round(r.top);
      if (!rowBuckets.has(bucketY)) rowBuckets.set(bucketY, []);
      rowBuckets.get(bucketY).push(cell);
    });

    const sortedYs = Array.from(rowBuckets.keys()).sort((a, b) => a - b);
    const sampleRows = [];
    sortedYs.slice(0, 5).forEach((yKey) => {
      const cells = rowBuckets.get(yKey) || [];
      cells.sort((a, b) => a.getBoundingClientRect().left - b.getBoundingClientRect().left);
      const rowObj = {};
      cells.forEach((c, cIdx) => {
        const colId = c.getAttribute("col-id") || (columns[cIdx] ? columns[cIdx].col_id : `col_${cIdx}`);
        const colMeta = columns.find((col) => col.col_id === colId) || columns[cIdx];
        const colName = colMeta ? colMeta.name : colId;
        const val = cleanText(c);
        if (colName) rowObj[colName] = val;
      });
      if (Object.keys(rowObj).length > 0) {
        sampleRows.push(rowObj);
      }
    });

    // Infer column datatype & sample values from sampleRows
    const enrichedColumns = columns.map((col) => {
      const samples = sampleRows
        .map((r) => r[col.name])
        .filter((v) => v !== undefined && v !== null && String(v).trim() !== "");
      const isNumeric =
        samples.length > 0 &&
        samples.every((v) => /^[-+]?[$€£]?[\d,]+(\.\d+)?\s*%?$/.test(String(v).trim()));
      return {
        col_id: col.col_id,
        name: col.name,
        datatype: isNumeric ? "NUMERIC" : "TEXT",
        sort_state: col.sort_state,
        sample_values: samples.slice(0, 3),
      };
    });

    return {
      visible_row_count: sortedYs.length,
      columns: enrichedColumns,
      sample_rows: sampleRows,
    };
  }

  /**
   * Discovers all Component Cards on the active workspace view.
   */
  function discoverComponentCards() {
    const rawCandidates = Array.from(
      document.querySelectorAll("esp-grid-container, esp-card-component, .grid-card, .card-container")
    ).filter(isComponentHostVisible);

    const topLevelCards = rawCandidates.filter((cand) => {
      return !rawCandidates.some((other) => other !== cand && other.contains(cand));
    });

    return topLevelCards.map((cardEl, idx) => {
      const uid = ensureSealUid(cardEl);
      // Extract clean card title without concatenating "Columns" button text
      const titleCandidates = Array.from(
        cardEl.querySelectorAll(
          ".header-title, .card-title, .title, h1, h2, h3, h4, h5, .card-header span, .header-container span"
        )
      ).filter((el) => {
        if (!isVisible(el)) return false;
        if (el.closest("button, .ag-header, .ag-root-wrapper, esp-multiselect-dropdown")) return false;
        const t = cleanText(el);
        return t.length >= 2 && t.toLowerCase() !== "columns";
      });

      const title =
        titleCandidates.length > 0 ? cleanText(titleCandidates[0]) : `Component_Card_${idx + 1}`;
      const hasGrid = Boolean(cardEl.querySelector(".ag-root-wrapper, .ag-header"));
      const hasChart = Boolean(cardEl.querySelector("ag-charts-angular, canvas, svg.ag-charts-canvas"));

      return {
        card_uid: uid,
        title: title,
        tag: (cardEl.tagName || "").toLowerCase(),
        has_grid: hasGrid,
        has_chart: hasChart,
        bbox: computeVisualCardBounds(cardEl),
      };
    });
  }

  /**
   * Feature-Blind Atomic Scene-Graph Discovery inside a single Component Card.
   * Decomposes `TOP_BAR`, `COLUMN_HEADERS`, `DATA_ROWS`, and `BOTTOM_BAR` with visual coordinate deduplication.
   */
  function discoverAtomicSceneGraph(cardUid) {
    const cardEl = document.querySelector(`[data-seal-uid="${cardUid}"]`);
    if (!cardEl || !isComponentHostVisible(cardEl)) {
      return {
        regions: { TOP_BAR: [], COLUMN_HEADERS: [], DATA_ROWS: [], BOTTOM_BAR: [] },
        bottom_bar_text: "",
        sample_data_table: { visible_row_count: 0, columns: [], sample_rows: [] },
      };
    }

    const cardBounds = computeVisualCardBounds(cardEl);
    const regions = {
      TOP_BAR: [],
      COLUMN_HEADERS: [],
      DATA_ROWS: [],
      BOTTOM_BAR: [],
    };

    const claimedCenters = [];
    const isCenterClaimed = (bbox, minDist) => {
      if (bbox.width < 2 || bbox.height < 2) return true;
      return claimedCenters.some(
        (pt) => Math.hypot(pt.cx - bbox.cx, pt.cy - bbox.cy) < (minDist || 10)
      );
    };
    const claimCenter = (bbox) => {
      claimedCenters.push({ cx: bbox.cx, cy: bbox.cy });
    };

    // 1. TOP_BAR: Card header / toolbar controls ( strictly outside .ag-root-wrapper )
    const topBarSelector = [
      "button",
      "span[class*='zeb-']",
      "i[class*='zeb-']",
      ".dropdown-toggle",
      "select",
      "input:not([type='hidden'])",
      "[role='button']",
      "[role='combobox']",
    ].join(", ");

    Array.from(cardEl.querySelectorAll(topBarSelector)).forEach((el) => {
      if (!isVisible(el)) return;
      if (el.closest(".ag-root-wrapper, .ag-header, .ag-body-viewport, .ag-paging-panel, .pagination-container, esp-pagination")) {
        return;
      }
      const r = bboxOf(el);
      if (r.y - cardBounds.y > 130 && cardEl.querySelector(".ag-root-wrapper")) return;
      if (isCenterClaimed(r, 12)) return;

      const desc = buildTargetDescriptor(el, "TOP_BAR");
      if (!desc.label && !desc.glyph) return;
      claimCenter(r);
      regions.TOP_BAR.push(desc);
    });

    // 2. COLUMN_HEADERS: Decompose each visible column header into (a) Sortable Header Label and (b) Filter Trigger Icon
    const headerCells = Array.from(cardEl.querySelectorAll(".ag-header-cell")).filter(isVisible);
    headerCells.sort((a, b) => a.getBoundingClientRect().left - b.getBoundingClientRect().left);

    headerCells.forEach((hCell) => {
      const headerUid = ensureSealUid(hCell);
      const colId = hCell.getAttribute("col-id") || "";
      const labelEl = hCell.querySelector(".ag-header-cell-label, .ag-header-cell-text") || hCell;
      const colName = cleanText(labelEl);
      if (!colName) return;

      const labelDesc = buildTargetDescriptor(labelEl, "COLUMN_HEADERS", {
        column_name: colName,
        col_id: colId,
        parent_header_uid: headerUid,
        sub_role: "HEADER_SORT_LABEL",
      });
      labelDesc.label = colName;
      labelDesc.semantic_key = `COLUMN_HEADERS::HEADER_SORT_LABEL::${colName}`;
      regions.COLUMN_HEADERS.push(labelDesc);

      // Filter trigger icon inside this header cell (even if opacity=0 until hover)
      const filterIcon = hCell.querySelector(
        ".ag-header-icon.ag-header-cell-filter-button, [ref='eFilterButton'], .filter-icon, span[class*='filter']"
      );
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
          semantic_key: `COLUMN_HEADERS::COLUMN_FILTER_TRIGGER::${colName}`,
        });
      }
    });

    // 3. DATA_ROWS: Atomic Hit-Target Decomposition on Row 0 (First visible row's pinned-left / anchor cell)
    const firstRowCells = Array.from(
      cardEl.querySelectorAll(".ag-pinned-left-cols-container .ag-cell, .ag-center-cols-container .ag-cell")
    ).filter(isVisible);

    if (firstRowCells.length > 0) {
      firstRowCells.sort((a, b) => {
        const ra = a.getBoundingClientRect();
        const rb = b.getBoundingClientRect();
        if (Math.abs(ra.top - rb.top) > 10) return ra.top - rb.top;
        return ra.left - rb.left;
      });
      const anchorCell = firstRowCells[0];
      // Decompose distinct interactive children inside the anchor cell left-to-right
      const innerTargets = Array.from(
        anchorCell.querySelectorAll(
          ".ag-group-expanded, .ag-group-contracted, span[class*='chevron'], i[class*='chevron'], input[type='radio'], input[type='checkbox'], .ag-selection-checkbox, .ag-radio-button, esp-multiselect-dropdown, .dropdown-toggle, select"
        )
      ).filter(isVisible);

      innerTargets.sort((a, b) => a.getBoundingClientRect().left - b.getBoundingClientRect().left);
      innerTargets.forEach((subEl, sIdx) => {
        const r = bboxOf(subEl);
        if (isCenterClaimed(r, 8)) return;
        claimCenter(r);
        const subDesc = buildTargetDescriptor(subEl, "DATA_ROWS", {
          row_index: 0,
          sub_index: sIdx,
          sub_role: "ROW_CELL_SUBTARGET",
        });
        regions.DATA_ROWS.push(subDesc);
      });

      // Also expose the primary text label of Row 0 for selection / right-click context menu
      const textTarget =
        anchorCell.querySelector(".ag-group-value, .cell-value") || anchorCell;
      const anchorText = cleanText(textTarget);
      if (anchorText) {
        const aDesc = buildTargetDescriptor(textTarget, "DATA_ROWS", {
          row_index: 0,
          sub_role: "ROW_PRIMARY_ANCHOR_TEXT",
        });
        aDesc.label = anchorText;
        aDesc.semantic_key = `DATA_ROWS::ROW_PRIMARY_ANCHOR_TEXT::0`;
        regions.DATA_ROWS.push(aDesc);
      }
    }

    // 4. BOTTOM_BAR: Footer / Pagination / Page-Size region
    const footerContainers = Array.from(
      cardEl.querySelectorAll(
        ".ag-paging-panel, .pagination-container, esp-pagination, .card-footer, .grid-footer, .footer-container"
      )
    ).filter(isVisible);

    // Also include elements near the bottom of a grid card if not inside .ag-body-viewport
    let bottomBarTextParts = [];
    footerContainers.forEach((fc) => {
      const t = cleanText(fc);
      if (t && !bottomBarTextParts.includes(t)) bottomBarTextParts.push(t);
      const fTargets = Array.from(
        fc.querySelectorAll(
          "button, a, select, input, li, .dropdown-toggle, esp-multiselect-dropdown, [role='button'], [role='combobox'], span[class*='zeb-']"
        )
      ).filter(isVisible);

      fTargets.forEach((el) => {
        const r = bboxOf(el);
        if (isCenterClaimed(r, 8)) return;
        const desc = buildTargetDescriptor(el, "BOTTOM_BAR");
        if (!desc.label && !desc.glyph && desc.kind !== "TEXT_INPUT") return;
        claimCenter(r);
        regions.BOTTOM_BAR.push(desc);
      });
    });

    const sampleTable = extractSampleDataTable(cardEl);

    return {
      regions: regions,
      bottom_bar_text: bottomBarTextParts.join(" | "),
      sample_data_table: sampleTable,
    };
  }

  /**
   * Captures the complete DOM + Floating Overlay + Card Scene Snapshot before or after an atomic action.
   */
  function snapshotDOMState(cardUid) {
    const cardEl = cardUid ? document.querySelector(`[data-seal-uid="${cardUid}"]`) : null;
    const scene = cardUid ? discoverAtomicSceneGraph(cardUid) : null;

    // Flatten card controls map by uid
    const cardControlsMap = {};
    if (scene && scene.regions) {
      Object.values(scene.regions).forEach((list) => {
        list.forEach((ctrl) => {
          cardControlsMap[ctrl.uid] = ctrl;
        });
      });
    }

    // Scan floating overlays / popovers / menus / filter modals anywhere in document.body
    const overlayCandidates = Array.from(
      document.body.querySelectorAll(
        [
          ".ag-menu input",
          ".ag-menu select",
          ".ag-menu button",
          ".ag-menu .ag-picker-field-wrapper",
          ".ag-menu .ag-radio-button",
          ".ag-menu [role='option']",
          ".ag-menu [role='menuitem']",
          ".ag-menu .ag-menu-option",
          ".ag-column-select input",
          ".ag-column-select .ag-virtual-list-item",
          ".ag-Popup input",
          ".ag-Popup button",
          ".ag-Popup .ag-picker-field-wrapper",
          ".ag-Popup .ag-radio-button",
          ".ag-Popup [role='option']",
          ".dropdown-options .dropdown-option",
          ".dropdown-options input",
          ".dropdown-menu .dropdown-item",
          ".cdk-overlay-container button",
          ".cdk-overlay-container input",
          ".cdk-overlay-container [role='option']",
          ".cdk-overlay-container [role='menuitem']",
        ].join(", ")
      )
    ).filter(isVisible);

    const overlayControlsMap = {};
    const claimedOverlayCenters = [];
    overlayCandidates.forEach((el) => {
      // If it's a nested input inside .ag-radio-button or .ag-virtual-list-item, prefer the outer wrapper so label is preserved
      const radioParent = el.closest(".ag-radio-button");
      const targetEl = radioParent && isVisible(radioParent) ? radioParent : el;
      const r = bboxOf(targetEl);
      if (claimedOverlayCenters.some((p) => Math.hypot(p.cx - r.cx, p.cy - r.cy) < 6)) {
        return;
      }
      claimedOverlayCenters.push({ cx: r.cx, cy: r.cy });
      const desc = buildTargetDescriptor(targetEl, "FLOATING_OVERLAY");
      overlayControlsMap[desc.uid] = desc;
    });

    const firstRowText =
      scene &&
      scene.sample_data_table &&
      scene.sample_data_table.sample_rows &&
      scene.sample_data_table.sample_rows.length > 0
        ? JSON.stringify(scene.sample_data_table.sample_rows[0])
        : "";

    return {
      url: window.location.href,
      card_bounds: cardEl ? computeVisualCardBounds(cardEl) : null,
      card_controls_map: cardControlsMap,
      overlay_controls_map: overlayControlsMap,
      visible_row_count:
        scene && scene.sample_data_table ? scene.sample_data_table.visible_row_count : 0,
      column_count:
        scene && scene.sample_data_table ? scene.sample_data_table.columns.length : 0,
      sample_rows:
        scene && scene.sample_data_table ? scene.sample_data_table.sample_rows : [],
      columns_meta:
        scene && scene.sample_data_table ? scene.sample_data_table.columns : [],
      bottom_bar_text: scene ? scene.bottom_bar_text : "",
      first_row_signature: firstRowText,
    };
  }

  /**
   * Computes the Universal DOMDelta between two snapshots.
   */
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

    // Card-level control mutations & newly mounted card controls (e.g. Fullscreen closer, Multi-select Reset/Apply)
    const bCardMap = (beforeSnap && beforeSnap.card_controls_map) || {};
    const aCardMap = (afterSnap && afterSnap.card_controls_map) || {};

    const newlyMountedCardControls = [];
    const mutatedCardControls = [];

    Object.keys(aCardMap).forEach((uid) => {
      const aCtrl = aCardMap[uid];
      const bCtrl = bCardMap[uid];
      if (!bCtrl) {
        newlyMountedCardControls.push(aCtrl);
      } else if (bCtrl.glyph !== aCtrl.glyph || bCtrl.checked !== aCtrl.checked) {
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

    // Prioritize self-toggle (IN_PLACE_GLYPH_SWAP on clickedUid) before any newly mounted control
    const restorerCandidates = [];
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

    const bBounds = (beforeSnap && beforeSnap.card_bounds) || { x: 0, y: 0, width: 0, height: 0 };
    const aBounds = (afterSnap && afterSnap.card_bounds) || { x: 0, y: 0, width: 0, height: 0 };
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
        if (ctrl.label) byKind.options.push(ctrl.label);
        if (ctrl.checked !== undefined && ctrl.tag.includes("item")) byKind.checkboxes += 1;
      } else if (ctrl.kind === "CHECKBOX") {
        byKind.checkboxes += 1;
        if (ctrl.label) byKind.options.push(ctrl.label);
      } else if (ctrl.kind === "DROPDOWN_TRIGGER") {
        byKind.dropdowns.push(ctrl.label || ctrl.value || ctrl.uid);
      } else if (ctrl.kind === "TEXT_INPUT") {
        byKind.inputs.push(ctrl.label || ctrl.uid);
      } else if (ctrl.kind === "RADIO") {
        byKind.radios.push(ctrl.label || ctrl.uid);
      } else {
        if (ctrl.label || ctrl.glyph) byKind.buttons_and_icons.push(ctrl.label || ctrl.glyph);
      }
    });

    mutatedCardControls.forEach((m) => {
      if (m.before_glyph !== m.after_glyph) {
        byKind.buttons_and_icons.push(`${m.before_glyph}->${m.after_glyph}`);
      }
    });
    newlyMountedCardControls.forEach((nm) => {
      if (nm.label || nm.glyph) byKind.buttons_and_icons.push(nm.label || nm.glyph);
    });

    const majorCardShift =
      Math.abs(widthDelta) > 60 ||
      Math.abs(heightDelta) > 60 ||
      restorerCandidates.length > 0 ||
      sortChanges.length > 0 ||
      (beforeSnap &&
        afterSnap &&
        (beforeSnap.visible_row_count !== afterSnap.visible_row_count ||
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
    if (r.width < 2 || r.height < 2) return null;
    return r;
  }

  return {
    discoverComponentCards: discoverComponentCards,
    discoverAtomicSceneGraph: discoverAtomicSceneGraph,
    snapshotDOMState: snapshotDOMState,
    diffDOMStates: diffDOMStates,
    inspectActiveHoverTooltip: inspectActiveHoverTooltip,
    resolveLiveElementCenter: resolveLiveElementCenter,
  };
})();