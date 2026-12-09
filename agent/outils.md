# Outils de l'agent

Deux outils de type webhook (POST vers n8n) et deux outils système d'ElevenLabs.

Chaque webhook envoie l'en-tête `X-Lea-Key` avec une clé secrète, stockée comme secret dans ElevenLabs et comme identifiant « Header Auth » dans n8n. Sans la bonne clé, n8n répond 403.

## `verifier_date`

Appelé dès que le client donne une date, pour une réservation comme pour une simple question.

| Paramètre | Type | Exemple |
|---|---|---|
| `date` | texte, AAAA-MM-JJ | `2026-12-19` |

Réponse :

```json
{
  "date": "2026-12-13",
  "jour": "dimanche",
  "libelle": "dimanche 13 décembre 2026",
  "ouvert": false,
  "date_passee": false,
  "jour_ouvert_precedent": "samedi 12 décembre 2026",
  "jour_ouvert_suivant": "mardi 15 décembre 2026"
}
```

Le code ([`n8n/code/verifier_date.js`](../n8n/code/verifier_date.js)) calcule les jours fériés français, dont Pâques par l'algorithme de Meeus, ouvre la veille des fériés et les soirées spéciales, et cherche les jours ouverts les plus proches.

## `enregistrer_reservation`

Appelé une seule fois par réservation, juste après la confirmation du récapitulatif.

| Paramètre | Type | Exemple |
|---|---|---|
| `date` | texte, AAAA-MM-JJ | `2026-12-19` |
| `heure` | texte | `20:30` |
| `personnes` | nombre | `4` |
| `nom` | texte | `Martin` |
| `telephone` | texte, 10 chiffres | `0611000001` |
| `menu` | liste : `classique`, `Noel`, `à choisir`, `carte` | `carte` |
| `allergies` | texte | `1 personne sans gluten` |
| `remarques` | texte | `À rappeler par la responsable : annulation` |

La valeur `carte` a été ajoutée après un bug : sans elle, le modèle devait choisir dans une liste fermée et inscrivait « classique » pour une table à la carte.

Réponses de n8n ([`n8n/code/reservations.js`](../n8n/code/reservations.js)) :

- `{"statut": "ok"}` : ligne ajoutée.
- `"doublon": true` : même date, heure, téléphone et nombre de personnes déjà enregistrés, rien n'est ajouté.
- `"complet": true` avec `places_restantes` : plus de 100 couverts ce soir-là.

## Outils système

- **Transférer vers un numéro** : annulation, demande de la responsable, groupe avec menu, privatisation, réclamation.
- **Terminer la conversation** : Léa raccroche quand le client a fini.
