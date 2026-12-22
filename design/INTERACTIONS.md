# Runway interactions and states

The HTML mock-ups in `mockups/html/` are static snapshots. This file covers how each screen behaves and the states it needs that aren't drawn. Visual rules come from `DESIGN.md`. Data comes from `data/demo-data.json`.

## Global

| Element | Behavior |
|---|---|
| Nav tabs | Route links. Active tab = `aria-current="page"` + ink fill. Pages under Plan (Day by day, At a glance) keep "Plan" active. |
| Sync status | Shows "Synced {relative time}" with a green check. Updates live. If the Canvas session expired: replace with the link "Log into Canvas" (`warn-text`, 14px/700). If the extension isn't installed: "Install the extension" link. No manual sync button is needed. |
| Bell | Badge = count of items in Notifications › Needs you. Hidden at 0. Opens Notifications. |
| Avatar | Opens Settings. |
| Demo badge | While on the demo data, "Demo · resets on reload" sits in the nav and result lines say what the demo did, not what the real app will do (DESIGN §3.54). |
| Any button that does work | On press: lock (`disabled`, `aria-busy="true"`), change the label to the "-ing" form ("Undoing…", "Applying…"), and ignore further presses. On success, swap to the opposite action ("Redo plan"). On failure, restore the button and show an inline error line (see Errors). |
| Every derived number | Is a link or has a tooltip leading to its reason and source. |
| Page change | The tab title becomes "{page} · Runway" and a hidden live region reads it, so screen-reader users hear where they landed. Focus stays where it was (the top of the page after a full load). |

## 01 Connect
- Steps: Install → Pair → First sync. Completed steps show an ink circle with a check. The current step has a 2px ink ring.
- First sync log appends lines one by one (`aria-live="polite"`). The current line has a hollow blue-ringed bullet; finished lines get an ink check. Order:
  1. Connected to canvas.wisc.edu
  2. Found your courses · 5 courses
  3. Read assignments and announcements · 58 · 41
  4. Reading STAT 301 syllabus… · 3 of 5 → "Read all 5 syllabi · 5 of 5"
  5. Found dates in syllabi · 9 dates
  6. Built your first plan · 31.5 h this week
  7. One date needs your answer · 1 question
- The progress bar width is the share of lines done (400ms ease). The headline changes from "Reading your classes…" to "All set. Your plan is ready."
- "Go to Home" stays disabled until the sync finishes, then becomes `p-ink`.
- **Canvas files** (DESIGN §3.62): under "What Runway can and can't do", the same card as in Settings: the student chooses "Only the syllabus" (default) or "Syllabus and course files" and a size limit before or while the first sync runs.
- **Before pairing** (DESIGN §3.30): step 1 is current ("Step 1 of 3"). "Get a pairing code" asks `POST /api/extension/pair-code`; the code shows with its expiry and step 2 becomes current. The page polls `GET /api/extension/devices` every 2 s; when a device appears, Pair is done ("Paired with canvas.wisc.edu", from the first log line, or the device name until that line arrives) and the first-sync card replaces the pairing card. "Get a new code" replaces the code (the old one stops working). After 10 minutes the code is shown struck through with "This code expired." and "Get a new code" becomes `p-ink`.
- **Polling:** `GET /api/sync/{syncId}` every second until `done`. The bar width and `aria-valuenow` come from `progress`.
- **Failed sync** (`failed: true`): the headline is the server's ("Something went wrong while reading your classes. It will retry."), the subline "Your classes stay as they were. Runway tries again on the next sync.", step 3 reads "Will retry", and "Go to Home" is enabled. Neutral colours: nothing for the student to do.
- **Errors:** "Couldn't get a code. Nothing changed. Try again." / "Couldn't check progress. Runway is still reading your classes. Try again." / "Couldn't check for the extension. Try again.", each with `.sm p-ghost` "Try again".
- **Loading:** the first-sync card keeps its shape with three skeleton bars under the bar.

## 02 Home
- **Needs-you area** shows only if something needs the student. Nothing pending = nothing rendered (no empty card).
- **Question card:** "Yes, it moved" / "No, still Dec 3" resolve it in place: replace the buttons with a one-line result ("You said yes. Quiz 8 is now Thu Dec 10 and your ECON prep moved with it.") and a "Change answer" text button. The bell count drops by 1.
- **Start {time} study block:** starts the next block (opens a focus view; out of scope for these mock-ups). Built (QA1): until a focus view exists it opens that block's drawer on Plan (`/plan?block={id}`: what to study, Mark done, Skip). It names today's first block that isn't done, from the plan; with none left today the button is not shown. Plan drops `?block` from the URL once it reads it, so closing it or reloading doesn't reopen it.
- **Class cards:** the whole card links to the class page. Hover = row-hover tint.
- **Coming up rows** link to the item. **This week bars**: hover shows a tooltip with that day's blocks; click opens Plan for that day.
- **What Runway changed:** "Undo plan, keep new date" → card switches to the undone state (see 05). "Revert the date too…" opens a confirm modal: title "Keep the old date?", the quote, both dates, buttons `p-ink` "Yes, keep Dec 9" and `p-ghost` "Keep Dec 11". The modal is a glass card, 480px, over `rgba(10,19,23,0.25)`.

Optional modules from the product spec (place them below the hero if the team wants them):
- **Busyness chart** (DESIGN §4.1): hover or click a week bar to select it; the detail well shows the week, band badge, one AI line and the list of exams, assignments and events. Default selection = the next Crunch week.
- **Today list:** checkbox rows with a "Why:" line. "I'm swamped today" opens an inline proposal well ("Move ECON Quiz 8 prep (7–8:30 pm) to Wed 10:30 am…", `p-ink` "Move it" / `p-ghost` "Keep today as is"). After moving, show the quiet note "Moved ECON Quiz 8 prep to Wed 10:30 am. Quiz 8 still gets 2.5 h before Thursday." and hide the button.

## 03 Class page
- Every Why row's source link opens that source (announcement, gradebook item, feedback) in a side drawer with the quoted text highlighted.
- **Confidence slider:** 0–100, shown as 0.00–1.00. Live text: "Runway thinks 0.75. You said {you}. Planning uses {(0.75+you)/2}." When the student raises it (above the value they set before, or above Runway's if they had set none), confirm with a modal: Runway's value and its top reasons, the blended value, `p-ink` "Use {blend}" / `p-ghost` "Cancel".
- "In your plan: Mon Dec 7, 10 am · 1.5 h focus block" links to that block in Plan.
- Built (F4): the slider saves when the student lets go (pointer up, or key up after an arrow, Home, End, Page key), not on every step. Lowering it saves at once ("Saved. Planning uses 0.79."). Raising it above the last saved value (or above Runway's, if nothing was saved) asks first, because a higher value starts prep later (docs/confidence-spec.md R18); "Cancel" puts the slider back to the last saved value. A failed save: "Couldn't save. Your plan didn't change. Try again." The hero label follows the blend (contract 3.3).
- The plan link goes to `/plan` for now: Plan shows one week and the Dec 7 block is in the next one.
- Classes with no AI write-up yet (every class but STAT in the demo) show only rows that follow from the data (grade against goal, submission history), no "You need … on the final" sentence and no standing note.
- **Goal card (G1, DESIGN §3.58):** pick a letter (A, AB, B, BC, C), then "Save goal" (`PUT /api/classes/{key}/goal`; the server derives the percent). Arrow keys are not needed: the letters are ordinary buttons, Tab then Enter or Space. Save is disabled until the pick differs from the saved goal, and a second press while saving is ignored. Saving re-rates the class and re-plans, then the hero, grade bar, class card and Home show the goal and the new confidence. A failed save: "Couldn't save your goal. Nothing changed. Try again." There is no way to clear a goal.
- **Revision set** (RV1, DESIGN §3.60): "Make a revision set" asks the server for practice questions for the class's next exam or quiz from its Canvas files (`POST /api/classes/{key}/revision`). Picking a choice shows "Right" or "Not quite", the answer, and the excerpt and file it came from; "Try again" clears a wrong pick. "Make a new set" replaces the set. No files: "Runway hasn't read any course files for this class yet, so there's nothing to make questions from.", then "To use your slides and notes, let Runway read course files." with "Change in Settings" (to `/settings/connections`, DESIGN §3.62). AI down: the server's "try again shortly" line. Nothing is saved.
- Unknown class: "We couldn't find that class" with "See your classes". Loading: card-shaped skeletons. Errors: "Couldn't load this class. Try again." and, in the drawer, "Couldn't load the source. Try again." 

### From your syllabus (class page, A5)
- Shows what Runway read: the class's own letter boundaries (the student's letter marked "you are here"), grading weights, dates, policies. A syllabus date that differs from Canvas is stated, and Runway keeps Canvas's date.
- No syllabus read, a held one, or one with nothing usable: a line says which, and the paste box is open. A read one shows "Paste a different syllabus", which opens it.
- "Read my syllabus" is disabled until there is text, locks while it sends, then says "Saved. Runway is reading it; this page updates in a moment." The page asks again after 3, 8 and 20 seconds. A failed save says nothing changed and keeps the text.

## 04 Plan: day by day
- Segmented control: Week (this screen) / Term (the busyness chart over the whole term). Second control: Day by day / At a glance (04b).
- Study block: hover or keyboard focus shows the Why tooltip. Click opens a block drawer with what to study, linked material, "Mark done", "Skip and re-plan", and "Pick a time" (choose a free time this week to move it to, DESIGN §3.61).
- Calendar events are read-only.
- "Not everything fits" banner shows only when something was cut or moved. "See free time" opens the list of free slots.
- Past changes (plan history) drawer: closed by default, toggled by "Past changes" (`aria-expanded`). "Restore vN" asks for confirmation, then that version becomes current (well background + "Current plan").
- Missed blocks are never shown as overdue: they move or drop, and the plan header shows a quiet line ("Moved Tuesday's Stats block to Thursday.").
- Built (F1/F2): the Day by day / At a glance control (DESIGN §3.36) sits first in the header controls; it is not on the 04 mock-up. `/plan?item={assessment}` (from a 04b prep bar) fades other blocks and shows the focused item line (DESIGN §3.37). Term view hides the "Not everything fits" banner; its default selected week is the next Crunch week, hover or click a bar to change it.
- "Mark done" toggles to "Mark not done" ("Marking…" / "Saving…"); the block turns 60% opacity with a struck title and "Done · 10–12". "Skip and re-plan" ("Re-planning…") closes the drawer, removes the block, saves a new version and sets the quiet line "Skipped Monday's ENGL block. Its 2 h aren't planned anywhere yet." (demo: nothing places the time elsewhere until the planner runs). A restore replaces that line with "Now on v15. This demo keeps only the current blocks, so the grid doesn't change." Guards (QA1): a block on a later day can't be marked done ("You can mark it done on Tue Dec 1."); a done block can't be skipped (mark it not done first). New versions are stamped with the demo clock.
- "See free time" lists free slots read-only ("Free time this week", DESIGN §3.28). Restore confirm wording is in DESIGN §3.27; if the plan changed meanwhile (409) the modal says "Your plan changed since you opened this. Close it and try again."
- `/plan?day=Fri` scrolls that day into view and moves focus to its header. Empty plan (first sync): "Runway is reading your classes. Your plan will appear here." Loading: grid-shaped skeleton. Errors: "Couldn't mark the block / re-plan / restore the plan. Your plan didn't change. Try again." 

## Sign in and create account (not in the mock-ups; DESIGN §3.31)
- Every signed-in page checks `GET /api/auth/me`. Signed out → `/login`, and after signing in the student lands back on the page they asked for (`/plan?day=Fri` stays). A signed-in visit to `/login` or `/register` goes to Home.
- Fields are checked on submit, not while typing: empty email "Enter your email.", malformed "Enter an email like name@wisc.edu.", empty password "Enter your password.", short new password "Use at least 8 characters.", empty name "Enter your name." Focus moves to the first field with a problem.
- Server answers: wrong email or password → "That email and password don't match." (password cleared and focused); too many tries (429) → "Too many tries. Wait a few minutes, then try again."; taken email (400 with `fields: ["email"]`) → the server's line under the email field; API unreachable → "Couldn't reach Runway, so we couldn't sign in. Check your connection and try again."
- "Create account" registers, then signs in (register does not sign in, contract 3.1), then opens Home. Connect (01) will be the next stop once it is built.
- "Sign out" (Settings › Account card) → `/login` with "You're signed out." Every page then sends you to sign in. A failed sign-out keeps you signed in with "Couldn't sign out. Try again."
- Submit buttons lock and relabel while working; a second press does nothing. Enter submits.

## 04b Week at a glance
- Week picker: Nov 30 / Dec 7 / Dec 14. Default = the heaviest upcoming week.
- Confidence chips cycle Needs attention → On track → Strong. Prep bars and overlap bars animate (300ms). "Reset" restores the real values. In production this is a "what if" preview; it never changes the real plan unless the student confirms.
- Clicking a prep bar opens Day by day filtered to that assessment.
- Built (F2): the screen opens on **next week** (Dec 7), as the mock-up shows, not on "the heaviest upcoming week" (that would be Dec 14, Crunch): the week a student is planning for is the one they need first, and Dec 14 is one click away. The server can choose another default. Since Dec 7 the week arrows (DESIGN §3.59) step to any week, back or forward, on this screen and on Day by day; "This week" jumps back. The chosen week is kept in the address (`/plan/glance?week=2026-12-14`), so reload and back keep it. When it opened on a week other than this one and nothing was picked, a `meta` line under the headline says "Opens on your next busy week. Select This week to go back to now." (QA1).
- Chips: each click moves one level (Needs attention → On track → Strong → Needs attention); the view becomes a preview (`POST /api/plan/glance/preview`) and a status line says "Preview only: … Your real plan doesn't change." Lanes whose prep start moved say "was {old date}"; Reset removes it. Cycling back to the real level removes that override; "Reset" removes all. There is no confirm step yet: the preview never writes, and changing your real confidence happens on the class page (03). Overrides carry across weeks until Reset or leaving the page.
- A prep bar is a link to `/plan?item={assessment name}` (DESIGN §3.37). Tab moves through the chips, then the prep bars in lane order; Enter follows a bar.
- Loading: a lane-shaped skeleton (`role="status"` "Loading the week at a glance"). Error: "Couldn't load the week at a glance. Try again." with a Try again pill. Preview error: "Couldn't show that preview. Your plan didn't change. Try again." and the real view stays. Empty week: "Nothing to prepare this week. Prep windows show up here as deadlines come near."
- Footnote changed from the mock-up's "Select any bar in Day by day to see its study blocks" to "Select any bar to see its study blocks in Day by day", because selecting a bar here is what opens Day by day.

## 05 Notifications
- Tabs: Needs you (count badge, `warn`) / Updates (count in muted text). Default = Needs you if it has items, else Updates.
- Change card, undone state: the "What I changed" sentence turns stone + line-through, a note appears ("Plan undone. Midterm 2 stays on Fri Dec 11, but your prep may not cover the last days before it."), and "Undo plan" becomes "Redo plan".
- Change card, reverted state (after confirming "Undo date too…"): both the date and the plan revert, and the only action is "Redo (use Dec 11 again)".
- Unsure card: Yes / No resolve in place, with "Change answer" available.
- Resolved items move from Needs you to Updates after the student leaves the page. **Resolved** = an answered question, or a change card the student has acted on (Undo, Redo or Undo date too); the bell and the Needs-you count drop as soon as it is resolved, while the card stays in place until the student leaves. "Change answer" reopens a question and it counts again.
- "See full announcement" (change and question cards) and "Read it" (held row) open the source in the side drawer (DESIGN §3.22). Esc or the close button closes it and focus returns to the button that opened it. Quote text is always rendered as plain text.
- Updates rows: "Undo"/"Redo" act in place with the usual lock and "-ing" label; "Open plan" goes to `/plan`. A change row also offers "Bring it back…" (a cancellation, e.g. from Study Buddy) or "Undo date too…", which asks first in a modal and then reverts the item and the plan (`POST /api/decisions/{id}/revert-date`, DESIGN §3.23). Undo alone only puts the plan back. A failed action shows the inline error line under the row text.
- Undo and Undo date too are shared with Home: acting on one screen shows on the other.

## 06 Study Buddy
- **Built narrow (Dec 9), widened Dec 10.** Besides the corrections below, the student can say an item is done ("{item} is done? Then I'll mark it done and take it out of your plan. Nothing changes until you press Apply."), remove study blocks ("Take out 1 LIS study block (Sat Dec 12, 9:00 am to 11:00 am)? Then they stay out of your plan. …") or add study time ("Add 2 h of study for {item} on Thu Dec 10, 9:00 am to 11:00 am? …", the planner picks the time; a missing day or length is asked for). Blocks are changed through the plan's own rules and an Undo posts the inverse. **Corrections first (Dec 9):** Cut on Dec 5 (QA1); un-cut on Dec 9 for one job: the student says an item Runway read from Canvas was cancelled, is only a placeholder, or moved. The rest of this section (answers with sources, plan-change proposals, the tool trace) is still not built.
- The student types a message; a "Reading your message…" bubble shows while the model reads it. The reply is a buddy bubble written by code: one proposal ("MATH 340 Midterm 2 is cancelled? Then I'll take it out of your plan. Nothing changes until you press Apply.") with a well showing the item and the change ("Cancelled (was due Thu Dec 10, 7:15 pm)" or "Wed Dec 16, 11:59 pm → Fri Dec 18, 2:00 pm"), then `p-ink` Apply and `p-ghost` Cancel. Two or three possible items: "More than one item could match. Which one do you mean?", each row with a `.sm p-ghost` "This one" (pressed state "Chosen"); Apply stays disabled until one is chosen.
- Apply → a check + "Done. {card title}. {effects}. It's in Notifications › Updates too." and a `.sm p-ghost` Undo (Revert date on the change card). Undo → "Undone. The item and your plan are back as they were." (for study blocks: "Undone. Your study blocks are back as they were."; the done line is "Done. {note}", for example "Removed Saturday's LIS block.") Cancel → "Okay, nothing changed." A failed Apply: "Couldn't apply that. Nothing changed. Try again." A failed send: "Study Buddy needs a moment. Try again shortly." and the message goes back into the composer.
- Not something it does (a question, small talk): "I can fix items Runway read from Canvas (cancelled, only a placeholder, or moved), mark an item done, and add or remove study blocks. For example “LIS Exam 2 was cancelled”, “I finished the STAT project” or “remove Saturday’s LIS blocks”." No item matched: "I couldn't tell which item you mean…". A move with no date asks for it.
- Starter chips "Cancelled", "Only a placeholder", "Moved" put "Cancelled: " (and so on) into the composer and focus it, rather than sending, because the student still has to name the item.
- Suggestion chips send their text as a message.
- Answers stream in. Source chips render after the text. The tool trace is a collapsed `<details>` ("3 tool calls · every number checked").
- Plan-change proposals render as a before/after well with `p-ink` "Apply" / `p-ghost` "Cancel". Apply → "Done. This week is now 24 h. Saved as plan v16." + Undo. Cancel → "Okay, your week stays as it is."
- **Safety reply:** if a message signals crisis, reply with a plain glass card (no plan actions, no chips): one short caring sentence, "If you're in crisis, call or text 988 (Suicide & Crisis Lifeline)", plus the campus counseling line, styled as body text with links.
- No mood, stress or wellness tracking.

## 07 Settings · Sharing
- Relationship radio pills (Parent / Advisor / Tutor). Scope switches: Status (on by default), Schedule, Grades (off by default; warning always visible).
- **Create code** (Dec 10, replaces Send invite / Copy invite link: no email is ever sent). The email field is optional ("Their email (optional)", hint "If you add it, only that email can use the code."); a bad shape says "Enter an email address like name@example.com." and focus goes to the field. The error stays while the student types and is checked again on the next Create (QA1: clearing it per keystroke moved the button under the pointer). Success shows a well under the button: "Code for your parent" (+ " (email only)"), the code in 26px/700 `.num` (`K7QM4-XPA9R`), "They open {host}/join and enter it. It works once, until Mon Dec 7. Runway shows it only now, so copy it before you leave." and `.sm p-ghost` Copy code / Copy link (toasts "Code copied" / "Link copied"; a blocked clipboard says "Couldn't copy. Select the code and copy it yourself."). Focus moves to Copy code. The email field clears. The new code shows as a pending row (DESIGN §3.55): "Anyone with the code · Parent" or the email, "Code made Today 9:24 am · works until Mon Dec 7 · will see status after they join"; past the date: "Code expired Mon Dec 7 · create a new one above". The Sharing heading has the line "Settings opens here: who can see your summary, and what Runway stores about you."
- Revoke → confirm ("Stop sharing with Mom? She won't see your summary anymore.") → the row is removed and the log gets "You stopped sharing with Mom".
- "Delete everything…" → modal requiring the student to type DELETE, with `p-ghost` destructive styling on the confirm button.
- Built (F7). Four pages under the settings sub-nav (DESIGN §3.39): `/settings/connections`, `/settings/autonomy`, `/settings/sharing` (default for `/settings`), `/settings/privacy`. Each is a link with its own URL; Back works.
- Invite: a server failure keeps what was typed, shows no code, and says "Couldn't create the code. Try again."
- Revoke: Cancel or Escape changes nothing and puts focus back on Revoke. A failure keeps the row: "Couldn't stop sharing. Nothing changed. Try again." With nobody shared: "Nobody can see your summary yet. Invite someone above when you want to." and "No one has viewed your summary."
- Delete: the confirm stays disabled until the field is exactly `DELETE`; closing clears the field. Success deletes everything, ends the session and lands on `/login` with "Everything Runway stored about you is deleted, and you're signed out." Failure: "Couldn't delete your data. Nothing was deleted. Try again." "Download my data" saves `runway-my-data.json` and a `role="status"` line says "Saved runway-my-data.json to your downloads."
- Autonomy (`/settings/autonomy`): saves on change, no Save button. "Saving…" then "Saved." ("Saved until you reload." on the demo, DESIGN §3.54); on failure the old choice comes back with "Couldn't save. Your setting didn't change. Try again."
- Canvas files (`/settings/connections`, also on the Connect page; DESIGN §3.62): "Only the syllabus" or "Syllabus and course files", saved on change like Autonomy ("Saving…", "Saved.", or "Couldn't save. Your setting didn't change. Try again." with the old choice kept). Choosing course files shows "Largest file it may download" (2, 5 or 10 MB, default 10). The extension asks Runway for this before each download, so a change applies from the next sync; going back to the syllabus deletes the text kept from course files.
- Connections (`/settings/connections`): Remove a paired browser → confirm → it stops syncing; with none paired, "No browser is paired, so Runway can't read Canvas right now." and "Pair a browser" opens `/connect`. The Account card with Sign out sits below.
- Loading shows skeleton cards; a failed load says "Couldn't load {what}. Try again." (for example "Couldn't load sharing. Try again.") with Try again.

## 08 Supporter
- The roster card opens that student's summary.
- Summary: "Send note" posts the note to the student's Notifications › Updates ("Mom left you a note"). Supporters cannot see grades unless the student enabled them, cannot see Study Buddy, and cannot change anything.
- Every view is logged for the student.
- Built (F8). Roster cards are whole-card links (DESIGN §3.47); Tab reaches each name and Enter opens the summary. "All students" goes back. A supporter who opens a student page goes to `/supporter`; a student who opens a supporter page goes Home.
- Send note: empty → "Write a note for Maya first." under the field (border `warn`); up to 500 characters (a count shows in the last 100). Success → the field clears and the toast says "Note sent. Maya will see it in Updates." Failure keeps the text: "Couldn't send your note. Try again."
- Loading: skeleton cards. Roster failure: "Couldn't load the students who share with you. Try again." with Try again. Nobody shares yet: "No students share with you yet. When a student gives you a code, enter it and they show up here." with a `p-ink` "Enter a code" link to `/join`. With students, the subtitle ends in a `p-link` "Add a student with a code". After joining, a well says "You can now see {student}'s summary." A student who stopped sharing: "This summary isn't available" and "The student may have stopped sharing with you." AI brief down: "Runway's written summary isn't available right now. The classes and busy weeks below are up to date."
- Demo: sign in with `advisor@example.com` (any password) to see the supporter view; every other email is the student.

## 08c Enter a code (`/join`, `/join/:code`; added Dec 10)
- Open to everyone; the page decides by who is signed in. Same sign-in card as /login (DESIGN §3.31), title "Enter a code from a student". `/join/:code` fills the code in (the Copy link from Settings).
- Signed out: Code, Your name, Your email, Password ("At least 8 characters. This creates your Runway account."), `p-ink` "Create account and join" (busy "Checking the code…"). Under the card: "Already have a Runway account?" + `p-link` "Sign in first" (back to this page with the code after signing in).
- Signed in as a supporter: the subline "Signed in as {name}. …", only the Code field and "Add student"; under the card "Back to your students".
- Signed in as a student or admin: title "This page is for supporters", a line naming the account, and `p-ink` "Sign out to use a code" (the form then shows with the code kept).
- The code is read without case, spaces or the dash. Errors, under the field with focus on it: empty "Enter the code the student gave you."; the wrong shape "Enter the 10-character code, like K7QM4-XPA9R."; the server does not know it (mistyped, used, older than 7 days, cancelled, or made for another email; one message so nothing leaks) "That code doesn't work. It may be mistyped, already used, more than 7 days old, or made for another email. Ask the student for a new one."; an email with an account: the server's line under Your email. Already sharing: a status line "You can already see this student's summary." + "Open your students". Too many tries: "Too many tries. Wait a few minutes, then try again."
- Success → `/supporter` with "You can now see {student}'s summary." The Sign in page has "Parent, advisor or tutor?" + `p-link` "Enter a student's code".

## 09 Admin
- Run rows are buttons (`aria-expanded`). Expanded = numbered mono trace in a well; REFUSED steps in `warn-text` 700.
- Held items: Release (closes the item as reviewed and logs who released it; the server stores no extraction for a held item, so nothing is applied) / Discard.
- Tabs Runs / Held / Usage / Evals route to full tables for each section.
- Built (F9). The newest run starts open; any number of rows can be open. Each row's button name reads the whole row ("Run r-8841, student 7f2a, …"). A trace that fails to load says "Couldn't load this trace. Close and open the row to try again."
- Release applies at once, removes the row, lowers the held count, and the toast says "Released. {item} is reviewed and closed, and the release is logged." Discard opens a confirm ("Discard {item}?", "Runway won't apply it, and the student's plan stays as it is. This can't be undone.") with destructive "Discard" and ink "Keep it held"; the toast says "Discarded. {item} won't be applied." Failures keep the item: "Couldn't do that. Nothing changed. Try again." / "Couldn't discard it. Nothing changed. Try again." The Runs page shows three held items and "See all {n} held items".
- Nothing held: "Nothing is held for review." Loading: skeleton cards; a failed load: "Couldn't load {what}. Try again." with Try again, per card.
- Demo: sign in with `admin@example.com` (any password) to open the console.

## Empty, loading and error states (not drawn; build with existing components)

| State | Where | Design |
|---|---|---|
| Loading (first load) | Any card | Keep the card shape. Grey skeleton bars `rgba(10,19,23,0.06)`, radius 8, 1.4s opacity pulse (disabled under reduced motion). No spinners. |
| Loading (later) | Any | Show cached data immediately. Sync status reads "Syncing…" with the check replaced by a 2px ring. |
| Nothing needs you | Home | Omit the Needs-you area entirely. |
| No classes yet | Home | One glass card: "Runway is reading your classes." with the Connect-style progress list and `p-ink` "See what's ready". Never a blank page. |
| Canvas session expired | Nav + Home | Nav shows "Log into Canvas". Home shows one Needs-you row: warn dot, "Log into Canvas, then Runway will sync.", `.sm p-ink` "Open Canvas". Data stays visible and is marked "Last updated 3 hours ago" (meta). |
| Extension missing | Nav + Home | Same pattern: "Install the Runway extension to connect Canvas." with "Install". |
| Action failed | Inline | Under the actions: "Couldn't undo the plan. Your plan didn't change. Try again." (14px `warn-text`) + `.sm p-ghost` "Try again". Never show raw error text. A "Details" `<details>` may show the request id for support. |
| AI unavailable | Change cards | "Basic update" neutral badge. Numbers update; the explanation reads "Explanation will appear when Runway's AI is back." |
| Empty notifications | Notifications | Centered meta text in a glass card: "You're all caught up." |
| Empty Study Buddy | Study Buddy | Intro line + the three chips + composer; no messages. |
