# P4 – Valódi helyi LLM futtatása

**Dátum:** 2026-12-15 · **Endpoint:** `http://localhost:8080/v1` · **Modell:** `qwen4-35b-a3b-balanced`
**Klón:** `agentic-dev-poc-p4` (commit `c7930b8`) · **Eredmény:** `DONE`, 1 próbálkozás, rework nélkül, a runner kilépési kódja 0, futásidő 436,8 s.

## 1. Előkészítés

- **Endpoint:** `/v1/models` 200 válasz, 0,07 s, a modell azonosítója egyezik.
- **Kulcs:** a DC shell nem látja a `STRATA_API_KEY`-t. A chat-completion kulcs nélkül működött, ezért nem volt szükség rá.
- **Tool-calling próba:** egy `finish` tool-os kérés 20,2 s alatt tért vissza. Az `finish_reason` `tool_calls`, a válaszban 41 completion token volt, ebből 15 gondolkodási (reasoning) token.
- **Kódváltozás a P4-hez** (commit `c7930b8`): `--llm-timeout` (500 s), `--max-tokens` (4096), `--api-key-env`. A konténerben és a repóban is 76/76 teszt zöld, a fájlok SHA-256 lenyomata egyezik.

## 2. Futás időrendje

| Esemény | Időpont (UTC) | Megjegyzés |
|---|---|---|
| `RUN_STARTED`, `TASK_STARTED` | 10:07:54 | az LLM-próbálkozás indul |
| `TASK_COMPLETED`, `WAITING_FOR_REVIEW` | 10:14:56 | 7 perc 2 mp a modellnek |
| `REVIEW_RECEIVED` (APPROVED) | 10:15:10 | 14 s reviewer-munka |
| `RUN_COMPLETED` (DONE) | 10:15:10 | |

## 3. Reviewer-értékelés

- **Bizonyíték:** scope-sértés nincs, a diff-check tiszta, az acceptance-tesztek 8/8 zöldek, a teljes suite 17 teszt, mind zöld (8 acceptance + 9 modell-teszt).
- **Kód:** karakteres bejárás `str.isspace()`-szel. Levágja az elejét és a végét, a nulla szélességű szóközt (U+200B) változatlanul hagyja. Helyes.
- **Tesztek:** 9 saját teszt, köztük paraméterezett esetek, vertikális tabulátor és idempotencia. Minőségük elfogadható.
- **Modell-összefoglaló:** a „17 teszt zöld” állítás pontos.

## 4. Megfigyelések

- **O-P4-1 – Nincs rework-kör.** A modell első próbálkozása rögtön megfelelt. A hibás-javítás körét ezzel a modellel még nem mértük.
- **O-P4-2 – Az agent olvashatta az acceptance-teszteket.** A `read_file` csak a `.git/` és `.agent/` mappát tiltja. Így az eredmény nem biztos, hogy a `task.md` specifikációból jött, és nem a tesztekhez igazodott. Ez nyitott tervezési kérdés (D-027).
- **O-P4-3 – A lépésszám nem perzisztálódik.** A backend visszaadja a `steps` értékét, de a `runner` csak az `summary`-t írja a `local_report.json`-ba. A riport kulcsai: `attempt, backend, changed_files, run_id, schema_version, scope_violations, summary, task_id, test_command, test_exit_code, test_output_tail, timestamp`. A lépésszám hiánya kódból is látszik (D-029).
- **O-P4-4 – Nincs lépésenkénti megfigyelhetőség.** A 7 perces futásból csak az összidő ismert.
- **O-P4-5 – DC-hívások felső határa.** A 10 perces `timeout_ms` helyett a tool-hívás ~4 perc után időtúllépéssel tért vissza. Hosszú LLM-lépésnél ≤230 s-os részekben kell várni (D-028).
- **O-P4-6 – Lassú endpoint.** Egy próbálkozás 7 perc volt, mert a szerver dolgozott. Ez a várt viselkedés volt.

## 5. Nem mért, nyitott

- **Hibás kezdeti kód → rework valódi modellel.** A mock-kör mechanikájának valódi párja még nincs igazolva.
- **Lépésszám, tokenszám, lépésenkénti idő.** Ezek a O-P4-3 és O-P4-4 miatt nem ismertek.
- **Acceptance-tesztek elrejtése az agenttől.** Lásd D-027.
- **Nehezebb vagy több feladat.** Egy kis, jól specifikált feladatot mértünk.

## 6. Takarítás

- `~/Dokumentumok/Munka/hobby/agentic-dev-poc-p4`: törölhető: `rm -rf ~/Dokumentumok/Munka/hobby/agentic-dev-poc-p4`
