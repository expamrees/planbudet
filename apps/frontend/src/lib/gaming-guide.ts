/** Public offers recorded in research-gta6-spb-20261124.json; these are not live booking slots. */
export const gamingCheckedAt = "2026-11-24" as const;

export type GamingPlaceStatus = "listed" | "testing";
export type GamingPlatform = "PS5" | "unknown";

export type GamingPlace = {
  id: string;
  operator: string;
  name: string;
  address: string;
  area?: string;
  price: string;
  priceUnitStatement: string;
  platform: GamingPlatform;
  sourceUrl: string;
  addressUrl: string;
  status: GamingPlaceStatus;
  checkedAt: typeof gamingCheckedAt;
  note: string;
  limitations: readonly string[];
};

export type GamingEvent = {
  id: string;
  operator: string;
  name: string;
  address: string;
  startsAt: string;
  endsAt: string;
  price: string;
  priceUnitStatement: string;
  platform: GamingPlatform;
  sourceUrl: string;
  addressUrl: string;
  status: "listed";
  checkedAt: typeof gamingCheckedAt;
  ageRestriction: 18;
  note: string;
  limitations: readonly string[];
};

const igralnyaOffer = {
  operator: "Игральня",
  price: "От 240 ₽/ч с человека",
  priceUnitStatement: "Общий тариф сети. Итоговую стоимость игры в GTA VI нужно уточнить.",
  platform: "PS5",
  sourceUrl: "https://igralnya.com/",
  status: "listed",
  checkedAt: gamingCheckedAt,
  note: "На главной сайта GTA VI заявлена во всех филиалах.",
  limitations: [
    "Уточните комнату с PS5 и GTA VI: оборудование в комнатах различается.",
    "Минимальная оплата, свободное время и возможность сохранять игру не подтверждены.",
  ],
} as const;

const vrpassOffer = {
  operator: "VRPASS",
  price: "Стоимость уточняется",
  priceUnitStatement: "Отдельный тариф GTA VI не опубликован в проверенных материалах; цены VR к игре не относятся.",
  platform: "PS5",
  sourceUrl: "https://vrpass.team/addresses",
  status: "listed",
  checkedAt: gamingCheckedAt,
  note: "В официальном списке филиалов здесь указаны PS5 и GTA 6.",
  limitations: [
    "Уточните тариф PS5 и можно ли прийти только ради GTA VI, без VR-программы.",
    "Количество консолей и свободное время не подтверждены.",
  ],
} as const;

const mirVrOffer = {
  operator: "MIR VR",
  price: "950 ₽ в будни · 1 300 ₽ в выходные",
  priceUnitStatement: "За 60 минут по странице GTA VI. Расчёт для компании и возможные доплаты уточняются.",
  platform: "PS5",
  sourceUrl: "https://mir-vr.com/gta6-spb",
  addressUrl: "https://mir-vr.com/vr-kluby",
  status: "listed",
  checkedAt: gamingCheckedAt,
  note: "Этот филиал указан на официальной странице GTA VI на PS5.",
  limitations: [
    "Уточните итоговую цену, число консолей и возможность сохранять игру.",
    "Свободное время не подтверждено.",
  ],
} as const;

export const gamingPlaces: readonly GamingPlace[] = [
  {
    ...igralnyaOffer,
    id: "igralnya-kamennoostrovskiy",
    name: "Игральня — Каменноостровский",
    address: "Каменноостровский проспект, 10Б",
    addressUrl: "https://igralnya.com/kamennoostrovskiy10b",
  },
  {
    ...igralnyaOffer,
    id: "igralnya-krupskoy",
    name: "Игральня — Крупской",
    address: "Улица Крупской, 8",
    addressUrl: "https://igralnya.com/krupskoy8",
  },
  {
    ...igralnyaOffer,
    id: "igralnya-chernyshevskogo",
    name: "Игральня — Чернышевского",
    address: "Проспект Чернышевского, 17А / Кирочная улица, 26",
    addressUrl: "https://igralnya.com/chernyshevskogo17",
    limitations: [
      ...igralnyaOffer.limitations,
      "В карточке встречаются 17 и 17А; в контактах указан адрес 17А / Кирочная, 26. Уточните вход.",
    ],
  },
  {
    ...igralnyaOffer,
    id: "igralnya-gorohovaya",
    name: "Игральня — Гороховая",
    address: "Гороховая улица, 23",
    addressUrl: "https://igralnya.com/gorohovaya23",
  },
  {
    ...igralnyaOffer,
    id: "igralnya-moskovskiy",
    name: "Игральня — Московский",
    address: "Московский проспект, 139А",
    addressUrl: "https://igralnya.com/moskovskiy139a",
  },
  {
    ...vrpassOffer,
    id: "vrpass-grand-canyon",
    name: "VRPASS — Гранд Каньон",
    address: "Проспект Энгельса, 154",
    addressUrl: "https://vrpass.team/vrpass-tcz",
  },
  {
    ...vrpassOffer,
    id: "vrpass-piterland",
    name: "VRPASS — Питерлэнд",
    address: "Приморский проспект, 72",
    addressUrl: "https://vrpass.team/trk-piterland",
  },
  {
    ...vrpassOffer,
    id: "vrpass-galereya",
    name: "VRPASS — Галерея",
    address: "Лиговский проспект, 30",
    addressUrl: "https://vrpass.team/trk-galereya",
  },
  {
    ...mirVrOffer,
    id: "mir-vr-leto",
    name: "MIR VR — Лето",
    address: "Пулковское шоссе, 25",
  },
  {
    ...mirVrOffer,
    id: "mir-vr-okhta-mall",
    name: "MIR VR — Охта Молл",
    address: "Брантовская дорога, 3",
  },
  {
    ...mirVrOffer,
    id: "mir-vr-valo",
    name: "MIR VR — Бухарестская / VALO",
    address: "Улица Салова, 61",
  },
  {
    ...mirVrOffer,
    id: "mir-vr-rodeo-drive",
    name: "MIR VR — Родео Драйв",
    address: "Проспект Культуры, 1",
  },
  {
    ...mirVrOffer,
    id: "mir-vr-pearl-plaza",
    name: "MIR VR — Жемчужная плаза",
    address: "Петергофское шоссе, 51А",
  },
  {
    id: "repa",
    operator: "RЁ / REPA",
    name: "RЁ / REPA — игровое пространство",
    address: "Улица Радищева, 5–7",
    price: "2,5 ₽/мин · стопчек 1 200 ₽",
    priceUnitStatement: "Поминутая оплата по объявлению площадки. Действующий тариф уточняйте при записи.",
    platform: "unknown",
    sourceUrl: "https://t.me/repa_verse/868",
    addressUrl: "https://t.me/repa_verse/870",
    status: "testing",
    checkedAt: gamingCheckedAt,
    note: "21 ноября объявлены восемь сетапов с GTA VI. 23 ноября площадка сообщила о продолжении альфа-теста и ремонте интернета.",
    limitations: [
      "Перед визитом уточните доступность игровых мест и действующие условия.",
      "Если хотите продолжить прохождение позже, спросите о сохранениях при записи.",
    ],
  },
];

export const gamingEvents: readonly GamingEvent[] = [
  {
    id: "vpiska-black-friday-gta-2026-11-28",
    operator: "ВПИСКА / Танцплощадка",
    name: "ВПИСКА BLACK FRIDAY × GTA VI",
    address: "Конюшенная, 2Ж",
    startsAt: "2026-11-28T23:00:00+03:00",
    endsAt: "2026-11-29T06:00:00+03:00",
    price: "По билету на вечеринку",
    priceUnitStatement: "Отдельная цена игрового доступа не установлена. Бар включён в билет.",
    platform: "PS5",
    sourceUrl: "https://vpiska.party/events/28-11-26",
    addressUrl: "https://vpiska.party/events/28-11-26",
    status: "listed",
    checkedAt: gamingCheckedAt,
    ageRestriction: 18,
    note: "Организатор обещает PS5 с GTA VI на вечеринке 28 ноября.",
    limitations: [
      "Билет на вечеринку не гарантирует отдельную игровую сессию.",
      "Количество приставок, очередь и лимит игры нужно уточнить.",
    ],
  },
];
