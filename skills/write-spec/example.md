# Example: a small change

Rough idea: "Owners want to see when each teammate last signed in."

```markdown
## Goal
Owners can't tell which teammates still use the workspace. After this, the Team page shows when each member last signed in.

## Where
Repo: app
- `src/db/schema.ts`: `last_sign_in_at` on `members`
- `src/auth.ts`: set it at sign-in
- `src/app/team/page.tsx`: new column, owners only
- Watch out: sessions last 30 days, so someone active every day can show a date up to 30 days old.

## Decisions
- **Values:** A date in the viewer's time zone. Someone who has never signed in shows "Never".
- **Outside calls:** None: one column in our own database.
- **Changes midway:** None: viewers only read it.
- **Two sources:** The column wins; session rows aren't read.
- **Who is told:** Nobody is notified. Members aren't told that owners can see this (assumed).

## Done when
- [ ] An owner opens Team and sees each member's last sign-in date
- [ ] A member who has never signed in shows "Never"
- [ ] A member opens Team and sees no such column

## Out of scope
- Sign-in history; sorting or filtering by it
```

Most decisions here are a few words, and two are `None:` with the reason. There are no open questions, so that section is left out.
