"""Convenience launcher so ``python main.py`` still works from a source checkout.

The real entry point now lives in :mod:`pydataflow.cli`; installed users get a
``pydataflow`` console script (``pip install`` → ``pydataflow``) and can also
run ``python -m pydataflow``. This shim just forwards to it. Running this file
puts the repo root on ``sys.path`` automatically, so the ``pydataflow`` package
imports without any path manipulation.
"""

from pydataflow.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
