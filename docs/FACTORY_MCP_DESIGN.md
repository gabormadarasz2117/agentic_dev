# Factory MCP-szerver – tervezet (v1)

**Dátum:** 2026-12-16 · **Állapot:** tervezet, jóváhagyásra vár · **Kapcsolódó:** `D-034`, `FACTORY_SPIKE_REPORT.md`

## 1. Cél és hatókör

Ingyenes Claude Desktopban a reviewer (Claude) egy helyi MCP-szerveren keresztül kapja az eseményeket, a bizonyítékot, és ezen keresztül adja ki a döntést. A v1 csak a reviewer-oldalt fedi le. Az orchestrator (feladatsor, branch-ek, runner indítása) a v2 része.

## 2. Architektúra

- **Folyamat:** stdio MCP-szerver, Python, a harness modulait használja (`local_agent.protocol`, `local_agent.workspace`, `local_agent.evidence`, `local_agent.sandbox`). A fájl: `local_agent/factory_mcp.py`.
- **Konfiguráció:** `claude_desktop_config.json` → `mcpServers.factory`, `command` = a venv Python, `args` = `[local_agent/factory_mcp.py, --repo, <projekt>]`.
- **Szálkezelés:** a fő szál olvassa a stdin-t. A tool-hívások egy `ThreadPoolExecutor`-ban futnak (4 munkás). A stdout-írás zárral védett. A notification-öket a fő szál kezeli. Így egy várakozás nem blokkolja a többi hívást (a spike ezt igazolta).
- **Időkorlátok:** `next_events` legfeljebb 200 s, `get_evidence` legfeljebb 150 s. A kliens tool-limitje kb. 240 s.
- **Forrás-igazság:** `.agent/state.json`, `.agent/events.jsonl`, `.agent/current_task.json` és a repó fájljai. A szerver nem tart saját állapotot, ezért új chatben is folytatható.

## 3. Tool-lista (v1)

| Tool | Bemenet | Kimenet | Ír? |
|---|---|---|---|
| `factory_status` | – | `run_id`, `task_id`, `status`, `iteration`, `last_event_id`, `pending_review`, `processed_review_ids` | nem |
| `next_events` | `cursor` (≥0), `wait_s` (0–200) | `events[]` (event_id > cursor), `cursor`, `timed_out`, `waited_s`, `skipped_lines` | nem |
| `get_evidence` | `task_id` | kompakt bizonyíték: változott fájlok, scope-sértések, diff-check, acceptance- és teljes suite-eredmény, diff (≤20 KB) | igen: `.agent/review_evidence.json` és a bizonyíték-előzmény |
| `read_file` | `path`, `max_chars` | `content`, `truncated` | nem (`.git` tiltva) |
| `submit_review` | `review` (objektum) | `accepted`, `reason` | igen: `.agent/claude_review.json`, atomikusan |

## 4. A `submit_review` garanciái

A szerver a döntést akkor fogadja el, ha:

1. **Séma:** `local_agent.protocol.validate_review` szerint érvényes.
2. **Állapot-egyezés:** a `state.status` `WAITING_FOR_REVIEW`, a `run_id` és `task_id` egyezik, és az `iteration` megegyezik az aktuális próbálkozással.
3. **Egyszeriség:** a `review_id` nem szerepel a `processed_review_ids`-ban.
4. **Bizonyíték-előfeltétel:** ehhez az iterációhoz volt `get_evidence` hívás. A szerver ezt az előzményből ellenőrzi, nem a reviewer szavából.
5. **APPROVED-kapu:** az `APPROVED` csak akkor fogadható el, ha a bizonyíték zöld: az acceptance-tesztek 0 hibásak, a teljes suite zöld, a scope üres, és a `git diff --check` tiszta. A `CHANGES_REQUESTED` és a `BLOCKED` mindig elfogadható.

Ha bármelyik nem teljesül, a válasz `accepted: false` és az ok. A fájl nem íródik.

## 5. Események és kurzor

- A `cursor` az utolsó feldolgozott `event_id`. A `next_events` csak az ennél nagyobb azonosítójú eseményeket adja.
- Hibás JSON-sorokat kihagy, és a számukat `skipped_lines`-ban jelzi.
- A reviewer a `WAITING_FOR_REVIEW`, `RUN_COMPLETED`, `RUN_FAILED`, `REVIEW_TIMEOUT`, `RUNTIME_TAMPER` és `REVIEW_REJECTED` eseményekre reagál.
- Új chatben: `factory_status`, majd `next_events(cursor = last_event_id)`. Így nincs visszajátszás.

## 6. Biztonság

- Csak a konfigurált repó érhető el. Az útvonalakat `resolve_inside` ellenőrzi.
- Nincs shell-eszköz. Az evidence rögzített parancs, a docker sandboxban fut (D-032).
- A szerver nem ír: `state.json`, `events.jsonl`, `current_task.json`, védett fájlok.
- Méretkorlátok: diff 20 KB, `read_file` 20 000 karakter.
- Napló: `.agent/logs/factory.log` és stderr.

## 7. Hibamódok

- **Szerver leáll:** a Claude Desktop újraindítja vagy újraindítható. A státusz a lemezen van, nincs adatvesztés.
- **Docker hiányzik:** a `get_evidence` hibát ad (fail-closed), így APPROVED nem születhet.
- **Két hívás egyszerre:** a thread pool és a stdout-zár kezeli.
- **Sérült események:** `skipped_lines` jelzi, a folyamat nem áll le.

## 8. Tesztelés

- **Egységtesztek** (`local_agent/tests/test_factory.py`): `factory_status`, `next_events` (kurzor, hibás sor, időtúllépés), `read_file` (útvonal-védelem, `.git` tiltás), `submit_review` minden garanciára (séma, állapot, egyszeriség, bizonyíték-előfeltétel, APPROVED-kapu).
- **Protokoll-teszt:** stdio-n keresztül, a spike-hoz hasonlóan, de a valódi tool-listával és többszálú hívásokkal.
- **Integrációs teszt Dockerrel:** `get_evidence` a sandboxban, a zöld és a piros eset is.
- **Kézi teszt Claude Desktopban:** egy valódi WAITING-es runner (TASK-001 klón), és a teljes ciklus a factory eszközökkel.

**Elfogadási kritérium v1-re:** egy teljes review-ciklus (várakozás → bizonyíték → döntés → DONE) a factory eszközökkel, DC-stream és kézi JSON-írás nélkül.

## 9. Milestone-ok

- **M1 – szerver-váz:** szálkezelés, `factory_status`, `next_events`, `read_file`, tesztek.
- **M2 – bizonyíték és döntés:** `get_evidence` (docker), `submit_review` garanciákkal, tesztek.
- **M3 – Claude Desktop integráció:** a `factory-spike` bejegyzés lecserélése `factory`-ra, és egy valódi ciklus.
- **M4 – orchestrator (később):** feladatsor, taskonkénti branch, runner indítása, gate. Ide tartozik a `plan_status` és `plan_update` is.

## 10. Döntések és nyitott kérdések

- **D-035 (javasolt):** `APPROVED` csak zöld bizonyíték-kapuval és az iterációhoz tartozó `get_evidence` előzménnyel fogadható el.
- **D-036 (javasolt):** a szerver a harness repóban van (`local_agent/factory_mcp.py`). A `factory-spike` bejegyzés lecserélése új konfigurációs módosítás, ehhez külön jóváhagyás kell.

**Kérdések, amelyekre válasz kell:**

1. Elfogadod a tool-listát (v1)?
2. A reviewer olvashatja a `tests/test_acceptance.py`-t? Javaslat: igen, mert a reviewer a rejtett tesztek gazdája. A findingokban viszont a specifikációra hivatkozunk.
3. A várakozás felső határa 200 s legyen?
4. Lecseréljük a `factory-spike` bejegyzést `factory`-ra, és a spike-kód megmarad referenciának?

Az 1–4-es kérdésekre adott válasz után kezdem az M1-et.


---

## Frissítés (2026-12-23) – repo-kötés és a Desktop-konfiguráció

- A factory MCP-szerver `--repo` kapcsolója a Claude Desktop konfigurációjában van (`mcpServers.factory.args`). Nem a repóban, hanem a Desktop saját könyvtárában, nem követjük git-tel.
- A kötés egy munkafához tartozik. Projektenként az átállítás egyszeri lépés, utána az orchestrator ezen a munkafán dolgozik. Az átállítás után a Desktopot újra kell indítani (D-052).
- Az MCP-hívások időnként 4 percig nem válaszolnak. Ilyenkor a reviewer a hívást újrapróbálja (az olvasási hívások biztonságosan ismételhetők), és nem ír döntést félig. A `submit_review` elfogadási választ ad, ha az állapot `WAITING_FOR_REVIEW`.
- A pilot során a factory-állapot (`factory_status`) a munkafa `.agent/state.json` fájljából olvasódik. Az orchestrator újraindítása ezt a fájlt a folytatott próbálkozás állapotával írja felül (D-053).
