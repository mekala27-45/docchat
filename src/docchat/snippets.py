from __future__ import annotations

import json


def _sample_value(field):
    if getattr(field, "example", None) is not None:
        return field.example
    if getattr(field, "default", None) is not None:
        return field.default
    if field.enum:
        return field.enum[0]
    type_name = field.type
    if type_name in ("integer", "number"):
        return 1 if type_name == "integer" else 1.0
    if type_name == "boolean":
        return True
    if type_name.startswith("array"):
        return []
    if type_name == "object":
        return {}
    fmt = getattr(field, "format", "")
    if fmt == "date-time":
        return "2026-01-01T00:00:00Z"
    if fmt == "date":
        return "2026-01-01"
    if fmt == "email":
        return "user@example.com"
    if fmt == "uuid":
        return "00000000-0000-4000-8000-000000000000"
    return f"<{field.name}>"


def _path_and_query(endpoint):
    path = endpoint.path
    query = []
    for param in endpoint.parameters:
        if param.location == "path":
            path = path.replace("{" + param.name + "}", str(_sample_value(param)))
        elif param.location == "query" and param.required:
            query.append(f"{param.name}={_sample_value(param)}")
    if query:
        path += "?" + "&".join(query)
    return path


def _body(endpoint):
    if endpoint.request_example is not None:
        return endpoint.request_example
    body = {}
    for field in endpoint.request_fields:
        if "." in field.name or "[" in field.name:
            continue
        if field.required:
            body[field.name] = _sample_value(field)
    return body or None


def _auth_headers(doc, endpoint):
    headers = []
    for name in endpoint.security:
        scheme = doc.auth_schemes.get(name, {})
        if scheme.get("type") == "apiKey" and scheme.get("name"):
            headers.append((scheme["name"], "<api-key>"))
        elif scheme.get("scheme", "").lower() == "basic":
            headers.append(("Authorization", "Basic <base64-credentials>"))
        else:
            headers.append(("Authorization", "Bearer <token>"))
    return headers


def make_snippets(doc, endpoint):
    base = (doc.base_url or "https://api.example.com").rstrip("/")
    url = base + _path_and_query(endpoint)
    headers = _auth_headers(doc, endpoint)
    body = _body(endpoint)
    if body is not None:
        headers = headers + [("Content-Type", "application/json")]

    curl_lines = [f"curl -X {endpoint.method} {url} \\"]
    for name, value in headers:
        curl_lines.append(f'  -H "{name}: {value}" \\')
    if body is not None:
        curl_lines.append(f"  -d '{json.dumps(body)}'")
    else:
        curl_lines[-1] = curl_lines[-1].rstrip(" \\")

    py_headers = {name: value for name, value in headers}
    py_lines = ["import requests", ""]
    if py_headers:
        py_lines.append(f"headers = {json.dumps(py_headers, indent=4)}")
    call = f'response = requests.{endpoint.method.lower()}("{url}"'
    if py_headers:
        call += ", headers=headers"
    if body is not None:
        call += f", json={json.dumps(body)}"
    call += ")"
    py_lines += [call, "response.raise_for_status()", "print(response.json())"]

    ts_init = [f'  method: "{endpoint.method}",']
    if headers:
        ts_init.append(f"  headers: {json.dumps(dict(headers))},")
    if body is not None:
        ts_init.append(f"  body: JSON.stringify({json.dumps(body)}),")
    ts_lines = [f'const response = await fetch("{url}", {{'] + ts_init + [
        "});", "if (!response.ok) throw new Error(String(response.status));",
        "const data = await response.json();"]

    return {
        "curl": "\n".join(curl_lines),
        "python": "\n".join(py_lines),
        "typescript": "\n".join(ts_lines),
    }
