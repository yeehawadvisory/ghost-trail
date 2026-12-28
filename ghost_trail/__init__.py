"""Local, rule-based review of API guidance. No network on import."""
from .rules import EXA, SLACK, Rule, inspect_document

__version__ = "0.3.0"
__all__ = ["EXA", "SLACK", "Rule", "inspect_document"]
