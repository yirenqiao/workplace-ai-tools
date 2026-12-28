AnswerLantern finds the answers to a customer's security questionnaire in the company's own documents, and shows the sentence. A person decides, and only the answer cells of the Excel, Word or CSV file are filled in. This version replaces the first one, which was made for a Japanese rating scheme.

- Extract `AnswerLantern-windows.zip` and double-click `Start_AnswerLantern.bat`. Nothing else has to be installed.
- User guide: `AnswerLantern_manual_en.pdf`. The interface is in English, Japanese and Chinese. Documents and questionnaires are read in English.
- Finding questions and passages, earlier answers, the last look, the plan and filling in the file work without AI. A model installed with LocalMind or another app is used as it is.
- Data of the first version is not taken over. Its file stays where it is (`answerlantern.db`).
- All companies, people and customers in the samples are made up.
- It gives no certificate and does not say that a company is secure. It never proposes a "yes": on companies it had not seen, the right document was on the screen for 9 of 10 questions (with AI), but where it took the answer for fully shown, that was wrong in 4 of 10 cases.
- The self-check follows the order of the NIST Cybersecurity Framework 2.0 and has nothing to do with NIST or the NCSC.
- The program is not signed. If "Windows protected your PC" appears, choose "More info", then "Run anyway".
- Generative AI was used in the development.

Before this release, GitHub started the package on a real Windows and it answered in English. Longer use was only checked with Wine on Linux. If it does not run on your Windows, please open an issue with the message you see.
