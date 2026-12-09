from app.evaluation.metrics import answer_f1, evidence_in_chunk, hit_rate, mrr, relevance_flags
from app.evaluation.report import summarize
from app.llm.adapter import count_tokens
from app.rag.chunking import chunk_text
from app.rag.retrieval import Hit, _tsquery, rrf_fuse


def test_evidence_matches_despite_formatting_and_boundaries():
    chunk = "Intro.\n\nA Pod is granted a term to **terminate** gracefully,\nwhich defaults to 30 seconds. More text."
    assert evidence_in_chunk("A Pod is granted a term to terminate gracefully, which defaults to 30 seconds.", chunk)
    # Cut by a chunk boundary: most of the quote is still there.
    assert evidence_in_chunk("granted a term to terminate gracefully, which defaults to 30 seconds and then", chunk)
    assert not evidence_in_chunk("Deployments default to 25% max surge", chunk)


def test_retrieval_metrics():
    flags = relevance_flags("the answer is here", ["nothing", "noise", "yes the answer is here"])
    assert flags == [False, False, True]
    assert hit_rate(flags) == 1.0
    assert abs(mrr(flags) - 1 / 3) < 1e-9
    assert hit_rate([False, False]) == 0.0 and mrr([False]) == 0.0
    assert hit_rate(None) is None


def test_answer_f1():
    assert answer_f1("30 seconds", "The default is 30 seconds") > 0.5
    assert answer_f1("blue", "red") == 0.0
    assert answer_f1(None, "x") is None


def test_chunks_respect_size_and_overlap():
    text = "\n\n".join(f"Paragraph {i}. " + "word " * 60 for i in range(40))
    chunks = chunk_text(text, 256, 100, title="Doc")
    assert len(chunks) > 5
    assert all(c.n_tokens <= 256 for c in chunks)
    assert all(c.text.startswith("Doc\n\n") for c in chunks)
    # Overlap: the last paragraph of a chunk starts the next one.
    last_para = chunks[0].text.split("\n\n")[-1]
    assert chunks[1].text.split("\n\n")[1] == last_para


def test_big_tables_are_split_with_their_header():
    rows = "\n".join(f"| row {i} | " + "value " * 20 + "|" for i in range(60))
    table = "| name | value |\n| --- | --- |\n" + rows
    chunks = chunk_text(table, 200, 0)
    assert len(chunks) > 2
    assert all(c.text.startswith("| name | value |") for c in chunks)
    assert all(count_tokens(c.text) <= 200 for c in chunks)


def test_rrf_and_tsquery():
    a = [Hit("1", "d", "x", 0.9), Hit("2", "d", "y", 0.8)]
    b = [Hit("2", "d", "y", 3.0), Hit("3", "d", "z", 2.0)]
    fused = rrf_fuse(a, b, limit=3)
    assert [h.chunk_id for h in fused][0] == "2"  # in both lists
    assert _tsquery("What is the default backoffLimit of a Job?") == "backofflimit | default | is | job | of | the | what"


def test_summary_ranks_and_backs_claims_with_questions():
    results = []
    for i in range(10):
        results.append({"setup_id": "s1", "test_case_id": f"q{i}", "scores": {"hit_rate": 1.0, "mrr": 1.0},
                        "latency_ms": 100, "retrieval_ms": 50, "cost_usd": 0.001})
        results.append({"setup_id": "s2", "test_case_id": f"q{i}", "scores": {"hit_rate": float(i % 2), "mrr": 0.5 * (i % 2)},
                        "latency_ms": 20, "retrieval_ms": 10, "cost_usd": 0.0})
    setups = {"s1": {"name": "Good", "config": {}}, "s2": {"name": "Cheap", "config": {}}}
    s = summarize(results, setups, usd_to_inr=84)
    assert [x["name"] for x in s["setups"]] == ["Good", "Cheap"]
    assert s["recommended_setup_id"] == "s1"
    ins = s["insights"][0]
    assert "higher than Cheap" in ins["text"] and "slower" in ins["text"] and "₹" in ins["text"]
    assert len(ins["examples_better"]) == 3
