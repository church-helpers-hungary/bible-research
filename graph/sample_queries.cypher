// Sample queries — paste into Neo4j Browser (http://localhost:7474) or run through the Query API.

// 1. Related passages for a verse, best first, with the section title
MATCH (:Verse {osis:'Mark.12.30'})-[x:XREF]->(t:Verse)-[:IN_SECTION]->(s:Section)
RETURN t.osis AS verse, x.votes AS votes, s.title_en AS section ORDER BY votes DESC LIMIT 10;

// 2. Who is named in a verse (Hungarian name, short description)
MATCH (:Verse {osis:'John.1.42'})-[:MENTIONS {via:'name'}]->(e)
RETURN e.name_hu AS hu, e.name_en AS en, e.brief AS brief;

// 3. Family path between two people (Ruth -> Jesus is 44 steps; unnamed links have inferred=true)
MATCH (a:Person {id:'Jesus@Isa.7.14-Rev=G2424G'}), (b:Person {id:'Ruth@Rut.1.4-Mat=H7327'})
MATCH p = shortestPath((a)-[:CHILD_OF|PARTNER_OF*..60]-(b))
RETURN [n IN nodes(p) | coalesce(n.name_hu, n.name_en)] AS path, length(p) AS steps;

// 4. People most often named in the same verse as Paul
MATCH (p:Person)<-[:MENTIONS {via:'name'}]-(v:Verse)-[:MENTIONS {via:'name'}]->(o:Person)
WHERE p.id STARTS WITH 'Paul@'
RETURN coalesce(o.name_hu, o.name_en) AS person, count(DISTINCT v) AS verses ORDER BY verses DESC LIMIT 10;

// 5. Cross-references out of Genesis 22 whose target names the same person
MATCH (s:Section)<-[:IN_SECTION]-(v:Verse)-[:XREF]->(t:Verse) WHERE s.start STARTS WITH 'Gen.22.'
MATCH (v)-[:MENTIONS {via:'name'}]->(e:Person)<-[:MENTIONS {via:'name'}]-(t)
RETURN v.osis AS from, t.osis AS to, collect(DISTINCT coalesce(e.name_hu, e.name_en)) AS shared;

// 6. Everything about one person: family, tribe, events and where they happened
MATCH (d:Person) WHERE d.id STARTS WITH 'David@'
OPTIONAL MATCH (d)-[r:CHILD_OF|PARTNER_OF|SIBLING_OF|MEMBER_OF]-(o)
OPTIONAL MATCH (d)-[:TOOK_PART_IN]->(ev:Event)-[:HAPPENED_AT]->(pl:Place)
RETURN d.name_hu, collect(DISTINCT type(r) + ': ' + coalesce(o.name_hu, o.name_en)) AS family,
       collect(DISTINCT ev.name_en + ' @ ' + coalesce(pl.name_hu, pl.name_en)) AS events;
