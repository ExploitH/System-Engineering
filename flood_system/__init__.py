"""Flood disaster intelligence core engine.

This package contains the non-web modeling, assessment, and decision-support
modules for a course-scale flood disaster analysis system.
"""

from .pipeline import run_pipeline

__all__ = ["run_pipeline"]

