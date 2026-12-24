from __future__ import annotations

import json

from .models import ApiDoc, Endpoint, Parameter, Refusal, ResponseInfo, SchemaField
from .redact import redact_value
from .yamlmini import parse_yaml

METHODS = ("get", "post", "put", "patch", "delete", "head", "options")


def load_spec_text(text, source="spec"):
    text = text.strip()
    if not text:
        raise Refusal([f"{source}: empty document"])
    if text.startswith("{"):
        try:
            data = json.loads(text)
        except ValueError as exc:
            raise Refusal([f"{source}: invalid JSON: {exc}"])
    else:
        data = parse_yaml(text)
    return parse_openapi(data, source=source)


def _resolve(node, root, seen=None):
    seen = seen or set()
    if isinstance(node, dict) and "$ref" in node:
        ref = node["$ref"]
        if not isinstance(ref, str) or not ref.startswith("#/"):
            raise Refusal([f"unsupported reference {ref!r}: only local #/ references resolve"])
        if ref in seen:
            return {}
        target = root
        for part in ref[2:].split("/"):
            part = part.replace("~1", "/").replace("~0", "~")
            if not isinstance(target, dict) or part not in target:
                raise Refusal([f"unresolved reference {ref}"])
            target = target[part]
        merged = dict(_resolve(target, root, seen | {ref}))
        for key, value in node.items():
            if key != "$ref":
                merged[key] = value
        return merged
    return node


def _schema_fields(schema, root, prefix=""):
    schema = _resolve(schema or {}, root)
    fields = []
    if not isinstance(schema, dict):
        return fields
    if "allOf" in schema:
        for part in schema["allOf"]:
            fields.extend(_schema_fields(part, root, prefix))
    properties = schema.get("properties") or {}
    required = set(schema.get("required") or [])
    for name, prop in properties.items():
        prop = _resolve(prop, root)
        if not isinstance(prop, dict):
            prop = {}
        type_name = prop.get("type", "object" if "properties" in prop else "string")
        if isinstance(type_name, list):
            type_name = " or ".join(str(t) for t in type_name)
        if type_name == "array":
            items = _resolve(prop.get("items") or {}, root)
            inner = items.get("type", "object") if isinstance(items, dict) else "object"
            type_name = f"array of {inner}"
        full = f"{prefix}{name}"
        fields.append(SchemaField(
            name=full, type=str(type_name), required=name in required,
            description=str(prop.get("description", "")), example=prop.get("example"),
            enum=list(prop.get("enum") or []), format=str(prop.get("format", ""))))
        if isinstance(prop, dict) and "properties" in prop:
            fields.extend(_schema_fields(prop, root, prefix=full + "."))
        if isinstance(prop, dict) and isinstance(prop.get("items"), dict) and "properties" in _resolve(prop["items"], root):
            fields.extend(_schema_fields(prop["items"], root, prefix=full + "[]."))
    return fields


def _example_from(content_holder, root):
    holder = _resolve(content_holder or {}, root)
    if not isinstance(holder, dict):
        return None
    if "example" in holder:
        return redact_value(holder["example"])
    examples = holder.get("examples")
    if isinstance(examples, dict) and examples:
        first = _resolve(next(iter(examples.values())), root)
        if isinstance(first, dict) and "value" in first:
            return redact_value(first["value"])
    content = holder.get("content") or {}
    for media in content.values():
        media = _resolve(media, root)
        if isinstance(media, dict):
            if "example" in media:
                return redact_value(media["example"])
            schema = _resolve(media.get("schema") or {}, root)
            if isinstance(schema, dict) and "example" in schema:
                return redact_value(schema["example"])
    return None


def _body_fields(holder, root):
    holder = _resolve(holder or {}, root)
    if not isinstance(holder, dict):
        return []
    content = holder.get("content") or {}
    for media in content.values():
        media = _resolve(media, root)
        if isinstance(media, dict) and media.get("schema"):
            return _schema_fields(media["schema"], root)
    if holder.get("schema"):
        return _schema_fields(holder["schema"], root)
    return []


def parse_openapi(data, source="spec"):
    problems = []
    if not isinstance(data, dict):
        raise Refusal([f"{source}: document root must be a mapping"])
    version = str(data.get("openapi") or data.get("swagger") or "")
    if not version:
        problems.append(f"{source}: missing openapi version field")
    elif not version.startswith(("3.", "2.")):
        problems.append(f"{source}: unsupported OpenAPI version {version}")
    info = data.get("info") or {}
    if not isinstance(info, dict) or not info.get("title"):
        problems.append(f"{source}: info.title is required")
    paths = data.get("paths")
    if not isinstance(paths, dict) or not paths:
        problems.append(f"{source}: paths must be a non empty mapping")
    if problems:
        raise Refusal(problems)

    components = data.get("components") or {}
    auth_schemes = {}
    for name, scheme in (components.get("securitySchemes") or {}).items():
        scheme = _resolve(scheme, data)
        if isinstance(scheme, dict):
            auth_schemes[name] = {
                "type": str(scheme.get("type", "")),
                "scheme": str(scheme.get("scheme", "")),
                "in": str(scheme.get("in", "")),
                "name": str(scheme.get("name", "")),
                "description": str(scheme.get("description", "")),
                "flows": sorted((scheme.get("flows") or {}).keys()) if isinstance(scheme.get("flows"), dict) else [],
            }
    global_security = [name for entry in (data.get("security") or []) if isinstance(entry, dict) for name in entry]
    servers = data.get("servers") or []
    base_url = ""
    if servers and isinstance(servers[0], dict):
        base_url = str(servers[0].get("url", ""))
        for var, spec in (servers[0].get("variables") or {}).items():
            if isinstance(spec, dict) and spec.get("default") is not None:
                base_url = base_url.replace("{" + var + "}", str(spec["default"]))

    endpoints = []
    for path, item in paths.items():
        item = _resolve(item, data)
        if not isinstance(item, dict):
            problems.append(f"{source}: path {path} must be a mapping")
            continue
        shared_params = item.get("parameters") or []
        for method in METHODS:
            operation = item.get(method)
            if operation is None:
                continue
            if not isinstance(operation, dict):
                problems.append(f"{source}: {method.upper()} {path} must be a mapping")
                continue
            parameters = []
            for raw in list(shared_params) + list(operation.get("parameters") or []):
                raw = _resolve(raw, data)
                if not isinstance(raw, dict) or not raw.get("name"):
                    problems.append(f"{source}: {method.upper()} {path} has a parameter without a name")
                    continue
                schema = _resolve(raw.get("schema") or {}, data)
                parameters.append(Parameter(
                    name=str(raw["name"]), location=str(raw.get("in", "query")),
                    required=bool(raw.get("required", raw.get("in") == "path")),
                    type=str(schema.get("type", "string")) if isinstance(schema, dict) else "string",
                    description=str(raw.get("description", "")),
                    example=raw.get("example", schema.get("example") if isinstance(schema, dict) else None),
                    enum=list(schema.get("enum") or []) if isinstance(schema, dict) else [],
                    default=schema.get("default") if isinstance(schema, dict) else None))
            responses = []
            for status, raw in sorted((operation.get("responses") or {}).items()):
                raw = _resolve(raw, data)
                if not isinstance(raw, dict):
                    raw = {}
                responses.append(ResponseInfo(
                    status=str(status), description=str(raw.get("description", "")),
                    fields=_body_fields(raw, data), example=_example_from(raw, data)))
            security = global_security
            if "security" in operation:
                security = [name for entry in (operation.get("security") or []) if isinstance(entry, dict) for name in entry]
            endpoints.append(Endpoint(
                method=method.upper(), path=str(path),
                operation_id=str(operation.get("operationId", "")),
                summary=str(operation.get("summary", "")),
                description=str(operation.get("description", "")),
                tags=[str(t) for t in (operation.get("tags") or [])],
                parameters=parameters,
                request_fields=_body_fields(operation.get("requestBody"), data),
                request_example=_example_from(operation.get("requestBody"), data),
                responses=responses, security=list(security),
                deprecated=bool(operation.get("deprecated", False))))
    if problems:
        raise Refusal(problems)
    if not endpoints:
        raise Refusal([f"{source}: no operations found under paths"])
    return ApiDoc(
        title=str(info.get("title")), version=str(info.get("version", "")),
        description=str(info.get("description", "")), base_url=base_url,
        endpoints=endpoints, auth_schemes=auth_schemes, source=source)
