# Független átnézés (2026-12-14)

Ez az átnézés a teljes projektre vonatkozik: a protokollra, a runnerre, a backendekre,
az evidence-eszközre és a dokumentációra. Az implementáló és a reviewer szerepe itt is
szét van választva: a fejlesztés közben talált hibákat a teszt- és lintelemzés alapján
javítottam, majd külön ellenőriztem a javításokat.

## 1. Mit ellenőriztem

| Ellenőrzés | Eredmény |
|---|---|
| Harness tesztek (`python -m pytest local_agent/tests`) | 73/73 zöld |
| Statikus elemzés (`pyflakes local_agent src tests`) | tiszta |
| Baseline feladat-suite (`python -m pytest`) a TODO stubon | 8 bukik, várt: `NotImplementedError` |
| Teljes ciklus alfolyamatban (e2e) | `CHANGES_REQUESTED` → rework → `APPROVED` → `DONE`, exit 0 |
| Evidence-eszköz a baseline-on | 0 változás, 8 acceptance-hiba, diff-check tiszta |
| Eseményfolyam ellenőrzése | monoton `event_id`, az stdout és az `events.jsonl` egyezik |

## 2. Talált hibák és javításuk

| # | Probléma | Súlyosság | Javítás | Teszt |
|---|---|---|---|---|
| F1 | Újrahasznált `review_id` csendben figyelmen kívül maradt, a runner timeoutig várt, diagnózis nélkül | közepes | `REVIEW_REJECTED` esemény, ha az ID már feldolgozott és az iteráció az aktuális | `test_reused_review_id_is_reported` |
| F2 | Az agent saját review-fájlt írhatott: a `.agent/` git-ignore-olt, így a scope-ellenőrzés nem látta, és egy `APPROVED` bejegyzés elfogadhatóvá vált | **kritikus** | SHA-256 digest a `state.json`, `events.jsonl` és `claude_review.json` fájlokra a backend előtt és után; változás esetén `RUNTIME_TAMPER` és `BLOCKED` | `test_agent_writing_review_file_blocks_the_run` |
| F3 | `git_diff_text` egy repón kívüli symlinket követve tartalmat olvashatott be az evidence-be (adatszivárgás a reviewer felé) | magas | `resolve_inside` ellenőrzés, kívülre mutató útvonal esetén `SKIPPED` jelölés | `test_git_diff_text_never_reads_through_symlink_outside_repo` |
| F4 | `evidence` CLI nyers tracebacket dobott, ha a repo nem git-repo | alacsony | tiszta hibaüzenet, exit 2 | kézi ellenőrzés |
| F5 | Felesleges importok (`json`, `os`, `EVENT_PREFIX`) | alacsony | eltávolítva | pyflakes |
| F6 | Saját tesztem hibás volt: rossz HTTP-kérés-indexet néztem, és egy nem betöltött runnert használtam | alacsony (teszthiba) | javítva, a teszt a valódi pollingot használja | a tesztek újrafutottak |
| F7 | Két tesztem értelmetlen volt (konstansokat ellenőriztem, amiknek nincs tartalmuk) | alacsony | törölve | – |

## 3. Megmaradt kockázatok

Ezek nem javíthatók a jelenlegi PoC-ban, de tudatosan vállaltak.

| ID | Kockázat | Hatás | Kezelés |
|---|---|---|---|
| R1 | A digest-ellenőrzés **utólagos**: egy agent a backend futásán kívül (pl. shell-hozzáféréssel) is írhat, ami csak a következő attempt előtt derül ki | közepes | a D-015 nem helyettesíti az OS-szintű korlátozást; P6 szűkítés |
| R2 | A `run_tests` tetszőleges Python-kódot futtat. Az agent megírhatja a `tests/test_text_utils.py`-t úgy, hogy az a teszt-futtatáskor kódot hajt végre | **magas** | a PoC csak megbízható repón és elkülönített környezetben (konténer / VM) futtatandó; ez a legfontosabb üzemeltetési feltétel |
| R3 | A reviewer (Claude) döntése nem automatizált; a szkriptelt reviewer csak a mechanikát tesztelheti | közepes | P3 fázis; a döntési naplóban külön rögzítve (D-011) |
| R4 | A mock-visszacsatolás sikere azt igazolja, hogy a mechanika működik, nem azt, hogy egy valódi LLM képes a javításra | közepes | P4 fázis |
| R5 | A reviewernek ellenőriznie kell a generált tesztek minőségét is (pl. `assert True`), a független acceptance-tesztek ezt nem fedik le | közepes | a review-protokoll és az evidence tartalmazza a diffet |
| R6 | Részleges review-írás miatt átmeneti `REVIEW_REJECTED` események keletkezhetnek | alacsony | D-014, D-019 |
| R7 | Az eseménynapló O(n) hozzáfűzésű | alacsony | D-017 |

## 4. Ítélet

A protokoll, az állapotgép, a scope-kezelés és a folytathatóság a tesztek alapján
helyesen működik. A két legfontosabb javítás (F2 és F3) biztonsági jellegű volt. Az
R2-es kockázat miatt a projekt **csak elkülönített környezetben futtatható**; ezt a
README és az `OPEN_ITEMS.md` is rögzíti.

A terv fázisaival összevetve (részletek: `MILESTONES.md`): az 1. (protokoll és teszt-projekt)
és a 2. (mock runner) teljesen kész; a 4. fázisból az OpenAI-kompatibilis adapter kész és
szkriptelt szerveren tesztelt, valódi modellel nem; az 5. fázisból a folytathatóság
mechanizmusa kész és tesztelt, a valódi megszakítási kísérlet nem. A 0. (Desktop Commander
képesség), a 3. (valódi Claude-review a turnön belül) és a 6. (shell-szűkítés és értékelés)
fázis a felhasználó gépén végezhető el (`OPEN_ITEMS.md`).
