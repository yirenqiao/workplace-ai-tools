# KamiZero

**Turn invoices on paper and in PDF files into checked figures.** KamiZero reads invoices, orders, delivery notes and receipts. It checks them by calculation and by the check digit of the registration number. A person only looks at the places that could not be checked.

KamiZero is built for Japanese papers and Japanese tax rules. It checks consumption tax and "qualified invoices", the type of invoice that a buyer in Japan needs to deduct consumption tax. The interface is in English, Japanese and Chinese. The sample papers are Japanese.

日本語: [README.ja.md](README.ja.md)

![A misread tax amount, found by calculation: it reads 15,500, but 15,600 makes the sums right](docs/img/en/repaired.png)

Manual: [English](docs/manual.en.md) / [日本語](docs/manual.ja.md) / [中文](docs/manual.zh.md) (PDF files are in [Releases](https://github.com/yirenqiao/workplace-ai-tools/releases))

> There will always be misreadings. A person has to check the figures before a payment or a tax return. Ask a tax adviser or the tax office about tax questions.

## What it does

1. **Reads.** It reads PDF files, scans, phone photos and fax images. It turns photos that are sideways or upside down. If many sheets were scanned into one PDF, it splits them into single sheets.
2. **Checks by calculation.** It checks whether the lines, the consumption tax for each rate and the total add up. If one misread character makes the sums wrong, it also tries the second most likely character. It then shows, for example, that it read 15,500 but that 15,600 makes the sums right.
3. **Shows only what needs a look.** It cuts out only the places it is not sure about and shows them one by one. If the value is right, press Enter to go to the next one. You do not have to look at everything again.
4. **Also notices errors on the paper itself.** It reports:
   - a wrong tax amount
   - tax that was rounded line by line (not allowed on a qualified invoice)
   - a wrong registration number (the number that a seller registered for qualified invoices prints on them: T and 13 digits)
   - a due date before the issue date
   - **the same invoice received twice**
   - **a bank account that differs from the last time** (a method used in payment fraud)
   - a paper addressed to someone else

   It also writes the text of an email that asks the vendor to check.
5. **Remembers vendors.** It remembers company names that a person has confirmed, places on the paper that a person has pointed at, and account titles for bookkeeping. Next time there is less to look at.
6. **Hands the data on.** It exports Excel, CSV and a folder for storing electronic invoices. The folder has file names in the form "date_vendor_amount" and an index book. This follows the examples in the questions and answers of Japan's National Tax Agency.
7. **Shows how many minutes were saved.** This is an **estimate**: an assumed typing time (3 minutes per sheet plus 0.4 minutes per line) minus the seconds really spent on the screen. You can see the formula and the assumptions on the screen, and change them.

![The page "Only what matters": one cut-out from an invoice where a seal covers the company name](docs/img/en/look.png)

## Running it

Windows: extract the zip file and double-click `Start_KamiZero.bat`. The part that reads characters is included.

From source:

```bash
pip install -e packages/ai-core -e apps/06-kamizero
python -m kamizero
```

The browser opens `http://127.0.0.1:8770/`. It contains 11 files (13 sheets) that a fictional company received. When you run it from source, download the part that reads characters (38 MB) once, with the button on the screen or with `python -m kamizero.models`. PDF files that contain text can be read without it.

## Measured results

Measured on December 24, 2026, on a cloud computer without a GPU (4 cores, 15.7 GB of memory).
A generative AI that had not seen the program made two sets of papers of fictional companies, 30 sheets each (PDF files, scans, phone photos and fax-like images, some with errors made on purpose). One set was used for tuning during development. The other set was used **only once**, after the rules were fixed.

**Result of that one run** (the 30 sheets not used for tuning, without AI):

| | Result |
|---|---|
| Sender, registration number, number, date, due date, addressee, total, tax and kind of paper are correct | 210 of 249 (84%) |
| Wrong, among the values the app marked as "no need to check" | 3 of 185 (1.6%) |
| Bank account is correct | 48 of 48 |
| Figures in the lines (quantity, unit price, amount) are correct | 175 of 217 (81%) |
| Wrong, among those line figures marked as "no need to check" | 5 of 168 (3.0%) |
| Item name is correct | 91% |
| Places a person has to look at, per sheet | 2.3 (0 for 7 of the sheets) |
| Noticed the 7 sheets with errors made on purpose | all 7 |

- **The second row is the important one.** A misreading alone is less harmful than an app that says "this is fine" when it is wrong. The 3 missed errors were 2 company names and 1 addressee. There were 0 among amounts, dates, registration numbers and tax.
- Correct by type of paper: 72 of 79 for original PDF files, 93 of 111 for scans, 33 of 44 for photos and 12 of 15 for fax-like images. The app is weak with photos and faxes.
- After seeing the results, the weak points that were found were fixed. The current version gets 94% on these 30 sheets (0.5% missed errors) and 97% on the 30 sheets used for tuning (0.4%). These numbers were measured after seeing the answers, so they do not show how well the app reads papers it has never seen.
- An image takes 2 to 4 seconds per sheet. A PDF that contains text takes 0.1 seconds or less.

**With help from the AI** (Qwen3.5 4B, one try for each of 17 fields that the rules could not find in the 60 sheets above, about 10 seconds per sheet):

- Of the 5 fields that are written on the paper, it found only 2. (One of them included the heading "注番", meaning order number. The app now removes this.)
- For the 12 fields that are not on the paper, it answered "not there" all 12 times.
- It was also asked to look for fields that had been read, but not with certainty. It made more errors than the rules, for example by giving the addressee as the sender. This was dropped.
- Its suggestions for account titles were right in 14 of 15 examples written by the author. The number is small, so this is only a rough guide.

In short, the AI has a small role in this app. The accuracy comes from the calculations and the check digit.

You can repeat the measurement without the images: `python apps/06-kamizero/scripts/quality.py apps/06-kamizero/tests/papers/b.json.gz`. The recognised characters and the correct answers for all 60 sheets are included.

## How it works

```
PDF with text ──── characters and positions ───────────────────────────────┐
scan, photo, fax ─ turn upright ─ make red seal ink lighter ─ PP-OCRv6 ────┤
                                    (characters and their second candidates)│
memory of vendors ─────────────────────────────────────────────────────────┤
                                                                           │
  ┌────────────────────────────────────────────────────────────────────────┘
  │
rules that pick out the fields ─ sums, check digit, second reading
                                   │
                                   ├─ sure
                                   ├─ suggested correction (a person looks)
                                   └─ not known (a person looks)

AI: looks for fields that were not found (characters that are not on the paper are dropped),
    suggests account titles, improves the wording of the email to the vendor
```

- **Why the AI does not read the amounts**: a large AI model that reads images may replace characters it cannot read with likely-looking numbers, and nobody notices the error. KamiZero uses a small character recognition model instead. It gives a confidence and a second candidate for each character, and the app checks the result by calculation. All functions work without AI.
- **It keeps the reason why a value is "sure"**: each field shows why nobody has to look at it, for example "checked by sums" for the total or "check digit is right" for the registration number.
- **Corrected values are shown as suggestions**: the app suggests a correction only if exactly one correction makes the sums right. A person always has to look at it.
- **The original reading is kept**: it stays even after a person corrects the value. A finished paper cannot be changed until you open it again.
- **Confidentiality**: invoices contain data about business partners and bank accounts. The app always treats them as confidential and does not send them to a commercial API. The official version of onnxruntime, used for character recognition, is set by default to send usage data to Microsoft. KamiZero turns this off before loading it, and a test confirms that it is off.
- **No OpenCV**: the steps after finding the position of the characters are written with NumPy and Pillow only. The OpenCV packages contain LGPL parts, which would make it more complicated to distribute the Windows version.

## Tests

```bash
pip install pytest playwright && playwright install chromium
python -m kamizero.models
pytest packages/ai-core/tests apps/06-kamizero/tests
```

The tests check:

- the rounding of tax, the check digit, and the dates of the transitional tax rules
- that a value is corrected only when there is exactly one possible answer
- that the results for the 60 sheets do not get worse than before
- that damaged files and very large images do not stop the app
- that text from a vendor cannot run as a formula in Excel
- that an exported file name cannot lead outside the folder
- that characters invented by the AI are dropped
- that confidential data is not sent outside
- that the character recognition part does not report anything
- that the texts in the three languages are complete
- every operation on the screen (computer and phone size)

The 11 sample files are also read on a real Windows (GitHub Actions).

You can make the sample papers again with `scripts/make_samples.py`.

## What it cannot do

- It misreads and misses things. As measured above, 1.6% of the fields marked as "no need to check" were wrong. Company names and item names cannot be checked by calculation, so take special care with them.
- The papers used for the measurement are fictional and were made by generative AI. **It has not yet been tried on papers of a real company.**
- Handwritten papers have not been tried. On papers with vertical text, it can read only some parts, such as headings.
- For the registration number, it only checks the form and the check digit. It does not check whether the number exists or whether the name matches. Please check this on the [site of the National Tax Agency](https://www.invoice-kohyo.nta.go.jp/). No official document was found that says whether the same check works for the numbers of sole proprietors. For this reason the screen says "If it belongs to a company".
- It does not meet the requirements of "scanner storage" (スキャナ保存), the Japanese rules for scanning papers and throwing them away, such as time stamps. The folder for electronic invoices also needs separate measures against changes and deletion, such as written office rules.
- It does not register anything in accounting software, make payments or send mail.
- The time saved is an estimate, calculated from assumptions.
- It is meant for one person on one computer. There is no login and there are no permissions for different users.
- The double-click version has only been checked with Wine on Linux. The check of the screens on a real Windows is still to be done.

## Sources and licence

- These rules were checked against the following documents (checked on December 24, 2026):
  - Rounding of tax: National Tax Agency, Q&A on the invoice system (インボイス制度に関するQ&A), question 57.
  - Transitional rules: guidance on the 70%, 50% and 30% deductions after the fiscal 2026 tax reform (the share of the tax that a buyer can deduct when the seller is not registered).
  - Storage of electronic invoices: questions and answers on the law on electronic books, electronic transactions (電子帳簿保存法一問一答（電子取引関係）), questions 19 and 50.
  - Check digit: Article 2 of the ministerial order on corporate numbers (法人番号の指定等に関する省令).
- The character recognition models are PP-OCRv6 and PP-LCNet from PaddleOCR (Apache-2.0). For details see [THIRD_PARTY_NOTICES](../../THIRD_PARTY_NOTICES.md).
- Code and texts are under Apache-2.0. This is a personal project, and much of the code was written with generative AI.
