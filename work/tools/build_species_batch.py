# Build every species in a species list JSON with dw1_new_species.py (in parallel) and print one line per species.
#   python build_species_batch.py <species.json> <dw2 extracted dir> <dw1 disks/us> <dw1 decomp root> <out dir>
import json
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path


def main():
    a = sys.argv[1:]
    if len(a) != 5:
        sys.exit("usage: build_species_batch.py <species.json> <dw2 extracted dir> <dw1 disks/us> <dw1 decomp root> <out dir>")
    cfg = json.loads(Path(a[0]).read_text())
    tool = Path(__file__).parent / "dw1_new_species.py"

    def run(sp):
        cmd = [sys.executable, "-I", str(tool), a[1], sp["dw2"], a[2], a[3], str(sp["template"]), sp["stem"],
               cfg["moveset"], str(Path(a[4]) / sp["stem"])] + ([cfg["proposal"]] if cfg.get("proposal") else [])             + (["--size", str(sp["size"])] if sp.get("size") else [])
        r = subprocess.run(cmd, capture_output=True, text=True)
        return sp["stem"], r.returncode, (r.stdout.strip() or r.stderr.strip().splitlines()[-1])

    with ThreadPoolExecutor(max_workers=8) as ex:
        results = list(ex.map(run, cfg["species"]))
    for stem, rc, msg in results:
        print(f"{'OK  ' if rc == 0 else 'FAIL'} {stem}: {msg}")
    sys.exit(1 if any(rc for _, rc, _ in results) else 0)


if __name__ == "__main__":
    main()
