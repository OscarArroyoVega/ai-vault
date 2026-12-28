"""Pull the final number out of a completion."""
import re


def final_number(text: str) -> float | None:
    match = re.search(r"<answer>\s*(-?\d+(?:\.\d+)?)\s*</answer>", text)
    return float(match.group(1)) if match else None
