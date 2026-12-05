# Wdrożenie FIRE Lab za darmo: Neon (PostgreSQL) + Streamlit Community Cloud

Bez konfiguracji aplikacja używa lokalnego pliku SQLite `data/fire_lab.db`, tak jak dotąd. Gdy ustawisz
`DATABASE_URL`, używa bazy PostgreSQL. Na Streamlit Community Cloud dysk jest ulotny, więc tam baza
musi być zewnętrzna, inaczej profile i scenariusze znikną przy każdym restarcie.

## 1. Baza w Neon

1. Załóż konto na [neon.com](https://neon.com) (plan *Free*).
2. Utwórz projekt, np. `fire-lab`. Jako region wybierz **AWS US East (N. Virginia)**, bo serwery Streamlit
   Community Cloud są w USA, więc każde zapytanie będzie szybsze.
3. Kliknij **Connect**, zostaw zaznaczone **Connection pooling** i skopiuj *connection string*. Wygląda tak:
   `postgresql://neondb_owner:HASŁO@ep-xxx-pooler.us-east-1.aws.neon.tech/neondb?sslmode=require&channel_binding=require`
4. Tabele tworzą się same przy pierwszym uruchomieniu aplikacji.

Limity planu Free (grudzień 2026): 1 GB danych na projekt i 100 godzin obliczeń (CU-hours)
miesięcznie. Baza usypia po 5 minutach bez ruchu, a pierwsze zapytanie po przerwie trwa chwilę dłużej.
Dla tej aplikacji to dużo zapasu (cała historia notowań to kilkanaście MB).

## 2. Opcjonalnie: przeniesienie danych z komputera

Na swoim komputerze, w katalogu repozytorium, ze środowiskiem wirtualnym:

```bash
pip install -r requirements.txt
export DATABASE_URL="postgresql://...z Neon..."
python scripts/copy_sqlite_to_postgres.py                 # profile, scenariusze, pliki i notowania
# albo tylko notowania Yahoo (wspólne dla wszystkich):
python scripts/copy_sqlite_to_postgres.py --market-only
```

Profile kopiują się tylko do pustej bazy, więc skrypt niczego nie nadpisze. Zamiast `export` możesz
wpisać adres do `.streamlit/secrets.toml` (`DATABASE_URL = "..."` na samej górze pliku).

## Zasilenie wspólnej bazy notowaniami

Przed udostępnieniem aplikacji uruchom poniższe polecenie z adresem tego samego Postgresa, którego używa wdrożenie.
Najlepiej wykonać je na komputerze z dostępem do Yahoo Finance.

```bash
python scripts/sync_market_db.py --require-postgres
```

Skrypt pobiera pełną historię brakujących serii, a przy kolejnych uruchomieniach pobiera brakujące dni.
Wynik polecenia zawiera status poszczególnych tickerów. Aplikacja domyślnie czyta wspólne dane z bazy,
więc brakujące serie trzeba uzupełnić przed udostępnieniem. Przycisk **Odśwież** w aplikacji ponownie
odczytuje Postgresa.

## 3. Aplikacja na Streamlit Community Cloud

1. Wejdź na [share.streamlit.io](https://share.streamlit.io), zaloguj się kontem GitHub i kliknij **Create app**.
2. Repozytorium `Smalou/fire-lab`, gałąź `main`, plik `app.py`.
3. **App URL:** wpisz własną nazwę, np. `fire-lab` → adres `https://fire-lab.streamlit.app`.
4. **Advanced settings:** Python **3.13**, a w polu **Secrets** wklej (z własnymi wartościami):

   ```toml
   DATABASE_URL = "postgresql://...z Neon..."

   [auth]
   redirect_uri = "https://fire-lab.streamlit.app/oauth2callback"
   cookie_secret = "długi-losowy-ciąg"   # python -c "import secrets; print(secrets.token_hex(32))"

   [auth.google]
   client_id = "xxxxxxxx.apps.googleusercontent.com"
   client_secret = "..."
   server_metadata_url = "https://accounts.google.com/.well-known/openid-configuration"

   [fire_lab]
   allowed_emails = []   # np. ["twoj.adres@gmail.com"], żeby tylko wybrane konta zapisywały dane
   ```

   `DATABASE_URL` musi być nad pierwszą sekcją w nawiasach kwadratowych.
   **Nie pomijaj sekcji `[auth.google]`.** Bez logowania Google aplikacja włącza profile lokalne bez hasła,
   które w publicznym internecie widziałby każdy.
5. Kliknij **Deploy**. Pierwsza instalacja pakietów trwa kilka minut.

## 4. Google: adres powrotu po logowaniu

W [Google Cloud Console → Credentials](https://console.cloud.google.com/apis/credentials) otwórz swój
*OAuth client ID* i w **Authorized redirect URIs** dodaj (obok `http://localhost:8501/oauth2callback`):

```
https://fire-lab.streamlit.app/oauth2callback
```

Adres musi być identyczny jak `redirect_uri` w sekretach. Jeśli ekran zgody OAuth jest w trybie
*Testing*, dopisz w **Audience → Test users** konta, które mają się logować.

## 5. Własna domena

Streamlit Community Cloud nie obsługuje własnych domen, tylko własną nazwę w `*.streamlit.app`.
Najprostsze połączenie z `sylwiamalinowska.com` to przekierowanie, np. `fire.sylwiamalinowska.com`
albo `sylwiamalinowska.com/fire` → `https://fire-lab.streamlit.app`. Osadzanie w `<iframe>` nie zadziała,
bo Google blokuje logowanie wewnątrz ramki.

## Jak sprawdzić, że działa

Strona **Profil i dane** → „Gdzie są przechowywane dane?” pokazuje `PostgreSQL: ...neon.tech/neondb`
(bez hasła). W konsoli Neon (**Tables**) pojawią się tabele `users`, `scenarios`, `market_prices` i inne.
