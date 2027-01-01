from app.tracing.masking import mask_known_values, mask_text, mask_value


def test_masks_email_phone_bank_and_vat() -> None:
    raw = (
        "Write to billing@example.test or 01632 960111. "
        "Sort code 00-00-00 account 12345678 IBAN GB82WEST12345698765432 "
        "VAT GB123456789 postcode YO1 7HH. Contact Ms Jane Example."
    )
    masked = mask_text(raw)
    assert "billing@example.test" not in masked
    assert "01632 960111" not in masked
    assert "00-00-00" not in masked
    assert "12345678" not in masked
    assert "GB82WEST12345698765432" not in masked
    assert "GB123456789" not in masked
    assert "YO1 7HH" not in masked
    assert "Ms Jane Example" not in masked


def test_masks_sensitive_fields_by_name() -> None:
    masked = mask_value(
        {
            "supplier_name": "Northwind Sample Supplies Ltd",
            "supplier_address": "1 Sample Street, York, YO1 7HH",
            "invoice_id": "INV-1",
        }
    )
    assert masked["supplier_name"] == "[REDACTED]_SUPPLIER_NAME"
    assert masked["supplier_address"] == "[REDACTED]_SUPPLIER_ADDRESS"
    assert masked["invoice_id"] == "INV-1"


def test_masks_known_values_inside_prompt_text() -> None:
    payload = {
        "supplier_name": "Northwind Sample Supplies Ltd",
        "supplier_address": "1 Sample Street, York, YO1 7HH",
        "supplier_email": "billing@example.test",
    }
    prompt = (
        'Invoice: {"supplier_name": "Northwind Sample Supplies Ltd", '
        '"supplier_address": "1 Sample Street, York, YO1 7HH", '
        '"supplier_email": "billing@example.test"}'
    )
    masked = mask_known_values(prompt, payload)
    assert "Northwind Sample Supplies Ltd" not in masked
    assert "1 Sample Street" not in masked
    assert "billing@example.test" not in masked
    assert "[REDACTED]_SUPPLIER_NAME" in masked
    assert "[REDACTED]_SUPPLIER_ADDRESS" in masked
