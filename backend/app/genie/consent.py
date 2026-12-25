"""Decides whether a message is a clear yes. Used to unlock place_order, so doubt means no."""

YES_WORDS = {
    "yes", "y", "yeah", "yep", "yup", "ok", "okay", "sure", "confirm", "confirmed", "agree", "agreed",
    "ahead", "proceed", "place", "haan", "han", "ha", "haa", "theek", "thik", "bilkul",
    "हाँ", "हां", "ठीक",
}  # fmt: skip

# Words that may come along with a yes but do not mean yes on their own.
FILLER_WORDS = {
    "please", "pls", "go", "it", "the", "order", "this", "that", "that's", "thats", "right", "is", "i", "do",
    "now", "thanks", "thank", "you", "ji", "hai", "kar", "karo", "do", "de", "dijiye", "जी", "है", "कर", "दो", "ऑर्डर",
}  # fmt: skip


def is_yes(text: str) -> bool:
    """True only if every word is a yes word or harmless filler, with at least one yes.

    "yes but make it two" is not a yes: the unknown words mean the user wants something else.
    """
    text = text.lower().replace("’", "'").replace("👍", " yes ").replace(",", " ")
    words = [word.strip(".!") for word in text.split()]
    words = [word for word in words if word]
    return any(word in YES_WORDS for word in words) and all(
        word in YES_WORDS or word in FILLER_WORDS for word in words
    )
