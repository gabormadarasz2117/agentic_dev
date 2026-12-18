# Ismételt futások protokollja (1. pont, 2026-12-18)

**Cél:** a lokális modell viselkedésének megbízható képe a TASK-002–005 feladatokon, több független futásból. Egyedi esetek helyett arányok (első próbálkozás sikere, rework-arány, lépésszám, idő).

## Rögzített beállítások (minden futásra azonos)
- Backend: `openai`, `qwen4-35b-a3b-balanced`, `http://localhost:8080/v1`
- Runner: `--review-timeout 3600 --poll-interval 1 --llm-timeout 500 --max-tokens 4096 --max-steps 40 --max-rework 2 --sandbox docker`
- Minden futás friss klón (`experiments/setup_run.sh`), a fixture a `fixtures/task-00X/`-ből.
- Futások száma: feladatonként 3 (összesen 12). Egy futás = egy klón.

## Reviewer-szabály (előre rögzítve, gépi)
A reviewer döntése `experiments/review.py` szerint:
- `APPROVED`, ha a `tests/test_acceptance.py` minden tesztje zöld **és** a modell saját tesztjei (`--ignore=tests/test_acceptance.py`) is zöldek.
- Egyébként `CHANGES_REQUESTED`, minden bukott teszthez egy `major` finding.
- A szabály nem bírálja el a kódot szubjektíven. Ezt a D-037 szerinti tesztminőség-ellenőrzés kiegészítheti, de a mért adatok a szabályból jönnek.

**Korlát, amit ez elfogad:** a szabály nem fogja meg a modell hibás állítását a riportban (ezt a `report_claim_mismatch` rögzíti), és nem ellenőrzi, hogy a saját tesztek helyesek-e, csak azt, hogy zöldek-e.

## Mért változók (`experiments/collect.py` → `experiments/results/<task>-r<n>.json`)
- `final_status` (DONE / BLOCKED / FAILED)
- `attempts`: TASK_COMPLETED események száma
- `first_attempt_acceptance_pass`: az első kör acceptance-tesztje zöld volt-e (a legfontosabb mutató)
- `rework_rounds`: CHANGES_REQUESTED döntések száma
- `llm_steps_total`, `backend_s_total`, `wall_s` (RUN_STARTED → RUN_COMPLETED)
- `acceptance_passed` / `acceptance_total` a végállapotban
- `own_failed` (a modell saját tesztjeinek bukása a végállapotban)
- `report_claim_mismatch_count` (a modell hamis tesztszám-állításai, összes körben)
- `scope_violations_total`

## Eljárási szabályok
- Egy futás megszakítás nélkül megy. Ha infrastruktúra-hiba miatt (endpoint, gép) félbeszakad, a futás kizárásra kerül, és az ok rögzítendő.
- Egy futás eredménye nem módosítható utólag. A kizárt futások száma is közzétendő.
