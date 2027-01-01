"""Exercise the actual device registration serializer, with no remote session."""
import asyncio
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from muse import bridge
from muse.client import MuseClient


@pytest.mark.parametrize("field,spec", [
    ("questions", {"type": "array", "items": {"type": "object", "properties": {
        "options": {"type": "array", "items": {"type": "object"}}}}}),
    ("todos", {"type": "array", "items": {"type": "object"}}),
    ("tags", {"type": "array", "items": {"type": "string"}}),
    ("matrix", {"type": "array", "items": {"type": "array", "items": {"type": "number"}}}),
    ("files", {"$ref": "#/$defs/List"}),
    ("names", {"type": ["null", "array"], "items": {"type": "string"}}),
    ("choices", {"anyOf": [{"type": "null"}, {"$ref": "#/$defs/List"}]}),
])
@pytest.mark.parametrize("required", [True, False])
def test_wire_array_type(field, spec, required):
    params = {"type": "object", "required": [field] if required else [],
              "$defs": {"List": {"type": "array", "items": {"type": "string"}}},
              "properties": {field: spec, "metadata": {"type": "object"}}}
    original = json.dumps(params)
    commands = bridge.commands_from_tools([{"name": "Demo", "parameters": params}])
    client = SimpleNamespace(connect=AsyncMock(), _ensure_global_subscribe=AsyncMock(),
                             request=AsyncMock(return_value=(200, b"{}")), _gen=1)
    asyncio.run(MuseClient._register_device_commands_impl(client, commands, "fixture"))
    client.request.assert_awaited_once()
    method, path, body = client.request.await_args.args
    assert (method, path) == ("POST", "/client/register-capabilities")
    command = json.loads(body)["capabilities"]["device_commands"]["Demo"]
    arg = command["required" if required else "optional"][field]
    assert command["optional"]["metadata"]["type"] == 5
    assert arg["type"] == 6
    assert "Items:" in arg["description"]
    if field == "questions":
        assert '"options":{"type":"array"' in arg["description"]
    assert f"- {field} (array," in command["description"]
    assert json.dumps(params) == original


@pytest.mark.parametrize("value,invalid", [
    (None, False), ([], False), (["abc"], False), ({"0": "abc"}, True),
])
def test_nullable_ref_preserves_union(value, invalid):
    schema = {"properties": {"tags": {"$ref": "#/$defs/Tags"}},
              "$defs": {"Tags": {"oneOf": [{"type": "array"}, {"type": "null"}]}}}
    assert bridge.invalid_array_argument(schema, {"tags": value}) is invalid


def test_array_hint_excludes_examples_and_bounds_recursion():
    item = {"type": "object", "properties": {
        "options": {"type": "array", "items": {"$ref": "#/$defs/Item"}},
        "label": {"type": "string", "default": "private-example"}}}
    spec = {"description": "d" * 800, "items": item}
    hint = bridge._array_description(spec, {"Item": item})
    assert "private-example" not in hint and "options" in hint
    assert len(hint) <= 500
