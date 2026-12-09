"""Fast tests that need no network or model download."""

from misinfo_llm.data import Example, augment
from misinfo_llm.prompts import LABELS, MAX_EVIDENCE, clean_text, format_user_message
from misinfo_llm.retrieval import BM25Retriever


def test_clean_text_undoes_fever_tokens():
    assert clean_text("Jackie -LRB- 2016 film -RRB- , directed") == "Jackie (2016 film), directed"


def test_prompt_numbers_and_caps_evidence():
    msg = format_user_message("c", [f"s{i}" for i in range(10)])
    assert "[1] s0" in msg and f"[{MAX_EVIDENCE}]" in msg and f"[{MAX_EVIDENCE + 1}]" not in msg


def test_prompt_without_evidence_says_none():
    assert "(none provided)" in format_user_message("c", [])


def test_augment_adds_only_nei_copies():
    base = [Example(f"claim {i}", [f"ev {i}"], "SUPPORTED") for i in range(200)]
    out = augment(base, p_no_evidence=0.2, p_swap_evidence=0.2, seed=1)
    extra = [e for e in out if "+" in e.source or e.label != "SUPPORTED"]
    assert len(out) > len(base)
    assert all(e.label == "NOT_ENOUGH_INFO" for e in extra)
    for e in extra:
        assert e.evidence == [] or e.evidence != [f"ev {e.claim.split()[-1]}"]


def test_bm25_returns_relevant_sentence():
    r = BM25Retriever(["The Eiffel Tower is located in Paris, France. It was finished in 1889.",
                       "Berlin is the capital of Germany and its largest city."])
    assert "Eiffel" in r.search("Where is the Eiffel Tower?", k=1)[0]


def test_labels_are_stable():
    assert LABELS == ["SUPPORTED", "REFUTED", "NOT_ENOUGH_INFO"]
