"""Python reference for the word rules of the native library."""

import re
import sys
import unicodedata


def normalize_for_comparison(text: str) -> str:
    """Fold case, accents and spacing with Python's own Unicode rules.

    Parameters: text - any text.
    Returns: the folded text on one line.
    """
    print("text=<private>", file=sys.stderr)
    plain = "".join(char for char in unicodedata.normalize("NFKD", text) if not unicodedata.combining(char))
    result = " ".join(plain.casefold().split())
    print("result=<private>", file=sys.stderr)
    return result


def tokens(text: str) -> list[str]:
    """List the words of a text.

    Parameters: text - any text.
    Returns: the folded words in order.
    """
    print("text=<private>", file=sys.stderr)
    result = re.findall(r"\w+", normalize_for_comparison(text), re.UNICODE)
    print(f"words={len(result)}", file=sys.stderr)
    return result
