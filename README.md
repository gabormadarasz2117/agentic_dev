# agentic-dev-poc

Fájlalapú, visszacsatolásos fejlesztési ciklus, amelyben egy **reviewer** (Claude) és egy **helyi
implementációs agent** (lokális LLM) közös git-munkafán dolgozik. A helyi agent megírja a kódot és
lefuttatja a tesztjeit, a reviewer független bizonyítékgyűjtés után `APPROVED` vagy `CHANGES_REQUESTED`
döntést ír. Egy felsőbb szint, a **projekt-vezérlő** (orchestrator) több task-ot futtat egymás után, egy
munkafán, függőségi sorrendben, és a döntési szabályok alapján kezeli a hibákat.

Állapot (2026-12-23): a pilot projekt (4 task) lezárult, `PROJECT_DONE`. A tervek, a nyitott pontok
és a mérések részletei a `docs/` mappában vannak; a tartalomjegyzék: `docs/README.md`.

> **Licenc:** PolyForm Noncommercial License 1.0.0 (`LICENSE`). Nem kereskedelmi célra szabadon
> használható; kereskedelmi használathoz a szerző engedélye szükséges.

## Két réteg

| Réteg | Modul | Feladat |
|---|---|---|
| **Task-szint** | `local_agent/runner.py` | egy task állapotgépe: a helyi agent megvalósít, a teszteket futtatja, vár a review-ra, rework-öl |
| **Projekt-szint** | `local_agent/orchestrator.py`, `orchestrator_run.py` | projekt-definíció, függőségi sorrend, taskonkénti runner-próbálkozás, checkpoint, újraindítás, állapot |

Szerepek:

| Szereplő | Feladat | Írhatja |
|---|---|---|
| Helyi agent (`OpenAICompatibleBackend`, vagy `MockBackend`) | kód és tesztek a megengedett fájlokban | `allowed_paths` fájljai |
| Runner | állapotgép, tesztfuttatás a sandboxban, review-várakozás, rework | `.agent/state.json`, `.agent/events.jsonl` |
| Reviewer (Claude a Desktopon, a factory MCP-n keresztül) | független bizonyíték alapján döntés | `submit_review` (a runner állapotán keresztül) |
| Orchestrator | projekt-sorrend, taskonkénti futás, döntési szabályok | projekt-állapot, munkafa-checkpointok |

## Struktúra

```
agentic-dev-poc/
├── README.md                    # ez a fájl
├── docs/                        # tervek, döntések, mérések, nyitott pontok (lásd docs/README.md)
├── task.md                      # TASK-001 specifikáció (baseline)
├── src/, tests/                 # TASK-001 baseline (az acceptance-tesztek privátak, D-054)
├── fixtures/task-002 … task-005 # a pilot négy task-ja: specifikáció és kiindulási váz (acceptance-tesztek: privát)
├── projects/pilot/project.json  # a pilot projekt-definíció
├── experiments/                 # mátrix-futtató és eredményfájlok (csoport A)
├── sandbox/                     # docker-sandbox definíció a tesztfuttatáshoz
└── local_agent/
    ├── protocol.py              # állapotátmenetek, eseménynapló, review-séma, atomikus I/O
    ├── workspace.py             # útvonalbiztonság, scope, git- és pytest-burkolók, acceptance-nevek
    ├── sandbox.py               # tesztfuttatás docker-ben (vagy megerősítéssel host-ban)
    ├── backend.py               # MockBackend, OpenAICompatibleBackend (csak localhost), kontextuskeret, retry
    ├── runner.py                # task-szintű állapotgép, stdout-eseményprotokoll
    ├── evidence.py              # független bizonyítékgyűjtés a reviewernek
    ├── testcounts.py            # pytest-összegzés olvasása (mért tesztszám)
    ├── factory_mcp.py           # a factory MCP-szerver (review-eszközök a Claude Desktopnak)
    ├── orchestrator.py          # projekt-definíció, sorrend, állapot, döntési szabályok, stage_task
    ├── orchestrator_run.py      # projekt-szintű futtató: runner-próbálkozások, checkpoint, reattach
    └── tests/                   # a harness tesztjei (~200)
```

## Telepítés

Python 3.10+ és git szükséges. A harness csak a standard könyvtárat használja.

```bash
cd agentic-dev-poc
python3 -m venv .venv && source .venv/bin/activate
pip install pytest
```

## Tesztelés

```bash
python -m pytest local_agent/tests -q     # a harness tesztjei
python -m pytest -q                       # a TASK-001 baseline (tests/): acceptance-tesztek nélkül nincs gyűjthető teszt (D-054)
```

A harness-tesztek nem használnak valódi modellt: a backend-hívásokat szkriptelt HTTP-válaszokkal
helyettesítik, a projekt-futtatás teszteiben pedig hamis runner-processz szerepel valódi git-munkafával.

## Futtatás

### 1. Egy task, mock backenddel (reviewer nélkül)

```bash
python -m local_agent.runner --repo <munkafa> --backend mock --review-timeout 600
```

Az eseményeket `@@AGENT_EVENT {json}` formában írja a stdoutra. Az első próbálkozás után
`WAITING_FOR_REVIEW` eseményt ad, és vár a review-ra.

### 2. Egy task, helyi LLM-mel

```bash
python -m local_agent.runner --repo <munkafa> --backend openai \
    --base-url http://127.0.0.1:8080/v1 --model <modellnév> \
    --max-tokens 32768 --max-steps 80 --max-rework 3 --llm-timeout 1500 --sandbox docker
```

A `--max-tokens` a kimenet plafonja, a tényleges érték kérésenként az 131 072-es kontextusablakból
számolódik (`docs/DECISIONS.md` D-047). A szerver lehet más munkán is, ezért a tranziens hibákat a
backend újrapróbálja (D-048).

### 3. Egy projekt (több task egymás után)

```bash
python -m local_agent.orchestrator_run \
    --project projects/pilot/project.json \
    --repo <projekt-munkafa> \
    --state <állapotfájl, a repón kívül>
```

A munkafa egy git-klón, tiszta állapotban (a runtime-állapot `.agent/` alatt kivételt képez). Friss
projekt indulásakor a munkafáról eltávolítja a projekt `workspace_keep` listáján kívüli örökölt
fájlokat (D-051). Megszakítás után ugyanazzal a paranccsal folytatható.

### 4. A factory-kötés (a Claude Desktop oldalán)

A reviewer a Claude Desktopon fut, a factory MCP-szerver a Desktop konfigurációjából kapja a munkafa
útvonalát (`mcpServers.factory.args`, `--repo`). Ez a konfiguráció nincs a repóban és nem is kerül oda.
Projektenként egyszer kell átállítani, az átállítás után a Desktopot újra kell indítani (D-052).

## Ismert korlátok

- **Review kézzel:** a reviewer döntése a beszélgetésben születik, a projekt-vezérlő nem futtat automatikus
  reviewert (`docs/OPEN_ITEMS.md` O1, M2).
- **Nincs hurok- és stall-felismerés:** az inferencia-hurkot (például időtúllépéses rework) a rendszer nem
  észleli automatikusan (O2, M3).
- **Review-visszajelzés újraindításkor elvész** (O1).
- **Riport-tesztszám:** a modell összegzése gyakran eltér a mért értéktől, a mérés forrása a `measured_tests` (D-042).
- **Acceptance-tesztek privátak** (D-054): a fixture-ök és a TASK-001 baseline acceptance-tesztjei nincsenek a
  repóban. A pilot projekt újrafuttatásához a helyi munkafához kell visszamásolni őket.
- **Rejtett acceptance-teszt:** a mérési mód (`hidden_acceptance`) még nincs implementálva (D-049, O4).
- **Helyi modell:** localhost-only, valódi modellel tesztelt (`qwen4-35b-a3b-balanced`); más modellen nem mért.
- **Platform:** Linux (Ubuntu) alatt készült és tesztelt; Windows nem.
