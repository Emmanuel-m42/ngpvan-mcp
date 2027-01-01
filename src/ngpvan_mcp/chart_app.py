"""The charts inside a chat client, as an MCP App: Claude and other clients that support the extension show one with the result.

Each tool that has a chart names one page, and its result carries the drawn chart in `_meta`, which the client hands to
the page and keeps from the model. The page only puts it on screen. A client without the extension ignores both, and the
text of the result is the same either way. The extension: github.com/modelcontextprotocol/ext-apps, version 2026-01-26.
"""

from __future__ import annotations

from typing import Any

from mcp_types import CallToolResult

from .charts import CSS, card

URI = "ui://ngpvan-mcp/chart.html"
MIME = "text/html;profile=mcp-app"
KEY = "ngpvan-mcp/chart"
TOOLS = frozenset({"program_results", "goal_progress", "canvasser_pace", "survey_results", "activist_codes_applied",
                   "conversations_without_answers", "compare_canvassers"})
META = {"ui": {"resourceUri": URI}}

PAGE = """<!doctype html><html><head><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1"><title>Chart</title><style>
html{color-scheme:light dark}html[data-theme=light]{color-scheme:light}html[data-theme=dark]{color-scheme:dark}body{margin:0;padding:12px 14px 4px;font:15px/1.45 -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,"Helvetica Neue",Arial,sans-serif}
*,*::before,*::after{box-sizing:border-box}body:has(#chart:empty){padding:0}#chart{max-width:640px}
""" + CSS + """
[data-theme=dark] .chart{--ink:#eceef2;--dim:#a6aebd;--line:#3a4150;--track:#343b49;--main:#2fb3a6;--soft:#2b6f69;--amber:#e0a030;--gray:#7d8798;--blue:#8ab4f8;--red:#f28b82;--gold:#f9c74f}
</style></head><body><div id=chart></div><script>
const host = window.parent, box = document.getElementById("chart");
const send = m => host.postMessage({jsonrpc: "2.0", ...m}, "*");
const theme = c => { if (c && c.theme) document.documentElement.dataset.theme = c.theme; };
let size = "";
const measure = () => {
  const width = Math.ceil(document.documentElement.scrollWidth), height = Math.ceil(document.body.getBoundingClientRect().height);
  if (size !== (size = width + "x" + height)) send({method: "ui/notifications/size-changed", params: {width, height}});
};
window.addEventListener("message", e => {
  const m = e.data;
  if (e.source !== host || !m || m.jsonrpc !== "2.0") return;
  if (m.id === 1 && !m.method) {
    if (m.error) return;
    theme(m.result && m.result.hostContext);
    send({method: "ui/notifications/initialized", params: {}});
    new ResizeObserver(measure).observe(document.body);
  } else if (m.method === "ui/notifications/tool-result") {
    box.innerHTML = (m.params && m.params._meta && m.params._meta["KEY"]) || "";
    measure();
  } else if (m.method === "ui/notifications/host-context-changed") {
    theme(m.params);
  } else if (m.method && m.id !== undefined) {
    const known = m.method === "ping" || m.method === "ui/resource-teardown";
    send({id: m.id, ...(known ? {result: {}} : {error: {code: -32601, message: "Method not found"}})});
  }
});
send({id: 1, method: "ui/initialize", params: {protocolVersion: "2026-01-26", appInfo: {name: "ngpvan-mcp chart", version: "1"},
  appCapabilities: {availableDisplayModes: ["inline"]}}});
</script></body></html>""".replace("KEY", KEY)


def with_chart(name: str, result: Any) -> Any:
    """The same result with its chart beside it. The chart is drawn from what the guard let through, so it can't show more."""
    if name in TOOLS and isinstance(result, CallToolResult) and not result.is_error and isinstance(result.structured_content, dict):
        if html := card(name, result.structured_content):
            return result.model_copy(update={"meta": {**(result.meta or {}), KEY: html}})
    return result
