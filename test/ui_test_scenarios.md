# UI test scenarios (manual, in the browser)
Open http://localhost:8080 (`docker compose up -d`). Automated part: `uv run python test/test_ui.py`.

| # | Scenario | Steps | Expected |
|---|---|---|---|
| 1 | First load | Open the page | Welcome "Ask about the book"; sidebar shows name, email, GitHub, 2 Docker links, Telegram QR; Session shows `chat_xxxxxxxxxxxx` |
| 2 | Ask (stream on) | "What are the main ways to fight disease germs?" | Live "Searching the book: ..." then the answer; confidence badge; page chips; one-line note |
| 3 | Stream off | Untick Stream, ask again | "Thinking..." then one answer, no live steps |
| 4 | Citation open/close | Click `p.N` chip | Text opens under the chips; click again or **Close** closes; another chip replaces it |
| 5 | Follow-up | "And how does that relate to germs?" | Uses context; same session id |
| 6 | Pure feedback | "Thanks, but that was too long." | One-line ack, no chips/confidence |
| 7 | Off-topic | "Who won the 2018 football World Cup?" | "The book does not cover this question.", no chips, confidence 0% |
| 8 | Synthesis (Q3) | "Why is preventing germs from entering the body, together with a clean environment, better than either alone?" | Answer, lower confidence, possibly amber sentence (hover = "not clearly supported") |
| 9 | Regenerate | Click ↻ Regenerate | New answer, same session; no entry in learned notes |
| 10 | Edit | Click ✎ Edit | Last question back in the box; Enter sends it as a new turn |
| 11 | Thumbs | 👍 / 👎 (+comment) | "Thanks - feedback sent."; 👎 adds a note (`scripts/show_learned_notes.py`) |
| 12 | Refresh = new session | F5 | New session id, empty chat |
| 13 | New chat | Click **New chat** | Same welcome text, only the session id changes |
| 14 | Resume | Copy id, New chat, paste old id + Enter | Earlier questions/answers/chips reload |
| 15 | Copy | Click **Copy** | Session id on the clipboard |
| 16 | Errors | `docker compose stop api`, ask | "Sorry - something went wrong (...)" and the Send button re-enables; `docker compose start api` |
| 17 | Keyboard | Enter / Shift+Enter | Enter sends; Shift+Enter new line; empty input does nothing; Send disabled while busy |
| 18 | Narrow screen | Resize < 820 px | Sidebar hides; chat still works |
