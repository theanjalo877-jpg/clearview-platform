"""Deployment settings: an environment variable, else the same name in Streamlit secrets, else empty."""
from __future__ import annotations

import os


def setting(name: str) -> str:
    value = os.environ.get(name, "").strip()
    if value:
        return value
    try:
        import streamlit as st
        return str(st.secrets.get(name, "") or "").strip()
    except Exception:   # no secrets file, or not running under Streamlit
        return ""
