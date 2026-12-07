"""SWMM Live GUI 서버.

EPA SWMM GUI를 본뜬 웹 화면(static/)을 띄우고, inp 파일 하나를 원본으로 삼아
GUI 편집과 외부(Claude 등) 편집을 모두 반영한다.

    python server.py model.inp            # http://localhost:8765
    python server.py model.inp --no-autorun
"""
import argparse
import json
import math
import os
import re
import sys
import threading
import time
import traceback
import warnings
from datetime import datetime
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

# Check native imports in a subprocess before loading them in the server.
if __name__ == "__main__":
    # Redirected Windows streams may default to cp1252, which cannot encode Korean.
    # Use UTF-8 for logs without changing the model file encoding.
    for stream in (sys.stdout, sys.stderr):
        if stream is not None and hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="backslashreplace")
    from check_environment import check
    if not check():
        raise SystemExit(1)

warnings.filterwarnings("ignore")

from swmm_api import SwmmInput, read_out_file, read_rpt_file
from swmm_api.input_file.section_types import SECTION_TYPES
import swmm_api.input_file.macros as macros

HERE = os.path.dirname(os.path.abspath(__file__))
STATIC = os.path.join(HERE, "static")

# ----------------------------------------------------------------------------- 정의
NODE_SECS = {"junction": "JUNCTIONS", "outfall": "OUTFALLS", "divider": "DIVIDERS", "storage": "STORAGE"}
LINK_SECS = {"conduit": "CONDUITS", "pump": "PUMPS", "orifice": "ORIFICES", "weir": "WEIRS", "outlet": "OUTLETS"}
TYPE_LABEL = {"junction": "Junction", "outfall": "Outfall", "divider": "Divider", "storage": "Storage Unit",
              "conduit": "Conduit", "pump": "Pump", "orifice": "Orifice", "weir": "Weir", "outlet": "Outlet",
              "subcatchment": "Subcatchment", "raingage": "Rain Gage"}

# 객체 유형별로 Property Editor에 묶어 보여줄 섹션 (SWMM GUI와 같은 순서)
PROP_SECTIONS = {
    "junction": ["COORDINATES", "JUNCTIONS"],
    "outfall": ["COORDINATES", "OUTFALLS"],
    "divider": ["COORDINATES", "DIVIDERS"],
    "storage": ["COORDINATES", "STORAGE"],
    "conduit": ["CONDUITS", "XSECTIONS", "LOSSES"],
    "pump": ["PUMPS"],
    "orifice": ["ORIFICES", "XSECTIONS"],
    "weir": ["WEIRS", "XSECTIONS"],
    "outlet": ["OUTLETS"],
    "subcatchment": ["SUBCATCHMENTS", "SUBAREAS", "INFILTRATION"],
    "raingage": ["SYMBOLS", "RAINGAGES"],
}

# 섹션 안 속성 표시 순서 (SWMM GUI 순서). 없으면 swmm_api 순서
XS_ORDER = ["shape", "height", "parameter_2", "parameter_3", "parameter_4", "n_barrels", "culvert", "transect", "street", "curve_name"]
PROP_LAYOUT = {
    "conduit": [("CONDUITS", ["from_node", "to_node"]), ("XSECTIONS", XS_ORDER),
                ("CONDUITS", ["length", "roughness", "offset_upstream", "offset_downstream", "flow_initial", "flow_max"]),
                ("LOSSES", None)],
    "orifice": [("ORIFICES", ["from_node", "to_node", "orientation"]), ("XSECTIONS", XS_ORDER),
                ("ORIFICES", ["offset", "discharge_coefficient", "has_flap_gate", "hours_to_open"])],
    "weir": [("WEIRS", ["from_node", "to_node", "form"]), ("XSECTIONS", XS_ORDER),
             ("WEIRS", ["height_crest", "discharge_coefficient", "has_flap_gate", "n_end_contractions",
                        "discharge_coefficient_end", "can_surcharge", "road_width", "road_surface", "coefficient_curve"])],
}

# SWMM GUI의 속성 이름
LABELS = {
    "COORDINATES": {"x": "X-Coordinate", "y": "Y-Coordinate"},
    "SYMBOLS": {"x": "X-Coordinate", "y": "Y-Coordinate"},
    "JUNCTIONS": {"elevation": "Invert El.", "depth_max": "Max. Depth", "depth_init": "Initial Depth",
                  "depth_surcharge": "Surcharge Depth", "area_ponded": "Ponded Area"},
    "OUTFALLS": {"elevation": "Invert El.", "kind": "Type", "data": "Fixed Stage / Tidal Curve / Series",
                 "has_flap_gate": "Tide Gate", "route_to": "Route To"},
    "STORAGE": {"elevation": "Invert El.", "depth_max": "Max. Depth", "depth_init": "Initial Depth",
                "kind": "Storage Curve", "data": "Curve Name / Coeff. Expon. Const.",
                "depth_surcharge": "Surcharge Depth", "frac_evaporation": "Evap. Factor",
                "suction_head": "Seepage Suction Head", "hydraulic_conductivity": "Seepage Conductivity",
                "moisture_deficit_init": "Seepage Initial Deficit"},
    "DIVIDERS": {"elevation": "Invert El.", "link": "Diverted Link", "kind": "Type", "data": "Parameters",
                 "depth_max": "Max. Depth", "depth_init": "Initial Depth", "depth_surcharge": "Surcharge Depth",
                 "area_ponded": "Ponded Area"},
    "CONDUITS": {"from_node": "Inlet Node", "to_node": "Outlet Node", "length": "Length", "roughness": "Roughness",
                 "offset_upstream": "Inlet Offset", "offset_downstream": "Outlet Offset",
                 "flow_initial": "Initial Flow", "flow_max": "Maximum Flow"},
    "XSECTIONS": {"shape": "Shape", "height": "Max. Depth (Geom1)", "parameter_2": "Geom2",
                  "parameter_3": "Geom3", "parameter_4": "Geom4", "n_barrels": "Barrels",
                  "culvert": "Culvert Code", "transect": "Transect", "curve_name": "Shape Curve", "street": "Street"},
    "LOSSES": {"entrance": "Entry Loss Coeff.", "exit": "Exit Loss Coeff.", "average": "Avg. Loss Coeff.",
               "has_flap_gate": "Flap Gate", "seepage_rate": "Seepage Loss Rate"},
    "PUMPS": {"from_node": "Inlet Node", "to_node": "Outlet Node", "curve_name": "Pump Curve",
              "status": "Initial Status", "depth_on": "Startup Depth", "depth_off": "Shutoff Depth"},
    "ORIFICES": {"from_node": "Inlet Node", "to_node": "Outlet Node", "orientation": "Type", "offset": "Inlet Offset",
                 "discharge_coefficient": "Discharge Coeff.", "has_flap_gate": "Flap Gate",
                 "hours_to_open": "Time to Open/Close"},
    "WEIRS": {"from_node": "Inlet Node", "to_node": "Outlet Node", "form": "Type", "height_crest": "Inlet Offset",
              "discharge_coefficient": "Discharge Coeff.", "has_flap_gate": "Flap Gate",
              "n_end_contractions": "End Contractions", "discharge_coefficient_end": "End Coeff.",
              "can_surcharge": "Can Surcharge", "road_width": "Road Width", "road_surface": "Road Surface",
              "coefficient_curve": "Coeff. Curve"},
    "OUTLETS": {"from_node": "Inlet Node", "to_node": "Outlet Node", "offset": "Inlet Offset",
                "curve_type": "Rating Curve", "curve_description": "Curve Name / Coeff. Expon.",
                "has_flap_gate": "Flap Gate"},
    "SUBCATCHMENTS": {"rain_gage": "Rain Gage", "outlet": "Outlet", "area": "Area", "width": "Width",
                      "slope": "% Slope", "imperviousness": "% Imperv", "curb_length": "Curb Length",
                      "snow_pack": "Snow Pack"},
    "SUBAREAS": {"n_imperv": "N-Imperv", "n_perv": "N-Perv", "storage_imperv": "Dstore-Imperv",
                 "storage_perv": "Dstore-Perv", "pct_zero": "%Zero-Imperv", "route_to": "Subarea Routing",
                 "pct_routed": "Percent Routed"},
    "INFILTRATION": {"rate_max": "Max. Infil. Rate", "rate_min": "Min. Infil. Rate", "decay": "Decay Constant",
                     "time_dry": "Drying Time", "volume_max": "Max. Volume", "suction_head": "Suction Head",
                     "hydraulic_conductivity": "Conductivity", "moisture_deficit_init": "Initial Deficit",
                     "curve_no": "Curve Number", "kind": "Method"},
    "RAINGAGES": {"form": "Rain Format", "interval": "Time Interval", "SCF": "Snow Catch Factor",
                  "source": "Data Source", "timeseries": "Series Name", "filename": "File Name",
                  "station": "Station ID", "units": "Rain Units"},
}

CHOICES = {
    ("OUTFALLS", "kind"): ["FREE", "NORMAL", "FIXED", "TIDAL", "TIMESERIES"],
    ("XSECTIONS", "shape"): ["CIRCULAR", "FORCE_MAIN", "FILLED_CIRCULAR", "RECT_CLOSED", "RECT_OPEN",
                             "TRAPEZOIDAL", "TRIANGULAR", "HORIZ_ELLIPSE", "VERT_ELLIPSE", "ARCH", "PARABOLIC",
                             "POWER", "RECT_TRIANGULAR", "RECT_ROUND", "MODBASKETHANDLE", "EGG", "HORSESHOE",
                             "GOTHIC", "CATENARY", "SEMIELLIPTICAL", "BASKETHANDLE", "SEMICIRCULAR",
                             "IRREGULAR", "CUSTOM", "STREET", "DUMMY"],
    ("RAINGAGES", "form"): ["INTENSITY", "VOLUME", "CUMULATIVE"],
    ("RAINGAGES", "source"): ["TIMESERIES", "FILE"],
    ("SUBAREAS", "route_to"): ["OUTLET", "IMPERVIOUS", "PERVIOUS"],
    ("STORAGE", "kind"): ["FUNCTIONAL", "TABULAR", "CYLINDRICAL", "CONICAL", "PARABOLIC", "PYRAMIDAL"],
    ("PUMPS", "status"): ["ON", "OFF"],
    ("ORIFICES", "orientation"): ["SIDE", "BOTTOM"],
    ("WEIRS", "form"): ["TRANSVERSE", "SIDEFLOW", "V-NOTCH", "TRAPEZOIDAL", "ROADWAY"],
    ("OUTLETS", "curve_type"): ["FUNCTIONAL/DEPTH", "FUNCTIONAL/HEAD", "TABULAR/DEPTH", "TABULAR/HEAD"],
    ("DIVIDERS", "kind"): ["CUTOFF", "OVERFLOW", "TABULAR", "WEIR"],
}

# 결과 변수 (SWMM Map Browser 이름)
RESULT_VARS = {
    "subcatchment": [("rainfall", "Rainfall"), ("snow_depth", "Snow Depth"), ("evaporation", "Evaporation"),
                     ("infiltration", "Infiltration"), ("runoff", "Runoff"), ("groundwater_outflow", "GW Flow"),
                     ("groundwater_elevation", "GW Elev."), ("soil_moisture", "Soil Moisture")],
    "node": [("depth", "Depth"), ("head", "Head"), ("volume", "Volume"), ("lateral_inflow", "Lateral Inflow"),
             ("total_inflow", "Total Inflow"), ("flooding", "Flooding")],
    "link": [("flow", "Flow"), ("depth", "Depth"), ("velocity", "Velocity"), ("volume", "Volume"),
             ("capacity", "Capacity")],
}

# Project Browser 트리 (SWMM 5.2 순서). (표시명, 섹션 또는 객체유형)
TREE = [
    ("Title/Notes", [("Title/Notes", "sec:TITLE")]),
    ("Options", [("General / Dates / Time Steps", "sec:OPTIONS"), ("Reporting", "sec:REPORT"),
                 ("Interface Files", "sec:FILES")]),
    ("Climatology", [("Temperature", "sec:TEMPERATURE"), ("Evaporation", "sec:EVAPORATION"),
                     ("Adjustments", "sec:ADJUSTMENTS")]),
    ("Hydrology", [("Rain Gages", "obj:raingage"), ("Subcatchments", "obj:subcatchment"),
                   ("Aquifers", "sec:AQUIFERS"), ("Snow Packs", "sec:SNOWPACKS"),
                   ("Unit Hydrographs", "sec:HYDROGRAPHS"), ("LID Controls", "sec:LID_CONTROLS")]),
    ("Hydraulics", [("Junctions", "obj:junction"), ("Outfalls", "obj:outfall"), ("Dividers", "obj:divider"),
                    ("Storage Units", "obj:storage"), ("Conduits", "obj:conduit"), ("Pumps", "obj:pump"),
                    ("Orifices", "obj:orifice"), ("Weirs", "obj:weir"), ("Outlets", "obj:outlet"),
                    ("Transects", "sec:TRANSECTS"), ("Streets", "sec:STREETS"), ("Inlets", "sec:INLETS"),
                    ("Controls", "sec:CONTROLS")]),
    ("Quality", [("Pollutants", "sec:POLLUTANTS"), ("Land Uses", "sec:LANDUSES")]),
    ("Curves", [("Curves", "sec:CURVES")]),
    ("Time Series", [("Time Series", "sec:TIMESERIES")]),
    ("Time Patterns", [("Time Patterns", "sec:PATTERNS")]),
    ("Map Labels", [("Map Labels", "sec:LABELS")]),
    ("Other Sections", [(s, "sec:" + s) for s in [
        "INFLOWS", "DWF", "RDII", "LOSSES", "GROUNDWATER", "GWF", "LID_USAGE", "COVERAGES", "LOADINGS",
        "BUILDUP", "WASHOFF", "TREATMENT", "INLET_USAGE", "TAGS", "VERTICES", "POLYGONS", "COORDINATES",
        "SYMBOLS", "MAP", "BACKDROP", "PROFILES"]]),
]

ID_PREFIX = {"junction": "J", "outfall": "Out", "divider": "D", "storage": "SU", "conduit": "C", "pump": "P",
             "orifice": "OR", "weir": "W", "outlet": "OL", "subcatchment": "S", "raingage": "RG"}


# ----------------------------------------------------------------------------- 유틸
def jnum(v, nd=6):
    """JSON에 안전한 숫자."""
    if v is None:
        return None
    if isinstance(v, bool):
        return v
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    if math.isnan(f) or math.isinf(f):
        return None
    return round(f, nd)


def jval(v):
    """속성값을 화면 표시용 문자열로."""
    if v is None:
        return ""
    if isinstance(v, bool):
        return "YES" if v else "NO"
    if isinstance(v, float):
        return "" if math.isnan(v) else (f"{v:g}")
    if isinstance(v, (list, tuple)):
        return " ".join(jval(x) for x in v)
    return str(v)


def is_nan(v):
    return isinstance(v, float) and math.isnan(v)


def ensure_section(inp, sec):
    if sec not in inp:
        inp[sec] = SECTION_TYPES[sec].create_section()
    return inp[sec]


def poly_area(pts):
    s = 0.0
    for (x1, y1), (x2, y2) in zip(pts, pts[1:] + pts[:1]):
        s += x1 * y2 - x2 * y1
    return abs(s) / 2


def split_sections(text):
    """inp 텍스트를 [(섹션명, 블록텍스트)]로 나눈다. 첫 헤더 이전은 이름 None."""
    parts, name, buf = [], None, []
    for line in text.splitlines(keepends=True):
        m = re.match(r"^\s*\[([A-Za-z_]+)\]", line)
        if m:
            parts.append((name, "".join(buf)))
            name, buf = m.group(1).upper(), [line]
        else:
            buf.append(line)
    parts.append((name, "".join(buf)))
    return parts


# ----------------------------------------------------------------------------- 프로젝트
class Project:
    def __init__(self, path, autorun=True):
        self.path = os.path.abspath(path)
        self.base = os.path.splitext(self.path)[0]
        self.lock = threading.RLock()
        self.run_lock = threading.Lock()
        self.autorun = autorun
        self.version = 0
        self.mtime = None
        self.inp = None
        self.model = None
        self.load_error = None
        self.res = None          # 결과 캐시
        self.res_mtime = None
        self.sim = {"state": "none", "message": "Results not available", "time": None}
        self.stats = None          # 요소별 결과 통계 (에이전트 질의·변화량용)
        self.prev_stats = None
        self.selection = {}        # GUI에서 선택한 객체·시점
        self.reload(force=True)
        if os.path.exists(self.base + ".out") and os.path.getmtime(self.base + ".out") >= self.mtime:
            self.sim = {"state": "ok", "message": "Results from previous run", "time": None}
            self.sim.update(self._continuity())
            import agent
            self.stats = agent.compute_stats(self)

    # ---------------------------------------------------------------- 불러오기 / 저장
    def reload(self, force=False):
        with self.lock:
            m = os.path.getmtime(self.path)
            if not force and m == self.mtime:
                return False
            self.mtime = m
            try:
                self.inp = SwmmInput(self.path)
                self.model = self._build_model()
                self.load_error = None
            except Exception as e:
                self.load_error = f"{type(e).__name__}: {e}"
            self.version += 1
            return True

    def save(self):
        with self.lock:
            self.inp.write_file(self.path)
            self.reload(force=True)
            self.mark_invalid()
        if self.autorun:
            self.run_async()

    def mark_invalid(self):
        if self.sim.get("state") in ("ok", "error", "none"):
            self.sim = {"state": "invalid", "message": "Results are out of date: run required",
                        "time": self.sim.get("time")}

    # ---------------------------------------------------------------- 모델 요약
    def _sec(self, name):
        return self.inp[name] if name in self.inp else {}

    def units(self):
        fu = str(self.inp.OPTIONS.get("FLOW_UNITS", "CFS")).upper() if "OPTIONS" in self.inp else "CFS"
        return fu, fu in ("CMS", "LPS", "MLD")

    def _build_model(self):
        inp = self.inp
        coords = {k: (c.x, c.y) for k, c in self._sec("COORDINATES").items()}
        verts = {k: [tuple(p) for p in v.vertices] for k, v in self._sec("VERTICES").items()}
        offsets_elev = str(inp.OPTIONS.get("LINK_OFFSETS", "DEPTH")).upper() == "ELEVATION" if "OPTIONS" in inp else False

        nodes = []
        node_inv = {}
        for kind, sec in NODE_SECS.items():
            for name, n in self._sec(sec).items():
                inv = jnum(getattr(n, "elevation", None))
                node_inv[name] = inv or 0
                xy = coords.get(name)
                nodes.append({"id": name, "type": kind, "x": xy[0] if xy else None, "y": xy[1] if xy else None,
                              "invert": inv, "maxDepth": jnum(getattr(n, "depth_max", 0)) or 0,
                              "initDepth": jnum(getattr(n, "depth_init", 0)) or 0})

        xsec = self._sec("XSECTIONS")
        links = []
        for kind, sec in LINK_SECS.items():
            for name, l in self._sec(sec).items():
                a, b = l.from_node, l.to_node
                pts = []
                if a in coords and b in coords:
                    pts = [coords[a]] + verts.get(name, []) + [coords[b]]
                xs = xsec.get(name) if hasattr(xsec, "get") else None
                length = jnum(getattr(l, "length", None))
                slope = None
                if kind == "conduit" and length:
                    ou, od = jnum(l.offset_upstream) or 0, jnum(l.offset_downstream) or 0
                    zu = ou if offsets_elev else node_inv.get(a, 0) + ou
                    zd = od if offsets_elev else node_inv.get(b, 0) + od
                    slope = round((zu - zd) / length * 100, 4)
                links.append({"id": name, "type": kind, "from": a, "to": b,
                              "x": [p[0] for p in pts], "y": [p[1] for p in pts],
                              "maxDepth": jnum(getattr(xs, "height", None)) if xs else None,
                              "shape": getattr(xs, "shape", None) if xs else None,
                              "roughness": jnum(getattr(l, "roughness", None)), "length": length, "slope": slope})

        polys = {k: [tuple(p) for p in v.polygon] for k, v in self._sec("POLYGONS").items()}
        subs = []
        for name, s in self._sec("SUBCATCHMENTS").items():
            pts = polys.get(name, [])
            cx = sum(p[0] for p in pts) / len(pts) if pts else None
            cy = sum(p[1] for p in pts) / len(pts) if pts else None
            subs.append({"id": name, "x": [p[0] for p in pts], "y": [p[1] for p in pts], "cx": cx, "cy": cy,
                         "outlet": s.outlet, "gage": s.rain_gage, "area": jnum(s.area), "width": jnum(s.width),
                         "slope": jnum(s.slope), "imperv": jnum(s.imperviousness)})

        syms = self._sec("SYMBOLS")
        gages = []
        for name, g in self._sec("RAINGAGES").items():
            s = syms.get(name) if hasattr(syms, "get") else None
            gages.append({"id": name, "x": s.x if s else None, "y": s.y if s else None,
                          "series": getattr(g, "timeseries", None)})

        labels = []
        for k, lab in self._sec("LABELS").items() if hasattr(self._sec("LABELS"), "items") else []:
            try:
                labels.append({"x": lab.x, "y": lab.y, "text": lab.label})
            except Exception:
                pass

        # 트리 항목
        tree = []
        for group, items in TREE:
            g = {"group": group, "items": []}
            for label, key in items:
                kind, val = key.split(":")
                if kind == "obj":
                    sec = NODE_SECS.get(val) or LINK_SECS.get(val) or {"subcatchment": "SUBCATCHMENTS",
                                                                       "raingage": "RAINGAGES"}[val]
                    names = list(self._sec(sec).keys())
                else:
                    sec = val
                    s = self._sec(sec)
                    names = list(s.keys()) if hasattr(s, "keys") and sec not in ("TITLE", "OPTIONS", "REPORT", "FILES", "MAP", "BACKDROP") else []
                g["items"].append({"label": label, "key": key, "section": sec, "present": sec in inp,
                                   "names": names[:5000]})
            tree.append(g)

        fu, si = self.units()
        opts = {}
        if "OPTIONS" in inp:
            for k, v in inp.OPTIONS.items():
                opts[k] = jval(v) if not hasattr(v, "isoformat") else v.isoformat()
        return {"file": os.path.basename(self.path), "title": jval(self._sec("TITLE")).strip() if "TITLE" in inp else "",
                "flowUnits": fu, "si": si, "options": opts, "offsets": "ELEVATION" if offsets_elev else "DEPTH",
                "nodes": nodes, "links": links, "subs": subs, "gages": gages, "labels": labels, "tree": tree,
                "resultVars": {k: [{"var": a, "label": b} for a, b in v] for k, v in RESULT_VARS.items()}}

    # ---------------------------------------------------------------- 객체 속성
    def obj_props(self, otype, oid):
        props = [{"label": "Name", "value": oid, "editable": False}]
        if otype == "subcatchment":
            m = next((s for s in self.model["subs"] if s["id"] == oid), None)
            if m and m["cx"] is not None:
                props.append({"label": "X-Coordinate", "value": f"{m['cx']:.3f}", "editable": False})
                props.append({"label": "Y-Coordinate", "value": f"{m['cy']:.3f}", "editable": False})
        layout = PROP_LAYOUT.get(otype) or [(sec, None) for sec in PROP_SECTIONS[otype]]
        for sec, order in layout:
            s = self._sec(sec)
            obj = s.get(oid) if hasattr(s, "get") else None
            if obj is None:
                if sec == "LOSSES":  # SWMM GUI는 손실계수를 항상 보여준다: 없으면 0으로 표시, 편집 시 생성
                    for attr, lab in LABELS["LOSSES"].items():
                        props.append({"section": sec, "attr": attr, "label": lab,
                                      "value": "NO" if attr == "has_flap_gate" else "0", "editable": True,
                                      "choices": ["YES", "NO"] if attr == "has_flap_gate" else None, "create": True})
                continue
            attrs = list(obj.attributes if hasattr(obj, "attributes") else vars(obj).keys())
            if order:
                attrs = [a for a in order if a in attrs]
            for attr in attrs:
                # 식별자 열은 Name으로 이미 표시 (Divider의 link는 실제 속성이라 남김)
                if attr in ("name", "node", "subcatchment", "gage") or (attr == "link" and sec != "DIVIDERS"):
                    continue
                v = getattr(obj, attr, None)
                ch = CHOICES.get((sec, attr))
                if isinstance(v, bool):
                    ch = ["YES", "NO"]
                props.append({"section": sec, "attr": attr, "label": LABELS.get(sec, {}).get(attr, attr),
                              "value": jval(v), "editable": True, "choices": ch})
        # 결과 요약
        res = self.result_summary(otype, oid)
        return {"type": otype, "typeLabel": TYPE_LABEL[otype], "id": oid, "props": props, "results": res}

    def set_prop(self, section, oid, attr, value, create=False, commit=True):
        with self.lock:
            s = ensure_section(self.inp, section)
            if oid not in s:
                if create and section == "LOSSES":
                    s.add_inp_lines([[oid, "0", "0", "0", "NO", "0"]])
                else:
                    raise KeyError(f"{section}에 {oid} 없음")
            obj = s[oid]
            cur = getattr(obj, attr)
            setattr(obj, attr, self._convert(cur, value))
            if commit:
                self.save()

    @staticmethod
    def _convert(cur, value):
        value = str(value).strip()
        if isinstance(cur, bool):
            return value.upper() in ("YES", "TRUE", "1", "ON")
        if isinstance(cur, (list, tuple)):
            out = []
            for t in value.split():
                try:
                    out.append(float(t))
                except ValueError:
                    out.append(t)
            return out
        if value == "" or value == "*":
            return float("nan") if isinstance(cur, float) else value
        if isinstance(cur, int):
            return int(float(value))
        if isinstance(cur, float):
            try:
                return float(value)
            except ValueError:
                return value  # NaN 자리에 문자열(곡선 이름 등)
        return value

    # ---------------------------------------------------------------- 객체 추가 / 삭제
    def _new_id(self, otype):
        p = ID_PREFIX[otype]
        used = set()
        for sec in list(NODE_SECS.values()) + list(LINK_SECS.values()) + ["SUBCATCHMENTS", "RAINGAGES"]:
            used |= set(self._sec(sec).keys())
        i = 1
        while f"{p}{i}" in used:
            i += 1
        return f"{p}{i}"

    def add(self, d, commit=True):
        otype = d["type"]
        with self.lock:
            inp = self.inp
            fu, si = self.units()
            oid = d.get("id") or self._new_id(otype)
            if otype in NODE_SECS:
                sec = NODE_SECS[otype]
                line = {"junction": [oid, "0", "0", "0", "0", "0"],
                        "outfall": [oid, "0", "FREE", "NO"],
                        "storage": [oid, "0", "0", "0", "FUNCTIONAL", "1000", "0", "0", "0", "0"],
                        "divider": None}[otype]
                if line is None:
                    raise ValueError("Divider는 Diverted Link가 필요해 Other Sections → DIVIDERS에서 추가")
                ensure_section(inp, sec).add_inp_lines([line])
                ensure_section(inp, "COORDINATES").add_inp_lines([[oid, str(d["x"]), str(d["y"])]])
            elif otype in LINK_SECS:
                a, b = d["from"], d["to"]
                ca, cb = self._sec("COORDINATES").get(a), self._sec("COORDINATES").get(b)
                length = round(math.hypot(cb.x - ca.x, cb.y - ca.y), 2) if ca and cb else 100
                sec = LINK_SECS[otype]
                if otype == "conduit":
                    ensure_section(inp, sec).add_inp_lines([[oid, a, b, str(max(length, 1)), "0.013" if si else "0.01", "0", "0", "0", "0"]])
                    ensure_section(inp, "XSECTIONS").add_inp_lines([[oid, "CIRCULAR", "1", "0", "0", "0", "1"]])
                elif otype == "pump":
                    ensure_section(inp, sec).add_inp_lines([[oid, a, b, "*", "ON", "0", "0"]])
                elif otype == "orifice":
                    ensure_section(inp, sec).add_inp_lines([[oid, a, b, "SIDE", "0", "0.65", "NO", "0"]])
                    ensure_section(inp, "XSECTIONS").add_inp_lines([[oid, "RECT_CLOSED", "1", "1", "0", "0"]])
                elif otype == "weir":
                    ensure_section(inp, sec).add_inp_lines([[oid, a, b, "TRANSVERSE", "0", "1.84" if si else "3.33", "NO", "0", "0", "YES"]])
                    ensure_section(inp, "XSECTIONS").add_inp_lines([[oid, "RECT_OPEN", "1", "1", "0", "0"]])
                elif otype == "outlet":
                    ensure_section(inp, sec).add_inp_lines([[oid, a, b, "0", "FUNCTIONAL/DEPTH", "10", "0.5", "NO"]])
                verts = d.get("vertices") or []
                if verts:
                    ensure_section(inp, "VERTICES").add_obj(SECTION_TYPES["VERTICES"](oid, [tuple(map(float, p)) for p in verts]))
            elif otype == "subcatchment":
                pts = d["points"]
                area = poly_area(pts) / (10000 if si else 43560)
                gage = next(iter(self._sec("RAINGAGES").keys()), "*")
                cx, cy = sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts)
                outlet = d.get("outlet")
                if not outlet:  # 가장 가까운 절점을 유출구로
                    best = None
                    for k, c in self._sec("COORDINATES").items():
                        dd = (c.x - cx) ** 2 + (c.y - cy) ** 2
                        if best is None or dd < best[0]:
                            best = (dd, k)
                    outlet = best[1] if best else "*"
                ensure_section(inp, "SUBCATCHMENTS").add_inp_lines([[oid, gage, outlet, f"{area:.4f}", "25", "500", "0.5", "0"]])
                ensure_section(inp, "SUBAREAS").add_inp_lines([[oid, "0.01", "0.1", "1.27" if si else "0.05", "1.27" if si else "0.05", "25", "OUTLET"]])
                method = str(inp.OPTIONS.get("INFILTRATION", "HORTON")).upper()
                inf = {"HORTON": ["76.2", "12.7", "4", "7", "0"] if si else ["3", "0.5", "4", "7", "0"],
                       "MODIFIED_HORTON": ["76.2", "12.7", "4", "7", "0"] if si else ["3", "0.5", "4", "7", "0"],
                       "GREEN_AMPT": ["89", "12.7", "0.26"] if si else ["3.5", "0.5", "0.26"],
                       "MODIFIED_GREEN_AMPT": ["89", "12.7", "0.26"] if si else ["3.5", "0.5", "0.26"],
                       "CURVE_NUMBER": ["75", "0.5", "7"]}.get(method, ["76.2", "12.7", "4", "7", "0"])
                ensure_section(inp, "INFILTRATION").add_inp_lines([[oid] + inf])
                ensure_section(inp, "POLYGONS").add_obj(SECTION_TYPES["POLYGONS"](oid, [tuple(map(float, p)) for p in pts]))
            elif otype == "raingage":
                ts = next(iter(self._sec("TIMESERIES").keys()), "*")
                ensure_section(inp, "RAINGAGES").add_inp_lines([[oid, "INTENSITY", "1:00", "1.0", "TIMESERIES", ts]])
                ensure_section(inp, "SYMBOLS").add_inp_lines([[oid, str(d["x"]), str(d["y"])]])
            else:
                raise ValueError(otype)
            if commit:
                self.save()
            return oid

    def delete(self, otype, oid, commit=True):
        with self.lock:
            inp = self.inp
            if otype in NODE_SECS:
                macros.delete_node(inp, oid)
            elif otype in LINK_SECS:
                macros.delete_link(inp, oid)
            elif otype == "subcatchment":
                macros.delete_subcatchment(inp, oid)
            elif otype == "raingage":
                inp.RAINGAGES.pop(oid, None)
                if "SYMBOLS" in inp:
                    inp.SYMBOLS.pop(oid, None)
            if commit:
                self.save()

    def move(self, otype, oid, x, y, commit=True):
        with self.lock:
            sec = "SYMBOLS" if otype == "raingage" else "COORDINATES"
            obj = ensure_section(self.inp, sec).get(oid)
            if obj is None:
                ensure_section(self.inp, sec).add_inp_lines([[oid, str(x), str(y)]])
            else:
                obj.x, obj.y = float(x), float(y)
            if commit:
                self.save()

    # ---------------------------------------------------------------- 섹션 원문 편집
    def section_text(self, name):
        with open(self.path, encoding="utf-8", errors="replace") as f:
            for sec, block in split_sections(f.read()):
                if sec == name:
                    return block, True
        return f"[{name}]\n", False

    def set_section_text(self, name, text):
        text = text.rstrip() + "\n\n"
        if not re.match(r"^\s*\[" + name + r"\]", text, re.I):
            text = f"[{name}]\n" + text
        with self.lock:
            with open(self.path, encoding="utf-8", errors="replace") as f:
                parts = split_sections(f.read())
            if any(s == name for s, _ in parts):
                parts = [(s, text if s == name else b) for s, b in parts]
            else:
                parts.append((name, text))
            new = "".join(b for _, b in parts)
            tmp = self.path + ".check.inp"
            with open(tmp, "w", encoding="utf-8") as f:
                f.write(new)
            try:
                SwmmInput(tmp)  # 문법 확인
            finally:
                os.remove(tmp)
            with open(self.path, "w", encoding="utf-8") as f:
                f.write(new)
            self.reload(force=True)
            self.mark_invalid()
        if self.autorun:
            self.run_async()

    # ---------------------------------------------------------------- 모의
    def run_async(self):
        threading.Thread(target=self.run, daemon=True).start()

    def run(self):
        from pyswmm import Simulation
        if not self.run_lock.acquire(blocking=False):
            return self.sim
        try:
            self.sim = {"state": "running", "message": "Running simulation...", "time": None}
            self.version += 1
            t0 = time.time()
            try:
                with Simulation(self.path) as sim:
                    for _ in sim:
                        pass
                self.sim = {"state": "ok", "message": "Simulation was successful."}
            except Exception as e:
                self.sim = {"state": "error", "message": f"Run was unsuccessful: {e}"}
            self.sim["elapsed"] = round(time.time() - t0, 2)
            self.sim["time"] = datetime.now().strftime("%H:%M:%S")
            self.sim.update(self._continuity())
            if self.sim.get("errors"):
                self.sim["state"] = "error"
                self.sim["message"] = "Run was unsuccessful due to errors."
            self.res, self.res_mtime = None, None
            # 에이전트용: 직전 통계와 새 통계를 보관해 변화량 계산에 쓴다
            import agent
            self.prev_stats = self.stats
            self.stats = agent.compute_stats(self) if self.sim["state"] == "ok" else None
            self.version += 1
            return self.sim
        finally:
            self.run_lock.release()

    def _continuity(self):
        out = {}
        try:
            rpt = read_rpt_file(self.base + ".rpt")
            for key, fn in (("errors", "get_errors"), ("warnings", "get_warnings")):
                v = getattr(rpt, fn)() if hasattr(rpt, fn) else None
                if v:
                    out[key] = self._fmt_msgs(v)[:30]
            for key, lab in [("runoff_quantity_continuity", "runoff"), ("flow_routing_continuity", "routing"),
                             ("groundwater_continuity", "groundwater"), ("quality_routing_continuity", "quality")]:
                try:
                    c = getattr(rpt, key)
                    if isinstance(c, dict) and "Continuity Error (%)" in c:
                        out[lab + "Error"] = jnum(c["Continuity Error (%)"], 3)
                except Exception:
                    pass
        except Exception:
            pass
        return out

    @staticmethod
    def _fmt_msgs(v):
        # swmm_api는 {"ERROR 134": [" Node J6 ..."]} 형태로 준다
        if isinstance(v, dict):
            return [f"{k}:{m}" for k, ms in v.items() for m in (ms if isinstance(ms, (list, tuple)) else [ms])]
        if isinstance(v, (list, tuple)):
            return [str(x) for x in v]
        return [str(v)]

    def _start_datetime(self):
        o = self.inp.OPTIONS if "OPTIONS" in self.inp else {}
        d, t = o.get("START_DATE"), o.get("START_TIME")
        if hasattr(d, "year"):
            return datetime.combine(d, t if hasattr(t, "hour") else datetime.min.time())
        return None

    # ---------------------------------------------------------------- 결과
    def results(self):
        out_path = self.base + ".out"
        if not os.path.exists(out_path) or self.sim.get("state") in ("running", "error"):
            return None
        m = os.path.getmtime(out_path)
        if self.res is not None and self.res_mtime == m:
            return self.res
        try:
            out = read_out_file(out_path)
            df = out.to_frame()
        except Exception:
            return None
        t0 = df.index[0]
        start = self._start_datetime() or t0
        self.res = {"df": df, "elapsed": [round((t - start).total_seconds() / 3600, 5) for t in df.index],
                    "dates": [t.strftime("%m/%d/%Y %H:%M:%S") for t in df.index],
                    "columns": set(df.columns)}
        self.res_mtime = m
        return self.res

    def results_meta(self):
        r = self.results()
        if r is None:
            return None
        df = r["df"]
        kinds = {}
        for kind in ("subcatchment", "node", "link", "system"):
            if kind in df.columns.get_level_values(0):
                sub = df[kind]
                kinds[kind] = {"ids": sorted(set(sub.columns.get_level_values(0))),
                               "vars": sorted(set(sub.columns.get_level_values(1)))}
        return {"elapsed": r["elapsed"], "dates": r["dates"], "kinds": kinds}

    def result_var(self, kind, var):
        r = self.results()
        if r is None:
            return None
        df = r["df"]
        out = {}
        for col in df.columns:
            if col[0] == kind and col[2] == var:
                out[col[1]] = [jnum(v, 5) for v in df[col].values]
        return out

    def result_series(self, kind, oid, var):
        r = self.results()
        if r is None:
            return None
        key = (kind, oid if kind != "system" else "", var) if kind == "system" else (kind, oid, var)
        if kind == "system":
            cols = [c for c in r["df"].columns if c[0] == "system" and c[2] == var]
            if not cols:
                return None
            key = cols[0]
        if key not in r["columns"]:
            return None
        return {"x": r["elapsed"], "y": [jnum(v, 5) for v in r["df"][key].values]}

    def result_summary(self, otype, oid):
        r = self.results()
        if r is None or self.sim.get("state") == "invalid":
            return None
        kind = "subcatchment" if otype == "subcatchment" else "node" if otype in NODE_SECS else "link" if otype in LINK_SECS else None
        if kind is None:
            return None
        out = []
        for var, lab in RESULT_VARS[kind]:
            key = (kind, oid, var)
            if key in r["columns"]:
                s = r["df"][key]
                out.append({"label": "Max. " + lab, "value": jnum(s.max(), 4)})
        return out

    def report_text(self):
        p = self.base + ".rpt"
        if not os.path.exists(p):
            return "No report available. Run the simulation first."
        with open(p, encoding="utf-8", errors="replace") as f:
            return f.read()

    def summary_tables(self):
        p = self.base + ".rpt"
        if not os.path.exists(p):
            return {}
        rpt = read_rpt_file(p)
        tables = {}
        # SWMM Summary 창과 같은 순서
        order = ["subcatchment_runoff_summary", "lid_performance_summary", "groundwater_summary", "subcatchment_washoff_summary",
                 "node_depth_summary", "node_inflow_summary", "node_surcharge_summary", "node_flooding_summary",
                 "storage_volume_summary", "outfall_loading_summary", "link_flow_summary", "flow_classification_summary",
                 "conduit_surcharge_summary", "pumping_summary", "link_pollutant_load_summary", "street_flow_summary"]
        names = order + sorted(n for n in dir(rpt) if n.endswith("_summary") and n not in order)
        for name in names:
            if not name.endswith("_summary") or name.startswith("_"):
                continue
            try:
                v = getattr(rpt, name)
            except Exception:
                continue
            if v is None or not hasattr(v, "to_dict"):
                continue
            try:
                d = v.reset_index()
                tables[name.replace("_", " ").title()] = {
                    "columns": [str(c).replace("_", " ") for c in d.columns],
                    "rows": [[jval(x) if not isinstance(x, (int, float)) else jnum(x, 4) for x in row]
                             for row in d.values.tolist()]}
            except Exception:
                continue
        return tables

    # ---------------------------------------------------------------- 종단면
    def profile(self, start, end):
        inp = self.inp
        adj = {}
        for kind, sec in LINK_SECS.items():
            for name, l in self._sec(sec).items():
                adj.setdefault(l.from_node, []).append((l.to_node, name, kind, 1))
                adj.setdefault(l.to_node, []).append((l.from_node, name, kind, -1))
        # 하류 방향 우선 BFS, 없으면 양방향
        for directed in (True, False):
            prev, q, seen = {}, [start], {start}
            while q:
                n = q.pop(0)
                if n == end:
                    break
                for nb, ln, kind, d in adj.get(n, []):
                    if directed and d < 0:
                        continue
                    if nb not in seen:
                        seen.add(nb)
                        prev[nb] = (n, ln, kind)
                        q.append(nb)
            if end in seen:
                break
        else:
            raise ValueError("두 절점을 잇는 경로가 없음")
        path_links = []
        n = end
        while n != start:
            p, ln, kind = prev[n]
            path_links.append((p, n, ln, kind))
            n = p
        path_links.reverse()
        nodes_m = {x["id"]: x for x in self.model["nodes"]}
        offsets_elev = self.model["offsets"] == "ELEVATION"
        xsec = self._sec("XSECTIONS")
        dist = 0.0
        pn = [{"id": start, "station": 0.0, "invert": nodes_m[start]["invert"] or 0,
               "ground": (nodes_m[start]["invert"] or 0) + nodes_m[start]["maxDepth"]}]
        plinks = []
        for a, b, ln, kind in path_links:
            l = self._sec(LINK_SECS[kind])[ln]
            length = jnum(getattr(l, "length", None)) or 0
            if not length:
                xa, xb = nodes_m[a], nodes_m[b]
                length = math.hypot((xb["x"] or 0) - (xa["x"] or 0), (xb["y"] or 0) - (xa["y"] or 0))
            fwd = l.from_node == a
            ia, ib = nodes_m[a]["invert"] or 0, nodes_m[b]["invert"] or 0
            if kind == "conduit":
                ou, od = jnum(l.offset_upstream) or 0, jnum(l.offset_downstream) or 0
                oa, ob = (ou, od) if fwd else (od, ou)
            else:
                oa = ob = 0
            za = oa if offsets_elev and kind == "conduit" else ia + oa
            zb = ob if offsets_elev and kind == "conduit" else ib + ob
            xs = xsec.get(ln) if hasattr(xsec, "get") else None
            h = jnum(getattr(xs, "height", None)) if xs else 0
            plinks.append({"id": ln, "type": kind, "x0": dist, "x1": dist + length, "z0": za, "z1": zb, "h": h or 0})
            dist += length
            pn.append({"id": b, "station": dist, "invert": ib, "ground": ib + nodes_m[b]["maxDepth"]})
        heads = {}
        r = self.results()
        if r is not None:
            for x in pn:
                key = ("node", x["id"], "head")
                if key in r["columns"]:
                    heads[x["id"]] = [jnum(v, 4) for v in r["df"][key].values]
        return {"nodes": pn, "links": plinks, "heads": heads}

    # ---------------------------------------------------------------- 상태
    def state(self):
        return {"version": self.version, "file": os.path.basename(self.path), "sim": self.sim,
                "autorun": self.autorun, "loadError": self.load_error}


# ----------------------------------------------------------------------------- HTTP
PROJECT: Project = None


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *a, **kw):
        super().__init__(*a, directory=STATIC, **kw)

    def log_message(self, *a):
        pass

    def _json(self, obj, code=200):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _text(self, txt, code=200):
        body = txt.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _body(self):
        n = int(self.headers.get("Content-Length", 0))
        return json.loads(self.rfile.read(n) or b"{}")

    def do_GET(self):
        u = urlparse(self.path)
        if not u.path.startswith("/api/"):
            if u.path.endswith("plotly.min.js"):
                return self._plotly()
            if u.path == "/download.inp":
                with open(PROJECT.path, "rb") as f:
                    data = f.read()
                self.send_response(200)
                self.send_header("Content-Type", "text/plain; charset=utf-8")
                self.send_header("Content-Disposition", f'attachment; filename="{os.path.basename(PROJECT.path)}"')
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                return self.wfile.write(data)
            return super().do_GET()
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        P = PROJECT
        try:
            ep = u.path[5:]
            if ep == "state":
                return self._json(P.state())
            if ep == "model":
                return self._json(P.model or {})
            if ep == "object":
                return self._json(P.obj_props(q["type"], q["id"]))
            if ep == "section":
                text, exists = P.section_text(q["name"].upper())
                return self._json({"name": q["name"].upper(), "text": text, "exists": exists})
            if ep == "results/meta":
                return self._json(P.results_meta())
            if ep == "results/var":
                return self._json(P.result_var(q["kind"], q["var"]))
            if ep == "results/series":
                return self._json(P.result_series(q["kind"], q.get("id", ""), q["var"]))
            if ep == "report":
                return self._json({"text": P.report_text()})
            if ep == "summary":
                return self._json(P.summary_tables())
            if ep == "profile":
                return self._json(P.profile(q["from"], q["to"]))
            if ep == "selection":
                return self._json(P.selection)
            if ep.startswith("agent/"):
                import agent
                return self._text(agent.handle_get(P, ep[6:], q))
            if ep == "timeseries":
                return self._json(self._timeseries(q["name"]))
            return self._json({"error": "unknown endpoint"}, 404)
        except Exception as e:
            traceback.print_exc()
            return self._json({"error": f"{type(e).__name__}: {e}"}, 400)

    def do_POST(self):
        u = urlparse(self.path)
        P = PROJECT
        try:
            d = self._body()
            ep = u.path[5:]
            if ep == "object":
                P.set_prop(d["section"], d["id"], d["attr"], d["value"], d.get("create", False))
                return self._json({"ok": True})
            if ep == "add":
                return self._json({"ok": True, "id": P.add(d)})
            if ep == "delete":
                P.delete(d["type"], d["id"])
                return self._json({"ok": True})
            if ep == "move":
                P.move(d["type"], d["id"], d["x"], d["y"])
                return self._json({"ok": True})
            if ep == "section":
                P.set_section_text(d["name"].upper(), d["text"])
                return self._json({"ok": True})
            if ep == "run":
                return self._json(P.run())
            if ep == "selection":
                P.selection = {k: d.get(k) for k in ("type", "id", "tIdx", "date")}
                return self._json({"ok": True})
            if ep.startswith("agent/"):
                import agent
                return self._text(agent.handle_post(P, ep[6:], d))
            if ep == "autorun":
                P.autorun = bool(d.get("on"))
                P.version += 1
                return self._json({"ok": True})
            return self._json({"error": "unknown endpoint"}, 404)
        except Exception as e:
            traceback.print_exc()
            return self._json({"error": f"{type(e).__name__}: {e}"}, 400)

    def _timeseries(self, name):
        s = PROJECT._sec("TIMESERIES")
        ts = s.get(name) if hasattr(s, "get") else None
        if ts is None:
            return None
        xs, ys = [], []
        for i, row in enumerate(getattr(ts, "data", []) or []):
            t, v = row[0], row[-1]
            try:
                if hasattr(t, "hour"):
                    h = t.hour + t.minute / 60
                elif ":" in str(t):
                    hh, mm = str(t).split(":")[:2]
                    h = int(hh) + int(mm) / 60
                else:
                    h = float(t)
            except Exception:
                h = i
            xs.append(h)
            ys.append(jnum(v))
        return {"x": xs, "y": ys}

    def _plotly(self):
        import plotly
        p = os.path.join(os.path.dirname(plotly.__file__), "package_data", "plotly.min.js")
        with open(p, "rb") as f:
            data = f.read()
        self.send_response(200)
        self.send_header("Content-Type", "application/javascript")
        self.send_header("Cache-Control", "max-age=86400")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


def watch_loop(P, interval=1.0):
    """외부(Claude, 텍스트 편집기)에서 inp가 바뀌면 다시 읽고 자동 실행."""
    while True:
        time.sleep(interval)
        try:
            if os.path.getmtime(P.path) != P.mtime:
                time.sleep(0.3)  # 저장 완료 대기
                if P.reload():
                    P.mark_invalid()
                    print(f"[{time.strftime('%H:%M:%S')}] 외부 수정 감지 → 다시 읽음")
                    if P.autorun:
                        P.run()
                        print(f"[{time.strftime('%H:%M:%S')}] {P.sim['message']}")
        except FileNotFoundError:
            pass
        except Exception:
            traceback.print_exc()


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("inp")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--no-autorun", action="store_true")
    a = ap.parse_args()
    PROJECT = Project(a.inp, autorun=not a.no_autorun)
    if PROJECT.autorun and PROJECT.sim["state"] != "ok":
        PROJECT.run()
    threading.Thread(target=watch_loop, args=(PROJECT,), daemon=True).start()
    srv = ThreadingHTTPServer(("127.0.0.1", a.port), Handler)
    print(f"SWMM Live GUI: http://localhost:{a.port}")
    print(f"프로젝트: {PROJECT.path}  (종료: Ctrl+C)")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("종료")
