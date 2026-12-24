# Döntési napló (Decision log)

Minden jelentős döntés itt van rögzítve, ADR-szerű formában. Az autonóm munka során
a felhasználó nem volt jelen, ezért minden döntés úgy lett meghozva, hogy a lehető
legbiztonságosabb opciót válasszam, és a nem végrehajtható részeket explicit nyitva
hagyjam (lásd `OPEN_ITEMS.md`).

Státusz: **Elfogadva** (Accepted), **Módosítva** (Amended), **Elvetve** (Rejected).

---

## D-001 – Munkaterület és átadás
**Státusz:** Elfogadva
**Döntés:** A projekt a konténerben épül, teljes tesztelés után `agentic-dev-poc.zip`
formában kerül átadásra. A felhasználó gépére (helyi útvonal) nem írtam.
**Indok:** A felhasználó nem volt a gép előtt; a home könyvtárba való írás és a
Claude Desktop / Desktop Commander oldali tesztelés (P0, P3, P5) a gépen futna, ezt
csak a felhasználó jelenlétében érdemes elindítani. A zip-átadás visszafordítható és
nem módosít meglévő adatot.
**Következmény:** A P0/P3/P5 fázisok nincsenek végrehajtva (lásd `OPEN_ITEMS.md`).

## D-002 – Tesztkönyvtárak szétválasztása
**Státusz:** Elfogadva (a tervhez képest módosítva)
**Döntés:** A harness saját tesztjei `local_agent/tests/` alatt vannak. A `tests/`
könyvtár kizárólag a feladat (TASK-001) tesztjeit tartalmazza.
**Indok:** A runner a `python -m pytest -q` paranccsal futtatja a feladat tesztjeit.
Ha a harness tesztjei is a `tests/` alatt lennének, a runner rekurzívan futtatná az
e2e-tesztet, ami egy újabb runnert indítana. A `pyproject.toml` `testpaths = ["tests"]`
beállítása ezt kizárja.

## D-003 – Állapotkiosztás: DONE csak reviewer-jóváhagyás után
**Státusz:** Elfogadva
**Döntés:** A `DONE` állapotot kizárólag a runner állítja be, és csak akkor, ha a
`claude_review.json` érvényes `APPROVED` döntést tartalmaz. A helyi agent nem
deklarálhatja a feladatot késznek. A reviewer nem ír sem `state.json`-t, sem
`events.jsonl`-t.
**Indok:** A terv 7.1 és 7.4 pontja szerint a végső elfogadás a reviewer dolga, az
állapotfájlok írása pedig a runnerhez tartozik. Így egyetlen szereplő írja a
állapotot, és a döntés egyértelműen auditálható.
**Tesztelve:** `test_forbidden_transitions`, `test_changes_then_approved_completes_the_run`.

## D-004 – Review-séma: `iteration` és egyedi `review_id`
**Státusz:** Elfogadva (bővítve a tervhez képest)
**Döntés:** A review objektum kötelező mezője az `iteration` (az elbírált próbálkozás
sorszáma). Egy `review_id` egy futáson belül csak egyszer használható. Újrahasználás
esetén `REVIEW_REJECTED` esemény keletkezik.
**Indok:** Nélküle egy régi (már feldolgozott vagy korábbi iterációhoz tartozó)
review-fájl újra feldolgozhatóvá válna, és a runner rossz körben fogadhatna el
döntést. Az `iteration` mező ezt kizárja.
**Tesztelve:** `test_review_for_wrong_iteration_is_rejected`, `test_reused_review_id_is_reported`.

## D-005 – Egy feladat egy futás
**Státusz:** Elfogadva
**Döntés:** Egy futás (`run_id`) pontosan egy feladatot (`task_id`) dolgoz fel. A
`current_task.json` egy feladatot ír le.
**Indok:** A terv 16. pontja szerint a PoC egy kis feladatra fókuszál. Több feladat
támogatása szükségtelen komplexitás lenne, és a `DONE` szemantikáját bonyolítaná.

## D-006 – Scope-szabályok: engedélyezett és védett útvonalak
**Státusz:** Elfogadva
**Döntés:** A `current_task.json` `allowed_paths` listája határozza meg, mely fájlokat
írhat az agent. A védett halmaz (`FORBIDDEN_PATHS`): `.agent/`, `.git/`, `local_agent/`,
`tests/test_acceptance.py`. A szabályt két helyen érvényesítjük: a backend
eszközrétegében (`write_allowed_file`) és a runner utólagos ellenőrzésében
(`scope_violations`, git-status alapon).
**Indok:** Védelem a mélységben (defense in depth). A tool-réteg akadályozza a
tiltott írást, a runner pedig a kikerült változásokat utólag is látja.

## D-007 – `.agent/` runtime fájlok git-ignore-olása
**Státusz:** Elfogadva
**Döntés:** A `.agent/*` futásidejű fájljai git-ignore-oltak. Kivétel: `current_task.json`
és `README.md` (követve).
**Indok:** A review-diff tiszta maradjon: a state, az események és a jelentések ne
jelenjenek meg változásként. A következmény: a git-alapú scope-ellenőrzés nem látja
ezeket, ezért a D-015 külön digest-ellenőrzést vezet be.

## D-008 – Backendek
**Státusz:** Elfogadva (bővítve)
**Döntés:**
- `MockBackend`: determinisztikus. Az első próbálkozás szándékosan ASCII-only
  implementációt ad, így a teszt-acceptance buk és a review-kör valóban lefut. A rework
  (feedback jelen van) már Unicode-kompatibilis.
- `OpenAICompatibleBackend`: tool-calling ciklus OpenAI-kompatibilis `/chat/completions`
  végponthoz. **Csak localhost** (`localhost`, `127.0.0.1`, `::1`) fogadható el; más
  host konstruktorhívásnál `BackendError`.
- Az API-kulcs opcionális, környezeti változóból (`LOCAL_LLM_API_KEY`) jön; nincs kódba
  írt titok.
**Indok:** A helyi LLM-endpoint kizárólag a gépen élhet, így a kód és az adat nem
hagyhatja el a gépet. A tool-loopot tesztjeink egy lokális, szkriptelt HTTP-szerverrel
teszteljük, valódi modellel nem.

## D-009 – Függőségek
**Státusz:** Elfogadva
**Döntés:** Csak a Python standard könyvtár. Fejlesztési függőség: `pytest`.
**Indok:** Minimalizált supply-chain kockázat és könnyű telepítés (Jupyter/Ubuntu környezet).

## D-010 – Limitek (a terv alapértékei)
**Státusz:** Elfogadva
**Döntés:** `max_rework_iterations = 3` (így legfeljebb 4 próbálkozás), review-timeout
600 s, poll-intervallum 1 s, teszt-timeout 120 s.
**Indok:** A terv 13. pontjában szereplő alapértékek.

## D-011 – Reviewer az automatizált tesztekben
**Státusz:** Elfogadva (korlátozással)
**Döntés:** Az automatizált tesztekben a reviewert a `scripted_decision` szabályalapú
függvény helyettesíti. A **valódi** review-döntést Claude hozza.
**Korlát:** Az automatizált tesztek a protokollt, a fájlkezelést és az állapotgépet
igazolják, de nem igazolják, hogy egy valódi Claude-példány helyesen ítél. Ez a P3
fázis feladata.

## D-012 – Folytathatóság (resume)
**Státusz:** Elfogadva
**Döntés:** Megszakadt futás a `state.json` alapján folytatható:
- `WAITING_FOR_REVIEW`: nem fut újra a backend, csak a review-t várja a runner.
- `REWORK_REQUESTED`: a rework indul újra a mentett feedback-kel.
- `RUNNING`: a félbeszakadt próbálkozás újrafut.
Terminális állapot (`DONE`, `BLOCKED`, `FAILED`) nem folytatódik.
**Tesztelve:** `test_interrupted_waiting_run_resumes_without_rerunning_backend`,
`test_resume_from_rework_requested_reruns_backend_with_feedback`.

## D-013 – Piszkos munkafa indulásnál
**Státusz:** Elfogadva
**Döntés:** Ha az első indulás előtt a repository nem tiszta, a futás `FAILED`.
**Indok:** Különben a későbbi scope-ellenőrzés nem tudná megkülönböztetni a
felhasználó változásait az agentétől.

## D-014 – Érvénytelen review kezelése
**Státusz:** Elfogadva
**Döntés:** Érvénytelen review (hibás JSON, séma-hiba, rossz run/task/iteration) esetén
a runner `REVIEW_REJECTED` eseményt ír (egyszer minden különböző hibaüzenetre), és tovább
vár. Timeout esetén `REVIEW_TIMEOUT` + `BLOCKED`.
**Indok:** A reviewer írás közben részleges fájlt láthat; ezért egy hibás olvasás még
nem jelent végleges hibát.

## D-015 – Runtime-fájlok manipulációjának észlelése
**Státusz:** Elfogadva (a biztonsági átnézés után hozzáadva)
**Döntés:** A runner a backend futása előtt és után SHA-256 lenyomatot vesz a
`state.json`, `events.jsonl` és `claude_review.json` fájlokról. Ha bármelyik változik a
backend futása alatt, `RUNTIME_TAMPER` esemény, és a futás `BLOCKED` állapotba kerül.
Az állapotátmenet `RUNNING -> BLOCKED` ezért bekerült az átmeneti táblába.
**Indok:** Az `.agent/` git-ignore-olt (D-007), ezért a git-alapú scope-ellenőrzés nem
látja, ha az agent a reviewer fájlját írja. Enélkül egy agent önmagát hagyhatná jóvá.
**Tesztelve:** `test_agent_writing_review_file_blocks_the_run`.
**Nyitott kockázat:** Ha egy jövőbeli agent (pl. Desktop Commander shell) közvetlenül
ír a fájlrendszerbe, a digest-ellenőrzés utólagos, nem megelőző. A megelőzéshez a
shell-jogosultságot szűkíteni kell (terv 9.3). Lásd `REVIEW.md`.

## D-016 – Stdout-eseményprotokoll
**Státusz:** Elfogadva
**Döntés:** Minden esemény egy sorban, `@@AGENT_EVENT ` előtaggal, JSON-ként kerül a
stdout-ra. Az emberi naplózás a `.agent/logs/runner.log` fájlba megy, nem a stdoutra.
**Indok:** Egy külső olvasó (Desktop Commander `read_process_output`) ezt szűrés nélkül
tudja feldolgozni.

## D-017 – Eseménynapló
**Státusz:** Elfogadva
**Döntés:** Az `events.jsonl` append-only; minden hozzáfűzés előtt a teljes fájlt
beolvassa a következő `event_id` meghatározásához, majd `fsync`-kel ír.
**Korlát:** O(n) minden eseménynél. PoC méretben (tíz-húsz esemény) elhanyagolható;
nagyobb futásnál számlálót kellene perzisztálni.

## D-018 – Független evidence-eszköz
**Státusz:** Elfogadva
**Döntés:** A `local_agent.evidence` CLI összegyűjti a reviewer számára a tényleges
állapotot: változott fájlok, scope-sértések, `git diff --check`, acceptance- és
teljes teszteredmény, diff. Nem hoz döntést; a döntés a revieweré.
**Indok:** A reviewer ne a helyi agent jelentésére támaszkodjon.

## D-019 – Review-fájl írása
**Státusz:** Elfogadva
**Döntés:** A reviewer lehetőleg atomikusan írja a `claude_review.json`-t (ideiglenes
fájl + átnevezés). Ha ez nem lehetséges, a runner a részleges olvasást a D-014 szerint
kezeli.

---

## Elvetett alternatívák
- **Külön Python Controller a körforgáshoz** – elvetve, mert a terv szerint a PoC célja
  éppen az volt, hogy ezt ne igényelje.
- **Megosztott állapot DB-ben** – elvetve; a fájlalapú állapot átlátható és egyszerűen
  ellenőrizhető a PoC-ban.
- **Felhő-LLM a helyi agentnek** – elvetve (D-008, localhost-only).

---

## D-020 – Fájleszközök és a repo elhelyezése
**Státusz:** Elfogadva (Phase 0 felfedezés)
**Döntés:** A PoC repónak a Desktop Commander fájleszközeinek engedélyezett mappáján belül kell lennie (`<munkakönyvtár>` alatt). A `/tmp` alatti repo nem olvasható/írható a reviewer fájleszközeivel.
**Indok:** Phase 0, F-P0-2. A reviewer-oldali `read_file` és `write_file` ellenőrzött könyvtárakra korlátozott.

## D-021 – Eseményolvasás a reviewer oldalán
**Státusz:** Elfogadva (Phase 0 felfedezés)
**Döntés:** A reviewer az eseményeket `event_id` szerint deduplikálja. A `read_process_output` olvasási pozícióját nem használja állapotként.
**Indok:** Phase 0, F-P0-1. Az `offset=0` olvasás újra visszaadta a start kimenetében már látott eseményeket.

## D-022 – Phase 0 gyakorlati futtatása
**Státusz:** Elfogadva
**Döntés:** A Phase 0 ellenőrzéseit egy klónon végeztem (`agentic-dev-poc-dc0`), a munkapéldány érintetlen maradt. A reviewer szerepét ez a munkamenet töltötte be, valódi döntésekkel (nem szabályalapú szimulációval). Az ellenőrzések részletei: `PHASE0_REPORT.md`.
**Következmény:** A P3 első valós próbálkozása megtörtént, de a polling-költség és a hosszú timeout-os várakozás még nincs mérve.

---

## D-023 – Az események forrása: events.jsonl
**Státusz:** Elfogadva (P3 mérés alapján)
**Döntés:** A reviewer az állapotot és az eseményeket az `events.jsonl`-ből olvassa. A DC-stream csak értesítés arra, hogy érdemes olvasni.
**Indok:** P3, F-P3-2. Egy inkrementális DC-olvasás kihagyott egy eseményt (`REVIEW_RECEIVED`), miközben a napló teljes volt.

## D-024 – Várakozás blokkoló olvasással
**Státusz:** Elfogadva (P3 mérés alapján)
**Döntés:** A reviewer a várt eseményre `read_process_output` hívással vár hosszú `timeout_ms`-sel. Ha a várt esemény nincs a visszakapott sorok között, ciklust ír.
**Indok:** P3, mérés 1 és F-P3-1. Új kimenetre a DC korán visszatér (18 s a 120 s-ből).

## D-025 – Evidence-first reviewer-munkamenet
**Státusz:** Elfogadva (P3 mérés alapján)
**Döntés:** A reviewer először az evidence-t olvassa, és a diff alapján dönt. A forrásfájlokat csak akkor olvassa külön, ha a diff nem elég.
**Indok:** P3 mérés 2: az evidence tartalmazza a diffet, így a kör 3 DC-hívásra szűkíthető. A 2. körben a külön olvasások 2 hívást adtak és ~1,1 KB kimenetet.

---

## D-026 – LLM-paraméterek (P4)
**Státusz:** Elfogadva (commit `c7930b8`)
**Döntés:** Az OpenAI-kompatibilis adapter három új beállítást kap: `--llm-timeout` (alapértelmezés 300 s, a P4 futásban 500 s), `--max-tokens` (alapértelmezés 4096, kérésenkénti generálási keret) és `--api-key-env` (alapértelmezés `LOCAL_LLM_API_KEY`). A kulcs csak környezeti változóból jön, kódba nem kerül.
**Indok:** A helyi endpoint lassú lehet, és egy gondolkodó modell korlátlanul generálhat. A 300 s-os alapérték és a korlátlan generálás nem felelt meg. A P4 futás ezt igazolta: 7 perces próbálkozás, sikeres befejezés.
**Tesztelve:** `test_openai_backend_sends_configured_key_and_token_budget`, `test_openai_backend_sends_no_auth_header_without_key`, `test_build_backend_passes_llm_options`.

## D-027 – Acceptance-tesztek láthatósága az agent számára
**Státusz:** Lezárva (commit `67ab03c`)
**Probléma:** Az agent olvashatta a `tests/test_acceptance.py`-t, így az eredmény torzulhatott (tesztre tanítás).
**Megvalósítás:** A `workspace.AGENT_HIDDEN_PATHS` listán lévő fájl a backend eszközeiben rejtett: a `list_files` nem listázza, a `read_file` hibát ad, a `run_tests` a pytestet `--ignore`-ral futtatja. A runner review-futása (`_attempt`, `evidence`) továbbra is teljes suite-ot futtat, így a reviewer látja az acceptance-eredményt.
**Tesztelve:** `test_hidden_acceptance_file_is_invisible_unreadable_and_not_run_for_the_agent`, `test_is_hidden_from_agent_normalizes_paths`; valódi futás (`agentic-dev-poc-p6`): DONE. Az eszközhívások nincsenek naplózva, ezért a rejtés valódi modellnél közvetlenül nem igazolt; a modell tesztjei a `task.md` példáit használják, erre van közvetett jel, bizonyíték nincs.
**Korlát (fontos):** Ez *véletlen* hozzáférést akadályoz meg, nem támadót. A `run_tests` tetszőleges Python-kódot futtat (R2), így egy szándékos agent a teszt-kódjában beolvashatja a fájlt. Ez a PoC fenyegetésmodelljén belül elfogadott, és a futtatási környezet elkülönítésével kezelendő.


## D-028 – Hosszú várakozás a Desktop Commanderben
**Státusz:** Elfogadva (P3 és P4 megfigyelés)
**Döntés:** A blokkoló `read_process_output` hívásokat legfeljebb ~230 s-os részekben kell kérni. A DC tool-hívás ~4 perc után időtúllépéssel tér vissza, a magasabb `timeout_ms` ettől függetlenül nem működik.
**Következmény:** Hosszú LLM-lépésnél a reviewer ciklust ír, és közben a naplóból ellenőriz.

## D-029 – A lépésszám és a backend-időtartam perzisztálása
**Státusz:** Lezárva (commit `67ab03c`)
**Probléma:** A backend visszaadta a `steps` értékét, de a runner nem mentette el.
**Megvalósítás:** A `_attempt` méri a backend futásának idejét (`backend_duration_s`), és a `llm_steps`-t a `local_report.json`-ba és a `TASK_COMPLETED` eseménybe írja. A mock backend nem ad lépésszámot, ott `null` szerepel.
**Tesztelve:** `test_llm_steps_and_backend_duration_are_persisted`; valódi futás (`agentic-dev-poc-p6`): `llm_steps: 5`, `backend_duration_s: 33.54`, mindkét helyen egyezően.


---

## D-030 – Rework-minősítés tesztlefedettséggel (P4b)
**Státusz:** Elfogadva
**Döntés:** A valódi rework-kört kiváltó észrevétel lehet tesztlefedettségi hiány is (minor besorolással), ha a funkcionális hiba nem áll fenn. Ezt a jegyzőkönyv külön jelöli.
**Indok:** A P4 első próbálkozása funkcionálisan helyes volt, így rework-hoz más alap nem volt. A specifikációból következő lefedettségi hiány valódi, ellenőrizhető észrevétel, és a visszacsatolási ciklust tesztelhetővé teszi.
**Korlát:** Ez nem helyettesíti a funkcionális hiba → javítás mérését (ahhoz olyan feladat kell, ahol a modell tévedni fog).
**Dokumentáció:** `P4B_REWORK_REPORT.md`.

---

## D-031 – Funkcionális rework-kísérletek és a reviewer-határidő
**Státusz:** Elfogadva (kísérleti eredmény, részletek: `FUNCTIONAL_REWORK_ATTEMPTS.md`)
**Döntés:** A funkcionális rework-kör valódi modellel ezen a feladatsoron nem aktiválódott: 3 csapdás feladat (TASK-002..004) mindegyikét a modell elsőre megoldotta. A rework-kört ezért nem igazoltuk, csak a mock- és a P4b (tesztlefedettségi) körrel mérhető.
**Eljárási hiba:** A TASK-003 reviewer-döntését a 3600 s-os review-timeout előtt nem írtam ki, így a futás `REVIEW_TIMEOUT` → `BLOCKED`. A mechanizmus a tervnek megfelelően működött. Tanulság: a reviewer a döntést azonnal kiírja a bizonyíték ellenőrzése után, ne később.
**Következő lépés:** teljesítmény-követelményű feladat (mérhető küszöb, naiv megoldás elbukik), amellyel a funkcionális rework-kör megfigyelhető lehet.

---

## D-032 – Docker sandbox a tesztfuttatáshoz
**Státusz:** Elfogadva (commit: lásd `git log`)
**Döntés:** Minden tesztfuttatás (az agent `run_tests` eszköze, a runner kapuja és az evidence-eszköz) a `agentic-sandbox:py312` konténerben fut, alapértelmezetten (`--sandbox docker`). A `host` mód csak a harness saját tesztjeinél és explicit kérésre használható. A konténer: `--network none`, `--cap-drop ALL`, `no-new-privileges`, a felhasználó saját UID/GID-je (nem root), 1 GB memória, 256 processz, 2 CPU, tmpfs `/tmp`. A kép hiánya vagy a docker elérhetetlensége zárt módon hibát ad (fail-closed).
**Indok:** A `run_tests` a modell kódját futtatja (R2). A konténer hálózati és fájlrendszer-izolációt ad, amit a tool-réteg nem tudott.
**Elfogadott kockázat:** A `docker` csoport tagsága gyakorlatilag root-egyenértékű a gépen. A felhasználó ezt tudomásul vette.
**Tesztelve:** `test_sandbox_runs_tests_and_isolates_network_and_host_home` (a host LLM és az internet nem érhető el, a home nem látszik), valamint a teljes ciklus Dockerben (`test_full_review_cycle_ends_done[docker]`).

## D-033 – Rejtett acceptance-tesztek fizikai elrejtése futás közben
**Státusz:** Elfogadva (a D-027 megerősítése)
**Döntés:** Az implementációs próbálkozás alatt a konténerbe másolt munkapéldányból kimarad az `AGENT_HIDDEN_PATHS` (jelenleg `tests/test_acceptance.py`), tehát a modell kódja nem találja a fájlt a lemezen. A kapu-futtatás (runner `TASK_COMPLETED` és evidence) viszont a teljes suite-ot futtatja, a fájllal együtt.
**Korlát:** A kapu-futtatás idején a modell által írt teszt kódja még futhat a konténerben, és láthatja a rejtett fájlt. Ez szándékos, a reviewer eredményéhez szükséges, de a modell teszt-kódjának ilyen célú kihasználása nem zárható ki teljesen (R2). Ezt a teljes szétválasztás (a rejtett tesztek csak a kiértékelő konténerben) oldaná meg, ez a következő lépés.
**Tesztelve:** `test_acceptance_hidden_during_attempt_and_present_at_gate`.

---

## D-034 – Ingyenes felügyeleti csatorna: helyi MCP-szerver blokkoló eseményvárással
**Státusz:** Elfogadva (spike-eredmények alapján, `FACTORY_SPIKE_REPORT.md`)
**Döntés:** A Scheduled oldal ingyenes csomagon nem érhető el, ezért a reviewer-ébresztés egy helyi stdio MCP-szerveren keresztül történik. A `wait_for_event(cursor, wait_s)` eszköz blokkolva várja az új eseményeket, és a Claude-beszélgetésen belül a review azonnal kiadható. A `wait_s` legfeljebb 200 s (a kliens tool-limitje ~240 s). A szerver többszálú lesz, hogy egy várakozás ne blokkolja a többi eszközt.
**Indok:** A spike igazolta a korai visszatérést (39,5 s egy 40 s-os eseményre), és azt, hogy free csomagon a helyi MCP-szerver működik. A kapcsoló (`ccdScheduledTasksEnabled`) értéke az alkalmazás indulásakor `false`-ra áll, ezért a Scheduled útja nem használható.
**Következmény:** A factory csak nyitott Claude-beszélgetésben tud review-t adni, és az ébren lévő gépet igényli. A kontextus nem tartós: a folytatás a `PLAN.md`-ből és a `state.json`-ból történik.

---

## D-035 – A factory `submit_review` garanciái és az APPROVED-kapu
**Státusz:** Elfogadva (a tervet a felhasználó jóváhagyta)
**Döntés:** A `submit_review` csak akkor fogadja el a döntést, ha érvényes séma, az állapot `WAITING_FOR_REVIEW`, a `run_id`/`task_id`/`iteration` egyezik, a `review_id` új, és az adott iterációhoz volt `get_evidence` hívás. Az `APPROVED` csak zöld bizonyíték-kapuval (acceptance 0 hiba, teljes suite zöld, scope üres, diff-check tiszta) fogadható el.
**Állapot:** M2-ben implementálandó. M1 (factory_status, next_events, read_file) kész.

## D-036 – A factory szerver helye és a konfiguráció
**Státusz:** Elfogadva (a felhasználó engedélyezte a konfiguráció módosítását)
**Döntés:** A szerver a harness repóban van: `local_agent/factory_mcp.py`. A `factory-spike` bejegyzés a `claude_desktop_config.json`-ban lecserélendő `factory`-ra, ha M2 is kész és tesztelt. A várakozás felső határa 220 s (a kliens ~240 s-os limitje alatt; ezt az M3 integrációban ellenőrizni kell).
**Tesztelve (M1):** 18 teszt zöld, köztük a stdio-n keresztüli valódi folyamat.

---

## D-037 – A reviewer tesztlefedettség- és tesztellenőrzési kötelezettsége
**Státusz:** Elfogadva (kísérlettel alátámasztva: TASK-005, lásd `FUNCTIONAL_REWORK_ATTEMPTS.md`)
**Döntés:** A reviewer a modell által írt tesztekre két külön ellenőrzést végez, és a döntését ezekre alapozza.
1. **Lefedettség:** minden specifikációs pontnak van-e tesztje. Zárt halmazok (például `str.isspace()`) esetén a teljes elemszámot ellenőrizni kell, nem a példákat.
2. **Helyesség:** a modell tesztjeinek elvárt értékei megfelelnek-e a specifikációnak. A modell saját tesztje lehet rosszul számolt elvárással megírva.

Ha a modell saját tesztje elbukik, az sérti a task "a teljes suite zöld" feltételét. Ez `CHANGES_REQUESTED` finding-et indokol (major), akkor is, ha a megvalósítás helyes.
**Indok:** A helyi modell hajlamos kevés vagy nem átfogó tesztet írni. A TASK-005 futásban a megvalósítás funkcionálisan helyes volt és az acceptance-tesztek mind zöldek voltak, a modell 15 saját tesztje közül viszont egy hibás elvárást tartalmazott (egymásba ágyazott listák szintjeinek rossz számolása).
**Korlát:** Az ellenőrzés kézi, a reviewer végzi. Nem automatizált, és nem pótolja a mutációs tesztelést.
**Dokumentáció:** `FUNCTIONAL_REWORK_ATTEMPTS.md` (TASK-005 szakasz), `OPEN_ITEMS.md`.

---
## D-038 – A tool-loop lépéslimit CLI-ről állítható
**Státusz:** Elfogadva
**Döntés:** A `--max-steps` CLI-opció (alapértelmezés 15, minimum 1) átadja az értéket az `OpenAICompatibleBackend`-nek. A `build_backend` korábban nem adta át, így a limit mindig 15 volt.
**Indok:** A TASK-005 első próbálkozása `no finish call within 15 steps` hibával bukott, miközben a kód már helyes volt. A második futásban a modell 19 lépést használt, tehát a 15 túl szűk volt ehhez a feladathoz.
**Dokumentáció:** a `local_agent/runner.py` és a `local_agent/tests/test_backend.py` módosítása (a fő repóban, commitolatlan); a teljes `local_agent/tests` suite 113/113 zöld.

---

## D-039 – A host-sandbox csak explicit megerősítéssel
**Státusz:** Elfogadva
**Döntés:** A `--sandbox host` mód (a modell által írt tesztek futtatása a gépen, sandbox nélkül) csak az új `--allow-host-sandbox` kapcsolóval indítható. Enélkül a runner hibával, kóddal 2 leáll. Az alapértelmezés továbbra is a docker sandbox.
**Indok:** A P6 (shell-szűkítés) repo-oldali része. A lokális modellnek nincs shell-hozzáférése (eszközei: `list_files`, `read_file`, `write_file`, `run_tests`, `finish`), a `run_tests` docker-ben, hálózat nélkül fut. Az egyetlen út, amely a modell kódját a host gépen futtatja, a `host` mód volt, ezért ezt kellett gate-elni.
**Korlát:** A Desktop Commander `allowedDirectories` beállítása nem változott. A jelenlegi konfiguráció a teljes `Munka/hobby` mappát és két külső mountot tartalmaz, ami más projektek (például az ASR) működéséhez kell. Ennek szűkítése felhasználói döntés (lásd `OPEN_ITEMS.md`, P6).
**Dokumentáció:** `local_agent/runner.py`, `local_agent/tests/test_e2e.py` (a host-módú hívások megerősítéssel), `local_agent/tests/test_backend.py` (gate-teszt). A teljes suite 114/114 zöld.

---

## D-040 – A Claude Desktop a futás teljes idejére nyitva marad
**Státusz:** Elfogadva (felhasználói döntés, 2026-12-18)
**Döntés:** A runner Desktop Commanderen keresztül indítva a Claude Desktop nyitva maradása mellett fut. Az alkalmazás kilépésével járó megszakítás elfogadott korlát, nincs szükség alkalmazástól független (setsid/nohup) indítási módra.
**Indok:** A P5 mérése kimutatta, hogy a DC-ből indított runner megszűnik az alkalmazás kilépésekor. Az állapot ilyenkor is megmarad, és terminálból folytatható, de a futás nem fut tovább. A felhasználó szerint a folyamat alatt az alkalmazás nyitva maradhat.
**Következmény:** a `setsid`-os indítás tesztelése nem tervezett. Ha a munkamódod később változik, ezt a döntést újra kell nyitni.
**Dokumentáció:** `OPEN_ITEMS.md` (P5 szakasz).

---

## D-041 – A RUNNING folytatás visszaállítja a munkafát a kör kezdetére
**Státusz:** Elfogadva (felhasználói döntés, 2026-12-18)
**Döntés:** Minden kör indulásakor a runner pillanatképet ment a munkafáról (`attempt_base_tree`, git tree-objektum, az `.agent/` kizárásával). A `RUNNING` állapotból folytatott kör előtt a munkafát erre a pillanatképre állítja vissza: a kör után keletkezett fájlok törlődnek, a módosítások visszaállnak. A rework-körök alapja az előző kör munkája marad, a HEAD-re nem állítunk vissza.
**Indok:** A P5 valódi modellel mért futása kimutatta, hogy a megszakított kör részleges írásai a folytatott körbe kerülnek. Ha a modell egy félbehagyott fájlt nem ír felül, az a végső állapotban is megmaradna, és a review-kör nem biztos, hogy észreveszi.
**Megvalósítás:** `local_agent/workspace.py` (`snapshot_tree`, `restore_tree`), `local_agent/runner.py` (`_prepare_attempt`). A pillanatkép ideiglenes indexszel készül, a valódi index érintetlen marad. Ha a visszaállítás után a munkafa nem egyezik a pillanatképpel, a runner hibával leáll.
**Korlát:** a régi állapotfájlokban nincs `attempt_base_tree`. Ezeknél a folytatás változatlanul, visszaállítás nélkül fut, és az esemény `workspace_reset_note` mezője ezt jelzi.
**Tesztek:** `test_workspace.py` (3 teszt), `test_runner.py` (2 teszt: RUNNING folytatás az első körben, és rework-folytatás, amely megtartja az előző kör munkáját). A teljes suite 119/119 zöld.

---

## D-042 – A tesztszám mérésből származik, a modell összegzése csak állítás
**Státusz:** Elfogadva (2026-12-18)
**Döntés:** A runner a pytest utolsó összegzősorából olvassa ki a valós eredményt (passed, failed, errors, skipped), és ezt `measured_tests` néven rögzíti a riportban és a `TASK_COMPLETED` eseményben. A modell szabad szövegű összegzésében szereplő "N passed" állításokat összeveti a mért értékkel, az eltérő számokat `report_claim_mismatch` mezőben rögzíti. A modell szövege változatlanul megmarad, de nem bizonyíték.
**Indok:** A modell riportja többször rossz tesztszámot írt (6 helyett 14, TASK-005 és P5 futásokban). A reviewernek nem szabad a szöveg alapján dönteni.
**Ctrl+C:** a `main()` elkapja a `KeyboardInterrupt`-ot, 130-as kóddal, egy mondatos tájékoztatással kilép (az állapot már el van mentve). A traceback megszűnt.
**Tesztek:** `test_runner.py` (parser-esetek, mért vs. állított szám, Ctrl+C). A teljes suite 127/127 zöld.

---

## D-043 – A reviewer a factory-ban Claude; a rework-arány mérése valós projektre halasztva
**Státusz:** Elfogadva (felhasználói döntés, 2026-12-18)
**Döntés:** A v1 döntési lánc: Claude (Claude Desktop, factory MCP) → `submit_review`, a szerver garanciáival (`FACTORY_MCP_DESIGN.md`). Emberi jóváhagyás nincs a döntési láncban. A rework-arány mérése a reviewer-politika írásos rögzítésével együtt történik, valós projektben.
**Indok:** A rework-arány a reviewer szigorúságától is függ, ezért a döntés szabályát előre rögzíteni kell, különben a mért arány a reviewer hangulatát mérné. A jelenlegi mátrix gépi szabállyal ment, ezért eredménye nem vihető át a Claude-reviewerrel működő factory-ra.
**Következmény:** A mátrix (`docs/EXPERIMENT_RESULTS.md`) csak az első körös sikert méri gépi szabállyal. A riport tesztszám-ellenőrzése egy tesztszámot állító futást igényel.
**Nyitott:** a reviewer-politika részletei (tervezet: `docs/REVIEWER_POLICY.md`).

---

## D-044 – A reviewer-politika nyitott kérdéseinek döntése
**Státusz:** Elfogadva (felhasználói döntés, 2026-12-18)
**Döntés:** (1) minor finding mellett lehet APPROVED, ha a döntés rögzíti; (2) a reviewer olvassa a rejtett acceptance-teszteket, a findingekben a specifikációra hivatkozunk; (3) a `BLOCKED` külön kategória a rework-arány számításában; (4) a rework-határ: `--max-rework 3`, a tool-loop lépéslimit: `--max-steps 80`.
**Módosítás (2026-12-18, felhasználói döntés):** A 4. pont eredetileg rögzített `--max-rework 2` volt, a mérés összehasonlíthatóságáért. A módosítást az indokolja, hogy a TASK-005 3. körös futása `no finish call within 40 steps` hibával állt le (`RUN_FAILED`, a rework-kör nem fejeződött be). Az új értékek: `--max-rework 3`, `--max-steps 80` (a `experiments/run_matrix.py` RUNNER listájában). Ez visszavonja a D-045 1. pontjának rework-határ változtatását is (ott 3-ról 2-re állt). A `--max-steps` módosítása a D-038-at is érinti (ott a 15-ös alapérték és a 40-es mátrix-beállítás szerepelt).
**Összehasonlíthatóság:** A módosítás előtt indult futások (`--max-rework 2`, `--max-steps 40`) és az utána indulók (`--max-rework 3`, `--max-steps 80`) eltérő feltételek mellett készültek. A rework-arány és a körök eloszlásának összehasonlításakor a két csoportot külön kell kezelni, és a `docs/EXPERIMENT_RESULTS.md`-ben jelölni. A `run_matrix.py` a már meglévő eredményfájlokat kihagyja (`skip`), tehát a korábbi futások nem íródnak felül.
**Dokumentáció:** `docs/REVIEWER_POLICY.md`.

---

## D-045 – A reviewer-politika és a szerver összhangja
**Státusz:** Elfogadva (2026-12-18), az ellenőrzés eredménye alapján (`REVIEWER_POLICY.md`).
**Változtatások:**
1. **Rework-határ:** a `--max-rework` és a `RunnerConfig` alapértéke 3-ról 2-re változott (D-044 4. pont). A tesztek rögzítik.
2. **Mért tesztszám a bizonyítékban:** a `get_evidence` válasza tartalmazza a `measured_tests`-et (a teljes suite pytest-összegzéséből) és a `report_claim_mismatch`-et (a modell összegzésében szereplő, eltérő "N passed" állítások). A parser közös modulba került (`local_agent/testcounts.py`), így a runner és a bizonyíték nem importál egymásból.
3. **Bizonyíték-hivatkozás a döntésben:** a `submit_review` a bizonyíték digestjét (`evidence_digest`) a `claude_review.json`-ba és a naplóba írja. A séma a plusz mezőt nem utasítja el.
**Megjegyzés:** a `report_claim_mismatch` nem kapu, hanem a reviewer dolga (`minor` finding a politika 5. pontja szerint). A szerver csak megjeleníti.
**Tesztek:** a teljes `local_agent/tests` suite 130/130 zöld.


---

## D-046 – Review-határidő és reviewer-ciklus
**Státusz:** Elfogadva (felhasználói döntés, 2026-12-19)
**Döntés:** A reviewer a Desktopon futó Claude. A review-határidő (`--review-timeout`) 10000 s. A projekt-definícióban (`defaults.review_timeout_s`) állítható.
**Indok:** A reviewer csak aktív beszélgetésben dolgozik. Egy hosszabb határidő tolerálja a Desktop-kapcsolat rövid kiesését, de nem szünteti meg a kockázatot.
**Következmény:** Időtúllépéskor a factory `BLOCKED`-ra állítja a futást. Az orchestrator ezt automatikus újraindítással kezeli a büdzsén belül (D-050).
**Dokumentáció:** `ORCHESTRATOR_PLAN.md` 3.3, `OPEN_ITEMS.md` O7.

---

## D-047 – Kontextuskeret: a teljes kérés nem haladhatja meg a 131 072 tokent
**Státusz:** Elfogadva (felhasználói döntés, 2026-12-19)
**Döntés:** Minden kérésre: `prompt_tokens + max_tokens <= 131072` (128k). A bemenet legfeljebb 128k lehet, de a kimenet ugyanabból a keretből fogy. A kimenet kérésenként dinamikusan számolt: `max_tokens = min(KIMENET_PLAFON, 131072 - prompt_becslés - 2048)`. A kimenet-plafon kezdetben 32768 (`output_cap`). Ha a keret nem fér a minimális kimenetbe (4096), a kérés nem indul, és tiszta hiba (`context too large`) keletkezik.
**Indok:** A szerver ablaka 131 072 token. Fix 120k-s prompt-keret 32k kimenettel együtt túllépte volna a keretet.
**Megvalósítás:** `local_agent/backend.py` (`_plan_max_tokens`, `_check_context_budget`, `_compact_history`). A prompt-becslés az utolsó `usage.prompt_tokens` értékből és az új üzenetek karakterhosszából készül (kb. 3 karakter/token).
**Korlát:** Valódi, hosszú futásban nem mért (`OPEN_ITEMS.md` O5, O6).
**Tesztek:** `test_context_guard.py` (20 teszt).

---

## D-048 – Megosztott modellszerver: újrapróbálás backoff-fal
**Státusz:** Elfogadva (felhasználói döntés, 2026-12-19)
**Döntés:** A modellszerver más munkán is dolgozik, ezért a `_chat` tranziens hibákat (429, 500, 502, 503, 504), időtúllépést és kapcsolódási hibát újrapróbál exponenciális backoff-fal (10 s, 20 s, 40 s…, legfeljebb 300 s), alapból 4-szer. A 400-as hibát (például context overflow) azonnal jelzi. Az `llm-timeout` alapértéke 1500 s (32k kimenet ~30 tok/s mellett ~1000 s).
**Indok:** A 500 s-os időtúllépés legitim, hosszú kimeneteket is megszakított, és ismétlődő rework-kört okozott (2026-12-23).
**Tesztek:** `test_context_guard.py` (retry-tesztek).

---

## D-049 – Acceptance-fájlok task-onként; a rejtés csak mérési módban (módosítja D-033-at)
**Státusz:** Elfogadva (felhasználói döntés, 2026-12-19 és 2026-12-23)
**Döntés:**
1. Task-onként külön acceptance-fájl: `tests/test_acceptance_<task_slug>.py` (például `TASK-002` → `tests/test_acceptance_task_002.py`). A `test_` előtag miatt a pytest gyűjti. A régi `tests/test_acceptance.py` név továbbra is felismerhető.
2. Az acceptance-fájlok védettek a módosítástól, és az agent eszközei nem listázhatják, olvashatják vagy futtathatják őket (D-027). A `run_tests` minden acceptance-fájlt kizár a futtatásból.
3. **A D-033 módosul:** a rejtés alapértelmezésben nincs bekapcsolva. A teszt a munkafán látszik, és a modell kódja olvashatja. A rejtés csak mérési módban lenne szükséges (`hidden_acceptance: true`), ahol a teszt a projekt-tárolóban van és csak a gate előtt másolódik be. Ez a mérési mód még nincs implementálva (`OPEN_ITEMS.md` O4).
**Indok:** A cél a minél kevesebb lépéssel a helyes megvalósítás. Az elrejtés csak akkor indokolt, ha egy mérés a modell teszt-ismeretétől független eredményt igényel.
**Tesztek:** `test_acceptance_naming.py` (14 teszt).

---

## D-050 – Projekt-definíció JSON-ban; az orchestrator döntési szabályai
**Státusz:** Elfogadva (2026-12-19, a tervhez képest módosítva)
**Döntés:**
1. A projekt-definíció JSON (`projects/<név>/project.json`), nem YAML. A harness csak a standard könyvtárat használja (D-003), és a `pyyaml` nincs a venv-ben.
2. A task-sorrend a `depends_on` topologikus rendezése, egyenlőségnél a definíció sorrendje.
3. `FAILED` és `BLOCKED` kimenetre automatikus újraindítás a büdzsén belül (`max_auto_restarts`, alapból 2). A büdzsé kimerülése `STOPPED` állapotot ad, `critical` döntéssel és okkal.
4. Megszakítás után a `RUNNING` task folytatható, és nem számít újraindításnak (`RESUME` döntés).
5. Az állapot atomi írással (`os.replace`) mentődik, a projekt nevét és a task-id-kat betöltéskor ellenőrzi.
**Indok:** Az emberi beavatkozás csak kritikus esetben (`ORCHESTRATOR_PLAN.md` 1. pont), a többi döntés szabály szerint gépi.
**Tesztek:** `test_orchestrator.py` (25 teszt).

---

## D-051 – Munkafa-tisztítás friss projekt indulásakor
**Státusz:** Elfogadva (2026-12-23)
**Döntés:** Egy friss projekt első indulása előtt az orchestrator eltávolítja a munkafa követett fájljai közül azokat, amelyek nincsenek a projekt `workspace_keep` listájában (fnmatch-minták). Egy `project baseline` commit rögzíti, és `PRUNE` döntés kerül az állapotba. Az alapértelmezett lista: `.agent/*`, `.gitignore`, `README.md`, `pyproject.toml`, `src/__init__.py`. A tisztítás egyszer fut: ha van `PRUNE` döntés, vagy már indult task, nem ismétlődik.
**Indok:** A harness repóból örökölt fájlok (például a TASK-001 `tests/test_acceptance.py`) a teljes suite-ot elrontották a pilot első futásában. Ezt kézzel kellett eltávolítani.
**Korlát:** Az alapértelmezett lista a harnessre szabott, más projektnek saját listát kell megadnia (`OPEN_ITEMS.md` O9).
**Tesztek:** `test_orchestrator_run.py` (3 új teszt).

---

## D-052 – A factory-kötés a pilot munkafára
**Státusz:** Elfogadva (felhasználói döntés, 2026-12-23)
**Döntés:** A factory MCP-szerver repo-útvonala a Claude Desktop konfigurációjában van (`mcpServers.factory.args`, `--repo` kapcsoló). Projektenként egyszer kell átállítani az új munkafára. A pilot idején a `--repo` a pilot munkafára (`agentic-dev-poc-pilot`) mutatott. Az átállítás után a Claude Desktopot újra kell indítani.
**Megjegyzés:** A konfigurációs fájl a Desktop saját könyvtárában van, nem a repóban. A repó nem tartalmaz titkot és nem tartalmazza ezt a fájlt.
**Korlát:** Több párhuzamos projekt esetén ez korlátozó (`OPEN_ITEMS.md` O8).

---

## D-053 – Élő próbálkozás felvétele újraindításkor (reattach)
**Státusz:** Elfogadva (2026-12-23)
**Döntés:** Ha az orchestrator megszakad, és a task munkafája még egy élő runner-próbálkozást tartalmaz (a runner állapotfájljában azonos `run_id`, nincs terminális esemény), a folytatás nem állítja vissza a munkafát és nem indítja újra a taskot. A runner a meglévő állapotból folytatja.
**Indok:** A pilotban a TASK-005 harmadik próbálkozása kész volt, review-ra várt, az újraindítás pedig eldobta volna.
**Korlát:** A review-visszajelzés az újraindítással elvész, ha a runner állapotát mégis újraépíteni kell (`OPEN_ITEMS.md` O1).
**Tesztek:** `test_orchestrator_run.py` (reattach-teszt).


---

## D-054 – Licenc, nyilvános repó és privát acceptance-tesztek
**Státusz:** Elfogadva (felhasználói döntés, 2026-12-24)
**Döntés:**
1. **Licenc:** PolyForm Noncommercial License 1.0.0 (`LICENSE`). A szöveg a hivatalos plain text, a `Required Notice:` sorban a szerző neve és a GitHub-profil áll.
2. **Repó:** nyilvános GitHub-repó: `https://github.com/gabormadarasz2117/agentic_dev.git`.
3. **Acceptance-tesztek nem kerülnek közzétételre.** Ez érinti a `tests/test_acceptance.py` (TASK-001 baseline) és a `fixtures/task-00x/tests/test_acceptance.py` fájlokat. A `.gitignore` ezeket kizárja (`tests/test_acceptance*.py`, `fixtures/*/tests/test_acceptance*.py`). A fájlok a helyi munkafában megmaradnak, a repóban nincsenek.
**Előzmény:** a git-előzményekben az acceptance-fájlok korábban szerepeltek. A közzététel előtt az előzményekből is eltávolítottuk őket (`git filter-branch`, az öt érintett útvonalra). Ettől a commit-hash-ek megváltoztak. A dokumentumokban szereplő korábbi hash-ek (például a pilot-fázis commitjai) a módosítás előtti előzményre vonatkoznak.
**Indok:** A rejtett mérés csak akkor ér valamit, ha a teszt nem nyilvános. Ha később mérési módra van szükség (`hidden_acceptance`, `OPEN_ITEMS.md` O4), a teszt a helyi munkafában vagy privát tárolóban marad.
**Következmény:** A nyilvános repóban a `pytest -q` a TASK-001 baseline tesztjeit nem találja (nincs `tests/` acceptance-fájl), a harness tesztjei (`local_agent/tests`) változatlanok. A pilot projekt újrafuttatásához a privát acceptance-fájlok kellenek a helyi munkafához.
