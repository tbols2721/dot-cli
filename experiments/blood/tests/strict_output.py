import json

def strict_json(raw):
    def pairs(items):
        value = {}
        for key, item in items:
            if key in value:
                raise ValueError("Duplicate output key")
            value[key] = item
        return value
    def reject_constant(_):
        raise ValueError("Nonfinite JSON constant")
    data = json.loads(raw, object_pairs_hook=pairs, parse_constant=reject_constant)
    if not isinstance(data, dict):
        raise ValueError("Expected JSON object")
    if "schema" in data and type(data["schema"]) is not int:
        raise ValueError("Schema must be integer")
    for key in ("mock", "local_manual", "local_manual_requires_connected_computer_and_explicit_chat", "direct_dot_api", "automatic_wake", "email_transport", "codex_transport", "account_history_import", "accepted", "remote_delivery", "authenticated_reply"):
        if key in data and type(data[key]) is not bool:
            raise ValueError("Capability/outcome must be boolean")
    return data
