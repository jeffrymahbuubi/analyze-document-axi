"""Pure geometry of drawn paths: rules, path boxes and clipping. No PDF library."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, cast


@dataclass(frozen=True)
class Rule:
    """A drawn straight line, horizontal (`y0 == y1`) or vertical (`x0 == x1`), in page points."""

    x0: float
    y0: float
    x1: float
    y1: float


# A drawn line is a rule when it is straight, axis-parallel, at least this long (pt) and at most
# this thick (pt); add-table-rulings, "Reader rule".
MIN_RULE_LENGTH = 8.0
MAX_RULE_THICKNESS = 2.0


Box = tuple[float, float, float, float]


def clip_box(box: Sequence[float], width: float, height: float) -> Box | None:
    """`box` clipped to the page and rounded to 1 decimal; None when it is inverted."""
    x0, y0 = max(float(box[0]), 0.0), max(float(box[1]), 0.0)
    x1, y1 = min(float(box[2]), width), min(float(box[3]), height)
    if x1 < x0 or y1 < y0:
        return None
    return (round(x0, 1), round(y0, 1), round(x1, 1), round(y1, 1))


def read_drawings(paths: Sequence[Mapping[str, Any]], width: float, height: float) -> list[Box]:
    """The box of every drawn path of an unrotated page, clipped, in drawing order."""
    boxes: list[Box] = []
    for path in paths:
        box = clip_box(cast(Sequence[float], path["rect"]), width, height)
        if box is not None:
            boxes.append(box)
    return boxes


def read_rules(paths: Sequence[Mapping[str, Any]], width: float, height: float) -> list[Rule]:
    """The straight, axis-parallel lines drawn on an unrotated page, in drawing order."""
    rules: list[Rule] = []
    for path in paths:
        stroked = "s" in str(path.get("type", ""))
        for item in cast(Sequence[Sequence[Any]], path.get("items", ())):
            for box in _candidate_boxes(item, stroked):
                rule = _as_rule(box, width, height)
                if rule is not None:
                    rules.append(rule)
    return rules


def _candidate_boxes(item: Sequence[Any], stroked: bool) -> list[Box]:
    kind = item[0]
    if kind == "l":
        (ax, ay), (bx, by) = item[1], item[2]
        return [(min(ax, bx), min(ay, by), max(ax, bx), max(ay, by))]
    if kind != "re":
        return []
    x0, y0, x1, y1 = (float(v) for v in item[1])
    x0, x1, y0, y1 = min(x0, x1), max(x0, x1), min(y0, y1), max(y0, y1)
    if min(x1 - x0, y1 - y0) <= MAX_RULE_THICKNESS:
        return [(x0, y0, x1, y1)]
    if stroked:
        return [(x0, y0, x1, y0), (x0, y1, x1, y1), (x0, y0, x0, y1), (x1, y0, x1, y1)]
    return []


def _as_rule(box: Box, width: float, height: float) -> Rule | None:
    x0, y0, x1, y1 = max(box[0], 0.0), max(box[1], 0.0), min(box[2], width), min(box[3], height)
    if x1 < x0 or y1 < y0:
        return None
    if y1 - y0 <= MAX_RULE_THICKNESS and x1 - x0 >= MIN_RULE_LENGTH:
        y = round((y0 + y1) / 2, 1)
        return Rule(round(x0, 1), y, round(x1, 1), y)
    if x1 - x0 <= MAX_RULE_THICKNESS and y1 - y0 >= MIN_RULE_LENGTH:
        x = round((x0 + x1) / 2, 1)
        return Rule(x, round(y0, 1), x, round(y1, 1))
    return None
