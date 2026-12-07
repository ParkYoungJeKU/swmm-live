**English** | [한국어](README.ko.md)

# SWMM Live

A live web GUI for EPA SWMM that you and an AI agent (Claude) edit together.

<!-- Demo GIF goes here: ask Claude to resize a pipe, watch the map recolor -->

SWMM Live mirrors the layout of the EPA SWMM 5.2 desktop GUI in the browser. One `.inp` file is the single
source of truth: whether you edit in the GUI or Claude edits through its tools, the model is saved, re-run
with the real SWMM engine (pyswmm), and the map, graphs and reports update within seconds.

## Why

1. **Familiar**: menus, toolbar, Project/Map browsers, Property Editor and reports follow SWMM 5.2.
2. **Live**: every edit (yours or the agent's) triggers a re-run and a screen refresh.
3. **Agent-friendly**: Claude never reads raw `.inp/.rpt/.out` files. A small MCP toolset returns only
   filtered tables and before/after deltas, so a typical edit costs a few hundred tokens instead of ~100k.

## Quick start

```bash
pip install swmm-api pyswmm plotly mcp
python make_example.py          # sample model (skip if you have your own .inp)
python server.py example.inp    # open http://localhost:8765
```

In VS Code: Command Palette → **Simple Browser: Show** → `http://localhost:8765`, with Claude Code in the side panel.
Use `--no-autorun` for manual runs only (F5), like desktop SWMM.

## Using it with Claude

Start `server.py`, then register the MCP server from the project folder:

```bash
claude mcp add --scope project swmm-live -- python mcp_server.py
```

(or copy `mcp.example.json` to `.mcp.json`). Claude gets six tools:

| Tool | What it does |
|---|---|
| `query` | KPIs; node/link/subcatchment tables with filter, sort, top-N; object properties; connectivity |
| `edit` | Apply many edits atomically → save once, run once → return only what changed |
| `run` | Run and report changes since the previous run |
| `get_selection` | The object selected in the GUI and its values at the map's current time |
| `section` | Read or replace one raw section (Controls, Curves, LID, ...) |
| `profile` | Path summary with max HGL and FLOOD/SURCH flags |

Example `edit` response:

```
run ok 0.75s | flood 42.2→42.18 | flooded_nodes 199→195 | surcharged 277 | ...
changed objects:
  C10_5h  qmax 0.553→0.557 | vmax 1.4→1.32 | qfull 0.26→0.17 | yfull 0.62→0.51
largest flood changes elsewhere: J10_19 2.315→2.323, ...
```

Context cost for "resize one pipe and check the effect" on a 400-node model (tokens estimated as characters ÷ 3.5):

| Approach | ≈ Tokens |
|---|---|
| Read `.inp` and `.rpt` directly | 102,000 |
| GUI API (properties + full summary tables) | 50,000 |
| Agent tools (`kpi` + `object` + `edit`) | 230 |

## SWMM GUI correspondence

| SWMM 5.2 | SWMM Live |
|---|---|
| Menus File/Edit/View/Project/Report/Window/Help | Same |
| Toolbar (Run, reports, add-object buttons) | Same layout; Rain Gage, Subcatchment, Junction, Outfall, Divider, Storage, Conduit, Pump, Orifice, Weir, Outlet |
| Project Browser (tree, item list, add/edit/delete) | Same |
| Map Browser (Themes, Time Period, Animator) | Same; click a legend to edit its intervals |
| Study Area Map | Same symbols and default legend colors |
| Property Editor | Same property names and order; click a value to edit |
| Simulation Options | General / Dates / Time Steps / Dynamic Wave |
| Run Status | Success, continuity errors, errors and warnings |
| Report ▸ Status / Summary | Same; sortable summary tables |
| Graph ▸ Profile / Time Series / Scatter | Same; synced with the map time |
| Table ▸ by Object | Same; copy as CSV |
| Curves, Time Series, Controls, LID, Pollutants ... | Raw section editor (with plot preview for Time Series and Curves) |

## Controls

1. Map: drag to pan, wheel to zoom, click to select, double-click for the Property Editor.
2. Add objects: pick a toolbar button, then click the map. Links: inlet node → optional vertices → outlet node.
   Subcatchments: click vertices, then double-click (or right-click / Enter).
3. Shortcuts: F5 run, Del delete, Esc cancel.

## Files

| File | Role |
|---|---|
| `server.py` | Read/write `.inp`, add/delete/edit objects, section editing, simulation, results/report/profile API, file watching |
| `agent.py` | Compact queries, batch edits and deltas for agents (`/api/agent/*`) |
| `mcp_server.py`, `mcp.example.json` | Exposes the agent interface as six MCP tools |
| `static/` | The GUI (index.html, app.js, style.css) |
| `CLAUDE.md` | Working rules for Claude |
| `make_example.py` | Builds the sample model |

## Limitations

1. Per-object sub-dialogs (Inflows, Treatment, LID Usage) are edited through the raw section editor.
2. No drag-to-move on the map yet (edit X/Y in the Property Editor).
3. No backdrop image yet.
4. Map refresh may be slow for models with tens of thousands of elements.

## License

MIT. EPA SWMM is developed by the U.S. Environmental Protection Agency. This is an independent open-source
project and is not affiliated with or endorsed by the EPA.
