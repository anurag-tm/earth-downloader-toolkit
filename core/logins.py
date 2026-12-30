"""
"My logins": save every provider's login in one go, so the app logs itself in from then on.

The passwords / tokens go into this computer's own password store (Windows Credential Manager,
macOS Keychain or the Linux Secret Service, through the keyring package). It is encrypted with the
user's own login, so only this user on this computer can read it, and it is never written into
the app folder (which may be shared or put on GitHub). Each provider page then logs in by itself
when it opens; Bhoonidhi also renews its 20-minute session by itself (refresh, then a fresh login
with the saved password).
"""
import streamlit as st

from core import geo_common as gc

# id, title, username label, secret label, keyring name for a user, settings file, extra help
ACCOUNTS = [
    {"id": "bhoonidhi", "name": "ISRO Bhoonidhi", "user": "User ID", "secret": "Password",
     "key": lambda u: u, "cfg": "bhoonidhi", "help": "Your bhoonidhi.nrsc.gov.in login."},
    {"id": "copernicus", "name": "Copernicus Data Space", "user": "E-mail / username", "secret": "Password",
     "key": lambda u: f"cdse:{u}", "cfg": "copernicus", "help": "Your dataspace.copernicus.eu login (no 2-factor)."},
    {"id": "usgs", "name": "USGS EarthExplorer (M2M)", "user": "ERS username", "secret": "Application token",
     "key": lambda u: f"usgs:{u}", "cfg": "usgs", "help": "Username + M2M application token (not the password)."},
    {"id": "nasa", "name": "NASA Earthdata", "user": "Earthdata username", "secret": "Password",
     "key": lambda u: f"earthdata:{u}", "cfg": "nasa", "help": "Your urs.earthdata.nasa.gov login."},
]


@st.cache_resource
def _epoch():
    return {"n": 0}


def epoch():
    """Changes whenever logins are saved or forgotten, so every page tries its automatic login again."""
    return _epoch()["n"]


def _bump():
    _epoch()["n"] += 1


def saved_user(acc):
    """The username whose login is saved for this account, or None."""
    u = gc.Settings(acc["cfg"]).get("remember_user")
    return u if u and gc.secret_load(acc["key"](u)) else None


def save(acc, user, secret):
    if not gc.secret_save(acc["key"](user), secret):
        return False
    cfg = gc.Settings(acc["cfg"])
    old = cfg.get("remember_user")
    if old and old != user:
        gc.secret_delete(acc["key"](old))
    cfg.set(remember_user=user, **({"remember": True} if acc["id"] == "nasa" else {}))
    return True


def forget(acc):
    cfg = gc.Settings(acc["cfg"])
    u = cfg.get("remember_user")
    if u:
        gc.secret_delete(acc["key"](u))
    if acc["id"] == "nasa":
        gc.secret_delete("earthdata:token")
        cfg.set(remember=False)
    cfg.set(remember_user=None)


@st.dialog("🔐 My logins", width="large")
def dialog():
    if not gc.has_keyring():
        st.error("The computer's password store is not available. Install it once with "
                 "`conda install -c conda-forge keyring` (or `pip install keyring`) and restart the app.")
        return
    st.caption("Enter each login once and press **Save all**. They are kept in this computer's password store "
               "(Windows Credential Manager), encrypted with your Windows login, so only you on this computer can "
               "read them; nothing is written into the app folder. From then on every page logs itself in, and "
               "Bhoonidhi renews its 20-minute session by itself. Leave a password empty to keep the saved one.")
    rows = []
    for acc in ACCOUNTS:
        su = saved_user(acc)
        with st.container(border=True):
            c0, c1, c2, c3 = st.columns([2.2, 2.4, 2.4, 1], vertical_alignment="bottom")
            c0.markdown(f"**{acc['name']}**  \n" + (f":green[✓ saved: {su}]" if su else ":gray[not saved]"),
                        help=acc["help"])
            u = c1.text_input(acc["user"], value=su or gc.Settings(acc["cfg"]).get("remember_user") or "",
                              key=f"lg_u_{acc['id']}")
            p = c2.text_input(acc["secret"], type="password", key=f"lg_p_{acc['id']}",
                              placeholder="saved – leave empty to keep" if su else "")
            if su and c3.button("Forget", key=f"lg_f_{acc['id']}", width="stretch"):
                forget(acc)
                _bump()
                st.rerun(scope="fragment")
            rows.append((acc, u.strip(), p, su))
    if st.button("Save all", type="primary", width="stretch", key="lg_save"):
        done, bad = [], []
        for acc, u, p, su in rows:
            if not u or not p:
                continue                                  # nothing new for this one
            (done if save(acc, u, p) else bad).append(acc["name"])
        if done or bad:
            _bump()
        if bad:
            st.error("Could not save: " + ", ".join(bad))
        if done:
            st.success("Saved: " + ", ".join(done) + ". Open a provider and it logs in by itself.")
        elif not bad:
            st.info("Nothing new to save: type a username and password first.")


def button(where=st, key="logins_btn", **kw):
    """The button that opens the dialog."""
    n = sum(1 for a in ACCOUNTS if saved_user(a)) if gc.has_keyring() else 0
    if where.button(f"🔐 My logins ({n}/{len(ACCOUNTS)} saved)", key=key,
                    help="Save every provider's login once; the app then logs in by itself.", **kw):
        dialog()
