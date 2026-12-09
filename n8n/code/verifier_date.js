// Nœud Code du workflow n8n « Vérifier date Léa »
const input = $input.first().json.body || {};
const date = String(input.date || '').trim();
if (!/^\d{4}-\d{2}-\d{2}$/.test(date)) {
  return [{ json: { erreur: "Format de date invalide, utilise AAAA-MM-JJ" } }];
}
const JOURS = ['dimanche','lundi','mardi','mercredi','jeudi','vendredi','samedi'];
const MOIS = ['janvier','février','mars','avril','mai','juin','juillet','août','septembre','octobre','novembre','décembre'];
const OUVERTURES_SPECIALES = ['2026-12-20','2026-12-21','2026-12-27','2026-12-28'];
const toDate = s => { const [y,m,j] = s.split('-').map(Number); return new Date(Date.UTC(y, m-1, j)); };
const iso = x => x.toISOString().slice(0,10);
const addDays = (x,n) => new Date(x.getTime() + n*86400000);
const libelle = x => `${JOURS[x.getUTCDay()]} ${x.getUTCDate()} ${MOIS[x.getUTCMonth()]} ${x.getUTCFullYear()}`;
function paques(y) {
  const a=y%19, b=Math.floor(y/100), c=y%100, d=Math.floor(b/4), e=b%4, f=Math.floor((b+8)/25), g=Math.floor((b-f+1)/3);
  const h=(19*a+b-d-g+15)%30, i=Math.floor(c/4), k=c%4, l=(32+2*e+2*i-h-k)%7, m=Math.floor((a+11*h+22*l)/451);
  const mois=Math.floor((h+l-7*m+114)/31), jour=((h+l-7*m+114)%31)+1;
  return new Date(Date.UTC(y, mois-1, jour));
}
function feries(y) {
  const p = paques(y);
  return [`${y}-01-01`,`${y}-05-01`,`${y}-05-08`,`${y}-07-14`,`${y}-08-15`,`${y}-11-01`,`${y}-11-11`,`${y}-12-25`,
          iso(addDays(p,1)), iso(addDays(p,39)), iso(addDays(p,50))];
}
function estOuvert(x) {
  const j = x.getUTCDay();
  if (j >= 2 && j <= 6) return true;
  if (OUVERTURES_SPECIALES.includes(iso(x))) return true;
  const demain = iso(addDays(x,1));
  return feries(x.getUTCFullYear()).concat(feries(x.getUTCFullYear()+1)).includes(demain);
}
const d = toDate(date);
const ouvert = estOuvert(d);
let suivant = addDays(d,1); while (!estOuvert(suivant)) suivant = addDays(suivant,1);
let precedent = addDays(d,-1); while (!estOuvert(precedent)) precedent = addDays(precedent,-1);
const aujourdhui = toDate(new Date().toLocaleDateString('en-CA', { timeZone: 'Europe/Paris' }));
return [{ json: {
  date, jour: JOURS[d.getUTCDay()], libelle: libelle(d), ouvert, date_passee: d < aujourdhui,
  jour_ouvert_precedent: libelle(precedent), jour_ouvert_suivant: libelle(suivant)
} }];
