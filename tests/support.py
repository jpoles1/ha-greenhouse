"""Load pure modules without importing Home Assistant during stdlib tests."""
import importlib
import sys
import types
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
if "gt_test" not in sys.modules:
    package=types.ModuleType("gt_test")
    package.__path__=[str(ROOT/"custom_components/ha_greenhouse")]
    sys.modules["gt_test"]=package

engine=importlib.import_module("gt_test.engine")
const=importlib.import_module("gt_test.const")
