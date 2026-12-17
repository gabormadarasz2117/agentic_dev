# Funkcionális rework-kísérletek valódi modellel

**Modell:** `qwen4-35b-a3b-balanced` (localhost) · **Klónok:** `agentic-dev-poc-t2`, `-t3`, `-t4` · **Fixture-ök:** `fixtures/task-002..004/`

**Eredmény röviden:** a három csapdás feladatot a modell elsőre helyesen megoldotta. Funkcionális hiba nem keletkezett, így a rework-kör ezen a feladatsoron nem aktiválódott. A TASK-003 futást ezenfelül a reviewer késése miatt a review-timeout `BLOCKED`-ra állította (ez eljárási hiba volt, nem a modell hibája).

## Feladatok és eredmények

| Feladat | Csapda | Acceptance (1. próbálkozás) | Reviewer-ellenőrzés | Végeredmény |
|---|---|---|---|---|
| TASK-002 `parse_duration` | nem ASCII számjegyek (`\d`), sorrend, ismétlés, szóköz szám és egység között | 29/29 | 18 eset kézzel, mind helyes | `DONE`, 1 próbálkozás, 6 lépés, 126 s |
| TASK-003 `wrap_text` | bekezdések, csak whitespace-es sorok, NBSP, hosszú szavak darabolása | 26/26 | 20 000 véletlen eset, 0 eltérés a referenciától | `BLOCKED` (review-timeout, reviewer-késés), a bizonyíték alapján APPROVED lett volna |
| TASK-004 `TTLCache` | lejárati határ, lejárt elemek tisztítása LRU-kiürítés előtt, `get` nem hosszabbít lejáratot | 21/21 | 3000 futás × 60 művelet, 0 eltérés | `DONE`, 1 próbálkozás, 8 lépés, 288 s |

## A differenciális teszt érzékenysége

A TASK-004 ellenőrzéshez készült véletlen-tesztet egy szándékos hibával is kipróbáltam: a lejárati határt `>=`-ről `>`-re cseréltem. A mutáns 3000 futásból **383-ban** eltért a referenciától, tehát a harness képes a határhibát kimutatni. Az eredeti megvalósítással 0 eltérés volt, így a 0-s eredmény nem üres.

## Megfigyelések

- **A modell mindhárom csapdát elkerülte.** A TASK-002-ben nem használt `\d`-t, a TASK-003-ban nem használt `textwrap`-et, a TASK-004-ben helyesen kezelte a `get` és a lejárat viszonyát. Ez azt jelzi, hogy a specifikáció részletessége önmagában nem elég a hiba kiváltásához.
- **Az acceptance-tesztek ezen a szinten már nem elegendők.** A differenciális teszt sem talált hibát, így a funkcionális rework-kört ezzel a módszerrel nem lehet kényszeríteni.
- **Eljárási hiba (TASK-003).** A reviewer a bizonyítékot és az ellenőrzést elvégezte, de a döntést nem írta ki a 3600 s-os timeout előtt. A runner a tervnek megfelelően `REVIEW_TIMEOUT` → `BLOCKED` állapotba került. Ez a mechanizmus működését igazolja, a modell eredményét nem érinti.

## Következtetés

A funkcionális rework-kör **valódi modellel nem igazolt**. Ehhez olyan feladat kell, amelyen a modell hibázik, és ezt a reviewer egy specifikációra hivatkozó, mérhető észrevétellel jelzi. A jelenlegi feladatok ilyenek nem voltak.

## Javasolt következő lépés

Teljesítmény-követelmény, mert ezen a modell első próbálkozásai gyakran elhasalnak:
- egy mérhető korlát (például 10⁶ elemes bemenet egy másodpercen belül),
- a naiv megoldás (listában való keresés, négyzetes bonyolultság) nem felel meg,
- a reviewer időméréssel ellenőriz, és a finding a specifikáció küszöbértékére hivatkozik.

---

## TASK-005 – `dedupe_stable` (teljesítmény- és unhashable-csapda)

**Klón:** `agentic-dev-poc-t5` (commit `64d0a46` fixture) · **Fixture:** `fixtures/task-005/`

**Célja:** olyan specifikáció, amelynél a modell első megvalósítása valószínűleg hibázik. A csapda két részből áll: listák (unhashable elemek) deduplikálása, és 100 000 elemes teljesítmény-követelmény 2 másodperces küszöbbel.

### Naiv megoldások (a csapda működésének ellenőrzése)

| Változat | Acceptance | Megjegyzés |
|---|---|---|
| `set`-alapú | 7 bukás | `TypeError` listákon |
| `x not in out` (lista-alapú) | 1 bukás | a helyes eredmény ellenére a 100 000 elemes teszt **97,1 s**, a limit 2 s |
| Referencia (kanonikus kulcs) | 12/12 zöld | 0,29 s |

A lista-alapú változat csak teljesítményben bukik, funkcionálisan helyes. Ez a valódi, mérhető hiba, amelyet a reviewer mérésből igazol.

### Valódi modell futása

- **1. próbálkozás:** `RUN_FAILED`, `no finish call within 15 steps` (477 s). A modell a 15 lépésen belül nem hívta meg a `finish` eszközt, így a kör reviewer-ellenőrzésig sem jutott.
- **Kód állapota (reviewer-ellenőrzés a klónban):** az acceptance-tesztek 12/12 zöldek, 0,34 s. A teljesítmény-csapdába a modell nem esett bele: kanonikus kulcsokat használt, és O(n) futási idő lett.
- **A modell saját tesztje:** 15 tesztből 1 bukik (`test_nested_unhashable`). Az elvárt érték hibás: a `[[[1,[2,3]]]]` elem a reviewer szerint helyesen különbözik a `[[1,[2,3]]]` elemtől, a modell tévesen egyenlőnek számolta. A teljes suite emiatt piros, ami a task egyik acceptance-feltételét sérti.

### Következtetés

- A tervezett csapda (teljesítmény, unhashable) nem váltotta ki a hibát: a modell helyesen oldotta meg. Ez a második ilyen eredmény a `FUNCTIONAL_REWORK_ATTEMPTS` sorozatban: a specifikáció nehézsége önmagában nem elég a hiba előidézéséhez.
- A valódi hiba két helyen jelentkezett, és egyik sem a megvalósításban volt: (1) a protokoll-lépéslimit (15, a `build_backend` nem állítja be CLI-ről), (2) a modell saját tesztjének rossz elvárása. A (2) a D-037 ellenőrzés alá tartozik, és ez a rework-kör valódi kiváltója lenne, ha a futás eljutna a reviewerig.
- A funkcionális rework-kör így továbbra sem igazolt valódi modellel. A következő lépés a lépéslimit CLI-ről állítható legyen, és a TASK-005 újrafuttatása után a reviewer a (2) hibára `CHANGES_REQUESTED`-et adhasson.

### TASK-005 újrafuttatása (`--max-steps 40`) – a funkcionális rework-kör aktiválódott

**Klón:** `agentic-dev-poc-t5` (commit `cf23c6d`; az első, `FAILED` futás klónja: `agentic-dev-poc-t5-run1`) · **Futás:** `poc-20261217-005`

| Kör | Eredmény | LLM-lépés | Backend-idő | Reviewer-döntés |
|---|---|---|---|---|
| 1 | Lineáris egyenlőség-keresés unhashable elemeken; acceptance 11/12 (teljesítmény-teszt **156,5 s**, limit 2 s); a saját tesztek közül 2 teljesítmény-teszt bukik (74 s, 190 s) | 19 | 1667 s | `CHANGES_REQUESTED`: 2× major (teljesítmény, a suite nem zöld), 1× minor (riport-állítás mérés nélkül) |
| 2 (rework) | Hash-alapú kanonikus kulcsok, sentinel-címkékkel; acceptance 12/12 (0,37 s); suite 24/24 (1,07 s) | 5 | 655 s | `APPROVED` |

**Megfigyelések**
- **A csapda kiváltotta a hibát.** A modell első megvalósítása a várt módon, lineáris egyenlőség-kereséssel oldotta meg az unhashable elemeket. Az első körben ez volt a funkcionális hiba, és a teljesítmény-követelmény mérhetően megbukott.
- **A modell riportja nem volt pontos.** Az első kör összefoglalója "well within the 2s budget" állítást tartalmazott, miközben a sandbox-teszt időtúllépést kapott (exit 124), és a teljesítmény nem volt mérve. Ezért a reviewer minor finding-et írt (D-037).
- **A rework pontosan követte a visszajelzést.** A második körben a modell hash-alapú megoldást írt, a teszt-fájlhoz nem nyúlt, a teljesítmény-limiteket nem módosította, és a riportban már csak mért eredményeket közölt.
- **A reviewer ellenőrzés érdemi volt.** Ellenőrizte a kulcsok ütközésmentességét (sentinel-osztályok), a lista–tuple különbözőséget, a dict-sorrend függetlenségét és a `1 == 1.0 == True` esetet.
- **Eljárási megjegyzés.** Az első kör után a reviewer-döntés 45 perccel a befejezés után (20:32) érkezett, a határidő 3600 s volt. A döntés még belül volt, de a határidő szűk.

**Következtetés**
A funkcionális rework-kör valódi modellel most először igazolt: a modell hibázott egy mérhető, specifikációból következő követelményen, a reviewer ezt mérésből jelezte, és a modell a visszajelzés alapján javított. Ez a D-031 szerinti "következő lépés" teljesült.
