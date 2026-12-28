"""Worked examples that the model gets before it compares two clauses. They cost almost no time, because the beginning of a prompt is only read once.

Without them a 4B model called two of three pairs a contradiction, also when the clauses were about different things. The garden centre is made up and
appears in no sample and no measurement. A case in ``a_case`` is only a help for the model, so it is written in English."""
from __future__ import annotations

import json

# title and heading, text (for both clauses); the sentence that decides (for both); the case (for both); same_case, both; difference; topic
_EXAMPLES = [
    (("Garden Centre Handbook, 4.2 (Breaks)", "Everyone takes a break of 20 minutes after four hours. Breaks are taken in the staff room."), ("Till Guide, 2.1 Taking turns", "Somebody stands in for you while you are away. Your break is 30 minutes."),
     ("Everyone takes a break of 20 minutes after four hours.", "Your break is 30 minutes."), ("any member of staff taking a break", "staff at the till taking a break"), ("yes", "no"),
     {"en": "The handbook gives a break of 20 minutes, the guide one of 30 minutes.", "ja": "休憩は、ハンドブックでは20分、ガイドでは30分です。", "zh": "手册规定休息20分钟，指南规定30分钟。"}, {"en": "Length of the break", "ja": "休憩の長さ", "zh": "休息时长"}),
    (("Plant Care Guide, 3.1 Watering", "Trees in pots are watered every second day. Use the grey hose."), ("Greenhouse Rules, 1.4 Seedlings", "Seedlings are watered twice a day."),
     ("Trees in pots are watered every second day.", "Seedlings are watered twice a day."), ("watering trees in pots", "watering seedlings"), ("no", "yes"),
     {"en": "One is about trees in pots, the other about seedlings.", "ja": "一方は鉢植えの木、もう一方は苗についてです。", "zh": "一个是关于盆栽树木，另一个是关于幼苗。"}, {"en": "Watering", "ja": "水やり", "zh": "浇水"}),
    (("Safety Rules, 2.2 (Ladders)", "Nobody climbs a ladder unless a second person holds it."), ("Shop Floor Guide, 5.3 High shelves", "Ask a colleague before you get something down. Using the ladder always takes two people."),
     ("Nobody climbs a ladder unless a second person holds it.", "Using the ladder always takes two people."), ("anyone using a ladder", "anyone using a ladder"), ("yes", "yes"),
     {"en": "Both ask for two people; only the words differ.", "ja": "どちらも2人を求めていて、言い方だけが違います。", "zh": "两者都要求两个人，只是说法不同。"}, {"en": "Using a ladder", "ja": "はしごの使用", "zh": "使用梯子"}),
    (("Machine Rules, 3.3 (Service)", "The mowers are serviced every six months."), ("Workshop Guide, 1.2 The year at a glance", "In March you book the yearly service of the mowers. Order the spare parts in time."),
     ("The mowers are serviced every six months.", "In March you book the yearly service of the mowers."), ("having the mowers serviced", "having the mowers serviced"), ("yes", "no"),
     {"en": "The rules ask for a service every six months, the guide for one a year.", "ja": "規則では半年ごと、ガイドでは年1回の点検です。", "zh": "规则要求每半年保养一次，指南是每年一次。"}, {"en": "Service of the mowers", "ja": "芝刈り機の点検", "zh": "割草机保养"}),
    (("Returns Policy, 2.1 (Plants)", "Customers can return a plant within 14 days."), ("Order Guide, 3.2 Incomplete deliveries", "Tell the supplier within 3 days if something is missing from a delivery."),
     ("Customers can return a plant within 14 days.", "Tell the supplier within 3 days if something is missing from a delivery."), ("a customer returning a plant", "we complaining to a supplier"), ("no", "yes"),
     {"en": "One is about returns by customers, the other about deliveries from suppliers.", "ja": "一方はお客様の返品、もう一方は仕入先の納品についてです。", "zh": "一个是关于顾客退货，另一个是关于供应商送货。"}, {"en": "Time limits", "ja": "期限", "zh": "期限"}),
    (("Cash Rules, 3.1 (Refunds)", "A refund is signed by the shift leader. Keep the slip in the till."), ("Till Guide, 4.4 Money back", "Be friendly. Get the signature of the branch manager before you pay money back to a customer."),
     ("A refund is signed by the shift leader.", "Get the signature of the branch manager before you pay money back to a customer."), ("who signs a refund to a customer", "who signs a refund to a customer"), ("yes", "no"),
     {"en": "The rules name the shift leader, the guide names the branch manager.", "ja": "規則ではシフトリーダー、ガイドでは店長が署名します。", "zh": "规则写的是值班组长，指南写的是分店经理。"}, {"en": "Who signs a refund", "ja": "返金の署名者", "zh": "退款签字人"}),
    (("Handbook, 6.4 (Exams)", "Trainees get two days off before an exam."), ("Guide for Team Leaders, 2.5 Your own courses", "As a team leader you can take four days off for your exams."),
     ("Trainees get two days off before an exam.", "As a team leader you can take four days off for your exams."), ("trainees before an exam", "team leaders before an exam"), ("no", "yes"),
     {"en": "One is about trainees, the other about team leaders.", "ja": "一方は研修生、もう一方はチームリーダーについてです。", "zh": "一个是关于实习生，另一个是关于组长。"}, {"en": "Days off for exams", "ja": "試験のための休み", "zh": "考试假"}),
    (("Handbook, 7.3 (Radio)", "Music may be played in the greenhouse as long as no customer complains."), ("Safety Rules, 4.1 (Noise)", "Forklifts are used there. Music and radios are therefore not allowed in the greenhouse."),
     ("Music may be played in the greenhouse as long as no customer complains.", "Music and radios are therefore not allowed in the greenhouse."), ("playing music in the greenhouse", "playing music in the greenhouse"), ("yes", "no"),
     {"en": "The handbook allows music, the safety rules forbid it.", "ja": "ハンドブックは音楽を認め、安全規則は禁じています。", "zh": "手册允许放音乐，安全规则禁止。"}, {"en": "Music in the greenhouse", "ja": "温室での音楽", "zh": "温室里的音乐"}),
    (("Handbook, 5.1 (Parking)", "Staff park behind the greenhouse."), ("Event Guide, 1.1 Open days", "On open days staff park at the school, because visitors need the car park."),
     ("Staff park behind the greenhouse.", "On open days staff park at the school, because visitors need the car park."), ("staff parking on ordinary days", "staff parking on open days"), ("no", "yes"),
     {"en": "The guide states an exception for open days.", "ja": "ガイドは公開日の例外を定めています。", "zh": "指南规定了开放日的例外。"}, {"en": "Parking for staff", "ja": "社員の駐車", "zh": "员工停车"})]


def pair(a: tuple[str, str], b: tuple[str, str]) -> str:
    """Two clauses as the model gets them: (title and heading, text)"""
    return "\n\n".join(f"CLAUSE {x}: {head}\n{text}" for x, (head, text) in (("A", a), ("B", b)))


def messages(lang: str) -> list[dict]:
    out = []
    for a, b, rules, cases, (same, both), difference, topic in _EXAMPLES:
        said = {"a_rule": rules[0], "b_rule": rules[1], "a_case": cases[0], "b_case": cases[1], "same_case": same, "both": both, "difference": difference.get(lang, difference["en"]), "topic": topic.get(lang, topic["en"])}
        out += [{"role": "user", "content": pair(a, b)}, {"role": "assistant", "content": json.dumps(said, ensure_ascii=False)}]
    return out
