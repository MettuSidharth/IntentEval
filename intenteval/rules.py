"""Two deterministic offline intent extractors and a transactional state guard.

Patterns operate only on the supplied utterance and current state, never labels.
This is an educational, narrow grammar, not an LLM or complete NLP solution.
"""
from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation
from typing import Any

from .core import validate_changes

MAX_BUDGET = 1_000_000
# Indian and Western grouping, possible decimal plus k suffix.
AMOUNT = re.compile(r"(?<![\w.-])(-?\d[\d,]*(?:\.\d+)?)(?:\s*(k)\b)?", re.I)
TERMINAL = re.compile(r"[.!?;]\s*$")
# Conservative grammar guards; the rule engine must never silently convert a
# foreign currency into INR or treat a negated action as an ordinary command.
NON_INR = re.compile(r"[$€£¥]|\b(?:usd|eur|gbp|jpy|cad|aud|aed|sgd|cny|dollars?|euros?|pounds?|yen)\b", re.I)
NEGATED_UPDATE = re.compile(r"\b(?:do not|don['’]t|never|not to)\s+(?:want\s+to\s+)?(?:raise|lower|increase|decrease|reduce|change|update|set|add|bump|cut|cap)\b", re.I)
NEGATED_PREFERENCE = re.compile(r"\b(?:do not|don['’]t|never)\s+(?:prefer|want)\b", re.I)
# Explicit other-person ownership cannot authorize mutations of this customer.
# Match ownership of the budget itself, not merely a gift recipient.
OTHER_BUDGET_OWNER = re.compile(
    r"\b(?:his|her|their|someone else['’]s|"
    r"my (?:friend|brother|sister|mother|father|mom|dad|partner|spouse|wife|husband|"
    r"parent|son|daughter|cousin|colleague|roommate|customer|client)['’]s)"
    r"\s+(?:budget|spending limit|limit|cap)\b", re.I
)
COMMA_AMOUNT = re.compile(r"\d+(?:,\d+)+")
VALID_GROUPS = re.compile(r"(?:\d{1,3}(?:,\d{3})+|\d{1,2}(?:,\d{2})*,\d{3})\Z")


def change(field: str, op: str, value: Any) -> dict:
    return {"field": field, "operation": op, "value": value}


def response(changes: list[dict], decision: str | None = None) -> dict:
    return {"decision": decision or ("apply" if changes else "no_change"), "changes": changes}


def amounts(text: str) -> list[int]:
    out = []
    for match in AMOUNT.finditer(text):
        try:
            num = Decimal(match.group(1).replace(",", "")) * (1000 if match.group(2) else 1)
        except InvalidOperation:
            continue
        # Budget contract does not accept fractional rupees.
        if num == num.to_integral_value() and abs(num) <= 10**12:
            out.append(int(num))
    return out


def simple(utterance: str, before: dict) -> dict:
    """Naive keyword baseline: first value and absolute budget, no context safety."""
    text = utterance.casefold()
    nums = amounts(text)
    out = []
    if nums and nums[0] > 0 and any(word in text for word in ("budget", "limit", "cap", "rupee", "rs", "price", "₹", "cost")):
        out.append(change("budget", "set", nums[0]))
    pref = re.search(r"(?:i prefer|i want|remove|drop)\s+([^.!?;,]+)", text)
    if pref:
        out.append(change("preference", "set", pref.group(1).strip()))
    usage = re.search(r"(?:use it for)\s+([^.!?;,]+)", text)
    if usage:
        out.append(change("usage", "set", usage.group(1).strip()))
    return response(out)


def state_guard(before: dict, payload: dict) -> tuple[dict, str | None]:
    """Validate all operations and return a copied state; reject atomically."""
    operations, error = validate_changes(payload)
    if error:
        return dict(before), error
    state = dict(before)
    for field, (op, value) in operations.items():
        if field == "budget":
            if op in ("increase_by", "decrease_by"):
                old = state.get("budget")
                if type(old) is not int or not 1 <= old <= MAX_BUDGET:
                    return dict(before), "relative budget change requires a confirmed base"
                value = old + (value if op == "increase_by" else -value)
            if not 1 <= value <= MAX_BUDGET:
                return dict(before), "resulting budget outside demo safety range"
            if op == "tentative":
                state["tentative_budget"] = value
            else:
                state["budget"] = value
                state.pop("tentative_budget", None)
        elif field == "preference" and op == "remove":
            old = state.get("preference")
            if not isinstance(old, str) or " ".join(old.split()).casefold() != value:
                return dict(before), "removal target does not match confirmed preference"
            state.pop("preference")
        else:
            state[field] = value
    return state, None


def guarded(utterance: str, before: dict) -> dict:
    """Recognize revisions, explicit uncertainty, requests and unsupported changes.

    Abstentions are first-class: do not hide them as empty no-op predictions.
    """
    text = " ".join(utterance.casefold().split())
    nums = amounts(text)
    clear = response([], "clarify")
    nochange = response([])
    # Explicit cancellation and denial take precedence over earlier candidate values.
    if any(x in text for x in ("never mind", "forget that", "cancel that", "don't change", "do not change", "keep it unchanged", " వద్దు", "change mat karo", "అలాగే ఉంచు")):
        return nochange

    if NEGATED_UPDATE.search(text):
        return nochange
    if NEGATED_PREFERENCE.search(text):
        # A denial may mean withdrawal but the requested operation is unclear.
        return clear

    # Pure information requests do not mutate state. But explicit commands
    # such as "can you raise" still count as changes.
    inquiry = bool(re.search(r"(?:what|how much|does|is it|do you|can i|would it|compare)", text))
    explicit_verb = bool(re.search(r"\b(?:set|raise|lower|increase|decrease|reduce|remove|drop|prefer|cap)\b", text))
    if inquiry and not explicit_verb:
        return nochange

    budget_topic = any(x in text for x in ("budget", "limit", "cap", "max", "rupee", "₹", "rs ", "బడ్జెట్", "खर्च", "budget ko"))
    if budget_topic and (nums or AMOUNT.search(text)):
        # Another person's budget, even alongside "my budget", is ambiguous
        # in this single-customer state contract. Hold the whole request.
        if OTHER_BUDGET_OWNER.search(text):
            return clear
        if NON_INR.search(text) or any(not VALID_GROUPS.fullmatch(m.group()) for m in COMMA_AMOUNT.finditer(text)):
            return clear
        # A number negated after another number is not a safe replacement.
        # Explicit revisions such as "not 30k, actually 40k" remain handled below.
        if re.search(r"\d(?:k)?\s*,?\s+(?:and\s+)?not\s+(?:inr\s+|rs\.?\s*|₹\s*)?\d", text):
            return clear
    # Choose the last budget amount only when an explicit revision cue resolves an old value.
    correction = bool(re.search(r"\b(?:actually|instead|correction|rather|sorry|not)\b|కాదు|नहीं", text))
    uncertain = bool(re.search(r"\b(?:maybe|perhaps|possibly|might|not decided|not sure|thinking|could)\b|కావచ్చు|शायद", text))
    ambiguous = bool(re.search(r"\b(?:or|either|somewhere between|between)\b|या|లేదా", text))
    relative_up = bool(re.search(r"\b(?:raise|increase|add|bump|more|extra)\b|పెంచు|badhao|बढ़ा", text))
    relative_down = bool(re.search(r"\b(?:lower|decrease|reduce|less|cut)\b|తగ్గించు|ghatao|घटा", text))
    if inquiry and budget_topic and not relative_up and not relative_down and not any(
        x in text for x in ("set my", "set the", "change my", "make my", "cap my")
    ):
        return nochange
    out = []
    if budget_topic and (nums or relative_up or relative_down or AMOUNT.search(text)):
        if (ambiguous and len(nums) >= 2) or relative_up and relative_down:
            return clear
        if not nums or any(n <= 0 for n in nums):
            return clear
        if len(nums) > 1 and not correction:
            return clear
        if uncertain:
            if relative_up or relative_down:
                return clear
            op = "tentative"
        elif relative_up and not re.search(r"\bto\s+(?:inr\s+|rs\.?\s*|₹\s*)?\d", text):
            op = "increase_by"
        elif relative_down and not re.search(r"\bto\s+(?:inr\s+|rs\.?\s*|₹\s*)?\d", text):
            op = "decrease_by"
        else:
            op = "set"
        # Mere mentions of budget, with no clear amount/action, are not commitments.
        out.append(change("budget", op, nums[-1]))
    # Limited phrase grammar; no guessing preferences from arbitrary product nouns.
    pref = re.search(r"(?:\bi (?:now )?prefer|\bprefer|\b(?:remove|drop|ditch))\s+([^.!?;,]+)", text)
    if pref:
        value = pref.group(1).strip()
        value = re.split(r"\s+(?:and|but)\s+(?:use|i need|set|budget|prefer|remove)", value, maxsplit=1)[0]
        op = "remove" if re.search(r"\b(?:remove|drop|ditch)\b", pref.group(0)) else "set"
        if value in {"it", "that", "that one", "this", "this one"} and op == "remove":
            return clear
        if " or " in value or value in {"remove", "drop", "ditch"}:
            return clear
        out.append(change("preference", op, value))
    use = re.search(r"(?:use it for|i need it for|for my)\s+([^.!?;,]+)", text)
    if use:
        value = re.split(r"\s+and\s+(?:i |prefer|budget|set)", use.group(1), maxsplit=1)[0].strip()
        out.append(change("usage", "set", value))
    proposal = response(out)
    _, reason = state_guard(before, proposal)
    return clear if reason else proposal
