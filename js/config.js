/* config.js – připojení ke cloudu (Supabase). Veřejné údaje: URL projektu a anon (publishable) klíč.
 * Anon klíč smí být ve veřejném repu – data chrání Row Level Security v databázi (supabase/migrace/).
 * Service role klíč sem NIKDY nepatří. Prázdné url = appka funguje jen lokálně (bez účtů). */
window.CLOUD_CONFIG = {
  url: 'https://bryqofaojvqywhsctyjz.supabase.co',
  anonKey: 'sb_publishable_kBx1kxn9eSHZlJrr9tjJEA_1oNljUjs',   // publishable klíč (veřejný)
  emailDomain: 'vykresy.local',   // přihlášení jménem (staré účty): jmeno → jmeno@vykresy.local
  // Veřejná registrace s platbou (zápis 43). Zapnout až po migraci 20261217_04 a nastavení plateb
  // (postup v NAVOD.md → „Nasazení registrace s platbou“). Cena, platnost a doklad jsou v tabulce public.nastaveni.
  registrace: false,
  kontrolaPlatbySekund: 20,       // jak často appka sama kontroluje, jestli platba dorazila
};
