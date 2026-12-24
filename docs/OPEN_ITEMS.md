# Nyitott pontok

Utolsó szinkron: 2026-12-23. A korábbi, tételenkénti napló lezárt részei a fázisjelentésekben
maradtak meg (lásd lent). Ez a fájl a ma nyitott pontokat tartalmazza, prioritás szerint.

## Nyitott – a projekt-vezérlő (M2–M5)

| ID | Pont | Miért fontos | Javasolt lépés |
|---|---|---|---|
| O1 | **Review-visszajelzés elvész újraindításkor** | Ha az orchestrator újraindul, a runner új állapotot kap, a korábbi findingek nem jutnak el a modellhez. A TASK-005 harmadik próbálkozása emiatt több kört igényelt. | M2: a review-csomag és a findingek a projekt-állapotban (vagy a munkafa `.agent/` mappájában, kizárva a reset alól) maradnak, és a runner újrainduláskor átadja őket. |
| O2 | **Hurok- és stall-detektálás** | A 2026-12-23-i pilot-futásban a 500 s-os időtúllépés miatt a rework-kérések ismétlődtek. Ezt a rendszer nem ismerte fel, kézzel kellett beavatkozni. | M3: `LLM_CALL` esemény (`prompt_tokens`, `completion_tokens`, `finish_reason`, `max_tokens`), és automatikus lépés: K egymást követő `length` vagy `timeout` kérés után a runner újraindítása. |
| O3 | **Riport tesztszám-eltérés** | A modell minden körben rossz tesztszámot írt, a runner csak részben jelöli (`report_claim_mismatch`). Ez a reviewer munkáját növeli. | A riport mező a `measured_tests` alapján töltődjön ki, a modell szöveges összegzése ne legyen bizonyíték. |
| O4 | **Mérési mód: rejtett acceptance-teszt** | A `hidden_acceptance` kapcsoló a projekt-definícióban van, de a runner nem implementálja (a teszt a munkafán látszik). Ha egy mérés a modell teszt-ismeretétől független eredményt igényel, ez hiányzik. | M5: a teszt a projekt-tárolóban, a gate és az evidence előtt másolódik be, utána törlődik, hash-ellenőrzéssel. |
| O5 | **Kontextusvédelem valódi futásban** | A `prompt_tokens + max_tokens <= 131072` szabály a kódban van és tesztelt, de valódi, hosszú futásban nem mért. | Az `LLM_CALL` naplózással (O2) mérni egy hosszú TASK-005-jellegű futást. |
| O6 | **Gondolkodási keret nagy kimenetnél** | A 3072-es gondolkodási korlát a 4096-os kereten belül mérve volt. A 32k kimenetnél nem ismert, mennyi token megy a gondolkodásra. | M1-utólagos mérés: egy 32k-s futás `completion_tokens` és a `finish_reason` eloszlása. |
| O7 | **Review-határidő és Desktop-kapcsolat** | A factory MCP-hívások időnként 4 percig nem válaszolnak, a review-határidő (10000 s) ezt még tolerálja, de a beszélgetés megszakadása `BLOCKED`-ra vezet. | Az ellenőrzési ciklus rövidebb hívásokra bontása, és a 10000 s határidő megtartása. |
| O8 | **Projektenkénti MCP-kötés** | A factory MCP egy munkafához kötött, új projekt új munkafát kap, és a Claude Desktop konfiguráció átírását igényli (egyszeri lépés). | Több párhuzamos projektnél a kötés dinamikussá tétele (M2 vagy később). |
| O9 | **`workspace_keep` alapértelmezés** | Az alapértelmezett lista (`.agent/*`, `.gitignore`, `README.md`, `pyproject.toml`, `src/__init__.py`) a harnessre szabott. Más projektnek saját listát kell megadnia. | Dokumentálni a projekt-definíció sémájában, és hibaüzenetet adni, ha a tisztítás után a pytest-konfiguráció hiányzik. |

## Repó és közzététel (lezárva, D-054)

| ID | Pont | Állapot |
|---|---|---|
| R1 | Licenc | lezárva: PolyForm Noncommercial License 1.0.0 (`LICENSE`) |
| R2 | Távoli repó | lezárva: nyilvános, `https://github.com/gabormadarasz2117/agentic_dev.git` |
| R3 | Acceptance-tesztek közzététele | lezárva: nem kerülnek közzétételre (`.gitignore`, az előzményekből eltávolítva) |
| R4 | Commit-szerző | elfogadva: a commitok `poc-dev <poc@example.invalid>` néven szerepelnek |

## Lezárt tételek (összefoglaló)

| Tétel | Eredmény | Részletek |
|---|---|---|
| P0 – Desktop Commander képesség | lezárva | `PHASE0_REPORT.md` |
| P3 – Claude review-ciklus | lezárva | `P3_REPORT.md` |
| P4 – valódi lokális LLM | lezárva | `P4_REPORT.md`, `FUNCTIONAL_REWORK_ATTEMPTS.md` |
| P5 – megszakítás és folytatás | lezárva (D-040, D-041) | `OPEN_ITEMS.md` korábbi szakaszai |
| P6 – DC-shell szűkítés | lezárva a jelenlegi konfigurációval (host-sandbox gate, D-039) | `DECISIONS.md` D-039 |
| TASK-002–005 valódi modellel | DONE | `EXPERIMENT_RESULTS.md` |
| Pilot projekt (M1) | DONE, 4/4 task, `PROJECT_DONE` | `EXPERIMENT_RESULTS.md` "Pilot" szakasz |
| Munkafa-tisztítás | commitolva (`bea3790`) | `DECISIONS.md` D-051 |
| Factory-kötés a pilot munkafára | átállítva, a Desktop újraindítása után működik | `DECISIONS.md` D-052 |
