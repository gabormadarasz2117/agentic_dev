# Reviewer-politika (TERVEZET, 2026-12-18)

**Állapot:** elfogadva (2026-12-18, D-044). A 4. pontban rögzített nyitott kérdések döntései beépültek. A factory v1-ben a reviewer Claude (D-043). Ez a dokumentum rögzíti, hogyan dönt, hogy a döntések minden futásra egységesek legyenek, és hogy a rework-arány mérhető legyen.

## 1. Hatókör
Minden `WAITING_FOR_REVIEW` esemény, minden iterációban. A döntés egyetlen `submit_review` hívás `CHANGES_REQUESTED` vagy `APPROVED` értékkel.

## 2. Kötelező bizonyíték (a szerver ellenőrzi)
Döntés előtt `get_evidence` az adott iterációra. A bizonyíték tartalma: változott fájlok, scope-sértések, diff-check, acceptance- és teljes suite-eredmény, a diff (≤ 20 KB).

## 3. Döntési szabály
- **APPROVED** csak akkor, ha:
  - minden acceptance-teszt zöld (a reviewer nem módosítja és nem gyengíti a teszteket),
  - a modell saját tesztjei (a teljes suite) zöldek,
  - nincs scope-sértés,
  - a diff nem tartalmaz nem kért fájlt (a `changed_files` a feladat `allowed_paths`-án belül van),
  - nincs ismert specifikáció-eltérés (lásd 4.).
- **CHANGES_REQUESTED** minden más esetben. Minden finding:
  - `severity`: `major` (funkcionális hiba, bukott teszt, scope-sértés), `minor` (lefedettség, dokumentáció, nem funkcionális).
  - `required_action`: konkrét, a specifikáció pontjára hivatkozó lépés.

## 4. Lefedettség és tesztminőség (D-037)
A reviewer ellenőrzi, hogy a specifikáció minden pontjához van-e teszt, különösen a zárt halmazoknál (például `str.isspace()`). Ha hiányzik, `minor` finding. Ha a modell saját tesztje hibás elvárást tartalmaz, az `major`, mert a suite nem zöld.

## 5. A riport
A modell összegzésében szereplő számokat a reviewer nem fogadja el bizonyítéknak. A `measured_tests` a mérés. Eltérés esetén `minor` finding, és a riport-eltérés rögzítendő.

## 6. Határidő
A reviewer a bizonyíték ellenőrzése után azonnal dönt. Ha a döntés nem születik meg a `review-timeout` előtt, a futás `BLOCKED`. (A TASK-003 eseménye ezt mutatta: eljárási hiba, nem a modell hibája.)

## 7. Rework-határ
`--max-rework` (jelenleg 3, módosítva 2026-12-18, D-044). Ha a határt eléri és még `CHANGES_REQUESTED` a döntés, a futás `BLOCKED`, emberi beavatkozás nélkül nem folytatódik. Ez a határ a rework-arány mérésének is része: a `BLOCKED` futások külön számolandók.

## 8. Naplózás
Minden döntés `review_id`-val, indoklással és a bizonyíték-hivatkozással kerül a naplóba. A döntés utólag nem módosítható.

## Döntések (D-044, elfogadva 2026-12-18)
1. **Minor findingből lehet APPROVED.** Igen, ha a finding nem funkcionális, és a reviewer a döntésben rögzíti, mit nem javított.
2. **A reviewer olvassa a rejtett acceptance-teszteket.** Igen. A findingekben a specifikáció pontjára hivatkozunk, a teszt szövegét nem idézzük.
3. **A `BLOCKED` futások külön kategória** a rework-arány számításában: nem `DONE`, nem hiba. Külön számoljuk őket.
4. **A rework-határ: `--max-rework 3`, lépéslimit `--max-steps 80`.** Módosítva 2026-12-18-án (felhasználói döntés): a TASK-005 3. körös futása a 40 lépésen belül nem fejeződött be (`no finish call within 40 steps`). A módosítás előtti futások (2-es határ, 40 lépés) és az utáni futások (3-as határ, 80 lépés) eltérő feltételek mellett készültek, az eloszlás-összehasonlításban külön kezelendők.

1. **Minor findingből lehet-e APPROVED?** Javaslat: igen, ha a minor finding nem funkcionális, és a reviewer rögzíti.
2. **Olvassa-e a reviewer a rejtett acceptance-teszteket?** (A `FACTORY_MCP_DESIGN.md` 85. sora kérdezi.) Javaslat: igen, a findingben a specifikációra hivatkozunk, nem a teszt szövegére.
3. **Mi számít `BLOCKED`-nak a rework-arány szempontjából?** Javaslat: külön kategória, nem `DONE` és nem hiba.
4. **Egy futás max. hány iterációja** (a `--max-rework` 2 most)? A rework-arány mérése a 0, 1, 2 körös futások eloszlását igényli, ezért a határ legyen fix és rögzített.


---

## Frissítés (2026-12-23) – a gyakorlatban alkalmazott szabályok

Ez a szakasz a pilot (`EXPERIMENT_RESULTS.md`, "Pilot" szakasz) alapján rögzíti, hogyan alkalmazta a reviewer a politikát. A korábbi pontok érvényesek, az alábbiak pontosítják őket.

1. **Határidő:** a review-timeout 10000 s (D-046). Döntést a bizonyíték ellenőrzése után azonnal kell beküldeni. A határidő lejárta `BLOCKED`-ra vezet.
2. **Review-azonosító:** futáson belül egyedi. Újrapróbálkozásnál a próbálkozás sorszámát is tartalmazza (például `TASK-005-pilot-a3-iter2`), hogy az újraindított futás ne ütközzön a korábbival.
3. **Kézi teszt-kísérlet:** a reviewer a specifikációt a munkafán lévő kóddal ellenőrzi, nem csak a gate-tel. A pilotban így derült ki a 9 major hiba (például nem hashelhető elemek kivétele, a set/frozenset egyenlőség, az azonos NaN-objektum). A gate ezeket nem fogta meg, mert a modell saját tesztjei nem fedték.
4. **Riport-eltérés:** minor finding, nem kapu. A `measured_tests` a mérés forrása, a modell összegzése nem bizonyíték (D-042). Ha a runner nem jelöli, a reviewer kézzel rögzíti.
5. **Minor findinggel APPROVED** megengedett, ha a döntés rögzíti az eltérést (D-044 1. pont).
6. **Rework-határ:** 3 körig javítható. A pilot TASK-005 3 körön belül lezárult.
7. **Újraindítás után:** a folytatott futás új review-kört kap. A korábbi findingeket a reviewer újra megnézi, és a modell felé nem visszük át automatikusan (`OPEN_ITEMS.md` O1).
