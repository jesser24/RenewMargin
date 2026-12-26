# Portefeuille de certificats TLS

[Retour au README](../README.md)

Le moteur évalue chaque calendrier individuellement, puis fournit un inventaire ordonné du plus risqué au moins risqué. Il ne contacte aucun service réel : les noms sont des libellés, pas des adresses à scanner.

## Utilisation

```console
python -m renewmargin.portfolio examples/portfolio.json --stress 8
python -m renewmargin.portfolio examples/portfolio.json --stress 8 --format csv
```

Le format d'entrée est un objet `services` contenant 1 à 100 objets, avec un nom unique et un scénario répondant au [schéma existant](scenario.schema.json). Voir l'[exemple](../examples/portfolio.json). L'entrée JSON UTF-8 est limitée à 64 Kio.

Le scénario déclaré est comparé au même scénario dont le premier essai est prévu aux deux tiers de la durée. L'option `--stress N` ajoute un scénario qui impose exactement N échecs consécutifs (0 à 100), avant la première réussite. Le verdict exige la réussite du calendrier déclaré et, si demandé, du stress. Les services qui échouent sont classés en premier, puis par marge minimale des deux scénarios et nom.

Le rapport JSON conserve chaque résultat, les limites du calendrier et l'alternative. Le CSV fournit une vue synthétique et protège les libellés commençant par un préfixe de formule de tableur.

Codes de sortie : 0 tous conformes, 1 au moins un service à risque, 2 entrée invalide, 3 erreur de sortie. Un succès à l'heure exacte d'expiration est insuffisant, même avec un seuil nul.

Le [simulateur navigateur](index.html) propose les mêmes calculs, avec ajout, import et export des services, options de stress et affichage interactif. Les plages de saisie de l'interface sont volontairement limitées à des scénarios usuels. Les services et le thème sont conservés localement sur le navigateur ; aucun certificat ni secret n'est demandé.

Pour comparer les moteurs sur les cas spécifiés et reproductibles :

```console
python tools/check_web_parity.py
```

Node.js est uniquement nécessaire pour ce test de parité. Python et JavaScript sont indépendants à l'exécution.
