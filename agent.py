"""에이전트(Claude)용 압축 인터페이스.

원칙
1. inp·rpt·out 원문을 넘기지 않는다. 서버가 걸러서 몇 줄짜리 텍스트로 준다.
2. 수정 결과는 실행 전후 변화량만 준다.
3. 여러 수정은 한 번에 적용하고 저장·실행은 한 번만 한다.
"""
import math
import re
import sys
import time

from swmm_api import read_rpt_file


def _srv(P):
    # server.py가 __main__으로 실행돼도 같은 모듈 상수를 쓰도록
    return sys.modules[type(P).__module__]


# ============================================================ 숫자·표 서식
def g(v):
    if v is None:
        return "-"
    if isinstance(v, bool):
        return "YES" if v else "NO"
    if isinstance(v, (int, float)):
        if isinstance(v, float) and (math.isnan(v) or math.isinf(v)):
            return "-"
        return f"{v:.4g}"
    return str(v)


def table(rows, fields):
    out = ["|".join(fields)]
    for r in rows:
        out.append("|".join(g(r.get(f)) for f in fields))
    return "\n".join(out)


# ============================================================ 결과 통계 (rpt 기반, SWMM 공식 값)
def _col(df, prefix):
    for c in df.columns:
        if str(c).startswith(prefix):
            return c
    return None


def _vol_from(d):
    # {"Volume_hectare-m": .., "Volume_10^6 ltr": ..} 에서 10^6 단위 값을 고른다
    if not isinstance(d, dict):
        return None
    for k, v in d.items():
        if "10^6" in k:
            return v
    return next(iter(d.values()), None)


def compute_stats(P):
    try:
        rpt = read_rpt_file(P.base + ".rpt")
    except Exception:
        return None
    st = {"node": {}, "link": {}, "sub": {}, "kpi": {}}

    def fill(kind, df, mapping):
        if df is None:
            return
        cols = {k: _col(df, p) for k, p in mapping.items()}
        for idx, row in df.iterrows():
            d = st[kind].setdefault(str(idx), {})
            for k, c in cols.items():
                if c is not None:
                    v = row[c]
                    d[k] = float(v) if isinstance(v, (int, float)) else v

    fill("node", _safe(rpt, "node_depth_summary"), {"dmax": "Maximum_Depth", "hgl": "Maximum_HGL"})
    fill("node", _safe(rpt, "node_flooding_summary"), {"fhrs": "Hours_Flooded", "fq": "Maximum_Rate", "fvol": "Total_Flood_Volume"})
    fill("link", _safe(rpt, "link_flow_summary"), {"qmax": "Maximum_|Flow|", "vmax": "Maximum_|Veloc|", "qfull": "Max/_Full_Flow", "yfull": "Max/_Full_Depth"})
    fill("link", _safe(rpt, "conduit_surcharge_summary"), {"caplim": "Hours_Capacity_Limited"})
    fill("sub", _safe(rpt, "subcatchment_runoff_summary"), {"ro": "Total_Runoff_mm", "qpk": "Peak_Runoff", "C": "Runoff_Coeff"})
    # Total_Runoff_mm가 없으면(US 단위) in으로
    if st["sub"] and all("ro" not in v for v in st["sub"].values()):
        fill("sub", _safe(rpt, "subcatchment_runoff_summary"), {"ro": "Total_Runoff_in"})
    for d in st["node"].values():
        d.setdefault("fvol", 0.0); d.setdefault("fhrs", 0.0); d.setdefault("fq", 0.0)

    k = st["kpi"]
    rc = _safe(rpt, "flow_routing_continuity") or {}
    roc = _safe(rpt, "runoff_quantity_continuity") or {}
    k["flood_vol"] = _vol_from(rc.get("Flooding Loss"))
    k["outflow_vol"] = _vol_from(rc.get("External Outflow"))
    k["flooded_nodes"] = sum(1 for d in st["node"].values() if (d.get("fvol") or 0) > 0 or (d.get("fhrs") or 0) > 0)
    k["surcharged_links"] = sum(1 for d in st["link"].values() if (d.get("caplim") or 0) > 0)
    k["full_links"] = sum(1 for d in st["link"].values() if (d.get("yfull") or 0) >= 0.999)
    of = _safe(rpt, "outfall_loading_summary")
    if of is not None and len(of):
        c = _col(of, "Max_Flow")
        k["outfall_peak"] = float(of[c].max()) if c else None
    k["err_runoff"] = roc.get("Continuity Error (%)")
    k["err_routing"] = rc.get("Continuity Error (%)")
    return st


def _safe(rpt, name):
    try:
        return getattr(rpt, name)
    except Exception:
        return None


def units(P):
    fu, si = P.units()
    return {"flow": fu, "len": "m" if si else "ft", "vol": "10^6 L" if si else "10^6 gal",
            "area": "ha" if si else "ac", "depth": "mm" if si else "in"}


# ============================================================ 행 데이터 (입력값 + 결과)
DEFAULT_FIELDS = {
    "nodes": ["id", "type", "invert", "ymax", "dmax", "fvol", "fhrs"],
    "links": ["id", "type", "from", "to", "d", "L", "S", "qmax", "qfull", "yfull"],
    "subs": ["id", "outlet", "area", "imp", "qpk", "C"],
}
FIELD_HELP = (
    "nodes: id type invert ymax x y | results dmax hgl fhrs fq fvol\n"
    "links: id type from to shape d L S(%) n | results qmax vmax qfull(max/full flow) yfull(max/full depth) caplim(hrs)\n"
    "subs: id outlet gage area imp slope width | results ro qpk C"
)


def rows(P, kind):
    M, st = P.model, P.stats or {}
    out = []
    if kind == "nodes":
        for n in M["nodes"]:
            r = {"id": n["id"], "type": n["type"], "invert": n["invert"], "ymax": n["maxDepth"], "x": n["x"], "y": n["y"]}
            r.update(st.get("node", {}).get(n["id"], {}))
            out.append(r)
    elif kind == "links":
        for l in M["links"]:
            r = {"id": l["id"], "type": l["type"], "from": l["from"], "to": l["to"], "shape": l["shape"],
                 "d": l["maxDepth"], "L": l["length"], "S": l["slope"], "n": l["roughness"]}
            r.update(st.get("link", {}).get(l["id"], {}))
            out.append(r)
    elif kind == "subs":
        for s in M["subs"]:
            r = {"id": s["id"], "outlet": s["outlet"], "gage": s["gage"], "area": s["area"], "imp": s["imperv"],
                 "slope": s["slope"], "width": s["width"]}
            r.update(st.get("sub", {}).get(s["id"], {}))
            out.append(r)
    return out


_COND = re.compile(r"^\s*(\w+)\s*(>=|<=|!=|=|>|<|~)\s*(.+?)\s*$")


def apply_where(rs, where):
    if not where:
        return rs
    conds = []
    for part in re.split(r"\s+and\s+|,", where.strip()):
        if not part.strip():
            continue
        m = _COND.match(part)
        if not m:
            raise ValueError(f"filter syntax: {part!r} (use field>=value, joined by 'and')")
        conds.append(m.groups())

    def ok(r):
        for f, op, val in conds:
            v = r.get(f)
            if op == "~":
                if val.lower() not in str(v).lower():
                    return False
                continue
            try:
                a, b = float(v), float(val)
            except (TypeError, ValueError):
                a, b = str(v), val
                if op not in ("=", "!="):
                    return False
            if op == "=" and not a == b: return False
            if op == "!=" and not a != b: return False
            if op == ">" and not a > b: return False
            if op == "<" and not a < b: return False
            if op == ">=" and not a >= b: return False
            if op == "<=" and not a <= b: return False
        return True
    return [r for r in rs if ok(r)]


def apply_sort(rs, sort):
    if not sort:
        return rs
    desc = sort.startswith("-")
    key = sort.lstrip("-+")
    def k(r):
        v = r.get(key)
        try:
            return (0, float(v))
        except (TypeError, ValueError):
            return (1, str(v))
    return sorted(rs, key=k, reverse=desc)


# ============================================================ 객체 찾기·속성 이름 풀이
def find_type(P, oid):
    M = P.model
    for n in M["nodes"]:
        if n["id"] == oid: return n["type"]
    for l in M["links"]:
        if l["id"] == oid: return l["type"]
    for s in M["subs"]:
        if s["id"] == oid: return "subcatchment"
    for gg in M["gages"]:
        if gg["id"] == oid: return "raingage"
    return None


ALIASES = {
    "d": "XSECTIONS.height", "diameter": "XSECTIONS.height", "geom1": "XSECTIONS.height", "height": "XSECTIONS.height",
    "geom2": "XSECTIONS.parameter_2", "geom3": "XSECTIONS.parameter_3", "geom4": "XSECTIONS.parameter_4",
    "shape": "XSECTIONS.shape", "barrels": "XSECTIONS.n_barrels",
    "n": "roughness", "l": "length",
    "imp": "imperviousness", "imperv": "imperviousness", "gage": "rain_gage",
    "invert": "elevation", "elev": "elevation", "ymax": "depth_max", "maxdepth": "depth_max", "y0": "depth_init",
    "inoffset": "offset_upstream", "outoffset": "offset_downstream",
    "nimperv": "SUBAREAS.n_imperv", "nperv": "SUBAREAS.n_perv",
    "entry": "LOSSES.entrance", "exitloss": "LOSSES.exit",
}


def resolve(P, otype, oid, key):
    S = _srv(P)
    k = key.lower()
    if k in ("x", "y"):
        return ("SYMBOLS" if otype == "raingage" else "COORDINATES"), k
    alias = ALIASES.get(k, key)
    if "." in alias:
        return tuple(alias.split(".", 1))
    for sec in S.PROP_SECTIONS[otype]:
        s = P._sec(sec)
        obj = s.get(oid) if hasattr(s, "get") else None
        if obj is None:
            continue
        attrs = obj.attributes if hasattr(obj, "attributes") else vars(obj).keys()
        if alias in attrs:
            return sec, alias
        for a in attrs:  # SWMM 표시 이름으로도 허용
            lab = S.LABELS.get(sec, {}).get(a, "")
            if re.sub(r"[^a-z0-9]", "", lab.lower()) == re.sub(r"[^a-z0-9]", "", k):
                return sec, a
    raise KeyError(f"{oid}: unknown field {key!r}")


def compact_object(P, oid):
    otype = find_type(P, oid)
    if not otype:
        return f"{oid}: not found"
    d = P.obj_props(otype, oid)
    seen, parts = set(), []
    for p in d["props"]:
        # 빈 값·0·NO는 생략해 토큰을 줄인다 (기본값이라 판단에 영향이 적음)
        if "attr" not in p or p["value"] in ("", None, "0", "NO"):
            continue
        name = p["attr"] if p["attr"] not in seen else f'{p["section"]}.{p["attr"]}'
        seen.add(p["attr"])
        parts.append(f"{name}={p['value']}")
    line = f"{otype} {oid}: " + "; ".join(parts) + " (0/NO omitted)"
    kind = "sub" if otype == "subcatchment" else "node" if otype in _srv(P).NODE_SECS else "link"
    r = (P.stats or {}).get(kind, {}).get(oid)
    if r:
        line += "\nresults: " + "; ".join(f"{k}={g(v)}" for k, v in r.items())
    return line


# ============================================================ 변화량
KPI_ORDER = [("flood_vol", "flood"), ("flooded_nodes", "flooded_nodes"), ("surcharged_links", "surcharged"),
             ("outfall_peak", "outfall_peak"), ("outflow_vol", "outflow")]
OBJ_KEYS = {"node": ["dmax", "hgl", "fvol", "fhrs"], "link": ["qmax", "vmax", "qfull", "yfull"], "sub": ["qpk", "ro", "C"]}


def _arrow(a, b):
    if a is None and b is None:
        return None
    if a is None or b is None:
        return f"{g(a)}→{g(b)}"
    if abs((b or 0) - (a or 0)) <= 1e-9 + 1e-4 * max(abs(a or 0), abs(b or 0)):
        return g(b)
    return f"{g(a)}→{g(b)}"


def delta(P, prev, new, touched=(), elapsed=None):
    sim = P.sim
    if sim.get("state") != "ok" or new is None:
        msg = [f"run FAILED: {sim.get('message')}"] + [f"  {e}" for e in (sim.get("errors") or [])[:8]]
        return "\n".join(msg)
    u = units(P)
    kp, kn = (prev or {}).get("kpi", {}), new["kpi"]
    head = f"run ok" + (f" {elapsed:.2f}s" if elapsed is not None else "")
    parts = []
    for key, lab in KPI_ORDER:
        a = _arrow(kp.get(key) if prev else None, kn.get(key)) if prev else g(kn.get(key))
        if a is not None:
            parts.append(f"{lab} {a}")
    parts.append(f"cont.err runoff {g(kn.get('err_runoff'))}% routing {g(kn.get('err_routing'))}%")
    out = [head + " | " + " | ".join(parts) + f"   [vol {u['vol']}, flow {u['flow']}]"]

    def obj_line(oid):
        otype = find_type(P, oid)
        if otype is None:
            return f"{oid}: deleted"
        kind = "sub" if otype == "subcatchment" else "node" if otype in _srv(P).NODE_SECS else "link" if otype in _srv(P).LINK_SECS else None
        if kind is None:
            return None
        a = (prev or {}).get(kind, {}).get(oid, {})
        b = new.get(kind, {}).get(oid, {})
        items = [f"{k} {_arrow(a.get(k) if prev else None, b.get(k))}" for k in OBJ_KEYS[kind] if k in b]
        return f"{oid}  " + " | ".join(items)

    uniq = list(dict.fromkeys(touched))
    if len(uniq) > 8 and prev:
        # 많이 고쳤으면 변화가 큰 8개만 (링크 qfull, 절점 fvol, 유역 qpk 기준)
        def mag(oid):
            otype = find_type(P, oid) or ""
            kind, key = ("node", "fvol") if otype in _srv(P).NODE_SECS else ("link", "qfull") if otype in _srv(P).LINK_SECS else ("sub", "qpk")
            a = prev.get(kind, {}).get(oid, {}).get(key) or 0
            b = new.get(kind, {}).get(oid, {}).get(key) or 0
            return abs(b - a)
        shown = sorted(uniq, key=mag, reverse=True)[:8]
        head2 = f"changed objects (top 8 of {len(uniq)} by change):"
    else:
        shown, head2 = uniq[:15], "changed objects:"
    lines = [l for l in (obj_line(t) for t in shown) if l]
    if lines:
        out.append(head2)
        out += ["  " + l for l in lines]
    # 손대지 않은 곳에서 월류가 크게 바뀐 절점 (부작용 확인용)
    if prev:
        movers = []
        for nid, b in new["node"].items():
            if nid in touched:
                continue
            a = prev["node"].get(nid, {})
            dv = (b.get("fvol") or 0) - (a.get("fvol") or 0)
            if abs(dv) > 1e-6:
                movers.append((abs(dv), nid, a.get("fvol"), b.get("fvol")))
        movers.sort(reverse=True)
        if movers:
            out.append("largest flood changes elsewhere: " + ", ".join(f"{n} {g(a)}→{g(b)}" for _, n, a, b in movers[:4]))
    return "\n".join(out)


def _wait_idle(P, timeout=120):
    t0 = time.time()
    while P.sim.get("state") == "running" and time.time() - t0 < timeout:
        time.sleep(0.1)


def run_and_delta(P, touched=()):
    _wait_idle(P)
    prev = P.stats
    t0 = time.time()
    P.run()
    return delta(P, prev, P.stats, touched, time.time() - t0)


# ============================================================ GET
def handle_get(P, ep, q):
    if P.model is None:
        return "model not loaded: " + str(P.load_error)
    try:
        if ep == "query":
            what = q.get("what", "kpi")
            if what == "kpi":
                if not P.stats:
                    return f"no results ({P.sim.get('state')}): call run"
                u = units(P)
                k = P.stats["kpi"]
                return (f"{P.model['file']} | nodes {len(P.model['nodes'])} links {len(P.model['links'])} subs {len(P.model['subs'])} | "
                        + " | ".join(f"{lab} {g(k.get(key))}" for key, lab in KPI_ORDER)
                        + f" | cont.err runoff {g(k.get('err_runoff'))}% routing {g(k.get('err_routing'))}%"
                        + f"   [vol {u['vol']}, flow {u['flow']}, len {u['len']}]"
                        + ("" if P.sim.get("state") == "ok" else f"\n(results state: {P.sim.get('state')})"))
            if what in ("object", "obj"):
                return "\n".join(compact_object(P, i.strip()) for i in q.get("id", "").split(",") if i.strip())
            if what == "neighbors":
                return neighbors(P, q.get("id", ""))
            if what == "fields":
                return FIELD_HELP
            if what not in DEFAULT_FIELDS:
                return "what must be one of: kpi nodes links subs object neighbors fields"
            rs = rows(P, what)
            total = len(rs)
            rs = apply_sort(apply_where(rs, q.get("where", "")), q.get("sort", ""))
            n = len(rs)
            top = int(q.get("top", 20) or 20)
            fields = [f.strip() for f in q.get("fields", "").split(",") if f.strip()] or DEFAULT_FIELDS[what]
            u = units(P)
            note = f"# {min(top, n)} of {n} matched ({total} total) | len {u['len']} flow {u['flow']} vol {u['vol']}"
            if not P.stats:
                note += " | no results yet"
            return note + "\n" + table(rs[:top], fields)
        if ep == "selection":
            return selection(P)
        if ep == "section":
            return section_get(P, q.get("name", "").upper(), q.get("grep", ""), int(q.get("max", 200) or 200))
        if ep == "profile":
            return profile(P, q["from"], q["to"])
        return "unknown agent endpoint"
    except Exception as e:
        return f"error: {type(e).__name__}: {e}"


def neighbors(P, oid):
    otype = find_type(P, oid)
    M = P.model
    if otype is None:
        return f"{oid}: not found"
    if otype in _srv(P).NODE_SECS:
        up = [f"{l['id']}({l['from']})" for l in M["links"] if l["to"] == oid]
        dn = [f"{l['id']}({l['to']})" for l in M["links"] if l["from"] == oid]
        subs = [s["id"] for s in M["subs"] if s["outlet"] == oid]
        return f"{otype} {oid} | upstream: {', '.join(up) or '-'} | downstream: {', '.join(dn) or '-'} | subcatchments: {', '.join(subs) or '-'}"
    if otype in _srv(P).LINK_SECS:
        l = next(x for x in M["links"] if x["id"] == oid)
        return f"{otype} {oid} | {l['from']} → {l['to']}"
    if otype == "subcatchment":
        s = next(x for x in M["subs"] if x["id"] == oid)
        return f"subcatchment {oid} | outlet {s['outlet']} | gage {s['gage']}"
    return f"{otype} {oid}"


def selection(P):
    s = P.selection or {}
    if not s.get("id"):
        return "nothing selected in GUI"
    line = f"selected: {s.get('type')} {s.get('id')}"
    t = s.get("tIdx")
    if t is not None:
        line += f" | map time idx {t} ({s.get('date') or ''})"
    out = [line, compact_object(P, s["id"])]
    # 지도 시점의 값
    kind = "subcatchment" if s.get("type") == "subcatchment" else "node" if s.get("type") in _srv(P).NODE_SECS else "link" if s.get("type") in _srv(P).LINK_SECS else None
    if kind and t is not None and P.sim.get("state") == "ok":
        vals = []
        for var in {"node": ["depth", "head", "flooding"], "link": ["flow", "velocity", "capacity"], "subcatchment": ["rainfall", "runoff"]}[kind]:
            r = P.result_series(kind, s["id"], var)
            if r and t < len(r["y"]):
                vals.append(f"{var}={g(r['y'][t])}")
        if vals:
            out.append("at map time: " + "; ".join(vals))
    return "\n".join(out)


def section_get(P, name, grep, maxlines):
    text, exists = P.section_text(name)
    if not exists:
        return f"[{name}] not in project"
    lines = text.rstrip().splitlines()
    if grep:
        lines = [lines[0]] + [l for l in lines[1:] if grep.lower() in l.lower()]
    extra = len(lines) - maxlines
    lines = lines[:maxlines]
    return "\n".join(lines) + (f"\n... ({extra} more lines; use grep)" if extra > 0 else "")


def profile(P, a, b):
    pr = P.profile(a, b)
    heads = pr["heads"]
    rs = []
    for i, n in enumerate(pr["nodes"]):
        h = heads.get(n["id"])
        hmax = max(v for v in h if v is not None) if h else None
        crown = None
        for l in pr["links"]:  # 이 절점에 붙은 관로 관정 중 가장 낮은 것
            if abs(l["x0"] - n["station"]) < 1e-6: crown = min(crown, l["z0"] + l["h"]) if crown is not None else l["z0"] + l["h"]
            if abs(l["x1"] - n["station"]) < 1e-6: crown = min(crown, l["z1"] + l["h"]) if crown is not None else l["z1"] + l["h"]
        flag = ""
        if hmax is not None:
            if hmax >= n["ground"] - 1e-3 and n["ground"] > n["invert"]:
                flag = "FLOOD"
            elif crown is not None and hmax > crown + 1e-3:
                flag = "SURCH"
        rs.append({"node": n["id"], "sta": n["station"], "invert": n["invert"], "ground": n["ground"], "maxHGL": hmax, "flag": flag})
    links = " ".join(f"{l['id']}" for l in pr["links"])
    return f"# path {a}→{b}: {len(pr['links'])} links ({links})\n" + table(rs, ["node", "sta", "invert", "ground", "maxHGL", "flag"])


# ============================================================ POST
def handle_post(P, ep, d):
    if P.model is None:
        return "model not loaded: " + str(P.load_error)
    try:
        if ep == "run":
            return run_and_delta(P)
        if ep == "edit":
            return edit(P, d.get("changes") or [], d.get("run", True))
        if ep == "section":
            auto = P.autorun
            P.autorun = False
            try:
                P.set_section_text(d["name"].upper(), d["text"])
            finally:
                P.autorun = auto
            return f"[{d['name'].upper()}] saved\n" + (run_and_delta(P) if d.get("run", True) else "(not run)")
        return "unknown agent endpoint"
    except Exception as e:
        return f"error: {type(e).__name__}: {e}"


def edit(P, changes, run=True):
    """changes 예:
    {"set": "C2", "d": 0.8, "n": 0.012}
    {"set_where": "links", "where": "type=conduit and d<0.6", "d": 0.6}
    {"add": "junction", "x": 600, "y": 400, "invert": 8.2, "ymax": 2}
    {"add": "conduit", "from": "J7", "to": "J6", "d": 0.6}
    {"delete": "C7"}
    """
    if not changes:
        return "no changes"
    S = _srv(P)
    touched, log = [], []
    with P.lock:
        try:
            for i, ch in enumerate(changes):
                ch = dict(ch)
                if "set" in ch:
                    ids = [ch.pop("set")]
                elif "set_where" in ch:
                    kind = ch.pop("set_where")
                    where = ch.pop("where", "")
                    ids = [r["id"] for r in apply_where(rows(P, kind), where)]
                    if not ids:
                        log.append(f"#{i} set_where matched 0")
                        continue
                elif "add" in ch:
                    otype = ch.pop("add")
                    base = {"type": otype}
                    for k in ("id", "x", "y", "from", "to", "points", "vertices", "outlet"):
                        if k in ch:
                            base[k] = ch.pop(k)
                    oid = P.add(base, commit=False)
                    P.model = P._build_model()  # 새 객체를 이후 변경에서 찾을 수 있게
                    ids = [oid]
                    log.append(f"#{i} added {otype} {oid}")
                elif "delete" in ch:
                    oid = ch.pop("delete")
                    otype = find_type(P, oid)
                    if not otype:
                        raise KeyError(f"{oid} not found")
                    P.delete(otype, oid, commit=False)
                    P.model = P._build_model()
                    touched.append(oid)
                    log.append(f"#{i} deleted {otype} {oid}")
                    continue
                else:
                    raise ValueError(f"change #{i}: need set / set_where / add / delete")
                for oid in ids:
                    otype = find_type(P, oid)
                    if not otype:
                        raise KeyError(f"{oid} not found")
                    for key, val in ch.items():
                        sec, attr = resolve(P, otype, oid, key)
                        P.set_prop(sec, oid, attr, val, create=(sec == "LOSSES"), commit=False)
                    touched.append(oid)
                P.model = P._build_model()  # 다음 변경의 where 조건이 최신 값을 보도록
                if ch and ("set" in changes[i] or "set_where" in changes[i]):
                    log.append(f"#{i} set {', '.join(f'{k}={v}' for k, v in ch.items())} on {len(ids)} object(s)")
                elif ch:
                    log.append(f"   with {', '.join(f'{k}={v}' for k, v in ch.items())}")
        except Exception as e:
            P.reload(force=True)  # 메모리 변경 폐기 (파일은 그대로)
            return f"error, nothing saved: {type(e).__name__}: {e}"
        # 한 번만 저장
        P.inp.write_file(P.path)
        P.reload(force=True)
        P.mark_invalid()
    head = "\n".join(log)
    if not run:
        return head + "\n(saved, not run)"
    return head + "\n" + run_and_delta(P, touched)
