# Ismételt futások eredménye (TASK-002–005, 2026-12-18)

**Modell:** qwen4-35b-a3b-balanced (localhost) · **Protokoll:** `experiments/PROTOCOL.md` · **Nyers eredmények:** `experiments/results/`

## Összesítés

| Feladat | Futások | Végső DONE | Első körben jóváhagyva | Átl. LLM-lépés | Átl. backend-idő (s) | Átl. teljes idő (s) | Acceptance (min. a futásokban) |
|---|---|---|---|---|---|---|---|
| TASK-002 | 3 | 3/3 | 3/3 | 6.7 | 91 | 96 | 29/29 |
| TASK-003 | 3 | 3/3 | 3/3 | 6.7 | 106 | 110 | 26/26 |
| TASK-004 | 3 | 3/3 | 3/3 | 6.7 | 141 | 145 | 21/21 |
| TASK-005 | 3 | 3/3 | 3/3 | 7.7 | 235 | 240 | 12/12 |

Összesen: **12 futás, 12 elsőre jóváhagyva, 0 rework-kör, 0 `BLOCKED`/`FAILED`.**

Ha minden futás sikeres, az egyoldalú 95%-os alsó becslés a sikerarányra közelítőleg **0.78** (`0.05^(1/n)`). Ez azt jelenti, hogy a valódi első-körös sikerarány nagy valószínűséggel legalább ennyi, de 12 futás nem zárja ki, hogy a tényleges arány 80% körül legyen.

## Hogyan értelmezhető

1. **A rework-kör ezen a mátrixon egyszer sem aktiválódott.** A statisztika az első-körös sikerről szól, a rework-ról nem.
2. **Az előzetes TASK-005 eredmény eltér.** A 2026-12-17-es futásban az első körben a modell lineáris egyenlőség-keresést írt, és a teljesítmény-teszt 156 s-ot futott (limit 2 s). A mátrix 3 futásában a modell kanonikus kulcsot használt, 12/12 acceptance zöld, 0,35–0,44 s. Ez vagy a futások szórása, vagy a modell/endpoint viselkedésének változása. A kettőt nem lehet szétválasztani, mert a szerver beállításai nincsenek rögzítve.
3. **A futási idő is eltér.** A TASK-005 korábbi első köre ~1 667 s backend-idő volt, a mátrix futásai ~230 s. Ez is arra utal, hogy a szerver viselkedése nem állandó.
4. **A riport tesztszám-ellenőrzése ebből a mátrixból nem értékelhető.** A `measured_tests` működik (például 73, 49, 30 passed), de a modell összegzéseiben szinte nincs tesztszám-állítás, így a `report_claim_mismatch_count = 0` nem bizonyíték arra, hogy az ellenőrzés helyesen működik. Ehhez olyan futás kell, ahol a modell tesztszámot állít.
5. **A reviewer szabály automatikus**, ezért a mátrix a feladat-acceptance és a saját tesztek zöldségét méri, a tesztek minőségét nem. A D-037 szerinti kézi tesztminőség-ellenőrzés ebben a mátrixban nem történt meg.

## Ismert adathiányok

- `task-002-r1`: az eredmény-JSON megvan, az események és a riport másolata nem, mert a klónt a mátrix indítása előtt kézzel töröltem.
- A futások egymás után, egy gépen, egy endpointon futottak. A futások közötti időbeli változásra nincs kontroll.

## Következtetés és javasolt következő lépés

A TASK-002–005 feladatok a jelenlegi modellnek elsőre túl könnyűek, vagy a modell a csapdákat most már rendszeresen elkerüli. Egy rework-kör igazolásához olyan feladatok kellenek, amelyek a modellt nehezebb helyzetbe hozzák (több egymást átfedő csapda egyszerre), vagy a TASK-005-öt többször kell futtatni, hogy kiderüljön, mennyire stabil a perf-csapdában való elesés.
