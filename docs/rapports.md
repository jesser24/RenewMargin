# Lire un rapport et corriger une erreur

Depuis la racine du [projet](../README.md), exécutez les commandes ci-dessous. Sous PowerShell, remplacez `python3` par `py -3`.

## Lire un flux JSON

Avec `--stdin`, la commande lit un seul scénario sur l’entrée standard. Envoyez un objet JSON en UTF-8 de 64 Kio au maximum, espaces et éventuelle marque d’ordre des octets compris. Le programme qui envoie les données doit fermer son côté du canal après le dernier octet. Un simple saut de ligne laisse la commande en attente si le canal reste ouvert.

Sous Linux ou macOS, comparez les deux calendriers sur 64 et 90 jours avec trois échecs simulés.

```sh
python3 -m renewmargin --stdin --failures 3 --also-days 90 --summary --compare --json < examples/late.json
```

Sous PowerShell, utilisez le même exemple avec le lanceur Python.

```powershell
Get-Content -Raw -Encoding UTF8 examples/late.json | py -3 -m renewmargin --stdin --failures 3 --also-days 90 --summary --compare --json
```

Le code **1** est attendu. Le calendrier de départ respecte le seuil de 48 h sur une des deux durées. Sa marge minimale atteint 24 h. Le départ aux deux tiers respecte le seuil sur les deux durées et laisse au minimum 432 h. Le champ `failure_override` conserve les cinq échecs du scénario et les trois retenus pour la simulation.

Choisissez une seule source. Associer `--stdin` à un nom de fichier ou à `--schema` provoque le code **2**. Une entrée vide, deux objets successifs ou un scénario trop grand provoquent aussi le code **2**, sans création du fichier demandé par `--output`. Faites un appel par scénario. Pour comparer plusieurs validités du même scénario, gardez `--also-days`.

## Exporter le schéma JSON

Utilisez le [schéma fourni](scenario.schema.json) pour aider votre éditeur à repérer un champ manquant, une erreur de nom ou un intervalle nul. Pour en obtenir une copie locale depuis le module, choisissez un nom disponible et lancez la commande suivante.

```sh
python3 -m renewmargin --schema --output mon-schema.json
```

Avec la version portable, utilisez `python3 renewmargin.pyz --schema --output mon-schema.json` depuis le dossier qui contient l’archive. Chaque commande crée le même document JSON en UTF-8. Dans les paramètres de votre éditeur, associez ce fichier aux seuls scénarios de RenewMargin. L’export fonctionne hors ligne.

Sans `--output`, le schéma est envoyé sur la sortie standard. Le code **0** confirme l’export. Un fichier de scénario ou une option de simulation comme `--plan` avec `--schema` provoque le code **2**. Une erreur d’écriture produit le code **3**. Si le nom est déjà pris, le fichier existant reste intact. Ajoutez `--json` pour recevoir les erreurs au format JSON.

Le schéma décrit les valeurs après décodage. Le lecteur contrôle aussi les 64 Kio maximum, l’encodage UTF-8, les clés répétées et l’écriture des entiers. Saisissez `1` plutôt que `1.0` ou `1e0`, même si votre éditeur les considère comme équivalents.

Vérifiez enfin le calendrier avec `python3 -m renewmargin examples/late.json --json`. Le fichier respecte le schéma et le contrôle de marge échoue avec le code **1**. Le déploiement arrive 24 heures après l’expiration.

## Lire le résultat JSON

```sh
python3 -m renewmargin examples/late.json --compare --json
```

Le code de retour est **1**. Le rapport décrit le calendrier initial et l’alternative. Les heures sont comptées depuis l’émission à J+0.

| Champ | Valeur de l’exemple | Signification |
|---|---:|---|
| `first_hour` | 1440 | Première tentative à J+60 |
| `success_hour` | 1560 | Succès à J+65 |
| `deployed_hour` | 1560 | Mise en service immédiate |
| `expiry_hour` | 1536 | Échéance à J+64 |
| `margin_hours` | −24 | Marge signée à la mise en service |
| `late_hours` | 24 | Retard après expiration, nul si la marge est positive ou nulle |
| `passed` | `false` | Verdict qui détermine le code de retour |
| `two_thirds.margin_hours` | +384 | Marge avec une première tentative à J+43 |
| `two_thirds.passed` | `true` | Verdict du calendrier alternatif |
| `gain_hours` | +408 | Écart entre la marge alternative et la marge initiale |

L’objet `scenario` contient les six paramètres utilisés pour la simulation. L’option `--compare` ajoute `two_thirds` et `gain_hours`. Pour retrouver les limites de départ et le détail des tentatives, consultez le [guide des calendriers](calendriers.md).

### Simuler un autre départ

Avec cinq échecs quotidiens, un départ à J+43 donne le même résultat que la règle des deux tiers sur 64 jours. Pour voir ce qui change sur 45 jours, lancez ces commandes séparément.

```sh
python3 -m renewmargin examples/late.json --first-attempt 43 --also-days 45 --summary --json
python3 -m renewmargin examples/late.json --first-attempt two_thirds --also-days 45 --summary --json
```

| Règle simulée | Départ sur 45 jours | Déploiement | Marge minimale | Code |
|---|---|---|---|---|
| 43 | J+43 | J+48 | −72 h | 1 |
| two_thirds | J+30 | J+35 | +240 h | 0 |

Le premier bilan contient `"first_attempt_override": {"original": 60, "simulated": 43}`. Le second conserve la chaîne `"two_thirds"` et recalcule le jour pour chaque durée. Retirez `--summary` pour retrouver cet objet dans chaque résultat et lire la règle appliquée dans `scenario.first_attempt`.

Utilisez `--first-attempt` une seule fois avec un jour entier positif ou nul écrit avec 1 à 18 chiffres (J+0 est le jour de l’émission) ou avec `two_thirds`. Le scénario initial doit rester valide. Avec `--failures`, les deux modifications s’appliquent ensemble. Avec `--compare`, le code de sortie décrit le départ simulé, même si la comparaison aux deux tiers réussit. En Python, passez `first_attempt=43` ou `first_attempt="two_thirds"` à `Report`.

### Simuler un autre nombre d’échecs

```sh
python3 -m renewmargin examples/late.json --failures 2 --json --attempts
```

Le rapport indique `"failure_override": {"original": 5, "simulated": 2}`. La valeur de `scenario.failures` est donc 2. Le troisième essai réussit et la marge atteint 48 h. Le code de sortie décrit cette simulation. Relancez sans `--failures` pour contrôler le fichier inchangé et retrouver la marge de −24 h.

La même valeur s’applique aux deux calendriers avec `--compare` et à toutes les durées avec `--also-days`. Chaque résultat détaillé contient son propre objet `failure_override`. Avec `--summary`, cet objet figure une seule fois à la racine du bilan. Il est absent quand vous omettez l’option.

Indiquez `--failures` une seule fois, avec 1 à 18 chiffres de 0 à 9. La valeur 0 simule un succès dès le premier essai. Le fichier doit rester complet et valide, y compris son champ `failures`. En cas d’erreur, le code **2** est renvoyé avant toute création de rapport.

### Simuler les délais en heures

L’option `--interval-hours` fixe le temps entre deux tentatives, au minimum une heure. L’option `--deployment-hours` fixe le temps entre le succès et la mise en service. Elle accepte zéro pour un déploiement immédiat. Indiquez chaque option au plus une fois, avec un entier de 1 à 18 chiffres. Sans échec, l’intervalle entre les essais ne change pas la marge.

```sh
python3 -m renewmargin examples/late.json --interval-hours 9 --deployment-hours 3 --plan --json
```

Le renouvellement réussit 45 h après le départ à J+60. La mise en service se termine 3 h plus tard, à J+62. Pour une validité de 64 jours, la marge atteint exactement les 48 h demandées. Le champ `plan.max_deployment_hours` vaut 3.

- `"interval_hours_override": {"original": 24, "simulated": 9}` conserve l’intervalle initial de 24 h.
- `"deployment_hours_override": {"original": 0, "simulated": 3}` conserve le délai initial de 0 h.

Chaque résultat détaillé indique les délais simulés dans `scenario`. Avec `--summary`, les modifications figurent une seule fois à la racine du bilan. Elles s’appliquent à toutes les validités et aux deux calendriers avec `--compare`. Vous pouvez les combiner avec `--first-attempt` et `--failures`. En Python, utilisez `Report(source=scenario, interval_hours=9, deployment_hours=3, plan=True, json=True)` avec un scénario déjà chargé.

### Simuler un autre seuil

Indiquez `--minimum-hours` une seule fois avec un entier de 1 à 18 chiffres, zéro compris. Le seuil simulé s’applique à toutes les durées avec `--also-days` et aux deux calendriers avec `--compare`. Il peut changer le verdict et les échéances du plan. Les heures de tentative et de mise en service restent identiques.

```sh
python3 -m renewmargin examples/expiry.json --minimum-hours 0 --plan --json
```

La mise en service coïncide avec l’expiration. Même avec un seuil nul, elle doit précéder l’expiration d’au moins une heure, la plus petite unité de la simulation. La commande renvoie **1** avec `margin_hours` à 0 et `plan.shortfall_hours` à 1.

Le rapport conserve les deux valeurs dans `"minimum_hours_override": {"original": 48, "simulated": 0}`. Avec `--summary`, cet objet figure à la racine du bilan. Le champ `minimum_hours` du fichier doit rester valide. Relancez sans l’option pour vérifier le seuil du fichier. En Python, utilisez par exemple `Report(source=scenario, minimum_hours=49)` avec un scénario déjà chargé.

### Quand la comparaison donne une marge plus faible

Le gain peut être négatif. Testez une validité de 20 jours et un premier essai à J+10 sans modifier le fichier.

```sh
python3 -m renewmargin examples/late.json --validity-days 20 --first-attempt 10 --compare --plan --json
```

Le départ à J+10 laisse **120 h** de marge. Aux deux tiers, le départ à J+14 ne laisse que **24 h**. Le rapport indique donc `gain_hours` à −96 et `two_thirds.plan.shortfall_hours` à 24. Le code de sortie est **0** parce que le calendrier simulé à J+10 passe. Vérifiez aussi `two_thirds.passed` avant de retenir l’alternative.

L’objet `"validity_days_override": {"original": 64, "simulated": 20}` indique la substitution. Si vous ajoutez des durées avec `--also-days`, seul le premier élément de `results` porte cette mention. Avec `--summary`, elle figure à la racine du bilan. Le fichier doit contenir une durée valide dans tous les cas.

## Lire le bilan de plusieurs durées

```sh
python3 -m renewmargin examples/control.json --also-days 64,45 --summary --compare --json
```

Le bilan conserve le même format pour une ou plusieurs durées. Ici, le fichier fournit la première durée. Le champ `accepted` indique combien de durées passent le contrôle sur `total`. Le verdict `passed` vaut `true` si toutes passent. Dans cet exemple, une seule durée sur trois passe. La marge la plus faible (`minimum_margin_hours`) vaut −480 h pour une validité de 45 jours (`worst_validity_days`).

En cas d’égalité, le bilan retient la première durée rencontrée. Avec `--compare`, l’objet `two_thirds` reprend les mêmes compteurs pour l’autre règle de départ. La règle de départ et le nombre d’échecs retenus pour la simulation déterminent le code de sortie. Le bilan ne contient pas le tableau `results`. Pour demander le plan ou le détail des tentatives, retirez `--summary` avant d’ajouter `--plan` ou `--attempts`.

## Conserver le rapport de plusieurs durées

Utilisez `--output` pour enregistrer un rapport sans écraser un fichier existant. La commande valide le scénario et toutes les durées avant de créer le fichier. Elle écrit les résultats un par un en UTF-8. Le rapport JSON reste un seul document. Le dossier de destination doit exister.

```sh
python3 -m renewmargin examples/adjusted.json --also-days 90,45 --plan --json --output rapport.json
```

Sous PowerShell, vérifiez `$LASTEXITCODE` dès la fin de la commande. Sous Linux ou macOS, utilisez `echo $?`. Avec un nom disponible, l’exemple renvoie **0** et laisse la sortie standard vide. Ouvrez `rapport.json` dans le dossier courant. Le tableau `results` donne les marges **+384 h, +600 h et +240 h** dans cet ordre. Retirez `--json` et choisissez un autre nom pour obtenir un rapport texte.

Attendez la fin de la commande avant de lire le fichier. Seuls les codes **0** et **1** indiquent un rapport complet. Le code **1** signale au moins un calendrier refusé. Un code **2** signale une entrée invalide et ne crée aucun rapport.

Le code **3** indique un échec d’écriture. Si le nom est déjà pris, le fichier existant reste intact. Choisissez un autre nom. Si le disque est plein, un nouveau fichier peut être incomplet. Écartez ce résultat. Avec `--json`, lisez la clé `error` sur la sortie d’erreur pour identifier le problème.

Si le nom de destination est invalide, choisissez un nom simple comme `bilan-01.json`. Si un élément du chemin est un fichier, choisissez un dossier existant comme parent du rapport. Pour une destination en lecture seule, choisissez un autre emplacement accessible en écriture. Si le chemin est trop long, essayez un nom court dans le dossier courant. Le diagnostic ne reprend pas le chemin saisi.

Sans `--output`, le rapport est envoyé sur la sortie standard. Dans un pipeline, la fermeture prématurée du lecteur peut aussi produire le code **3**. Évitez de combiner `--output` et une redirection `>`. Le terminal peut vider le fichier redirigé avant même de démarrer Python.

### Distinguer un refus du calendrier d’une erreur d’écriture

Depuis la racine du projet, choisissez un nom disponible et lancez deux fois la même commande. Si votre terminal s’arrête au premier code non nul, lancez chaque essai séparément.

```sh
python3 -m renewmargin examples/late.json --summary --json --output essai.json
```

1. Au premier essai, le code **1** signifie que le rapport est complet. Dans `essai.json`, `passed` vaut `false` et `minimum_margin_hours` vaut −24.
2. Au second essai, le code **3** signifie que RenewMargin a refusé de remplacer le fichier. Le rapport visible sur le disque provient du premier essai. Utilisez un autre nom pour obtenir un nouveau résultat.

Dans un pipeline, consultez le code du processus RenewMargin lui-même. Une commande placée après le caractère `|` peut réussir même si RenewMargin a échoué. Si le collecteur de diagnostics ferme son canal, le code **2** ou **3** reste disponible et la sortie standard ne reçoit aucun message de remplacement. Une interruption détectée pendant l’écriture de l’aide ou du schéma donne également **3**.

### Enregistrer le bilan depuis Python

Après l’exemple Python du [README](../README.md), réutilisez le même objet `report`. Le mode `"x"` crée un fichier et refuse de remplacer un fichier existant.

```python
with Path("bilan.json").open("x", encoding="utf-8") as destination:
    passed = report.write(destination)

print(passed)
```

Le premier essai affiche `False`. Le fichier contient le même bilan que le flux en mémoire. Un deuxième essai avec le même nom lève `FileExistsError` et préserve le premier fichier.

Le flux doit accepter du texte et renvoyer le nombre de caractères écrits. Si ce nombre est incomplet, `write` lève `OSError` et interrompt le rapport. Le bloc `with` ferme le fichier et peut aussi signaler une erreur au moment de la fermeture. Utilisez le verdict uniquement après la sortie réussie du bloc. En cas d’écriture interrompue, écartez le fichier partiel et recommencez avec un nouveau nom.

## Corriger une erreur de commande

Consultez `python3 -m renewmargin --help` pour retrouver les options. Les erreurs de syntaxe indiquent la correction attendue sans recopier les arguments inconnus dans les journaux.

- **Argument en trop ou option inconnue** — Donnez un seul fichier JSON et écrivez chaque option en entier.
- **Option sans valeur** — Écrivez `--plan` seul. Pour désactiver le plan, retirez cette option.
- **Liste de durées manquante** — Ajoutez les jours après `--also-days`, par exemple `--also-days 64,45`.

Si le nom du fichier commence par un tiret, placez `--` juste avant ce nom. Par exemple, `python3 -m renewmargin --json -- -scenario.json` demande un rapport JSON pour un fichier nommé `-scenario.json`. Les options se placent avant le séparateur.

## Corriger une erreur de saisie

Copiez [late.json](../examples/late.json) sous le nom `mon-scenario.json` à la racine du projet et adaptez ses valeurs. Lancez `python3 -m renewmargin mon-scenario.json --json`. Si la commande renvoie **2**, lisez le message dans `error`.

- **Fichier de scénario introuvable** — Depuis la racine du dépôt, vérifiez que `python3 -m renewmargin examples/adjusted.json` fonctionne. Vérifiez ensuite le chemin relatif de votre scénario.
- **Fichier de scénario non ordinaire** — Un dossier ou un tube nommé ne convient pas comme fichier de scénario. Pour lire un flux sous Linux, utilisez `python3 -m renewmargin --stdin --json < mon-tube` pendant que le producteur écrit le JSON puis ferme son extrémité du tube.
- **Accès refusé** — Vérifiez les droits de lecture du fichier et de traversée de ses dossiers parents avec le compte qui lance le contrôle.
- **Trop de liens symboliques** — Vérifiez la cible des liens et indiquez directement le chemin du fichier. Un lien vers un fichier ordinaire reste accepté.
- **JSON invalide** — La ligne et la colonne indiquent où le lecteur a détecté le problème. Si une virgule manque, vérifiez aussi la ligne précédente.
- **Champ inconnu en position 2** — Vérifiez le nom du deuxième champ du fichier. Le premier champ porte le numéro 1. Le message évite de recopier une clé inconnue dans les journaux.
- **Clé répétée** — Gardez une seule occurrence du champ indiqué. Le lecteur refuse de choisir entre deux valeurs.
- **Fichier illisible en UTF-8** — Enregistrez le fichier en UTF-8, puis relancez la commande.
