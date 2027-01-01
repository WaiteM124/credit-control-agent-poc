from app.prompts import load_prompt


def test_example_prompt_loads() -> None:
    text = load_prompt("chat_system", 1)
    assert "untrusted" in text.lower()
    assert "secret" in text.lower()


def test_credit_control_prompt_loads() -> None:
    text = load_prompt("credit_control_agent", 1)
    assert "credit" in text.lower() or "chaser" in text.lower()
    assert "tool" in text.lower()
