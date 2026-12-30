# language: nl
# Worked examples for the tests. All people, organisations and facts in them are invented.
Functionaliteit: Elke wijziging van een rol staat in de administratie

  Achtergrond:
    Gegeven een lege administratie op 2027-03-01

  Scenario: Een rol staat vast met wie haar gaf en namens wie
    Gegeven "persoon-1" geeft "persoon-2" de rol "team" namens "moza"
    Dan is de laatste rol van "persoon-2" "team" namens "moza", gegeven door "persoon-1" op 2027-03-01

  Scenario: Een persoon heeft meer rollen, en een nieuwe rol laat de andere staan
    Gegeven "persoon-1" geeft "persoon-2" de rol "team" namens "moza"
    En "persoon-1" geeft "persoon-2" de rol "meelezer" met budgetinzage "alleen_totalen" namens "bzk"
    Dan heeft "persoon-2" de rollen "team namens moza, meelezer namens bzk"

  Scenario: Een rol eindigt, en de andere rollen van die persoon blijven
    Gegeven "persoon-1" geeft "persoon-2" de rol "team" namens "moza"
    En "persoon-1" geeft "persoon-2" de rol "meelezer" namens "bzk"
    En "persoon-3" beëindigt de rol "team" van "persoon-2"
    Dan heeft "persoon-2" de rollen "meelezer namens bzk"
    En is de rol "team" van "persoon-2" beëindigd door "persoon-3" op 2027-03-01

  Scenario: Een rol die eerder is beëindigd, is later vast te leggen
    Gegeven "persoon-1" geeft "persoon-2" de rol "team" namens "moza"
    En Grip legt vast dat "persoon-3" op 2027-02-20 de rol "team" van "persoon-2" beëindigde
    Dan heeft "persoon-2" de rollen ""
    En is de rol "team" van "persoon-2" beëindigd door "persoon-3" op 2027-02-20

  Scenario: Een rol die is beëindigd, is opnieuw te geven
    Gegeven "persoon-1" geeft "persoon-2" de rol "team" namens "moza"
    En "persoon-1" beëindigt de rol "team" van "persoon-2"
    En "persoon-1" geeft "persoon-2" de rol "team" namens "moza"
    Dan heeft "persoon-2" de rollen "team namens moza"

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
    En "persoon-1" beëindigt de rol "team" van "persoon-2"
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
      | een rol die niet meer bestaat      |
      | zonder budgetinzage                |
      | een lege budgetinzage              |
      | een budgetinzage die niet bestaat  |
      | een beheerder die niet alles ziet  |
      | zonder dag waarop zij is toegekend |
      | een leeg toegekend door            |
      | zonder toegekend door              |
      | een naam erbij                     |
      | een verwijzing naar een andere rol |

  Abstract Scenario: Welke rol met welke budgetinzage kan
    Gegeven "persoon-1" geeft "persoon-2" de rol "<rol>" met budgetinzage "<budgetinzage>" namens "moza"
    Dan staat er 1 rol in de administratie

    Voorbeelden:
      | rol       | budgetinzage         |
      | beheerder | alles                |
      | team      | alles                |
      | team      | zonder_functieregels |
      | team      | alleen_totalen       |
      | meelezer  | alles                |
      | meelezer  | zonder_functieregels |
      | meelezer  | alleen_totalen       |

  Abstract Scenario: Een einde dat niet klopt, wordt geweigerd
    Als Grip het einde van een rol vastlegt met deze fout: <fout>
    Dan weigert RegelHet
    En is hetzelfde feit zonder de fout wel vast te leggen

    Voorbeelden:
      | fout                                |
      | een lege vastlegger                 |
      | zonder vastlegger                   |
      | een lege rol van de vastlegger      |
      | een leeg namens wie                 |
      | een leeg beëindigd door             |
      | zonder beëindigd door               |
      | zonder dag van beëindiging          |
      | een naam erbij                      |
      | zonder verwijzing                   |
      | een verwijzing naar een ander einde |
      | een verwijzing naar een claim       |
