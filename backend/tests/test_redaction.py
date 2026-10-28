from backend.app.services.redaction import mask_phone, redact_args, redact_text

M = "•"


def test_mask_phone_matches_the_prd_example():
    assert mask_phone("01712345645") == f"01{M * 7}45"


def test_redact_text_catches_phones_in_ascii_bangla_and_with_country_code():
    assert redact_text("call 01712345645 please") == f"call 01{M * 7}45 please"
    assert redact_text("+8801712345645") == f"01{M * 7}45"
    out = redact_text("নম্বর ০১৭১২৩৪৫৬৪৫")
    assert "০১৭১২৩৪৫৬৪৫" not in out and out.startswith("নম্বর ০১")


def test_redact_text_masks_email_and_otp_but_not_order_ids():
    assert redact_text("mail rahim@example.com") == f"mail r{M * 3}@example.com"
    assert redact_text("code 482913") == f"code {M * 6}"
    assert redact_text("order DB-10234") == "order DB-10234"


def test_redact_args_hides_sensitive_values_entirely():
    out = redact_args({"order_id": "DB-10234", "phone_last4": "5645", "nested": {"code": "123456"}})
    assert out == {"order_id": "DB-10234", "phone_last4": M * 4, "nested": {"code": M * 6}}


def test_redact_args_handles_non_dict_payloads():
    assert redact_args(None) == {}
    assert redact_args([1, 2]) == {"_raw_type": "list"}
