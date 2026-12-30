---
{
  "schema": "wellmanifest.docs/document/v1",
  "id": "policy-engine-comparison",
  "kind": "analysis",
  "version": 1,
  "title": "Policy DSL, GoRules ZEN i OPA dają te same decyzje, gdy silnik najpierw sprawdza dane",
  "status": "proposed",
  "owner": "wellmanifest/policy-dsl",
  "scope": "repository",
  "created": "2026-12-30",
  "updated": "2026-12-30",
  "review_after": "2027-03-30",
  "source_revision": "f14f2df4e705eeac8efcb7f51356efcb17fec769",
  "affected_repositories": [
    "wellmanifest/policy-dsl"
  ],
  "evidence": [
    "repo://docs/evidence/policy-engine-comparison.json",
    "repo://docs/evidence/policy_engine_comparison.py"
  ]
}
---

# Policy DSL, GoRules ZEN i OPA dają te same decyzje, gdy silnik najpierw sprawdza dane

<!-- docs:section question -->
## Pytanie i rezultat

Sprawdzono, czy dwa istniejące silniki reguł wydają te same rozstrzygnięcia i uzasadnienia co silniki wzorcowe Policy DSL, i co robią przy niepewnych danych.

| Silnik | Znane przypadki (1366) | Niepewne dane (43) | Zezwolenie mimo niepewnych danych |
|---|---|---|---|
| OPA 1.23.3, same reguły | 1366 | 0 | **3** |
| ZEN 2.1.8, same reguły | 1366 | 0 | **5** |
| OPA ze schematem wejścia | 1366 | 43 | 0 |
| ZEN ze schematem wejścia | 1366 | 43 | 0 |

Liczby w dwóch środkowych kolumnach to odpowiedzi identyczne z wzorcem.

**Kryterium jest spełnione tylko z kontrolą wejścia.** Bez niej żaden z tych silników nie zgłasza niepewności. Rekomendacja: zostawić silniki wzorcowe, a ZEN i OPA traktować jako niezależny sprawdzian.

<!-- docs:section scope -->
## Zakres

- **Profile:** `device` (7 reguł) i `sales` (4 reguły). Profile `offer-studio` i `service-composition` nie były porównane.

<!-- docs:section method -->
## Metoda

- **Wspólne źródło.** Warunki i akcje obu silników powstają z Policy IR, więc żadnej reguły nie przepisano ręcznie. Każdy silnik sam składa całą decyzję.
- **Porównywane pola:** decyzja, dozwolone operacje, zakazy, wymogi, zapisane wartości i lista trafionych reguł w kolejności.
- **Znane przypadki:** pełna siatka 1350 wejść urządzenia i 16 wejść sprzedaży.
- **Niepewne dane:** pole brakujące, puste (`null`), z nieznaną wartością albo złego typu. Wzorzec odrzuca takie wejście. Porównanie zapisuje to jako `UNKNOWN_INPUT`.

<!-- docs:section facts -->
## Ustalenia

Skąd biorą się błędne zezwolenia w profilu `device`:

- **OPA:** gdy brakuje `CONSENT`, czasu skanowania albo okna, warunek zakazu jest nieokreślony. Zakaz nie działa, więc skanowanie jest dozwolone.
- **ZEN:** porównanie liczby z czymś, co liczbą nie jest, daje fałsz. Zakaz dla `SCAN_TTL_SECONDS` nie działa.

Znaleziono też niejednoznaczność Policy DSL. `REQUIRE LOCAL_AUTHORITY` w profilu `device` oznacza nazwę wymogu, a w profilu `sales` ten sam zapis zostałby odczytany jako wartość symbolu. Pierwsze tłumaczenie podało przez to błędne uzasadnienie w 675 przypadkach, choć decyzje były zgodne.

<!-- docs:section evidence -->
## Dowody

- [Wyniki z listą różnic](../evidence/policy-engine-comparison.json) i [skrypt](../evidence/policy_engine_comparison.py). Lista podaje najwyżej 40 różnic na grupę.
- Polecenie: `python docs/evidence/policy_engine_comparison.py --opa OPA --result PLIK`. Wymaga pakietu `zen-engine`. Skrót pliku OPA zgadzał się z opublikowanym.
- Próba trwa około 10 s i nie używa sieci.

<!-- docs:section hypotheses -->
## Hipotezy

- Pozostałe profile zachowają się tak samo, bo używają tych samych operatorów. Nie sprawdzono tego.

<!-- docs:section limitations -->
## Ograniczenia

- Reguły sprzedaży porównano po normalizacji kodu promocji. Samej normalizacji nie tłumaczono.
- Nie zmierzono wydajności ani zachowania przy równoczesnych zapytaniach.
- Decyzja silnika pozostaje opisem. Nie nadaje uprawnień i niczego nie wykonuje.

<!-- docs:section recommendations -->
## Rekomendacje

- Właściciel rozstrzyga, czy nazwa w akcji jest napisem, czy symbolem. Potem trzeba to zapisać w specyfikacji.
- Każde wdrożenie w ZEN lub OPA musi zaczynać się od kontroli schematu wejścia.
- Wycofanie: usunąć trzy pliki tego raportu. Żaden profil ani silnik się nie zmienił.
