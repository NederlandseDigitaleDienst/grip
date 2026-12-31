# language: nl
# Worked examples for the tests. All people, functions, mandates and amounts in them are invented.
Functionaliteit: Wie een uitgave wil doen, vraagt die aan, en iemand met een mandaat beslist erover

  Achtergrond:
    Gegeven een lege administratie op 2027-03-01
    En de structurele toekenning "TK-1" met 1.000,00 euro voor 2027 en 1.000,00 euro voor 2028
    En het mandaat "M-1" voor de functie "F-1" bij "odi" tot 500,00 euro, vanaf 2027-01-01
    En "persoon-2" vervult de functie "F-1" als "V-1" vanaf 2027-01-01

  Scenario: Zonder aanvragen is de lijst leeg
    Gegeven de uitgave "C-1" voor 2027, geschat op 100,00 euro
    Als MOZa de aanvragen opvraagt
    Dan zijn er 0 aanvragen

  Scenario: Een aanvraag is voorzien en wacht op toewijzing
    Gegeven de aanvraag "C-1" van "persoon-1" voor 2027, geschat op 100,00 euro
    Als MOZa het budget van 2027 opvraagt
    Dan is het voorziene bedrag 100,00 euro
    En is het geclaimde bedrag 0,00 euro
    En is de grondslag van "C-1" "schatting"
    Als MOZa de aanvragen opvraagt
    Dan zijn er 1 aanvragen
    En is "C-1" "wacht_op_toewijzing" voor 100,00 euro
    En heeft "C-1" geen beslisser
    En is over "C-1" te beslissen door "persoon-2" met "M-1"

  Scenario: Een toegewezen aanvraag wacht op een besluit
    Gegeven de aanvraag "C-1" van "persoon-1" voor 2027, geschat op 100,00 euro
    En de toewijzing van "C-1" aan "persoon-2"
    Als MOZa de aanvragen opvraagt
    Dan is "C-1" "wacht_op_besluit" voor 100,00 euro
    En beslist "persoon-2" over "C-1"

  Scenario: Een goedgekeurde aanvraag is geclaimd
    Gegeven de aanvraag "C-1" van "persoon-1" voor 2027, geschat op 100,00 euro
    En de toewijzing van "C-1" aan "persoon-2"
    En de goedkeuring van "C-1" door "persoon-2" met "M-1" voor 100,00 euro
    Als MOZa het budget van 2027 opvraagt
    Dan is het geclaimde bedrag 100,00 euro
    En is het voorziene bedrag 0,00 euro
    En is het beschikbare bedrag 900,00 euro
    En is de grondslag van "C-1" "goedkeuring"
    Als MOZa de aanvragen opvraagt
    Dan is "C-1" "goedgekeurd" voor 100,00 euro
    En beslist "persoon-2" over "C-1"
    En is over "C-1" door niemand te beslissen
    En staat bij het besluit over "C-1" dat 900,00 euro beschikbaar was
    En noemt het besluit over "C-1" het mandaat "M-1" en de dag 2027-03-01
    En is het besluit over "C-1" niet over een eigen aanvraag

  Scenario: Een afgewezen aanvraag telt niet meer mee, en staat nog in de lijst
    Gegeven de aanvraag "C-1" van "persoon-1" voor 2027, geschat op 100,00 euro
    En de toewijzing van "C-1" aan "persoon-2"
    En de afwijzing van "C-1" door "persoon-2" met "M-1" en reden "R-1"
    Als MOZa het budget van 2027 opvraagt
    Dan is het voorziene bedrag 0,00 euro
    En is het geclaimde bedrag 0,00 euro
    En is het beschikbare bedrag 1.000,00 euro
    En staat "C-1" niet in het budget
    Als MOZa de aanvragen opvraagt
    Dan is "C-1" "afgewezen" voor 100,00 euro
    En beslist "persoon-2" over "C-1"
    En is over "C-1" door niemand te beslissen
    En noemt het besluit over "C-1" de reden "R-1"
    En noemt het besluit over "C-1" het mandaat "M-1" en de dag 2027-03-01

  Scenario: Wat bij een aanvraag is genoemd, blijft staan na een afwijzing
    Gegeven de aanvraag "C-1" van "persoon-1" voor 2028, geschat op 100,00 euro, ten gunste van "persoon-5"
    Als MOZa de aanvragen opvraagt
    Dan is "C-1" aangevraagd door "persoon-1" voor 2028, ten gunste van "persoon-5"
    Gegeven de toewijzing van "C-1" aan "persoon-2"
    En de afwijzing van "C-1" door "persoon-2" met "M-1" en reden "R-1"
    Als MOZa de aanvragen opvraagt
    Dan is "C-1" aangevraagd door "persoon-1" voor 2028, ten gunste van "persoon-5"

  Abstract Scenario: Een mandaat geldt tot en met het maximum
    Gegeven de aanvraag "C-1" van "persoon-1" voor 2027, geschat op <bedrag> euro
    Als MOZa de aanvragen opvraagt
    Dan is over "C-1" <te beslissen>
    Als MOZa "C-1" toewijst aan "persoon-2"
    Dan <uitkomst> RegelHet

    Voorbeelden:
      | bedrag | te beslissen                        | uitkomst  |
      | 0,00   | te beslissen door "persoon-2" met "M-1" | aanvaardt |
      | 499,99 | te beslissen door "persoon-2" met "M-1" | aanvaardt |
      | 500,00 | te beslissen door "persoon-2" met "M-1" | aanvaardt |
      | 500,01 | door niemand te beslissen           | weigert   |

  Scenario: Een mandaat zonder maximum volstaat voor elk bedrag
    Gegeven het mandaat "M-2" voor de functie "F-2" zonder maximum, vanaf 2027-01-01
    En "persoon-3" vervult de functie "F-2" als "V-2" vanaf 2027-01-01
    En de aanvraag "C-1" van "persoon-1" voor 2027, geschat op 10.000.000.000,00 euro
    Als MOZa de aanvragen opvraagt
    Dan is over "C-1" te beslissen door "persoon-3" met "M-2"

  Abstract Scenario: Bevoegd is wie vandaag een mandaat heeft dat vandaag geldt
    Gegeven het mandaat "M-2" voor de functie "F-2" tot 500,00 euro, vanaf <mandaat vanaf>
    En het mandaat "M-2" eindigt op <mandaat tot en met>
    En "persoon-3" vervult de functie "F-2" als "V-2" vanaf <functie vanaf>
    En de functievervulling "V-2" eindigt op <functie tot en met>
    En de aanvraag "C-1" van "persoon-1" voor 2027, geschat op 100,00 euro
    Als MOZa "C-1" toewijst aan "persoon-3"
    Dan <uitkomst> RegelHet

    Voorbeelden:
      | mandaat vanaf | mandaat tot en met | functie vanaf | functie tot en met | uitkomst  |
      | 2027-03-01    | 2027-03-01         | 2027-03-01    | 2027-03-01         | aanvaardt |
      | 2027-03-02    | 2027-12-31         | 2027-01-01    | 2027-12-31         | weigert   |
      | 2027-01-01    | 2027-02-28         | 2027-01-01    | 2027-12-31         | weigert   |
      | 2027-01-01    | 2027-12-31         | 2027-03-02    | 2027-12-31         | weigert   |
      | 2027-01-01    | 2027-12-31         | 2027-01-01    | 2027-02-28         | weigert   |

  Scenario: Een persoon met twee functies heeft de mandaten van beide
    Gegeven het mandaat "M-2" voor de functie "F-2" tot 50,00 euro, vanaf 2027-01-01
    En het mandaat "M-3" voor de functie "F-2" zonder maximum, vanaf 2027-01-01
    En "persoon-2" vervult de functie "F-2" als "V-2" vanaf 2027-01-01
    En de aanvraag "C-1" van "persoon-1" voor 2027, geschat op 100,00 euro
    Als MOZa de aanvragen opvraagt
    Dan is over "C-1" te beslissen door "persoon-2" met "M-1, M-3"

  Scenario: Een functie twee keer vervullen geeft het mandaat één keer
    Gegeven "persoon-2" vervult de functie "F-1" als "V-2" vanaf 2027-02-01
    En de aanvraag "C-1" van "persoon-1" voor 2027, geschat op 100,00 euro
    Als MOZa de aanvragen opvraagt
    Dan is over "C-1" te beslissen door "persoon-2" met "M-1"

  Scenario: Wie een mandaat heeft, beslist niet over een eigen aanvraag
    Gegeven de aanvraag "C-1" van "persoon-2" voor 2027, geschat op 100,00 euro
    Als MOZa de aanvragen opvraagt
    Dan is over "C-1" door niemand te beslissen
    Als MOZa "C-1" toewijst aan "persoon-2"
    Dan weigert RegelHet op "beslisser_is_bevoegd"

  Scenario: Wie een aanvraag voor een ander vastlegt, beslist er ook niet over
    Gegeven de aanvraag "C-1" van "persoon-1" voor 2027, geschat op 100,00 euro, vastgelegd door "persoon-2"
    Als MOZa de aanvragen opvraagt
    Dan is over "C-1" door niemand te beslissen

  Scenario: Wie de uitgave aanvroeg, beslist er ook niet over als er later een andere aanvrager is
    Gegeven "persoon-3" vervult de functie "F-1" als "V-2" vanaf 2027-01-01
    En de aanvraag "C-1" van "persoon-2" voor 2027, geschat op 100,00 euro, vastgelegd door "persoon-1"
    Als MOZa de aanvragen opvraagt
    Dan is over "C-1" te beslissen door "persoon-3" met "M-1"
    Gegeven de wijziging van de claim "C-1" naar 100,00 euro voor 2027
    Als MOZa de aanvragen opvraagt
    Dan is "C-1" nu aangevraagd door "persoon-3"
    En is over "C-1" door niemand te beslissen

  Scenario: Het mandaat kan toestaan om over een eigen aanvraag te beslissen
    Gegeven het mandaat "M-2" voor de functie "F-1" tot 200,00 euro, met zelf beslissen, vanaf 2027-01-01
    En de aanvraag "C-1" van "persoon-2" voor 2027, geschat op 100,00 euro
    En de toewijzing van "C-1" aan "persoon-2"
    Als MOZa de aanvragen opvraagt
    Dan is over "C-1" te beslissen door "persoon-2" met "M-2"
    Als "persoon-2" "C-1" goedkeurt met "M-1" voor 100,00 euro
    Dan weigert RegelHet op "beslisser_is_bevoegd"
    Gegeven de goedkeuring van "C-1" door "persoon-2" met "M-2" voor 100,00 euro
    Als MOZa de aanvragen opvraagt
    Dan is "C-1" "goedgekeurd" voor 100,00 euro
    En is het besluit over "C-1" wel over een eigen aanvraag

  Scenario: Wie voordeel heeft van de uitgave, beslist er nooit over
    Gegeven het mandaat "M-2" voor de functie "F-1" zonder maximum, met zelf beslissen, vanaf 2027-01-01
    En de aanvraag "C-1" van "persoon-1" voor 2027, geschat op 100,00 euro, ten gunste van "persoon-2"
    En de aanvraag "C-2" van "persoon-2" voor 2027, geschat op 100,00 euro, ten gunste van "persoon-2"
    Als MOZa de aanvragen opvraagt
    Dan is over "C-1" door niemand te beslissen
    En is over "C-2" door niemand te beslissen

  Scenario: De laatste toewijzing geldt
    Gegeven "persoon-3" vervult de functie "F-1" als "V-2" vanaf 2027-01-01
    En de aanvraag "C-1" van "persoon-1" voor 2027, geschat op 100,00 euro
    En de toewijzing van "C-1" aan "persoon-2"
    En de toewijzing van "C-1" aan "persoon-3"
    Als "persoon-2" "C-1" goedkeurt met "M-1" voor 100,00 euro
    Dan weigert RegelHet op "beslisser_klopt"
    Als "persoon-3" "C-1" goedkeurt met "M-1" voor 100,00 euro
    Dan aanvaardt RegelHet

  Abstract Scenario: Zonder toewijzing beslist niemand
    Gegeven de aanvraag "C-1" van "persoon-1" voor 2027, geschat op 100,00 euro
    Als "persoon-2" "C-1" <besluit>
    Dan weigert RegelHet op "beslisser_klopt"

    Voorbeelden:
      | besluit                                |
      | goedkeurt met "M-1" voor 100,00 euro   |
      | afwijst met "M-1"                      |

  Abstract Scenario: Wie de aanvraag kreeg toegewezen, moet bij het besluit nog steeds bevoegd zijn
    Gegeven de aanvraag "C-1" van "persoon-1" voor 2027, geschat op 100,00 euro
    En de toewijzing van "C-1" aan "persoon-2"
    En <wat eindigt> eindigt op 2027-03-10
    En het is <dag>
    Als "persoon-2" "C-1" <besluit>
    Dan <uitkomst>

    Voorbeelden:
      | wat eindigt                 | dag        | besluit                              | uitkomst                                    |
      | het mandaat "M-1"           | 2027-03-10 | goedkeurt met "M-1" voor 100,00 euro | aanvaardt RegelHet                          |
      | het mandaat "M-1"           | 2027-03-11 | goedkeurt met "M-1" voor 100,00 euro | weigert RegelHet op "beslisser_is_bevoegd"  |
      | de functievervulling "V-1"  | 2027-03-11 | goedkeurt met "M-1" voor 100,00 euro | weigert RegelHet op "beslisser_is_bevoegd"  |
      | de functievervulling "V-1"  | 2027-03-10 | afwijst met "M-1"                    | aanvaardt RegelHet                          |
      | de functievervulling "V-1"  | 2027-03-11 | afwijst met "M-1"                    | weigert RegelHet op "beslisser_is_bevoegd"  |

  Scenario: Een mandaat dat na het besluit eindigt, verandert het besluit niet
    Gegeven de aanvraag "C-1" van "persoon-1" voor 2027, geschat op 100,00 euro
    En de toewijzing van "C-1" aan "persoon-2"
    En de goedkeuring van "C-1" door "persoon-2" met "M-1" voor 100,00 euro
    En het mandaat "M-1" eindigt op 2027-02-28
    Als MOZa de aanvragen opvraagt
    Dan is "C-1" "goedgekeurd" voor 100,00 euro
    Als MOZa het budget van 2027 opvraagt
    Dan is het geclaimde bedrag 100,00 euro

  Scenario: Een mandaat dat na het besluit wordt ingetrokken, verandert het besluit niet
    Gegeven de aanvraag "C-1" van "persoon-1" voor 2027, geschat op 100,00 euro
    En de toewijzing van "C-1" aan "persoon-2"
    En de goedkeuring van "C-1" door "persoon-2" met "M-1" voor 100,00 euro
    En de intrekking van het mandaat "M-1"
    Als MOZa de aanvragen opvraagt
    Dan is "C-1" "goedgekeurd" voor 100,00 euro
    En noemt het besluit over "C-1" het mandaat "M-1" en de dag 2027-03-01

  Scenario: Een bedrag dat na de aanvraag veranderde, is niet goed te keuren voor het oude bedrag
    Gegeven de aanvraag "C-1" van "persoon-1" voor 2027, geschat op 100,00 euro
    En de toewijzing van "C-1" aan "persoon-2"
    En de wijziging van de claim "C-1" naar 120,00 euro voor 2027
    Als "persoon-2" "C-1" goedkeurt met "M-1" voor 100,00 euro
    Dan weigert RegelHet op "goedkeuring_klopt"
    Als "persoon-2" "C-1" goedkeurt met "M-1" voor 119,99 euro
    Dan weigert RegelHet op "goedkeuring_klopt"
    Als "persoon-2" "C-1" goedkeurt met "M-1" voor 120,00 euro
    Dan aanvaardt RegelHet

  Scenario: Een bedrag dat na de aanvraag boven het maximum kwam, is niet meer goed te keuren
    Gegeven de aanvraag "C-1" van "persoon-1" voor 2027, geschat op 100,00 euro
    En de toewijzing van "C-1" aan "persoon-2"
    En de wijziging van de claim "C-1" naar 500,01 euro voor 2027
    Als "persoon-2" "C-1" goedkeurt met "M-1" voor 500,01 euro
    Dan weigert RegelHet op "beslisser_is_bevoegd"

  Scenario: Een bedrag dat na de goedkeuring verandert, verandert de goedkeuring niet
    Gegeven de aanvraag "C-1" van "persoon-1" voor 2027, geschat op 100,00 euro
    En de toewijzing van "C-1" aan "persoon-2"
    En de goedkeuring van "C-1" door "persoon-2" met "M-1" voor 100,00 euro
    En de wijziging van de claim "C-1" naar 300,00 euro voor 2027
    Als MOZa het budget van 2027 opvraagt
    Dan is het geclaimde bedrag 100,00 euro
    Als MOZa de aanvragen opvraagt
    Dan is "C-1" "goedgekeurd" voor 100,00 euro

  Abstract Scenario: Bij een tekort hoort een reden, die ook de reden van het tekort is
    Gegeven de opdracht "C-9" voor 2027, geschat op <al voorzien> euro
    En de aanvraag "C-1" van "persoon-1" voor 2027, geschat op 100,00 euro
    En de toewijzing van "C-1" aan "persoon-2"
    Als "persoon-2" "C-1" goedkeurt met "M-1" voor 100,00 euro
    Dan <zonder reden>
    Als "persoon-2" "C-1" goedkeurt met "M-1" voor 100,00 euro en reden "R-1"
    Dan <met reden>

    Voorbeelden:
      | al voorzien | zonder reden                                 | met reden                                |
      | 900,00      | aanvaardt RegelHet                           | weigert RegelHet op "aanvraag_is_open"   |
      | 900,01      | weigert RegelHet op "reden_bij_tekort_klopt" | aanvaardt RegelHet                       |

  Abstract Scenario: Het tekort bij een goedkeuring is dat van daarna, als er al een offerte lag
    Gegeven de opdracht "C-9" voor 2027, geschat op <al voorzien> euro
    En de aanvraag "C-1" van "persoon-1" voor 2027, geschat op 100,00 euro
    En de uitgebrachte offerte bij "C-1" van <offerte> euro
    En de toewijzing van "C-1" aan "persoon-2"
    Als "persoon-2" "C-1" goedkeurt met "M-1" voor 100,00 euro
    Dan <uitkomst>

    Voorbeelden:
      | al voorzien | offerte | uitkomst                                     |
      | 900,00      | 130,00  | aanvaardt RegelHet                           |
      | 900,01      | 90,00   | weigert RegelHet op "reden_bij_tekort_klopt" |

  Scenario: Een goedkeuring onder een uitgebrachte offerte verlaagt wat er meetelt
    Gegeven de aanvraag "C-1" van "persoon-1" voor 2027, geschat op 100,00 euro
    En de uitgebrachte offerte bij "C-1" van 130,00 euro
    En de toewijzing van "C-1" aan "persoon-2"
    Als MOZa het budget van 2027 opvraagt
    Dan is het beschikbare bedrag 870,00 euro
    Gegeven de goedkeuring van "C-1" door "persoon-2" met "M-1" voor 100,00 euro
    Als MOZa het budget van 2027 opvraagt
    Dan is het beschikbare bedrag 900,00 euro
    Als MOZa de aanvragen opvraagt
    Dan staat bij het besluit over "C-1" dat 900,00 euro beschikbaar was

  Scenario: De reden bij een goedkeuring hoort bij het tekort van na de goedkeuring
    Gegeven de opdracht "C-9" voor 2027, geschat op 950,00 euro
    En de aanvraag "C-1" van "persoon-1" voor 2027, geschat op 100,00 euro
    En de uitgebrachte offerte bij "C-1" van 90,00 euro
    En de toewijzing van "C-1" aan "persoon-2"
    En de goedkeuring van "C-1" door "persoon-2" met "M-1" voor 100,00 euro en reden "R-1"
    Als MOZa het budget van 2027 opvraagt
    Dan is het tekort 50,00 euro
    En dekt de reden "R-1" bij "C-1" een tekort tot 50,00 euro
    En ontbreekt er geen reden

  Scenario: De reden van een goedkeuring staat bij het tekort van het jaar
    Gegeven de opdracht "C-9" voor 2027, geschat op 900,01 euro
    En de aanvraag "C-1" van "persoon-1" voor 2027, geschat op 100,00 euro
    En de toewijzing van "C-1" aan "persoon-2"
    En de goedkeuring van "C-1" door "persoon-2" met "M-1" voor 100,00 euro en reden "R-1"
    Als MOZa het budget van 2027 opvraagt
    Dan is het tekort 0,01 euro
    En dekt de reden "R-1" bij "C-1" een tekort tot 0,01 euro
    En ontbreekt er geen reden
    Als MOZa de aanvragen opvraagt
    Dan noemt het besluit over "C-1" de reden "R-1"

  Scenario: De reden van een goedkeuring dekt geen tekort dat later groter wordt
    Gegeven de opdracht "C-9" voor 2027, geschat op 900,01 euro
    En de aanvraag "C-1" van "persoon-1" voor 2027, geschat op 100,00 euro
    En de toewijzing van "C-1" aan "persoon-2"
    En de goedkeuring van "C-1" door "persoon-2" met "M-1" voor 100,00 euro en reden "R-1"
    En de uitgave "C-2" voor 2027, geschat op 0,01 euro
    Als MOZa het budget van 2027 opvraagt
    Dan is het tekort 0,02 euro
    En dekt de reden "R-1" bij "C-1" een tekort tot 0,01 euro
    En ontbreekt er een reden

  Scenario: Een reden zonder tekort hoort alleen bij het besluit
    Gegeven de aanvraag "C-1" van "persoon-1" voor 2027, geschat op 100,00 euro
    En de toewijzing van "C-1" aan "persoon-2"
    En de goedkeuring van "C-1" door "persoon-2" met "M-1" voor 100,00 euro en reden "R-1"
    Als MOZa het budget van 2027 opvraagt
    Dan zijn er geen redenen
    Als MOZa de aanvragen opvraagt
    Dan noemt het besluit over "C-1" de reden "R-1"

  Scenario: Een ingetrokken goedkeuring neemt haar reden mee en laat de aanvraag weer wachten
    Gegeven de opdracht "C-9" voor 2027, geschat op 900,01 euro
    En de aanvraag "C-1" van "persoon-1" voor 2027, geschat op 100,00 euro
    En de toewijzing van "C-1" aan "persoon-2"
    En de goedkeuring van "C-1" door "persoon-2" met "M-1" voor 100,00 euro en reden "R-1"
    En de intrekking van de goedkeuring bij "C-1"
    Als MOZa het budget van 2027 opvraagt
    Dan is het geclaimde bedrag 0,00 euro
    En is het voorziene bedrag 1.000,01 euro
    En is de grondslag van "C-1" "schatting"
    En zijn er geen redenen
    Als MOZa de aanvragen opvraagt
    Dan is "C-1" "wacht_op_besluit" voor 100,00 euro
    En beslist "persoon-2" over "C-1"
    Als "persoon-2" "C-1" afwijst met "M-1"
    Dan aanvaardt RegelHet

  Scenario: Een ingetrokken toewijzing laat de vorige weer gelden
    Gegeven "persoon-3" vervult de functie "F-1" als "V-2" vanaf 2027-01-01
    En de aanvraag "C-1" van "persoon-1" voor 2027, geschat op 100,00 euro
    En de toewijzing van "C-1" aan "persoon-2"
    En de toewijzing van "C-1" aan "persoon-3"
    En de intrekking van de toewijzing bij "C-1"
    Als MOZa de aanvragen opvraagt
    Dan beslist "persoon-2" over "C-1"

  Scenario: Een ingetrokken aanvraag laat een gewone uitgave achter
    Gegeven de aanvraag "C-1" van "persoon-1" voor 2027, geschat op 100,00 euro
    En de toewijzing van "C-1" aan "persoon-2"
    En de intrekking van de aanvraag bij "C-1"
    Als MOZa de aanvragen opvraagt
    Dan zijn er 0 aanvragen
    Als MOZa het budget van 2027 opvraagt
    Dan is het voorziene bedrag 100,00 euro
    Als "persoon-2" "C-1" goedkeurt met "M-1" voor 100,00 euro
    Dan weigert RegelHet op "aanvraag_is_open"

  Scenario: Een nieuwe aanvraag bij dezelfde uitgave begint opnieuw
    Gegeven de aanvraag "C-1" van "persoon-1" voor 2027, geschat op 100,00 euro
    En de toewijzing van "C-1" aan "persoon-2"
    En de goedkeuring van "C-1" door "persoon-2" met "M-1" voor 100,00 euro
    En de intrekking van de aanvraag bij "C-1"
    Als MOZa het budget van 2027 opvraagt
    Dan is de grondslag van "C-1" "schatting"
    Gegeven een nieuwe aanvraag bij de uitgave "C-1"
    Als MOZa de aanvragen opvraagt
    Dan is "C-1" "wacht_op_toewijzing" voor 100,00 euro
    En heeft "C-1" geen beslisser

  Scenario: Een ingetrokken uitgave neemt de aanvraag mee
    Gegeven de aanvraag "C-1" van "persoon-1" voor 2027, geschat op 100,00 euro
    En de toewijzing van "C-1" aan "persoon-2"
    En de intrekking van de claim "C-1"
    Als MOZa de aanvragen opvraagt
    Dan zijn er 0 aanvragen
    Als MOZa het budget van 2027 opvraagt
    Dan staat "C-1" niet in het budget

  Abstract Scenario: Wat zwaarder weegt dan een goedkeuring, bepaalt daarna het bedrag
    Gegeven de aanvraag "C-1" van "persoon-1" voor 2027, geschat op 100,00 euro
    En de toewijzing van "C-1" aan "persoon-2"
    En de goedkeuring van "C-1" door "persoon-2" met "M-1" voor 100,00 euro
    En de <grondslag> bij "C-1" van 130,00 euro
    Als MOZa het budget van 2027 opvraagt
    Dan is het geclaimde bedrag 130,00 euro
    Als MOZa de aanvragen opvraagt
    Dan is "C-1" "goedgekeurd" voor 100,00 euro

    Voorbeelden:
      | grondslag         |
      | toezegging        |
      | aanvaarde offerte |
      | opdrachtbrief     |

  Scenario: Een uitgebrachte offerte weegt minder dan een goedkeuring
    Gegeven de aanvraag "C-1" van "persoon-1" voor 2027, geschat op 100,00 euro
    En de toewijzing van "C-1" aan "persoon-2"
    En de goedkeuring van "C-1" door "persoon-2" met "M-1" voor 100,00 euro
    En de uitgebrachte offerte bij "C-1" van 130,00 euro
    Als MOZa het budget van 2027 opvraagt
    Dan is het geclaimde bedrag 100,00 euro
    En is het voorziene bedrag 0,00 euro
    En is de grondslag van "C-1" "goedkeuring"

  Scenario: Een aanvraag die uit een opdracht wordt betaald, telt niet dubbel en heeft geen reden nodig
    Gegeven de opdracht "C-9" voor 2027, geschat op 1.000,01 euro
    En de aanvraag "C-1" van "persoon-1" voor 2027, geschat op 100,00 euro, betaald uit "C-9"
    En de toewijzing van "C-1" aan "persoon-2"
    En de goedkeuring van "C-1" door "persoon-2" met "M-1" voor 100,00 euro
    Als MOZa het budget van 2027 opvraagt
    Dan is het voorziene bedrag 1.000,01 euro
    En is het geclaimde bedrag 0,00 euro

  Abstract Scenario: Zolang over een aanvraag niet is beslist, is er niets toe te zeggen
    Gegeven de aanvraag "C-1" van "persoon-1" voor 2027, geschat op 100,00 euro
    En de toewijzing van "C-1" aan "persoon-2"
    Als MOZa de <grondslag> bij "C-1" vastlegt voor 90,00 euro
    Dan <uitkomst>
    Gegeven de goedkeuring van "C-1" door "persoon-2" met "M-1" voor 100,00 euro
    Als MOZa de opdrachtbrief bij "C-1" vastlegt voor 90,00 euro
    Dan aanvaardt RegelHet

    Voorbeelden:
      | grondslag            | uitkomst                                   |
      | toezegging           | weigert RegelHet op "aanvraag_is_besloten" |
      | aanvaarde offerte    | weigert RegelHet op "aanvraag_is_besloten" |
      | opdrachtbrief        | weigert RegelHet op "aanvraag_is_besloten" |
      | uitgebrachte offerte | aanvaardt RegelHet                         |

  Scenario: Zonder de aanvraag is een uitgave weer gewoon toe te zeggen
    Gegeven de aanvraag "C-1" van "persoon-1" voor 2027, geschat op 100,00 euro
    En de intrekking van de aanvraag bij "C-1"
    Als MOZa de toezegging bij "C-1" vastlegt voor 90,00 euro
    Dan aanvaardt RegelHet

  Abstract Scenario: Wat al is toegezegd, is niet meer af te wijzen
    Gegeven de aanvraag "C-1" van "persoon-1" voor 2027, geschat op 100,00 euro
    En de toewijzing van "C-1" aan "persoon-2"
    En de goedkeuring van "C-1" door "persoon-2" met "M-1" voor 100,00 euro
    En de <grondslag> bij "C-1" van 900,01 euro
    En de intrekking van de goedkeuring bij "C-1"
    Als "persoon-2" "C-1" afwijst met "M-1"
    Dan weigert RegelHet op "is_af_te_wijzen"
    Gegeven de intrekking van de <grondslag> bij "C-1"
    Als "persoon-2" "C-1" afwijst met "M-1"
    Dan aanvaardt RegelHet

    Voorbeelden:
      | grondslag         |
      | toezegging        |
      | aanvaarde offerte |
      | opdrachtbrief     |

  Scenario: Een goedkeuring bij een opdrachtbrief die al geldt, verandert het bedrag niet
    Gegeven de aanvraag "C-1" van "persoon-1" voor 2027, geschat op 100,00 euro
    En de toewijzing van "C-1" aan "persoon-2"
    En de goedkeuring van "C-1" door "persoon-2" met "M-1" voor 100,00 euro
    En de opdrachtbrief bij "C-1" van 1.000,01 euro
    En de intrekking van de goedkeuring bij "C-1"
    Als "persoon-2" "C-1" goedkeurt met "M-1" voor 100,00 euro
    Dan weigert RegelHet op "reden_bij_tekort_klopt"
    Als "persoon-2" "C-1" goedkeurt met "M-1" voor 100,00 euro en reden "R-1"
    Dan aanvaardt RegelHet
    Als MOZa het budget van 2027 opvraagt
    Dan dekt de reden "R-1" bij "C-1" een tekort tot 0,01 euro
    En ontbreekt er geen reden

  Scenario: Een aanvraag die is afgewezen, is met hetzelfde kenmerk niet opnieuw vast te leggen
    Gegeven de aanvraag "C-1" van "persoon-1" voor 2027, geschat op 100,00 euro
    En de toewijzing van "C-1" aan "persoon-2"
    En de afwijzing van "C-1" door "persoon-2" met "M-1" en reden "R-1"
    Als MOZa opnieuw een uitgave "C-1" vastlegt
    Dan weigert RegelHet op "claim_is_nieuw"

  Abstract Scenario: Na een besluit is er niets meer te beslissen
    Gegeven de aanvraag "C-1" van "persoon-1" voor 2027, geschat op 100,00 euro
    En de toewijzing van "C-1" aan "persoon-2"
    En de <besluit>
    Als <wat daarna komt>
    Dan weigert RegelHet op "aanvraag_is_open"

    Voorbeelden:
      | besluit                                                              | wat daarna komt                                    |
      | goedkeuring van "C-1" door "persoon-2" met "M-1" voor 100,00 euro    | MOZa "C-1" toewijst aan "persoon-2"                |
      | goedkeuring van "C-1" door "persoon-2" met "M-1" voor 100,00 euro    | "persoon-2" "C-1" goedkeurt met "M-1" voor 100,00 euro |
      | goedkeuring van "C-1" door "persoon-2" met "M-1" voor 100,00 euro    | "persoon-2" "C-1" afwijst met "M-1"                |
      | afwijzing van "C-1" door "persoon-2" met "M-1" en reden "R-1"        | MOZa "C-1" toewijst aan "persoon-2"                |
      | afwijzing van "C-1" door "persoon-2" met "M-1" en reden "R-1"        | "persoon-2" "C-1" goedkeurt met "M-1" voor 100,00 euro |

  Abstract Scenario: Over een uitgave zonder aanvraag is niet te beslissen
    Gegeven de uitgave "C-1" voor 2027, geschat op 100,00 euro
    Als <wat>
    Dan weigert RegelHet op "aanvraag_is_open"

    Voorbeelden:
      | wat                                                    |
      | MOZa "C-1" toewijst aan "persoon-2"                    |
      | "persoon-2" "C-1" goedkeurt met "M-1" voor 100,00 euro |
      | "persoon-2" "C-1" afwijst met "M-1"                    |

  Abstract Scenario: Aan te vragen is alleen een uitgave die nog niet is geclaimd en geen aanvraag heeft
    Gegeven de <soort> "C-1" voor 2027, geschat op 100,00 euro
    En <wat er is>
    Als MOZa een aanvraag vastlegt bij "C-1"
    Dan <uitkomst>

    Voorbeelden:
      | soort    | wat er is                                           | uitkomst                              |
      | uitgave  | de uitgebrachte offerte bij "C-1" van 90,00 euro    | aanvaardt RegelHet                    |
      | uitgave  | de toezegging bij "C-1" van 90,00 euro              | weigert RegelHet op "is_aan_te_vragen" |
      | uitgave  | de aanvaarde offerte bij "C-1" van 90,00 euro       | weigert RegelHet op "is_aan_te_vragen" |
      | uitgave  | de opdrachtbrief bij "C-1" van 90,00 euro           | weigert RegelHet op "is_aan_te_vragen" |
      | uitgave  | een nieuwe aanvraag bij de uitgave "C-1"            | weigert RegelHet op "is_aan_te_vragen" |
      | uitgave  | de intrekking van de claim "C-1"                    | weigert RegelHet op "is_aan_te_vragen" |
      | opdracht | de uitgebrachte offerte bij "C-1" van 90,00 euro    | weigert RegelHet op "is_aan_te_vragen" |

  Abstract Scenario: Een opdrachtnemer en budgethouder die niet bekend zijn, mogen bij een wijziging leeg blijven
    Gegeven de aanvraag "C-1" van "persoon-1" voor 2027, geschat op 100,00 euro
    Als MOZa een <soort> van de claim "C-1" vastlegt zonder <partij>
    Dan aanvaardt RegelHet
    Als MOZa een <soort> van de claim "C-1" vastlegt met alle partijen
    Dan aanvaardt RegelHet
    Als MOZa een <soort> van de claim "C-1" vastlegt zonder <partij>
    Dan weigert RegelHet op "partijen_blijven_bekend"
    Als MOZa een <soort> van de claim "C-1" vastlegt zonder <partij> te noemen
    Dan weigert RegelHet op "partijen_blijven_bekend"

    Voorbeelden:
      | soort     | partij        |
      | wijziging | opdrachtnemer |
      | wijziging | budgethouder  |
      | correctie | opdrachtnemer |
      | correctie | budgethouder  |

  Scenario: Een aanvraag die niet noemt wie voordeel heeft, is voor niemand in het bijzonder
    Gegeven de uitgave "C-1" voor 2027, geschat op 100,00 euro
    Als MOZa een aanvraag vastlegt bij "C-1" zonder te noemen wie voordeel heeft
    Dan aanvaardt RegelHet
    Als MOZa de aanvragen opvraagt
    Dan heeft bij "C-1" niemand in het bijzonder voordeel

  Scenario: Een goedkeuring bij een tekort die geen reden noemt, wordt geweigerd
    Gegeven de opdracht "C-9" voor 2027, geschat op 900,01 euro
    En de aanvraag "C-1" van "persoon-1" voor 2027, geschat op 100,00 euro
    En de toewijzing van "C-1" aan "persoon-2"
    Als "persoon-2" "C-1" goedkeurt voor 100,00 euro zonder de reden te noemen
    Dan weigert RegelHet

  Abstract Scenario: Een feit over een aanvraag dat niet klopt, wordt geweigerd
    Als MOZa een <soort> vastlegt met deze fout: <fout>
    Dan weigert RegelHet
    En is hetzelfde feit zonder de fout wel vast te leggen

    Voorbeelden:
      | soort       | fout                                 |
      | aanvraag    | een lege bron                        |
      | aanvraag    | een lege toelichting                 |
      | aanvraag    | zonder toelichting                   |
      | aanvraag    | een lege ten gunste van              |
      | aanvraag    | een bedrag erbij                     |
      | aanvraag    | zonder verwijzing                    |
      | aanvraag    | een verwijzing naar een offerte      |
      | aanvraag    | een verwijzing naar een wijziging van de claim |
      | aanvraag    | een verwijzing naar een correctie van de claim |
      | aanvraag    | een verwijzing naar een mandaat |
      | aanvraag    | een verwijzing naar iemand in een functie |
      | aanvraag    | een verwijzing naar een addendum |
      | aanvraag    | een verwijzing naar een reden van een tekort |
      | toewijzing  | een lege vastlegger                  |
      | toewijzing  | een lege beslisser                   |
      | toewijzing  | een beslisser zonder mandaat         |
      | toewijzing  | een verwijzing naar de aanvraag      |
      | toewijzing  | een verwijzing naar een wijziging van de claim |
      | toewijzing  | een verwijzing naar een correctie van de claim |
      | toewijzing  | een verwijzing naar een mandaat |
      | toewijzing  | een verwijzing naar iemand in een functie |
      | toewijzing  | een verwijzing naar een addendum |
      | toewijzing  | een verwijzing naar een reden van een tekort |
      | goedkeuring | een leeg namens wie                  |
      | goedkeuring | een leeg mandaat                     |
      | goedkeuring | een mandaat van een ander            |
      | goedkeuring | een onbekend mandaat                 |
      | goedkeuring | een lege reden                       |
      | goedkeuring | zonder bedrag                        |
      | goedkeuring | een verwijzing naar de aanvraag      |
      | goedkeuring | een verwijzing naar een wijziging van de claim |
      | goedkeuring | een verwijzing naar een correctie van de claim |
      | goedkeuring | een verwijzing naar een mandaat |
      | goedkeuring | een verwijzing naar iemand in een functie |
      | goedkeuring | een verwijzing naar een addendum |
      | goedkeuring | een verwijzing naar een reden van een tekort |
      | afwijzing   | een lege rol                         |
      | afwijzing   | een mandaat van een ander            |
      | afwijzing   | een lege reden                       |
      | afwijzing   | zonder reden                         |
      | afwijzing   | een bedrag erbij                     |
      | afwijzing   | een verwijzing naar de aanvraag      |
      | afwijzing   | een verwijzing naar een wijziging van de claim |
      | afwijzing   | een verwijzing naar een correctie van de claim |
      | afwijzing   | een verwijzing naar een mandaat |
      | afwijzing   | een verwijzing naar iemand in een functie |
      | afwijzing   | een verwijzing naar een addendum |
      | afwijzing   | een verwijzing naar een reden van een tekort |

  Scenario: Een afwijzing is niet in te trekken
    Gegeven de aanvraag "C-1" van "persoon-1" voor 2027, geschat op 100,00 euro
    En de toewijzing van "C-1" aan "persoon-2"
    En de afwijzing van "C-1" door "persoon-2" met "M-1" en reden "R-1"
    Als MOZa de afwijzing van "C-1" intrekt
    Dan weigert RegelHet op "verwijzing_klopt"
