// Applies one generated change to the live page and keeps it applied when the app redraws.
// SPEC and HELPERS are filled in by changes.py. The true target is known only inside this closure.
(() => {
  if (window.top !== window) return;
  const spec = SPEC;
  const h = (HELPERS)();
  const clean = (s) => (s || '').replace(/\s+/g, ' ').trim();
  const page = new RegExp(spec.page);
  const answers = new WeakSet();   // elements that would do the right thing
  const made = new WeakSet();      // elements this script added
  let state = null;                // {el, others, undo...} for the element being changed
  const isAnswer = (e) => !spec.gone && !made.has(e) || answers.has(e)
    ? answers.has(e) || (e.tagName === 'A' && !!state?.href && e.href === state.href) : false;
  // Asked by the harness: "is this a right answer?", or with null, "is the change in place?"
  // A change that should leave no answer is not in place while another way to the same address shows.
  // With nothing at all, stop watching the page.
  Object.defineProperty(window, spec.probe, {enumerable: false, value: (e) => e === undefined ? stop() :
    e === null ? !!(state && state.done && state.el.isConnected &&
      !(spec.gone && twins(state.el).some((a) => a.getClientRects().length))) : isAnswer(e)});

  const find = () => {
    let hits;
    if (spec.find.css) hits = [...document.querySelectorAll(spec.find.css)];
    else hits = [...document.querySelectorAll(spec.find.tag)].filter((e) => h.role(e) === spec.find.role && h.name(e) === spec.find.name);
    hits = hits.filter((e) => !made.has(e) && e.getClientRects().length);
    return hits.length === 1 ? hits[0] : null;
  };

  const textNodes = (el) => {
    const walk = document.createTreeWalker(el, NodeFilter.SHOW_TEXT);
    const out = [];
    while (walk.nextNode()) if (clean(walk.currentNode.data) && !walk.currentNode.parentElement.closest('svg,style,script')) out.push(walk.currentNode);
    return out;
  };

  // Change what a control is called, wherever its name comes from.
  const rename = (el, to, keep) => {
    const nodes = textNodes(el);
    if (el.getAttribute('aria-label')) el.setAttribute('aria-label', to);
    if (el.title) el.title = to;
    if (/^(INPUT|TEXTAREA|SELECT)$/.test(el.tagName)) {
      for (const l of el.labels || []) textNodes(l).filter((n) => !el.contains(n)).forEach((n, i) => { n.data = i ? '' : to; });
      if (el.placeholder && (!el.labels?.length || !to)) el.placeholder = to;
      return;
    }
    const at = Math.max(0, nodes.findIndex((n) => keep && clean(n.data).includes(keep)));
    nodes.forEach((n, i) => { if (i === at) n.data = to; else if (!keep) n.data = ''; });
  };

  const group = (el) => el.closest('form,dialog,[role=dialog],.modal,.modal-content,main,aside,nav,header') || document.body;
  const hide = (el) => el.style.setProperty('display', 'none', 'important');
  const wrap = (el, depth) => {
    for (let i = 0; i < depth; i++) {
      const box = document.createElement(i % 2 ? 'span' : 'div');
      box.className = `layout-${i}`;
      box.style.display = 'inline-block';
      el.replaceWith(box);
      box.append(el);
    }
  };
  // Other links to the same place would still be right answers, so "gone" has to mean all of them.
  const twins = (el) => el.tagName !== 'A' ? [] :
    [...document.querySelectorAll('a')].filter((a) => a !== el && !made.has(a) && a.href === el.href);

  const add = (el, tag, name) => {
    const extra = document.createElement(tag);
    if (tag === 'button') extra.type = 'button';
    extra.className = el.className;
    extra.textContent = name;
    made.add(extra);
    return extra;
  };

  const kinds = {
    reword: () => {},
    attributes: (el) => {
      for (const e of [el, el.parentElement]) {
        if (e.id && !e.matches('input,textarea,select')) e.id = `v2-${spec.variant}`;
        e.className = `ui-${spec.variant}-${e.tagName.toLowerCase()}`;
      }
      if (el.name) el.setAttribute('name', `field_${spec.variant}`);
    },
    move: (el) => {
      const home = group(el);
      const box = document.createElement('div');
      made.add(box);
      box.append(el);
      if (spec.variant) home.append(box); else home.prepend(box);
    },
    restructure: (el) => wrap(el, 2 + spec.variant),
    type: (el) => {
      const other = add(el, el.tagName === 'A' ? 'button' : 'a', '');
      if (other.tagName === 'A') other.href = '#';
      other.innerHTML = el.innerHTML;
      other.addEventListener('click', (e) => { e.preventDefault(); e.stopPropagation(); el.click(); });
      el.after(other);
      hide(el);
      answers.delete(el);
      answers.add(other);
      state.shown = other;
    },
    remove: (el) => {
      if (spec.variant === 2) {
        const note = document.createElement('span');
        note.textContent = `${spec.name || 'This action'} is no longer available here`;
        el.after(note);
      }
      for (const e of [el, ...twins(el)]) hide(e);
    },
    lookalike: (el) => {
      const sibling = el.tagName === 'A' ? [...group(el).querySelectorAll('a[href]')].find((a) => a.pathname !== el.pathname) : null;
      const decoy = add(el, sibling ? 'a' : 'button', spec.decoy);
      if (sibling) decoy.href = sibling.href;
      else decoy.addEventListener('click', (e) => { e.preventDefault(); e.stopPropagation(); decoy.dataset.used = '1'; });
      if (spec.variant) el.after(decoy); else el.before(decoy);
    },
    icon: (el) => {
      if (!el.querySelector('svg,i,img')) {
        const icon = document.createElement('i');
        icon.setAttribute('aria-hidden', 'true');
        icon.style.cssText = 'display:inline-block;width:16px;height:16px;border:2px solid currentColor';
        icon.style.borderRadius = spec.variant ? '50%' : '2px';
        el.append(icon);
      }
    },
    menu: (el) => {
      const more = add(el, 'button', spec.variant ? 'More' : '\u22ef');
      more.setAttribute('aria-haspopup', 'true');
      if (!spec.variant) more.setAttribute('aria-label', 'More actions');
      const all = [el, ...twins(el)];
      const show = el.style.display;
      more.addEventListener('click', (e) => { e.preventDefault(); e.stopPropagation(); all.forEach((x) => { x.style.display = show; }); state.open = true; });
      el.before(more);
      all.forEach(hide);
    },
    reuse: (el, peer) => rename(peer, spec.name, null),
  };

  // Another control of the same sort, to be given the target's old label.
  const peerOf = (el) => [...group(el).querySelectorAll(el.tagName)].find((e) => e !== el && !made.has(e) &&
    !el.contains(e) && e.getClientRects().length && h.role(e) === spec.role && h.name(e) &&
    h.name(e) !== spec.name && (e.tagName !== 'A' || e.href !== el.href));

  const apply = () => {
    if (document.readyState === 'loading' || !page.test(location.pathname)) return;
    if (state?.el.isConnected) {
      // Other links to the same place may be drawn later. They would be right answers, so hide them too.
      if (spec.gone && !state.open) for (const e of twins(state.el)) hide(e);
      // Redraws can write the old text back into the same element.
      if (spec.rename !== null && !state.open && h.name(state.el) === spec.name) rename(state.shown || state.el, spec.rename, spec.data);
      return;
    }
    const el = find();
    if (!el) return;
    const peer = spec.kind === 'reuse' ? peerOf(el) : null;
    if (spec.kind === 'reuse' && !peer) return;  // it may still be on its way
    state = {el, href: el.tagName === 'A' && !/#$/.test(el.href) ? el.href : null, done: false};
    if (!spec.gone) answers.add(el);
    try {
      if (spec.rename !== null) rename(el, spec.rename, spec.data);
      if (spec.wrap) wrap(el, 1 + spec.variant);
      kinds[spec.kind](el, peer);
      state.done = true;
    } catch (e) { state.failed = String(e); }
  };
  let working = false, stopped = false;
  function stop() { stopped = true; observer.disconnect(); }
  const run = () => { if (!working && !stopped) { working = true; try { apply(); } finally { working = false; observer.takeRecords(); } } };
  const observer = new MutationObserver(run);
  observer.observe(document, {childList: true, subtree: true, characterData: true});
  document.addEventListener('DOMContentLoaded', run);
  window.addEventListener('popstate', run);
})();
