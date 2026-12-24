"""Danska, norska och engelska ord till allergispärrarna i allergier.py.

Alla språk gäller alltid tillsammans med de svenska. Då spelar det ingen roll vilket språk ett recept är skrivet på,
eller om familjen byter land när en vecka redan är planerad.
"""

WORDS = {
    "gluten": r"hvede\w*|hvete\w*|\w*hvedemel\w*|durum\w*|spelt\w*|rug(?:\w*mel|brød\w*|kerne\w*|flage\w*)?|rugen|"
              r"byg(?:mel|gryn|flager|korn)|bygg(?:mel|gryn|ris)|perle(?:byg|spelt|couscous)\w*|"
              r"(?:fuldkorns|fullkorns|grahams|sigte|malt|pizza|tipo)?(?:mel|melet)|meljævning\w*|semulje\w*|semolina|"
              r"pasta(?:en|retter|plader)|perlecouscous|rasp(?:en)?|paner(?:et|ede|ing)\w*|crouton\w*|\w+dej(?:en)?|dejen|deig\w*|"
              r"øl|øllet|hvidtøl|maltøl|pilsner|\w*kiks\w*|(?!ris)\w*kage(?:r|n|rne)?|\w*tærte\w*|pizza(?:en|er|dej\w*|deig\w*|bund\w*)?|burgerbolle\w*|"
              r"(?!kød|kjøtt|fiske|kylling|energi|dadel|flødeskum)\w*boller(?:ne)?|bollerne|rundstykke\w*|lefse\w*|lompe\w*|"
              r"sojasovs\w*|sojasauce\w*|soyasaus\w*|soja ?sauce|soy sauce|mysli\w*|nudelsuppe|fiskefrikadelle\w*|fiskepinde\w*|"
              r"wheat\w*|(?<!rice )(?<!corn )(?<!potato )(?<!almond )(?<!buckwheat )(?<!coconut )flour\w*|bread\w*|\w+bread|rye|"
              r"barley|oats?|oatmeal|(?<!rice )(?<!glass )noodles?|pastry|dough|crackers?|biscuits?|cakes?|buns?|cookies?|beer|"
              r"macaroni|dumplings?",
    "kraftdjur": r"rej(?:e|en|er|erne)|\w*rejer|rejesalat|\w*krebs(?:e\w*)?|jomfruhummer\w*|skaldyr\w*|skalldyr\w*|languster|"
                 r"reke\w*|\w+reker|\w*kreps(?:en|ehaler)?|shrimps?|prawns?|crayfish|lobsters?|crabs?|shellfish",
    "agg": r"æg(?!plante)\w*|\w+æg(?:get|gene)?|egg(?!plant)\w*|\w+egg(?:et|ene)|mayo\w*|pandekage\w*|vaffel\w*|vafler\w*|"
           r"marengs\w*|meringue\w*|pancakes?|waffles?|omelet\w*|frikadelle\w*|fiskefrikadelle\w*|"
           r"(?:frisk|fersk|fresh)\w*\s*\w*(?:pasta|spaghetti|tagliatelle|lasagne\w*|linguine|fettuccine|pappardelle)",
    "fisk": r"\w*laks(?:en|e\w*)?|sild\w*|\w+sild|makrel\w*|tun(?:en|salat|mousse)?|ansjos\w*|ørred\w*|ørret\w*|rødspætte\w*|"
            r"rødspette\w*|skrubbe\w*|søtunge\w*|kuller\w*|hyse\w*|sei|seifilet\w*|mørksej\w*|helleflynder\w*|kveite\w*|"
            r"havtaske\w*|breiflabb\w*|\w*rogn|steinbit\w*|gedde\w*|aborre\w*|sandart\w*|havkat\w*|havbars\w*|dorade\w*|ål|"
            r"fish\w*|\w+fish|salmon|cod|tuna|haddock|herrings?|mackerel|anchov\w*|trout|plaice|pollock|hake|halibut|"
            r"sea ?bass|bream|eel|roe|fiskesauce|fiskesovs",
    "jordnotter": r"jordnød\w*|peanut\w*|peanøtt\w*",
    "soja": r"soy|soya\w*|soybeans?",
    "mjolk": r"(?!kokos|havre|soja|mandel|ris|ært|cashew)\w*mælk\w*|(?!kokos|havre|soya|mandel|ris)\w*melk\w*|"
             r"(?!havre|soja|kokos|plante)\w*fløde\w*|(?!havre|soya|kokos)\w*fløte\w*|rømme\w*|smør(?!e\b|es\b|er\b|rebr)\w*|"
             r"(?!jordnødde|peanut|peanøtt|kakao|mandel|nødde|nøtte|kokos)\w+smør(?:ret|et)?|\w*(?:friskost|frugtost)\w*|"
             r"(?:(?!k)\w)*oste(?:n|ne)|ostene|ostesauce|ostesovs|ymer\w*|ylette|a38|kesam|kvark|valle(?:pulver|protein)\w*|"
             r"smelteost|havarti\w*|danbo\w*|\w*mornay\w*|vaniljeis|flødeis|softice|iskrem|lurpak|kærgården|"
             r"(?<!coconut )(?<!almond )(?<!oat )(?<!soy )(?<!soya )(?<!rice )milk\w*|buttermilk|"
             r"(?<!peanut )(?<!almond )(?<!nut )(?<!cocoa )butter(?!nut|fl)\w*|(?<!coconut )creams?|\w*cheese\w*|curds?|whey|"
             r"custard|dairy",
    "notter": r"(?!muskat|jord|kokos)\w*nødder\w*|(?!muskat|jord|kokos)\w*nøtter\w*|valnød\w*|valnøtt\w*|paranød\w*|paranøtt\w*|"
              r"mandler\w*|pistacie\w*|pistasj\w*|pinje\w*|marcipan\w*|(?!coco|dough|butter|chest)\w*nuts?|almonds?|"
              r"pecans?|pistachio\w*|marzipan",
    "selleri": r"\w*bouillon\w*|suppeterning\w*|celery|celeriac|stock|broth",
    "senap": r"\w*sennep\w*|mustard|mayo\w*",
    "sesam": r"tahin\w*|humus|houmous",
    "sulfit": r"rosin\w*|\w*eddike\w*|\w*eddik|\w*vinen|tørret|tørrede|tørkede?|dried|raisins?|wine|vinegar",
    "lupin": r"lupine\w*",
    "blotdjur": r"\w*musling\w*|østers\w*|blæksprutte\w*|blekksprut\w*|snegle\w*|skaldyr\w*|skalldyr\w*|\w*skjell|akkar|"
                r"mussels?|oysters?|squid|octopus|clams?|scallops?|snails?|shellfish",
}
GRAINS = r"hvede\w*|hvete\w*|spelt\w*|rug(?:\w*mel|kerne\w*)?|bygg?(?:mel|gryn)|perle(?:byg|spelt)\w*|mel|melet|semulje\w*|" \
         r"wheat\w*|flour|rye|barley"
UNSURE = r"\w*pølse\w*|medister\w*|\w*boller?|\w*bøf(?:fer)?|frikadelle\w*|krebinet\w*|\w*sauce\w*|\w*sovs\w*|\w*saus\w*|" \
         r"\w*bouillon\w*|\w*krydderi(?:er|blanding)?|\w*brød\w*|\w*dej|\w*chokolade\w*|\w*kiks|vegetar\w*|" \
         r"plante(?:baser|fars|drik|bøf|smør)\w*|margarine|\w*skinke\w*|\w*postej|leverpostej|\w*suppe|" \
         r"\w*gratin|\w*færdig\w*|karry(?:pasta|sauce)|remoulade|spegepølse|laktosefri\w*|\w*paté|hamburgerryg|kålpølse\w*|" \
         r"\w*filet i \w+|røget\w*"
KNOWN = """
løg rødløg hvidløg forårsløg skalotteløg porre porrer purløg ramsløg kartoffel kartofler bagekartofler gulerod gulerødder
pastinak rødbede rødbeder radise radiser majs majskolber ært ærter ærte sukkerærter bønne bønner kidneybønner linse linser
belugalinser kikært kikærter kikærte tomat tomater cherrytomater blommetomater agurk peberfrugt peberfrugter spidspeber chili
squash aubergine græskar hokkaido butternut broccoli blomkål hvidkål rødkål spidskål rosenkål grønkål savojkål kål kinakål
spinat babyspinat rucola salat icebergsalat romainesalat hjertesalat asparges fennikel champignon champignoner svampe
kantareller portobello avocado oliven kapers æble æbler pære pærer banan bananer appelsin appelsiner citron citroner lime
mango ananas vindruer melon kiwi fersken nektarin blomme blommer jordbær hindbær blåbær tyttebær tranebær granatæble dadler
ingefær citrongræs koriander persille bredbladet basilikum dild mynte timian rosmarin oregano salvie laurbærblad laurbærblade
estragon salt peber sort sortpeber kanel kardemomme spidskommen gurkemeje paprika chilipulver chiliflager muskatnød nelliker
kommen hvidløgspulver løgpulver sukker flormelis rørsukker honning sirup olie rapsolie olivenolie solsikkeolie kokosolie vand
ris jasminris basmatiris risottoris arborioris quinoa boghvede hirse polenta majsmel rismel kartoffelmel majsstivelse maizena
bagepulver natron gær vaniljesukker kokosmælk kokosfløde kokosflager tomatpuré tomatpure tomatkoncentrat passata kylling
kyllingebryst kyllingebrystfilet kyllingelår kyllingeoverlår kyllingeinderfilet kyllingelårfilet kyllingefilet
kyllingeunderlår kalkun kalkunbryst kalkunfilet oksekød oksefars svinekød grisekød kalvekød flæsk hakkekød kyllingekød
kalkunkød lammekød svinemørbrad grisemørbrad mørbrad svinekoteletter grisekoteletter koteletter kotelet nakkekotelet
nakkekoteletter flæskesteg svinekam nakkefilet lam lammekølle lammekoteletter oksemørbrad entrecote ribeye culotte
tykstegsfilet oksetværreb spareribs solsikkekerner græskarkerner hørfrø chiafrø birkes glasnudler risnudler risnoodles
"""
# Allergener som inte innehåller några andra. Varje ord måste täckas av WORDS här eller i allergier.py.
RAW = """
mel hvedemel speltmel rugmel fuldkornsmel grahamsmel durummel havregryn rasp perlebyg perlespelt fuldkornspasta makaroni
lasagneplader havremælk havrefløde sojamælk sojafløde mandelmælk mandeldrik reje rejer tigerrejer krebs krebsehaler
jomfruhummer muslinger blåmuslinger kammuslinger østers blæksprutte æg æggeblomme æggeblommer æggehvide æggehvider laks
laksefilet laksefileter lakseside torsk torskefilet torskefileter sej sejfilet kuller kullerfilet rødspætte rødspættefilet
rødspættefileter ørred ørredfilet makrel makrelfilet sild sildefilet sildefileter tun tunfisk fiskefilet fiskefileter
ansjoser jordnød jordnødder sojabønner mælk letmælk minimælk skummetmælk sødmælk kærnemælk fløde piskefløde madlavningsfløde
smør skyr ymer kvark hytteost flødeost friskost skæreost havarti danbo rygeost gedeost salatost nødder hasselnød hasselnødder
valnød valnødder cashewnød cashewnødder mandler pinjekerner pistacienødder pekannødder paranødder knoldselleri bladselleri
sennepsfrø sesamolie hvidvin rødvin rosiner eddike hvidvinseddike rødvinseddike æbleeddike æblecidereddike riseddike
lagereddike balsamicoeddike
"""
NEUTRAL = """
og i på uden til en et eller frisk friske frossen frosne frossent rød røde rødt gul gule grøn grønne hvid hvide hvidt sorte
brun brune moden modne lille små stor store fast faste hel hele skiver tern strimler strimlet strimlede hakket hakkede
finthakket finthakkede revet revne knust knuste malet stødt tørret tørrede kogt kogte forkogte skrællet skrællede benfri
udbenet udbenede økologisk økologiske øko dansk danske filet fileter dåse pakke fed kviste stilk stilke blade skal saft søde
sød babykartofler koldpresset jomfru mager letsaltet usaltet med ben skind flåede flået
"""
