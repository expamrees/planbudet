export const agePreferenceCookie = "afisha-age";
export type AgePreference = "adult" | "under18";

export function parseAgePreference(value?: string): AgePreference | undefined {
  return value === "adult" || value === "under18" ? value : undefined;
}

const restrictedVenues = new Set([
  "Wine & Dine",
  "VNVNC Concert Hall",
  "Stage StandUp Club",
  "Стендап клуб на Белинского",
  "Стендап-клуб на Грибоедова",
  "Ласточка",
]);

export function allowsVenue(name: string, age?: AgePreference) {
  return age === "adult" || !restrictedVenues.has(name);
}

const adultMark = /(?:^|[^\d])(?:18\s*\+|\+\s*18)(?!\d)|🔞/u;
const alcoholProgram = /(?<![а-яё])(?:винн(?:ый|ая|ое|ые|ого|ой|ому|ым|ую|ых|ыми|ом)|винодел[а-яё]*|вин[аоуе]?|сомелье|энолог[а-яё]*|алкогольн[а-яё]+|пив[оауе]|пивн[а-яё]+|пивовар[а-яё]*|сидр[а-яё]*|виски|шампанск[а-яё]+|игрист[а-яё]+|бурбон[а-яё]*|коньяк[а-яё]*|текил[а-яё]+|ром[ауе]?|джин[ауе]?|водк[а-яё]+|настойк[а-яё]+)(?![а-яё])/iu;

export function visibleOffers<T extends { venue: string; title: string; adult_only?: boolean }>(offers: T[], age?: AgePreference) {
  if (age === "adult") return offers;
  return offers.filter(offer => allowsVenue(offer.venue, age)
    && !offer.adult_only && !adultMark.test(offer.title) && !alcoholProgram.test(offer.title));
}
