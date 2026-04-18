from pathlib import Path
import runpy


ROOT = Path(__file__).resolve().parent
TARGET = ROOT / "淘金币任务.py"

if not TARGET.exists():
    raise FileNotFoundError(f"Target script not found: {TARGET}")

runpy.run_path(str(TARGET), run_name="__main__")
