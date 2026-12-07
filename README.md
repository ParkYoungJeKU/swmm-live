**English** | [한국어](README.ko.md)

# SWMM Live

[![SWMM Live smoke test](https://github.com/ParkYoungJeKU/swmm-live/actions/workflows/smoke.yml/badge.svg)](https://github.com/ParkYoungJeKU/swmm-live/actions/workflows/smoke.yml)

Open-source Python web GUI for EPA SWMM urban drainage and stormwater modeling, with PySWMM simulation, hydraulic visualization, and AI-assisted editing via MCP and Claude Code.

A live web GUI for EPA SWMM that you and an AI agent (Claude) edit together.

## Demo

![SWMM Live flow visualization](docs/demo.gif)

[Watch or download the MP4 recording](docs/demo.mp4)

## System architecture

![SWMM Live architecture](docs/pipeline.svg)

To visualize results, run the simulation and select **Map → Themes → Links → Flow** or **Nodes → Depth/Head**. Use the time slider or Animator to explore results. The raw `[MAP]` INP section is not the thematic map settings panel.

SWMM Live mirrors the layout of the EPA SWMM 5.2 desktop GUI in the browser. One `.inp` file is the single
source of truth: whether you edit in the GUI or Claude edits through its tools, the model is saved, re-run
with the real SWMM engine (pyswmm), and the map, graphs and reports update within seconds.

## Why

1. **Familiar**: menus, toolbar, Project/Map browsers, Property Editor and reports follow SWMM 5.2.
2. **Live**: every edit (yours or the agent's) triggers a re-run and a screen refresh.
3. **Agent-friendly**: Claude never reads raw `.inp/.rpt/.out` files. A small MCP toolset returns only
   filtered tables and before/after deltas, so a typical edit costs a few hundred tokens instead of ~100k.

## Quick start

Python 3.12 is recommended. Run commands from the project directory.

### macOS (Apple Silicon / Intel)

```bash
brew install python@3.12
bash setup_mac.sh
.venv/bin/python server.py example.inp
```

### Windows (x64)

Install Python 3.12 x64 with the Python Launcher from [python.org](https://www.python.org/downloads/).

```bat
setup_windows.bat
.venv\Scripts\python.exe server.py example.inp
```

For PowerShell, use `.\setup_windows.bat` and `.\.venv\Scripts\python.exe`.

Open http://localhost:8765 in your browser. Keep the server terminal open. VS Code Simple Browser is optional. Use `--no-autorun` for manual runs (F5).

### Troubleshooting

- Apple Silicon: SWMM Toolkit 0.17.0 produced invalid dylib signatures in the tested environment; the requirements pin 0.16.0 across supported platforms.
- Missing modules (Plotly, NetworkX, matplotlib): install all dependencies using the virtual environment's Python and `python -m pip install -r requirements.txt`.
- Blank map: run `python check_environment.py`, restart the server and hard-refresh the browser.
- Run `python smoke_test.py` in the virtual environment to verify simulation and HTTP endpoints. CI covers macOS, Windows and Linux; actual Windows and Intel Mac GUI operation still needs confirmation.

## Using it with Claude

Activate the project's virtual environment before launching Claude Code. Start `server.py`, then register the MCP server from the project folder:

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

## Citing SWMM Live

Please use the software citation metadata in [CITATION.cff](CITATION.cff) when referencing this project. Machine-readable research software metadata is available in [codemeta.json](codemeta.json).
