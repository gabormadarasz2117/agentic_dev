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
formában kerül átadásra. A felhasználó gépére (`<felhasználó>/...`) nem írtam.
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
