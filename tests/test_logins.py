import os as _os, sys as _sys
REPO = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))
TESTS = _os.path.dirname(_os.path.abspath(__file__))
_sys.path.insert(0, TESTS)
"""'My logins': save all logins once (computer's password store), then every page logs itself in;
Bhoonidhi renews its session with the saved password. Runs on a copy of the app."""
import os, shutil, json, time
from unittest import mock
import keyring
from keyring.backend import KeyringBackend
import fake_cloud as F

OK = []
def check(name, cond, info=None):
    OK.append(bool(cond)); print(("PASS " if cond else "FAIL ") + name + ("" if cond else f"  -> {info}"))

class MemoryKeyring(KeyringBackend):          # stands in for Windows Credential Manager
    priority = 1
    store = {}
    def get_password(self, s, u): return self.store.get((s, u))
    def set_password(self, s, u, p): self.store[(s, u)] = p
    def delete_password(self, s, u): self.store.pop((s, u), None)
keyring.set_keyring(MemoryKeyring())

CALLS = []
def post(url, json=None, data=None, headers=None, timeout=None, auth=None, **k):
    CALLS.append(url)
    if "bhoonidhi-api" in url and "auth/token" in url:
        body = json or {}
        if body.get("grant_type") == "refresh_token":
            return F.R(401, {})                         # refresh refused -> must log in again with the saved password
        return F.R(200, {"access_token": "BT%d" % len(CALLS), "refresh_token": "BR", "expires_in": 1200}) if body.get("password") == "bh-pw" else F.R(401, {})
    if "openid-connect/token" in url:
        ok = (data or {}).get("password") == "cop-pw"
        return F.R(200 if ok else 401, {"access_token": "CT", "refresh_token": "CR", "expires_in": 600, "refresh_expires_in": 3600} if ok else {})
    if "m2m.cr.usgs.gov" in url and url.endswith("login-token"):
        return F.R(200, {"data": "UKEY", "errorCode": None})
    if "find_or_create_token" in url:
        return F.R(200, {"access_token": "NT"}) if auth == ("nasa-me", "nasa-pw") else F.R(401, {})
    return F.R(200, {"data": True, "errorCode": None})
def get(url, *a, **k):
    return F.R(404, {})

APP = TESTS + "/app_logins"
shutil.rmtree(APP, ignore_errors=True)
shutil.copytree(REPO, APP, ignore=shutil.ignore_patterns(".git", "tests", "*_settings.json", "*_last_*.json", "lake3d_outputs", "__pycache__"))
os.chdir(APP)
from streamlit.testing.v1 import AppTest
with mock.patch("requests.post", post), mock.patch("requests.get", get), mock.patch("time.sleep", lambda s: None):
    at = AppTest.from_file(APP + "/app.py", default_timeout=300).run()
    b = [b for b in at.button if b.label.startswith("🔐 My logins")]
    check("start page has the My logins button (0 saved)", b and "(0/4 saved)" in b[0].label, [x.label for x in at.button])
    b[0].click().run()
    keys = {t.key for t in at.text_input}
    check("dialog shows the four accounts", {"lg_u_bhoonidhi", "lg_p_copernicus", "lg_u_usgs", "lg_p_nasa"} <= keys, keys)
    for acc, u, p in (("bhoonidhi", "anurag", "bh-pw"), ("copernicus", "me@x", "cop-pw"), ("usgs", "anurag-ers", "usgs-token"), ("nasa", "nasa-me", "nasa-pw")):
        at.text_input(key=f"lg_u_{acc}").input(u); at.text_input(key=f"lg_p_{acc}").input(p)
    at.button(key="lg_save").click().run()
    check("Save all: success for all four", any("Saved:" in s.value and "NASA" in s.value and "Bhoonidhi" in s.value for s in at.success),
          ([s.value for s in at.success], [e.value for e in at.error], list(at.exception)))
    st_ = MemoryKeyring.store
    check("secrets are in the password store", st_.get(("bhoonidhi-downloader", "anurag")) == "bh-pw" and st_.get(("bhoonidhi-downloader", "cdse:me@x")) == "cop-pw"
          and st_.get(("bhoonidhi-downloader", "usgs:anurag-ers")) == "usgs-token" and st_.get(("bhoonidhi-downloader", "earthdata:nasa-me")) == "nasa-pw", st_)
    txt = "".join(open(f).read() for f in os.listdir(".") if f.endswith("_settings.json"))
    check("no password or token written into the app folder", all(s not in txt for s in ("bh-pw", "cop-pw", "usgs-token", "nasa-pw")) and "anurag" in txt, txt[:300])

    # every page logs in by itself
    at.sidebar.selectbox[0].set_value("bhoonidhi").run()
    check("Bhoonidhi: logged in without typing", any("Logged in as anurag" in s.value for s in at.sidebar.success), ([s.value for s in at.sidebar.success], list(at.exception)))
    at.sidebar.selectbox[0].set_value("copernicus").run()
    check("Copernicus: logged in without typing", any("Logged in as me@x" in s.value for s in at.sidebar.success), [s.value for s in at.sidebar.success])
    at.sidebar.selectbox[0].set_value("usgs").run()
    check("USGS: logged in without typing", any("anurag-ers" in s.value for s in at.sidebar.success), ([s.value for s in at.sidebar.success], [s.value for s in at.sidebar.markdown][:5]))
    at.sidebar.selectbox[0].set_value("nasa").run()
    check("NASA: token from the saved password", any("token active" in s.value for s in at.sidebar.success), ([s.value for s in at.sidebar.success], [w.value for w in at.sidebar.warning]))
    btn = [b for b in at.sidebar.button if b.label.startswith("🔐 My logins")]
    check("sidebar button shows 4/4 saved", btn and "(4/4 saved)" in btn[0].label, [b.label for b in at.sidebar.button])

    # Bhoonidhi: the 20-minute session runs out, the refresh is refused -> logs in again with the saved password
    at.sidebar.selectbox[0].set_value("bhoonidhi").run()
    AUTH = None
    for obj in __import__("gc").get_objects():
        if type(obj).__name__ == "AuthState" and getattr(obj, "user", None) == "anurag" and hasattr(obj, "pwd_keep"):
            AUTH = obj
    check("Bhoonidhi keeps the saved password for renewals", AUTH is not None and AUTH.pwd_keep == "bh-pw", None if AUTH is None else AUTH.pwd_keep)
print("ALL PASS" if all(OK) else f"{OK.count(False)} FAILED")
