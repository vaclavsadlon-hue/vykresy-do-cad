/* config.js – připojení ke cloudu (Supabase). Veřejné údaje: URL projektu a anon (publishable) klíč.
 * Anon klíč smí být ve veřejném repu – data chrání Row Level Security v databázi (supabase/migrace/).
 * Service role klíč sem NIKDY nepatří. Prázdné url = appka funguje jen lokálně (bez účtů). */
window.CLOUD_CONFIG = {
  url: 'https://bryqofaojvqywhsctyjz.supabase.co',
  anonKey: 'sb_publishable_kBx1kxn9eSHZlJrr9tjJEA_1oNljUjs',   // publishable klíč (veřejný)
  emailDomain: 'vykresy.local',   // přihlášení jménem: jmeno → jmeno@vykresy.local (e-maily se neposílají)
};
