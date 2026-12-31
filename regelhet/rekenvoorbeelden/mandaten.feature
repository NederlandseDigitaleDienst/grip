# language: nl
# Worked examples for the tests. All people, functions, organisations and amounts in them are invented.
Functionaliteit: Het mandaatregister zegt welk mandaat geldt en wie welke functie vervult

  Achtergrond:
    Gegeven een lege administratie op 2027-03-01

  Scenario: Een leeg register
    Als MOZa het mandaatregister opvraagt
    Dan staan er 0 mandaten in het register
    En staan er 0 functievervullingen in het register

  Scenario: Een mandaat hoort bij een functie, en een persoon vervult die functie
    Gegeven het mandaat "M-1" voor de functie "F-1" bij "odi" tot 10.000,00 euro, vanaf 2027-01-01
    En "persoon-1" vervult de functie "F-1" als "V-1" vanaf 2027-02-01
    Als MOZa het mandaatregister opvraagt
    Dan geldt het mandaat "M-1"
    En heeft het mandaat "M-1" een maximum van 10.000,00 euro
    En is met het mandaat "M-1" niet over een eigen aanvraag te beslissen
    En hoort het mandaat "M-1" bij de functie "F-1" en de organisatie "odi"
    En geldt de functievervulling "V-1"
    En vervult "persoon-1" volgens "V-1" de functie "F-1"

  Scenario: Een mandaat zonder maximum, waarmee iemand zelf mag beslissen
    Gegeven het mandaat "M-1" voor de functie "F-1" bij "bzk" zonder maximum, met zelf beslissen, vanaf 2027-01-01
    Als MOZa het mandaatregister opvraagt
    Dan heeft het mandaat "M-1" geen maximum
    En is met het mandaat "M-1" wel over een eigen aanvraag te beslissen

  Abstract Scenario: Een mandaat geldt van de eerste tot en met de laatste dag
    Gegeven het mandaat "M-1" voor de functie "F-1" bij "odi" tot 100,00 euro, vanaf <vanaf>
    En het mandaat "M-1" eindigt op <laatste dag>
    Als MOZa het mandaatregister opvraagt
    Dan geldt het mandaat "M-1" <wel of niet>
    En is de laatste dag van het mandaat "M-1" <laatste dag>

    Voorbeelden:
      | vanaf      | laatste dag | wel of niet |
      | 2027-01-01 | 2027-03-02  | wel         |
      | 2027-01-01 | 2027-03-01  | wel         |
      | 2027-01-01 | 2027-02-28  | niet        |
      | 2027-03-01 | 2027-03-01  | wel         |
      | 2027-03-02 | 2027-12-31  | niet        |

  Abstract Scenario: Een persoon vervult een functie van de eerste tot en met de laatste dag
    Gegeven "persoon-1" vervult de functie "F-1" als "V-1" vanaf <vanaf>
    En de functievervulling "V-1" eindigt op <laatste dag>
    Als MOZa het mandaatregister opvraagt
    Dan geldt de functievervulling "V-1" <wel of niet>
    En is de laatste dag van de functievervulling "V-1" <laatste dag>

    Voorbeelden:
      | vanaf      | laatste dag | wel of niet |
      | 2027-01-01 | 2027-03-01  | wel         |
      | 2027-01-01 | 2027-02-28  | niet        |
      | 2027-03-02 | 2027-12-31  | niet        |

  Abstract Scenario: Een mandaat dat morgen begint, geldt vandaag nog niet
    Gegeven het mandaat "M-1" voor de functie "F-1" bij "odi" tot 100,00 euro, vanaf 2027-03-02
    En het is <dag>
    Als MOZa het mandaatregister opvraagt
    Dan geldt het mandaat "M-1" <wel of niet>

    Voorbeelden:
      | dag        | wel of niet |
      | 2027-03-01 | niet        |
      | 2027-03-02 | wel         |

  Scenario: Een mandaat dat vandaag eindigt, geldt morgen niet meer
    Gegeven het mandaat "M-1" voor de functie "F-1" bij "odi" tot 100,00 euro, vanaf 2027-01-01
    En het mandaat "M-1" eindigt op 2027-03-01
    En het is 2027-03-02
    Als MOZa het mandaatregister opvraagt
    Dan geldt het mandaat "M-1" niet

  Scenario: Een persoon kan twee functies vervullen, en een functie twee personen hebben
    Gegeven "persoon-1" vervult de functie "F-1" als "V-1" vanaf 2027-01-01
    En "persoon-1" vervult de functie "F-2" als "V-2" vanaf 2027-01-01
    En "persoon-2" vervult de functie "F-2" als "V-3" vanaf 2027-01-01
    En de functievervulling "V-1" eindigt op 2027-02-01
    Als MOZa het mandaatregister opvraagt
    Dan geldt de functievervulling "V-1" niet
    En geldt de functievervulling "V-2"
    En geldt de functievervulling "V-3"

  Scenario: Een ander maximum is een nieuw mandaat
    Gegeven het mandaat "M-1" voor de functie "F-1" bij "odi" tot 100,00 euro, vanaf 2027-01-01
    En het mandaat "M-1" eindigt op 2027-02-28
    En het mandaat "M-2" voor de functie "F-1" bij "odi" tot 200,00 euro, vanaf 2027-03-01
    Als MOZa het mandaatregister opvraagt
    Dan geldt het mandaat "M-1" niet
    En heeft het mandaat "M-1" een maximum van 100,00 euro
    En geldt het mandaat "M-2"
    En heeft het mandaat "M-2" een maximum van 200,00 euro

  Scenario: Wat ten onrechte is vastgelegd, staat niet meer in het register
    Gegeven het mandaat "M-1" voor de functie "F-1" bij "odi" tot 100,00 euro, vanaf 2027-01-01
    En "persoon-1" vervult de functie "F-1" als "V-1" vanaf 2027-01-01
    En het mandaat "M-1" eindigt op 2027-12-31
    En de intrekking van het mandaat "M-1"
    En de intrekking van de functievervulling "V-1"
    Als MOZa het mandaatregister opvraagt
    Dan staan er 0 mandaten in het register
    En staan er 0 functievervullingen in het register

  Scenario: Een einde met de verkeerde dag is in te trekken en opnieuw vast te leggen
    Gegeven het mandaat "M-1" voor de functie "F-1" bij "odi" tot 100,00 euro, vanaf 2027-01-01
    En het mandaat "M-1" eindigt op 2027-02-28
    En de intrekking van het einde van "M-1"
    En het mandaat "M-1" eindigt op 2027-12-31
    Als MOZa het mandaatregister opvraagt
    Dan geldt het mandaat "M-1"
    En is de laatste dag van het mandaat "M-1" 2027-12-31

  Scenario: Zonder einde heeft een mandaat geen laatste dag
    Gegeven het mandaat "M-1" voor de functie "F-1" bij "odi" tot 100,00 euro, vanaf 2027-01-01
    En het mandaat "M-1" eindigt op 2027-02-28
    En de intrekking van het einde van "M-1"
    Als MOZa het mandaatregister opvraagt
    Dan geldt het mandaat "M-1"
    En heeft het mandaat "M-1" geen laatste dag

  Scenario: Een mandaat verandert niets aan het budget
    Gegeven de structurele toekenning "TK-1" met 1.000,00 euro voor 2027
    En MOZa heeft het budget van 2027 opgevraagd
    En het mandaat "M-1" voor de functie "F-1" bij "odi" tot 100,00 euro, vanaf 2027-01-01
    En "persoon-1" vervult de functie "F-1" als "V-1" vanaf 2027-01-01
    Als MOZa het budget van 2027 opvraagt
    Dan is er niets veranderd aan het budget

  Abstract Scenario: Welk maximum een mandaat kan hebben
    Als MOZa een mandaat vastlegt met een maximum van <maximum> euro
    Dan <uitkomst> RegelHet

    Voorbeelden:
      | maximum           | uitkomst    |
      | -0,01             | weigert     |
      | 0,00              | aanvaardt   |
      | 10.000.000.000,00 | aanvaardt   |
      | 10.000.000.000,01 | weigert     |

  Scenario: Een mandaat waarbij het maximum niet is genoemd, heeft geen maximum
    Als MOZa een mandaat "M-1" vastlegt zonder het maximum te noemen
    Dan aanvaardt RegelHet
    Als MOZa het mandaatregister opvraagt
    Dan heeft het mandaat "M-1" geen maximum

  Scenario: De eerste en de laatste dag die het register kent
    Gegeven het mandaat "M-1" voor de functie "F-1" bij "odi" tot 100,00 euro, vanaf 2000-01-01
    En het mandaat "M-1" eindigt op 2100-12-31
    En het mandaat "M-2" voor de functie "F-1" bij "odi" tot 100,00 euro, vanaf 2100-12-31
    En "persoon-1" vervult de functie "F-1" als "V-1" vanaf 2000-01-01
    En de functievervulling "V-1" eindigt op 2100-12-31
    En "persoon-1" vervult de functie "F-1" als "V-2" vanaf 2100-12-31
    Als MOZa het mandaatregister opvraagt
    Dan geldt het mandaat "M-1"
    En is de laatste dag van het mandaat "M-1" 2100-12-31
    En geldt het mandaat "M-2" niet
    En geldt de functievervulling "V-1"
    En is de laatste dag van de functievervulling "V-1" 2100-12-31
    En geldt de functievervulling "V-2" niet

  Abstract Scenario: Een mandaat dat niet klopt, wordt geweigerd
    Als MOZa een mandaat vastlegt met deze fout: <fout>
    Dan weigert RegelHet
    En is hetzelfde feit zonder de fout wel vast te leggen

    Voorbeelden:
      | fout                                    |
      | zonder bron                             |
      | een lege vastlegger                     |
      | een leeg namens wie                     |
      | een leeg kenmerk                        |
      | zonder kenmerk                          |
      | een kenmerk dat al is gebruikt          |
      | een kenmerk dat is ingetrokken          |
      | een lege functie                        |
      | zonder functie                          |
      | een lege organisatie                    |
      | zonder zelf beslissen                   |
      | zonder eerste dag                       |
      | een eerste dag voor 2000                |
      | een eerste dag na 2100                  |
      | een naam erbij                          |
      | een verwijzing naar een ander mandaat   |

  Abstract Scenario: Een functievervulling die niet klopt, wordt geweigerd
    Als MOZa een functievervulling vastlegt met deze fout: <fout>
    Dan weigert RegelHet
    En is hetzelfde feit zonder de fout wel vast te leggen

    Voorbeelden:
      | fout                                  |
      | een lege bron                         |
      | een leeg kenmerk                      |
      | een kenmerk dat al is gebruikt        |
      | een kenmerk dat is ingetrokken        |
      | een lege functie                      |
      | een lege persoon                      |
      | zonder persoon                        |
      | een eerste dag voor 2000              |
      | een eerste dag na 2100                |
      | een verwijzing naar een ander mandaat |

  Abstract Scenario: Een einde dat niet klopt, wordt geweigerd
    Als MOZa een einde vastlegt met deze fout: <fout>
    Dan weigert RegelHet
    En is hetzelfde feit zonder de fout wel vast te leggen

    Voorbeelden:
      | fout                                                 |
      | een lege rol van de vastlegger                       |
      | zonder laatste dag                                   |
      | een laatste dag voor de eerste                       |
      | een laatste dag na 2100                              |
      | een maximum erbij                                    |
      | zonder verwijzing                                    |
      | een verwijzing naar een mandaat dat al eindigt       |
      | een verwijzing naar een functievervulling die al eindigt |
      | een verwijzing naar een ingetrokken mandaat          |
      | een verwijzing naar een ingetrokken functievervulling |
      | een verwijzing naar een ander einde                  |
      | een verwijzing naar een claim                        |

  Abstract Scenario: Een intrekking die niet klopt, wordt geweigerd
    Als MOZa een intrekking in het register vastlegt met deze fout: <fout>
    Dan weigert RegelHet
    En is hetzelfde feit zonder de fout wel vast te leggen

    Voorbeelden:
      | fout                                  |
      | een lege bron                         |
      | zonder verwijzing                     |
      | een verwijzing naar een intrekking    |
      | een verwijzing naar een claim         |
