# language: nl
# Worked examples for the tests. All facts and amounts in them are invented.
Functionaliteit: Beschikbaar is het budget min wat is geclaimd en voorzien

  Achtergrond:
    Gegeven een lege administratie op 2027-03-01
    En de structurele toekenning "TK-1" met 1.000,00 euro voor 2027 en 500,00 euro voor 2028

  Scenario: Zonder claims is het hele budget beschikbaar
    Als MOZa het budget van 2027 opvraagt
    Dan is het geclaimde bedrag 0,00 euro
    En is het voorziene bedrag 0,00 euro
    En is het beschikbare bedrag 1.000,00 euro
    En is het tekort 0,00 euro
    En zijn er geen claims

  Scenario: Wat MOZa verwacht uit te geven, is voorzien
    Gegeven de uitgave "C-1" voor 2027, geschat op 100,25 euro
    Als MOZa het budget van 2027 opvraagt
    Dan is het voorziene bedrag 100,25 euro
    En is het geclaimde bedrag 0,00 euro
    En is het beschikbare bedrag 899,75 euro
    En heeft "C-1" als grondslag "schatting" en als bedrag 100,25 euro

  Abstract Scenario: Een voorziene claim wordt geclaimd voor een ander bedrag
    Gegeven de uitgave "C-1" voor 2027, geschat op 100,00 euro
    En de <grondslag> bij "C-1" van <bedrag> euro
    Als MOZa het budget van 2027 opvraagt
    Dan is het geclaimde bedrag <bedrag> euro
    En is het voorziene bedrag 0,00 euro
    En is het beschikbare bedrag <beschikbaar> euro

    Voorbeelden:
      | grondslag          | bedrag | beschikbaar |
      | toezegging         | 80,00  | 920,00      |
      | aanvaarde offerte  | 130,00 | 870,00      |
      | opdrachtbrief      | 130,00 | 870,00      |

  Scenario: Een uitgebrachte offerte is voorzien
    Gegeven de opdracht "C-1" voor 2027, geschat op 100,00 euro
    En de uitgebrachte offerte bij "C-1" van 120,00 euro
    Als MOZa het budget van 2027 opvraagt
    Dan is het voorziene bedrag 120,00 euro
    En is het geclaimde bedrag 0,00 euro
    En volgt de opdracht bij "C-1" niet meer

  Scenario: Een aanvaarde offerte is geclaimd
    Gegeven de opdracht "C-1" voor 2027, geschat op 100,00 euro
    En de uitgebrachte offerte bij "C-1" van 120,00 euro
    En de aanvaarde offerte bij "C-1" van 115,00 euro
    Als MOZa het budget van 2027 opvraagt
    Dan is het geclaimde bedrag 115,00 euro
    En is het voorziene bedrag 0,00 euro
    En heeft "C-1" als grondslag "offerte_aanvaard" en als bedrag 115,00 euro

  Scenario: Na een toezegging volgt de opdracht nog
    Gegeven de opdracht "C-1" voor 2027, geschat op 100,00 euro
    En de toezegging bij "C-1" van 90,00 euro
    Als MOZa het budget van 2027 opvraagt
    Dan is het geclaimde bedrag 90,00 euro
    En volgt de opdracht bij "C-1" nog
    En is de toezegging bij "C-1" van 2027-02-01
    En ligt "C-1" nog niet controleerbaar vast

  Scenario: Een toezegging en daarna de opdrachtbrief tellen één keer
    Gegeven de opdracht "C-1" voor 2027, geschat op 100,00 euro
    En de toezegging bij "C-1" van 90,00 euro
    En de opdrachtbrief bij "C-1" van 95,00 euro
    Als MOZa het budget van 2027 opvraagt
    Dan is het geclaimde bedrag 95,00 euro
    En is het beschikbare bedrag 905,00 euro
    En volgt de opdracht bij "C-1" niet meer
    En is de toezegging bij "C-1" van 2027-02-01
    En ligt "C-1" controleerbaar vast sinds 2027-02-15

  Abstract Scenario: De hoogste grondslag telt, in welke volgorde ze ook zijn vastgelegd
    Gegeven de opdracht "C-1" voor 2027, geschat op 100,00 euro
    En de <hoogste> bij "C-1" van 90,00 euro
    En de <lagere> bij "C-1" van 95,00 euro
    Als MOZa het budget van 2027 opvraagt
    Dan is het geclaimde bedrag 90,00 euro

    Voorbeelden:
      | hoogste           | lagere               |
      | opdrachtbrief     | aanvaarde offerte    |
      | aanvaarde offerte | toezegging           |
      | toezegging        | uitgebrachte offerte |

  Scenario: Een addendum verhoogt het bedrag van de opdrachtbrief
    Gegeven de opdracht "C-1" voor 2027, geschat op 100,00 euro
    En de opdrachtbrief bij "C-1" van 90,00 euro
    En het addendum "A-1" bij de opdrachtbrief van "C-1" van 20,00 euro
    En het addendum "A-2" bij de opdrachtbrief van "C-1" van -5,00 euro
    Als MOZa het budget van 2027 opvraagt
    Dan is het geclaimde bedrag 105,00 euro
    En heeft "C-1" als grondslag "opdrachtbrief" en als bedrag 105,00 euro

  Scenario: Een addendum telt alleen bij de eigen claim
    Gegeven de opdracht "C-1" voor 2027, geschat op 100,00 euro
    En de opdrachtbrief bij "C-1" van 90,00 euro
    En de opdracht "C-2" voor 2027, geschat op 100,00 euro
    En de opdrachtbrief bij "C-2" van 10,00 euro
    En het addendum "A-1" bij de opdrachtbrief van "C-1" van 20,00 euro
    Als MOZa het budget van 2027 opvraagt
    Dan is het geclaimde bedrag 120,00 euro
    En heeft "C-2" als grondslag "opdrachtbrief" en als bedrag 10,00 euro

  Scenario: De opdrachtbrief noemt het hele bedrag, met het addendum bij de offerte
    Gegeven de opdracht "C-1" voor 2027, geschat op 100,00 euro
    En de aanvaarde offerte bij "C-1" van 90,00 euro
    En het addendum "A-1" bij de aanvaarde offerte van "C-1" van 20,00 euro
    En de opdrachtbrief bij "C-1" van 112,00 euro
    Als MOZa het budget van 2027 opvraagt
    Dan is het geclaimde bedrag 112,00 euro

  Scenario: Een claim is nooit minder dan nul
    Gegeven de opdracht "C-1" voor 2027, geschat op 100,00 euro
    En de opdrachtbrief bij "C-1" van 90,00 euro
    En het addendum "A-1" bij de opdrachtbrief van "C-1" van -100,00 euro
    Als MOZa het budget van 2027 opvraagt
    Dan is het geclaimde bedrag 0,00 euro
    En is het beschikbare bedrag 1.000,00 euro

  Scenario: Een claim telt in het jaar dat zij noemt
    Gegeven de opdracht "C-1" voor 2027, geschat op 100,00 euro
    En de opdracht "C-2" voor 2028, geschat op 70,00 euro
    Als MOZa het budget van 2028 opvraagt
    Dan is het voorziene bedrag 70,00 euro
    En is het beschikbare bedrag 430,00 euro
    En bestaan de claims uit "C-2"

  Abstract Scenario: Een afspraak die pas na het begrotingsjaar vastligt, telt mee en wordt gemeld
    Gegeven de opdracht "C-1" voor <jaar>, geschat op 100,00 euro
    En de <grondslag> bij "C-1" van 90,00 euro
    Als MOZa het budget van <jaar> opvraagt
    Dan is het geclaimde bedrag 90,00 euro
    En ligt "C-1" <vast>

    Voorbeelden:
      | jaar | grondslag         | vast                           |
      | 2026 | opdrachtbrief     | pas na het begrotingsjaar vast |
      | 2026 | aanvaarde offerte | pas na het begrotingsjaar vast |
      | 2026 | toezegging        | niet te laat vast              |
      | 2027 | opdrachtbrief     | niet te laat vast              |

  Scenario: Een toezegging die pas na het begrotingsjaar controleerbaar vastligt, wordt gemeld
    Gegeven de opdracht "C-1" voor 2026, geschat op 100,00 euro
    En de toezegging bij "C-1" van 90,00 euro, vastgelegd op 2027-02-20
    Als MOZa het budget van 2026 opvraagt
    Dan ligt "C-1" controleerbaar vast sinds 2027-02-20
    En ligt "C-1" pas na het begrotingsjaar vast

  Scenario: Eén brief voor twee jaren hoort bij twee claims
    Gegeven de opdracht "C-1" voor 2027, geschat op 100,00 euro
    En de opdracht "C-2" voor 2028, geschat op 100,00 euro
    En de opdrachtbrief bij "C-1" van 60,00 euro
    En de opdrachtbrief bij "C-2" van 40,00 euro
    Als MOZa het budget van 2028 opvraagt
    Dan is het geclaimde bedrag 40,00 euro
    En ligt "C-2" niet te laat vast

  Abstract Scenario: Een addendum wordt gemeld als het pas na het begrotingsjaar vastligt
    Gegeven de opdracht "C-1" voor 2026, geschat op 100,00 euro
    En de opdrachtbrief bij "C-1" van 90,00 euro, vastgelegd op 2026-11-01
    En het addendum "A-1" bij de opdrachtbrief van "C-1" van 20,00 euro, vastgelegd op <dag>
    Als MOZa het budget van 2026 opvraagt
    Dan is het geclaimde bedrag 110,00 euro
    En ligt "C-1" <vast>

    Voorbeelden:
      | dag        | vast                           |
      | 2026-12-31 | niet te laat vast              |
      | 2027-01-01 | pas na het begrotingsjaar vast |

  Scenario: Een addendum dat niet meer meetelt, wordt niet gemeld
    Gegeven de opdracht "C-1" voor 2026, geschat op 100,00 euro
    En de aanvaarde offerte bij "C-1" van 90,00 euro
    En het addendum "A-1" bij de aanvaarde offerte van "C-1" van 20,00 euro, vastgelegd op 2027-01-01
    En de opdrachtbrief bij "C-1" van 110,00 euro, vastgelegd op 2026-11-01
    Als MOZa het budget van 2026 opvraagt
    Dan ligt "C-1" niet te laat vast

  Scenario: Een addendum van een andere claim wordt daar gemeld
    Gegeven de opdracht "C-1" voor 2026, geschat op 100,00 euro
    En de opdrachtbrief bij "C-1" van 90,00 euro, vastgelegd op 2026-11-01
    En de opdracht "C-2" voor 2026, geschat op 100,00 euro
    En de opdrachtbrief bij "C-2" van 10,00 euro, vastgelegd op 2026-11-01
    En het addendum "A-1" bij de opdrachtbrief van "C-1" van 20,00 euro, vastgelegd op 2027-01-01
    Als MOZa het budget van 2026 opvraagt
    Dan ligt "C-1" pas na het begrotingsjaar vast
    En ligt "C-2" niet te laat vast

  Scenario: Een uitgave die uit een opdracht wordt betaald, telt niet opnieuw mee
    Gegeven de opdracht "C-1" voor 2027, geschat op 100,00 euro
    En de opdrachtbrief bij "C-1" van 100,00 euro
    En de uitgave "C-2" voor 2027, geschat op 30,00 euro, betaald uit "C-1", bij regel "R-1"
    En de uitgave "C-3" voor 2027, geschat op 40,00 euro, betaald uit "C-1"
    En de toezegging bij "C-3" van 45,00 euro
    Als MOZa het budget van 2027 opvraagt
    Dan is het geclaimde bedrag 100,00 euro
    En is het voorziene bedrag 0,00 euro
    En telt de uitgave "C-2" niet mee
    En hoort "C-2" bij regel "R-1" en bij opdracht "C-1"
    En heeft "C-3" als grondslag "toezegging" en als bedrag 45,00 euro

  Scenario: Een uitgave telt zelf mee zodra de opdracht is ingetrokken
    Gegeven de opdracht "C-1" voor 2027, geschat op 100,00 euro
    En de uitgave "C-2" voor 2027, geschat op 30,00 euro, betaald uit "C-1"
    En de intrekking van de claim "C-1"
    Als MOZa het budget van 2027 opvraagt
    Dan is het voorziene bedrag 30,00 euro
    En telt de uitgave "C-2" mee

  Scenario: MOZa meldt wat de uitgaven samen boven hun opdracht uitkomen
    Gegeven de opdracht "C-1" voor 2027, geschat op 100,00 euro
    En de opdrachtbrief bij "C-1" van 90,00 euro
    En de uitgave "C-2" voor 2027, geschat op 60,00 euro, betaald uit "C-1"
    En de toezegging bij "C-2" van 65,00 euro
    En de uitgave "C-3" voor 2027, geschat op 45,00 euro, betaald uit "C-1"
    En de opdracht "C-4" voor 2027, geschat op 50,00 euro
    En de uitgave "C-5" voor 2027, geschat op 50,00 euro, betaald uit "C-4"
    Als MOZa het budget van 2027 opvraagt
    Dan komen de uitgaven uit "C-1" 20,00 euro boven die opdracht uit
    En komen de uitgaven uit "C-4" 0,00 euro boven die opdracht uit
    En is het geclaimde bedrag 90,00 euro
    En is het voorziene bedrag 50,00 euro
    En is het beschikbare bedrag 860,00 euro

  Scenario: Een uitgave telt zelf mee als de opdracht naar een ander jaar gaat
    Gegeven de opdracht "C-1" voor 2027, geschat op 100,00 euro
    En de uitgave "C-2" voor 2027, geschat op 30,00 euro, betaald uit "C-1"
    En de correctie van de claim "C-1" naar 100,00 euro voor 2028
    Als MOZa het budget van 2027 opvraagt
    Dan is het voorziene bedrag 30,00 euro
    En bestaan de claims uit "C-2"

  Abstract Scenario: Een wijziging en een correctie van de claim noemen alles opnieuw
    Gegeven de uitgave "C-1" voor 2027, geschat op 100,00 euro, bij regel "R-1"
    En de <soort> van de claim "C-1" naar 60,00 euro voor 2027
    Als MOZa het budget van 2027 opvraagt
    Dan is het voorziene bedrag 60,00 euro
    En heeft "C-1" een nieuwe aanvrager, opdrachtnemer en budgethouder en geen regel

    Voorbeelden:
      | soort     |
      | wijziging |
      | correctie |

  Abstract Scenario: Een uitgave die niet meer uit de opdracht wordt betaald, telt zelf mee
    Gegeven de opdracht "C-1" voor 2027, geschat op 100,00 euro
    En de uitgave "C-2" voor 2027, geschat op 30,00 euro, betaald uit "C-1"
    En de <soort> van de claim "C-2" naar 25,00 euro voor 2027
    Als MOZa het budget van 2027 opvraagt
    Dan is het voorziene bedrag 125,00 euro

    Voorbeelden:
      | soort     |
      | wijziging |
      | correctie |

  Abstract Scenario: Een grondslag is te wijzigen of te herstellen
    Gegeven de opdracht "C-1" voor 2027, geschat op 100,00 euro
    En de <grondslag> bij "C-1" van 900,00 euro
    En de <soort> van de <grondslag> bij "C-1" naar 90,00 euro
    Als MOZa het budget van 2027 opvraagt
    Dan is het beschikbare bedrag 910,00 euro
    En heeft "C-1" de dagen van de laatste vastlegging

    Voorbeelden:
      | grondslag            | soort     |
      | uitgebrachte offerte | wijziging |
      | uitgebrachte offerte | correctie |
      | toezegging           | wijziging |
      | toezegging           | correctie |
      | aanvaarde offerte    | correctie |
      | opdrachtbrief        | correctie |

  Scenario: Een addendum is te herstellen
    Gegeven de opdracht "C-1" voor 2027, geschat op 100,00 euro
    En de opdrachtbrief bij "C-1" van 90,00 euro
    En het addendum "A-1" bij de opdrachtbrief van "C-1" van 200,00 euro
    En de correctie van het addendum "A-1" naar 20,00 euro, vastgelegd op 2026-12-31
    Als MOZa het budget van 2027 opvraagt
    Dan is het geclaimde bedrag 110,00 euro

  Scenario: Een hersteld addendum houdt zijn nieuwe dag
    Gegeven de opdracht "C-1" voor 2026, geschat op 100,00 euro
    En de opdrachtbrief bij "C-1" van 90,00 euro, vastgelegd op 2026-11-01
    En het addendum "A-1" bij de opdrachtbrief van "C-1" van 20,00 euro
    En de correctie van het addendum "A-1" naar 20,00 euro, vastgelegd op 2026-12-31
    Als MOZa het budget van 2026 opvraagt
    Dan ligt "C-1" niet te laat vast

  Scenario: Een ingetrokken claim geeft het bedrag terug
    Gegeven de opdracht "C-1" voor 2027, geschat op 100,00 euro
    En de opdrachtbrief bij "C-1" van 90,00 euro
    En de opdracht "C-2" voor 2027, geschat op 15,00 euro
    En de intrekking van de claim "C-1"
    Als MOZa het budget van 2027 opvraagt
    Dan is het beschikbare bedrag 985,00 euro
    En bestaan de claims uit "C-2"

  Scenario: Na een ingetrokken opdrachtbrief geldt weer de toezegging
    Gegeven de opdracht "C-1" voor 2027, geschat op 100,00 euro
    En de toezegging bij "C-1" van 80,00 euro
    En de opdrachtbrief bij "C-1" van 90,00 euro
    En het addendum "A-1" bij de opdrachtbrief van "C-1" van 20,00 euro
    En de correctie van de opdrachtbrief bij "C-1" naar 95,00 euro
    En de intrekking van de opdrachtbrief bij "C-1"
    Als MOZa het budget van 2027 opvraagt
    Dan is het geclaimde bedrag 80,00 euro
    En volgt de opdracht bij "C-1" nog

  Scenario: Een ingetrokken addendum telt niet mee
    Gegeven de opdracht "C-1" voor 2027, geschat op 100,00 euro
    En de opdrachtbrief bij "C-1" van 90,00 euro
    En het addendum "A-1" bij de opdrachtbrief van "C-1" van 20,00 euro
    En de intrekking van het addendum "A-1"
    Als MOZa het budget van 2027 opvraagt
    Dan is het geclaimde bedrag 90,00 euro

  Abstract Scenario: Een claim die na een <soort> is ingetrokken, laat de andere claims staan
    Gegeven de opdracht "C-1" voor 2027, geschat op 100,00 euro
    En de <soort> van de claim "C-1" naar 90,00 euro voor 2027
    En de uitgave "C-2" voor 2027, geschat op 40,00 euro
    En de intrekking van de claim "C-1"
    Als MOZa het budget van 2027 opvraagt
    Dan is het voorziene bedrag 40,00 euro
    En is het beschikbare bedrag 960,00 euro

    Voorbeelden:
      | soort     |
      | wijziging |
      | correctie |

  Abstract Scenario: Een ingetrokken grondslag is opnieuw vast te leggen
    Gegeven de opdracht "C-1" voor 2027, geschat op 100,00 euro
    En de <grondslag> bij "C-1" van 90,00 euro
    En de intrekking van de <grondslag> bij "C-1"
    Als MOZa het budget van 2027 opvraagt
    Dan is het beschikbare bedrag 900,00 euro
    Gegeven de <grondslag> bij "C-1" van 85,00 euro
    Als MOZa het budget van 2027 opvraagt
    Dan is het beschikbare bedrag 915,00 euro

    Voorbeelden:
      | grondslag            |
      | uitgebrachte offerte |
      | toezegging           |
      | aanvaarde offerte    |
      | opdrachtbrief        |

  Scenario: Een addendum kan ook naar de herstelde opdrachtbrief verwijzen
    Gegeven de opdracht "C-1" voor 2027, geschat op 100,00 euro
    En de opdrachtbrief bij "C-1" van 900,00 euro
    En de correctie van de opdrachtbrief bij "C-1" naar 90,00 euro
    En het addendum "A-1" bij de herstelde opdrachtbrief van "C-1" van 20,00 euro
    Als MOZa het budget van 2027 opvraagt
    Dan is het geclaimde bedrag 110,00 euro

  Scenario: Een wijziging van een toezegging is zelf te herstellen
    Gegeven de opdracht "C-1" voor 2027, geschat op 100,00 euro
    En de toezegging bij "C-1" van 90,00 euro
    En de wijziging van de toezegging bij "C-1" naar 800,00 euro
    En de correctie van de gewijzigde toezegging bij "C-1" naar 80,00 euro
    Als MOZa het budget van 2027 opvraagt
    Dan is het geclaimde bedrag 80,00 euro

  Abstract Scenario: Een addendum gaat niet mee naar een nieuwe grondslag
    Gegeven de opdracht "C-1" voor 2027, geschat op 100,00 euro
    En de <grondslag> bij "C-1" van 90,00 euro
    En het addendum "A-1" bij de <grondslag> van "C-1" van 20,00 euro
    En de intrekking van de <grondslag> bij "C-1"
    En de <grondslag> bij "C-1" van 110,00 euro
    En het addendum "A-2" bij de <grondslag> van "C-1" van 5,00 euro
    Als MOZa het budget van 2027 opvraagt
    Dan is het geclaimde bedrag 115,00 euro

    Voorbeelden:
      | grondslag         |
      | aanvaarde offerte |
      | opdrachtbrief     |

  Scenario: Een uitgave boven het budget wordt vastgelegd en het tekort gemeld
    Gegeven de opdracht "C-1" voor 2027, geschat op 900,00 euro
    En de uitgave "C-2" voor 2027, geschat op 150,00 euro
    Als MOZa het budget van 2027 opvraagt
    Dan is het beschikbare bedrag -50,00 euro
    En is het tekort 50,00 euro
    En ontbreekt de reden van het tekort

  Scenario: Wie beslist, legt de reden van het tekort vast
    Gegeven de uitgave "C-1" voor 2027, geschat op 1.050,00 euro
    En de reden "R-1" van het tekort van 2027 bij "C-1"
    Als MOZa het budget van 2027 opvraagt
    Dan is het tekort 50,00 euro
    En is het tekort verklaard
    En staat bij de reden "R-1" een tekort van 50,00 euro

  Scenario: Wie de reden verkeerd koos, herstelt haar
    Gegeven de uitgave "C-1" voor 2027, geschat op 1.050,00 euro
    En de reden "R-1" van het tekort van 2027 bij "C-1"
    En de uitgave "C-2" voor 2027, geschat op 10,00 euro
    En de correctie van de reden bij "C-1" naar "R-2"
    Als MOZa het budget van 2027 opvraagt
    Dan staat bij de reden "R-2" een tekort van 50,00 euro
    En ontbreekt de reden van het tekort

  Scenario: Een kleiner tekort heeft geen nieuwe reden nodig
    Gegeven de uitgave "C-1" voor 2027, geschat op 1.050,00 euro
    En de reden "R-1" van het tekort van 2027 bij "C-1"
    En de wijziging van de claim "C-1" naar 1.020,00 euro voor 2027
    Als MOZa het budget van 2027 opvraagt
    Dan is het tekort 20,00 euro
    En is het tekort verklaard

  Scenario: Een reden vervalt met de claim
    Gegeven de uitgave "C-1" voor 2027, geschat op 1.040,00 euro
    En de uitgave "C-2" voor 2027, geschat op 10,00 euro
    En de reden "R-1" van het tekort van 2027 bij "C-2"
    En de intrekking van de claim "C-2"
    Als MOZa het budget van 2027 opvraagt
    Dan is het tekort 40,00 euro
    En ontbreekt de reden van het tekort

  Scenario: Een reden dekt geen ander tekort als haar claim lager wordt
    Gegeven de uitgave "C-1" voor 2027, geschat op 1.050,00 euro
    En de reden "R-1" van het tekort van 2027 bij "C-1"
    En de wijziging van de claim "C-1" naar 1.020,00 euro voor 2027
    En de uitgave "C-2" voor 2027, geschat op 0,01 euro
    Als MOZa het budget van 2027 opvraagt
    Dan is het tekort 20,01 euro
    En geldt de reden "R-1" voor een tekort tot 20,00 euro
    En ontbreekt de reden van het tekort

  Scenario: Een reden dekt niets meer als haar claim ver is verlaagd
    Gegeven de uitgave "C-1" voor 2027, geschat op 1.050,00 euro
    En de reden "R-1" van het tekort van 2027 bij "C-1"
    En de wijziging van de claim "C-1" naar 1,00 euro voor 2027
    En de uitgave "C-2" voor 2027, geschat op 1.049,00 euro
    Als MOZa het budget van 2027 opvraagt
    Dan is het tekort 50,00 euro
    En geldt de reden "R-1" voor een tekort tot 0,00 euro
    En ontbreekt de reden van het tekort

  Scenario: Een reden dekt niet meer dan het tekort van toen als haar claim hoger wordt
    Gegeven de uitgave "C-1" voor 2027, geschat op 1.050,00 euro
    En de reden "R-1" van het tekort van 2027 bij "C-1"
    En de toezegging bij "C-1" van 1.060,00 euro
    Als MOZa het budget van 2027 opvraagt
    Dan is het tekort 60,00 euro
    En geldt de reden "R-1" voor een tekort tot 50,00 euro
    En ontbreekt de reden van het tekort

  Scenario: Een kleiner tekort door een andere claim heeft geen nieuwe reden nodig
    Gegeven de uitgave "C-1" voor 2027, geschat op 500,00 euro
    En de toezegging bij "C-1" van 500,00 euro
    En de uitgave "C-2" voor 2027, geschat op 550,00 euro
    En de reden "R-1" van het tekort van 2027 bij "C-1"
    En de wijziging van de claim "C-2" naar 520,00 euro voor 2027
    Als MOZa het budget van 2027 opvraagt
    Dan is het tekort 20,00 euro
    En geldt de reden "R-1" voor een tekort tot 50,00 euro
    En is het tekort verklaard

  Scenario: Een ingetrokken reden geldt niet
    Gegeven de uitgave "C-1" voor 2027, geschat op 1.050,00 euro
    En de reden "R-1" van het tekort van 2027 bij "C-1"
    En de intrekking van de reden bij "C-1"
    Als MOZa het budget van 2027 opvraagt
    Dan is het tekort 50,00 euro
    En ontbreekt de reden van het tekort

  Scenario: Een reden geldt alleen in haar eigen jaar
    Gegeven de uitgave "C-1" voor 2027, geschat op 510,00 euro
    En de uitgave "C-2" voor 2027, geschat op 990,00 euro
    En de reden "R-1" van het tekort van 2027 bij "C-1"
    En de wijziging van de claim "C-1" naar 510,00 euro voor 2028
    Als MOZa het budget van 2028 opvraagt
    Dan is het tekort 10,00 euro
    En ontbreekt de reden van het tekort

  Scenario: Een verzoek dat twee keer aankomt, legt één addendum vast
    Gegeven de opdracht "C-1" voor 2027, geschat op 100,00 euro
    En de opdrachtbrief bij "C-1" van 90,00 euro
    En het addendum "A-1" bij de opdrachtbrief van "C-1" van 20,00 euro
    En hetzelfde verzoek nog eens
    Als MOZa het budget van 2027 opvraagt
    Dan is het geclaimde bedrag 110,00 euro

  Scenario: Zolang de opdrachtnemer en de budgethouder niet bekend zijn, telt een claim gewoon mee
    Gegeven de uitgave "C-1" voor 2027, geschat op 100,00 euro, zonder opdrachtnemer en budgethouder
    Als MOZa het budget van 2027 opvraagt
    Dan is het voorziene bedrag 100,00 euro
    En heeft "C-1" geen opdrachtnemer en geen budgethouder
    Gegeven de wijziging van de claim "C-1" naar 60,00 euro voor 2027
    Als MOZa het budget van 2027 opvraagt
    Dan is het voorziene bedrag 60,00 euro
    En heeft "C-1" een nieuwe aanvrager, opdrachtnemer en budgethouder en geen regel

  Abstract Scenario: RegelHet weigert een feit dat niet klopt
    Als MOZa een feit vastlegt met deze fout: <fout>
    Dan weigert RegelHet
    En is hetzelfde feit zonder de fout wel vast te leggen

    Voorbeelden:
      | fout                                                       |
      | een claim zonder bron                                      |
      | een claim met een lege vastlegger                          |
      | een claim met een lege rol                                 |
      | een claim met een leeg namens wie                          |
      | een claim met een naam erbij                               |
      | een claim met een leeg kenmerk                             |
      | een claim met een kenmerk dat al geldt                     |
      | een claim met het kenmerk van een ingetrokken claim        |
      | een claim van een onbekende soort                          |
      | een claim die naar een andere verwijst                     |
      | een claim zonder schatting                                 |
      | een claim met een negatieve schatting                      |
      | een claim boven tien miljard euro                          |
      | een claim met een halve cent                               |
      | een claim zonder begrotingsjaar                            |
      | een claim met een half jaartal                             |
      | een claim voor 1999                                        |
      | een claim voor 2101                                        |
      | een claim met een lege aanvrager                           |
      | een claim zonder aanvrager                                 |
      | een claim met een lege opdrachtnemer                       |
      | een claim met een lege budgethouder                        |
      | een claim met een lege regel                               |
      | een claim betaald uit een leeg kenmerk                     |
      | een opdracht betaald uit een opdracht                      |
      | een uitgave betaald uit een uitgave                        |
      | een uitgave betaald uit een onbekende opdracht             |
      | een uitgave betaald uit een opdracht van een ander jaar    |
      | een uitgave betaald uit een ingetrokken opdracht           |
      | een wijziging van een claim zonder verwijzing              |
      | een wijziging van een claim met een negatieve schatting    |
      | een wijziging van een opdracht naar betaald uit            |
      | een wijziging van een ingetrokken claim                    |
      | een correctie van een claim met een lege aanvrager         |
      | een correctie van een claim die naar een grondslag verwijst |
      | een grondslag zonder verwijzing                            |
      | een grondslag die naar een grondslag verwijst              |
      | een grondslag bij een ingetrokken claim                    |
      | een tweede opdrachtbrief                                   |
      | een tweede aanvaarde offerte                               |
      | een tweede uitgebrachte offerte                            |
      | een tweede toezegging                                      |
      | een grondslag zonder bedrag                                |
      | een grondslag met een negatief bedrag                      |
      | een grondslag boven tien miljard euro                      |
      | een toezegging zonder dag                                  |
      | een toezegging in de toekomst                              |
      | een toezegging voor 2000                                   |
      | een toezegging die pas morgen vastligt                     |
      | een opdrachtbrief zonder dag van vastlegging               |
      | een opdrachtbrief die pas morgen vastligt                  |
      | een opdrachtbrief van voor 2000                            |
      | een aanvaarde offerte die pas morgen vastligt              |
      | een wijziging van een opdrachtbrief                        |
      | een wijziging van een toezegging in de toekomst            |
      | een wijziging van een toezegging met een negatief bedrag   |
      | een wijziging van een offerte met een negatief bedrag      |
      | een correctie van een toezegging in de toekomst            |
      | een correctie van een toezegging met een negatief bedrag   |
      | een correctie van een offerte met een negatief bedrag      |
      | een correctie van een aanvaarde offerte met een negatief bedrag |
      | een correctie van een aanvaarde offerte in de toekomst     |
      | een correctie van een opdrachtbrief met een negatief bedrag |
      | een correctie van een opdrachtbrief in de toekomst         |
      | een correctie van een ingetrokken opdrachtbrief            |
      | een correctie van een toezegging die is vervangen          |
      | een correctie van een offerte die is vervangen             |
      | een correctie van een aanvaarde offerte die is vervangen   |
      | een correctie van een brief die is vervangen               |
      | een correctie van een brief bij een ingetrokken claim      |
      | een correctie van een andere soort grondslag               |
      | een addendum bij een claim                                 |
      | een addendum bij een toezegging                            |
      | een addendum bij een ingetrokken opdrachtbrief             |
      | een addendum bij een brief die is vervangen                |
      | een addendum bij een offerte waarvoor een opdrachtbrief is |
      | een addendum met een leeg kenmerk                          |
      | een addendum met een kenmerk dat al geldt                  |
      | een addendum met het kenmerk van een ingetrokken addendum  |
      | een addendum van nul                                       |
      | een addendum boven tien miljard euro                       |
      | een addendum onder min tien miljard euro                   |
      | een addendum dat pas morgen vastligt                       |
      | een correctie van een addendum van nul                     |
      | een correctie van een addendum dat pas morgen vastligt     |
      | een correctie van een ingetrokken addendum                 |
      | een reden zonder kenmerk                                   |
      | een reden zonder tekort                                    |
      | een reden bij een claim van een ander jaar                 |
      | een reden bij een ingetrokken claim                        |
      | een correctie van een reden zonder kenmerk                 |
      | een correctie van een ingetrokken reden                    |
      | een correctie van een reden die is vervangen               |
      | een reden bij een uitgave die niet meetelt                 |
      | een intrekking zonder verwijzing                           |
      | een grondslag zonder bron                                  |
      | een addendum zonder bron                                   |
      | een reden zonder bron                                      |
      | een wijziging zonder bron                                  |
      | een correctie zonder bron                                  |
      | een intrekking zonder bron                                 |
      | een intrekking van een intrekking                          |
      | een intrekking van een begrotingsregel                     |
      | een intrekking van een intrekking van een begrotingsregel  |
