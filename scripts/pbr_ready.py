"""Probe for an installed Blender without changing the user's application settings."""
import argparse, json, os, re, shutil, subprocess, sys
from pathlib import Path

def paths(override=None):
    if override:
        yield Path(override)
        return
    if os.environ.get("BLENDER_BIN"):
        yield Path(os.environ["BLENDER_BIN"])
    exe=shutil.which("blender")
    if exe:
        yield Path(exe)
    bases=[]
    if os.name=="nt":
        import string, ctypes
        mask=ctypes.windll.kernel32.GetLogicalDrives()
        for k,letter in enumerate(string.ascii_uppercase):
            if mask & (1<<k) and ctypes.windll.kernel32.GetDriveTypeW(letter+":/")==3:
                bases.append(Path(letter+":/Program Files/Blender Foundation"))
        bases+=[Path(os.environ.get("LOCALAPPDATA","."))/"Programs/Blender Foundation"]
        for b in bases:
            yield from sorted(b.glob("Blender */blender.exe"),reverse=True)
    elif sys.platform=="darwin":
        for b in [Path("/Applications"),Path.home()/"Applications"]:
            yield from sorted(b.glob("Blender*.app/Contents/MacOS/Blender"),reverse=True)
    else:
        for p in ("/usr/bin/blender","/snap/bin/blender","/usr/local/bin/blender"):
            yield Path(p)
        yield from Path("/opt").glob("blender*/blender")

def probe(override=None):
    found=[];seen=set()
    for p in paths(override):
        if not p.is_file() or p.resolve() in seen: continue
        seen.add(p.resolve())
        try:
            text=subprocess.run([str(p.resolve()),"--version"],capture_output=True,timeout=18,check=True).stdout.decode("utf-8","replace")
        except (OSError,subprocess.SubprocessError):continue
        m=re.search(r"Blender (\d+)\.(\d+)(?:\.(\d+))?",text)
        if m:
            found.append(dict(path=str(p.resolve()),version=m.group(0),tested_series=m.groups()[:2]==('5','2')))
    chosen=next((x for x in found if x["tested_series"]),found[0] if found else None)
    return dict(blender=chosen,installed=found,action=("use_background" if chosen and chosen["tested_series"] else "check_compatibility" if chosen else "check_mcp_or_permitted_runtime"))
if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__);ap.add_argument("--blender")
    a=ap.parse_args(sys.argv[sys.argv.index("--")+1:] if "--" in sys.argv else None)
    print(json.dumps(probe(a.blender),ensure_ascii=False,indent=2))
