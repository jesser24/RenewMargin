# Brief vidéo NotebookLM — RenewMargin

**Public** : responsables IT, développeurs, ingénieurs sécurité, étudiants et lecteurs non techniques. **Langue** : français. **Format** : vidéo explicative d'environ trois minutes, sous-titres français et démonstration à l'écran. Ne pas présenter le logiciel comme un outil de renouvellement réel, ni promettre une absence de panne.

## Sources à fournir à NotebookLM

- [README](../README.md)
- [Les calendriers et leurs hypothèses](calendriers.md)
- [Portefeuille](portfolio.md)
- [Scénario tardif](../examples/late.json), [scénario ajusté](../examples/adjusted.json)
- [Moteur Python](../renewmargin/model.py), [moteur navigateur](assets/engine.js)
- Capture ou enregistrement du simulateur `docs/index.html`.

## Déroulé proposé

| Chapitre | À montrer | Message essentiel |
|---|---|---|
| Le problème | Une connexion HTTPS et un calendrier de 64 jours | Le certificat prouve temporairement l'identité du serveur. S'il expire avant son remplacement, le client peut refuser la connexion. |
| Un départ trop tardif | Le préréglage « Départ tardif » : J+60, 5 échecs quotidiens | La première réussite survient à J+65 : un jour après l'expiration. La marge de −24 h échoue au seuil de 48 h. |
| Corriger le calendrier | Cliquer « Appliquer ce calendrier » ; J+43, marge +384 h | En avançant le premier essai, le même incident laisse 16 jours. Le gain est de 408 h, soit 17 jours. |
| Portefeuille | Plusieurs services et le stress commun de 8 échecs | Trier les calendriers à risque, comparer à l'alternative et exporter le rapport pour l'équipe. |
| Sous le capot | Formule M = 24D − (24S + FI + T) et terminal | Le moteur local est déterministe. Une marge d'au moins une heure et au moins le seuil choisi est requise. En CI, 0 valide et 1 refuse le calendrier. |
| Limites | Retour au simulateur | Ce modèle suppose un intervalle constant puis un succès ; il ne remplace ni l'inventaire réel, ni la surveillance d'expiration, ni le test de l'automatisation. |

Utiliser les libellés et les résultats affichés par l'application réelle. Ne pas inventer de chiffres d'incidents ni d'adoption. Les schémas produits par NotebookLM doivent conserver les jours, les heures et la distinction entre succès et déploiement.
