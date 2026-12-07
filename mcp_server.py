"""SWMM Live MCP 서버: Claude가 실행 중인 SWMM Live(server.py)를 적은 토큰으로 다루게 하는 도구 6개.

server.py를 먼저 띄운 뒤 Claude Code에서 이 서버를 등록한다 (.mcp.json 참고).
환경변수 SWMM_LIVE_URL로 주소를 바꿀 수 있다 (기본 http://localhost:8765).
"""
import json
import os
import urllib.error
import urllib.parse
import urllib.request

try:  # mcp 2.x
    from mcp.server.mcpserver import MCPServer
except ImportError:  # mcp 1.x
    from mcp.server.fastmcp import FastMCP as MCPServer

BASE = os.environ.get("SWMM_LIVE_URL", "http://localhost:8765").rstrip("/")

mcp = MCPServer(
    "swmm-live",
    instructions=(
        "SWMM model shown live in the user's GUI. Never read the .inp/.rpt/.out files; use these tools. "
        "Start with query(what='kpi'). Batch all edits into one edit() call; it saves once, runs once and returns only what changed. "
        "When the user says 'this'/'이거', call get_selection()."
    ),
)


def _call(path, params=None, body=None):
    url = f"{BASE}/api/agent/{path}"
    if params:
        url += "?" + urllib.parse.urlencode({k: v for k, v in params.items() if v not in (None, "")})
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"} if data else {})
    try:
        with urllib.request.urlopen(req, timeout=600) as r:
            return r.read().decode("utf-8")
    except urllib.error.URLError as e:
        return f"SWMM Live server not reachable at {BASE} ({e}). Start it: python server.py model.inp"


@mcp.tool()
def query(what: str = "kpi", where: str = "", sort: str = "", top: int = 20, fields: str = "", id: str = "") -> str:
    """Compact table of model inputs + results.
    what: kpi | nodes | links | subs | object (id, comma list) | neighbors (id) | fields (list field names).
    where: e.g. "fvol>0 and type=junction", "d<0.6", "id~C". sort: "-fvol". fields: "id,d,qfull".
    Result fields: nodes dmax hgl fhrs fvol | links qmax vmax qfull yfull caplim | subs qpk ro C."""
    return _call("query", {"what": what, "where": where, "sort": sort, "top": top, "fields": fields, "id": id})


@mcp.tool()
def edit(changes: list[dict], run: bool = True) -> str:
    """Apply many edits atomically, save once, run once, return KPI + per-object deltas.
    Items: {"set":"C2","d":0.8,"n":0.012} | {"set_where":"links","where":"d<0.6","d":0.6} |
    {"add":"junction","x":..,"y":..,"invert":..,"ymax":..} | {"add":"conduit","from":"J1","to":"J2","d":0.6} |
    {"add":"subcatchment","points":[[x,y],...],"imp":40} | {"delete":"C7"}.
    Field names: attr names from query(what='object') or aliases d,n,L,invert,ymax,imp,gage,x,y."""
    return _call("edit", body={"changes": changes, "run": run})


@mcp.tool()
def run() -> str:
    """Run the simulation and return what changed since the previous run."""
    return _call("run", body={})


@mcp.tool()
def get_selection() -> str:
    """Object currently selected in the user's GUI map, its properties, and values at the map's current time."""
    return _call("selection")


@mcp.tool()
def section(name: str, text: str = "", grep: str = "", max_lines: int = 200, run: bool = True) -> str:
    """Read (text empty) or replace (text given) one raw .inp section, e.g. CONTROLS, CURVES, TIMESERIES, LID_CONTROLS, INFLOWS.
    grep filters lines when reading. Replacing saves, runs and returns deltas."""
    if text:
        return _call("section", body={"name": name, "text": text, "run": run})
    return _call("section", {"name": name, "grep": grep, "max": max_lines})


@mcp.tool()
def profile(start: str, end: str) -> str:
    """Nodes along the path start→end with invert, ground, max HGL and FLOOD/SURCH flags."""
    return _call("profile", {"from": start, "to": end})


if __name__ == "__main__":
    mcp.run()
