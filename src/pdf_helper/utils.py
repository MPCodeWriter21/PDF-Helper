import re
from collections.abc import Collection

POSITION_TOKEN = r"(?:top|bottom|center|left|right|-?\d+(?:\.\d+)?%?)"
# Note: '-' is not a separator here. Dashes reach this pattern either as
# keyword/number separators (already turned into spaces above) or as protected
# negative signs, so '0 -5%' splits into '0' and '-5%' instead of '0' and '5%'.
POSITION_PATTERN = re.compile(f"^({POSITION_TOKEN})(?:\\s+({POSITION_TOKEN}))?$")


def _axis_value(
    value: str,
    page_size: float,
    box_size: float,
    axis: str,
) -> float:
    """Resolve a single axis token to a coordinate.

    Positive numbers count from the start edge; negative numbers count back from the end
    edge, so '-5%' sits 5% away from the far edge.
    """
    if value in ("center",):
        return (page_size - box_size) / 2
    if axis == "x":
        if value == "left":
            return 0.0
        if value == "right":
            return page_size - box_size
        if value in ("top", "bottom"):
            raise ValueError(f"Invalid x position: {value}")
    else:
        if value == "top":
            return 0.0
        if value == "bottom":
            return page_size - box_size
        if value in ("left", "right"):
            raise ValueError(f"Invalid y position: {value}")
    base = page_size - box_size
    if value.endswith("%"):
        percent = float(value[:-1]) / 100.0
        if not -1.0 <= percent <= 1.0:
            raise ValueError(f"Position percent out of range: {value}")
        if percent >= 0:
            return base * percent
        return base * (1.0 + percent)
    number = float(value)
    if number >= 0:
        return number
    return base + number


def parse_pages(pages: str) -> list[int | tuple[int, int]]:
    """Parses the pages string into a list of pages and page ranges.

    :param pages: The pages string. Items are separated by commas; a single
        number selects one page and `start:end` selects an inclusive range.
        Numbers are 1-based, and negatives count back from the last page,
        so '5:-2' means from page 5 to one page before the last. Ranges
        that touch negative numbers cannot be expanded without the page
        count and are returned as (start, end) tuples for
        `normalize_page_numbers` to expand later.
        Example: '1:5,7,9:11'
    :return: A list of 1-based page numbers and (start, end) range tuples.
        Example: [1, 2, 3, 4, 5, 7, 9, 10, 11]
    :raises ValueError: On invalid syntax, page 0 (pages are 1-indexed),
        or a reversed positive range.
    """
    result: list[int | tuple[int, int]] = []
    for part in pages.replace(" ", "").split(","):
        if re.fullmatch(r"[+-]?\d+", part):
            number = int(part)
            if number == 0:
                raise ValueError(f"Invalid page 0 in {pages!r}: pages are 1-indexed.")
            result.append(number)
            continue
        if ":" in part:
            bits = part.split(":")
            if len(bits) == 2 and bits[0] and bits[1]:
                try:
                    start, end = int(bits[0]), int(bits[1])
                except ValueError:
                    raise ValueError(f"Invalid pages string: {pages!r}") from None
                if start == 0 or end == 0:
                    raise ValueError(
                        f"Invalid page 0 in {pages!r}: pages are 1-indexed."
                    )
                if start > 0 and end > 0:
                    if start > end:
                        raise ValueError(f"Invalid range {part!r}: start is after end.")
                    result.extend(range(start, end + 1))
                else:
                    result.append((start, end))
                continue
        raise ValueError(f"Invalid pages string: {pages!r}")
    return result


def normalize_page_numbers(
    pages: Collection[int | tuple[int, int]], page_count: int
) -> list[int]:
    """Resolve negatives and expand deferred ranges against the page count.

    :param pages: Page numbers (negatives count back from the last page) and (start,
        end) range tuples from `parse_pages`.
    :param page_count: Total number of pages in the document.
    :return: Plain 1-based page numbers with negatives resolved and ranges expanded.
    :raises ValueError: If a range resolves backwards (start after end).
    """
    normalized: list[int] = []
    for page in pages:
        if isinstance(page, tuple):
            start, end = page
            start = start if start > 0 else page_count + start + 1
            end = end if end > 0 else page_count + end + 1
            if start > end:
                raise ValueError(
                    f"Invalid range ({page[0]}, {page[1]}): start resolves after end."
                )
            normalized.extend(range(start, end + 1))
        elif page >= 1:
            normalized.append(page)
        elif page == 0:
            # Leave for downstream validation (pages are 1-indexed).
            normalized.append(page)
        else:
            normalized.append(page_count + page + 1)
    return normalized


def parse_position(
    position: str,
    page_width: float,
    page_height: float,
    text_width: float,
    text_height: float,
) -> tuple[float, float]:
    """Parse position string into x and y coordinates.

    Positive numbers count from the start (top/left) edge; negative numbers count back
    from the end edge, so '0 -5%' means the left edge and 5% away from the bottom.

    :param position: Position string.
    :param page_width: Width of the page.
    :param page_height: Height of the page.
    :param text_width: Width of the text.
    :param text_height: Height of the text.
    :return: x and y coordinates.
    """
    position = position.lower().strip()
    # Hide negative numbers from the '-' separator handling below so '-5%'
    # keeps its minus while 'bottom-right' still splits into two keywords.
    position = re.sub(
        r"(^|\s)-(\d)",
        lambda match: match.group(1) + chr(0) + match.group(2),
        position,
    )
    if "-" in position and " " not in position.strip():
        parts = position.split("-")
        if len(parts) == 2:
            first, second = parts
            _vertical = {"top", "bottom"}
            _horizontal = {"left", "right", "center"}
            if first in _vertical and second in _horizontal:
                position = f"{second} {first}"
            elif first in _horizontal and second in _vertical:
                position = f"{first} {second}"
    position = position.replace("-", " ")
    position = re.sub(r"\s+", " ", position)
    position = position.replace(chr(0), "-")
    match = POSITION_PATTERN.match(position)
    if not match:
        raise ValueError(f"Invalid position string: {position}")

    x_value, y_value = match.groups()
    if y_value is None:
        value = x_value
        if value in ("center", "top", "bottom", "left", "right"):
            if value == "center":
                return (page_width - text_width) / 2, (page_height - text_height) / 2
            elif value == "top":
                return (page_width - text_width) / 2, 0.0
            elif value == "bottom":
                return (page_width - text_width) / 2, page_height - text_height
            elif value == "left":
                return 0.0, (page_height - text_height) / 2
            else:  # right
                return page_width - text_width, (page_height - text_height) / 2
        try:
            position_percent = value.endswith("%")
            if position_percent:
                percent = float(value[:-1]) / 100.0
                if not -1.0 <= percent <= 1.0:
                    raise ValueError(f"Position percent out of range: {value}")
            else:
                absolute = float(value)
        except ValueError as err:
            raise ValueError(f"Invalid position string: {position}") from err
        base_x, base_y = page_width - text_width, page_height - text_height
        if position_percent:
            if percent >= 0:
                return base_x * percent, base_y * percent
            return base_x * (1.0 + percent), base_y * (1.0 + percent)
        if absolute >= 0:
            return absolute, absolute
        return base_x + absolute, base_y + absolute

    x = _axis_value(x_value, page_width, text_width, "x")
    y = _axis_value(y_value, page_height, text_height, "y")
    return x, y
