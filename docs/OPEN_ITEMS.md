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
