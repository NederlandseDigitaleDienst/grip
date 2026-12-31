<script setup lang="ts">
defineProps<{ open: boolean }>();
const emit = defineEmits<{ close: [] }>();
</script>

<template>
  <Teleport to="body">
    <nldd-sheet placement="right" width="480px" accessible-label="Hulp" :open="open || undefined" @close="emit('close')">
      <nldd-page sticky-header>
        <nldd-top-title-bar slot="header" text="Hulp" dismiss-text="Sluit" collapse-anchor="hulp-titel"></nldd-top-title-bar>
        <nldd-simple-section>
          <nldd-title id="hulp-titel" slot="header" :heading-level="1" size="display-3" text="Hulp"></nldd-title>
          <nldd-rich-text>
            <p>
              Grip laat zien wat er van het budget van een jaar over is. Na het inloggen kies je bovenaan een onderdeel,
              en bij Overzicht, Planning, Prognose en Geschiedenis ook een jaar. Legt iemand iets vast, dan werkt het
              scherm zichzelf bij.
            </p>
          </nldd-rich-text>
        </nldd-simple-section>

        <nldd-simple-section>
          <nldd-title slot="header" size="display-5"><h2>De bedragen</h2></nldd-title>
          <nldd-rich-text>
            <ul>
              <li><strong>Budget</strong>: alle toekenningen van het jaar samen.</li>
              <li>
                <strong>Geclaimd</strong>: het bedrag staat vast, door een toezegging, een aanvaarde offerte of een
                opdrachtbrief.
              </li>
              <li>
                <strong>Voorzien</strong>: we weten dat het komt, maar er ligt nog niets vast. Er is een schatting of een
                uitgebrachte offerte.
              </li>
              <li><strong>Beschikbaar</strong>: het budget min wat geclaimd is en min wat voorzien is.</li>
              <li><strong>Tekort</strong>: er is meer geclaimd en voorzien dan het budget. Bij een tekort hoort een reden.</li>
            </ul>
          </nldd-rich-text>
        </nldd-simple-section>

        <nldd-simple-section>
          <nldd-title slot="header" size="display-5"><h2>Opdrachten en uitgaven</h2></nldd-title>
          <nldd-rich-text>
            <p>
              Een <strong>opdracht</strong> aan een organisatie en een <strong>uitgave</strong> zijn delen van het
              budget die ergens voor zijn. Een uitgave kan uit een opdracht worden betaald.
            </p>
            <p>
              Bij elk staat waar het op gebaseerd is. Van licht naar zwaar: een schatting, een uitgebrachte offerte, een
              goedkeuring, een toezegging, een aanvaarde offerte en een opdrachtbrief. Het bedrag van het zwaarste telt, en een opdracht
              of uitgave telt maar een keer.
            </p>
            <ul>
              <li><strong>Opdracht volgt nog</strong>: er is een toezegging, maar de opdracht is er nog niet.</li>
              <li><strong>Vastgelegd na het jaar</strong>: de afspraak kwam pas na het jaar van het budget op schrift.</li>
              <li>
                <strong>Betaald uit</strong>: de uitgave wordt uit een opdracht betaald en telt daarom niet nog een keer.
              </li>
              <li>
                <strong>Meer uitgegeven dan de opdracht</strong>: de uitgaven uit een opdracht zijn samen hoger dan de
                opdracht.
              </li>
              <li>
                <strong>Zonder eigen bedrag</strong>: opdrachten en uitgaven waar geen bedrag bij staat. Zo'n opdracht
                of uitgave telt niet apart mee, of je mag het bedrag niet zien. In dat laatste geval telt het bedrag wel
                mee in de totalen.
              </li>
            </ul>
          </nldd-rich-text>
        </nldd-simple-section>

        <nldd-simple-section>
          <nldd-title slot="header" size="display-5"><h2>Overzicht</h2></nldd-title>
          <nldd-rich-text>
            <p>
              Hier zie je de bedragen van het jaar. Kies Budget, Geclaimd of Voorzien om te zien waar dat bedrag uit
              bestaat. Onderaan staan de toekenningen.
            </p>
            <ul>
              <li>
                <strong>Structureel</strong>: een toekenning zonder einddatum. Zij telt in de jaren waarvoor zij een bedrag
                noemt.
              </li>
              <li>
                <strong>Eenmalig</strong>: het geld loopt tot een einddatum. Wat over is, vervalt na het jaar van die
                datum.
              </li>
              <li><strong>Indicatief</strong>: een verwachting. Dit bedrag telt niet mee in het budget.</li>
            </ul>
          </nldd-rich-text>
        </nldd-simple-section>

        <nldd-simple-section>
          <nldd-title slot="header" size="display-5"><h2>Aanvragen</h2></nldd-title>
          <nldd-rich-text>
            <p>
              Hier vraag je een uitgave aan en wordt erover besloten. Bovenaan staat wat op jou wacht. Ook in het
              overzicht zie je dat er iets op je wacht.
            </p>
            <ul>
              <li>
                <strong>Uitgave aanvragen</strong>: je zegt waar het voor is. Dat maakt een concept, dat het hele team
                kan openen. Stuur een collega het adres van de pagina om samen de toelichting te schrijven. Beheerders en
                teamleden kunnen dit.
              </li>
              <li>
                <strong>Indienen</strong>: je vult het bedrag, het begrotingsjaar en de begrotingsregel in, en als je het
                weet bij wie. Is het voor één collega, zoals een reis, kies die dan. Daarna kun je de tekst niet meer
                aanpassen. De aanvraag telt vanaf dan mee als voorzien. Staat er dat het indienen niet is afgerond, dan ligt de
                toelichting al vast en dien je opnieuw in.
              </li>
              <li>
                <strong>Toewijzen</strong>: de beheerder kiest wie beslist. Kiezen kan alleen uit mensen met een mandaat
                voor het bedrag. Voor de collega voor wie het is, kan dat niet.
              </li>
              <li>
                <strong>Goedkeuren of afwijzen</strong>: dat doet wie is toegewezen. Een goedgekeurd bedrag is geclaimd.
                Bij een tekort en bij een afwijzing hoort een reden. Is het bedrag intussen veranderd, dan kijk je eerst
                opnieuw. Een afwijzing kun je niet terugdraaien, vraag dan opnieuw aan. Zolang de aanvraag wacht, leg je er geen
                toezegging, aanvaarde offerte of opdrachtbrief bij vast.
              </li>
              <li><strong>Intrekken</strong>: wie de aanvraag deed, kan dat tot er besloten is.</li>
            </ul>
          </nldd-rich-text>
        </nldd-simple-section>

        <nldd-simple-section>
          <nldd-title slot="header" size="display-5"><h2>Planning</h2></nldd-title>
          <nldd-rich-text>
            <p>De planning verdeelt het budget over begrotingsregels.</p>
            <ul>
              <li><strong>Ingediend</strong>: het bedrag zoals het is voorgesteld.</li>
              <li><strong>Nu gepland</strong>: het bedrag na de wijzigingen.</li>
              <li><strong>Verschil</strong>: nu gepland min ingediend.</li>
              <li><strong>Budget min nu gepland</strong>: wat van het budget niet is ingepland.</li>
              <li><strong>Zonder begrotingsregel</strong>: opdrachten en uitgaven die niet bij een regel horen.</li>
              <li>
                <strong>Functie</strong>: een regel voor de kosten van een functie. Mag je die regels niet los zien, dan
                zie je ze opgeteld, of helemaal niet.
              </li>
            </ul>
            <p>
              Alleen de beheerder voegt een regel toe, met de knop Regel toevoegen. Begrotingsregels zijn de tweede stap,
              na de toekenning. Je vult in:
            </p>
            <ul>
              <li><strong>Naam</strong>: het werk of de functie. Zet er geen naam van een persoon in.</li>
              <li>
                <strong>Activiteit</strong>: waar de regel onder valt. Een activiteit die er al is, herken je aan de
                namen van haar regels.
              </li>
              <li>
                <strong>Functie</strong>: of de regel een functie is die iemand vervult. Niet iedereen mag zien wat een
                functie kost. Of een regel een functie is, kun je in Grip nog niet wijzigen.
              </li>
              <li><strong>Bedrag in een jaar</strong>: per jaar een bedrag.</li>
              <li><strong>Bron</strong>: waar de regel uit blijkt, zoals een voorstel of een besluit.</li>
            </ul>
            <p>
              Is er in een jaar al iets aan de planning gewijzigd, dan begint een nieuwe regel op nul. Leg het bedrag
              daarna vast als wijziging.
            </p>
            <p>
              Alleen de beheerder wijzigt de planning, met de knop Regel wijzigen. Je vult per jaar het nieuwe bedrag in,
              met de reden en de bron. Het ingediende bedrag blijft staan.
            </p>
          </nldd-rich-text>
        </nldd-simple-section>

        <nldd-simple-section>
          <nldd-title slot="header" size="display-5"><h2>Prognose</h2></nldd-title>
          <nldd-rich-text>
            <p>
              Wat er naar verwachting in het jaar wordt betaald. Dit volgt uit de betaalperioden van de opdrachten en
              uitgaven. Een periode telt in het jaar waarin zij eindigt. Een opdracht of uitgave zonder betaalperiode
              staat apart.
            </p>
            <p>
              <strong>Blijft dan over van het budget</strong> is iets anders dan beschikbaar. Het is het budget min wat
              in dit jaar wordt betaald van de opdrachten en uitgaven op het budget van dit jaar. Daar zit dus ook geld
              in dat al geclaimd is, maar later of zonder periode wordt betaald.
            </p>
          </nldd-rich-text>
        </nldd-simple-section>

        <nldd-simple-section>
          <nldd-title slot="header" size="display-5"><h2>Geschiedenis</h2></nldd-title>
          <nldd-rich-text>
            <p>
              Wat er over de opdrachten, de uitgaven en de begrotingsregels van een jaar is vastgelegd, het nieuwste
              bovenaan. Toekenningen staan er niet in. Wie alleen totalen ziet, ziet de geschiedenis niet. Wie geen
              functieregels ziet, ziet ook niet wat daarover is vastgelegd.
            </p>
            <p>
              Bij een wijziging in de planning en bij een tekort staat de reden. Is een reden ooit voor een functie
              gebruikt, dan ziet wie geen functieregels ziet die reden nergens. Een andere reden van een tekort staat ook
              bij Overzicht, waar wie alleen totalen ziet die ook leest.
            </p>
            <p>
              Grip controleert niet wat er in een reden staat. Zet er dus geen naam en geen bedrag in, en noem geen functie
              als de reden niet over een functieregel gaat.
            </p>
            <p>
              De namen van wie iets vastlegde of aanvroeg ziet alleen de beheerder.
            </p>
          </nldd-rich-text>
        </nldd-simple-section>

        <nldd-simple-section>
          <nldd-title slot="header" size="display-5"><h2>Personen en rollen</h2></nldd-title>
          <nldd-rich-text>
            <p>Iemand kan meer dan een rol hebben. Wat je mag, is alles van je rollen samen.</p>
            <ul>
              <li>
                <strong>Beheerder</strong>: ziet alles, legt opdrachten en uitgaven vast en geeft en beëindigt rollen
                onder Personen.
              </li>
              <li><strong>Teamlid</strong>: iemand van het team, die het budget leest en uitgaven aanvraagt.</li>
              <li><strong>Meelezer</strong>: iemand van buiten het team, die het budget leest.</li>
            </ul>
            <p>Bij een rol van een teamlid of meelezer hoort wat diegene van het budget ziet.</p>
            <ul>
              <li><strong>Alles</strong>: alle bedragen.</li>
              <li>
                <strong>Alles behalve functieregels</strong>: geen losse functieregels en geen bedragen van opdrachten
                en uitgaven die over een functie gaan. De totalen zie je wel, dus soms is daaruit af te leiden wat een
                functie kost.
              </li>
              <li>
                <strong>Alleen totalen</strong>: geen losse functieregels. Staat er een opdracht of uitgave op een
                functieregel, dan ontbreken ook geclaimd, voorzien, beschikbaar en de bedragen van alle opdrachten en
                uitgaven. Functieregels zie je hooguit opgeteld. Bestaat zo'n totaal uit twee regels, dan kan wie een
                van die functies heeft uitrekenen wat de andere kost.
              </li>
            </ul>
            <p>Wat je niet mag zien, staat niet op het scherm.</p>
            <p>
              Een waarschuwing over een rol onder Personen betekent dat een wijziging niet helemaal is gelukt. De knop bij
              de waarschuwing helpt je verder.
            </p>
          </nldd-rich-text>
        </nldd-simple-section>

        <nldd-simple-section>
          <nldd-title slot="header" size="display-5"><h2>Mandaten</h2></nldd-title>
          <nldd-rich-text>
            <p>
              Een mandaat zegt wie over een uitgave mag beslissen en tot welk bedrag. Het hoort bij een functie, niet
              bij een persoon. Wie de functie vervult, mag beslissen. Alleen de beheerder ziet en wijzigt de mandaten.
            </p>
            <ul>
              <li>
                <strong>Mandaat toevoegen</strong>: kies een functie of typ een nieuwe, namens welke organisatie, tot
                welk bedrag of zonder maximum, en vanaf welke dag.
              </li>
              <li>
                <strong>Mag over de eigen aanvraag beslissen</strong>: zonder dit vinkje beslist iemand niet over een
                eigen aanvraag.
              </li>
              <li><strong>Persoon toevoegen</strong>: wie de functie vervult, en vanaf welke dag.</li>
              <li>
                <strong>Beëindigen</strong>: tot en met welke dag het mandaat of de persoon telt. Voor een ander maximum
                voeg je een nieuw mandaat toe en beëindig je het oude.
              </li>
              <li>
                <strong>Laatste dag intrekken</strong>: als de laatste dag niet klopt. Alleen die dag vervalt. Daarna kun
                je opnieuw beëindigen.
              </li>
              <li>
                <strong>Ingevoerd per vergissing</strong>: voor iets dat nooit had mogen worden vastgelegd. Het hele
                mandaat, of de persoon in de functie, telt dan niet meer mee.
              </li>
              <li><strong>Geldt nu niet</strong>: wat al is beëindigd of nog niet is ingegaan.</li>
            </ul>
            <p>Bij alles hoort een bron met de datum, zoals Mandaatbesluit, bijlage 1, van 23 februari 2026.</p>
            <p>
              Is vastleggen niet gelukt, dan staat dat bovenaan. Ga eerst verder met wat je had ingevuld. Tot die tijd
              kun je niet aan een andere wijziging beginnen.
            </p>
          </nldd-rich-text>
        </nldd-simple-section>

        <nldd-simple-section>
          <nldd-title slot="header" size="display-5"><h2>Een toekenning vastleggen</h2></nldd-title>
          <nldd-rich-text>
            <p>
              Alleen de beheerder legt een toekenning vast, met de knop Toekenning vastleggen in het overzicht. In een
              jaar waarin nog niets staat, is de toekenning de eerste stap.
            </p>
            <ul>
              <li>
                <strong>Hoe vaak</strong>: structureel, of eenmalig met een einddatum. Een toekenning telt alleen in de
                jaren waarvoor je een bedrag invult.
              </li>
              <li>
                <strong>Bedrag in een jaar</strong>: vul per jaar een bedrag in. Vink aan als het bedrag indicatief is. Zo'n
                bedrag telt nog niet mee. Met de knop eronder komt het volgende jaar erbij.
              </li>
              <li><strong>Toezegging of toekenningsbrief</strong>: welke van de twee er is.</li>
              <li><strong>Bron</strong>: waar de toekenning uit blijkt, zoals een brief of een mail.</li>
            </ul>
            <p>Een toekenning kun je in Grip nog niet herstellen. Kijk alles na voordat je haar vastlegt.</p>
          </nldd-rich-text>
        </nldd-simple-section>

        <nldd-simple-section>
          <nldd-title slot="header" size="display-5"><h2>Een opdracht of uitgave vastleggen</h2></nldd-title>
          <nldd-rich-text>
            <p>
              Alleen de beheerder doet dit, met de knop Opdracht of uitgave vastleggen in het overzicht. Onder Wat de opdracht of uitgave met het budget
              doet zie je vooraf het gevolg van je schatting.
            </p>
            <ul>
              <li>
                <strong>Waar hoort dit bij?</strong>: een regel uit de planning van het jaar, of Geen begrotingsregel.
                Gaat het om een functie, kies dan de regel van die functie. Aan die regel ziet Grip dat niet iedereen
                het bedrag en de opdrachtnemer mag zien. Een uitgave die uit een opdracht op zo'n regel wordt betaald,
                is ook zonder die regel afgeschermd.
              </li>
              <li><strong>Aanvrager</strong>: wie erom vraagt.</li>
              <li><strong>Opdrachtnemer</strong>: de organisatie die het uitvoert.</li>
              <li><strong>Budgethouder</strong>: wie over dit geld gaat.</li>
              <li><strong>Bron</strong>: waar het uit blijkt, zoals een mail of een brief.</li>
              <li><strong>Betaalperioden</strong>: wanneer je verwacht te betalen.</li>
            </ul>
            <p>
              Ligt er later meer vast, kies dan in het overzicht de opdracht of uitgave. Je legt er dan de toezegging,
              offerte of opdrachtbrief bij vast, met het bedrag. Je kunt alleen kiezen wat
              zwaarder is dan wat er al ligt.
            </p>
          </nldd-rich-text>
        </nldd-simple-section>
      </nldd-page>
    </nldd-sheet>
  </Teleport>
</template>
