"""The review page: a small local web page for the big first pass over a committee's accounts.

`ngpvan-mcp-review` serves it on 127.0.0.1. It reads and writes the same
local database as the MCP server and makes the same decisions through the
same code (`roster.plan_decision`, `roster.apply_decision`): every change
is previewed in plain words first, then applied in one transaction,
logged with what it changed, written to the audit log, and can be undone.
Nothing here talks to VAN.

Pages:

- `/p/<n>`: the Chat tab, the start page (chat.py). The organizer asks; a
  model answers through the real MCP tools, and a roster change it dry runs
  waits for the person's Confirm tap.
- `/p/<n>/roster`: the Roster tab (flow.py): links to the offices'
  account pages, and who counts, by office. `?part=pick|save` imports accounts that already exist,
  by the program prefix or one at a time; `?part=review` lists the accounts
  waiting on a decision, one tap each.
- `/p/<n>/results`: the Results tab, doors by day and office.
- `/p/<n>?status=...`: every account in the committee, filtered by status,
  with checkboxes for ours, not ours, maybe or merge.
- `/p/<n>/account/<id>`: one account's facts, the lists it was sent, and
  its decisions.
- `/p/<n>/decisions`: the decision log: who, when, why, how things stood
  before and after, with undo as a new entry.

Plain server rendered HTML that works without scripts; with scripts on,
nothing reloads the page (APP_JS). Writes are off unless the config turns
them on (or `--demo --writes` on a throwaway demo copy).
"""

from __future__ import annotations

import functools
import hashlib
import html
import json
import re
import secrets
import sqlite3
import sys
import threading
import time
from base64 import b64encode
from collections.abc import Iterable
from importlib.resources import files
from datetime import date, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import parse_qs, quote, urlencode, urlparse, urlsplit

import anyio

from . import roster as r
from . import rules as rl
from .audit import AuditLog
from .chat import Chat, today, unlogged
from .chat import Item as ChatItem
from .charts import CSS as CHART_CSS
from .config import Config
from .facts import Facts
from .flow import Flow, at
from .names import plural, whole
from .privacy import display_name
from .programs import Program
from .store import ROLES, Kept, Store

CSS = """
body{font:15px/1.45 -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,"Helvetica Neue",Arial,sans-serif;margin:0;
color:#1d2330;background:#f4f6f8;-webkit-text-size-adjust:100%;text-size-adjust:100%}
*,*::before,*::after{box-sizing:border-box}img,pre,table{max-width:100%}
input,textarea,select{font-size:16px}
/* One column for every tab, centered when the window is wider: --in is the space each side of it. The header, the
composer and the message list reach both edges, so they pad by it; a page's main is the column itself. */
html{--col:800px;--in:calc((100% - var(--col))/2)}
header{--side:18px;--l:max(var(--side),var(--in));--r:max(var(--side),var(--in));--line:#0d8b8b;--in-tab:#f4f6f8;background:#fff;
border-bottom:2px solid var(--line);position:sticky;top:0;z-index:5}
header .top{display:flex;align-items:center;gap:14px;height:44px;padding:0 var(--r) 0 var(--l)}header .top a{color:#0f766e}
header .top>b,header .end{padding-top:5px}header .top>b{min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}header .end{margin-left:auto;display:flex;gap:8px;white-space:nowrap}
/* Two levels in one outline: the picked page's tab opens into what it holds, the page itself on Chat, and on Roster and
Results the row of offices, in the picked office's colour. The little curves at the tab's feet are its ::before and ::after. */
nav.tabs{flex:none;display:flex;align-self:flex-end;gap:2px}nav.tabs a{position:relative;display:flex;align-items:center;height:38px;padding:0 11px;
border:2px solid transparent;border-bottom:0;border-radius:10px 10px 0 0;text-decoration:none;font-size:14px;-webkit-tap-highlight-color:transparent}
nav.tabs a:hover{background:#edf6f6}nav.tabs a.on{z-index:1;height:40px;margin-bottom:-2px;border-color:var(--line);background:var(--in-tab);
color:var(--line);font-weight:700}
nav.tabs a.on::before,nav.tabs a.on::after{content:"";position:absolute;bottom:0;width:9px;height:9px;border:0 solid var(--line)}
nav.tabs a.on::before{right:100%;border-width:0 2px 2px 0;border-bottom-right-radius:9px;box-shadow:1px 1px var(--in-tab),2px 2px var(--in-tab),3px 3px var(--in-tab)}
nav.tabs a.on::after{left:100%;border-width:0 0 2px 2px;border-bottom-left-radius:9px;box-shadow:-1px 1px var(--in-tab),-2px 2px var(--in-tab),-3px 3px var(--in-tab)}
header:has(.otabs){--line:var(--oc,#0d8b8b);--in-tab:#fff;border-bottom:1px solid #e2e5ea;padding-bottom:8px}
/* The offices share the page's column, take more when their names need it, and scroll sideways inside the outline. */
.otabs{position:relative;margin:0 var(--r) 0 var(--l);border:2px solid var(--line);border-radius:12px;overflow-x:auto;overflow-y:hidden;
overscroll-behavior-x:contain;scrollbar-width:none}.otabs::-webkit-scrollbar{display:none}
.orow{display:flex;gap:3px;width:max-content;min-width:100%;padding:3px}
.otab{flex:1 1 0;min-width:max-content;height:38px;padding:0 12px;display:flex;align-items:center;justify-content:center;gap:6px;border-radius:8px;
background:linear-gradient(var(--c),var(--c)) 0 100%/100% 0 no-repeat;color:var(--c);font-weight:700;font-size:14px;text-decoration:none;white-space:nowrap;
-webkit-tap-highlight-color:transparent}.otab:hover{background-color:#edf0f4}
.otab.on{background-color:transparent;background-size:100% 100%;color:#fff}
.otab:focus-visible{outline:2px solid var(--c);outline-offset:-2px}.otab.on:focus-visible{outline-color:#fff;outline-offset:-4px}
.otab span{max-width:220px;overflow:hidden;text-overflow:ellipsis}
.otab b{min-width:18px;padding:0 5px;border-radius:9px;background:var(--c);color:#fff;font-size:12px;line-height:18px;text-align:center}
.otab.on b{background:#fff;color:#1d2330}
.otab i{position:absolute;width:1px;height:1px;overflow:hidden;clip-path:inset(50%)}
main[aria-busy]{opacity:.5}
.panel{background:#fff;border:1px solid #e2e5ea;margin:16px 0}nav.sub+.panel{margin-top:0}.panel>h3{margin:0;padding:8px 10px;background:var(--oc,#2b3a4a);color:#fff;
font-size:15px}.panel>h3 small{color:#fff;font-weight:600;margin-left:4px}.panel>p,.panel>h4{margin:8px 10px}.panel>.rvlist{border:0}
/* An office's own colour, wherever it's named: its title bar, the bar down a row's side, its column and its name. */
.panel[data-oc]{border-color:var(--oc)}.rvrow[data-oc]{border-left:8px solid var(--oc);padding-left:10px;padding-right:10px;
background:color-mix(in srgb,var(--oc) 9%,#fff)}.rvlist:has(>.rvrow[data-oc]){padding:0}.how .rvrow[data-oc]{border-top:0;margin-top:8px;padding:10px}
.rvrow[data-oc]+.rvrow[data-oc]{border-top:1px solid #fff}.how .rvrow[data-oc] .rvwho>b,.how .rvrow[data-oc] a.pg{color:var(--oc)}
.ofc{padding:1px 6px;border-radius:4px;background:var(--oc);color:#fff;font-weight:700;white-space:nowrap}
main.results .scroll th{background:var(--oc)}main.results .scroll th{color:#fff}main.results .box,.box.how{border-top:4px solid var(--oc)}
nav.sub{display:flex;gap:16px;justify-content:flex-end;margin:-8px 0 8px;font-size:13px}
main{padding:14px 18px;max-width:calc(var(--col) + 36px);margin:0 auto}
.msg.me,.msg.bot{border:0;margin:10px 0;padding:10px 12px;border-radius:12px;max-width:88%;min-width:0;
overflow-wrap:anywhere}.msg.bot.review{max-width:100%}
.rvrow{display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:4px 8px;padding:8px 0;
border-top:1px solid #e2e5ea}.rvwho{flex:1 1 150px;min-width:0}.rvwho small{display:block}.rvacts{display:flex;gap:6px}
.rvacts .btn,.rvacts .btn2{margin:0;padding:6px 10px}a.rvall{font-weight:600;white-space:nowrap}
.msg.bot a{color:#0f766e}
.msg.me{background:#0f766e;color:#fff;margin-left:auto;width:fit-content;border-bottom-right-radius:3px}
.msg.bot{background:#fff;border-left:3px solid #0f766e;border-radius:3px 12px 12px 12px;box-shadow:0 1px 2px #0001}
.msg.bot p{margin:0 0 6px}.msg.bot ul,.msg.bot ol{margin:4px 0 6px 18px;padding:0}.msg.note{border-left-color:#9aa3b2}
.msg.confirm{border-left-color:#d97706}.msg.confirm .tag{font-weight:700;color:#b45309}.msg.done .tag{color:#5b6475}
code.tool{background:#e6f4f1;color:#0f5f58;padding:0 4px;border-radius:4px;font-size:13px}
details.calls{border:0;background:#f4f6f8;margin:6px 0 0;padding:4px 8px;border-radius:8px}details.calls summary{
font-weight:600;font-size:13px;color:#0f766e}.call{padding:4px 0;border-top:1px solid #e2e5ea;font-size:13px}
.call details{border:0;margin:2px 0;padding:0;background:none}.call summary{font-weight:400;font-size:12px;color:#5b6475}
.call pre{max-height:260px;overflow:auto;background:#1d2330;color:#e6e9ef;padding:8px;border-radius:6px;font-size:11px}
code.args{font-size:12px;color:#5b6475;overflow-wrap:anywhere}b.err{color:#b91c1c}small.took{display:block;
color:#9aa3b2;font-size:11px;margin-top:4px}
.chips{display:flex;flex-wrap:wrap;gap:6px;margin:10px 0}.chips button{border:1px solid #0f766e;color:#0f766e;
background:#fff;border-radius:16px;padding:6px 12px;min-height:0;font:inherit;font-size:14px;cursor:pointer;
max-width:100%;white-space:normal;text-align:left}
form.ask{flex:none;background:#fff;border-top:1px solid #e2e5ea;padding:8px 10px;display:flex;gap:8px}form.ask textarea{flex:1 1 auto;
min-width:0;width:100%;font:inherit;font-size:16px;padding:8px;border:1px solid #c9ced8;border-radius:10px;
resize:none;height:42px}form.ask .btn{margin:0;flex:none}
.banner{display:block;background:#fff7e6;border:1px solid #f3d19b;border-radius:10px;padding:8px 12px;color:#7c4a03;
text-decoration:none;margin:4px 0 10px}.banner b{color:#b45309}
.typing span{display:inline-block;width:7px;height:7px;margin-right:3px;border-radius:50%;background:#0f766e;
animation:blink 1.2s infinite}.typing span:nth-child(2){animation-delay:.2s}.typing span:nth-child(3){animation-delay:.4s}
@keyframes blink{0%,80%,100%{opacity:.2}40%{opacity:1}}
nav.seg{display:flex;background:#e6e9ef;border-radius:10px;padding:3px;margin:4px 0 10px}nav.seg a{flex:1;
text-align:center;padding:7px 4px;border-radius:8px;color:#1d2330;text-decoration:none;font-size:14px}
nav.seg a.on{background:#fff;font-weight:600;box-shadow:0 1px 2px #0002}
.ferr{display:inline-block;color:#b91c1c;font-size:13px;margin:2px 6px}.toast{position:fixed;left:12px;right:12px;max-width:var(--col);margin:0 auto;
bottom:64px;background:#1d2330;color:#fff;padding:10px 12px;border-radius:10px;z-index:9;font-size:14px}
html{overflow-anchor:none}table{border-collapse:collapse;width:100%;background:#fff}
th,td{border-bottom:1px solid #e2e5ea;padding:6px 8px;text-align:left;vertical-align:top}
th{background:#eef0f4;font-weight:600}small,.muted{color:#5b6475}.box{background:#fff;padding:12px;
margin:10px 0;border:1px solid #e2e5ea}.msg{background:#e2f0ff;padding:8px 12px;border:1px solid #b9d6fb}
.warn{background:#fff1c9;padding:8px 12px}form.inline{display:inline}button{padding:4px 10px}
.filters a{margin-right:10px}.side td{white-space:nowrap}
.opts label{display:block;padding:5px 2px;border-bottom:1px solid #eef0f4}.opts label small{display:block;margin-left:24px}
details{background:#fff;border:1px solid #e2e5ea;margin:8px 0;padding:6px 10px}summary{font-weight:600;cursor:pointer;
padding:4px 0}.big{font-size:20px;font-weight:600}.flag{font-size:12px;padding:1px 6px;border-radius:8px;
background:#e2f0ff;margin-left:4px;line-height:1.9}td{overflow-wrap:anywhere}.flag.bad{background:#fbdada}.flag.new{background:#d6f5df}
.card{background:#fff;border:1px solid #e2e5ea;padding:8px 10px;margin:6px 0}.card ul{margin:4px 0 6px 18px;padding:0}
.card form{display:inline-block;margin:2px 6px 2px 0}input[type=text]{width:100%;max-width:340px;box-sizing:border-box;
padding:6px}button{min-height:34px}.save{background:#eef6ee;border-color:#b7dcb7}
.steps{list-style:none;display:flex;gap:4px;padding:0;margin:4px 0;overflow-x:auto}.steps li a{display:block;
padding:5px 8px;border-radius:14px;background:#e6e9ef;color:#1d2330;text-decoration:none;white-space:nowrap;font-size:13px}
.steps li.on a{background:#1d2330;color:#fff}.steps li.done a{background:#d6f5df}.steps span{font-weight:700}
.btn,.btn2{display:inline-block;padding:8px 14px;border-radius:6px;border:1px solid #0f766e;background:#0f766e;
color:#fff;text-decoration:none;font:inherit;cursor:pointer;margin:3px 4px 3px 0}.btn2{background:#fff;color:#0f766e}
.btn.big{font-size:18px;padding:12px 20px}.navbtns{display:flex;justify-content:space-between;margin:16px 0}
.sticky{position:fixed;left:0;right:0;bottom:0;z-index:5;background:#0f5f58;color:#fff;
padding:8px max(18px,var(--in)) max(8px,env(safe-area-inset-bottom));display:flex;justify-content:space-between;align-items:center;
gap:8px;flex-wrap:wrap}.sticky .btn{margin:0;background:#fff;color:#064f50;border-color:#fff}
main:has(.sticky){padding-bottom:84px}
.segs{display:flex;flex-wrap:wrap;align-items:center;gap:2px;margin:8px 0;padding:4px;background:#edf6f6;
border-top:1px solid #d5e5e5}.segs>span{color:#5b6475;font-size:13px;margin:0 6px 0 4px}
.segs a,.segs label{display:inline-flex;align-items:center;padding:7px 10px;border:1px solid transparent;color:#202124;
text-decoration:none;font-weight:600;font-size:14px;cursor:pointer;white-space:nowrap}
.segs a:hover,.segs label:hover{background:#fff}.segs input{position:absolute;opacity:0;width:1px;height:1px}
.segs .on,.segs label:has(input:checked){background:#fff;border-color:#0d8b8b;color:#064f50;
box-shadow:inset 0 -3px 0 #0d8b8b}.segs label:has(input:focus-visible){outline:2px solid #0d8b8b}
label.prefix{display:block;margin:8px 0 2px}label.prefix b{display:block;margin-bottom:4px}
label.prefix input{max-width:260px;font-weight:600;letter-spacing:.02em}
.suggest{display:flex;flex-wrap:wrap;align-items:center;gap:6px 10px;margin:6px 0}.suggest .btn2{margin:0}
.rvhead{display:flex;flex-wrap:wrap;justify-content:space-between;align-items:center;gap:6px 10px;margin-bottom:8px}
.rvhead p{margin:0;flex:1 1 260px}.rvhead .btn2{margin:0}main a{color:#0f766e}
.bulk{display:flex;flex-wrap:wrap;align-items:center;gap:6px}.bulk form{display:inline}.bulk .btn,.bulk .btn2{margin:0}.rvlist{background:#fff;border:1px solid #e2e5ea;padding:0 10px}.rvlist .rvrow:first-child{
border-top:0}.rvlist .rvwho a{color:#0f766e}
.acct{display:flex;flex-wrap:wrap;gap:2px 10px;background:#fff;border-bottom:1px solid #e2e5ea;padding:8px}
.acct>label{display:flex;gap:10px;align-items:flex-start;flex:1 1 240px}.acct>label input{margin-top:4px;
transform:scale(1.3)}.acct>label span{flex:1}.acct .acts{display:flex;gap:10px;align-items:center;flex-wrap:wrap;
margin-left:30px;font-size:13px}.acct .acts .btn2{padding:3px 10px;min-height:0;margin:0}.acct .more{font-size:12px}
.joinbox{color:#5b6475}.sticky .btn2{margin:0}[hidden]{display:none!important}
.filterbox input[type=text]{max-width:none;margin:4px 0}.bulk{margin:8px 0}.inline{display:inline}label.inline{display:inline}
.person{background:#fff;border-bottom:1px solid #e2e5ea;padding:8px}.person select{margin-top:4px}.scroll{overflow-x:auto}
h4{margin:14px 0 4px}h3.who{margin-bottom:0}.rvrow .num{white-space:nowrap}
a.pg{color:#0f766e;font-weight:600;text-decoration:none}.msg.bot p:not(.because)>a.pg+a.pg{margin-left:12px}
.how{padding:14px}.how h3{margin:0 0 12px;font-size:19px}.flow{display:flex;gap:8px;margin:0 0 12px;padding:0;list-style:none}
.flow li{flex:1 1 0;background:#ecf5f5;border-radius:8px;padding:10px;font-size:14px;position:relative}.flow li b{display:block}
.flow li+li{margin-left:22px}.flow li+li:before{content:"→︎";position:absolute;left:-26px;width:22px;text-align:center;
top:50%;transform:translateY(-50%);color:#0f766e;font-size:18px}.how .rvrow{padding:10px 0}.how .rvrow a.pg{padding:6px 0}
.see{display:flex;gap:14px;align-items:center;background:#fff7e3;border:1px solid #f0d9a0;border-radius:8px;padding:10px;margin-top:8px}
.see img{display:block;width:190px;height:128px;object-fit:cover;object-position:left top;border:1px solid #c9ced8;box-sizing:border-box}
.see a.pg{display:block}.see small{display:block;margin-top:6px}.see>a{flex:none}
.flag.made{background:#d6f5e3;color:#0b5a40;white-space:nowrap}.flag.made[data-oc]{background:var(--oc);color:#fff}h3.off{margin:18px 0 6px}h3.off small{font-weight:600}
.flag.none{background:#e6e9ef}#find{scroll-margin-top:112px}#found .flag{display:inline-block;margin-left:0}#found .acct input[disabled]{opacity:.35}p.pages a.pg{margin-right:14px}
#adds{display:flex;flex-wrap:wrap;gap:8px;align-items:center;margin:8px 0;padding:10px;background:#fff;border:1px solid #e2e5ea}
#adds select{height:40px;font-size:16px;padding:0 6px}#adds input[type=text]{flex:1 1 160px;height:40px;font-size:16px;max-width:none}#adds .btn{margin:0}
.because{border-top:1px solid #e2e5ea;padding-top:8px;color:#5b6475;font-size:13px}
@media (max-width:560px){.flow{flex-direction:column;gap:26px}.flow li+li{margin-left:0}.flow li+li:before{left:0;width:100%;top:-13px;
transform:translateY(-50%) rotate(90deg)}.see{flex-direction:column;align-items:stretch}.see>a:first-child{width:100%}.see img{width:100%;height:auto;aspect-ratio:3/2}}
.fields{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:8px 12px}
.fields label b{display:block;margin-bottom:3px;font-size:14px}.fields input[type=text],.fields select{width:100%;
max-width:none;height:38px;padding:6px;border:1px solid #c9ced8;border-radius:6px;background:#fff;color:#1d2330}.fields select{padding:0 6px}
.rvrow.stray{flex-wrap:wrap}.stray .rvwho,.outof .rvwho{flex:1 1 100%}.stray .rvwho span,.outof .rvwho span{display:block;margin:2px 0 4px}
.rvask{flex:1 1 100%;display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap}
p.tag{font-weight:700;color:#b45309;margin-top:0}.dec p{margin:4px 0}.dhead small{display:block}
.dec details{border:0;padding:0;margin:4px 0;background:none}.dec summary{font-size:13px;color:#0f766e}
.dec form.inline{display:flex;gap:6px;align-items:center;margin-top:6px}.dec form input{flex:1;min-width:0}
.dec form .btn2{margin:0;flex:none}.sides{display:grid;grid-template-columns:repeat(auto-fit,minmax(180px,1fr));gap:4px 16px;
font-size:14px}ul.facts{margin:4px 0 4px 18px;padding:0}
.steps i{font-style:normal}
/* The Chat tab is an app shell: the header and the composer stay put and only #list scrolls. It hangs on main.chat, so
switching tabs turns it on and off. --vt and --vh follow the visible area, which an iPhone's keyboard shrinks. */
html:has(>body>main.chat){height:100%;overflow:hidden;overscroll-behavior:none}
body:has(>main.chat){position:fixed;top:var(--vt,0px);left:0;right:0;width:min(100%,var(--vw,100%));height:100vh;height:100dvh;height:var(--vh,100dvh);
overflow:hidden;display:flex;flex-direction:column}
body:has(>main.chat)>header{position:relative;flex:none;padding-top:env(safe-area-inset-top);
--l:max(var(--side),var(--in),env(safe-area-inset-left));--r:max(var(--side),var(--in),env(safe-area-inset-right))}
body:has(>main.chat)>header,form.ask{touch-action:pinch-zoom}
main.chat{flex:1;min-height:0;max-width:none;margin:0;padding:0;display:flex;flex-direction:column}
#list{--side:18px;flex:1;min-height:0;overflow-y:auto;overscroll-behavior:contain;padding:14px max(var(--side),var(--in),
env(safe-area-inset-right)) 14px max(var(--side),var(--in),env(safe-area-inset-left))}
#list>.msg{max-width:min(88%,637px)}#list.pending .chips{display:none}
main.chat form.ask{padding:8px max(10px,var(--in),env(safe-area-inset-right)) max(8px,env(safe-area-inset-bottom)) max(10px,
var(--in),env(safe-area-inset-left))}html[data-kb] main.chat form.ask{padding-bottom:8px}
form.ask textarea{touch-action:pan-y pinch-zoom;overscroll-behavior:contain}
@media (max-width:640px){.steps li:not(.on) i{display:none}.steps li a{padding:5px 10px}body{font-size:14px}main{padding:10px}header{--side:10px}
header .top{gap:6px}nav.tabs{gap:0}nav.tabs a{padding:0 9px}.orow{gap:1px}.otab{gap:4px;padding:0 7px}
nav.sub{margin-top:-4px}.sticky{padding-left:10px;padding-right:10px}
#list{--side:10px;padding-top:10px}
.segs a,.segs label{padding:6px 8px;font-size:13px}th,td{padding:5px 4px}.hide-s{display:none}h2{font-size:19px}}
@media (max-width:836px){.orow{min-width:100%}}
.msg.bot.charted{max-width:min(100%,680px)}.msg.charted>p,.msg.charted>ul{color:#5b6475;font-size:13px}details.nums{border:0;background:none;margin:0;padding:0}details.nums summary{
font-size:13px;color:#0f766e}details.nums p,details.nums ul{font-size:13px}
"""

# Every page works as plain links and forms. With scripts on, nothing reloads the page: links and forms fetch the
# next page and patch the live one node by node (so scroll, focus and open sections stay put), ticks save in the
# background and show at once, filters apply as you type, and the tabs switch in place, each keeping its scroll.
APP_JS = r"""<script>(function(){
if(!window.fetch||!window.DOMParser||!history.pushState)return;
var D=document,tabs={},seq=0,timer;
function main(){return D.querySelector('main')}
// what scrolls: the message list on the Chat tab, the page on the others
function list(){return D.getElementById('list')}
function top(){var l=list();return l?l.scrollTop:scrollY}
// A phone's browser may rest a page a little above 0 to clear its own toolbar. Moving that one to 0 would put the header
// under the toolbar, so only a page that has moved down goes back up.
function home(){if(scrollY>0)scrollTo(0,0)}
function setTop(y){var l=list();if(l){home();l.scrollTop=y}else scrollTo(0,y)}
function tabOf(m){return (m||main()).className}
function pageKey(u){u=new URL(u,location.href);return u.pathname+'|'+(u.searchParams.get('part')||'')+'|'+officeIn(u)}
function officeIn(u){return new URL(u,location.href).searchParams.get('office')||''}
// The office tabs: the picked one is kept in view, the outline takes its colour, and last remembers it for the pages that
// have none. When the pick changes on a wide screen its colour fills up from the bottom; never on a first load.
var last='';
function office(){var on=D.querySelector('.otabs .on');return on?on.dataset.office:null}
function bar(was){var b=D.querySelector('.otabs'),on=b&&b.querySelector('.on');if(!on)return;last=on.dataset.office;
 D.querySelector('header').style.setProperty('--oc',on.style.getPropertyValue('--c'));
 b.scrollLeft=on.offsetLeft-(b.clientWidth-on.offsetWidth)/2;
 if(was==null||was===last||!on.animate||calm()||innerWidth<=640)return;
 on.animate([{backgroundSize:'100% 0'},{backgroundSize:'100% 100%'}],{duration:300,easing:'cubic-bezier(.3,0,.2,1)'})}
function mark(a){var on=D.querySelector('.otabs .on');if(on){on.classList.remove('on');on.removeAttribute('aria-current')}
 a.classList.add('on');a.setAttribute('aria-current','page')}
function pickOffice(a){var was=office();mark(a);bar(was);main().setAttribute('aria-busy','true');
 go(a.href,{push:1,get:1}).catch(function(x){if(!a.classList.contains('on'))return;   // it failed: back to the office on the page
  var o=officeIn(location.href),old=[].filter.call(D.querySelectorAll('.otab'),function(t){return t.dataset.office===o})[0]||D.querySelector('.otab');
  mark(old);bar();main().removeAttribute('aria-busy');toast(why(x))})}
function key(n){return n.nodeType===1?n.getAttribute('data-k'):null}
function morph(a,b){
 if(a.nodeType!==1){if(a.nodeValue!==b.nodeValue)a.nodeValue=b.nodeValue;return}
 var i,at,keep=a.tagName==='DETAILS'?'open':'';
 for(i=0;i<b.attributes.length;i++){at=b.attributes[i];
  if(at.name!==keep&&a.getAttribute(at.name)!==at.value)a.setAttribute(at.name,at.value)}
 for(i=a.attributes.length-1;i>=0;i--){at=a.attributes[i];if(at.name!==keep&&!b.hasAttribute(at.name))a.removeAttribute(at.name)}
 if(a.tagName==='INPUT'){if(a.type==='checkbox'||a.type==='radio')a.checked=b.hasAttribute('checked');
  else if(a!==D.activeElement)a.value=b.getAttribute('value')||''}
 if(a.tagName==='OPTION')a.selected=b.hasAttribute('selected');
 if(a.tagName==='TEXTAREA'){if(a!==D.activeElement)a.value=b.textContent;return}
 var ks={},c,cur,n,k,m,x;
 for(c=a.firstChild;c;c=c.nextSibling)if(key(c))ks[key(c)]=c;
 cur=a.firstChild;
 for(n=b.firstChild;n;n=n.nextSibling){k=key(n);m=k&&ks[k];
  if(m){if(m!==cur)a.insertBefore(m,cur);else cur=cur.nextSibling;delete ks[k];morph(m,n)}
  else if(cur&&!key(cur)&&cur.nodeType===n.nodeType&&cur.nodeName===n.nodeName){x=cur;cur=cur.nextSibling;morph(x,n)}
  else a.insertBefore(D.importNode(n,true),cur)}
 while(cur){x=cur.nextSibling;a.removeChild(cur);cur=x}}
function parse(t){return new DOMParser().parseFromString(t,'text/html')}
function toast(text){var t=D.createElement('div');t.className='toast';t.textContent=text;D.body.appendChild(t);
 setTimeout(function(){t.remove()},4000)}
function note(el,text){var old=el.parentNode&&el.parentNode.querySelector('.ferr');if(old)old.remove();
 var s=D.createElement('span');s.className='ferr';s.textContent=text;el.insertAdjacentElement('afterend',s);
 setTimeout(function(){s.remove()},6000)}
// Put a fetched page in: the same page is patched in place; another page replaces the content from the top.
function put(doc,url,fresh){var nm=doc.querySelector('main'),om=main(),h=doc.querySelector('header'),was=office();
 if(h){morph(D.querySelector('header'),h);bar(was)}if(doc.title)D.title=doc.title;if(!nm)return;
 if(fresh||tabOf(nm)!==tabOf(om)||pageKey(url)!==pageKey(location.href)){delete tabs[tabOf(nm)];
  om.replaceWith(D.importNode(nm,true));setTop(0);pad();resume();return}
 var msg=nm.querySelector(':scope > p.msg');if(msg){msg.remove();toast(msg.textContent)}
 morph(om,nm);pad();resume()}
// room under the page for the fixed bar at the bottom, so nothing sits hidden under it
function pad(){var m=main(),b=m&&m.querySelector('.sticky');if(m)m.style.paddingBottom=b?(b.offsetHeight+16)+'px':''}
addEventListener('resize',pad);pad()
function go(url,o){o=o||{};var my=o.get?++seq:0;
 return fetch(url,{method:o.body?'POST':'GET',body:o.body,credentials:'same-origin'}).then(function(r){
  return r.text().then(function(t){var x={r:r,doc:parse(t)};if(!r.ok)throw x;return x})}).then(function(x){
  if(o.get&&my!==seq)return;                     // a newer filter or search took over
  var moved=!o.body||x.r.redirected,to=moved?x.r.url:location.href;
  put(x.doc,to,o.body&&!x.r.redirected);if(o.hash)jump(o.hash);
  if(moved&&to!==location.href)history[o.push?'pushState':'replaceState']({},'',to)})}
function jump(h){var el=D.getElementById(h.slice(1));if(!el)return;if(el.tagName==='DETAILS')el.open=true;
 el.scrollIntoView()}
function why(x){if(x&&x.r&&x.r.status===403)return 'This page is out of date. Reload it and try again.';
 var w=x&&x.doc&&x.doc.querySelector('main .warn');return w?w.textContent:'That didn’t go through. Try again.'}
function header(){fetch(location.href,{credentials:'same-origin'}).then(function(r){return r.text()}).then(function(t){
 var h=parse(t).querySelector('header');if(h)morph(D.querySelector('header'),h)})}
// A link in the page that names a tab pulses that tab, so the eye follows the switch.
function pulse(want){var a=D.querySelector('nav.tabs a[data-tab='+want+']');
 if(!a||!a.animate||matchMedia('(prefers-reduced-motion: reduce)').matches)return;
 a.animate([{backgroundColor:'#bfe3e3',boxShadow:'0 0 0 0 rgba(13,139,139,.55)'},
  {backgroundColor:'#fff',boxShadow:'0 0 0 9px rgba(13,139,139,0)'}],
  {duration:650,iterations:2,easing:'ease-out'})}
function switchTab(want,href,link){++seq;main().removeAttribute('aria-busy');var cur=tabOf(),   // an office still loading gives way
 to=new URL(href,location.href).href;if(link)pulse(want);
 if(want===cur){if(link?to!==location.href:pageKey(to)!==pageKey(location.href))go(to,{push:1,hash:new URL(to).hash});else setTop(0);return}
 var o=D.querySelector('.otabs'),c=tabs[want];tabs[cur]={node:main(),y:top(),url:location.href,bar:o&&o.cloneNode(true)};
 D.querySelectorAll('nav.tabs a').forEach(function(a){a.className=a.dataset.tab===want?'on':''});
 // a link asks for its own address, such as a filter; and the office picked on one tab is the other's too
 if(c&&(link?c.url!==to:c.bar&&officeIn(c.url)!==officeIn(to))){delete tabs[want];c=null}
 if(!c){go(to,{push:1,hash:new URL(to).hash});return}
 main().replaceWith(c.node);history.pushState({},'',c.url);if(o)o.remove();if(c.bar){D.querySelector('header').appendChild(c.bar);bar()}room();setTop(c.y);delete tabs[want];
 if(want==='chat'){header();return}
 fetch(c.url,{credentials:'same-origin'}).then(function(r){return r.text()}).then(function(t){   // catch up quietly
  if(tabOf()===want&&location.href===c.url)put(parse(t),c.url,false)})}
// the chat
// A new message is brought up to just under the tabs and read down from there, never by jumping to the end. The
// tail, last in the list, gives a short last turn room to sit at the top. The suggestions hide while an answer is on
// its way, then sit right under it.
var held;
function calm(){return matchMedia('(prefers-reduced-motion: reduce)').matches}
function gap(el){return el.getBoundingClientRect().top-list().getBoundingClientRect().top-8}   // 0: just under the tabs
function room(){var l=list(),t=D.getElementById('tail');if(!l||!t||!held||!held.isConnected)return;
 t.style.height=Math.max(0,l.clientHeight-8-(parseFloat(getComputedStyle(l).paddingBottom)||0)-
  (t.getBoundingClientRect().top-held.getBoundingClientRect().top))+'px'}
function show(el){if(!el)return;held=el;if(!el.isConnected)return;room();
 list().scrollTo({top:Math.max(0,list().scrollTop+gap(el)),behavior:calm()?'auto':'smooth'})}
function seen(el){if(!el.isConnected)return true;var y=gap(el);return y>=-10&&y<list().clientHeight-60}
// An iPhone's keyboard shrinks and may pan the visible area, not the page, so the shell follows visualViewport. A
// pinch zoom shrinks it too; then the shell keeps its size. A page shown smaller than its layout can show less than the
// layout's width, so the width follows as well.
function fit(){var v=window.visualViewport,h=D.documentElement;if(!v||v.scale>1.01)return;
 var at=list()&&held&&held.isConnected&&Math.abs(gap(held))<3;
 h.style.setProperty('--vh',v.height+'px');h.style.setProperty('--vw',v.width+'px');h.style.setProperty('--vt',Math.max(0,v.offsetTop)+'px');
 h.toggleAttribute('data-kb',innerHeight-v.height>120);
 if(!list())return;home();room();if(at)list().scrollTop+=gap(held)}
// The sizes can still be moving when the event comes (a keyboard sliding, a page changing scale), so it looks once more.
var later;function follow(){fit();clearTimeout(later);later=setTimeout(fit,300)}
if(window.visualViewport){visualViewport.addEventListener('resize',follow);visualViewport.addEventListener('scroll',fit)}
addEventListener('resize',follow);follow();
function add(log,h){var d=D.createElement('div'),first;d.innerHTML=h;first=d.firstElementChild;
 while(d.firstChild)log.appendChild(d.firstChild);return first}
// A question or a tap goes with an id the page makes up, and the server runs each id once. So when the reply is lost (the
// phone put the browser to sleep, the connection dropped) the page asks what became of the id, and sends it again only
// if it never arrived. It looks at once, whenever the page wakes, and in between with growing waits.
function newId(){var a=new Uint8Array(12);crypto.getRandomValues(a);
 return Array.prototype.map.call(a,function(x){return ('0'+x.toString(16)).slice(-2)}).join('')}
function read(r){var out={say:'You’ve been signed out. Reload the page.'};
 if(r.type==='opaqueredirect'||r.status===401)throw out;if(r.status>=500)throw {};
 return r.text().then(function(t){var j;try{j=JSON.parse(t)}catch(e){throw out}
  if(!r.ok)throw {say:'This page is out of date. Reload the page.'};return j})}
function call(url,id,data,waiting){return new Promise(function(ok,no){
 var over,busy,timer,wait=1000,bad=0,began=Date.now();if(data)data.set('id',id);
 function end(f,v){if(over)return;over=1;clearTimeout(timer);D.removeEventListener('visibilitychange',wake);
  removeEventListener('pageshow',wake);removeEventListener('online',wake);f(v)}
 function got(r){if(r.state==='done')end(ok,r);return r}
 function lost(x){if(x&&x.say)end(no,x);else bad=bad||Date.now()}
 function post(){return fetch(url,{method:'POST',body:data,headers:{'X-Chat':'1'},credentials:'same-origin',
  redirect:'manual'}).then(read).then(got)}
 function look(){if(over||busy||D.hidden)return;clearTimeout(timer);busy=1;
  var stop=new AbortController(),late=setTimeout(function(){stop.abort()},10000);
  fetch(url.replace(/[^/]*$/,'turn')+'?id='+id,{headers:{'X-Chat':'1'},credentials:'same-origin',redirect:'manual',
   cache:'no-store',signal:stop.signal}).then(read).then(function(r){bad=0;got(r);
   if(r.state==='unknown'){if(data)post().catch(lost);else end(no,{})}}).catch(lost).finally(function(){
   clearTimeout(late);busy=0;if(over)return;var now=Date.now();
   if(bad&&now-bad>30000||now-began>300000){end(no,{});return}
   timer=setTimeout(look,wait);wait=Math.min(wait*1.5,8000)})}
 function wake(){if(D.hidden)return;wait=1000;bad=0;look()}
 D.addEventListener('visibilitychange',wake);addEventListener('pageshow',wake);addEventListener('online',wake);
 if(waiting)look();else post().then(function(r){if(r.state==='running')look()},function(x){lost(x);look()})})}
function dots(id){var w=D.createElement('div');w.className='msg bot typing';w.dataset.turn=id;
 w.innerHTML='<span></span><span></span><span></span>';return w}
function ask(f){var q=f.q.value.trim(),log=main().querySelector('#log');if(!q||f.busy)return;
 var me=D.createElement('div'),id=newId(),w=dots(id);me.className='msg me';me.textContent=q;log.appendChild(me);
 log.appendChild(w);var data=new URLSearchParams(new FormData(f));f.q.value='';answer(f,log,me,w,id,data)}
// Wait for a question's answer. When it lands, the question stays at the top with the answer under it; if they
// scrolled away, go to the answer.
function answer(f,log,me,w,id,data,waiting){f.busy=1;w.live=1;log.parentNode.classList.add('pending');show(me);
 function land(h){if(!log.contains(w))return;var here=seen(me);w.remove();log.parentNode.classList.remove('pending');
  var a=add(log,h);show(here?me:a);return a}
 call(f.getAttribute('action'),id,data,waiting).then(function(r){f.busy=0;land(r.html)},function(x){f.busy=0;
  var a=land('<div class="msg bot note"><p>'+(x.say||'The connection dropped and the answer didn’t come back.')+
   '</p><button type=button class=btn2 '+(x.say?'data-reload>Reload':'data-again>Try again')+'</button></div>');
  var b=a&&a.querySelector('[data-again]');
  if(b)b.again=function(){if(f.busy)return;var n=dots(id);a.replaceWith(n);answer(f,log,me,n,id,data)}})}
// a page opened, or put back, while a question is being answered
function resume(){var w=D.querySelector('#log .typing[data-turn]'),f=D.getElementById('ask'),me,data;if(!w||w.live||!f)return;
 me=w.previousElementSibling;data=new URLSearchParams({csrf:f.csrf.value,q:me.textContent});
 answer(f,w.parentNode,me,w,w.dataset.turn,data,1)}
function confirmTap(b){var card=b.closest('.msg'),f=b.form,log=card.parentNode;b.turn=b.turn||newId();
 card.querySelectorAll('button').forEach(function(x){x.disabled=true});
 var data=new URLSearchParams({csrf:f.csrf.value,i:b.dataset.confirm,yes:b.dataset.yes});
 call(f.getAttribute('action'),b.turn,data).then(function(r){var d=D.createElement('div');d.innerHTML=r.card||'';
  if(d.firstElementChild)card.replaceWith(d.firstElementChild);show(add(log,r.html));header()},
  function(x){card.querySelectorAll('button').forEach(function(x){x.disabled=false});
   note(b,x.say||'Couldn’t check whether that went through. Tap again: it can’t be saved twice.')})}
// ticks on the pick list: shown at once, saved in the background, put back if the server says no
function tick(f,box){var data=new URLSearchParams(new FormData(f));
 var on=f.querySelectorAll('input[name=pick]:checked').length,oc=D.getElementById('oncount');if(oc)oc.textContent=on;
 fetch(f.action,{method:'POST',body:data,headers:{'X-Flow':'1'},credentials:'same-origin'}).then(function(r){
  if(!r.ok)throw r;return r.json()}).then(function(t){var el=D.getElementById('tally');
  if(el)el.innerHTML='<b>'+t.accounts+'</b> picked, <b>'+t.doors.toLocaleString()+'</b> doors'},function(){
  box.checked=!box.checked;if(oc)oc.textContent=f.querySelectorAll('input[name=pick]:checked').length;
  note(box.closest('label').querySelector('span'),'Couldn’t save that tick. Try again.')})}
function filter(f){var d=new URLSearchParams(new FormData(f));   // ticks in the search stay while it changes
 D.querySelectorAll('input[form=adds]:checked').forEach(function(b){d.append('pick',b.value)});
 go(f.action.split('?')[0]+'?'+d,{get:1})}
// "same person" ticks: the Same person button shows once two or more are ticked
function joins(){var n=D.querySelectorAll('input[name=join]:checked').length,b=D.getElementById('joinbtn');
 if(b){b.hidden=n<2;b.textContent='Same person ('+n+')'}}
D.addEventListener('click',function(e){if(e.defaultPrevented||e.button||e.metaKey||e.ctrlKey||e.shiftKey||e.altKey)return;
 var b=e.target.closest('[data-confirm]');if(b){e.preventDefault();confirmTap(b);return}
 b=e.target.closest('[data-reload]');if(b){location.reload();return}
 b=e.target.closest('[data-again]');if(b&&b.again){b.again();return}
 b=e.target.closest('button[data-q]');if(b){var f=main().querySelector('#ask');if(!f.busy){f.q.value=b.dataset.q;ask(f)}return}
 var a=e.target.closest('a[href]');if(!a||a.target||a.hasAttribute('download'))return;
 var u=new URL(a.href,location.href);if(u.origin!==location.origin)return;
 if(u.pathname===location.pathname&&u.search===location.search&&u.hash)return;
 e.preventDefault();
 if(a.classList.contains('otab')){pickOffice(a);return}
 if(last&&a.hasAttribute('data-keep'))u.searchParams.set('office',last);
 if(a.dataset.tab){switchTab(a.dataset.tab,u.href,!a.closest('nav.tabs'));return}
 go(u.href,{push:1,hash:u.hash}).catch(function(x){note(a,why(x))})});
D.addEventListener('submit',function(e){var f=e.target;e.preventDefault();
 if(f.id==='ask'){ask(f);return}
 if(f.id==='filters'){filter(f);return}
 if(f.classList.contains('rv')){var rd=new URLSearchParams(new FormData(f));if(e.submitter&&e.submitter.name)rd.append(e.submitter.name,e.submitter.value);var log=main().querySelector('#log'),bs=f.closest('.rvrow')||f;   // a review tap
  bs.querySelectorAll('button').forEach(function(x){x.disabled=true});
   f.turn=f.turn||newId();call(f.getAttribute('action'),f.turn,rd).then(function(r){
    f.turn='';show(add(log,r.html))},function(x){note(f,x.say||'That didn’t go through. Try again.')}).finally(function(){
   bs.querySelectorAll('button').forEach(function(x){x.disabled=false})});return}
 // the attribute, not f.action: a field named "action" (a decision's) hides the form's own
 var to=new URL(f.getAttribute('action')||location.href,location.href).href;
 var data=new URLSearchParams(new FormData(f));if(e.submitter&&e.submitter.name)data.append(e.submitter.name,e.submitter.value);
 if((f.getAttribute('method')||'get').toLowerCase()!=='post'){go(to.split('?')[0]+'?'+data,{push:1});return}
 var btns=f.querySelectorAll('button');btns.forEach(function(x){x.disabled=true});
 go(to,{body:data}).catch(function(x){note(f,why(x))}).finally(function(){
  btns.forEach(function(x){if(x.isConnected)x.disabled=false})})});
D.addEventListener('change',function(e){var t=e.target,f=t.form;if(!f)return;
 if(f.id==='picks'&&t.name==='pick')tick(f,t);
 else if(f.id==='join')joins();
 else if(f.id==='filters'&&t.type!=='text')filter(f);
 else if(f.id==='rule')f.requestSubmit()});
D.addEventListener('input',function(e){var t=e.target;if(t.form&&t.form.id==='filters'&&t.type==='text'){
 clearTimeout(timer);timer=setTimeout(function(){filter(t.form)},350)}});
D.addEventListener('keydown',function(e){var t=e.target;if(t.tagName==='TEXTAREA'&&t.form&&t.form.id==='ask'&&
 e.key==='Enter'&&!e.shiftKey){e.preventDefault();ask(t.form)}});
addEventListener('popstate',function(){go(location.href,{}).catch(function(){location.reload()})});
bar();history.scrollRestoration='manual';setTop(0);   // a page opens at the top, a reload too
if(location.hash)jump(location.hash);
resume();
})()</script>"""

FILTERS = ("unreviewed", "not_on_roster", "rule", "maybe", "ours", "not_ours", "other_program", "all")
COOKIE = "ngpvan_chat"


def _e(v: Any) -> str:
    return html.escape("" if v is None else str(v))


def _when(ts: str) -> str:
    """A log time in words: "Oct 16, 2026, 3:23 PM"."""
    t = datetime.fromisoformat(ts.replace("Z", "+00:00"))
    return f"{t:%b} {t.day}, {t.year}, {t.hour % 12 or 12}:{t:%M %p}"


def _colored(offices: dict[str, Any] | None) -> str:
    return f' style="--oc:{offices["color"]}"' if offices else ""


class Review:
    """The page's state: the store, the programs and a per run secret for its forms."""

    def __init__(self, store: Store, programs: list[Program], config: Config, audit: AuditLog, reviewer: str,
                 writable: bool) -> None:
        self.store, self.programs, self.config, self.audit = store, programs, config, audit
        self.reviewer, self.writable = reviewer, writable
        self.secret = secrets.token_bytes(32)
        self.csrf = secrets.token_hex(16)
        self.kept = Kept(store)
        self.flow = Flow(self)
        self.chat = Chat(store, programs, reviewer, config, audit)

    def facts(self, p: Program) -> Facts:
        # The page is for the person curating, so names are shown in full; the model's policy is separate.
        return self.kept(("facts", p.name), lambda: Facts(self.store, p, self.programs, lambda f, la: display_name(f, la, "full")))

    def ready(self) -> None:
        """Works out what Roster and Results need before the first click on them."""
        try:
            for p in self.programs:
                self.facts(p)
                self.flow.doors(p)
        except sqlite3.Error:
            pass                            # closed while this ran, or a file it can't read: the page itself says so

    # -- page frame --------------------------------------------------------

    def page(self, title: str, body: str, n: int | None = None, msg: str | None = None, tab: str = "roster",
             titled: bool = True, offices: dict[str, Any] | None = None) -> str:
        """Every page: a title bar with the Chat, Roster and Results links, and on Roster and Results the office tabs
        under it (`offices`, from Flow.offices), whose pick those two links carry. A page without the tabs marks the links
        data-keep, so the script goes back to the office picked last. The chat page has no title line."""
        nav = ""
        if n is not None:
            office, keep = (offices["office"], "") if offices else (None, " data-keep")
            tabs = (("chat", f"/p/{n}", "Chat", ""), ("roster", at(n, "roster", office), "Roster", keep),
                    ("results", at(n, "results", office), "Results", keep))
            nav = "<nav class=tabs aria-label=Pages>" + "".join(
                f'<a class="{"on" if k == tab else ""}" data-tab={k}{more} href="{_e(u)}">{w}</a>' for k, u, w, more in tabs) + "</nav>"
        name = self.programs[n].name if n is not None else "Roster review"
        home = ' <a href="/"><small>programs</small></a>' if n is not None and len(self.programs) > 1 else ""
        mode = "" if self.writable else "<small class=muted>read only</small>"
        note = f'<p class="msg">{_e(msg)}</p>' if msg else ""
        head = "" if tab == "chat" or not titled else f"<h2>{_e(title)}</h2>"
        return (f"<!doctype html><html><head><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1,viewport-fit=cover'>"
                f"<title>{_e(title)}</title><style>{CSS}{CHART_CSS}</style></head><body><header{_colored(offices)}><div class=top><b>{_e(name)}"
                f"</b>{nav}<span class=end>{home}{mode}</span></div>{offices['bar'] if offices else ''}</header>"
                f"<main class={tab}{_colored(offices)}>{note}{head}{body}</main>{APP_JS}</body></html>")

    def hidden(self, **fields: Any) -> str:
        out = [f'<input type=hidden name=csrf value="{self.csrf}">']
        for k, v in fields.items():
            for item in v if isinstance(v, list) else [v]:
                if item is not None:
                    out.append(f'<input type=hidden name="{_e(k)}" value="{_e(item)}">')
        return "".join(out)

    def reason_box(self) -> str:
        return ('<label>Reason <input name=reason size=40 required placeholder="why, in a sentence"></label> ')

    # -- pages -------------------------------------------------------------

    def home(self) -> str:
        items = "".join(f'<li><a href="/p/{i}">{_e(p.name)}</a></li>' for i, p in enumerate(self.programs))
        return self.page("Programs", f"<ul>{items}</ul>")

    def chat_page(self, n: int, p: Program, sid: str) -> str:
        _, s = self.chat.session(sid)
        banner = (f'<a class=banner href="/p/{n}/roster"><b>No accounts yet.</b> Make them in the Roster '
                  "tab, or import the ones you have; until then nothing counts.</a>"
                  if not self.flow.saved_anything(p) else "")
        day, demo = date.fromisoformat(today(self.store)), bool(self.store.demo_today)
        intro = (f'<div class="msg bot"><p>It\'s {day.day} {day:%b} {day.year}{" in this demo" if demo else ""}. Ask me about {_e(p.name)}: doors, '
                 "pace, what people say, who's on the roster. I answer through the same MCP tools any assistant would use"
                 f"{', on made up data' if demo else ''}, and I never see phone numbers, emails or addresses.</p><p>I can suggest a roster change, but "
                 "nothing is saved until you tap Confirm.</p></div>")
        chips = "".join(f"<button type=button data-q=\"{_e(q)}\">{_e(q)}</button>" for q in self.chat.starters(p))
        clear = (f'<form method=post action="/p/{n}/chat/clear" class=inline>{self.hidden()}'
                 "<button class=btn2>New chat</button></form>" if s.items else "")
        log, running = self.chat.log(n, s, self.csrf)
        body = (f'<div id=list{" class=pending" if running else ""} tabindex=0 role=region aria-label="Messages">{banner}{intro}<div id=log>{log}</div>'
                f"<div class=chips id=chips>{chips}</div>"
                f"<p class=muted><small>Answered by {_e(self.chat.label)} through the ngpvan-mcp tools. {clear}"
                "</small></p><div id=tail></div></div>"
                f'<form class=ask id=ask method=post action="/p/{n}/chat/ask">{self.hidden()}'
                '<textarea name=q placeholder="Ask about your program" aria-label="Your question"></textarea>'
                "<button class=btn>Send</button></form>")
        return self.page(f"{p.name}: chat", body, n, tab="chat")

    def accounts(self, n: int, p: Program, q: dict[str, str]) -> str:
        fx = self.facts(p)
        want = q.get("status", "unreviewed")
        text = q.get("q", "").strip().lower()
        cov = r.coverage(self.store, p)
        cov.pop("_unreviewed")
        rows = []
        for uid in sorted(fx.seen):
            claim = fx.roster.claim(uid)
            status = fx.roster.status(uid) or ("other_program" if uid in fx.elsewhere else
                                               "rule" if claim else "unreviewed" if uid in fx.strays else
                                               "not_on_roster")
            if want != "all" and status != want:
                continue
            name = fx.name(uid)
            if text and text not in name.lower() and text not in str(uid):
                continue
            rows.append((uid, name, status))
        rows.sort(key=lambda x: (-fx.f(x[0]).doors, x[0]))
        filters = " ".join(f'<a href="/p/{n}?status={f}">{"<b>" + f + "</b>" if f == want else f}</a>'
                           for f in FILTERS)
        by_rule = (f"{cov['matched_by_rule']} matched by the rule, " if "matched_by_rule" in cov else "")
        counts = (f"{cov['accounts_seen_in_committee']} accounts seen in the committee: {by_rule}{cov['ours']} ours "
                  f"({cov['ours_people']} people), {cov['not_ours']} not ours, {cov['maybe']} maybe, "
                  f"{cov['on_another_programs_roster']} on another program's roster, "
                  f"<b>{cov['not_yet_reviewed']} not yet reviewed</b>, "
                  f"{cov['other_accounts_not_on_the_roster']} somebody else's.")
        head = (f"<p>{counts}</p>"
                f'<p class=filters>Show: {filters}</p><form method=get action="/p/{n}"><input type=hidden '
                f'name=status value="{_e(want)}"><input name=q value="{_e(text)}" placeholder="name or VAN user ID"> '
                f"<button>Search</button></form>")
        body = [f'<form method=post action="/p/{n}/preview">{self.hidden()}'
                "<table><tr><th></th><th>Account</th><th>Status</th><th>Days</th><th>Doors</th></tr>"]
        for uid, name, status in rows[:300]:
            x = fx.f(uid)
            person = fx.roster.person(uid)
            st = _e(fx.status_words(uid)) if person or status == "rule" else _e(status.replace("_", " "))
            body.append(f"<tr><td><input type=checkbox name=uid value={uid}></td><td><a href='/p/{n}/account/{uid}'>"
                        f"{_e(name)}</a><br><small>VAN user {uid}</small></td><td>{st}</td><td>"
                        f"{_e(x.first_day or '')}<br>{_e(x.last_day or '')}</td><td>{x.doors}</td></tr>")
        body.append("</table>")
        if len(rows) > 300:
            body.append(f"<p class=muted>Showing 300 of {len(rows)}; search to narrow.</p>")
        offices = "".join(f"<option>{_e(o)}</option>" for o in p.offices)
        people = "".join(f'<option value="{pid}">{_e(fx.person_name(pp))} ({_e(pp["office"])})</option>'
                         for pid, pp in sorted(fx.roster.people.items(), key=lambda kv: str(kv[1]["first_name"])))
        body.append(f"<div class=box><b>For the checked accounts:</b> "
                    f"<select name=action><option value=ours>ours, each a new person</option>"
                    f"<option value=merge>ours, all one person (merge into)</option>"
                    f"<option value=not_ours>not ours</option><option value=maybe>maybe</option></select> "
                    f"<label>office <select name=office>{offices}</select></label> "
                    f"<label>merge into <select name=person_id><option value=''>(pick a person)</option>{people}"
                    f"</select></label><br>{self.reason_box()}<button>Preview</button></div></form>")
        return self.page(f"{p.name}: accounts", head + "".join(body), n, q.get("msg"))

    def card(self, n: int, p: Program, uid: int, q: dict[str, str]) -> str:
        fx = self.facts(p)
        if uid not in fx.seen and uid not in fx.roster.rows:
            return self.page("Not found", f"<p>VAN user {uid} isn't in this committee's data.</p>", n)
        c = fx.card(uid)
        parts = [f"<p><b>{_e(c['status'])}</b>. " + (
            f"{_e(c['doors'])} doors on {_e(plural(c['days_knocked'], 'day'))}, {_e(c['first_day'])} to {_e(c['last_day'])}."
            if c["doors"] else "No doors yet.") + "</p>"]
        if c["context"]:
            parts.append("<div class=box><ul>" + "".join(f"<li>{_e(t)}</li>" for t in c["context"]) + "</ul></div>")
        if c["person_accounts"] and len(c["person_accounts"]) > 1:
            parts.append("<p>Same person as " + ", ".join(
                f"<a href='/p/{n}/account/{x['van_user_id']}'>{_e(x['name'])}</a>" for x in c["person_accounts"]
                if x["van_user_id"] != uid) + ".</p>")
        if c["lists"]:
            parts.append("<h3>Lists it was sent (latest 10)</h3><table><tr><th>Date</th><th>List</th><th>Made by</th>"
                         "<th>With</th></tr>" + "".join(f"<tr><td>{_e(x['date'])}</td><td>{_e(x['list'])}</td><td>"
                                                        f"{_e(x['made_by'])}</td><td>{_e(', '.join(x['with']))}</td></tr>"
                                                        for x in c["lists"]) + "</table>")
        offices = "".join(f"<option>{_e(o)}</option>" for o in p.offices)
        roles = "".join(f"<option>{_e(x)}</option>" for x in ROLES)
        people = "".join(f'<option value="{pid}">{_e(fx.person_name(pp))} ({_e(pp["office"])})</option>'
                         for pid, pp in sorted(fx.roster.people.items(), key=lambda kv: str(kv[1]["first_name"])))
        act = f'<form method=post action="/p/{n}/preview" class=box>{self.hidden(uid=uid)}'
        parts.append(f"<h3>Decide</h3>{act}<input type=hidden name=action value=ours>Ours, as a new person in "
                     f"<select name=office>{offices}</select> as <select name=role>{roles}</select> "
                     f"{self.reason_box()}<button>Preview</button></form>")
        parts.append(f"{act}<input type=hidden name=action value=merge>Ours, merge into <select name=person_id>"
                     f"{people}</select> {self.reason_box()}<button>Preview</button></form>")
        parts.append(f"{act}<select name=action><option value=not_ours>Not ours</option><option value=maybe>Maybe"
                     f"</option></select> {self.reason_box()}<button>Preview</button></form>")
        if c["person_accounts"] and len(c["person_accounts"]) > 1:
            parts.append(f"{act}<input type=hidden name=action value=unmerge>Unmerge: make this account its own "
                         f"person {self.reason_box()}<button>Preview</button></form>")
        hist = [d for d in r.decisions_of(self.store, p.name)
                if uid in json.loads(d["accounts"] or "[]")]
        if hist:
            parts.append("<h3>Decisions</h3><ul>" + "".join(
                f"<li>#{d['decision_id']} {_e(d['action'])} by {_e(d['reviewer'])} on {_e(d['decided_at'][:16])}: "
                f"{_e(d['reason'])}{' (undone)' if d['undone_by'] else ''}</li>" for d in hist) + "</ul>")
        return self.page(f"{c['name']} (VAN user {uid})", "".join(parts), n, q.get("msg"))

    def decisions(self, n: int, p: Program, q: dict[str, str]) -> str:
        rows = []
        log = r.decisions_of(self.store, p.name)
        for d in reversed(log):
            undo = f"<p><small>This {_e(r.SHARED)}.</small></p>" if d["shared"] else ""
            if not d["shared"] and d["undone_by"] is None and d["action"] not in ("undo", "accounts"):    # the record isn't a decision
                undo = (f'<form method=post action="/p/{n}/preview" class=inline>'
                        f'{self.hidden(action="undo", decision_id=d["decision_id"], back=f"/p/{n}/decisions")}'
                        '<input type=text name=reason required placeholder="Why undo it?"> '
                        "<button class=btn2>Undo</button></form>")
                undo = f"<details><summary>Undo</summary>{undo}</details>"
            detail = json.loads(d.get("detail") or "{}")
            head = r.ACTION_WORDS.get(d["action"], d["action"])
            if d["action"] == "undo":
                was = next((x["decision_id"] for x in log if x["undone_by"] == d["decision_id"]), None)
                head = f"Undid #{was}" if was else head
            sides = "".join(f"<div><b>{w}</b><ul>{''.join(f'<li>{_e(x)}</li>' for x in detail[k])}</ul></div>"
                            for k, w in (("before", "Before"), ("after", "After")) if detail.get(k))
            words = "" if d["action"] == "undo" else " ".join(detail.get("words") or [])
            gone = f" <span class=\"flag bad\">undone by #{d['undone_by']}</span>" if d["undone_by"] else ""
            more = (f"<details><summary>Before and after</summary><div class=sides>{sides}</div></details>"
                    if sides else "")
            rows.append(f'<div class="card dec" id=d{d["decision_id"]} data-k=d{d["decision_id"]}><p class=dhead>'
                        f"<b>#{d['decision_id']} {_e(head)}</b>{gone}<small>{_e(_when(d['decided_at']))}, by "
                        f"{_e(d['reviewer'])}</small></p>" + (f"<p>{_e(words)}</p>" if words else "")
                        + f"<p><small>Why: {_e(d['reason'])}</small></p>{more}{undo}</div>")
        body = (self.flow.subnav(n, "decisions")
                + "<p class=muted><small>Every change to who counts, newest first: who made it, when, why, and how "
                  "things stood before and after. Nothing here is ever edited or removed; undoing one adds a new "
                  "entry. Times are UTC.</small></p>"
                + ("".join(rows) or "<p class=box>No decisions yet.</p>"))
        return self.page("Decisions", body, n, q.get("msg"))

    # -- decisions ---------------------------------------------------------

    def plan(self, p: Program, f: dict[str, list[str]]) -> tuple[dict[str, Any], str]:
        one = lambda k: (f.get(k) or [None])[0] or None  # noqa: E731
        action = one("action") or ""
        if action == "roster":
            return self.flow.plan(p), (one("reason") or "").strip()
        if action == "reset":
            return r.plan_reset(self.store, p), (one("reason") or "").strip()
        uids = [int(u) for u in f.get("uid", []) if u]
        if action == "ours" and not uids:
            raise r.DecisionError("tick at least one person first")
        person = one("person_id")
        if action == "merge" and not person:
            raise r.DecisionError("pick the person to merge into")
        plan = r.plan_decision(self.store, p, action, uids, office=one("office"), role=one("role") or "canvasser",
                               person_id=int(person) if person and action == "merge" else None,
                               decision_id=int(one("decision_id")) if one("decision_id") else None,
                               effective_from=one("effective_from"), effective_to=one("effective_to"))
        note = " ".join((one("note") or "").split())[:200]
        return plan, ". ".join(x for x in ((one("reason") or "").strip(), note) if x)

    def preview(self, n: int, p: Program, f: dict[str, list[str]]) -> str:
        try:
            plan, reason = self.plan(p, f)
        except (ValueError, OverflowError) as exc:
            return self.page("Can't do that", f"<p class=warn>{_e(exc)}</p><p><a href='{_e(self.back(n, f))}'>Back</a>"
                             "</p>", n)
        tok = r.token(self.secret, plan, reason, self.reviewer)
        items = "".join(f"<li>{_e(w)}</li>" for w in plan["would_change"])
        warn = "".join(f"<p class=warn>{_e(w)}</p>" for w in plan["warnings"])
        keep = {k: v for k, v in f.items() if k not in ("csrf", "token")}
        if self.writable:
            go = (f'<form method=post action="/p/{n}/apply">{self.hidden(**keep, token=tok)}'
                  f"<button class=btn>Confirm</button> <a class=btn2 href='{_e(self.back(n, f))}'>Cancel</a></form>")
        else:
            go = "<p class=warn>Decisions are off on this page, so nothing will change.</p>"
        body = (f"<div class=box><p class=tag>Nothing is saved yet</p><ul>{items}</ul>{warn}"
                f"<p class=muted><small>Not VAN. Reason for the log: {_e(reason)}</small></p>{go}</div>")
        return self.page("Preview", body, n)

    def apply(self, n: int, p: Program, f: dict[str, list[str]]) -> tuple[str | None, str]:
        """Returns (redirect, page): a redirect after a change, or a page explaining why not."""
        if not self.writable:
            return None, self.page("Decisions are off", "<p>This page was started read only.</p>", n)
        try:
            with self.store.lock:             # a double tap or two people at once: the second sees the first one saved
                plan, reason = self.plan(p, f)
                tok = r.token(self.secret, plan, reason, self.reviewer)
                if not secrets.compare_digest((f.get("token") or [""])[0].encode(), tok.encode()):
                    raise r.DecisionError("the roster changed since the preview; preview it again")
                started = time.monotonic()
                for op in plan["ops"]:
                    if op["op"] == "set_rule":
                        op["data_through"] = rl.data_through(self.store, p.committee_id)
                did = r.apply_decision(self.store, plan, reason, self.reviewer, via="review_page")
        except (ValueError, OverflowError) as exc:
            return None, self.page("Can't do that", f"<p class=warn>{_e(exc)}</p>", n)
        gap = ""
        try:
            anyio.run(functools.partial(self.audit.record, tool=f"review_page:{plan['action']}",
                                        args={"program": p.name, "van_user_ids": plan["van_user_ids"], "reviewer": self.reviewer},
                                        status="ok", started=started, saved_decision=did))
        except OSError as exc:            # it's saved by now, so the page says that, and what's missing
            gap = unlogged(type(exc).__name__)
        if plan["action"] in ("roster", "reset"):
            with self.flow.lock:
                self.flow.drafts.pop(p.name, None)  # saved: the next edit starts from what's saved
        self.chat.roster_changed(p.name, plan)
        msg = f"Decision {did} applied: " + " ".join(plan["would_change"])[:300] + gap
        back = self.back(n, f)
        return f"{back}{'&' if '?' in back else '?'}msg={quote(msg)}", ""

    @staticmethod
    def back(n: int, f: dict[str, list[str]]) -> str:
        """Where to return after a decision: the page it came from, if it's this program's."""
        to = (f.get("back") or [""])[0]
        if to.startswith(f"/p/{n}/") or to.startswith(f"/p/{n}?"):
            parsed = urlparse(to)
            q = [(k, v) for k, v in parse_qs(parsed.query).items() if k != "msg"]
            return parsed.path + ("?" + urlencode([(k, x) for k, v in q for x in v]) if q else "")
        return f"/p/{n}"


# The page's one script and its styles are in the page, and its pictures are its own. Nothing else loads or runs, so text
# that got past the escaping still couldn't.
CSP = ("default-src 'none'; script-src 'sha256-"
       + b64encode(hashlib.sha256(APP_JS[APP_JS.index(">") + 1:APP_JS.rindex("</script>")].encode()).digest()).decode()
       + "'; style-src 'unsafe-inline'; img-src 'self'; connect-src 'self'; form-action 'self'; base-uri 'none'; "
         "frame-ancestors 'none'")
LOCAL = frozenset({"localhost", "127.0.0.1", "::1"})


def _host(netloc: str) -> str:
    """The name in a Host header or an Origin's address, without the port."""
    try:
        return (urlsplit(f"//{netloc}").hostname or "").rstrip(".")
    except ValueError:
        return ""


def handler(review: Review, hosts: frozenset[str] = LOCAL, names: frozenset[str] = frozenset()) -> type[BaseHTTPRequestHandler]:
    """`hosts` are every name it answers to; `names`, the ones of those allowed on purpose, may also be a form's Origin."""
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args: Any) -> None:  # keep the terminal quiet; the audit log has decisions
            return

        def end_headers(self) -> None:
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Content-Security-Policy", CSP)
            super().end_headers()

        def expected(self) -> bool:
            """Was this asked of the page by a name it goes by, and, for a form, from the page itself? Without this, a
            website could point its own name at this machine and read or post here from somebody's browser. An Origin is
            this address, or a name allowed on purpose: a proxy may change Host and pass the Origin on."""
            host, origin = self.headers.get("Host") or "", self.headers.get("Origin")
            ok = _host(host) in hosts
            if ok and origin is not None and self.command == "POST":
                m = re.fullmatch(r"https?://([^/]+)", origin)
                ok = m is not None and (m.group(1).lower() == host.lower() or _host(m.group(1)) in names - LOCAL)
            if not ok:
                self.close_connection = True
                self.send("<!doctype html><title>Not this address</title><p>This page doesn't answer to the address it was "
                          "asked by. If that address is yours, start it with --allow-host and the name.</p>", 403)
            return ok

        def cookie(self) -> None:
            if getattr(self, "new_sid", None):
                self.send_header("Set-Cookie", f"{self.jar}={self.new_sid}; Path=/; HttpOnly; SameSite=Lax")

        def sid(self, n: int) -> str:
            """This browser's chat about this program, by cookie, one a program; a new one gets a cookie with the next response."""
            # Only ours is read: any app on localhost can leave a cookie here, and SimpleCookie fails or stops at an odd one.
            self.jar = f"{COOKIE}_{n}"
            m = re.search(rf"(?:^|;)\s*{self.jar}=(\w+)", self.headers.get("Cookie") or "")
            old = m.group(1) if m else None
            sid, _ = review.chat.session(old)
            self.new_sid = sid if sid != old else None
            return sid

        def send(self, body: str, status: int = 200) -> None:
            data = body.encode()
            self.send_response(status)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.cookie()
            self.end_headers()
            self.wfile.write(data)

        def send_json(self, body: str, status: int = 200) -> None:
            data = body.encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(data)))
            self.cookie()
            self.end_headers()
            self.wfile.write(data)

        def send_picture(self, data: bytes) -> None:
            self.send_response(200)
            self.send_header("Content-Type", "image/webp")
            self.send_header("Cache-Control", "max-age=86400")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def redirect(self, to: str) -> None:
            self.send_response(303)
            self.send_header("Location", to)
            self.cookie()
            self.end_headers()

        def route(self) -> tuple[int | None, Program | None, list[str], dict[str, str]]:
            url = urlparse(self.path)
            self.multi = parse_qs(url.query)
            q = {k: v[0] for k, v in self.multi.items()}
            parts = [x for x in url.path.split("/") if x]
            if len(parts) >= 2 and parts[0] == "p" and (n := whole(parts[1])) is not None \
                    and n < len(review.programs):
                return n, review.programs[n], parts[2:], q
            return None, None, parts, q

        def do_GET(self) -> None:
            if not self.expected():
                return
            n, p, rest, q = self.route()
            if rest == ["static", "accounts.webp"] and p is None:
                return self.send_picture(files(__package__).joinpath("static", "accounts.webp").read_bytes())
            if p is None:
                if not rest:
                    if len(review.programs) == 1:
                        return self.redirect("/p/0")
                    return self.send(review.home())
                return self.send(review.page("Not found", "<p>No such page.</p>"), 404)
            if rest == ["chat", "turn"]:                    # what became of a question or a tap, by its id
                _, s = review.chat.session(self.sid(n))
                return self.send_json(json.dumps(review.chat.outcome(n, s, s.turns.get(q.get("id", "")), review.csrf)))
            if not rest or rest == ["chat"]:
                if not q or rest:
                    return self.send(review.chat_page(n, p, self.sid(n)))
                return self.send(review.accounts(n, p, q))
            if rest == ["roster"]:
                part = q.get("part", "accounts")
                page = {"accounts": review.flow.accounts, "pick": review.flow.pick, "save": review.flow.save, "review": review.flow.to_review}.get(part)
                if part == "precincts":                     # an old page's address: the tracker is a spreadsheet now
                    return self.redirect(f"/p/{n}/roster")
                if page is None:
                    return self.send(review.page("Not found", "<p>No such part.</p>", n), 404)
                return self.send(page(n, p, self.multi))
            if rest == ["results"]:
                return self.send(review.flow.results(n, p, self.multi))
            if rest[:1] == ["flow"]:  # the old guided flow's addresses
                step = rest[1] if len(rest) > 1 else "pick"
                to = f"/p/{n}/results" if step == "results" else \
                    f"/p/{n}/roster?part={step if step in ('pick', 'save') else 'pick'}"
                return self.redirect(to)
            if rest[0] == "account" and len(rest) == 2 and (uid := whole(rest[1])) is not None:
                return self.send(review.card(n, p, uid, q))
            if rest == ["decisions"]:
                return self.send(review.decisions(n, p, q))
            return self.send(review.page("Not found", "<p>No such page.</p>", n), 404)

        def do_POST(self) -> None:
            if not self.expected():
                return
            n, p, rest, _ = self.route()
            length = whole(self.headers.get("Content-Length") or "") or 0
            form = parse_qs(self.rfile.read(min(length, 200_000)).decode(errors="replace"), keep_blank_values=False)
            if not secrets.compare_digest((form.get("csrf") or [""])[0].encode(), review.csrf.encode()):
                if self.headers.get("X-Chat"):              # the server restarted since the page was opened
                    return self.send_json(json.dumps({"error": "expired"}), 403)
                return self.send(review.page("Expired form", "<p>Reload the page and try again.</p>"), 403)
            if p is None:
                return self.send(review.page("Not found", "<p>No such page.</p>"), 404)
            if rest[:1] == ["chat"] and len(rest) == 2:
                return self.chat_post(n, p, rest[1], form)
            if rest[:1] == ["flow"] and len(rest) == 2 and rest[1] in ("select", "join", "split", "settings", "rule"):
                if self.headers.get("X-Flow"):
                    form["_json"] = ["1"]
                try:
                    with review.flow.lock:              # ticks arrive one a request, each on its own thread
                        to, body = review.flow.post(n, p, rest[1], form)
                except (ValueError, OverflowError) as exc:
                    return self.send(review.page("Can't do that", f"<p class=warn>{html.escape(str(exc))}</p>", n), 400)
                if body:
                    return self.send_json(body)
                if to is None:  # settings saved: straight to the preview of the whole roster
                    return self.send(review.preview(n, p, {"action": ["roster"], "reason": form.get("reason", [""]),
                                                           "back": [f"/p/{n}/results"]}))
                return self.redirect(to)
            if rest == ["preview"]:
                return self.send(review.preview(n, p, form))
            if rest == ["apply"]:
                to, body = review.apply(n, p, form)
                return self.redirect(to) if to else self.send(body, 400)
            return self.send(review.page("Not found", "<p>No such page.</p>", n), 404)

        def chat_post(self, n: int, p: Program, what: str, form: dict[str, list[str]]) -> None:
            sid = self.sid(n)
            one = lambda k: (form.get(k) or [""])[0]  # noqa: E731
            js = bool(self.headers.get("X-Chat"))
            _, s = review.chat.session(sid)
            tid = one("id") if re.fullmatch(r"[\w-]{8,64}", one("id")) else secrets.token_hex(12)
            turn = None
            if what == "ask" and one("q").strip():
                turn = review.chat.once(s, tid, "ask", lambda: review.chat.ask(sid, p, one("q"), tid), one("q").strip())
            elif what == "review" and whole(one("uid")) is not None:   # a tap in a review card: a preview card, no write
                def tap() -> list[ChatItem]:
                    if review.writable:
                        return review.chat.review(sid, p, int(one("uid")), one("act"), one("office") or None)
                    s.items.append(ChatItem("note", "Decisions are off on this page, so nothing can be saved."))
                    return s.items[-1:]
                turn = review.chat.once(s, tid, "review", tap)
            elif what == "confirm" and whole(one("i")) is not None:
                def decide() -> list[ChatItem]:
                    if review.writable:
                        items = review.chat.confirm(sid, int(one("i")), one("yes") == "1")
                        with review.flow.lock:
                            review.flow.drafts.pop(p.name, None)  # the Roster tab starts again from what's saved
                    else:
                        items = [ChatItem("note", "Decisions are off on this page, so nothing was saved.")]
                    s.items.extend(items)
                    return items
                turn = review.chat.once(s, tid, "confirm", decide, card=int(one("i")))
            if turn:
                if js:
                    return self.send_json(json.dumps(review.chat.outcome(n, s, turn, review.csrf)))
                return self.redirect(f"/p/{n}#tail")
            if what == "clear":
                review.chat.clear(sid)
                return self.redirect(f"/p/{n}")
            return self.send(review.page("Not found", "<p>No such page.</p>", n), 404)

    return Handler


class _Server(ThreadingHTTPServer):
    def handle_error(self, request: Any, client_address: Any) -> None:
        # A tab switch drops a page fetch it no longer needs, so the browser closes the connection mid reply.
        if isinstance(sys.exc_info()[1], (BrokenPipeError, ConnectionResetError)):
            return
        super().handle_error(request, client_address)


def make_server(review: Review, host: str = "127.0.0.1", port: int = 8765,
                allow_hosts: Iterable[str] = ()) -> ThreadingHTTPServer:
    """`allow_hosts` are names it answers to besides localhost and the address it listens on, such as a proxy's."""
    names = frozenset(h.lower().rstrip(".") for h in allow_hosts)
    return _Server((host, port), handler(review, LOCAL | names | {host.lower().rstrip(".")}, names))


def serve(store: Store, programs: list[Program], config: Config, audit: AuditLog, *, host: str, port: int,
          reviewer: str, writable: bool, allow_hosts: Iterable[str] = ()) -> None:
    review = Review(store, programs, config, audit, reviewer, writable)
    httpd = make_server(review, host, port, allow_hosts)
    if host not in LOCAL:
        print(f"ngpvan-mcp-review: warning: listening on {host}, so other computers can reach this page, and it has no sign in. "
              "Anyone who does sees canvassers' full names" + (" and can change the roster" if writable else "") + ". Put a "
              "proxy with a sign in before it, or leave --host out. It answers by name only to localhost, that address and "
              "each --allow-host.", file=sys.stderr)
    print(f"ngpvan-mcp-review: http://{host}:{httpd.server_address[1]}/ ({'decisions on' if writable else 'read only'})")
    try:
        threading.Thread(target=review.ready, daemon=True).start()
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()
