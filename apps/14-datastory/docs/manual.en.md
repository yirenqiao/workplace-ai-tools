# DataStory manual

## What it is

DataStory turns an Excel or CSV table into a **web article whose charts move as you scroll**.

Pages of plain numbers are rarely read. DataStory looks for the changes worth telling, such as a sudden drop, one group overtaking another, or a group moving against the trend, and drafts an article with headings, charts and text. The result is one HTML file that opens with a double click.

A program calculates every number in the article. **Press any number to see which cells it comes from and how it was calculated.** When you change the text, its numbers are checked against the table at once.

The table does not say why something happened. Finding out and writing down the reasons is for people.

## Start

### Windows

1. Right-click `DataStory-windows.zip` and choose "Extract All".
2. Double-click `Start_DataStory.bat` in the extracted folder.
3. The browser opens and the first setup begins.

> If "Windows protected your PC" appears, choose "More info" and then "Run anyway". It appears because this is a personal project without a signature.

To quit, close the black window.

### First setup (once)

1. The program checks the PC. The result is not sent anywhere.
2. It recommends an AI model that fits the PC. Nothing is downloaded until you press the download button.
3. **You do not need AI.** With "Start without AI" you can still make articles, check numbers and export. The AI only helps with the wording.

## Try it in five minutes

The program contains the visitors of the sights of a fictional harbour town.

1. On the page "Articles", press **"Use this sample"** under "Sights of a harbour town".
2. You see how the table was read. Press **"Make the article"**.
3. The text is on the left, the finished article on the right. Scroll the right side: the chart follows the text.
4. Press an underlined number on the right. You see the formula and the original rows.
5. On the left, in "Chapter 3: sudden change", change the first paragraph to "In June 2024, the Morning market had 17,861 visitors."
6. A red note appears. 17,861 is a true number from the table, but it belongs to the aquarium, not the market. Press **"Change to 7,814 people"** to put it right.
7. Press **"Export as HTML"** and open the saved file.

![Checking a number](img/en/check.png)

## Use your own table

### 1. Add the table

Drop an `.xlsx` or `.csv` file onto the dotted frame. These shapes work:

| Shape | Example |
|---|---|
| One record per row | date, shop, product, amount |
| Months or years down the side | month, shop, sales |
| Months or years across the top | shop, FY2022, FY2023, FY2024 |
| Groups across the top | month, East shop, West shop, South shop |
| No dates at all | school, meals, leftover rate |

Title rows, "Unit: thousand yen", total rows, merged cells, Japanese era years and full-width digits can stay. The original file is not changed.

### 2. Check how it was read

![How the file was read](img/en/read.png)

- **The number the article is about**: choose when there are several, such as sales and visitors.
- **Unit**: write it here when the table does not say it.
- **How to combine**: "Add up" for sales and counts, "Average" for rates and prices, "As of that date" for population and stock. If this is wrong, the numbers mean something else. Please look at it every time.
- **What was tidied up**: the totals that were left out and the spellings that were unified. A total that does not add up is reported here too.

### 3. Edit the text

Every text on the left can be changed. When you stop typing, it is saved and its numbers are checked.

| Note | Meaning | What to do |
|---|---|---|
| belongs to "…" | the number of another group, such as another shop | correct the number |
| belongs to (a period) | the wrong period | correct the period or the number |
| the direction is the other way round | right number, wrong direction | correct the word |
| wrong unit or a factor of ten | thousand and million, percent and points | correct it |
| does not agree with the table | cannot be calculated from the table | correct it, or give a source |
| the table does not say why (yellow) | the text says "because of …" | keep it only if you checked it elsewhere |

For **a number that is not in the table** ("opened 52 years ago"), press "It is from outside the data" and write who checked it, and how. It gets a dotted line in the article, and pressing it shows your note.

Move chapters with ↑ and ↓, remove them with "Take out", and add others from "Also found".

### 4. Rewrite with AI (optional)

"Rewrite with AI" changes the wording of the present text. The AI does no arithmetic. Sentences that do not agree with the table, invent a reason, or lose a name or number are not used, and the original stays. What was rejected, and why, is shown below each text. Texts that you changed yourself are left alone.

On a PC without a GPU it takes 20 seconds to a minute per chapter.

### 5. Export

![The finished article](img/en/article.png)

- You cannot export while a number disagrees with the table.
- The result is one HTML file. It opens without the internet. Send it by mail, put it into a shared folder or publish it on a web site.
- With **"Put the original rows into the file"**, readers can calculate the numbers again on their own screen. Only the columns that the article uses are included. **Before you show the article outside your company, consider whether the rows may be seen, and switch this off if not.** The cell addresses and formulas stay.
- "List of numbers (CSV)" holds every number of the article with its calculated value and cells, for a colleague who checks it.

## For your readers

- "Stop the motion" stops the animation. For people who set their device to reduce motion, nothing moves from the start.
- Every chart is also available as a table. Keyboard and screen readers work.
- The colours were chosen so that people with different colour vision can tell them apart. The line that matters is also thicker and carries its name.

## When something is wrong

| Problem | What to do |
|---|---|
| "No table was found" | The file needs a row of headings and at least two rows of numbers. Sheets with only charts, and pictures of tables, cannot be read |
| The columns of the shops are treated as different measures | Choose "parts of one thing" under "The columns of numbers are" |
| A correct number turns red | It cannot be checked unless the sentence says whose number it is, and when. Add the name and the period. If it stays red, use "It is from outside the data" and give the reason |
| The last month is missing | A month with only part of its days is left out, because the comparison would be unfair. It is listed under "What was tidied up" |
| The AI does not work | Carry on without it. The text comes from the program's fixed sentences |

## Where the data is

- Windows: `%LOCALAPPDATA%\GenbaAI`
- Linux, macOS: `~/.local/share/genba-ai` or similar (shown on the page "Settings")

Deleting an article also deletes its file, if no other article uses it.
