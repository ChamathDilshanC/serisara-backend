# Terms of use and privacy policy

**These are drafts. They were not written or checked by a lawyer.** They describe what the code does on 2026-12-21, and what the Explore tab and the weather will do, which are being built now.

| Page | Source | Address |
| --- | --- | --- |
| Terms of Use | [terms.md](terms.md), [Sinhala](terms.si.md), [Tamil](terms.ta.md) | `/legal/terms` |
| Privacy Policy | [privacy.md](privacy.md), [Sinhala](privacy.si.md), [Tamil](privacy.ta.md) | `/legal/privacy` |

`?lang=en`, `si` or `ta` chooses the language, otherwise the browser does. GitHub hides the placeholders in its preview, so read the pages in a browser.

## Before publishing

1. Fill in [details.json](details.json). The values appear in all six texts:

   | Placeholder | Meaning |
   | --- | --- |
   | `<LEGAL_NAME>` | Your full legal name or your company. It must match the developer name in the stores |
   | `<CONTACT_EMAIL>` | A public address that you read |
   | `<COUNTRY_OF_RESIDENCE>` | Where you live or the company has its seat. Its law applies to the terms |
   | `<EFFECTIVE_DATE>` | First day these texts are valid |

2. Decide or confirm what the code cannot tell:
   - the age limit. The draft says that data of children under 13 is not stored knowingly. It must match the target age that you enter in the Play Console
   - that Supabase, Upstash and Vercel run in Singapore, as [planned](../docs/DEPLOYMENT.md)
   - the plans. The draft uses the official limits of Vercel Pro (logs for 1 day) and Supabase Pro (logs and backups for 7 days), read on 2026-12-17
   - the service that sends the sign-in emails. Name it in the table of section 5
   - who signs a data processing agreement with each service
3. Have both texts checked, ideally by a lawyer, and the translations by native speakers. No legal text has had such a review yet; the review file marks them. The [review file](../i18n-review/README.md) helps with the second part.
4. Set the language to `true` under `is_reviewed`. The note "Draft" disappears from its pages. A test fails if a placeholder is still open then.

## When something changes

The privacy policy must be changed **before** the code does one of these: setting a key for Sentry or PostHog, sending push notifications, offering reviews or tips in the app, storing new data, using a new service, or changing the cache lifetimes of the map provider's answers. Change all three languages. A test compares their structure and links.

`details.json` is public. Do not put anything secret into it.
