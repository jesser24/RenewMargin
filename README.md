# RenewMargin

**[Ouvrir le simulateur interactif RenewMargin →](https://jesser24.github.io/RenewMargin/)**

Le laboratoire web est accessible en ligne via GitHub Pages, sans installation ni compte : simulation TLS, analyse de portefeuille et démonstration pédagogique.

Combien de temps reste-t-il pour déployer un certificat TLS si cinq tentatives de renouvellement échouent ? RenewMargin simule un calendrier à partir d’un scénario JSON fourni dans un fichier local ou sur l’entrée standard. Le code de sortie permet de refuser un calendrier trop serré en intégration continue.

Pour une validité de 64 jours et une tentative quotidienne dès J+60, cinq échecs repoussent le déploiement à J+65. En avançant la première tentative à J+43, le même incident laisse 16 jours de marge.

![Après cinq échecs quotidiens, le départ à J+60 conduit à un déploiement à J+65, un jour après expiration. Le départ à J+43 laisse 16 jours de marge.](docs/calendriers.png)

## Démarrage en deux minutes

Utilisez Python 3.12 ou 3.13. La bibliothèque standard suffit. Pour obtenir le projet avec Git, ouvrez un terminal et lancez les deux commandes suivantes.

```console
git clone https://github.com/jesser24/RenewMargin.git
cd RenewMargin
```

Si vous utilisez une archive ZIP, décompressez-la et ouvrez un terminal dans le dossier qui contient ce README et les répertoires `renewmargin`, `examples` et `tests`. Une fois les fichiers disponibles, le simulateur et les tests fonctionnent hors ligne.

Sous Linux ou macOS, lancez le test complet puis un exemple qui doit réussir.

```sh
python3 --version
python3 -m unittest discover -s tests -v
python3 -m renewmargin examples/adjusted.json
```

Sous Windows, utilisez PowerShell avec le lanceur Python. Dans les exemples suivants, remplacez `python3` par `py -3`.

```powershell
py -3 --version
py -3 -m unittest discover -s tests -v
py -3 -m renewmargin examples/adjusted.json
```

La suite doit afficher `OK`. La dernière ligne de l’exemple doit indiquer `OK | Marge +384 h | Seuil 48 h`. Une erreur `No module named renewmargin` indique généralement que le terminal se trouve hors de la racine du projet.

### Lire un scénario depuis un script

Pour un fichier, indiquez le chemin d’un fichier ordinaire. Pour un flux, y compris un tube nommé, utilisez la redirection vers l’entrée standard. Si un script produit déjà le scénario JSON, utilisez `--stdin` pour éviter un fichier temporaire. Sous Linux ou macOS, vous pouvez reproduire cette lecture avec le fichier de démonstration.

```sh
python3 -m renewmargin --stdin --summary --json < examples/adjusted.json
```

Le résultat contient `"passed": true` et `"minimum_margin_hours": 384`. Le [guide des rapports](docs/rapports.md#lire-un-flux-json) donne la commande PowerShell et explique comment terminer le flux.

### Si Python ne trouve pas le module en environnement isolé

La commande `python3 -m renewmargin` suppose que Python peut importer le code du dossier courant. Si votre environnement définit `PYTHONSAFEPATH`, gardez ce réglage et utilisez la version portable. Depuis la racine du projet, vérifiez la livraison, construisez l’archive puis lancez le même exemple.

```sh
python3 -I -S tools/check_release.py
python3 -I -S tools/build_zipapp.py
python3 -I -S dist/renewmargin.pyz examples/adjusted.json
```

La dernière ligne doit à nouveau indiquer une marge de **+384 h**. Pour les exemples suivants, remplacez `python3 -m renewmargin` par `python3 -I -S dist/renewmargin.pyz` et conservez les arguments.

Après une mise à jour des sources, lancez `python3 -I -S tools/build_zipapp.py --check` pour savoir si l’archive du dossier `dist` est à jour. Ce [contrôle rapide](docs/livraison.md#contrôler-une-archive-sans-la-remplacer) laisse le fichier intact. Utilisez le contrôle de livraison pour exécuter les tests avant distribution.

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

Pour repérer la dernière tentative qui aurait laissé 48 h de marge, affichez le détail des deux calendriers.

```sh
python3 -m renewmargin examples/late.json --attempts --compare
```

Dans le premier tableau, l’essai 3 à J+62 échoue. S’il avait réussi, il serait resté exactement **48 h**. Dès l’essai 4, même un succès aurait laissé seulement **24 h**. Dans le second tableau, le sixième essai réussit à J+48 avec **384 h** de marge. Le gain de **408 h** correspond à **17 jours**. Le code de sortie reste **1**.

Pour tester le calendrier corrigé dans une étape CI, exécutez directement la commande suivante et conservez son code de sortie.

```sh
python3 -m renewmargin examples/adjusted.json --json
```

### Combien d’échecs peut-on accepter ?

Gardez le fichier de 64 jours et son départ à J+60. Chaque tentative supplémentaire coûte 24 h. Pour essayer deux puis trois échecs sans modifier les cinq échecs du fichier, lancez ces commandes séparément.

```sh
python3 -m renewmargin examples/late.json --failures 2 --summary --compare
python3 -m renewmargin examples/late.json --failures 3 --summary --compare
```

| Échecs simulés | Marge avec départ à J+60 | Marge avec départ à J+43 | Code |
| ---: | ---: | ---: | ---: |
| 2 | +48 h | +456 h | 0 |
| 3 | +24 h | +432 h | 1 |

Deux échecs laissent exactement les 48 h exigées. Le troisième fait échouer le contrôle du départ à J+60. Le rapport affiche le nombre simulé et la valeur du fichier. Retirez `--failures` pour retrouver le scénario initial. En intégration continue, gardez aussi un contrôle du fichier sans cette option.

Pour vérifier si un incident affecte toutes les durées, ajoutez `--also-days 90`. Le [guide de livraison](docs/livraison.md) montre comment repérer le calendrier qui échoue dans le bilan JSON.

### Repérer la marge la plus faible

Pour tester le même incident sur 90, 64 et 45 jours, partez du fichier de 90 jours et ajoutez les deux autres durées. L’option `--summary` affiche une ligne par règle de départ.

```sh
python3 -m renewmargin examples/control.json --also-days 64,45 --summary --compare
```

```console
Fichier | ÉCHEC | Acceptés 1/3 | Marge minimale -480 h pour 45 j
Deux tiers | OK | Acceptés 3/3 | Marge minimale +240 h pour 45 j
```

Le calendrier du fichier passe seulement pour 90 jours. La commande renvoie **1**. Retirez `--summary` pour voir chaque chronologie ou ajoutez `--json` pour exploiter le bilan en intégration continue.

### Trouver le premier jour qui passe le contrôle

Le fichier `late.json` fixe la validité à 64 jours. Ajoutez toutes les durées de 65 à 68 jours, bornes incluses, pour comparer cinq validités au total.

```sh
python3 -m renewmargin examples/late.json --also-days 65..68 --summary --compare
```

```console
Fichier | ÉCHEC | Acceptés 2/5 | Marge minimale -24 h pour 64 j
Deux tiers | OK | Acceptés 5/5 | Marge minimale +384 h pour 64 j
```

Retirez `--summary` pour voir chaque durée. Le départ à J+60 conduit à un déploiement à J+65. Il reste 24 h pour une validité de 66 jours et **48 h pour 67 jours**. Seules les validités de 67 et 68 jours passent le contrôle initial. Le code de sortie est donc **1**. Le [guide des calendriers](docs/calendriers.md#ajouter-une-plage-de-validités) précise comment combiner plusieurs plages.

### Tester une seule autre durée

Avec `--validity-days`, vous remplacez la durée du fichier pour cette simulation. Avec `--also-days`, vous ajoutez des durées au contrôle. Le choix change le code de sortie.

```sh
python3 -m renewmargin examples/late.json --validity-days 67 --summary
python3 -m renewmargin examples/late.json --validity-days 67 --also-days 64 --summary
```

La première commande teste uniquement 67 jours. La marge de **+48 h** suffit et le code vaut **0**. La seconde réintègre les 64 jours du fichier. La marge minimale tombe à **−24 h** et le code vaut **1**. Le fichier reste inchangé. Pour vérifier le calendrier réellement déclaré, relancez sans options de simulation.

### Trouver la durée de validité minimale

Avec cinq échecs quotidiens, un déploiement immédiat et 48 h de marge exigée, le départ à J+60 demande **67 jours** de validité. La règle des deux tiers demande **21 jours**. Pour vérifier ces limites, utilisez `--plan` et ajoutez avec `--also-days` la durée minimale et une durée inférieure d’un jour.

```sh
python3 -m renewmargin examples/late.json --also-days 67,66 --plan
```

Le déploiement a lieu à J+65. Sur 67 jours, il reste **48 h**. Sur 66 jours, il reste **24 h**. Seul le calendrier de 67 jours passe. La commande inclut les 64 jours du fichier et renvoie **1**.

Rejouez le même test avec la règle des deux tiers.

```sh
python3 -m renewmargin examples/adjusted.json --also-days 21,20 --plan
```

Le départ tombe à J+14 dans les deux cas. Le déploiement à J+19 laisse **48 h** sur 21 jours et **24 h** sur 20 jours. La commande affiche `Bilan — 2/3 calendriers acceptés`, car elle évalue aussi les 64 jours du fichier. Elle renvoie **1**. Le [guide des calendriers](docs/calendriers.md) explique comment comparer les deux plans avec `--compare --plan`.

### Repérer une heure de retard avant l’expiration

Comparez deux déploiements qui commencent à J+60. Le certificat expire à J+64 et la marge exigée est de 48 h. Le premier déploiement dure 48 h et le second 49 h.

```sh
python3 -m renewmargin examples/boundary.json --plan
python3 -m renewmargin examples/below.json --plan
```

| Durée du déploiement | Renouvellement réussi au plus tard | Mise en service au plus tard | Marge obtenue | Code |
| --- | --- | --- | --- | --- |
| 48 h | J+60 00 h | J+62 00 h | +48 h | 0 |
| 49 h | J+59 23 h | J+62 00 h | +47 h | 1 |

Dans le second cas, la mise en service a lieu à J+62 à 01 h. Le certificat reste valide, mais il manque une heure de marge. Si vous ne pouvez lancer le renouvellement qu’une fois par jour à 00 h, commencez à **J+59** au plus tard. Le [guide des calendriers](docs/calendriers.md) explique comment lire les heures limites dans le rapport JSON.

### Tester un seuil plus strict

Que se passe-t-il si vous exigez 49 h de marge au lieu de 48 h, sans déplacer le déploiement ?

```sh
python3 -m renewmargin examples/boundary.json --minimum-hours 49 --summary --compare
```

Le calendrier initial conserve **+48 h** de marge. Il lui manque une heure et la commande renvoie **1**. Le départ aux deux tiers passe avec **+456 h**. Le fichier reste inchangé. Le [guide des rapports](docs/rapports.md#simuler-un-autre-seuil) explique comment retrouver le seuil initial et pourquoi une marge nulle reste insuffisante.

### Lire le code de sortie d’une simulation

| Code | Signification | Décision possible |
| --- | --- | --- |
| 0 | Marge strictement positive et au moins égale au seuil | Accepter le calendrier |
| 1 | Marge insuffisante, nulle ou négative | Avancer le départ ou réduire les délais |
| 2 | Erreur de paramètres, de lecture ou de format | Corriger l’entrée avant de relancer |
| 3 | Échec d’écriture du rapport | Écarter le rapport incomplet, vérifier la destination puis relancer |

Avec `--json`, les codes **0** et **1** produisent un rapport. Lisez `passed` pour le verdict, `margin_hours` pour la marge d’un scénario détaillé et `minimum_margin_hours` pour la marge la plus faible avec `--summary`. Une erreur de saisie produit un objet JSON avec la clé `error` sur la sortie d’erreur. L’option `--output` enregistre le rapport dans un nouveau fichier.

Dans un pipeline, récupérez le code de RenewMargin avant de lire le rapport. Même si la dernière ligne est visible, un code **3** indique que l’écriture a échoué. Si le lecteur des diagnostics se déconnecte, le message peut manquer. Le [guide des rapports](docs/rapports.md#distinguer-un-refus-du-calendrier-dune-erreur-décriture) montre comment distinguer un calendrier refusé d’une erreur d’écriture.

## Choisir la prochaine étape

| Objectif | Guide |
| --- | --- |
| Trouver le dernier jour possible, examiner les essais ou changer la validité | [Calendriers et tentatives](docs/calendriers.md) |
| Lire le JSON, enregistrer le rapport ou corriger une erreur | [Rapports et diagnostics](docs/rapports.md) |
| Exécuter le contrôle complet ou créer un fichier portable | [Tests de livraison et version portable](docs/livraison.md) |

Depuis la racine du dépôt, `python3 -I -S tools/check_release.py` exécute les tests et compare le module à une archive temporaire. Le résultat attendu contient `"ok": true`. Le contrôle vérifie que le même scénario donne le même résultat depuis un fichier et avec `--stdin`. Il vérifie aussi l’export `--schema` et accepte le refus prévu de `late.json`. Pour vérifier une archive déjà construite, ajoutez `--verify-archive dist/renewmargin.pyz`. Attendez la fin de la construction avant de lancer ce contrôle. Si une autre tâche remplace la copie pendant les tests, relancez la vérification sur le fichier définitif.

## Décrire un scénario

Pour obtenir de l’aide à la saisie, associez le [schéma JSON de RenewMargin](docs/scenario.schema.json) à vos scénarios dans les paramètres de votre éditeur. Gardez les six champs du scénario. Ajouter une clé `$schema` dans le scénario provoque une erreur de champ inconnu.

La commande `python3 -m renewmargin --schema` affiche le schéma sans lire de scénario. Son code **0** indique que l’export a réussi. Pour vérifier la marge, lancez ensuite une simulation avec votre fichier. Le [guide des rapports](docs/rapports.md#exporter-le-schéma-json) explique comment enregistrer le schéma et quelles erreurs seul le lecteur peut détecter.

Copiez [examples/late.json](examples/late.json) sous le nom `mon-scenario.json` à la racine du projet. Conservez les six champs obligatoires. Pour reproduire le calcul, utilisez ces valeurs de départ.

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

Lancez `python3 -m renewmargin mon-scenario.json --plan`. Avec les valeurs ci-dessus, le dernier départ possible est **J+57**. Testez ce jour sans modifier le fichier.

```sh
python3 -m renewmargin examples/late.json --first-attempt 57 --summary
```

Le rapport indique le départ simulé à J+57 et le départ initial à J+60. Vous obtenez exactement **+48 h** et le code **0**. Remplacez 57 par 58 pour constater qu’il reste seulement **+24 h** et que le code passe à **1**. Le [guide des rapports](docs/rapports.md#simuler-un-autre-départ) montre comment tester une règle de départ sur plusieurs durées.

### Combien de temps reste-t-il pour déployer à J+60 ?

Gardez le départ à J+60 et les cinq échecs du fichier. Le [plan](docs/calendriers.md) indique un intervalle maximal de **9 h** entre les essais. Avec un déploiement immédiat, la marge atteint **+51 h**. Un intervalle de 10 h la réduit à **+46 h**, sous le seuil de 48 h.

Avec un intervalle de 9 h, il reste donc **3 h pour déployer**. Vérifiez la limite avec ces deux commandes, à lancer séparément.

```sh
python3 -m renewmargin examples/late.json --interval-hours 9 --deployment-hours 3 --summary
python3 -m renewmargin examples/late.json --interval-hours 9 --deployment-hours 4 --summary
```

Le premier essai laisse **+48 h** et renvoie **0**. Le second laisse **+47 h** et renvoie **1**. Les deux commandes laissent le fichier intact. Le [guide des rapports](docs/rapports.md#simuler-les-délais-en-heures) montre où retrouver les paramètres initiaux dans le JSON.

Pour tester les six paramètres ensemble, suivez [le cas de déploiement sur trois durées](docs/livraison.md#tester-les-six-paramètres-ensemble). Vous verrez pourquoi un code **0** peut accompagner un refus du calendrier aux deux tiers.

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

Pour vérifier ces huit résultats depuis la racine du dépôt, lancez `python3 -I -S tools/check_release.py`. Le contrôle compare aussi les heures des tentatives et du déploiement avec les valeurs attendues. Il renvoie **0** si les huit exemples se comportent comme prévu, y compris les refus. Le [guide de livraison](docs/livraison.md) explique comment retrouver la tentative concernée en cas d’écart.

## Produire un rapport depuis Python

Pour intégrer ce calcul à un script, ouvrez Python à la racine du dépôt. Cet exemple compare les deux calendriers sur 64 et 90 jours avec trois échecs simulés. Le rapport reste en mémoire.

```python
from io import StringIO
import json
from pathlib import Path

from renewmargin.config import load_scenario
from renewmargin.report import Report

scenario = load_scenario(Path("examples/late.json"))
report = Report(source=scenario, also_days=(90,), failures=3,
                summary=True, compare=True, json=True)
buffer = StringIO()
passed = report.write(buffer)
data = json.loads(buffer.getvalue())
print(passed, data["minimum_margin_hours"], data["two_thirds"]["minimum_margin_hours"])
```

Le résultat est `False 24 432`. Avec un départ à J+60, la plus petite marge atteint seulement 24 h sur les 48 h exigées. Le départ aux deux tiers laisse au minimum 432 h. Seul le calendrier initial détermine le booléen renvoyé par `write`.

Le scénario conserve ses cinq échecs. Le champ `failure_override` du rapport distingue les cinq échecs du fichier des trois échecs simulés. Passez les durées supplémentaires dans un tuple sans répéter la première durée testée. Par exemple, `Report(source=scenario, validity_days=67, also_days=(64,))` teste 67 puis 64 jours. La limite de 18 chiffres s’applique aussi aux entrées fournies depuis Python. Les calculs gardent leur précision entière.

Pour enregistrer ce bilan, suivez [l’exemple d’écriture dans un fichier](docs/rapports.md#enregistrer-le-bilan-depuis-python). Un verdict `False` indique une marge insuffisante. Si le flux ne reçoit qu’une partie du rapport, `write` lève une exception `OSError`.

## Périmètre et code

Le modèle évalue uniquement le calendrier déclaré. Il ignore les variations de durée et les changements d’horloge. Il ne consulte aucune autorité de certification, ne prédit aucune fenêtre ACME ARI et ne vérifie ni certificat réel ni rechargement du serveur. N’ajoutez aucun secret aux exemples.

Le [lecteur](renewmargin/config.py) valide les fichiers. Le [modèle](renewmargin/model.py) calcule la chronologie sans entrée-sortie. Le [module de rapport](renewmargin/report.py) produit le texte ou le JSON. La [commande](renewmargin/__main__.py) gère les arguments, la destination et le code de sortie. Les [tests](tests/) couvrent les calculs, les entrées invalides et la répétabilité des rapports.

## Simulateur interactif et analyse de portefeuille

RenewMargin comprend également un laboratoire statique en français, utilisable sur un poste sans serveur applicatif. Il explique le principe du certificat TLS aux non-spécialistes et expose le modèle de calcul aux équipes techniques.

Depuis la racine du dépôt, lancez :

```console
python -m http.server 8000 --directory docs --bind 127.0.0.1
```

Puis ouvrez [http://127.0.0.1:8000](http://127.0.0.1:8000) dans un navigateur. Le simulateur est aussi dans [docs/index.html](docs/index.html) pour inspection. Il contient un scénario interactif, une chronologie rejouable, des limites calculées, une comparaison de calendriers, des exports JSON/CSV et un portefeuille de services avec stress commun. Il n'effectue aucune connexion TLS réelle ni aucun renouvellement.

Pour l'analyse de plusieurs services depuis un terminal :

```console
python -m renewmargin.portfolio examples/portfolio.json --stress 8
python -m renewmargin.portfolio examples/portfolio.json --stress 8 --format csv
```

Voir le [guide du portefeuille](docs/portfolio.md), le [brief NotebookLM](docs/notebooklm-script.md) et les [instructions d'intégration de la vidéo](docs/video/README.md). La vidéo reste à produire et à ajouter.

Le simulateur est hébergé via [GitHub Pages](https://jesser24.github.io/RenewMargin/), depuis la branche `main` et le dossier `/docs`. Les modifications de ce dossier sont publiées automatiquement.

Le contrôle de parité du moteur navigateur avec le moteur Python s'exécute avec Python 3.12/3.13 et Node.js :

```console
python tools/check_web_parity.py
```
