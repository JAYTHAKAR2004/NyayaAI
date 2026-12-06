"""Context-aware nested clause hierarchy parser for Indian legal provisions."""

from __future__ import annotations

import re
from typing import Any

from .models import ClauseNode

# Matches clause markers at line start or right after heading delimiter (— / .- / –)
# Supports optional footnote/bracket prefixes like 1[(1A), 3[(2), 2[(a), [(f)
CLAUSE_MARKER_RE = re.compile(
    r"(?:(?<=^)|(?<=[—–\n])|(?<=\.-)|(?<=[—–\-\s]))"
    r"(?P<indent>[ \t]*)"
    r"(?P<prefix>(?:(?:\d+\s*)?[\*†]*\s*\[)+)?"
    r"\((?P<marker>[1-9]\d?[A-Z]?|[a-z]{1,2}|[ivxlcdm]{1,5}|[A-Z])\)"
    r"(?=[ \t\n\r[—–\-A-Za-z0-9“\"'(])",
    re.MULTILINE,
)

PROVISO_OR_EXPLANATION_RE = re.compile(
    r"(?m)^(?P<indent>[ \t]*)(?P<prefix>(?:(?:\d+\s*)?[\*†]*\s*\[)+)?"
    r"(?P<kind>Provided\s+(?:further\s+|also\s+)?that|Explanation(?:\s+\d+)?\.?[—–\-]?)"
    r"(?=\s|[,:;—–\-])"
)

ROMAN_LOWER = {
    "i", "ii", "iii", "iv", "v", "vi", "vii", "viii", "ix", "x", "xi", "xii",
}
ALPHA_PREDECESSOR = {"i": "h", "v": "u", "x": "w"}


def _is_valid_clause_position(text: str, match: re.Match[str]) -> bool:
    """Filter out inline cross-references like 'clause (1) of article 13'."""
    start = match.start()
    if start == 0:
        return True

    before = text[:start]
    last_nl = before.rfind("\n")
    line_before = before[last_nl + 1 :] if last_nl != -1 else before

    # Allow at start of line (only whitespace/brackets/footnote digits before match)
    if not line_before.strip(" \t[]0123456789*†"):
        return True

    # Allow immediately after heading delimiter (e.g. "21A. Title.—(1) ..." or "Title.-(1)")
    trimmed = line_before.rstrip()
    if trimmed.endswith(("—", "–", ".-")):
        return True

    return False


def _disambiguate_marker(
    marker: str,
    last_level1_alpha: str | None,
    stack: list[tuple[int, dict[str, Any]]],
    upcoming_markers: list[str],
) -> tuple[int, str, bool, str]:
    """Classify marker into (level, node_type, ambiguous, reason)."""
    m = marker.strip()

    # Numeric clause: (1), (2), (1A), (2B)
    if re.match(r"^\d+[A-Z]?$", m):
        return 0, "clause", False, ""

    # Multi-letter lowercase: Roman (ii, iii, iv, vi...) vs double-letter (aa, bb)
    if len(m) > 1 and m.islower():
        if m in ROMAN_LOWER:
            return 2, "sub_sub_clause", False, ""
        return 1, "sub_clause", False, ""

    # Single uppercase (A), (B)
    if len(m) == 1 and m.isupper():
        return 3, "sub_sub_clause", False, ""

    # Single lowercase (a..z) — check ambiguous Roman overlap (i, v, x)
    if len(m) == 1 and m.islower():
        if m in ALPHA_PREDECESSOR:
            expected_prev = ALPHA_PREDECESSOR[m]
            has_alpha_pred = last_level1_alpha == expected_prev
            has_roman_successor = (
                (m == "i" and "ii" in upcoming_markers[:4])
                or (m == "v" and "vi" in upcoming_markers[:4])
                or (m == "x" and "xi" in upcoming_markers[:4])
            )
            in_sub_clause = any(lvl == 1 for lvl, _ in stack)

            if has_alpha_pred and not has_roman_successor:
                return 1, "sub_clause", False, ""
            if has_roman_successor or (in_sub_clause and not has_alpha_pred):
                return 2, "sub_sub_clause", False, ""

            # Genuinely ambiguous (no clear predecessor or Roman successor)
            default_lvl = 2 if in_sub_clause else 1
            default_type = "sub_sub_clause" if in_sub_clause else "sub_clause"
            return (
                default_lvl,
                default_type,
                True,
                f"Ambiguous marker '({m})' without clear sibling sequence",
            )

        return 1, "sub_clause", False, ""

    return 0, "clause", True, f"Unrecognized clause marker '({m})'"


def parse_clause_hierarchy(text: str) -> tuple[list[ClauseNode], list[dict[str, Any]]]:
    """Parse nested clauses, sub-clauses, provisos, and explanations from Article text."""
    if not text or not text.strip():
        return [], []

    raw_events: list[dict[str, Any]] = []

    for match in CLAUSE_MARKER_RE.finditer(text):
        if not _is_valid_clause_position(text, match):
            continue
        token_start = (
            match.start("prefix")
            if match.group("prefix")
            else match.start("marker") - 1
        )
        raw_events.append(
            {
                "kind": "marker",
                "pos": token_start,
                "end": match.end(),
                "marker": match.group("marker"),
                "indent": len((match.group("indent") or "").expandtabs(4)),
            }
        )

    for match in PROVISO_OR_EXPLANATION_RE.finditer(text):
        token_start = (
            match.start("prefix") if match.group("prefix") else match.start("kind")
        )
        kind_str = match.group("kind")
        is_expl = kind_str.lower().startswith("explanation")
        raw_events.append(
            {
                "kind": "explanation" if is_expl else "proviso",
                "pos": token_start,
                "end": match.end(),
                "marker": kind_str.rstrip(".—–- "),
                "indent": len((match.group("indent") or "").expandtabs(4)),
            }
        )

    if not raw_events:
        return [], []

    # Sort and deduplicate overlapping matches
    raw_events.sort(key=lambda ev: ev["pos"])
    events: list[dict[str, Any]] = []
    for ev in raw_events:
        if events and ev["pos"] < events[-1]["end"]:
            continue
        events.append(ev)

    marker_sequence = [ev["marker"] for ev in events if ev["kind"] == "marker"]
    marker_cursor = 0

    root_children: list[ClauseNode] = []
    # Stack entries: (level, node_dict_or_ClauseNode)
    stack: list[tuple[int, ClauseNode | None]] = [(-1, None)]
    last_level1_alpha: str | None = None
    ambiguous_clauses: list[dict[str, Any]] = []
    proviso_counter = 0
    expl_counter = 0

    for idx, ev in enumerate(events):
        next_pos = events[idx + 1]["pos"] if idx + 1 < len(events) else len(text)
        node_text = text[ev["pos"] : next_pos].strip()

        if ev["kind"] == "marker":
            marker = ev["marker"]
            upcoming: list[str] = []
            for um in marker_sequence[marker_cursor + 1 :]:
                if re.match(r"^\d+[A-Z]?$", um):
                    break
                upcoming.append(um)
            marker_cursor += 1

            level, node_type, is_ambig, ambig_reason = _disambiguate_marker(
                marker=marker,
                last_level1_alpha=last_level1_alpha,
                stack=stack,
                upcoming_markers=upcoming,
            )
            if level == 0:
                last_level1_alpha = None
            elif level == 1 and marker.islower():
                last_level1_alpha = marker

            clause_id = f"({marker})"
        else:
            # Proviso or Explanation attaches under the current active clause/sub-clause
            parent_lvl = stack[-1][0] if stack[-1][1] is not None else -1
            level = max(1, parent_lvl + 1)
            node_type = ev["kind"]
            is_ambig = False
            ambig_reason = ""
            if node_type == "proviso":
                proviso_counter += 1
                clause_id = f"Proviso_{proviso_counter}"
            else:
                expl_counter += 1
                clause_id = f"Explanation_{expl_counter}"

        while stack and stack[-1][0] >= level:
            stack.pop()
        if not stack:
            stack = [(-1, None)]

        parent_node = stack[-1][1]
        path = f"{parent_node.path}/{clause_id}" if parent_node else clause_id

        node = ClauseNode(
            clause_id=clause_id,
            path=path,
            level=level,
            node_type=node_type,  # type: ignore[arg-type]
            text=node_text,
            start_offset=ev["pos"],
            end_offset=next_pos,
            ambiguous_marker=is_ambig,
            ambiguity_reason=ambig_reason,
        )

        if parent_node is None:
            root_children.append(node)
        else:
            parent_node.children.append(node)

        if ev["kind"] == "marker":
            stack.append((level, node))

        if is_ambig:
            ambiguous_clauses.append(
                {
                    "clause_id": clause_id,
                    "path": path,
                    "reason": ambig_reason,
                    "snippet": node_text[:120],
                }
            )

    return root_children, ambiguous_clauses


def collect_clause_paths(nodes: list[ClauseNode]) -> list[str]:
    """Flatten nested ClauseNodes into ordered hierarchical paths."""
    paths: list[str] = []
    for node in nodes:
        paths.append(node.path)
        paths.extend(collect_clause_paths(node.children))
    return paths
