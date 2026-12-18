"""Reduce stored interaction text to safe follow-up topics locally."""

import re


TOPIC_PATTERNS = {
    "product information": r"\b(products?|information|details|catalogue|catalog)\b",
    "educational materials": r"\b(brochures?|materials?|leaflets?|guides?|pdfs?)\b",
    "questions and feedback": r"\b(questions?|feedback|concerns?|clarification)\b",
    "further discussion": r"\b(follow[- ]?ups?|meetings?|discussions?|appointments?|calls?)\b",
}


def followup_topics(summary: str | None, outcomes: str | None) -> list[str]:
    """Return only fixed labels, never excerpts from the interaction."""
    source = f"{summary or ''}\n{outcomes or ''}"
    topics = [
        topic for topic, pattern in TOPIC_PATTERNS.items()
        if re.search(pattern, source, flags=re.IGNORECASE)
    ]
    return topics or ["general follow-up"]
