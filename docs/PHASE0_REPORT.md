# P0 – Desktop Commander képességellenőrzés

**Dátum:** 2026-12-15 · **Helye:** a felhasználó gépe, klónon (`agentic-dev-poc-dc0`), a munkapéldány érintetlen maradt.
**Eredmény:** a 0. fázis teljesítve. A teljes ciklus (`CHANGES_REQUESTED → rework → APPROVED → DONE`) Desktop Commanderen keresztül, valódi review-döntésekkel lefutott.

## Ellenőrzési mátrix

| # | Ellenőrzés | Eredmény | Bizonyíték |
|---|---|---|---|
| 1 | Tiszta klón és a venv Python-ja | ✅ | `git status` üres; `pytest 9.2.0` a venvben |
| 2 | `start_process` háttérfolyamatként | ✅ | `timeout_ms` után kezdeti kimenet és „Process is running" |
| 3 | A folyamat túléli a tool-hívásokat | ✅ | 87 s után is futó session volt (`list_sessions`) |
| 4 | `read_process_output` `offset=0` | ⚠️ lásd F-P0-1 | a start kimenetét újra visszaadja |
| 5 | Időtúllépés új kimenet nélkül | ✅ | 5001 ms után „No output in requested range" |
| 6 | Tail-olvasás (`offset=-4`) | ✅ | az utolsó 4 sor |
| 7 | Befejezés és kilépési kód felismerése | ✅ | „Process completed with exit code 0 (runtime: 36.08s)" |
| 8 | Fájl olvasás és írás a reviewer oldalán | ✅ | `read_file`, `write_file` (rewrite), az engedélyezett mappán belül |
| 9 | Külső folyamat futtatása és kimenetének olvasása | ✅ | az evidence-eszköz exit 0, a JSON olvasható |
| 10 | Fájlhozzáférés korlátai | ⚠️ lásd F-P0-2 | `/tmp` elutasítva a fájleszközöknek |

## Megfigyelt eredmények

**F-P0-1 – `read_process_output` és a deduplikáció.** Az `offset=0` olvasás nem onnan indul, ahol a `start_process` kimenete véget ért. Az első olvasás újra visszaadta a négy már látott eseményt. Következmény: a reviewer-oldali feldolgozónak az eseményeket `event_id` szerint kell deduplikálnia. A DC olvasási pozíciója nem megbízható.

**F-P0-2 – Engedélyezett könyvtárak.** A fájleszközök csak ezeken belül működnek: `<munkakönyvtár>`, valamint két `/mnt` alatti mappa. A `/tmp` alatti klónt a `read_file` elutasította, miközben a shell-folyamat ott futott. Következmény: a PoC repónak az engedélyezett mappában kell lennie. Az `agentic-dev-poc` ezért jó helyen van.

**Review-kör latencia.** A reviewer körök mért időtartama: 1. kör `WAITING_FOR_REVIEW` 09:16:08 → `REVIEW_RECEIVED` 09:16:32 (24 s, az evidence futtatásával, a kód és a tesztek olvasásával, az írással együtt); 2. kör 09:16:33 → 09:16:44 (11 s). A teljes körhöz kb. 9 DC-hívás kellett. A token-költség nem mérődött.

**Fájlírás atomicitása.** A `write_file` nem garantáltan atomi. A 24 soros fájl még a runner következő pollja előtt készült el, így `REVIEW_REJECTED` nem keletkezett. A race-kockázat megmarad (D-019).

## Nem igazolt (következő lépések)

- Hosszú `timeout_ms` (pl. 300 s) blokkoló várakozásként működik-e a `WAITING_FOR_REVIEW` eseményre. Ez a P3 polling-költségének kulcskérdése, külön tesztelendő.
- Valódi helyi LLM (P4), megszakítás-és-folytatás kísérlet (P5), shell-szűkítés (P6).

## Takarítás

- `~/Dokumentumok/Munka/hobby/agentic-dev-poc-dc0` – a teszt-klón, törölhető: `rm -rf ~/Dokumentumok/Munka/hobby/agentic-dev-poc-dc0`
- `/tmp/poc-try` – a korábbi másolat, törölhető: `rm -rf /tmp/poc-try`
