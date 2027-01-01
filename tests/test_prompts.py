from app.prompts import load_prompt


def test_example_prompt_loads() -> None:
    text = load_prompt("chat_system", 1)
    assert "untrusted" in text.lower()
    assert "secret" in text.lower()


def test_invoice_prompt_loads() -> None:
    text = load_prompt("invoice_cost_code", 1)
    assert "cost_code" in text
    assert "untrusted" in text.lower()
