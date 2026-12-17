# agentic-dev-poc

Fájlalapú, visszacsatolásos fejlesztési ciklus PoC: egy **reviewer** (Claude) és egy
**helyi implementációs agent** (lokális LLM) közös repository-n dolgozik. A helyi agent
megírja a kódot és lefuttatja a teszteket, a reviewer ellenőrzi a tényleges állapotot,
és `APPROVED` vagy `CHANGES_REQUESTED` döntést ír. A ciklust a `local_agent/runner.py`
vezérli, állapota és eseményei fájlokban élnek.

> Részletes terv: `hierach_agentic_workflow/desktop_commander_agentic_workflow_poc_plan.md`
> Döntések: `docs/DECISIONS.md` · Milestone-ok: `docs/MILESTONES.md` ·
> Tesztjelentés: `docs/TEST_REPORT.md` · Átnézés: `docs/REVIEW.md` ·
> Nyitott pontok: `docs/OPEN_ITEMS.md`

## Szerepek

| Szereplő | Feladat | Írhatja |
|---|---|---|
| Helyi agent (`MockBackend` / `OpenAICompatibleBackend`) | kód és tesztek írása a megengedett fájlokban | `allowed_paths` fájljai |
| Runner (`local_agent/runner.py`) | állapotgép, tesztfuttatás, review-várakozás, rework | `.agent/state.json`, `.agent/events.jsonl`, `.agent/local_report.json` |
| Reviewer (Claude) | diff és evidence alapján döntés | `.agent/claude_review.json` |

## Struktúra

```
agentic-dev-poc/
├── task.md                      # TASK-001 specifikáció és elfogadási kritériumok
├── src/text_utils.py            # TASK-001 baseline (szándékos TODO stub)
├── tests/test_acceptance.py     # reviewer-féle acceptance tesztek (védett)
├── local_agent/
│   ├── protocol.py              # állapotgép, eseménynapló, review-séma, atomikus I/O
│   ├── workspace.py             # útvonalbiztonság, scope, git- és pytest-burkolók
│   ├── backend.py               # MockBackend, OpenAICompatibleBackend (localhost)
│   ├── runner.py                # fő vezérlő, stdout-eseményprotokoll
│   ├── evidence.py              # független bizonyítékgyűjtés a revieweren
│   └── tests/                   # harness tesztek (protocol, workspace, backend, runner, e2e)
├── .agent/                      # futási állapot (részben követett, lásd D-007)
└── docs/                        # döntések, milestone-ok, tesztjelentés, átnézés, nyitott pontok
```

## Telepítés

Python 3.10+ és git szükséges. A harness csak a standard könyvtárat használja.

```bash
cd agentic-dev-poc
python -m venv .venv && source .venv/bin/activate
pip install pytest
```

## Tesztelés

```bash
python -m pytest local_agent/tests -q      # harness: 73 teszt
python -m pytest -q                        # feladat-tesztek (TASK-001): a baseline-on 8 bukik, ez várt
```

## Futtatás

### 1. Egy teljes ciklus automatikus teszttel (mock backend + szkriptelt reviewer)

Az e2e-teszt pontosan ezt futtatja le egy ideiglenes másolaton:

```bash
python -m pytest local_agent/tests/test_e2e.py -v
```

### 2. Kézi futtatás valódi repository-n

```bash
python -m local_agent.runner --repo . --backend mock --review-timeout 600
```

A runner az eseményeket `@@AGENT_EVENT {json}` formában írja a stdout-ra. Az első
próbálkozás után `WAITING_FOR_REVIEW` eseményt kap, és vár a `claude_review.json`-ra.

### 3. Helyi LLM (OpenAI-kompatibilis, csak localhost)

```bash
python -m local_agent.runner --repo . --backend openai \
    --base-url http://127.0.0.1:8080/v1 --model <modellnév>
# opcionális: export LOCAL_LLM_API_KEY=...   (csak ha a szerver kéri)
```

**Megjegyzés:** Ez az útvonal szkriptelt HTTP-szerverrel tesztelt, valódi modellel nem
(lásd `OPEN_ITEMS.md`, P4).

## Review-protokoll (a reviewer számára)

1. Figyelje a stdoutot vagy az `events.jsonl`-t. Amikor `WAITING_FOR_REVIEW` jelenik
   meg, a próbálkozás kész.
2. Gyűjtse a bizonyítékot: `python -m local_agent.evidence --repo . --out .agent/review_evidence.json`.
3. Döntsön, és írja a `.agent/claude_review.json` fájlt:

```json
{
  "schema_version": 1,
  "run_id": "poc-20261214-001",
  "task_id": "TASK-001",
  "review_id": "REVIEW-TASK-001-2",
  "iteration": 2,
  "decision": "APPROVED",
  "findings": [],
  "next_instruction": "No further changes."
}
```

Szabályok:
- `iteration` = az éppen elbírált próbálkozás sorszáma (`WAITING_FOR_REVIEW` eseményben: `attempt`).
- `review_id` futáson belül egyedi (újrahasználás `REVIEW_REJECTED`).
- `CHANGES_REQUESTED` legalább egy `findings` elemet igényel, mindegyik `severity`
  (`critical`/`major`/`minor`), `file`, `finding`, `required_action` mezővel.
- `APPROVED` nem tartalmazhat `critical` vagy `major` findingot.
- A reviewer nem szerkesztheti a `state.json`-t és az `events.jsonl`-t.
- Az észrevételek a `task.md` specifikációjára hivatkozzanak, ne a rejtett tesztek belső részleteire (D-027): a `tests/test_acceptance.py` tartalma nem látható az agent számára, és a findingek szövegében sem szabad kiszivárogtatni.

## Eseménytípusok

`RUN_STARTED`, `TASK_STARTED`, `TASK_COMPLETED`, `WAITING_FOR_REVIEW`, `REVIEW_RECEIVED`,
`REVIEW_REJECTED`, `REVIEW_TIMEOUT`, `REWORK_STARTED`, `RUNTIME_TAMPER`, `RUN_COMPLETED`,
`RUN_FAILED`.

## Ismert korlátok

- Egy feladat egy futás (D-005).
- Az eseménynapló O(n) hozzáfűzésű (D-017); PoC-méretben elegendő.
- A helyi agent védelme a tool-rétegen és a digest-ellenőrzésen alapul, nem OS-szintű sandboxon.
- A reviewer döntése emberi/Claude-döntés; az automatizált tesztekben szabálymotor helyettesíti (D-011).
