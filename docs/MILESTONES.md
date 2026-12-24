# Milestone-ok

Két párhuzamos vonal van: a **PoC-harness** (a ciklus alapjai, a reviewer és a helyi agent) és az
**autonóm factory** (projekt-szintű vezérlő, `docs/ORCHESTRATOR_PLAN.md`). Az alábbi státusz a valódi,
ebben a repóban futtatott ellenőrzésekre épül.

Utolsó szinkron: 2026-12-23 (pilot projekt lezárva, munkafa-tisztítás commitolva).

Jelmagyarázat: ✅ kész és ellenőrzött · ⚠️ kész, de részben ellenőrzött · ⏳ nyitott

## A. PoC-harness

| Milestone | Tartalom | Státusz | Bizonyíték |
|---|---|---|---|
| A0 – Bootstrap | repo-struktúra, `task.md`, TASK-001 baseline | ✅ | `git log` (baseline commit) |
| A1 – Protokoll | állapotátmenetek, eseménynapló, review-séma, atomikus I/O | ✅ | `local_agent/tests/test_protocol.py` |
| A2 – Workspace és biztonság | útvonalbiztonság, scope, git- és pytest-burkolók, digest-védelem | ✅ | `test_workspace.py` |
| A3 – Backendek | `MockBackend`, `OpenAICompatibleBackend` (csak localhost), tool-loop | ✅ | `test_backend.py`; valódi modell: P4, TASK-002–005 |
| A4 – Runner | állapotgép, review-várakozás, rework-határ, folytathatóság | ✅ | `test_runner.py` |
| A5 – Független evidence | `local_agent.evidence`, mért tesztszám, scope-ellenőrzés | ✅ | `test_evidence.py` |
| A6 – Automatizált ciklus | e2e (szabályalapú reviewer) | ✅ | `test_e2e.py` |
| A7 – Valódi reviewer | Claude a factory-n keresztül (`submit_review`) | ✅ | P3, TASK-002–005, pilot |
| A8 – Élő környezet | Desktop Commander, valódi LLM, megszakítás, host-sandbox gate | ✅ | P0, P4, P5, P6 (`OPEN_ITEMS.md`) |

## B. Autonóm factory (orchestrator)

| Milestone | Tartalom | Státusz | Bizonyíték |
|---|---|---|---|
| M1 – Projekt-vezérlő | projekt-definíció (JSON), függőségi sorrend, atomi állapot, döntési szabályok (automatikus újraindítás, kritikus STOP), taskonkénti runner-attempt, checkpoint/restart, reattach élő próbálkozásra, munkafa-tisztítás, task-onkénti acceptance-fájlnevek, 128k kontextuskeret, megosztott szerver backoff | ✅ (pilot lezárva) | `local_agent/orchestrator.py`, `orchestrator_run.py`, 52+ teszt; pilot: `DONE` mind a négy task |
| M2 – Tartós review-sor | review-csomag fájlban, reviewer-folytatás, döntésvesztés nélküli timeout-kezelés | ⏳ | a review jelenleg a beszélgetésben, kézzel adott `submit_review`; a findingek újraindításkor elvesznek |
| M3 – Felügyelő | hurok-detektálás (`LLM_CALL` esemény), stall-detektálás, automatikus helyreállítás a büdzsén belül | ⏳ | a 2026-12-23-i hurok (időtúllépéses rework) kézzel lett kezelve |
| M4 – Tervező | terv → task-specifikáció és acceptance-generálás, spec-review kapu | ⏳ | — |
| M5 – Projekt-szintű teszt és mérés | integrációs gate minden task után, automatikus riport, mérési mód (`hidden_acceptance`) | ⏳ | az integrációs gate a teljes suite miatt részben működik (a munkafa tisztasága kell hozzá) |

**Pilot (M1 ellenőrzése):** `projects/pilot/project.json`, TASK-002 → 003 → 004 → 005, mind a négy `DONE`,
`PROJECT_DONE` döntés rögzítve. Részletek: `EXPERIMENT_RESULTS.md`, "Pilot" szakasz.

## Fázisok (a PoC-terv szerint)

- **0 – DC-képesség:** kész (P0).
- **1 – protokoll és teszt-projekt:** kész.
- **2 – mock runner:** kész.
- **3 – Claude-integráció aktív turnön belül:** kész (P3), a poll-költség pontos mérése nyitott.
- **4 – valódi lokális LLM:** kész (P4, TASK-002–005).
- **5 – megszakítás és folytatás:** kész (P5, D-040, D-041).
- **6 – stabilizálás:** részben kész (host-sandbox gate, D-039; P6 lezárva a jelenlegi DC-konfigurációval).

## Elfogadási kritériumok (terv 14. pont)

| Kritérium | Állapot |
|---|---|
| Desktop Commander eszközei elérhetők és tartós folyamat indítható | ✅ |
| Lokális agent kódot módosít és eseményt publikál | ✅ valódi LLM-mel |
| Claude diff-alapú review-t ír | ✅ |
| Legalább egy `CHANGES_REQUESTED → rework → APPROVED` kör | ✅ |
| `DONE` csak jóváhagyás után áll be | ✅ |
| Nincs külön Controller folyamat a task-szintű futáshoz | ⚠️ a projekt-vezérlő (orchestrator) külön folyamat, a task-futás a runner |
| Megszakítás után folytatható | ✅ (valódi megszakítás is) |
| Több taskos projekt emberi beavatkozás nélkül | ⚠️ a pilot egyetlen parancsra lefutott, de volt kézi beavatkozás (lásd `EXPERIMENT_RESULTS.md`) |
