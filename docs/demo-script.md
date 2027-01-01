# The demo's door script

The made up canvassers in Riverbend work from this. It's a typical door script, written for the demo: the questions
branch, so each one is asked of different people. That is why every percentage names its own question and how many
people answered it.

## Northstar Field

1. **Ask for the voter by name and say who you are.**
2. **"What's the most important issue to you?"** Pick one: Cost of housing, Health care, Schools, Jobs and wages, Public
   safety, Roads and traffic, Taxes, Child care, Water and flooding, Parks, Transit, Local issue, Other.
   Saved as the survey question *Most important issue*.
3. **"If the election for mayor were today, who would you support?"** Pick one: 1 Strong support, 2 Lean support,
   3 Undecided, 4 Lean oppose, 5 Strong oppose, 6 Other, 7 Not voting. Saved as *Mayor support*. In VAN the number is part of the
   answer's name, "1 - Strong support".
4. **What comes next depends on that answer.**

   | They said | Then |
   | --- | --- |
   | Strong support | No pitch. Go to step 5 |
   | Lean support, Undecided or Not voting | A short pitch, then ask again. Saved as its own question, *Mayor support, second ask*. If they're now a supporter, go to step 5. If not, thank them and stop |
   | Lean oppose, Strong oppose or Other | Thank them and stop |

5. **"How do you plan to vote?"** Supporters only, from October 5. Early, Election Day, By mail, Already voted, Will vote but
   no plan, Unsure, Not voting. Saved as *Vote plan*.
6. **"Can we put a sign in your yard?"** Supporters only. Yes or No. Saved as *Yard sign*.
7. **"Would you volunteer with us?"** Supporters only, and not asked after October 11. Yes or No. A no is saved as No. Saved as *Volunteer*.
8. **Check all that apply.** Supporters only, like the asks above. These are saved as activist codes, not answers, so one person can have several or none.
   - What's been hard: Rent or mortgage, Medical bills, Grocery prices
   - Who they are: Parent, Renter, Veteran
   - Follow up: Ride to vote, Okay to text

If the voter needs someone who speaks Spanish, the canvasser saves the code *Spanish speaker needed* and the
conversation ends there, with no answers.

```mermaid
flowchart TD
    A[Say hello] --> B[Most important issue]
    B --> C{Mayor support}
    C -->|Strong support| P[Vote plan, from Oct 5]
    C -->|Lean support, Undecided,<br/>Not voting| D[Short pitch]
    C -->|Lean oppose, Strong oppose,<br/>Other| Z[Thank them and stop]
    D --> E{Mayor support,<br/>second ask}
    E -->|Supporter now| P
    E -->|Anyone else| Z
    P --> F[Yard sign]
    F --> G[Volunteer, until Oct 11]
    G --> H[Check all that apply]
```

## Everyone else in the committee

- **Lakeline Canvass** has its own script, with two questions: *Mayor likelihood* (Extremely likely, Somewhat likely, Undecided, Somewhat
  unlikely, Extremely unlikely) and *Most important issue*. Its scale isn't Northstar's, so the two are never added.
- **Crestline**, another vendor, asks the same *Mayor support* as Northstar. Its answers never land in Northstar's numbers.
- **The client's own canvassers** ask one question, *Town square plan*: In favor, Against, Not sure.

## What the script means for the numbers

- Yard sign, Volunteer and Vote plan are out of the supporters who answered them, never out of everyone.
- The two asks are never added. The second one covers only people who heard the pitch.
- A code is only ever a count of people. Nobody records who was offered one and said no, so there is no "out of".
- Not everyone gets to the end, and canvassers skip questions, so each question has its own count.
