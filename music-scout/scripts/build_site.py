#!/usr/bin/env python3
"""Build a self-contained archive page (archive.html) from picks.json + calibration.json.

The page works offline and on a phone. Ratings are kept in the browser and exported with the
"Export ratings" button as ratings.json; load them back with `ledger.py import-ratings ratings.json`.
"""
import json, os, sys
from pathlib import Path

HOME = Path(os.environ.get("MUSIC_SCOUT_HOME", Path.home() / "music-scout-data"))
out = Path(sys.argv[1]) if len(sys.argv) > 1 else HOME / "archive.html"


def load(name, default):
    f = HOME / name
    return json.loads(f.read_text(encoding="utf-8")) if f.exists() else default


data = {"picks": load("picks.json", []), "cal": load("calibration.json", {})}
blob = json.dumps(data, ensure_ascii=False).replace("</", "<\\/")

HTML = r"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Music Scout</title>
<style>
:root{--bg:#faf8f5;--card:#fff;--ink:#1d1b19;--mute:#6b665f;--line:#e4dfd8;--accent:#2a5d5a;--fit:#1f6f64;--bridge:#9a5b00;--reach:#6b3fa0}
@media (prefers-color-scheme:dark){:root:not([data-theme=light]){--bg:#161513;--card:#201e1b;--ink:#f1ede6;--mute:#a39d93;--line:#34312c;--accent:#6fc2bb;--fit:#6fd0c2;--bridge:#e8b25a;--reach:#c4a2f0}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:16px/1.5 system-ui,-apple-system,Segoe UI,sans-serif}
main{max-width:760px;margin:0 auto;padding:16px}h1{font-size:1.4rem;margin:8px 0 12px}
nav{display:flex;gap:8px;flex-wrap:wrap;margin-bottom:12px}
button,select{font:inherit;color:var(--ink);background:var(--card);border:1px solid var(--line);border-radius:8px;padding:6px 12px;cursor:pointer}
button.on{background:var(--accent);color:var(--bg);border-color:var(--accent)}
.card{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:14px;margin:12px 0}
.card.today{border-color:var(--accent);box-shadow:0 0 0 2px var(--accent)}
.chip{display:inline-block;font-size:.75rem;font-weight:700;letter-spacing:.04em;text-transform:uppercase;border:1.5px solid currentColor;border-radius:99px;padding:1px 9px;margin-right:6px}
.fit{color:var(--fit)}.bridge{color:var(--bridge)}.reach{color:var(--reach)}
.meta{color:var(--mute);font-size:.88rem}.title{font-size:1.15rem;font-weight:650;margin:6px 0 0}
.why{margin:8px 0}.links a{color:var(--accent);margin-right:12px}
.rate{display:flex;gap:6px;flex-wrap:wrap;align-items:center;margin-top:10px}
.rate button{min-width:40px}input[type=text]{width:100%;margin-top:8px;font:inherit;padding:6px 10px;border:1px solid var(--line);border-radius:8px;background:var(--bg);color:var(--ink)}
table{border-collapse:collapse;width:100%}td,th{border-bottom:1px solid var(--line);padding:6px 4px;text-align:left}
.filters{display:flex;gap:8px;flex-wrap:wrap;margin-bottom:8px}
</style></head><body><main>
<h1>Music Scout</h1>
<nav id="tabs"></nav><div class="filters" id="filters"></div><div id="view"></div>
<p><button id="export">Export ratings</button> <span class="meta" id="pending"></span></p>
</main>
<script>
const DATA=__DATA__;
const KEY="music-scout-ratings";
let local={};try{local=JSON.parse(localStorage.getItem(KEY)||"{}")}catch(e){}
const save=()=>{try{localStorage.setItem(KEY,JSON.stringify(local))}catch(e){}};
const todayStr=new Date().toLocaleDateString("en-CA");
let tab="week",f={tier:"",kind:"",country:"",status:""};
const el=(t,c,x)=>{const n=document.createElement(t);if(c)n.className=c;if(x!=null)n.textContent=x;return n};
const state=p=>local[p.id]||(p.status!=="pending"?{rating:p.rating,known:p.status==="known",skipped:p.status==="skipped"}:null);
function card(p){
  const c=el("div","card"+(p.date===todayStr&&p.kind==="song"&&!p.bonus?" today":""));
  const top=el("div");top.append(el("span","chip "+p.tier,p.tier),el("span","meta",(p.bonus?"Bonus "+p.kind+" · "+p.date:(p.kind==="album"?"Album of the week":"Song · "+p.date))));c.append(top);
  c.append(el("div","title",p.title+" — "+p.artist));
  c.append(el("div","meta",[p.album&&p.kind==="song"?p.album:null,p.year,p.country,p.language,(p.genres||[]).join(", ")].filter(Boolean).join(" · ")));
  c.append(el("div","why",p.why));
  if(p.bridge_from)c.append(el("div","meta","Bridge from: "+p.bridge_from));
  if(p.listen_for)c.append(el("div","meta","Listen for: "+p.listen_for));
  const l=el("div","links");for(const [k,u] of Object.entries(p.links||{})){const a=el("a",null,k);a.href=u;a.target="_blank";a.rel="noopener";l.append(a)}c.append(l);
  const s=state(p),r=el("div","rate");
  const set=o=>{local[p.id]=Object.assign({id:p.id},local[p.id]||{},o);save();render()};
  for(let i=1;i<=5;i++){const b=el("button",s&&s.rating===i?"on":"",i);b.onclick=()=>set({rating:i,known:false,skipped:false});r.append(b)}
  const k=el("button",s&&s.known?"on":"","Know it");k.onclick=()=>set({known:true,skipped:false});
  const sk=el("button",s&&s.skipped?"on":"","Skip");sk.onclick=()=>set({skipped:true,known:false});
  const rp=el("button",s&&s.replay?"on":"","Replayed");rp.onclick=()=>set({replay:!(s&&s.replay)});
  const mo=el("button",s&&s.more?"on":"","Want more");mo.onclick=()=>set({more:s&&s.more?undefined:"yes"});
  r.append(k,sk,rp,mo);c.append(r);
  const w=el("input");w.type="text";w.placeholder="Optional: what did you hear? (a few words)";w.value=(s&&s.why)||"";w.onchange=()=>set({why:w.value});c.append(w);
  return c}
function render(){
  const v=document.getElementById("view");v.replaceChildren();
  const P=DATA.picks.filter(p=>!p.replaced_by);
  if(tab==="cal"){const t=el("table");t.innerHTML="<tr><th>Tier</th><th>Rated</th><th>Win rate</th><th>Target</th><th>Dial</th></tr>";
    const tiers=(DATA.cal&&DATA.cal.tiers)||{};for(const [k,x] of Object.entries(tiers)){const tr=el("tr");[k,x.n,x.win_rate==null?"–":Math.round(x.win_rate*100)+"%",Math.round(x.target_win_rate*100)+"%",x.dial].forEach(z=>tr.append(el("td",null,z)));t.append(tr)}
    v.append(t);const cal=DATA.cal||{};for(const [h,a] of [["Lean in",cal.lean_in],["Soft lean out",cal.lean_out_soft],["Reach doors opened",cal.reach_doors_opened]]){v.append(el("h3",null,h),el("p","meta",(a&&a.length?a.join(" · "):"nothing yet")))}
    const cc={};P.forEach(p=>{cc[p.country]=(cc[p.country]||0)+1});const ce=Object.entries(cc).sort((x,y)=>y[1]-x[1]||x[0].localeCompare(y[0]));
    v.append(el("h3",null,"World coverage: "+ce.length+" countries"),el("p","meta",ce.map(([c,n])=>c+" ×"+n).join(" · ")||"nothing yet"));return}
  let list=P;
  if(tab==="bonus"){list=P.filter(p=>p.bonus).sort((a,b)=>b.date.localeCompare(a.date))}
  else if(tab==="week"){const ws=[...new Set(P.filter(p=>!p.bonus).map(p=>p.week))].sort();const cur=ws.filter(w=>w<=todayStr).pop()||ws[0];list=P.filter(p=>p.week===cur).sort((a,b)=>(a.kind==="album"?-1:1)-(b.kind==="album"?-1:1)||a.date.localeCompare(b.date))}
  else{list=P.filter(p=>(!f.tier||p.tier===f.tier)&&(!f.kind||p.kind===f.kind)&&(!f.country||p.country===f.country)&&(!f.status||(p.status||"pending")===f.status)).sort((a,b)=>b.date.localeCompare(a.date))}
  if(!list.length)v.append(el("p","meta","Nothing here yet."));
  list.forEach(p=>v.append(card(p)));
  document.getElementById("pending").textContent=Object.keys(local).length+" rating(s) waiting to export";
}
function chrome(){
  const t=document.getElementById("tabs");t.replaceChildren();
  [["week","This week"],["bonus","Bonus"],["all","Archive"],["cal","Calibration"]].forEach(([k,n])=>{const b=el("button",tab===k?"on":"",n);b.onclick=()=>{tab=k;chrome();render()};t.append(b)});
  const fl=document.getElementById("filters");fl.replaceChildren();if(tab!=="all")return;
  const sel=(key,label,opts)=>{const s=el("select");s.append(new Option(label,""));opts.forEach(o=>s.append(new Option(o,o)));s.value=f[key];s.onchange=()=>{f[key]=s.value;render()};fl.append(s)};
  sel("tier","Any tier",["fit","bridge","reach"]);sel("kind","Songs & albums",["song","album"]);
  sel("country","Any country",[...new Set(DATA.picks.map(p=>p.country))].sort());sel("status","Any status",["pending","rated","known","skipped"])}
document.getElementById("export").onclick=()=>{
  const blob=new Blob([JSON.stringify(Object.values(local),null,2)],{type:"application/json"});
  const a=document.createElement("a");a.href=URL.createObjectURL(blob);a.download="ratings.json";a.click()};
chrome();render();
</script></body></html>"""

out.write_text(HTML.replace("__DATA__", blob), encoding="utf-8")
print(f"Wrote {out} ({len(data['picks'])} picks)")
