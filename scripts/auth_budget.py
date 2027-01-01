"""Radio-only energy impact of the experimental authenticated envelope."""
import json
from pathlib import Path
import sys
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from gateway.frame_auth import SIZE, PAYLOAD_V2_SIZE
from paper_q1.link_budget_eval import compute_lora_airtime_ms

if __name__ == "__main__":
    rows = []
    for sf in (7,10):
        for size in (PAYLOAD_V2_SIZE, SIZE):
            ms = compute_lora_airtime_ms(sf,125,size)
            rows.append(dict(sf=sf, bytes=size, airtime_ms=ms,
                             tx_mj={str(ma):round(ms*ma*3.3/1000,3) for ma in [45,92]}))
    result = dict(provenance="ANALYTICAL_MODEL", assumed_voltage=3.3,
                  scope="TX at assumed 45 or 92 mA. Excludes compute and counter storage.", rows=rows)
    (ROOT/"simulation/bench/results/auth_budget.json").write_text(json.dumps(result,indent=2)+"\n")
    print(result)
