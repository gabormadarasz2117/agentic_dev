# Milestone-ok

A terv (`desktop_commander_agentic_workflow_poc_plan.md`) fázisait a következő milestone-ok
fedik le. A státusz a valós, ebben a környezetben futtatott ellenőrzésekre épül.

Jelmagyarázat: ✅ kész és ellenőrzött · ⚠️ kész, de csak szkriptelt/szimulált környezetben
ellenőrzött · ⏸️ a felhasználó gépén végezhető (lásd `OPEN_ITEMS.md`)

## Milestone-tábla

| Milestone | Terv-fázis | Tartalom | Státusz | Bizonyíték |
|---|---|---|---|---|
| M0 – Bootstrap | (előkészítés) | repo-struktúra, `task.md`, TODO stub, védett acceptance-tesztek, baseline commit | ✅ | `git log`: baseline commit; 8 várt bukás a baseline-on |
| M1 – Protokoll | 1 | állapotátmenetek, eseménynapló, review-séma, atomikus I/O | ✅ | `local_agent/tests/test_protocol.py` (zöld) |
| M2 – Workspace és biztonság | 1, 2 | útvonalbiztonság, scope, git- és pytest-burkolók, symlink-védelem | ✅ | `test_workspace.py` (zöld) |
| M3 – Backendek | 2, 4 | `MockBackend` (determinisztikus), `OpenAICompatibleBackend` (localhost-only, tool-loop) | ⚠️ az OpenAI-út csak szkriptelt szerveren | `test_backend.py` (zöld); valódi modell: P4 |
| M4 – Runner | 2, 5 | állapotgép, review-várakozás, rework-határ, folytathatóság, digest-védelem | ✅ | `test_runner.py` (zöld) |
| M5 – Független evidence | 3 (előkészítés) | `local_agent.evidence` CLI, reviewer-bizonyítékcsomag | ✅ | `test_e2e.py::test_evidence_*`; kézi futtatás a baseline-on |
| M6 – Automatizált teljes ciklus | 2, 3 (szimulált) | e2e: alfolyamat, stdout-protokoll, review-fájl, rework, `DONE` | ⚠️ a reviewer szabályalapú | `test_e2e.py::test_full_review_cycle_ends_done` (zöld) |
| M7 – Átnézés és keményítés | 6 (részben) | független átnézés, 7 hiba javítása, 3 kockázat-kategória, dokumentáció | ✅ | `REVIEW.md`, `DECISIONS.md` |
| M8 – Élő környezet | 0, 3, 4 (valódi), 5 (kísérlet), 6 (shell) | Desktop Commander, valódi Claude-review, valódi LLM, megszakítás-kísérlet | ⏸️ | `OPEN_ITEMS.md` P0, P3, P4, P5, P6 |

## Fázisonként röviden

- **0. fázis – DC-képesség:** nem végrehajtva (a DC a felhasználó gépén fut). Ellenőrzendő: tartós folyamat, `read_process_output` viselkedése, timeout.
- **1. fázis – protokoll és teszt-projekt:** kész. Állapotgép, események, review-séma, teszt-projekt.
- **2. fázis – mock runner:** kész. A `MockBackend` két körös viselkedése (ASCII → Unicode) reprodukálható.
- **3. fázis – Claude-integráció aktív turnön belül:** előkészítve (evidence-eszköz, review-protokoll, stdout-esemény), de a valódi Claude-döntés és a poll-költség mérése nem történt meg. Ez a projekt legnagyobb nyitott állítása.
- **4. fázis – valódi lokális LLM:** az adapter kész, localhost-only, szkriptelt szerverrel tesztelve. Valódi modell nincs.
- **5. fázis – tétlen állapot és újraindítás:** a folytathatóság mechanizmusa kész és tesztelt (WAITING, REWORK, RUNNING). A valódi megszakítási kísérlet nincs elvégezve.
- **6. fázis – stabilizálás és értékelés:** részben kész (átnézés, hibajavítás, kockázatlista). A shell-szűkítés (P6) és az értékelési mérések nem.

## Elfogadási kritériumok (terv 14. pont) – állapot

| Kritérium | Állapot |
|---|---|
| Desktop Commander eszközei elérhetők és tartós folyamat indítható | ⏸️ (P0) |
| Lokális agent kódot módosít és eseményt publikál | ✅ mock backenddel; ⚠️ valódi LLM-mel nem |
| Claude diff-alapú review-t ír | ⚠️ evidence-eszköz kész; a valódi review P3 |
| Legalább egy `CHANGES_REQUESTED → rework → APPROVED` kör sikeres | ✅ automatizált e2e-ben; ⚠️ valódi reviewerrel nem |
| `DONE` csak jóváhagyás után áll be | ✅ (D-003, tesztelve) |
| Nincs külön Controller folyamat | ✅ (a runner egy folyamat, a reviewer nem Controller) |
| Megszakítás után folytatható | ✅ mechanizmus tesztelve; ⏸️ valódi megszakítás (P5) |

## Időrend (a munkamenet alapján)

1. Környezet-ellenőrzés, pytest telepítés.
2. Projektváz, TASK-001 baseline, védett acceptance-tesztek.
3. Protokoll, workspace, backendek, runner, evidence.
4. Tesztek: 69 → 72 → 73 (a hibajavítások tesztjeivel együtt).
5. Független átnézés és hibajavítás (F1–F7).
6. Dokumentáció: döntési napló, milestone-ok, nyitott pontok, README, tesztjelentés.
