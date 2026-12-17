# P3 – Reviewer-ciklus mérése (Desktop Commander)

**Dátum:** 2026-12-15 · **Klón:** `agentic-dev-poc-p3` (a munkapéldány érintetlen) · **Backend:** mock
**Eredmény:** a teljes ciklus (`CHANGES_REQUESTED → rework → APPROVED → DONE`) lefutott, a runner kilépési kódja 0, a futás 85,6 s-ig tartott.

## 1. Blokkoló várakozás

| Mérés | Eredmény |
|---|---|
| `read_process_output`, `timeout_ms` = 120 000, a folyamat 20 s múlva ír | visszatért 18,0 s-nál, az első új sorral; a 120 s-t nem várta ki |
| következő olvasás, a folyamat további sorára | 7,8 s, a folyamat befejezésével együtt (exit 0) |

**Következtetés:** a blokkoló olvasás új kimenetre korán visszatér. A reviewernek nem kell rövid időközönként pollolnia.

## 2. Reviewer-körök

| Kör | WAITING (runner) | REVIEW_RECEIVED | Reviewer-munka | DC-hívások |
|---|---|---|---|---|
| 1 | 09:43:27 | 09:44:24 | nem reprezentatív: a primitív teszt közbeszólt; az evidence utáni rész (olvasás, írás, poll) ~5 s | evidence, read src, write, wait (+2 ellenőrző olvasás) |
| 2 | 09:44:24 | 09:44:51 | **27 s** (evidence, read src, read tests, write) | evidence, read src, read tests, write, wait = **5** |

Az evidence mérete: 7 225 B az 1. körben (a diff tartalmazza az új tesztfájlt), 2 132 B a 2. körben.

## 3. Megfigyelt problémák

- **F-P3-1 – A blokkoló olvasás az első új kimenetre tér vissza, nem a konkrét eseményre.** Ha a `WAITING_FOR_REVIEW` nem az első új sor, ciklust kell írni, amíg a várt esemény meg nem jelenik.
- **F-P3-2 – Az inkrementális olvasás kihagyhatott sort.** Egy olvasás az 5. eseményt (`REVIEW_RECEIVED`) nem adta vissza, pedig a DC pufferében és az `events.jsonl`-ben benne volt. Az `offset=-N` (tail) olvasás a pufferből megbízhatóan adta vissza.
- **F-P3-3 – Duplikált visszaküldés.** Az `offset=0` olvasás a korábban már látott sorokat is újra visszaadta (a primitív tesztben a HELLO kétszer jött).
- **REVIEW_REJECTED nem keletkezett.** Mindkét review-fájl teljes volt, mire a runner pollolt.

## 4. Döntések és következmények

- **Az igazság forrása az `events.jsonl`** (D-023). A reviewer a naplóból dönt, a DC-stream csak értesítés.
- **A várakozás blokkoló olvasással történik** (D-024), és a várt eseményig ciklust ír.
- **Evidence-first munkamenet** (D-025): a diff az evidence-ben van, így a kód és a tesztek külön olvasása opcionális. Ezzel egy kör 3 DC-hívásra szűkíthető: evidence, write, wait.

## 5. Nem mért, nyitott

- **Tokenköltség:** nincs pontos mérés. Becslés: körönként kb. 3–4 KB eszközkimenet.
- **Hosszú futás:** több rework kör költsége nincs mérve. Az `offset=0` visszaküldések miatt a kontextus növekedhet.
- **Valódi LLM (P4), megszakítás (P5), shell-szűkítés (P6):** nem része ennek a mérésnek.

## 6. Takarítás

- `~/Dokumentumok/Munka/hobby/agentic-dev-poc-p3` – a mérési klón. Törölhető: `rm -rf ~/Dokumentumok/Munka/hobby/agentic-dev-poc-p3`
