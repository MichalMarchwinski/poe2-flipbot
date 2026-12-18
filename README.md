# FlipBot – raport spreadów PoE2 na Discordzie

Bot uruchamia się raz na godzinę o **XX:05** i pobiera dane giełdy walut Path of Exile 2 za ostatnią pełną
godzinę (GGG publikuje je tuż po jej końcu). Jeśli danych jeszcze nie ma, czeka na nie w tym samym przebiegu
(do 25 min) i zaraz po publikacji wysyła na kanał **cichą wiadomość** (bez powiadomienia – widać ją na kanale, ale nikogo
nie budzi). Raport pokazuje **dokładny stan z tej jednej godziny** – bez uśredniania kilku godzin czy dnia:

1. **Duży spread przy dużym wolumenie** – z par, które są w **top 20% wolumenu** (w Divine), bot wybiera te
   ze **spreadem ≥ 20%** i układa je **od największego wolumenu**.
2. **Zapas: top 5 największych spreadów** – gdy żadna para z dużym wolumenem nie osiąga progu, bot pokazuje
   5 par z największym spreadem, nawet przy małym wolumenie.
3. **Gemy** – najdroższe i najczęściej handlowane gemy na giełdzie (uncut i lineage).

Przy każdej pozycji: wolumen, spread, najniższy–najwyższy kurs i stock z tej godziny. W nagłówku – której
godziny dotyczą dane i ile minut minęło od jej końca.

Działa za darmo na GitHub Actions – bez serwera. Wszystkie progi można zmieniać.

## Skąd liczby

- Źródło: `https://web.poecdn.com/api/currency-exchange/poe2/<godzina>` – publiczne API GGG z godzinnymi
  podsumowaniami każdej pary: wolumen oraz najniższy i najwyższy kurs w danej godzinie.
- **Spread** = (najwyższy kurs / najniższy kurs − 1) w ostatniej pełnej godzinie. To rozpiętość, w jakiej para chodziła,
  a nie dokładna różnica kupno–sprzedaż w tej sekundzie – ale duża rozpiętość przy dużym wolumenie to dokładnie
  te pary, na których da się flipować.
- **Wolumen** przeliczany na Divine z kursów par z Divine/Exalted/Chaos.
- **Liga `auto`** = liga z największą liczbą rynków poza Standard/Hardcore (czyli bieżąca liga challenge).
- **Corrupted skill gemy:** nie ma ich w żadnym publicznym API (nie są na giełdzie walut, tylko na stronie trade,
  której API GGG nie udostępnia). Raport pokazuje gemy, które są na giełdzie.

## Ustawienia

| Ustawienie | Domyślnie | Komenda na Discordzie |
|---|---|---|
| minimalny spread (%) | 20 | `!flip spread 20` |
| top X% par wg wolumenu | 20 | `!flip top 20` |
| minimalny wolumen pary (Div) | 0 | `!flip minwol 1` |
| liczba pozycji w raporcie | 15 | `!flip pozycje 15` |
| ile największych spreadów, gdy nic nie przekracza progu (0 = wyłącz) | 5 | `!flip zapas 5` |
| sekcja gemów / ile gemów | tak / 5 | `!flip gemy tak` · `!flip gemlinie 5` |
| liga | auto | `!flip liga auto` |
| raport poza kolejnością | – | `!flip raport` |

`!flip pomoc` i `!flip ustawienia` – pomoc i obecne wartości. Bot odpowiada na komendy przy przebiegu o XX:05.
Te same ustawienia zmienisz bez Discorda: **Actions → FlipBot – panel admina → Run workflow**.

## Konfiguracja – krok po kroku

### Wariant A: tylko raport (najprościej – sam webhook)
1. Discord: **Ustawienia kanału → Integracje → Webhooki → Nowy webhook** → skopiuj URL.
2. Ustawienia zmieniasz w panelu admina na GitHubie (komendy `!flip` w tym wariancie nie działają).

### Wariant B: raport + komendy `!flip` na Discordzie
1. https://discord.com/developers/applications → **New Application** → zakładka **Bot** → **Reset Token** (skopiuj).
2. Na tej samej stronie włącz **Message Content Intent**.
3. **OAuth2 → URL Generator**: `bot` + uprawnienia View Channels, Send Messages, Read Message History, Embed Links.
   Otwórz link i dodaj bota na serwer.
4. Włącz w Discordzie **Tryb dewelopera** (Ustawienia → Zaawansowane), prawy klik na kanale → **Kopiuj ID**.

### Repozytorium na GitHubie
1. Wrzuć ten folder do nowego repo. **Publiczne** = nielimitowane darmowe minuty Actions (sekrety i tak są ukryte).
   Prywatne = 2000 min/mies. – bot zużywa ok. 720–1500 min/mies., więc też się mieści.
2. **Settings → Secrets and variables → Actions**
   - **Secrets:** `DISCORD_WEBHOOK_URL` (wariant A) i/lub `DISCORD_BOT_TOKEN` (wariant B).
   - **Variables:**
     - `ALERT_CHANNEL_ID` – kanał raportu (wariant B; przy webhooku niepotrzebne),
     - `COMMAND_CHANNEL_ID` – kanał komend (puste = ten sam),
     - `ADMIN_ROLE_IDS` / `ADMIN_USER_IDS` – kto może zmieniać ustawienia (puste = każdy),
     - `POE_CONTACT` – Twój e-mail lub nick (wysyłany w nagłówku zapytań do GGG).
3. **Settings → Actions → General → Workflow permissions → Read and write permissions.**

### Test
**Actions → FlipBot → Run workflow → `test`.** Na kanale pojawi się raport z dopiskiem „🧪 TEST”, a w logu
kroku „Uruchom bota”: lista lig w danych, kurs Ex/Chaos w Div i 10 par z największym wolumenem.

## Ograniczenia
- Dane GGG są godzinne i publikowane dopiero po zakończeniu godziny – świeższych (z bieżącej godziny)
  publiczne API nie udostępnia. W logu każdego przebiegu bot zapisuje, ile minut po pełnej godzinie dane były
  gotowe („⏱ …”) – jeśli GGG publikuje później, przesuń minutę w `cron` w `flipbot.yml` (GitHub potrafi też opóźnić
  harmonogram o kilka–kilkanaście minut).
- Nazwy części walut bot składa z wewnętrznych identyfikatorów gry (np. „Corrupted Essence Abyss”).
- Bot niczego nie kupuje ani nie sprzedaje.
- W publicznym repo GitHub wyłącza harmonogram po 60 dniach bez zmian w repo – przyjdzie mail z przyciskiem „włącz”.

## Testy lokalne
```
python3 tests/test_flipbot.py   # testy
python3 tests/preview.py        # podgląd raportu na przykładowych danych
```
