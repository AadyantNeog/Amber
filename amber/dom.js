// Describes page elements. Installed as a function expression that returns the helpers,
// so nothing is left behind on the page.
() => {
  const SELECTOR = 'a[href],button,input:not([type=hidden]),select,textarea,summary,[onclick],' +
    '[role=button],[role=link],[role=menuitem],[role=tab],[role=checkbox],[role=switch],[role=option]';
  const clean = (s) => (s || '').replace(/\s+/g, ' ').trim();
  const visible = (e) => e.getClientRects().length > 0 && getComputedStyle(e).visibility !== 'hidden';

  const role = (e) => {
    const given = e.getAttribute('role');
    if (given) return given;
    const tag = e.tagName.toLowerCase();
    if (tag === 'a') return 'link';
    if (tag === 'button' || tag === 'summary') return 'button';
    if (tag === 'select') return 'combobox';
    if (tag === 'textarea') return 'textbox';
    if (tag === 'input') {
      const t = e.type;
      if (['submit', 'button', 'reset', 'image'].includes(t)) return 'button';
      if (['checkbox', 'radio'].includes(t)) return t;
      if (t === 'search') return 'searchbox';
      if (t === 'number') return 'spinbutton';
      return 'textbox';
    }
    return '';
  };

  // Text as written in the page, not as styled: innerText returns "SAVE" for a "Save" button that
  // CSS shows in capitals, and an exact role + name locator would then never match it.
  const written = (e) => {
    let out = '';
    for (const n of e.childNodes) {
      if (n.nodeType === 3) out += n.data;
      else if (n.nodeType === 1 && !/^(SCRIPT|STYLE|SELECT|TEXTAREA)$/.test(n.tagName) &&
               n.getAttribute('aria-hidden') !== 'true') {
        const style = getComputedStyle(n);
        if (style.display === 'none' || style.visibility === 'hidden') continue;
        const inner = n.getAttribute('aria-label') || (n.tagName === 'IMG' ? n.alt : written(n));
        out += style.display.startsWith('inline') || style.display === 'contents' ? inner : ` ${inner} `;
      }
    }
    return out;
  };

  const name = (e) => {
    const by = (e.getAttribute('aria-labelledby') || '').split(/\s+/).filter(Boolean)
      .map((id) => { const l = document.getElementById(id); return l ? written(l) : ''; }).join(' ');
    const isField = /^(INPUT|SELECT|TEXTAREA)$/.test(e.tagName);
    const isButtonInput = e.tagName === 'INPUT' && ['submit', 'button', 'reset'].includes(e.type);
    return clean(by) || clean(e.getAttribute('aria-label')) ||
      (isField ? clean([...(e.labels || [])].map(written).join(' ')) : '') ||
      (isButtonInput ? clean(e.value) : '') ||
      (isField ? '' : clean(written(e))) ||
      clean(e.title) || clean(e.getAttribute('placeholder'));
  };

  const css = (e) => {
    // Counted from the nearest landmark, because apps add and remove wrappers near the top of the
    // page even when nothing has changed.
    const parts = [];
    for (let n = e; n && n.nodeType === 1 && n !== document.documentElement; n = n.parentElement) {
      const tag = n.tagName.toLowerCase();
      const anchor = n.id && !/\d/.test(n.id) ? `[id=${JSON.stringify(n.id)}]`
        : /^(main|nav|aside|header|footer|form|dialog)$/.test(tag) ? tag : '';
      if (n !== e && anchor && document.querySelectorAll(anchor).length === 1) {
        parts.unshift(anchor);
        break;
      }
      const same = [...(n.parentElement?.children || [])].filter((c) => c.tagName === n.tagName);
      parts.unshift(n.tagName.toLowerCase() + (same.length > 1 ? `:nth-of-type(${same.indexOf(n) + 1})` : ''));
    }
    return parts.join(' > ');
  };

  const heading = (e) => {
    let last = null;
    for (const h of document.querySelectorAll('h1,h2,h3')) {
      if (!visible(h)) continue;
      if (h.compareDocumentPosition(e) & Node.DOCUMENT_POSITION_FOLLOWING) last = h;
    }
    return last ? clean(last.innerText).slice(0, 80) : '';
  };

  const neighbours = (e) => {
    const own = clean(e.innerText);
    for (let n = e.parentElement; n && n !== document.body; n = n.parentElement) {
      const t = clean(n.innerText);
      if (t.length > own.length + 2) return t.slice(0, 160);
    }
    return '';
  };

  const describe = (e) => {
    const r = e.getBoundingClientRect();
    return {
      tag: e.tagName.toLowerCase(), role: role(e), name: name(e).slice(0, 120),
      text: clean(e.innerText).slice(0, 120), type: e.getAttribute('type') || '',
      id: e.id || '', name_attr: e.getAttribute('name') || '', cls: clean(e.getAttribute('class')),
      test_id: e.getAttribute('data-testid') || '', href: e.getAttribute('href') || '',
      title: clean(e.title), placeholder: e.getAttribute('placeholder') || '',
      heading: heading(e), neighbours: neighbours(e), css: css(e),
      disabled: !!e.disabled, editable: !!(e.isContentEditable || (/^(INPUT|TEXTAREA|SELECT)$/.test(e.tagName) && !e.readOnly)),
      box: [r.x + scrollX, r.y + scrollY, r.width, r.height].map(Math.round),
    };
  };

  const elements = () => [...document.querySelectorAll(SELECTOR)].filter(visible);
  const lines = () => (document.body?.innerText || '').split('\n').map(clean).filter(Boolean);
  // The control a click is meant for. Clicking a label means its checkbox or field.
  const owner = (node) => {
    const e = node.nodeType === 1 ? node : node.parentElement;
    return e?.closest(SELECTOR) || e?.closest('label')?.control || null;
  };
  return { SELECTOR, describe, elements, lines, owner, role, name };
}
