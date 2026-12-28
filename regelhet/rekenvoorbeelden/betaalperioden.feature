# language: nl
# Worked examples for the tests. All facts and amounts in them are invented.
Functionaliteit: De prognose zegt wat er in het jaar wordt betaald en wat er overblijft

  Achtergrond:
    Gegeven een lege administratie op 2027-03-01
    En de structurele toekenning "TK-1" met 1.000,00 euro voor 2027 en 500,00 euro voor 2028

  Scenario: Zonder claims blijft het hele budget over
    Als MOZa het budget van 2027 opvraagt
    Dan wordt in het jaar 0,00 euro betaald en blijft 1.000,00 euro over
    En zijn er geen claims zonder periode

  Scenario: Een claim die in het jaar wordt betaald
    Gegeven de opdracht "C-1" voor 2027, geschat op 100,25 euro
    En de betaalperioden bij "C-1": 100,25 euro van 2027-04-01 tot en met 2027-04-30
    Als MOZa het budget van 2027 opvraagt
    Dan wordt in het jaar 100,25 euro betaald en blijft 899,75 euro over
    En wordt in een ander jaar 0,00 euro betaald
    En is 0,00 euro niet en 0,00 euro te veel ingedeeld
    En zijn er geen claims zonder periode
    En is het beschikbare bedrag 899,75 euro

  Scenario: Een claim zonder periode staat apart
    Gegeven de opdracht "C-1" voor 2027, geschat op 100,00 euro
    En de betaalperioden bij "C-1": 100,00 euro van 2027-04-01 tot en met 2027-04-30
    En de uitgave "C-2" voor 2027, geschat op 30,00 euro
    En de opdracht "C-3" voor 2027, geschat op 40,00 euro
    En de opdrachtbrief bij "C-3" van 45,00 euro
    Als MOZa het budget van 2027 opvraagt
    Dan wordt in het jaar 100,00 euro betaald en blijft 900,00 euro over
    En zijn de claims zonder periode "C-2, C-3", samen 75,00 euro
    En is het beschikbare bedrag 825,00 euro

  Scenario: Een opdracht die in delen wordt betaald
    Gegeven de opdracht "C-1" voor 2027, geschat op 100,00 euro
    En de betaalperioden bij "C-1": 25,00 euro van 2027-01-01 tot en met 2027-03-31 en 35,00 euro van 2027-04-01 tot en met 2027-06-30 en 40,00 euro van 2028-01-01 tot en met 2028-03-31
    En de opdracht "C-2" voor 2027, geschat op 10,00 euro
    En de betaalperioden bij "C-2": 4,00 euro van 2027-05-01 tot en met 2027-05-01 en 6,00 euro van 2028-05-01 tot en met 2028-05-01
    Als MOZa het budget van 2027 opvraagt
    Dan wordt in het jaar 64,00 euro betaald en blijft 936,00 euro over
    En wordt in een ander jaar 46,00 euro betaald
    En wordt van "C-1" 60,00 euro in het jaar betaald, 40,00 euro in een ander jaar en is 0,00 euro niet en 0,00 euro te veel ingedeeld
    En wordt van "C-2" 4,00 euro in het jaar betaald, 6,00 euro in een ander jaar en is 0,00 euro niet en 0,00 euro te veel ingedeeld

  Scenario: Een periode over de jaargrens telt in het jaar waarin zij eindigt
    Gegeven de opdracht "C-1" voor 2027, geschat op 100,00 euro
    En de betaalperioden bij "C-1": 60,00 euro van 2026-12-01 tot en met 2027-01-31 en 40,00 euro van 2027-12-01 tot en met 2028-01-31
    Als MOZa het budget van 2027 opvraagt
    Dan wordt in het jaar 60,00 euro betaald en blijft 940,00 euro over
    En wordt in een ander jaar 40,00 euro betaald
    En wordt niets betaald op het budget van een ander jaar
    Als MOZa het budget van 2028 opvraagt
    Dan wordt in het jaar 0,00 euro betaald en blijft 500,00 euro over
    En wordt 40,00 euro betaald op het budget van een ander jaar, uit "C-1"

  Scenario: De laatste en de eerste dag van het jaar
    Gegeven de opdracht "C-1" voor 2027, geschat op 100,00 euro
    En de betaalperioden bij "C-1": 60,00 euro van 2027-12-01 tot en met 2027-12-31 en 40,00 euro van 2027-12-31 tot en met 2028-01-01
    Als MOZa het budget van 2027 opvraagt
    Dan wordt in het jaar 60,00 euro betaald en blijft 940,00 euro over

  Scenario: Wat op een ander budget wordt betaald, telt per claim
    Gegeven de opdracht "C-1" voor 2027, geschat op 100,00 euro
    En de betaalperioden bij "C-1": 10,00 euro van 2028-01-01 tot en met 2028-01-31 en 20,00 euro van 2028-02-01 tot en met 2028-02-28 en 70,00 euro van 2027-02-01 tot en met 2027-02-28
    En de uitgave "C-2" voor 2027, geschat op 5,00 euro
    En de betaalperioden bij "C-2": 5,00 euro van 2028-01-01 tot en met 2028-01-31
    En de uitgave "C-3" voor 2027, geschat op 7,00 euro
    En de betaalperioden bij "C-3": 7,00 euro van 2027-01-01 tot en met 2027-01-31
    En de uitgave "C-4" voor 2028, geschat op 9,00 euro
    En de betaalperioden bij "C-4": 9,00 euro van 2028-01-01 tot en met 2028-01-31
    Als MOZa het budget van 2028 opvraagt
    Dan wordt 35,00 euro betaald op het budget van een ander jaar, uit "C-1, C-2"
    En wordt in het jaar 9,00 euro betaald en blijft 491,00 euro over

  Scenario: Een uitgave die uit een opdracht wordt betaald, telt niet mee in de prognose
    Gegeven de opdracht "C-1" voor 2027, geschat op 100,00 euro
    En de uitgave "C-2" voor 2027, geschat op 30,00 euro, betaald uit "C-1"
    En de betaalperioden bij "C-2": 10,00 euro van 2027-04-01 tot en met 2027-04-30 en 20,00 euro van 2027-12-01 tot en met 2028-01-31
    En de uitgave "C-3" voor 2027, geschat op 40,00 euro, betaald uit "C-1"
    Als MOZa het budget van 2027 opvraagt
    Dan wordt in het jaar 0,00 euro betaald en blijft 1.000,00 euro over
    En zijn de claims zonder periode "C-1", samen 100,00 euro
    Als MOZa het budget van 2028 opvraagt
    Dan wordt niets betaald op het budget van een ander jaar

  Scenario: Een uitgave telt weer mee in de prognose zodra de opdracht is ingetrokken
    Gegeven de opdracht "C-1" voor 2027, geschat op 100,00 euro
    En de uitgave "C-2" voor 2027, geschat op 30,00 euro, betaald uit "C-1"
    En de betaalperioden bij "C-2": 10,00 euro van 2027-04-01 tot en met 2027-04-30 en 20,00 euro van 2027-12-01 tot en met 2028-01-31
    En de intrekking van de claim "C-1"
    Als MOZa het budget van 2028 opvraagt
    Dan wordt 20,00 euro betaald op het budget van een ander jaar, uit "C-2"
    Als MOZa het budget van 2027 opvraagt
    Dan wordt in het jaar 10,00 euro betaald en blijft 990,00 euro over

  Scenario: Een uitgave telt weer mee in de prognose zodra de opdracht naar een ander jaar gaat
    Gegeven de opdracht "C-1" voor 2027, geschat op 100,00 euro
    En de uitgave "C-2" voor 2027, geschat op 30,00 euro, betaald uit "C-1"
    En de betaalperioden bij "C-2": 30,00 euro van 2027-12-01 tot en met 2028-01-31
    En de correctie van de claim "C-1" naar 100,00 euro voor 2028
    Als MOZa het budget van 2028 opvraagt
    Dan wordt 30,00 euro betaald op het budget van een ander jaar, uit "C-2"

  Scenario: Een gewijzigde claim die is ingetrokken, laat de prognose van de andere claims staan
    Gegeven de opdracht "C-1" voor 2027, geschat op 100,00 euro
    En de betaalperioden bij "C-1": 100,00 euro van 2027-12-01 tot en met 2028-01-31
    En de opdracht "C-2" voor 2027, geschat op 30,00 euro
    En de wijziging van de claim "C-2" naar 20,00 euro voor 2027
    En de intrekking van de claim "C-2"
    Als MOZa het budget van 2028 opvraagt
    Dan wordt 100,00 euro betaald op het budget van een ander jaar, uit "C-1"

  Scenario: Delen die niet optellen tot het bedrag van de claim
    Gegeven de opdracht "C-1" voor 2027, geschat op 100,00 euro
    En de betaalperioden bij "C-1": 100,00 euro van 2027-04-01 tot en met 2027-04-30
    En de opdrachtbrief bij "C-1" van 110,00 euro
    En de opdracht "C-2" voor 2027, geschat op 50,00 euro
    En de betaalperioden bij "C-2": 33,00 euro van 2027-04-01 tot en met 2027-04-30 en 20,00 euro van 2028-01-01 tot en met 2028-01-31
    Als MOZa het budget van 2027 opvraagt
    Dan wordt van "C-1" 100,00 euro in het jaar betaald, 0,00 euro in een ander jaar en is 10,00 euro niet en 0,00 euro te veel ingedeeld
    En wordt van "C-2" 33,00 euro in het jaar betaald, 20,00 euro in een ander jaar en is 0,00 euro niet en 3,00 euro te veel ingedeeld
    En is 10,00 euro niet en 3,00 euro te veel ingedeeld
    En is het beschikbare bedrag 840,00 euro

  Abstract Scenario: Een nieuwe tabel vervangt de vorige
    Gegeven de opdracht "C-1" voor 2027, geschat op 100,00 euro
    En de betaalperioden bij "C-1": 50,00 euro van 2027-04-01 tot en met 2027-04-30 en 50,00 euro van 2027-05-01 tot en met 2027-05-31
    En de <soort> van de betaalperioden bij "C-1": 30,00 euro van 2027-06-01 tot en met 2027-06-30 en 70,00 euro van 2028-01-01 tot en met 2028-01-31
    Als MOZa het budget van 2027 opvraagt
    Dan wordt in het jaar 30,00 euro betaald en blijft 970,00 euro over
    En wordt in een ander jaar 70,00 euro betaald
    En is het beschikbare bedrag 900,00 euro

    Voorbeelden:
      | soort     |
      | wijziging |
      | correctie |

  Scenario: Na een ingetrokken tabel staat de claim weer apart
    Gegeven de opdracht "C-1" voor 2027, geschat op 100,00 euro
    En de betaalperioden bij "C-1": 50,00 euro van 2027-04-01 tot en met 2027-04-30 en 50,00 euro van 2028-01-01 tot en met 2028-01-31
    En de correctie van de betaalperioden bij "C-1": 40,00 euro van 2027-04-01 tot en met 2027-04-30 en 60,00 euro van 2028-01-01 tot en met 2028-01-31
    En de opdracht "C-2" voor 2027, geschat op 10,00 euro
    En de intrekking van de claim "C-2"
    En de intrekking van de betaalperioden bij "C-1"
    Als MOZa het budget van 2027 opvraagt
    Dan zijn de claims zonder periode "C-1", samen 100,00 euro
    Als MOZa het budget van 2028 opvraagt
    Dan wordt niets betaald op het budget van een ander jaar
    Gegeven de betaalperioden bij "C-1": 100,00 euro van 2027-04-01 tot en met 2027-04-30
    Als MOZa het budget van 2027 opvraagt
    Dan wordt in het jaar 100,00 euro betaald en blijft 900,00 euro over

  Scenario: Een ingetrokken claim neemt haar betaalperioden mee
    Gegeven de opdracht "C-1" voor 2027, geschat op 100,00 euro
    En de betaalperioden bij "C-1": 50,00 euro van 2027-04-01 tot en met 2027-04-30 en 50,00 euro van 2028-01-01 tot en met 2028-01-31
    En de intrekking van de claim "C-1"
    Als MOZa het budget van 2027 opvraagt
    Dan wordt in het jaar 0,00 euro betaald en blijft 1.000,00 euro over
    Als MOZa het budget van 2028 opvraagt
    Dan wordt niets betaald op het budget van een ander jaar

  Scenario: De betaalperioden volgen de claim naar een ander jaar
    Gegeven de opdracht "C-1" voor 2027, geschat op 100,00 euro
    En de betaalperioden bij "C-1": 100,00 euro van 2027-12-01 tot en met 2027-12-31
    En de correctie van de claim "C-1" naar 100,00 euro voor 2028
    Als MOZa het budget van 2028 opvraagt
    Dan wordt in het jaar 0,00 euro betaald en blijft 500,00 euro over
    En wordt in een ander jaar 100,00 euro betaald
    Als MOZa het budget van 2027 opvraagt
    Dan wordt 100,00 euro betaald op het budget van een ander jaar, uit "C-1"

  Abstract Scenario: RegelHet weigert betaalperioden die niet kloppen
    Als MOZa betaalperioden vastlegt met deze fout: <fout>
    Dan weigert RegelHet
    En is hetzelfde feit zonder de fout wel vast te leggen

    Voorbeelden:
      | fout                                                    |
      | zonder bron                                             |
      | met een naam in een deel                                |
      | zonder verwijzing                                       |
      | met een verwijzing naar een grondslag                   |
      | bij een ingetrokken claim                               |
      | bij een claim die ze al heeft                           |
      | zonder tabel                                            |
      | met een lege tabel                                      |
      | zonder begindag                                         |
      | zonder einddag                                          |
      | met een einddag die niet bestaat                        |
      | met een einddag voor de begindag                        |
      | met een begindag voor 2000                              |
      | met een einddag na 2100                                 |
      | zonder bedrag                                           |
      | met een bedrag van nul                                  |
      | met een halve cent                                      |
      | boven tien miljard euro                                 |
      | met een tweede deel dat niet klopt                      |
      | een wijziging zonder verwijzing                         |
      | een wijziging die naar de claim verwijst                |
      | een wijziging met een lege tabel                        |
      | een wijziging bij een ingetrokken claim                 |
      | een correctie met een lege tabel                        |
      | een correctie van een ingetrokken tabel                 |
      | een correctie van een tabel die is vervangen            |
