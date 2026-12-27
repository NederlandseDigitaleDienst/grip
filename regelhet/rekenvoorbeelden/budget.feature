# language: nl
# Worked examples for the tests. All facts and amounts in them are invented.
Functionaliteit: Het budget van MOZa volgt uit de toekenningen van BZK

  Achtergrond:
    Gegeven een lege administratie op 2026-12-01

  Scenario: Een lege administratie heeft geen budget
    Als MOZa het budget van 2027 opvraagt
    Dan is het budget 0,00 euro
    En is het indicatieve budget 0,00 euro
    En vervalt na dit jaar 0,00 euro
    En is de tabel leeg

  Scenario: Structureel en incidenteel budget tellen op
    Gegeven de structurele toekenning "TK-1" met 1.000.000,00 euro voor 2027
    En de incidentele toekenning "TK-2" tot en met 2027-12-31 met 250.000,50 euro voor 2027
    Als MOZa het budget van 2027 opvraagt
    Dan is het budget 1.250.000,50 euro
    En is het structurele budget 1.000.000,00 euro
    En is het incidentele budget 250.000,50 euro
    En bestaat de tabel uit "TK-1, TK-2"

  Abstract Scenario: Elk jaar heeft zijn eigen bedrag
    Gegeven de structurele toekenning "TK-1" met 100.000,00 euro voor 2026 en 90.000,01 euro voor 2027 en 80.000,00 euro voor 2028
    Als MOZa het budget van <jaar> opvraagt
    Dan is het budget <bedrag> euro

    Voorbeelden:
      | jaar | bedrag     |
      | 2026 | 100.000,00 |
      | 2027 | 90.000,01  |
      | 2028 | 80.000,00  |
      | 2029 | 0,00       |

  Scenario: Incidenteel budget telt nog mee in het jaar van de einddatum
    Gegeven de incidentele toekenning "TK-1" tot en met 2027-01-01 met 60.000,00 euro voor 2027
    Als MOZa het budget van 2027 opvraagt
    Dan is het budget 60.000,00 euro
    En vervalt na dit jaar 60.000,00 euro
    En vervalt "TK-1" na dit jaar

  Scenario: Incidenteel budget dat doorloopt, vervalt nog niet
    Gegeven de incidentele toekenning "TK-1" tot en met 2028-12-31 met 60.000,00 euro voor 2027
    Als MOZa het budget van 2027 opvraagt
    Dan is het budget 60.000,00 euro
    En vervalt na dit jaar 0,00 euro
    En vervalt "TK-1" niet na dit jaar

  Scenario: Incidenteel budget valt weg na de einddatum
    Gegeven de structurele toekenning "TK-1" met 40.000,00 euro voor 2028
    En de incidentele toekenning "TK-2" tot en met 2027-12-31 met 60.000,00 euro voor 2028
    Als MOZa het budget van 2028 opvraagt
    Dan is het budget 40.000,00 euro
    En telt "TK-2" niet mee
    En vervalt na dit jaar 0,00 euro

  Scenario: Een indicatief bedrag staat apart en telt niet mee in het budget
    Gegeven de structurele toekenning "TK-1" met 100.000,00 euro voor 2027
    En de structurele toekenning "TK-2" met indicatief 90.000,00 euro voor 2027 en 70.000,00 euro voor 2028
    En de incidentele toekenning "TK-3" tot en met 2027-12-31 met indicatief 5.000,00 euro voor 2027
    En de incidentele toekenning "TK-4" tot en met 2026-12-31 met indicatief 300,00 euro voor 2027
    Als MOZa het budget van 2027 opvraagt
    Dan is het budget 100.000,00 euro
    En is het indicatieve budget 95.000,00 euro
    En bestaat de tabel uit "TK-1, TK-2, TK-3, TK-4"

  Scenario: Een indicatief bedrag hoort niet bij het budget dat vervalt
    Gegeven de incidentele toekenning "TK-1" tot en met 2027-12-31 met 60.000,00 euro voor 2027
    En de incidentele toekenning "TK-2" tot en met 2027-12-31 met indicatief 5.000,00 euro voor 2027
    Als MOZa het budget van 2027 opvraagt
    Dan is het budget 60.000,00 euro
    En vervalt na dit jaar 60.000,00 euro

  Scenario: Een toezegging telt net zo mee als een brief
    Gegeven de structurele toekenning "TK-1" met 70.000,00 euro voor 2027 op basis van "toezegging"
    Als MOZa het budget van 2027 opvraagt
    Dan is het budget 70.000,00 euro
    En heeft "TK-1" als basis "toezegging"

  Scenario: De brief na de toezegging telt niet dubbel
    Gegeven de structurele toekenning "TK-1" met 70.000,00 euro voor 2027 op basis van "toezegging"
    En de wijziging van "TK-1" naar 75.000,00 euro voor 2027 op basis van "brief"
    Als MOZa het budget van 2027 opvraagt
    Dan is het budget 75.000,00 euro
    En heeft "TK-1" als basis "brief"
    En bestaat de tabel uit "TK-1"

  Scenario: Van twee wijzigingen geldt de laatste
    Gegeven de structurele toekenning "TK-1" met 70.000,00 euro voor 2027
    En de wijziging van "TK-1" naar 75.000,00 euro voor 2027 op basis van "brief"
    En de wijziging van "TK-1" naar 72.000,00 euro voor 2027 op basis van "brief"
    Als MOZa het budget van 2027 opvraagt
    Dan is het budget 72.000,00 euro

  Scenario: De laatst vastgelegde wijziging geldt, ook met een eerdere dagtekening
    Gegeven de structurele toekenning "TK-1" met 70.000,00 euro voor 2027
    En de wijziging van "TK-1" naar 75.000,00 euro voor 2027 op basis van "brief" gedateerd 2026-11-20
    En de wijziging van "TK-1" naar 72.000,00 euro voor 2027 op basis van "brief" gedateerd 2026-11-01
    Als MOZa het budget van 2027 opvraagt
    Dan is het budget 72.000,00 euro

  Scenario: Een correctie herstelt een verschrijving
    Gegeven de structurele toekenning "TK-1" met 700.000,00 euro voor 2027
    En de correctie van "TK-1" naar 70.000,00 euro voor 2027
    Als MOZa het budget van 2027 opvraagt
    Dan is het budget 70.000,00 euro
    En bestaat de tabel uit "TK-1"

  Scenario: Een correctie noemt alle jaren opnieuw
    Gegeven de structurele toekenning "TK-1" met 70.000,00 euro voor 2027
    En de correctie van "TK-1" naar 70.000,00 euro voor 2028
    Als MOZa het budget van 2027 opvraagt
    Dan is het budget 0,00 euro

  Abstract Scenario: Een nieuwe einddatum bepaalt wat vervalt
    Gegeven de incidentele toekenning "TK-1" tot en met 2027-12-31 met 60.000,00 euro voor 2027
    En de <soort> van "TK-1" tot en met 2028-12-31 naar 50.000,00 euro voor 2027
    Als MOZa het budget van 2027 opvraagt
    Dan is het budget 50.000,00 euro
    En vervalt na dit jaar 0,00 euro

    Voorbeelden:
      | soort     |
      | wijziging |
      | correctie |

  Scenario: Een ingetrokken toekenning heeft nooit gegolden
    Gegeven de structurele toekenning "TK-1" met 70.000,00 euro voor 2027
    En de structurele toekenning "TK-2" met 5.000,00 euro voor 2027
    En de wijziging van "TK-1" naar 75.000,00 euro voor 2027 op basis van "brief"
    En de intrekking van de toekenning "TK-1"
    Als MOZa het budget van 2027 opvraagt
    Dan is het budget 5.000,00 euro
    En bestaat de tabel uit "TK-2"

  Scenario: Na een ingetrokken wijziging geldt weer wat er stond
    Gegeven de structurele toekenning "TK-1" met 70.000,00 euro voor 2027 op basis van "toezegging"
    En de wijziging van "TK-1" naar 75.000,00 euro voor 2027 op basis van "brief"
    En de intrekking van de laatste wijziging van "TK-1"
    Als MOZa het budget van 2027 opvraagt
    Dan is het budget 70.000,00 euro
    En heeft "TK-1" als basis "toezegging"

  Scenario: Wie een toekenning ten onrechte introk, legt haar opnieuw vast
    Gegeven de structurele toekenning "TK-1" met 70.000,00 euro voor 2027
    En de intrekking van de toekenning "TK-1"
    En de structurele toekenning "TK-1" met 71.000,00 euro voor 2027
    Als MOZa het budget van 2027 opvraagt
    Dan is het budget 71.000,00 euro

  Scenario: Een toekenning aan een ander telt niet mee
    Gegeven de structurele toekenning "TK-1" aan "ander" met 70.000,00 euro voor 2027
    Als MOZa het budget van 2027 opvraagt
    Dan is het budget 0,00 euro
    En is de tabel leeg

  Scenario: Het budget opvragen legt niets vast
    Gegeven de structurele toekenning "TK-1" met 70.000,00 euro voor 2027
    Als MOZa het budget van 2027 opvraagt
    Dan heeft MOZa niets vastgelegd

  Scenario: Een verzoek dat twee keer aankomt, legt één feit vast
    Gegeven de structurele toekenning "TK-1" met 70.000,00 euro voor 2027
    Als BZK het laatste verzoek nog eens stuurt
    Dan is het antwoord hetzelfde feit

  Abstract Scenario: RegelHet weigert een feit dat niet klopt
    Als BZK een feit vastlegt met deze fout: <fout>
    Dan weigert RegelHet
    En is hetzelfde feit zonder de fout wel vast te leggen

    Voorbeelden:
      | fout                                           |
      | geen einddatum bij incidenteel                 |
      | een einddatum bij structureel                  |
      | geen bron                                      |
      | een lege bron                                  |
      | een lege vastlegger                            |
      | een lege rol                                   |
      | een leeg namens wie                            |
      | een leeg kenmerk                               |
      | een lege ontvanger                             |
      | een lege basis                                 |
      | een naam erbij                                 |
      | een dag in de toekomst                         |
      | een halve cent                                 |
      | een bedrag als tekst                           |
      | een negatief bedrag                            |
      | een bedrag boven tien miljard euro             |
      | een leeg bedrag                                |
      | niet gezegd of het bedrag indicatief is        |
      | geen jaar bij het bedrag                       |
      | geen enkel jaar                                |
      | een half jaartal                               |
      | een jaartal voor 2000                          |
      | een jaartal na 2100                            |
      | twee bedragen voor één jaar                    |
      | een toekenning die naar een andere verwijst    |
      | een wijziging zonder verwijzing                |
      | een wijziging zonder basis                     |
      | een wijziging met een negatief bedrag          |
      | een correctie met twee bedragen voor één jaar  |
      | een wijziging van structureel naar incidenteel |
      | een intrekking zonder verwijzing               |
      | een intrekking zonder bron                     |
      | een intrekking van een intrekking              |

  Abstract Scenario: Een kenmerk dat al geldt, is niet nog eens te gebruiken
    Gegeven de <eerste> met 70.000,00 euro voor 2027
    Als BZK de <tweede> toekenning "TK-1" nog eens vastlegt
    Dan weigert RegelHet

    Voorbeelden:
      | eerste                                              | tweede      |
      | structurele toekenning "TK-1"                       | structurele |
      | structurele toekenning "TK-1"                       | incidentele |
      | incidentele toekenning "TK-1" tot en met 2027-12-31 | structurele |
