"""Regression examples for the evidence filter, not an accuracy benchmark."""
import pytest

from app.modules.interaction.sentiment import supported_sentiment


@pytest.mark.parametrize("quote,label,accepted", [
    ("Doctor ko product pasand nahi aaya.", "positive", False),
    ("Doctor ko product pasand nahi aaya.", "negative", True),
    ("Doctor was not happy.", "positive", False),
    ("Doctor was not happy.", "negative", True),
    ("Doctor liked it but was concerned about pricing.", "mixed", True),
    ("Doctor liked it but was concerned about pricing.", "positive", False),
    ("Dr. Kumar was neutral.", "neutral", True),
    ("Doctor requested samples.", "positive", False),
    ("Representative was happy.", "positive", False),
    ("Doctor was impressed.", "positive", True),
])
def test_feedback_evidence(quote, label, accepted):
    assert supported_sentiment(label, quote, [quote]) is accepted


def test_reject_partial_quote():
    assert not supported_sentiment("positive", "Doctor liked it", ["Doctor liked it but was concerned."])
