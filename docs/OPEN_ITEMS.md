# Nyitott pontok és ellenőrizetlen részek

Ebben a környezetben (konténer, felhasználó nélkül) nem lehetett végrehajtani az alábbi
fázisokat. Ezek nem hibásak, hanem a felhasználó gépén, jelenlétében futtatandók.

| ID | Terv szerinti fázis | Miért nem ellenőrizhető itt | Mit kell tenni a felhasználó gépén |
|---|---|---|---|
| P0 | Desktop Commander képességellenőrzés (tartós folyamat, `read_process_output` viselkedése, timeout) | A DC a felhasználó gépén fut, nem a konténerben | Indítsa a `python -m local_agent.runner --repo ~/agentic-dev-poc` parancsot DC-n keresztül, és figyelje, hogyan jön vissza az stdout |
| P3 | Claude aktív turnön belüli review-ciklusa (polling a `read_process_output`-tal) | Valódi Claude-példány és DC kell hozzá | Ez a fő, még nem igazolt állítás: a turn alatt a poll-hívások elég gyorsan és elég sokszor futnak-e. Mérje a hívásszámot és a kontextusméretet |
| P4 | Valódi helyi LLM-backend (pl. llama.cpp, vLLM, LM Studio) | Nincs elérhető helyi modell a konténerben | Indítson localhost OpenAI-kompatibilis szervert, majd `--backend openai --base-url ... --model ...`. A tool-loop viselkedését (különösen a `finish` hívás megbízhatóságát) modellfüggően kell értékelni |
| P5 | Megszakítás-és-folytatás kísérlet (Claude Desktop bezárása közben) | Csak a felhasználó gépén, az alkalmazás életciklusával mérhető | Futás közben állítsa le a folyamatot (Ctrl+C), majd indítsa újra ugyanazzal a paranccsal. A runner a `WAITING_FOR_REVIEW` vagy `REWORK_REQUESTED` állapotból folytat (D-012) |
| P6 | Desktop Commander shell-jogosultság szűkítése | A DC konfigurációja a gépen van | A terv 9.3 szerint korlátozza a shellt a repo könyvtárra. Ez a D-015 digest-ellenőrzés megelőző párja |

## Ismert, nem tesztelt viselkedés

- A valódi LLM tool-hívásai eltérhetnek a szkriptelt válaszoktól (pl. hibás JSON
  argumentum, hiányzó `finish`). A backend ezeket hibaüzenetként visszaadja a modellnek,
  de a viselkedés modellfüggő.
- Részleges `claude_review.json` írás esetén a runner `REVIEW_REJECTED` eseményt ad, és
  vár. Ha a reviewer nem atomikusan ír, a napló több ilyen eseményt is tartalmazhat.
- Windows-on nem tesztelve; a PoC Linuxon (Ubuntu) készült.

## Hogyan indítsa el a felhasználó gépén

```bash
unzip agentic-dev-poc.zip -d ~/
cd ~/agentic-dev-poc
python3 -m venv .venv && source .venv/bin/activate && pip install pytest
python -m pytest local_agent/tests -q       # 73 zöld teszt várható
python -m local_agent.runner --repo . --backend mock   # reviewer nélkül BLOCKED (timeout) várható
```


## Frissítés – P0 lezárva
A P0 (Desktop Commander képességellenőrzés) elvégezve. Eredmény, megfigyelések és a takarítási parancsok: `PHASE0_REPORT.md`. A P0 sorában szereplő feladat teljesült; a P3-hoz kapcsolódó két kérdés (hosszú timeout-os várakozás, polling-költség) nyitva maradt.


## Frissítés – P3 mérés elvégezve
A P3 mérés lefutott: a teljes review-ciklus Desktop Commanderen keresztül, valódi reviewer-döntésekkel, `DONE` eredménnyel. A részletek és a számok: `P3_REPORT.md`.
Még nyitott: a tokenköltség pontos mérése, a hosszú (több rework körös) futás költsége, a valódi LLM (P4), a megszakítás (P5) és a shell-szűkítés (P6).


## Frissítés – P4 lefutott
A valódi helyi LLM (`qwen4-35b-a3b-balanced`, localhost) végigment a teljes ciklust, `DONE` eredménnyel, rework nélkül. A részletek: `P4_REPORT.md`. Nyitva: a hibás-javítás (rework) kör valódi modellel, a lépésszám-naplózás (D-029), az acceptance-tesztek láthatósága (D-027), és a nehezebb feladatok.

## Frissítés – TASK-005 és lépéslimit (tesztlefedettség-ellenőrzés)
- **Új nyitott pont – `max_steps` nem állítható:** az `OpenAICompatibleBackend` alapértéke 15, és a `build_backend` nem adja át CLI-ről. A TASK-005 első próbálkozása ezen bukott el (`no finish call within 15 steps`), miközben a kód helyes volt. Döntendő: CLI-opció (`--max-steps`), és az, hogy a lépésszám-limit a finish-hiányt vagy a valódi hibát jelezze.
- **Új nyitott pont – reviewer tesztellenőrzés:** D-037 szerint a reviewer ellenőrzi a modell saját tesztjeinek lefedettségét és elvárásait. A TASK-005 futásban ez egy hibás elvárást talált (lásd `FUNCTIONAL_REWORK_ATTEMPTS.md`).
- **Még nyitott:** a funkcionális rework-kör valódi modellel; a TASK-005 újrafuttatása a lépéslimit javítása után.

## Frissítés – lépéslimit lezárva, funkcionális rework igazolva (TASK-005)
- **Lezárva – `max_steps` nem állítható:** D-038 szerint a `--max-steps` CLI-opció elkészült. A TASK-005 második futása 40 lépés limittel lefutott (19 lépés használatával).
- **Lezárva – funkcionális rework valódi modellel:** a TASK-005 első körben funkcionális (teljesítmény) hibát adott, a reviewer `CHANGES_REQUESTED`-del visszaküldte, a második körben a modell javított, és `DONE` lett. Részletek: `FUNCTIONAL_REWORK_ATTEMPTS.md`.
- **Lezárva – reviewer tesztellenőrzés (D-037):** a TASK-005 futásban a reviewer két teljesítmény-tesztet talált, amelyek a modell saját suite-jában bukták, és a riport egy mérés nélküli állítását is megjelölte.
- **Új nyitott pont – reviewer határidő:** a TASK-005 első körének döntése 45 perccel a befejezés után érkezett. Javasolt szabály: a reviewer a bizonyíték ellenőrzése után azonnal írja ki a döntést (D-031 tanulsága ismét érvényes).
- **Új nyitott pont – harness módosítások commitálása:** a `runner.py` és a `test_backend.py` változásai a fő repóban még commitolatlanok.

## Állapot-szinkron (2026-12-17)
- **P0 – lezárva** (`PHASE0_REPORT.md`). **P3 – lezárva** (`P3_REPORT.md`). **P4 – lezárva** (`P4_REPORT.md`, és a TASK-002–005 futások).
- **P5 – nyitott:** a valódi megszakítási kísérlet a felhasználó gépén, futás közben Ctrl+C, majd újraindítás.
- **P6 – részben lezárva:**
  - Repo-oldal kész: a host-sandbox csak `--allow-host-sandbox`-szal indítható (D-039). A modell eszközei között nincs shell.
  - Konfigurációs oldal nyitott, döntésre vár: a DC `allowedDirectories` jelenleg a teljes `Munka/hobby` mappát és két külső mountot tartalmazza. A szűkítés (például csak `agentic-dev-poc`) elvágná más projektek (ASR, stb.) DC-hozzáférését. Lehetőségek: (a) jelenlegi állapot marad, (b) a repón kívüli projektek külön kezelése, (c) a szűkítés csak a PoC futásaira, ideiglenesen.
- **Tesztszám:** a `local_agent/tests` suite jelenleg 114 teszt, a fenti "73 zöld teszt várható" szöveg elavult.

## P6 – lezárva (2026-12-17)
- **Döntés:** a Desktop Commander `allowedDirectories` beállítása marad a jelenlegi (a teljes `Munka/hobby` mappa és a két külső mount). A szűkítés elvágná más projektek (például az ASR) DC-hozzáférését, ezért nem történik meg.
- **Repo-oldal:** a host-sandbox csak `--allow-host-sandbox`-szal indítható (D-039). A modellnek nincs shell-hozzáférése.
- **Kockázat, amit elfogadtunk:** a DC-shell a teljes hobbi mappát eléri, így egy elszabadult parancs ott bármit módosíthat. A PoC futások ettől nem függenek, mert a modell kódja docker sandboxban fut.

## P5 – próbafutás (2026-12-17, mock backend, SIGINT)
- **Klón:** `agentic-dev-poc-p5` (commit `37a2bde`). **Backend:** mock (determinisztikus, a folytatás mechanizmusa backend-független).
- **Igazolt:** megszakítás `WAITING_FOR_REVIEW` állapotban (SIGINT, a Ctrl+C megfelelője), állapot a megszakítás után `WAITING_FOR_REVIEW`, az újraindítás ugyanazzal a paranccsal a `WAITING_FOR_REVIEW` eseményt `resumed: true` jelöléssel, `event_id` 5-tel folytatja. Ezután a CHANGES_REQUESTED → REWORK → APPROVED → DONE végigfut (`event_id` 5–11).
- **Még nyitott:** a valódi P5 a Claude Desktop bezárásával (a DC-ből indított runner túléli-e az alkalmazás bezárását), és a `RUNNING` állapotban történő megszakítás a valódi modellel (a `REWORK_REQUESTED` állapot átmeneti, gyakorlatban a RUNNING állapot a releváns).

## P5 – valódi futás a felhasználó gépén (2026-12-17, mock backend, Ctrl+C)
- **Klón:** `agentic-dev-poc-p5`. Futás: `poc-20261214-001`, TASK-001.
- **Igazolt:**
  - Ctrl+C `WAITING_FOR_REVIEW` állapotban (event 4): a folyamat leállt, az állapot megmaradt.
  - Első újraindítás (event 5): `WAITING_FOR_REVIEW`, `resumed: true`, a feladat nem indult újra. A review-fájl még nem volt kész, és ebben a futásban nem jött további esemény, a folyamat a várakozás alatt leállt (ok nem ismert, valószínűleg második megszakítás).
  - Második újraindítás (event 6): `WAITING_FOR_REVIEW`, `resumed: true`, majd a meglévő `CHANGES_REQUESTED` review feldolgozódott (7), rework (8), második kör (9), újra várakozás (10), `APPROVED` (11), `RUN_COMPLETED` `DONE` (12).
- **Megfigyelés:** a Ctrl+C után a `KeyboardInterrupt` traceback jelenik meg. Az állapot ettől nem sérül, de a kimenet zavaró. Kezelése javasolt.
- **Még nyitott:** a Claude Desktop bezárásának hatása a DC-ből indított runnerre, és a megszakítás `RUNNING` állapotban a valódi modellel.

## P5 – Claude Desktop bezárásának hatása (2026-12-18, mock backend)
- **Klón:** `agentic-dev-poc-p5d`. Futás: `poc-20261214-001`, TASK-001.
- **Eredmény:** a runner, amelyet a Desktop Commanderen keresztül indítottunk, a `WAITING_FOR_REVIEW` állapotban (event 4) megszűnt a Claude Desktop teljes kilépésekor. A folyamat már nem futott, és nem írt hibasort a logba. Az állapot épen maradt (`WAITING_FOR_REVIEW`, `last_event_id: 4`).
- **Nem igazolt:** a halál oka (SIGHUP/SIGTERM a kilépéskor, vagy megszakadt stdout-pipe). A tesztből csak a tény ismert, az ok nem.
- **Folytatás:** a runner terminálból, ugyanazzal a paranccsal indítva folytatódott: `WAITING_FOR_REVIEW` (event 5, `resumed: true`), a review feldolgozása (6), rework (7), második kör (8), várakozás (9), `APPROVED` (10), `RUN_COMPLETED` `DONE` (11).
- **Következtetés:** a DC-ből indított hosszú futás nem éli túl az alkalmazás kilépését. A folytathatóság mechanizmusa viszont működik. Ha futás közben kell kilépni, a runnert alkalmazástól független folyamatként kell indítani. Ennek a javaslatnak a tesztje még nyitott.

## P5 – lezárás (2026-12-18)
- **Claude Desktop kilépés:** lezárva D-040 szerint. A Claude Desktop a futás teljes ideje alatt nyitva marad, a setsid-os javítás nem szükséges.
- **Még nyitott P5-rész:** a megszakítás `RUNNING` állapotban a valódi modellel (hosszú LLM-futás közben). Ehhez nincs szükség az alkalmazás kilépésére, csak egy Ctrl+C a folyamat közben.

## P5 – megszakítás RUNNING állapotban, valódi modellel (2026-12-18)
- **Klón:** `agentic-dev-poc-run`. Backend: `qwen4-35b-a3b-balanced` (localhost). Feladat: TASK-001.
- **Megszakítás:** SIGINT kb. 15 másodperccel az első LLM-kör indítása után (`RUNNING`, `event_id` 2 volt az utolsó). Az állapot `RUNNING` maradt.
- **Félbehagyott munkafa:** a megszakítás után a munkafában már voltak részleges változtatások: `src/text_utils.py` módosítva, `tests/test_text_utils.py` létrehozva. Ez a valódi modell írásának nyoma volt.
- **Folytatás:** `TASK_STARTED` `resumed: true` (3), a kör lefutott, `TASK_COMPLETED` (4, `llm_steps` 4, `test_exit_code` 0), `WAITING_FOR_REVIEW` (5). A review `APPROVED` (6), `RUN_COMPLETED` `DONE` (7).
- **Eredmény:** a folytatott kör a félbehagyott munkafára épülve helyes kódot adott, az acceptance-tesztek 8/8, a teljes suite 14/14 zöld.
- **Megfigyelések:**
  1. A `RUNNING` állapotból való folytatás nem állítja vissza a munkafát az alapállapotra (`_prepare_attempt`, `RUNNING` ág: egyből `_attempt()`). Ez most jó eredményt adott, mert a modell felülírta a részleges írásait. Ha a félbehagyott kör olyan fájlt hagyott, amelyet az újrapróbálkozás nem ír felül, az a fájl a végső állapotban is megmaradna. A `scope_violations` ellenőrzés az alapállapothoz képest nézi a változásokat, ezért a fölösleges fájlokat részben fogná, de ezt nem teszteltük.
  2. A folytatott kör nem vitte át a beszélgetés-állapotot (a modell üzenetei elvesztek), csak a munkafa maradt.
  3. A riport összegzése "full suite passes (6 passed)" állítást tartalmaz, a valós futás 14 tesztet mutatott. A riport szövege és a tesztszám nincs összhangban.
- **Döntendő:** a `RUNNING` állapotból folytatott kör előtt a munkafát vissza kell-e állítani az alapállapotra (például `git checkout -- .` és az új fájlok törlése az `allowed_paths`-on belül). Ez változtatná a folytatás jelenlegi viselkedését. Nem végeztem el.
- **P5 állapota:** lezárva, kivéve a fenti döntést (munkafa-visszaállítás RUNNING folytatásnál).

## D-041 – munkafa-visszaállítás RUNNING folytatásnál, valódi modellel (2026-12-18)
- **Klón:** `agentic-dev-poc-run2` (commit `1c152bc`). Backend: `qwen4-35b-a3b-balanced`. Feladat: TASK-001.
- **Megszakítás:** SIGINT kb. 15 másodperccel a kör indítása után. Az állapot `RUNNING`, `attempt_base_tree` mentve. A munkafában részleges változtatás volt: `M src/text_utils.py`, `?? tests/test_text_utils.py`.
- **Folytatás:** `TASK_STARTED` `resumed: true`, `workspace_reset: ["src/text_utils.py", "tests/test_text_utils.py"]`. A visszaállítás a módosított és az új fájlt is visszaadta. A kör tiszta munkafából indult.
- **Eredmény:** `TASK_COMPLETED` (`llm_steps` 5, `test_exit_code` 0, `scope_violations` üres), `APPROVED` (`run2-r1-001`), `RUN_COMPLETED` `DONE`. Acceptance 8/8, teljes suite 14/14.
- **Megfigyelés:** a riport ismét "6 passed" összegzést írt, a valós szám 14. A modell összegzésének tesztszáma nem megbízható.
- **Tesztek:** a teljes `local_agent/tests` suite 119/119 zöld.
- **Állapot:** a munkafa-visszaállítás kérdése lezárva (D-041). A P5 minden nyitott pontja lezárva.
