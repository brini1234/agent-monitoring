# Agent monitoring : fixation d'objectifs et suivi (Goal setting and monitoring)

Projet du cours *Conception et développement des agents intelligents (Agentic IA)*, semaine 12.

Un agent de code reçoit un cas d'usage (`Find the BinaryGap of a given positive integer.`) et cinq objectifs.
Il génère du code, le fait évaluer, puis le corrige jusqu'à ce que tous les objectifs soient atteints
ou que la limite de **5 itérations** soit atteinte.

## Boucle de l'agent

| Étape | Dans le code |
|---|---|
| Define | `USE_CASE`, `GOALS`, `MAX_ITERATIONS` |
| Plan | prompt du programmeur : cas d'usage, objectifs, code précédent, retour |
| Act | `backend.propose(...)` écrit ou révise le code |
| Monitor | `evaluate(...)` exécute de vrais tests, `review(...)` critique, `judge(...)` répond True ou False |
| Adapt | le retour est réinjecté à l'itération suivante ; arrêt si succès ou limite atteinte |

## Améliorations par rapport à l'exemple de base

L'exemple du cours utilise un seul LLM comme auteur et comme juge, sans rien exécuter. Ici :

- **rôles séparés** : programmeur, relecteur indépendant et juge ont chacun leur prompt ;
- **tests exécutables** : 18 tests lancés dans un sous-processus avec timeout (5 basiques, 7 cas limites, 6 entrées invalides) ;
- **les tests font foi** : l'arrêt dépend des tests, pas de l'opinion du juge ;
- **limite d'itérations** pour éviter une boucle infinie.

## Les quatre KPI

| KPI | Définition |
|---|---|
| Goal attainment | part des exécutions qui atteignent tous les objectifs dans la limite |
| Iterations to success | nombre moyen d'itérations des exécutions réussies |
| Test pass rate | tests réussis sur tests exécutés, toutes itérations confondues |
| Judge–test agreement | part des itérations où le verdict du juge égale le résultat des tests |

Chaque itération est journalisée dans `kpi_runs.json` (verdict, tests, jetons, durée). `dashboard.html` affiche les KPI.

## Lancer le projet (Windows PowerShell)

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt

# Hors ligne, sans clé API (brouillons prédéfinis, tests réellement exécutés)
python goal_agent.py --simulate
start dashboard.html

# Vrais appels LLM
$env:OPENAI_API_KEY = "sk-..."
python goal_agent.py --runs 5
```

Options : `--runs`, `--max-iterations`, `--model`, `--seed`, `--out-dir`.

## Fichiers

- `goal_agent.py` : l'agent, les tests, les KPI et la génération du tableau de bord
- `dashboard_template.html` : modèle du tableau de bord
- `dashboard.html` : tableau de bord généré (données incluses)
- `kpi_runs.json` : journal des exécutions

## Résultat de la simulation

10 exécutions en mode `--simulate` : goal attainment 80 %, 3,9 itérations pour réussir, test pass rate 70 %, judge–test agreement 78 %.

## Limites

- En mode `--simulate`, le comportement du LLM est simulé : les KPI illustrent le tableau de bord et ne mesurent pas un vrai modèle.
- Le mode avec vrais appels LLM (clé OpenAI) n'a pas été testé.
- L'exécution du code généré a lieu sur votre machine : à utiliser sur un cas d'usage de confiance.
