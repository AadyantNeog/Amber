// Finds every item like one example, and reads each with its link and surrounding text.
() => {
  const clean = (s) => (s || '').replace(/\s+/g, ' ').trim();
  // Some sites leave text further down the page undrawn until it is scrolled to; innerText is then empty.
  const text = (e) => clean(e.innerText) || clean(e.textContent);
  const shown = (e) => e.getClientRects().length > 0;
  const path = (e) => { const out = []; for (let n = e; n && n !== document.body; n = n.parentElement) out.unshift(n.tagName.toLowerCase()); return out.join('>'); };
  // Class names with digits are often made afresh for each release, so they are not relied on.
  const classes = (e) => [...(e?.classList || [])].filter((c) => !/\d/.test(c)).sort().join(' ');
  const describe = (e) => ({ tag: e.tagName.toLowerCase(), path: path(e), cls: classes(e), parent: classes(e.parentElement) });
  const like = (want, keys) => [...document.querySelectorAll(want.tag)].filter((e) => shown(e) && text(e) &&
    keys.every((k) => describe(e)[k] === want[k]));
  // The closest description first. A looser one is used only if a redesign left the first with nothing.
  const find = (want) => {
    for (const [n, keys] of [['path', 'cls', 'parent'], ['cls', 'parent'], ['path', 'cls'], ['path']].entries()) {
      if (keys.includes('cls') && !want.cls && !keys.includes('path')) continue;
      const hits = like(want, keys);
      if (hits.length) return { exact: n === 0, hits };
    }
    return { exact: true, hits: [] };
  };
  const read = (want) => {
    const { exact, hits } = find(want);
    const all = new Set(hits);
    const rows = hits.map((e) => {
      let row = e;
      while (row.parentElement && row.parentElement !== document.body && hits.length > 1 &&
             ![...row.parentElement.querySelectorAll(want.tag)].some((x) => x !== e && all.has(x))) row = row.parentElement;
      const links = [e.closest('a[href]') || e.querySelector('a[href]'), row.querySelector('a[href]'),
        row.previousElementSibling?.querySelector('a[href]')].map((a) => a ? a.href : '');
      const near = [...row.querySelectorAll('a[href]'), ...(row.previousElementSibling?.querySelectorAll('a[href]') || [])];
      const file = near.find((a) => /\.pdf($|[?#])|\/pdf\//i.test(a.href))?.href || '';
      const title = text(e);
      const detail = [...new Set((row.innerText || row.textContent || '').split('\n').map(clean))].filter((l) => l && l !== title).join(' · ');
      return { title: title.slice(0, 300), links, file, detail: detail.slice(0, 600) };
    });
    // The item's own link differs for every item. A link shared by several is an author, a tag or a company.
    const apart = [0, 1, 2].map((n) => new Set(rows.map((r) => r.links[n]).filter(Boolean)).size);
    const best = apart.indexOf(Math.max(...apart));
    const items = rows.map(({ links, ...r }) => ({ ...r, link: links[best] }));
    return { exact, items, now: hits.length ? describe(hits[0]) : null };
  };
  return { describe, read };
}
