import re

MARKDOWN_PUNCTUATION = re.compile(r"([\\`*_{}\[\]<>()#+!|])")


def inline_text(text: str, *, markdown: bool) -> str:
    if not markdown:
        return text
    # Keep untrusted content on its own inline line. A client-supplied newline
    # must not create an HTML block, link definition, heading, or code fence.
    text = " ".join(text.splitlines()).replace("&", "&amp;")
    return MARKDOWN_PUNCTUATION.sub(r"\\\1", text)
