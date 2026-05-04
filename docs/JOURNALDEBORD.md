# Customer Support Agent 


## Étape 1 : Initialisation du projet avec uv

Pourquoi uv ? C'est le gestionnaire de paquets Python le plus rapide du moment (écrit en Rust par Astral, les créateurs de Ruff). Il remplace pip, venv, et pyproject.toml management en un seul outil. C'est aussi ce que beaucoup d'équipes production utilisent maintenant.

```bash 
#Vérifie d'abord que tu as uv installé :
uv --version

#Ensuite, depuis ton dossier customer-support-agent/ (tu y es déjà d'après ton terminal), lance :

uv init --python 3.14

# Ça va créer la structure de base. Ensuite on ajoute nos dépendances :

uv add anthropic python-dotenv pydantic
uv add --dev pytest pytest-asyncio ruff
``` 

Ce qu'on installe et pourquoi :

    anthropic — le SDK officiel Anthropic qui contient le Claude Agent SDK
    python-dotenv — pour charger la clé API depuis un fichier .env (bonne pratique sécurité)
    pydantic — pour la validation de données structurées (schémas d'erreur, données client). L'exam guide mentionne explicitement Pydantic dans les technologies testées
    pytest + pytest-asyncio — le SDK est asynchrone, on aura besoin de tester des fonctions async
    ruff — linter/formatter ultra-rapide (du même éditeur qu'uv)

## Étape 2 : Créer la structure de fichiers

Lance ces commandes pour créer toute l'arborescence :
```bash 
mkdir -p src tests scripts .claude/rules

touch src/__init__.py src/agent.py src/tools.py src/hooks.py src/errors.py src/mock_db.py
touch tests/__init__.py tests/test_tools.py tests/test_hooks.py tests/test_agent.py
touch scripts/run_demo.py
touch .env .gitignore .claude/CLAUDE.md .claude/rules/testing.md
touch Makefile

``` 
## Étape 3 : Configurer les fichiers de base

.gitignore — pour ne jamais commiter tes secrets ni les fichiers générés :

.env — ta clé API (ce fichier ne sera JAMAIS commité grâce au .gitignore) :

```bash
ANTHROPIC_API_KEY=sk-ant-api03-ta-cle-ici
``` 

Remplace sk-ant-api03-ta-cle-ici par ta vraie clé API. Tu la trouves sur console.anthropic.com → API Keys.

.claude/CLAUDE.md — les instructions projet pour Claude Code. Ce fichier est important pour le Domain 3 de l'examen. Il définit les conventions que Claude Code suivra quand tu travailleras sur ce projet :

.claude/rules/testing.md — règles spécifiques aux fichiers de test, chargées uniquement quand tu édites des fichiers de test (path-scoped rules, Domain 3 Task 3.3) :

Makefile — raccourcis pour les commandes fréquentes :

## Étape 4 : Vérifie que tout est en place

Lance cette commande pour voir l'arborescence :
```bash
find . -not -path './.venv/*' -not -path './.git/*' -not -name '*.pyc' | head -40

#Tu devrais voir quelque chose qui ressemble à la structure qu'on a définie plus tôt.

#Puis vérifie que l'environnement Python fonctionne :

uv run python -c "import anthropic; print(anthropic.__version__)"
``` 

## Étape 5 : La base de données simulée — src/mock_db.py

Pourquoi on commence par là ? Dans un vrai système, tes outils MCP interagiraient avec de vraies bases de données, des APIs REST, etc. Pour notre projet portfolio, on simule tout ça avec des données en mémoire. C'est exactement ce que l'exam guide décrit dans le scénario 1 : l'agent a accès à des backend systems via des outils MCP (get_customer, lookup_order, process_refund, escalate_to_human).

L'idée pédagogique est importante : les outils ne sont qu'une interface entre l'agent et le monde réel. Que derrière il y ait PostgreSQL, une API Stripe, ou un dictionnaire Python, l'agent ne le sait pas et ne doit pas le savoir. C'est le principe d'abstraction qui rend le système modulaire.

Ouvre src/mock_db.py et colle ce code :

### Ce qu'il faut retenir (concepts exam)

Les données sont conçues pour tester les scénarios que l'examen couvre. Alice (CUST-001) est une cliente gold vérifiée avec une commande endommagée qui a des preuves photo — c'est le cas classique de "standard damage replacement with photo evidence" que l'exam guide mentionne comme un cas que l'agent devrait résoudre sans escalader. Bob (CUST-002) a un moniteur à 599.99$ — ce montant déclenchera notre hook de blocage au-dessus de 500$ (Domain 1, Task 1.5). Charlie (CUST-003) a un compte suspendu et non vérifié — c'est le cas d'erreur de permission.

La fonction find_customers_by_name peut retourner plusieurs résultats. C'est intentionnel : l'exam guide (Domain 5, Task 5.2) dit explicitement que quand plusieurs clients matchent, l'agent doit demander des identifiants supplémentaires plutôt que de choisir par heuristique.

### point data engineering 
L'agent se situe effectivement en bout de chaîne. Si on visualise le pipeline complet d'un vrai système e-commerce, les données brutes (logs, transactions, événements) passent par ton pipeline ETL classique (Airflow, dbt), sont nettoyées, transformées, stockées dans tes bases (OLAP pour l'analytique, OLTP pour le transactionnel). Ensuite, des APIs exposent ces données propres. Et c'est là que l'agent intervient : il consomme ces APIs via ses outils MCP. Il ne sait pas que derrière il y a un data warehouse Snowflake ou un PostgreSQL répliqué. Il voit juste "j'appelle get_customer, je reçois un objet structuré."

C'est exactement la même logique que quand tu construis un RAG : ton pipeline d'ingestion (chunking, embedding, indexation) prépare la donnée en amont, et le LLM la consomme en aval via un retriever. Ici, au lieu d'un retriever vectoriel, on a des outils MCP qui font des appels structurés.

D'ailleurs, avec ton background data engineering, tu pourrais enrichir ton projet portfolio plus tard en remplaçant mock_db.py par un vrai backend — une base SQLite avec dbt pour les transformations, par exemple. Ça montrerait le pipeline de bout en bout. Mais pour l'instant, le mock suffit parfaitement pour apprendre le SDK.


## Étape 6 : Les erreurs structurées — src/errors.py

Pourquoi ce fichier est crucial ? L'exam guide insiste lourdement sur ce point (Domain 2, Task 2.2) : quand un outil échoue, il ne doit jamais retourner un message générique du type "Operation failed". L'agent a besoin d'informations structurées pour prendre la bonne décision de recovery. C'est exactement comme dans un pipeline de données : si un job Airflow échoue, tu veux savoir si c'est un timeout transitoire (tu retry) ou un problème de schéma (tu alertes un humain). Même logique ici.

L'exam guide définit 4 catégories d'erreurs que l'agent doit pouvoir distinguer : transient (timeout, service down — retryable), validation (input invalide — pas retryable, corrige l'input), business (violation de règle métier — pas retryable, explique au client), et permission (accès refusé — pas retryable, escalade).

Ouvre src/errors.py :


### Ce qu'il faut retenir

Le pattern ici est exactement ce que l'exam guide teste : chaque erreur porte un errorCategory, un isRetryable, et un message lisible. L'agent peut inspecter la catégorie et décider automatiquement de la marche à suivre. Transient → retry. Validation → demander plus d'infos au client. Business → expliquer la politique. Permission → escalader vers un humain.

Note aussi la séparation entre message (pour le raisonnement interne de l'agent) et customer_message (safe à montrer au client). L'agent ne doit pas exposer des détails techniques internes comme "Database timeout on replica-3" au client.

## Étape 7 : Les outils MCP — src/tools.py

C'est le fichier le plus important du projet. Il couvre le Domain 2 (Tool Design & MCP Integration) qui représente 18% de l'examen, mais il touche aussi au Domain 1 (comment l'agent utilise les outils dans sa boucle) et au Domain 5 (escalation, ambiguïté).

L'exam guide insiste sur un point fondamental (Task 2.1) : les descriptions d'outils sont le mécanisme principal par lequel le LLM choisit quel outil appeler. Des descriptions minimales comme "Retrieves customer information" causent des erreurs de routage. C'est exactement la question 2 de l'exemple d'examen qu'on a dans le guide. Nos descriptions doivent donc être détaillées, avec les inputs attendus, les cas limites, et les frontières claires entre outils similaires.

Deuxième concept clé (Task 2.3) : trop d'outils dégradent la fiabilité de sélection. L'exam guide dit explicitement que passer de 4-5 outils à 18 augmente la complexité de décision. C'est pourquoi on reste à 4 outils bien définis.

Ouvre src/tools.py :

### Concepts clés à retenir

Il y a trois choses à observer dans ce code. Premièrement, les descriptions d'outils sont longues et détaillées à dessein. Chaque description explique PURPOSE (à quoi sert l'outil), INPUTS (avec exemples), OUTPUT, BOUNDARY (ce que l'outil ne fait PAS), et les cas d'erreur. L'exam guide dit que c'est le mécanisme principal de sélection des outils par le LLM.

Deuxièmement, lookup_order retourne une liste vide comme un succès quand un client n'a pas de commandes (ToolSuccess avec orders: []). Ce n'est PAS une erreur. L'exam guide (Domain 5, Task 5.3) insiste sur cette distinction entre "access failure" (erreur, besoin de retry) et "valid empty result" (succès, la requête a fonctionné mais il n'y a rien).

Troisièmement, le seuil de 500$ n'est PAS vérifié dans process_refund. C'est intentionnel — il sera intercepté par le hook avant même que la fonction soit appelée. C'est la différence entre enforcement programmatique (hook, déterministe, garanti) et enforcement dans le code métier. L'exam guide (Domain 1, Task 1.5) teste exactement ce pattern.


## Étape 8 : Les Hooks SDK — src/hooks.py

C'est le fichier qui différencie vraiment le Claude Agent SDK d'OpenClaw et des autres frameworks. Les hooks sont le mécanisme d'enforcement déterministe — ils interceptent les appels d'outils avant ou après leur exécution pour appliquer des règles métier avec une garantie à 100%. Pas de "le LLM suivra probablement l'instruction", mais du code qui bloque physiquement l'action.

L'exam guide (Domain 1, Task 1.5) est très clair là-dessus : quand une règle métier a des conséquences financières ou légales, les instructions dans le prompt ont un taux d'échec non-nul. Les hooks fournissent des garanties déterministes. C'est la question 1 de l'exemple d'examen — et la bonne réponse est toujours "programmatic prerequisite" plutôt que "enhance the system prompt".

On va implémenter deux hooks distincts. Le premier est un hook de prérequis : il bloque lookup_order et process_refund tant que get_customer n'a pas été appelé avec succès. Le second est un hook d'interception : il bloque process_refund quand le montant dépasse 500$ et redirige vers l'escalation.

Ouvre src/hooks.py :

### Ce qu'il faut retenir

L'architecture des hooks suit un pattern pipeline que tu connais bien en data engineering. Avant l'exécution : run_pre_hooks vérifie les prérequis puis les règles métier, dans cet ordre (pas besoin de vérifier le montant si le client n'est même pas vérifié). Après l'exécution : run_post_hooks met à jour l'état de la session. C'est exactement comme des quality gates dans un pipeline CI/CD ou des sensors/triggers dans un DAG Airflow.

Le point clé pour l'examen : la distinction entre les hooks (déterministes, garantie 100%) et les instructions prompt (probabilistes, le LLM peut les ignorer). L'AgentState agit comme un registre de métadonnées — il sait ce qui s'est passé dans la session, ce qui permet aux hooks de prendre des décisions informées.

Vérifie que tout fonctionne :

Les 6 tests passent impeccablement. Regarde la séquence : le hook bloque lookup_order sans vérification, puis l'autorise après get_customer. Pour le remboursement, il bloque d'abord parce qu'il manque le lookup_order, puis bloque à nouveau parce que le montant dépasse 500$, et enfin autorise quand tout est en règle. C'est exactement le comportement déterministe que l'examen valorise.

## Étape 9 : La boucle agentique — src/agent.py

C'est le cœur de tout. Ce fichier implémente le Domain 1, Task 1.1 de l'examen : la boucle agentique qui envoie des requêtes à Claude, inspecte le stop_reason, exécute les outils demandés, et retourne les résultats pour l'itération suivante. C'est le pattern ReAct que tu connais déjà depuis OpenClaw, mais ici on l'implémente manuellement avec l'API Anthropic pour comprendre chaque rouage.

Le flux est le suivant : l'utilisateur envoie un message → on l'ajoute à l'historique → on appelle Claude → Claude répond soit avec du texte (end_turn) soit avec une demande d'outil (tool_use) → si c'est un outil, on passe par les hooks, on exécute l'outil, on ajoute le résultat à l'historique → on rappelle Claude → et ainsi de suite jusqu'à end_turn.

Ouvre src/agent.py :

### Les concepts clés à retenir

Trois points importants dans ce code.

Premièrement, le contrôle de flux basé sur stop_reason. On ne regarde jamais le texte pour décider si on continue ou on arrête. On regarde uniquement stop_reason == "tool_use" (on continue) vs stop_reason == "end_turn" (on s'arrête). L'exam guide liste comme anti-pattern le fait de parser le texte pour déterminer la fin de la boucle.

Deuxièmement, l'intégration des hooks dans la boucle. Pour chaque appel d'outil, la séquence est : pre-hooks → exécution → post-hooks. Si un pre-hook bloque, on retourne l'erreur comme tool_result avec is_error: True. Claude reçoit cette erreur et peut adapter son comportement (redemander des infos, escalader, etc.).

Troisièmement, les tool results sont ajoutés comme un message user avec les tool_use_id correspondants. C'est le format attendu par l'API Anthropic — chaque résultat est associé à l'appel d'outil spécifique via son ID.

Vérifie que tout compile (sans appeler l'API, juste l'import) :

## Étape 10 : Le script de démo — scripts/run_demo.py

C'est le script qui va te permettre de discuter avec ton agent en temps réel dans le terminal. Tu vas pouvoir le tester comme un vrai client et observer la boucle agentique en action — les appels d'outils, les hooks qui bloquent, les décisions de Claude.

Avant de coder le script, assure-toi que ta clé API est bien dans le fichier .env. Ouvre .env dans VSCode et vérifie qu'il contient bien :

ANTHROPIC_API_KEY=sk-ant-api03-ta-vraie-cle-ici


### Moment de vérité — lance l'agent !

```bash 
uv run python scripts/run_demo.py

#Quand le prompt 🧑 You: apparaît, essaie le scénario 1 — la résolution simple :

Hi, I'm Alice Martin, my email is alice.martin@email.com. My wireless headphones arrived damaged and I have photos. I'd like a refund please.

``` 

🎉 Ton agent fonctionne parfaitement ! Regarde la beauté de cette séquence :

Iteration 1 → Claude décide d'appeler get_customer avec l'email. Le hook post-exécution marque verified=True.

Iteration 2 → Claude appelle lookup_order. Le pre-hook vérifie que le client est vérifié → ça passe. Il trouve la commande ORD-1001 avec les headphones endommagés.

Iteration 3 → Claude appelle process_refund pour 89.99$ (seulement les headphones, pas les câbles USB — il a fait le bon choix !). Le pre-hook vérifie que le client est vérifié ET que l'order a été consultée → ça passe. Le montant est sous 500$ → ça passe.

Iteration 4 → stop_reason: end_turn. Claude rédige une réponse finale propre avec le refund ID, le montant, et le délai.

C'est exactement le flux décrit dans l'exam guide pour le scénario 1 : "standard damage replacement with photo evidence" → l'agent résout directement, sans escalader. L'agent a même correctement remboursé seulement les headphones (89.99$) et pas le total de la commande (115.97$), ce qui montre qu'il raisonne sur les items individuels.

### Teste maintenant le scénario 2 — le hook de blocage

C'est le test le plus intéressant. Tape ceci (ou fais d'abord reset pour repartir d'une session propre) :
```bash 
reset

# Puis :

Hi, I'm Bob Dupont, my email is bob.dupont@email.com. My 4K monitor arrived damaged. I want a full refund.

``` 
C'est magnifique. Regarde ce qui s'est passé à l'Iteration 3 : Claude a tenté d'appeler process_refund avec 599.99$ — et le hook l'a physiquement bloqué avec le message "BLOCKED". Claude n'a pas pu contourner cette règle. Ce n'est pas le prompt qui lui a dit "s'il te plaît, n'approuve pas les gros remboursements". C'est du code qui a intercepté l'appel avant qu'il n'atteigne la fonction.

Et regarde la réaction de Claude à l'Iteration 4 : il a lu le message d'erreur structuré du hook (qui contenait action_required: "Call escalate_to_human with priority 'high'") et il a fait exactement ça. Il a appelé escalate_to_human avec la priorité "high" et un context_summary détaillé. Il a même expliqué au client de manière empathique que le seul obstacle est une signature de manager — pas un refus.

C'est la démonstration parfaite de la distinction que l'examen teste : hooks = déterministe, prompt = probabiliste. La question 1 de l'example d'examen demande exactement ce pattern, et la réponse correcte est A (programmatic prerequisite).

## On a un agent fonctionnel ! Récapitulatif

Tu as maintenant un projet portfolio complet qui couvre 4 des 5 domaines de l'examen. 

Le Domain 1 (Agentic Architecture) est couvert par la boucle agentique dans agent.py avec stop_reason, les hooks dans hooks.py, et les prérequis programmatiques. 

Le Domain 2 (Tool Design & MCP) est couvert par les 4 outils avec descriptions détaillées, les erreurs structurées, et la différenciation claire entre outils. 

Le Domain 3 (Claude Code Configuration) est couvert par la hiérarchie .claude/CLAUDE.md et les path-scoped rules dans .claude/rules/testing.md. 

Le Domain 4 (Prompt Engineering) est couvert par le system prompt avec critères explicites d'escalation et le structured output via les tool schemas. 

Le Domain 5 (Context Management & Reliability) est couvert par les patterns d'escalation, la gestion d'ambiguïté (multiple matches), et le trimming des tool outputs dans _format_order.


## Étape 11 : Tests unitaires des outils — tests/test_tools.py

les tests sont essentiels — à la fois pour le portfolio et pour l'examen. L'exam guide (Domain 3, Task 3.5) parle de "test-driven iteration" et de "writing test suites covering expected behavior, edge cases, and performance requirements before implementation". En tant que futur data engineer, tu sais aussi que des pipelines sans tests, c'est de la dette technique garantie.

On va écrire trois fichiers de tests, du plus granulaire au plus intégré.
Ces tests vérifient que chaque outil retourne les bonnes réponses (succès et erreurs) de manière isolée, sans Claude, sans hooks, sans boucle agentique. C'est la base de la pyramide de tests.

Ouvre tests/test_tools.py :

## Étape 12 : Tests unitaires des hooks — tests/test_hooks.py

Ces tests vérifient que les hooks bloquent et autorisent correctement selon l'état de la session.

Ouvre tests/test_hooks.py :

## Étape 13 : Test d'intégration — tests/test_agent.py

Ce test vérifie que les composants fonctionnent ensemble : outils + hooks + state tracking. On ne teste pas l'appel à Claude ici (ça coûterait des crédits API et serait non-déterministe), mais on teste le pipeline complet hooks → outil → state.

Ouvre tests/test_agent.py :

### Lance tous les tests !
```bash 
make test

#Ou si tu préfères voir le détail :

uv run pytest tests/ -v --tb=short
``` 

### Résultats des test 
67 passed, 1 skipped en 0.44 secondes — c'est impeccable ! Le skip est normal, c'est notre erreur transiente aléatoire à 5% qui s'est déclenchée, exactement le comportement attendu.

## Monitoring de la consommation de Tokens 

La question sur le monitoring des tokens est excellente. C'est une notion absolument centrale, et elle touche directement à deux aspects de l'examen. 
Le Domain 5, Task 5.1 parle de "token budgets" et de "tool results accumulate in context and consume tokens disproportionately to their relevance". 
Le Domain 4, Task 4.5 parle du Message Batches API et de l'optimisation des coûts. Monitorer les tokens, c'est le réflexe d'un bon architecte — et d'un bon data engineer qui surveille ses pipelines.

La bonne nouvelle, c'est que l'API Anthropic retourne les informations de tokens dans chaque réponse. On n'a rien de spécial à installer. On va intégrer ça directement dans notre boucle agentique.

Modifions src/agent.py. On va ajouter un tracker de tokens léger. Ouvre le fichier et ajoute ce code au début, après les imports existants :

Une fois que tu as fait toutes les modifications, vérifie d'abord que les tests passent toujours :
```bash 
uv run pytest tests/ -v --tb=short

#Puis relance le scénario Alice pour voir le monitoring en action :

uv run python scripts/run_demo.py

#Et tape :

Hi, I'm Alice Martin, alice.martin@email.com. My headphones are damaged, I have photos. I want a refund.
``` 

### Résultats : 
68 tests passés (même le skip de tout à l'heure est passé cette fois !) et le monitoring des tokens fonctionne parfaitement.

Regarde les données que tu as maintenant — c'est exactement ce que l'exam guide décrit dans le Domain 5, Task 5.1. 

L'input passe de 1,914 à 2,782 tokens en 4 itérations. Les deltas racontent une histoire : +177 tokens à l'itération 2 (le résultat de get_customer ajouté au contexte), puis +349 à l'itération 3 (le résultat de lookup_order avec les détails des commandes), puis +342 à l'itération 4 (le résultat de process_refund). Tu vois concrètement les tool results qui s'accumulent dans le contexte.

Et le coût total : **0.035 pour une résolution complète∗∗ avec 4 appels API. C′est très raisonnable. Avec tes 4$ de crédits, tu peux faire environ 110 conversations comme celle-ci.

**C'est aussi pour ça qu'on a implémenté _format_order avec seulement 8 champs au lieu de 40 dans tools.py. Si on avait retourné l'objet complet à chaque fois, le delta à l'itération 3 aurait été beaucoup plus gros. À l'échelle d'un système en production avec des milliers de conversations par jour, cette optimisation fait une vraie différence sur la facture** 