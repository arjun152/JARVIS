"""Turn the action registry into model tool definitions, and model arguments back into
safe, typed keyword arguments."""
import json

_JSON_TYPES = {str: "string", int: "integer", float: "number"}


class ArgError(ValueError):
    pass


def tool_definitions(registry: dict) -> list[dict]:
    defs = []
    for tool in registry.values():
        properties, required = {}, []
        for p in tool.params:
            properties[p.name] = {"type": _JSON_TYPES.get(p.type, "string")}
            if p.flag_only:
                properties[p.name]["description"] = "Window to focus first"
            if p.required:
                required.append(p.name)
        defs.append({"type": "function", "function": {
            "name": tool.name,
            "description": tool.description,
            "parameters": {"type": "object", "properties": properties, "required": required}}})
    return defs


def parse_arguments(tool, raw) -> dict:
    """raw is the JSON text (or dict) the model produced. Returns typed kwargs or raises ArgError."""
    if raw in (None, ""):
        data = {}
    elif isinstance(raw, dict):
        data = raw
    else:
        try:
            data = json.loads(raw)
        except ValueError as exc:
            raise ArgError("The arguments were not valid JSON.") from exc
    if not isinstance(data, dict):
        raise ArgError("The arguments must be a JSON object.")
    known = {p.name: p for p in tool.params}
    extra = sorted(set(data) - set(known))
    if extra:
        raise ArgError(f"Unknown argument(s) {extra}. Usage: {tool.usage()}")
    kwargs = {}
    for name, p in known.items():
        if name not in data or data[name] is None or data[name] == "":
            if p.required:
                raise ArgError(f"Missing <{name}>. Usage: {tool.usage()}")
            continue
        try:
            kwargs[name] = p.type(data[name])
        except (TypeError, ValueError):
            raise ArgError(f"'{data[name]}' is not a valid {p.type.__name__} for <{name}>.")
    return kwargs
