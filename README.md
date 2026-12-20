# RenewMargin

Combien de temps reste-t-il pour déployer un certificat TLS si cinq tentatives de renouvellement échouent ? RenewMargin simule un calendrier à partir d’un fichier JSON local. Le code de sortie permet de refuser un calendrier trop serré en intégration continue.

**Exemple** — Pour une validité de 64 jours et une tentative quotidienne dès J+60, cinq échecs repoussent le déploiement à J+65. En avançant la première tentative à J+43, le même incident laisse 16 jours de marge.

## Démarrage en deux minutes

Utilisez Python 3.12 ou 3.13 et la bibliothèque standard. Décompressez l’archive et ouvrez un terminal dans le dossier `RenewMargin` qui contient ce README. Aucune installation de paquet ni connexion réseau n’est nécessaire. Depuis un clone Git, placez-vous également à la racine du dépôt.

Sous Linux ou macOS, lancez le test complet puis un exemple qui doit réussir.

```sh
python3 --version
python3 -m unittest discover -s tests -v
python3 -m renewmargin examples/adjusted.json
```

Sous Windows, utilisez PowerShell avec le lanceur Python.

```powershell
py -3 --version
py -3 -m unittest discover -s tests -v
py -3 -m renewmargin examples/adjusted.json
```

La suite doit afficher `OK`. La dernière ligne de l’exemple doit indiquer `OK | Marge +384 h | Seuil 48 h`. Une erreur `No module named renewmargin` indique généralement que le terminal se trouve hors de la racine du projet.

### Si Python ne trouve pas le module en environnement isolé

La commande `python3 -m renewmargin` suppose que Python peut importer le code du dossier courant. Si votre environnement définit `PYTHONSAFEPATH`, gardez ce réglage et utilisez la version portable. Depuis la racine du projet, vérifiez la livraison, construisez l’archive puis lancez le même exemple.

```sh
python3 -I -S tools/check_release.py
python3 -I -S tools/build_zipapp.py
python3 -I -S dist/renewmargin.pyz examples/adjusted.json
```

La dernière ligne doit à nouveau indiquer une marge de **+384 h**. Pour les exemples suivants, remplacez `python3 -m renewmargin` par `python3 -I -S dist/renewmargin.pyz` et conservez les arguments. Sous PowerShell, utilisez `py -3` à la place de `python3`.

## Reproduire le retard puis comparer les calendriers

```sh
python3 -m renewmargin examples/late.json --compare
```

Cette commande renvoie volontairement **1**. Le calendrier du fichier reste celui que le contrôle évalue. L’alternative affichée par `--compare` change uniquement la date de départ.

```text
Émission J+0 | Échéance J+64 00 h
Première tentative J+60 00 h | Échecs 5 | Intervalle 24 h
Succès J+65 00 h | Déploiement J+65 00 h
ÉCHEC | Marge -24 h (retard de 24 h) | Seuil 48 h

Comparaison aux deux tiers
Émission J+0 | Échéance J+64 00 h
Première tentative J+43 00 h | Échecs 5 | Intervalle 24 h
Succès J+48 00 h | Déploiement J+48 00 h
OK | Marge +384 h | Seuil 48 h
Variation de marge +408 h
```

Pour tester le calendrier corrigé dans une étape CI, exécutez directement la commande suivante et conservez son code de sortie.

```sh
python3 -m renewmargin examples/adjusted.json --json
```

| Code | Signification | Décision possible |
| --- | --- | --- |
| 0 | Marge strictement positive et au moins égale au seuil | Accepter le calendrier |
| 1 | Marge insuffisante, nulle ou négative | Avancer le départ ou réduire les délais |
| 2 | Erreur de paramètres, de lecture ou de format | Corriger l’entrée avant de relancer |
| 3 | Échec d’écriture du rapport | Écarter le rapport incomplet, vérifier la destination puis relancer |

Avec `--json`, une simulation écrit sur la sortie standard le scénario, les heures depuis l’émission (`first_hour`, `success_hour`, `deployed_hour`, `expiry_hour`), la marge signée `margin_hours`, le retard `late_hours` et le verdict booléen `passed`. La comparaison ajoute `two_thirds` et `gain_hours`. Avec `--json`, une erreur de lecture du scénario ou de syntaxe renvoie le code 2 et un seul objet JSON contenant la clé `error` sur la sortie d’erreur. La sortie standard reste vide. Sans cette option, une erreur d’arguments affiche aussi la syntaxe de la commande. L’option `--help` conserve une aide en texte lisible.

## Déterminer le dernier jour possible

```sh
python3 -m renewmargin examples/late.json --plan
```

```text
Émission J+0 | Échéance J+64 00 h
Première tentative J+60 00 h | Échecs 5 | Intervalle 24 h
Succès J+65 00 h | Déploiement J+65 00 h
ÉCHEC | Marge -24 h (retard de 24 h) | Seuil 48 h
Dernier départ possible pour le nombre d’échecs prévu — J+57
Échecs tolérés à J+60 — 2
Durée maximale du déploiement — même un déploiement immédiat ne suffit pas
Temps à gagner pour réussir le contrôle — 72 h
```

Le plan fait varier un seul paramètre à la fois.

- **Si cinq tentatives échouent**, quand faut-il commencer au plus tard ? Sur 64 jours, réservez 2 jours pour le seuil et 5 jours pour les nouvelles tentatives. Il reste 57 jours avant le premier essai. À J+57, le sixième essai réussit à J+62.
- **Si le premier essai reste à J+60**, combien de tentatives peuvent échouer ? Après déduction du seuil, il reste 48 heures pour les nouvelles tentatives. Deux échecs quotidiens sont donc acceptables. Le troisième ferait tomber la marge à 24 heures.
- **Si le renouvellement réussit à J+65**, un déploiement immédiat suffit-il ? Le certificat a expiré depuis 24 h. Pour conserver 48 h de marge, il faut avancer la mise en service de **72 h**, jusqu’à J+62. Réduire uniquement le délai de déploiement ne suffit donc pas.

Avec `--plan --json`, l’objet `plan` fournit quatre valeurs.

| Champ | Interprétation |
| --- | --- |
| `latest_start_day` | Dernier jour entier possible pour la première tentative |
| `max_failures` | Nombre maximal d’échecs avant le premier succès |
| `max_deployment_hours` | Durée totale maximale entre le succès et la mise en service |
| `shortfall_hours` | Nombre d’heures à gagner pour réussir le contrôle, ou zéro si le scénario passe |

Pour les trois limites, `0` reste réalisable et `null` indique qu’aucune valeur du paramètre ne suffit. Si le seuil vaut zéro, le calcul réserve une heure pour que le déploiement précède l’échéance.

Pour distinguer le retard de la marge manquante, exécutez `python3 -m renewmargin examples/below.json --plan`. Le certificat est encore valide pendant 47 heures. Le déploiement dure 49 heures alors que le maximum est de 48 heures. Il faut donc gagner **1 heure** même si le retard à l’expiration est nul.

L’option `--plan` ne change ni le fichier ni le code de sortie. Avec `--compare`, le plan porte uniquement sur le scénario d’origine.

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

Le fichier [control.json](examples/control.json) décrit une validité de 90 jours avec cinq échecs quotidiens et un seuil de 48 heures. Pour vérifier ce qui se passerait avec 64 et 45 jours, conservez ce fichier et lancez la commande suivante.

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

Cette commande renvoie **0**. Avec `--also-days`, le JSON contient un booléen global `passed` et un tableau `results`. Le premier résultat correspond toujours au fichier, suivi des durées supplémentaires dans l’ordre saisi. Chaque entrée reprend le format habituel, y compris les résultats de `--compare` ou de `--plan` si demandés. Seuls les verdicts de la règle de départ du fichier déterminent le code de sortie.

Utilisez des entiers strictement positifs séparés par des virgules sans espaces. Les options répétées se cumulent. Une durée répétée, y compris celle du fichier, ou une liste invalide produit le code **2** sans rapport partiel. Les rapports et les messages d’erreur sont encodés en UTF-8.

### Conserver le rapport de plusieurs durées

Utilisez `--output` pour enregistrer un rapport sans écraser un fichier existant. La commande valide le scénario et toutes les durées avant de créer le fichier. Elle écrit les résultats un par un en UTF-8. Le rapport JSON reste un seul document. Le dossier de destination doit exister.

```sh
python3 -m renewmargin examples/adjusted.json --also-days 90,45 --plan --json --output rapport.json
```

Sous PowerShell, utilisez `py -3` à la place de `python3`. Vérifiez `$LASTEXITCODE` dès la fin de la commande. Sous Linux ou macOS, utilisez `echo $?`. Avec un nom disponible, l’exemple renvoie **0** et laisse la sortie standard vide. Ouvrez `rapport.json` dans le dossier courant. Le tableau `results` donne les marges **+384 h, +600 h et +240 h** dans cet ordre. Retirez `--json` et choisissez un autre nom pour obtenir un rapport texte.

Attendez la fin de la commande avant de lire le fichier. Seuls les codes **0** et **1** indiquent un rapport complet. Le code **1** signale au moins un calendrier refusé. Un code **2** signale une entrée invalide et ne crée aucun rapport.

Le code **3** indique un échec d’écriture. Si le nom est déjà pris, le fichier existant reste intact. Choisissez un autre nom. Si le disque est plein, un nouveau fichier peut être incomplet. Écartez ce résultat. Avec `--json`, lisez la clé `error` sur la sortie d’erreur pour identifier le problème.

Sans `--output`, le rapport est envoyé sur la sortie standard. Dans un pipeline, la fermeture prématurée du lecteur peut aussi produire le code **3**. Évitez de combiner `--output` et une redirection `>`. Le terminal peut vider le fichier redirigé avant même de démarrer Python.

## Décrire un scénario

Copiez [examples/late.json](examples/late.json) sous le nom `mon-scenario.json` à la racine du projet. Conservez les six champs obligatoires et adaptez leurs valeurs.

```json
{
  "validity_days": 64,
  "first_attempt": 60,
  "failures": 5,
  "interval_hours": 24,
  "deployment_hours": 0,
  "minimum_hours": 48
}
```

| Champ | Unité et règle |
| --- | --- |
| `validity_days` | Durée de validité en jours, au moins 1 |
| `first_attempt` | Jour à partir de J+0 ou chaîne `"two_thirds"` pour arrondir les deux tiers au jour supérieur |
| `failures` | Nombre d’échecs avant le premier succès, au moins 0 |
| `interval_hours` | Délai fixe entre tentatives en heures, au moins 1 |
| `deployment_hours` | Heures entre succès et mise en service, au moins 0 |
| `minimum_hours` | Marge exigée en heures, au moins 0. Le seuil de 48 h est un choix de démonstration. |

Utilisez un objet JSON UTF-8 de 64 Kio au maximum. Les nombres doivent être des entiers de 18 chiffres au plus. Les clés inconnues ou répétées, les booléens et les valeurs négatives sont refusés.

### Corriger une erreur de commande

Consultez `python3 -m renewmargin --help` pour retrouver les options. Les erreurs de syntaxe indiquent la correction attendue sans recopier les arguments inconnus dans les journaux.

- **Argument en trop ou option inconnue** — Donnez un seul fichier JSON et écrivez chaque option en entier.
- **Option sans valeur** — Écrivez `--plan` seul. Pour désactiver le plan, retirez cette option.
- **Liste de durées manquante** — Ajoutez les jours après `--also-days`, par exemple `--also-days 64,45`.

Si le nom du fichier commence par un tiret, placez `--` juste avant ce nom. Par exemple, `python3 -m renewmargin --json -- -scenario.json` demande un rapport JSON pour un fichier nommé `-scenario.json`. Les options se placent avant le séparateur.

### Corriger une erreur de saisie

Lancez `python3 -m renewmargin mon-scenario.json --json`. Si la commande renvoie **2**, lisez le message dans `error`.

- **JSON invalide** — La ligne et la colonne indiquent où le lecteur a détecté le problème. Si une virgule manque, vérifiez aussi la ligne précédente.
- **Champ inconnu en position 2** — Vérifiez le nom du deuxième champ du fichier. Le premier champ porte le numéro 1. Le message évite de recopier une clé inconnue dans les journaux.
- **Clé répétée** — Gardez une seule occurrence du champ indiqué. Le lecteur refuse de choisir entre deux valeurs.
- **Fichier illisible en UTF-8** — Enregistrez le fichier en UTF-8, puis relancez la commande.

## Interpréter le calcul

L’émission à J+0 sert d’origine UTC. Chaque jour représente 24 heures. Les tentatives sont espacées régulièrement et le premier succès suit le dernier échec d’un intervalle complet. Avec zéro échec, la première tentative réussit.

**Marge en heures** = 24 × (validité en jours − jour de départ) − échecs × intervalle en heures − durée du déploiement en heures.

La simulation continue après l’échéance afin de quantifier le retard. Une marge de 47 h manque le seuil de 48 h alors que le certificat est encore valide. Une marge de zéro échoue même si le seuil vaut zéro.

| Fichier dans `examples/` | Cas synthétique | Marge | Code |
| --- | --- | ---: | ---: |
| `control.json` | 90 jours, départ J+60 | +600 h | 0 |
| `late.json` | 64 jours, départ J+60 | −24 h | 1 |
| `adjusted.json` | 64 jours, départ J+43 | +384 h | 0 |
| `short.json` | 45 jours, départ J+30 | +240 h | 0 |
| `boundary.json` | Succès à J+60, déploiement de 48 h | +48 h | 0 |
| `below.json` | Succès à J+60, déploiement de 49 h | +47 h | 1 |
| `expiry.json` | Déploiement à l’échéance | 0 h | 1 |
| `invalid.json` | Délai négatif | Sans objet | 2 |

## Vérifier une livraison en intégration continue

Depuis la racine du dépôt, lancez le [contrôle de livraison](tools/check_release.py) avec la bibliothèque standard de Python.

```sh
python3 -I -S tools/check_release.py
```

Sous PowerShell, utilisez `py -3 -I -S tools/check_release.py`. Le script exécute les tests et construit une archive portable dans un répertoire temporaire. Il laisse le dossier `dist` intact.

Pour chacun des huit exemples du tableau, le script vérifie la sortie texte par défaut puis le rapport détaillé obtenu avec `--json --compare --plan --attempts`. Il vérifie la marge signée, le verdict et le code de retour attendus ou, pour une entrée invalide, le diagnostic. Il exécute chaque commande deux fois avec le module et deux fois avec l’archive. Les deux flux doivent être identiques à l’octet près et le code de retour doit rester le même. Les fichiers JSON supplémentaires dans `examples/` restent en dehors de ce contrôle.

Le contrôle limite les imports des sous-processus de simulation au projet et à la bibliothèque standard. Il garde le mode de recherche sécurisé de Python actif et ignore les chemins de modules externes. Le chemin du dépôt doit pouvoir tenir dans une seule entrée de `PYTHONPATH`. Évitez les deux-points dans les noms de dossiers sous Linux et macOS et les points-virgules sous Windows.

Les tests rejouent aussi les huit exemples avec le module et l’archive sous surveillance des événements Python `socket.*`. Une tentative détectée fait échouer le test, même si le programme intercepte l’erreur. Cette vérification couvre les appels signalés par Python. Le système d’exploitation peut appliquer des restrictions réseau supplémentaires.

Un contrôle réussi renvoie le code **0** et écrit un objet JSON sur la sortie standard. Le champ `tests` contient le nombre de tests exécutés et `tests_by_module` donne leur répartition par module. Lisez séparément les trois compteurs suivants.

| Champ | Valeur attendue | Ce que le script vérifie |
|---|---:|---|
| `examples` | 8 | Scénarios de référence, y compris l’entrée invalide |
| `comparisons` | 16 | Accord entre le module et l’archive pour chaque scénario dans les deux formats |
| `repeat_checks` | 32 | Résultat inchangé à la seconde exécution dans chaque format et chaque version |

Chaque module de la liste `REQUIRED_MODULES` doit avoir exécuté au moins un test. Le contrôle refuse les tests ignorés, les échecs attendus et les totaux incohérents. Par exemple, si le message signale `No tests ran in: test_model`, vérifiez que `tests/test_model.py` est présent et contient des tests reconnus par `unittest`. Des tests supplémentaires dans un autre fichier ne compensent pas un module manquant. Les scénarios qui doivent être refusés font l’objet de tests ordinaires qui vérifient explicitement le code de refus.

Un échec renvoie **1** avec `ok` à `false` et une indication dans `error`. Les journaux des tests vont sur la sortie d’erreur. Pour conserver le résultat dans un pipeline, redirigez uniquement la sortie standard et laissez le pipeline vérifier le code de retour.

Le contrôle valide le comportement du logiciel. Par exemple, il attend que `late.json` soit refusé avec 24 heures de retard. Pour valider le calendrier de votre équipe, ajoutez ensuite une étape distincte qui exécute `python3 -m renewmargin mon-scenario.json --json` avec votre fichier de paramètres.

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

Copiez seulement `renewmargin.pyz` et le scénario JSON de votre choix dans un nouveau dossier. Si vous avez copié `adjusted.json`, ouvrez un terminal dans ce dossier et lancez la commande suivante.

```sh
python3 renewmargin.pyz adjusted.json --also-days 90,45 --json
```

Le résultat doit contenir trois marges de 384, 600 et 240 heures, dans cet ordre. Sous Windows, remplacez `python3` par `py -3`. Les chemins relatifs des scénarios partent du dossier courant. Le fichier portable contient uniquement le lanceur et les quatre modules Python de RenewMargin. Les données restent dans le fichier JSON séparé.

## Périmètre et code

Le modèle évalue uniquement le calendrier déclaré. Il ignore les variations de durée et les changements d’horloge. Il ne consulte aucune autorité de certification, ne prédit aucune fenêtre ACME ARI et ne vérifie ni certificat réel ni rechargement du serveur. N’ajoutez aucun secret aux exemples.

Le [modèle](renewmargin/model.py) calcule la chronologie sans entrée-sortie. Le [lecteur](renewmargin/config.py) valide les fichiers. La [commande](renewmargin/__main__.py) présente les résultats et choisit le code de sortie. Les [tests](tests/) couvrent le calcul, les entrées invalides et la répétabilité de la commande.
