"""A streamed reply gets the same protected-output fixes as the whole reply.

The stream holds back the last 80 characters and re-applies the rules to them on
every chunk. The buffer's edges are not the reply's edges, so a rule with a
lookaround misfired there:
- at the end, a lookahead passed before the next chunk arrived (રામેશ|્વર was
  shortened, અમુલ|ભાઈ became the brand, Bengali অমূল|্য (priceless) became the brand);
- at the start, the character just sent was out of sight (અ|કુદરતી સાઇલેજ, unnatural,
  became the supplier's name).
The review of #702 found the same kind of edge bug: a cut inside "https://"
doubled the scheme.
"""
import os

os.environ.setdefault("OPENAI_API_KEY", "test-key")

import pytest

from app.services.translation import (
    _apply_protected_output,
    _buffered_protected_stream,
    _protected_output_triggers,
)

SRC = ("Rameshbhai Rameshwar Sarlaben, Kheda District Central Co-Operative Bank, "
       "Natural Silage and Amul.")
PAD = {"gu": "આ વાત સાચી છે. ", "bn": "এই কথা সত্যি। ", "hi": "यह बात सही है। ", "pa": "ਇਹ ਗੱਲ ਸਹੀ ਹੈ। "}


async def _stream(chunks, lang):
    async def gen():
        for c in chunks:
            yield c

    triggers = _protected_output_triggers(SRC, lang)
    return "".join([c async for c in _buffered_protected_stream(gen(), triggers)])


@pytest.mark.asyncio
@pytest.mark.parametrize("lang,chunks,said", [
    ("gu", ["રામેશ", "્વર મંદિર ગામની નજીક છે."], "રામેશ્વર મંદિર ગામની નજીક છે."),
    ("gu", ["ટેકનિશિયન રામેશ", "વર પટેલ કાલે આવશે."], "ટેકનિશિયન રામેશવર પટેલ કાલે આવશે."),
    ("gu", ["અમુલ", "ભાઈ પટેલ કાલે આવશે."], "અમુલભાઈ પટેલ કાલે આવશે."),
    ("bn", ["অমূল", "্য সহায়তা পেয়েছি।"], "অমূল্য সহায়তা পেয়েছি।"),
    ("bn", ["অমূল", "ক ভয় পাবেন না।"], "অমূলক ভয় পাবেন না।"),
    # Still fixed when split: the lookahead sees a letter that lets it through.
    ("gu", ["રામેશ", "ભાઈ પટેલ કાલે આવશે."], "રમેશભાઈ પટેલ કાલે આવશે."),
    ("gu", ["અમુલ", " પાવર ડેન આપો."], "અમૂલ પાવર ડેન આપો."),
], ids=["rameshwar", "rameshwar-plain", "amulbhai", "bn-priceless", "bn-baseless",
        "rameshbhai-fixed", "amul-brand-fixed"])
async def test_a_lookahead_waits_for_the_next_chunk(lang, chunks, said):
    assert await _stream(chunks, lang) == said


@pytest.mark.asyncio
async def test_a_lookbehind_sees_the_character_already_sent():
    # The 80-character cut falls right after અ, so અ is sent before the rest arrives.
    lead = "આ વાત સાચી છે. " * 5
    text = lead + "અકુદરતી સાઇલેજ " + "આ વાત સાચી છે. " * 6
    cut = len(lead) + 1 + 80
    assert await _stream([text[:cut], text[cut:]], "gu") == text


SAMPLES = [
    ("gu", "રામેશભાઈ પટેલ"),
    ("gu", "રામેશ્વર મંદિર"),
    ("gu", "રામેશવર પટેલ"),
    ("gu", "અમુલ પાવર ડેન"),
    ("gu", "અમુલભાઈ પટેલ"),
    ("gu", "ખેડા જિલ્લા કેન્દ્રીય સહકારી બેંક લિમિટેડ"),
    ("gu", "સર્લાબેન"),
    ("gu", "કુદરતી સિલેજ"),
    ("gu", "અકુદરતી સાઇલેજ"),
    ("bn", "অমূল ফিড"),
    ("bn", "অমূলের ফিড"),
    ("bn", "অমূল্য সহায়তা"),
    ("bn", "অমূলক ভয়"),
    ("bn", "সারলাবেন"),
    ("hi", "सारलाबेन"),
    ("pa", "ਸਾਰਲਾਬੇਨ"),
]


@pytest.mark.asyncio
@pytest.mark.parametrize("lang,sample", SAMPLES, ids=[f"{l}-{i}" for i, (l, _) in enumerate(SAMPLES)])
async def test_streaming_matches_the_whole_reply_at_every_chunk_size(lang, sample):
    triggers = _protected_output_triggers(SRC, lang)
    for lead in (0, 23, 95):
        text = (PAD[lang] * 8)[:lead] + sample + " " + PAD[lang] * 7
        whole = _apply_protected_output(text, triggers)
        for size in range(1, 31):
            chunks = [text[i:i + size] for i in range(0, len(text), size)]
            assert await _stream(chunks, lang) == whole, (lead, size)
