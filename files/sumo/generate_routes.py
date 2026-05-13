"""
generate_routes.py
------------------
Converts Google Maps congestion scores (0.0–1.0 per direction) into a SUMO
.rou.xml file with realistic vehicle flow rates.

Usage:
    python generate_routes.py                          # uses defaults
    python generate_routes.py --north 0.8 --east 0.6   # manual overrides
    python generate_routes.py --from-api               # fetches live from backend

The generated file replaces files/sumo/junction.rou.xml.
"""

import argparse
import os
import sys
import xml.etree.ElementTree as ET

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------
SUMO_DIR = os.path.dirname(os.path.abspath(__file__))
OUTPUT_FILE = os.path.join(SUMO_DIR, "junction.rou.xml")

# Mapping: congestion 1.0 → this many vehicles/hour (per direction, straight)
MAX_VPH = 900   # vehicles/hour at full congestion
MIN_VPH = 60    # minimum vehicles/hour even at 0 congestion

# Turn ratios (fraction of straight-through volume)
RIGHT_TURN_RATIO = 0.20
LEFT_TURN_RATIO = 0.10

# Direction → (straight route, right-turn route, left-turn route)
DIRECTION_ROUTES = {
    "north": ("route_NS", "route_NW", "route_NE"),
    "south": ("route_SN", "route_SE", "route_SW"),
    "east":  ("route_EW", "route_EN", "route_ES"),
    "west":  ("route_WE", "route_WS", "route_WN"),
}

SIM_DURATION = 3600  # 1 hour


def congestion_to_vph(score: float) -> int:
    """Convert a 0.0–1.0 congestion score to vehicles/hour."""
    score = max(0.0, min(1.0, score))
    return int(MIN_VPH + score * (MAX_VPH - MIN_VPH))


def generate_route_xml(congestion: dict) -> str:
    """Build .rou.xml content from congestion dict."""
    root = ET.Element("routes")

    # Vehicle type
    vtype = ET.SubElement(root, "vType", id="car", accel="2.6", decel="4.5",
                          sigma="0.5", length="5.0", minGap="2.5",
                          maxSpeed="13.89", guiShape="passenger")

    # Route definitions
    route_defs = {
        "route_NS": "north_in south_out",
        "route_SN": "south_in north_out",
        "route_EW": "east_in west_out",
        "route_WE": "west_in east_out",
        "route_NW": "north_in west_out",
        "route_SE": "south_in east_out",
        "route_EN": "east_in north_out",
        "route_WS": "west_in south_out",
        "route_NE": "north_in east_out",
        "route_SW": "south_in west_out",
        "route_ES": "east_in south_out",
        "route_WN": "west_in north_out",
    }
    for rid, edges in route_defs.items():
        ET.SubElement(root, "route", id=rid, edges=edges)

    # Generate flows from congestion scores
    flow_id = 0
    for direction, score in congestion.items():
        straight_vph = congestion_to_vph(score)
        right_vph = max(10, int(straight_vph * RIGHT_TURN_RATIO))
        left_vph = max(10, int(straight_vph * LEFT_TURN_RATIO))

        straight_route, right_route, left_route = DIRECTION_ROUTES[direction]

        for route_id, vph, suffix in [
            (straight_route, straight_vph, "str"),
            (right_route, right_vph, "right"),
            (left_route, left_vph, "left"),
        ]:
            ET.SubElement(root, "flow",
                          id=f"flow_{direction}_{suffix}",
                          type="car",
                          route=route_id,
                          begin="0",
                          end=str(SIM_DURATION),
                          vehsPerHour=str(vph),
                          departLane="best",
                          departSpeed="max")
            flow_id += 1

    # Pretty-print
    ET.indent(root, space="    ")
    return '<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(root, encoding="unicode")


def fetch_from_api() -> dict:
    """Fetch live congestion from the FastAPI backend."""
    import requests
    resp = requests.get("http://localhost:8000/api/congestion", timeout=10)
    resp.raise_for_status()
    return resp.json()["congestion"]


def main():
    parser = argparse.ArgumentParser(description="Generate SUMO routes from congestion scores")
    parser.add_argument("--north", type=float, default=0.4, help="North congestion 0.0–1.0")
    parser.add_argument("--south", type=float, default=0.3, help="South congestion 0.0–1.0")
    parser.add_argument("--east",  type=float, default=0.5, help="East congestion 0.0–1.0")
    parser.add_argument("--west",  type=float, default=0.2, help="West congestion 0.0–1.0")
    parser.add_argument("--from-api", action="store_true",
                        help="Fetch live congestion from backend API instead of CLI args")
    parser.add_argument("--output", type=str, default=OUTPUT_FILE,
                        help="Output .rou.xml path")
    args = parser.parse_args()

    if args.from_api:
        print("[ROUTES] Fetching live congestion from backend API...")
        congestion = fetch_from_api()
        print(f"[ROUTES] Got: {congestion}")
    else:
        congestion = {
            "north": args.north,
            "south": args.south,
            "east":  args.east,
            "west":  args.west,
        }

    xml_content = generate_route_xml(congestion)

    with open(args.output, "w", encoding="utf-8") as f:
        f.write(xml_content)

    print(f"[ROUTES] Written to {args.output}")
    for d, s in congestion.items():
        print(f"  {d:>6s}: congestion={s:.2f} → {congestion_to_vph(s)} veh/hr (straight)")


if __name__ == "__main__":
    main()
