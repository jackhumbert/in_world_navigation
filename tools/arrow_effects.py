"""Builds the arrow effects and repacks resources/packed/archive/pc/mod/in_world_navigation.archive.

Each game colour gets its own effect per brightness level, one arrow with the colour in its material:
world_navigation_<colour>[_dim|_bright|_brightest].effect / .particle.
- The particle is the yellow one from before 2026-11-24 (git PARTICLE_COMMIT) with its colour and colour
  multiplier set. The red channel arrow of the custom colour's effect does not do: its alpha, lifetime and birth
  rate evaluators are empty and it blends additively, so alone it draws thin and dim (three of them add up).
- The effect is the custom colour's (world_navigation_rgb[...].effect, three channel arrows, kept as they are)
  with only the red track, its alpha bound to the input "alpha"; the size input stays.
Why one effect per colour: docs/history.md, 2026-11-29.

    python tools/arrow_effects.py [--cli <WolvenKit.CLI.exe>]

The CLI is --cli, else WOLVENKIT_CLI (WolvenKit.Console 9.0.1). It reads stdin, so it gets an empty one.
"""

import argparse
import copy
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "resources" / "source" / "archive"
JH = SOURCE / "user" / "jackhumbert"
PARTICLE_COMMIT = "d39cdab^"
PARTICLE_TEMPLATE = "resources/source/archive/user/jackhumbert/particles/world_navigation_yellow.particle"
PACKED = ROOT / "resources" / "packed" / "archive" / "pc" / "mod" / "in_world_navigation.archive"

# name: sRGB colour and colour multiplier at Normal brightness. The colours are the effects' before 2026-11-24;
# those had multiplier 7 but white's 15, and 15 matches the brightness of the three channel arrows players had
# from 2026-11-24 (and the brightness levels set by them).
COLOURS = {
    "yellow": ((255, 230, 62), 15.0),
    "teal": ((0, 230, 188), 15.0),
    "blue": ((0, 134, 252), 15.0),
    "cyan": ((25, 215, 247), 15.0),
    "fast_travel_metro": ((204, 128, 255), 15.0),
    "white": ((255, 254, 254), 15.0),
}
# file suffix: multiplier factor, as the channel arrows' 7.5 / 15 / 22.5 / 30
LEVELS = {"_dim": 0.5, "": 1.0, "_bright": 1.5, "_brightest": 2.0}


def wk(cli: str, *args: str) -> None:
    r = subprocess.run([cli, *args, "-v", "Minimal"], capture_output=True, text=True, stdin=subprocess.DEVNULL,
                       timeout=600)
    if r.returncode != 0 or "Error" in r.stdout:
        sys.exit(f"WolvenKit.CLI {' '.join(args)} failed ({r.returncode}):\n{r.stdout}{r.stderr}")


def material_values(particle: dict) -> list:
    return particle["Data"]["RootChunk"]["emitters"][0]["Data"]["localMaterialInstance"]["Data"]["values"]


def make_particle(template: dict, rgb: tuple, multiplier: float) -> dict:
    p = copy.deepcopy(template)
    p["Header"]["ArchiveFileName"] = ""
    values = material_values(p)
    values[:] = [v for v in values if "ColorMultiplier" not in v]  # the template takes arrow.mi's
    for v in values:
        if v.get("$type") == "Color":
            v["Color"].update({"Red": rgb[0], "Green": rgb[1], "Blue": rgb[2], "Alpha": 255})
    values.append({"$type": "Float", "ColorMultiplier": multiplier})
    return p


def make_effect(template: dict, particle_path: str, ruid_offset: int) -> dict:
    e = copy.deepcopy(template)
    e["Header"]["ArchiveFileName"] = ""
    root = e["Data"]["RootChunk"]
    events = root["events"]
    tracks = [ev for ev in events if ev["Data"]["$type"] == "effectTrackItemParticles"]
    loops = [ev for ev in events if ev["Data"]["$type"] != "effectTrackItemParticles"]
    track = tracks[0]["Data"]  # the red channel's: the others go
    track["alpha"]["inputParameterOverride"]["$value"] = "alpha"
    track["particleSystem"]["DepotPath"]["$value"] = particle_path
    track["ruid"] = str(int(track["ruid"]) + ruid_offset)
    for ev in loops:
        ev["Data"]["ruid"] = str(int(ev["Data"]["ruid"]) + ruid_offset)
    dropped = {ev["HandleId"] for ev in tracks[1:]}
    root["events"] = [tracks[0], *loops]
    # trackRoot lists the tracks again, each item a reference to an event: drop the green and blue ones
    group = root["trackRoot"]["Data"]
    group["tracks"] = [t for t in group["tracks"]
                       if not any(i.get("HandleRefId") in dropped for i in t["Data"]["items"])]
    root["inputParameterNames"] = [n for n in root["inputParameterNames"] if n["$value"] not in ("red", "green", "blue")]
    root["inputParameterNames"].insert(0, {"$type": "CName", "$storage": "string", "$value": "alpha"})
    renumber(root)
    return e


def renumber(root) -> None:
    """Handle ids 0, 1, 2 ... in document order, as WolvenKit wants them, references (HandleRefId) following."""
    ids = {}

    def number(node):
        if isinstance(node, dict):
            if "HandleId" in node:
                ids[node["HandleId"]] = str(len(ids))
                node["HandleId"] = ids[node["HandleId"]]
            for v in node.values():
                number(v)
        elif isinstance(node, list):
            for v in node:
                number(v)

    def refer(node):
        if isinstance(node, dict):
            if "HandleRefId" in node:
                node["HandleRefId"] = ids[node["HandleRefId"]]
            for v in node.values():
                refer(v)
        elif isinstance(node, list):
            for v in node:
                refer(v)

    number(root)
    refer(root)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--cli", default=os.environ.get("WOLVENKIT_CLI"))
    args = ap.parse_args()
    if not args.cli:
        sys.exit("give --cli or set WOLVENKIT_CLI to WolvenKit.CLI.exe (WolvenKit.Console 9.0.1)")
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        (tmp / "in").mkdir()
        (tmp / "json").mkdir()
        (tmp / "out").mkdir()
        templates = {}
        for suffix in LEVELS:
            shutil.copy(JH / f"effects/world_navigation_rgb{suffix}.effect", tmp / "in")
        old = subprocess.run(["git", "show", f"{PARTICLE_COMMIT}:{PARTICLE_TEMPLATE}"], cwd=ROOT, capture_output=True,
                             check=True).stdout
        (tmp / "in" / "template.particle").write_bytes(old)
        wk(args.cli, "cr2w", "-s", str(tmp / "in"), "-o", str(tmp / "json"))
        particle = json.loads((tmp / "json" / "template.particle.json").read_text("utf-8"))
        for suffix in LEVELS:
            templates[suffix] = (particle,
                                 json.loads((tmp / "json" / f"world_navigation_rgb{suffix}.effect.json").read_text("utf-8")))
        written = []
        for ci, (name, (rgb, multiplier)) in enumerate(COLOURS.items()):
            for li, (suffix, factor) in enumerate(LEVELS.items()):
                particle_t, effect_t = templates[suffix]
                base = f"world_navigation_{name}{suffix}"
                particle_path = f"user\\jackhumbert\\particles\\{base}.particle"
                pj = tmp / "out" / f"{base}.particle.json"
                ej = tmp / "out" / f"{base}.effect.json"
                pj.write_text(json.dumps(make_particle(particle_t, rgb, multiplier * factor), indent=2), "utf-8")
                ej.write_text(json.dumps(make_effect(effect_t, particle_path, 1000 + 10 * ci + li), indent=2),
                              "utf-8")
                written += [(pj, JH / "particles"), (ej, JH / "effects")]
        for js, dest in written:
            wk(args.cli, "cr2w", "-d", str(js), "-o", str(dest))
        # round trip: every new file reads back with the colour set
        check = tmp / "check"
        check.mkdir()
        wk(args.cli, "cr2w", "-s", *[str(dest / js.name[:-5]) for js, dest in written], "-o", str(check))
        for js, _ in written:
            back = (check / js.name).read_text("utf-8")
            if js.name.endswith(".particle.json") and '"ColorMultiplier"' not in back:
                sys.exit(f"{js.name}: no colour multiplier after the round trip")
        # pack: WolvenKit names the archive after the folder
        pack_out = tmp / "pack"
        pack_out.mkdir()
        wk(args.cli, "pack", str(SOURCE), "-o", str(pack_out))
        archives = list(pack_out.glob("*.archive"))
        if len(archives) != 1:
            sys.exit(f"pack wrote {archives}")
        shutil.copy(archives[0], PACKED)
    print(f"{len(written)} files written, {PACKED.relative_to(ROOT)} packed")


if __name__ == "__main__":
    main()
