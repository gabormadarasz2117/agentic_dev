# D-027 és D-029 lezárása

**Dátum:** 2026-12-15 · **Commit:** `67ab03c` (kód) · **Verifikáció:** `agentic-dev-poc-p6` klón, valódi helyi LLM

## D-029 – lépésszám és backend-időtartam

| Ellenőrzés | Eredmény |
|---|---|
| Teszt: `test_llm_steps_and_backend_duration_are_persisted` | zöld |
| Valódi futás: `TASK_COMPLETED.llm_steps` | 5 |
| Valódi futás: `local_report.json` `llm_steps` | 5 (egyezik) |
| Valódi futás: `backend_duration_s` | 33.54 (mindkét helyen) |

## D-027 – acceptance-tesztek rejtése az agent eszközei elől

| Ellenőrzés | Eredmény |
|---|---|
| Teszt: `list_files` nem listázza a rejtett fájlt | zöld |
| Teszt: `read_file` a rejtett fájlra hibát ad (`./` előtaggal is) | zöld |
| Teszt: `run_tests` nem futtatja és nem jeleníti meg a rejtett fájlt | zöld |
| Valódi futás: a modell tesztjei nem másolják az acceptance-fájlt | nincs jel rá (a tesztek a `task.md` példáit használják); közvetlen bizonyíték nincs, mert az eszközhívások nincsenek naplózva |
| Valódi futás: a reviewer-oldali acceptance-futás lefut | igen (8/8, teljes suite 0) |

**Korlát:** a rejtés *véletlen* hozzáférést akadályoz meg, nem szándékos támadást. A `run_tests` tetszőleges Python-kódot futtat (R2), ezért egy szándékos agent a saját tesztkódjából is beolvashatja a fájlt. Ezt a futtatási környezet elkülönítése kezeli, nem a tool-réteg.

## Teljes harness-teszt

- A konténerben és a repóban egyaránt 79/79 zöld (az előző 76-ból 3 új teszt: rejtett acceptance-fájl, lépésszám-perzisztálás, útvonal-normalizálás).
- A hat módosított fájl SHA-256 lenyomata egyezik a konténerben lévővel.

## Még nyitott

- Funkcionális hibából való rework valódi modellel (D-030 korlátja).
- Több feladat, nehezebb feladat.
