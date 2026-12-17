# Factory spike – eredmények

**Dátum:** 2026-12-16 · **Szerver:** `~/Dokumentumok/Munka/hobby/factory-spike/server.py` (stdlib, stdio MCP) · **Konfiguráció:** `mcpServers.factory-spike` a `claude_desktop_config.json`-ban (free csomag, ingyen)

## Mérési eredmények (ugyanabban a chatben, Claude Desktopból)

| Teszt | Eredmény |
|---|---|
| `echo` | működik |
| `wait_for_event(cursor=0, wait_s=200)`, esemény 40 s múlva érkezik | visszatért 39,52 s-nál az eseménnyel, nem a 200 s-os timeoutnál |
| `wait_for_event(cursor=1, wait_s=200)`, nincs esemény | `timed_out: true`, `waited_s: 200.09` |
| `wait_for_event(cursor=1, wait_s=600)`, nincs esemény | a kliens 4 perc után feladta (`The tool didn't respond within 4 minutes`) |
| `echo` a 600 s-os várakozás után | a szerver újra működött, a várakozás végén |

Egy korábbi chatből származó 5 s-os teszt is lefutott, az időtúllépést ott is igazolta. A fenti 4 teszt a fontos, a korai visszatérést és a felső határt ez mutatja meg.

## Következtetések a tervre

1. **A blokkoló várakozás működik, és korán tér vissza.** Ez elég ahhoz, hogy a Claude-oldali reviewer ne pollozzon.
2. **A kliens tool-limitje kb. 4 perc (240 s).** A várakozást ezért legfeljebb 200 s-os részekben kell kérni. Hosszabb időtartamhoz többször hívni kell.
3. **A szerver egyszálú: egy hosszú várakozás blokkolja az összes többi hívást.** Ha a kliens feladja, a szerver a várakozás végéig még blokkolva marad. A factory-szerverben ezért: (a) a várakozás legfeljebb ~200 s, és (b) a szerver többszálú legyen, hogy a `submit_review` és a többi eszköz ne várjon a `next_events`-re.
4. **Free csomagon a rendszer működik,** a helyi MCP-szerver nem igényel fizetett csomagot (a Claude Desktop ezt a fiókon futtatta).

## Döntés

A factory MCP-szerver felépítése a fenti eredményekre épül: `next_events(cursor, wait_s ≤ 200)`, többszálú szerver, és az összes eszköz a naplóból és a fájlokból dolgozik, nem a DC-streamből. Részletek: `DECISIONS.md` D-034.

## Nyitott

- A többszálú szerver és a `submit_review` validálása még nincs megírva.
- A `factory-spike` bejegyzés a konfigurációban marad fejlesztéshez. Eltávolítható: a backup a `claude_desktop_config.json.bak-spike-20261216-212304`.
