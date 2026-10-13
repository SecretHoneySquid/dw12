# Lists DW1's screens (MAP_ENTRIES in the decomp's map.c): screen id, map file and loading name.
import re
import sys
from pathlib import Path

src = Path(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).resolve().parents[1] / "dw1/src/main/map.c").read_text()
names = re.findall(r"STR_MAP_NAME_(\w+)", src[src.index("char *MAP_NAME_PTR"):src.index("MapEntry MAP_ENTRIES")])
body = src[src.index("MapEntry MAP_ENTRIES"):]
for i, m in enumerate(re.finditer(r'\{\s*"(\w*)",((?:\s*0x[0-9a-fA-F]+,?){6})\s*\}', body)):
    vals = [int(v, 16) for v in re.findall(r"0x[0-9a-fA-F]+", m.group(2))]
    name = names[vals[5]] if vals[5] < len(names) else f"#{vals[5]}"
    print(f"{i:3d} 0x{i:02X}  {m.group(1):10s} {name}")
