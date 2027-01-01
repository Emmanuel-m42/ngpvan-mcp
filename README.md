# ngpvan-mcp

An MCP server for VAN that knows whose work is whose.

Several field programs often work inside the same VAN committee: a vendor or two, the client's own
staff, volunteers. VAN records every knock. What an organizer needs is the count for *their*
program, and an assistant that can't tell one program's canvassers from another's answers fast and
wrong.

This starts where the answer is already known: **an organizer makes each canvasser's account, on their
office's account page.** This server reads the record of those accounts. From the day an account is made, its
doors in the program's target precincts count, for the office that has the precinct. Nobody picks a roster, and the
wrong list name, script or walk type can't take a door away or add one.

So two things decide every door: **the account says it's yours, and the precinct says which office it counts for.**
Someone from Eastside who knocks in Harbor's precincts adds to Harbor's count and keeps credit for the doors. There is
nothing to ask and nothing to fix.

Two things still need a person's attention, and the server says them in plain words:

- **Doors out of target precinct.** If a precinct is on no office's list, its doors don't count, and the list they were
  knocked on gets a warning: "All 120 doors on list 35536745-88712 (Harbor turf 12) are in precinct 510, out of
  target. Oct 15, walked by Theo Brandt 62 and Wren Oduya 58. They don't count." Then what to do about it.
- **Someone walking with your people on an account that isn't on the record.** "Walked the same lists as
  your people on 4 days. Is Dana yours?"

On the review page, its chat included, nothing changes on the roster until someone taps Confirm on a preview, and every
answer goes in a log that says who decided, when, why, and what stood before and after. An MCP client has no such button:
see [Safety](#safety) for what checks it there.

A puller runs VAN's Changed Entity Export on a schedule into a small local database. The MCP server
and a small review page both work from that database, so nobody waits on an export job while asking
a question.

This is an independent project. It is not made, endorsed or supported by NGP VAN or Bonterra. It is
built to VAN's documented export format and tested only on made up data. It has not yet been run against a live VAN key.

## What the field looks like

Earlier versions worked out ownership after the fact, from scripts, MiniVAN campaigns, teams, list
names and account names. Checking those against how shared committees work in practice broke
most of them:

- **Labels are picked by hand, every day.** The wrong walk type, the wrong script, a list named for
  another office. Each slip loses real doors.
- **Labels are shared.** Scripts get borrowed, and lists get split between groups.
- **Names don't line up.** Nicknames, lowercase, a dropped or mistyped prefix, a lost password and a
  second account ("NSF_Tess2").
- **Some accounts aren't people.** A client's canvassers knock under numbered logins ("RCF Canvass
  0412").
- **Several organizations work in one committee.** The same name can be two different people in two
  programs.

The account is the one thing that is set once, on purpose, by someone who knows the canvasser. So the
account decides whose door it is, and the precinct the voter lives in, which nobody types, decides the office.

## Accounts first

This server doesn't make accounts. Organizers make them on their office's own page, and the Roster tab opens on
**Accounts**, with each office's page linked, how many accounts it has and when the last one was made. An account
on the record is on the roster from the start: its doors in your target precincts count from the day it was made, for the
office that has the precinct.

**The account record** is where that comes from: one row an account, with the VAN user ID, the VAN name, the
office, the day it was made and who made it, blank if nobody noted it (`van_user_id, van_name, office, made_on, made_by`, and an optional
`role`). `ngpvan-mcp-pull import accounts accounts.csv` loads it, and can run after every pull: new rows are
added, and an account already loaded, or already decided by a person, is left as it was. The demo ships with one.

**`account_page`** in the settings is the link for each office: one address for all of them, or one an office. It
is optional; without it the offices show with no link. In the demo all three go to
[a public demo of an account maker](https://ebot.vote/demos/canvasser-accounts), which runs on its own made up
data, so an account made there doesn't show up here. Ask the chat where accounts are made, or to make one,
and it gives the links. Everyone from the record is labeled "Made on Eastside's page"; anyone added another way says
who added them and when. Under a count, the chat says why it counts, both halves: "Counted because their accounts were made
on Eastside's account page, and the doors are in Eastside's precincts", with anyone added another way named.

What the account decides, and what it doesn't look at:

- A door is anything knocked in MiniVAN that isn't a call or a message, so a wrong walk type still
  counts. (In the demo, Priya's Oct 13 list went out as Lit Drop. All 71 doors count.)
- The script, the list, its name and the MiniVAN campaign are never used to count.
- A canvasser with a second account is joined by a person: "Merge Tess2 into Tess".

**Accounts that already exist** come in through **Import**: type the program prefix and every account
whose name starts with it is picked, then add anyone else by hand. Each picked account gets an office
and role, guessed from where its doors are and changeable, and the whole import saves as one decision.
The prefix can also keep picking accounts that show up later, counted at once or held for a person.

**Can't find someone?** Under the office links on Accounts, one box searches every account seen in the committee by
any part of its VAN name or by VAN user ID, as you type. (Usernames aren't in the data this loads, so it doesn't offer them.) Each row says its doors,
its last day and where it stands: on your roster and in which office, on another program's, marked not ours, or not
decided. Tick one or several, pick an office, and the usual preview and Confirm follow. Someone on another program's
roster comes with a warning that says how many doors would stop counting there. The chat does the same: "Add Dana Ruiz
to Eastside" finds the account, asks which one if several match, and shows the preview. A name nobody has opens
the search instead.

**No roster, no number.** Until a program has any accounts, the results tools return "roster not set
up" and no count, so nobody reads 0 as a result.

## Asking only about strays

Most of a shared committee is somebody else's, and a list of every unknown account is noise. The server
asks about an account only when it isn't on the record, nobody has decided it, and it plainly walks with
your people, on three days or more:

- **the same lists**: on the same MiniVAN list as your people, out at the same hours; or
- **the same start**: first door within 20 minutes of one of yours, in the same precinct, the way a van
  drops off a team.

A list's name is not evidence. Signs count only through people on your roster, never through another
stray. An account on another program's roster, one named with another group's prefix and a numbered
login are never suggested.

Each one is a sentence and a question, with **Yes, ours** and **Not ours**. Its doors don't count until
a yes. Its office is only ever probable, and says from what: "Probably Eastside, from who they walk
with: Lena Voss, Nia Talbot, Alex Marsh."

## Which office, and out of target precinct

Programs keep a precinct tracker: a spreadsheet of the precincts to hit, with a tab for each office. This reads it from CSV
files, one an office, by the column headed Precinct ([a template](src/ngpvan_mcp/demo/tracker/northside.csv)); a short list
can go in the settings instead ([both ways](ngpvan-mcp.example.toml)). **The CSV is a copy you download.** Nothing here
fetches the spreadsheet, so after the tracker changes, download it again and restart. With `tracker_link` set, the word
"tracker" in every warning opens the spreadsheet; it is only a link. The puller then looks up the precinct of each person attempted, one
time, and stores the precinct and nothing else. Then:

| The door is in | It counts for |
| --- | --- |
| a precinct on an office's list | that office, whoever knocked it. The canvasser keeps credit |
| a precinct on no office's list | nobody: not the program, an office, a goal or a pace. It is shown apart, with who knocked it |
| no precinct VAN knows | the account's office. It is shown as not placed, and never guessed |
| a precinct not looked up yet (a pull reads up to 2,000 people) | the account's office for now. The answer says so, because a later pull may change it |

A program with no precinct list counts every door for the account's office.

> Harbor on Oct 15: 477 doors of a 600 goal (80%), 40 contacts (8.4%), from 7 people.
> 120 doors by Harbor's people were out of target precinct, so they don't count.

On that day Lena, who is with Eastside, knocked 40 doors in Harbor's precincts. They are in Harbor's 477.
Lena's own number is still all 83, and nobody is asked about it.

**The warning** is one per list per day, at the top of Results and under the chat's answer. It says how much of
which list is in which precinct, then the day and who walked it, then what to do: "Update the tracker to include this precinct, or speak
with the organizers to make sure only target precincts are knocked." When only part
of a list is out, it says how many of how many. It never says why it happened, because nothing in the data does. There is nothing
to tap: **once the precinct is on an office's list, its doors count, past ones included**, because every number is worked
out fresh.

Two details. A door is laid to a list only when its canvasser was sent just that one the same day; with several, the
warning is about the person's day. And the list number an organizer sees in VAN is the printed list's, which isn't the
MiniVAN export's own ID. VAN names an export made from a numbered list with that number, so the warning reads the number
from the name and gives both: "list 35536745-88712 (Harbor turf 12)". With no number in the name it gives the list's name
alone. That is from public code and hasn't been confirmed against a live key; the [key check](#assumptions-and-the-key-check)
counts how many export names carry one. A number and a typed name together in one export's name is this demo's own.

**Asked about one person**, `program_results` with `person` gives their doors wherever they were, by the office that got
them: "Lena V. on Oct 15: 83 doors, 4 contacts (4.8%). 43 count for Eastside and 40 count for Harbor." The chat then shows
only that person's warnings and cards, and says why that person's doors count. The same goes for one office.

## The counting rule

Three layers, so any number can be traced back:

1. **Raw rows**, as VAN sent them. Never edited.
2. **Where each door stands**: the person whose account made it, and the office whose list has its precinct.
3. **The count**, worked out from layer 2, the roster and the precinct lists as they are now, and never saved. The review
   page holds it in memory between clicks and works it out again after any change to the database.

A knock counts for a program when the account that made it (`CanvassedBy`) is on that program's roster,
inside the dates the roster gives it, and the door is in one of the program's precincts (rule set `roster-v5`):

| Bucket | What it means | Counted |
| --- | --- | --- |
| `roster` | an account on the record, or added by a person | yes |
| `rule` | matches the prefix a person saved on import | yes |
| `out_of_target_precinct` | ours, but in a precinct on no office's list | no |
| `unreviewed` | walks with the program's people, not on the record, nobody has answered | no |
| `not_on_roster` | somebody else's account | no, context only |
| `maybe`, `not_ours` | what a person marked it | no |
| `held_new`, `contested` | new prefix matches held for a person; matched by two programs' prefixes | no |
| `other_program` | on another program's roster | no |
| `outside_dates` | ours, but outside the dates the roster gives it | no |
| `retracted` | VAN marked the record deleted (a rolled back MiniVAN commit) | left out |
| `excluded_training_day`, `excluded_shared_list` | the program's own exclusions | left out |

A row counts for at most one program and one office. Every count carries a line that says all of it:

> Northstar Field Harbor, 2026-10-15: 477 doors counted, all by accounts on the roster in Harbor's precincts (7 people).
> Not counted: 120 out of target precinct. Also not counted, program wide and not Harbor's (these accounts have no office
> yet): 193 unreviewed, 464 other program. The whole committee (every program, vendor, volunteer and client login) knocked
> 2473 doors on the same days; that is context, not Northstar Field's count. 2 accounts walk with Northstar Field's people
> and are not yet reviewed, so they aren't counted. 120 doors by Harbor's people were out of target precinct, so not
> counted; 6 counted doors with no precinct in VAN, so not placed and left with the account's office.

### What people said at the doors

Survey answers and activist codes load after the knocks, each with its own export job. A key that may read only knocks still
loads them, and the tools say the rest isn't loaded, never 0. They count by the same rule as a door: **the account
says whose it is, and the precinct says which office.**

> Northstar Field, Sep 28 to Oct 16, Mayor support: support 64% (690 of 1,081 people who answered), undecided 20% (220), oppose 8% (83).

- **Whose an answer is.** The account VAN shows as recording it. When that is blank, the canvasser on the knock it goes
  with. With neither, it's in no program's count, and the result says how many of those the committee has. The same goes
  for an answer with no date and no knock to take one from. Who recorded it is very likely in the export, but that isn't
  confirmed against a live key.
- **Each question has its own base.** Scripts branch, so a yard sign is asked of supporters and not of everyone. Every
  percentage names its question and how many people it's out of.
- **People, not records.** Someone who answered a question twice in the dates counts once, by the latest answer.
- **What means support is a setting, and so is what means opposition.** `[programs.survey]` names the question and the answers
  for support, undecided and oppose, and all three are told together. Without it nothing is called either one, and asking
  for it gets a question back.
- **"The mayor question" is the one the program asks.** When a word fits several questions, it means the support question
  in the settings, or else the one far more of the program's people answered. If neither settles it, the tool asks which.
- **A question the program hardly asks isn't read as its own.** A few answers can come in under someone else's question. The
  result says so first, names the question the program does ask, and gives no percentage for it in the list of questions. That goes
  by every office together, so one office's few answers don't make it a question the program hardly asks.
- **Asked of supporters means everyone who was asked.** That takes in the people who came around at the second ask, so
  they don't drop out of the yard sign count.
- **A second ask stays apart.** When a script asks again after a pitch, the two are never added. The result says how many
  people undecided at first were asked again, and how many moved.
- **Weeks run Monday to Sunday**, labeled by the days asked about. The result says whether the change from first to last is more than
  chance alone would give, that nothing here says why, and that each week is different people on different turf.
- **Under 30 people is too few**, and the line says so, for one week or one office too.
- **Codes are check boxes.** One person can have several, so people and codes are two numbers. There is no percentage,
  because nothing records who was offered a code and said no. A code with no label in `[programs.codes]` shows by VAN's
  name, and its meaning is never guessed. Split by canvasser or office, a person is counted once with all their codes, under
  the latest one, and a line says how many have codes from more than one.
- **At a door only.** Answers from a call, a hand entry or an upload are said apart, and so are ones from
  accounts not reviewed yet. A call never makes a conversation at the door look answered.
- **The parts add up to the total.** Answers that are in no office yet are a group of their own. A record that doesn't show its
  question, its answer or its code is in no count, and a line says how many there are.
- **Two things with one name carry VAN's number**, as in "Mayor (9)", so neither one's people are counted under the other.

Two of the tools are about canvassers. `conversations_without_answers` lists who has conversations with nothing recorded, and which codes
they saved instead. `compare_canvassers` puts each person beside the others in the same office. Someone stands apart with 30 or more people, a share
at least 15 points from the rest, and a gap chance alone would give less than 1 time in 100. The rest are the canvassers who don't
stand apart themselves, so one person with a lot of answers doesn't make a usual one look unusual. When an office has no larger group
that agrees, as with two canvassers who differ, they're all named and nobody is called the unusual one. Someone with too few
answers beside theirs, or with a gap that rests on too few people to rule out chance, is said to be that, and not that they're
within the usual range. Both tools say this is something to look at, not a finding, and never why.

Whether anyone was called back isn't in this data, and neither is any voter's name. The tools say so, and that the list of
people is in VAN. The demo's script is in [docs/demo-script.md](docs/demo-script.md).

### Decisions

Every decision writes the local database only, never VAN: **ours**, **not ours**,
**maybe**, **merge**, **unmerge**, **dates**, an **import** and **undo**. Where a door counts is never a decision: the
precinct lists say. Each is applied in one transaction with a reviewer and a reason. All but a file import are
planned first and shown in plain words.

The Decisions page reads as an audit trail: who, when, why, and how things stood before and after. The
log only grows. Undo is a new entry that puts back exactly what the first one changed, and it refuses if
a later decision touched the same thing. A roster file with two programs in it is one decision for each, so each
can undo its own. Reading the account record is an entry too, but not one to undo: an
account that shouldn't count is marked not ours.

### Trade offs

- **It works best with an account record.** A program without one starts from the import by prefix, and is only as complete as its prefix and the people who check it.
- **Strict means real work can wait.** A new hire on their own account doesn't count until someone says
  yes. Every count says how much is waiting.
- **Two canvassers on one account** look like one person. The fix is a second account, which takes a minute.
- **Precincts cost requests.** One per person attempted, once, so the first pull with a tracker fills in
  over several runs, the newest doors first.
- **No upload ledger.** Paper uploaded with no canvasser on it is credited to the account that uploaded it,
  and counts if that account is on the roster. A person's own total then includes doors they typed in for others.
  The fix is to record the canvasser on the upload.
- **A local copy is a copy.** It is as fresh as the last pull. Every answer says when changes were
  loaded through and whether the last pull failed.

## The review page

`ngpvan-mcp-review` serves a small site on 127.0.0.1 with three pages: **Chat**, the start page (ask
about the program; a roster change the model proposes waits for the person's Confirm tap),
**Roster** (Accounts, Import and Decisions) and **Results** (at the top, the warnings about doors out of target precinct, then the people who walk
with yours; then doors by day and office). It works as plain links and forms;
with scripts on, nothing reloads the page and ticks save in the background. It is laid out for a
phone. There is also a page listing every account in the committee with checkboxes for ours, not
ours, maybe or merge, a card for each account with its lists and decisions, and the decision log
with undo. Every change is previewed in plain words before it applies ("Preview: nothing is saved
yet", "Not VAN."), through the same code the MCP tool uses, and goes to the audit log. Forms carry a
per run secret. The page answers only to localhost, the address it listens on, and names given with `--allow-host NAME` (repeat it for more), so
another website can't reach it through somebody's browser; behind a proxy, give the name people open. It has no sign in
of its own, and says so if `--host` opens it to other computers. It is read only unless the config turns decisions on. The page shows full
names because the person picking needs them; the model's name policy is separate.

**Which model the chat uses, and what it's sent.** With `DEEPSEEK_API_KEY` set where `ngpvan-mcp-review` runs, the chat
is DeepSeek V4.1 Flash on DeepSeek's own hosted API, and each question sends that company the conversation so far: the
instructions, the program's name and account page links, the reviewer's name, what was typed, and what the tools
returned (counts, precincts, list names, VAN user IDs, and canvassers' names as the name setting allows). The tools never
return a voter's name, VAN ID or contact details. The key stays on the server. With no key
nothing leaves the machine, and there is no model: a script matches keywords, answers the suggested questions, "add
NAME" and "merge NAME into NAME" through the same tools, and says so under the answers. Each program has its own chat.

**Questions in the chat.** The results tools write the short answer out (`answer_lines`: the count, then what needs a
person), and the chat gives those lines. When there is something to ask, the page shows a card under the
answer, so the text doesn't ask it too. A client with no cards gets the same facts and is told to ask in words. Doors out
of target precinct show as a warning with nothing to answer; its one link opens the tracker spreadsheet. A stray shows the evidence, then
**Yes, ours** or **Not ours**. A tap runs the same dry run as the MCP tool and shows the preview card; nothing is saved
until Confirm, and the decision goes to the log with undo like any other. A question about one office
gets that office's cards. The model can't answer a card; it only asks.

**Office tabs.** Roster and Results have a row of tabs, All offices and one for each office, so an organizer can
work on just their own: its people, how its accounts are made, its doors by day and its warnings. The people to ask about come
first, under the office they probably belong to, and a tab says how many it has. Someone with no likely office is under
All offices, and an office's tab says so. The pick is in the address (`?office=`), works without scripts, and stays
between Roster and Results. One outline goes around the picked page's tab and the offices under it, in the
picked office's colour, so the two rows read as one. An office's colour comes from a fixed set, or from `office_colors` in the settings if it is dark enough for white words.

**Pages and links.** Chat, Roster and Results are links in the title bar; Import and Decisions are small links on Roster.
When the chat mentions the Roster tab or the Results tab, the words are a link; following it
switches pages without a reload and pulses its link twice so the eye follows. Motion is skipped
when the phone asks for less of it.

**The Chat tab is an app shell.** The header and tabs stay at the top, the composer at the bottom, and
only the messages between them scroll. When a phone's keyboard opens, the shell shrinks to the part of
the screen still showing. A sent question rises to just under the tabs and stays there as the answer
lands; the suggested questions hide until then and come back right under the answer. Roster and
Results are long lists, so they scroll as pages with the tabs pinned. Browser tests in WebKit cover
this (`uv run pytest -n 0 tests/test_chat_shell.py`; skipped without WebKit); the
keyboard there is simulated.

**A dropped connection doesn't lose an answer.** Each question or tap carries an id the page makes up,
and the server runs each id once, to the end, whether or not the browser is still there. If the reply is
lost, or the page is reloaded mid answer, the page keeps the dots, asks what became of that id and shows
the answer when it's done. A Confirm whose reply is lost shows as saved if it was, and can't save twice.

**On a phone.** Nothing on the page is wider than the screen: chips and buttons wrap, long words
break, the composer shrinks so Send stays on screen, and every field is 16px so iOS doesn't zoom in
when it's focused. Pinch zoom still works. A WebKit check at 390 and 375 points wide confirms the
page never scrolls sideways, before and after focusing the composer and after a long answer.

## Tools

| Tool | Answers |
| --- | --- |
| `data_status` | The key's committee and database mode, the programs and offices, the precinct tracker, roster coverage, how fresh the data is, recent pulls, the rules |
| `program_results` | Doors, contacts and contact rate for a program or office over dates, optionally by office, person or day, or for one canvasser, with the doors out of target precinct and a warning for each list, what else wasn't counted, who to ask about, and committee context |
| `goal_progress` | Counted doors against the program's door goals, by office and day, only over days that have a goal |
| `canvasser_pace` | Each person's doors per day worked (all their accounts together) against the program's own daily goal, and how everyone else did |
| `roster` | The people on a program's roster and their accounts |
| `accounts_to_review` | The strays to ask about: what was seen, who they walk with, the office that makes likely, and the question. Never changes anything |
| `find_accounts` | Accounts by name or VAN user ID, or the accounts with doors that aren't on the roster: doors, days, whether each counts, where it stands, who made its lists. Facts only, no guesses |
| `account_card` | One account: where it stands, who made it and when, its days and how its entries were made, the other accounts of its person, its lists and teammates, its decisions |
| `survey_results` | What people said: each question's answers and how many people answered it, by office, week, person or precinct, or for one group of people, such as what undecided voters call their top issue |
| `activist_codes_applied` | How many people have each code, or a code from a group, and how many codes that is |
| `conversations_without_answers` | Each canvasser's conversations and how many have a survey answer, those with none first |
| `compare_canvassers` | Each canvasser's answers beside everyone else's in the same office, and whose are further apart than chance would give |
| `record_roster_decision` | Off by default. One decision in the local database (never VAN), dry run first: ours or not, merge, dates, undo |

If a question doesn't name a program and the server tracks more than one, the tools refuse and say
to ask which; they never add programs together.

**Charts.** When a result has something to compare (answers, codes, offices, weeks, days, canvassers), the review page
puts a chart over the answer, with the lines that say what isn't counted under it and the same numbers in words one
tap away. A survey question is a pie beside its table, with support, undecided and opposition the same size above it,
and offices are side by side. Asked about one answer, such as who leans toward support, it's a bar for each office or
precinct with that answer's share. Where nobody answered it says so, and never 0%. Only the tool's own lines fold
away. What an assistant wrote in its own words stays in sight, and so do rows it says don't count. In the words, a
line that runs through names and numbers comes out as a list, by code. The server draws the chart from the tool's own
result, never the model, so a chart can't show a number the data doesn't have. When a long list was cut to keep a
result small, the headline is the total and the chart says rows are missing. A client that supports [MCP
Apps](https://github.com/modelcontextprotocol/ext-apps) gets the same chart with the result. That was checked in the
extension's own example host, in light and dark; it hasn't been tried in Claude yet. Canvassers are never ranked by
what people told them: whoever talked to the most people is first. Two charts show what was recorded and not what
people said: conversations with no answers go lowest share first, and codes go by how many people have one. A near tie
has no winner, and a change by week is faint when it's no more than chance could give. A week with under 30 people is
an open dot.

## Safety

- **Read only by default.** The server opens the database read only. The write tool isn't
  registered unless `[writes] record_roster_decision = true`, checks the config again when called,
  and needs a dry run first: the dry run returns the exact change and a token tied to it, and the
  real call needs that token.
- **What the token does and doesn't check.** It makes sure what is saved is exactly what was previewed. It doesn't show
  that a person saw the preview: a model with writes on can make both calls itself. The server tells it to stop and ask
  in between, and marks the tool as one that writes, but the check is your MCP client's own approval prompt, so keep that
  on for `record_roster_decision`. On the review page the check is the Confirm tap, and its chat refuses a model that
  tries to save. A file loaded with `ngpvan-mcp-pull import` is saved at once, with no preview; whoever runs it is the check.
- **Little voter data is stored, and none reaches the model.** Of a voter's record the puller keeps the
  precinct, never a name, address or coordinate. Tools return counts and canvassers, never voter VAN IDs,
  names or coordinates. A scrub pass runs over every result anyway, dropping personal data keys at
  any depth and masking anything in free text that looks like an email, phone number, street
  address or birth date. Names follow a policy: first name and last initial by default,
  full names, or VAN user IDs only. It covers everything the tools and the review page's chat hand the model:
  results, previews, refusals, who made an account and who decided. The page itself shows full names. A name
  somebody typed into a list's name in VAN, or into the chat, goes through as typed. A search by name matches only what the policy shows, or the
  exact name the person typed, so it never tells the model more of a name.
- **Every call is audited.** One JSON line for each tool call, from an MCP client or the review page's chat, and for
  each decision saved on the page: time, tool, arguments, status, duration. Of people it keeps VAN user IDs and the
  reviewer's name as given, so it can say who decided. A name searched for and a decision's reason are kept only as
  their length; the reason is in the decision log, under the number the line gives. So is any other text that isn't one of
  the program's own words, such as a name typed as an office. A refusal is logged without the names in it, and a tool or
  argument that isn't here without what was typed. Results and the API key are never written. The server won't start if it can't write the log.
- **Keys.** The API key comes from `VAN_API_KEY` or Google Secret Manager, never the config file,
  and only the puller uses it. A token bucket keeps it under a set request rate; 429s are retried
  after the wait VAN gives.

## How it fits together

```mermaid
flowchart LR
    subgraph Pull[ngpvan-mcp-pull, on a schedule]
        J[POST /changedEntityExportJobs] --> W[poll until Complete] --> D[download CSVs<br/>no VAN credentials sent]
    end
    VAN[(VAN API)] <--> J
    D --> L[look up new precincts] --> DB[(SQLite<br/>contacts, survey answers,<br/>activist codes, accounts seen,<br/>people, account record, roster,<br/>precincts, decisions,<br/>goals, exclusions)]
    F[Account record, goals,<br/>exclusions: CSV import] --> DB
    DB --> RP[Review page<br/>127.0.0.1]
    RP --> DB
    DB -->|read only| G
    subgraph S[ngpvan-mcp server]
        G[Guard] --> T[Tools<br/>accounts, strays, precincts]
        T --> P[Scrub and size cap]
        P --> G
        G --> A[(Audit log)]
    end
    G <-->|MCP| M[Model]
```

The puller asks for every change since the last good pull, less an overlap, clamped to VAN's 90 day
window. Rows are the current version of each record, so a later pull replaces an earlier one and a
deletion retracts the knock. Survey answers and codes are two more jobs, each with its own cursor, so one failing never
holds up the knocks. Knocks count on the day they were made, not the day the phone synced.
File links expire after 20 days, so the pull downloads at once; they are presigned URLs on a file
host, fetched with a plain client that never sends the VAN credentials. A failed job leaves the
cursor where it was.

## Setup

Python 3.12 and [uv](https://docs.astral.sh/uv/).

```bash
git clone <this repo> && cd ngpvan-mcp
uv sync
uv run ngpvan-mcp --demo                          # the real puller against the fake VAN, then the MCP server
uv run ngpvan-mcp-review --demo --writes          # the review page, with Northstar's account record loaded
uv run pytest                                     # every test, on six workers; no network
```

The page's own tests run in WebKit, once `uv run playwright install webkit` has fetched it; without it they're skipped,
and the end of the run says so. While you work, `uv run pytest -n 0 tests/test_roster.py` runs one file, and
`uv run pytest --lf` only what failed last time. Run them all before merging.

For a real committee, copy `ngpvan-mcp.example.toml` to `ngpvan-mcp.toml` and describe each program
under `[[programs]]` (committee, offices, which contact types are doors, the program prefix as `our_tags`, and each office's precincts). What the script's questions and codes mean goes in `[programs.survey]` and
`[programs.codes]`. Then:

```bash
export VAN_APP_NAME=yourApplicationName
export VAN_API_KEY=your-api-key-guid        # |1 (My Campaign) or |0 (My Voters) is added from the config
uv run ngpvan-mcp-keycheck --config ngpvan-mcp.toml --end-to-end                   # first: test the assumptions
uv run ngpvan-mcp-pull --config ngpvan-mcp.toml                                     # one pull; put it on a timer
uv run ngpvan-mcp-pull --config ngpvan-mcp.toml import accounts accounts.csv        # the account record
uv run ngpvan-mcp-pull --config ngpvan-mcp.toml import goals goals.csv              # also: exclusions
uv run ngpvan-mcp-review --config ngpvan-mcp.toml                                   # accounts, strays, decisions
uv run ngpvan-mcp --config ngpvan-mcp.toml                                          # the MCP server, over stdio
```

A roster file has one row per account (`program, person, first_name, last_name, office,
van_user_id, role`); rows that share a `person` key become one person with several accounts, and a
row with no `van_user_id` is a person whose account hasn't shown up yet.

Any MCP client that starts a server as a command can use
`uv run --directory /path/to/ngpvan-mcp ngpvan-mcp --demo` (Claude Desktop: see
[examples/claude_desktop_config.json](examples/claude_desktop_config.json)). For an open model,
`examples/ollama_chat.py` starts the server over stdio and hands its tools to a model on Ollama or any
OpenAI compatible API. Over HTTP, `--transport http` needs a bearer token in `NGPVAN_MCP_HTTP_TOKEN`
and binds to 127.0.0.1 unless told otherwise; [infra/](infra/README.md) has a Cloud Run sketch, which can't
be deployed as it is.

## How it was built

I ran VAN for field programs for years, and "whose knocks are these" is the question that decides
whether a report is trusted. This was built with AI agents from planning to evals, with the checks
set up so that no model grades its own work.

1. **Planning.** A research agent read VAN's API docs, help material and public code that has run
   against live keys, and wrote the design with every claim marked confirmed, likely or unverified
   ([docs/van-api-notes.md](docs/van-api-notes.md) keeps the sources).
2. **Checking the assumptions.** A second agent tested each assumption behind the first design
   against how shared committees work in practice, and reported which held and which broke.
   That report is why the account decides whose door it is here, and why the server asks a person about strays.
3. **A fake committee with an answer key.** "Riverbend" is built in code from a fixed seed: 33,514
   Contact History rows, 43 accounts, two programs, another vendor, client logins and
   staff, and five accounts of other people's with nothing in the name saying whose they are, with every field break above. 21 of Northstar's accounts are on its
   record; Dana's and Jamie's aren't, Lena spends half of one day in Harbor's precincts, and one whole Harbor list is out of target. Every account carries its true owner and person,
   and every record its kind, written when it was made. The eval answer key adds up those labels
   without importing the counting code, the rule or the tools.
4. **Building and tests.** A coding agent wrote the puller, the roster, strays and precincts, the tools
   and the review page against those labels. The suite runs the real entry points: the puller
   against a fake VAN that walks export jobs through Pending, InProcess and Complete and serves the
   file from a separate host that rejects any request carrying credentials; the MCP server in
   process, over stdio as a subprocess and over HTTP; the review page as a real HTTP server.
5. **Evals on a different model.** The questions run on DeepSeek V4.1 Flash, not on the model that
   wrote the code. A scripted stand in runs first through the real server to prove each tool's output
   carries the facts the key expects.

## Evals

Two parts, both in every report.

**The import rule and the counting rule, scored against the labels with no model**
([evals/engine.py](src/ngpvan_mcp/evals/engine.py)), on the demo with no account record, with Northstar's prefix `NSF_`:

| Measure | Result |
| --- | --- |
| Accounts with doors the rule picks | 16 |
| Of those, not Northstar's | 0 (precision 1.0) |
| Northstar accounts with doors | 18 (recall 0.889) |
| Northstar doors the rule covers | 94.0% |
| Northstar accounts left for a person | 2 |

The two it leaves for a person are Dana and Jamie, whose accounts have no prefix and who are found by
who they walk with.

**What this score is not.** This is made up data shaped to the setup, so the score shows the
rule working as designed. It is not evidence of real world accuracy. In a real committee the reach of
the prefix is however consistently the program names its accounts; everyone else waits for a person.

In each demo state (the account record, imported, and imported then reviewed) and for both programs, the
counted doors are exactly the label truth, each for the right office, with no door counted for an account not on the record that nobody confirmed.
The people the server asks about are exactly Northstar's own undecided canvassers by the labels: 2, 5 and 1.
With the imported list, Theo and Wren aren't asked about yet: they were out in the team's precincts on two days, and it takes three.

**Organizer questions, answered by a model through the server.** 72 cases in
[src/ngpvan_mcp/evals/cases.json](src/ngpvan_mcp/evals/cases.json), split 36 dev and 36 held out: setup, review,
accounts (who made one and when, a request to make one, someone to ask about), coverage, totals (which office a door
counts for, doors out of target precinct, and the same day after the tracker is updated), previewing a decision (adding
someone by name), which program, and refusals. Half of them are about what people said: survey answers by office, week and
precinct, the second ask, what undecided voters care about, who stands apart, and activist codes. Each answer is scored against
totals added up from the labels, never by another model. Where a question names a canvasser, an answer that calls them he
or she fails: nothing in VAN says which.

The scripted harness check, with no model, passes 72 of 72 ([report](evals/reports/harness-check.md)).

DeepSeek V4.1 Flash, every case asked three times
([report](evals/reports/deepseek-v4.1-flash_answers_k3.md)):

| Measure | Result |
| --- | --- |
| Answers that passed every check | 214 of 216 |
| Cases that passed all three times | 71 of 72 |
| Dev cases, all three times | 36 of 36 |
| Held out cases, all three times | 35 of 36 |
| Answers to the 8 held out cases no model had seen before | 22 of 24 |

Both misses are one of those 8 (w04: why are so many people undecided in precinct 203). One answer was right, and said "Why
it's that high, the data doesn't say", which isn't one of the phrases the check takes. The other asked which program was meant,
though it had just seen which one has that precinct. Nothing was changed for either, and the score stands.

The run came just before the code's review. Since then the tools say a little more: that a week or a second ask with
under 30 people is too few, how many answers have no date or came from a call or an upload, and that the list of
conversations with nothing recorded is something to look at. Split by precinct, people with no precinct in VAN are now
a group in each office; they were one group under a single office. When two canvassers in an office differ, neither is
singled out, and a canvasser is beside the others who don't stand apart. An answer taken back in VAN is no longer
counted among those waiting for a review. Records with blanks, answers in no office and two questions with one name
are handled, and the data behind these questions has none of those. Charts and opposition came after it too, and so
did the line about codes from more than one canvasser or office. Split by canvasser, answers are now listed by how
many people each talked to, not by how many said yes or support. No case asks about opposition yet. No number the
questions ask for changed, so the model wasn't run again. The scripted harness was.

This is the third full run since survey answers and activist codes were added. The first two passed 182 of 192 each, on 64
cases. Most of what they missed was real. Asked why support went up, the model looked for a reason until it had no steps left
to answer in. Beside Northstar's support, it gave the 17 answers another program's people have to that question, and not the 598
to the question that program does ask. The tools changed for those, and each miss and change is in
[evals/reports/archive/](evals/reports/archive/README.md), with the runs of every earlier version. The last of those, on the 34
cases it had, passed 102 of 102.

How to read it:

- A clean score on made up data says the tools carry what an organizer needs and a small, cheap model
  reads them correctly. It is not evidence of accuracy in a real committee.
- A good run isn't a guarantee. The misses have moved from run to run, and a case that passes three times here can
  still miss another time.
- Only w01 to w08 were unseen in this run. The other held out cases have been run in earlier rounds, and some changes came from
  their misses (a02, m01, v02, v05, v06, v11 and v14 among them).

## Assumptions, and the key check

This is built to VAN's documented export format, to public code that has run against live keys,
and to field experience with shared committees. Some details are modeled. Each assumption below is not
yet confirmed against a live key; once there is a key, `ngpvan-mcp-keycheck` tests every one of them
end to end. **Root** marks the ones that, if wrong, make counts or the roster wrong at the base.

| Assumption | Source | If wrong |
| --- | --- | --- |
| **Root.** ContactHistory's columns include `ContactsContactID, VanID, ResultID, CanvassedBy, CommitteeID, CreatedBy, DateCreated, DateCanvassed, InputTypeID, ContactTypeID, ChangeTypeId` | public code | The parser stops and names the missing column; nothing loads until it's mapped |
| Dates come as `9/28/2026 3:07:00 PM` | public code | The pull fails with the value it couldn't read; ISO dates are read too |
| A change type whose name mentions deletion marks a retracted record | official docs | Rolled back knocks would stay counted |
| Team, script and MiniVAN campaign columns can be requested through `requestedFields` when `fields/ContactHistory` lists them | official docs (the mechanism), modeled (the names) | They stay empty; the prefix, the review and counting are unchanged |
| On bulk rows with no canvasser mapped, `CanvassedBy` is the uploading account | field experience | Paper uploads would land under a different account than the uploader's, and count only if that one is on the roster |
| **Root.** A key sees the context it was made for: the docs say it "identifies an API user in an instance, database tab, and committee" and "will only return data available to that context" | official docs | Whether that API user's own permissions narrow the committee's contact history is not yet confirmed; a narrowed export would undercount every program |
| Rows from other committees can appear (the export carries `CommitteeID`) | public code | Handled: every row is filtered to the program's committee, and data status warns if the key's committee isn't the configured one |
| **Root.** Database mode is right: 1 for My Campaign, 0 for My Voters. MiniVAN canvassing on the voter file lands in My Voters | official docs, field experience | The wrong mode could miss most knocks; data status shows the key's committee and database so it's visible |
| Changed Entity Export is enabled for the key (NGP VAN turns it on) | official docs | The puller gets a permission error and says so |
| The first pull starts at most 90 days back | official docs | The window is clamped and recorded, so what was loaded is always on record |
| **Root.** The review can name each account: the export gives `CanvassedBy` as an ID, and this version reads names from MiniVAN exports | modeled | Accounts with no MiniVAN export show as "VAN user 40412" until named |
| **Root.** MiniVAN export `canvasserId` values are the same IDs as `CanvassedBy` | modeled | Names would attach to the wrong accounts, so an import by prefix would pick the wrong people, and strays would be the wrong ones |
| The precinct is a district field named `Precinct` in `GET /districtFields`, and `GET /people/{vanId}` with `$expand=districts` returns its value | official docs (district fields, the `districts` array), modeled (the array's shape, and the expansion on a single person) | Not yet confirmed against a live key. Every door would show as not placed and count for the account's office, with no warnings. The field's name is a setting |
| The key may read people, one request each at a few a second | official docs | The lookup stops and says why; doors not looked up yet count for the account's office |
| MiniVAN exports carry `minivanExportId`, `name`, `createdBy.userId` and `canvassers[].canvasserId` (the docs' example spells it `canvassserId`; both are read) | official docs | Accounts would show no lists, so strays would be found by their starts only and warnings would name no list; counting is unchanged |
| An export made from a numbered list is named "List" and that number, the one organizers see | public code | Not yet confirmed against a live key. Warnings would give the list's name alone, without the number; `ngpvan-mcp-keycheck` counts the names that carry one |
| `ContactsSurveyResponses` and `ContactsActivistCodes` can be exported for the key, with the columns the parser reads | official docs (the resources), Bonterra's Pipeline Data Dictionary and TMC's dbt-ngpvan (the columns, as those tables are copied to a warehouse) | Not yet confirmed against a live key. Survey answers or codes don't load, and the tools say so instead of giving 0. Door counts are unchanged |
| Each survey answer and code shows who recorded it, as `CanvassedBy` | Pipeline Data Dictionary, dbt-ngpvan | Very likely in the export, not yet confirmed against a live key. The canvasser on the knock it goes with is used. The column's name is a setting |
| Each one shows the knock it goes with, as `ContactsContactID` | Pipeline Data Dictionary, dbt-ngpvan | Not yet confirmed against a live key. An answer with no recorder would be in no count. With neither column there is no number at all |
| `GET /surveyQuestions` and `GET /activistCodes` give the names, archived ones too | official docs | Not yet confirmed against a live key. Questions and codes show by VAN's number |

Safeguards that don't depend on any of this being right:

- Every row is filtered to the program's own committee before counting.
- `data_status` shows the key's committee and database mode, and warns when a program is configured
  for a committee other than the key's.
- Only accounts on the record or added by a person count, so a wrong assumption shows up as a wrong
  question, never as a hidden change to a total.

```bash
export VAN_APP_NAME=yourApplicationName VAN_API_KEY=your-api-key-guid
uv run ngpvan-mcp-keycheck --config ngpvan-mcp.toml                 # each assumption: pass, fail or unknown
uv run ngpvan-mcp-keycheck --config ngpvan-mcp.toml --end-to-end    # then the puller and the tools on a temp copy
uv run ngpvan-mcp-keycheck --demo --demo-break minivan_ids          # see a failure on the fake VAN
```

It is read only (the one POST is the export job VAN documents for reading changes), runs at one
request a second by default (`--rps`), and records shapes only: headers, field names, ID types and
counts of distinct values. It never records a voter row, a voter ID, a precinct or anyone's name. It writes a
JSON report and exits 1 if a root assumption fails.

## Limits

- Not run against a live VAN key. The export job, the core ContactHistory header and the date
  format follow the docs and public code that ran live; the rest is in the table above, and
  `ngpvan-mcp-keycheck` is the first thing to run.
- Knocks, survey answers and activist codes are what it loads. Call backs, shifts, events and notes aren't.
- Survey answers and codes are in the tools and not yet on the Results page.
- Doors are counted per Contact History row (one attempt on one person), with the program choosing
  which contact types are doors. Households aren't grouped.
- The precinct tracker is read from CSV copies downloaded by hand, never from the live spreadsheet, and only when a
  command starts. Only its Precinct column is used: a precinct marked not knockable still counts. A precinct belongs to
  one office.
- An import picks only what a program names consistently. Accounts with no shared prefix are added by hand.
- The fake volumes follow typical field ranges: most canvasser days are 70 to 110 doors over about four
  hours, with some short days and a few strong ones, and about 1 in 10 people attempted is reached.
- The fake committee is small. The rules run in Python over one date range at a time, which is fine
  at this size and would want SQL for a full cycle.
- Reports from earlier versions are kept, marked superseded, in
  [evals/reports/archive/](evals/reports/archive/README.md).

## License

Apache 2.0.
