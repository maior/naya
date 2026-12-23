"""Naya compile errors carry file:line:col."""
from __future__ import annotations


class NayaError(Exception):
    def __init__(self, msg, line, col, filename="<src>"):
        super().__init__(f"{filename}:{line}:{col}: error: {msg}")
        self.line, self.col = line, col
