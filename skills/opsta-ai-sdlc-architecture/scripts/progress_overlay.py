# Copyright 2026 Opsta (Thailand) Co., Ltd. SPDX-License-Identifier: Apache-2.0
"""Blueprint status overlay for the progress module. Python 3.8+, stdlib only; called by progress_report.py --overlay.

For every blueprint with a draw.io reading copy (drafts/blueprint-<loop>.drawio.svg, else .drawio, or the path a
journey names with `drawio:` in progress.yaml) it writes <out>/overlay-<loop>.drawio.svg: a copy of that one page
where every box whose label carries a tracked step id ([J1.S3]) is recoloured by the stage progress_check.py
COMPUTED, plus a legend (stage names, TRL ranges, generated date, "generated, do not edit").

Approach (simplest robust one, no draw.io needed): both layers of the .drawio.svg are edited as text.
  * model: the embedded <mxfile> is parsed with ElementTree (a compressed page is inflated, capped), the source's
    own legend is removed (the checker's legend rules: opstaRole=legend cells, a frame titled Legend and what is
    in it), the step boxes get fillColor/strokeColor, the stage legend cells are added, and it is written back
    uncompressed, first page only;
  * picture: draw.io exports tag every cell <g data-cell-id="...">; the fill and stroke of that cell's shape
    elements are rewritten in place, the groups of the source's legend cells are removed, and the stage legend is
    appended as plain SVG. Everything else is byte for byte the source's own SVG wrapper.
When the picture has no data-cell-id (an old export) or the source is a .drawio, it writes overlay-<loop>.drawio
(the model only) and says so; --render then exports SVG and PNG with the draw.io CLI. The sources are only read.
"""
import base64
import html
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
import zlib
from urllib.parse import unquote

sys.dont_write_bytecode = True   # importing a sibling script must not leave __pycache__ in a clone
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import architecture_check as ac  # noqa: E402

# fill, stroke, dashed (meaning-coded: grey = nothing proven, amber = built, greens = proven by runs)
COLOUR = {
    "not-started": ("#F2F2F2", "#9E9E9E", "1"),
    "built": ("#FFF2C2", "#C9A227", "0"),
    "works": ("#D3EDC9", "#4E9A3A", "0"),
    "in-use": ("#8FCB7A", "#2E6B1F", "0"),
}
STAGES = ("not-started", "built", "works", "in-use")
TRL = {"not-started": "1-3", "built": "4-5", "works": "6-7", "in-use": "8-9"}
INFLATED_MAX = ac.DIAGRAM_MAX          # a compressed page may not inflate past the picture cap
SHAPE_TAG = re.compile(r"<(rect|ellipse|path|polygon|polyline|circle)\b[^>]*>")
SPAN_END = ("data-cell-id=", "<switch", "<foreignObject", "<text")
SVG_OPEN = re.compile(r"<svg\b[^>]*>")
DTD = re.compile(r"<!\s*(?:DOCTYPE|ENTITY)", re.I)   # draw.io content never declares a DTD or entities
LEGEND_W, LEGEND_H, PAD = 940, 112, 10
RENDER_TIMEOUT = 180


class Skip(Exception):
    """A reading copy the overlay cannot use; the message says why."""


def loop_name(path):
    name = os.path.basename(path)
    for ext in (".drawio.svg", ".drawio"):
        if name.endswith(ext):
            name = name[:-len(ext)]
            break
    if name.startswith("blueprint-"):
        name = name[len("blueprint-"):]
    return re.sub(r"[^A-Za-z0-9._-]", "-", name) or "blueprint"


def sources(rows, base):
    """({source rel path: [rows]}, notes): which reading copy each tracked step is drawn in."""
    out, notes = {}, []
    for r in rows:
        src = r.get("drawio")
        if not src:
            m = re.match(r"^flows/blueprint-([a-z0-9][a-z0-9-]*)\.md$", r.get("blueprint") or "")
            if not m:
                continue
            for ext in (".drawio.svg", ".drawio"):
                cand = "drafts/blueprint-%s%s" % (m.group(1), ext)
                if os.path.lexists(os.path.join(base, cand)):
                    src = cand
                    break
            if not src:
                note = "%s has no reading copy drafts/blueprint-%s.drawio.svg; no overlay for it" % (
                    r["blueprint"], m.group(1))
                if note not in notes:
                    notes.append(note)
                continue
        out.setdefault(src, []).append(r)
    return out, notes


# --- model (the embedded <mxfile>) -----------------------------------------------------------------------------

def inflate(text):
    """A compressed draw.io page (base64 of raw deflate of the URL-encoded XML) as XML text, capped."""
    try:
        raw = base64.b64decode("".join(text.split()), validate=True)
    except ValueError:
        raise Skip("its page is compressed and not valid base64")
    d = zlib.decompressobj(-15)
    try:
        data = d.decompress(raw, INFLATED_MAX)
    except zlib.error as e:
        raise Skip("its compressed page does not inflate (%s)" % e)
    if d.unconsumed_tail:
        raise Skip("its compressed page inflates past %d MiB" % (INFLATED_MAX >> 20))
    text = unquote(data.decode("utf-8", "replace"))
    if DTD.search(text):
        raise Skip("its compressed page declares a DOCTYPE or entities")
    return text


def first_page(mxfile_text):
    """(mxfile element holding only the first page, uncompressed, notes)."""
    if DTD.search(mxfile_text):
        raise Skip("its draw.io content declares a DOCTYPE or entities")
    try:
        mx = ET.fromstring(mxfile_text)
    except ET.ParseError as e:
        raise Skip("its draw.io content is not XML (%s)" % e)
    if mx.tag != "mxfile":
        raise Skip("its draw.io content is not an <mxfile>")
    pages = mx.findall("diagram")
    if not pages:
        raise Skip("it has no page")
    notes = ["it has %d pages; the overlay uses the first" % len(pages)] if len(pages) > 1 else []
    for p in pages[1:]:
        mx.remove(p)
    page = pages[0]
    if page.find("mxGraphModel") is None:
        if not (page.text or "").strip():
            raise Skip("its page has no mxGraphModel")
        try:
            model = ET.fromstring(inflate(page.text))
        except ET.ParseError as e:
            raise Skip("its compressed page is not XML (%s)" % e)
        if model.tag != "mxGraphModel":
            raise Skip("its compressed page is not an mxGraphModel")
        page.text = None
        page.append(model)
    page.text = None
    return mx, notes


def set_style(style, **kv):
    parts = [p for p in (style or "").split(";") if p]
    keys = {p.split("=", 1)[0]: i for i, p in enumerate(parts) if "=" in p}
    for k, v in kv.items():
        if k in keys:
            parts[keys[k]] = "%s=%s" % (k, v)
        else:
            parts.append("%s=%s" % (k, v))
    return ";".join(parts) + ";"


def step_cells(model):
    """[(holder id, mxCell, step id, geometry)] for every vertex whose label carries exactly one step id, and the
    notes for labels carrying more than one."""
    root = model.find("root")
    if root is None:
        raise Skip("its page has no <root>")
    edges = {c.get("id") for c in root.iter("mxCell") if c.get("edge") == "1"}
    out, notes = [], []
    for holder in root:
        if holder.tag == "mxCell":
            cell, value = holder, holder.get("value")
        elif holder.tag in ("object", "UserObject"):
            cell, value = holder.find("mxCell"), holder.get("label")
        else:
            continue
        if cell is None or cell.get("vertex") != "1" or cell.get("parent") in edges:
            continue
        ids = sorted(set(ac.ANY_STEP_ID.findall(" ".join(ac.label_lines(value)))))
        if len(ids) > 1:
            notes.append("box %s carries %s; one id per box, left unchanged" % (holder.get("id"), ", ".join(ids)))
        elif ids:
            out.append((holder.get("id"), cell, ids[0], ac._geometry(cell)))
    return out, notes


def source_legend(root):
    """Holders of the reading copy's own legend, by the checker's legend rules (architecture_check.drawio_labels):
    cells marked opstaRole=legend, a legend frame (the kit's opstaRole=legend zone, or a cell whose first line
    is Legend or its Thai title) with every cell parented to it (at any depth) or drawn inside it, and edges or
    edge labels that belong to those. A cell carrying a step id is never part of a legend. [holder elements]."""
    holders, cells = [], {}
    for holder in root:
        if holder.tag == "mxCell":
            cell, value = holder, holder.get("value")
        elif holder.tag in ("object", "UserObject"):
            cell, value = holder.find("mxCell"), holder.get("label")
        else:
            continue
        if cell is None or not holder.get("id"):
            continue
        holders.append((holder, cell, value))
        cells[holder.get("id")] = cell
    frames, drop = {}, set()
    for holder, cell, value in holders:
        if cell.get("vertex") != "1" or len(frames) >= ac.LEGEND_FRAMES_MAX:
            continue
        style = cell.get("style") or ""
        first = ac._first_line(value)
        if (ac._style_role(style) == "legend" and "kind=zone" in style) or first.rstrip(":").lower() in ac.LEGEND_TITLES:
            frames[holder.get("id")] = (cell.get("parent"), ac._geometry(cell))
    for holder, cell, value in holders:
        hid = holder.get("id")
        if ac._style_role(cell.get("style")) == "legend" or hid in frames:
            drop.add(hid)
        elif cell.get("vertex") == "1" and any(cell.get("parent") == par and ac._inside(ac._geometry(cell), g)
                                               for par, g in frames.values()):
            drop.add(hid)
    children = {}
    for holder, cell, value in holders:
        children.setdefault(cell.get("parent"), []).append(holder.get("id"))

    def spread(ids):   # everything parented to a dropped cell, at any depth (linear: each id enters once)
        todo = list(ids)
        while todo:
            for k in children.get(todo.pop(), ()):
                if k not in drop:
                    drop.add(k)
                    todo.append(k)
    spread(list(drop))
    edges = [holder.get("id") for holder, cell, value in holders if cell.get("edge") == "1"
             and holder.get("id") not in drop and cell.get("source") in drop and cell.get("target") in drop]
    drop.update(edges)
    spread(edges)   # an edge's label is its child
    keep = {holder.get("id") for holder, cell, value in holders
            if ac.ANY_STEP_ID.search(" ".join(ac.label_lines(value)))}
    return [h for h, c, v in holders if h.get("id") in drop - keep]


CELL_ID_ATTR = re.compile(r'<g\s[^>]*?data-cell-id="([^"]*)"')
G_TAG = re.compile(r"<(/?)g(?=[\s>/])[^>]*?(/?)>")


def drop_svg_cells(svg, cell_ids):
    """svg without the <g data-cell-id> groups of cell_ids (each group with everything nested in it); (svg, count).
    One pass over the cell groups; a group nested in one already dropped goes with it."""
    want = {html.escape(c, quote=True) for c in cell_ids}
    if not want:
        return svg, 0
    out, pos, n = [], 0, 0
    for m in CELL_ID_ATTR.finditer(svg):
        if m.start() < pos or m.group(1) not in want:
            continue
        depth, end = 0, None
        for t in G_TAG.finditer(svg, m.start()):
            if t.group(1):
                depth -= 1
            elif not t.group(2):
                depth += 1
            if depth == 0:
                end = t.end()
                break
        if end is None:
            continue
        out.append(svg[pos:m.start()])
        pos, n = end, n + 1
    out.append(svg[pos:])
    return "".join(out), n


def legend_cells(root, x, y, today, src):
    def cell(cid, value, style, cx, cy, w, h):
        c = ET.SubElement(root, "mxCell", id=cid, value=value, style=style, vertex="1", parent="1")
        ET.SubElement(c, "mxGeometry", x="%g" % cx, y="%g" % cy, width="%g" % w, height="%g" % h,
                      **{"as": "geometry"})
    text = ("text;html=1;whiteSpace=wrap;strokeColor=none;fillColor=none;align=left;verticalAlign=middle;"
            "fontFamily=Helvetica;fontSize=12;fontColor=#333333;opstaRole=legend;")
    cell("progress-legend", "", "rounded=0;whiteSpace=wrap;html=1;fillColor=#FFFFFF;strokeColor=#BDBDBD;"
         "opstaRole=legend;kind=zone;", x, y, LEGEND_W, LEGEND_H)
    cell("progress-legend-title", "Stage, computed from evidence by progress_check.py (TRL, ISO 16290)",
         text + "fontStyle=1;", x + 10, y + 6, LEGEND_W - 20, 22)
    for n, k in enumerate(STAGES):
        fill, stroke, dashed = COLOUR[k]
        cx = x + 10 + n * 230
        cell("progress-legend-sw-" + k, "", "rounded=1;whiteSpace=wrap;html=1;fillColor=%s;strokeColor=%s;dashed=%s;"
             "opstaRole=legend;" % (fill, stroke, dashed), cx, y + 34, 26, 20)
        cell("progress-legend-lb-" + k, "%s (TRL %s)" % (k, TRL[k]), text, cx + 32, y + 32, 190, 24)
    cell("progress-legend-note", "<br>".join(html.escape(x) for x in note_lines(today, src)),
         text + "fontColor=#555555;verticalAlign=top;", x + 10, y + 62, LEGEND_W - 20, 44)


def note_lines(today, src):
    return ["Generated %s by progress_report.py from progress/progress.yaml over %s." % (today, src),
            "Generated file, do not edit. Boxes without a step id are unchanged."]


# --- picture (the SVG image layer) ------------------------------------------------------------------------------

def _set_attr(tag, name, value):
    pat = re.compile(r'(\s%s=")([^"]*)(")' % name)
    m = pat.search(tag)
    if not m or m.group(2).strip().lower() in ("none", "transparent"):
        return tag
    return tag[:m.start(2)] + value + tag[m.end(2):]


def _set_css(tag, name, value):
    m = re.search(r'\sstyle="([^"]*)"', tag)
    if not m:
        return tag
    css = re.sub(r"(?<![-\w])(%s\s*:\s*)([^;]*)" % name,
                 lambda x: x.group(0) if x.group(2).strip().lower() in ("none", "transparent")
                 else x.group(1) + value, m.group(1))
    return tag[:m.start(1)] + css + tag[m.end(1):]


def recolour_svg(svg, cell_id, fill, stroke, dashed="0"):
    """svg with the shapes of <g data-cell-id="cell_id"> recoloured (dashed: a dashed outline); (svg, shapes
    changed)."""
    key = 'data-cell-id="%s"' % html.escape(cell_id, quote=True)
    start = svg.find(key)
    if start < 0:
        return svg, 0
    start += len(key)
    end = len(svg)
    for marker in SPAN_END:
        p = svg.find(marker, start)
        if 0 <= p < end:
            end = p
    span, n = svg[start:end], 0

    def fix(m):
        nonlocal n
        tag = m.group(0)
        new = _set_css(_set_css(_set_attr(_set_attr(tag, "fill", fill), "stroke", stroke), "fill", fill),
                       "stroke", stroke)
        if dashed == "1" and new != tag and "stroke-dasharray" not in new:
            new = re.sub(r"\s*/?>$", lambda e: ' stroke-dasharray="3 3"' + e.group(0), new, count=1)
        n += new != tag
        return new
    span = SHAPE_TAG.sub(fix, span)
    return svg[:start] + span + svg[end:], n


def _shape_xy(svg, cell_id):
    """(x, y) of the first rect of a cell in the picture, or None."""
    key = 'data-cell-id="%s"' % html.escape(cell_id, quote=True)
    p = svg.find(key)
    if p < 0:
        return None
    q = svg.find("data-cell-id=", p + len(key))
    m = re.search(r'<rect\b[^>]*?\sx="(-?[\d.]+)"[^>]*?\sy="(-?[\d.]+)"', svg[p:q if q > 0 else len(svg)])
    return (float(m.group(1)), float(m.group(2))) if m else None


def legend_svg(x, y, today, src):
    t = ('<text x="%g" y="%g" font-family="Helvetica, Arial, sans-serif" font-size="12" fill="%s"%s>%s</text>')
    out = ['<g data-progress-legend="1">',
           '<rect x="%g" y="%g" width="%d" height="%d" fill="#FFFFFF" stroke="#BDBDBD"/>' % (x, y, LEGEND_W, LEGEND_H),
           t % (x + 10, y + 22, "#333333", ' font-weight="bold"',
                "Stage, computed from evidence by progress_check.py (TRL, ISO 16290)")]
    for n, k in enumerate(STAGES):
        fill, stroke, dashed = COLOUR[k]
        cx = x + 10 + n * 230
        out.append('<rect x="%g" y="%g" width="26" height="20" rx="3" fill="%s" stroke="%s"%s/>' % (
            cx, y + 34, fill, stroke, ' stroke-dasharray="3 3"' if dashed == "1" else ""))
        out.append(t % (cx + 32, y + 49, "#333333", "", html.escape("%s (TRL %s)" % (k, TRL[k]))))
    for n, line in enumerate(note_lines(today, src)):
        out.append(t % (x + 10, y + 80 + 18 * n, "#555555", "", html.escape(line)))
    out.append("</g>")
    return "".join(out)


def _num(v):
    m = re.match(r"^\s*(-?[\d.]+)", v or "")
    return float(m.group(1)) if m else None


# --- one overlay ---------------------------------------------------------------------------------------------

def build(src_path, src_rel, rows, today):
    """(file name suffix ".drawio.svg" or ".drawio", text, notes) of the overlay of one reading copy."""
    try:
        data = ac.read_file(src_path)
    except ac.FileRefused as e:
        raise Skip(str(e))
    except OSError as e:
        raise Skip("cannot be read (%s)" % (e.strerror or e))
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        raise Skip("is not UTF-8")
    if "<!ENTITY" in text:
        raise Skip("declares XML entities")
    try:
        top = ET.fromstring(data)
    except ET.ParseError as e:
        raise Skip("is not well-formed XML (%s)" % e)
    is_svg = src_rel.endswith(".svg")
    if is_svg:
        content = top.get("content")
        if not content:
            raise Skip("has no embedded draw.io content (no content attribute on <svg>)")
    else:
        content = text
    mx, notes = first_page(content)
    page = mx.find("diagram")
    model = page.find("mxGraphModel")
    root = model.find("root")
    legend = source_legend(root)
    for h in legend:
        root.remove(h)
    if legend:
        notes.append("%s has its own legend (%d cells); the overlay drops it and shows only the stage legend" % (
            src_rel, len(legend)))
    cells, n2 = step_cells(model)
    notes += n2
    stage = {r["id"]: r["stage"] for r in rows}
    hit, recoloured = set(), []
    for hid, cell, sid, geo in cells:
        if sid not in stage:
            continue
        fill, stroke, dashed = COLOUR[stage[sid]]
        cell.set("style", set_style(cell.get("style"), fillColor=fill, strokeColor=stroke, dashed=dashed))
        hit.add(sid)
        recoloured.append((hid, sid, geo, stage[sid]))
    for r in rows:
        if r["id"] not in hit:
            notes.append("%s (%s) has no box labelled [%s] in %s; not shown" % (
                r["id"], r.get("blueprint"), r["id"], src_rel))

    picture = is_svg and "data-cell-id=" in text
    if is_svg and not picture:
        notes.append("%s has no data-cell-id in its picture (exported by an old draw.io), so only the draw.io model "
                     "is recoloured: wrote a .drawio; --render exports SVG and PNG from it" % src_rel)
    geos = [ac._geometry(c) for c in root if c.tag == "mxCell" and c.get("parent") == "1" and c.get("vertex") == "1"]
    geos = [g for g in geos if g]
    if not picture:
        x = min([g[0] for g in geos] or [0])
        y = max([g[1] + g[3] for g in geos] or [0]) + 20
        legend_cells(root, x, y, today, src_rel)
        return ".drawio", ET.tostring(mx, encoding="unicode") + "\n", notes

    svg, _ = drop_svg_cells(text, [h.get("id") for h in legend])
    for hid, sid, geo, st in recoloured:
        svg, n = recolour_svg(svg, hid, *COLOUR[st])
        if not n:
            notes.append("box of [%s] has no shape in the picture of %s; only its draw.io model is recoloured" % (
                sid, src_rel))
    m = SVG_OPEN.search(svg)
    if not m:
        raise Skip("has no <svg> start tag")
    head = m.group(0)
    vb = re.search(r'\sviewBox="([^"]*)"', head)
    parts = [float(v) for v in vb.group(1).replace(",", " ").split()] if vb else []
    if len(parts) == 4:
        vx, vy, vw, vh = parts
    else:
        vx, vy, vw, vh = 0.0, 0.0, _num(top.get("width")) or 800.0, _num(top.get("height")) or 600.0
    lx, ly = vx + PAD, vy + vh + PAD
    nw, nh = max(vw, LEGEND_W + 2 * PAD), vh + LEGEND_H + 2 * PAD
    # model coordinates of the legend: the picture's offset from the model, read off one box
    dx = dy = None
    for hid, sid, geo, st in recoloured:
        xy = _shape_xy(svg, hid)
        if xy and geo:
            dx, dy = xy[0] - geo[0], xy[1] - geo[1]
            break
    if dx is None:
        mx_x = min([g[0] for g in geos] or [0])
        mx_y = max([g[1] + g[3] for g in geos] or [0])
        dx, dy = lx - mx_x, ly - mx_y - 20
    legend_cells(root, lx - dx, ly - dy, today, src_rel)
    new_head = head
    for name, val in (("width", "%gpx" % nw), ("height", "%gpx" % nh), ("viewBox", "%g %g %g %g" % (vx, vy, nw, nh))):
        if re.search(r'\s%s="[^"]*"' % name, new_head):
            new_head = re.sub(r'(\s%s=")[^"]*(")' % name, lambda x: x.group(1) + val + x.group(2), new_head, count=1)
    model_text = ET.tostring(mx, encoding="unicode")
    attr = html.escape(model_text, quote=True).replace("\n", "&#10;").replace("\t", "&#9;").replace("\r", "&#13;")
    new_head = re.sub(r'(\scontent=")[^"]*(")', lambda x: x.group(1) + attr + x.group(2), new_head, count=1)
    svg = svg[:m.start()] + new_head + svg[m.end():]
    close = svg.rfind("</svg>")
    if close < 0:
        raise Skip("has no </svg>")
    svg = svg[:close] + legend_svg(lx, ly, today, src_rel) + svg[close:]
    try:   # the result must read back the way the checker reads a .drawio.svg
        check = ET.fromstring(svg.encode("utf-8"))
        ET.fromstring(check.get("content"))
    except ET.ParseError as e:
        raise Skip("the overlay would not be well-formed XML (%s)" % e)
    return ".drawio.svg", svg, notes


def write_all(rows, base, out, today):
    """Write the overlays; (paths written, notes)."""
    groups, notes = sources(rows, base)
    written, names = [], {}
    for src_rel in sorted(groups):
        name = loop_name(src_rel)
        if name in names:
            notes.append("%s and %s both make overlay-%s; skipped %s" % (names[name], src_rel, name, src_rel))
            continue
        names[name] = src_rel
        if src_rel.split("/")[0] == ac.PROGRESS_DIR:
            notes.append("%s is inside %s/; a reading copy lives outside it" % (src_rel, ac.PROGRESS_DIR))
            continue
        try:
            suffix, text, n = build(os.path.join(base, src_rel), src_rel, groups[src_rel], today)
        except Skip as e:
            notes.append("%s %s; no overlay" % (src_rel, e))
            continue
        notes += n
        path = os.path.join(out, "overlay-%s%s" % (name, suffix))
        stale = os.path.join(out, "overlay-%s%s" % (name, ".drawio" if suffix == ".drawio.svg" else ".drawio.svg"))
        if os.path.isfile(stale) and not os.path.islink(stale):
            os.remove(stale)   # a source that changed form must not leave the other overlay behind
        import progress_check as pc   # imported here: progress_check never imports this module
        try:
            pc.write_text_safe(path, text)   # never through a symlink (path or its folder)
        except pc.UnsafeWrite as e:
            notes.append("overlay-%s: %s; not written" % (name, e))
            continue
        written.append(path)
    return written, notes


# --- render -----------------------------------------------------------------------------------------------------

def find_drawio():
    env = os.environ.get("DRAWIO_BIN")
    if env:
        return env if os.path.isfile(env) and os.access(env, os.X_OK) else None
    for c in ("drawio", "draw.io", "/snap/bin/drawio", "/Applications/draw.io.app/Contents/MacOS/draw.io"):
        p = shutil.which(c) or (c if os.path.isfile(c) and os.access(c, os.X_OK) else None)
        if p:
            return p
    return None


def _run(cmd):
    proc = subprocess.Popen(cmd, start_new_session=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    try:
        text, _ = proc.communicate(timeout=RENDER_TIMEOUT)
    except subprocess.TimeoutExpired:
        os.killpg(proc.pid, signal.SIGKILL)
        proc.communicate()
        return False, "timed out after %d s" % RENDER_TIMEOUT
    finally:
        try:   # Electron helpers can outlive the CLI
            os.killpg(proc.pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            pass
    text = text.decode("utf-8", "replace").strip()
    failed = any(m in text for m in ("Export failed", "Error reading file", "input file/directory not found"))
    return proc.returncode == 0 and not failed, text


def snap_name(drawio):
    """The snap's name when the draw.io CLI is a snap (/snap/bin/drawio), else None."""
    m = re.search(r"(?:^|/)snap/(?:bin/)?([a-z0-9][a-z0-9-]*)", drawio or "")
    return m.group(1) if m else None


def snap_workdir(drawio):
    """A fresh private folder the draw.io snap can read and write: $XDG_RUNTIME_DIR/snap.<name>/ (a snap sees
    neither the host's /tmp nor hidden folders, and nothing is ever written into $HOME). None without
    XDG_RUNTIME_DIR. The caller removes it in a finally block."""
    run = os.environ.get("XDG_RUNTIME_DIR")
    if not run or not os.path.isdir(run):
        return None
    home = os.path.join(run, "snap." + snap_name(drawio))
    os.makedirs(home, mode=0o700, exist_ok=True)
    return tempfile.mkdtemp(prefix="drawio-render-", dir=home)


def render(paths):
    """PNG next to each overlay (and, for a .drawio overlay, the .drawio.svg too) with the draw.io CLI.
    (paths written, messages); never raises for a missing CLI."""
    drawio = find_drawio()
    if not drawio:
        return [], ["render: no draw.io CLI (drawio, or DRAWIO_BIN); skipped PNG"]
    prefix = []
    if sys.platform.startswith("linux") and not os.environ.get("DISPLAY"):
        if not shutil.which("xvfb-run"):
            return [], ["render: no display and no xvfb-run; skipped PNG"]
        prefix = ["xvfb-run", "-a"]
    written, msgs = [], []
    for src in paths:
        stem = src[:-len(".drawio.svg")] if src.endswith(".drawio.svg") else src[:-len(".drawio")]
        jobs = [(stem + ".png", ["-f", "png", "--scale", "1.3"])]
        if src.endswith(".drawio"):
            jobs.append((stem + ".drawio.svg", ["-f", "svg", "--embed-diagram", "-u"]))
        tmpdir, s = None, src
        try:
            if snap_name(drawio) and (os.path.abspath(src).startswith("/tmp/")
                                      or os.path.abspath(os.path.dirname(src)).startswith("/tmp/")):
                tmpdir = snap_workdir(drawio)   # a snap cannot see the host's /tmp
                if tmpdir is None:
                    msgs.append("render: the draw.io snap cannot read /tmp and XDG_RUNTIME_DIR is not set; "
                                "skipped %s" % os.path.basename(src))
                    continue
                s = shutil.copy(src, tmpdir)
            for final, args in jobs:
                o = os.path.join(tmpdir, os.path.basename(final)) if tmpdir else final
                good, msg = _run(prefix + [drawio, "-x"] + args + ["-o", o, s])
                if good and os.path.isfile(o):
                    if tmpdir:
                        shutil.move(o, final)
                    written.append(final)
                else:
                    msgs.append("render: %s failed: %s" % (os.path.basename(final), ac.short(msg, 200)))
        finally:
            if tmpdir:
                shutil.rmtree(tmpdir, ignore_errors=True)
    return written, msgs
