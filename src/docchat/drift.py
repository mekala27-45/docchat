from __future__ import annotations

from .models import DriftChange

_WIDENING = {("integer", "number"), ("integer", "string"), ("number", "string"), ("boolean", "string")}


def _type_change(old, new):
    if old == new:
        return None
    if (old, new) in _WIDENING:
        return "minor"
    return "breaking"


def compare(old, new):
    """Grade drift between two spec versions. Worst grade is the verdict."""
    changes = []
    old_map = {ep.key: ep for ep in old.endpoints}
    new_map = {ep.key: ep for ep in new.endpoints}

    for key in sorted(old_map.keys() - new_map.keys()):
        changes.append(DriftChange("endpoint_removed", "breaking", key,
                                   f"{key} existed in {old.version or 'the old version'} and is gone"))
    for key in sorted(new_map.keys() - old_map.keys()):
        changes.append(DriftChange("endpoint_added", "minor", key, f"{key} is new"))

    for key in sorted(old_map.keys() & new_map.keys()):
        before, after = old_map[key], new_map[key]
        if not before.deprecated and after.deprecated:
            changes.append(DriftChange("deprecated", "major", key, f"{key} is now deprecated"))
        if set(before.security) != set(after.security):
            severity = "breaking" if set(after.security) - set(before.security) else "major"
            changes.append(DriftChange(
                "auth_changed", severity, key,
                f"authentication changed from {', '.join(before.security) or 'none'} "
                f"to {', '.join(after.security) or 'none'}"))
        old_params = {p.name: p for p in before.parameters}
        new_params = {p.name: p for p in after.parameters}
        for name in sorted(old_params.keys() - new_params.keys()):
            changes.append(DriftChange("parameter_removed", "breaking", key,
                                       f"parameter {name} was removed"))
        for name in sorted(new_params.keys() - old_params.keys()):
            param = new_params[name]
            severity = "breaking" if param.required else "minor"
            kind = "required_parameter_added" if param.required else "parameter_added"
            changes.append(DriftChange(kind, severity, key,
                                       f"{'required' if param.required else 'optional'} parameter {name} was added"))
        for name in sorted(old_params.keys() & new_params.keys()):
            o, n = old_params[name], new_params[name]
            severity = _type_change(o.type, n.type)
            if severity:
                changes.append(DriftChange("parameter_type_changed", severity, key,
                                           f"parameter {name} changed type from {o.type} to {n.type}"))
            if not o.required and n.required:
                changes.append(DriftChange("parameter_now_required", "breaking", key,
                                           f"parameter {name} became required"))
            removed_enum = set(map(str, o.enum)) - set(map(str, n.enum))
            if removed_enum and o.enum:
                changes.append(DriftChange("enum_value_removed", "breaking", key,
                                           f"parameter {name} lost enum values {', '.join(sorted(removed_enum))}"))

        old_fields = {f.name: f for f in before.request_fields}
        new_fields = {f.name: f for f in after.request_fields}
        for name in sorted(old_fields.keys() - new_fields.keys()):
            changes.append(DriftChange("request_field_removed", "major", key,
                                       f"request field {name} was removed"))
        for name in sorted(new_fields.keys() - old_fields.keys()):
            field = new_fields[name]
            severity = "breaking" if field.required else "minor"
            kind = "required_request_field_added" if field.required else "request_field_added"
            changes.append(DriftChange(kind, severity, key,
                                       f"{'required' if field.required else 'optional'} request field {name} was added"))
        for name in sorted(old_fields.keys() & new_fields.keys()):
            o, n = old_fields[name], new_fields[name]
            severity = _type_change(o.type, n.type)
            if severity:
                changes.append(DriftChange("request_field_type_changed", severity, key,
                                           f"request field {name} changed type from {o.type} to {n.type}"))
            if not o.required and n.required:
                changes.append(DriftChange("request_field_now_required", "breaking", key,
                                           f"request field {name} became required"))

        old_status = {r.status: r for r in before.responses}
        new_status = {r.status: r for r in after.responses}
        for status in sorted(old_status.keys() - new_status.keys()):
            severity = "breaking" if status.startswith("2") else "major"
            changes.append(DriftChange("response_removed", severity, key,
                                       f"response {status} was removed"))
        for status in sorted(new_status.keys() - old_status.keys()):
            changes.append(DriftChange("response_added", "minor", key,
                                       f"response {status} was added"))
        for status in sorted(old_status.keys() & new_status.keys()):
            o_fields = {f.name: f for f in old_status[status].fields}
            n_fields = {f.name: f for f in new_status[status].fields}
            for name in sorted(o_fields.keys() - n_fields.keys()):
                changes.append(DriftChange("response_field_removed", "breaking", key,
                                           f"response {status} field {name} was removed"))
            for name in sorted(n_fields.keys() - o_fields.keys()):
                changes.append(DriftChange("response_field_added", "minor", key,
                                           f"response {status} field {name} was added"))
            for name in sorted(o_fields.keys() & n_fields.keys()):
                severity = _type_change(o_fields[name].type, n_fields[name].type)
                if severity:
                    changes.append(DriftChange("response_field_type_changed", severity, key,
                                               f"response {status} field {name} changed type "
                                               f"from {o_fields[name].type} to {n_fields[name].type}"))

    order = {"breaking": 0, "major": 1, "minor": 2}
    changes.sort(key=lambda c: (order[c.severity], c.endpoint, c.kind, c.detail))
    return changes


def verdict(changes):
    if any(c.severity == "breaking" for c in changes):
        return "breaking"
    if any(c.severity == "major" for c in changes):
        return "major"
    if changes:
        return "minor"
    return "stable"
