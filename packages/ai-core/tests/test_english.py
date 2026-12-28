"""Everything that ai-core reads by plain rules, in English."""
import json
import re
from datetime import date
from pathlib import Path

import pytest

from ai_core import answer, dates, files, periods, pii, regulation, sensitivity, textindex, verify, words_en

TODAY = date(2026, 12, 14)          # a Monday; the business year begins in April


# ---------------------------------------------------------------- personal data
@pytest.mark.parametrize("text", [
    "Please ask Daniel Marsh about it", "Dear Ms Whitfield,", "Hi Tom,", "Contact: Priya Nair", "Name: Whitfield, Karen", "Kind regards,\nOwen", "Dr Patel will call", "Mrs O'Neill",
    "01632 960 145", "(01632) 960145", "020 7946 0123", "+44 7700 900123", "07700 900123", "(212) 555-0123", "212-555-0123", "+1 212 555 0123",
    "14 Mill Lane, Ashford", "Flat 3, 27 Harbour Street", "AB12 3CD", "Springfield, IL 62704", "Date of birth: 14/03/1985", "born on 3 May 1990", "born before 3 May 1990", "14 March 1985", "March 14, 1985", "DOB 1985-03-14",
    "QQ 12 34 56 C", "SSN 123-45-6789", "Employee ID: 1002345", "NHS number 943 476 5919", "karen@example.com"])
def test_personal_data_is_found_and_masked(text):
    assert pii.find_spans(text), text
    assert pii.find_spans(pii.mask(text).masked_text) == []


@pytest.mark.parametrize("text", [
    "Mark Invoice 14 as paid", "a Grace Period of 30 days", "Will Meeting Room 3 be free?", "The Head of Sales approves it", "Dear Team,", "Dear Sir or Madam,", "Hello everyone",
    "invoice INV-2026-0145", "a total of £1,240.00", "room 210", "from 10-12 May", "version 2.1", "14 December 2026", "2026-12-14", "14/12/2026", "Kind regards,\nThe IT team",
    "300 forms at £1.50 each", "Sales in April and May rose by 12%", "The company was founded on 3 May 1985", "the policy issued on 1 April 2010", "effective from 01/04/2009", "If the day is before 4 January 2011, VAT is 17.5%", "not after 31 March 2009", "extension 210", "Section 7.2 of the Travel Policy", "The Victoria Station office", "Order number 45120", "Staff costs 2025-04-30", "Staff handbook 2026 version 3", "Q3 2026", "Thank you for your help"])
def test_ordinary_english_is_left_alone(text):
    assert pii.find_spans(text) == [], text


def test_the_placeholder_is_in_the_language_of_the_text():
    assert pii.mask("Please call Daniel Marsh on 01632 960 145.").masked_text == "Please call [name] on [phone]."
    assert pii.mask("Unit 4, 12 Mill Lane, Ashcombe ZZ99 1AB").masked_text == "[address] [postcode]"
    assert pii.mask("高橋様に電話してください").masked_text == "［氏名］様に電話してください"


@pytest.mark.parametrize("text,secret", [
    ("password: Winter2026", True), ("The password is hunter22", True), ("PIN: 4821", True), ("api key = sk-abcdefghijklmnopqrstu", True), ("token: 9f8e7d6c5b", True),
    ("Passwords must have at least 12 characters.", False), ("Password: at least 12 characters", False), ("The password is 12 characters long", False), ("Never share your password", False), ("Change your password every 90 days", False)])
def test_password_rules_are_no_passwords(text, secret):
    assert bool(sensitivity.secrets_in(text)) == secret


@pytest.mark.parametrize("text,level", [
    ("What is the weather today?", "public"), ("How do I write a polite e-mail?", "public"), ("Write an invoice reminder to a customer", "internal"), ("Summarise the minutes of the sales meeting", "internal"),
    ("Commercial in confidence", "confidential"), ("The contract value is £50,000", "confidential"), ("Karen's salary", "confidential"), ("Expenses are paid with your salary on the 25th", "internal"),
    ("the planned acquisition of a competitor", "confidential"), ("Do not forward this", "confidential"), ("a breach of this policy can lead to disciplinary action", "internal")])
def test_levels(text, level):
    assert sensitivity.classify(text)["level"] == level


# ---------------------------------------------------------------- dates and periods
@pytest.mark.parametrize("text,day", [
    ("1 April 2026", "2026-04-01"), ("1st April 2026", "2026-04-01"), ("April 1, 2026", "2026-04-01"), ("Wed 1 Apr 2026", "2026-04-01"), ("01/04/2026", "2026-04-01"), ("12/25/2026", "2026-12-25"),
    ("25.12.26", "2026-12-25"), ("14-Dec-26", "2026-12-14"), ("December 2026", "2026-12-01"), ("14 Dec 2026 10:30", "2026-12-14"), ("14/12/2026 9:05 AM", "2026-12-14"), ("31/02/2026", None), ("3 people", None), ("may 2026", None)])
def test_dates(text, day):
    assert dates.day(text) == day


def test_the_order_of_day_and_month_can_be_told():
    assert (dates.day("04/05/2026"), dates.day("04/05/2026", day_first=False)) == ("2026-05-04", "2026-04-05")
    assert dates.day("3 Nov", 2026) == dates.day("Nov 3", 2026) == "2026-11-03"
    assert [m.group() for m in re.finditer(dates.ANY, "from 1 April 2026 to March 31, 2027 or 01/04/2027")] == ["1 April 2026", "March 31, 2027", "01/04/2027"]


PERIODS = """Sales last month|2026-11-01 2026-12-01
Sales in November|2026-11-01 2026-12-01
Sales in March|2026-03-01 2026-04-01
How did sales in November 2025 look?|2025-11-01 2025-12-01
Sales by branch in the last 3 months|2026-10-01 2027-01-01
Sales for the past six months|2026-07-01 2027-01-01
Revenue this financial year|2026-04-01 2027-04-01
Revenue last financial year|2025-04-01 2026-04-01
Q3 sales|2026-10-01 2027-01-01
sales in Q1 2026|2026-04-01 2026-07-01
second quarter of FY2025|2025-07-01 2025-10-01
first half of this financial year|2026-04-01 2026-10-01
H1 FY2026/27 results|2026-04-01 2026-10-01
Sales in 2025/26|2025-04-01 2026-04-01
Sales in 2025|2025-01-01 2026-01-01
Sales in 2024 and 2025|2024-01-01 2026-01-01
Sales from October to December|2026-10-01 2027-01-01
Oct-Dec 2025 sales|2025-10-01 2026-01-01
Sales between September and November|2026-09-01 2026-12-01
Sales since October|2026-10-01 2026-12-15
year to date sales|2026-01-01 2026-12-15
Sales from 3 to 10 November|2026-11-03 2026-11-11
Sales between 25 November and 5 December|2026-11-25 2026-12-06
November 3 to November 10, 2025|2025-11-03 2025-11-11
Sales on 1 December|2026-12-01 2026-12-02
Orders on December 1st|2026-12-01 2026-12-02
Sales yesterday|2026-12-13 2026-12-14
Sales last week|2026-12-07 2026-12-14
Sales this week|2026-12-14 2026-12-21
Sales this year|2026-01-01 2027-01-01
Sales last year|2025-01-01 2026-01-01
last quarter's sales|2026-07-01 2026-10-01
this quarter|2026-10-01 2027-01-01
sales in October and November|2026-10-01 2026-12-01
sales in early December|2026-12-01 2026-12-11
end of last month|2026-11-21 2026-12-01
the last 30 days|2026-11-15 2026-12-15
last November|2026-11-01 2026-12-01
last December|2025-12-01 2026-01-01
sales in November last year|2025-11-01 2025-12-01
Sales in November compared with the same month last year|2026-11-01 2026-12-01 prev_year
Sales last month vs the previous month|2026-11-01 2026-12-01 previous
November sales year on year|2026-11-01 2026-12-01 prev_year
Is November up on last year?|2026-11-01 2026-12-01 prev_year
Which branch may I visit?|None
Top 10 customers|None
How much over 2000 pounds?|None
Orders over £2,000|None
Sales by product|None
May sales|2026-05-01 2026-06-01
What are the sales in May?|2026-05-01 2026-06-01
2026-11 sales|2026-11-01 2026-12-01
2026-11-03 to 2026-11-10|2026-11-03 2026-11-11
sales in the first half of November|2026-11-01 2026-11-16
the last half year|2026-04-01 2026-10-01
sales over the last year|2026-01-01 2027-01-01
sales in 2026|2026-01-01 2027-01-01
Orders since beginning of October|2026-10-01 2026-12-15
Sales from Q1 to Q3|2026-04-01 2027-01-01
Sales in Q1 and Q2|2026-04-01 2026-10-01
The first six months of 2026|2026-01-01 2026-07-01
First nine months of the financial year|2026-04-01 2027-01-01
Orders w/c 7 December|2026-12-07 2026-12-14
Orders in the week commencing 7 December|2026-12-07 2026-12-14
Sales in the week of 30 November|2026-11-30 2026-12-07
Orders in the week ending 13 December|2026-12-07 2026-12-14
Orders per week from 1 October|2026-10-01 2026-12-15
Sales over the past fortnight|2026-12-01 2026-12-15
Sales over the summer|2026-06-01 2026-09-01
Sales since last April|2026-04-01 2026-12-15
Sales from July onwards|2026-07-01 2026-12-15
Sales between April and now|2026-04-01 2026-12-15
Sales to the end of November|2026-04-01 2026-12-01
The 12 months to November|2025-12-01 2026-12-01
Sales in Nov '25|2025-11-01 2025-12-01
Sales in 11/2026|2026-11-01 2026-12-01
Quarter to date|2026-10-01 2026-12-15
This financial year so far|2026-04-01 2026-12-15
The last two financial years|2025-04-01 2027-04-01
Sales for 25/26|2025-04-01 2026-04-01
Last year's Q1|2025-04-01 2025-07-01
The last three full months|2026-09-01 2026-12-01
Orders last Friday|2026-12-11 2026-12-12
Orders on Friday 4 December|2026-12-04 2026-12-05
Sales since the summer|2026-06-01 2026-12-15
The first two weeks of November|2026-11-01 2026-11-15
The last week of November|2026-11-24 2026-12-01
October, November and December|2026-10-01 2027-01-01
Last month but one|2026-10-01 2026-11-01
Sales last month against the one before|2026-11-01 2026-12-01 previous
The last 30 days compared with the 30 days before|2026-11-15 2026-12-15 previous
Sales in the last three months against the three before|2026-10-01 2027-01-01 previous
Sales in November on the year before|2026-11-01 2026-12-01 prev_year
Sales in November compared with this time last year|2026-11-01 2026-12-01 prev_year
Sales in November v last year|2026-11-01 2026-12-01 prev_year
Orders on 1, 2 and 3 December|2026-12-01 2026-12-04
Spring water sales|None
Paper towels 3,000 at 24.60|None
Sales up to 5 people|None"""


@pytest.mark.parametrize("row", PERIODS.split("\n"))
def test_periods(row):
    question, want = row.rsplit("|", 1)
    found, compare = periods.find(question, TODAY, 4), periods.compare_in(question)[0]
    assert (" ".join(filter(None, (found["start"], found["end"], compare))) if found else "None") == want
    assert not found or found["words"] in question


@pytest.mark.parametrize("text,code", [("Date,Net amount\n01/11/2026,£1,284.00\n", "cp1252"), ("Hollowbrook Café – “hot cups” at £5", "cp1252"), ("Hôtel,£5", "cp1252"), ("£5 café", "utf-8"), ("日付,店,金額\n2026/11/1,東京,900", "cp932"),
                                       ("日,店,額\n1,東,900", "cp932"), ("ﾄｳｷｮｳ,1", "cp932"), ("Date,Amount", "ascii")])
def test_text_files_of_a_british_and_of_a_japanese_pc(text, code):
    assert files.decode(text.encode(code)) == text


# ---------------------------------------------------------------- regulations
POLICY = """# Travel and Expenses Policy v5

| Document no. | HR-012 | Version | 5 |
|---|---|---|---|
| Owner | HR and Finance | Effective from | 1 April 2026 |
| Audience | All staff | Next review | 1 April 2027 |

## 1. Purpose
This policy sets out what the company pays when staff travel for work.

## 7. Accommodation
7.1 Hotel costs are paid back up to £130 a night in London and £95 elsewhere.
7.2 If no room can be found within the limit, the line manager may approve up to £160.
(a) Ask before you book.
7.3 Breakfast
Breakfast is paid back up to £12.
"""
SECURITY = """Information Security Policy
Owner: IT
Issued: 3 March 2025
Classification: Confidential
Visible to: Finance and IT only

Section 1 - Passwords
Passwords must have at least 12 characters. See Section 4 of the IT guide.
Section 2 - Devices
1. Lock the screen.
2. Report a lost laptop within 24 hours.
"""


def test_a_policy_is_read():
    d = regulation.parse(POLICY)
    assert (d["title"], d["number"], d["owner"], d["version"], d["effective"], d["review"], d["scope"], d["warnings"]) == \
        ("Travel and Expenses Policy", "HR-012", "HR and Finance", "5", "2026-04-01", "2027-04-01", None, [])
    assert [regulation.label(c) for c in d["clauses"]] == ["1 Purpose", "7.1 (Accommodation)", "7.2 (Accommodation)", "7.3 Breakfast"]
    assert d["clauses"][2]["text"].endswith("up to £160.\n(a) Ask before you book.") and d["clauses"][3]["text"] == "Breakfast is paid back up to £12."


def test_named_sections_and_who_may_read():
    d = regulation.parse(SECURITY)
    assert (d["scope"], d["level"], d["effective"]) == (["Finance", "IT"], "confidential", "2025-03-03")
    assert [regulation.label(c) for c in d["clauses"]] == ["Section 1: Passwords", "Section 2: Devices"] and "Section 4 of the IT guide" in d["clauses"][0]["text"]
    assert d["clauses"][1]["text"].count("\n") == 1


@pytest.mark.parametrize("said,scope", [("All staff", None), ("Everyone", None), ("Finance and IT only", ["Finance", "IT"]), ("All staff in the Sales department", ["Sales"]), ("All staff who drive a company van", []), ("Staff with customer contact", [])])
def test_who_may_read_is_never_guessed(said, scope):
    """"All staff who drive a van" must not become the name of a department (then nobody could read it), and not everybody either."""
    assert regulation.parse(f"Van Policy\nOwner: Fleet\nEffective from: 1 April 2026\nAudience: {said}\n\n1. Purpose\n1.1 This policy is about vans.\n")["scope"] == scope


def test_headings_that_are_questions_or_have_a_verb():
    """British guides head their sections "Who pays" and "If you cannot answer". They must not end up in the text of the clause before."""
    d = regulation.parse("Purchasing Guide\nOwner: Finance\nEffective from: 1 April 2026\n\n1. Purpose\n1.1 This guide is for all staff.\n2. Who can approve a purchase\n2.1 Your line manager can approve up to £500.\n"
                         "2.2 If nobody is there\nAsk Finance.\n## 3. What you must not buy\n3.1 Gift cards must not be bought.\n4. Company sick pay\n4.1 Who pays?\nThe company pays.\n4.2 Staff pay nothing.\n5. Checking that everyone is safe\n5.1 Answer the message.\n")
    assert [regulation.label(c) for c in d["clauses"]] == ["1.1 (Purpose)", "2.1 (Who can approve a purchase)", "2.2 If nobody is there", "3.1 (What you must not buy)", "4.1 Who pays?", "4.2 (Company sick pay)", "5.1 (Checking that everyone is safe)"]
    assert [c["text"] for c in d["clauses"]][:2] == ["This guide is for all staff.", "Your line manager can approve up to £500."]


@pytest.mark.parametrize("title,base,rank", [
    ("Travel policy v5 (draft)", "Travel policy", 3), ("Travel Policy - 5th edition", "Travel Policy", 3), ("Remote working policy (from April 2027)", "Remote working policy", 3),
    ("Travel_and_Expenses_Policy_2026", "Travel_and_Expenses_Policy", 3), ("Password standard", "Password standard", 2), ("Partners' meeting 24 Nov 2026", "Partners' meeting", 0), ("Rev 3 checklist", "Rev 3 checklist", 1), ("Expenses policy: a short guide", "Expenses policy: a short guide", 1), ("Price list", "Price list", 0)])
def test_titles(title, base, rank):
    assert (regulation.base_title(title), regulation.rank(title)) == (base, rank)


# ---------------------------------------------------------------- checking answers
SOURCE = ["Travel Policy 7.1\nHotel costs are paid back up to £130 a night in London and £95 elsewhere. Claims must be sent within two weeks. Receipts are required.",
          "IT Policy 3\nStaff may work from home up to three days a week. The turnover was £1.5 million."]


@pytest.mark.parametrize("text", [
    "The limit is £130 a night in London and £95 elsewhere [1].", "You can claim up to £95 per night outside London [1]. Send the claim within 2 weeks [1].", "Claims have to be sent within two weeks [1].",
    "Working from home is allowed for up to 3 days a week [2].", "The turnover was £1,500,000 [2].", "The limit is £95 a night [1]. The sources disagree on the specific amount for Leeds [1][2]."])
def test_a_right_answer_passes(text):
    assert verify.check_answer(text, SOURCE, "How much is a hotel?")["ok"], verify.check_answer(text, SOURCE)


@pytest.mark.parametrize("text,why", [
    ("The limit is £150 a night [1].", "unknown_numbers"), ("Claims must be sent within five days [1].", "unknown_numbers"), ("The limit is £130 [3].", "invalid_citations"),
    ("The canteen offers vegetarian dishes and fresh fruit every morning [1].", "unsupported"), ("You do not need a manager's signature for flights to Paris [1].", "unsupported"), ("The turnover was £15 million [2].", "unknown_numbers")])
def test_a_wrong_answer_is_marked(text, why):
    got = verify.check_answer(text, SOURCE)
    assert got[why] and not got["ok"]


def test_the_laptop_s_microphone_is_the_microphone_of_the_laptop():
    assert verify.support_en("Do not use the laptop's microphone", "Choose the headset, not the microphone in the laptop. Use the headset.") == 1.0


POLICY_SOURCES = ["You can work from home once you have been with the company for one year.", "There are five ratings: A, B, C, D and E. No more than 30% of a department may be rated A or B.",
                  "Do not lift more than 25 kg on your own. Use a trolley or ask a colleague.", "Taxis are only paid for when there is no public transport or after 10 pm.", "The offices close between Christmas and New Year. Three days of your holiday are set aside for this.", "For meetings of company staff only, the limit is £8 a head."]


@pytest.mark.parametrize("question,text,right", [
    ("Was I allowed to yet?", "You were not allowed to work from home because you had not been with the company for one year [1].", True), ("Can I give everybody in my team a B?", "No, you cannot give everyone in your team a B rating because no more than 30% of a department may be rated A or B [2].", True),
    ("how heavy a box can I lift by myself", "You may lift a box weighing up to 25 kg on your own [3].", True), ("Can I take a cab?", "You can take a cab because it is after 10 pm [4].", True),
    ("Just us for lunch, what is the budget per person?", "The budget is £8 per person [6].", True),
    ("What happens to them in January?", "The remaining day is lost because only three days are reserved for that period [5].", False), ("Can I bring my dog?", "Dogs are welcome in the warehouse on Fridays and in the canteen [3].", False)])
def test_answers_in_other_words_pass_and_invented_ones_do_not(question, text, right):
    """Found in the answers of a real model to 150 questions about British policies: right answers were rejected for words such as "because" and "everyone"."""
    assert verify.check_answer(text, POLICY_SOURCES, question)["ok"] == right, verify.check_answer(text, POLICY_SOURCES, question)


def test_a_quote_may_differ_only_in_its_marks():
    assert verify.quote_exists("the manager’s approval – in writing", "Ask for the manager's approval - in writing.") and not verify.quote_exists("the manager's oral approval", "Ask for the manager's approval.")


def test_an_answer_goes_through_from_the_question_to_the_check(model):
    from ai_core.core import Core
    core = Core("test")
    core.runtime.start(model("qwen3.5-2b"))
    core.settings.update({"fast_model": "qwen3.5-2b"})
    hits = [{"doc": "Travel Policy", "heading": "7.1", "text": SOURCE[0].split("\n")[1], "level": "internal", "doc_id": 1}]
    try:
        events = list(answer.stream(core.gateway, hits, "How much may a hotel cost in London?", "ask", lang="en"))
    finally:
        core.runtime.stop()
    text = "".join(e["text"] for e in events if e["type"] == "delta")
    assert text == "Hotel costs are paid back up to £130 a night in London and £95 elsewhere [1]." and events[-1]["type"] == "checked" and events[-1]["ok"]


@pytest.mark.parametrize("text,nothing", [
    ("The handbook says you must return your staff pass [1], but it does not say how to get a new one. Not found", True), ("The sources do not mention it [2].\nNot found.", True), ("The form asks for the place where the bag was found, or not found.", False), ("If the form is not found, ask HR [1].", False)])
def test_an_answer_that_ends_with_not_found_is_none(text, nothing):
    """Seen with a real model: it explains first what the sources say instead, and then writes the agreed words."""
    assert bool(answer._ENDS_WITH_NOTHING.search(text)) == nothing


def test_the_model_is_asked_in_the_language_of_the_answer():
    en, ja, zh = (answer.rules(x) for x in ("en", "ja", "zh"))
    assert not re.search(r"[\u3040-\u9fff]", en) and "Not found" in en and "見つかりませんでした" in ja and "没有找到" in zh and "Simplified Chinese" in zh


# ---------------------------------------------------------------- search
def test_search_finds_everyday_words():
    index = textindex.TextIndex(["The limit for accommodation is £130 a night.", "Staff may work remotely up to three days a week.", "If a device is lost or stolen, call extension 210.", "Annual leave is requested in the HR system."])
    top = lambda q: index.search(q)[0]["index"]  # noqa: E731
    assert [top(q) for q in ("How expensive may a hotel be?", "working from home", "I lost my laptop", "booking a holiday", "accommodation limits")] == [0, 1, 2, 3, 0]
    assert index.search("quantum physics") == []


def test_wifi_and_email_are_one_word_however_they_are_written():
    index = textindex.TextIndex(["Do not use public Wi-Fi, for example in a café.", "Lock the screen when you leave the desk.", "Send the form by email."])
    assert [index.search(q)[0]["index"] for q in ("Is wifi allowed?", "wi-fi", "wireless", "by e-mail")] == [0, 0, 0, 2]
    assert verify.check_answer("No, it is not OK to log on from a coffee shop because you must not use public Wi-Fi [1].", ["Do not use public Wi-Fi, for example in a café."], "Is it OK to log on from a coffee shop?")["ok"]


@pytest.mark.parametrize("words", ["travel travels travelled travelling", "policy policies", "expense expenses", "claim claims claimed claiming", "plan planned planning", "approve approved approving", "store stored storing"])
def test_word_forms_count_as_one_word(words):
    assert len({words_en.stem(w) for w in words.split()}) == 1, [words_en.stem(w) for w in words.split()]


def test_the_model_is_only_asked_for_search_words_when_they_are_needed():
    class Gateway:
        def text(self, messages, *a, **k):
            return "public wifi café", {}
    texts = ["Do not use public Wi-Fi, for example in a café."]
    ask = lambda q, **k: answer.same_language(Gateway(), q, texts, **k)  # noqa: E731
    assert ask("Is a coffee shop all right?") == "Is a coffee shop all right?" and ask("Is a coffee shop all right?", always=True) == ask("喫茶店で仕事をしてもいい？") == "public wifi café"
    assert answer.same_language(Gateway(), "Is a coffee shop all right?", [], always=True) == "Is a coffee shop all right?"


# ---------------------------------------------------------------- the shared texts of the pages
def test_the_shared_english_texts_are_british_and_say_nothing_about_japanese():
    texts = json.loads((Path(answer.__file__).parent / "locales/en.json").read_text(encoding="utf-8"))
    found = {k: v for k, v in texts.items() if re.search(r"Japan|\blicense\b|(?:recogn|summar|organ|author)iz|\bcolor|¥|\byen\b", v, re.I)}
    assert found == {}


def test_no_two_buttons_of_the_first_start_can_be_mixed_up():
    """A test (or a person who only skims) that looks for "Open the app" must not press the button that does not wait for the model."""
    import json
    from pathlib import Path
    texts = json.loads((Path(words_en.__file__).parent / "locales" / "en.json").read_text(encoding="utf-8"))
    buttons = [texts[k].lower() for k in ("setup.see_recommend", "setup.use_installed", "setup.open_app", "setup.background", "setup.without_ai", "setup.use_api") if k in texts]
    assert not [(a, b) for a in buttons for b in buttons if a != b and a in b]


def test_the_usage_log_speaks_of_documents_and_suppliers():
    """The words on the screens of the invoice reader: document, supplier, expense category."""
    texts = json.loads((Path(answer.__file__).parent / "locales/en.json").read_text(encoding="utf-8"))
    assert [k for k, v in texts.items() if k.startswith("feature.") and re.search(r"\bpapers?\b|\bvendors?\b|account title", v, re.I)] == []
