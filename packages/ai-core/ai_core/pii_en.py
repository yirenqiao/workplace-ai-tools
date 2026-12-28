"""Personal data in English texts: names, phone numbers, addresses, dates of birth and personal numbers as they are written in the UK and the US.

Same idea as pii.py: rules that rather mask a little too much. A bare name is found by a list of frequent first names, so a rare first name without
"Mr", "Dear", "Name:" or an e-mail address next to it can be missed.
"""
from __future__ import annotations

import re

from .words_en import MONTH

_FIRST = frozenset("""
Aaron Abigail Adam Adrian Aisha Alan Albert Alex Alexander Alexandra Alice Alison Amanda Amber Amelia Amir Amy Andrea Andrew Angela Angus Anita Ann Anna Anne Annie Anthony Antonio Arjun Arthur Ashley Asif
Barbara Beatrice Ben Benjamin Bernard Beth Bethany Betty Beverley Bilal Brandon Brenda Brian Bridget Bruce Caitlin Callum Cameron Carl Carla Carlos Carol Caroline Catherine Cathy Charles Charlie Charlotte Chloe
Chris Christian Christina Christine Christopher Claire Clare Colin Connor Craig Cynthia Daisy Daniel Danielle Darren Dave David Dean Deborah Debra Denise Dennis Derek Diana Diane Diego Dominic Donald Donna Dorothy
Douglas Duncan Dylan Edward Edwin Eileen Elaine Eleanor Elena Eli Elizabeth Ella Ellen Ellie Elliot Emily Emma Eric Erin Ethan Eva Evelyn Fatima Felicity Fiona Frances Francesca Francis Frank Fraser Fred Frederick
Gabriel Gareth Gary Gavin Gemma Geoffrey George Georgia Gerald Gillian Gloria Gordon Grace Graham Grant Greg Gregory Hamish Hannah Harold Harriet Harry Harvey Hassan Hazel Heather Helen Henry Holly Howard Hugh Hugo
Iain Ian Ibrahim Imogen Imran Irene Isaac Isabel Isabella Isla Ivan Jack Jackie Jacob Jacqueline Jake James Jamie Jan Jane Janet Janice Jasmine Jason Jean Jeff Jeffrey Jennifer Jenny Jeremy Jerry Jess Jessica Jill Jim
Joan Joanna Joanne Joe Joel John Jonathan Jordan Jose Joseph Josh Joshua Joyce Juan Judith Judy Julia Julian Julie Justin Karen Karl Kate Katherine Kathleen Kathryn Katie Keith Kelly Ken Kenneth Kerry Kevin Khalid Kieran
Kim Kimberly Kirsty Kyle Lara Larry Laura Lauren Lawrence Leah Lee Lena Leo Leon Leonard Lesley Lewis Liam Lily Linda Lisa Logan Lorraine Louis Louise Lucas Lucy Luis Luke Lydia Lynn Maisie Malcolm Marcus Margaret Maria
Marie Marion Mark Martha Martin Mary Mason Matthew Maureen Max Maya Megan Melanie Melissa Mia Michael Michelle Miguel Mike Miles Millie Miriam Mohammed Mohamed Molly Monica Muhammad Nadia Naomi Natalie Natasha Nathan Neil Niall
Nicholas Nick Nicola Nicole Nigel Nina Nisha Noah Nora Norman Oliver Olivia Omar Oscar Owen Pamela Patricia Patrick Paul Paula Pauline Penelope Penny Peter Philip Phillip Phoebe Polly Priya Rachel Rahul Raj Ralph Raymond
Rebecca Reece Rhys Richard Rita Rob Robert Robin Roger Ronald Rosie Ross Roy Ruby Rupert Russell Ruth Ryan Sally Sam Samantha Samir Samuel Sandra Sanjay Sara Sarah Scott Sean Sebastian Sharon Shaun Sheila Shirley Simon
Sofia Sophia Sophie Stella Stephanie Stephen Steve Steven Stuart Sue Sunita Susan Suzanne Tamsin Tanya Tara Ted Teresa Terry Theo Theresa Thomas Tim Timothy Tina Toby Todd Tom Tony Tracey Tracy Trevor Tyler Valerie Vanessa
Vera Veronica Victor Victoria Vikram Vincent Violet Virginia Vivian Walter Wayne Wendy William Yasmin Yusuf Yvonne Zachary Zara Zoe""".split())
# Capital letters after a first name that are no surname: "Mark Invoice", "Grace Period", "Will Meeting"
_NOT_LAST = frozenset("""Street Road Lane Avenue Drive Close House Court Park Square Hill Bridge Station Hospital School College University Airport Hotel Office Building Centre Center Ltd Limited Inc Plc LLC LLP Company Group Bank
Period Invoice Report Policy Team Department Meeting Order Number Date Day Week Month Year Monday Tuesday Wednesday Thursday Friday Saturday Sunday January February March April May June July August September October November December
And Or The Of In On At For To From With As Is Was Are Has Have Will Can Please Thanks Regards Said Asked Page Section Table Plan Project Sales Marketing Finance Island Islands Water Tower Crescent Works""".split())
_LAST = r"(?-i:(?:O['’]|Mc|Mac|De |Van |Von |Al-|El-)?[A-Z][a-z]+(?:[-’'][A-Z][a-z]+)?)"
_TITLED = re.compile(rf"\b(?:Mr|Mrs|Ms|Miss|Mx|Dr|Prof|Professor|Sir)\.? (?P<name>(?:(?-i:[A-Z])\.? ){{0,2}}{_LAST}(?: {_LAST})?)")
_LABEL = re.compile(rf"\b(?:(?:full |first |last |family |given |contact |customer |employee |patient |applicant |claimant |candidate |tenant |guest |visitor )?name|surname|contact|contact person|patient|employee|applicant|claimant|candidate|reported by|requested by|submitted by|prepared by|signed)[ \t]*[:=|][ \t]*"
                    rf"(?P<name>{_LAST}(?:,? (?:(?-i:[A-Z])\.? )?{_LAST}){{0,2}})(?![ \t]*(?:Ltd|Limited|Inc|plc|LLC|LLP)\b)", re.I)
_GREETING = re.compile(rf"(?m)^[ \t>]*(?:Dear|Hi|Hello|Hey|Good (?:morning|afternoon|evening))[ ,]+(?P<name>{_LAST}(?: {_LAST})?)(?=[ \t]*(?:[,!:–-]|$| and\b))")
_SIGNED = re.compile(rf"(?:(?:kind|best|warm|many)? ?regards|yours (?:sincerely|faithfully|truly)|sincerely|many thanks|thanks|thank you|best wishes|cheers|best)[,.!]?[ \t]*\n+[ \t]*(?P<name>{_LAST}(?: (?-i:[A-Z])\.?)?(?: {_LAST})?)[ \t]*(?=$|\n|,|\|)", re.I | re.M)
_BARE = re.compile(rf"\b(?P<first>(?-i:[A-Z][a-z]+)) (?:(?-i:[A-Z])\.? )?(?P<last>{_LAST})\b")
_NOBODY = re.compile(r"^(?:All|Team|Everyone|Everybody|Colleagues?|Sir|Madam|Sirs|Customers?|Support|Helpdesk|Folks|There|Both|Reader|Applicant|Supplier|Service|Head|The|Our|Your|Department|Staff|Finance|Sales|Not|None|Unknown|Various)\b")

_PHONE = re.compile(
    r"(?<![\dA-Za-z£$.,/-])(?:"
    r"(?:\+|00)44[ .-]?(?:\(0\))?[ .-]?\d{2,5}[ .-]?\d{3,4}[ .-]?\d{3,4}"          # +44 1632 960123
    r"|\(0\d{2,4}\)[ .-]?\d{3,4}[ .-]?\d{3,4}|0\d{2}[ .-]\d{4}[ .-]\d{4}|0\d{3}[ .-]\d{3}[ .-]\d{4}|0\d{4}[ .-]\d{3}[ .-]?\d{3}|0\d{4}[ .-]\d{5,6}"       # 020 7946 0123, 0161 496 0123, 01632 960 123
    r"|(?:\+?1[ .-]?)?\(\d{3}\)[ .-]?\d{3}[ .-]\d{4}|(?:\+?1[ .-])?\d{3}[ .-]\d{3}[ .-]\d{4}|\+1\d{10}|555-01\d{2}"         # (212) 555-0123
    r")(?![\d-]|[.,]\d)")
_POSTCODE = re.compile(r"\b(?-i:(?:GIR ?0AA|ZZ99 \d[A-Z]{2}|[A-PR-UWYZ](?:\d{1,2}|[A-HK-Y]\d{1,2}|\d[A-HJKPSTUW]|[A-HK-Y]\d[ABEHMNPRV-Y]) \d[A-Z]{2}))\b|(?<=[A-Za-z], )(?-i:[A-Z]{2}) \d{5}(?:-\d{4})?\b")
_ROAD = r"(?:Street|St|Road|Rd|Lane|Ln|Avenue|Ave|Drive|Dr|Close|Court|Ct|Crescent|Terrace|Gardens|Grove|Mews|Way|Walk|Boulevard|Blvd|Highway|Parkway|Place|Square|Row|Quay|Wharf|Hill|Rise|Parade)"
_ADDRESS = re.compile(rf"(?:\b(?:Flat|Unit|Apartment|Apt\.?|Suite) \w{{1,4}}, ?)?\b\d{{1,5}}[A-Za-z]?,? (?:(?-i:[A-Z][A-Za-z'’]+) ){{1,4}}(?-i:{_ROAD})\b\.?(?:, ?(?-i:[A-Z][a-z'’-]+)(?: (?-i:[A-Z][a-z'’-]+)){{0,2}})?")
_DATE = (rf"(?:\d{{1,2}}(?:st|nd|rd|th)?(?: of)? {MONTH},? \d{{4}}|{MONTH} \d{{1,2}}(?:st|nd|rd|th)?,? \d{{4}}|\d{{4}}-\d{{2}}-\d{{2}}|\d{{1,2}}[/.-]\d{{1,2}}[/.-](?:\d{{4}}|\d{{2}})(?!\d))")
_BIRTH = re.compile(rf"\b(?:date of birth|birth ?date|birthday|born(?: on| in)?|d\.?o\.?b\.?)[ \t]*(?:is|was|[:=|])?[ \t]*(?P<value>{_DATE})", re.I)
# As in Japanese texts: a day of long ago is taken for a birthday, unless it clearly belongs to a rule, a company or a product
_OLD = re.compile(rf"(?<![\d/.-])(?:\d{{1,2}}(?:st|nd|rd|th)?(?: of)? {MONTH},? (?:19\d{{2}}|200\d|201[0-2])|{MONTH} \d{{1,2}}(?:st|nd|rd|th)?,? (?:19\d{{2}}|200\d|201[0-2])|\d{{1,2}}[/.]\d{{1,2}}[/.](?:19\d{{2}}|200\d|201[0-2]))(?!\d)", re.I)
_NOT_BIRTH = re.compile(r"(?:effective|in force|issued|founded|established|incorporated|registered|opened|built|since|adopted|approved|revised|amended|published|version|signed|released|installed|act|regulations?|directive|of a policy|dated)\b[^.\n]{0,20}$|(?<!born )\b(?:before|after|until|up to|prior to|as of|as from) (?:the )?$", re.I)
_NATIONAL = re.compile(r"(?<![A-Za-z\d])(?-i:QQ|(?!BG|GB|NK|KN|TN|NT|ZZ)[A-CEGHJ-PR-TW-Z][A-CEGHJ-NPR-TW-Z]) ?\d{2} ?\d{2} ?\d{2} ?(?-i:[A-D])(?![A-Za-z\d])|(?<![\d-])(?!000|666|9)\d{3}-(?!00)\d{2}-(?!0000)\d{4}(?![\d-])")
_NUMBER = re.compile(r"\b(?:NHS|passport|driving licen[cs]e|driver'?s licen[cs]e|national insurance|social security|SSN|patient|employee|staff|payroll|membership|policy ?holder|medical record|MRN)\s?(?:no\.?|number|ID|#)?[ \t]*(?:is|[:=#|])?[ \t]*(?P<value>(?!(?-i:[a-z]{3,})\b)(?=[A-Za-z -]*\d{3})[A-Z0-9][A-Z0-9 -]{4,18}[A-Z0-9])\b", re.I)


def _name(m: re.Match) -> bool:
    return not _NOBODY.match(m["name"]) and m["name"].split()[-1] not in _NOT_LAST


def candidates(text: str) -> list[tuple[int, int, str]]:
    """(start, end, kind); kind is one of name, phone, postal, address, birth, id, national."""
    out = [(*m.span("value"), "birth") for m in _BIRTH.finditer(text)]
    out += [(*m.span(), "birth") for m in _OLD.finditer(text) if not _NOT_BIRTH.search(text[max(0, m.start() - 40):m.start()])]
    out += [(*m.span(), "phone") for m in _PHONE.finditer(text)]
    out += [(*m.span(), "postal") for m in _POSTCODE.finditer(text)]
    out += [(*m.span(), "address") for m in _ADDRESS.finditer(text)]
    out += [(*m.span(), "national") for m in _NATIONAL.finditer(text)]
    out += [(*m.span("value"), "id") for m in _NUMBER.finditer(text)]
    for pattern in (_TITLED, _LABEL, _GREETING, _SIGNED):
        out += [(*m.span("name"), "name") for m in pattern.finditer(text) if _name(m)]
    pos = 0
    while m := _BARE.search(text, pos):
        if m["first"] in _FIRST and m["last"].split()[-1] not in _NOT_LAST:
            out.append((*m.span(), "name"))
            pos = m.end()
        else:
            pos = m.end("first")
    return out
