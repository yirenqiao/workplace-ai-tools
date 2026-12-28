# InvoiceLantern – how to use it

## What it is

InvoiceLantern checks an invoice **before you pay it**, so that you do not pay a wrong sum, pay twice, or pay into a fraudster's account. It reads invoices, credit notes, orders, delivery notes and receipts in English, from any country, as PDF, scan or photo.

What takes time is not the typing but looking everything over again. Whatever can be checked by calculation or by a check digit is not shown to you. **You only see the places that could not be checked.**

**There will always be misreadings.** A person has to check before paying. The program gives no tax advice: whether a tax can be claimed back is a question for your accountant.

Neither the pictures nor the figures leave your PC.

## Start

### Windows

1. Right-click `InvoiceLantern-windows.zip` and choose “Extract All”.
2. Double-click `Start_InvoiceLantern.bat` in the extracted folder.
3. Your browser opens and the first set-up begins.

> If “Windows protected your PC” appears, choose “More info” → “Run anyway”. It appears because the program is not signed.

To finish, close the black window.

### First set-up (once)

1. The program checks how fast your PC is. The result is not sent anywhere.
2. It suggests an AI model for this PC. Nothing is downloaded before you press “Download”.
3. **You do not need AI.** With “Start without AI” you can read, check, compare and export everything. The AI only helps to look for missing fields, to suggest expense categories and to polish letters.

The Windows version contains the part that reads letters. If you run it from source, press “Download” on the page (38 MB, once).

## Try it in five minutes

There are 17 files that a made-up wholesaler, Brackenmoor Trading Ltd, received from suppliers in four countries. Reading them takes about a minute.

1. Open **Documents**. There are 19: one PDF held three delivery notes that were scanned together, and it was split.
2. Press **Warnings** and open `Quillmere_2026-12.pdf`. The bank account differs from the one of last month. The program stops and says what to do: call the supplier on a number that you already know. You can only finish the document after you have written down who confirmed the new account.
3. Open `Northmere_NP-30418.pdf`. Order, delivery note and invoice stand side by side: 80 boxes are billed and 64 were delivered, the price is higher than ordered, and one line was never ordered. At the bottom of the page there is a letter to the supplier about it.
4. `scan_004.jpg` is an invoice that came as a PDF before. It would have been paid twice.
5. In `scan_003.jpg` one digit of the tax is damaged. The program shows which value makes the sums right.
6. `Merrow_Spares_5512.pdf` says 04/12/2026 and “$”. Nothing on the document tells which day and which dollar that is, so the program asks you.
7. Open **Only what matters** to go through all uncertain places one after the other. Compare with the picture and press Enter if it is right.
8. Press “Finish the … without warnings” in Documents, and get the Excel file under **Hand on**.

![Only what matters](img/en/look.png)

## Use it for your company

1. In Settings, press “Remove the sample”.
2. In Settings, write the name of your company under “Names of your company”. Documents that are addressed to someone else are then reported.
3. Choose “Our country” if you like. For the United Kingdom the program then also checks what HMRC asks for on an invoice from there, and fills in the names of the tax rates in the import files. Documents from all countries are read either way.
4. Put PDFs, scans or photos into Documents. You can choose several or drop them on the page. Put in your orders and delivery notes too: they are compared with the invoice that carries the same order number.
5. Go through “Only what matters”, then look at the documents with warnings one by one.
6. Get the finished documents under Hand on.

## The pages

### Documents

![Documents](img/en/papers.png)

- Readable: PDF (up to 60 pages), JPEG, PNG, TIFF, WebP, BMP, up to 30 MB each.
- The three boxes at the top show how many places to look at, how many documents need nothing, and how many are finished.
- Documents with a red line have a warning. They cannot be finished all at once.

### One document

![A misreading that the sums revealed](img/en/repaired.png)

- The document is on the left, the fields on the right. Green frames show what was read, thick orange frames what you should look at.
- When you correct a field, everything is calculated again at once.
- **Choose a field, then click the letters on the document** to fill it in. No typing.
- “checked by sums”, “check digits are right” and “same in two places” beside a field say why nobody has to look at it. “not checked: no rule known” beside a tax number means what it says: no country rule for this number was found, so only the letters were read.
- After “Finish” the document cannot be changed. Press “Edit again” to change it.

### Another bank account than last time

![The bank account has changed](img/en/account.png)

A fraudster who has read your email sends an invoice that looks right, only with another account. The program remembers the accounts of the documents that you have finished. If a new document has another one, it cannot be finished until you have confirmed the account:

1. Do not pay yet.
2. Call the supplier on a number that you **already** know, from an old invoice or your contract. Do not use the number on this document or in the email that came with it.
3. Let them read out the new account and compare it figure by figure.
4. Write down who confirmed it.

Under “Bank account” the page always says what the comparison found:

- **The same account as on the document of …**: nothing has changed.
- **This is the first account that the program sees of this supplier**: there is nothing to compare it with. Check it yourself.
- **bank account not read** (a warning at the top): the account could not be read, or only in part. Compare it yourself and type in what is missing.
- **Stop: another bank account than last time**: see above.

If a document names an old and a new account, the new one has to be confirmed.

### Order, delivery note and invoice

![Order, delivery note and invoice side by side](img/en/compared.png)

The documents belong together by the order number, wherever it is printed. If it is missing on one of them, documents of the same supplier with the same goods are put together, and the page says so. Goods that came in several parts, on one delivery note or on several, are added up.

**The box at the top says how much was compared:**

- **All lines compared (6): they fit.** Every line of the invoice was compared with the order and the delivery note.
- **All lines compared (6). Lines that do not fit: 2.** They are marked in the table and described under “Noticed”.
- **Lines compared: 4. Lines that could not be compared: 2.** Under each of these lines the reason is given, for example a quantity that was not read, with a link to the document. Correct it there, and the line is compared again.
- **No order was recognised for this invoice**, or no delivery note: this part was not compared. If there is one, look whether it was taken for another kind of document, and correct the kind. Other orders to the same supplier are listed below, if there are any.

Suppliers and customers often use different words for the same goods. The article code counts first, then the name together with quantity and price. If that is not certain, the line says **Probably the same** and shows the other name: compare the two yourself. Carriage may also stand in a sentence on the order.

### What is noticed

| Shown | Meaning | What to do |
|---|---|---|
| bank account changed | Different from the earlier documents of this supplier | See above |
| bank account not read | The supplier has a known account, but the one on this document could not be read, or only in part | Compare it yourself and type it in |
| came twice | There is a document of this supplier with the same number and the same day or amount | Do not pay twice |
| not all lines compared, a line may be missing | A name, quantity or price could not be read, or the lines do not add up to the amount of the invoice | Look at the box “Compared with order and delivery” |
| billed more than delivered / than ordered, price higher than ordered, not on the order | The invoice does not fit the order or the delivery notes | Ask the supplier. The letter at the bottom of the page is ready |
| tax does not add up | Not the amount times the rate, whichever way it is rounded | Look at the document. Correct a misreading, or ask the supplier |
| tax on part of it only | The tax fits only some of the lines | Look whether the other lines are free of tax |
| total or lines do not add up | The parts give another sum | A line was not read, or the document is wrong |
| tax number wrong | It fails the check digits that its country has published | Look at the document. A made-up number is a warning sign |
| no tax number | Tax is charged, but the number is missing | Ask the supplier |
| IBAN wrong, routing number wrong | The check digits do not fit | Do not pay to it. Ask the supplier on a number you know |
| due before issued | The day to pay is before the day of the invoice | Ask the supplier |
| not an invoice | A pro forma invoice, quotation, order or statement | Do not pay it as if it were an invoice |
| addressed to someone else | Different from “Names of your company” | Check whether it was misdirected |

There is a letter to the supplier at the bottom of the page. The program does not send it. A changed bank account is never mentioned in it: whoever sent the wrong account would answer the letter.

### Hand on

![Hand on](img/en/out.png)

- **Excel**: one sheet with a row per document, one with all lines.
- **CSV**: choose the columns in the import of your accounting program.
- **Import files for Xero, QuickBooks Online and Sage 50 (UK)**: made after the help pages of the makers. No import into the real programs was tried. Start with one or two documents. If a program knows accounts by number, begin the expense category with it: “429 General expenses”.
- **Archive**: the original files with names like “2026-11-30_Quillmere-Logistics-Ltd_1047.30-GBP.pdf” and an index, so that they can be found by date, amount and supplier. How long and in which form you have to keep invoices depends on your country.

### Known suppliers

From finished documents the program remembers names, tax numbers, bank accounts, places you pointed at and expense categories. Press “Forget” if it learned something wrong.

### Savings

An **estimate**: assumed typing time (3 minutes per document plus 0.4 minutes per line) minus the time you really spent on the page. You can change the assumptions on the Savings page.

## When something goes wrong

| Problem | What to do |
|---|---|
| It stays at “waiting” | The part that reads letters is missing. Press “Download” on the page. (PDFs that contain letters are read without it.) |
| Too many places to look at | Slanted or dark photos and faint copies are hard. Take the photo from straight above in good light, or scan at 300 dpi |
| Lines are missing | The program says that the lines do not add up. Add them in the empty row at the bottom |
| Two documents became one | The pile was split wrongly. Put them in as single files |
| Order and invoice are not compared | They need the same order number. Correct “Order number” on the invoice or “Number” on the order |
| “This document is finished” | Press “Edit again” first |
| The AI is slow | Reading and checking work without it |

## Where the data is

`%LOCALAPPDATA%\GenbaAI\invoicelantern` holds the files you put in, what was read, and your corrections. To remove everything, delete this folder and the extracted folder.

## What it cannot do

- It reads documents in English. Handwriting was not tried.
- It does not check whether a tax number or a bank account exists, or whom it belongs to. A link leads to the public register where a country has one.
- It does not judge whether a tax can be claimed back, and it does not know the rules of every country for invoices.
- It does not pay, register anything in an accounting program, or send mail.
- It has not been tried on documents of a real company. The README says how accurate the reading was.
