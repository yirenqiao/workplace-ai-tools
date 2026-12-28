"""KamiZero: from paper and PDF to checked figures."""
import os

APP = "kamizero"
__version__ = "0.1.0"

# The official builds of onnxruntime report to Microsoft unless this is set before they are loaded: they keep a device number and a
# list of events to send. Papers never leave this PC, and nothing about their reading does either.
os.environ["ORT_DISABLE_TELEMETRY"] = "1"
