from src.evaluation.metrics import binary_metrics


def test_binary_metrics_counts_and_rates():
    m = binary_metrics([True, True, False, False, True], [True, False, True, False, True])
    assert (m["tp"], m["fp"], m["fn"], m["tn"]) == (2, 1, 1, 1)
    assert m["precision"] == 0.667 and m["recall"] == 0.667 and m["f1"] == 0.667
    assert m["false_acceptance_rate"] == 0.333 and m["false_rejection_rate"] == 0.5
    assert m["agreement"] == 0.6


def test_undefined_ratios_are_none():
    m = binary_metrics([False, False], [False, False])
    assert m["precision"] is None and m["recall"] is None and m["false_acceptance_rate"] is None
    assert m["false_rejection_rate"] == 0.0 and m["agreement"] == 1.0 and m["f1"] is None
    missed = binary_metrics([False, False], [True, False])     # a positive exists and none is caught
    assert missed["f1"] == 0.0 and missed["precision"] is None and missed["recall"] == 0.0
