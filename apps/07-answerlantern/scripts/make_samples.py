"""Makes the papers of a made-up company and the questionnaires of its made-up customers. Every name, number and event is invented.

python scripts/make_samples.py
"""
from __future__ import annotations

import csv
import io
import json
import shutil
import sys
from pathlib import Path

import openpyxl
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.worksheet.datavalidation import DataValidation

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ai_core.wordfile import Word  # noqa: E402

OUT = Path(__file__).resolve().parents[1] / "answerlantern" / "sample_data"
FILES, FORMS = OUT / "files", OUT / "questionnaires"
NOTE = "Made-up sample: the company, the people and the figures in this document do not exist."


def word(name: str, title: str, head: list[str], parts: list[tuple[str, str]], tables: dict[str, tuple[list[str], list[list[str]]]] | None = None) -> None:
    w = Word("Calibri", title, "Sample")
    w.heading(title, 0)
    for line in head:
        w.paragraph(line)
    for heading, text in parts:
        w.heading(heading, 1)
        for line in filter(None, text.split("\n")):
            w.paragraph(line)
        if tables and heading in tables:
            w.table(*tables[heading], [16.8 / len(tables[heading][0])] * len(tables[heading][0]))
    w.paragraph(NOTE)
    (FILES / name).write_bytes(w.save())


def book(name: str, sheets: dict[str, list[list]], folder: Path = None) -> None:
    b = openpyxl.Workbook()
    b.remove(b.active)
    for title, rows in sheets.items():
        s = b.create_sheet(title)
        for row in rows:
            s.append(row)
        for c in s[1]:
            c.font, c.fill = Font(bold=True), PatternFill("solid", fgColor="E8EDF4")
        for col in s.columns:
            s.column_dimensions[col[0].column_letter].width = min(46, max(len(str(c.value or "")) for c in col) + 3)
    b.properties.creator = "Sample"
    b.save((folder or FILES) / name)


def table(name: str, rows: list[list]) -> None:
    out = io.StringIO()
    csv.writer(out, lineterminator="\r\n").writerows(rows)
    (FILES / name).write_bytes(b"\xef\xbb\xbf" + out.getvalue().encode("utf-8"))


def pc(name: str, **changes) -> None:
    data = {"format": "answerlantern-pc-1", "name": name, "checked": "2026-12-10", "maker": "Dell Inc.", "model": "Latitude 5450", "os": "Windows 11 Pro", "os_version": "25H2", "os_build": "26200.7462", "server": False, "firewall_on": True, "inbound_block": True, "guest_off": True, "min_password": 12,
            "lockout_threshold": 10, "autorun_off": True, "auto_update": True, "last_update": "2026-12-09", "admins": 1, "user_is_admin": False, "encrypted": True, "av": "Microsoft Defender", "av_on": True, "av_realtime": True, "av_signature_age": 0, "scan_age": 2, "web_protection": True, **changes}
    (FILES / f"pc_{name}.json").write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


COMPUTERS = [("HO-PC-01", "Desktop", "Dell OptiPlex 7010", "Windows 11 Pro 25H2", "Reception, Ashcombe"), ("HO-PC-02", "Desktop", "Dell OptiPlex 7010", "Windows 11 Pro 25H2", "HR, Ashcombe"), ("FI-LT-01", "Laptop", "Dell Latitude 5450", "Windows 11 Pro 25H2", "Priya Nair"),
             ("FI-LT-02", "Laptop", "Dell Latitude 5450", "Windows 11 Pro 25H2", "Accounts, Ashcombe"), ("SA-LT-03", "Laptop", "Lenovo ThinkPad L14", "Windows 11 Pro 25H2", "Owen Price"), ("SA-LT-04", "Laptop", "Lenovo ThinkPad L14", "Windows 11 Pro 25H2", "Aisha Khan"),
             ("SA-LT-05", "Laptop", "Lenovo ThinkPad L14", "Windows 11 Pro 25H2", "Sales, Dunmere"), ("IT-LT-06", "Laptop", "Dell Latitude 5450", "Windows 11 Pro 25H2", "Daniel Marsh"), ("IT-LT-07", "Laptop", "Dell Latitude 5450", "Windows 11 Pro 25H2", "Liam Doyle"),
             ("MD-LT-08", "Laptop", "Microsoft Surface Laptop 6", "Windows 11 Pro 25H2", "Helen Frost"), ("WH-PC-01", "Desktop", "HP ProDesk 400 G9", "Windows 11 Pro 25H2", "Goods in, Wexcliffe"), ("WH-PC-02", "Desktop", "HP ProDesk 400 G9", "Windows 11 Pro 25H2", "Goods out, Wexcliffe"),
             ("WH-PC-03", "Desktop", "HP ProDesk 400 G4", "Windows 10 Pro 22H2", "Label printer, Wexcliffe")]
SERVERS = [("FS01", "Server", "Dell PowerEdge T350", "Windows Server 2022", "Files, Ashcombe"), ("WMS01", "Server", "Dell PowerEdge T340", "Windows Server 2016", "Stock system, Ashcombe")]


def papers() -> None:
    word("Information Security Policy.docx", "Information Security Policy", ["Document no.: IT-01", "Version: 3.0", "Owner: IT", "Approved by: Helen Frost, Managing Director", "Effective from: 1 April 2026", "Next review: 1 April 2027"], [
        ("1. Purpose and scope", "1.1 This policy sets out how Brackenmoor Trading Ltd protects its information. It covers the head office in Ashcombe, the branches in Dunmere and Wexcliffe, and everybody who works for us, including agency staff and contractors.\n"
                                 "1.2 Each site is connected to the internet through a firewall that is managed by IT."),
        ("2. Responsibility", "2.1 Daniel Marsh, IT Manager, is responsible for information security. Liam Doyle stands in for him.\n2.2 He reports to the management every quarter."),
        ("3. Accounts", "3.1 A new account must be requested by the line manager on the access form. The IT Manager approves the request before the account is created.\n3.2 Everybody has a user account of their own. Accounts and passwords must not be shared.\n"
                        "3.3 Accounts of leavers must be closed at the end of the last working day.\n3.4 Administrators have a separate account for administration. It must not be used for email or for browsing the web.\n"
                        "3.5 A supplier gets a named account that is switched on for the job and switched off when the job is done."),
        ("4. Passwords", "4.1 Passwords must have at least 12 characters.\n4.2 An account is locked after 10 wrong passwords.\n4.3 Use three random words, and a different password for every service. Do not use the name of the company.\n"
                         "4.4 Store passwords in the company's password manager. We do not ask for regular changes.\n4.5 If you think that somebody else knows your password, change it at once and ring IT on extension 210.\n"
                         "4.6 The default password of a new device or service must be changed before it is used."),
        ("5. Devices", "5.1 Computers and phones lock after five minutes and need a password, PIN or fingerprint to open.\n5.2 The Windows firewall stays on at all times. Working from home is only allowed on company laptops through the VPN.\n"
                       "5.3 Laptops are encrypted with BitLocker.\n5.4 Only programs from the list of approved software may be installed. Ask IT for anything else."),
        ("6. Updates", "6.1 Everybody should try to install updates as soon as possible.\n6.2 Systems that are no longer supported should be replaced when the budget allows it."),
        ("7. Information", "7.1 Customer data, staff data and prices are confidential. They may only be stored on the file server or in Microsoft 365.\n7.2 Access is limited to the people who need it for their work. Permissions are set by department.\n"
                           "7.3 Confidential files are sent through a secure link, not as an attachment.")])
    word("Personal Devices Policy (draft).docx", "Personal Devices Policy (draft)", ["Version: 0.2", "Owner: IT", "Status: draft, to be discussed in January 2027"], [
        ("1. Private phones", "1.1 Private phones may be used for company email after they have been registered with IT.\n1.2 The phone must have a screen lock and current software."), ("2. Private computers", "2.1 Private computers must not be used for company work.")])
    word("Staff Handbook (extract).docx", "Staff Handbook (extract)", ["Brackenmoor Trading Ltd, January 2026"], [
        ("8. Confidentiality", "8.1 Everybody signs a confidentiality agreement with the contract of employment. It also applies after you have left the company."), ("9. Leaving us", "9.1 On your last day you hand in your keys, your badge, your laptop and your phone to HR."),
        ("10. Visitors", "10.1 Visitors sign in at reception, wear a badge and are accompanied by the person they have come to see.\n10.2 The server room in Ashcombe is locked. Only IT and the Managing Director have a key."),
        ("11. New colleagues", "11.1 Before somebody starts, HR checks identity, the right to work and two references."), ("12. Clear desk", "12.1 Confidential papers must be locked away in the evening.")])
    word("Security Incident Procedure.docx", "Security Incident Procedure", ["Document no.: IT-04", "Version: 1.2", "Owner: IT", "Effective from: 1 October 2025"], [
        ("1. Report it", "1.1 If you see something suspicious, a strange message or a locked screen, ring IT at once on extension 210. In the evening and at weekends ring 07700 900210."),
        ("2. First steps", "2.1 Leave the computer on, unplug the network cable and switch off wi-fi.\n2.2 Write down what you saw and when.\n2.3 IT changes the passwords of the accounts concerned and checks other computers."),
        ("3. Who decides", "3.1 The IT Manager decides which systems are switched off. The Managing Director decides who is informed outside the company.\n3.2 Customers whose data is affected are told within 72 hours."),
        ("4. Numbers", "IT: extension 210\nFenwater IT Services (support): 01632 960770\nLarkfield Insurance, cyber claims: 01632 960455")])
    word("Backup Procedure.docx", "Backup Procedure", ["Document no.: IT-05", "Version: 2.1", "Owner: IT", "Effective from: 1 April 2026"], [
        ("1. What is backed up", "1.1 The file server and the stock system are backed up every night at 23:00. Microsoft 365 is backed up every day by Fenwater IT Services."), ("2. A copy apart", "2.1 A copy goes to an external disk every Friday. The disk is disconnected afterwards and kept in the safe in Dunmere."),
        ("3. Restoring", "3.1 Every six months IT restores a file, a mailbox and the stock system from the backup and checks that they work."),
        ("4. What comes back first", "If everything is down, we recover in this order.")],
         {"4. What comes back first": (["Order", "System", "Back within", "Until then"], [["1", "Internet and phones", "4 hours", "mobile phones"], ["2", "Stock system", "1 working day", "paper picking lists"], ["3", "Email and files", "2 working days", "mobile phones"], ["4", "Accounts", "5 working days", "payments wait"]])})
    book("IT Register.xlsx", {
        "Computers": [["Asset no.", "Type", "Make and model", "Operating system", "User or place", "Encrypted", "Remarks"], *[[*x, "yes" if x[1] == "Laptop" else "-", "Label software does not run on Windows 11. New one to be decided in 2027" if x[0] == "WH-PC-03" else ""] for x in COMPUTERS]],
        "Servers": [["Asset no.", "Type", "Make and model", "Operating system", "Use and place"], *map(list, SERVERS)],
        "Phones": [["Asset no.", "Type", "Make and model", "Operating system", "User"], ["PH-01", "Phone", "Samsung Galaxy A56", "Android 16", "Owen Price"], ["PH-02", "Phone", "Samsung Galaxy A56", "Android 16", "Aisha Khan"], ["PH-03", "Phone", "Apple iPhone 16e", "iOS 26.1", "Helen Frost"]],
        "Network": [["Asset no.", "Type", "Make and model", "Firmware", "Installed on", "Place", "Looked after by"], ["FW-01", "Firewall", "FortiGate 60F", "7.4.9", "2026-11-20", "Ashcombe", "Fenwater IT Services"], ["FW-02", "Firewall", "FortiGate 40F", "7.4.9", "2026-11-20", "Dunmere", "Fenwater IT Services"], ["FW-03", "Firewall", "FortiGate 40F", "7.4.9", "2026-11-21", "Wexcliffe", "Fenwater IT Services"]]})
    book("Cloud Services.xlsx", {"Cloud services": [
        ["Service", "Provider", "What we use it for", "Owner", "MFA for all users", "Security terms checked", "Country of the data"],
        ["Microsoft 365", "Microsoft", "Email, files, Teams", "Daniel Marsh", "yes", "contract and trust centre, 12 March 2026", "United Kingdom"], ["Xero", "Xero", "Accounts", "Priya Nair", "yes", "security page, 12 March 2026", "USA"],
        ["Breezeline HR", "Breezeline", "Staff records and leave", "Karen Whitfield", "yes", "contract, 14 March 2026", "Ireland"], ["Quillmere delivery portal", "Quillmere Logistics", "Delivery orders with customer addresses", "Tom Baker", "no, not offered yet", "contract, 14 March 2026", "United Kingdom"]]})
    table("Defender status 11 December 2026.csv", [["Device", "Real-time protection", "Signatures from", "Last scan", "Web protection", "State"], *[[x[0], "on", "2026-12-11", "2026-12-10", "on", "healthy"] for x in [*COMPUTERS, *SERVERS] if x[0] != "WH-PC-03"]])
    table("Update log 2026.csv", [["Released", "Update", "Severity", "Installed on all computers", "Remark"], ["08/09/2026", "Windows updates September", "Critical", "17/09/2026", ""], ["13/10/2026", "Windows updates October", "Critical", "22/10/2026", ""],
                                  ["10/11/2026", "Windows updates November", "Critical", "07/12/2026", "Two laptops of the sales team were not in the office"], ["08/12/2026", "Windows updates December", "Critical", "10/12/2026", ""]])
    book("Firewall Rules.xlsx", {"Incoming rules": [["Rule", "Site", "From", "To", "Port", "Action", "Reason", "Approved by", "Approved on", "State"], [1, "Ashcombe", "Any", "FW-01", "443", "Allow", "VPN for home working", "D. Marsh", "2025-04-02", "active"],
                                                    [2, "Ashcombe", "198.51.100.24", "WMS01", "8443", "Allow", "Remote support by Oakhurst Systems (contract ended in March 2026)", "D. Marsh", "2024-02-12", "active"], [3, "all sites", "Any", "Any", "Any", "Deny", "Everything else", "D. Marsh", "2025-04-02", "active"]],
                                 "Set-up": [["Device", "Setting", "Value", "Checked on"], ["FW-01 to FW-03", "Administrator password", "changed from the default, 20 characters", "2026-11-20"], ["FW-01 to FW-03", "Administration page from the internet", "off", "2026-11-20"], ["FW-01 to FW-03", "Guest wi-fi", "separate network without access to the office", "2026-11-20"],
                                            ["FW-01 to FW-03", "Log", "kept for 90 days", "2026-11-20"]]})
    book("Joiners and Leavers 2026.xlsx", {"Joiners": [["Name", "First day", "Requested by", "Approved by", "Account created"], ["J. Ashby", "2026-03-02", "Owen Price", "Daniel Marsh", "2026-02-27"], ["R. Okafor", "2026-09-01", "Tom Baker", "Daniel Marsh", "2026-08-31"]],
                                           "Leavers": [["Name", "Department", "Last working day", "Account closed on", "Laptop returned"], ["C. Dunn", "Sales", "2026-02-27", "2026-02-27", "yes"], ["B. Hale", "Warehouse", "2026-06-12", "2026-07-05", "-"], ["S. Merritt", "Finance", "2026-10-30", "2026-10-30", "yes"]]})
    book("Security Training.xlsx", {"Attendance": [["Name", "Department", "Topic", "Date", "Signed"], *[[n, d, "Phishing, passwords and lost devices", "2025-10-09", "yes"] for n, d in (("Helen Frost", "Management"), ("Karen Whitfield", "HR"), ("Priya Nair", "Finance"), ("Owen Price", "Sales"), ("Aisha Khan", "Sales"), ("Tom Baker", "Warehouse"), ("Liam Doyle", "IT"))]]})
    table("Backup report December 2026.csv", [["Date", "Backup of", "Result", "Size"], *[[f"2026-12-{d:02d}", what, "successful", size] for d in range(7, 14) for what, size in (("File server", "412 GB"), ("Stock system", "38 GB"))]])
    word("IT Review Meeting 17 November 2026.docx", "IT Review Meeting", ["Date: 17 November 2026", "Present: Helen Frost, Daniel Marsh, Liam Doyle, Priya Nair"], [
        ("Accounts", "Liam went through all user accounts in Microsoft 365 and on the servers. Three accounts that nobody had used were disabled. The guest account is off on all computers."),
        ("Administrator rights", "The administrator rights were reviewed. Tom Baker no longer looks after the stock system, so his rights were removed."), ("Software", "Liam removed two trial programs and an old PDF printer from the warehouse computers."),
        ("Restore test", "On 4 November 2026 IT restored a price list, a mailbox and the stock system from the backup. All of them opened. It took three hours."),
        ("Phones", "The company phones are managed in Intune. Only apps from the company list can be installed. A phone needs a PIN with 6 digits and is wiped after 10 wrong tries."), ("Logs", "Liam looks at the sign-in log every Monday. Sign-in logs in Microsoft 365 are kept for 30 days."),
        ("Next steps", "- Rule for Oakhurst Systems on the firewall: find out whether it can go.\n- Training for all staff: find a date in spring.")])
    (FILES / "Messages to all staff.txt").write_text(
        "From: Liam Doyle <liam.doyle@brackenmoor.example>\nTo: All staff\nDate: 6 May 2026\nSubject: Three random words\n\nHello everyone,\nplease use three random words for your password, at least 12 characters. The password manager is on every computer.\n\nLiam\n\n"
        "----------------------------------------\nFrom: Daniel Marsh <daniel.marsh@brackenmoor.example>\nTo: All staff\nDate: 15 September 2026\nSubject: A fake invoice\n\nHello everyone,\nyesterday somebody in Sales opened a fake invoice that seemed to come from Northmere Packaging. Defender blocked the file. We changed the password of the account and checked the laptop. No data was lost.\n"
        "Please look at the sender's address before you open an attachment, and ring us if you are not sure.\n\nDaniel\n\n----------------------------------------\n"
        "From: Tom Baker <tom.baker@brackenmoor.example>\nTo: Warehouse team\nDate: 2 December 2026\nSubject: Login at goods in\n\nHi all,\nat goods in we all use the same login on the computer, so please close the order screen when you leave.\n\nTom\n\n" + NOTE + "\n", encoding="utf-8")
    word("IT Support Agreement - Fenwater.docx", "IT Support Agreement", ["Between Brackenmoor Trading Ltd and Fenwater IT Services", "In force since: 1 February 2024"], [
        ("1. Services", "1.1 Fenwater looks after the firewalls of all sites and installs their updates within 14 days of release.\n1.2 Fenwater keeps Microsoft Defender running on all computers and reports failures on the same day.\n1.3 Fenwater backs up Microsoft 365 every day and keeps the copies for one year."),
        ("2. Access", "2.1 Fenwater uses two named accounts with MFA. They are disabled when nobody is working on our systems."), ("3. Security", "3.1 Fenwater keeps everything it learns about Brackenmoor confidential.")])
    book("Insurance and Certificates.xlsx", {"Overview": [["What", "With", "Cover or number", "Valid until", "Remarks"], ["Cyber insurance", "Larkfield Insurance", "£1,000,000", "2027-03-31", "24-hour helpline 01632 960455"], ["Public liability insurance", "Larkfield Insurance", "£5,000,000", "2027-03-31", ""],
                                                          ["ISO 27001", "-", "-", "-", "not certified, not planned"], ["Company number", "", "00000000", "", "registered in England and Wales"]]})
    book("Data Register.xlsx", {"What we hold": [["Data", "Where it is", "Who may see it", "Kept for"], ["Customer contacts, orders and prices", "Microsoft 365, stock system", "Sales, Finance", "7 years"], ["Delivery addresses", "Stock system, Quillmere delivery portal", "Operations", "7 years"],
                                                 ["Staff files and payroll", "Breezeline HR, folder HR on files01", "HR, Managing Director", "6 years after leaving"], ["Applications for jobs", "Folder HR on files01", "HR", "6 months"]]})
    word("Company Facts.docx", "Company facts for tenders", ["As of December 2026"], [
        ("Address", "Brackenmoor Trading Ltd, 12 Mill Lane, Ashcombe ZZ99 1AB"), ("People", "We employ 120 people, 78 of them in Ashcombe."), ("Turnover", "Our turnover in the year to 31 March 2026 was £18.4 million."), ("What we do", "We are a wholesaler of office and catering supplies. We do not develop software and we have no data centre of our own.")])
    (FILES / "Certificate of destruction 2026-08-19.txt").write_text("Certificate of destruction\nDate: 19 August 2026\nCustomer: Brackenmoor Trading Ltd\n\nWe collected 9 hard disks from 7 old computers and 2 servers and shredded them on the same day.\nSerial numbers are listed on page 2.\n\nGreyholt Recycling, 01632 960318\n\n" + NOTE + "\n", encoding="utf-8")
    pc("HO-PC-02", model="OptiPlex 7010")
    pc("SA-LT-05", maker="LENOVO", model="ThinkPad L14", min_password=8)
    pc("WH-PC-01", maker="HP", model="HP ProDesk 400 G9", lockout_threshold=0, autorun_off=False, encrypted=None)
    pc("FI-LT-01", user_is_admin=True, admins=2)


CHOICES = ["Yes", "Partially", "No", "Not applicable"]
QUESTIONS = {
    "Company": [("1", "Your company", None), ("1.1", "Please state the full address of your company.", 0), ("1.2", "How many people do you employ?", 0), ("1.3", "What was your turnover in the last financial year?", 0),
                ("2", "Organisation of security", None), ("2.1", "Who is responsible for information security in your company?", 3), ("2.2", "Do you have an information security policy that is approved by the management and reviewed regularly?", 3), ("2.3", "Is your company certified according to ISO 27001?", 1),
                ("2.4", "Do you hold cyber insurance? Please state the amount and the expiry date.", 1), ("2.5", "Have all employees been trained in the last 12 months to recognise phishing emails?", 3), ("2.6", "Do your employees sign a confidentiality agreement?", 2)],
    "Technology": [("3", "Access", None), ("3.1", "Is multi-factor authentication used for all cloud services?", 3), ("3.2", "What is the minimum length of passwords?", 2), ("3.3", "Does every employee use a personal account, so that no logins are shared?", 3), ("3.4", "Are the accounts of employees who leave closed on their last working day?", 3),
                   ("3.5", "Are administrator rights checked at least once a year?", 2), ("3.6", "How do external service providers get access to your systems?", 2),
                   ("4", "Systems", None), ("4.1", "Is up-to-date malware protection active on every computer?", 3), ("4.2", "Are critical security updates installed within 14 days?", 3), ("4.3", "Do you only use operating systems that are still supported by the manufacturer?", 3), ("4.4", "Are the hard disks of laptops encrypted?", 2),
                   ("4.5", "Are incoming firewall rules documented and approved?", 2), ("4.6", "Do you monitor your website for changes around the clock?", 1), ("4.7", "Is a second factor needed whenever somebody logs in to an online service?", 2),
                   ("5", "Data and emergencies", None), ("5.1", "Which of our data do you store, and who can see it?", 3), ("5.2", "Is a backup made every day, and is one copy kept offline?", 3), ("5.3", "When did you last test whether a backup can be restored?", 3), ("5.4", "Do you have a written procedure for security incidents?", 3),
                   ("5.5", "Have you had a security incident in the last 24 months? If so, what happened?", 2), ("5.6", "How are old hard disks disposed of?", 1), ("5.7", "Do you develop software for customers according to a secure development process?", 1), ("5.8", "How long do you keep the data of your customers?", 1)]}


def questionnaires() -> None:
    """One workbook as a large customer sends it, and one Word form that was answered a year ago."""
    b = openpyxl.Workbook()
    s = b.active
    s.title = "Read me"
    for row in (["", "Fennick & Pask"], ["", "Supplier security questionnaire 2026"], [], ["", "Please answer all questions on the two following sheets and send the file back by 29 January 2027."], ["", "Choose an answer from the list and explain it in the column next to it. Please do not change the other columns."], [], ["", "Supplier", ""], ["", "Completed by", ""], ["", "Date", ""], [], ["", NOTE]):
        s.append(row)
    s["B1"].font, s["B2"].font = Font(bold=True, size=16), Font(bold=True, size=13)
    s.column_dimensions["B"].width = 92
    blue, grey = PatternFill("solid", fgColor="1F3A5F"), PatternFill("solid", fgColor="E8EDF4")
    for title, rows in QUESTIONS.items():
        s = b.create_sheet(title)
        s["A1"] = f"Fennick & Pask: {title}"
        s["A1"].font = Font(bold=True, size=14)
        s.merge_cells("A1:F1")
        s["A2"] = "Points for this sheet"
        for i, head in enumerate(("No.", "Question", "Weight", "Your answer", "Explanation and evidence", "Points (internal)"), 1):
            c = s.cell(4, i, head)
            c.font, c.fill = Font(bold=True, color="FFFFFF"), blue
        choice = DataValidation(type="list", formula1='"' + ",".join(CHOICES) + '"', allow_blank=True)
        s.add_data_validation(choice)
        for r, (no, text, weight) in enumerate(rows, 5):
            s.cell(r, 1, no)
            if weight is None:
                s.cell(r, 1, f"{no}  {text}").font = Font(bold=True)
                s.merge_cells(start_row=r, start_column=1, end_row=r, end_column=6)
                s.cell(r, 1).fill = grey
                continue
            s.cell(r, 2, text).alignment = Alignment(wrap_text=True, vertical="top")
            s.cell(r, 5).alignment = Alignment(wrap_text=True, vertical="top")
            if weight:
                s.cell(r, 3, weight)
                choice.add(f"D{r}")
                s.cell(r, 6, f'=IF(D{r}="Yes",C{r}*2,IF(D{r}="Partially",C{r},0))')
        s["D2"] = f"=SUM(F5:F{4 + len(rows)})"
        for col, width in zip("ABCDEF", (8, 62, 9, 18, 70, 16)):
            s.column_dimensions[col].width = width
        s.freeze_panes = "A5"
    b.properties.creator = "Sample"
    b.save(FORMS / "Fennick & Pask supplier questionnaire 2026.xlsx")
    w = Word("Calibri", "Supplier form", "Sample")
    w.heading("Pellbrook Design: supplier form on information security", 0)
    w.paragraph("Please fill in the two right-hand columns.")
    w.table(["No.", "Question", "Answer", "Explanation"], [[str(i), q, "", ""] for i, (q, _) in enumerate(PELLBROOK, 1)], [1, 7.2, 2.2, 6.4])
    w.paragraph(NOTE)
    (FORMS / "Pellbrook Design supplier form.docx").write_bytes(w.save())


def before(state: str, text: str, name: str, quote: str, label: str = "", day: str = "", sha: str = "now") -> dict:
    return {"state": state, "text": text, "at": "2026-06-18T10:20:00", "basis": [{"name": name, "sha": sha, "label": label, "quote": quote, "day": day}]}


PELLBROOK = [
    ("Who is in charge of information security?", before("yes", "Our IT Manager, Daniel Marsh, is responsible for information security.", "Information Security Policy.docx", "2.1 Daniel Marsh, IT Manager, is responsible for information security.")),
    ("Is there a minimum length for passwords, and how many characters is it?", before("yes", "At least 10 characters.", "Information Security Policy.docx", "4.1 Passwords must have at least 10 characters.", sha="before")),
    ("Were your employees trained to recognise phishing emails in the last 12 months?", before("yes", "Yes, all departments took part in the training on 9 October 2025.", "Security Training.xlsx", "Phishing, passwords and lost devices", "Attendance", "2025-10-09")),
    ("Do you have cyber insurance, and for what amount?", before("yes", "Yes, with cover of £1,000,000.", "Insurance and Certificates.xlsx", "£1,000,000", "Overview")),
    ("How do you dispose of old hard disks?", before("yes", "They are shredded by a recycling company, which gives us a certificate.", "Certificate of destruction 2025-07-02.txt", "shredded them on the same day")),
    ("Is multi-factor authentication switched on for your cloud services?", before("partly", "For all services except the delivery portal of our carrier, which does not offer it yet.", "Cloud Services.xlsx", "no, not offered yet", "Cloud services")),
    ("Do you make backups every day?", before("yes", "Yes, every night. A copy is kept offline in another branch.", "Backup Procedure.docx", "1.1 The file server and the stock system are backed up every night at 23:00.")),
    ("Do your employees have to keep customer information confidential?", before("yes", "Yes, everybody signs a confidentiality agreement with the contract of employment.", "Staff Handbook (extract).docx", "8.1 Everybody signs a confidentiality agreement with the contract of employment.")),
]


def main() -> None:
    shutil.rmtree(OUT, ignore_errors=True)
    FILES.mkdir(parents=True)
    FORMS.mkdir()
    papers()
    questionnaires()
    project = {
        "name": "Brackenmoor Trading Ltd", "base": "2026-12-14", "hours": 6,
        "forms": [
            {"file": "Fennick & Pask supplier questionnaire 2026.xlsx", "customer": "Fennick & Pask", "due": "2027-01-29", "answers": {          # some with the mistakes that the final look finds
                "1.1": {"state": "yes", "text": "Brackenmoor Trading Ltd, 12 Mill Lane, Ashcombe ZZ99 1AB"}, "1.2": {"state": "yes", "text": "120 people"},
                "2.2": {"state": "yes", "choice": "Yes", "text": "Yes. See our Information Security Policy (version 2.0), approved by the Managing Director."},
                "3.1": {"state": "partly", "choice": "Partially", "text": "For three of our four cloud services. The delivery portal of our carrier does not offer it yet.", "owner": "Daniel Marsh", "due": "2027-01-15"},
                "3.6": {"state": "yes", "choice": "Yes", "text": "as agreed"}, "4.3": {"state": "yes", "choice": "Yes", "text": "Yes, all computers and servers run supported systems."}, "4.7": {"state": "yes", "choice": "Yes", "text": "Yes, for all online services."}}},
            {"file": "Pellbrook Design supplier form.docx", "customer": "Pellbrook Design", "sent": "2026-06-18T10:30:00", "answers": {str(i): a for i, (_, a) in enumerate(PELLBROOK, 1)}}],
        "basics": {"training": {"state": "no", "owner": "Karen Whitfield", "due": "2027-03-31", "text": "The last training was in October 2025.", "memo": "Find a date in spring, include the warehouse"}, "retire": {"state": "partly", "owner": "Daniel Marsh", "text": "One computer in the warehouse still runs Windows 10."}}}
    (OUT / "project.json").write_text(json.dumps(project, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(len(list(FILES.iterdir())), "papers,", len(list(FORMS.iterdir())), "questionnaires")


if __name__ == "__main__":
    main()
