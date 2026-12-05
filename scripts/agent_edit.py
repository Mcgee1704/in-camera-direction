"""Apply a provider-neutral source-time editorial plan."""

import math


def check_pinned_sources(plan, rows_by_file):
    choices = plan.get("choices")
    if not isinstance(choices, list):
        raise ValueError("Expected a list of editorial choices.")
    for index, choice in enumerate(choices, 1):
        if not isinstance(choice, dict) or "source_hash" not in choice:
            continue
        filename = choice.get("file")
        row = rows_by_file.get(filename) if isinstance(filename, str) else None
        if not row or not isinstance(row.get("sha256"), str) or choice["source_hash"] != row["sha256"]:
            raise ValueError(f"Editorial choice {index} source_hash does not match the footage: {filename}")


def apply_agent_plan(edit, rows, plan, fps):
    if (not isinstance(plan, dict) or type(plan.get("version")) is not int or plan["version"] != 1
            or plan.keys() - {"version", "summary", "choices"}):
        raise ValueError("Expected a version 1 agent editorial plan.")
    summary, choices = plan.get("summary"), plan.get("choices")
    if not isinstance(summary, str) or not summary.strip() or not isinstance(choices, list) or not choices:
        raise ValueError("An agent editorial plan needs a summary and at least one choice.")

    check_pinned_sources(plan, {row["file"]: row for row in rows.values()})
    by_file = {row["file"]: ident for ident, row in rows.items() if ident in edit["clips"]}
    output, audit = [], []
    for index, choice in enumerate(choices, 1):
        if (not isinstance(choice, dict) or not {"file", "start", "end", "reason"} <= choice.keys()
                or choice.keys() - {"file", "start", "end", "reason", "source_hash", "reframe", "match_action"}):
            raise ValueError(f"Editorial choice {index} needs a file, source times and reason.")
        filename, first, last, reason = (choice[key] for key in ("file", "start", "end", "reason"))
        if not isinstance(filename, str) or filename not in by_file:
            raise ValueError(f"Editorial choice {index} needs a source file from the footage inventory.")
        if (any(type(v) not in (int, float) or not math.isfinite(v) for v in (first, last))
                or not isinstance(reason, str) or not reason.strip()):
            raise ValueError(f"Editorial choice {index} has invalid source times or reason.")
        ident = by_file[filename]
        sources = [item for item in edit["segments"] if item["clip"] == ident]
        if not (sources and sources[0]["start"] <= first < last <= sources[-1]["end"] + 1e-6):
            raise ValueError(f"Editorial choice {index} falls outside its original source.")
        last = min(last, sources[-1]["end"])
        camera = choice.get("reframe")
        if "reframe" in choice and (not isinstance(camera, dict)
                                    or camera.keys() - {"yaw", "pitch", "roll", "hfov"}):
            raise ValueError(f"Editorial choice {index} needs static virtual-camera settings.")
        sync = None
        if "match_action" in choice:
            cue = choice["match_action"]
            if not output or output[-1]["clip"] == ident or not isinstance(cue, str) or not cue.strip():
                raise ValueError("Describe the same observed action at the cut between two camera sources.")
            sync = {"previous_clip": output[-1]["clip"], "previous_source_seconds": output[-1]["end"],
                    "source_seconds": first, "cue": cue.strip()}
        for source in sources:
            if source["end"] <= first or last <= source["start"]:
                continue
            start, end = max(first, source["start"]), min(last, source["end"])
            if end - start < 1 / fps - 1e-8:
                raise ValueError(f"Editorial choice {index} leaves less than a frame in a source segment.")
            views = [source.get("reframe", {}), *source.get("spherical_layout", {}).get("views", [])]
            if (start, end) != (source["start"], source["end"]) and camera is None and any(
                    view.get("keyframes") for view in views):
                raise ValueError(f"Editorial choice {index} cuts an animated view. Use its existing bounds or a static view.")
            segment = {**source, "start": start, "end": end,
                       "editorial": {"choice": index, "reason": reason.strip()}}
            if sync is not None:
                segment["editorial"]["sync"] = sync
                sync = None
            if camera is not None:
                if "reframe" not in source and "spherical_layout" not in source:
                    raise ValueError(f"Editorial choice {index} needs stitched 360 footage for a virtual camera.")
                segment.pop("spherical_layout", None)
                segment["editorial"]["camera_override"] = True
                segment["reframe"] = {**camera, "projection": "equirectangular"}
                segment["framing_diagnostics"] = {"layout": "single", "reason": reason.strip()}
            output.append(segment)
        audit.append({**choice, "clip": ident, "start": first, "end": last})

    active = {segment["clip"] for segment in output}
    clips = {ident: clip for ident, clip in edit["clips"].items() if ident in active}
    return {**edit, "clips": clips, "segments": output}, {
        "version": 1, "source": "agent_plan", "summary": summary.strip(), "selected": audit,
    }
