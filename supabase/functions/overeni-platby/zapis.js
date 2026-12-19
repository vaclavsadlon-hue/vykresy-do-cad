// Zápis výsledků párování do Supabase přes PostgREST (zápis 44). Bez Deno API – databáze a e-mail se předávají
// zvenku, takže se stejný kód testuje v prohlížeči proti simulované DB (nastroje/test_overeni_platby.js).
import { hledaneVs, podobyVs, vyhodnot, zTransakceCs } from './parovani.js';

const inList = (xs) => `(${xs.map((x) => `"${String(x).replace(/["\\,()]/g, '')}"`).join(',')})`;

/**
 * @param {unknown[]} surove  transakce ve tvaru Premium Accounts API ČS
 * @param {{db: (cesta: string, init?: RequestInit) => Promise<{ok: boolean, status: number, data: any, text: string}>,
 *          mail?: (radek: object) => Promise<void>, cena?: number, zCronu?: boolean, log?: (...a: any[]) => void,
 *          ted?: () => string}} o
 */
export async function zpracuj(surove, o) {
  const { db, mail = async () => {}, cena = 500, zCronu = false, log = () => {}, ted = () => new Date().toISOString() } = o;
  const transakce = surove.map(zTransakceCs).filter((t) => t && t.prichozi && t.zauctovano);
  if (!transakce.length) return { zpracovano: 0, vysledky: [] };

  const vs = hledaneVs(transakce).flatMap(podobyVs);
  const ids = transakce.map((t) => t.bankovni_id).filter(Boolean);
  const prazdne = { ok: true, status: 200, data: [], text: '' };
  const [pl, uz1, uz2] = await Promise.all([
    vs.length ? db(`platby?select=id,vs,castka,mena,stav,zdroj_overeni,bankovni_id&vs=in.${inList(vs)}`) : prazdne,
    ids.length ? db(`platby?select=bankovni_id&bankovni_id=in.${inList(ids)}`) : prazdne,
    ids.length ? db(`platby_kontrola?select=bankovni_id&bankovni_id=in.${inList(ids)}`) : prazdne,
  ]);
  if (!pl.ok || !uz1.ok) throw new Error(`čtení platby: ${pl.ok ? '' : pl.text} ${uz1.ok ? '' : uz1.text}`);
  if (!uz2.ok) log('platby_kontrola nejde číst (chybí tabulka?):', uz2.status, String(uz2.text).slice(0, 200));
  const zpracovane = [...(uz1.data ?? []), ...(uz2.ok ? uz2.data ?? [] : [])].map((r) => r.bankovni_id);

  const kontrola = async (platbaId, duvod, t, detail = '') => {
    const radek = {
      bankovni_id: t.bankovni_id || null, platba_id: platbaId, duvod,
      castka: t.castka, mena: t.mena, vs: t.vs || t.vs_ze_zpravy || null, datum: t.datum || null,
      data: { platce: t.platce, ucet_platce: t.ucet_platce, zprava: t.zprava, detail: String(detail).slice(0, 500) },
    };
    const ins = await db('platby_kontrola?on_conflict=bankovni_id,duvod', {
      method: 'POST', headers: { Prefer: 'resolution=ignore-duplicates,return=representation' }, body: JSON.stringify(radek),
    });
    const novy = ins.ok && Array.isArray(ins.data) && ins.data.length > 0;
    if (!ins.ok) log('platby_kontrola:', ins.status, String(ins.text).slice(0, 300));
    // když tabulka chybí, aspoň e-mail – ale jen z webhooku (cron by stejnou platbu hlásil při každém běhu)
    if (novy || (!ins.ok && !zCronu)) await mail(radek);
    return novy;
  };

  const rozhodnuti = vyhodnot(transakce, pl.data ?? [], zpracovane, { cena });
  const vysledky = [];
  for (const r of rozhodnuti) {
    const id = r.t.bankovni_id;
    if (r.akce === 'zaplaceno') {
      // podmínka stav=ceka a bankovni_id is null: souběžný webhook a cron nezapíšou dvakrát
      const u = await db(`platby?id=eq.${encodeURIComponent(r.platba_id)}&stav=eq.ceka&bankovni_id=is.null`, {
        method: 'PATCH', headers: { Prefer: 'return=representation' },
        body: JSON.stringify({ stav: 'zaplaceno', zaplaceno_at: ted(), zdroj_overeni: 'banka', bankovni_id: id }),
      });
      if (u.ok && Array.isArray(u.data) && u.data.length === 1) {
        vysledky.push({ bankovni_id: id, akce: 'zaplaceno', duvod: r.duvod, platba_id: r.platba_id });
        if (r.duvod) await kontrola(r.platba_id, r.duvod, r.t);      // přeplatek / VS jen ve zprávě
      } else if (u.status === 409) {                                 // unikátní bankovni_id už u jiné platby
        vysledky.push({ bankovni_id: id, akce: 'duplicitni', duvod: 'bankovni_id_uz_existuje', platba_id: r.platba_id });
      } else if (u.ok) {                                             // mezitím zaplaceno jinou cestou (ručně, souběh)
        const uz = await db(`platby?select=id&bankovni_id=eq.${encodeURIComponent(id)}`);
        if (uz.ok && Array.isArray(uz.data) && uz.data.length) {     // tutéž transakci právě zapsal souběžný běh
          vysledky.push({ bankovni_id: id, akce: 'duplicitni', duvod: 'zapsano_soubezne', platba_id: r.platba_id });
          continue;
        }
        await kontrola(r.platba_id, 'platba_mezitim_zmenena', r.t);
        vysledky.push({ bankovni_id: id, akce: 'kontrola', duvod: 'platba_mezitim_zmenena', platba_id: r.platba_id });
      } else {
        await kontrola(r.platba_id, 'zapis_selhal', r.t, u.text);
        vysledky.push({ bankovni_id: id, akce: 'kontrola', duvod: 'zapis_selhal', platba_id: r.platba_id });
      }
    } else if (r.akce === 'kontrola') {
      await kontrola(r.platba_id, r.duvod, r.t);
      vysledky.push({ bankovni_id: id, akce: 'kontrola', duvod: r.duvod, platba_id: r.platba_id });
    } else if (r.akce === 'duplicitni') {
      vysledky.push({ bankovni_id: id, akce: 'duplicitni', duvod: r.duvod, platba_id: null });
    }
  }
  return { zpracovano: transakce.length, vysledky };
}
