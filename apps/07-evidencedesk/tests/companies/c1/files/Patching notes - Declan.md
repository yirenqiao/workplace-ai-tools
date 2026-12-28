# Patching and housekeeping, 2026

Newest on top. DF

### Wed 9 December
December updates released last night. Pilot group (me, Aoife, Leanne, two at the Quay) got them today.

### Wed 2 December
Intune report before the Christmas rush: 33 of 36 Windows machines have the November updates. The three that don't:
- RF-P09 warehouse label PC: Windows 10, gets nothing any more. The label program does not run on 11, supplier says new version in February. It is off the internet since 20 October (own VLAN, talks only to the printer and the file share).
- RF-L07 Shane and RF-L22 Robert S: still on 24H2, the 25H2 upgrade failed twice because the disk is full. Shane "will bring it in". He has said this since November.

### Tue 17 November
DR question from Aoife: no, I cannot promise two days for the file server if the hardware is gone. We have no spare server. More like four or five days until Dell deliver.

### Sun 18 October
Server Sunday. RATH-DC01, RATH-FS01, RATH-APP01 patched and rebooted, all up by 14.20. Nore did the FortiGate remotely at the same time, now on 7.4.9. UPS battery swapped, old one goes to the recycling yard.

### Mon 5 October
Defender: one alert on RF-P03 (Claire had found herself a free "PDF converter"). Quarantined, machine reinstalled the same day. All other machines green. Defender for Business is on all 36 PCs and laptops and on the three servers, I get the alerts by mail and look every morning.

### Thu 20 August
NAS is full again. Cut the backup chain from 35 to 21 days so that the jobs run through. Need bigger disks, about 1,900 euro.

### Thu 11 June
DMARC on quarantine at last. Only complaint: the franking machine's status mails.

### Fri 13 March
After Fergal's thing: Authenticator with number matching for everybody, forwarding to outside blocked for the whole tenant.

### Mon 9 February
Screen lock after 10 minutes pushed to all machines through Intune. Not on the two warehouse PCs, Mick would kill me.

### How it works (so that somebody else can do it)
Updates are tried on the pilot group from Wednesday after Patch Tuesday, everyone else gets them seven days later, forced restart after another three. Servers on the third Sunday of the month. Phones: whatever Apple/Samsung push, Intune blocks mail if the phone is more than 60 days behind.
