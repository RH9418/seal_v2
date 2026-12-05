  function ensureSectionTriggerActionAppliedAtEnd(sectionUid, sectionSelector) {
    const secEl = (sectionUid && document.querySelector(`[data-da-uid="${sectionUid}"]`)) ||
                  (sectionSelector && document.querySelector(sectionSelector));
    if (!secEl || !isVisible(secEl)) return { has_trigger: false };

    // Reset horizontal & vertical scroll to 0 so Row 1 and pinned-left selectors are in view
    secEl.querySelectorAll('.ag-center-cols-viewport, .ag-body-horizontal-scroll-viewport').forEach(vp => {
      vp.scrollLeft = 0;
    });
    secEl.querySelectorAll('.ag-body-viewport').forEach(vp => {
      vp.scrollTop = 0;
    });

    // 1. Check if this section has a section-local Apply button (e.g. Master Grid, Locations Grid, Complex Filter Panel)
    let applyBtnEl = null;
    for (const btn of Array.from(secEl.querySelectorAll('button, [role="button"], input[type="button"], input[type="submit"]'))) {
      if (!isVisible(btn)) continue;
      if (btn.closest('.ag-menu, .ag-popup, .ag-filter')) continue; // Ignore column filter popups
      const bTxt = (btn.innerText || btn.value || '').trim().toLowerCase();
      if (bTxt === 'apply' || bTxt === 'apply filters') {
        applyBtnEl = btn;
        break;
      }
    }

    // 2. Check if this section has grid row selection inputs (radio or checkbox in body rows)
    const rowSelectors = [
      '.ag-pinned-left-cols-container [role="row"]',
      '.ag-pinned-left-cols-container .ag-row',
      '.ag-center-cols-container [role="row"]',
      '[role="row"]',
      '.ag-row',
      'tbody tr'
    ];

    let firstRowSelEl = null;
    let anyRowCurrentlyChecked = false;

    for (const rSel of rowSelectors) {
      const candidateRows = Array.from(secEl.querySelectorAll(rSel)).filter(rEl => {
        if (!isVisible(rEl)) return false;
        if (rEl.closest('.ag-header, thead, .ag-floating-bottom, tfoot')) return false;
        return true;
      });
      candidateRows.sort((a, b) => a.getBoundingClientRect().top - b.getBoundingClientRect().top);

      for (const rEl of candidateRows) {
        const selInput = rEl.querySelector(
          'input[type="radio"], input[type="checkbox"], [role="radio"], [role="checkbox"], .ag-selection-checkbox, .custom-checkbox, .custom-radio'
        );
        if (selInput && isVisible(selInput)) {
          if (!firstRowSelEl) firstRowSelEl = selInput;
          const isChecked = Boolean(
            selInput.checked ||
            selInput.getAttribute('aria-checked') === 'true' ||
            String(selInput.className || '').includes('checked') ||
            selInput.closest('.ag-row-selected') ||
            selInput.querySelector('input:checked')
          );
          if (isChecked) {
            anyRowCurrentlyChecked = true;
          }
        }
      }
      if (firstRowSelEl) break;
    }

    if (!firstRowSelEl && !applyBtnEl) {
      return { has_trigger: false };
    }

    return {
      has_trigger: true,
      needs_row_selection: Boolean(firstRowSelEl && !anyRowCurrentlyChecked),
      row_selector_uid: firstRowSelEl ? ensureUid(firstRowSelEl) : null,
      any_row_currently_checked: anyRowCurrentlyChecked,
      has_apply_button: Boolean(applyBtnEl),
      apply_btn_uid: applyBtnEl ? ensureUid(applyBtnEl) : null,
      apply_btn_disabled: applyBtnEl ? isDisabled(applyBtnEl) : false
    };
  }


