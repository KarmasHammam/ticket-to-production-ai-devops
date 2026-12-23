# Résilience de l'agent IA

| Panne | Réaction |
|---|---|
| Modèle lent ou en erreur temporaire | 3 essais, délai croissant, respect de `Retry-After` |
| Modèle indisponible | Le circuit s'ouvre après 3 échecs : plus aucun appel pendant 30 s, puis une seule sonde |
| Analyse impossible | Rien n'est déployé. Le ticket est repris au cycle suivant, et l'auteur est prévenu après 4 échecs |
| Arrêt de l'agent | L'empreinte d'un ticket n'est enregistrée qu'après son analyse : il est donc relu au redémarrage |
| Réponse perdue au lancement de Deploy | L'historique des runs est relu avant tout nouveau lancement |
| Réponse perdue à la publication | Les commentaires sont relus avant toute nouvelle publication |
| Plateforme pleine | File d'attente dans l'ordre d'arrivée, reprise automatique |

Les erreurs d'authentification ne sont pas réessayées. Aucun contenu de ticket ni secret
n'est écrit dans le journal. L'état du circuit, le nombre d'appels et les tokens le sont.

Les essais de panne sont simulés dans `tests/`. Aucune panne réelle du modèle n'est revendiquée.
