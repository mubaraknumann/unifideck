"""The shipped defaults must satisfy their own config schema.

Regression guard for the class of bug where ``defaults/config.json``
is changed but ``py_modules/unifideck/config/schema.json`` is not, so
the plugin fails validation at boot on EVERY install and drops into
"degraded mode". This actually shipped: a commit switched
``ui.locale`` to the ``"auto"`` sentinel, but the schema pattern
``^[a-z]{2}(-[A-Z]{2})?$`` rejected ``"auto"``.

Kept jsonschema-free on purpose: it walks the schema's ``pattern`` and
``minLength`` constraints and checks the shipped default values against them
directly, so it guards the regression in any environment
(the vendored jsonschema is not importable under every local Python
ABI). ``ui.locale == "auto"`` is asserted explicitly as the specific
value that regressed.
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import pytest


def _load(relative: str) -> Any:
    # Imported lazily (not at module top level) so it resolves during
    # test *execution* rather than *collection*: ``tests/unit/`` has no
    # ``__init__.py``, so the dotted ``tests.unit._repo_root`` import is
    # only reliable once pytest has finished setting up sys.path. A
    # collection-time top-level import raised ``ModuleNotFoundError: No
    # module named 'tests'`` under CI's Python 3.12. Mirrors the lazy
    # import already used by test_validate_event_schemas.py and
    # _tooling/test_flake8_config.py.
    from tests.unit._repo_root import find_repo_file

    path = find_repo_file(relative)
    if path is None:  # environment problem, but surface loudly (no skip)
        pytest.fail(
            f"could not locate {relative} from the repo root — "
            "test environment is missing the checkout",
        )
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _string_leaves(
    schema_node: Any, data_node: Any, path: str, defs: dict[str, Any],
) -> list[tuple[str, str, dict[str, Any]]]:
    """Walk schema ``properties`` in lockstep with the data.

    Yields ``(dotted_path, value, schema)`` for every string the data supplies
    and the schema describes, following ``$ref`` into ``$defs``.
    """
    if not isinstance(schema_node, dict):
        return []
    ref = schema_node.get("$ref")
    if isinstance(ref, str):
        schema_node = {**defs[ref.rsplit("/", 1)[-1]], **schema_node}
    if isinstance(data_node, str):
        return [(path, data_node, schema_node)]
    found: list[tuple[str, str, dict[str, Any]]] = []
    props = schema_node.get("properties")
    if isinstance(props, dict) and isinstance(data_node, dict):
        for key, sub_schema in props.items():
            if key in data_node:
                child = f"{path}.{key}" if path else key
                found.extend(_string_leaves(sub_schema, data_node[key], child, defs))
    return found


def test_shipped_defaults_satisfy_schema_strings():
    """Every default string matches its ``pattern`` and ``minLength``."""
    schema = _load("py_modules/unifideck/config/schema.json")
    defaults = _load("defaults/config.json")

    leaves = _string_leaves(schema, defaults, "", schema["$defs"])
    # Sanity: both a direct pattern and a $ref were actually reached.
    paths = {path for path, _, _ in leaves}
    assert {"ui.locale", "stores.microsoft.xbox_pc.source"} <= paths

    violations = [
        f"{path}={value!r}"
        for path, value, rules in leaves
        if len(value) < rules.get("minLength", 0)
        or ("pattern" in rules and re.search(rules["pattern"], value) is None)
    ]
    assert not violations, f"shipped defaults violate their own schema: {violations}"


def test_ui_locale_default_is_auto_and_allowed():
    """The specific value that regressed: ui.locale defaults to the
    'auto' sentinel and the schema pattern permits it."""
    schema = _load("py_modules/unifideck/config/schema.json")
    defaults = _load("defaults/config.json")

    assert defaults["ui"]["locale"] == "auto"
    pattern = schema["properties"]["ui"]["properties"]["locale"]["pattern"]
    assert re.match(pattern, "auto") is not None
    # A concrete BCP-47 tag must still validate…
    assert re.match(pattern, "en-US") is not None
    # …and garbage must still be rejected.
    assert re.match(pattern, "not-a-locale") is None


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(pytest.main([__file__, "-v"]))
