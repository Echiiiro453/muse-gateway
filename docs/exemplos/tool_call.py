"""Run a bounded tool exchange against a local Muse Gateway using synthetic data."""

import json
import os

from openai import OpenAI


def main():
    client = OpenAI(base_url="http://127.0.0.1:18081/v1",
                    api_key=os.environ["MUSE_API_KEY"], max_retries=0)
    tool = {
        "type": "function",
        "function": {
            "name": "lookup_price",
            "description": "Return the demo price for SKU ABC-123.",
            "parameters": {
                "type": "object",
                "properties": {"sku": {"type": "string", "enum": ["ABC-123"]}},
                "required": ["sku"],
                "additionalProperties": False,
            },
        },
    }
    messages = [{"role": "user", "content": "Use lookup_price for ABC-123. What does it cost?"}]
    first = client.chat.completions.create(
        model="muse", messages=messages, tools=[tool], tool_choice="required"
    ).choices[0].message
    if len(first.tool_calls or []) != 1:
        raise SystemExit("Expected exactly one tool call.")
    call = first.tool_calls[0]
    if (call.type != "function" or call.function.name != "lookup_price"
            or json.loads(call.function.arguments) != {"sku": "ABC-123"}):
        raise SystemExit("Unexpected tool or arguments.")
    messages.append(first)
    messages.append({"role": "tool", "tool_call_id": call.id, "content": "USD 12.50"})
    final = client.chat.completions.create(
        model="muse", messages=messages, tools=[tool], tool_choice="none"
    ).choices[0].message
    print(final.content)


if __name__ == "__main__":
    main()
