"""Strona 8 – Metodologia (sekcja akademicka)."""

from __future__ import annotations

import streamlit as st

from components import illustrations as il
from components.layout import page_header

page_header("Metodologia", "Podstawy teoretyczne, definicje wskaźników, założenia modeli i ich ograniczenia.")

tabs = st.tabs(["FIRE", "Markowitz i CAPM", "Wskaźniki", "Optymalizacja", "Backtesting", "Monte Carlo i ryzyko",
                "Dekumulacja", "Ograniczenia", "Dane i literatura", "Konta i podatki (PL)"])

with tabs[0]:
    st.markdown("""
**FIRE (Financial Independence, Retire Early – niezależność finansowa, wcześniejsza emerytura)** to strategia polegająca na
zgromadzeniu kapitału, którego dochód pozwala pokrywać wydatki bez konieczności pracy zarobkowej. Kluczowa relacja wiąże
roczne wydatki *E* z bezpieczną stopą wypłat *SWR (Safe Withdrawal Rate)*.
""")
    st.latex(r"C_{FIRE} = \frac{E}{SWR}\qquad\text{np. } \frac{90\,000}{0{,}04} = 2\,250\,000")
    with st.expander("Intuicja w obrazkach", icon=":material/lightbulb:"):
        il.fire_explainer()
    with st.expander("Warianty FIRE i ich logika w aplikacji", expanded=True):
        st.markdown("""
| Wariant | Kapitał docelowy | Logika symulacji |
|---|---|---|
| **Traditional** | E / SWR | wpłaty do FIRE, potem wypłaty pokrywają pełne wydatki |
| **Lean** | s·E / SWR | finansowane wyłącznie wydatki podstawowe (udział *s*) |
| **Fat** | E(1+m)/SWR + k·E(1+m) | wyższe wydatki i bufor gotówkowy *k* lat; po roku ze stratą wypłaty z bufora |
| **Coast** | E / SWR oraz C/(1+g)^(T−t) | wpłaty ustają po osiągnięciu kwoty Coast; portfel rośnie sam do wieku FIRE |
| **Barista** | (E − I_part)/SWR + I_part/SWR · (1+g)^−(T_end−T_FIRE) | praca w niepełnym wymiarze pokrywa część wydatków do wieku T_end; drugi składnik to zdyskontowany kapitał, który po jej zakończeniu zastąpi ten dochód |
""")
        st.latex(r"C_{Coast}(t) = \frac{C_{FIRE}}{(1+g_{real,netto})^{T-t}}")
    with st.expander("Realne i nominalne wartości"):
        st.markdown("Kwoty wprowadzane przez użytkownika są **realne** (w dzisiejszych złotych). Rynkowe stopy zwrotu są "
                    "**nominalne** i deflowane dokładnie raz relacją Fishera. Wartości nominalne pokazywane są przez przemnożenie "
                    "przez indeks cen – inflacja nie jest naliczana podwójnie.")
        st.latex(r"r_{real} = \frac{1+r_{nom}}{1+\pi}-1,\qquad X_{nom,t} = X_{real,t}\,(1+\pi)^{t}")
    with st.expander("Kapitał jako wartość bieżąca wypłat (horyzont skończony)"):
        st.latex(r"C_{PV} = \sum_{m=0}^{M-1} \frac{\max(E_m - I_m, 0)}{(1+r_m)^{m}}")
        st.markdown("Uzupełnienie reguły SWR: uwzględnia emeryturę i inne dochody oraz skończony horyzont życia.")
    with st.expander("Kreator: portfel startowy i konta z ulgą podatkową"):
        st.markdown(
            "**Portfel startowy.** Cztery pytania (reakcja na spadek, priorytet, doświadczenie, poduszka) dają 0–12 pkt, "
            "±1 pkt za horyzont (<10 / ≥20 lat do FIRE); deklaracja sprzedaży wszystkiego przy spadku ogranicza profil do "
            "zrównoważonego. Profile Ostrożny / Zrównoważony / Wzrostowy / Dynamiczny mają stałe wagi klas aktywów "
            "(akcje 30 / 60 / 75 / 90%) mapowane na instrumenty źródła danych; te same portfele mają przykładowe scenariusze.\n\n"
            "**Gdzie trzymać portfel.** IKZE, IKE i OKI to „opakowania” – inwestują w ten sam portfel co rachunek główny. "
            "Reguła podziału miesięcznej wpłaty: (1) część celu potrzebna na lata między FIRE a dostępem do IKE "
            "(wydatki × lata − oszczędności) / (cel − oszczędności) zostaje dostępna od ręki; (2) reszta wypełnia limity IKZE, "
            "potem IKE (każdej osoby); (3) nadwyżka i część dostępna trafiają na OKI albo zwykły rachunek – wybór rozstrzyga "
            "projekcja deterministyczna (wcześniejszy wiek FIRE), bo OKI płaci roczny podatek od wartości, a rachunek "
            "zwykły 19% od zysku przy sprzedaży. Kwota wolna OKI (100 tys. zł) obejmuje tylko aktywa kwalifikowane – akcje spółek z kapitałem w złotych, obligacje w złotych i fundusze z ≥70% takich aktywów (w katalogu: polskie ETF-y i syntetyczne akcje polskie); udział kwalifikowanych liczony jest ze składu portfela, zagraniczne ETF-y płacą podatek od wartości od pierwszej złotówki. Plany z kreatora zawsze uwzględniają podatek Belki na rachunku głównym, "
            "żeby porównanie wariantów było rzetelne.")

with tabs[1]:
    st.markdown("**Teoria portfelowa Markowitza** – inwestor wybiera portfel na podstawie oczekiwanej stopy zwrotu i wariancji.")
    st.latex(r"E[R_p] = \mathbf{w}^\top\boldsymbol{\mu},\qquad \sigma_p^2 = \mathbf{w}^\top\boldsymbol{\Sigma}\mathbf{w},\qquad \mathbf{1}^\top\mathbf{w}=1")
    st.markdown("Granica efektywna to zbiór portfeli o minimalnej wariancji dla każdej zadanej oczekiwanej stopy zwrotu:")
    st.latex(r"\min_{\mathbf{w}}\; \mathbf{w}^\top\boldsymbol{\Sigma}\mathbf{w}\quad\text{p.w.}\quad \mathbf{w}^\top\boldsymbol{\mu}=\mu^*,\; \mathbf{1}^\top\mathbf{w}=1,\; l\le w_i\le u")
    st.markdown("**Capital Market Line (CML)** – przy możliwości pożyczania i lokowania po stopie wolnej od ryzyka optymalne są "
                "kombinacje aktywa wolnego od ryzyka i portfela stycznego (maksymalny Sharpe):")
    st.latex(r"E[R] = r_f + \frac{E[R_T]-r_f}{\sigma_T}\,\sigma")
    st.markdown("**CAPM (Capital Asset Pricing Model)** – w równowadze oczekiwana stopa aktywa zależy od ryzyka systematycznego β:")
    st.latex(r"E[R_i] = r_f + \beta_i\left(E[R_M]-r_f\right),\qquad \beta_i = \frac{\mathrm{Cov}(R_i,R_M)}{\mathrm{Var}(R_M)}")
    st.caption("Portfel rynkowy przybliżany jest wybranym indeksem akcji – to uproszczenie empiryczne.")

with tabs[2]:
    c1, c2 = st.columns(2)
    with c1:
        st.markdown("**Stopa skumulowana i CAGR** (średnioroczna geometryczna stopa zwrotu)")
        st.latex(r"R_{cum} = \prod_{t=1}^{T}(1+r_t) - 1,\qquad CAGR = (1+R_{cum})^{12/T}-1")
        st.markdown("**TWR (Time-Weighted Return – stopa ważona czasem)** – eliminuje wpływ wpłat:")
        st.latex(r"r^{TWR}_t = \frac{V_t}{V_{t-1}+CF_t}-1")
        st.markdown("**XIRR (Money-Weighted Return – stopa ważona kapitałem)**:")
        st.latex(r"\sum_{k} \frac{CF_k}{(1+XIRR)^{(d_k-d_0)/365}} = 0")
        st.markdown("**Zmienność annualizowana**")
        st.latex(r"\sigma_{rok} = \sigma_{mies}\sqrt{12}")
    with c2:
        st.markdown("**Sharpe Ratio** i **Sortino Ratio** (MAR = stopa wolna od ryzyka)")
        st.latex(r"SR = \frac{\overline{r - r_f}}{s(r-r_f)}\sqrt{12},\qquad SoR = \frac{\overline{r-r_f}}{\sqrt{\tfrac1T\sum \min(r_t-r_f,0)^2}}\sqrt{12}")
        st.markdown("**Maximum Drawdown** (największe obsunięcie od szczytu indeksu TWR)")
        st.latex(r"MDD = \min_t \left(\frac{I_t}{\max_{s\le t} I_s}-1\right)")
        st.markdown("**Beta, alfa Jensena, Tracking Error, Information Ratio**")
        st.latex(r"\alpha = 12\left[\overline{r-r_f} - \beta\,\overline{r_b-r_f}\right],\quad TE = s(r-r_b)\sqrt{12},\quad IR = \frac{12\,\overline{r-r_b}}{TE}")
    st.info("Średnia arytmetyczna ≠ geometryczna: dla zmiennych stóp geometryczna jest niższa (≈ μ − σ²/2). "
            "Do długoterminowych projekcji aplikacja używa stopy geometrycznej.", icon=":material/lightbulb:")
    st.latex(r"g = \exp\!\left(\ln(1+\mu) - \tfrac12\ln\!\left(1+\tfrac{\sigma^2}{(1+\mu)^2}\right)\right) - 1")

with tabs[3]:
    st.markdown("""
- **Equal Weight** – 1/N; nie wymaga estymacji, co ogranicza błąd estymacji.
- **Minimum Variance** – minimalizacja wᵀΣw; nie korzysta z (najmniej wiarygodnych) estymacji średnich.
- **Maximum Sharpe** – portfel styczny; bardzo wrażliwy na błędy μ.
- **Risk Parity (Equal Risk Contribution)** – równe udziały w ryzyku; rozwiązywany w postaci wypukłej (Spinu), a przy
  aktywnych ograniczeniach wag – metodą SLSQP.
- **Zadana stopa zwrotu** – minimalna wariancja przy ograniczeniu wᵀμ = μ*; aplikacja sprawdza osiągalność μ*.
""")
    st.latex(r"RC_i = w_i\frac{(\boldsymbol{\Sigma}\mathbf{w})_i}{\sigma_p},\qquad \sum_i RC_i = \sigma_p")
    st.latex(r"\min_{\mathbf{y}>0}\ \tfrac12\mathbf{y}^\top\boldsymbol\Sigma\mathbf{y} - \sum_i b_i\ln y_i,\qquad \mathbf{w}=\mathbf{y}/\mathbf{1}^\top\mathbf{y}")
    with st.expander("Kontrola numeryczna"):
        st.markdown("""
- Optymalizacja SLSQP (SciPy) z kilkoma punktami startowymi; zwracany jest status zbieżności, a brak zbieżności jest
  komunikowany użytkownikowi (nie jest ukrywany).
- Suma wag kontrolowana (|Σw − 1| < 10⁻⁴), zakaz krótkiej sprzedaży egzekwowany ograniczeniami.
- Macierz kowariancji: estymator próbkowy (nieobciążony) lub Ledoit–Wolf; dodatnia półokreśloność sprawdzana wartościami
  własnymi, w razie potrzeby rzut na stożek PSD (obcięcie ujemnych wartości własnych).
""")

with tabs[4]:
    st.markdown("""
**Backtest walk-forward.** Na każdej dacie rebalancingu parametry są estymowane wyłącznie na oknie danych kończącym się
miesiąc przed decyzją. Okres rozgrzewki (długość okna) jest wspólny dla wszystkich strategii, by porównanie dotyczyło
tego samego okresu.

**Konwencja czasu (wspólna dla całej aplikacji):** na początku miesiąca następuje wpłata/wypłata i ewentualny rebalancing,
następnie realizuje się stopa zwrotu miesiąca, a na końcu potrącana jest opłata za zarządzanie.

**Koszty:** prowizja (% obrotu) i koszt obrotu/spread (pb) naliczane od wartości transakcji; opłata za zarządzanie od
wartości portfela.

**Wyniki vs wpłaty:** TWR, CAGR, zmienność, Sharpe i MDD liczone są na stopach ważonych czasem (bez wpływu wpłat);
XIRR i zysk inwestycyjny (wartość − suma wpłat) pokazują perspektywę inwestora.

**Glide Path** – udział akcji maleje liniowo od wartości początkowej do końcowej w okresie testu.
""")
    st.warning("Optymalizacja na całym okresie i prezentowanie jej wyników jako backtestu prowadzi do look-ahead bias. "
               "W aplikacji wagi strategii estymowanych są wyznaczane wyłącznie z przeszłych danych, co weryfikuje test jednostkowy.",
               icon=":material/warning:")

with tabs[5]:
    st.markdown("""
**Model parametryczny.** Miesięczne logarytmiczne stopy zwrotu aktywów modelowane są wielowymiarowym rozkładem normalnym
(lub t-Studenta o tej samej macierzy kowariancji – „grube ogony”). Korelacje między aktywami są zachowane.

**Historyczny block bootstrap.** Losowane są bloki kolejnych miesięcy historycznych (kołowo); zachowuje to rozkład brzegowy,
korelacje i krótkookresową autokorelację, ale nie tworzy scenariuszy spoza historii.

**Reprodukowalność.** Generator `numpy.random.default_rng(seed)`; ścieżki generowane w stałych paczkach.

**Cykl życia.** Każda ścieżka przechodzi przez akumulację (wpłaty indeksowane realnie, ograniczone nadwyżką dochodu),
rozpoczęcie wypłat (w docelowym wieku, po osiągnięciu celu lub w maksymalnym wieku pracy) i dekumulację zgodną
z wybraną strategią wypłat. Sukces całego planu wymaga osiągnięcia celu kapitałowego do rozpoczęcia wypłat,
pokrycia minimalnych wydatków w każdym miesiącu wypłat i utrzymania kapitału do końca horyzontu.

**Porównanie portfeli w obu fazach.** Porównywarka używa aktywów i założeń aktywnego scenariusza. Zmienia wyłącznie
wagi aktywów, a portfele korzystają z tych samych losowań stóp zwrotu poszczególnych aktywów. W akumulacji porównujemy
dojście do wspólnego celu kapitałowego do maksymalnego wieku pracy. Wypłaty zaczynają się w wieku docelowym
od wspólnego kapitału równego celowi. Dla każdej alokacji stosujemy tę samą metodę wypłat, opartą na wymaganych
wydatkach w cenach dzisiejszych, oraz ten sam przedział wieku.
""")
    st.latex(r"\mathbf{x}_t\sim\mathcal N(\boldsymbol\mu,\boldsymbol\Sigma),\quad \mathbf{x}_t = \boldsymbol\mu + \sqrt{\tfrac{\nu-2}{\nu}}\,\frac{\mathbf{L}\mathbf{z}_t}{\sqrt{\chi^2_\nu/\nu}}\ \ (t\text{-Student})")
    st.markdown("**VaR i Expected Shortfall** – definiowane na rozkładzie skumulowanej stopy zwrotu portfela w horyzoncie H "
                "(bez przepływów) i poziomie ufności α:")
    st.latex(r"\mathrm{VaR}_{\alpha,H} = -q_{1-\alpha}(R_H),\qquad \mathrm{ES}_{\alpha,H} = -\mathbb E[R_H\mid R_H\le q_{1-\alpha}(R_H)]")
    st.markdown("**Scenariusze kryzysowe** – hipotetyczne szoki dla klas aktywów oraz historyczne okna (tylko gdy wszystkie aktywa "
                "mają dane). **Analiza wrażliwości** – zmiana jednego parametru przy tych samych ścieżkach losowych.")

with tabs[6]:
    st.markdown("""
- **Stała realna wypłata** – kwota ustalana w chwili FIRE (jako % kapitału lub równa wymaganym wydatkom) i utrzymywana realnie.
  **Reguła 4%** jest jej szczególnym przypadkiem (stopa początkowa 4%), a nie odrębnym mechanizmem.
- **Stały procent portfela** – co roku p·V_t; brak wyczerpania kapitału kosztem zmiennej konsumpcji.
- **Guardrails** (uproszczona reguła Guytona–Klingera) – korekty wypłaty po przekroczeniu korytarza wokół stopy początkowej
  i brak indeksacji po roku ze stratą.
- **Tylko dochód portfela** – wypłata dywidend i kuponów (stopa dochodu z rzeczywistych danych o wypłatach); dochód jest
  częścią stopy całkowitej, więc nie jest naliczany podwójnie.

**Miary sukcesu:** prawdopodobieństwo niewyczerpania kapitału, prawdopodobieństwo pokrycia wydatków (konsumpcja ≥ próg
× wymagane wydatki w każdym miesiącu), rozkład wieku wyczerpania, mediana majątku końcowego, łączne wypłaty, zmienność
konsumpcji i największy wymagany spadek wydatków. Dodatni kapitał nie jest tożsamy z sukcesem.

**Sequence of Returns Risk** – przy regularnych wypłatach kolejność stóp ma znaczenie: straty na początku dekumulacji
zmniejszają bazę kapitału, która później korzysta z odbicia.
""")
    st.latex(r"V_{t+1} = (V_t - W_t)(1+r_t)\quad\Rightarrow\quad V_T \ne V_0\prod(1+r_t) - \sum W_t \prod(\dots)\ \text{zależy od kolejności } r_t")

with tabs[7]:
    st.markdown("""
- **Błąd estymacji** – średnie stóp zwrotu estymowane z kilkunastu lat danych mają duży błąd standardowy; wyniki optymalizacji
  (zwłaszcza Maximum Sharpe) są na niego wrażliwe.
- **Stacjonarność** – modele zakładają stałe parametry; nie modelują zmian reżimów, stóp procentowych ani wycen.
- **Survivorship bias** – katalog obejmuje instrumenty istniejące dziś; fundusze zlikwidowane nie są uwzględnione.
- **Inflacja i stopa wolna od ryzyka** – stałe parametry, a nie historyczne szeregi. Historyczne zwroty nominalne są zamieniane na
  realne średnią inflacją okresu danych (ustawienia danych; domyślnie inflacja scenariusza), a przyszłe przepływy (obligacje,
  gotówka) – inflacją scenariusza. Symulacja nie zawiera losowej inflacji.
- **Założenia rynkowe** – oczekiwany zwrot to średnia z okresu estymacji; gdy realny zwrot po kosztach przekracza 6% rocznie albo
  wypłaty mają trwać ponad 35 lat przy SWR powyżej 3,5%, aplikacja pokazuje ostrzeżenie (reguła 4% powstała dla ok. 30 lat).
- **Podatki** – bez modułu majątku: brak podatków albo jawny, uproszczony efektywny podatek od wypłat. Po włączeniu majątku i kont
  podatki liczone są przy każdej sprzedaży (Belka, 10% z IKZE, OKI), także przy jednorazowych wydatkach, a Belka od dywidend
  i kuponów jest pobierana co roku na rachunkach opodatkowanych; uproszczony podatek od wypłat jest wtedy pomijany.
- **Długowieczność** – horyzont życia jest parametrem deterministycznym.
- **Dane demonstracyjne** są syntetyczne i służą wyłącznie ilustracji działania metod.
- **Wyniki historyczne nie są gwarancją przyszłych wyników.**
""")

with tabs[8]:
    st.markdown("""
**Źródła danych**
- Yahoo Finance za pośrednictwem biblioteki open-source *yfinance* (ceny skorygowane o dywidendy i splity, dywidendy,
  kursy walut). Biblioteka korzysta z nieoficjalnego interfejsu; dostępność i poprawność danych nie są gwarantowane.
- Dane demonstracyjne: syntetyczne (skrypt `scripts/generate_demo_data.py`).
- Import własnych danych CSV.

**Literatura** (przed cytowaniem w pracy zweryfikuj szczegóły bibliograficzne w źródle)
- Markowitz, H. (1952). Portfolio Selection. *The Journal of Finance*, 7(1).
- Sharpe, W. F. (1964). Capital Asset Prices: A Theory of Market Equilibrium under Conditions of Risk. *The Journal of Finance*, 19(3).
- Lintner, J. (1965). The Valuation of Risk Assets and the Selection of Risky Investments in Stock Portfolios and Capital Budgets. *The Review of Economics and Statistics*, 47(1).
- Sharpe, W. F. (1966). Mutual Fund Performance. *The Journal of Business*, 39(1).
- Jensen, M. C. (1968). The Performance of Mutual Funds in the Period 1945–1964. *The Journal of Finance*, 23(2).
- Sortino, F. A., Price, L. N. (1994). Performance Measurement in a Downside Risk Framework. *The Journal of Investing*, 3(3).
- Bengen, W. P. (1994). Determining Withdrawal Rates Using Historical Data. *Journal of Financial Planning*, 7(4).
- Cooley, P. L., Hubbard, C. M., Walz, D. T. (1998). Retirement Savings: Choosing a Withdrawal Rate That Is Sustainable. *AAII Journal*, 20(2).
- Guyton, J. T., Klinger, W. J. (2006). Decision Rules and Maximum Initial Withdrawal Rates. *Journal of Financial Planning*, 19(3).
- Artzner, P., Delbaen, F., Eber, J.-M., Heath, D. (1999). Coherent Measures of Risk. *Mathematical Finance*, 9(3).
- Ledoit, O., Wolf, M. (2004). A Well-Conditioned Estimator for Large-Dimensional Covariance Matrices. *Journal of Multivariate Analysis*, 88(2).
- Künsch, H. R. (1989). The Jackknife and the Bootstrap for General Stationary Observations. *The Annals of Statistics*, 17(3).
- Maillard, S., Roncalli, T., Teïletche, J. (2010). The Properties of Equally Weighted Risk Contribution Portfolios. *The Journal of Portfolio Management*, 36(4).
- DeMiguel, V., Garlappi, L., Uppal, R. (2009). Optimal Versus Naive Diversification: How Inefficient Is the 1/N Portfolio Strategy? *The Review of Financial Studies*, 22(5).
- Robin, V., Dominguez, J. (1992). *Your Money or Your Life*. Viking.
- Bodie, Z., Kane, A., Marcus, A. J. *Investments*. McGraw-Hill (wydania kolejne).
- Elton, E. J., Gruber, M. J., Brown, S. J., Goetzmann, W. N. *Modern Portfolio Theory and Investment Analysis*. Wiley (wydania kolejne).
""")

with tabs[9]:
    st.markdown("""
Po włączeniu strony **Majątek i konta** silnik cyklu życia prowadzi osobne „kubełki” majątku: portfel główny, bufor gotówkowy,
rachunki opodatkowane, IKE, IKZE, PPK, PPE, OKI, obligacje skarbowe i metale szlachetne. Wszystkie konta poza kruszcami
i obligacjami skarbowymi inwestują w portfel scenariusza (ta sama stopa zwrotu i koszty), kruszce – zgodnie z ceną złota (wspólna
symulacja z portfelem, więc korelacja jest zachowana), obligacje skarbowe – według oprocentowania serii (ścieżka deterministyczna).
Cel FIRE porównywany jest z **majątkiem netto po podatkach należnych przy wypłacie**.

| Konto | Dostęp | Podatek przy wypłacie | Uwagi (stan prawny 2026) |
|---|---|---|---|
| Rachunek maklerski | zawsze | 19% od zysku nominalnego | podstawa w złotych nominalnych – inflacja jest opodatkowana |
| IKE | od 60 lat | 0% | wcześniejszy zwrot możliwy (19% od zysku); limit 28 260 zł |
| IKZE | od 65 lat | 10% od kwoty | wpłata obniża PIT; limit 11 304 zł (JDG 16 956 zł) |
| PPK | od 60 lat | 0% | 25% jednorazowo + 75% w 120 ratach; dopłata roczna 240 zł |
| PPE | od 60 lat | 0% | składka pracodawcy do 7% wynagrodzenia |
| OKI | zawsze (od 2027) | brak podatku Belki | podatek od wartości: 0,85% w 2027 r., od 2028 r. 19% stopy referencyjnej NBP (min. 0,1%), od średniej ponad 100 000 zł |
| Kruszce | zawsze | 0% po 6 mies. | sprzedaż po cenie skupu (spread) |
| Obligacje skarbowe | zawsze | 19% od odsetek (pobierane przy kuponie / wykupie) | opłata za wcześniejszy wykup; w IKE-Obligacje jak IKE |
""")
    st.markdown("**Podatek Belki przy częściowej sprzedaży** – zysk przypada na sprzedawaną część proporcjonalnie (metoda średniej "
                "ceny nabycia), a podstawa kosztowa w ujęciu realnym maleje z inflacją:")
    st.latex(r"N = G\left(1 - \tau\,\max\!\left(1-\tfrac{B_t}{V_t},0\right)\right),\qquad B_{t+1}=\frac{B_t\,(1-G/V_t)}{1+\pi_m}")
    st.markdown("**OKI** – roczny podatek od średniej wartości aktywów; kwota wolna dotyczy tylko udziału *q* aktywów kwalifikowanych:")
    st.latex(r"T_{OKI} = \tau_{OKI}\left[\max(q\,\bar V - K, 0) + (1-q)\,\bar V\right]")
    st.markdown("""
**Obligacje skarbowe** (oferta MF z listopada 2026, parametry edytowalne – aplikacja nie pobiera danych na żywo):

| Seria | Okres | Oprocentowanie | Odsetki | Opłata za wykup (zł / 100 zł) |
|---|---|---|---|---|
| OTS | 3 mies. | stałe 2,00% | przy wykupie | — |
| ROR | 1 rok | stopa ref. NBP + 0,00% (1. mies. 4,00%) | co miesiąc | 0,50 |
| DOR | 2 lata | stopa ref. NBP + 0,15% (1. mies. 4,15%) | co miesiąc | 0,70 |
| TOS | 3 lata | stałe 4,40% | kapitalizacja | 1,00 |
| COI | 4 lata | 1. rok 4,75%, potem CPI + 1,50% | co rok | 2,00 |
| EDO | 10 lat | 1. rok 5,35%, potem CPI + 2,00% | kapitalizacja | 3,00 |
| ROS | 6 lat (800+) | 1. rok 5,00%, potem CPI + 2,00% | kapitalizacja | 2,00 |
| ROD | 12 lat (800+) | 1. rok 5,60%, potem CPI + 2,50% | kapitalizacja | 3,00 |

Dla obligacji z kuponem podatek Belki pobierany jest od każdej wypłaty odsetek, a resztę reinwestujemy. Dla obligacji
kapitalizowanych wartość po podatku w miesiącu *m* okresu to:
""")
    st.latex(r"W_m = P\left(1 + (1-\tau)\left(\prod_{i\le m}(1+r_i) - 1\right)\right),\qquad r_{rok\,k}=\begin{cases}r_1 & k=1\\ \max(\pi,0)+\mu & k>1\end{cases}")
    st.markdown("""
Po wykupie kwota netto jest odnawiana w tej samej serii. Obecne obligacje i każdy zakup traktujemy jak nowy okres od dziś
(premia za 1. rok starszych obligacji jest pomijana); inflacja i stopa NBP są stałe w czasie, więc realna ścieżka obligacji jest
taka sama na wszystkich ścieżkach Monte Carlo (obligacje zmniejszają zmienność majątku, ale nie oddają ryzyka zmiany inflacji).
Opłata za wcześniejszy wykup jest odliczana przy sprzedaży i w wycenie netto, ale nie więcej niż naliczone (niewypłacone) odsetki
i nie w miesiącu wykupu. Źródło: listy emisyjne MF, obligacjeskarbowe.pl.

**Kolejność wypłat:** bufor gotówkowy (po roku ze stratą) → portfel główny → gotówka → rachunki opodatkowane → obligacje skarbowe →
OKI → kruszce → IKE (w tym IKE-Obligacje) → PPE → IKZE. PPK jest wypłacane automatycznie do portfela głównego od 60. roku życia (o ile nastąpiło już FIRE).
Przed wiekiem dostępu – jeśli dopuszczono – IKE służy jako ostateczne źródło (zwrot z podatkiem od zysku).

**Luka płynnościowa** – zdarzenie, w którym po FIRE wydatki nie są pokryte (poniżej minimalnego poziomu), choć część majątku jest
zablokowana na kontach emerytalnych. Jej prawdopodobieństwo w Monte Carlo pokazuje Laboratorium ryzyka. To kluczowe dla pytania
badawczego: strategia optymalna w akumulacji (maksymalizacja ulg podatkowych IKE/IKZE/PPK) może nie być optymalna po FIRE przed 60. r.ż.

**Uproszczenia:** składka pracodawcy do PPK/PPE nie zwiększa PIT pracownika; limity IKE/IKZE i kwota wolna OKI są stałe realnie
(ustawa o OKI: 100 000 zł stałe do 2029 r., później indeksowane); OKI – średnia z wartości na koniec miesięcy; wynajem to stały
realny dochód netto (ryczałt, pustostany, koszty) – wartość nieruchomości nie jest częścią kapitału FIRE; oboje małżonkowie przechodzą
na FIRE jednocześnie; nie modelujemy wcześniejszej wypłaty z IKZE i PPK ani wypłaty transferowej.

**Źródła:** ustawa z 20.04.2004 o indywidualnych kontach emerytalnych oraz indywidualnych kontach zabezpieczenia emerytalnego;
ustawa z 4.10.2018 o pracowniczych planach kapitałowych; ustawa z 20.04.2004 o pracowniczych programach emerytalnych;
ustawa z 3.07.2026 o osobistych kontach inwestycyjnych (Dz.U. 2026 poz. 1098); obwieszczenia MRPiPS o limitach wpłat na 2026 r.
(M.P. 2025 poz. 1155, 1156); art. 10 ust. 1 pkt 8 i art. 30a ustawy o PIT.
""")
