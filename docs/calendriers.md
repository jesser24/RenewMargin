# Comparer des calendriers de renouvellement

Depuis la racine du [projet](../README.md), exécutez les commandes ci-dessous. Sous PowerShell, remplacez `python3` par `py -3`.

## Déterminer le dernier jour possible

```sh
python3 -m renewmargin examples/late.json --plan
```

```text
Émission J+0 | Échéance J+64 00 h
Première tentative J+60 00 h | Échecs 5 | Intervalle 24 h
Succès J+65 00 h | Déploiement J+65 00 h
ÉCHEC | Marge -24 h (retard de 24 h) | Seuil 48 h
Validité minimale pour cette règle de départ — 67 jours
Dernier départ possible pour le nombre d’échecs prévu — J+57
Renouvellement réussi au plus tard — J+62 00 h
Mise en service au plus tard — J+62 00 h
Échecs tolérés à J+60 — 2
Intervalle maximal entre tentatives — 9 h
Durée maximale du déploiement — même un déploiement immédiat ne suffit pas
Temps à gagner pour réussir le contrôle — 72 h
```

Le plan fait varier un seul paramètre à la fois.

- **Quelle durée de validité faut-il au minimum ?** Un départ fixe à J+60 demande 60 jours avant le premier essai, puis 5 jours de nouvelles tentatives et 2 jours de marge. Le total est de **67 jours**. Avec la règle des deux tiers, le premier essai se déplace avec l’échéance. Le dernier tiers doit contenir au moins 7 jours entiers, ce qui donne **21 jours** de validité minimale.
- **Si cinq tentatives échouent**, quand faut-il commencer au plus tard ? Sur 64 jours, réservez 2 jours pour le seuil et 5 jours pour les nouvelles tentatives. Il reste 57 jours avant le premier essai. À J+57, le sixième essai réussit à J+62.
- **Si le premier essai reste à J+60**, combien de tentatives peuvent échouer ? Après déduction du seuil, il reste 48 heures pour les nouvelles tentatives. Deux échecs quotidiens sont donc acceptables. Le troisième ferait tomber la marge à 24 heures.
- **Si le départ à J+60 et les cinq échecs restent fixes**, quel intervalle choisir ? Répartissez les 48 heures disponibles entre les cinq intervalles. Avec des heures entières, le maximum est de **9 h**. Il reste alors 51 h de marge. À 10 h entre essais, la marge tombe à 46 h.
- **Si le renouvellement réussit à J+65**, un déploiement immédiat suffit-il ? Le certificat a expiré depuis 24 h. Pour conserver 48 h de marge, il faut avancer la mise en service de **72 h**, jusqu’à J+62. Réduire uniquement le délai de déploiement ne suffit donc pas.

Avec `--plan --json`, l’objet `plan` fournit les limites suivantes.

| Champ | Interprétation |
| --- | --- |
| `latest_start_day` | Dernier jour entier possible pour la première tentative |
| `latest_success_hour` | Dernière heure possible pour réussir le renouvellement en réservant le délai de déploiement |
| `latest_deployment_hour` | Dernière heure possible pour terminer la mise en service en conservant la marge exigée |
| `max_failures` | Nombre maximal d’échecs avant le premier succès |
| `max_interval_hours` | Intervalle maximal en heures entières entre deux tentatives |
| `max_deployment_hours` | Durée totale maximale entre le succès et la mise en service |
| `shortfall_hours` | Nombre d’heures à gagner pour réussir le contrôle, ou zéro si le scénario passe |
| `min_validity_days` | Durée minimale de validité en jours entiers pour conserver la même règle de départ et respecter le seuil |

Les heures limites se comptent depuis l’émission et sont incluses. Une heure limite de `0` désigne J+0 à 00 h. La valeur `null` indique que le délai est impossible à respecter même en commençant dès l’émission. Si le seuil vaut zéro, le calcul réserve une heure pour que le déploiement précède l’échéance.

La limite de mise en service dépend uniquement de la validité et de la marge exigée. Avec une validité de 3 jours et un seuil de 48 h, elle tombe à J+1. Si le déploiement prend 48 h, il faudrait réussir le renouvellement avant l’émission. Le rapport indique alors `latest_success_hour` à `null` et `latest_deployment_hour` à `24`. Pour le départ, les échecs et la durée du déploiement, `0` reste réalisable et `null` indique qu’aucune valeur du paramètre ne suffit.

L’intervalle doit durer au moins une heure. Si `scenario.failures` vaut zéro, la première tentative réussit et `max_interval_hours` vaut `null` car aucun intervalle ne s’écoule. Avec un ou plusieurs échecs, `null` signifie que même des tentatives espacées d’une seule heure ne suffisent pas.

Pour distinguer le retard de la marge manquante, exécutez `python3 -m renewmargin examples/below.json --plan`. Le certificat est encore valide pendant 47 heures. Le déploiement dure 49 heures alors que le maximum est de 48 heures. Il faut donc gagner **1 heure** même si le retard à l’expiration est nul.

L’option `--plan` ne change ni le fichier ni le code de sortie. Avec `--compare --plan`, chaque calendrier a son propre plan. En JSON, lisez `plan` pour le départ du fichier et `two_thirds.plan` pour le départ aux deux tiers. Sur `late.json`, les cinq échecs laissent au maximum 9 h entre essais à J+60 et 91 h à J+43. Le code reste **1** car le fichier prévoit un intervalle de 24 h à J+60.

## Repérer la dernière tentative qui aurait suffi

```sh
python3 -m renewmargin examples/late.json --attempts
```

```text
Émission J+0 | Échéance J+64 00 h
Première tentative J+60 00 h | Échecs 5 | Intervalle 24 h
Succès J+65 00 h | Déploiement J+65 00 h
ÉCHEC | Marge -24 h (retard de 24 h) | Seuil 48 h
Essai | Heure | Résultat simulé | Marge si succès | Contrôle si succès
1 | J+60 00 h | échec | +96 h | accepté
2 | J+61 00 h | échec | +72 h | accepté
3 | J+62 00 h | échec | +48 h | accepté
4 | J+63 00 h | échec | +24 h | refusé
5 | J+64 00 h | échec | +0 h | refusé
6 | J+65 00 h | succès | -24 h | refusé
```

La troisième tentative échoue à J+62. Si elle avait réussi, le déploiement immédiat aurait laissé exactement les 48 heures exigées. À J+63, même un succès n’aurait laissé que 24 heures. Le sixième essai réussit à J+65 et le calendrier est refusé avec le code **1**.

La colonne « Résultat simulé » décrit ce qui arrive dans le scénario. Les deux dernières colonnes indiquent ce qui se passerait si le renouvellement réussissait à cette tentative, en conservant le délai de déploiement du fichier. Pour les longues séries, la commande affiche les trois premiers et les trois derniers essais, ainsi que les deux essais de part et d’autre du seuil lorsque celui-ci est franchi. Elle indique les lignes omises et affiche au plus huit essais par calendrier.

Avec `--attempts --json`, le tableau `attempts` contient le numéro à partir de 1 (`number`), l’heure depuis l’émission (`hour`), le succès simulé (`succeeded`), la marge après déploiement si cet essai réussissait (`margin_if_success_hours`) et le verdict correspondant (`would_pass`). Le champ `omitted_attempts` compte les essais omis. Avec `--compare`, le calendrier alternatif dispose de son propre tableau dans `two_thirds`. Avec `--also-days`, chaque durée dispose de ses propres résultats.

## Rejouer le même incident sur plusieurs durées

Le fichier [control.json](../examples/control.json) décrit une validité de 90 jours avec cinq échecs quotidiens et un seuil de 48 heures. Pour vérifier ce qui se passerait avec 64 et 45 jours, conservez ce fichier et lancez la commande suivante.

```sh
python3 -m renewmargin examples/control.json --also-days 64,45 --compare
```

| Validité | Marge en partant à J+60 | Départ aux deux tiers | Marge aux deux tiers |
| --- | ---: | ---: | ---: |
| 90 jours | +600 h | J+60 | +600 h |
| 64 jours | −24 h | J+43 | +384 h |
| 45 jours | −480 h | J+30 | +240 h |

La commande renvoie **1** car seul le calendrier de 90 jours passe à J+60. Pour 45 jours de validité, le premier essai à J+60 survient déjà après l’échéance. Le simulateur continue jusqu’à J+65 pour mesurer le retard. Pour valider la règle des deux tiers sur les trois durées, partez du scénario corrigé de 64 jours.

```sh
python3 -m renewmargin examples/adjusted.json --also-days 90,45 --json
```

Cette commande renvoie **0**. Avec `--also-days`, le JSON contient un booléen global `passed` et un tableau `results`. La première durée vient du fichier sauf si vous la remplacez avec `--validity-days`. Les autres durées suivent dans l’ordre saisi. Chaque entrée reprend le format habituel, y compris les résultats de `--compare` ou de `--plan` si demandés. Seuls les verdicts du calendrier principal déterminent le code de sortie.

Utilisez des entiers strictement positifs de 18 chiffres au plus. Indiquez `--validity-days` une seule fois. Vous pouvez répéter `--also-days` ou séparer ses valeurs par des virgules sans espaces. Si une durée apparaît deux fois dans les durées testées, la commande renvoie **2** sans rapport partiel.

Le message indique la position de la durée à corriger. Le décompte commence à 1 et continue d’une option `--also-days` à l’autre, sans inclure la première durée testée. Pour `control.json` avec `--also-days 64,45 --also-days 30,064`, la position 4 répète les 64 jours de la position 1. Retirez `,064` pour poursuivre avec les trois durées distinctes.

Pour conserver ces résultats, consultez le [guide des rapports](rapports.md).

### Ajouter une plage de validités

Écrivez `65..68` pour tester 65, 66, 67 et 68 jours, dans cet ordre. Vous pouvez mélanger des valeurs isolées et des plages. Avec le scénario de 64 jours, la commande suivante teste 64, 45, 65, 66, 67, 68 puis 90 jours.

```sh
python3 -m renewmargin examples/late.json --also-days 45,65..68 --also-days 90 --json
```

Chaque borne doit être un entier positif de 18 chiffres au plus. Une plage peut contenir un seul jour, comme `67..67`. Les plages décroissantes sont refusées. Pour limiter la taille des rapports, toutes les plages réunies peuvent ajouter au maximum **366 durées** par commande. Les valeurs isolées ne consomment pas ce quota.

Le numéro affiché dans un diagnostic compte les jours après développement des plages. Avec `--also-days 65..67,67..69`, la position 4 répète le jour 67. Utilisez `65..69` pour éviter ce chevauchement. Si vous testez déjà 64 jours via le fichier, commencez la plage à 65 pour ne pas inclure 64 deux fois. Une erreur renvoie **2** avant la création du rapport.
