# Credentials

Copy `maillogin.pwd.example` to `maillogin.pwd` and fill it in. **`maillogin.pwd`
is gitignored — never commit the filled-in file.**

One value per line, in this exact order:

| Line | Value |
|------|-------|
| 1 | Gmail address of the frame (same value as line 1 of the Pi's file) |
| 2 | Gmail **app password** for that account |
| 3 | Password protecting the ZIP archives |

Lines 2 and 3 must match lines 3 and 4 of `Inkymain/ID/maillogin.pwd` on the Pi,
otherwise the frame cannot open what you send it.

Line 2 must be a Google *app password* — create one at
<https://myaccount.google.com/apppasswords> (requires 2-Step Verification).
