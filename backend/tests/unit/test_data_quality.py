from app.services.data_quality import classify_data_sources


def test_classifies_empty_simulated_actual_and_mixed_records() -> None:
    assert classify_data_sources([]) == "no_data"
    assert classify_data_sources([True, True]) == "simulated"
    assert classify_data_sources([False, False]) == "actual"
    assert classify_data_sources([True, False]) == "mixed"
