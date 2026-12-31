# language: nl
# Worked examples for the tests. All facts and amounts in them are invented.
Functionaliteit: Vooraf zien wat een nieuwe claim met het budget doet

  Achtergrond:
    Gegeven een lege administratie op 2027-03-01
    En de structurele toekenning "TK-1" met 1.000,00 euro voor 2027

  Abstract Scenario: Een claim gaat van het beschikbare bedrag af
    Gegeven de opdracht "C-1" voor 2027, geschat op 100,00 euro
    En de opdrachtbrief bij "C-1" van 250,25 euro
    Als MOZa vooraf een <soort> voor 2027 bekijkt, geschat op <schatting> euro
    Dan blijft er <beschikbaar> euro beschikbaar
    En is er dan een tekort van <tekort> euro
    En is er <reden> reden nodig
    En telt de claim dan mee
    En is er niets vastgelegd
    En geeft het vastleggen dezelfde bedragen

    Voorbeelden:
      | soort    | schatting | beschikbaar | tekort | reden |
      | uitgave  | 0,00      | 749,75      | 0,00   | geen  |
      | uitgave  | 100,00    | 649,75      | 0,00   | geen  |
      | opdracht | 749,75    | 0,00        | 0,00   | geen  |
      | opdracht | 749,76    | -0,01       | 0,01   | een   |

  Scenario: Een uitgave uit een opdracht telt niet mee
    Gegeven de opdracht "C-1" voor 2027, geschat op 600,00 euro
    Als MOZa vooraf een uitgave voor 2027 uit "C-1" bekijkt, geschat op 500,00 euro
    Dan blijft er 400,00 euro beschikbaar
    En is er geen reden nodig
    En telt de claim dan niet mee
    En geeft het vastleggen dezelfde bedragen

  Abstract Scenario: Bij een claim die niets van het budget vraagt, hoort geen reden
    Gegeven de opdracht "C-1" voor 2027, geschat op 1.050,00 euro
    Als MOZa vooraf een uitgave voor 2027 <hoe> euro
    Dan is er dan een tekort van 50,00 euro
    En is er geen reden nodig
    En geeft het vastleggen dezelfde bedragen

    Voorbeelden:
      | hoe                                   |
      | uit "C-1" bekijkt, geschat op 500,00  |
      | bekijkt, geschat op 0,00              |

  Abstract Scenario: Een reden die al geldt, dekt geen groter tekort
    Gegeven de opdracht "C-1" voor 2027, geschat op 1.050,00 euro
    En de reden "R-1" van het tekort van 2027 bij "C-1"
    Als MOZa vooraf een uitgave voor 2027 bekijkt, geschat op <schatting> euro
    Dan is er dan een tekort van <tekort> euro
    En is er <reden> reden nodig
    En geeft het vastleggen dezelfde bedragen

    Voorbeelden:
      | schatting | tekort | reden |
      | 0,00      | 50,00  | geen  |
      | 0,01      | 50,01  | een   |

  Scenario: Een reden die kleiner werd met haar claim, dekt het nieuwe tekort niet
    Gegeven de uitgave "C-1" voor 2027, geschat op 1.050,00 euro
    En de reden "R-1" van het tekort van 2027 bij "C-1"
    En de wijziging van de claim "C-1" naar 1.020,00 euro voor 2027
    Als MOZa vooraf een uitgave voor 2027 bekijkt, geschat op 0,01 euro
    Dan is er dan een tekort van 20,01 euro
    En is er een reden nodig
    En geeft het vastleggen dezelfde bedragen

  Scenario: Zonder toekenning is elke claim een tekort
    Als MOZa vooraf een uitgave voor 2028 bekijkt, geschat op 10,00 euro
    Dan is er dan een tekort van 10,00 euro
    En is er een reden nodig
    En geeft het vastleggen dezelfde bedragen

  Abstract Scenario: Vooraf blijkt dat een claim zo niet is vast te leggen
    Gegeven de opdracht "C-1" voor 2027, geschat op 100,00 euro
    En de opdracht "C-2" voor 2028, geschat op 100,00 euro
    En de uitgave "C-3" voor 2027, geschat op 100,00 euro
    En de opdracht "C-4" voor 2027, geschat op 100,00 euro
    En de intrekking van de claim "C-4"
    Als MOZa vooraf een <claim> euro
    Dan klopt <wat> niet
    En weigert RegelHet deze claim ook

    Voorbeelden:
      | claim                                                      | wat          |
      | uitgave voor 2027 bekijkt, geschat op -0,01                | de schatting |
      | uitgave voor 2027 bekijkt, geschat op 10.000.000.000,01    | de schatting |
      | opdracht voor 2027 uit "C-1" bekijkt, geschat op 1,00      | de betaling  |
      | uitgave voor 2027 uit "C-2" bekijkt, geschat op 1,00       | de betaling  |
      | uitgave voor 2027 uit "C-3" bekijkt, geschat op 1,00       | de betaling  |
      | uitgave voor 2027 uit "C-4" bekijkt, geschat op 1,00       | de betaling  |
      | uitgave voor 2027 uit "C-9" bekijkt, geschat op 1,00       | de betaling  |
