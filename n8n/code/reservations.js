// Nœud Code du workflow n8n « Réservations Léa »
const body = $('Webhook').first().json.body;
const CAPACITE = 100;
const tel = t => String(t || '').replace(/\D/g, '').replace(/^0/, '');
const lignes = $input.all().map(i => i.json);
const memeSoir = lignes
  .filter(r => String(r.date || '').slice(0, 10) === body.date)
  .filter(r => String(r.statut || '').toLowerCase() !== 'annulé');
const doublon = memeSoir.some(r =>
  String(r.heure || '') === String(body.heure || '') &&
  tel(r.telephone) === tel(body.telephone) &&
  Number(r.personnes) === Number(body.personnes));
const dejaReserves = memeSoir.reduce((s, r) => s + (Number(r.personnes) || 0), 0);
const demandes = Number(body.personnes) || 0;
return [{ json: {
  body, doublon,
  deja_reserves: dejaReserves,
  places_restantes: Math.max(CAPACITE - dejaReserves, 0),
  complet: !doublon && dejaReserves + demandes > CAPACITE
} }];
