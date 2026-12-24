"""Clean up Whisper output so silence/music doesn't produce fake subtitles."""
import re

# Whisper is known to invent these from silence, music or noise (subtitle credits and
# sign-offs from its training data).
# Credits/links are never real speech here, so a match anywhere drops the segment.
CREDIT_FRAGMENTS = ("amara.org", "untertitel", "subtitles by", "subtitled by", "www.", "http")
# Sign-offs are normal words inside real sentences, so only drop a segment that is JUST one.
STANDALONE_SIGNOFFS = {
    "thanks for watching", "thank you for watching", "thank you very much", "thank you",
    "thanks", "please subscribe", "see you next time", "see you in the next video", "bye", "bye bye",
}

NO_SPEECH_LIMIT = 0.6
LOW_CONFIDENCE_LOGPROB = -1.0
MIN_RMS = 0.003  # below this the chunk is effectively silence


def is_hallucination(text: str) -> bool:
    lowered = text.strip().lower()
    if any(fragment in lowered for fragment in CREDIT_FRAGMENTS):
        return True
    bare = re.sub(r"[^a-z ]", "", lowered).strip()
    return bare in STANDALONE_SIGNOFFS


def keep_segment(text: str, no_speech_prob: float, avg_logprob: float) -> bool:
    if not text.strip():
        return False
    if no_speech_prob > NO_SPEECH_LIMIT and avg_logprob < LOW_CONFIDENCE_LOGPROB:
        return False
    return not is_hallucination(text)


def join_segments(segments, prompt=None) -> str:
    """segments: iterable of objects with .text, .no_speech_prob, .avg_logprob."""
    parts = [
        s.text.strip()
        for s in segments
        if keep_segment(s.text, s.no_speech_prob, s.avg_logprob) and not echoes_prompt(s.text, prompt)
    ]
    return " ".join(parts).strip()


PROMPT_TAIL_CHARS = 200
MAX_GLOSSARY_TERMS = 50


def build_prompt(glossary_terms, previous_text):
    """Hint text for Whisper: names/terms to spell correctly + the previous subtitle for continuity."""
    parts = []
    terms = [t for t in glossary_terms if t][:MAX_GLOSSARY_TERMS]
    if terms:
        parts.append("Names and terms: " + ", ".join(terms) + ".")
    tail = (previous_text or "").strip()[-PROMPT_TAIL_CHARS:]
    if tail:
        parts.append(tail)
    return " ".join(parts) if parts else None


def _norm(text):
    return re.sub(r"[^a-z0-9 ]", "", text.lower()).strip()


def echoes_prompt(text, prompt):
    """Whisper sometimes repeats its hint back instead of the speech. Drop that."""
    if not prompt:
        return False
    t = _norm(text)
    return bool(t) and t in _norm(prompt)


def trim_cut_word(text):
    """A live preview is cut mid-word ("...play U-"). Drop that half-word so it doesn't flicker on screen."""
    trimmed = re.sub(r"\s*\S*-\s*$", "", text)
    return trimmed if trimmed else text.rstrip("- ")
