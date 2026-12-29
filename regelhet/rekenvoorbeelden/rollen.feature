# language: nl
# Worked examples for the tests. All people, organisations and facts in them are invented.
Functionaliteit: Elke wijziging van een rol staat in de administratie

  Achtergrond:
    Gegeven een lege administratie op 2027-03-01

  Scenario: Een rol staat vast met wie haar gaf en namens wie
    Gegeven "persoon-1" geeft "persoon-2" de rol "team" namens "moza"
    Dan is de laatste rol van "persoon-2" "team" namens "moza", gegeven door "persoon-1" op 2027-03-01

  Scenario: Een nieuwe rol komt in de plaats van de vorige, en die blijft staan
    Gegeven "persoon-1" geeft "persoon-2" de rol "team" namens "moza"
    En "persoon-1" geeft "persoon-3" de rol "beheerder" namens "moza"
    En "persoon-3" geeft "persoon-2" de rol "meelezer" namens "bzk"
    Dan is de laatste rol van "persoon-2" "meelezer" namens "bzk", gegeven door "persoon-3" op 2027-03-01
    En had "persoon-2" eerder de rol "team"

  Scenario: Een rol die eerder is gegeven, is later vast te leggen
    Gegeven Grip legt vast dat "persoon-1" op 2027-01-15 "persoon-2" de rol "team" gaf namens "moza"
    Dan is de laatste rol van "persoon-2" "team" namens "moza", gegeven door "persoon-1" op 2027-01-15

  Scenario: Dezelfde wijziging die nog eens wordt verstuurd, staat er één keer
    Gegeven "persoon-1" geeft "persoon-2" de rol "team" namens "moza"
    En dezelfde wijziging wordt nog eens verstuurd
    Dan staat er 1 rol in de administratie

  Scenario: Een rol verandert niets aan het budget
    Gegeven de structurele toekenning "TK-1" met 1.000,00 euro voor 2027
    En MOZa heeft het budget van 2027 opgevraagd
    En "persoon-1" geeft "persoon-2" de rol "team" namens "moza"
    Als MOZa het budget van 2027 opvraagt
    Dan is er niets veranderd aan het budget

  Abstract Scenario: Wat niet klopt, wordt geweigerd
    Als Grip een rol vastlegt met deze fout: <fout>
    Dan weigert RegelHet
    En is hetzelfde feit zonder de fout wel vast te leggen

    Voorbeelden:
      | fout                               |
      | een lege vastlegger                |
      | zonder vastlegger                  |
      | een lege rol van de vastlegger     |
      | een leeg namens wie                |
      | een leeg kenmerk                   |
      | zonder kenmerk                     |
      | een lege persoon                   |
      | zonder persoon                     |
      | een lege organisatie               |
      | zonder organisatie                 |
      | een lege rol                       |
      | zonder rol                         |
      | een rol die niet bestaat           |
      | een rol met een hoofdletter        |
      | zonder dag waarop zij is toegekend |
      | een leeg toegekend door            |
      | zonder toegekend door              |
      | een naam erbij                     |
      | een verwijzing naar een andere rol |
