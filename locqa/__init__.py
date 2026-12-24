"""locqa – automated localization / translation QA for app string files."""
from .checks import Issue, CHECK_NAMES
from .config import QAConfig, load_termbase
from .engine import run_qa, apply_autofixes, exit_code, summarize
from .parsers import load_catalog, dump_catalog

__all__ = ["Issue", "CHECK_NAMES", "QAConfig", "load_termbase", "run_qa", "apply_autofixes",
           "exit_code", "summarize", "load_catalog", "dump_catalog"]
__version__ = "1.0.0"
