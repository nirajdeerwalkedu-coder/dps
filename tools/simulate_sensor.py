"""Try the flood logic without hardware. Prints only: nothing is uploaded."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
import hakathon

hakathon.firebase_write = lambda action, path, data=None: "simulated"
hakathon.notify.send = lambda title, message: None
tracker = hakathon.FloodAlertTracker("FLOOD")

for percent in [10] * 3 + [35] * 3 + [80] * 3 + [20] * 6:
    reading = hakathon.validate_reading({"water_level": percent})
    print(f"water {percent:3}%  ->  {reading['flood_status']}")
    tracker.check(reading["flood_status"], reading)
