# 0003: Account deletion

**Status:** Accepted, implemented.

## Context

People can create an account in the app, so both stores require that they can delete it. Their official pages were read on **2026-12-17**:

| Source | Requires |
| --- | --- |
| Apple, [App Review Guidelines 5.1.1(v)](https://developer.apple.com/app-store/review/guidelines/) | "If your app supports account creation, you must also offer account deletion within the app." |
| Apple, [Offering account deletion in your app](https://developer.apple.com/support/offering-account-deletion-in-your-app/) | Easy to find, the whole account and not a deactivation. Content shared with others, such as reviews, goes too. A code sent by email is an accepted confirmation; making people write an email or call is not |
| Google Play, [Understanding the account deletion requirements](https://support.google.com/googleplay/android-developer/answer/13327111) | A path in the app **and** a web link that works without the app. The page names the app, loads without an error and shows the way to delete prominently |
| Google Play, [User Data policy](https://support.google.com/googleplay/android-developer/answer/10144311) | Delete the user data with the account. Freezing the account is not enough. Data kept for a legitimate reason must be disclosed |

Neither asks for more than was planned, so the plan did not change.

## Decision

1. The app calls `POST /v1/me/deletion-code` and `DELETE /v1/me`. People without the app use the page `/account/delete`. Both end in the same code of `AccountService`.
2. A 6-digit code from Supabase Auth, sent to the account's email address, confirms the deletion. A stolen phone that is signed in is therefore not enough.
3. Deletion is immediate and complete. There is no waiting period and no copy.
4. **Reviews and tips are deleted**, not kept without a name. Apple names reviews explicitly, and a text can identify its author. Ratings of places change as a result, which is accepted.
5. `api_usage` rows are deleted. Before, they stayed without the user. Cost reports for past days can shrink a little.
6. The order is: files, rows in one transaction, idempotency records in Redis, the Supabase Auth user, then the last traces. The user goes after the data, because as long as they exist, they can request a new code and repeat a deletion that failed halfway.
7. Supabase Auth writes an audit log into the same database. It holds the email address of each sign-in and, once more, of the deletion. These entries are deleted as the last step.
8. Deleting an account that is already gone answers 204, without checking the code.
9. The only record is the log event `account_deleted` with its time and request ID.

## Alternatives

- **Delete the auth user with SQL in the same transaction:** one step instead of two. But the `auth` schema belongs to Supabase and may change, while the admin API is its documented interface.
- **Rely on cascades alone:** most rows would go with the auth user. Files, `api_usage` and the audit log would not, and a later table without a cascade would go unnoticed.
- **Keep reviews without their author:** better for ratings, but contradicts Apple's page.
- **Only a link to the web page in the app:** Google Play allows it, but a native path is easier to find and works in the app's language.
- **A waiting period to undo a mistake:** needs a scheduled job and keeps data longer. The code and the confirmation already prevent accidents.

## Consequences

- An access token stays valid until it expires, at most one hour, because tokens are checked without asking Supabase. It cannot store anything: every table refers to the user. It can create rate-limit counters, which expire within a day.
- If Redis is down at the last step, counters with the user ID stay until they expire, at most one day.
- Supabase's and Vercel's own log services, the email provider and database backups are outside the reach of this code. Their retention must be stated in the privacy policy.
- Files of users must be uploaded under a folder named after the user ID, or with the user as owner. Otherwise the deletion cannot find them. Nothing uploads files yet.
- There is no `push_tokens` table yet. When one is added, deletion must cover it. A test fails if any table still mentions a deleted user, but only for tables that it fills.
- Wrong guesses and emails are limited per user, per email address and per IP address. A stranger can use up the limit of an address on the web page for an hour. The app has its own counter and is not affected.
