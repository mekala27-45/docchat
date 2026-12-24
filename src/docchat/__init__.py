"""docchat: cited answers over an OpenAPI spec and its guides."""

from .answer import ask
from .drift import compare, verdict
from .index import Index
from .openapi import load_spec_text, parse_openapi

__all__ = ["Index", "ask", "compare", "load_spec_text", "parse_openapi", "verdict"]
__version__ = "0.1.0"
