import random

from pnl.indian import (amount_in_words, format_inr, gstin_checksum, gstin_valid, int_in_words,
                        make_gstin)


def test_format_inr_grouping():
    assert format_inr(1234567.5) == "12,34,567.50"
    assert format_inr(999) == "999.00"
    assert format_inr(1000) == "1,000.00"
    assert format_inr(100000) == "1,00,000.00"
    assert format_inr(123456789012) == "1,23,45,67,89,012.00"
    assert format_inr(-50000, symbol=True) == "-₹50,000.00"


def test_words_indian_system():
    assert int_in_words(1234567) == "Twelve Lakh Thirty Four Thousand Five Hundred Sixty Seven"
    assert int_in_words(10000000) == "One Crore"
    assert int_in_words(105) == "One Hundred Five"
    assert amount_in_words(1234567.5) == (
        "Rupees Twelve Lakh Thirty Four Thousand Five Hundred Sixty Seven and Fifty Paise Only")
    assert amount_in_words(2500) == "Rupees Two Thousand Five Hundred Only"


def test_gstin_known_example():
    # Publicly documented example GSTIN format with a valid checksum.
    assert gstin_checksum("27AAPFU0939F1Z") == "V"
    assert gstin_valid("27AAPFU0939F1ZV")
    assert not gstin_valid("27AAPFU0939F1ZW")


def test_generated_gstins_valid():
    rng = random.Random(7)
    for _ in range(500):
        assert gstin_valid(make_gstin(rng))
