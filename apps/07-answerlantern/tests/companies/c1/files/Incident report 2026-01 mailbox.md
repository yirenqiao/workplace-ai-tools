# Incident report 2026-01: mailbox of an export coordinator

Written by Aoife Kinsella and Declan Furey, 27 March 2026. Confidential.

## What happened

On Tuesday 10 March 2026 at 11.05 Fergal Hession got a mail that looked like a shared document from a haulier. He typed in his password on a false Microsoft page and then approved the message on his phone because he thought it belonged to it. From 11.09 somebody else was in his mailbox. They set up a rule that forwarded everything with the word "invoice" to an outside address.

At 14.20 Fergal had doubts and rang Declan. By 14.31 the account was blocked, all sessions were ended and the password was changed.

## What was affected

- 212 messages were forwarded, 9 of them with personal data (names, phone numbers, two passport copies)
- 3 customers, 1 haulier
- No sign of access to Harbourline or the file server. We looked at the sign-in log and the mailbox log in Microsoft 365. The firewall log no longer went back far enough to be of use when we thought of it.

## Who was told

| When | Who | By |
| --- | --- | --- |
| 10 March, 15.00 | Gráinne Mulcahy | Aoife |
| 11 March | the three customers and the haulier, by phone and in writing | Niamh |
| 12 March, 10.30 | Data Protection Commission | Aoife |
| 13 March | the two people with the passport copies | Aoife |

## What we do about it

| No. | Measure | Who | By | State |
| --- | --- | --- | --- | --- |
| 1 | Number matching in the Authenticator app | Declan | 13 March | done |
| 2 | Block forwarding to outside | Declan | 13 March | done |
| 3 | Reminder to all staff | Sinéad | 20 March | done |
| 4 | Practice phishing mails twice a year | Declan | September | open |
| 5 | Passport copies no longer by mail, only by upload to Harbourline | Eoin | 30 April | done 24 April |
| 6 | Keep firewall logs longer | Declan | June | open |

## What went well

Bank details are always checked by phone, so nobody paid a false invoice.
