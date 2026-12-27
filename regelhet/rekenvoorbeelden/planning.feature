# language: nl
# Worked examples for the tests. All facts and amounts in them are invented.
Functionaliteit: De planning verdeelt het budget over begrotingsregels

  Achtergrond:
    Gegeven een lege administratie op 2027-03-01
    En de structurele toekenning "TK-1" met 1.000,00 euro voor 2027 en 500,00 euro voor 2028

  Scenario: Zonder begrotingsregels is het hele budget nog te verdelen
    Als MOZa het budget van 2027 opvraagt
    Dan is het geplande bedrag 0,00 euro
    En is het verschil met het budget 1.000,00 euro
    En zijn er geen begrotingsregels

  Scenario: De regels tellen op per activiteit
    Gegeven de begrotingsregel "R-1" bij activiteit "A-1" met 400,25 euro voor 2027
    En de begrotingsregel "R-2" bij activiteit "A-1" met 100,00 euro voor 2027
    En de begrotingsregel "R-3" bij activiteit "A-2" met 300,00 euro voor 2027
    Als MOZa het budget van 2027 opvraagt
    Dan is het ingediende bedrag 800,25 euro
    En is het geplande bedrag 800,25 euro
    En is het verschil met het budget 199,75 euro
    En heeft activiteit "A-1" 500,25 euro ingediend en 500,25 euro huidig
    En heeft activiteit "A-2" 300,00 euro ingediend en 300,00 euro huidig

  Scenario: Een planning boven het budget heeft een negatief verschil
    Gegeven de begrotingsregel "R-1" bij activiteit "A-1" met 1.100,00 euro voor 2027
    Als MOZa het budget van 2027 opvraagt
    Dan is het verschil met het budget -100,00 euro
    En is het beschikbare bedrag 1.000,00 euro

  Scenario: Na een wijziging staan het ingediende en het huidige bedrag naast elkaar
    Gegeven de begrotingsregel "R-1" bij activiteit "A-1" met 400,00 euro voor 2027
    En de begrotingsregel "R-2" bij activiteit "A-1" met 100,00 euro voor 2027
    En de begrotingsregel "R-3" bij activiteit "A-2" met 10,00 euro voor 2027
    En wijziging "W-1" van regel "R-1" naar 350,00 euro voor 2027, om reden "RE-1"
    En wijziging "W-2" van regel "R-3" naar 25,00 euro voor 2027, om reden "RE-2"
    Als MOZa het budget van 2027 opvraagt
    Dan heeft regel "R-1" 400,00 euro ingediend en 350,00 euro huidig, om reden "RE-1"
    En heeft regel "R-2" 100,00 euro ingediend en 100,00 euro huidig, zonder reden
    En heeft activiteit "A-1" 500,00 euro ingediend en 450,00 euro huidig
    En heeft activiteit "A-2" 10,00 euro ingediend en 25,00 euro huidig
    En is het ingediende bedrag 510,00 euro
    En is het geplande bedrag 475,00 euro

  Scenario: De laatst vastgelegde wijziging geldt
    Gegeven de begrotingsregel "R-1" bij activiteit "A-1" met 400,00 euro voor 2027
    En de begrotingsregel "R-2" bij activiteit "A-1" met 100,00 euro voor 2027
    En wijziging "W-1" van regel "R-1" naar 350,00 euro voor 2027, om reden "RE-1"
    En wijziging "W-2" van regel "R-2" naar 120,00 euro voor 2027, om reden "RE-2"
    En wijziging "W-3" van regel "R-1" naar 300,00 euro voor 2027, om reden "RE-3"
    Als MOZa het budget van 2027 opvraagt
    Dan heeft regel "R-1" 400,00 euro ingediend en 300,00 euro huidig, om reden "RE-3"
    En heeft regel "R-2" 100,00 euro ingediend en 120,00 euro huidig, om reden "RE-2"

  Scenario: Na een ingetrokken wijziging geldt de vorige, en een nieuwe wijziging is weer de laatste
    Gegeven de begrotingsregel "R-1" bij activiteit "A-1" met 400,00 euro voor 2027
    En wijziging "W-1" van regel "R-1" naar 350,00 euro voor 2027, om reden "RE-1"
    En wijziging "W-2" van regel "R-1" naar 300,00 euro voor 2027, om reden "RE-2"
    En de intrekking van wijziging "W-2"
    Als MOZa het budget van 2027 opvraagt
    Dan heeft regel "R-1" 400,00 euro ingediend en 350,00 euro huidig, om reden "RE-1"
    Gegeven wijziging "W-3" van regel "R-1" naar 250,00 euro voor 2027, om reden "RE-3"
    Als MOZa het budget van 2027 opvraagt
    Dan heeft regel "R-1" 400,00 euro ingediend en 250,00 euro huidig, om reden "RE-3"

  Scenario: Een ingetrokken wijziging neemt haar correctie mee
    Gegeven de begrotingsregel "R-1" bij activiteit "A-1" met 400,00 euro voor 2027
    En de begrotingsregel "R-2" bij activiteit "A-1" met 100,00 euro voor 2027
    En wijziging "W-1" van regel "R-1" naar 350,00 euro voor 2027, om reden "RE-1"
    En de correctie van wijziging "W-1" naar 360,00 euro voor 2027, om reden "RE-2"
    En de intrekking van wijziging "W-1"
    Als MOZa het budget van 2027 opvraagt
    Dan heeft regel "R-1" 400,00 euro ingediend en 400,00 euro huidig, zonder reden
    En heeft regel "R-2" 100,00 euro ingediend en 100,00 euro huidig, zonder reden

  Scenario: Een wijziging is te herstellen en blijft op haar plaats
    Gegeven de begrotingsregel "R-1" bij activiteit "A-1" met 400,00 euro voor 2027
    En wijziging "W-1" van regel "R-1" naar 35,00 euro voor 2027, om reden "RE-1"
    En wijziging "W-2" van regel "R-1" naar 300,00 euro voor 2027, om reden "RE-2"
    En de correctie van wijziging "W-1" naar 350,00 euro voor 2027, om reden "RE-3"
    Als MOZa het budget van 2027 opvraagt
    Dan heeft regel "R-1" 400,00 euro ingediend en 300,00 euro huidig, om reden "RE-2"
    Gegeven de correctie van wijziging "W-2" naar 310,00 euro voor 2027, om reden "RE-4"
    Als MOZa het budget van 2027 opvraagt
    Dan heeft regel "R-1" 400,00 euro ingediend en 310,00 euro huidig, om reden "RE-4"

  Scenario: Een correctie van een regel herstelt het ingediende bedrag
    Gegeven de begrotingsregel "R-1" bij activiteit "A-1" met 40,00 euro voor 2027
    En de begrotingsregel "R-2" bij activiteit "A-1" met 40,00 euro voor 2027
    En wijziging "W-1" van regel "R-2" naar 350,00 euro voor 2027, om reden "RE-1"
    En de correctie van regel "R-1" naar functieregel bij activiteit "A-2" met 400,00 euro voor 2027
    En de correctie van regel "R-2" naar functieregel bij activiteit "A-2" met 400,00 euro voor 2027
    Als MOZa het budget van 2027 opvraagt
    Dan heeft regel "R-1" 400,00 euro ingediend en 400,00 euro huidig, zonder reden
    En heeft regel "R-2" 400,00 euro ingediend en 350,00 euro huidig, om reden "RE-1"
    En heeft activiteit "A-2" 800,00 euro ingediend en 750,00 euro huidig
    En staat voor "A-2" samen 750,00 euro aan functieregels

  Scenario: Een regel die later bijkomt, heeft niets ingediend
    Gegeven de begrotingsregel "R-1" bij activiteit "A-1" met 0,00 euro voor 2027
    En wijziging "W-1" van regel "R-1" naar 80,00 euro voor 2027, om reden "RE-1"
    Als MOZa het budget van 2027 opvraagt
    Dan heeft regel "R-1" 0,00 euro ingediend en 80,00 euro huidig, om reden "RE-1"
    En is het verschil met het budget 920,00 euro

  Scenario: Elk jaar heeft een eigen bedrag
    Gegeven de begrotingsregel "R-1" bij activiteit "A-1" met 400,00 euro voor 2027 en 200,00 euro voor 2028
    En de begrotingsregel "R-2" bij activiteit "A-1" met 100,00 euro voor 2027
    Als MOZa het budget van 2028 opvraagt
    Dan bestaan de begrotingsregels uit "R-1"
    En heeft regel "R-1" 200,00 euro ingediend en 200,00 euro huidig, zonder reden
    En is het verschil met het budget 300,00 euro

  Scenario: Een wijziging noemt alle jaren opnieuw
    Gegeven de begrotingsregel "R-1" bij activiteit "A-1" met 400,00 euro voor 2027 en 200,00 euro voor 2028
    En wijziging "W-1" van regel "R-1" naar 150,00 euro voor 2029 en 160,00 euro voor 2030, om reden "RE-1"
    Als MOZa het budget van 2027 opvraagt
    Dan heeft regel "R-1" 400,00 euro ingediend en 0,00 euro huidig, om reden "RE-1"
    Als MOZa het budget van 2030 opvraagt
    Dan heeft regel "R-1" 0,00 euro ingediend en 160,00 euro huidig, om reden "RE-1"
    Als MOZa het budget van 2031 opvraagt
    Dan zijn er geen begrotingsregels
    Als MOZa het budget van 2026 opvraagt
    Dan zijn er geen begrotingsregels

  Scenario: Een ingetrokken regel telt niet mee
    Gegeven de begrotingsregel "R-1" bij activiteit "A-1" met 400,00 euro voor 2027
    En de begrotingsregel "R-2" bij activiteit "A-2" met 100,00 euro voor 2027
    En wijziging "W-1" van regel "R-1" naar 350,00 euro voor 2027, om reden "RE-1"
    En de correctie van regel "R-1" naar functieregel bij activiteit "A-1" met 410,00 euro voor 2027
    En de intrekking van regel "R-1"
    Als MOZa het budget van 2027 opvraagt
    Dan is het geplande bedrag 100,00 euro
    En bestaan de begrotingsregels uit "R-2"

  Scenario: Per regel en per activiteit staat wat is geclaimd en voorzien
    Gegeven de begrotingsregel "R-1" bij activiteit "A-1" met 400,00 euro voor 2027
    En de begrotingsregel "R-2" bij activiteit "A-1" met 100,00 euro voor 2027
    En de begrotingsregel "R-3" bij activiteit "A-2" met 50,00 euro voor 2027
    En de opdracht "C-1" voor 2027, geschat op 90,00 euro, bij regel "R-1"
    En de opdrachtbrief bij "C-1" van 95,00 euro
    En de uitgave "C-2" voor 2027, geschat op 20,00 euro, bij regel "R-1"
    En de uitgave "C-3" voor 2027, geschat op 30,00 euro, bij regel "R-2"
    En de opdracht "C-4" voor 2027, geschat op 60,00 euro, bij regel "R-3"
    En de toezegging bij "C-4" van 60,00 euro
    En de opdracht "C-5" voor 2027, geschat op 7,00 euro, bij regel "R-2"
    En de opdrachtbrief bij "C-5" van 7,00 euro
    Als MOZa het budget van 2027 opvraagt
    Dan is van regel "R-1" 95,00 euro geclaimd en 20,00 euro voorzien
    En is van regel "R-2" 7,00 euro geclaimd en 30,00 euro voorzien
    En is van activiteit "A-1" 102,00 euro geclaimd en 50,00 euro voorzien
    En is van activiteit "A-2" 60,00 euro geclaimd en 0,00 euro voorzien
    En is het geclaimde bedrag zonder regel 0,00 euro
    En is het voorziene bedrag zonder regel 0,00 euro

  Scenario: Een claim zonder regel in het jaar staat apart
    Gegeven de begrotingsregel "R-1" bij activiteit "A-1" met 400,00 euro voor 2027
    En de begrotingsregel "R-2" bij activiteit "A-1" met 100,00 euro voor 2028
    En de begrotingsregel "R-3" bij activiteit "A-1" met 100,00 euro voor 2027
    En de opdracht "C-1" voor 2027, geschat op 10,00 euro
    En de opdrachtbrief bij "C-1" van 11,00 euro
    En de uitgave "C-2" voor 2027, geschat op 20,00 euro, bij regel "R-2"
    En de uitgave "C-3" voor 2027, geschat op 30,00 euro, bij regel "R-3"
    En de uitgave "C-4" voor 2027, geschat op 40,00 euro, bij regel "R-9"
    En de uitgave "C-5" voor 2027, geschat op 50,00 euro, bij regel "R-1"
    En de intrekking van regel "R-3"
    Als MOZa het budget van 2027 opvraagt
    Dan is het geclaimde bedrag zonder regel 11,00 euro
    En is het voorziene bedrag zonder regel 90,00 euro
    En is van regel "R-1" 0,00 euro geclaimd en 50,00 euro voorzien

  Scenario: Wie alleen totalen ziet, krijgt functieregels opgeteld per activiteit
    Gegeven de functieregel "F-1" bij activiteit "A-1" met 100,00 euro voor 2027
    En de functieregel "F-2" bij activiteit "A-1" met 110,00 euro voor 2027
    En de functieregel "F-3" bij activiteit "A-2" met 120,00 euro voor 2027
    En de functieregel "F-4" bij activiteit "A-2" met 130,00 euro voor 2027
    En de begrotingsregel "R-1" bij activiteit "A-1" met 5,00 euro voor 2027
    Als MOZa het budget van 2027 opvraagt
    Dan staat voor "A-1" samen 210,00 euro aan functieregels
    En staat voor "A-2" samen 250,00 euro aan functieregels

  Scenario: Activiteiten met één functieregel worden samengevoegd
    Gegeven de functieregel "F-1" bij activiteit "A-1" met 100,00 euro voor 2027
    En de functieregel "F-2" bij activiteit "A-2" met 110,00 euro voor 2027
    En de functieregel "F-3" bij activiteit "A-3" met 120,00 euro voor 2027
    En de functieregel "F-4" bij activiteit "A-3" met 130,00 euro voor 2027
    En de begrotingsregel "R-1" bij activiteit "A-1" met 5,00 euro voor 2027
    Als MOZa het budget van 2027 opvraagt
    Dan staat voor "A-1, A-2" samen 210,00 euro aan functieregels
    En staat voor "A-3" samen 250,00 euro aan functieregels

  Scenario: Eén activiteit met één functieregel gaat samen met alle andere
    Gegeven de functieregel "F-1" bij activiteit "A-1" met 100,00 euro voor 2027
    En de functieregel "F-2" bij activiteit "A-2" met 110,00 euro voor 2027
    En de functieregel "F-3" bij activiteit "A-2" met 120,00 euro voor 2027
    En de functieregel "F-4" bij activiteit "A-3" met 130,00 euro voor 2027
    En de functieregel "F-5" bij activiteit "A-3" met 140,00 euro voor 2027
    Als MOZa het budget van 2027 opvraagt
    Dan staat voor "A-1, A-2, A-3" samen 600,00 euro aan functieregels

  Scenario: Van één functieregel in het hele jaar is geen totaal te geven
    Gegeven de functieregel "F-1" bij activiteit "A-1" met 100,00 euro voor 2027
    En de begrotingsregel "R-1" bij activiteit "A-1" met 5,00 euro voor 2027
    Als MOZa het budget van 2027 opvraagt
    Dan is het totaal van de functieregels afgeschermd

  Scenario: Een functieregel met een bedrag van nul telt niet als regel
    Gegeven de functieregel "F-1" bij activiteit "A-1" met 100,00 euro voor 2027
    En de functieregel "F-2" bij activiteit "A-1" met 0,00 euro voor 2027
    Als MOZa het budget van 2027 opvraagt
    Dan is het totaal van de functieregels afgeschermd

  Scenario: Een functieregel met een bedrag van nul trekt andere activiteiten niet samen
    Gegeven de functieregel "F-1" bij activiteit "A-1" met 100,00 euro voor 2027
    En de functieregel "F-2" bij activiteit "A-1" met 110,00 euro voor 2027
    En de functieregel "F-3" bij activiteit "A-2" met 0,00 euro voor 2027
    Als MOZa het budget van 2027 opvraagt
    Dan staat voor "A-1" samen 210,00 euro aan functieregels

  Scenario: Een heel kleine functieregel verbergt de grote niet
    Gegeven de functieregel "F-1" bij activiteit "A-1" met 300,00 euro voor 2027
    En de functieregel "F-2" bij activiteit "A-1" met 0,01 euro voor 2027
    En de functieregel "F-3" bij activiteit "A-2" met 200,00 euro voor 2027
    En de functieregel "F-4" bij activiteit "A-2" met 100,00 euro voor 2027
    Als MOZa het budget van 2027 opvraagt
    Dan staat voor "A-1, A-2" samen 600,01 euro aan functieregels

  Scenario: Een functieregel telt als regel vanaf een tiende van de grootste
    Gegeven de functieregel "F-1" bij activiteit "A-1" met 300,00 euro voor 2027
    En de functieregel "F-2" bij activiteit "A-1" met 30,00 euro voor 2027
    En de functieregel "F-3" bij activiteit "A-2" met 200,00 euro voor 2027
    En de functieregel "F-4" bij activiteit "A-2" met 100,00 euro voor 2027
    Als MOZa het budget van 2027 opvraagt
    Dan staat voor "A-1" samen 330,00 euro aan functieregels
    En staat voor "A-2" samen 300,00 euro aan functieregels

  Scenario: Met alleen heel kleine functieregels ernaast is er geen totaal
    Gegeven de functieregel "F-1" bij activiteit "A-1" met 300,00 euro voor 2027
    En de functieregel "F-2" bij activiteit "A-2" met 29,99 euro voor 2027
    En de functieregel "F-3" bij activiteit "A-2" met 29,99 euro voor 2027
    Als MOZa het budget van 2027 opvraagt
    Dan is het totaal van de functieregels afgeschermd

  Scenario: Een activiteit met alleen heel kleine functieregels gaat samen met de andere
    Gegeven de functieregel "F-1" bij activiteit "A-1" met 300,00 euro voor 2027
    En de functieregel "F-2" bij activiteit "A-2" met 200,00 euro voor 2027
    En de functieregel "F-3" bij activiteit "A-3" met 1,00 euro voor 2027
    En de functieregel "F-4" bij activiteit "A-4" met 100,00 euro voor 2027
    En de functieregel "F-5" bij activiteit "A-4" met 100,00 euro voor 2027
    Als MOZa het budget van 2027 opvraagt
    Dan staat voor "A-1, A-2, A-3" samen 501,00 euro aan functieregels
    En staat voor "A-4" samen 200,00 euro aan functieregels

  Scenario: Het totaal van de functieregels volgt het huidige bedrag
    Gegeven de functieregel "F-1" bij activiteit "A-1" met 100,00 euro voor 2027
    En de functieregel "F-2" bij activiteit "A-1" met 110,00 euro voor 2027
    En wijziging "W-1" van regel "F-2" naar 115,00 euro voor 2027, om reden "RE-1"
    Als MOZa het budget van 2027 opvraagt
    Dan staat voor "A-1" samen 215,00 euro aan functieregels

  Abstract Scenario: RegelHet weigert een feit dat niet klopt
    Als MOZa een planning vastlegt met deze fout: <fout>
    Dan weigert RegelHet
    En is hetzelfde feit zonder de fout wel vast te leggen

    Voorbeelden:
      | fout                                                    |
      | een regel zonder bron                                   |
      | een regel met een lege vastlegger                       |
      | een regel met een lege rol                              |
      | een regel met een leeg namens wie                       |
      | een regel met een naam erbij                            |
      | een regel met een leeg kenmerk                          |
      | een regel met een kenmerk dat al geldt                  |
      | een regel met het kenmerk van een ingetrokken regel     |
      | een regel zonder activiteit                             |
      | een regel met een lege activiteit                       |
      | een regel die niet zegt of het een functieregel is      |
      | een regel die naar een andere verwijst                  |
      | een regel zonder jaren                                  |
      | een regel met een lege tabel                            |
      | een regel met twee keer hetzelfde jaar                  |
      | een regel met een half jaartal                          |
      | een regel voor 1999                                     |
      | een regel voor 2101                                     |
      | een regel zonder jaartal                                |
      | een regel zonder bedrag                                 |
      | een regel met een negatief bedrag                       |
      | een regel boven tien miljard euro                       |
      | een regel met een tweede jaar dat niet klopt            |
      | een correctie van een regel zonder bron                 |
      | een correctie van een regel zonder verwijzing           |
      | een correctie van een regel met een lege activiteit     |
      | een correctie van een regel met een negatief bedrag     |
      | een correctie van een ingetrokken regel                 |
      | een correctie van een regel die naar een wijziging verwijst |
      | een wijziging zonder bron                               |
      | een wijziging zonder reden                              |
      | een wijziging met een lege reden                        |
      | een wijziging zonder verwijzing                         |
      | een wijziging die naar een wijziging verwijst           |
      | een wijziging met een negatief bedrag                   |
      | een wijziging van een ingetrokken regel                 |
      | een correctie van een wijziging zonder reden            |
      | een correctie van een wijziging met een lege reden      |
      | een correctie van een wijziging die naar de regel verwijst |
      | een correctie van een ingetrokken wijziging             |
      | een correctie van een wijziging bij een ingetrokken regel |
      | een intrekking zonder bron                              |
      | een intrekking zonder verwijzing                        |
      | een intrekking van een intrekking                       |
      | een intrekking van een claim                            |
      | een intrekking van een intrekking van een claim         |
