from evals.prove_regression import main as prove_main
from evals.run_offline import main as eval_main


def test_offline_eval_gate_passes() -> None:
    assert eval_main() == 0


def test_worsened_version_fails_eval_gate() -> None:
    assert prove_main() == 0
