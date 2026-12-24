# Dokumentáció – tartalomjegyzék

Két típus van: **aktuális** dokumentumok, amelyeket a repó jelenlegi állapota szerint karbantartunk,
és **történeti** jelentések, amelyek egy adott mérés vagy fázis pillanatképei. A történeti jelentések
számai (tesztszám, státusz) az akkori állapotot tükrözik, nem a mait.

## Aktuális

| Fájl | Tartalom |
|---|---|
| `DECISIONS.md` | döntési napló (D-001-től), a legfrissebb: D-053 |
| `MILESTONES.md` | mérföldkövek és elfogadási kritériumok (PoC-harness és autonóm factory) |
| `OPEN_ITEMS.md` | nyitott pontok (O1–O9 a vezérlőről, R1–R4 a repóról) és a lezárt tételek összefoglalója |
| `ORCHESTRATOR_PLAN.md` | az autonóm factory terve, döntései és megvalósítási állapota |
| `EXPERIMENT_RESULTS.md` | mérési eredmények: csoport A (gépi reviewer), csoport B (élő futások), pilot projekt |
| `REVIEWER_POLICY.md` | a reviewer döntési szabályai (az alapszöveg és a 2026-12-23-i frissítés) |
| `FACTORY_MCP_DESIGN.md` | a factory MCP-szerver tervezése, a repo-kötés és a review-tool |

## Történeti (pillanatkép)

| Fájl | Mikor készült | Tartalom |
|---|---|---|
| `PHASE0_REPORT.md` | 2026-12-15 | Desktop Commander képességellenőrzés (P0) |
| `P3_REPORT.md` | 2026-12-15 | Claude review-ciklus aktív turnön belül (P3) |
| `P4_REPORT.md` | 2026-12-15 | valódi lokális LLM, teljes ciklus (P4) |
| `P4B_REWORK_REPORT.md` | 2026-12-15 | rework-minősítés tesztlefedettséggel (P4b) |
| `FUNCTIONAL_REWORK_ATTEMPTS.md` | 2026-12-17 | funkcionális rework-kísérletek (TASK-005 első mérése) |
| `FACTORY_SPIKE_REPORT.md` | 2026-12-17 | factory MCP-szerver első próbája |
| `D027_D029_CLOSURE.md` | 2026-12-15 | az acceptance-láthatóság és a lépésszám-naplózás lezárása |
| `REVIEW.md` | 2026-12-14 | független átnézés és a hibák (F1–F7) |
| `TEST_REPORT.md` | 2026-12-14 | a harness tesztjelentése a PoC első szakaszában (az akkori 73 teszttel) |

## Forráskód és futtatás

A repó gyökerében lévő `README.md` a telepítést, a futtatási módokat és a tesztelést írja le.
A projekt-definíciók a `projects/` mappában vannak, a fixture-ök a `fixtures/` mappában.

## Megjegyzés a commit-hash-ekről

A repó előzményeit a nyilvánosság előtt átírtuk (D-054): az acceptance-tesztek eltávolítása és a személyes
útvonalak általánosítása miatt minden commit új hash-t kapott. A dokumentumokban szereplő commit-hash-ek
(például a pilot-fázis `fd40c05`, `bea3790`, `a47fa23`) a módosítás előtti előzményre vonatkoznak. A
tartalom ugyanaz, a történetben a megfelelő commit a commit-üzenet alapján azonosítható.
