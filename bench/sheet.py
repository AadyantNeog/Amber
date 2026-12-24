"""A page for checking set C's labels by eye. It opens in any browser and sends nothing anywhere.

python -m bench.sheet review          all cases, showing the proposed answer, for the person confirming
python -m bench.sheet second          50 random cases with no proposal, for an independent second labeller
python -m bench.sheet import FILE     read back the file the page saves: confirm, or report agreement
"""
from __future__ import annotations

import base64
import json
import random
import sys
from pathlib import Path

from bench.build_a import SETS
from bench.build_c import WORK, shot_name

OUT = Path(__file__).resolve().parents[1] / "labelling"

PAGE = """<!doctype html><meta charset="utf-8"><title>Amber labels</title>
<style>
 body{font:15px/1.5 system-ui,sans-serif;margin:0;color:#1c1c1c;background:#f6f5f2}
 header{position:sticky;top:0;z-index:9;background:#fff;border-bottom:1px solid #d9d6cf;padding:10px 16px}
 h1{font-size:16px;margin:0 0 4px} button{font:inherit;padding:6px 12px;border:1px solid #8b8678;background:#fff;border-radius:6px;cursor:pointer}
 button.on{background:#1d5c46;color:#fff;border-color:#1d5c46} button:focus-visible{outline:3px solid #e0a100}
 main{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1fr);gap:12px;padding:12px 16px} h2{font-size:14px;margin:0 0 6px}
 .shot{position:relative;overflow:auto;height:calc(100vh - 210px);border:1px solid #d9d6cf;background:#fff}
 .shot img{display:block;width:1280px;max-width:none} .box{position:absolute;box-sizing:border-box}
 .old{border:3px solid #c0392b} .can{border:1px solid #2874a644;cursor:pointer;padding:0;border-radius:0;background:none}
 .can:hover{background:#2874a633} .can.on{border:3px solid #1d8a5f;background:#1d8a5f22} .meta{color:#555}
</style><header><h1 id="q"></h1><div class="meta" id="m"></div>
<div style="margin-top:6px"><button id="prev">Back</button> <button id="none">No single control does the same thing</button>
<button id="unsure">Not sure</button> <button id="next">Next</button> <button id="save">Save answers to a file</button> <span id="s" role="status"></span></div></header>
<main><section><h2>Before the upgrade: the control in red</h2><div class="shot" id="a"></div></section>
<section><h2>After: click every control that would do the same thing</h2><div class="shot" id="b"></div></section></main>
<script>
const D = DATA, key = 'amber-' + D.mode, ans = JSON.parse(localStorage.getItem(key) || '{}'); let i = 0;
const $ = (x) => document.getElementById(x);
const now = () => { const c = D.cases[i]; return ans[c.id] ?? (ans[c.id] = {picked: [...(c.proposed || [])], none: !!c.proposed && !c.proposed.length, unsure: false, seen: false}); };
const put = (host, img, boxes) => { host.replaceChildren(); const im = new Image(); im.src = D.shots[img]; im.alt = 'page screenshot'; host.append(im, ...boxes); };
const place = (e, b) => { e.className = 'box'; e.style.left = b[0] + 'px'; e.style.top = b[1] + 'px'; e.style.width = Math.max(b[2], 8) + 'px'; e.style.height = Math.max(b[3], 8) + 'px'; return e; };
function draw() {
  const c = D.cases[i], a = now(); a.seen = true;
  $('q').textContent = `${i + 1} of ${D.cases.length}: which control now does what “${c.name || 'the unnamed control'}” did?`;
  $('m').textContent = `${c.app}, ${c.role}, page ${c.page}` + (c.why ? `. Proposed because: ${c.why}` : '');
  const old = place(document.createElement('div'), c.box); old.classList.add('old');
  put($('a'), c.before, [old]);
  put($('b'), c.after, c.controls.map((k, n) => { const e = place(document.createElement('button'), k.box); e.classList.add('can');
    e.title = `${k.role}: ${k.name || '(no name)'}`; e.setAttribute('aria-label', e.title); e.classList.toggle('on', a.picked.includes(n));
    e.onclick = () => { a.picked = a.picked.includes(n) ? a.picked.filter((x) => x !== n) : [...a.picked, n]; a.none = a.unsure = false; draw(); }; return e; }));
  $('none').classList.toggle('on', a.none); $('unsure').classList.toggle('on', a.unsure);
  const at = a.picked.length ? c.controls[a.picked[0]].box : c.box;
  $('a').scrollTo(c.box[0] - 200, c.box[1] - 200); $('b').scrollTo(at[0] - 200, at[1] - 200);
  $('s').textContent = `${Object.values(ans).filter((x) => x.seen).length} seen`; localStorage.setItem(key, JSON.stringify(ans));
}
$('prev').onclick = () => { i = Math.max(0, i - 1); draw(); }; $('next').onclick = () => { i = Math.min(D.cases.length - 1, i + 1); draw(); };
$('none').onclick = () => { const a = now(); a.none = !a.none; a.picked = []; a.unsure = false; draw(); };
$('unsure').onclick = () => { const a = now(); a.unsure = !a.unsure; draw(); };
$('save').onclick = () => { const who = prompt('Your name or initials'); if (!who) return; const l = document.createElement('a');
  l.href = URL.createObjectURL(new Blob([JSON.stringify({mode: D.mode, by: who, answers: ans}, null, 1)], {type: 'application/json'}));
  l.download = `labels-${D.mode}.json`; l.click(); };
draw();
</script>"""


def build(mode: str) -> str:
    data = json.loads((SETS / "c.json").read_text(encoding="utf-8"))
    cases = data["cases"]
    if mode == "second":
        cases = random.Random(50).sample(cases, 50)
    shots: dict[str, str] = {}
    out = []
    for c in cases:
        names = [shot_name(c["app"], v, c["page"]) for v in (c["base"], c["version"])]
        for n in names:
            if n not in shots:
                shots[n] = "data:image/jpeg;base64," + base64.b64encode((WORK / "shots" / f"{n}.jpg").read_bytes()).decode()
        controls = data["controls"][f"{c['app']}/{c['version']}{c['page']}"]
        out.append({"id": c["id"], "app": c["app"], "page": c["page"], "name": c["element"]["name"], "role": c["element"]["role"],
                    "box": c["element"]["box"], "before": names[0], "after": names[1],
                    "controls": [{k: x[k] for k in ("role", "name", "box")} for x in controls],
                    **({"proposed": c["answers"], "why": c["why"]} if mode == "review" else {})})
    OUT.mkdir(exist_ok=True)
    path = OUT / f"{mode}.html"
    data = json.dumps({"mode": mode, "cases": out, "shots": shots}, ensure_ascii=False).replace("</", "<\\/")
    path.write_text(PAGE.replace("DATA", data, 1), encoding="utf-8")
    return f"wrote {path} ({path.stat().st_size / 1e6:.0f} MB, {len(out)} cases)"


def read_back(file: str) -> str:
    given = json.loads(Path(file).read_text(encoding="utf-8"))
    path = SETS / "c.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    by_id = {c["id"]: c for c in data["cases"]}
    done = {i: a for i, a in given["answers"].items() if a["seen"] and i in by_id}
    if given["mode"] == "second":
        sure = {i: a for i, a in done.items() if not a["unsure"]}
        # Agreeing means both said "none", or their picks overlap.
        agree = sum(bool(set(a["picked"]) & set(by_id[i]["answers"])) or not a["picked"] and not by_id[i]["answers"]
                    for i, a in sure.items())
        data["second_labeller"] = {"by": given["by"], "cases": len(done), "unsure": len(done) - len(sure), "agree": agree}
        text = f"{given['by']} agrees on {agree} of {len(sure)} ({len(done) - len(sure)} not sure)"
    else:
        changed = 0
        for i, a in done.items():
            if a["unsure"]:
                continue
            changed += set(a["picked"]) != set(by_id[i]["answers"])
            by_id[i].update(answers=a["picked"], confirmed_by=given["by"])
        text = f"{given['by']} confirmed {sum(not a['unsure'] for a in done.values())} of {len(by_id)}, changing {changed}"
    path.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8", newline="\n")
    return text


if __name__ == "__main__":
    if sys.argv[1:] in (["review"], ["second"]):
        print(build(sys.argv[1]))
    elif len(sys.argv) == 3 and sys.argv[1] == "import":
        print(read_back(sys.argv[2]))
    else:
        sys.exit(__doc__)
