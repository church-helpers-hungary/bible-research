// Short Hungarian book names (the usual Protestant abbreviations) for tight spaces such as charts.
import books from '$lib/data/books.json';

const HU: Record<string, string> = {
  Gen: '1Móz', Exod: '2Móz', Lev: '3Móz', Num: '4Móz', Deut: '5Móz', Josh: 'Józs', Judg: 'Bír', Ruth: 'Ruth',
  '1Sam': '1Sám', '2Sam': '2Sám', '1Kgs': '1Kir', '2Kgs': '2Kir', '1Chr': '1Krón', '2Chr': '2Krón',
  Ezra: 'Ezsd', Neh: 'Neh', Esth: 'Eszt', Job: 'Jób', Ps: 'Zsolt', Prov: 'Péld', Eccl: 'Préd', Song: 'Énekek',
  Isa: 'Ézs', Jer: 'Jer', Lam: 'JSir', Ezek: 'Ez', Dan: 'Dán', Hos: 'Hós', Joel: 'Jóel', Amos: 'Ám',
  Obad: 'Abd', Jonah: 'Jón', Mic: 'Mik', Nah: 'Náh', Hab: 'Hab', Zeph: 'Sof', Hag: 'Hag', Zech: 'Zak',
  Mal: 'Mal', Matt: 'Mt', Mark: 'Mk', Luke: 'Lk', John: 'Jn', Acts: 'ApCsel', Rom: 'Róm', '1Cor': '1Kor',
  '2Cor': '2Kor', Gal: 'Gal', Eph: 'Ef', Phil: 'Fil', Col: 'Kol', '1Thess': '1Thessz', '2Thess': '2Thessz',
  '1Tim': '1Tim', '2Tim': '2Tim', Titus: 'Tit', Phlm: 'Filem', Heb: 'Zsid', Jas: 'Jak', '1Pet': '1Pt',
  '2Pet': '2Pt', '1John': '1Jn', '2John': '2Jn', '3John': '3Jn', Jude: 'Júd', Rev: 'Jel'
};
const FULL = new Map(books.map((b) => [b.osis, b]));

export const bookShort = (osis: string, hu: boolean) => (hu ? HU[osis] : null) ?? osis;
export const bookFull = (osis: string, hu: boolean) => {
  const b = FULL.get(osis);
  return b ? (hu ? b.name_hu : b.name_en) : osis;
};
