"""Playback connector: connects your environment to the Playback app and runs jobs started from its UI."""
from .connector import Connector, build_argv, main  # noqa: F401

__all__ = ["Connector", "build_argv", "main"]

__version__ = "0.2.0"
