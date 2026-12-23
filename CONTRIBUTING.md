# Contributing to the connector

Keep changes small, tested, and safe for the customer machine. The SDK guide at
The [SDK's CONTRIBUTING.md](https://github.com/grapine-ai/playback/blob/main/CONTRIBUTING.md) contains the canonical project contribution
instructions.

## Documenting code

Use Google-style docstrings so generated API pages explain how connector APIs
should be used. Public modules, classes, functions, and methods need complete
docstrings. Private helpers need them when their behavior is not clear from the
name. Comments should explain why a choice matters rather than restate code.

The documentation gate enforces these rules:

1. **R1:** Every public module, class, function, and method has a docstring.
2. **R2:** The summary is one sentence ending in a period and is at most 100 characters.
3. **R3:** Callables with parameters document them under `Args:`.
4. **R4:** Non-`None` return values use `Returns:`; generators use `Yields:`.
5. **R5:** Intentional exceptions are named under `Raises:`.
6. **R6:** Every top-level export has an `Example:` section.
7. **R7:** Python examples parse as Python; use `text` for examples requiring a live service.

For the canonical rules and a fuller example, see the SDK's
[Documenting code guide](https://github.com/grapine-ai/playback/blob/main/CONTRIBUTING.md#documenting-code).

```python
from playback_connector.connector import build_argv

argv = build_argv(
    {"kind": "replay-trace", "config": "smoke", "params": {"traceId": "trace-1"}},
    {"smoke": "eval_config.py"},
)
print(argv[0])
```
