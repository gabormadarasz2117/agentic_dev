# Milestone-ok

A terv (`desktop_commander_agentic_workflow_poc_plan.md`) fázisait a következő milestone-ok
fedik le. A státusz a valós, ebben a környezetben futtatott ellenőrzésekre épül.
Utolsó szinkron: 2026-12-17 (D-039 és P6 részleges lezárása után).

Jelmagyarázat: ✅ kész és ellenőrzött · ⚠️ kész, de csak részben ellenőrzött · ⏸️ a felhasználó gépén végezhető (lásd `OPEN_ITEMS.md`)

## Milestone-tábla

| Milestone | Terv-fázis | Tartalom | Státusz | Bizonyíték |
|---|---|---|---|---|
| M0 – Bootstrap | (előkészítés) | repo-struktúra, `task.md`, TODO stub, védett acceptance-tesztek, baseline commit | ✅ | `git log`: baseline commit; 8 várt bukás a baseline-on |
| M1 – Protokoll | 1 | állapotátmenetek, eseménynapló, review-séma, atomikus I/O | ✅ | `local_agent/tests/test_protocol.py` (zöld) |
| M2 – Workspace és biztonság | 1, 2 | útvonalbiztonság, scope, git- és pytest-burkolók, symlink-védelem | ✅ | `test_workspace.py` (zöld) |
| M3 – Backendek | 2, 4 | `MockBackend`, `OpenAICompatibleBackend` (localhost-only, tool-loop), `--max-steps` | ✅ | `test_backend.py` (zöld); valódi modellel: P4, TASK-002–005 (`FUNCTIONAL_REWORK_ATTEMPTS.md`) |
| M4 – Runner | 2, 5 | állapotgép, review-várakozás, rework-határ, folytathatóság, digest-védelem | ✅ | `test_runner.py` (zöld) |
| M5 – Független evidence | 3 (előkészítés) | `local_agent.evidence` CLI, reviewer-bizonyítékcsomag | ✅ | `test_e2e.py::test_evidence_*`; kézi futtatás a baseline-on |
| M6 – Automatizált teljes ciklus | 2, 3 | e2e: alfolyamat, stdout-protokoll, review-fájl, rework, `DONE` | ⚠️ az e2e reviewere szabályalapú; a valódi reviewerrel mért ciklus: P3, TASK-005 | `test_e2e.py::test_full_review_cycle_ends_done` (zöld) |
| M7 – Átnézés és keményítés | 6 (részben) | független átnézés, 7 hiba javítása, 3 kockázat-kategória, dokumentáció | ✅ | `REVIEW.md`, `DECISIONS.md` |
| M8 – Élő környezet | 0, 3, 4, 5, 6 | Desktop Commander, valódi Claude-review, valódi LLM, megszakítás-kísérlet, shell-szűkítés | ⚠️ P0, P3, P4 kész; P5 (megszakítás) és P6 (DC-shell konfiguráció) nyitott | `OPEN_ITEMS.md` |

## Fázisonként röviden

- **0. fázis – DC-képesség:** kész (P0, `PHASE0_REPORT.md`).
- **1. fázis – protokoll és teszt-projekt:** kész.
- **2. fázis – mock runner:** kész. A `MockBackend` két körös viselkedése (ASCII → Unicode) reprodukálható.
- **3. fázis – Claude-integráció aktív turnön belül:** a valódi review-ciklus mérése megtörtént (P3, `P3_REPORT.md`). A poll-költség pontos mérése nyitott.
- **4. fázis – valódi lokális LLM:** kész. Valódi modell: P4 (teljes ciklus), P4b és TASK-002–005 (rework, funkcionális és tesztlefedettségi).
- **5. fázis – tétlen állapot és újraindítás:** a folytathatóság mechanizmusa tesztelt. A valódi megszakítási kísérlet (P5) nyitott.
- **6. fázis – stabilizálás és értékelés:** részben kész. A host-sandbox gate elkészült (D-039), a DC-shell konfiguráció szűkítése döntésre vár, az értékelési mérések (ismételt futások) nyitottak.

## Elfogadási kritériumok (terv 14. pont) – állapot

| Kritérium | Állapot |
|---|---|
| Desktop Commander eszközei elérhetők és tartós folyamat indítható | ✅ (P0) |
| Lokális agent kódot módosít és eseményt publikál | ✅ mock és valódi LLM-mel (P4, TASK-002–005) |
| Claude diff-alapú review-t ír | ✅ valódi reviewerrel (P3, TASK-005) |
| Legalább egy `CHANGES_REQUESTED → rework → APPROVED` kör sikeres | ✅ automatizált e2e-ben; ✅ valódi modellel és reviewerrel (TASK-005, 2 kör) |
| `DONE` csak jóváhagyás után áll be | ✅ (D-003, tesztelve; TASK-005-ben is) |
| Nincs külön Controller folyamat | ✅ (a runner egy folyamat, a reviewer nem Controller) |
| Megszakítás után folytatható | ✅ mechanizmus tesztelve; ⏸️ valódi megszakítás (P5) |

## Időrend (a munkamenet alapján)

1. Környezet-ellenőrzés, pytest telepítés.
2. Projektváz, TASK-001 baseline, védett acceptance-tesztek.
3. Protokoll, workspace, backendek, runner, evidence.
4. Tesztek: 69 → 72 → 73 → 113 → 114 (a hibajavítások, a lépéslimit és a host-gate tesztjeivel együtt).
5. Független átnézés és hibajavítás (F1–F7).
6. Dokumentáció: döntési napló, milestone-ok, nyitott pontok, README, tesztjelentés.
7. Valódi LLM-futások: P4, P4b, TASK-002–005 (2026-12-15–17).
8. Harness-bővítések: `--max-steps` (D-038), host-sandbox gate (D-039).
