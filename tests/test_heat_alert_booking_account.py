"""AMUL-131: a collar heat-alert call books on the account the animal is registered on.

The farmer on the ticket has three records in one society: 0500 (the society's
"sempal milk bafflo" sample-milk record), 1122 (the farmer, who owns the collar
animal) and 0060. The call's hint said to book on 1122, but the farmer context's
rule for several records in one village said "Use Farmer option 1", so the model
booked on 0500, and Amul Pashudhan showed the ticket under "sempal". In prod,
13 of 25 heat-alert bookings that had the animal's account went to another
record (11-09 to 12-08), all in the animal's own village.
"""
import asyncio
import os
from types import SimpleNamespace

os.environ.setdefault("OPENAI_API_KEY", "test-key")

import pytest

from agents.deps import FarmerAccount
from agents.voice.models.ai_call import AISpecies
from agents.voice.tools import ai_call as ai_mod
from app.services.heat_alert_call import owner_account
from app.turn.types import HeatAlertCall
from app.voice.agent_input import _heat_alert_hint

TECH_ID = "YWl0LXRlY2gtMDAwMDAwMQ=="
COW = AISpecies("cow")

SAMPLE, OWNER, OTHER = "0500", "1122", "0060"
ACCOUNTS = [FarmerAccount(union_code="2021", society_code="387", farmer_code=c) for c in (SAMPLE, OWNER, OTHER)]


def _call(union="2021", society="387", farmer=OWNER) -> HeatAlertCall:
    return HeatAlertCall(
        event_id="e1", alert_id="a1", animal_no="340146241457", tag_no="3",
        union_code=union, society_code=society, farmer_code=farmer,
    )


# ── the animal's account among the caller's own ──────────────────────────────

@pytest.mark.parametrize("union,society,farmer", [
    ("2021", "387", OWNER),
    ("2021", "0387", "1122"),     # Cowfit zero-pads codes PashuGPT does not
    (" 2021 ", "387", "01122"),
])
def test_owner_account_is_the_callers_record_in_their_code_format(union, society, farmer):
    owner = owner_account(_call(union, society, farmer), ACCOUNTS)
    assert (owner.union_code, owner.society_code, owner.farmer_code) == ("2021", "387", OWNER)


@pytest.mark.parametrize("call", [
    _call(farmer="9999"),                                    # not one of the caller's records
    _call(union="", society="", farmer=""),                  # the alert carried no account
])
def test_no_owner_account_when_the_call_has_none_of_the_callers(call):
    assert owner_account(call, ACCOUNTS) is None


# ── the hint names it as the account to book on ─────────────────────────────

def test_hint_names_the_owner_account_over_farmer_option_one():
    hint = _heat_alert_hint(_call(society="0387"), ACCOUNTS[1])
    assert "union 2021, society 387, farmer code 1122." in hint
    assert "book on it even where the farmer context says to use another Farmer option" in hint


def test_hint_without_an_owner_account_is_unchanged():
    hint = _heat_alert_hint(_call())
    assert "run the AI booking flow for union 2021, society 387, farmer code 1122. " in hint
    assert "another Farmer option" not in hint


# ── create_ai_call books on it ───────────────────────────────────────────────

async def _yes():
    return True


async def _no():
    return False


def _book(monkeypatch, farmer_code, society_code="387", owner=ACCOUNTS[1]):
    booked = []

    async def fake_book(union_code, society_code, farmer_code, user_id, species, session_id, tool_input, **kwargs):
        booked.append((union_code, society_code, farmer_code, tool_input["farmer_code"]))
        return "Artificial insemination call booked successfully via the Beckn network. Ticket: T1"

    monkeypatch.setattr(ai_mod, "_book_via_network", fake_book)
    deps = SimpleNamespace(
        session_id=None, ensure_in_scope=_yes, record_voice_booking_attempt=lambda: None,
        farmer_unions=["kaira"], superseded=_no, heat_alert_account=owner,
    )
    asyncio.run(ai_mod.create_ai_call(SimpleNamespace(deps=deps), "2021", society_code, farmer_code, TECH_ID, COW))
    return booked


@pytest.mark.parametrize("chosen", [SAMPLE, OTHER])
def test_a_record_in_the_animals_village_books_on_the_animals_account(monkeypatch, chosen):
    assert _book(monkeypatch, chosen) == [("2021", "387", OWNER, OWNER)]


def test_the_animals_own_account_books_as_chosen(monkeypatch):
    assert _book(monkeypatch, OWNER) == [("2021", "387", OWNER, OWNER)]


def test_a_call_that_is_not_a_heat_alert_books_as_chosen(monkeypatch):
    assert _book(monkeypatch, SAMPLE, owner=None) == [("2021", "387", SAMPLE, SAMPLE)]


def test_a_record_in_another_village_is_not_moved(monkeypatch):
    # Its technicians differ, so the chosen technician may not serve the animal's village.
    assert _book(monkeypatch, "0777", society_code="412") == [("2021", "412", "0777", "0777")]
