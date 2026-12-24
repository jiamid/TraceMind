import re


def pg_text(value: str) -> str:
    """Keep the location of NUL visible in text that PostgreSQL cannot store verbatim."""
    return value.replace("\x00", "␀")


def pg_jsonb(encoded: str) -> str:
    """Sanitize serialized JSON without changing literal backslash-u text in logs or code."""
    if r"\u0000" not in encoded:
        return encoded
    # Consume escaped backslashes in pairs so only a real JSON NUL escape is replaced.
    return re.sub(r"\\\\|\\u0000", lambda m: "␀" if m[0] == r"\u0000" else m[0], encoded)
