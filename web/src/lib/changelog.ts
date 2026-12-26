// What changed in the search and the reader, newest first, for the /changelog page.
// Written for readers of the app, from docs/worklogs (the technical detail lives there).

export type Change = { hu: string; en: string };
export type Release = {
  date: string; // YYYY-MM-DD
  title: Change;
  /** e.g. "local version, not online yet" */
  note?: Change;
  items: Change[];
  /** still wrong or missing, written down on purpose */
  gaps?: Change[];
};

export const CHANGELOG: Release[] = [
  {
    date: '2026-11-20',
    title: { hu: 'Heródesek: rokonok és törzs javítva', en: 'The Herods: relatives and people fixed' },
    note: { hu: 'Helyi változat, még nincs élesítve.', en: 'Local version, not online yet.' },
    items: [
      {
        hu: 'Azonos nevű rokonok megkülönböztetve: Nagy Heródes gyermekei közt „Fülöp (Mt 14,3), Fülöp (Lk 3,1)” áll, az első vers szerint, ahol szerepelnek.',
        en: 'Relatives with the same name are told apart: Herod the Great’s children read "Fülöp (Mt 14,3), Fülöp (Lk 3,1)", by the first verse that mentions each.'
      },
      {
        hu: 'Rossz „Törzs, nép” adat törölve: a forrás (STEPBible) a Heródeseknél azt a földet adta meg, ahol uralkodtak („Kánaán”, „Ammón”, „Itália”), nem a népüket. Nagy Heródesnél most „Edóm (nem bibliai)” áll: idumeai volt, ezt Josephus írja (Ant. 14.1.3), a Biblia nem.',
        en: 'Wrong "Tribe, people" entries removed: for the Herods the source (STEPBible) gave the land they ruled ("Canaan", "Ammon", "Italy"), not their people. Herod the Great now shows "Edom (not in the Bible)": he was an Idumean, which Josephus says (Ant. 14.1.3), not the Bible.'
      },
      {
        hu: 'iPhone-alkalmazás: a hosszú rokonlista a címke alatt, balról kezdődik (nem jobbra zárt tömbben); a lenyitható szótári szövegek (ISBE, Easton, Hitchcock…) a teljes szélességet kihasználják, és nagyobb betűvel jelennek meg.',
        en: 'iPhone app: a long list of relatives starts on the left under its label (not as a right-aligned block); the dictionary texts that fold open (ISBE, Easton, Hitchcock…) use the full width, in a larger size.'
      },
      {
        hu: 'Az azonos nevű személyek listája („Jakab – 4 személy ezen a néven”) saját, halványkék dobozt kapott, mint a tudásgráf válasza, így elválik a találatoktól (web és iPhone).',
        en: 'The list of people with the same name ("James – 4 people with this name") now sits in its own pale blue box, like the knowledge-graph answer, so it stands apart from the results (web and iPhone).'
      },
      {
        hu: 'iPhone-alkalmazás: ha megnyílik egy panel (kapcsolódó prédikációk, egy szó vagy egy személy), a billentyűzet eltűnik, és nem takarja el.',
        en: 'iPhone app: when a panel opens (related sermons, a word or a person), the keyboard goes away instead of covering it.'
      },
      {
        hu: 'A prédikációk címe mellett kis nyíl jelzi, hogy a link külső oldalra visz (a weben új lapon, az iPhone-on a böngészőben nyílik).',
        en: 'A small arrow next to each sermon title shows that the link leaves the app (a new tab on the web, the browser on iPhone).'
      },
      {
        hu: 'iPhone-alkalmazás: ha a „Kapcsolódó:” igehelyek két sorba törnek, a második sor nem csúszik rá a „+ több vers” gombra.',
        en: 'iPhone app: when the "Related:" references wrap onto a second line, that line no longer overlaps the "+ more verses" button.'
      }
    ]
  },
  {
    date: '2026-11-19',
    title: { hu: 'Többsoros keresőmező', en: 'Search field on several lines' },
    note: { hu: 'Helyi változat, még nincs élesítve.', en: 'Local version, not online yet.' },
    items: [
      {
        hu: 'A hosszú kérdés több sorba tördelődik a keresőmezőben, nem csúszik ki a képből. Az Enter továbbra is keres, a beillesztett sortörésből szóköz lesz.',
        en: 'A long question wraps onto several lines in the search field instead of scrolling out of sight. Enter still searches; a pasted line break becomes a space.'
      }
    ]
  },
  {
    date: '2026-11-18',
    title: { hu: 'Családfa, családi kérdések, összetett nevek', en: 'Family tree, family questions, compound names' },
    note: { hu: 'Helyi változat, még nincs élesítve.', en: 'Local version, not online yet.' },
    items: [
      {
        hu: 'Családfa: a „Jézus ősei”, „Jézus családfája” kérdésekre fa formában jön a válasz. Az apai ág egyetlen egyenes oszlop, az anya ugyanabban a sorban áll („Jójákin · anyja: Nehustá”). Az anya saját ősei lenyithatók („▸ ősei”). Ahol két ág találkozik (Máté és Lukács Dávidnál), ott „lásd a fő ágon” mutat vissza. A fa Ádámig ér (Jézustól 74 nemzedék).',
        en: 'Family tree: "Jézus ősei" or "Jézus családfája" now answers with a tree. The father’s line is one straight column, with the mother on the same row ("Jójákin · anyja: Nehustá"). A mother’s own ancestors fold open ("▸ ősei"). Where two lines meet (Matthew and Luke at David) the tree points back: "lásd a fő ágon". It reaches Adam (74 generations from Jesus).'
      },
      {
        hu: 'Amit a Biblia nem mond ki, az is látszik: a név nélküli nemzedékek egy sorban, okkal együtt („9 névtelen nemzedék – létezésére a Lk 3-ban szereplő nemzedékek számából lehet következtetni”). A bizonytalan szülők kérdőjellel szerepelnek („Naamá? (bizonytalan)”: hagyomány, nem bibliai adat).',
        en: 'What the Bible does not say is shown too: unnamed generations as one row with the reason ("9 névtelen nemzedék", inferred from the count in Luke 3). Uncertain parents carry a question mark ("Naamá? (bizonytalan)": a tradition, not the Bible).'
      },
      {
        hu: 'Családi kérdések sokféle megfogalmazásban: minden ragozott alak („Jézus testvéreiről”, „Dávid fiaival”), elgépelés („Jézus testvérrei”, „Jezsus”), ékezet nélkül („Jezus testverei”) és más szavakkal („Kivel házasodott össze Boáz?”, „Who fathered Isaac?”). Mérés 70 kérdésen: a magyar kérdésekből 35 helyett 52 jó (ékezettel és ékezet nélkül is), az angolból 7 helyett 12.',
        en: 'Family questions in many wordings: any case ending ("Jézus testvéreiről", "Dávid fiaival"), typos ("Jézus testvérrei", "Jezsus"), without accents ("Jezus testverei") and in other words ("Kivel házasodott össze Boáz?", "Who fathered Isaac?"). Measured on 70 questions: 52 instead of 35 Hungarian questions right (with or without accents), 12 instead of 7 English.'
      },
      {
        hu: 'Ékezet nélküli keresés: a kereső visszateszi az ékezeteket, mielőtt a kérdést értelmezi. Az ékezet nélküli kérdés találatai most 96%-ban egyeznek az ékezetes kérdésével (eddig 29%).',
        en: 'Searching without accents: the search puts the accents back before it reads the question. Results of an accent-less query now match the accented one 96% (was 29%).'
      },
      {
        hu: 'Magyar nevek: 221 személy, hely és csoport kapott magyar nevet, amely eddig angolul szerepelt (pl. „Tribe of Judah” → „Júda törzse”, „Jerusalem wives” → „jeruzsálemi asszonyok”). A csoportoknál eltűnt a „0 versben” sor.',
        en: 'Hungarian names: 221 people, places and groups that showed in English now have a Hungarian name ("Tribe of Judah" → "Júda törzse"). Groups no longer show "0 versben".'
      },
      {
        hu: 'Összetett nevek: a Károli (2011) szövegében 51 összetett név kötőjel nélkül állt („PaddanArámban”, „KirjatJeárim”), ezt javítottuk. 22 név helyes alakot kapott („Arám” → „Paddan-Arám”), és a kereső a kötőjeles nevet egy névként kezeli.',
        en: 'Compound names: the Károli (2011) text had 51 compound names without their hyphen ("PaddanArámban", "KirjatJeárim"); fixed. 22 names got their right form ("Arám" → "Paddan-Arám"), and the search reads a hyphenated name as one name.'
      },
      {
        hu: 'Kattintható nevek a bibliaszövegben: 9 455 név (hat magyar fordításban) eddig sima szöveg volt, mert a gépi szóillesztés bizonytalan volt. Ha a szó a vers szereplőjének nevével kezdődik, most link.',
        en: 'Clickable names in the Bible text: 9,455 names (six Hungarian translations) were plain text because the machine word match was unsure. Where the word begins with the name of the verse’s person or place, it is now a link.'
      },
      {
        hu: 'Név nélküli személyek: akit a Biblia nem nevez meg, most leíró nevet kap, nem a másik személy nevét („father of Elizabeth”: „Erzsébet” helyett „Erzsébet apja”; „Péter felesége”, „Lót idősebb lánya”; 36 személy). A forrás kérdőjeles rokonsági adatai (51 kapcsolat, pl. Éli felesége mint Erzsébet testvére) bizonytalanként látszanak.',
        en: 'Unnamed people: someone the Bible does not name now gets a descriptive name, not the other person’s ("father of Elizabeth": "Erzsébet apja" instead of "Erzsébet"; "Péter felesége", "Lót idősebb lánya"; 36 people). Family links the source marks with a question mark (51, e.g. Heli’s wife as Elizabeth’s sister) show as uncertain.'
      },
      {
        hu: 'A Heródes-család: a Biblián kívüli (Josephus) rokonsági adatok is bekerültek, „(nem bibliai)” jelöléssel: Heródiás és I. Agrippa apja Arisztobulosz, Nagy Heródes fia; II. Agrippa, Bereniké és Druzilla I. Agrippa gyermekei; Heródiás lánya Fülöp negyedes felesége lett. Heródiás lánya most „Heródiás lánya” (a Biblia nem nevezi meg; a Salomé név Josephustól való), nem „Heródiás”. Ugyanígy javítva: „Húr fia” (Ben-Hur) és három társa, „Nincs irgalom” (Ló-Ruhámá).',
        en: 'The Herod family: family links from outside the Bible (Josephus) are added, marked "(nem bibliai)": Herodias and Agrippa I were children of Aristobulus, son of Herod the Great; Agrippa II, Bernice and Drusilla were children of Agrippa I; Herodias’ daughter married Philip the tetrarch. Herodias’ daughter is now "Heródiás lánya" (the Bible does not name her; "Salome" is from Josephus), not "Heródiás". Also fixed: "Húr fia" (Ben-Hur) and three others, "Nincs irgalom" (Lo-ruhamah).'
      },
      {
        hu: 'Az azonos nevű személyek listája (pl. „Jakab · 4 személy ezen a néven”) magyar leírást mutat, nem angolt.',
        en: 'The list of people with the same name ("Jakab · 4 személy ezen a néven") shows the Hungarian description, not the English one.'
      },
      {
        hu: 'A kereső nem lát nevet hétköznapi szóban („Szeresd felebarátodat”: nem a „Szered” név elgépelése).',
        en: 'The search no longer sees a name in an ordinary word ("Szeresd felebarátodat" is no typo of the name "Szered").'
      }
    ],
    gaps: [
      { hu: 'Fordított kérdések: „Kinek a fia volt Salamon?” Salamon fiait adja, nem az apját.', en: 'Reversed questions: "Kinek a fia volt Salamon?" gives Solomon’s sons, not his father.' },
      { hu: 'Nem felismert kérdések: „Ki nemzette Izsákot?”, „Ki szülte Sámuelt?”, „Kitől származik Jézus?”.', en: 'Not recognised: "Ki nemzette Izsákot?", "Ki szülte Sámuelt?", "Kitől származik Jézus?".' },
      { hu: 'Paddan-Arámhoz nincs esemény kötve (Jákób fiainak születése a forrásban hely nélkül szerepel).', en: 'Paddan-Aram has no events (the births of Jacob’s sons have no place in the source).' },
      { hu: 'Jákób és Izráel népe egy személyként szerepel, ezért Jákób eseményei között a teremtés és a Tízparancsolat is ott van.', en: 'Jacob and the nation Israel are one person in the data, so Jacob’s events include the Creation and the Ten Commandments.' },
      { hu: 'Dávid anyja az adatokban Náhás (2Sám 17,25 egyik olvasata, vitatott).', en: 'David’s mother is given as Nahash (one reading of 2 Sam 17:25, disputed).' }
    ]
  },
  {
    date: '2026-11-17',
    title: { hu: 'Szókeresés, fordítások, igék közti kapcsolatok', en: 'Keyword search, translations, links between the Testaments' },
    items: [
      {
        hu: 'Kulcsszavas keresés a jelentés szerinti mellett: a pontos idézet és a ritka szavak is megtalálhatók (60 szó szerinti idézetből 59 az első öt találat között).',
        en: 'Keyword search next to the search by meaning: exact quotes and rare words are found (59 of 60 verbatim quotes in the top five).'
      },
      { hu: 'A szótári leírások és az események magyar fordítása elkészült és ellenőrizve.', en: 'The dictionary descriptions and event titles are translated into Hungarian and checked.' },
      { hu: 'Az ó- és újszövetségi szavak a Septuagintán keresztül összekapcsolva: a szó lapján látszik a másik szövetség megfelelő szava.', en: 'Old and New Testament words linked through the Septuagint: a word’s page shows the matching word of the other Testament.' },
      { hu: 'A gyenge gépi szóillesztések elrejtve: ami bizonytalan, nem link.', en: 'Weak machine word links hidden: what is unsure is no link.' }
    ]
  },
  {
    date: '2026-11-15',
    title: { hu: 'Tudásgráf: személyek, helyek, események', en: 'Knowledge graph: people, places, events' },
    items: [
      { hu: 'A nevek kattinthatók: személy, hely, csoport és esemény adatlapja (rokonok, események, versek).', en: 'Names are clickable: a page for each person, place, group and event (relatives, events, verses).' },
      { hu: 'Pontos válasz a kérdés fölött: „Dávid fiai”, „Pál és Barnabás”, „Ruth és Dávid kapcsolata”.', en: 'An exact answer above the results: "Dávid fiai", "Pál és Barnabás", "Ruth és Dávid kapcsolata".' },
      { hu: 'Szótári leírások (Easton, Smith, ISBE, Hitchcock), személyenként magyar név.', en: 'Dictionary descriptions (Easton, Smith, ISBE, Hitchcock); a Hungarian name for each person.' },
      { hu: 'A kérdés típusa példák alapján dől el (téma, név, rokonság, esemény, szótanulmány).', en: 'The kind of question is decided from examples (topic, name, family, events, word study).' }
    ]
  },
  {
    date: '2026-11-10',
    title: { hu: 'Eredeti szavak a magyar szövegben', en: 'Original words in the Hungarian text' },
    items: [
      { hu: 'A magyar szöveg szavai az eredeti görög és héber szavakhoz kapcsolva: koppintásra a szó jelentése, előfordulásai és fordításai.', en: 'Words of the Hungarian text linked to the Greek and Hebrew: tap for meaning, occurrences and renderings.' },
      { hu: 'Magyar szótári jelentések; a keresés gyorsítása.', en: 'Hungarian dictionary meanings; faster search.' }
    ]
  }
];
