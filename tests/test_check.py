from pnl.check import check, parse_number

M = {"answer_type": "money", "answer": "1553488.00", "tol": 0.005, "options": None}


def test_money_formats():
    for ok in ["1553488", "15,53,488.00", "₹15,53,488.00", "Rs. 1,553,488.00", "15.53488 lakh",
               "The grand total is 15,53,488.00"]:
        assert check(M, ok), ok
    for bad in ["1553489", "155348.80", "15,53,48.8", "not present", ""]:
        assert not check(M, bad), bad


def test_negative_and_parentheses():
    assert parse_number("(1,250.00)") == -1250
    assert parse_number("-12.5%") == -12.5


def test_absent():
    t = {"answer_type": "absent", "answer": "not present", "tol": 0, "options": None}
    assert check(t, "Not present.")
    assert check(t, "This information is not shown in the image.")
    assert not check(t, "27AAPFU0939F1ZV")


def test_answerable_refusal_is_wrong():
    assert not check({"answer_type": "yesno", "answer": "no", "tol": 0, "options": None}, "not present")


def test_date_and_dmy_swap():
    t = {"answer_type": "date", "answer": "2026-05-04", "tol": 0, "options": None}
    assert check(t, "04/05/2026") and check(t, "4 May 2026") and check(t, "May 4, 2026")
    assert not check(t, "05/04/2026")  # Indian documents are day-first
    assert check(t, "04052026")  # cheque date boxes read as one digit string
    assert not check(t, "05042026")


def test_choice_nested_options():
    t = {"answer_type": "choice", "answer": "Q1 FY25", "tol": 0, "options": ["Q1 FY25", "Q1 FY26", "Q2 FY25"]}
    assert check(t, "Q1 FY25")
    assert not check(t, "Q1 FY26")
    assert not check(t, "Q1 FY25 or Q2 FY25")  # hedging between options is wrong
