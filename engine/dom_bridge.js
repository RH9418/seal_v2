// engine/dom_bridge.js
window.__AgentExplorer = (() => {
  const OVERLAY_ID = '__agent_som_overlay__';
  let nodeUidCounter = 1;
  const exploredStructuralSignatures = new Set();

  function tagAndGetUid(el) {
    if (!el || el.nodeType !== 1) return null;
    if (!el.hasAttribute('data-agent-uid')) {
      el.setAttribute('data-agent-uid', `uid_${nodeUidCounter++}`);
    }
    return el.getAttribute('data-agent-uid');
  }

  function clampRect(rect) {
    const vw = Math.max(300, window.innerWidth || 1440);
    const vh = Math.max(300, window.innerHeight || 900);
    const x = Math.max(0, Math.min(vw - 20, Math.round(rect.left ?? rect.x ?? 0)));
    const y = Math.max(0, Math.min(vh - 20, Math.round(rect.top ?? rect.y ?? 0)));
    const w = Math.max(16, Math.min(vw - x, Math.round(rect.width || 20)));
    const h = Math.max(16, Math.min(vh - y, Math.round(rect.height || 20)));
    return { x, y, width: w, height: h };
  }

  function isElementVisible(el) {
    if (!el || el.nodeType !== 1 || el.id === OVERLAY_ID) return false;
    const style = window.getComputedStyle(el);
    if (style.display === 'none' || style.visibility === 'hidden' || parseFloat(style.opacity) === 0) {
      return false;
    }
    const r = el.getBoundingClientRect();
    return r.width >= 6 && r.height >= 6;
  }

  // Strictly extracts ONLY true leaf text (never concatenating multi-child wrapper innerText)
  function getCleanLeafText(el) {
    if (!el || el.nodeType !== 1) return '';

    let direct = '';
    for (const ch of Array.from(el.childNodes || [])) {
      if (ch.nodeType === 3 && ch.textContent.trim()) {
        direct += ch.textContent.trim() + ' ';
      }
    }
    direct = direct.trim();
    if (direct) return direct.slice(0, 75);

    const attrLabel =
      el.value ||
      el.getAttribute('placeholder') ||
      el.getAttribute('aria-label') ||
      el.getAttribute('title') ||
      '';
    if (String(attrLabel).trim()) return String(attrLabel).trim().slice(0, 75);

    if (el.children.length === 0 || (el.children.length === 1 && el.children[0].children.length === 0)) {
      const inner = (el.innerText || '').trim().replace(/\s+/g, ' ');
      if (inner.length > 0 && inner.length <= 55) return inner;
    }
    return '';
  }

  function computeStructuralCss(el) {
    const path = [];
    let curr = el;
    while (curr && curr !== document.body && path.length < 6) {
      let s = curr.tagName.toLowerCase();
      const classes = Array.from(curr.classList || [])
        .filter(c => !/\d+/.test(c))
        .slice(0, 2);
      if (classes.length) s += '.' + classes.join('.');
      if (curr.parentElement) {
        const sameTagSiblings = Array.from(curr.parentElement.children).filter(c => c.tagName === curr.tagName);
        if (sameTagSiblings.length > 1) {
          s += `:nth-of-type(${sameTagSiblings.indexOf(curr) + 1})`;
        }
      }
      path.unshift(s);
      curr = curr.parentElement;
    }
    return path.join(' > ') || el.tagName.toLowerCase();
  }

  function buildLocatorBundle(el, cleanText) {
    const custom_attributes = [];
    for (const a of Array.from(el.attributes || [])) {
      const n = a.name;
      const v = a.value;
      if (!v || v.length > 90 || ['class', 'style', 'id', 'data-agent-uid', 'data-agent-explored-container', 'tabindex'].includes(n.toLowerCase())) continue;
      try {
        custom_attributes.push(`${el.tagName.toLowerCase()}[${n}="${CSS.escape(v)}"]`);
      } catch (e) {}
    }

    let text_anchored_xpath = null;
    if (cleanText && cleanText.length > 1 && !cleanText.startsWith('<')) {
      text_anchored_xpath = `//${el.tagName.toLowerCase()}[contains(normalize-space(.), "${cleanText.slice(0, 40).replace(/"/g, '\\"')}")]`;
    }

    return {
      custom_attributes: custom_attributes.slice(0, 5),
      text_anchored_xpath,
      structural_css: computeStructuralCss(el),
      bounding_box: clampRect(el.getBoundingClientRect())
    };
  }

  function isPageVisiblyBusy() {
    try {
      const animations = document.getAnimations ? document.getAnimations() : [];
      for (const anim of animations) {
        const effect = anim.effect;
        if (effect && effect.target && effect.getTiming().iterations === Infinity) {
          const r = effect.target.getBoundingClientRect();
          if (r.width > 8 && r.height > 8 && r.top > 0 && r.left > 0) return true;
        }
      }
    } catch (e) {}
    return false;
  }

  function countInteractiveDescendants(rootEl) {
    if (!rootEl || rootEl.nodeType !== 1) return 0;
    let count = 0;
    rootEl.querySelectorAll('*').forEach(el => {
      if (!isElementVisible(el)) return;
      const style = window.getComputedStyle(el);
      const role = (el.getAttribute('role') || '').toLowerCase();
      if (
        ['BUTTON', 'A', 'INPUT', 'SELECT', 'TEXTAREA', 'SUMMARY', 'OPTION'].includes(el.tagName) ||
        ['button', 'menuitem', 'option', 'tab', 'checkbox', 'radio', 'treeitem', 'combobox', 'textbox'].includes(role) ||
        style.cursor === 'pointer' ||
        el.hasAttribute('ng-click') ||
        el.hasAttribute('aria-expanded')
      ) {
        count++;
      }
    });
    return count;
  }

  function resolveSemanticContainerRoot(seedUid, verbatimLabel, fallbackStructuralCss = null) {
    let seedEl = seedUid ? document.querySelector(`[data-agent-uid="${seedUid}"]`) : null;

    if (!seedEl && verbatimLabel) {
      const targetLower = verbatimLabel.trim().toLowerCase();
      document.querySelectorAll('*').forEach(cand => {
        if (seedEl || !isElementVisible(cand)) return;
        if (getCleanLeafText(cand).toLowerCase() === targetLower) {
          seedEl = cand;
        }
      });
    }
    if (!seedEl && fallbackStructuralCss) {
      try {
        seedEl = document.querySelector(fallbackStructuralCss);
      } catch (e) {}
    }
    if (!seedEl) return null;

    let curr = seedEl;
    let bestContainer = seedEl;

    while (curr && curr !== document.body && curr !== document.documentElement) {
      const r = curr.getBoundingClientRect();
      if (r.width > window.innerWidth * 0.65 && r.height > window.innerHeight * 0.65) {
        break;
      }

      const interactiveCount = countInteractiveDescendants(curr);
      if (interactiveCount >= 4 && r.height >= 120) {
        bestContainer = curr;
        if (interactiveCount >= 6 && r.height >= 260) break;
      }
      curr = curr.parentElement;
    }

    return tagAndGetUid(bestContainer);
  }

  function markContainerExplored(containerUid) {
    const el = document.querySelector(`[data-agent-uid="${containerUid}"]`);
    if (!el || el === document.body) return null;
    el.setAttribute('data-agent-explored-container', 'true');
    const sig = computeStructuralCss(el);
    exploredStructuralSignatures.add(sig);
    return sig;
  }

  function isElementAlreadyExploredContainer(el, knownSignatures = []) {
    if (!el || el === document.body) return false;
    const sigSet = new Set([...exploredStructuralSignatures, ...(knownSignatures || [])]);

    let curr = el;
    while (curr && curr !== document.body) {
      if (curr.getAttribute('data-agent-explored-container') === 'true') return true;
      if (sigSet.has(computeStructuralCss(curr))) return true;
      curr = curr.parentElement;
    }
    return false;
  }

  function compressHomogeneousEquivalenceClasses(rawControls) {
    const groups = new Map();
    const compressedControls = [];
    const collectionSummaries = [];

    for (const ctrl of rawControls) {
      const parentTemplate = (ctrl.locators?.structural_css || ctrl.tag)
        .replace(/:nth-of-type\(\d+\)$/i, '');
      const eqKey = `${parentTemplate}|${ctrl.tag}|${ctrl.role}|${ctrl.input_type}`;

      if (!groups.has(eqKey)) {
        groups.set(eqKey, []);
      }
      groups.get(eqKey).push(ctrl);
    }

    for (const [eqKey, members] of groups.entries()) {
      const sampleTag = members[0]?.tag || '';
      const sampleRole = members[0]?.role || '';
      const sampleInputType = members[0]?.input_type || '';
      const sampleCss = (members[0]?.locators?.structural_css || '').toLowerCase();

      const isNavigationOrTab =
        sampleRole === 'tab' ||
        sampleCss.includes('nav') ||
        sampleCss.includes('tab') ||
        sampleCss.includes('header');

      const isDataRowOrOption =
        ['checkbox', 'radio'].includes(sampleInputType) ||
        ['checkbox', 'radio', 'option', 'gridcell', 'row'].includes(sampleRole) ||
        ['td', 'tr', 'option'].includes(sampleTag) ||
        sampleCss.includes('ag-cell') ||
        sampleCss.includes('ag-row');

      const foldThreshold = isDataRowOrOption ? 6 : 16;
      if (isNavigationOrTab || members.length < foldThreshold) {
        compressedControls.push(...members);
        continue;
      }

      const specialItems = members.filter(m =>
        /^(select all|all|clear all|reset|apply|apply filters)$/i.test(m.verbatim_text.trim())
      );
      const regularItems = members.filter(m => !specialItems.includes(m));

      const keptSamples = [
        ...specialItems.slice(0, 1),
        ...regularItems.slice(0, 2)
      ];

      keptSamples.forEach((sample, idx) => {
        sample.equivalence_class_info = {
          is_representative_sample: true,
          sample_index: idx + 1,
          total_siblings_in_collection: members.length,
          all_member_labels_sample: members.slice(0, 15).map(m => m.verbatim_text)
        };
        compressedControls.push(sample);
      });

      collectionSummaries.push({
        template_signature: eqKey,
        total_cardinality: members.length,
        kept_representative_uids: keptSamples.map(s => s.uid),
        sample_labels: members.slice(0, 15).map(m => m.verbatim_text)
      });
    }

    return {
      controls: compressedControls,
      collections_compressed: collectionSummaries
    };
  }

  function triggerInteractiveRowFallback(uid) {
    const el = document.querySelector(`[data-agent-uid="${uid}"]`);
    if (!el) return { clicked: false };

    let row = el;
    for (let i = 0; i < 3 && row && row.parentElement && row.parentElement !== document.body; i++) {
      const r = row.parentElement.getBoundingClientRect();
      if (r.height <= 68 && r.width >= 80) {
        row = row.parentElement;
      } else {
        break;
      }
    }

    const toggleCand = row.querySelector(
      '[ng-click], [aria-expanded], [uib-accordion-header], button, .caret, [class*="chevron"], [class*="plus"], [class*="expand"], [class*="icon"], i, svg'
    );
    const target = toggleCand || row;
    try {
      target.click();
      return {
        clicked: true,
        target_uid: tagAndGetUid(target),
        target_tag: target.tagName.toLowerCase(),
        bbox: clampRect(target.getBoundingClientRect())
      };
    } catch (e) {
      return { clicked: false };
    }
  }

  /**
   * DYNAMIC GRID & HIDDEN-BEHAVIOR INTROSPECTOR:
   * Inspects the live DOM inside `containerUid` to deterministically locate buttonless & hidden
   * grid mechanics:
   *   1. Representative Text & Numeric Column Headers (for buttonless header sorting & hover-revealed filter icons)
   *   2. Column Filter Icon inside headers (even if opacity:0 until hovered!)
   *   3. `Columns` chooser button & `Multi Select` toggle
   *   4. Hierarchy Tree Expand Chevrons (`>` / `.ag-group-contracted`) & Breadcrumb trail links
   *   5. 1 Locked/Read-Only cell vs. 1 Editable/Override cell
   *   6. Pagination controls (`Page Size`, `Next Page`)
   */
  function inspectGridHiddenTargets(containerUid) {
    const rootEl = (containerUid && containerUid !== 'document.body')
      ? document.querySelector(`[data-agent-uid="${containerUid}"]`) || document.body
      : document.body;

    const result = {
      has_grid: false,
      text_col_header: null,
      numeric_col_header: null,
      columns_chooser_btn: null,
      multi_select_toggle: null,
      tree_expand_chevron: null,
      breadcrumb_items: [],
      row_selection_control: null,
      locked_cell_sample: null,
      editable_cell_sample: null,
      next_page_btn: null,
      page_size_control: null
    };

    // 1. Inspect Column Headers & Hidden/Hover Filter Icons
    const headerEls = Array.from(rootEl.querySelectorAll('[role="columnheader"], .ag-header-cell, th')).filter(isElementVisible);
    if (headerEls.length >= 2) {
      result.has_grid = true;
    }

    headerEls.forEach((hEl, idx) => {
      const hText = (hEl.innerText || '').trim().replace(/\s+/g, ' ').slice(0, 50);
      if (!hText) return;
      const hUid = tagAndGetUid(hEl);
      const colId = hEl.getAttribute('col-id') || hEl.getAttribute('data-field') || '';

      // Locate filter/menu icon inside the header (even if currently hidden until hover!)
      const filterIconEl = hEl.querySelector(
        '.ag-header-cell-menu-button, .ag-floating-filter-button, [class*="filter"], [class*="menu"], .ag-icon-filter, .ag-icon-menu, i, svg'
      );
      const filterIconUid = filterIconEl ? tagAndGetUid(filterIconEl) : null;

      // Label element to click for sorting
      const labelEl = hEl.querySelector('.ag-header-cell-label, .ag-header-cell-text, span') || hEl;
      const sortClickUid = tagAndGetUid(labelEl);

      const headerInfo = {
        header_uid: hUid,
        sort_click_uid: sortClickUid,
        filter_icon_uid: filterIconUid,
        verbatim_header: hText,
        col_id: colId,
        locators: buildLocatorBundle(labelEl, hText),
        filter_icon_locators: filterIconEl ? buildLocatorBundle(filterIconEl, '') : null
      };

      const isNumericLike = /bias|wape|stability|count|demand|yoy|forecast|override|total|r4w|r12w|r26w|r52w|\d{4}-\d{2}-\d{2}/i.test(hText);
      if (!isNumericLike && !result.text_col_header && idx === 0) {
        result.text_col_header = headerInfo;
      } else if (isNumericLike && !result.numeric_col_header) {
        result.numeric_col_header = headerInfo;
      }
    });

    if (!result.text_col_header && headerEls.length > 0) {
      const h0 = headerEls[0];
      const t0 = (h0.innerText || '').trim().replace(/\s+/g, ' ').slice(0, 50);
      result.text_col_header = {
        header_uid: tagAndGetUid(h0),
        sort_click_uid: tagAndGetUid(h0),
        filter_icon_uid: null,
        verbatim_header: t0,
        col_id: h0.getAttribute('col-id') || '',
        locators: buildLocatorBundle(h0, t0)
      };
    }

    // 2. Locate Toolbar Controls: `Columns` chooser & `Multi Select` toggle
    rootEl.querySelectorAll('button, a, span, div, label, [role="button"]').forEach(el => {
      if (!isElementVisible(el)) return;
      const txt = getCleanLeafText(el);
      if (!txt) return;
      if (/^columns$/i.test(txt) && !result.columns_chooser_btn) {
        result.columns_chooser_btn = {
          uid: tagAndGetUid(el),
          label: txt,
          locators: buildLocatorBundle(el, txt)
        };
      }
      if (/^multi\s*select$/i.test(txt) && !result.multi_select_toggle) {
        const parentRow = el.parentElement || el;
        const switchEl = parentRow.querySelector('input[type="checkbox"], [role="switch"], [class*="switch"], [class*="toggle"]') || el;
        result.multi_select_toggle = {
          uid: tagAndGetUid(switchEl),
          label: 'Multi Select',
          locators: buildLocatorBundle(switchEl, txt)
        };
      }
    });

    // 3. Locate Tree Expand Chevrons (`>` / `.ag-group-contracted`) for Drill-Down
    const chevronCandidates = rootEl.querySelectorAll(
      '.ag-group-contracted, [class*="group-contracted"], [class*="tree-expander"], [aria-expanded="false"], [class*="chevron-right"], [class*="plus"]'
    );
    for (const ch of Array.from(chevronCandidates)) {
      if (!isElementVisible(ch)) continue;
      const rowEl = ch.closest('[role="row"], .ag-row, tr');
      const rowText = rowEl ? (rowEl.innerText || '').trim().replace(/\s+/g, ' ').slice(0, 50) : 'Parent Node';
      result.tree_expand_chevron = {
        uid: tagAndGetUid(ch),
        row_label: rowText,
        locators: buildLocatorBundle(ch, '')
      };
      break;
    }

    // 4. Locate Breadcrumb Trail links (for Drill-Up)
    const crumbContainers = rootEl.querySelectorAll('[class*="breadcrumb"], [class*="crumb"], nav[aria-label*="breadcrumb"]');
    crumbContainers.forEach(cc => {
      cc.querySelectorAll('a, span, li, button').forEach(cItem => {
        if (!isElementVisible(cItem)) return;
        const cTxt = getCleanLeafText(cItem);
        if (cTxt && cTxt !== '/' && cTxt !== '>' && result.breadcrumb_items.length < 5) {
          result.breadcrumb_items.push({
            uid: tagAndGetUid(cItem),
            label: cTxt,
            locators: buildLocatorBundle(cItem, cTxt)
          });
        }
      });
    });

    // 5. Locate Row Radio / Checkbox & Locked vs. Editable Override Cells
    const cellEls = Array.from(rootEl.querySelectorAll('[role="gridcell"], .ag-cell, td')).filter(isElementVisible);
    for (const cell of cellEls) {
      if (!result.row_selection_control) {
        const selInput = cell.querySelector('input[type="radio"], input[type="checkbox"], [role="radio"], [role="checkbox"], .ag-selection-checkbox');
        if (selInput && isElementVisible(selInput)) {
          result.row_selection_control = {
            uid: tagAndGetUid(selInput),
            label: 'Row Selection Radio/Checkbox',
            locators: buildLocatorBundle(selInput, '')
          };
        }
      }

      const style = window.getComputedStyle(cell);
      const bg = style.backgroundColor || '';
      const cls = String(cell.className || '').toLowerCase();
      const valTxt = (cell.innerText || '').trim();
      const hasNumber = /^\d[\d,.\s]*$/.test(valTxt);

      // Detect Light-Blue / Editable Forecast Override cell vs. Greyed-Out / Locked Historical cell
      const isEditableBlue =
        cls.includes('editable') ||
        cls.includes('override') ||
        // Light blue RGB tint check (blue channel > red channel + 15)
        (() => {
          const m = bg.match(/rgba?\((\d+),\s*(\d+),\s*(\d+)/);
          if (!m) return false;
          const [_, r, g, b] = m.map(Number);
          return b > r + 12 && b > 200 && r < 245;
        })();

      const isLockedGrey =
        cls.includes('readonly') ||
        cls.includes('disabled') ||
        cls.includes('locked') ||
        (() => {
          const m = bg.match(/rgba?\((\d+),\s*(\d+),\s*(\d+)/);
          if (!m) return false;
          const [_, r, g, b] = m.map(Number);
          return Math.abs(r - b) <= 6 && r >= 210 && r <= 246;
        })();

      if (isEditableBlue && hasNumber && !result.editable_cell_sample) {
        result.editable_cell_sample = {
          uid: tagAndGetUid(cell),
          current_value: valTxt,
          col_id: cell.getAttribute('col-id') || '',
          locators: buildLocatorBundle(cell, valTxt)
        };
      } else if (isLockedGrey && !result.locked_cell_sample) {
        result.locked_cell_sample = {
          uid: tagAndGetUid(cell),
          current_value: valTxt,
          col_id: cell.getAttribute('col-id') || '',
          locators: buildLocatorBundle(cell, valTxt)
        };
      }
    }

    // 6. Locate Pagination Controls (`Next Page` and `Page Size`)
    rootEl.querySelectorAll('button, a, span, div, select, [role="button"]').forEach(el => {
      if (!isElementVisible(el)) return;
      const aria = (el.getAttribute('aria-label') || el.getAttribute('title') || '').toLowerCase();
      const cls = String(el.className || '').toLowerCase();
      const txt = getCleanLeafText(el);

      if (!result.next_page_btn && (aria.includes('next page') || cls.includes('ag-paging-button') || txt === '>' || txt === 'Next')) {
        if (!el.hasAttribute('disabled') && !cls.includes('disabled')) {
          result.next_page_btn = {
            uid: tagAndGetUid(el),
            label: 'Next Page',
            locators: buildLocatorBundle(el, txt)
          };
        }
      }
      if (!result.page_size_control && /page\s*size/i.test(txt)) {
        const parent = el.parentElement || el;
        const dropdown = parent.querySelector('select, [role="combobox"], [class*="select"], [class*="dropdown"], button') || el;
        result.page_size_control = {
          uid: tagAndGetUid(dropdown),
          label: 'Page Size',
          locators: buildLocatorBundle(dropdown, '')
        };
      }
    });

    return result;
  }

  function queryContainerSubtree(containerUid, maxElements = 140, drawBadges = true, applyEquivalenceCompression = false) {
    if (drawBadges) clearOverlay();
    let containerEl = (!containerUid || containerUid === 'document.body')
      ? document.body
      : document.querySelector(`[data-agent-uid="${containerUid}"]`);

    if (!containerEl) return [];

    if (containerEl !== document.body && containerEl.querySelectorAll('*').length < 3) {
      const promotedUid = resolveSemanticContainerRoot(containerUid, getCleanLeafText(containerEl));
      const promotedEl = document.querySelector(`[data-agent-uid="${promotedUid}"]`);
      if (promotedEl) {
        containerEl = promotedEl;
        containerUid = promotedUid;
      }
    }

    const containerRect = clampRect(containerEl.getBoundingClientRect());
    const overlay = drawBadges ? createOverlay() : null;
    if (overlay && containerEl !== document.body) {
      drawBox(overlay, containerRect, `Container [${containerUid}]`, '#16a34a', true);
    }

    const results = [];
    const seenRowLabels = new Set();
    const descendants = containerEl.querySelectorAll('*');

    descendants.forEach(el => {
      if (results.length >= maxElements * 3) return;
      if (!isElementVisible(el)) return;

      const r = el.getBoundingClientRect();
      if (r.width > containerRect.width * 0.95 && r.height > 95 && el.children.length > 2) return;

      const style = window.getComputedStyle(el);
      const parentStyle = el.parentElement ? window.getComputedStyle(el.parentElement) : null;
      const cleanText = getCleanLeafText(el);
      const role = (el.getAttribute('role') || '').toLowerCase();

      const isFormOrButton =
        ['BUTTON', 'A', 'INPUT', 'SELECT', 'TEXTAREA', 'SUMMARY', 'OPTION', 'LABEL'].includes(el.tagName) ||
        ['button', 'menuitem', 'option', 'tab', 'checkbox', 'radio', 'treeitem', 'columnheader', 'gridcell', 'combobox', 'textbox'].includes(role);

      const hasInteractiveAttr =
        el.hasAttribute('ng-click') ||
        el.hasAttribute('ng-change') ||
        el.hasAttribute('ng-model') ||
        el.hasAttribute('col-id') ||
        el.hasAttribute('aria-expanded') ||
        el.hasAttribute('aria-haspopup') ||
        (el.parentElement && (
          el.parentElement.hasAttribute('ng-click') ||
          el.parentElement.hasAttribute('aria-expanded')
        ));

      const isPointer =
        style.cursor === 'pointer' ||
        (parentStyle && parentStyle.cursor === 'pointer') ||
        el.tabIndex >= 0 ||
        hasInteractiveAttr;

      if (!cleanText && !isFormOrButton && !hasInteractiveAttr) return;
      if (!isPointer && !isFormOrButton && cleanText.length < 2) return;

      if (el.children.length > 0 && cleanText) {
        const childHasSameText = Array.from(el.children).some(c => (c.innerText || '').trim() === cleanText);
        if (childHasSameText && !isFormOrButton && !hasInteractiveAttr) return;
      }

      const label = cleanText || `<${el.tagName.toLowerCase()}>`;
      const rowKey = `${Math.round(r.top / 6)}_${Math.round(r.left / 12)}_${label.toLowerCase()}`;
      if (!label.startsWith('<') && seenRowLabels.has(rowKey)) return;
      seenRowLabels.add(rowKey);

      const uid = tagAndGetUid(el);
      const itemBox = clampRect(r);

      results.push({
        uid,
        container_uid: containerUid,
        tag: el.tagName.toLowerCase(),
        role,
        input_type: el.getAttribute('type') || '',
        current_value: el.value !== undefined ? String(el.value) : '',
        checked: Boolean(el.checked),
        verbatim_text: label,
        y_top: itemBox.y,
        x_left: itemBox.x,
        is_clickable: Boolean(isPointer || isFormOrButton || (cleanText.length >= 2 && r.height <= 48)),
        aria_expanded: el.getAttribute('aria-expanded'),
        locators: buildLocatorBundle(el, cleanText)
      });
    });

    results.sort((a, b) => (Math.abs(a.y_top - b.y_top) > 8 ? a.y_top - b.y_top : a.x_left - b.x_left));

    const finalItems = applyEquivalenceCompression
      ? compressHomogeneousEquivalenceClasses(results).controls.slice(0, maxElements)
      : results.slice(0, maxElements);

    if (overlay) {
      finalItems.forEach(it => {
        drawBox(overlay, it.locators.bounding_box, `${it.uid}:${it.verbatim_text.slice(0, 14)}`, '#2563eb', false);
      });
    }

    return finalItems;
  }

  async function scrollAndQueryContainerSubtree(containerUid, maxElements = 120) {
    const containerEl = (!containerUid || containerUid === 'document.body')
      ? document.body
      : document.querySelector(`[data-agent-uid="${containerUid}"]`);
    if (!containerEl) return [];

    const allDiscoveredItems = new Map();

    function collectPass() {
      const items = queryContainerSubtree(containerUid, maxElements * 2, false, false);
      items.forEach(it => {
        const key = `${it.tag}:${it.verbatim_text}:${Math.round(it.y_top / 12)}`;
        if (!allDiscoveredItems.has(key)) allDiscoveredItems.set(key, it);
      });
    }

    collectPass();

    const scrollContainers = [];
    const candidates = [containerEl, ...Array.from(containerEl.querySelectorAll('*'))];
    candidates.forEach(el => {
      if (!isElementVisible(el)) return;
      const r = el.getBoundingClientRect();
      if (r.width < 50 || r.height < 50) return;
      const s = window.getComputedStyle(el);
      const canHScroll = (s.overflowX === 'auto' || s.overflowX === 'scroll') && el.scrollWidth > el.clientWidth + 30;
      const canVScroll = (s.overflowY === 'auto' || s.overflowY === 'scroll') && el.scrollHeight > el.clientHeight + 30;
      if (canHScroll || canVScroll) scrollContainers.push({ el, canHScroll, canVScroll });
    });

    for (const sc of scrollContainers.slice(0, 2)) {
      if (sc.canHScroll) {
        const origLeft = sc.el.scrollLeft;
        const maxLeft = sc.el.scrollWidth - sc.el.clientWidth;
        const steps = Math.min(4, Math.ceil(maxLeft / 450));
        for (let i = 1; i <= steps; i++) {
          sc.el.scrollLeft = Math.min(maxLeft, i * 450);
          await new Promise(r => setTimeout(r, 110));
          collectPass();
        }
        sc.el.scrollLeft = origLeft;
        await new Promise(r => setTimeout(r, 80));
      }
      if (sc.canVScroll) {
        const origTop = sc.el.scrollTop;
        const maxTop = sc.el.scrollHeight - sc.el.clientHeight;
        const vSteps = Math.min(3, Math.ceil(maxTop / 350));
        for (let i = 1; i <= vSteps; i++) {
          sc.el.scrollTop = Math.min(maxTop, i * 350);
          await new Promise(r => setTimeout(r, 110));
          collectPass();
        }
        sc.el.scrollTop = origTop;
        await new Promise(r => setTimeout(r, 80));
      }
    }

    const rawList = Array.from(allDiscoveredItems.values());
    const compressed = compressHomogeneousEquivalenceClasses(rawList);
    return compressed.controls.slice(0, maxElements);
  }

  function captureStructuredDataSnapshot(containerUid = null, maxRows = 12) {
    const rootEl = (containerUid && containerUid !== 'document.body')
      ? document.querySelector(`[data-agent-uid="${containerUid}"]`) || document.body
      : document.body;

    const headerCols = [];
    const headerEls = rootEl.querySelectorAll('[role="columnheader"], .ag-header-cell, th');
    headerEls.forEach(h => {
      if (!isElementVisible(h)) return;
      const r = h.getBoundingClientRect();
      const colId = h.getAttribute('col-id') || h.getAttribute('data-field') || '';
      const text = (h.innerText || '').trim().replace(/\s+/g, ' ').slice(0, 60);
      if (text || colId) {
        headerCols.push({
          col_id: colId,
          header: text || colId,
          x_center: Math.round(r.left + r.width / 2)
        });
      }
    });

    function mapCellToHeader(cellEl) {
      const colId = cellEl.getAttribute('col-id') || cellEl.getAttribute('data-field') || '';
      if (colId) {
        const match = headerCols.find(h => h.col_id === colId);
        if (match) return match.header;
        return colId;
      }
      const r = cellEl.getBoundingClientRect();
      const cx = r.left + r.width / 2;
      let bestH = null;
      let bestDist = 45;
      headerCols.forEach(h => {
        const d = Math.abs(h.x_center - cx);
        if (d < bestDist) {
          bestDist = d;
          bestH = h.header;
        }
      });
      return bestH || `col_${Math.round(r.left)}`;
    }

    const rowMap = new Map();
    const rowEls = rootEl.querySelectorAll('[role="row"], .ag-row, tbody tr');
    rowEls.forEach(rowEl => {
      if (!isElementVisible(rowEl)) return;
      const cells = rowEl.querySelectorAll('[role="gridcell"], .ag-cell, td');
      if (cells.length === 0) return;

      const isFooter =
        rowEl.closest('.ag-floating-bottom') !== null ||
        rowEl.closest('tfoot') !== null ||
        (rowEl.className && String(rowEl.className).toLowerCase().includes('footer'));

      const rRect = rowEl.getBoundingClientRect();
      const rowKey = isFooter
        ? `FOOTER_${Math.round(rRect.top / 10)}`
        : (rowEl.getAttribute('row-id') || rowEl.getAttribute('row-index') || `row_y_${Math.round(rRect.top / 10)}`);

      if (!rowMap.has(rowKey)) {
        rowMap.set(rowKey, { _row_key: rowKey, _is_footer: isFooter, cells: {}, dirty_or_edited_cols: [] });
      }
      const entry = rowMap.get(rowKey);

      cells.forEach(cell => {
        if (!isElementVisible(cell)) return;
        const hName = mapCellToHeader(cell);
        const inputChild = cell.querySelector('input, select, textarea');
        const val = inputChild && inputChild.value !== undefined
          ? String(inputChild.value).trim()
          : (cell.innerText || '').trim().replace(/\s+/g, ' ').slice(0, 60);
        if (val !== '') {
          entry.cells[hName] = val;
        }
        const cls = String(cell.className || '').toLowerCase();
        if (cls.includes('dirty') || cls.includes('modified') || cls.includes('override') || cls.includes('edited') || inputChild) {
          if (!entry.dirty_or_edited_cols.includes(hName)) entry.dirty_or_edited_cols.push(hName);
        }
      });
    });

    const allRows = Array.from(rowMap.values()).filter(r => Object.keys(r.cells).length > 0);
    const dataRows = allRows.filter(r => !r._is_footer).slice(0, maxRows);
    const footerRows = allRows.filter(r => r._is_footer);

    const activeInputs = [];
    document.querySelectorAll('input, select, textarea, [role="checkbox"], [role="combobox"], [contenteditable="true"]').forEach(inp => {
      if (!isElementVisible(inp)) return;
      const uid = tagAndGetUid(inp);
      const val = inp.value !== undefined ? String(inp.value) : (inp.innerText || '').trim();
      const checked = inp.checked !== undefined ? Boolean(inp.checked) : inp.getAttribute('aria-checked') === 'true';
      const label = getCleanLeafText(inp) || inp.getAttribute('name') || inp.getAttribute('col-id') || inp.tagName.toLowerCase();
      activeInputs.push({
        uid,
        tag: inp.tagName.toLowerCase(),
        label: label.slice(0, 40),
        value: val.slice(0, 60),
        checked
      });
    });

    const alertsOrErrors = [];
    document.querySelectorAll('[role="alert"], .toast, .alert, [class*="error"], [class*="invalid"], [class*="warning"]').forEach(al => {
      if (!isElementVisible(al)) return;
      const txt = (al.innerText || '').trim().replace(/\s+/g, ' ').slice(0, 100);
      if (txt.length > 2 && !alertsOrErrors.includes(txt)) alertsOrErrors.push(txt);
    });

    return {
      headers: headerCols.map(h => h.header),
      visible_row_count: allRows.filter(r => !r._is_footer).length,
      rows_sample: dataRows,
      footer_summaries: footerRows,
      active_inputs: activeInputs.slice(0, 25),
      alerts_or_validation_messages: alertsOrErrors.slice(0, 8)
    };
  }

  function diffDataSnapshots(beforeSnap, afterSnap) {
    if (!beforeSnap || !afterSnap) return {};

    const beforeInpMap = new Map((beforeSnap.active_inputs || []).map(i => [i.uid, i]));
    const inputMutations = [];
    (afterSnap.active_inputs || []).forEach(afterInp => {
      const prev = beforeInpMap.get(afterInp.uid);
      if (!prev) {
        if (afterInp.value || afterInp.checked) {
          inputMutations.push({ uid: afterInp.uid, label: afterInp.label, before: null, after: afterInp.value || String(afterInp.checked) });
        }
      } else if (prev.value !== afterInp.value || prev.checked !== afterInp.checked) {
        inputMutations.push({
          uid: afterInp.uid,
          label: afterInp.label,
          before: prev.value !== afterInp.value ? prev.value : String(prev.checked),
          after: prev.value !== afterInp.value ? afterInp.value : String(afterInp.checked)
        });
      }
    });

    const beforeRowMap = new Map((beforeSnap.rows_sample || []).map(r => [r._row_key, r]));
    const cellMutations = [];
    (afterSnap.rows_sample || []).forEach(afterRow => {
      const prevRow = beforeRowMap.get(afterRow._row_key);
      if (!prevRow) return;
      Object.keys(afterRow.cells || {}).forEach(col => {
        const bVal = prevRow.cells[col];
        const aVal = afterRow.cells[col];
        if (bVal !== undefined && bVal !== aVal) {
          cellMutations.push({
            row_key: afterRow._row_key,
            column: col,
            before_value: bVal,
            after_value: aVal,
            dirty_flagged: (afterRow.dirty_or_edited_cols || []).includes(col)
          });
        }
      });
    });

    const footerMutations = [];
    const bFoot = (beforeSnap.footer_summaries || [])[0]?.cells || {};
    const aFoot = (afterSnap.footer_summaries || [])[0]?.cells || {};
    Object.keys(aFoot).forEach(col => {
      if (bFoot[col] !== undefined && bFoot[col] !== aFoot[col]) {
        footerMutations.push({ column: col, before_total: bFoot[col], after_total: aFoot[col] });
      }
    });

    return {
      row_count_before: beforeSnap.visible_row_count || 0,
      row_count_after: afterSnap.visible_row_count || 0,
      input_mutations: inputMutations,
      cell_mutations: cellMutations.slice(0, 20),
      footer_mutations: footerMutations,
      after_rows_preview: (afterSnap.rows_sample || []).slice(0, 6),
      after_footer_preview: afterSnap.footer_summaries || [],
      alerts_or_validation_messages: afterSnap.alerts_or_validation_messages || []
    };
  }

  function getCandidatePopupElements() {
    const candidates = new Set();
    const selectorList = [
      '[role="dialog"]',
      '[role="menu"]',
      '[role="listbox"]',
      '[role="tree"]',
      '[aria-modal="true"]',
      '.ag-menu',
      '.ag-popup',
      '.ag-filter',
      '.ag-tool-panel-wrapper',
      '.uib-dropdown-menu',
      '.dropdown-menu',
      '.popover',
      '.modal-dialog',
      '[class*="popover"]',
      '[class*="dropdown-menu"]',
      '[class*="menu-panel"]',
      '[class*="overlay"]'
    ].join(',');

    try {
      document.querySelectorAll(selectorList).forEach(el => {
        if (isElementVisible(el)) candidates.add(el);
      });
    } catch (e) {}

    document.querySelectorAll('body > *, [data-agent-uid] *').forEach(el => {
      if (!isElementVisible(el)) return;
      const r = el.getBoundingClientRect();
      if (r.width < 45 || r.height < 24 || r.width > window.innerWidth * 0.96) return;
      const style = window.getComputedStyle(el);
      const z = parseInt(style.zIndex, 10) || 0;
      const pos = style.position;
      if ((pos === 'fixed' || pos === 'absolute') && z >= 20 && el.children.length >= 1) {
        candidates.add(el);
      }
    });

    const arr = Array.from(candidates);
    return arr.filter(el => !arr.some(other => other !== el && other.contains(el)));
  }

  function captureActivePopupUids() {
    return getCandidatePopupElements().map(el => tagAndGetUid(el)).filter(Boolean);
  }

  function detectNewlyMountedPopup(beforePopupUids = [], activeContainerUid = null) {
    const knownSet = new Set(beforePopupUids || []);
    const activeContainerEl = activeContainerUid
      ? document.querySelector(`[data-agent-uid="${activeContainerUid}"]`)
      : null;

    const popupRoots = getCandidatePopupElements();
    for (const el of popupRoots) {
      if (activeContainerEl && (el === activeContainerEl || el.contains(activeContainerEl))) {
        continue;
      }
      const uid = tagAndGetUid(el);
      if (!knownSet.has(uid)) {
        const rawSubtreeControls = queryContainerSubtree(uid, 120, true, false);
        if (rawSubtreeControls.length === 0) continue;

        const allOptionTexts = rawSubtreeControls
          .map(c => c.verbatim_text)
          .filter(t => t && !t.startsWith('<'));

        const hasTextInput = rawSubtreeControls.some(c =>
          (c.tag === 'input' && !['checkbox', 'radio', 'button', 'submit'].includes(c.input_type)) ||
          c.tag === 'textarea'
        );

        const compressed = compressHomogeneousEquivalenceClasses(rawSubtreeControls);

        return {
          detected: true,
          popup_uid: uid,
          popup_tag: el.tagName.toLowerCase(),
          popup_classes: Array.from(el.classList || []).join(' '),
          bounding_box: clampRect(el.getBoundingClientRect()),
          is_pure_option_dropdown: !hasTextInput && allOptionTexts.length >= 1,
          total_option_count: allOptionTexts.length,
          visible_options: allOptionTexts.slice(0, 40),
          all_option_controls: rawSubtreeControls.filter(c => c.is_clickable && !c.verbatim_text.startsWith('<')).slice(0, 25),
          controls: compressed.controls
        };
      }
    }
    return { detected: false };
  }

  function resolveLiveElementCoordinates(uid, verbatimLabel, containerUid = null) {
    const scopeRoot =
      containerUid && containerUid !== 'document.body'
        ? document.querySelector(`[data-agent-uid="${containerUid}"]`) || document
        : document;

    const cleanTarget = (verbatimLabel && !verbatimLabel.startsWith('<'))
      ? verbatimLabel.trim().toLowerCase()
      : '';

    // 1. Check [data-agent-uid], but ONLY trust it if its text still matches `verbatimLabel` (prevents stale UID collisions after reloads!)
    let el = scopeRoot.querySelector(`[data-agent-uid="${uid}"]`) || document.querySelector(`[data-agent-uid="${uid}"]`);
    if (el && isElementVisible(el)) {
      if (scopeRoot === document || scopeRoot === el || scopeRoot.contains(el)) {
        const elTxt = getCleanLeafText(el).trim().toLowerCase();
        if (!cleanTarget || elTxt === cleanTarget || elTxt.includes(cleanTarget)) {
          el.scrollIntoView({ block: 'nearest', inline: 'nearest' });
          return clampRect(el.getBoundingClientRect());
        }
      }
    }

    // 2. Exact Leaf Text Match inside scopeRoot (Re-stamps the element with `uid` if found!)
    if (cleanTarget.length >= 1) {
      let exactMatch = null;
      let prefixMatch = null;
      let bestPrefixLen = Infinity;

      scopeRoot.querySelectorAll('*').forEach(cand => {
        if (!isElementVisible(cand)) return;
        const r = cand.getBoundingClientRect();
        if (r.height > 85) return;
        const cText = getCleanLeafText(cand).trim().toLowerCase();
        if (!cText) return;

        if (cText === cleanTarget) {
          // Prefer smaller/tighter leaf elements (e.g. the <span> inside the tab rather than a wide bar)
          if (!exactMatch || r.width < exactMatch.getBoundingClientRect().width) {
            exactMatch = cand;
          }
        } else if (cText.startsWith(cleanTarget) && cText.length <= cleanTarget.length + 10) {
          if (cText.length < bestPrefixLen) {
            bestPrefixLen = cText.length;
            prefixMatch = cand;
          }
        }
      });

      const chosen = exactMatch || prefixMatch;
      if (chosen) {
        if (uid) chosen.setAttribute('data-agent-uid', uid);
        chosen.scrollIntoView({ block: 'nearest', inline: 'nearest' });
        return clampRect(chosen.getBoundingClientRect());
      }
    }
    return null;
  }


  function resolveContainerUidAtPoint(x, y) {
    clearOverlay();
    let el = document.elementFromPoint(x, y);
    if (!el || el === document.body || el === document.documentElement) {
      return tagAndGetUid(document.body);
    }
    return resolveSemanticContainerRoot(tagAndGetUid(el), getCleanLeafText(el));
  }

  function snapVisualBoxesToLiveDomContainers(visualRegions, knownExploredSignatures = []) {
    clearOverlay();
    const overlay = createOverlay();
    const snapped = [];

    visualRegions.forEach(reg => {
      const vbox = clampRect(reg.visual_bbox);
      let bestEl = null;
      let bestScore = 0;

      document.querySelectorAll('*').forEach(cand => {
        if (!isElementVisible(cand) || cand === document.body || cand === document.documentElement) return;
        if (cand.children.length === 0) return;
        const r = cand.getBoundingClientRect();
        if (r.width < 30 || r.height < 24) return;

        const ix1 = Math.max(vbox.x, r.left);
        const iy1 = Math.max(vbox.y, r.top);
        const ix2 = Math.min(vbox.x + vbox.width, r.right);
        const iy2 = Math.min(vbox.y + vbox.height, r.bottom);
        const inter = Math.max(0, ix2 - ix1) * Math.max(0, iy2 - iy1);
        const union = (vbox.width * vbox.height) + (r.width * r.height) - inter;
        const iou = union > 0 ? inter / union : 0;

        if (iou > bestScore) {
          bestScore = iou;
          bestEl = cand;
        }
      });

      if (!bestEl) {
        const cx = vbox.x + vbox.width / 2;
        const cy = vbox.y + vbox.height / 2;
        const hit = document.elementFromPoint(cx, cy);
        bestEl = hit || document.body;
      }

      if (isElementAlreadyExploredContainer(bestEl, knownExploredSignatures)) {
        return;
      }

      const uid = tagAndGetUid(bestEl);
      const finalBox = bestScore > 0.35 ? clampRect(bestEl.getBoundingClientRect()) : vbox;
      drawBox(overlay, finalBox, `${reg.region_id}: ${reg.verbatim_ui_title} (<${bestEl.tagName.toLowerCase()}> [${uid}])`, '#16a34a', true);

      snapped.push({
        region_id: reg.region_id,
        verbatim_ui_title: reg.verbatim_ui_title,
        archetype: reg.archetype,
        business_purpose: reg.business_purpose,
        dom_uid: uid,
        structural_signature: computeStructuralCss(bestEl),
        matched_tag: bestEl.tagName.toLowerCase(),
        real_dom_bbox: finalBox
      });
    });

    return snapped;
  }

  function getRichPageState() {
    const visibleContainers = [];
    const highZIndexLayers = [];

    document.querySelectorAll('*').forEach(el => {
      if (!isElementVisible(el)) return;
      const r = el.getBoundingClientRect();
      if (r.width < 60 || r.height < 28) return;
      const style = window.getComputedStyle(el);

      const z = parseInt(style.zIndex, 10) || 0;
      if (z >= 20 && r.width < window.innerWidth * 0.95) {
        const uid = tagAndGetUid(el);
        highZIndexLayers.push(`${uid}:${el.tagName.toLowerCase()}@${Math.round(r.left)},${Math.round(r.top)}("${getCleanLeafText(el).slice(0, 30)}")`);
      }
      if (el.children.length >= 3 && r.width > 120 && r.height > 60) {
        const uid = tagAndGetUid(el);
        visibleContainers.push(`${uid}:${el.tagName.toLowerCase()}@${Math.round(r.left)},${Math.round(r.top)}_${Math.round(r.width)}x${Math.round(r.height)}`);
      }
    });

    return {
      url: window.location.href,
      total_nodes: document.querySelectorAll('*').length,
      container_count: visibleContainers.length,
      active_overlays_or_popovers: highZIndexLayers.slice(0, 12),
      container_signatures: visibleContainers
    };
  }

  function startWatchingHumanDemo() {
    window.__humanDemoTrace = [];
    if (window.__humanClickHandler) {
      document.removeEventListener('click', window.__humanClickHandler, true);
      document.removeEventListener('dblclick', window.__humanClickHandler, true);
      document.removeEventListener('change', window.__humanClickHandler, true);
    }
    window.__humanClickHandler = (e) => {
      const el = e.target;
      if (!el || el.id === OVERLAY_ID) return;
      const uid = tagAndGetUid(el);
      const cleanText = getCleanLeafText(el);
      const loc = buildLocatorBundle(el, cleanText);
      const step = {
        event_type: e.type,
        dom_uid: uid,
        tag: el.tagName.toLowerCase(),
        verbatim_text: cleanText,
        x: Math.round(e.clientX || (loc.bounding_box.x + loc.bounding_box.width / 2)),
        y: Math.round(e.clientY || (loc.bounding_box.y + loc.bounding_box.height / 2)),
        locators: loc,
        timestamp: Date.now()
      };
      window.__humanDemoTrace.push(step);
      if (window.__notifySidecarDemoStep) window.__notifySidecarDemoStep(step);
    };
    document.addEventListener('click', window.__humanClickHandler, true);
    document.addEventListener('dblclick', window.__humanClickHandler, true);
    document.addEventListener('change', window.__humanClickHandler, true);
  }

  function stopWatchingHumanDemo() {
    if (window.__humanClickHandler) {
      document.removeEventListener('click', window.__humanClickHandler, true);
      document.removeEventListener('dblclick', window.__humanClickHandler, true);
      document.removeEventListener('change', window.__humanClickHandler, true);
      window.__humanClickHandler = null;
    }
    return window.__humanDemoTrace || [];
  }

  function createOverlay() {
    let overlay = document.getElementById(OVERLAY_ID);
    if (!overlay) {
      overlay = document.createElement('div');
      overlay.id = OVERLAY_ID;
      overlay.style.cssText = 'position:fixed;top:0;left:0;width:100vw;height:100vh;pointer-events:none;z-index:2147483647;';
      document.body.appendChild(overlay);
    }
    return overlay;
  }

  function clearOverlay() {
    const el = document.getElementById(OVERLAY_ID);
    if (el) el.remove();
  }

  function drawBox(overlay, rect, label, color, isRegion) {
    const box = document.createElement('div');
    box.style.cssText = `
      position:fixed; left:${rect.x}px; top:${rect.y}px;
      width:${rect.width}px; height:${rect.height}px;
      border: 2px ${isRegion ? 'dashed' : 'solid'} ${color};
      background: ${isRegion ? 'rgba(22,163,74,0.08)' : 'rgba(37,99,235,0.12)'};
      box-sizing:border-box;
    `;
    const badge = document.createElement('span');
    badge.innerText = label;
    badge.style.cssText = `
      position:absolute; top:${isRegion ? '2px' : '-18px'}; left:0px;
      background:${color}; color:#fff; font:bold 11px monospace;
      padding:2px 5px; border-radius:3px; white-space:nowrap;
    `;
    box.appendChild(badge);
    overlay.appendChild(box);
  }

  return {
    tagAndGetUid,
    getCleanLeafText,
    isPageVisiblyBusy,
    resolveSemanticContainerRoot,
    markContainerExplored,
    isElementAlreadyExploredContainer,
    compressHomogeneousEquivalenceClasses,
    triggerInteractiveRowFallback,
    inspectGridHiddenTargets,
    queryContainerSubtree,
    scrollAndQueryContainerSubtree,
    captureStructuredDataSnapshot,
    diffDataSnapshots,
    captureActivePopupUids,
    detectNewlyMountedPopup,
    resolveLiveElementCoordinates,
    resolveContainerUidAtPoint,
    snapVisualBoxesToLiveDomContainers,
    getRichPageState,
    startWatchingHumanDemo,
    stopWatchingHumanDemo,
    clearOverlay
  };
})();
