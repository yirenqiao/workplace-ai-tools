# KamiZero – how to use it

## What it is

KamiZero turns invoices, orders, delivery notes and receipts that arrive on paper or as PDF into figures.

What takes time is not the typing but looking everything over again. Whatever can be checked by calculation or by a check digit is not shown to you. **You only see the places that could not be checked.**

**There will always be misreadings.** A person has to check before paying or filing. Ask a tax adviser or the tax office about tax questions.

Neither the pictures nor the figures leave your PC.

## Start

### Windows

1. Right-click `KamiZero-windows.zip` and choose “Extract All”.
2. Double-click `Start_KamiZero.bat` in the extracted folder.
3. Your browser opens and the first set-up begins.

> If “Windows protected your PC” appears, choose “More info” → “Run anyway”. It appears because this program was made by one person and is not signed.

To finish, close the black window.

### First set-up (once)

1. The program checks how fast your PC is. The result is not sent anywhere.
2. It suggests an AI model for this PC. Nothing is downloaded before you press “Download”.
3. **You do not need AI.** With “Start without AI” you can read, check and export everything. The AI only helps to look for missing fields, to suggest account titles and to polish letters.

The Windows version contains the part that reads letters. If you run it from source, press “Download” on the page (38 MB, once).

## Try it in five minutes

There are 11 files that a made-up company, みなと台精工, received. Reading them takes 30 seconds to a minute.

1. Open **Papers**. There are 13: one PDF held three delivery notes that were scanned together, and it was split.
2. Open **Only what matters**. More than 150 values were read, and 4 need your eyes. Compare with the picture and press Enter if it is right.
3. In `scan_003.jpg` one digit of the tax is damaged. The program says that it reads “15,500”, that the sums are wrong with it, and which value makes them right.
4. In Papers, press **Warnings**.
    - `ひばり運輸_12月分.pdf`: another bank account than last month, a common trick of forged invoices.
    - `scan_004.jpg`: the same invoice that came as a PDF before. It would have been paid twice.
    - `scan_002.jpg`: the tax was rounded line by line, which is not allowed on a qualified invoice.
5. Press “Finish the 6 without warnings”.
6. Get the Excel file under **Hand on**.
7. Take a photo of a receipt of your own and put it in with “Choose papers”.

![Only what matters](img/en/look.png)

## Use it for your company

1. In Settings, press “Remove the sample”.
2. In Settings, write the name of your company under “Names of your company”. Papers that are addressed to someone else are then reported.
3. Put PDFs, scans or photos into Papers. You can choose several or drop them on the page.
4. Go through “Only what matters”, then look at the papers with warnings one by one.
5. Get the finished papers under Hand on.

## The pages

### Papers

![Papers](img/en/papers.png)

- Readable: PDF (up to 60 pages), JPEG, PNG, TIFF, WebP, BMP, up to 30 MB each.
- The three boxes at the top show how many places to look at, how many papers need nothing, and how many are finished.
- Papers with a red line have a warning. They cannot be finished all at once.

### One paper

![A misreading that the sums revealed](img/en/repaired.png)

- The paper is on the left, the fields on the right. Green frames show what was read, thick orange frames what you should look at.
- When you correct a field, everything is calculated again at once.
- **Choose a field, then click the letters on the paper** to fill it in. No typing.
- “checked by sums”, “check digit is right” and “same in two places” beside a field say why nobody has to look at it.
- After “Finish” the paper cannot be changed. Press “Edit again” to change it.

### What is noticed

| Shown | Meaning | What to do |
|---|---|---|
| tax does not add up | Not the amount times the rate, whichever way it is rounded | Look at the paper. Correct a misreading, or ask the vendor |
| tax rounded line by line | The tax was calculated for each line and added up. It may be rounded only once per rate on an invoice | Ask for a corrected invoice |
| registration number wrong | It fails the test with its check digit | Look at the paper and check on the site of the tax agency |
| no registration number | The seller is not registered or forgot it. A guide to the share that can be deducted is shown | Ask the vendor or your tax adviser |
| bank account changed | Different from the last invoice of this vendor | Call **a number you already know**, not the one on the paper or in the mail |
| came twice | A paper with the same number and amount exists | Do not pay twice |
| addressed to someone else | Different from “Names of your company” | Check whether it was misdirected |

If the tax or a number is wrong, there is a letter to the vendor at the bottom of the page. The program does not send it.

### Hand on

![Hand on](img/en/out.png)

- **Excel**: one sheet with a row per paper, one with all lines.
- **CSV**: choose the columns in the import of your accounting program. Nothing is registered automatically.
- **Folder for electronic invoices**: the original files with names like “20261130_ひばり運輸㈱_175945.pdf” and an index book, so that they can be searched by date, amount and vendor. Measures against changes and deletion, such as written office rules, are needed as well.

### Known vendors

From finished papers the program remembers names, registration numbers, places you pointed at and account titles. Press “Forget” if it learned something wrong.

### Savings

An **estimate**: assumed typing time (3 minutes per paper plus 0.4 minutes per line) minus the time you really spent on the page. You can change the assumptions on the Savings page.

## When something goes wrong

| Problem | What to do |
|---|---|
| It stays at “waiting” | The part that reads letters is missing. Press “Download” on the page. (PDFs that contain letters are read without it.) |
| Too many places to look at | Slanted or dark photos and faint copies are hard. Take the photo from straight above in good light, or scan at 300 dpi |
| Lines are missing | The program says that the lines do not add up. Add them in the empty row at the bottom |
| Two papers became one | The pile was split wrongly. Put them in as single files |
| “This paper is finished” | Press “Edit again” first |
| The AI is slow | Reading and checking work without it |

## Where the data is

`%LOCALAPPDATA%\GenbaAI\kamizero` holds the files you put in, what was read, and your corrections. To remove everything, delete this folder and the extracted folder.

## What it cannot do

- Handwriting was not tried. Vertical text is read only in part.
- It does not check whether a registration number exists.
- It does not meet the rules for scanning paper and throwing it away (スキャナ保存). Keep the paper.
- It does not pay, register anything in an accounting program, or send mail.
- It has not been tried on papers of a real company. The README says how accurate the reading was.
