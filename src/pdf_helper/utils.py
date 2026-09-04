import re

POSITION_PATTERN = re.compile(
    r"^(top|bottom|center|left|right|\d{1,3}%?|\d+(?:\.\d+)?)"
    r"(?:[\s\-]+(top|bottom|center|left|right|\d{1,3}%?|\d+(?:\.\d+)?))?$"
)


def _axis_value(
    value: str,
    page_size: float,
    box_size: float,
    axis: str,
) -> float:
    """Resolve a single axis token to a coordinate."""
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
    if value.endswith("%"):
        percent = float(value[:-1]) / 100.0
        if not 0.0 <= percent <= 1.0:
            raise ValueError(f"Position percent out of range: {value}")
        return (page_size - box_size) * percent
    return float(value)


def parse_pages(pages: str) -> list[int]:
    """Parses the pages string into a list of pages.

    :param pages: The pages string
        Example: '1-5,7,9-11'
    :return: A list of pages
        Example: [1, 2, 3, 4, 5, 7, 9, 10, 11]
    """
    pages_ = pages.replace(" ", "")
    pages_ = pages_.split(",")
    pages_ = [x.split("-") for x in pages_]
    pages_ = [x if len(x) == 1 else range(int(x[0]), int(x[1]) + 1) for x in pages_]
    pages_ = [int(x) for y in pages_ for x in y]
    return pages_


def parse_position(
    position: str,
    page_width: float,
    page_height: float,
    text_width: float,
    text_height: float,
) -> tuple[float, float]:
    """Parse position string into x and y coordinates.

    :param position: Position string.
    :param page_width: Width of the page.
    :param page_height: Height of the page.
    :param text_width: Width of the text.
    :param text_height: Height of the text.
    :return: x and y coordinates.
    """
    position = position.lower().strip()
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
                if not 0.0 <= percent <= 1.0:
                    raise ValueError(f"Position percent out of range: {value}")
            else:
                absolute = float(value)
        except ValueError as err:
            raise ValueError(f"Invalid position string: {position}") from err
        if position_percent:
            return (page_width - text_width) * percent, (
                page_height - text_height
            ) * percent
        return absolute, absolute

    x = _axis_value(x_value, page_width, text_width, "x")
    y = _axis_value(y_value, page_height, text_height, "y")
    return x, y
