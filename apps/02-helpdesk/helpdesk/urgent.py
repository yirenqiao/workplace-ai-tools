"""Emergencies: found by fixed rules, answered by fixed cards that people wrote. AI never answers them.

The local model may read the text as well, but it can only raise an alarm, never cancel one.
A false alarm costs a phone call, a missed one costs an incident, so the rules lean towards the alarm.
"""
from __future__ import annotations

import json
import re
import unicodedata
from pathlib import Path

from . import urgent_ja_zh

CARDS = json.loads((Path(__file__).resolve().parent / "urgent_cards.json").read_text(encoding="utf-8"))
KINDS = tuple(CARDS)

# Every rule is a list of word groups that all have to occur somewhere in the text, in any order: people in a hurry
# do not write in the order that a longer pattern would expect. The text is read without apostrophes ("cant", "didnt").
_THING = (r"\b(?:laptop|notebook|macbook|phone|mobile|handset|iphone|ipad|tablet|pc|usb(?: ?stick| key| drive)?|memory stick|pen ?drive|hard ?drive|sd card|pass|badge|fob|lanyard|(?:key|swipe|access|id|security|company|credit|fuel|bank) ?card|"
          r"key|key ?ring|bag|purse|wallet|rucksack|backpack|briefcase|van|company car|dongle|token)s?\b")
_PAPER = r"\b(?:folders?|files?|paperwork|papers|documents?|contracts?|diary|notebook|notepad|envelope|printouts?|order book|clipboard)\b"
_NOT_LOST = r"(?!(?: \w+){0,3} (?:connection|signal|internet|wi-?fi|sound|access|passwords?|pin|settings?|work|everything|spreadsheet|contacts|time|patience|picture|network|data|vpn|count|track|will|charge|battery|audio|colou?r|deal|customer|order|focus)\b)"
_PLACE = (r"\b(?:trains?|bus|tube|underground|tram|coach|taxi|cab|uber|plane|flight|airport|stations?|platform|caf[eé]|coffee shop|pub|bar|restaurant|hotel|costa|starbucks|greggs|services|shop|supermarket|petrol station|"
          r"customers?|clients?|bench|park|toilets?|loos?|gym|ferry|conference|exhibition|trade (?:fair|show)|roof|counter|somewhere)\b")
_STOLEN = r"\b(?:stolen|nicked|pinched|robbed|mugged|snatched|burgled|half-?inched|(?:walked|made|took) off with|pickpocket\w*|(?:some(?:one|body)|they|thie(?:f|ves))(?: \w+){0,8} (?:took|taken)|crime (?:number|reference))\b"
_MESSAGE = r"\b(?:e-?mails?|texts?|sms|whats ?app(?: message)?|links?|url|attachments?|web ?sites?|sites?|web ?page|qr(?: code)?s?|(?:phone ?)?calls?|callers?|voice ?mails?|(?:log|sign)-?in page|letters?)\b"
_ODD = r"\b(?:dodgy|suspicious\w*|suspect|fishy|phishy|iffy|scam\w*|fake|phishing|smishing|vishing|bogus|spoof\w*|malicious)\b"
_STRANGE = r"\b(?:odd|strange|weird|funny|unusual|peculiar|unexpected|unknown|random|creepy|unsolicited|shady)\b"
_OOPS = (r"\b(?:reali[sz]ed?|should(?: not|nt) have|by mistake|by accident|accident\w*|stupid\w*|silly|oops|whoops|panic\w*|worried|worrying|turn(?:s|ed) out|was(?: not|nt) (?:really|actually|from|them|real|genuine)|"
         r"(?:not|isnt|wasnt) (?:sure )?(?:it|that|this|if|whether) (?:was|is|were) (?:real|genuine|right|legit|them|safe|from)|regret\w*|looked (?:so |very |quite |really )?(?:real|genuine|legit\w*|official|right)|"
         r"havent got|dont have an account|bad feeling|dont think it was|think (?:it|that) (?:was|is|might|may)(?: be| have been)? (?:a )?(?:scam|fake|dodgy|phish\w*|virus|wrong))\b")
_SECRET = r"(?:pass ?words?|log-?in details|log-?ins?|pin|passcode|card (?:details|numbers?)|bank details|security codes?|one[- ]time codes?|the codes?|code (?:from|on|off) my|user ?name|date of birth|memorable word)\b"
_PRETEND = (r"\b(?:claim(?:s|ed|ing)?|pretend(?:s|ed|ing)?|pos(?:ed|ing)|sa(?:id|ys|ying)|reckon(?:s|ed)?) (?:that )?(?:to be |as |(?:he|she|they|it)s? (?:were |was |is )?|were |theyre )?(?:calling )?(?:from |with )?(?:the |our |a |an )?"
            r"(?:microsoft|windows|it\b|bank|barclays|hmrc|police|bt\b|help ?desk|tech\w* support|amazon|support|royal mail|openreach|apple|google|council)")
_PHONED = r"\b(?:rang|rung|ring(?:ing|s)?|call(?:ed|er|ing|s)?|phon(?:e|ed|ing)|on the (?:phone|line)|voice ?mail)\b"
_SENT = r"\b(?:sent|sending|e?-?mailed|forwarded|posted|faxed|shared|cc(?:d|ed|ing)?|copied|attached|replied|uploaded|pasted|put|handed|gave|gone|went|published|printed|dropped)\b"
_WRONG = (r"\b(?:wrong (?:person|people|address\w*|company|firm|customers?|clients?|suppliers?|recipient|email|group|channel|chat|contact|\w+ (?:in|at|from) |attachment|list|one\b)|(?:to|with) (?:a |an |the |some |one of )?(?:completely |totally |entirely )*"
          r"(?:another|different|other|wrong) (?:customers?|clients?|company|companies|firm|suppliers?|person|people)|competitors?|not meant for|(?:was|were) (?:meant|supposed|intended) (?:for|to go)|should have gone to|auto-?(?:complete|fill)\w*|reply[- ]?all|replied (?:to )?all)\b")
_LOOSE = (r"\b(?:by mistake|by accident|accidentally|wrong|should(?: not|nt)|not supposed to|everyone|everybody|all staff|all[- ]company|(?:whole|entire) (?:of |company|office|team)|public\w*|on (?:the|our) web ?(?:site|shop)|whats ?app|anyone|outside|external|personal e-?mail|gmail|instead of|(?:went|gone) (?:out )?to (?:a|an|one of our|some) (?:suppliers?|customers?|clients?|competitors?|stranger)|left (?:the company|us|last)|ex[- ]?(?:employee|colleague|staff|worker)s?|"
          r"on the internet|online|on google|visible|facebook|linkedin|(?:all )?(?:the )?others|every(?:one|body)s|every(?:one|body) elses?|other (?:peoples?|customers?|clients?|suppliers?|staff))\b")
_PRIVATE = (r"\b(?:pay ?slips?|payroll|salar(?:y|ies)|wages?|pay (?:details|rises?|review)|who earns|bonus(?:es)?|(?:customer|client|staff|contact|mailing) (?:list|data\w*|details|records?|file|addresses)|customers? (?:names|details|addresses|data)|cost prices?|margins?|bank details|passports?|driving licen[cs]es?|"
            r"national insurance|ni numbers?|home address(?:es)?|dates? of birth|medical|doctors? notes?|sick(?:ness)? (?:notes?|records?|list)|disciplinar\w+|appraisals?|performance reviews?|cvs?|personnel|hr (?:file|folder|record)s?|personal (?:data|details|info\w*|files?)|confidential|contracts?|quotes?|quotations?|"
            r"card details|redundanc\w+|grievance|password (?:list|sheet|file)|list of passwords|interview notes)\b")
_LOGIN = (r"\b(?:sign(?:ed|ing)?[- ]?ins?|log(?:ged|ging)?[- ]?(?:ins?|on)|approv\w+|authenticat\w+|verification|verify|one[- ]time|codes?|prompts?|pass ?words? (?:has |had |was |has been |had been |been |got )*(?:changed|reset)|reset|new device|linked|sent (?:items|folder|box)|account|forward(?:s|ing|ed)?|mailbox|inbox|rules?|out of office|drafts?|(?:switched|turned) on)\b")
_NOT_ME = (r"\b(?:(?:wasnt|isnt|not|def(?:initely)? not) me\b(?! only)|(?:i|we) (?:didnt|did not) (?:\w+ )?(?:do|ask|request|send|try|make|touch|change|start|order|approve|write|create|set|switch|turn)|(?:i|we) (?:never|havent|have not) (?:\w+ )?(?:asked|requested|sent|touched|changed|ordered|approved|wrote|written)|never set|"
           r"(?:asleep|in bed|on holiday|on leave|off sick|having (?:my )?(?:tea|lunch|dinner)) (?:at|when|then|all|last|but|and|so|yesterday)|(?:middle of the|during the|all|last) night|at (?:0?[1-5])(?:[:.]\d\d)? ?am|(?:from|in) (?:russia|china|nigeria|brazil|india|vietnam|turkey|romania|spain|france|germany|the usa?|the states|another country|a country|abroad|a (?:city|town|place))|"
           r"dont (?:recogni[sz]e|know (?:who|anyone|that)|own|remember (?:doing|sending|setting|asking))|(?:nothing to do|not to do) with me|no idea (?:who|whose|why|what)|(?:not|isnt|arent) (?:mine|my)|im not (?:trying|logging|signing|doing)|without me)")
_MANY = (r"(?:every(?:one|body)|no[ -]?(?:one|body)|none of (?:us|them|the|our)|nor (?:is|are|can|does|has)|neither (?:is|are|can|does|has)|all of us|we all|(?:whole|entire|rest of|half)(?: of)?(?: the)?(?: \w+)? (?:office|floor|team|branch|company|building|department|dept|warehouse|shop|site|place|room)|all (?:the |our )?(?:pcs|computers|tills|phones|staff|branches|departments|screens|scanners|handhelds)|"
         r"(?:not|isnt|wasnt) (?:just|only) (?:me|mine)|same (?:for|with|thing|here|on)|any of (?:us|the team|them)|(?:others|them|colleagues) (?:too|as well)|(?:two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|\d+) of us|(?:office|floor|branch|warehouse|shop|dunmere|wexcliffe|ashcombe|(?:sales|finance|accounts|hr|purchasing|packing)(?: team| dept| department| office)?) "
         r"(?:cant|cannot|has lost|have lost|is (?:down|offline|dead)|are (?:down|offline|all)|has no|have no|has been|have been|has gone|is at)|across the (?:office|company|building)|in all (?:the )?branches|both (?:of us|branches))\b")
_DOWN = (r"\b(?:(?:is|are|gone|went|been|completely|totally|still|all|seems?|its|be) down\b|down (?:again|since|here|in|at)|down for (?!today|the |a )|(?:internet|network|web ?site|server|system|phone|e-?mail|till|line|wi-?fi)s? (?:\w+ )?down\b|(?:not|isnt|arent|hasnt|havent|wasnt) (?:been )?(?:working|loading|opening|connecting|responding|coming through|getting (?:any|through|their))|(?:has|have) gone for|getting (?:no|nothing)|stopped (?:working|dead)|doesnt work|(?:cant|cannot|can|could(?:nt)?|able to|unable to) (?:\w+ )?(?:connect|get (?:on|in|into|online|to|anything|any)|log|sign|access|open|work|print|send|use|do any|see|load|ring|take|reach|receive|pick|book|scan)|"
         r"no (?:internet|network|wi-?fi|e-?mails?|connection|phones?|power|access|dial tone|electricity|system)|offline|lost (?:the |all |our )?(?:internet|network|connection|power|access|phones?|wi-?fi)|are getting any|(?:is|are|gone|went|completely|totally|all) (?:dead|dark|blank|black|off)\b|at a standstill|out of action|frozen|kaput|time[sd]? out|timing out|"
         r"wont (?:load|open|connect|start|come|work)|nothing (?:works|loads|is working)|twiddling|sat (?:here|around)|pen and paper|sent home)\b")
_BANK = r"\b(?:bank(?:ing)? (?:details|account|info\w*)|account (?:details|numbers?)|sort code|payment details|iban|where we (?:send|pay) (?:the |our |their )?(?:money|payments?)|(?:different|new|another) account|(?:new|different|changed|switched|moved) (?:\w+ )?banks?)\b"
_BOSS = r"\b(?:director|helen|boss|md|ceo|cfo|managing director|owner|manager|chairman|daniel|priya|karen|owen)\b"
_HUSH = (r"\b(?:gmail|hotmail|(?:personal|private|different|new|another|unknown|strange|odd) (?:e-?mail|address|mobile|number|account|phone)|dont (?:tell|mention|discuss)|not (?:to )?(?:tell|mention)|between (?:us|ourselves)|keep (?:it |this )?(?:quiet|to myself|secret|confidential)|confidential\w*|surprise|"
         r"ca(?:nt|nnot) (?:talk|take calls|be reached|speak|ring|answer)|(?:in|stuck in) (?:a |back to back )?(?:meetings?|conference)|(?:not|isnt) (?:like )?(?:her|his) (?:usual|normal|style)?|doesnt (?:sound|seem|look|normally|usually)|never (?:asks|does|asked|normally)|(?:bit|seems?|sounds?|looks?|feels?) (?:\w+ )?(?:odd|strange|off|funny|weird)|dodgy|"
         r"is (?:this|that|it) (?:right|ok|okay|real|genuine|legit|normal|allowed)|photos? of|scratch|the codes)\b")
_UNKNOWN = (r"\b(?:(?:dont|didnt|did not|do not|doesnt|cant|couldnt) (?:know|recogni[sz]e|place) (?:him|her|them|who|the|any|this|that|he|she)?|never (?:seen|met)|no idea who|not sure who|no(?:body|[- ]one)s?(?: \w+){0,4} (?:knows?|recogni[sz]es?|knew|invited|booked|expect\w+|let (?:him|her|them))|(?:no|without)(?: a| any)? (?:visitor )?(?:badge|pass|id|lanyard)|"
            r"unknown (?:man|woman|person|people|bloke|guy)|strange(?:r| man| woman| bloke| person| people)s?|random (?:man|woman|person|bloke|guy|people)|not one of (?:us|ours)|(?:isnt|not|wasnt) (?:from here|staff|on the list)|wandering|hanging (?:around|about)|snooping|poking (?:around|about)|rummaging|loitering|lurking|followed (?:me|us|someone|somebody) in|"
            r"tailgat\w+|slipped in|walked (?:right |straight )?in|trying (?:the |all the )?(?:\w+ )?(?:doors?|handles?)|intruders?|trespass\w+)\b")
_WHERE = (r"\b(?:server ?room|comms (?:room|cupboard)|(?:the|our|this|back|main|sales|finance|hr|my|post) offices?|warehouse|building|stock ?room|store ?room|reception|floor|doors?|corridor|upstairs|downstairs|back (?:door|office|stairs)|loading (?:bay|dock)|yard|site|car park|desks?|cabinets?|racks?|premises|kitchen|in here|canteen|post ?room|round the back|gate|branch|network room|stairs|archive|cage|till|behind (?:me|us)|inside|drawers?|in (?:finance|sales|accounts|hr|purchasing))\b")
_FORCED = r"(?:forced|jemm\w+|smashed|broken (?:open|off|into|in)|been cut|cut (?:off|through|open)|prised|pried|kicked in|tampered|hanging off|crowbar\w*|drilled|bent back|levered|picked|busted|unscrewed|scratch(?:es|ed))"

_RULES: list[tuple[str, tuple[str, ...]]] = [
    # danger to people comes first
    ("danger", (r"\b(?:smoke(?! ?(?:alarm|detector))|smoking(?! (?:area|shelter|room|break|policy|ban|hot|bin|outside))|smould?er\w*|(?:smell\w*|stink\w*|whiff|reeks?)(?=.{0,40}\b(?:burn(?:ing|t)|smoke|fishy|melt\w*|gas\b|hot plastic|electrical|scorch\w*|singe\w*))|sparks?\b|sparking|flames?|(?:is|are|was|its|caught|on|catching|theres a|a small) (?:on )?fire\b(?! ?(?:drill|door|alarm|exit|safety|warden|extinguisher|test|off|risk|sale|wall|stick)))",)),
    ("danger", (r"\b(?:electric(?:al)? shock|shock(?! (?:when (?:i|we) (?:saw|got|heard|read)|to see|at the))(?=.{0,60}\b(?:plug|socket|off|touch\w*|kettle|cable|charger|pc|laptop|printer|metal|switch|cabinet|rack))|electrocuted|tingl(?:e|es|ing)|zapped (?:me|him|her)|(?:swollen|swelling|swelled|bulging|bloated|puffed up|hissing|leaking) (?:\w+ )?batter(?:y|ies)|batter(?:y|ies)(?: \w+){0,4} (?:swollen|swelling|swelled|bulging|bloated|puffed|hissing|leaking|fatter|rounder|belly|smoking)|screen (?:is |has )?(?:lifting|lifted|popp\w+|pushed|coming) (?:off|out|up|away)|"
                r"(?:bare|exposed|live) (?:wires?|cables?)|too hot to touch|red[- ]hot|collapsed|unconscious|not breathing|bleeding badly|(?:trapped|stuck) in the (?:lift|cage|basement|store|cold))\b",)),
    ("danger", (r"\b(?:water|rain\w*|flood\w*|drip\w*|pour\w*|soak\w*|puddles?|burst pipe|leaking (?:roof|ceiling|pipe)|(?:roof|ceiling|pipe|radiator|air ?con\w*)s?(?: \w+){0,2} leak\w*|wet)\b",
                r"\b(?:servers?|racks?|comms|sockets?|plugs?|ups|fuse ?box|electrics?|electricals|electricity|network (?:cabinet|room|kit)|wiring|extension (?:lead|cable)s?|switch ?(?:room|gear))\b")),
    ("danger", (r"\b(?:burn(?:ing|t)|scorch\w*|singe\w*|melt(?:ing|ed))(?! (?:question|issue|desire|ambition|a (?:cd|dvd)|my eyes))\b", r"\b(?:smell\w*|plastic|rubber|cables?|plugs?|sockets?|wires?|adapt[eo]r|charger|servers?|ups|battery|extension|pc|laptop|printer|monitor)\b")),
    ("danger", (r"\bsmell(?:s|ing|y)?\b", r"\b(?:extension (?:lead|cable)|plugs?|sockets?|charger|ups|cables?|wires?|adapt[eo]r|server|laptop|pc|battery|switch|fuse ?box)\b")),
    ("danger", (r"\b(?:crackl\w+|fizz\w*|hiss\w*|popping|arcing|humming)\b", r"\b(?:fuse ?box|sockets?|plugs?|ups|charger|extension|switch ?board|consumer unit|cables?)\b")),
    # who is that?
    ("stranger", (r"\b(?:some(?:one|body)|man|men|blokes?|guys?|wom[ae]n|persons?|people|chaps?|lads?|lady|ladies|fell[ao]w?s?|engineers?|contractors?|visitors?|kids|strangers?|intruders?|trespassers?)\b", _UNKNOWN, _WHERE)),
    ("stranger", (r"\b(?:break-?ins?|(?:broken|broke) in(?:to)?\b(?! (?:my|his|her|the) (?:car|van|locker))|burgl\w+|forced entry|intruders?|(?:doors?|locks?|windows?|cabinets?|gates?|padlocks?|key ?pads?|shutters?|safe|cage|cupboard|chain|fence)\b(?! of (?:my|his|her|the) (?:car|van))(?: \w+){0,6} " + _FORCED + "|" + _FORCED + r" (?:\w+ ){0,3}(?:door|lock|window|cabinet|gate|padlock|key ?pad|shutter|cage|cupboard|fence)(?! of (?:my|his|her|the) (?:car|van)))\b",)),
    ("stranger", (r"\b(?:doors?|server room|gate|shutter|cage|fire exit|loading bay)\b.{0,120}\b(?:wide open|standing open|was open|ajar|unlocked|propped open|left open|not locked|open this morning|open when)\b",
                  r"\b(?:this morning|when i|nobody|no ?one|found|again|overnight|who|weekend|definitely locked|last night)\b")),
    # a virus, a ransom, somebody else at the controls
    ("malware", (r"\b(?:ransom(?:ware)?|trojan|spyware|keylogger|malware)\b(?! (?:scan|training|course|protection|software|definition|check))|(?<!anti)(?<!anti-)(?<!anti )\bvirus(?:es)?\b(?! (?:scan\w*|software|definition|checker|protection|update|program|licen|subscription))|\bthreats? (?:found|detected)|\binfected\b",)),
    ("malware", (r"\b(?:pop-?ups?|warnings?|alerts?|windows?|screens?|messages?|pages?|web ?sites?|voice)\b", r"\b(?:call|ring|phone|dial|telephone|contact)(?: \w+){0,5} (?:number|microsoft|support|helpline|engineers?|technicians?|immediately)\b|\bnumber (?:to|i should|on (?:it|the|there))\b",
                 r"\b(?:locked|blocked|loud\w*|sirens?|noises?|voice|beep\w*|blar\w+|(?:wont|cant|will not|cannot) (?:close|go|get rid|shut|get out|click|make it)|at risk|illegal|hacked|full screen|dont (?:turn|switch) off|microsoft)\b")),
    ("malware", (r"\b(?:computer|pc|laptop|screen|voice|speakers?|it|page)(?: \w+){0,3} (?:shouting|screaming|yelling|telling|tells|saying|says|wants)(?: \w+){0,4} (?:call|phone|ring|dial)\b.{0,30}\b(?:microsoft|number|support|0\d+)\b",)),
    ("malware", (r"\b(?:microsoft|windows|(?:tech\w*|computer|it) support|about my (?:\w+ )?(?:pc|computer|laptop))\b", r"\b(?:rang|rung|called|phoned|caller|on the (?:phone|line)|phone ?call|man|bloke|guy|lady|woman|chap)\b",
                 r"\b(?:on it now|in (?:it|my (?:pc|computer|laptop)) now|(?:hes|shes|theyre|is|was) (?:\w+ )?(?:fixing|sorting|cleaning|working on|looking at|in my|on my)|installed|downloaded|let (?:him|her|them)|has access|(?:gave|given) (?:him|her|them))\b")),
    ("malware", (r"\b(?:pop-?ups?|windows?|screens?|messages?|pages?)\b", r"\b(?:locked|blocked|encrypted|police)\b", r"\b(?:pay|fine|bitcoins?|ransom)\b")),
    ("malware", (r"\b(?:mouse|cursor|pointer|arrow)\b.{0,50}\b(?:mov\w+|click\w+|going|jump\w+|flying|drift\w+)\b", r"\b(?:by itself|on its own|not touching|(?:am|was|were|is) ?nt (?:me|touching)|without me|hands? off|not me|nobody|no one|mind of its own|ghost\w*|opening (?:things|files|folders|stuff))\b")),
    ("malware", (r"\b(?:typing|types|opening|closing|windows? (?:open|clos)\w*|programs? (?:open|start)\w*|letters appear\w*|being typed)\b(?: \w+){0,6} (?:by itself|by themselves|on its own|on their own|itself|themselves)\b",)),
    ("malware", (r"\b(?:any ?desk|team ?viewer|quick ?assist|ultra ?viewer|screen ?connect|log ?me ?in|remote (?:access|control|session|software|desktop|thing|tool)|remotely|control of my|(?:took|taken|taking|takes?) (?:control|over)|let (?:him|her|them) (?:in|into|onto|on|have|connect|take|see|do)|shared? my screen|(?:moving|controlling|using|clicking (?:around|about)) (?:on )?(?:my|the) (?:mouse|pc|computer|laptop|screen))\b",
                 _PHONED + "|" + _PRETEND + r"|\b(?:some(?:one|body)(?! (?:from|in) it\b)|microsoft|man|bloke|guy|chap|lady|woman|gentleman|scammer)\b", r"\b(?:pc|computer|laptop|screen|mouse|machine|windows|bank\w*|anydesk|team ?viewer|quick ?assist|desktop)\b")),
    ("malware", (r"\b(?:files?|documents?|folders?|spreadsheets?|photos|pictures|everything|the [snhpg]:? drive|shared drive|desktop)\b", r"\b(?:(?:are|is|been|got|all|were|now|have) (?:\w+ )?(?:encrypted|scrambled|gibberish|gobble?dy?gook)|bitcoins?|crypto(?:currency)?|decrypt\w*|(?:note|message|letter|file)(?: \w+){0,3} (?:asking|demanding|wanting)(?: \w+){0,3} (?:money|payment|bitcoins?)|\.? ?(?:lock(?:ed|y)|crypt\w*|enc)\b|how[ _]to[ _](?:recover|decrypt|restore)\w*|(?:end(?:s|ing)?) (?:in|with)|(?:weird|strange|funny|odd|new|different|random|long) (?:\w+ )?(?:names?|endings?|extensions?|letters|symbols)|pay (?:up|to get|them|within|in)|read_?me)(?![a-z])",
                 r"\b(?:wont open|cant (?:open|read|get)|cannot open|encrypted|scrambled|gone|all|every|bitcoins?|none of|pay|suddenly|overnight|renamed|changed|wont|this morning|have (?:weird|strange|funny|odd))\b")),
    ("malware", (r"\b(?:usb|memory (?:stick|card)|pen ?drive|flash ?drive|thumb ?drive|stick|sd card)s?\b", r"\b(?:found|picked (?:it |one )?up|lying|car park|in the post|came with|free(?:bie)?|unlabel\w+|no (?:name|label)|whose|who it|dont know|conference|exhibition|trade (?:fair|show)|on the floor|outside|giveaway)\b", r"\b(?:plugged|plug|stuck|put|popped|inserted|opened|had a look|looked|tried it|see whats|checked what)\b")),
    ("malware", (r"\b(?:enabled?|pressed|clicked|allowed?)(?: \w+){0,3} (?:content|macros?|editing)\b", r"\b(?:since|after|then|now|suddenly|disappeared|nothing|asked|wanted)\b")),
    ("malware", (r"\b(?:opened|ran|running|enabled|double[- ]clicked|clicked|installed|downloaded)\b", r"\b(?:attachments?|zip|macros?|exe|invoice|toolbar|(?:free|cracked) \w+|download(?:ed)?)\b", r"\b(?:black (?:box|window|screen)|flash(?:ed|es)|flicker\w*|(?:ever )?since then|ever since|nothing happened|disappeared|gone (?:really |very |all )?(?:slow|weird|funny)|(?:adverts?|ads) (?:everywhere|pop\w*|appear\w*|all over)|casino|browser (?:opens|goes|keeps)|home ?page|keeps opening)\b")),
    # money
    ("fraud", (r"\b(?:fraud\w*|scammed|conned|swindled|embezzl\w+|fleeced)\b(?! (?:awareness|prevention|training|week))",)),
    ("fraud", (r"\b(?:stolen|fake|cloned) (?:credit |bank |debit )?cards?\b",)),
    ("fraud", (r"\b(?:payments?|pay|transfer\w*)\b", r"\b(?:to|for) (?:a |an |this |some )?(?:new|different|other|another|unknown) (?:suppliers?|account|payee|company|firm|bank|contractor)\b", r"\b(?:urgent\w*|immediately|today|asap|straight away|right away|before (?:noon|\d))\b")),
    ("fraud", (_BANK, r"\b(?:chang\w+|new|updat\w+|different|switch\w*|moved|amend\w*|replac\w+)\b", r"\b(?:suppliers?|invoices?|e-?mail\w*|letter|customers?|rang|call(?:ed|er)?|phoned|asked|asking|asks|wants?|director|payroll|his|her|their|from now on|says|said|told|message|landlord|text(?:ed)?|payment run|ltd|before we pay)\b")),
    ("fraud", (r"\b(?:gift ?cards?|vouchers?|itunes|google play|steam cards?|(?:amazon|apple|argos|john lewis) (?:gift )?cards?)\b", _HUSH + r"|\b(?:asap|urgent\w*|whats ?app\w*|texted|send (?:her|him|them|the|over)|codes?|read (?:out|them)|straight away|quick favou?r)\b", _BOSS + r"|\b(?:she|he|text|e-?mail\w*|message)\b")),
    ("fraud", (r"\b(?:overpaid|paid(?: \w+){0,6} too much|paid (?:us )?twice)\b", r"\b(?:back|refund\w*|return\w*)\b", r"\b(?:another|different|other|new) (?:account|card|bank|company)\b")),
    ("fraud", (_BOSS, r"\b(?:whats ?app\w*|text(?:ed)?|messaged?|e-?mail\w*)\b", r"\b(?:favou?r|urgent\w*|quick(?:ly)?|asap)\b", r"\b(?:new|different|unknown|strange|odd|private|personal|(?:seen|know|recogni[sz]e|had) (?:that|the|this|his|her)) (?:number|address|e-?mail|account)\b")),
    ("fraud", (r"\b(?:transfer\w*|payments?|pay|paid|bacs|chaps|wire|invoices?|deposit|send (?:the |some )?money)\b|£", _BOSS, _HUSH)),
    ("fraud", (r"\b(?:invoices?|bills?|final (?:demand|reminder)|payment reminders?|statement|renewal|direct debits?|charges?|transactions?|payments?|debt collect\w*|bailiffs?|withdrawals?|subscriptions?|purchase)\b",
               r"\b(?:never (?:ordered|heard|used|dealt|bought|had|signed)|dont (?:recogni[sz]e|deal|think we|remember)|no (?:record|trace)|didnt (?:order|buy|make|sign|ask)|(?:not|isnt) (?:one of )?(?:our suppliers?|ours|a supplier)|(?:no(?:body|[- ]one)|none of us)(?: \w+){0,3} (?:ordered|knows?|heard|recogni[sz]es?|made|bought)|(?:cant|couldnt) find (?:a|any) (?:order|po|purchase|record)|havent ordered|nothing to do with us|who (?:they|that|these|this) (?:are|is))\b")),
    ("fraud", (r"\b(?:paid|transferred|payment|bacs|money|sent (?:the |over )?money)\b", r"\b(?:scam\w*|fake|turn(?:s|ed) out|not theirs|isnt theirs|(?:real|actual|genuine) (?:suppliers?|company|one)|(?:they|suppliers?|he|she|landlord)(?: \w+){0,3} (?:never|not|havent|hasnt|still (?:not|havent|hasnt|waiting|chasing))(?: \w+){0,2} (?:got|had|received|seen|arrived|been paid|sent|changed))\b",
               r"\b(?:accounts?|bank|invoices?|money|payment|details)\b|£")),
    # information in the wrong hands
    ("leak", (r"\b(?:data (?:breach|leak)|(?:breach of|broken|breached|breaking) (?:gdpr|data protection)|gdpr (?:breach|issue|problem|incident)|(?:been |got |was |has |have )leaked)\b",)),
    ("leak", (_SENT, _WRONG)),
    ("leak", (_SENT + r"|\bhidden (?:tab|sheet|column|row)s?\b|\b(?:can|could|able to) (?:\w+ )?(?:see|open|read|view|access|download|find|get)\b|\bon (?:the|our) (?:web ?site|internet|web ?shop)\b", _PRIVATE, _LOOSE)),
    ("leak", (r"\b(?:invoices?|statements?|orders?|letters?|quotes?|e-?mails?|details|documents?|contracts?) (?:of|for|from|belonging to|meant for) (?:another|a different|some other|the wrong) (?:customer|client|company|supplier|person)\b",)),
    ("leak", (r"\bwrong attachment\b|\battached the wrong\b", r"\b(?:customers?|clients?|suppliers?|company|firm|outside|competitor)\b")),
    ("leak", (r"\b(?:see|open|read|view|opened|seen)(?: \w+){0,3} (?:other|another|some ?one elses|some other) (?:peoples?|customers?|clients?|persons?|suppliers?)\b",)),
    ("leak", (r"\b(?:posted|photos?|pictures?|online|instagram|facebook|linkedin|web ?site)\b", r"\bpass ?words?\b", r"\b(?:read|see|visible|legible|on it|in it)\b")),
    ("leak", (r"\bbcc", r"\b(?:cc|to|instead|forgot|should have|meant)\b", r"\b(?:addresses|everyones?|each other|all (?:the |our )?(?:customers|suppliers|clients)|visible|see)\b")),
    ("leak", (r"\b(?:left|found|lying|sat|sitting|still|thrown|chucked|just there|theres|pile|stack)\b", r"\b(?:printer|copier|photocopier|scanner|bins?|recycling|skip|meeting room|canteen|kitchen|table|whiteboard|side)\b", _PRIVATE)),
    # somebody else in the account
    ("intrusion", (r"\b(?:(?:been|got|getting|is|was|were|are|have) hacked|hacked (?:into|my|our)|hackers?|(?:some(?:one|body)s?(?: else)?|they|he|she|person)(?: \w+){0,4} (?:into |in |using |on |to |of |with |as )(?:my (?:own )?(?:accounts?|e-?mails?|mail ?box|inbox|teams|log-?in|name|calendar|password|onedrive|files))\b|(?:sen[dt]|sending|writing|wrote|posing|log\w*|sign\w*)(?: \w+){0,2} as me|(?:account|mailbox|e-?mail)s? (?:\w+ ){0,3}(?:taken over|compromised|hijacked|broken into)|"
                   r"unauthori[sz]ed (?:access|log|sign)\w*|pretending to be me)\b",)),
    ("intrusion", (_LOGIN, _NOT_ME)),
    ("intrusion", (r"\b(?:keeps?|kept|constantly|non-?stop|over and over|loads of|dozens of|every few (?:minutes|seconds)|\d+ (?:of|times)|again and again)\b", r"\b(?:approv\w+|authenticat\w+ (?:request|prompt|notif|message|pop)\w*|verification codes?|security codes?|is (?:this|it|that) you|allow (?:sign|log))\b", r"\b(?:phone|text\w*|request\w*|buzz\w*|ping\w*|notif\w*|codes?|deny|app)\b")),
    ("intrusion", (r"\b(?:authenticat\w+|sign-?in|approv\w+|prompts?|requests?)\b", r"\b(?:pressed|tapped|clicked|hit|said|chose|just)(?: \w+){0,2} (?:yes|approve|allow|accept|ok)\b", r"\b(?:shut it up|make it stop|get rid|go away|stop(?:ped)? it|in the end|without (?:thinking|looking)|half asleep|didnt|wasnt|although|even though|not sure)\b")),
    ("intrusion", (r"\b(?:e-?mails?|messages?|mail|invites?|spam|something)\b.{0,60}\b(?:from me|from my (?:\w+ )?(?:account|address|e-?mail|mailbox|name)|in my (?:sent|name)|sent (?:items|folder))\b", r"\b(?:i didnt|i never|not me|wasnt me|didnt (?:send|write)|never (?:sent|wrote)|havent (?:sent|written)|(?:ask\w*|wondering|ringing|replying)(?: \w+){0,3} (?:why|about|if|what)|dont remember)\b")),
    ("intrusion", (r"\b(?:im sending|i (?:sent|keep sending|am sending)|ive (?:sent|been sending)|from me|from my (?:\w+ )?(?:account|teams|e-?mail|address|mailbox|name))\b", r"\b(?:mates?|friends?|colleagues?|customers?|people|they|suppliers?|everyone)(?: \w+){0,3} (?:say|says|said|saying|ask\w*|get|got|getting|received|ringing|rang|tell|telling)\b", r"\b(?:weird|strange|odd|dodgy|links?|spam|didnt|never|funny)\b")),
    ("intrusion", (r"\b(?:rules?|forward\w*|redirect\w*)\b", r"\b(?:never|didnt|dont (?:remember|know|recogni[sz]e)|not me|no idea|strange|unknown|weird|gmail)\b", r"\b(?:outlook|mail\w*|e-?mails?|inbox|address)\b", r"\b(?:rule|forwarding|(?:being|getting|automatically|are) (?:forwarded|sent|copied|redirected))\b")),
    # gone
    ("lost", (r"\b(?:lost|misplaced|mislaid|losing)\b" + _NOT_LOST + r"(?: \w+){0,6} " + _THING,)),
    ("lost", (_THING + r"(?: \w+){0,7} (?:(?:missing|lost|misplaced|mislaid)(?! (?:a|an|the|its|some|my|all|connection|signal|drivers?|power|charge|sound))|vanished|disappeared|walked|never (?:came|come|been|returned|got)|gone(?=$|[.,!?])|gone (?:missing|walkabout|astray|from)|(?:is|are|has|have|was|its|just|been) gone(?! (?:\w+ )?(?:flat|dead|off|black|blank|slow|funny|wrong|through|down|into|back|quiet|up|mad|haywire|green|dark|weird))|"
              r"nowhere to be|no longer (?:in|on|there)|(?:is|was|are|were) ?nt (?:in|on|there|where)|not (?:in|on) my|not where)\b",)),
    ("lost", (r"\b(?:cant|cannot|can not|couldnt|unable to|havent|have not|no sign|trying to)(?: \w+){0,3} (?:find|found|locate|seen|see|of)(?: \w+){0,5} " + _THING + r"(?![ -](?:settings?|numbers?|charger|app|manual|case|socket|port|drivers?|size|holder|list|extension|through))",)),
    ("lost", (_THING, r"\b(?:have|has|did|ha)nt (?:actually )?(?:seen|had) (?:it|mine|one|them|that) (?:since|for|anywhere)\b|\b(?:cant|cannot|couldnt) (?:\w+ )?find (?:it|mine|them|one)\b|\b(?:looking|searching|hunting)(?: \w+)? for\b.{0,60}\b(?:since|no joy|no luck|everywhere|all (?:day|morning|week))\b|"
              r"\b(?:any(?:one|body)|some(?:one|body)) (?:found|seen|handed in)\b|\bbottom of the\b|\b(?:in|into|down) the (?:canal|river|sea|lake|drain|lift shaft)\b")),
    ("lost", (r"\bmust have (?:come off|dropped|fallen|slipped|left)\b|\b(?:broke|broken) into (?:my|his|her|the) (?:car|van|locker)\b", _THING + "|" + _PAPER)),
    ("lost", (_STOLEN, _THING + "|" + _PAPER + r"|\b(?:car|jacket|coat|stuff|things|everything|desk)\b")),
    ("lost", (r"\b(?:left|leaving|forgot\w*|dropped|fell|fallen|slipped|drove off)\b", _THING + "|" + _PAPER, _PLACE + r"|\bbehind\b|\bout of my (?:pocket|bag|car)\b|\bon the (?:way|street|road|pavement|motorway)\b")),
    ("lost", (_THING + r"(?: \w+){0,4} (?:still on|on its way|went off (?:to|with|without)|heading (?:to|for)|drove off|travelling|halfway to|probably in|somewhere (?:on|in|between))|\b(?:got|jumped|stepped|climbed) (?:off|out of)(?: \w+){0,5} without (?:my |the )" + _THING,)),
    # messages
    ("phishing", (r"\b(?:been|got) phished\b",)),
    ("phishing", (_ODD + r"(?:[ -]\w+){0,3}[ -]" + _MESSAGE + "|" + _STRANGE + r"(?: (?!error)\w+){0,2} (?:e-?mails?|texts?|sms|whats ?app|links?|attachments?|web ?sites?|qr|(?:phone ?)?calls?|callers?|letters?|voice ?mails?)\b",)),
    ("phishing", (_MESSAGE, r"\b(?:(?:looks?|looked|seem\w*|is|was|sound\w*|think|might|may|could|feels?|quite|bit|its|all|be) (?:\w+ ){0,3}(?:dodgy|suspicious|fishy|phishy|iffy|fake|a? ?scam|phishing|too good to be true|not genuine|not legit)|(?:is|are|if|whether) (?:this|it|that|they|its|these)(?: \w+)? (?:real|genuine|legit\w*|kosher|safe to open (?:this|it|that)|trustworthy|above board)|not (?:from )?(?:a |their |the )?(?:real|genuine|usual|normal) (?:address|sender|one)|"
                  r"(?:does|did)nt (?:look|seem|sound|feel) (?:right|real|genuine|legit|like)|something (?:off|fishy|not right)|spelling (?:was|is|mistakes)|full of (?:spelling|mistakes)|(?:odd|strange|weird|funny) (?:e-?mail )?(?:address|sender|number)|misspel\w+|(?:address|sender|domain|url) (?:\w+ ){0,4}(?:wrong|different|gibberish|strange|weird|odd|not))\b")),
    ("phishing", (r"\b(?:clicked|tapped|pressed|opened|followed|scanned|typed|entered|filled|downloaded|signed in|logged in|put (?:in )?my|replied|gave)\b", _MESSAGE + r"|\b(?:page|form|thing|message)\b", _OOPS)),
    ("phishing", (r"\b(?:clicked|tapped|pressed|opened|followed|scanned|signed in|logged in)\b", r"\b(?:e-?mails?|text|sms|qr|attachment|voice ?mail|linkedin|whats ?app|pdf|file|link|message)\b",
                  r"\b(?:some(?:one|body)|sender|people|a company|a firm|recruiter)(?: \w+){0,3} (?:dont know|never heard|dont recogni[sz]e|didnt know|didnt recogni[sz]e|unknown)\b|\b(?:ask(?:ed|s)|want(?:ed|s)|need(?:ed|s))(?: me)? (?:to (?:log|sign) in|(?:for )?my (?:\w+ )?(?:card|address|pass ?word|details|bank|log-?in|number))|\b(?:was|is|its|just|came up|page) blank\b|\bnothing happened\b|\bbit (?:odd|strange|weird|funny)\b")),
    ("phishing", (r"\b(?:gave|given|told|read|shared|handed|supplied|confirmed|typed|entered|put|filled)\b(?: \w+){0,6} " + _SECRET, r"\b(?:over the phone|on the phone|callers?|rang|phoned|called (?:me|us)|stranger|(?:man|lady|woman|bloke|guy|chap) (?:who|from|on)|(?:from|in) (?:the|an|a|that|this) (?:e-?mail|text|message|link)|prize|survey|competition|voucher|qr)\b")),
    ("phishing", (r"\b(?:parcels?|deliver\w+|royal mail|dpd|evri|hermes|hmrc|tax (?:refund|rebate)|rebate|paypal|dhl|fedex|amazon|netflix|dvla|tv licen[cs]\w+|customs|microsoft|bank|barclays|prize|won|winner|inheritance|docusign|linkedin)\b", r"\b(?:e-?mail\w*|text\w*|sms|links?|rang|phoned|message|whats ?app)\b",
                  r"\b(?:fee|quid|pay (?:£|\d|a)|verify|confirm (?:my|your|the|our)|suspended|unpaid|refund|re-?deliver\w*|owed?|update (?:my|your|our)|expir\w+|claim|within \d+|not expecting|wasnt expecting|didnt order|havent ordered|dont have an account|never (?:used|ordered|had)|wants? my|won an?)\b")),
    ("phishing", (_PHONED + r"|\b(?:e-?mail\w*|text\w*|message)\b", _PRETEND, r"\b(?:ask\w*|want\w*|need\w*|pass ?word|details|code|number|card|pay\w*|install|download|link|hung up|refund|problem with|virus|fix|gave|given|told|user ?name|log-?in)\b")),
    ("phishing", (r"\b(?:e-?mail (?:from|that|saying|asking|says)|text (?:from|saying|that|asking)|callers?|rang|some(?:one|body)|(?:man|woman|lady|bloke|guy|chap)|message (?:from|saying|asking)|link)\b", r"\b(?:ask(?:ing|s|ed)|want(?:s|ed|ing)|need(?:s|ed)|telling|says?)(?: \w+){0,6} (?:my|our|the|your) " + _SECRET, r"\b(?:e-?mail|text|rang|phone\w*|call\w*|message|link)\b")),
    # nobody can work
    ("outage", (r"\b" + _MANY + r".{0,60}?" + _DOWN + "|" + _DOWN + r".{0,60}?\b" + _MANY,)),
    ("outage", (r"\b(?:none of (?:us|them)|no ?(?:one|body))(?: \w+){0,6} (?:has|have|gets?|getting|got) (?:any )?(?:internet|network|wi-?fi|e-?mails?|access|power|phones?)\b|\b(?:powers?|electricity) (?:has |is )?(?:gone|out|off)\b",)),
    ("outage", (r"\b(?:servers?|web ?site|web ?shop|online shop|phone (?:lines?|system)|switchboard|(?:stock|order\w*|warehouse|till|booking|payment|accounts) systems?|tills|card (?:machines?|readers?|terminals?)|scanners|broadband|power|electricity)\b(?: \w+){0,4} (?:down|dead|offline|crashed|gone off|went off|is off|(?:isnt|arent|is not|are not|stopped) (?:taking|working|accepting|responding))\b|\b(?:web ?sites?|servers?|tills?) down\b|\bpower ?cut\b",)),
]
_COMPILED = [(kind, [re.compile(p, re.I) for p in groups]) for kind, groups in _RULES]
# Questions about training, paperwork or prevention, and jokes: nothing has happened. Not used when somebody writes that they have done it.
_CALM = re.compile(r"\b(?:training|e-?learning|course|refresher|drill|exercise|quiz|posters?|leaflets?|webinar|polic(?:y|ies)|template|newsletter|simulat\w+|hypothetical\w*|lol|haha+|joking|jokes?|not literally|figurative\w*|so to speak|metaphor\w*|"
                   r"how (?:do|can|would|should|to)(?: \w+){0,3} (?:spot|recogni[sz]e|avoid|prevent|protect)|(?:what|who|how|where)(?: \w+){1,6} (?:if|when|in case)(?: \w+){1,4} (?:lose|loses|lost|get|gets|is|are|goes|steals?|stolen|clicks?|sends?|breaks?))\b|"
                   r"^(?:what if|in case)\b|\b(?:insur\w+|(?:report|claim|loss) forms?)\b", re.I)
_DID = re.compile(r"(?<!if )\b(?:i|ive|we|weve|he|hes|she|shes|they|theyve|some(?:one|body)|my \w+)(?: \w+){0,3} (?:clicked|opened|typed|entered|gave|sent|lost|left|plugged|scanned|paid|transferred|downloaded|(?:was|were|been|got|had) stolen)\b", re.I)
# It is over: found again, sorted out, long ago.
_OVER = re.compile(r"\b(?:(?:found|got) (?:it|them|my|the|him|her)(?: \w+){0,6} (?:again|back|after all|in the end)|(?:its|it has|has|have|was|its all|all) (?:(?!any|some)\w+ )?(?:turned up|sorted|resolved|fixed|been found|handed in|handed back|working again|back up)|turned up (?:again|in|this|after|under|at)|^found (?:it|them)|please ignore|ignore (?:my|the) (?:last|previous|earlier)|false alarm|panic over|never ?mind|"
                   r"(?:last|back in|that was in) (?:year|spring|summer|autumn|winter|january|february|march|april|may|june|july|august|september|october|november)|(?:years?|months?) ago|found (?:it|them) (?:in|under|on|behind|down)|(?:already|now) (?:sorted|reported|dealt|resolved|fixed))\b", re.I)
_NOT = {        # per kind: words that turn the meaning round
    "danger": re.compile(r"\bon fire\b(?=.{0,80}\b(?:pages|jams?|record|sales|orders|brilliant|great|well done|legends?|keep it up)\b)|\b(?:sales|team|you(?:re| are| lot| guys)?|we(?: are|re)?|figures|numbers|inbox|phones)(?: \w+)? on fire\b", re.I),
    "outage": re.compile(r"\b(?:every(?:one|body)|others?|(?:all|rest)(?: \w+){0,3}) else(?:s)?(?: \w+){0,3} (?:fine|ok|okay|works?|working|can|has|is|does|do|seems?)\b|(?<!not )(?<!isnt )(?<!wasnt )\b(?:just|only) (?:me|mine|my)\b|\b(?:heating|radiators?|kettle|coffee|toilets?|lift|microwave|dishwasher|vending|fridge|printer|copier|hear|microphone|headset|see me|shar(?:ed|ing) my)\b", re.I),
    "lost": re.compile(r"\bkeyboard|\bat home\b|\bon my desk\b", re.I),
    "fraud": re.compile(r"\bmy (?:own |new )?(?:bank|account|sort)|\bi(?:ve| have)? (?:changed|switched|moved|got a new)(?: \w+){0,2} banks?\b", re.I),
    "malware": re.compile(r"\b(?:off sick|poorly|stomach|tummy|flu|gp|doctor|feeling|in bed|kids?|nursery|contagious)\b", re.I),
}


def find(text: str, extra: dict[str, list[str]] | None = None) -> dict | None:
    """{"kind", "word"} when the text describes an emergency. ``extra``: words the company added per kind."""
    norm = re.sub(r"\s+", " ", unicodedata.normalize("NFKC", text or "").replace("\u2019", "'"))
    for kind, words in (extra or {}).items():
        for word in words:
            if word and unicodedata.normalize("NFKC", word).lower() in norm.lower():
                return {"kind": kind, "word": word}
    if urgent_ja_zh.WRITING.search(norm):
        return urgent_ja_zh.find(norm)
    kept = [i for i, c in enumerate(norm) if c != "'"]
    bare = "".join(norm[i] for i in kept)
    if _OVER.search(bare) or _CALM.search(bare) and not _DID.search(bare):
        return None
    for kind, groups in _COMPILED:
        hits = [p.search(bare) for p in groups]
        if all(hits) and not (kind in _NOT and _NOT[kind].search(bare)):
            return {"kind": kind, "word": ", ".join(dict.fromkeys(norm[kept[h.start()]:kept[h.end() - 1] + 1][:40] for h in hits))}
    return None
