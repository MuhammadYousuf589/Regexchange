# How to run regex-change

regex-change compares an old and a new regular expression and tells you which strings the change
adds or removes, with exact example strings. It runs only on your own computer
(http://127.0.0.1, nothing is sent anywhere). Checked on Windows 11 with Python 3.15.2 and Chrome.

## The quick way (every day)
1. Open the project folder.
2. Double-click **`run.bat`**.
3. A black window opens and shows:

       ============================================================
         regex-change is running at  http://127.0.0.1:8765/
         Open that address in Chrome if it did not open by itself.
         To stop the server: press Ctrl+C in this window.
       ============================================================

   Your default browser opens that address. If it does not, type `http://127.0.0.1:8765/`
   into Chrome yourself. (Use `127.0.0.1`, not `localhost`.)
4. Keep the black window open while you use the app.

To stop: click the black window and press **Ctrl+C**. You will see `regex-change stopped.`.
Windows then asks `Terminate batch job (Y/N)?`. The server is already stopped at that point,
so either answer is fine: `Y` closes the window, `N` shows "Press any key to close this window".

To run it again later, just double-click `run.bat` again. If it is already running,
`run.bat` says `regex-change is already running at http://127.0.0.1:8765/` and only opens the
browser, so you never get two servers on the same port.

## First time on a new computer
`run.bat` needs Python 3.12 or newer and the project's own Python environment (the `.venv`
folder). It never installs anything by itself. If `.venv` is missing it tells you so. To create it, open
a terminal (PowerShell or Command Prompt) in the project folder and run:

    py -3 -m venv .venv
    .venv\Scripts\python.exe -m pip install -e ".[dev]"

The second command needs an internet connection. After that, double-click `run.bat`.
On this computer `.venv` already exists, so you can skip this step.

## Using the web page
1. Type the **old** pattern and the **new** pattern, then press **Compare**.
2. The result says whether the new pattern is *equivalent*, *expanded*, *narrowed* or *changed*,
   and shows an example string for each side (for `ab*` -> `ab+` the removed example is `"a"`).
3. Tabs:
   - **Differences**: the verdict and the example strings.
   - **Trace**: step through how an input moves through each pattern.
   - **Automata**: drawings of the NFA, DFA and minimized DFA, or the same thing as a table
     ("Show as table").
   - **Metrics**: sizes and counts.
4. You can download the report (JSON) and a regression-case file.
5. A pattern with a mistake shows an error that names the position and the problem, for example
   `unmatched '(': missing ')'`.
6. **INCONCLUSIVE** means a size or time limit was reached. Nothing is claimed in that case; it is
   *not* the same as "equivalent". Try smaller patterns (for example smaller `{n}` counts).

Supported syntax is a small ASCII dialect (whole-string match). It is not PCRE; see
`docs/LANGUAGE_SPEC.md`.

## Starting it by hand (without run.bat)
In a terminal in the project folder:

    .venv\Scripts\python.exe -m regex_change serve

Then open http://127.0.0.1:8765/ yourself. Stop it with Ctrl+C. To use another port:
`run.bat 8766` or `.venv\Scripts\python.exe -m regex_change serve --port 8766`.

## Command line (CLI)
Run these in a terminal in the project folder (all were checked):

    .venv\Scripts\python.exe -m regex_change compare --old "ab*" --new "ab+"
    .venv\Scripts\python.exe -m regex_change compare --old "ab*" --new "ab+" --json
    .venv\Scripts\python.exe -m regex_change trace --pattern "ab+" --input "abb"
    .venv\Scripts\python.exe -m regex_change export --old "ab*" --new "ab+" --output cases.json
    .venv\Scripts\python.exe -m regex_change check-cases cases.json

`compare` exit codes: 0 equivalent, 1 the language changed, 2 invalid pattern or usage error,
3 INCONCLUSIVE, 4 internal error. Use `.venv\Scripts\python.exe -m regex_change --help`
for all options. (The `regex-change.exe` shortcut can be blocked by Windows Application
Control on some computers; `python -m regex_change` always works.)

## Troubleshooting

| What you see | What to do |
|---|---|
| `the Python environment .venv was not found` | Do "First time on a new computer" above. |
| `Missing Python packages: ...` | Run `.venv\Scripts\python.exe -m pip install -e ".[dev]"` in the project folder. |
| `Port 8765 is already used by another program.` | Close that program, or run `run.bat 8766` and open http://127.0.0.1:8766/. |
| The browser did not open | Type http://127.0.0.1:8765/ into Chrome. |
| `localhost:8765` does not load | Use `127.0.0.1:8765` (the server listens on IPv4 only). |
| A result says INCONCLUSIVE | A limit was reached; nothing was proved. Use smaller patterns. |
| "Another comparison is running. Wait a moment, then try again." | Only one analysis runs at a time; wait, then press Compare again. |
| A server seems stuck after the window was closed | In PowerShell: `Get-NetTCPConnection -LocalPort 8765 -State Listen` shows the `OwningProcess` number; stop it with `Stop-Process -Id <number>`. |

Not tested: closing the black window with its X button instead of pressing Ctrl+C (Windows
normally ends the programs in that window, but use Ctrl+C to be sure). Only Chrome on
Windows was tested.
