# Credentials

Copy `maillogin.pwd.example` to `maillogin.pwd` and fill it in. **`maillogin.pwd`
is gitignored — never commit the filled-in file.**

One value per line, in this exact order:

| Line | Value |
|------|-------|
| 1 | Gmail address of the frame itself (use a dedicated account) |
| 2 | Address allowed to send commands to the frame (yours) |
| 3 | Gmail **app password** for the frame account (16 chars, not your login password) |
| 4 | Password protecting the ZIP archives sent by e-mail |

Line 3 must be a Google *app password*. Since May 2022 Google no longer accepts a
plain account password over IMAP/SMTP. Enable 2-Step Verification on the frame
account, then create one at <https://myaccount.google.com/apppasswords>.

Lines 3 and 4 must match the values used by the sender scripts in
`Screen_management/`.
