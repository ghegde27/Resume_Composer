from datetime import date


def experience_dates(period):
    start, separator, end = period.partition(" – ")
    if not separator:
        if period.startswith("Until "):
            start, end = "", period.removeprefix("Until ")
        else:
            return "", "", period
    elif end == "Present":
        end = ""

    try:
        if start:
            date.fromisoformat(start)
        if end:
            date.fromisoformat(end)
    except ValueError:
        return "", "", period
    return start, end, ""
