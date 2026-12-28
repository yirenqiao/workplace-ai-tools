"""English forms of asking, small words, and words that mean the same in an office. Used by english.py.

Every line here makes an old answer easier to reuse, so every line can also cause a wrong one. Only what is the same in any sentence
belongs here: "limit" and "maximum" do, "price" and "fee" do not. The lists were written for this program; no dictionary was copied.
"""
from __future__ import annotations

import re


def _table(text: str) -> list[tuple[re.Pattern, str]]:
    """One rule a line: what stands there => what it becomes. A blank on the left also stands for a hyphen, "_" on the right for a blank."""
    rows = [line.split(" => ") for line in text.strip("\n").splitlines()]
    return [(re.compile(rf"(?<!\w)(?:{left.replace(' ', '[ -]')})(?:(?!\w)|(?<= ))"), right.replace("_", " ")) for left, right in rows]


def _groups(text: str) -> dict[str, str]:
    """The first word of a line stands for all of them. No word may stand in two lines: it would join two meanings."""
    out: dict[str, str] = {}
    for line in text.strip().splitlines():
        words = line.split()
        for w in words:
            assert w not in out, w
            out[w] = words[0]
    return out


# ---------------------------------------------------------------- around the question
_WH = r"(?= (?:what|when|where|who|whose|which|how|why|if|whether)\b)"
LEAD = re.compile(r"^(?:[\s,.:;!-]+|(?:"
                  r"hi|hello|hey|hiya|(?:good )?(?:morning|afternoon|evening)|(?:there|all|team|everyone|folks|both)(?=\s*[,!.-])|excuse me|sorry(?: to (?:ask|bother you)(?: again)?)?|thanks|thank you|cheers|ok|okay|so|well|just|please|pls|kindly|"
                  r"(?:a |just a )?(?:quick|silly|stupid|simple|small|random) (?:question|one)|question(?=\s*[:,-])|help(?=\s*[:,!-])|urgent|"
                  r"(?:can|could|would|will) (?:you|someone|somebody|anyone|anybody)(?: please| kindly| quickly| briefly| possibly)*(?: (?:tell|remind|help|advise|inform|explain(?: to)?|clarify|confirm|let|show)(?: (?:me|us)\b)?(?: (?:with|know|out)\b)?)?|"
                  r"(?:please |kindly |quickly |briefly )*(?:tell|remind|advise|inform|let|show) (?:me|us)(?: know)?|explain(?: to me)?|(?:clarify|confirm)" + _WH + r"|"
                  r"(?:do|does|would|did) (?:you|anyone|anybody|someone|somebody)(?: here)?(?: happen to)? (?:know|remember)|any(?:one|body) know|any idea|"
                  r"i(?: am| was)? (?:just |still )?(?:wonder(?:ing)?|curious|not sure|unsure|trying to (?:find out|work out|understand|remember))|i (?:just )?(?:need|want|would like|would love) to (?:know|find out|ask|check|understand)|"
                  r"i (?:do|can) not (?:know|remember|recall|find out|understand|work out|tell)" + _WH + r"|i (?:have )?(?:forgot|forgotten)" + _WH + r"|"
                  r"give (?:me|us)(?= (?:the|our|my)\b)|what i (?:want|need) to know is|my question is|is it (?:true|correct|right) that|am i right (?:in thinking )?that"
                  r")(?=[\s,.:;!?-]|$))", re.I)
TAIL = re.compile(r"(?:[\s,.:;!?-]+|(?:\bplease|\bpls|\bthanks?(?: you)?(?: (?:in advance|so much|a lot|very much))?|\bcheers|\bmany thanks|\b(?:any )?(?:help|advice|ideas?)(?: (?:please|welcome|appreciated))?|\bdo you know|"
                  r"(?<=[,-] )(?:right|correct)|\bis that (?:right|correct)|\bor not|\bthough|\banyway))$", re.I)

# ---------------------------------------------------------------- the same thing under several names
SAME = _table(r"""
(?:mobile|cell|cellular) (?:tele)?phones? => mobile
line (?:manager|boss) => manager
new (?:starter|hire|joiner|recruit|employee|staff|staff member|team member|member of staff|colleague|worker)s? => newstarter
members? of staff|staff members?|team members?|members? of the team => employee
(?:bank|public|national) holidays? => bankholiday
statutory sick pay => ssp
(?:sick|fit|doctors?|medical|gp)(?: s)? (?:note|certificate)s? => sicknote
annual (?:leave|holidays?)|paid (?:holidays?|leave|time off)|holiday leave|vacation(?: time)?|pto => holiday
leave (?=allowance|balance|entitlement|requests?\b|year|days?\b|form|calendar) => holiday_
(?<=much )leave|(?<=days of )leave|(?<=days )leave|(?<=take )leave|(?<=book )leave|(?<=request )leave|(?<=unused )leave|(?<=remaining )leave|(?<=booking )leave|(?<=requesting )leave|(?<=taking )leave => holiday
(maternity|paternity|parental|compassionate|bereavement|adoption|study|unpaid|sick|sickness|special|extra) leave => \1 leavedays
time off in lieu|toil|days? (?:off )?in lieu => toil
holiday (?:entitlement|allowance|quota) => holiday entitlement
holiday balance => remaining holiday
holiday days?|days? (?:of )?holiday => holiday
(?:still )?(?<!they )(?<!they have )(?<!she )(?<!he )(?<!has )(?<!who )(?<!employee )left(?= *[?.!,]*$| (?:this|in|for|over|to|until)\b)|still (?:got|have(?! not)|available)|remaining => remaining
unpaid(?! leave)|not yet paid => not paid
retention (?:period|time)s?(?: (?:of|for))? => how long keep
works? from home|working from home|wfh|home ?working|(?:works?|working) (?:remotely|at home)|remote work(?:ing)? => wfh
(?:pay|wage|salary) slips?|payslips? => payslip
pay ?days?|(?<=when )(?:do|does|will|are|is) (?:i|we|staff|employees|everyone) (?:get |be |getting )?paid => payday
off (?:sick|ill) => sick
in per ?cent|percentages?|percent(?= of\b) => percent
(?:pay|salary|wage) (?:rise|raise|increase)s? => payrise
extra hours => overtime
pension (?:scheme|plan|fund) => pension
notice periods?|period of notice|length of notice => notice
(?:probation|probationary|trial) periods? => probation
(?:performance|annual|yearly) (?:review|appraisal)s? => appraisal
subject access requests?|dsars? => dsar
part ?time(?:rs?)?(?: (?:employees?|staff|workers?))? => parttime
full ?time(?:rs?)?(?: (?:employees?|staff|workers?))? => fulltime
(net|gross|basic) (?:pay|wages?) => \1 salary
take home pay => net salary
(?:work|works|worked|working|do|did|does|doing|done) overtime => overtime
(?:taxi|cab) (?:rides?|fares?|journeys?|trips?|costs?) => taxi
stores?(?= (?:close|open|shut|closing|opening|manager)) => shop
fixed term => fixedterm
(?:automatic )?out of office(?: (?:auto ?)?(?:reply|message|note|response|email))?|ooo(?: (?:reply|message))?|auto(?:matic)? ?repl(?:y|ies) => outofoffice
(?:conference|meeting) rooms? => meetingroom
board rooms? => boardroom
car ?parks?|car parking(?: spaces?)?|parking (?:spaces?|spots?|bays?|areas?|places?) => parking
first ?aid (?:kit|box)(?:es|s)? => firstaidkit
first ?aiders? => firstaider
(?:fire )?(?:assembly|muster|evacuation) points? => assemblypoint
fire (?:drill|practice)s? => firedrill
(?:hard|safety) hats?|(?:safety )?helmets? => hardhat
safety (?:boots?|shoes?|footwear)|steel toe(?:cap|d|capped)?(?: (?:boots?|shoes?))? => safetyboots
(?:safety|protective) (?:glasses|goggles|spectacles)|eye protection|goggles => safetyglasses
(?:hi|high) ?vis(?:ibility)?(?: (?:vest|jacket|waistcoat|clothing)s?)? => hivis
personal protective equipment|protective (?:equipment|gear|clothing) => ppe
(?:maximum|max) (?:load|weight)|(?:load|weight) limit|load capacity => weight limit
fork ?lifts?(?: trucks?)?|fork trucks? => forklift
hotel (?:rooms?|stays?|accommodation|costs?|expenses|bills?|prices?)|overnight (?:stay|accommodation)s? => hotel
(?:on|for|during|when on|while on) (?:a |an |any |my |our )?(?:business|work) (?:trip|travel|journey)s?|(?:when |while |if )?(?:i am |we are |i |we )?(?:travell?ing|travel|away) (?:for work|on business|for business) => onbusiness
(?:my |our |their |your )?own (?=\w)|personal (?=car|phone|laptop|device|email|vehicle|computer|usb|mobile|tablet)|private (?=car|phone|laptop|device|email|vehicle|computer|usb|mobile|tablet) => own_
(?:work|company|firms?|business|office) (?=(?:phone|laptop|mobile|car|van|computer|tablet|vehicle|device|email)s?\b) => company_
usb (?:sticks?|drives?|keys?|memory sticks?|flash drives?)|memory sticks?|flash drives?|thumb drives? => usbstick
wi ?fi|wireless (?:network|internet|lan)|wlan => wifi
e ?mails? => email
(?:e|electronic) ?signatures?|digital signatures?|sign(?:ed|ing)? electronically => esignature
log ?ins?|log ?ons?|sign(?:ing)? in(?:to)?|logg(?:ed|ing) (?:in|on)(?:to)?|log into => login
sign(?:ing|ed)? up(?: (?:for|to))?|enroll?(?:ed|ing|ment|s)?(?: (?:in|on|for))?|regist(?:er|ers|ered|ering|ration) for => join
turn(?:s|ed|ing)? down|say(?:s|ing)? no(?: to)?|decline[sd]?|declining|refus(?:e|es|ed|ing|al) => refuse
turn(?:s|ed|ing)? on|switch(?:es|ed|ing)? on|power(?:s|ed|ing)? (?:on|up)|(?:start|boot)(?:s|ing|ed)? up => switchon
turn(?:s|ed|ing)? off|switch(?:es|ed|ing)? off|power(?:s|ed|ing)? (?:off|down) => switchoff
get(?:ting)? rid of => delete
throw(?:s|n|ing)? (?:away|out)|dispos(?:e|es|ed|ing|al)(?: of)? => dispose
(turn|switch)(?:s|es|ed|ing)? ((?:\w+ ){1,4})(on|off) => \2switch\3
(?:send|bring|give|hand)(?:s|ing)? ((?:\w+ ){1,3})back => return \1
hand(?:s|ed|ing)? ((?:\w+ ){1,3})in => submit \1
hand(?:s|ed|ing)? in|turn(?:s|ed|ing)? in|send(?:s|ing)? in|sent in|submission(?: of)? => submit
fill(?:s|ed|ing)? (?:in|out) => fillin
apply(?:ing)? for|applied for|applies for|application for|ask(?:s|ed|ing)? for => request
send(?:s|ing)? back|sent back|bring(?:s|ing)? back|brought back|give(?:s|n)? back|giving back|hand(?:s|ed|ing)? back => return
claim(?:s|ed|ing)? back|paid back|pay(?:s|ing)? back => claim
expenses? (?:claim|report|form|sheet)s? => expenseclaim
sign(?:s|ed|ing)? ?off(?: on)?|giv(?:e|es|en|ing) (?:the )?(?:ok|okay|go ahead|green light)(?: (?:to|for))? => approve
look(?:s|ed|ing)? after|tak(?:e|es|en|ing) care of|in charge of|responsible for|deal(?:s|ing)? with|handl(?:e|es|ed|ing) => responsible
get in touch with|(?:speak|talk)(?:s|ing)? to => contact
let (?=\w+ know\b) => tell_
tell(?:s|ing)?|told|inform(?:s|ed|ing)?|notif(?:y|ies|ied|ying) => tell
carr(?:y|ies|ied|ying) (?:over|forward)|roll(?:s|ed|ing)? (?:over|forward) => carryover
(?:is|are|was) (?:broken|faulty|out of order|defective)|(?:breaks?|broke) down|stops working|(?:does|do|is|are|has|have|did) not (?:work|working|worked)|stopped working|not working|out of order|broken|faulty => broken
stock ?tak(?:e|es|ing)|inventory count|stock count(?:s|ing)? => stocktake
stock levels?|inventory levels?|in stock => instock
sales (?:revenue|figures?|numbers|total)|total sales|(?<!staff )(?<!employee )turnover|revenue figures? => sales
when (?:are|is) (?:we|you|the \w+) open => what openinghours
run(?:s|ning)? out|ran out|comes? to an end => finish
cover(?:s|ed)? the costs? of|pays? the costs? of => pay for
(?:(?:that|which) )?(?:costs?|costing|worth|valued at) (?=[£$€]|(?:more|less) than|over|under|up to) => 
in (?:days|weeks|months|hours|minutes|years)(?= *(?:$|[,?.])) => 
how high (?=(?:is|are|was|were) .*\b(?:average|value|price|rate|cost|limit|deposit|fee|discount|budget|turnover|salary|bonus|rent)\b) => how much_
how far (?=(?:behind|ahead|over|under|below|above)\b) => how much_
who (?:do|should|can|must) (?:i|we) (?:have to |need to )?(?:call|ring|phone|telephone|contact|get in touch with|speak to|talk to|ask|tell|inform|go to|turn to) => who contact
which (?:staff|employees?|people|person|colleagues?) => who
put (.{3,40}?) on (?:my |our |the )?expenses => claim \1
(?:on (?:my|your|our|their|his|her) own|by (?:myself|yourself|ourselves|themselves)) => alone
pick(?:s|ed|ing)? up => collect
get(?:s|ting)? hold of => get
over (?=the (?:weekend|holidays|summer|phone)\b) => 
whose (?:approve|approval|permission|sign ?off|authorisation|ok|okay|consent) (?:do (?:i|we) need|is (?:needed|required)|must (?:i|we) (?:have|get))(?: (?:for|to))? => who approve
opening (?:hours|times)|business hours|hours of opening => openinghours
terms of payment|payment terms => paymentterms
(?:somebody|someone|anybody|anyone) else => other person
sum(?:s|med|ming)? up|summar(?:y|ies)(?: of)?|summari[sz]e[sd]?|summari[sz]ing => summarise
mak(?:e|es|ing) ((?:it|this|them|the|my)(?: \w+)?) shorter => shorten \1
(day|week|month|year) one => first \1
shorten(?:s|ed|ing)?|cut(?:ting)? down|condens(?:e|es|ed|ing) => shorten
translat(?:e|es|ed|ing|ion|ions)(?: of)? => translate
how (?:do|would|can|should) (?:you|i|we|one) say(?= .* in \w) => translate
put (?=.* in(?:to)? (?:english|german|french|spanish|polish|welsh|italian|dutch|portuguese|romanian|chinese|japanese)\b)|what is (?=(?:\x02|this|that) in \w) => translate_
(?:i need|i want|i would like) (?=(?:a|an|some) (?:\w+ ){0,4}(?:email|letter|message|reply|reminder|note|draft|text)\b) => write_
(?:calculate|work out|compute|convert) (?=[£$€]?\d|[\w -]+ (?:percent|per cent)\b) => what is_
(?:how (?:can|do|should|could) (?:i|we)|what can (?:i|we) do to) (?:fix|repair|solve|resolve|sort) (?:it|this|that)(?: out)? => what should i do
how (?:does|do) (?:it|this|that) work => how
what is (?:the )?(\w+) intervals?(?: (?:of|for))?|(\w+) intervals? => how often \1\2_
(?:have|has|got) access to => can use
(?:open|available|accessible) to => can
air ?con(?:ditioning|ditioner)? => aircon
id (?:card|badge|pass)(?:es|s)?|(?:staff|security|access|entry) (?:card|badge|pass)(?:es|s)?|swipe cards? => badge
set(?:s|ting)? (?:it |them |this |one )?up => setup
back(?:s|ed|ing)? up => backup
get(?:s|ting)? married|wedding(?: day)?|marriage => wedding
""")

GROUPS = _groups("""
sick sickness ill illness unwell poorly
customer customers client clients
supplier suppliers vendor vendors
colleague colleagues coworker coworkers
employee employees staff worker workers personnel
manager managers boss bosses
laptop laptops notebook notebooks
computer computers pc pcs
phone phones telephone telephones
mobile mobiles smartphone smartphones cellphone cellphones
password passwords passcode passcodes
begin begins began begun beginning start starts started starting commence commences commencing
finish finishes finished finishing end ends ended ending expire expires expired expiring expiry
close closes closed closing shut shuts shutting
open opens opened opening
delete deletes deleted deleting deletion remove removes removed removing removal erase erases erased erasing
change changes changed changing amend amends amended amending amendment modify modifies modified modifying modification alter alters altered altering alteration
fix fixes fixed fixing repair repairs repaired repairing mend mends mended
buy buys buying bought purchase purchases purchased purchasing
send sends sending sent ship ships shipped shipping dispatch dispatched dispatching despatch despatched
pay pays paying paid payment payments
keep keeps keeping kept retain retains retained retaining retention store stores stored storing storage
invoice invoices invoiced invoicing bill bills billed billing
quote quotes quotation quotations estimate estimates
contract contracts agreement agreements
claim claims claimed claiming claimable expense expenses expensed reimburse reimburses reimbursed reimbursement reimbursable reimbursing
salary salaries wage wages
sales revenue revenues
increase increases increased increasing rise rises rose risen rising
decrease decreases decreased decreasing reduce reduces reduced reducing reduction reductions
invite invites invited inviting invitation invitations
attend attends attended attending attendance participate participates participated participating
write writes writing written wrote draft drafts drafted drafting compose composes composing
rewrite rewrites rewriting reword rewording rephrase rephrasing
polite politely courteous courteously
approve approves approved approving approval approvals authorise authorises authorised authorising authorisation permission consent
sign signs signed signing signature signatures
lose loses losing lost loss mislaid misplaced
steal steals stealing stole stolen theft
request requests requested requesting
book books booked booking bookings reserve reserves reserved reserving reservation reservations
cancel cancels cancelled cancelling canceled canceling cancellation cancellations
contact contacts contacted contacting
resign resigns resigned resigning resignation quit quits quitting
dismiss dismisses dismissed dismissing dismissal sack sacked sacking
recruit recruits recruited recruiting recruitment hire hires hired hiring
complain complains complained complaining complaint complaints
visitor visitors guest guests
toilet toilets loo washroom washrooms
lift lifts elevator elevators
limit limits maximum max cap caps ceiling
minimum min
taxi taxis cab cabs
train trains rail railway
training trainings
trained
flight flights plane planes airfare airfares fly flying flew
hotel hotels accommodation
lorry lorries truck trucks
deliver delivers delivered delivering delivery deliveries
parcel parcels package packages
replace replaces replaced replacing replacement replacements swap swaps swapped swapping
return returns returned returning
refund refunds refunded refunding
inspect inspects inspected inspecting inspection inspections
restart restarts restarted restarting reboot reboots rebooted rebooting
restore restores restored restoring recover recovers recovered recovering recovery
install installs installed installing installation
attach attaches attached attaching attachment attachments
connect connects connected connecting connection connections
renew renews renewed renewing renewal renewals
arrive come comes coming came arrives arrived arriving arrival arrivals
marketing
accounting accountancy
engineering
setting settings
sales_event sale
shop shops
cover covers covered covering
goods
customs
overalls
terms
wear wears wearing wore worn
bring brings bringing brought
choose chooses chose chosen choosing choice
break breaks breaking broke
drive drives driving drove driven
sell sells selling sold
hold holds holding held
eat eats eating ate eaten
large big
add adds added adding insert inserts inserted inserting
collect collects collected collecting collection collections
small little
fast quick quickly
join joins joined joining register registers registered registering registration
refuse reject rejects rejected rejecting rejection
advert ad ads adverts advertisement advertisements
software program programs
suspicious dodgy
merge merges merged merging combine combines combined combining
work workplace
pdf pdfs
cv cvs
leave leaves leaving
child children kid kids
destroy destroys destroyed destroying destruction shred shreds shredded shredding
insure insured insures insurance
valid validity
frequent frequently frequency
calculate calculates calculated calculating calculation compute
rule rules policy policies regulation regulations guideline guidelines
all every each everybody everyone
anyone anybody
other another others else
person people persons
""")

# nobody has to be asked whether these mean the same
OPPOSITES = [set(x.split("/")) for x in """before/after over/under above/below until/since begin/finish open/close first/last next/last big/small new/old more/less most/least increase/decrease limit/minimum buy/sell join/leave join/resign arrive/depart
switchon/switchoff lock/unlock install/uninstall up/down out/back accept/refuse import/export hot/cold high/low early/late add/delete right/left parttime/fulltime temporary/permanent customer/supplier employee/customer own/company
order/cancel book/cancel send/get lose/find male/female summer/winter morning/evening morning/afternoon""".split()]
# verbs that may be left unsaid: "the deadline for (submitting) timesheets". They only count when both questions have one and the two differ
LIGHT = _groups("""
get gets getting got gotten receive receives received receiving obtain obtains obtained obtaining
give gives giving given gave provide provides provided providing
take takes taking taken took
make makes making made create creates created creating produce produces
use uses using used
go goes going gone went
put puts putting
have
find finds finding found see sees seeing seen view views viewing check checks checking checked look looks looking looked locate located
submit submits submitted submitting
""")
EXTRA = frozenset("function term abbreviation acronym official officially normally usually generally ever really quite simply correct right proper properly".split())          # say nothing by themselves
STOP = frozenset("""a an the of in on at to into onto for from by with within as and or but nor so than then also while throughout be is are was were been being am do does did done doing has had having i we you one it its there here this that these those
my our your me us mine ours yours any some about regarding concerning re via if whether when which who whom whose what how would will shall could because please just still yet already such s t d ll ve m e g ie eg etc mr mrs ms miss dr
actual actually thing things something anything someone somebody maybe perhaps roughly approximately upon toward towards rather myself ourselves yourself themselves""".split())

# who can do something to somebody: here the order of the words decides who does it to whom
PERSONS = frozenset("customer supplier manager employee colleague contractor visitor driver director agency bank tenant landlord patient resident apprentice newstarter candidate applicant buyer seller owner inspector auditor accountant courier subcontractor parent child teacher department team".split())
# "the company car" is something else than "my car", but in "the company gym" and "is the company closed" the word says nothing
COMPANY = frozenset("car van phone mobile laptop computer tablet device vehicle bike card creditcard credit email account address number name registration secretary accounts driver insurance director logo".split())
# they belong to the word behind them: "the printer on the second floor" is not "the second printer on the floor"
MODIFIERS = frozenset("first second third fourth fifth last next new old own company other same main big small all both only average minimum temporary permanent agency parttime fulltime senior junior paid unpaid free early late spare external internal".split())
# nouns that say by themselves what kind of answer is wanted: "what is the notice period" is "how long is the notice period"
VALUE = {"howmuch": frozenset("limit minimum rate value price cost fee budget balance salary sales profit bonus discount deposit vat tax total charge fine premium percent weight size height width length depth speed temperature age allowance entitlement capacity mileage margin loan credit rent refund".split()),
         "howlong": frozenset("notice period length duration time warranty probation limit minimum break".split()), "many": frozenset("number entitlement holiday limit minimum balance capacity attendance size".split()),
         "when": frozenset("date time day begin finish openinghours payday".split()), "howoften": frozenset("frequent interval".split())}
# light verbs that may also stand on one side only, by what is asked: "the deadline for (submitting) timesheets", "where (do I find) the key"
UNSAID = {"until": {"submit"}, "how": {"submit"}, "howlong": {"take", "use", "give"}, "howmuch": {"take", "use"}, "many": {"take", "use"}, "howoften": {"use"}, "what": {"use"}, "yesno": {"use"}, "": {"use", "take"}}
MEASURE = {"heavy": "weight", "high": "height", "tall": "height", "wide": "width", "deep": "depth", "big": "size", "large": "size", "fast": "speed", "hot": "temperature", "warm": "temperature", "cold": "temperature", "old": "age", "far": "distance", "loud": "volume"}
