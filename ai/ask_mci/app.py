"""Web UI for the Insights Assistant (Python standard library only).

Local (default): binds 127.0.0.1:8765.
    python ai/ask_mci/app.py            then open the URL the report's Ask button builds, e.g.
    http://127.0.0.1:8765/?page=channel&year=2026&compare=YoY&filters=model%3ALinear
Hosted (ASK_MCI_HOSTED=true; deploy/deploy_azure.ps1): binds 0.0.0.0:$PORT behind the platform's HTTPS
front end, with visitor limits, daily caps, security headers and an optional access code.
Vercel (vercel/api/index.py): the same Handler, wired by configure_handler(); the platform runs it per request.

GET  /            the page for the view in the query string, with the guided questions the executor can answer,
                  grouped by topic (short labels; the full question is sent), and the Top 3 highlights loaded
GET  /k/<code>/   the same page when an access code is set (ASK_MCI_ACCESS_CODE); ?code=<code> also works
GET  /health      {"status": "ok", ...} for the platform's health check and the smoke test
POST /api/ask     {"question": "...", "view": "<the page's query string>"} -> {"data": answer, "error": ...};
                  data adds "chart" (ranked bars from a sliced tool result), "numbers" and "steps" (B8u)
                  {"mode": "highlights", "view": "...", "refresh": false} -> {"data": {"kind": "highlights",
                  "highlights": [3 cards], ...}, "error": ...}; loaded when the page opens and cached per view for
                  24 hours (hl_cache.py); "refresh": true asks again. Never cost or usage.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import sys
import traceback
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ask_mci.answer_view import answer_page_data, numbers_table, steps  # noqa: E402
from ask_mci.assistant import Assistant  # noqa: E402
from ask_mci.config import Config, load_config  # noqa: E402
from ask_mci.executors import Executor, make_executor  # noqa: E402
from ask_mci.guardrails import Guardrails  # noqa: E402
from ask_mci.guided import by_topic  # noqa: E402
from ask_mci.highlights import HIGHLIGHTS_QUESTION  # noqa: E402
from ask_mci.highlights import page_data as highlights_page_data  # noqa: E402
from ask_mci.hl_cache import HighlightsCache, view_key  # noqa: E402
from ask_mci.knowledge import load_knowledge  # noqa: E402
from ask_mci.url_contract import parse_view  # noqa: E402

MAX_BODY = 20_000
SAVED_DATA_BANNER = (
    "Answers use a saved copy of the report data. Campaign questions, revenue credit by model and "
    "figures by month or customer country need the published report."
)
LIVE_BANNER = "Live report data: answers read the published Power BI report."
# B8u: a small badge in the header; the full banner text is its hover note.
SAVED_DATA_BADGE = "Saved data"
LIVE_BADGE = "Live report data"
ACCESS_COOKIE = "ask_access"
# The page uses one inline <style> and one inline <script>; everything else is same-origin.
CSP = (
    "default-src 'none'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data:; font-src 'self' data:; connect-src 'self'; base-uri 'none'; form-action 'self'; "
    "frame-ancestors 'none'"
)
NO_ACCESS_PAGE = """<!doctype html><html lang="en"><head><meta charset="utf-8"><title>Insights Assistant</title>
<meta name="viewport" content="width=device-width, initial-scale=1"></head>
<body style="font-family:Segoe UI,system-ui,sans-serif;margin:40px;color:#0B152E">
<h1 style="font-size:22px">Insights Assistant</h1>
<p>This page opens from the <b>Ask</b> button in the report. Please open the report and use that button.</p>
</body></html>"""

PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><title>Insights Assistant</title>
<meta name="viewport" content="width=device-width, initial-scale=1">
<style>
 *{box-sizing:border-box}
 body{margin:0;font-family:"Segoe UI",system-ui,sans-serif;background:#F3F5FA;color:#0B152E;font-size:15px;line-height:1.5}
 header{background:#0B1F4D;color:#fff;padding:16px 28px}
 .hrow{display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap}
 header h1{margin:0;font-size:22px;font-weight:600}
 .tags{display:flex;flex-wrap:wrap;gap:6px;margin-top:8px}
 .tag{font-size:12px;padding:2px 9px;border-radius:10px;background:rgba(255,255,255,.14);color:#fff}
 .badge{font-size:12px;padding:3px 10px;border-radius:10px;background:#fff;color:#0B1F4D;font-weight:600;cursor:help;border:0}
 .badge.live{background:#0E8AA0;color:#fff}
 main{max-width:1000px;margin:20px auto;padding:0 18px}
 .card{background:#fff;border-radius:10px;padding:18px 22px;margin-bottom:16px;box-shadow:0 1px 2px rgba(11,21,46,.06)}
 .warn{background:#FFF4EC;border-left:4px solid #F2660A}
 form{display:flex;gap:10px}
 input{flex:1;padding:11px 14px;border:1px solid #C9D4EE;border-radius:8px;font:inherit}
 input:focus{outline:2px solid #123A99;border-color:#123A99}
 button.ask{background:#123A99;color:#fff;border:0;border-radius:8px;padding:0 22px;font:inherit;font-weight:600;cursor:pointer}
 h2{font-size:13px;text-transform:uppercase;letter-spacing:.05em;color:#59688C;margin:22px 0 10px;font-weight:600}
 .topics{display:grid;grid-template-columns:repeat(2,1fr);gap:14px}
 @media(max-width:720px){.topics{grid-template-columns:1fr}}
 .topic{background:#fff;border-radius:10px;padding:16px 18px;box-shadow:0 1px 2px rgba(11,21,46,.06)}
 .topic.wide{grid-column:1/-1}
 .topic.wide .qlist{display:grid;grid-template-columns:repeat(2,1fr);column-gap:18px}
 @media(max-width:720px){.topic.wide .qlist{grid-template-columns:1fr}}
 .topic h3{margin:0;font-size:16px;color:#123A99}
 .topic .sub{font-size:13px;color:#59688C;margin:2px 0 10px}
 .qbtn{display:block;width:100%;text-align:left;background:none;border:0;border-top:1px solid #EEF2FB;padding:9px 4px;font:inherit;font-size:14px;color:#0B152E;cursor:pointer}
 .qbtn:hover{background:#EEF2FB;color:#123A99}
 .qbtn::after{content:"\\2192";float:right;color:#9AA8C7}
 .answer{border-left:4px solid #123A99}
 .answer.explain{border-left-color:#0E8AA0}
 .q{font-size:13px;color:#59688C}
 .kf{display:flex;align-items:baseline;gap:14px;flex-wrap:wrap;margin:6px 0 4px}
 .kfig{font-size:34px;font-weight:700;color:#123A99;line-height:1.1}
 .khead{font-size:18px;font-weight:600;color:#0B152E;line-height:1.3}
 .oneline{font-size:15px;color:#3B4763;margin:2px 0 12px}
 .cols{display:grid;grid-template-columns:1fr 1fr;gap:14px 22px;margin-top:12px}
 @media(max-width:720px){.cols{grid-template-columns:1fr}}
 .label{font-size:12px;text-transform:uppercase;letter-spacing:.05em;color:#59688C;font-weight:600;margin-bottom:2px}
 .next{margin-top:12px}
 .today{margin-top:12px;background:#EEF8FA;border-radius:8px;padding:8px 12px;font-size:14px}
 .note{background:#F3F5FA;border-radius:8px;padding:10px 12px;margin-top:14px;font-size:13px;color:#3B4763}
 .note div+div{margin-top:4px}
 .ctx{display:flex;flex-wrap:wrap;gap:6px;margin-top:12px}
 .ctx span{font-size:12px;padding:2px 9px;border-radius:10px;background:#EEF2FB;color:#123A99}
 .chips{display:flex;flex-wrap:wrap;gap:8px;margin-top:6px}
 .chip{border:1px solid #C9D4EE;background:#fff;color:#123A99;border-radius:16px;padding:5px 12px;cursor:pointer;font:inherit;font-size:13px}
 .chip:hover{background:#123A99;color:#fff;border-color:#123A99}
 .follow{margin-top:14px}
 .wait{color:#59688C;display:flex;align-items:center;gap:10px}
 .spin{width:16px;height:16px;border:2px solid #C9D4EE;border-top-color:#123A99;border-radius:50%;animation:sp 0.9s linear infinite}
 @keyframes sp{to{transform:rotate(360deg)}}
 .err{color:#B33A00}
 .chart{margin-top:10px;border:1px solid #E3E9F6;border-radius:8px;padding:10px 14px}
 .ctitle{font-size:13px;font-weight:600;color:#0B152E}
 .cnote{font-size:12px;color:#59688C;margin-bottom:6px}
 .bar{display:grid;grid-template-columns:170px 1fr 74px;align-items:center;gap:10px;font-size:13px;padding:2px 0}
 .bar .bl{white-space:nowrap;overflow:hidden;text-overflow:ellipsis;color:#3B4763}
 .bar .bt{background:#F3F5FA;border-radius:3px;height:14px}
 .bar .bf{background:#A9B8DE;height:14px;border-radius:3px}
 .bar .bv{text-align:right;color:#3B4763;font-variant-numeric:tabular-nums}
 .bar.hi .bl,.bar.hi .bv{color:#0B1F4D;font-weight:600}
 .bar.hi .bf{background:#123A99}
 details.nums{margin-top:12px;font-size:13px}
 details.nums summary{cursor:pointer;color:#123A99;font-weight:600}
 details.nums table{border-collapse:collapse;width:100%;margin-top:8px}
 details.nums th{text-align:left;font-size:11px;text-transform:uppercase;letter-spacing:.04em;color:#59688C;border-bottom:1px solid #E3E9F6;padding:4px 6px}
 details.nums td{border-bottom:1px solid #F0F3FA;padding:4px 6px;vertical-align:top}
 details.nums td.n{text-align:right;font-variant-numeric:tabular-nums;white-space:nowrap}
 details.nums ol{margin:4px 0 0;padding-left:20px;color:#3B4763}
 details.nums .label{margin-top:12px}
 .hlhead{display:flex;align-items:baseline;gap:12px;flex-wrap:wrap}
 .hlhead h2{margin:0;color:#0B1F4D;font-size:14px}
 button.hlbtn{margin-left:auto;background:none;color:#123A99;border:1px solid #C9D4EE;border-radius:8px;padding:4px 12px;font:inherit;font-size:13px;cursor:pointer}
 button.hlbtn:hover{background:#EEF2FB}
 button.hlbtn:disabled{opacity:.6;cursor:default}
 .hlnote{font-size:13px;color:#59688C}
 .hl{display:grid;grid-template-columns:repeat(3,1fr);gap:14px;margin-top:10px}
 @media(max-width:820px){.hl{grid-template-columns:1fr}}
 .hcard{background:#F7F9FD;border:1px solid #E3E9F6;border-radius:10px;padding:14px 16px}
 .hmetric{font-size:12px;text-transform:uppercase;letter-spacing:.05em;color:#59688C;font-weight:600}
 .hvalue{font-size:28px;font-weight:600;color:#0B152E;line-height:1.2;margin:4px 0 2px}
 .hchange{font-size:14px;color:#3B4763}
 .hchange .chg{font-weight:600}
 .good{color:#0E8AA0}
 .bad{color:#F2660A}
 .neutral{color:#59688C}
 .hsent{font-size:14px;margin-top:8px;color:#0B152E}
</style></head>
<body>
<header><div class="hrow"><h1>Insights Assistant</h1><button type="button" class="badge" id="badge"></button></div>
 <div class="tags" id="view"></div></header>
<main>
 <div class="card warn" id="warnings" hidden></div>
 <section class="card" id="hlsec"><div class="hlhead"><h2>Top 3 highlights for this view</h2>
  <span class="hlnote">The three facts that matter most for this page, year, comparison, attribution model and filters.</span>
  <button type="button" class="hlbtn" id="hlbtn">Refresh</button></div>
  <div id="hlbox"></div></section>
 <div class="card">
  <form id="f"><input id="qi" maxlength="500" placeholder="Ask about the figures, or how a metric is worked out, e.g. Which channel should get more budget?"><button class="ask">Ask</button></form>
 </div>
 <div id="answers"></div>
 <h2>Questions by topic</h2>
 <div class="topics" id="topics"></div>
</main>
<script>
const VIEW = __VIEW__;
const QS = __QS__;
const TOPICS = __TOPICS__;
const BANNER = __BANNER__;
const BADGE = __BADGE__;
const LIVE = __LIVE__;
const STAGES = ['Reading the question','Reading the report figures','Checking the numbers','Writing the answer'];
function el(tag, cls, text){const e=document.createElement(tag); if(cls) e.className=cls; if(text!==undefined) e.textContent=text; return e;}
function chipRow(list, target){list.forEach(t=>{const b=el('button','chip',t); b.type='button'; b.onclick=()=>ask(t); target.appendChild(b);});}
const tags=[VIEW.page_title, VIEW.year, VIEW.compare, VIEW.attribution_model+' attribution'].concat(Object.entries(VIEW.filters).map(([k,v])=>k.replace('_',' ')+': '+v));
const vh=document.getElementById('view'); tags.forEach(t=>vh.appendChild(el('span','tag',t)));
if(VIEW.warnings.length){const w=document.getElementById('warnings'); w.hidden=false; VIEW.warnings.forEach(t=>w.appendChild(el('div','',t)));}
const badge=document.getElementById('badge'); badge.textContent=BADGE; badge.title=BANNER; badge.setAttribute('aria-label', BADGE+'. '+BANNER);
if(LIVE) badge.classList.add('live');
const tp=document.getElementById('topics');
TOPICS.forEach((t,i)=>{const c=el('div','topic'+(t.questions.length>3 && i===TOPICS.length-1?' wide':'')); c.appendChild(el('h3','',t.title)); c.appendChild(el('div','sub',t.sub));
  const ql=el('div','qlist'); t.questions.forEach(q=>{const b=el('button','qbtn',q.label); b.type='button'; if(q.label!==q.text) b.title=q.text; b.onclick=()=>ask(q.text); ql.appendChild(b);}); c.appendChild(ql); tp.appendChild(c);});
document.getElementById('f').onsubmit = e => {e.preventDefault(); const q=document.getElementById('qi').value.trim(); if(q) ask(q);};
function waiting(box){
  const w=el('div','wait'); w.appendChild(el('span','spin')); const t=el('span','',STAGES[0]+'…'); w.appendChild(t); box.appendChild(w);
  let i=0; const timer=setInterval(()=>{ if(i<STAGES.length-1){ i++; t.textContent=STAGES[i]+'…'; } }, 1600);
  return {done(){ clearInterval(timer); w.remove(); }};
}
async function post(body){
  const r = await fetch('/api/ask',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
  return r.json();
}
function contextRow(box, d){
  if((d.caveats||[]).length){ const nt=el('div','note'); d.caveats.forEach(c=>nt.appendChild(el('div','',c))); box.appendChild(nt); }
  const fc=d.filter_context||{}; const cx=el('div','ctx');
  [fc.period, fc.compare && fc.compare!=='none' && (fc.compare.includes('vs ')?fc.compare:'vs '+fc.compare), fc.attribution_model && fc.attribution_model+' attribution', fc.slice, fc.filters && fc.filters!=='none' && 'Filters: '+fc.filters].filter(Boolean).forEach(t=>cx.appendChild(el('span','',t)));
  box.appendChild(cx);
}
function numbersFold(box, d){
  const rows=d.numbers||[], steps=d.steps||[];
  if(!rows.length && !steps.length) return;
  const det=el('details','nums'); det.appendChild(el('summary','','Show the numbers'));
  if(rows.length){
    const chg=rows.some(r=>r.change); const tb=el('table'); const hr=el('tr'); ['Metric','Slice','Period','Value'].concat(chg?['Change']:[]).forEach(h=>hr.appendChild(el('th','',h))); tb.appendChild(hr);
    rows.forEach(r=>{const tr=el('tr'); tr.appendChild(el('td','',r.metric)); tr.appendChild(el('td','',r.slice)); tr.appendChild(el('td','',r.period)); tr.appendChild(el('td','n',r.value)); if(chg) tr.appendChild(el('td','n',r.change)); tb.appendChild(tr);});
    det.appendChild(tb);
  }
  if(steps.length){ det.appendChild(el('div','label','Steps taken')); const ol=el('ol'); steps.forEach(s=>ol.appendChild(el('li','',s))); det.appendChild(ol); }
  box.appendChild(det);
}
function renderChart(box, ch){
  const c=el('div','chart'); c.appendChild(el('div','ctitle',ch.title)); c.appendChild(el('div','cnote',ch.note));
  ch.bars.forEach(b=>{const r=el('div','bar'+(b.highlight?' hi':'')); r.appendChild(el('div','bl',b.label)); const t=el('div','bt'); const f=el('div','bf'); f.style.width=Math.max(b.width,1)+'%'; t.appendChild(f); r.appendChild(t); r.appendChild(el('div','bv',b.text)); c.appendChild(r);});
  box.appendChild(c);
}
function renderHighlights(box, d){
  const grid=el('div','hl');
  d.highlights.forEach(h=>{
    const c=el('div','hcard'); c.appendChild(el('div','hmetric',h.metric)); c.appendChild(el('div','hvalue',h.value));
    const ch=el('div','hchange');
    if(h.change){ const s=el('span','chg '+h.direction,h.change); s.title={good:'Better',bad:'Worse',neutral:'Neither better nor worse'}[h.direction]||''; ch.appendChild(s); ch.appendChild(document.createTextNode(' '+h.baseline)); }
    else { ch.appendChild(el('span',h.direction,h.baseline)); }
    c.appendChild(ch); c.appendChild(el('div','hsent',h.sentence)); grid.appendChild(c);
  });
  if(!d.highlights.length) box.appendChild(el('div','err','No highlights could be read for this view.'));
  box.appendChild(grid); contextRow(box, d); numbersFold(box, d);
}
function renderAnswer(box, d){
  if(d.kind==='explain'){
    box.classList.add('explain');
    const kf=el('div','kf'); if(d.key_figure) kf.appendChild(el('div','kfig',d.key_figure)); kf.appendChild(el('div','khead',d.headline)); box.appendChild(kf);
    const ex=d.explain||{}; const cols=el('div','cols');
    [['What it means',ex.what_it_means],['How it is worked out',ex.how_worked_out],['How to read it',ex.how_to_read],['Where to find it',ex.where_in_report]].forEach(([l,t])=>{ if(!t) return; const s=el('div'); s.appendChild(el('div','label',l)); s.appendChild(el('div','',t)); cols.appendChild(s); });
    box.appendChild(cols);
    if(ex.todays_figure){ const t=el('div','today'); t.appendChild(el('b','',"Today's figure: ")); t.appendChild(document.createTextNode(ex.todays_figure)); box.appendChild(t); }
  } else {
    const kf=el('div','kf'); if(d.key_figure) kf.appendChild(el('div','kfig',d.key_figure)); kf.appendChild(el('div','khead',d.headline)); box.appendChild(kf);
    if(d.meaning) box.appendChild(el('div','oneline',d.meaning));
    (d.chart||[]).forEach(ch=>renderChart(box, ch));
  }
  if(d.next_step){ const n=el('div','next'); n.appendChild(el('div','label','Suggested next step')); n.appendChild(el('div','',d.next_step)); box.appendChild(n); }
  contextRow(box, d); numbersFold(box, d);
  if((d.follow_ups||[]).length){ const f=el('div','follow'); f.appendChild(el('div','label','Ask next')); const c=el('div','chips'); chipRow(d.follow_ups,c); f.appendChild(c); box.appendChild(f); }
}
const hlbtn=document.getElementById('hlbtn'); const hlbox=document.getElementById('hlbox');
async function loadHighlights(refresh){
  hlbtn.disabled=true; hlbox.replaceChildren(); const w=waiting(hlbox);
  let r; try{ r=await post({mode:'highlights', view:QS, refresh:!!refresh}); }
  catch(err){ w.done(); hlbox.appendChild(el('div','err','The assistant is not reachable.')); hlbtn.disabled=false; return; }
  w.done(); hlbtn.disabled=false;
  if(r.error || !r.data){ hlbox.appendChild(el('div','err', r.error || 'No highlights.')); return; }
  renderHighlights(hlbox, r.data);
}
hlbtn.onclick = () => loadHighlights(true);
async function ask(q){
  const box=el('div','card answer'); box.appendChild(el('div','q',q)); const w=waiting(box);
  document.getElementById('answers').prepend(box); box.scrollIntoView({behavior:'smooth', block:'start'});
  let r;
  try{ r = await post({question:q, view:QS}); }
  catch(err){ w.done(); box.appendChild(el('div','err','The assistant is not reachable.')); return; }
  w.done();
  if(r.error || !r.data){ box.appendChild(el('div','err', r.error || 'No answer.')); return; }
  renderAnswer(box, r.data);
}
loadHighlights(false);
</script></body></html>"""


def is_live(executor: Executor) -> bool:
    """True when answers read the published model (a fallback to the saved data reads as not live)."""
    return executor.name == "powerbi"


def banner_text(executor: Executor) -> str:
    """The badge's hover note: live model, or the saved data (also after a fallback)."""
    return LIVE_BANNER if is_live(executor) else SAVED_DATA_BANNER


def badge_text(executor: Executor) -> str:
    return LIVE_BADGE if is_live(executor) else SAVED_DATA_BADGE


def access_token(code: str) -> str:
    """Cookie value that proves the visitor opened the page with the access code (the code itself is not stored)."""
    return hmac.new(code.encode(), b"ask-mci-access", hashlib.sha256).hexdigest()


def client_ip(headers, peer: str, behind_proxy: bool) -> str:
    """The visitor's IP. Hosted, the platform's front end puts it first in X-Forwarded-For, often with a port."""
    if behind_proxy:
        fwd = (headers.get("X-Forwarded-For") or "").split(",")[0].strip()
        if fwd:
            if fwd.startswith("["):  # [IPv6]:port
                return fwd[1 : fwd.find("]")] if "]" in fwd else fwd
            if fwd.count(":") == 1:  # IPv4:port
                return fwd.split(":")[0]
            return fwd
    return peer


def public_error(err: str | None, hosted: bool) -> str | None:
    """Hosted visitors get plain messages; setup details (API key, status codes) stay in the server log."""
    if not err or not hosted:
        return err
    if err.startswith(("The Anthropic API key", "Anthropic API error", "Could not reach the Anthropic API")):
        sys.stderr.write(f"assistant error: {err}\n")
        return "The assistant cannot answer right now. Please try again in a few minutes."
    return err


class Handler(BaseHTTPRequestHandler):
    assistant: Assistant
    executor: Executor
    cfg: Config = Config()
    guard: Guardrails | None = None
    hl_cache: HighlightsCache = HighlightsCache(None)
    server_version = "InsightsAssistant"
    sys_version = ""

    @classmethod
    def configure(
        cls,
        cfg: Config,
        executor: Executor,
        assistant: Assistant,
        guard: Guardrails | None,
        hl_cache: HighlightsCache | None = None,
    ) -> None:
        cls.cfg, cls.executor, cls.assistant, cls.guard = cfg, executor, assistant, guard
        cls.hl_cache = hl_cache or HighlightsCache(cfg.log_dir)

    @property
    def banner(self) -> str:
        return banner_text(self.executor)

    # -- responses ----------------------------------------------------------------------------------
    def _send(self, code: int, body: bytes, ctype: str, extra: dict | None = None) -> None:
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")  # the access code never leaves in a Referer
        self.send_header("Permissions-Policy", "camera=(), microphone=(), geolocation=(), payment=()")
        self.send_header("Cross-Origin-Opener-Policy", "same-origin")
        self.send_header("Content-Security-Policy", CSP)
        if self.cfg.hosted:
            self.send_header("Strict-Transport-Security", "max-age=31536000")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _json(self, code: int, obj: dict, extra: dict | None = None) -> None:
        self._send(code, json.dumps(obj).encode("utf-8"), "application/json", extra)

    def _plain_http(self) -> bool:
        """Hosted behind HTTPS: a request that reached the front end over plain HTTP."""
        return self.cfg.hosted and (self.headers.get("X-Forwarded-Proto") or "https").lower() == "http"

    def _ip(self) -> str:
        return client_ip(self.headers, self.client_address[0], self.cfg.hosted)

    def _has_access_cookie(self) -> bool:
        if not self.cfg.access_code:
            return True
        jar = SimpleCookie()
        try:
            jar.load(self.headers.get("Cookie") or "")
        except Exception:  # noqa: BLE001  a malformed cookie is just no cookie
            return False
        got = jar.get(ACCESS_COOKIE)
        header = self.headers.get("X-Access-Code") or ""
        return (bool(got) and hmac.compare_digest(got.value, access_token(self.cfg.access_code))) or (
            bool(header) and hmac.compare_digest(header, self.cfg.access_code)
        )

    def _guarded(self, method) -> None:
        """Run a route; an unexpected error is logged on the server and the client gets a plain message."""
        try:
            method()
        except Exception:  # noqa: BLE001
            traceback.print_exc(file=sys.stderr)
            try:
                self._json(500, {"error": "Something went wrong on our side. Please try again."})
            except Exception:  # noqa: BLE001  headers may already be out
                pass

    # -- routes -------------------------------------------------------------------------------------
    def do_GET(self):  # noqa: N802
        self._guarded(self._get)

    def do_HEAD(self):  # noqa: N802
        self._guarded(self._get)

    def do_POST(self):  # noqa: N802
        self._guarded(self._post)

    def _get(self) -> None:
        parts = urlsplit(self.path)
        if parts.path == "/health":
            self._json(
                200,
                {
                    "status": "ok",
                    "executor": self.executor.name,
                    "saved_data": self.executor.name != "powerbi",
                    "model_key_set": bool(os.environ.get("ANTHROPIC_API_KEY")),
                    "knowledge": bool(load_knowledge()),
                },
            )
            return
        if self._plain_http():
            host = self.headers.get("Host") or ""
            self._send(301, b"", "text/plain", {"Location": f"https://{host}{self.path}"})
            return
        path, query = parts.path, parts.query
        code = ""
        if path.startswith("/k/"):  # /k/<code>/ : the access code carried by the report's Ask Base URL
            code, _, rest = path[3:].partition("/")
            path = "/" + rest
        code = code or (parse_qs(query).get("code") or [""])[0]
        if path not in ("/", "/index.html"):
            self._send(404, b"not found", "text/plain")
            return
        extra = None
        if self.cfg.access_code:
            if code and hmac.compare_digest(code, self.cfg.access_code):
                secure = "; Secure" if self.cfg.hosted else ""
                extra = {
                    "Set-Cookie": f"{ACCESS_COOKIE}={access_token(self.cfg.access_code)}; Path=/; "
                    f"Max-Age=43200; HttpOnly; SameSite=Strict{secure}"
                }
            elif not self._has_access_cookie():
                self._send(403, NO_ACCESS_PAGE.encode("utf-8"), "text/html; charset=utf-8")
                return
        view = parse_view(query)

        def js(obj) -> str:  # JSON safe inside a <script> block
            return json.dumps(obj).replace("<", "\\u003c")

        live = is_live(self.executor)
        page = (
            PAGE.replace("__VIEW__", js(view.as_dict()))
            .replace("__QS__", js(query))
            .replace("__TOPICS__", js(by_topic(live=live)))
            .replace("__BANNER__", js(self.banner))
            .replace("__BADGE__", js(badge_text(self.executor)))
            .replace("__LIVE__", js(live))
        )
        self._send(200, page.encode("utf-8"), "text/html; charset=utf-8", extra)

    def _post(self) -> None:
        if urlsplit(self.path).path != "/api/ask":
            self._send(404, b"not found", "text/plain")
            return
        if self._plain_http():
            self._json(403, {"error": "Please open the assistant over https."})
            return
        if not self._has_access_cookie():
            self._json(403, {"error": "This page opens from the Ask button in the report. Please use that button."})
            return
        cfg = self.cfg
        try:
            length = int(self.headers.get("Content-Length", 0))
            if length > MAX_BODY:
                self._json(413, {"error": f"Please keep the question under {cfg.max_question_chars} characters."})
                return
            payload = json.loads(self.rfile.read(length) or b"{}") if length > 0 else {}
            if not isinstance(payload, dict):
                raise ValueError("payload is not an object")
            mode = str(payload.get("mode") or "answer")
            if mode not in ("answer", "highlights"):
                raise ValueError("unknown mode")
            # The highlights button sends no question: the request text is fixed here, not taken from the client.
            question = HIGHLIGHTS_QUESTION if mode == "highlights" else str(payload.get("question", "")).strip()
            view = parse_view(str(payload.get("view", "")))
            refresh = payload.get("refresh") is True
        except (ValueError, json.JSONDecodeError):
            self._json(400, {"error": "bad request"})
            return
        if not question:
            self._json(400, {"error": "empty question"})
            return
        if len(question) > cfg.max_question_chars:
            self._json(400, {"error": f"Please keep the question under {cfg.max_question_chars} characters."})
            return
        key = view_key(view, self.executor.name) if mode == "highlights" else ""
        if mode == "highlights" and not refresh:
            cached = self.hl_cache.get(key)
            if cached is not None:  # a repeat view costs nothing and counts against no limit
                self._json(200, {"data": cached, "error": None})
                return
        if self.guard:
            refusal = self.guard.admit(self._ip())
            if refusal:
                self._json(
                    refusal.status,
                    {"error": refusal.message, "limit": refusal.reason},
                    {"Retry-After": str(refusal.retry_after_s)},
                )
                return
        if mode == "highlights":
            ans = self.assistant.ask(question, view, mode="highlights")
            data = highlights_page_data(ans.data, ans.tool_calls)
            if data is not None:
                data["numbers"], data["steps"] = numbers_table(ans.tool_calls), steps(ans.tool_calls)
                if not ans.error and data["highlights"]:
                    self.hl_cache.put(key, data)
        else:
            ans = self.assistant.ask(question, view)
            data = answer_page_data(ans.data, ans.tool_calls)
        if self.guard:
            self.guard.record_cost(ans.cost_usd)
        # Cost and usage stay on the server (question log, guardrail usage file); the page shows only the answer.
        self._json(200, {"data": data, "error": public_error(ans.error, cfg.hosted)})

    def log_message(self, fmt, *args):  # quieter console; questions are logged by the assistant
        sys.stderr.write(f"{self.address_string()} {(fmt % args)[:200]}\n")


def configure_handler(
    cfg: Config, executor: Executor | None = None, assistant: Assistant | None = None, guard: Guardrails | None = None
) -> type[Handler]:
    """Wire the handler class from config without binding a socket. The local server and the Vercel entry
    (vercel/api/index.py, where the platform runs the handler class itself) both start here."""
    executor = executor or make_executor(cfg=cfg)
    assistant = assistant or Assistant(
        executor,
        model=cfg.model,
        max_tokens=cfg.max_tokens,
        max_question_tokens=cfg.max_question_tokens,
        log_dir=cfg.log_dir,
    )
    if guard is None and cfg.guardrails:
        guard = Guardrails(cfg)
    Handler.configure(cfg, executor, assistant, guard)
    return Handler


def make_server(
    cfg: Config, executor: Executor | None = None, assistant: Assistant | None = None, guard: Guardrails | None = None
) -> ThreadingHTTPServer:
    """Wire the handler from config and bind cfg.host:cfg.port (hosted: 0.0.0.0:$PORT)."""
    configure_handler(cfg, executor, assistant, guard)
    server = ThreadingHTTPServer((cfg.host, cfg.port), Handler)
    server.daemon_threads = True
    return server


def main() -> None:
    cfg = load_config()
    server = make_server(cfg)
    executor = Handler.executor
    where = (
        f"{cfg.host}:{cfg.port} (hosted; open the https address)"
        if cfg.hosted
        else f"http://{cfg.host}:{cfg.port}/?page=overview"
    )
    limits = (
        f"limits: {cfg.rate_per_ip_hour}/visitor/hour, {cfg.daily_questions}/day, ${cfg.daily_spend_usd:.2f}/day"
        if Handler.guard
        else "limits: off"
    )
    print(
        f"Insights Assistant on {where}  (executor: {executor.name}, model: {cfg.model}, {limits}, "
        f"access code: {'on' if cfg.access_code else 'off'}). Ctrl+C stops it.",
        flush=True,
    )
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
