"""Allow ``python -m b2b_intel_mcp``."""

from .cli import main

if __name__ == "__main__":
    raise SystemExit(main())
