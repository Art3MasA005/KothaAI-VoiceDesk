from kb_eval import evaluate


def test_evaluate_finds_the_separating_threshold():
    titles = ["returns", "delivery"]
    docs = [[1.0, 0.0], [0.0, 1.0]]
    questions = [
        {"q": "a", "doc": "returns"},
        {"q": "b", "doc": "delivery"},
        {"q": "c", "doc": None},
    ]
    q_vecs = [[0.9, 0.1], [0.2, 0.9], [0.5, 0.5]]
    r = evaluate(docs, titles, questions, q_vecs)
    assert r["correct"] == 2 and r["n_in"] == 2
    assert r["lowest_in_scope"] < 1 and r["margin"] > 0
    assert r["highest_out_of_scope"] < r["threshold"] < r["lowest_in_scope"]


def test_evaluate_counts_a_wrong_top_document():
    r = evaluate([[1.0, 0.0], [0.0, 1.0]], ["a", "b"], [{"q": "x", "doc": "a"}], [[0.0, 1.0]])
    assert r["correct"] == 0
