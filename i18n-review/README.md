# Review of the Sinhala and Tamil texts

[serisara-server.csv](serisara-server.csv) holds the texts of this repository in all three languages: category names, names of the sample places and of the curated places, the web page for deleting an account, the terms of use and the privacy policy. It has the same columns as the file of the mobile app, whose [review guide](https://github.com/ChamathDilshanC/serisara-mobile/blob/main/i18n-review/README.md) explains the work to the reviewer.

```bash
uv run python scripts/i18n_review.py export                 # writes the file again
uv run python scripts/i18n_review.py import reviewed.csv    # takes over filled "suggested" columns
```

- Export again after every change of these texts. A test fails if the file is out of date.
- The import checks placeholders such as `<LEGAL_NAME>`, link addresses, `**` and lengths. If anything is wrong, it lists every problem and changes nothing.
- Legal texts are listed line by line. If the English text changes while a review is running, the line numbers move: finish the import first.
- Category names also exist in the mobile app (`categories.*` in its file). Change both.
- The import changes `supabase/seed.sql`, which is for new databases. A hosted database needs the new category names as well. The sample places are never put into a hosted database.
- Names of curated places (`curated_place.*`) come from a migration that hosted databases have run. The import refuses suggestions for them: put the correction into a new migration.
- The sign-in email is in English only and not part of the file.

Do not commit the returned file, names or contact details of reviewers.
