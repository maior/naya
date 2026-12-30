"""The tests neither write into the home of whoever runs them nor open their browser."""
import atexit
import os
import shutil
import tempfile

if "NAYA_HOME" not in os.environ:
    os.environ["NAYA_HOME"] = tempfile.mkdtemp(prefix="naya-home-")
    atexit.register(shutil.rmtree, os.environ["NAYA_HOME"], ignore_errors=True)
os.environ["NAYA_OPEN"] = "off"
