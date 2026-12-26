#!/usr/bin/env python3
"""
Build the Round 2 benchmark test sets in questions/:
1. questions/questions.csv (E7: 100 real-user questions: 50 HU [25 narrow, 25 broad] + 50 EN [25 narrow, 25 broad])
2. questions/thematic_parallels.csv (E8: 30 hand-picked original-language thematic parallels with no shared Strong's)
3. questions/word_tests.csv (E9: 20 concordance count checks + 50 HU & 50 EN meaning -> Strong's tests)
"""

import csv
import json
import os

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROC_DIR = os.path.join(BASE_DIR, "data", "processed")
QUEST_DIR = os.path.join(BASE_DIR, "questions")
os.makedirs(QUEST_DIR, exist_ok=True)


def build_e7_questions(bsb: dict, karoli2011: dict) -> list[dict]:
    """
    100 natural user questions (50 Hungarian, 50 English):
    - 25 Hungarian narrow, 25 Hungarian broad
    - 25 English narrow, 25 English broad
    - 3-5 expected OSIS verse IDs per question
    - Phrased naturally the way users ask, without copying verbatim verse wording.
    """
    questions = [
        # ==================== HUNGARIAN NARROW (25) ====================
        ("Q001", "hu", "narrow", "Mit tanít Jézus arról, hogy ne aggódjunk a holnap és a megélhetés miatt?",
         ["Matt.6.25", "Matt.6.34", "Matt.6.31", "Luke.12.22"], "Nave's CARE / hand-curated", "pending_owner_review"),
        ("Q002", "hu", "narrow", "Melyik igehely mondja, hogy Isten annyira szerette a világot, hogy egyszülött Fiát adta érte?",
         ["John.3.16", "John.3.17", "1John.4.9", "Rom.5.8"], "hand-curated (John 3:16)", "pending_owner_review"),
        ("Q003", "hu", "narrow", "Hol található az Úr imádsága, amely úgy tanít imádkozni, hogy mi Atyánk a mennyekben?",
         ["Matt.6.9", "Matt.6.10", "Matt.6.11", "Luke.11.2"], "Nave's PRAYER / hand-curated", "pending_owner_review"),
        ("Q004", "hu", "narrow", "Melyik zsoltár beszél arról, hogy az Úr a pásztorom és nem szenvedek hiányt?",
         ["Ps.23.1", "Ps.23.2", "Ps.23.4", "John.10.11"], "hand-curated (Psalm 23)", "pending_owner_review"),
        ("Q005", "hu", "narrow", "Hányszor kell megbocsátanom a testvéremnek Péter kérdése alapján: csak hétszer?",
         ["Matt.18.21", "Matt.18.22", "Luke.17.4"], "Nave's FORGIVENESS", "pending_owner_review"),
        ("Q006", "hu", "narrow", "Mit mond Pál apostol a szeretet himnuszában arról, hogy a szeretet türelmes és jóságos?",
         ["1Cor.13.4", "1Cor.13.5", "1Cor.13.7", "1Cor.13.13"], "Nave's LOVE / hand-curated", "pending_owner_review"),
        ("Q007", "hu", "narrow", "Hol írja a Biblia, hogy a hit a remélt dolgokban való bizalom és a láthatatlanok bizonyossága?",
         ["Heb.11.1", "Heb.11.6", "2Cor.5.7", "Rom.8.24"], "Nave's FAITH", "pending_owner_review"),
        ("Q008", "hu", "narrow", "Melyik vers szól arról, hogy mindenre van erőm Krisztusban, aki megerősít engem?",
         ["Phil.4.13", "2Cor.12.9", "Eph.6.10", "Isa.40.29"], "hand-curated (Phil 4:13)", "pending_owner_review"),
        ("Q009", "hu", "narrow", "Mit válaszolt Jézus, amikor megkérdezték tőle, melyik a legnagyobb parancsolat a törvényben?",
         ["Matt.22.37", "Matt.22.38", "Matt.22.39", "Mark.12.30", "Deut.6.5"], "Nave's COMMANDMENTS", "pending_owner_review"),
        ("Q010", "hu", "narrow", "Hol olvasható a missziói parancs, hogy tegyetek tanítvánnyá minden népet és kereszteljétek meg őket?",
         ["Matt.28.19", "Matt.28.20", "Mark.16.15", "Acts.1.8"], "Nave's BAPTISM / hand-curated", "pending_owner_review"),
        ("Q011", "hu", "narrow", "Melyik példabeszéd figyelmeztet arra, hogy bízzál az Úrban teljes szívedből és ne a saját eszedre támaszkodj?",
         ["Prov.3.5", "Prov.3.6", "Ps.37.5", "Jer.17.7"], "Nave's TRUST", "pending_owner_review"),
        ("Q012", "hu", "narrow", "Mit sorol fel a Galata levél a Lélek gyümölcseként?",
         ["Gal.5.22", "Gal.5.23", "Eph.5.9"], "hand-curated (Gal 5:22-23)", "pending_owner_review"),
        ("Q013", "hu", "narrow", "Hol van megírva a Tízparancsolatban, hogy tiszteld apádat és anyádat, hogy hosszú életű légy?",
         ["Exod.20.12", "Deut.5.16", "Eph.6.2", "Eph.6.3"], "Nave's PARENTS", "pending_owner_review"),
        ("Q014", "hu", "narrow", "Melyik igehely mondja, hogy a bűn zsoldja a halál, Isten kegyelmi ajándéka pedig az örök élet?",
         ["Rom.6.23", "Rom.5.12", "Jas.1.15", "Ezek.18.20"], "Nave's SIN / hand-curated", "pending_owner_review"),
        ("Q015", "hu", "narrow", "Hol mondja Jézus, hogy ő az út, az igazság és az élet, és senki sem jut az Atyához csak általa?",
         ["John.14.6", "Acts.4.12", "1Tim.2.5", "John.10.9"], "hand-curated (John 14:6)", "pending_owner_review"),
        ("Q016", "hu", "narrow", "Melyik ószövetségi prófécia jövendöli meg, hogy a Messiás Betlehemben fog megszületni?",
         ["Mic.5.2", "Matt.2.5", "Matt.2.6", "John.7.42"], "hand-curated (Mic 5:2)", "pending_owner_review"),
        ("Q017", "hu", "narrow", "Hol írja Ézsaiás a szenvedő szolgáról, hogy a mi vétkeink miatt kapott sebeket és békességünk büntetése rajta volt?",
         ["Isa.53.5", "Isa.53.4", "Isa.53.6", "1Pet.2.24"], "hand-curated (Isa 53:5)", "pending_owner_review"),
        ("Q018", "hu", "narrow", "Mit mond a Filippi levél arról, hogy semmiért se aggódjatok, hanem imádságban és hálaadással tárjátok kéréseiteket Isten elé?",
         ["Phil.4.6", "Phil.4.7", "1Pet.5.7", "Col.4.2"], "hand-curated (Phil 4:6-7)", "pending_owner_review"),
        ("Q019", "hu", "narrow", "Hol olvasható, hogy az istenszeretőknek minden a javukra szolgál?",
         ["Rom.8.28", "Rom.8.29", "Gen.50.20"], "hand-curated (Rom 8:28)", "pending_owner_review"),
        ("Q020", "hu", "narrow", "Melyik igehely tanítja, hogy kegyelemből van üdvösségetek hit által, nem cselekedetekből, hogy senki se dicsekedjék?",
         ["Eph.2.8", "Eph.2.9", "Titus.3.5", "Rom.3.28"], "Nave's GRACE / BOASTING", "pending_owner_review"),
        ("Q021", "hu", "narrow", "Hol hasonlítja a zsoltáros Isten igéjét a lábunk előtt világító lámpáshoz és ösvényünk világosságához?",
         ["Ps.119.105", "Prov.6.23", "2Pet.1.19", "Ps.19.8"], "Nave's LIGHT", "pending_owner_review"),
        ("Q022", "hu", "narrow", "Melyik vers szól arról, hogy a pénz szerelme minden rossznak a gyökere?",
         ["1Tim.6.10", "1Tim.6.9", "Heb.13.5", "Eccl.5.10"], "hand-curated (1Tim 6:10)", "pending_owner_review"),
        ("Q023", "hu", "narrow", "Mit mond Jézus a Hegyi beszédben azokról, akik békességet teremtenek?",
         ["Matt.5.9", "Jas.3.18", "Rom.12.18", "Heb.12.14"], "hand-curated (Matt 5:9)", "pending_owner_review"),
        ("Q024", "hu", "narrow", "Hol írja a Szentírás, hogy a teljes Írás Istentől ihletett és hasznos a tanításra és feddésre?",
         ["2Tim.3.16", "2Tim.3.17", "2Pet.1.21", "Rom.15.4"], "Nave's INSPIRATION", "pending_owner_review"),
        ("Q025", "hu", "narrow", "Melyik igehely biztat arra, hogy kérjetek és adatik nektek, keressetek és találtok, zörgessetek és megnyittatik?",
         ["Matt.7.7", "Matt.7.8", "Luke.11.9", "Luke.11.10"], "hand-curated (Matt 7:7-8)", "pending_owner_review"),

        # ==================== HUNGARIAN BROAD (25) ====================
        ("Q026", "hu", "broad", "Hogyan találhatok belső békességet, amikor tele vagyok félelemmel és szorongással?",
         ["John.14.27", "Phil.4.6", "Phil.4.7", "Isa.26.3", "Ps.94.19"], "hand-curated theme (Peace)", "pending_owner_review"),
        ("Q027", "hu", "broad", "Mit tanít a Biblia arról, hogyan kell bánnunk az ellenségeinkkel és azokkal, akik ártanak nekünk?",
         ["Matt.5.44", "Luke.6.27", "Rom.12.20", "Rom.12.21", "Prov.25.21"], "Nave's GOOD FOR EVIL", "pending_owner_review"),
        ("Q028", "hu", "broad", "Miért engedi meg Isten a szenvedést és a próbákat a hívő ember életében?",
         ["Jas.1.2", "Jas.1.3", "1Pet.1.6", "1Pet.1.7", "Rom.5.3"], "Nave's CHASTISEMENT / Trials", "pending_owner_review"),
        ("Q029", "hu", "broad", "Hogyan kell megbocsátanunk azoknak, akik mélyen megbántottak minket?",
         ["Eph.4.32", "Col.3.13", "Matt.6.14", "Matt.6.15", "Mark.11.25"], "Nave's FORGIVENESS", "pending_owner_review"),
        ("Q030", "hu", "broad", "Mit mond a Szentírás a házasságról, a hűségről és a válásról?",
         ["Matt.19.5", "Matt.19.6", "Mal.2.16", "1Cor.7.10", "Heb.13.4"], "Nave's DIVORCE / Marriage", "pending_owner_review"),
        ("Q031", "hu", "broad", "Milyen ígéretei vannak Istennek az özvegyek, árvák és védtelenek gondviselésére?",
         ["Jas.1.27", "Ps.68.5", "Exod.22.22", "Deut.10.18", "Isa.1.17"], "Nave's ORPHAN", "pending_owner_review"),
        ("Q032", "hu", "broad", "Hogyan győzhetjük le a kísértést és a bűnt a mindennapi életben?",
         ["1Cor.10.13", "Jas.4.7", "Matt.26.41", "Gal.5.16", "Ps.119.11"], "hand-curated theme (Temptation)", "pending_owner_review"),
        ("Q033", "hu", "broad", "Mit tanít a Biblia az alázatosságról és a büszkeség veszélyeiről?",
         ["Prov.16.18", "Jas.4.6", "1Pet.5.5", "Phil.2.3", "Prov.11.2"], "Nave's BOASTING / Pride", "pending_owner_review"),
        ("Q034", "hu", "broad", "Hogyan imádkozzunk helyesen, hogy Isten meghallgassa a könyörgésünket?",
         ["1John.5.14", "Jas.5.16", "Matt.6.6", "Mark.11.24", "Ps.145.18"], "Nave's PRAYER", "pending_owner_review"),
        ("Q035", "hu", "broad", "Mit mond a Biblia a szegények segítéséről és az adakozásról?",
         ["2Cor.9.7", "Prov.19.17", "Matt.6.3", "Luke.6.38", "Acts.20.35"], "hand-curated theme (Generosity)", "pending_owner_review"),
        ("Q036", "hu", "broad", "Mi történik az emberrel a halál után, és mi a feltámadás reménysége?",
         ["1Cor.15.20", "1Cor.15.42", "1Thess.4.14", "1Thess.4.16", "John.11.25"], "Nave's BURIAL / HOPE", "pending_owner_review"),
        ("Q037", "hu", "broad", "Mit tanít a Szentírás a nyelv megfékezéséről és a beszédünk erejéről?",
         ["Jas.3.5", "Jas.3.8", "Prov.18.21", "Prov.15.1", "Eph.4.29"], "hand-curated theme (Speech)", "pending_owner_review"),
        ("Q038", "hu", "broad", "Hogyan viszonyuljunk a haraghoz és az indulatok kezeléséhez?",
         ["Eph.4.26", "Jas.1.19", "Jas.1.20", "Prov.14.29", "Prov.15.18"], "hand-curated theme (Anger)", "pending_owner_review"),
        ("Q039", "hu", "broad", "Mit mond a Biblia a böjtölés valódi céljáról és lelkületéről?",
         ["Isa.58.6", "Isa.58.7", "Matt.6.16", "Matt.6.17", "Joel.2.12"], "Nave's FASTING", "pending_owner_review"),
        ("Q040", "hu", "broad", "Hogyan ismerhetjük fel Isten akaratát és vezetését a döntéseinkben?",
         ["Rom.12.2", "Ps.32.8", "Prov.3.5", "Prov.3.6", "Jas.1.5"], "hand-curated theme (Guidance)", "pending_owner_review"),
        ("Q041", "hu", "broad", "Mit tanít a Biblia a becsületes munkáról és a lustaság elkerüléséről?",
         ["Col.3.23", "2Thess.3.10", "Prov.6.6", "Prov.13.4", "Eph.4.28"], "hand-curated theme (Work)", "pending_owner_review"),
        ("Q042", "hu", "broad", "Milyen vigasztalást nyújt Isten a gyászolóknak és az összetört szívűeknek?",
         ["Ps.34.18", "Ps.147.3", "2Cor.1.3", "2Cor.1.4", "Matt.5.4"], "hand-curated theme (Comfort)", "pending_owner_review"),
        ("Q043", "hu", "broad", "Mit mond a Szentírás a bűnvallásról és Isten bűnbocsátó kegyelméről?",
         ["1John.1.9", "Ps.32.5", "Ps.51.1", "Prov.28.13", "Isa.1.18"], "Nave's CONFESSION", "pending_owner_review"),
        ("Q044", "hu", "broad", "Hogyan óv a Biblia az irigységtől, féltékenységtől és másokkal való összehasonlítgatástól?",
         ["Prov.14.30", "Jas.3.16", "Gal.5.26", "1Cor.13.4", "Ps.37.1"], "Nave's ENVY", "pending_owner_review"),
        ("Q045", "hu", "broad", "Mit tanít a Biblia a megelégedettségről a kapzsisággal szemben?",
         ["Phil.4.11", "Phil.4.12", "1Tim.6.6", "1Tim.6.8", "Heb.13.5"], "Nave's CONTENTMENT", "pending_owner_review"),
        ("Q046", "hu", "broad", "Milyen szerepe van a Szentléleknek a hívő ember életében és megújulásában?",
         ["John.14.26", "John.16.13", "Rom.8.11", "Rom.8.14", "Titus.3.5"], "hand-curated theme (Holy Spirit)", "pending_owner_review"),
        ("Q047", "hu", "broad", "Mit mond a Biblia a részegségről, a mértékletességről és az önuralomról?",
         ["Eph.5.18", "Prov.20.1", "Prov.23.20", "1Pet.5.8", "Gal.5.23"], "Nave's DRUNKENNESS", "pending_owner_review"),
        ("Q048", "hu", "broad", "Hogyan tanít a Szentírás a türelemről és a kitartásról a nehéz időkben?",
         ["Rom.12.12", "Jas.5.7", "Jas.5.8", "Heb.10.36", "Gal.6.9"], "Nave's PATIENCE", "pending_owner_review"),
        ("Q049", "hu", "broad", "Mit mond a Biblia az igazságosságról és a megvesztegetés tilalmáról a bíráskodásban?",
         ["Exod.23.8", "Deut.16.19", "Mic.6.8", "Amos.5.24", "Prov.17.23"], "Nave's BRIBERY / JUSTICE", "pending_owner_review"),
        ("Q050", "hu", "broad", "Mit jelent Jézust követni és felvenni a keresztünket napról napra?",
         ["Luke.9.23", "Matt.16.24", "Matt.10.38", "Gal.2.20", "Mark.8.34"], "Nave's CROSS", "pending_owner_review"),

        # ==================== ENGLISH NARROW (25) ====================
        ("Q051", "en", "narrow", "Where does Jesus tell his followers not to worry about tomorrow or what they will eat and wear?",
         ["Matt.6.25", "Matt.6.34", "Matt.6.31", "Luke.12.22"], "Nave's CARE / hand-curated", "pending_owner_review"),
        ("Q052", "en", "narrow", "Which verse says that God loved the world so much that He gave His one and only Son?",
         ["John.3.16", "John.3.17", "1John.4.9", "Rom.5.8"], "hand-curated (John 3:16)", "pending_owner_review"),
        ("Q053", "en", "narrow", "Where did Jesus teach the disciples the model prayer beginning with Our Father in heaven?",
         ["Matt.6.9", "Matt.6.10", "Matt.6.11", "Luke.11.2"], "Nave's PRAYER / hand-curated", "pending_owner_review"),
        ("Q054", "en", "narrow", "Which psalm declares that the Lord is my shepherd and leads me beside quiet waters?",
         ["Ps.23.1", "Ps.23.2", "Ps.23.4", "John.10.11"], "hand-curated (Psalm 23)", "pending_owner_review"),
        ("Q055", "en", "narrow", "Where did Peter ask Jesus if he should forgive someone up to seven times?",
         ["Matt.18.21", "Matt.18.22", "Luke.17.4"], "Nave's FORGIVENESS", "pending_owner_review"),
        ("Q056", "en", "narrow", "Where does Paul describe love as patient and kind, never envious or boastful?",
         ["1Cor.13.4", "1Cor.13.5", "1Cor.13.7", "1Cor.13.13"], "Nave's LOVE / hand-curated", "pending_owner_review"),
        ("Q057", "en", "narrow", "Which passage defines faith as confidence in what we hope for and evidence of unseen realities?",
         ["Heb.11.1", "Heb.11.6", "2Cor.5.7", "Rom.8.24"], "Nave's FAITH", "pending_owner_review"),
        ("Q058", "en", "narrow", "Where does Paul write that he can do everything through Christ who gives him strength?",
         ["Phil.4.13", "2Cor.12.9", "Eph.6.10", "Isa.40.29"], "hand-curated (Phil 4:13)", "pending_owner_review"),
        ("Q059", "en", "narrow", "What did Jesus say when asked which commandment is the greatest in the Law?",
         ["Matt.22.37", "Matt.22.38", "Matt.22.39", "Mark.12.30", "Deut.6.5"], "Nave's COMMANDMENTS", "pending_owner_review"),
        ("Q060", "en", "narrow", "Where is the Great Commission telling the disciples to make disciples of all nations and baptize them?",
         ["Matt.28.19", "Matt.28.20", "Mark.16.15", "Acts.1.8"], "Nave's BAPTISM / hand-curated", "pending_owner_review"),
        ("Q061", "en", "narrow", "Which proverb says to rely completely on the Lord rather than leaning on your own intellect?",
         ["Prov.3.5", "Prov.3.6", "Ps.37.5", "Jer.17.7"], "Nave's TRUST", "pending_owner_review"),
        ("Q062", "en", "narrow", "Where does Paul list the nine qualities that make up the fruit of the Spirit?",
         ["Gal.5.22", "Gal.5.23", "Eph.5.9"], "hand-curated (Gal 5:22-23)", "pending_owner_review"),
        ("Q063", "en", "narrow", "Where is the commandment to honor your father and mother so that your life may go well?",
         ["Exod.20.12", "Deut.5.16", "Eph.6.2", "Eph.6.3"], "Nave's PARENTS", "pending_owner_review"),
        ("Q064", "en", "narrow", "Which verse contrasts the payoff of sin being death with God's free gift of eternal life?",
         ["Rom.6.23", "Rom.5.12", "Jas.1.15", "Ezek.18.20"], "Nave's SIN / hand-curated", "pending_owner_review"),
        ("Q065", "en", "narrow", "Where does Jesus state that He is the way, the truth, and the life, and the only path to the Father?",
         ["John.14.6", "Acts.4.12", "1Tim.2.5", "John.10.9"], "hand-curated (John 14:6)", "pending_owner_review"),
        ("Q066", "en", "narrow", "Which Old Testament prophet foretold that the ruler of Israel would come from Bethlehem?",
         ["Mic.5.2", "Matt.2.5", "Matt.2.6", "John.7.42"], "hand-curated (Mic 5:2)", "pending_owner_review"),
        ("Q067", "en", "narrow", "Where does Isaiah prophesy that the suffering servant was wounded for our rebellions and healed us by his wounds?",
         ["Isa.53.5", "Isa.53.4", "Isa.53.6", "1Pet.2.24"], "hand-curated (Isa 53:5)", "pending_owner_review"),
        ("Q068", "en", "narrow", "Where does Paul urge believers not to be anxious about anything, but to bring every request to God with thanksgiving?",
         ["Phil.4.6", "Phil.4.7", "1Pet.5.7", "Col.4.2"], "hand-curated (Phil 4:6-7)", "pending_owner_review"),
        ("Q069", "en", "narrow", "Which verse promises that God causes everything to work together for good for those who love Him?",
         ["Rom.8.28", "Rom.8.29", "Gen.50.20"], "hand-curated (Rom 8:28)", "pending_owner_review"),
        ("Q070", "en", "narrow", "Where does Paul teach that salvation comes by grace through faith and not by human effort so no one can brag?",
         ["Eph.2.8", "Eph.2.9", "Titus.3.5", "Rom.3.28"], "Nave's GRACE / BOASTING", "pending_owner_review"),
        ("Q071", "en", "narrow", "Which psalm compares God's word to a lamp guiding my steps and a light on my path?",
         ["Ps.119.105", "Prov.6.23", "2Pet.1.19", "Ps.19.8"], "Nave's LIGHT", "pending_owner_review"),
        ("Q072", "en", "narrow", "Where does the New Testament warn that the love of money is the root of all kinds of evil?",
         ["1Tim.6.10", "1Tim.6.9", "Heb.13.5", "Eccl.5.10"], "hand-curated (1Tim 6:10)", "pending_owner_review"),
        ("Q073", "en", "narrow", "In the Beatitudes, which verse blesses those who work for peace as children of God?",
         ["Matt.5.9", "Jas.3.18", "Rom.12.18", "Heb.12.14"], "hand-curated (Matt 5:9)", "pending_owner_review"),
        ("Q074", "en", "narrow", "Where does Paul write that all Scripture is breathed out by God and useful for teaching and correction?",
         ["2Tim.3.16", "2Tim.3.17", "2Pet.1.21", "Rom.15.4"], "Nave's INSPIRATION", "pending_owner_review"),
        ("Q075", "en", "narrow", "Where did Jesus say to keep asking, seeking, and knocking so the door will be opened?",
         ["Matt.7.7", "Matt.7.8", "Luke.11.9", "Luke.11.10"], "hand-curated (Matt 7:7-8)", "pending_owner_review"),

        # ==================== ENGLISH BROAD (25) ====================
        ("Q076", "en", "broad", "How can I find inner peace when my mind is overwhelmed by fear and anxiety?",
         ["John.14.27", "Phil.4.6", "Phil.4.7", "Isa.26.3", "Ps.94.19"], "hand-curated theme (Peace)", "pending_owner_review"),
        ("Q077", "en", "broad", "What does the Bible teach about how to treat our enemies and people who mistreat us?",
         ["Matt.5.44", "Luke.6.27", "Rom.12.20", "Rom.12.21", "Prov.25.21"], "Nave's GOOD FOR EVIL", "pending_owner_review"),
        ("Q078", "en", "broad", "Why does God allow believers to go through suffering, hardship, and testing?",
         ["Jas.1.2", "Jas.1.3", "1Pet.1.6", "1Pet.1.7", "Rom.5.3"], "Nave's CHASTISEMENT / Trials", "pending_owner_review"),
        ("Q079", "en", "broad", "How should I forgive someone who hurt me deeply when I struggle to let go of resentment?",
         ["Eph.4.32", "Col.3.13", "Matt.6.14", "Matt.6.15", "Mark.11.25"], "Nave's FORGIVENESS", "pending_owner_review"),
        ("Q080", "en", "broad", "What does Scripture say about marriage faithfulness and divorce?",
         ["Matt.19.5", "Matt.19.6", "Mal.2.16", "1Cor.7.10", "Heb.13.4"], "Nave's DIVORCE / Marriage", "pending_owner_review"),
        ("Q081", "en", "broad", "How does God care for orphans, widows, and vulnerable people in society?",
         ["Jas.1.27", "Ps.68.5", "Exod.22.22", "Deut.10.18", "Isa.1.17"], "Nave's ORPHAN", "pending_owner_review"),
        ("Q082", "en", "broad", "How can a Christian resist temptation and overcome habitual sin?",
         ["1Cor.10.13", "Jas.4.7", "Matt.26.41", "Gal.5.16", "Ps.119.11"], "hand-curated theme (Temptation)", "pending_owner_review"),
        ("Q083", "en", "broad", "What does the Bible warn about arrogance and pride versus living humbly?",
         ["Prov.16.18", "Jas.4.6", "1Pet.5.5", "Phil.2.3", "Prov.11.2"], "Nave's BOASTING / Pride", "pending_owner_review"),
        ("Q084", "en", "broad", "How should we pray so that God hears and answers our prayers?",
         ["1John.5.14", "Jas.5.16", "Matt.6.6", "Mark.11.24", "Ps.145.18"], "Nave's PRAYER", "pending_owner_review"),
        ("Q085", "en", "broad", "What does the Bible teach about generosity and helping the poor and needy?",
         ["2Cor.9.7", "Prov.19.17", "Matt.6.3", "Luke.6.38", "Acts.20.35"], "hand-curated theme (Generosity)", "pending_owner_review"),
        ("Q086", "en", "broad", "What happens after death and what is the Christian hope of bodily resurrection?",
         ["1Cor.15.20", "1Cor.15.42", "1Thess.4.14", "1Thess.4.16", "John.11.25"], "Nave's BURIAL / HOPE", "pending_owner_review"),
        ("Q087", "en", "broad", "What does Scripture say about controlling our tongue and the power of our words?",
         ["Jas.3.5", "Jas.3.8", "Prov.18.21", "Prov.15.1", "Eph.4.29"], "hand-curated theme (Speech)", "pending_owner_review"),
        ("Q088", "en", "broad", "How does the Bible advise dealing with anger and a quick temper?",
         ["Eph.4.26", "Jas.1.19", "Jas.1.20", "Prov.14.29", "Prov.15.18"], "hand-curated theme (Anger)", "pending_owner_review"),
        ("Q089", "en", "broad", "What is the true purpose of fasting according to the prophets and Jesus?",
         ["Isa.58.6", "Isa.58.7", "Matt.6.16", "Matt.6.17", "Joel.2.12"], "Nave's FASTING", "pending_owner_review"),
        ("Q090", "en", "broad", "How can I discern God's will and guidance when making major life decisions?",
         ["Rom.12.2", "Ps.32.8", "Prov.3.5", "Prov.3.6", "Jas.1.5"], "hand-curated theme (Guidance)", "pending_owner_review"),
        ("Q091", "en", "broad", "What does the Bible say about working diligently versus laziness?",
         ["Col.3.23", "2Thess.3.10", "Prov.6.6", "Prov.13.4", "Eph.4.28"], "hand-curated theme (Work)", "pending_owner_review"),
        ("Q092", "en", "broad", "Where can someone who is grieving or heartbroken find comfort in Scripture?",
         ["Ps.34.18", "Ps.147.3", "2Cor.1.3", "2Cor.1.4", "Matt.5.4"], "hand-curated theme (Comfort)", "pending_owner_review"),
        ("Q093", "en", "broad", "What does the Bible teach about confessing our sins and receiving forgiveness from God?",
         ["1John.1.9", "Ps.32.5", "Ps.51.1", "Prov.28.13", "Isa.1.18"], "Nave's CONFESSION", "pending_owner_review"),
        ("Q094", "en", "broad", "What does Scripture say about overcoming jealousy, envy, and comparing ourselves to others?",
         ["Prov.14.30", "Jas.3.16", "Gal.5.26", "1Cor.13.4", "Ps.37.1"], "Nave's ENVY", "pending_owner_review"),
        ("Q095", "en", "broad", "How can we learn contentment instead of chasing wealth and possessions?",
         ["Phil.4.11", "Phil.4.12", "1Tim.6.6", "1Tim.6.8", "Heb.13.5"], "Nave's CONTENTMENT", "pending_owner_review"),
        ("Q096", "en", "broad", "What is the role of the Holy Spirit in guiding and transforming believers?",
         ["John.14.26", "John.16.13", "Rom.8.11", "Rom.8.14", "Titus.3.5"], "hand-curated theme (Holy Spirit)", "pending_owner_review"),
        ("Q097", "en", "broad", "What does the Bible say about drunkenness, sobriety, and self-control?",
         ["Eph.5.18", "Prov.20.1", "Prov.23.20", "1Pet.5.8", "Gal.5.23"], "Nave's DRUNKENNESS", "pending_owner_review"),
        ("Q098", "en", "broad", "How does Scripture encourage patience and perseverance during long waits?",
         ["Rom.12.12", "Jas.5.7", "Jas.5.8", "Heb.10.36", "Gal.6.9"], "Nave's PATIENCE", "pending_owner_review"),
        ("Q099", "en", "broad", "What does the Bible command regarding fair justice and refusing bribes?",
         ["Exod.23.8", "Deut.16.19", "Mic.6.8", "Amos.5.24", "Prov.17.23"], "Nave's BRIBERY / JUSTICE", "pending_owner_review"),
        ("Q100", "en", "broad", "What does it mean to deny yourself, take up your cross, and follow Jesus?",
         ["Luke.9.23", "Matt.16.24", "Matt.10.38", "Gal.2.20", "Mark.8.34"], "Nave's CROSS", "pending_owner_review"),
    ]

    rows = []
    for qid, lang, tag, qtext, vids, chosen_by, review_status in questions:
        assert 3 <= len(vids) <= 5, f"{qid} must have 3-5 verses, got {len(vids)}"
        for v in vids:
            assert v in bsb, f"{qid}: {v} missing in BSB"
            assert v in karoli2011, f"{qid}: {v} missing in Revised Karoli 2011"
        rows.append({
            "question_id": qid,
            "lang": lang,
            "tag": tag,
            "question": qtext,
            "expected_verses": ";".join(vids),
            "chosen_by": chosen_by,
            "owner_review": review_status,
        })
    return rows


def build_e8_thematic_parallels(sh: dict, sg: dict) -> list[dict]:
    """
    30 hand-picked original-language thematic parallels (15 Hebrew OT, 15 Greek NT)
    that express the same theme or parallel thought with zero lexical/Strong's overlap
    (plus the spec's Isaiah 53:5 -> 53:4, 53:8, 53:3, 53:7 example).
    """
    pairs = [
        # 15 Hebrew OT thematic parallels
        ("TP01", "hbo", "Isa.53.5", ["Isa.53.3", "Isa.53.7", "Isa.53.4", "Isa.53.8"],
         "Suffering Servant pierced and crushed for our iniquities (spec example + zero-Strong's verses in Isa 53)"),
        ("TP02", "hbo", "Prov.3.5", ["Jer.17.8", "Ps.62.8", "Ps.146.4"],
         "Wholehearted trust in God rather than human strength"),
        ("TP03", "hbo", "Isa.41.10", ["Isa.40.29", "Isa.40.30", "Isa.40.31"],
         "Divine reassurance: God strengthens the weary who wait on Him"),
        ("TP04", "hbo", "Jer.29.11", ["Job.23.13", "Isa.46.11", "Ezek.34.13"],
         "God's sovereign purpose and restoration plans for His people"),
        ("TP05", "hbo", "Prov.4.23", ["Ps.139.23", "Ps.139.24", "Prov.22.5"],
         "Guarding and examining the inner heart and its paths"),
        ("TP06", "hbo", "1Sam.15.22", ["Ps.51.16", "Ps.51.17", "Amos.5.21"],
         "Obedience and a contrite heart preferred over ritual sacrifice"),
        ("TP07", "hbo", "Jer.15.16", ["Ps.119.103", "Job.23.12", "Ps.119.97"],
         "Delighting in and internalizing God's words as food/sweetness"),
        ("TP08", "hbo", "Ps.33.10", ["Ps.21.11", "Isa.44.25", "Ps.140.8"],
         "God frustrates the schemes and plots of the wicked/nations"),
        ("TP09", "hbo", "Isa.43.25", ["Isa.1.18", "Isa.38.17", "Ps.51.9"],
         "Divine blotting out and cleansing of sins"),
        ("TP10", "hbo", "Prov.16.3", ["Prov.3.6", "Ps.55.22", "Job.22.28"],
         "Committing one's ways and burdens to the Lord"),
        ("TP11", "hbo", "Ps.37.4", ["Ps.145.19", "Ps.21.1", "Ps.43.4"],
         "Joy in the Lord and fulfillment of the heart's desires"),
        ("TP12", "hbo", "Ps.91.1", ["Ps.36.7", "Ps.31.20", "Ps.61.3"],
         "Refuge and protection under the shelter of God's wings/presence"),
        ("TP13", "hbo", "Josh.1.8", ["Ps.119.15", "Deut.6.6", "Deut.6.8"],
         "Constant meditation on God's instruction day and night"),
        ("TP14", "hbo", "Ps.51.10", ["Ezek.11.19", "Ezek.18.31", "Ezek.36.25"],
         "Inner renewal: a clean heart and new spirit given by God"),
        ("TP15", "hbo", "Ps.46.10", ["Ps.100.3", "Ezek.38.23", "Zech.2.13"],
         "Stillness and recognition of God's supreme sovereignty among the nations"),

        # 15 Greek NT thematic parallels
        ("TP16", "grc_nt", "2Cor.5.7", ["Heb.11.12", "Heb.11.15", "Heb.11.18"],
         "Walking by faith in unseen promises rather than visible sight"),
        ("TP17", "grc_nt", "1Thess.5.17", ["Rom.12.12", "Col.4.2", "Luke.21.36"],
         "Steadfast, unceasing devotion to prayer (verb G4336 vs noun G4335)"),
        ("TP18", "grc_nt", "Phil.4.8", ["Rom.12.15", "Rom.12.17", "1Thess.5.22"],
         "Pursuing moral excellence and abstaining from every form of evil"),
        ("TP19", "grc_nt", "Jas.1.2", ["1Pet.1.7", "Matt.5.10", "Matt.5.12"],
         "Rejoicing amidst trials that test and refine faith"),
        ("TP20", "grc_nt", "John.14.15", ["Gal.5.6", "Matt.25.38", "Matt.25.39"],
         "Faith and love expressed through active obedience and service"),
        ("TP21", "grc_nt", "Gal.5.22", ["1Cor.13.7", "Phil.4.4", "Rom.12.15"],
         "Christlike character: love, joy, patience, and empathy"),
        ("TP22", "grc_nt", "Phil.4.4", ["1Thess.5.17", "Jas.1.2", "Jas.1.3"],
         "Continual joy in the Lord alongside prayer and endurance"),
        ("TP23", "grc_nt", "Rom.8.1", ["Titus.2.14", "Rom.4.8", "Gal.5.16"],
         "Freedom from condemnation and purification from lawlessness in Christ"),
        ("TP24", "grc_nt", "1Cor.16.13", ["2Tim.2.3", "2Tim.2.5", "1Cor.15.2"],
         "Spiritual vigilance, courage, and endurance like a faithful soldier"),
        ("TP25", "grc_nt", "1Pet.4.10", ["Rom.12.7", "Rom.12.8", "1Cor.12.10"],
         "Faithful stewardship of diverse spiritual gifts for the common good"),
        ("TP26", "grc_nt", "Gal.5.19", ["1Cor.6.9", "1Cor.6.10", "Col.3.7"],
         "Catalogs of fleshly vices incompatible with God's kingdom"),
        ("TP27", "grc_nt", "Matt.7.1", ["Rom.2.2", "Luke.6.41", "Rom.14.11"],
         "Warning against hypocritical judgment of others before God's tribunal"),
        ("TP28", "grc_nt", "Jas.1.22", ["John.13.17", "Jas.2.18", "Matt.7.21"],
         "Putting the word into practice rather than mere verbal profession"),
        ("TP29", "grc_nt", "Phil.4.11", ["1Tim.6.8", "1Tim.6.9", "Matt.6.33"],
         "Contentment with daily necessities versus anxious pursuit of wealth"),
        ("TP30", "grc_nt", "2Cor.4.8", ["Jas.1.3", "Rom.8.35", "Rom.8.36"],
         "Afflicted and hard-pressed yet sustained without being crushed"),
    ]

    rows = []
    for pid, lang, q, targets, desc in pairs:
        s_map = sh if lang == "hbo" else sg
        assert q in s_map, f"{pid}: {q} not in {lang}"
        qs = set(s_map[q])
        shared_counts = []
        for t in targets:
            assert t in s_map, f"{pid}: {t} not in {lang}"
            shared = qs & set(s_map[t])
            if pid != "TP01":
                assert len(shared) == 0, f"{pid}: {q} and {t} share Strongs {shared}"
            shared_counts.append(len(shared))
        rows.append({
            "parallel_id": pid,
            "lang": lang,
            "query_verse": q,
            "target_verses": ";".join(targets),
            "shared_strongs_per_target": ";".join(map(str, shared_counts)),
            "theme": desc,
        })
    return rows


def build_e9_word_tests() -> list[dict]:
    """
    Build questions/word_tests.csv containing:
    - 20 common Greek & Hebrew words for exact STEPBible concordance count check (test_type='concordance_count')
    - 50 Hungarian and 50 English meaning -> Strong's queries (test_type='meaning_lookup')
    """
    concordance_20 = [
        # 10 Greek NT common words
        ("WT_C01", "concordance_count", "grc", "G26", "ἀγάπη", "agape", "love"),
        ("WT_C02", "concordance_count", "grc", "G4102", "πίστις", "pistis", "faith"),
        ("WT_C03", "concordance_count", "grc", "G5485", "χάρις", "charis", "grace"),
        ("WT_C04", "concordance_count", "grc", "G3056", "λόγος", "logos", "word"),
        ("WT_C05", "concordance_count", "grc", "G4151", "πνεῦμα", "pneuma", "spirit"),
        ("WT_C06", "concordance_count", "grc", "G1515", "εἰρήνη", "eirene", "peace"),
        ("WT_C07", "concordance_count", "grc", "G2222", "ζωή", "zoe", "life"),
        ("WT_C08", "concordance_count", "grc", "G225", "ἀλήθεια", "aletheia", "truth"),
        ("WT_C09", "concordance_count", "grc", "G1343", "δικαιοσύνη", "dikaiosyne", "righteousness"),
        ("WT_C10", "concordance_count", "grc", "G266", "ἁμαρτία", "hamartia", "sin"),
        # 10 Hebrew OT common words
        ("WT_C11", "concordance_count", "hbo", "H2617", "חֶסֶד", "chesed", "steadfast love / mercy"),
        ("WT_C12", "concordance_count", "hbo", "H7965", "שָׁלוֹם", "shalom", "peace"),
        ("WT_C13", "concordance_count", "hbo", "H8451", "תּוֹרָה", "torah", "law / instruction"),
        ("WT_C14", "concordance_count", "hbo", "H1285", "בְּרִית", "berit", "covenant"),
        ("WT_C15", "concordance_count", "hbo", "H3820", "לֵב", "lev", "heart"),
        ("WT_C16", "concordance_count", "hbo", "H5315", "נֶפֶשׁ", "nephesh", "soul / life"),
        ("WT_C17", "concordance_count", "hbo", "H7307", "רוּחַ", "ruach", "spirit / breath"),
        ("WT_C18", "concordance_count", "hbo", "H6664", "צֶדֶק", "tsedeq", "righteousness / justice"),
        ("WT_C19", "concordance_count", "hbo", "H3519", "כָּבוֹד", "kavod", "glory / honor"),
        ("WT_C20", "concordance_count", "hbo", "H6944", "קֹדֶשׁ", "qodesh", "holiness / sanctuary"),
    ]

    # 50 pairs of (Hungarian meaning query, English meaning query, target Strong's IDs, target lang)
    meaning_pairs_50 = [
        ("szeretet", "love", "G26;G25;H160;H157", "both"),
        ("hit, bizalom", "faith, belief", "G4102;G4100;H530;H539", "both"),
        ("kegyelem, jóindulat", "grace, unmerited favor", "G5485;H2580", "both"),
        ("békesség, jólét", "peace, wholeness", "H7965;G1515", "both"),
        ("szövetség", "covenant, treaty", "H1285;G1242", "both"),
        ("törvény, tanítás", "law, Torah, instruction", "H8451;G3551", "both"),
        ("irgalom, hűséges szeretet", "steadfast love, mercy, kindness", "H2617;H7356;G1656", "both"),
        ("igazságosság, megigazulás", "righteousness, justice", "G1343;H6664;H6666", "both"),
        ("bűn, vétek", "sin, transgression, iniquity", "G266;H2403;H5771;H6588", "both"),
        ("megbocsátás, bűnbocsánat", "forgiveness, pardon, remission", "G859;H5547;H5375", "both"),
        ("reménység", "hope, expectation", "G1680;H8615;H4009", "both"),
        ("bölcsesség", "wisdom, prudence", "H2451;G4678", "both"),
        ("dicsőség, fenség", "glory, majesty, splendor", "H3519;G1391", "both"),
        ("szentség, megszentelődés", "holiness, sanctification", "H6944;G38;G42", "both"),
        ("lélek, szellem", "spirit, breath, wind", "H7307;G4151", "both"),
        ("szív, belső ember", "heart, inner mind", "H3820;H3824;G2588", "both"),
        ("élet, élőlény", "life, living soul", "G2222;H2416;H5315", "both"),
        ("halál, elmúlás", "death, mortality", "G2288;H4194", "both"),
        ("feltámadás", "resurrection, rising from the dead", "G386;G1454", "grc"),
        ("keresztség, bemerítés", "baptism, immersion", "G908;G907", "grc"),
        ("evangélium, örömhír", "gospel, good news", "G2098;G2097;H1309", "both"),
        ("apostol, küldött", "apostle, messenger", "G652;H4397", "both"),
        ("próféta, látnok", "prophet, seer", "H5030;G4396", "both"),
        ("főpap, pap", "priest, high priest", "H3548;G749;G2409", "both"),
        ("király, uralkodó", "king, sovereign ruler", "H4428;G935", "both"),
        ("királyság, Isten országa", "kingdom, reign", "G932;H4467;H4438", "both"),
        ("pásztor", "shepherd, pastor", "H7462;G4166", "both"),
        ("bárány", "lamb", "G721;G286;H3532;H7716", "both"),
        ("áldozat, égőáldozat", "sacrifice, burnt offering", "H2077;H5930;G2378", "both"),
        ("templom, szentély", "temple, sanctuary, tabernacle", "H1964;H4908;G2411;G3485", "both"),
        ("oltár", "altar", "H4196;G2379", "both"),
        ("imádság, könyörgés", "prayer, supplication", "G4335;H8605;G1162", "both"),
        ("böjt, böjtölés", "fasting, fast", "H6685;G3521;G3522", "both"),
        ("megtérés, bűnbánat", "repentance, turning back", "G3341;G3340;H7725", "both"),
        ("üdvösség, szabadítás", "salvation, deliverance", "G4991;H3444;H8668", "both"),
        ("megváltó, kiváltó", "redeemer, kinsman-redeemer, ransom", "H1350;G3083;G629", "both"),
        ("kereszt, megfeszítés", "cross, crucifixion", "G4716;G4717", "grc"),
        ("vér", "blood", "H1818;G129", "both"),
        ("világosság, fény", "light, illumination", "H216;G5457", "both"),
        ("sötétség, homály", "darkness, gloom", "H2822;G4655;G4653", "both"),
        ("igazság, valóság", "truth, faithfulness", "G225;H571", "both"),
        ("hazugság, csalás", "lie, falsehood, deceit", "G5579;H8267;H4820", "both"),
        ("büszkeség, kevélység", "pride, arrogance, haughtiness", "H1347;H1346;G5243", "both"),
        ("alázat, szelídség", "humility, meekness, gentleness", "G5012;G4236;H6038;H6035", "both"),
        ("harag, felindulás", "wrath, anger, indignation", "H639;H2534;G3709;G2372", "both"),
        ("félelem, istenfélelem", "fear, reverence, terror", "H3374;H6343;G5401", "both"),
        ("öröm, vigasság", "joy, gladness, rejoicing", "G5479;H8057;H1524", "both"),
        ("türelem, állhatatosság", "patience, endurance, steadfastness", "G5281;G3115", "grc"),
        ("angyal, hírnök", "angel, heavenly messenger", "G32;H4397", "both"),
        ("örök, örökkévalóság", "eternal, everlasting, forever", "H5769;G166;G165", "both"),
    ]

    rows = []
    for wid, ttype, lang, strong, lemma, translit, gloss in concordance_20:
        rows.append({
            "test_id": wid,
            "test_type": ttype,
            "query_lang": lang,
            "query": strong,
            "lemma": lemma,
            "translit": translit,
            "expected_strongs": strong,
            "notes": gloss,
        })

    for idx, (hu_q, en_q, exp_s, t_lang) in enumerate(meaning_pairs_50, 1):
        rows.append({
            "test_id": f"WT_HU{idx:02d}",
            "test_type": "meaning_lookup",
            "query_lang": "hu",
            "query": hu_q,
            "lemma": "",
            "translit": "",
            "expected_strongs": exp_s,
            "notes": f"target_lang={t_lang}; en_equiv={en_q}",
        })
        rows.append({
            "test_id": f"WT_EN{idx:02d}",
            "test_type": "meaning_lookup",
            "query_lang": "en",
            "query": en_q,
            "lemma": "",
            "translit": "",
            "expected_strongs": exp_s,
            "notes": f"target_lang={t_lang}; hu_equiv={hu_q}",
        })
    return rows


def main():
    with open(os.path.join(PROC_DIR, "en_bsb.json")) as f:
        bsb = json.load(f)
    with open(os.path.join(PROC_DIR, "hu_karoli_2011.json")) as f:
        karoli2011 = json.load(f)
    with open(os.path.join(PROC_DIR, "strongs_hbo.json")) as f:
        sh = json.load(f)
    with open(os.path.join(PROC_DIR, "strongs_grc_nt.json")) as f:
        sg = json.load(f)

    q_rows = build_e7_questions(bsb, karoli2011)
    q_path = os.path.join(QUEST_DIR, "questions.csv")
    with open(q_path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(q_rows[0].keys()))
        w.writeheader()
        w.writerows(q_rows)
    print(f"Wrote {len(q_rows)} E7 questions to {q_path}")

    tp_rows = build_e8_thematic_parallels(sh, sg)
    tp_path = os.path.join(QUEST_DIR, "thematic_parallels.csv")
    with open(tp_path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(tp_rows[0].keys()))
        w.writeheader()
        w.writerows(tp_rows)
    print(f"Wrote {len(tp_rows)} E8 thematic parallels to {tp_path}")

    wt_rows = build_e9_word_tests()
    wt_path = os.path.join(QUEST_DIR, "word_tests.csv")
    with open(wt_path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(wt_rows[0].keys()))
        w.writeheader()
        w.writerows(wt_rows)
    print(f"Wrote {len(wt_rows)} E9 word test rows to {wt_path}")


if __name__ == "__main__":
    main()
