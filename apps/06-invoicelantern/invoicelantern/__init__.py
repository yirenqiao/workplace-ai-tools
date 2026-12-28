"""Checks an invoice before it is paid."""
import os
import re
from pathlib import Path

APP = "invoicelantern"
NAME = re.search(r"<title>(.+?)</title>", (Path(__file__).parent / "static" / "index.html").read_text("utf-8"))[1]          # the name of the product stands in this one place
__version__ = "0.1.0"

# The official builds of onnxruntime report to Microsoft unless this is set before they are loaded: they keep a device number and a
# list of events to send. Papers never leave this PC, and nothing about their reading does either.
os.environ["ORT_DISABLE_TELEMETRY"] = "1"
