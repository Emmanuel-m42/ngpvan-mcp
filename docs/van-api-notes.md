# Where the VAN details came from

The puller, the parser and the fake VAN follow the sources below. This lists which one each piece rests
on, so it's clear what to check first against a real key. Nothing here has been confirmed against a
live key yet; `ngpvan-mcp-keycheck` tests each item once there is one. The README's Assumptions table
has the same list with how much each matters if wrong.

## From the official docs (docs.ngpvan.com)

- Base URL `https://api.securevan.com/v4`; HTTP Basic auth with the Application Name as username and
  the API key plus `|0` (My Voters) or `|1` (My Campaign) as password.
- The key's context: it "identifies an API user in an instance, database tab, and committee", and
  "the API will only return data available to that context". Changed Entity Export has to be
  enabled for the key by NGP VAN.
- `POST /changedEntityExportJobs` with `dateChangedFrom` (required, within the last 90 days),
  `dateChangedTo` (optional, after the start and not in the future), `resourceType`,
  `excludeChangesFromSelf`, `fileSizeKbLimit`. It answers 201 with the job.
- `GET /changedEntityExportJobs/{exportJobId}`: `jobStatus` is `Pending`, `InProcess`, `Error` or
  `Complete`; `files` is a list of `{downloadUrl, dateExpired}`; `message`, `code`,
  `exportedRecordCount`.
- Rows in a file are always the **current version** of each record, not the version at
  `dateChangedTo`. File links expire after 20 days.
- `GET /changedEntityExportJobs/changeTypes/{resourceType}` returns `ChangeTypeID`,
  `ChangeTypeName`, `Description`. The puller treats any change type whose name mentions deletion as
  a deletion.
- `GET /changedEntityExportJobs/fields/{resourceType}` lists a resource's fields with `fieldName`,
  `fieldType` and `isCoreField`; a field that isn't core must be named in `requestedFields` on the
  job. The puller reads it and requests the configured evidence columns VAN offers.
- `GET /canvassResponses/contactTypes`, `/inputTypes`, `/resultCodes` (bare arrays of ID and name).
  Input types are named, such as Bulk and API; some committees add their own.
- `GET /minivanExports?generatedAfter=&$expand=canvassers`: each list sent to MiniVAN with the
  canvassers it went to; `GET /minivanExports/{minivanExportId}` for one.
- The Users section documents district field assignments (`/users/{userId}/districtFieldValues`).
- `GET /districtFields` lists the district fields (`districtFieldId`, `name`, `parentFieldId`,
  `isCustomDistrict`); the docs name Precinct as a common one. A District Field carries
  `districtFieldValues`, each with an `id` and a `name`.
- `GET /people/{vanId}` for one person, whose record has a `districts` array. The docs list `Districts`
  as an `$expand` for `GET /people`. Reading a person is a medium throughput endpoint: about 5 requests
  a second on the middle tier, per key.
- `ContactsSurveyResponses` and `ContactsActivistCodes` are Changed Entity Export resources, each with its own job. Their
  columns come from `fields/{resourceType}`; the docs page doesn't list them. Archived codes are left out unless the job
  says `includeInactive: true`, so the puller says it.
- `GET /surveyQuestions` and `GET /activistCodes` give the names for the IDs, in pages, and take `statuses` (Active,
  Archived, Inactive). The puller asks for all three.
- `GET /people/{vanId}/activistCodes` returns each code with `canvassedBy` and `dateCanvassed`, both null in the docs'
  example. The puller doesn't call it. It shows that VAN has a place for who recorded a code, and that it can be blank.
- A code can be applied with no contact history record (`omitActivistCodeContactHistory`), so a code with no knock is
  ordinary.
- `GET /apiKeyProfiles` for the committee the key belongs to.
- The standard error envelope `{"errors": [{"code", "text"}]}`; a 429 carries the wait in its text.

## From public code that appears to have run against a live key

- The ContactHistory header
  `ContactsContactID,VanID,ResultID,CanvassedBy,CommitteeID,CreatedBy,DateCreated,DateCanvassed,InputTypeID,ContactTypeID,ChangeTypeId,ErrorMessage`
  and the date format `9/28/2026 3:07:00 PM`, from the tests and source of
  [ngittlen/slack-solidarity-helper-tools](https://github.com/ngittlen/slack-solidarity-helper-tools)
  (`src/lib/server/van/contact-sync.test.ts`), whose source says the date format was verified live.
  The parser is built to that header and matches column names without regard to case.
- That `CanvassedBy` and `CreatedBy` are VAN user IDs, and that a ContactHistory row carries
  `CommitteeID`, also matches the warehouse sync columns in TMC's
  [dbt-ngpvan](https://github.com/move-coop/dbt-ngpvan).

- That `GET /people/{vanId}` takes `districts` in `$expand`, from
  [move-coop/parsons](https://github.com/move-coop/parsons) (`parsons/ngpvan/people.py`), which passes it.

## From descriptions of the same tables somewhere else

The columns of the two survey and code exports are taken from these. Both describe VAN's tables as they're copied into a
data warehouse, not the header of this export:

- Bonterra's Pipeline Data Dictionary, version 4.0 (November 19, 2024), linked from "Developer Documentation for Pipeline
  Cloud" on help.bonterratech.com.
- TMC's public [dbt-ngpvan](https://github.com/move-coop/dbt-ngpvan), with the same columns.

They give `ContactsSurveyResponseID` and `ContactsActivistCodeID` as the keys, then `VanID`, `ContactsContactID`,
`SurveyQuestionID` and `SurveyResponseID` or `ActivistCodeID`, `CanvassedBy`, `CommitteeID`, `DateCanvassed`,
`DateCreated`, `DateModified`, `InputTypeID`, `ContactTypeID` and a few more. Everything but the key can be blank.

## Not yet confirmed against a live key

- **Who recorded a survey answer or code.** It is very likely in the export, as `CanvassedBy`, but that isn't confirmed
  against a live key. If it's missing or blank, the canvasser on the knock is used (`ContactsContactID`). With neither,
  the answer is in no count and the tools say how many. If the file has neither column, they give no number at all.
  An answer with a blank `DateCanvassed` takes its knock's date. With no knock either it's in no count, and the tools say how many.
  The key check tests both columns, and how often the two agree.
- **The precinct lookup.** This version asks for `districts` on a single person and models the shape of each
  entry in the array. The parser takes the documented
  District Field, a single value or plain text, by field ID or name. The key check reads five people and
  reports only which fields came back. If it doesn't work, doors show as not placed.

- **Whether the API user's permissions narrow contact history** across the key's committee. A
  narrowed export would undercount every program. The key check compares a sample day with what VAN
  shows.
- **Rows from other committees.** The export carries `CommitteeID`, which suggests a key can see
  more than one; every row is filtered to the program's committee either way.
- **Database mode.** MiniVAN canvassing on the voter file lands in My Voters (mode 0); a key in the
  wrong mode would miss it. `data_status` shows the key's committee and database.
- **Names for user IDs.** The export gives `CanvassedBy` as an ID. This version reads names from MiniVAN
  exports (canvassers and creators).
- **The 90 day window.** The first pull starts at most 90 days back, as the docs set it.

## Modeled, not documented

- **Evidence columns.** Team, division, campaign, script and MiniVAN campaign are not in the core
  header above. If `fields/ContactHistory` offers them, `[export.optional_columns]` maps their names
  (`TeamID`, `ScriptID` and `MiniVANCampaignID` are placeholders). If they aren't mapped, counting
  is unchanged (it rests on `CanvassedBy` and the roster).
- **What `CanvassedBy` holds on bulk rows.** In field practice, an upload that doesn't map
  `CanvassedBy` is credited to the uploading account. The server takes `CanvassedBy` as it
  is, so those rows count only if the uploading account is on the roster, and as that account's.
- **The MiniVAN export response.** The docs' example has `minivanExportId`, `name`, `createdBy` and
  `canvassers`, whose ID it spells `canvassserId`; the puller reads that and `canvasserId`. That those
  values are the same IDs as `CanvassedBy` is modeled.
- **The list number.** The number an organizer sees is the printed list's (`number`, such as
  "35536745-88712" in the docs' example), not `minivanExportId`. Public code that ran live found most
  exports named "List" and that number, so the number is read from the name when it has that form.
  The demo's names carry a typed name too, "List 35536745-88712 (Harbor turf 12)"; that pairing is modeled.
- The fake data itself: every committee, program, office, person, ID and count in `demo/riverbend.py`
  is made up. So is every question, answer and code in `demo/riverbend_answers.py`.

## The live key check: `ngpvan-mcp-keycheck`

One read only command runs every check and prints pass, fail or unknown per assumption:

1. `GET /apiKeyProfiles`: committee and database mode, against the config.
2. `GET /changedEntityExportJobs/resources`: is ContactHistory granted?
3. `fields/ContactHistory` and `fields/ContactsSurveyResponses`: the column list, and whether team,
   script or MiniVAN campaign columns can be requested.
4. `changeTypes/ContactHistory`: which ID means deletion.
5. One export job over the last day, through the real puller into a throwaway database: the header,
   the date format, `CanvassedBy` against `CreatedBy` on MiniVAN and bulk rows, the `CommitteeID`
   values.
6. `GET /minivanExports?$expand=canvassers` and one export by ID: do `canvasserId` values equal
   `CanvassedBy` values, and do the exports name every account that knocked?
7. The contact type and input type lookups.
8. With a precinct tracker set: `GET /districtFields`, and five people with `$expand=districts`. Does the
   precinct field exist, and does a person carry its value?
9. For survey answers and for activist codes: the columns, the deletion type, a one day export, whether it shows who
   recorded each one and the knock it goes with, whether those two agree, and the names for the IDs. Door counts don't rest on
   any of these.

`--end-to-end` then runs the full puller into a temporary database and the reporting tools against
it. The report records shapes only (headers, field names, ID types, counts of distinct values),
never voter rows, voter IDs, precincts or names. `--demo` runs it against the fake VAN, and
`--demo-break minivan_ids`, `columns`, `recorder` or `recorder_and_knock` shows a failure.
