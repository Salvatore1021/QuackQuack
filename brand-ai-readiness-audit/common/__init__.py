"""Shared core engine for the brand-ai-readiness-audit marketplace.

This package is the single source of truth during development. At package time,
``tools/package_marketplace.py`` copies it into each skill's ``scripts/`` folder
so every shipped skill folder is self-contained and can be lifted out of the
marketplace and still run.

Because of that, ``common`` sits at a different path in the development tree
than in the release artifact. Every skill's ``run.py`` opens with a bootstrap
that locates it in either layout - see ``REPO_STRUCTURE.md``.
"""

__version__ = "0.1.0"
