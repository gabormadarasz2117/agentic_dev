# Ismételt futások eredménye (TASK-002–005, 2026-12-18)

**Modell:** qwen4-35b-a3b-balanced (localhost) · **Protokoll:** `experiments/PROTOCOL.md` · **Nyers eredmények:** `experiments/results/`

## Konfigurációs csoportok

A rework-határ és a lépéslimit 2026-12-18-án módosult (D-044 módosítás, `docs/REVIEWER_POLICY.md` 4. pont). Az eredmények két csoportra oszlanak, és nem hasonlíthatók össze közvetlenül:

| Csoport | `--max-rework` | `--max-steps` | Futások | Érvényesség |
|---|---|---|---|---|
| **A** | 2 | 40 | TASK-002–005, `r1`–`r3` (lent, 12 futás) | a módosítás előtt indult |
| **B** | 3 | 80 (a TASK-005 utolsó két futása: 120) | TASK-002–005, élő futások, Claude-reviewer | a módosítás után indult (lásd lent) |

A csoport A reviewere gépi szabály volt, a csoport B reviewere Claude a `docs/REVIEWER_POLICY.md` szerint. A két csoport nemcsak a határokban, hanem a bírálat módjában is különbözik, ezért az eredményeik nem hasonlíthatók össze közvetlenül. A csoport A futásai a `run_matrix.py` korábbi `RUNNER` listájával készültek. A TASK-005 2026-12-18-i factory-futása (`poc-20261217-005`, csoport A határokkal, nem a mátrixban) `FAILED` lett, és nincs benne a táblázatban. A csoport B eredményei az alábbi szakaszban találhatók.

## Összesítés (csoport A)

| Feladat | Futások | Végső DONE | Első körben jóváhagyva | Átl. LLM-lépés | Átl. backend-idő (s) | Átl. teljes idő (s) | Acceptance (min. a futásokban) |
|---|---|---|---|---|---|---|---|
| TASK-002 | 3 | 3/3 | 3/3 | 6.7 | 91 | 96 | 29/29 |
| TASK-003 | 3 | 3/3 | 3/3 | 6.7 | 106 | 110 | 26/26 |
| TASK-004 | 3 | 3/3 | 3/3 | 6.7 | 141 | 145 | 21/21 |
| TASK-005 | 3 | 3/3 | 3/3 | 7.7 | 235 | 240 | 12/12 |

Összesen: **12 futás, 12 elsőre jóváhagyva, 0 rework-kör, 0 `BLOCKED`/`FAILED`.**

Ha minden futás sikeres, az egyoldalú 95%-os alsó becslés a sikerarányra közelítőleg **0.78** (`0.05^(1/n)`). Ez azt jelenti, hogy a valódi első-körös sikerarány nagy valószínűséggel legalább ennyi, de 12 futás nem zárja ki, hogy a tényleges arány 80% körül legyen.

## Hogyan értelmezhető

1. **A rework-kör ezen a mátrixon egyszer sem aktiválódott.** A statisztika az első-körös sikerről szól, a rework-ról nem.
2. **Az előzetes TASK-005 eredmény eltér.** A 2026-12-17-es futásban az első körben a modell lineáris egyenlőség-keresést írt, és a teljesítmény-teszt 156 s-ot futott (limit 2 s). A mátrix 3 futásában a modell kanonikus kulcsot használt, 12/12 acceptance zöld, 0,35–0,44 s. Ez vagy a futások szórása, vagy a modell/endpoint viselkedésének változása. A kettőt nem lehet szétválasztani, mert a szerver beállításai nincsenek rögzítve.
3. **A futási idő is eltér.** A TASK-005 korábbi első köre ~1 667 s backend-idő volt, a mátrix futásai ~230 s. Ez is arra utal, hogy a szerver viselkedése nem állandó.
4. **A riport tesztszám-ellenőrzése ebből a mátrixból nem értékelhető.** A `measured_tests` működik (például 73, 49, 30 passed), de a modell összegzéseiben szinte nincs tesztszám-állítás, így a `report_claim_mismatch_count = 0` nem bizonyíték arra, hogy az ellenőrzés helyesen működik. Ehhez olyan futás kell, ahol a modell tesztszámot állít.
5. **A reviewer szabály automatikus**, ezért a mátrix a feladat-acceptance és a saját tesztek zöldségét méri, a tesztek minőségét nem. A D-037 szerinti kézi tesztminőség-ellenőrzés ebben a mátrixban nem történt meg.

## Ismert adathiányok

- `task-002-r1`: az eredmény-JSON megvan, az események és a riport másolata nem, mert a klónt a mátrix indítása előtt kézzel töröltem.
- A futások egymás után, egy gépen, egy endpointon futottak. A futások közötti időbeli változásra nincs kontroll.

## Következtetés és javasolt következő lépés

A TASK-002–005 feladatok a jelenlegi modellnek elsőre túl könnyűek, vagy a modell a csapdákat most már rendszeresen elkerüli. Egy rework-kör igazolásához olyan feladatok kellenek, amelyek a modellt nehezebb helyzetbe hozzák (több egymást átfedő csapda egyszerre), vagy a TASK-005-öt többször kell futtatni, hogy kiderüljön, mennyire stabil a perf-csapdában való elesés.

## Csoport B: élő futások (Claude-reviewer)

**Indítás:** a `local_agent.runner` kézzel, a `agentic-dev-poc-exp-task-005-rlive` klónban, a review-hurok a nyitott beszélgetésben (D-034, D-043). **Archívum:** `agentic-dev-poc-archive/`. **Bázis-commit:** a TASK-002–005 futások a `61970cb`-ből indultak, a kontextusvédelem (`83994d1`) egyik futásban sem volt aktív.

### Futás-beállítások

| Run (run_id) | Task | `--max-rework` | `--max-steps` | `--max-tokens` | Végállapot |
|---|---|---|---|---|---|
| `poc-20261215-002` | TASK-002 | 3 | 80 | 4096 | DONE |
| `poc-20261215-003` | TASK-003 | 3 | 80 | 4096 | DONE |
| `poc-20261215-004` | TASK-004 | 3 | 80 | 4096 | DONE |
| `poc-20261217-005` (A) | TASK-005 | 3 | 80 | 4096 | FAILED (inferencia-hurok a 3. körben) |
| `poc-20261217-005` (B) | TASK-005 | 3 | 120 | 4096, a 2. körtől 12288 | BLOCKED (review timeout) |
| `poc-20261217-005` (C) | TASK-005 | 3 | 120 | 12288 | DONE |

A csoport A factory-futása (`poc-20261217-005`, max-rework 2, max-steps 40) külön, a fenti táblázatban nincs benne. A három TASK-005 futás a `run_id`-t megosztja, az archívumban a neveik különböznek.

### Review-döntések

| Run | Kör | Review-döntés | Major findingek | Minor findingek |
|---|---|---|---|---|
| TASK-002 | 1 | CHANGES_REQUESTED | 1 (4300 számjegyes `int()` limit érvényes bemenetre ValueError) | 2 (lefedettség, riport 46 vs 75 teszt) |
| TASK-002 | 2 | APPROVED | 0 | 1 (riport 53 vs 82 teszt, a runner jelölte) |
| TASK-003 | 1 | APPROVED | 0 | 1 (riport 23 vs 49 teszt) |
| TASK-004 | 1 | APPROVED | 0 | 2 (`in`/`len` recency-teszt hiány, riport 24 vs 45) |
| TASK-005 A | 1 | CHANGES_REQUESTED | 2 (bytes/bytearray, azonos NaN-objektum) | 1 (riport 14 vs 26) |
| TASK-005 A | 2 | CHANGES_REQUESTED | 1 (írható memoryview hash ValueError) | 1 (riport 20 vs 32, a runner jelölte) |
| TASK-005 A | 3 | — | — | futás FAILED: 80 lépésen belül nem jött finish, mert a `write_file` hívások a 4096 tokenes kereten elvágódtak |
| TASK-005 B | 1 | CHANGES_REQUESTED | 4 (bytes/bytearray, set/frozenset, azonos NaN, vegyes típusú dict/set kivétel) | 1 (riport 15 vs 27) |
| TASK-005 B | 2 | — (nem került beküldésre) | — (a döntés elkészült, de a beküldés nem sikerült; nincs az összesítésben) | — |
| TASK-005 C | 1 | CHANGES_REQUESTED | 4 (bytearray lista/dict/tuple belsejében TypeError, bytes/bytearray, azonos NaN, írható memoryview) | 1 (riport 22 vs 34) |
| TASK-005 C | 2 | CHANGES_REQUESTED | 1 (beágyazott, egyenlő, nem hashelhető objektumok id-alapú kulccsal) | 1 (riport 33 vs 45) |
| TASK-005 C | 3 | APPROVED | 0 | 1 (riport 44 vs 56, a runner jelölte) |

**Összesen:** 10 beküldött review (6 CHANGES_REQUESTED, 4 APPROVED), 13 major finding. A TASK-005 B 2. körének review-ja a határidő miatt nem került beküldésre.

### Futási adatok

| Run | Kör | LLM-lépés | Backend-idő (s) | Mért tesztek |
|---|---|---|---|---|
| TASK-002 | 1–2 | n.a. | n.a. | 75 → 82 passed |
| TASK-003 | 1 | n.a. | n.a. | 49 passed |
| TASK-004 | 1 | n.a. | n.a. | 45 passed |
| TASK-005 A | 1–2 | n.a. | n.a. | 26 → 32 passed |
| TASK-005 B | 1–2 | 11 (2. kör) | 314 (2. kör) | 27 → 33 passed |
| TASK-005 C | 1 | 6 | 203 | 34 passed |
| TASK-005 C | 2 | 11 | 268 | 45 passed |
| TASK-005 C | 3 | 65 | 1081 | 56 passed |

A „n.a.” sorokhoz a futás során nem naplóztam a lépésszámot és az időt.

### Infrastruktúra-hibák

- **Inferencia-hurok:** a `--max-tokens 4096` mellett a `write_file` hívások a kereten belül elvágódtak (`finish reason: length`), a runner újrakérte őket, a modell ugyanazt írta újra. Ez a TASK-005 A 3. körét tette tönkre, a B 2. körét pedig ugyanígy megakasztotta. A B 2. körét 12288 max-tokennel újraindítva (resume, `workspace_reset`) a kör 11 lépésben lefutott.
- **Factory MCP-hívás hang:** a `next_events` egyszer nem válaszolt (4 perc), a `factory_status` megszakadt. Emiatt a TASK-005 B 2. körének review-ját nem sikerült időben beküldeni.
- **Review timeout:** a B 2. köre 19:40:56-kor lett kész, a 3600 másodperces határidő 20:40:57-kor lejárt, a futás `BLOCKED` lett. Ennek oka a review-hurok megszakadása volt, nem a modell.
- **Kontextusvédelem:** az élő futásoknál még nem volt aktív. A C futás 65 lépéses 2. körében nem történt kontextushiba, de a `prompt_tokens` nem volt naplózva, így ez nincs igazolva.

### Értelmezés

1. **Mind a négy task végül DONE**, de a TASK-005-öt három futással sikerült lezárni (A FAILED, B BLOCKED, C DONE).
2. **A Claude-reviewer 13 major hibát talált**, a gépi reviewer (csoport A) 0-t. A csoport A eredményei („12/12 elsőre jóváhagyva”) ezért nem azt jelentik, hogy a modell helyes megoldást adott, hanem azt, hogy a gépi reviewer nem ellenőrizte a specifikáció pontjait. A 2026-12-18-i következtetésemet („a feladatok túl könnyűek”) ez a mérés felülírja: a feladatok nem voltak könnyűek, a gépi bírálat volt pontatlan.
3. **A riport tesztszám-eltérés** 10 esetben fordult elő, a runner ebből 3-at jelölt (`report_claim_mismatch` nem üres). A többit a review-ban kézzel vettem észre. A riport mezőt tehát nem lehet a mérés megbízható forrásának tekinteni.
4. **A rework-határt (3) a TASK-005 C futás nem érte el:** két rework után a 3. körben a review már jóváhagyta a megoldást. A TASK-005 A és B futásában a limit szintén nem telt ki, a megszakadás infrastruktúra-okból történt.

### Javasolt következő lépés

- A reviewer-szabály (gépi vagy Claude) rögzítése a mérés paramétereként, és a csoport A újramérése Claude-reviewerrel, azonos feladatokon. Ehhez a `run_matrix.py`-ban a review-lépést ki kell cserélni.
- A riport tesztszám mezőjét a runnerben a `measured_tests` alapján kell kitölteni, a modell összegzése ne legyen a mérés forrása.
- A kontextusvédelem (`83994d1`) mellett egy TASK-005 futás `prompt_tokens` naplózással, hogy a hosszú futások kontextus-használata mérhető legyen.
