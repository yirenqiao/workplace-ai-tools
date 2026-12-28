# InvoiceLantern

**Check an invoice before it is paid**, so that nobody pays a wrong sum, pays twice, or pays into a fraudster's account. InvoiceLantern reads invoices, credit notes, orders, delivery notes and receipts in English, from any country, as PDF, scan or photo. It checks them by calculation, compares the invoice with the order and the delivery note, and stops when the bank account of a supplier is not the one of last time. A person only looks at the places that could not be checked.

The interface is in English, Japanese and Chinese. The documents it reads are in English. It runs on your own PC and works without AI.

![The bank account of a supplier has changed: the program stops and says what to do](docs/img/en/account.png)

<a href="https://yirenqiao.github.io/workplace-ai-tools/#invoicelantern"><img src="docs/intro.en.png" width="440" alt="Video: InvoiceLantern in 52 seconds"></a>

Video: [InvoiceLantern in 52 seconds](https://yirenqiao.github.io/workplace-ai-tools/#invoicelantern), in English with captions.

Manual: [docs/manual.en.md](docs/manual.en.md)

> There will always be misreadings. A person has to check before a payment. This is no tax advice: InvoiceLantern does not judge whether a tax can be claimed back. That is a question for your accountant.

## What it does

1. **Reads.** PDF files, scans, phone photos and poor copies. It turns photos that are sideways or upside down. If many sheets were scanned into one PDF, it splits them into single documents. VAT, GST, HST and sales tax are recognised by the words on the document, and the rates are taken as they are printed. It reads several currencies and 1,234.56, 1.234,56 and 1 234,56.
2. **Does not guess.** 03/04/2026 can be 3 April or March 4. Another date on the document or the country of the sender can decide it. If nothing does, a person is asked. The same goes for a "$" from an unknown country.
3. **Checks by calculation.** Quantity × price, the lines, the subtotal, each tax and the total. The check digits of an IBAN and of an American routing number. The check digits of a tax number, but only for countries that have published the rule. For the others the screen says "not checked". If one misread character makes the sums wrong, it also tries the second most likely character and proposes the value that makes them right.
4. **Watches the bank account.** If a known supplier suddenly has another account, the document cannot be finished until somebody has written down who confirmed it. The screen says how: call the supplier on a number that you already know, not on the one on the document. If an account is new, the same, or could not be read, the page says that as well: silence is never a yes.
5. **Compares order, delivery note and invoice**: more billed than delivered or ordered, a higher price than ordered, a line that nobody ordered. Deliveries in several parts are added up. The page says how many lines were compared and which ones could not be.
6. **Finds the same invoice that came twice**, for example as a PDF and later on paper. Also a due date before the invoice date, a pro forma invoice that looks like an invoice, and a document that is addressed to someone else.
7. **Shows only what needs a look.** It cuts out the places it is not sure about and shows them one by one. If the value is right, press Enter to go to the next one.
8. **Writes the letter** that asks the supplier to check. All figures in it come from the program. A changed bank account is never mentioned in it, because whoever sent the wrong account would answer.
9. **Hands the data on**: Excel, CSV, import files for Xero, QuickBooks Online and Sage 50 (UK), and an archive with the original files under names that can be searched.
10. **Shows how many minutes were saved.** This is an **estimate**: an assumed typing time (3 minutes per document plus 0.4 minutes per line) minus the seconds really spent on the screen. You can change the assumptions.

![Order, delivery note and invoice side by side](docs/img/en/compared.png)

## Running it

Windows: extract the zip file and double-click `Start_InvoiceLantern.bat`. The part that reads characters is included.

From source:

```bash
pip install -e packages/ai-core -e apps/06-invoicelantern
python -m invoicelantern
```

The browser opens `http://127.0.0.1:8770/`. It contains 17 files (19 documents) that a fictional wholesaler, Brackenmoor Trading Ltd, received from suppliers in four countries. When you run it from source, download the part that reads characters (38 MB) once, with the button on the screen or with `python -m invoicelantern.models`. PDF files that contain text can be read without it.

## Measured results

Measured on December 28, 2026, on GitHub's standard Linux machine (4 threads, 15.3 GB of memory, no GPU).
Generative AI that had not seen the program made all test documents, of invented firms:

- Three sets of 30 documents each: PDF files, scans, phone photos and poor copies. Half of each set comes from the United Kingdom, the rest from other countries, with seven errors made on purpose per set. Set A was used for tuning. Sets B and C stayed closed until the rules were final and were then opened **once** each: B first, C after the repairs that B had led to.
- 20 pairs of invoices of the same supplier, opened once together with set C.
- 15 groups of order, delivery note and invoice, also opened once together with set C. The comparison was then repaired with them, and 20 new groups were opened **once** after that. Nothing was repaired after the last run.

### Reading: 30 documents that the program had never seen

Both columns are the one run of each set, without AI. Set C is the newer one.

| | Set B, first run | Set C, after the repairs, 30 new documents, run once |
|---|---|---|
| Kind of document, sender, country, tax number, number, dates, order number, addressee, currency, total and tax are correct | 269 of 316 (85%) | 287 of 330 (87%) |
| Wrong, among the values the app marked as "sure" | 16 of 270 (5.9%) | 12 of 270 (4.4%) |
| Bank account: sort code, account number, IBAN and so on are correct | 27 of 29, none of those shown was wrong | 24 of 26, none of those shown was wrong |
| Totals are correct | 27 of 28 | 22 of 29. None of the other 7 was marked as sure |
| Lines (quantity, unit price and amount) are correct | 109 of 141 (77%) | 108 of 134 (81%) |
| Wrong, among the lines marked as "sure" | 15 of 116 (12.9%) | 24 of 131 (18.3%) |
| Item name is correct | 113 of 121 (93%) | 118 of 129 (91%) |
| Places a person has to look at, per document | 1.0 (0 for 13 of the 30) | 1.5 (0 for 9 of the 30) |
| Errors made on purpose that were noticed | 3 of 7 | 5 of 7 |
| Documents without such an error that still got a warning | 7 of 23 | 12 of 23 |

- **The repairs helped only a little with new documents**: 85% became 87%. Lines and totals are the weak part, and there are more warnings than before.
- **The second row is the important one**, because an app that says "this is fine" when it is wrong does more harm than one that asks. In set C the 12 values were 4 addressees, 3 senders and one each of kind of document, number, date, order number and currency. No total and no bank account was among them. The one wrong kind of document was an invoice taken for an order.
- Of the 24 wrong lines in set C, 21 lacked a quantity, a price or an amount (or had it inside the name), and 3 were no lines at all. No amount that was shown was wrong.
- In 4 of the 12 documents with a needless warning in set C, the only warning was that the tax number does not pass the check of its country. The numbers are invented and do not pass it.
- Correct in set C by type of document: 99 of 117 for PDF files, 120 of 134 for scans, 36 of 45 for photos and 32 of 34 for poor copies.
- After each run the weak points were repaired. The same documents then gave more: set B 304 of 313 (97%), set C 298 of 330 (90%) and 128 of 132 lines (97%); set A gives 318 of 318. **These numbers do not show how well the app reads documents it has never seen**, because the answers were known. The table shows it. How the current version reads 30 documents that are new to it was not measured again.
- One page of a scan or photo took 1.5 to 2.9 seconds (set B). A PDF that contains text takes well under a second.

### Changed bank account: 20 pairs of invoices

The earlier invoice was read and finished, then the later one was read.

| | Result, run once |
|---|---|
| Another account on the later invoice: payment stopped | 10 of 10 |
| The same account, written differently or with something else changed: wrongly stopped | 0 of 10 |
| The same account: the page says that it is the same | 10 of 10 |
| Account on the later invoice not read | 0 of 20 |

Among the ten were two digits that had changed places and an invoice on which only the IBAN was another one. 20 pairs are few: this is no promise that every changed account is found.

### Order, delivery note and invoice: 15 groups, then 20 new ones

Each column is one run on groups that the program had never seen.

| | First run, 15 groups | After the repairs, 20 new groups, run once |
|---|---|---|
| Planted differences that were found (more than delivered, more than ordered, higher price, not ordered) | 11 of 18 (61%) | 18 of 22 (82%) |
| Differences reported that are none | 4, in 3 groups | 5, in 3 groups |
| Groups with differences: all found and nothing wrong reported | 6 of 10 | 8 of 12 |
| Groups that fit: compared with both documents and nothing wrong reported | 1 of 5 | 4 of 8 |
| The page says "All lines compared: they fit" although something does not fit | the page did not say this yet | 0 of 12 |
| Lines of the invoices that the page says it could not compare | the page did not say this yet | 32 of 122 |

- **The last two rows are the important ones**: the page now says how much it has compared. In all 4 cases where a difference was missed, it said that a document or some lines were not compared.
- **It is still wrong in one point**: in 4 of the 20 groups it said that no order or no delivery note was found, although the document was there. Two orders were taken for invoices and one packing slip for an order, and once the supplier's name was misread. Only the wording was corrected afterwards: the page now says that none was recognised, and to check whether it was taken for another kind of document.
- **The 4 that were missed**: in 3 groups because of this, and in one because the lines of the delivery note were not read.
- **The 5 wrong ones**: carriage that stands on the order in other words (2), articles of different sizes that were mixed up on a delivery note with batch numbers (2), and cartons on the order that are single bags on the invoice (1).
- Only 2 of the 8 groups that fit got the full "All lines compared: they fit". In the others something was not read, or a wrong difference was reported.
- 39 lines were shown as "probably the same" under another name.

### With help from the AI

Qwen3.5 4B, one try for every field that the rules had not found on the 60 documents of sets A and B, 32 seconds per document:

- 13 of the 58 fields were on the document. It found 10 of them, gave one with a "No." in front of it, and missed 2.
- 45 were not on the document. It said so 44 times and once pointed at a wrong number.
- Its suggestions for the expense category were right in 22 of 24 examples, 16 seconds each. The examples were made together with the program, so this is only a rough guide.
- What it finds is always shown to a person first, and only if the letters are really on the document.

**Not measured:** the wording of the letters, and help from the AI on set C.

You can repeat the measurement without the pictures: `python apps/06-invoicelantern/scripts/quality.py apps/06-invoicelantern/tests/papers/b.json.gz`. The recognised characters and the right answers are included for everything above: `a`, `b`, `c`, `accounts`, `orders` (the 15 groups) and `orders2` (the 20 new ones). The current version gives more than the first runs above, except for `orders2`, which shows the last run. For set C, the pairs and the groups, the characters were recognised first, without showing a result, and then compared with the answers on the machine named above.

## How it works

```
PDF with text ──── characters and positions ────────────────────────────────┐
scan, photo, copy ─ turn upright ─ make stamps in red ink lighter ─ PP-OCRv6┤
                                     (characters and their second candidates)│
memory of suppliers (names, accounts, places) ──────────────────────────────┤
                                                                            │
  ┌─────────────────────────────────────────────────────────────────────────┘
  │
rules that pick out the fields ─ sums, check digits, second reading
  │                                │
  │                                ├─ sure
  │                                ├─ suggested correction (a person looks)
  │                                └─ not known (a person looks)
  │
other documents of the same supplier, order, delivery notes ─ warnings

AI: looks for fields that were not found (characters that are not on the document are dropped),
    suggests expense categories, improves the wording of the letter to the supplier
```

- **Why the AI does not read the amounts**: a large AI model that reads images may replace characters it cannot read with likely-looking numbers, and nobody notices the error. InvoiceLantern uses a small character recognition model instead. It gives a confidence and a second candidate for each character, and the app checks the result by calculation. All functions work without AI.
- **A forged invoice must not confirm itself**: an account counts as known only after a person has finished a document with it. Two forged invoices with the same new account do not make it known, an old date on the forged one does not help, and leaving out the tax number does not help either. Each of these has a test.
- **It keeps the reason why a value is "sure"**: each field shows why nobody has to look at it, for example "checked by sums" for the total or "check digits are right" for a tax number.
- **Corrected values are shown as suggestions**: the app suggests a correction only if exactly one correction makes the sums right. A person always has to look at it.
- **The original reading is kept**: it stays even after a person corrects the value. A finished document cannot be changed until you open it again.
- **Confidentiality**: invoices contain data about business partners and bank accounts. The app always treats them as confidential and does not send them to a commercial API. The official version of onnxruntime, used for character recognition, is set by default to send usage data to Microsoft. InvoiceLantern turns this off before loading it, and a test confirms that it is off.
- **No OpenCV**: the steps after finding the position of the characters are written with NumPy and Pillow only. The OpenCV packages contain LGPL parts, which would make it more complicated to distribute the Windows version.

## Which country's rules are in it

Sums, lines, duplicates, bank accounts and orders are checked for documents from **every** country. A table adds what a country has published about its tax numbers:

| | Checked |
|---|---|
| United Kingdom, Austria, Belgium, Denmark, Estonia, Finland, Germany, Hungary, Ireland, Italy, Lithuania, Luxembourg, Netherlands, Poland, Portugal, Slovakia, Slovenia, Sweden, Australia, New Zealand | form and check digits |
| Bulgaria, Croatia, Cyprus, Czechia, France, Greece, Latvia, Malta, Romania, Spain, Canada, India, Singapore | only the form. The screen says "no check digits published" |
| all others | nothing. The screen says "not checked" |

No check says that a number was really given to this firm. Where a country has a public register, there is a link to it.

If you choose the United Kingdom as "our country" in the settings, an invoice over £250 with VAT from a British supplier is also checked for the details that HMRC asks for ([VAT Notice 700](https://www.gov.uk/guidance/vat-guide-notice-700), section 16.3), and the import files carry the names of the British tax rates. No other country has such a list yet.

## Tests

```bash
pip install pytest playwright && playwright install chromium
python -m invoicelantern.models
pytest packages/ai-core/tests apps/06-invoicelantern/tests
```

The tests check:

- the published examples of tax numbers from 20 countries, IBAN and routing numbers, and amounts and dates in many ways of writing
- the rounding of tax, and that a value is corrected only when there is exactly one possible answer
- **a changed bank account**: that it is reported and has to be confirmed, and the ways in which a forged invoice could get around that
- **order, delivery note and invoice**: too much, too expensive, missing and extra lines, several deliveries
- that the results for the 60 test documents do not get worse than before
- that damaged files and very large images do not stop the app
- that text from a supplier cannot run as a formula in Excel, and that an exported file name cannot lead outside the folder
- that characters invented by the AI are dropped, that confidential data is not sent outside, and that the character recognition does not report anything
- the texts in the three languages, and every operation on the screen (computer and phone size)

You can make the sample documents again with `scripts/make_samples.py`.

## What it cannot do

- It misreads and misses things, see the measurement above. Company names and item names cannot be checked by calculation, so take special care with them.
- The documents used for the measurement are fictional and were made by generative AI. **It has not yet been tried on documents of a real company.**
- **The comparison with order and delivery note misses differences**: 4 of 22 in the last measurement, and it reported 5 that were none. If it says that no order or no delivery note was found, look for yourself: it may have misread the kind of document or the supplier. Use it as a help, not as the only check.
- The warning about a changed account stopped 10 of 10 in the measurement, but that is a small number of invented invoices.
- It cannot warn about the **first** invoice of a supplier: there is no account to compare it with. If a fraudster's account was once confirmed by mistake, it is known from then on. And it can only compare an account that it has read: have a look at "Bank account" on the page before you pay.
- It reads documents in English only. Handwritten documents have not been tried.
- It does not check whether a tax number or a bank account exists or whom it belongs to. It does not know the invoice rules of every country, and it does not judge whether a tax can be claimed back.
- The import files for Xero, QuickBooks Online and Sage 50 were made after the help pages of the makers. **No import into the real products was tried.** QuickBooks does not import credit notes. The file for Sage 50 only holds documents in pounds.
- It does not register anything in accounting software, make payments or send mail.
- It is meant for one person on one computer. There is no login and there are no permissions for different users.
- The double-click version is started once on a real Windows (GitHub Actions) before it is published; its screens were only operated with Wine on Linux.

## Sources and licence

Read in December 2026. The texts were used to write the rules; nothing longer than a few words was copied.

- **United Kingdom**, HM Revenue & Customs, on GOV.UK (Open Government Licence v3.0): [VAT Notice 700](https://www.gov.uk/guidance/vat-guide-notice-700) (sections 16.3 and 16.6 details of an invoice, 17.3 pro forma invoices, 17.5 rounding, 18.2 credit notes), [VAT rates](https://www.gov.uk/vat-rates), [Record keeping, Notice 700/21](https://www.gov.uk/guidance/record-keeping-for-vat-notice-70021), [Invoicing and taking payment from customers](https://www.gov.uk/invoicing-and-taking-payment-from-customers), [Check a UK VAT number](https://www.gov.uk/check-uk-vat-number). That VAT numbers can be checked with "modulus 97" also stands in the internal manual [VATAFRS2500](https://www.gov.uk/hmrc-internal-manuals/vat-agricultural-flat-rate-scheme/vatafrs2500).
- **European Union**: the forms of the numbers from the [VIES questions and answers](https://ec.europa.eu/taxation_customs/vies/#/faq) of the European Commission. The check digit rules that the member states and the United Kingdom have released, from a [document of the Austrian Ministry of Finance](https://bmf.gv.at/dam/jcr:d6794f8f-d321-43df-9840-1a841f9bf5dc/BMF_UID_Konstruktionsregeln_Stand_November%202020.pdf) (November 2020).
- **Australia**: [format of the ABN](https://abr.business.gov.au/Help/AbnFormat). **New Zealand**: Inland Revenue, Payroll Calculations and Business Rules Specification 2026 (check digit of the IRD number). **Canada**: [RC4022](https://www.canada.ca/en/revenue-agency/services/forms-publications/publications/rc4022/general-information-gst-hst-registrants.html). **Singapore**: [IRAS](https://www.iras.gov.sg/). **India**: [CBIC](https://cbic-gst.gov.in/gst-registration-rules.html).
- **Bank numbers**: the check of an IBAN is the remainder of 97 of ISO 13616 (the standard itself was not read). For the check digit of American routing numbers no official page was found, only descriptions by software makers.
- **Calling a known number when an account changes**: [Stop! Think Fraud](https://stopthinkfraud.campaign.gov.uk/protecting-your-business/) (UK government), [FBI IC3](https://www.ic3.gov/PSA/2017/PSA170504), [Scamwatch](https://www.scamwatch.gov.au/) (Australia).
- **Import files**: the help pages of [Xero](https://central.xero.com/s/article/Import-bills-and-credit-notes), [QuickBooks Online UK](https://quickbooks.intuit.com/learn-support/en-uk/help-article/import-transactions/import-bills-quickbooks-online/L4Q6QWsRw_GB_en_GB) and [Sage 50 UK](https://gb-kb.sage.com/portal/app/portlets/results/viewsolution.jsp?solutionid=250321114601443). The names of the products belong to their makers, who have nothing to do with this project. Some codes for tax rates (T1 and T5 in Sage, those of QuickBooks) were only found in secondary sources: compare them with your own program.
- The character recognition models are PP-OCRv6 and PP-LCNet from PaddleOCR (Apache-2.0). For details see [THIRD_PARTY_NOTICES](../../THIRD_PARTY_NOTICES.md).
- Code and texts are under Apache-2.0. This is a personal project, and much of the code was written with generative AI.
