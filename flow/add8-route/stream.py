# Stream the routed DEF to GDS with the tie-column masters (issue #565).
# Run by run.py as: klayout -b -r stream.py -rd job=<job.json>
# The job names def, tech_lef, cell_lef, map, masters {cell: gds}, out, report.
# Every LEF macro's geometry is replaced by its drawn GDS cell, after checking
# that each pin rectangle of the LEF lies on that cell's Metal1.
# With `well_regions` in the job, the report also counts the merged n-wells of the
# stream and the pieces of its bounding box left outside them (the substrate).
import json
import re

import pya

with open(job) as handle:  # noqa: F821 -- `job` comes from -rd
    spec = json.load(handle)


def lef_pin_rects(path):
    rects, macro, pin = {}, None, False
    for line in open(path):
        words = line.split()
        if not words:
            continue
        if words[0] == "MACRO":
            macro = words[1]
            rects[macro] = []
        elif words[0] in ("PIN", "OBS"):
            pin = words[0] == "PIN"
        elif words[0] == "LAYER" and pin and words[1] != "Metal1":
            raise SystemExit("LEF pin of %s on %s" % (macro, words[1]))
        elif words[0] == "RECT" and pin:
            rects[macro].append([round(float(v) * 1000) for v in words[1:5]])
    return rects


options = pya.LoadLayoutOptions()
config = options.lefdef_config
config.dbu = 0.001
config.map_file = spec["map"]
config.read_lef_with_def = False
config.lef_files = [spec["tech_lef"], spec["cell_lef"]]
layout = pya.Layout()
layout.read(spec["def"], options)

rects = lef_pin_rects(spec["cell_lef"])
used = sorted(set(re.findall(r"^\s*-\s+\S+\s+(sg13g2_\w+)", open(spec["def"]).read(), re.M)))
for name in used:
    source = pya.Layout()
    source.read(spec["masters"][name])
    if abs(source.dbu - layout.dbu) > 1e-9:
        raise SystemExit("dbu mismatch in %s" % name)
    drawn = source.cell(name)
    metal1 = pya.Region(drawn.begin_shapes_rec(source.layer(8, 0))).merged()
    for rect in rects[name]:
        if not (pya.Region(pya.Box(*rect)) - metal1).is_empty():
            raise SystemExit("LEF pin rect %s of %s is not drawn Metal1" % (rect, name))
    cell = layout.cell(name)
    if cell is None:
        raise SystemExit("DEF reader made no cell for %s" % name)
    cell.clear()
    cell.copy_tree(drawn)

tops = [c.name for c in layout.top_cells()]
if tops != ["add8"]:
    raise SystemExit("unexpected top cells %s" % tops)
placed = {}
for instance in layout.cell("add8").each_inst():
    name = instance.cell.name
    if name in used:
        placed[name] = placed.get(name, 0) + instance.size()
report = {"placed_masters": placed, "lef_pin_rects_on_metal1": True}
if spec.get("well_regions"):
    top = layout.cell("add8")
    wells = pya.Region(top.begin_shapes_rec(layout.layer(31, 0))).merged()
    substrate = (pya.Region(top.bbox()) - wells).merged()
    report.update(nwell_regions=wells.count(), substrate_regions=substrate.count())
layout.write(spec["out"])
with open(spec["report"], "w") as handle:
    json.dump(report, handle, indent=2, sort_keys=True)
    handle.write("\n")
