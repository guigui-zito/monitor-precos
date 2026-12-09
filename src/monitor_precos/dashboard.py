# The deployed Streamlit Cloud app still points at this path, its original entrypoint. Delete this
# file once the app is redeployed with src/price_monitor/dashboard.py as the main file.
# runpy instead of import: Streamlit reruns this script on every interaction, and an import
# would only execute the dashboard once per process.
import runpy
from pathlib import Path

runpy.run_path(str(Path(__file__).resolve().parents[1] / "price_monitor" / "dashboard.py"), run_name="__main__")
