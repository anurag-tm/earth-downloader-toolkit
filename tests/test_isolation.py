import os as _os, sys as _sys
REPO = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))
TESTS = _os.path.dirname(_os.path.abspath(__file__))
_sys.path.insert(0, TESTS)
import os, sys, importlib
sys.path.insert(0, REPO); os.chdir(REPO)
real = importlib.import_module
def broken(name, *a, **k):
    if name == "providers.aws.config":
        raise ImportError("simulated bug in the AWS provider")
    return real(name, *a, **k)
from unittest import mock
from streamlit.testing.v1 import AppTest
with mock.patch("importlib.import_module", broken):
    at = AppTest.from_file(REPO + "/app.py", default_timeout=120).run()
    at.sidebar.selectbox[0].set_value("aws").run()
    print("AWS (broken):", [e.value for e in at.error], "| crash:", list(at.exception))
    at.sidebar.selectbox[0].set_value("planetary").run()
    print("Planetary still works:", [h.value for h in at.subheader][:2], "| crash:", list(at.exception))
    at.sidebar.selectbox[0].set_value("bhoonidhi").run()
    print("Bhoonidhi still works:", [h.value for h in at.subheader][:2], "| crash:", list(at.exception))
