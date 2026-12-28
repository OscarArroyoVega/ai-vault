LABELS = ("billing", "bug", "other")


def parse_label(raw: str) -> str:
    """Unknown or malformed answers become 'other', which a person always reviews."""
    label = raw.strip().lower().rstrip(".")
    return label if label in LABELS else "other"
