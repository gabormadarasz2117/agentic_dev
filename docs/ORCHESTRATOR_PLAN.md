# Autonóm software factory: projekt-vezérlő terv

**Státusz:** M1 megvalósítva (2026-12-23), a pilot projekt lezárva (`PROJECT_DONE`). M2–M5 nyitott. Részletek: `MILESTONES.md` B szakasz, `OPEN_ITEMS.md` O1–O9.
**Cél:** egy high-level tervből (projekt-definíció) a rendszer önállóan implementál, tesztel és integrál. Emberi beavatkozás csak kritikus esetben történik.

## 1. Alapelvek

1. **Automatikus alapműködés.** A futás, a monitorozás, a hurok- és timeout-kezelés, a helyreállítás és a task-váltás gépi döntés.
2. **Emberi beavatkozás csak kritikus esetben.** Kritikus az, amit a szabályok nem tudnak megoldani:
   - a terv vagy a specifikáció kétértelmű, és a döntés termékkérdés,
   - a helyreállítási büdzsé kimerült (rework-határ vagy plafon),
   - infrastruktúra-hiba (Docker, modell-szerver, Desktop), amelyet a rendszer nem tud újraindítani,
   - integritás-sértés (mérési módban a rejtett teszt változott).
   Ezeknél a rendszer megáll és strukturált jelentést ír. Minden más esetben automatikusan továbblép.
3. **Megállás csak fatális hibánál.** A `FAILED` és `BLOCKED` task-okra automatikus újrapróbálási szabály vonatkozik. A projekt csak a büdzsé kimerülésekor áll meg.
4. **Minden döntés naplózott.** A `project_state.json` és az eseménynapló rögzíti a döntés okát, időpontját és kategóriáját. Mérhető cél: nem kritikus emberi beavatkozás = 0.

## 2. Döntések

| # | Kérdés | Döntés |
|---|---|---|
| 1 | Reviewer | Desktop-alapú Claude |
| 2 | Kontextus és kimenet | **A teljes kérés (bemenet + kimenet) nem haladhatja meg a 131 072 tokent (128k).** A kimenet nincs fix plafonhoz kötve, a fennmaradó keret adja. |
| 3 | Rework-határ | 3 task-onként, a valós futások alapján emelhető |
| 4 | Review timeout | 10000 s |
| 5 | Rejtett acceptance-teszt | **Csak mérési módban.** Alapértelmezésben a teszt látható. Lásd 2.2. |
| 6 | Factory MCP | Egyszer, egy projekt-munkafára konfigurálva |

### 2.1 Kontextus-keret

Szabály minden kérésre:

    prompt_tokens + max_tokens <= 131072

- **Bemenet:** a `prompt_tokens` legfeljebb 128k lehet, de a kimenet fennmaradó keretéből is csökken. Ha a bemenet megközelíti a 128k-t, a kimenet csak néhány ezer token lesz.
- **Kimenet (`max_tokens`):** kérésenként dinamikusan számolt érték:

      max_tokens = min(KIMENET_PLAFON, 131072 - prompt_becslés - tartalék)

  A `KIMENET_PLAFON` a futás-határ (kezdetben 32768, a kezelhető kontextus függvénye), a `tartalék` 2048. Ha a `prompt_becslés` alapján a `max_tokens` kevesebb, mint egy minimális érték (például 4096), a kérés nem indul el: a tömörítés (3.4) előbb fut.
- **Becslés:** az előző kérés `usage.prompt_tokens` értékéből és az új üzenetek hosszából. A szerver tokenizáló végpontját (ha van) M1-ben ellenőrizni kell pontosabb méréshez.
- **Tömörítés:** a jelenlegi `_compact_history` marad, de a cél a prompt-keret betartása, nem csak a növekedés korlátozása. Ha a tömörítés után sincs elég hely, a rendszer kritikus esetet jelez.

**Gondolkodási keret:** a mai futásokban a gondolkodás 3072 tokenre korlátozott volt a 4096-os kereten belül. Nagyobb kimenettel ez az arány nem feltétlenül marad érvényes. M1-ben mérni kell, hogyan viselkedik.

### 2.2 Acceptance-teszt: elrejtés csak méréshez

**Elv:** a termék célja, hogy a modell minél kevesebb lépéssel adja a helyes megvalósítást. Ehhez a látható acceptance-teszt előny: a modell a tesztből dolgozik. Ezért alapértelmezésben a teszt a munkafán van, és a modell olvashatja.

**Mérési mód:** csak akkor, ha egy kísérletben el kell különíteni a specifikáció-megfelelést a tanulástól (például egy modell összehasonlítása, ahol a teszt szövegének ismerete torzítana). Ilyenkor:
- a teszt a projekt-tárolóban van (`projects/<név>/acceptance/<task>/test_acceptance.py`),
- a gate és az evidence előtt a vezérlő a munkafára másolja, utána törli,
- a másolás előtt és után a SHA-256 hash ellenőrzi az integritást; eltérés kritikus eset.

A mérési módot a projekt-definícióban egy `hidden_acceptance: true` kapcsoló jelzi, az alapérték `false`.

A reviewer független ellenőrzése mindkét módban megmarad: a reviewer a specifikációt a teszttől függetlenül is ellenőrzi.

### 2.3 Factory MCP és a munkafa

Egyszeri kézi lépés: a Claude Desktop konfigurációjában a factory MCP repo-útvonala a projekt munkafájára mutat. Utána a kötés rögzített, a vezérlő ezen a munkafán dolgozik minden taskon. Új projekt új munkafát kap, és az MCP frissítése ugyanez az egyszeri lépés.

## 3. Architektúra

### 3.1 Projekt-definíció

`projects/<név>/project.yaml`:
- `tasks`: id, cím, spec-fájl, `depends_on`, `allowed_paths`
- `defaults`: `output_cap` (32768), `max_steps`, `max_rework` (3), `review_timeout_s` (10000)
- `hidden_acceptance`: `false` (alapérték), mérési módban `true`

A végrehajtási sorrend a `depends_on` topologikus rendezése.

### 3.2 Vezérlő (`local_agent/orchestrator.py`)

- **Állapot:** `project_state.json` (task-státusz, run_id-k, körök, döntések). Megszakítás után folytatható.
- **Task-ciklus:** a munkafa a korábbi `DONE` task-ok állapotából indul. A runner indul, az eseményeket figyeli, review-t kér, a döntés után továbblép.
- **Integrációs gate:** minden `DONE` task után a korábbi task-ok acceptance-tesztjeinek újrafuttatása. Regresszió esetén automatikus rework a regressziót okozó task-on.
- **Archiválás:** task-onként a `.agent`, az események, a review-k és a diff egyedi névvel a projekt archívumába.

### 3.3 Tartós reviewer (review-sor)

- A vezérlő review-kéréskor **review-csomagot** ír: `review_queue/<id>/packet.json` (evidence, spec, a politika verziója, az előző körök döntései).
- A reviewer (Claude a Desktopon) a csomagot olvassa, a döntést `decision.json`-ba írja. A vezérlő ebből hívja a `submit_review`-t.
- **Kockázat:** a reviewer csak aktív beszélgetésben dolgozik, és a factory a lejárt határidőnél `BLOCKED`-ra állítja a futást. A 10000 s határidő ezt csökkenti, de nem szünteti meg. Ezért:
  - a reviewer-beszélgetés ciklusban pollozza a sort, és a kész csomagokat azonnal feldolgozza,
  - `BLOCKED` review-timeout esetén a vezérlő automatikusan újraindítja a task-ot (új attempt, munkafa-visszaállítással), legfeljebb 2-szer,
  - ha a beszélgetés megszakadt, a sor a következő reviewer-beszélgetésben folytatódik, döntésvesztés nélkül.

### 3.4 Felügyelő (supervisor)

- **Új eseménytípus `LLM_CALL`:** minden kérésnél `prompt_tokens`, `completion_tokens`, `max_tokens` (a számolt érték), `finish_reason`. Ez a kontextus-használat mérése.
- **Hurok-detektálás:** K (3) egymást követő `finish_reason=length` kérés, vagy ismétlődő tool-hívás. Akció: a runner leállítása és resume. A kimenet-plafon emelésére nincs automatikus lépés, mert a keret már a kérés-számításban kimerül; ha a hurok a keret végéhez ér, a task a rework-körön keresztül kezelendő.
- **Stall-detektálás:** RUNNING állapot, de nincs új esemény N percig. Akció: leállítás és resume.
- **Automatikus helyreállítás:** task-onként legfeljebb `max_rework` review-kör, és legfeljebb 2 automatikus újraindítás review-timeout vagy stall miatt. A büdzsé kimerülése a kritikus eset.

### 3.5 Tervező (M4)

High-level tervből task-specifikáció és acceptance-teszt. A specifikációt Claude írja, a spec-review a reviewer-sorban történik, mielőtt a végrehajtás elindul. Kétértelmű specifikáció a kritikus kategóriába esik.

## 4. Mérföldkövek

| # | Tartalom | Elfogadási teszt |
|---|---|---|
| **M1** | Projekt-definíció, vezérlő, állapot-perzisztencia, sorrend, integrációs gate, kontextus-keret számítás (2.1), `LLM_CALL` naplózás, gondolkodási keret mérése | a TASK-002–005 pilot egyetlen parancsra végigfut; minden kérésnél `prompt_tokens + max_tokens <= 131072` teljesül |
| **M2** | Tartós review-sor, reviewer-folytatás, timeout-kezelés, automatikus újraindítás | reviewer-beszélgetés félbeszakítása után a projekt folytatódik, döntés nem vész el |
| **M3** | Hurok- és stall-detektálás, automatikus helyreállítás, büdzsé-kezelés | egy mock-hurok automatikusan helyreáll; a 2026-12-19-es inferencia-hurok emberi beavatkozás nélkül megoldódik |
| **M4** | Terv → task-specifikáció és acceptance-generálás, spec-review | egy 3 taskos projekt, csak egy plan-fájlból, végigfut |
| **M5** | Projekt-szintű teljes teszt, jelentés, mérés (idő, tokenek, körök, beavatkozások), mérési mód (`hidden_acceptance`) | a pilot és az M4-projekt automatikus riportja elkészül; mérési módban a rejtett teszt a futás alatt nem látszik |

**Sorrend:** M1 → M3 → M2 → M4 → M5.

## 5. Elfogadási kritériumok (a teljes rendszerre)

- Egy projekt-definícióból a rendszer emberi beavatkozás nélkül végigfut, vagy kritikus esetben strukturált jelentéssel megáll.
- Minden kérés teljesíti: `prompt_tokens + max_tokens <= 131072`.
- A projekt-szintű integrációs gate minden `DONE` taskra lefut, a regresszió automatikus reworkot indít.
- Mérési módban a rejtett teszt a futás alatt nem olvasható a modell számára.
- A nem kritikus emberi beavatkozások száma 0 a pilot és az M4-projekt futásában.

## 6. Kockázatok

- **Reviewer-áteresztőképesség:** a Desktop-alapú review szűk keresztmetszet lehet nagy projektnél. A batch-elés és a sor-alapú feldolgozás enyhíti.
- **Modell-minőség:** a mai négy taskon 13 major finding volt. A rework-határ emelése a valós futásokon alapul.
- **Gondolkodás és nagy kimenet:** nem mért viselkedés, M1-ben kell mérni.
- **Kézi MCP-konfiguráció:** projektenként egyszeri lépés. Több párhuzamos projekt esetén korlátozó lehet.

## 7. Nyitott kérdések

1. A gondolkodási keret viselkedése nagy kimenetnél (M1 mérés).
2. A szerver tokenizáló végpontja elérhető-e, pontosabb `prompt_tokens` becsléshez (M1 ellenőrzés).


---

## 5. Megvalósítási állapot (2026-12-23)

| Terv | Megvalósítás | Dokumentáció |
|---|---|---|
| 2.1 kontextuskeret (`prompt + max_tokens <= 131072`, dinamikus kimenet, 32768 plafon) | kész, tesztelt, valódi futásban nem mért | D-047, `OPEN_ITEMS.md` O5–O6 |
| 2.2 acceptance: látható alapértelmezés, rejtés csak mérési módban | a fájlnevek task-onként kész; a mérési mód nincs implementálva | D-049, O4 |
| 2.3 factory MCP egy munkafához | kész, a Desktop-konfiguráció egyszeri kézi lépés | D-052, O8 |
| 3.1 projekt-definíció | kész, JSON (nem YAML), `workspace_keep` mezővel | D-050, D-051 |
| 3.2 vezérlő: állapot, sorrend, integrációs gate, checkpoint, archívum | kész; az integrációs gate a munkafa teljes suite-ján fut | D-050, `orchestrator_run.py` |
| 3.3 tartós reviewer-sor | nincs; a review a beszélgetésben, kézzel adott `submit_review` (M2) | D-046, O1 |
| 3.4 felügyelő: `LLM_CALL`, hurok- és stall-detektálás | nincs (M3); a megosztott szerverre backoff van (D-048) | O2 |
| 3.5 tervező (terv → spec, acceptance-generálás) | nincs (M4) | — |

### Ami a pilot alatt bővítette a tervet

- Megszakított, élő próbálkozás felvétele újraindításkor (reattach, D-053).
- Munkafa-tisztítás friss projekt indulásakor (D-051), mert a fő repóból örökölt fájlok elrontották a gate-et.
- A folytatás a szennyezett munkafán is működik (a tisztasági ellenőrzés a visszaállítás után fut).
- A projekt-definíció JSON-ban marad (a stdlib-only elv, D-050).
