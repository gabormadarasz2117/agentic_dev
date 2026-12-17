# P4b – Rework-kör valódi modellel

**Dátum:** 2026-12-15 · **Endpoint/modell:** ugyanaz mint P4 (`qwen4-35b-a3b-balanced`, localhost)
**Klón:** `agentic-dev-poc-p5` (commit `c7930b8`) · **Eredmény:** `DONE`, 2 próbálkozás, runner kilépési kód 0, futásidő 249,1 s.

## 1. Módszer

- Az 1. próbálkozás funkcionálisan helyes volt, az acceptance-tesztek zöldek.
- A reviewer (ez a munkamenet) egy `minor` besorolású észrevételt tett: a tesztek nem fedik le a `task.md` 3. pontjában definiált whitespace-karaktereket. Hiányzott: U+001C–U+001F, U+0085, U+2028, U+2029, U+3000.
- Az észrevételt ellenőriztem: mind az öt karakterre `str.isspace()` igaz, a megvalósítás pedig helyesen kezeli őket. Csak a lefedettség hiányzott.
- **Ezért ez tesztlefedettségi rework volt, nem funkcionális hibajavítás** (D-030). A funkcionális hiba → rework útvonal valódi modellel továbbra sem igazolt.

## 2. Időrend (UTC)

| Esemény | Időpont | Megjegyzés |
|---|---|---|
| `RUN_STARTED` | 16:07:19 | |
| `TASK_COMPLETED` (attempt 1) | 16:10:10 | 2 perc 51 mp |
| `REVIEW_RECEIVED` (CHANGES, 1 minor finding) | 16:10:21 | reviewer-munka 11 s |
| `REWORK_STARTED` (attempt 2) | 16:10:21 | |
| `TASK_COMPLETED` (attempt 2) | 16:11:14 | 53 s |
| `REVIEW_RECEIVED` (APPROVED) | 16:11:28 | reviewer-munka 14 s |
| `RUN_COMPLETED` (DONE) | 16:11:28 | |

## 3. Megfigyelések

- **A modell pontosan követte a visszajelzést.** Öt új kódpont, mindegyik külön esetként, plusz csoportos esetek (csak whitespace, és futamok összevonása).
- **A megvalósítás funkcionálisan nem változott.** Egyetlen változónév-átnevezés történt (`in_ws` → `in_space`), amit a visszajelzés nem tiltott.
- **A modell-összefoglaló számai pontosak.** Az első körben 23, a másodikban 33 tesztet állított. A `pytest --collect-only` 33-at mutatott.
- **Az észrevétel-ellenőrzés megérte.** Az eredeti 1. kör acceptance-tesztjei nem fedték ezeket a kódpontokat, így a review nem lett volna más módon felfedezhető.
- **Eseményolvasás.** A DC-stream ebben a futásban is kihagyott (REVIEW_RECEIVED) és ismételt (üres olvasások) eseményeket. Az `events.jsonl` alapján minden döntés ellenőrizhető volt, D-023 szerint.
- **Lassúság.** A 2. próbálkozás 53 másodpercig tartott, a P4 első próbálkozása 7 percig. A szerver terhelése más volt.

## 4. Korlátok

- **Funkcionális rework nem volt.** Hogy a modell funkcionális hibából is ki tud-e javulni, olyan feladattal kell mérni, ahol az első próbálkozás tévedni fog.
- **Az agent olvashatta az acceptance-teszteket** (D-027, nyitott).
- **Lépésszám nincs perzisztálva** (D-029, nyitott).
- **Egyetlen futás.** Ez a modell viselkedésének egy mintája, nem statisztika.
