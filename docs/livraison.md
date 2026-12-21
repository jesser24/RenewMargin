# Vérifier et transporter RenewMargin

Depuis la racine du [projet](../README.md), exécutez les commandes ci-dessous. Sous PowerShell, remplacez `python3` par `py -3`.

## Vérifier une livraison en intégration continue

Lancez le [contrôle de livraison](../tools/check_release.py) avec la bibliothèque standard de Python.

```sh
python3 -I -S tools/check_release.py
```

Sous PowerShell, utilisez `py -3 -I -S tools/check_release.py`. Le script exécute les tests et construit une archive portable dans un répertoire temporaire. Il laisse le dossier `dist` intact.

Pour chacun des huit exemples du README, le script vérifie la sortie texte par défaut puis le rapport détaillé obtenu avec `--json --compare --plan --attempts`. Il vérifie la marge signée, le verdict et le code de retour attendus ou, pour une entrée invalide, le diagnostic. Il exécute chaque commande deux fois avec le module et deux fois avec l’archive. Les deux flux doivent être identiques à l’octet près et le code de retour doit rester le même. Les fichiers JSON supplémentaires dans `examples/` restent en dehors de ce contrôle.

Pour les sept entrées valides, le contrôle compare aussi le JSON à des valeurs de référence indépendantes du simulateur. Par exemple, `late.json` doit donner une marge de +384 h aux deux tiers et un gain de 408 h. Le plan initial indique un intervalle maximal de 9 h et 72 h à gagner. Le plan aux deux tiers indique un intervalle maximal de 91 h et aucune heure à gagner. Quand la première tentative réussit, le champ `max_interval_hours` doit être présent et valoir `null` dans les deux plans.

Le contrôle vérifie les deux heures limites dans chaque plan. Avec `below.json`, le renouvellement doit réussir au plus tard 1 439 h après l’émission et le déploiement doit se terminer au plus tard à 1 488 h. Changer le jour de la première tentative laisse ces deux limites inchangées.

Le contrôle limite les imports des sous-processus de simulation au projet et à la bibliothèque standard. Il garde le mode de recherche sécurisé de Python actif et ignore les chemins de modules externes. Le chemin du dépôt doit pouvoir tenir dans une seule entrée de `PYTHONPATH`. Évitez les deux-points dans les noms de dossiers sous Linux et macOS et les points-virgules sous Windows.

Les tests rejouent aussi les huit exemples avec le module et l’archive sous surveillance des événements Python `socket.*`. Ils vérifient dans les mêmes conditions que la comparaison détaillée de `late.json` donne un rapport identique à l’écran et dans un fichier créé avec `--output`. Une tentative détectée fait échouer le test, même si le programme intercepte l’erreur. Cette vérification couvre les appels signalés par Python. Le système d’exploitation peut appliquer des restrictions réseau supplémentaires.

Les tests comparent aussi `--failures` avec une copie temporaire où seul le nombre d’échecs change. Ils vérifient le code de sortie et le contenu du rapport détaillé ou du bilan sur trois durées. Seul l’objet `failure_override`, qui conserve la valeur initiale et la valeur simulée, distingue les deux rapports JSON.

Un contrôle réussi renvoie le code **0** et écrit un objet JSON sur la sortie standard. Le champ `tests` contient le nombre de tests exécutés et `tests_by_module` donne leur répartition par module. Lisez séparément les trois compteurs suivants.

| Champ | Valeur attendue | Ce que le script vérifie |
|---|---:|---|
| `examples` | 8 | Scénarios de référence, y compris l’entrée invalide |
| `comparisons` | 43 | Huit scénarios dans les deux formats et cinq bilans simulés, sur fichier puis avec `--stdin`, et un export du schéma |
| `repeat_checks` | 86 | Résultat inchangé à la seconde exécution de chacune des 43 commandes avec le module puis avec l’archive |

Chaque module de la liste `REQUIRED_MODULES` doit avoir exécuté au moins un test. Le contrôle refuse les tests ignorés, les échecs attendus et les totaux incohérents. Par exemple, si le message signale `No tests ran in: test_model`, vérifiez que `tests/test_model.py` est présent et contient des tests reconnus par `unittest`. Des tests supplémentaires dans un autre fichier ne compensent pas un module manquant. Les scénarios qui doivent être refusés font l’objet de tests ordinaires qui vérifient explicitement le code de refus.

Un échec renvoie **1** avec `ok` à `false` et une indication dans `error`. Les journaux des tests vont sur la sortie d’erreur. Pour conserver le résultat dans un pipeline, redirigez uniquement la sortie standard et laissez le pipeline vérifier le code de retour.

Le contrôle refuse les champs JSON répétés, y compris dans les plans et les compteurs de tests. En cas de dépassement de délai, le résumé indique l’étape concernée et le délai en secondes. Les erreurs système indiquent leur catégorie. Le résumé évite de recopier les chemins locaux ou les commandes complètes. Vérifiez séparément le contenu des journaux de tests avant de les partager.

Le contrôle valide le comportement du logiciel. Par exemple, il attend que `late.json` soit refusé avec 24 heures de retard. Pour valider le calendrier de votre équipe, ajoutez ensuite une étape distincte qui exécute `python3 -m renewmargin mon-scenario.json --json` avec votre fichier de paramètres.

### Comprendre un écart entre deux exécutions

Le contrôle transmet à `--stdin` les octets du fichier de référence. Il compare le code de sortie, la sortie standard et la sortie d’erreur, y compris pour le scénario invalide. Un écart de mise en forme suffit à interrompre la vérification.

Le script lit au plus 64 Kio et un octet pour détecter un exemple trop volumineux. Il compare aussi le contenu du fichier avant et après chaque série de commandes. Si le message contient `example changed during file checks` ou `example changed during stdin checks`, examinez les modifications dans `examples/` avec `git diff -- examples/`. Relancez le contrôle depuis une copie propre du dépôt.

| Message dans `error` | Vérification à faire |
|---|---|
| `invalid: stdin JSON differs from file` | Comparez les diagnostics JSON sur la sortie d’erreur. Les deux commandes doivent renvoyer **2** et laisser la sortie standard vide. |
| `schema: portable JSON changed on repeat` | Relancez deux fois `--schema` avec la même archive et comparez les deux sorties octet par octet. |
| `schema (source): export differs from documented schema` | Comparez les valeurs et les types du JSON produit par le module avec le [schéma du dépôt](scenario.schema.json). |

Pour le schéma enregistré dans le dépôt, l’ordre des clés et les fins de ligne peuvent varier. Entre le module et l’archive, l’export doit être identique à l’octet près.

### Identifier la durée qui fait échouer le contrôle

Le calendrier démarre à J+60 pour deux certificats fictifs de 64 et 90 jours. Chaque échec retarde le déploiement de 24 h. Exécutez les deux commandes séparément pour observer le changement de verdict.

```sh
python3 -m renewmargin examples/late.json --failures 2 --also-days 90 --summary --json --compare
python3 -m renewmargin examples/late.json --failures 3 --also-days 90 --summary --json --compare
```

| Échecs | Durées acceptées | Durée la plus critique | Marge minimale | Marge minimale aux deux tiers | Code |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 2 | 2/2 | 64 j | +48 h | +456 h | 0 |
| 3 | 1/2 | 64 j | +24 h | +432 h | 1 |

Dans le second bilan, `accepted` vaut 1 sur un `total` de 2. Le champ `worst_validity_days` indique 64. Avec un seuil de 48 h, les 24 h restantes sont insuffisantes. Le scénario de 90 jours passe encore. Pour voir la marge de chaque durée, retirez `--summary`.

Le contrôle de livraison vérifie les deux bilans, y compris les valeurs initiale et simulée de `failure_override`. Il vérifie également les huit limites de chaque plan détaillé. Par exemple, avec les cinq échecs du fichier initial, `latest_start_day` vaut 57. En conservant le départ à J+60, `max_failures` vaut 2 et `max_deployment_hours` vaut `null` car, après cinq échecs, même une mise en service immédiate arriverait trop tard.

### Tester les six paramètres ensemble

Une équipe veut conserver 147 h de marge sur des certificats fictifs de 21, 20 et 22 jours. Le premier essai a lieu à J+13 et les deux premiers essais échouent. Avec 9 h entre les essais, le troisième réussit à J+13 à 18 h. Exécutez les deux commandes séparément pour comparer un déploiement de 3 h puis de 4 h.

```sh
python3 -m renewmargin examples/late.json --validity-days 21 --also-days 20,22 --first-attempt 13 --failures 2 --interval-hours 9 --deployment-hours 3 --minimum-hours 147 --summary --json --compare
python3 -m renewmargin examples/late.json --validity-days 21 --also-days 20,22 --first-attempt 13 --failures 2 --interval-hours 9 --deployment-hours 4 --minimum-hours 147 --summary --json --compare
```

| Déploiement | Acceptés à J+13 | Marge minimale | Acceptés aux deux tiers | Marge minimale aux deux tiers | Code |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 3 h | 3/3 | +147 h | 2/3 | +123 h | 0 |
| 4 h | 2/3 | +146 h | 0/3 | +122 h | 1 |

Dans les deux bilans, `worst_validity_days` vaut 20. Sur 20 jours, le départ à J+13 laisse 168 h avant expiration. Après les 18 h de tentatives et 3 h de déploiement, il reste exactement 147 h. Une heure de plus fait échouer ce calendrier.

Pour 20 jours, le départ aux deux tiers tombe à J+14. Il coûte 24 h de marge par rapport à J+13. La première commande renvoie **0** car les trois durées passent à J+13. Lisez aussi `two_thirds.passed` avant d’adopter cette autre règle. Le contrôle de livraison vérifie les deux verdicts et les valeurs initiales et simulées des six paramètres.

### Retrouver la tentative signalée

Si le contrôle signale `late attempt 3: incorrect would_pass`, rejouez le scénario en affichant les deux calendriers.

```sh
python3 -m renewmargin examples/late.json --attempts --compare --plan --json
```

Le code **1** est attendu pour ce scénario. Lisez `attempts[2]` pour le troisième essai du calendrier initial. Si le message contient `two-thirds`, lisez `two_thirds.attempts[2]` pour la même tentative dans l’autre calendrier.

| Champ du troisième essai | Départ fixe | Départ aux deux tiers |
| --- | ---: | ---: |
| `hour` | 1488 | 1080 |
| `succeeded` | false | false |
| `margin_if_success_hours` | 48 | 456 |
| `would_pass` | true | true |

Le troisième essai échoue dans les deux simulations. Un succès à cet instant aurait respecté la marge exigée dans les deux cas. À l’essai suivant, le départ fixe ne laisserait plus que 24 h. Le contrôle vérifie aussi les paramètres d’entrée, la chronologie complète en texte et en JSON, l’ordre des essais et le nombre de lignes omises. Les sept exemples valides affichent tous leurs essais.

## Utiliser RenewMargin depuis un autre dossier

Pour emporter l’outil dans un autre projet sans installer de paquet, construisez une archive Python à partir de la racine du dépôt. Python reste nécessaire sur la machine qui exécute le fichier.

Sous Linux ou macOS, lancez ces deux commandes.

```sh
python3 tools/build_zipapp.py
python3 dist/renewmargin.pyz examples/adjusted.json --plan
```

Sous Windows, utilisez PowerShell.

```powershell
py -3 tools/build_zipapp.py
py -3 dist/renewmargin.pyz examples/adjusted.json --plan
```

L’exemple doit indiquer une marge de **+384 h** et un dernier départ possible à **J+57**. Le dossier `dist` est créé dans le répertoire courant. Une nouvelle construction réussie remplace la version précédente de `dist/renewmargin.pyz`.

Pour consulter l’aide sans créer ni remplacer l’archive, lancez `python3 tools/build_zipapp.py --help`. Le script construit l’archive uniquement sans argument. Une option inconnue ou un nom de destination produit le code **2** et laisse les fichiers intacts.

Si la construction renvoie **1**, vérifiez la présence des modules dans `renewmargin/`, leur encodage UTF-8, leur syntaxe Python et les droits d’écriture dans `dist/`. Le script compile les sources en mémoire et relit le fichier temporaire avant de remplacer l’archive. Une erreur de compilation ou une écriture incomplète laisse la version précédente en place. Attendez une construction réussie avant de distribuer le fichier.

Copiez seulement `renewmargin.pyz` et le scénario JSON de votre choix dans un nouveau dossier. Si vous avez copié `adjusted.json`, ouvrez un terminal dans ce dossier et lancez la commande suivante.

```sh
python3 renewmargin.pyz adjusted.json --also-days 90,45 --json
```

Le résultat doit contenir trois marges de 384, 600 et 240 heures, dans cet ordre. Sous Windows, remplacez `python3` par `py -3`. Les chemins relatifs des scénarios partent du dossier courant. Les données restent dans le fichier JSON séparé.

Pour inspecter le contenu de l’archive depuis le dépôt, lancez `python3 -m zipfile -l dist/renewmargin.pyz`. La première entrée, `__main__.py`, démarre la commande. Les autres entrées sont les fichiers du paquet.

```console
renewmargin/__init__.py
renewmargin/__main__.py
renewmargin/config.py
renewmargin/model.py
renewmargin/report.py
```

Les tests vérifient la liste des fichiers puis comparent leur contenu aux sources du paquet après conversion des fins de ligne en LF.

## Contrôler une archive sans la remplacer

Après un changement de branche ou une mise à jour du dépôt, revenez à la racine du projet. Pour savoir si vous devez reconstruire `dist/renewmargin.pyz`, lancez la commande suivante.

```sh
python3 -I -S tools/build_zipapp.py --check
```

Sous PowerShell, utilisez `py -3 -I -S tools/build_zipapp.py --check`. Le script reproduit l’archive en mémoire à partir des sources locales et compare les octets. Il ne lance pas l’archive, ne modifie aucun fichier dans `dist/` et ne crée pas ce dossier s’il manque.

| Code | Résultat et action |
| --- | --- |
| 0 | `OK: archive matches local sources.` indique que la copie correspond aux sources locales. |
| 1 | Le fichier manque, diffère ou la comparaison a échoué. Vérifiez le message et la révision du dépôt avant de reconstruire avec `python3 -I -S tools/build_zipapp.py`. |
| 2 | La syntaxe est incorrecte. Utilisez `--check` seul, sans chemin supplémentaire. |

Ce contrôle rapide porte sur le fichier du dossier `dist` du répertoire courant. Pour tester le comportement du programme et vérifier une copie située ailleurs, suivez la procédure ci-dessous.

## Vérifier le fichier à distribuer

Le contrôle ordinaire construit et teste sa propre copie temporaire. Si vous avez déjà préparé un fichier à envoyer, revenez à la racine du projet et indiquez son chemin exact avec `--verify-archive`. Par exemple, pour vérifier la copie du dossier `dist`, lancez la commande suivante.

```sh
python3 -I -S tools/check_release.py --verify-archive dist/renewmargin.pyz
```

Le script vérifie d’abord que le chemin désigne un fichier ordinaire qu’il peut ouvrir en lecture. Si le fichier manque, il renvoie **1** avant de lancer les tests. Il exécute ensuite la suite complète, puis compare le fichier indiqué à la copie testée, octet par octet. Il ne lance pas le fichier fourni et le laisse intact. Vérifiez le code **0** et la présence de `"archive_matches": true` dans le JSON. Sans cette option, le champ est absent.

Le message `Portable archive changed during verification` indique que le contrôle a détecté un changement du fichier, par exemple un remplacement par une autre construction, même de contenu identique. Dans une chaîne d’intégration continue, donnez à chaque construction son propre dossier. Attendez la fin de l’écriture puis relancez le contrôle sur la copie à distribuer. Le contrôle observe l’identité, la taille et les horodatages du fichier à plusieurs moments. Il ne verrouille pas le fichier.

Si le code vaut **1**, lisez `error`. Pour un fichier manquant ou illisible, vérifiez le chemin et les droits de lecture. Si les fichiers diffèrent, reconstruisez l’archive depuis la révision retenue, puis vérifiez de nouveau la copie destinée à la distribution. Ce contrôle établit la correspondance avec les sources locales. Il ne garantit pas leur provenance.
